"""JSON-stat 2.0 to the table of the map (A21b PR 2, plan §5.1): the format of Eurostat and others (A21f).

Only a dataset (``"class": "dataset"``) is read: ``id`` and ``size`` name the dimensions in the order of the values,
``dimension`` gives their categories (``index`` as a list or as positions, ``label``, ``unit`` of a metric), ``role``
marks ``geo``, ``time`` and ``metric``, ``value`` and ``status`` are lists or objects by position. Anything else that is
JSON (a collection, a bundle of version 1, an array) is ``json_shape``; what is no JSON is ``json_invalid``.

* **Values:** a number is a value; ``null`` has no value. ``status`` is read as the flags of Eurostat [S]: ``c``
  confidential, ``z`` not applicable, ``u`` low reliability (a value marked ``limited``), ``p`` provisional, ``r`` revised,
  ``e``, ``s``, ``f`` estimated; ``:`` and others leave a gap ``missing``. A text in ``value`` is read as a cell of a CSV
  with a decimal point. ``NaN`` and the like are no value.
* **Dimensions** with id ``geo`` or ``time`` take that role where ``role`` is missing; a dimension with id ``unit`` gives
  the unit. Areas, periods and measures as in :mod:`earthx.processing.table_cube`: a NUTS code is of the scheme ``EU``.

Limits: the file (50 MB) and its objects and arrays (:data:`_MAX_CONTAINERS`, counted on the bytes before parsing:
``too_large``), the depth of the JSON (Python's parser stops a deep nesting with ``RecursionError``: ``json_invalid``),
the dimensions, and the product of ``size`` against the cell limit before any value is read.
Pure functions on bytes (B9).
"""

from __future__ import annotations

import json
import math
from collections.abc import Mapping, Sequence
from typing import Any

from earthx.processing.table_cells import MAX_VALUE, MISSING, Cell, parse_cell
from earthx.processing.table_cube import Cube, Dimension, cube_table
from earthx.processing.table_layout import DEFAULT_LIMITS, Table, TableLimits
from earthx.processing.vector_import import ImportFailed

__all__ = ["read_jsonstat"]

_NO_VALUE = {"c": "confidential", "z": "not_applicable"}
_FLAGS = {"u": "limited", "p": "provisional", "r": "revised", "e": "estimated", "s": "estimated", "f": "estimated"}
_ROLES = {"geo": "geo", "time": "time", "unit": "unit"}


def _shape(condition: bool) -> None:
    if not condition:
        raise ImportFailed("json_shape")


#: Objects and arrays of a dataset: one each per dimension and a few more; a file of many is no dataset and would cost
#: memory before its shape is known.
_MAX_CONTAINERS = 100_000


def _load(data: bytes, limits: TableLimits) -> Any:
    if len(data) > limits.max_bytes or data.count(b"[") + data.count(b"{") > _MAX_CONTAINERS:
        raise ImportFailed("too_large")
    try:
        return json.loads(data.decode("utf-8-sig"), parse_constant=lambda _: None)
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise ImportFailed("json_invalid") from None


def _categories(entry: Mapping[str, Any], size: int) -> tuple[tuple[str, ...], tuple[str, ...], tuple[str | None, ...]]:
    """Codes, labels and units of the categories of one dimension, in the order of the values."""
    category = entry.get("category")
    _shape(isinstance(category, Mapping))
    index, labels = category.get("index"), category.get("label") or {}
    _shape(isinstance(labels, Mapping))
    if isinstance(index, list):
        codes = [str(code) for code in index]
    elif isinstance(index, Mapping):
        _shape(all(type(v) is int for v in index.values()) and sorted(index.values()) == list(range(len(index))))
        codes = [str(code) for code, _ in sorted(index.items(), key=lambda item: item[1])]
    else:
        _shape(index is None and len(labels) == 1)
        codes = [str(code) for code in labels]
    _shape(len(codes) == size and len(set(codes)) == size)
    units = category.get("unit")
    unit_of = (
        tuple(str(u.get("label") or "") or None if isinstance(u := units.get(code), Mapping) else None for code in codes)
        if isinstance(units, Mapping)
        else None
    )
    return tuple(codes), tuple(str(labels.get(code) or code) for code in codes), unit_of


def _by_position(source: Any, size: int) -> Sequence[Any] | Mapping[int, Any]:
    """``value`` or ``status`` as a list of ``size`` or as positions to items; a single text applies to all."""
    if isinstance(source, list):
        _shape(len(source) == size)
        return source
    if isinstance(source, Mapping):
        positions = {}
        for key, item in source.items():
            _shape(isinstance(key, str) and key.isascii() and key.isdigit() and int(key) < size)
            positions[int(key)] = item
        return positions
    _shape(False)
    return []


def _cell(value: Any, status: Any) -> Cell:
    """A status ``c`` or ``z`` wins over any value, also one given as text: a confidential value is never shown."""
    flags = str(status).strip().lower() if isinstance(status, str) else ""
    no_value = next((_NO_VALUE[flag] for flag in flags if flag in _NO_VALUE), None)
    if no_value is not None:
        return Cell(None, no_value)
    if value is None:
        return MISSING
    if isinstance(value, str):
        return parse_cell(value, "point")
    if type(value) not in (int, float):
        return Cell(None, "text")
    try:
        number = float(value)
    except OverflowError:
        return Cell(None, "text")
    if not math.isfinite(number) or abs(number) > MAX_VALUE:
        return Cell(None, "text")
    return Cell(number, "value", next((_FLAGS[flag] for flag in flags if flag in _FLAGS), None))


def read_jsonstat(
    data: bytes, *, country: str, title: str | None = None, limits: TableLimits = DEFAULT_LIMITS
) -> Table:
    """The table of a JSON-stat 2.0 dataset (see the module text). ``country`` and ``title`` as for
    :func:`~earthx.processing.table_csv.read_csv`. Failures: ``too_large``, ``json_invalid``, ``json_shape`` and those
    of :func:`~earthx.processing.table_cube.cube_table`."""
    document = _load(data, limits)
    _shape(isinstance(document, dict) and document.get("class") == "dataset")
    ids, sizes, entries = document.get("id"), document.get("size"), document.get("dimension")
    _shape(isinstance(ids, list) and isinstance(sizes, list) and isinstance(entries, Mapping))
    _shape(len(ids) == len(sizes) and all(isinstance(i, str) for i in ids) and len(set(ids)) == len(ids))
    _shape(all(type(size) is int and size >= 0 for size in sizes))
    if len(ids) > limits.max_dimensions or math.prod(sizes) > limits.max_cells:
        raise ImportFailed("too_large")
    role = document.get("role") if isinstance(document.get("role"), Mapping) else {}
    roles = {
        name: kind
        for kind in ("geo", "time", "metric")
        for name in (role.get(kind) if isinstance(role.get(kind), list) else [])
        if isinstance(name, str)
    }
    dimensions = []
    for name, size in zip(ids, sizes, strict=True):
        entry = entries.get(name)
        _shape(isinstance(entry, Mapping))
        codes, labels, units = _categories(entry, size)
        kind = roles.get(name) or _ROLES.get(name.lower())
        label = str(entry.get("label") or name)
        dimensions.append(Dimension(f"{name} {label}", codes, labels, None if kind == "metric" else kind, units))
    total = math.prod(sizes)
    values = _by_position(document.get("value"), total)
    status = document.get("status")
    statuses = _by_position(status, total) if isinstance(status, (list, Mapping)) else None

    def cell(index: int) -> Cell:
        value = values[index] if isinstance(values, list) else values.get(index)
        if statuses is None:
            flag = status
        else:
            flag = statuses[index] if isinstance(statuses, list) else statuses.get(index)
        return _cell(value, flag) if value is not None or flag is not None else MISSING

    notes = document.get("note")
    context = [str(document.get("label") or "")]
    context += [str(note) for note in notes] if isinstance(notes, list) else []
    cube = Cube(
        dimensions=tuple(dimensions),
        cell=cell,
        context="\n".join(context),
        label=str(document.get("label") or "") or None,
    )
    return cube_table(cube, country=country, title=title, limits=limits)
