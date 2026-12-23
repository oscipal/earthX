"""The table imports of the display way, as SQL on `earthx_table_import` (A21c PR 2; plan §8.3; migration 061).

The same pattern as the vector imports (:mod:`earthx.jobs.display_imports`, whose attempts, codes and details it shares):
the step `harvest-display` writes the request (``catalog.table_imports``), this module claims, renews, closes and upkeeps
it. `jobs` imports no `catalog`, so the table is touched with SQL here. Every function takes a connection in autocommit.

**What differs from the vector imports:** one file per version (``values.json.gz``, A21c), the country of the source that
the reader reads the keys in, and the numbers of the match as the result: the set and stand the keys hit, the areas, the
rows of another level and, as details, those of a level that rests (``resting:12``, F40) and the cause of repeated keys
(``repeats:breakdown``, F37).
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime

import psycopg

from earthx.jobs.display_imports import MAX_ATTEMPTS, MAX_DETAIL, RETRY_AFTER, RETRYABLE, is_code, is_detail
from earthx.objectstore.display import DISPLAY_TTL
from earthx.objectstore.overviews import EXTEND_WINDOW

__all__ = [
    "DONE_FIELDS",
    "TableImport",
    "claim",
    "expired",
    "finish_done",
    "finish_failed",
    "heartbeat",
    "is_result_detail",
    "mark_expired",
    "mark_extended",
    "release",
    "to_extend",
    "twin",
]

_LEASE_LOST = "lease_lost"
#: The details of a closed import: rows of a level that rests, the cause of repeated keys, the measures dropped as
#: constant, the shape of the keys (form, length and number, best share per level in percent) and an import taken from
#: another entry with the same address and version; never a key or a name.
_RESULT_DETAIL = re.compile(
    r"^(resting:[0-9]{1,9}|repeats:(periods|breakdown|copy|dimensions)|constant:[0-9]{1,3}"
    r"|form:(strict|repairable|none)|keylen:[0-9]{1,2}:[0-9]{1,9}|share:[a-z_]{2,32}:[0-9]{1,3}|reused)$"
)
#: The numbers of a closed import, as the columns of migration 061 name them.
DONE_FIELDS = (
    "outcome", "check_reason", "format", "boundary_set", "boundary_stand", "regions", "matched", "rows_other_level",
    "measures", "periods", "west", "south", "east", "north", "source_bytes", "seconds", "peak_mb", "layout_print",
    "recipe",
)
#: The longest layout print the table holds (migration 066, A28).
MAX_PRINT_CHARS = 4096
#: The layout codes of A28 (:data:`earthx.catalog.table_recipes.LAYOUT_CODES`): the supervisor imports no core and no
#: catalog, a test holds the two together.
LAYOUT_CODES = frozenset({
    "no_region_key", "layout_unknown", "key_breakdown", "extra_dimension", "key_duplicate", "too_few_areas",
    "keys_unmatched",
})


def is_result_detail(value: object) -> bool:
    """Whether ``value`` has the shape of a detail of a closed import."""
    return isinstance(value, str) and bool(_RESULT_DETAIL.match(value))


@dataclass(frozen=True, slots=True)
class TableImport:
    """One table import, claimed by one attempt. ``source`` is the checked address; it is never logged."""

    dataset_id: str
    version: str
    source: str
    host: str
    country: str
    attempt: int
    claim: str


_EXPIRE_SQL = """
UPDATE public.earthx_table_import
SET status = CASE WHEN attempts >= %(max_attempts)s THEN 'failed' ELSE 'queued' END,
    reason = CASE WHEN attempts >= %(max_attempts)s THEN %(lease_lost)s ELSE reason END,
    worker = NULL, lease_until = NULL, claim = NULL, updated_at = clock_timestamp()
WHERE status = 'running' AND lease_until < clock_timestamp()
"""

_CLAIM_SQL = """
UPDATE public.earthx_table_import i
SET status = 'running', attempts = i.attempts + 1, worker = %(worker)s, reason = NULL, claim = %(claim)s,
    lease_until = clock_timestamp() + make_interval(secs => %(lease)s), updated_at = clock_timestamp()
WHERE i.dataset_id = (
    SELECT dataset_id FROM public.earthx_table_import
    WHERE status = 'queued' AND requested_at <= clock_timestamp()
    ORDER BY requested_at, dataset_id
    LIMIT 1
    FOR UPDATE SKIP LOCKED
)
RETURNING i.dataset_id, i.version, i.source, i.host, i.country, i.attempts, i.claim::text
"""


def claim(conn: psycopg.Connection, *, worker: str, lease_seconds: float) -> TableImport | None:
    """The next import, now owned by ``worker``; ``None`` when nothing waits. Leases that ran out go back to the queue
    first, or fail as ``lease_lost`` after the last attempt."""
    with conn.transaction():
        conn.execute(_EXPIRE_SQL, {"max_attempts": MAX_ATTEMPTS, "lease_lost": _LEASE_LOST})
        row = conn.execute(_CLAIM_SQL, {"worker": worker, "lease": lease_seconds, "claim": uuid.uuid4()}).fetchone()
    return None if row is None else TableImport(*row)


def _own(conn: psycopg.Connection, job: TableImport, assignments: str, parameters: Mapping[str, object]) -> bool:
    row = conn.execute(
        f"""
        UPDATE public.earthx_table_import SET {assignments}, updated_at = clock_timestamp()
        WHERE dataset_id = %(dataset)s AND version = %(version)s AND claim = %(claim)s::uuid AND status = 'running'
        RETURNING 1
        """,
        {"dataset": job.dataset_id, "version": job.version, "claim": job.claim, **parameters},
    ).fetchone()
    return row is not None


def heartbeat(conn: psycopg.Connection, job: TableImport, lease_seconds: float) -> bool:
    """Renew the lease; ``False`` if this attempt no longer owns the import."""
    return _own(conn, job, "lease_until = clock_timestamp() + make_interval(secs => %(lease)s)", {"lease": lease_seconds})


def finish_done(conn: psycopg.Connection, job: TableImport, result: Mapping[str, object], *, checked_at: datetime) -> bool:
    """Close the import as ``done`` with the numbers of its result (:data:`DONE_FIELDS`, ``detail``); ``False`` if this
    attempt no longer owns it. The check constraints of the table refuse a result of the wrong shape."""
    if checked_at.tzinfo is None:
        raise ValueError("checked_at must be timezone-aware")
    missing = [name for name in DONE_FIELDS if name not in result]
    if missing:
        raise ValueError(f"the result of a table import misses {', '.join(missing)}")
    detail = result.get("detail") or ()
    if not isinstance(detail, (list, tuple)) or len(detail) > MAX_DETAIL or not all(map(is_result_detail, detail)):
        raise ValueError("the details of a table import are counts of resting rows and the cause of repeats")
    assignments = ", ".join(f"{name} = %({name})s" for name in DONE_FIELDS)
    return _own(
        conn,
        job,
        "status = 'done', worker = NULL, lease_until = NULL, claim = NULL, reason = NULL, detail = %(detail)s, "
        f"checked_at = %(checked_at)s, confirmed_at = NULL, {assignments}",
        {"checked_at": checked_at, "detail": list(detail) or None, **{name: result[name] for name in DONE_FIELDS}},
    )


def finish_failed(
    conn: psycopg.Connection, job: TableImport, code: str, detail: tuple[str, ...] = (), *,
    layout_print: str | None = None,
) -> bool:
    """Close the attempt with a short code: back to the queue for a retryable one with an attempt left, else
    ``failed``; ``False`` if this attempt no longer owns the import. ``layout_print`` is the print of a file the reader
    refused for its layout (A28); any other ending clears it, as the layout of the file is then not known."""
    if not is_code(code):
        raise ValueError("a failure code is a short name of lowercase letters, digits and underscores")
    if len(detail) > MAX_DETAIL or not all(is_detail(item) for item in detail):
        raise ValueError("a detail is a short token, at most 16 of them")
    if layout_print is not None and not 0 < len(layout_print) <= MAX_PRINT_CHARS:
        raise ValueError("a layout print has 1 to 4096 characters")
    again = code in RETRYABLE and job.attempt < MAX_ATTEMPTS
    return _own(
        conn,
        job,
        "status = %(status)s, reason = %(code)s, detail = %(detail)s, worker = NULL, lease_until = NULL, claim = NULL, "
        "layout_print = %(layout_print)s, recipe = NULL, "
        "requested_at = CASE WHEN %(again)s THEN clock_timestamp() + %(retry_after)s ELSE requested_at END",
        {"status": "queued" if again else "failed", "code": code, "again": again, "retry_after": RETRY_AFTER,
         "detail": list(detail) or None, "layout_print": layout_print},
    )


@dataclass(frozen=True, slots=True)
class Twin:
    """A closed import of another entry with the same address and version (A3): its numbers and when it read the file."""

    dataset_id: str
    version: str
    result: Mapping[str, object]
    checked_at: datetime


def twin(conn: psycopg.Connection, job: TableImport) -> Twin | None:
    """The newest import of another entry that read the same address in the same version and closed with a result
    (``done``, passed or failed its check), or ``None``: the file need not be fetched a second time (A3, Otto
    21.12.2026). An import that ended with a code is no twin; its table is fetched again. Nor is one refused for its
    layout before it had a print (A28): ``catalog-load`` asked for it again, and its print would be missing twice."""
    row = conn.execute(
        f"""
        SELECT dataset_id, version, checked_at, detail, {", ".join(DONE_FIELDS)} FROM public.earthx_table_import
        WHERE source = %(source)s AND version = %(version)s AND dataset_id <> %(dataset)s AND status = 'done'
          AND NOT (check_reason = ANY(%(layout)s) AND layout_print IS NULL)
        ORDER BY checked_at DESC, dataset_id LIMIT 1
        """,
        {"source": job.source, "version": job.version, "dataset": job.dataset_id, "layout": sorted(LAYOUT_CODES)},
    ).fetchone()
    if row is None:
        return None
    dataset_id, version, checked_at, detail, *numbers = row
    result: dict[str, object] = dict(zip(DONE_FIELDS, numbers, strict=True))
    result["detail"] = [item for item in (detail or []) if item != "reused"] + ["reused"]
    return Twin(dataset_id, version, result, checked_at)


def release(
    conn: psycopg.Connection, job: TableImport, reason: str | None = None, *, detail: tuple[str, ...] = (),
    after_seconds: float = 0.0,
) -> bool:
    """Give the import back without using up its attempt (shutdown, ``store_full``, or a host whose turn did not come:
    B4), due again ``after_seconds`` from now so that the imports behind it go first."""
    if reason is not None and not is_code(reason):
        raise ValueError("a reason is a code of lowercase letters, digits and '_'")
    if len(detail) > MAX_DETAIL or not all(is_detail(item) for item in detail):
        raise ValueError("a detail is a short token, at most 16 of them")
    if not 0 <= after_seconds <= 86400:
        raise ValueError("an import is due again within a day")
    return _own(
        conn,
        job,
        "status = 'queued', attempts = attempts - 1, worker = NULL, lease_until = NULL, claim = NULL, "
        "reason = %(reason)s, " + ("detail = %(detail)s, " if detail else "")
        + "requested_at = GREATEST(requested_at, clock_timestamp() + make_interval(secs => %(after)s))",
        {"reason": reason, "detail": list(detail), "after": float(after_seconds)},
    )


def to_extend(conn: psycopg.Connection) -> list[tuple[str, str, datetime]]:
    """Passed imports whose source the step confirmed after the file was written, while an extension is allowed."""
    rows = conn.execute(
        """
        SELECT dataset_id, version, confirmed_at FROM public.earthx_table_import
        WHERE status = 'done' AND outcome = 'passed' AND confirmed_at > checked_at AND checked_at > clock_timestamp() - %(window)s
        ORDER BY checked_at, dataset_id
        """,
        {"window": EXTEND_WINDOW},
    ).fetchall()
    return [(row[0], row[1], row[2]) for row in rows]


def mark_extended(conn: psycopg.Connection, dataset_id: str, version: str, confirmed_at: datetime) -> bool:
    """The file of this version now carries ``confirmed_at``; ``False`` if the row moved on meanwhile."""
    row = conn.execute(
        """
        UPDATE public.earthx_table_import SET checked_at = %(confirmed)s, updated_at = clock_timestamp()
        WHERE dataset_id = %(dataset)s AND version = %(version)s AND status = 'done' AND checked_at < %(confirmed)s
        RETURNING 1
        """,
        {"dataset": dataset_id, "version": version, "confirmed": confirmed_at},
    ).fetchone()
    return row is not None


def expired(conn: psycopg.Connection) -> list[tuple[str, str]]:
    """Passed imports whose file is past its term and can no longer be extended."""
    rows = conn.execute(
        """
        SELECT dataset_id, version FROM public.earthx_table_import
        WHERE status = 'done' AND outcome = 'passed' AND checked_at < clock_timestamp() - %(term)s
          AND NOT (confirmed_at > checked_at AND checked_at > clock_timestamp() - %(window)s)
        ORDER BY checked_at, dataset_id
        """,
        {"term": DISPLAY_TTL, "window": EXTEND_WINDOW},
    ).fetchall()
    return [(row[0], row[1]) for row in rows]


def mark_expired(conn: psycopg.Connection, dataset_id: str, version: str, *, gone: bool = False) -> bool:
    """The file of this version goes (is gone with ``gone``); ``False`` if a confirmation came in meanwhile."""
    row = conn.execute(
        """
        UPDATE public.earthx_table_import SET status = 'expired', updated_at = clock_timestamp()
        WHERE dataset_id = %(dataset)s AND version = %(version)s AND status = 'done'
          AND (%(gone)s OR (checked_at < clock_timestamp() - %(term)s
               AND NOT (confirmed_at > checked_at AND checked_at > clock_timestamp() - %(window)s)))
        RETURNING 1
        """,
        {"dataset": dataset_id, "version": version, "term": DISPLAY_TTL, "window": EXTEND_WINDOW, "gone": gone},
    ).fetchone()
    return row is not None
