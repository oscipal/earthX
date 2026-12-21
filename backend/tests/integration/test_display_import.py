"""T-C: the vector imports of the display way in Postgres (migration ``044``; adr/0039 §5.2, §5.3; A4 plan §3.2).

Invented rows under ``example.org`` on the rolled-back connections of the tests.
"""

from __future__ import annotations

from datetime import UTC, datetime

import psycopg
import pytest

from earthx.catalog.schema import MIGRATIONS_DIR, apply_migrations
from earthx.jobs import display_imports
from tests.integration.listed_rows import insert_row

SOURCE = "https://data.example.org/files/roads.zip"
READ_AT = datetime(2026, 12, 1, 8, 0, tzinfo=UTC)
RESULT = {
    "outcome": "passed", "check_reason": "ok", "geometry": "line", "features": 12, "source_bytes": 3456,
    "columns_dropped": 0, "west": 8.0, "south": 49.0, "east": 9.0, "north": 50.0, "min_zoom": 0, "max_zoom": 14,
    "seconds": 2.5, "peak_mb": 80.0,
}


def _request(conn: psycopg.Connection, dataset_id: str, version: str = "v0001", **values: object) -> None:
    row = {"profile": "vector-file", "version": version, "source": SOURCE, "host": "data.example.org",
           "status": "queued", **values}
    columns = ", ".join(["dataset_id", *row])
    marks = ", ".join(["%s"] * (len(row) + 1))
    conn.execute(f"INSERT INTO public.earthx_display_import ({columns}) VALUES ({marks})", (dataset_id, *row.values()))


def _row(conn: psycopg.Connection, dataset_id: str) -> dict:
    cursor = conn.execute("SELECT * FROM public.earthx_display_import WHERE dataset_id = %s", (dataset_id,))
    names = [column.name for column in cursor.description]
    return dict(zip(names, cursor.fetchone(), strict=True))


@pytest.fixture
def entry(conn: psycopg.Connection) -> str:
    insert_row(conn, "entry-a")
    return "entry-a"


@pytest.mark.parametrize(
    "values",
    [
        {"status": "waiting"},
        {"profile": "Vector File"},
        {"version": "V1"},
        {"source": "http://data.example.org/x.zip"},
        {"source": "https://user@data.example.org/x.zip"},
        {"host": ""},
        {"status": "running"},
        {"status": "failed"},
        {"status": "done"},
        {"reason": "Not Found"},
        {"outcome": "passed"},
        {"outcome": "passed", "check_reason": "empty"},
        {"outcome": "failed", "check_reason": "ok"},
        {"geometry": "polygons"},
        {"west": 181.0},
        {"south": 10.0, "north": 5.0},
        {"min_zoom": 10, "max_zoom": 5},
        {"attempts": -1},
    ],
)
def test_the_table_refuses_what_no_import_writes(conn: psycopg.Connection, entry: str, values: dict) -> None:
    with pytest.raises(psycopg.errors.CheckViolation):
        _request(conn, entry, **values)


def test_a_request_goes_with_its_entry(conn: psycopg.Connection, entry: str) -> None:
    _request(conn, entry)
    conn.execute("DELETE FROM public.earthx_listed_entry WHERE dataset_id = %s", (entry,))
    assert conn.execute("SELECT count(*) FROM public.earthx_display_import").fetchone()[0] == 0


_SHAPE = """
    SELECT (SELECT array_agg(column_name || ':' || data_type ORDER BY column_name) FROM information_schema.columns
            WHERE table_schema = 'public' AND table_name = 'earthx_display_import'),
           (SELECT array_agg(pg_get_constraintdef(oid) ORDER BY pg_get_constraintdef(oid)) FROM pg_constraint
            WHERE conrelid = 'public.earthx_display_import'::regclass),
           (SELECT array_agg(indexdef ORDER BY indexdef) FROM pg_indexes WHERE tablename = 'earthx_display_import')
"""


def test_the_migration_goes_back_and_forth(conn: psycopg.Connection) -> None:
    shape = conn.execute(_SHAPE).fetchone()
    # The column of 062 and the check of 063 (A24b) lie on this table: back first, so that all come again.
    conn.execute((MIGRATIONS_DIR / "down" / "063_display_import_mixed.sql").read_text(encoding="utf-8"))
    conn.execute((MIGRATIONS_DIR / "down" / "062_display_import_types.sql").read_text(encoding="utf-8"))
    conn.execute((MIGRATIONS_DIR / "down" / "044_display_import.sql").read_text(encoding="utf-8"))
    assert conn.execute("SELECT to_regclass('public.earthx_display_import')").fetchone()[0] is None
    assert conn.execute("SELECT 1 FROM public.earthx_migrations WHERE version = '044'").fetchone() is None
    assert apply_migrations(conn) == ("044", "062", "063")
    assert conn.execute(_SHAPE).fetchone() == shape


def test_mixed_geometry_goes_back_and_forth_and_its_imports_go_with_it(conn: psycopg.Connection, entry: str) -> None:
    shape = conn.execute(_SHAPE).fetchone()
    _request(conn, entry, geometry="mixed")
    with pytest.raises(psycopg.errors.CheckViolation), conn.transaction():
        conn.execute("UPDATE public.earthx_display_import SET geometry = 'collection'")
    conn.execute((MIGRATIONS_DIR / "down" / "063_display_import_mixed.sql").read_text(encoding="utf-8"))
    assert conn.execute("SELECT count(*) FROM public.earthx_display_import").fetchone()[0] == 0
    assert apply_migrations(conn) == ("063",)
    assert conn.execute(_SHAPE).fetchone() == shape


def test_the_labels_of_the_types_go_back_and_forth_and_the_imports_stay(conn: psycopg.Connection, entry: str) -> None:
    shape = conn.execute(_SHAPE).fetchone()
    _request(conn, entry)
    conn.execute((MIGRATIONS_DIR / "down" / "062_display_import_types.sql").read_text(encoding="utf-8"))
    assert "types:jsonb" not in conn.execute(_SHAPE).fetchone()[0]
    assert apply_migrations(conn) == ("062",)
    assert conn.execute(_SHAPE).fetchone() == shape and _row(conn, entry)["types"] is None


@pytest.mark.parametrize("types", ['["a"]', '"a"', '{"a": "' + "x" * 33_000 + '"}'])
def test_the_labels_of_the_types_are_one_small_object(conn: psycopg.Connection, entry: str, types: str) -> None:
    with pytest.raises(psycopg.errors.CheckViolation):
        _request(conn, entry, types=types)


def test_a_block_of_all_types_hands_its_labels_to_the_claim_and_a_new_source_drops_them(
        conn: psycopg.Connection, entry: str) -> None:
    from earthx.catalog.display_imports import request_import

    block = "https://data.example.org/wfs?SERVICE=WFS&REQUEST=GetFeature&TYPENAMES=bsp%3Aa,bsp%3Ab"
    labels = {"bsp:a": "Gewässer", "bsp:b": "b"}
    assert request_import(conn, entry, profile="vector-service", version="v0001", source=block,
                          host="data.example.org", types=labels) == "requested"
    claimed = display_imports.claim(conn, worker="w1", lease_seconds=60)
    assert claimed is not None and claimed.types == labels
    conn.execute("UPDATE public.earthx_display_import SET status = 'failed', reason = 'http_503',"
                 " worker = NULL, lease_until = NULL, claim = NULL, updated_at = now() - interval '30 days'")
    # Asked again for the same source without labels (a recheck that found no draft): they stay.
    assert request_import(conn, entry, profile="vector-service", version="v0001", source=block,
                          host="data.example.org") == "requested"
    assert _row(conn, entry)["types"] == labels
    conn.execute("UPDATE public.earthx_display_import SET requested_at = now() - interval '30 days'")
    assert request_import(conn, entry, profile="vector-service", version="v0002", source=SOURCE,
                          host="data.example.org") == "requested"
    assert _row(conn, entry)["types"] is None, "another source has no labels of a block"


def test_a_claim_takes_the_oldest_request_once(conn: psycopg.Connection) -> None:
    for name in ("entry-a", "entry-b"):
        insert_row(conn, name)
    _request(conn, "entry-b")
    conn.execute("UPDATE public.earthx_display_import SET requested_at = now() - interval '1 hour'")
    _request(conn, "entry-a")
    first = display_imports.claim(conn, worker="w1", lease_seconds=60)
    second = display_imports.claim(conn, worker="w2", lease_seconds=60)
    assert first is not None and second is not None
    assert (first.dataset_id, first.attempt, first.source, first.host) == ("entry-b", 1, SOURCE, "data.example.org")
    assert first.claim != second.claim
    assert second.dataset_id == "entry-a"
    assert display_imports.claim(conn, worker="w3", lease_seconds=60) is None
    assert _row(conn, "entry-b")["worker"] == "w1"


def test_done_keeps_the_numbers_and_the_time_the_source_was_read(conn: psycopg.Connection, entry: str) -> None:
    _request(conn, entry)
    job = display_imports.claim(conn, worker="w1", lease_seconds=60)
    assert job is not None and display_imports.heartbeat(conn, job, 60)
    assert display_imports.finish_done(conn, job, RESULT, checked_at=READ_AT)
    row = _row(conn, entry)
    assert row["status"] == "done" and row["worker"] is None and row["checked_at"] == READ_AT
    assert {name: row[name] for name in RESULT} == RESULT
    assert not display_imports.heartbeat(conn, job, 60), "a closed import has no lease to renew"


def test_done_keeps_the_numbers_of_the_pages_and_leaves_no_detail_of_an_earlier_failure(
        conn: psycopg.Connection, entry: str) -> None:
    # A4b F14, F16: what the report counts per host stands in `detail`, of a passed import as of a failed one.
    _request(conn, entry, profile="vector-service")
    job = display_imports.claim(conn, worker="w1", lease_seconds=60)
    assert job is not None and display_imports.finish_failed(conn, job, "tool_failed", ("step:convert", "exit:1"))
    assert _row(conn, entry)["detail"] == ["step:convert", "exit:1"]
    conn.execute("UPDATE public.earthx_display_import SET requested_at = now() - interval '1 hour'")
    job = display_imports.claim(conn, worker="w1", lease_seconds=60)
    assert job is not None
    result = {**RESULT, "detail": ["pages:12", "read:1200", "matched:1200", "dropped:3"]}
    assert display_imports.finish_done(conn, job, result, checked_at=READ_AT)
    assert _row(conn, entry)["detail"] == ["pages:12", "read:1200", "matched:1200", "dropped:3"]


def test_a_passed_import_without_numbers_has_no_detail(conn: psycopg.Connection, entry: str) -> None:
    _request(conn, entry)
    job = display_imports.claim(conn, worker="w1", lease_seconds=60)
    assert job is not None and display_imports.finish_done(conn, job, {**RESULT, "detail": []}, checked_at=READ_AT)
    assert _row(conn, entry)["detail"] is None


@pytest.mark.parametrize("detail", [["pages:x"], ["pages:12345678901234"], ["host:example.org"], ["ext:.gdb"], ["dup:1"] * 17])
def test_a_passed_import_names_only_whole_numbers_as_details(conn: psycopg.Connection, entry: str, detail: list) -> None:
    _request(conn, entry)
    job = display_imports.claim(conn, worker="w1", lease_seconds=60)
    assert job is not None
    with pytest.raises(ValueError, match="whole numbers"):
        display_imports.finish_done(conn, job, {**RESULT, "detail": detail}, checked_at=READ_AT)


def test_a_failure_names_its_numbers_as_details(conn: psycopg.Connection, entry: str) -> None:
    _request(conn, entry, profile="vector-service")
    job = display_imports.claim(conn, worker="w1", lease_seconds=60)
    assert job is not None
    assert display_imports.finish_failed(conn, job, "paging_unstable", ("pages:3", "read:90", "matched:100", "dup:2"))
    row = _row(conn, entry)
    assert (row["status"], row["reason"], row["detail"]) == ("failed", "paging_unstable",
                                                             ["pages:3", "read:90", "matched:100", "dup:2"])


def test_a_result_that_misses_a_number_is_refused(conn: psycopg.Connection, entry: str) -> None:
    _request(conn, entry)
    job = display_imports.claim(conn, worker="w1", lease_seconds=60)
    assert job is not None
    with pytest.raises(ValueError, match="features"):
        display_imports.finish_done(conn, job, {k: v for k, v in RESULT.items() if k != "features"}, checked_at=READ_AT)
    with pytest.raises(ValueError, match="timezone"):
        display_imports.finish_done(conn, job, RESULT, checked_at=datetime(2026, 12, 1))


def test_a_retryable_failure_waits_once_and_then_stays(conn: psycopg.Connection, entry: str) -> None:
    _request(conn, entry)
    job = display_imports.claim(conn, worker="w1", lease_seconds=60)
    assert job is not None and display_imports.finish_failed(conn, job, "memory_limit")
    row = _row(conn, entry)
    assert row["status"] == "queued" and row["reason"] == "memory_limit"
    assert display_imports.claim(conn, worker="w1", lease_seconds=60) is None, "not before an hour"
    conn.execute("UPDATE public.earthx_display_import SET requested_at = now() - interval '1 minute'")
    again = display_imports.claim(conn, worker="w1", lease_seconds=60)
    assert again is not None and again.attempt == 2
    assert display_imports.finish_failed(conn, again, "memory_limit")
    assert _row(conn, entry)["status"] == "failed"


def test_a_failure_keeps_short_details_only(conn: psycopg.Connection, entry: str) -> None:
    _request(conn, entry)
    job = display_imports.claim(conn, worker="w1", lease_seconds=60)
    assert job is not None
    for bad in (("https://data.example.org/x",), ("ext:.zip",) * 17, ("ext:Upper",)):
        with pytest.raises(ValueError):
            display_imports.finish_failed(conn, job, "zip_none", bad)
    assert display_imports.finish_failed(conn, job, "zip_none", ("ext:.xtf", "dir:yes"))
    assert _row(conn, entry)["detail"] == ["ext:.xtf", "dir:yes"]


def test_a_finding_about_the_source_stays_at_once(conn: psycopg.Connection, entry: str) -> None:
    _request(conn, entry)
    job = display_imports.claim(conn, worker="w1", lease_seconds=60)
    assert job is not None and display_imports.finish_failed(conn, job, "zip_many")
    assert (_row(conn, entry)["status"], _row(conn, entry)["reason"]) == ("failed", "zip_many")
    with pytest.raises(ValueError):
        display_imports.finish_failed(conn, job, "Not a code")


def test_a_newer_version_takes_the_row_from_a_running_attempt(conn: psycopg.Connection, entry: str) -> None:
    _request(conn, entry)
    job = display_imports.claim(conn, worker="w1", lease_seconds=60)
    assert job is not None
    conn.execute(
        "UPDATE public.earthx_display_import SET version = 'v0002', status = 'queued', attempts = 0, worker = NULL,"
        " lease_until = NULL WHERE dataset_id = %s", (entry,)
    )
    assert not display_imports.finish_done(conn, job, RESULT, checked_at=READ_AT)
    assert _row(conn, entry)["status"] == "queued"


def test_a_lost_lease_costs_an_attempt_and_the_last_one_fails(conn: psycopg.Connection, entry: str) -> None:
    _request(conn, entry)
    for attempt in (1, 2):
        job = display_imports.claim(conn, worker="w1", lease_seconds=60)
        assert job is not None and job.attempt == attempt
        conn.execute("UPDATE public.earthx_display_import SET lease_until = now() - interval '1 second'")
    assert display_imports.claim(conn, worker="w1", lease_seconds=60) is None
    assert (_row(conn, entry)["status"], _row(conn, entry)["reason"]) == ("failed", "lease_lost")


def test_release_gives_the_attempt_back(conn: psycopg.Connection, entry: str) -> None:
    _request(conn, entry)
    job = display_imports.claim(conn, worker="w1", lease_seconds=60)
    assert job is not None and display_imports.release(conn, job)
    assert (_row(conn, entry)["status"], _row(conn, entry)["attempts"]) == ("queued", 0)
    again = display_imports.claim(conn, worker="w2", lease_seconds=60)
    assert again is not None and again.attempt == job.attempt
    assert not display_imports.heartbeat(conn, job, 60), "the same attempt number is not the same claim"


def _done(conn: psycopg.Connection, dataset_id: str, read_days_ago: int, confirmed_days_ago: int | None) -> None:
    _request(conn, dataset_id)
    job = display_imports.claim(conn, worker="w1", lease_seconds=60)
    assert job is not None and display_imports.finish_done(conn, job, RESULT, checked_at=READ_AT)
    conn.execute(
        "UPDATE public.earthx_display_import SET checked_at = now() - make_interval(days => %s),"
        " confirmed_at = CASE WHEN %s::int IS NULL THEN NULL ELSE now() - make_interval(days => %s::int) END"
        " WHERE dataset_id = %s",
        (read_days_ago, confirmed_days_ago, confirmed_days_ago, dataset_id),
    )


def test_an_import_whose_check_failed_has_no_files_to_extend_or_expire(conn: psycopg.Connection, entry: str) -> None:
    _done(conn, entry, 40, 1)
    conn.execute("UPDATE public.earthx_display_import SET outcome = 'failed', check_reason = 'empty'")
    assert display_imports.to_extend(conn) == [] and display_imports.expired(conn) == []


def test_a_confirmed_import_is_extended_and_an_unconfirmed_old_one_expires(conn: psycopg.Connection) -> None:
    for name in ("fresh", "confirmed", "old", "too-late"):
        insert_row(conn, name)
    _done(conn, "fresh", 3, None)
    _done(conn, "confirmed", 20, 1)
    _done(conn, "old", 31, None)
    _done(conn, "too-late", 32, 1)
    extend = display_imports.to_extend(conn)
    assert [row[:2] for row in extend] == [("confirmed", "v0001")]
    assert display_imports.mark_extended(conn, "confirmed", "v0001", extend[0][2])
    assert not display_imports.mark_extended(conn, "confirmed", "v0001", extend[0][2]), "only once per confirmation"
    assert display_imports.to_extend(conn) == []
    # Past the window an extension is no longer allowed: confirmed or not, the files go (no row stays done without them).
    assert display_imports.expired(conn) == [("too-late", "v0001"), ("old", "v0001")]
    assert display_imports.mark_expired(conn, "old", "v0001")
    assert _row(conn, "old")["status"] == "expired"
    assert not display_imports.mark_expired(conn, "fresh", "v0001")
    assert not display_imports.mark_expired(conn, "confirmed", "v0001")
    assert display_imports.mark_expired(conn, "confirmed", "v0001", gone=True), "files the bucket rule took"
