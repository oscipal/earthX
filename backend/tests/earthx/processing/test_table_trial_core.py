"""The core of the table trials (A21b, A21c ``a21-probe``): counts of one table, the keys a set lacks per period, and the
file the child reads. Synthetic tables only; keys start with ``99``."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from earthx.processing.table_trial import JOB_NAME, SOURCE_NAME, describe, read_sets, run_trial_file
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


def test_the_child_core_fetches_describes_and_deletes_the_table(tmp_path: Path) -> None:
    sets = tmp_path / "sets.json"
    keys = districts("2025-12-31")
    sets.write_text(json.dumps([{"set_id": keys.set_id, "stand": keys.stand, "keys": dict(keys.keys)}]))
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


@pytest.mark.parametrize(
    "document",
    [{}, [{"set_id": "DE-district", "stand": "2025-12-31", "keys": {}}], [{"set_id": "de-district", "keys": {}}],
     [{"set_id": "de-district", "stand": "2025-12-31", "keys": []}]],
)
def test_a_broken_sets_file_is_refused(tmp_path: Path, document: object) -> None:
    path = tmp_path / "sets.json"
    path.write_text(json.dumps(document))
    with pytest.raises((ValueError, AttributeError)):
        read_sets(path)


def test_the_rows_of_a_keyed_table_are_counted_by_hit_or_class_of_miss() -> None:
    # Twelve districts, the set lacks the last; a state row and a Regierungsbezirk (three digits, A21f) beside them.
    text = "Kreis;Wert\r\n99;1\r\n991;7\r\n" + "".join(f"99{i:03d};{i}\r\n" for i in range(1, 13))
    found = describe(text.encode(), "DE", [districts("2025-12-31", drop=1)], "district")
    assert found["misses"] == {"title_level": "district", "rows": 14, "hit": 11,
                               "top": [["level_mismatch", 1], ["level_resting", 1], ["not_in_set", 1]]}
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
    assert misses == {"title_level": None, "rows": 12, "hit": 0, "top": [["no_boundaries", 12]]}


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


def test_only_the_head_of_a_px_is_read_for_its_signs() -> None:
    from earthx.processing.table_trial import describe_head

    head = describe_head((FIXTURES / "px_bfs_gemeinden.px").read_bytes())
    # The main language only, as the reader keeps them (the fixture names a third sign in French).
    assert head["outcome"] == "head" and head["format"] == "px" and [k for k, _ in head["symbols"]] == [
        "DATASYMBOL2", "DATASYMBOLNIL"]
    assert describe_head(b"Kreis;Wert\r\n")["code"] == "not_a_table"
    assert describe_head(b"")["code"] == "empty_file"


def test_the_child_reads_only_the_head_where_the_job_says_so(tmp_path: Path) -> None:
    (tmp_path / JOB_NAME).write_text(json.dumps({"source": "https://bfs.example.org/t.px", "country": "CH",
                                                 "max_bytes": 10**6, "sets": None, "mode": "head"}))
    data = (FIXTURES / "px_bfs_gemeinden.px").read_bytes()

    def fetch(url: str, target: Path, max_bytes: int) -> tuple[int, str | None]:
        target.write_bytes(data)
        return len(data), "text/x-pc-axis"

    result = run_trial_file(tmp_path, fetch=fetch)
    assert result["outcome"] == "head" and "match" not in result


def test_a_name_with_ue_for_an_umlaut_is_its_own_class() -> None:
    from earthx.processing.table_keys import BoundaryKeys

    official = {f"99{i:03d}0000000": f"Mühl{chr(96 + i)}feld" for i in range(1, 13)}
    written = [f"Muehl{chr(96 + i)}feld" for i in range(1, 7)] + [f"Mühl{chr(96 + i)}feld" for i in range(7, 13)]
    text = "Gebiet;Wert\r\n" + "".join(f"{name};{i}\r\n" for i, name in enumerate(written, start=1))
    misses = describe(text.encode("utf-8"), "DE", [BoundaryKeys("de-district", "DE", "district", "2025-12-31",
                                                                official)], "district")["misses"]
    assert misses["hit"] == 6 and misses["top"] == [["umlaut", 6]]
