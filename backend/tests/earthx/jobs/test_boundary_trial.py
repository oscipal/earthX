"""The trial of the boundary build for Otto's machine (A21a, plan §15 ``a21-grenzen``; ``boundaries --trial``).

It reads the stand from ``boundaries.yaml`` of the repository and writes nothing to a database or a store; the child
is a stand-in that leaves what the core leaves. No source is fetched (adr/0002).
"""

from __future__ import annotations

import dataclasses
import json
import re
from pathlib import Path
from typing import Any

import pytest

from earthx.catalog.boundaries import load_boundaries
from earthx.catalog.licences import load_licences
from earthx.catalog.sources import read_sources
from earthx.jobs import boundaries
from earthx.jobs.display_import import Failed
from earthx.processing import boundary_import

STAND = "2025-12-31"
SHIPPED = next(source for source in load_boundaries(load_licences(read_sources()).terms)
               if source.source_id == "de-vg250")
DIGEST = "e" * 64
NUMBERS = {"outcome": "passed", "check_reason": "ok", "areas": 400, "parts": 431, "area_km2": 357590.0,
           "west": 5.87, "south": 47.27, "east": 15.04, "north": 55.06, "tiles": 900,
           "tiles_per_zoom": {"0": 1, "10": 300, "11": 599}, "largest_tile_bytes": 210000, "tiles_bytes": 9 * 1024**2,
           "min_zoom": 0, "max_zoom": 11, "peak_mb": 310.0}


class _Child:
    def __init__(self, failed: Failed | None = None, sets: dict[str, Any] | None = None) -> None:
        self.failed = failed
        self.sets = sets
        self.jobs: list[dict[str, Any]] = []
        self.result: dict[str, Any] = {}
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
                  "peak_mb": 300.0, **self.result}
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


def test_a_trial_cuts_every_level_of_the_stand_and_writes_its_numbers_to_out(
    child: _Child, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert boundaries.main(["--trial", STAND, "--out", str(tmp_path)]) == 0
    [job] = child.jobs
    assert [spec["set"] for spec in job["sets"]] == ["de-state", "de-district", "de-municipality"]
    # The stand carries its hash in Git since the check of 17.12.2026 (F13 = 1): the trial writes no pins.
    assert re.fullmatch("[0-9a-f]{64}", job["sha256"]) and {spec["area_km2"] for spec in job["sets"]} == {357588.0}
    assert child.hosts == ["daten.gdz.bkg.bund.de"]
    out = capsys.readouterr().out
    # The peak of the import once, each level with the peak of its own tools.
    assert "Datei: 70.0 MB, Spitze des Imports 420 MB" in out
    assert ("  DE district 2025-12-31: built, 400 Gebiete (431 Teile), Fläche 357590 km², 900 Kacheln "
            "(z0 1 z10 300 z11 599), 9.0 MB, größte Kachel 205 KB, Spitze 310 MB, "
            "Ausdehnung W 5.9 S 47.3 O 15.0 N 55.1") in out
    assert DIGEST not in out and job["sha256"] not in out and "https" not in out and "gdz" not in out
    numbers = json.loads((tmp_path / boundaries.TRIAL_NAME).read_text(encoding="utf-8"))
    assert numbers["stand"] == STAND and numbers["sets"]["de-municipality"]["areas"] == 400
    assert numbers["peak_mb"] == 420.0 and numbers["sets"]["de-state"]["peak_mb"] == 310.0
    assert DIGEST not in json.dumps(numbers)
    assert not (tmp_path / boundaries.PINS_NAME).exists()


def test_a_stand_without_a_hash_in_git_writes_the_hash_to_out(child: _Child, tmp_path: Path,
                                                               monkeypatch: pytest.MonkeyPatch,
                                                               capsys: pytest.CaptureFixture[str]) -> None:
    unpinned = dataclasses.replace(SHIPPED, stands=(dataclasses.replace(SHIPPED.stands[-1], sha256=None),))
    real = boundary_import.registry_job
    monkeypatch.setattr(boundary_import, "registry_job", lambda source_id, stand: real(source_id, stand, [unpinned]))
    assert boundaries.main(["--trial", STAND, "--out", str(tmp_path)]) == 0
    assert child.jobs[0]["sha256"] is None
    assert json.loads((tmp_path / boundaries.PINS_NAME).read_text(encoding="utf-8")) == [
        {"source_id": "de-vg250", "stand": STAND, "sha256": DIGEST}]
    out = capsys.readouterr().out
    assert "Hash der Datei in boundary-pins.json geschrieben" in out and DIGEST not in out


def test_a_geojson_without_a_hash_in_git_names_the_hash_of_its_content(child: _Child, tmp_path: Path,
                                                                      monkeypatch: pytest.MonkeyPatch,
                                                                      capsys: pytest.CaptureFixture[str]) -> None:
    shipped = next(source for source in load_boundaries(load_licences(read_sources()).terms)
                   if source.source_id == "at-bezirke")
    unpinned = dataclasses.replace(shipped, stands=tuple(dataclasses.replace(stand, sha256=None)
                                                         for stand in shipped.stands))
    real = boundary_import.registry_job
    monkeypatch.setattr(boundary_import, "registry_job", lambda source_id, stand: real(source_id, stand, [unpinned]))
    child.result = {"hash_of": "content"}
    assert boundaries.main(["--trial", "2026-01-01", "--source", "at-bezirke", "--out", str(tmp_path)]) == 0
    assert json.loads((tmp_path / boundaries.PINS_NAME).read_text(encoding="utf-8")) == [
        {"source_id": "at-bezirke", "stand": "2026-01-01", "sha256": DIGEST}]
    out = capsys.readouterr().out
    assert "Hash des Inhalts in boundary-pins.json geschrieben" in out and DIGEST not in out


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


def test_a_trial_of_austria_names_the_overlap_check_of_every_set(child: _Child, tmp_path: Path,
                                                                 capsys: pytest.CaptureFixture[str]) -> None:
    """A21f-AT: the districts with Vienna whole and split, the sum against the union; a failed check with its numbers,
    a missing field with the fields of the layer, never an address or a hash."""
    child.sets = {
        "at-district": {**NUMBERS, "areas": 94, "parts": 94, "area_km2": 83882.4, "union_km2": 83882.1,
                        "overlap_pct": 0.0004},
        "at-district_wien_split": {"outcome": "failed", "check_reason": "overlapping_areas", "area_km2": 84297.0,
                                   "union_km2": 83882.0, "overlap_pct": 0.4947},
    }
    assert boundaries.main(["--trial", "2026-01-01", "--source", "at-bezirke", "--out", str(tmp_path)]) == 1
    [job] = child.jobs
    assert [spec["set"] for spec in job["sets"]] == ["at-district", "at-district_wien_split"]
    assert job["sets"][1]["select"]["expect"] == [{"first": "AT-901", "last": "AT-923", "count": 23}]
    out = capsys.readouterr().out
    assert ("  AT district 2026-01-01: built, 94 Gebiete (94 Teile), Fläche 83882 km², Vereinigung 83882 km², "
            "Abweichung Summe/Vereinigung +0.000 %, 900 Kacheln") in out
    assert ("  AT district_wien_split 2026-01-01: failed overlapping_areas, Fläche 84297 km², Vereinigung 83882 km², "
            "Abweichung Summe/Vereinigung +0.495 %") in out
    # The hash of the content is in Git (26.12.2026): the job carries it, and nothing is pinned.
    assert job["sha256"] == "b4e5fe26f830af67c5b99e9e7aa91d52ceaab4083db036e174c34be0a9c64c83"
    assert "Hash" not in out and not (tmp_path / boundaries.PINS_NAME).exists()
    assert DIGEST not in out and "https" not in out and "statistik" not in out and "STATISTIK" not in out


def test_a_missing_field_names_the_fields_of_the_layer(child: _Child, tmp_path: Path,
                                                       capsys: pytest.CaptureFixture[str]) -> None:
    child.sets = {"at-municipality": {"outcome": "failed", "check_reason": "field_missing", "fields": ["gkz", "name"]}}
    assert boundaries.main(["--trial", "2026-01-01", "--source", "at-gemeinden", "--out", str(tmp_path)]) == 1
    out = capsys.readouterr().out
    assert "  AT municipality 2026-01-01: failed field_missing, Felder der Quelle: gkz name" in out
    assert "  AT state 2026-01-01: failed missing" in out
