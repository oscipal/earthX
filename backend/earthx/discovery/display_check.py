"""The machine check of one display block (adr/0039 §8.4; A2 plan §6.3): three tiles inside its extent and one far
outside, fetched the way the map will fetch them, and judged as images.

A block passes when every tile inside is an image of the source (``catalog.display_tiles.accept_image``) that decodes
to the size asked for (outside, an error or no image counts as empty: a source may refuse a tile beyond its extent),
the three tiles inside are not byte for byte the tile outside, at least one of them covers
``min_cover_share``, together they hold at least ``min_colours`` colours with a spread of the brightness of at least
``min_spread``, and the tile outside covers less than ``outside_max_cover_share``. The sample looks deeper at two more
zoom levels, at up to nine tiles each that lie under a tile of the level above that showed something (A3, Otto
30.11.2026): a layer of points is rightly empty in most tiles at a high zoom, so a level fails as empty only when none of
the tiles under its shown parents shows anything. A source that does not answer (``429``, ``5xx``, no answer) leaves the block ``unchecked``.

Before it picks the tiles inside, the check asks a WMS for one overview of the whole extent
(``catalog.display_tiles.overview``) and takes the tile with content nearest each of the three places (A3b, Otto
01.12.2026): a layer that shows only in a part of its extent is no longer judged ``empty`` at an empty corner. An overview
that is no image, or shows nothing, leaves the three places as they were. :attr:`BlockCheck.overview` says what it did.

Every fully transparent pixel counts as one colour, and the spread is that of the brightness on white (A2 plan F6): a
layer in one colour on a transparent ground passes, an image of one colour does not. Tiles are decoded from memory with
``rasterio``; nothing of them is kept or logged.
"""

from __future__ import annotations

import asyncio
import warnings
from collections.abc import Callable, Sequence
from dataclasses import dataclass

import numpy as np
from rasterio.errors import NotGeoreferencedWarning, RasterioError
from rasterio.io import MemoryFile

from earthx.catalog.display import DisplayKind, DisplayRules
from earthx.catalog.display_tiles import (
    TILE_REQUESTS,
    BlockAddress,
    Bounds,
    Overview,
    Tile,
    accept_image,
    check_tiles,
    overview,
    tile_meets,
)
from earthx.discovery.display_fetch import Answer, Fetch, Unanswered, labelled
from earthx.gateway import SourcesStopped

__all__ = [
    "INFO_WINDOW",
    "VERDICTS",
    "BlockCheck",
    "Fetch",
    "Answer",
    "Spot",
    "Unanswered",
    "Verdict",
    "best_pixel",
    "check_block",
    "decode",
    "judge_images",
    "spot_of",
]

#: The side in pixels of the window whose centre a query of ``GetFeatureInfo`` asks about (A13 §6).
INFO_WINDOW = 32


@dataclass(frozen=True, slots=True)
class Verdict:
    """``passed``, ``failed`` or ``unchecked``, a code, and for a pass the smallest distance to a threshold."""

    outcome: str
    reason: str
    margin: float | None = None


@dataclass(frozen=True, slots=True)
class Spot:
    """A place on a tile of the check, where it shows something: the tile and the pixel (``i`` across, ``j`` down)."""

    tile: Tile
    i: int
    j: int


@dataclass(frozen=True, slots=True)
class BlockCheck:
    verdict: Verdict
    #: The deeper check of the sample; ``None`` outside it.
    deep: Verdict | None = None
    #: Whether the legend of the source passed; ``None`` where the block names none.
    legend: bool | None = None
    #: Whether the sample left out tiles under an empty parent (counted by the run).
    narrowed: bool = False
    #: What the overview did: ``none`` (not asked for), ``unusable``, ``empty``, ``same`` (the three places show),
    #: ``moved`` (tiles taken elsewhere), ``changed`` (moved, and the three places would all have been empty by the
    #: overview while the verdict is not ``empty``: how often the overview changes the result, A3b).
    overview: str = "none"
    #: Where the first tile that shows something has the most covered pixels: the place the query of a block is tried at
    #: (A13 §6). ``None`` where the check did not pass.
    spot: Spot | None = None


_UNREADABLE = Verdict("failed", "undecodable")


def _transient(status: int) -> bool:
    return status == 429 or status >= 500


def decode(body: bytes, size: int, height: int | None = None) -> np.ndarray | None:
    """The image as ``height`` (else ``size``) × ``size`` × 4 RGBA bytes; ``None`` where it does not decode or has
    another size."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", NotGeoreferencedWarning)
            with MemoryFile(body) as memory, memory.open() as image:
                if (image.width, image.height) != (size, size if height is None else height) \
                        or not 1 <= image.count <= 4:
                    return None
                bands = image.read()
                colormap = image.colormap(1) if image.count == 1 and image.colorinterp[0].name == "palette" else None
                # A PNG without alpha may name a transparent colour (tRNS); GDAL gives it as nodata, in the mask.
                mask = image.dataset_mask()[None] if colormap is None and image.count in (1, 3) else None
    except (RasterioError, ValueError):
        return None
    if bands.dtype != np.uint8:
        return None
    if colormap is not None:
        table = np.zeros((256, 4), dtype=np.uint8)
        for index, colour in colormap.items():
            table[index] = colour
        return table[bands[0]]
    if bands.shape[0] in (1, 2):
        grey = np.repeat(bands[:1], 3, axis=0)
        bands = np.concatenate([grey, bands[1:2] if mask is None else mask.astype(np.uint8)])
    elif bands.shape[0] == 3:
        alpha = np.full_like(bands[:1], 255) if mask is None else mask.astype(np.uint8)
        bands = np.concatenate([bands, alpha])
    return np.moveaxis(bands, 0, -1)


def _cover(image: np.ndarray) -> float:
    return float(np.count_nonzero(image[..., 3])) / (image.shape[0] * image.shape[1])


def best_pixel(image: np.ndarray, window: int = INFO_WINDOW) -> tuple[int, int] | None:
    """The centre (``i`` across, ``j`` down) of the window of ``window`` pixels square with the most covering pixels
    (alpha > 0); the first of equal ones from the top left. ``None`` for an image that covers nothing."""
    covered = image[..., 3] > 0
    if not covered.any():
        return None
    side = max(1, min(window, *covered.shape))
    table = np.pad(covered.astype(np.int64).cumsum(0).cumsum(1), ((1, 0), (1, 0)))
    sums = table[side:, side:] - table[:-side, side:] - table[side:, :-side] + table[:-side, :-side]
    j, i = np.unravel_index(int(np.argmax(sums)), sums.shape)
    return int(i) + side // 2, int(j) + side // 2


def _colours_and_spread(images: Sequence[np.ndarray]) -> tuple[int, float]:
    pixels = np.concatenate([image.reshape(-1, 4) for image in images]).astype(np.uint32)
    pixels[pixels[:, 3] == 0] = 0
    colours = len(np.unique(pixels[:, 0] << 24 | pixels[:, 1] << 16 | pixels[:, 2] << 8 | pixels[:, 3]))
    alpha = pixels[:, 3:4] / 255.0
    on_white = pixels[:, :3] * alpha + 255.0 * (1.0 - alpha)
    brightness = on_white @ np.array([0.299, 0.587, 0.114])
    return colours, float(brightness.std())


def _image(answer: Answer, size: int, max_bytes: int, height: int | None = None) -> np.ndarray | Verdict:
    reason = accept_image(answer.status, answer.content_type, answer.body, max_bytes=max_bytes)
    if reason is not None:
        return Verdict("unchecked" if _transient(answer.status) else "failed", reason)
    image = decode(answer.body, size, height)
    return _UNREADABLE if image is None else image


def judge_images(inside: Sequence[Answer], outside: Answer, rules: DisplayRules) -> Verdict:
    """The verdict on the tiles inside the extent and the one outside (adr/0039 §8.4)."""
    if not inside:
        return Verdict("failed", "no_tiles")
    images = []
    for answer in inside:
        image = _image(answer, rules.tile_size, rules.max_tile_bytes)
        if isinstance(image, Verdict):
            return image
        images.append(image)
    far = _image(outside, rules.tile_size, rules.max_tile_bytes)
    if isinstance(far, Verdict) and far.outcome == "unchecked":
        return far
    # A source that answers outside its extent with an error or no image has nothing there: that is empty.
    far_cover = 0.0 if isinstance(far, Verdict) else _cover(far)
    cover = max(_cover(image) for image in images)
    if cover < rules.min_cover_share:
        return Verdict("failed", "empty")
    colours, spread = _colours_and_spread(images)
    if colours < rules.min_colours or spread < rules.min_spread:
        return Verdict("failed", "monochrome")
    if not isinstance(far, Verdict) and all(answer.body == outside.body for answer in inside):
        return Verdict("failed", "identical")
    if far_cover >= rules.outside_max_cover_share:
        return Verdict("failed", "outside_not_empty")
    margin = min(
        cover / rules.min_cover_share - 1,
        colours / rules.min_colours - 1,
        spread / rules.min_spread - 1,
        1 - far_cover / rules.outside_max_cover_share,
    )
    return Verdict("passed", "ok", round(margin, 4))


#: Per kind of block, how its tiles are judged. Map images here; a raster of our own tiler is PNG with alpha and is
#: judged the same (A6); vector tiles bring their own judge with A4.
VERDICTS: dict[DisplayKind, Callable[[Sequence[Answer], Answer, DisplayRules], Verdict]] = {
    DisplayKind.MAP_WMS: judge_images,
    DisplayKind.MAP_WMTS: judge_images,
    DisplayKind.MAP_OGCAPI: judge_images,
    DisplayKind.RASTER: judge_images,
}


async def _fetch_all(fetch: Fetch, urls: Sequence[str]) -> list[Answer] | Verdict:
    answers = await asyncio.gather(*(fetch(url) for url in urls), return_exceptions=True)
    # The stop of the server (M6-31) before any verdict: an unanswered tile beside it must not book the block.
    for answer in answers:
        if isinstance(answer, SourcesStopped):
            raise answer
    for answer in answers:
        if isinstance(answer, Unanswered):
            return Verdict("unchecked", answer.reason)
        if isinstance(answer, BaseException):
            raise answer
    return list(answers)  # type: ignore[arg-type]


#: Tiles of one deeper level of the sample, as the 3 × 3 grid had.
DEEP_TILES = 9


async def _judge(
    block: BlockAddress, inside: Sequence[Tile], outside: Tile, fetch: Fetch, rules: DisplayRules
) -> tuple[Verdict, list[Answer]]:
    """The verdict on the tiles, and their answers (inside, then outside)."""
    request = TILE_REQUESTS[block.kind]
    urls = [request.tile(block, tile, rules.tile_size) for tile in (*inside, outside)]
    answers = await _fetch_all(fetch, urls)
    if isinstance(answers, Verdict):
        return answers, []
    return VERDICTS[block.kind](answers[:-1], answers[-1], rules), answers


def _shows(answer: Answer, rules: DisplayRules) -> bool:
    image = _image(answer, rules.tile_size, rules.max_tile_bytes)
    return not isinstance(image, Verdict) and _cover(image) >= rules.min_cover_share


def spot_of(inside: Sequence[Tile], answers: Sequence[Answer], rules: DisplayRules) -> Spot | None:
    """The place for the query of a block: of the first tile inside whose image covers ``min_cover_share``, the pixel at
    the centre of the window with most cover (A13 §6)."""
    for tile, answer in zip(inside, answers, strict=False):
        image = _image(answer, rules.tile_size, rules.max_tile_bytes)
        if isinstance(image, Verdict) or _cover(image) < rules.min_cover_share:
            continue
        if (pixel := best_pixel(image)) is not None:
            return Spot(tile, *pixel)
    return None


def _under_shown(level: Sequence[Tile], answers: Sequence[Answer], centre: Tile, rules: DisplayRules) -> list[Tile]:
    """The tiles of the next zoom under the tiles of ``level`` that show something, nearest ``centre`` first, at most
    :data:`DEEP_TILES`."""
    shown = [tile for tile, answer in zip(level, answers, strict=False) if _shows(answer, rules)]
    children = dict.fromkeys(Tile(t.z + 1, 2 * t.x + dx, 2 * t.y + dy) for t in shown for dy in (0, 1) for dx in (0, 1))
    return sorted(children, key=lambda t: ((t.x - centre.x) ** 2 + (t.y - centre.y) ** 2, t))[:DEEP_TILES]


def _nearest(places: Sequence[Tile], shown: Sequence[Tile]) -> tuple[Tile, ...]:
    """For each place in turn, the tile of ``shown`` nearest it that no place took before."""
    left, chosen = list(shown), []
    for place in places:
        if not left:
            break
        best = min(left, key=lambda t: ((t.x - place.x) ** 2 + (t.y - place.y) ** 2, t))
        left.remove(best)
        chosen.append(best)
    return tuple(chosen)


async def _from_overview(
    block: BlockAddress, bounds: Bounds, places: tuple[Tile, ...], fetch: Fetch, rules: DisplayRules
) -> tuple[tuple[Tile, ...], str]:
    """The tiles inside taken where the overview shows something, and what the overview did (:class:`BlockCheck`).
    An overview without an answer or image leaves the places; their own tiles then tell."""
    view: Overview | None = overview(bounds, places[0].z, block.min_zoom)
    url = None if view is None else TILE_REQUESTS[block.kind].image(
        block, view.box, view.columns * view.cell, view.rows * view.cell)
    if view is None or url is None:
        return places, "none"
    try:
        answer = await labelled("overview", fetch)(url)
    except Unanswered:
        return places, "unusable"
    image = _image(answer, view.columns * view.cell, rules.max_tile_bytes, view.rows * view.cell)
    if isinstance(image, Verdict):
        return places, "unusable"

    def shows(tile: Tile) -> bool:
        c, r = tile.x - view.x0, tile.y - view.y0
        return _cover(image[r * view.cell:(r + 1) * view.cell, c * view.cell:(c + 1) * view.cell]) \
            >= rules.min_cover_share

    shown = [tile for tile in view.tiles() if tile_meets(tile, bounds) and shows(tile)]
    if not shown:
        return places, "empty"
    if all(shows(place) for place in places):
        return places, "same"
    # Where none of the three places shows, the check would have been empty without the overview.
    return _nearest(places, shown), "moved" if any(shows(place) for place in places) else "changed"


async def _legend(block: BlockAddress, fetch: Fetch, rules: DisplayRules) -> bool | None:
    url = TILE_REQUESTS[block.kind].legend(block)
    if url is None:
        return None
    try:
        answer = await labelled("legend", fetch)(url)
    except Unanswered:
        return False
    if accept_image(answer.status, answer.content_type, answer.body, max_bytes=rules.max_legend_bytes) is not None:
        return False
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", NotGeoreferencedWarning)
        try:
            with MemoryFile(answer.body) as memory, memory.open():
                return True
        except (RasterioError, ValueError):
            return False


async def check_block(
    block: BlockAddress, bounds: Bounds, fetch: Fetch, rules: DisplayRules, *, deep: bool = False
) -> BlockCheck:
    """Check one block against the extent ``bounds`` (``catalog.display_tiles.check_bounds``). A kind without a way to
    ask for its tiles or to judge them is ``noted`` (``no_tile_request``): the block waits for its task."""
    if block.kind not in TILE_REQUESTS or block.kind not in VERDICTS:
        return BlockCheck(Verdict("noted", "no_tile_request"))
    tiles = check_tiles(
        bounds, outside_degrees=rules.outside_min_degrees, min_zoom=block.min_zoom, max_zoom=block.max_zoom, deep=deep
    )
    if tiles is None:
        return BlockCheck(Verdict("noted", "no_outside"))
    inside, view = await _from_overview(block, bounds, tiles.inside, fetch, rules)
    verdict, answers = await _judge(block, inside, tiles.outside, fetch, rules)
    if view == "changed" and verdict.reason == "empty":
        view = "moved"
    legend = await _legend(block, fetch, rules) if verdict.outcome == "passed" else None
    spot = spot_of(inside, answers[:-1], rules) if verdict.outcome == "passed" else None
    if not deep or verdict.outcome != "passed":
        return BlockCheck(verdict, None, legend, overview=view, spot=spot)
    deeper = Verdict("passed", "ok", verdict.margin)
    if tiles.deep_outside is None:
        return BlockCheck(verdict, Verdict("unchecked", "no_outside"), legend, overview=view, spot=spot)
    level, level_answers, narrowed = list(inside), answers[:-1], False
    for grid in tiles.deep:
        centre = grid[len(grid) // 2]
        if centre.z == level[0].z + 1:
            chosen = _under_shown(level, level_answers, centre, rules)
            narrowed = narrowed or any(not _shows(answer, rules) for answer in level_answers)
        else:  # the block stops at the zoom of the check: the grid there, as before
            chosen = list(grid)
        result, got = await _judge(block, chosen, tiles.deep_outside, fetch, rules)
        if result.outcome != "passed":
            deeper = result
            break
        level, level_answers = chosen, got[:-1]
    return BlockCheck(verdict, deeper, legend, narrowed, view, spot)
