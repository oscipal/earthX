"""A block of all types of a WFS in the core of a vector import (A24b; docs/plans/anzeige/a24-typwahl-wfs.md §10.3,
§10.7, F10 = 1).

The address of a block names its types in ``TYPENAMES``; the import asks for each alone. A session of pages answers from a
table per type; the merge runs only where ``ogr2ogr`` and ``tippecanoe`` are installed (A4 F1). All answers are made up.
"""

from __future__ import annotations

import csv
import json
import subprocess
from dataclasses import replace
from pathlib import Path

import pytest

from earthx.catalog.display_tiles import split_query, unquote_value
from earthx.processing.vector_import import (
    JOB_NAME,
    ONE_ANSWER_MAX,
    TYPE_COLUMN,
    ImportFailed,
    ImportLimits,
    _block_types,
    _type_source,
    run_import,
)
from tests.earthx.processing.test_vector_import_service import needs_tools

BLOCK = ("https://wfs.example.org/wfs?SERVICE=WFS&VERSION=2.0.0&REQUEST=GetFeature"
         "&TYPENAMES=bsp%3Aroads%2Cbsp%3Arivers&OUTPUTFORMAT=application%2Fjson&COUNT=2")
UNPAGED = "https://wfs.example.org/wfs?SERVICE=WFS&VERSION=1.1.0&REQUEST=GetFeature&TYPENAME=bsp:roads,bsp:rivers"


def _points(start: int, count: int, *, kind: str = "Point", n: int = 0) -> bytes:
    coordinates = {"Point": [11.0 + start / 1000, 48.0 + n / 10],
                   "LineString": [[11.0, 48.0 + n / 10], [11.1, 48.1 + n / 10]],
                   "Polygon": [[[11.0, 48.0], [11.1, 48.0], [11.1, 48.1], [11.0, 48.0]]]}[kind]
    features = [{"type": "Feature", "id": str(start + i), "properties": {"n": start + i},
                 "geometry": {"type": kind, "coordinates": coordinates}} for i in range(count)]
    return json.dumps({"type": "FeatureCollection", "features": features}).encode()


def _hits(number: int | None) -> bytes:
    value = "unknown" if number is None else str(number)
    return f'<wfs:FeatureCollection xmlns:wfs="http://www.opengis.net/wfs/2.0" numberMatched="{value}"/>'.encode()


class _Types:
    """A session of pages per type: ``(type, STARTINDEX)`` to the answer, and the number of each type."""

    def __init__(self, pages: dict[tuple[str, str], bytes], hits: dict[str, int | None]) -> None:
        self.pages, self.hits = pages, hits
        self.asked: list[str] = []

    def __enter__(self) -> _Types:
        return self

    def __exit__(self, *_: object) -> None:
        return None

    def _names(self, url: str) -> dict[str, str]:
        self.asked.append(url)
        return {key.upper(): unquote_value(value) for key, value in split_query(url)[1]}

    def get(self, url: str) -> tuple[int, bytes]:
        query = self._names(url)
        return 200, _hits(self.hits[query.get("TYPENAMES") or query["TYPENAME"]])

    def download(self, url: str, target: Path, *, max_bytes: int) -> None:
        query = self._names(url)
        body = self.pages[(query.get("TYPENAMES") or query["TYPENAME"], query.get("STARTINDEX", ""))]
        if len(body) > max_bytes:
            raise ImportFailed("too_large")
        target.write_bytes(body)


def _job(workdir: Path, source: str = BLOCK, types: object = None) -> Path:
    job = {"dataset_id": "block", "source": source, "profile": "vector-service",
           **({"types": types} if types is not None else {})}
    (workdir / JOB_NAME).write_text(json.dumps(job))
    return workdir


def _no_file(url: str, target: Path, max_bytes: int) -> int:
    raise AssertionError("a service is never fetched as a file")


def _two_types(*, rivers: str = "Point") -> _Types:
    return _Types({("bsp:roads", "0"): _points(0, 2), ("bsp:roads", "2"): _points(2, 1),
                   ("bsp:rivers", "0"): _points(0, 2, kind=rivers, n=1), ("bsp:rivers", "2"): _points(2, 2, kind=rivers, n=1),
                   ("bsp:rivers", "4"): _points(4, 0, kind=rivers, n=1)},
                  {"bsp:roads": 3, "bsp:rivers": None})


def _type_of(url: str) -> str:
    query = {key.upper(): unquote_value(value) for key, value in split_query(url)[1]}
    return query.get("TYPENAMES") or query["TYPENAME"]


# --- The address of a block is never sent as it is --------------------------------------------------------------------


def test_the_names_of_a_block_come_from_its_address_and_one_type_is_no_block() -> None:
    assert _block_types(BLOCK) == ["bsp:roads", "bsp:rivers"]
    assert _block_types(UNPAGED) == ["bsp:roads", "bsp:rivers"]
    assert _block_types(BLOCK.replace("%2Cbsp%3Arivers", "")) == []
    assert _block_types("https://example.org/ogc/collections/a/items?limit=2") == []
    assert _type_of(_type_source(BLOCK, "bsp:rivers")) == "bsp:rivers"


def test_each_type_is_asked_for_alone_with_its_own_number_and_pages(tmp_path: Path) -> None:
    session = _two_types()
    try:
        run_import(_job(tmp_path), fetch=_no_file, pages=lambda url: session)
    except ImportFailed as failed:  # without the tools (A4 F1) the pages are read all the same
        assert failed.code in ("tool_missing", "tool_failed"), failed.code
    assert [(_type_of(url), "STARTINDEX=" in url.upper(), "RESULTTYPE=" in url.upper()) for url in session.asked] == [
        ("bsp:roads", False, True), ("bsp:roads", True, False), ("bsp:roads", True, False),
        ("bsp:rivers", False, True), ("bsp:rivers", True, False), ("bsp:rivers", True, False),
        ("bsp:rivers", True, False)]
    assert not any("," in _type_of(url) for url in session.asked), "the list of a block is a join in WFS 2.0 (F10)"
    assert [url.upper().split("STARTINDEX=")[1][:1] for url in session.asked if "STARTINDEX=" in url.upper()] == [
        "0", "2", "0", "2", "4"], "each type pages from its start"


def test_the_same_ids_in_two_types_are_no_duplicates(tmp_path: Path) -> None:
    session = _two_types()
    try:
        run_import(_job(tmp_path), fetch=_no_file, pages=lambda url: session)
    except ImportFailed as failed:
        assert failed.code != "paging_unstable"


# --- The limits hold for the sum (§10.3) -----------------------------------------------------------------------------


@pytest.mark.parametrize(("limits", "code", "asked"), [
    ({"max_pages": 4}, "too_many", 6),  # two pages of roads, two of rivers; the fifth is not asked
    ({"max_service_features": 4}, "too_many", 5),  # roads 3, then the first page of rivers brings 2
    ({"max_source_bytes": 3 * len(_points(0, 2)) + 10}, "too_large", 6),  # the fourth page no longer fits
    ({"seconds": 0}, "time_limit", 1),
])
def test_the_limits_of_a_block_hold_for_all_its_types_together(
    tmp_path: Path, limits: dict[str, int], code: str, asked: int
) -> None:
    session = _two_types()
    with pytest.raises(ImportFailed) as failed:
        run_import(_job(tmp_path), fetch=_no_file, pages=lambda url: session,
                   limits=replace(ImportLimits(), **limits))
    assert failed.value.code == code and len(session.asked) == asked


def test_a_number_of_a_later_type_above_what_is_left_ends_before_its_pages(tmp_path: Path) -> None:
    session = _two_types()
    session.hits["bsp:rivers"] = 8
    with pytest.raises(ImportFailed, match="too_many"):
        run_import(_job(tmp_path), fetch=_no_file, pages=lambda url: session,
                   limits=replace(ImportLimits(), max_service_features=10))
    assert len(session.asked) == 4, "roads, then the number of rivers"


def test_a_trial_bounds_the_pages_of_the_whole_block(tmp_path: Path) -> None:
    session = _two_types()
    job = _job(tmp_path)
    (job / JOB_NAME).write_text(json.dumps({**json.loads((job / JOB_NAME).read_text()), "max_pages": 3}))
    with pytest.raises(ImportFailed, match="too_many"):
        run_import(job, fetch=_no_file, pages=lambda url: session)


# --- Each type complete, its kind of geometry, a type without pages ---------------------------------------------------


def test_a_type_with_a_gap_ends_the_whole_block(tmp_path: Path) -> None:
    session = _two_types()
    session.hits["bsp:roads"] = 4
    with pytest.raises(ImportFailed, match="paging_unstable"):
        run_import(_job(tmp_path), fetch=_no_file, pages=lambda url: session)
    assert not any(_type_of(url) == "bsp:rivers" for url in session.asked)


def test_an_empty_type_is_part_of_a_block_but_a_block_without_features_is_none(tmp_path: Path) -> None:
    empty = _Types({("bsp:roads", "0"): _points(0, 0), ("bsp:rivers", "0"): _points(0, 0)},
                   {"bsp:roads": 0, "bsp:rivers": None})
    with pytest.raises(ImportFailed, match="no_features"):
        run_import(_job(tmp_path), fetch=_no_file, pages=lambda url: empty)
    assert len(empty.asked) == 4


def test_a_type_that_names_features_but_sends_none_is_a_gap(tmp_path: Path) -> None:
    session = _Types({("bsp:roads", "0"): _points(0, 0), ("bsp:rivers", "0"): _points(0, 1)},
                     {"bsp:roads": 2, "bsp:rivers": 1})
    with pytest.raises(ImportFailed) as failed:
        run_import(_job(tmp_path), fetch=_no_file, pages=lambda url: session)
    assert failed.value.code == "paging_unstable" and "matched:2" in failed.value.detail


@needs_tools
@pytest.mark.parametrize("kind", ["Polygon", "LineString"])
def test_types_of_other_kinds_of_geometry_are_one_layer_of_mixed_geometry(tmp_path: Path, kind: str) -> None:
    # A24b F13: no longer types_mixed; points and the areas or lines of the other type in one layer.
    session = _two_types(rivers=kind)
    result = run_import(_job(tmp_path), fetch=_no_file, pages=lambda url: session)
    assert (result["outcome"], result["geometry"]) == ("passed", "mixed")
    style = json.loads((tmp_path / "style.json").read_text())
    assert style["geometry"] == "mixed" and style["classes"]["column"] == TYPE_COLUMN


@pytest.mark.parametrize(("hits", "answer", "code", "downloads"), [
    (None, 2, "paging_missing", 0),  # no number: the probe asked none either (§10.3)
    (ONE_ANSWER_MAX + 1, 2, "paging_missing", 0),
    (3, 2, "paging_missing", 1),  # the answer holds fewer than the number
    (2, 3, "paging_unstable", 1),
])
def test_a_type_without_pages_needs_a_number_that_one_answer_holds(
    tmp_path: Path, hits: int | None, answer: int, code: str, downloads: int
) -> None:
    session = _Types({("bsp:roads", ""): _points(0, answer)}, {"bsp:roads": hits, "bsp:rivers": 1})
    with pytest.raises(ImportFailed) as failed:
        run_import(_job(tmp_path, UNPAGED), fetch=_no_file, pages=lambda url: session)
    assert failed.value.code == code
    assert sum("RESULTTYPE" not in url.upper() for url in session.asked) == downloads


# --- The column earthx_type (§10.4) ----------------------------------------------------------------------------------


def _types_of(workdir: Path) -> list[tuple[str, str]]:
    out = workdir / "check.csv"
    subprocess.run(["ogr2ogr", "-f", "CSV", str(out), str(workdir / "data.fgb"), "-sql",
                    f"SELECT n, {TYPE_COLUMN} FROM data"], check=True, capture_output=True)
    with out.open(encoding="utf-8") as file:
        return [(row["n"], row[TYPE_COLUMN]) for row in csv.DictReader(file)]


@needs_tools
def test_a_block_is_one_layer_whose_features_name_their_type(tmp_path: Path) -> None:
    session = _two_types()
    result = run_import(_job(tmp_path, types={"bsp:roads": "Straßen 'alt'", "bsp:rivers": "\u0007"}),
                        fetch=_no_file, pages=lambda url: session)
    assert (result["outcome"], result["features"], result["geometry"]) == ("passed", 7, "point")
    assert result["types"] == [{"pages": 2, "read": 3, "matched": 3}, {"pages": 3, "read": 4, "matched": None}]
    assert result["detail"] == ["pages:5", "read:7", "types_empty:0"]
    assert sorted(_types_of(tmp_path)) == sorted(
        [(str(i), "Straßen 'alt'") for i in range(3)] + [(str(i), "rivers") for i in range(4)]), \
        "a label that is no printable text is the local name"


@needs_tools
def test_a_column_of_that_name_in_the_source_is_overwritten(tmp_path: Path) -> None:
    def named(start: int, count: int) -> bytes:
        document = json.loads(_points(start, count))
        for feature in document["features"]:
            feature["properties"][TYPE_COLUMN] = "from the source"
        return json.dumps(document).encode()

    session = _Types({("bsp:roads", "0"): named(0, 1), ("bsp:rivers", "0"): named(5, 1)},
                     {"bsp:roads": 1, "bsp:rivers": 1})
    run_import(_job(tmp_path), fetch=_no_file, pages=lambda url: session)
    assert sorted(_types_of(tmp_path)) == [("0", "roads"), ("5", "rivers")]


def _with(start: int, count: int, **properties: object) -> bytes:
    document = json.loads(_points(start, count))
    for index, feature in enumerate(document["features"]):
        feature["properties"].update({key: (value + index if isinstance(value, int) else value)
                                      for key, value in properties.items()})
    return json.dumps(document).encode()


@needs_tools
def test_an_integer_fid_of_each_type_stays_a_field_and_takes_no_part_in_the_labels(tmp_path: Path) -> None:
    # A GeoPackage takes an integer field fid as its FID: from 1 in each type, the second would collide (review S1).
    session = _Types({("bsp:roads", "0"): _with(0, 2, fid=1), ("bsp:rivers", "0"): _with(10, 3, fid=1)},
                     {"bsp:roads": 2, "bsp:rivers": 3})
    result = run_import(_job(tmp_path), fetch=_no_file, pages=lambda url: session)
    assert result["outcome"] == "passed" and result["features"] == 5
    assert sorted(_types_of(tmp_path)) == [("0", "roads"), ("1", "roads"), ("10", "rivers"), ("11", "rivers"),
                                           ("12", "rivers")]


@needs_tools
def test_the_type_of_each_feature_never_falls_to_the_limit_of_columns(tmp_path: Path) -> None:
    session = _Types({("bsp:roads", "0"): _with(0, 1, a="x", b="y", c="z"), ("bsp:rivers", "0"): _points(5, 1)},
                     {"bsp:roads": 1, "bsp:rivers": 1})
    job = _job(tmp_path)
    result = run_import(job, fetch=_no_file, pages=lambda url: session,
                        limits=replace(ImportLimits(), max_columns=2))
    assert result["columns_dropped"] >= 3, "n, a, b, c and earthx_type, besides a field of the ids"
    out = tmp_path / "check.csv"
    subprocess.run(["ogr2ogr", "-f", "CSV", str(out), str(tmp_path / "data.fgb")], check=True, capture_output=True)
    with out.open(encoding="utf-8") as file:
        rows = list(csv.DictReader(file))
    assert sorted(row[TYPE_COLUMN] for row in rows) == ["rivers", "roads"] and len(rows[0]) == 2


@needs_tools
def test_a_type_without_features_is_counted_apart_and_takes_no_colour(tmp_path: Path) -> None:
    # A24b F14: the empty type stays part of the block, out of legend and palette, counted without its name.
    source = BLOCK.replace("TYPENAMES=bsp%3Aroads%2Cbsp%3Arivers", "TYPENAMES=bsp%3Aroads%2Cbsp%3Alakes%2Cbsp%3Arivers")
    session = _Types({("bsp:roads", "0"): _points(0, 2), ("bsp:roads", "2"): _points(2, 0),
                      ("bsp:lakes", "0"): _points(0, 0), ("bsp:rivers", "0"): _points(0, 1, n=1)},
                     {"bsp:roads": 2, "bsp:lakes": 0, "bsp:rivers": 1})
    result = run_import(_job(tmp_path, source, types={"bsp:lakes": "Seen"}), fetch=_no_file, pages=lambda url: session)
    assert result["outcome"] == "passed" and "types_empty:1" in result["detail"]
    style = json.loads((tmp_path / "style.json").read_text())
    assert [row["value"] for row in style["classes"]["values"]] == ["roads", "rivers"]
    assert "Seen" not in json.dumps(result)


@needs_tools
def test_a_block_of_more_than_twelve_types_shares_the_twelfth_colour(tmp_path: Path) -> None:
    # A24b F16: the eleven types with the most features keep their colour, the rest share one, by count then by label.
    names = [f"bsp:t{i:02d}" for i in range(14)]
    source = BLOCK.replace("bsp%3Aroads%2Cbsp%3Arivers", "%2C".join(name.replace(":", "%3A") for name in names))
    session = _Types({(name, "0"): _points(0, 1 if i < 11 else 2, n=i) for i, name in enumerate(names)}
                     | {(name, "2"): _points(2, 0, n=i) for i, name in enumerate(names)},
                     dict.fromkeys(names, None))
    session.hits = {name: (1 if i < 11 else 2) for i, name in enumerate(names)}
    run_import(_job(tmp_path, source), fetch=_no_file, pages=lambda url: session)
    classes = json.loads((tmp_path / "style.json").read_text())["classes"]
    assert [row["value"] for row in classes["values"]] == ["t11", "t12", "t13", *[f"t{i:02d}" for i in range(8)]]
    assert classes["other"]["count"] == 3


def test_the_types_of_a_block_are_counted_up_to_the_limit_of_the_probe() -> None:
    from earthx.discovery.feature_capabilities import MAX_WHOLE_TYPES
    from earthx.processing.vector_import import MAX_BLOCK_TYPES

    assert MAX_BLOCK_TYPES == MAX_WHOLE_TYPES
