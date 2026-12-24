"""The crop and the whole copy of a listed raster block (A27; plan ``a27-download-gelisteter-raster.md`` §4).

Synthetic files only: a north-up GeoTIFF in a projected CRS with scale, offset, unit, a band name and nodata, and one with
a colour table. The crop must be a plain copy of the file's pixels on the file's own grid.
"""

from __future__ import annotations

import io
import zipfile
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pytest
import rasterio
from rasterio.io import MemoryFile
from rasterio.transform import Affine, from_origin
from rasterio.warp import transform_bounds
from shapely.geometry import box, mapping

from earthx.access.download import NOTICE_FILENAME
from earthx.access.listed_raster_download import (
    BANDS_FILENAME,
    DATA_FILENAME,
    MASK_FILENAME,
    AoiOutsideFile,
    GridRefused,
    copy_zip,
    crop_zip,
    grid_refusal,
    notice_text,
    plan_crop,
    renderer_of,
    rotation_degrees,
)
from earthx.access.qgis_style import Gray, Paletted, Rgb
from earthx.catalog.listed_raster import ListedFile, RasterLook
from earthx.catalog.registry import LicenseInfo, LicenseTier

CRS = "EPSG:2056"
ORIGIN = (2_600_000.0, 1_200_000.0)
PIXEL = 10.0
SIZE = 300
LOOK = RasterLook(mode="direct", format="cog", bands=1, data_type="int16", nodata=-9999.0, scale=0.1, offset=5.0,
                  unit="m", look="grey", rescale=(10.0, 90.0), colormap=None, classes=None)
DL_DE_BY = LicenseInfo(
    spdx_id=None, name="Datenlizenz Deutschland – Namensnennung – Version 2.0", url="https://www.govdata.de/dl-de/by-2-0",
    commercial_use=True, distribution=True, derivatives=True, share_alike=False, attribution_required=True,
    tier=LicenseTier.CATALOG,
    attribution_modified="{publisher}, Datenlizenz Deutschland – Namensnennung – Version 2.0 (modified)",
    attribution_unmodified="{publisher}, Datenlizenz Deutschland – Namensnennung – Version 2.0", terms=None,
)
ENTRY = ListedFile(title="Höhenmodell", publisher="Landesamt Beispiel", license_ref="dl-de-by-2.0",
                   source_url="https://portal.example.org/dataset/hoehen", source_bytes=180_000)


@pytest.fixture
def source(tmp_path: Path) -> Path:
    values = (np.arange(SIZE * SIZE, dtype="int16").reshape(1, SIZE, SIZE) % 1000).astype("int16")
    values[0, :40, :40] = -9999
    path = tmp_path / "source.tif"
    with rasterio.open(path, "w", driver="GTiff", height=SIZE, width=SIZE, count=1, dtype="int16", crs=CRS,
                       transform=from_origin(*ORIGIN, PIXEL, PIXEL), nodata=-9999, tiled=True, blockxsize=256,
                       blockysize=256) as out:
        out.write(values)
        out.scales, out.offsets, out.units = (0.1,), (5.0,), ("m",)
        out.set_band_description(1, "height")
    return path


def _aoi(left: float, bottom: float, right: float, top: float):  # noqa: ANN202
    """A box given in the file's CRS, as the WGS84 AOI a browser sends."""
    return box(*transform_bounds(CRS, "EPSG:4326", left, bottom, right, top))


def _zip(data: bytes) -> zipfile.ZipFile:
    return zipfile.ZipFile(io.BytesIO(data))


def test_a_crop_copies_the_pixels_of_the_file_on_its_own_grid(source: Path) -> None:
    aoi = _aoi(ORIGIN[0] + 1005, ORIGIN[1] - 2003, ORIGIN[0] + 2004, ORIGIN[1] - 1002)
    with rasterio.open(source) as dataset:
        plan = plan_crop(dataset, aoi)
        archive = _zip(crop_zip(dataset, plan, aoi, mapping(aoi), LOOK, ENTRY, [DL_DE_BY], way="crop_source",
                                style_format="qml"))
        expected = dataset.read(window=plan.window)
    with MemoryFile(archive.read(DATA_FILENAME)) as memory, memory.open() as crop:
        assert crop.crs.to_string() == CRS and crop.dtypes[0] == "int16" and crop.nodata == -9999
        assert crop.transform.a == PIXEL and crop.transform.e == -PIXEL
        assert (crop.transform.c - ORIGIN[0]) % PIXEL == 0 and (ORIGIN[1] - crop.transform.f) % PIXEL == 0
        assert np.array_equal(crop.read(), expected), "a crop is a copy of the source pixels, nothing resampled"
        assert crop.scales == (0.1,) and crop.offsets == (5.0,) and crop.units == ("m",)
        assert crop.descriptions == ("height",)
        assert crop.tags(ns="IMAGE_STRUCTURE").get("LAYOUT") == "COG", "the data file is a COG"
    assert set(archive.namelist()) == {DATA_FILENAME, MASK_FILENAME, "aoi.geojson", BANDS_FILENAME, "data.qml",
                                       NOTICE_FILENAME}
    with MemoryFile(archive.read(MASK_FILENAME)) as memory, memory.open() as mask:
        assert mask.shape == (int(plan.window.height), int(plan.window.width))
        assert set(np.unique(mask.read(1))) <= {0, 1} and mask.read(1).any()
    bands = archive.read(BANDS_FILENAME).decode()
    assert "Band 1: height; data type int16; nodata -9999; scale 0.1; offset 5; unit m" in bands


def test_the_window_is_clipped_to_the_file_and_weighs_data_and_mask(source: Path) -> None:
    aoi = _aoi(ORIGIN[0] - 5000, ORIGIN[1] - 500, ORIGIN[0] + 500, ORIGIN[1] + 5000)
    with rasterio.open(source) as dataset:
        plan = plan_crop(dataset, aoi)
    assert plan.window.col_off == 0 and plan.window.row_off == 0
    assert 50 <= plan.window.width <= 52 and 50 <= plan.window.height <= 52
    pixels = plan.window.width * plan.window.height
    assert plan.raw_bytes == pixels * 2 + pixels


def test_an_aoi_beside_the_file_or_over_nodata_alone_is_refused(source: Path) -> None:
    beside = _aoi(ORIGIN[0] - 9000, ORIGIN[1] - 9000, ORIGIN[0] - 5000, ORIGIN[1] - 5000)
    nodata = _aoi(ORIGIN[0] + 20, ORIGIN[1] - 300, ORIGIN[0] + 300, ORIGIN[1] - 20)
    with rasterio.open(source) as dataset:
        with pytest.raises(AoiOutsideFile):
            plan_crop(dataset, beside)
        plan = plan_crop(dataset, nodata)
        with pytest.raises(AoiOutsideFile):
            crop_zip(dataset, plan, nodata, mapping(nodata), LOOK, ENTRY, [DL_DE_BY], way="crop_source",
                     style_format="none")


def _file(tmp_path: Path, transform: Affine, crs: str | None = CRS, size: int = 200) -> Path:
    path = tmp_path / "grid.tif"
    with rasterio.open(path, "w", driver="GTiff", height=size, width=size, count=1, dtype="uint8", crs=crs,
                       transform=transform) as out:
        out.write(np.ones((1, size, size), dtype="uint8"))
    return path


@pytest.mark.parametrize(("transform", "crs", "code"), [
    (Affine(PIXEL, 1.0, ORIGIN[0], 1.0, -PIXEL, ORIGIN[1]), CRS, "rotated"),
    (Affine(PIXEL, 0.0, ORIGIN[0], 0.0, PIXEL, ORIGIN[1] - 2000), CRS, "south_up"),
    (Affine(PIXEL, 0.0, ORIGIN[0], 0.0, -PIXEL, ORIGIN[1]), None, "no_crs"),
])
def test_a_grid_that_needs_a_warp_is_refused_with_its_code(
    tmp_path: Path, transform: Affine, crs: str | None, code: str
) -> None:
    with rasterio.open(_file(tmp_path, transform, crs)) as dataset, pytest.raises(GridRefused) as refused:
        plan_crop(dataset, _aoi(ORIGIN[0], ORIGIN[1] - 100, ORIGIN[0] + 100, ORIGIN[1]))
    assert refused.value.code == code


def test_rests_of_a_full_matrix_in_the_rotation_terms_count_as_north_up(tmp_path: Path) -> None:
    """A27 E1: a place written as ``ModelTransformationTag`` carries rests such as 1e-13 where 0 belongs."""
    transform = Affine(PIXEL, 1e-13, ORIGIN[0], -2e-13, -PIXEL, ORIGIN[1])
    aoi = _aoi(ORIGIN[0] + 105, ORIGIN[1] - 503, ORIGIN[0] + 504, ORIGIN[1] - 102)
    with rasterio.open(_file(tmp_path, transform)) as dataset:
        plan = plan_crop(dataset, aoi)
        archive = _zip(crop_zip(dataset, plan, aoi, mapping(aoi), LOOK, ENTRY, [DL_DE_BY], way="crop_copy",
                                style_format="none"))
    assert plan.transform.b == 0.0 and plan.transform.d == 0.0
    assert (plan.window.col_off, plan.window.row_off) == (10, 10)
    with MemoryFile(archive.read(DATA_FILENAME)) as memory, memory.open() as crop:
        assert crop.transform == plan.transform and crop.read().all()


def test_a_colour_table_stays_with_the_crop(tmp_path: Path) -> None:
    path = tmp_path / "classes.tif"
    with rasterio.open(path, "w", driver="GTiff", height=64, width=64, count=1, dtype="uint8", crs=CRS,
                       transform=from_origin(*ORIGIN, PIXEL, PIXEL)) as out:
        out.write((np.arange(64 * 64).reshape(1, 64, 64) % 3).astype("uint8"))
        out.write_colormap(1, {0: (255, 0, 0, 255), 1: (0, 255, 0, 255), 2: (0, 0, 255, 255)})
    aoi = _aoi(ORIGIN[0] + 50, ORIGIN[1] - 300, ORIGIN[0] + 300, ORIGIN[1] - 50)
    look = RasterLook(mode="convert", format="geotiff", bands=1, data_type="uint8", nodata=None, scale=None,
                      offset=None, unit=None, look="colormap", rescale=None,
                      colormap={0: (255, 0, 0, 255), 1: (0, 255, 0, 255), 2: (0, 0, 255, 255)}, classes=None)
    with rasterio.open(path) as dataset:
        plan = plan_crop(dataset, aoi)
        archive = _zip(crop_zip(dataset, plan, aoi, mapping(aoi), look, ENTRY, [DL_DE_BY], way="crop_copy",
                                style_format="sld"))
    with MemoryFile(archive.read(DATA_FILENAME)) as memory, memory.open() as crop:
        assert crop.colormap(1)[2] == (0, 0, 255, 255)
    assert "data.sld" in archive.namelist()


def test_the_notice_says_modified_names_the_publisher_and_the_page_never_the_file() -> None:
    at = datetime(2026, 12, 23, 12, tzinfo=timezone.utc)
    text = notice_text(ENTRY, [DL_DE_BY], "crop_source", files=[DATA_FILENAME], at=at)
    assert "Landesamt Beispiel, Datenlizenz Deutschland – Namensnennung – Version 2.0 (modified)" in text
    assert "{publisher}" not in text
    assert "Source: https://portal.example.org/dataset/hoehen" in text
    assert "Cropped to the AOI from the publisher's file" in text
    assert "cause: listed_entry" in text and "Generated: 2026-12-23T12:00:00Z" in text
    copy = notice_text(ENTRY, [DL_DE_BY], "copy", files=[DATA_FILENAME], at=at)
    assert "Converted to a Cloud Optimized GeoTIFF" in copy and "Mask:" not in copy


def test_a_licence_without_a_modified_text_falls_back_and_braces_stay_text() -> None:
    plain = replace(DL_DE_BY, attribution_modified=None, attribution_unmodified="© {publisher} {year}")
    text = notice_text(ListedFile("T", None, "x", None, None), [plain], "copy", files=[DATA_FILENAME])
    assert "© the publisher {year}" in text and "Source:" not in text


def test_the_style_follows_the_look_of_the_block() -> None:
    assert renderer_of(LOOK) == Gray(1, 10.0, 90.0)
    assert isinstance(renderer_of(replace(LOOK, look="rgb", bands=3)), Rgb)
    classes = renderer_of(replace(LOOK, look="classes", classes=(1, 4)))
    assert isinstance(classes, Paletted) and [row.value for row in classes.classes] == [1, 4]
    assert renderer_of(replace(LOOK, rescale=None)) is None


def test_the_whole_copy_streams_into_a_zip_byte_for_byte(source: Path) -> None:
    data = source.read_bytes()
    chunks = [data[i:i + 4096] for i in range(0, len(data), 4096)]
    parts = list(copy_zip(iter(chunks), len(data), "bands\n", LOOK, ENTRY, [DL_DE_BY], style_format="qml"))
    assert len(parts) > 2, "written as it is read, not held whole"
    archive = _zip(b"".join(parts))
    assert archive.testzip() is None
    assert archive.read(DATA_FILENAME) == data
    assert archive.getinfo(DATA_FILENAME).compress_type == zipfile.ZIP_STORED
    assert set(archive.namelist()) == {DATA_FILENAME, BANDS_FILENAME, "data.qml", NOTICE_FILENAME}
    assert "(modified)" in archive.read(NOTICE_FILENAME).decode()


def test_a_mask_band_of_the_file_stays_with_the_crop(tmp_path: Path) -> None:
    path = tmp_path / "masked.tif"
    with rasterio.Env(GDAL_TIFF_INTERNAL_MASK=True), rasterio.open(
        path, "w", driver="GTiff", height=64, width=64, count=1, dtype="uint8", crs=CRS,
        transform=from_origin(*ORIGIN, PIXEL, PIXEL), tiled=True, blockxsize=32, blockysize=32,
    ) as out:
        out.write(np.full((1, 64, 64), 7, dtype="uint8"))
        valid = np.full((64, 64), 255, dtype="uint8")
        valid[:, :32] = 0
        out.write_mask(valid)
    aoi = _aoi(ORIGIN[0] + 100, ORIGIN[1] - 600, ORIGIN[0] + 600, ORIGIN[1] - 100)
    with rasterio.open(path) as dataset:
        plan = plan_crop(dataset, aoi)
        archive = _zip(crop_zip(dataset, plan, aoi, mapping(aoi), LOOK, ENTRY, [DL_DE_BY], way="crop_source",
                                style_format="none"))
        column = int(plan.window.col_off)
    with MemoryFile(archive.read(DATA_FILENAME)) as memory, memory.open() as crop:
        mask = crop.dataset_mask()
        assert (mask[:, : 32 - column] == 0).all() and (mask[:, 32 - column:] == 255).all()


@pytest.mark.parametrize(("transform", "degrees"), [
    (Affine(PIXEL, 0.0, ORIGIN[0], 0.0, -PIXEL, ORIGIN[1]), 0),
    (Affine(PIXEL, 0.0, ORIGIN[0], 0.0, PIXEL, ORIGIN[1]), 0),
    (Affine(PIXEL, 1e-13, ORIGIN[0], -2e-13, -PIXEL, ORIGIN[1]), 0),
    (Affine.translation(*ORIGIN) @ Affine.rotation(12.4) @ Affine.scale(PIXEL, -PIXEL), 12),
    (Affine.translation(*ORIGIN) @ Affine.rotation(-30.6) @ Affine.scale(PIXEL, -PIXEL), 329),
    (Affine(-PIXEL, 0.0, ORIGIN[0], 0.0, PIXEL, ORIGIN[1]), 180),
])
def test_the_angle_of_a_grid_in_whole_degrees(transform: Affine, degrees: int) -> None:
    assert rotation_degrees(transform) == degrees


def test_the_offer_reads_the_refusal_of_a_grid_and_none_for_a_north_up_one(tmp_path: Path) -> None:
    rotated = Affine.translation(*ORIGIN) @ Affine.rotation(12.4) @ Affine.scale(PIXEL, -PIXEL)
    with rasterio.open(_file(tmp_path, rotated)) as dataset:
        assert grid_refusal(dataset) == "rotated"
    with rasterio.open(_file(tmp_path, Affine(PIXEL, 0.0, ORIGIN[0], 0.0, -PIXEL, ORIGIN[1]))) as dataset:
        assert grid_refusal(dataset) is None
