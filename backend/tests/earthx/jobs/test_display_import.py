"""The thread of the vector imports (adr/0039 §5.2–§5.4, §8.4; A4 plan §3.2, F2, F3).

A real Postgres of its own (the jobs database), the object store double and spawned stand-in children
(``display_targets``); nothing leaves the process tree. Addresses are invented under ``example.org``.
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

from earthx.jobs import display_import, display_imports
from earthx.jobs.config import WorkerConfig
from earthx.jobs.entry import ChildTarget
from earthx.objectstore.display import display_keys, read_range, upload_artifact
from earthx.objectstore.results import Store
from tests.integration.listed_rows import insert_row

FAST: dict[str, Any] = {
    "slots": 1, "lease_seconds": 3.0, "heartbeat_seconds": 0.3, "poll_seconds": 0.2, "terminate_grace_seconds": 1.0,
    "cleanup_first_seconds": 1e9, "cleanup_seconds": 1e9,
}
SOURCE = "https://data.example.org/download/roads?token-free=1"


@pytest.fixture
def entry(db: psycopg.Connection) -> str:
    db.execute("DELETE FROM public.earthx_listed_entry")
    insert_row(db, "entry-a")
    db.execute(
        "INSERT INTO public.earthx_display_import (dataset_id, profile, version, source, host, status)"
        " VALUES ('entry-a', 'vector-file', 'v0001', %s, 'data.example.org', 'queued')",
        (SOURCE,),
    )
    yield "entry-a"
    db.execute("DELETE FROM public.earthx_listed_entry")


def _importer(store: Store, tmp_path: Path, target: str, stopping: threading.Event | None = None):
    config = WorkerConfig(**{**FAST, "workdir": tmp_path / "work"})
    (tmp_path / "work").mkdir(exist_ok=True)
    return display_import.DisplayImporter(
        config, store, name="test-worker", context=multiprocessing.get_context("spawn"),
        stopping=stopping or threading.Event(), connect=lambda: psycopg.connect(autocommit=True),
        database_ok=lambda: None, target=ChildTarget("tests.earthx.jobs.display_targets", target),
    )


def _run(db: psycopg.Connection, store: Store, tmp_path: Path, target: str) -> str:
    job = display_imports.claim(db, worker="test-worker", lease_seconds=30)
    assert job is not None
    return _importer(store, tmp_path, target).import_one(db, job)


def _row(db: psycopg.Connection) -> dict:
    cursor = db.execute("SELECT * FROM public.earthx_display_import WHERE dataset_id = 'entry-a'")
    return dict(zip([c.name for c in cursor.description], cursor.fetchone(), strict=True))


def test_the_labels_of_a_block_of_all_types_reach_the_child_in_its_job(
    db: psycopg.Connection, store: Store, tmp_path: Path, entry: str
) -> None:
    db.execute("UPDATE public.earthx_display_import SET profile = 'vector-service', types = %s",
               ('{"bsp:a": "Gewässer", "bsp:b": "b"}',))
    assert _run(db, store, tmp_path, "block_types") == "passed"


def test_a_passed_import_is_uploaded_read_back_and_closed_with_its_numbers(
    db: psycopg.Connection, store: Store, tmp_path: Path, entry: str, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="earthx.jobs")
    assert _run(db, store, tmp_path, "succeed") == "passed"
    row = _row(db)
    assert (row["status"], row["outcome"], row["check_reason"], row["features"], row["geometry"]) == (
        "done", "passed", "ok", 3, "polygon"
    )
    assert row["peak_mb"] == 20.0 and row["checked_at"] is not None and row["worker"] is None
    assert sorted(key.rsplit("/", 1)[1] for key in display_keys(store)) == ["data.fgb", "style.json", "tiles.pmtiles"]
    assert read_range(store, entry, "v0001", "tiles.pmtiles", 2, 4) == b"2345"
    assert db.execute("SELECT count(*) FROM public.earthx_source_host").fetchone()[0] >= 1, "the turn was taken"
    assert "data.example.org/download" not in caplog.text and "token" not in caplog.text
    assert not (tmp_path / "work" / display_import.WORKDIR).exists()


def test_a_failed_check_closes_done_without_files(db: psycopg.Connection, store: Store, tmp_path: Path, entry: str) -> None:
    assert _run(db, store, tmp_path, "check_fails") == "failed_check"
    assert (_row(db)["status"], _row(db)["outcome"], _row(db)["check_reason"]) == ("done", "failed", "empty")
    assert list(display_keys(store)) == []


def test_tiles_that_read_back_otherwise_are_deleted_again(
    db: psycopg.Connection, store: Store, tmp_path: Path, entry: str
) -> None:
    assert _run(db, store, tmp_path, "wrong_hash") == "readback_failed"
    assert (_row(db)["status"], _row(db)["reason"]) == ("queued", "readback_failed")
    assert list(display_keys(store)) == []


@pytest.mark.parametrize(
    ("target", "code", "status"),
    [
        ("note", "zip_many", "failed"),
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


def test_the_tools_of_a_killed_child_end_with_it(db: psycopg.Connection, store: Store, tmp_path: Path, entry: str) -> None:
    """Review of A4: a tool in its own session would run on without limits after the child was killed."""
    import os
    import time

    assert _run(db, store, tmp_path, "tool_in_group") == "rejected"
    pid = int((tmp_path / "work" / "tool.pid").read_text())
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return
        if Path(f"/proc/{pid}/stat").exists() and Path(f"/proc/{pid}/stat").read_text().split()[2] == "Z":
            return  # ended; only its entry waits for the init of the container
        time.sleep(0.1)
    raise AssertionError("the tool of the killed child still runs")


def test_a_host_that_holds_its_turn_back_frees_the_thread(
    db: psycopg.Connection, store: Store, tmp_path: Path, entry: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Paused:
        waiting = True

        def __init__(self, *args: object, **kwargs: object) -> None:
            pass

        def ask(self, host: str, *, until: float | None = None) -> None:
            pass

        def due_in(self) -> float:
            return 0.1

        def step(self) -> bool:
            return False

        def close(self) -> None:
            pass

    monkeypatch.setattr(display_import, "TurnKeeper", Paused)
    monkeypatch.setattr(display_import, "MAX_TURN_WAIT_S", 0.5)
    assert _run(db, store, tmp_path, "waits") == "host_resting"
    assert (_row(db)["status"], _row(db)["reason"]) == ("queued", "host_resting")


def test_the_details_of_a_failure_are_kept_and_nothing_else(
    db: psycopg.Connection, store: Store, tmp_path: Path, entry: str
) -> None:
    """Otto, 01.12.2026: what a `zip_none` holds is counted; an address or another value the child sends is dropped."""
    assert _run(db, store, tmp_path, "note_with_detail") == "zip_none"
    assert _row(db)["detail"] == ["ext:.xtf", "ext:.ili", "dir:yes"]


def test_too_little_disk_ends_before_the_child(
    db: psycopg.Connection, store: Store, tmp_path: Path, entry: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(display_import, "free_bytes", lambda path: display_import.DISK_BYTES - 1)
    assert _run(db, store, tmp_path, "succeed") == "disk_space"


def test_a_lost_lease_writes_nothing(db: psycopg.Connection, store: Store, tmp_path: Path, entry: str) -> None:
    job = display_imports.claim(db, worker="test-worker", lease_seconds=30)
    assert job is not None
    db.execute("UPDATE public.earthx_display_import SET claim = gen_random_uuid()")  # another attempt took it
    assert _importer(store, tmp_path, "succeed").import_one(db, job) == "lease_lost"
    assert list(display_keys(store)) == []


def test_a_stopping_worker_gives_the_import_back(db: psycopg.Connection, store: Store, tmp_path: Path, entry: str) -> None:
    stopping = threading.Event()
    stopping.set()
    job = display_imports.claim(db, worker="test-worker", lease_seconds=30)
    assert job is not None
    assert _importer(store, tmp_path, "succeed", stopping).import_one(db, job) == "released"
    assert (_row(db)["status"], _row(db)["attempts"]) == ("queued", 0)


def test_the_upkeep_extends_confirmed_files_and_deletes_old_ones(
    db: psycopg.Connection, store: Store, tmp_path: Path, entry: str
) -> None:
    insert_row(db, "entry-b")
    work = tmp_path / "files"
    work.mkdir()
    for name in ("data.fgb", "tiles.pmtiles", "style.json"):
        (work / name).write_bytes(b"x")
    old = datetime.now(UTC) - timedelta(days=40)
    for dataset_id in ("entry-a", "entry-b"):
        upload_artifact(store, dataset_id, "v0001", work, checked_at=old)
    db.execute(
        "INSERT INTO public.earthx_display_import (dataset_id, profile, version, source, host, status)"
        " VALUES ('entry-b', 'vector-file', 'v0001', %s, 'data.example.org', 'queued')", (SOURCE,),
    )
    db.execute(
        "UPDATE public.earthx_display_import SET status = 'done', outcome = 'passed', check_reason = 'ok',"
        " geometry = 'line', features = 1, west = 8, south = 49, east = 9, north = 50, min_zoom = 0, max_zoom = 14,"
        " checked_at = CASE dataset_id WHEN 'entry-a' THEN now() - interval '20 days' ELSE now() - interval '40 days' END,"
        " confirmed_at = CASE dataset_id WHEN 'entry-a' THEN now() - interval '1 day' END"
    )
    _importer(store, tmp_path, "succeed").upkeep(db)
    assert {key.split("/")[1] for key in display_keys(store)} == {"entry-a"}
    rows = dict(db.execute("SELECT dataset_id, status FROM public.earthx_display_import").fetchall())
    assert rows == {"entry-a": "done", "entry-b": "expired"}
    confirmed = db.execute("SELECT confirmed_at, checked_at FROM public.earthx_display_import WHERE dataset_id = 'entry-a'")
    confirmed_at, checked_at = confirmed.fetchone()
    assert checked_at == confirmed_at, "the row carries the time of the confirmation"
    for key in display_keys(store):
        head = store.s3._internal.head_object(Bucket="earthx", Key=key)
        assert datetime.fromisoformat(head["Metadata"]["checked-at"]) == confirmed_at


def test_the_upkeep_marks_a_confirmed_version_gone_when_its_files_are(
    db: psycopg.Connection, store: Store, tmp_path: Path, entry: str
) -> None:
    db.execute(
        "UPDATE public.earthx_display_import SET status = 'done', outcome = 'passed', check_reason = 'ok',"
        " geometry = 'line', features = 1, west = 8, south = 49, east = 9, north = 50, min_zoom = 0, max_zoom = 14,"
        " checked_at = now() - interval '20 days', confirmed_at = now() - interval '1 day'"
    )
    _importer(store, tmp_path, "succeed").upkeep(db)
    assert _row(db)["status"] == "expired"


def test_the_names_of_the_files_are_those_of_the_core() -> None:
    from earthx.processing import vector_import

    assert (display_import.JOB_NAME, display_import.RESULT_NAME, display_import._TILES) == (
        vector_import.JOB_NAME, vector_import.RESULT_NAME, vector_import.TILES_NAME
    )


@pytest.mark.parametrize("display", [True, False])
def test_the_supervisor_runs_the_thread_only_with_the_tools(
    db: psycopg.Connection, store: Store, tmp_path: Path, display: bool
) -> None:
    from earthx.jobs.worker import Supervisor

    supervisor = Supervisor(WorkerConfig(**{**FAST, "workdir": tmp_path / "w"}), store, name="t", display=display)
    supervisor.start()
    try:
        assert ("display" in {thread.name for thread in supervisor._threads}) is display
        assert supervisor.healthy()
    finally:
        supervisor.stop(10)


def test_the_step_and_the_worker_agree_on_failures_of_the_run() -> None:
    """`catalog` may not import `jobs`: the codes the step asks again for are the worker's retryable ones."""
    from earthx.catalog.display_imports import TRANSIENT_IMPORT

    assert TRANSIENT_IMPORT == display_imports.RETRYABLE


def test_the_step_counts_the_numbers_the_worker_keeps_as_details() -> None:
    """The report names the numbers a service import keeps (A4b F14): the step's names are the ones the worker accepts."""
    from earthx.catalog.display_imports import COUNT_DETAILS, SERVICE_COUNTS, SERVICE_NUMBERS

    assert all(display_imports.is_detail(f"{name}:7") for name in COUNT_DETAILS)
    # the shape a table reader refused (B3): counts and a cause, never a cell
    assert all(display_imports.is_detail(d) for d in ("cause:label-values-2", "cols:14", "sheet:6", "sheets:9"))
    assert not any(display_imports.is_detail(d) for d in ("sheet://x", "cols:A B", "sheet:"))
    assert not any(display_imports.is_detail(f"{name}:-1") or display_imports.is_detail(f"{name}:x")
                   for name in COUNT_DETAILS)
    # The report names all but ``matched``, which only the gap is made of.
    assert {key for _, key in SERVICE_NUMBERS} | {"matched"} == SERVICE_COUNTS == COUNT_DETAILS | {"gap"}


def _fill(store: Store, size: int) -> None:
    """Something else under `display/` (a raster copy of A14, say): the cap counts every object there."""
    store.s3._internal.put_object(Bucket=store.s3._config.bucket, Key="display/other/v0009/copy.tif", Body=b"x" * size)


def _capped(store: Store, tmp_path: Path, cap: int):
    importer = _importer(store, tmp_path, "succeed")
    object.__setattr__(importer._config, "display_store_max_bytes", cap)
    return importer


def test_below_the_cap_the_import_runs(db: psycopg.Connection, store: Store, tmp_path: Path, entry: str) -> None:
    _fill(store, 99)
    importer = _capped(store, tmp_path, 100)
    job = display_imports.claim(db, worker="test-worker", lease_seconds=30)
    assert importer.room(db, job) is True
    assert importer.import_one(db, job) == "passed"


def test_at_the_cap_the_import_waits_queued_and_is_logged_once(
    db: psycopg.Connection, store: Store, tmp_path: Path, entry: str, caplog: pytest.LogCaptureFixture
) -> None:
    """F11 of the A4b plan (Otto, 03.12.2026): no attempt used up, the reason kept for the step's count."""
    from earthx.catalog.display_imports import held_by_store

    caplog.set_level(logging.INFO, logger="earthx.jobs")
    _fill(store, 100)
    importer = _capped(store, tmp_path, 100)
    for _ in range(2):
        job = display_imports.claim(db, worker="test-worker", lease_seconds=30)
        assert importer.room(db, job) is False
        assert (_row(db)["status"], _row(db)["reason"], _row(db)["attempts"]) == ("queued", "store_full", 0)
    assert caplog.text.count("display store full") == 1
    assert held_by_store(db) == 1
    assert sorted(display_keys(store)) == ["display/other/v0009/copy.tif"], "nothing of the entry was written"

    store.s3.delete_objects(["display/other/v0009/copy.tif"])
    job = display_imports.claim(db, worker="test-worker", lease_seconds=30)
    assert _row(db)["reason"] is None, "the claim clears the reason"
    assert importer.room(db, job) is True
    assert "display store below its cap" in caplog.text
    assert importer.import_one(db, job) == "passed"
    assert held_by_store(db) == 0


def test_a_store_that_cannot_be_listed_runs_no_import(
    db: psycopg.Connection, store: Store, tmp_path: Path, entry: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    from earthx.objectstore.errors import StoreUnavailable

    def unavailable(store: Store) -> int:
        raise StoreUnavailable("object store ListObjectsV2 failed")

    monkeypatch.setattr(display_import, "display_bytes", unavailable)
    importer = _capped(store, tmp_path, 100)
    job = display_imports.claim(db, worker="test-worker", lease_seconds=30)
    assert importer.room(db, job) is False
    assert (_row(db)["status"], _row(db)["reason"], _row(db)["attempts"]) == ("queued", None, 0)
    assert list(display_keys(store)) == []


def test_the_thread_holds_imports_back_and_waits(
    db: psycopg.Connection, store: Store, tmp_path: Path, entry: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    stopping = threading.Event()
    waits: list[float] = []

    def wait(seconds: float) -> bool:
        waits.append(seconds)
        stopping.set()
        return True

    _fill(store, 100)
    importer = _importer(store, tmp_path, "succeed", stopping)
    object.__setattr__(importer._config, "display_store_max_bytes", 100)
    monkeypatch.setattr(stopping, "wait", wait)
    importer.run()
    assert waits == [display_import.STORE_FULL_WAIT_S]
    assert (_row(db)["status"], _row(db)["reason"]) == ("queued", "store_full")


def test_the_step_counts_the_reason_the_worker_holds_imports_back_with() -> None:
    """`catalog` may not import `jobs`: the query of the step names the worker's code literally."""
    import inspect

    from earthx.catalog import display_imports as step_side

    assert f"reason = '{display_import.STORE_FULL}'" in inspect.getsource(step_side.held_by_store)
