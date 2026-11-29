"""The latest start of each task of the `harvester`'s schedule (M5-24; docs/plans/m5/m5-24-takt-und-health.md §3.5;
migration ``041``).

A start is written before the task runs and its end after, each committed on its own (the caller's connection is in
autocommit), so that a task cut off midway still counts as started. Nothing here decides what is due; that is
``discovery.schedule``.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

import psycopg

__all__ = ["TaskRun", "finish", "last_runs", "start"]


@dataclass(frozen=True, slots=True)
class TaskRun:
    task: str
    started_at: datetime
    #: ``ok``, ``failed``, or ``None`` for a start without an end.
    outcome: str | None


def last_runs(conn: psycopg.Connection) -> dict[str, TaskRun]:
    rows = conn.execute("SELECT task, started_at, outcome FROM public.earthx_schedule_run").fetchall()
    return {task: TaskRun(task, started_at, outcome) for task, started_at, outcome in rows}


def start(conn: psycopg.Connection, task: str, at: datetime) -> None:
    conn.execute(
        """
        INSERT INTO public.earthx_schedule_run (task, started_at) VALUES (%s, %s)
        ON CONFLICT (task) DO UPDATE SET started_at = EXCLUDED.started_at, finished_at = NULL, outcome = NULL
        """,
        (task, at),
    )


def finish(conn: psycopg.Connection, task: str, at: datetime, *, ok: bool) -> None:
    conn.execute(
        "UPDATE public.earthx_schedule_run SET finished_at = %s, outcome = %s WHERE task = %s",
        (at, "ok" if ok else "failed", task),
    )
