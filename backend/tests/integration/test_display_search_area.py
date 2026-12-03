"""T-C: the search area of a display block cut to the entry's region (migration ``047``; A12e, plan
``docs/plans/anzeige/a12-anzeige-in-der-suche.md`` §10d).

Ottos test of 02.12.2026 in invented rows: an area in Zürich found German services, (a) one whose capabilities name half
the world and (b) ones whose footprint is the box of Germany. The outlines are made-up squares, not those of
``regions.json``; the sources are made up as well.
"""

from __future__ import annotations

import asyncio
import json

import psycopg
import pytest

from earthx.catalog.display_checks import servable_sql
from earthx.catalog.display_search import DisplayFilter, display_page, kinds_of
from earthx.catalog.display_store import SearchAreas, apply_search_extents
from earthx.catalog.listed import load_region_tolerances, load_regions
from earthx.catalog.schema import MIGRATIONS_DIR, apply_migrations
from tests.integration.display_rows import OFF, TERMS, area_of, block, entry
from tests.integration.listed_rows import AsyncFace

#: Made-up outlines: a "Germany" north of 47.5° N, a "Switzerland" south of it, a "Bavaria" in the south-east of the first.
#: Under codes of their own (QD, QC: ISO user-assigned, never a real state): the regions of the repository that
#: `catalog-load` commits stay as they are, with the municipalities that point to them.
_OUTLINES = {
    "QD": ("state", (6.0, 47.5, 15.0, 55.0)),
    "QC": ("state", (6.0, 45.8, 10.5, 47.5)),
    "QD-BY": ("subdivision", (9.0, 47.5, 13.8, 50.5)),
}
_COUNTRIES = {"portal-de": "QD", "portal-world": None}
_FLAT = {"state": 0.0, "subdivision": 0.0}
#: The box of Germany as many German services name it: it covers the north of Switzerland.
_GERMANY_BOX = (5.0, 47.0, 15.0, 55.0)
_ZURICH = area_of(8.50, 47.35, 8.60, 47.40)
_COLOGNE = area_of(6.90, 50.90, 7.00, 50.95)
_MUNICH = area_of(11.50, 48.10, 11.60, 48.15)


@pytest.fixture(autouse=True)
def _regions(conn: psycopg.Connection) -> None:
    # Added in the test's transaction, rolled back with it; no shared region is deleted or rewritten.
    for code, (level, (west, south, east, north)) in _OUTLINES.items():
        conn.execute(
            "INSERT INTO public.earthx_region (code, level, name, outline) "
            "VALUES (%s, %s, %s, ST_Multi(ST_MakeEnvelope(%s, %s, %s, %s, 4326)))",
            (code, level, code, west, south, east, north),
        )


def _service(conn: psycopg.Connection, dataset_id: str, *, bbox: tuple[float, float, float, float] | None,
             bounds: tuple[float, float, float, float] | None, regions: tuple[str, ...],
             source: str = "portal-de") -> None:
    entry(conn, dataset_id, bbox=bbox, regions=regions, source_id=source, title=f"Entry {dataset_id}")
    block(conn, dataset_id, bounds=bounds)


def _apply(conn: psycopg.Connection, tolerances: dict[str, float] = _FLAT) -> SearchAreas:
    return apply_search_extents(conn, _COUNTRIES, tolerances)


def _hits(conn: psycopg.Connection, area: dict, *, groups: tuple[str, ...] = ("map",)) -> list[str]:
    where = DisplayFilter(kinds_of(groups), servable_sql(TERMS, OFF, frozenset()), area=area)
    hits = asyncio.run(display_page(AsyncFace(conn), where, order="fit", after=None, limit=100))  # type: ignore[arg-type]
    return [hit.row.dataset_id for hit in hits]


def _row(conn: psycopg.Connection, dataset_id: str) -> tuple:
    return conn.execute(
        "SELECT ST_XMin(search_extent), ST_YMin(search_extent), ST_XMax(search_extent), ST_YMax(search_extent), "
        "search_note FROM public.earthx_listed_display WHERE dataset_id = %s",
        (dataset_id,),
    ).fetchone()


# --- (b) a footprint that is the box of a state ------------------------------------------------------------------------


def test_the_box_of_germany_no_longer_meets_zurich_but_still_cologne(conn: psycopg.Connection) -> None:
    # Its regions come from the box and name the neighbour too; only those of the portal's state count (A12e-F1).
    _service(conn, "geology", bbox=_GERMANY_BOX, bounds=_GERMANY_BOX, regions=("QC", "QD"))
    _apply(conn)
    assert _hits(conn, _ZURICH) == []
    assert _hits(conn, _COLOGNE) == ["geology"]
    assert _row(conn, "geology") == (6.0, 47.5, 15.0, 55.0, None)


def test_a_source_without_a_state_cuts_to_every_region_of_the_entry(conn: psycopg.Connection) -> None:
    _service(conn, "world", bbox=_GERMANY_BOX, bounds=_GERMANY_BOX, regions=("QC", "QD"), source="portal-world")
    _apply(conn)
    assert _hits(conn, _ZURICH) == ["world"]
    assert _row(conn, "world")[:4] == (6.0, 47.0, 15.0, 55.0)


def test_a_source_the_files_do_not_know_counts_as_one_without_a_state(conn: psycopg.Connection) -> None:
    _service(conn, "hand", bbox=_GERMANY_BOX, bounds=_GERMANY_BOX, regions=("QC", "QD"), source="listed")
    _apply(conn)
    assert _hits(conn, _ZURICH) == ["hand"]


def test_a_subdivision_stands_for_its_state(conn: psycopg.Connection) -> None:
    _service(conn, "bavaria", bbox=_GERMANY_BOX, bounds=_GERMANY_BOX, regions=("QD", "QD-BY"))
    _apply(conn)
    assert _hits(conn, _COLOGNE) == []
    assert _hits(conn, _MUNICH) == ["bavaria"]
    assert _row(conn, "bavaria")[:4] == (9.0, 47.5, 13.8, 50.5)


def test_an_entry_without_a_region_keeps_its_footprint(conn: psycopg.Connection) -> None:
    _service(conn, "unplaced", bbox=_GERMANY_BOX, bounds=_GERMANY_BOX, regions=())
    _apply(conn)
    assert _hits(conn, _ZURICH) == ["unplaced"]
    assert _row(conn, "unplaced") == (5.0, 47.0, 15.0, 55.0, None)


def test_a_footprint_beside_its_region_stays_as_it_is(conn: psycopg.Connection) -> None:
    _service(conn, "beside", bbox=(20.0, 40.0, 21.0, 41.0), bounds=(20.0, 40.0, 21.0, 41.0), regions=("QD",))
    _apply(conn)
    assert _row(conn, "beside") == (20.0, 40.0, 21.0, 41.0, None)


def test_the_tolerance_of_the_outline_keeps_an_entry_on_the_border(conn: psycopg.Connection) -> None:
    # Across the border by 0.01°, less than the simplification of a state's outline.
    _service(conn, "border", bbox=(6.5, 47.49, 7.0, 48.0), bounds=(6.5, 47.49, 7.0, 48.0), regions=("QD",))
    strip = area_of(6.6, 47.491, 6.7, 47.495)
    _apply(conn)
    assert _hits(conn, strip) == []
    _apply(conn, {"state": 0.02, "subdivision": 0.002})
    assert _hits(conn, strip) == ["border"]


# --- (a) the capabilities name far more than the region ----------------------------------------------------------------


def test_capabilities_far_larger_than_the_region_give_way_to_the_region_with_a_note(conn: psycopg.Connection) -> None:
    _service(conn, "cycling", bbox=None, bounds=(-60.7, -1.2, 84.9, 73.0), regions=("QD",))
    assert _apply(conn) == SearchAreas(written=1, region_only=1)
    assert _hits(conn, _ZURICH) == []
    assert _hits(conn, _COLOGNE) == ["cycling"]
    assert _row(conn, "cycling") == (6.0, 47.5, 15.0, 55.0, "region_only")


def test_capabilities_beside_the_region_give_way_to_it_too(conn: psycopg.Connection) -> None:
    _service(conn, "elsewhere", bbox=None, bounds=(20.0, 40.0, 21.0, 41.0), regions=("QD",))
    assert _apply(conn).region_only == 1
    assert _hits(conn, _COLOGNE) == ["elsewhere"]


def test_capabilities_that_fit_the_region_are_cut_to_it_without_a_note(conn: psycopg.Connection) -> None:
    _service(conn, "rhine", bbox=None, bounds=(5.0, 47.0, 9.0, 51.0), regions=("QD",))
    assert _apply(conn).region_only == 0
    assert _hits(conn, _ZURICH) == []
    assert _hits(conn, _COLOGNE) == ["rhine"]
    assert _row(conn, "rhine") == (6.0, 47.5, 9.0, 51.0, None)


def test_a_footprint_is_never_replaced_by_the_region(conn: psycopg.Connection) -> None:
    """The rule of (a) is about the extent of the capabilities; the entry's own footprint is only cut."""
    _service(conn, "large", bbox=(-60.0, -1.0, 84.0, 73.0), bounds=(-60.0, -1.0, 84.0, 73.0), regions=("QD",))
    assert _apply(conn).region_only == 0
    assert _row(conn, "large")[:4] == (6.0, 47.5, 15.0, 55.0)


def test_no_extent_at_all_stays_without_an_area(conn: psycopg.Connection) -> None:
    _service(conn, "nothing", bbox=None, bounds=None, regions=("QD",))
    _apply(conn)
    assert _row(conn, "nothing") == (None, None, None, None, None)
    assert _hits(conn, _COLOGNE) == []


# --- What catalog-load writes ------------------------------------------------------------------------------------------


def test_every_block_is_worked_out_once_and_then_only_on_a_change(conn: psycopg.Connection) -> None:
    _service(conn, "geology", bbox=_GERMANY_BOX, bounds=_GERMANY_BOX, regions=("QC", "QD"))
    _service(conn, "cycling", bbox=None, bounds=(-60.7, -1.2, 84.9, 73.0), regions=("QD",))
    assert _apply(conn) == SearchAreas(written=2, region_only=1)
    assert _apply(conn) == SearchAreas(written=0, region_only=1)
    # The note goes with the reason: the source now names an extent inside the region.
    conn.execute(
        "UPDATE public.earthx_listed_display SET bounds = ST_MakeEnvelope(7, 50, 8, 51, 4326) WHERE dataset_id = 'cycling'"
    )
    assert _apply(conn) == SearchAreas(written=1, region_only=0)
    assert _row(conn, "cycling") == (7.0, 50.0, 8.0, 51.0, None)


def test_the_note_is_counted_over_every_block_not_only_the_visible_ones(conn: psycopg.Connection) -> None:
    entry(conn, "review", bbox=None, regions=("QD",), source_id="portal-de", title="Entry review")
    block(conn, "review", bounds=(-60.7, -1.2, 84.9, 73.0), state="display_review", approved=False)
    assert _apply(conn).region_only == 1
    assert _hits(conn, _COLOGNE) == []


def test_wms_asks_for_wms_alone(conn: psycopg.Connection) -> None:
    _service(conn, "wms", bbox=None, bounds=(6.5, 50.5, 7.5, 51.5), regions=("QD",))
    entry(conn, "wmts", bbox=None, regions=("QD",), source_id="portal-de", title="Entry wmts")
    block(conn, "wmts", bounds=(6.5, 50.5, 7.5, 51.5), kind="map_wmts")
    _apply(conn)
    assert kinds_of(("wms",)) == ("map_wms",)
    assert sorted(_hits(conn, _COLOGNE)) == ["wms", "wmts"]
    assert _hits(conn, _COLOGNE, groups=("wms",)) == ["wms"]


_COLUMNS = """
    SELECT array_agg(column_name || ':' || data_type ORDER BY column_name) FROM information_schema.columns
    WHERE table_schema = 'public' AND table_name = 'earthx_listed_display'
"""


def test_the_migration_goes_back_and_forth(conn: psycopg.Connection) -> None:
    columns = conn.execute(_COLUMNS).fetchone()[0]
    assert {"search_area:USER-DEFINED", "search_note:text"} <= set(columns)
    conn.execute((MIGRATIONS_DIR / "down" / "047_display_search_area.sql").read_text(encoding="utf-8"))
    assert not any(column.startswith(("search_area:", "search_note:")) for column in conn.execute(_COLUMNS).fetchone()[0])
    assert conn.execute("SELECT 1 FROM public.earthx_migrations WHERE version = '047'").fetchone() is None
    assert apply_migrations(conn) == ("047",)
    assert conn.execute(_COLUMNS).fetchone()[0] == columns


def test_a_note_other_than_region_only_is_refused(conn: psycopg.Connection) -> None:
    _service(conn, "geology", bbox=_GERMANY_BOX, bounds=_GERMANY_BOX, regions=("QD",))
    with pytest.raises(psycopg.errors.CheckViolation):
        conn.execute("UPDATE public.earthx_listed_display SET search_note = 'guessed' WHERE dataset_id = 'geology'")


def test_with_the_outlines_of_the_repository_zurich_meets_no_german_service(conn: psycopg.Connection) -> None:
    """Ottos two cases against the real outlines of ``regions.json`` and their tolerances, copied under the test's codes."""
    real = {region.code: region for region in load_regions()}
    for code, original in (("QD", "DE"), ("QC", "CH")):
        conn.execute(
            "INSERT INTO public.earthx_region (code, level, name, outline) "
            "VALUES (%s, %s, %s, ST_Multi(ST_SetSRID(ST_GeomFromGeoJSON(%s), 4326))) "
            "ON CONFLICT (code) DO UPDATE SET outline = EXCLUDED.outline",
            (code, real[original].level, code, json.dumps(real[original].outline)),
        )
    _service(conn, "geology", bbox=(5.56, 47.14, 15.58, 55.09), bounds=(5.56, 47.14, 15.58, 55.09), regions=("QC", "QD"))
    _service(conn, "cycling", bbox=None, bounds=(-60.69, -1.20, 84.93, 72.99), regions=("QD",))
    apply_search_extents(conn, _COUNTRIES, load_region_tolerances())
    assert _hits(conn, _ZURICH) == []
    # Freiburg im Breisgau, a few kilometres from the border with Switzerland.
    assert sorted(_hits(conn, area_of(7.80, 47.98, 7.88, 48.02))) == ["cycling", "geology"]
