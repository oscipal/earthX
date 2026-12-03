"""What a click on a listed entry's map image asks of the source and what goes back to the browser (A13 §3.3, §4.1;
adr/0039 §4.3).

The address comes from the block alone (``WmsRequest.info``); the browser gives six numbers. The answer passes
``catalog.display_info.read_info`` — status, type, size, the exception of a source, the reader of the format — before a
word of it goes on, so neither an error text of a service nor markup of a source ever reaches a browser: the route
sends rows of text, nothing else. A place below or above the zoom levels of the block, or outside its extent, is asked of
no one. A source that has nothing at the place is a fact (``features: []``), not a failure. Nothing of the place is kept:
no cache here, and the time a browser may keep the answer is what the source allows, for that browser alone
(``private``, A13 §4.4).
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from earthx.access.map_images import Refused, cache_control
from earthx.catalog.display import DisplayKind, DisplayRules
from earthx.catalog.display_info import read_info
from earthx.catalog.display_tiles import TILE_REQUESTS, BlockAddress, Tile, tile_meets
from earthx.readers.mapimage import MapImage, MapImageUnavailable

__all__ = ["InfoServed", "feature_info"]

#: Asks the source for one address (``readers.mapimage`` bound to the hosts that may be served, after the turn of the
#: query, A13 §4.3).
Fetch = Callable[[str], Awaitable[MapImage]]


@dataclass(frozen=True, slots=True)
class InfoServed:
    """The rows found at a place, as the route answers: ``body`` is the JSON of A13 §3.3."""

    body: dict[str, Any]
    cache_control: str


async def feature_info(
    block: BlockAddress, tile: Tile, i: int, j: int, fetch: Fetch, rules: DisplayRules
) -> InfoServed | Refused:
    """The attributes at pixel (``i``, ``j``) of ``tile``: ``404`` for a block without a query or a pixel outside the
    tile, ``204`` where the block shows nothing at the tile, ``429`` where the shell asks to wait, ``502`` (with a code,
    never an address) where the source gave nothing to read."""
    request = TILE_REQUESTS.get(block.kind)
    if block.kind is not DisplayKind.MAP_WMS or request is None:
        return Refused(404, "no_info_request")
    url = request.info(block, tile, i, j, rules.tile_size, rules.info_feature_count)
    if url is None:
        return Refused(404, "no_info_request")
    low = 0 if block.min_zoom is None else block.min_zoom
    high = 24 if block.max_zoom is None else block.max_zoom
    if not low <= tile.z <= high or (block.bounds is not None and not tile_meets(tile, block.bounds)):
        return Refused(204, "outside")
    try:
        answer = await fetch(url)
    except MapImageUnavailable as error:
        if error.retry_after_s is not None:
            return Refused(429, error.reason, error.retry_after_s)
        return Refused(502, error.reason)
    try:
        # Off the event loop: the answer is a stranger's text of up to ``max_info_bytes``, and a reader may take long on it.
        info = await asyncio.to_thread(read_info, answer.status, answer.content_type, answer.body,
                                       max_bytes=rules.max_info_bytes, count=rules.info_feature_count)
    except Exception:  # whatever a source writes, the browser gets a code, never a trace
        return Refused(502, "info_unparsed")
    if isinstance(info, str):
        return Refused(502, info)
    return InfoServed(info.as_json(), _private(cache_control(answer.cache_control, answer.age)))


def _private(value: str) -> str:
    """The place of a click is not for a cache shared between users: the source's time, for the browser alone."""
    return value if value in ("no-cache", "no-store") or value.startswith("private") else f"private, {value}"
