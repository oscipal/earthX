"""The download of a listed raster block (A27; ``docs/plans/anzeige/a27-download-gelisteter-raster.md`` §4): the AOI crop
of its file and the ZIP of a whole copy, each with the notice that the data were modified.

The file is a path that passed ``readers.cog`` (the copy in the platform's store, or the source over ``gateway``); this
module only reads, writes and packs, like ``access.download`` for full entries.

* **Crop:** the grid of the file (its CRS, its pixel size, its lattice, as ``crop_rules.source_crop_grid`` lays it), the
  bounding box of the AOI snapped outward and clipped to the file. The pixels are copied, never resampled: values, data
  type, nodata, scale, offset, unit, band names and a colour table stay as the file has them. A mask beside the data says
  where the AOI is (1 inside, 0 outside), as for full entries.
* **Whole copy:** the ``data.tif`` of the copy as it lies in the store, streamed into a ZIP without compressing it again
  (a COG is compressed already), with the notice, ``BANDS.txt`` and the style file.

Every download through EarthX carries the "modified" attribution of the licence (plan §2): a crop changes which bytes
reach the user, a copy changed the format of the file. ``{publisher}`` in it is the publisher of the entry. The notice
names the page of the link "Source", never the address of the file (B8).
"""

from __future__ import annotations

import io
import json
import math
import zipfile
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Literal

import numpy
import rasterio
from rasterio.enums import MaskFlags
from rasterio.errors import CRSError
from rasterio.io import MemoryFile
from rasterio.shutil import copy as copy_dataset
from rasterio.warp import transform as warp_transform
from rasterio.warp import transform_geom
from rasterio.windows import Window
from rasterio.windows import transform as window_transform
from shapely.geometry import mapping, shape
from shapely.geometry.base import BaseGeometry

from earthx.access.crop_rules import AOI_FILENAME, mask_profile, rasterize_aoi, source_crop_grid
from earthx.access.download import NOTICE_FILENAME
from earthx.access.listed_raster import class_colours
from earthx.access.qgis_style import Gray, Paletted, Renderer, Rgb, style_file
from earthx.catalog.listed_raster import ListedFile, RasterLook
from earthx.catalog.registry import ClassRow, LicenseInfo

__all__ = [
    "BANDS_FILENAME",
    "DATA_FILENAME",
    "MASK_FILENAME",
    "MAX_COPY_CROP_BYTES",
    "MAX_DIRECT_CROP_BYTES",
    "AoiOutsideFile",
    "CropPlan",
    "GridRefused",
    "copy_zip",
    "crop_zip",
    "grid_refusal",
    "notice_text",
    "plan_crop",
    "rotation_degrees",
]

#: The largest crop of a file read at its source, raw (F4 = 2, Otto 23.12.2026: for now, until ``a27-download`` counts).
MAX_DIRECT_CROP_BYTES = 100_000_000
#: The largest crop of a copy in the platform's store, raw (F4 = 2), as the crop of a full entry.
MAX_COPY_CROP_BYTES = 500_000_000

DATA_FILENAME = "data.tif"
MASK_FILENAME = "data_mask.tif"
BANDS_FILENAME = "BANDS.txt"
_BLOCK = 1024
#: GDAL's own COG driver, not rio-cogeo: it keeps every band's metadata (unit, scale, offset, name, colour table).
#: Overviews of the nearest pixel, so that they hold values of the file too.
_COG_OPTIONS = {"COMPRESS": "DEFLATE", "BLOCKSIZE": "512", "OVERVIEW_RESAMPLING": "NEAREST", "BIGTIFF": "IF_SAFER"}

Way = Literal["crop_source", "crop_copy", "copy"]
_MODIFIED = {
    "crop_source": "Cropped to the AOI from the publisher's file by EarthX: values, grid and coordinate reference system "
                   "unchanged.",
    "crop_copy": "Converted to a Cloud Optimized GeoTIFF and cropped to the AOI by EarthX: values, grid and coordinate "
                 "reference system unchanged.",
    "copy": "Converted to a Cloud Optimized GeoTIFF by EarthX: values, grid and coordinate reference system unchanged.",
}


class AoiOutsideFile(ValueError):
    """The AOI covers no pixel of the file, or only pixels without data."""


@dataclass(frozen=True, slots=True)
class CropPlan:
    """The part of the file a crop copies: a window of its own grid, and what it weighs raw (data and mask)."""

    window: Window
    transform: rasterio.Affine
    raw_bytes: int


class GridRefused(ValueError):
    """The grid of the file allows no crop without a warp; ``code`` says why, and names nothing of the file."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


#: Rotation terms that move a pixel by less than this share of a pixel over the whole file count as none: a file whose
#: place is written as a full matrix (``ModelTransformationTag``) often carries rests such as 1e-13 there (A27 E1).
ROTATION_SLACK = 1e-3


def north_up_transform(dataset: rasterio.DatasetReader) -> rasterio.Affine:
    """The transform of ``dataset`` as a north-up one, or :class:`GridRefused`: ``no_crs``, ``south_up`` (rows run
    north) or ``rotated`` (rotation terms that move pixels)."""
    if dataset.crs is None:
        raise GridRefused("no_crs")
    t = dataset.transform
    if t.a <= 0 or t.e == 0:
        raise GridRefused("rotated")
    if abs(t.b) * dataset.height > ROTATION_SLACK * t.a or abs(t.d) * dataset.width > ROTATION_SLACK * abs(t.e):
        raise GridRefused("rotated")
    if t.e > 0:
        raise GridRefused("south_up")
    return rasterio.Affine(t.a, 0.0, t.c, 0.0, t.e, t.f)


def grid_refusal(dataset: rasterio.DatasetReader) -> str | None:
    """Why the grid of ``dataset`` allows no crop without a warp (the code of :class:`GridRefused`), ``None`` where it
    allows one: what the offer of a download tells the browser (A27 E2, Otto 23.12.2026)."""
    try:
        transform = north_up_transform(dataset)
        column, row = dataset.width / 2, dataset.height / 2
        x, y = transform @ (column, row)
        warp_transform(dataset.crs, "EPSG:4326", [x], [y])
    except GridRefused as refused:
        return refused.code
    except CRSError:
        return "crs_unusable"
    return None


def rotation_degrees(transform: rasterio.Affine) -> int:
    """The angle between the columns of the grid and east, in whole degrees, counter-clockwise: 0 for a north-up or a
    south-up grid, whose rows only run the other way."""
    return round(math.degrees(math.atan2(transform.d, transform.a))) % 360


@dataclass(frozen=True, slots=True)
class _Grid:
    """What ``source_crop_grid`` reads of a dataset: its CRS and its transform, here the north-up one."""

    crs: Any
    transform: rasterio.Affine


def plan_crop(dataset: rasterio.DatasetReader, aoi: BaseGeometry) -> CropPlan:
    """The window of ``dataset`` that holds the AOI (WGS84), on the file's own pixel lattice; :class:`AoiOutsideFile`
    where the two do not meet, :class:`GridRefused` where the grid allows no crop without a warp."""
    origin = north_up_transform(dataset)
    try:
        _, grid, width, height = source_crop_grid(_Grid(dataset.crs, origin), aoi)  # type: ignore[arg-type]
    except CRSError:
        raise GridRefused("crs_unusable") from None
    first_column = round((grid.c - origin.c) / origin.a)
    first_row = round((origin.f - grid.f) / -origin.e)
    left, top = max(0, first_column), max(0, first_row)
    right, bottom = min(dataset.width, first_column + width), min(dataset.height, first_row + height)
    if right <= left or bottom <= top:
        raise AoiOutsideFile("the AOI does not meet the file")
    window = Window(left, top, right - left, bottom - top)
    pixels = window.width * window.height
    item = numpy.dtype(dataset.dtypes[0]).itemsize
    return CropPlan(window, window_transform(window, origin), pixels * dataset.count * item + pixels)


def _copy_band_metadata(source: rasterio.DatasetReader, target: Any) -> None:
    target.scales = source.scales
    target.offsets = source.offsets
    target.units = tuple(unit or "" for unit in source.units)
    target.colorinterp = source.colorinterp
    for index, description in enumerate(source.descriptions, start=1):
        if description:
            target.set_band_description(index, description)
    try:
        target.write_colormap(1, source.colormap(1))
    except ValueError:
        pass  # no colour table


def _write_crop(dataset: rasterio.DatasetReader, plan: CropPlan, aoi: BaseGeometry) -> tuple[bytes, bytes]:
    """The data COG and the mask of ``plan``, read and written block by block. The plain file before the COG lies in
    memory, compressed; at most the raw size of the crop, which its limit caps.

    A file without nodata but with a mask of its own (a COG with a mask band) keeps it: the crop carries it as its
    internal mask, so that pixels without data stay without data."""
    window = plan.window
    width, height = int(window.width), int(window.height)
    profile = {
        "driver": "GTiff", "dtype": dataset.dtypes[0], "count": dataset.count, "width": width, "height": height,
        "crs": dataset.crs, "transform": plan.transform, "nodata": dataset.nodata, "tiled": True,
        "blockxsize": _BLOCK, "blockysize": _BLOCK, "compress": "deflate", "zlevel": 1,
    }
    own_mask = dataset.nodata is None and any(MaskFlags.per_dataset in flags for flags in dataset.mask_flag_enums)
    local_aoi = shape(transform_geom("EPSG:4326", dataset.crs, mapping(aoi)))
    has_data = False
    with rasterio.Env(GDAL_TIFF_INTERNAL_MASK=True), MemoryFile() as plain, MemoryFile() as mask_file:
        with plain.open(**profile) as dst, mask_file.open(**mask_profile(height=height, width=width, crs=dataset.crs,
                                                                         transform=plan.transform)) as mask_dst:
            _copy_band_metadata(dataset, dst)
            for row in range(0, height, _BLOCK):
                for column in range(0, width, _BLOCK):
                    block = Window(column, row, min(_BLOCK, width - column), min(_BLOCK, height - row))
                    source = Window(window.col_off + column, window.row_off + row, block.width, block.height)
                    values = dataset.read(window=source, masked=True)
                    inside = rasterize_aoi(local_aoi, height=int(block.height), width=int(block.width),
                                           transform=window_transform(block, plan.transform))
                    has_data = has_data or bool((inside.astype(bool) & ~numpy.ma.getmaskarray(values).all(axis=0)).any())
                    dst.write(values.data, window=block)
                    if own_mask:
                        valid = ~numpy.ma.getmaskarray(values).all(axis=0)
                        dst.write_mask(valid.astype("uint8") * 255, window=block)
                    mask_dst.write(inside, 1, window=block)
        if not has_data:
            raise AoiOutsideFile("the AOI covers no pixel with data")
        with plain.open() as written, MemoryFile() as cog:
            copy_dataset(written, cog.name, driver="COG", **_COG_OPTIONS)
            data = cog.read()
        return data, mask_file.read()


def renderer_of(look: RasterLook) -> Renderer | None:
    """The style of the standard look of the block (adr/0041; A14 §7.1), for the style file beside the data."""
    if look.look == "rgb":
        return Rgb((1, 2, 3), ((0.0, 255.0), (0.0, 255.0), (0.0, 255.0)))
    if look.look == "colormap" and look.colormap:
        rows = tuple(ClassRow(value, str(value), _hex(colour)) for value, colour in sorted(look.colormap.items()))
        return Paletted(1, rows, look.nodata)
    if look.look == "classes" and look.classes:
        rows = tuple(ClassRow(value, str(value), _hex(colour)) for value, colour in class_colours(look).items())
        return Paletted(1, rows, look.nodata)
    if look.look == "grey" and look.rescale is not None:
        return Gray(1, look.rescale[0], look.rescale[1])
    return None


def _hex(colour: Sequence[int]) -> str:
    return "#{:02x}{:02x}{:02x}".format(*colour[:3])


def bands_text(dataset: rasterio.DatasetReader) -> str:
    """``BANDS.txt``: each band of the file with its name, data type, nodata, scale, offset and unit, as the file says."""
    lines = [f"{DATA_FILENAME}: values as in the publisher's file, unchanged."]
    for index in range(1, dataset.count + 1):
        description = dataset.descriptions[index - 1] or f"Band {index}"
        unit = dataset.units[index - 1] or "none given"
        nodata = "none" if dataset.nodata is None else f"{dataset.nodata:g}"
        lines.append(f"Band {index}: {description}; data type {dataset.dtypes[index - 1]}; nodata {nodata}; "
                     f"scale {dataset.scales[index - 1]:g}; offset {dataset.offsets[index - 1]:g}; unit {unit}")
    return "\n".join(lines) + "\n"


def _attribution(template: str | None, publisher: str | None) -> str | None:
    if not template:
        return None
    return template.replace("{publisher}", publisher or "the publisher")


def notice_text(
    entry: ListedFile, licences: Iterable[LicenseInfo], way: Way, *, files: Sequence[str], at: datetime | None = None,
) -> str:
    """``ATTRIBUTION.txt``: title, the "modified" attribution of each licence of the entry, its terms, the page of the
    link "Source", what EarthX changed and the files. English, like the notice of full entries."""
    lines = [entry.title]
    for licence in licences:
        text = _attribution(licence.attribution_modified or licence.attribution_unmodified, entry.publisher)
        if text:
            lines.append(text)
        lines.append(f"Licence: {licence.name} ({licence.url})")
        if licence.terms is not None:
            lines.append(licence.terms.notice["en"].format(terms_url=licence.terms.url))
    if entry.publisher:
        lines.append(f"Publisher: {entry.publisher}")
    if entry.source_url:
        lines.append(f"Source: {entry.source_url}")
    lines.append(f"Modified: {_MODIFIED[way]}")
    lines.append("Files: " + ", ".join(files))
    if way != "copy":
        lines.append(f"Mask: {AOI_FILENAME} carries the requested area; {MASK_FILENAME} is 1 inside it, 0 outside — "
                     f"{DATA_FILENAME} is not cut to it.")
    lines.append("recipe.json is not included: a listed entry has no recipe (cause: listed_entry).")
    moment = at if at is not None else datetime.now(timezone.utc)
    lines.append("Generated: " + moment.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"))
    return "\n\n".join(lines) + "\n"


def _style(look: RasterLook, style_format: str) -> tuple[str, str] | None:
    renderer = renderer_of(look)
    return None if renderer is None else style_file(style_format, DATA_FILENAME, renderer)


def crop_zip(
    dataset: rasterio.DatasetReader, plan: CropPlan, aoi: BaseGeometry, aoi_geojson: Mapping[str, Any],
    look: RasterLook, entry: ListedFile, licences: Sequence[LicenseInfo], *, way: Way, style_format: str,
) -> bytes:
    """The ZIP of a crop: ``data.tif``, its mask, the AOI, ``BANDS.txt``, the style file and ``ATTRIBUTION.txt``."""
    data, mask = _write_crop(dataset, plan, aoi)
    style = _style(look, style_format)
    files = [DATA_FILENAME, MASK_FILENAME, AOI_FILENAME, BANDS_FILENAME, *([style[0]] if style else []), NOTICE_FILENAME]
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(DATA_FILENAME, data, compress_type=zipfile.ZIP_STORED)
        archive.writestr(MASK_FILENAME, mask)
        archive.writestr(AOI_FILENAME, json.dumps({"type": "Feature", "properties": {}, "geometry": aoi_geojson}))
        archive.writestr(BANDS_FILENAME, bands_text(dataset))
        if style:
            archive.writestr(style[0], style[1])
        archive.writestr(NOTICE_FILENAME, notice_text(entry, licences, way, files=files))
    return buffer.getvalue()


class _Collected(io.RawIOBase):
    """Where a :class:`zipfile.ZipFile` writes, unseekable: what it wrote since the last :meth:`take`."""

    def __init__(self) -> None:
        self._parts: list[bytes] = []
        self._at = 0

    def writable(self) -> bool:
        return True

    def write(self, data: Any) -> int:
        part = bytes(data)
        self._parts.append(part)
        self._at += len(part)
        return len(part)

    def tell(self) -> int:
        return self._at

    def take(self) -> bytes:
        taken, self._parts = b"".join(self._parts), []
        return taken


def copy_zip(
    chunks: Iterable[bytes], size: int, dataset_bands: str, look: RasterLook, entry: ListedFile,
    licences: Sequence[LicenseInfo], *, style_format: str,
) -> Iterator[bytes]:
    """The ZIP of a whole copy, as it is written: ``data.tif`` from ``chunks`` (``size`` bytes, stored as it is), then
    ``BANDS.txt`` (``dataset_bands``, from the copy's own header), the style file and ``ATTRIBUTION.txt``."""
    style = _style(look, style_format)
    files = [DATA_FILENAME, BANDS_FILENAME, *([style[0]] if style else []), NOTICE_FILENAME]
    sink = _Collected()
    with zipfile.ZipFile(sink, "w", zipfile.ZIP_DEFLATED) as archive:
        info = zipfile.ZipInfo(DATA_FILENAME, date_time=datetime.now(timezone.utc).timetuple()[:6])
        info.compress_type = zipfile.ZIP_STORED
        with archive.open(info, "w", force_zip64=size >= zipfile.ZIP64_LIMIT) as member:
            for chunk in chunks:
                member.write(chunk)
                yield sink.take()
        archive.writestr(BANDS_FILENAME, dataset_bands)
        if style:
            archive.writestr(style[0], style[1])
        archive.writestr(NOTICE_FILENAME, notice_text(entry, licences, "copy", files=files))
    yield sink.take()
