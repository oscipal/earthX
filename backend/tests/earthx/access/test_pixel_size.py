"""The pixel size a job is planned with (M5-48, Otto 25.12.2026): ``gsd``, else the SAR spacing, else footprint and shape.

A scene of Sentinel-1 GRD at CDSE is located by ground control points alone: no ``gsd``, no CRS, often no spacing, only
``proj:shape``. Synthetic items only.
"""

from __future__ import annotations

import copy
import math
from typing import Any

import pytest

from earthx.access.crop_rules import asset_gsd, asset_pixel_size

#: 0.1° by 0.1° at 47.05° N, 64 by 64 pixels: sqrt(0.01 * 111320² * cos(47.05°) / 4096) = 143.6 m, rounded up 144 m.
FOOTPRINT = {"type": "Polygon", "coordinates": [[[9.0, 47.0], [9.1, 47.0], [9.1, 47.1], [9.0, 47.1], [9.0, 47.0]]]}


def grd(**properties: Any) -> dict[str, Any]:
    return {
        "id": "GRD_A",
        "geometry": copy.deepcopy(FOOTPRINT),
        "properties": {"datetime": "2024-06-01T10:00:00Z", **properties},
        "assets": {"vv": {"href": "https://example.test/vv.tif", "proj:code": None, "proj:shape": [64, 64]}},
    }


class TestTheOrder:
    def test_a_gsd_comes_first(self) -> None:
        item = grd(gsd=20, **{"sar:pixel_spacing_range": 10.0, "sar:pixel_spacing_azimuth": 12.0})
        assert asset_pixel_size(item, "vv") == 20

    def test_the_spacing_in_range_before_that_in_azimuth(self) -> None:
        item = grd(**{"sar:pixel_spacing_range": 10.0, "sar:pixel_spacing_azimuth": 12.0})
        assert asset_pixel_size(item, "vv") == asset_gsd(item, "vv") == 10.0

    def test_the_spacing_in_azimuth_where_range_is_missing(self) -> None:
        item = grd(**{"sar:pixel_spacing_azimuth": 12.0})
        assert asset_gsd(item, "vv") is None
        assert asset_pixel_size(item, "vv") == 12.0

    def test_else_footprint_and_shape_rounded_up_to_the_metre(self) -> None:
        item = grd()
        exact = math.sqrt(0.01 * 111_320.0**2 * math.cos(math.radians(47.05)) / 64**2)
        assert asset_gsd(item, "vv") is None
        assert asset_pixel_size(item, "vv") == math.ceil(exact) == 144

    def test_the_shape_of_the_item_where_the_asset_names_none(self) -> None:
        item = grd(**{"proj:shape": [64, 64]})
        del item["assets"]["vv"]["proj:shape"]
        assert asset_pixel_size(item, "vv") == 144

    def test_a_sheared_footprint_counts_its_area_not_its_box(self) -> None:
        item = grd()
        # A parallelogram of the same area as the square; its box, 0.1° by 0.12°, would give 157 m.
        item["geometry"]["coordinates"] = [[[9.0, 47.0], [9.1, 47.02], [9.1, 47.12], [9.0, 47.1], [9.0, 47.0]]]
        assert asset_pixel_size(item, "vv") == 144


class TestNothingToSizeItBy:
    @pytest.mark.parametrize(
        "shape",
        [None, [64], [64, 64, 3], [0, 64], [-1, 64], [64.5, 64], [True, 64], ["64", "64"], "64x64", {"rows": 64}],
    )
    def test_a_shape_that_is_none(self, shape: Any) -> None:
        item = grd()
        item["assets"]["vv"]["proj:shape"] = shape
        assert asset_pixel_size(item, "vv") is None

    @pytest.mark.parametrize(
        "geometry",
        [
            None,
            "POLYGON",
            {"type": "Point", "coordinates": [9.0, 47.0]},
            {"type": "LineString", "coordinates": [[9.0, 47.0], [9.1, 47.1]]},
            {"type": "Polygon", "coordinates": [[[9.0, 47.0], [9.1, 47.1], [9.0, 47.1], [9.1, 47.0], [9.0, 47.0]]]},
            {"type": "Polygon", "coordinates": [[[9.0, 95.0], [9.1, 95.0], [9.1, 95.1], [9.0, 95.0]]]},
            {"type": "Polygon", "coordinates": "nonsense"},
        ],
    )
    def test_a_footprint_that_is_none(self, geometry: Any) -> None:
        item = grd()
        item["geometry"] = geometry
        assert asset_pixel_size(item, "vv") is None

    def test_no_geometry_at_all(self) -> None:
        item = grd()
        del item["geometry"]
        assert asset_pixel_size(item, "vv") is None

    @pytest.mark.parametrize("spacing", [0, -10, float("nan"), float("inf"), "ten", None])
    def test_a_spacing_that_is_none_falls_through_to_the_footprint(self, spacing: Any) -> None:
        assert asset_pixel_size(grd(**{"sar:pixel_spacing_azimuth": spacing}), "vv") == 144

    def test_another_asset_or_a_bare_item(self) -> None:
        assert asset_pixel_size(grd(), "vh") is None
        assert asset_pixel_size({"id": "x"}, "vv") is None
        assert asset_pixel_size({"id": "x", "properties": "p", "assets": []}, "vv") is None
