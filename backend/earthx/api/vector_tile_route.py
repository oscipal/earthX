"""The vector tiles and the style of a listed entry's vector block (adr/0039 §5.2; A4 plan §3.5).

    GET /listed/{dataset_id}/vector/{z}/{x}/{y}.mvt   the tile, as stored in ``tiles.pmtiles``
    GET /listed/{dataset_id}/style                    ``style.json`` of the version

The block comes from ``catalog.display_checks.servable_block``, the rule of the map images (A3): visible with tier and
approval, the entry published with a licence whose class allows the kind *now*, ``paid_offer`` included, its host not
blocked. ``410`` for a tombstone, ``404`` where nothing may be served or the block is no vector block, ``204`` for a
tile the archive does not have or the block does not show.

The files are those the worker uploaded to ``display/{dataset_id}/{version}/``; the version of the block names the
prefix. A tile is read by range, header and directories once per process and version (a small LRU of readers); the
bytes go out unchanged, with ``Content-Encoding`` as the header of the archive says. The object store client blocks, so
every read runs in a worker thread. The style is not validated here: ``processing.vector_style`` sits behind a package
that imports GDAL, which ``api`` does not take on for a schema check the import already made.

Files that expired are ``404``, any other failure of the store ``503``, an archive that is malformed ``502``. A log line
names the class of an error, never the entry, the tile or a key.
"""

from __future__ import annotations

import logging
import threading
from collections import OrderedDict
from collections.abc import Collection, Mapping
from dataclasses import dataclass, field
from typing import Literal

from fastapi import APIRouter, Request, Response
from fastapi.concurrency import run_in_threadpool

from earthx.catalog.display import DisplayKind, DisplayRules, read_display_rules
from earthx.catalog.display_checks import servable_block
from earthx.catalog.display_tiles import BlockAddress, Tile, tile_meets
from earthx.catalog.licences import LicenceTerm, load_licences
from earthx.catalog.listed import BlockScope, load_blocked
from earthx.catalog.sources import read_sources
from earthx.objectstore.display import artifact_prefix, read_range
from earthx.objectstore.errors import ObjectStoreError, ResultNotFound
from earthx.objectstore.results import Store
from earthx.readers.pmtiles import PMTilesError, PMTilesReader

__all__ = ["READER_CACHE_SIZE", "VectorTiles", "open_vector_tiles", "router"]

LOGGER = logging.getLogger("earthx.api.vector_tile_route")

#: How many archives a process keeps the header and directories of.
READER_CACHE_SIZE = 256
CACHE_CONTROL = "public, max-age=3600"
MVT = "application/vnd.mapbox-vector-tile"
#: The style is a small file (A4 plan §5); a larger one is not ours.
MAX_STYLE_BYTES = 256 * 1024
_MAX_ID = 256
_NO_COMPRESSION, _GZIP = 1, 2
_TILES, _STYLE = "tiles.pmtiles", "style.json"

router = APIRouter()


@dataclass(slots=True)
class _Archive:
    """One archive's reader; it is not safe for concurrent use, so its lock serialises the threads that read."""

    reader: PMTilesReader
    lock: threading.Lock = field(default_factory=threading.Lock)


@dataclass(slots=True)
class VectorTiles:
    """What the routes need: a pool of ``api``, the licence catalogue and rules of the image, the blocked hosts and the
    object store."""

    pool: object
    terms: Mapping[str, LicenceTerm]
    rules: DisplayRules
    blocked_hosts: Collection[str]
    store: Store
    cache_size: int = READER_CACHE_SIZE
    _archives: OrderedDict[tuple[str, str], _Archive] = field(default_factory=OrderedDict, init=False)

    async def block(self, dataset_id: str) -> BlockAddress | Literal["gone"] | None:
        async with self.pool.connection() as conn:  # type: ignore[attr-defined]
            return await servable_block(conn, dataset_id, self.terms, self.rules, self.blocked_hosts)

    def archive(self, dataset_id: str, version: str) -> _Archive:
        """The reader of one version, the least recently used one dropped beyond ``cache_size``. Only the event loop
        calls this, so the table needs no lock."""
        key = (dataset_id, version)
        found = self._archives.get(key)
        if found is None:
            store = self.store

            def read(offset: int, length: int) -> bytes:
                return read_range(store, dataset_id, version, _TILES, offset, length)

            found = self._archives[key] = _Archive(PMTilesReader(read))
            while len(self._archives) > self.cache_size:
                self._archives.popitem(last=False)
        else:
            self._archives.move_to_end(key)
        return found


def open_vector_tiles(pool: object, store: Store) -> VectorTiles:
    """The vector tiles of the process: the licences, ``display_rules.yaml`` and ``blocked.yaml`` of the image."""
    terms = load_licences(read_sources()).terms
    rules = read_display_rules()
    blocked = frozenset(line.host for line in load_blocked() if line.scope is BlockScope.HOST and line.host)
    return VectorTiles(pool, terms, rules, blocked, store)


def _service(request: Request) -> VectorTiles | None:
    return getattr(request.app.state, "earthx_vector_tiles", None)


def _failed(error: Exception) -> Response:
    """The answer for a read that failed; only the class of the error is logged."""
    if isinstance(error, ResultNotFound):
        return Response(status_code=404)
    if isinstance(error, ObjectStoreError):
        LOGGER.warning("vector tile: the object store failed: %s", type(error).__name__)
        return Response(status_code=503)
    LOGGER.warning("vector tile: the archive is not readable: %s", type(error).__name__)
    return Response(status_code=502)


async def _servable(request: Request, dataset_id: str) -> tuple[VectorTiles, BlockAddress] | Response:
    service = _service(request)
    if service is None:
        return Response(status_code=503)
    if not 0 < len(dataset_id) <= _MAX_ID:
        return Response(status_code=404)
    block = await service.block(dataset_id)
    if block == "gone":
        return Response(status_code=410)
    if block is None or block.kind is not DisplayKind.VECTOR:
        return Response(status_code=404)
    try:
        artifact_prefix(dataset_id, block.version)
    except ValueError:
        return Response(status_code=404)
    return service, block


def _read_tile(archive: _Archive, tile: Tile) -> tuple[bytes, int] | None:
    """The stored tile and the compression of the archive, or ``None`` where the archive has no tile there."""
    with archive.lock:
        header = archive.reader.header
        if not header.min_zoom <= tile.z <= header.max_zoom:
            return None
        data = archive.reader.tile(tile.z, tile.x, tile.y)
        return None if data is None else (data, header.tile_compression)


@router.get("/listed/{dataset_id}/vector/{z}/{x}/{y}.mvt")
async def listed_vector_tile(request: Request, dataset_id: str, z: int, x: int, y: int) -> Response:
    if not 0 <= z <= 24 or not 0 <= x < 2**z or not 0 <= y < 2**z:
        return Response(status_code=404)
    found = await _servable(request, dataset_id)
    if isinstance(found, Response):
        return found
    service, block = found
    tile = Tile(z, x, y)
    if block.bounds is not None and not tile_meets(tile, block.bounds):
        return Response(status_code=204)
    try:
        read = await run_in_threadpool(_read_tile, service.archive(dataset_id, block.version), tile)
    except (ObjectStoreError, PMTilesError) as error:
        return _failed(error)
    if read is None:
        return Response(status_code=204)
    data, compression = read
    headers = {"Cache-Control": CACHE_CONTROL, "X-EarthX-Source": "copy"}
    if compression == _GZIP:
        headers["Content-Encoding"] = "gzip"
    elif compression != _NO_COMPRESSION:
        LOGGER.warning("vector tile: the archive has a tile compression that is not served")
        return Response(status_code=502)
    return Response(content=data, media_type=MVT, headers=headers)


@router.get("/listed/{dataset_id}/style")
async def listed_vector_style(request: Request, dataset_id: str) -> Response:
    found = await _servable(request, dataset_id)
    if isinstance(found, Response):
        return found
    service, block = found
    try:
        body = await run_in_threadpool(
            read_range, service.store, dataset_id, block.version, _STYLE, 0, MAX_STYLE_BYTES + 1
        )
    except ObjectStoreError as error:
        return _failed(error)
    if len(body) > MAX_STYLE_BYTES:
        LOGGER.warning("vector tile: the style is larger than served")
        return Response(status_code=502)
    return Response(
        content=body, media_type="application/json", headers={"Cache-Control": CACHE_CONTROL, "X-EarthX-Source": "copy"}
    )
