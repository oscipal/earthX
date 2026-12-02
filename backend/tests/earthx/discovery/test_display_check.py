"""The machine check of a display block with synthetic tiles (adr/0039 §8.4; A2 plan §6.3, F6).

No source is asked: a made-up way of asking for tiles names each tile, and the fetch answers from a table of images
written here with ``rasterio``.
"""

from __future__ import annotations

import asyncio
import math
import warnings

import numpy as np
import pytest
from rasterio.errors import NotGeoreferencedWarning
from rasterio.io import MemoryFile

from earthx.catalog import display_tiles
from earthx.catalog.display import DisplayKind, DisplayRules
from earthx.catalog.display_tiles import BlockAddress, Tile
from earthx.discovery.display_check import Answer, Unanswered, Verdict, check_block, decode, judge_images

RULES = DisplayRules(paid_offer=False)
SIZE = RULES.tile_size
BOUNDS = (5.9, 45.8, 10.5, 47.8)
BLOCK = BlockAddress(DisplayKind.MAP_WMS, "https://maps.example.org/wms", "etag-1", layer="a", format="image/png")


def _encode(bands: np.ndarray, driver: str = "PNG") -> bytes:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", NotGeoreferencedWarning)
        with MemoryFile() as memory:
            with memory.open(driver=driver, width=bands.shape[2], height=bands.shape[1], count=bands.shape[0],
                             dtype="uint8") as image:
                image.write(bands)
            return memory.read()


def _rgba(colour: tuple[int, int, int, int] = (0, 0, 0, 0), size: int = SIZE) -> np.ndarray:
    return np.stack([np.full((size, size), value, dtype=np.uint8) for value in colour])


def _map(seed: int = 0) -> np.ndarray:
    """A map: a ground in two colours and a band of a third, covering two thirds."""
    bands = _rgba((240, 230, 200, 255))
    bands[:, : SIZE // 3] = np.array([0, 0, 0, 0], dtype=np.uint8)[:, None, None]
    bands[0, 100 + seed : 140 + seed] = 30
    bands[2, 100 + seed : 140 + seed] = 160
    return bands


def _png(bands: np.ndarray) -> Answer:
    return Answer(200, "image/png", _encode(bands))


EMPTY = _png(_rgba())


def test_tiles_of_each_type_decode_to_rgba() -> None:
    bands = _map()
    for driver, data, kind in (("PNG", bands, "image/png"), ("JPEG", bands[:3], "image/jpeg"),
                               ("WEBP", bands, "image/webp")):
        image = decode(_encode(data, driver), SIZE)
        assert image is not None and image.shape == (SIZE, SIZE, 4), kind
    grey = decode(_encode(bands[:1]), SIZE)
    assert grey is not None and (grey[..., 3] == 255).all()
    assert decode(_encode(_map()), 512) is None
    assert decode(b"\x89PNG\r\n\x1a\nbroken", SIZE) is None


def test_a_transparent_colour_and_a_palette_are_read_as_alpha() -> None:
    bands = np.zeros((3, SIZE, SIZE), dtype=np.uint8)
    bands[0, :64] = 200
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        with MemoryFile() as memory:
            with memory.open(driver="PNG", width=SIZE, height=SIZE, count=3, dtype="uint8", nodata=0) as image:
                image.write(bands)
            keyed = memory.read()
        with MemoryFile() as memory:
            with memory.open(driver="PNG", width=SIZE, height=SIZE, count=1, dtype="uint8") as image:
                image.write((bands[:1] > 0).astype(np.uint8))
                image.write_colormap(1, {0: (0, 0, 0, 0), 1: (255, 0, 0, 255)})
            palette = memory.read()
    for body in (keyed, palette):
        image = decode(body, SIZE)
        assert image is not None and (image[..., 3] > 0).mean() == pytest.approx(0.25)



def test_a_tile_of_sixteen_bits_is_no_map_image() -> None:
    bands = (_map()[:3].astype(np.uint16) * 256)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        with MemoryFile() as memory:
            with memory.open(driver="PNG", width=SIZE, height=SIZE, count=3, dtype="uint16") as image:
                image.write(bands)
            body = memory.read()
    assert decode(body, SIZE) is None


def test_no_tile_inside_is_no_pass() -> None:
    assert judge_images([], EMPTY, RULES).reason == "no_tiles"


def test_a_map_passes_with_its_smallest_margin() -> None:
    verdict = judge_images([_png(_map(0)), _png(_map(5)), _png(_map(10))], EMPTY, RULES)
    assert (verdict.outcome, verdict.reason) == ("passed", "ok")
    assert verdict.margin is not None and verdict.margin >= 0


@pytest.mark.parametrize(
    ("inside", "outside", "reason"),
    [
        ([_rgba()] * 3, _rgba(), "empty"),
        ([_rgba((255, 255, 255, 255))] * 3, _rgba(), "monochrome"),
        ([_rgba((128, 128, 128, 255)), _rgba((128, 128, 128, 255))], _rgba(), "monochrome"),
        ([_map(0), _map(5)], _map(9), "outside_not_empty"),
    ],
)
def test_empty_one_coloured_and_misplaced_tiles_fail(inside, outside, reason: str) -> None:
    verdict = judge_images([_png(b) for b in inside], _png(outside), RULES)
    assert (verdict.outcome, verdict.reason) == ("failed", reason)


def test_a_layer_of_one_colour_on_a_transparent_ground_passes() -> None:
    bands = _rgba()
    bands[:, 50:90] = np.array([20, 60, 200, 255], dtype=np.uint8)[:, None, None]
    assert judge_images([_png(bands)], EMPTY, RULES).outcome == "passed"


def test_an_error_image_with_text_everywhere_fails_as_identical() -> None:
    error = _rgba((255, 255, 255, 255))
    error[:3, 120:130, 20:200] = 0  # a line of "text"
    answer = _png(error)
    assert judge_images([answer, answer, answer], answer, RULES).reason == "identical"


@pytest.mark.parametrize(
    ("answer", "outcome", "reason"),
    [
        (Answer(404, "image/png", b""), "failed", "http_404"),
        (Answer(503, "text/html", b""), "unchecked", "http_503"),
        (Answer(429, "text/plain", b""), "unchecked", "http_429"),
        (Answer(200, "application/vnd.ogc.se_xml", b"<ServiceExceptionReport/>"), "failed", "not_image"),
        (Answer(200, "image/png", b"<?xml version='1.0'?><ServiceExceptionReport/>"), "failed", "bad_signature"),
        (Answer(200, "image/png", b"\x89PNG\r\n\x1a\nbroken"), "failed", "undecodable"),
        (Answer(200, "image/png", _encode(_map()[:, :128, :128])), "failed", "undecodable"),
    ],
)
def test_a_tile_that_is_no_image_of_the_source(answer: Answer, outcome: str, reason: str) -> None:
    verdict = judge_images([_png(_map()), answer], EMPTY, RULES)
    assert (verdict.outcome, verdict.reason) == (outcome, reason)


def test_an_error_or_nothing_outside_the_extent_is_empty() -> None:
    inside = [_png(_map(0)), _png(_map(5))]
    assert judge_images(inside, Answer(404, "text/xml", b"<TileOutOfRange/>"), RULES).outcome == "passed"
    assert judge_images(inside, Answer(502, "text/html", b""), RULES).outcome == "unchecked"


class _Request:
    """Names each tile; the legend at ``legend``."""

    def __init__(self, legend: str | None = None) -> None:
        self._legend = legend

    def tile(self, block: BlockAddress, tile: Tile, size: int) -> str:
        return f"https://maps.example.org/tile/{tile.z}/{tile.x}/{tile.y}?size={size}"

    def image(self, block: BlockAddress, box: display_tiles.Bounds, width: int, height: int) -> None:
        return None

    def legend(self, block: BlockAddress) -> str | None:
        return self._legend


@pytest.fixture
def request_wms(monkeypatch: pytest.MonkeyPatch):
    def hook(legend: str | None = None) -> None:
        monkeypatch.setitem(display_tiles.TILE_REQUESTS, DisplayKind.MAP_WMS, _Request(legend))

    return hook


def _fetch(asked: list[str], *, outside_x: int, legend: Answer | None = None, fail: str | None = None):
    async def fetch(url: str) -> Answer:
        asked.append(url)
        if fail is not None:
            raise Unanswered(fail)
        if "legend" in url:
            assert legend is not None
            return legend
        x = int(url.split("/")[-2])
        return EMPTY if x == outside_x else _png(_map(x % 7))

    return fetch


def test_a_block_is_checked_with_three_tiles_and_one_outside(request_wms) -> None:
    request_wms("https://maps.example.org/legend.png")
    tiles = display_tiles.check_tiles(BOUNDS, outside_degrees=10)
    asked: list[str] = []
    legend = _png(_map())
    result = asyncio.run(check_block(BLOCK, BOUNDS, _fetch(asked, outside_x=tiles.outside.x, legend=legend), RULES))
    assert result.verdict.outcome == "passed" and result.deep is None and result.legend is True
    assert len(asked) == 5


def test_the_sample_is_checked_deeper(request_wms) -> None:
    request_wms()
    tiles = display_tiles.check_tiles(BOUNDS, outside_degrees=10, deep=True)
    asked: list[str] = []
    fetch = _fetch(asked, outside_x=tiles.outside.x)

    async def both(url: str) -> Answer:
        if f"/{tiles.deep_outside.z}/{tiles.deep_outside.x}/" in url:
            return EMPTY
        return await fetch(url)

    result = asyncio.run(check_block(BLOCK, BOUNDS, both, RULES, deep=True))
    assert result.deep is not None and result.deep.outcome == "passed"
    assert result.legend is None
    assert len(asked) == 4 + 2 * 9  # three inside and outside, then two grids (their place outside answered above)


def test_a_bad_legend_is_left_out_without_failing(request_wms) -> None:
    request_wms("https://maps.example.org/legend.png")
    tiles = display_tiles.check_tiles(BOUNDS, outside_degrees=10)
    bad = Answer(200, "text/html", b"<html/>")
    result = asyncio.run(check_block(BLOCK, BOUNDS, _fetch([], outside_x=tiles.outside.x, legend=bad), RULES))
    assert result.verdict.outcome == "passed" and result.legend is False


def test_a_source_without_an_answer_leaves_the_block_unchecked(request_wms) -> None:
    request_wms()
    result = asyncio.run(check_block(BLOCK, BOUNDS, _fetch([], outside_x=-1, fail="robots"), RULES))
    assert (result.verdict.outcome, result.verdict.reason) == ("unchecked", "robots")


def test_a_kind_without_a_way_to_ask_waits_for_its_task(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delitem(display_tiles.TILE_REQUESTS, DisplayKind.MAP_WMS)
    asked: list[str] = []
    result = asyncio.run(check_block(BLOCK, BOUNDS, _fetch(asked, outside_x=-1), RULES))
    assert (result.verdict.outcome, result.verdict.reason) == ("noted", "no_tile_request")
    assert asked == []


def test_an_extent_without_a_place_outside_is_noted(request_wms) -> None:
    request_wms()
    result = asyncio.run(check_block(BLOCK, (-180.0, -85.0, 180.0, 85.0), _fetch([], outside_x=-1), RULES))
    assert result.verdict.reason == "no_outside"


# --- The sample under shown tiles (A3, Otto 30.11.2026) ----------------------------------------------------------------


def _tile_of(lon: float, lat: float, z: int) -> Tile:
    n = 2**z
    y = (1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n
    return Tile(z, int((lon + 180) / 360 * n), int(y))


def _dot() -> np.ndarray:
    bands = _rgba()
    bands[:, 100:124, 100:124] = np.array([200, 30, 30, 255], dtype=np.uint8)[:, None, None]
    return bands


def _points(asked: list[str], point: tuple[float, float], *, until: int = 30):
    """A layer of one point near the south-west corner, drawn up to zoom ``until``; empty everywhere else."""

    async def fetch(url: str) -> Answer:
        asked.append(url)
        z, x, y = (int(v) for v in url.split("?")[0].rsplit("/", 3)[1:])
        return _png(_dot()) if z <= until and _tile_of(*point, z) == Tile(z, x, y) else EMPTY

    return fetch


def _zxy(url: str) -> Tile:
    z, x, y = (int(v) for v in url.split("?")[0].rsplit("/", 3)[1:])
    return Tile(z, x, y)


def test_a_layer_of_points_passes_the_sample_under_its_shown_tiles(request_wms) -> None:
    request_wms()
    point = (6.0, 45.9)
    asked: list[str] = []
    result = asyncio.run(check_block(BLOCK, BOUNDS, _points(asked, point), RULES, deep=True))
    assert result.verdict.outcome == "passed"
    assert result.deep == Verdict("passed", "ok", result.verdict.margin) and result.narrowed
    tiles = display_tiles.check_tiles(BOUNDS, outside_degrees=10, deep=True)
    deeper = [_zxy(url) for url in asked if _zxy(url).z > tiles.zoom and _zxy(url) != tiles.deep_outside]
    shown = _tile_of(*point, tiles.zoom)
    assert all((t.x >> (t.z - shown.z), t.y >> (t.z - shown.z)) == (shown.x, shown.y) for t in deeper)
    assert len([t for t in deeper if t.z == tiles.zoom + 1]) == 4  # the children of the one tile that showed


def test_a_level_is_empty_only_when_nothing_under_the_shown_tiles_shows(request_wms) -> None:
    request_wms()
    tiles = display_tiles.check_tiles(BOUNDS, outside_degrees=10, deep=True)
    result = asyncio.run(check_block(BLOCK, BOUNDS, _points([], (6.0, 45.9), until=tiles.zoom), RULES, deep=True))
    assert result.verdict.outcome == "passed" and result.deep == Verdict("failed", "empty")


def test_a_map_everywhere_is_not_narrowed(request_wms) -> None:
    request_wms()
    tiles = display_tiles.check_tiles(BOUNDS, outside_degrees=10, deep=True)
    fetch = _fetch([], outside_x=tiles.outside.x)

    async def both(url: str) -> Answer:
        return EMPTY if f"/{tiles.deep_outside.z}/{tiles.deep_outside.x}/" in url else await fetch(url)

    result = asyncio.run(check_block(BLOCK, BOUNDS, both, RULES, deep=True))
    assert result.deep is not None and result.deep.outcome == "passed" and not result.narrowed


# --- The overview picks the tiles inside (A3b, Otto 01.12.2026) --------------------------------------------------------


class _Drawn(_Request):
    """A source that also draws one image of a box: the overview."""

    def image(self, block: BlockAddress, box: display_tiles.Bounds, width: int, height: int) -> str:
        return f"https://maps.example.org/overview?w={width}&h={height}"


def _patch(view: display_tiles.Overview, shown: set[Tile]) -> Answer:
    """The overview with a map in the cells of ``shown``."""
    bands = np.zeros((4, view.rows * view.cell, view.columns * view.cell), dtype=np.uint8)
    for tile in shown:
        c, r = tile.x - view.x0, tile.y - view.y0
        bands[:, r * view.cell:(r + 1) * view.cell, c * view.cell:(c + 1) * view.cell] = \
            np.array([200, 30, 30, 255], dtype=np.uint8)[:, None, None]
    return _png(bands)


def _part(asked: list[str], shown: set[Tile], overview: Answer | None):
    """A layer that shows only in the tiles of ``shown``; ``overview`` answers the overview."""

    async def fetch(url: str) -> Answer:
        asked.append(url)
        if "overview" in url:
            assert overview is not None
            return overview
        tile = _zxy(url)
        return _png(_map(tile.x % 7)) if tile in shown else EMPTY

    return fetch


@pytest.fixture
def drawn(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(display_tiles.TILE_REQUESTS, DisplayKind.MAP_WMS, _Drawn())


def _view() -> tuple[display_tiles.CheckTiles, display_tiles.Overview]:
    tiles = display_tiles.check_tiles(BOUNDS, outside_degrees=10)
    view = display_tiles.overview(BOUNDS, tiles.zoom)
    assert tiles is not None and view is not None
    return tiles, view


def _elsewhere(tiles: display_tiles.CheckTiles, view: display_tiles.Overview) -> Tile:
    return next(t for t in view.tiles() if t not in tiles.inside and display_tiles.tile_meets(t, BOUNDS))


def test_a_layer_in_part_of_its_extent_is_checked_where_the_overview_shows_it(drawn) -> None:
    tiles, view = _view()
    shown = {_elsewhere(tiles, view)}
    asked: list[str] = []
    result = asyncio.run(check_block(BLOCK, BOUNDS, _part(asked, shown, _patch(view, shown)), RULES))
    assert (result.verdict.outcome, result.overview) == ("passed", "changed")
    assert len(asked) == 1 + 1 + 1 and "overview" in asked[0]  # overview, the one tile with content, outside
    assert f"w={view.columns * view.cell}&h={view.rows * view.cell}" in asked[0]


def test_without_the_overview_the_same_layer_was_empty(request_wms) -> None:
    request_wms()
    tiles, view = _view()
    result = asyncio.run(check_block(BLOCK, BOUNDS, _part([], {_elsewhere(tiles, view)}, None), RULES))
    assert (result.verdict.reason, result.overview) == ("empty", "none")


def test_an_empty_overview_leaves_the_places_and_the_verdict_empty(drawn) -> None:
    tiles, view = _view()
    asked: list[str] = []
    result = asyncio.run(check_block(BLOCK, BOUNDS, _part(asked, set(), _patch(view, set())), RULES))
    assert (result.verdict.reason, result.overview) == ("empty", "empty")
    assert {_zxy(url) for url in asked[1:]} == {*tiles.inside, tiles.outside}


def test_an_overview_that_is_no_image_leaves_the_places(drawn) -> None:
    tiles, _ = _view()
    shown = set(tiles.inside)
    for answer in (Answer(400, "application/vnd.ogc.se_xml", b"<ServiceExceptionReport/>"),
                   Answer(503, "text/html", b"")):
        result = asyncio.run(check_block(BLOCK, BOUNDS, _part([], shown, answer), RULES))
        assert (result.verdict.outcome, result.overview) == ("passed", "unusable")


def test_where_the_places_show_the_overview_changes_nothing(drawn) -> None:
    tiles, view = _view()
    shown = set(tiles.inside) | {_elsewhere(tiles, view)}
    asked: list[str] = []
    result = asyncio.run(check_block(BLOCK, BOUNDS, _part(asked, shown, _patch(view, shown)), RULES))
    assert (result.verdict.outcome, result.overview) == ("passed", "same")
    assert {_zxy(url) for url in asked[1:]} == {*tiles.inside, tiles.outside}


def test_a_place_without_content_takes_the_nearest_tile_with_content(drawn) -> None:
    tiles, view = _view()
    centre, *corners = tiles.inside
    other = min((t for t in view.tiles() if t not in tiles.inside and display_tiles.tile_meets(t, BOUNDS)),
                key=lambda t: (t.x - centre.x) ** 2 + (t.y - centre.y) ** 2)
    shown = {other, *corners}
    asked: list[str] = []
    result = asyncio.run(check_block(BLOCK, BOUNDS, _part(asked, shown, _patch(view, shown)), RULES))
    assert (result.verdict.outcome, result.overview) == ("passed", "moved")
    assert {_zxy(url) for url in asked[1:-1]} == shown


class _DrawnWithLegend(_Drawn):
    def legend(self, block: BlockAddress) -> str | None:
        return "https://maps.example.org/legend.png"


def test_each_request_of_a_check_is_named_for_the_log(monkeypatch: pytest.MonkeyPatch) -> None:
    # A3b: a timeout in the log tells an overview from a tile and a legend.
    from earthx.discovery.display_run import gateway_fetch
    from earthx.gateway import GatewayResponse

    monkeypatch.setitem(display_tiles.TILE_REQUESTS, DisplayKind.MAP_WMS, _DrawnWithLegend())
    tiles, view = _view()
    answer = _part([], set(tiles.inside), _patch(view, set(tiles.inside)))
    named: list[tuple[str, str]] = []

    class _Gateway:
        async def get(self, url: str, *, retry: bool, kind: str) -> GatewayResponse:
            named.append((kind, "overview" if "overview" in url else "legend" if "legend" in url else "tile"))
            got = await answer(url.replace("legend.png", "tile/0/0/0")) if "legend" in url else await answer(url)
            return GatewayResponse(got.status, {"content-type": got.content_type or ""}, got.body)

    result = asyncio.run(check_block(BLOCK, BOUNDS, gateway_fetch(_Gateway(), "tile"), RULES))
    assert result.verdict.outcome == "passed"
    assert all(kind == what for kind, what in named)
    assert [kind for kind, _ in named].count("overview") == 1 and ("legend", "legend") in named
