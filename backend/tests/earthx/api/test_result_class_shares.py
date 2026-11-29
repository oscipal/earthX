"""M5-16: ``GET /results/{result_id}/statistics`` counts each value of a band of classes and gives the area of a pixel.

The rig of `test_result_statistics`; the result is a synthetic ``uint8`` class map with nodata 0, as a job writes one after
a crop or "Mask by classes". The counts are checked against numpy on the same array.
"""

from __future__ import annotations

from pathlib import Path

import numpy
import pytest

from earthx.api import result_tiles
from tests.earthx.api.test_result_statistics import HEIGHT, WIDTH, Rig, _inside, _mask, _write, rig  # noqa: F401
from tests.earthx.processing import sources

from ..objectstore.conftest import store, store_env  # noqa: F401 - fixtures

# ruff: noqa: F811


def _class_map() -> numpy.ndarray:
    rows, cols = numpy.indices((HEIGHT, WIDTH))
    data = numpy.choose((rows // 10 + cols // 10) % 4, [10, 20, 80, 0]).astype("uint8")
    return data


@pytest.fixture(scope="module")
def files(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    root = tmp_path_factory.mktemp("result-class-shares")
    data = _class_map()
    return {
        "classes": _write(root / "classes.tif", data[None], nodata=0, names=("map",)),
        "float": _write(root / "float.tif", data[None].astype("float32"), nodata=0, names=("map",)),
        "two": _write(root / "two.tif", numpy.stack([data, data]), nodata=0, names=("map", "copy")),
        "inside": _mask(root / "inside.tif", _inside()),
    }


def _statistics(rig: Rig, result: Path, mask: Path, band: int = 0) -> dict:
    response = rig.get(rig.put(result, mask))
    assert response.status_code == 200, response.text
    return response.json()["bands"][band]["statistics"]


class TestTheCounts:
    def test_each_class_inside_the_mask_is_counted_and_nodata_is_not(self, rig: Rig, files: dict[str, Path]) -> None:
        statistics = _statistics(rig, files["classes"], files["inside"])
        data = _class_map()
        distinct, counts = numpy.unique(data[_inside() & (data != 0)], return_counts=True)
        assert statistics["value_counts"] == [[int(v), int(c)] for v, c in zip(distinct, counts, strict=True)]
        assert sum(count for _, count in statistics["value_counts"]) == statistics["count"]

    def test_the_area_of_a_pixel_is_that_on_the_ground(self, rig: Rig, files: dict[str, Path]) -> None:
        statistics = _statistics(rig, files["classes"], files["inside"])
        assert statistics["pixel_area_m2"] == pytest.approx(sources.RESOLUTION**2, rel=5e-3)

    def test_every_band_of_classes_has_its_counts(self, rig: Rig, files: dict[str, Path]) -> None:
        first, second = (_statistics(rig, files["two"], files["inside"], band) for band in (0, 1))
        assert first["value_counts"] == second["value_counts"]

    def test_a_float_result_has_no_counts(self, rig: Rig, files: dict[str, Path]) -> None:
        statistics = _statistics(rig, files["float"], files["inside"])
        assert "value_counts" not in statistics and "pixel_area_m2" not in statistics

    def test_a_coarser_grid_has_coarser_pixels(self, rig: Rig, files: dict[str, Path], monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(result_tiles, "STATISTICS_MAX_PIXELS", (WIDTH // 2) * (HEIGHT // 2))
        statistics = _statistics(rig, files["classes"], files["inside"])
        assert [value for value, _ in statistics["value_counts"]] == [10, 20, 80]
        assert statistics["pixel_area_m2"] == pytest.approx(4 * sources.RESOLUTION**2, rel=5e-3)
