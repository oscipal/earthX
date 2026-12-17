"""T-C: the search for display blocks in Postgres (migration ``046``; adr/0039 A12a; plan
``docs/plans/anzeige/a12-anzeige-in-der-suche.md`` §2.2–§2.6, §3).

Invented rows under ``example.org`` on the rolled-back connection of the tests, read through a small async face of that
connection. The licence classes come from a made-up catalogue, so that no grade of Otto's changes what these tests
expect.
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import replace
from datetime import UTC, datetime
from itertools import product

import psycopg
import pytest

from earthx.catalog.display import DisplayRules
from earthx.catalog.display_checks import servable_blocks, servable_sql
from earthx.catalog.display_search import (
    DISPLAY_GROUPS,
    DisplayFilter,
    count_display,
    display_page,
    hits_sql,
    kinds_of,
)
from earthx.catalog.display_store import apply_search_extents
from earthx.catalog.schema import MIGRATIONS_DIR, apply_migrations
from tests.integration.display_rows import BAVARIA, OFF, ON, TERMS, area_of, block, entry, shown
from tests.integration.listed_rows import AsyncFace, insert_row


def _filter(*, rules: DisplayRules = OFF, blocked: frozenset[str] = frozenset(), groups: tuple[str, ...] = ("map",),
            **values: object) -> DisplayFilter:
    return DisplayFilter(kinds_of(groups), servable_sql(TERMS, rules, blocked), **values)  # type: ignore[arg-type]


#: The outlines as they are, no growth by a tolerance.
_FLAT = {"state": 0.0, "subdivision": 0.0}


def _areas(conn: psycopg.Connection, countries: dict[str, str | None] | None = None, tolerances: dict[str, float] = _FLAT) -> int:
    """What ``catalog-load`` writes of the search areas; the number of blocks written."""
    return apply_search_extents(conn, countries or {}, tolerances).written


def _ids(conn: psycopg.Connection, where: DisplayFilter, *, order: str = "title", limit: int = 1000) -> list[str]:
    _areas(conn)
    hits = asyncio.run(display_page(AsyncFace(conn), where, order=order, after=None, limit=limit))  # type: ignore[arg-type]
    return [hit.row.dataset_id for hit in hits]


# --- search_extent: what catalog-load writes ---------------------------------------------------------------------------


def _extent(conn: psycopg.Connection, dataset_id: str) -> tuple[float, ...] | None:
    return conn.execute(
        "SELECT ST_XMin(search_extent), ST_YMin(search_extent), ST_XMax(search_extent), ST_YMax(search_extent) "
        "FROM public.earthx_listed_display WHERE dataset_id = %s AND search_extent IS NOT NULL",
        (dataset_id,),
    ).fetchone()


def test_the_extent_is_the_envelope_of_the_footprint_else_the_bounds_of_the_source(conn: psycopg.Connection) -> None:
    shown(conn, "own", bbox=(11.0, 48.0, 12.0, 49.0), bounds=(5.0, 45.0, 15.0, 55.0))
    shown(conn, "borrowed", bbox=None, bounds=(8.0, 47.0, 9.0, 48.0))
    shown(conn, "nothing", bbox=None, bounds=None)
    assert _areas(conn) == 2
    assert _extent(conn, "own") == (11.0, 48.0, 12.0, 49.0)
    assert _extent(conn, "borrowed") == (8.0, 47.0, 9.0, 48.0)
    assert _extent(conn, "nothing") is None


def test_only_a_row_whose_value_changes_is_written(conn: psycopg.Connection) -> None:
    shown(conn, "own", bbox=(11.0, 48.0, 12.0, 49.0))
    assert _areas(conn) == 1
    assert _areas(conn) == 0
    conn.execute(
        "UPDATE public.earthx_listed_entry SET footprint = ST_MakeEnvelope(1, 2, 3, 4, 4326) WHERE dataset_id = 'own'"
    )
    assert _areas(conn) == 1
    assert _extent(conn, "own") == (1.0, 2.0, 3.0, 4.0)


def test_the_first_load_after_the_migration_fills_every_block_not_only_changed_ones(conn: psycopg.Connection) -> None:
    """Blocks that exist before the migration have no value: one load writes all of them, whatever their state, and the
    next writes none (A12a-F5)."""
    shown(conn, "visible", bbox=(11.0, 48.0, 12.0, 49.0))
    shown(conn, "review", state="display_review", approved=False)
    shown(conn, "hidden", state="display_hidden")
    shown(conn, "borrowed", bbox=None, bounds=(8.0, 47.0, 9.0, 48.0), tier="display_unmodified", licence="lic-k5")
    shown(conn, "nothing", bbox=None, bounds=None)
    conn.execute("UPDATE public.earthx_listed_display SET search_extent = NULL")
    assert _areas(conn) == 4
    missing = conn.execute(
        "SELECT dataset_id FROM public.earthx_listed_display WHERE search_extent IS NULL ORDER BY 1"
    ).fetchall()
    assert missing == [("nothing",)]
    assert _areas(conn) == 0


def test_the_extent_of_a_polygon_footprint_is_its_envelope(conn: psycopg.Connection) -> None:
    shown(conn, "own", bbox=(11.0, 48.0, 12.0, 49.0))
    conn.execute(
        "UPDATE public.earthx_listed_entry SET footprint = ST_GeomFromText('POLYGON((0 0, 4 0, 2 3, 0 0))', 4326) "
        "WHERE dataset_id = 'own'"
    )
    _areas(conn)
    assert _extent(conn, "own") == (0.0, 0.0, 4.0, 3.0)


_SHAPE = """
    SELECT (SELECT array_agg(column_name || ':' || data_type ORDER BY column_name) FROM information_schema.columns
            WHERE table_schema = 'public' AND table_name = 'earthx_listed_display'),
           (SELECT array_agg(indexdef ORDER BY indexname) FROM pg_indexes
            WHERE schemaname = 'public' AND tablename = 'earthx_listed_display')
"""


def test_the_migration_goes_back_and_forth(conn: psycopg.Connection) -> None:
    shape = conn.execute(_SHAPE).fetchone()
    assert any("search_extent" in column for column in shape[0])
    conn.execute((MIGRATIONS_DIR / "down" / "046_display_search_extent.sql").read_text(encoding="utf-8"))
    assert not any("search_extent" in column for column in conn.execute(_SHAPE).fetchone()[0])
    assert conn.execute("SELECT 1 FROM public.earthx_migrations WHERE version = '046'").fetchone() is None
    assert apply_migrations(conn) == ("046",)
    assert conn.execute(_SHAPE).fetchone() == shape


# --- The index: chosen by the planner where only a few of many entries have a visible block ---------------------------


def test_the_planner_reads_the_visible_blocks_through_the_index_of_the_extent(conn: psycopg.Connection) -> None:
    """10 % of 30 000 entries have a visible block, spread over 6° × 9° (plan §2.5, shrunk): a city is found by the
    partial index on ``search_extent`` and not by a walk over the footprints of every published entry. Plans, no times."""
    insert_row(conn, "seed")
    conn.execute(
        """
        INSERT INTO public.earthx_listed_entry (dataset_id, source_id, source_key, state, content, content_sha256,
            sort_title, footprint, regions, keywords, data_kind, category, account, delivery, publisher, link_host,
            license_ref)
        SELECT format('s%s', lpad(i::text, 6, '0')), 'src', i::text, 'published',
               jsonb_build_object('title', 'Synthetic ' || i), md5(i::text), 'synthetic ' || lpad(i::text, 6, '0'),
               ST_MakeEnvelope(x, y, x + 0.1, y + 0.05, 4326), ARRAY['DE'], ARRAY['synthetic'], 'service', 'other',
               'none', 'download', 'pub', 'example.org', 'lic-k1'
        FROM (SELECT i, 6 + (i::bigint * 7919 % 6000) / 1000.0 AS x, 46 + (i::bigint * 104729 % 9000) / 1000.0 AS y
              FROM generate_series(1, 30000) AS i) g
        """
    )
    conn.execute(
        """
        INSERT INTO public.earthx_listed_display (dataset_id, kind, endpoint, layer, format, version, bounds, min_zoom,
            max_zoom, checked_at, tier, state, approved_on)
        SELECT e.dataset_id, 'map_wms', 'https://maps.example.org/ows', 'l', 'image/png', 'v1', ST_Envelope(e.footprint),
               0, 18, now(), 'display',
               CASE WHEN right(e.dataset_id, 1) = '0' THEN 'display_visible' ELSE 'display_review' END,
               CASE WHEN right(e.dataset_id, 1) = '0' THEN DATE '2026-11-30' END
        FROM public.earthx_listed_entry e WHERE e.dataset_id LIKE 's%'
        """
    )
    _areas(conn)
    conn.execute("ANALYZE public.earthx_listed_entry")
    conn.execute("ANALYZE public.earthx_listed_display")
    where = _filter(area=area_of(8.0, 48.0, 8.12, 48.08))
    prefix, tail, params = hits_sql(where)
    plan = "\n".join(
        row[0] for row in conn.execute(f"EXPLAIN {prefix}SELECT 1 {tail}", params).fetchall()  # noqa: S608
    )
    assert "earthx_listed_display_search_extent_idx" in plan, plan
    assert "earthx_listed_entry_footprint_idx" not in plan, plan


# --- What is a hit: the rule of the tile route ------------------------------------------------------------------------


def test_a_hit_is_a_block_that_may_be_served(conn: psycopg.Connection) -> None:
    shown(conn, "ok")
    shown(conn, "in-review", state="display_review", approved=False)
    shown(conn, "hidden", state="display_hidden")
    shown(conn, "no-approval", approved=False, state="display_review")
    shown(conn, "entry-in-review")
    conn.execute("UPDATE public.earthx_listed_entry SET state = 'blocked' WHERE dataset_id = 'entry-in-review'")
    shown(conn, "no-licence", licence=None)
    shown(conn, "unknown-licence", licence="lic-unknown")
    shown(conn, "k6", licence="lic-k6")
    assert _ids(conn, _filter()) == ["ok"]


@pytest.mark.parametrize("rules", [OFF, ON], ids=["no paid offer", "paid offer"])
def test_the_search_finds_exactly_what_the_tile_route_serves(conn: psycopg.Connection, rules: DisplayRules) -> None:
    """Every combination of licence classes, kinds and tiers: the one rule of ``servable_blocks`` and the SQL of the
    search agree (plan §2.2: the search must not find a block whose tile is a ``404``)."""
    refs = ["lic-k1", "lic-k3", "lic-k4", "lic-k5", "lic-k6", "lic-k1+lic-k5", "lic-k1+lic-k6", "lic-k3+lic-k4",
            "lic-k4+lic-k5", "lic-unknown", "lic-k1+lic-unknown"]
    ids = []
    for number, (ref, kind, tier) in enumerate(product(refs, ("map_wms", "map_wmts", "vector"), ("display", "display_unmodified"))):
        if kind == "vector" and tier == "display_unmodified":
            continue  # the table refuses it: K5 is for map images only
        dataset_id = f"e{number:03d}"
        shown(conn, dataset_id, licence=ref, kind=kind, tier=tier, bounds=None if kind == "vector" else BAVARIA)
        ids.append(dataset_id)
    served = servable_blocks(conn, TERMS, rules, frozenset())
    wanted = sorted(i for i, art in served if art == "map")
    assert wanted, "the combinations hold blocks that may be served"
    assert sorted(_ids(conn, _filter(rules=rules))) == wanted
    assert len(wanted) < len(ids)


@pytest.mark.parametrize("rules", [OFF, ON], ids=["no paid offer", "paid offer"])
def test_while_wms_is_off_the_search_and_the_tile_route_serve_no_wms_and_agree(
    conn: psycopg.Connection, rules: DisplayRules
) -> None:
    """A20: ``show_wms`` false leaves every WMS block out of both rules, whatever its licence and tier; the other map
    images stay."""
    shown(conn, "wms")
    shown(conn, "wms-k5", licence="lic-k5", tier="display_unmodified")
    shown(conn, "wmts", kind="map_wmts")
    shown(conn, "vector", kind="vector", bounds=None, bbox=BAVARIA)
    quiet = replace(rules, show_wms=False)
    assert sorted(i for i, _ in servable_blocks(conn, TERMS, quiet, frozenset())) == ["vector", "wmts"]
    assert _ids(conn, _filter(rules=quiet, groups=("map",))) == ["wmts"]
    assert _ids(conn, _filter(rules=quiet, groups=("wms",))) == []
    assert sorted(_ids(conn, _filter(rules=rules, groups=("wms",)))) == ["wms", "wms-k5"]


def test_a_blocked_host_is_no_hit(conn: psycopg.Connection) -> None:
    shown(conn, "free", host="maps.example.org")
    shown(conn, "blocked", host="blocked.example.org")
    shown(conn, "blocked-upper", host="Blocked.Example.org")
    shown(conn, "blocked-port", host="blocked.example.org:8443")
    shown(conn, "other-subdomain", host="www.blocked.example.org")
    blocked = frozenset({"blocked.example.org"})
    assert sorted(_ids(conn, _filter(blocked=blocked))) == ["free", "other-subdomain"]
    served = servable_blocks(conn, TERMS, OFF, blocked)
    assert sorted(i for i, _ in served) == ["free", "other-subdomain"]


def test_an_address_the_gateway_refuses_is_no_hit_as_it_is_no_block_to_serve(conn: psycopg.Connection) -> None:
    shown(conn, "free")
    shown(conn, "ip", host="203.0.113.7")
    shown(conn, "one-label", host="intranet")
    shown(conn, "dotted-root", host="maps.example.org.")
    served = servable_blocks(conn, TERMS, OFF, frozenset())
    assert sorted(i for i, _ in served) == ["dotted-root", "free"]
    assert _ids(conn, _filter()) == ["dotted-root", "free"]


def test_a_blocked_host_in_unicode_is_no_hit_either(conn: psycopg.Connection) -> None:
    shown(conn, "umlaut", host="kärnten.example.org")
    shown(conn, "free")
    blocked = frozenset({"xn--krnten-bua.example.org"})
    assert _ids(conn, _filter(blocked=blocked)) == ["free"]
    assert sorted(i for i, _ in servable_blocks(conn, TERMS, OFF, blocked)) == ["free"]


def test_only_the_kinds_asked_for_are_hits(conn: psycopg.Connection) -> None:
    shown(conn, "wms", kind="map_wms")
    shown(conn, "vector", kind="vector", bounds=None, bbox=BAVARIA)
    assert _ids(conn, _filter()) == ["wms"]
    assert kinds_of(("map",)) == tuple(sorted(DISPLAY_GROUPS["map"]))
    with pytest.raises(KeyError):
        kinds_of(("vector",))  # A12c


# --- The area -----------------------------------------------------------------------------------------------------------


def test_an_entry_with_a_footprint_is_met_by_its_footprint_and_one_without_by_the_extent_of_the_source(
    conn: psycopg.Connection,
) -> None:
    # The source says Germany; the footprint of the entry is Bavaria only (the check let it through).
    shown(conn, "footprint-in", bbox=BAVARIA, bounds=(5.9, 47.3, 15.0, 55.0))
    # The footprint is Bavaria, the extent of the source is Berlin: a search in Berlin finds nothing of it.
    shown(conn, "footprint-elsewhere", bbox=BAVARIA, bounds=(13.0, 52.3, 13.8, 52.7))
    # No footprint: the extent of the source is all there is (F2 = 1).
    shown(conn, "no-footprint", bbox=None, bounds=(13.0, 52.3, 13.8, 52.7))
    assert _ids(conn, _filter(area=area_of(11.3, 48.25, 11.4, 48.3))) == ["footprint-elsewhere", "footprint-in"]
    assert _ids(conn, _filter(area=area_of(13.3, 52.4, 13.4, 52.5))) == ["no-footprint"]
    assert _ids(conn, _filter(area=area_of(0.0, 0.0, 1.0, 1.0))) == []


def test_an_entry_whose_footprint_lies_outside_its_bounds_is_found_by_the_footprint(conn: psycopg.Connection) -> None:
    """Why the index is not on ``bounds`` (plan §2.5a point 4)."""
    shown(conn, "moved", bbox=(11.0, 48.0, 12.0, 49.0), bounds=(2.0, 40.0, 3.0, 41.0))
    assert _ids(conn, _filter(area=area_of(11.4, 48.4, 11.5, 48.5))) == ["moved"]
    assert _ids(conn, _filter(area=area_of(2.4, 40.4, 2.5, 40.5))) == []


def test_a_box_without_a_footprint_is_met_exactly_not_by_its_corners(conn: psycopg.Connection) -> None:
    shown(conn, "no-footprint", bbox=None, bounds=(0.0, 0.0, 10.0, 10.0))
    elbow = {"type": "Polygon", "coordinates": [[[20, 0], [30, 0], [30, 30], [0, 30], [0, 20], [20, 20], [20, 0]]]}
    # The corner of the box of this area reaches into the box of the entry, the area itself does not.
    assert _ids(conn, _filter(area={"type": "Polygon", "coordinates": [[[8, 12], [12, 12], [12, 30], [8, 30], [8, 12]]]})) == []
    assert _ids(conn, _filter(area=elbow)) == []


def test_no_area_finds_every_block(conn: psycopg.Connection) -> None:
    shown(conn, "a")
    shown(conn, "b", bbox=None, bounds=None)  # a block with no extent at all is a hit without an area
    assert _ids(conn, _filter()) == ["a", "b"]


@pytest.mark.parametrize(
    "area", [{"type": "Point", "coordinates": [11.4, 48.3]},
             {"type": "LineString", "coordinates": [[11.3, 48.3], [11.5, 48.3]]}], ids=["point", "line"],
)
def test_an_area_without_a_surface_puts_the_smallest_extent_first(conn: psycopg.Connection, area: dict) -> None:
    """Otto, 02.12.2026 (A12a-F3 = 2): no overlap to measure, so the most exact service goes first, then the title."""
    big, small = (10.0, 47.0, 13.0, 50.0), (11.3, 48.2, 11.5, 48.4)
    shown(conn, "big", bbox=big, bounds=big)
    shown(conn, "small-b", bbox=small, bounds=small)
    shown(conn, "small-a", bbox=small, bounds=small)
    shown(conn, "elsewhere", bbox=(100.0, 10.0, 101.0, 11.0), bounds=(100.0, 10.0, 101.0, 11.0))
    assert _ids(conn, _filter(area=area), order="fit") == ["small-a", "small-b", "big"]
    hits = asyncio.run(display_page(AsyncFace(conn), _filter(area=area), order="fit", after=None, limit=10))  # type: ignore[arg-type]
    assert hits[0].fit > hits[2].fit > 0
    # And a page after the first walks on in the same order.
    after = (hits[0].fit, hits[0].row.sort_title, hits[0].row.dataset_id)
    rest = asyncio.run(display_page(AsyncFace(conn), _filter(area=area), order="fit", after=after, limit=10))  # type: ignore[arg-type]
    assert [hit.row.dataset_id for hit in rest] == ["small-b", "big"]


# --- The period, regions, category, ids ------------------------------------------------------------------------------


def test_an_entry_without_a_period_stays_and_is_named(conn: psycopg.Connection) -> None:
    shown(conn, "timed-in", span="[2019-01-01, 2023-12-31]")
    shown(conn, "timed-out", span="[2001-01-01, 2002-12-31]")
    shown(conn, "open-end", span="[2020-01-01,)")
    shown(conn, "no-period", span=None)
    where = _filter(period=(datetime(2022, 1, 1, tzinfo=UTC), datetime(2022, 12, 31, tzinfo=UTC)))
    _areas(conn)
    hits = asyncio.run(display_page(AsyncFace(conn), where, order="title", after=None, limit=10))  # type: ignore[arg-type]
    assert [(hit.row.dataset_id, hit.row.period_ignored) for hit in hits] == [
        ("no-period", True), ("open-end", False), ("timed-in", False),
    ]
    assert asyncio.run(count_display(AsyncFace(conn), where, cap=10)) == 3  # type: ignore[arg-type]


def test_regions_category_and_ids_keep_the_hits(conn: psycopg.Connection) -> None:
    entry(conn, "by", bbox=BAVARIA, title="Entry by", regions=("DE", "DE-BY"), category="water")
    block(conn, "by")
    entry(conn, "be", bbox=BAVARIA, title="Entry be", regions=("DE", "DE-BE"), category="traffic")
    block(conn, "be")
    assert _ids(conn, _filter(regions=("DE-BY",))) == ["by"]
    assert _ids(conn, _filter(regions=("DE",))) == ["be", "by"]
    assert _ids(conn, _filter(category="traffic")) == ["be"]
    assert _ids(conn, _filter(ids=("by", "not-there"))) == ["by"]
    assert _ids(conn, _filter(ids=("by",), category="traffic")) == []


# --- The order -------------------------------------------------------------------------------------------------------


def test_the_fit_is_the_overlap_over_the_larger_area(conn: psycopg.Connection) -> None:
    aoi = (11.0, 48.0, 12.0, 49.0)
    shown(conn, "same", bbox=aoi, bounds=aoi)
    shown(conn, "city", bbox=(11.4, 48.4, 11.5, 48.5), bounds=(11.4, 48.4, 11.5, 48.5))  # 0.01 of the area
    shown(conn, "state", bbox=(10.0, 47.0, 14.0, 50.0), bounds=(10.0, 47.0, 14.0, 50.0))  # 1 of 12
    shown(conn, "half", bbox=(11.5, 48.0, 12.5, 49.0), bounds=(11.5, 48.0, 12.5, 49.0))  # 0.5
    _areas(conn)
    hits = asyncio.run(display_page(AsyncFace(conn), _filter(area=area_of(*aoi)), order="fit", after=None, limit=10))  # type: ignore[arg-type]
    assert [(h.row.dataset_id, h.fit) for h in hits] == [
        ("same", 1_000_000_000), ("half", 500_000_000), ("state", 83_333_333), ("city", 10_000_000),
    ]


def test_a_tie_in_the_fit_goes_by_title_then_id(conn: psycopg.Connection) -> None:
    for dataset_id, title in (("c", "Beta"), ("a", "Beta"), ("b", "Alpha")):
        entry(conn, dataset_id, bbox=BAVARIA, title=title)
        block(conn, dataset_id)
    assert _ids(conn, _filter(area=area_of(*BAVARIA)), order="fit") == ["b", "a", "c"]


@pytest.mark.parametrize("order", ["fit", "title"])
def test_pages_follow_one_another_without_a_gap_or_a_repeat(conn: psycopg.Connection, order: str) -> None:
    aoi = (11.0, 48.0, 12.0, 49.0)
    for number in range(23):
        width = 0.05 + (number % 5) * 0.2  # five fits, several entries each
        shown(conn, f"e{number:02d}", bbox=(11.0, 48.0, 11.0 + width, 48.0 + width), bounds=(11.0, 48.0, 11.0 + width, 48.0 + width))
    _areas(conn)
    where = _filter(area=area_of(*aoi))
    everything = asyncio.run(display_page(AsyncFace(conn), where, order=order, after=None, limit=100))  # type: ignore[arg-type]
    assert len(everything) == 23
    walked, after = [], None
    while True:
        page = asyncio.run(display_page(AsyncFace(conn), where, order=order, after=after, limit=5))  # type: ignore[arg-type]
        walked += page
        if len(page) < 5:
            break
        last = page[-1]
        after = (last.fit if order == "fit" else 0, last.row.sort_title, last.row.dataset_id)
    assert [h.row.dataset_id for h in walked] == [h.row.dataset_id for h in everything]
    if order == "fit":
        assert [h.fit for h in everything] == sorted((h.fit for h in everything), reverse=True)
    else:
        assert [h.row.sort_title for h in everything] == sorted(h.row.sort_title for h in everything)


def test_the_order_by_fit_needs_an_area(conn: psycopg.Connection) -> None:
    with pytest.raises(ValueError, match="needs an area"):
        asyncio.run(display_page(AsyncFace(conn), _filter(), order="fit", after=None, limit=5))  # type: ignore[arg-type]


def test_the_count_stops_at_its_cap(conn: psycopg.Connection) -> None:
    for number in range(7):
        shown(conn, f"e{number}")
    _areas(conn)
    assert asyncio.run(count_display(AsyncFace(conn), _filter(), cap=5)) == 5  # type: ignore[arg-type]
    assert asyncio.run(count_display(AsyncFace(conn), _filter(), cap=50)) == 7  # type: ignore[arg-type]


def test_the_document_of_a_hit_carries_the_display_without_an_address(conn: psycopg.Connection, wms_switch) -> None:
    wms_switch(True)
    shown(conn, "a")
    _areas(conn)
    (hit,) = asyncio.run(display_page(AsyncFace(conn), _filter(), order="title", after=None, limit=5))  # type: ignore[arg-type]
    display = hit.row.content["earthx:display"]
    assert display["kind"] == "map_wms" and display["bounds"] == list(BAVARIA)
    assert "maps.example.org" not in json.dumps(hit.row.content) and "layer-a" not in json.dumps(hit.row.content)
