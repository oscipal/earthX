"""Fetch and extract for the service feed of an INSPIRE ATOM download service (M5-21 plan §5; adr/0025 §5.2, §9).

A service feed has one entry per dataset and often one per state of it ("Stichtag"): the BEV lists each tile of each
model at each reference date (M5-09 §2.4). Entries with the same dataset identifier
(``inspire_dls:spatial_dataset_identifier_code``, else the title without its dates) are **one** find with the list of
its states, never one find per state (adr/0025 §9, plan F6). The feed is one request a run; the BEV sends neither ETag
nor Last-Modified, so the hash of each find decides. Nothing of a dataset feed or a file is asked here.

What this module refuses to trust: the feed's author (it may be a person; the source file names the publisher), a
metadata link that is no page for people (CSW, XML: never the link "Source", adr/0033 §5), and any position that is no
point on the globe. The field names follow the INSPIRE Technical Guidance for download services and were checked at
Otto's capture of 28.11.2026 (plan §8): every entry of the BEV feed carries code, polygon, rights, summary and the links
``alternate`` (dataset feed) and ``describedby`` (``application/xml``); its namespace is empty (check of 19.12.2026).

A source with ``series_prefix`` (the BEV, QS-5): Otto's check of 19.12.2026 showed that each of the 672 entries has a
code of its own, the DOI of one tile, model and date (``https://doi.org/…``), so the rule above gave one find per entry.
There only the entries whose title starts with the prefix ("Serie …") become finds, one per title without its dates
(one per model), the dates its states; every other entry is :class:`Skipped`, neither a find nor invalid (F24). The DOI
of the newest entry of a series is its ``doi`` and its link "Source" (F23); a tile is never the link. Its title drops
the word "Stichtag" its date left at the end (F25).
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import AsyncIterator, Mapping
from dataclasses import dataclass
from typing import Any
from xml.etree.ElementTree import Element, ParseError

from defusedxml import ElementTree as DefusedET
from defusedxml.common import DefusedXmlException

from earthx.catalog.categories import Evidence, category_of
from earthx.catalog.listed import listed_keywords
from earthx.catalog.sources import AtomFilter, SourceConfig
from earthx.discovery.extract import Distribution, Extracted, Invalid, ShapeError, bbox_of, data_kind_of, text_of
from earthx.discovery.links import LinkRank, checked_link, choose_link, link_candidates
from earthx.discovery.stac import Fetch, StacListing

__all__ = [
    "NOT_SERIES",
    "NS",
    "Skipped",
    "extract_dataset",
    "feed_pages",
    "group_entries",
    "group_series",
    "summarize",
    "title_without_dates",
]

NS = {
    "atom": "http://www.w3.org/2005/Atom",
    "inspire_dls": "http://inspire.ec.europa.eu/schemas/inspire_dls/1.0",
    "georss": "http://www.georss.org/georss",
}
MAX_ENTRIES = 5000
MAX_STATES = 200
MAX_TITLES = 20
MAX_RIGHTS = 10
MAX_DISTRIBUTIONS = 20
_CODE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,199}")
_DATES = re.compile(r"\b(?:\d{1,2}\.\d{1,2}\.\d{4}|\d{4}-\d{2}-\d{2}(?:T[0-9:.]+Z?)?)\b")
_DAY = re.compile(r"\b(?:(?P<d>\d{1,2})\.(?P<m>\d{1,2})\.(?P<y>\d{4})|(?P<iso>\d{4}-\d{2}-\d{2}))\b")
_HTML = re.compile(r"<[^>]{0,500}>")
#: The word "Stichtag" that its date left alone at the end of a series title, with what stands before it (QS-5, F25).
_BARE_DAY_WORD = re.compile(r"[\s\-,;:.]*\bStichtag[\s\-,;:.]*$", re.IGNORECASE)
_DOI_URL = re.compile(r"https://doi\.org/(10\.[0-9]{4,9}/[A-Za-z0-9._;()/:-]{1,200})")
#: Why an entry of a series source is no find (QS-5, F24).
NOT_SERIES = "not_series"


@dataclass(frozen=True, slots=True)
class Skipped:
    """An entry the source's settings leave out on purpose: no find and not invalid, counted by its reason."""

    reason: str


def _text(element: Element | None, path: str) -> str | None:
    found = None if element is None else element.find(path, NS)
    return None if found is None else text_of("".join(found.itertext()))


def title_without_dates(title: str) -> str:
    """The title with every date taken out: the states of a dataset share it."""
    return re.sub(r"\s+", " ", _DATES.sub(" ", title)).strip(" -,;:")


def _day_of(title: str, updated: str | None) -> str | None:
    match = _DAY.search(title)
    if match is not None:
        if match["iso"]:
            return match["iso"]
        return f"{match['y']}-{int(match['m']):02d}-{int(match['d']):02d}"
    return updated[:10] if updated and re.fullmatch(r"\d{4}-\d{2}-\d{2}.*", updated) else None


def _bbox(entry: Element) -> tuple[float, float, float, float] | None:
    """The box of ``georss:polygon`` (lat lon pairs) or ``georss:box`` (south west, north east, lat lon)."""
    for tag in ("georss:polygon", "georss:box"):
        text = _text(entry, tag)
        if text is None:
            continue
        try:
            numbers = [float(n) for n in text.split()[:2000]]
        except ValueError:
            return None
        if len(numbers) < 4 or len(numbers) % 2:
            return None
        latitudes, longitudes = numbers[0::2], numbers[1::2]
        return bbox_of([min(longitudes), min(latitudes), max(longitudes), max(latitudes)])
    return None


def _entry(entry: Element) -> dict[str, Any] | None:
    """The plain form of one entry, or ``None`` without a title."""
    title = _text(entry, "atom:title")
    if title is None:
        return None
    links = [
        {"rel": link.get("rel", "alternate"), "type": link.get("type"), "href": link.get("href")}
        for link in entry.findall("atom:link", NS)
        if isinstance(link.get("href"), str)
    ]
    updated = _text(entry, "atom:updated")
    return {
        "title": title[:500],
        "summary": _HTML.sub(" ", _text(entry, "atom:summary") or "")[:5000].strip(),
        "updated": updated[:40] if updated else None,
        "rights": (_text(entry, "atom:rights") or "")[:2000] or None,
        "code": _text(entry, "inspire_dls:spatial_dataset_identifier_code"),
        "namespace": _text(entry, "inspire_dls:spatial_dataset_identifier_namespace"),
        "bbox": _bbox(entry),
        "links": links[:50],
    }


def _group_key(code: str | None, namespace: str | None, shared: bool, title: str) -> str:
    if code:
        key = code if _CODE.fullmatch(code) else "c-" + hashlib.sha256(code.encode()).hexdigest()[:20]
        return key + "." + hashlib.sha256((namespace or "").encode()).hexdigest()[:8] if shared else key
    return "t-" + hashlib.sha256(title_without_dates(title).lower().encode()).hexdigest()[:20]


def group_entries(entries: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """The entries by dataset: the identifier code (a code that is no plain token, e.g. a URI, by its hash; with a part
    of its namespace where one code stands in two), else a hash of the title without its dates. Each group newest
    first."""
    namespaces: dict[str, set[str | None]] = {}
    for entry in entries:
        if entry["code"]:
            namespaces.setdefault(entry["code"], set()).add(entry["namespace"])
    groups: dict[str, list[dict[str, Any]]] = {}
    for entry in entries:
        shared = bool(entry["code"]) and len(namespaces[entry["code"]]) > 1
        groups.setdefault(_group_key(entry["code"], entry["namespace"], shared, entry["title"]), []).append(entry)
    return _newest_first(groups)


def _in_series(title: str, prefix: str) -> bool:
    return title == prefix or title.startswith(prefix + " ")


def group_series(entries: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """The entries of a series source by the hash of their title without its dates, whatever their codes; each group
    newest first. The caller keeps only the entries of the series."""
    groups: dict[str, list[dict[str, Any]]] = {}
    for entry in entries:
        groups.setdefault(_group_key(None, None, False, entry["title"]), []).append(entry)
    return _newest_first(groups)


def _newest_first(groups: dict[str, list[dict[str, Any]]]) -> dict[str, list[dict[str, Any]]]:
    for group in groups.values():
        group.sort(key=lambda e: (_day_of(e["title"], e["updated"]) or "", e["updated"] or ""), reverse=True)
    return groups


def _union(boxes: list[tuple[float, float, float, float]]) -> list[float] | None:
    if not boxes:
        return None
    return [min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)]


def summarize(
    group: list[dict[str, Any]], feed_title: str | None, rights: str | None, *, series: bool = False
) -> dict[str, Any]:
    """What a find keeps of its entries (newest first): the newest whole, of all the others only their titles, days,
    boxes and rights. A feed may name one dataset in hundreds of entries; all of them would bring the raw answer near
    its limit of 1 MB, and only the newest names the links. A find of a series source says so (``series``): a raw
    answer without it was kept before the rule and is never valid under it."""
    titles = sorted({title_without_dates(e["title"]) for e in group})
    marker = {"series": True} if series else {}
    return {
        **marker,
        "feed_title": feed_title,
        "rights": rights,
        "count": len(group),
        "titles": titles[:MAX_TITLES],
        "titles_total": len(titles),
        "states": sorted({day for e in group if (day := _day_of(e["title"], e["updated"]))})[:MAX_STATES],
        "bbox": _union([e["bbox"] for e in group if e["bbox"] is not None]),
        "rights_all": sorted({e["rights"] for e in group if e["rights"]})[:MAX_RIGHTS],
        "newest": group[0],
    }


async def feed_pages(
    fetch: Fetch, source: SourceConfig, listing: StacListing
) -> AsyncIterator[list[tuple[str | None, Any]]]:
    """The datasets of the service feed as one page of ``(key, summary)`` (:func:`summarize`)."""
    assert isinstance(source.filter, AtomFilter)
    response = await fetch(source.filter.service_feed)
    if response.status_code != 200:
        raise ShapeError(f"the service feed answered {response.status_code}")
    try:
        root = DefusedET.fromstring(response.content)
    except (ParseError, DefusedXmlException, ValueError):
        raise ShapeError("the service feed is no XML that may be read") from None
    if root.tag != f"{{{NS['atom']}}}feed":
        raise ShapeError("the service feed is no ATOM feed")
    raw = root.findall("atom:entry", NS)
    if len(raw) > MAX_ENTRIES:
        raise ShapeError(f"the service feed names more than {MAX_ENTRIES} entries")
    rights = (_text(root, "atom:rights") or "")[:2000] or None
    feed_title = (_text(root, "atom:title") or "")[:500] or None
    entries = [plain for entry in raw if (plain := _entry(entry)) is not None]
    page: list[tuple[str | None, Any]] = [(None, {}) for _ in range(len(raw) - len(entries))]
    prefix = source.filter.series_prefix
    if prefix is None:
        groups = group_entries(entries)
    else:
        series = [entry for entry in entries if _in_series(entry["title"], prefix)]
        page += [(None, Skipped(NOT_SERIES)) for _ in range(len(entries) - len(series))]
        groups = group_series(series)
    for key, group in sorted(groups.items()):
        page.append((key, summarize(group, feed_title, rights, series=prefix is not None)))
    yield page
    listing.complete = True


def _doi(code: object) -> str | None:
    """The DOI name of a code that is a DOI at ``https://doi.org/``, else ``None``."""
    match = _DOI_URL.fullmatch(code.strip()) if isinstance(code, str) else None
    return match[1] if match else None


def _html(link: Mapping[str, Any]) -> bool:
    return str(link.get("type") or "").split(";")[0].strip().lower() == "text/html"


def _title(document: Mapping[str, Any], newest: Mapping[str, Any], *, series: bool = False) -> str | None:
    """The title the entries share without their dates; where they differ (tiles, models), the feed's title: the
    service that delivers this one dataset. A series also loses the word "Stichtag" its date left at the end."""
    if document.get("titles_total") == 1:
        shared = title_without_dates(str(newest.get("title") or ""))
        return text_of(_BARE_DAY_WORD.sub("", shared) if series else shared)
    return text_of(title_without_dates(str(document.get("feed_title") or ""))) or text_of(
        title_without_dates(str(newest.get("title") or ""))
    )


def extract_dataset(
    key: str, document: Mapping[str, Any], source: SourceConfig, shared: frozenset[str] = frozenset()
) -> Extracted:
    """The intermediate form of one dataset of the feed (:func:`summarize`); :class:`Invalid` with its reason."""
    assert isinstance(source.filter, AtomFilter)
    series = source.filter.series_prefix is not None
    newest = document.get("newest")
    if not isinstance(newest, dict) or not isinstance(document.get("states"), list):
        raise Invalid("shape")
    if series and document.get("series") is not True:
        # A raw answer kept before the source became a series source: one tile, never a find of it.
        raise Invalid("shape")
    title = _title(document, newest, series=series)
    if title is None:
        raise Invalid("no_title")
    code = newest.get("code") if isinstance(newest.get("code"), str) and _CODE.fullmatch(newest["code"]) else None
    links = [link for link in newest.get("links") or () if isinstance(link, dict)]
    page = source.catalog_page.replace("{id}", code) if source.catalog_page and code else None
    doi = _doi(newest.get("code")) if series else None
    candidates = [
        *(((LinkRank.DATASET_PAGE, "https://doi.org/" + doi),) if doi else ()),
        *(
            (LinkRank.DATASET_PAGE, link.get("href"))
            for link in links
            if link.get("rel") in ("describedby", "alternate") and _html(link)
        ),
        (LinkRank.CATALOGUE_PAGE, page),
    ]
    chosen = choose_link(candidates, shared)
    if chosen is None:
        raise Invalid("no_link", link_candidates(candidates))
    states = [day for day in document["states"] if isinstance(day, str)]
    description = text_of(newest.get("summary")) or ""
    count = document.get("count")
    if isinstance(count, int) and count > 1:
        description = (description + "\n\n" if description else "") + f"Entries in the download service: {count}."
    if len(states) > 1:
        description += " States: " + ", ".join(states) + "."
    statements = [*(document.get("rights_all") or ()), document.get("rights")]
    bbox = bbox_of(document.get("bbox"))
    category = category_of(Evidence())
    return Extracted(
        source_key=key,
        title=title,
        description=description.strip(),
        publisher=source.filter.publisher,
        doi=doi,
        licence_statements=tuple(dict.fromkeys(t for s in statements if (t := text_of(s)))),
        bbox=bbox,
        geometry=None,
        spatial_text=None,
        extent_known=bbox is not None,
        temporal=None,
        data_kind=data_kind_of([link.get("type") for link in links if not _html(link)], default="other"),
        delivery="download",
        account="none",
        category=category,
        keywords=listed_keywords([], category),
        themes=(),
        identifier=code,
        source_url=chosen[0],
        source_rank=int(chosen[1]),
        landing_url=chosen[0] if chosen[1] is not LinkRank.CATALOGUE_PAGE else None,
        link_candidates=link_candidates(candidates),
        distributions=tuple(
            Distribution(href=href, format="ATOM", media_type=text_of(link.get("type")), title=None, roles=("service",))
            for link in links
            if link.get("rel") == "alternate" and not _html(link) and (href := checked_link(link.get("href")))
        )[:MAX_DISTRIBUTIONS],
    )
