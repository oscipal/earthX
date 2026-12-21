"""The command line of the check step: refusals as codes, numbers without ids (A2 plan §6.2, §8)."""

from __future__ import annotations

import json
from collections import Counter

import psycopg
import pytest

from earthx.discovery import display_run
from earthx.discovery.display_run import DisplayRun, main, run_numbers, summary_text


def test_a_budget_out_of_range_is_refused(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--minutes", "0"]) == 1
    assert "--minutes lies above 0" in capsys.readouterr().err


@pytest.mark.parametrize("value", ["0", "-3", "100001"])
def test_a_number_per_profile_out_of_range_is_refused(value: str, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--max-per-profile", value]) == 1
    assert "--max-per-profile lies between 1 and 100000" in capsys.readouterr().err


def test_a_database_error_names_only_its_kind(monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    monkeypatch.setenv("EARTHX_USER_AGENT", "EarthX-test/0 (tests)")

    def refuse(*_: object, **__: object) -> None:
        raise psycopg.OperationalError("connection to server at secret-host failed")

    monkeypatch.setattr(display_run.psycopg, "connect", refuse)
    assert main(["--dry-run"]) == 1
    err = capsys.readouterr().err
    assert "database error OperationalError" in err and "secret-host" not in err


def test_the_numbers_of_a_run_hold_counts_and_hosts_but_no_entry() -> None:
    run = DisplayRun(dry_run=False, trial=False, checked=Counter({("map-wms", "failed", "empty"): 2}),
                     missed=Counter({("maps.example.org", "map-wms", "empty"): 2}), stack=Counter({"src": 3}),
                     decision="approved", file="2026-12-01-1.yaml",
                     sample=[{"dataset_id": "src.secret-entry", "profile": "map-wms", "why": "random",
                              "check": {"outcome": "passed", "reason": "ok"}}])
    numbers = run_numbers(run)
    assert "src.secret-entry" not in str(numbers) and "src.secret-entry" not in summary_text(run)
    assert numbers["missed"] == [["maps.example.org", "map-wms", "empty", 2]]


def test_info_only_and_tables_only_exclude_each_other(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        main(["--info-only", "--tables-only"])
    assert "exclude each other" in capsys.readouterr().err


def test_checks_only_needs_tables_only(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        main(["--checks-only"])
    assert "--checks-only goes only with --tables-only" in capsys.readouterr().err


def _probe(tmp_path, files) -> object:
    path = tmp_path / "a21-probe-2.json"
    path.write_text(json.dumps({"files": files, "summary": {}}), encoding="utf-8")
    return path


def test_the_hosts_of_a_probe_are_those_whose_queued_tables_passed_the_check_of_the_import(tmp_path) -> None:
    path = _probe(tmp_path, [
        {"host": "Stat.example.org", "queue": True, "import": {"check": "ok"}},
        {"host": "stat.example.org", "queue": True, "import": {"check": "ok"}},
        {"host": "other.example.org", "queue": True, "import": {"check": "keys_unmatched"}},
        {"host": "outside.example.org", "queue": False, "import": {"check": "ok"}},
        {"host": "read.example.org", "queue": True, "outcome": "failed", "code": "no_region_key"},
        "no table", {"host": None, "queue": True, "import": {"check": "ok"}},
    ])
    assert display_run.probe_hosts(path) == {"stat.example.org": 2}


@pytest.mark.parametrize("content", ["not json", "[]", '{"summary": {}}', '{"files": 3}'])
def test_a_probe_of_another_shape_is_refused(tmp_path, content: str) -> None:
    path = tmp_path / "a21-probe-2.json"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(ValueError, match="a21-probe-2.json"):
        display_run.probe_hosts(path)


def test_from_probe_goes_only_with_tables_only_and_without_checks_only(tmp_path, capsys) -> None:
    path = _probe(tmp_path, [])
    for argv in (["--from-probe", str(path)], ["--tables-only", "--checks-only", "--from-probe", str(path)]):
        with pytest.raises(SystemExit):
            main(argv)
        assert "--from-probe goes only with --tables-only" in capsys.readouterr().err


def test_a_probe_without_a_passed_table_ends_the_step_before_the_database(tmp_path, monkeypatch, capsys) -> None:
    monkeypatch.setenv("EARTHX_USER_AGENT", "EarthX-test/0 (tests)")
    monkeypatch.setattr(display_run.psycopg, "connect", lambda *_, **__: pytest.fail("no database without a host"))
    path = _probe(tmp_path, [{"host": "other.example.org", "queue": True, "import": {"check": "keys_unmatched"}}])
    assert main(["--tables-only", "--from-probe", str(path)]) == 1
    assert "names no table that passed" in capsys.readouterr().err


def test_the_hosts_of_the_probe_go_into_the_run(tmp_path, monkeypatch, capsys) -> None:
    monkeypatch.setenv("EARTHX_USER_AGENT", "EarthX-test/0 (tests)")
    seen = {}

    class _Conn:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

    def run(conn, **kwargs):
        seen.update(kwargs)
        return DisplayRun(dry_run=True, trial=True)

    monkeypatch.setattr(display_run.psycopg, "connect", lambda *_, **__: _Conn())
    monkeypatch.setattr(display_run, "guard_pauses", lambda conn: Counter())
    monkeypatch.setattr(display_run, "run_display", run)
    path = _probe(tmp_path, [{"host": "stat.example.org", "queue": True, "import": {"check": "ok"}}])
    assert main(["--tables-only", "--from-probe", str(path)]) == 0
    assert seen["table_hosts"] == ["stat.example.org"] and seen["tables_only"] is True
    assert "Hosts, die in der Probe bestanden: stat.example.org 1" in capsys.readouterr().out
