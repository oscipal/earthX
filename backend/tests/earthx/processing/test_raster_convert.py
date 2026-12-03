"""The core of a raster copy or direct read (A14 §4, §5.4, §7.1; docs/plans/anzeige/a14-raster-dateien.md).

Every file is synthetic, written by the test under ``tmp_path``; the download and the read in place are faked, so that no
address is ever opened (adr/0002). The address of the job is a recognisable one: it must appear nowhere in what the core
logs or leaves.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import rasterio
from rasterio.errors import RasterioIOError
from rasterio.transform import from_origin

from earthx.catalog.display_tiles import Tile
from earthx.processing import raster_convert
from earthx.processing.raster_convert import (
    DATA_NAME,
    LOOK_NAME,
    RESULT_NAME,
    RasterFailed,
    RasterLimits,
    gateway_fetch,
    gateway_open,
    run_convert,
)
from earthx.readers.cog import AssetPath
from earthx.readers.vector_source import SourceFailed

URL = "https://secret-host.example.org/very/secret-name.tif"
CRS = "EPSG:32632"
TRANSFORM = from_origin(500000, 5500000, 10, 10)
SIZE = (1500, 1800)


def _surface(count: int = 1, shape: tuple[int, int] = SIZE) -> np.ndarray:
    rows, cols = np.mgrid[0 : shape[0], 0 : shape[1]]
    base = np.sin(cols / 200) + np.cos(rows / 150) + 2.0
    return np.stack([base * (band + 1) for band in range(count)])


def _write(path: Path, array: np.ndarray, *, crs: str | None = CRS, driver: str = "GTiff", **options: Any) -> Path:
    """``crs`` EPSG:4326 puts the raster at 8° east, 50° north in pixels of 0.001°, any other one in the UTM grid."""
    placed = from_origin(8, 50, 0.001, 0.001) if crs == "EPSG:4326" else TRANSFORM
    with rasterio.open(
        path, "w", driver=driver, height=array.shape[1], width=array.shape[2], count=array.shape[0],
        dtype=array.dtype, crs=crs, transform=placed if crs else None, **options,
    ) as out:
        out.write(array)
    return path


def _job(workdir: Path, **changes: Any) -> Path:
    workdir.mkdir(parents=True, exist_ok=True)
    job = {"dataset_id": "entry-a", "source": URL, "mode": "convert", "format": "geotiff", "max_bytes": 2 * 1024**3,
           "room_limited": False, **changes}
    (workdir / "job.json").write_text(json.dumps(job))
    return workdir


def _fetching(source: Path, *, sidecars: tuple[Path, ...] = ()) -> Callable[[str, Path, int], tuple[int, str]]:
    def fetch(url: str, target: Path, max_bytes: int) -> tuple[int, str]:
        assert url == URL
        target.write_bytes(source.read_bytes())
        for sidecar in sidecars:
            (target.parent / f"{target.name}{sidecar.suffix}").write_bytes(sidecar.read_bytes())
        return target.stat().st_size, "image/tiff"

    return fetch


def _nothing_remote(url: str) -> Any:
    raise AssertionError("a copy reads nothing in place")


def _convert(tmp_path: Path, source: Path, **kwargs: Any) -> tuple[dict[str, Any], Path]:
    workdir = _job(tmp_path / "work", **kwargs.pop("job", {}))
    result = run_convert(workdir, fetch=kwargs.pop("fetch", _fetching(source)), open_remote=_nothing_remote, **kwargs)
    return result, workdir


def _tags(path: Path) -> dict[str, str]:
    with rasterio.open(path) as copy:
        return copy.tags(ns="IMAGE_STRUCTURE")


def _fails(tmp_path: Path, source: Path, **kwargs: Any) -> RasterFailed:
    with pytest.raises(RasterFailed) as raised:
        _convert(tmp_path, source, **kwargs)
    return raised.value


def _satisfies_migration_050(result: dict[str, Any]) -> None:
    """The CHECKs of ``earthx_display_raster`` that the values of a passed result must meet."""
    raster = result["raster"]
    assert raster["mode"] in ("direct", "convert")
    assert re.match(r"^[a-z0-9_]{2,32}$", raster["format"])
    assert 1 <= raster["bands"] <= 16
    assert re.match(r"^[a-z0-9]{2,16}$", raster["data_type"])
    assert raster["look"] in ("colormap", "rgb", "classes", "grey")
    assert (raster["rescale_min"] is None) == (raster["rescale_max"] is None)
    if raster["rescale_min"] is not None:
        assert raster["rescale_min"] <= raster["rescale_max"]
    if raster["look"] == "grey":
        assert raster["rescale_min"] is not None
    assert raster["unit"] is None or 0 < len(raster["unit"]) <= 64
    west, south, east, north = result["bounds"]
    assert -180 <= west <= 180 and -180 <= east <= 180 and -90 <= south <= north <= 90
    assert 0 <= result["min_zoom"] <= result["max_zoom"] <= 24
    assert (result["outcome"] == "passed") == (result["check_reason"] == "ok")
    assert (result["deep_outcome"] is None) == (result["deep_reason"] is None)
    if result["deep_outcome"] is not None:
        assert (result["deep_outcome"] == "passed") == (result["deep_reason"] == "ok")
    assert re.match(r"^[a-z0-9_]{2,40}$", result["check_reason"])


# --- the copy --------------------------------------------------------------------------------------------------------


def test_a_strip_geotiff_becomes_a_lossless_cog_with_explicit_options(tmp_path: Path) -> None:
    array = (_surface() * 1000).astype("uint16")
    source = _write(tmp_path / "in.tif", array, tiled=False)
    with rasterio.open(source) as check:
        assert check.block_shapes[0][1] == SIZE[1], "the source is in strips"
    result, workdir = _convert(tmp_path, source)
    copy = workdir / DATA_NAME
    assert result["outcome"] == "passed" and result["deep_outcome"] == "passed"
    tags = _tags(copy)
    assert tags["LAYOUT"] == "COG" and tags["COMPRESSION"] == "DEFLATE" and tags["PREDICTOR"] == "2"
    assert tags["OVERVIEW_RESAMPLING"] == "AVERAGE"
    with rasterio.open(copy) as out, rasterio.open(source) as original:
        assert out.block_shapes == [(512, 512)] and out.overviews(1)
        assert np.array_equal(out.read(), array)
        assert out.dtypes == original.dtypes and out.crs == original.crs and out.transform == original.transform
    assert not (workdir / "source").exists(), "the source goes once the copy is written"
    assert sorted(path.name for path in workdir.iterdir()) == ["data.tif", "job.json", "look.json", "result.json"]


def test_floats_get_predictor_three_and_keep_nodata_and_scaling(tmp_path: Path) -> None:
    array = _surface().astype("float32")
    array[0, :200, :] = -9999.0
    source = _write(tmp_path / "in.tif", array, nodata=-9999.0)
    with rasterio.open(source, "r+") as out:
        out.scales, out.offsets, out.units = (0.5,), (10.0,), ("m",)
    result, workdir = _convert(tmp_path, source)
    assert _tags(workdir / DATA_NAME)["PREDICTOR"] == "3"
    with rasterio.open(workdir / DATA_NAME) as out:
        assert out.nodata == -9999.0 and out.scales == (0.5,) and out.offsets == (10.0,) and out.units == ("m",)
        assert np.array_equal(out.read(), array)
    raster = result["raster"]
    assert (raster["nodata"], raster["value_scale"], raster["value_offset"], raster["unit"]) == (-9999.0, 0.5, 10.0, "m")
    # The stretch is in physical values, from the valid ones only (the nodata band of the top is no value).
    valid = array[array != -9999.0] * 0.5 + 10.0
    assert raster["look"] == "grey"
    assert raster["rescale_min"] == pytest.approx(np.percentile(valid, 2), rel=0.02)
    assert raster["rescale_max"] == pytest.approx(np.percentile(valid, 98), rel=0.02)
    _satisfies_migration_050(result)


@pytest.mark.parametrize("dtype", ["int16", "int32", "uint8", "float64"])
def test_other_data_types_come_back_unchanged(tmp_path: Path, dtype: str) -> None:
    array = (_surface(shape=(700, 900)) * 20).astype(dtype)
    source = _write(tmp_path / "in.tif", array)
    result, workdir = _convert(tmp_path, source)
    with rasterio.open(workdir / DATA_NAME) as out:
        assert out.dtypes == (dtype,) and np.array_equal(out.read(), array)
    assert result["raster"]["data_type"] == dtype


def test_a_nan_nodata_is_no_number_in_the_result(tmp_path: Path) -> None:
    array = _surface().astype("float32")
    array[0, :300, :] = np.nan
    source = _write(tmp_path / "in.tif", array, nodata=float("nan"))
    result, workdir = _convert(tmp_path, source)
    assert result["raster"]["nodata"] is None and result["outcome"] == "passed"
    json.loads((workdir / RESULT_NAME).read_text())  # strict JSON: no NaN written


def test_values_the_file_masks_are_not_valid_values(tmp_path: Path) -> None:
    array = (_surface() * 100).astype("uint16")
    source = _write(tmp_path / "in.tif", array)
    with rasterio.open(source, "r+") as out:
        out.write_mask(np.zeros(SIZE, dtype="uint8"))
    result, _ = _convert(tmp_path, source)
    assert (result["outcome"], result["check_reason"]) == ("failed", "empty")


# --- the look --------------------------------------------------------------------------------------------------------


def test_a_colour_table_is_kept_with_mode_overviews(tmp_path: Path) -> None:
    array = np.random.default_rng(1).integers(0, 4, (1, *SIZE)).astype("uint8")
    source = _write(tmp_path / "in.tif", array, nodata=255)
    table = {0: (0, 0, 0, 255), 1: (255, 0, 0, 255), 2: (0, 255, 0, 255), 3: (0, 0, 255, 255)}
    with rasterio.open(source, "r+") as out:
        out.write_colormap(1, table)
    result, workdir = _convert(tmp_path, source)
    assert result["raster"]["look"] == "colormap" and result["outcome"] == "passed"
    assert result["look_data"]["colormap"]["2"] == [0, 255, 0, 255] and result["look_data"]["classes"] is None
    assert _tags(workdir / DATA_NAME)["OVERVIEW_RESAMPLING"] == "MODE"
    with rasterio.open(workdir / DATA_NAME) as out:
        assert out.colormap(1)[3] == (0, 0, 255, 255) and np.array_equal(out.read(), array)
    assert json.loads((workdir / LOOK_NAME).read_text())["colormap"]["1"] == [255, 0, 0, 255]
    _satisfies_migration_050(result)


def test_a_colour_table_with_one_class_is_no_monochrome_fault(tmp_path: Path) -> None:
    array = np.full((1, *SIZE), 7, dtype="uint8")
    array[0, :, :400] = 255
    source = _write(tmp_path / "in.tif", array, nodata=255)
    with rasterio.open(source, "r+") as out:
        out.write_colormap(1, {7: (10, 20, 30, 255)})
    result, _ = _convert(tmp_path, source)
    assert (result["outcome"], result["raster"]["look"]) == ("passed", "colormap")


def test_three_uint8_bands_are_a_photo_without_stretch(tmp_path: Path) -> None:
    array = np.concatenate([(_surface() * 40).astype("uint8")] * 3)
    array[1] = 255 - array[1]
    source = _write(tmp_path / "in.tif", array)
    result, workdir = _convert(tmp_path, source)
    raster = result["raster"]
    assert (raster["look"], raster["bands"], raster["rescale_min"]) == ("rgb", 3, None)
    assert _tags(workdir / DATA_NAME)["OVERVIEW_RESAMPLING"] == "AVERAGE", "a photo is averaged band by band"
    with rasterio.open(workdir / DATA_NAME) as out:
        assert np.array_equal(out.read(), array)


def test_an_integer_band_of_few_values_is_a_class_raster(tmp_path: Path) -> None:
    classes = np.array([11, 12, 21, 40, 200], dtype="uint8")
    rows, cols = np.mgrid[0 : SIZE[0], 0 : SIZE[1]]
    array = classes[((rows // 100) + (cols // 150)) % len(classes)][None]
    source = _write(tmp_path / "in.tif", array)
    result, workdir = _convert(tmp_path, source)
    assert result["raster"]["look"] == "classes" and result["raster"]["rescale_min"] is None
    assert result["look_data"]["classes"] == [11, 12, 21, 40, 200]
    assert _tags(workdir / DATA_NAME)["OVERVIEW_RESAMPLING"] == "MODE"
    assert json.loads((workdir / LOOK_NAME).read_text())["classes"] == [11, 12, 21, 40, 200]


def test_an_integer_band_of_many_values_is_grey(tmp_path: Path) -> None:
    source = _write(tmp_path / "in.tif", (_surface() * 1000).astype("int16"))
    result, workdir = _convert(tmp_path, source)
    assert result["raster"]["look"] == "grey" and result["look_data"] == {"colormap": None, "classes": None}
    assert _tags(workdir / DATA_NAME)["OVERVIEW_RESAMPLING"] == "AVERAGE"


def test_two_bands_show_the_first_as_grey(tmp_path: Path) -> None:
    result, _ = _convert(tmp_path, _write(tmp_path / "in.tif", (_surface(2) * 1000).astype("uint16")))
    assert (result["raster"]["look"], result["raster"]["bands"]) == ("grey", 2)
    _satisfies_migration_050(result)


def test_the_stretch_of_a_raster_with_no_spread_in_the_overview_is_not_empty(tmp_path: Path) -> None:
    """A float raster with one valid region and nodata around: the percentiles come from the valid values only."""
    array = np.full((1, *SIZE), np.nan, dtype="float32")
    array[0, 300:1200, 400:1500] = _surface()[0, 300:1200, 400:1500]
    result, _ = _convert(tmp_path, _write(tmp_path / "in.tif", array))
    assert result["outcome"] == "passed" and 0 < result["raster"]["rescale_min"] < result["raster"]["rescale_max"]


# --- other formats ---------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(("driver", "name", "label"), [("JP2OpenJPEG", "in.jp2", "jpeg2000"), ("HFA", "in.img", "img")])
def test_jpeg2000_and_erdas_imagine_are_copied(tmp_path: Path, driver: str, name: str, label: str) -> None:
    array = (_surface(shape=(600, 700)) * 40).astype("uint8")
    source = _write(tmp_path / name, array, driver=driver)
    result, workdir = _convert(tmp_path, source, job={"format": label})
    assert result["outcome"] == "passed" and result["raster"]["format"] == label
    with rasterio.open(workdir / DATA_NAME) as out, rasterio.open(source) as original:
        assert np.array_equal(out.read(), original.read()), "the values the source decodes to"


def test_an_ascii_grid_with_its_projection_is_copied(tmp_path: Path) -> None:
    source = _write(tmp_path / "in.asc", (_surface(shape=(500, 600)) * 40).astype("int32"), driver="AAIGrid", crs="EPSG:4326")
    sidecar = tmp_path / "in.prj"
    assert sidecar.exists()
    result, workdir = _convert(tmp_path, source, fetch=_fetching(source, sidecars=(sidecar,)),
                               job={"format": "asciigrid"})
    assert result["outcome"] == "passed"
    assert sorted(path.name for path in workdir.iterdir()) == ["data.tif", "job.json", "look.json", "result.json"]


def test_an_ascii_grid_without_a_projection_has_no_crs(tmp_path: Path) -> None:
    source = _write(tmp_path / "in.asc", (_surface(shape=(500, 600)) * 40).astype("int32"), driver="AAIGrid", crs="EPSG:4326")
    assert _fails(tmp_path, source).code == "crs_unknown"


def test_a_sidecar_that_points_outside_the_work_directory_is_refused(tmp_path: Path) -> None:
    source = _write(tmp_path / "in.asc", (_surface(shape=(500, 600)) * 40).astype("int32"), driver="AAIGrid", crs="EPSG:4326")
    elsewhere = tmp_path / "elsewhere.prj"
    elsewhere.write_bytes((tmp_path / "in.prj").read_bytes())

    def fetch(url: str, target: Path, max_bytes: int) -> tuple[int, None]:
        target.write_bytes(source.read_bytes())
        (target.parent / "source.prj").symlink_to(elsewhere)
        return target.stat().st_size, None

    failed = _fails(tmp_path, source, fetch=fetch)
    assert (failed.code, failed.detail) == ("format_unknown", ("files:outside",))


# --- what is refused -------------------------------------------------------------------------------------------------


def test_a_tiff_without_a_crs_is_crs_unknown(tmp_path: Path) -> None:
    source = _write(tmp_path / "in.tif", (_surface() * 100).astype("uint16"), crs=None)
    assert _fails(tmp_path, source).code == "crs_unknown"


def test_a_crs_that_does_not_transform_is_crs_unknown(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(*args: Any, **kwargs: Any) -> Any:
        raise rasterio.errors.CRSError("no transformation")

    monkeypatch.setattr(raster_convert, "transform_bounds", broken)
    assert _fails(tmp_path, _write(tmp_path / "in.tif", (_surface() * 100).astype("uint16"))).code == "crs_unknown"


def test_seventeen_bands_are_too_many(tmp_path: Path) -> None:
    source = _write(tmp_path / "in.tif", (_surface(17, (300, 300)) * 10).astype("uint16"))
    failed = _fails(tmp_path, source)
    assert (failed.code, failed.detail) == ("too_many_bands", ("bands:17",))
    assert not (tmp_path / "work" / DATA_NAME).exists()


def test_sixteen_bands_are_taken(tmp_path: Path) -> None:
    result, _ = _convert(tmp_path, _write(tmp_path / "in.tif", (_surface(16, (300, 300)) * 10).astype("uint16")))
    assert result["raster"]["bands"] == 16


def test_more_pixels_than_the_limit_are_too_large(tmp_path: Path) -> None:
    source = _write(tmp_path / "in.tif", (_surface() * 100).astype("uint16"))
    failed = _fails(tmp_path, source, limits=RasterLimits(max_pixels_per_band=1000))
    assert (failed.code, failed.detail) == ("too_large", ("pixels",))


def test_complex_values_are_not_decoded(tmp_path: Path) -> None:
    source = _write(tmp_path / "in.tif", _surface(shape=(300, 300)).astype("complex64"))
    assert _fails(tmp_path, source).code == "undecodable"


def test_a_vrt_behind_a_tif_name_is_not_opened(tmp_path: Path) -> None:
    secret = _write(tmp_path / "other.tif", (_surface() * 100).astype("uint16"))
    vrt = tmp_path / "in.tif"
    vrt.write_text(
        '<VRTDataset rasterXSize="10" rasterYSize="10"><VRTRasterBand dataType="Byte" band="1"><SimpleSource>'
        f'<SourceFilename relativeToVRT="0">{secret}</SourceFilename><SourceBand>1</SourceBand></SimpleSource>'
        "</VRTRasterBand></VRTDataset>"
    )
    failed = _fails(tmp_path, vrt)
    assert (failed.code, failed.detail) == ("format_unknown", ("head:xml",))
    assert not (tmp_path / "work" / DATA_NAME).exists()


@pytest.mark.parametrize(
    ("content", "kind"),
    [(b"<html><body>no</body></html>", "html"), (b"%PDF-1.7 ...", "pdf"), (b"", "empty"), (b"\x89PNG\r\n\x1a\n\x00", "binary")],
)
def test_other_content_is_format_unknown_with_the_kind_of_its_head(tmp_path: Path, content: bytes, kind: str) -> None:
    source = tmp_path / "in.bin"
    source.write_bytes(content)
    failed = _fails(tmp_path, source)
    assert (failed.code, failed.detail) == ("format_unknown", (f"head:{kind}",))


def test_a_cut_off_tiff_is_undecodable(tmp_path: Path) -> None:
    source = _write(tmp_path / "in.tif", (_surface() * 100).astype("uint16"), tiled=True)
    cut = tmp_path / "cut.tif"
    cut.write_bytes(source.read_bytes()[:3000])
    assert _fails(tmp_path, cut).code == "undecodable"


def test_a_tiff_whose_tiles_are_cut_off_fails_without_a_trace_of_the_source(tmp_path: Path) -> None:
    source = _write(tmp_path / "in.tif", np.random.default_rng(3).integers(0, 60000, (1, *SIZE)).astype("uint16"), tiled=True)
    cut = tmp_path / "cut.tif"
    cut.write_bytes(source.read_bytes()[: source.stat().st_size // 2])
    failed = _fails(tmp_path, cut)
    assert failed.code == "undecodable"
    assert not (tmp_path / "work" / DATA_NAME).exists() and not (tmp_path / "work" / "result.json").exists()


@pytest.mark.parametrize("change", [{"mode": "mirror"}, {"source": "http://x.example.org/a.tif"}, {"max_bytes": 0},
                                    {"format": "Not A Format"}, {"dataset_id": ""}])
def test_a_job_that_names_nothing_usable_is_refused(tmp_path: Path, change: dict[str, Any]) -> None:
    workdir = _job(tmp_path / "work", **change)
    with pytest.raises(RasterFailed) as raised:
        run_convert(workdir, fetch=_fetching(tmp_path / "x"), open_remote=_nothing_remote)
    assert raised.value.code == "job_invalid"


def test_a_missing_or_broken_job_file_is_refused(tmp_path: Path) -> None:
    (tmp_path / "work").mkdir()
    with pytest.raises(RasterFailed, match="job_invalid"):
        run_convert(tmp_path / "work", fetch=_fetching(tmp_path / "x"), open_remote=_nothing_remote)
    (tmp_path / "work" / "job.json").write_text("{not json")
    with pytest.raises(RasterFailed, match="job_invalid"):
        run_convert(tmp_path / "work", fetch=_fetching(tmp_path / "x"), open_remote=_nothing_remote)


def test_the_time_limit_ends_the_run(tmp_path: Path) -> None:
    source = _write(tmp_path / "in.tif", (_surface() * 100).astype("uint16"))
    assert _fails(tmp_path, source, limits=RasterLimits(seconds=-1.0)).code == "time_limit"


# --- the download ----------------------------------------------------------------------------------------------------


def test_the_download_gets_the_least_of_two_gigabytes_and_the_room(tmp_path: Path) -> None:
    asked: list[int] = []
    source = _write(tmp_path / "in.tif", (_surface() * 100).astype("uint16"))

    def fetch(url: str, target: Path, max_bytes: int) -> int:
        asked.append(max_bytes)
        target.write_bytes(source.read_bytes())
        return target.stat().st_size

    _convert(tmp_path, source, fetch=fetch, job={"max_bytes": 5 * 1024**3})
    _convert(tmp_path, source, fetch=fetch, job={"max_bytes": 10**9, "room_limited": True})
    assert asked == [2 * 1024**3, 10**9]


@pytest.mark.parametrize(("room_limited", "code"), [(True, "store_full"), (False, "too_large")])
def test_a_file_over_the_limit_is_store_full_where_the_room_set_the_limit(
    tmp_path: Path, room_limited: bool, code: str
) -> None:
    def fetch(url: str, target: Path, max_bytes: int) -> None:
        raise RasterFailed("too_large")

    failed = _fails(tmp_path, tmp_path, fetch=fetch, job={"max_bytes": 10**6, "room_limited": room_limited})
    assert failed.code == code


def test_a_file_that_the_fetch_let_pass_over_the_limit_is_refused_too(tmp_path: Path) -> None:
    source = _write(tmp_path / "in.tif", (_surface() * 100).astype("uint16"))
    failed = _fails(tmp_path, source, job={"max_bytes": 1000, "room_limited": True})
    assert failed.code == "store_full" and not (tmp_path / "work" / "source").exists()
    assert _fails(tmp_path, source, job={"max_bytes": 1000, "room_limited": False}).code == "too_large"


def test_the_room_never_makes_the_limit_of_two_gigabytes_store_full(tmp_path: Path) -> None:
    def fetch(url: str, target: Path, max_bytes: int) -> None:
        raise RasterFailed("too_large")

    failed = _fails(tmp_path, tmp_path, fetch=fetch, job={"max_bytes": 9 * 1024**3, "room_limited": True})
    assert failed.code == "too_large"


@pytest.mark.parametrize("code", ["robots", "http_503", "unreachable", "redirect_offhost"])
def test_what_the_gateway_says_comes_through(tmp_path: Path, code: str) -> None:
    def fetch(url: str, target: Path, max_bytes: int) -> None:
        raise RasterFailed(code, ("rule:x",))

    failed = _fails(tmp_path, tmp_path, fetch=fetch)
    assert (failed.code, failed.detail) == (code, ("rule:x",))


def test_a_full_disk_is_disk_space(tmp_path: Path) -> None:
    def fetch(url: str, target: Path, max_bytes: int) -> None:
        raise OSError(28, "No space left on device")

    assert _fails(tmp_path, tmp_path, fetch=fetch).code == "disk_space"


def test_gateway_fetch_turns_the_codes_of_the_source_into_ours(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    class Pacer:
        def wait(self, host: str) -> None: ...
        def account(self, host: str, requests: int, *, failed: bool = False, retry_after: float | None = None) -> None: ...

    calls: list[tuple[str, int]] = []

    def refuse(url: str, target: Path, *, max_bytes: int, pacer: Any) -> None:
        calls.append((url, max_bytes))
        raise SourceFailed("robots", ("group:ours",))

    monkeypatch.setattr(raster_convert, "fetch_source", refuse)
    with pytest.raises(RasterFailed) as raised:
        gateway_fetch(Pacer())(URL, tmp_path / "x", 5)
    assert (raised.value.code, raised.value.detail) == ("robots", ("group:ours",)) and calls == [(URL, 5)]


# --- the check on values ---------------------------------------------------------------------------------------------


def test_a_raster_of_only_nodata_is_empty(tmp_path: Path) -> None:
    array = np.full((1, *SIZE), -9999.0, dtype="float32")
    result, _ = _convert(tmp_path, _write(tmp_path / "in.tif", array, nodata=-9999.0))
    assert (result["outcome"], result["check_reason"], result["deep_outcome"]) == ("failed", "empty", None)
    assert result["raster"]["look"] == "grey" and result["raster"]["rescale_min"] is None


def test_a_raster_with_a_hair_of_valid_pixels_is_empty(tmp_path: Path) -> None:
    array = np.full((1, *SIZE), -9999.0, dtype="float32")
    array[0, :3, :] = 5.0
    result, _ = _convert(tmp_path, _write(tmp_path / "in.tif", array, nodata=-9999.0))
    assert result["check_reason"] == "empty"


def test_a_constant_raster_is_monochrome(tmp_path: Path) -> None:
    result, _ = _convert(tmp_path, _write(tmp_path / "in.tif", np.full((1, *SIZE), 300, dtype="uint16")))
    assert (result["outcome"], result["check_reason"]) == ("failed", "monochrome")


def test_one_colour_in_three_bands_is_monochrome(tmp_path: Path) -> None:
    array = np.stack([np.full(SIZE, value, dtype="uint8") for value in (10, 120, 250)])
    result, _ = _convert(tmp_path, _write(tmp_path / "in.tif", array))
    assert (result["outcome"], result["check_reason"]) == ("failed", "monochrome")


def test_a_tile_that_cannot_be_read_is_undecodable_and_the_deep_check_does_not_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Broken:
        def __init__(self, *args: Any, **kwargs: Any) -> None: ...
        def __enter__(self) -> Broken:
            return self
        def __exit__(self, *args: Any) -> None: ...
        def tile(self, *args: Any, **kwargs: Any) -> None:
            raise ValueError("garbled")

    monkeypatch.setattr(raster_convert, "CogReader", Broken)
    result, _ = _convert(tmp_path, _write(tmp_path / "in.tif", (_surface() * 100).astype("uint16")))
    assert (result["outcome"], result["check_reason"], result["deep_outcome"]) == ("failed", "undecodable", None)


def test_a_failed_deep_read_is_a_deep_undecodable(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    zooms: list[int] = []
    real = raster_convert.CogReader

    class FailsBelow(real):  # type: ignore[valid-type, misc]
        def tile(self, x: int, y: int, z: int, **kwargs: Any) -> Any:
            zooms.append(z)
            if z != zooms[0]:
                raise ValueError("garbled")
            return super().tile(x, y, z, **kwargs)

    monkeypatch.setattr(raster_convert, "CogReader", FailsBelow)
    result, _ = _convert(tmp_path, _write(tmp_path / "in.tif", (_surface() * 100).astype("uint16")))
    assert (result["outcome"], result["deep_outcome"], result["deep_reason"]) == ("passed", "failed", "undecodable")


def test_the_deep_check_reads_nine_tiles_in_each_of_two_deeper_levels(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    zooms: list[int] = []
    real = raster_convert.CogReader

    class Counts(real):  # type: ignore[valid-type, misc]
        def tile(self, x: int, y: int, z: int, **kwargs: Any) -> Any:
            zooms.append(z)
            return super().tile(x, y, z, **kwargs)

    monkeypatch.setattr(raster_convert, "CogReader", Counts)
    _convert(tmp_path, _write(tmp_path / "in.tif", (_surface() * 100).astype("uint16")))
    first = zooms[0]
    assert zooms.count(first) <= 3 and zooms.count(first + 1) == 9 and zooms.count(first + 2) == 9


@pytest.mark.parametrize(
    ("message", "code"),
    [("HTTP response code: 503", "http_5xx"), ("HTTP response code: 429", "http_429"),
     ("CURL error: Operation timed out", "timeout"), ("CURL error: Could not resolve host", "unreachable")],
)
def test_a_failing_source_is_no_verdict_on_the_values(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, message: str, code: str
) -> None:
    class Down:
        def __init__(self, *args: Any, **kwargs: Any) -> None: ...
        def __enter__(self) -> Down:
            return self
        def __exit__(self, *args: Any) -> None: ...
        def tile(self, *args: Any, **kwargs: Any) -> None:
            raise RasterioIOError(message)

    monkeypatch.setattr(raster_convert, "CogReader", Down)
    assert _fails(tmp_path, _write(tmp_path / "in.tif", (_surface() * 100).astype("uint16"))).code == code


def test_the_tiles_are_at_the_zoom_where_the_extent_is_two_to_four_tiles_wide() -> None:
    for west, east in [(9.0, 9.25), (-180.0, 180.0), (5.0, 5.0005), (170.0, -170.0), (0.0, 90.0)]:
        bounds = (west, 40.0, east, 41.0)
        z = raster_convert._check_zoom(bounds)
        width = raster_convert._width(bounds)
        assert 2 <= width / (360 / 2**z) < 4 or z in (0, 24)
        tiles = raster_convert._inside_tiles(bounds)
        assert 1 <= len(tiles) <= 3 and all(tile.z == z and 0 <= tile.x < 2**z for tile in tiles)


def test_the_deep_grid_has_nine_tiles_and_wraps_at_the_antimeridian() -> None:
    grid = raster_convert._grid(Tile(3, 3, 3), 5)
    assert len(grid) == 9 and {tile.z for tile in grid} == {5}
    assert len(raster_convert._grid(Tile(1, 0, 0), 1)) == 4, "no row above the pole, and the two columns are not repeated"
    assert {tile.x for tile in raster_convert._grid(Tile(4, 15, 8), 5)} == {30, 31, 0}, "the east edge wraps to the west"
    assert raster_convert._deep_levels(10) == [11, 12] and raster_convert._deep_levels(24) == [24]


def test_an_extent_outside_the_globe_is_crs_unknown(tmp_path: Path) -> None:
    source = _write(tmp_path / "in.tif", (_surface(shape=(300, 300)) * 100).astype("uint16"), crs="EPSG:4326")
    with rasterio.open(source, "r+") as out:
        out.transform = from_origin(350, 50, 0.001, 0.001)
    assert _fails(tmp_path, source).code == "crs_unknown"


def test_an_extent_at_the_edge_of_the_globe_is_taken(tmp_path: Path) -> None:
    source = _write(tmp_path / "in.tif", (_surface(shape=(400, 800)) * 100).astype("uint16"), crs="EPSG:4326")
    with rasterio.open(source, "r+") as out:
        out.transform = from_origin(179.2, 10.0, 0.001, 0.001)
    result, _ = _convert(tmp_path, source)
    west, _, east, _ = result["bounds"]
    assert west == pytest.approx(179.2) and east == pytest.approx(180.0) and result["outcome"] == "passed"


def test_an_extent_across_the_antimeridian_keeps_west_above_east_and_is_checked(tmp_path: Path) -> None:
    """PDC Mercator is centred at 150° east: a strip from x = 3.0e6 m to 3.8e6 m reaches from 177° east to 184°, i.e. 176° west."""
    array = (_surface(shape=(400, 800)) * 100).astype("uint16")
    source = tmp_path / "in.tif"
    with rasterio.open(
        source, "w", driver="GTiff", height=400, width=800, count=1, dtype="uint16", crs="EPSG:3832",
        transform=from_origin(3_000_000, 1_000_000, 1000, 1000),
    ) as out:
        out.write(array)
    result, _ = _convert(tmp_path, source)
    west, _, east, _ = result["bounds"]
    assert west > 170 and east < -170 and result["outcome"] == "passed" and result["deep_outcome"] == "passed"


# --- the result ------------------------------------------------------------------------------------------------------


def test_the_result_names_what_migration_050_holds_and_what_the_step_compares(tmp_path: Path) -> None:
    source = _write(tmp_path / "in.tif", (_surface() * 1000).astype("uint16"))
    result, workdir = _convert(tmp_path, source)
    assert json.loads((workdir / RESULT_NAME).read_text()) == result
    assert set(result) == {"mode", "outcome", "check_reason", "deep_outcome", "deep_reason", "bounds", "min_zoom",
                           "max_zoom", "raster", "look_data", "readback", "source_bytes", "files", "file_bytes", "peak_mb"}
    assert set(result["raster"]) == {"mode", "format", "bands", "data_type", "nodata", "value_scale", "value_offset", "unit",
                                     "look", "rescale_min", "rescale_max"}
    assert result["source_bytes"] == source.stat().st_size and result["peak_mb"] >= 0
    assert result["files"] == [DATA_NAME, LOOK_NAME]
    assert result["file_bytes"] == {DATA_NAME: (workdir / DATA_NAME).stat().st_size,
                                    LOOK_NAME: (workdir / LOOK_NAME).stat().st_size}
    west, south, east, north = result["bounds"]
    assert 8.9 < west < 9.1 and 49.4 < south < north < 49.8 and 9.2 < east < 9.4
    assert result["min_zoom"] == 0 and 12 <= result["max_zoom"] <= 14, "10 m pixels at 49.6° north are zoom 13"
    _satisfies_migration_050(result)


def test_the_look_file_holds_the_look_of_the_result(tmp_path: Path) -> None:
    result, workdir = _convert(tmp_path, _write(tmp_path / "in.tif", (_surface() * 1000).astype("uint16")))
    look = json.loads((workdir / LOOK_NAME).read_text())
    assert look["look"] == "grey" and look["rescale_min"] == result["raster"]["rescale_min"]
    assert look["colormap"] is None and look["classes"] is None


def test_the_readback_names_three_ranges_with_the_hashes_of_their_bytes(tmp_path: Path) -> None:
    result, workdir = _convert(tmp_path, _write(tmp_path / "in.tif", (_surface() * 1000).astype("uint16")))
    data = (workdir / DATA_NAME).read_bytes()
    readback = result["readback"]
    assert len(readback) == 3 and readback[0]["offset"] == 0
    assert readback[0]["length"] == min(len(data), 16384)
    for place in readback:
        assert set(place) == {"offset", "length", "sha256"} and place["length"] > 0
        assert place["offset"] + place["length"] <= len(data)
        assert hashlib.sha256(data[place["offset"] : place["offset"] + place["length"]]).hexdigest() == place["sha256"]
    assert len({place["offset"] for place in readback}) == 3, "the two blocks are not the same block"


def test_a_raster_of_one_block_reads_back_the_header_and_the_block(tmp_path: Path) -> None:
    result, workdir = _convert(tmp_path, _write(tmp_path / "in.tif", (_surface(shape=(300, 300)) * 100).astype("uint16")))
    assert len(result["readback"]) == 2 and result["outcome"] == "passed"


def test_a_failed_check_still_names_the_files_and_the_extent(tmp_path: Path) -> None:
    result, workdir = _convert(tmp_path, _write(tmp_path / "in.tif", np.full((1, *SIZE), 3, dtype="uint8")))
    assert result["outcome"] == "failed" and (workdir / DATA_NAME).exists()
    assert result["files"] == [DATA_NAME, LOOK_NAME] and len(result["bounds"]) == 4


def test_gdal_reads_a_local_file_with_every_way_out_closed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[dict[str, Any]] = []
    real = rasterio.open

    def watch(*args: Any, **kwargs: Any) -> Any:
        if rasterio.env.hasenv():
            seen.append(dict(rasterio.env.getenv()))
        return real(*args, **kwargs)

    monkeypatch.setattr(raster_convert.rasterio, "open", watch)
    _convert(tmp_path, _write(tmp_path / "in.tif", (_surface() * 100).astype("uint16")))
    assert len(seen) == 3, "the source, the copy and the check read the files; each one under the closed env"
    for options in seen:
        assert options["GDAL_HTTP_PROXY"] == "127.0.0.1:9" and options["GDAL_HTTP_MAX_RETRY"] == "0"
        assert options["CPL_VSIL_CURL_ALLOWED_EXTENSIONS"] == ".none" and options["GDAL_PAM_ENABLED"] == "NO"
        assert options["GDAL_CACHEMAX"] == 512 * 1024**2


def test_a_remote_path_inside_a_file_is_not_followed(tmp_path: Path) -> None:
    """With the closed env a ``/vsicurl/`` path does not open, however it is spelled."""
    with raster_convert._env(tmp_path, RasterLimits(), local=True):
        with pytest.raises(RasterioIOError):
            rasterio.open("/vsicurl/https://127.0.0.1:9/never.tif")


def test_nothing_the_core_logs_or_leaves_names_the_address(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    result, workdir = _convert(tmp_path, _write(tmp_path / "in.tif", (_surface() * 1000).astype("uint16")))
    failed = _fails(tmp_path / "two", _write(tmp_path / "bad.tif", (_surface() * 100).astype("uint16"), crs=None))
    leftovers = " ".join((workdir / name).read_text() for name in (RESULT_NAME, LOOK_NAME))
    for text in (caplog.text, leftovers, json.dumps(result), str(failed), repr(failed.detail)):
        assert "secret-host" not in text and "secret-name" not in text
    for needle in ("secret-host", "secret-name"):
        assert needle.encode() not in (workdir / DATA_NAME).read_bytes()


# --- direct ----------------------------------------------------------------------------------------------------------


def _cog(tmp_path: Path, array: np.ndarray, **options: Any) -> Path:
    source = _write(tmp_path / "plain.tif", array, **options)
    target = tmp_path / "remote.tif"
    rasterio.shutil.copy(source, str(target), driver="COG", COMPRESS="DEFLATE", BLOCKSIZE=512)
    return target


def _remote(path: Path, opened: list[str]) -> Callable[[str], Any]:
    @contextmanager
    def open_remote(url: str) -> Iterator[str]:
        opened.append(url)
        yield str(path)

    return open_remote


def test_a_direct_read_writes_nothing_but_its_result(tmp_path: Path) -> None:
    array = (_surface() * 1000).astype("uint16")
    remote = _cog(tmp_path, array)
    opened: list[str] = []
    workdir = _job(tmp_path / "work", mode="direct", format="cog")

    def no_download(*args: Any) -> None:
        raise AssertionError("a direct read downloads nothing")

    result = run_convert(workdir, fetch=no_download, open_remote=_remote(remote, opened))
    assert opened == [URL]
    assert sorted(path.name for path in workdir.iterdir()) == ["job.json", "result.json"]
    assert (result["mode"], result["outcome"], result["deep_outcome"]) == ("direct", "passed", "passed")
    assert result["readback"] == [] and result["files"] == [] and result["source_bytes"] is None
    assert result["raster"]["mode"] == "direct" and result["raster"]["format"] == "cog" and result["raster"]["look"] == "grey"
    assert json.loads((workdir / RESULT_NAME).read_text()) == result
    _satisfies_migration_050(result)


def test_a_direct_read_keeps_the_colour_table_in_its_result_only(tmp_path: Path) -> None:
    array = np.random.default_rng(1).integers(0, 3, (1, *SIZE)).astype("uint8")
    source = _write(tmp_path / "pal.tif", array)
    with rasterio.open(source, "r+") as out:
        out.write_colormap(1, {0: (0, 0, 0, 255), 1: (255, 0, 0, 255), 2: (0, 255, 0, 255)})
    remote = tmp_path / "remote.tif"
    rasterio.shutil.copy(source, str(remote), driver="COG", COMPRESS="DEFLATE", BLOCKSIZE=512)
    workdir = _job(tmp_path / "work", mode="direct", format="cog")
    result = run_convert(workdir, fetch=_nothing_remote, open_remote=_remote(remote, []))
    assert result["raster"]["look"] == "colormap" and result["look_data"]["colormap"]["1"] == [255, 0, 0, 255]
    assert not (workdir / LOOK_NAME).exists()


def test_a_direct_read_gives_the_same_verdicts(tmp_path: Path) -> None:
    remote = _cog(tmp_path, np.full((1, *SIZE), 300, dtype="uint16"))
    workdir = _job(tmp_path / "work", mode="direct", format="cog")
    result = run_convert(workdir, fetch=_nothing_remote, open_remote=_remote(remote, []))
    assert (result["outcome"], result["check_reason"]) == ("failed", "monochrome")
    far = _write(tmp_path / "far.tif", (_surface() * 100).astype("uint16"), crs=None)
    with pytest.raises(RasterFailed, match="crs_unknown"):
        run_convert(workdir, fetch=_nothing_remote, open_remote=_remote(far, []))


def test_a_direct_read_opens_only_what_the_gateway_cleared(tmp_path: Path) -> None:
    @contextmanager
    def plain_string(url: str) -> Iterator[str]:
        yield "/vsicurl/https://data.example.org/x.tif"

    workdir = _job(tmp_path / "work", mode="direct", format="cog")
    with pytest.raises(TypeError, match="AssetPath"):
        run_convert(workdir, fetch=_nothing_remote, open_remote=plain_string)


def test_a_direct_read_that_the_gateway_refuses_is_its_code(tmp_path: Path) -> None:
    @contextmanager
    def refused(url: str) -> Iterator[str]:
        raise RasterFailed("address")
        yield ""

    workdir = _job(tmp_path / "work", mode="direct", format="cog")
    with pytest.raises(RasterFailed, match="address"):
        run_convert(workdir, fetch=_nothing_remote, open_remote=refused)


def test_a_direct_file_that_is_no_tiff_is_not_opened_whatever_gdal_would_make_of_it(tmp_path: Path) -> None:
    source = _write(tmp_path / "in.asc", (_surface(shape=(300, 300)) * 40).astype("int32"), driver="AAIGrid", crs="EPSG:4326")
    workdir = _job(tmp_path / "work", mode="direct", format="cog")
    with pytest.raises(RasterFailed, match="undecodable"):
        run_convert(workdir, fetch=_nothing_remote, open_remote=_remote(source, []))


# --- gateway_open ----------------------------------------------------------------------------------------------------


class Turns:
    def __init__(self) -> None:
        self.calls: list[tuple[Any, ...]] = []

    def wait(self, host: str) -> None:
        self.calls.append(("wait", host))

    def account(self, host: str, requests: int, *, failed: bool = False, retry_after: float | None = None) -> None:
        self.calls.append(("account", host, requests, failed, retry_after))


def _public(host: str, port: int) -> tuple[str, ...]:
    return ("93.184.216.34",)


def test_a_direct_address_passes_the_gateway_check_and_the_hosts_turn(tmp_path: Path) -> None:
    turns = Turns()
    with gateway_open(turns, resolve=_public)("https://data.example.org/a/b.tif") as path:
        assert isinstance(path, AssetPath) and path == "/vsicurl/https://data.example.org/a/b.tif"
        assert turns.calls == [("wait", "data.example.org")], "the turn comes before the first read"
        options = rasterio.env.getenv()
        assert options["CPL_DEBUG"] and options["GDAL_HTTP_USERAGENT"] and options["CPL_VSIL_CURL_ALLOWED_EXTENSIONS"]
        assert options["GDAL_CACHEMAX"] == 512 * 1024**2
    assert turns.calls[-1] == ("account", "data.example.org", 0, False, None)


@pytest.mark.parametrize("url", ["https://127.0.0.1/a.tif", "https://localhost/a.tif", "http://data.example.org/a.tif",
                                 "file:///etc/passwd", "https://user:pw@data.example.org/a.tif"])
def test_an_address_the_gateway_refuses_never_reaches_gdal(url: str) -> None:
    turns = Turns()
    with pytest.raises(RasterFailed) as raised:
        with gateway_open(turns, resolve=_public)(url):
            raise AssertionError("not opened")
    assert raised.value.code == "address" and turns.calls == []


def test_an_address_that_resolves_to_a_private_one_is_refused() -> None:
    with pytest.raises(RasterFailed, match="address"):
        with gateway_open(Turns(), resolve=lambda host, port: ("10.0.0.5",))("https://data.example.org/a.tif"):
            raise AssertionError("not opened")


@pytest.mark.parametrize("url", ["https://data.example.org/download.php?id=3", "https://data.example.org/a.zip"])
def test_a_direct_read_needs_the_extension_the_gdal_options_allow(url: str) -> None:
    turns = Turns()
    with pytest.raises(RasterFailed, match="direct_extension"):
        with gateway_open(turns, resolve=_public)(url):
            raise AssertionError("not opened")
    assert turns.calls == []


def test_the_reads_are_accounted_even_when_the_block_fails() -> None:
    turns = Turns()
    with pytest.raises(RasterioIOError):
        with gateway_open(turns, resolve=_public)("https://data.example.org/a.tif"):
            raise RasterioIOError("HTTP response code: 503")
    assert turns.calls[-1] == ("account", "data.example.org", 0, True, None)
    turns = Turns()
    with pytest.raises(ValueError):
        with gateway_open(turns, resolve=_public)("https://data.example.org/a.tif"):
            raise ValueError("not the source's fault")
    assert turns.calls[-1][3] is False
