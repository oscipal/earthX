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
new_addresses:
  per_minute: 30
  max_wait_s: 600
net24:
  new_per_minute: 6
  max_wait_s: 600
  dead: 3
  dead_window_s: 600
  rest_s: 3600
"""


def _file(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "source_guard.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_the_file_of_the_repository_holds_the_start_values_of_otto() -> None:
    assert load_source_guard() == GuardLimits(
        failed_max=20,
        failed_window_s=60,
        failed_pause_s=600,
        pauses_per_run=3,
        new_per_minute=30,
        new_max_wait_s=600,
        net_new_per_minute=6,
        net_max_wait_s=600,
        net_dead=3,
        net_dead_window_s=600,
        net_rest_s=3600,
    )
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
        (GOOD.replace("  pauses_per_run: 3\n", "  pauses_per_run: 3\n  extra: 1\n"), "failed_connects holds exactly"),
        (GOOD.replace("  per_minute: 30", "  per_minute: 601"), "new_addresses.per_minute"),
        (GOOD.replace("  per_minute: 30", "  per_minute: 0.5"), "new_addresses.per_minute"),
        (GOOD.replace("  max_wait_s: 600\nnet24", "  max_wait_s: 3601\nnet24"), "new_addresses.max_wait_s"),
        (GOOD.replace("new_per_minute: 6", "new_per_minute: 0"), "net24.new_per_minute"),
        (GOOD.replace("dead: 3", "dead: 101"), "net24.dead"),
        (GOOD.replace("dead_window_s: 600", "dead_window_s: 0"), "net24.dead_window_s"),
        (GOOD.replace("rest_s: 3600", "rest_s: 86401"), "net24.rest_s"),
        (GOOD.replace("  rest_s: 3600\n", ""), "net24 holds exactly"),
        (GOOD.split("new_addresses:")[0], "holds exactly failed_connects, net24, new_addresses"),
        (GOOD + "net16: {}\n", "holds exactly failed_connects"),
        ("[]\n", "holds exactly failed_connects"),
        ("failed_connects: 20" + GOOD[GOOD.index("\nnew_addresses:"):], "failed_connects holds exactly"),
    ],
)
def test_a_wrong_value_stops_the_start_with_its_name(tmp_path: Path, text: str, named: str) -> None:
    assert read_source_guard(_file(tmp_path, GOOD)) == load_source_guard()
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
