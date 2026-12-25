"""T-C: the build of the boundary sets in the worker (A21a; plan §4.2, F13; ``earthx.jobs.boundaries``).

The child is a stand-in that writes what the core leaves (``result.json``, a folder per set); the store is the moto
store of the object store tests; the rows are invented ones under ``example.org`` at the stand 31.12.1950, on the
rolled-back connection. The turns of the host are a stand-in too: the shared turns need autocommit, which would commit.
"""

from __future__ import annotations

import contextlib
import dataclasses
import json
import logging
import sys
from pathlib import Path
from typing import Any

import psycopg
import pytest
from psycopg.types.json import Jsonb

from earthx.catalog.boundaries import BoundaryLevel, BoundarySource, BoundaryStand
from earthx.catalog.boundary_store import write_boundary_sets
from earthx.jobs import boundaries
from earthx.jobs.display_import import Failed
from earthx.jobs.source_hosts import HostTurns
from earthx.objectstore.errors import StoreUnavailable
from earthx.objectstore.reference import boundary_prefix, upload_boundaries
from earthx.objectstore.results import Store
from earthx.processing import boundary_import
from tests.earthx.objectstore import conftest as objectstore_fixtures

store_env = objectstore_fixtures.store_env
store = objectstore_fixtures.store

STAND = "1950-12-31"
URL = "https://data.example.org/fangwert-vg250.zip"
DIGEST = "d" * 64
LEVELS = (BoundaryLevel("district", "vg250_krs", "ARS", "GEN", {"GF": 4}, 201.0),
          BoundaryLevel("state", "vg250_lan", "ARS", "GEN", {"GF": 4}, 201.0))
SOURCE = BoundarySource("de-vg250", "DE", "BKG VG250", "dl-de-by-2.0", "© GeoBasis-DE / BKG ({year}) dl-de/by-2-0",
                        LEVELS, (BoundaryStand(STAND, URL, None, None),))
KEYS = [{"key": "099990000001", "name": "Alpha", "area_km2": 96.0, "bbox": [10.3, 47.8, 10.4, 47.9],
         "label": [10.35, 47.85]},
        {"key": "099990000002", "name": "Beta", "area_km2": 105.0, "bbox": [10.4, 47.8, 10.5, 47.9],
         "label": [10.45, 47.85]}]
PASSED = {"outcome": "passed", "check_reason": "ok", "areas": 2, "parts": 3, "area_km2": 201.0, "west": 10.3,
          "south": 47.8, "east": 10.5, "north": 47.9, "tiles": 19, "tiles_per_zoom": {"0": 1, "11": 18},
          "largest_tile_bytes": 199, "tiles_bytes": 3678, "min_zoom": 0, "max_zoom": 11, "peak_mb": 38.0}


class _Child:
    """Stands in for ``DisplayImporter.child``: what the core leaves, or a failure of the file."""

    def __init__(self, sets: dict[str, dict[str, Any]] | None = None, failed: str | None = None) -> None:
        self.sets = sets if sets is not None else {"de-district": PASSED, "de-state": PASSED}
        self.failed = failed
        self.jobs: list[dict[str, Any]] = []
        self.turns: list[Any] = []

    def child(self, workdir: Path, beat: Any, turns: Any) -> dict[str, Any]:
        self.jobs.append(json.loads((workdir / boundaries.JOB_NAME).read_text(encoding="utf-8")))
        self.turns.append(turns)
        if self.failed is not None:
            raise Failed(self.failed)
        for set_id, numbers in self.sets.items():
            if numbers["outcome"] == "passed":
                (workdir / set_id).mkdir()
                (workdir / set_id / "tiles.pmtiles").write_bytes(b"PMTiles-" + set_id.encode())
                (workdir / set_id / boundaries.KEYS_NAME).write_text(json.dumps(KEYS), encoding="utf-8")
        result = {"sha256": DIGEST, "pinned": self.jobs[-1]["sha256"] is None, "source_bytes": 4096,
                  "sets": self.sets, "peak_mb": 40.0}
        (workdir / boundaries.RESULT_NAME).write_text(json.dumps(result), encoding="utf-8")
        return {"peak_mb": 55.0}


class _Hosts:
    def __init__(self, conn: object) -> None:
        self.conn = conn


@pytest.fixture
def rows(conn: psycopg.Connection, monkeypatch: pytest.MonkeyPatch) -> psycopg.Connection:
    monkeypatch.setattr(boundaries, "SourceHosts", _Hosts)
    conn.execute("DELETE FROM public.earthx_boundary_set")
    write_boundary_sets(conn, [SOURCE])
    return conn


def _state(conn: psycopg.Connection) -> dict[str, tuple]:
    found = conn.execute(
        "SELECT set_id, status, reason, built_sha256, pinned, areas, area_sum_km2, tiles, tiles_bytes, max_zoom"
        " FROM public.earthx_boundary_set"
    ).fetchall()
    return {row[0]: row[1:] for row in found}


def _keys(conn: psycopg.Connection, set_id: str) -> list[tuple]:
    return conn.execute(
        "SELECT key, name, area_km2, west, north, label_lon FROM public.earthx_boundary_key WHERE set_id = %s"
        " ORDER BY key", (set_id,)
    ).fetchall()


def _stored(store: Store) -> list[str]:
    return sorted(store.s3.list_keys("reference/"))


def test_the_names_of_the_files_are_those_of_the_core() -> None:
    assert (boundaries.JOB_NAME, boundaries.RESULT_NAME, boundaries.KEYS_NAME) == (
        boundary_import.JOB_NAME, boundary_import.RESULT_NAME, boundary_import.KEYS_NAME)


def test_one_file_is_fetched_for_all_its_sets_and_the_skipped_rows_stay(rows: psycopg.Connection) -> None:
    rows.execute("UPDATE public.earthx_boundary_set SET status = 'failed', reason = 'hash_mismatch'"
                 " WHERE set_id = 'de-state'")
    [file] = boundaries.pending_files(rows)
    assert (file.source, file.sha256, file.host, [spec["set"] for spec in file.sets]) == (
        URL, None, "data.example.org", ["de-district"])
    [file] = boundaries.pending_files(rows, retry_failed=True)
    assert [spec["set"] for spec in file.sets] == ["de-district", "de-state"]
    assert file.sets[0] == {"set": "de-district", "layer": "vg250_krs", "key_field": "ARS", "name_field": "GEN",
                            "key_form": "ars", "where": {"GF": 4}, "area_km2": 201.0}
    assert set(file.generations) == {"de-district", "de-state"}


def test_the_selection_of_a_row_goes_to_the_core(rows: psycopg.Connection) -> None:
    """A21f: a set with a selection hands it on as ``select``; one without names none."""
    selection = {"omit": [{"first": "099990000001", "last": "099990000002", "count": 2}]}
    rows.execute("UPDATE public.earthx_boundary_set SET selection = %s WHERE set_id = 'de-state'", (Jsonb(selection),))
    [file] = boundaries.pending_files(rows)
    by_set = {spec["set"]: spec for spec in file.sets}
    assert by_set["de-state"]["select"] == selection and "select" not in by_set["de-district"]


def test_a_passed_set_goes_up_with_its_keys_and_is_built(rows: psycopg.Connection, store: Store,
                                                         tmp_path: Path) -> None:
    child = _Child()
    [file] = boundaries.pending_files(rows)
    outcomes, digest = boundaries.build_file(rows, store, child, file, tmp_path)  # type: ignore[arg-type]
    assert digest == DIGEST
    assert {set_id: numbers["outcome"] for set_id, numbers in outcomes.items()} == {"de-district": "passed",
                                                                                   "de-state": "passed"}
    # The peak of the tools of the set, not of the whole import.
    assert outcomes["de-district"]["peak_mb"] == 38.0
    assert child.jobs == [{"source": URL, "sha256": None, "member": None, "sets": file.sets}]
    assert child.turns[0].limit_for("data.example.org") == HostTurns(1, 1.0)
    assert _state(rows)["de-district"] == ("built", None, DIGEST, True, 2, 201.0, 19, 3678, 11)
    assert _keys(rows, "de-state") == [("099990000001", "Alpha", 96.0, 10.3, 47.9, 10.35),
                                       ("099990000002", "Beta", 105.0, 10.4, 47.9, 10.45)]
    assert _stored(store) == sorted(boundary_prefix(set_id, STAND) + name for set_id in ("de-district", "de-state")
                                    for name in ("keys.json", "tiles.pmtiles"))
    assert not list(tmp_path.glob("file-*"))


def test_a_set_that_failed_its_check_is_failed_and_the_other_built(rows: psycopg.Connection, store: Store,
                                                                   tmp_path: Path) -> None:
    child = _Child({"de-district": PASSED, "de-state": {"outcome": "failed", "check_reason": "area_mismatch"}})
    [file] = boundaries.pending_files(rows)
    boundaries.build_file(rows, store, child, file, tmp_path)  # type: ignore[arg-type]
    state = _state(rows)
    assert (state["de-district"][0], state["de-state"][:2]) == ("built", ("failed", "area_mismatch"))
    assert _keys(rows, "de-state") == []
    assert not [key for key in _stored(store) if "de-state" in key]


@pytest.mark.parametrize("code", ["hash_mismatch", "zip_many", "time_limit"])
def test_a_failed_file_fails_every_set_and_uploads_nothing(rows: psycopg.Connection, store: Store, tmp_path: Path,
                                                           code: str) -> None:
    [file] = boundaries.pending_files(rows)
    outcomes, digest = boundaries.build_file(rows, store, _Child(failed=code), file, tmp_path)  # type: ignore[arg-type]
    assert digest is None
    assert {numbers["check_reason"] for numbers in outcomes.values()} == {code}
    assert {state[:2] for state in _state(rows).values()} == {("failed", code)}
    assert _stored(store) == []


def test_a_set_the_core_did_not_answer_for_is_failed(rows: psycopg.Connection, store: Store, tmp_path: Path) -> None:
    [file] = boundaries.pending_files(rows)
    boundaries.build_file(rows, store, _Child({"de-district": PASSED}), file, tmp_path)  # type: ignore[arg-type]
    assert _state(rows)["de-state"][:2] == ("failed", "missing")


def test_a_store_that_fails_leaves_the_set_failed_and_nothing_behind(rows: psycopg.Connection, store: Store,
                                                                     tmp_path: Path,
                                                                     monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(*args: object, **kwargs: object) -> None:
        raise StoreUnavailable("down")

    monkeypatch.setattr(boundaries, "upload_boundaries", broken)
    [file] = boundaries.pending_files(rows)
    boundaries.build_file(rows, store, _Child(), file, tmp_path)  # type: ignore[arg-type]
    assert {state[:2] for state in _state(rows).values()} == {("failed", "upload_failed")}
    assert _stored(store) == []


@pytest.mark.parametrize(
    "changed",
    [
        dataclasses.replace(SOURCE, stands=(BoundaryStand(STAND, "https://data.example.org/other.zip", None, None),)),
        dataclasses.replace(SOURCE, levels=tuple(dataclasses.replace(level, layer="vg250_new") for level in LEVELS)),
    ],
    ids=["other file", "other layer, same file"],
)
def test_a_row_written_anew_meanwhile_is_left_to_its_next_build(rows: psycopg.Connection, store: Store,
                                                                tmp_path: Path, changed: BoundarySource) -> None:
    [file] = boundaries.pending_files(rows)
    write_boundary_sets(rows, [changed])
    outcomes, _ = boundaries.build_file(rows, store, _Child(), file, tmp_path)  # type: ignore[arg-type]
    assert {numbers["check_reason"] for numbers in outcomes.values()} == {"changed"}
    assert {state[0] for state in _state(rows).values()} == {"pending"}
    assert _keys(rows, "de-district") == []
    assert _stored(store) == []


def test_a_new_attribution_meanwhile_keeps_the_generation_and_the_build(rows: psycopg.Connection, store: Store,
                                                                        tmp_path: Path) -> None:
    """Only a new file or cut writes a row anew; a new attribution or licence updates it, and the build closes it."""
    [file] = boundaries.pending_files(rows)
    write_boundary_sets(rows, [dataclasses.replace(SOURCE, attribution="© BKG ({year}) dl-de/by-2-0, modified")])
    outcomes, _ = boundaries.build_file(rows, store, _Child(), file, tmp_path)  # type: ignore[arg-type]
    assert {numbers["outcome"] for numbers in outcomes.values()} == {"passed"}
    assert {state[0] for state in _state(rows).values()} == {"built"}


def _records(caplog: pytest.LogCaptureFixture, message: str) -> list[logging.LogRecord]:
    return [record for record in caplog.records if record.getMessage() == message]


def test_a_store_that_fails_logs_only_the_class(rows: psycopg.Connection, store: Store, tmp_path: Path,
                                                monkeypatch: pytest.MonkeyPatch,
                                                caplog: pytest.LogCaptureFixture) -> None:
    def broken(*args: object, **kwargs: object) -> None:
        raise StoreUnavailable("down at https://data.example.org/fangwert")

    caplog.set_level(logging.WARNING, logger="earthx.jobs")
    monkeypatch.setattr(boundaries, "upload_boundaries", broken)
    [file] = boundaries.pending_files(rows)
    boundaries.build_file(rows, store, _Child(), file, tmp_path)  # type: ignore[arg-type]
    records = _records(caplog, "boundary upload failed")
    assert [record.error for record in records] == ["StoreUnavailable", "StoreUnavailable"]
    assert all(not hasattr(record, "set_id") and not record.args for record in records)
    assert all("fangwert" not in json.dumps(vars(record), default=str) for record in records)


@pytest.mark.parametrize(
    ("keys", "error"),
    [
        ([{**KEYS[0], "key": "9999"}], "CheckViolation"),
        ([KEYS[0], KEYS[0]], "UniqueViolation"),
        ([{**KEYS[0], "bbox": [10.3, 47.8]}], "ValueError"),
        ([{"key": "099990000001"}], "KeyError"),
        ({"keys": []}, "TypeError"),
        ([{**KEYS[0], "bbox": [{}, 47.8, 10.4, 47.9]}], "ValueError"),
        ([{**KEYS[0], "area_km2": float("nan")}], "ValueError"),
        ([{**KEYS[0], "name": 7}], "ValueError"),
    ],
)
def test_keys_the_table_refuses_leave_the_set_failed_and_nothing_behind(
    rows: psycopg.Connection, store: Store, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture, keys: object, error: str,
) -> None:
    caplog.set_level(logging.WARNING, logger="earthx.jobs")
    monkeypatch.setattr(sys.modules[__name__], "KEYS", keys)
    [file] = boundaries.pending_files(rows)
    outcomes, _ = boundaries.build_file(rows, store, _Child(), file, tmp_path)  # type: ignore[arg-type]
    assert {numbers["check_reason"] for numbers in outcomes.values()} == {"keys_rejected"}
    assert {state[:2] for state in _state(rows).values()} == {("failed", "keys_rejected")}
    assert _keys(rows, "de-district") == [] and _stored(store) == []
    records = _records(caplog, "boundary keys rejected")
    assert len(records) == 2 and all(type(record.error) is str for record in records)
    assert all("099990000001" not in json.dumps(vars(record), default=str) for record in records)


@pytest.mark.parametrize("numbers", [{**PASSED, "tiles": {"n": 19}}, {**PASSED, "west": float("inf")},
                                     {key: value for key, value in PASSED.items() if key != "max_zoom"}])
def test_numbers_of_the_core_the_row_cannot_take_leave_the_set_failed(rows: psycopg.Connection, store: Store,
                                                                      tmp_path: Path, numbers: dict) -> None:
    [file] = boundaries.pending_files(rows)
    boundaries.build_file(rows, store, _Child({"de-district": numbers, "de-state": PASSED}), file,  # type: ignore[arg-type]
                          tmp_path)
    state = _state(rows)
    assert (state["de-district"][:2], state["de-state"][0]) == (("failed", "keys_rejected"), "built")
    assert not [key for key in _stored(store) if "de-district" in key]


def test_keys_json_that_is_no_json_leaves_the_set_failed(rows: psycopg.Connection, store: Store, tmp_path: Path,
                                                         monkeypatch: pytest.MonkeyPatch) -> None:
    class _Broken(_Child):
        def child(self, workdir: Path, beat: Any, turns: Any) -> dict[str, Any]:
            info = super().child(workdir, beat, turns)
            for set_id in self.sets:
                (workdir / set_id / boundaries.KEYS_NAME).write_text("[{", encoding="utf-8")
            return info

    [file] = boundaries.pending_files(rows)
    boundaries.build_file(rows, store, _Broken(), file, tmp_path)  # type: ignore[arg-type]
    assert {state[:2] for state in _state(rows).values()} == {("failed", "keys_rejected")}
    assert _stored(store) == []


def test_without_room_on_disk_no_file_is_fetched(rows: psycopg.Connection, store: Store, tmp_path: Path,
                                                 monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(boundaries, "free_bytes", lambda path: 0)
    child = _Child()
    [file] = boundaries.pending_files(rows)
    outcomes, digest = boundaries.build_file(rows, store, child, file, tmp_path)  # type: ignore[arg-type]
    assert digest is None and child.jobs == []
    assert {numbers["check_reason"] for numbers in outcomes.values()} == {"disk_space"}
    assert {state[:2] for state in _state(rows).values()} == {("pending", None)}
    assert not list(tmp_path.glob("file-*"))


# --- the command ---------------------------------------------------------------------------------------------------


@pytest.fixture
def command(rows: psycopg.Connection, store: Store, monkeypatch: pytest.MonkeyPatch) -> _Child:
    child = _Child()
    monkeypatch.setattr(boundaries.psycopg, "connect", lambda **_: contextlib.nullcontext(rows))
    monkeypatch.setattr(boundaries.Store, "from_environ", classmethod(lambda cls: store))
    monkeypatch.setattr(boundaries, "tools_present", lambda: True)
    monkeypatch.setattr(boundaries, "DisplayImporter", lambda *args, **kwargs: child)
    monkeypatch.setattr(boundaries, "configure_logging", lambda: None)
    return child


def test_a_file_without_a_hash_waits_for_pin(command: _Child, rows: psycopg.Connection,
                                             capsys: pytest.CaptureFixture[str]) -> None:
    assert boundaries.main([]) == 0
    out = capsys.readouterr().out
    assert "DE 1950-12-31: ohne Hash in boundaries.yaml, nur mit --pin" in out
    assert "0 gebaut, 0 fehlgeschlagen, 2 ohne Hash übersprungen" in out
    assert command.jobs == []
    assert {state[0] for state in _state(rows).values()} == {"pending"}


def test_pin_builds_and_writes_the_hash_to_a_file_only(command: _Child, rows: psycopg.Connection, tmp_path: Path,
                                                       capsys: pytest.CaptureFixture[str],
                                                       caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO, logger="earthx.jobs")
    assert boundaries.main(["--pin", "--out", str(tmp_path)]) == 0
    pins = json.loads((tmp_path / boundaries.PINS_NAME).read_text(encoding="utf-8"))
    assert pins == [{"source_id": "de-vg250", "stand": STAND, "sha256": DIGEST}]
    assert not list(tmp_path.glob(f".{boundaries.PINS_NAME}*"))
    out = capsys.readouterr().out
    assert "  DE district 1950-12-31: built, 2 Gebiete (3 Teile), Fläche 201 km², 19 Kacheln (z0 1 z11 18)" in out
    assert "2 gebaut, 0 fehlgeschlagen, 0 ohne Hash übersprungen" in out
    records = [record for record in caplog.records if record.getMessage() == "boundary set ended"]
    assert [(r.country, r.level, r.stand, r.outcome, r.code, r.areas) for r in records] == [
        ("DE", "district", STAND, "built", "ok", 2), ("DE", "state", STAND, "built", "ok", 2)]
    for text in (out, *(json.dumps(vars(record), default=str) for record in records)):
        assert "fangwert" not in text.lower()
        assert DIGEST not in text
        assert "099990000001" not in text and "Alpha" not in text


def test_a_failed_set_makes_the_command_fail(command: _Child, tmp_path: Path,
                                             capsys: pytest.CaptureFixture[str]) -> None:
    command.failed = "hash_mismatch"
    assert boundaries.main(["--pin", "--out", str(tmp_path)]) == 1
    assert "  DE state 1950-12-31: failed hash_mismatch" in capsys.readouterr().out
    assert not (tmp_path / boundaries.PINS_NAME).exists()


def _leave(store: Store, tmp_path: Path, set_id: str, stand: str) -> None:
    """Files of an earlier build in the store."""
    folder = tmp_path / f"earlier-{set_id}-{stand}"
    folder.mkdir()
    (folder / "tiles.pmtiles").write_bytes(b"PMTiles-earlier")
    (folder / boundaries.KEYS_NAME).write_text("[]", encoding="utf-8")
    upload_boundaries(store, set_id, stand, folder)


def test_after_a_build_without_failure_the_files_of_removed_sets_go(command: _Child, store: Store, tmp_path: Path,
                                                                     capsys: pytest.CaptureFixture[str]) -> None:
    """F19: a stand no longer in ``boundaries.yaml`` (no row) loses its files; a set with a row keeps them."""
    _leave(store, tmp_path, "de-district", "1949-12-31")
    _leave(store, tmp_path, "de-municipality", STAND)
    assert boundaries.main(["--pin", "--out", str(tmp_path)]) == 0
    assert "Gelöscht: Dateien von Sätzen, die nicht mehr in boundaries.yaml stehen: 2" in capsys.readouterr().out
    assert _stored(store) == sorted(boundary_prefix(set_id, STAND) + name for set_id in ("de-district", "de-state")
                                    for name in ("tiles.pmtiles", boundaries.KEYS_NAME))


def test_a_run_with_nothing_to_remove_says_nothing_of_it(command: _Child, tmp_path: Path,
                                                        capsys: pytest.CaptureFixture[str]) -> None:
    assert boundaries.main(["--pin", "--out", str(tmp_path)]) == 0
    assert "Gelöscht" not in capsys.readouterr().out


def test_after_a_failed_set_the_files_of_removed_sets_stay(command: _Child, store: Store, tmp_path: Path,
                                                           capsys: pytest.CaptureFixture[str]) -> None:
    _leave(store, tmp_path, "de-district", "1949-12-31")
    command.failed = "hash_mismatch"
    assert boundaries.main(["--pin", "--out", str(tmp_path)]) == 1
    assert "Dateien entfernter Sätze bleiben: ein Satz ist fehlgeschlagen" in capsys.readouterr().out
    assert _stored(store) == sorted(boundary_prefix("de-district", "1949-12-31") + name
                                    for name in ("tiles.pmtiles", boundaries.KEYS_NAME))


def test_a_row_left_failed_by_an_earlier_run_keeps_the_files_of_removed_sets(
    command: _Child, rows: psycopg.Connection, store: Store, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """No failed set in this run, but one still ``failed`` from before: no successful build, nothing deleted (F19)."""
    _leave(store, tmp_path, "de-district", "1949-12-31")
    rows.execute("UPDATE public.earthx_boundary_set SET status = 'failed', reason = 'hash_mismatch'"
                 " WHERE set_id = 'de-state'")
    assert boundaries.main(["--pin", "--out", str(tmp_path)]) == 0
    assert "Dateien entfernter Sätze bleiben" in capsys.readouterr().out
    assert boundary_prefix("de-district", "1949-12-31") + "tiles.pmtiles" in _stored(store)


def test_a_row_waiting_for_its_hash_keeps_the_files_of_an_earlier_build(
    command: _Child, store: Store, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A run without ``--pin`` skips the rows without a hash; they still have a row, so their files stay."""
    _leave(store, tmp_path, "de-district", STAND)
    _leave(store, tmp_path, "de-district", "1949-12-31")
    assert boundaries.main([]) == 0
    assert "Gelöscht: Dateien von Sätzen, die nicht mehr in boundaries.yaml stehen: 1" in capsys.readouterr().out
    assert _stored(store) == sorted(boundary_prefix("de-district", STAND) + name
                                    for name in ("tiles.pmtiles", boundaries.KEYS_NAME))


def test_a_full_disk_deletes_nothing(command: _Child, store: Store, tmp_path: Path,
                                     monkeypatch: pytest.MonkeyPatch) -> None:
    _leave(store, tmp_path, "de-district", "1949-12-31")
    monkeypatch.setattr(boundaries, "free_bytes", lambda path: 0)
    assert boundaries.main(["--pin", "--out", str(tmp_path)]) == 1
    assert boundary_prefix("de-district", "1949-12-31") + "tiles.pmtiles" in _stored(store)


def test_the_stand_matches_the_store_whatever_the_date_style(command: _Child, rows: psycopg.Connection,
                                                              store: Store, tmp_path: Path) -> None:
    """With another DateStyle ``stand::text`` would read 12/31/1950 and every built set would look removed."""
    rows.execute("SET DateStyle = 'SQL, MDY'")
    try:
        _leave(store, tmp_path, "de-district", STAND)
        assert boundaries.remove_stale(rows, store) == 0
        assert boundary_prefix("de-district", STAND) + "tiles.pmtiles" in _stored(store)
    finally:
        rows.execute("RESET DateStyle")


def test_a_database_error_while_cleaning_up_names_only_the_class(
    command: _Child, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def broken(conn: psycopg.Connection, store: Store) -> int:
        raise psycopg.errors.InsufficientPrivilege("denied at fangwert-db.example.org")

    monkeypatch.setattr(boundaries, "remove_stale", broken)
    assert boundaries.main(["--pin", "--out", str(tmp_path)]) == 3
    out = capsys.readouterr().out
    assert "Postgres meldet einen Fehler (InsufficientPrivilege)" in out and "fangwert" not in out


def test_a_clean_up_the_store_refuses_fails_the_command_naming_only_the_class(
    command: _Child, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def refused(store: Store) -> set:
        raise StoreUnavailable("listing refused at https://data.example.org/fangwert")

    monkeypatch.setattr(boundaries, "stored_boundaries", refused)
    assert boundaries.main(["--pin", "--out", str(tmp_path)]) == 1
    out = capsys.readouterr().out
    assert "2 gebaut, 0 fehlgeschlagen" in out
    assert "Aufräumen fehlgeschlagen (StoreUnavailable)" in out and "fangwert" not in out


@pytest.mark.parametrize("argv", [["--pin"], ["--pin", "--out", "/nonexistent/folder"], ["--out"], ["build"],
                                  ["--source", "de-vg250"], ["--retry-failed", "--source", "ch-swissboundaries3d"]])
def test_wrong_arguments_stop_before_anything_runs(argv: list[str], command: _Child) -> None:
    with pytest.raises(SystemExit) as stopped:
        boundaries.main(argv)
    assert stopped.value.code == 2
    assert command.jobs == []


def test_without_the_tools_nothing_is_fetched(command: _Child, monkeypatch: pytest.MonkeyPatch,
                                              capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(boundaries, "tools_present", lambda: False)
    assert boundaries.main(["--retry-failed"]) == 2
    assert "Stufe worker" in capsys.readouterr().out
    assert command.jobs == []


def test_an_unreachable_database_names_only_the_class(command: _Child, monkeypatch: pytest.MonkeyPatch,
                                                      tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    def refused(**_: object) -> None:
        raise psycopg.OperationalError("connection to server at db.internal.example (10.0.0.7) failed")

    monkeypatch.setattr(boundaries.psycopg, "connect", refused)
    monkeypatch.setattr(boundaries.tempfile, "mkdtemp", lambda **_: str(tmp_path / "root"))
    (tmp_path / "root").mkdir()
    assert boundaries.main([]) == 3
    out = capsys.readouterr().out
    assert "Postgres nicht erreichbar (OperationalError)" in out
    assert "internal" not in out and "10.0.0.7" not in out
    assert not (tmp_path / "root").exists()


def test_a_store_without_settings_leaves_no_work_folder(command: _Child, monkeypatch: pytest.MonkeyPatch,
                                                        tmp_path: Path) -> None:
    def unset(cls: object) -> None:
        raise KeyError("EARTHX_S3_BUCKET")

    monkeypatch.setattr(boundaries.Store, "from_environ", classmethod(unset))
    monkeypatch.setattr(boundaries.tempfile, "mkdtemp", lambda **_: str(tmp_path / "root"))
    (tmp_path / "root").mkdir()
    with pytest.raises(KeyError):
        boundaries.main([])
    assert not (tmp_path / "root").exists()


def test_a_second_build_at_the_same_time_ends_before_it_reads(command: _Child, rows: psycopg.Connection,
                                                              capsys: pytest.CaptureFixture[str]) -> None:
    other = psycopg.Connection.connect(dbname=rows.info.dbname, autocommit=True)
    try:
        other.execute("SELECT pg_advisory_lock(%s, %s)", boundaries._LOCK)
        assert boundaries.main(["--retry-failed"]) == 4
        assert "läuft schon" in capsys.readouterr().out
        assert command.jobs == []
        # Unlock explicitly: close() returns before the backend has freed a session lock, so a check right after it is racy.
        assert other.execute("SELECT pg_advisory_unlock(%s, %s)", boundaries._LOCK).fetchone()[0]
    finally:
        other.close()
    assert rows.execute("SELECT pg_try_advisory_lock(%s, %s)", boundaries._LOCK).fetchone()[0]
    rows.execute("SELECT pg_advisory_unlock(%s, %s)", boundaries._LOCK)
