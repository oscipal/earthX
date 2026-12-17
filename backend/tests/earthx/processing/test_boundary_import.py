"""The core of a boundary import (A21a; docs/plans/anzeige/a21-statistik-auf-der-karte.md §3.1, §4.3).

The steps before the tools (hash, archive, configuration) run everywhere. The import with the real ``ogr2ogr`` and
``tippecanoe`` runs only where both are installed, as in the stage ``worker`` of the image; CI without them skips it.
The boundaries are the synthetic ones of ``tests/fixtures/display/boundaries/``; every file is written under
``tmp_path``.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import shutil
import subprocess
import zipfile
import zlib
from pathlib import Path

import pytest

from earthx.catalog.boundaries import BoundaryLevel, BoundarySource, BoundaryStand
from earthx.processing import boundary_import
from earthx.processing.boundary_import import (
    KEYS_NAME,
    LAYER,
    RESULT_NAME,
    TILES_NAME,
    BoundaryLimits,
    registry_job,
    run_boundary_import,
)
from earthx.processing.vector_import import ImportFailed
from earthx.readers.pmtiles import PMTilesReader, file_reader

FIXTURE = Path(__file__).parents[2] / "fixtures" / "display" / "boundaries" / "municipalities.geojson"
TOOLS = shutil.which("ogr2ogr") and shutil.which("ogrinfo") and shutil.which("tippecanoe")
needs_tools = pytest.mark.skipif(not TOOLS, reason="ogr2ogr and tippecanoe live in the stage `worker` (A4 F1)")
URL = "https://data.example.org/boundaries.zip"
LAND_KM2 = 201.0
SET = {"set": "de-municipality", "layer": "vg250_gem", "key_field": "ARS", "name_field": "GEN", "key_form": "ars",
       "where": {"GF": 4}, "area_km2": LAND_KM2}


def _job(workdir: Path, *, sha256: str | None = None, sets: list[dict] | None = None, member: str | None = None,
         **change: object) -> Path:
    workdir.mkdir(parents=True, exist_ok=True)
    job = {"source": URL, "sha256": sha256, "member": member, "sets": [SET] if sets is None else sets, **change}
    (workdir / "job.json").write_text(json.dumps(job), encoding="utf-8")
    return workdir


def _fetching(content: bytes):
    def fetch(url: str, target: Path, max_bytes: int) -> int:
        assert url == URL
        target.write_bytes(content)
        return len(content)

    return fetch


def _never(url: str, target: Path, max_bytes: int) -> int:
    raise AssertionError("a job that is not valid fetches nothing")


def _outcome(result: dict, set_id: str) -> dict:
    """The outcome of a set without its memory peak, which every set reports (a number, often 0 for short tools)."""
    outcome = dict(result["sets"][set_id])
    assert isinstance(outcome.pop("peak_mb"), float)
    return outcome


def _zip(tmp_path: Path, members: dict[str, bytes]) -> bytes:
    path = tmp_path / "archive.zip"
    with zipfile.ZipFile(path, "w") as zipped:
        for name, data in members.items():
            zipped.writestr(name, data)
    return path.read_bytes()


def _geopackage(tmp_path: Path, edit=None) -> bytes:
    """The fixture as a GeoPackage with the layer ``vg250_gem``; ``edit`` changes the features first."""
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    if edit is not None:
        edit(data["features"])
    source, target = tmp_path / "edited.geojson", tmp_path / "boundaries.gpkg"
    source.write_text(json.dumps(data), encoding="utf-8")
    target.unlink(missing_ok=True)
    subprocess.run(["ogr2ogr", "-f", "GPKG", str(target), str(source), "-nln", "vg250_gem"], check=True)
    return target.read_bytes()


# --- before the tools ------------------------------------------------------------------------------------------------


def test_each_set_reports_the_peak_of_its_own_tools(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A21a check of 17.12.2026: one peak for all levels told nothing about the level that needs the memory."""
    peaks = {"de-state": 40, "de-district": 120, "de-municipality": 349}

    def one_set(runner, tools, workdir, spec, limits) -> dict:
        assert runner.peak_bytes == 0
        runner.peak_bytes = peaks[spec["set"]] * 1024**2
        if spec["set"] == "de-district":
            raise boundary_import._SetFailed("area_mismatch")
        return {"outcome": "passed", "check_reason": "ok"}

    monkeypatch.setattr(boundary_import, "_one_set", one_set)
    sets = [{**SET, "set": set_id} for set_id in ("de-state", "de-municipality", "de-district")]
    beats: list[float] = []
    result = run_boundary_import(_job(tmp_path / "w", sets=sets), fetch=_fetching(boundary_import._GPKG_MAGIC + b"x"),
                                 beat=beats.append)
    assert {set_id: outcome["peak_mb"] for set_id, outcome in result["sets"].items()} == {
        "de-state": 40.0, "de-municipality": 349.0, "de-district": 120.0}
    assert result["sets"]["de-district"]["check_reason"] == "area_mismatch"
    assert result["peak_mb"] == 349.0
    # The beat carries the peak of the import so far, never less than before.
    assert beats == [0.0, 40.0, 349.0, 349.0]


def test_a_file_whose_hash_differs_from_git_is_never_read(tmp_path: Path) -> None:
    workdir = _job(tmp_path / "w", sha256="0" * 64)
    with pytest.raises(ImportFailed) as failed:
        run_boundary_import(workdir, fetch=_fetching(b"SQLite format 3\x00 not what Git names"))
    assert failed.value.code == "hash_mismatch"
    assert not (workdir / "source.bin").exists() and not (workdir / "source.gpkg").exists()


def _without(key: str) -> dict:
    return {name: value for name, value in SET.items() if name != key}


@pytest.mark.parametrize(
    ("job", "sets"),
    [
        ({"sha256": "ABC"}, None),
        ({"sha256": 7}, None),
        ({"source": "http://data.example.org/boundaries.zip"}, None),
        ({"source": None}, None),
        ({"member": "../outside.gpkg"}, None),
        ({"member": "data.shp"}, None),
        ({"member": "dir\\data.gpkg"}, None),
        ({"area_km2": LAND_KM2}, None),
        ({}, []),
        ({}, {"de-municipality": SET}),
        ({}, [SET, SET]),
        ({}, ["de-municipality"]),
        ({}, [_without("area_km2")]),
        ({}, [_without("where")]),
        ({}, [{**SET, "colour": "red"}]),
        ({}, [{**SET, "area_km2": 0}]),
        ({}, [{**SET, "area_km2": True}]),
        ({}, [{**SET, "area_km2": "201"}]),
        ({}, [{**SET, "area_km2": float("nan")}]),
        ({}, [{**SET, "area_km2": float("inf")}]),
        ({}, [{**SET, "layer": 'vg250_gem" ; DROP TABLE x; --'}]),
        ({}, [{**SET, "key_field": "ARS || GEN"}]),
        ({}, [{**SET, "name_field": None}]),
        ({}, [{**SET, "where": {"GF": "4' OR '1'='1"}}]),
        ({}, [{**SET, "where": {"GF": True}}]),
        ({}, [{**SET, "where": {"G F": 4}}]),
        ({}, [{**SET, "where": [4]}]),
        ({}, [{**SET, "set": "../outside"}]),
        ({}, [{**SET, "key_form": "plz"}]),
    ],
)
def test_a_job_that_is_not_valid_ends_before_the_fetch(tmp_path: Path, job: dict, sets: object) -> None:
    """The loader refuses these already; the core checks all of ``job.json`` again before it fetches anything, since
    parts of it become SQL, paths and the check of a set."""
    with pytest.raises(ImportFailed) as failed:
        run_boundary_import(_job(tmp_path / "w", sets=sets, **job), fetch=_never)
    assert failed.value.code == "config_invalid"


@pytest.mark.parametrize("content", ["", "[", "[]", '{"source": 1}'])
def test_a_job_file_that_is_no_job_ends_before_the_fetch(tmp_path: Path, content: str) -> None:
    workdir = tmp_path / "w"
    workdir.mkdir()
    (workdir / "job.json").write_text(content, encoding="utf-8")
    with pytest.raises(ImportFailed) as failed:
        run_boundary_import(workdir, fetch=_never)
    assert failed.value.code == "config_invalid"


@pytest.mark.parametrize(
    ("content", "code"),
    [
        (b"<!doctype html><html><body>Download</body></html>", "format_unknown"),
        (b"", "format_unknown"),
        (b"PK\x03\x04 broken", "zip_invalid"),
    ],
)
def test_what_is_no_geopackage_ends_the_import(tmp_path: Path, content: bytes, code: str) -> None:
    with pytest.raises(ImportFailed) as failed:
        run_boundary_import(_job(tmp_path / "w"), fetch=_fetching(content))
    assert failed.value.code == code


@pytest.mark.parametrize(
    ("members", "member", "code"),
    [
        ({"readme.pdf": b"%PDF"}, None, "zip_none"),
        ({"a/one.gpkg": b"x", "b/two.gpkg": b"y"}, None, "zip_many"),
        ({"a/one.gpkg": b"x", "b/two.gpkg": b"y"}, "three.gpkg", "zip_none"),
        ({"../outside.gpkg": b"x"}, None, "zip_unsafe"),
        ({"data.gpkg": b"not a geopackage"}, None, "format_unknown"),
    ],
)
def test_a_zip_gives_exactly_one_geopackage(tmp_path: Path, members: dict, member: str | None, code: str) -> None:
    content = _zip(tmp_path, members)
    with pytest.raises(ImportFailed) as failed:
        run_boundary_import(_job(tmp_path / "w", member=member), fetch=_fetching(content))
    assert failed.value.code == code


def test_a_member_too_large_for_the_limit_is_cut_off(tmp_path: Path) -> None:
    content = _zip(tmp_path, {"data.gpkg": b"SQLite format 3\x00" + b"\x00" * 4096})
    with pytest.raises(ImportFailed) as failed:
        run_boundary_import(_job(tmp_path / "w"), fetch=_fetching(content), limits=BoundaryLimits(max_unpacked_bytes=1024))
    assert failed.value.code == "zip_too_large"


# --- with the tools --------------------------------------------------------------------------------------------------


def _tile_bytes(path: Path) -> list[bytes]:
    reader = PMTilesReader(file_reader(path))
    return [zlib.decompress(reader.read(offset, length), wbits=31) for _, _, offset, length in reader.tiles()]


@needs_tools
def test_the_fixture_gives_three_areas_with_their_keys_and_one_layer_of_tiles(tmp_path: Path) -> None:
    content = _zip(tmp_path, {"vg250/DE_VG250.gpkg": _geopackage(tmp_path), "vg250/readme.txt": b"x"})
    workdir = _job(tmp_path / "w")
    result = run_boundary_import(workdir, fetch=_fetching(content))

    assert result["sha256"] == hashlib.sha256(content).hexdigest() and result["pinned"] is True
    outcome = result["sets"]["de-municipality"]
    assert outcome["outcome"] == "passed" and outcome["check_reason"] == "ok"
    # The water part (GF 2) stays out; the exclave of Beta is a part of Beta, not an area of its own.
    assert (outcome["areas"], outcome["parts"]) == (3, 4)
    assert outcome["area_km2"] == pytest.approx(LAND_KM2, rel=0.001)
    assert outcome["min_zoom"] == 0 and outcome["max_zoom"] == 11 and outcome["tiles"] >= 12
    keys = json.loads((workdir / "de-municipality" / KEYS_NAME).read_text(encoding="utf-8"))
    assert [(entry["key"], entry["name"]) for entry in keys] == [
        ("099990000001", "Alpha"), ("099990000002", "Beta"), ("099990000003", "Gamma")]
    areas = {entry["name"]: entry["area_km2"] for entry in keys}
    # Alpha without its hole, Beta with its exclave: areas of the source in EPSG:3035 within 0.5 %.
    assert areas["Alpha"] == pytest.approx(96.0, rel=0.005)
    assert areas["Beta"] == pytest.approx(101.0, rel=0.005)
    assert areas["Gamma"] == pytest.approx(4.0, rel=0.005)
    beta = next(entry for entry in keys if entry["name"] == "Beta")
    west, south, east, north = beta["bbox"]
    assert west < beta["label"][0] < east and south < beta["label"][1] < north
    # The label of Alpha lies in Alpha, not in the hole Gamma fills.
    alpha, gamma = (next(entry for entry in keys if entry["name"] == name) for name in ("Alpha", "Gamma"))
    gw, gs, ge, gn = gamma["bbox"]
    assert not (gw <= alpha["label"][0] <= ge and gs <= alpha["label"][1] <= gn)

    tiles = _tile_bytes(workdir / "de-municipality" / TILES_NAME)
    assert len(tiles) == outcome["tiles"]
    assert all(LAYER.encode() in tile and b"key" in tile and b"name" in tile for tile in tiles)
    # Only key and name go into the tiles: neither the raw key nor another field of the source.
    assert not any(b"raw" in tile or b"GF" in tile or b"ARS" in tile for tile in tiles)
    assert json.loads((workdir / RESULT_NAME).read_text()) == result
    assert not (workdir / "source.gpkg").exists() and not (workdir / "de-municipality" / "parts.fgb").exists()


@needs_tools
def test_the_hash_in_git_lets_the_same_file_through(tmp_path: Path) -> None:
    content = _geopackage(tmp_path)
    workdir = _job(tmp_path / "w", sha256=hashlib.sha256(content).hexdigest())
    result = run_boundary_import(workdir, fetch=_fetching(content))
    assert result["pinned"] is False and result["sets"]["de-municipality"]["outcome"] == "passed"


@needs_tools
def test_one_failed_set_leaves_the_others(tmp_path: Path) -> None:
    content = _geopackage(tmp_path)
    sets = [{**SET, "set": "de-district", "layer": "vg250_krs"}, SET]
    result = run_boundary_import(_job(tmp_path / "w", sets=sets), fetch=_fetching(content))
    assert _outcome(result, "de-district") == {"outcome": "failed", "check_reason": "layer_missing"}
    assert result["sets"]["de-municipality"]["outcome"] == "passed"


def _set_key(index: int, value: object):
    def edit(features: list[dict]) -> None:
        features[index]["properties"]["ARS"] = value

    return edit


def _set_name(index: int, value: str):
    def edit(features: list[dict]) -> None:
        features[index]["properties"]["GEN"] = value

    return edit


def _geometry(index: int, value: dict | None):
    def edit(features: list[dict]) -> None:
        features[index]["geometry"] = value

    return edit


@pytest.mark.parametrize(
    ("edit", "area_km2", "reason"),
    [
        (_set_key(0, "9999"), LAND_KM2, "key_invalid"),
        (_set_key(0, "0999900000x1"), LAND_KM2, "key_invalid"),
        (_set_key(0, ""), LAND_KM2, "key_invalid"),
        (_set_name(2, "Beta-Exklave"), LAND_KM2, "key_conflict"),
        (_geometry(1, None), LAND_KM2, "geometry_invalid"),
        (_geometry(2, {"type": "MultiPolygon", "coordinates": []}), LAND_KM2, "geometry_invalid"),
        (None, LAND_KM2 * 1.05, "area_mismatch"),
        (None, LAND_KM2 * 0.95, "area_mismatch"),
    ],
)
@needs_tools
def test_a_set_that_breaks_a_rule_of_the_plan_fails_with_its_code(tmp_path: Path, edit, area_km2: float,
                                                                   reason: str) -> None:
    content = _geopackage(tmp_path, edit)
    result = run_boundary_import(_job(tmp_path / "w", sets=[{**SET, "area_km2": area_km2}]), fetch=_fetching(content))
    assert result["sets"]["de-municipality"]["outcome"] == "failed"
    assert result["sets"]["de-municipality"]["check_reason"] == reason


@pytest.mark.parametrize(
    "change",
    [{"key_field": "AGS"}, {"name_field": "BEZ"}, {"where": {"GF": 4, "EWZ": 1}}, {"key_field": "GEOM_FIELD_X"}],
)
@needs_tools
def test_a_field_the_layer_does_not_have_fails_the_set(tmp_path: Path, change: dict) -> None:
    """SQLite would read a quoted name it does not know as a text, so the fields are checked against the layer first."""
    content = _geopackage(tmp_path)
    result = run_boundary_import(_job(tmp_path / "w", sets=[{**SET, **change}]), fetch=_fetching(content))
    assert _outcome(result, "de-municipality") == {"outcome": "failed", "check_reason": "field_missing"}


@needs_tools
def test_the_fid_column_counts_as_a_field_of_the_layer(tmp_path: Path) -> None:
    """The check of the fields does not refuse the FID column; here it gives keys of another form."""
    content = _geopackage(tmp_path)
    result = run_boundary_import(_job(tmp_path / "w", sets=[{**SET, "key_field": "fid"}]), fetch=_fetching(content))
    assert _outcome(result, "de-municipality") == {"outcome": "failed", "check_reason": "key_invalid"}


@needs_tools
def test_a_field_named_in_other_case_is_the_same_field(tmp_path: Path) -> None:
    content = _geopackage(tmp_path)
    sets = [{**SET, "key_field": "ars", "name_field": "gen", "where": {"gf": 4}}]
    result = run_boundary_import(_job(tmp_path / "w", sets=sets), fetch=_fetching(content))
    assert result["sets"]["de-municipality"]["outcome"] == "passed"


@needs_tools
def test_a_filter_that_takes_nothing_fails_the_set(tmp_path: Path) -> None:
    content = _geopackage(tmp_path)
    sets = [{**SET, "where": {"GF": 9}}]
    result = run_boundary_import(_job(tmp_path / "w", sets=sets), fetch=_fetching(content))
    assert _outcome(result, "de-municipality") == {"outcome": "failed", "check_reason": "no_features"}


@needs_tools
def test_more_areas_than_the_limit_fail_the_set(tmp_path: Path) -> None:
    content = _geopackage(tmp_path)
    result = run_boundary_import(_job(tmp_path / "w"), fetch=_fetching(content), limits=BoundaryLimits(max_areas=3))
    assert _outcome(result, "de-municipality") == {"outcome": "failed", "check_reason": "too_many"}


@needs_tools
def test_a_swiss_number_becomes_its_key(tmp_path: Path) -> None:
    def swiss(features: list[dict]) -> None:
        for feature, number in zip(features, (261, 1, 1, 6621, 6621), strict=True):
            feature["properties"]["BFS_NUMMER"] = number

    content = _geopackage(tmp_path, swiss)
    sets = [{**SET, "set": "ch-municipality", "key_field": "BFS_NUMMER", "key_form": "bfs"}]
    workdir = _job(tmp_path / "w", sets=sets)
    result = run_boundary_import(workdir, fetch=_fetching(content))
    assert result["sets"]["ch-municipality"]["outcome"] == "passed"
    keys = json.loads((workdir / "ch-municipality" / KEYS_NAME).read_text(encoding="utf-8"))
    assert [entry["key"] for entry in keys] == ["CH-1", "CH-261", "CH-6621"]


_LEVEL = BoundaryLevel("district", "vg250_krs", "ARS", "GEN", {"GF": 4}, 201.0)
_SOURCE = BoundarySource("de-vg250", "DE", "BKG VG250", "dl-de-by-2.0", "© BKG ({year})", (_LEVEL,),
                         (BoundaryStand("1950-12-31", "https://Data.Example.org/vg250.zip", "a" * 64, "x.gpkg"),))


def test_the_job_of_a_stand_of_the_registry_is_that_of_the_build() -> None:
    job, host = registry_job("de-vg250", "1950-12-31", [_SOURCE])
    assert host == "data.example.org"
    assert job == {"source": "https://Data.Example.org/vg250.zip", "sha256": "a" * 64, "member": "x.gpkg",
                   "sets": [{"set": "de-district", "layer": "vg250_krs", "key_field": "ARS", "name_field": "GEN",
                             "key_form": "ars", "where": {"GF": 4}, "area_km2": 201.0}]}
    shipped, _ = registry_job("de-vg250", "2025-12-31")
    assert len(shipped["sets"]) == 3


def test_each_level_carries_its_own_area() -> None:
    source = dataclasses.replace(_SOURCE, levels=(_LEVEL, BoundaryLevel("state", "vg250_lan", "ARS", "GEN", {}, 300.0)))
    job, _ = registry_job("de-vg250", "1950-12-31", [source])
    assert [spec["area_km2"] for spec in job["sets"]] == [201.0, 300.0]


@pytest.mark.parametrize(("source_id", "stand"), [("de-vg250", "1951-12-31"), ("ch-swissboundaries3d", "1950-12-31")])
def test_a_stand_the_registry_does_not_name_is_refused(source_id: str, stand: str) -> None:
    with pytest.raises(KeyError):
        registry_job(source_id, stand, [_SOURCE])

