"""The mosaic tile: the scenes of one overpass read into one tile (M4-17a, adr/0006 §4.2 M1).

`api` hands in the scenes as :class:`MosaicScenes` — already cleared through the gateway,
cut down to those that touch the tile, and sorted by
:func:`~earthx.access.crop_rules.mosaic_order` (M4-17b). This module only reads them, with
the rule of the crop, the export job and the mosaic job: per band and pixel the first valid
element in the order of the list (rio-tiler's ``FirstMethod``, the same rule as
:func:`~earthx.access.crop_rules.merge_first_valid`; S5). Nothing here sorts, and nothing
here opens an address that did not come in as an :class:`~earthx.readers.cog.AssetPath` or
a :class:`~earthx.readers.zarr_reader.ZarrAsset`.

**In portions of four** (:data:`MOSAIC_THREADS`, plan M4-17 Frage 5): rio-tiler reads a
portion in parallel and then asks whether every pixel is filled; a tile that the first
scenes cover is done without opening the rest.

**The GDAL configuration follows into the threads.** ``rasterio.Env`` lives in the thread
that entered it; the portion is read in threads of its own. The factory hands the reader the
configuration of the route (its ``environment_dependency``, ``tile_gdal_options`` of the gateway
policy, M1-03, NM4-26), and :meth:`MosaicTileReader.tile` enters it again around every scene.
"""

from __future__ import annotations

import asyncio
import threading
import time
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any

import morecantile
import rasterio
from attrs import define
from fastapi import Depends
from rasterio.warp import transform_bounds
from rio_tiler.constants import WGS84_CRS
from rio_tiler.errors import EmptyMosaicError, RioTilerError, TileOutsideBounds
from rio_tiler.models import ImageData
from rio_tiler.mosaic import mosaic_reader
from rio_tiler.mosaic.methods.defaults import FirstMethod
from shapely.geometry.base import BaseGeometry
from titiler.core.dependencies import DefaultDependency

from earthx.access.footprint_mask import cut_to_footprints, cut_to_raster
from earthx.access.tiles import EarthxTilerFactory, open_asset
from earthx.readers.cog import AssetPath
from earthx.readers.credential import Credential
from earthx.readers.zarr_reader import ZarrAsset

__all__ = [
    "MAX_CONCURRENT_TILES",
    "MAX_MOSAIC_THREADS",
    "MOSAIC_THREADS",
    "TILE_GATE",
    "ClientGone",
    "EarthxMosaicTilerFactory",
    "MosaicBandsDiffer",
    "MosaicLayout",
    "MosaicLayoutReader",
    "MosaicOutOfTime",
    "MosaicReaderParams",
    "MosaicScenes",
    "MosaicTileReader",
    "OverviewOptionRefused",
    "ReadBudget",
    "TileGate",
    "TilePlace",
    "grown_options",
    "open_mosaic",
]

#: Scenes read at the same time, and the size of the portion after which the tile is checked for full. Four after
#: Otto's run of 11.11.2026 (plan M5-30b §8.6): eight threads made a cold tile of swissALTI3D 25 % faster and a warm one
#: no faster (the read is bound by the CPU), and four stay under the six connections per host of the gateway.
MOSAIC_THREADS = 4
#: The most threads a reader may be given (the measurement compares counts up to this one).
MAX_MOSAIC_THREADS = 16
#: Mosaic tiles read at the same time in one process, the tile of a selection and the tile of a substitute alike. Two, by
#: Otto, 13.11.2026 (plan M5-30b §8.7): the read is bound by the CPU, so six tiles at once all finish late (the first view of
#: 124 swissALTI3D scenes drew its first tile after 3.9 s); two let the first come after about a second and cost the last
#: a little. The others wait for a place before their time budget starts, so waiting does not eat the 4 s.
MAX_CONCURRENT_TILES = 2
_TILE_SLOTS = threading.BoundedSemaphore(MAX_CONCURRENT_TILES)


class ClientGone(Exception):
    """The client of a tile hung up while the tile waited for its place: nobody reads the answer, so nothing is read for it."""


class TilePlace:
    """One of the places of the :class:`TileGate`, held from the gate until the reader has read the tile.

    Released once, from any thread: by the reader when it is done (so the place is held for the read and not for the
    rendering or the sending of the answer, which a slow client could stretch), or by the request that took it when the
    reader never ran. A second release does nothing.
    """

    def __init__(self, gate: TileGate, loop: asyncio.AbstractEventLoop) -> None:
        self._gate = gate
        self._loop = loop
        self._lock = threading.Lock()
        self._released = False

    def release(self) -> None:
        with self._lock:
            if self._released:
                return
            self._released = True
        try:
            self._loop.call_soon_threadsafe(self._gate._give_back, self._loop)
        except RuntimeError:  # the loop is closed: the process is going down, and the gate with it
            pass


class TileGate:
    """Where a tile waits for one of the :data:`MAX_CONCURRENT_TILES` places, **in the event loop** and not in a thread.

    The tile route of TiTiler is a synchronous function and runs in the thread pool the whole app shares (about 40
    threads). A tile that waited for its place inside the reader (:data:`_TILE_SLOTS`) held one of those threads while it
    waited, so a view of a hundred tiles of a big selection could leave the other synchronous routes of the app with no
    thread (plan M5-30b §8.11). Here the wait is an ``await`` before the tile is handed to the pool: a waiting tile costs
    a coroutine, and only the tiles that hold a place hold a thread.

    * **Order.** First come, first served (``asyncio.Semaphore`` wakes its waiters in order).
    * **A client that hangs up while it waits** is noticed (``gone`` is asked every :data:`POLL_S`) and leaves the queue
      without having taken a place; one that hangs up in the instant its place comes gives it back at once.
    * **The time budget** of the tile starts in the reader, after the place; waiting does not spend it.
    * **One loop.** A process has one event loop; the gate follows the loop it is used in (a test client may start one
      per request), as :class:`earthx.api.mosaic_tiles.ItemFetches` does.
    """

    #: Seconds between two looks at whether a waiting client is still there.
    POLL_S = 0.25

    def __init__(self, places: int = MAX_CONCURRENT_TILES) -> None:
        if places < 1:
            raise ValueError("a gate has at least one place")
        self.places = places
        self._loop: asyncio.AbstractEventLoop | None = None
        self._free: asyncio.Semaphore | None = None
        #: Tiles waiting for a place right now, in the loop the gate follows.
        self.waiting = 0

    def _semaphore(self) -> asyncio.Semaphore:
        loop = asyncio.get_running_loop()
        if loop is not self._loop or self._free is None:
            self._loop, self._free, self.waiting = loop, asyncio.Semaphore(self.places), 0
        return self._free

    def _give_back(self, loop: asyncio.AbstractEventLoop) -> None:
        if loop is self._loop and self._free is not None:
            self._free.release()

    async def enter(self, gone: Callable[[], Awaitable[bool]]) -> TilePlace:
        """Wait for a place and return it; :class:`ClientGone` if ``gone()`` says the client left before or as it came."""
        free = self._semaphore()
        loop = asyncio.get_running_loop()
        if free.locked():
            self.waiting += 1
            try:
                await self._wait(free, gone)
            finally:
                self.waiting -= 1
        else:
            await free.acquire()
        place = TilePlace(self, loop)
        try:
            left = await gone()
        except Exception:  # a transport that cannot say: the client is taken to be there
            left = False
        except BaseException:  # cancelled at this await: the place is taken and nobody else would give it back
            place.release()
            raise
        if left:
            place.release()
            raise ClientGone("the client hung up")
        return place

    async def _wait(self, free: asyncio.Semaphore, gone: Callable[[], Awaitable[bool]]) -> None:
        acquiring = asyncio.ensure_future(free.acquire())
        watching = asyncio.ensure_future(self._until_gone(gone))
        try:
            await asyncio.wait({acquiring, watching}, return_when=asyncio.FIRST_COMPLETED)
        except BaseException:
            # This request itself was cancelled while it waited: leave the queue, and give back a place that came at once.
            watching.cancel()
            await self._abandon(acquiring, free)
            raise
        watching.cancel()
        if not (acquiring.done() and not acquiring.cancelled()):
            await self._abandon(acquiring, free)
            raise ClientGone("the client hung up while its tile waited")

    @staticmethod
    async def _abandon(acquiring: asyncio.Future[bool], free: asyncio.Semaphore) -> None:
        acquiring.cancel()
        try:
            await asyncio.wait({acquiring})
        finally:
            # The place came in the same moment: it is nobody's, so it goes back, however often this await is cancelled.
            if acquiring.done() and not acquiring.cancelled():
                free.release()

    async def _until_gone(self, gone: Callable[[], Awaitable[bool]]) -> None:
        """Returns when the client has gone; never returns if the transport cannot say (the wait then goes on as it was)."""
        try:
            while not await gone():
                await asyncio.sleep(self.POLL_S)
        except Exception:
            await asyncio.get_running_loop().create_future()


#: The gate of the process, shared by the tile of a selection and the tile of a substitute (`api.tiler`).
TILE_GATE = TileGate()


class MosaicBandsDiffer(RioTilerError):
    """The scenes of one mosaic do not have the same number of bands: a ``422``, not a crash in rio-tiler's ``assert``."""

    status_code = 422


class MosaicOutOfTime(RioTilerError):
    """The time of a tile ran out before any scene was read: a ``503`` the client may ask again (adr/0032 §6.2)."""

    status_code = 503


class ReadBudget:
    """The time one mosaic tile may read for (adr/0032 §6.2, F6), and whether it ran out.

    The clock starts with the read of the tile. A scene that has not begun when the time is up is not read: the tile
    keeps what the scenes before it gave, in the order of the mosaic. Such a tile depends on how fast the source
    answered, so the route sends it with ``no-store`` (``timed_out``); a scene already being read finishes.
    """

    def __init__(self, seconds: float, *, clock: Callable[[], float] = time.monotonic) -> None:
        if not seconds > 0:
            raise ValueError("a read budget is a positive number of seconds")
        self.seconds = seconds
        self._clock = clock
        self._deadline: float | None = None
        self.timed_out = False

    def start(self) -> None:
        self._deadline = self._clock() + self.seconds

    def spent(self) -> bool:
        """``True`` once the time is up; from then on the budget says it timed out."""
        if self._deadline is not None and self._clock() >= self._deadline:
            self.timed_out = True
        return self.timed_out


class _NotRead(Exception):
    """A scene the budget left out; skipped like a scene outside the tile."""


class OverviewOptionRefused(RioTilerError):
    """A tile option that would change the neighbours a step with a halo reads (M5-10): a ``400``."""

    status_code = 400


def grown_options(halo: int, physical: bool, kwargs: dict[str, Any]) -> dict[str, Any]:
    """The reader options of an overview tile under steps (M5-10 part B, plan §11): values, and a halo if a step needs one.

    ``physical`` reads the values with the scale and offset of the file, as the steps compute (adr/0014 §5.4). A ``halo``
    grows the tile by that many of its pixels, read ``bilinear`` as an operator tile with a ``focal`` first step is (plan
    M5-10 F4); a ``buffer`` or another resampling of the request is refused there, because the step gives the halo back.
    """
    options = dict(kwargs)
    if physical:
        options["unscale"] = True
    if halo:
        if options.get("buffer") or options.get("resampling_method", "bilinear") not in (None, "bilinear"):
            raise OverviewOptionRefused("buffer and resampling cannot be used with a step that reads the neighbours of each pixel")
        options.update(buffer=halo, resampling_method="bilinear", reproject_method="bilinear")
    return options


@dataclass(frozen=True, slots=True)
class MosaicScenes:
    """The scenes of one mosaic tile in the order they are read, and where the whole mosaic lies.

    ``bounds`` is west, south, east, north in EPSG:4326 over every scene of the URL, not only
    those of the tile: a TileJSON names the extent of the layer. ``budget`` is the time the tile may read
    for; ``None`` for a TileJSON, which reads no tile. ``place`` is the place at the :class:`TileGate` the tile waited for
    in the event loop; the reader gives it back when it has read the tile.
    """

    dataset_id: str
    scenes: tuple[AssetPath | ZarrAsset, ...]
    bounds: tuple[float, float, float, float]
    budget: ReadBudget | None = field(default=None, compare=False)
    place: TilePlace | None = field(default=None, compare=False)
    #: Footprints (EPSG:4326) the tile is masked to, for the picture a substitute draws over the hits of a search; ``None`` otherwise.
    mask: BaseGeometry | None = field(default=None, compare=False)
    #: Steps run on the tile of a substitute (M5-10 part B): its values are read with the file's scale and offset.
    physical: bool = False
    #: The pixels a ``focal`` first step of those steps needs around the tile, read with each scene.
    halo: int = 0

    def __post_init__(self) -> None:
        if not self.scenes:
            raise ValueError("a mosaic has at least one scene")
        for scene in self.scenes:
            if not isinstance(scene, (AssetPath, ZarrAsset)):
                raise TypeError("a mosaic reads scenes the gateway cleared, not plain strings (KLAERUNGEN B8)")


@dataclass(frozen=True, slots=True)
class MosaicLayout:
    """What the TileJSON of a mosaic needs and no more: the order the scenes are read in and where the mosaic lies.

    It comes from the stored selection and holds no scene, so nothing was fetched and no address cleared for it. What the
    selection says of the bands is what the TileJSON names of them: ``bands`` the band or the three bands a picture with
    steps shows, ``unit`` their common unit, ``data_type`` the data type the scenes share.
    """

    dataset_id: str
    order: tuple[str, ...]
    bounds: tuple[float, float, float, float]
    bands: tuple[str, ...] | None = None
    unit: str | None = None
    data_type: str | None = None


@dataclass(frozen=True, slots=True)
class MosaicReaderParams:
    """What the mosaic factory passes its reader besides the scenes: the GDAL configuration of the route."""

    gdal_config: Mapping[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {"gdal_config": dict(self.gdal_config)}


class MosaicTileReader:
    """What TiTiler's tile and TileJSON routes need of a reader, over the scenes of a mosaic.

    ``threads`` is the number of scenes read at the same time and the size of a portion; the routes leave it at
    :data:`MOSAIC_THREADS`, the measurement of the tile path (`api.measure_tiles`) compares other counts.
    """

    def __init__(
        self,
        source: MosaicScenes,
        *,
        tms: morecantile.TileMatrixSet | None = None,
        gdal_config: Mapping[str, Any] | None = None,
        threads: int = MOSAIC_THREADS,
        credential: Credential | None = None,
        account: str | None = None,
        **options: Any,
    ) -> None:
        if not isinstance(source, MosaicScenes):
            raise TypeError("a mosaic tile reads MosaicScenes")
        if not 1 <= threads <= MAX_MOSAIC_THREADS:
            raise ValueError(f"threads is 1 to {MAX_MOSAIC_THREADS}")
        self.threads = threads
        self.source = source
        self.tms = tms or morecantile.tms.get("WebMercatorQuad")
        self.gdal_config = dict(gdal_config or {})
        self.options = options
        # A scene on a key host is opened with the user's key in the thread that reads it (M5-47 G9, M5-46 §10.3).
        self._key = {} if credential is None and account is None else {"credential": credential, "account": account}

    def __enter__(self) -> MosaicTileReader:
        return self

    def __exit__(self, *exc_info: Any) -> None:
        return None

    @property
    def minzoom(self) -> int:
        return self.tms.minzoom

    @property
    def maxzoom(self) -> int:
        return self.tms.maxzoom

    @property
    def order(self) -> tuple[str, ...]:
        """The item ids in the order the tile reads them."""
        return tuple(scene.item_id for scene in self.source.scenes)

    def get_geographic_bounds(self, crs: Any) -> tuple[float, float, float, float]:
        if crs == WGS84_CRS:
            return self.source.bounds
        return transform_bounds(WGS84_CRS, crs, *self.source.bounds, densify_pts=21)

    def info(self) -> Any:
        """The bands of the first scene; the scenes of one mosaic carry the same bands (M4-12a)."""
        with open_asset(self.source.scenes[0], tms=self.tms, **self._key, **self.options) as reader:
            return reader.info()

    def tile(self, tile_x: int, tile_y: int, tile_z: int, **kwargs: Any) -> ImageData:
        """The tile, scene by scene in the order of the list, the first valid pixel winning.

        Only ``TileOutsideBounds`` skips a scene, and the end of the read budget: a scene that has not begun when
        the time is up is left out, so the tile keeps what the scenes before it gave. Any other failure fails the
        tile: a scene left out silently would let another one win where they overlap.

        At most :data:`MAX_CONCURRENT_TILES` tiles are read at once in the process; a tile waits for its place before
        its budget starts. A tile of the routes has waited at the :class:`TileGate` already, in the event loop and not in a
        thread, so this guard does not block a thread of the pool for them; it holds for a reader that is called without the
        gate (the measurement of the tile path).
        """
        try:
            if self.source.physical or self.source.halo:
                kwargs = grown_options(self.source.halo, self.source.physical, kwargs)
            with _TILE_SLOTS:
                image = self._read_tile(tile_x, tile_y, tile_z, **kwargs)
            if self.source.mask is not None:
                image = cut_to_footprints(image, self.source.mask, self.tms.rasterio_crs)
            return image
        finally:
            if self.source.place is not None:
                self.source.place.release()

    def _read_tile(self, tile_x: int, tile_y: int, tile_z: int, **kwargs: Any) -> ImageData:
        band_counts: set[int] = set()
        lock = threading.Lock()
        budget = self.source.budget
        if budget is not None:
            budget.start()

        def read(scene: AssetPath | ZarrAsset, x: int, y: int, z: int, **options: Any) -> ImageData:
            if budget is not None and budget.spent():
                raise _NotRead
            with rasterio.Env(**self.gdal_config), open_asset(scene, tms=self.tms, **self._key, **self.options) as reader:
                image = reader.tile(x, y, z, **options)
                if self.source.halo:
                    image = cut_to_raster(image, reader.crs, reader.bounds)
            with lock:
                band_counts.add(image.count)
                if len(band_counts) > 1:
                    raise MosaicBandsDiffer("the scenes of a mosaic have to have the same number of bands")
            return image

        try:
            image, _ = mosaic_reader(
                list(self.source.scenes),
                read,
                tile_x,
                tile_y,
                tile_z,
                pixel_selection=FirstMethod(),
                threads=self.threads,
                chunk_size=self.threads,
                allowed_exceptions=(TileOutsideBounds, _NotRead),
                **kwargs,
            )
        except EmptyMosaicError:
            if budget is not None and budget.timed_out:
                raise MosaicOutOfTime("the tile ran out of time before a scene was read; ask again") from None
            raise TileOutsideBounds("the tile does not touch these scenes") from None
        return image


class MosaicLayoutReader:
    """What the TileJSON route of the factory needs of a reader, over a :class:`MosaicLayout`: no file is opened.

    The bands, the unit and the data type are those the selection stored when it was created. The value range and the
    descriptions of the bands are in the files only, so the document does not carry them.
    """

    def __init__(self, source: MosaicLayout, *, tms: morecantile.TileMatrixSet | None = None, **_: Any) -> None:
        self.source = source
        self.tms = tms or morecantile.tms.get("WebMercatorQuad")

    def __enter__(self) -> MosaicLayoutReader:
        return self

    def __exit__(self, *exc_info: Any) -> None:
        return None

    @property
    def minzoom(self) -> int:
        return self.tms.minzoom

    @property
    def maxzoom(self) -> int:
        return self.tms.maxzoom

    @property
    def order(self) -> tuple[str, ...]:
        return self.source.order

    @property
    def bands(self) -> tuple[str, ...] | None:
        return self.source.bands

    @property
    def unit(self) -> str | None:
        return self.source.unit

    def get_geographic_bounds(self, crs: Any) -> tuple[float, float, float, float]:
        if crs == WGS84_CRS:
            return self.source.bounds
        return transform_bounds(WGS84_CRS, crs, *self.source.bounds, densify_pts=21)

    def info(self) -> SimpleNamespace:
        return SimpleNamespace(band_descriptions=None, dtype=self.source.data_type, minmax=None)


def open_mosaic(src_path: Any, **reader_params: Any) -> MosaicTileReader | MosaicLayoutReader:
    """The reader of the mosaic factory, in the shape TiTiler calls it (``self.reader(src_path, …)``)."""
    if isinstance(src_path, MosaicLayout):
        return MosaicLayoutReader(src_path, **reader_params)
    return MosaicTileReader(src_path, **reader_params)


@define(kw_only=True)
class EarthxMosaicTilerFactory(EarthxTilerFactory):
    """The tile and the TileJSON of :class:`EarthxTilerFactory`, over a mosaic, and nothing else.

    No ``/info``, ``/statistics``, ``/point`` or ``/tilesets``: the viewer measures the stretch
    on one scene as before (plan M4-17 §6), and a route nobody needs is a route nobody secures.

    The reader's parameters are the GDAL configuration of the route (:class:`MosaicReaderParams`);
    a ``reader_dependency`` handed in would replace it silently, so it is refused. `api` hands in a reader of its
    own for a mosaic with steps (NM4-04); `access` imports nothing of the worker core that reads it.
    """

    reader: Any = open_mosaic
    # A mosaic is drawn with tiles of 512 px (NM4-29 §15): its tiles are dear and a view asks for a third of them.
    tile_size: int = 512

    def __attrs_post_init__(self) -> None:
        if self.reader_dependency is not DefaultDependency:
            raise TypeError("the mosaic factory sets its own reader_dependency (the GDAL configuration of the route)")
        environment = self.environment_dependency

        def mosaic_reader_params(env: dict[str, Any] = Depends(environment)) -> MosaicReaderParams:  # noqa: B008
            return MosaicReaderParams(env)

        self.reader_dependency = mosaic_reader_params
        super().__attrs_post_init__()

    def tilejson_extras(self, src_dst: Any) -> dict[str, Any]:
        """``earthx:order``: the scenes in the order a tile reads them, so a client below the mosaic's
        first zoom level can stack single scenes the same way (plan M4-17 §4.1, §4.6); with steps also their ``unit``
        (NM4-04)."""
        return {**super().tilejson_extras(src_dst), "earthx:order": list(src_dst.order)}

    def register_routes(self) -> None:
        self.tile()
        self.tilejson()
