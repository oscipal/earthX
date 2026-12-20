"""The core of the table trials (A21b, A21c ``a21-probe``): counts of one table, the keys a set lacks per period, the
form of a refused file (F36, F38), the cause of repeated keys (F37), the check of the import (F43) and the file the child
reads. Synthetic tables only; keys start with ``99``."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from earthx.processing.table_keys import BoundaryKeys
from earthx.processing.table_trial import (
    JOB_NAME,
    SOURCE_NAME,
    describe,
    grid_form,
    run_trial_file,
    sheet_forms,
    text_form,
)
from earthx.processing.vector_import import ImportFailed
from tests.earthx.processing.tables import FIXTURES, NAMES, districts, states

#: Twelve districts in three years; ``99012`` has values only in the first year, the set of 2025 lacks it.
SERIES = "Kreis;Jahr;Merkmal;Einheit;Wert\r\n" + "".join(
    f"99{i:03d};{year};Einwohner;Anzahl;{1000 + i}\r\n"
    for year in (2019, 2021, 2023) for i in range(1, 13) if not (i == 12 and year > 2019)
)


def test_the_keys_a_set_lacks_are_counted_per_period_oldest_first() -> None:
    match = describe(SERIES.encode(), "DE", [districts("2025-12-31", drop=1)])["match"]
    assert match["note"] is None and match["matched"] == 11
    assert match["missing"] == [round(1 / 12, 4), 0.0, 0.0]


def test_a_set_that_holds_every_key_lacks_none() -> None:
    match = describe(SERIES.encode(), "DE", [districts("2025-12-31")])["match"]
    assert match["missing"] == [0.0, 0.0, 0.0]


def test_a_table_of_one_period_or_without_a_match_counts_nothing() -> None:
    one = describe((FIXTURES / "xlsx_kreise.xlsx").read_bytes(), "DE", [districts()])
    assert (one["periods"] > 1) == ("missing" in one["match"]) and one["format"] == "xlsx"
    single = "Kreis;Wert\r\n" + "".join(f"99{i:03d};{i}\r\n" for i in range(1, 13))
    assert "missing" not in describe(single.encode(), "DE", [districts()])["match"]
    assert "match" not in describe(SERIES.encode(), "DE", None)


def test_a_file_that_is_no_table_names_its_format_and_code() -> None:
    found = describe(b"<html><body>portal</body></html>", "DE", [districts()])
    assert (found["outcome"], found["code"], found["format"]) == ("failed", "not_a_table", "csv")


def _job(workdir: Path, sets: Path | None, country: str = "DE") -> None:
    (workdir / JOB_NAME).write_text(json.dumps({"source": "https://stat.example.org/t.csv", "country": country,
                                                "max_bytes": 1000, "sets": str(sets) if sets else None}))


def _area_sets(path: Path, *sets: BoundaryKeys) -> Path:
    """The sets in the shape the worker's import writes: name, km², extent per key."""
    path.write_text(json.dumps([
        {"set_id": s.set_id, "stand": s.stand,
         "keys": {key: [name, 10.0 + i, 9.0 + i, 50.0, 9.5 + i, 50.5] for i, (key, name) in enumerate(s.keys.items())}}
        for s in sets]))
    return path


def test_the_child_core_fetches_describes_checks_and_deletes_the_table(tmp_path: Path) -> None:
    sets = _area_sets(tmp_path / "sets.json", districts("2025-12-31"))
    workdir = tmp_path / "w"
    workdir.mkdir()
    _job(workdir, sets)
    asked = []

    def fetch(url: str, target: Path, max_bytes: int) -> tuple[int, str | None]:
        asked.append((url, max_bytes))
        target.write_bytes(SERIES.encode())
        return target.stat().st_size, "text/csv; charset=utf-8"

    result = run_trial_file(workdir, fetch=fetch)
    assert asked == [("https://stat.example.org/t.csv", 1000)]
    assert (result["media"], result["match"]["set"], result["regions"]) == ("text/csv", "de-district", 12)
    assert result["read_seconds"] >= 0 and not (workdir / SOURCE_NAME).exists()
    # F43: the check of the import ran on the table, and its file of values is gone again.
    checked = result["import"]
    assert checked["check"] == "ok" and checked["measures_kept"] == 1 and checked["values_kb"] > 0
    assert sorted(p.name for p in workdir.iterdir()) == [JOB_NAME]
    text = json.dumps(result)
    assert "99001" not in text and "example.org" not in text and "kreis" not in text.lower()


def test_a_failed_fetch_leaves_no_file(tmp_path: Path) -> None:
    _job(tmp_path, None)

    def fetch(url: str, target: Path, max_bytes: int) -> tuple[int, str | None]:
        target.write_bytes(b"part")
        raise ImportFailed("too_large")

    with pytest.raises(ImportFailed):
        run_trial_file(tmp_path, fetch=fetch)
    assert not (tmp_path / SOURCE_NAME).exists()


def test_a_table_that_does_not_match_names_the_note_as_its_check_and_none_without_sets() -> None:
    text = "Kreis;Wert\r\n" + "".join(f"99{i:03d};{i}\r\n" for i in range(1, 13))
    lacking = districts("2025-12-31", drop=6)
    found = describe(text.encode(), "DE", [lacking], "district", {(lacking.set_id, lacking.stand): {}})
    assert found["import"] == {"check": "keys_unmatched"}
    assert "import" not in describe(text.encode(), "DE", [lacking], "district")


def test_a_matched_table_without_extents_fails_the_check_as_no_extent() -> None:
    text = "Kreis;Wert\r\n" + "".join(f"99{i:03d};{i}\r\n" for i in range(1, 13))
    keys = districts("2025-12-31")
    assert describe(text.encode(), "DE", [keys], "district", {})["import"]["check"] == "no_extent"


def test_a_key_that_repeats_with_the_same_cells_is_a_copy() -> None:
    text = "Kreis;Wert\r\n" + "".join(f"99{i:03d};{i}\r\n" for i in range(1, 13)) + "99001;1\r\n"
    found = describe(text.encode(), "DE", [districts()])
    assert found["repeats"] == "copy"
    assert describe(SERIES.encode(), "DE", None)["repeats"] in (None, "periods")


#: The shape GENESIS gives a CSV in the trial: two lines of head, key and name in one cell, a rule and a note below.
GENESIS_LIKE = ("GENESIS-Tabelle: Probe\r\nEinwohner: Kreise, Stichtag\r\n;;Stichtag\r\n;;31.12.2023\r\n"
                + "".join(f"99{i:03d} Kreis {i};;{1000 + i}\r\n" for i in range(1, 13))
                + "__________\r\n(C)opyright Probe\r\n")


def test_the_form_of_a_text_table_counts_head_foot_rules_and_the_kind_of_each_column() -> None:
    form = text_form(GENESIS_LIKE.encode())
    assert (form["delimiter"], form["rows"], form["width"], form["head"], form["foot"]) == ("semicolon", 18, 3, 2, 2)
    assert form["rules"] == 1 and form["single"] == 4 and form["key_name_column"] == [0, 12]
    assert form["key_column"] is None  # values of four digits are no key
    assert form["columns"][0] == {"blank": 2, "key_name": 12} and form["columns"][2]["number"] == 12
    assert "Kreis" not in json.dumps(form) and "99001" not in json.dumps(form)


def test_a_refused_text_file_carries_its_form_and_a_page_none() -> None:
    found = describe("Wort Wort\nnoch ein Wort\n".encode(), "DE", [districts()])
    assert found["outcome"] == "failed" and found["form"]["delimiter"] == "semicolon"
    assert found["form"]["width"] == 1 and "Wort" not in json.dumps(found)
    assert "form" not in describe(b"<html><body>portal</body></html>", "DE", [districts()])


def test_the_form_of_a_workbook_is_given_per_visible_sheet() -> None:
    form = sheet_forms((FIXTURES / "xlsx_kreise.xlsx").read_bytes())
    assert len(form["sheets"]) >= 1
    assert any(sheet.get("key_column") for sheet in form["sheets"])
    assert sheet_forms(b"PK\x03\x04 broken") == {"error": "xlsx_invalid"}
    assert "kreis" not in json.dumps(form).lower()


def test_a_form_of_nothing_or_of_blank_rows_has_no_width() -> None:
    assert grid_form([]) == {"rows": 0, "width": 0}
    assert grid_form([["", " "], []]) == {"rows": 2, "width": 0}
    assert text_form(b"%PDF-1.7") == {"error": "not_a_table"}


def test_the_rows_of_a_keyed_table_are_counted_by_hit_or_class_of_miss() -> None:
    # Twelve districts, the set lacks the last; a state row and a Regierungsbezirk (three digits, A21f) beside them.
    text = "Kreis;Wert\r\n99;1\r\n991;7\r\n" + "".join(f"99{i:03d};{i}\r\n" for i in range(1, 13))
    found = describe(text.encode(), "DE", [districts("2025-12-31", drop=1)], "district")
    # F40: the row of a level that rests is no miss and counted apart.
    assert found["misses"] == {"title_level": "district", "rows": 14, "hit": 11, "resting": 1,
                               "top": [["level_mismatch", 1], ["not_in_set", 1]]}
    assert "99001" not in json.dumps(found)


def test_a_key_of_the_level_the_set_lacks_is_not_in_set_and_a_level_without_a_set_is_unbuilt() -> None:
    text = "Kreis;Wert\r\n" + "".join(f"99{i:03d};{i}\r\n" for i in range(1, 13))
    lacking = describe(text.encode(), "DE", [districts("2025-12-31", drop=2)], "district")["misses"]
    assert lacking["hit"] == 10 and dict(lacking["top"]) == {"not_in_set": 2}
    unbuilt = describe(text.encode(), "DE", [states()], None)["misses"]
    assert unbuilt["hit"] == 0 and dict(unbuilt["top"]) == {"level_unbuilt": 12}


def test_the_names_of_a_table_are_counted_by_hit_suffix_umlaut_or_absent() -> None:
    names = [f"{name}kreis" for name in NAMES]
    rows = names[:8] + [f"Landkreis {names[8]}", names[9].replace("u", "ue", 1) if "u" in names[9] else names[9],
                        "Nirgendwo", names[11]]
    text = "Gebiet;Wert\r\n" + "".join(f"{name};{i}\r\n" for i, name in enumerate(rows, start=1))
    misses = describe(text.encode("utf-8"), "DE", [districts()], "district")["misses"]
    top = dict(misses["top"])
    assert misses["rows"] == 12 and top.get("suffix") == 1 and top.get("absent") == 1
    assert misses["hit"] + sum(top.values()) == 12


def test_misses_name_no_class_without_a_set_of_the_country() -> None:
    text = "Kreis;Wert\r\n" + "".join(f"99{i:03d};{i}\r\n" for i in range(1, 13))
    misses = misses_of(text, [])
    assert misses == {"title_level": None, "rows": 12, "hit": 0, "resting": 0, "top": [["no_boundaries", 12]]}


def misses_of(text: str, sets: list) -> dict:
    from earthx.processing.table_formats import read_table
    from earthx.processing.table_trial import misses

    return misses(read_table(text.encode(), country="DE"), sets, None)


@pytest.mark.parametrize(
    ("data", "kind"),
    [(b"", "empty"), (b"<!DOCTYPE html><html>", "html"), (b"\xef\xbb\xbf<?xml version='1.0'?>", "xml"),
     (b'{"error": 1}', "json"), (b"PK\x03\x04", "zip"), (b"%PDF-1.7", "pdf"), (b"Kein Zugriff", "text"),
     (b"\x00\x01\x02", "binary")],
)
def test_what_a_refused_file_looks_like_is_a_kind_and_never_its_content(data: bytes, kind: str) -> None:
    from earthx.processing.table_trial import looks

    assert looks(data) == kind


def test_an_empty_answer_is_its_own_code_and_a_page_says_it_looks_like_html() -> None:
    assert describe(b"", "DE", None) == {"bytes": 0, "format": "-", "outcome": "failed", "code": "empty_file",
                                         "looks": "empty"}
    page = describe(b"<html><body>Fehler</body></html>", "DE", None)
    assert page["outcome"] == "failed" and page["looks"] == "html" and "Fehler" not in json.dumps(page)


def test_a_name_with_ue_for_an_umlaut_is_its_own_class() -> None:
    from earthx.processing.table_keys import BoundaryKeys

    official = {f"99{i:03d}0000000": f"Mühl{chr(96 + i)}feld" for i in range(1, 13)}
    written = [f"Muehl{chr(96 + i)}feld" for i in range(1, 7)] + [f"Mühl{chr(96 + i)}feld" for i in range(7, 13)]
    text = "Gebiet;Wert\r\n" + "".join(f"{name};{i}\r\n" for i, name in enumerate(written, start=1))
    misses = describe(text.encode("utf-8"), "DE", [BoundaryKeys("de-district", "DE", "district", "2025-12-31",
                                                                official)], "district")["misses"]
    assert misses["hit"] == 6 and misses["top"] == [["umlaut", 6]]
