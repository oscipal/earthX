"""T-A: the reader of map images (adr/0039 §4.2, §8.6; A3 plan §5): a gateway per set of hosts, answers passed on as
they came, no answer as a code."""

from __future__ import annotations

import asyncio
import contextlib

import httpx
import pytest

from earthx.gateway import Gateway, Policy
from earthx.readers.mapimage import (
    INFO_READ_TIMEOUT_S,
    MAX_IMAGE_BYTES,
    MapImage,
    MapImageReader,
    MapImageUnavailable,
    map_image_policy,
)

pytestmark = pytest.mark.anyio

HOSTS = frozenset({"maps.example.org"})
URL = "https://maps.example.org/ows?SERVICE=WMS&REQUEST=GetMap&BBOX=0,0,1,1"


def _public(host: str, port: int) -> tuple[str, ...]:
    return ("93.184.216.34",)


class _Gateways:
    """Real gateways on a fake transport, each remembered with the policy it got."""

    def __init__(self, handler) -> None:
        self.handler = handler
        self.made: list[tuple[Policy, Gateway]] = []

    def __call__(self, policy: Policy) -> Gateway:
        gateway = Gateway(policy, transport=httpx.MockTransport(self.handler), resolve=_public)
        self.made.append((policy, gateway))
        return gateway


def _answer(request: httpx.Request) -> httpx.Response:
    if request.url.path == "/robots.txt":
        return httpx.Response(404)
    if "missing" in request.url.path:
        return httpx.Response(404, text="<ServiceExceptionReport/>")
    if "busy" in request.url.path:
        return httpx.Response(429)
    return httpx.Response(200, content=b"\x89PNG\r\n\x1a\nbody",
                          headers={"content-type": "image/png", "cache-control": "max-age=600"})


def test_the_policy_is_that_of_tiles_with_the_lines_of_hosts_yaml() -> None:
    policy = map_image_policy(HOSTS, connections={"maps.example.org": 1, "other.example.org": 9},
                              intervals={"maps.example.org": 0.5})
    assert policy.allowed_hosts == HOSTS and policy.max_connections_per_host == 2 and policy.min_interval_s == 0
    assert dict(policy.host_connections) == {"maps.example.org": 1} and dict(policy.host_intervals) == {
        "maps.example.org": 0.5}
    assert policy.obey_robots and not policy.retry_rate_limited and not policy.log_paths
    assert policy.max_response_bytes == MAX_IMAGE_BYTES


def test_the_query_of_a_click_asks_for_less_and_reads_for_less() -> None:
    """A13 §4.2: at most ``max_info_bytes`` and ten seconds instead of two megabytes and fifteen; the rest is the policy of
    tiles, the lines of ``hosts.yaml`` included."""
    tile = map_image_policy(HOSTS, connections={"maps.example.org": 1})
    click = map_image_policy(HOSTS, connections={"maps.example.org": 1}, max_bytes=1024 * 1024,
                             read_timeout_s=INFO_READ_TIMEOUT_S)
    assert (tile.max_response_bytes, tile.read_timeout_s) == (MAX_IMAGE_BYTES, 15.0)
    assert (click.max_response_bytes, click.read_timeout_s) == (1024 * 1024, 10.0)
    assert dict(click.host_connections) == dict(tile.host_connections) and click.obey_robots
    assert not click.retry_rate_limited and not click.log_paths and click.allowed_hosts == HOSTS


async def test_an_answer_larger_than_the_policy_is_a_code_and_nothing_is_kept() -> None:
    def large(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(200, content=b"x" * 5000, headers={"content-type": "application/json"})

    reader = MapImageReader(_Gateways(large), lambda hosts: map_image_policy(hosts, max_bytes=1000))
    with pytest.raises(MapImageUnavailable) as raised:
        await reader.fetch(URL, HOSTS)
    await reader.aclose()
    assert raised.value.reason == "too_large"


async def test_an_answer_goes_on_as_it_came() -> None:
    reader = MapImageReader(_Gateways(_answer))
    image = await reader.fetch(URL, HOSTS)
    await reader.aclose()
    assert image == MapImage(200, "image/png", b"\x89PNG\r\n\x1a\nbody", "max-age=600")


async def test_an_error_of_the_source_is_its_status_and_no_body() -> None:
    reader = MapImageReader(_Gateways(_answer))
    assert await reader.fetch("https://maps.example.org/missing", HOSTS) == MapImage(404, None, b"")
    assert (await reader.fetch("https://maps.example.org/busy", HOSTS)).status == 429
    await reader.aclose()


async def test_a_host_outside_the_set_is_no_answer() -> None:
    reader = MapImageReader(_Gateways(_answer))
    with pytest.raises(MapImageUnavailable) as raised:
        await reader.fetch("https://elsewhere.example.org/x.png", HOSTS)
    await reader.aclose()
    assert raised.value.reason == "gateway" and "elsewhere" not in str(raised.value)


async def test_robots_and_an_unreachable_host_are_codes() -> None:
    def robots(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /\n")
        return _answer(request)

    reader = MapImageReader(_Gateways(robots))
    with pytest.raises(MapImageUnavailable) as raised:
        await reader.fetch(URL, HOSTS)
    assert raised.value.reason == "robots"
    await reader.aclose()

    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    reader = MapImageReader(_Gateways(down))
    with pytest.raises(MapImageUnavailable) as raised:
        await reader.fetch(URL, HOSTS)
    assert raised.value.reason in {"unreachable", "host_resting"}
    await reader.aclose()


async def test_a_new_set_of_hosts_makes_a_new_gateway_and_closes_the_old_one_later() -> None:
    gateways = _Gateways(_answer)
    reader = MapImageReader(gateways, linger_s=0.01)
    await reader.fetch(URL, HOSTS)
    await reader.fetch(URL, HOSTS)
    assert len(gateways.made) == 1
    wider = HOSTS | {"tiles.example.org"}
    await reader.fetch("https://tiles.example.org/a/0/0/0.png", wider)
    assert [policy.allowed_hosts for policy, _ in gateways.made] == [HOSTS, wider]
    await asyncio.sleep(0.05)
    assert gateways.made[0][1].is_closed and not gateways.made[1][1].is_closed
    await reader.aclose()
    assert gateways.made[1][1].is_closed


async def test_shared_turns_that_fail_are_no_answer_for_this_tile() -> None:
    class Broken:
        async def reserve(self, host: str, interval_s: float, max_wait_s: float) -> float:
            raise ConnectionError("the database went away")

        async def pause_left(self, host: str) -> float:
            return 0.0

        async def report(self, host: str, *, failed: bool, retry_after_s: float | None = None) -> None:
            return None

        def place(self, host: str, cap: int):
            return contextlib.nullcontext()

    def make(policy: Policy) -> Gateway:
        return Gateway(policy, transport=httpx.MockTransport(_answer), resolve=_public, coordinator=Broken())

    reader = MapImageReader(make)
    with pytest.raises(MapImageUnavailable) as raised:
        await reader.fetch(URL, HOSTS)
    await reader.aclose()
    assert raised.value.reason == "coordinator"


async def test_a_reader_that_does_not_retry_asks_a_failing_source_once() -> None:
    """The query of a click keeps the rhythm of its host: no second try after a ``503`` (A13 §4.3)."""
    calls: list[str] = []

    def failing(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        calls.append(request.url.path)
        return httpx.Response(503)

    reader = MapImageReader(_Gateways(failing), retry=False)
    assert (await reader.fetch(URL, HOSTS)).status == 503
    await reader.aclose()
    assert len(calls) == 1
