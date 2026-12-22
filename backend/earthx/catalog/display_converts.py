"""The display step's side of the raster jobs (A14; docs/plans/anzeige/a14-raster-dateien.md §5.3).

`earthx_display_convert` (migration 049) is the seam between the step (`discovery`, through these functions) and the
worker (`jobs`, with SQL of its own, ``earthx.jobs.display_converts``), as `earthx_display_import` is for the vector
imports (``catalog.display_imports``): the step asks for the job of a version with the way and format of its probe and
the size its ``HEAD`` named, confirms a version it found again at the source (the worker then extends a copy), reads how
a job stands, and takes a passed one into the block: the version, the files of a copy, the extent of the data, the zoom
levels and the values of the display (`earthx_display_raster`, migration 050). The same rules for a new version and for
a failure of the run apply.

No statement here locks a row the worker is working on (the step runs in one long transaction).
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import psycopg
from psycopg.types.json import Jsonb

from earthx.catalog.display_imports import MIN_DAYS_BETWEEN_VERSIONS, TRANSIENT_IMPORT, artifact_of
from earthx.catalog.display_tiles import Bounds

__all__ = [
    "MOVED",
    "REFUSED",
    "TAKEN",
    "ConvertRow",
    "confirm_convert",
    "held_converts",
    "note_newer",
    "read_converts",
    "request_convert",
    "take_convert",
    "take_convert_outcome",
]

#: How :func:`take_convert_outcome` ended: the job is in the block; the job is no longer that version done and passed;
#: the table refused what the job brought.
TAKEN, MOVED, REFUSED = "taken", "moved", "refused"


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
    #: The extent of the data and the zoom levels the job found; the values of its display (``look``, as the child
    #: gives them); the verdict of its deeper check; the format by the first bytes.
    bounds: Bounds | None = None
    min_zoom: int | None = None
    max_zoom: int | None = None
    look: dict[str, Any] | None = None
    deep_outcome: str | None = None
    deep_reason: str | None = None
    format: str = ""
    #: The profile of the entry, and what the worker spent on the job: seconds and peak memory in MB (F7 of A14a, counted
    #: by the run at the first take of a version).
    profile: str = ""
    seconds: float | None = None
    peak_mb: float | None = None


_RESET = """
UPDATE public.earthx_display_convert
SET profile = %(profile)s, version = %(version)s, source = %(source)s, host = %(host)s, mode = %(mode)s,
    format = %(format)s, source_bytes = %(size)s, status = 'queued', attempts = 0, claim = NULL, worker = NULL,
    lease_until = NULL, reason = NULL, detail = NULL, outcome = NULL, check_reason = NULL, deep_outcome = NULL,
    deep_reason = NULL, seconds = NULL, peak_mb = NULL, west = NULL, south = NULL, east = NULL, north = NULL,
    min_zoom = NULL, max_zoom = NULL, look = NULL, checked_at = NULL, confirmed_at = NULL, newer_version = NULL,
    newer_seen_at = NULL, requested_at = now(), updated_at = now()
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
    as the ``HEAD`` named it); what happened: ``requested`` (new; a new version; a copy that expired; a failure of the
    run past ``retry_days``), ``confirmed`` (the same version is done: the worker may extend its copy) or ``kept`` (it
    waits, runs, failed for a reason of its own, or a new version came too soon after the last one)."""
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
    return "confirmed" if confirm_convert(conn, dataset_id, version) else "kept"


def confirm_convert(conn: psycopg.Connection, dataset_id: str, version: str) -> bool:
    """The step found ``version`` again at the source: the worker may extend its copy (adr/0032 §5.3). A newer version it
    had noted for a file read in place is gone with it: the source names the version of the job again."""
    row = conn.execute(
        "UPDATE public.earthx_display_convert SET confirmed_at = now(), updated_at = now(), newer_version = NULL,"
        " newer_seen_at = NULL WHERE dataset_id = %s AND version = %s AND status = 'done' RETURNING 1",
        (dataset_id, version),
    ).fetchone()
    return row is not None


def note_newer(conn: psycopg.Connection, dataset_id: str, version: str) -> bool:
    """The step found ``version`` at the source, a version other than that of the job, and the job of a file read in place
    may not be replaced yet (a new version asks for a job once a week): the block is hidden until the job of the newest
    version passed (F-A14b-3, QS-6). ``False`` for a copy, which stays, for the version of the job itself and for a job the worker is running: its row is
    never locked here (the step runs in one long transaction), and the block of an older version is hidden anyway while a
    job of another version waits or runs; the next run notes the version again."""
    row = conn.execute(
        "UPDATE public.earthx_display_convert SET newer_version = %s, newer_seen_at = now()"
        " WHERE dataset_id = %s AND mode = 'direct' AND version <> %s AND status <> 'running' RETURNING 1",
        (version, dataset_id, version),
    ).fetchone()
    return row is not None


def read_converts(conn: psycopg.Connection, dataset_ids: Collection[str]) -> dict[str, ConvertRow]:
    """The raster job of each of these entries that has one."""
    rows = conn.execute(
        "SELECT dataset_id, version, mode, status, reason, outcome, check_reason, detail, west, south, east, north,"
        " min_zoom, max_zoom, look, deep_outcome, deep_reason, format, profile, seconds, peak_mb"
        " FROM public.earthx_display_convert WHERE dataset_id = ANY(%s)",
        (list(dataset_ids),),
    ).fetchall()
    found = {}
    for row in rows:
        box = row[8:12]
        bounds = None if any(value is None for value in box) else (box[0], box[1], box[2], box[3])
        found[row[0]] = ConvertRow(row[1], row[2], row[3], row[4], row[5], row[6], tuple(row[7] or ()), bounds, row[12],
                                   row[13], row[14], row[15], row[16], row[17], row[18], row[19], row[20])
    return found


def held_converts(conn: psycopg.Connection) -> int:
    """The jobs the worker holds back because ``display/`` is at its cap (reason ``store_full``); as
    ``earthx.jobs.display_converts.STORE_FULL``, which a test holds together with this."""
    return conn.execute(
        "SELECT count(*) FROM public.earthx_display_convert WHERE status = 'queued' AND reason = 'store_full'"
    ).fetchone()[0]


_BLOCK = """
UPDATE public.earthx_listed_display
SET version = %(version)s, artifact = %(artifact)s,
    bounds = ST_MakeEnvelope(%(west)s, %(south)s, %(east)s, %(north)s, 4326),
    min_zoom = %(min_zoom)s, max_zoom = %(max_zoom)s, legend = 'style', checked_at = %(checked_at)s
WHERE dataset_id = %(dataset)s AND kind = 'raster'
RETURNING 1
"""

_VALUES = """
INSERT INTO public.earthx_display_raster (dataset_id, version, mode, format, bands, data_type, nodata, value_scale,
    value_offset, unit, look, rescale_min, rescale_max, colormap, classes)
VALUES (%(dataset)s, %(version)s, %(mode)s, %(format)s, %(bands)s, %(data_type)s, %(nodata)s, %(value_scale)s,
    %(value_offset)s, %(unit)s, %(look)s, %(rescale_min)s, %(rescale_max)s, %(colormap)s, %(classes)s)
"""


def take_convert(conn: psycopg.Connection, dataset_id: str, row: ConvertRow, checked_at: datetime) -> bool:
    """Whether :func:`take_convert_outcome` took the job into the block."""
    return take_convert_outcome(conn, dataset_id, row, checked_at) == TAKEN


def take_convert_outcome(conn: psycopg.Connection, dataset_id: str, row: ConvertRow, checked_at: datetime) -> str:
    """Point the raster block of an entry at a passed job: its version, the files of a copy (none for a direct block),
    the extent of the data, the zoom levels and the values of the display, which replace the row of the block in
    ``earthx_display_raster`` in the same transaction, so that both always carry the version of the block. ``moved``
    where the job is no longer that version done and passed (the worker's upkeep was faster), ``refused`` where the table
    refuses what the job brought (nothing of it stays), else ``taken``.

    As for a vector block, a new version of a visible block takes no new approval (adr/0039 §8.4: only with a passed
    check); its result of the check follows the version and keeps its stack.
    """
    if row.status != "done" or row.outcome != "passed" or row.bounds is None or row.look is None:
        raise ValueError("only a passed job is taken into a block")
    still = conn.execute(
        "SELECT 1 FROM public.earthx_display_convert WHERE dataset_id = %s AND version = %s AND status = 'done'"
        " AND outcome = 'passed'",
        (dataset_id, row.version),
    ).fetchone()
    if still is None:
        return MOVED
    west, south, east, north = row.bounds
    look = row.look
    try:
        with conn.transaction():  # a savepoint: a refused row must not end the transaction of the run
            taken = conn.execute(
                _BLOCK,
                {"dataset": dataset_id, "version": row.version,
                 "artifact": artifact_of(dataset_id, row.version) if row.mode == "convert" else None,
                 "west": west, "south": south, "east": east, "north": north, "min_zoom": row.min_zoom,
                 "max_zoom": row.max_zoom, "checked_at": checked_at},
            ).fetchone()
            if taken is None:
                return MOVED
            conn.execute("DELETE FROM public.earthx_display_raster WHERE dataset_id = %s", (dataset_id,))
            colormap = look.get("colormap")
            conn.execute(
                _VALUES,
                {"dataset": dataset_id, "version": row.version, "mode": row.mode, "format": look["format"],
                 "bands": look["bands"], "data_type": look["data_type"], "nodata": look.get("nodata"),
                 "value_scale": look.get("value_scale"), "value_offset": look.get("value_offset"),
                 "unit": look.get("unit"), "look": look["look"], "rescale_min": look.get("rescale_min"),
                 "rescale_max": look.get("rescale_max"), "colormap": None if colormap is None else Jsonb(colormap),
                 "classes": look.get("classes")},
            )
            conn.execute(
                "UPDATE public.earthx_display_check SET version = %s WHERE dataset_id = %s AND art = 'raster'",
                (row.version, dataset_id),
            )
    except (psycopg.errors.IntegrityError, psycopg.errors.DataError, KeyError, TypeError):
        return REFUSED
    return TAKEN
