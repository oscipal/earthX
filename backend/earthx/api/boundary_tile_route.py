"""The vector tiles of a boundary set of the statistics map (A21a; docs/plans/anzeige/a21-statistik-auf-der-karte.md §4.2).

    GET /boundaries/{set_id}/{stand}/{z}/{x}/{y}.mvt   the tile, as stored in ``tiles.pmtiles``

Served only for a row of ``earthx_boundary_set`` that is ``built``: its licence is of class K1 or K2, which
``catalog-load`` checked when it wrote the row (``boundaries.yaml``). ``404`` for a set or stand that is not built,
``204`` for a tile outside the set's extent or zooms, or one the archive does not have.

The files are those the build uploaded to ``reference/boundaries/{set_id}/{stand}/``; they are read by range like the
tiles of a listed entry (:mod:`earthx.api.vector_tile_route`, A4), with the same answers to a failing store or archive. A
reader is kept per set, stand, hash and time of the build, so a stand built again is read anew, also from the same file.
A log line ``boundary tile failed`` names the status and the class of an error, never the set or the tile.
"""

from __future__ import annotations

import datetime
import logging
from collections import OrderedDict
from dataclasses import dataclass, field

from fastapi import APIRouter, Request, Response
from fastapi.concurrency import run_in_threadpool

from earthx.api.vector_tile_route import (
    _GZIP,
    _MVT_TYPE,
    _NO_COMPRESSION,
    CACHE_CONTROL,
    MAX_TILE_BYTES,
    MVT,
    READER_CACHE_SIZE,
    _Archive,
)
from earthx.catalog.display_tiles import Tile, tile_meets
from earthx.objectstore.errors import ObjectStoreError, ResultNotFound
from earthx.objectstore.reference import boundary_prefix, read_boundary_range
from earthx.objectstore.results import Store
from earthx.readers.pmtiles import PMTilesError, PMTilesReader

__all__ = ["BoundaryTiles", "router"]

LOGGER = logging.getLogger("earthx.api.boundary_tile_route")

_BUILT = """
SELECT built_sha256, west, south, east, north, min_zoom, max_zoom, built_at FROM public.earthx_boundary_set
WHERE set_id = %s AND stand = %s AND status = 'built'
"""

router = APIRouter()


@dataclass(slots=True)
class BoundaryTiles:
    """What the route needs: a pool of ``api`` and the object store."""

    pool: object
    store: Store
    cache_size: int = READER_CACHE_SIZE
    _archives: OrderedDict[tuple[str, str, str, datetime.datetime], _Archive] = field(default_factory=OrderedDict,
                                                                                      init=False)

    async def built(self, set_id: str, stand: str) -> tuple | None:
        async with self.pool.connection() as conn:  # type: ignore[attr-defined]
            cursor = await conn.execute(_BUILT, (set_id, stand))
            return await cursor.fetchone()

    def archive(self, set_id: str, stand: str, digest: str, built_at: datetime.datetime) -> _Archive:
        """The reader of one build, the least recently used one dropped beyond ``cache_size``; event loop only."""
        key = (set_id, stand, digest, built_at)
        found = self._archives.get(key)
        if found is None:
            store = self.store

            def read(offset: int, length: int) -> bytes:
                return read_boundary_range(store, set_id, stand, offset, length)

            found = self._archives[key] = _Archive(PMTilesReader(read))
            while len(self._archives) > self.cache_size:
                self._archives.popitem(last=False)
        else:
            self._archives.move_to_end(key)
        return found


def _read_tile(service: BoundaryTiles, set_id: str, stand: str, archive: _Archive, tile: Tile) -> tuple[bytes, int] | None:
    """The stored tile and the compression of the archive, or ``None``; the lock as in the route of A4."""
    with archive.lock:
        header = archive.reader.header
        if header.tile_type != _MVT_TYPE:
            raise PMTilesError("the archive holds no vector tiles")
        place = archive.reader.locate(tile.z, tile.x, tile.y)
    if place is None:
        return None
    offset, length = place
    if length > MAX_TILE_BYTES:
        raise PMTilesError("a tile larger than served")
    data = read_boundary_range(service.store, set_id, stand, offset, length)
    if len(data) != length:
        raise PMTilesError("the store gave a tile of another length")
    return data, header.tile_compression


def _failed(status: int, error: str) -> Response:
    LOGGER.warning("boundary tile failed", extra={"status": status, "error": error})
    return Response(status_code=status)


@router.get("/boundaries/{set_id}/{stand}/{z}/{x}/{y}.mvt")
async def boundary_tile(request: Request, set_id: str, stand: str, z: int, x: int, y: int) -> Response:
    service: BoundaryTiles | None = getattr(request.app.state, "earthx_boundary_tiles", None)
    if service is None:
        return Response(status_code=503)
    if not 0 <= z <= 24 or not 0 <= x < 2**z or not 0 <= y < 2**z:
        return Response(status_code=404)
    try:
        boundary_prefix(set_id, stand)
    except ValueError:
        return Response(status_code=404)
    row = await service.built(set_id, datetime.date.fromisoformat(stand))
    if row is None:
        return Response(status_code=404)
    digest, west, south, east, north, min_zoom, max_zoom, built_at = row
    tile = Tile(z, x, y)
    if not min_zoom <= z <= max_zoom or not tile_meets(tile, (west, south, east, north)):
        return Response(status_code=204)
    try:
        archive = service.archive(set_id, stand, digest, built_at)
        read = await run_in_threadpool(_read_tile, service, set_id, stand, archive, tile)
    except ResultNotFound:
        return Response(status_code=404)
    except ObjectStoreError as error:
        return _failed(503, type(error).__name__)
    except PMTilesError as error:
        return _failed(502, type(error).__name__)
    if read is None:
        return Response(status_code=204)
    data, compression = read
    headers = {"Cache-Control": CACHE_CONTROL}
    if compression == _GZIP:
        headers["Content-Encoding"] = "gzip"
    elif compression != _NO_COMPRESSION:
        return _failed(502, "tile_compression")
    return Response(content=data, media_type=MVT, headers=headers)
