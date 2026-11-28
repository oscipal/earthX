"""The fixture descriptions under ``tests/fixtures/synthetic/`` and the rasters written from them (adr/0031 §5.2, V3).

Every entry with a profile brings a description; each description fits its entry; the raster written from it is what
it says. A new entry by profile adds its description and nothing else (adr/0031 §9 case 11).
"""

from __future__ import annotations

import dataclasses
from pathlib import Path

import h5py
import numpy
import pytest
import rasterio
from rio_cogeo.cogeo import cog_validate

from earthx.catalog.entry_files import dump_yaml, read_yaml
from earthx.catalog.registry import AdapterKind, DatasetConfig
from tests.catalog.entries import REGISTRY, SWISSALTI3D
from tests.catalog.synthetic_chain import UnsupportedFormat, build, grid_archive
from tests.catalog.synthetic_raster import (
    FIXTURES_DIR,
    GRID,
    TILED,
    DescriptionError,
    check_description,
    read_description,
    read_descriptions,
    write_asset,
    write_grid,
)
from tests.catalog.synthetic_zarr import SYNTHETIC_ZARR

DESCRIPTIONS = read_descriptions()
DESCRIBED = sorted(DESCRIPTIONS)
TILED_IDS = [dataset_id for dataset_id in DESCRIBED if DESCRIPTIONS[dataset_id].layout == TILED]
GRID_IDS = [dataset_id for dataset_id in DESCRIBED if DESCRIPTIONS[dataset_id].layout == GRID]
#: The grid the error cases change; each of them names its key `TabsD`.
GRID_ID = "meteoswiss-daily-1km"


def _data(dataset_id: str = "swissalti3d") -> dict:
    return read_yaml(FIXTURES_DIR / f"{dataset_id}.yaml")


def _write(directory: Path, data: object, dataset_id: str = "swissalti3d") -> Path:
    path = directory / f"{dataset_id}.yaml"
    path.write_text(dump_yaml(data), encoding="utf-8")
    return path


def missing_descriptions(entries: list[DatasetConfig], described: set[str]) -> list[str]:
    return sorted(entry.dataset_id for entry in entries if entry.profile is not None and entry.dataset_id not in described)


# --- every entry with a profile, every description ------------------------------------------------------------------


def test_every_entry_with_a_profile_has_a_description() -> None:
    assert missing_descriptions(list(REGISTRY), set(DESCRIPTIONS)) == []


def test_an_entry_with_a_profile_and_no_description_is_named() -> None:
    stray = dataclasses.replace(SWISSALTI3D, dataset_id="new-elevation")
    assert missing_descriptions([*REGISTRY, stray], set(DESCRIPTIONS)) == ["new-elevation"]


@pytest.mark.parametrize("dataset_id", DESCRIBED)
def test_every_description_names_an_entry_and_fits_it(dataset_id: str) -> None:
    assert dataset_id in REGISTRY, f"{dataset_id}.yaml names no entry of the registry"
    assert check_description(DESCRIPTIONS[dataset_id], REGISTRY.get(dataset_id)) == []


def test_both_layouts_are_described() -> None:
    """A guard on the guards: the checks below run once for each layout, so neither list may fall empty."""
    assert TILED_IDS and GRID_IDS and GRID_ID in GRID_IDS


@pytest.mark.parametrize("dataset_id", TILED_IDS)
def test_the_raster_is_what_the_description_says(dataset_id: str, tmp_path: Path) -> None:
    description = DESCRIPTIONS[dataset_id]
    for key, asset in description.assets.items():
        path = write_asset(description, key, tmp_path / f"{key}.tif")
        is_valid, errors, _ = cog_validate(str(path))
        assert is_valid, errors
        with rasterio.open(path) as dataset:
            assert dataset.crs.to_string() == description.crs
            assert (dataset.width, dataset.height, dataset.count) == (description.columns, description.rows, 1)
            assert dataset.dtypes[0] == asset.dtype and dataset.nodata == asset.nodata
            assert dataset.block_shapes[0] == (description.blocksize, description.blocksize)
            assert dataset.overviews(1)
            assert dataset.bounds == pytest.approx(description.bounds)
            data = dataset.read(1, masked=True)
        valid = data.compressed()
        assert valid.size > 0
        if asset.classes is not None:
            assert set(numpy.unique(valid)) <= set(asset.classes)
        else:
            low, high = asset.values
            assert low <= valid.min() and valid.max() <= high
        if asset.nodata is not None and asset.nodata_corner:
            assert data.mask[: asset.nodata_corner, : asset.nodata_corner].all()


@pytest.mark.parametrize("dataset_id", GRID_IDS)
def test_the_grid_is_what_the_description_says(dataset_id: str, tmp_path: Path) -> None:
    description = DESCRIPTIONS[dataset_id]
    west, south, east, north = description.bounds
    for key, asset in description.assets.items():
        path = write_grid(description, key, tmp_path / f"{key}.nc")
        with h5py.File(path) as hdf:
            array = hdf[key]
            assert array.shape == (1, description.rows, description.columns)
            assert array.dtype == numpy.dtype(asset.dtype) and array.attrs["_FillValue"] == asset.nodata
            # Rows are stored south to north, as the files of the source have them.
            northing, easting = hdf["N"][:], hdf["E"][:]
            assert northing[0] < northing[-1]
            assert (easting[0] - west, northing[0] - south) == pytest.approx((description.resolution / 2,) * 2)
            assert (easting[-1] + description.resolution / 2, northing[-1] + description.resolution / 2) == pytest.approx(
                (east, north)
            )
            assert hdf["time"].attrs["units"] == f"days since {description.datetime.date().isoformat()} 00:00:00"
            data = array[0]
        corner = data[-asset.nodata_corner :, : asset.nodata_corner]
        assert (corner == asset.nodata).all(), "the nodata square lies in the north-west corner"
        valid = data[data != numpy.float32(asset.nodata)]
        assert valid.size == data.size - asset.nodata_corner**2
        low, high = asset.values
        assert low <= valid.min() and valid.max() <= high


def test_the_same_grid_description_writes_the_same_bytes(tmp_path: Path) -> None:
    description = DESCRIPTIONS[GRID_ID]
    (key,) = description.assets
    first, second = (write_grid(description, key, tmp_path / f"{name}.nc").read_bytes() for name in ("a", "b"))
    assert first == second


def test_the_same_description_writes_the_same_pixels(tmp_path: Path) -> None:
    description = DESCRIPTIONS["swissalti3d"]
    first, second = (write_asset(description, "dtm", tmp_path / f"{name}.tif") for name in ("a", "b"))
    with rasterio.open(first) as a, rasterio.open(second) as b:
        assert (a.read() == b.read()).all()


def test_scale_and_offset_go_into_the_file(tmp_path: Path) -> None:
    data = _data()
    data["assets"]["dtm"].update(scale=0.1, offset=-5.0)
    description = read_description(_write(tmp_path, data))
    with rasterio.open(write_asset(description, "dtm", tmp_path / "scaled.tif")) as dataset:
        assert (dataset.scales, dataset.offsets) == ((0.1,), (-5.0,))


# --- a description that does not fit its entry -----------------------------------------------------------------------


def _changed(dataset_id: str, change, tmp_path: Path) -> list[str]:
    data = _data(dataset_id)
    change(data)
    return check_description(read_description(_write(tmp_path, data, dataset_id)), REGISTRY.get(dataset_id))


def test_a_missing_asset_of_the_standard_visualisation_is_found(tmp_path: Path) -> None:
    def rename(data: dict) -> None:
        data["assets"]["dtm_2m"] = data["assets"].pop("dtm")

    assert _changed("swissalti3d", rename, tmp_path) == ["swissalti3d: the assets ['dtm'] of the entry are not described"]


def test_an_asset_the_entry_does_not_have_is_found(tmp_path: Path) -> None:
    def add(data: dict) -> None:
        data["assets"]["elsewhere"] = dict(data["assets"]["dtm"])

    assert _changed("swissalti3d", add, tmp_path) == [
        "swissalti3d: the described assets ['elsewhere'] are no assets of the entry"
    ]


def test_a_class_outside_the_legend_is_found(tmp_path: Path) -> None:
    def add(data: dict) -> None:
        data["assets"]["map"]["classes"].append(7)

    (finding,) = _changed("esa-worldcover-2021", add, tmp_path)
    assert "outside mask.classes" in finding


def test_bounds_outside_the_extent_of_the_entry_are_found(tmp_path: Path) -> None:
    def move(data: dict) -> None:
        data["raster"]["bounds"] = [2_900_000.0, 1_199_000.0, 2_901_000.0, 1_200_000.0]

    (finding,) = _changed("swissalti3d", move, tmp_path)
    assert "outside spatial_extent.bbox" in finding


def test_a_raster_of_the_wrong_layout_for_the_format_is_found() -> None:
    """A tiled description of a NetCDF entry and the other way round: the writer would write a file the entry never reads."""
    grid, tiled = GRID_ID, TILED_IDS[0]
    findings = check_description(DESCRIPTIONS[tiled], REGISTRY.get(grid))
    assert any("described as tiled, which does not fit the format netcdf-refs" in finding for finding in findings)
    findings = check_description(DESCRIPTIONS[grid], REGISTRY.get(tiled))
    assert any("described as grid, which does not fit the format cog" in finding for finding in findings)


def test_the_writer_of_one_layout_refuses_the_other(tmp_path: Path) -> None:
    with pytest.raises(DescriptionError, match="see write_grid"):
        write_asset(DESCRIPTIONS[GRID_ID], "TabsD", tmp_path / "a.tif")
    with pytest.raises(DescriptionError, match="see write_asset"):
        write_grid(DESCRIPTIONS["swissalti3d"], "dtm", tmp_path / "a.nc")


def test_a_grid_described_for_a_format_without_a_layout_is_found() -> None:
    (finding,) = [f for f in check_description(DESCRIPTIONS[GRID_ID], SYNTHETIC_ZARR) if "raster is described as" in f]
    assert "does not fit the format zarr" in finding


# --- the chain over a description that does not fit its source --------------------------------------------------------


def test_the_archive_of_a_grid_refuses_another_adapter_and_a_quantity_it_cannot_serve(tmp_path: Path) -> None:
    config, description = REGISTRY.get(GRID_ID), DESCRIPTIONS[GRID_ID]
    elsewhere = dataclasses.replace(config, source=dataclasses.replace(config.source, adapter=AdapterKind.COP_DEM_BUCKET))
    with pytest.raises(UnsupportedFormat, match="no synthetic source"):
        grid_archive(elsewhere, description, "TabsD", tmp_path)
    with pytest.raises(UnsupportedFormat, match="does not describe 'TminD'"):
        grid_archive(config, description, "TminD", tmp_path)
    foreign = dataclasses.replace(description, assets={"NoSuchQuantity": description.assets["TabsD"]})
    with pytest.raises(UnsupportedFormat, match="no quantity of MeteoSwiss"):
        grid_archive(config, foreign, "NoSuchQuantity", tmp_path)


def test_a_materialized_entry_without_a_description_is_unsupported_not_skipped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    nameless = dataclasses.replace(REGISTRY.get(GRID_ID), dataset_id="no-description")
    with pytest.raises(UnsupportedFormat, match="no fixture description"):
        build(nameless, tmp_path, monkeypatch)


# --- a file that cannot be read --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda d: d.update(colour="red"), "unknown keys"),
        (lambda d: d.pop("item"), "missing keys"),
        (lambda d: d.update(dataset_id="bev-als-dgm"), "name of the file"),
        (lambda d: d["item"].update(id=""), "item.id"),
        (lambda d: d["item"].update(datetime="yesterday"), "item.datetime"),
        (lambda d: d["item"].update(datetime="2025-01-01T00:00:00"), "time zone"),
        (lambda d: d["raster"].update(crs="EPSG:0"), "known CRS"),
        (lambda d: d["raster"].update(bounds=[1, 2, 3]), "bounds"),
        (lambda d: d["raster"].update(bounds=[3, 2, 1, 4]), "bounds"),
        (lambda d: d["raster"].update(size=1), "raster.size"),
        (lambda d: d["raster"].update(size=True), "raster.size"),
        (lambda d: d["raster"].update(blocksize=24), "multiple of 16"),
        (lambda d: d["raster"].update(compress="jpeg"), "compress"),
        (lambda d: d.update(assets={}), "assets maps"),
        (lambda d: d["assets"]["dtm"].update(dtype="complex64"), "dtype"),
        (lambda d: d["assets"]["dtm"].update(classes=[1, 2]), "either values or classes"),
        (lambda d: d["assets"]["dtm"].pop("values"), "either values or classes"),
        (lambda d: d["assets"]["dtm"].update(values=[900.0, 500.0]), "min below max"),
        (lambda d: d["assets"]["dtm"].update(values=["low", "high"]), "number"),
        (lambda d: d["assets"]["dtm"].update(nodata="none"), "nodata"),
        (lambda d: d["assets"]["dtm"].update(area_or_point="Pixel"), "area_or_point"),
        (lambda d: d["assets"]["dtm"].update(nodata_corner=-1), "nodata_corner"),
    ],
)
def test_a_wrong_description_is_an_error(tmp_path: Path, change, message: str) -> None:
    data = _data()
    change(data)
    with pytest.raises(DescriptionError, match=message):
        read_description(_write(tmp_path, data))


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda d: d["raster"].update(size=48), "either size"),
        (lambda d: (d["raster"].pop("columns"), d["raster"].pop("rows")), "either size"),
        (lambda d: d["raster"].pop("rows"), "missing keys"),
        (lambda d: d["raster"].update(blocksize=16), "unknown keys"),
        (lambda d: d["raster"].update(columns=1), "raster.columns"),
        (lambda d: d["raster"].update(rows=25), "cells of one size"),
        (lambda d: d["raster"].update(crs="EPSG:32632"), "in EPSG:2056"),
        (lambda d: d["item"].pop("datetime"), "first day"),
        (lambda d: d["item"].update(datetime="2024-01-01T00:00:00+02:00"), "00:00 UTC"),
        (lambda d: d["item"].update(datetime="2024-01-01T12:00:00Z"), "00:00 UTC"),
        (lambda d: d["assets"]["TabsD"].update(dtype="float64"), "float32"),
        (lambda d: d["assets"]["TabsD"].update(nodata=None), "values and nodata"),
        (lambda d: (d["assets"]["TabsD"].pop("values"), d["assets"]["TabsD"].update(classes=[1, 2])), "values and nodata"),
        (lambda d: d["assets"]["TabsD"].update(scale=0.1), "no scale"),
        (lambda d: d["assets"]["TabsD"].update(area_or_point="Point"), "no scale"),
    ],
)
def test_a_wrong_grid_description_is_an_error(tmp_path: Path, change, message: str) -> None:
    data = _data(GRID_ID)
    change(data)
    with pytest.raises(DescriptionError, match=message):
        read_description(_write(tmp_path, data, GRID_ID))


def test_a_tiled_description_with_the_keys_of_a_grid_is_an_error(tmp_path: Path) -> None:
    data = _data()
    data["raster"].update(columns=48, rows=48)
    with pytest.raises(DescriptionError, match="either size"):
        read_description(_write(tmp_path, data))


def test_a_class_listed_twice_is_an_error(tmp_path: Path) -> None:
    data = _data("esa-worldcover-2021")
    data["assets"]["map"]["classes"].append(10)
    with pytest.raises(DescriptionError, match="each class once"):
        read_description(_write(tmp_path, data, "esa-worldcover-2021"))


def test_a_description_that_is_no_valid_yaml_is_an_error(tmp_path: Path) -> None:
    path = tmp_path / "swissalti3d.yaml"
    path.write_text("dataset_id: &a swissalti3d\nitem: *a\n", encoding="utf-8")
    with pytest.raises(DescriptionError, match="anchor"):
        read_description(path)


def test_a_stray_file_among_the_descriptions_is_an_error(tmp_path: Path) -> None:
    _write(tmp_path, _data())
    (tmp_path / "README.md").write_text("x", encoding="utf-8")
    assert set(read_descriptions(tmp_path)) == {"swissalti3d"}
    (tmp_path / "bev-als-dgm.yml").write_text("x", encoding="utf-8")
    with pytest.raises(DescriptionError, match="only <dataset id>.yaml"):
        read_descriptions(tmp_path)
