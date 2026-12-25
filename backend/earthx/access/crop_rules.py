"""The rules of the AOI crop that the synchronous download and the export job share (M4-11 F1).

Pure functions and constants only: the output grid (EPSG:4326 at the native
resolution, :func:`native_crop_grid`), the extent (:func:`compute_crop_region`), the
mask (:func:`rasterize_aoi`, :func:`mask_profile`), the COG profile, the size estimate
(:func:`estimate_output_dims`, :func:`bytes_per_pixel`, :class:`PlannedOutput`) and
the names inside the ZIP. `access.download` builds the crop in memory from them;
`processing` computes the same output block by block on disk (``processing.export``)
without loading `access.download` — so the two cannot drift apart, and the child of
a job imports nothing it does not run.

The order of a mosaic (:func:`target_crs`, :func:`mosaic_order`) sits next to its rule
(:func:`merge_first_valid`) since M4-17a: the mosaic job sorts with it in `api`, and the mosaic
tile of the tiler reads in the same order without loading the worker core (S5, KE4).

Cut out of `access/download.py` (M4-11a); that module still offers every name here.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import numpy
import rasterio
from rasterio.crs import CRS
from rasterio.errors import CRSError
from rasterio.features import rasterize
from rasterio.transform import from_bounds as transform_from_bounds
from rasterio.warp import calculate_default_transform, transform_geom
from rasterio.warp import transform as transform_coordinates
from rio_cogeo.profiles import cog_profiles
from rio_tiler.constants import WGS84_CRS
from shapely.errors import ShapelyError
from shapely.geometry import box
from shapely.geometry import mapping as shapely_mapping
from shapely.geometry import shape as shapely_shape
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

__all__ = [
    "AOI_FILENAME",
    "BLOCK_SIZE",
    "CITATION_FILENAME",
    "COG_PROFILE",
    "FALLBACK_BYTES_PER_PIXEL",
    "LATTICE_SLACK",
    "MAX_JOB_BYTES",
    "MAX_OUTPUT_SIDE_PX",
    "NOTICE_FILENAME",
    "RECIPE_FILENAME",
    "RESOLUTION_FACTORS",
    "TEXT_FILES",
    "AoiOutsideItems",
    "PlannedOutput",
    "asset_gsd",
    "asset_pixel_size",
    "bytes_per_pixel",
    "compute_crop_region",
    "crop_filename",
    "dtype_bytes",
    "estimate_output_dims",
    "group_dirname",
    "group_lines",
    "mask_filename",
    "mask_profile",
    "merge_first_valid",
    "mosaic_order",
    "native_crop_grid",
    "point_pixel_bounds",
    "rasterize_aoi",
    "source_crop_grid",
    "target_crs",
]

# Conservative fallback pixel dimension used only when an asset's `gsd` cannot
# be read off any item at all (F1, M2-06/M3-18 §10) — no longer a downscale
# mechanism for the normal case: a native-resolution crop is never clipped to
# this (Otto, 23.09.2026, M3-18 §10).
MAX_OUTPUT_SIDE_PX = 4096


# The only resolution choices the download dialog offers (F10c, M3-18 §10):
# native, and whole-number-coarser multiples of it. Generic factors, not new
# per-asset registry fields — applied to whatever `gsd` each asset already
# reports.
RESOLUTION_FACTORS: tuple[int, ...] = (1, 2, 4, 10)


# Bytes per pixel for one band's GDAL/STAC `data_type` name (adr/0006 §12.3
# names the same set for `raster:bands`). Only the sizes both real sources'
# items are measured to actually use are listed; anything else falls back to
# the conservative worst case below rather than guessing.
BYTES_PER_DTYPE: dict[str, int] = {
    "uint8": 1,
    "int8": 1,
    "byte": 1,
    "uint16": 2,
    "int16": 2,
    "uint32": 4,
    "int32": 4,
    "float32": 4,
    "uint64": 8,
    "int64": 8,
    "float64": 8,
}

# F2 (M3-18, Otto 24.09.2026): the fallback when an asset's band count or dtype
# cannot be read off the item at all — deliberately never smaller than what
# both real sources are measured to declare (Earth Search's `visual`: 3 bands
# x 1 byte; EOPF's Zarr composites: as many bands as the asset key names, dtype
# unknown). 8 bytes/band covers every dtype above; 4 bands is the widest a
# Sentinel-2 asset in the registry names today (adr/0003).
FALLBACK_BYTES_PER_BAND = 8
FALLBACK_BAND_COUNT = 4


# The most raw output one job may write, data and masks (Otto, 08.10.2026, M4-11 F5; for a
# raster job 10.10.2026, M4-12 F7): ten times the synchronous crop's 500 MB. An export counts
# it as `PlannedOutput.total_bytes` counts it, a raster job as its output plus its mask. A
# starting value [A]: at 0.041–0.046 s per MB locally (m3-18 §10.3) 5 GB are about four
# minutes without the network, well inside a job's runtime limit; the work directory needs
# up to about twice this per slot while the result is written. The one place this number
# lives: the cost estimate refuses above it, and the crop route offers a job only below it.
MAX_JOB_BYTES = 5_000_000_000

# Block size of the windowed writes, as in the processing core (adr/0014 §7.2) and the
# windowed crop (M3-18 §10.3).
BLOCK_SIZE = 1024

FALLBACK_BYTES_PER_PIXEL = FALLBACK_BAND_COUNT * FALLBACK_BYTES_PER_BAND


# DEFLATE (M3-22, Otto 26.09.2026, F2): every GeoTIFF reader we could find
# reads it, while ZSTD is an optional libtiff build dependency some current
# installers leave out (plan m3-22 §8). The ZSTD detour of M3-18 (F9) chased a
# corruption that was never in these files: it was a use-after-free in the
# tests' own read path (plan m3-22 §3), and this writer produced no unreadable
# file in 2,800 read-back runs with either codec.
COG_PROFILE = cog_profiles.get("deflate")


NOTICE_FILENAME = "ATTRIBUTION.txt"

# The requested AOI, once per ZIP, as plain GeoJSON — the same geometry the
# caller sent, in WGS84 (Otto, 23.09.2026, M3-18 §3): a consumer of the mask
# files (below) needs the polygon itself to make sense of them without also
# parsing the request that produced the ZIP.
AOI_FILENAME = "aoi.geojson"

# What `api` builds and hands in as bytes (adr/0014 §10): the recipe that describes
# the crop and the dataset's citation. `access` writes them and knows no schema.
RECIPE_FILENAME = "recipe.json"
CITATION_FILENAME = "citation.bib"

#: The text files at the root of every download, in the order they are laid out: the one definition
#: of the crop's ZIP, the export's and the job's (M4-30). A test compares each of them with this tuple,
#: not with a list of its own. The methods text is no file of them: it lies in ``recipe.json`` (NM4-08).
TEXT_FILES = (AOI_FILENAME, RECIPE_FILENAME, CITATION_FILENAME, NOTICE_FILENAME)


class AoiOutsideItems(ValueError):
    """Neither the requested items' own bbox nor their actual data touches the AOI."""



def compute_crop_region(items: Sequence[Mapping[str, Any]], aoi: BaseGeometry) -> BaseGeometry:
    """The AOI intersected with the union of ``items``' own footprints (M3-18 §13).

    This, not the AOI's own bounding box, is what :func:`plan_outputs` sizes
    the request against and what the actual crop is read to (module
    docstring): the same geometry the frontend's group outline already shows
    before a download starts (PR #84, ``groupOutline.ts``) — AOI ∩ union of
    the group's own scene footprints, not the AOI padded out to its own
    corners regardless of what the scenes actually cover.

    Falls back to ``aoi`` unchanged when no item carries a usable
    ``geometry`` at all — a detail this conservative should never block a
    download over; a malformed geometry on one item is skipped rather than
    failing the whole group, the same tolerance
    :func:`filter_items_intersecting_aoi` already has for a malformed ``bbox``.

    Raises :class:`AoiOutsideItems` when the intersection is empty — this
    catches a bbox-based match (``filter_items_intersecting_aoi``) whose real,
    often rotated footprint the AOI does not actually touch, before any asset
    is opened (bug A, Otto's review of PR #86, 23.09.2026).
    """
    footprints = []
    for item in items:
        geometry = item.get("geometry")
        if not geometry:
            continue
        try:
            footprints.append(shapely_shape(geometry))
        except (ShapelyError, ValueError, TypeError, KeyError, AttributeError):
            continue
    if not footprints:
        return aoi
    try:
        region = aoi.intersection(unary_union(footprints))
    except (ShapelyError, ValueError):
        return aoi
    if region.is_empty:
        raise AoiOutsideItems("the AOI does not touch the actual footprint of any given item")
    return region



def _finite_positive(value: Any) -> float | None:
    """``value`` as a finite, positive float, or ``None`` for anything that is not one.

    Used on values that come straight off a STAC item — a ``gsd`` of ``0``,
    negative, ``NaN`` or a string is a malformed item, not something to divide
    by (found in the plan step's "zweckfremde Nutzung" pass, M3-18).
    """
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number) or number <= 0:
        return None
    return number


def asset_gsd(item: Mapping[str, Any], asset: str) -> float | None:
    """Ground sample distance of ``asset`` on ``item``, in metres/pixel, or ``None`` if unusable (F1).

    Tried in the order both real sources are measured to carry it (plan §3):
    the asset's own ``gsd``, then the first band's ``raster:bands``
    ``spatial_resolution``, then the item's own ``properties.gsd``, last the pixel spacing in range of the SAR
    extension, ``sar:pixel_spacing_range``, which a Sentinel-1 GRD item carries instead of any of them
    (DS-04 plan Auslegung A5: the spacing of the pixels, not the resolution of the sensor).
    """
    item_asset = item.get("assets", {})
    item_asset = item_asset.get(asset, {}) if isinstance(item_asset, Mapping) else {}
    if not isinstance(item_asset, Mapping):
        item_asset = {}
    candidates: list[Any] = [item_asset.get("gsd")]
    bands = item_asset.get("raster:bands")
    if isinstance(bands, list) and bands and isinstance(bands[0], Mapping):
        candidates.append(bands[0].get("spatial_resolution"))
    properties = item.get("properties")
    if isinstance(properties, Mapping):
        candidates.append(properties.get("gsd"))
        candidates.append(properties.get("sar:pixel_spacing_range"))
    for candidate in candidates:
        gsd = _finite_positive(candidate)
        if gsd is not None:
            return gsd
    return None


#: Metres a degree of latitude is worth, only to size a pixel from a footprint (no promise).
_METRES_PER_DEGREE = 111_320.0


def asset_pixel_size(item: Mapping[str, Any], asset: str) -> float | None:
    """The pixel size of ``asset`` for planning a job, in metres, or ``None`` where the item says nothing to size it by.

    First :func:`asset_gsd`, then the pixel spacing in azimuth of the SAR extension, last the footprint over the pixels of
    ``proj:shape`` (M5-48, Otto 25.12.2026): a scene located by ground control points alone, as CDSE's Sentinel-1 GRD,
    names no ``gsd``, no CRS and no spacing, only the shape of its raster. That last way is coarse: the square root of
    the footprint's area per pixel, rounded up to the metre.
    """
    gsd = asset_gsd(item, asset)
    if gsd is not None:
        return gsd
    properties = item.get("properties")
    properties = properties if isinstance(properties, Mapping) else {}
    spacing = _finite_positive(properties.get("sar:pixel_spacing_azimuth"))
    if spacing is not None:
        return spacing
    assets = item.get("assets")
    entry = assets.get(asset) if isinstance(assets, Mapping) else None
    shape = entry.get("proj:shape") if isinstance(entry, Mapping) else None
    if shape is None:
        shape = properties.get("proj:shape")
    if not isinstance(shape, Sequence) or isinstance(shape, str) or len(shape) != 2:
        return None
    if any(isinstance(side, bool) or not isinstance(side, int) or side <= 0 for side in shape):
        return None
    try:
        footprint = shapely_shape(item["geometry"])
    except (KeyError, TypeError, ValueError, AttributeError, ShapelyError):
        return None
    if footprint.geom_type not in ("Polygon", "MultiPolygon") or not footprint.is_valid or footprint.area <= 0:
        return None
    _, south, _, north = footprint.bounds
    if not (-90 <= south <= north <= 90):
        return None
    cosine = math.cos(math.radians((south + north) / 2))
    area = footprint.area * _METRES_PER_DEGREE**2 * cosine
    size = math.ceil(math.sqrt(area / (shape[0] * shape[1])))
    return float(size) if size > 0 else None


def dtype_bytes(data_type: Any) -> int:
    """Bytes per pixel for one band's dtype name, or the conservative fallback."""
    if isinstance(data_type, str):
        size = BYTES_PER_DTYPE.get(data_type.lower())
        if size is not None:
            return size
    return FALLBACK_BYTES_PER_BAND


def bytes_per_pixel(data_types: Sequence[Any] | None, asset: str) -> int:
    """Bytes one pixel of ``asset`` costs in the output, summed over its bands (F2, M3-18).

    ``data_types`` are the bands' ``data_type`` values as the item describes them
    (``raster:bands``/``bands``), ``None`` or empty where it describes none. A Zarr
    composite asset key (``SR_10m:b04,b03,b02``, adr/0007 §12.11) names its band count
    in the key itself even where the item carries no band description at all.
    """
    if data_types:
        return sum(dtype_bytes(data_type) for data_type in data_types)
    if ":" in asset:
        variables = [v for v in asset.split(":", 1)[1].split(",") if v]
        if variables:
            return len(variables) * FALLBACK_BYTES_PER_BAND
    return FALLBACK_BYTES_PER_PIXEL


# A degree of latitude is at most ~111,694 m on WGS84 (widest near the poles);
# a degree of longitude is widest at the equator, ~111,320 m. Both are used as
# upper bounds in `estimate_output_dims`, never the true value at the AOI's
# actual latitude, which is not known without opening a reader (F1) — the
# point is that the estimate can only come out too high, never too low.
_DEG_TO_M_LAT = 111_700.0
_DEG_TO_M_LON_AT_EQUATOR = 111_320.0


def estimate_output_dims(aoi: BaseGeometry, gsd: float) -> tuple[int, int]:
    """Conservative ``(height, width)`` in pixels for a crop of ``aoi`` at ``gsd`` m/pixel.

    Computed from the AOI geometry alone, before any reader opens a dataset
    (F1, M3-18) — deliberately never smaller than what the reader itself will
    produce for the same request: the AOI's least-poleward latitude sets the
    (largest possible) metres a degree of longitude is worth here, and a
    straddled equator is the largest case of all.

    A download is always at the resolution of the source, or at the common resolution of one multi-band
    file (Otto, 03.11.2026, NM4-75; the choice of a coarser factor of M3-18 §10 is gone): there is no clamp to a
    maximum side and no factor.
    """
    minx, miny, maxx, maxy = aoi.bounds
    least_poleward_lat = min(abs(miny), abs(maxy)) if miny * maxy > 0 else 0.0
    lon_m_per_degree = _DEG_TO_M_LON_AT_EQUATOR * math.cos(math.radians(least_poleward_lat))
    width_px = max(1, math.ceil((maxx - minx) * lon_m_per_degree / gsd))
    height_px = max(1, math.ceil((maxy - miny) * _DEG_TO_M_LAT / gsd))
    return height_px, width_px



@dataclass(frozen=True)
class PlannedOutput:
    """One ZIP member's worst-case cost, computed before any reader opens anything (F1/F2, M3-18)."""

    label: str
    width: int
    height: int
    bytes_per_pixel: int

    @property
    def total_bytes(self) -> int:
        """The data file plus its companion mask file (uint8, 1 byte/pixel, M3-18 §3).

        Every asset now ships with a same-grid mask file (module docstring),
        so the estimate the size cap checks has to count it too — a single-band
        uint8 asset would otherwise have its real ZIP contribution understated
        by up to a factor of two.
        """
        return self.width * self.height * (self.bytes_per_pixel + 1)



def native_crop_grid(
    dataset: rasterio.DatasetReader,
    region: BaseGeometry,
    *,
    dst_crs: rasterio.crs.CRS = WGS84_CRS,
    pixel_scale: float = 1.0,
) -> tuple[rasterio.Affine, int, int]:
    """The exact native-resolution output grid ``.feature()`` would produce for ``region``.

    ``rio_tiler``'s own ``Reader.feature`` (no ``width``/``height``/``max_size``)
    resamples at the dataset's native resolution, in ``dst_crs``, and sizes the
    output from the extent's own bounds divided by that resolution — not by
    windowing into a whole-dataset grid, which was tried first here and
    measured to come out sub-pixel-misaligned against ``.feature()``'s actual
    transform (plan §10, "windowed transform misalignment"). This reproduces
    that computation directly: ``calculate_default_transform`` gives the
    resolution the reprojection would use, then :func:`rasterio.transform.from_bounds`
    builds the same grid ``.feature()`` builds from the extent's own bounds.

    ``region`` (M3-18 §13) is the crop's own extent — AOI ∩ this group's own
    footprints (:func:`compute_crop_region`), not the AOI's own full bounding
    box — so a scene that only partly covers the AOI produces a grid no
    bigger than what that scene actually reaches.

    ``pixel_scale`` (NM4-75) makes the pixels that many times larger than the native ones: the grid of a
    common resolution coarser (or finer) than the dataset's own. ``1.0`` is the native grid, unchanged.

    A point (M5-69) has no extent: its grid is the one pixel of that size centred on it.
    """
    res_transform, _, _ = calculate_default_transform(
        dataset.crs, dst_crs, dataset.width, dataset.height, *dataset.bounds
    )
    w_res, h_res = res_transform.a * pixel_scale, abs(res_transform.e) * pixel_scale
    minx, miny, maxx, maxy = region.bounds
    if region.geom_type == "Point":
        minx, maxx = minx - w_res / 2, maxx + w_res / 2
        miny, maxy = miny - h_res / 2, maxy + h_res / 2
    width = max(1, round((maxx - minx) / w_res))
    height = max(1, round((maxy - miny) / h_res))
    crop_transform = transform_from_bounds(minx, miny, maxx, maxy, width, height)
    return crop_transform, width, height



def source_crop_grid(
    dataset: rasterio.DatasetReader, region: BaseGeometry, *, pixel_scale: float = 1.0
) -> tuple[CRS, rasterio.Affine, int, int]:
    """The grid of a band export (NM4-75): the CRS of the source, its pixel size, its pixel lattice.

    ``(crs, transform, width, height)`` of the bounding box of ``region`` (WGS84, AOI ∩ the footprints of a group)
    in the CRS of ``dataset``, snapped outward to the dataset's own pixel lattice, so that a band read on it from a
    dataset of that CRS is a plain copy of source pixels and nothing is resampled. ``pixel_scale`` makes the pixels
    that many times larger (a common resolution coarser than the dataset's own, or smaller for a finer one); the
    lattice is then the coarser one from the same origin. A point (M5-69) gives the one pixel it lies on, on an edge
    the one right of or below it. A source in another CRS than the grid's is warped onto it
    (the scenes of a mosaic in another UTM zone).
    """
    if dataset.crs is None:
        raise ValueError("the source has no coordinate reference system")
    transform = dataset.transform
    if transform.b or transform.d or transform.e >= 0:
        raise ValueError("only north-up sources are cropped without a warp of the grid")
    projected = transform_geom(WGS84_CRS, dataset.crs, shapely_mapping(region))
    left, bottom, right, top = shapely_shape(projected).bounds
    size_x, size_y = abs(transform.a) * pixel_scale, abs(transform.e) * pixel_scale
    origin_x, origin_y = transform.c, transform.f
    first_column = math.floor((left - origin_x) / size_x + LATTICE_SLACK)
    last_column = math.ceil((right - origin_x) / size_x - LATTICE_SLACK)
    first_row = math.floor((origin_y - top) / size_y + LATTICE_SLACK)
    last_row = math.ceil((origin_y - bottom) / size_y - LATTICE_SLACK)
    width, height = max(1, last_column - first_column), max(1, last_row - first_row)
    grid = rasterio.Affine(size_x, 0.0, origin_x + first_column * size_x, 0.0, -size_y, origin_y - first_row * size_y)
    return dataset.crs, grid, width, height


#: A bound this close (in pixels) to a pixel edge belongs to the pixel inside, not the next one.
LATTICE_SLACK = 1e-6


def point_pixel_bounds(reader: Any, point: BaseGeometry) -> tuple[float, float, float, float]:
    """The WGS84 bounds of the pixel of ``reader``'s own grid that holds ``point`` (M5-69).

    For a reader without a raster dataset of its own (a Zarr store): its ``transform`` and ``crs`` place the pixel, as
    :func:`~earthx.access.crop_rules.source_crop_grid` places it for a COG; on an edge the one right of or below it.
    """
    transform = reader.transform
    (x,), (y,) = transform_coordinates(WGS84_CRS, reader.crs, [point.x], [point.y])
    col = math.floor((x - transform.c) / transform.a + LATTICE_SLACK)
    row = math.floor((y - transform.f) / transform.e + LATTICE_SLACK)
    corner = transform @ (col, row)
    far = transform @ (col + 1, row + 1)
    pixel = box(min(corner[0], far[0]), min(corner[1], far[1]), max(corner[0], far[0]), max(corner[1], far[1]))
    return shapely_shape(transform_geom(reader.crs, WGS84_CRS, shapely_mapping(pixel))).bounds


# GeoTIFF mask-file profile shared by both the windowed and the naive path
# (M3-18 §3): plain, not a COG — a same-grid, single-band 0/1 raster has no
# overviews worth building and nobody tiles a binary mask for zoom levels.
# DEFLATE for the same reason as the data COG above (M3-22, F2).
def mask_profile(*, height: int, width: int, crs: Any, transform: rasterio.Affine, block_size: int = 1024) -> dict:
    return {
        "driver": "GTiff",
        "dtype": "uint8",
        "count": 1,
        "height": height,
        "width": width,
        "crs": crs,
        "transform": transform,
        "tiled": True,
        # A multiple of 16 is GDAL's only real requirement (found for the data
        # profile above too) — it may exceed the image's own size, GDAL simply
        # pads the last block, so no extra care is needed for a small crop.
        "blockxsize": block_size,
        "blockysize": block_size,
        "compress": "deflate",
    }



def rasterize_aoi(aoi: BaseGeometry, *, height: int, width: int, transform: rasterio.Affine) -> numpy.ndarray:
    """``1`` inside ``aoi``, ``0`` outside, on the given grid (M3-18 §3)."""
    return rasterize(
        [shapely_mapping(aoi)],
        out_shape=(height, width),
        transform=transform,
        all_touched=True,
        default_value=1,
        fill=0,
        dtype="uint8",
    )



# Everything a ZIP member name may keep. Deliberately narrow rather than a list
# of what Windows forbids: an allowlist cannot be out of date the next time an
# asset key picks up a new character.
_SAFE_IN_FILENAME = re.compile(r"[^A-Za-z0-9._-]+")


def crop_filename(asset: str) -> str:
    """The name the crop of ``asset`` gets inside the ZIP of a crop without a layout, and in a Zarr crop.

    The asset key travels into the archive, and for a Zarr dataset it is not a
    plain word: ``SR_10m:b04,b03,b02`` names the group the item advertises plus
    the variables to composite (adr/0007 §12.11). A ``:`` is not a legal
    filename on Windows — depending on the extractor the entry fails or is
    silently renamed — so every run of anything outside ``[A-Za-z0-9._-]``
    becomes a single ``_``. ``visual`` stays ``visual``; the original key is
    named in the notice file, so nothing about the archive becomes a guess.
    """
    # Stripped at both ends, dots included: `..` survives the allowlist on its own
    # (a dot is a legal filename character) and a member called `..` or `.._x` is a
    # name no archive should carry, whatever the extractor makes of it.
    cleaned = _SAFE_IN_FILENAME.sub("_", asset).strip("._")
    # A key made only of separators would otherwise leave an empty name, and a
    # ZIP entry called ".tif" is not something a user can tell apart from another.
    return f"{cleaned or 'asset'}.tif"


def mask_filename(asset: str) -> str:
    """The name ``asset``'s companion AOI mask file gets inside the ZIP (M3-18 §3).

    Always ``<crop_filename>_mask.tif`` — same cleaning, so the two files for
    one asset sort next to each other and the pairing is obvious without reading the notice file.
    """
    return f"{crop_filename(asset)[:-4]}_mask.tif"


def group_lines(groups: Sequence[Sequence[str]], prefix: str = "") -> list[str]:
    """The lines of the notice that name the items of a ZIP: one ``Group N (<folder>): …`` per group where there
    are several, else one ``Items: …`` line (M3-17). ``prefix`` is the folder the group folders lie in."""
    if len(groups) > 1:
        return [
            f"Group {index} ({prefix}{group_dirname(index - 1, len(groups))}): " + ", ".join(ids)
            for index, ids in enumerate(groups, start=1)
        ]
    return ["Items: " + ", ".join(item for ids in groups for item in ids)]


def group_dirname(index: int, group_count: int) -> str:
    """The ZIP folder ``build_download_zip`` writes group ``index``'s files into (M3-17).

    Empty with a single group (P19: "verschiedene Gruppen als getrennte
    Dateien im selben ZIP" implies nothing about a lone group, which keeps
    the flat layout every download had before M3-17). ``group_count`` sets
    the zero-padding width so folders still sort correctly past ``group-09``.
    """
    if group_count <= 1:
        return ""
    width = max(2, len(str(group_count)))
    return f"group-{index + 1:0{width}d}/"


def merge_first_valid(blocks: Iterable[numpy.ma.MaskedArray]) -> numpy.ma.MaskedArray:
    """The mosaic rule: per band and pixel the first valid element, block by block (``FirstMethod``).

    ``blocks`` are the same window of each item in the order of the list, and a lazy iterable
    is read only as far as it is needed: once every element is filled, the remaining items are
    not read. The one place the rule lives: the synchronous crop reads its mosaic through
    ``rio_tiler.mosaic_reader``, whose default is the same rule; the export job (M4-11a) and
    the mosaic job (M4-12a) both call this.
    """
    mosaic: numpy.ma.MaskedArray | None = None
    for block in blocks:
        if mosaic is None:
            mosaic = numpy.ma.MaskedArray(block.data.copy(), mask=numpy.ma.getmaskarray(block).copy())
        else:
            fill = mosaic.mask & ~numpy.ma.getmaskarray(block)
            mosaic.data[fill] = block.data[fill]
            mosaic.mask[fill] = False
        if not mosaic.mask.any():
            break
    if mosaic is None:
        raise ValueError("a mosaic has at least one block")
    return mosaic


_NO_EPSG = 1 << 30


def _epsg(crs: str) -> int:
    try:
        return CRS.from_user_input(crs).to_epsg() or _NO_EPSG
    except CRSError:
        return _NO_EPSG


def target_crs(crs_by_item: Mapping[str, str | None]) -> str | None:
    """The CRS most items are in; a tie goes to the smaller EPSG number (F4), whatever the order.

    ``None`` when no item names its CRS (a DEM tile without ``proj:code``): the core then
    takes the CRS of the first file.
    """
    counts = Counter(crs for crs in crs_by_item.values() if crs is not None)
    if not counts:
        return None
    return min(counts, key=lambda crs: (-counts[crs], _epsg(crs), crs))


def mosaic_order(crs_by_item: Mapping[str, str | None]) -> list[str]:
    """The items in the order the mosaic reads them: those in the target CRS first, each part by id (F3)."""
    target = target_crs(crs_by_item)
    return sorted(crs_by_item, key=lambda item_id: (crs_by_item[item_id] != target, item_id))
