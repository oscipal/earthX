"""The search for the display blocks of listed entries: Collection Search with ``display`` (adr/0039 A12a; plan
``docs/plans/anzeige/a12-anzeige-in-der-suche.md`` §2.2–§2.6, §3).

A hit is a listed entry with a block that may be served (:func:`~earthx.catalog.display_checks.servable_sql`: the rule of
the tile route, ``paid_offer`` and blocked hosts included) and whose kind is one asked for. An entry has one block per
art (A23): with blocks of two asked kinds it is one hit, and its document names the block of a kind asked for. The area meets the box
``search_extent`` of the block (migration ``046``) through its partial index and is then tested exactly against
``search_area`` (migration ``047``, A12e): the footprint of the entry, else the extent of the source, cut to the region
of the entry; where the extent of the source does not fit the region, the region alone. The period is
that of the entry, and an entry without one stays and is named as one the filter did not apply to (plan §3).

Two orders. **Fit** (``fit``): the overlap of the box and the area over the larger of the two areas, both as rectangles
(for an area without a surface, the smallest box first), then title, then id; used where the area is known and the hits are no more than :attr:`DisplayRules.search_rank_up_to`.
**Title** (``title``): as the catalogue, above that number or without an area. The order is worked out for the first page
and rides in the key of every page after it, so that a page two is in the order of page one. The key of the last hit
is the keyset of the next page; the rank in it is a whole number (a billionth of the fit), so that no float has to come
back the same.

Every value goes to SQL as a parameter. Nothing here logs an area, an id or a key.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal

from earthx.catalog.display import DisplayKind, wms_shown
from earthx.catalog.display_store import listed_display
from earthx.catalog.health_checks import LISTED_HEALTH
from earthx.catalog.listed_search import ALSO_AT, ListedRow

__all__ = [
    "DISPLAY_GROUPS",
    "DisplayFilter",
    "DisplayHit",
    "Order",
    "count_display",
    "display_page",
    "hits_sql",
    "kinds_of",
]

#: What ``display`` names, and the kinds of block each name stands for: ``map`` every map image, ``wms`` the WMS alone
#: (A12e, E2: the search panel asks for these; WMTS gets a name of its own later), ``raster`` the raster files (A14b; the
#: group "Raster" of the Data catalogue). ``vector`` comes with A12c.
DISPLAY_GROUPS: Mapping[str, tuple[str, ...]] = {
    "map": tuple(kind.value for kind in DisplayKind if kind.is_map_image),
    "wms": (DisplayKind.MAP_WMS.value,),
    "raster": (DisplayKind.RASTER.value,),
}

Order = Literal["fit", "title"]

#: The fit as a whole number: a billionth of it.
_FIT_SCALE = 1_000_000_000


def kinds_of(groups: Sequence[str]) -> tuple[str, ...]:
    """The kinds of block the names ``groups`` stand for, each name known (``KeyError`` for any other)."""
    return tuple(sorted({kind for group in groups for kind in DISPLAY_GROUPS[group]}))


@dataclass(frozen=True, slots=True)
class DisplayFilter:
    """One search for blocks: kinds of block, an area as GeoJSON, a period (open ends ``None``), regions (any of),
    a category, entries by id (any of; empty: all) and entries to leave out. ``servable`` is the condition and the parameters of
    :func:`~earthx.catalog.display_checks.servable_sql`."""

    kinds: tuple[str, ...]
    servable: tuple[str, Mapping[str, Any]]
    area: Mapping[str, Any] | None = None
    period: tuple[datetime | None, datetime | None] | None = None
    regions: tuple[str, ...] = field(default_factory=tuple)
    category: str | None = None
    ids: tuple[str, ...] = field(default_factory=tuple)
    #: Entries that are none: the ids of the full entries. A listed row with such an id is superseded at the next
    #: catalogue load; until then the full entry wins, as in the page of the catalogue.
    exclude: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True, slots=True)
class DisplayHit:
    """A hit: the entry as a listed row, and its fit as a whole number (``0`` in the order of titles)."""

    row: ListedRow
    fit: int


_AREA = (
    "a AS MATERIALIZED (SELECT g, ST_XMin(g) AS x0, ST_YMin(g) AS y0, ST_XMax(g) AS x1, ST_YMax(g) AS y1 "
    "FROM (SELECT ST_SetSRID(ST_GeomFromGeoJSON(%(area)s::text), 4326) AS g) s)"
)

_BLOCK_AREA = (
    "((ST_XMax(d.search_extent) - ST_XMin(d.search_extent)) * (ST_YMax(d.search_extent) - ST_YMin(d.search_extent)))"
)

#: The overlap of two rectangles over the larger of their areas. A rectangle of the block is its ``search_extent``. For an
#: area without a surface (a point, a line) the overlap is none for every block, and the smallest extent comes first
#: (Otto, 02.12.2026, A12a-F3 = 2): ``1 / (1 + area)``, so that a block of no area is 1 and a larger one less.
_FIT = f"""round(CASE WHEN (a.x1 - a.x0) * (a.y1 - a.y0) > 0
        THEN greatest(0, least(ST_XMax(d.search_extent), a.x1) - greatest(ST_XMin(d.search_extent), a.x0))
             * greatest(0, least(ST_YMax(d.search_extent), a.y1) - greatest(ST_YMin(d.search_extent), a.y0))
             / greatest({_BLOCK_AREA}, (a.x1 - a.x0) * (a.y1 - a.y0))
        ELSE 1 / (1 + {_BLOCK_AREA}) END * {_FIT_SCALE})::bigint"""


def hits_sql(where: DisplayFilter) -> tuple[str, str, dict[str, Any]]:
    """The ``WITH`` (the area, if any), the ``FROM … WHERE`` of the hits, and their parameters; the plan of a search is
    the plan of ``EXPLAIN {prefix}SELECT 1 {tail}``."""
    condition, params = where.servable
    parts = [condition, "d.kind = ANY(%(kinds)s::text[])"]
    params = {**params, "kinds": list(where.kinds)}
    source = "public.earthx_listed_display d JOIN public.earthx_listed_entry e ON e.dataset_id = d.dataset_id"
    prefix = ""
    if where.area is not None:
        prefix = f"WITH {_AREA} "
        source = f"a, {source}"
        # The index of the box first; then the exact test against the area of the block (A12e: the footprint or the
        # extent of the source, cut to the region of the entry).
        parts.append("d.search_extent && a.g AND ST_Intersects(d.search_area, a.g)")
        params["area"] = json.dumps(where.area)
    if where.category is not None:
        parts.append("e.category = %(category)s")
        params["category"] = where.category
    if where.period is not None:
        parts.append("(e.time_span IS NULL OR e.time_span && tstzrange(%(since)s, %(until)s, '[]'))")
        params["since"], params["until"] = where.period
    if where.regions:
        parts.append("e.regions && %(regions)s::text[]")
        params["regions"] = list(where.regions)
    if where.exclude:
        parts.append("d.dataset_id <> ALL(%(exclude)s::text[])")
        params["exclude"] = list(where.exclude)
    if where.ids:
        parts.append("d.dataset_id = ANY(%(ids)s::text[])")
        params["ids"] = list(where.ids)
    return prefix, f"FROM {source} WHERE " + " AND ".join(f"({part})" for part in parts), params


async def count_display(conn: Any, where: DisplayFilter, *, cap: int) -> int:
    """How many entries ``where`` finds, counted up to ``cap`` at most: an entry with blocks of two asked kinds is one."""
    prefix, tail, params = hits_sql(where)
    statement = f"{prefix}SELECT count(*) FROM (SELECT d.dataset_id {tail} GROUP BY d.dataset_id LIMIT %(cap)s) AS hits"
    async with conn.cursor() as cur:
        await cur.execute(statement, {**params, "cap": cap})
        row = await cur.fetchone()
    return int(row[0])


async def display_page(
    conn: Any, where: DisplayFilter, *, order: Order, after: tuple[int, str, str] | None, limit: int
) -> list[DisplayHit]:
    """At most ``limit`` hits in ``order`` after the key ``after`` (fit, title, id; the fit is ``0`` in the order of
    titles). ``fit`` needs an area."""
    if order == "fit" and where.area is None:
        raise ValueError("the order by fit needs an area")
    prefix, tail, params = hits_sql(where)
    fit = _FIT if order == "fit" else "0::bigint"
    keyset = ""
    if after is not None:
        params["after_fit"], params["after_title"], params["after_id"] = after
        keyset = (
            " WHERE (h.fit < %(after_fit)s OR (h.fit = %(after_fit)s AND (h.sort_title, h.dataset_id) > "
            "(%(after_title)s, %(after_id)s)))"
            if order == "fit"
            else " WHERE (h.sort_title, h.dataset_id) > (%(after_title)s, %(after_id)s)"
        )
    # The keys of the page first; the documents only for them (as ``listed_page``). An entry with blocks of two asked
    # kinds is one hit, with the better fit of the two (A23), and its document names the block of a kind asked for.
    document = listed_display(wms=wms_shown(), wanted=True, servable=where.servable[0])
    statement = (
        f"{prefix}SELECT e.sort_title, e.dataset_id, "
        "e.content || jsonb_build_object('earthx:regions', to_jsonb(e.regions)) || "
        + ALSO_AT + " || " + LISTED_HEALTH + " || " + document
        + ", e.time_span IS NULL, page.fit FROM ("
        "SELECT h.dataset_id, h.fit FROM (SELECT DISTINCT ON (b.dataset_id) b.sort_title, b.dataset_id, b.fit FROM "
        f"(SELECT e.sort_title, e.dataset_id, {fit} AS fit {tail}) b ORDER BY b.dataset_id, b.fit DESC) h{keyset} "
        "ORDER BY h.fit DESC, h.sort_title, h.dataset_id LIMIT %(limit)s) AS page "
        "JOIN public.earthx_listed_entry e USING (dataset_id) ORDER BY page.fit DESC, e.sort_title, e.dataset_id"
    )
    async with conn.cursor() as cur:
        await cur.execute(statement, {**params, "limit": limit})
        rows = await cur.fetchall()
    timed = where.period is not None
    return [DisplayHit(ListedRow(row[0], row[1], row[2], timed and row[3]), int(row[4])) for row in rows]
