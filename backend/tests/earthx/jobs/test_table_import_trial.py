"""Step 2 of the check ``a21-import`` (A21c, plan §17.11): the queued tables through the import of the worker, at most
20, and their numbers without an address or an id. The database, the store double and the stand-in children are those
of ``test_table_import``.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import psycopg
import pytest

from earthx.catalog.table_imports import request_table_import
from earthx.jobs import table_import_trial as trial
from earthx.jobs.config import WorkerConfig
from earthx.objectstore.results import Store
from tests.earthx.jobs import test_table_import as base
from tests.integration.listed_rows import insert_row

FAST, SOURCE, _importer = base.FAST, base.SOURCE, base._importer
# The fixtures of the thread's tests: an empty database around each test, and one queued table.
_no_entries, entry = base._no_entries, base.entry


def _config(tmp_path: Path) -> WorkerConfig:
    return WorkerConfig(**{**FAST, "workdir": tmp_path / "work"})


def test_each_table_is_imported_and_counted_without_its_address_or_id(
    db: psycopg.Connection, store: Store, tmp_path: Path, entry: str
) -> None:
    importer = _importer(store, tmp_path, "succeed")
    tables = trial.run_imports(db, importer, store, config=_config(tmp_path), most=20, until=time.monotonic() + 60)
    assert [(t["number"], t["host"], t["ended"], t["status"], t["outcome"], t["check"]) for t in tables] == [
        (1, "stat.example.org", "passed", "done", "passed", "ok")]
    table = tables[0]
    assert (table["set"], table["matched"], table["regions"], table["format"]) == ("de-municipality", 4, 4, "csv")
    assert table["values_kb"] is not None and table["detail"] == ["resting:2", "repeats:breakdown"]
    text = json.dumps(tables) + trial._line(table)
    assert entry not in text and SOURCE not in text and "v0001" not in text


def test_no_more_than_the_most_are_claimed_and_the_rest_waits(
    db: psycopg.Connection, store: Store, tmp_path: Path, entry: str
) -> None:
    insert_row(db, "entry-b")
    request_table_import(db, "entry-b", version="v0002", source=SOURCE, host="stat.example.org", country="DE")
    tables = trial.run_imports(db, _importer(store, tmp_path, "succeed"), store, config=_config(tmp_path), most=1,
                               until=time.monotonic() + 60)
    assert len(tables) == 1
    assert db.execute("SELECT count(*) FROM public.earthx_table_import WHERE status = 'queued'").fetchone() == (1,)


def test_after_its_time_nothing_is_claimed(db: psycopg.Connection, store: Store, tmp_path: Path, entry: str) -> None:
    tables = trial.run_imports(db, _importer(store, tmp_path, "succeed"), store, config=_config(tmp_path), most=20,
                               until=time.monotonic() - 1)
    assert tables == []
    assert db.execute("SELECT status FROM public.earthx_table_import").fetchone() == ("queued",)


def test_a_failed_table_shows_its_code(db: psycopg.Connection, store: Store, tmp_path: Path, entry: str) -> None:
    tables = trial.run_imports(db, _importer(store, tmp_path, "check_fails"), store, config=_config(tmp_path), most=20,
                               until=time.monotonic() + 60)
    assert (tables[0]["outcome"], tables[0]["values_kb"]) == ("failed", None)
    assert tables[0]["set"] is None and "kein Satz" in trial._line(tables[0])


def test_without_table_blocks_the_count_is_empty(db: psycopg.Connection) -> None:
    assert trial.count_blocks(db) == []


@pytest.mark.parametrize("argv", [["--max-tables", "21"], ["--max-tables", "0"], ["--minutes", "31"],
                                  ["--minutes", "0"]])
def test_limits_beyond_the_check_are_refused(argv: list[str]) -> None:
    with pytest.raises(SystemExit):
        trial._parse_args(argv)
