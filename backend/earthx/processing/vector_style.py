"""The automatic style of an imported vector dataset (adr/0039 §5.5 point 2, plan a4-vektor §5, Otto F4).

Pure Python, stdlib only: no GDAL, no I/O. The caller counts the values of its text columns and hands the counts in;
what comes out is the style document (``style.json``, version 1) that the frontend draws.

**Colours are never written as colours.** A document holds only an index into the 12-colour categorical palette that the
frontend owns (its tokens), so a palette change needs no re-import and nobody picks colours per dataset. The first
colour of a dataset comes from a hash of its id, so two layers side by side differ.

**Classes.** A text column qualifies when it has 2 to 12 distinct values and the counted values cover at least 95 % of
the features. Among the qualifying columns a conventional name (``CLASS_NAMES``) wins; otherwise the column with the
fewest values does. Without a qualifying column the layer gets one colour.

**A block of all types of a WFS** (A24b F16) is coloured by the type of each feature (``class_column``), whatever the
other columns: up to 12 types each take a colour; from 13 on the 11 with the most features keep theirs and the rest share
the twelfth (``classes.other`` with the number of those types). The order is by count, ties by value, so that a new
import changes the colours only where the order of those eleven changes.

**Geometry** is ``point``, ``line``, ``polygon`` or ``mixed`` (A24b F13: points, lines and areas in one layer, which the
frontend draws as circles, lines and fills, each for its own kind).

**Visible.** The frontend draws every style with a fixed non-zero opacity, so a document that passes
:func:`validate_style` is visible (adr/0039 §8.4: at least one layer with opacity > 0); there is no opacity to check.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

__all__ = [
    "CLASS_NAMES",
    "MAX_CLASSES",
    "MIN_CLASSES",
    "MIN_COVER",
    "PALETTE_SIZE",
    "ColumnValues",
    "auto_style",
    "choose_class_column",
    "start_colour",
    "validate_style",
]

#: Size of the frontend's categorical palette; every colour index is below it.
PALETTE_SIZE = 12
MAX_CLASSES = 12
MIN_CLASSES = 2
#: Share of the features that the counted values of a class column must cover.
MIN_COVER = 0.95

#: Lower-case column names that win when several columns qualify; the earlier, the stronger.
CLASS_NAMES = ("class", "klasse", "type", "typ", "art", "kategorie", "category", "nutzung", "landuse", "kind")

#: A longer value is not a class label but free text, so its column does not qualify.
_MAX_VALUE_LENGTH = 200
_MAX_LAYER_LENGTH = 64
_MAX_COLUMN_LENGTH = 128
_GEOMETRIES = ("point", "line", "polygon", "mixed")
_STYLE_KEYS = {"version", "layer", "geometry", "colour", "classes"}
_CLASSES_KEYS = {"column", "values"}
_OTHER_KEYS = {"colour", "count"}
_VALUE_KEYS = {"value", "colour"}


@dataclass(frozen=True, slots=True)
class ColumnValues:
    """The non-empty text values of one text column with their counts; the caller counts them."""

    name: str
    counts: Mapping[str, int]


def _qualifies(column: ColumnValues, total: int) -> bool:
    counts = {value: count for value, count in column.counts.items() if count > 0}
    if not MIN_CLASSES <= len(counts) <= MAX_CLASSES:
        return False
    if any(len(value) > _MAX_VALUE_LENGTH for value in counts):
        return False
    # Integer arithmetic: exactly 95 % must pass and no float rounding may decide it.
    return sum(counts.values()) * 100 >= round(MIN_COVER * 100) * total


def choose_class_column(columns: Sequence[ColumnValues], total: int) -> ColumnValues | None:
    """The column that classifies the features, or ``None`` for a single-colour layer.

    ``total`` is the number of features. A column needs 2 to 12 distinct values, none longer than 200 characters,
    that together cover at least 95 % of ``total``. Of those, a column named in ``CLASS_NAMES`` wins (the earliest name
    first); otherwise the one with the fewest distinct values. Ties go to the earlier column.
    """
    if total <= 0:
        return None
    qualifying = [column for column in columns if _qualifies(column, total)]
    if not qualifying:
        return None
    named = [column for column in qualifying if column.name.lower() in CLASS_NAMES]
    if named:
        return min(named, key=lambda column: CLASS_NAMES.index(column.name.lower()))
    return min(qualifying, key=lambda column: sum(1 for count in column.counts.values() if count > 0))


def start_colour(dataset_id: str) -> int:
    """The first palette index of a dataset, from a stable hash of its id (not ``hash()``, which varies per process)."""
    digest = hashlib.sha256(dataset_id.encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big") % PALETTE_SIZE


def auto_style(
    dataset_id: str, geometry: str, columns: Sequence[ColumnValues], total: int, *, layer: str = "data",
    class_column: str | None = None,
) -> dict:
    """The style document (version 1) of a dataset; JSON-serialisable, colours as palette indices only.

    ``geometry`` is one of ``point``, ``line``, ``polygon`` and ``mixed``, else :class:`ValueError`. With a class column
    the values are listed by count, highest first, ties by value, and take the colours ``start, start + 1, ...`` around
    the palette. Values are kept verbatim: they are content. ``class_column``: the column of a block of all types, taken
    with 2 or more values and with a shared colour for those beyond the eleventh where there are more than 12.
    """
    if geometry not in _GEOMETRIES:
        raise ValueError(f"unknown geometry {geometry!r}; expected one of {', '.join(_GEOMETRIES)}")
    start = start_colour(dataset_id)
    if class_column is None:
        column = choose_class_column(columns, total)
    else:
        column = next((item for item in columns if item.name == class_column), None)
    classes: dict | None = None
    present = [(value, count) for value, count in column.counts.items() if count > 0] if column is not None else []
    present.sort(key=lambda item: (-item[1], item[0]))
    if column is not None and len(present) >= MIN_CLASSES:
        kept = present if len(present) <= MAX_CLASSES else present[: MAX_CLASSES - 1]
        classes = {
            "column": column.name,
            "values": [{"value": value, "colour": (start + i) % PALETTE_SIZE} for i, (value, _) in enumerate(kept)],
        }
        if len(kept) < len(present):
            classes["other"] = {"colour": (start + MAX_CLASSES - 1) % PALETTE_SIZE, "count": len(present) - len(kept)}
    return {"version": 1, "layer": layer, "geometry": geometry, "colour": start, "classes": classes}


def _is_colour(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and 0 <= value < PALETTE_SIZE


def _keys_problems(where: str, document: dict, allowed: set[str]) -> list[str]:
    problems = [f"{where}: missing key {key!r}" for key in sorted(allowed - document.keys())]
    problems += [f"{where}: unexpected key {key!r}" for key in sorted(document.keys() - allowed, key=str)]
    return problems


def _other_problems(other: object) -> list[str]:
    if not isinstance(other, dict):
        return ["classes.other: must be an object"]
    problems = _keys_problems("classes.other", other, _OTHER_KEYS)
    if not _is_colour(other.get("colour")):
        problems.append(f"classes.other.colour: must be an integer from 0 to {PALETTE_SIZE - 1}")
    count = other.get("count")
    if not isinstance(count, int) or isinstance(count, bool) or count < MIN_CLASSES:
        problems.append(f"classes.other.count: must be an integer of at least {MIN_CLASSES}")
    return problems


def validate_style(document: object) -> list[str]:
    """The schema check before a block is approved: the problems found, empty if the document is valid.

    A valid document is also visible (adr/0039 §8.4): the frontend draws every style with a fixed non-zero opacity.
    """
    if not isinstance(document, dict):
        return ["style: not an object"]
    problems = _keys_problems("style", document, _STYLE_KEYS)
    if document.get("version") != 1 or isinstance(document.get("version"), bool):
        problems.append("version: must be 1")
    layer = document.get("layer")
    if not isinstance(layer, str) or not 1 <= len(layer) <= _MAX_LAYER_LENGTH:
        problems.append(f"layer: must be a string of 1 to {_MAX_LAYER_LENGTH} characters")
    if document.get("geometry") not in _GEOMETRIES:
        problems.append(f"geometry: must be one of {', '.join(_GEOMETRIES)}")
    if not _is_colour(document.get("colour")):
        problems.append(f"colour: must be an integer from 0 to {PALETTE_SIZE - 1}")
    classes = document.get("classes")
    if classes is not None:
        problems += _classes_problems(classes)
    return problems


def _classes_problems(classes: object) -> list[str]:
    if not isinstance(classes, dict):
        return ["classes: must be null or an object"]
    other = classes.get("other")
    problems = _keys_problems("classes", {key: value for key, value in classes.items() if key != "other"},
                              _CLASSES_KEYS)
    if other is not None:
        problems += _other_problems(other)
    column = classes.get("column")
    if not isinstance(column, str) or not 1 <= len(column) <= _MAX_COLUMN_LENGTH:
        problems.append(f"classes.column: must be a string of 1 to {_MAX_COLUMN_LENGTH} characters")
    values = classes.get("values")
    if not isinstance(values, list) or not MIN_CLASSES <= len(values) <= MAX_CLASSES:
        problems.append(f"classes.values: must be a list of {MIN_CLASSES} to {MAX_CLASSES} entries")
        return problems
    if other is not None and len(values) != MAX_CLASSES - 1:
        problems.append(f"classes.values: must hold {MAX_CLASSES - 1} entries beside classes.other")
    seen: set[str] = set()
    for i, entry in enumerate(values):
        where = f"classes.values[{i}]"
        if not isinstance(entry, dict):
            problems.append(f"{where}: not an object")
            continue
        problems += _keys_problems(where, entry, _VALUE_KEYS)
        value = entry.get("value")
        if not isinstance(value, str):
            problems.append(f"{where}.value: must be a string")
        elif value in seen:
            problems.append(f"{where}.value: duplicate {value!r}")
        else:
            seen.add(value)
        if not _is_colour(entry.get("colour")):
            problems.append(f"{where}.colour: must be an integer from 0 to {PALETTE_SIZE - 1}")
    return problems
