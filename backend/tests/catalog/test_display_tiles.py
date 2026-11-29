"""Which tiles the display check asks for and when an answer is an image (adr/0039 §4.2, §8.4; A2 plan §2, §6.3)."""

from __future__ import annotations

import pytest

from earthx.catalog.display_tiles import (
    TILE_REQUESTS,
    Tile,
    accept_image,
    check_bounds,
    check_tiles,
    tile_bounds_3857,
)

PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 32
JPEG = b"\xff\xd8\xff\xe0" + b"\0" * 32
WEBP = b"RIFF\0\0\0\0WEBPVP8 " + b"\0" * 32
SWITZERLAND = (5.9, 45.8, 10.5, 47.8)


def _width(bounds: tuple[float, float, float, float], z: int) -> float:
    return (bounds[2] - bounds[0]) / 360 * 2**z


@pytest.mark.parametrize("bounds", [SWITZERLAND, (11.2, 48.2, 11.6, 48.4), (-20.0, 30.0, 40.0, 70.0), (8.5, 47.3, 8.5001, 47.3001)])
def test_the_extent_is_two_to_four_tiles_wide(bounds: tuple[float, float, float, float]) -> None:
    tiles = check_tiles(bounds, outside_degrees=10)
    assert tiles is not None
    assert 2 <= _width(bounds, tiles.zoom) < 4 or tiles.zoom == 18
    assert 1 <= len(tiles.inside) <= 3 and len(set(tiles.inside)) == len(tiles.inside)
    assert all(tile.z == tiles.zoom for tile in tiles.inside)


def test_the_tiles_are_the_centre_and_two_corners() -> None:
    tiles = check_tiles(SWITZERLAND, outside_degrees=10)
    assert tiles is not None and tiles.zoom == 8
    centre, south_west, north_east = tiles.inside
    assert south_west.x < centre.x < north_east.x and north_east.y < centre.y < south_west.y


def test_the_zoom_stays_within_the_zooms_of_the_block() -> None:
    assert check_tiles(SWITZERLAND, outside_degrees=10, min_zoom=12, max_zoom=16).zoom == 12
    assert check_tiles(SWITZERLAND, outside_degrees=10, min_zoom=2, max_zoom=5).zoom == 5
    assert check_tiles(SWITZERLAND, outside_degrees=10, min_zoom=9, max_zoom=8) is None


def _lon_lat(tile: Tile) -> tuple[float, float, float, float]:
    import math

    n = 2**tile.z

    def lat(y: int) -> float:
        return math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * y / n))))

    return tile.x / n * 360 - 180, lat(tile.y + 1), (tile.x + 1) / n * 360 - 180, lat(tile.y)


@pytest.mark.parametrize("bounds", [SWITZERLAND, (-170.0, -60.0, 170.0, -10.0), (-30.0, -80.0, 30.0, 80.0)])
def test_the_tile_outside_lies_clear_of_the_widened_extent(bounds: tuple[float, float, float, float]) -> None:
    tiles = check_tiles(bounds, outside_degrees=10)
    assert tiles is not None
    west, south, east, north = _lon_lat(tiles.outside)
    clear = east < bounds[0] - 10 or west > bounds[2] + 10 or north < bounds[1] - 10 or south > bounds[3] + 10
    assert clear


def test_a_nearly_global_extent_has_no_place_outside() -> None:
    assert check_tiles((-180.0, -85.0, 180.0, 85.0), outside_degrees=10) is None
    assert check_tiles((-175.0, -80.0, 175.0, 80.0), outside_degrees=10) is None


def test_the_sample_adds_three_by_three_tiles_at_two_more_zooms() -> None:
    tiles = check_tiles(SWITZERLAND, outside_degrees=10, deep=True)
    assert tiles is not None and [len(grid) for grid in tiles.deep] == [9, 9]
    assert [grid[0].z for grid in tiles.deep] == [9, 10]
    assert tiles.deep_outside is not None and tiles.deep_outside.z == 10
    capped = check_tiles(SWITZERLAND, outside_degrees=10, max_zoom=8, deep=True)
    assert [grid[0].z for grid in capped.deep] == [8]
    assert check_tiles(SWITZERLAND, outside_degrees=10).deep == ()


def test_the_bounds_of_a_tile_in_web_mercator() -> None:
    assert tile_bounds_3857(Tile(0, 0, 0)) == pytest.approx((-20037508.34, -20037508.34, 20037508.34, 20037508.34))
    west, south, east, north = tile_bounds_3857(Tile(1, 1, 0))
    assert (west, south) == pytest.approx((0.0, 0.0)) and east == north


def test_no_kind_has_a_way_to_ask_for_tiles_before_a3() -> None:
    assert TILE_REQUESTS == {}


@pytest.mark.parametrize(
    ("footprint", "basis", "block", "regions", "expected"),
    [
        (SWITZERLAND, "source", None, [], SWITZERLAND),
        (SWITZERLAND, None, None, [], SWITZERLAND),
        (SWITZERLAND, "place", (0.0, 0.0, 1.0, 1.0), [], SWITZERLAND),
        (None, "publisher", (6.0, 46.0, 7.0, 47.0), [SWITZERLAND], (6.0, 46.0, 7.0, 47.0)),
        (SWITZERLAND, "catalog", (6.0, 46.0, 7.0, 47.0), [SWITZERLAND], (6.0, 46.0, 7.0, 47.0)),
        (None, "none", (100.0, 10.0, 101.0, 11.0), [SWITZERLAND], None),
        (None, "none", (6.0, 46.0, 7.0, 47.0), [], None),
        (None, "none", None, [SWITZERLAND], None),
    ],
)
def test_the_extent_of_the_check(footprint, basis, block, regions, expected) -> None:
    assert check_bounds(footprint, basis, block, regions) == expected


@pytest.mark.parametrize(
    ("status", "content_type", "body", "reason"),
    [
        (200, "image/png", PNG, None),
        (200, "image/PNG; charset=binary", PNG, None),
        (200, "image/jpeg", JPEG, None),
        (200, "image/webp", WEBP, None),
        (404, "image/png", PNG, "http_404"),
        (503, "text/html", b"busy", "http_503"),
        (200, "application/vnd.ogc.se_xml", b"<ServiceExceptionReport/>", "not_image"),
        (200, None, PNG, "not_image"),
        (200, "image/tiff", b"II*\0", "not_image"),
        (200, "image/png", b"<?xml version='1.0'?><ServiceExceptionReport/>", "bad_signature"),
        (200, "image/jpeg", PNG, "bad_signature"),
        (200, "image/webp", b"RIFF\0\0\0\0WAVEfmt ", "bad_signature"),
        (200, "image/png", PNG + b"\0" * 100, "too_large"),
    ],
)
def test_an_answer_is_accepted_as_an_image(status: int, content_type: str | None, body: bytes, reason: str | None) -> None:
    assert accept_image(status, content_type, body, max_bytes=100) == reason


def test_an_extent_across_the_antimeridian_is_checked_where_it_lies() -> None:
    pacific = (170.0, -20.0, -170.0, -10.0)
    tiles = check_tiles(pacific, outside_degrees=10)
    assert tiles is not None and 2 <= 20 / 360 * 2**tiles.zoom < 4
    for tile in tiles.inside:
        west, _, east, _ = _lon_lat(tile)
        assert west >= 160 or east <= -160
    west, south, east, north = _lon_lat(tiles.outside)
    assert not (south <= -10 + 10 and north >= -20 - 10 and (west >= 160 or east <= -160))
    assert check_bounds(None, "none", pacific, [(175.0, -30.0, 179.0, 0.0)]) == pacific
    assert check_bounds(None, "none", pacific, [(0.0, -30.0, 10.0, 0.0)]) is None


def test_a_block_too_coarse_for_a_tile_outside_has_none() -> None:
    assert check_tiles(SWITZERLAND, outside_degrees=10, max_zoom=0) is None
    coarse = check_tiles(SWITZERLAND, outside_degrees=10, max_zoom=4)
    assert coarse is None or coarse.outside.z == 4


def test_the_grid_of_a_low_zoom_holds_each_tile_once() -> None:
    tiles = check_tiles((-100.0, -60.0, 100.0, 60.0), outside_degrees=10, max_zoom=8, deep=True)
    assert tiles is not None and all(len(set(grid)) == len(grid) for grid in tiles.deep)
