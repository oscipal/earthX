"""The command line of the check step: refusals as codes, numbers without ids (A2 plan §6.2, §8)."""

from __future__ import annotations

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
