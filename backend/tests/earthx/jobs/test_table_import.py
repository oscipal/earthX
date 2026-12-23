"""The thread of the table imports (A21c PR 2; plan §8.3, §8.4, §17.9).

A real Postgres of its own (the jobs database), the object store double and spawned stand-in children
(``table_targets``); nothing leaves the process tree. Addresses are invented under ``example.org``.
"""

from __future__ import annotations

import json
import logging
import multiprocessing
import threading
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import psycopg
import pytest

from earthx.catalog.table_imports import request_table_import
from earthx.jobs import display_import, display_imports, table_import, table_imports
from earthx.jobs.config import WorkerConfig
from earthx.jobs.entry import ChildTarget
from earthx.objectstore.display import TABLE_FILES, display_keys, read_range, upload_artifact
from earthx.objectstore.results import Store
from tests.earthx.jobs import table_targets
from tests.integration.listed_rows import insert_row

FAST = {
    "slots": 1, "lease_seconds": 3.0, "heartbeat_seconds": 0.3, "poll_seconds": 0.2, "terminate_grace_seconds": 1.0,
    "cleanup_first_seconds": 1e9, "cleanup_seconds": 1e9,
}
SOURCE = "https://stat.example.org/tables/population.csv"
STAND = "2099-12-31"


@pytest.fixture(autouse=True)
def _no_entries(db: psycopg.Connection) -> None:
    """The throwaway database of these tests: no listed entry and no boundary set before or after a test."""
    for table in ("earthx_listed_entry", "earthx_boundary_set"):
        db.execute(f"DELETE FROM public.{table}")
    yield
    for table in ("earthx_listed_entry", "earthx_boundary_set"):
        db.execute(f"DELETE FROM public.{table}")


def _set(db: psycopg.Connection, set_id: str, country: str, key: str) -> None:
    db.execute(
        """
        INSERT INTO public.earthx_boundary_set (set_id, stand, source_id, country, level, source, layer, key_field,
            name_field, key_form, area_km2, licence_ref, attribution, status, built_sha256, pinned, areas, area_sum_km2,
            tiles, tiles_bytes, largest_tile_bytes, west, south, east, north, min_zoom, max_zoom, built_at)
        VALUES (%s, %s, 'xx-example', %s, %s, 'https://boundaries.example.org/a', 'layer', 'ars', 'gen', 'ars', 1000,
            'lic-k1', 'Example', 'built', repeat('a', 64), false, 1, 1000, 1, 100, 100, 5, 47, 15, 55, 0, 12, now())
        """,
        (set_id, STAND, country, set_id[3:]),
    )
    db.execute(
        "INSERT INTO public.earthx_boundary_key (set_id, stand, key, name, area_km2, west, south, east, north,"
        " label_lon, label_lat) VALUES (%s, %s, %s, 'Alpha', 96.0, 10.3, 47.8, 10.4, 47.9, 10.35, 47.85)",
        (set_id, STAND, key),
    )


@pytest.fixture
def entry(db: psycopg.Connection) -> str:
    insert_row(db, "entry-a")
    _set(db, "de-municipality", "DE", "099990000001")
    _set(db, "ch-municipality", "CH", "CH-1")
    assert request_table_import(db, "entry-a", version="v0001", source=SOURCE, host="stat.example.org",
                                country="DE") == "requested"
    return "entry-a"


def _importer(store: Store, tmp_path: Path, target: str, stopping: threading.Event | None = None):
    (tmp_path / "work").mkdir(exist_ok=True)
    return table_import.TableImporter(
        WorkerConfig(**{**FAST, "workdir": tmp_path / "work"}), store, name="test-worker",
        context=multiprocessing.get_context("spawn"), stopping=stopping or threading.Event(),
        connect=lambda: psycopg.connect(autocommit=True), database_ok=lambda: None,
        target=ChildTarget("tests.earthx.jobs.table_targets", target),
    )


def _claim(db: psycopg.Connection) -> table_imports.TableImport:
    job = table_imports.claim(db, worker="test-worker", lease_seconds=30)
    assert job is not None
    return job


def _run(db: psycopg.Connection, store: Store, tmp_path: Path, target: str) -> str:
    return _importer(store, tmp_path, target).import_one(db, _claim(db))


def _row(db: psycopg.Connection) -> dict:
    cursor = db.execute("SELECT * FROM public.earthx_table_import WHERE dataset_id = 'entry-a'")
    return dict(zip([c.name for c in cursor.description], cursor.fetchone(), strict=True))


def _names(store: Store) -> list[str]:
    return sorted(key.split("/", 2)[2] for key in display_keys(store))


# --- one table -------------------------------------------------------------------------------------------------------


def test_a_passed_table_is_uploaded_read_back_and_closed_with_its_numbers(
    db: psycopg.Connection, store: Store, tmp_path: Path, entry: str, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="earthx.jobs")
    assert _run(db, store, tmp_path, "succeed") == "passed"
    row = _row(db)
    assert (row["status"], row["outcome"], row["check_reason"], row["format"]) == ("done", "passed", "ok", "csv")
    assert (row["boundary_set"], str(row["boundary_stand"]), row["regions"], row["matched"]) == (
        "de-municipality", STAND, 4, 4
    )
    assert (row["rows_other_level"], row["measures"], row["periods"], row["source_bytes"]) == (1, 2, 3, 321)
    assert (row["west"], row["south"], row["east"], row["north"]) == (9.0, 53.0, 10.0, 54.0)
    assert row["detail"] == ["resting:2", "repeats:breakdown"], "rows of a resting level and the cause of repeats"
    assert row["peak_mb"] == 20.0 and row["checked_at"] is not None and row["worker"] is None
    assert _names(store) == ["v0001/values.json.gz"]
    assert read_range(store, entry, "v0001", "values.json.gz", 0, len(table_targets.VALUES)) == table_targets.VALUES
    assert db.execute("SELECT count(*) FROM public.earthx_source_host").fetchone()[0] >= 1, "the turn was taken"
    assert not (tmp_path / "work" / table_import.WORKDIR).exists()


def test_the_child_is_given_the_table_its_country_and_only_that_countrys_sets(
    db: psycopg.Connection, store: Store, tmp_path: Path, entry: str
) -> None:
    _run(db, store, tmp_path, "succeed")
    job = json.loads((tmp_path / "work" / "job-seen.json").read_text())
    assert (job["source"], job["country"], job["version"], job["max_bytes"]) == (
        SOURCE, "DE", "v0001", table_import.MAX_SOURCE_BYTES
    )
    sets = json.loads((tmp_path / "work" / "sets-seen.json").read_text())
    assert [(s["set_id"], s["stand"]) for s in sets] == [("de-municipality", STAND)]
    assert sets[0]["keys"] == {"099990000001": ["Alpha", 96.0, 10.3, 47.8, 10.4, 47.9]}


def test_the_log_names_no_address_no_dataset_and_no_key(
    db: psycopg.Connection, store: Store, tmp_path: Path, entry: str, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    _run(db, store, tmp_path, "succeed")
    ended = [record for record in caplog.records if record.getMessage() == "table import ended"]
    assert len(ended) == 1
    assert (ended[0].outcome, ended[0].attempt) == ("passed", 1)
    assert not hasattr(ended[0], "dataset") and not hasattr(ended[0], "source")
    for record in caplog.records:
        text = f"{record.getMessage()} {record.__dict__}"
        assert "stat.example.org" not in text and "entry-a" not in text and "099990000001" not in text


def test_a_failed_check_uploads_nothing_and_is_done_with_its_reason(
    db: psycopg.Connection, store: Store, tmp_path: Path, entry: str
) -> None:
    assert _run(db, store, tmp_path, "check_fails") == "failed_check"
    row = _row(db)
    assert (row["status"], row["outcome"], row["check_reason"], row["boundary_set"], row["detail"]) == (
        "done", "failed", "values_constant", None, None
    )
    assert _names(store) == []


def _second(db: psycopg.Connection, source: str = SOURCE, version: str = "v0001") -> None:
    insert_row(db, "entry-b")
    assert request_table_import(db, "entry-b", version=version, source=source, host="stat.example.org",
                                country="DE") == "requested"


def _row_of(db: psycopg.Connection, dataset_id: str) -> dict:
    cursor = db.execute("SELECT * FROM public.earthx_table_import WHERE dataset_id = %s", (dataset_id,))
    return dict(zip([c.name for c in cursor.description], cursor.fetchone(), strict=True))


def test_a_second_entry_of_the_same_address_and_version_takes_the_first_result_without_a_download(
    db: psycopg.Connection, store: Store, tmp_path: Path, entry: str
) -> None:
    _second(db)
    assert _run(db, store, tmp_path, "succeed") == "passed"
    # A3: the stand-in child of the second would fail; it is never started, the file is copied within the store.
    assert _run(db, store, tmp_path, "unreadable") == "passed"
    first, second = _row_of(db, "entry-a"), _row_of(db, "entry-b")
    assert (second["status"], second["outcome"], second["boundary_set"], second["matched"]) == (
        "done", "passed", first["boundary_set"], first["matched"])
    assert second["detail"] == [*first["detail"], "reused"] and second["checked_at"] == first["checked_at"]
    assert read_range(store, "entry-b", "v0001", "values.json.gz", 0, 10) == read_range(
        store, "entry-a", "v0001", "values.json.gz", 0, 10)


def test_a_failed_check_is_taken_over_and_a_code_or_another_version_is_fetched_again(
    db: psycopg.Connection, store: Store, tmp_path: Path, entry: str
) -> None:
    _second(db)
    assert _run(db, store, tmp_path, "check_fails") == "failed_check"
    assert _run(db, store, tmp_path, "succeed") == "failed_check"  # taken over, not fetched
    assert _row_of(db, "entry-b")["detail"] == ["reused"] and _names(store) == []
    db.execute("DELETE FROM public.earthx_listed_entry WHERE dataset_id = 'entry-b'")
    _second(db, version="v0002")
    assert _run(db, store, tmp_path, "succeed") == "passed"  # another version: its own download
    assert "reused" not in (_row_of(db, "entry-b")["detail"] or [])


def test_a_twin_whose_file_is_gone_is_fetched_again(
    db: psycopg.Connection, store: Store, tmp_path: Path, entry: str
) -> None:
    _second(db)
    assert _run(db, store, tmp_path, "succeed") == "passed"
    store.s3.delete_objects([key for key in display_keys(store) if "/entry-a/" in key])
    assert _run(db, store, tmp_path, "check_fails") == "failed_check"  # its own child ran
    assert "reused" not in (_row_of(db, "entry-b")["detail"] or [])


def test_a_table_the_reader_cannot_read_fails_with_its_code(
    db: psycopg.Connection, store: Store, tmp_path: Path, entry: str
) -> None:
    assert _run(db, store, tmp_path, "unreadable") == "not_a_table"
    row = _row(db)
    assert (row["status"], row["reason"], row["detail"], row["outcome"]) == ("failed", "not_a_table", ["ctype:text/html"], None)


def test_a_file_the_reader_refused_for_its_layout_keeps_its_print(
    db: psycopg.Connection, store: Store, tmp_path: Path, entry: str
) -> None:
    assert _run(db, store, tmp_path, "layout_refused") == "no_region_key"
    row = _row(db)
    assert (row["status"], row["reason"], row["layout_print"], row["recipe"]) == (
        "failed", "no_region_key", table_targets.PRINT, None)


def test_a_table_the_match_refused_for_its_layout_keeps_its_print_and_a_twin_takes_it_over(
    db: psycopg.Connection, store: Store, tmp_path: Path, entry: str
) -> None:
    _second(db)
    assert _run(db, store, tmp_path, "layout_unmatched") == "failed_check"
    assert _run(db, store, tmp_path, "succeed") == "failed_check"  # taken over, not fetched
    for dataset_id in ("entry-a", "entry-b"):
        row = _row_of(db, dataset_id)
        assert (row["check_reason"], row["layout_print"]) == ("keys_unmatched", table_targets.PRINT)


def test_a_refusal_for_its_layout_from_before_its_print_is_no_twin(
    db: psycopg.Connection, store: Store, tmp_path: Path, entry: str
) -> None:
    # catalog-load asked for it again (A28 §6.2); taken over, the second would lack its print as well.
    _second(db)
    assert _run(db, store, tmp_path, "unmatched_without_print") == "failed_check"
    assert _run(db, store, tmp_path, "layout_unmatched") == "failed_check"
    row = _row_of(db, "entry-b")
    assert (row["layout_print"], "reused" in (row["detail"] or [])) == (table_targets.PRINT, False)


def test_a_print_of_the_wrong_size_is_not_stored_and_a_later_code_clears_one(
    db: psycopg.Connection, store: Store, tmp_path: Path, entry: str
) -> None:
    assert _run(db, store, tmp_path, "print_too_long") == "layout_unknown"
    assert (_row(db)["reason"], _row(db)["layout_print"]) == ("layout_unknown", None)
    db.execute("UPDATE public.earthx_table_import SET status = 'queued', layout_print = 'v1 DE csv-comma'")
    assert _run(db, store, tmp_path, "unreadable") == "not_a_table"
    assert _row(db)["layout_print"] is None


def test_a_result_the_table_refuses_leaves_nothing_in_the_store(
    db: psycopg.Connection, store: Store, tmp_path: Path, entry: str
) -> None:
    assert _run(db, store, tmp_path, "bad_result") == "unknown"
    row = _row(db)
    assert row["outcome"] is None and row["status"] in ("queued", "failed")
    assert row["reason"] == "unknown" or "unknown" in table_imports.RETRYABLE
    assert _names(store) == []


def test_a_missing_file_of_values_fails_the_upload(
    db: psycopg.Connection, store: Store, tmp_path: Path, entry: str
) -> None:
    assert _run(db, store, tmp_path, "no_values") == "upload_failed"
    assert _names(store) == []


def test_a_file_that_reads_back_otherwise_is_deleted_and_fails_as_readback_failed(
    db: psycopg.Connection, store: Store, tmp_path: Path, entry: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(table_import, "read_range", lambda *_args: b"other bytes")
    assert _run(db, store, tmp_path, "succeed") == "readback_failed"
    row = _row(db)
    assert row["reason"] == "readback_failed" and row["outcome"] is None
    assert _names(store) == []


def test_a_shutdown_during_the_upload_deletes_it_and_gives_the_table_back_without_an_attempt(
    db: psycopg.Connection, store: Store, tmp_path: Path, entry: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    stopping = threading.Event()

    def upload(*args: object, beat, **kwargs: object) -> int:  # noqa: ANN001 - as upload_artifact
        count = upload_artifact(*args, beat=beat, **kwargs)
        stopping.set()
        beat()
        return count

    monkeypatch.setattr(table_import, "upload_artifact", upload)
    importer = _importer(store, tmp_path, "succeed", stopping)
    assert importer.import_one(db, _claim(db)) == "released"
    row = _row(db)
    assert (row["status"], row["attempts"], row["outcome"]) == ("queued", 0, None)
    assert _names(store) == []


def test_the_shape_of_the_keys_and_the_constant_measures_are_details_without_a_key() -> None:
    result = {**table_targets.RESULT, "outcome": "failed", "check_reason": "keys_unmatched", "repeats": "",
              "measures_constant": 2, "key_form": "strict", "key_lengths": [[8, 290], [2, 1]],
              "key_shares": {"municipality": 0, "state": 100}}
    row = table_import.result_row(result, seconds=1.0, peak_mb=1.0)
    assert row["detail"] == ["resting:2", "constant:2", "form:strict", "keylen:8:290", "keylen:2:1",
                             "share:municipality:0", "share:state:100"]
    assert all(table_imports.is_result_detail(item) for item in row["detail"])


@pytest.mark.parametrize("item", ["keylen:8:1e3", "share:de-municipality:5", "form:other", "constant:-1",
                                  "keylen:08226000:1", "reused:x"])
def test_a_shape_detail_of_another_form_is_no_detail(item: str) -> None:
    assert not table_imports.is_result_detail(item)


def test_a_cause_of_repeats_the_table_does_not_know_is_left_out_not_failed() -> None:
    row = table_import.result_row({**table_targets.RESULT, "repeats": "regrouped"}, seconds=1.0, peak_mb=1.0)
    assert row["detail"] == ["resting:2"]


@pytest.mark.parametrize("cause", ["periods", "breakdown", "copy", "dimensions"])
def test_every_cause_the_layout_gives_is_a_detail_the_table_takes(cause: str) -> None:
    import inspect

    from earthx.processing import table_layout

    assert f'"{cause}"' in inspect.getsource(table_layout._repeats)
    assert table_imports.is_result_detail(f"repeats:{cause}")


def test_at_the_cap_of_the_store_the_table_goes_back_without_using_an_attempt(
    db: psycopg.Connection, store: Store, tmp_path: Path, entry: str
) -> None:
    importer = _importer(store, tmp_path, "succeed")
    object.__setattr__(importer._config, "display_store_max_bytes", 0)
    assert importer.room(db, _claim(db)) is False
    row = _row(db)
    assert (row["status"], row["reason"], row["attempts"]) == ("queued", "store_full", 0)


def test_the_thread_imports_what_waits_and_stops(
    db: psycopg.Connection, store: Store, tmp_path: Path, entry: str
) -> None:
    stopping = threading.Event()
    importer = _importer(store, tmp_path, "succeed", stopping)
    thread = threading.Thread(target=importer.run, daemon=True)
    thread.start()
    for _ in range(200):
        if _row(db)["status"] == "done":
            break
        stopping.wait(0.1)
    stopping.set()
    thread.join(10)
    assert _row(db)["status"] == "done" and not thread.is_alive()


# --- upkeep ----------------------------------------------------------------------------------------------------------


def _done(db: psycopg.Connection, dataset_id: str, checked: str, confirmed: str | None) -> None:
    db.execute(
        "UPDATE public.earthx_table_import SET status = 'done', outcome = 'passed', check_reason = 'ok', format = 'csv',"
        " boundary_set = 'de-municipality', boundary_stand = %s, regions = 4, west = 9, south = 53, east = 10,"
        " north = 54, checked_at = now() - %s::interval, confirmed_at = now() - %s::interval WHERE dataset_id = %s",
        (STAND, checked, confirmed, dataset_id),
    )


def test_the_upkeep_extends_confirmed_files_deletes_old_ones_and_touches_nothing_else(
    db: psycopg.Connection, store: Store, tmp_path: Path
) -> None:
    work = tmp_path / "files"
    work.mkdir()
    (work / "values.json.gz").write_bytes(b"v")
    (work / "style.json").write_text("{}")
    old = datetime.now(UTC) - timedelta(days=40)
    for dataset_id in ("entry-a", "entry-b"):
        insert_row(db, dataset_id)
        request_table_import(db, dataset_id, version="v0001", source=SOURCE, host="stat.example.org", country="DE")
        upload_artifact(store, dataset_id, "v0001", work, checked_at=old, files=TABLE_FILES)
    upload_artifact(store, "entry-b", "v0001", work, checked_at=old, files={"style.json": "application/json"})
    _done(db, "entry-a", "20 days", "1 day")
    _done(db, "entry-b", "40 days", None)
    _importer(store, tmp_path, "succeed").upkeep(db)
    assert sorted(display_keys(store)) == [
        "display/entry-a/v0001/values.json.gz", "display/entry-b/v0001/style.json"
    ], "only the file of the table goes"
    rows = dict(db.execute("SELECT dataset_id, status FROM public.earthx_table_import").fetchall())
    assert rows == {"entry-a": "done", "entry-b": "expired"}
    confirmed_at, checked_at = db.execute(
        "SELECT confirmed_at, checked_at FROM public.earthx_table_import WHERE dataset_id = 'entry-a'"
    ).fetchone()
    assert checked_at == confirmed_at


def test_the_upkeep_marks_a_confirmed_version_gone_when_its_file_is(
    db: psycopg.Connection, store: Store, tmp_path: Path, entry: str
) -> None:
    _done(db, "entry-a", "20 days", "1 day")
    _importer(store, tmp_path, "succeed").upkeep(db)
    assert _row(db)["status"] == "expired"


# --- the SQL and what holds the sides together -----------------------------------------------------------------------


@pytest.mark.parametrize(
    "detail", [["resting:x"], ["repeats:other"], ["099990000001"], ["https://stat.example.org/a"], ["resting:1"] * 17]
)
def test_a_detail_of_another_shape_is_refused(db: psycopg.Connection, entry: str, detail: list[str]) -> None:
    job = _claim(db)
    row = table_import.result_row(table_targets.RESULT, seconds=1.0, peak_mb=1.0)
    with pytest.raises(ValueError, match="details"):
        table_imports.finish_done(db, job, {**row, "detail": detail}, checked_at=datetime.now(UTC))
    assert _row(db)["status"] == "running"


def test_a_result_without_its_numbers_or_with_a_naive_time_is_refused(db: psycopg.Connection, entry: str) -> None:
    job = _claim(db)
    row = table_import.result_row(table_targets.RESULT, seconds=1.0, peak_mb=1.0)
    with pytest.raises(ValueError, match="misses regions"):
        table_imports.finish_done(db, job, {k: v for k, v in row.items() if k != "regions"},
                                  checked_at=datetime.now(UTC))
    with pytest.raises(ValueError, match="timezone"):
        table_imports.finish_done(db, job, row, checked_at=datetime.now())  # noqa: DTZ005 - the naive time is the test


def test_a_lost_lease_closes_nothing(db: psycopg.Connection, entry: str) -> None:
    job = _claim(db)
    db.execute("UPDATE public.earthx_table_import SET claim = gen_random_uuid()")
    row = table_import.result_row(table_targets.RESULT, seconds=1.0, peak_mb=1.0)
    assert table_imports.finish_done(db, job, row, checked_at=datetime.now(UTC)) is False
    assert table_imports.finish_failed(db, job, "not_a_table") is False
    assert table_imports.heartbeat(db, job, 30) is False


def test_a_retryable_failure_goes_back_once_and_fails_after_the_last_attempt(db: psycopg.Connection, entry: str) -> None:
    code = sorted(table_imports.RETRYABLE)[0]
    assert table_imports.finish_failed(db, _claim(db), code)
    assert _row(db)["status"] == "queued"
    db.execute("UPDATE public.earthx_table_import SET requested_at = now() - interval '1 hour'")
    assert table_imports.finish_failed(db, _claim(db), code)
    assert (_row(db)["status"], _row(db)["reason"]) == ("failed", code)


def test_a_bad_failure_code_is_refused(db: psycopg.Connection, entry: str) -> None:
    with pytest.raises(ValueError):
        table_imports.finish_failed(db, _claim(db), "Not A Code")


def test_without_a_built_set_of_the_country_the_child_gets_none(db: psycopg.Connection, tmp_path: Path) -> None:
    assert table_import.write_sets(db, "AT", tmp_path / "sets.json") == 0
    assert json.loads((tmp_path / "sets.json").read_text()) == []


def test_the_names_and_limits_are_those_of_the_core() -> None:
    import yaml

    from earthx.processing import table_import as core

    assert (table_import.JOB_NAME, table_import.RESULT_NAME, table_import.VALUES_NAME, table_import.PRINT_NAME) == (
        core.JOB_NAME, core.RESULT_NAME, core.VALUES_NAME, core.PRINT_NAME
    )
    assert set(TABLE_FILES) == {core.VALUES_NAME}
    from earthx.catalog.table_recipes import LAYOUT_CODES, MAX_PRINT

    assert (table_imports.LAYOUT_CODES, table_imports.MAX_PRINT_CHARS) == (LAYOUT_CODES, MAX_PRINT)
    profile = Path(__file__).parents[3] / "catalog" / "profiles" / "display" / "table-file.yaml"
    assert table_import.MAX_SOURCE_BYTES == yaml.safe_load(profile.read_text())["probe"]["max_bytes"]


def _held(holdup: str, off: float):
    class Held:
        waiting = True

        def __init__(self, *args: object, **kwargs: object) -> None:
            pass

        def ask(self, host: str, *, address: str | None = None, until: float | None = None) -> None:
            pass

        def due_in(self) -> float:
            return off

        def step(self) -> bool:
            return False

        def holdup(self) -> str:
            return holdup

        def close(self) -> None:
            pass

    return Held


def test_a_host_that_rests_gives_the_table_back_at_once_without_an_attempt(
    db: psycopg.Connection, store: Store, tmp_path: Path, entry: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    # B4: a pause of an hour is known at once; the thread does not wait for it, the attempt is not used up.
    monkeypatch.setattr(display_import, "TurnKeeper", _held("pause", 3600.0))
    started = time.monotonic()
    assert _run(db, store, tmp_path, "waits") == "host_resting"
    assert time.monotonic() - started < table_import.TURN_WAIT_S
    row = _row(db)
    assert (row["status"], row["reason"], row["detail"], row["attempts"]) == ("queued", "host_resting", ["rest:pause"], 0)
    later = db.execute("SELECT requested_at > clock_timestamp() + interval '9 minutes' FROM public.earthx_table_import"
                       " WHERE dataset_id = 'entry-a'").fetchone()[0]
    assert later, "the others go first"
    assert table_imports.claim(db, worker="test-worker", lease_seconds=30) is None


def test_places_held_by_another_give_the_table_back_after_the_short_wait(
    db: psycopg.Connection, store: Store, tmp_path: Path, entry: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(display_import, "TurnKeeper", _held("place", 0.1))
    monkeypatch.setattr(table_import, "TURN_WAIT_S", 0.5)
    importer = _importer(store, tmp_path, "waits")
    started = time.monotonic()
    assert importer.import_one(db, _claim(db)) == "host_busy"
    assert time.monotonic() - started < 10
    row = _row(db)
    assert (row["status"], row["reason"], row["detail"], row["attempts"]) == ("queued", "host_busy", ["rest:place"], 0)


def test_a_table_waits_for_its_turn_no_longer_than_a_crawl_delay_and_a_margin() -> None:
    from earthx.processing.table_trial import TABLE_CRAWL_DELAY_S

    assert TABLE_CRAWL_DELAY_S < table_import.TURN_WAIT_S < display_import.MAX_TURN_WAIT_S / 10
    assert {"host_resting", "host_busy"} <= display_imports.RETRYABLE
