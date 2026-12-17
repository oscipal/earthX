"""The turns of a run's reads, kept by its supervisor in Postgres (M6-26 §2.1–§2.4, §2.7).

The children are stand-ins of `child_targets.py` that ask for turns as the real child does (``("pace", host)``, then
``("account", …)``); the real child's side is in `test_child.py`. A host of its own per test, so nothing is left over in
the database for the next one.
"""

from __future__ import annotations

import logging
import time
import uuid
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import psycopg
import pytest

from earthx.jobs.config import WorkerConfig
from earthx.jobs.entry import ChildTarget
from earthx.jobs.source_hosts import FAILED_CONNECTS_KEY, FailedConnects, HostTurns
from earthx.jobs.submit import dismiss, job_status, submit
from earthx.jobs.worker import MAX_STRETCH, Supervisor
from earthx.objectstore.results import Store
from tests.earthx.jobs.support import make_recipe, run_row, wait_until
from tests.earthx.jobs.test_worker import FAST

SPACING_S = 1.0


@pytest.fixture
def host(monkeypatch: pytest.MonkeyPatch) -> str:
    name = f"turns-{uuid.uuid4().hex[:8]}.example.org"
    monkeypatch.setenv("CHILD_HOST", name)
    return name


@pytest.fixture
def make_supervisor(
    db: psycopg.Connection, store: Store, tmp_path: Path, host: str
) -> Iterator[Callable[..., Supervisor]]:
    made: list[Supervisor] = []

    def make(target: str = "paced", *, limits: dict[str, HostTurns] | None = None, **overrides: Any) -> Supervisor:
        supervisor = Supervisor(
            WorkerConfig(**{**FAST, "workdir": tmp_path / f"work{len(made)}", **overrides}),
            store,
            target=ChildTarget("tests.earthx.jobs.child_targets", target),
            name=f"turns-{len(made)}",
            turn_limits={host: HostTurns(1, SPACING_S)} if limits is None else limits,
            failed_connects=FailedConnects(max=2, window_s=60.0, pause_s=600.0),
        )
        made.append(supervisor)
        return supervisor

    yield make
    for supervisor in made:
        supervisor.stop(30)


def _ended(db: psycopg.Connection, job_id: str, timeout: float = 60) -> str:
    wait_until(lambda: (status := job_status(db, job_id)) is not None and status.status in ("successful", "failed"), timeout)
    status = job_status(db, job_id)
    assert status is not None
    return status.status


def _run_id(db: psycopg.Connection) -> int:
    row = db.execute("SELECT run_id FROM public.earthx_run ORDER BY run_id LIMIT 1").fetchone()
    assert row is not None
    return row[0]


def test_the_time_a_run_waits_for_its_turns_is_not_its_own(
    db: psycopg.Connection,
    make_supervisor: Callable[..., Supervisor],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    host: str,
) -> None:
    """Five reads a second apart wait about four seconds, twice the limit of the run: it ends well (Otto zu F3)."""
    monkeypatch.setenv("CHILD_TURNS", "5")
    job_id = submit(db, make_recipe())
    db.execute("UPDATE public.earthx_run SET max_seconds = 2")
    with caplog.at_level(logging.INFO, logger="earthx.jobs"):
        make_supervisor().start()
        assert _ended(db, job_id) == "successful"
        wait_until(lambda: any(record.getMessage() == "source turns" for record in caplog.records))
    (line,) = [record for record in caplog.records if record.getMessage() == "source turns"]
    assert (line.host, line.turns, line.requests) == (host, 5, 5)
    assert 3 <= line.waited_s <= 2 * MAX_STRETCH
    assert not hasattr(line, "address")


def test_a_run_whose_turns_lie_beyond_all_its_time_ends_as_a_source_timeout(
    db: psycopg.Connection, make_supervisor: Callable[..., Supervisor], monkeypatch: pytest.MonkeyPatch, host: str
) -> None:
    """A spacing of 60 s and a limit of 1 s: the second turn lies past 4 × 1 s, the run ends at once, not after 60 s."""
    monkeypatch.setenv("CHILD_TURNS", "2")
    job_id = submit(db, make_recipe())
    db.execute("UPDATE public.earthx_run SET max_seconds = 1, max_attempts = 1")
    make_supervisor(limits={host: HostTurns(1, 60.0)}).start()
    assert _ended(db, job_id, timeout=30) == "failed"
    assert run_row(db, _run_id(db), "error_kind") == ("source_timeout",)


def test_a_resting_host_ends_the_run_as_a_source_timeout_which_is_tried_again(
    db: psycopg.Connection, make_supervisor: Callable[..., Supervisor], host: str
) -> None:
    db.execute(
        "INSERT INTO public.earthx_source_host (host, next_start, paused_at, paused_until) "
        "VALUES (%s, now(), now(), now() + interval '1 hour')",
        (host,),
    )
    job_id = submit(db, make_recipe())
    db.execute("UPDATE public.earthx_run SET max_seconds = 1")
    make_supervisor().start()
    assert _ended(db, job_id) == "failed"
    assert run_row(db, _run_id(db), "error_kind", "attempt") == ("source_timeout", 3)


@pytest.mark.parametrize("target", ["pace_of_the_wrong_shape", "paced"])
def test_a_turn_asked_with_no_host_or_one_without_a_line_is_rejected(
    db: psycopg.Connection, make_supervisor: Callable[..., Supervisor], target: str
) -> None:
    job_id = submit(db, make_recipe())
    make_supervisor(target, limits={"elsewhere.example.org": HostTurns(1, 0.0)}).start()
    assert _ended(db, job_id) == "failed"
    assert run_row(db, _run_id(db), "error_kind", "attempt") == ("rejected", 1)


def test_failed_connections_of_a_run_count_for_the_guard_and_do_not_hold_it_back(
    db: psycopg.Connection, make_supervisor: Callable[..., Supervisor], monkeypatch: pytest.MonkeyPatch, host: str
) -> None:
    """M6-30 F5: three refused connections trip the guard (at most 2), and the run still ends."""
    db.execute("DELETE FROM public.earthx_source_event WHERE key = %s", (FAILED_CONNECTS_KEY,))
    monkeypatch.setenv("CHILD_TURNS", "3")
    monkeypatch.setenv("CHILD_ENDING", "refused")
    job_id = submit(db, make_recipe())
    make_supervisor(limits={host: HostTurns(1, 0.0)}).start()
    assert _ended(db, job_id) == "successful"
    row = db.execute(
        "SELECT paused_until > now() FROM public.earthx_source_host WHERE host = %s", (FAILED_CONNECTS_KEY,)
    ).fetchone()
    assert row == (True,)


def test_a_cancel_while_the_child_waits_for_its_turn_ends_the_run_as_cancelled(
    db: psycopg.Connection, make_supervisor: Callable[..., Supervisor], monkeypatch: pytest.MonkeyPatch, host: str
) -> None:
    """Review H7: the second turn lies 30 s off; the cancel reaches the child while it waits, nothing is rejected."""
    monkeypatch.setenv("CHILD_TURNS", "2")
    job_id = submit(db, make_recipe())
    make_supervisor("paced_like_the_child", limits={host: HostTurns(1, 30.0)}).start()
    wait_until(lambda: (row := job_status(db, job_id)) is not None and row.status == "running")
    wait_until(lambda: db.execute(
        "SELECT count(*) FROM public.earthx_source_host WHERE host = %s AND next_start > now() + interval '5 seconds'",
        (host,),
    ).fetchone() == (1,))
    started = time.monotonic()
    dismiss(db, job_id)
    wait_until(lambda: run_row(db, _run_id(db), "status")[0] == "dismissed", 15)
    assert time.monotonic() - started < 10
    assert run_row(db, _run_id(db), "error_kind")[0] in (None, "cancelled")
