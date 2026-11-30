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
    Tile,
    accept_image,
    check_tiles,
)
from earthx.discovery.display_fetch import Answer, Fetch, Unanswered

__all__ = [
    "VERDICTS",
    "BlockCheck",
    "Fetch",
    "Answer",
    "Unanswered",
    "Verdict",
    "check_block",
    "decode",
    "judge_images",
]


@dataclass(frozen=True, slots=True)
class Verdict:
    """``passed``, ``failed`` or ``unchecked``, a code, and for a pass the smallest distance to a threshold."""

    outcome: str
    reason: str
    margin: float | None = None


@dataclass(frozen=True, slots=True)
class BlockCheck:
    verdict: Verdict
    #: The deeper check of the sample; ``None`` outside it.
    deep: Verdict | None = None
    #: Whether the legend of the source passed; ``None`` where the block names none.
    legend: bool | None = None
    #: Whether the sample left out tiles under an empty parent (counted by the run).
    narrowed: bool = False


_UNREADABLE = Verdict("failed", "undecodable")


def _transient(status: int) -> bool:
    return status == 429 or status >= 500


def decode(body: bytes, size: int) -> np.ndarray | None:
    """The tile as ``size`` × ``size`` × 4 RGBA bytes; ``None`` where it does not decode or has another size."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", NotGeoreferencedWarning)
            with MemoryFile(body) as memory, memory.open() as image:
                if (image.width, image.height) != (size, size) or not 1 <= image.count <= 4:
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


def _colours_and_spread(images: Sequence[np.ndarray]) -> tuple[int, float]:
    pixels = np.concatenate([image.reshape(-1, 4) for image in images]).astype(np.uint32)
    pixels[pixels[:, 3] == 0] = 0
    colours = len(np.unique(pixels[:, 0] << 24 | pixels[:, 1] << 16 | pixels[:, 2] << 8 | pixels[:, 3]))
    alpha = pixels[:, 3:4] / 255.0
    on_white = pixels[:, :3] * alpha + 255.0 * (1.0 - alpha)
    brightness = on_white @ np.array([0.299, 0.587, 0.114])
    return colours, float(brightness.std())


def _image(answer: Answer, size: int, max_bytes: int) -> np.ndarray | Verdict:
    reason = accept_image(answer.status, answer.content_type, answer.body, max_bytes=max_bytes)
    if reason is not None:
        return Verdict("unchecked" if _transient(answer.status) else "failed", reason)
    image = decode(answer.body, size)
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


def _under_shown(level: Sequence[Tile], answers: Sequence[Answer], centre: Tile, rules: DisplayRules) -> list[Tile]:
    """The tiles of the next zoom under the tiles of ``level`` that show something, nearest ``centre`` first, at most
    :data:`DEEP_TILES`."""
    shown = [tile for tile, answer in zip(level, answers, strict=False) if _shows(answer, rules)]
    children = dict.fromkeys(Tile(t.z + 1, 2 * t.x + dx, 2 * t.y + dy) for t in shown for dy in (0, 1) for dx in (0, 1))
    return sorted(children, key=lambda t: ((t.x - centre.x) ** 2 + (t.y - centre.y) ** 2, t))[:DEEP_TILES]


async def _legend(block: BlockAddress, fetch: Fetch, rules: DisplayRules) -> bool | None:
    url = TILE_REQUESTS[block.kind].legend(block)
    if url is None:
        return None
    try:
        answer = await fetch(url)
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
    verdict, answers = await _judge(block, tiles.inside, tiles.outside, fetch, rules)
    legend = await _legend(block, fetch, rules) if verdict.outcome == "passed" else None
    if not deep or verdict.outcome != "passed":
        return BlockCheck(verdict, None, legend)
    deeper = Verdict("passed", "ok", verdict.margin)
    if tiles.deep_outside is None:
        return BlockCheck(verdict, Verdict("unchecked", "no_outside"), legend)
    level, level_answers, narrowed = list(tiles.inside), answers[:-1], False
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
    return BlockCheck(verdict, deeper, legend, narrowed)
