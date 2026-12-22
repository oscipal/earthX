"""Stage 2 of the check ``a21-probe`` and its child (A21c, plan §17.2, F34): drafts read once, each table in a child,
time limits, and output without address, id, title or key. No source is asked: the child's fetch is replaced."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import pytest

from earthx.jobs import table_harvest_trial as trial
from earthx.jobs import table_trial_child
from earthx.jobs.display_import import Failed
from earthx.jobs.display_trial import LocalTurns
from earthx.processing.table_trial import JOB_NAME
from earthx.processing.vector_import import ImportFailed

HREF = "https://stat.example.org/tables/secret-path.csv?id=7"
DRAFT = {"number": 3, "stratum": "genesis", "host": "stat.example.org", "country": "DE", "spacing": 1.5, "size": 900,
         "marks": ["etag"], "href": HREF, "level": "district", "queue": True,
         "dataset_id": "src.entry-3"}
SERIES = "Kreis;Jahr;Wert\r\n" + "".join(f"99{i:03d};{year};{i}\r\n" for year in (2020, 2022) for i in range(1, 13))


def _drafts(tmp_path: Path, drafts: list[Any], started: object = None) -> Path:
    path = tmp_path / "drafts.json"
    path.write_text(json.dumps({"started": time.time() if started is None else started, "drafts": drafts}))
    return path


def test_the_drafts_are_read_once_and_deleted(tmp_path: Path) -> None:
    path = _drafts(tmp_path, [DRAFT] * 70)
    started, drafts = trial.read_drafts(path)
    assert len(drafts) == trial.MAX_TABLES and drafts[0]["href"] == HREF and started > 0
    assert not path.exists()


@pytest.mark.parametrize(
    "change",
    [{"href": "http://stat.example.org/t.csv"}, {"country": "de"}, {"country": None}, {"level": "Kreise!"}, {"queue": "yes"}, {"spacing": 0.5}, {"spacing": True},
     {"number": 0}, {"stratum": "Genesis!"}, {"host": "Stat Example"}, {"size": -1}, {"marks": "etag"},
     {"dataset_id": ""}, {"dataset_id": None}, {"dataset_id": "x" * 301}],
)
def test_a_broken_draft_is_refused_and_the_file_still_deleted(tmp_path: Path, change: dict) -> None:
    path = _drafts(tmp_path, [{**DRAFT, **change}])
    with pytest.raises(ValueError):
        trial.read_drafts(path)
    assert not path.exists()


@pytest.mark.parametrize("document", [[], {"drafts": []}, {"started": "now", "drafts": []}, {"started": 1.0}])
def test_a_drafts_file_of_the_wrong_shape_is_refused(tmp_path: Path, document: object) -> None:
    path = tmp_path / "drafts.json"
    path.write_text(json.dumps(document))
    with pytest.raises(ValueError):
        trial.read_drafts(path)


class _Importer:
    """Plays the child: what it would send, or a failure."""

    def __init__(self, answers: list[Any]) -> None:
        self.answers = answers
        self.jobs: list[dict[str, Any]] = []

    def child(self, workdir: Path, beat, turns) -> dict[str, Any]:  # noqa: ANN001 - as DisplayImporter.child
        self.jobs.append(json.loads((workdir / JOB_NAME).read_text()))
        beat()
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


READ = {"outcome": "read", "bytes": 2048, "format": "csv", "layout": "long", "genesis": True, "scheme": "DE",
        "key_form": "strict", "regions": 12, "rows_unkeyed": 0, "duplicates": 0, "measures": 1, "periods": 2,
        "cells": {"number": 24}, "stated": ["annual"], "symbols": [], "read_seconds": 0.1, "seconds": 2.0,
        "peak_mb": 80.0, "media": "text/csv",
        "match": {"note": None, "set": "de-district", "stand": "2025-12-31", "wanted": None, "rows": 12,
                  "rows_other_level": 1, "matched": 11, "by_name": False, "repaired": False, "valued_min": 11,
                  "valued_max": 11, "missing": [0.0833, 0.0]}}


def test_every_table_runs_in_a_child_with_the_country_and_the_sets(tmp_path: Path, capsys) -> None:  # noqa: ANN001
    importer = _Importer([READ, Failed("http_404"), {**READ, "outcome": "failed", "code": "no_region_key",
                                                      "format": "xlsx"}])
    sets = {"DE": tmp_path / "sets-DE.json"}
    drafts = [DRAFT, {**DRAFT, "number": 4}, {**DRAFT, "number": 5, "country": "CH", "host": "other.example.org"}]
    files = trial.run_drafts(drafts, importer, tmp_path, sets, time.monotonic() + 60,  # type: ignore[arg-type]
                             lambda draft, numbers: print(trial._line(draft, numbers)))
    # The hosts in turn: the second table of stat.example.org waits its spacing while the other host is read.
    assert [job["country"] for job in importer.jobs] == ["DE", "CH", "DE"]
    assert [f["number"] for f in files] == [3, 5, 4]
    # The sets of the table's country, none for a country without a built set (F31).
    assert [job["sets"] for job in importer.jobs] == [str(sets["DE"]), None, str(sets["DE"])]
    assert {job["level"] for job in importer.jobs} == {"district"} and not any("mode" in job for job in importer.jobs)
    assert [f.get("code") for f in files] == [None, "http_404", "no_region_key"]
    shown = capsys.readouterr().out
    assert "Tabelle 3 (genesis, stat.example.org)" in shown and "fehlend je Zeitpunkt" in shown
    assert "secret-path" not in shown and "id=7" not in shown
    summary = trial.summarize(files)
    assert summary["notes"] == {"map": 1} and summary["missing_max"] == {"tables": 1, "any": 1, "over_5_percent": 1}
    assert summary["formats"] == {"csv": 1, "-": 1, "xlsx": 1} and summary["peak_mb_max"] == 80.0
    assert list(tmp_path.iterdir()) == []  # every work folder is gone


def test_what_is_left_at_the_end_of_the_time_is_skipped(tmp_path: Path) -> None:
    importer = _Importer([])
    files = trial.run_drafts([DRAFT], importer, tmp_path, None, time.monotonic() - 1)  # type: ignore[arg-type]
    assert files[0]["outcome"] == "skipped" and importer.jobs == []
    assert trial._line(DRAFT, files[0]).endswith("nicht gelesen, Zeit um")  # type: ignore[arg-type]


def test_a_table_past_its_time_ends_as_time_limit(tmp_path: Path) -> None:
    class _Slow(_Importer):
        def child(self, workdir: Path, beat, turns) -> dict[str, Any]:  # noqa: ANN001
            time.sleep(0.05)
            beat()
            return READ

    files = trial.run_drafts([DRAFT], _Slow([]), tmp_path, None, time.monotonic() + 0.01)  # type: ignore[arg-type]
    assert files[0]["code"] == "time_limit"


def test_the_first_turn_of_a_host_waits_one_spacing_after_the_probe() -> None:
    turns = LocalTurns("stat.example.org", 2.0, 2.0)
    turns.ask("stat.example.org")
    assert not turns.step() and 1.5 < (turns.due_in() or 0) <= 2.0
    assert LocalTurns("stat.example.org").due_in() is None


class _Pipe:
    def __init__(self) -> None:
        self.sent: list[Any] = []

    def send(self, message: Any) -> None:
        self.sent.append(message)

    def close(self) -> None:
        pass


def test_the_child_sends_the_numbers_with_its_time_and_memory(tmp_path: Path, monkeypatch) -> None:  # noqa: ANN001
    bounds: list[float] = []

    def fake_fetch(_pacer, *, max_crawl_delay: float):  # noqa: ANN001, ANN202
        bounds.append(max_crawl_delay)

        def fetch(url: str, target: Path, max_bytes: int) -> tuple[int, str | None]:
            target.write_bytes(SERIES.encode())
            return target.stat().st_size, "text/csv"
        return fetch

    monkeypatch.setattr(table_trial_child, "gateway_fetch", fake_fetch)
    (tmp_path / JOB_NAME).write_text(json.dumps({"source": HREF, "country": "DE", "max_bytes": 1000, "sets": None}))
    pipe = _Pipe()
    table_trial_child._run(tmp_path, pipe)
    ((kind, info),) = pipe.sent
    assert kind == "done" and info["outcome"] == "read" and info["seconds"] >= 0 and "peak_mb" in info
    assert "secret-path" not in json.dumps(info)
    # A table waits a Crawl-delay up to the bound of the gateway instead of the 1 s of a map layer.
    assert bounds == [30.0]


def test_a_failed_fetch_is_sent_as_its_code(tmp_path: Path, monkeypatch) -> None:  # noqa: ANN001
    def fake_fetch(_pacer, **_: object):  # noqa: ANN001, ANN202
        def fetch(url: str, target: Path, max_bytes: int) -> tuple[int, str | None]:
            raise ImportFailed("robots", ("rule:root",))
        return fetch

    monkeypatch.setattr(table_trial_child, "gateway_fetch", fake_fetch)
    (tmp_path / JOB_NAME).write_text(json.dumps({"source": HREF, "country": "DE", "max_bytes": 1000, "sets": None}))
    pipe = _Pipe()
    table_trial_child._run(tmp_path, pipe)
    assert pipe.sent == [("failed", "robots", ["rule:root"])]


def test_main_without_a_readable_drafts_file_says_so_without_an_address(tmp_path: Path, capsys) -> None:  # noqa: ANN001
    path = tmp_path / "drafts.json"
    path.write_text(json.dumps({"started": 1.0, "drafts": [{**DRAFT, "country": "Germany"}]}))
    assert trial.main(["--drafts", str(path), "--no-boundaries"]) == 3
    assert "secret-path" not in capsys.readouterr().out and not path.exists()


def test_the_hosts_take_turns() -> None:
    drafts = [{**DRAFT, "number": n, "host": host} for n, host in ((1, "a.example.org"), (2, "a.example.org"),
                                                                    (3, "a.example.org"), (4, "b.example.org"))]
    assert [d["number"] for d in trial.interleave(drafts)] == [1, 4, 2, 3]  # type: ignore[arg-type]


def test_the_summary_counts_the_misses_of_what_the_queue_takes() -> None:
    read = {"outcome": "read", "queue": True, "key_form": "strict", "scheme": "DE", "layout": "long", "stated": [],
            "symbols": [], "match": {"note": "keys_unmatched", "set": None, "stand": None},
            "misses": {"title_level": "district", "rows": 40, "hit": 30, "top": [["not_in_set", 6], ["key_length", 4]]}}
    unlevelled = {**read, "queue": False, "misses": {"title_level": None, "rows": 5, "hit": 0, "top": [["absent", 5]]}}
    failed = {"outcome": "failed", "code": "layout_unknown", "looks": "html", "queue": True}
    summary = trial.summarize([read, unlevelled, failed])
    assert summary["queue"] == {"read": 1, "read_with_level": 1, "rows": 40, "hits": 30, "resting": 0,
                                "misses": {"not_in_set": 6, "key_length": 4}}
    assert summary["looks"] == {"html": 1}


def test_a_refused_file_shows_its_form_and_a_read_one_its_repeats_and_check() -> None:
    form = {"delimiter": "semicolon", "quoted_lines": 0, "rows": 18, "width": 3, "width_share": 0.78,
            "widths": [[3, 14], [1, 4]], "head": 2, "foot": 2, "blank": 0, "single": 4, "rules": 1, "key_column": None,
            "key_name_column": [0, 12], "columns": [{"blank": 2, "key_name": 12}, {"blank": 14}, {"number": 12}]}
    failed = {"outcome": "failed", "code": "no_region_key", "format": "csv", "bytes": 900, "looks": "text",
              "form": form, "seconds": 1.0, "peak_mb": 50.0}
    shown = trial._line(DRAFT, failed)  # type: ignore[arg-type]
    assert "Form: Trennzeichen semicolon" in shown and "Kopf 2, Fuss 2" in shown and "kn12" in shown
    sheets = {**failed, "format": "xlsx", "form": {"sheets": [form, {"rows": 0, "width": 0}]}}
    assert "Blatt 1:" in trial._line(DRAFT, sheets) and "Blatt 2: 0 Zeilen" in trial._line(DRAFT, sheets)  # type: ignore[arg-type]
    read = {**READ, "duplicates": 3, "repeats": "breakdown",
            "import": {"check": "ok", "measures_kept": 1, "values_kb": 2.5, "seconds": 0.2}}
    line = trial._line(DRAFT, read)  # type: ignore[arg-type]
    assert "doppelte Schluessel 3, Wiederholung breakdown" in line and "Import: Pruefung ok, 1 Messgroessen" in line
    summary = trial.summarize([read, failed])
    assert summary["repeats"] == {"breakdown": 1} and summary["duplicates"] == 1
    assert summary["imports"] == {"ok": 1} and summary["forms"] == {"csv": 1}


def test_why_a_host_rested_is_counted_and_a_crawl_delay_over_30_s_left_to_otto() -> None:
    rested = {"outcome": "failed", "code": "host_resting", "detail": ["rest:crawl-delay-45"], "host": "slow.example.org"}
    status = {"outcome": "failed", "code": "host_resting", "detail": ["rest:robots-503"], "host": "down.example.org"}
    allowed = {"outcome": "failed", "code": "http_404", "detail": ["rest:crawl-delay-20"], "host": "ok.example.org"}
    assert trial.crawl_delays([rested, status, allowed]) == {"slow.example.org": 45.0}
    summary = trial.summarize([rested, status])
    assert summary["rest"] == {"rest:crawl-delay-45": 1, "rest:robots-503": 1}
    assert summary["crawl_delay_over_30"] == {"slow.example.org": 45.0}
    shown = trial._line({**DRAFT, "host": "slow.example.org"}, rested)  # type: ignore[arg-type]
    assert "host_resting rest:crawl-delay-45 (Crawl-delay ueber 30 s: Otto entscheidet)" in shown


class _Conn:
    read_only = False

    def __enter__(self) -> _Conn:
        return self

    def __exit__(self, *_: object) -> None:
        return None


def test_the_sets_are_written_once_per_country_of_the_drafts_in_the_shape_of_the_import(
        tmp_path: Path, monkeypatch, capsys) -> None:  # noqa: ANN001
    written: list[str] = []

    def write_sets(conn: _Conn, country: str, path: Path) -> int:
        assert conn.read_only
        written.append(country)
        document = [{"set_id": "de-district", "stand": "2025-12-31", "keys": {"99001": ["A", 1, 0, 0, 1, 1]}}]
        path.write_text(json.dumps(document if country == "DE" else []))
        return 1 if country == "DE" else 0

    monkeypatch.setattr(trial.psycopg, "connect", lambda **_: _Conn())
    monkeypatch.setattr(trial, "write_sets", write_sets)
    assert trial._sets(False, ["DE", "CH", "DE"], tmp_path) == {"DE": tmp_path / "sets-DE.json"}
    assert written == ["CH", "DE"]
    shown = capsys.readouterr().out
    assert "Grenzen DE: de-district 2025-12-31 (1)" in shown and "99001" not in shown
    assert trial._sets(True, ["DE"], tmp_path) is None


def test_a_database_that_cannot_be_reached_leaves_only_reading_without_its_address(
        tmp_path: Path, monkeypatch, capsys) -> None:  # noqa: ANN001
    def refuse(**_: object) -> None:
        raise trial.psycopg.OperationalError("connection to server at 10.0.0.9 failed")

    monkeypatch.setattr(trial.psycopg, "connect", refuse)
    assert trial._sets(False, ["DE"], tmp_path) is None
    shown = capsys.readouterr().out
    assert "OperationalError" in shown and "10.0.0.9" not in shown


def test_the_kept_drafts_carry_the_check_of_each_table_and_the_output_none_of_them(tmp_path: Path, capsys) -> None:
    other = {**DRAFT, "number": 4, "dataset_id": "src.entry-4", "href": "https://stat.example.org/u.csv"}
    files = [{"number": 3, "outcome": "read", "import": {"check": "ok"}},
             {"number": 4, "outcome": "failed", "code": "layout_unknown"}]
    kept = trial.kept_drafts([trial.Draft(**DRAFT), trial.Draft(**other)], files)
    assert kept == {"drafts": [
        {"number": 3, "dataset_id": "src.entry-3", "href": HREF, "host": "stat.example.org", "queue": True,
         "check": "ok"},
        {"number": 4, "dataset_id": "src.entry-4", "href": "https://stat.example.org/u.csv",
         "host": "stat.example.org", "queue": True, "check": None}]}


def test_main_keeps_the_drafts_only_in_its_own_file_readable_by_its_owner(tmp_path: Path, monkeypatch, capsys) -> None:
    import os

    def run_drafts(drafts, *_, **__):
        return [{"number": d["number"], "stratum": d["stratum"], "queue": d["queue"], "host": d["host"],
                 "marks": d["marks"], "outcome": "skipped", "import": {"check": "ok"}} for d in drafts]

    monkeypatch.setattr(trial, "run_drafts", run_drafts)
    out, kept = tmp_path / "a21-probe-2.json", tmp_path / "table-drafts.json"
    argv = ["--drafts", str(_drafts(tmp_path, [DRAFT])), "--no-boundaries", "--json", str(out), "--keep-drafts",
            str(kept)]
    assert trial.main(argv) == 0
    assert json.loads(kept.read_text())["drafts"][0]["dataset_id"] == "src.entry-3"
    assert os.stat(kept).st_mode & 0o777 == 0o600
    text = capsys.readouterr().out
    assert "nicht weitergeben): 1 bestanden" in text
    for shown in (text, out.read_text()):
        assert "src.entry-3" not in shown and HREF not in shown
