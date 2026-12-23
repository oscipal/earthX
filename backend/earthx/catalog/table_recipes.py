"""The reading recipes of statistics tables (A28; plan docs/plans/anzeige/a28-leserezepte.md §3, §5, F1–F3 = 1).

One file, ``backend/catalog/table_recipes.yaml``: a list ``recipes`` of fixed building blocks, each recipe chosen by the
layout print of a table (:mod:`earthx.processing.table_print`) and the country of its source. A recipe says only
*where* areas, head, periods and measures stand; names, units, values, keys, level, stand, decimal sign, signs and the
thresholds of the match always come from the file and the reader. It is a decision in Git like ``boundaries.yaml``
(KLAERUNGEN B13): data, never code, read with the strict loader of the registry (no tags, anchors or duplicate keys).

**A recipe:**

* ``name`` (``[a-z0-9-]{3,48}``, once in the file), ``revision`` (a whole number from 1; a change of the steps is a new
  revision, so that the imports of its print are asked for again), ``country`` (one with a boundary set);
* ``print``: the layout print, word for word as the export gives it, of a CSV file or a sheet (``v1``, at most 4096
  characters, its country that of the recipe; one recipe per print and country);
* ``steps`` (:class:`RecipeSteps`), at least ``areas``: ``transpose``, ``head``, ``areas``, ``periods``, ``measures``,
  ``fill_down``, ``sections``, ``breakdown``, ``keep``; columns count from 0, head rows from 1 at the top, a range is
  ``"<from>-<to>"`` or ``"<from>-"`` (to the end, so new years may come);
* ``note``: free text for people, at most 200 characters, no address.

A text of a step (``total``, ``equals``) is at most 80 characters and names no address. Anything else is an
:class:`~earthx.catalog.entry_files.EntryFileError` naming the place. This module imports nothing beyond the reading of
YAML, so the core of the worker (``processing``) may read it (B9).
"""

from __future__ import annotations

import re
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Any

from earthx.catalog.datasets import CATALOG_DIR
from earthx.catalog.entry_files import EntryFileError, read_yaml

__all__ = [
    "AREA_FORMS",
    "LAYOUT_CODES",
    "MAX_PRINT",
    "RECIPES_APPLIED",
    "RECIPES_FILE",
    "ColumnRange",
    "Keep",
    "RecipeSteps",
    "TableRecipe",
    "TableRecipes",
    "load_table_recipes",
    "read_table_recipes",
]

RECIPES_FILE = CATALOG_DIR / "table_recipes.yaml"
#: The codes of the reader and the match that another reading of the same file could change (plan §10, F10 = 1): only an
#: import that ended with one of them gets a layout print, is grouped by the export and may be read with a recipe.
LAYOUT_CODES = frozenset({
    "no_region_key", "layout_unknown", "key_breakdown", "extra_dimension", "key_duplicate", "too_few_areas",
    "keys_unmatched",
})
AREA_FORMS = ("key", "key_name", "name")
VALUES_ARE = ("periods", "categories")
#: The limits of the reader (plan §5.5): columns of a table, rows of a head.
MAX_COLUMN = 499
MAX_HEAD_ROWS = 8
MAX_KEEP = 3
MAX_FILL = 5
MAX_TEXT = 80
MAX_NOTE = 200
#: Whether the core applies recipes: from A28 PR 2 on. Until then the file holds none (D1, Otto 23.12.2026).
RECIPES_APPLIED = False
#: The longest print (migration 066).
MAX_PRINT = 4096
_NAME = re.compile(r"[a-z0-9-]{3,48}")
_RANGE = re.compile(r"(\d{1,3})-(\d{1,3})?")
_ADDRESS = re.compile(r"://|\bwww\.", re.IGNORECASE)
_FIRST = re.compile(r"v1 ([A-Z]{2}) (csv-semicolon|csv-comma|csv-tab|csv-pipe|xlsx)( genesis)?")
_BODY = re.compile(r"body (?:n|kn|s|p|t|b)(?: (?:n|kn|s|p|t|b))*(?: …)?")
_STEPS = ("transpose", "head", "areas", "periods", "measures", "fill_down", "sections", "breakdown", "keep")


@dataclass(frozen=True, slots=True)
class ColumnRange:
    """Columns ``first`` to ``last``, ``None`` for the end of the row."""

    first: int
    last: int | None

    def __contains__(self, column: object) -> bool:
        return isinstance(column, int) and self.first <= column and (self.last is None or column <= self.last)


@dataclass(frozen=True, slots=True)
class Keep:
    column: int
    equals: str


@dataclass(frozen=True, slots=True)
class RecipeSteps:
    """The building blocks of one recipe (plan §3.2); what is not set is read as the reader reads it."""

    area_column: int
    area_form: str
    transpose: bool = False
    head_rows: int | None = None
    period_head_row: int | None = None
    period_column: int | None = None
    no_periods: bool = False
    measure_columns: ColumnRange | None = None
    label_column: int | None = None
    value_columns: ColumnRange | None = None
    values_are: str | None = None
    fill_down: tuple[int, ...] = ()
    section_column: int | None = None
    breakdown_column: int | None = None
    breakdown_total: str | None = None
    keep: tuple[Keep, ...] = ()


@dataclass(frozen=True, slots=True)
class TableRecipe:
    name: str
    revision: int
    country: str
    print: str
    steps: RecipeSteps
    note: str = ""

    @property
    def ref(self) -> str:
        """``<name>@<revision>``, as the import stores it (migration 066)."""
        return f"{self.name}@{self.revision}"


@dataclass(frozen=True, slots=True)
class TableRecipes:
    recipes: tuple[TableRecipe, ...]
    by_print: Mapping[tuple[str, str], TableRecipe]

    def find(self, country: str, layout_print: str) -> TableRecipe | None:
        """The recipe of a print, compared as the whole text without blanks at the ends of its lines."""
        return self.by_print.get((country, normal_print(layout_print)))


def normal_print(text: str) -> str:
    return "\n".join(line.rstrip() for line in text.strip("\n").splitlines())


def _fail(where: str, problem: str) -> EntryFileError:
    return EntryFileError(f"table_recipes.yaml: {where}: {problem}")


def _whole(value: object, where: str, low: int, high: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise _fail(where, f"a whole number from {low} to {high}")
    return value


def _text(value: object, where: str, limit: int = MAX_TEXT) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > limit or not value.isprintable():
        raise _fail(where, f"a text of 1 to {limit} printable characters")
    if _ADDRESS.search(value):
        raise _fail(where, "names no address")
    return value


def _mapping(value: object, where: str, keys: Collection[str], required: Collection[str] = ()) -> Mapping[str, Any]:
    if not isinstance(value, dict) or not set(value) <= set(keys) or not set(required) <= set(value):
        raise _fail(where, f"a mapping of {', '.join(keys)}" + (f" with {', '.join(required)}" if required else ""))
    return value


def _range(value: object, where: str) -> ColumnRange:
    found = _RANGE.fullmatch(value) if isinstance(value, str) else None
    if found is None:
        raise _fail(where, 'a range of columns such as "2-9" or "2-"')
    first, last = int(found[1]), int(found[2]) if found[2] else None
    if first > MAX_COLUMN or (last is not None and not first <= last <= MAX_COLUMN):
        raise _fail(where, f"a range of columns within 0 to {MAX_COLUMN}, the first before the last")
    return ColumnRange(first, last)


def _column(value: object, where: str) -> int:
    return _whole(value, where, 0, MAX_COLUMN)


def check_print(text: object, where: str, country: str) -> str:
    """The print of a recipe, by the grammar of ``v1`` (:mod:`earthx.processing.table_print`): only of a CSV file or a
    sheet, with its body, never ``too_long``."""
    if not isinstance(text, str) or not text.strip() or len(text) > MAX_PRINT:
        raise _fail(where, f"a print of 1 to {MAX_PRINT} characters")
    lines = normal_print(text).splitlines()
    first = _FIRST.fullmatch(lines[0])
    if first is None:
        raise _fail(where, "starts with 'v1 <country> <csv-…|xlsx>[ genesis]'")
    if first[1] != country:
        raise _fail(where, f"is a print of {first[1]}, not of {country}")
    rest = lines[1:]
    if first[2] == "xlsx":
        if not rest or not rest[0].startswith("sheet ") or not rest[0][6:].strip():
            raise _fail(where, "of a workbook names its sheet on the second line")
        rest = rest[1:]
    if not rest or not _BODY.fullmatch(rest[-1]):
        raise _fail(where, "ends with the kinds of its body ('body n t …')")
    heads = rest[:-1]
    if len(heads) > MAX_HEAD_ROWS or not all(line.startswith("head ") and line[5:].strip() for line in heads):
        raise _fail(where, f"has at most {MAX_HEAD_ROWS} lines 'head …' between its first line and its body")
    if any(not line.isprintable() for line in lines):
        raise _fail(where, "holds printable characters only")
    return "\n".join(lines)


def _steps(value: object, where: str) -> RecipeSteps:
    data = _mapping(value, where, _STEPS, ("areas",))
    fields: dict[str, Any] = {}
    if "transpose" in data:
        if data["transpose"] is not True:
            raise _fail(f"{where}.transpose", "true, or left out")
        fields["transpose"] = True
    if "head" in data:
        fields["head_rows"] = _whole(_mapping(data["head"], f"{where}.head", ("rows",), ("rows",))["rows"],
                                     f"{where}.head.rows", 1, MAX_HEAD_ROWS)
    areas = _mapping(data["areas"], f"{where}.areas", ("column", "form"), ("column", "form"))
    fields["area_column"] = _column(areas["column"], f"{where}.areas.column")
    if areas["form"] not in AREA_FORMS:
        raise _fail(f"{where}.areas.form", " or ".join(AREA_FORMS))
    fields["area_form"] = areas["form"]
    if "periods" in data:
        periods = data["periods"]
        if periods == "none":
            fields["no_periods"] = True
        else:
            periods = _mapping(periods, f"{where}.periods", ("head_row", "column"))
            if len(periods) != 1:
                raise _fail(f"{where}.periods", "one of head_row or column, or 'none'")
            if "head_row" in periods:
                fields["period_head_row"] = _whole(periods["head_row"], f"{where}.periods.head_row", 1, MAX_HEAD_ROWS)
            else:
                fields["period_column"] = _column(periods["column"], f"{where}.periods.column")
    if "measures" in data:
        measures = _mapping(data["measures"], f"{where}.measures", ("columns", "label_column", "value_columns",
                                                                      "values_are"))
        if set(measures) == {"columns"}:
            fields["measure_columns"] = _range(measures["columns"], f"{where}.measures.columns")
        elif set(measures) == {"label_column", "value_columns", "values_are"}:
            fields["label_column"] = _column(measures["label_column"], f"{where}.measures.label_column")
            fields["value_columns"] = _range(measures["value_columns"], f"{where}.measures.value_columns")
            if measures["values_are"] not in VALUES_ARE:
                raise _fail(f"{where}.measures.values_are", " or ".join(VALUES_ARE))
            fields["values_are"] = measures["values_are"]
        else:
            raise _fail(f"{where}.measures", "either columns, or label_column, value_columns and values_are")
    if "fill_down" in data:
        columns = _mapping(data["fill_down"], f"{where}.fill_down", ("columns",), ("columns",))["columns"]
        if not isinstance(columns, list) or not 1 <= len(columns) <= MAX_FILL:
            raise _fail(f"{where}.fill_down.columns", f"a list of 1 to {MAX_FILL} columns")
        fields["fill_down"] = tuple(_column(c, f"{where}.fill_down.columns[{i}]") for i, c in enumerate(columns))
        if len(set(fields["fill_down"])) != len(fields["fill_down"]):
            raise _fail(f"{where}.fill_down.columns", "names a column once")
    if "sections" in data:
        fields["section_column"] = _column(
            _mapping(data["sections"], f"{where}.sections", ("column",), ("column",))["column"],
            f"{where}.sections.column")
    if "breakdown" in data:
        breakdown = _mapping(data["breakdown"], f"{where}.breakdown", ("column", "total"), ("column", "total"))
        fields["breakdown_column"] = _column(breakdown["column"], f"{where}.breakdown.column")
        fields["breakdown_total"] = _text(breakdown["total"], f"{where}.breakdown.total")
    if "keep" in data:
        keep = data["keep"]
        if not isinstance(keep, list) or not 1 <= len(keep) <= MAX_KEEP:
            raise _fail(f"{where}.keep", f"a list of 1 to {MAX_KEEP} conditions")
        conditions = []
        for i, item in enumerate(keep):
            condition = _mapping(item, f"{where}.keep[{i}]", ("column", "equals"), ("column", "equals"))
            conditions.append(Keep(_column(condition["column"], f"{where}.keep[{i}].column"),
                                   _text(condition["equals"], f"{where}.keep[{i}].equals")))
        if len({c.column for c in conditions}) != len(conditions):
            raise _fail(f"{where}.keep", "names a column once")
        fields["keep"] = tuple(conditions)
    steps = RecipeSteps(**fields)
    _consistent(steps, where)
    return steps


def _consistent(steps: RecipeSteps, where: str) -> None:
    """The roles of the columns do not overlap, and a head row named by the periods lies within the head."""
    area = steps.area_column
    values = steps.measure_columns or steps.value_columns
    if values is not None and area in values:
        raise _fail(f"{where}.areas.column", "is no column of values")
    others = {"measures.label_column": steps.label_column, "periods.column": steps.period_column,
              "sections.column": steps.section_column, "breakdown.column": steps.breakdown_column,
              **{f"keep[{i}].column": keep.column for i, keep in enumerate(steps.keep)}}
    for place, column in others.items():
        if column is None:
            continue
        if column == area:
            raise _fail(f"{where}.{place}", "is not the column of the areas")
        if values is not None and column in values:
            raise _fail(f"{where}.{place}", "is no column of values")
    if steps.period_head_row is not None and (steps.head_rows is None or steps.period_head_row > steps.head_rows):
        raise _fail(f"{where}.periods.head_row", "lies within the rows of head")
    if steps.values_are == "periods" and (steps.period_head_row is not None or steps.period_column is not None
                                          or steps.no_periods):
        raise _fail(f"{where}.periods", "is left out where the values of the measures are the periods")


def _recipe(value: object, index: int, countries: Collection[str] | None) -> TableRecipe:
    where = f"recipes[{index}]"
    data = _mapping(value, where, ("name", "revision", "country", "print", "steps", "note"),
                    ("name", "revision", "country", "print", "steps"))
    name = data["name"]
    if not isinstance(name, str) or not _NAME.fullmatch(name):
        raise _fail(f"{where}.name", "3 to 48 of a-z, 0-9 and '-'")
    where = f"recipe {name}"
    revision = _whole(data["revision"], f"{where}.revision", 1, 9999)
    country = data["country"]
    if not isinstance(country, str) or not re.fullmatch(r"[A-Z]{2}", country):
        raise _fail(f"{where}.country", "two capital letters")
    if countries is not None and country not in countries:
        raise _fail(f"{where}.country", "has no boundary set in boundaries.yaml")
    layout = check_print(data["print"], f"{where}.print", country)
    note = _text(data["note"], f"{where}.note", MAX_NOTE) if "note" in data else ""
    return TableRecipe(name, revision, country, layout, _steps(data["steps"], f"{where}.steps"), note)


def read_table_recipes(path: Path, countries: Collection[str] | None = None, *,
                       applied: bool = RECIPES_APPLIED) -> TableRecipes:
    """The recipes of ``path``, read strictly (see the module text); ``countries`` are those with a boundary set. While
    the core applies no recipe (``applied`` false, until A28 PR 2), a file with any recipe is refused after its check:
    the core would not write the recipe it tried, and ``catalog-load`` would ask for the same imports in every run (D1,
    Otto 23.12.2026)."""
    data: Any = read_yaml(path)
    if not isinstance(data, dict) or set(data) != {"recipes"} or not isinstance(data["recipes"], list):
        raise EntryFileError(f"{path.name}: one key 'recipes', a list of recipes")
    recipes = tuple(_recipe(item, i, countries) for i, item in enumerate(data["recipes"]))
    if recipes and not applied:
        raise EntryFileError(f"{path.name}: holds {len(recipes)} recipe(s), but recipes apply from A28 PR 2 on;"
                             " until then the file is 'recipes: []'")
    names: set[str] = set()
    by_print: dict[tuple[str, str], TableRecipe] = {}
    for recipe in recipes:
        if recipe.name in names:
            raise _fail(f"recipe {recipe.name}", "a second recipe of that name")
        names.add(recipe.name)
        key = (recipe.country, recipe.print)
        if key in by_print:
            raise _fail(f"recipe {recipe.name}", f"the same print as recipe {by_print[key].name}")
        by_print[key] = recipe
    return TableRecipes(recipes, MappingProxyType(by_print))


def load_table_recipes(countries: Collection[str] | None = None) -> TableRecipes:
    """The recipes of the registry's ``table_recipes.yaml``, refused while none applies (:data:`RECIPES_APPLIED`)."""
    return read_table_recipes(RECIPES_FILE, countries)
