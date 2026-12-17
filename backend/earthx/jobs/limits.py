"""The limits of an account as queries (M6-17b PR 2; plan §4.3; adr/0043 §6.2, I9 = 1).

Nothing here counts on its own: every number is read from the tables of the jobs at the moment it is asked for, and
the limits themselves from the one row of ``earthx_account_limits`` (§6.3, changed with SQL). An operator has none
(the limit per host of the queue still holds), and neither has a job of stage 0/1 without an owner. Part 3 of
adr/0043 replaces the queries with a ledger behind the same two calls, :func:`usage` and :func:`check`.

- **at once:** one running run per account, held by the pick-up of the queue (``jobs.queue.claim``); at most
  ``waiting`` jobs of the account wait when a new one is accepted.
- **compute:** the ``slot_seconds`` of the runs the account's orders created, since 00:00 UTC and in the window; the
  estimate of a new order must fit into what is left of both. A job on a run of another account costs nothing.
- **results:** the sizes of the results of the account's jobs that have not expired; a full account takes no order.
- **egress:** the sizes of the result links handed out for the account's jobs in the window (:func:`record_egress`).
- **permalinks:** the account's permalinks that have not expired.

A refusal names its reason, the limit as a code (one of :data:`CODES`) and, where there is one, the moment it ends;
never a job, an order or an area.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import psycopg

__all__ = ["CODES", "LimitReached", "Limits", "Usage", "check", "check_egress", "check_permalink", "limits", "lock",
           "record_egress", "usage"]

#: The rows of ``earthx_egress`` older than this go with the hourly cleanup; no window is longer.
EGRESS_KEPT = timedelta(days=30)
#: The limit a refusal names, for the problem document of ``429`` (M6-18 PR 2, plan §2.6, F5 = 1).
CODES = ("compute_today", "compute_window", "waiting", "results", "downloads", "permalinks")


@dataclass(frozen=True, slots=True)
class Limits:
    running: int
    waiting: int
    daily_slot_seconds: int
    window_slot_seconds: int
    window_days: int
    result_bytes: int
    egress_bytes: int
    permalinks: int


@dataclass(frozen=True, slots=True)
class Usage:
    running: int
    waiting: int
    slot_seconds_today: int
    slot_seconds_window: int
    result_bytes: int
    egress_bytes: int
    permalinks: int

    def to_json(self, limits: Limits) -> dict[str, dict[str, int]]:
        """What ``GET /account`` and the export show: each count beside its limit."""
        return {
            "running_jobs": {"used": self.running, "limit": limits.running},
            "waiting_jobs": {"used": self.waiting, "limit": limits.waiting},
            "slot_seconds_today": {"used": self.slot_seconds_today, "limit": limits.daily_slot_seconds},
            "slot_seconds_window": {"used": self.slot_seconds_window, "limit": limits.window_slot_seconds,
                                    "days": limits.window_days},
            "result_bytes": {"used": self.result_bytes, "limit": limits.result_bytes},
            "egress_bytes_window": {"used": self.egress_bytes, "limit": limits.egress_bytes,
                                    "days": limits.window_days},
            "permalinks": {"used": self.permalinks, "limit": limits.permalinks},
        }


class LimitReached(Exception):
    """An order, a link or a permalink over a limit; ``until`` is when it ends, ``None`` when no time is known."""

    def __init__(self, reason: str, until: datetime | None, code: str) -> None:
        if code not in CODES:
            raise ValueError(f"unknown limit code {code!r}")
        super().__init__(reason)
        self.reason = reason
        self.until = until
        self.code = code


def limits(conn: psycopg.Connection) -> Limits:
    row = conn.execute(
        "SELECT running, waiting, daily_slot_seconds, window_slot_seconds, window_days, result_bytes, egress_bytes,"
        " permalinks FROM public.earthx_account_limits"
    ).fetchone()
    if row is None:
        raise RuntimeError("earthx_account_limits has no row (migration 052)")
    return Limits(*row)


def lock(conn: psycopg.Connection, owner: str) -> None:
    """Serialise the checks and the writes of one account until the end of the caller's transaction."""
    conn.execute("SELECT pg_advisory_xact_lock(hashtextextended('earthx-account:' || %s, 0))", (owner,))


_USAGE_SQL = """
SELECT
    (SELECT count(*) FROM public.earthx_run WHERE owner = %(owner)s AND status = 'running'),
    (SELECT count(*) FROM public.earthx_job j JOIN public.earthx_run r ON r.run_id = j.run_id
     WHERE j.owner = %(owner)s AND r.status = 'accepted' AND NOT j.dismissed AND j.deleted_until IS NULL),
    (SELECT coalesce(sum(slot_seconds), 0) FROM public.earthx_run
     WHERE owner = %(owner)s AND coalesce(finished_at, started_at, created_at) >= %(day)s),
    (SELECT coalesce(sum(slot_seconds), 0) FROM public.earthx_run
     WHERE owner = %(owner)s AND coalesce(finished_at, started_at, created_at) >= %(window)s),
    (SELECT coalesce(sum((r.result->>'bytes')::bigint), 0) FROM public.earthx_run r
     WHERE r.status = 'successful' AND r.expires_at > clock_timestamp()
       AND EXISTS (SELECT 1 FROM public.earthx_job j WHERE j.run_id = r.run_id AND j.owner = %(owner)s
                   AND NOT j.dismissed AND j.deleted_until IS NULL)),
    (SELECT coalesce(sum(bytes), 0) FROM public.earthx_egress WHERE owner = %(owner)s AND at >= %(window)s),
    (SELECT count(*) FROM public.earthx_permalink WHERE owner = %(owner)s AND expires_at > clock_timestamp())
"""


def _day_start(now: datetime) -> datetime:
    return now.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)


def usage(conn: psycopg.Connection, owner: str, *, now: datetime | None = None) -> Usage:
    moment = now or datetime.now(UTC)
    window = moment - timedelta(days=limits(conn).window_days)
    row = conn.execute(_USAGE_SQL, {"owner": owner, "day": _day_start(moment), "window": window}).fetchone()
    assert row is not None
    return Usage(*(int(value) for value in row))


def _window_frees(conn: psycopg.Connection, owner: str, window: datetime, days: int) -> datetime | None:
    row = conn.execute(
        "SELECT min(coalesce(finished_at, started_at, created_at)) FROM public.earthx_run"
        " WHERE owner = %s AND slot_seconds > 0 AND coalesce(finished_at, started_at, created_at) >= %s",
        (owner, window),
    ).fetchone()
    return None if row is None or row[0] is None else row[0] + timedelta(days=days)


def check(conn: psycopg.Connection, owner: str, estimate_seconds: float, *, now: datetime | None = None) -> None:
    """Raise :class:`LimitReached` if a new order of ``owner`` with this estimate may not be accepted now."""
    moment = now or datetime.now(UTC)
    bounds = limits(conn)
    used = usage(conn, owner, now=moment)
    seconds = max(0, round(estimate_seconds))
    if used.waiting >= bounds.waiting:
        raise LimitReached(f"at most {bounds.waiting} jobs may wait at once; wait for one to start", None, "waiting")
    if used.slot_seconds_today + seconds > bounds.daily_slot_seconds:
        raise LimitReached(
            f"the compute time of today ({bounds.daily_slot_seconds} s) would be exceeded",
            _day_start(moment) + timedelta(days=1),
            "compute_today",
        )
    if used.slot_seconds_window + seconds > bounds.window_slot_seconds:
        window = moment - timedelta(days=bounds.window_days)
        raise LimitReached(
            f"the compute time of {bounds.window_days} days ({bounds.window_slot_seconds} s) would be exceeded",
            _window_frees(conn, owner, window, bounds.window_days),
            "compute_window",
        )
    if used.result_bytes >= bounds.result_bytes:
        row = conn.execute(
            "SELECT min(r.expires_at) FROM public.earthx_run r WHERE r.status = 'successful'"
            " AND r.expires_at > clock_timestamp() AND EXISTS (SELECT 1 FROM public.earthx_job j"
            " WHERE j.run_id = r.run_id AND j.owner = %s AND NOT j.dismissed AND j.deleted_until IS NULL)",
            (owner,),
        ).fetchone()
        raise LimitReached(
            f"the results of the account take the {bounds.result_bytes} bytes it may keep; delete a job first",
            None if row is None else row[0],
            "results",
        )


def check_egress(conn: psycopg.Connection, owner: str, size: int, *, now: datetime | None = None) -> None:
    """Raise :class:`LimitReached` if a result link of ``size`` bytes for ``owner`` would pass the window's limit."""
    moment = now or datetime.now(UTC)
    bounds = limits(conn)
    window = moment - timedelta(days=bounds.window_days)
    row = conn.execute(
        "SELECT coalesce(sum(bytes), 0), min(at) FROM public.earthx_egress WHERE owner = %s AND at >= %s",
        (owner, window),
    ).fetchone()
    assert row is not None
    if int(row[0]) + size > bounds.egress_bytes:
        raise LimitReached(
            f"the downloads of {bounds.window_days} days ({bounds.egress_bytes} bytes) would be exceeded",
            None if row[1] is None else row[1] + timedelta(days=bounds.window_days),
            "downloads",
        )


def record_egress(conn: psycopg.Connection, owner: str, size: int) -> None:
    conn.execute("INSERT INTO public.earthx_egress (owner, bytes) VALUES (%s, %s)", (owner, size))


def check_permalink(conn: psycopg.Connection, owner: str) -> None:
    """Raise :class:`LimitReached` if ``owner`` holds as many permalinks as it may."""
    bounds = limits(conn)
    row = conn.execute(
        "SELECT count(*), min(expires_at) FROM public.earthx_permalink WHERE owner = %s AND expires_at > clock_timestamp()",
        (owner,),
    ).fetchone()
    assert row is not None
    if row[0] >= bounds.permalinks:
        raise LimitReached(f"at most {bounds.permalinks} permalinks at once; delete one first", row[1], "permalinks")

