"""The thread of the raster jobs (A14; docs/plans/anzeige/a14-raster-dateien.md §4.4, §4.5, §5.3).

A real Postgres of its own (the jobs database), the object store double and spawned stand-in children
(``convert_targets``); nothing leaves the process tree. Addresses are invented under ``example.org``.
"""

from __future__ import annotations

import logging
import multiprocessing
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import psycopg
import pytest

from earthx.catalog.display_converts import request_convert
from earthx.jobs import display_convert, display_converts
from earthx.jobs.config import WorkerConfig
from earthx.jobs.display_import import DisplayImporter
from earthx.jobs.entry import ChildTarget
from earthx.objectstore.display import RASTER_FILES, display_keys, read_range, upload_artifact
from earthx.objectstore.errors import StoreUnavailable
from earthx.objectstore.results import Store
from tests.earthx.jobs import convert_targets
from tests.integration.listed_rows import insert_row

FAST: dict[str, Any] = {
    "slots": 1, "lease_seconds": 3.0, "heartbeat_seconds": 0.3, "poll_seconds": 0.2, "terminate_grace_seconds": 1.0,
    "cleanup_first_seconds": 1e9, "cleanup_seconds": 1e9,
}
SOURCE = "https://data.example.org/download/dem.tif?token-free=1"
FILE_BYTES = len(convert_targets.DATA) + len(convert_targets.LOOK)


def _entry(db: psycopg.Connection, dataset_id: str, *, mode: str = "convert", size: int | None = 99) -> None:
    insert_row(db, dataset_id)
    request_convert(db, dataset_id, profile="raster-file", version="v0001", source=SOURCE, host="data.example.org",
                    mode=mode, format_="geotiff", size=size)


@pytest.fixture(autouse=True)
def _no_entries(db: psycopg.Connection) -> None:
    """The throwaway database of these tests: no listed entry, and so no job, before or after a test."""
    db.execute("DELETE FROM public.earthx_listed_entry")
    yield
    db.execute("DELETE FROM public.earthx_listed_entry")


@pytest.fixture
def entry(db: psycopg.Connection) -> str:
    _entry(db, "entry-a")
    return "entry-a"


def _converter(store: Store, tmp_path: Path, target: str, stopping: threading.Event | None = None):
    config = WorkerConfig(**{**FAST, "workdir": tmp_path / "work"})
    (tmp_path / "work").mkdir(exist_ok=True)
    return display_convert.DisplayConverter(
        config, store, name="test-worker", context=multiprocessing.get_context("spawn"),
        stopping=stopping or threading.Event(), connect=lambda: psycopg.connect(autocommit=True),
        database_ok=lambda: None, target=ChildTarget("tests.earthx.jobs.convert_targets", target),
    )


def _claim(db: psycopg.Connection, room: int = 10**12) -> display_converts.Convert:
    job = display_converts.claim(db, worker="test-worker", lease_seconds=30, room=room)
    assert job is not None
    return job


def _run(db: psycopg.Connection, store: Store, tmp_path: Path, target: str, room: int = 10**12) -> str:
    return _converter(store, tmp_path, target).convert_one(db, _claim(db, room), room)


def _row(db: psycopg.Connection, dataset_id: str = "entry-a") -> dict:
    cursor = db.execute("SELECT * FROM public.earthx_display_convert WHERE dataset_id = %s", (dataset_id,))
    return dict(zip([c.name for c in cursor.description], cursor.fetchone(), strict=True))


def _names(store: Store) -> list[str]:
    return sorted(key.rsplit("/", 1)[1] for key in display_keys(store))


def _fill(store: Store, size: int) -> None:
    """Something else under `display/` (vector files, say): the cap counts every object there."""
    store.s3._internal.put_object(Bucket=store.s3._config.bucket, Key="display/other/v0009/data.fgb", Body=b"x" * size)


def _capped(store: Store, tmp_path: Path, cap: int, target: str = "succeed", stopping: threading.Event | None = None):
    converter = _converter(store, tmp_path, target, stopping)
    object.__setattr__(converter._config, "display_store_max_bytes", cap)
    return converter


def _seen(tmp_path: Path) -> dict:
    import json

    return json.loads((tmp_path / "work" / "job-seen.json").read_text())


# --- one job ---------------------------------------------------------------------------------------------------------


def test_a_passed_copy_is_uploaded_read_back_and_closed_with_its_numbers(
    db: psycopg.Connection, store: Store, tmp_path: Path, entry: str, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="earthx.jobs")
    assert _run(db, store, tmp_path, "succeed") == "passed"
    row = _row(db)
    assert (row["status"], row["outcome"], row["check_reason"], row["deep_outcome"], row["source_bytes"]) == (
        "done", "passed", "ok", "passed", 99
    )
    assert (row["west"], row["north"], row["min_zoom"], row["max_zoom"]) == (8.0, 49.5, 0, 12)
    assert row["peak_mb"] == 20.0 and row["checked_at"] is not None and row["worker"] is None
    assert row["look"]["look"] == "grey" and row["look"]["colormap"] is None, "the facts and the look, side by side"
    assert _names(store) == ["data.tif", "look.json"]
    assert read_range(store, entry, "v0001", "data.tif", 2, 4) == b"2345"
    assert db.execute("SELECT count(*) FROM public.earthx_source_host").fetchone()[0] >= 1, "the turn was taken"
    assert "data.example.org/download" not in caplog.text and "token" not in caplog.text
    assert not (tmp_path / "work" / display_convert.WORKDIR).exists()
    asked = _seen(tmp_path)
    assert (asked["mode"], asked["format"], asked["room_limited"]) == ("convert", "geotiff", False)
    assert asked["max_bytes"] == display_convert.MAX_SOURCE_BYTES


def test_the_download_is_limited_to_the_room_left(db: psycopg.Connection, store: Store, tmp_path: Path, entry: str) -> None:
    assert _run(db, store, tmp_path, "succeed", room=1000) == "passed"
    assert (_seen(tmp_path)["max_bytes"], _seen(tmp_path)["room_limited"]) == (1000, True)


def test_a_direct_read_uploads_nothing_and_keeps_the_size_of_the_probe(
    db: psycopg.Connection, store: Store, tmp_path: Path
) -> None:
    _entry(db, "entry-a", mode="direct", size=5000)
    assert _run(db, store, tmp_path, "succeed", room=0) == "passed"
    row = _row(db)
    assert (row["status"], row["outcome"], row["source_bytes"], row["mode"]) == ("done", "passed", 5000, "direct")
    assert row["look"] is not None
    assert list(display_keys(store)) == []
    assert _seen(tmp_path)["mode"] == "direct" and _seen(tmp_path)["room_limited"] is False


def test_a_direct_read_needs_no_free_disk(
    db: psycopg.Connection, store: Store, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _entry(db, "entry-a", mode="direct")
    monkeypatch.setattr(display_convert, "free_bytes", lambda path: 0)
    assert _run(db, store, tmp_path, "succeed") == "passed"


def test_a_failed_check_closes_done_without_files_and_without_a_look(
    db: psycopg.Connection, store: Store, tmp_path: Path, entry: str
) -> None:
    assert _run(db, store, tmp_path, "check_fails") == "failed_check"
    row = _row(db)
    assert (row["status"], row["outcome"], row["check_reason"], row["deep_outcome"]) == ("done", "failed", "empty", None)
    assert row["look"] is None
    assert list(display_keys(store)) == []


@pytest.mark.parametrize("target", ["wrong_hash", "no_readback", "bad_range"])
def test_a_copy_that_reads_back_otherwise_is_deleted_again(
    db: psycopg.Connection, store: Store, tmp_path: Path, entry: str, target: str
) -> None:
    assert _run(db, store, tmp_path, target) == "readback_failed"
    assert (_row(db)["status"], _row(db)["reason"]) == ("queued", "readback_failed")
    assert list(display_keys(store)) == []


def test_a_result_the_table_refuses_is_a_note_and_leaves_no_files(
    db: psycopg.Connection, store: Store, tmp_path: Path, entry: str
) -> None:
    assert _run(db, store, tmp_path, "refused_by_the_table") == "unknown"
    assert (_row(db)["status"], _row(db)["reason"]) == ("queued", "unknown")
    assert list(display_keys(store)) == []


@pytest.mark.parametrize(
    ("target", "code", "status"),
    [
        ("note", "too_large", "failed"),
        ("bad_code", "unknown", "queued"),
        ("other_host", "rejected", "failed"),
        ("killed", "memory_limit", "queued"),
        ("silent", "child_crashed", "queued"),
    ],
)
def test_every_other_end_is_a_code_never_a_crash_of_the_worker(
    db: psycopg.Connection, store: Store, tmp_path: Path, entry: str, target: str, code: str, status: str
) -> None:
    assert _run(db, store, tmp_path, target) == code
    assert (_row(db)["status"], _row(db)["reason"]) == (status, code)
    assert list(display_keys(store)) == []


def test_the_details_of_a_failure_are_kept(db: psycopg.Connection, store: Store, tmp_path: Path, entry: str) -> None:
    assert _run(db, store, tmp_path, "note") == "too_large"
    assert _row(db)["detail"] == ["head:binary"]


@pytest.mark.parametrize(
    "detail", ["bands:17", "dtype:complex64", "files:outside", "size:pixels", "size:copy", "head:binary", "ext:.xtf"]
)
def test_the_details_the_raster_core_names_pass_the_supervisor_and_an_address_does_not(detail: str) -> None:
    class Process:
        def kill(self) -> None:
            raise AssertionError("a failure with details is no wrong message")

    said = [detail, "size:https://data.example.org/a", "size:a//b", "size:", "size:UPPER", "pixels", "other:1"]
    kind, (code, kept) = DisplayImporter._read(("failed", "too_large", said), None, Process())  # type: ignore[arg-type]
    assert (kind, code, kept) == ("failed", "too_large", (detail,))


def test_the_convert_thread_logs_no_dataset_id(
    db: psycopg.Connection, store: Store, tmp_path: Path, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    caplog.set_level(logging.DEBUG)
    _entry(db, "entry-secret-a")
    assert _run(db, store, tmp_path, "succeed") == "passed"
    _entry(db, "entry-secret-b")

    def broken(*args: Any, **kwargs: Any) -> None:
        raise RuntimeError("entry-secret-b")

    monkeypatch.setattr(display_convert.DisplayConverter, "_publish", broken)
    assert _run(db, store, tmp_path, "succeed") == "unknown"
    records = [record for record in caplog.records if record.name == "earthx.jobs"]
    assert {record.getMessage() for record in records} >= {"display convert ended", "display convert failed"}
    for record in records:
        assert "entry-secret" not in " ".join([record.getMessage(), *(str(value) for value in vars(record).values())])
        assert not hasattr(record, "dataset")


def test_too_little_disk_ends_before_the_child(
    db: psycopg.Connection, store: Store, tmp_path: Path, entry: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(display_convert, "free_bytes", lambda path: display_convert.DISK_BYTES - 1)
    assert _run(db, store, tmp_path, "succeed") == "disk_space"
    assert not (tmp_path / "work" / "job-seen.json").exists(), "the child never ran"


def test_a_lost_lease_writes_nothing(db: psycopg.Connection, store: Store, tmp_path: Path, entry: str) -> None:
    job = _claim(db)
    db.execute("UPDATE public.earthx_display_convert SET claim = gen_random_uuid()")  # another attempt took it
    assert _converter(store, tmp_path, "succeed").convert_one(db, job, 10**12) == "lease_lost"
    assert list(display_keys(store)) == []


def test_a_stopping_worker_gives_the_job_back(db: psycopg.Connection, store: Store, tmp_path: Path, entry: str) -> None:
    stopping = threading.Event()
    stopping.set()
    job = _claim(db)
    assert _converter(store, tmp_path, "succeed", stopping).convert_one(db, job, 10**12) == "released"
    assert (_row(db)["status"], _row(db)["attempts"]) == ("queued", 0)


# --- the cap ---------------------------------------------------------------------------------------------------------


def test_a_child_that_meets_the_room_gives_the_job_back_without_an_attempt(
    db: psycopg.Connection, store: Store, tmp_path: Path
) -> None:
    _entry(db, "entry-a", size=None)
    assert _run(db, store, tmp_path, "store_full", room=1000) == "store_full"
    row = _row(db)
    assert (row["status"], row["reason"], row["attempts"], row["source_bytes"]) == ("queued", "store_full", 0, 1001)
    assert display_converts.hold(db, 1000) == 1, "it waits for more room than it had"
    assert display_converts.claim(db, worker="w", lease_seconds=30, room=1000) is None
    assert display_converts.claim(db, worker="w", lease_seconds=30, room=1001) is not None


def test_files_that_no_longer_fit_are_not_uploaded_and_the_job_waits_for_their_size(
    db: psycopg.Connection, store: Store, tmp_path: Path, entry: str, caplog: pytest.LogCaptureFixture
) -> None:
    """Others used the room since the claim: the store is listed once more right before the upload."""
    caplog.set_level(logging.INFO, logger="earthx.jobs")
    db.execute("UPDATE public.earthx_display_convert SET source_bytes = 10")
    _fill(store, 90)
    converter = _capped(store, tmp_path, 100)
    assert converter.convert_one(db, _claim(db, room=50), 50) == "store_full"
    row = _row(db)
    assert (row["status"], row["reason"], row["attempts"], row["source_bytes"]) == (
        "queued", "store_full", 0, FILE_BYTES
    )
    assert _names(store) == ["data.fgb"], "nothing of the copy was uploaded"
    assert caplog.text.count("display store full") == 1


def test_files_that_fit_exactly_are_uploaded(db: psycopg.Connection, store: Store, tmp_path: Path, entry: str) -> None:
    db.execute("UPDATE public.earthx_display_convert SET source_bytes = 10")
    _fill(store, 100 - FILE_BYTES)
    assert _capped(store, tmp_path, 100).convert_one(db, _claim(db, room=50), 50) == "passed"
    assert _names(store) == ["data.fgb", "data.tif", "look.json"]


def test_a_store_that_cannot_be_listed_before_the_upload_gives_the_job_back_without_a_reason(
    db: psycopg.Connection, store: Store, tmp_path: Path, entry: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    def unavailable(store: Store) -> int:
        raise StoreUnavailable("object store ListObjectsV2 failed")

    monkeypatch.setattr(display_convert, "display_bytes", unavailable)
    assert _run(db, store, tmp_path, "succeed") == "released"
    assert (_row(db)["status"], _row(db)["reason"], _row(db)["attempts"]) == ("queued", None, 0)
    assert list(display_keys(store)) == []


def _stopping_at(stopping: threading.Event, waits: list[float], monkeypatch: pytest.MonkeyPatch) -> None:
    def wait(seconds: float) -> bool:
        waits.append(seconds)
        stopping.set()
        return True

    monkeypatch.setattr(stopping, "wait", wait)


def test_a_large_copy_waits_with_store_full_while_the_small_ones_behind_it_run(
    db: psycopg.Connection, store: Store, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """F13 and §4.5: three sizes and one without, the cap tight; the smaller ones run, the large one waits."""
    caplog.set_level(logging.INFO, logger="earthx.jobs")
    for name, size in (("big", 500), ("c-small", 10), ("b-mid", 20), ("unknown", None)):
        _entry(db, name, size=size)
    _fill(store, 900)
    stopping, waits = threading.Event(), []
    _stopping_at(stopping, waits, monkeypatch)
    converter = _capped(store, tmp_path, 1000, stopping=stopping)
    converter.run()
    rows = {name: _row(db, name) for name in ("big", "c-small", "b-mid", "unknown")}
    assert [rows[name]["status"] for name in ("c-small", "b-mid", "unknown")] == ["done"] * 3
    order = db.execute(
        "SELECT dataset_id FROM public.earthx_display_convert WHERE status = 'done' ORDER BY checked_at"
    ).fetchall()
    assert [name for (name,) in order] == ["c-small", "b-mid", "unknown"], "the smallest first, no size last"
    assert (rows["big"]["status"], rows["big"]["reason"], rows["big"]["attempts"]) == ("queued", "store_full", 0)
    assert waits == [display_convert.STORE_FULL_WAIT_S]
    assert caplog.text.count("display store full") == 1
    assert display_converts.held_by_store(db) == 1
    assert sorted({key.split("/")[1] for key in display_keys(store)}) == ["b-mid", "c-small", "other", "unknown"]


def test_the_thread_runs_a_held_copy_once_space_is_free(
    db: psycopg.Connection, store: Store, tmp_path: Path, entry: str, monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger="earthx.jobs")
    db.execute("UPDATE public.earthx_display_convert SET source_bytes = 500")
    _fill(store, 900)
    stopping, waits = threading.Event(), []
    _stopping_at(stopping, waits, monkeypatch)
    converter = _capped(store, tmp_path, 1000, stopping=stopping)
    converter.run()
    assert (_row(db)["status"], _row(db)["reason"]) == ("queued", "store_full")

    store.s3.delete_objects(["display/other/v0009/data.fgb"])
    stopping.clear()
    _stopping_at(stopping, waits, monkeypatch)
    converter.run()
    assert (_row(db)["status"], _row(db)["outcome"]) == ("done", "passed")
    assert "display store below its cap" in caplog.text


def test_a_store_that_cannot_be_listed_runs_no_copy_but_a_direct_read(
    db: psycopg.Connection, store: Store, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _entry(db, "copy", size=1)
    _entry(db, "direct", mode="direct", size=10**6)

    def unavailable(store: Store) -> int:
        raise StoreUnavailable("object store ListObjectsV2 failed")

    monkeypatch.setattr(display_convert, "display_bytes", unavailable)
    stopping, waits = threading.Event(), []
    _stopping_at(stopping, waits, monkeypatch)
    _capped(store, tmp_path, 100, stopping=stopping).run()
    assert (_row(db, "direct")["status"], _row(db, "copy")["status"], _row(db, "copy")["reason"]) == (
        "done", "queued", None
    )
    assert waits == [display_convert.STORE_FULL_WAIT_S]


def test_the_thread_waits_a_poll_where_nothing_is_queued(
    db: psycopg.Connection, store: Store, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stopping, waits = threading.Event(), []

    _stopping_at(stopping, waits, monkeypatch)
    _converter(store, tmp_path, "succeed", stopping).run()
    assert waits == [FAST["poll_seconds"]]


# --- upkeep ----------------------------------------------------------------------------------------------------------


def test_the_upkeep_extends_confirmed_copies_and_deletes_old_ones_and_leaves_direct_blocks(
    db: psycopg.Connection, store: Store, tmp_path: Path
) -> None:
    for name, mode in (("entry-a", "convert"), ("entry-b", "convert"), ("entry-c", "direct")):
        _entry(db, name, mode=mode)
    work = tmp_path / "files"
    work.mkdir()
    (work / "data.tif").write_bytes(b"tif")
    (work / "look.json").write_text("{}")
    old = datetime.now(UTC) - timedelta(days=40)
    for dataset_id in ("entry-a", "entry-b"):
        upload_artifact(store, dataset_id, "v0001", work, checked_at=old, files=RASTER_FILES)
    db.execute(
        "UPDATE public.earthx_display_convert SET status = 'done', outcome = 'passed', check_reason = 'ok',"
        " west = 8, south = 49, east = 9, north = 50, min_zoom = 0, max_zoom = 12, look = '{}',"
        " checked_at = CASE dataset_id WHEN 'entry-a' THEN now() - interval '20 days' ELSE now() - interval '40 days' END,"
        " confirmed_at = CASE dataset_id WHEN 'entry-a' THEN now() - interval '1 day' END"
    )
    _converter(store, tmp_path, "succeed").upkeep(db)
    assert {key.split("/")[1] for key in display_keys(store)} == {"entry-a"}
    rows = dict(db.execute("SELECT dataset_id, status FROM public.earthx_display_convert").fetchall())
    assert rows == {"entry-a": "done", "entry-b": "expired", "entry-c": "done"}
    confirmed_at, checked_at = db.execute(
        "SELECT confirmed_at, checked_at FROM public.earthx_display_convert WHERE dataset_id = 'entry-a'"
    ).fetchone()
    assert checked_at == confirmed_at, "the row carries the time of the confirmation"
    for key in display_keys(store):
        head = store.s3._internal.head_object(Bucket="earthx", Key=key)
        assert datetime.fromisoformat(head["Metadata"]["checked-at"]) == confirmed_at
        assert head["ContentType"] == RASTER_FILES[key.rsplit("/", 1)[1]]


def test_the_upkeep_marks_a_confirmed_version_gone_when_its_files_are(
    db: psycopg.Connection, store: Store, tmp_path: Path, entry: str
) -> None:
    db.execute(
        "UPDATE public.earthx_display_convert SET status = 'done', outcome = 'passed', check_reason = 'ok',"
        " west = 8, south = 49, east = 9, north = 50, min_zoom = 0, max_zoom = 12, look = '{}',"
        " checked_at = now() - interval '20 days', confirmed_at = now() - interval '1 day'"
    )
    _converter(store, tmp_path, "succeed").upkeep(db)
    assert _row(db)["status"] == "expired"


# --- what holds the sides together -----------------------------------------------------------------------------------


def test_the_names_and_limits_are_those_of_the_core() -> None:
    from earthx.processing import raster_convert

    assert (display_convert.JOB_NAME, display_convert.RESULT_NAME, display_convert.DATA_NAME) == (
        raster_convert.JOB_NAME, raster_convert.RESULT_NAME, raster_convert.DATA_NAME
    )
    assert set(RASTER_FILES) == {raster_convert.DATA_NAME, raster_convert.LOOK_NAME}
    assert display_convert.MAX_SOURCE_BYTES == raster_convert.RasterLimits().max_source_bytes


def test_the_step_and_the_worker_agree_on_failures_of_the_run() -> None:
    """`catalog` may not import `jobs`: the codes the step asks again for are the worker's retryable ones, for the
    raster jobs as for the vector imports."""
    from earthx.catalog.display_imports import TRANSIENT_IMPORT

    assert TRANSIENT_IMPORT == display_converts.RETRYABLE


def test_the_step_counts_the_reason_the_worker_holds_copies_back_with(db: psycopg.Connection) -> None:
    """`catalog` may not import `jobs`: the query of the step names the worker's code literally, and counts the rows the
    worker's own count does."""
    import inspect

    from earthx.catalog import display_converts as step_side

    assert f"reason = '{display_converts.STORE_FULL}'" in inspect.getsource(step_side.held_converts)
    _entry(db, "held")
    db.execute("UPDATE public.earthx_display_convert SET reason = %s", (display_converts.STORE_FULL,))
    assert step_side.held_converts(db) == display_converts.held_by_store(db) == 1


def test_the_reason_a_copy_waits_with_is_the_one_of_the_vector_imports() -> None:
    from earthx.jobs import display_import

    assert display_converts.STORE_FULL == display_import.STORE_FULL == display_convert.STORE_FULL


@pytest.mark.parametrize("raster", [True, False])
def test_the_supervisor_runs_the_thread_only_where_asked(
    db: psycopg.Connection, store: Store, tmp_path: Path, raster: bool
) -> None:
    from earthx.jobs.worker import Supervisor

    supervisor = Supervisor(WorkerConfig(**{**FAST, "workdir": tmp_path / "w"}), store, name="t", raster=raster)
    supervisor.start()
    try:
        assert ("display-convert" in {thread.name for thread in supervisor._threads}) is raster
        assert supervisor.healthy()
    finally:
        supervisor.stop(10)


def test_the_supervisor_clears_the_work_directory_of_a_copy_that_was_cut_off(
    db: psycopg.Connection, store: Store, tmp_path: Path
) -> None:
    from earthx.jobs.worker import Supervisor

    left = tmp_path / "w" / display_convert.WORKDIR
    left.mkdir(parents=True)
    (left / "source").write_bytes(b"x")
    supervisor = Supervisor(WorkerConfig(**{**FAST, "workdir": tmp_path / "w"}), store, name="t")
    supervisor.start()
    supervisor.stop(10)
    assert not left.exists()
