"""CSV to grid: encoding, delimiter, limits, files that are no table (A21b, plan §5.1, §5.5)."""

from __future__ import annotations

import pytest

from earthx.processing.table_csv import decode, delimiter_of, read_csv
from earthx.processing.table_layout import TableLimits
from earthx.processing.vector_import import ImportFailed
from tests.earthx.processing.tables import fixture, text


def _code(data: bytes, **kwargs: object) -> str:
    with pytest.raises(ImportFailed) as failed:
        read_csv(data, country="DE", **kwargs)  # type: ignore[arg-type]
    return failed.value.code


def test_utf8_with_and_without_bom_and_windows_1252_are_read() -> None:
    assert "Bevölkerung" in decode(fixture("genesis_destatis_kreise.csv"))
    assert "Bevölkerung" in decode("Bevölkerung".encode())
    assert "Bevölkerung" in decode("Bevölkerung".encode("cp1252"))
    assert "Fläche in ha" in decode(fixture("genesis_bayern_gemeinden.csv"))


def test_the_older_genesis_output_in_latin_1_is_read_as_windows_1252() -> None:
    assert "Köln" in decode("Köln".encode("latin-1"))


@pytest.mark.parametrize(
    "data",
    [
        "Kreis;Wert\n".encode("utf-16"),
        b"Kreis;Wert\n99001;\x00\x00\n",
        b"Kreis;Wert\n99001;\x81\n",
    ],
)
def test_other_encodings_end_as_encoding(data: bytes) -> None:
    assert _code(data) == "encoding"


@pytest.mark.parametrize(
    "data",
    [
        b"<!DOCTYPE html><html><body>Error 404</body></html>",
        b"  \n<html lang='de'><head></head></html>",
        b'<?xml version="1.0"?><Fehler/>',
        b'{"data": [1, 2, 3]}',
        b"[1, 2, 3]",
        b"PK\x03\x04\x14\x00 a zip",
        b"%PDF-1.7",
    ],
)
def test_a_page_or_another_file_is_not_a_table(data: bytes) -> None:
    assert _code(data) == "not_a_table"


@pytest.mark.parametrize("data", [b"", b"  \r\n \r\n", b";;;\n;;;\n"])
def test_an_empty_file_is_empty(data: bytes) -> None:
    assert _code(data) == "empty"


def test_a_file_over_the_limit_is_too_large() -> None:
    assert _code(fixture("long_kreise.csv"), limits=TableLimits(max_bytes=100)) == "too_large"


def test_a_bomb_of_rows_is_too_large_before_it_is_read_on() -> None:
    bomb = ("Kreis;Wert\n" + "99001;1\n" * 50_000).encode()
    assert _code(bomb, limits=TableLimits(max_rows=1000)) == "too_large"


def test_a_row_of_many_columns_is_too_large() -> None:
    wide = (";".join(["a"] * 600) + "\n").encode()
    assert _code(wide) == "too_large"


def test_a_field_over_the_limit_of_csv_is_csv_invalid() -> None:
    assert _code(b'Kreis;Wert\n99001;"' + b"x" * 200_000 + b'"\n') == "csv_invalid"


def test_the_delimiter_comes_from_the_rows_that_carry_the_same_number_of_fields() -> None:
    # a GENESIS preamble has fewer fields than the data and decimal commas must not make the comma the delimiter
    assert delimiter_of(text("genesis_destatis_kreise.csv")) == ";"
    assert delimiter_of(text("genesis_bayern_gemeinden.csv", "cp1252")) == ";"
    assert delimiter_of(text("bfs_gemeinden.csv")) == ","
    assert delimiter_of("a\tb\tc\n1\t2\t3\n4\t5\t6\n") == "\t"
    assert delimiter_of("a|b\n1|2\n") == "|"
    assert delimiter_of("only one field\nand another\n") == ";"


def test_a_table_with_a_tab_and_a_point_decimal_is_read() -> None:
    rows = ["Kreis\tEinwohner\tFläche"] + [f"99{i:03d}\t{1000 + i}\t{i}.5" for i in range(1, 13)]
    table = read_csv("\n".join(rows).encode(), country="DE")
    assert [m.name for m in table.measures] == ["Einwohner", "Fläche"]
    assert table.columns[(1, 0)][0].value == 1.5


def test_the_number_of_cells_is_limited_not_only_the_columns_of_a_measure_grid() -> None:
    # review of A21b: 500 columns by 40 000 rows passed because only measures times periods were counted
    wide = ("Kreis;" + ";".join(f"c{i}" for i in range(50)) + "\n" + "99001;" + ";".join("1" for _ in range(50)) + "\n") * 5
    assert _code(wide.encode(), limits=TableLimits(max_cells=200)) == "too_large"
