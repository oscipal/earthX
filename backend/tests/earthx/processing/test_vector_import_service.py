"""The pages of a feature service in the core of a vector import (A4b plan §4.3, F5; adr/0039 §5.4).

A session of pages answers from a table; no network and no tool is needed, except for the merge, which runs only where
``ogr2ogr`` and ``tippecanoe`` are installed (A4 F1). The answers are synthetic: ``tests/fixtures/display/features``.
"""

from __future__ import annotations

import json
import shutil
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import httpx
import pytest

from earthx.catalog.display_tiles import split_query, unquote_value
from earthx.processing.vector_import import (
    JOB_NAME,
    ImportFailed,
    ImportLimits,
    Tools,
    _complete,
    _GatewayPages,
    _read_json,
    _read_page,
    _service_pages,
    run_import,
)
from earthx.readers.vector_source import PageSession
from tests.earthx.readers.test_vector_source import Turns, _factory

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "display" / "features"
WFS = "https://wfs.example.org/wfs?SERVICE=WFS&VERSION=2.0.0&REQUEST=GetFeature&TYPENAMES=roads&COUNT=2"
OAPIF = "https://example.org/ogc/collections/seen/items?limit=2"
TOOLS = shutil.which("ogr2ogr") and shutil.which("ogrinfo") and shutil.which("tippecanoe")
needs_tools = pytest.mark.skipif(not TOOLS, reason="ogr2ogr and tippecanoe live in the stage `worker` (A4 F1)")


def _features(start: int, count: int, *, ids: bool = True) -> bytes:
    features = [{"type": "Feature", **({"id": f"roads.{start + i}"} if ids else {}), "properties": {"n": start + i},
                 "geometry": {"type": "Point", "coordinates": [11.0 + (start + i) / 1000, 48.0]}}
                for i in range(count)]
    return json.dumps({"type": "FeatureCollection", "features": features}).encode()


class _Pages:
    """A session of pages from a table: ``STARTINDEX`` (or the whole address for OGC API Features) to the answer."""

    def __init__(self, pages: dict[str, bytes], hits: tuple[int, bytes] | None = None) -> None:
        self.pages = pages
        self.hits = hits or (200, b'<FeatureCollection numberMatched="unknown"/>')
        self.asked: list[str] = []

    def __enter__(self) -> _Pages:
        return self

    def __exit__(self, *_: object) -> None:
        return None

    def get(self, url: str) -> tuple[int, bytes]:
        self.asked.append(url)
        return self.hits

    def download(self, url: str, target: Path, *, max_bytes: int) -> None:
        self.asked.append(url)
        query = {key.upper(): unquote_value(value) for key, value in split_query(url)[1]}
        body = self.pages[query.get("STARTINDEX", url)]
        if len(body) > max_bytes:
            raise ImportFailed("too_large")
        target.write_bytes(body)


def _pages(session: _Pages, source: str = WFS, limits: ImportLimits = ImportLimits(), *, tmp: Path):  # noqa: B008
    return _service_pages(source, tmp / "pages", session, limits,
                          deadline=float("inf"), beat=lambda _: None)


def _hits(number: int) -> tuple[int, bytes]:
    return 200, f'<wfs:FeatureCollection xmlns:wfs="http://www.opengis.net/wfs/2.0" numberMatched="{number}"/>'.encode()


# --- Paging through a WFS --------------------------------------------------------------------------------------------


def test_a_wfs_is_paged_by_startindex_until_its_number_is_read(tmp_path: Path) -> None:
    session = _Pages({"0": _features(0, 2), "2": _features(2, 2), "4": _features(4, 1)}, _hits(5))
    files, size, matched, features, cut, pages = _pages(session, tmp=tmp_path)
    assert (matched, features, cut, len(files), pages) == (5, 5, False, 3, 3)
    assert all(file.suffix == ".json" for file in files) and size == sum(file.stat().st_size for file in files)
    assert "RESULTTYPE=hits" in session.asked[0] and "OUTPUTFORMAT" not in session.asked[0].upper()
    assert [dict(split_query(url)[1]).get("STARTINDEX") for url in session.asked[1:]] == ["0", "2", "4"]
    _complete(matched, features, cut)


def test_without_a_number_the_pages_end_with_a_short_one_and_an_empty_one_is_dropped(tmp_path: Path) -> None:
    session = _Pages({"0": _features(0, 2), "2": _features(2, 2), "4": _features(4, 0)})
    files, _, matched, features, cut, pages = _pages(session, tmp=tmp_path)
    assert (matched, features, cut, len(files), pages) == (None, 4, False, 2, 3), "the empty page counts as asked"
    _complete(matched, features, cut)


def test_a_full_page_followed_by_an_empty_one_is_complete(tmp_path: Path) -> None:
    session = _Pages({"0": _features(0, 2), "2": _features(2, 0)})
    files, _, matched, features, cut, _ = _pages(session, tmp=tmp_path)
    assert (matched, features, cut) == (None, 2, False)
    _complete(matched, features, cut)


def test_a_wfs_without_pages_is_one_request(tmp_path: Path) -> None:
    source = WFS.replace("&COUNT=2", "")
    session = _Pages({source: _features(0, 3)}, _hits(3))
    files, _, matched, features, cut, _ = _pages(session, source, tmp=tmp_path)
    assert (matched, features, cut, len(files)) == (3, 3, False, 1)
    assert "STARTINDEX" not in session.asked[1]


def test_a_gml_page_is_counted_by_its_members(tmp_path: Path) -> None:
    session = _Pages({"0": (FIXTURES / "page.gml").read_bytes()}, _hits(2))
    files, _, matched, features, *_ = _pages(session, tmp=tmp_path)
    assert (matched, features, [file.suffix for file in files]) == (2, 2, [".gml"])


def test_ogc_api_features_follows_its_next_links_and_reads_its_number_from_the_first_page(tmp_path: Path) -> None:
    second = "https://example.org/ogc/collections/seen/items?limit=2&offset=2"
    session = _Pages({OAPIF: (FIXTURES / "oapif-items.json").read_bytes(),
                      second: (FIXTURES / "oapif-items-last.json").read_bytes()})
    files, _, matched, features, cut, _ = _pages(session, OAPIF, tmp=tmp_path)
    assert (matched, features, cut, len(files)) == (3, 3, False, 2)
    assert session.asked == [OAPIF, second], "no hits for OGC API Features"


# --- What ends the pages ---------------------------------------------------------------------------------------------


def test_a_number_above_the_limit_ends_before_the_first_page(tmp_path: Path) -> None:
    session = _Pages({}, _hits(600_001))
    with pytest.raises(ImportFailed, match="too_many"):
        _pages(session, tmp=tmp_path)
    assert len(session.asked) == 1


def test_more_features_than_the_limit_end_the_pages(tmp_path: Path) -> None:
    session = _Pages({"0": _features(0, 2), "2": _features(2, 2)})
    with pytest.raises(ImportFailed, match="too_many"):
        _pages(session, limits=replace(ImportLimits(), max_service_features=3), tmp=tmp_path)


def test_more_pages_than_the_limit_end_the_pages(tmp_path: Path) -> None:
    session = _Pages({str(i): _features(i, 2) for i in range(0, 20, 2)})
    with pytest.raises(ImportFailed, match="too_many"):
        _pages(session, limits=replace(ImportLimits(), max_pages=3), tmp=tmp_path)
    assert len(session.asked) == 4, "the number and three pages; the fourth page is never asked"


def test_the_bytes_of_all_pages_stay_within_the_source_limit(tmp_path: Path) -> None:
    page = _features(0, 2)
    session = _Pages({"0": page, "2": _features(2, 2)})
    with pytest.raises(ImportFailed, match="too_large"):
        _pages(session, limits=replace(ImportLimits(), max_source_bytes=len(page) + 10), tmp=tmp_path)


def test_a_feature_twice_is_an_unstable_order_and_names_the_numbers_up_to_there(tmp_path: Path) -> None:
    session = _Pages({"0": _features(0, 2), "2": _features(1, 2), "4": _features(4, 2)}, _hits(6))
    with pytest.raises(ImportFailed) as failed:
        _pages(session, tmp=tmp_path)
    assert (failed.value.code, failed.value.detail) == ("paging_unstable", ("pages:2", "read:4", "matched:6", "dup:1"))
    assert len(session.asked) == 3, "the third page is never asked: the provider is not asked for what cannot be used"


def test_a_page_that_repeats_one_feature_counts_each_repeat(tmp_path: Path) -> None:
    page = _features(0, 2)
    document = json.loads(page)
    document["features"].append(document["features"][0])
    document["features"].append(document["features"][1])
    with pytest.raises(ImportFailed) as failed:
        _pages(_Pages({"0": json.dumps(document).encode()}), tmp=tmp_path)
    assert failed.value.detail == ("pages:1", "read:4", "dup:2")


def test_features_without_ids_are_not_compared(tmp_path: Path) -> None:
    session = _Pages({"0": _features(0, 2, ids=False), "2": _features(0, 1, ids=False)})
    assert _pages(session, tmp=tmp_path)[3] == 3


def test_the_time_limit_ends_the_pages(tmp_path: Path) -> None:
    session = _Pages({"0": _features(0, 2)})
    with pytest.raises(ImportFailed, match="time_limit"):
        _service_pages(WFS, tmp_path / "pages", session, ImportLimits(), deadline=0.0, beat=lambda _: None)


@pytest.mark.parametrize(("matched", "features", "cut", "code"), [
    (None, 0, False, "no_features"),
    (5, 4, False, "paging_unstable"),
    (5, 6, False, "paging_unstable"),
    (None, 1000, True, "truncated"),
    (1000, 1000, True, None),
    (None, 3, False, None),
    (None, 1000, False, None),
])
def test_the_pages_are_complete_only_with_the_number_the_service_named(
        matched: int | None, features: int, cut: bool, code: str | None) -> None:
    if code is None:
        _complete(matched, features, cut, 7)
    else:
        with pytest.raises(ImportFailed, match=code) as failed:
            _complete(matched, features, cut, 7)
        if code != "no_features":
            # The report counts the gap or the surplus per host (F14): pages, features read and the number named.
            assert failed.value.detail == ("pages:7", f"read:{features}", *((f"matched:{matched}",) if matched else ()))


def test_ogc_api_features_that_ends_on_a_full_page_without_next_and_without_a_number_is_cut(tmp_path: Path) -> None:
    page = json.loads(_features(0, 2))
    session = _Pages({OAPIF: json.dumps(page).encode()})
    _, _, matched, features, cut, _ = _pages(session, OAPIF, tmp=tmp_path)
    assert (matched, features, cut) == (None, 2, True)
    with pytest.raises(ImportFailed, match="truncated"):
        _complete(matched, features, cut)


def test_a_geojson_next_link_comes_before_one_of_another_type(tmp_path: Path) -> None:
    second = "https://example.org/ogc/collections/seen/items?limit=2&offset=2"
    first = json.loads(_features(0, 2))
    first["links"] = [{"rel": "next", "type": "text/html", "href": second + "&f=html"},
                      {"rel": "next", "type": "application/geo+json", "href": second}]
    session = _Pages({OAPIF: json.dumps(first).encode(), second: _features(2, 1)})
    assert _pages(session, OAPIF, tmp=tmp_path)[3] == 3 and session.asked == [OAPIF, second]


def test_a_refused_number_is_no_number_but_a_resting_host_ends_the_import(tmp_path: Path) -> None:
    class Refusing(_Pages):
        def __init__(self, code: str) -> None:
            super().__init__({"0": _features(0, 1)})
            self.code = code

        def get(self, url: str) -> tuple[int, bytes]:
            raise ImportFailed(self.code)

    for code in ("http_400", "http_403", "too_large"):
        assert _pages(Refusing(code), tmp=tmp_path / code)[2:4] == (None, 1)
    for code in ("http_503", "http_429", "robots"):
        with pytest.raises(ImportFailed, match=code):
            _pages(Refusing(code), tmp=tmp_path / code)


# --- What a page may hold --------------------------------------------------------------------------------------------


@pytest.mark.parametrize(("body", "detail"), [
    ((FIXTURES / "page-entity.gml").read_bytes(), "head:doctype"),
    (b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY e "x">]><FeatureCollection/>', "head:doctype"),
    ((FIXTURES / "exception.xml").read_bytes(), "head:exception"),
    (b"<FeatureCollection><member>", "head:xml"),
    (b'{"type": "Feature"}', "head:json"),
    (b"{", "head:json"),
    (b'{"type": "FeatureCollection"}', "head:json"),
    (b"<html><body>Wartung</body></html>", "head:xml"),
])
def test_a_page_that_is_no_collection_or_names_an_entity_is_a_format_error(
        tmp_path: Path, body: bytes, detail: str) -> None:
    page = tmp_path / "page.part"
    page.write_bytes(body)
    with pytest.raises(ImportFailed) as caught:
        _read_page(page)
    assert caught.value.code == "format_error" and caught.value.detail[0] == detail
    assert len(caught.value.detail) == (2 if detail == "head:json" else 1)


@pytest.mark.parametrize(("body", "kind"), [
    (b"{", "invalid"),
    (b"[1, 2]", "no-object"),
    (b'{"type": "Feature", "geometry": null}', "feature"),
    (b'{"type": "MultiPolygon", "coordinates": []}', "geometry"),
    (b'{"Exceptions": [{"code": "x", "text": "intern"}]}', "exception"),
    (b'{"error": {"message": "nope"}}', "exception"),
    (b'{"type": "FeatureCollection", "features": {}}', "no-features"),
    (b'{"type": "Topology", "objects": {}}', "other-type"),
])
def test_a_json_answer_that_is_no_page_names_its_kind_never_its_content(tmp_path: Path, body: bytes, kind: str) -> None:
    # A24b F15: what the answer is, so that Otto can decide whether GeoJSON of another form is read.
    page = tmp_path / "page.json"
    page.write_bytes(body)
    with pytest.raises(ImportFailed) as caught:
        _read_json(page)
    assert caught.value.detail == ("head:json", f"json:{kind}")
    assert "intern" not in str(caught.value.detail) and "nope" not in str(caught.value.detail)


def test_the_entity_of_a_page_is_never_read(tmp_path: Path) -> None:
    page = tmp_path / "page.part"
    page.write_bytes((FIXTURES / "page-entity.gml").read_bytes())
    with pytest.raises(ImportFailed) as caught:
        _read_page(page)
    assert "hostname" not in str(caught.value) and all("/" not in part for part in caught.value.detail)


# --- The import of a service -----------------------------------------------------------------------------------------


def _job(workdir: Path, source: str = WFS, profile: str = "vector-service") -> Path:
    (workdir / JOB_NAME).write_text(json.dumps({"dataset_id": "roads", "source": source, "profile": profile}))
    return workdir


def _no_file(url: str, target: Path, max_bytes: int) -> int:
    raise AssertionError("a service is never fetched as a file")


def test_a_service_without_a_session_of_pages_is_a_missing_tool(tmp_path: Path) -> None:
    with pytest.raises(ImportFailed, match="tool_missing"):
        run_import(_job(tmp_path), fetch=_no_file)


def test_a_service_that_is_not_complete_ends_before_any_tool(tmp_path: Path) -> None:
    session = _Pages({"0": _features(0, 2), "2": _features(2, 1)}, _hits(5))
    with pytest.raises(ImportFailed, match="paging_unstable"):
        run_import(_job(tmp_path), fetch=_no_file, pages=lambda url: session)


def test_a_trial_bounds_the_pages_of_its_job_and_nothing_else_may_raise_them(tmp_path: Path) -> None:
    session = _Pages({str(i): _features(i, 2) for i in range(0, 20, 2)})
    job = _job(tmp_path)
    document = json.loads((job / JOB_NAME).read_text())
    (job / JOB_NAME).write_text(json.dumps({**document, "max_pages": 2}))
    with pytest.raises(ImportFailed, match="too_many"):
        run_import(job, fetch=_no_file, pages=lambda url: session)
    assert len(session.asked) == 3, "the number and two pages"
    session.asked.clear()
    (job / JOB_NAME).write_text(json.dumps({**document, "max_pages": 10_000}))
    with pytest.raises(ImportFailed, match="too_many"):
        run_import(job, fetch=_no_file, pages=lambda url: session,
                   limits=replace(ImportLimits(), max_pages=3))
    assert len(session.asked) == 4


@needs_tools
def test_a_service_is_imported_into_tiles(tmp_path: Path) -> None:
    session = _Pages({"0": _features(0, 2), "2": _features(2, 2), "4": _features(4, 1)}, _hits(5))
    result = run_import(_job(tmp_path), fetch=_no_file, pages=lambda url: session)
    assert result["outcome"] == "passed" and result["features"] == 5
    assert not (tmp_path / "pages").exists() and not (tmp_path / "pages.gpkg").exists()


def _gml(start: int, count: int, field: str) -> bytes:
    members = "".join(
        f'<wfs:member><b:roads gml:id="roads.{start + i}"><b:{field}>{start + i}</b:{field}><b:geom>'
        f'<gml:Point srsName="urn:ogc:def:crs:EPSG::4326"><gml:pos>48.0 {11.0 + (start + i) / 1000}</gml:pos>'
        f"</gml:Point></b:geom></b:roads></wfs:member>" for i in range(count))
    return ('<wfs:FeatureCollection xmlns:wfs="http://www.opengis.net/wfs/2.0" '
            'xmlns:gml="http://www.opengis.net/gml/3.2" '
            f'xmlns:b="https://example.org/b">{members}</wfs:FeatureCollection>').encode()


@needs_tools
def test_gml_pages_with_other_fields_are_merged_into_one_layer(tmp_path: Path) -> None:
    session = _Pages({"0": _gml(0, 2, "n"), "2": _gml(2, 2, "kind"), "4": _gml(4, 1, "n")}, _hits(5))
    result = run_import(_job(tmp_path), fetch=_no_file, pages=lambda url: session)
    assert (result["outcome"], result["features"], result["geometry"]) == ("passed", 5, "point")
    assert 11.0 <= result["west"] < result["east"] <= 11.005 and result["south"] == result["north"] == 48.0
    assert len(session.asked) == 4, "the number, then three pages"


@needs_tools
def test_arcs_of_a_wfs_become_lines_that_tippecanoe_reads(tmp_path: Path) -> None:
    # The probe of 17.12.2026: a `gml:Arc` came into the FlatGeobuf as a curve, which `tippecanoe` refused.
    session = _Pages({"0": (FIXTURES / "page-curve.gml").read_bytes()}, _hits(2))
    result = run_import(_job(tmp_path), fetch=_no_file, pages=lambda url: session)
    assert (result["outcome"], result["features"], result["geometry"]) == ("passed", 2, "line")
    assert result["tiles"] > 0
    assert 6.0 < result["west"] < result["east"] < 6.2 and 46.1 < result["south"] < result["north"] < 46.3


@needs_tools
def test_two_groups_of_lines_away_from_the_centre_and_the_corners_pass_the_check(tmp_path: Path) -> None:
    # The probe of 17.12.2026: lines in two places left the centre and the corners of the extent without a tile.
    def line(e: int, n: int) -> str:
        return (f'<wfs:member><b:roads gml:id="r{e}{n}"><b:geom><gml:LineString srsName="urn:ogc:def:crs:EPSG::2056">'
                f"<gml:posList>{e} {n} {e + 150} {n + 40}</gml:posList></gml:LineString></b:geom></b:roads></wfs:member>")

    members = [line(2490000 + i * 40, 1130000 + i * 30) for i in range(8)]
    members += [line(2510000 + i * 40, 1110000 + i * 30) for i in range(8)]
    page = ('<wfs:FeatureCollection xmlns:wfs="http://www.opengis.net/wfs/2.0" '
            'xmlns:gml="http://www.opengis.net/gml/3.2" xmlns:b="https://example.org/b">'
            f'{"".join(members)}</wfs:FeatureCollection>')
    session = _Pages({"0": page.encode()}, _hits(16))
    result = run_import(_job(tmp_path), fetch=_no_file, pages=lambda url: session)
    assert (result["outcome"], result["check_reason"], result["features"]) == ("passed", "ok", 16)
    assert result["readback"] and all(tile["z"] == result["readback"][0]["z"] for tile in result["readback"])


def _gml_page(*, with_geometry: list[bool]) -> bytes:
    """A GML page of points; ``with_geometry`` says per feature whether it has one."""
    members = "".join(
        f'<wfs:member><bsp:g gml:id="g.{i}"><bsp:name>n{i}</bsp:name>'
        + (f'<bsp:geom><gml:Point srsName="urn:ogc:def:crs:EPSG::4326"><gml:pos>48.{i} 11.{i}</gml:pos></gml:Point></bsp:geom>'
           if has else "")
        + "</bsp:g></wfs:member>" for i, has in enumerate(with_geometry))
    return ('<wfs:FeatureCollection xmlns:wfs="http://www.opengis.net/wfs/2.0" xmlns:gml="http://www.opengis.net/gml/3.2"'
            f' xmlns:bsp="https://example.org/bsp">{members}</wfs:FeatureCollection>').encode()


@needs_tools
def test_features_without_a_geometry_are_dropped_and_counted_and_the_import_goes_on(tmp_path: Path) -> None:
    # F16 (Otto, 17.12.2026). The probe of 17.12.2026 ended here as `step:convert tool:ogr2ogr exit:1 gdal:1`.
    session = _Pages({"0": _gml_page(with_geometry=[True, False, True, False, True])}, _hits(5))
    result = run_import(_job(tmp_path), fetch=_no_file, pages=lambda url: session)
    assert (result["outcome"], result["features"]) == ("passed", 3)
    assert result["detail"] == ["pages:1", "read:5", "matched:5", "dropped:2"]


@needs_tools
def test_a_service_without_any_geometry_in_its_features_stays_a_layer_without_geometry(tmp_path: Path) -> None:
    # Where no feature has a geometry at all, GDAL reads no geometry field: abort rule 13, as before F16.
    session = _Pages({"0": _gml_page(with_geometry=[False, False])}, _hits(2))
    with pytest.raises(ImportFailed) as failed:
        run_import(_job(tmp_path), fetch=_no_file, pages=lambda url: session)
    assert failed.value.code == "no_geometry"


def _geojson_page(*geometries: object) -> bytes:
    return json.dumps({"type": "FeatureCollection", "features": [
        {"type": "Feature", "id": str(i), "properties": {"n": i}, "geometry": geometry}
        for i, geometry in enumerate(geometries)]}).encode()


POINT = {"type": "Point", "coordinates": [11.0, 48.0]}
EMPTY = {"type": "Point", "coordinates": []}


@needs_tools
def test_a_service_whose_features_all_have_no_geometry_is_a_layer_without_geometry(tmp_path: Path) -> None:
    session = _Pages({"0": _geojson_page(None, None)}, _hits(2))
    with pytest.raises(ImportFailed) as failed:
        run_import(_job(tmp_path), fetch=_no_file, pages=lambda url: session)
    assert (failed.value.code, failed.value.detail) == ("no_geometry", ("pages:1", "read:2", "matched:2", "dropped:2"))


@needs_tools
def test_features_with_a_null_or_an_empty_geometry_are_both_dropped(tmp_path: Path) -> None:
    session = _Pages({"0": _geojson_page(POINT, None, EMPTY, {**POINT, "coordinates": [11.1, 48.1]})}, _hits(4))
    result = run_import(_job(tmp_path), fetch=_no_file, pages=lambda url: session)
    assert (result["outcome"], result["features"]) == ("passed", 2)
    assert result["detail"] == ["pages:1", "read:4", "matched:4", "dropped:2"]


@needs_tools
def test_a_source_without_such_features_is_read_once_and_names_no_dropped_features(tmp_path: Path) -> None:
    session = _Pages({"0": _gml_page(with_geometry=[True, True])}, _hits(2))
    result = run_import(_job(tmp_path), fetch=_no_file, pages=lambda url: session)
    assert result["features"] == 2 and result["detail"] == ["pages:1", "read:2", "matched:2"]


def _geojson_file(body: bytes) -> Callable[[str, Path, int], tuple[int, str | None]]:
    def fetch(url: str, target: Path, max_bytes: int) -> tuple[int, str | None]:
        target.write_bytes(body)
        return len(body), "application/geo+json"

    return fetch


@needs_tools
def test_a_file_drops_features_without_a_geometry_and_counts_them(tmp_path: Path) -> None:
    # F19 (Otto, 18.12.2026): as in a service; the numbers of the pages are the service's own.
    result = run_import(_job(tmp_path, "https://example.org/a.geojson", "vector-file"),
                        fetch=_geojson_file(_geojson_page(POINT, None, EMPTY)))
    assert (result["outcome"], result["features"], result["detail"]) == ("passed", 1, ["dropped:2"])


@needs_tools
def test_a_file_whose_features_all_have_no_geometry_is_a_layer_without_geometry(tmp_path: Path) -> None:
    with pytest.raises(ImportFailed) as failed:
        run_import(_job(tmp_path, "https://example.org/a.geojson", "vector-file"),
                   fetch=_geojson_file(_geojson_page(None, None)))
    assert (failed.value.code, failed.value.detail) == ("no_geometry", ("dropped:2",))


@needs_tools
def test_a_conversion_that_fails_for_another_cause_is_not_retried(tmp_path: Path) -> None:
    # Only a feature without a geometry is dropped; any other failure of the tool ends the import as it did.
    real = shutil.which("ogr2ogr")
    fake = tmp_path / "ogr2ogr-fake"
    fake.write_text(f'#!/bin/sh\ncase " $* " in *FlatGeobuf*) echo "ERROR 1: something else" >&2; exit 1;; esac\n'
                    f'exec {real} "$@"\n')
    fake.chmod(0o755)
    session = _Pages({"0": _gml_page(with_geometry=[True, False])}, _hits(2))
    with pytest.raises(ImportFailed) as failed:
        run_import(_job(tmp_path), fetch=_no_file, pages=lambda url: session, tools=Tools(ogr2ogr=str(fake)))
    assert failed.value.code == "tool_failed" and "cause:null-geometry" not in failed.value.detail


@needs_tools
def test_lines_of_no_length_leave_no_tile_and_fail_the_check_as_empty(tmp_path: Path) -> None:
    # The probe of 17.12.2026 (one service: lines read, no tile): `tippecanoe` drops a line whose points are one.
    page = (FIXTURES / "page-curve.gml").read_text(encoding="utf-8")
    page = page.replace("2500300 1117000 2500500 1117050", "2500300 1117000 2500300 1117000")
    page = page.replace(page[page.index("<wfs:member>"):page.index("</wfs:member>") + len("</wfs:member>")], "", 1)
    session = _Pages({"0": page.encode()}, _hits(1))
    result = run_import(_job(tmp_path), fetch=_no_file, pages=lambda url: session)
    assert (result["outcome"], result["check_reason"], result["features"], result["tiles"]) == ("failed", "empty", 1, 0)


# --- Refusals of the real session of pages ---------------------------------------------------------------------------


def _site(pages: dict[str, httpx.Response], robots: str = "") -> Callable[[httpx.Request], httpx.Response]:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text=robots)
        if request.url.params.get("RESULTTYPE") == "hits":
            return httpx.Response(200, content=b'<FeatureCollection numberMatched="unknown"/>')
        return pages.get(request.url.params.get("STARTINDEX", "items"), httpx.Response(404))

    return handler


@pytest.mark.parametrize(("pages", "robots", "code"), [
    ({"0": httpx.Response(200, content=_features(0, 2)), "2": httpx.Response(503)}, "", "http_503"),
    ({"0": httpx.Response(429, headers={"retry-after": "60"})}, "", "http_429"),
    ({}, "User-agent: *\nDisallow: /wfs\n", "robots"),
    ({"0": httpx.Response(302, headers={"location": "https://other.example.org/wfs"})}, "", "redirect_offhost"),
])
def test_a_refusal_of_the_gateway_ends_the_import_with_its_own_code(
        tmp_path: Path, pages: dict[str, httpx.Response], robots: str, code: str) -> None:
    session = _GatewayPages(PageSession(WFS, pacer=Turns(), max_small_bytes=1000,
                                        gateway_factory=_factory(_site(pages, robots), [])))
    with pytest.raises(ImportFailed) as caught:
        run_import(_job(tmp_path), fetch=_no_file, pages=lambda url: session)
    assert caught.value.code == code


def test_a_next_link_to_another_host_ends_the_import_as_offhost(tmp_path: Path) -> None:
    first = json.loads(_features(0, 2))
    first["links"] = [{"rel": "next", "href": "https://other.example.org/items?offset=2"}]
    source = "https://wfs.example.org/ogc/collections/seen/items?limit=2"
    pages = {"items": httpx.Response(200, content=json.dumps(first).encode())}
    session = _GatewayPages(PageSession(source, pacer=Turns(), max_small_bytes=1000,
                                        gateway_factory=_factory(_site(pages), [])))
    with pytest.raises(ImportFailed, match="redirect_offhost"):
        run_import(_job(tmp_path, source), fetch=_no_file, pages=lambda url: session)


@pytest.mark.parametrize(("media", "shown"), [
    ("application/json", "ctype:application/json"),
    ("text/html", "ctype:text/html"),
    ("application/vnd.some_vendor+json", "ctype:other"),
    ("/etc", "ctype:other"),
    (None, "ctype:none"),
])
def test_a_page_that_is_no_page_names_the_media_type_and_size_of_the_answer(
        tmp_path: Path, media: str | None, shown: str) -> None:
    from earthx.readers.vector_source import SourceFacts

    class _Typed(_Pages):
        def download(self, url: str, target: Path, *, max_bytes: int) -> SourceFacts:
            super().download(url, target, max_bytes=max_bytes)
            return SourceFacts(target.stat().st_size, media)

    body = b'{"exceptions": [{"text": "intern"}]}'
    with pytest.raises(ImportFailed) as caught:
        _pages(_Typed({"0": body}), tmp=tmp_path)
    assert caught.value.code == "format_error"
    assert caught.value.detail == ("head:json", "json:exception", shown, f"size:{len(body)}")
    from earthx.jobs.display_imports import is_detail
    assert all(is_detail(item) for item in caught.value.detail), "the worker keeps every detail of the answer"


def test_an_html_page_names_its_media_type_and_size_never_its_text(tmp_path: Path) -> None:
    from earthx.readers.vector_source import SourceFacts

    class _Html(_Pages):
        def download(self, url: str, target: Path, *, max_bytes: int) -> SourceFacts:
            super().download(url, target, max_bytes=max_bytes)
            return SourceFacts(target.stat().st_size, "text/html")

    body = b"<html><body>maintenance until noon</body></html>"
    with pytest.raises(ImportFailed) as caught:
        _pages(_Html({"0": body}), tmp=tmp_path)
    assert caught.value.code == "format_error"
    assert caught.value.detail == ("head:xml", "ctype:text/html", f"size:{len(body)}")


@needs_tools
def test_a_geometry_collection_in_a_page_of_a_service_stays_geometry_mixed(tmp_path: Path) -> None:
    page = json.loads(_features(0, 1))
    page["features"].append({"type": "Feature", "id": "roads.1", "properties": {"n": 1}, "geometry": {
        "type": "GeometryCollection", "geometries": [{"type": "Point", "coordinates": [11.0, 48.0]}]}})
    session = _Pages({"0": json.dumps(page).encode()}, _hits(2))
    with pytest.raises(ImportFailed, match="geometry_mixed"):
        run_import(_job(tmp_path), fetch=_no_file, pages=lambda url: session)
