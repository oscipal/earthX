"""T-C: migrations ``057`` and ``058`` give a display block and its check an art, and an entry one of each art (A23,
A23b; adr/0039 §19).

``057`` adds the art, ``058`` makes ``(dataset_id, art)`` the key of ``earthx_listed_display`` and
``earthx_display_check``, takes the old key and the trigger that served images of before A23 away, and moves the look of a
raster to the raster block. The way back keeps one block per entry (A23 F3). Invented rows under ``example.org`` on the
rolled-back connection of the tests; nothing here touches shared data.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import psycopg
import pytest

from earthx.catalog.display_checks import CheckResult, due_blocks, record_checks
from earthx.catalog.schema import MIGRATIONS_DIR, apply_migrations
from tests.integration.display_rows import BAVARIA, OFF, block, entry

NOW = datetime(2026, 12, 17, 12, tzinfo=UTC)

_PROFILE = {"map": "map-wms", "vector": "vector-file", "raster": "raster-file"}
_LOOK = ("INSERT INTO public.earthx_display_raster (dataset_id, version, mode, format, bands, data_type, look,"
         " rescale_min, rescale_max) VALUES (%s, 'abcd1234', 'convert', 'geotiff', 1, 'uint16', 'grey', 0, 1)")


def _down(conn: psycopg.Connection, name: str = "058_display_keys_per_art") -> None:
    conn.execute((MIGRATIONS_DIR / "down" / f"{name}.sql").read_text(encoding="utf-8"))


def _check(conn: psycopg.Connection, dataset_id: str, art: str, *, checked_at: datetime = NOW) -> None:
    conn.execute(
        "INSERT INTO public.earthx_display_check (dataset_id, art, profile, host, version, outcome, reason, checked_at)"
        " VALUES (%s, %s, %s, 'maps.example.org', 'v1', 'passed', 'ok', %s)", (dataset_id, art, _PROFILE[art], checked_at))


def _constraints(conn: psycopg.Connection, table: str) -> dict[str, str]:
    rows = conn.execute("SELECT conname, pg_get_constraintdef(oid) FROM pg_constraint WHERE conrelid = %s::regclass",
                        (f"public.{table}",)).fetchall()
    return dict(rows)


def test_the_art_of_a_block_follows_its_kind_and_cannot_be_written(conn: psycopg.Connection) -> None:
    entry(conn, "e-a")
    for kind in ("map_wms", "map_wmts", "map_ogcapi"):
        conn.execute("DELETE FROM public.earthx_listed_display WHERE dataset_id = 'e-a'")
        block(conn, "e-a", kind=kind)
        assert conn.execute("SELECT art FROM public.earthx_listed_display").fetchone() == ("map",)
    with pytest.raises(psycopg.errors.GeneratedAlways), conn.transaction():
        conn.execute("UPDATE public.earthx_listed_display SET art = 'vector'")


def test_the_key_of_a_block_and_of_a_check_is_the_entry_and_the_art(conn: psycopg.Connection) -> None:
    for table in ("earthx_listed_display", "earthx_display_check"):
        keys = [definition for definition in _constraints(conn, table).values() if definition.startswith("PRIMARY KEY")]
        assert keys == ["PRIMARY KEY (dataset_id, art)"], table
        assert not [d for name, d in _constraints(conn, table).items() if name.endswith("_dataset_art_key")], table


def test_an_entry_holds_a_block_and_a_check_of_each_art_but_not_two_of_one(conn: psycopg.Connection) -> None:
    entry(conn, "e-a")
    block(conn, "e-a", kind="map_wms")
    block(conn, "e-a", kind="vector", bounds=BAVARIA)
    block(conn, "e-a", kind="raster", bounds=BAVARIA)
    for kind in ("map_wmts", "map_ogcapi", "map_wms"):
        with pytest.raises(psycopg.errors.UniqueViolation), conn.transaction():
            block(conn, "e-a", kind=kind)
    for art in _PROFILE:
        _check(conn, "e-a", art)
    with pytest.raises(psycopg.errors.UniqueViolation), conn.transaction():
        _check(conn, "e-a", "map")
    with pytest.raises(psycopg.errors.CheckViolation), conn.transaction():
        conn.execute("UPDATE public.earthx_display_check SET art = 'sound' WHERE art = 'map'")
    assert conn.execute("SELECT count(*) FROM public.earthx_listed_display").fetchone() == (3,)
    assert conn.execute("SELECT count(*) FROM public.earthx_display_check").fetchone() == (3,)


def test_a_check_written_the_way_an_image_of_before_a23_does_finds_no_key_and_no_art(conn: psycopg.Connection) -> None:
    """Such an image must be built again before ``058`` (Otto, 17.12.2026): the database refuses it, it does not guess."""
    entry(conn, "e-a")
    with pytest.raises(psycopg.errors.InvalidColumnReference), conn.transaction():
        conn.execute(
            "INSERT INTO public.earthx_display_check (dataset_id, profile, host, version, outcome, reason, checked_at)"
            " VALUES ('e-a', 'map-wms', 'maps.example.org', 'v1', 'passed', 'ok', now())"
            " ON CONFLICT (dataset_id) DO UPDATE SET outcome = EXCLUDED.outcome")
    with pytest.raises(psycopg.errors.NotNullViolation), conn.transaction():
        conn.execute(
            "INSERT INTO public.earthx_display_check (dataset_id, profile, host, version, outcome, reason, checked_at)"
            " VALUES ('e-a', 'vector-file', 'files.example.org', 'v1', 'passed', 'ok', now())")


def test_the_trigger_that_filled_the_art_of_a_check_is_gone(conn: psycopg.Connection) -> None:
    assert conn.execute("SELECT count(*) FROM pg_proc WHERE proname = 'earthx_display_check_art'").fetchone() == (0,)
    assert conn.execute("SELECT count(*) FROM pg_trigger WHERE tgrelid = 'public.earthx_display_check'::regclass"
                        " AND NOT tgisinternal").fetchone() == (0,)


def test_the_code_writes_one_check_per_entry_and_art(conn: psycopg.Connection) -> None:
    entry(conn, "e-a")
    record_checks(conn, [CheckResult("e-a", "map-wms", "maps.example.org", "v1", "passed", "ok"),
                         CheckResult("e-a", "vector-file", "files.example.org", "v1", "passed", "ok")], NOW)
    record_checks(conn, [CheckResult("e-a", "map-wms", "maps.example.org", "v1", "failed", "http_404")], NOW)
    record_checks(conn, [CheckResult("e-a", "map-wms", "maps.example.org", "v1", "failed", "http_404")], NOW)
    assert conn.execute("SELECT art, profile, outcome, attempts FROM public.earthx_display_check ORDER BY art"
                        ).fetchall() == [("map", "map-wms", "failed", 2), ("vector", "vector-file", "passed", 1)]


def test_the_look_of_a_raster_hangs_on_the_raster_block_with_its_art(conn: psycopg.Connection) -> None:
    entry(conn, "e-a")
    block(conn, "e-a", kind="raster", bounds=BAVARIA)
    conn.execute(_LOOK, ("e-a",))
    assert conn.execute("SELECT art FROM public.earthx_display_raster").fetchone() == ("raster",)
    with pytest.raises(psycopg.errors.CheckViolation), conn.transaction():
        conn.execute("UPDATE public.earthx_display_raster SET art = 'map'")
    block(conn, "e-a", kind="map_wms")
    conn.execute("DELETE FROM public.earthx_listed_display WHERE dataset_id = 'e-a' AND art = 'map'")
    assert conn.execute("SELECT count(*) FROM public.earthx_display_raster").fetchone() == (1,)
    conn.execute("DELETE FROM public.earthx_listed_display WHERE dataset_id = 'e-a' AND art = 'raster'")
    assert conn.execute("SELECT count(*) FROM public.earthx_display_raster").fetchone() == (0,)


@pytest.mark.parametrize("kind", ["map_wms", "vector"])
def test_a_look_for_an_entry_without_a_raster_block_is_refused(conn: psycopg.Connection, kind: str) -> None:
    entry(conn, "e-a")
    block(conn, "e-a", kind=kind, bounds=BAVARIA)
    with pytest.raises(psycopg.errors.ForeignKeyViolation), conn.transaction():
        conn.execute(_LOOK, ("e-a",))


def test_a_block_is_checked_with_the_profile_of_its_own_art_not_the_one_a_check_of_another_art_names(
    conn: psycopg.Connection,
) -> None:
    """A check an image of before A23 wrote for a vector block with the profile of the map image stays in the data."""
    entry(conn, "e-a")
    block(conn, "e-a", kind="vector", bounds=BAVARIA)
    conn.execute("INSERT INTO public.earthx_display_check (dataset_id, art, profile, host, version, outcome, reason,"
                 " checked_at) VALUES ('e-a', 'vector', 'map-wms', 'files.example.org', 'v1', 'passed', 'ok', %s)",
                 (NOW - timedelta(days=90),))
    due = due_blocks(conn, replace(OFF, recheck_days=30), NOW)
    assert [(b.art, b.profile) for b in due] == [("vector", "vector-file")]


def _entries_for_the_way_back(conn: psycopg.Connection) -> None:
    """One entry per rule of A23 F3, and one that has a single block."""
    for name in ("e-vector", "e-wms", "e-hidden", "e-data", "e-rlook", "e-wmts", "e-look", "e-checks", "e-one", "e-bare"):
        entry(conn, name)
    # a visible block that is not a WMS wins over a visible WMS
    block(conn, "e-vector", kind="map_wms")
    block(conn, "e-vector", kind="vector", bounds=BAVARIA)
    # no such block: a visible WMS wins over a hidden vector
    block(conn, "e-wms", kind="map_wms")
    block(conn, "e-wms", kind="vector", bounds=BAVARIA, state="display_hidden")
    # nothing visible: the first of map, raster, table, vector
    block(conn, "e-hidden", kind="vector", bounds=BAVARIA, state="display_hidden")
    block(conn, "e-hidden", kind="map_wms", state="display_hidden")
    # two visible blocks that are not a WMS, both data: vector comes before raster (F5)
    block(conn, "e-data", kind="vector", bounds=BAVARIA)
    block(conn, "e-data", kind="raster", bounds=BAVARIA)
    # a visible raster block beats a hidden vector block, and its look stays
    block(conn, "e-rlook", kind="raster", bounds=BAVARIA)
    block(conn, "e-rlook", kind="vector", bounds=BAVARIA, state="display_hidden")
    conn.execute(_LOOK, ("e-rlook",))
    # two visible blocks that are not a WMS, an image and data: the data stay before the image (F5)
    block(conn, "e-wmts", kind="map_wmts")
    block(conn, "e-wmts", kind="vector", bounds=BAVARIA)
    # the look of a raster block that goes
    block(conn, "e-look", kind="raster", bounds=BAVARIA, state="display_hidden")
    block(conn, "e-look", kind="vector", bounds=BAVARIA)
    conn.execute(_LOOK, ("e-look",))
    # a check of an art without a block does not stay beside the one of the block
    block(conn, "e-checks", kind="map_wms")
    _check(conn, "e-checks", "map", checked_at=NOW - timedelta(days=5))
    _check(conn, "e-checks", "vector")
    # an entry with one block and one check, and one with two checks and no block (the latest stays)
    block(conn, "e-one", kind="vector", bounds=BAVARIA)
    _check(conn, "e-one", "vector")
    _check(conn, "e-bare", "map", checked_at=NOW - timedelta(days=9))
    _check(conn, "e-bare", "raster", checked_at=NOW - timedelta(days=2))
    for name, art in (("e-vector", "map"), ("e-vector", "vector"), ("e-wms", "map"), ("e-wms", "vector"),
                      ("e-hidden", "vector"), ("e-hidden", "map"), ("e-data", "vector"), ("e-data", "raster"),
                      ("e-rlook", "raster"), ("e-rlook", "vector"), ("e-wmts", "map"), ("e-wmts", "vector"),
                      ("e-look", "raster"), ("e-look", "vector")):
        _check(conn, name, art)


def _kept(conn: psycopg.Connection) -> tuple[dict[str, list[str]], dict[str, list[str]]]:
    blocks: dict[str, list[str]] = {}
    for dataset_id, art in conn.execute("SELECT dataset_id, art FROM public.earthx_listed_display ORDER BY 1, 2"):
        blocks.setdefault(dataset_id, []).append(art)
    checks: dict[str, list[str]] = {}
    for dataset_id, art in conn.execute("SELECT dataset_id, art FROM public.earthx_display_check ORDER BY 1, 2"):
        checks.setdefault(dataset_id, []).append(art)
    return blocks, checks


def test_the_way_back_keeps_one_block_and_one_check_per_entry_and_the_way_forward_works_again(
    conn: psycopg.Connection,
) -> None:
    _entries_for_the_way_back(conn)
    _down(conn)
    blocks, checks = _kept(conn)
    assert blocks == {"e-vector": ["vector"], "e-wms": ["map"], "e-hidden": ["map"], "e-data": ["vector"],
                      "e-rlook": ["raster"], "e-wmts": ["vector"], "e-look": ["vector"], "e-checks": ["map"],
                      "e-one": ["vector"]}
    assert checks == {"e-vector": ["vector"], "e-wms": ["map"], "e-hidden": ["map"], "e-data": ["vector"],
                      "e-rlook": ["raster"], "e-wmts": ["vector"], "e-look": ["vector"], "e-checks": ["map"],
                      "e-one": ["vector"], "e-bare": ["raster"]}
    assert conn.execute("SELECT dataset_id FROM public.earthx_display_raster").fetchall() == [("e-rlook",)], (
        "the look of the block that went is gone, the one of the block that stays is not")
    assert conn.execute("SELECT count(*) FROM information_schema.columns WHERE table_name = 'earthx_display_raster'"
                        " AND column_name = 'art'").fetchone() == (0,)
    assert conn.execute("SELECT 1 FROM public.earthx_migrations WHERE version = '058'").fetchone() is None
    assert conn.execute("SELECT attnotnull FROM pg_attribute WHERE attrelid = 'public.earthx_listed_display'::regclass"
                        " AND attname = 'art'").fetchone() == (False,), "as 057 left the generated column"
    assert "earthx_display_raster_dataset_id_fkey" in _constraints(conn, "earthx_display_raster")
    assert "earthx_display_raster_block_fkey" not in _constraints(conn, "earthx_display_raster")
    # the keys of 057 stand again: one block and one check per entry, the trigger fills the art
    with pytest.raises(psycopg.errors.UniqueViolation), conn.transaction():
        block(conn, "e-one", kind="map_wms")
    assert conn.execute("SELECT count(*) FROM pg_trigger WHERE tgname = 'earthx_display_check_art'").fetchone() == (1,)

    assert apply_migrations(conn) == ("058",)
    assert _kept(conn) == (blocks, checks), "nothing else changes on the way forward"
    assert conn.execute("SELECT art FROM public.earthx_display_raster").fetchall() == [("raster",)]
    block(conn, "e-one", kind="map_wms")
    assert conn.execute("SELECT count(*) FROM public.earthx_listed_display WHERE dataset_id = 'e-one'").fetchone() == (2,)


def test_the_way_back_of_the_art_columns_follows_the_way_back_of_the_keys(conn: psycopg.Connection) -> None:
    entry(conn, "e-a")
    block(conn, "e-a", kind="vector", bounds=BAVARIA)
    _check(conn, "e-a", "vector")
    _down(conn)
    _down(conn, "057_display_block_per_art")
    with pytest.raises(psycopg.errors.UndefinedColumn), conn.transaction():
        conn.execute("SELECT art FROM public.earthx_display_check")
    assert conn.execute("SELECT count(*) FROM pg_proc WHERE proname = 'earthx_display_check_art'").fetchone() == (0,)
    assert conn.execute("SELECT count(*) FROM public.earthx_display_check").fetchone() == (1,)
    assert conn.execute("SELECT count(*) FROM public.earthx_listed_display").fetchone() == (1,)
    assert apply_migrations(conn) == ("057", "058")
    assert conn.execute("SELECT art FROM public.earthx_display_check").fetchone() == ("vector",)
