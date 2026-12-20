"""The display profiles per form under ``profiles/display/`` and how they recognise a resource (adr/0039 §8.2, A2 §5)."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from earthx.catalog.display import DisplayKind
from earthx.catalog.display_profiles import (
    DISPLAY_PROFILES_DIR,
    format_token,
    read_display_profiles,
    recognise,
)
from earthx.catalog.entry_files import EntryFileError

PROFILES = read_display_profiles()


def test_the_checkout_has_the_forms_of_adr_0039_and_a14() -> None:
    assert {name: p.kind for name, p in PROFILES.items()} == {
        "map-wms": DisplayKind.MAP_WMS,
        "map-wmts": DisplayKind.MAP_WMTS,
        "map-ogcapi": DisplayKind.MAP_OGCAPI,
        "vector-file": DisplayKind.VECTOR,
        "raster-file": DisplayKind.RASTER,
        "raster-cube": DisplayKind.RASTER,
        "vector-service": DisplayKind.VECTOR,
        "table-file": DisplayKind.TABLE,
    }
    # The order of adr/0039 §8.3: map image, vector file, raster, vector service; and the amounts per run.
    assert sorted(PROFILES, key=lambda n: PROFILES[n].cost)[-1] == "vector-service"
    assert {p.per_run for p in PROFILES.values() if p.kind.is_map_image} == {2000}
    assert (PROFILES["vector-file"].per_run, PROFILES["raster-file"].per_run) == (200, 50)
    assert PROFILES["raster-cube"].per_run == 200
    assert PROFILES["table-file"].per_run == 200 and PROFILES["table-file"].max_bytes == 50 * 1024**2
    assert {p.probe_from for p in PROFILES.values()} == {"A3", "A4", "A9", "A14", "A21"}


@pytest.mark.parametrize(
    ("resource", "profile"),
    [
        ({"format": "WMS"}, "map-wms"),
        ({"format": "wms-srvc"}, "map-wms"),
        ({"format": "http://publications.europa.eu/resource/authority/file-type/WMS_SRVC/"}, "map-wms"),
        ({"format": "OGC WMTS"}, "map-wmts"),
        ({"format": "GeoJSON"}, "vector-file"),
        ({"format": "", "media_type": "application/geo+json; charset=utf-8"}, "vector-file"),
        ({"href": "https://example.org/ows?request=GetCapabilities&SERVICE=WFS"}, "vector-service"),
        ({"href": "https://example.org/wms?service=wms#top"}, "map-wms"),
        ({"href": "https://example.org/data/dem.TIF?x=1"}, "raster-file"),
        ({"format": "ECW"}, "raster-file"),
        ({"format": "NetCDF"}, "raster-cube"),
        ({"media_type": "application/x-hdf5"}, "raster-cube"),
        ({"href": "https://example.org/data/sst_2026.nc"}, "raster-cube"),
        # A ZIP named a GeoTIFF is the raster-file's (A14 §2.5: 318 of them), the format before the extension.
        ({"format": "GeoTIFF", "href": "https://example.org/dem.zip"}, "raster-file"),
        # The format decides before the address, as in the count of Anhang A.
        ({"format": "WFS", "href": "https://example.org/ows?service=WMS"}, "vector-service"),
        # The tables of A21c (plan §8.1): CSV, XLSX, PX and JSON(-stat), not XLS, ODS or SDMX (F7).
        ({"format": "CSV"}, "table-file"),
        ({"format": "PC-Axis"}, "table-file"),
        ({"media_type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}, "table-file"),
        ({"href": "https://example.org/data/table.px"}, "table-file"),
        ({"format": "JSON-stat"}, "table-file"),
        ({"format": "GeoJSON", "href": "https://example.org/a.json"}, "vector-file"),
        # A table by format or media type yields to the extension of another form (A21c): JSON and CSV label vectors
        # and rasters too, and a ZIP is none of the tables.
        ({"format": "JSON", "href": "https://example.org/a.geojson"}, "vector-file"),
        ({"media_type": "application/json", "href": "https://example.org/a.GeoJSON?x=1"}, "vector-file"),
        ({"format": "CSV", "href": "https://example.org/points.zip"}, "vector-file"),
        ({"format": "JSON", "href": "https://example.org/dem.tif"}, "raster-file"),
        ({"format": "CSV", "href": "https://example.org/table.csv"}, "table-file"),
        ({"format": "JSON", "href": "https://example.org/api/table"}, "table-file"),
        ({"format": "CSV", "href": 42}, "table-file"),
    ],
)
def test_a_resource_is_recognised_by_format_media_type_then_address(resource: dict, profile: str) -> None:
    assert recognise(resource, PROFILES).name == profile


@pytest.mark.parametrize(
    "resource",
    [{}, {"format": "XLS"}, {"format": "ODS"}, {"format": "SDMX"}, {"format": 42}, {"href": "https://example.org/report.pdf"},
     {"href": "https://example.org/service?request=GetMap"}, {"href": None, "media_type": 7}],
)
def test_other_resources_are_recognised_by_no_profile(resource: dict) -> None:
    assert recognise(resource, PROFILES) is None


def test_proprietary_formats_are_marked() -> None:
    assert PROFILES["raster-file"].proprietary == {"ECW", "MRSID", "SID"}
    assert format_token(" MrSID ") == "MRSID"


def _write(directory: Path, name: str, **changes: object) -> None:
    data = yaml.safe_load((DISPLAY_PROFILES_DIR / "map-wms.yaml").read_text(encoding="utf-8"))
    data.update(profile=name, **changes)
    data = {k: v for k, v in data.items() if v is not None}
    (directory / f"{name}.yaml").write_text(yaml.safe_dump(data), encoding="utf-8")


@pytest.mark.parametrize(
    ("changes", "match"),
    [
        ({"way": "full"}, "way is display"),
        ({"kind": "map"}, "kind is one of"),
        ({"cost": -1}, "cost is a whole number"),
        ({"per_run": True}, "per_run is a whole number"),
        ({"probe_from": "later"}, "probe_from names a task"),
        ({"recognizes": {"formats": ["wms"]}}, "formats is a list"),
        ({"recognizes": {"formats": ["WMS", "WMS"]}}, "twice"),
        ({"recognizes": {"colours": ["red"]}}, "recognizes holds some of"),
        ({"recognizes": {}}, "recognizes holds some of"),
        ({"probe": {"max_bytes": 10}}, "max_bytes is a whole number"),
        ({"probe": None}, "holds exactly"),
        ({"extra": 1}, "holds exactly"),
    ],
)
def test_a_wrong_profile_is_refused(tmp_path: Path, changes: dict, match: str) -> None:
    _write(tmp_path, "map-wms", **changes)
    with pytest.raises(EntryFileError, match=match):
        read_display_profiles(tmp_path)


def test_a_profile_is_named_like_its_file(tmp_path: Path) -> None:
    _write(tmp_path, "map-wms")
    (tmp_path / "map-wms.yaml").rename(tmp_path / "other.yaml")
    with pytest.raises(EntryFileError, match="name of the file"):
        read_display_profiles(tmp_path)


def test_a_value_recognises_one_form_only(tmp_path: Path) -> None:
    _write(tmp_path, "map-wms")
    _write(tmp_path, "map-copy")
    with pytest.raises(EntryFileError, match="stands in map-copy too|stands in map-wms too"):
        read_display_profiles(tmp_path)


def test_only_profiles_and_a_readme_lie_in_the_folder(tmp_path: Path) -> None:
    _write(tmp_path, "map-wms")
    (tmp_path / "README.md").write_text("x", encoding="utf-8")
    assert set(read_display_profiles(tmp_path)) == {"map-wms"}
    (tmp_path / "notes.txt").write_text("x", encoding="utf-8")
    with pytest.raises(EntryFileError, match="only <profile>.yaml"):
        read_display_profiles(tmp_path)


def test_a_missing_folder_is_refused(tmp_path: Path) -> None:
    with pytest.raises(EntryFileError, match="cannot be read"):
        read_display_profiles(tmp_path / "display")
