"""T-A: a tile and a legend of a map image as the browser gets them (adr/0039 §4.2, §4.3; A3 plan §5)."""

from __future__ import annotations

import asyncio

import pytest

from earthx.access.map_images import MAX_AGE_S, Refused, Served, cache_control, map_legend, map_tile
from earthx.catalog.display import DisplayKind, DisplayRules
from earthx.catalog.display_tiles import BlockAddress, Tile, split_query
from earthx.readers.mapimage import MapImage, MapImageUnavailable

RULES = DisplayRules(paid_offer=False)
PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 64
BLOCK = BlockAddress(DisplayKind.MAP_WMS, "https://maps.example.org/ows?SERVICE=WMS&VERSION=1.3.0&REQUEST=GetMap"
                     "&CRS=EPSG:3857", "v1", layer="water", format="image/png", bounds=(11.2, 48.2, 11.6, 48.4),
                     min_zoom=6, max_zoom=16, legend="https://maps.example.org/legend.png")
# A tile over the extent at zoom 10, and one far away.
INSIDE = Tile(10, 544, 355)
OUTSIDE = Tile(10, 100, 355)


def _fetch(answer: MapImage | Exception, asked: list[str] | None = None):
    async def fetch(url: str) -> MapImage:
        if asked is not None:
            asked.append(url)
        if isinstance(answer, Exception):
            raise answer
        return answer

    return fetch


def test_an_image_goes_on_unchanged_with_the_time_of_the_source() -> None:
    asked: list[str] = []
    result = asyncio.run(map_tile(BLOCK, INSIDE, _fetch(MapImage(200, "image/png; mode=8bit", PNG, "max-age=60"),
                                                         asked), RULES))
    assert result == Served(PNG, "image/png", "max-age=60")
    query = dict(split_query(asked[0])[1])
    assert query["WIDTH"] == "256" and query["LAYERS"] == "water"


@pytest.mark.parametrize("tile", [Tile(5, 17, 11), Tile(17, 69632, 45440), OUTSIDE])
def test_a_tile_where_the_block_shows_nothing_asks_no_one(tile: Tile) -> None:
    asked: list[str] = []
    assert asyncio.run(map_tile(BLOCK, tile, _fetch(MapImage(200, "image/png", PNG), asked), RULES)) == Refused(
        204, "outside")
    assert asked == []


@pytest.mark.parametrize(
    ("answer", "reason"),
    [
        (MapImage(200, "image/png", b"<?xml version='1.0'?><ServiceExceptionReport/>"), "bad_signature"),
        (MapImage(200, "text/xml", b"<ServiceExceptionReport/>"), "not_image"),
        (MapImage(200, "image/png", PNG + b"\0" * (2 * 1024 * 1024)), "too_large"),
        (MapImage(404, None, b""), "http_404"),
        (MapImageUnavailable("robots"), "robots"),
    ],
)
def test_no_image_of_the_source_never_reaches_the_browser(answer: MapImage | Exception, reason: str) -> None:
    assert asyncio.run(map_tile(BLOCK, INSIDE, _fetch(answer), RULES)) == Refused(502, reason)


def test_a_block_of_a_kind_without_a_request_has_nothing() -> None:
    block = BlockAddress(DisplayKind.MAP_OGCAPI, "https://maps.example.org/ogc", "v", format="image/png")
    assert asyncio.run(map_tile(block, INSIDE, _fetch(MapImage(200, "image/png", PNG)), RULES)).status == 404


def test_the_legend_is_held_to_its_own_limit() -> None:
    assert asyncio.run(map_legend(BLOCK, _fetch(MapImage(200, "image/png", PNG)), RULES)) == Served(
        PNG, "image/png", "no-cache")
    big = MapImage(200, "image/png", PNG + b"\0" * (1024 * 1024))
    assert asyncio.run(map_legend(BLOCK, _fetch(big), RULES)) == Refused(502, "too_large")
    without = BlockAddress(DisplayKind.MAP_WMS, BLOCK.endpoint, "v", layer="water", format="image/png")
    assert asyncio.run(map_legend(without, _fetch(MapImage(200, "image/png", PNG)), RULES)) == Refused(404, "no_legend")


@pytest.mark.parametrize(
    ("source", "sent"),
    [
        (None, "no-cache"),
        ("", "no-cache"),
        ("public", "no-cache"),
        ("max-age=300", "max-age=300"),
        ("public, max-age=999999", f"max-age={MAX_AGE_S}"),
        ("private, max-age=60", "private, max-age=60"),
        ('max-age="120"', "max-age=120"),
        ("max-age=-5", "no-cache"),
        ("max-age=²", "no-cache"),
        ("no-cache, max-age=600", "no-cache"),
        ("max-age=600, no-store", "no-store"),
    ],
)
def test_a_browser_keeps_an_image_no_longer_than_the_source_allows(source: str | None, sent: str) -> None:
    assert cache_control(source) == sent


@pytest.mark.parametrize(("age", "sent"), [("3500", "max-age=100"), ("3600", "no-cache"), ("9999", "no-cache"),
                                           ("x", "max-age=3600"), (None, "max-age=3600")])
def test_the_age_a_cache_before_the_source_spent_is_taken_off(age: str | None, sent: str) -> None:
    assert cache_control("max-age=3600", age) == sent
