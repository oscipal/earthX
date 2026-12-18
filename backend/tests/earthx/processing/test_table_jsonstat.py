"""JSON-stat 2.0 to table: roles, schemes of keys other than the ARS, status, shapes and limits (A21b PR 2)."""

from __future__ import annotations

import json
import time
from typing import Any

import pytest

from earthx.processing.table_jsonstat import read_jsonstat
from earthx.processing.table_keys import BoundaryKeys, match_regions
from earthx.processing.table_layout import TableLimits
from earthx.processing.vector_import import ImportFailed
from tests.earthx.processing.tables import NAMES, districts, fixture, municipalities, states, swiss


def _dataset(geo: list[str], *, time_codes: tuple[str, ...] = ("2023",), **extra: Any) -> dict[str, Any]:
    size = len(geo) * len(time_codes)
    document: dict[str, Any] = {
        "version": "2.0",
        "class": "dataset",
        "label": "Synthetisch",
        "id": ["geo", "time"],
        "size": [len(geo), len(time_codes)],
        "dimension": {
            "geo": {"label": "Gebiet", "category": {"index": geo, "label": {c: f"Gebiet {c}" for c in geo}}},
            "time": {"category": {"index": list(time_codes)}},
        },
        "value": [float(i) for i in range(size)],
    }
    document.update(extra)
    return document


def _read(document: object, country: str = "DE", limits: TableLimits | None = None):  # type: ignore[no-untyped-def]
    return read_jsonstat(json.dumps(document).encode(), country=country, limits=limits or TableLimits())


def _code(data: bytes | object, limits: TableLimits | None = None) -> str:
    with pytest.raises(ImportFailed) as failed:
        if isinstance(data, bytes):
            read_jsonstat(data, country="DE", limits=limits or TableLimits())
        else:
            _read(data, limits=limits)
    return failed.value.code


DISTRICTS = [f"99{i:03d}" for i in range(1, 13)]


def test_the_eurostat_fixture_has_nuts_keys_and_no_map_without_a_nuts_set() -> None:
    table = read_jsonstat(fixture("jsonstat_eurostat_nuts.json"), country="DE")
    assert (table.layout, table.country, table.key_form) == ("cube", "EU", "strict")
    assert (len(table.regions), table.rows_unkeyed) == (13, 1)  # EU27_2020 is no area
    assert [(m.name, m.unit, m.kind) for m in table.measures] == [
        ("Population density by NUTS 3 region (synthetic)", "Persons per square kilometre", "rate")
    ]
    assert table.periods == ("2022", "2023") and table.counts == {"value": 24, "missing": 1, "confidential": 1}
    latest = table.columns[(0, 1)]
    assert [cell.flag for cell in latest[7:9]] == ["provisional", "estimated"]
    assert match_regions(table, [districts(), states(), municipalities()]).note == "no_boundaries"


def test_german_keys_are_matched_and_a_stated_stand_is_kept() -> None:
    table = _read(_dataset(DISTRICTS))
    assert match_regions(table, [districts()]).matched == 12
    stand = _read(_dataset(DISTRICTS, note=["Gebietsstand 31.12.2022"]))
    match = match_regions(stand, [districts("2023-12-31")])
    assert (match.note, str(match.wanted)) == ("stand_missing", "2022-12-31")


@pytest.mark.parametrize(("country", "codes", "scheme"), [("AT", [f"9{i:02d}01" for i in range(1, 13)], "AT"),
                                                          ("CH", [str(9900 + i) for i in range(1, 13)], "CH")])
def test_keys_of_other_countries_keep_their_scheme(country: str, codes: list[str], scheme: str) -> None:
    document = _dataset(codes)
    document["dimension"]["geo"]["label"] = "Gemeinde"
    table = _read(document, country=country)
    assert table.country == scheme
    assert match_regions(table, [districts()]).note == "no_boundaries"
    if scheme == "CH":
        assert match_regions(table, [swiss()]).matched == 12


def test_the_role_names_the_area_dimension_and_an_unnamed_one_of_codes_is_not_an_area() -> None:
    document = _dataset(DISTRICTS)
    document["dimension"]["region"] = document["dimension"].pop("geo")
    document["id"] = ["region", "time"]
    assert _read(document).regions  # "region" is named like areas
    document["dimension"]["sex"] = {**document["dimension"].pop("region"), "label": "Sex"}
    document["id"] = ["sex", "time"]
    assert _code(document) == "no_region_key"
    document["role"] = {"geo": ["sex"]}
    assert len(_read(document).regions) == 12


def test_values_and_status_by_position_list_or_single_text() -> None:
    values = {"0": 1, "1": None, "3": "2,5", "4": float("1e300"), "5": True}
    status = {"1": "c", "2": "z"}
    table = _read(_dataset(DISTRICTS, value=values, status=status))
    column = table.columns[(0, 0)]
    assert [cell.state for cell in column[:6]] == ["value", "confidential", "not_applicable", "text", "text", "text"]
    assert [cell.state for cell in column[6:]] == ["missing"] * 6
    marked = _read(_dataset(DISTRICTS, status="p"))
    assert {cell.flag for cell in marked.columns[(0, 0)]} == {"provisional"}
    listed = _read(_dataset(DISTRICTS, status=["u"] * 12))
    assert {cell.flag for cell in listed.columns[(0, 0)]} == {"limited"}


def test_nan_is_no_value() -> None:
    data = json.dumps(_dataset(DISTRICTS)).replace("0.0,", "NaN,", 1).encode()
    assert read_jsonstat(data, country="DE").columns[(0, 0)][0].state == "missing"


def test_measures_are_the_first_combinations_and_periods_the_newest() -> None:
    document = _dataset(DISTRICTS, time_codes=tuple(f"{year}-Q1" for year in range(1960, 2020)))
    document["id"] = ["sex", "age", "geo", "time", "unit"]
    document["size"] = [3, 20, 12, 60, 1]
    document["dimension"]["sex"] = {"category": {"index": ["F", "M", "T"], "label": {"F": "Female", "M": "Male"}}}
    document["dimension"]["age"] = {"category": {"index": [f"Y{i}" for i in range(20)]}}
    document["dimension"]["unit"] = {"category": {"label": {"NR": "Number"}}}
    document["value"] = {"0": 1}
    table = _read(document)
    assert table.truncated and len(table.measures) == 30 and len(table.periods) == 50
    assert (table.measures[0].name, table.measures[0].unit) == ("Female / Y0", "Number")
    assert table.measures[20].name == "Male / Y0" and table.periods[-1] == "2019Q1"


def test_two_time_categories_of_one_period_are_duplicates() -> None:
    twice = _read(_dataset(DISTRICTS, time_codes=("2023-01", "2023M01")))
    assert twice.duplicates == 1 and match_regions(twice, [districts()]).note == "key_duplicate"


@pytest.mark.parametrize(
    "data",
    [b"{not json", b"\xff\xfe{", b"[" * 100_000 + b"]" * 100_000, b'{"a": ' * 50_000 + b"1" + b"}" * 50_000],
)
def test_no_json_and_deep_nesting_are_invalid_and_quick(data: bytes) -> None:
    started = time.monotonic()
    assert _code(data) in {"json_invalid", "json_shape"}
    assert time.monotonic() - started < 5


@pytest.mark.parametrize(
    "document",
    [
        [1, 2, 3],
        {"version": "2.0", "class": "collection", "link": {}},
        {"dataset": {"dimension": {"id": ["geo"], "size": [1]}, "value": [1]}},
        {**_dataset(DISTRICTS), "size": [11, 1]},
        {**_dataset(DISTRICTS), "value": [1.0] * 5},
        {**_dataset(DISTRICTS), "value": {"99": 1}},
        {**_dataset(DISTRICTS), "id": ["geo", "geo"]},
        {**_dataset(DISTRICTS), "dimension": {"geo": {"category": {"index": {"a": 0, "b": 5}}}}},
        {**_dataset(DISTRICTS), "value": None},
    ],
)
def test_other_json_is_of_the_wrong_shape(document: object) -> None:
    assert _code(document) == "json_shape"


def test_a_cube_beyond_the_limits_is_refused_before_any_value() -> None:
    huge = _dataset(DISTRICTS, value=[])
    huge["size"] = [100_000, 100_000]
    assert _code(huge) == "too_large"
    many = _dataset(DISTRICTS)
    many["id"] = [f"d{i}" for i in range(25)]
    many["size"] = [1] * 25
    assert _code(many) == "too_large"
    assert _code(b" " * 2048, TableLimits(max_bytes=1024)) == "too_large"


def test_a_single_category_without_index_is_read() -> None:
    document = _dataset(DISTRICTS)
    document["id"] = ["unit", "geo", "time"]
    document["size"] = [1, 12, 1]
    document["dimension"]["unit"] = {"category": {"label": {"PC": "Percentage"}}}
    table = _read(document)
    assert (table.measures[0].unit, table.measures[0].kind) == ("Percentage", "rate")


def test_area_names_without_keys_are_matched_by_name() -> None:
    names = [f"{name}kreis" for name in NAMES]
    document = _dataset(names)
    document["dimension"]["geo"]["category"]["label"] = {name: name for name in names}
    table = _read(document)
    assert table.key_form == "none"
    named = BoundaryKeys("de-district", "DE", "district", "2023-12-31", dict(districts().keys))
    assert match_regions(table, [named]).by_name


def test_a_swiss_number_outside_a_dimension_of_municipalities_is_no_key() -> None:
    document = _dataset([str(i) for i in range(1, 27)])
    document["dimension"]["geo"]["label"] = "Kanton"
    table = _read(document, country="CH")
    assert table.key_form == "none" and match_regions(table, [swiss()]).matched == 0


def test_with_a_geo_role_no_other_dimension_is_taken_as_areas() -> None:
    document = _dataset(["ZZ"])
    document["id"] = ["partner", "geo", "time"]
    document["size"] = [12, 1, 1]
    partner = [f"Z{chr(65 + i)}" for i in range(12)]
    document["dimension"]["partner"] = {"label": "Partner country/region", "category": {"index": partner}}
    document["role"] = {"geo": ["geo"]}
    document["value"] = [1.0] * 12
    assert _code(document) == "no_region_key"


@pytest.mark.parametrize("code", ["TOTAL", "EA20", "EU27_2020", "TOTAL2"])
def test_aggregates_and_words_are_no_nuts_regions(code: str) -> None:
    geo = [code, *[f"ZZ1{i:02d}" for i in range(1, 13)]]
    table = _read(_dataset(geo))
    assert table.country == "EU" and len(table.regions) == 12 and table.rows_unkeyed == 1


@pytest.mark.parametrize(
    ("value", "status", "state"),
    [("12", "c", "confidential"), (12, "c", "confidential"), ("12", "z", "not_applicable"), (10**400, None, "text")],
)
def test_a_status_wins_over_a_value_in_any_form_and_a_huge_integer_is_text(value: object, status: object, state: str) -> None:
    table = _read(_dataset(DISTRICTS, value={"0": value}, status={"0": status} if status else {}))
    assert table.columns[(0, 0)][0].state == state


@pytest.mark.parametrize(
    "document",
    [
        {**_dataset(DISTRICTS), "value": {"²": 1}},
        {**_dataset(DISTRICTS), "dimension": {"geo": {"category": {"index": {"a": 0, "b": "1"}}}, "time": {}}},
    ],
)
def test_odd_positions_and_indexes_are_of_the_wrong_shape_not_a_crash(document: object) -> None:
    assert _code(document) == "json_shape"


def test_a_file_of_many_containers_is_refused_before_parsing() -> None:
    data = b'{"class": "dataset", "x": [' + b"[]," * 200_000 + b"[]]}"
    started = time.monotonic()
    assert _code(data) == "too_large"
    assert time.monotonic() - started < 5
