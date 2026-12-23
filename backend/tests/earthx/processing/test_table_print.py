"""The layout print of a table (A28; plan docs/plans/anzeige/a28-leserezepte.md §2): readable, the same for every file
of one layout, unmoved by new rows, years and areas, changed by a new measure. Synthetic tables only (adr/0002)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from earthx.processing.table_import import JOB_NAME, PRINT_NAME, run_table_import
from earthx.processing.table_print import (
    LAYOUT_CODES,
    MAX_PRINT_CHARS,
    grid_print,
    layout_print,
    normal_cell,
    sheet_of,
)
from earthx.processing.vector_import import ImportFailed
from tests.earthx.processing.tables import NAMES, districts, workbook


def _wide(years: tuple[int, ...] = (2022, 2023), areas: int = 12, measures: tuple[str, ...] = ("Einwohner",)) -> bytes:
    """A wide table with a preamble, a head of measures over years and areas as rows."""
    head1 = ";".join(["", ""] + [m for m in measures for _ in years])
    head2 = ";".join(["", ""] + [str(y) for _ in measures for y in years])
    rows = ["Tabelle 12345-0001: Bevölkerung nach Kreisen", "Gebietsstand: 31.12.2023", "", head1, head2]
    for i in range(1, areas + 1):
        rows.append(";".join([f"99{i:03d}", f"Kreis {i}"] + [str(100 * i + j) for j in range(len(years) * len(measures))]))
    return "\n".join(rows).encode("utf-8")


def _print(data: bytes, **kwargs: object) -> str:
    return layout_print(data, country="DE", **kwargs)


def test_the_print_is_readable_and_names_no_value_key_or_preamble() -> None:
    printed = _print(_wide())
    assert printed == "v1 DE csv-semicolon\nhead _ | einwohner\nhead _ | <p>\nbody n t n"
    for told in ("99001", "Kreis 1", "100", "12345", "Gebietsstand", "Tabelle"):
        assert told.lower() not in printed


def test_new_rows_areas_and_years_leave_the_print_as_it_is() -> None:
    first = _print(_wide())
    assert _print(_wide(areas=40)) == first
    assert _print(_wide(years=(2021, 2022, 2023, 2024))) == first
    assert _print(_wide(years=(2023,))) == first


def test_a_new_or_renamed_measure_changes_the_print() -> None:
    first = _print(_wide())
    assert _print(_wide(measures=("Einwohner", "Fläche"))) != first
    assert _print(_wide(measures=("Haushalte",))) != first


def test_a_year_in_a_head_text_and_a_year_as_a_row_are_periods() -> None:
    text = "Kreis;Name;Bevölkerung am 31.12.2023\n" + "\n".join(f"99{i:03d};K {i};{i}" for i in range(1, 13))
    newer = text.replace("31.12.2023", "31.12.2024")
    assert _print(text.encode()) == _print(newer.encode())
    assert "bevolkerung am <p>" in _print(text.encode())
    long = "Jahr;Kreis;Wert\n" + "\n".join(f"{y};99{i:03d};{i}" for y in (2022, 2023) for i in range(1, 13))
    longer = "Jahr;Kreis;Wert\n" + "\n".join(f"{y};99{i:03d};{i}" for y in (2021, 2022, 2023) for i in range(1, 13))
    assert _print(long.encode()) == _print(longer.encode())
    assert _print(long.encode()).endswith("head jahr | kreis | wert\nbody n")


@pytest.mark.parametrize(("text", "normal"), [
    ("  Bevölkerung  insgesamt ", "bevolkerung insgesamt"),
    ("2019/20", "<p>"),
    ("Mai 2024", "<p>"),
    ("2024-05-01", "<p>"),
    ("Fläche in km²", "flache in km#"),
    ("siehe https://stat.example.org/x?id=1", "siehe <link>"),
    ("a | b", "a / b"),
    ("", "_"),
    ("x" * 60, "x" * 40),
])
def test_a_cell_in_its_normal_form(text: str, normal: str) -> None:
    assert normal_cell(text) == normal


def test_a_title_or_a_blank_row_ends_the_head() -> None:
    long_title = "Bevölkerung der Kreise am Jahresende nach Geschlecht und Alter"
    text = f"{long_title}\nKreis;Name;Einwohner\n" + "\n".join(f"99{i:03d};K {i};{i}" for i in range(1, 13))
    assert _print(text.encode()) == "v1 DE csv-semicolon\nhead kreis | name | einwohner\nbody n t n"


def test_a_file_without_numbers_has_no_head_and_body_none() -> None:
    assert _print("Kreis;Name\nA;B\nC;D".encode()) == "v1 DE csv-semicolon\nbody none"


def test_a_genesis_frame_is_named_and_its_foot_is_not_in_the_print() -> None:
    rows = ["Statistik", "Tabelle", "Kreis;Name;Einwohner"] + [f"99{i:03d};K {i};{i}" for i in range(1, 13)]
    rows += ["__________", "(C) Amt", "Stand: heute"]
    printed = _print("\n".join(rows).encode())
    assert printed.splitlines()[0] == "v1 DE csv-semicolon genesis"
    assert "amt" not in printed and "stand" not in printed


def test_a_delimiter_names_the_format() -> None:
    text = "Kreis,Name,Einwohner\n" + "\n".join(f"99{i:03d},K {i},{i}" for i in range(1, 13))
    assert _print(text.encode()).splitlines()[0] == "v1 DE csv-comma"
    assert layout_print(text.encode(), country="CH").startswith("v1 CH csv-comma")


def test_a_workbook_prints_the_sheet_it_is_asked_for_with_its_name() -> None:
    cover = [["Statistischer Bericht"], ["Inhalt"]]
    data_sheet = [["Kreis", "Name", "Einwohner"]] + [[f"99{i:03d}", f"{n}kreis", 1000 * i] for i, n in enumerate(NAMES, 1)]
    data = workbook([("Deckblatt", cover), ("Tabelle 2023", data_sheet)])
    assert _print(data, sheet=2) == "v1 DE xlsx\nsheet tabelle <p>\nhead kreis | name | einwohner\nbody n t n"
    assert _print(data, sheet=0).startswith("v1 DE xlsx\nsheet deckblatt")
    assert _print(data, sheet=9).startswith("v1 DE xlsx\nsheet deckblatt")
    newer = workbook([("Deckblatt", cover), ("Tabelle 2024", data_sheet)])
    assert _print(newer, sheet=2) == _print(data, sheet=2)


def test_px_and_jsonstat_print_their_first_line_alone() -> None:
    assert _print(b'{"version": "2.0"}') == "v1 DE jsonstat"
    assert _print(b'CHARSET="ANSI";\nSTUB="Kreis";\nDATA=\n1 2;\n') == "v1 DE px"


def test_a_print_beyond_the_limit_is_its_first_line_and_too_long() -> None:
    heads = [";".join(["Kreis", "Name"] + [f"Ebene {chr(65 + r)} Merkmal {chr(65 + c % 26)}{'x' * c}" for c in range(40)])
             for r in range(8)]
    rows = heads + [";".join([f"99{i:03d}", f"K {i}"] + ["1"] * 40) for i in range(1, 13)]
    printed = _print("\n".join(rows).encode())
    assert printed == "v1 DE csv-semicolon\ntoo_long"
    wide = grid_print([[f"t{i}" if i % 2 else "5" for i in range(80)]], country="DE", fmt="csv-semicolon")
    assert len(wide) <= MAX_PRINT_CHARS and wide.endswith("…")


def test_bytes_that_are_no_grid_are_refused_as_the_reader_would() -> None:
    with pytest.raises(ImportFailed) as failed:
        _print(b"<html><body>nothing</body></html>")
    assert failed.value.code == "not_a_table"


def test_the_sheet_of_a_failure_is_read_from_its_details() -> None:
    assert sheet_of(("cause:no-values", "cols:3", "sheet:4", "sheets:9")) == 4
    assert sheet_of(("sheet:x",)) == 0 and sheet_of(()) == 0


def test_the_layout_codes_are_those_of_the_plan() -> None:
    assert LAYOUT_CODES == {"no_region_key", "layout_unknown", "key_breakdown", "extra_dimension", "key_duplicate",
                            "too_few_areas", "keys_unmatched"}


# --- the core writes it -----------------------------------------------------------------------------------------------


def _run(tmp_path: Path, data: bytes, *, sets: bool = True) -> dict:
    path = tmp_path / "sets.json"
    keys = districts("2023-12-31")
    path.write_text(json.dumps([{"set_id": keys.set_id, "stand": keys.stand,
                                 "keys": {k: [n, 10.0, 9.0, 50.0, 9.5, 50.5] for k, n in keys.keys.items()}}]))
    (tmp_path / JOB_NAME).write_text(json.dumps({"source": "https://stat.example.org/t.csv", "country": "DE",
                                                 "max_bytes": 10**6, "sets": str(path) if sets else None}))

    def fetch(url: str, target: Path, max_bytes: int) -> tuple[int, str | None]:
        target.write_bytes(data)
        return len(data), "text/csv"

    return run_table_import(tmp_path, fetch=fetch, seed="v1")


def test_a_refusal_of_the_reader_for_its_layout_leaves_the_print_beside_the_code(tmp_path: Path) -> None:
    rows = ["Kreis;Name;Geschlecht;Einwohner"]
    for i in range(1, 13):
        rows += [f"99{i:03d};K {i};{sex};{i + n}" for n, sex in enumerate(("männlich", "weiblich"))]
    with pytest.raises(ImportFailed) as failed:
        _run(tmp_path, "\n".join(rows).encode())
    assert failed.value.code == "key_breakdown"
    assert (tmp_path / PRINT_NAME).read_text(encoding="utf-8") == (
        "v1 DE csv-semicolon\nhead kreis | name | geschlecht | einwohner\nbody n t n")


def test_a_refusal_for_another_reason_leaves_no_print(tmp_path: Path) -> None:
    with pytest.raises(ImportFailed):
        _run(tmp_path, b"<html><body>Fehler</body></html>")
    assert not (tmp_path / PRINT_NAME).exists()


def test_a_refusal_of_the_match_for_its_layout_has_the_print_in_the_result(tmp_path: Path) -> None:
    rows = ["Kreis;Name;Einwohner"] + [f"88{i:03d};K {i};{i}" for i in range(1, 13)]
    result = _run(tmp_path, "\n".join(rows).encode())
    assert (result["check_reason"], result["layout_print"]) == (
        "keys_unmatched", "v1 DE csv-semicolon\nhead kreis | name | einwohner\nbody n t n")


def test_a_passed_table_and_a_refusal_for_no_layout_have_no_print(tmp_path: Path) -> None:
    rows = ["Kreis;Name;Einwohner"] + [f"99{i:03d};K {i};{1000 * i}" for i in range(1, 13)]
    assert _run(tmp_path, "\n".join(rows).encode())["layout_print"] is None
    result = _run(tmp_path, "\n".join(rows).encode(), sets=False)
    assert (result["check_reason"], result["layout_print"]) == ("no_boundaries", None)


def test_the_reader_names_the_sheet_a_table_was_read_from() -> None:
    from earthx.processing.table_formats import read_table

    cover = [["Statistischer Bericht"], ["Inhalt"]]
    data_sheet = [["Kreis", "Name", "Einwohner"]] + [[f"99{i:03d}", f"{n}kreis", 1000 * i] for i, n in enumerate(NAMES, 1)]
    assert read_table(workbook([("Deckblatt", cover), ("Daten", data_sheet)]), country="DE").sheet == 2
    assert read_table(_wide(), country="DE").sheet == 0


def test_a_control_character_in_a_head_is_a_blank_and_a_cut_cell_ends_without_one() -> None:
    assert normal_cell("Ein\x00wohner\x1f") == "ein wohner"
    assert normal_cell("Bevoelkerung am Ende des Berichtsjahres in Tausend") == "bevoelkerung am ende des berichtsjahres"
    text = "Gebiet;Bevoelkerung am Ende des Berichtsjahres in Tausend\n" + "\n".join(
        f"K {i};{i}" for i in range(1, 13))
    printed = _print(text.encode())
    assert all(line == line.rstrip() and line.isprintable() for line in printed.splitlines())


def test_notes_below_the_body_are_its_foot_however_many_there_are() -> None:
    def table(notes: int) -> bytes:
        rows = ["Land,Name,Wert"] + [f"{i:02d},Land {i},{100 + i}" for i in range(1, 17)]
        return "\n".join(rows + [f"Anmerkung {n}: vorlaeufig" for n in range(notes)]).encode()

    assert _print(table(0)) == _print(table(5)) == _print(table(20))
    assert _print(table(20)).endswith("body n t n")
