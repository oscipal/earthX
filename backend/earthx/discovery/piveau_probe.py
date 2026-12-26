"""The check ``a29-probe`` (A29, plan ``docs/plans/m5/a29-data-gv-at-piveau.md`` §9): what the piveau search of
data.gv.at offers the harvest of ``data-gv-at``, counted, and how many finds of the source in the local database it
would keep.

``python -m earthx.discovery.piveau_probe --json /run/a29-probe.json`` in the container of the harvest, with the
database of Otto read only. It asks through ``gateway`` on the way of the display probe (one connection, at least 1 s
apart and the spacing of ``hosts.yaml``, ``robots.txt`` obeyed, a ``429`` not tried again), and only
``www.data.gv.at``:

* ``robots.txt`` (status, Crawl-delay, whether it closes ``/api/``);
* the search without results: datasets in all, the facets with their items, the largest item of ``catalog``, the
  changes of the last 7 days by the date ``modified``;
* the ways of paging: a page behind 10 000 results, ``searchAfter`` with a point in time, ``scroll``, the CKAN path of
  the hub; each by status and form of the answer;
* the listing itself, by ``searchAfter`` where that holds its order, else by pages up to 10 000 results: per dataset
  the fields, publisher, licence statements (known in ``terms.yaml``, never a licence, unknown), formats as short
  names, extent, time, date of change, identifier;
* against the database, read only: the finds and listed entries of ``data-gv-at`` and how many of their keys one
  dataset of the listing names exactly once.

It prints numbers and categories only: no address, id, key, identifier, statement or hash. It writes nothing but its
JSON, nothing to the database or the object store.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import re
import sys
import time
import traceback
from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import psycopg

from earthx.catalog.datasets import registry
from earthx.catalog.display_profiles import format_token
from earthx.catalog.hosts import HostLimit
from earthx.catalog.licences import LicenceCatalogue, load_licences, normal_statement
from earthx.catalog.registry import ConfigError
from earthx.catalog.sources import read_sources
from earthx.discovery.display_fetch import Unanswered
from earthx.discovery.display_run import OpenGateway, display_policy, gateway_fetch
from earthx.discovery.extract import geometry_of, localized, resource_kind
from earthx.discovery.statistics_probe import answer_shape
from earthx.gateway import Gateway, user_agent_from_env
from earthx.logging import configure_logging

__all__ = ["HOST", "KIND", "Listing", "Stage", "abort_line", "database_counts", "dataset_counts", "format_name", "id_form", "licence_counts", "main", "matches",
           "probe", "query", "robots_counts"]

SOURCE_ID = "data-gv-at"
HOST = "www.data.gv.at"
BASE = f"https://{HOST}"
SEARCH = f"{BASE}/api/hub/search/search"
#: The result window of Elasticsearch that piveau keeps by default (``SearchRequestBuilder``, ``maxResultWindow``).
WINDOW = 10_000
LIMIT = 1000
#: The kind of every request in the log of ``gateway``: lower-case letters and ``_`` only (``policy.KIND_CODE``); a kind
#: with a digit made ``gateway`` refuse the first request with ``ValueError`` (run of 26.12.2026).
KIND = "piveau_probe"
ADDRESS_WAITS = (15.0, 30.0, 60.0, 60.0)
MAX_BYTES = 64 * 1024**2
#: The candidate form of the page for people of a dataset [S]; the probe asks it for two datasets.
PAGE_FORM = f"{BASE}/datasets/{{id}}"
_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.IGNORECASE)
_SLUG = re.compile(r"[a-z0-9][a-z0-9_-]{1,199}")
_HEX = re.compile(r"[0-9A-Fa-f]{12,}")
_NAME = re.compile(r"[^A-Za-z0-9_.-]")
_PUBLISHER = re.compile(r"[^\w .&()-]")
#: The publisher whose datasets alone could go first (plan F9), by its name as spelt, as in ``statistics_probe``.
_STATISTIK_AUSTRIA = re.compile(r"statisti(?:k|cs)\W*austria", re.IGNORECASE)
_CRAWL_DELAY = re.compile(r"(?im)^\s*crawl-delay\s*:\s*([0-9]+(?:\.[0-9]+)?)\s*$")
_DISALLOW = re.compile(r"(?im)^\s*disallow\s*:\s*(\S*)\s*$")


def _hashlike(text: str) -> bool:
    """12 or more hexadecimal digits, or more than 10 characters with three digits or more: a hash or an id, no word."""
    plain = text.replace("-", "").replace("_", "")
    return bool(_HEX.fullmatch(plain)) or (len(plain) > 10 and sum(c.isdigit() for c in plain) >= 3)


def _name(value: object) -> str:
    name = _NAME.sub("", str(value))[:30] or "-"
    return "unknown" if _hashlike(name) else name


def query(params: Mapping[str, object]) -> str:
    """A query string; `urllib` stays in `gateway` (KLAERUNGEN B8). ``+`` and ``:`` are encoded as well."""
    def encoded(value: object) -> str:
        return "".join(c if c.isascii() and (c.isalnum() or c in "_.-") else "".join(f"%{b:02X}" for b in c.encode())
                       for c in str(value))
    return "&".join(f"{encoded(key)}={encoded(value)}" for key, value in params.items())


def format_name(value: object) -> str:
    """The short name of a format (plan §5): of an object its ``id``, else the last part of its ``resource``, else its
    ``label``; upper case, letters and digits. ``none`` without one; ``unknown`` for a name longer than 16 characters
    or one that looks like a hash or an id (A21f B7)."""
    if isinstance(value, Mapping):
        value = next((v for key in ("id", "resource", "label") if isinstance(v := value.get(key), str) and v.strip()),
                     None)
    token = format_token(value)
    if not token:
        return "none"
    return "unknown" if len(token) > 16 or _hashlike(token) else token


def id_form(value: object) -> str:
    """The form of an id as a category: ``uuid``, ``slug`` (the form of a CKAN name), ``other`` or ``none``."""
    if not isinstance(value, str) or not value:
        return "none"
    if _UUID.fullmatch(value):
        return "uuid"
    return "slug" if _SLUG.fullmatch(value) else "other"


def _texts(value: object) -> list[str]:
    values = value if isinstance(value, list) else [value]
    return [v.strip() for v in values if isinstance(v, str) and v.strip()]


def _statements(distribution: Mapping[str, Any]) -> dict[str, str]:
    """The licence statements of a distribution by where they stand: ``license.resource``, ``license.id``,
    ``license.label``, ``rights.label``, or ``license`` as a text."""
    found: dict[str, str] = {}
    license_ = distribution.get("license")
    if isinstance(license_, Mapping):
        for key in ("resource", "id", "label"):
            if isinstance(text := license_.get(key), str) and text.strip():
                found[f"license.{key}"] = text
    elif isinstance(license_, str) and license_.strip():
        found["license"] = license_
    rights = distribution.get("rights")
    if isinstance(rights, Mapping) and isinstance(text := rights.get("label"), str) and text.strip():
        found["rights.label"] = text
    return found


def licence_counts(statement: str, catalogue: LicenceCatalogue) -> str:
    """``known`` (``terms.yaml`` or ``spellings.yaml``), ``not_a_licence`` or ``unknown``."""
    normal = normal_statement(statement)
    if catalogue.is_not_a_licence(normal):
        return "not_a_licence"
    return "known" if normal in catalogue.by_statement else "unknown"


def robots_counts(status: int | None, body: bytes) -> dict[str, Any]:
    """Of ``robots.txt``: its status, the Crawl-delay it names and whether a Disallow closes ``/`` or ``/api/``."""
    text = body.decode("utf-8", "replace") if status == 200 else ""
    delays = [float(found) for found in _CRAWL_DELAY.findall(text)]
    paths = _DISALLOW.findall(text)
    return {"status": status if status is not None else "none", "crawl_delay": max(delays, default=None),
            "disallow_all": "/" in paths, "disallow_api": any(p and "/api/hub/search/".startswith(p) for p in paths)}


@dataclass
class Listing:
    """What the datasets of the listing hold, counted; the ids and identifiers stay in this process."""

    catalogue: LicenceCatalogue
    datasets: int = 0
    distributions: int = 0
    counts: dict[str, Counter[str]] = field(default_factory=dict)
    publishers: Counter[str] = field(default_factory=Counter)
    #: Every value a find of the database could be named by: the id, each identifier, each ADMS identifier.
    names: dict[str, set[int]] = field(default_factory=dict)
    ids: list[str] = field(default_factory=list)

    def add(self, key: str, value: object) -> None:
        self.counts.setdefault(key, Counter())[str(value)] += 1


def dataset_counts(listing: Listing, dataset: Mapping[str, Any]) -> None:
    """Count one dataset of the search into ``listing`` (plan §9, the fields of §3)."""
    number = listing.datasets
    listing.datasets += 1
    for key in dataset:
        listing.add("fields", _name(key))
    dataset_id = dataset.get("id")
    listing.add("id_form", id_form(dataset_id))
    if isinstance(dataset_id, str) and dataset_id:
        listing.ids.append(dataset_id)
        listing.names.setdefault(dataset_id, set()).add(number)
    identifiers = _texts(dataset.get("identifier"))
    adms = [text for item in dataset.get("adms_identifier") or () if isinstance(item, Mapping)
            for text in _texts(item.get("identifier"))]
    listing.add("identifier", "yes" if identifiers else "none")
    listing.add("identifier_form", id_form(identifiers[0]) if identifiers else "none")
    listing.add("identifier_is_id", "yes" if dataset_id in identifiers else "no")
    listing.add("adms_identifier", "yes" if adms else "none")
    for text in (*identifiers, *adms):
        listing.names.setdefault(text, set()).add(number)
    listing.add("title", "yes" if localized(dataset.get("title")) else "none")
    publisher = dataset.get("publisher")
    name = localized(publisher.get("name")) if isinstance(publisher, Mapping) else localized(publisher)
    listing.add("publisher", type(publisher).__name__ if name else "none")
    if name:
        plain = _PUBLISHER.sub("", name)[:60]
        listing.publishers["unknown" if _hashlike(plain.replace(" ", "")) else plain] += 1
        listing.add("publisher_edge_blanks", "yes" if name != name.strip() else "no")
    listing.add("statistik_austria", "yes" if name and _STATISTIK_AUSTRIA.search(name) else "no")
    catalog = dataset.get("catalog")
    listing.add("catalog", "yes" if isinstance(catalog, Mapping) and catalog.get("id") else "none")
    spatial = dataset.get("spatial")
    geometries = [geometry_of(item) for item in (spatial if isinstance(spatial, list) else [spatial]) if item]
    places = [item for item in dataset.get("spatial_resource") or () if isinstance(item, Mapping)]
    listing.add("spatial", "geometry" if any(geometries) else "place" if places else "none")
    temporal = [item for item in dataset.get("temporal") or () if isinstance(item, Mapping)]
    listing.add("temporal", ("both" if temporal[0].get("gte") and temporal[0].get("lte") else "one")
                if temporal else "none")
    modified = dataset.get("modified")
    listing.add("modified", _year(modified))
    listing.add("landing_page", "yes" if dataset.get("landing_page") else "none")
    listing.add("access_right", "yes" if dataset.get("access_right") else "none")
    listing.add("categories", "yes" if dataset.get("categories") else "none")
    statements: list[str] = []
    distributions = [d for d in dataset.get("distributions") or () if isinstance(d, Mapping)]
    listing.add("distributions", min(len(distributions), 10) if distributions else 0)
    for distribution in distributions:
        listing.distributions += 1
        name = format_name(distribution.get("format"))
        listing.add("format", name)
        media = distribution.get("media_type")
        kind = resource_kind(None if name in ("none", "unknown") else name, media if isinstance(media, str) else None)
        listing.add("kind", kind or "none")
        listing.add("download_url", "yes" if _texts(distribution.get("download_url")) else "none")
        listing.add("access_url", "yes" if _texts(distribution.get("access_url")) else "none")
        found = _statements(distribution)
        for where, text in found.items():
            listing.add(f"licence {where}", licence_counts(text, listing.catalogue))
        if not found:
            listing.add("licence none", "none")
        chosen = found.get("license.resource") or found.get("license.label") or found.get("license")
        if chosen is not None:
            statements.append(chosen)
            ref = listing.catalogue.by_statement.get(normal_statement(chosen))
            if ref is not None:
                listing.add("licence_ref", ref)
    grades = {licence_counts(text, listing.catalogue) for text in statements} - {"not_a_licence"}
    listing.add("dataset_licence", "none" if not grades else "known" if grades == {"known"} else "unknown")


def _year(value: object) -> str:
    if not isinstance(value, str) or not value.strip():
        return "none"
    try:
        return str(datetime.fromisoformat(value.strip().replace("Z", "+00:00")).year)
    except ValueError:
        return "unreadable"


@dataclass
class Stage:
    """The part of the probe under way, named in the line of an abort: ``setup``, ``search``, ``paging``, ``list``,
    ``db``."""

    part: str = "setup"


def _place(filename: str, line: int | None) -> str:
    """``filename`` from the package on (``earthx/…``, or the part after ``site-packages/``), else its last part."""
    path = filename.replace("\\", "/")
    for marker in ("/site-packages/", "/earthx/"):
        if marker in path:
            rest = path.rsplit(marker, 1)[1]
            path = rest if marker == "/site-packages/" else f"earthx/{rest}"
            break
    else:
        path = path.rsplit("/", 1)[-1]
    return f"{path}:{line}"


def abort_line(error: BaseException, part: str) -> str:
    """The line of an abort: the class of the error, where it was raised (file and line; the last line of this module
    as well, where it was raised elsewhere) and the part of the probe. Never the message, which may quote an address or a
    value."""
    frames = traceback.extract_tb(error.__traceback__)
    if not frames:
        return f"piveau-Probe abgebrochen: {type(error).__name__}, Teil {part}"
    where = _place(frames[-1].filename, frames[-1].lineno)
    own = next((f for f in reversed(frames) if f.filename.replace("\\", "/").endswith("/discovery/piveau_probe.py")),
               None)
    if own is not None and own is not frames[-1]:
        where += f" (aus {_place(own.filename, own.lineno)})"
    return f"piveau-Probe abgebrochen: {type(error).__name__} in {where}, Teil {part}"


def matches(names: Mapping[str, set[int]], keys: Iterable[tuple[str, str | None]]) -> dict[str, int]:
    """How many finds of the database one dataset of the listing names, by their key or their DCAT identifier:
    ``unique`` exactly one dataset (by ``id``, an identifier or an ADMS identifier), ``ambiguous`` several, ``none``
    none."""
    counts = Counter[str]()
    for key, identifier in keys:
        found = set(names.get(key, ()))
        if identifier:
            found |= names.get(identifier, set())
        counts["unique" if len(found) == 1 else "ambiguous" if found else "none"] += 1
    return {name: counts[name] for name in ("unique", "ambiguous", "none")}


@dataclass
class _Asker:
    fetch: Callable[..., Any]
    deadline: float
    clock: Callable[[], float]
    sleep: Callable[[float], Any] = asyncio.sleep
    codes: dict[str, Counter[str]] = field(default_factory=dict)
    shapes: dict[str, Counter[str]] = field(default_factory=dict)
    bytes: Counter[str] = field(default_factory=Counter)

    async def get(self, part: str, url: str) -> tuple[int | None, bytes]:
        """Status and body of one request; ``(None, b"")`` without an answer. Waits where the address is busy."""
        codes = self.codes.setdefault(part, Counter())
        waits = iter(ADDRESS_WAITS)
        while True:
            if self.clock() >= self.deadline:
                codes["deadline"] += 1
                return None, b""
            try:
                answer = await self.fetch(url)
            except Unanswered as error:
                wait = next(waits, None) if error.reason == "address_busy" else None
                if wait is not None and self.clock() + wait < self.deadline:
                    codes["address_busy_wait"] += 1
                    await self.sleep(wait)
                    continue
                codes[error.reason] += 1
                return None, b""
            break
        codes["ok" if answer.status == 200 else f"status_{answer.status}"] += 1
        self.bytes[part] += len(answer.body)
        if answer.status == 200:
            self.shapes.setdefault(part, Counter())[answer_shape(answer.body)] += 1
        return answer.status, answer.body

    async def result(self, part: str, url: str) -> Mapping[str, Any] | None:
        """The ``result`` of a JSON answer of the search, or ``None``."""
        status, body = await self.get(part, url)
        if status != 200:
            return None
        try:
            document = json.loads(body)
            result = document["result"]
        except (ValueError, KeyError, TypeError, RecursionError):
            self.codes[part]["unreadable"] += 1
            return None
        return result if isinstance(result, Mapping) else None


def _results(result: Mapping[str, Any] | None) -> list[Mapping[str, Any]]:
    return [r for r in (result or {}).get("results") or () if isinstance(r, Mapping)]


def _pit(result: Mapping[str, Any]) -> str | None:
    value = next((v for k, v in result.items() if isinstance(k, str) and k.lower() in ("pitid", "pit_id", "pit")), None)
    return value if isinstance(value, str) and value else None


def _count(value: object) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else 0


def _facets(result: Mapping[str, Any]) -> dict[str, Any]:
    """Per facet its items, the largest and the sum of their counts, and how many datasets its items that name
    Statistik Austria (by title or id) count (plan F9)."""
    facets: dict[str, Any] = {}
    for facet in result.get("facets") or ():
        if not isinstance(facet, Mapping):
            continue
        items = [item for item in facet.get("items") or () if isinstance(item, Mapping)]
        counts = [_count(item.get("count")) for item in items]
        named = [_count(item.get("count")) for item in items
                 if any(isinstance(text, str) and _STATISTIK_AUSTRIA.search(text)
                        for text in (item.get("id"), localized(item.get("title"))))]
        facets[_name(facet.get("id"))] = {"items": len(counts), "largest": max(counts, default=0), "sum": sum(counts),
                                          "statistik_austria": sum(named) if named else "none"}
    return dict(sorted(facets.items())[:30])


async def _ways(asker: _Asker, total: int) -> dict[str, Any]:
    """The ways of paging, each by one or two requests (plan §4)."""
    ways: dict[str, Any] = {}
    page = WINDOW // LIMIT
    deep = await asker.result("deep_page", f"{SEARCH}?{query({'filters': 'dataset', 'limit': LIMIT, 'page': page})}")
    ways["deep_page"] = {"asked": total > WINDOW, "results": len(_results(deep)) if deep is not None else "none"}
    scroll = await asker.result("scroll", f"{SEARCH}?{query({'filters': 'dataset', 'limit': 10, 'scroll': 'true'})}")
    scroll_id = (scroll or {}).get("scrollId")
    ways["scroll"] = {"scroll_id": isinstance(scroll_id, str) and bool(scroll_id), "results": len(_results(scroll))}
    if isinstance(scroll_id, str) and scroll_id:
        more = await asker.result("scroll", f"{BASE}/api/hub/search/scroll?{query({'scrollId': scroll_id})}")
        ways["scroll"]["next"] = len(_results(more)) if more is not None else "none"
    status, body = await asker.get("ckan_path", f"{BASE}/api/hub/search/ckan/package_search?{query({'rows': 1})}")
    try:
        document = json.loads(body) if status == 200 else None
    except (ValueError, RecursionError):
        document = None
    result = document.get("result") if isinstance(document, Mapping) else None
    first = (result.get("results") or [None])[0] if isinstance(result, Mapping) else None
    ways["ckan_path"] = {"status": status if status is not None else "none",
                         "success": isinstance(document, Mapping) and document.get("success") is True,
                         "count": isinstance(result, Mapping) and isinstance(result.get("count"), int),
                         "resources": isinstance(first, Mapping) and isinstance(first.get("resources"), list)}
    return ways


async def _listing(asker: _Asker, listing: Listing) -> dict[str, Any]:
    """Read the listing: by ``searchAfter`` sorted by ``id`` while its order holds, else by pages up to the window."""
    base = {"filters": "dataset", "limit": LIMIT, "sort": "id+asc"}
    first = await asker.result("listing", f"{SEARCH}?{query({**base, 'searchAfter': 'true'})}")
    pit = _pit(first) if first is not None else None
    way, order, pages, last = "search_after", "kept", 0, None
    result = first
    while result is not None:
        page = _results(result)
        ids = [r.get("id") for r in page if isinstance(r.get("id"), str)]
        if ids != sorted(ids) or (last is not None and ids and ids[0] <= last):
            order = "broken"
        for dataset in page:
            dataset_counts(listing, dataset)
        pages += 1
        if not page or not ids or pit is None or order == "broken":
            break
        last = ids[-1]
        params = {**base, "searchAfter": "true", "pitId": pit, "searchAfterSort": last}
        result = await asker.result("listing", f"{SEARCH}?{query(params)}")
        pit = (_pit(result) or pit) if result is not None else pit
    if pit is None or order == "broken":
        way = "pages"
        listing.datasets, listing.distributions = 0, 0
        listing.counts.clear()
        listing.publishers.clear()
        listing.names.clear()
        listing.ids.clear()
        pages = 0
        for number in range(WINDOW // LIMIT):
            result = await asker.result("listing", f"{SEARCH}?{query({**base, 'page': number})}")
            page = _results(result)
            for dataset in page:
                dataset_counts(listing, dataset)
            pages += 1
            if len(page) < LIMIT:
                break
    return {"way": way, "order": order, "pit": pit is not None, "pages": pages}


def database_counts(conn: psycopg.Connection, listing: Listing) -> dict[str, Any]:
    """The runs, finds and listed entries of ``data-gv-at``, and how many of its finds the listing names."""
    with conn.cursor() as cur:
        cur.execute("SELECT status, count(*) FROM public.earthx_harvest_run WHERE source_id = %s GROUP BY 1",
                    (SOURCE_ID,))
        runs = {_name(status): n for status, n in cur.fetchall()}
        cur.execute("SELECT state, count(*) FROM public.earthx_record_state WHERE source_id = %s GROUP BY 1",
                    (SOURCE_ID,))
        finds = {_name(state): n for state, n in cur.fetchall()}
        cur.execute("SELECT state, count(*) FROM public.earthx_listed_entry WHERE source_id = %s GROUP BY 1",
                    (SOURCE_ID,))
        entries = {_name(state): n for state, n in cur.fetchall()}
        cur.execute("SELECT source_key, extracted->>'identifier' FROM public.earthx_record_state"
                    " WHERE source_id = %s AND state <> 'gone'", (SOURCE_ID,))
        keys = cur.fetchall()
        cur.execute("SELECT count(*) FROM public.earthx_listed_entry e WHERE e.source_id = %s AND NOT EXISTS"
                    " (SELECT 1 FROM public.earthx_record_state s WHERE s.source_id = e.source_id"
                    " AND s.source_key = e.source_key)", (SOURCE_ID,))
        orphans = cur.fetchone()[0]
    return {"runs": runs, "finds": finds, "entries": entries, "entries_without_find": orphans,
            "match": matches(listing.names, keys)}


async def probe(open_gateway: OpenGateway, hosts: Mapping[str, HostLimit], deadline: float,
                catalogue: LicenceCatalogue, *, clock: Callable[[], float] = time.monotonic,
                sleep: Callable[[float], Any] = asyncio.sleep, stage: Stage | None = None,
                ) -> tuple[dict[str, Any], Listing]:
    """The counts of the module doc without the database; ``stage`` follows the part under way."""
    stage = stage if stage is not None else Stage()
    policy = replace(display_policy(frozenset({HOST}), hosts, probe=True, max_bytes=MAX_BYTES), log_paths=False)
    listing = Listing(catalogue)
    async with open_gateway(policy) as gateway:
        stage.part = "search"
        asker = _Asker(gateway_fetch(gateway, KIND), deadline, clock, sleep)
        status, body = await asker.get("robots", f"{BASE}/robots.txt")
        document: dict[str, Any] = {"robots": robots_counts(status, body)}
        head = await asker.result("count", f"{SEARCH}?{query({'filters': 'dataset', 'limit': 0})}")
        total = int((head or {}).get("count") or 0)
        document["search"] = {"count": total, "result_keys": sorted(_name(k) for k in head or {})[:20],
                              "facets": _facets(head or {})}
        since = (datetime.now(UTC) - timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%SZ")
        changed = {"filters": "dataset", "limit": 0, "minDate": since, "dateType": "modified"}
        recent = await asker.result("recent", f"{SEARCH}?{query(changed)}")
        document["search"]["modified_7_days"] = int((recent or {}).get("count") or 0) if recent is not None else "none"
        stage.part = "paging"
        document["ways"] = await _ways(asker, total)
        stage.part = "list"
        document["listing"] = await _listing(asker, listing)
        pages = Counter[str]()
        for dataset_id in listing.ids[:2]:
            status, body = await asker.get("page", PAGE_FORM.replace("{id}", dataset_id))
            pages[f"{status}_{answer_shape(body)}" if status == 200 else f"status_{status}"] += 1
        document["catalogue_page"] = dict(pages)
        document["requests"] = {part: dict(sorted(c.items())) for part, c in sorted(asker.codes.items())}
        document["shapes"] = {part: dict(sorted(c.items())) for part, c in sorted(asker.shapes.items())}
        document["kilobytes"] = {part: n // 1024 for part, n in sorted(asker.bytes.items())}
    document["datasets"] = listing.datasets
    document["distributions"] = listing.distributions
    document["complete"] = listing.datasets >= total > 0
    document["counts"] = {key: dict(c.most_common(15)) for key, c in sorted(listing.counts.items())}
    document["publishers"] = {"distinct": len(listing.publishers), "top": dict(listing.publishers.most_common(8))}
    return document, listing


def _print(document: Mapping[str, Any]) -> None:
    def line(text: str) -> None:
        print(text, flush=True)

    line(f"robots.txt: {document['robots']}")
    search = document["search"]
    line(f"Suche: {search['count']} Datensaetze, geaendert in 7 Tagen {search['modified_7_days']}, Felder der Antwort "
         f"{search['result_keys']}")
    line(f"Facetten: {search['facets']}")
    line(f"Wege: {document['ways']}")
    line(f"Liste: {document['listing']}, gelesen {document['datasets']} Datensaetze, {document['distributions']} "
         f"Distributionen, vollstaendig {document['complete']}")
    for key, counts in document["counts"].items():
        line(f"  {key}: {counts}")
    line(f"Herausgeber: {document['publishers']}")
    line(f"Katalogseite ({PAGE_FORM.replace(BASE, '').replace('{id}', '<id>')}): {document['catalogue_page'] or '-'}")
    line(f"Datenbank: {document.get('database', 'nicht gelesen')}")
    line(f"Anfragen je Teil: {document['requests']}")
    line(f"Form der Antworten je Teil: {document['shapes']}")
    line(f"KB je Teil: {document['kilobytes']}")


def _parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m earthx.discovery.piveau_probe", description=__doc__.splitlines()[0])
    parser.add_argument("--json", type=Path, default=None, help="also write the counts as JSON (no addresses)")
    parser.add_argument("--minutes", type=float, default=15.0, help="stop asking after this many minutes, up to 25")
    parser.add_argument("--no-database", action="store_true", help="do not read the database")
    args = parser.parse_args(argv)
    if not 0 < args.minutes <= 25:
        parser.error("--minutes lies above 0 and at most 25")
    return args


def main(argv: list[str] | None = None, open_gateway: OpenGateway = Gateway) -> int:
    args = _parse_args(sys.argv[1:] if argv is None else argv)
    configure_logging()
    # The output goes to Otto: the lines of each request stay out of it.
    logging.getLogger("earthx.gateway").setLevel(logging.WARNING)
    stage = Stage()
    try:
        user_agent_from_env()
        hosts = registry().host_limits
        catalogue = load_licences(read_sources().keys())
        document, listing = asyncio.run(probe(open_gateway, hosts, time.monotonic() + 60 * args.minutes, catalogue,
                                              stage=stage))
    except Exception as error:  # class and place only: a message may quote an address
        line = abort_line(error, stage.part)
        print(line, flush=True)
        _write(args.json, {"aborted": line})
        return 1 if isinstance(error, ConfigError) or stage.part == "setup" else 4
    code = 0
    if not args.no_database:
        stage.part = "db"
        try:
            with psycopg.connect("", connect_timeout=10) as conn:
                conn.read_only = True
                document["database"] = database_counts(conn, listing)
                conn.rollback()
        except psycopg.Error as error:
            document["database"] = f"nicht lesbar ({type(error).__name__})"
        except Exception as error:  # the counts of the search stay; the abort of the db part is named
            document["database"] = abort_line(error, stage.part)
            code = 4
    _print(document)
    _write(args.json, document)
    return code


def _write(path: Path | None, document: Mapping[str, Any]) -> None:
    if path is not None:
        path.write_text(json.dumps(document, indent=1, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
