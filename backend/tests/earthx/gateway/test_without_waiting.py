"""A search never waits for a paced source (M5-47, Otto 20.12.2026): :func:`without_waiting` in the gateway.

Within the block a host with an interval of its own in the policy gets no queue: a turn or a place that is not free at
once is :class:`HostBusy`, nothing is sent and nothing is booked. Every host without an interval is asked as before.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
import pytest

from earthx.gateway import HostBusy, Policy, ReadSlots, UpstreamUnreachable, without_waiting
from earthx.gateway.client import Gateway

PACED = "stac.paced.example.org"
FREE = "stac.free.example.org"

pytestmark = pytest.mark.anyio


def public(host: str, port: int) -> tuple[str, ...]:
    return ("93.184.216.34",)


class FakeTime:
    """A clock that moves only when the gateway sleeps or a test says so; records every request and every sleep."""

    def __init__(self) -> None:
        self.now = 1000.0
        self.sent: list[str] = []
        self.slept: list[float] = []

    def clock(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds
        await asyncio.sleep(0)

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.sent.append(request.headers["host"])
        return httpx.Response(200, json={})


def policy(**options: object) -> Policy:
    return Policy(allowed_hosts=frozenset({PACED, FREE}), host_intervals={PACED: 1.0}, **options)  # type: ignore[arg-type]


def build(time: FakeTime, rules: Policy | None = None, **options: object) -> Gateway:
    return Gateway(
        rules or policy(),
        transport=httpx.MockTransport(time.handle),
        resolve=public,
        sleep=time.sleep,
        clock=time.clock,
        **options,  # type: ignore[arg-type]
    )


async def test_a_paced_host_whose_turn_is_taken_is_busy_at_once_and_nothing_is_sent() -> None:
    time = FakeTime()
    async with build(time) as gateway:
        with without_waiting():
            await gateway.get(f"https://{PACED}/search")
            with pytest.raises(HostBusy) as raised:
                await gateway.get(f"https://{PACED}/search")
    assert time.sent == [PACED]
    assert time.slept == []
    assert raised.value.host == PACED
    assert raised.value.retry_after_s == pytest.approx(1.0)
    # A source left out reads as one that could not be reached: every handler of a mixed search knows that class.
    assert isinstance(raised.value, UpstreamUnreachable)


async def test_a_busy_answer_books_no_turn_so_the_next_free_one_is_not_pushed_back() -> None:
    time = FakeTime()
    async with build(time) as gateway:
        with without_waiting():
            await gateway.get(f"https://{PACED}/search")
            for _ in range(5):
                with pytest.raises(HostBusy):
                    await gateway.get(f"https://{PACED}/search")
            time.now += 1.0
            await gateway.get(f"https://{PACED}/search")
    assert time.sent == [PACED, PACED]


async def test_a_host_without_an_interval_is_asked_as_before() -> None:
    time = FakeTime()
    async with build(time) as gateway:
        with without_waiting():
            for _ in range(3):
                await gateway.get(f"https://{FREE}/search")
    assert time.sent == [FREE, FREE, FREE]


async def test_outside_the_block_a_paced_host_still_waits_for_its_turn() -> None:
    time = FakeTime()
    async with build(time) as gateway:
        await gateway.get(f"https://{PACED}/search")
        await gateway.get(f"https://{PACED}/search")
    assert time.sent == [PACED, PACED]
    assert time.slept == [pytest.approx(1.0)]


async def test_the_block_ends_with_its_exception_and_waiting_comes_back() -> None:
    time = FakeTime()
    async with build(time) as gateway:
        with pytest.raises(HostBusy), without_waiting():
            await gateway.get(f"https://{PACED}/search")
            await gateway.get(f"https://{PACED}/search")
        await gateway.get(f"https://{PACED}/search")
    assert time.sent == [PACED, PACED]


async def test_a_taken_place_of_a_paced_host_is_busy_without_a_queue() -> None:
    time = FakeTime()
    release = asyncio.Event()
    started = asyncio.Event()

    async def slow(request: httpx.Request) -> httpx.Response:
        time.sent.append(request.headers["host"])
        started.set()
        await release.wait()
        return httpx.Response(200, json={})

    rules = policy(host_connections={PACED: 1})
    slots = ReadSlots(rules)
    gateway = Gateway(
        rules, transport=httpx.MockTransport(slow), resolve=public, sleep=time.sleep, clock=time.clock, slots=slots
    )
    async with gateway:
        with without_waiting():
            first = asyncio.ensure_future(gateway.get(f"https://{PACED}/search"))
            await started.wait()
            time.now += 5.0  # the turn is free again; only the one place is held
            with pytest.raises(HostBusy) as raised:
                await gateway.get(f"https://{PACED}/search")
            release.set()
            await first
    assert time.sent == [PACED]
    assert raised.value.retry_after_s is None


class TurnsAhead:
    """A coordinator whose next turn of every host is ``delay`` seconds off; it books only within ``max_wait_s``."""

    def __init__(self, delay: float) -> None:
        self.delay = delay
        self.asked: list[float] = []
        self.booked = 0

    async def reserve(self, key: str, interval_s: float, max_wait_s: float) -> float:
        self.asked.append(max_wait_s)
        if self.delay <= max_wait_s:
            self.booked += 1
        return self.delay

    async def pause_left(self, key: str) -> float:
        return 0.0

    @asynccontextmanager
    async def place(self, key: str, cap: int) -> AsyncIterator[int]:
        yield 1

    async def report(self, key: str, **kwargs: object) -> None:
        return None


async def test_with_a_coordinator_the_shared_turn_is_asked_without_waiting_and_not_booked() -> None:
    time = FakeTime()
    coordinator = TurnsAhead(delay=0.4)
    async with build(time, coordinator=coordinator) as gateway:
        with without_waiting(), pytest.raises(HostBusy) as raised:
            await gateway.get(f"https://{PACED}/search")
    assert coordinator.asked == [0.0]
    assert coordinator.booked == 0
    assert time.sent == []
    assert time.slept == []
    assert raised.value.retry_after_s == pytest.approx(0.4)


async def test_with_a_coordinator_a_free_shared_turn_is_taken() -> None:
    time = FakeTime()
    coordinator = TurnsAhead(delay=0.0)
    async with build(time, coordinator=coordinator) as gateway:
        with without_waiting():
            await gateway.get(f"https://{PACED}/search")
    assert coordinator.booked == 1
    assert time.sent == [PACED]


async def test_read_slots_without_waiting_hold_nothing_when_busy() -> None:
    slots = ReadSlots(policy(host_connections={PACED: 1}))
    async with slots.aslot(PACED):
        with pytest.raises(HostBusy):
            async with slots.aslot(PACED, wait=False):
                pass
    async with slots.aslot(PACED, wait=False):
        pass
