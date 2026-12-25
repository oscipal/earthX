"""``run``: one recipe, computed block by block into a COG in the work directory (adr/0014 §7).

The worker core (KLAERUNGEN B9): no database, no queue, no object store, no internal
API, no import of `gateway`. Everything it needs comes in the recipe; everything it
produces lands in ``workdir``. `jobs` uploads it (adr/0013, adr/0015); the local
runner keeps it (adr/0016).

**How it reads (L1, F10).** Each input asset is opened once per run through
``access.open_asset_ref``, so every address has passed ``check_url`` in `readers`
(§7.3 point 1). The first pass reads 1024 px blocks with ``part()`` in the input's
own grid (the finest of its assets) — an exact window, no warp — applies the scaling of
§5.4 and the ``pixel`` kernels, and writes a tiled GeoTIFF. A ``grid`` step is a pass of its own over the
previous file (approved F3). Reading happens on the calling thread, under the GDAL
options of `readers` entered on that thread (§7.3 point 2); there is no second
reading thread.

**What it writes (approved F9, as M3-18 §11/§13).** ``result.tif``, a deflate COG
over ``bbox(AOI ∩ raster bounds)`` that keeps every value inside that box, and
``mask.tif``, ``uint8`` on the same grid, ``1`` inside the AOI polygon. The bands of ``result.tif`` are those of
``output.bands``, in that order, each with its name as band description (NM4-43c, adr/0020 §8; the unit is in the
STAC properties, see :meth:`_Run.write_pass`). The steps run on a stock of named bands that the planner narrows to
what the output needs (:func:`~earthx.processing.plan.stock_steps`).

**Statistics (M4-32).** The last pass counts every band as it writes it
(:mod:`earthx.processing.statistics`): over the whole file into GDAL's ``STATISTICS_*``
band tags of ``result.tif``, as ``gdalinfo -stats`` would, and over the pixels the mask
marks into ``statistics`` of the band in the properties, which the map's colour scale
is taken from. The mask is written first, so that pass reads it block by block.

**Measuring steps (NM4-71, adr/0014 Nachtrag NM4-71).** A step that measures (``Operator.measures``, ``normalize`` version 4
with a statistical method) needs numbers over the AOI before it runs. The planner ends the
pass before it; that pass counts the bands of the step over the mask as it writes its ``float64`` work file
(:class:`_Measure`), a local pass over that file makes the percentiles exact
(:class:`~earthx.processing.statistics.PercentileRefinement`), and the step runs in the next pass with its numbers
(``Operator.with_measured``). The sources are read once. The numbers are reported in the property ``earthx:normalize``. A
work file is deleted as soon as the pass that reads it is done; ``cleanup`` does the rest after an error or a cancel.

**Progress and cancel (approved F5).** ``progress(done, total)`` after every block.
To stop, the callback raises :class:`~earthx.processing.errors.RunCancelled`; the
core removes every file it wrote and re-raises, as it does for any other failure.

**Scope (F2).** One input and one group; several assets of an item when they share one
grid or are nested (the coarser read onto the finest with ``nearest``, the result marked
resampled; :mod:`earthx.processing.source`). A group of several items is the mosaic of one
overpass (M4-12a, :mod:`earthx.processing.mosaic`): the same passes over one raster in the
CRS most scenes share. Several groups are :class:`UnsupportedRecipe`. The output ``crop`` is
the export of M4-11a (:mod:`earthx.processing.export`): several groups and items, one after
the other.
"""

from __future__ import annotations

import ctypes
import logging
import math
import threading
import time
from collections.abc import Callable, Iterator, Sequence
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import numpy
import rasterio
from rasterio.crs import CRS
from rasterio.features import rasterize
from rasterio.transform import Affine
from rasterio.warp import transform as transform_coordinates
from rasterio.warp import transform_geom
from rasterio.windows import Window
from rasterio.windows import bounds as window_bounds
from rasterio.windows import transform as window_transform
from rio_cogeo.cogeo import cog_translate
from rio_cogeo.profiles import cog_profiles
from rio_tiler.models import ImageData

from earthx.access.band_export import PALETTE_TYPES, class_colour_table
from earthx.access.crop_rules import LATTICE_SLACK, AoiOutsideItems
from earthx.access.radar import RadarGrid, copy_to_cog
from earthx.catalog.registry import ClassRow, class_key
from earthx.processing.errors import AoiOutsideInputs, UnsupportedRecipe
from earthx.processing.export import Attachments, ExportResult, check_export, export
from earthx.processing.keyed import RunKey, open_ref, reading_with
from earthx.processing.mosaic import open_mosaic
from earthx.processing.nodata import avoid_nodata, output_nodata
from earthx.processing.operators import REGISTRY, BandMeta, OperatorRegistry, RasterMeta
from earthx.processing.operators.normalize import MEASURED_PROPERTY
from earthx.processing.plan import PlannedStep, Segment, crop_window, live_steps, plan_steps, segments, stock_steps
from earthx.processing.recipe import AppliedScaling, CropOutput, RasterOutput, Recipe, engine_versions
from earthx.processing.source import Source, common_grid, merge_images, pad_image
from earthx.processing.statistics import BandStatistics, PercentileRefinement, gdal_tags, summarize
from earthx.processing.workfile import open_workfile, workfile_path
from earthx.readers import process_gdal_options, read_access_for
from earthx.readers.radar_slices import SLICES_TAG, slices_tag

__all__ = [
    "BLOCK_SIZE",
    "MASK_NAME",
    "MAX_AREA_PIXELS",
    "RESULT_NAME",
    "AUTHALIC_RADIUS_M",
    "AreaStatistics",
    "Progress",
    "RunResult",
    "area_factor",
    "area_statistics",
    "class_figures",
    "pixel_area_m2",
    "run",
    "worker_environment",
]

LOGGER = logging.getLogger("earthx.processing")

#: Block size of every pass: the block size of the Sentinel-2 COGs (adr/0014 §3.11,
#: §7.2) and of the windowed crop (M3-18 §10.3). Part of the result for a grid
#: step (§3.4), so a change raises ``earthx.__version__``.
BLOCK_SIZE = 1024

#: The most pixels of the window ``bbox(AOI ∩ raster)`` a measure of the area counts on the job's own grid
#: (NM4-19, Otto's answer 2): 2048², about 20 by 20 km at 10 m. A larger window is counted on a coarser grid.
MAX_AREA_PIXELS = 2048 * 2048

RESULT_NAME = "result.tif"
MASK_NAME = "mask.tif"

_COG_PROFILE = "deflate"

#: Between passes every value is kept exactly, whatever the input type, and NaN marks
#: what is masked: float64 holds every integer type a source here delivers.
_INTERMEDIATE_DTYPE = "float64"
#: The property naming, per band, the valid pixels moved one step off an integer nodata (M5-28 R4).
NODATA_MOVED_PROPERTY = "earthx:nodata_moved"

Progress = Callable[[int, int], None]

#: glibc's ``M_MMAP_THRESHOLD`` for ``mallopt``.
_M_MMAP_THRESHOLD = -3

#: Buffers from this size on get pages of their own and give them back when freed.
#: Left alone, glibc raises the threshold to the largest buffer freed so far (up to
#: 32 MB), so the block buffers of a pass end up in the heap, where GDAL's small
#: allocations pin them; the peak then depends on the order of frees (M4-10b).
MMAP_THRESHOLD_BYTES = 128 * 1024


@dataclass(frozen=True, slots=True)
class RunResult:
    """What a run leaves in the work directory, and what it says about it."""

    path: Path
    mask_path: Path
    meta: RasterMeta
    #: STAC properties of the result (§5.6); links with our own URLs come with M4-08b.
    properties: dict[str, Any]
    scaling: tuple[AppliedScaling, ...]
    blocks: int
    valid_pixels: int
    engine: dict[str, str]


@dataclass(frozen=True, slots=True)
class AreaStatistics:
    """What :func:`area_statistics` found: the statistics of the area a result would carry, without the result."""

    #: Per band of the result: ``name``, ``unit`` where known, and ``statistics`` as in the result's properties.
    bands: list[dict[str, Any]]
    #: ``1`` on the job's own grid (the very statistics of the result), else how many times coarser.
    factor: int
    pixels_read: int

    @property
    def exact(self) -> bool:
        return self.factor == 1


def check_instance_settings() -> None:
    """Raise ``ValueError`` for a bad ``EARTHX_USER_AGENT`` (M5-18 §3.1), at the start of a process that reads.

    The GDAL options carry the User-Agent, so building them checks it; the text names the variable, never its value.
    """
    process_gdal_options()


@contextmanager
def worker_environment() -> Iterator[None]:
    """The GDAL options of `readers` for the whole process (§7.3 point 2, adr/0013 §5.3).

    Entered once, in the main thread of the process that reads: only there does
    rasterio set them process-wide; from any other thread they would hold for that
    thread alone (§3.6), which is why this refuses to be entered elsewhere. It also
    fixes the allocator's mmap threshold for the process (:func:`_fix_mmap_threshold`).
    """
    if threading.current_thread() is not threading.main_thread():
        raise RuntimeError("worker_environment() is entered in the main thread of the worker process")
    if not _fix_mmap_threshold():
        LOGGER.warning("mmap threshold left to the C library", extra={"threshold_bytes": MMAP_THRESHOLD_BYTES})
    with rasterio.Env(**process_gdal_options()):
        yield


def _fix_mmap_threshold() -> bool:
    """Fix glibc's mmap threshold at :data:`MMAP_THRESHOLD_BYTES` for the rest of the process.

    No effect on any value computed, only on where the buffers live. Without glibc
    (another C library) it does nothing and returns ``False``; the peak memory
    measured in M4-10b then no longer holds, which is why the caller logs it.
    """
    try:
        mallopt = ctypes.CDLL("libc.so.6").mallopt
    except (OSError, AttributeError):
        return False
    return mallopt(_M_MMAP_THRESHOLD, MMAP_THRESHOLD_BYTES) == 1


def _blocks(width: int, height: int) -> Iterator[Window]:
    for row in range(0, height, BLOCK_SIZE):
        for col in range(0, width, BLOCK_SIZE):
            yield Window(col, row, min(BLOCK_SIZE, width - col), min(BLOCK_SIZE, height - row))


def _block_count(meta: RasterMeta) -> int:
    return -(-meta.width // BLOCK_SIZE) * -(-meta.height // BLOCK_SIZE)


def _scenes(recipe: Recipe) -> int:
    return len(recipe.inputs[0].groups[0])


def _open_sources(recipe: Recipe, stack: ExitStack) -> list[Source]:
    if _scenes(recipe) > 1:
        return open_mosaic(recipe, stack)
    access = read_access_for(recipe.hrefs())
    sources = []
    for entry in recipe.inputs[0].resolved:
        target = open_ref(entry.asset.to_asset(), access, decode_cf=entry.scaling == "store-cf")
        sources.append(Source.open(entry, target, stack))
    return sources


def check_scope(recipe: Recipe) -> RasterOutput | CropOutput:
    """The output of a recipe this core can run, or :class:`UnsupportedRecipe`.

    ``run`` calls it first; `api` calls it before a job is queued, so that a recipe the core
    would turn away does not wait its turn first (M4-08b K3). A crop is an export
    (:func:`~earthx.processing.export.check_export`) and may read several groups and items;
    a raster output still reads exactly one item (M4-07a F2).
    """
    if isinstance(recipe.output, CropOutput):
        return check_export(recipe)
    if len(recipe.inputs) != 1 or len(recipe.inputs[0].groups) != 1:
        raise UnsupportedRecipe("a raster run reads one group of one input: one scene, or the scenes of one overpass")
    entry = recipe.inputs[0]
    if len(entry.groups[0]) > 1 and any(asset.asset.reader == "zarr" for asset in entry.resolved):
        if len({asset.asset.crs for asset in entry.resolved}) > 1:
            raise UnsupportedRecipe("a mosaic of Zarr scenes needs all scenes in one CRS; warping Zarr is not done yet")
    return recipe.output


def _nodata_for(dtype: str, meta: RasterMeta, steps: Sequence[PlannedStep]) -> float:
    """The nodata of the result (plan M5-28): see :func:`~earthx.processing.nodata.output_nodata`."""
    return output_nodata(dtype, meta.bands, all(step.operator.passes_values(step.params) for step in steps))


def _profile(
    meta: RasterMeta, dtype: str, nodata: float, interleave: str | None = None, radar: RadarGrid | None = None
) -> dict[str, Any]:
    """The profile of a work file; ``interleave`` is GDAL's ``INTERLEAVE``, ``None`` leaves it to GDAL (pixel).

    ``radar`` (DS-04d): the grid of an input placed by its GCPs; the file then carries them, shifted onto its window
    (``meta.transform`` is the window's place in that grid), and neither a CRS nor a geotransform.
    """
    if radar is not None:
        window = Window(meta.transform.c, meta.transform.f, meta.width, meta.height)
        plain = {key: value for key, value in _profile(meta, dtype, nodata, interleave).items() if key not in ("crs", "transform")}
        return {**plain, **radar.cut(window).profile()}
    profile = {
        "driver": "GTiff",
        "dtype": dtype,
        "count": len(meta.bands),
        "width": meta.width,
        "height": meta.height,
        "crs": meta.crs,
        "transform": meta.transform,
        "nodata": nodata,
        "tiled": True,
        "blockxsize": BLOCK_SIZE,
        "blockysize": BLOCK_SIZE,
        "compress": "deflate",
    }
    return {**profile, "interleave": interleave} if interleave else profile


def _cast(data: numpy.ma.MaskedArray, dtype: str) -> numpy.ma.MaskedArray:
    """``data`` as ``dtype``; a float written to an integer type is rounded and clamped, not cut off.

    The rule of GDAL's ``GDALCopyWords`` (gdal_priv_templates.hpp): add 0.5 to the magnitude and drop the
    fraction, so x.5 goes away from zero, then clamp to the range of the type. Unlike GDAL, which turns NaN
    into 0, NaN stays what it marks, a masked pixel, and ends up as nodata. The sum is taken in float64,
    where every float32 is exact, so no value just below x.5 is pushed over it. An integer written to a
    narrower integer type is clamped to its range too, never wrapped (M5-28, F3).
    """
    target = numpy.dtype(dtype)
    if numpy.issubdtype(target, numpy.integer) and numpy.issubdtype(data.dtype, numpy.integer):
        source, limits = numpy.iinfo(data.dtype), numpy.iinfo(target)
        low, high = max(source.min, limits.min), min(source.max, limits.max)
        return numpy.ma.clip(data, data.dtype.type(low), data.dtype.type(high)).astype(target)
    if not (numpy.issubdtype(target, numpy.integer) and numpy.issubdtype(data.dtype, numpy.floating)):
        return data.astype(target, casting="unsafe")
    values = numpy.ma.getdata(data).astype("float64")
    nan = numpy.isnan(values)
    rounded = numpy.sign(values) * numpy.floor(numpy.abs(values) + 0.5)
    limits = numpy.iinfo(target)
    clamped = numpy.clip(numpy.where(nan, 0.0, rounded), limits.min, limits.max)
    return numpy.ma.MaskedArray(clamped.astype(target), mask=numpy.ma.getmaskarray(data) | nan)


class _Run:
    """The state of one run: the files it wrote, the blocks done, the valid pixels counted, the statistics."""

    def __init__(self, workdir: Path, progress: Progress) -> None:
        self.workdir = workdir
        self.progress = progress
        self.written: list[str] = []
        self.done = 0
        self.total = 0
        self.valid_pixels = 0
        #: Per band of the result, the valid pixels moved off the nodata (M5-28 R4).
        self.nodata_moved: list[int] = []
        #: Per band, over the pixels the mask marks (M4-32).
        self.statistics: list[dict[str, Any]] = []
        #: The pass files named so far; a name is never used twice, whatever has been deleted since.
        self.passes = 0
        #: The parameters of each step that ran with measured numbers, by ``id`` of the recipe's step they belong to
        #: (what lineage reads).
        self.resolved: dict[int, Any] = {}
        #: The report of each step that measured, in the order they ran, for the property ``earthx:normalize``.
        self.measured: list[dict[str, Any]] = []
        #: The grid of an input placed by its GCPs, whose files carry them (DS-04d).
        self.radar: RadarGrid | None = None
        #: The tags of result and mask that draw them slice by slice as the scenes (`readers.radar_slices`).
        self.slice_tags: dict[str, str] = {}

    def tick(self) -> None:
        self.done += 1
        self.progress(self.done, self.total)

    def new_file(self, name: str) -> str:
        workfile_path(self.workdir, name)
        self.written.append(name)
        return name

    def cleanup(self) -> None:
        for name in self.written:
            workfile_path(self.workdir, name).unlink(missing_ok=True)

    def drop(self, name: str) -> None:
        """Delete a work file that no pass reads any more."""
        workfile_path(self.workdir, name).unlink(missing_ok=True)
        if name in self.written:
            self.written.remove(name)

    def write_pass(
        self,
        name: str,
        meta: RasterMeta,
        dtype: str,
        nodata: float,
        block: Callable[[Window], numpy.ma.MaskedArray],
        count_valid: bool,
        measure: _Measure | None = None,
    ) -> None:
        """One pass into the new file ``name``; the last pass (``count_valid``) counts the statistics of the result,
        a pass before a measuring step counts the bands of that step (``measure``, NM4-71)."""
        with ExitStack() as files:
            # A pass that a later pass reads is stored band by band: reading one band of a pixel-interleaved
            # tile unpacks all its bands, which a per-band warp does once per band (NM4-43b). The last pass,
            # the source of ``result.tif``, and the mask keep GDAL's layout, so the files of a job stay as they were.
            interleave = None if count_valid else "band"
            dst = files.enter_context(
                open_workfile(self.workdir, self.new_file(name), "w", **_profile(meta, dtype, nodata, interleave, self.radar))
            )
            mask = files.enter_context(open_workfile(self.workdir, MASK_NAME)) if count_valid else None
            if count_valid:
                dst.update_tags(**self.slice_tags)
                # The name of the band, which rio-cogeo carries into the COG; the unit stays in the properties:
                # ``cog_translate`` drops it, and GDAL's COG driver, which keeps it, holds memory that grows with the
                # area (adr/0014 Nachtrag NM4-43c).
                for index, band in enumerate(meta.bands, start=1):
                    dst.set_band_description(index, band.name)
                # A result of one band of classes in a type that holds one keeps their colours (M5-62, F9); the
                # tiles draw them, and ``cog_translate`` carries the table into the COG.
                classes = meta.bands[0].classes if len(meta.bands) == 1 else None
                if classes is not None and dtype in PALETTE_TYPES:
                    dst.write_colormap(1, class_colour_table(classes, nodata))
            whole = [BandStatistics(dtype) for _ in meta.bands] if count_valid else []
            area = [BandStatistics(dtype) for _ in meta.bands] if count_valid else []
            inside_pixels = 0
            moved = [0] * len(meta.bands)
            for window in _blocks(meta.width, meta.height):
                data = _cast(block(window), dtype)
                moved = [a + b for a, b in zip(moved, _avoid(data, nodata), strict=True)]
                if mask is not None or measure is not None:
                    values, valid, written = _written(data, nodata)
                    if measure is not None:
                        measure.count(values, written, window)
                    if mask is not None:
                        self.valid_pixels += int(valid.any(axis=0).sum())
                        inside = mask.read(1, window=window) == 1
                        inside_pixels += int(inside.sum())
                        _count(values, written, inside, whole, area)
                dst.write(numpy.ma.filled(data, nodata), window=window)
                self.tick()
            if count_valid:
                self.nodata_moved = moved
                for index, statistics in enumerate(whole, start=1):
                    dst.update_tags(index, **gdal_tags(statistics.summary(meta.width * meta.height)))
                self.statistics = [statistics.summary(max(inside_pixels, 1)) for statistics in area]


class _Measure:
    """The count of the bands a measuring step needs, made in the pass that writes them (NM4-71).

    The values are those the pass writes into its ``float64`` file (after :func:`_cast`): valid, finite, inside the AOI.
    ``indices`` are the places of the bands in that file. The AOI is rasterised on the grid of that file with the rule of
    ``mask.tif`` (``all_touched``): behind a ``grid`` step that is the grid of the result and the mask is the same,
    before it the grid of the stock, which the mask file does not cover (plan NM4-71, Otto's decision of 01.11.2026).
    """

    def __init__(self, step: PlannedStep, meta: RasterMeta, aoi: dict, radar: RadarGrid | None = None) -> None:
        self.step = step
        self.transform = meta.transform
        self.geometry = _aoi_on(aoi, meta, radar)
        wanted = step.operator.measures(step.params)
        self.indices = [index for index, band in enumerate(meta.bands) if band.name in wanted]
        self.names = [meta.bands[index].name for index in self.indices]
        self.statistics = [BandStatistics(_INTERMEDIATE_DTYPE) for _ in self.indices]
        self.inside_pixels = 0

    def inside(self, window: Window) -> numpy.ndarray:
        return _mask_block(self.geometry, window, self.transform) == 1

    def count(self, values: numpy.ndarray, valid: numpy.ndarray, window: Window) -> None:
        inside = self.inside(window)
        self.inside_pixels += int(inside.sum())
        for band, statistics in zip(self.indices, self.statistics, strict=True):
            statistics.add(values[band][valid[band] & inside])


def _avoid(data: numpy.ma.MaskedArray, nodata: float) -> list[int]:
    """Keep the valid values of an integer block off ``nodata`` (M5-28 R4); the pixels moved per band."""
    if math.isnan(nodata):
        return [0] * data.shape[0]
    return avoid_nodata(numpy.ma.getdata(data), ~numpy.ma.getmaskarray(data), nodata)


def _written(data: numpy.ma.MaskedArray, nodata: float) -> tuple[numpy.ndarray, numpy.ndarray, numpy.ndarray]:
    """The values of a block as written, the valid ones, and those the file keeps as values.

    A valid value rounded onto an integer nodata reads back as nodata: the statistics count what the file says
    (adr/0014 §15h, "Kollision mit nodata").
    """
    valid = ~numpy.ma.getmaskarray(data)
    values = numpy.ma.getdata(data)
    return values, valid, valid if math.isnan(nodata) else valid & (values != nodata)


def _count(
    values: numpy.ndarray,
    valid: numpy.ndarray,
    inside: numpy.ndarray,
    whole: list[BandStatistics] | None,
    area: list[BandStatistics],
) -> None:
    """One block into the statistics: what lies inside the mask counts for both, the rest for the file only.

    Without ``whole`` (a measure of the area alone, :func:`area_statistics`) only the area is counted.
    """
    everywhere = bool(inside.all())
    for index, (band, valid_band, area_statistics) in enumerate(zip(values, valid, area, strict=True)):
        within = summarize(band[valid_band & inside])
        area_statistics.merge(within)
        if whole is None:
            continue
        whole[index].merge(within)
        if not everywhere:
            whole[index].merge(summarize(band[valid_band & ~inside]))


def _pixel_kernels(image: ImageData, steps: tuple[PlannedStep, ...]) -> ImageData:
    for step in steps:
        image = step.operator.run(image, step.params)
    return image


def _transform_meta(meta: RasterMeta, steps: tuple[PlannedStep, ...]) -> RasterMeta:
    for step in steps:
        meta = step.advance(meta)
    return meta


def _point_pixel(meta: RasterMeta, point: dict) -> RasterMeta:
    """The one pixel of ``meta``'s grid that holds ``point`` (GeoJSON, EPSG:4326; M5-69).

    A grid step on the one pixel of a point AOI gives one pixel again: the one of its target grid the point lies on, on an
    edge the one right of or below it. The grid of the step reaches past the source pixel, so the point always lies on it;
    the clamp only guards against rounding at its edge."""
    (x,), (y,) = transform_coordinates("EPSG:4326", meta.crs, [point["coordinates"][0]], [point["coordinates"][1]])
    col, row = ~meta.transform @ (x, y)
    col = min(max(math.floor(col + LATTICE_SLACK), 0), meta.width - 1)
    row = min(max(math.floor(row + LATTICE_SLACK), 0), meta.height - 1)
    return replace(meta, transform=meta.transform @ Affine.translation(col, row), width=1, height=1)


def _source_meta(sources: list[Source], finest: Source, window: Window, transform: Affine) -> RasterMeta:
    """The bands the sources give, on the grid of the finest.

    A band counts as resampled where its own source is not on that grid or warps its scenes. The flag of the
    whole raster is for a step that resamples all of it (a ``grid`` step); the result is marked where that or a band
    in it is (backlog 51, adr/0014 Nachtrag NM4-43c).
    """
    bands = []
    for source in sources:
        moved = source.warps or not finest.same_grid(source)
        for name, data_type, nodata, unit in zip(
            source.names, source.data_types, source.nodata, source.units, strict=True
        ):
            data_type = "float32" if source.scaling.applied_by_core else data_type
            bands.append(
                BandMeta(
                    name=name, data_type=data_type, nodata=nodata, unit=unit, resampled=moved, classes=_classes_of(source)
                )
            )
    crs = None if finest.crs is None else finest.crs.to_string()
    return RasterMeta(crs, transform, int(window.width), int(window.height), tuple(bands))  # type: ignore[arg-type]


def _classes_of(source: Source) -> tuple[ClassRow, ...] | None:
    """The classes of a source of one band whose values are classes, as the recipe names them (M5-62, F9); ``None``
    where it has several bands, none, or the core converts its values (scaled)."""
    classes = source.entry.classes
    if classes is None or len(source.names) != 1 or source.scaling.applied_by_core:
        return None
    return tuple(ClassRow(value=entry.value, name=entry.name, colour=entry.colour) for entry in classes)


def _keep_classes(meta: RasterMeta, steps: Sequence[PlannedStep]) -> RasterMeta:
    """``meta`` with the classes of each band only while no step changes its values (plan §6, Otto 24.11.2026: per band),
    less the classes a mask hides in the band that decides it (``Operator.hides``): they are in the result no more.

    Which bands a step changes says :func:`_changed_bands`. The grid the core reads every band onto is drawn with
    ``nearest``, which keeps them. A band a step adds has no classes to begin with.
    """
    hidden: dict[str, list[Callable[[numpy.ndarray], numpy.ndarray]]] = {}
    for step in steps:
        if step.operator.hides is not None:
            band, hides = step.operator.hides(step.params)
            hidden.setdefault(band, []).append(hides)
    changed = _changed_bands(steps)
    if changed is None:
        return replace(meta, bands=tuple(replace(band, classes=None) for band in meta.bands))
    return replace(meta, bands=tuple(_classes_left(band, changed, hidden.get(band.name, [])) for band in meta.bands))


def _changed_bands(steps: Sequence[PlannedStep]) -> set[str] | None:
    """The names of the bands whose values a step changes (:class:`BandUse`); ``None`` where a step changes every one.

    A step that passes the values on changes none; any other changes the band it adds, the bands it acts on, or every band
    where it names none.
    """
    changed: set[str] = set()
    for step in steps:
        if step.operator.passes_values(step.params):
            continue
        use = step.operator.bands_used(step.params)
        if use.adds is None and use.acts_on is None:
            return None
        changed |= {use.adds} if use.adds is not None else set(use.acts_on or ())
    return changed


def _source_values(source: RasterMeta, steps: Sequence[PlannedStep]) -> frozenset[str]:
    """The bands of the source whose values reach the result unchanged (M5-68, plan M5-60 §15.2): they keep its look.

    Physical values count as the source's own: the core scales a band before the first step, as its look is stated.
    """
    changed = _changed_bands(steps)
    return frozenset() if changed is None else frozenset(band.name for band in source.bands) - changed


def _classes_left(
    band: BandMeta, changed: set[str], hidden: list[Callable[[numpy.ndarray], numpy.ndarray]]
) -> BandMeta:
    """``band`` without its classes where a step changed its values, and without the classes a mask hid in it."""
    if band.classes is None or band.name in changed:
        return replace(band, classes=None)
    values = numpy.array([row.value for row in band.classes], dtype=band.data_type)
    gone = numpy.zeros(len(values), dtype=bool)
    for hides in hidden:
        gone |= numpy.asarray(hides(values), dtype=bool)
    left = tuple(row for row, out in zip(band.classes, gone, strict=True) if not out)
    return replace(band, classes=left or None)


def _properties(
    meta: RasterMeta,
    planned: list[PlannedStep],
    engine: dict[str, str],
    scenes: int,
    statistics: list[dict[str, Any]],
    measured: list[dict[str, Any]],
    source_values: frozenset[str],
) -> dict[str, Any]:
    """The STAC properties of the result (§5.6): projection, bands with the statistics of the area, software,
    lineage, honesty flag, and where steps measured (NM4-71) the numbers they used.

    A band named in ``source_values`` holds the values of the band of the source of that name, unchanged, and says so
    with ``earthx:source_values`` (M5-68): its look is the source band's.

    ``planned`` holds a measuring step with the numbers it ran with, so lineage names what was converted."""
    properties: dict[str, Any]
    if meta.crs is None:
        # Radar geometry (DS-04d): no projection; the file is placed by its GCPs alone.
        properties = {"earthx:georeferencing": "gcp_tps"}
    else:
        crs = CRS.from_user_input(meta.crs)
        epsg = crs.to_epsg()
        properties = {"proj:code": f"EPSG:{epsg}"} if epsg is not None else {"proj:wkt2": crs.to_wkt()}
        if crs.is_projected:
            properties["gsd"] = meta.resolution[0]
    properties["bands"] = [
        {
            "name": band.name,
            "data_type": band.data_type,
            "nodata": "nan" if band.nodata is not None and math.isnan(band.nodata) else band.nodata,
            **({} if band.unit is None else {"unit": band.unit}),
            **({} if band.classes is None else {"classification:classes": _stac_classes(band.classes)}),
            **({"earthx:source_values": True} if band.name in source_values else {}),
            "statistics": band_statistics,
        }
        for band, band_statistics in zip(meta.bands, statistics, strict=True)
    ]
    properties["processing:software"] = {name: engine[name] for name in ("earthx", "gdal", "rasterio", "numexpr")}
    lineage = [f"mosaic of {scenes} scenes"] if scenes > 1 else []
    lineage += [step.operator.lineage(step.params) for step in planned]
    properties["processing:lineage"] = "; ".join(lineage) or "crop"
    added = [step.operator.properties(step.params) for step in planned]
    for key in sorted({key for entry in added for key in entry}):
        values = [entry[key] for entry in added if key in entry]
        properties[key] = values[0] if len(values) == 1 else values
    properties["earthx:resampled"] = meta.resampled
    if measured:
        properties[MEASURED_PROPERTY] = measured
    return properties


def _stac_classes(classes: Sequence[ClassRow]) -> list[dict[str, Any]]:
    """The classes in the form of the classification extension, as the collection writes them (M5-62)."""
    return [
        {"value": row.value, "name": class_key(row.name), "title": row.name, "color_hint": row.colour[1:].upper()}
        for row in classes
    ]


def _mask_block(geometry: dict, window: Window, transform: Affine) -> numpy.ndarray:
    """``1`` where a pixel of ``window`` touches the AOI (in the grid's CRS), else ``0``; ``uint8``."""
    return rasterize(
        [geometry],
        out_shape=(int(window.height), int(window.width)),
        transform=window_transform(window, transform),
        all_touched=True,
        default_value=1,
        fill=0,
        dtype="uint8",
    )


def _aoi_on(aoi: dict, meta: RasterMeta, radar: RadarGrid | None) -> Any:
    """The AOI (EPSG:4326) on the grid of ``meta``: in its CRS, or in the pixels of a radar grid (DS-04d)."""
    if radar is not None:
        return radar.pixel_geometry(aoi)
    return transform_geom("EPSG:4326", meta.crs, aoi)


def _slice_tags(finest: Source, window: Window) -> dict[str, str]:
    """For a result in radar geometry: each slice the window reaches, where its first pixel lies in the result, its size
    and its own GCPs (`readers.radar_slices`), so the map draws the result as it draws the scenes. Empty otherwise."""
    joined = getattr(finest, "joined", None)
    if joined is None:
        return {}
    pieces = []
    for piece, offset in zip(joined.slices, joined.offsets, strict=True):
        row, col = offset - int(window.row_off), -int(window.col_off)
        if row >= window.height or row + piece.grid.height <= 0:
            continue
        pieces.append(
            {
                "width": piece.grid.width,
                "height": piece.grid.height,
                "row": row,
                "col": col,
                "gcp_crs": piece.grid.gcp_crs,
                "gcps": [[p.row, p.col, p.x, p.y, p.z] for p in piece.grid.gcps],
            }
        )
    return {SLICES_TAG: slices_tag(pieces)}


def _window(aoi: dict, finest: Source) -> tuple[Window, Affine]:
    """The window ``bbox(AOI ∩ raster)`` of the finest source and its transform; a radar grid's through its GCPs."""
    if finest.radar is None:
        return crop_window(aoi, finest.crs.to_string(), finest.transform, finest.width, finest.height)
    try:
        window = finest.radar.window(aoi)
    except AoiOutsideItems:
        raise AoiOutsideInputs("the AOI does not overlap the input raster") from None
    return window, Affine.translation(window.col_off, window.row_off)


def _write_mask(state: _Run, meta: RasterMeta, aoi: dict) -> None:
    geometry = _aoi_on(aoi, meta, state.radar)
    profile = {**_profile(meta, "uint8", 0, radar=state.radar), "count": 1, "nodata": None}
    with open_workfile(state.workdir, state.new_file(MASK_NAME), "w", **profile) as dst:
        dst.update_tags(**state.slice_tags)
        for window in _blocks(meta.width, meta.height):
            dst.write(_mask_block(geometry, window, meta.transform), 1, window=window)


def run(
    recipe: Recipe,
    *,
    workdir: Path,
    progress: Progress,
    operators: OperatorRegistry = REGISTRY,
    attachments: Attachments | None = None,
    key: RunKey | None = None,
) -> RunResult | ExportResult:
    """Compute ``recipe`` into ``workdir`` and describe the result; a pure function of its inputs.

    The output ``crop`` is the export (:func:`~earthx.processing.export.export`): its groups
    and items one after the other into ``export.zip``, with the ``attachments`` `api` built.

    ``key`` is the user's key the files on a key host are read with (M5-48 §2.3), handed in by the child of the run and
    kept nowhere; a run on such files without it fails before its first read.
    """
    with reading_with(key):
        return _run(recipe, workdir=workdir, progress=progress, operators=operators, attachments=attachments)


def _run(
    recipe: Recipe,
    *,
    workdir: Path,
    progress: Progress,
    operators: OperatorRegistry,
    attachments: Attachments | None,
) -> RunResult | ExportResult:
    output = check_scope(recipe)
    if isinstance(output, CropOutput):
        if attachments is None:
            raise UnsupportedRecipe("an export needs the attachments api builds for it")
        return export(recipe, workdir=workdir, progress=progress, attachments=attachments)
    planned = plan_steps(recipe.steps, operators)
    state = _Run(workdir, progress)
    started = time.monotonic()
    dataset = recipe.inputs[0].dataset
    LOGGER.info(
        "processing run started",
        extra={"dataset": dataset, "operators": [s.operator.op for s in planned], "scenes": _scenes(recipe)},
    )
    try:
        with ExitStack() as stack:
            stack.enter_context(rasterio.Env(**process_gdal_options()))
            sources = _open_sources(recipe, stack)
            finest, _ = common_grid(sources)  # refuses assets that are neither one grid nor nested
            aoi = recipe.aoi.model_dump(mode="json")
            state.radar = finest.radar
            window, transform = _window(aoi, finest)
            state.slice_tags = _slice_tags(finest, window)
            metas = [_source_meta(sources, finest, window, transform)]
            passes = segments(stock_steps(metas[0], planned, output.bands))
            point = aoi["type"] == "Point"
            for segment in passes:
                meta = _transform_meta(metas[-1], segment.steps)
                metas.append(_point_pixel(meta, aoi) if point and segment.kind == "grid" else meta)
            metas[-1] = _keep_classes(metas[-1], live_steps(planned, output.bands))
            source_values = _source_values(metas[0], live_steps(planned, output.bands))
            nodata = _nodata_for(output.dtype, metas[-1], live_steps(planned, output.bands))
            state.total = sum(_block_count(meta) for meta in metas[1:])
            for index, segment in enumerate(passes[1:]):
                if (step := segment.measuring) is not None and step.operator.measure_percents(step.params):
                    state.total += _block_count(metas[index + 1])  # the local pass that makes the percentiles exact
            # Before the passes: the last one reads the mask for the statistics of the area.
            _write_mask(state, metas[-1], aoi)
            previous: str | None = None
            for index, segment in enumerate(passes):
                last = index == len(passes) - 1
                upcoming = None if last else passes[index + 1].measuring
                measure = None if upcoming is None else _Measure(upcoming, metas[index + 1], aoi, state.radar)
                written = _run_pass(
                    state,
                    segment,
                    sources if index == 0 else None,
                    finest.transform,
                    (finest.width, finest.height),
                    previous,
                    window,
                    metas[index],
                    metas[index + 1],
                    output,
                    nodata if last else math.nan,
                    last,
                    measure,
                    point,
                )
                if previous is not None:
                    state.drop(previous)  # the pass that read it is done
                previous = written
                if measure is not None:
                    passes[index + 1] = _measured(state, recipe, passes[index + 1], measure, written, metas[index + 1])
            # The honesty flag of the result is that of the bands in it, not of every band that was read (backlog 51).
            final = replace(
                metas[-1],
                bands=tuple(replace(band, data_type=output.dtype, nodata=nodata) for band in metas[-1].bands),
                resampled=metas[-1].resampled or any(band.resampled for band in metas[-1].bands),
            )
            result = state.new_file(RESULT_NAME)
            with open_workfile(workdir, previous) as plain:
                if state.radar is not None:
                    # rio-cogeo would place a file with GCPs by an affine fit; GDAL's COG driver keeps it unplaced
                    # (DS-04d), with the band tags, at the cost of more memory over large areas (adr/0014 NM4-43c).
                    copy_to_cog(plain, str(workfile_path(workdir, result)))
                else:
                    cog_translate(
                        plain,
                        str(workfile_path(workdir, result)),
                        cog_profiles.get(_COG_PROFILE),
                        in_memory=False,
                        quiet=True,
                        forward_band_tags=True,
                    )
            for name in list(state.written):
                if name not in (RESULT_NAME, MASK_NAME):
                    workfile_path(workdir, name).unlink(missing_ok=True)
                    state.written.remove(name)
    except BaseException:
        state.cleanup()
        LOGGER.warning("processing run failed", extra={"dataset": dataset, "blocks": state.done})
        raise
    engine = engine_versions()
    scaling = tuple(
        AppliedScaling(
            input=recipe.inputs[0].name,
            asset=source.entry.asset.asset,
            source=source.scaling.source,
            scales=list(source.scaling.scales),
            offsets=list(source.scaling.offsets),
        )
        for source in sources
    )
    LOGGER.info(
        "processing run finished",
        extra={
            "dataset": dataset,
            "blocks": state.done,
            "pixels": final.width * final.height,
            "valid_pixels": state.valid_pixels,
            "seconds": round(time.monotonic() - started, 3),
        },
    )
    properties = _properties(
        final,
        [replace(step, params=state.resolved.get(id(step.step), step.params)) for step in live_steps(planned, output.bands)],
        engine,
        _scenes(recipe),
        state.statistics,
        state.measured,
        source_values,
    )
    if any(state.nodata_moved):
        # How many valid pixels were moved one step off the nodata, per band (M5-28 R4, F4).
        properties[NODATA_MOVED_PROPERTY] = {
            band.name: moved for band, moved in zip(final.bands, state.nodata_moved, strict=True) if moved
        }
    return RunResult(
        path=workfile_path(workdir, RESULT_NAME),
        mask_path=workfile_path(workdir, MASK_NAME),
        meta=final,
        properties=properties,
        scaling=scaling,
        blocks=state.done,
        valid_pixels=state.valid_pixels,
        engine=engine,
    )


def _read_block(
    sources: list[Source], grid: Affine, window: Window, block: Window, halo: int = 0, extent: tuple[int, int] = (0, 0)
) -> ImageData:
    """``block`` of the window ``window`` of the grid ``grid``, every source onto it, merged into one image.

    With a ``halo`` the block grows by that many pixels on every side (``focal`` steps, adr/0030 F3): what lies in the
    grid's ``extent`` (width, height) is read, also past the window, the rest is masked."""
    absolute = Window(window.col_off + block.col_off, window.row_off + block.row_off, block.width, block.height)
    return _with_halo(
        lambda w: merge_images([source.read(w, grid) for source in sources]), absolute, halo, Window(0, 0, *extent)
    )


def _with_halo(read: Callable[[Window], ImageData], block: Window, halo: int, limits: Window) -> ImageData:
    """``block`` grown by ``halo`` pixels on every side: the block and the part of the halo inside ``limits`` read, the
    rest of the halo masked.

    The bounds of the image are those of the grown block, so that a kernel finds where each of its pixels lies."""
    if halo == 0:
        return read(block)
    col0, row0 = int(block.col_off) - halo, int(block.row_off) - halo
    col1, row1 = int(block.col_off + block.width) + halo, int(block.row_off + block.height) + halo
    left_col = max(col0, min(int(limits.col_off), int(block.col_off)))
    top_row = max(row0, min(int(limits.row_off), int(block.row_off)))
    right_col = min(col1, max(int(limits.col_off + limits.width), int(block.col_off + block.width)))
    bottom_row = min(row1, max(int(limits.row_off + limits.height), int(block.row_off + block.height)))
    image = read(Window(left_col, top_row, right_col - left_col, bottom_row - top_row))
    return pad_image(image, top_row - row0, row1 - bottom_row, left_col - col0, col1 - right_col)


#: The radius of the sphere with the area of the WGS 84 ellipsoid (authalic), for the area of a pixel (M5-16).
AUTHALIC_RADIUS_M = 6_371_007.2


def pixel_area_m2(transform: Affine, crs: Any, width: int, height: int) -> float | None:
    """The area in m² of the pixel in the middle of a ``width`` × ``height`` grid, on the sphere of equal area (M5-16).

    Its four corners go to EPSG:4326, so any CRS counts alike, Web Mercator too; ``None`` without a CRS (a grid placed by
    GCPs) or where the corners do not reach EPSG:4326.
    """
    if crs is None:
        return None
    col, row = width // 2, height // 2
    corners = [transform * (col + dx, row + dy) for dx, dy in ((0, 0), (1, 0), (1, 1), (0, 1))]
    lons, lats = transform_coordinates(crs, "EPSG:4326", [x for x, _ in corners], [y for _, y in corners])
    if not all(math.isfinite(value) for value in (*lons, *lats)):
        return None
    total = 0.0
    for index in range(4):
        lon1, lat1 = lons[index], math.radians(lats[index])
        lon2, lat2 = lons[(index + 1) % 4], math.radians(lats[(index + 1) % 4])
        step = (lon2 - lon1 + 180.0) % 360.0 - 180.0  # across the antimeridian the short way
        total += math.radians(step) * (2.0 + math.sin(lat1) + math.sin(lat2))
    return abs(total) * AUTHALIC_RADIUS_M**2 / 2.0


def class_figures(statistics: BandStatistics, pixel_area: float | None) -> dict[str, Any]:
    """What a measure adds for a band of few whole values (M5-16): the count of each, and the area of one pixel.

    Empty where :meth:`~earthx.processing.statistics.BandStatistics.value_counts` lists nothing. The area is left out
    where it is not known; the counts stand alone then.
    """
    counts = statistics.value_counts()
    if not counts:
        return {}
    return {"value_counts": counts} | ({} if pixel_area is None else {"pixel_area_m2": pixel_area})


def area_factor(width: int, height: int, max_pixels: int = MAX_AREA_PIXELS) -> int:
    """The smallest whole ``k`` for which a grid ``k`` times coarser than ``width`` × ``height`` holds ``max_pixels``."""
    if max_pixels < 1:
        raise ValueError("max_pixels is at least 1")
    factor = max(1, math.isqrt(width * height // max_pixels))
    while -(-width // factor) * -(-height // factor) > max_pixels:
        factor += 1
    return factor


def area_statistics(
    recipe: Recipe,
    *,
    operators: OperatorRegistry = REGISTRY,
    max_pixels: int = MAX_AREA_PIXELS,
    extra_percentiles: Sequence[int] = (),
    histogram: bool = False,
) -> AreaStatistics:
    """The statistics of the AOI the result of ``recipe`` would carry, read and counted as :func:`run` does (NM4-19).

    Nothing is written. While the window ``bbox(AOI ∩ raster)`` holds at most ``max_pixels``, it is read on
    the job's own grid with the same blocks, kernels, cast into the output type and mask, so the answer is the
    ``statistics`` of the result's properties, field for field (``stddev`` too: the blocks come in the same
    order). A larger window is read on a grid :func:`area_factor` times coarser, laid on the job's from the
    window's corner; the reader picks an overview there, and the values are those of that read. A coarse pixel
    of a single scene whose centre lies just past the raster's edge reads the edge value rather than nothing,
    so ``count`` and ``valid_percent`` there are a little higher than the job's. A ``focal`` step reads its halo as in
    the job, on the coarse grid where it is coarse. Only ``pixel`` and ``focal`` steps: a
    ``grid`` step changes the grid the job counts on, and a step that measures in the run (``Operator.measures``, NM4-71) has
    no place in the start of the chain this measures: the numbers of such a step are the result of this very count.

    ``histogram`` puts the drawn histogram of a band (:meth:`BandStatistics.histogram`, 64 bins) beside its statistics
    as the statistics of a result's tiles carry it (UI-03e); a band without a valid value has none. With it, a band of few
    whole values carries the count of each and the area of a pixel (:func:`class_figures`, M5-16).

    The GDAL options are the caller's (:func:`run` enters those of `readers`).
    """
    output = check_scope(recipe)
    if isinstance(output, CropOutput):
        raise UnsupportedRecipe("an export has no statistics of its area; measure a raster order")
    planned = plan_steps(recipe.steps, operators)
    if any(step.operator.kind == "grid" for step in planned):
        raise UnsupportedRecipe("the area is measured for pixel steps only; a grid step changes the grid of the result")
    if any(step.operator.measures(step.params) for step in live_steps(planned, output.bands)):
        raise UnsupportedRecipe(
            "the area is measured at the start of the chain, up to the step; a step that measures its numbers in the run "
            "(normalize version 4 with a statistical method) does not belong in it"
        )
    aoi = recipe.aoi.model_dump(mode="json")
    with ExitStack() as stack:
        sources = _open_sources(recipe, stack)
        finest, _ = common_grid(sources)
        window, transform = _window(aoi, finest)
        source_meta = _source_meta(sources, finest, window, transform)
        steps = tuple(stock_steps(source_meta, planned, output.bands))
        meta = _transform_meta(source_meta, steps)
        nodata = _nodata_for(output.dtype, meta, steps)
        factor = area_factor(meta.width, meta.height, max_pixels)
        width, height = -(-meta.width // factor), -(-meta.height // factor)
        coarse = meta.transform @ Affine.scale(factor)
        geometry = _aoi_on(aoi, meta, finest.radar)
        area = [BandStatistics(output.dtype) for _ in meta.bands]
        inside_pixels = 0
        halo = sum(step.operator.halo for step in steps)
        # The whole coarse pixels of the raster, counted from the window's corner, for the halo of ``focal`` steps.
        coarse_raster = Window(
            -(int(window.col_off) // factor),
            -(int(window.row_off) // factor),
            (finest.width - int(window.col_off)) // factor + int(window.col_off) // factor,
            (finest.height - int(window.row_off)) // factor + int(window.row_off) // factor,
        )
        pixel_area = None if finest.radar is not None else pixel_area_m2(coarse, meta.crs, width, height)
        for block in _blocks(width, height):
            if factor == 1:
                image = _read_block(sources, finest.transform, window, block, halo, (finest.width, finest.height))
            else:
                image = _with_halo(
                    lambda w: merge_images([source.read(w, coarse) for source in sources]), block, halo, coarse_raster
                )
            data = _cast(_pixel_kernels(image, steps).array, output.dtype)
            _avoid(data, nodata)
            values, _, written = _written(data, nodata)
            inside = _mask_block(geometry, block, coarse) == 1
            inside_pixels += int(inside.sum())
            _count(values, written, inside, None, area)
    bands = [
        {
            "name": band.name,
            **({} if band.unit is None else {"unit": band.unit}),
            "statistics": statistics.summary(max(inside_pixels, 1), extra_percentiles)
            | ({"histogram": statistics.histogram()} if histogram and statistics.count else {})
            | (class_figures(statistics, pixel_area) if histogram else {}),
        }
        for band, statistics in zip(meta.bands, area, strict=True)
    ]
    return AreaStatistics(bands=bands, factor=factor, pixels_read=width * height)


def _run_pass(
    state: _Run,
    segment: Segment,
    sources: list[Source] | None,
    grid: Affine,
    extent: tuple[int, int],
    previous: str | None,
    window: Window,
    source_meta: RasterMeta,
    target_meta: RasterMeta,
    output: RasterOutput,
    nodata: float,
    last: bool,
    measure: _Measure | None = None,
    point: bool = False,
) -> str:
    """One pass into a new file in the work directory; returns its name.

    ``measure`` counts the bands of the step that follows while the pass writes them (NM4-71). On the one pixel of a
    ``point`` AOI (M5-69) a grid step has nothing between pixels to interpolate: its one target pixel takes the value of
    the one source pixel, whatever the method (plan M5-69 §3.4)."""
    state.passes += 1
    name = f"pass-{state.passes}.tif"
    dtype = output.dtype if last else _INTERMEDIATE_DTYPE
    if segment.kind == "grid":
        step = segment.steps[0]
        with open_workfile(state.workdir, previous) as src:
            state.write_pass(
                name,
                target_meta,
                dtype,
                nodata,
                (lambda w: src.read(masked=True)) if point else (lambda w: step.operator.run(src, target_meta, w, step.params)),
                last,
                measure,
            )
        return name
    if sources is not None:

        def block(w: Window) -> numpy.ma.MaskedArray:
            return _pixel_kernels(_read_block(sources, grid, window, w, segment.halo, extent), segment.steps).array

        state.write_pass(name, target_meta, dtype, nodata, block, last, measure)
        return name
    with open_workfile(state.workdir, previous) as src:

        def read(w: Window) -> ImageData:
            data = src.read(window=w, masked=True)
            bounds = window_bounds(w, src.transform)
            return ImageData(data, bounds=bounds, crs=src.crs, band_names=[band.name for band in source_meta.bands])

        def local_block(w: Window) -> numpy.ma.MaskedArray:
            image = _with_halo(read, w, segment.halo, Window(0, 0, src.width, src.height))
            return _pixel_kernels(image, segment.steps).array

        state.write_pass(name, target_meta, dtype, nodata, local_block, last, measure)
    return name


def _refine(
    state: _Run, name: str, meta: RasterMeta, measure: _Measure, refinements: list[PercentileRefinement]
) -> None:
    """A local pass over the work file ``name``: the second look that makes the percentiles of the measured bands exact.

    It reads only the bands of the step, one block at a time, and counts the values the pass before counted: valid (not NaN,
    which marks a masked pixel in the file), finite, inside the AOI.
    """
    with open_workfile(state.workdir, name) as src:
        for window in _blocks(meta.width, meta.height):
            inside = measure.inside(window)
            for index, refinement in zip(measure.indices, refinements, strict=True):
                if refinement.needed:
                    values = src.read(index + 1, window=window)
                    refinement.add(values[inside & numpy.isfinite(values)])
            state.tick()


def _measured(state: _Run, recipe: Recipe, segment: Segment, measure: _Measure, name: str, meta: RasterMeta) -> Segment:
    """``segment`` with its first step given the numbers measured in the pass that wrote ``name`` (NM4-71).

    The count of that pass gives the minimum, maximum, count, mean and standard deviation; the percentiles are made exact
    from the work file. The numbers go to the step (``Operator.with_measured``) and to the report of the result. A band
    without a valid value fails the run before the second look (:class:`RecipeInvalid`, from the step).
    """
    step = measure.step
    pixels = max(measure.inside_pixels, 1)
    numbers = {
        band: statistics.summary(pixels) for band, statistics in zip(measure.names, measure.statistics, strict=True)
    }
    percents = step.operator.measure_percents(step.params)
    if percents and all(summary["count"] for summary in numbers.values()):
        refinements = [statistics.refine_targets(percents) for statistics in measure.statistics]
        if any(refinement.needed for refinement in refinements):
            _refine(state, name, meta, measure, refinements)
        else:  # every percentile lay in a bin of one value: the second look is not needed, its blocks count as done
            for _ in _blocks(meta.width, meta.height):
                state.tick()
        for band, refinement in zip(measure.names, refinements, strict=True):
            numbers[band].update({f"percentile_{percent}": value for percent, value in refinement.values().items()})
    assert step.operator.with_measured is not None and step.operator.measured_report is not None
    resolved = step.operator.with_measured(step.params, numbers)
    state.resolved[id(step.step)] = resolved
    state.measured.append(
        {
            "step": next(index for index, recipe_step in enumerate(recipe.steps) if recipe_step is step.step),
            **step.operator.measured_report(resolved),
            "exact": True,
        }
    )
    return Segment(segment.kind, (replace(step, params=resolved), *segment.steps[1:]))
