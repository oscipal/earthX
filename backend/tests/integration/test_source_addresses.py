"""T-C: Takt je Adresse against a real Postgres (docs/plans/querschnitt/takt-je-adresse.md §3.5, §5.1).

The address of grouped hosts is a key ``addr:<address>`` in the rows of migration 022, next to the hosts. These tests
show what a stand-in cannot: two gateways on two connections share the turn, the places and the breaker of the address;
the key lands in the table as it is; a line about the address names its hosts, never it. Every test has hosts and an
address of its own and deletes only their rows.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import AsyncIterator

import httpx
import psycopg
import pytest

from earthx.catalog.source_hosts import PostgresHostCoordinator
from earthx.gateway import AddressBusy, Gateway, HostResting, Policy, UpstreamError, UpstreamTimeout, address_key
from earthx.gateway.resolver import is_public

pytestmark = pytest.mark.anyio

#: A spacing long enough that a slow runner cannot move a wait out of its bounds, and short enough to be waited for.
LONG = 30.0
SLACK = 5.0


class Unique:
    """Three hosts and one public address of this test alone."""

    def __init__(self) -> None:
        tag = uuid.uuid4().hex
        self.hosts = [f"h{n}{tag[:12]}.example.org" for n in range(3)]
        self.address = f"2a00:1450:{tag[:4]}:{tag[4:8]}::{tag[8:12]}"
        assert is_public(self.address)
        self.key = address_key(self.address)

    def resolve(self, host: str, port: int) -> tuple[str, ...]:
        return (self.address,)


@pytest.fixture
async def unique(require_postgres_env: None) -> AsyncIterator[Unique]:
    made = Unique()
    try:
        yield made
    finally:
        async with await psycopg.AsyncConnection.connect(autocommit=True) as conn:
            for key in (*made.hosts, made.key):
                await conn.execute("DELETE FROM public.earthx_source_lease WHERE host = %s", (key,))
                await conn.execute("DELETE FROM public.earthx_source_host WHERE host = %s", (key,))


@pytest.fixture
async def conns(require_postgres_env: None) -> AsyncIterator[list[psycopg.AsyncConnection]]:
    opened = [await psycopg.AsyncConnection.connect(autocommit=True) for _ in range(2)]
    try:
        yield opened
    finally:
        for conn in opened:
            await conn.close()


def build(conn: psycopg.AsyncConnection, unique: Unique, answer, slept: list[float] | None = None, **limits) -> Gateway:
    async def sleep(seconds: float) -> None:
        if slept is not None:
            slept.append(seconds)

    policy = Policy(allowed_hosts=frozenset(unique.hosts), group_by_address=True, **limits)
    return Gateway(
        policy,
        transport=httpx.MockTransport(answer),
        resolve=unique.resolve,
        sleep=sleep,
        coordinator=PostgresHostCoordinator(conn),
    )


def ok(request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, json={})


async def _rows(conn: psycopg.AsyncConnection, key: str) -> tuple:
    cur = await conn.execute(
        "SELECT failures, paused_until IS NOT NULL FROM public.earthx_source_host WHERE host = %s", (key,)
    )
    row = await cur.fetchone()
    assert row is not None
    return row


async def test_two_instances_share_the_turn_of_an_address_across_their_hosts(conns, unique: Unique) -> None:
    slept: list[float] = []
    first = build(conns[0], unique, ok, min_interval_s=LONG)
    second = build(conns[1], unique, ok, slept, min_interval_s=LONG)
    async with first, second:
        await first.get(f"https://{unique.hosts[0]}/x")
        await second.get(f"https://{unique.hosts[1]}/x")
    assert len(slept) == 1 and LONG - SLACK < slept[0] <= LONG
    cur = await conns[0].execute("SELECT host FROM public.earthx_source_host WHERE host = %s", (unique.key,))
    assert await cur.fetchall() == [(unique.key,)]


async def test_a_place_of_the_address_held_by_one_instance_keeps_another_host_waiting(conns, unique: Unique) -> None:
    class WouldWait(Exception):
        pass

    async def poll(seconds: float) -> None:
        raise WouldWait

    other = PostgresHostCoordinator(conns[1], sleep=poll)
    async with PostgresHostCoordinator(conns[0]).place(unique.key, 1):
        with pytest.raises(WouldWait):
            async with other.place(unique.key, 1):
                pass
        async with other.place(unique.key, 2) as slot:
            assert slot == 2


async def test_timeouts_over_three_hosts_pause_the_address_and_every_host_on_it_ends_as_address_busy(
    conns, unique: Unique, caplog: pytest.LogCaptureFixture
) -> None:
    sent: list[str] = []

    def slow(request: httpx.Request) -> httpx.Response:
        sent.append(request.headers["host"])
        raise httpx.ReadTimeout("slow", request=request)

    caplog.set_level(logging.INFO)
    async with build(conns[0], unique, slow) as gateway:
        for host in unique.hosts:
            with pytest.raises(UpstreamTimeout):
                await gateway.get(f"https://{host}/x", retry=False)
        for host in unique.hosts:
            with pytest.raises(AddressBusy) as busy:
                await gateway.get(f"https://{host}/x", retry=False)
            assert busy.value.host == host
    assert sent == unique.hosts
    assert await _rows(conns[1], unique.key) == (3, True)
    assert [await _rows(conns[1], host) for host in unique.hosts] == [(1, False)] * 3
    paused = [record for record in caplog.records if record.getMessage() == "source address paused"]
    assert [(r.host, r.address_hosts) for r in paused] == [(unique.hosts[2], 3)]  # type: ignore[attr-defined]
    for record in caplog.records:
        assert unique.address not in str(record.__dict__) and unique.key not in str(record.__dict__)


async def test_three_500s_pause_their_host_and_not_the_address(conns, unique: Unique) -> None:
    broken, neighbour = unique.hosts[0], unique.hosts[1]
    sent: list[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        sent.append(request.headers["host"])
        return httpx.Response(500 if request.headers["host"] == broken else 200, json={})

    async with build(conns[0], unique, answer) as gateway:
        for _ in range(3):
            with pytest.raises(UpstreamError):
                await gateway.get(f"https://{broken}/x", retry=False)
        with pytest.raises(HostResting) as resting:
            await gateway.get(f"https://{broken}/x", retry=False)
        assert not isinstance(resting.value, AddressBusy)
        await gateway.get(f"https://{neighbour}/x")
    assert sent == [broken] * 3 + [neighbour]
    assert (await _rows(conns[1], broken))[1] is True
    assert await _rows(conns[1], unique.key) == (0, False)


async def test_a_host_paused_by_another_instance_while_its_request_waits_for_the_address_is_not_asked(
    conns, unique: Unique
) -> None:
    """Review QS-1a: the breaker of the host opens while the request sleeps for the address's turn."""
    host = unique.hosts[0]
    sent: list[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        sent.append(request.headers["host"])
        return httpx.Response(200, json={})

    other = PostgresHostCoordinator(conns[1])
    await other.reserve(unique.key, LONG, LONG)  # the address is booked for LONG seconds

    async def meanwhile(seconds: float) -> None:
        for _ in range(3):
            await other.report(host, failed=True)

    policy = Policy(allowed_hosts=frozenset(unique.hosts), group_by_address=True)
    gateway = Gateway(policy, transport=httpx.MockTransport(answer), resolve=unique.resolve, sleep=meanwhile,
                      coordinator=PostgresHostCoordinator(conns[0]))
    async with gateway:
        with pytest.raises(HostResting) as resting:
            await gateway.get(f"https://{host}/x")
    assert not isinstance(resting.value, AddressBusy) and sent == []


@pytest.mark.parametrize(
    "key", ["addr:not-an-address", "addr:2A00:1450::1", "addr:", "ADDR:93.184.216.34", "x:93.184.216.34"]
)
async def test_a_key_that_is_no_address_in_its_one_spelling_is_refused_before_the_database(conns, key: str) -> None:
    coordinator = PostgresHostCoordinator(conns[0])
    calls = [
        lambda: coordinator.reserve(key, 1.0, 60.0),
        lambda: coordinator.pause_left(key),
        lambda: coordinator.report(key, failed=True),
    ]
    for call in calls:
        with pytest.raises(ValueError, match="not the key of an address") as refused:
            await call()
        assert "93.184" not in str(refused.value) and "2A00" not in str(refused.value)
    with pytest.raises(ValueError, match="not the key of an address"):
        async with coordinator.place(key, 1):
            pass
