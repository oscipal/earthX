"""The guard against the pattern of a scan (M6-30; docs/plans/m6/m6-30-harvest-ohne-scan-muster.md §2.2, §2.3).

V1: every attempt without an answer names how it ended (``connect_timeout``, ``refused``, ``unreachable``, ``tls``,
``read_timeout``, ``transport``), and a name that does not resolve gets a line of its own (``dns``). V2: the failed
connections of all instances are counted together; past the limit, a first attempt of the run at a new address of a
guarded host waits for the pause, and at the last pause a run may meet it takes no new address any more. Hosts and
addresses are reserved names; the coordinator is an in-memory model of the functions of migration 053.
"""

from __future__ import annotations

import errno
import logging
import socket
import ssl
from collections.abc import Callable

import httpx
import pytest

from earthx.gateway import (
    FAILED_CONNECTS_KEY,
    AddressBusy,
    Admission,
    Gateway,
    GuardClosed,
    GuardLimits,
    HostResting,
    NameNotResolved,
    Policy,
    SourcesStopped,
    UpstreamTimeout,
    UpstreamUnreachable,
    address_key,
    client,
    resolve_host,
)
from tests.conftest import own_log_text
from tests.earthx.gateway.test_address_turns import Clock, Recorder

pytestmark = pytest.mark.anyio

A = "www.portal-a.example.org"
B = "www.portal-b.example.org"
OWN = "stac.example.org"
ADDRESSES = {A: "93.184.216.34", B: "93.184.216.35", OWN: "93.184.216.36"}
LIMITS = GuardLimits(failed_max=2, failed_window_s=60, failed_pause_s=600, pauses_per_run=2)


def resolve(host: str, port: int) -> tuple[str, ...]:
    if host not in ADDRESSES:
        raise NameNotResolved("host does not resolve", host=host)
    return (ADDRESSES[host],)


def policy(**options: object) -> Policy:
    options.setdefault("guard", True)
    return Policy(allowed_hosts=frozenset({"example.org"}), address_separate=frozenset({OWN}), **options)  # type: ignore[arg-type]


class Guarded(Recorder):
    """The coordinator of every instance, with the guard as migration 053 keeps it, on the test's clock."""

    def __init__(self, clock: Clock) -> None:
        super().__init__()
        self.clock = clock
        self.events: list[float] = []
        self.paused_at: float | None = None
        self.paused_until = 0.0
        self.seen: set[str] = set()
        self.met: set[float] = set()

    async def count(self, key: str, *, window_s: float, most: int, pause_s: float) -> tuple[int, bool]:
        self.calls.append(("count", key))
        now = self.clock()
        self.events = [at for at in self.events if at > now - window_s] + [now]
        counted = len(self.events)
        opened = counted > most and self.paused_until <= now
        if opened:
            self.paused_at, self.paused_until, self.events = now, now + pause_s, []
        return counted, opened

    async def admit(self, key: str, *, guard: str, pauses: int) -> Admission:
        self.calls.append(("admit", key))
        assert guard == FAILED_CONNECTS_KEY
        if key in self.seen:
            return Admission(admitted=True)
        now = self.clock()
        if self.paused_until > now:
            assert self.paused_at is not None
            self.met.add(self.paused_at)
        if len(self.met) >= pauses:
            return Admission(admitted=False, closed=True)
        if self.paused_until > now:
            return Admission(admitted=False, wait_s=self.paused_until - now)
        self.seen.add(key)
        return Admission(admitted=True)


def fails(error: Callable[[], Exception], hosts: frozenset[str] = frozenset({A, B, OWN})):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.headers["host"] in hosts:
            raise error()
        return httpx.Response(200, json={})

    return handler


def refused() -> Exception:
    try:
        raise ConnectionRefusedError(errno.ECONNREFUSED, "refused")
    except ConnectionRefusedError as cause:
        error = httpx.ConnectError("connect failed")
        error.__cause__ = cause
        return error


def gateway(clock: Clock, handler: Callable, given: Policy | None = None, **options: object) -> Gateway:
    options.setdefault("resolve", resolve)
    return Gateway(
        given or policy(),
        transport=httpx.MockTransport(handler),
        sleep=clock.sleep,
        clock=clock,
        **options,  # type: ignore[arg-type]
    )


def lines(caplog: pytest.LogCaptureFixture, message: str) -> list[logging.LogRecord]:
    return [record for record in caplog.records if record.getMessage() == message]


class TestTheKindOfAFailure:
    """V1: what ``gateway_error`` says, without the text of the error."""

    @pytest.mark.parametrize(
        ("error", "kind"),
        [
            (httpx.ConnectTimeout("t"), "connect_timeout"),
            (httpx.ReadTimeout("t"), "read_timeout"),
            (httpx.WriteTimeout("t"), "timeout"),
            (httpx.PoolTimeout("t"), "timeout"),
            (refused(), "refused"),
            (httpx.ConnectError("no route"), "unreachable"),
            (httpx.ReadError("reset"), "transport"),
            (httpx.RemoteProtocolError("bad"), "transport"),
        ],
    )
    def test_each_end_has_its_name(self, error: Exception, kind: str) -> None:
        assert client._failure_kind(error) == kind

    def test_a_refusal_is_told_by_its_errno_too(self) -> None:
        error = httpx.ConnectError("connect failed")
        error.__cause__ = OSError(errno.ECONNREFUSED, "refused")
        assert client._failure_kind(error) == "refused"
        error.__cause__ = OSError(errno.ENETUNREACH, "no route")
        assert client._failure_kind(error) == "unreachable"

    def test_a_tls_failure_while_connecting_is_tls_and_no_failed_connection(self) -> None:
        error = httpx.ConnectError("connect failed")
        error.__cause__ = ssl.SSLCertVerificationError("unable to get issuer")
        assert client._failure_kind(error) == "tls"

    @pytest.mark.parametrize(
        ("error", "raised", "kind"),
        [
            (refused, UpstreamUnreachable, "refused"),
            (lambda: httpx.ConnectTimeout("t"), UpstreamTimeout, "connect_timeout"),
            (lambda: httpx.ReadTimeout("t"), UpstreamTimeout, "read_timeout"),
        ],
    )
    async def test_the_line_of_the_attempt_names_it(
        self, caplog: pytest.LogCaptureFixture, error: Callable[[], Exception], raised: type, kind: str
    ) -> None:
        async with gateway(Clock(), fails(error), policy(guard=False)) as gw:
            with caplog.at_level(logging.INFO, logger="earthx.gateway"), pytest.raises(raised):
                await gw.get(f"https://{A}/x", retry=False)
        assert [record.gateway_error for record in lines(caplog, "gateway request")] == [kind]


class TestANameThatDoesNotResolve:
    """V1: the error of the resolver gets a line, attempt 0, without status; nothing went to the host."""

    async def test_it_has_a_line_of_its_own(self, caplog: pytest.LogCaptureFixture) -> None:
        sent: list[httpx.Request] = []
        async with gateway(Clock(), lambda request: sent.append(request) or httpx.Response(200)) as gw:
            with caplog.at_level(logging.INFO, logger="earthx.gateway"), pytest.raises(NameNotResolved):
                await gw.get("https://gone.example.org/x", params={"bbox": "1,2,3,4"})
        (line,) = lines(caplog, "gateway request")
        assert (line.gateway_host, line.gateway_error, line.gateway_attempt, line.gateway_status) == (
            "gone.example.org",
            "dns",
            0,
            None,
        )
        assert sent == []
        assert "1,2,3,4" not in own_log_text(line)

    async def test_asking_for_the_address_of_such_a_host_writes_it_too(self, caplog: pytest.LogCaptureFixture) -> None:
        async with gateway(Clock(), lambda request: httpx.Response(200), policy(group_by_address=True)) as gw:
            with caplog.at_level(logging.INFO, logger="earthx.gateway"), pytest.raises(NameNotResolved):
                gw.address_of("gone.example.org")
        assert [record.gateway_error for record in lines(caplog, "gateway request")] == ["dns"]

    async def test_a_rejected_address_is_no_dns_line(self, caplog: pytest.LogCaptureFixture) -> None:
        async with gateway(Clock(), lambda request: httpx.Response(200), resolve=lambda host, port: ("10.0.0.1",)) as gw:
            with caplog.at_level(logging.INFO, logger="earthx.gateway"), pytest.raises(Exception, match="routable"):
                await gw.get(f"https://{A}/x")
        assert lines(caplog, "gateway request") == []

    def test_the_system_resolver_says_which_it_was(self, monkeypatch: pytest.MonkeyPatch) -> None:
        def gaierror(*args: object, **kwargs: object) -> list:
            raise socket.gaierror(socket.EAI_NONAME, "not known")

        monkeypatch.setattr(socket, "getaddrinfo", gaierror)
        with pytest.raises(NameNotResolved, match="does not resolve"):
            resolve_host("gone.example.org")
        monkeypatch.setattr(socket, "getaddrinfo", lambda *args, **kwargs: [])
        with pytest.raises(NameNotResolved, match="resolves to nothing"):
            resolve_host("gone.example.org")


class TestCountingFailedConnections:
    """V2: every gateway with limits counts, whatever its policy; only attempts that got no connection count."""

    @pytest.mark.parametrize(
        ("error", "counted"),
        [
            (refused, True),
            (lambda: httpx.ConnectTimeout("t"), True),
            (lambda: httpx.ConnectError("no route"), True),
            (lambda: httpx.ReadTimeout("t"), False),
            (lambda: httpx.ReadError("reset"), False),
        ],
    )
    async def test_only_a_connection_that_was_not_made_counts(self, error: Callable, counted: bool) -> None:
        clock = Clock()
        coordinator = Guarded(clock)
        async with gateway(clock, fails(error), policy(guard=False), coordinator=coordinator, guard=LIMITS) as gw:
            with pytest.raises((UpstreamTimeout, UpstreamUnreachable)):
                await gw.get(f"https://{A}/x", retry=False)
        assert coordinator.of("count", FAILED_CONNECTS_KEY) == ([("count", FAILED_CONNECTS_KEY)] if counted else [])

    async def test_an_answer_and_a_tls_failure_count_nothing(self) -> None:
        clock = Clock()
        coordinator = Guarded(clock)

        def tls() -> Exception:
            error = httpx.ConnectError("connect failed")
            error.__cause__ = ssl.SSLCertVerificationError("unable to get issuer")
            return error

        async with gateway(clock, fails(tls, frozenset({B})), coordinator=coordinator, guard=LIMITS) as gw:
            await gw.get(f"https://{A}/x")
            with pytest.raises(UpstreamUnreachable):
                await gw.get(f"https://{B}/x", retry=False)
        assert coordinator.of("count", FAILED_CONNECTS_KEY) == []

    async def test_past_the_limit_the_guard_pauses_with_one_line_that_names_no_host(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        clock = Clock(moves=False)
        coordinator = Guarded(clock)
        async with gateway(clock, fails(refused), policy(guard=False), coordinator=coordinator, guard=LIMITS) as gw:
            with caplog.at_level(logging.INFO, logger="earthx"):
                for _ in range(4):
                    with pytest.raises(UpstreamUnreachable):
                        await gw.get(f"https://{A}/x", retry=False)
        (tripped,) = lines(caplog, "source guard tripped")
        assert (tripped.guard_failed, tripped.guard_window_s, tripped.guard_pause_s) == (3, 60.0, 600.0)
        assert A not in own_log_text(tripped) and ADDRESSES[A] not in own_log_text(tripped)
        assert coordinator.paused_until == clock() + 600


class TestTheGuardAtWork:
    """V2 (F3): only a first attempt of the run at a new address of a guarded host waits, and at the last pause a run may
    meet it is closed."""

    @staticmethod
    def paused(clock: Clock, coordinator: Guarded, seconds: float = 600) -> None:
        coordinator.paused_at, coordinator.paused_until = clock(), clock() + seconds

    async def test_a_new_address_waits_for_the_pause_in_steps_and_then_goes(self) -> None:
        clock = Clock()
        coordinator = Guarded(clock)
        handler_seen: list[float] = []

        def handler(request: httpx.Request) -> httpx.Response:
            handler_seen.append(clock())
            return httpx.Response(200, json={})

        async with gateway(clock, handler, coordinator=coordinator, guard=LIMITS, halt=lambda: False) as gw:
            await gw.get(f"https://{A}/x")
            self.paused(clock, coordinator, 12)
            start = clock()
            await gw.get(f"https://{A}/y")
            assert handler_seen[-1] == start
            await gw.get(f"https://{B}/x")
        assert handler_seen[-1] >= start + 12
        assert coordinator.seen == {address_key(ADDRESSES[A]), address_key(ADDRESSES[B])}

    async def test_the_wait_asks_the_stop(self) -> None:
        clock = Clock()
        coordinator = Guarded(clock)
        self.paused(clock, coordinator)
        asked: list[float] = []

        def halt() -> bool:
            asked.append(clock())
            return clock() > 1010

        async with gateway(clock, fails(refused, frozenset()), coordinator=coordinator, guard=LIMITS, halt=halt) as gw:
            with pytest.raises(SourcesStopped):
                await gw.get(f"https://{A}/x")
        assert clock() <= 1020

    async def test_a_host_with_a_line_of_its_own_and_an_unguarded_policy_do_not_wait(self) -> None:
        clock = Clock(moves=False)
        coordinator = Guarded(clock)
        self.paused(clock, coordinator)
        async with gateway(clock, fails(refused, frozenset()), coordinator=coordinator, guard=LIMITS) as gw:
            await gw.get(f"https://{OWN}/x")
        async with gateway(clock, fails(refused, frozenset()), policy(guard=False), coordinator=coordinator, guard=LIMITS) as gw:
            await gw.get(f"https://{A}/x")
        assert coordinator.of("admit", address_key(ADDRESSES[A])) == []
        assert coordinator.of("admit", address_key(ADDRESSES[OWN])) == []

    async def test_at_the_last_pause_the_run_takes_no_new_address(self, caplog: pytest.LogCaptureFixture) -> None:
        clock = Clock()
        coordinator = Guarded(clock)
        coordinator.met = {1.0}
        async with gateway(clock, fails(refused, frozenset()), coordinator=coordinator, guard=LIMITS) as gw:
            await gw.get(f"https://{A}/x")
            self.paused(clock, coordinator)
            with caplog.at_level(logging.INFO, logger="earthx"):
                for _ in range(2):
                    with pytest.raises(GuardClosed) as raised:
                        await gw.get(f"https://{B}/x")
            await gw.get(f"https://{A}/y")
        error = raised.value
        assert isinstance(error, AddressBusy) and isinstance(error, HostResting)
        assert (error.reason, error.host) == ("guard_closed", B)
        assert ADDRESSES[B] not in str(error)
        assert len(lines(caplog, "source guard closed for the run")) == 1
        assert lines(caplog, "gateway request")[-1].gateway_host == A
        assert coordinator.of("report", B) == []


class TestItsSetting:
    def test_the_limits_are_checked(self) -> None:
        for wrong in (
            {"failed_max": 0},
            {"failed_max": True},
            {"failed_max": 1001},
            {"failed_window_s": 0},
            {"failed_window_s": float("nan")},
            {"failed_pause_s": 86_401},
            {"pauses_per_run": 0},
            {"pauses_per_run": 2.5},
        ):
            values = {"failed_max": 20, "failed_window_s": 60, "failed_pause_s": 600, "pauses_per_run": 3, **wrong}
            with pytest.raises(ValueError, match=next(iter(wrong))):
                GuardLimits(**values)  # type: ignore[arg-type]

    def test_limits_without_a_coordinator_that_keeps_the_guard_are_refused(self) -> None:
        with pytest.raises(ValueError, match="coordinator"):
            Gateway(policy(), guard=LIMITS)
        with pytest.raises(ValueError, match="coordinator"):
            Gateway(policy(), coordinator=Recorder(), guard=LIMITS)

    def test_a_policy_guards_hosts_without_a_line_of_their_own(self) -> None:
        assert policy().guards(A)
        assert not policy().guards(OWN) and not policy().guards(f"eu.{OWN}")
        assert not policy(guard=False).guards(A)
        with pytest.raises(ValueError, match="guard"):
            policy(guard="yes")
