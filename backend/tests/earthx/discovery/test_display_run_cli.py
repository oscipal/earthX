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


def _drafts(tmp_path, drafts) -> object:
    path = tmp_path / "table-drafts.json"
    path.write_text(json.dumps({"drafts": drafts}), encoding="utf-8")
    return path


def test_the_chosen_tables_are_the_queued_drafts_that_passed_the_check_of_the_import(tmp_path) -> None:
    path = _drafts(tmp_path, [
        {"dataset_id": "a", "href": " https://stat.example.org/a.csv", "queue": True, "check": "ok"},
        {"dataset_id": "b", "href": "https://stat.example.org/b.csv", "queue": True, "check": "keys_unmatched"},
        {"dataset_id": "c", "href": "https://stat.example.org/c.csv", "queue": False, "check": "ok"},
        {"dataset_id": "d", "href": "https://stat.example.org/d.csv", "queue": True, "check": None},
        {"dataset_id": "e", "href": "http://stat.example.org/e.csv", "queue": True, "check": "ok"},
        {"dataset_id": "", "href": "https://stat.example.org/f.csv", "queue": True, "check": "ok"},
        "no draft",
    ])
    assert display_run.chosen_drafts(path) == {"a": "https://stat.example.org/a.csv"}


@pytest.mark.parametrize("content", ["not json", "[]", '{"started": 1}', '{"drafts": 3}'])
def test_drafts_of_another_shape_are_refused_without_naming_an_entry(tmp_path, content: str) -> None:
    path = tmp_path / "table-drafts.json"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(ValueError, match="table-drafts.json") as refused:
        display_run.chosen_drafts(path)
    assert "stat.example.org" not in str(refused.value)


def test_from_drafts_goes_only_with_tables_only_and_without_checks_only(tmp_path, capsys) -> None:
    path = _drafts(tmp_path, [])
    for argv in (["--from-drafts", str(path)], ["--tables-only", "--checks-only", "--from-drafts", str(path)]):
        with pytest.raises(SystemExit):
            main(argv)
        assert "--from-drafts goes only with --tables-only" in capsys.readouterr().err


def test_drafts_without_a_passed_table_end_the_step_before_the_database(tmp_path, monkeypatch, capsys) -> None:
    monkeypatch.setenv("EARTHX_USER_AGENT", "EarthX-test/0 (tests)")
    monkeypatch.setattr(display_run.psycopg, "connect", lambda *_, **__: pytest.fail("no database without a table"))
    path = _drafts(tmp_path, [{"dataset_id": "b", "href": "https://stat.example.org/b.csv", "queue": True,
                               "check": "keys_unmatched"}])
    assert main(["--tables-only", "--from-drafts", str(path)]) == 1
    assert "names no table that passed" in capsys.readouterr().err


def test_the_chosen_tables_go_into_the_run_and_the_output_names_hosts_only(tmp_path, monkeypatch, capsys) -> None:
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
    path = _drafts(tmp_path, [{"dataset_id": "src.secret-entry", "href": "https://stat.example.org/t1.csv",
                               "queue": True, "check": "ok"}])
    assert main(["--tables-only", "--from-drafts", str(path)]) == 0
    assert seen["chosen"] == {"src.secret-entry": "https://stat.example.org/t1.csv"} and seen["tables_only"] is True
    out = capsys.readouterr().out
    assert "Genau die 1 Tabellen, die in der Probe bestanden: stat.example.org 1" in out
    assert "secret-entry" not in out and "t1.csv" not in out
