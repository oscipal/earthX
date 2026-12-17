"""The child of a boundary build speaks the messages of a vector import (A21a; ``earthx.jobs.boundary_child``).

The core is a stand-in here; it runs on synthetic boundaries in ``tests/earthx/processing/test_boundary_import.py``.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from earthx.jobs import boundary_child
from earthx.processing.vector_import import ImportFailed


class _Pipe:
    def __init__(self) -> None:
        self.sent: list[tuple] = []
        self.closed = False

    def send(self, message: tuple) -> None:
        self.sent.append(message)

    def close(self) -> None:
        self.closed = True


def _core(outcome: dict[str, Any] | ImportFailed):
    def run(workdir: Path, *, fetch: Any, beat: Any) -> dict[str, Any]:
        beat(12.5)
        if isinstance(outcome, ImportFailed):
            raise outcome
        return outcome

    return run


def test_a_finished_file_says_done_with_its_peak_only(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(boundary_child, "run_boundary_import",
                        _core({"sha256": "d" * 64, "sets": {"de-district": {}}, "peak_mb": 80.0}))
    pipe = _Pipe()
    boundary_child._run(tmp_path, pipe)
    assert pipe.sent == [("progress", 0, 1, 12.5), ("done", {"peak_mb": 80.0})]
    assert pipe.closed


def test_a_failed_file_says_its_code_and_detail(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(boundary_child, "run_boundary_import", _core(ImportFailed("robots_denied", ("rule:root",))))
    pipe = _Pipe()
    boundary_child._run(tmp_path, pipe)
    assert pipe.sent[-1] == ("failed", "robots_denied", ["rule:root"])
