"""The reader by the bytes of a file, and the cells a workbook stores as numbers (A21b PR 2)."""

from __future__ import annotations

import pytest

from earthx.processing.table_cells import Number, column_style, parse_cell
from earthx.processing.table_formats import format_of, read_table
from earthx.processing.vector_import import ImportFailed
from tests.earthx.processing.tables import FIXTURES, fixture, workbook


@pytest.mark.parametrize(
    ("name", "kind", "layout"),
    [
        ("genesis_destatis_kreise.csv", "csv", "wide"),
        ("xlsx_kreise.xlsx", "xlsx", "wide"),
        ("px_bfs_gemeinden.px", "px", "cube"),
        ("jsonstat_eurostat_nuts.json", "jsonstat", "cube"),
    ],
)
def test_each_fixture_is_read_by_its_bytes(name: str, kind: str, layout: str) -> None:
    data = (FIXTURES / name).read_bytes() if name.endswith(".xlsx") else fixture(name)
    assert format_of(data) == kind
    assert read_table(data, country="CH" if kind == "px" else "DE").layout == layout


def test_a_name_that_lies_does_not_matter() -> None:
    assert format_of(b"\xef\xbb\xbf  {\"class\": \"dataset\"}") == "jsonstat"
    assert format_of(workbook([("Daten", [["a"]])])) == "xlsx"


@pytest.mark.parametrize(
    ("data", "code"),
    [
        (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 512, "not_a_table"),
        (b"<html><body>Login</body></html>", "not_a_table"),
        (b"[1, 2]", "not_a_table"),
        (b'{"class": "bundle"}', "json_shape"),
    ],
)
def test_an_old_workbook_a_page_and_other_json_are_refused(data: bytes, code: str) -> None:
    with pytest.raises(ImportFailed) as failed:
        read_table(data, country="DE")
    assert failed.value.code == code


def test_a_stored_number_is_its_value_in_any_style() -> None:
    assert parse_cell(Number(1.234), "comma").value == pytest.approx(1.234)
    assert parse_cell(Number(1234.0), "point") == parse_cell("1234", "point")
    assert str(Number(1001.0)) == "1001" and str(Number(0.5)) == "0.5"
    assert parse_cell(Number(1e300), "comma").state == "text"
    assert parse_cell(Number(float("nan")), "comma").state == "text"


def test_stored_numbers_say_nothing_about_the_style_of_a_column() -> None:
    assert column_style([Number(1.5), Number(2.25), "3,5"], "point") == "comma"
    assert column_style([Number(1.5)], "comma") == "comma"
