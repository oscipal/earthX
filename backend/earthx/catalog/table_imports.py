"""The display step's side of the table imports (A21c; docs/plans/anzeige/a21-statistik-auf-der-karte.md §8.3, §17).

`earthx_table_import` (migration 061) is the seam between the step (`discovery`, through these functions) and the
worker, which reads the table with the readers of A21b (A21c PR 2). The step asks for the import of a version after the
probe of a table; as with the vector files (``catalog.display_imports``), a new version replaces a request at most once
per :data:`~earthx.catalog.display_imports.MIN_DAYS_BETWEEN_VERSIONS`, and no statement here locks a row the worker is
working on. ``country`` is that of the entry's source, the scheme the worker reads the keys in.
"""

from __future__ import annotations

import re

import psycopg

from earthx.catalog.display_imports import MIN_DAYS_BETWEEN_VERSIONS, TRANSIENT_IMPORT

__all__ = ["built_levels", "confirm_table_import", "request_table_import"]

_COUNTRY = re.compile(r"[A-Z]{2}")

_RESET = """
UPDATE public.earthx_table_import
SET version = %(version)s, source = %(source)s, host = %(host)s, country = %(country)s,
    status = 'queued', attempts = 0, claim = NULL, worker = NULL, lease_until = NULL, reason = NULL, detail = NULL,
    outcome = NULL, check_reason = NULL, format = NULL, boundary_set = NULL, boundary_stand = NULL, regions = NULL,
    matched = NULL, rows_other_level = NULL, measures = NULL, periods = NULL, west = NULL, south = NULL, east = NULL,
    north = NULL, source_bytes = NULL, seconds = NULL, peak_mb = NULL, checked_at = NULL, confirmed_at = NULL,
    requested_at = now(), updated_at = now()
WHERE dataset_id = %(dataset)s AND ({condition})
RETURNING 1
"""

# A new version, once the row is old enough; files that expired; a transient failure after `retry_days`.
_NEW_VERSION = """version <> %(version)s AND (status = 'expired'
    OR coalesce(CASE WHEN status = 'done' THEN checked_at END, requested_at)
       < now() - make_interval(days => %(between)s))"""
_SAME_AGAIN = """version = %(version)s AND (status = 'expired'
    OR (status = 'failed' AND reason = ANY(%(transient)s) AND updated_at < now() - make_interval(days => %(retry)s)))"""


def request_table_import(
    conn: psycopg.Connection, dataset_id: str, *, version: str, source: str, host: str, country: str,
    retry_days: int = 7,
) -> str:
    """Ask for the import of ``version`` of a table; what happened: ``requested`` (new; a new version; files that
    expired; a transient failure past ``retry_days``), ``confirmed`` (the same version is done) or ``kept`` (it waits,
    runs, failed for a reason of its own, or a new version came too soon after the last one)."""
    if not _COUNTRY.fullmatch(country):
        raise ValueError("country is an ISO 3166-1 code of two capital letters")
    values = {"dataset": dataset_id, "version": version, "source": source, "host": host, "country": country,
              "between": MIN_DAYS_BETWEEN_VERSIONS, "retry": retry_days, "transient": sorted(TRANSIENT_IMPORT)}
    inserted = conn.execute(
        "INSERT INTO public.earthx_table_import (dataset_id, version, source, host, country, status)"
        " VALUES (%(dataset)s, %(version)s, %(source)s, %(host)s, %(country)s, 'queued')"
        " ON CONFLICT (dataset_id) DO NOTHING RETURNING 1",
        values,
    ).fetchone()
    if inserted is not None:
        return "requested"
    for condition in (_NEW_VERSION, _SAME_AGAIN):
        if conn.execute(_RESET.format(condition=condition), values).fetchone() is not None:
            return "requested"
    return "confirmed" if confirm_table_import(conn, dataset_id, version) else "kept"


def confirm_table_import(conn: psycopg.Connection, dataset_id: str, version: str) -> bool:
    """The step found ``version`` again at the source: the worker may extend its files (adr/0032 §5.3)."""
    row = conn.execute(
        "UPDATE public.earthx_table_import SET confirmed_at = now(), updated_at = now()"
        " WHERE dataset_id = %s AND version = %s AND status = 'done' RETURNING 1",
        (dataset_id, version),
    ).fetchone()
    return row is not None


def built_levels(conn: psycopg.Connection) -> list[tuple[str, str]]:
    """The country and level of every boundary set that is built (``earthx_boundary_set``, A21a): the levels a table can
    be matched to (F31)."""
    rows = conn.execute(
        "SELECT DISTINCT country, level FROM public.earthx_boundary_set WHERE status = 'built' ORDER BY 1, 2"
    ).fetchall()
    return [(row[0], row[1]) for row in rows]
