"""Fetch and extract for the Dataset API of GeoSphere Austria (M5-21 plan §4; adr/0023 §4.1, adr/0025 §5.2).

``/v1/datasets`` is one object: the path of each resource (``/grid/historical/spartacus-v2-1d-1km``) to its type, mode,
response formats and address. It has no ETag (adr/0025 §3): every run reads it whole and decides by the hash of each
find. Title, time and parameters stand only in ``<resource>/metadata``, one request per resource, built from the
source's own endpoint and the path, never from an address in the answer. The API allows 240 requests an hour, so its
host keeps 16 s between requests (``hosts.yaml``); one find per page lets the run renew its hold on the source after
every resource. A resource without metadata (404, 410) is a find without a title, not the end of the run.

The field names were checked at Otto's capture of 28.11.2026 (plan §8): 69 resources (grid 28, timeseries 28, station
13); the metadata of a grid carry ``title``, ``frequency``, ``start_time``, ``end_time``, ``parameters`` (``name``,
``long_name``, ``desc``, ``unit``), ``bbox`` with ``crs``, ``spatial_resolution_m``; those of a station type
``stations`` with ``lat`` and ``lon`` and no ``bbox``. No resource names a licence.
"""

from __future__ import annotations

import re
from collections.abc import AsyncIterator, Mapping
from typing import Any

from earthx.catalog.categories import Evidence, category_of
from earthx.catalog.listed import listed_keywords
from earthx.catalog.sources import GeosphereFilter, SourceConfig
from earthx.discovery.extract import Extracted, Invalid, ShapeError, bbox_of, text_of
from earthx.discovery.links import LinkRank, choose_link
from earthx.discovery.stac import Fetch, StacListing
from earthx.gateway import UpstreamError

__all__ = ["PUBLISHER", "extract_resource", "resource_key", "resource_pages"]

PUBLISHER = "GeoSphere Austria"
_PATH = re.compile(r"/(?P<type>[a-z]+)/(?P<mode>[a-z]+)/(?P<id>[a-z0-9][a-z0-9-]{0,127})")
#: Types whose resources are grids; the others (``timeseries``, ``station``) are tables of values per place.
_GRID_TYPES = frozenset({"grid"})
MAX_PARAMETERS = 40
MAX_STATIONS = 5000
#: West, south, east, north of Austria with a margin. The capture shows the four numbers of ``bbox`` but not their order;
#: the API asks a box as south, west, north, east [S]. Of the two orders only the one whose box meets Austria is taken
#: (the two cannot both: latitudes of Austria are no longitudes of it), else none.
_AUSTRIA = (8.0, 45.5, 18.5, 50.0)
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


def _meets_austria(box: tuple[float, float, float, float]) -> bool:
    west, south, east, north = box
    return west <= _AUSTRIA[2] and east >= _AUSTRIA[0] and south <= _AUSTRIA[3] and north >= _AUSTRIA[1]


def _grid_box(value: object) -> tuple[float, float, float, float] | None:
    """The box of ``bbox`` in degrees, in the one order that meets Austria; ``None`` where neither or no box."""
    if not isinstance(value, list) or len(value) != 4:
        return None
    a, b, c, d = value
    found = {box for box in (bbox_of([b, a, d, c]), bbox_of([a, b, c, d])) if box is not None and _meets_austria(box)}
    return found.pop() if len(found) == 1 else None


def _station_box(stations: object) -> tuple[float, float, float, float] | None:
    """The box around the stations; ``lat`` and ``lon`` are named, so no order is guessed."""
    if not isinstance(stations, list):
        return None
    points = [
        box
        for station in stations[:MAX_STATIONS]
        if isinstance(station, dict) and (box := bbox_of([station.get("lon"), station.get("lat")] * 2)) is not None
    ]
    if not points:
        return None
    return bbox_of(
        [min(p[0] for p in points), min(p[1] for p in points), max(p[2] for p in points), max(p[3] for p in points)]
    )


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
    resolution = metadata.get("spatial_resolution_m")
    facts = [f"Type {kind}", f"mode {mode}"] + ([f"frequency {frequency[:20]}"] if frequency else [])
    if isinstance(resolution, int) and not isinstance(resolution, bool) and 0 < resolution < 10**6:
        facts.append(f"resolution {resolution} m")
    described = ", ".join(facts) + "."
    if parameters:
        described += " Parameters: " + "; ".join(f"{n} ({u})" if u else n for n, u in parameters) + "."
    raw_keywords = [name for name, _ in parameters][:MAX_KEYWORDS]
    category = category_of(Evidence(keywords=tuple(raw_keywords)))
    start, end = _time(metadata.get("start_time")), _time(metadata.get("end_time"))
    statement = source.filter.licence_statement
    bbox = _grid_box(metadata.get("bbox")) if "stations" not in metadata else _station_box(metadata["stations"])
    return Extracted(
        source_key=key,
        title=title,
        description=described,
        publisher=PUBLISHER,
        doi=None,
        # The API names no licence per resource (capture): the statement of the source file, graded by Otto (F11).
        licence_statements=(statement,) if statement else (),
        bbox=bbox,
        geometry=None,
        spatial_text=None,
        extent_known=bbox is not None,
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
