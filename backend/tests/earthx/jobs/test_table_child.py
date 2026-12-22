"""The child of a table import: what it sends and what it passes the core (A21c PR 2; :mod:`earthx.jobs.table_child`)."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

import pytest

from earthx.jobs import table_child
from earthx.processing.table_trial import TABLE_CRAWL_DELAY_S
from earthx.processing.vector_import import ImportFailed


class _Conn:
    def __init__(self) -> None:
        self.sent: list[Any] = []
        self.closed = False

    def send(self, message: Any) -> None:
        self.sent.append(message)

    def close(self) -> None:
        self.closed = True


@pytest.fixture
def workdir(tmp_path: Path) -> Path:
    (tmp_path / "job.json").write_text(json.dumps({"source": "https://stat.example.org/a.csv", "version": "v0001"}))
    return tmp_path


def test_a_passed_table_sends_its_outcome_and_the_higher_peak(workdir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, Any] = {}

    def run_table_import(path: Path, *, fetch: Any, seed: str) -> dict[str, Any]:
        seen.update(path=path, seed=seed)
        return {"outcome": "passed", "peak_mb": 1.0, "regions": 4}

    def gateway_fetch(pacer: Any, *, max_crawl_delay: float) -> str:
        seen["max_crawl_delay"] = max_crawl_delay
        return "fetch"

    monkeypatch.setattr(table_child, "run_table_import", run_table_import)
    monkeypatch.setattr(table_child, "gateway_fetch", gateway_fetch)
    monkeypatch.setattr(table_child, "high_water_mb", lambda: 33.0)
    conn = _Conn()
    table_child._run(workdir, conn)
    assert conn.sent == [("done", {"outcome": "passed", "peak_mb": 33.0})] and conn.closed
    assert (seen["path"], seen["seed"]) == (workdir, "v0001"), "the version draws the sample"
    assert seen["max_crawl_delay"] == TABLE_CRAWL_DELAY_S == 30.0, "a Crawl-delay up to 30 s is waited out"


def test_a_failure_sends_its_code_and_detail_and_logs_only_the_code(
    workdir: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def run_table_import(*_: object, **__: object) -> dict[str, Any]:
        raise ImportFailed("robots_disallowed", ("cause:disallow",))

    monkeypatch.setattr(table_child, "run_table_import", run_table_import)
    conn = _Conn()
    with caplog.at_level(logging.WARNING, logger=table_child.__name__):
        table_child._run(workdir, conn)
    assert conn.sent == [("failed", "robots_disallowed", ["cause:disallow"])]
    record = next(r for r in caplog.records if r.getMessage() == "table child failed")
    assert record.code == "robots_disallowed"
    assert "stat.example.org" not in caplog.text and "v0001" not in caplog.text
