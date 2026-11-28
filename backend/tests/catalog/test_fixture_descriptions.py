"""The fixture descriptions under ``tests/fixtures/synthetic/`` and the rasters written from them (adr/0031 §5.2, V3).

Every entry with a profile brings a description; each description fits its entry; the raster written from it is what
it says. A new entry by profile adds its description and nothing else (adr/0031 §9 case 11).
"""

from __future__ import annotations

import dataclasses
from pathlib import Path

import numpy
import pytest
import rasterio
from rio_cogeo.cogeo import cog_validate

from earthx.catalog.entry_files import dump_yaml, read_yaml
from earthx.catalog.registry import DatasetConfig
from tests.catalog.entries import REGISTRY, SWISSALTI3D
from tests.catalog.synthetic_raster import (
    FIXTURES_DIR,
    DescriptionError,
    check_description,
    read_description,
    read_descriptions,
    write_asset,
)

DESCRIPTIONS = read_descriptions()
DESCRIBED = sorted(DESCRIPTIONS)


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


@pytest.mark.parametrize("dataset_id", DESCRIBED)
def test_the_raster_is_what_the_description_says(dataset_id: str, tmp_path: Path) -> None:
    description = DESCRIPTIONS[dataset_id]
    for key, asset in description.assets.items():
        path = write_asset(description, key, tmp_path / f"{key}.tif")
        is_valid, errors, _ = cog_validate(str(path))
        assert is_valid, errors
        with rasterio.open(path) as dataset:
            assert dataset.crs.to_string() == description.crs
            assert (dataset.width, dataset.height, dataset.count) == (description.size, description.size, 1)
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
