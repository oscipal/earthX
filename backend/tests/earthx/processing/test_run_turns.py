"""Every read of a source in a run takes one turn of its host and accounts for it (M6-26 §2.1, §5 "Läufe").

The scenes of `test_mosaic.py`, served through the real `readers` (``sources.serve``); the turns are a recording
stand-in where the child of a run has its pipe.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from earthx.readers.limits import pace_reads
from tests.earthx.processing import sources
from tests.earthx.processing.test_mosaic import _recipe, _run, scenes, served  # noqa: F401 - fixtures


class Turns:
    def __init__(self) -> None:
        self.calls: list[tuple] = []

    def paces(self, host: str) -> bool:
        return host == sources.HOST

    def timeout_s(self, host: str) -> float | None:
        return None

    def wait(self, host: str) -> None:
        self.calls.append(("pace", host))

    def account(
        self, host: str, requests: int, *, failed: bool = False, retry_after: float | None = None, kind: str | None = None
    ) -> None:
        self.calls.append(("account", host, failed))


def paced(monkeypatch: pytest.MonkeyPatch) -> Turns:
    """Turns for the reads from now on (a fixture for the run, a call for the export, whose crop reads before)."""
    # `sources.serve` gives GDAL a file on disk, which has no host; the address it stands for has one.
    for module in ("earthx.readers.cog", "earthx.processing.source", "earthx.processing.export"):
        monkeypatch.setattr(f"{module}.source_host", lambda path: sources.HOST)
    fake = Turns()
    pace_reads(fake)
    return fake


@pytest.fixture
def turns(monkeypatch: pytest.MonkeyPatch) -> Iterator[Turns]:
    yield paced(monkeypatch)
    pace_reads(None)


def alternating(turns: Turns) -> list[str]:
    kinds = [call[0] for call in turns.calls]
    assert kinds and kinds == ["pace", "account"] * (len(kinds) // 2), "one turn at a time, each accounted for"
    assert {call[1] for call in turns.calls} == {sources.HOST}
    return kinds


@pytest.mark.usefixtures("served")
@pytest.mark.parametrize("items", [["A"], ["A", "B", "C"]])
def test_every_read_takes_one_turn_and_accounts_for_it_before_the_next(
    turns: Turns, tmp_path: Path, items: list[str]
) -> None:
    result = _run(_recipe(items), tmp_path)
    assert result.blocks >= 1
    kinds = alternating(turns)
    assert not any(call[0] == "account" and call[2] for call in turns.calls)
    # Each scene is opened on a turn, and every block reads on one.
    assert kinds.count("pace") >= len(items) + result.blocks

