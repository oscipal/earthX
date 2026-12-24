"""The tiles of a listed entry's raster block, in the tiler (A14b; ``docs/plans/anzeige/a14-raster-dateien.md`` §3.2,
§6.1, §7.3).

    GET /rasters/{dataset_id}/{z}/{x}/{y}.png     a tile, in the standard look of the file or the one asked for
    GET /rasters/{dataset_id}/tilejson.json       where the tiles are, the levels, the extent and the legend

A prefix of the tiler's own, not ``/listed/…`` of the plan (§7.3): the proxy and the dev server pass ``/listed`` to
``api`` by prefix, and a path under it that goes to another process would need a rule of its own in both.

The block comes from ``catalog.display_checks.servable_block``, the rule of every display route and of the search: visible
with tier and approval, the entry published with a licence whose class allows a raster *now* (``paid_offer`` included,
K5 never), its host not blocked; a raster block only with its values in the version of the block, and a direct one only
while the run found its file in that version (A14a F8). ``410`` for a tombstone, ``404`` where nothing may be served,
``204`` for a tile without data.

**Where the file is read.** A copy (``convert``) from ``display/{dataset_id}/{version}/data.tif`` in the platform's own
store, with a URL signed for the internal endpoint under the tiler's read-only key (adr/0015 §14c; KLAERUNGEN B8,
Nachtrag): the store is no source. A file read in place (``direct``) from its source, only through ``readers.cog``:
its address passes ``check_url`` of a policy that allows the hosts of the raster blocks that may be served now
(:func:`~earthx.readers.cog.listed_raster_policy`, kept for a minute and read again at once for a host it lacks), and
every reader holds a place of its host, and of its address where the host has no line in ``hosts.yaml`` (Takt je Adresse,
QS-2), under the caps of ``hosts.yaml``. A host that is a source of a full entry as well keeps the counter of the
process (``readers.limits``) and its caps.

**Zoom levels** (A14a F6): from 0 to the level of the file's pixel size, which the block holds; the map draws the last
level larger beyond it.

**The header of a file read in place** (QS-6): GDAL forgets the size and the ranges of a file whose source says
``Cache-Control: no-cache`` as soon as the tile is drawn, so each tile asked for the header again. The route tells GDAL to
ignore that header for such a file, and :class:`~earthx.readers.source_versions.SourceVersions` keeps GDAL's memory of each
address in step with the version of the block (``EARTHX_RASTER_IGNORE_NO_CACHE``, default on; plan
``qs6-kopf-direkter-cogs.md`` §3). Every request GDAL makes still passes ``check_url`` and the places above.

Neither the entry, the tile nor an address is logged; a log line names the class of an error.
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
from collections.abc import Collection, Mapping
from dataclasses import dataclass, field
from typing import Any, Literal

import rasterio
from fastapi import APIRouter, Query, Request, Response
from fastapi.responses import JSONResponse
from rasterio.errors import RasterioError
from rio_tiler.errors import RioTilerError
from starlette.concurrency import run_in_threadpool

from earthx.access.colormaps import COLORMAPS
from earthx.access.listed_raster import TILE_SIZE, LookRefused, LookRequest, legend_of, look_request, render_tile
from earthx.api.result_tiles import stored_path
from earthx.catalog.display import DisplayKind, DisplayRules, read_display_rules
from earthx.catalog.display_checks import servable_block, servable_hosts
from earthx.catalog.display_tiles import BlockAddress, Tile, tile_meets
from earthx.catalog.hosts import HostLimit, address_separate_of
from earthx.catalog.licences import LicenceTerm, load_licences
from earthx.catalog.listed import BlockScope, load_blocked
from earthx.catalog.listed_raster import RasterLook, raster_look
from earthx.catalog.sources import read_sources
from earthx.gateway import Policy, ReadSlots, Resolver, host_of, instance_share, resolve_host
from earthx.gateway.gdal import listed_raster_gdal_options, tile_gdal_options
from earthx.objectstore.display import signed_raster_read
from earthx.objectstore.errors import ObjectStoreError
from earthx.objectstore.results import Store
from earthx.readers.cog import AssetPath, asset_path, listed_raster_policy, source_address
from earthx.readers.errors import AssetRejected
from earthx.readers.limits import process_slots
from earthx.readers.source_versions import SourceVersions

__all__ = ["HOSTS_TTL_S", "ROUTE", "URL_REUSED_S", "ListedRasters", "open_listed_rasters", "router", "servable_raster"]

LOGGER = logging.getLogger("earthx.api.listed_raster_route")

#: Where the tiles of the raster blocks begin.
ROUTE = "/rasters"
#: How long a process keeps the allowlist of the raster files read in place.
HOSTS_TTL_S = 60.0
#: A signed URL of a copy is reused for 10 of its 15 minutes: GDAL's cache is keyed by the URL.
URL_REUSED_S = 600.0
CACHE_CONTROL = "public, max-age=3600"
#: GDAL asks ``HEAD`` first; a URL signed for GET is refused for it, and the fallback costs a request.
_STORE_OPTIONS = {"CPL_VSIL_CURL_USE_HEAD": "NO"}
#: As the dataset ids of listed entries (migration 021); anything else is no entry.
_ID = re.compile(r"^[a-z0-9][a-z0-9._-]{0,127}$")
_URL_CACHE_SIZE = 256

router = APIRouter()


@dataclass(slots=True)
class _Reads:
    """The policy of the hosts read in place and the counter of their places; made new when the hosts change."""

    hosts: frozenset[str]
    policy: Policy
    slots: ReadSlots


@dataclass(slots=True)
class ListedRasters:
    """What the routes need: a pool, the licence catalogue and rules of the image, the blocked hosts, the store (``None``
    where this process has no key) and the lines of ``hosts.yaml``."""

    pool: Any
    terms: Mapping[str, LicenceTerm]
    rules: DisplayRules
    blocked_hosts: Collection[str]
    store: Store | None
    host_limits: Mapping[str, HostLimit] = field(default_factory=dict)
    instances: int = 1
    #: The version GDAL read of each address; with it a file read in place ignores ``Cache-Control: no-cache`` (QS-6).
    #: ``None``: it reads as before.
    versions: SourceVersions | None = None
    #: The resolver of the process: a tile does not look up the host of its file again (M2-14).
    resolve: Resolver = resolve_host
    clock: Any = time.monotonic
    _hosts: tuple[float, frozenset[str]] | None = field(default=None, init=False)
    _reads: _Reads | None = field(default=None, init=False)
    _urls: dict[tuple[str, str], tuple[float, str]] = field(default_factory=dict, init=False)
    _lock: asyncio.Lock = field(default_factory=asyncio.Lock, init=False)

    async def block(self, dataset_id: str) -> tuple[BlockAddress, RasterLook] | Literal["gone"] | None:
        """The raster block of the entry that may be served, with its values; ``"gone"`` for a tombstone."""
        async with self.pool.connection() as conn:
            found = await servable_block(conn, dataset_id, "raster", self.terms, self.rules, self.blocked_hosts)
            if found is None or found == "gone":
                return found
            look = await raster_look(conn, dataset_id, found.version)
        return None if look is None else (found, look)

    async def reads(self, host: str) -> _Reads | None:
        """The policy and places for reading ``host`` in place; ``None`` where no raster block of it may be served."""
        async with self._lock:
            for fresh in (False, True):
                if fresh or self._hosts is None or self.clock() - self._hosts[0] >= HOSTS_TTL_S:
                    async with self.pool.connection() as conn:
                        found = await servable_hosts(conn, self.terms, self.rules, self.blocked_hosts, art="raster")
                    self._hosts = (self.clock(), found)
                if host in self._hosts[1]:
                    break
            else:
                return None
            hosts = self._hosts[1]
            if self._reads is None or self._reads.hosts != hosts:
                policy = listed_raster_policy(
                    hosts,
                    connections={h: instance_share(limit.connections, self.instances)
                                 for h, limit in self.host_limits.items()},
                    read_timeouts={h: limit.timeout_s for h, limit in self.host_limits.items()
                                   if limit.timeout_s is not None},
                    address_separate=address_separate_of(self.host_limits),
                )
                self._reads = _Reads(hosts, policy, ReadSlots(policy))
            return self._reads

    def copy_url(self, dataset_id: str, version: str) -> str:
        """The signed URL of a copy, reused for :data:`URL_REUSED_S`. Blocking: signing may ask the client."""
        if self.store is None:
            raise ObjectStoreError("this process has no key for the store")
        key = (dataset_id, version)
        kept = self._urls.get(key)
        if kept is not None and self.clock() - kept[0] < URL_REUSED_S:
            return kept[1]
        url = signed_raster_read(self.store, dataset_id, version)
        if len(self._urls) >= _URL_CACHE_SIZE:
            self._urls.clear()
        self._urls[key] = (self.clock(), url)
        return url


def open_listed_rasters(
    pool: Any, store: Store | None, host_limits: Mapping[str, HostLimit], *, instances: int = 1,
    resolve: Resolver = resolve_host, versions: SourceVersions | None = None,
) -> ListedRasters:
    """The raster blocks of the process: the licences, ``display_rules.yaml`` and ``blocked.yaml`` of the image."""
    terms = load_licences(read_sources()).terms
    rules = read_display_rules()
    blocked = frozenset(line.host for line in load_blocked() if line.scope is BlockScope.HOST and line.host)
    return ListedRasters(pool, terms, rules, blocked, store, host_limits, instances, versions, resolve)


def _service(request: Request) -> ListedRasters | None:
    return getattr(request.app.state, "earthx_listed_rasters", None)


async def servable_raster(request: Request, dataset_id: str) -> tuple[ListedRasters, BlockAddress, RasterLook] | Response:
    service = _service(request)
    if service is None or service.pool is None:
        return Response(status_code=503)
    if not _ID.match(dataset_id) or dataset_id.startswith("proto-"):
        return Response(status_code=404)
    try:
        found = await service.block(dataset_id)
    except Exception as error:  # the database failed: no tile now, the next one asks again
        LOGGER.warning("raster tile: the catalogue failed: %s", type(error).__name__)
        return Response(status_code=503)
    if found == "gone":
        return Response(status_code=410)
    if found is None or found[0].kind is not DisplayKind.RASTER:
        return Response(status_code=404)
    return service, found[0], found[1]


def _draw_copy(
    service: ListedRasters, dataset_id: str, block: BlockAddress, look: RasterLook, tile: Tile, asked: LookRequest,
) -> bytes | None:
    path = stored_path(service.copy_url(dataset_id, block.version), dataset_id=dataset_id, asset="data.tif")
    with rasterio.Env(**tile_gdal_options(listed_raster_policy(frozenset())), **_STORE_OPTIONS):
        return render_tile(path, look, tile.z, tile.x, tile.y, asked)


def _draw_direct(
    service: ListedRasters, reads: _Reads, block: BlockAddress, look: RasterLook, tile: Tile, asked: LookRequest,
) -> bytes | None:
    path: AssetPath = asset_path(block.endpoint, reads.policy, dataset_id="listed", item_id="", asset="data",
                                 resolve=service.resolve)
    host = host_of(block.endpoint)
    counted = process_slots()
    if service.versions is not None:
        # GDAL's memory of this address fits the version of the block before the tile reads it (module doc).
        service.versions.prepare(path, block.version)
    with rasterio.Env(**listed_raster_gdal_options(reads.policy, ignore_no_cache=service.versions is not None)):
        if counted is not None and counted.policy.allows_host(host):
            # A source of a full entry too: the counter of the process holds it, with its caps (readers.limits).
            return render_tile(path, look, tile.z, tile.x, tile.y, asked)
        with reads.slots.slot(host, source_address(path)):
            return render_tile(path, look, tile.z, tile.x, tile.y, asked)


def _asked(look: RasterLook, bidx: str | None, rescale: str | None, colormap_name: str | None) -> LookRequest:
    table = None
    if colormap_name is not None:
        if colormap_name not in COLORMAPS.list():
            raise LookRefused("colormap_name is not one of GET /colormaps")
        table = COLORMAPS.get(colormap_name)
    return look_request(look, bidx=bidx, rescale=rescale, colormap=table)


@router.get(ROUTE + "/{dataset_id}/{z}/{x}/{y}.png")
async def listed_raster_tile(
    request: Request, dataset_id: str, z: int, x: int, y: int,
    bidx: str | None = Query(None, description="one band, 1-based, for a picture of one band"),
    rescale: str | None = Query(None, description="the stretch of one band in physical values, min,max"),
    colormap_name: str | None = Query(None, description="a colormap of GET /colormaps for one band"),
) -> Response:
    if not 0 <= z <= 24 or not 0 <= x < 2**z or not 0 <= y < 2**z:
        return Response(status_code=404)
    found = await servable_raster(request, dataset_id)
    if isinstance(found, Response):
        return found
    service, block, look = found
    try:
        asked = _asked(look, bidx, rescale, colormap_name)
    except LookRefused as refused:
        return JSONResponse({"detail": str(refused)}, status_code=400)
    tile = Tile(z, x, y)
    if (block.max_zoom is not None and z > block.max_zoom) or (block.bounds is not None and not tile_meets(tile, block.bounds)):
        return Response(status_code=204)
    try:
        if look.mode == "convert":
            data = await run_in_threadpool(_draw_copy, service, dataset_id, block, look, tile, asked)
        else:
            reads = await service.reads(host_of(block.endpoint))
            if reads is None:
                return Response(status_code=404)
            data = await run_in_threadpool(_draw_direct, service, reads, block, look, tile, asked)
    except ObjectStoreError as error:
        LOGGER.warning("raster tile: the store failed: %s", type(error).__name__)
        return Response(status_code=503)
    except AssetRejected:
        LOGGER.warning("raster tile: the address of the file was refused")
        return Response(status_code=502)
    except (RasterioError, RioTilerError) as error:
        LOGGER.warning("raster tile: the file is not readable: %s", type(error).__name__)
        return Response(status_code=502)
    if data is None:
        return Response(status_code=204)
    source = "copy" if look.mode == "convert" else "source"
    return Response(content=data, media_type="image/png",
                    headers={"Cache-Control": CACHE_CONTROL, "X-EarthX-Source": source})


@router.get(ROUTE + "/{dataset_id}/tilejson.json")
async def listed_raster_tilejson(
    request: Request, dataset_id: str,
    bidx: str | None = Query(None), rescale: str | None = Query(None), colormap_name: str | None = Query(None),
) -> Response:
    found = await servable_raster(request, dataset_id)
    if isinstance(found, Response):
        return found
    _, block, look = found
    try:
        asked = _asked(look, bidx, rescale, colormap_name)
    except LookRefused as refused:
        return JSONResponse({"detail": str(refused)}, status_code=400)
    # The look as it was checked, written anew: nothing of the request goes into the document unread.
    parts = (("bidx", None if asked.band is None else str(asked.band)),
             ("rescale", None if asked.rescale is None else f"{asked.rescale[0]!r},{asked.rescale[1]!r}"),
             ("colormap_name", colormap_name if asked.colormap is not None else None))
    query = "&".join(f"{name}={value}" for name, value in parts if value is not None)
    base = str(request.base_url).rstrip("/")
    tiles = f"{base}{ROUTE}/{dataset_id}/{{z}}/{{x}}/{{y}}.png" + (f"?{query}" if query else "")
    document: dict[str, Any] = {
        "tilejson": "3.0.0",
        "tiles": [tiles],
        "minzoom": block.min_zoom if block.min_zoom is not None else 0,
        "maxzoom": block.max_zoom if block.max_zoom is not None else 24,
        "earthx:tile_size": TILE_SIZE,
        "earthx:format": look.format,
        "earthx:bands": look.bands,
        "earthx:legend": legend_of(look),
    }
    if block.bounds is not None:
        document["bounds"] = list(block.bounds)
    return JSONResponse(document, headers={"Cache-Control": "public, max-age=300"})
