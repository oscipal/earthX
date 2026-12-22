"""The display step's side of the vector imports (adr/0039 §5.2, §8.4; A4, docs/plans/anzeige/a4-vektor.md §3.2).

`earthx_display_import` (migration 044) is the seam between the step (`discovery`, through these functions) and the
worker (`jobs`, with SQL of its own, ``earthx.jobs.display_imports``). The step asks for an import of a version, confirms
a version it found again at the source (the worker then extends its files), reads how an import ended, and takes a passed
one into the block: its files (``artifact``), the extent of its data and its zoom levels.

No statement here locks a row the worker is working on: the step runs in one long transaction, and a lock on a running
import would hold the worker's heartbeat until the step commits. A running import is only ever replaced by a new
version, and only once per :data:`MIN_DAYS_BETWEEN_VERSIONS`.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime

import psycopg
from psycopg.types.json import Jsonb

from earthx.catalog.display_tiles import Bounds

__all__ = [
    "CONFIRM_AFTER_DAYS",
    "MIN_DAYS_BETWEEN_VERSIONS",
    "COUNT_DETAILS",
    "SERVICE_COUNTS",
    "SERVICE_NUMBERS",
    "SERVICE_VERSION_LENGTH",
    "TRANSIENT_IMPORT",
    "ImportRow",
    "artifact_of",
    "confirm_import",
    "count_service_rows",
    "held_by_store",
    "read_imports",
    "request_import",
    "service_import_counts",
    "take_import",
]

#: A visible vector block is due for its check this long after its files were last confirmed: before the 30 days of the
#: files run out (adr/0039 §5.2), not only at the rotation of ``recheck_days``.
CONFIRM_AFTER_DAYS = 20
#: A new version replaces a request at most this often: a download that dates itself now, or an ETag that differs per
#: node, would otherwise ask for a new import at every look (review of A4).
MIN_DAYS_BETWEEN_VERSIONS = 7
#: Failures of a run, not of the file (``earthx.jobs.display_imports.RETRYABLE``; `catalog` may not import `jobs`, a test
#: holds the two together). After its last attempt such an import is asked again once ``retry_days`` passed.
TRANSIENT_IMPORT = frozenset(
    {
        "child_crashed", "disk_space", "host_busy", "host_resting", "lease_lost", "memory_limit", "stalled", "time_limit",
        "timeout", "tool_failed", "unknown", "unreachable", "upload_failed", "readback_failed", "http_429", "http_500",
        "http_502", "http_503", "http_504", "http_5xx",
    }
)


#: The numbers of the pages of a feature service and of what the conversion dropped, as details of an import
#: (``earthx.jobs.display_imports`` takes only these as whole numbers; a test holds the two together): the report counts
#: them per host and does not list them as notes (A4b F14, F16).
COUNT_DETAILS = frozenset({"pages", "read", "matched", "dup", "dropped"})
#: The version of a feature service is 16 hex digits (``discovery.feature_capabilities.service_version``); a renewal of
#: its import after the longest age (F6) adds ``r`` and a number: new files at the same description, so that the files of
#: the visible block stay until the new import passed (the worker deletes the files of a version before it uploads them).
SERVICE_VERSION_LENGTH = 16
#: What the report names of the numbers of a feature service's imports, as German label and key of ``count_service_rows``.
SERVICE_NUMBERS = (("Seiten", "pages"), ("gelesen", "read"), ("Lücke", "gap"), ("Doppelte", "dup"), ("verworfen", "dropped"))
#: The keys of ``count_service_rows`` that are sums of numbers, not imports by state.
SERVICE_COUNTS = COUNT_DETAILS | {"gap"}


def artifact_of(dataset_id: str, version: str) -> str:
    """The prefix of a version's files in the object store, as ``earthx.objectstore.display`` writes it and the check of
    ``earthx_listed_display.artifact`` (migration 042) wants it."""
    return f"display/{dataset_id}/{version}/"


@dataclass(frozen=True, slots=True)
class ImportRow:
    """How the import of an entry stands: ``queued``, ``running``, ``done``, ``failed`` or ``expired``."""

    version: str
    status: str
    reason: str | None
    outcome: str | None
    check_reason: str | None
    bounds: Bounds | None
    min_zoom: int | None
    max_zoom: int | None
    #: What the worker counted of a failure (``ext:.gdb``, ``ctype:text/html``, ``rule:root`` …), and of a feature service
    #: the numbers of its pages and of what was dropped (``pages:12``, ``read:1200``, ``matched:1200``, ``dup:2``,
    #: ``dropped:5``; ``COUNT_DETAILS``).
    detail: tuple[str, ...] = ()
    #: When the import was last asked for: not moved by a confirmation, so the age of the files' content (A4b F6).
    requested_at: datetime | None = None
    #: The host of the source, for the report of the pages per host (A4b F14).
    host: str = ""


_RESET = """
UPDATE public.earthx_display_import
SET profile = %(profile)s, version = %(version)s, source = %(source)s, host = %(host)s,
    types = coalesce(%(types)s::jsonb, CASE WHEN source = %(source)s THEN types END),
    status = 'queued', attempts = 0, claim = NULL, worker = NULL, lease_until = NULL, reason = NULL, detail = NULL,
    outcome = NULL, check_reason = NULL, confirmed_at = NULL, requested_at = now(), updated_at = now()
WHERE dataset_id = %(dataset)s AND ({condition})
RETURNING 1
"""

# A new version, once the row is old enough; files that expired; a transient failure after `retry_days`.
_NEW_VERSION = """version <> %(version)s AND (status = 'expired'
    OR coalesce(CASE WHEN status = 'done' THEN checked_at END, requested_at)
       < now() - make_interval(days => %(between)s))"""
_SAME_AGAIN = """version = %(version)s AND (status = 'expired'
    OR (status = 'failed' AND reason = ANY(%(transient)s) AND updated_at < now() - make_interval(days => %(retry)s)))"""


def request_import(
    conn: psycopg.Connection, dataset_id: str, *, profile: str, version: str, source: str, host: str,
    retry_days: int = 7, types: Mapping[str, str] | None = None,
) -> str:
    """Ask for the import of ``version``; what happened: ``requested`` (new; a new version; files that expired; a
    transient failure past ``retry_days``), ``confirmed`` (the same version is done: the worker may extend its files) or
    ``kept`` (it waits, runs, failed for a reason of its own, or a new version came too soon after the last one).
    ``types``: the label of each type of a block of all types of a WFS (A24b, migration 062); without them a request for
    the same source keeps the labels it has."""
    values = {"dataset": dataset_id, "profile": profile, "version": version, "source": source, "host": host,
              "types": Jsonb(dict(types)) if types else None, "between": MIN_DAYS_BETWEEN_VERSIONS,
              "retry": retry_days, "transient": sorted(TRANSIENT_IMPORT)}
    inserted = conn.execute(
        "INSERT INTO public.earthx_display_import (dataset_id, profile, version, source, host, types, status)"
        " VALUES (%(dataset)s, %(profile)s, %(version)s, %(source)s, %(host)s, %(types)s, 'queued')"
        " ON CONFLICT (dataset_id) DO NOTHING RETURNING 1",
        values,
    ).fetchone()
    if inserted is not None:
        return "requested"
    for condition in (_NEW_VERSION, _SAME_AGAIN):
        if conn.execute(_RESET.format(condition=condition), values).fetchone() is not None:
            return "requested"
    return "confirmed" if confirm_import(conn, dataset_id, version) else "kept"


def confirm_import(conn: psycopg.Connection, dataset_id: str, version: str) -> bool:
    """The step found ``version`` again at the source: the worker may extend its files (adr/0032 §5.3)."""
    row = conn.execute(
        "UPDATE public.earthx_display_import SET confirmed_at = now(), updated_at = now()"
        " WHERE dataset_id = %s AND version = %s AND status = 'done' RETURNING 1",
        (dataset_id, version),
    ).fetchone()
    return row is not None


def read_imports(conn: psycopg.Connection, dataset_ids: Collection[str]) -> dict[str, ImportRow]:
    """The import of each of these entries that has one."""
    rows = conn.execute(
        """
        SELECT dataset_id, version, status, reason, outcome, check_reason, west, south, east, north, min_zoom, max_zoom,
               detail, requested_at, host
        FROM public.earthx_display_import WHERE dataset_id = ANY(%s)
        """,
        (list(dataset_ids),),
    ).fetchall()
    found = {}
    for row in rows:
        box = row[6:10]
        bounds = None if any(value is None for value in box) else (box[0], box[1], box[2], box[3])
        found[row[0]] = ImportRow(row[1], row[2], row[3], row[4], row[5], bounds, row[10], row[11], tuple(row[12] or ()),
                                  row[13], row[14])
    return found


def count_service_rows(rows: Iterable[tuple[str, str, str | None, Sequence[str] | None]]) -> dict[str, Counter[str]]:
    """What the imports of feature services stand at, per host, from rows ``(host, status, reason, detail)`` (A4b F14):
    the imports by their state (``done``, ``failed:<reason>``, ``queued`` …), the sums of ``pages``, ``read``,
    ``matched``, ``dup`` and ``dropped`` the worker counted, and ``gap``: what the count of the service named more than
    the pages held (``matched`` less ``read``, where an import counted both). Numbers only, no address, id or title."""
    hosts: dict[str, Counter[str]] = {}
    for host, status, reason, detail in rows:
        counts = hosts.setdefault(host or "unknown", Counter())
        counts[f"failed:{reason or 'import_failed'}" if status == "failed" else status] += 1
        numbers: dict[str, int] = {}
        for item in detail or ():
            name, _, value = item.partition(":")
            if name in COUNT_DETAILS and re.fullmatch(r"[0-9]{1,12}", value):
                numbers[name] = int(value)
        for name, value in numbers.items():
            counts[name] += value
        # An import that stopped at duplicates read only the pages up to them: what it did not read is no gap.
        if "matched" in numbers and "read" in numbers and "dup" not in numbers:
            counts["gap"] += max(0, numbers["matched"] - numbers["read"])
    return hosts


def service_import_counts(conn: psycopg.Connection, profile: str = "vector-service") -> dict[str, Counter[str]]:
    """:func:`count_service_rows` of the imports of the profile of the feature services as they stand now."""
    rows = conn.execute(
        "SELECT host, status, reason, detail FROM public.earthx_display_import WHERE profile = %s", (profile,)
    ).fetchall()
    return count_service_rows(rows)


def held_by_store(conn: psycopg.Connection) -> int:
    """The imports the worker holds back because ``display/`` is at its cap (reason ``store_full``, F11 of the A4b
    plan); as ``earthx.jobs.display_import.STORE_FULL``, which a test holds together with this."""
    return conn.execute(
        "SELECT count(*) FROM public.earthx_display_import WHERE status = 'queued' AND reason = 'store_full'"
    ).fetchone()[0]


def take_import(conn: psycopg.Connection, dataset_id: str, row: ImportRow, checked_at: datetime) -> bool:
    """Point the vector block of an entry at a passed import: its version and files, the extent of its data and its zoom
    levels; ``False`` where the import is no longer that version done (the worker's upkeep was faster).

    A new version of a visible block takes no new approval (adr/0039 §8.4: only with a passed check). Its result of the
    check follows the version and keeps its stack and the licence and publisher of that stack, so that Otto's
    ``revoked_on`` still reaches it and a change of licence or publisher since is still seen (review of A4).
    """
    if row.status != "done" or row.outcome != "passed" or row.bounds is None:
        raise ValueError("only a passed import is taken into a block")
    west, south, east, north = row.bounds
    still = conn.execute(
        "SELECT 1 FROM public.earthx_display_import WHERE dataset_id = %s AND version = %s AND status = 'done'"
        " AND outcome = 'passed'",
        (dataset_id, row.version),
    ).fetchone()
    if still is None:
        return False
    taken = conn.execute(
        """
        UPDATE public.earthx_listed_display
        SET version = %(version)s, artifact = %(artifact)s,
            bounds = ST_MakeEnvelope(%(west)s, %(south)s, %(east)s, %(north)s, 4326),
            min_zoom = %(min_zoom)s, max_zoom = %(max_zoom)s, legend = 'style', checked_at = %(checked_at)s
        WHERE dataset_id = %(dataset)s AND kind = 'vector'
        RETURNING 1
        """,
        {"dataset": dataset_id, "version": row.version, "artifact": artifact_of(dataset_id, row.version),
         "west": west, "south": south, "east": east, "north": north, "min_zoom": row.min_zoom,
         "max_zoom": row.max_zoom, "checked_at": checked_at},
    ).fetchone()
    if taken is None:
        return False
    conn.execute(
        "UPDATE public.earthx_display_check SET version = %s WHERE dataset_id = %s AND art = 'vector'",
        (row.version, dataset_id),
    )
    return True
