"""Tiles of a job result, read from the object store without a database (M4-13c-5, plan §3.4).

``/results/{result_id}/…`` is the tile side of a finished raster job. The browser learns the
``result_id`` from the ``tiles`` link of the job's results document (`processing_route`); the
tiler knows no job, no recipe and no database row — only the file at
``results/{result_id}/result.tif`` and what the store itself says about it:

* **Its life.** The bucket rule deletes a result 7 days after it was written
  (`objectstore.results.RESULT_TTL`, adr/0015 §7.3), so ``Last-Modified + 7 days`` is the day it
  goes. A minute before that the route answers ``410`` (`MIN_REMAINING`); a file that is not there
  answers ``404``. The supervisor uploads before it closes the run and sets ``expires_at`` to the
  finish plus 7 days, so the tiler never serves past the API's own end of life.
* **Its shape on the map.** ``result.tif`` is the bounding box of the area (the download, unchanged);
  the tiles show only what ``mask.tif`` marks, so a result looks cut to the AOI — or, for "Whole scene"
  without an AOI, to the union of the footprints — and is transparent outside (Otto, 20.10.2026).
  The mask is the one in the download, read by the tiler: it works without any state of the browser, after
  a reload and for an API client. Both files take the same way in, the same checks and the same key.
* **Its bytes.** GDAL opens the files over ``/vsicurl/`` with URLs that `objectstore` signed for the
  internal endpoint, good for 15 minutes. That URL is not an address from a source and does not pass
  `gateway` (KLAERUNGEN B8, Nachtrag 2026-10-05, adr/0015 Nachtrag 2026-10-20); it never leaves this
  process. The tiler holds one read-only key of its own (`earthx-tiler`), not the worker's.

What this process remembers is two small entries per result for a few seconds — the ``HEAD`` answers (60 s)
and the signed URLs (10 minutes, so that GDAL's read cache, which is keyed by URL, still hits for the next
tile). Neither is state a second instance would miss: two instances answer a URL the same way.

* **Its numbers.** ``GET /results/{result_id}/statistics`` answers the statistics of the result's bands as the
  results document writes them (``name``, ``data_type``, ``statistics``), with ``percentile_1`` to ``percentile_99``
  from the histogram of `processing.statistics`, and a ``histogram`` of 64 bins for the slider of the range (UI-03d,
  ``[counts, edges]`` as rio-tiler writes one), and for a band of few whole values the count of each with the area of a
  pixel (``value_counts``, ``pixel_area_m2``), for the shares of classes (M5-16). It counts only what the tile shows: the pixels ``mask.tif`` marks, and
  of those the valid ones. A raster of more than :data:`STATISTICS_MAX_PIXELS` (4096 x 4096) pixels is read on a grid an
  whole factor coarser (an overview where the file has one; ``nearest`` where not), in strips, so the memory stays
  small and the numbers the same on every machine. The answer does not say so. This one route lifts the "statistics
  are not served" of plan M4-13c §5 (Otto, NM4-65, 1.11.2026, adr/0006 Nachtrag NM4-65): the range of a result's
  colour scale is entered as percentiles, and the results document holds only the 2 and the 98 % value.

Not here, on purpose: ``op``, ``expression`` and every other free parameter (``400``), info and point queries
(plan M4-13c §5).
"""

from __future__ import annotations

import logging
import math
import threading
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

import numpy
import rasterio
from fastapi import Depends, HTTPException, Path, Request
from rasterio.enums import Resampling
from rasterio.transform import Affine
from rasterio.windows import Window
from starlette.concurrency import run_in_threadpool
from starlette.responses import JSONResponse
from titiler.core.dependencies import BidxParams

from earthx.access.radar import gcp_key
from earthx.access.tiles import EarthxTilerFactory
from earthx.api.key_lock import LOCKED_HEADER, NO_STORE
from earthx.objectstore.errors import ObjectStoreError, ResultExpiring, ResultNotFound
from earthx.objectstore.results import (
    MIN_REMAINING,
    RESULT_TTL,
    Store,
    is_result_id,
    result_modified,
    result_written,
    signed_read,
)
from earthx.readers.cog import AS_WRITTEN, AssetPath, CogReader

LOGGER = logging.getLogger("earthx.api.result_tiles")

ROUTER_PREFIX = "/results/{result_id}"
RESULT_FILE = "result.tif"
MASK_FILE = "mask.tif"
# `AssetPath` carries a dataset and an item for the statistics cache of a source; a result has neither
# and its statistics are not cached.
_NO_DATASET = "results"

# How long the answer of a `HEAD` is believed (plan §3.4: "höchstens 60 s").
HEAD_KEPT = timedelta(seconds=60)
# A signed URL is reused for 10 of its 15 minutes: GDAL's read cache is keyed by the URL, and a fresh
# signature for every tile would make each one open the file again.
URL_REUSED = timedelta(minutes=10)
CACHE_SIZE = 128

# The levels a result's TileJSON names: all of them from 0 (a tile of the coarsest overview) to the finest one a
# source is released at (`sentinel-2-c1-l2a`, `earthx.catalog.datasets`).
RESULT_MIN_ZOOM = 0
RESULT_MAX_ZOOM = 19

# The raster of a result is counted on at most this many pixels; a larger one on a coarser grid (`result_statistics`).
STATISTICS_MAX_PIXELS = 4096 * 4096
# Pixels per read of the statistics: a strip of rows of this size is in memory at a time, per band.
_STRIP_PIXELS = 1 << 20
# How long a client may keep the statistics at most; never beyond the end of the result's life.
STATISTICS_MAX_AGE = timedelta(minutes=5)

# TiTiler's free parameters, and the operator of a source's tile: a result is read as it is.
_REFUSED_PARAMETERS = ("expression", "algorithm", "algorithm_params", "op", "op_version", "params")

# GDAL asks `HEAD` first; a URL signed for GET is refused for it, and the fallback costs a request.
GDAL_OPTIONS = {"CPL_VSIL_CURL_USE_HEAD": "NO"}


@dataclass(slots=True)
class _Entry:
    modified: datetime
    checked: float
    urls: tuple[str, str] | None = None
    signed: float = 0.0
    #: The provider whose key the result was read with (M5-48 §2.10); such a result is not served here.
    keyed: str | None = None


class ResultKeyed(Exception):
    """A result read with a user's key: its owner's alone, and the tiler knows no account (M5-48 §2.10, J7)."""

    def __init__(self, provider: str) -> None:
        super().__init__("a result read with a user's key")
        self.provider = provider


class ResultSources:
    """The store as the tiler reads it: when a result was written, and a URL for GDAL."""

    def __init__(
        self,
        store: Store,
        *,
        clock: Callable[[], float],
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
        keyed: bool = False,
    ) -> None:
        #: ``True`` in `api` under ``/keyed/``: only results read with a key, the others are the tiler's (M5-48 §2.10).
        self.keyed = keyed
        self._store = store
        self._clock = clock
        self._now = now
        self._entries: OrderedDict[str, _Entry] = OrderedDict()
        self._lock = threading.Lock()

    def urls(self, result_id: str) -> tuple[str, str]:
        """Readable URLs for ``result.tif`` and ``mask.tif``; :class:`ResultNotFound` or :class:`ResultExpiring` otherwise.

        Blocking (a ``HEAD`` for each file to the store at most every 60 s per result): called off the event loop.
        The end of life is that of ``result.tif``; the mask was uploaded with it.
        """
        with self._lock:
            entry = self._entries.get(result_id)
        if entry is None or self._clock() - entry.checked >= HEAD_KEPT.total_seconds():
            modified, keyed = result_written(self._store, result_id, RESULT_FILE)
            result_modified(self._store, result_id, MASK_FILE)  # a result without its mask is not served
            # Asked again, the files are the same: the URLs signed for them stay good for their own 10 minutes.
            entry = _Entry(modified, self._clock(), *(() if entry is None else (entry.urls, entry.signed)), keyed=keyed)
        if (entry.keyed is not None) != self.keyed:
            self._remember(result_id, entry)
            if entry.keyed is None:
                raise ResultNotFound("a result read without a key is the tiler's")
            raise ResultKeyed(entry.keyed)
        end = entry.modified + RESULT_TTL
        if end - self._now() < MIN_REMAINING:
            raise ResultExpiring("the result expires in less than 60 seconds")
        if entry.urls is None or self._clock() - entry.signed >= URL_REUSED.total_seconds():
            entry.urls = (
                signed_read(self._store, result_id, RESULT_FILE, not_after=end, now=self._now()),
                signed_read(self._store, result_id, MASK_FILE, not_after=end, now=self._now()),
            )
            entry.signed = self._clock()
        self._remember(result_id, entry)
        return entry.urls

    def _remember(self, result_id: str, entry: _Entry) -> None:
        with self._lock:
            self._entries[result_id] = entry
            self._entries.move_to_end(result_id)
            while len(self._entries) > CACHE_SIZE:
                self._entries.popitem(last=False)


    def remaining(self, result_id: str) -> timedelta:
        """How long the result is served, as of the last :meth:`urls`; zero for one this process has forgotten."""
        with self._lock:
            entry = self._entries.get(result_id)
        return timedelta(0) if entry is None else max(timedelta(0), entry.modified + RESULT_TTL - self._now())


def gdal_path(url: str) -> str:
    """The path GDAL reads: the signed URL, as it came from `objectstore`."""
    return f"/vsicurl/{url}"


def stored_path(url: str, *, dataset_id: str, asset: str) -> AssetPath:
    """The path of a file in the platform's own store, from a URL that `objectstore` signed for the internal endpoint:
    a job result's mask here, and the copy of a listed raster (A14b, ``api.listed_raster_route``). The one place outside
    ``readers.cog`` that builds a path, as adr/0015 §14c agreed for the store, which is no source and does not pass
    `gateway`; the URL never leaves the process."""
    return AssetPath(gdal_path(url), dataset_id=dataset_id, item_id="", asset=asset, georeferencing=AS_WRITTEN)


class ResultPath(AssetPath):
    """The path of ``result.tif``, with the path of the ``mask.tif`` beside it."""

    __slots__ = ("mask",)

    def __new__(cls, path: str, *, mask: AssetPath) -> ResultPath:
        # Read as the file says (DS-04d A3): a result in radar geometry by the spline of its GCPs, like its scenes.
        self = super().__new__(cls, path, dataset_id=_NO_DATASET, item_id="", asset=RESULT_FILE, georeferencing=AS_WRITTEN)
        self.mask = mask
        return self


class ResultReader(CogReader):
    """A result as the map shows it: only the pixels the mask marks, transparent elsewhere.

    The mask is the ``mask.tif`` of the download — 1 inside the area (all touched pixels of the AOI, or the
    union of the footprints), 0 outside — on the grid of the result, read for the same tile with ``nearest``.
    The files themselves are not changed.
    """

    @property
    def minzoom(self) -> int:
        """Level 0: a tile far out reads the coarsest overview of the file and the map keeps the picture.

        rio-tiler's own value is the level of the file's coarsest overview, from which the result would vanish
        when zooming out of it (Otto, 25.10.2026).
        """
        return RESULT_MIN_ZOOM

    @property
    def maxzoom(self) -> int:
        """At least level 19, like the finest source: the map asks the tiler for the file's own pixels there.

        rio-tiler's value is the level nearest the pixel size; beyond it the browser stretches the last tile it
        has, so a result looked blurrier than the scene it was made from (Otto, 25.10.2026).
        """
        return max(RESULT_MAX_ZOOM, self._maxzoom)

    def tile(self, tile_x: int, tile_y: int, tile_z: int, **kwargs: Any) -> Any:
        # A result holds the bands of its job's `output.bands`, named by their descriptions; the browser picks one by its
        # `bidx` (NM4-43d). One the file lacks is the caller's mistake, not an `IndexError` out of rio-tiler (a `500`).
        count = self.dataset.count
        if any(not 1 <= index <= count for index in kwargs.get("indexes") or ()):
            raise HTTPException(status_code=400, detail=f"the result has {count} band(s); bidx is 1 to {count}")
        # A result in radar geometry is drawn slice by slice as its scenes are, pixel on pixel (DS-04d); its mask too.
        image = self.tile_by_slices(tile_x, tile_y, tile_z, **kwargs)
        if image is None:
            image = super().tile(tile_x, tile_y, tile_z, **kwargs)
        with CogReader(self.input.mask, tms=self.tms) as mask:
            options = {"tilesize": image.width, "indexes": 1, "resampling_method": "nearest"}
            inside = mask.tile_by_slices(tile_x, tile_y, tile_z, **options)
            if inside is None:
                inside = mask.tile(tile_x, tile_y, tile_z, **options)
        outside = numpy.ma.getdata(inside.array)[0] == 0
        image.array = numpy.ma.MaskedArray(
            numpy.ma.getdata(image.array), mask=numpy.ma.getmaskarray(image.array) | outside[None]
        )
        return image


def open_result(src_path: Any, **reader_params: Any) -> ResultReader:
    return ResultReader(src_path, **reader_params)


async def result_path(
    request: Request, result_id: Annotated[str, Path(description="the result of a finished job")]
) -> AssetPath:
    """Turn a ``result_id`` into something a reader may open — and nothing else.

    The shape is checked before anything is read, so a made-up identifier costs no request to the
    store. ``404`` for a result that is not there and for one that was never written, ``410`` from a minute
    before its end, ``503`` when the store cannot be reached or this process has no key for it.
    """
    for name in _REFUSED_PARAMETERS:
        if name in request.query_params:
            raise HTTPException(status_code=400, detail=f"{name!r} is not accepted on a result's tiles")
    if not is_result_id(result_id):
        raise HTTPException(status_code=404, detail="there is no such result")
    sources: ResultSources | None = getattr(request.app.state, "earthx_results", None)
    if sources is None:
        raise HTTPException(status_code=503, detail="results are not served by this process")
    try:
        result_url, mask_url = await run_in_threadpool(sources.urls, result_id)
    except ResultNotFound:
        raise HTTPException(status_code=404, detail="there is no such result") from None
    except ResultExpiring:
        raise HTTPException(status_code=410, detail="the result has expired") from None
    except ResultKeyed as keyed:
        # Before any byte of it is read: the owner's tiles come from `api` with the session (`api.keyed_results`).
        raise HTTPException(
            status_code=403,
            detail="this result was made with your own key and is shown only to you",
            headers={LOCKED_HEADER: keyed.provider, "Cache-Control": NO_STORE},
        ) from None
    except ObjectStoreError:
        LOGGER.warning("the result store could not be read")
        raise HTTPException(status_code=503, detail="the result store is not available; try again") from None
    mask = stored_path(mask_url, dataset_id=_NO_DATASET, asset=MASK_FILE)
    return ResultPath(gdal_path(result_url), mask=mask)


def result_statistics(path: ResultPath, env: dict[str, str]) -> list[dict[str, Any]]:
    """The bands of ``result.tif`` with their statistics over the pixels ``mask.tif`` marks (NM4-65).

    Blocking: GDAL reads over HTTP. Strips of rows, band by band into the histograms of
    :class:`~earthx.processing.statistics.BandStatistics`, in a fixed order. More than :data:`STATISTICS_MAX_PIXELS`
    pixels are read on a grid ``k`` times coarser (``k`` the smallest whole number that fits, ``nearest``; the file's
    overview where it has one). A band without a valid pixel inside the mask has ``count`` 0 and ``valid_percent`` 0.
    """
    from earthx.processing.core import area_factor, class_figures, pixel_area_m2
    from earthx.processing.statistics import MEASURE_PERCENTILES, BandStatistics

    with rasterio.Env(**env), CogReader(path) as result, CogReader(path.mask) as mask:
        # The files' own pixels, never warped: a result in radar geometry is counted as the job counted it (DS-04d).
        raster, marks = result.raw, mask.raw
        same_grid = (marks.width, marks.height) == (raster.width, raster.height) and gcp_key(marks) == gcp_key(raster)
        if not same_grid or not marks.transform.almost_equals(raster.transform):
            raise HTTPException(status_code=502, detail="the mask does not belong to the result")
        try:
            bands = [BandStatistics(dtype) for dtype in raster.dtypes]
        except TypeError:
            detail = "statistics are not served for the data type of this result"
            raise HTTPException(status_code=422, detail=detail) from None
        factor = area_factor(raster.width, raster.height, STATISTICS_MAX_PIXELS)
        width, rows = -(-raster.width // factor), -(-raster.height // factor)
        step = max(1, _STRIP_PIXELS // width)
        inside_pixels = 0
        # A result in radar geometry has no CRS of its pixels, only GCPs: no area then.
        grid = None if raster.gcps[0] else raster.crs
        pixel_area = pixel_area_m2(raster.transform * Affine.scale(factor), grid, width, rows)
        for top in range(0, rows, step):
            height = min(step, rows - top)
            window = Window(0, top * factor, raster.width, min(height * factor, raster.height - top * factor))
            shape = (raster.count, height, width)
            data = raster.read(window=window, out_shape=shape, masked=True, resampling=Resampling.nearest)
            inside = marks.read(1, window=window, out_shape=(height, width), resampling=Resampling.nearest) != 0
            inside_pixels += int(inside.sum())
            for values, statistics in zip(data, bands, strict=True):
                counted = inside & ~numpy.ma.getmaskarray(values)
                statistics.add(numpy.ma.getdata(values)[counted])
        names = [name or str(index) for index, name in enumerate(raster.descriptions, start=1)]
        return [
            {
                "name": name,
                "data_type": dtype,
                "statistics": statistics.summary(max(inside_pixels, 1), MEASURE_PERCENTILES)
                | ({"histogram": statistics.histogram()} if statistics.count else {})
                | class_figures(statistics, pixel_area),
            }
            for name, dtype, statistics in zip(names, raster.dtypes, bands, strict=True)
        ]


class ResultTilerFactory(EarthxTilerFactory):
    """TiTiler's tile and TileJSON routes over a result, and the one statistics route of ours."""

    def register_routes(self) -> None:
        self.tile()
        self.tilejson()
        self.statistics_route()

    def statistics_route(self) -> None:
        """Register ``GET /statistics``: the numbers of the bands inside the area, for the colour scale (NM4-65)."""

        @self.router.get(
            "/statistics",
            response_class=JSONResponse,
            responses={200: {"content": {"application/json": {}}, "description": "Statistics of the result's bands."}},
            operation_id=f"{self.operation_prefix}getResultStatistics",
        )
        async def statistics(
            request: Request,
            src_path=Depends(self.path_dependency),
            env=Depends(self.environment_dependency),
        ) -> JSONResponse:
            bands = await run_in_threadpool(result_statistics, src_path, env)
            # The path dependency has looked the result up, so the entry of its life is there.
            remaining = request.app.state.earthx_results.remaining(request.path_params["result_id"]) - MIN_REMAINING
            age = max(0, math.floor(min(STATISTICS_MAX_AGE, remaining).total_seconds()))
            return JSONResponse({"bands": bands}, headers={"Cache-Control": f"private, max-age={age}"})


def result_environment(request: Request) -> dict[str, str]:
    """The central GDAL configuration (M1-03) plus the one setting a signed URL needs."""
    return {**request.app.state.earthx_gdal_options, **GDAL_OPTIONS}


def _no_process() -> None:
    return None


def build_result_factory(path_dependency: Callable[..., Any] = result_path) -> ResultTilerFactory:
    return ResultTilerFactory(
        path_dependency=path_dependency,
        reader=open_result,
        # `BidxParams`, not TiTiler's default: that one takes an `expression`.
        layer_dependency=BidxParams,
        # No `algorithm`: TiTiler's default would put it into the schema (`_REFUSED_PARAMETERS` answers it).
        process_dependency=_no_process,
        environment_dependency=result_environment,
        router_prefix=ROUTER_PREFIX,
        name="result-tiles",
    )
