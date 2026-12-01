"""The display step's side of the vector imports (adr/0039 §5.2, §8.4; A4, docs/plans/anzeige/a4-vektor.md §3.2).

`earthx_display_import` (migration 044) is the seam between the step (`discovery`, through these functions) and the
worker (`jobs`, with SQL of its own, ``earthx.jobs.display_imports``). The step asks for an import of a version, confirms
a version it found again at the source (the worker then extends its files), reads how an import ended, and takes a passed
one into the block: its files (``artifact``), the extent of its data and its zoom levels.
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime

import psycopg

from earthx.catalog.display_tiles import Bounds

__all__ = ["ImportRow", "artifact_of", "confirm_import", "read_imports", "request_import", "take_import"]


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


def request_import(
    conn: psycopg.Connection, dataset_id: str, *, profile: str, version: str, source: str, host: str
) -> str:
    """Ask for the import of ``version``; what happened: ``requested`` (new, a new version, or files that expired),
    ``confirmed`` (the same version is done: the worker may extend its files) or ``kept`` (the same version waits, runs
    or failed for a reason of its own; abort rule 17 counts that at the check).

    A new version takes the row from an attempt that still runs: its version no longer matches, so it writes nothing.
    """
    with conn.transaction():
        old = conn.execute(
            "SELECT version, status FROM public.earthx_display_import WHERE dataset_id = %s FOR UPDATE", (dataset_id,)
        ).fetchone()
        values = {"dataset": dataset_id, "profile": profile, "version": version, "source": source, "host": host}
        if old is None:
            conn.execute(
                "INSERT INTO public.earthx_display_import (dataset_id, profile, version, source, host, status)"
                " VALUES (%(dataset)s, %(profile)s, %(version)s, %(source)s, %(host)s, 'queued')",
                values,
            )
            return "requested"
        if old[0] != version or old[1] == "expired":
            conn.execute(
                """
                UPDATE public.earthx_display_import
                SET profile = %(profile)s, version = %(version)s, source = %(source)s, host = %(host)s,
                    status = 'queued', attempts = 0, claim = NULL, worker = NULL, lease_until = NULL, reason = NULL,
                    outcome = NULL, check_reason = NULL, confirmed_at = NULL, requested_at = now(), updated_at = now()
                WHERE dataset_id = %(dataset)s
                """,
                values,
            )
            return "requested"
        if old[1] == "done":
            return "confirmed" if confirm_import(conn, dataset_id, version) else "kept"
        return "kept"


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
        SELECT dataset_id, version, status, reason, outcome, check_reason, west, south, east, north, min_zoom, max_zoom
        FROM public.earthx_display_import WHERE dataset_id = ANY(%s)
        """,
        (list(dataset_ids),),
    ).fetchall()
    found = {}
    for row in rows:
        box = row[6:10]
        bounds = None if any(value is None for value in box) else (box[0], box[1], box[2], box[3])
        found[row[0]] = ImportRow(row[1], row[2], row[3], row[4], row[5], bounds, row[10], row[11])
    return found


def take_import(conn: psycopg.Connection, dataset_id: str, row: ImportRow, checked_at: datetime) -> bool:
    """Point the vector block of an entry at a passed import: its version and files, the extent of its data and its zoom
    levels. A new version of a visible block takes no new approval (adr/0039 §8.4: only with a passed check)."""
    if row.status != "done" or row.outcome != "passed" or row.bounds is None:
        raise ValueError("only a passed import is taken into a block")
    west, south, east, north = row.bounds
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
    return taken is not None
