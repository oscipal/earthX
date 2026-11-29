"""Fetch and extract for the STAC Index, a register of STAC catalogues (M5-21 plan §3.1; adr/0025 §5.2 "Stufe 0").

The index lists catalogues, not datasets: a find here is a STAC API or a static catalogue that could become a source.
It never becomes a listed entry; :mod:`earthx.discovery.registers` reads the root of each and writes a source
candidate. ``/api/catalogs`` is one page with a weak ETag that answers 304 (adr/0025 §3), asked with its stored
validators like a listing of a STAC API on one page. It is undocumented: a page of another shape ends the run with
``shape`` and touches no find.
"""

from __future__ import annotations

import re
from collections.abc import AsyncIterator, Mapping
from dataclasses import asdict, dataclass
from typing import Any

from earthx.catalog.harvest_store import ListValidators
from earthx.catalog.sources import SourceConfig
from earthx.discovery.extract import Invalid, ShapeError, text_of
from earthx.discovery.links import link_problem, url_parts
from earthx.discovery.stac import Fetch, StacListing

__all__ = [
    "ACCESS",
    "LISTING_PATH",
    "MAX_SUMMARY_CHARS",
    "RegisteredCatalog",
    "catalog_key",
    "catalog_url",
    "extract_catalog",
    "index_pages",
]

LISTING_PATH = "/api/catalogs"
#: The access levels the index names; anything else is kept as ``unknown``, never guessed as public.
ACCESS = frozenset({"public", "protected", "private"})
MAX_SUMMARY_CHARS = 1000
_KEY = re.compile(r"[a-z0-9][a-z0-9-]{0,127}")


@dataclass(frozen=True, slots=True)
class RegisteredCatalog:
    """The intermediate form of a catalogue the index lists: what it says, nothing read at the catalogue itself."""

    source_key: str
    title: str
    summary: str
    url: str
    #: ``api`` or ``static`` as the index says it; the root decides later whether that holds (plan §3.2).
    kind: str
    access: str
    updated: str | None
    #: What the harvest's bookkeeping asks of every intermediate form; a catalogue has no extent and no link "Source".
    extent_known: bool = True
    source_rank: int = 3
    link_candidates: tuple[tuple[int, str], ...] = ()

    @property
    def source_url(self) -> str:
        return self.url

    def to_document(self) -> dict[str, Any]:
        document = asdict(self)
        for field in ("extent_known", "source_rank", "link_candidates"):
            del document[field]
        return document


def catalog_url(value: object) -> str | None:
    """An ``https`` address of a catalogue without query and fragment, without a trailing ``/``; the root of a host is
    allowed here (a STAC API often lives there), unlike for the link "Source"."""
    if link_problem(value) not in (None, "start_page"):
        return None
    assert isinstance(value, str)
    parts = url_parts(value)
    if parts is None or parts[2] or parts[3]:
        return None
    return value.rstrip("/") if parts[1].strip("/") else f"https://{parts[0]}"


def catalog_key(entry: object) -> str | None:
    """The slug of an entry, else its numeric id, if it can be a key."""
    if not isinstance(entry, dict):
        return None
    slug = entry.get("slug")
    if isinstance(slug, str) and _KEY.fullmatch(slug):
        return slug
    number = entry.get("id")
    if isinstance(number, int) and not isinstance(number, bool) and 0 <= number < 10**9:
        return str(number)
    return None


async def index_pages(
    fetch: Fetch, source: SourceConfig, known: ListValidators | None, listing: StacListing
) -> AsyncIterator[list[tuple[str | None, Any]]]:
    """The one page of the index as ``(key, entry)``; a ``304`` on the stored validators ends it unchanged."""
    headers: dict[str, str] = {}
    if known is not None and known.etag:
        headers["if-none-match"] = known.etag
    elif known is not None and known.last_modified:
        headers["if-modified-since"] = known.last_modified
    response = await fetch(f"{source.endpoint}{LISTING_PATH}", headers=headers or None)
    if response.status_code == 304 and headers:
        listing.not_modified = True
        return
    if response.status_code != 200:
        raise ShapeError(f"the index answered {response.status_code}")
    try:
        body = response.json()
    except ValueError:
        raise ShapeError("the index is no JSON") from None
    if not isinstance(body, list):
        raise ShapeError("the index is no list of catalogues")
    listing.validators = ListValidators(response.headers.get("etag"), response.headers.get("last-modified"))
    yield [(catalog_key(entry), entry) for entry in body]
    listing.complete = True


def extract_catalog(
    key: str, entry: Mapping[str, Any], source: SourceConfig, shared: frozenset[str] = frozenset()
) -> RegisteredCatalog:
    """The intermediate form of one entry of the index, or :class:`Invalid` with its reason."""
    del source, shared
    title = text_of(entry.get("title"))
    if title is None:
        raise Invalid("no_title")
    url = catalog_url(entry.get("url"))
    if url is None:
        raise Invalid("no_link")
    is_api = entry.get("isApi")
    if not isinstance(is_api, bool):
        raise Invalid("shape")
    access = entry.get("access")
    updated = text_of(entry.get("updated"))
    return RegisteredCatalog(
        source_key=key,
        title=title[:300],
        summary=(text_of(entry.get("summary")) or "")[:MAX_SUMMARY_CHARS],
        url=url,
        kind="api" if is_api else "static",
        access=access if access in ACCESS else "unknown",
        updated=updated if updated is not None and len(updated) <= 40 else None,
    )
