"""The core of a vector import (adr/0039 §5.2–§5.5, §8.4; A4 plan §3.2).

The steps around the tools run everywhere. The import with the real ``ogr2ogr`` and ``tippecanoe`` runs only where both
are installed, as in the stage ``worker`` of the image (A4 F1); CI without them skips it. Every file is synthetic, written
by the test under ``tmp_path``.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from earthx.jobs import display_imports
from earthx.processing import vector_import
from earthx.processing.vector_import import (
    DATA_NAME,
    RESULT_NAME,
    STYLE_NAME,
    TILES_NAME,
    ImportFailed,
    ImportLimits,
    Tools,
    run_import,
)
from earthx.processing.vector_style import validate_style

TOOLS = shutil.which("ogr2ogr") and shutil.which("ogrinfo") and shutil.which("tippecanoe")
needs_tools = pytest.mark.skipif(not TOOLS, reason="ogr2ogr and tippecanoe live in the stage `worker` (A4 F1)")


def _polygon(x: float, y: float, size: float = 0.01) -> dict:
    return {"type": "Polygon", "coordinates": [[[x, y], [x + size, y], [x + size, y + size], [x, y + size], [x, y]]]}


def _collection(features: list[dict]) -> dict:
    return {"type": "FeatureCollection", "features": features}


def _fields(count: int = 60) -> list[dict]:
    return [
        {"type": "Feature", "geometry": _polygon(8 + (i % 10) * 0.05, 49 + (i // 10) * 0.05),
         "properties": {"art": ("Wald", "Wiese", "See")[i % 3], "n": i}}
        for i in range(count)
    ]


def _job(workdir: Path) -> Path:
    workdir.mkdir(parents=True, exist_ok=True)
    (workdir / "job.json").write_text(json.dumps({"dataset_id": "entry-a", "source": "https://data.example.org/x"}))
    return workdir


def _fetching(content: bytes):
    def fetch(url: str, target: Path, max_bytes: int) -> int:
        assert url == "https://data.example.org/x" and max_bytes == ImportLimits().max_source_bytes
        target.write_bytes(content)
        return len(content)

    return fetch


def _zip(path: Path, members: dict[str, bytes]) -> bytes:
    with zipfile.ZipFile(path, "w") as archive:
        for name, data in members.items():
            archive.writestr(name, data)
    return path.read_bytes()


# --- the source file -------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("head", "extension"),
    [
        (b"PK\x03\x04rest", ".zip"),
        (b"SQLite format 3\x00rest", ".gpkg"),
        (b"fgb\x03\x00", ".fgb"),
        (b"PAR1", ".parquet"),
        (b'\xef\xbb\xbf  {"type": "FeatureCollection"}', ".geojson"),
        (b'<?xml version="1.0"?><kml xmlns="http://www.opengis.net/kml/2.2">', ".kml"),
        (b'<?xml version="1.0"?><wfs:FeatureCollection xmlns:gml="http://www.opengis.net/gml">', ".gml"),
    ],
)
def test_the_content_names_the_format_not_the_address(tmp_path: Path, head: bytes, extension: str) -> None:
    path = tmp_path / "source.bin"
    path.write_bytes(head)
    assert vector_import._sniff(path) == extension


@pytest.mark.parametrize(
    ("head", "content_type", "kind"),
    [(b"%PDF-1.7", "application/pdf", "pdf"), (b"", None, "empty"), (b"\x00\x01\xff", "application/octet-stream", "binary"),
     (b"\x00\x00\x27\x0a\x00\x00", "application/x-esri-shape", "shp"), (b"name;value\n1;2\n", "text/csv", "text")],
)
def test_an_unknown_content_stays_listed_with_its_media_type_and_kind(
    tmp_path: Path, head: bytes, content_type: str | None, kind: str
) -> None:
    path = tmp_path / "source.bin"
    path.write_bytes(head)
    with pytest.raises(ImportFailed, match="format_unknown") as caught:
        vector_import._sniff(path, content_type)
    assert caught.value.detail == (f"ctype:{content_type or 'none'}", f"head:{kind}")


@pytest.mark.parametrize(
    ("head", "content_type"),
    [(b"<!DOCTYPE html><html><head>", "text/html; charset=utf-8"), (b"\n  <html lang='de'>", None),
     (b"{\"type\": \"x\"}", "text/html")],
)
def test_a_page_instead_of_a_file_is_a_landing_page(tmp_path: Path, head: bytes, content_type: str | None) -> None:
    """Otto, 01.12.2026: a page where a file was promised is `landing_page`, not `format_unknown`."""
    path = tmp_path / "source.bin"
    path.write_bytes(head)
    with pytest.raises(ImportFailed, match="landing_page") as caught:
        vector_import._sniff(path, content_type)
    assert caught.value.detail[0].startswith("ctype:")


def test_a_detail_never_carries_an_address(tmp_path: Path) -> None:
    path = tmp_path / "source.bin"
    path.write_bytes(b"\x00")
    with pytest.raises(ImportFailed) as caught:
        vector_import._sniff(path, "application/x-https://evil.example.org/path?x=1")
    assert all(":" not in item.split(":", 1)[1] for item in caught.value.detail)


@pytest.mark.parametrize("name", ["/etc/passwd.shp", "../up.shp", "a/../../up.shp", "C:/x.shp", "\\abs.shp"])
def test_a_member_with_a_path_outside_is_refused(name: str) -> None:
    with pytest.raises(ImportFailed, match="zip_unsafe"):
        vector_import._member_parts(name)


@pytest.mark.parametrize("name", ["folder/", "__MACOSX/a.shp", "data/._a.shp"])
def test_folders_and_sidecars_are_no_members(name: str) -> None:
    assert vector_import._member_parts(name) is None


def test_the_one_dataset_of_a_zip_is_extracted_under_a_name_of_ours(tmp_path: Path) -> None:
    content = _zip(tmp_path / "a.zip", {
        "Daten/Straßen.SHP": b"shp", "Daten/Straßen.shx": b"shx", "Daten/Straßen.dbf": b"dbf",
        "Daten/Straßen.prj": b"prj", "readme.pdf": b"%PDF", "metadata.xml": b"<x/>",
    })
    (tmp_path / "in.zip").write_bytes(content)
    main = vector_import._unpack(tmp_path / "in.zip", tmp_path / "out", ImportLimits())
    assert main == tmp_path / "out" / "dataset.shp"
    assert sorted(p.name for p in (tmp_path / "out").iterdir()) == [
        "dataset.dbf", "dataset.prj", "dataset.shp", "dataset.shx"
    ]


@pytest.mark.parametrize(
    ("members", "code"),
    [
        ({"readme.txt": b"x", "meta.xml": b"<x/>"}, "zip_none"),
        ({"a.gdb/x.gdbtable": b"x", "b.shp": b"x"}, "zip_many"),
        ({"a.geojson": b"{}", "b.gpkg": b"x"}, "zip_many"),
        ({"a.shp": b"x", "b.shp": b"x"}, "zip_many"),
        ({"a.shp": b"x", "a.dbf": b"x"}, "zip_shapefile_incomplete"),
        ({"../a.geojson": b"{}"}, "zip_unsafe"),
    ],
)
def test_a_zip_without_exactly_one_safe_dataset_stays_listed(tmp_path: Path, members: dict, code: str) -> None:
    _zip(tmp_path / "in.zip", members)
    with pytest.raises(ImportFailed, match=code):
        vector_import._unpack(tmp_path / "in.zip", tmp_path / "out", ImportLimits())


def test_a_zip_is_read_with_a_running_total_not_its_declared_sizes(tmp_path: Path) -> None:
    _zip(tmp_path / "in.zip", {"a.geojson": b"x" * 5000})
    with pytest.raises(ImportFailed, match="zip_too_large"):
        vector_import._unpack(tmp_path / "in.zip", tmp_path / "out", ImportLimits(max_unpacked_bytes=1000))


def _encrypted(path: Path) -> None:
    """Set the flag 'encrypted' of every member in the central directory, as a ZIP with a password has it."""
    data = bytearray(path.read_bytes())
    at = data.find(b"PK\x01\x02")
    while at >= 0:
        data[at + 8] |= 1
        at = data.find(b"PK\x01\x02", at + 4)
    path.write_bytes(bytes(data))


def test_an_encrypted_or_corrupt_member_is_an_invalid_zip_not_a_crash(tmp_path: Path) -> None:
    _zip(tmp_path / "in.zip", {"a.geojson": b"{}"})
    _encrypted(tmp_path / "in.zip")
    with pytest.raises(ImportFailed, match="zip_invalid"):
        vector_import._unpack(tmp_path / "in.zip", tmp_path / "out", ImportLimits())
    with zipfile.ZipFile(tmp_path / "deflated.zip", "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("a.geojson", b"{" + b"x" * 5000 + b"}")
    data = bytearray((tmp_path / "deflated.zip").read_bytes())
    data[40:60] = b"\xff" * 20  # inside the compressed stream of the only member
    (tmp_path / "deflated.zip").write_bytes(bytes(data))
    with pytest.raises(ImportFailed, match="zip_invalid"):
        vector_import._unpack(tmp_path / "deflated.zip", tmp_path / "out2", ImportLimits())


def test_the_number_of_members_is_read_before_the_central_directory(tmp_path: Path) -> None:
    _zip(tmp_path / "in.zip", {f"f{i}.txt": b"" for i in range(7)})
    assert vector_import._zip_entries(tmp_path / "in.zip") == 7
    (tmp_path / "no.zip").write_bytes(b"PK\x03\x04 no end")
    with pytest.raises(ImportFailed, match="zip_invalid"):
        vector_import._zip_entries(tmp_path / "no.zip")


def test_a_zip_without_a_dataset_names_its_extensions(tmp_path: Path) -> None:
    """Otto, 01.12.2026: which extensions a `zip_none` holds, most frequent first, with `dir:yes` for folders."""
    _zip(tmp_path / "in.zip", {"a/model.ili": b"", "a/data.xtf": b"", "a/more.xtf": b"", "readme": b"",
                               "Weird.Name.TOOLONGEXTENSION": b""})
    with pytest.raises(ImportFailed, match="zip_none") as caught:
        vector_import._unpack(tmp_path / "in.zip", tmp_path / "out", ImportLimits())
    assert caught.value.detail == ("ext:.xtf", "ext:.ili", "ext:.other", "ext:none", "dir:yes")


def test_a_json_that_is_geojson_counts_and_one_that_is_not_does_not(tmp_path: Path) -> None:
    feature = json.dumps(_collection(_fields(2))).encode()
    _zip(tmp_path / "in.zip", {"daten/strassen.json": feature, "daten/metadata.json": b'{"title": "x"}'})
    main = vector_import._unpack(tmp_path / "in.zip", tmp_path / "out", ImportLimits())
    assert main.name == "dataset.geojson" and main.read_bytes() == feature


def test_a_zip_that_holds_one_zip_is_opened_once_more(tmp_path: Path) -> None:
    inner = _zip(tmp_path / "inner.zip", {"x.geojson": b"{}"})
    _zip(tmp_path / "outer.zip", {"inner.zip": inner, "LIESMICH.txt": b"x"})
    main = vector_import._unpack(tmp_path / "outer.zip", tmp_path / "w" / "out", ImportLimits())
    assert main.name == "dataset.geojson"
    _zip(tmp_path / "deeper.zip", {"outer.zip": (tmp_path / "outer.zip").read_bytes()})
    with pytest.raises(ImportFailed, match="zip_none"):
        vector_import._unpack(tmp_path / "deeper.zip", tmp_path / "w2" / "out", ImportLimits())


def test_a_filegdb_is_its_flat_folder_and_nothing_else(tmp_path: Path) -> None:
    _zip(tmp_path / "in.zip", {"x/Daten.gdb/a00000001.gdbtable": b"t", "x/Daten.gdb/gdb": b"g",
                               "x/Daten.gdb/sub/other": b"o", "x/readme.pdf": b"%PDF"})
    main = vector_import._unpack(tmp_path / "in.zip", tmp_path / "out", ImportLimits())
    assert main == tmp_path / "out" / "dataset.gdb"
    assert sorted(p.name for p in main.iterdir()) == ["a00000001.gdbtable", "gdb"]


def test_too_many_members_and_a_broken_zip_stay_listed(tmp_path: Path) -> None:
    _zip(tmp_path / "in.zip", {f"f{i}.txt": b"" for i in range(5)})
    with pytest.raises(ImportFailed, match="zip_too_large"):
        vector_import._unpack(tmp_path / "in.zip", tmp_path / "out", ImportLimits(max_zip_members=4))
    (tmp_path / "bad.zip").write_bytes(b"PK\x03\x04 not really")
    with pytest.raises(ImportFailed, match="zip_invalid"):
        vector_import._unpack(tmp_path / "bad.zip", tmp_path / "out", ImportLimits())


# --- the tools -------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("geometry_type", "family"),
    [("Point", "point"), ("Multi Point", "point"), ("MultiPolygon Z", "polygon"), ("LineString25D", "line"),
     ("Multi Polygon", "polygon"), ("Polygon Z", "polygon"), ("Unknown (any)", None), ("Geometry Collection", None)],
)
def test_the_family_of_a_geometry_type(geometry_type: str, family: str | None) -> None:
    if family is None:
        with pytest.raises(ImportFailed, match="geometry_mixed"):
            vector_import._family(geometry_type)
    else:
        assert vector_import._family(geometry_type) == family


def test_a_tool_gets_no_secret_of_the_worker_and_no_way_out(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for name, value in {"HTTPS_PROXY": "http://proxy.example.org:3128", "NO_PROXY": "data.example.org",
                        "PGPASSWORD": "secret", "PGHOST": "postgres", "S3_SECRET_KEY_FILE": "/run/secrets/x",
                        "EARTHX_USER_AGENT": "x", "HOME": "/root"}.items():
        monkeypatch.setenv(name, value)
    env = vector_import._tool_environment(tmp_path)
    for name in ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY"):
        assert env[name] == "http://127.0.0.1:9"
    assert env["GDAL_HTTP_PROXY"] == "127.0.0.1:9" and "NO_PROXY" not in env
    assert not [name for name in env if name.startswith(("PG", "S3_", "EARTHX_"))]
    assert env["HOME"] == env["TMPDIR"] == str(tmp_path)
    assert {"VRT", "OGR_VRT", "PostgreSQL", "MySQL", "ODBC", "WFS", "OAPIF"} <= set(env["GDAL_SKIP"].split())


@pytest.mark.parametrize(
    ("text", "code"),
    [("ERROR 1: Failed to create coordinate transformation", "crs_unknown"),
     ("ERROR 4: `x' not recognized as a supported file format.", "format_error"),
     ("Segmentation fault", "tool_failed")],
)
def test_the_class_of_a_failed_tool_from_its_message(text: str, code: str) -> None:
    assert vector_import._tool_failure(text) == code


def _runner(tmp_path: Path, **limits: object) -> vector_import._Runner:
    import time

    beats: list[float] = []
    return vector_import._Runner(ImportLimits(**limits), time.monotonic() + float(limits.get("seconds", 30)), beats.append)


@pytest.mark.skipif(not Path("/proc/self/status").exists(), reason="the memory of a tool is read from /proc")
def test_a_tool_over_its_memory_is_ended_with_a_code(tmp_path: Path) -> None:
    runner = _runner(tmp_path, memory_bytes=50 * 1024**2)
    hog = "import time; b = bytearray(200 * 1024 * 1024); b[::4096] = b'x' * len(b[::4096]); time.sleep(30)"
    with pytest.raises(ImportFailed, match="memory_limit"):
        runner.run([sys.executable, "-c", hog], cwd=tmp_path, step="convert")
    assert runner.peak_bytes > 50 * 1024**2


def test_the_memory_of_a_tool_is_read_from_its_first_milliseconds_on(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    waits: list[float] = []
    sleep = vector_import.time.sleep

    def wait(seconds: float) -> None:
        waits.append(seconds)
        sleep(0.01)

    monkeypatch.setattr(vector_import.time, "sleep", wait)
    monkeypatch.setattr(vector_import, "_rss_bytes", lambda _pid: 40 * 1024**2 if len(waits) == 1 else 0)
    runner = _runner(tmp_path)
    runner.run([sys.executable, "-c", "import time; time.sleep(0.5)"], cwd=tmp_path, step="tiles")
    assert waits[:7] == [0.005, 0.01, 0.02, 0.04, 0.08, 0.16, 0.2] and set(waits[7:]) <= {0.2}
    assert runner.peak_bytes == 40 * 1024**2, "a tool that ends within the first 200 ms is read, too"


def test_a_tool_over_the_time_of_the_import_is_ended_with_a_code(tmp_path: Path) -> None:
    with pytest.raises(ImportFailed, match="time_limit"):
        _runner(tmp_path, seconds=0.5).run([sys.executable, "-c", "import time; time.sleep(30)"], cwd=tmp_path,
                                           step="convert")


def test_a_failing_and_a_missing_tool_have_their_codes(tmp_path: Path) -> None:
    with pytest.raises(ImportFailed, match="tool_failed"):
        _runner(tmp_path).run([sys.executable, "-c", "raise SystemExit(3)"], cwd=tmp_path, step="tiles")
    with pytest.raises(ImportFailed, match="tool_missing"):
        _runner(tmp_path).run(["earthx-no-such-tool"], cwd=tmp_path, step="tiles")


def test_a_failed_tool_says_where_it_failed_and_never_its_message(tmp_path: Path) -> None:
    tool = tmp_path / "Ogr2Ogr"
    tool.write_text("#!/bin/sh\necho 'ERROR 6: https://wfs.example.org/secret unsupported' >&2\nexit 1\n")
    tool.chmod(0o755)
    with pytest.raises(ImportFailed) as failed:
        _runner(tmp_path).run([str(tool)], cwd=tmp_path, step="merge")
    assert failed.value.code == "tool_failed"
    assert failed.value.detail == ("step:merge", "tool:ogr2ogr", "exit:1", "gdal:6")
    assert all(display_imports.is_detail(item) for item in failed.value.detail)
    assert "example.org" not in repr(failed.value.detail) and "secret" not in repr(failed.value.detail)


def test_a_failed_tool_without_a_gdal_error_has_no_class_of_one(tmp_path: Path) -> None:
    with pytest.raises(ImportFailed) as failed:
        crash = "import sys; sys.stderr.write('Segmentation fault'); sys.exit(139)"
        _runner(tmp_path).run([sys.executable, "-c", crash], cwd=tmp_path, step="tiles")
    assert failed.value.detail[0] == "step:tiles" and failed.value.detail[2] == "exit:139"
    assert not [item for item in failed.value.detail if item.startswith("gdal:")]
    assert all(display_imports.is_detail(item) for item in failed.value.detail)


@pytest.mark.parametrize(("message", "cause"), [
    ("ERROR 1: ICreateFeature: NULL geometry not supported with spatial index", "cause:null-geometry"),
    ("ERROR 1: ICreateFeature: Mismatched geometry type", "cause:geometry-type"),
    ("ERROR 1: Value 'https://wfs.example.org/secret' of field name is not valid UTF-8", "cause:encoding"),
    ("ERROR 1: Field 'https://wfs.example.org/secret' already exists", "cause:field"),
    ("ERROR 1: https://wfs.example.org/secret", None),
])
def test_what_the_first_gdal_error_is_about_is_a_fixed_name(tmp_path: Path, message: str, cause: str | None) -> None:
    said = tmp_path / "said.txt"
    said.write_text(f"Warning 1: a field and a null geometry\n{message}\nERROR 1: Mismatched geometry type\n")
    tool = tmp_path / "ogr2ogr"
    tool.write_text(f"#!/bin/sh\ncat '{said}' >&2\nexit 1\n")
    tool.chmod(0o755)
    with pytest.raises(ImportFailed) as failed:
        _runner(tmp_path).run([str(tool)], cwd=tmp_path, step="convert")
    detail = failed.value.detail
    assert detail[:4] == ("step:convert", "tool:ogr2ogr", "exit:1", "gdal:1")
    assert detail[4:] == ((cause,) if cause else ()), "only the first error counts, a warning never"
    assert all(display_imports.is_detail(item) for item in detail) and "example.org" not in repr(detail)


def test_a_tool_ended_by_a_signal_has_a_negative_exit_status_that_is_a_detail(tmp_path: Path) -> None:
    crash = "import os, signal; os.kill(os.getpid(), signal.SIGSEGV)"
    with pytest.raises(ImportFailed) as failed:
        _runner(tmp_path).run([sys.executable, "-c", crash], cwd=tmp_path, step="convert")
    assert "exit:-11" in failed.value.detail
    assert all(display_imports.is_detail(item) for item in failed.value.detail)


@pytest.mark.parametrize(
    ("name", "said"), [("t" * 40, "tool:" + "t" * 32), ("$%&", "tool:tool"), ("OGR Info", "tool:ogrinfo")]
)
def test_the_name_of_a_tool_is_cut_to_a_detail(tmp_path: Path, name: str, said: str) -> None:
    tool = tmp_path / name
    tool.write_text("#!/bin/sh\nexit 2\n")
    tool.chmod(0o755)
    with pytest.raises(ImportFailed) as failed:
        _runner(tmp_path).run([str(tool)], cwd=tmp_path, step="info")
    assert failed.value.detail[1] == said and display_imports.is_detail(said)
    assert failed.value.detail == ("step:info", said, "exit:2")


# --- with the real tools ---------------------------------------------------------------------------------------------


@needs_tools
def test_curves_of_a_geopackage_become_segments_that_tippecanoe_reads(tmp_path: Path) -> None:
    # A4b, probe of 17.12.2026: a curve in the FlatGeobuf made `tippecanoe` end with an error.
    rows = tmp_path / "curves.csv"
    rows.write_text('wkt,n\n"CURVEPOLYGON(CIRCULARSTRING(8 49,8.1 49.1,8.2 49,8.1 48.9,8 49))",1\n'
                    '"CURVEPOLYGON(CIRCULARSTRING(8.3 49,8.4 49.1,8.5 49,8.4 48.9,8.3 49))",2\n', encoding="utf-8")
    source = tmp_path / "curves.gpkg"
    subprocess.run([str(shutil.which("ogr2ogr")), "-f", "GPKG", str(source), str(rows), "-oo", "GEOM_POSSIBLE_NAMES=wkt",
                    "-oo", "KEEP_GEOM_COLUMNS=NO", "-a_srs", "EPSG:4326", "-nlt", "CURVEPOLYGON"], check=True)
    result = run_import(_job(tmp_path / "w"), fetch=_fetching(source.read_bytes()))
    assert (result["outcome"], result["features"], result["geometry"]) == ("passed", 2, "polygon")


@needs_tools
def test_a_geojson_becomes_flatgeobuf_tiles_and_a_style_that_pass_the_check(tmp_path: Path) -> None:
    workdir = _job(tmp_path / "w")
    content = json.dumps(_collection(_fields())).encode()
    result = run_import(workdir, fetch=_fetching(content))
    assert {p.name for p in workdir.iterdir()} >= {DATA_NAME, TILES_NAME, STYLE_NAME, RESULT_NAME}
    assert (result["outcome"], result["check_reason"], result["geometry"], result["features"]) == (
        "passed", "ok", "polygon", 60
    )
    assert result["source_bytes"] == len(content) and (result["min_zoom"], result["max_zoom"]) == (0, 14)
    assert 7.99 < result["west"] < result["east"] < 8.6 and 48.99 < result["south"] < result["north"] < 49.4
    style = json.loads((workdir / STYLE_NAME).read_text(encoding="utf-8"))
    assert validate_style(style) == [] and style["classes"]["column"] == "art"
    data = (workdir / TILES_NAME).read_bytes()
    assert result["readback"] and all(
        len(data[t["offset"] : t["offset"] + t["length"]]) == t["length"] for t in result["readback"]
    )
    assert json.loads((workdir / RESULT_NAME).read_text()) == result


@needs_tools
def test_a_shapefile_in_a_zip_in_another_crs_comes_out_in_degrees(tmp_path: Path) -> None:
    source = tmp_path / "in.geojson"
    source.write_text(json.dumps(_collection(_fields(20))))
    shapes = tmp_path / "shp"
    shapes.mkdir()
    subprocess.run(["ogr2ogr", "-f", "ESRI Shapefile", str(shapes / "flaechen.shp"), str(source), "-t_srs", "EPSG:25832"],
                   check=True, capture_output=True)
    content = _zip(tmp_path / "in.zip", {f"Ordner/{p.name}": p.read_bytes() for p in shapes.iterdir()})
    result = run_import(_job(tmp_path / "w"), fetch=_fetching(content))
    assert result["outcome"] == "passed" and result["features"] == 20
    assert 7.99 < result["west"] < 8.6 and 48.99 < result["south"] < 49.2
    assert not (tmp_path / "w" / "unpacked").exists()


@needs_tools
@pytest.mark.parametrize(
    ("collection", "code"),
    [
        (_collection([]), "no_features"),
        (_collection([{"type": "Feature", "geometry": {"type": "Point", "coordinates": [8, 49]}, "properties": {}},
                      {"type": "Feature", "properties": {}, "geometry": {
                          "type": "GeometryCollection", "geometries": [_polygon(8, 49)]}}]), "geometry_mixed"),
        (_collection([{"type": "Feature", "geometry": _polygon(500000, 5400000, 10), "properties": {}}]), "crs_unknown"),
    ],
)
def test_data_the_map_cannot_show_stays_listed(tmp_path: Path, collection: dict, code: str) -> None:
    with pytest.raises(ImportFailed, match=code):
        run_import(_job(tmp_path / "w"), fetch=_fetching(json.dumps(collection).encode()))


@needs_tools
def test_points_lines_and_areas_in_one_file_are_one_layer_of_mixed_geometry(tmp_path: Path) -> None:
    # A24b F13: one layer of tiles with all three kinds, each written to tippecanoe from a file of its own.
    line = {"type": "LineString", "coordinates": [[8.0, 49.0], [8.02, 49.01]]}
    features = [{"type": "Feature", "geometry": {"type": "Point", "coordinates": [8.0 + i / 100, 49.0]},
                 "properties": {"art": "a"}} for i in range(3)]
    features += [{"type": "Feature", "geometry": line, "properties": {"art": "b"}},
                 {"type": "Feature", "geometry": _polygon(8.03, 49.0), "properties": {"art": "b"}}]
    workdir = _job(tmp_path / "w")
    result = run_import(workdir, fetch=_fetching(json.dumps(_collection(features)).encode()))
    assert (result["outcome"], result["features"], result["geometry"]) == ("passed", 5, "mixed")
    style = json.loads((workdir / STYLE_NAME).read_text(encoding="utf-8"))
    assert style["geometry"] == "mixed" and style["classes"]["column"] == "art"
    kinds = subprocess.run(["ogrinfo", "-q", "-oo", "ZOOM_LEVEL=14", "-al", str(workdir / TILES_NAME)],
                           check=True, capture_output=True, text=True).stdout
    assert all(kind in kinds for kind in ("POINT", "LINESTRING", "POLYGON"))
    assert not list(workdir.glob("part-*")), "the files per kind go once the tiles are written"


@needs_tools
def test_a_layer_of_any_geometry_with_one_kind_is_written_as_that_kind(tmp_path: Path) -> None:
    source = tmp_path / "in.gpkg"
    subprocess.run(["ogr2ogr", "-f", "GPKG", "-nlt", "GEOMETRY", str(source), "/vsistdin/", "-nln", "flaechen"],
                   input=json.dumps(_collection(_fields(5))).encode(), check=True, capture_output=True)
    result = run_import(_job(tmp_path / "w"), fetch=_fetching(source.read_bytes()))
    assert (result["outcome"], result["geometry"]) == ("passed", "polygon")


@needs_tools
def test_more_features_than_the_limit_stay_listed(tmp_path: Path) -> None:
    content = json.dumps(_collection(_fields(30))).encode()
    with pytest.raises(ImportFailed, match="too_many"):
        run_import(_job(tmp_path / "w"), fetch=_fetching(content), limits=ImportLimits(max_features=10))


@needs_tools
def test_a_cluster_at_null_island_fails_the_check(tmp_path: Path) -> None:
    features = [{"type": "Feature", "geometry": _polygon(0.001 * i, 0.001, 0.0005), "properties": {}} for i in range(3)]
    result = run_import(_job(tmp_path / "w"), fetch=_fetching(json.dumps(_collection(features)).encode()))
    assert (result["outcome"], result["check_reason"]) == ("failed", "null_island")


@needs_tools
def test_a_column_with_long_values_stays_out_of_the_tiles_and_counts(tmp_path: Path) -> None:
    features = _fields(12)
    features[0]["properties"]["note"] = "x" * 2000
    result = run_import(_job(tmp_path / "w"), fetch=_fetching(json.dumps(_collection(features)).encode()),
                        limits=ImportLimits(max_value_bytes=1024))
    assert result["columns_dropped"] == 1 and result["outcome"] == "passed"


def test_a_failure_of_the_fetch_ends_the_import_before_any_tool(tmp_path: Path) -> None:
    def fetch(url: str, target: Path, max_bytes: int) -> int:
        raise ImportFailed("robots")

    with pytest.raises(ImportFailed, match="robots"):
        run_import(_job(tmp_path / "w"), fetch=fetch, tools=Tools(ogr2ogr="no", ogrinfo="no", tippecanoe="no"))


_VRT = """<OGRVRTDataSource><!-- gml -->
  <OGRVRTLayer name="data"><SrcDataSource>{source}</SrcDataSource>{extra}
    <GeometryType>wkbPoint</GeometryType><GeometryField encoding="PointFromColumns" x="x" y="y"/>
  </OGRVRTLayer>
</OGRVRTDataSource>"""


@needs_tools
@pytest.mark.parametrize(
    ("source", "extra"),
    [
        ("PG:", "<SrcSQL>SELECT current_user AS who, 8.5 AS x, 49.5 AS y</SrcSQL>"),
        ("CSV:{secret}", "<SrcLayer>secret</SrcLayer>"),
    ],
)
@pytest.mark.parametrize("packed", [False, True])
def test_a_vrt_in_disguise_reaches_neither_the_database_nor_a_local_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: str, extra: str, packed: bool
) -> None:
    """Review of A4: GDAL picks the driver by content; a VRT that sniffs as GML or hides in a ZIP must not be read."""
    secret = tmp_path / "secret.csv"
    secret.write_text("x,y,key\n8.5,49.5,do-not-publish\n")
    monkeypatch.setenv("PGHOST", "127.0.0.1")
    text = _VRT.format(source=source.format(secret=secret), extra=extra).encode()
    content = _zip(tmp_path / "in.zip", {"layer.shp": text, "layer.shx": b"", "layer.dbf": b""}) if packed else text
    workdir = _job(tmp_path / "w")
    with pytest.raises(ImportFailed):
        run_import(workdir, fetch=_fetching(content))
    assert not (workdir / DATA_NAME).exists()


@needs_tools
def test_a_layer_name_that_looks_like_an_option_is_never_handed_on(tmp_path: Path) -> None:
    collection = {**_collection(_fields(3)), "name": "-skipfailures"}
    with pytest.raises(ImportFailed, match="layer_name"):
        run_import(_job(tmp_path / "w"), fetch=_fetching(json.dumps(collection).encode()))


@needs_tools
def test_values_are_measured_in_bytes_not_characters(tmp_path: Path) -> None:
    features = _fields(6)
    features[0]["properties"]["note"] = "€" * 400  # 400 characters, 1200 bytes
    result = run_import(_job(tmp_path / "w"), fetch=_fetching(json.dumps(_collection(features)).encode()))
    assert result["columns_dropped"] == 1


@needs_tools
def test_a_parquet_without_its_driver_is_a_note(tmp_path: Path) -> None:
    has = "Parquet " in subprocess.run(["ogrinfo", "--formats"], capture_output=True, text=True).stdout
    if has:
        pytest.skip("this GDAL reads Parquet")
    with pytest.raises(ImportFailed, match="driver_missing"):
        run_import(_job(tmp_path / "w"), fetch=_fetching(b"PAR1 not much more"))


@needs_tools
def test_a_filegdb_in_a_zip_is_read_with_its_own_driver(tmp_path: Path) -> None:
    source = tmp_path / "in.geojson"
    source.write_text(json.dumps(_collection(_fields(15))))
    made = subprocess.run(["ogr2ogr", "-f", "OpenFileGDB", str(tmp_path / "Daten.gdb"), str(source), "-nln", "flaechen"],
                          capture_output=True)
    if made.returncode != 0:
        pytest.skip("this GDAL does not write FileGDB")
    members = {f"Paket/Daten.gdb/{p.name}": p.read_bytes() for p in (tmp_path / "Daten.gdb").iterdir()}
    result = run_import(_job(tmp_path / "w"), fetch=_fetching(_zip(tmp_path / "in.zip", members)))
    assert result["outcome"] == "passed" and result["features"] == 15


def test_a_page_from_the_fetch_is_a_landing_page_before_any_tool(tmp_path: Path) -> None:
    def fetch(url: str, target: Path, max_bytes: int) -> tuple[int, str | None]:
        target.write_bytes(b"<!doctype html><title>Download</title>")
        return 40, "text/html"

    with pytest.raises(ImportFailed, match="landing_page"):
        run_import(_job(tmp_path / "w"), fetch=fetch, tools=Tools(ogr2ogr="no", ogrinfo="no", tippecanoe="no"))


# --- GML under .xml (Otto, 01.12.2026) ---------------------------------------------------------------------------------

_WFS_ROOT = (b'<?xml version="1.0" encoding="UTF-8"?>\n<!-- made by a test -->\n'
             b'<wfs:FeatureCollection xmlns:wfs="http://www.opengis.net/wfs/2.0" '
             b'xmlns:gml="http://www.opengis.net/gml/3.2" numberMatched="1">')


@pytest.mark.parametrize(
    "head",
    [
        _WFS_ROOT,
        b'<gml:FeatureCollection xmlns:gml="http://www.opengis.net/gml"><gml:featureMember/>',
        b'\xef\xbb\xbf<FeatureCollection xmlns="http://www.opengis.net/wfs" xmlns:gml="http://www.opengis.net/gml">',
    ],
)
def test_an_xml_whose_root_is_a_feature_collection_of_gml_or_wfs_is_read_as_gml(tmp_path: Path, head: bytes) -> None:
    _zip(tmp_path / "in.zip", {"Daten/Teil/strassen.xml": head + b"</x>", "Daten/Teil/strassen.xsd": b"<xs:schema/>",
                               "Daten/metadaten.xml": b'<gmd:MD_Metadata xmlns:gmd="http://www.isotc211.org/2005/gmd"/>'})
    main = vector_import._unpack(tmp_path / "in.zip", tmp_path / "out", ImportLimits())
    assert main.name == "dataset.gml"
    assert sorted(p.name for p in (tmp_path / "out").iterdir()) == ["dataset.gml", "dataset.xsd"]


@pytest.mark.parametrize(
    "head",
    [
        b'<gmd:MD_Metadata xmlns:gmd="http://www.isotc211.org/2005/gmd"/>',
        b'<x:FeatureCollection xmlns:x="http://example.org/not-gml">',
        b'<FeatureCollection>',  # no namespace
        b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY e SYSTEM "file:///run/secrets/x">]>'
        b'<gml:FeatureCollection xmlns:gml="http://www.opengis.net/gml">',
        b'<root><gml:FeatureCollection xmlns:gml="http://www.opengis.net/gml"/></root>',  # not the root
        b'<ogr:FeatureCollection xmlns:ogr="http://ogr.maptools.org/" xmlns:gml="http://www.opengis.net/gml">',
    ],
)
def test_any_other_xml_is_only_counted(tmp_path: Path, head: bytes) -> None:
    """Also GDAL's own root (`ogr:FeatureCollection`): only GML and WFS count (Otto, 01.12.2026)."""
    _zip(tmp_path / "in.zip", {"a/data.xml": head})
    with pytest.raises(ImportFailed, match="zip_none") as caught:
        vector_import._unpack(tmp_path / "in.zip", tmp_path / "out", ImportLimits())
    assert "ext:.xml" in caught.value.detail


def test_two_gml_files_are_many(tmp_path: Path) -> None:
    _zip(tmp_path / "in.zip", {"a/one.xml": _WFS_ROOT, "b/two.xml": _WFS_ROOT})
    with pytest.raises(ImportFailed, match="zip_many"):
        vector_import._unpack(tmp_path / "in.zip", tmp_path / "out", ImportLimits())


@needs_tools
def test_gml_written_as_xml_in_a_zip_is_imported(tmp_path: Path) -> None:
    source = tmp_path / "in.geojson"
    source.write_text(json.dumps(_collection(_fields(12))))
    made = subprocess.run(["ogr2ogr", "-f", "GML", str(tmp_path / "flaechen.gml"), str(source), "-dsco", "FORMAT=GML3"],
                          capture_output=True)
    assert made.returncode == 0
    # GDAL writes its own root (`ogr:FeatureCollection`); a WFS dump has the one of WFS, which is what counts.
    written = (tmp_path / "flaechen.gml").read_bytes()
    written = written.replace(b"<ogr:FeatureCollection", b'<wfs:FeatureCollection xmlns:wfs="http://www.opengis.net/wfs"', 1)
    written = written.replace(b"</ogr:FeatureCollection>", b"</wfs:FeatureCollection>")
    members = {"Daten/Unterordner/flaechen.xml": written}
    if (tmp_path / "flaechen.xsd").exists():
        members["Daten/Unterordner/flaechen.xsd"] = (tmp_path / "flaechen.xsd").read_bytes()
    result = run_import(_job(tmp_path / "w"), fetch=_fetching(_zip(tmp_path / "in.zip", members)))
    assert result["outcome"] == "passed" and result["features"] == 12
