"""The display step's side of the table imports (A21c; docs/plans/anzeige/a21-statistik-auf-der-karte.md §8.3, §17).

`earthx_table_import` (migration 061) is the seam between the step (`discovery`, through these functions) and the
worker, which reads the table with the readers of A21b (A21c PR 2). The step asks for the import of a version after the
probe of a table; as with the vector files (``catalog.display_imports``), a new version replaces a request at most once
per :data:`~earthx.catalog.display_imports.MIN_DAYS_BETWEEN_VERSIONS`, and no statement here locks a row the worker is
working on. ``country`` is that of the entry's source, the scheme the worker reads the keys in.

After the guard of a run, a passed import goes into its block (:func:`take_table_import`): the version, the prefix of
``values.json.gz``, the extent of the matched areas and the boundary set and stand they hit (A21c PR 2, plan §8.3).
"""

from __future__ import annotations

import re
from collections.abc import Collection, Iterable
from dataclasses import dataclass
from datetime import datetime

import psycopg

from earthx.catalog.display_imports import MIN_DAYS_BETWEEN_VERSIONS, TRANSIENT_IMPORT, artifact_of
from earthx.catalog.display_tiles import Bounds
from earthx.catalog.table_recipes import LAYOUT_CODES
from earthx.catalog.table_scope import TableScope

__all__ = [
    "MAX_AGAIN",
    "MOVED",
    "REFUSED",
    "TAKEN",
    "TableRow",
    "built_levels",
    "built_sets",
    "confirm_table_import",
    "geo_tables",
    "held_tables",
    "read_table_imports",
    "request_for_recipes",
    "request_table_import",
    "take_table_import",
]

#: How :func:`take_table_import` ended: the import is in the block; it is no longer that version done and passed; the
#: table of blocks refused what it brought.
TAKEN, MOVED, REFUSED = "taken", "moved", "refused"

_COUNTRY = re.compile(r"[A-Z]{2}")

#: A request again: every field of the last import cleared.
_QUEUED = """status = 'queued', attempts = 0, claim = NULL, worker = NULL, lease_until = NULL, reason = NULL,
    detail = NULL, outcome = NULL, check_reason = NULL, format = NULL, boundary_set = NULL, boundary_stand = NULL,
    regions = NULL, matched = NULL, rows_other_level = NULL, measures = NULL, periods = NULL, west = NULL, south = NULL,
    east = NULL, north = NULL, source_bytes = NULL, seconds = NULL, peak_mb = NULL, checked_at = NULL,
    confirmed_at = NULL, layout_print = NULL, recipe = NULL, requested_at = now(), updated_at = now()"""
_RESET = f"""
UPDATE public.earthx_table_import
SET version = %(version)s, source = %(source)s, host = %(host)s, country = %(country)s, {_QUEUED}
WHERE dataset_id = %(dataset)s AND ({{condition}})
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


#: The most imports one run of ``catalog-load`` asks for again (F5, Otto 23.12.2026); the rest waits for the next run.
MAX_AGAIN = 500

# What a run of ``catalog-load`` asks for again (A28, plan §6.2): an import that ended with a layout code without a print
# (once, those from before migration 066), or with a print that a recipe names in another revision than the one tried; a
# recipe tried and unchanged asks for nothing (D1, Otto 23.12.2026).
_LAYOUT_DUE = """
    i.status IN ('failed', 'done')
    AND coalesce(CASE WHEN i.status = 'failed' THEN i.reason ELSE i.check_reason END, '') = ANY(%(codes)s)
    AND (i.layout_print IS NULL OR EXISTS (
        SELECT 1 FROM unnest(%(countries)s::text[], %(prints)s::text[], %(refs)s::text[]) AS r(country, print, ref)
        WHERE r.country = i.country AND r.print = i.layout_print AND i.recipe IS DISTINCT FROM r.ref))
"""
# The due imports of entries the table queue could take at all, the oldest first; the scope decides the rest.
_DUE = f"""
SELECT i.dataset_id, e.state, e.source_id, e.publisher, e.content ->> 'title'
FROM public.earthx_table_import i JOIN public.earthx_listed_entry e ON e.dataset_id = i.dataset_id
WHERE e.state IN ('published', 'not_geodata') AND {_LAYOUT_DUE}
ORDER BY i.updated_at, i.dataset_id
"""
_AGAIN = f"""
WITH due AS (
    SELECT i.dataset_id FROM public.earthx_table_import i
    WHERE i.dataset_id = ANY(%(ids)s) AND {_LAYOUT_DUE}
    FOR UPDATE SKIP LOCKED
)
UPDATE public.earthx_table_import t
SET {_QUEUED}
FROM due WHERE t.dataset_id = due.dataset_id
RETURNING 1
"""


def request_for_recipes(
    conn: psycopg.Connection, recipes: Iterable[tuple[str, str, str]], scope: TableScope, *, limit: int = MAX_AGAIN,
) -> tuple[int, int]:
    """Ask again for the imports a reading recipe may change (A28, plan §6.2, F5): those that ended with a layout code
    and have no print yet, and those whose print a recipe (``country``, ``print``, ``name@revision``) names in a revision
    they were not read with. Only of entries the table queue takes (``scope``, D2): published, or hidden as
    ``not_geodata`` from a statistics office of ``statistics_publishers``, with a title that names a level built in the
    country of the source. Only requests: nothing is fetched here, the worker fetches through ``gateway`` at the
    spacing of every import. At most ``limit`` per run, the oldest first; the number asked for and the number left for
    the next run. Version and address stay, so a file that is gone ends with the code of its fetch."""
    if not 0 < limit <= MAX_AGAIN:
        raise ValueError(f"a run asks again for 1 to {MAX_AGAIN} imports")
    rows = list(recipes)
    values = {"codes": sorted(LAYOUT_CODES), "countries": [r[0] for r in rows], "prints": [r[1] for r in rows],
              "refs": [r[2] for r in rows]}
    due = [row[0] for row in conn.execute(_DUE, values).fetchall()
           if scope.stop(row[1], row[2], row[3], row[4]) is None]
    asked = len(conn.execute(_AGAIN, {**values, "ids": due[:limit]}).fetchall()) if due else 0
    return asked, len(due) - asked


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


def built_sets(conn: psycopg.Connection) -> frozenset[tuple[str, str]]:
    """Every boundary set and stand (``YYYY-MM-DD``) that is built now: a table block needs the one its keys hit (§8.4)."""
    rows = conn.execute(
        "SELECT set_id, to_char(stand, 'YYYY-MM-DD') FROM public.earthx_boundary_set WHERE status = 'built'"
    ).fetchall()
    return frozenset((row[0], row[1]) for row in rows)


@dataclass(frozen=True, slots=True)
class TableRow:
    """How the table import of an entry stands: ``queued``, ``running``, ``done``, ``failed`` or ``expired``."""

    version: str
    status: str
    reason: str | None
    outcome: str | None
    check_reason: str | None
    #: What the worker counted of a failure or a passed table (``resting:N``, ``repeats:breakdown``).
    detail: tuple[str, ...] = ()
    #: The extent of the matched areas and the boundary set and stand (``YYYY-MM-DD``) they hit.
    bounds: Bounds | None = None
    boundary_set: str | None = None
    boundary_stand: str | None = None
    #: The format by the bytes and what the worker spent: seconds and peak memory in MB.
    format: str | None = None
    seconds: float | None = None
    peak_mb: float | None = None


def read_table_imports(conn: psycopg.Connection, dataset_ids: Collection[str]) -> dict[str, TableRow]:
    """The table import of each of these entries that has one."""
    rows = conn.execute(
        "SELECT dataset_id, version, status, reason, outcome, check_reason, detail, west, south, east, north,"
        " boundary_set, to_char(boundary_stand, 'YYYY-MM-DD'), format, seconds, peak_mb"
        " FROM public.earthx_table_import WHERE dataset_id = ANY(%s)",
        (list(dataset_ids),),
    ).fetchall()
    found = {}
    for row in rows:
        box = row[7:11]
        bounds = None if any(value is None for value in box) else (box[0], box[1], box[2], box[3])
        found[row[0]] = TableRow(row[1], row[2], row[3], row[4], row[5], tuple(row[6] or ()), bounds, row[11], row[12],
                                 row[13], row[14], row[15])
    return found


def held_tables(conn: psycopg.Connection) -> int:
    """The tables the worker holds back because ``display/`` is at its cap (reason ``store_full``)."""
    return conn.execute(
        "SELECT count(*) FROM public.earthx_table_import WHERE status = 'queued' AND reason = 'store_full'"
    ).fetchone()[0]


_BLOCK = """
UPDATE public.earthx_listed_display
SET version = %(version)s, artifact = %(artifact)s,
    bounds = ST_MakeEnvelope(%(west)s, %(south)s, %(east)s, %(north)s, 4326),
    boundary_set = %(set)s, boundary_stand = %(stand)s::date, legend = 'style', checked_at = %(checked_at)s
WHERE dataset_id = %(dataset)s AND kind = 'table'
RETURNING 1
"""


def take_table_import(conn: psycopg.Connection, dataset_id: str, row: TableRow, checked_at: datetime) -> str:
    """Point the table block of an entry at a passed import: its version, the prefix of ``values.json.gz``, the extent of
    the matched areas, the boundary set and stand; the result of its check follows the version. ``moved`` where the
    import is no longer that version done and passed (the worker's upkeep was faster), ``refused`` where the table of
    blocks refuses what it brought (nothing of it stays), else ``taken``. A new version of a visible block takes no new
    approval (adr/0039 §8.4: only with a passed check), as for a vector block."""
    if row.status != "done" or row.outcome != "passed" or row.bounds is None or row.boundary_set is None:
        raise ValueError("only a passed import is taken into a block")
    still = conn.execute(
        "SELECT 1 FROM public.earthx_table_import WHERE dataset_id = %s AND version = %s AND status = 'done'"
        " AND outcome = 'passed'",
        (dataset_id, row.version),
    ).fetchone()
    if still is None:
        return MOVED
    west, south, east, north = row.bounds
    try:
        with conn.transaction():  # a savepoint: a refused row must not end the transaction of the run
            taken = conn.execute(
                _BLOCK,
                {"dataset": dataset_id, "version": row.version, "artifact": artifact_of(dataset_id, row.version),
                 "west": west, "south": south, "east": east, "north": north, "set": row.boundary_set,
                 "stand": row.boundary_stand, "checked_at": checked_at},
            ).fetchone()
            if taken is None:
                return MOVED
            conn.execute(
                "UPDATE public.earthx_display_check SET version = %s WHERE dataset_id = %s AND art = 'table'",
                (row.version, dataset_id),
            )
    except (psycopg.errors.IntegrityError, psycopg.errors.DataError):
        return REFUSED
    return TAKEN


def geo_tables(conn: psycopg.Connection, source_id: str) -> frozenset[str]:
    """The entries of ``source_id`` whose table block passed its check with its version and holds its set: the geo
    signal of R-G (A21c, F41), whatever the state of the entry. It lifts the hiding as no geodata and nothing else."""
    rows = conn.execute(
        "SELECT d.dataset_id FROM public.earthx_listed_display d"
        " JOIN public.earthx_listed_entry e ON e.dataset_id = d.dataset_id"
        " JOIN public.earthx_display_check c ON c.dataset_id = d.dataset_id AND c.art = d.art"
        " WHERE e.source_id = %s AND d.kind = 'table' AND d.boundary_set IS NOT NULL AND c.outcome = 'passed'"
        " AND NOT c.guarded AND c.version = d.version",
        (source_id,),
    ).fetchall()
    return frozenset(row[0] for row in rows)
