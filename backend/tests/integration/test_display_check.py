"""T-C: the results of the display check in Postgres (migration ``043``; adr/0039 §8.4; A2 plan §6.1).

Invented rows under ``example.org`` on the rolled-back connections of the tests.
"""

from __future__ import annotations

import json

import psycopg
import pytest

from earthx.catalog.schema import MIGRATIONS_DIR, apply_migrations
from earthx.discovery.display_queue import read_rows
from tests.integration.listed_rows import insert_row
from tests.integration.wide_keys import widen


def _check(conn: psycopg.Connection, dataset_id: str, **values: object) -> None:
    row = {
        "art": "map", "profile": "map-wms", "host": "maps.example.org", "version": "etag-1", "outcome": "passed", "reason": "ok",
        "checked_at": "2026-11-29T10:00:00Z", **values,
    }
    columns = ", ".join(["dataset_id", *row])
    marks = ", ".join(["%s"] * (len(row) + 1))
    conn.execute(f"INSERT INTO public.earthx_display_check ({columns}) VALUES ({marks})", (dataset_id, *row.values()))


@pytest.mark.parametrize(
    "values",
    [
        {"outcome": "passed", "reason": "empty"},
        {"outcome": "failed", "reason": "ok"},
        {"outcome": "maybe"},
        {"art": "sound"},
        {"reason": "Not Found"},
        {"profile": "Map WMS"},
        {"host": ""},
        {"version": ""},
        {"attempts": 0},
        {"deep": True},
        {"deep_outcome": "passed"},
        {"outcome": "noted", "reason": "no_extent", "deep": True, "deep_outcome": "failed"},
        {"batch": "2026-11-29"},
        {"batch": "2026-11-29-0"},
        {"margin": -0.1},
    ],
)
def test_the_table_refuses_what_no_check_writes(conn: psycopg.Connection, values: dict) -> None:
    insert_row(conn, "entry-a")
    with pytest.raises(psycopg.errors.CheckViolation):
        _check(conn, "entry-a", **values)


def test_a_result_of_each_kind_is_kept_and_goes_with_its_entry(conn: psycopg.Connection) -> None:
    for name, values in {
        "entry-a": {"deep": True, "deep_outcome": "passed", "batch": "2026-11-29-1", "margin": 0.01},
        "entry-b": {"outcome": "failed", "reason": "monochrome", "attempts": 2},
        "entry-c": {"outcome": "noted", "reason": "no_extent", "version": None},
        "entry-d": {"outcome": "unchecked", "reason": "http_503", "guarded": True},
    }.items():
        insert_row(conn, name)
        _check(conn, name, **values)
    conn.execute("DELETE FROM public.earthx_listed_entry WHERE dataset_id = 'entry-a'")
    left = conn.execute("SELECT dataset_id FROM public.earthx_display_check ORDER BY 1").fetchall()
    assert [row[0] for row in left] == ["entry-b", "entry-c", "entry-d"]


_SHAPE = """
    SELECT (SELECT array_agg(column_name || ':' || data_type ORDER BY column_name) FROM information_schema.columns
            WHERE table_schema = 'public' AND table_name = 'earthx_display_check'),
           (SELECT array_agg(pg_get_constraintdef(oid) ORDER BY pg_get_constraintdef(oid)) FROM pg_constraint
            WHERE conrelid = 'public.earthx_display_check'::regclass),
           (SELECT array_agg(indexdef ORDER BY indexdef) FROM pg_indexes WHERE tablename = 'earthx_display_check')
"""


def test_the_migration_goes_back_and_forth(conn: psycopg.Connection) -> None:
    shape = conn.execute(_SHAPE).fetchone()
    # The later migration that widens the key goes first (057, A23).
    for name in ("057_display_block_per_art", "043_display_check"):
        conn.execute((MIGRATIONS_DIR / "down" / f"{name}.sql").read_text(encoding="utf-8"))
    assert conn.execute("SELECT to_regclass('public.earthx_display_check')").fetchone()[0] is None
    assert conn.execute("SELECT 1 FROM public.earthx_migrations WHERE version = '043'").fetchone() is None
    assert apply_migrations(conn) == ("043", "057")
    assert conn.execute(_SHAPE).fetchone() == shape


def _resources(conn: psycopg.Connection, dataset_id: str, resources: object) -> None:
    conn.execute(
        "UPDATE public.earthx_listed_entry SET content = content || jsonb_build_object('earthx:distributions', %s::jsonb)"
        " WHERE dataset_id = %s",
        (json.dumps(resources), dataset_id),
    )


def test_the_queue_reads_published_entries_with_resources_their_check_and_block(conn: psycopg.Connection) -> None:
    wms = {"format": "WMS", "href": "https://maps.example.org/wms"}
    for name, state, resources in (
        ("entry-a", "published", [wms, "not a mapping"]),
        ("entry-b", "published", [wms]),
        ("entry-c", "link_hidden", [wms]),
        ("entry-d", "published", []),
        ("entry-e", "published", None),
    ):
        insert_row(conn, name, state=state)
        if resources is not None:
            _resources(conn, name, resources)
    _check(conn, "entry-b", outcome="noted", reason="no_extent", version=None, attempts=2)
    conn.execute(
        "INSERT INTO public.earthx_listed_display (dataset_id, kind, endpoint, layer, format, version, checked_at,"
        " state) VALUES ('entry-b', 'map_wms', 'https://maps.example.org/wms', 'a', 'image/png', 'v1', now(),"
        " 'display_review')"
    )
    rows = {row.dataset_id: row for row in read_rows(conn)}
    assert set(rows) == {"entry-a", "entry-b"}
    assert rows["entry-a"].resources == (wms,) and not rows["entry-a"].has_block
    # With the old keys (migration 057) the row carries the one check and block of the entry; with the keys of A23b
    # one per art.
    assert rows["entry-a"].arts is None and (rows["entry-b"].outcome, rows["entry-b"].attempts) == ("noted", 2)
    assert rows["entry-b"].has_block
    widen(conn)
    rows = {row.dataset_id: row for row in read_rows(conn)}
    assert rows["entry-a"].arts == {}
    state = rows["entry-b"].arts["map"]
    assert (state.outcome, state.attempts, state.has_block) == ("noted", 2, True) and rows["entry-b"].has_block
