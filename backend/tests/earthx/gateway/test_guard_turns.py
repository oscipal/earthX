"""The guard per address, network and run (M6-30 V3 to V5; docs/plans/m6/m6-30-harvest-ohne-scan-muster.md §2.4-§2.6).

V3: an address of a guarded host that gave no connection is not tried again and rests for the run, for every host on
it; a host with a line of its own keeps its three attempts. V4: new addresses of one /24 come at most six a minute, and
three addresses of it without a connection within ten minutes let it rest for new ones. V5: new addresses of all steps
come at most thirty a minute. Hosts and addresses are reserved names; the coordinator is the model of ``test_guard``.
"""

from __future__ import annotations

import logging
import ssl
from collections.abc import Callable

import httpx
import pytest

from earthx.gateway import (
    NEW_ADDRESSES_KEY,
    AddressBusy,
    GuardLimits,
    HostResting,
    NameNotResolved,
    NetResting,
    Policy,
    UpstreamTimeout,
    UpstreamUnreachable,
    address_key,
    check_net_key,
    net_key,
)
from tests.conftest import own_log_text
from tests.earthx.gateway.test_address_turns import Clock
from tests.earthx.gateway.test_guard import OWN, VALUES, Guarded, gateway, lines, policy, refused

pytestmark = pytest.mark.anyio

LIMITS = GuardLimits(**VALUES)  # type: ignore[arg-type]
#: Hosts ``n<i>.portal.example.org`` lie in one /24, ``m<i>.portal.example.org`` each in a /24 of its own.
NET = "93.184.216"
ALIAS = "alias.portal.example.org"
ADDRESSES = {
    **{f"n{i}.portal.example.org": f"{NET}.{10 + i}" for i in range(10)},
    **{f"m{i}.portal.example.org": f"93.184.{100 + i}.7" for i in range(10)},
    ALIAS: f"{NET}.10",
    OWN: f"{NET}.200",
}


def n(i: int) -> str:
    return f"n{i}.portal.example.org"


def m(i: int) -> str:
    return f"m{i}.portal.example.org"


def resolve(host: str, port: int) -> tuple[str, ...]:
    if host not in ADDRESSES:
        raise NameNotResolved("host does not resolve", host=host)
    return (ADDRESSES[host],)


def key(host: str) -> str:
    return address_key(ADDRESSES[host])


def connect_timeout() -> Exception:
    return httpx.ConnectTimeout("t")


def tls() -> Exception:
    error = httpx.ConnectError("connect failed")
    error.__cause__ = ssl.SSLCertVerificationError("unable to get issuer")
    return error


class Sent:
    """A transport that records when each request reached it; hosts in ``failing`` raise ``error``."""

    def __init__(self, clock: Clock, failing: frozenset[str] = frozenset(), error: Callable[[], Exception] = refused):
        self.clock = clock
        self.failing = failing
        self.error = error
        self.at: list[tuple[str, float]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        host = request.headers["host"]
        self.at.append((host, self.clock()))
        if host in self.failing:
            raise self.error()
        return httpx.Response(200, text="User-agent: *\nAllow: /\n")

    def hosts(self) -> list[str]:
        return [host for host, _ in self.at]

    def starts(self) -> list[float]:
        return [at for _, at in self.at]


def guarded(clock: Clock, sent: Sent, coordinator: Guarded, given: Policy | None = None, **options: object):
    return gateway(clock, sent, given, coordinator=coordinator, guard=LIMITS, resolve=resolve, **options)


class TestTheKeyOfANetwork:
    def test_it_is_the_slash_24_or_the_slash_64(self) -> None:
        assert net_key("93.184.216.34") == "net:93.184.216.0/24"
        assert net_key("2001:db8:1:2::7") == "net:2001:db8:1:2::/64"
        assert check_net_key("net:93.184.216.0/24") == "net:93.184.216.0/24"

    @pytest.mark.parametrize(
        "wrong", ["93.184.216.0/24", "net:93.184.216.34/24", "net:93.184.0.0/16", "net:2001:db8::/48", "net:x", 7]
    )
    def test_anything_else_is_refused_without_repeating_it(self, wrong: object) -> None:
        with pytest.raises(ValueError) as raised:
            check_net_key(wrong)  # type: ignore[arg-type]
        assert "93.184" not in str(raised.value)

    def test_a_value_that_is_no_address_is_not_repeated(self) -> None:
        with pytest.raises(ValueError) as raised:
            net_key("secret.example.org")
        assert "secret" not in str(raised.value)


class TestRestingForTheRun:
    """V3."""

    async def test_one_failed_connection_and_the_address_rests_for_every_host_on_it(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        clock = Clock()
        coordinator = Guarded(clock)
        sent = Sent(clock, frozenset({n(0)}), connect_timeout)
        async with guarded(clock, sent, coordinator) as gw:
            with caplog.at_level(logging.INFO, logger="earthx"):
                with pytest.raises(UpstreamTimeout):
                    await gw.get(f"https://{n(0)}/x")
                with pytest.raises(HostResting) as raised:
                    await gw.get(f"https://{ALIAS}/x")
        assert sent.hosts() == [n(0)]
        assert coordinator.run[key(n(0))] == "resting"
        assert not isinstance(raised.value, AddressBusy) and raised.value.host == ALIAS
        assert ADDRESSES[ALIAS] not in str(raised.value)
        (rests,) = lines(caplog, "source address rests for the run")
        assert rests.host == n(0) and ADDRESSES[n(0)] not in own_log_text(rests)

    async def test_another_gateway_of_the_run_asks_the_coordinator_and_rests_too(self) -> None:
        clock = Clock()
        coordinator = Guarded(clock)
        coordinator.run[key(n(0))] = "resting"
        sent = Sent(clock)
        async with guarded(clock, sent, coordinator) as gw:
            for _ in range(2):
                with pytest.raises(HostResting):
                    await gw.get(f"https://{ALIAS}/x")
        assert sent.at == [] and len(coordinator.of("admit", key(n(0)))) == 1

    async def test_the_first_contact_for_robots_txt_is_not_tried_again_either(self) -> None:
        clock = Clock()
        coordinator = Guarded(clock)
        sent = Sent(clock, frozenset({n(0)}), refused)
        async with guarded(clock, sent, coordinator, policy(obey_robots=True)) as gw:
            with pytest.raises(HostResting, match=r"robots\.txt is not readable"):
                await gw.get(f"https://{n(0)}/x")
        assert sent.hosts() == [n(0)]
        assert coordinator.run[key(n(0))] == "resting"

    async def test_a_host_with_a_line_of_its_own_keeps_three_attempts(self) -> None:
        clock = Clock()
        coordinator = Guarded(clock)
        sent = Sent(clock, frozenset({OWN}), connect_timeout)
        async with guarded(clock, sent, coordinator) as gw:
            with pytest.raises(UpstreamTimeout):
                await gw.get(f"https://{OWN}/x")
        assert sent.hosts() == [OWN] * 3
        assert coordinator.run == {} and coordinator.of("count", net_key(ADDRESSES[OWN])) == []

    @pytest.mark.parametrize(
        ("error", "raised"), [(lambda: httpx.ReadTimeout("t"), UpstreamTimeout), (tls, UpstreamUnreachable)]
    )
    async def test_an_answer_too_slow_or_a_tls_failure_lets_nothing_rest(self, error: Callable, raised: type) -> None:
        clock = Clock()
        coordinator = Guarded(clock)
        sent = Sent(clock, frozenset({n(0)}), error)
        async with guarded(clock, sent, coordinator) as gw:
            with pytest.raises(raised):
                await gw.get(f"https://{n(0)}/x")
        assert sent.hosts() == [n(0)] * 3
        assert coordinator.run == {key(n(0)): "seen"}


class TestNewAddressesOfANetwork:
    """V4."""

    async def test_seven_new_addresses_of_one_network_come_ten_seconds_apart(self) -> None:
        clock = Clock()
        sent = Sent(clock)
        async with guarded(clock, sent, Guarded(clock)) as gw:
            for i in range(7):
                await gw.get(f"https://{n(i)}/x")
        assert sent.starts() == [1000.0 + 10 * i for i in range(7)]

    async def test_a_known_address_takes_no_turn(self) -> None:
        clock = Clock()
        coordinator = Guarded(clock)
        sent = Sent(clock)
        async with guarded(clock, sent, coordinator) as gw:
            await gw.get(f"https://{n(0)}/x")
            await gw.get(f"https://{ALIAS}/x")
            await gw.get(f"https://{n(0)}/y")
        assert sent.starts() == [1000.0] * 3
        assert len(coordinator.of("reserve", net_key(ADDRESSES[n(0)]))) == 1

    async def test_three_addresses_without_a_connection_let_the_network_rest_for_new_ones(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        clock = Clock()
        coordinator = Guarded(clock)
        sent = Sent(clock, frozenset({n(1), n(2), n(3)}), refused)
        async with guarded(clock, sent, coordinator) as gw:
            with caplog.at_level(logging.INFO, logger="earthx"):
                await gw.get(f"https://{n(0)}/x")
                for i in (1, 2, 3):
                    with pytest.raises(UpstreamUnreachable):
                        await gw.get(f"https://{n(i)}/x")
                with pytest.raises(NetResting) as raised:
                    await gw.get(f"https://{n(4)}/x")
                await gw.get(f"https://{n(0)}/y")
                await gw.get(f"https://{m(0)}/x")
        assert sent.hosts() == [n(0), n(1), n(2), n(3), n(0), m(0)]
        error = raised.value
        assert isinstance(error, AddressBusy) and (error.reason, error.host) == ("net_resting", n(4))
        assert NET not in str(error)
        (paused,) = lines(caplog, "source net paused")
        assert (paused.host, paused.net_addresses, paused.pause_s) == (n(3), 3, 3600.0)
        assert key(n(4)) not in coordinator.run
        assert coordinator.paused_until[net_key(ADDRESSES[n(0)])] == pytest.approx(clock() - 10 + 3600, abs=20)


class TestNewAddressesOfTheRun:
    """V5, and the order of §2.6."""

    async def test_new_addresses_of_different_networks_come_two_seconds_apart(self) -> None:
        clock = Clock()
        sent = Sent(clock)
        async with guarded(clock, sent, Guarded(clock)) as gw:
            for i in range(4):
                await gw.get(f"https://{m(i)}/x")
        assert sent.starts() == [1000.0, 1002.0, 1004.0, 1006.0]

    async def test_a_turn_further_off_than_its_limit_is_not_taken_and_nothing_is_marked(self) -> None:
        clock = Clock()
        coordinator = Guarded(clock)
        coordinator.next_start[NEW_ADDRESSES_KEY] = clock() + 601
        sent = Sent(clock)
        async with guarded(clock, sent, coordinator) as gw:
            with pytest.raises(AddressBusy) as raised:
                await gw.get(f"https://{m(0)}/x")
        assert raised.value.reason == "address_busy" and sent.at == []
        assert coordinator.run == {} and coordinator.next_start[NEW_ADDRESSES_KEY] == clock() + 601

    async def test_the_order_before_a_first_attempt(self) -> None:
        clock = Clock()
        coordinator = Guarded(clock)
        sent = Sent(clock)
        async with guarded(clock, sent, coordinator) as gw:
            await gw.get(f"https://{n(0)}/x")
        net = net_key(ADDRESSES[n(0)])
        guard_calls = [call[:2] for call in coordinator.calls if call[1] in (key(n(0)), net, NEW_ADDRESSES_KEY)]
        assert guard_calls == [
            ("admit", key(n(0))),
            ("pause_left", net),
            ("reserve", net),
            ("reserve", NEW_ADDRESSES_KEY),
            ("mark", key(n(0))),
        ]

    async def test_a_resting_network_is_asked_before_its_turn(self) -> None:
        clock = Clock()
        coordinator = Guarded(clock)
        coordinator.pause(net_key(ADDRESSES[n(0)]), 3600)
        async with guarded(clock, Sent(clock), coordinator) as gw:
            with pytest.raises(NetResting):
                await gw.get(f"https://{n(0)}/x")
        assert coordinator.next_start == {}

    async def test_an_unguarded_policy_takes_no_turn(self) -> None:
        clock = Clock()
        coordinator = Guarded(clock)
        sent = Sent(clock)
        async with guarded(clock, sent, coordinator, policy(guard=False)) as gw:
            for i in range(3):
                await gw.get(f"https://{n(i)}/x")
        assert sent.starts() == [1000.0] * 3 and coordinator.next_start == {}


class TestTheLines:
    async def test_only_the_first_attempt_at_a_new_address_says_so(self, caplog: pytest.LogCaptureFixture) -> None:
        clock = Clock()
        coordinator = Guarded(clock)
        async with guarded(clock, Sent(clock), coordinator, policy(obey_robots=True)) as gw:
            with caplog.at_level(logging.INFO, logger="earthx.gateway"):
                await gw.get(f"https://{n(0)}/x")
                await gw.get(f"https://{ALIAS}/x")
        requests = lines(caplog, "gateway request")
        assert [(r.gateway_host, r.gateway_kind, r.gateway_first) for r in requests] == [
            (n(0), "robots", True),
            (n(0), None, None),
            (ALIAS, "robots", None),
            (ALIAS, None, None),
        ]

    async def test_no_line_names_an_address_or_a_network(self, caplog: pytest.LogCaptureFixture) -> None:
        clock = Clock()
        coordinator = Guarded(clock)
        sent = Sent(clock, frozenset({n(1), n(2), n(3)}), connect_timeout)
        async with guarded(clock, sent, coordinator) as gw:
            with caplog.at_level(logging.DEBUG):
                await gw.get(f"https://{n(0)}/x")
                for i in (1, 2, 3, 4):
                    with pytest.raises(HostResting if i == 4 else UpstreamTimeout):
                        await gw.get(f"https://{n(i)}/x")
        assert lines(caplog, "source net paused")
        for record in caplog.records:
            text = own_log_text(record)
            assert NET not in text and "net:" not in text and "addr:" not in text
