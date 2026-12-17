"""One pass of the schedule: the health check once a day and ``materialize`` per entry at its cadence (M5-24;
docs/plans/m5/m5-24-takt-und-health.md §3.5, §3.7; adr/0025 §6.6, §8; adr/0038 §3.1).

    python -m earthx.discovery.schedule [--json PATH]

Locally the double click "EarthX Harvest" runs one pass (``scripts/harvest-cycle.ps1``, compose service
``harvest-tick``); on the server the `harvester` runs one every hour with its switch on (:mod:`earthx.discovery.main`).
What is due follows from ``earthx_schedule_run`` and the clock alone, so restarts, several instances and the double
click see one schedule; a pass that finds the schedule held by another one ends at once (an advisory lock of the
session, on a connection of its own).

Due (one rule for every task): never run; else not when it started today (UTC); after a failed or cut-off start again
after ``min(every, 7)`` days, the next day for an entry with an overview pyramid; else after ``every`` days. ``every`` is 1 for the health check and, for ``materialize``,
1, 7 or 28 days for ``updates.cadence`` ``daily``, ``weekly`` or ``monthly``; an entry whose source never changes is
run every 28 days only where it has an overview pyramid, whose version a run confirms inside its term of 30 days
(adr/0032 §5.3). A federated entry has no items to materialize.

A red health check of an entry is a result, not a failure of the pass. The output names tasks, entries and counts,
never an address; an error by its class, its status and a message that names no address.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from collections.abc import Awaitable, Callable, Iterable, Mapping
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path

import psycopg

from earthx.catalog.datasets import registry
from earthx.catalog.registry import DatasetConfig, ItemHolding, OverviewMode, UpdateCadence
from earthx.catalog.schedule_runs import TaskRun, finish, last_runs, start
from earthx.discovery import health
from earthx.discovery.materialize import describe, materialize_dataset
from earthx.discovery.source_gateway import stoppable
from earthx.gateway import user_agent_from_env
from earthx.logging import configure_logging

__all__ = ["HEALTH", "TaskOutcome", "due_tasks", "is_due", "materialize_every", "run_due", "tick"]

#: 'harv' in ASCII, plus 1: the one key of the schedule, beside those of ``jobs`` ('jobs' plus 1 to 3).
SCHEDULE_LOCK_KEY = 0x68617276_00000001
HEALTH = "health"
HEALTH_DAYS = 1
EVERY_DAYS: Mapping[UpdateCadence, int] = {UpdateCadence.DAILY: 1, UpdateCadence.WEEKLY: 7, UpdateCadence.MONTHLY: 28}
#: How often a static source with an overview pyramid is asked, inside the term of 30 days (adr/0032 §5.3).
PYRAMID_DAYS = 28
#: A failed task waits at most this long (plan F4).
RETRY_DAYS = 7


@dataclass(frozen=True, slots=True)
class TaskOutcome:
    task: str
    ok: bool
    text: str


def materialize_task(dataset_id: str) -> str:
    return f"materialize:{dataset_id}"


def materialize_every(config: DatasetConfig) -> int | None:
    """Days between two runs of ``materialize`` for this entry, ``None`` where the schedule never runs it."""
    if config.source.item_holding is not ItemHolding.MATERIALIZED:
        return None
    if config.updates.cadence in EVERY_DAYS:
        return EVERY_DAYS[config.updates.cadence]
    if has_pyramid(config):
        return PYRAMID_DAYS
    return None


def has_pyramid(config: DatasetConfig) -> bool:
    return config.viewer is not None and config.viewer.overview is OverviewMode.PYRAMID


def is_due(last: TaskRun | None, every_days: int, now: datetime, *, retry_days: int = RETRY_DAYS) -> bool:
    if last is None:
        return True
    days = (now.astimezone(UTC).date() - last.started_at.astimezone(UTC).date()).days
    if days < 1:
        return False
    if last.outcome != "ok":
        return days >= min(every_days, retry_days)
    return days >= every_days


def due_tasks(
    entries: Iterable[DatasetConfig], last: Mapping[str, TaskRun], now: datetime
) -> list[tuple[str, DatasetConfig | None]]:
    """The tasks due now, the health check first, then ``materialize`` in the order of the ids."""
    tasks: list[tuple[str, DatasetConfig | None]] = []
    if is_due(last.get(HEALTH), HEALTH_DAYS, now):
        tasks.append((HEALTH, None))
    for config in sorted(entries, key=lambda config: config.dataset_id):
        every = materialize_every(config)
        task = materialize_task(config.dataset_id)
        # A pyramid lapses 30 days after its last confirmation: a failed run of its entry is tried again the next day.
        retry = 1 if has_pyramid(config) else RETRY_DAYS
        if every is not None and is_due(last.get(task), every, now, retry_days=retry):
            tasks.append((task, config))
    return tasks


def _named(error: BaseException) -> str:
    """Class, status and message of an error; the message only where it names no address."""
    status = getattr(error, "status_code", None)
    named = type(error).__name__ + (f" {status}" if isinstance(status, int) else "")
    message = str(error).strip().splitlines()[0][:200] if str(error).strip() else ""
    return f"{named}: {message}" if message and "://" not in message else named


async def run_due(
    conn: psycopg.Connection,
    entries: Iterable[DatasetConfig],
    *,
    now: datetime,
    check: Callable[[], Awaitable[str]],
    materialize: Callable[[DatasetConfig], Awaitable[str]],
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> list[TaskOutcome]:
    """Run every due task, one after another; a failing task is recorded and never stops the ones after it."""
    outcomes: list[TaskOutcome] = []
    for task, config in due_tasks(entries, last_runs(conn), now):
        start(conn, task, clock())
        try:
            text, ok = await (check() if config is None else materialize(config)), True
        except Exception as error:  # the next task runs whatever this one met
            text, ok = f"failed: {_named(error)}", False
        finish(conn, task, clock(), ok=ok)
        outcomes.append(TaskOutcome(task, ok, text))
    return outcomes


async def _check() -> str:
    rows = await health.check_registry()
    return "\n".join([*(health.describe(row) for row in rows), health.tally(rows)])


async def _materialize(config: DatasetConfig) -> str:
    return describe(config, await materialize_dataset(config, registry().host_limits))


async def tick(
    *,
    now: datetime | None = None,
    check: Callable[[], Awaitable[str]] = _check,
    materialize: Callable[[DatasetConfig], Awaitable[str]] = _materialize,
) -> list[TaskOutcome] | None:
    """One pass against the database of ``PGHOST``; ``None`` where another pass holds the schedule."""
    with psycopg.connect(autocommit=True) as conn:
        if not conn.execute("SELECT pg_try_advisory_lock(%s)", (SCHEDULE_LOCK_KEY,)).fetchone()[0]:
            return None
        return await run_due(conn, registry(), now=now or datetime.now(UTC), check=check, materialize=materialize)


def summary(outcomes: list[TaskOutcome] | None) -> str:
    if outcomes is None:
        return "schedule: another pass holds the schedule, nothing run"
    if not outcomes:
        return "schedule: nothing due"
    failed = [outcome.task for outcome in outcomes if not outcome.ok]
    return f"schedule: {len(outcomes)} tasks run, {len(failed)} failed" + (f" ({', '.join(failed)})" if failed else "")


@stoppable
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run what the schedule of the harvester has due (M5-24).")
    parser.add_argument("--json", type=Path, help="write the tasks of the pass as JSON to this file")
    args = parser.parse_args(sys.argv[1:] if argv is None else argv)
    configure_logging()
    started = datetime.now(UTC)
    try:
        user_agent_from_env()
        outcomes = asyncio.run(tick(now=started))
    except (ValueError, psycopg.Error) as error:
        print(f"schedule failed: {_named(error)}", file=sys.stderr)
        return 1
    for outcome in outcomes or []:
        print(f"{outcome.task}: {'ok' if outcome.ok else 'failed'}")
        print("\n".join(f"  {line}" for line in outcome.text.splitlines()))
    print(summary(outcomes))
    if args.json:
        tasks = [asdict(outcome) for outcome in outcomes or []]
        args.json.write_text(json.dumps({"started": started.isoformat(), "tasks": tasks}, indent=2), encoding="utf-8")
    return 0 if all(outcome.ok for outcome in outcomes or []) else 1


if __name__ == "__main__":
    raise SystemExit(main())
