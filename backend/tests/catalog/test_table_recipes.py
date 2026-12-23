"""The reading recipes of tables (A28; plan docs/plans/anzeige/a28-leserezepte.md §3, §5): the file of the registry, and
every rule of its strict reading on a copy under ``tmp_path``. Prints and words are invented (adr/0002)."""

from __future__ import annotations

import copy
from pathlib import Path

import pytest
import yaml

from earthx.catalog import table_recipes
from earthx.catalog.entry_files import EntryFileError
from earthx.catalog.table_recipes import (
    RECIPES_APPLIED,
    RECIPES_FILE,
    ColumnRange,
    load_table_recipes,
)

PRINT = "v1 DE csv-semicolon genesis\nhead _ | einwohner\nhead _ | <p>\nbody n t n"
SHEET = "v1 CH xlsx\nsheet daten <p>\nhead gemeinde | flache\nbody kn n"
RECIPE = {
    "name": "de-wide-years",
    "revision": 1,
    "country": "DE",
    "print": PRINT,
    "steps": {
        "head": {"rows": 2},
        "areas": {"column": 0, "form": "key"},
        "periods": {"head_row": 2},
        "measures": {"columns": "2-"},
        "keep": [{"column": 1, "equals": "Insgesamt"}],
    },
    "note": "Gebiete in Zeilen, Jahre in der zweiten Kopfzeile",
}


def _write(tmp_path: Path, *recipes: dict) -> Path:
    path = tmp_path / "table_recipes.yaml"
    # One copy each: a step shared by two recipes would be written as an anchor, which the loader refuses.
    text = yaml.safe_dump({"recipes": [copy.deepcopy(recipe) for recipe in recipes]}, allow_unicode=True)
    path.write_text(text, encoding="utf-8")
    return path


def read_table_recipes(path: Path, countries: set[str] | None = None) -> table_recipes.TableRecipes:
    """The loader as it reads from A28 PR 2 on, when the core applies recipes: every rule of the check."""
    return table_recipes.read_table_recipes(path, countries, applied=True)


def _changed(path: tuple, value: object) -> dict:
    data = copy.deepcopy(RECIPE)
    place = data
    for key in path[:-1]:
        place = place[key]
    if value is _DELETE:
        del place[path[-1]]
    else:
        place[path[-1]] = value
    return data


_DELETE = object()


def test_the_file_of_the_registry_loads_and_is_empty_before_pr_2() -> None:
    assert RECIPES_FILE.name == "table_recipes.yaml"
    assert load_table_recipes({"DE", "CH", "AT"}).recipes == ()


def test_before_pr_2_any_recipe_is_refused_after_its_check(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # D1 (Otto 23.12.2026): the core writes no tried recipe yet, and catalog-load would ask again in every run.
    assert RECIPES_APPLIED is False
    path = _write(tmp_path, RECIPE)
    with pytest.raises(EntryFileError, match=r"holds 1 recipe\(s\), but recipes apply from A28 PR 2 on; until then the"
                                             r" file is 'recipes: \[\]'"):
        table_recipes.read_table_recipes(path)
    monkeypatch.setattr(table_recipes, "RECIPES_FILE", path)
    with pytest.raises(EntryFileError, match="apply from A28 PR 2 on"):
        load_table_recipes()
    # The check still comes first: a broken recipe names its fault.
    with pytest.raises(EntryFileError, match="two capital letters"):
        table_recipes.read_table_recipes(_write(tmp_path, _changed(("country",), "de")))
    assert table_recipes.read_table_recipes(_write(tmp_path)).recipes == ()


def test_a_recipe_reads_with_its_steps_and_is_found_by_its_print(tmp_path: Path) -> None:
    recipes = read_table_recipes(_write(tmp_path, RECIPE, {**RECIPE, "name": "ch-sheet", "country": "CH",
                                                           "print": SHEET, "steps": {"areas": {"column": 0,
                                                                                               "form": "key_name"}}}))
    first = recipes.recipes[0]
    assert (first.ref, first.steps.head_rows, first.steps.period_head_row) == ("de-wide-years@1", 2, 2)
    assert first.steps.measure_columns == ColumnRange(2, None) and 7 in first.steps.measure_columns
    assert first.steps.keep[0].equals == "Insgesamt"
    assert recipes.find("DE", PRINT + "\n") is first
    assert recipes.find("DE", PRINT.replace("\n", "  \n")) is first
    assert recipes.find("AT", PRINT) is None and recipes.find("DE", PRINT + "\nhead x") is None
    assert recipes.find("CH", SHEET).steps.area_form == "key_name"


def test_a_long_table_with_its_measures_in_a_column_reads(tmp_path: Path) -> None:
    steps = {"areas": {"column": 1, "form": "name"}, "fill_down": {"columns": [0]},
             "measures": {"label_column": 2, "value_columns": "3-5", "values_are": "periods"},
             "breakdown": {"column": 6, "total": "Zusammen"}, "sections": {"column": 0}, "transpose": True}
    (recipe,) = read_table_recipes(_write(tmp_path, {**RECIPE, "steps": steps})).recipes
    assert (recipe.steps.values_are, recipe.steps.value_columns, recipe.steps.fill_down) == ("periods",
                                                                                           ColumnRange(3, 5), (0,))
    assert (recipe.steps.breakdown_total, recipe.steps.transpose, recipe.steps.section_column) == ("Zusammen", True, 0)
    with pytest.raises(EntryFileError, match="is left out where the values of the measures are the periods"):
        read_table_recipes(_write(tmp_path, {**RECIPE, "steps": {**steps, "periods": "none"}}))
    (plain,) = read_table_recipes(_write(tmp_path, _changed(("steps", "periods"), "none"))).recipes
    assert plain.steps.no_periods and plain.steps.period_head_row is None


@pytest.mark.parametrize(("path", "value", "message"), [
    (("name",), "De_Wide", "a-z, 0-9"),
    (("name",), "ab", "a-z, 0-9"),
    (("revision",), 0, "revision: a whole number from 1"),
    (("revision",), True, "revision: a whole number"),
    (("country",), "de", "two capital letters"),
    (("country",), "AT", "is a print of DE, not of AT"),
    (("print",), "v2 DE csv-semicolon\nbody n", "starts with 'v1"),
    (("print",), "v1 DE px", "starts with 'v1"),
    (("print",), "v1 DE csv-semicolon\ntoo_long", "ends with the kinds of its body"),
    (("print",), "v1 DE csv-semicolon\nbody none", "ends with the kinds of its body"),
    (("print",), "v1 DE xlsx\nhead a\nbody n", "names its sheet"),
    (("print",), "v1 DE csv-semicolon\nfoot a\nbody n", "lines 'head …'"),
    (("print",), "v1 DE csv-semicolon\n" + "head a\n" * 9 + "body n", "at most 8 lines"),
    (("print",), "x" * 5000, "a print of 1 to 4096"),
    (("note",), "siehe https://stat.example.org", "names no address"),
    (("note",), "x" * 201, "1 to 200"),
    (("source",), "https://stat.example.org/t.csv", "a mapping of name"),
    (("steps",), _DELETE, "with name, revision, country, print, steps"),
    (("steps", "areas"), _DELETE, "with areas"),
    (("steps", "areas", "form"), "code", "key or key_name or name"),
    (("steps", "areas", "column"), 500, "from 0 to 499"),
    (("steps", "areas", "column"), 3, "areas.column: is no column of values"),
    (("steps", "head", "rows"), 9, "head.rows: a whole number from 1 to 8"),
    (("steps", "periods"), {"head_row": 3}, "lies within the rows of head"),
    (("steps", "periods"), {"head_row": 1, "column": 1}, "one of head_row or column"),
    (("steps", "periods"), "all", "a mapping of head_row, column"),
    (("steps", "measures", "columns"), "9-2", "the first before the last"),
    (("steps", "measures", "columns"), "2,3", "a range of columns"),
    (("steps", "measures"), {"label_column": 1}, "either columns, or label_column"),
    (("steps", "keep"), [{"column": 1, "equals": "a"}, {"column": 1, "equals": "b"}], "names a column once"),
    (("steps", "keep"), [{"column": 4, "equals": "a"}], "keep[0].column: is no column of values"),
    (("steps", "keep"), [{"column": 0, "equals": "a"}], "is not the column of the areas"),
    (("steps", "keep"), [{"column": 1, "equals": "www.example.org"}], "names no address"),
    (("steps", "keep"), [], "a list of 1 to 3"),
    (("steps", "transpose"), False, "true, or left out"),
    (("steps", "fill_down"), {"columns": [1, 1]}, "names a column once"),
    (("steps", "breakdown"), {"column": 1, "total": ""}, "a text of 1 to 80"),
    (("steps", "pivot"), {"column": 1}, "a mapping of transpose"),
    (("steps", "code"), "import os", "a mapping of transpose"),
])
def test_a_recipe_that_breaks_a_rule_is_refused_naming_the_place(tmp_path: Path, path: tuple, value: object,
                                                                 message: str) -> None:
    with pytest.raises(EntryFileError, match="table_recipes.yaml") as refused:
        read_table_recipes(_write(tmp_path, _changed(path, value)))
    assert message in str(refused.value)


def test_a_second_recipe_of_a_name_or_a_print_is_refused(tmp_path: Path) -> None:
    with pytest.raises(EntryFileError, match="a second recipe of that name"):
        read_table_recipes(_write(tmp_path, RECIPE, {**RECIPE, "print": PRINT + " t"}))
    with pytest.raises(EntryFileError, match="the same print as recipe de-wide-years"):
        read_table_recipes(_write(tmp_path, RECIPE, {**RECIPE, "name": "de-other"}))


def test_a_recipe_for_a_country_without_boundaries_is_refused(tmp_path: Path) -> None:
    with pytest.raises(EntryFileError, match="has no boundary set"):
        read_table_recipes(_write(tmp_path, RECIPE), countries={"CH"})


@pytest.mark.parametrize("text", [
    "recipes: {}\n",
    "recipes: []\nmore: 1\n",
    "- a\n",
    "recipes:\n  - &a {name: x}\n  - *a\n",
    "recipes: !!python/object/apply:os.system ['true']\n",
])
def test_a_file_of_another_shape_or_with_tags_and_anchors_is_refused(tmp_path: Path, text: str) -> None:
    path = tmp_path / "table_recipes.yaml"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(EntryFileError):
        read_table_recipes(path)


def test_a_missing_file_is_refused(tmp_path: Path) -> None:
    with pytest.raises(EntryFileError, match="file not found"):
        read_table_recipes(tmp_path / "table_recipes.yaml")
