"""Takt je Adresse, PR 1: the address as a second step next to the host (docs/plans/querschnitt/takt-je-adresse.md §3,
§5.1). Every test resolves through a stand-in and sends through ``httpx.MockTransport``; clock and sleep are the test's,
so a "second" passes only when the gateway asks to wait one. The shared turns across instances are in
``tests/integration/test_source_addresses.py``.
"""

from __future__ import annotations

import asyncio
import logging
import ssl
from collections import defaultdict
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

import httpx
import pytest

from earthx.gateway import (
    MAX_SHARED_WAIT_S,
    AddressBusy,
    AddressGroup,
    HostResting,
    Policy,
    ReadSlots,
    UpstreamError,
    UpstreamTimeout,
    UpstreamUnreachable,
    UrlRejected,
    address_key,
    check_address_key,
    client,
)
from earthx.gateway.client import Gateway

pytestmark = pytest.mark.anyio

A = "www.geoportal-a.example.org"
B = "www.geoportal-b.example.org"
C = "www.geoportal-c.example.org"
SHARED = "93.184.216.34"
ELSEWHERE = "93.184.216.35"


def policy(**limits: object) -> Policy:
    limits.setdefault("group_by_address", True)
    return Policy(allowed_hosts=frozenset({"example.org"}), **limits)  # type: ignore[arg-type]


def resolver(addresses: dict[str, str], asked: list[str] | None = None) -> Callable[[str, int], tuple[str, ...]]:
    def resolve(host: str, port: int) -> tuple[str, ...]:
        if asked is not None:
            asked.append(host)
        return (addresses.get(host, SHARED),)

    return resolve


class Clock:
    """A clock that moves only when the gateway sleeps, or not at all (``moves=False``: requests queued at once)."""

    def __init__(self, moves: bool = True) -> None:
        self.now = 1000.0
        self.moves = moves

    def __call__(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        if self.moves:
            self.now += seconds


class Virtual:
    """Time that passes only when every request waits: each ``sleep`` waits for its moment, and :meth:`run` moves the
    clock to the earliest one once the requests have nothing else to do."""

    def __init__(self) -> None:
        self.now = 0.0
        self._waiting: list[tuple[float, asyncio.Future[None]]] = []

    def __call__(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        moment = asyncio.get_running_loop().create_future()
        self._waiting.append((self.now + seconds, moment))
        await moment

    async def run(self, *requests: Awaitable[object]) -> None:
        tasks = [asyncio.ensure_future(request) for request in requests]
        while not all(task.done() for task in tasks):
            for _ in range(50):
                await asyncio.sleep(0)
            if self._waiting:
                self._waiting.sort(key=lambda waiting: waiting[0])
                at, moment = self._waiting.pop(0)
                self.now = max(self.now, at)
                moment.set_result(None)
        for task in tasks:
            task.result()


@pytest.fixture(autouse=True)
def fresh_count(monkeypatch: pytest.MonkeyPatch) -> None:
    """The hosts per address are counted per process; each test counts from nothing."""
    monkeypatch.setattr(client, "_ADDRESS_HOSTS", defaultdict(set))


class Starts:
    """The transport: answers ``status`` (or each of ``statuses`` in turn) and writes down when each request went out."""

    def __init__(self, clock: Clock, *statuses: int, robots: dict[str, str] | None = None) -> None:
        self.clock = clock
        self.statuses = list(statuses) or [200]
        self.robots = robots or {}
        self.seen: list[tuple[str, str, float]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        host = request.headers["host"]
        self.seen.append((host, request.url.path, self.clock()))
        if request.url.path == "/robots.txt":
            text = self.robots.get(host)
            return httpx.Response(200, text=text) if text is not None else httpx.Response(404)
        status = self.statuses.pop(0) if len(self.statuses) > 1 else self.statuses[0]
        return httpx.Response(status, json={})

    def start(self, host: str, path: str) -> float:
        return next(at for seen_host, seen_path, at in self.seen if (seen_host, seen_path) == (host, path))


def gateway(clock: Clock, transport: Callable[[httpx.Request], httpx.Response], given: Policy, **options: object):
    options.setdefault("resolve", resolver({}))
    return Gateway(
        given, transport=httpx.MockTransport(transport), sleep=clock.sleep, clock=clock, **options  # type: ignore[arg-type]
    )


class Recorder:
    """A coordinator that writes down what it is asked; a turn of a key in ``delays`` is that far off."""

    def __init__(self, delays: dict[str, float] | None = None, paused: dict[str, float] | None = None) -> None:
        self.delays = delays or {}
        self.paused = paused or {}
        self.calls: list[tuple] = []

    async def reserve(self, key: str, interval_s: float, max_wait_s: float) -> float:
        self.calls.append(("reserve", key, interval_s))
        return self.delays.get(key, 0.0)

    async def pause_left(self, key: str) -> float:
        self.calls.append(("pause_left", key))
        return self.paused.get(key, 0.0)

    @asynccontextmanager
    async def place(self, key: str, cap: int) -> AsyncIterator[int]:
        self.calls.append(("place", key, cap))
        try:
            yield 1
        finally:
            self.calls.append(("release", key))

    async def report(
        self,
        key: str,
        *,
        failed: bool,
        retry_after_s: float | None = None,
        trigger: str | None = None,
        hosts: int | None = None,
    ) -> None:
        self.calls.append(("report", key, failed, retry_after_s, trigger, hosts))

    def of(self, kind: str, key: str) -> list[tuple]:
        return [call for call in self.calls if call[0] == kind and call[1] == key]


KEY = address_key(SHARED)


async def until(holds: Callable[[], object]) -> None:
    """Yield to the loop until ``holds()`` is true; a test whose condition never comes fails instead of hanging."""
    async with asyncio.timeout(5):
        while not holds():
            await asyncio.sleep(0)


class TestTheTurnOfTheAddress:
    async def test_two_hosts_on_one_address_start_an_interval_apart_on_two_addresses_not(self) -> None:
        clock = Clock()
        sent = Starts(clock)
        on_two = resolver({A: SHARED, B: ELSEWHERE})
        async with gateway(clock, sent, policy(min_interval_s=1.0)) as shared, gateway(
            clock, sent, policy(min_interval_s=1.0), resolve=on_two
        ) as apart:
            await shared.get(f"https://{A}/one")
            await shared.get(f"https://{B}/one")
            await apart.get(f"https://{A}/two")
            await apart.get(f"https://{B}/two")
        assert sent.start(B, "/one") - sent.start(A, "/one") == 1.0
        assert sent.start(B, "/two") == sent.start(A, "/two")

    @pytest.mark.parametrize(
        "given",
        [
            pytest.param({"group_by_address": False}, id="policy-without-grouping"),
            pytest.param({"address_separate": frozenset({B})}, id="host-separate"),
            pytest.param({"address_separate": frozenset({"geoportal-b.example.org"})}, id="parent-separate"),
        ],
    )
    async def test_a_host_that_is_not_grouped_keeps_no_turn_of_its_address(self, given: dict[str, object]) -> None:
        clock = Clock()
        sent = Starts(clock)
        async with gateway(clock, sent, policy(min_interval_s=1.0, **given)) as gw:
            await gw.get(f"https://{A}/x")
            await gw.get(f"https://{B}/x")
        assert sent.start(B, "/x") == sent.start(A, "/x")

    async def test_a_crawl_delay_spaces_its_host_only_the_address_and_the_neighbour_keep_the_interval(self) -> None:
        clock = Clock()
        sent = Starts(clock, robots={A: "User-agent: *\nCrawl-delay: 5\n"})
        async with gateway(clock, sent, policy(min_interval_s=1.0, obey_robots=True)) as gw:
            await gw.get(f"https://{A}/x")
            await gw.get(f"https://{A}/y")
            await gw.get(f"https://{B}/z")
        assert sent.start(A, "/y") - sent.start(A, "/x") == 5.0
        assert sent.start(B, "/robots.txt") - sent.start(A, "/y") == 1.0
        assert sent.start(B, "/z") - sent.start(B, "/robots.txt") == 1.0

    async def test_a_crawl_delay_holds_for_two_requests_that_waited_together_for_a_busy_address(self) -> None:
        """Review QS-1a: both waited for the address, which was booked; they must still go out a Crawl-delay apart."""
        time = Virtual()
        sent: dict[str, float] = {}

        def answer(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/robots.txt":
                text = "User-agent: *\nCrawl-delay: 5\n" if request.headers["host"] == A else ""
                return httpx.Response(200, text=text)
            sent[request.url.path] = time()
            return httpx.Response(200)

        given = policy(min_interval_s=1.0, obey_robots=True, host_intervals={B: 20.0})
        async with Gateway(given, transport=httpx.MockTransport(answer), resolve=resolver({}), sleep=time.sleep,
                           clock=time) as gw:
            await time.run(gw.read_robots(A), gw.read_robots(B))
            await time.run(gw.get(f"https://{B}/neighbour"))
            await time.run(gw.get(f"https://{A}/one"), gw.get(f"https://{A}/two"))
        first, second = sorted((sent["/one"], sent["/two"]))
        assert first - sent["/neighbour"] >= 20.0
        assert second - first >= 5.0

    async def test_a_host_paused_while_its_request_waits_for_the_address_is_not_asked(self) -> None:
        """Review QS-1a: the host's turn comes after the wait for the address, so its breaker is seen."""
        coordinator = Recorder({KEY: 10.0, A: 300.0}, {A: 300.0})
        sent = Starts(Clock())
        async with gateway(Clock(), sent, policy(), coordinator=coordinator) as gw:
            with pytest.raises(HostResting) as resting:
                await gw.get(f"https://{A}/x")
        assert not isinstance(resting.value, AddressBusy) and not sent.seen
        assert [call[:2] for call in coordinator.calls if call[0] in ("reserve", "pause_left")] == [
            ("reserve", KEY),
            ("pause_left", KEY),
            ("reserve", A),
            ("pause_left", A),
        ]

    async def test_a_host_crowded_but_not_paused_behind_a_busy_address_does_not_rest(self) -> None:
        """Review QS-1a: turns a grouped request gave up crowd its host; that is the address's doing, not the host's."""
        coordinator = Recorder({KEY: 10.0, A: MAX_SHARED_WAIT_S + 1})
        sent = Starts(Clock())
        async with gateway(Clock(), sent, policy(), coordinator=coordinator) as gw:
            with pytest.raises(AddressBusy):
                await gw.get(f"https://{A}/x")
        assert not sent.seen

    async def test_a_grouped_request_waits_at_most_two_minutes_in_all_and_takes_no_turn_beyond(self) -> None:
        asked: list[float] = []

        class Counting(Recorder):
            async def reserve(self, key: str, interval_s: float, max_wait_s: float) -> float:
                asked.append(max_wait_s)
                return await super().reserve(key, interval_s, max_wait_s)

        coordinator = Counting({KEY: 50.0, A: 50.0})
        sent = Starts(Clock())
        async with gateway(Clock(), sent, policy(), coordinator=coordinator) as gw:
            with pytest.raises(AddressBusy):
                await gw.get(f"https://{A}/x")
        assert asked == [MAX_SHARED_WAIT_S, MAX_SHARED_WAIT_S, 20.0] and not sent.seen

    async def test_turns_that_never_come_free_together_end_as_address_busy(self) -> None:
        coordinator = Recorder({KEY: 1.0, A: 1.0})
        sent = Starts(Clock())
        async with gateway(Clock(), sent, policy(), coordinator=coordinator) as gw:
            with pytest.raises(AddressBusy):
                await gw.get(f"https://{A}/x")
        assert not sent.seen and len(coordinator.of("reserve", A)) == client._MAX_TURN_ROUNDS

    async def test_a_turn_of_the_address_more_than_a_minute_off_sends_nothing_and_lets_no_host_rest(self) -> None:
        clock = Clock(moves=False)
        sent = Starts(clock)
        async with gateway(clock, sent, policy(min_interval_s=40.0)) as gw:
            await gw.get(f"https://{A}/x")
            await gw.get(f"https://{B}/x")
            with pytest.raises(AddressBusy) as busy:
                await gw.get(f"https://{C}/x")
            assert isinstance(busy.value, HostResting) and busy.value.reason == "address_busy"
            assert busy.value.host == C and not busy.value.paused
            assert [host for host, _, _ in sent.seen] == [A, B]
            clock.now += 80.0
            await gw.get(f"https://{C}/x")
        assert [host for host, _, _ in sent.seen] == [A, B, C]

    async def test_the_address_changes_between_two_requests_and_the_second_takes_the_new_key(self) -> None:
        answers = iter([SHARED, ELSEWHERE])
        coordinator = Recorder()
        async with gateway(Clock(), Starts(Clock()), policy(), coordinator=coordinator,
                           resolve=lambda host, port: (next(answers),)) as gw:
            await gw.get(f"https://{A}/x")
            await gw.get(f"https://{A}/x")
        assert [call[1] for call in coordinator.calls if call[0] == "reserve" and call[1] != A] == [
            KEY,
            address_key(ELSEWHERE),
        ]

    async def test_robots_txt_every_hop_of_a_redirect_and_every_retry_take_a_turn_of_the_address(self) -> None:
        coordinator = Recorder()
        sent: list[str] = []

        def answer(request: httpx.Request) -> httpx.Response:
            sent.append(request.url.path)
            if request.url.path == "/robots.txt":
                return httpx.Response(404)
            if request.url.path == "/old":
                return httpx.Response(302, headers={"location": "/new"})
            return httpx.Response(503 if sent.count("/new") == 1 else 200)

        async with gateway(Clock(), answer, policy(obey_robots=True), coordinator=coordinator) as gw:
            await gw.get(f"https://{A}/old")
        assert sent == ["/robots.txt", "/old", "/new", "/new"]
        assert len(coordinator.of("reserve", KEY)) == len(sent) == len(coordinator.of("reserve", A))


class TestTheCoordinator:
    async def test_places_host_first_turns_address_first_both_with_the_hosts_cap_and_interval(self) -> None:
        coordinator = Recorder()
        given = policy(host_connections={A: 2}, host_intervals={A: 1.5})
        async with gateway(Clock(), Starts(Clock()), given, coordinator=coordinator) as gw:
            await gw.get(f"https://{A}/x")
        assert coordinator.calls == [
            ("place", A, 2),
            ("place", KEY, 2),
            ("reserve", KEY, 1.5),
            ("reserve", A, 1.5),
            ("report", A, False, None, None, None),
            ("report", KEY, False, None, A, 1),
            ("release", KEY),
            ("release", A),
        ]

    async def test_a_retry_after_moves_the_turn_of_the_host_and_of_the_address(self) -> None:
        coordinator = Recorder()
        transport = lambda request: httpx.Response(503, headers={"retry-after": "7"})  # noqa: E731
        async with gateway(Clock(), transport, policy(), coordinator=coordinator) as gw:
            with pytest.raises(UpstreamError):
                await gw.get(f"https://{A}/x", retry=False)
        assert coordinator.of("report", A) == [("report", A, True, 7.0, None, None)]
        assert coordinator.of("report", KEY) == [("report", KEY, True, 7.0, A, 1)]

    async def test_a_500_counts_for_the_host_alone_a_timeout_for_both(self) -> None:
        coordinator = Recorder()

        def answer(request: httpx.Request) -> httpx.Response:
            if request.headers["host"] == B:
                raise httpx.ReadTimeout("slow", request=request)
            return httpx.Response(500)

        async with gateway(Clock(), answer, policy(), coordinator=coordinator) as gw:
            with pytest.raises(UpstreamError):
                await gw.get(f"https://{A}/x", retry=False)
            with pytest.raises(UpstreamTimeout):
                await gw.get(f"https://{B}/x", retry=False)
        assert [call[2] for call in coordinator.of("report", A)] == [True]
        assert [call[2] for call in coordinator.of("report", B)] == [True]
        assert [call[2:5] for call in coordinator.of("report", KEY)] == [(True, None, B)]

    async def test_a_failed_tls_handshake_is_the_hosts_and_neither_counts_nor_resets_for_the_address(self) -> None:
        coordinator = Recorder()

        def answer(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("handshake", request=request) from ssl.SSLError("certificate verify failed")

        async with gateway(Clock(), answer, policy(), coordinator=coordinator) as gw:
            with pytest.raises(UpstreamUnreachable):
                await gw.get(f"https://{A}/x", retry=False)
        assert [call[2] for call in coordinator.of("report", A)] == [True]
        assert coordinator.of("report", KEY) == []

    @pytest.mark.parametrize(
        ("delays", "paused", "is_paused"),
        [
            pytest.param({KEY: MAX_SHARED_WAIT_S + 1}, {}, False, id="booked"),
            pytest.param({KEY: 5.0}, {KEY: MAX_SHARED_WAIT_S + 1}, True, id="paused"),
        ],
    )
    async def test_an_address_far_off_ends_the_request_as_address_busy_and_nothing_is_sent(
        self, delays: dict[str, float], paused: dict[str, float], is_paused: bool
    ) -> None:
        coordinator = Recorder(delays, paused)
        sent = Starts(Clock())
        async with gateway(Clock(), sent, policy(), coordinator=coordinator) as gw:
            with pytest.raises(AddressBusy) as busy:
                await gw.get(f"https://{A}/x")
        assert busy.value.paused is is_paused and not sent.seen
        assert not coordinator.of("report", A) and not coordinator.of("report", KEY)
        assert coordinator.calls[-2:] == [("release", KEY), ("release", A)]

    async def test_a_request_cancelled_while_it_waits_for_the_addresss_place_gives_the_hosts_back(self) -> None:
        class Blocking(Recorder):
            @asynccontextmanager
            async def place(self, key: str, cap: int) -> AsyncIterator[int]:
                self.calls.append(("place", key, cap))
                try:
                    if key == KEY:
                        await asyncio.Event().wait()
                    yield 1
                finally:
                    self.calls.append(("release", key))

        coordinator = Blocking()
        async with gateway(Clock(), Starts(Clock()), policy(), coordinator=coordinator) as gw:
            waiting = asyncio.create_task(gw.get(f"https://{A}/x"))
            await until(lambda: ("place", KEY, 6) in coordinator.calls)
            waiting.cancel()
            with pytest.raises(asyncio.CancelledError):
                await waiting
        assert coordinator.calls == [("place", A, 6), ("place", KEY, 6), ("release", KEY), ("release", A)]

    async def test_without_grouping_the_coordinator_is_asked_as_before(self) -> None:
        coordinator = Recorder()
        async with gateway(Clock(), Starts(Clock()), policy(group_by_address=False), coordinator=coordinator) as gw:
            await gw.get(f"https://{A}/x")
        assert all(call[1] == A for call in coordinator.calls)


class TestTheSlotsOfTheAddress:
    async def test_two_hosts_on_one_address_share_its_places_on_two_addresses_not(self) -> None:
        for addresses, expected in (({}, 1), ({B: ELSEWHERE}, 2)):
            inside = 0
            most = 0

            async def answer(request: httpx.Request) -> httpx.Response:
                nonlocal inside, most
                inside += 1
                most = max(most, inside)
                await asyncio.sleep(0.01)
                inside -= 1
                return httpx.Response(200)

            given = policy(max_connections_per_host=1)
            async with Gateway(given, transport=httpx.MockTransport(answer), resolve=resolver(addresses)) as gw:
                await asyncio.gather(*(gw.get(f"https://{host}/{n}") for n in range(3) for host in (A, B)))
            assert most == expected

    async def test_two_hosts_with_two_places_each_never_wait_for_each_other(self) -> None:
        inside = 0
        most = 0

        async def answer(request: httpx.Request) -> httpx.Response:
            nonlocal inside, most
            inside += 1
            most = max(most, inside)
            await asyncio.sleep(0)
            inside -= 1
            return httpx.Response(200)

        given = policy(max_connections_per_host=2)
        async with Gateway(given, transport=httpx.MockTransport(answer), resolve=resolver({})) as gw:
            await asyncio.wait_for(
                asyncio.gather(*(gw.get(f"https://{host}/{n}") for n in range(20) for host in (A, B))), timeout=10
            )
        assert most == 2

    async def test_a_request_cancelled_while_it_waits_for_the_address_gives_the_hosts_slot_back(self) -> None:
        given = policy(max_connections_per_host=1)
        slots = ReadSlots(given)
        async with Gateway(given, transport=httpx.MockTransport(lambda r: httpx.Response(200)),
                           resolve=resolver({}), slots=slots) as gw:
            async with slots.aslot(B, SHARED):
                waiting = asyncio.create_task(gw.get(f"https://{A}/x"))
                await until(lambda: slots._hosts[KEY].waiters)
                assert slots._hosts[A].held == 1
                waiting.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await waiting
            assert slots._hosts[A].held == 0 and not slots._hosts[KEY].waiters
            assert slots._hosts[KEY].held == 0

    async def test_a_holder_brings_the_cap_of_its_host_and_one_with_cap_1_is_not_overtaken(self) -> None:
        slots = ReadSlots(policy(host_connections={A: 1, B: 2}))
        order: list[str] = []
        async with slots.aslot(B, SHARED):
            first = asyncio.create_task(self._hold(slots, A, order))
            await until(lambda: slots._hosts[KEY].waiters)
            second = asyncio.create_task(self._hold(slots, B, order))
            await asyncio.sleep(0.01)
            assert order == [] and len(slots._hosts[KEY].waiters) == 2
        await asyncio.gather(first, second)
        assert order == [A, B]

    @staticmethod
    async def _hold(slots: ReadSlots, host: str, order: list[str]) -> None:
        async with slots.aslot(host, SHARED):
            order.append(host)

    def test_a_thread_takes_the_address_after_the_host(self) -> None:
        slots = ReadSlots(policy(max_connections_per_host=1))
        with slots.slot(A, SHARED):
            assert slots._hosts[A].held == 1 and slots._hosts[KEY].held == 1
        assert slots._hosts[A].held == 0 and slots._hosts[KEY].held == 0


class TestAddressOf:
    def test_hosts_on_one_address_compare_equal_and_the_value_prints_no_address(self) -> None:
        gw = Gateway(policy(), resolve=resolver({C: ELSEWHERE}))
        a, b, c = gw.address_of(A), gw.address_of(B), gw.address_of(C)
        assert isinstance(a, AddressGroup) and a == b and hash(a) == hash(b) and a != c
        for shown in (repr(a), str(a), f"{a}"):
            assert SHARED not in shown and "addr:" not in shown

    @pytest.mark.parametrize(
        "given",
        [pytest.param({"group_by_address": False}, id="no-grouping"), pytest.param({"address_separate": {A}}, id="separate")],
    )
    def test_a_host_that_is_not_grouped_has_none(self, given: dict[str, object]) -> None:
        assert Gateway(policy(**given), resolve=resolver({})).address_of(A) is None

    def test_a_host_off_the_allowlist_is_refused_before_anything_is_resolved(self) -> None:
        asked: list[str] = []
        with pytest.raises(UrlRejected):
            Gateway(policy(), resolve=resolver({}, asked)).address_of("elsewhere.net")
        assert asked == []


class TestWhatIsRefused:
    @pytest.mark.parametrize(
        "separate",
        [
            pytest.param({"93.184.216.34"}, id="ip"),
            pytest.param({""}, id="empty"),
            pytest.param({"*.example.org"}, id="pattern"),
            pytest.param({"addr:93.184.216.34"}, id="key"),
        ],
    )
    def test_address_separate_holds_host_names_only(self, separate: set[str]) -> None:
        with pytest.raises(UrlRejected):
            policy(address_separate=separate)

    def test_address_separate_is_not_one_string(self) -> None:
        with pytest.raises(ValueError, match="not one string"):
            policy(address_separate=A)

    @pytest.mark.parametrize("value", [1, "yes", None])
    def test_group_by_address_is_a_bool(self, value: object) -> None:
        with pytest.raises(ValueError, match="True or False"):
            policy(group_by_address=value)

    async def test_a_host_spelled_as_a_key_is_refused_before_anything_is_resolved(self) -> None:
        asked: list[str] = []
        gw = Gateway(policy(), transport=httpx.MockTransport(lambda r: httpx.Response(200)),
                     resolve=resolver({}, asked))
        async with gw:
            with pytest.raises(UrlRejected):
                await gw.get("https://addr:93.184.216.34/x")
        with pytest.raises(UrlRejected):
            gw.address_of("addr:93.184.216.34")
        for spelling in ("addr:93.184.216.34", "ADDR:93.184.216.34", " addr:93.184.216.34"):
            with pytest.raises(UrlRejected) as refused:
                ReadSlots(policy()).slot(spelling).__enter__()
            assert "93.184.216.34" not in str(refused.value) and "addr" not in str(refused.value).lower()
        assert asked == []

    @pytest.mark.parametrize(
        "key",
        ["93.184.216.34", "addr:", "addr:example.org", "addr:093.184.216.34", "addr:2001:DB8::1", "host:1.2.3.4"],
    )
    def test_a_key_of_an_address_has_one_spelling_and_the_error_does_not_repeat_it(self, key: str) -> None:
        with pytest.raises(ValueError) as refused:
            check_address_key(key)
        assert key not in str(refused.value) or key == "addr:"

    def test_the_key_of_an_address(self) -> None:
        assert address_key(SHARED) == "addr:93.184.216.34"
        assert address_key("2001:DB8:0::1") == "addr:2001:db8::1"
        assert check_address_key("addr:2001:db8::1") == "addr:2001:db8::1"


class TestTheLogLine:
    async def test_the_line_carries_the_wait_and_the_hosts_on_the_address_and_nothing_of_the_address(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        own = "93.184.216.36"  # this test's address alone: the process counts hosts per address across gateways
        clock = Clock()
        caplog.set_level(logging.INFO, logger="earthx.gateway")
        async with gateway(clock, Starts(clock), policy(min_interval_s=1.0), resolve=resolver({A: own, B: own})) as gw:
            await gw.get(f"https://{A}/x")
            await gw.get(f"https://{B}/x")
        async with gateway(clock, Starts(clock), policy(group_by_address=False)) as plain:
            await plain.get(f"https://{C}/x")
        lines = [record for record in caplog.records if record.getMessage() == "gateway request"]
        assert [(r.gateway_host, r.gateway_wait_ms, r.gateway_address_hosts) for r in lines] == [  # type: ignore[attr-defined]
            (A, 0, 1),
            (B, 1000, 2),
            (C, 0, None),
        ]
        for record in caplog.records:
            assert own not in str(record.__dict__) and "addr:" not in str(record.__dict__)
