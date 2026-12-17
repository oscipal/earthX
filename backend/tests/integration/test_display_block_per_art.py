"""T-C: an entry has one display block and one check per art (migration ``054``; A23, adr/0039 §19).

The map image of an entry (``map_wms``) and its vector (``vector``) are two blocks of the entry, each with its own
check, tier, state and extent. These tests hold every reader to the same rule: it names the block of its art, and
while ``show_wms`` is off the WMS block counts for nothing. Invented rows under ``example.org`` on the rolled-back
connection of the tests; nothing here touches shared data.
"""

from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta

import psycopg
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from earthx.api.map_image_route import MapImages
from earthx.api.map_image_route import router as map_router
from earthx.api.vector_tile_route import VectorTiles
from earthx.catalog.display import DisplayRules
from earthx.catalog.display_approvals import DisplayApproval, stack_fingerprint
from earthx.catalog.display_checks import (
    CheckResult,
    apply_display_approvals,
    apply_display_changes,
    apply_rechecks,
    assign_batch,
    display_hosts,
    drop_legend,
    due_blocks,
    mark_deep,
    record_checks,
    servable_block,
    servable_blocks,
    servable_sql,
    stack_rows,
    visible_hosts_and_profiles,
)
from earthx.catalog.display_search import DisplayFilter, count_display, display_page, kinds_of
from earthx.catalog.display_store import (
    LISTED_DISPLAY,
    apply_display_licences,
    apply_search_extents,
    listed_display,
)
from earthx.catalog.schema import MIGRATIONS_DIR, apply_migrations
from tests.integration.display_rows import BAVARIA, OFF, TERMS, area_of, block, entry
from tests.integration.listed_rows import AsyncFace

NOW = datetime(2026, 12, 17, 12, tzinfo=UTC)
QUIET = replace(OFF, show_wms=False)
SOUTH = (11.3, 48.25, 11.5, 48.35)


def _both(conn: psycopg.Connection, dataset_id: str = "e-both", *, licence: str = "lic-k1", **values: object) -> None:
    """An entry with a visible WMS block and a visible vector block."""
    entry(conn, dataset_id, licence=licence, bbox=BAVARIA, title=f"Entry {dataset_id}")
    block(conn, dataset_id, kind="map_wms", **values)  # type: ignore[arg-type]
    block(conn, dataset_id, kind="vector", bounds=SOUTH, host="files.example.org")


def _check(conn: psycopg.Connection, dataset_id: str, art: str, **values: object) -> None:
    row = {"art": art, "profile": {"vector": "vector-file", "raster": "raster-file"}.get(art, "map-wms"),
           "host": "maps.example.org", "version": "v1", "outcome": "passed", "reason": "ok", "checked_at": NOW, **values}
    columns = ", ".join(["dataset_id", *row])
    conn.execute(f"INSERT INTO public.earthx_display_check ({columns}) VALUES ({', '.join(['%s'] * (len(row) + 1))})",
                 (dataset_id, *row.values()))


def _states(conn: psycopg.Connection, dataset_id: str) -> dict[str, tuple[str, str | None]]:
    rows = conn.execute("SELECT art, state, hidden_reason FROM public.earthx_listed_display WHERE dataset_id = %s",
                        (dataset_id,)).fetchall()
    return {art: (state, reason) for art, state, reason in rows}


# --- The schema --------------------------------------------------------------------------------------------------------


def test_an_entry_has_one_block_of_each_art(conn: psycopg.Connection) -> None:
    _both(conn)
    block(conn, "e-both", kind="raster", bounds=BAVARIA)
    assert conn.execute("SELECT art, kind FROM public.earthx_listed_display ORDER BY art").fetchall() == [
        ("map", "map_wms"), ("raster", "raster"), ("vector", "vector")]


def test_two_map_images_of_an_entry_are_refused_and_a_second_block_of_one_art_too(conn: psycopg.Connection) -> None:
    entry(conn, "e-a")
    block(conn, "e-a", kind="map_wms")
    for kind in ("map_wms", "map_wmts"):
        with pytest.raises(psycopg.errors.UniqueViolation), conn.transaction():
            block(conn, "e-a", kind=kind)


def test_the_art_follows_the_kind_and_cannot_be_written(conn: psycopg.Connection) -> None:
    entry(conn, "e-a")
    for kind in ("map_wms", "map_wmts", "map_ogcapi"):
        conn.execute("DELETE FROM public.earthx_listed_display")
        block(conn, "e-a", kind=kind)
        assert conn.execute("SELECT art FROM public.earthx_listed_display").fetchone() == ("map",)
    with pytest.raises(psycopg.errors.GeneratedAlways), conn.transaction():
        conn.execute("UPDATE public.earthx_listed_display SET art = 'vector'")


def test_a_check_is_kept_per_art_and_names_a_known_art(conn: psycopg.Connection) -> None:
    entry(conn, "e-a")
    _check(conn, "e-a", "map")
    _check(conn, "e-a", "vector")
    with pytest.raises(psycopg.errors.UniqueViolation), conn.transaction():
        _check(conn, "e-a", "map")
    with pytest.raises(psycopg.errors.CheckViolation), conn.transaction():
        _check(conn, "e-a", "sound")
    conn.execute("DELETE FROM public.earthx_listed_entry WHERE dataset_id = 'e-a'")
    assert conn.execute("SELECT count(*) FROM public.earthx_display_check").fetchone() == (0,)


def test_the_look_of_a_raster_belongs_to_the_raster_block_alone(conn: psycopg.Connection) -> None:
    entry(conn, "e-a")
    block(conn, "e-a", kind="map_wms")
    look = ("INSERT INTO public.earthx_display_raster (dataset_id, version, mode, format, bands, data_type, look,"
            " rescale_min, rescale_max) VALUES ('e-a', 'abcd1234', 'convert', 'geotiff', 1, 'uint16', 'grey', 0, 1)")
    with pytest.raises(psycopg.errors.ForeignKeyViolation), conn.transaction():
        conn.execute(look)  # an image of the entry is no raster block
    block(conn, "e-a", kind="raster", bounds=BAVARIA)
    conn.execute(look)
    conn.execute("DELETE FROM public.earthx_listed_display WHERE kind = 'map_wms'")
    assert conn.execute("SELECT count(*) FROM public.earthx_display_raster").fetchone() == (1,)
    conn.execute("DELETE FROM public.earthx_listed_display WHERE kind = 'raster'")
    assert conn.execute("SELECT count(*) FROM public.earthx_display_raster").fetchone() == (0,)


def _down(conn: psycopg.Connection) -> None:
    conn.execute((MIGRATIONS_DIR / "down" / "054_display_block_per_art.sql").read_text(encoding="utf-8"))


def test_the_way_back_keeps_one_block_and_its_check_and_the_way_forward_names_every_art(conn: psycopg.Connection) -> None:
    _both(conn, "e-both")
    _both(conn, "e-map")
    conn.execute("DELETE FROM public.earthx_listed_display WHERE dataset_id = 'e-map' AND kind = 'vector'")
    entry(conn, "e-none")
    _check(conn, "e-both", "map", outcome="failed", reason="monochrome")
    _check(conn, "e-both", "vector")
    _check(conn, "e-none", "map", checked_at=NOW - timedelta(days=1))
    _check(conn, "e-none", "vector")
    _down(conn)
    assert conn.execute("SELECT dataset_id, kind FROM public.earthx_listed_display ORDER BY 1").fetchall() == [
        ("e-both", "vector"), ("e-map", "map_wms")]
    assert conn.execute("SELECT dataset_id, profile FROM public.earthx_display_check ORDER BY 1").fetchall() == [
        ("e-both", "vector-file"), ("e-none", "vector-file")]
    assert apply_migrations(conn) == ("054",)
    assert conn.execute("SELECT dataset_id, art FROM public.earthx_display_check ORDER BY 1").fetchall() == [
        ("e-both", "vector"), ("e-none", "vector")]
    block(conn, "e-both", kind="map_wms")  # the key is wide again


def test_the_way_back_keeps_the_visible_block_and_among_visible_ones_the_one_that_is_no_wms(
    conn: psycopg.Connection,
) -> None:
    _both(conn, "e-hidden-map")
    _both(conn, "e-hidden-vector")
    _both(conn, "e-hidden-both")
    conn.execute("UPDATE public.earthx_listed_display SET state = 'display_hidden', hidden_reason = 'check_failed'"
                 " WHERE (dataset_id = 'e-hidden-map' AND art = 'map') OR (dataset_id = 'e-hidden-vector'"
                 " AND art = 'vector') OR dataset_id = 'e-hidden-both'")
    _down(conn)
    assert conn.execute("SELECT dataset_id, kind FROM public.earthx_listed_display ORDER BY 1").fetchall() == [
        ("e-hidden-both", "map_wms"), ("e-hidden-map", "vector"), ("e-hidden-vector", "map_wms")]


def test_the_art_of_an_old_check_comes_from_its_block_else_from_its_profile(conn: psycopg.Connection) -> None:
    for name in ("e-block", "e-raster", "e-vector", "e-odd"):
        entry(conn, name)
    block(conn, "e-block", kind="vector", bounds=SOUTH)
    _check(conn, "e-block", "vector", profile="map-wms")
    _check(conn, "e-raster", "map", profile="raster-cube")
    _check(conn, "e-vector", "map", profile="vector-service")
    _check(conn, "e-odd", "vector", profile="mystery")
    _down(conn)
    assert apply_migrations(conn) == ("054",)
    assert dict(conn.execute("SELECT dataset_id, art FROM public.earthx_display_check").fetchall()) == {
        "e-block": "vector", "e-raster": "raster", "e-vector": "vector", "e-odd": "map"}


# --- What may be served -----------------------------------------------------------------------------------------------


def _block_of(conn: psycopg.Connection, art: str, *, rules: DisplayRules = OFF, dataset_id: str = "e-both"):
    return asyncio.run(servable_block(AsyncFace(conn), dataset_id, art, TERMS, rules, frozenset()))  # type: ignore[arg-type]


def test_a_route_gets_the_block_of_its_art(conn: psycopg.Connection) -> None:
    _both(conn)
    wms, vector = _block_of(conn, "map"), _block_of(conn, "vector")
    assert wms.kind.value == "map_wms" and vector.kind.value == "vector"
    assert _block_of(conn, "raster") is None
    served = servable_blocks(conn, TERMS, OFF, frozenset())
    assert sorted(served) == [("e-both", "map"), ("e-both", "vector")]
    assert sorted(servable_blocks(conn, TERMS, OFF, frozenset(), art="vector")) == [("e-both", "vector")]
    assert display_hosts(conn, TERMS, OFF, frozenset()) == {"maps.example.org", "files.example.org"}


def test_a_block_that_is_not_served_leaves_the_other_one_served(conn: psycopg.Connection) -> None:
    _both(conn)
    conn.execute("UPDATE public.earthx_listed_display SET state = 'display_hidden', hidden_reason = 'check_failed'"
                 " WHERE art = 'map'")
    assert _block_of(conn, "map") is None and _block_of(conn, "vector") is not None


def test_while_wms_is_off_the_wms_block_counts_for_nothing_and_the_vector_still_does(conn: psycopg.Connection) -> None:
    _both(conn)
    assert _block_of(conn, "map", rules=QUIET) is None
    assert _block_of(conn, "vector", rules=QUIET).kind.value == "vector"
    assert sorted(servable_blocks(conn, TERMS, QUIET, frozenset())) == [("e-both", "vector")]
    assert display_hosts(conn, TERMS, QUIET, frozenset()) == {"files.example.org"}
    assert conn.execute("SELECT count(*) FROM public.earthx_listed_display").fetchone() == (2,)  # nothing was deleted


def test_a_tombstone_is_gone_for_every_art(conn: psycopg.Connection) -> None:
    _both(conn)
    conn.execute(
        "UPDATE public.earthx_listed_entry SET state = 'tombstone', removed_reason = 'provider_request', "
        "removed_on = '2026-11-29', content = NULL, content_sha256 = NULL, sort_title = NULL, footprint = NULL, "
        "time_span = NULL, regions = NULL, keywords = NULL, data_kind = NULL, category = NULL, account = NULL, "
        "delivery = NULL, publisher = NULL, link_host = NULL, license_ref = NULL"
    )
    assert _block_of(conn, "map") == "gone" and _block_of(conn, "vector") == "gone"


def test_the_vector_route_asks_for_the_vector_and_not_for_the_image(conn: psycopg.Connection) -> None:
    _both(conn)
    entry(conn, "e-wms")
    block(conn, "e-wms", kind="map_wms")
    service = VectorTiles(AsyncFace(conn), TERMS, OFF, frozenset(), store=None)  # type: ignore[arg-type]
    assert asyncio.run(service.block("e-both")).kind.value == "vector"
    assert asyncio.run(service.block("e-wms")) is None


def test_the_map_route_asks_for_the_image_and_not_for_the_vector(conn: psycopg.Connection) -> None:
    class _Reader:
        asked: list[str] = []

        async def fetch(self, url: str, hosts: frozenset[str]):
            self.asked.append(url)
            raise AssertionError("no image is fetched here")

        async def aclose(self) -> None:
            return None

    entry(conn, "e-v")
    block(conn, "e-v", kind="vector", bounds=SOUTH)
    app = FastAPI()
    app.include_router(map_router)
    app.state.earthx_map_images = MapImages(AsyncFace(conn), TERMS, OFF, frozenset(), _Reader())  # type: ignore[arg-type]
    client = TestClient(app)
    assert client.get("/listed/e-v/legend").status_code == 404
    assert client.get("/listed/e-v/map/10/544/355").status_code == 404
    assert _Reader.asked == []


# --- The search and the entry ------------------------------------------------------------------------------------------


def _filter(groups: tuple[str, ...], rules: DisplayRules = OFF, **values: object) -> DisplayFilter:
    """``vector`` is no name of ``display`` yet (A12c); a filter names its kind."""
    kinds = {*kinds_of([g for g in groups if g != "vector"]), *(["vector"] if "vector" in groups else [])}
    return DisplayFilter(tuple(sorted(kinds)), servable_sql(TERMS, rules, frozenset()), **values)  # type: ignore[arg-type]


def _hits(conn: psycopg.Connection, where: DisplayFilter, order: str = "title"):
    apply_search_extents(conn, {}, {"state": 0.0, "subdivision": 0.0})
    return asyncio.run(display_page(AsyncFace(conn), where, order=order, after=None, limit=100))  # type: ignore[arg-type]


def test_an_entry_with_two_asked_blocks_is_one_hit_and_counted_once(conn: psycopg.Connection) -> None:
    _both(conn, "e-a")
    _both(conn, "e-b")
    where = _filter(("map", "vector"), area=area_of(*BAVARIA))
    for order in ("title", "fit"):
        assert [hit.row.dataset_id for hit in _hits(conn, where, order)] == ["e-a", "e-b"]
    assert asyncio.run(count_display(AsyncFace(conn), where, cap=10)) == 2  # type: ignore[arg-type]
    assert asyncio.run(count_display(AsyncFace(conn), _filter(("map", "vector")), cap=1)) == 1  # type: ignore[arg-type]


def test_each_group_finds_the_entry_through_its_own_block(conn: psycopg.Connection) -> None:
    _both(conn)
    for groups in (("wms",), ("map",), ("vector",)):
        assert [hit.row.dataset_id for hit in _hits(conn, _filter(groups))] == ["e-both"]


def _kind_named(conn: psycopg.Connection, *kinds: str) -> str:
    """``earthx:display`` of the entry as the page of a search for ``kinds`` writes it."""
    statement = f"SELECT {listed_display(wms=True, wanted=True)} FROM public.earthx_listed_entry e"
    return conn.execute(statement, {"kinds": list(kinds)}).fetchone()[0]["earthx:display"]["kind"]


def test_the_document_of_a_hit_names_the_block_of_the_kind_asked_for(conn: psycopg.Connection) -> None:
    _both(conn)
    assert _kind_named(conn, "map_wms") == "map_wms"
    assert _kind_named(conn, "map_wms", "map_wmts", "map_ogcapi") == "map_wms"
    assert _kind_named(conn, "vector") == "vector"
    assert _kind_named(conn, "raster") == "vector", "a kind the entry has no block of leaves the rule of the entry"


def test_the_entry_names_the_data_before_the_image_and_the_image_where_the_data_are_not_shown(
    conn: psycopg.Connection,
) -> None:
    _both(conn)
    plain = f"SELECT {LISTED_DISPLAY} FROM public.earthx_listed_entry e"
    assert conn.execute(plain).fetchone()[0]["earthx:display"]["kind"] == "vector"
    quiet = f"SELECT {listed_display(wms=False)} FROM public.earthx_listed_entry e"
    assert conn.execute(quiet).fetchone()[0]["earthx:display"]["kind"] == "vector"
    conn.execute("UPDATE public.earthx_listed_display SET state = 'display_review', approved_on = NULL"
                 " WHERE art = 'vector'")
    assert conn.execute(plain).fetchone()[0]["earthx:display"]["kind"] == "map_wms"
    assert conn.execute(quiet).fetchone()[0] == {}  # the image is off and the vector is not shown yet


def test_while_wms_is_off_an_entry_with_both_blocks_is_found_by_its_vector_and_not_by_its_image(
    conn: psycopg.Connection,
) -> None:
    _both(conn)
    assert [h.row.dataset_id for h in _hits(conn, _filter(("vector",), QUIET))] == ["e-both"]
    assert _hits(conn, _filter(("map",), QUIET)) == [] and _hits(conn, _filter(("wms",), QUIET)) == []
    assert [h.row.dataset_id for h in _hits(conn, _filter(("map", "vector"), QUIET))] == ["e-both"]


def test_each_block_has_its_own_search_area(conn: psycopg.Connection) -> None:
    entry(conn, "e-a", bbox=None)
    block(conn, "e-a", kind="map_wms", bounds=BAVARIA)
    block(conn, "e-a", kind="vector", bounds=SOUTH)
    assert apply_search_extents(conn, {}, {"state": 0.0, "subdivision": 0.0}).written == 2
    boxes = dict(conn.execute("SELECT art, ST_AsText(search_extent) FROM public.earthx_listed_display").fetchall())
    assert boxes["map"] != boxes["vector"] and "11.3 48.25" in boxes["vector"] and "11.2 48.2" in boxes["map"]
    assert apply_search_extents(conn, {}, {"state": 0.0, "subdivision": 0.0}).written == 0


# --- Licence, check, approval ------------------------------------------------------------------------------------------


def test_the_tier_is_worked_out_for_each_block_of_an_entry(conn: psycopg.Connection) -> None:
    _both(conn, licence="lic-k5", tier="display_unmodified")
    apply_display_licences(conn, TERMS, OFF)
    assert _states(conn, "e-both") == {"map": ("display_visible", None), "vector": ("display_hidden", "licence")}
    conn.execute("UPDATE public.earthx_listed_entry SET license_ref = 'lic-k1'")
    apply_display_licences(conn, TERMS, OFF)
    tiers = dict(conn.execute("SELECT art, tier FROM public.earthx_listed_display").fetchall())
    assert tiers == {"map": "display", "vector": "display"}
    assert _states(conn, "e-both")["vector"] == ("display_visible", None)


def test_a_result_is_kept_per_art_and_its_attempts_never_mix(conn: psycopg.Connection) -> None:
    entry(conn, "e-a")
    note = lambda profile, reason: CheckResult("e-a", profile, "h.example.org", None, "noted", reason)  # noqa: E731
    record_checks(conn, [note("map-wms", "no_3857"), note("vector-file", "too_big")], NOW)
    record_checks(conn, [note("map-wms", "no_3857")], NOW + timedelta(days=8))
    rows = conn.execute("SELECT art, profile, reason, attempts FROM public.earthx_display_check ORDER BY art").fetchall()
    assert rows == [("map", "map-wms", "no_3857", 2), ("vector", "vector-file", "too_big", 1)]


def test_a_failed_recheck_hides_its_block_and_brings_back_only_that_one(conn: psycopg.Connection) -> None:
    _both(conn)
    _check(conn, "e-both", "map", outcome="failed", reason="monochrome")
    _check(conn, "e-both", "vector")
    assert apply_rechecks(conn, NOW - timedelta(hours=1)) == (1, 0)
    assert _states(conn, "e-both") == {"map": ("display_hidden", "check_failed"), "vector": ("display_visible", None)}
    conn.execute("UPDATE public.earthx_display_check SET outcome = 'passed', reason = 'ok' WHERE art = 'map'")
    assert apply_rechecks(conn, NOW - timedelta(hours=1)) == (0, 1)
    assert _states(conn, "e-both") == {"map": ("display_visible", None), "vector": ("display_visible", None)}


def test_a_change_of_licence_hides_every_block_of_the_entry_by_its_own_stack(conn: psycopg.Connection) -> None:
    _both(conn)
    _check(conn, "e-both", "map", license_ref="lic-k1", publisher="Example Harvest Office")
    _check(conn, "e-both", "vector", license_ref="lic-k2", publisher="Example Harvest Office")
    assert apply_display_changes(conn) == 1  # only the vector block was approved with another licence
    assert _states(conn, "e-both") == {"map": ("display_visible", None), "vector": ("display_hidden", "changed")}


def _approval(stem: str, pairs: list[tuple[str, str]]) -> DisplayApproval:
    return DisplayApproval(stem=stem, created_on=date(2026, 12, 17), run=1, entries=len(pairs), sources={},
                           fingerprint=stack_fingerprint(pairs), decision="approved", decided_on=date(2026, 12, 17),
                           decided_by="rules", revoked_on=None, reasons=(), sample=())


def test_a_stack_approves_and_a_revoked_one_takes_back_the_block_of_its_art_only(conn: psycopg.Connection) -> None:
    _both(conn, state="display_review", approved=False)
    conn.execute("UPDATE public.earthx_listed_display SET state = 'display_review', approved_on = NULL")
    _check(conn, "e-both", "vector", license_ref="lic-k1", publisher="Example Harvest Office")
    _check(conn, "e-both", "map", license_ref="lic-k1", publisher="Example Harvest Office")
    stack = stack_rows(conn, NOW - timedelta(hours=1))
    assert [(row.dataset_id, row.art) for row in stack] == [("e-both", "map"), ("e-both", "vector")]
    assign_batch(conn, [("e-both", "vector")], "2026-12-17-1")
    assert dict(conn.execute("SELECT art, batch FROM public.earthx_display_check").fetchall()) == {
        "map": None, "vector": "2026-12-17-1"}
    approval = _approval("2026-12-17-1", [("e-both", "v1")])
    assert apply_display_approvals(conn, [approval]).published == {"2026-12-17-1": 1}
    assert _states(conn, "e-both") == {"map": ("display_review", None), "vector": ("display_visible", None)}
    revoked = replace(approval, revoked_on=date(2026, 12, 18))
    assert apply_display_approvals(conn, [revoked]).revoked == {"2026-12-17-1": 1}
    assert _states(conn, "e-both") == {"map": ("display_review", None), "vector": ("display_review", None)}


def test_the_deep_check_marks_the_result_of_its_art(conn: psycopg.Connection) -> None:
    _both(conn)
    _check(conn, "e-both", "map")
    _check(conn, "e-both", "vector")
    mark_deep(conn, {("e-both", "vector"): "passed"})
    assert dict(conn.execute("SELECT art, deep_outcome FROM public.earthx_display_check").fetchall()) == {
        "map": None, "vector": "passed"}


def test_the_hosts_and_profiles_that_are_shown_come_from_each_block_with_its_own_check(conn: psycopg.Connection) -> None:
    _both(conn)
    _check(conn, "e-both", "map", host="maps.example.org")
    _check(conn, "e-both", "vector", host="files.example.org")
    conn.execute("UPDATE public.earthx_listed_display SET state = 'display_review', approved_on = NULL"
                 " WHERE art = 'map'")
    assert visible_hosts_and_profiles(conn) == ({"files.example.org"}, {"vector-file"})


def test_a_legend_that_failed_is_dropped_from_the_image_and_the_vector_keeps_its_style(conn: psycopg.Connection) -> None:
    _both(conn)
    conn.execute("UPDATE public.earthx_listed_display SET legend = 'https://legend.example.org/a.png' WHERE art = 'map'")
    assert drop_legend(conn, ["e-both"]) == 1
    assert dict(conn.execute("SELECT art, legend FROM public.earthx_listed_display").fetchall()) == {
        "map": None, "vector": "style"}


def test_one_block_of_an_entry_is_due_per_run_the_one_checked_longest_ago(conn: psycopg.Connection) -> None:
    _both(conn)
    _check(conn, "e-both", "map", checked_at=NOW - timedelta(days=40))
    _check(conn, "e-both", "vector", checked_at=NOW - timedelta(days=50))
    due = due_blocks(conn, replace(OFF, recheck_days=30), NOW)
    assert [(block_.dataset_id, block_.art) for block_ in due] == [("e-both", "vector")]
    conn.execute("UPDATE public.earthx_display_check SET checked_at = %s WHERE art = 'vector'", (NOW,))
    due = due_blocks(conn, replace(OFF, recheck_days=30), NOW)
    assert [(block_.dataset_id, block_.art) for block_ in due] == [("e-both", "map")]


def test_while_wms_is_off_the_wms_block_is_never_due_and_the_vector_is(conn: psycopg.Connection) -> None:
    _both(conn)
    _check(conn, "e-both", "map", checked_at=NOW - timedelta(days=90))
    _check(conn, "e-both", "vector", checked_at=NOW - timedelta(days=40))
    due = due_blocks(conn, replace(QUIET, recheck_days=30), NOW)
    assert [(block_.dataset_id, block_.art) for block_ in due] == [("e-both", "vector")]


def test_a_block_a_robots_refusal_holds_does_not_keep_the_other_block_of_its_entry_from_its_check(
    conn: psycopg.Connection,
) -> None:
    """The held block is the one checked longest ago every run; passing over it lets the other art come due."""
    _both(conn)
    _check(conn, "e-both", "map", outcome="unchecked", reason="robots", checked_at=NOW - timedelta(days=40))
    _check(conn, "e-both", "vector", checked_at=NOW - timedelta(days=35), host="files.example.org")
    rules = replace(OFF, recheck_days=30)
    assert [(b.art, b.refused) for b in due_blocks(conn, rules, NOW)] == [("map", True)]
    due = due_blocks(conn, rules, NOW, held=lambda b: b.refused)
    assert [(b.art, b.refused) for b in due] == [("vector", False)]
    conn.execute("UPDATE public.earthx_display_check SET checked_at = %s WHERE art = 'vector'", (NOW,))
    due = due_blocks(conn, rules, NOW, held=lambda b: b.refused)
    assert [(b.art, b.refused) for b in due] == [("map", True)]  # nothing else to ask: the run counts it as held


def test_the_search_document_names_a_block_that_may_be_served_not_one_on_a_blocked_host(
    conn: psycopg.Connection,
) -> None:
    _both(conn)
    rules = replace(OFF, show_wms=True)

    def named(blocked: list[str]) -> str:
        condition, params = servable_sql(TERMS, rules, blocked)
        statement = (f"SELECT {listed_display(wms=True, wanted=True, servable=condition)} "
                     "FROM public.earthx_listed_entry e")
        return conn.execute(statement, {**params, "kinds": ["map_wms", "vector"]}).fetchone()[0]["earthx:display"]["kind"]

    assert named([]) == "vector"
    assert named(["files.example.org"]) == "map_wms"
