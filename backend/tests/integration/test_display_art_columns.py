"""T-C: migration ``057`` adds the art of a block and of a check and keeps the old keys (A23 F4, adr/0039 §19).

Until ``A23b`` takes the old keys away an entry has one block and one check, and an image of before A23 still writes
them: the statements here are those of ``main`` before A23, shortened to what they write. Invented rows under ``example.org`` on the rolled-back
connection of the tests; nothing here touches shared data.
"""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import psycopg
import pytest

from earthx.catalog.display_checks import CheckResult, due_blocks, keys_are_wide, record_checks
from earthx.catalog.schema import MIGRATIONS_DIR, apply_migrations
from earthx.discovery.display_queue import read_rows
from tests.integration.display_rows import BAVARIA, OFF, block, entry
from tests.integration.wide_keys import widen

NOW = datetime(2026, 12, 17, 12, tzinfo=UTC)


def _down(conn: psycopg.Connection) -> None:
    conn.execute((MIGRATIONS_DIR / "down" / "057_display_block_per_art.sql").read_text(encoding="utf-8"))


def _old_image_writes(conn: psycopg.Connection, dataset_id: str, profile: str) -> None:
    """The upsert of ``record_checks`` before A23: no art, the key is the entry."""
    conn.execute(
        """
        INSERT INTO public.earthx_display_check (dataset_id, profile, host, version, outcome, reason, attempts, checked_at)
        VALUES (%s, %s, 'maps.example.org', 'v1', 'noted', 'robots', 1, %s)
        ON CONFLICT (dataset_id) DO UPDATE SET profile = EXCLUDED.profile, outcome = EXCLUDED.outcome,
            checked_at = EXCLUDED.checked_at
        """, (dataset_id, profile, NOW))


def test_the_keys_are_wide_only_once_the_old_ones_are_gone(conn: psycopg.Connection) -> None:
    assert keys_are_wide(conn) is False
    widen(conn)
    assert keys_are_wide(conn) is True
    conn.execute("ALTER TABLE public.earthx_display_check DROP CONSTRAINT earthx_display_check_pkey")
    conn.execute("CREATE UNIQUE INDEX narrow_with_art ON public.earthx_display_check (dataset_id) INCLUDE (art)")
    assert keys_are_wide(conn) is False  # one key column, whatever it carries along


def test_the_art_of_a_block_follows_its_kind_and_cannot_be_written(conn: psycopg.Connection) -> None:
    entry(conn, "e-a")
    for kind in ("map_wms", "map_wmts", "map_ogcapi"):
        conn.execute("DELETE FROM public.earthx_listed_display")
        block(conn, "e-a", kind=kind)
        assert conn.execute("SELECT art FROM public.earthx_listed_display").fetchone() == ("map",)
    with pytest.raises(psycopg.errors.GeneratedAlways), conn.transaction():
        conn.execute("UPDATE public.earthx_listed_display SET art = 'vector'")


def test_an_entry_still_holds_one_block_and_one_check_until_the_old_keys_go(conn: psycopg.Connection) -> None:
    entry(conn, "e-a")
    block(conn, "e-a", kind="map_wms")
    with pytest.raises(psycopg.errors.UniqueViolation), conn.transaction():
        block(conn, "e-a", kind="vector", bounds=BAVARIA)
    _old_image_writes(conn, "e-a", "map-wms")
    with pytest.raises(psycopg.errors.UniqueViolation), conn.transaction():
        conn.execute("INSERT INTO public.earthx_display_check (dataset_id, art, profile, host, version, outcome, reason,"
                     " checked_at) VALUES ('e-a', 'vector', 'vector-file', 'h.example.org', 'v1', 'passed', 'ok', now())")


@pytest.mark.parametrize(("profile", "art"), [("map-wms", "map"), ("map-wmts", "map"), ("vector-file", "vector"),
                                              ("vector-service", "vector"), ("raster-file", "raster")])
def test_a_check_an_old_image_writes_gets_the_art_of_its_profile(conn: psycopg.Connection, profile: str, art: str) -> None:
    entry(conn, "e-a")
    _old_image_writes(conn, "e-a", profile)
    assert conn.execute("SELECT art FROM public.earthx_display_check").fetchone() == (art,)


def test_the_art_follows_a_profile_an_old_image_changes_but_not_one_set_with_it(conn: psycopg.Connection) -> None:
    entry(conn, "e-a")
    _old_image_writes(conn, "e-a", "map-wms")
    _old_image_writes(conn, "e-a", "vector-file")
    assert conn.execute("SELECT art FROM public.earthx_display_check").fetchone() == ("vector",)
    conn.execute("UPDATE public.earthx_display_check SET profile = 'map-wms', art = 'raster'")
    assert conn.execute("SELECT art FROM public.earthx_display_check").fetchone() == ("raster",)
    with pytest.raises(psycopg.errors.CheckViolation), conn.transaction():
        conn.execute("UPDATE public.earthx_display_check SET art = 'sound'")


def test_the_code_of_a_23_writes_its_check_on_the_old_keys(conn: psycopg.Connection) -> None:
    entry(conn, "e-a")
    result = CheckResult("e-a", "map-wms", "maps.example.org", "v1", "passed", "ok")
    record_checks(conn, [result], NOW)
    record_checks(conn, [CheckResult("e-a", "map-wms", "maps.example.org", "v1", "failed", "http_404")], NOW)
    assert conn.execute("SELECT art, outcome FROM public.earthx_display_check").fetchall() == [("map", "failed")]


def test_a_result_of_another_art_takes_the_place_of_the_old_check_while_the_old_keys_stand(
    conn: psycopg.Connection,
) -> None:
    """``main`` upserts on the entry; the code of A23 must not fail on a check of the other art (the whole run would)."""
    entry(conn, "e-a")
    _old_image_writes(conn, "e-a", "map-wms")
    record_checks(conn, [CheckResult("e-a", "vector-file", "files.example.org", "v1", "passed", "ok")], NOW)
    assert conn.execute("SELECT art, profile, outcome FROM public.earthx_display_check").fetchall() == [
        ("vector", "vector-file", "passed")]
    record_checks(conn, [CheckResult("e-a", "map-wms", "maps.example.org", "v1", "failed", "http_404")], NOW)
    assert conn.execute("SELECT art, profile FROM public.earthx_display_check").fetchall() == [("map", "map-wms")]


def test_the_art_of_a_check_without_one_is_the_art_of_the_block_of_its_entry(conn: psycopg.Connection) -> None:
    """An image of before A23 wrote a vector block and went on writing its check with the profile of the map image."""
    entry(conn, "e-a")
    block(conn, "e-a", kind="vector", bounds=BAVARIA)
    _old_image_writes(conn, "e-a", "map-wms")
    assert conn.execute("SELECT art, profile FROM public.earthx_display_check").fetchone() == ("vector", "map-wms")


def test_a_block_is_checked_with_the_profile_of_its_own_art_not_the_one_a_check_of_another_art_names(
    conn: psycopg.Connection,
) -> None:
    entry(conn, "e-a")
    block(conn, "e-a", kind="vector", bounds=BAVARIA)
    conn.execute("INSERT INTO public.earthx_display_check (dataset_id, art, profile, host, version, outcome, reason,"
                 " checked_at) VALUES ('e-a', 'vector', 'map-wms', 'files.example.org', 'v1', 'passed', 'ok', %s)",
                 (NOW - timedelta(days=90),))
    due = due_blocks(conn, replace(OFF, recheck_days=30), NOW)
    assert [(b.art, b.profile) for b in due] == [("vector", "vector-file")]


def test_the_queue_reads_an_entry_as_before_a23_while_the_old_keys_stand(conn: psycopg.Connection) -> None:
    """A map block holds the entry: no second block is planned that the database would refuse."""
    entry(conn, "e-a")
    conn.execute("UPDATE public.earthx_listed_entry SET content = content || jsonb_build_object("
                 "'earthx:distributions', %s::jsonb) WHERE dataset_id = 'e-a'",
                 (json.dumps([{"format": "WMS", "href": "https://maps.example.org/wms"}]),))
    block(conn, "e-a", kind="map_wms")
    _old_image_writes(conn, "e-a", "map-wms")
    [row] = [r for r in read_rows(conn) if r.dataset_id == "e-a"]
    assert row.arts is None and row.has_block and (row.outcome, row.reason) == ("noted", "robots")
    widen(conn)
    [row] = [r for r in read_rows(conn) if r.dataset_id == "e-a"]
    assert set(row.arts or ()) == {"map"} and row.arts["map"].has_block


def test_the_way_back_loses_nothing_and_the_way_forward_works_out_the_art_of_old_checks(conn: psycopg.Connection) -> None:
    for name in ("e-block", "e-raster", "e-vector", "e-odd"):
        entry(conn, name)
    block(conn, "e-block", kind="vector", bounds=BAVARIA)
    for name, profile in (("e-block", "map-wms"), ("e-raster", "raster-cube"), ("e-vector", "vector-service"),
                          ("e-odd", "mystery")):
        _old_image_writes(conn, name, profile)
    _down(conn)
    with pytest.raises(psycopg.errors.UndefinedColumn), conn.transaction():
        conn.execute("SELECT art FROM public.earthx_display_check")
    assert conn.execute("SELECT count(*) FROM pg_proc WHERE proname = 'earthx_display_check_art'").fetchone() == (0,)
    assert conn.execute("SELECT count(*) FROM public.earthx_display_check").fetchone() == (4,)
    assert conn.execute("SELECT count(*) FROM public.earthx_listed_display").fetchone() == (1,)
    assert apply_migrations(conn) == ("057",)
    assert dict(conn.execute("SELECT dataset_id, art FROM public.earthx_display_check").fetchall()) == {
        "e-block": "vector", "e-raster": "raster", "e-vector": "vector", "e-odd": "map"}
    assert conn.execute("SELECT art FROM public.earthx_listed_display").fetchone() == ("vector",)
