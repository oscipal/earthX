"""T-C: the worker's SQL on the raster jobs of the display way (migration ``049``; A14 §4.5, §5.3, F13).

Invented rows under ``example.org`` on the rolled-back connection of the tests; the step's own function writes the
requests, so what the worker claims is what the step asks for.
"""

from __future__ import annotations

from datetime import UTC, datetime

import psycopg
import pytest

from earthx.catalog.display_converts import request_convert
from earthx.jobs import display_converts
from tests.integration.listed_rows import insert_row

SOURCE = "https://data.example.org/files/dem.tif"
READ_AT = datetime(2026, 12, 1, 8, 0, tzinfo=UTC)
RESULT = {
    "outcome": "passed", "check_reason": "ok", "deep_outcome": "passed", "deep_reason": "ok",
    "bounds": [8.0, 49.0, 9.0, 50.0], "min_zoom": 0, "max_zoom": 12, "source_bytes": 3456, "seconds": 2.5,
    "peak_mb": 80.0,
    "raster": {"mode": "convert", "format": "geotiff", "bands": 1, "data_type": "uint16", "look": "grey"},
    "look_data": {"colormap": None, "classes": None},
}


def _request(conn: psycopg.Connection, dataset_id: str, size: int | None, *, mode: str = "convert") -> None:
    insert_row(conn, dataset_id)
    request_convert(conn, dataset_id, profile="raster-file", version="v0001", source=SOURCE, host="data.example.org",
                    mode=mode, format_="geotiff", size=size)


def _row(conn: psycopg.Connection, dataset_id: str) -> dict:
    cursor = conn.execute("SELECT * FROM public.earthx_display_convert WHERE dataset_id = %s", (dataset_id,))
    return dict(zip([column.name for column in cursor.description], cursor.fetchone(), strict=True))


def _claim(conn: psycopg.Connection, room: int = 10**12) -> display_converts.Convert | None:
    return display_converts.claim(conn, worker="w1", lease_seconds=60, room=room)


def _claimed_order(conn: psycopg.Connection, room: int = 10**12) -> list[str]:
    names = []
    while (job := _claim(conn, room)) is not None:
        names.append(job.dataset_id)
    return names


def _done(conn: psycopg.Connection, mode: str, *, checked: str, confirmed: str | None = None) -> None:
    conn.execute(
        "UPDATE public.earthx_display_convert SET status = 'done', outcome = 'passed', check_reason = 'ok',"
        " west = 8, south = 49, east = 9, north = 50, min_zoom = 0, max_zoom = 12, look = '{}',"
        " checked_at = now() - %s::interval, confirmed_at = now() - %s::interval WHERE mode = %s",
        (checked, confirmed, mode),
    )


# --- the order (F13) -------------------------------------------------------------------------------------------------


def test_the_smallest_file_goes_first_and_one_without_a_size_last(conn: psycopg.Connection) -> None:
    for name, size in (("d-big", 3000), ("b-small", 100), ("e-none", None), ("c-mid", 500)):
        _request(conn, name, size)
    assert _claimed_order(conn) == ["b-small", "c-mid", "d-big", "e-none"]


def test_equal_sizes_keep_the_order_of_the_requests(conn: psycopg.Connection) -> None:
    for name in ("first", "second", "third"):
        _request(conn, name, 100)
    conn.execute("UPDATE public.earthx_display_convert SET requested_at = now() - interval '1 hour'"
                 " WHERE dataset_id = 'third'")
    assert _claimed_order(conn)[0] == "third"


def test_a_claim_names_the_job_and_uses_an_attempt(conn: psycopg.Connection) -> None:
    _request(conn, "dem", 100)
    job = _claim(conn)
    assert job is not None
    assert (job.dataset_id, job.version, job.source, job.host, job.mode, job.format, job.source_bytes, job.attempt) == (
        "dem", "v0001", SOURCE, "data.example.org", "convert", "geotiff", 100, 1
    )
    row = _row(conn, "dem")
    assert (row["status"], row["worker"], str(row["claim"])) == ("running", "w1", job.claim)
    assert _claim(conn) is None, "a running job is not claimed again"


def test_a_job_that_waits_for_its_retry_is_not_due(conn: psycopg.Connection) -> None:
    _request(conn, "dem", 100)
    job = _claim(conn)
    assert display_converts.finish_failed(conn, job, "time_limit")
    assert _row(conn, "dem")["status"] == "queued"
    assert _claim(conn) is None and display_converts.waiting(conn) == 0


# --- the cap (§4.5) --------------------------------------------------------------------------------------------------


def test_with_a_tight_cap_the_small_ones_run_and_the_large_one_waits_with_store_full(conn: psycopg.Connection) -> None:
    """Plan A14 §10: jobs of three sizes and one without, the cap tight, the small ones run, the large one waits."""
    for name, size in (("big", 5000), ("small", 100), ("mid", 400), ("none", None)):
        _request(conn, name, size)
    assert display_converts.hold(conn, 1000) == 1
    assert _claimed_order(conn, 1000) == ["small", "mid", "none"]
    big = _row(conn, "big")
    assert (big["status"], big["reason"], big["attempts"]) == ("queued", "store_full", 0)
    assert display_converts.held_by_store(conn) == 1
    assert display_converts.waiting(conn) == 1, "it is due, only no room is there"

    assert display_converts.hold(conn, 6000) == 0, "room came free: the reason goes"
    assert _row(conn, "big")["reason"] is None
    job = _claim(conn, 6000)
    assert job is not None and job.dataset_id == "big"


def test_a_job_without_a_size_needs_some_room_and_a_direct_block_none(conn: psycopg.Connection) -> None:
    _request(conn, "copy", None)
    _request(conn, "block", 10**9, mode="direct")
    assert display_converts.hold(conn, 0) == 1
    assert (_row(conn, "copy")["reason"], _row(conn, "block")["reason"]) == ("store_full", None)
    assert _claimed_order(conn, 0) == ["block"]
    assert _row(conn, "copy")["status"] == "queued"


def test_a_copy_of_exactly_the_room_runs(conn: psycopg.Connection) -> None:
    _request(conn, "dem", 1000)
    assert display_converts.hold(conn, 1000) == 0
    assert _claimed_order(conn, 1000) == ["dem"]


def test_a_failure_of_the_run_keeps_its_reason_while_the_job_waits_for_its_retry(conn: psycopg.Connection) -> None:
    _request(conn, "dem", 5000)
    assert display_converts.finish_failed(conn, _claim(conn), "time_limit")
    assert display_converts.hold(conn, 10) == 0
    assert _row(conn, "dem")["reason"] == "time_limit"


def test_a_release_with_a_reason_uses_no_attempt_and_raises_the_size_only(conn: psycopg.Connection) -> None:
    _request(conn, "dem", None)
    job = _claim(conn, 1000)
    assert display_converts.release(conn, job, "store_full", at_least=1001)
    row = _row(conn, "dem")
    assert (row["status"], row["reason"], row["attempts"], row["source_bytes"], row["claim"]) == (
        "queued", "store_full", 0, 1001, None
    )
    again = _claim(conn, 5000)
    assert again is not None and again.attempt == 1 and again.claim != job.claim
    assert display_converts.release(conn, again, at_least=10)
    assert _row(conn, "dem")["source_bytes"] == 1001, "a smaller size does not lower it"
    assert _row(conn, "dem")["reason"] is None


def test_a_release_by_a_stale_attempt_changes_nothing(conn: psycopg.Connection) -> None:
    _request(conn, "dem", 100)
    job = _claim(conn)
    conn.execute("UPDATE public.earthx_display_convert SET claim = gen_random_uuid()")
    assert display_converts.release(conn, job, "store_full") is False
    assert display_converts.heartbeat(conn, job, 60) is False
    assert _row(conn, "dem")["status"] == "running"


@pytest.mark.parametrize("reason", ["Not Found", "x", "https://data.example.org/x"])
def test_a_reason_of_the_wrong_shape_is_refused(conn: psycopg.Connection, reason: str) -> None:
    _request(conn, "dem", 100)
    job = _claim(conn)
    with pytest.raises(ValueError):
        display_converts.release(conn, job, reason)
    with pytest.raises(ValueError):
        display_converts.finish_failed(conn, job, reason)
    assert _row(conn, "dem")["status"] == "running"


def test_an_expired_lease_is_a_lost_attempt_and_then_a_failure(conn: psycopg.Connection) -> None:
    _request(conn, "dem", 100)
    assert _claim(conn) is not None
    conn.execute("UPDATE public.earthx_display_convert SET lease_until = now() - interval '1 second'")
    assert display_converts.waiting(conn) == 1, "the sweep of the thread sees a job whose worker died"
    assert _claim(conn) is not None and _row(conn, "dem")["attempts"] == 2
    conn.execute("UPDATE public.earthx_display_convert SET lease_until = now() - interval '1 second'")
    assert display_converts.waiting(conn) == 0
    assert (_row(conn, "dem")["status"], _row(conn, "dem")["reason"]) == ("failed", "lease_lost")


# --- the end of a job ------------------------------------------------------------------------------------------------


def test_a_passed_result_closes_the_row_within_the_checks_of_the_table(conn: psycopg.Connection) -> None:
    _request(conn, "dem", 100)
    job = _claim(conn)
    assert display_converts.finish_done(conn, job, RESULT, checked_at=READ_AT)
    row = _row(conn, "dem")
    assert (row["status"], row["outcome"], row["check_reason"], row["deep_outcome"], row["deep_reason"]) == (
        "done", "passed", "ok", "passed", "ok"
    )
    assert (row["west"], row["south"], row["east"], row["north"], row["min_zoom"], row["max_zoom"]) == (
        8.0, 49.0, 9.0, 50.0, 0, 12
    )
    assert (row["source_bytes"], row["seconds"], row["peak_mb"], row["checked_at"]) == (3456, 2.5, 80.0, READ_AT)
    assert row["look"] == {"mode": "convert", "format": "geotiff", "bands": 1, "data_type": "uint16", "look": "grey",
                           "colormap": None, "classes": None}
    assert (row["worker"], row["claim"], row["lease_until"], row["reason"], row["confirmed_at"]) == (None,) * 5


def test_a_failed_check_closes_done_without_a_look(conn: psycopg.Connection) -> None:
    _request(conn, "dem", 100)
    failed = {**RESULT, "outcome": "failed", "check_reason": "empty", "deep_outcome": None, "deep_reason": None}
    assert display_converts.finish_done(conn, _claim(conn), failed, checked_at=READ_AT)
    row = _row(conn, "dem")
    assert (row["status"], row["outcome"], row["check_reason"], row["look"]) == ("done", "failed", "empty", None)


def test_a_direct_result_keeps_the_size_of_the_probe(conn: psycopg.Connection) -> None:
    _request(conn, "dem", 7000, mode="direct")
    assert display_converts.finish_done(conn, _claim(conn), {**RESULT, "source_bytes": None}, checked_at=READ_AT)
    assert _row(conn, "dem")["source_bytes"] == 7000


def test_a_result_the_table_refuses_is_refused(conn: psycopg.Connection) -> None:
    _request(conn, "dem", 100)
    job = _claim(conn)
    with pytest.raises(psycopg.errors.CheckViolation), conn.transaction():
        display_converts.finish_done(conn, job, {**RESULT, "check_reason": "empty"}, checked_at=READ_AT)
    with pytest.raises(psycopg.errors.CheckViolation), conn.transaction():
        display_converts.finish_done(conn, job, {**RESULT, "bounds": [8.0, 50.0, 9.0, 49.0]}, checked_at=READ_AT)
    assert _row(conn, "dem")["status"] == "running"


@pytest.mark.parametrize("missing", ["outcome", "bounds", "min_zoom", "peak_mb", "deep_outcome"])
def test_a_result_that_misses_a_number_is_a_value_error(conn: psycopg.Connection, missing: str) -> None:
    _request(conn, "dem", 100)
    job = _claim(conn)
    with pytest.raises(ValueError, match=missing):
        display_converts.finish_done(conn, job, {k: v for k, v in RESULT.items() if k != missing}, checked_at=READ_AT)


def test_a_passed_result_without_its_look_and_a_naive_time_are_refused(conn: psycopg.Connection) -> None:
    _request(conn, "dem", 100)
    job = _claim(conn)
    with pytest.raises(ValueError, match="look"):
        display_converts.finish_done(conn, job, {k: v for k, v in RESULT.items() if k != "raster"}, checked_at=READ_AT)
    with pytest.raises(ValueError, match="timezone"):
        display_converts.finish_done(conn, job, RESULT, checked_at=datetime(2026, 12, 1))


def test_a_result_of_an_attempt_that_lost_the_job_is_not_written(conn: psycopg.Connection) -> None:
    _request(conn, "dem", 100)
    job = _claim(conn)
    conn.execute("UPDATE public.earthx_display_convert SET claim = gen_random_uuid()")
    assert display_converts.finish_done(conn, job, RESULT, checked_at=READ_AT) is False
    assert _row(conn, "dem")["status"] == "running"


def test_a_failure_of_the_run_is_tried_once_more_and_another_stays(conn: psycopg.Connection) -> None:
    _request(conn, "a-run", 100)
    _request(conn, "b-file", 200)
    first, second = _claim(conn), _claim(conn)
    assert display_converts.finish_failed(conn, first, "time_limit")
    assert display_converts.finish_failed(conn, second, "too_large", ("head:binary",))
    assert (_row(conn, "a-run")["status"], _row(conn, "a-run")["reason"]) == ("queued", "time_limit")
    assert _row(conn, "a-run")["requested_at"] > datetime.now(UTC), "not before an hour has passed"
    assert (_row(conn, "b-file")["status"], _row(conn, "b-file")["detail"]) == ("failed", ["head:binary"])


def test_a_detail_that_looks_like_an_address_is_refused(conn: psycopg.Connection) -> None:
    _request(conn, "dem", 100)
    with pytest.raises(ValueError):
        display_converts.finish_failed(conn, _claim(conn), "too_large", ("ctype:https://data.example.org/x",))


# --- the upkeep: copies only -----------------------------------------------------------------------------------------


def test_the_upkeep_touches_copies_only_a_direct_block_stays_done(conn: psycopg.Connection) -> None:
    _request(conn, "copy", 100)
    _request(conn, "block", 100, mode="direct")
    _done(conn, "convert", checked="40 days")
    _done(conn, "direct", checked="40 days")
    assert display_converts.expired(conn) == [("copy", "v0001")]
    assert display_converts.mark_expired(conn, "block", "v0001") is False
    assert display_converts.mark_expired(conn, "block", "v0001", gone=True) is False
    assert display_converts.mark_expired(conn, "copy", "v0001") is True
    assert (_row(conn, "copy")["status"], _row(conn, "block")["status"]) == ("expired", "done")


def test_a_confirmed_copy_is_extended_and_a_confirmed_direct_block_is_left(conn: psycopg.Connection) -> None:
    _request(conn, "copy", 100)
    _request(conn, "block", 100, mode="direct")
    _done(conn, "convert", checked="20 days", confirmed="1 day")
    _done(conn, "direct", checked="20 days", confirmed="1 day")
    extend = display_converts.to_extend(conn)
    assert [(name, version) for name, version, _ in extend] == [("copy", "v0001")]
    when = extend[0][2]
    assert display_converts.mark_extended(conn, "block", "v0001", when) is False
    assert display_converts.mark_extended(conn, "copy", "v0001", when) is True
    assert _row(conn, "copy")["checked_at"] == when
    assert display_converts.expired(conn) == [] and display_converts.to_extend(conn) == []


def test_a_failed_check_has_no_files_to_expire(conn: psycopg.Connection) -> None:
    _request(conn, "dem", 100)
    conn.execute(
        "UPDATE public.earthx_display_convert SET status = 'done', outcome = 'failed', check_reason = 'empty',"
        " west = 8, south = 49, east = 9, north = 50, min_zoom = 0, max_zoom = 12, checked_at = now() - interval '40 days'"
    )
    assert display_converts.expired(conn) == []
