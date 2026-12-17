"""The query of a map image at a place: the request that proves a source answers ``GetFeatureInfo`` in a form we read, and
the step that asks for the blocks that were made before A13 (A13 plan §2.4, §6).

- :func:`probe_info` asks one block at one place (:class:`~earthx.discovery.display_check.Spot`) and judges the answer
  with the reader the click uses (``catalog.display_info.read_info``). ``offered``: it passed, also with nothing found at
  the place; ``failed``: the source answered in a form that is none; ``unchecked``: it gave no answer (a resting host, a
  timeout, ``429``, ``5xx``), which keeps the block as it was and comes again next run.
- :func:`ask_visible` is the step of the run for visible blocks without a query: one request for the capabilities, up to
  three tiles to find a place that shows something, the request itself (:data:`REQUESTS_PER_BLOCK`).

Everything goes through ``gateway`` with ``robots.txt``; nothing of an answer, no address and no id is logged or kept
beyond its class and a code. The step never changes the block's image: where the capabilities no longer match the block
it writes nothing but the day.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Mapping, Sequence
from contextlib import nullcontext
from dataclasses import dataclass, replace

from earthx.catalog.display import DisplayRules
from earthx.catalog.display_checks import DueBlock
from earthx.catalog.display_info import read_info
from earthx.catalog.display_tiles import TILE_REQUESTS, BlockAddress, Bounds, check_tiles
from earthx.discovery.display_addresses import Hold
from earthx.discovery.display_check import Spot, spot_of
from earthx.discovery.display_fetch import TRANSIENT, Fetch, Unanswered, labelled
from earthx.discovery.map_capabilities import InfoOffer, capabilities_url, read_wms_info

__all__ = ["REQUESTS_PER_BLOCK", "InfoProbe", "InfoStep", "ask_all", "ask_visible", "probe_info"]

#: The most requests the step makes for a block: capabilities, three tiles to find a place, the query (A13 F15 = 1).
REQUESTS_PER_BLOCK = 5


@dataclass(frozen=True, slots=True)
class InfoProbe:
    """The result of one request: ``state`` ``offered``, ``failed`` or ``unchecked``; ``reason`` a code (``ok``); ``kind``
    the class of the reader that understood the answer; ``empty`` that the source found nothing at the place."""

    state: str
    reason: str
    kind: str | None = None
    empty: bool = False


async def probe_info(block: BlockAddress, spot: Spot, fetch: Fetch, rules: DisplayRules) -> InfoProbe:
    """Ask the source of ``block`` what is at ``spot`` and judge its answer (module doc)."""
    request = TILE_REQUESTS[block.kind]
    url = request.info(block, spot.tile, spot.i, spot.j, rules.tile_size, rules.info_feature_count)
    if url is None:
        return InfoProbe("failed", "no_info_request")
    try:
        answer = await labelled("info", fetch)(url)
    except Unanswered as error:
        # A refusal of robots.txt is the provider's decision: no query there. Anything that only says the host is not
        # reachable now is no verdict on the service.
        return InfoProbe("unchecked" if error.reason in TRANSIENT else "failed", error.reason)
    if answer.status == 429 or answer.status >= 500:
        return InfoProbe("unchecked", f"http_{answer.status}")
    read = read_info(answer.status, answer.content_type, answer.body, max_bytes=rules.max_info_bytes,
                     count=rules.info_feature_count)
    if isinstance(read, str):
        return InfoProbe("failed", read)
    return InfoProbe("offered", "ok", read.kind, empty=not read.features)


@dataclass(frozen=True, slots=True)
class InfoStep:
    """What :func:`ask_visible` made of one block: the offer read from its capabilities (``None``: not read), the result
    of the request (``None``: none made) and the code of the result for the count of the run. ``write`` says whether the
    block gets its columns (a day and, where there is a query, its address and state) or stays as it was."""

    result: str
    offer: InfoOffer | None = None
    probe: InfoProbe | None = None
    write: bool = False


async def _spot(block: DueBlock, bounds: Bounds, fetch: Fetch, rules: DisplayRules) -> Spot | None:
    """The first of the tiles inside the extent (centre first) that shows something, as :func:`spot_of` judges it; at
    most three requests. :class:`Unanswered` where the source gives no answer."""
    tiles = check_tiles(bounds, outside_degrees=rules.outside_min_degrees, min_zoom=block.address.min_zoom,
                        max_zoom=block.address.max_zoom)
    if tiles is None:
        return None
    request = TILE_REQUESTS[block.address.kind]
    for tile in tiles.inside:
        answer = await labelled("tile", fetch)(request.tile(block.address, tile, rules.tile_size))
        if (spot := spot_of([tile], [answer], rules)) is not None:
            return spot
    return None


async def ask_visible(block: DueBlock, fetch: Fetch, rules: DisplayRules, max_bytes: int) -> InfoStep:
    """The step for one visible block of a WMS made before A13 (§2.4): read ``GetFeatureInfo`` from its capabilities now
    and, where the source offers it for the layers of the block, ask it once at a place that shows something."""
    if block.bounds is None:
        return InfoStep("no_extent", write=True)
    try:
        return await _ask(block, fetch, rules, max_bytes)
    except Unanswered as error:
        # No answer says nothing of the service: the block stays as it was and the next run asks again.
        return InfoStep(f"unchecked_{error.reason}")


async def _ask(block: DueBlock, fetch: Fetch, rules: DisplayRules, max_bytes: int) -> InfoStep:
    assert block.bounds is not None
    caps = await labelled("capabilities", fetch)(capabilities_url(block.address.endpoint, "WMS"))
    if caps.status != 200 or len(caps.body) > max_bytes:
        return InfoStep("capabilities_unusable")
    offer = read_wms_info(caps.body, block.address)
    if isinstance(offer, str):
        # The service is no longer what the block was made of: the image is the check's to judge, the query waits.
        return InfoStep(offer)
    if offer.endpoint is None:
        return InfoStep(offer.reason or "info_none", offer, write=True)
    spot = await _spot(block, block.bounds, fetch, rules)
    if spot is None:
        return InfoStep("no_spot", offer, write=True)
    asked = replace(block.address, info_endpoint=offer.endpoint, info_layers=offer.layers, info_format=offer.format)
    probe = await probe_info(asked, spot, fetch, rules)
    if probe.state == "unchecked":
        return InfoStep(f"unchecked_{probe.reason}", offer, probe)
    return InfoStep(probe.state if probe.state == "offered" else f"failed_{probe.reason}", offer, probe, write=True)


async def ask_all(
    blocks: Sequence[DueBlock], rules: DisplayRules, fetch: Fetch, max_bytes: int, deadline: float,
    clock: Callable[[], float], parallel: int, hold: Hold | None = None,
) -> Mapping[str, InfoStep]:
    """:func:`ask_visible` for every block until ``deadline``; blocks of one host take their turns in the gateway, and
    ``hold`` (the place of a block on its host's address, :class:`~earthx.discovery.display_addresses.Places`) is taken
    before the block takes one of the ``parallel`` places."""
    limit = asyncio.Semaphore(parallel)
    steps: dict[str, InfoStep] = {}

    async def one(block: DueBlock) -> None:
        async with hold(block.host) if hold is not None else nullcontext(), limit:
            if clock() >= deadline:
                return
            try:
                steps[block.dataset_id] = await ask_visible(block, fetch, rules, max_bytes)
            except Exception:  # one broken answer must not end the run; only a code is kept
                steps[block.dataset_id] = InfoStep("info_error")

    await asyncio.gather(*(one(block) for block in blocks))
    return steps
