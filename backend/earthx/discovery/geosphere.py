"""Fetch and extract for the Dataset API of GeoSphere Austria (M5-21 plan §4; adr/0023 §4.1, adr/0025 §5.2).

``/v1/datasets`` is one object: the path of each resource (``/grid/historical/spartacus-v2-1d-1km``) to its type, mode,
response formats and address. It has no ETag (adr/0025 §3): every run reads it whole and decides by the hash of each
find. Title, time and parameters stand only in ``<resource>/metadata``, one request per resource, built from the
source's own endpoint and the path, never from an address in the answer. The API allows 240 requests an hour, so its
host keeps 16 s between requests (``hosts.yaml``); one find per page lets the run renew its hold on the source after
every resource. A resource without metadata (404, 410) is a find without a title, not the end of the run.

The field names are [S], from the documentation (``Geosphere-Austria/dataset-api-docs``), until Otto's capture (plan §8).
"""

from __future__ import annotations

import re
from collections.abc import AsyncIterator, Mapping
from typing import Any

from earthx.catalog.categories import Evidence, category_of
from earthx.catalog.listed import listed_keywords
from earthx.catalog.sources import GeosphereFilter, SourceConfig
from earthx.discovery.extract import Extracted, Invalid, ShapeError, text_of
from earthx.discovery.links import LinkRank, choose_link
from earthx.discovery.stac import Fetch, StacListing
from earthx.gateway import UpstreamError

__all__ = ["PUBLISHER", "extract_resource", "resource_key", "resource_pages"]

PUBLISHER = "GeoSphere Austria"
_PATH = re.compile(r"/(?P<type>[a-z]+)/(?P<mode>[a-z]+)/(?P<id>[a-z0-9][a-z0-9-]{0,127})")
#: Types whose resources are grids; the others (``timeseries``, ``station``) are tables of values per place.
_GRID_TYPES = frozenset({"grid"})
MAX_PARAMETERS = 40
MAX_KEYWORDS = 20


def resource_key(path: object) -> str | None:
    """``<type>.<mode>.<id>`` of a resource path, or ``None`` where the path has another form."""
    match = _PATH.fullmatch(path) if isinstance(path, str) else None
    return None if match is None else f"{match['type']}.{match['mode']}.{match['id']}"


async def resource_pages(
    fetch: Fetch, source: SourceConfig, listing: StacListing
) -> AsyncIterator[list[tuple[str | None, Any]]]:
    """Each resource of the chosen modes as a page of one ``(key, {"listing": …, "metadata": …})``."""
    assert isinstance(source.filter, GeosphereFilter)
    response = await fetch(f"{source.endpoint}/datasets")
    if response.status_code != 200:
        raise ShapeError(f"the dataset list answered {response.status_code}")
    try:
        body = response.json()
    except ValueError:
        raise ShapeError("the dataset list is no JSON") from None
    if not isinstance(body, dict):
        raise ShapeError("the dataset list is no object of resources")
    for path, entry in sorted(body.items(), key=lambda item: str(item[0])):
        key = resource_key(path)
        if key is None or not isinstance(entry, dict):
            yield [(None, entry)]
            continue
        if key.split(".")[1] not in source.filter.modes:
            continue
        yield [(key, {"listing": entry, "metadata": await _metadata(fetch, f"{source.endpoint}{path}/metadata")})]
    listing.complete = True


async def _metadata(fetch: Fetch, url: str) -> Any:
    try:
        response = await fetch(url)
    except UpstreamError as error:
        if error.status_code in (404, 410):
            return None
        raise
    if response.status_code != 200:
        return None
    try:
        return response.json()
    except ValueError:
        return None


def _parameters(metadata: Mapping[str, Any]) -> list[tuple[str, str | None]]:
    """``(name, unit)`` of each parameter, the long name where there is one."""
    raw = metadata.get("parameters")
    found = []
    for parameter in raw[:MAX_PARAMETERS] if isinstance(raw, list) else ():
        if isinstance(parameter, dict):
            name = text_of(parameter.get("long_name")) or text_of(parameter.get("name"))
            if name is not None:
                found.append((name[:120], (text_of(parameter.get("unit")) or "")[:20] or None))
    return found


def _time(value: object) -> str | None:
    text = text_of(value)
    return text if text is not None and len(text) <= 40 else None


def extract_resource(
    key: str, document: Mapping[str, Any], source: SourceConfig, shared: frozenset[str] = frozenset()
) -> Extracted:
    """The intermediate form of one resource, or :class:`Invalid` with its reason."""
    assert isinstance(source.filter, GeosphereFilter)
    metadata = document.get("metadata")
    listing = document.get("listing")
    if not isinstance(metadata, dict) or not isinstance(listing, dict):
        raise Invalid("no_title")
    title = text_of(metadata.get("title"))
    if title is None:
        raise Invalid("no_title")
    kind, mode, resource_id = key.split(".", 2)
    page = source.catalog_page.replace("{id}", resource_id) if source.catalog_page else None
    chosen = choose_link([(LinkRank.CATALOGUE_PAGE, page)], shared)
    if chosen is None:
        raise Invalid("no_link")
    parameters = _parameters(metadata)
    frequency = text_of(metadata.get("frequency"))
    facts = [f"Type {kind}", f"mode {mode}"] + ([f"frequency {frequency[:20]}"] if frequency else [])
    described = ", ".join(facts) + "."
    if parameters:
        described += " Parameters: " + "; ".join(f"{n} ({u})" if u else n for n, u in parameters) + "."
    raw_keywords = [name for name, _ in parameters][:MAX_KEYWORDS]
    category = category_of(Evidence(keywords=tuple(raw_keywords)))
    start, end = _time(metadata.get("start_time")), _time(metadata.get("end_time"))
    statement = source.filter.licence_statement
    licence = text_of(metadata.get("license"))
    return Extracted(
        source_key=key,
        title=title,
        description=described,
        publisher=PUBLISHER,
        doi=None,
        licence_statements=tuple(dict.fromkeys(s for s in (licence, statement) if s)),
        # Where the box of a grid stands in the metadata, and in which order, is not settled yet (plan §4): the state
        # of the source is the extent until Otto's capture shows it.
        bbox=None,
        geometry=None,
        spatial_text=None,
        extent_known=False,
        temporal=None if start is None and end is None else (start, end),
        data_kind="raster" if kind in _GRID_TYPES else "table",
        # A query API, no file: the data come by a request with an area and a time (adr/0023 §4.1).
        delivery="service",
        account="none",
        category=category,
        keywords=listed_keywords(raw_keywords, category),
        themes=(),
        identifier=None,
        source_url=chosen[0],
        source_rank=int(chosen[1]),
        landing_url=chosen[0],
        distributions=(),
    )
