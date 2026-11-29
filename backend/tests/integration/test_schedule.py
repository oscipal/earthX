"""T-C: passes of the schedule against a real Postgres (M5-24 plan §3.5, §3.9).

The health check and ``materialize`` are replaced by doubles that record their calls: what is tested here is what a pass
runs, what it writes into ``earthx_schedule_run`` and that the lock keeps a second pass out. Nothing goes out.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import psycopg
import pytest

from earthx.catalog.registry import DatasetConfig
from earthx.catalog.schedule_runs import finish, last_runs, start
from earthx.catalog.schema import apply_migrations
from earthx.discovery import schedule
from earthx.discovery.schedule import HEALTH, SCHEDULE_LOCK_KEY, materialize_every, run_due
from tests.catalog.entries import REGISTRY

pytestmark = pytest.mark.anyio

NOW = datetime(2026, 11, 28, 6, 15, tzinfo=UTC)
SCHEDULED = sorted(config.dataset_id for config in REGISTRY if materialize_every(config) is not None)


class Doubles:
    def __init__(self, failing: frozenset[str] = frozenset()) -> None:
        self.calls: list[str] = []
        self.failing = failing

    async def check(self) -> str:
        self.calls.append(HEALTH)
        return "health: 9 checked, 9 passed, 0 failed, 0 skipped"

    async def materialize(self, config: DatasetConfig) -> str:
        self.calls.append(config.dataset_id)
        if config.dataset_id in self.failing:
            raise RuntimeError("the source changed its listing")
        return f"{config.dataset_id}: unchanged"


@pytest.fixture
def db(conn: psycopg.Connection) -> psycopg.Connection:
    apply_migrations(conn)
    conn.execute("DELETE FROM public.earthx_schedule_run")
    return conn


async def _pass(db: psycopg.Connection, doubles: Doubles, now: datetime = NOW) -> list[schedule.TaskOutcome]:
    return await run_due(db, REGISTRY, now=now, check=doubles.check, materialize=doubles.materialize, clock=lambda: now)


async def test_the_first_pass_runs_everything_due_and_writes_each_task(db):
    doubles = Doubles()
    outcomes = await _pass(db, doubles)
    assert doubles.calls == [HEALTH, *SCHEDULED]
    assert all(outcome.ok for outcome in outcomes)
    runs = last_runs(db)
    assert set(runs) == {HEALTH, *(f"materialize:{dataset_id}" for dataset_id in SCHEDULED)}
    assert {(run.started_at, run.outcome) for run in runs.values()} == {(NOW, "ok")}


async def test_a_second_pass_the_same_day_runs_nothing(db):
    await _pass(db, Doubles())
    doubles = Doubles()
    assert await _pass(db, doubles, NOW + timedelta(hours=5)) == []
    assert doubles.calls == []


async def test_the_next_day_only_the_health_check_and_the_daily_entries_run(db):
    await _pass(db, Doubles())
    doubles = Doubles()
    await _pass(db, doubles, NOW + timedelta(days=1))
    assert doubles.calls == [HEALTH, "meteoswiss-daily-1km", "meteoswiss-daily-precip-1km"]


async def test_a_failing_task_is_recorded_and_the_others_still_run(db):
    doubles = Doubles(failing=frozenset({"swissalti3d"}))
    outcomes = await _pass(db, doubles)
    assert doubles.calls == [HEALTH, *SCHEDULED]
    failed = [outcome for outcome in outcomes if not outcome.ok]
    assert [(o.task, o.text) for o in failed] == [
        ("materialize:swissalti3d", "failed: RuntimeError: the source changed its listing")
    ]
    assert last_runs(db)["materialize:swissalti3d"].outcome == "failed"
    retry = Doubles()
    await _pass(db, retry, NOW + timedelta(days=7))
    assert "swissalti3d" in retry.calls and "bev-als-dgm" not in retry.calls


async def test_a_start_without_an_end_counts_as_failed(db):
    start(db, "materialize:bev-als-dgm", NOW - timedelta(days=10))
    assert last_runs(db)["materialize:bev-als-dgm"].outcome is None
    doubles = Doubles()
    await _pass(db, doubles)
    assert "bev-als-dgm" in doubles.calls


def test_the_table_refuses_an_unknown_task_and_an_end_without_an_outcome(db):
    with pytest.raises(psycopg.errors.CheckViolation), db.transaction():
        start(db, "harvest:govdata", NOW)
    with pytest.raises(psycopg.errors.CheckViolation), db.transaction():
        db.execute(
            "INSERT INTO public.earthx_schedule_run (task, started_at, finished_at) VALUES ('health', now(), now())"
        )
    start(db, HEALTH, NOW)
    finish(db, HEALTH, NOW + timedelta(minutes=1), ok=True)
    assert last_runs(db)[HEALTH].outcome == "ok"


@pytest.fixture
def committed(require_postgres_env: None) -> Iterator[None]:
    """``tick`` opens its own connection in autocommit: what it writes is committed and deleted again here."""
    with psycopg.connect(autocommit=True) as conn:
        apply_migrations(conn)
        conn.execute("DELETE FROM public.earthx_schedule_run")
    try:
        yield
    finally:
        with psycopg.connect(autocommit=True) as conn:
            conn.execute("DELETE FROM public.earthx_schedule_run")


async def test_a_tick_runs_over_the_registry_and_keeps_out_a_second_one(committed):
    doubles = Doubles()
    with psycopg.connect(autocommit=True) as holder:
        holder.execute("SELECT pg_advisory_lock(%s)", (SCHEDULE_LOCK_KEY,))
        assert await schedule.tick(now=NOW, check=doubles.check, materialize=doubles.materialize) is None
        holder.execute("SELECT pg_advisory_unlock(%s)", (SCHEDULE_LOCK_KEY,))
    assert doubles.calls == []
    outcomes = await schedule.tick(now=NOW, check=doubles.check, materialize=doubles.materialize)
    assert outcomes and outcomes[0].task == HEALTH and doubles.calls[0] == HEALTH
    with psycopg.connect() as conn:
        assert HEALTH in last_runs(conn)
