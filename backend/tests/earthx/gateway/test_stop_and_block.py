"""The immediate stop and the blocked hosts of the gateway (M6-31, docs/plans/m6/m6-31-sofortstopp-sperre.md §2).

A blocked host is refused on sight, before its name is resolved, on every hop and for robots.txt too; it is a resting
host for callers, never a failure of it. The stop ends a request before its next attempt, hop or chunk with
:class:`SourcesStopped`, a ``BaseException`` that ``except Exception`` lets pass, and without a report to the breakers.
"""

from __future__ import annotations

import contextlib
import dataclasses
from collections.abc import AsyncIterator, Callable
from pathlib import Path

import httpx
import pytest

from earthx.gateway import (
    BLOCKED_HOSTS_ENV,
    GatewayError,
    HostBlocked,
    HostResting,
    Policy,
    SourcesStopped,
    blocked_hosts_from_env,
    check_url,
    inspect_url,
)
from earthx.gateway.client import Gateway
from earthx.gateway.policy import _blocked_hosts_in

HOST = "data.example.com"
BLOCKED = "bad.example.org"
URL = f"https://{HOST}/files/layer.gpkg"

pytestmark = pytest.mark.anyio


def public(host: str, port: int) -> tuple[str, ...]:
    return ("93.184.216.34",)


def policy(**changes: object) -> Policy:
    values: dict[str, object] = {
        "allowed_hosts": frozenset({HOST, "example.org"}), "blocked_hosts": frozenset({BLOCKED})
    }
    values.update(changes)
    return Policy(**values)  # type: ignore[arg-type]


class Breakers:
    """A coordinator that only records what the gateway reports."""

    def __init__(self) -> None:
        self.reports: list[tuple[str, bool]] = []

    async def reserve(self, host: str, interval_s: float, max_wait_s: float) -> float:
        return 0.0

    async def pause_left(self, host: str) -> float:
        return 0.0

    def place(self, host: str, cap: int) -> contextlib.AbstractAsyncContextManager[object]:
        return contextlib.nullcontext()  # type: ignore[return-value]

    async def report(self, host: str, *, failed: bool, **_: object) -> None:
        self.reports.append((host, failed))


class Switch:
    """The stop, set after ``after`` questions (never with ``None``); counts how often it was asked."""

    def __init__(self, after: int | None = 0) -> None:
        self.after = after
        self.asked = 0

    def __call__(self) -> bool:
        self.asked += 1
        return self.after is not None and self.asked > self.after


class Clock:
    def __init__(self, step: float = 0.0) -> None:
        self.now = 0.0
        self.step = step

    def __call__(self) -> float:
        self.now += self.step
        return self.now


def build(
    handler: Callable[[httpx.Request], httpx.Response],
    *,
    halt: Callable[[], bool] | None = None,
    breakers: Breakers | None = None,
    clock: Clock | None = None,
    resolve: Callable[[str, int], tuple[str, ...]] = public,
    the_policy: Policy | None = None,
) -> Gateway:
    async def sleep(seconds: float) -> None:
        return None

    return Gateway(
        the_policy or policy(), transport=httpx.MockTransport(handler), resolve=resolve, sleep=sleep,
        clock=clock or Clock(), coordinator=breakers, halt=halt,
    )


def replies(*responses: httpx.Response) -> tuple[Callable[[httpx.Request], httpx.Response], list[str]]:
    seen: list[str] = []
    queue = list(responses)

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(f"{request.headers['host']}{request.url.path}")
        return queue.pop(0) if len(queue) > 1 else queue[0]

    return handler, seen


def chunks(count: int) -> AsyncIterator[bytes]:
    async def body() -> AsyncIterator[bytes]:
        for _ in range(count):
            yield b"x" * 100

    return body()


# --- blocked hosts ---------------------------------------------------------------------------------------------------


def test_a_blocked_host_and_its_subdomains_are_blocked_and_nothing_else() -> None:
    checked = policy(blocked_hosts=frozenset({"Bad.Example.ORG."}))
    assert checked.blocked_hosts == frozenset({BLOCKED})
    assert checked.blocks_host(BLOCKED) and checked.blocks_host(f"tiles.{BLOCKED}")
    assert not checked.blocks_host("example.org")
    assert not checked.blocks_host(f"not{BLOCKED}")


def test_a_string_is_no_list_of_hosts() -> None:
    with pytest.raises(ValueError):
        policy(blocked_hosts=BLOCKED)


@pytest.mark.parametrize("url", [f"https://{BLOCKED}/a", f"https://tiles.{BLOCKED}/1/2/3.png", f"https://{BLOCKED}:443/"])
def test_the_allowlist_does_not_lift_a_block(url: str) -> None:
    checked = policy()
    assert checked.allows_host(BLOCKED)
    with pytest.raises(HostBlocked) as raised:
        inspect_url(url, checked)
    assert isinstance(raised.value, HostResting)
    assert raised.value.reason == "host_blocked"


def test_check_url_refuses_a_blocked_host_before_the_resolver() -> None:
    calls: list[str] = []

    def resolve(host: str, port: int) -> tuple[str, ...]:
        calls.append(host)
        return public(host, port)

    with pytest.raises(HostBlocked):
        check_url(f"https://{BLOCKED}/cog.tif", policy(), resolve=resolve)
    assert calls == []


def test_a_policy_built_from_another_keeps_its_blocked_hosts() -> None:
    changed = dataclasses.replace(policy(), max_redirects=1)
    assert changed.blocks_host(BLOCKED)


async def test_the_gateway_never_resolves_or_connects_to_a_blocked_host() -> None:
    calls: list[str] = []

    def resolve(host: str, port: int) -> tuple[str, ...]:
        calls.append(host)
        return public(host, port)

    handler, seen = replies(httpx.Response(200, content=b"ok"))
    breakers = Breakers()
    async with build(handler, resolve=resolve, breakers=breakers) as gateway:
        with pytest.raises(HostBlocked):
            await gateway.get(f"https://{BLOCKED}/a")
    assert (calls, seen, breakers.reports) == ([], [], [])


async def test_a_redirect_to_a_blocked_host_is_not_followed() -> None:
    handler, seen = replies(httpx.Response(302, headers={"location": f"https://{BLOCKED}/moved"}))
    async with build(handler) as gateway:
        with pytest.raises(HostBlocked):
            await gateway.get(URL)
    assert seen == [f"{HOST}/files/layer.gpkg"]


async def test_a_robots_txt_redirected_to_a_blocked_host_rests_the_host() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(f"{request.headers['host']}{request.url.path}")
        return httpx.Response(302, headers={"location": f"https://{BLOCKED}/robots.txt"})

    seen: list[str] = []
    async with build(handler, the_policy=policy(obey_robots=True)) as gateway:
        with pytest.raises(HostResting) as raised:
            await gateway.get(URL)
    assert not isinstance(raised.value, HostBlocked)
    assert seen == [f"{HOST}/robots.txt"]


def _write(path: Path, text: str) -> str:
    path.write_text(text, encoding="utf-8")
    _blocked_hosts_in.cache_clear()
    return str(path)


def test_the_hosts_come_from_the_file_the_variable_names(tmp_path: Path) -> None:
    file = _write(
        tmp_path / "hosts.yaml",
        "hosts: {}\nblocked:\n  Bad.Example.org:\n    reason: misbehaving\n    blocked_on: '2026-12-16'\n",
    )
    assert blocked_hosts_from_env({BLOCKED_HOSTS_ENV: file}) == frozenset({BLOCKED})
    assert blocked_hosts_from_env({}) == frozenset()
    assert blocked_hosts_from_env({BLOCKED_HOSTS_ENV: "  "}) == frozenset()


@pytest.mark.parametrize("text", ["hosts: {}\n", "hosts: {}\nblocked:\n", "hosts: {}\nblocked: {}\n"])
def test_no_blocked_hosts_in_the_file_block_nothing(tmp_path: Path, text: str) -> None:
    assert blocked_hosts_from_env({BLOCKED_HOSTS_ENV: _write(tmp_path / "hosts.yaml", text)}) == frozenset()


@pytest.mark.parametrize(
    "text",
    ["blocked: [bad.example.org]\n", "blocked: {'https://bad.example.org/': {}}\n", "blocked: {1: {}}\n", "{{{\n"],
    ids=["list", "url", "number", "no-yaml"],
)
def test_a_bad_file_stops_the_process_naming_the_variable_only(tmp_path: Path, text: str) -> None:
    file = _write(tmp_path / "hosts.yaml", text)
    with pytest.raises(ValueError) as raised:
        blocked_hosts_from_env({BLOCKED_HOSTS_ENV: file})
    assert BLOCKED_HOSTS_ENV in str(raised.value)
    assert str(tmp_path) not in str(raised.value)


def test_a_missing_file_stops_the_process(tmp_path: Path) -> None:
    _blocked_hosts_in.cache_clear()
    with pytest.raises(ValueError):
        blocked_hosts_from_env({BLOCKED_HOSTS_ENV: str(tmp_path / "missing.yaml")})


def test_a_policy_without_blocked_hosts_reads_the_environment(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    file = _write(tmp_path / "hosts.yaml", "blocked:\n  bad.example.org: {reason: other, blocked_on: '2026-12-16'}\n")
    monkeypatch.setenv(BLOCKED_HOSTS_ENV, file)
    assert Policy(allowed_hosts=frozenset({HOST})).blocks_host(BLOCKED)


# --- the immediate stop -----------------------------------------------------------------------------------------------


def test_the_stop_is_no_error_of_the_gateway_and_passes_except_exception() -> None:
    assert not issubclass(SourcesStopped, Exception)
    assert not issubclass(SourcesStopped, GatewayError)
    with pytest.raises(SourcesStopped):
        try:
            raise SourcesStopped
        except Exception:  # noqa: BLE001 - what callers in discovery do
            pytest.fail("the stop was caught as an error")


async def test_a_set_stop_sends_nothing_and_reports_nothing() -> None:
    handler, seen = replies(httpx.Response(200, content=b"ok"))
    breakers = Breakers()
    async with build(handler, halt=Switch(after=0), breakers=breakers) as gateway:
        with pytest.raises(SourcesStopped):
            await gateway.get(URL)
    assert (seen, breakers.reports) == ([], [])


async def test_without_a_stop_and_with_a_lifted_one_the_request_goes_out() -> None:
    handler, seen = replies(httpx.Response(200, content=b"ok"))
    async with build(handler, halt=Switch(after=None)) as gateway:
        assert (await gateway.get(URL)).content == b"ok"
    async with build(handler) as gateway:
        assert (await gateway.get(URL)).content == b"ok"
    assert len(seen) == 2


async def test_a_stop_that_cannot_be_asked_counts_as_set() -> None:
    def broken() -> bool:
        raise OSError("the folder is gone")

    handler, seen = replies(httpx.Response(200, content=b"ok"))
    async with build(handler, halt=broken) as gateway:
        with pytest.raises(SourcesStopped):
            await gateway.get(URL)
    assert seen == []


async def test_a_stop_set_before_a_retry_ends_the_request_without_a_retry() -> None:
    """The first attempt answers 503 and counts for the breaker; the retry finds the stop and is never sent."""
    handler, seen = replies(httpx.Response(503, content=b"busy"), httpx.Response(200, content=b"ok"))
    breakers = Breakers()
    switch = Switch(after=2)  # the hop and the first attempt pass, the second attempt does not
    async with build(handler, halt=switch, breakers=breakers) as gateway:
        with pytest.raises(SourcesStopped):
            await gateway.get(URL)
    assert seen == [f"{HOST}/files/layer.gpkg"]
    assert breakers.reports == [(HOST, True)]


async def test_a_stop_set_before_the_next_hop_does_not_follow_the_redirect() -> None:
    handler, seen = replies(
        httpx.Response(302, headers={"location": f"https://{HOST}/elsewhere"}), httpx.Response(200, content=b"ok")
    )
    async with build(handler, halt=Switch(after=2)) as gateway:
        with pytest.raises(SourcesStopped):
            await gateway.get(URL)
    assert seen == [f"{HOST}/files/layer.gpkg"]


@pytest.mark.parametrize("way", ["get", "download"])
async def test_a_stop_set_while_a_body_is_read_ends_it_without_a_retry_or_a_report(way: str, tmp_path: Path) -> None:
    handler, seen = replies(httpx.Response(200, content=chunks(20)))
    breakers = Breakers()
    target = tmp_path / "layer.gpkg"
    async with build(handler, halt=Switch(after=3), breakers=breakers, clock=Clock(step=0.6)) as gateway:
        with pytest.raises(SourcesStopped):
            if way == "get":
                await gateway.get(URL)
            else:
                await gateway.download(URL, target, max_bytes=100_000)
    assert len(seen) == 1
    assert breakers.reports == []
    assert not target.exists()


async def test_while_a_body_is_read_the_stop_is_asked_at_most_once_a_second() -> None:
    handler, _ = replies(httpx.Response(200, content=chunks(50)))
    switch = Switch(after=None)
    async with build(handler, halt=switch, clock=Clock(step=0.0)) as gateway:
        assert len((await gateway.get(URL)).content) == 5000
    assert switch.asked == 2  # the hop and the attempt; while the body is read, the clock never moves on
