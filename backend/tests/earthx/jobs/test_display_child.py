"""The child of a vector import says where an import failed, in its log field by field (A4b, probe of 17.12.2026)."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import pytest

from earthx.jobs import display_child
from earthx.processing.vector_import import ImportFailed


class _Conn:
    def __init__(self) -> None:
        self.sent: list[Any] = []

    def send(self, message: Any) -> None:
        self.sent.append(message)

    def close(self) -> None:
        return None


def _failing(code: str, detail: tuple[str, ...]):
    def run_import(*_: object, **__: object) -> dict[str, Any]:
        raise ImportFailed(code, detail)

    return run_import


def test_a_failed_tool_is_logged_with_its_step_tool_exit_and_gdal_class(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    detail = ("step:tiles", "tool:tippecanoe", "exit:1", "gdal:6", "ext:.gdb")
    monkeypatch.setattr(display_child, "run_import", _failing("tool_failed", detail))
    conn = _Conn()
    with caplog.at_level(logging.WARNING, logger=display_child.__name__):
        display_child._run(tmp_path, conn)
    assert conn.sent == [("failed", "tool_failed", list(detail))]
    (record,) = [record for record in caplog.records if record.name == display_child.__name__]
    assert record.getMessage() == "display import failed" and record.levelno == logging.WARNING
    assert (record.code, record.step, record.tool, record.exit, record.gdal) == ("tool_failed", "tiles", "tippecanoe",
                                                                                 "1", "6")
    assert not hasattr(record, "ext"), "only where a tool failed is logged, nothing of the source"


def test_a_failure_without_a_tool_is_logged_with_its_code_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(display_child, "run_import", _failing("paging_unstable", ()))
    with caplog.at_level(logging.WARNING, logger=display_child.__name__):
        display_child._run(tmp_path, _Conn())
    (record,) = [record for record in caplog.records if record.name == display_child.__name__]
    assert record.code == "paging_unstable"
    assert not any(hasattr(record, key) for key in ("step", "tool", "exit", "gdal"))
