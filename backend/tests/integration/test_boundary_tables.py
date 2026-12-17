"""T-C: the boundary sets in Postgres (migration ``055``; A21a, docs/plans/anzeige/a21-statistik-auf-der-karte.md §4.2).

Invented rows under ``example.org`` with keys of a state that does not exist (``099``), on the rolled-back connections
of the tests. The stand 31.12.1950 is in no ``boundaries.yaml``: ``catalog-load`` of another test leaves its own rows
in the database, and these must not meet them.
"""

from __future__ import annotations

from datetime import UTC, date, datetime

import psycopg
import pytest

from earthx.catalog.schema import MIGRATIONS_DIR, apply_migrations

STAND = date(1950, 12, 31)
BUILT = {
    "status": "built", "built_sha256": "b" * 64, "pinned": True, "areas": 3, "area_sum_km2": 201.0, "tiles": 19,
    "tiles_bytes": 3678, "largest_tile_bytes": 199, "west": 10.3, "south": 47.8, "east": 10.6, "north": 47.9,
    "min_zoom": 0, "max_zoom": 11, "built_at": datetime(2026, 12, 17, 9, 0, tzinfo=UTC),
}


def _set(conn: psycopg.Connection, set_id: str = "de-municipality", **values: object) -> None:
    row = {"stand": STAND, "source_id": "de-vg250", "country": "DE", "level": "municipality",
           "source": "https://data.example.org/vg250.zip", "layer": "vg250_gem", "key_field": "ARS",
           "name_field": "GEN", "key_form": "ars", "area_km2": 357588.0, "licence_ref": "dl-de-by-2.0",
           "attribution": "© GeoBasis-DE / BKG (1950) dl-de/by-2-0", **values}
    columns = ", ".join(["set_id", *row])
    marks = ", ".join(["%s"] * (len(row) + 1))
    conn.execute(f"INSERT INTO public.earthx_boundary_set ({columns}) VALUES ({marks})", (set_id, *row.values()))


def _key(conn: psycopg.Connection, key: str = "099990000001", **values: object) -> None:
    row = {"set_id": "de-municipality", "stand": STAND, "name": "Alpha", "area_km2": 96.0, "west": 10.3,
           "south": 47.8, "east": 10.4, "north": 47.9, "label_lon": 10.35, "label_lat": 47.85, **values}
    columns = ", ".join(["key", *row])
    marks = ", ".join(["%s"] * (len(row) + 1))
    conn.execute(f"INSERT INTO public.earthx_boundary_key ({columns}) VALUES ({marks})", (key, *row.values()))


@pytest.mark.parametrize(
    "values",
    [
        {"set_id": "DE-municipality"},
        {"set_id": "ch-municipality"},
        {"set_id": "de-district"},
        {"country": "AT"},
        {"source": "http://data.example.org/vg250.zip"},
        {"source": "https://user@data.example.org/vg250.zip"},
        {"sha256": "A" * 64},
        {"member": "../x.gpkg"},
        {"layer": "vg250_gem; DROP TABLE x"},
        {"key_field": "ARS || GEN"},
        {"key_form": "plz"},
        {"where_equal": "[4]"},
        {"attribution_links": "[]"},
        {"attribution_links": '"https://www.bkg.bund.de"'},
        {"area_km2": 0},
        {"status": "done"},
        {"status": "failed"},
        {"status": "built"},
        {**BUILT, "reason": "ok_but_why"},
        {**BUILT, "sha256": "a" * 64},
        {"reason": "Not Found"},
        {"west": 181.0},
        {"south": 48.0, "north": 47.0},
        {"west": 11.0, "east": 10.0},
        {"min_zoom": 12, "max_zoom": 11},
    ],
)
def test_the_set_table_refuses_what_no_load_or_build_writes(conn: psycopg.Connection, values: dict) -> None:
    set_id = values.pop("set_id", "de-municipality")
    with pytest.raises(psycopg.errors.CheckViolation):
        _set(conn, set_id, **values)


def test_a_built_set_holds_its_numbers_and_a_hash_in_git_must_be_the_one_read(conn: psycopg.Connection) -> None:
    _set(conn, **BUILT)
    _set(conn, "de-district", level="district", sha256="b" * 64, **{**BUILT, "pinned": False})
    _set(conn, "de-state", level="state", status="failed", reason="hash_mismatch")
    assert conn.execute("SELECT count(*) FROM public.earthx_boundary_set WHERE stand = %s", (STAND,)).fetchone()[0] == 3


@pytest.mark.parametrize(
    ("key", "values"),
    [
        ("09999000000", {}),
        ("CH-0261", {}),
        ("CH-12345", {}),
        ("099990000001", {"area_km2": -1.0}),
        ("099990000001", {"label_lat": 91.0}),
        ("099990000001", {"west": 11.0}),
    ],
)
def test_the_key_table_refuses_a_key_of_another_form(conn: psycopg.Connection, key: str, values: dict) -> None:
    _set(conn)
    with pytest.raises(psycopg.errors.CheckViolation):
        _key(conn, key, **values)


def test_a_key_needs_its_set_and_goes_with_it(conn: psycopg.Connection) -> None:
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        _key(conn)
    conn.rollback()
    _set(conn)
    _key(conn)
    _key(conn, "099990000002", name="Beta")
    with pytest.raises(psycopg.errors.UniqueViolation):
        _key(conn)
    conn.rollback()
    _set(conn)
    _key(conn)
    conn.execute("DELETE FROM public.earthx_boundary_set WHERE set_id = 'de-municipality' AND stand = %s", (STAND,))
    assert conn.execute("SELECT count(*) FROM public.earthx_boundary_key WHERE stand = %s", (STAND,)).fetchone()[0] == 0


def test_each_row_written_is_a_generation_of_its_own(conn: psycopg.Connection) -> None:
    _set(conn)
    _set(conn, "de-district", level="district")
    first, second = (row[0] for row in conn.execute(
        "SELECT written_at FROM public.earthx_boundary_set WHERE stand = %s ORDER BY set_id DESC", (STAND,)))
    assert first is not None and second is not None and first != second


_SHAPE = """
    SELECT (SELECT array_agg(table_name || '.' || column_name || ':' || data_type ORDER BY table_name, column_name)
            FROM information_schema.columns
            WHERE table_schema = 'public' AND table_name IN ('earthx_boundary_set', 'earthx_boundary_key')),
           (SELECT array_agg(pg_get_constraintdef(oid) ORDER BY pg_get_constraintdef(oid)) FROM pg_constraint
            WHERE conrelid IN ('public.earthx_boundary_set'::regclass, 'public.earthx_boundary_key'::regclass)),
           (SELECT array_agg(indexdef ORDER BY indexdef) FROM pg_indexes
            WHERE tablename IN ('earthx_boundary_set', 'earthx_boundary_key'))
"""


def test_the_migration_goes_back_and_forth(conn: psycopg.Connection) -> None:
    shape = conn.execute(_SHAPE).fetchone()
    conn.execute((MIGRATIONS_DIR / "down" / "055_boundary.sql").read_text(encoding="utf-8"))
    assert conn.execute("SELECT to_regclass('public.earthx_boundary_set')").fetchone()[0] is None
    assert conn.execute("SELECT to_regclass('public.earthx_boundary_key')").fetchone()[0] is None
    assert conn.execute("SELECT 1 FROM public.earthx_migrations WHERE version = '055'").fetchone() is None
    assert apply_migrations(conn) == ("055",)
    assert conn.execute(_SHAPE).fetchone() == shape
