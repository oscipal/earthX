"""The request that proves a source answers ``GetFeatureInfo``, the step for blocks made before it and the load per address
(A13 plan §2.4, §6, F13). Synthetic answers; no source is asked."""

from __future__ import annotations

import asyncio
import json

import numpy as np
import pytest

from earthx.catalog.display import DisplayKind, DisplayRules
from earthx.catalog.display_checks import DueBlock
from earthx.catalog.display_tiles import BlockAddress, Tile
from earthx.discovery.display_check import Answer, Spot, Unanswered, best_pixel, spot_of
from earthx.discovery.display_info import REQUESTS_PER_BLOCK, InfoStep, ask_all, ask_visible, probe_info
from earthx.discovery.display_load import AddressLoad
from tests.earthx.discovery.test_display_check import _map, _png, _rgba
from tests.earthx.discovery.test_map_capabilities import WMS_130
from tests.earthx.discovery.test_map_capabilities_info import _with_info

RULES = DisplayRules(paid_offer=False)
BOUNDS = (11.2, 48.2, 11.6, 48.4)
ENDPOINT = "https://maps.example.org/ows?map=/srv/water.map&SERVICE=WMS&VERSION=1.3.0&REQUEST=GetMap&CRS=EPSG:3857"
INFO = "https://maps.example.org/ows?map=/srv/water.map&SERVICE=WMS&VERSION=1.3.0&REQUEST=GetFeatureInfo&CRS=EPSG:3857"
SPOT = Spot(Tile(6, 33, 21), 120, 80)


def _address(**changes: object) -> BlockAddress:
    values: dict[str, object] = {
        "kind": DisplayKind.MAP_WMS, "endpoint": ENDPOINT, "version": "v1", "layer": "rivers", "style": "",
        "format": "image/png", "info_endpoint": INFO, "info_layers": "rivers", "info_format": "application/json"}
    values.update(changes)
    return BlockAddress(**values)  # type: ignore[arg-type]


FEATURES = json.dumps({"type": "FeatureCollection", "features": [{"properties": {"name": "Isar", "length": 295}}]}).encode()
NOTHING = json.dumps({"type": "FeatureCollection", "features": []}).encode()


class Source:
    """A fake source: answers by what the request is, and keeps every address asked."""

    def __init__(self, *, info: Answer | Exception | None = None, tile: Answer | Exception | None = None,
                 caps: Answer | None = None) -> None:
        self.asked: list[str] = []
        self.info = info if info is not None else Answer(200, "application/json", FEATURES)
        self.tile = tile if tile is not None else _png(_map())
        self.caps = caps if caps is not None else Answer(
            200, "text/xml", _with_info(WMS_130, "application/json").encode())

    async def __call__(self, url: str, *, head: bool = False) -> Answer:
        self.asked.append(url)
        reply = self.info if "GetFeatureInfo" in url else self.caps if "GetCapabilities" in url else self.tile
        if isinstance(reply, Exception):
            raise reply
        return reply


def _run(coro):  # noqa: ANN001, ANN202
    return asyncio.run(coro)


# --- The place --------------------------------------------------------------------------------------------------------


def test_the_place_is_the_centre_of_the_window_with_the_most_covered_pixels() -> None:
    bands = _rgba((0, 0, 0, 0))
    bands[3, 200:232, 40:72] = 255  # a block of exactly one window, right of the centre and above it
    image = np.moveaxis(bands, 0, -1)
    assert best_pixel(image) == (56, 216)


def test_a_fully_covered_tile_gives_a_place_inside_it_and_an_empty_one_none() -> None:
    covered = np.moveaxis(_rgba((10, 20, 30, 255)), 0, -1)
    i, j = best_pixel(covered) or (-1, -1)
    assert 0 <= i < 256 and 0 <= j < 256
    assert best_pixel(np.moveaxis(_rgba(), 0, -1)) is None


def test_an_image_smaller_than_the_window_still_gives_a_place() -> None:
    tiny = np.zeros((8, 8, 4), dtype=np.uint8)
    tiny[2:4, 5:7, 3] = 255
    i, j = best_pixel(tiny) or (-1, -1)
    assert 0 <= i < 8 and 0 <= j < 8


def test_the_place_is_taken_on_the_first_tile_that_shows_something() -> None:
    tiles = [Tile(6, 1, 1), Tile(6, 2, 1), Tile(6, 3, 1)]
    answers = [_png(_rgba()), Answer(404, None, b""), _png(_map())]
    spot = spot_of(tiles, answers, RULES)
    assert spot is not None and spot.tile == tiles[2] and 0 <= spot.i < 256 and 0 <= spot.j < 256


def test_without_a_tile_that_shows_something_there_is_no_place() -> None:
    answers = [_png(_rgba()), Answer(200, "text/html", b"<html/>"), Answer(500, None, b"")]
    assert spot_of([Tile(6, 1, 1), Tile(6, 2, 1), Tile(6, 3, 1)], answers, RULES) is None
    assert spot_of([], [], RULES) is None


# --- The request ---------------------------------------------------------------------------------------------------------


def test_a_source_that_answers_with_features_passes_and_is_asked_at_the_place() -> None:
    source = Source()
    probe = _run(probe_info(_address(), SPOT, source, RULES))
    assert (probe.state, probe.reason, probe.kind, probe.empty) == ("offered", "ok", "json", False)
    (url,) = source.asked
    assert "REQUEST=GetFeatureInfo" in url and "I=120" in url and "J=80" in url and "QUERY_LAYERS=rivers" in url


def test_an_answer_without_features_also_passes_because_nothing_may_be_there() -> None:
    probe = _run(probe_info(_address(), SPOT, Source(info=Answer(200, "application/json", NOTHING)), RULES))
    assert (probe.state, probe.empty) == ("offered", True)


@pytest.mark.parametrize(
    ("answer", "reason"),
    [
        (Answer(404, None, b""), "http_404"),
        (Answer(403, "text/html", b"<html/>"), "http_403"),
        (Answer(200, "image/png", b"\x89PNG"), "info_type"),
        (Answer(200, "application/json", b"{broken"), "info_unparsed"),
        (Answer(200, "text/xml", b"<ServiceExceptionReport><ServiceException>secret text</ServiceException>"
                                 b"</ServiceExceptionReport>"), "service_exception"),
        (Answer(200, "application/json", b"x" * (RULES.max_info_bytes + 1)), "too_large"),
    ],
)
def test_an_answer_that_is_none_of_a_query_fails_with_a_code_and_without_its_text(answer: Answer, reason: str) -> None:
    probe = _run(probe_info(_address(), SPOT, Source(info=answer), RULES))
    assert (probe.state, probe.reason) == ("failed", reason) and probe.kind is None
    assert "secret" not in repr(probe)


@pytest.mark.parametrize("status", [429, 500, 502, 503])
def test_a_source_that_is_busy_or_broken_is_unchecked_not_failed(status: int) -> None:
    probe = _run(probe_info(_address(), SPOT, Source(info=Answer(status, None, b"")), RULES))
    assert (probe.state, probe.reason) == ("unchecked", f"http_{status}")


@pytest.mark.parametrize(("reason", "state"), [("host_resting", "unchecked"), ("unreachable", "unchecked"),
                                              ("misdirected", "unchecked"), ("robots", "failed"),
                                              ("redirect_offhost", "failed")])
def test_no_answer_says_nothing_of_the_service_but_a_refusal_of_robots_txt_does(reason: str, state: str) -> None:
    probe = _run(probe_info(_address(), SPOT, Source(info=Unanswered(reason)), RULES))
    assert (probe.state, probe.reason) == (state, reason)


def test_a_block_without_a_query_asks_nothing() -> None:
    source = Source()
    probe = _run(probe_info(_address(info_endpoint=None), SPOT, source, RULES))
    assert (probe.state, probe.reason) == ("failed", "no_info_request") and source.asked == []


# --- The step for blocks made before ----------------------------------------------------------------------------------


def _due(address: BlockAddress | None = None, bounds: tuple[float, float, float, float] | None = BOUNDS) -> DueBlock:
    return DueBlock("src.one", "src", "map-wms", address or _address(info_endpoint=None, info_layers=None, info_format=None),
                    bounds, "display_visible", tier="display", license_ref="dl-by")


def _ask(source: Source, block: DueBlock | None = None, max_bytes: int = 1 << 20) -> InfoStep:
    return _run(_ask_visible(source, block or _due(), max_bytes))


async def _ask_visible(source: Source, block: DueBlock, max_bytes: int) -> InfoStep:
    return await ask_visible(block, source, RULES, max_bytes)


def test_a_visible_block_reads_the_offer_finds_a_place_and_is_asked_once() -> None:
    source = Source(caps=Answer(200, "text/xml", _with_info(WMS_130, "application/json").encode()))
    step = _ask(source, _due(_address(layer="rivers")))
    assert step.result == "offered" and step.write and step.probe is not None and step.probe.kind == "json"
    assert step.offer is not None and step.offer.layers == "rivers"
    assert len(source.asked) <= REQUESTS_PER_BLOCK
    assert sum("GetCapabilities" in url for url in source.asked) == 1
    assert sum("GetFeatureInfo" in url for url in source.asked) == 1


def test_a_service_that_offers_no_query_is_written_as_asked_without_further_requests() -> None:
    source = Source(caps=Answer(200, "text/xml", WMS_130.encode()))
    step = _ask(source, _due(_address(layer="rivers")))
    assert step.write and step.offer is not None and step.offer.endpoint is None and step.probe is None
    assert step.result == "info_none" and len(source.asked) == 1


def test_a_block_without_an_extent_is_not_asked_at_all() -> None:
    source = Source()
    step = _ask(source, _due(bounds=None))
    assert step.result == "no_extent" and step.write and source.asked == []


@pytest.mark.parametrize("caps", [Answer(500, None, b""), Answer(404, "text/html", b"<html/>"),
                                  Answer(200, "text/xml", b"x" * 50)])
def test_capabilities_that_cannot_be_used_leave_the_block_as_it_is(caps: Answer) -> None:
    step = _ask(Source(caps=caps), max_bytes=40 if len(caps.body) == 50 else 1 << 20)
    assert not step.write and step.probe is None


@pytest.mark.parametrize(
    ("change", "code"),
    [(("<Name>rivers</Name>", "<Name>streams</Name>"), "layer_changed"),
     (("<Format>image/png</Format>\n        <Format>image/png; mode=8bit</Format>", "<Format>image/jpeg</Format>"),
      "format_changed")],
)
def test_a_service_that_no_longer_matches_the_block_is_not_written(change: tuple[str, str], code: str) -> None:
    text = _with_info(WMS_130, "application/json").replace(*change)
    assert change[0] in _with_info(WMS_130, "application/json")
    step = _ask(Source(caps=Answer(200, "text/xml", text.encode())), _due(_address(layer="rivers")))
    assert step.result == code and not step.write and step.probe is None


def test_tiles_that_show_nothing_give_no_place_and_no_request_for_the_query() -> None:
    source = Source(tile=_png(_rgba()))
    step = _ask(source, _due(_address(layer="rivers")))
    assert step.result == "no_spot" and step.write and step.probe is None
    assert not any("GetFeatureInfo" in url for url in source.asked)
    assert len(source.asked) <= REQUESTS_PER_BLOCK


def test_a_failing_query_is_written_as_failed_and_never_touches_the_image() -> None:
    step = _ask(Source(info=Answer(200, "text/html", b"<html><body><p>Not found</p></body></html>")),
                _due(_address(layer="rivers")))
    assert step.write and step.result == "failed_info_unparsed" and step.probe is not None
    step = _ask(Source(info=Answer(404, None, b"")), _due(_address(layer="rivers")))
    assert step.result == "failed_http_404" and step.write


def test_a_host_that_gives_no_answer_keeps_the_block_as_it_was() -> None:
    for error in (Unanswered("host_resting"), Unanswered("unreachable")):
        step = _ask(Source(tile=error), _due(_address(layer="rivers")))
        assert step.result == f"unchecked_{error.reason}" and not step.write
    step = _ask(Source(info=Answer(429, None, b"")), _due(_address(layer="rivers")))
    assert step.result == "unchecked_http_429" and not step.write


def test_the_step_goes_through_every_block_until_the_deadline_and_one_broken_block_does_not_end_it() -> None:
    blocks = [DueBlock(f"src.{n}", "src", "map-wms", _address(layer="rivers", info_endpoint=None, info_layers=None,
                                                              info_format=None), BOUNDS, "display_visible")
              for n in range(4)]
    source = Source()
    clock = iter([0.0, 0.0, 99.0, 99.0])

    def now() -> float:
        return next(clock, 99.0)

    steps = _run(ask_all(blocks, RULES, source, 1 << 20, 10.0, now, 1))
    assert set(steps) == {"src.0", "src.1"}  # the deadline cuts the rest; they come again next run


def test_an_exception_in_one_block_is_a_code_and_the_others_are_still_asked() -> None:
    class Odd(Source):
        async def __call__(self, url: str, *, head: bool = False) -> Answer:
            if "GetCapabilities" in url and not self.asked:
                self.asked.append(url)
                raise RuntimeError("secret internals")
            return await super().__call__(url, head=head)

    blocks = [DueBlock(f"src.{n}", "src", "map-wms", _address(layer="rivers"), BOUNDS, "display_visible") for n in range(2)]
    steps = _run(ask_all(blocks, RULES, Odd(), 1 << 20, float("inf"), lambda: 0.0, 1))
    assert steps["src.0"].result == "info_error" and "secret" not in repr(steps["src.0"])
    assert steps["src.1"].result == "offered"


# --- The load per address ---------------------------------------------------------------------------------------------


class _Sent:
    def __init__(self, load: dict[tuple[str, str, int], int]) -> None:
        self._load = load

    def address_load(self) -> dict[tuple[str, str, int], int]:
        return self._load


def test_the_load_is_the_highest_value_per_address_and_never_names_one() -> None:
    load = AddressLoad()
    load.absorb(_Sent({("10.0.0.1", "a.example.org", 5): 3, ("10.0.0.1", "b.example.org", 5): 4,
                       ("10.0.0.1", "b.example.org", 6): 1, ("10.0.0.2", "c.example.org", 5): 2}))
    load.absorb(_Sent({("10.0.0.1", "c.example.org", 9): 2}))  # a second gateway of the same run
    peaks = load.peaks()
    assert peaks == {"hosts": 3, "requests": 10, "per_minute": 7}
    assert "10.0.0" not in repr(peaks) and "example.org" not in repr(peaks)


def test_a_gateway_without_a_count_adds_nothing_and_nothing_gives_zeros() -> None:
    load = AddressLoad()
    load.absorb(object())
    load.absorb(_Sent({}))
    assert load.peaks() == {"hosts": 0, "requests": 0, "per_minute": 0}


def test_a_gateway_that_gives_no_callable_count_is_ignored() -> None:
    class Odd:
        address_load = None

    load = AddressLoad()
    load.absorb(Odd())
    assert load.peaks()["requests"] == 0
