"""T-C: the guard against the pattern of a scan in Postgres (M6-30 §2.8, migrations 053 and 054).

What the in-memory model of the gateway's tests cannot show: that two connections count into one window and open one
pause, that a run remembers the pauses it met and its addresses, reached or resting, apart from other runs, and that the
gateway of the harvest holds a new address back while the guard pauses. Every test has keys and runs of its own: the
guard's real keys ``out:failed`` and ``out:new`` are shared by every instance and are not touched here.
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import AsyncIterator

import httpx
import psycopg
import pytest

from earthx.catalog import source_hosts
from earthx.catalog.source_hosts import PostgresHostCoordinator, run_pauses
from earthx.gateway import (
    Gateway,
    GuardClosed,
    GuardLimits,
    HostResting,
    NetResting,
    Policy,
    UpstreamUnreachable,
    address_key,
    client,
    net_key,
)

pytestmark = pytest.mark.anyio

COUNT = "SELECT counted, opened FROM public.earthx_source_count(%s, %s, %s, %s, %s)"
ADMIT = "SELECT state, wait_s FROM public.earthx_source_admit(%s, %s, %s, %s)"
MARK = "SELECT public.earthx_source_mark(%s, %s, %s)"
FIRST = address_key("93.184.216.34")
SECOND = address_key("93.184.216.35")
THIRD = address_key("93.184.216.36")


@pytest.fixture
def key() -> str:
    return f"out:t{uuid.uuid4().hex[:12]}"


@pytest.fixture
def run() -> str:
    return f"test-{uuid.uuid4().hex[:12]}"


async def _connect() -> psycopg.AsyncConnection:
    try:
        return await psycopg.AsyncConnection.connect(autocommit=True)
    except psycopg.OperationalError as error:
        pytest.fail(f"Postgres is configured but not reachable: {error}", pytrace=False)


@pytest.fixture
def hosts() -> list[str]:
    """Hosts and keys of networks a test asked through the gateway, whose rows go with it."""
    return []


@pytest.fixture
async def conns(
    require_postgres_env: None, key: str, run: str, hosts: list[str]
) -> AsyncIterator[list[psycopg.AsyncConnection]]:
    opened = [await _connect(), await _connect()]
    try:
        yield opened
    finally:
        for conn in opened:
            if not conn.closed:
                await conn.close()
        async with await _connect() as conn:
            await conn.execute("DELETE FROM public.earthx_source_event WHERE key = ANY(%s)", ([key, *hosts],))
            await conn.execute("DELETE FROM public.earthx_source_host WHERE host = ANY(%s)", ([key, *hosts],))
            await conn.execute("DELETE FROM public.earthx_source_lease WHERE host = ANY(%s)", (hosts,))
            await conn.execute("DELETE FROM public.earthx_source_run WHERE run LIKE %s", (f"{run}%",))


async def _one(conn: psycopg.AsyncConnection, sql: str, params: tuple) -> tuple:
    cur = await conn.execute(sql, params)
    row = await cur.fetchone()
    assert row is not None
    return row


async def _pause(conn: psycopg.AsyncConnection, key: str, *, began_s_ago: float, left_s: float) -> None:
    await conn.execute(
        "INSERT INTO public.earthx_source_host (host, next_start, paused_at, paused_until)"
        " VALUES (%s, clock_timestamp(), clock_timestamp() - make_interval(secs => %s),"
        " clock_timestamp() + make_interval(secs => %s))"
        " ON CONFLICT (host) DO UPDATE SET paused_at = EXCLUDED.paused_at, paused_until = EXCLUDED.paused_until",
        (key, began_s_ago, left_s),
    )


class TestTheWindow:
    async def test_past_the_limit_one_pause_opens_and_the_window_starts_afresh(self, conns, key: str) -> None:
        conn = conns[0]
        results = [await _one(conn, COUNT, (key, None, 60.0, 2, 600.0)) for _ in range(3)]
        assert results == [(1, False), (2, False), (3, True)]
        (left,) = await _one(conn, "SELECT public.earthx_source_pause_left(%s)", (key,))
        assert 590 < left <= 600
        # During the pause more failures neither open a second pause nor lengthen this one.
        assert [await _one(conn, COUNT, (key, None, 60.0, 2, 600.0)) for _ in range(3)] == [
            (1, False),
            (2, False),
            (3, False),
        ]
        (still,) = await _one(conn, "SELECT public.earthx_source_pause_left(%s)", (key,))
        assert still <= left

    async def test_events_older_than_the_window_are_forgotten(self, conns, key: str) -> None:
        conn = conns[0]
        for _ in range(2):
            await _one(conn, COUNT, (key, None, 60.0, 2, 600.0))
        await conn.execute(
            "UPDATE public.earthx_source_event SET at = at - interval '61 seconds' WHERE key = %s", (key,)
        )
        assert await _one(conn, COUNT, (key, None, 60.0, 2, 600.0)) == (1, False)

    async def test_with_a_member_each_counts_once(self, conns, key: str) -> None:
        conn = conns[0]
        counts = [await _one(conn, COUNT, (key, member, 600.0, 2, 3600.0)) for member in ("a", "a", "b", "b", "c")]
        assert counts == [(1, False), (1, False), (2, False), (2, False), (3, True)]

    async def test_two_instances_counting_at_once_open_one_pause(self, conns, key: str) -> None:
        results = await asyncio.gather(*(_one(conns[i % 2], COUNT, (key, None, 60.0, 3, 600.0)) for i in range(8)))
        # The fourth opens the pause and starts the window afresh; during the pause the next four open none.
        assert sorted(counted for counted, _ in results) == [1, 1, 2, 2, 3, 3, 4, 4]
        assert sum(opened for _, opened in results) == 1


class TestTheRun:
    async def test_a_new_address_stays_new_until_it_is_marked_and_is_then_known(
        self, conns, key: str, run: str
    ) -> None:
        conn = conns[0]
        for _ in range(2):
            assert await _one(conn, ADMIT, (run, FIRST, key, 3)) == ("new", 0.0)
        await conn.execute(MARK, (run, FIRST, False))
        await _pause(conn, key, began_s_ago=1, left_s=600)
        assert await _one(conn, ADMIT, (run, FIRST, key, 3)) == ("known", 0.0)
        state, wait_s = await _one(conn, ADMIT, (run, SECOND, key, 3))
        assert state == "wait" and 590 < wait_s <= 600

    async def test_an_address_that_rests_rests_for_its_run_alone(self, conns, key: str, run: str) -> None:
        conn = conns[0]
        await conn.execute(MARK, (run, FIRST, False))
        await conn.execute(MARK, (run, FIRST, True))
        await conn.execute(MARK, (run, FIRST, False))
        await conn.execute(MARK, (run, SECOND, True))
        assert await _one(conn, ADMIT, (run, FIRST, key, 3)) == ("resting", 0.0)
        assert await _one(conn, ADMIT, (run, SECOND, key, 3)) == ("resting", 0.0)
        assert await _one(conn, ADMIT, (f"{run}-b", FIRST, key, 3)) == ("new", 0.0)

    async def test_the_last_pause_a_run_meets_closes_it_and_no_other_run(self, conns, key: str, run: str) -> None:
        conn = conns[0]
        await _pause(conn, key, began_s_ago=900, left_s=-300)
        assert await _one(conn, ADMIT, (run, FIRST, key, 2)) == ("new", 0.0)
        await conn.execute(MARK, (run, FIRST, False))
        await _pause(conn, key, began_s_ago=1, left_s=600)
        for _ in range(3):
            assert (await _one(conn, ADMIT, (run, SECOND, key, 2)))[0] == "wait"
        await _pause(conn, key, began_s_ago=0, left_s=600)
        assert await _one(conn, ADMIT, (run, SECOND, key, 2)) == ("closed", 0.0)
        assert await _one(conn, ADMIT, (run, FIRST, key, 2)) == ("known", 0.0)
        assert (await _one(conn, ADMIT, (f"{run}-b", THIRD, key, 2)))[0] == "wait"
        await _pause(conn, key, began_s_ago=1200, left_s=-600)
        assert await _one(conn, ADMIT, (run, THIRD, key, 2)) == ("closed", 0.0)
        with psycopg.connect(autocommit=True) as sync:
            assert (run_pauses(sync, run), run_pauses(sync, f"{run}-b"), run_pauses(sync, f"{run}-c")) == (2, 1, 0)
            with pytest.raises(ValueError, match="run"):
                run_pauses(sync, "a b")

    async def test_rows_of_runs_older_than_three_days_go(self, conns, key: str, run: str) -> None:
        conn = conns[0]
        await conn.execute(
            "INSERT INTO public.earthx_source_run (run, entry, state, at)"
            " VALUES (%s, %s, 'seen', clock_timestamp() - interval '4 days')",
            (f"{run}-old", FIRST),
        )
        await conn.execute(MARK, (run, FIRST, False))
        cur = await conn.execute("SELECT count(*) FROM public.earthx_source_run WHERE run = %s", (f"{run}-old",))
        assert await cur.fetchone() == (0,)


class TestTheCoordinator:
    @pytest.mark.parametrize("name", ["", "a b", "x" * 65, "läuft", "a/b", 7])
    async def test_a_run_has_a_plain_name(self, conns, name: object) -> None:
        with pytest.raises(ValueError, match="run"):
            PostgresHostCoordinator(conns[0], run=name)  # type: ignore[arg-type]

    async def test_it_counts_only_under_its_own_keys_and_admits_only_addresses(self, conns, run: str) -> None:
        coordinator = PostgresHostCoordinator(conns[0], run=run)
        for wrong in ("out:other", "net:93.184.216.34/24", "www.example.org", FIRST):
            with pytest.raises(ValueError, match="own keys"):
                await coordinator.count(wrong, window_s=60, most=20, pause_s=600)
        with pytest.raises(ValueError) as raised:
            await coordinator.count(net_key("93.184.216.34"), window_s=60, most=2, pause_s=60, member="addr:secret-value")
        assert "secret-value" not in str(raised.value)
        with pytest.raises(ValueError) as raised:
            await coordinator.mark("addr:secret-value", resting=True)
        assert "secret-value" not in str(raised.value)
        with pytest.raises(ValueError, match="guard"):
            await coordinator.admit(FIRST, guard="out:other", pauses=3)
        with pytest.raises(ValueError) as raised:
            await coordinator.admit("addr:secret-value", guard="out:failed", pauses=3)
        assert "secret-value" not in str(raised.value)
        with pytest.raises(ValueError, match="pauses"):
            await coordinator.admit(FIRST, guard="out:failed", pauses=0)

    async def test_the_gateway_of_the_harvest_holds_a_new_address_until_the_guard_closes(
        self, conns, key: str, run: str, hosts: list[str], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        new = f"{key}n"
        monkeypatch.setattr(source_hosts, "GUARD_KEYS", frozenset({key, new}))
        monkeypatch.setattr(client, "FAILED_CONNECTS_KEY", key)
        monkeypatch.setattr(client, "NEW_ADDRESSES_KEY", new)
        # Hosts of this test alone, each in a network of its own; every failing one fails once and then rests (V3).
        names = ("down", "down2", "up", "down3", "down4", "late")
        down, down2, up, down3, down4, late = (f"{name}-{run}.example.org" for name in names)
        addresses = {f"{name}-{run}.example.org": f"93.184.{200 + i}.34" for i, name in enumerate(names)}
        hosts.extend([*addresses, new, *(net_key(address) for address in addresses.values())])
        failing = {down, down2, down3, down4}

        def handler(request: httpx.Request) -> httpx.Response:
            if request.headers["host"] in failing:
                raise httpx.ConnectError("no route")
            return httpx.Response(200, json={})

        waits: list[float] = []

        async def sleep(seconds: float) -> None:
            # Only the waits for the pause of the guard (steps of up to 5 s), not the short turns of V4 and V5.
            if seconds > 1:
                waits.append(seconds)
                if len(waits) == 2:
                    await conns[1].execute(
                        "UPDATE public.earthx_source_host SET paused_until = clock_timestamp() WHERE host = %s", (key,)
                    )

        policy = Policy(allowed_hosts=frozenset({"example.org"}), guard=True)
        limits = GuardLimits(
            failed_max=1, failed_window_s=60, failed_pause_s=600, pauses_per_run=2, new_per_minute=600,
            new_max_wait_s=600, net_new_per_minute=600, net_max_wait_s=600, net_dead=3, net_dead_window_s=600,
            net_rest_s=3600,
        )
        async with Gateway(
            policy,
            transport=httpx.MockTransport(handler),
            resolve=lambda host, port: (addresses[host],),
            sleep=sleep,
            coordinator=PostgresHostCoordinator(conns[0], run=run),
            guard=limits,
            halt=lambda: False,
        ) as gateway:
            for host in (down, down2):
                with pytest.raises(UpstreamUnreachable):
                    await gateway.get(f"https://{host}/x")
            with pytest.raises(HostResting):
                await gateway.get(f"https://{down}/y")
            await gateway.get(f"https://{up}/x")
            assert len(waits) == 2 and all(1 < seconds <= 5 for seconds in waits)
            for host in (down3, down4):
                with pytest.raises(UpstreamUnreachable):
                    await gateway.get(f"https://{host}/x")
            with pytest.raises(GuardClosed):
                await gateway.get(f"https://{late}/x")
            await gateway.get(f"https://{up}/y")
        cur = await conns[0].execute(
            "SELECT entry, state FROM public.earthx_source_run WHERE run = %s AND state <> 'pause' ORDER BY entry", (run,)
        )
        states = dict(await cur.fetchall())
        assert states == {
            address_key(addresses[host]): "seen" if host == up else "resting" for host in (down, down2, up, down3, down4)
        }

    async def test_three_dead_addresses_of_a_network_let_it_rest_for_every_gateway_of_the_run(
        self, conns, key: str, run: str, hosts: list[str], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        new = f"{key}n"
        monkeypatch.setattr(source_hosts, "GUARD_KEYS", frozenset({key, new}))
        monkeypatch.setattr(client, "FAILED_CONNECTS_KEY", key)
        monkeypatch.setattr(client, "NEW_ADDRESSES_KEY", new)
        names = [f"h{i}-{run}.example.org" for i in range(5)]
        addresses = {host: f"93.184.199.{10 + i}" for i, host in enumerate(names)}
        hosts.extend([*names, new, net_key("93.184.199.10")])
        await conns[0].execute(
            "DELETE FROM public.earthx_source_event WHERE key = %s", (net_key("93.184.199.10"),)
        )

        def handler(request: httpx.Request) -> httpx.Response:
            if request.headers["host"] in names[1:4]:
                raise httpx.ConnectError("no route")
            return httpx.Response(200, json={})

        async def sleep(seconds: float) -> None:
            return None

        limits = GuardLimits(
            failed_max=100, failed_window_s=60, failed_pause_s=600, pauses_per_run=2, new_per_minute=600,
            new_max_wait_s=600, net_new_per_minute=600, net_max_wait_s=600, net_dead=3, net_dead_window_s=600,
            net_rest_s=3600,
        )

        def open_gateway(conn: psycopg.AsyncConnection) -> Gateway:
            return Gateway(
                Policy(allowed_hosts=frozenset({"example.org"}), guard=True),
                transport=httpx.MockTransport(handler),
                resolve=lambda host, port: (addresses[host],),
                sleep=sleep,
                coordinator=PostgresHostCoordinator(conn, run=run),
                guard=limits,
                halt=lambda: False,
            )

        async with open_gateway(conns[0]) as first:
            await first.get(f"https://{names[0]}/x")
            for host in names[1:4]:
                with pytest.raises(UpstreamUnreachable):
                    await first.get(f"https://{host}/x")
        async with open_gateway(conns[1]) as second:
            with pytest.raises(NetResting):
                await second.get(f"https://{names[4]}/x")
            await second.get(f"https://{names[0]}/y")
        (left,) = await _one(conns[0], "SELECT public.earthx_source_pause_left(%s)", (net_key("93.184.199.10"),))
        assert 3590 < left <= 3600
