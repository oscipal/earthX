"""The raster jobs of the display way, as SQL on `earthx_display_convert` (A14, §5.3 of
docs/plans/anzeige/a14-raster-dateien.md; migration 049).

The same pattern as the vector imports (:mod:`earthx.jobs.display_imports`, whose codes and details it shares): the step
`harvest-display` writes the request, this module claims, renews, closes and upkeeps it. `jobs` imports no `catalog`,
so the table is touched with SQL here. Every function takes a connection in autocommit.

**What differs from the vector imports:**

* **The order is F13** (Otto, 03.12.2026): the smallest file first, one without a size last, then by request time.
* **The room of the store** (§4.5): :func:`claim` takes the room left under the cap of ``display/`` and passes over a
  copy that would not fit; :func:`hold` marks those queued rows ``store_full``, so that a large one waits while smaller
  ones behind it run. A direct block writes nothing and always fits.
* **Only a copy has files.** The upkeep (:func:`to_extend`, :func:`expired` and their marks) touches
  ``mode = 'convert'`` rows; a direct block stays ``done``.
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime

import psycopg
from psycopg.types.json import Jsonb

from earthx.jobs.display_imports import MAX_ATTEMPTS, MAX_DETAIL, RETRY_AFTER, RETRYABLE, is_code, is_detail
from earthx.objectstore.display import DISPLAY_TTL
from earthx.objectstore.overviews import EXTEND_WINDOW

__all__ = [
    "MAX_ATTEMPTS",
    "RETRYABLE",
    "RETRY_AFTER",
    "STORE_FULL",
    "Convert",
    "claim",
    "expired",
    "finish_done",
    "finish_failed",
    "heartbeat",
    "held_by_store",
    "hold",
    "is_code",
    "is_detail",
    "mark_expired",
    "mark_extended",
    "release",
    "to_extend",
    "waiting",
]

#: The reason a copy waits with while ``display/`` has no room for it; the step counts it (as for the vector imports).
STORE_FULL = "store_full"
_LEASE_LOST = "lease_lost"


@dataclass(frozen=True, slots=True)
class Convert:
    """One raster job, claimed by one attempt. ``source`` is the checked address; it is never logged."""

    dataset_id: str
    version: str
    source: str
    host: str
    mode: str
    format: str
    #: The size the probe's ``HEAD`` named (or a lower bound learned by a copy that did not fit); ``None`` if unknown.
    source_bytes: int | None
    attempt: int
    #: The token of this attempt; ``attempts`` alone may come back to the same number (:func:`release`).
    claim: str


# A copy fits where a size is known and within the room, or where none is known and some room is left (the download is
# then limited to it); a direct block writes nothing.
_FITS = "(mode = 'direct' OR (%(room)s::bigint > 0 AND coalesce(source_bytes, 0) <= %(room)s::bigint))"

_EXPIRE_SQL = """
UPDATE public.earthx_display_convert
SET status = CASE WHEN attempts >= %(max_attempts)s THEN 'failed' ELSE 'queued' END,
    reason = CASE WHEN attempts >= %(max_attempts)s THEN %(lease_lost)s ELSE reason END,
    worker = NULL, lease_until = NULL, claim = NULL, updated_at = clock_timestamp()
WHERE status = 'running' AND lease_until < clock_timestamp()
"""

_CLAIM_SQL = f"""
UPDATE public.earthx_display_convert c
SET status = 'running', attempts = c.attempts + 1, worker = %(worker)s, reason = NULL, claim = %(claim)s,
    lease_until = clock_timestamp() + make_interval(secs => %(lease)s), updated_at = clock_timestamp()
WHERE c.dataset_id = (
    SELECT dataset_id FROM public.earthx_display_convert
    WHERE status = 'queued' AND requested_at <= clock_timestamp() AND {_FITS}
    ORDER BY source_bytes NULLS LAST, requested_at, dataset_id
    LIMIT 1
    FOR UPDATE SKIP LOCKED
)
RETURNING c.dataset_id, c.version, c.source, c.host, c.mode, c.format, c.source_bytes, c.attempts, c.claim::text
"""


def waiting(conn: psycopg.Connection) -> int:
    """How many jobs are queued and due; leases that ran out are handled first (as :func:`claim` does), so that a job
    whose worker died is seen even where nothing else waits."""
    with conn.transaction():
        conn.execute(_EXPIRE_SQL, {"max_attempts": MAX_ATTEMPTS, "lease_lost": _LEASE_LOST})
        row = conn.execute(
            "SELECT count(*) FROM public.earthx_display_convert"
            " WHERE status = 'queued' AND requested_at <= clock_timestamp()"
        ).fetchone()
    return int(row[0])


def claim(conn: psycopg.Connection, *, worker: str, lease_seconds: float, room: int) -> Convert | None:
    """The next job that fits in ``room`` bytes of the store, now owned by ``worker``; ``None`` when none does.

    Smallest first, one without a size last (F13). A copy larger than ``room`` stays queued; so does one of unknown size
    when no room is left. Leases that ran out are handled first: the job goes back to the queue, or fails as
    ``lease_lost`` after its last attempt. ``SKIP LOCKED`` lets two workers claim side by side.
    """
    with conn.transaction():
        conn.execute(_EXPIRE_SQL, {"max_attempts": MAX_ATTEMPTS, "lease_lost": _LEASE_LOST})
        row = conn.execute(
            _CLAIM_SQL, {"worker": worker, "lease": lease_seconds, "claim": uuid.uuid4(), "room": room}
        ).fetchone()
    return None if row is None else Convert(*row)


def hold(conn: psycopg.Connection, room: int) -> int:
    """Mark the queued copies that do not fit in ``room`` bytes ``store_full`` and let the others lose that reason; the
    number held back. A job with a reason of a failure of the run (waiting for its second attempt) keeps it."""
    with conn.transaction():
        conn.execute(
            f"UPDATE public.earthx_display_convert SET reason = %(reason)s, updated_at = clock_timestamp()"
            f" WHERE status = 'queued' AND reason IS NULL AND NOT {_FITS}",
            {"room": room, "reason": STORE_FULL},
        )
        conn.execute(
            f"UPDATE public.earthx_display_convert SET reason = NULL, updated_at = clock_timestamp()"
            f" WHERE status = 'queued' AND reason = %(reason)s AND {_FITS}",
            {"room": room, "reason": STORE_FULL},
        )
    return held_by_store(conn)


def held_by_store(conn: psycopg.Connection) -> int:
    """How many jobs wait because ``display/`` has no room for them."""
    row = conn.execute(
        "SELECT count(*) FROM public.earthx_display_convert WHERE status = 'queued' AND reason = %(reason)s",
        {"reason": STORE_FULL},
    ).fetchone()
    return int(row[0])


def _own(conn: psycopg.Connection, job: Convert, assignments: str, parameters: Mapping[str, object]) -> bool:
    """``UPDATE ... SET assignments`` of the row while ``job``'s attempt owns it and the version is the asked one."""
    row = conn.execute(
        f"""
        UPDATE public.earthx_display_convert SET {assignments}, updated_at = clock_timestamp()
        WHERE dataset_id = %(dataset)s AND version = %(version)s AND claim = %(claim)s::uuid AND status = 'running'
        RETURNING 1
        """,
        {"dataset": job.dataset_id, "version": job.version, "claim": job.claim, **parameters},
    ).fetchone()
    return row is not None


def heartbeat(conn: psycopg.Connection, job: Convert, lease_seconds: float) -> bool:
    """Renew the lease; ``False`` if this attempt no longer owns the job."""
    return _own(
        conn, job, "lease_until = clock_timestamp() + make_interval(secs => %(lease)s)", {"lease": lease_seconds}
    )


_DONE_FIELDS = ("outcome", "check_reason", "deep_outcome", "deep_reason", "bounds", "min_zoom", "max_zoom", "seconds",
                "peak_mb")


def finish_done(conn: psycopg.Connection, job: Convert, result: Mapping[str, object], *, checked_at: datetime) -> bool:
    """Close the job as ``done`` with the numbers of its result; ``False`` if this attempt no longer owns it.

    ``checked_at`` is the time the source was read, the ``checked-at`` of the uploaded files. ``look`` (what the step
    takes into ``earthx_display_raster``) is the file's facts and the look of its data together, kept for a passed
    check only.
    A direct read has no size of its own: the one the probe named stays. The check constraints of the table refuse a
    result that misses a number or names a code of the wrong shape.
    """
    if checked_at.tzinfo is None:
        raise ValueError("checked_at must be timezone-aware")
    missing = [name for name in _DONE_FIELDS if name not in result]
    if missing:
        raise ValueError(f"the result of a raster job misses {', '.join(missing)}")
    west, south, east, north = (float(value) for value in result["bounds"])  # type: ignore[attr-defined]
    look = None
    if result["outcome"] == "passed":
        raster, look_data = result.get("raster"), result.get("look_data")
        if not isinstance(raster, Mapping) or not isinstance(look_data, Mapping):
            raise ValueError("the result of a passed raster job misses its look")
        look = Jsonb({**raster, **look_data})
    return _own(
        conn,
        job,
        "status = 'done', worker = NULL, lease_until = NULL, claim = NULL, reason = NULL, detail = NULL,"
        " outcome = %(outcome)s, check_reason = %(check_reason)s, deep_outcome = %(deep_outcome)s,"
        " deep_reason = %(deep_reason)s, west = %(west)s, south = %(south)s, east = %(east)s, north = %(north)s,"
        " min_zoom = %(min_zoom)s, max_zoom = %(max_zoom)s, look = %(look)s,"
        " source_bytes = coalesce(%(source_bytes)s::bigint, source_bytes), seconds = %(seconds)s,"
        " peak_mb = %(peak_mb)s,"
        " checked_at = %(checked_at)s, confirmed_at = NULL",
        {"outcome": result["outcome"], "check_reason": result["check_reason"],
         "deep_outcome": result["deep_outcome"], "deep_reason": result["deep_reason"],
         "west": west, "south": south, "east": east, "north": north,
         "min_zoom": result["min_zoom"], "max_zoom": result["max_zoom"], "look": look,
         "source_bytes": result.get("source_bytes"), "seconds": result["seconds"], "peak_mb": result["peak_mb"],
         "checked_at": checked_at},
    )


def finish_failed(conn: psycopg.Connection, job: Convert, code: str, detail: tuple[str, ...] = ()) -> bool:
    """Close the attempt with a short code: back to the queue for a :data:`RETRYABLE` one with an attempt left, else
    ``failed``; ``False`` if this attempt no longer owns the job."""
    if not is_code(code):
        raise ValueError("a failure code is a short name of lowercase letters, digits and underscores")
    if len(detail) > MAX_DETAIL or not all(is_detail(item) for item in detail):
        raise ValueError("a detail is a short token, at most 16 of them")
    again = code in RETRYABLE and job.attempt < MAX_ATTEMPTS
    return _own(
        conn,
        job,
        "status = %(status)s, reason = %(code)s, detail = %(detail)s, worker = NULL, lease_until = NULL, claim = NULL, "
        "requested_at = CASE WHEN %(again)s THEN clock_timestamp() + %(retry_after)s ELSE requested_at END",
        {"status": "queued" if again else "failed", "code": code, "again": again, "retry_after": RETRY_AFTER,
         "detail": list(detail) or None},
    )


def release(conn: psycopg.Connection, job: Convert, reason: str | None = None, *, at_least: int | None = None) -> bool:
    """Give the job back without using up its attempt: the worker stops, or holds it back with ``reason``
    (``store_full``; the next claim clears it).

    ``at_least`` is a size the copy turned out to need (the download passed the room, or the files did not fit): the job
    then waits until that much room is there, instead of being claimed again at once. It only ever raises
    ``source_bytes``.
    """
    if reason is not None and not is_code(reason):
        raise ValueError("a reason is a code of lowercase letters, digits and '_'")
    if at_least is not None and at_least < 0:
        raise ValueError("a size is not negative")
    return _own(
        conn,
        job,
        "status = 'queued', attempts = attempts - 1, worker = NULL, lease_until = NULL, claim = NULL,"
        " reason = %(reason)s,"
        " source_bytes = CASE WHEN %(least)s::bigint IS NULL THEN source_bytes"
        " ELSE greatest(coalesce(source_bytes, 0), %(least)s::bigint) END",
        {"reason": reason, "least": at_least},
    )


def to_extend(conn: psycopg.Connection) -> list[tuple[str, str, datetime]]:
    """Copies whose source the step confirmed after the files were read, while an extension is still allowed
    (adr/0032 §5.3): dataset id, version and the time of the confirmation. A direct block has no files."""
    rows = conn.execute(
        """
        SELECT dataset_id, version, confirmed_at FROM public.earthx_display_convert
        WHERE status = 'done' AND mode = 'convert' AND outcome = 'passed' AND confirmed_at > checked_at
          AND checked_at > clock_timestamp() - %(window)s
        ORDER BY checked_at, dataset_id
        """,
        {"window": EXTEND_WINDOW},
    ).fetchall()
    return [(row[0], row[1], row[2]) for row in rows]


def mark_extended(conn: psycopg.Connection, dataset_id: str, version: str, confirmed_at: datetime) -> bool:
    """The files of this version now carry ``confirmed_at``; ``False`` if the row moved on meanwhile."""
    row = conn.execute(
        """
        UPDATE public.earthx_display_convert SET checked_at = %(confirmed)s, updated_at = clock_timestamp()
        WHERE dataset_id = %(dataset)s AND version = %(version)s AND status = 'done' AND mode = 'convert'
          AND checked_at < %(confirmed)s
        RETURNING 1
        """,
        {"dataset": dataset_id, "version": version, "confirmed": confirmed_at},
    ).fetchone()
    return row is not None


def expired(conn: psycopg.Connection) -> list[tuple[str, str]]:
    """Copies whose files are past their term (adr/0039 §5.2) and can no longer be extended: dataset id and version.
    Only a passed copy has files; a failed check uploaded none, and a direct block never had any."""
    rows = conn.execute(
        """
        SELECT dataset_id, version FROM public.earthx_display_convert
        WHERE status = 'done' AND mode = 'convert' AND outcome = 'passed'
          AND checked_at < clock_timestamp() - %(term)s
          AND NOT (confirmed_at > checked_at AND checked_at > clock_timestamp() - %(window)s)
        ORDER BY checked_at, dataset_id
        """,
        {"term": DISPLAY_TTL, "window": EXTEND_WINDOW},
    ).fetchall()
    return [(row[0], row[1]) for row in rows]


def mark_expired(conn: psycopg.Connection, dataset_id: str, version: str, *, gone: bool = False) -> bool:
    """The files of this version go (are gone with ``gone``); ``False`` if the row moved on meanwhile (a confirmation
    came in). The caller marks first and deletes after, so that a row is never ``done`` without its files."""
    row = conn.execute(
        """
        UPDATE public.earthx_display_convert SET status = 'expired', updated_at = clock_timestamp()
        WHERE dataset_id = %(dataset)s AND version = %(version)s AND status = 'done' AND mode = 'convert'
          AND (%(gone)s OR (checked_at < clock_timestamp() - %(term)s
               AND NOT (confirmed_at > checked_at AND checked_at > clock_timestamp() - %(window)s)))
        RETURNING 1
        """,
        {"dataset": dataset_id, "version": version, "term": DISPLAY_TTL, "window": EXTEND_WINDOW, "gone": gone},
    ).fetchone()
    return row is not None
