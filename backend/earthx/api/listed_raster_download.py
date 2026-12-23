"""The download of a listed entry's raster block, in the tiler beside its tiles (A27;
``docs/plans/anzeige/a27-download-gelisteter-raster.md``).

    GET  /rasters/{dataset_id}/download.json   what may be downloaded: the whole file, a crop, the size, why not
    GET  /rasters/{dataset_id}/file            the whole file: ``303`` to the publisher's original, or the ZIP of a copy
    POST /rasters/{dataset_id}/download        the AOI crop as a ZIP

The block is the one the tiles draw (``servable_raster``: visible, licence allowed now, ``RASTER_READY``).

**Whole file read in place** (Otto, 20.12.2026; F1–F3): every class whose raster is shown gets the publisher's original.
At the click one ``HEAD`` through ``gateway`` (policy ``listed_raster``, robots.txt, places of its own) gives the version
as the probe computes it (``catalog.listed_raster.raster_file_version``); the answer is kept per block and version for
``EARTHX_LISTED_HEAD_TTL_S`` (600 s), errors are not kept. The same version: ``303`` to the address of the block, which
stands only in that header (never in a body, a log, a TileJSON); another one: ``409``, and nothing is written, the next
run hides the block.

**Through EarthX** (a copy, or a crop): only where the licences allow an export (``BlockAddress.export``, K1 and K2), with
the "modified" attribution (``access.listed_raster_download``).

**Crops apart from the tiles** (F4 = 2, F5 = 1, Otto 23.12.2026): a pool of threads of their own with at most
``EARTHX_LISTED_CROPS`` crops in the system (2, this instance's share of it), at most one per host and one per address,
never a place of the tiles (``ReadSlots`` of the tile route) and never the shared thread pool of the tiles. A crop that
gets no place answers ``429`` at once instead of waiting; a tile never waits for a crop. A host whose robots.txt asks
for a Crawl-delay gets no crop of a file read in place. Raw at most 100 MB from a source, 500 MB from a copy, and an
estimated 60 s.

Neither the entry, the address nor the AOI is logged; a log line names the class of an error.
"""

from __future__ import annotations

import asyncio
import logging
import os
import threading
import time
import weakref
from collections.abc import Callable, Iterator, Mapping
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from typing import Any, Literal

import rasterio
from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict
from rasterio.errors import RasterioError
from starlette.concurrency import run_in_threadpool

from earthx.access.download import LARGE_DOWNLOAD_THRESHOLD_BYTES, InvalidAoi, parse_aoi_geometry
from earthx.access.listed_raster_download import (
    MAX_COPY_CROP_BYTES,
    MAX_DIRECT_CROP_BYTES,
    AoiOutsideFile,
    GridRefused,
    bands_text,
    copy_zip,
    crop_zip,
    grid_refusal,
    plan_crop,
)
from earthx.access.qgis_style import DEFAULT_STYLE_FORMAT, STYLE_FORMATS
from earthx.api.listed_raster_route import ROUTE, ListedRasters, servable_raster
from earthx.api.result_tiles import stored_path
from earthx.catalog.display_tiles import BlockAddress
from earthx.catalog.listed_raster import ListedFile, RasterLook, listed_file, raster_file_size, raster_file_version
from earthx.catalog.registry import LicenseInfo
from earthx.gateway import (
    SOURCE_INSTANCES_ENV,
    Gateway,
    GatewayError,
    ReadSlots,
    RobotsDisallowed,
    UpstreamError,
    host_of,
    instance_share,
)
from earthx.gateway.gdal import crop_gdal_options, listed_crop_gdal_options
from earthx.objectstore.display import raster_copy_chunks, raster_copy_size
from earthx.objectstore.errors import ObjectStoreError
from earthx.readers.cog import AssetPath, asset_path, listed_raster_policy, open_file, source_address
from earthx.readers.errors import AssetRejected

__all__ = ["CROPS_ENV", "HEAD_TTL_ENV", "CropRequest", "ListedDownloads", "copy_path", "downloads_from_env", "router"]

LOGGER = logging.getLogger("earthx.api.listed_raster_download")

#: How many crops of listed rasters run at once in the whole system (F4 = 2, Otto 23.12.2026).
CROPS_ENV = "EARTHX_LISTED_CROPS"
CROPS_DEFAULT = 2
#: How long the answer of the ``HEAD`` at a click is kept per block (F3, Otto 23.12.2026).
HEAD_TTL_ENV = "EARTHX_LISTED_HEAD_TTL_S"
HEAD_TTL_DEFAULT_S = 600.0
#: The longest a crop may be estimated to take (as the crop of a full entry, adr/0032 §10.3).
MAX_CROP_SECONDS = 60.0
#: What a ``429`` asks the browser to wait.
RETRY_AFTER_S = "30"
_NO_HEAD = frozenset({405, 501})
_HEAD_CACHE_SIZE = 1024
#: GDAL asks ``HEAD`` first; a URL signed for GET is refused for it (as the tiles of a copy).
_STORE_OPTIONS = {"CPL_VSIL_CURL_USE_HEAD": "NO"}

router = APIRouter()


class _Releasing(StreamingResponse):
    """A stream that gives its place back when its answer ends, however it ends (sent, broken off, never started)."""

    def __init__(self, release: Callable[[], None] | None, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._release = release

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        try:
            await super().__call__(scope, receive, send)
        finally:
            if self._release is not None:
                self._release()


class _Once:
    """Gives a place back once, whichever of its callers comes first."""

    def __init__(self, give: Callable[[], None]) -> None:
        self._give = give
        self._lock = threading.Lock()
        self._done = False

    def __call__(self) -> None:
        with self._lock:
            if self._done:
                return
            self._done = True
        self._give()


class Busy(Exception):
    """No place for this crop now."""


class CropTooLarge(Exception):
    """The crop is over the limit of its way."""


class CropRequest(BaseModel):
    """The AOI (GeoJSON, WGS84) and the style file beside the data."""

    model_config = ConfigDict(extra="forbid")

    aoi: dict[str, Any]
    style: str = DEFAULT_STYLE_FORMAT


@dataclass(slots=True)
class _Heads:
    """The gateway of the clicks: the hosts it may ask, and places of its own (never those of the tiles)."""

    hosts: frozenset[str]
    policy: Any
    gateway: Gateway


@dataclass(slots=True)
class ListedDownloads:
    """The state of the downloads in one process: the crop pool and its places, the answers of the ``HEAD`` and the
    gateway that asks them."""

    rasters: ListedRasters
    crops: int = CROPS_DEFAULT
    head_ttl_s: float = HEAD_TTL_DEFAULT_S
    clock: Callable[[], float] = time.monotonic
    #: Only for tests: the transport (``httpx``) of the gateway of the clicks.
    transport: Any = None
    _pool: ThreadPoolExecutor | None = field(default=None, init=False)
    _lock: threading.Lock = field(default_factory=threading.Lock, init=False)
    _running: int = field(default=0, init=False)
    _hosts: set[str] = field(default_factory=set, init=False)
    _addresses: set[str] = field(default_factory=set, init=False)
    _large: bool = field(default=False, init=False)
    _answers: dict[tuple[str, str], tuple[float, bool]] = field(default_factory=dict, init=False)
    _grids: dict[tuple[str, str], str | None] = field(default_factory=dict, init=False)
    _reading: dict[tuple[str, str], asyncio.Future[str | None]] = field(default_factory=dict, init=False)
    _grid_pool: ThreadPoolExecutor | None = field(default=None, init=False)
    _heads: _Heads | None = field(default=None, init=False)
    _heads_lock: asyncio.Lock = field(default_factory=asyncio.Lock, init=False)

    def pool(self) -> ThreadPoolExecutor:
        if self._pool is None:
            self._pool = ThreadPoolExecutor(max_workers=self.crops, thread_name_prefix="listed-crop")
        return self._pool

    def take_crop(self) -> bool:
        """A place for one crop in this process, never waited for."""
        with self._lock:
            if self._running >= self.crops:
                return False
            self._running += 1
            return True

    def give_crop(self) -> None:
        with self._lock:
            self._running -= 1

    def take_source(self, host: str, address: str | None) -> bool:
        """The one place of a host, and of its address, for a crop at the source."""
        with self._lock:
            if host in self._hosts or (address is not None and address in self._addresses):
                return False
            self._hosts.add(host)
            if address is not None:
                self._addresses.add(address)
            return True

    def give_source(self, host: str, address: str | None) -> None:
        with self._lock:
            self._hosts.discard(host)
            if address is not None:
                self._addresses.discard(address)

    def take_large(self) -> bool:
        """The one place of a whole copy over 100 MB in this process, never waited for."""
        with self._lock:
            if self._large:
                return False
            self._large = True
            return True

    def give_large(self) -> None:
        with self._lock:
            self._large = False

    async def heads(self, host: str) -> _Heads | None:
        """The gateway for a ``HEAD`` of ``host``, made new when the hosts of the raster blocks change."""
        reads = await self.rasters.reads(host)
        if reads is None:
            return None
        async with self._heads_lock:
            if self._heads is None or self._heads.hosts != reads.hosts:
                old, self._heads = self._heads, _Heads(
                    reads.hosts, reads.policy,
                    Gateway(reads.policy, transport=self.transport, resolve=self.rasters.resolve,
                            slots=ReadSlots(reads.policy)))
                if old is not None:
                    await old.gateway.aclose()
            return self._heads

    async def crawl_delay(self, host: str) -> float:
        """The Crawl-delay the robots.txt of ``host`` asks for, read once by the gateway of the clicks; 0 without."""
        heads = await self.heads(host)
        if heads is None:
            return 0.0
        await heads.gateway.read_robots(host)
        return heads.gateway.crawl_delay(host) or 0.0

    async def same_version(self, dataset_id: str, block: BlockAddress) -> bool:
        """Whether the file at the source is the version of the block, kept for :attr:`head_ttl_s`."""
        key = (dataset_id, block.version)
        kept = self._answers.get(key)
        if kept is not None and self.clock() - kept[0] < self.head_ttl_s:
            return kept[1]
        heads = await self.heads(host_of(block.endpoint))
        if heads is None:
            raise AssetRejected("the host of the file is not served")
        same = await _version_of(heads, block.endpoint) == block.version
        if len(self._answers) >= _HEAD_CACHE_SIZE:
            self._answers.clear()
        self._answers[key] = (self.clock(), same)
        return same

    def known_grid(self, dataset_id: str, version: str) -> tuple[bool, str | None]:
        """Whether the grid of the block's file was read, and why it allows no crop (``None`` where it allows one)."""
        key = (dataset_id, version)
        return (key in self._grids, self._grids.get(key))

    def remember_grid(self, dataset_id: str, version: str, refusal: str | None) -> None:
        """A version names one file, so its grid is kept without a time; the store is bounded as the answers are."""
        if len(self._grids) >= _HEAD_CACHE_SIZE:
            self._grids.clear()
        self._grids[(dataset_id, version)] = refusal

    async def grid(self, dataset_id: str, block: BlockAddress, policy: Any) -> str | None:
        """Why the grid of the block's file allows no crop (A27 E2), read once per version: the header of the copy in
        the store, or of the file at the source (``policy`` of its host, in the one place of its host and address),
        never a block of pixels. Offers that ask at once share one read; it runs in a pool of its own, never in the
        shared thread pool of the tiles, and a read that fails is not kept."""
        key = (dataset_id, block.version)
        if key in self._grids:
            return self._grids[key]
        reading = self._reading.get(key)
        if reading is None:
            if self._grid_pool is None:
                self._grid_pool = ThreadPoolExecutor(max_workers=self.crops, thread_name_prefix="listed-grid")
            reading = asyncio.wrap_future(self._grid_pool.submit(_read_grid, self, dataset_id, block, policy))
            self._reading[key] = reading

            def done(future: asyncio.Future[str | None]) -> None:
                self._reading.pop(key, None)
                if not future.cancelled() and future.exception() is None:
                    self.remember_grid(dataset_id, block.version, future.result())

            reading.add_done_callback(done)
        return await asyncio.shield(reading)

    async def aclose(self) -> None:
        if self._heads is not None:
            await self._heads.gateway.aclose()
            self._heads = None
        if self._pool is not None:
            self._pool.shutdown(wait=False, cancel_futures=True)
            self._pool = None
        if self._grid_pool is not None:
            self._grid_pool.shutdown(wait=False, cancel_futures=True)
            self._grid_pool = None


async def _version_of(heads: _Heads, href: str) -> str:
    """The version of the file as the probe computes it: the headers of a ``HEAD``, else of the first byte."""
    policy = heads.policy
    headers: Mapping[str, str] = {}
    size: int | None = None
    try:
        head = await heads.gateway.head(href, within=policy, kind="download")
        headers = {name.lower(): value for name, value in head.headers.items()}
        size = raster_file_size(headers, 200)
    except UpstreamError as error:
        if error.status_code not in _NO_HEAD:
            raise
    if size is None:
        first = await heads.gateway.get(href, headers={"Range": "bytes=0-0"}, kind="download", first_bytes=1)
        got = {name.lower(): value for name, value in first.headers.items()}
        headers = headers or got
        size = raster_file_size(got, first.status_code) if first.status_code in (200, 206) else None
    return raster_file_version(href, headers, size)


def _int_env(environ: Mapping[str, str], name: str, default: int, low: int, high: int) -> int:
    text = environ.get(name, "").strip()
    if not text:
        return default
    if not text.isdigit() or not low <= int(text) <= high:
        raise ValueError(f"{name} is a whole number from {low} to {high}")
    return int(text)


def downloads_from_env(rasters: ListedRasters, environ: Mapping[str, str] | None = None) -> ListedDownloads:
    """The downloads of the process from its environment; a bad value stops the start and names only the variable."""
    environ = os.environ if environ is None else environ
    crops = _int_env(environ, CROPS_ENV, CROPS_DEFAULT, 1, 16)
    ttl = _int_env(environ, HEAD_TTL_ENV, int(HEAD_TTL_DEFAULT_S), 0, 86_400)
    if rasters.instances > 1:
        # The places of the crops are this process's own; nothing shares them (A27 F10, Otto 23.12.2026, plan §4.4).
        LOGGER.warning("%s is above 1, but the places of the crops per host and address are not shared between "
                       "instances: each instance holds one of each, so a source sees one crop per instance. The tiler "
                       "runs in more than one instance only once these places are shared (A27 F10, option 3)",
                       SOURCE_INSTANCES_ENV)
    if rasters.instances > crops:
        LOGGER.warning("%s is smaller than the instances of the tiler: each instance crops one at a time, so the system "
                       "crops more than the cap at once", CROPS_ENV)
    return ListedDownloads(rasters, crops=instance_share(crops, rasters.instances), head_ttl_s=float(ttl))


def _service(request: Request) -> ListedDownloads | None:
    return getattr(request.app.state, "earthx_listed_downloads", None)


async def _found(request: Request, dataset_id: str) -> tuple[ListedDownloads, BlockAddress, RasterLook] | Response:
    service = _service(request)
    if service is None:
        return Response(status_code=503)
    found = await servable_raster(request, dataset_id)
    if isinstance(found, Response):
        return found
    return service, found[1], found[2]


def _refused(status: int, detail: str, *, retry: bool = False) -> JSONResponse:
    headers = {"Retry-After": RETRY_AFTER_S} if retry else None
    return JSONResponse({"detail": detail}, status_code=status, headers=headers)


def _source_failed(error: BaseException) -> JSONResponse:
    LOGGER.warning("raster download: the source failed: %s", type(error).__name__)
    if isinstance(error, RobotsDisallowed):
        return _refused(503, "source_failed")
    return _refused(502, "source_failed")


async def _entry(service: ListedDownloads, dataset_id: str, block: BlockAddress) -> ListedFile | None:
    """The entry of the block; a page "Source" that is the file itself is dropped, so the notice never names it."""
    async with service.rasters.pool.connection() as conn:
        entry = await listed_file(conn, dataset_id, block.version)
    if entry is not None and entry.source_url is not None and entry.source_url.split("#")[0] == block.endpoint:
        return replace(entry, source_url=None)
    return entry


def _licences(service: ListedDownloads, entry: ListedFile) -> list[LicenseInfo]:
    return [term.license for ref in entry.license_ref.split("+") if (term := service.rasters.terms.get(ref))]


def _read_grid(service: ListedDownloads, dataset_id: str, block: BlockAddress, policy: Any) -> str | None:
    if policy is None:
        path = copy_path(service, dataset_id, block.version)
        with (rasterio.Env(**crop_gdal_options(listed_raster_policy(frozenset())), **_STORE_OPTIONS),
              open_file(path, driver="GTiff") as dataset):
            return grid_refusal(dataset)
    path = asset_path(block.endpoint, policy, dataset_id="listed", item_id="", asset="data",
                      resolve=service.rasters.resolve)
    host, address = host_of(block.endpoint), source_address(path)
    if not service.take_source(host, address):
        raise Busy
    try:
        with rasterio.Env(**listed_crop_gdal_options(policy)), open_file(path, driver="GTiff") as dataset:
            return grid_refusal(dataset)
    finally:
        service.give_source(host, address)


def _copy_size(service: ListedDownloads, dataset_id: str, version: str) -> int:
    if service.rasters.store is None:
        raise ObjectStoreError("this process has no key for the store")
    return raster_copy_size(service.rasters.store, dataset_id, version)


@router.get(ROUTE + "/{dataset_id}/download.json")
async def listed_raster_offer(request: Request, dataset_id: str) -> Response:
    found = await _found(request, dataset_id)
    if isinstance(found, Response):
        return found
    service, block, look = found
    direct = look.mode == "direct"
    reason: str | None = None if block.export else "licence"
    crop = block.export
    size: int | None = None
    try:
        policy = None
        if direct:
            host = host_of(block.endpoint)
            entry = await _entry(service, dataset_id, block)
            size = None if entry is None else entry.source_bytes
            if crop and await service.crawl_delay(host) > 0:
                crop, reason = False, "crawl_delay"
            reads = await service.rasters.reads(host) if crop and entry is not None else None
            policy = None if reads is None else reads.policy
        elif block.export:
            size = await run_in_threadpool(_copy_size, service, dataset_id, block.version)
        if crop and (not direct or policy is not None):
            refusal = await _offered_grid(service, dataset_id, block, policy)
            if refusal is not None:
                crop, reason = False, refusal
    except ObjectStoreError as error:
        LOGGER.warning("raster download: the store failed: %s", type(error).__name__)
        return Response(status_code=503)
    except (GatewayError, AssetRejected) as error:
        return _source_failed(error)
    whole: Literal["source", "copy"] | None = "source" if direct else ("copy" if block.export else None)
    document = {
        "whole": whole,
        "crop": crop,
        "bytes": size,
        "format": look.format,
        "crop_max_bytes": MAX_DIRECT_CROP_BYTES if direct else MAX_COPY_CROP_BYTES,
        "reason": reason,
    }
    return JSONResponse(document, headers={"Cache-Control": "no-store"})


async def _offered_grid(service: ListedDownloads, dataset_id: str, block: BlockAddress, policy: Any) -> str | None:
    """The refusal of the grid for the offer. A file at the source is read only once the ``HEAD`` of the click
    (through `gateway`, with robots.txt and the rest of a host) found the version of the block. A header that cannot
    be read, now or at all, leaves the crop offered and is not kept: its route answers as for any crop of that file."""
    known, refusal = service.known_grid(dataset_id, block.version)
    if known:
        return refusal
    try:
        if policy is not None and not await service.same_version(dataset_id, block):
            return None
        return await service.grid(dataset_id, block, policy)
    except Busy:
        return None
    except (RasterioError, ObjectStoreError, GatewayError, AssetRejected, ValueError) as error:
        LOGGER.warning("raster download: the header of the file is not readable: %s", type(error).__name__)
        return None


@router.get(ROUTE + "/{dataset_id}/file")
async def listed_raster_file(request: Request, dataset_id: str, style: str = DEFAULT_STYLE_FORMAT) -> Response:
    found = await _found(request, dataset_id)
    if isinstance(found, Response):
        return found
    service, block, look = found
    if style not in STYLE_FORMATS:
        return _refused(400, f"style is one of {', '.join(STYLE_FORMATS)}")
    if look.mode == "direct":
        try:
            same = await service.same_version(dataset_id, block)
        except (GatewayError, AssetRejected) as error:
            return _source_failed(error)
        if not same:
            return _refused(409, "source_changed")
        # The one place the address of the file leaves the server (Otto, 20.12.2026): a header, read by no log.
        return RedirectResponse(block.endpoint, status_code=303,
                                headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})
    if not block.export:
        return _refused(403, "licence")
    return await _whole_copy(service, dataset_id, block, look, style)


async def _whole_copy(
    service: ListedDownloads, dataset_id: str, block: BlockAddress, look: RasterLook, style: str
) -> Response:
    entry = await _entry(service, dataset_id, block)
    if entry is None:
        return Response(status_code=404)
    try:
        size = await run_in_threadpool(_copy_size, service, dataset_id, block.version)
        bands = await run_in_threadpool(_copy_bands, service, dataset_id, block.version)
    except ObjectStoreError as error:
        LOGGER.warning("raster download: the store failed: %s", type(error).__name__)
        return Response(status_code=503)
    except RasterioError as error:
        LOGGER.warning("raster download: the copy is not readable: %s", type(error).__name__)
        return Response(status_code=502)
    large = size > LARGE_DOWNLOAD_THRESHOLD_BYTES
    if large and not service.take_large():
        return _refused(429, "busy", retry=True)
    store = service.rasters.store
    assert store is not None  # _copy_size refused without one

    release = _Once(service.give_large) if large else None

    def body() -> Iterator[bytes]:
        try:
            yield from copy_zip(raster_copy_chunks(store, dataset_id, block.version, size), size, bands, look, entry,
                                _licences(service, entry), style_format=style)
        finally:
            if release is not None:
                release()

    stream = body()
    if release is not None:
        # A body that never starts (the browser went away first) runs no ``finally``: the response gives the place back
        # at its end, and the stream once it is dropped, whichever comes first.
        weakref.finalize(stream, release)
    return _Releasing(release, stream, media_type="application/zip",
                             headers={"Content-Disposition": f'attachment; filename="{dataset_id}.zip"',
                                      "Cache-Control": "no-store"})


def copy_path(service: ListedDownloads, dataset_id: str, version: str) -> AssetPath:
    """The path GDAL reads the copy of a block at: a signed URL of the store. Blocking."""
    return stored_path(service.rasters.copy_url(dataset_id, version), dataset_id=dataset_id, asset="data.tif")


def _copy_bands(service: ListedDownloads, dataset_id: str, version: str) -> str:
    with rasterio.Env(**crop_gdal_options(listed_raster_policy(frozenset())), **_STORE_OPTIONS):
        with open_file(copy_path(service, dataset_id, version), driver="GTiff") as dataset:
            return bands_text(dataset)


def estimated_seconds(raw_bytes: int) -> float:
    """Seconds a crop is estimated to take: one file opened plus the time per megabyte (as ``api.tiler``)."""
    from earthx.processing.plan import SECONDS_PER_ASSET, SECONDS_PER_INPUT_MB

    return SECONDS_PER_ASSET + SECONDS_PER_INPUT_MB * raw_bytes / 1_000_000


def give_back_if_cancelled(service: ListedDownloads, future: Future[Any]) -> None:
    """A crop cancelled before a thread took it never runs, so ``run`` never gives its place back: this does."""
    future.add_done_callback(lambda done: service.give_crop() if done.cancelled() else None)


@router.post(ROUTE + "/{dataset_id}/download")
async def listed_raster_crop(request: Request, dataset_id: str, body: CropRequest) -> Response:
    found = await _found(request, dataset_id)
    if isinstance(found, Response):
        return found
    service, block, look = found
    if not block.export:
        return _refused(403, "licence")
    if body.style not in STYLE_FORMATS:
        return _refused(400, f"style is one of {', '.join(STYLE_FORMATS)}")
    try:
        aoi = parse_aoi_geometry(body.aoi)
    except InvalidAoi as error:
        return _refused(400, str(error))
    entry = await _entry(service, dataset_id, block)
    if entry is None:
        return Response(status_code=404)
    direct = look.mode == "direct"
    reads = None
    if direct:
        host = host_of(block.endpoint)
        try:
            if await service.crawl_delay(host) > 0:
                return _refused(409, "crawl_delay")
            if not await service.same_version(dataset_id, block):
                return _refused(409, "source_changed")
        except (GatewayError, AssetRejected) as error:
            return _source_failed(error)
        reads = await service.rasters.reads(host)
        if reads is None:
            return Response(status_code=404)
    _, refusal = service.known_grid(dataset_id, block.version)
    if refusal is not None:
        return _grid_refused(refusal)
    if not service.take_crop():
        return _refused(429, "busy", retry=True)
    licences = _licences(service, entry)
    work = _CropWork(service, dataset_id, block, look, entry, licences, aoi, body.aoi, body.style,
                     None if reads is None else reads.policy)
    try:
        future = service.pool().submit(work.run)
    except RuntimeError:
        service.give_crop()
        return Response(status_code=503)
    give_back_if_cancelled(service, future)
    try:
        # A request that goes away does not free the place: the thread gives it back once it stopped reading.
        data = await asyncio.wrap_future(future)
    except Busy:
        return _refused(429, "busy", retry=True)
    except CropTooLarge:
        return _refused(413, "Choose a smaller AOI or download the whole file")
    except AoiOutsideFile:
        return _refused(400, "the AOI covers no pixel of the file with data")
    except AssetRejected:
        LOGGER.warning("raster download: the address of the file was refused")
        return Response(status_code=502)
    except ObjectStoreError as error:
        LOGGER.warning("raster download: the store failed: %s", type(error).__name__)
        return Response(status_code=503)
    except RasterioError as error:
        LOGGER.warning("raster download: the file is not readable: %s", type(error).__name__)
        return Response(status_code=502)
    except GridRefused as error:
        if error.code in HEADER_REFUSALS:
            service.remember_grid(dataset_id, block.version, error.code)
        return _grid_refused(error.code)
    except ValueError:
        return JSONResponse({"detail": "the file cannot be cropped", "code": "not_croppable"}, status_code=422)
    return Response(content=data, media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{dataset_id}_crop.zip"',
                             "Cache-Control": "no-store"})


#: The refusals that the header of a file decides alone, kept per version; ``crs_unusable`` of a crop may depend on its
#: AOI and is not kept.
HEADER_REFUSALS = frozenset({"no_crs", "rotated", "south_up"})


def _grid_refused(code: str) -> Response:
    return JSONResponse({"detail": "the file cannot be cropped without a warp of its grid", "code": code},
                        status_code=422)


@dataclass(slots=True)
class _CropWork:
    """One crop, run in a thread of the crop pool."""

    service: ListedDownloads
    dataset_id: str
    block: BlockAddress
    look: RasterLook
    entry: ListedFile
    licences: list[LicenseInfo]
    aoi: Any
    aoi_geojson: dict[str, Any]
    style: str
    policy: Any

    def run(self) -> bytes:
        try:
            return self._run()
        finally:
            self.service.give_crop()

    def _run(self) -> bytes:
        if self.policy is None:
            path = copy_path(self.service, self.dataset_id, self.block.version)
            with rasterio.Env(**crop_gdal_options(listed_raster_policy(frozenset())), **_STORE_OPTIONS):
                return self._crop(path, MAX_COPY_CROP_BYTES, "crop_copy")
        path = asset_path(self.block.endpoint, self.policy, dataset_id="listed", item_id="", asset="data",
                          resolve=self.service.rasters.resolve)
        host, address = host_of(self.block.endpoint), source_address(path)
        if not self.service.take_source(host, address):
            raise Busy
        try:
            with rasterio.Env(**listed_crop_gdal_options(self.policy)):
                return self._crop(path, MAX_DIRECT_CROP_BYTES, "crop_source")
        finally:
            self.service.give_source(host, address)

    def _crop(self, path: AssetPath, limit: int, way: Literal["crop_source", "crop_copy"]) -> bytes:
        with open_file(path, driver="GTiff") as dataset:
            plan = plan_crop(dataset, self.aoi)
            if plan.raw_bytes > limit or estimated_seconds(plan.raw_bytes) > MAX_CROP_SECONDS:
                raise CropTooLarge
            return crop_zip(dataset, plan, self.aoi, self.aoi_geojson, self.look, self.entry, self.licences,
                            way=way, style_format=self.style)
