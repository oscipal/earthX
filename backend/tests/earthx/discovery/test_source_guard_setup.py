"""Where the guard against the pattern of a scan gets its values and its run (M6-30 §2.7, §2.9): ``source_guard.yaml``
read strictly, ``EARTHX_HARVEST_RUN`` checked, and both handed to the gateway the harvest's steps open."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest

from earthx.catalog.entry_files import EntryFileError
from earthx.catalog.source_guard import SOURCE_GUARD_FILE, load_source_guard, read_source_guard
from earthx.discovery import source_gateway
from earthx.discovery.source_gateway import HARVEST_RUN_ENV, harvest_run, open_source_gateway
from earthx.gateway import GuardLimits, Policy

GOOD = """\
failed_connects:
  max: 20
  window_s: 60
  pause_s: 600
  pauses_per_run: 3
"""


def _file(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "source_guard.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_the_file_of_the_repository_holds_the_start_values_of_otto() -> None:
    assert load_source_guard() == GuardLimits(failed_max=20, failed_window_s=60, failed_pause_s=600, pauses_per_run=3)
    assert SOURCE_GUARD_FILE.name == "source_guard.yaml"


@pytest.mark.parametrize(
    ("text", "named"),
    [
        (GOOD.replace("  max: 20", "  max: 0"), "failed_connects.max"),
        (GOOD.replace("  max: 20", "  max: 20.5"), "failed_connects.max"),
        (GOOD.replace("  max: 20", "  max: yes"), "failed_connects.max"),
        (GOOD.replace("pause_s: 600", "pause_s: 86401"), "failed_connects.pause_s"),
        (GOOD.replace("pauses_per_run: 3", "pauses_per_run: 101"), "failed_connects.pauses_per_run"),
        (GOOD.replace("  window_s: 60\n", ""), "failed_connects holds exactly"),
        (GOOD + "  extra: 1\n", "failed_connects holds exactly"),
        (GOOD + "net24: {}\n", "holds exactly failed_connects"),
        ("[]\n", "holds exactly failed_connects"),
        ("failed_connects: 20\n", "failed_connects holds exactly"),
    ],
)
def test_a_wrong_value_stops_the_start_with_its_name(tmp_path: Path, text: str, named: str) -> None:
    with pytest.raises(EntryFileError, match=named.replace(".", r"\.")):
        read_source_guard(_file(tmp_path, text))


def test_a_missing_file_is_named(tmp_path: Path) -> None:
    with pytest.raises(EntryFileError, match="not found"):
        read_source_guard(tmp_path / "source_guard.yaml")


@pytest.mark.parametrize("stamp", ["2026-12-17_0300", "2026-12-17_0300-2", " 2026-12-17_0300 "])
def test_the_stamp_of_the_cycle_names_the_run(stamp: str) -> None:
    assert harvest_run({HARVEST_RUN_ENV: stamp}) == f"harvest-{stamp.strip()}"


@pytest.mark.parametrize("stamp", ["otto", "2026-12-17", "2026-12-17_0300;rm", "2026-12-17_0300-", "２０２６-12-17_0300"])
def test_anything_else_is_refused_without_repeating_it(stamp: str) -> None:
    with pytest.raises(RuntimeError) as raised:
        harvest_run({HARVEST_RUN_ENV: stamp})
    assert stamp.strip() not in str(raised.value)


def test_without_a_stamp_the_run_is_the_process() -> None:
    assert harvest_run({}) == harvest_run({HARVEST_RUN_ENV: " "}) == source_gateway._PROCESS_RUN
    assert source_gateway._PROCESS_RUN.startswith("process-")


class _Conn:
    autocommit = True

    async def __aenter__(self) -> _Conn:
        return self

    async def __aexit__(self, *_: object) -> None:
        return None


def _opened(monkeypatch: pytest.MonkeyPatch, **options: Any) -> Any:
    async def connect() -> _Conn:
        return _Conn()

    async def go() -> Any:
        async with open_source_gateway(
            Policy(allowed_hosts=frozenset({"example.org"})), connect=connect, halt=None, **options
        ) as gateway:
            return gateway

    return asyncio.run(go())


def test_the_gateway_of_the_harvest_gets_the_limits_and_the_run(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(HARVEST_RUN_ENV, "2026-12-17_0300")
    gateway = _opened(monkeypatch)
    assert gateway._guard == load_source_guard()
    assert gateway._coordinator._run == "harvest-2026-12-17_0300"
    assert _opened(monkeypatch, guard=None)._guard is None


def test_a_wrong_stamp_opens_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(HARVEST_RUN_ENV, "später")
    connected: list[object] = []

    async def connect() -> _Conn:
        connected.append(1)
        return _Conn()

    async def go() -> None:
        async with open_source_gateway(Policy(allowed_hosts=frozenset({"example.org"})), connect=connect, halt=None):
            raise AssertionError("no gateway opens")

    with pytest.raises(RuntimeError, match=HARVEST_RUN_ENV):
        asyncio.run(go())
    assert connected == []
