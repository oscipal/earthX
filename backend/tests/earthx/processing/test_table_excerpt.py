"""The excerpt of an example file for ``a28-export`` (A28; plan §7.2, §7.3): counts for preamble and foot, the head,
the first and last rows and columns, masked cells. Synthetic tables only (adr/0002)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from earthx.processing.table_excerpt import (
    JOB_NAME,
    SOURCE_NAME,
    excerpt_lines,
    mask_cell,
    run_excerpt_file,
    sheet_label,
)
from earthx.processing.vector_import import ImportFailed
from tests.earthx.processing.tables import workbook


def _table(areas: int = 20, columns: int = 3) -> bytes:
    rows = ["Statistisches Amt Muster, Tabelle 12411-0015", "Quelle: https://stat.example.org/t?id=7", "",
            ";".join(["Kreis", "Name"] + [f"Merkmal {c}" for c in range(columns)])]
    rows += [";".join([f"99{i:03d}", f"Kreis {i}"] + [str(100 * i + c) for c in range(columns)])
             for i in range(1, areas + 1)]
    rows += ["", "Stand: Mai 2024, Auskunft info@amt.example.org"]
    return "\n".join(rows).encode()


@pytest.mark.parametrize(("cell", "masked"), [
    ("siehe https://stat.example.org/a?b=c", "siehe [Link]"),
    ("www.example.org/x", "[Link]"),
    ("info@amt.example.org", "[Mail]"),
    ("12411-0015", "[Code]"),
    ("d41d8cd98f00b204e9800998ecf8427e", "[Code]"),
    ("123e4567-e89b-12d3-a456-426614174000", "[Code]"),
    ("Kreis  Muster |  Nord", "Kreis Muster / Nord"),
    ("x" * 40, "x" * 31 + "…"),
    (1234.5, "1234.5"),
    ("abc123", "abc123"),
])
def test_a_cell_is_masked_and_cut(cell: object, masked: str) -> None:
    assert mask_cell(cell) == masked


def test_the_preamble_and_the_foot_are_counts_and_the_body_its_first_and_last_rows() -> None:
    lines = excerpt_lines(_table())
    text = "\n".join(lines)
    assert lines[0] == "Vorspann: 3 Zeilen; Rumpf: 20 Zeilen; Fuss: 2 Zeilen; 5 Spalten"
    assert lines[1] == "Spalte | 0 | 1 | 2 | 3 | 4"
    assert lines[2] == "K4 | Kreis | Name | Merkmal 0 | Merkmal 1 | Merkmal 2"
    assert lines[3] == "Z5 | 99001 | Kreis 1 | 100 | 101 | 102"
    assert [line.split(" | ")[0] for line in lines[3:]] == ["Z5", "Z6", "Z7", "Z8", "Z9", "Z10", "…", "Z22", "Z23",
                                                            "Z24"]
    for told in ("12411", "example.org", "Quelle", "Stand", "info@", "Statistisches Amt"):
        assert told not in text


def test_a_wide_table_shows_its_first_twelve_and_last_two_columns() -> None:
    lines = excerpt_lines(_table(areas=3, columns=30))
    assert lines[1] == "Spalte | " + " | ".join([*map(str, range(12)), "…", "30", "31"])
    assert lines[2].endswith("| Merkmal 9 | … | Merkmal 28 | Merkmal 29")


def test_a_workbook_shows_the_sheet_of_its_group_with_its_number() -> None:
    cover = [["Deckblatt"], ["https://stat.example.org"]]
    data = [["Kreis", "Einwohner"]] + [[f"99{i:03d}", 10 * i] for i in range(1, 5)]
    lines = excerpt_lines(workbook([("Deckblatt", cover), ("Daten", data)]), sheet=2)
    assert lines[:2] == ["Blatt 2 von 2", "Vorspann: 0 Zeilen; Rumpf: 4 Zeilen; Fuss: 0 Zeilen; 2 Spalten"]
    assert lines[-1] == "Z5 | 99004 | 40"
    assert excerpt_lines(workbook([("Deckblatt", cover), ("Daten", data)]), sheet=7)[0] == "Blatt 1 von 2"


def test_px_jsonstat_and_a_file_without_values_have_no_rows() -> None:
    assert excerpt_lines(b'{"version": "2.0"}') == ["PX oder JSON-stat: kein Auszug, der Abdruck ist nur die erste Zeile"]
    assert excerpt_lines("Kreis;Name\nA;B".encode()) == ["2 Zeilen, keine mit einem Wert"]
    with pytest.raises(ImportFailed):
        excerpt_lines(b"<html><body>Fehler</body></html>")


def test_the_file_is_fetched_into_the_folder_and_deleted(tmp_path: Path) -> None:
    (tmp_path / JOB_NAME).write_text(json.dumps({"source": "https://stat.example.org/t.csv", "max_bytes": 99,
                                                 "sheet": 0}))
    asked = []

    def fetch(url: str, target: Path, max_bytes: int) -> tuple[int, str | None]:
        asked.append((url, max_bytes))
        target.write_bytes(_table(areas=2))
        return target.stat().st_size, "text/csv"

    result = run_excerpt_file(tmp_path, fetch=fetch)
    assert asked == [("https://stat.example.org/t.csv", 99)] and not (tmp_path / SOURCE_NAME).exists()
    assert result["bytes"] > 0 and result["lines"][-1].startswith("Z6 | 99002")


@pytest.mark.parametrize(("cell", "masked"), [
    ("12411-01-03-4", "[Code]"),
    ("px-x-0102010000_101", "[Code]"),
    ("statistik.example.de/tabelle/7", "[Link]"),
    ("a\x00b", "a b"),
])
def test_further_codes_hosts_and_control_characters_are_masked(cell: str, masked: str) -> None:
    assert mask_cell(cell) == masked


def test_a_workbook_shows_the_sheet_the_print_names_before_the_number_of_a_detail() -> None:
    cover = [["Deckblatt"], ["Inhalt"]]
    data = [["Kreis", "Einwohner"]] + [[f"99{i:03d}", 10 * i] for i in range(1, 5)]
    book = workbook([("Deckblatt", cover), ("Inhalt", cover), ("Tabelle 2023", data)])
    assert excerpt_lines(book, label="tabelle <p>")[0] == "Blatt 3 von 3"
    assert excerpt_lines(book, sheet=2, label="fehlt")[0] == "Blatt 1 von 3"
    assert sheet_label("v1 DE xlsx\nsheet tabelle <p>\nbody n") == "tabelle <p>"
    assert sheet_label("v1 DE csv-comma\nbody n") is None
