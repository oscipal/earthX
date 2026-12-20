"""The trial of the table reader (A21b, plan §16): numbers and codes only, nothing written but ``tabellen.json``."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from earthx.jobs import table_trial
from earthx.processing import table_trial as table_core
from tests.earthx.processing.tables import FIXTURES, districts, fixture

#: What a line of the output must never carry: a key, an area name or a path of the fixtures.
FORBIDDEN = ("99001", "Alphakreis", "Alphawil", "ZZ101", "kreise.csv", "genesis_", ".px", ".xlsx", str(FIXTURES))


def _run(source: Path, out: Path, *extra: str) -> int:
    return table_trial.main(["--in", str(source), "--out", str(out), "--no-boundaries", *extra])


def test_the_fixtures_are_read_and_only_tabellen_json_is_written(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert _run(FIXTURES, tmp_path) == 0
    shown = capsys.readouterr().out
    assert sorted(path.name for path in tmp_path.iterdir()) == ["tabellen.json"]
    results = json.loads((tmp_path / "tabellen.json").read_text(encoding="utf-8"))
    tables = [path for path in FIXTURES.iterdir() if path.suffix in table_trial.SUFFIXES]
    assert len(results) == len(tables) and {item["outcome"] for item in results} == {"read"}
    assert {item["layout"] for item in results} >= {"cube", "wide"}
    assert [item["scheme"] for item in results if item["layout"] == "cube"] == ["EU", "CH"]  # a .px file is Swiss
    assert {item["scheme"] for item in results if item["layout"] != "cube"} == {"DE"}
    assert "Schlüssel strict CH" in shown and "Schlüssel strict DE" in shown
    assert [item["symbols"] for item in results if item["symbols"]] == [
        [["DATASYMBOL2", "Angabe nicht verfügbar (synthetisch)"], ["DATASYMBOLNIL", "Keine Angabe (synthetisch)"]]
    ]
    assert shown.count("Zeichen im Kopf (nicht ausgewertet): 2: DATASYMBOL2 ") == 1
    assert shown.count("Tabelle ") == len(results)
    assert not [text for text in FORBIDDEN if text in shown]


def test_a_file_that_is_no_table_ends_the_run_with_its_code_and_the_others_are_still_read(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source, out = tmp_path / "in", tmp_path / "out"
    source.mkdir(), out.mkdir()
    (source / "a.csv").write_bytes(b"<html><body>Login</body></html>")
    (source / "b.csv").write_bytes(fixture("long_kreise.csv"))
    assert _run(source, out) == 1
    shown = capsys.readouterr().out
    assert "nicht gelesen not_a_table" in shown and "Tabelle 2:" in shown and "a.csv" not in shown


def test_the_meaning_of_a_sign_is_shown_on_one_line_without_a_link(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    source, out = tmp_path / "in", tmp_path / "out"
    source.mkdir(), out.mkdir()
    px = fixture("px_bfs_gemeinden.px").replace(
        b'DATASYMBOLNIL="Keine Angabe (synthetisch)";',
        b'DATASYMBOLNIL="Siehe https://example.invalid/a?b=1 oder\n www.example.invalid\tjetzt";',
    )
    (source / "a.px").write_bytes(px)
    assert _run(source, out) == 0
    shown = capsys.readouterr().out
    assert 'DATASYMBOLNIL "Siehe [Link] oder [Link] jetzt"' in shown
    assert "example" not in shown and "\t" not in shown


@pytest.mark.parametrize("files", [[], ["notes.txt"]])
def test_a_folder_without_tables_is_refused(tmp_path: Path, files: list[str]) -> None:
    source, out = tmp_path / "in", tmp_path / "out"
    source.mkdir(), out.mkdir()
    for name in files:
        (source / name).write_text("x", encoding="utf-8")
    assert _run(source, out) == 2
    assert list(out.iterdir()) == []


def test_a_missing_folder_is_an_error_of_the_arguments(tmp_path: Path) -> None:
    with pytest.raises(SystemExit):
        _run(tmp_path / "none", tmp_path)


def test_a_table_is_matched_to_the_given_sets_and_a_missing_stand_is_named() -> None:
    data = fixture("genesis_destatis_kreise.csv")
    kept = table_trial.describe(data, "DE", [districts("2023-12-31")])["match"]
    assert (kept["note"], kept["set"], kept["stand"], kept["matched"]) == (None, "de-district", "2023-12-31", 12)
    assert kept["valued_max"] > 0 and kept["rows_other_level"] == 1
    lacking = table_trial.describe(data, "DE", [districts("2025-12-31")])["match"]
    assert (lacking["note"], lacking["wanted"], lacking["matched"]) == ("stand_missing", "2023-12-31", 0)


def test_the_numbers_of_a_result_carry_no_key_and_no_name() -> None:
    numbers = table_trial.describe(fixture("genesis_destatis_kreise.csv"), "DE", [districts("2023-12-31")])
    text = json.dumps(numbers, ensure_ascii=False)
    assert not [word for word in ("99001", "Alpha", "Kreis") if word in text]


@pytest.mark.parametrize("name", ["../x.json", "x.txt", "a/b.json", "a\\b.json"])
def test_the_result_name_cannot_leave_the_out_folder(tmp_path: Path, name: str) -> None:
    with pytest.raises(SystemExit):
        _run(FIXTURES, tmp_path, "--result", name)
    assert list(tmp_path.iterdir()) == []


def test_the_result_name_is_used(tmp_path: Path) -> None:
    assert _run(FIXTURES, tmp_path, "--result", "eigene.json") == 0
    assert [path.name for path in tmp_path.iterdir()] == ["eigene.json"]


def test_a_file_the_reader_did_not_foresee_ends_that_file_not_the_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    source, out = tmp_path / "in", tmp_path / "out"
    source.mkdir(), out.mkdir()
    (source / "a.csv").write_bytes(fixture("long_kreise.csv"))
    (source / "b.csv").write_bytes(fixture("long_kreise.csv"))
    real = table_core.read_table
    calls: list[int] = []

    def once_broken(data: bytes, **kwargs: object):  # type: ignore[no-untyped-def]
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("secret detail 99001")
        return real(data, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(table_core, "read_table", once_broken)
    assert _run(source, out) == 1
    shown = capsys.readouterr().out
    assert "crashed_RuntimeError" in shown and "secret detail" not in shown and "Tabelle 2: " in shown
    assert (out / "tabellen.json").is_file()
