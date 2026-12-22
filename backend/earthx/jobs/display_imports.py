"""The vector imports of the display way, as SQL on `earthx_display_import` (adr/0039 §5.2, §5.3; A4, migration 044).

An import is a job of its own kind, like a pyramid build: no recipe, no user, not in the job list. The step
`harvest-display` writes the request (`discovery`, through `catalog`); this module claims, renews, closes and upkeeps it.
`jobs` imports no `catalog`, so the table is touched with SQL here. Every function takes a connection in autocommit and
does one thing in one statement or transaction.

**The rules these statements keep:**

* An import belongs to one attempt, named by a random ``claim``. Every change after :func:`claim` names it and the
  version and touches no row if another attempt owns it by now, or if the step asked for a newer version meanwhile.
* A failure is a short code (:func:`finish_failed` refuses anything else), never an address or a path.
* A failure a second attempt can help (:data:`RETRYABLE`) is tried once more, not before :data:`RETRY_AFTER`; abort rule
  10 of adr/0039 §8.5 ("Job scheitert zweimal"). Any other failure stays until the step asks for a new version.
* A lease that ran out counts as an attempt; after :data:`MAX_ATTEMPTS` the import fails with ``lease_lost``.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta

import psycopg

from earthx.objectstore.display import DISPLAY_TTL
from earthx.objectstore.overviews import EXTEND_WINDOW

__all__ = [
    "MAX_ATTEMPTS",
    "RETRYABLE",
    "RETRY_AFTER",
    "Import",
    "claim",
    "expired",
    "finish_done",
    "finish_failed",
    "heartbeat",
    "is_code",
    "mark_expired",
    "mark_extended",
    "release",
    "to_extend",
]

#: Two attempts in all (abort rule 10: a job that fails twice stays listed).
MAX_ATTEMPTS = 2
RETRY_AFTER = timedelta(hours=1)
#: Failures of the run, not of the data: a second attempt may pass.
RETRYABLE = frozenset(
    {
        "child_crashed",
        "disk_space",
        "host_busy",
        "host_resting",
        "lease_lost",
        "memory_limit",
        "stalled",
        "time_limit",
        "timeout",
        "tool_failed",
        "unknown",
        "unreachable",
        "upload_failed",
        "readback_failed",
        "http_429",
        "http_500",
        "http_502",
        "http_503",
        "http_504",
        # A range read of a raster read in place that met a server error (A14 §5.4: deferred, like a 5xx of a file).
        "http_5xx",
    }
)
# Every other code is a finding about the source of this version (abort rules 2, 3, 7, 8, 9, 11, 12, 13, 16) and stays.

_CODE = re.compile(r"^[a-z0-9_]{2,40}$")
_LEASE_LOST = "lease_lost"


#: At most this many details of a failure, each a short token (``ext:.gdb``, ``ctype:text/html``, ``rule:root``,
#: ``step:tiles``).
MAX_DETAIL = 16
#: The kinds of detail there are (`processing.vector_import`, `processing.raster_convert`, `gateway.robots`, why a host
#: rests: `gateway.errors`, the shape a table reader refused: `processing.table_layout`, `processing.table_xlsx`); a
#: value never holds ``//``, so no address passes for one.
_DETAIL = re.compile(
    r"^(ext|dir|ctype|head|json|group|rule|depth|bands|dtype|files|size|step|tool|exit|gdal|cause|rest|cols|sheets?)"
    r":(?!/)(?!.*//)[a-z0-9.+/-]{1,32}$"
)
#: The numbers of the pages of a feature service and of what the conversion dropped (``processing.vector_import``;
#: A4b F14, F16), as details of a failure and of a passed import: whole numbers, never a name.
_COUNT_DETAIL = re.compile(r"^(pages|read|matched|dup|dropped|types_empty):[0-9]{1,12}$")


def is_detail(value: object) -> bool:
    """Whether ``value`` has the shape of a detail of a failure: never an address (no ``:`` after the prefix)."""
    return isinstance(value, str) and bool(_DETAIL.match(value) or _COUNT_DETAIL.match(value))


def is_code(value: str) -> bool:
    """Whether ``value`` has the shape of a failure code."""
    return bool(_CODE.match(value))


@dataclass(frozen=True, slots=True)
class Import:
    """One import, claimed by one attempt. ``source`` is the checked address; it is never logged."""

    dataset_id: str
    profile: str
    version: str
    source: str
    host: str
    attempt: int
    #: The token of this attempt; ``attempts`` alone may come back to the same number (:func:`release`).
    claim: str
    #: The label of each type of a block of all types of a WFS (A24b, migration 062); never logged.
    types: dict[str, str] | None = None


_EXPIRE_SQL = """
UPDATE public.earthx_display_import
SET status = CASE WHEN attempts >= %(max_attempts)s THEN 'failed' ELSE 'queued' END,
    reason = CASE WHEN attempts >= %(max_attempts)s THEN %(lease_lost)s ELSE reason END,
    worker = NULL, lease_until = NULL, claim = NULL, updated_at = clock_timestamp()
WHERE status = 'running' AND lease_until < clock_timestamp()
"""

_CLAIM_SQL = """
UPDATE public.earthx_display_import i
SET status = 'running', attempts = i.attempts + 1, worker = %(worker)s, reason = NULL, claim = %(claim)s,
    lease_until = clock_timestamp() + make_interval(secs => %(lease)s), updated_at = clock_timestamp()
WHERE i.dataset_id = (
    SELECT dataset_id FROM public.earthx_display_import
    WHERE status = 'queued' AND requested_at <= clock_timestamp()
    ORDER BY requested_at, dataset_id
    LIMIT 1
    FOR UPDATE SKIP LOCKED
)
RETURNING i.dataset_id, i.profile, i.version, i.source, i.host, i.attempts, i.claim::text, i.types
"""


def claim(conn: psycopg.Connection, *, worker: str, lease_seconds: float) -> Import | None:
    """The next import, now owned by ``worker``; ``None`` when nothing waits.

    Leases that ran out are handled first: the import goes back to the queue, or fails as ``lease_lost`` after its last
    attempt. ``SKIP LOCKED`` lets two workers claim side by side without taking the same row.
    """
    with conn.transaction():
        conn.execute(_EXPIRE_SQL, {"max_attempts": MAX_ATTEMPTS, "lease_lost": _LEASE_LOST})
        row = conn.execute(_CLAIM_SQL, {"worker": worker, "lease": lease_seconds, "claim": uuid.uuid4()}).fetchone()
    return None if row is None else Import(*row)


def _own(conn: psycopg.Connection, job: Import, assignments: str, parameters: Mapping[str, object]) -> bool:
    """``UPDATE ... SET assignments`` of the row, only while ``job``'s attempt owns it and its version is the asked one."""
    row = conn.execute(
        f"""
        UPDATE public.earthx_display_import SET {assignments}, updated_at = clock_timestamp()
        WHERE dataset_id = %(dataset)s AND version = %(version)s AND claim = %(claim)s::uuid AND status = 'running'
        RETURNING 1
        """,
        {"dataset": job.dataset_id, "version": job.version, "claim": job.claim, **parameters},
    ).fetchone()
    return row is not None


def heartbeat(conn: psycopg.Connection, job: Import, lease_seconds: float) -> bool:
    """Renew the lease; ``False`` if this attempt no longer owns the import."""
    return _own(
        conn, job, "lease_until = clock_timestamp() + make_interval(secs => %(lease)s)", {"lease": lease_seconds}
    )


_DONE_FIELDS = (
    "outcome",
    "check_reason",
    "geometry",
    "features",
    "source_bytes",
    "columns_dropped",
    "west",
    "south",
    "east",
    "north",
    "min_zoom",
    "max_zoom",
    "seconds",
    "peak_mb",
)


def finish_done(conn: psycopg.Connection, job: Import, result: Mapping[str, object], *, checked_at: datetime) -> bool:
    """Close the import as ``done`` with the numbers of its result; ``False`` if this attempt no longer owns it. The
    ``detail`` of the result (pages, features read, the number the service named, features dropped) goes into the row's
    ``detail``, which a failure of an earlier attempt must not leave behind.

    ``checked_at`` is the time the source was read, the ``checked-at`` of the uploaded files. The check constraints of the
    table refuse a result that misses a number or names a code of the wrong shape.
    """
    if checked_at.tzinfo is None:
        raise ValueError("checked_at must be timezone-aware")
    missing = [name for name in _DONE_FIELDS if name not in result]
    if missing:
        raise ValueError(f"the result of an import misses {', '.join(missing)}")
    counts = result.get("detail") or ()
    if not isinstance(counts, (list, tuple)) or len(counts) > MAX_DETAIL or not all(_COUNT_DETAIL.match(str(c)) for c in counts):
        raise ValueError("a passed import names its numbers as details of whole numbers, at most 16 of them")
    assignments = ", ".join(f"{name} = %({name})s" for name in _DONE_FIELDS)
    return _own(
        conn,
        job,
        f"status = 'done', worker = NULL, lease_until = NULL, claim = NULL, reason = NULL, detail = %(detail)s, "
        f"checked_at = %(checked_at)s, "
        f"confirmed_at = NULL, {assignments}",
        {"checked_at": checked_at, "detail": list(counts) or None, **{name: result[name] for name in _DONE_FIELDS}},
    )


def finish_failed(conn: psycopg.Connection, job: Import, code: str, detail: tuple[str, ...] = ()) -> bool:
    """Close the attempt with a short code: back to the queue for a :data:`RETRYABLE` one with an attempt left, else
    ``failed``; ``False`` if this attempt no longer owns the import."""
    if not _CODE.match(code):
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


def release(conn: psycopg.Connection, job: Import, reason: str | None = None) -> bool:
    """Give the import back without using up its attempt: the worker stops, or holds it back with ``reason``
    (``store_full``, which the step counts while the import waits; the next claim clears it)."""
    if reason is not None and not _CODE.match(reason):
        raise ValueError("a reason is a code of lowercase letters, digits and '_'")
    return _own(
        conn,
        job,
        "status = 'queued', attempts = attempts - 1, worker = NULL, lease_until = NULL, claim = NULL,"
        " reason = %(reason)s",
        {"reason": reason},
    )


def to_extend(conn: psycopg.Connection) -> list[tuple[str, str, datetime]]:
    """Imports whose source the step confirmed after the files were read, while an extension is still allowed
    (adr/0032 §5.3): dataset id, version and the time of the confirmation."""
    rows = conn.execute(
        """
        SELECT dataset_id, version, confirmed_at FROM public.earthx_display_import
        WHERE status = 'done' AND outcome = 'passed' AND confirmed_at > checked_at AND checked_at > clock_timestamp() - %(window)s
        ORDER BY checked_at, dataset_id
        """,
        {"window": EXTEND_WINDOW},
    ).fetchall()
    return [(row[0], row[1], row[2]) for row in rows]


def mark_extended(conn: psycopg.Connection, dataset_id: str, version: str, confirmed_at: datetime) -> bool:
    """The files of this version now carry ``confirmed_at``; ``False`` if the row moved on meanwhile."""
    row = conn.execute(
        """
        UPDATE public.earthx_display_import SET checked_at = %(confirmed)s, updated_at = clock_timestamp()
        WHERE dataset_id = %(dataset)s AND version = %(version)s AND status = 'done' AND checked_at < %(confirmed)s
        RETURNING 1
        """,
        {"dataset": dataset_id, "version": version, "confirmed": confirmed_at},
    ).fetchone()
    return row is not None


def expired(conn: psycopg.Connection) -> list[tuple[str, str]]:
    """Imports whose files are past their term (adr/0039 §5.2) and can no longer be extended: dataset id and version.
    Only a passed import has files; a failed check uploaded none and stays as the finding of its version.

    The complement of :func:`to_extend` past the term, so that no row stays ``done`` after its files went."""
    rows = conn.execute(
        """
        SELECT dataset_id, version FROM public.earthx_display_import
        WHERE status = 'done' AND outcome = 'passed' AND checked_at < clock_timestamp() - %(term)s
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
        UPDATE public.earthx_display_import SET status = 'expired', updated_at = clock_timestamp()
        WHERE dataset_id = %(dataset)s AND version = %(version)s AND status = 'done'
          AND (%(gone)s OR (checked_at < clock_timestamp() - %(term)s
               AND NOT (confirmed_at > checked_at AND checked_at > clock_timestamp() - %(window)s)))
        RETURNING 1
        """,
        {"dataset": dataset_id, "version": version, "term": DISPLAY_TTL, "window": EXTEND_WINDOW, "gone": gone},
    ).fetchone()
    return row is not None
