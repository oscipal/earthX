"""T-C: the guard against the pattern of a scan in Postgres (M6-30 §2.8, migration 053).

What the in-memory model of the gateway's tests cannot show: that two connections count into one window and open one
pause, that a run remembers the pauses it met and its addresses apart from other runs, and that the gateway of the
harvest holds a new address back while the guard pauses. Every test has keys and runs of its own: the guard's real key
``out:failed`` is shared by every instance and is not touched here.
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import AsyncIterator

import httpx
import psycopg
import pytest

from earthx.catalog import source_hosts
from earthx.catalog.source_hosts import PostgresHostCoordinator
from earthx.gateway import Gateway, GuardClosed, GuardLimits, Policy, UpstreamUnreachable, address_key, client

pytestmark = pytest.mark.anyio

COUNT = "SELECT counted, opened FROM public.earthx_source_count(%s, %s, %s, %s, %s)"
ADMIT = "SELECT admitted, wait_s, closed FROM public.earthx_source_admit(%s, %s, %s, %s)"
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
    """Hosts a test asked through the gateway, whose rows go with it."""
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
            await conn.execute("DELETE FROM public.earthx_source_event WHERE key = %s", (key,))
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
    async def test_a_new_address_is_admitted_once_and_then_known(self, conns, key: str, run: str) -> None:
        conn = conns[0]
        assert await _one(conn, ADMIT, (run, FIRST, key, 3)) == (True, 0.0, False)
        await _pause(conn, key, began_s_ago=1, left_s=600)
        assert await _one(conn, ADMIT, (run, FIRST, key, 3)) == (True, 0.0, False)
        admitted, wait_s, closed = await _one(conn, ADMIT, (run, SECOND, key, 3))
        assert (admitted, closed) == (False, False) and 590 < wait_s <= 600

    async def test_the_last_pause_a_run_meets_closes_it_and_no_other_run(self, conns, key: str, run: str) -> None:
        conn = conns[0]
        await _pause(conn, key, began_s_ago=900, left_s=-300)
        assert await _one(conn, ADMIT, (run, FIRST, key, 2)) == (True, 0.0, False)
        await _pause(conn, key, began_s_ago=1, left_s=600)
        for _ in range(3):
            assert (await _one(conn, ADMIT, (run, SECOND, key, 2)))[2] is False
        await _pause(conn, key, began_s_ago=0, left_s=600)
        assert await _one(conn, ADMIT, (run, SECOND, key, 2)) == (False, 0.0, True)
        assert await _one(conn, ADMIT, (run, FIRST, key, 2)) == (True, 0.0, False)
        other = await _one(conn, ADMIT, (f"{run}-b", THIRD, key, 2))
        assert other[:1] == (False,) and other[2] is False
        await _pause(conn, key, began_s_ago=1200, left_s=-600)
        assert await _one(conn, ADMIT, (run, THIRD, key, 2)) == (False, 0.0, True)

    async def test_rows_of_runs_older_than_three_days_go(self, conns, key: str, run: str) -> None:
        conn = conns[0]
        await conn.execute(
            "INSERT INTO public.earthx_source_run (run, entry, state, at)"
            " VALUES (%s, %s, 'seen', clock_timestamp() - interval '4 days')",
            (f"{run}-old", FIRST),
        )
        await _one(conn, ADMIT, (run, FIRST, key, 3))
        cur = await conn.execute("SELECT count(*) FROM public.earthx_source_run WHERE run = %s", (f"{run}-old",))
        assert await cur.fetchone() == (0,)


class TestTheCoordinator:
    @pytest.mark.parametrize("name", ["", "a b", "x" * 65, "läuft", "a/b", 7])
    async def test_a_run_has_a_plain_name(self, conns, name: object) -> None:
        with pytest.raises(ValueError, match="run"):
            PostgresHostCoordinator(conns[0], run=name)  # type: ignore[arg-type]

    async def test_it_counts_only_under_its_own_keys_and_admits_only_addresses(self, conns, run: str) -> None:
        coordinator = PostgresHostCoordinator(conns[0], run=run)
        with pytest.raises(ValueError, match="own keys"):
            await coordinator.count("out:other", window_s=60, most=20, pause_s=600)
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
        monkeypatch.setattr(source_hosts, "GUARD_KEYS", frozenset({key}))
        monkeypatch.setattr(client, "FAILED_CONNECTS_KEY", key)
        # Hosts of this test alone (their breakers are rows too), each failing one twice, below the breaker's three.
        down, up, late = (f"{name}-{run}.example.org" for name in ("down", "up", "late"))
        down2 = f"down2-{run}.example.org"
        hosts.extend([down, up, late, down2])
        addresses = {down: "93.184.216.34", up: "93.184.216.35", late: "93.184.216.36", down2: "93.184.216.37"}

        def handler(request: httpx.Request) -> httpx.Response:
            if request.headers["host"] in (down, down2):
                raise httpx.ConnectError("no route")
            return httpx.Response(200, json={})

        slept: list[float] = []

        async def sleep(seconds: float) -> None:
            slept.append(seconds)
            if len(slept) == 2:
                await conns[1].execute(
                    "UPDATE public.earthx_source_host SET paused_until = clock_timestamp() WHERE host = %s", (key,)
                )

        policy = Policy(allowed_hosts=frozenset({"example.org"}), guard=True)
        limits = GuardLimits(failed_max=1, failed_window_s=60, failed_pause_s=600, pauses_per_run=2)
        async with Gateway(
            policy,
            transport=httpx.MockTransport(handler),
            resolve=lambda host, port: (addresses[host],),
            sleep=sleep,
            coordinator=PostgresHostCoordinator(conns[0], run=run),
            guard=limits,
            halt=lambda: False,
        ) as gateway:
            for _ in range(2):
                with pytest.raises(UpstreamUnreachable):
                    await gateway.get(f"https://{down}/x", retry=False)
            await gateway.get(f"https://{up}/x")
            assert len(slept) == 2 and all(0 < seconds <= 5 for seconds in slept)
            for _ in range(2):
                with pytest.raises(UpstreamUnreachable):
                    await gateway.get(f"https://{down2}/x", retry=False)
            with pytest.raises(GuardClosed):
                await gateway.get(f"https://{late}/x")
            await gateway.get(f"https://{up}/y")
