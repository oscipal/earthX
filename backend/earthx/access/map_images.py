"""A tile and a legend of a display block of kind map image, as the browser gets them (adr/0039 §4.2, §4.3; A3 plan §5).

The address comes from the block alone, through the same entry of ``TILE_REQUESTS`` the check step asked
(``catalog.display_tiles``); the answer passes the same ``accept_image`` before a byte goes on, so an error message of
a WMS (``ServiceException``) never reaches a browser. A tile below or above the zoom levels of the block, or outside its
extent, is asked of no one. The image goes on unchanged; the time a browser may keep it is at most what the source
allows and at most a day (A3 plan F4).
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from earthx.catalog.display import DisplayRules
from earthx.catalog.display_tiles import TILE_REQUESTS, BlockAddress, Tile, accept_image, tile_meets
from earthx.readers.mapimage import MapImage, MapImageUnavailable

__all__ = ["MAX_AGE_S", "Refused", "Served", "cache_control", "map_legend", "map_tile"]

#: The longest a browser may keep a map image (adr/0039 §4.2).
MAX_AGE_S = 24 * 60 * 60

#: Fetches one address of a block's source (``readers.mapimage``, bound to the hosts that may be served).
Fetch = Callable[[str], Awaitable[MapImage]]


@dataclass(frozen=True, slots=True)
class Served:
    body: bytes
    content_type: str
    cache_control: str


@dataclass(frozen=True, slots=True)
class Refused:
    """No image: ``204`` where the block shows nothing there, ``404`` where it has nothing of the kind asked, ``502``
    where the source gave no image, ``429`` where the shell asks to wait ``retry_after_s`` seconds (the query of a click,
    A13 §4.3); ``reason`` a code for the numbers, never an address."""

    status: int
    reason: str
    retry_after_s: float | None = None


def cache_control(source: str | None, age: str | None = None) -> str:
    """``Cache-Control`` for a map image: never longer than the source allows, less the ``Age`` a cache in front of it
    already spent, never above :data:`MAX_AGE_S`; without a time from the source ``no-cache``."""
    directives = {part.strip().lower().partition("=")[0]: part.strip().partition("=")[2].strip().strip('"')
                  for part in (source or "").split(",") if part.strip()}
    if "no-store" in directives:
        return "no-store"
    if "no-cache" in directives:
        return "no-cache"
    value = directives.get("max-age", "")
    if not value.isascii() or not value.isdigit():
        return "no-cache"
    spent = int(age.strip()) if age and age.strip().isascii() and age.strip().isdigit() else 0
    left = min(int(value) - spent, MAX_AGE_S)
    if left <= 0:
        return "no-cache"
    return f"private, max-age={left}" if "private" in directives else f"max-age={left}"


async def _image(url: str, fetch: Fetch, max_bytes: int) -> Served | Refused:
    try:
        answer = await fetch(url)
    except MapImageUnavailable as error:
        return Refused(502, error.reason)
    reason = accept_image(answer.status, answer.content_type, answer.body, max_bytes=max_bytes)
    if reason is not None:
        return Refused(502, reason)
    kind = (answer.content_type or "").split(";", 1)[0].strip().lower()
    return Served(answer.body, kind, cache_control(answer.cache_control, answer.age))


async def map_tile(block: BlockAddress, tile: Tile, fetch: Fetch, rules: DisplayRules) -> Served | Refused:
    """The tile ``z/x/y`` of a block, as the source painted it."""
    request = TILE_REQUESTS.get(block.kind)
    if request is None:
        return Refused(404, "no_tile_request")
    low = 0 if block.min_zoom is None else block.min_zoom
    high = 24 if block.max_zoom is None else block.max_zoom
    if not low <= tile.z <= high or (block.bounds is not None and not tile_meets(tile, block.bounds)):
        return Refused(204, "outside")
    return await _image(request.tile(block, tile, rules.tile_size), fetch, rules.max_tile_bytes)


async def map_legend(block: BlockAddress, fetch: Fetch, rules: DisplayRules) -> Served | Refused:
    """The legend of the source, where the block names one that passed its check."""
    request = TILE_REQUESTS.get(block.kind)
    url = request.legend(block) if request is not None else None
    if url is None:
        return Refused(404, "no_legend")
    return await _image(url, fetch, rules.max_legend_bytes)
