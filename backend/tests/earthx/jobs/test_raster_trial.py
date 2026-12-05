"""The trial of the raster job for Otto's machine (A14a): bounded, writes nothing, names no address.

The files come as drafts of the probe (earthx.discovery.raster_trial_probe, tested there).
"""

from __future__ import annotations

import json
import multiprocessing
import threading
from pathlib import Path

import pytest

from earthx.jobs import raster_trial
from earthx.jobs.config import WorkerConfig
from earthx.jobs.display_convert import MAX_SOURCE_BYTES
from earthx.jobs.display_import import DisplayImporter
from earthx.jobs.entry import ChildTarget

ADDRESS = "https://data.example.org/secret/path.tif"


DRAFT = raster_trial.Draft(host="data.example.org", format="geotiff", mode="convert", size=4_000_000, href=ADDRESS)


def _draft(**changes: object) -> dict[str, object]:
    return {**DRAFT, **changes}


def _write(path: Path, drafts: object) -> Path:
    path.write_text(json.dumps(drafts), encoding="utf-8")
    return path


def test_the_drafts_are_read_once_and_the_file_is_gone(tmp_path: Path) -> None:
    path = _write(tmp_path / "drafts.json", [_draft(), _draft(host="b.example.org", size=None), _draft()])
    drafts = raster_trial.read_drafts(path, 2)
    assert [d["host"] for d in drafts] == ["data.example.org", "b.example.org"]
    assert not path.exists(), "the file holds addresses"


def test_a_copy_is_the_way_unless_the_file_is_over_the_limit(tmp_path: Path) -> None:
    """Every draft is copied (the way that costs most); over the limit only the direct read the probe found (F4)."""
    over = MAX_SOURCE_BYTES + 1
    drafts = raster_trial.read_drafts(_write(tmp_path / "d.json", [
        _draft(mode="direct", format="cog"), _draft(mode="direct", format="cog", size=over)]), 10)
    assert [d["mode"] for d in drafts] == ["convert", "direct"]


@pytest.mark.parametrize("bad", [
    {"x": 1}, [1], [_draft(href="http://data.example.org/a.tif")], [_draft(mode="other")],
    [_draft(format="GeoTIFF; x")], [_draft(size=-1)], [_draft(size=True)], [_draft(host=None)],
    [_draft(mode="convert", size=MAX_SOURCE_BYTES + 1)],
], ids=["object", "number", "http", "mode", "format", "negative", "bool", "host", "copy_over_limit"])
def test_a_broken_drafts_file_is_refused_and_gone(tmp_path: Path, bad: object) -> None:
    path = _write(tmp_path / "d.json", bad)
    with pytest.raises(ValueError) as raised:
        raster_trial.read_drafts(path, 10)
    assert "example.org" not in str(raised.value) and not path.exists()


def test_the_limit_of_a_copy_is_that_of_the_display_rules() -> None:
    """The probe judges by display_rules.yaml, the child by its own constant: both say the same (F3)."""
    from earthx.catalog.display import read_display_rules

    assert read_display_rules().max_raster_bytes == MAX_SOURCE_BYTES


def _probed(host: str, mode: str, fmt: str, size: int | None):  # type: ignore[no-untyped-def]
    from earthx.catalog.display import DisplayKind
    from earthx.catalog.display_tiles import BlockAddress
    from earthx.discovery.display_probe import Draft, RasterDraft
    from earthx.discovery.raster_trial_probe import Probed

    href = f"https://{host}/f"
    return Probed(host, href, Draft(BlockAddress(DisplayKind.RASTER, href, "v", legend="style"),
                                    raster=RasterDraft(mode, fmt, size)))


def test_every_draft_of_the_probe_is_read_by_the_trial(tmp_path: Path) -> None:
    """The contract between discovery.raster_trial_probe and this trial: keys, formats and ways."""
    from earthx.discovery.raster_trial_probe import _drafts

    formats = ("cog", "geotiff", "tiff", "jpeg2000", "asciigrid", "img")
    probed = [_probed(f"{fmt}.example.org", "convert", fmt, 1000) for fmt in formats]
    probed.append(_probed("big.example.org", "direct", "cog", MAX_SOURCE_BYTES + 1))
    written = _drafts(probed, 10, MAX_SOURCE_BYTES)
    drafts = raster_trial.read_drafts(_write(tmp_path / "d.json", written), 12)
    assert [d["format"] for d in drafts] == [*formats, "cog"]
    assert [d["mode"] for d in drafts] == ["convert"] * 6 + ["direct"]


def test_direct_reads_never_push_a_copy_out(tmp_path: Path) -> None:
    from earthx.discovery.raster_trial_probe import MAX_DIRECT, _drafts

    probed = [_probed(f"d{n}.example.org", "direct", "cog", MAX_SOURCE_BYTES + 1) for n in range(5)]
    probed += [_probed(f"c{n}.example.org", "convert", "geotiff", None) for n in range(5)]
    written = _drafts(probed, 10, MAX_SOURCE_BYTES)
    drafts = raster_trial.read_drafts(_write(tmp_path / "d.json", written), 10 + MAX_DIRECT)
    assert [d["mode"] for d in drafts] == ["convert"] * 5 + ["direct"] * MAX_DIRECT


@pytest.mark.parametrize("count", ["0", "51", "-3"])
def test_the_number_of_files_is_bounded(count: str) -> None:
    with pytest.raises(SystemExit):
        raster_trial._parse_args(["--drafts", "d.json", "--max-files", count])


def _importer(tmp_path: Path, target: str) -> DisplayImporter:
    return DisplayImporter(
        WorkerConfig(workdir=tmp_path, terminate_grace_seconds=1.0), None, name="t",  # type: ignore[arg-type]
        context=multiprocessing.get_context("spawn"), stopping=threading.Event(), connect=lambda: None,  # type: ignore[arg-type,return-value]
        database_ok=lambda: None, target=ChildTarget("tests.earthx.jobs.convert_targets", target),
    )


def test_one_file_through_the_child_gives_numbers_and_no_address(tmp_path: Path) -> None:
    outcome = raster_trial._one(_importer(tmp_path, "succeed"), tmp_path, DRAFT)
    assert outcome["code"] == "passed" and outcome["check_reason"] == "ok"
    assert outcome["peak_mb"] == 20.0 and outcome["source_mb"] == 0.0 and outcome["copy_mb"] == 0.0
    assert set(outcome) == {"code", "check_reason", "seconds", "peak_mb", "source_mb", "copy_mb"}
    assert "example.org" not in json.dumps(outcome)
    assert [path.name for path in tmp_path.iterdir()] == ["job-seen.json"], "nothing of the file stays"
    asked = json.loads((tmp_path / "job-seen.json").read_text())
    assert (asked["mode"], asked["max_bytes"], asked["room_limited"], asked["format"], asked["source"]) == (
        "convert", 2 * 1024**3, False, "geotiff", ADDRESS), "the way of the draft, the largest file allowed"


def test_a_failed_check_and_a_failed_run_are_codes(tmp_path: Path) -> None:
    failed = raster_trial._one(_importer(tmp_path, "check_fails"), tmp_path, DRAFT)
    assert failed["code"] == "check_empty" and failed["check_reason"] == "empty"
    note = raster_trial._one(_importer(tmp_path, "note"), tmp_path, DRAFT)
    assert note["code"] == "too_large" and note["detail"] == ["head:binary"] and "check_reason" not in note
    killed = raster_trial._one(_importer(tmp_path, "killed"), tmp_path, DRAFT)
    assert killed["code"] == "memory_limit"
    assert [path.name for path in tmp_path.iterdir()] == ["job-seen.json"]


def test_a_folder_without_room_is_disk_space(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(raster_trial, "free_bytes", lambda _path: 1)
    outcome = raster_trial._one(_importer(tmp_path, "succeed"), tmp_path, DRAFT)
    assert outcome["code"] == "disk_space" and list(tmp_path.iterdir()) == []


def test_the_sums_count_what_is_there() -> None:
    files = [{"seconds": 1.5, "source_mb": 10.0, "copy_mb": 8.0}, {"seconds": 2.0}, {"code": "x", "seconds": None}]
    assert raster_trial._sums(files) == {"seconds": 3.5, "source_mb": 10.0, "copy_mb": 8.0}


def test_the_run_prints_codes_and_sums_and_writes_json(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                        capsys: pytest.CaptureFixture[str]) -> None:
    drafts = _write(tmp_path / "drafts.json", [
        _draft(), _draft(host="other.example.org", format="jpeg2000", href="https://other.example.org/x.jp2")])
    monkeypatch.setattr(raster_trial, "ChildTarget", lambda *_: ChildTarget("tests.earthx.jobs.convert_targets", "succeed"))
    target = tmp_path / "out.json"
    assert raster_trial.main(["--drafts", str(drafts), "--max-files", "2", "--json", str(target)]) == 0
    printed = capsys.readouterr().out
    document = json.loads(target.read_text())
    assert document["codes"] == {"passed": 2} and [item["host"] for item in document["files"]] == [
        "data.example.org", "other.example.org"]
    assert [(item["mode"], item["probe_mb"]) for item in document["files"]] == [("convert", 3.8), ("convert", 3.8)]
    assert set(document["sums"]) == {"seconds", "source_mb", "copy_mb"}
    assert "passed 2" in printed and "Summen" in printed
    assert "/secret/" not in printed + target.read_text() and "https://" not in printed + target.read_text()
    assert not drafts.exists()


def test_a_missing_or_broken_drafts_file_ends_the_run_without_an_address(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert raster_trial.main(["--drafts", str(tmp_path / "none.json"), "--max-files", "2"]) == 3
    broken = _write(tmp_path / "broken.json", [_draft(mode="other")])
    assert raster_trial.main(["--drafts", str(broken), "--max-files", "2"]) == 3
    printed = capsys.readouterr().out
    assert "Entwuerfe nicht lesbar" in printed and "example.org" not in printed
