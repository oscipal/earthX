"""The trial of the raster job for Otto's machine (A14a): bounded, writes nothing, names no address."""

from __future__ import annotations

import json
import multiprocessing
import threading
from pathlib import Path

import psycopg
import pytest

from earthx.catalog.display_profiles import format_token, read_display_profiles
from earthx.jobs import raster_trial
from earthx.jobs.config import WorkerConfig
from earthx.jobs.display_import import DisplayImporter
from earthx.jobs.entry import ChildTarget
from tests.integration.listed_rows import insert_row

ADDRESS = "https://data.example.org/secret/path.tif"


def _entry(db: psycopg.Connection, dataset_id: str, resources: list[dict], state: str = "published") -> None:
    insert_row(db, dataset_id, state=state)
    db.execute(
        "UPDATE public.earthx_listed_entry SET content = content || jsonb_build_object('earthx:distributions', %s::jsonb)"
        " WHERE dataset_id = %s", (json.dumps(resources), dataset_id))


@pytest.fixture
def entries(db: psycopg.Connection):
    db.execute("DELETE FROM public.earthx_listed_entry")
    _entry(db, "a", [{"format": "GeoTIFF", "href": "https://one.example.org/a.tif"}])
    _entry(db, "b", [{"format": "image/tiff; application=geotiff", "href": "https://one.example.org/b.tif"},
                     {"format": "TIFF", "href": "https://one.example.org/b2.tif"}])
    _entry(db, "c", [{"format": "JPEG 2000", "href": "https://two.example.org/c.jp2"}])
    _entry(db, "d", [{"format": "Esri ASCII Grid", "href": "https://three.example.org/d.asc"}])
    _entry(db, "e", [{"format": "WMS", "href": "https://four.example.org/wms"}])
    _entry(db, "f", [{"format": "GeoTIFF", "href": "http://five.example.org/f.tif"}])
    _entry(db, "g", [{"format": "COG", "href": "https://six.example.org/g.tif"}], state="link_hidden")
    _entry(db, "h", [{"format": "GeoJSON", "href": "https://seven.example.org/h.geojson"}])
    _entry(db, "i", [{"format": "GeoTIFF", "href": "https://user:secret@eight.example.org/i.tif"}])
    yield
    db.execute("DELETE FROM public.earthx_listed_entry")


def test_the_formats_are_those_of_the_profile() -> None:
    profile = read_display_profiles()["raster-file"]
    assert frozenset(raster_trial.FORMATS) == profile.formats
    assert all(format_token(name) == name for name in raster_trial.FORMATS)


def test_one_published_https_raster_file_per_host_at_most_the_limit(db: psycopg.Connection, entries: None) -> None:
    picked = raster_trial.pick_sources(db, 10, "a14")
    assert sorted(host for host, _, _ in picked) == ["one.example.org", "three.example.org", "two.example.org"]
    assert {fmt for _, fmt, _ in picked} <= set(raster_trial.FORMATS)
    assert len(raster_trial.pick_sources(db, 1, "a14")) == 1
    assert raster_trial.pick_sources(db, 10, "a14") == picked, "the same seed picks the same files"


@pytest.mark.parametrize("count", ["0", "51", "-3"])
def test_the_number_of_files_is_bounded(count: str) -> None:
    with pytest.raises(SystemExit):
        raster_trial._parse_args(["--max-files", count])


def _importer(tmp_path: Path, target: str) -> DisplayImporter:
    return DisplayImporter(
        WorkerConfig(workdir=tmp_path, terminate_grace_seconds=1.0), None, name="t",  # type: ignore[arg-type]
        context=multiprocessing.get_context("spawn"), stopping=threading.Event(), connect=lambda: None,  # type: ignore[arg-type,return-value]
        database_ok=lambda: None, target=ChildTarget("tests.earthx.jobs.convert_targets", target),
    )


def test_one_file_through_the_child_gives_numbers_and_no_address(tmp_path: Path) -> None:
    outcome = raster_trial._one(_importer(tmp_path, "succeed"), tmp_path, "data.example.org", "GEOTIFF", ADDRESS)
    assert outcome["code"] == "passed" and outcome["check_reason"] == "ok"
    assert outcome["peak_mb"] == 20.0 and outcome["source_mb"] == 0.0 and outcome["copy_mb"] == 0.0
    assert set(outcome) == {"code", "check_reason", "seconds", "peak_mb", "source_mb", "copy_mb"}
    assert "example.org" not in json.dumps(outcome)
    assert [path.name for path in tmp_path.iterdir()] == ["job-seen.json"], "nothing of the file stays"
    asked = json.loads((tmp_path / "job-seen.json").read_text())
    assert (asked["mode"], asked["max_bytes"], asked["room_limited"], asked["format"], asked["source"]) == (
        "convert", 2 * 1024**3, False, "geotiff", ADDRESS), "the way that costs most, the largest file allowed"


def test_a_failed_check_and_a_failed_run_are_codes(tmp_path: Path) -> None:
    failed = raster_trial._one(_importer(tmp_path, "check_fails"), tmp_path, "data.example.org", "TIF", ADDRESS)
    assert failed["code"] == "check_empty" and failed["check_reason"] == "empty"
    note = raster_trial._one(_importer(tmp_path, "note"), tmp_path, "data.example.org", "TIF", ADDRESS)
    assert note["code"] == "too_large" and note["detail"] == ["head:binary"] and "check_reason" not in note
    killed = raster_trial._one(_importer(tmp_path, "killed"), tmp_path, "data.example.org", "TIF", ADDRESS)
    assert killed["code"] == "memory_limit"
    assert [path.name for path in tmp_path.iterdir()] == ["job-seen.json"]


def test_a_folder_without_room_is_disk_space(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(raster_trial, "free_bytes", lambda _path: 1)
    outcome = raster_trial._one(_importer(tmp_path, "succeed"), tmp_path, "data.example.org", "TIF", ADDRESS)
    assert outcome["code"] == "disk_space" and list(tmp_path.iterdir()) == []


def test_the_sums_count_what_is_there() -> None:
    files = [{"seconds": 1.5, "source_mb": 10.0, "copy_mb": 8.0}, {"seconds": 2.0}, {"code": "x", "seconds": None}]
    assert raster_trial._sums(files) == {"seconds": 3.5, "source_mb": 10.0, "copy_mb": 8.0}


def test_the_run_prints_codes_and_sums_and_writes_json(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                        capsys: pytest.CaptureFixture[str], db: psycopg.Connection) -> None:
    modes: list[str] = []

    def pick(conn: psycopg.Connection, count: int, seed: str) -> list[tuple[str, str, str]]:
        modes.append(conn.execute("SHOW default_transaction_read_only").fetchone()[0])
        return [("data.example.org", "GEOTIFF", ADDRESS), ("other.example.org", "JP2", "https://other.example.org/x.jp2")]

    monkeypatch.setattr(raster_trial, "pick_sources", pick)
    monkeypatch.setattr(raster_trial, "ChildTarget", lambda *_: ChildTarget("tests.earthx.jobs.convert_targets", "succeed"))
    target = tmp_path / "out.json"
    assert raster_trial.main(["--max-files", "2", "--json", str(target)]) == 0
    assert modes == ["on"], "the trial only reads from Postgres"
    printed = capsys.readouterr().out
    document = json.loads(target.read_text())
    assert document["codes"] == {"passed": 2} and [item["host"] for item in document["files"]] == [
        "data.example.org", "other.example.org"]
    assert set(document["sums"]) == {"seconds", "source_mb", "copy_mb"}
    assert "passed 2" in printed and "Summen" in printed
    assert "/secret/" not in printed + target.read_text() and "https://" not in printed + target.read_text()
