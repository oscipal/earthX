"""A14b: what Otto's local check reads of the raster blocks of listed entries (plan ``a14-raster-dateien.md`` §10b, block
``a14b-raster``).

    python -m earthx.api.listed_raster_check [--sample 2]

Run by hand in the image of the tiler (``docker compose run --rm --no-deps tiler …``), never in CI: a tile of a file read
in place asks its source, through the same route, policy and places as the tiler. It prints numbers only:

* the raster blocks by state, those visible that wait for their check (A14a F8) or their values, and the blocks a tile
  can be drawn of (the entries that count for A22), by way, format and look;
* a sample of up to ``--sample`` entries of each way (copy and in place): for each, first a view of the map, the
  12 tiles (4 × 3) around the middle of its extent at a middle level asked at once, as a browser asks them, with the
  seconds until the last came, statuses and the requests GDAL made; the route holds them to the places of the host and
  its address. Then the tile at the middle at the first, a middle and the last level, cold and then warm, with status,
  seconds, KB and requests;
* per host (the store as ``store``): tiles, requests in all and per tile at most, the addresses its name resolves to and
  the places its policy allows, and whether its source sends ``Cache-Control: no-cache`` (QS-6: one ``HEAD`` per host
  through the gateway, with the policy and the places of the tiler; only the answer yes or no is kept, never a header);
* every number of requests splits into those that ask for the size of the file and those that read ranges;
* for each entry read in place, the tile at a middle level cold and warm with the switch of QS-6 on (the tiler ignores
  ``no-cache`` and keeps GDAL's memory of the address by the version of the block) and off (as before), each time from an
  empty memory of GDAL; and at the end what that memory did: hits, clearings by reason, the rate of hits, the size of GDAL's
  cache.

**No id, address, extent or URL** is printed; an entry of the sample is ``sample <n>``, an error names its class only.
Nothing here sets ``CPL_CURL_VERBOSE``: libcurl would write the headers, cookies and signed URLs of every request raw to
standard error. The requests are counted from GDAL's debug lines, which go to a counter and nowhere else.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
import time
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any

import morecantile
import rasterio.cache

from earthx.api.dependencies import cache_pool
from earthx.api.listed_raster_route import ListedRasters, listed_raster_tile, open_listed_rasters
from earthx.catalog.datasets import registry as dataset_registry
from earthx.catalog.display_checks import servable_sql
from earthx.catalog.display_store import RASTER_READY
from earthx.catalog.display_tiles import BlockAddress
from earthx.catalog.listed_raster import RasterLook
from earthx.gateway import CachingResolver, Gateway, host_of
from earthx.gateway.gdal import counting_gdal_lines, tiler_curl_cache_bytes
from earthx.objectstore.errors import StoreConfigError
from earthx.objectstore.results import Store
from earthx.readers.source_versions import SourceStats, SourceVersions, source_versions_from_env

__all__ = ["HostTally", "center_tile", "main", "view_tiles", "zooms_of"]

_TMS = morecantile.tms.get("WebMercatorQuad")
STORE = "store"


def zooms_of(block: BlockAddress) -> tuple[int, ...]:
    """The first, a middle and the last level of the block (A14a F6), each once."""
    low = block.min_zoom if block.min_zoom is not None else 0
    high = block.max_zoom if block.max_zoom is not None else low
    return tuple(sorted({low, (low + high) // 2, high}))


def center_tile(block: BlockAddress, z: int) -> tuple[int, int, int]:
    """The tile at the middle of the block's extent (across the antimeridian where west > east)."""
    if block.bounds is None:
        return z, 0, 0
    west, south, east, north = block.bounds
    lon = (west + east + (360.0 if west > east else 0.0)) / 2
    lon = lon - 360.0 if lon > 180.0 else lon
    tile = _TMS.tile(lon, (south + north) / 2, z)
    return tile.z, tile.x, tile.y


def view_tiles(block: BlockAddress, z: int) -> list[tuple[int, int, int]]:
    """The 12 tiles (4 × 3) of a view of the map around the middle of the block at level ``z``, inside the level."""
    _, cx, cy = center_tile(block, z)
    side = 2**z
    xs = sorted({min(max(cx + dx, 0), side - 1) for dx in (-2, -1, 0, 1)})
    ys = sorted({min(max(cy + dy, 0), side - 1) for dy in (-1, 0, 1)})
    return [(z, x, y) for y in ys for x in xs]


@dataclass
class HostTally:
    """What the tiles of one host cost: tiles, requests in all and per tile at most."""

    tiles: int = 0
    requests: int = 0
    most: int = 0
    statuses: dict[int, int] = field(default_factory=lambda: defaultdict(int))
    #: Whether the source answered a ``HEAD`` with ``Cache-Control: no-cache``; ``None`` where that was not asked or
    #: failed.
    no_cache: bool | None = None

    def add(self, status: int, requests: int) -> None:
        self.tiles += 1
        self.requests += requests
        self.most = max(self.most, requests)
        self.statuses[status] += 1


@dataclass(frozen=True, slots=True)
class Measured:
    """One tile: the status, the seconds, the bytes, the requests of GDAL and how many of them asked for the size."""

    status: int
    seconds: float
    size: int
    requests: int
    sizes: int

    @property
    def text(self) -> str:
        return (f"{self.status}, {self.seconds:.2f} s, {self.size / 1024:.1f} KB, {self.requests} Anfragen"
                f" ({self.sizes} Größe, {self.requests - self.sizes} Bereiche)")


_COUNTS = """
    SELECT r.mode, r.format, r.look, count(*)
    FROM public.earthx_listed_display d
    JOIN public.earthx_listed_entry e ON e.dataset_id = d.dataset_id
    JOIN public.earthx_display_raster r ON r.dataset_id = d.dataset_id AND r.version = d.version
    WHERE d.kind = 'raster' AND {condition}
    GROUP BY 1, 2, 3 ORDER BY 1, 2, 3
"""
_STATES = "SELECT state, count(*) FROM public.earthx_listed_display WHERE kind = 'raster' GROUP BY 1 ORDER BY 1"
_WAITING = (
    "SELECT count(*) FROM public.earthx_listed_display d WHERE d.kind = 'raster' AND d.state = 'display_visible'"
    " AND NOT " + RASTER_READY.format(d="d")
)
_SAMPLE = """
    SELECT d.dataset_id
    FROM public.earthx_listed_display d
    JOIN public.earthx_listed_entry e ON e.dataset_id = d.dataset_id
    JOIN public.earthx_display_raster r ON r.dataset_id = d.dataset_id AND r.version = d.version
    WHERE d.kind = 'raster' AND r.mode = %(mode)s AND {condition}
    ORDER BY random() LIMIT %(limit)s
"""


async def _rows(service: ListedRasters, sql: str, params: dict | None = None) -> list[tuple]:
    async with service.pool.connection() as conn, conn.cursor() as cur:
        await cur.execute(sql, params)
        return list(await cur.fetchall())


async def _counts(service: ListedRasters) -> list[str]:
    condition, params = servable_sql(service.terms, service.rules, service.blocked_hosts)
    lines = ["Raster-Blöcke je Zustand: " + (", ".join(f"{s} {n}" for s, n in await _rows(service, _STATES)) or "keine")]
    (waiting,) = (await _rows(service, _WAITING))[0]
    lines.append(f"sichtbar, aber ohne Werte der Fassung oder ungeprüfte Fassung (F8): {waiting}")
    drawable = await _rows(service, _COUNTS.format(condition=condition), dict(params))
    lines.append(f"Kacheln möglich (zählen für A22): {sum(row[3] for row in drawable)}")
    lines += [f"  {mode} {fmt} {look}: {n}" for mode, fmt, look, n in drawable]
    return lines


async def _sample(service: ListedRasters, per_way: int) -> list[str]:
    condition, params = servable_sql(service.terms, service.rules, service.blocked_hosts)
    picked: list[str] = []
    for mode in ("convert", "direct"):
        rows = await _rows(service, _SAMPLE.format(condition=condition), {**params, "mode": mode, "limit": per_way})
        picked += [row[0] for row in rows]
    return picked


async def _measure(service: ListedRasters, picked: Sequence[str]) -> list[str]:
    # The route itself, with what it reads of a request: the service on the state of the app. No HTTP in between.
    request: Any = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(earthx_listed_rasters=service)))
    lines: list[str] = []
    hosts: dict[str, HostTally] = defaultdict(HostTally)
    in_place: list[tuple[int, str, BlockAddress]] = []
    lines.append("Übergehen von no-cache laut Umgebung (EARTHX_RASTER_IGNORE_NO_CACHE, EARTHX_RASTER_SOURCE_FILES): "
                 + ("an" if service.versions is not None else "aus"))
    for number, dataset_id in enumerate(picked, start=1):
        found = await service.block(dataset_id)
        if not isinstance(found, tuple):
            lines.append(f"sample {number}: nicht mehr zu zeigen")
            continue
        block, look = found
        host = STORE if look.mode == "convert" else host_of(block.endpoint)
        lines.append(f"sample {number}: {_described(look)}, Stufen {block.min_zoom}-{block.max_zoom}")
        lines.append(await _view(request, dataset_id, block))
        for z in zooms_of(block):
            tile = center_tile(block, z)
            for warmth in ("kalt", "warm"):
                done = await _tile(request, dataset_id, tile)
                hosts[host].add(done.status, done.requests)
                lines.append(f"  z{z} {warmth}: {done.text}")
        if look.mode != "convert":
            in_place.append((number, dataset_id, block))
            if hosts[host].no_cache is None:
                hosts[host].no_cache = await _sends_no_cache(service, host, block.endpoint)
    lines.append("Anfragen je Host (Kacheln einzeln, ohne die Ansichten):")
    for host, tally in sorted(hosts.items()):
        lines.append(f"  {host}: {tally.tiles} Kacheln, {tally.requests} Anfragen, höchstens {tally.most} je Kachel,"
                     f" Status {dict(sorted(tally.statuses.items()))}{_places(service, host)}{_says_no_cache(host, tally)}")
    # What the memory did for the tiles above, before the comparison below changes it.
    stats = service.versions.stats() if service.versions is not None else None
    lines += await _compare(request, service, in_place)
    lines += _memory(stats)
    return lines


def _says_no_cache(host: str, tally: HostTally) -> str:
    if host == STORE or tally.no_cache is None:
        return ""
    return ", sendet no-cache: " + ("ja" if tally.no_cache else "nein")


async def _sends_no_cache(service: ListedRasters, host: str, endpoint: str) -> bool | None:
    """Whether the source answers a ``HEAD`` of the file with ``Cache-Control: no-cache``, the value GDAL acts on.

    One request through the gateway, with the policy and the places of the tiler (spacing, cap, ``check_url`` on every
    hop); only the yes or no is kept. ``None`` where the host is not served or the request failed (the class is printed).
    """
    reads = await service.reads(host)
    if reads is None:
        return None
    try:
        async with Gateway(reads.policy, resolve=service.resolve, slots=reads.slots) as gateway:
            answer = await gateway.head(endpoint, within=reads.policy)
    except Exception as error:  # noqa: BLE001 — the class only, never the text: it may name the address
        print(f"  Fehler bei der Kopfzeilen-Anfrage: {type(error).__name__}", file=sys.stderr)
        return None
    return any(name.lower() == "cache-control" and value.strip().lower() == "no-cache"
               for name, value in answer.headers.items())


async def _compare(request: Any, service: ListedRasters, entries: Sequence[tuple[int, str, BlockAddress]]) -> list[str]:
    """For each entry read in place, the tile at a middle level cold and warm with the switch on and off, each time from an
    empty memory of GDAL (the process of this check only). The memory of the service is put back afterwards, emptied."""
    if not entries:
        return []
    configured = service.versions
    forced = configured or SourceVersions()
    lines = ["Vergleich mit und ohne Schalter (Kachel in der Mitte, mittlere Stufe, aus leerem Speicher von GDAL):"]
    try:
        for number, dataset_id, block in entries:
            zooms = zooms_of(block)
            tile = center_tile(block, zooms[len(zooms) // 2])
            for label, versions in (("mit Schalter (an)", forced), ("ohne Schalter (aus)", None)):
                service.versions = versions
                rasterio.cache.invalidate_all()
                forced.clear()
                kalt = await _tile(request, dataset_id, tile)
                warm = await _tile(request, dataset_id, tile)
                lines.append(f"  sample {number} {label}: kalt {kalt.requests} Anfragen ({kalt.sizes} Größe, {kalt.requests - kalt.sizes} Bereiche), warm"
                             f" {warm.requests} Anfragen ({warm.sizes} Größe, {warm.requests - warm.sizes} Bereiche),"
                             f" {warm.seconds:.2f} s warm")
    finally:
        service.versions = configured
        rasterio.cache.invalidate_all()
    return lines


def _memory(stats: SourceStats | None) -> list[str]:
    """What the memory of the versions did, as numbers; the size of GDAL's cache that the process uses."""
    cache = f"Bereichs-Cache von GDAL: {tiler_curl_cache_bytes() // (1024 * 1024)} MB je Prozess"
    if stats is None:
        return [f"Speicher der Fassungen: aus (Schalter aus oder 0 Dateien); {cache}"]
    rate = "–" if stats.hit_rate is None else f"{100 * stats.hit_rate:.0f} %"
    return [f"Speicher der Fassungen (ohne den Vergleich): {stats.calls} Aufrufe, Trefferquote {rate}, {stats.hits} Treffer,"
            f" neu {stats.new}, geändert {stats.changed}, abgelaufen {stats.expired}, verdrängt {stats.evicted},"
            f" {stats.files} Adressen; {cache}"]


async def _view(request: Any, dataset_id: str, block: BlockAddress) -> str:
    """The tiles of a view asked at once: seconds until the last, statuses and the requests of all of them."""
    zooms = zooms_of(block)
    tiles = view_tiles(block, zooms[len(zooms) // 2])
    with counting_gdal_lines() as counter:
        started = time.perf_counter()
        answers = await asyncio.gather(*(_answer(request, dataset_id, tile) for tile in tiles))
        seconds = time.perf_counter() - started
    statuses: dict[int, int] = defaultdict(int)
    for status, _ in answers:
        statuses[status] += 1
    size = sum(length for _, length in answers)
    return (f"  Ansicht z{tiles[0][0]}, {len(tiles)} Kacheln zugleich: {seconds:.2f} s, {size / 1024:.1f} KB,"
            f" {counter.requests} Anfragen ({counter.size_requests} Größe, {counter.requests - counter.size_requests}"
            f" Bereiche), Status {dict(sorted(statuses.items()))}")


async def _answer(request: Any, dataset_id: str, tile: tuple[int, int, int]) -> tuple[int, int]:
    z, x, y = tile
    try:
        response = await listed_raster_tile(request, dataset_id, z, x, y, bidx=None, rescale=None, colormap_name=None)
    except Exception as error:  # noqa: BLE001 — the class only, never the text: it may name the address
        print(f"  Fehler: {type(error).__name__}", file=sys.stderr)
        return 0, 0
    return response.status_code, len(response.body)


async def _tile(request: Any, dataset_id: str, tile: tuple[int, int, int]) -> Measured:
    z, x, y = tile
    with counting_gdal_lines() as counter:
        started = time.perf_counter()
        try:
            response = await listed_raster_tile(request, dataset_id, z, x, y, bidx=None, rescale=None,
                                                colormap_name=None)
        except Exception as error:  # noqa: BLE001 — the class only, never the text: it may name the address
            print(f"  Fehler: {type(error).__name__}", file=sys.stderr)
            return Measured(0, time.perf_counter() - started, 0, counter.requests, counter.size_requests)
        seconds = time.perf_counter() - started
    return Measured(response.status_code, seconds, len(response.body), counter.requests, counter.size_requests)


def _described(look: RasterLook) -> str:
    way = "Kopie" if look.mode == "convert" else "direkt"
    return f"{way}, {look.format}, {look.bands} Band(e), {look.data_type}, Look {look.look}"


def _places(service: ListedRasters, host: str) -> str:
    if host == STORE or service._reads is None:
        return ""
    try:
        addresses = len(set(service.resolve(host, 443)))
    except OSError as error:
        return f", Adressen: {type(error).__name__}"
    return f", {addresses} Adresse(n), {service._reads.policy.connections_for(host)} Plätze erlaubt"


def _store() -> Store | None:
    try:
        return Store.from_environ()
    except StoreConfigError:
        return None


async def run(per_way: int) -> list[str]:
    registry = dataset_registry()
    async with cache_pool() as pool:
        # The whole cap of a host: the check reads one tile at a time, so it never holds more than one place of it.
        service = open_listed_rasters(pool, _store(), registry.host_limits, resolve=CachingResolver(),
                                      versions=source_versions_from_env())
        lines = await _counts(service)
        if service.store is None:
            lines.append("Kopien: dieser Prozess hat keinen Schlüssel für den Objektspeicher (503)")
        lines += await _measure(service, await _sample(service, per_way))
    return lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m earthx.api.listed_raster_check", description=__doc__.split("\n")[0])
    parser.add_argument("--sample", type=int, default=2, choices=range(0, 6), metavar="0-5",
                        help="entries per way (copy, in place)")
    args = parser.parse_args(argv)
    # GDAL writes its requests as debug lines; the counter reads them and keeps only the numbers.
    os.environ["CPL_DEBUG"] = "ON"
    for line in asyncio.run(run(args.sample)):
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
