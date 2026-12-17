"""The trial of the boundary build for Otto's machine (A21a, plan §15 ``a21-grenzen``; ``boundaries --trial``).

It reads the stand from ``boundaries.yaml`` of the repository and writes nothing to a database or a store; the child
is a stand-in that leaves what the core leaves. No source is fetched (adr/0002).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from earthx.jobs import boundaries
from earthx.jobs.display_import import Failed

STAND = "2025-12-31"
DIGEST = "e" * 64
NUMBERS = {"outcome": "passed", "check_reason": "ok", "areas": 400, "parts": 431, "area_km2": 357590.0,
           "west": 5.87, "south": 47.27, "east": 15.04, "north": 55.06, "tiles": 900,
           "tiles_per_zoom": {"0": 1, "10": 300, "11": 599}, "largest_tile_bytes": 210000, "tiles_bytes": 9 * 1024**2,
           "min_zoom": 0, "max_zoom": 11}


class _Child:
    def __init__(self, failed: Failed | None = None, sets: dict[str, Any] | None = None) -> None:
        self.failed = failed
        self.sets = sets
        self.jobs: list[dict[str, Any]] = []
        self.hosts: list[str] = []

    def child(self, workdir: Path, beat: Any, turns: Any) -> dict[str, Any]:
        job = json.loads((workdir / boundaries.JOB_NAME).read_text(encoding="utf-8"))
        self.jobs.append(job)
        turns.ask("daten.gdz.bkg.bund.de")
        self.hosts.append(turns._host)
        if self.failed is not None:
            raise self.failed
        sets = self.sets if self.sets is not None else {spec["set"]: NUMBERS for spec in job["sets"]}
        result = {"sha256": DIGEST, "pinned": job["sha256"] is None, "source_bytes": 70 * 1024**2, "sets": sets,
                  "peak_mb": 300.0}
        (workdir / boundaries.RESULT_NAME).write_text(json.dumps(result), encoding="utf-8")
        return {"peak_mb": 420.0}


@pytest.fixture
def child(monkeypatch: pytest.MonkeyPatch) -> _Child:
    stand_in = _Child()
    monkeypatch.setattr(boundaries, "_importer", lambda root, store: stand_in)
    monkeypatch.setattr(boundaries, "tools_present", lambda: True)
    monkeypatch.setattr(boundaries, "configure_logging", lambda: None)

    def no_store() -> None:
        raise AssertionError("the trial opens no store")

    def no_database(**_: object) -> None:
        raise AssertionError("the trial opens no database")

    monkeypatch.setattr(boundaries.Store, "from_environ", classmethod(lambda cls: no_store()))
    monkeypatch.setattr(boundaries.psycopg, "connect", no_database)
    return stand_in


def test_a_trial_cuts_every_level_of_the_stand_and_writes_numbers_and_hash_to_out(
    child: _Child, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert boundaries.main(["--trial", STAND, "--out", str(tmp_path)]) == 0
    [job] = child.jobs
    assert [spec["set"] for spec in job["sets"]] == ["de-state", "de-district", "de-municipality"]
    assert job["sha256"] is None and {spec["area_km2"] for spec in job["sets"]} == {357588.0}
    assert child.hosts == ["daten.gdz.bkg.bund.de"]
    out = capsys.readouterr().out
    assert "Datei: 70.0 MB" in out
    assert ("  DE district 2025-12-31: built, 400 Gebiete (431 Teile), Fläche 357590 km², 900 Kacheln "
            "(z0 1 z10 300 z11 599), 9.0 MB, größte Kachel 205 KB, Spitze 420 MB") in out
    assert DIGEST not in out and "https" not in out and "gdz" not in out
    numbers = json.loads((tmp_path / boundaries.TRIAL_NAME).read_text(encoding="utf-8"))
    assert numbers["stand"] == STAND and numbers["sets"]["de-municipality"]["areas"] == 400
    assert DIGEST not in json.dumps(numbers)
    assert json.loads((tmp_path / boundaries.PINS_NAME).read_text(encoding="utf-8")) == [
        {"source_id": "de-vg250", "stand": STAND, "sha256": DIGEST}]


def test_a_set_that_failed_its_check_fails_the_trial(child: _Child, tmp_path: Path,
                                                     capsys: pytest.CaptureFixture[str]) -> None:
    child.sets = {"de-state": NUMBERS, "de-district": {"outcome": "failed", "check_reason": "area_mismatch"}}
    assert boundaries.main(["--trial", STAND, "--out", str(tmp_path)]) == 1
    out = capsys.readouterr().out
    assert "  DE district 2025-12-31: failed area_mismatch" in out
    assert "  DE municipality 2025-12-31: failed missing" in out


def test_a_failed_file_writes_no_hash(child: _Child, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    child.failed = Failed("robots", ("rule:root",))
    assert boundaries.main(["--trial", STAND, "--out", str(tmp_path)]) == 1
    assert "DE 2025-12-31: Datei fehlgeschlagen robots rule:root" in capsys.readouterr().out
    assert list(tmp_path.iterdir()) == []


def test_without_room_on_disk_the_trial_fetches_nothing(child: _Child, tmp_path: Path,
                                                        monkeypatch: pytest.MonkeyPatch,
                                                        capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(boundaries, "free_bytes", lambda path: 0)
    assert boundaries.main(["--trial", STAND, "--out", str(tmp_path)]) == 1
    assert "Datei fehlgeschlagen disk_space" in capsys.readouterr().out
    assert child.jobs == [] and list(tmp_path.iterdir()) == []


@pytest.mark.parametrize(("source", "stand"), [("de-vg250", "1950-12-31"), ("at-none", STAND)])
def test_a_stand_the_file_does_not_name_fetches_nothing(child: _Child, tmp_path: Path, source: str, stand: str,
                                                        capsys: pytest.CaptureFixture[str]) -> None:
    assert boundaries.main(["--trial", stand, "--source", source, "--out", str(tmp_path)]) == 2
    assert "nicht in boundaries.yaml" in capsys.readouterr().out
    assert child.jobs == []


@pytest.mark.parametrize("argv", [["--trial", STAND], ["--trial", STAND, "--out", "/nonexistent"],
                                  ["--trial", STAND, "--out", ".", "--pin"],
                                  ["--trial", STAND, "--out", ".", "--retry-failed"]])
def test_a_trial_needs_its_folder_and_builds_nothing(child: _Child, argv: list[str]) -> None:
    with pytest.raises(SystemExit) as stopped:
        boundaries.main(argv)
    assert stopped.value.code == 2
    assert child.jobs == []
