"""The display step's side of the raster jobs (A14; docs/plans/anzeige/a14-raster-dateien.md §5.3).

`earthx_display_convert` (migration 049) is the seam between the step (`discovery`, through these functions) and the
worker (`jobs`, with SQL of its own, A14a PR 2), as `earthx_display_import` is for the vector imports
(``catalog.display_imports``): the step asks for the job of a version with the way and format of its probe and the size
its ``HEAD`` named, and reads how a job stands. The same rules for a new version and for a failure of the run apply.

No statement here locks a row the worker is working on (the step runs in one long transaction).
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass

import psycopg

from earthx.catalog.display_imports import MIN_DAYS_BETWEEN_VERSIONS, TRANSIENT_IMPORT

__all__ = ["ConvertRow", "read_converts", "request_convert"]


@dataclass(frozen=True, slots=True)
class ConvertRow:
    """How the raster job of an entry stands: ``queued``, ``running``, ``done``, ``failed`` or ``expired``."""

    version: str
    mode: str
    status: str
    reason: str | None
    outcome: str | None
    check_reason: str | None
    #: What the worker counted of a failure.
    detail: tuple[str, ...] = ()


_RESET = """
UPDATE public.earthx_display_convert
SET profile = %(profile)s, version = %(version)s, source = %(source)s, host = %(host)s, mode = %(mode)s,
    format = %(format)s, source_bytes = %(size)s, status = 'queued', attempts = 0, claim = NULL, worker = NULL,
    lease_until = NULL, reason = NULL, detail = NULL, outcome = NULL, check_reason = NULL, deep_outcome = NULL,
    deep_reason = NULL, seconds = NULL, peak_mb = NULL, west = NULL, south = NULL, east = NULL, north = NULL,
    min_zoom = NULL, max_zoom = NULL, look = NULL, checked_at = NULL, confirmed_at = NULL, requested_at = now(), updated_at = now()
WHERE dataset_id = %(dataset)s AND ({condition})
RETURNING 1
"""

# As for the vector imports (``catalog.display_imports``): a new version once the row is old enough; a copy that
# expired; a failure of the run after ``retry_days``.
_NEW_VERSION = """version <> %(version)s AND (status = 'expired'
    OR coalesce(CASE WHEN status = 'done' THEN checked_at END, requested_at)
       < now() - make_interval(days => %(between)s))"""
_SAME_AGAIN = """version = %(version)s AND (status = 'expired'
    OR (status = 'failed' AND reason = ANY(%(transient)s) AND updated_at < now() - make_interval(days => %(retry)s)))"""


def request_convert(
    conn: psycopg.Connection, dataset_id: str, *, profile: str, version: str, source: str, host: str, mode: str,
    format_: str, size: int | None, retry_days: int = 7,
) -> str:
    """Ask for the raster job of ``version`` (``mode`` ``direct`` or ``convert``, ``format_`` by the first bytes, ``size``
    as the ``HEAD`` named it); what happened: ``requested`` or ``kept`` (it waits, runs, is done, failed for a reason of
    its own, or a new version came too soon after the last one)."""
    values = {"dataset": dataset_id, "profile": profile, "version": version, "source": source, "host": host,
              "mode": mode, "format": format_, "size": size, "between": MIN_DAYS_BETWEEN_VERSIONS, "retry": retry_days,
              "transient": sorted(TRANSIENT_IMPORT)}
    inserted = conn.execute(
        "INSERT INTO public.earthx_display_convert (dataset_id, profile, version, source, host, mode, format,"
        " source_bytes, status)"
        " VALUES (%(dataset)s, %(profile)s, %(version)s, %(source)s, %(host)s, %(mode)s, %(format)s, %(size)s, 'queued')"
        " ON CONFLICT (dataset_id) DO NOTHING RETURNING 1",
        values,
    ).fetchone()
    if inserted is not None:
        return "requested"
    for condition in (_NEW_VERSION, _SAME_AGAIN):
        if conn.execute(_RESET.format(condition=condition), values).fetchone() is not None:
            return "requested"
    return "kept"


def read_converts(conn: psycopg.Connection, dataset_ids: Collection[str]) -> dict[str, ConvertRow]:
    """The raster job of each of these entries that has one."""
    rows = conn.execute(
        "SELECT dataset_id, version, mode, status, reason, outcome, check_reason, detail"
        " FROM public.earthx_display_convert WHERE dataset_id = ANY(%s)",
        (list(dataset_ids),),
    ).fetchall()
    return {row[0]: ConvertRow(row[1], row[2], row[3], row[4], row[5], row[6], tuple(row[7] or ())) for row in rows}
