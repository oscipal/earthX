"""M5-16: the measure of an area counts each value of a band of classes and gives the area of a pixel.

The class band of `test_class_results` (``uint8``, three classes and a corner of nodata), measured by ``area_statistics``
as the route of the view asks it. The counts are checked against numpy on the same array; the area of a pixel against
the size of the pixel on the ground.
"""

from __future__ import annotations

import math
from typing import Any

import numpy
import pytest
from rasterio.transform import Affine, from_origin
from rasterio.warp import transform_geom

from earthx.processing.core import AUTHALIC_RADIUS_M, area_factor, area_statistics, pixel_area_m2
from tests.earthx.processing import sources
from tests.earthx.processing.recipes import recipe_of_data
from tests.earthx.processing.test_class_results import (  # noqa: F401  (bands, served: fixtures)
    HEIGHT,
    WIDTH,
    _classes,
    _mask,
    _recipe,
    bands,
    served,
)
from tests.earthx.processing.testops import OPERATORS


def _measure(data: dict[str, Any], **options: Any) -> list[dict[str, Any]]:
    return area_statistics(recipe_of_data(data, OPERATORS), operators=OPERATORS, histogram=True, **options).bands


def _numpy_counts(values: numpy.ndarray) -> list[list[int]]:
    distinct, counts = numpy.unique(values, return_counts=True)
    return [[int(v), int(c)] for v, c in zip(distinct, counts, strict=True)]


class TestTheCounts:
    def test_each_class_is_counted_and_nodata_is_not(self) -> None:
        statistics = _measure(_recipe([]))[0]["statistics"]
        data = _classes(WIDTH, HEIGHT)
        assert statistics["value_counts"] == _numpy_counts(data[data != 0])
        assert sum(count for _, count in statistics["value_counts"]) == statistics["count"]

    def test_a_hidden_class_is_not_counted(self) -> None:
        statistics = _measure(_recipe([_mask("map", [20])]))[0]["statistics"]
        assert [value for value, _ in statistics["value_counts"]] == [10, 60]

    def test_the_counts_come_with_the_histogram_only(self) -> None:
        measured = area_statistics(recipe_of_data(_recipe([]), OPERATORS), operators=OPERATORS).bands[0]["statistics"]
        assert "value_counts" not in measured and "pixel_area_m2" not in measured

    def test_a_float_band_has_no_counts(self) -> None:
        statistics = _measure(_recipe([], dtype="float32"))[0]["statistics"]
        assert "value_counts" not in statistics and "pixel_area_m2" not in statistics

    def test_a_coarser_grid_still_counts_every_class_it_reads(self) -> None:
        max_pixels = WIDTH * HEIGHT // 9
        statistics = _measure(_recipe([]), max_pixels=max_pixels)[0]["statistics"]
        assert [value for value, _ in statistics["value_counts"]] == [10, 20, 60]
        assert sum(count for _, count in statistics["value_counts"]) == statistics["count"]
        factor = area_factor(WIDTH, HEIGHT, max_pixels)
        assert factor > 1 and statistics["pixel_area_m2"] == pytest.approx((factor * sources.RESOLUTION) ** 2, rel=5e-3)

    def test_a_point_counts_the_class_of_its_one_pixel(self) -> None:
        col, row = 123, 45
        x, y = sources.ORIGIN_X + sources.RESOLUTION * (col + 0.4), sources.ORIGIN_Y - sources.RESOLUTION * (row + 0.6)
        data = _recipe([])
        data["aoi"] = transform_geom(sources.CRS, "EPSG:4326", {"type": "Point", "coordinates": [x, y]})
        statistics = _measure(data)[0]["statistics"]
        assert statistics["value_counts"] == [[int(_classes(WIDTH, HEIGHT)[row, col]), 1]]

    def test_a_point_on_nodata_counts_nothing(self) -> None:
        x, y = sources.ORIGIN_X + sources.RESOLUTION * 2.5, sources.ORIGIN_Y - sources.RESOLUTION * 2.5
        data = _recipe([])
        data["aoi"] = transform_geom(sources.CRS, "EPSG:4326", {"type": "Point", "coordinates": [x, y]})
        statistics = _measure(data)[0]["statistics"]
        assert statistics["count"] == 0 and "value_counts" not in statistics


class TestTheAreaOfAPixel:
    def test_a_metric_grid_gives_about_the_square_of_its_resolution(self) -> None:
        # UTM: the scale factor near the central meridian keeps it within a few tenths of a percent.
        statistics = _measure(_recipe([]))[0]["statistics"]
        assert statistics["pixel_area_m2"] == pytest.approx(sources.RESOLUTION**2, rel=5e-3)

    def test_a_degree_grid_shrinks_with_the_cosine_of_the_latitude(self) -> None:
        step = 1 / 12000  # the grid of WorldCover
        at_equator = pixel_area_m2(from_origin(8.0, step, step, step), "EPSG:4326", 1, 1)
        at_60 = pixel_area_m2(from_origin(8.0, 60.0 + step, step, step), "EPSG:4326", 1, 1)
        side = math.radians(step) * AUTHALIC_RADIUS_M
        assert at_equator == pytest.approx(side * side, rel=1e-6)
        assert at_60 / at_equator == pytest.approx(0.5, rel=1e-3)

    def test_web_mercator_is_measured_on_the_ground_not_on_the_map(self) -> None:
        # 100 m of the map at 60° N are 50 m on the ground each way.
        from rasterio.warp import transform

        (x,), (y,) = transform("EPSG:4326", "EPSG:3857", [8.0], [60.0])
        area = pixel_area_m2(Affine(100.0, 0.0, x - 50.0, 0.0, -100.0, y + 50.0), "EPSG:3857", 1, 1)
        assert area == pytest.approx(50.0 * 50.0, rel=1e-2)

    def test_the_pixel_in_the_middle_counts(self) -> None:
        step = 1.0
        transform = from_origin(0.0, 80.0, step, step)
        assert pixel_area_m2(transform, "EPSG:4326", 3, 81) == pytest.approx(pixel_area_m2(from_origin(0.0, 40.0, step, step), "EPSG:4326", 1, 1))

    def test_across_the_antimeridian_the_short_way(self) -> None:
        # Mercator centred on 150° E: a pixel on 180° has corners at -179.99… and 179.99… degrees.
        at_180 = 30.0 * math.pi / 180.0 * 6378137.0
        across = pixel_area_m2(Affine(1000.0, 0.0, at_180 - 500.0, 0.0, -1000.0, 500.0), "EPSG:3832", 1, 1)
        beside = pixel_area_m2(Affine(1000.0, 0.0, -500.0, 0.0, -1000.0, 500.0), "EPSG:3832", 1, 1)
        assert across == pytest.approx(beside, rel=1e-6)

    def test_without_a_crs_there_is_no_area(self) -> None:
        assert pixel_area_m2(Affine.identity(), None, 10, 10) is None
