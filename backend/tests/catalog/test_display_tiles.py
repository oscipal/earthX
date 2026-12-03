"""Which tiles the display check asks for and when an answer is an image (adr/0039 §4.2, §8.4; A2 plan §2, §6.3)."""

from __future__ import annotations

import pytest

from earthx.catalog.display import DisplayKind
from earthx.catalog.display_tiles import (
    TILE_REQUESTS,
    BlockAddress,
    Tile,
    accept_image,
    check_bounds,
    check_tiles,
    extent_mismatch,
    overview,
    quote_value,
    split_query,
    tile_bounds_3857,
    unquote_value,
    with_query,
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


def test_a3_asks_for_the_tiles_of_wms_and_wmts_only() -> None:
    assert set(TILE_REQUESTS) == {DisplayKind.MAP_WMS, DisplayKind.MAP_WMTS}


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


# --- The tile request of A3 (A3 plan §2, §3) ---------------------------------------------------------------------------

WMS = BlockAddress(DisplayKind.MAP_WMS, "https://maps.example.org/ows?map=/x.map&SERVICE=WMS&VERSION=1.3.0"
                   "&REQUEST=GetMap&CRS=EPSG:3857", "v1", layer="roads,rivers", style=None, format="image/png",
                   legend="https://maps.example.org/legend.png")


def _query(url: str) -> dict[str, str]:
    return {key: unquote_value(value) for key, value in split_query(url)[1]}


def test_a_wms_tile_is_a_get_map_of_its_box_in_metres() -> None:
    url = TILE_REQUESTS[DisplayKind.MAP_WMS].tile(WMS, Tile(1, 1, 0), 256)
    query = _query(url)
    assert url.startswith("https://maps.example.org/ows?map=/x.map&SERVICE=WMS&VERSION=1.3.0&REQUEST=GetMap")
    assert query["CRS"] == "EPSG:3857" and query["LAYERS"] == "roads,rivers" and query["STYLES"] == ""
    assert (query["WIDTH"], query["HEIGHT"], query["FORMAT"], query["TRANSPARENT"]) == ("256", "256", "image/png", "TRUE")
    box = [float(v) for v in query["BBOX"].split(",")]
    assert box == pytest.approx(list(tile_bounds_3857(Tile(1, 1, 0))), abs=1e-3)
    assert box[0] == pytest.approx(0.0, abs=1e-3) and box[3] == pytest.approx(20037508.3428, abs=1e-3)


def test_a_wms_tile_in_jpeg_asks_for_no_transparency_and_names_its_style() -> None:
    block = BlockAddress(DisplayKind.MAP_WMS, "https://maps.example.org/wms?SERVICE=WMS&VERSION=1.1.1&REQUEST=GetMap"
                         "&SRS=EPSG:3857", "v", layer="Ortho Foto", style="grau", format="image/jpeg")
    url = TILE_REQUESTS[DisplayKind.MAP_WMS].tile(block, Tile(3, 4, 2), 512)
    query = _query(url)
    assert query["SRS"] == "EPSG:3857" and "CRS" not in query
    assert query["TRANSPARENT"] == "FALSE" and query["STYLES"] == "grau" and query["WIDTH"] == "512"
    assert "LAYERS=Ortho%20Foto" in url


def test_a_wmts_tile_fills_the_template() -> None:
    block = BlockAddress(DisplayKind.MAP_WMTS, "https://tiles.example.org/wmts/roads/default/gm/{zz}/{y}/{x}.png", "v",
                         layer="roads", style="default", format="image/png", tile_matrix_set="gm")
    assert TILE_REQUESTS[DisplayKind.MAP_WMTS].tile(block, Tile(5, 17, 11), 256) == (
        "https://tiles.example.org/wmts/roads/default/gm/05/11/17.png")
    block = BlockAddress(DisplayKind.MAP_WMTS, "https://tiles.example.org/wmts?TILEMATRIX=EPSG:3857:{z}&TILEROW={y}"
                         "&TILECOL={x}", "v", layer="roads", format="image/png", tile_matrix_set="EPSG:3857")
    assert TILE_REQUESTS[DisplayKind.MAP_WMTS].tile(block, Tile(12, 2140, 1420), 256).endswith(
        "TILEMATRIX=EPSG:3857:12&TILEROW=1420&TILECOL=2140")


@pytest.mark.parametrize("kind", [DisplayKind.MAP_WMS, DisplayKind.MAP_WMTS])
def test_the_legend_is_the_address_of_the_source_or_none(kind: DisplayKind) -> None:
    request = TILE_REQUESTS[kind]
    assert request.legend(WMS) == "https://maps.example.org/legend.png"
    assert request.legend(BlockAddress(kind, "https://maps.example.org/x", "v", legend=None)) is None
    assert request.legend(BlockAddress(kind, "https://maps.example.org/x", "v", legend="style")) is None


def test_a_query_is_read_and_written_without_urllib() -> None:
    assert unquote_value("a%20b+c%C3%A4%zz%2") == "a b cä%zz%2"
    assert quote_value("Straßen & Wege/1:2,3") == "Stra%C3%9Fen%20%26%20Wege/1:2,3"
    assert split_query("https://x.example.org/p?a=1&&b=&c#frag") == ("https://x.example.org/p", [("a", "1"), ("b", ""), ("c", "")])
    assert with_query("https://x.example.org/p", [("map", "%2Fx")], {"Q": "a b"}) == "https://x.example.org/p?map=%2Fx&Q=a%20b"
    assert with_query("https://x.example.org/p", []) == "https://x.example.org/p"


@pytest.mark.parametrize(
    ("source", "footprint", "basis", "mismatch"),
    [
        ((5.0, 45.0, 16.0, 55.0), (11.2, 48.2, 11.6, 48.4), "source", True),
        ((11.0, 48.0, 11.8, 48.6), (11.2, 48.2, 11.6, 48.4), "source", False),
        ((5.0, 45.0, 16.0, 55.0), (11.2, 48.2, 11.6, 48.4), None, True),
        ((5.0, 45.0, 16.0, 55.0), (11.2, 48.2, 11.6, 48.4), "place", True),
        ((5.0, 45.0, 16.0, 55.0), (11.2, 48.2, 11.6, 48.4), "publisher", False),
        ((5.0, 45.0, 16.0, 55.0), None, "source", False),
        (None, (11.2, 48.2, 11.6, 48.4), "source", False),
        # A point as footprint counts with about 11 km x 11 km: a town's service is no mismatch, a country's is.
        ((11.35, 48.25, 11.45, 48.35), (11.4, 48.3, 11.4, 48.3), "source", False),
        ((5.0, 45.0, 16.0, 55.0), (11.4, 48.3, 11.4, 48.3), "source", True),
    ],
)
def test_abort_rule_14_part_2_a_source_ten_times_the_entry(source, footprint, basis, mismatch: bool) -> None:
    assert extent_mismatch(source, footprint, basis) is mismatch


# --- The overview of the extent (A3b, Otto 01.12.2026) ------------------------------------------------------------------


@pytest.mark.parametrize("bounds", [SWITZERLAND, (11.2, 48.2, 11.6, 48.4), (-20.0, 30.0, 40.0, 70.0), (7.0, 46.0, 7.5, 46.8)])
def test_the_overview_covers_the_tiles_of_the_extent_in_about_512_pixels(bounds) -> None:
    tiles = check_tiles(bounds, outside_degrees=10)
    view = overview(bounds, tiles.zoom)
    assert view is not None and view.zoom == tiles.zoom
    assert max(view.columns, view.rows) * view.cell <= 512 < (max(view.columns, view.rows) + 1) * view.cell
    assert set(tiles.inside) <= set(view.tiles()) and len(view.tiles()) == view.columns * view.rows
    west, south, east, north = view.box
    first, last = tile_bounds_3857(view.tiles()[0]), tile_bounds_3857(view.tiles()[-1])
    assert (west, north, east, south) == (first[0], first[3], last[2], last[1])


def test_the_overview_is_never_coarser_than_the_least_zoom_of_the_block() -> None:
    tiles = check_tiles(SWITZERLAND, outside_degrees=10, min_zoom=8)
    view = overview(SWITZERLAND, tiles.zoom, min_zoom=tiles.zoom)
    assert view is not None and view.cell == 256
    one_less = overview(SWITZERLAND, tiles.zoom, min_zoom=tiles.zoom - 1)
    assert one_less is not None and one_less.cell >= 128
    # A strip at its least zoom would need more than 1024 pixels: no overview, the three places stay.
    assert overview((7.0, 46.0, 7.5, 46.8), 11, min_zoom=11) is None


def test_there_is_no_overview_across_the_antimeridian_or_of_a_long_strip() -> None:
    assert overview((170.0, -20.0, -170.0, -10.0), 3) is None
    strip = (7.0, 40.0, 7.5, 55.0)
    assert overview(strip, check_tiles(strip, outside_degrees=10).zoom) is None


def test_a_wms_draws_the_overview_and_a_wmts_does_not() -> None:
    block = BlockAddress(DisplayKind.MAP_WMS, "https://maps.example.org/wms?SERVICE=WMS&VERSION=1.3.0&REQUEST=GetMap"
                         "&CRS=EPSG:3857", "v1", layer="a")
    url = TILE_REQUESTS[DisplayKind.MAP_WMS].image(block, (1.0, 2.0, 3.0, 4.0), 512, 256)
    assert "WIDTH=512&HEIGHT=256&BBOX=1.0000,2.0000,3.0000,4.0000" in url
    wmts = BlockAddress(DisplayKind.MAP_WMTS, "https://maps.example.org/{z}/{x}/{y}.png", "v1")
    assert TILE_REQUESTS[DisplayKind.MAP_WMTS].image(wmts, (1.0, 2.0, 3.0, 4.0), 512, 512) is None


# --- GetFeatureInfo (A13 plan §2, §6) ----------------------------------------------------------------------------------

_INFO_130 = "https://maps.example.org/ows?map=/srv/water.map&SERVICE=WMS&VERSION=1.3.0&REQUEST=GetFeatureInfo&CRS=EPSG:3857"
_INFO_111 = "https://maps.example.org/ows?SERVICE=WMS&VERSION=1.1.1&REQUEST=GetFeatureInfo&SRS=EPSG:3857"


def _queried(info_endpoint: str | None = _INFO_130, layers: str | None = "rivers", fmt: str | None = "application/json",
             ) -> BlockAddress:
    return BlockAddress(DisplayKind.MAP_WMS, "https://maps.example.org/ows?SERVICE=WMS&VERSION=1.3.0&REQUEST=GetMap&CRS=EPSG:3857",
                        "v1", layer="rivers,lakes", style="", format="image/png", info_endpoint=info_endpoint,
                        info_layers=layers, info_format=fmt)


def _pairs(url: str) -> dict[str, str]:
    return {key: unquote_value(value) for key, value in split_query(url)[1]}


def test_a_wms_130_query_is_the_map_request_of_the_tile_with_the_pixel_as_i_and_j() -> None:
    tile = Tile(5, 17, 11)
    url = TILE_REQUESTS[DisplayKind.MAP_WMS].info(_queried(), tile, 100, 37, 256, 5)
    got = _pairs(url or "")
    drawn = _pairs(TILE_REQUESTS[DisplayKind.MAP_WMS].tile(_queried(), tile, 256))
    assert got["I"] == "100" and got["J"] == "37" and "X" not in got and "Y" not in got
    assert got["QUERY_LAYERS"] == "rivers" and got["LAYERS"] == "rivers,lakes"
    assert got["INFO_FORMAT"] == "application/json" and got["FEATURE_COUNT"] == "5" and got["EXCEPTIONS"] == "XML"
    assert got["REQUEST"] == "GetFeatureInfo" and got["VERSION"] == "1.3.0" and got["CRS"] == "EPSG:3857"
    assert got["map"] == "/srv/water.map"
    for name in ("BBOX", "WIDTH", "HEIGHT", "FORMAT", "STYLES"):
        assert got[name] == drawn[name]  # the source sees the image the user clicked on


def test_a_wms_111_query_uses_x_and_y_srs_and_the_exception_type_of_that_version() -> None:
    url = TILE_REQUESTS[DisplayKind.MAP_WMS].info(_queried(_INFO_111), Tile(5, 17, 11), 3, 250, 256, 1)
    got = _pairs(url or "")
    assert got["X"] == "3" and got["Y"] == "250" and "I" not in got and "J" not in got
    assert got["SRS"] == "EPSG:3857" and "CRS" not in got
    assert got["EXCEPTIONS"] == "application/vnd.ogc.se_xml"


@pytest.mark.parametrize(("i", "j"), [(-1, 0), (0, -1), (256, 0), (0, 256), (10**9, 5)])
def test_a_pixel_outside_the_tile_is_no_request(i: int, j: int) -> None:
    assert TILE_REQUESTS[DisplayKind.MAP_WMS].info(_queried(), Tile(5, 17, 11), i, j, 256, 5) is None


@pytest.mark.parametrize("block", [_queried(None), _queried(layers=None), _queried(fmt=None)])
def test_a_block_without_a_complete_query_asks_nothing(block: BlockAddress) -> None:
    assert TILE_REQUESTS[DisplayKind.MAP_WMS].info(block, Tile(5, 17, 11), 1, 1, 256, 5) is None


def test_a_value_with_reserved_characters_cannot_add_a_parameter() -> None:
    block = _queried(layers="a&LAYERS=x,b#c", fmt="text/plain&I=1")
    got = _pairs(TILE_REQUESTS[DisplayKind.MAP_WMS].info(block, Tile(5, 17, 11), 7, 2, 256, 5) or "")
    assert got["QUERY_LAYERS"] == "a&LAYERS=x,b#c" and got["INFO_FORMAT"] == "text/plain&I=1" and got["I"] == "7"
    assert got["LAYERS"] == "rivers,lakes"


def test_a_wmts_has_no_query_yet() -> None:
    block = BlockAddress(DisplayKind.MAP_WMTS, "https://tiles.example.org/{z}/{x}/{y}.png", "v1")
    assert TILE_REQUESTS[DisplayKind.MAP_WMTS].info(block, Tile(5, 17, 11), 1, 1, 256, 5) is None
