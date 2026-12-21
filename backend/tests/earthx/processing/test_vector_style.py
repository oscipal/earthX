"""``processing.vector_style``: the automatic style of a vector dataset, colours only as palette indices (adr/0039 §5.5)."""

from __future__ import annotations

import copy
import json

import pytest

from earthx.processing.vector_style import (
    CLASS_NAMES,
    PALETTE_SIZE,
    ColumnValues,
    auto_style,
    choose_class_column,
    start_colour,
    validate_style,
)


def _column(name: str, count: int = 3, each: int = 10) -> ColumnValues:
    return ColumnValues(name, {f"v{i}": each for i in range(count)})


def test_column_with_two_to_twelve_values_qualifies() -> None:
    assert choose_class_column([_column("x", 2)], 20) is not None
    assert choose_class_column([_column("x", 12)], 120) is not None


@pytest.mark.parametrize("count", [0, 1, 13])
def test_column_with_too_few_or_too_many_values_does_not_qualify(count: int) -> None:
    assert choose_class_column([_column("x", count)], max(count * 10, 10)) is None


def test_cover_below_95_percent_does_not_qualify() -> None:
    column = ColumnValues("art", {"a": 47, "b": 47})
    assert choose_class_column([column], 100) is None


def test_cover_of_exactly_95_percent_qualifies() -> None:
    column = ColumnValues("art", {"a": 50, "b": 45})
    assert choose_class_column([column], 100) is column


def test_value_longer_than_200_characters_disqualifies_the_column() -> None:
    long = ColumnValues("art", {"a": 10, "b" * 201: 10})
    ok = ColumnValues("art", {"a": 10, "b" * 200: 10})
    assert choose_class_column([long], 20) is None
    assert choose_class_column([ok], 20) is ok


def test_zero_counts_are_not_values() -> None:
    column = ColumnValues("art", {"a": 10, "b": 0})
    assert choose_class_column([column], 10) is None


@pytest.mark.parametrize("total", [0, -5])
def test_no_features_gives_no_column(total: int) -> None:
    assert choose_class_column([_column("art")], total) is None


def test_no_columns_gives_none() -> None:
    assert choose_class_column([], 10) is None


def test_class_name_wins_over_fewer_values() -> None:
    few = _column("zone", 2, 15)
    named = _column("Kategorie", 5, 6)
    assert choose_class_column([few, named], 30) is named


def test_earlier_class_name_wins_regardless_of_column_order() -> None:
    kind = _column("kind", 3)
    art = _column("ART", 6, 5)
    klasse = ColumnValues("klasse", {"a": 8, "b": 8, "c": 7, "d": 7})
    assert choose_class_column([kind, art, klasse], 30) is klasse
    assert CLASS_NAMES.index("klasse") < CLASS_NAMES.index("art") < CLASS_NAMES.index("kind")


def test_class_names_are_lower_case() -> None:
    assert all(name == name.lower() for name in CLASS_NAMES)


def test_fewest_values_wins_without_class_name() -> None:
    many = _column("a", 5, 6)
    few = _column("b", 3, 10)
    assert choose_class_column([many, few], 30) is few


def test_tie_goes_to_the_earlier_column() -> None:
    first = _column("a", 3)
    second = _column("b", 3)
    assert choose_class_column([first, second], 30) is first
    assert choose_class_column([second, first], 30) is second


def test_non_qualifying_class_name_does_not_win() -> None:
    bad = _column("art", 13, 1)
    good = _column("zone", 3, 10)
    assert choose_class_column([bad, good], 30) is good


def test_start_colour_is_stable_and_in_range() -> None:
    ids = ["a", "b", "esa-worldcover", "dataset-42", "", "ünï"]
    first = [start_colour(i) for i in ids]
    assert first == [start_colour(i) for i in ids]
    assert all(isinstance(c, int) and 0 <= c < PALETTE_SIZE for c in first)


def test_start_colour_differs_between_ids() -> None:
    assert len({start_colour(f"dataset-{i}") for i in range(8)}) > 1


def test_start_colour_is_the_sha256_value() -> None:
    # Pinned: a change of the hash would recolour every dataset already imported.
    assert start_colour("a") == 0xCA978112CA1BBDCA % PALETTE_SIZE


def test_auto_style_single_colour() -> None:
    style = auto_style("d1", "polygon", [], 10)
    assert style == {"version": 1, "layer": "data", "geometry": "polygon", "colour": start_colour("d1"), "classes": None}
    assert validate_style(style) == []


def test_auto_style_with_classes_orders_by_count_then_value() -> None:
    column = ColumnValues("art", {"Wiese": 30, "Wald": 30, "Acker": 50, "Moor": 0, "Fels": 2})
    style = auto_style("d1", "line", [column], 112, layer="land")
    start = start_colour("d1")
    assert style["layer"] == "land"
    assert style["colour"] == start
    assert style["classes"]["column"] == "art"
    assert style["classes"]["values"] == [
        {"value": "Acker", "colour": start % PALETTE_SIZE},
        {"value": "Wald", "colour": (start + 1) % PALETTE_SIZE},
        {"value": "Wiese", "colour": (start + 2) % PALETTE_SIZE},
        {"value": "Fels", "colour": (start + 3) % PALETTE_SIZE},
    ]
    assert validate_style(style) == []


def test_auto_style_colours_wrap_around_the_palette() -> None:
    column = ColumnValues("art", {f"v{i:02d}": 100 - i for i in range(12)})
    ids = [i for i in (f"d{n}" for n in range(40)) if start_colour(i) > 0]
    style = auto_style(ids[0], "point", [column], sum(column.counts.values()))
    colours = [v["colour"] for v in style["classes"]["values"]]
    assert sorted(colours) == list(range(PALETTE_SIZE))
    assert colours[0] == start_colour(ids[0])
    assert colours[-1] == (start_colour(ids[0]) + 11) % PALETTE_SIZE
    assert colours.index(0) > 0


def test_auto_style_keeps_values_verbatim() -> None:
    column = ColumnValues("art", {" Wald ": 5, "Straße/Weg": 5})
    values = [v["value"] for v in auto_style("d", "polygon", [column], 10)["classes"]["values"]]
    assert values == [" Wald ", "Straße/Weg"]


@pytest.mark.parametrize("geometry", ["", "Polygon", "multipolygon", "raster"])
def test_auto_style_rejects_unknown_geometry(geometry: str) -> None:
    with pytest.raises(ValueError, match="geometry"):
        auto_style("d", geometry, [], 1)


@pytest.mark.parametrize("geometry", ["point", "line", "polygon"])
def test_auto_style_json_round_trip(geometry: str) -> None:
    column = ColumnValues("art", {"a": 5, "b": 5})
    for style in (auto_style("d", geometry, [], 10), auto_style("d", geometry, [column], 10)):
        assert json.loads(json.dumps(style)) == style
        assert validate_style(json.loads(json.dumps(style))) == []


VALID_PLAIN = {"version": 1, "layer": "data", "geometry": "polygon", "colour": 5, "classes": None}
VALID_CLASSES = {
    **VALID_PLAIN,
    "classes": {"column": "art", "values": [{"value": "Wald", "colour": 5}, {"value": "Wiese", "colour": 6}]},
}


def test_validate_accepts_both_shapes() -> None:
    assert validate_style(VALID_PLAIN) == []
    assert validate_style(VALID_CLASSES) == []


def _with(base: dict, **changes: object) -> dict:
    document = copy.deepcopy(base)
    document.update(changes)
    return document


def _without(base: dict, key: str) -> dict:
    document = copy.deepcopy(base)
    del document[key]
    return document


def _classes(**changes: object) -> dict:
    classes = copy.deepcopy(VALID_CLASSES["classes"])
    classes.update(changes)
    return _with(VALID_CLASSES, classes=classes)


def _values(values: list) -> dict:
    return _classes(values=values)


def _n_values(n: int) -> list:
    return [{"value": f"v{i}", "colour": i % PALETTE_SIZE} for i in range(n)]


DEFECTS = {
    "not an object": ["not", "a", "dict"],
    "none": None,
    "wrong version": _with(VALID_PLAIN, version=2),
    "version as string": _with(VALID_PLAIN, version="1"),
    "version true": _with(VALID_PLAIN, version=True),
    "missing version": _without(VALID_PLAIN, "version"),
    "empty layer": _with(VALID_PLAIN, layer=""),
    "layer too long": _with(VALID_PLAIN, layer="x" * 65),
    "layer not a string": _with(VALID_PLAIN, layer=3),
    "unknown geometry": _with(VALID_PLAIN, geometry="multipolygon"),
    "missing geometry": _without(VALID_PLAIN, "geometry"),
    "colour 12": _with(VALID_PLAIN, colour=12),
    "colour negative": _with(VALID_PLAIN, colour=-1),
    "colour bool": _with(VALID_PLAIN, colour=True),
    "colour float": _with(VALID_PLAIN, colour=1.0),
    "colour a hex string": _with(VALID_PLAIN, colour="#ff0000"),
    "missing colour": _without(VALID_PLAIN, "colour"),
    "missing classes": _without(VALID_PLAIN, "classes"),
    "extra key": _with(VALID_PLAIN, opacity=0.5),
    "classes not an object": _with(VALID_PLAIN, classes=[]),
    "classes extra key": _classes(extra=1),
    "classes missing column": _without(VALID_CLASSES, "classes") | {"classes": {"values": _n_values(2)}},
    "column empty": _classes(column=""),
    "column too long": _classes(column="c" * 129),
    "column not a string": _classes(column=7),
    "values missing": _without(VALID_CLASSES, "classes") | {"classes": {"column": "art"}},
    "values not a list": _classes(values="ab"),
    "one value": _values(_n_values(1)),
    "thirteen values": _values(_n_values(13)),
    "value entry not an object": _values(["a", "b"]),
    "value not a string": _values([{"value": 1, "colour": 0}, {"value": "b", "colour": 1}]),
    "duplicate values": _values([{"value": "a", "colour": 0}, {"value": "a", "colour": 1}]),
    "value colour out of range": _values([{"value": "a", "colour": 12}, {"value": "b", "colour": 1}]),
    "value colour bool": _values([{"value": "a", "colour": False}, {"value": "b", "colour": 1}]),
    "value missing colour": _values([{"value": "a"}, {"value": "b", "colour": 1}]),
    "value extra key": _values([{"value": "a", "colour": 0, "hex": "#fff"}, {"value": "b", "colour": 1}]),
}


@pytest.mark.parametrize("document", list(DEFECTS.values()), ids=list(DEFECTS))
def test_validate_rejects_each_defect(document: object) -> None:
    problems = validate_style(document)
    assert problems
    assert all(isinstance(problem, str) for problem in problems)


def test_validate_accepts_twelve_values_and_edge_lengths() -> None:
    document = _with(VALID_CLASSES, layer="x" * 64)
    document["classes"] = {"column": "c" * 128, "values": _n_values(12)}
    assert validate_style(document) == []


# --- A24b PR 2: mixed geometry and the colours of a block of all types (F13, F16) -------------------------------------


def test_mixed_geometry_is_a_style_of_its_own() -> None:
    style = auto_style("d1", "mixed", [], 10)
    assert style["geometry"] == "mixed" and validate_style(style) == []


def _types(count: int, each: int = 5) -> ColumnValues:
    return ColumnValues("earthx_type", {f"Typ {i:02d}": each for i in range(count)})


def test_a_block_is_coloured_by_its_types_whatever_the_other_columns() -> None:
    other = ColumnValues("art", {"a": 10, "b": 15})
    style = auto_style("d1", "point", [_types(3), other], 15, class_column="earthx_type")
    assert style["classes"]["column"] == "earthx_type" and "other" not in style["classes"]
    assert auto_style("d1", "point", [_types(1), other], 5, class_column="earthx_type")["classes"] is None, \
        "one type with features is one colour, not the classes of another column"
    assert validate_style(style) == []


@pytest.mark.parametrize("count", [12, 13, 25])
def test_from_thirteen_types_the_eleven_largest_keep_their_colour_and_the_rest_share_the_twelfth(count: int) -> None:
    larger = {"Typ 05": 9, **({"Typ 20": 7} if count > 20 else {})}
    column = ColumnValues("earthx_type", {**_types(count).counts, **larger})
    style = auto_style("d1", "mixed", [column], 200, class_column="earthx_type")
    start = start_colour("d1")
    values = [row["value"] for row in style["classes"]["values"]]
    colours = [row["colour"] for row in style["classes"]["values"]]
    if count == 12:
        assert len(values) == 12 and "other" not in style["classes"]
    else:
        assert len(values) == 11 and style["classes"]["other"] == {"colour": (start + 11) % PALETTE_SIZE,
                                                                  "count": count - 11}
    assert values[:2] == (["Typ 05", "Typ 20"] if count > 20 else ["Typ 05", "Typ 00"])
    assert colours == [(start + i) % PALETTE_SIZE for i in range(len(values))]
    assert validate_style(style) == []


def test_the_colours_of_a_block_change_only_where_the_order_of_its_largest_types_changes() -> None:
    before = auto_style("d1", "point", [ColumnValues("earthx_type", {**_types(14).counts, "Typ 13": 4})], 70,
                        class_column="earthx_type")
    after = auto_style("d1", "point", [ColumnValues("earthx_type", {**_types(14).counts, "Typ 13": 1})], 70,
                       class_column="earthx_type")
    assert before["classes"] == after["classes"], "a count among the shared rest moves no colour"
    moved = auto_style("d1", "point", [ColumnValues("earthx_type", {**_types(14).counts, "Typ 13": 9})], 70,
                       class_column="earthx_type")
    assert moved["classes"]["values"][0]["value"] == "Typ 13"


@pytest.mark.parametrize("other", [
    [], {"colour": 1}, {"colour": 12, "count": 3}, {"colour": 1, "count": 1}, {"colour": 1, "count": True},
    {"colour": 1, "count": 3, "name": "x"},
])
def test_validate_rejects_a_bad_shared_colour(other: object) -> None:
    style = auto_style("d1", "point", [_types(14)], 70, class_column="earthx_type")
    style["classes"]["other"] = other
    assert validate_style(style) != []


def test_validate_rejects_a_shared_colour_beside_fewer_than_eleven_types() -> None:
    style = auto_style("d1", "point", [_types(5)], 25, class_column="earthx_type")
    style["classes"]["other"] = {"colour": 1, "count": 3}
    assert any("11 entries" in problem for problem in validate_style(style))
