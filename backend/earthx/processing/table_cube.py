"""A data cube (PX, JSON-stat) to the table of the map (A21b PR 2, plan §5.1, §5.2, §3.1).

PX and JSON-stat do not hand over a grid but dimensions with categories and one value per combination, in row-major
order (the last dimension varies fastest). :func:`cube_table` brings such a cube to the same
:class:`~earthx.processing.table_layout.Table` as a CSV:

* **Area:** the dimension of role ``geo`` (JSON-stat), else one whose name has a whole word for areas (``Gemeinde``,
  ``Kanton``, ``geo``) and none for a class of them (``Gemeindegrößenklasse``, ``Kreistyp``); an age of 1 to 99 has the
  form of a key as well. Its keys come from the labels where most of them start with one (``......0261 Zürich``), else
  from the codes. A Swiss number is a key only in a dimension of municipalities. Keys are **not tied to the German ARS**: a code of a NUTS region
  (``DE111``, ``AT130``, not an aggregate such as ``EU27_2020`` or ``EA20``) is of the scheme ``EU``, digits are keys of the country of the source (DE: ARS/AGS; CH: BFS
  number; any other country: its own digits, e.g. the GKZ of Austria). The scheme becomes ``Table.country``, so a table
  is only ever matched to boundary sets of its scheme, and one without a built set has no map (``no_boundaries``,
  plan §3.2). Categories of another scheme or without a key (``EU27_2020``, ``Schweiz``) are counted as
  ``rows_unkeyed``, like a sum row. Without keys, the labels of a ``geo`` dimension or of a dimension named like areas
  are names (plan §3.3).
* **Period:** the dimension of role ``time``, else one named like time whose categories are all periods. ``2022``,
  ``2022M05``, ``2022-05``, ``31.12.2022`` become ``2022``, ``2022-05``, ``2022-12-31``; quarters and halves stay
  (``2022Q1``, weeks with two digits). The newest 50 periods are kept (``truncated``).
* **Measure:** each combination of the other dimensions, the first 30 kept (``truncated``); its name is the labels of the
  dimensions with more than one category, its unit that of a dimension of units or of the cube.

The product of all dimensions is checked against the cell limit before anything is read, and a cell is only read for
the areas, measures and periods kept, so a cube of many dimensions costs no more than its limit. Pure functions (B9).
"""

from __future__ import annotations

import itertools
import math
import re
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from earthx.processing.table_cells import MISSING, Cell, clean_label, extract_period, plain, value_kind
from earthx.processing.table_keys import MIN_AREAS, key_cell, stated_stands
from earthx.processing.table_layout import DEFAULT_LIMITS, Measure, Region, Table, TableLimits
from earthx.processing.vector_import import ImportFailed

__all__ = ["Cube", "Dimension", "cube_table", "period_of"]

_NUTS = re.compile(r"^[A-Z]{2}(?:[A-Z]|[0-9A-Z]{0,2}[0-9][0-9A-Z]{0,2})?$")
_AGGREGATE = re.compile(r"^(?:EU|EA|EZ)\d")
_LEADING = re.compile(r"^[\s.\->]*(\d{1,12})\b\s*(.*)$")
#: Whole words of a dimension name that name areas; a word that holds one of :data:`_NOT_AREA` (``Gemeindegrößenklasse``,
#: ``Kreistyp``, ``Land use``, ``Partner region``) makes it a class of areas, not areas.
_MUNICIPALITY = frozenset({"gemeinde", "gemeinden", "gemein", "commune", "communes", "comune", "comuni", "municipality",
                           "municipalities", "gde"})
_AREA_WORDS = _MUNICIPALITY | frozenset({
    "geo", "region", "regionen", "regions", "gebiet", "gebiete", "kreis", "kreise", "landkreis", "landkreise", "kanton",
    "kantone", "canton", "cantons", "cantone", "cantoni", "bezirk", "bezirke", "district", "districts", "distretto",
    "land", "laender", "bundesland", "bundeslaender", "dland", "regbez", "nuts", "nuts1", "nuts2", "nuts3", "lau",
})
_NOT_AREA = ("klasse", "typ", "gruppe", "groess", "grosse", "art", "class", "type", "size", "kategor", "categor",
             "partner", "use", "nutzung", "cover", "bedeckung")
_TIME_NAME = re.compile(r"\b(time|time_period|zeit\w*|jahr\w*|year|periode?|period\w*|monat|quartal|semester|stichtag"
                        r"|datum|date|annee|anno|tid)\b")
_UNIT_NAME = re.compile(r"^(unit|units|einheit|masseinheit|unite|unita)$")
_PX_PERIOD = re.compile(r"^((?:19|20)\d{2})(?:[-\s]?([MQHSW])(\d{1,2}))?$", re.IGNORECASE)
#: The share of the categories of a dimension that must be keys of one scheme for it to be the area dimension; sums
#: and other levels are the rest.
AREA_SHARE = 0.5


@dataclass(frozen=True, slots=True)
class Dimension:
    """One dimension: its name, the codes and labels of its categories, its role (``geo``, ``time``, ``unit`` or
    ``None``) and, where the source gives one, the unit of each category (a content variable of PX, a metric of
    JSON-stat)."""

    name: str
    codes: tuple[str, ...]
    labels: tuple[str, ...]
    role: str | None = None
    units: tuple[str | None, ...] | None = None


@dataclass(frozen=True, slots=True)
class Cube:
    """Dimensions in the order of the values, the cell at a flat index (read only when asked), the texts that may name a
    Gebietsstand (title, notes) and the unit of the whole cube."""

    dimensions: tuple[Dimension, ...]
    cell: Callable[[int], Cell]
    context: str = ""
    unit: str | None = None
    label: str | None = None


def period_of(code: str, label: str = "") -> str | None:
    """The period of a time category (see the module text), ``None`` for one that names none."""
    for text in (code.strip(), label.strip()):
        if found := _PX_PERIOD.match(text):
            year, kind, number = found.group(1), (found.group(2) or "").upper(), found.group(3)
            if not kind:
                return year
            limit = {"M": 12, "Q": 4, "H": 2, "S": 2, "W": 53}[kind]
            if not 1 <= int(number) <= limit:
                continue
            if kind == "M":
                return f"{year}-{int(number):02d}"
            return f"{year}{kind}{int(number):02d}" if kind == "W" else f"{year}{kind}{int(number)}"
        period, rest = extract_period(text)
        if period is not None and not rest:
            return period
    return None


def _words(name: str) -> list[str]:
    return re.sub(r"[^a-z0-9]+", " ", re.sub(r"\([^()]*\)", " ", plain(name))).split()


def _key(text: str, country: str, municipal: bool) -> tuple[str, str, str] | None:
    """Scheme, key and the rest of a text that starts with an area key, or ``None``. A Swiss number is a key only in a
    dimension of municipalities (``municipal``): a canton 1 to 26 or a district number has the same form."""
    text = text.strip()
    if _NUTS.match(text) and not _AGGREGATE.match(text):
        return "EU", text, ""
    found = _LEADING.match(text)
    if not found:
        return None
    digits, rest = found.group(1), found.group(2).strip(" ,;:-–")
    if country == "CH":
        if not municipal:
            return None
        digits = digits.lstrip("0") or "0"
    if country in {"DE", "CH"}:
        return (country, digits, rest) if key_cell(digits, country) is not None else None
    return (country, digits, rest) if country else None


def _areas(dimension: Dimension, country: str) -> list[tuple[str, str, str | None] | None]:
    """Scheme, key and name of each category. The keys come from the labels where most of them start with one (BFS:
    ``......0261 Zürich``; a sum ``Schweiz`` then has none, whatever its code), else from the codes."""
    municipal = bool(_MUNICIPALITY.intersection(_words(dimension.name)))
    from_labels = [_key(label, country, municipal) for label in dimension.labels]
    if sum(found is not None and found[0] != "EU" for found in from_labels) >= AREA_SHARE * len(from_labels):
        return [None if found is None else (found[0], found[1], clean_label(found[2]) or None) for found in from_labels]
    areas: list[tuple[str, str, str | None] | None] = []
    for code, label in zip(dimension.codes, dimension.labels, strict=True):
        found = _key(code, country, municipal)
        if found is None:
            areas.append(None)
            continue
        named = _key(label, country, municipal)
        name = named[2] if named is not None and named[1] == found[1] else label
        areas.append((found[0], found[1], clean_label(name) or None))
    return areas


def _is_geo(dimension: Dimension, dimensions: Sequence[Dimension]) -> bool:
    """Only a dimension of role ``geo`` holds areas, or, where no dimension has that role, one named like areas (see
    :data:`_AREA_WORDS`): an age of 1 to 99 or ``TOTAL`` has the form of a key as well."""
    if len(dimension.codes) < MIN_AREAS:
        return False
    if any(other.role == "geo" for other in dimensions):
        return dimension.role == "geo"
    words = _words(dimension.name)
    return bool(_AREA_WORDS.intersection(words)) and not any(part in word for word in words for part in _NOT_AREA)


def _geo(
    dimensions: Sequence[Dimension], country: str, time: int | None
) -> tuple[int, str, list[tuple[str, str, str | None] | None]] | None:
    """Index, scheme and areas of the area dimension, or ``None``."""
    order = sorted(range(len(dimensions)), key=lambda i: dimensions[i].role != "geo")
    for index in order:
        dimension = dimensions[index]
        if index == time or not _is_geo(dimension, dimensions):
            continue
        areas = _areas(dimension, country)
        schemes = Counter(area[0] for area in areas if area is not None)
        if not schemes:
            continue
        scheme, count = schemes.most_common(1)[0]
        own = [area if area is not None and area[0] == scheme else None for area in areas]
        if len({area[1] for area in own if area}) >= MIN_AREAS and count >= AREA_SHARE * len(areas):
            return index, scheme, own
    return None


def _time(dimensions: Sequence[Dimension]) -> int | None:
    for index, dimension in enumerate(dimensions):
        if dimension.role == "time":
            return index
    for index, dimension in enumerate(dimensions):
        if dimension.role != "geo" and _TIME_NAME.search(plain(dimension.name)) and all(
            period_of(code, label) for code, label in zip(dimension.codes, dimension.labels, strict=True)
        ):
            return index
    return None


def cube_table(cube: Cube, *, country: str, title: str | None = None, limits: TableLimits = DEFAULT_LIMITS) -> Table:
    """The table of a cube (see the module text). ``country`` is the country of the source (``DE``, ``CH``, ``AT``, ...)."""
    dimensions = cube.dimensions
    if len(dimensions) > limits.max_dimensions:
        raise ImportFailed("too_large")
    sizes = [len(dimension.codes) for dimension in dimensions]
    if math.prod(sizes) > limits.max_cells:
        raise ImportFailed("too_large")
    if not dimensions or math.prod(sizes) == 0:
        raise ImportFailed("empty")
    strides = [math.prod(sizes[i + 1 :]) for i in range(len(sizes))]
    time = _time(dimensions)
    located = _geo(dimensions, country, time)
    if located is not None:
        geo, scheme, areas = located
        key_form = "strict"
    else:
        named = next((i for i, dimension in enumerate(dimensions) if i != time and _is_geo(dimension, dimensions)), None)
        if named is None:
            raise ImportFailed("no_region_key")
        geo, scheme, key_form = named, country, "none"
        areas = [("", "", clean_label(label) or None) for label in dimensions[named].labels]
    others = [i for i in range(len(dimensions)) if i not in {geo, time}]

    # areas: one region per key, in the order of the categories
    regions: list[Region] = []
    region_of: dict[str, int] = {}
    kept_areas: list[tuple[int, int]] = []
    duplicates = 0
    for category, area in enumerate(areas):
        if area is None:
            continue
        ident = area[1] or (area[2] or "")
        if ident in region_of:
            duplicates += 1
            continue
        region_of[ident] = len(regions)
        regions.append(Region(area[1], area[2]))
        kept_areas.append((category, region_of[ident]))
    unkeyed = sum(1 for area in areas if area is None)

    # periods: the newest, each with its categories
    by_period: dict[str, list[int]] = {}
    if time is not None:
        dimension = dimensions[time]
        for category, (code, label) in enumerate(zip(dimension.codes, dimension.labels, strict=True)):
            by_period.setdefault(period_of(code, label) or clean_label(label or code), []).append(category)
    else:
        by_period[""] = [0]
    duplicates += sum(len(categories) - 1 for categories in by_period.values())
    periods = sorted(by_period)[-limits.max_periods :]

    # measures: the first combinations of the other dimensions
    unit_dimension = next(
        (i for i in others if dimensions[i].role == "unit" or _UNIT_NAME.match(plain(dimensions[i].name))), None
    )
    combinations = list(itertools.islice(itertools.product(*(range(sizes[i]) for i in others)), limits.max_measures))
    measures: list[Measure] = []
    for combination in combinations:
        names = [
            clean_label(dimensions[i].labels[c]) for i, c in zip(others, combination, strict=True)
            if sizes[i] > 1 and i != unit_dimension
        ]
        unit = cube.unit
        for i, c in zip(others, combination, strict=True):
            if i == unit_dimension:
                unit = clean_label(dimensions[i].labels[c]) or unit
            elif dimensions[i].units is not None:
                unit = (dimensions[i].units or ())[c] or unit
        name = clean_label(" / ".join(names)) or clean_label(cube.label or "") or "Value"
        measures.append(Measure(name, unit, value_kind(name, unit)))
    truncated = len(by_period) > limits.max_periods or math.prod(sizes[i] for i in others) > limits.max_measures

    # cells, read only for what is kept
    columns: dict[tuple[int, int], tuple[Cell, ...]] = {}
    counts: Counter[str] = Counter()
    for m, combination in enumerate(combinations):
        base = sum(strides[i] * c for i, c in zip(others, combination, strict=True))
        for p, period in enumerate(periods):
            category = by_period[period][0]
            offset = base + (strides[time] * category if time is not None else 0)
            cells: list[Cell] = [MISSING] * len(regions)
            for geo_category, region in kept_areas:
                cells[region] = cell = cube.cell(offset + strides[geo] * geo_category)
                counts[cell.state] += 1
            columns[(m, p)] = tuple(cells)
    context = "\n".join(part for part in (title, cube.context, dimensions[geo].name) if part)
    return Table(
        layout="cube",
        genesis=False,
        country=scheme,
        key_form=key_form,
        regions=tuple(regions),
        measures=tuple(measures),
        periods=tuple(periods),
        columns=columns,
        stated=stated_stands(context),
        counts=dict(counts),
        rows_unkeyed=unkeyed,
        duplicates=duplicates,
        truncated=truncated,
    )
