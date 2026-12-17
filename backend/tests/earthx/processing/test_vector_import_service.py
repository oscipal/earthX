"""The pages of a feature service in the core of a vector import (A4b plan §4.3, F5; adr/0039 §5.4).

A session of pages answers from a table; no network and no tool is needed, except for the merge, which runs only where
``ogr2ogr`` and ``tippecanoe`` are installed (A4 F1). The answers are synthetic: ``tests/fixtures/display/features``.
"""

from __future__ import annotations

import json
import shutil
from dataclasses import replace
from pathlib import Path

import pytest

from earthx.catalog.display_tiles import split_query, unquote_value
from earthx.processing.vector_import import (
    JOB_NAME,
    ImportFailed,
    ImportLimits,
    _complete,
    _read_page,
    _service_pages,
    run_import,
)

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "display" / "features"
WFS = "https://wfs.example.org/wfs?SERVICE=WFS&VERSION=2.0.0&REQUEST=GetFeature&TYPENAMES=roads&COUNT=2"
OAPIF = "https://wfs.example.org/ogc/collections/seen/items?limit=2"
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

    @property
    def requests(self) -> int:
        return len(self.asked)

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


def _pages(session: _Pages, source: str = WFS, limits: ImportLimits = ImportLimits(), folder: Path | None = None,  # noqa: B008
           tmp: Path | None = None):
    return _service_pages(source, folder or (tmp or Path("/nonexistent")) / "pages", session, limits,
                          deadline=float("inf"), beat=lambda _: None)


def _hits(number: int) -> tuple[int, bytes]:
    return 200, f'<wfs:FeatureCollection xmlns:wfs="http://www.opengis.net/wfs/2.0" numberMatched="{number}"/>'.encode()


# --- Paging through a WFS --------------------------------------------------------------------------------------------


def test_a_wfs_is_paged_by_startindex_until_its_number_is_read(tmp_path: Path) -> None:
    session = _Pages({"0": _features(0, 2), "2": _features(2, 2), "4": _features(4, 1)}, _hits(5))
    files, size, matched, features, page_size = _pages(session, tmp=tmp_path)
    assert (matched, features, page_size, len(files)) == (5, 5, 2, 3)
    assert all(file.suffix == ".json" for file in files) and size == sum(file.stat().st_size for file in files)
    assert "RESULTTYPE=hits" in session.asked[0] and "OUTPUTFORMAT" not in session.asked[0].upper()
    assert [dict(split_query(url)[1]).get("STARTINDEX") for url in session.asked[1:]] == ["0", "2", "4"]
    _complete(matched, features, page_size)


def test_without_a_number_the_pages_end_with_a_short_one_and_an_empty_one_is_dropped(tmp_path: Path) -> None:
    session = _Pages({"0": _features(0, 2), "2": _features(2, 2), "4": _features(4, 0)})
    files, _, matched, features, page_size = _pages(session, tmp=tmp_path)
    assert (matched, features, len(files)) == (None, 4, 2)
    _complete(matched, features, page_size)


def test_a_wfs_without_pages_is_one_request(tmp_path: Path) -> None:
    source = WFS.replace("&COUNT=2", "")
    session = _Pages({source: _features(0, 3)}, _hits(3))
    files, _, matched, features, page_size = _pages(session, source, tmp=tmp_path)
    assert (matched, features, page_size, len(files)) == (3, 3, None, 1)
    assert "STARTINDEX" not in session.asked[1]


def test_a_gml_page_is_counted_by_its_members(tmp_path: Path) -> None:
    session = _Pages({"0": (FIXTURES / "page.gml").read_bytes()}, _hits(2))
    files, _, matched, features, _ = _pages(session, tmp=tmp_path)
    assert (matched, features, [file.suffix for file in files]) == (2, 2, [".gml"])


def test_ogc_api_features_follows_its_next_links_and_reads_its_number_from_the_first_page(tmp_path: Path) -> None:
    second = "https://example.org/ogc/collections/seen/items?limit=2&offset=2"
    session = _Pages({OAPIF: (FIXTURES / "oapif-items.json").read_bytes(),
                      second: (FIXTURES / "oapif-items-last.json").read_bytes()})
    files, _, matched, features, page_size = _pages(session, OAPIF, tmp=tmp_path)
    assert (matched, features, page_size, len(files)) == (3, 3, 2, 2)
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


def test_a_feature_twice_is_an_unstable_order(tmp_path: Path) -> None:
    session = _Pages({"0": _features(0, 2), "2": _features(1, 2)})
    with pytest.raises(ImportFailed, match="paging_unstable"):
        _pages(session, tmp=tmp_path)


def test_features_without_ids_are_not_compared(tmp_path: Path) -> None:
    session = _Pages({"0": _features(0, 2, ids=False), "2": _features(0, 1, ids=False)})
    assert _pages(session, tmp=tmp_path)[3] == 3


def test_the_time_limit_ends_the_pages(tmp_path: Path) -> None:
    session = _Pages({"0": _features(0, 2)})
    with pytest.raises(ImportFailed, match="time_limit"):
        _service_pages(WFS, tmp_path / "pages", session, ImportLimits(), deadline=0.0, beat=lambda _: None)


@pytest.mark.parametrize(("matched", "features", "page_size", "code"), [
    (None, 0, 2, "no_features"),
    (5, 4, 2, "paging_unstable"),
    (5, 6, 2, "paging_unstable"),
    (None, 1000, 1000, "truncated"),
    (None, 3, None, None),
    (None, 999, 1000, None),
    (1000, 1000, 1000, None),
])
def test_the_pages_are_complete_only_with_the_number_the_service_named(
        matched: int | None, features: int, page_size: int | None, code: str | None) -> None:
    if code is None:
        _complete(matched, features, page_size)
    else:
        with pytest.raises(ImportFailed, match=code):
            _complete(matched, features, page_size)


# --- What a page may hold --------------------------------------------------------------------------------------------


@pytest.mark.parametrize(("body", "detail"), [
    ((FIXTURES / "page-entity.gml").read_bytes(), "head:doctype"),
    (b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY e "x">]><FeatureCollection/>', "head:doctype"),
    ((FIXTURES / "exception.xml").read_bytes(), "head:exception"),
    (b"<FeatureCollection><member>", "head:xml"),
    (b'{"type": "Feature"}', "head:json"),
    (b"{", "head:json"),
    (b"<html><body>Wartung</body></html>", "head:xml"),
])
def test_a_page_that_is_no_collection_or_names_an_entity_is_a_format_error(
        tmp_path: Path, body: bytes, detail: str) -> None:
    page = tmp_path / "page.part"
    page.write_bytes(body)
    with pytest.raises(ImportFailed) as caught:
        _read_page(page)
    assert caught.value.code == "format_error" and caught.value.detail == (detail,)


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


@needs_tools
def test_a_service_is_imported_into_tiles(tmp_path: Path) -> None:
    session = _Pages({"0": _features(0, 2), "2": _features(2, 2), "4": _features(4, 1)}, _hits(5))
    result = run_import(_job(tmp_path), fetch=_no_file, pages=lambda url: session)
    assert result["outcome"] == "passed" and result["features"] == 5
    assert not (tmp_path / "pages").exists() and not (tmp_path / "pages.gpkg").exists()
