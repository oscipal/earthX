"""Which tables the display queue takes (A21c; plan §8.1, §17, F30, F31, F33) and the list of statistics offices in
``display_rules.yaml``. Titles and names are invented."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from earthx.catalog.display import DISPLAY_RULES_FILE, read_display_rules
from earthx.catalog.entry_files import EntryFileError
from earthx.catalog.table_scope import TableScope, level_of, plain, publisher_name

SCOPE = TableScope.of([("DE", "district"), ("DE", "municipality"), ("DE", "state")],
                      {"src-de": "DE", "src-ch": "CH", "src-world": None}, ["Statistisches Amt Muster"])


@pytest.mark.parametrize(
    ("title", "level"),
    [
        ("Bevölkerung nach Gemeinden, Stichtag", "municipality"),
        ("Arbeitslose in Kreisen und kreisfreien Städten", "district"),
        ("Fläche der Bundesländer", "state"),
        ("Population by municipalities", "municipality"),
        ("Einwohner nach Stadtteilen und Gemeinden", "sub_municipal"),
        ("Wahlergebnis nach Regierungsbezirken", "gov_region"),
        ("Musterstadt, St: Einwohner nach Gemeinden", "one_region"),
        ("Einwohner in Musterstadt", "one_region"),
        ("Haushalte insgesamt", "none"),
        ("", "none"),
        (None, "none"),
    ],
)
def test_the_level_of_a_title_follows_the_words_of_a21_bestand(title: str | None, level: str) -> None:
    assert level_of(title) == level


def test_titles_and_names_are_compared_without_case_accents_or_double_blanks() -> None:
    assert plain("Straße ÄÖÜ") == "strasse aou"
    assert publisher_name("  Statistisches   Amt  MUSTER ") == "statistisches amt muster"
    assert publisher_name(None) == ""


@pytest.mark.parametrize(
    ("state", "source", "publisher", "title", "stop"),
    [
        ("published", "src-de", "Any Office", "Einwohner nach Gemeinden", None),
        ("not_geodata", "src-de", "Statistisches  Amt Muster", "Einwohner nach Kreisen", None),
        ("not_geodata", "src-de", "Statistische Bibliothek", "Einwohner nach Kreisen", "not_statistics"),
        ("not_geodata", "src-de", None, "Einwohner nach Kreisen", "not_statistics"),
        ("not_geodata", "src-de", "-", "Einwohner nach Kreisen", "not_statistics"),
        ("published", "src-de", "Any Office", "Haushalte insgesamt", "no_level"),
        ("published", "src-de", "Any Office", "Musterstadt, St: Einwohner nach Gemeinden", "no_level"),
        ("published", "src-de", "Any Office", "Einwohner nach Stadtteilen", "no_boundaries"),
        # A21f and A21e are not anticipated: no set for Switzerland, none for a source without a country (F31).
        ("published", "src-ch", "Any Office", "Einwohner nach Kantonen", "no_boundaries"),
        ("published", "src-world", "Any Office", "Einwohner nach Gemeinden", "no_boundaries"),
        ("published", "src-unknown", "Any Office", "Einwohner nach Gemeinden", "no_boundaries"),
    ],
)
def test_a_table_goes_with_a_level_of_a_built_set_and_hidden_ones_only_of_an_office(
    state: str, source: str, publisher: str | None, title: str, stop: str | None
) -> None:
    assert SCOPE.stop(state, source, publisher, title) == stop


def test_without_a_scope_no_table_goes() -> None:
    assert TableScope().stop("published", "src-de", "Any", "Einwohner nach Gemeinden") == "no_boundaries"
    assert TableScope().country("src-de") is None


def test_the_checkout_names_the_german_offices_as_the_harvest_spells_them_and_no_library() -> None:
    names = {publisher_name(p) for p in read_display_rules().statistics_publishers}
    assert "statistisches bundesamt" in names
    # Statistikamt Nord under its full name, as 159 hidden entries carry it (a21-probe, 20.12.2026).
    assert "statistisches amt fur hamburg und schleswig-holstein a.o.r. (statistikamt nord)" in names
    assert "statistikamt nord" not in names
    # The names the hosts of IT.NRW, Sachsen and the regional database carry (a21-probe, 20.12.2026); none by host.
    assert {"information und technik nordrhein-westfalen", "landesdatenbank nrw",
            "statistisches landesamt des freistaates sachsen",
            "statistische amter des bundes und der lander"} <= names
    assert "-" not in names and "" not in names
    assert not any("bibliothek" in name for name in names)


@pytest.mark.parametrize(
    ("value", "match"),
    [
        ("Statistisches Bundesamt", "is a list of names"),
        (["Statistisches Bundesamt", 7], "is a list of names"),
        (["   "], "is a list of names"),
        (["x" * 201], "is a list of names"),
        (["Statistisches Bundesamt", "statistisches  BUNDESAMT"], "names each office once"),
    ],
)
def test_a_wrong_list_of_offices_is_refused(tmp_path: Path, value: object, match: str) -> None:
    data = yaml.safe_load(DISPLAY_RULES_FILE.read_text(encoding="utf-8"))
    data["statistics_publishers"] = value
    path = tmp_path / "display_rules.yaml"
    path.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    with pytest.raises(EntryFileError, match=match):
        read_display_rules(path)


def test_the_list_is_a_key_the_file_must_hold(tmp_path: Path) -> None:
    data = yaml.safe_load(DISPLAY_RULES_FILE.read_text(encoding="utf-8"))
    del data["statistics_publishers"]
    path = tmp_path / "display_rules.yaml"
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    with pytest.raises(EntryFileError, match="holds exactly"):
        read_display_rules(path)
