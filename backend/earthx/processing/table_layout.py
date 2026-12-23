"""From a grid of cells to the table of the map: area × measure × period → value, sign (A21b, plan §5.2, §5.6).

The grid is what a spreadsheet or CSV reader hands over (:mod:`earthx.processing.table_csv`,
:mod:`earthx.processing.table_xlsx`): rows of cell texts, a number a workbook stored as one being a
:class:`~earthx.processing.table_cells.Number`. Three layouts are read, all brought to one :class:`Table`:

* **wide:** one row per area, measures (and periods) as columns, the head over one or more rows (GENESIS table output:
  title lines before it, a footer after the areas);
* **wide with a time column:** one row per area and period, measures as columns (GENESIS flat file);
* **long:** one row per area, period and measure, a label column and one value column.

**Rows before the first key** are the preamble (title, table code, ``Gebietsstand``); the rows right above it that have a
cell over a value column are the head. The footer starts at the first row after the areas that begins with a line of
underscores, ``Stand:``, ``©``, ``Zeichenerklärung`` or ``Quelle:`` (plan §5.6); the last key ends the areas in any case.
A row between the first and the last key without a key (a sum row ``Deutschland``) is skipped and counted
(``rows_unkeyed``); the level of each key is told by its length at the match (:mod:`earthx.processing.table_keys`).
**A head over several rows** is joined column by column, a text over a merged cell stays valid for the columns to its
right; a period, a unit and the other words are told apart (:mod:`earthx.processing.table_cells`). A period that no
column or row names comes from a preamble line with ``Stichtag`` or ``Jahr``.

**Without any key** the first column of different text is the name of the area (plan §3.3, matched exactly and only with
the country given).

Limits (plan §5.2, §5.5): 30 measures, the newest 50 periods (``truncated``), 500 columns, a million rows, five million
cells; beyond them ``too_large``.

**A key that comes twice** for one period and measure gets a cause (A21c F37, Otto 20.12.2026; ``repeats``): a text
column that tells the repeats apart and holds periods becomes the time column (``periods``); one that holds other words is
a breakdown (``breakdown``: sex, age …) and becomes part of the measures, ``Insgesamt`` (``zusammen``, ``total`` …) first,
the default of the map; a breakdown without such a total is ``key_breakdown``, never summed up. Repeats with the same
cells are one row (``copy``). Any other repeat counts as ``duplicates``, and the match refuses the table: it has no
one value for that area. Where text columns differ within every repeat, the table is long with more than one further
dimension (``dimensions``; the match says ``extra_dimension``, Otto 21.12.2026: A6, read only in A21d/e), else
``key_duplicate``.

Pure functions, no I/O (B9).
"""

from __future__ import annotations

import re
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

from earthx.processing.table_cells import (
    MISSING,
    Cell,
    Number,
    clean_label,
    column_style,
    extract_period,
    is_unit,
    parse_cell,
    plain,
    split_unit,
    value_kind,
)
from earthx.processing.table_keys import (
    MIN_AREAS,
    RESTING_LENGTHS,
    StatedStand,
    key_cell,
    normal_name,
    stated_stands,
)
from earthx.processing.vector_import import ImportFailed

__all__ = ["DEFAULT_LIMITS", "Measure", "Region", "Table", "TableLimits", "genesis_frame", "read_grid"]

_HINT = re.compile(
    r"\b(ags|ars|rs|regionalschl\w*|gemeindeschl\w*|schl\w*ssel|kennziffer|gkz|bfs|gdenr|gemeindenummer|gemeinde-?nr\w*|nuts"
    r"|code|kanton\w*)\b"
)
_TIME = re.compile(r"\b(jahr|zeit|stichtag|datum|monat|berichtsjahr|year|date|period\w*|annee|time)\b|zeit_")
_UNIT_HEAD = re.compile(r"^(einheit|masseinheit|unit|unite)$")
_MEASURE_HEAD = re.compile(r"^(merkmal|variable|indikator|kennzahl|kennwert|measure|indicator|indicateur|indicatore)$")
#: A column of codes is no measure even where its cells are numbers (``Statistik_Code`` of a GENESIS flat file).
_CODE_HEAD = re.compile(r"(^|[_ ])(code|schluessel|nr|nummer|id|kennziffer)$")
#: The category of a breakdown that is the whole (F37): the default of the map.
_TOTAL = re.compile(r"^(insgesamt|zusammen|gesamt|total|alle|summe|ensemble|totale)\b")
_VALUE_HEAD = re.compile(r"^(wert|value|zahlenwert|obs_value|valeur|valore)$")
_FOOTER = re.compile(r"^(_{3,}|-{5,}|stand\s*:|©|zeichenerkl|quelle\s*:)", re.IGNORECASE)
_GENESIS = re.compile(r"genesis|zeichenerkl|destatis|statistisches bundesamt|(^|\n)\s*\"?\d{5}-\d{2,4}\b")
#: The line that ends the table of a GENESIS output, before the copyright and the notes (F36).
_RULE = re.compile(r"^_{3,}$")
#: The notes after that line at most.
_MAX_FOOT_ROWS = 8
_PREAMBLE_PERIOD = re.compile(r"stichtag|jahr|zeitraum|zeitpunkt|berichtszeit")
_MAX_HEAD_ROWS = 8


@dataclass(frozen=True, slots=True)
class TableLimits:
    """The limits of one table (plan §5.2, §5.5). Statistics tables are small; the limits protect against foreign files."""

    max_bytes: int = 50 * 1024 * 1024
    max_rows: int = 1_000_000
    max_columns: int = 500
    max_cells: int = 5_000_000
    max_measures: int = 30
    max_periods: int = 50
    #: XLSX (plan §5.5): what its parts may hold unpacked, its members and the sheets that are tried.
    max_unpacked_bytes: int = 200 * 1024 * 1024
    max_zip_members: int = 1000
    max_sheets: int = 20
    #: PX and JSON-stat: the dimensions of one cube.
    max_dimensions: int = 20


DEFAULT_LIMITS = TableLimits()


@dataclass(frozen=True, slots=True)
class Region:
    """An area row of the file: the key as written (digits, a lost leading zero not yet put back; ``""`` for a table
    matched by name) and the name."""

    key: str
    name: str | None


@dataclass(frozen=True, slots=True)
class Measure:
    name: str
    unit: str | None
    kind: str


@dataclass(frozen=True, slots=True)
class Table:
    """The table read from a file. ``columns`` maps ``(measure, period)`` (indexes) to one cell per region.
    ``key_form``: ``strict`` (valid keys), ``repairable`` (keys that miss a leading zero) or ``none`` (names only).
    ``counts`` is the number of cells per state; ``periods`` ascend (``""`` for a table without any). ``symbols`` are the
    meanings of signs a file states in its head (PX ``DATASYMBOL1`` …), as keyword and text, told but never applied."""

    layout: str
    genesis: bool
    country: str
    key_form: str
    regions: tuple[Region, ...]
    measures: tuple[Measure, ...]
    periods: tuple[str, ...]
    columns: Mapping[tuple[int, int], tuple[Cell, ...]]
    stated: tuple[StatedStand, ...]
    counts: Mapping[str, int]
    rows_unkeyed: int = 0
    duplicates: int = 0
    truncated: bool = False
    symbols: tuple[tuple[str, str], ...] = ()
    #: Why a key came more than once and how it was read (F37): ``periods``, ``breakdown``, ``copy``; ``""`` for none.
    repeats: str = ""
    #: Whether most keys stood with their name in one cell (``09162 München``): a sheet of contents looks like that (F38).
    keys_in_name: bool = False
    #: The sheet of a workbook the table was read from, counted from 1 among the visible ones; 0 for any other file.
    sheet: int = 0


@dataclass(frozen=True, slots=True)
class _Column:
    index: int
    measure: str
    unit: str | None
    period: str | None
    style: str


Row = Sequence[str]


def _text(row: Row, column: int) -> str:
    if column >= len(row):
        return ""
    cell = row[column]
    return cell if isinstance(cell, Number) else cell.strip()


def _first_text(row: Row) -> str:
    return next((cell.strip() for cell in row if cell.strip()), "")


def _hints(grid: Sequence[Row], first: int, column: int) -> tuple[bool, bool]:
    """Whether the head cell of the column (the nearest text above its first key, if short enough to be a head) names a
    key, and whether it names a time. A title line of the preamble above it does not count."""
    for i in range(first - 1, max(-1, first - 1 - _MAX_HEAD_ROWS), -1):
        text = _text(grid[i], column)
        if text:
            head = plain(text) if len(text) <= 60 else ""
            return bool(_HINT.search(head)), bool(_TIME.search(head))
    return False, False


def _region_column(grid: Sequence[Row], country: str, width: int) -> tuple[int, str] | None:
    """The column of the area keys, and whether they are valid (``strict``) or miss a leading zero (plan §3.2). Hinted
    columns come first, then the leftmost; valid keys before repairable ones."""
    options: dict[str, list[tuple[bool, int]]] = {"strict": [], "repairable": []}
    forms = ("strict", "repairable") if country == "DE" else ("strict",)
    for column in range(width):
        for form in forms:
            repair = form == "repairable"
            rows = [i for i, row in enumerate(grid) if key_cell(_text(row, column), country, repair=repair)]
            if len({_text(grid[i], column) for i in rows}) < MIN_AREAS:
                continue
            span = [_text(grid[i], column) for i in range(rows[0], rows[-1] + 1)]
            if len(rows) / sum(1 for cell in span if re.search(r"\d", cell)) < 0.9:
                continue
            hinted, timed = _hints(grid, rows[0], column)
            if not hinted and (timed or country == "CH") and (repair or country == "CH"):
                continue
            if country == "DE" and not repair and not hinted and not _keys_plausible(grid, rows, column):
                continue
            # a column of 4, 7 or 11 digits is far more often a count than a key that lost its zero: only where the
            # head names a key or nothing stands to its left
            leftmost = not any(_text(grid[i], k) for i in range(rows[0], rows[-1] + 1) for k in range(column))
            if repair and not (hinted or leftmost):
                continue
            options[form].append((not hinted, column))
            break
    for form in forms:
        if options[form]:
            return min(options[form])[1], form
    return None


def _few_keys(grid: Sequence[Row], country: str, width: int) -> str | None:
    """Why a grid without a column of keys has some all the same (A4, Otto 21.12.2026): a column of at least three and
    fewer than :data:`MIN_AREAS` different keys is ``level_resting`` where they all have the length of a level that
    rests (Regierungsbezirk, Gemeindeverband: A21f), else ``too_few_areas``; ``None`` where no column has three."""
    best: set[str] = set()
    for column in range(width):
        rows = [i for i, row in enumerate(grid) if key_cell(_text(row, column), country) is not None]
        if not rows:
            continue
        # as for a column of keys: nearly every cell with a digit between the first and the last key is one, and
        # nothing stands to its left, so that a few small numbers among the values are no keys
        span = [_text(grid[i], column) for i in range(rows[0], rows[-1] + 1)]
        if len(rows) / sum(1 for cell in span if re.search(r"\d", cell)) < 0.9 or any(
            _text(grid[i], k) for i in rows for k in range(column)
        ):
            continue
        keys = {found[0] for i in rows if (found := key_cell(_text(grid[i], column), country)) is not None}
        if len(keys) > len(best):
            best = keys
    if not 3 <= len(best) < MIN_AREAS:
        return None
    resting = country == "DE" and all(len(key) in RESTING_LENGTHS for key in best)
    return "level_resting" if resting else "too_few_areas"


def _keys_plausible(grid: Sequence[Row], rows: Sequence[int], column: int) -> bool:
    """Whether a column of German keys that no head names is one (F36): no column to its left holds names, text in most
    of its rows with at least :data:`MIN_AREAS` different values, as the names of a GENESIS table do before their
    counts. A count of three or five digits has the length of a key and would be read as one otherwise, its repeats as
    ``key_duplicate`` and its three digits as Regierungsbezirk. A constant label (the name of the statistic, a level)
    is no name."""
    for left in range(column):
        texts = [t for i in rows if (t := _text(grid[i], left))
                 and parse_cell(t, "comma").state == "text" and not _is_period(t)]
        if len(texts) >= 0.8 * len(rows) and len(set(texts)) >= MIN_AREAS:
            return False
    return True


def genesis_frame(grid: Sequence[Row]) -> int | None:
    """The row of the line that ends a GENESIS output (F36), or ``None``: a preamble of rows with at most one cell, then
    the table, then a line of underscores alone in its row and at most :data:`_MAX_FOOT_ROWS` rows of one cell (the
    copyright, the notes). The rows from that line on are no part of the table."""
    filled = [sum(1 for cell in row if str(cell).strip()) for row in grid]
    first = next((i for i, n in enumerate(filled) if n >= 2), None)
    if first is None or first == 0:  # no preamble
        return None
    for i in range(len(grid) - 1, first, -1):
        if filled[i] == 1 and _RULE.match(_first_text(grid[i])):
            after = filled[i + 1 :]
            table = sum(1 for n in filled[first:i] if n >= 2)
            return i if len(after) <= _MAX_FOOT_ROWS and all(n <= 1 for n in after) and table >= MIN_AREAS else None
        if filled[i] >= 2:
            return None
    return None


def _numeric(texts: Sequence[str], style: str) -> bool:
    """Whether at least half of the non-empty cells are numbers or signs and one of them is a number (plan §5.2)."""
    cells = [parse_cell(text, style) for text in texts if text.strip()]
    return bool(cells) and sum(c.state != "text" for c in cells) >= len(cells) / 2 and any(c.has_value for c in cells)


def _head_parts(head: Sequence[Row], columns: Sequence[int]) -> dict[int, list[str]]:
    """The head texts of each column from top to bottom. An empty cell takes the text to its left where both have the
    same texts above them (a merged cell); a single row has no merged cells. So ``Fläche`` next to a ``Bevölkerung`` that
    spans two columns does not take over the ``weiblich`` of the row below."""
    paths: dict[int, tuple[str, ...]] = {c: () for c in columns}
    for row in head:
        current: tuple[str, tuple[str, ...]] | None = None
        for column in columns:
            text = " ".join(_text(row, column).split())
            if text:
                current = (text, paths[column])
            elif current is not None and len(head) > 1 and current[1] == paths[column]:
                text = current[0]
            if text:
                paths[column] = (*paths[column], text) if not paths[column] or paths[column][-1] != text else paths[column]
    return {column: list(path) for column, path in paths.items()}


def _classify(parts: Sequence[str], fallback: str) -> tuple[str, str | None, str | None]:
    """Measure, unit and period from the head texts of a column; ``fallback`` names a column without a head."""
    period: str | None = None
    rest: list[str] = []
    for part in parts:
        found, left = extract_period(part)
        if found and period is None:
            period = found
            if left:
                rest.append(left)
        else:
            rest.append(part)
    unit: str | None = None
    if len(rest) >= 2 and is_unit(rest[-1]):
        unit = rest.pop()
    names: list[str] = []
    for part in rest:
        name, found_unit = split_unit(part)
        unit = unit or found_unit
        names.append(name)
    return clean_label(" / ".join(names)) or fallback, unit, period


def _preamble_period(rows: Sequence[Row]) -> str | None:
    found: set[str] = set()
    for row in rows:
        line = " ".join(cell for cell in row if cell.strip())
        if _PREAMBLE_PERIOD.search(plain(line)):
            period, _ = extract_period(line)
            if period:
                found.add(period)
    return next(iter(found)) if len(found) == 1 else None


def read_grid(
    grid: Sequence[Row],
    *,
    country: str,
    title: str | None = None,
    limits: TableLimits = DEFAULT_LIMITS,
    destatis_signs: bool | None = None,
    style: str = "comma",
    frame: bool = True,
) -> Table:
    """Read a grid of cell texts into a :class:`Table` (see the module text). ``style`` is the decimal sign a column
    without a clear one falls back to (the CSV reader sets it from the delimiter). ``destatis_signs`` says that a dash
    is zero (plan §5.4); ``None``: only for a German table with the marks of a GENESIS output. ``frame``: whether a GENESIS
    output may be told by its frame (:func:`genesis_frame`; the CSV reader asks for it only with a semicolon); it is then
    ``genesis`` and its notes are cut off."""
    framed = genesis_frame(grid) if frame else None
    if framed is not None:
        grid = grid[:framed]
    width = max((len(row) for row in grid), default=0)
    if width == 0:
        raise ImportFailed("empty")
    if width > limits.max_columns or len(grid) > limits.max_rows:
        raise ImportFailed("too_large")
    located = _region_column(grid, country, width)
    if located is None:
        try:
            return _read_named(grid, country, title, limits, destatis_signs, style, width, framed is not None)
        except ImportFailed as failed:
            if failed.code != "no_region_key" or (few := _few_keys(grid, country, width)) is None:
                raise
            raise ImportFailed(few) from None
    column, key_form = located
    repair = key_form == "repairable"
    keyed = [i for i, row in enumerate(grid) if key_cell(_text(row, column), country, repair=repair)]
    first = keyed[0]
    cut = next((i for i in range(first + 1, len(grid)) if _FOOTER.match(_first_text(grid[i]))), len(grid))
    for blank in (i for i in range(first + 1, cut) if not any(cell.strip() for cell in grid[i])):
        after = keyed[bisect_right(keyed, blank) : bisect_left(keyed, cut)]
        # a footnote that starts with a number: few lines after a blank, each of one cell and so without any value
        if len(after) < MIN_AREAS and all(sum(1 for cell in grid[i] if cell.strip()) <= 1 for i in after):
            cut = blank
            break
    keyed = [i for i in keyed if i < cut]
    rows = [grid[i] for i in keyed]
    keyed_rows = set(keyed)
    unkeyed = sum(1 for i in range(first, keyed[-1] + 1) if i not in keyed_rows and any(cell.strip() for cell in grid[i]))
    name_column = _name_column(rows, column, style)
    skip = {column} | ({name_column} if name_column is not None else set())
    columns = _analyse(rows, [c for c in range(width) if c not in skip], style)
    head, skipped, top = _head_rows(grid, first, columns)
    unkeyed += skipped
    preamble = grid[:top]
    footer = [row for row in grid[keyed[-1] + 1 :] if any(cell.strip() for cell in row)]
    context = "\n".join(" ".join(c for c in row if c.strip()) for row in [*preamble, *head, *footer])
    genesis = (framed is not None or bool(_GENESIS.search(plain(context)))
               or any("_code" in plain(_text(r, c)) for r in head for c in columns.other))
    destatis = (country == "DE" and genesis) if destatis_signs is None else destatis_signs
    stated = stated_stands(f"{title or ''}\n{context}")

    def identify(row: Row) -> tuple[str, str, str | None]:
        found = key_cell(_text(row, column), country, repair=repair)
        assert found is not None
        digits, rest = found
        return digits, digits, rest or (_text(row, name_column) if name_column is not None else "") or None

    in_name = name_column is None and sum(1 for row in rows if identify(row)[2]) > len(rows) / 2
    return _build(
        rows, identify, head, preamble, columns, country, key_form, genesis, destatis, stated, unkeyed, limits,
        keys_in_name=in_name,
    )


@dataclass(frozen=True, slots=True)
class _Analysis:
    other: list[int]
    numeric: list[int]
    styles: dict[int, str]
    file_style: str


def _analyse(rows: Sequence[Row], other: list[int], style: str) -> _Analysis:
    """The number style of each column that is not key or name, and which of them are numeric."""
    styles = {c: column_style((_text(r, c) for r in rows), "") for c in other}
    counted = Counter(s for s in styles.values() if s)
    file_style = counted.most_common(1)[0][0] if counted else style
    numeric = [c for c in other if _numeric([_text(r, c) for r in rows], styles[c] or file_style)]
    return _Analysis(other, numeric, {c: styles[c] or file_style for c in other}, file_style)


def _head_rows(grid: Sequence[Row], first: int, columns: _Analysis) -> tuple[list[Row], int, int]:
    """The head rows above the first key, the number of rows with values and no key that were skipped on the way (a sum
    row ``Deutschland``) and the index of the first row of head or sum rows. A head row has text or periods over the value
    columns and no number; the walk upward ends at a row without a cell over a value column."""
    head: list[Row] = []
    skipped = 0
    top = first
    for i in range(first - 1, max(-1, first - 1 - 4 * _MAX_HEAD_ROWS), -1):
        cells = [(c, _text(grid[i], c)) for c in columns.numeric if _text(grid[i], c)]
        if not cells:
            break
        if any(parse_cell(text, columns.styles[c]).state != "text" and not _is_period(text) for c, text in cells):
            skipped += 1
            top = i
            if head:
                break
            continue
        if len(head) >= _MAX_HEAD_ROWS:
            break
        head.insert(0, grid[i])
        top = i
    return head, skipped, top


def _name_column(rows: Sequence[Row], key_column: int, style: str) -> int | None:
    """The column next to the keys if it holds names: text in at least 80 % of the rows."""
    candidate = key_column + 1
    texts = [_text(row, candidate) for row in rows if _text(row, candidate)]
    texts_only = sum(parse_cell(text, style).state == "text" for text in texts)
    return candidate if len(texts) >= 0.8 * len(rows) and texts_only >= 0.8 * len(texts) else None


def _read_named(
    grid: Sequence[Row],
    country: str,
    title: str | None,
    limits: TableLimits,
    destatis_signs: bool | None,
    style: str,
    width: int,
    framed: bool = False,
) -> Table:
    """A table without keys (plan §3.3): the first row with two cells starts the head, which goes on over the rows that
    leave the first column empty (the head of a GENESIS output over several rows, F36); the rows after it up to a footer
    hold the areas. The names are in the column of text that differs in every row, or else in the column of text with
    the most names when a name comes again, as a Land does per year in a GENESIS output: the cause of that repeat (F37)
    then tells the rows apart, or the table has no one value per area (``key_duplicate``). Names are matched exactly by
    :func:`~earthx.processing.table_keys.match_regions`."""
    start = next((i for i, row in enumerate(grid) if sum(1 for cell in row if cell.strip()) >= 2), None)
    if start is None:
        raise ImportFailed("no_region_key")
    body = start + 1
    while body < len(grid) and body - start < _MAX_HEAD_ROWS and not _text(grid[body], 0) and any(
        cell.strip() for cell in grid[body]
    ):
        body += 1
    head = list(grid[start:body])
    rows: list[Row] = []
    for row in grid[body:]:
        if _FOOTER.match(_first_text(row)):
            break
        if any(cell.strip() for cell in row):
            rows.append(row)
    if len(rows) < MIN_AREAS:
        raise ImportFailed("no_region_key")

    def names_in(column: int) -> int:
        """The number of different names of a column of names, else 0."""
        filled = [_text(row, column) for row in rows if _text(row, column)]
        if len(filled) < 0.95 * len(rows) or not all(
            parse_cell(text, style).state == "text" and not _is_period(text) for text in filled
        ):
            return 0
        return len(set(filled))

    counts = [names_in(c) for c in range(width)]
    name_column = next((c for c in range(width) if counts[c] >= 0.95 * len(rows)), None)
    if name_column is None and max(counts, default=0) >= MIN_AREAS:
        name_column = max(range(width), key=lambda c: (counts[c], -c))
    if name_column is None:
        raise ImportFailed("no_region_key")
    columns = _analyse(rows, [c for c in range(width) if c != name_column], style)
    preamble = grid[:start]
    context = "\n".join(" ".join(c for c in row if c.strip()) for row in preamble)
    genesis = framed or bool(_GENESIS.search(plain(context)))
    destatis = (country == "DE" and genesis) if destatis_signs is None else destatis_signs

    def identify(row: Row) -> tuple[str, str, str | None]:
        name = " ".join(_text(row, name_column).split())
        return name, "", name or None

    return _build(
        rows,
        identify,
        head,
        preamble,
        columns,
        country,
        "none",
        genesis,
        destatis,
        stated_stands(f"{title or ''}\n{context}"),
        0,
        limits,
    )


def _build(
    rows: Sequence[Row],
    identify: Callable[[Row], tuple[str, str, str | None]],
    head: Sequence[Row],
    preamble: Sequence[Row],
    analysis: _Analysis,
    country: str,
    key_form: str,
    genesis: bool,
    destatis: bool,
    stated: tuple[StatedStand, ...],
    unkeyed: int,
    limits: TableLimits,
    *,
    keys_in_name: bool = False,
) -> Table:
    other = analysis.other
    heads = _head_parts(head, other)
    role: dict[int, str] = {}
    for c in other:
        label = plain(" ".join(heads[c]))
        texts = [_text(r, c) for r in rows if _text(r, c)]
        if c in analysis.numeric and _TIME.search(label) and all(_is_period(t) for t in texts):
            role[c] = "time"
        elif c not in analysis.numeric and _UNIT_HEAD.match(label):
            role[c] = "unit"
        elif c not in analysis.numeric and _MEASURE_HEAD.match(label):
            role[c] = "label"
    time_column = next((c for c in other if role.get(c) == "time"), None)
    label_column = next((c for c in other if role.get(c) == "label"), None)
    unit_column = next((c for c in other if role.get(c) == "unit"), None)
    value_columns = [c for c in analysis.numeric if c not in role and not _CODE_HEAD.search(plain(" ".join(heads[c])))]
    if label_column is not None:
        preferred = [c for c in value_columns if _VALUE_HEAD.match(plain(" ".join(heads[c])))]
        value_columns = preferred or value_columns
        if len(value_columns) != 1:
            # a column that names the measure stands beside one column of values, not several (B3: their number and
            # the columns besides key and name)
            raise ImportFailed("layout_unknown", (f"cause:label-values-{min(len(value_columns), 99)}",
                                                  f"cols:{min(len(other), 999)}"))
    if not value_columns:
        raise ImportFailed("layout_unknown", ("cause:no-values", f"cols:{min(len(other), 999)}"))
    # A column of years among the values may be the time that tells repeats apart (F37), so long as values stay.
    years = [c for c in value_columns if len(value_columns) > 1 and _all_periods([_text(r, c) for r in rows])]
    time_column, breakdown, total, repeats = _repeats(
        rows, identify, [c for c in other if (c not in value_columns and c not in role) or c in years], time_column,
        label_column, [c for c in value_columns if c not in years],
    )
    value_columns = [c for c in value_columns if c != time_column]
    default_period = _preamble_period([*preamble, *head]) or ""
    specs = [
        _Column(c, *(("", None, None) if label_column is not None else _classify(heads[c], f"Column {c + 1}")), analysis.styles[c])
        for c in value_columns
    ]

    def period_of(row: Row, spec: _Column) -> str | None:
        if time_column is not None:
            return extract_period(_text(row, time_column))[0]
        return spec.period if spec.period is not None else default_period

    def category_of(row: Row) -> str:
        return clean_label(_text(row, breakdown)) if breakdown is not None else ""

    def named(name: str, category: str) -> str:
        return f"{name} / {category}" if category else name

    categories = [""]
    if breakdown is not None:
        seen = list(dict.fromkeys(category_of(row) for row in rows if category_of(row)))
        categories = [total, *(category for category in seen if category != total)]

    # regions, in order of first appearance
    region_at: dict[str, int] = {}
    keys: list[str] = []
    names: list[str | None] = []
    for row in rows:
        ident, key, name = identify(row)
        if ident not in region_at:
            region_at[ident] = len(keys)
            keys.append(key)
            names.append(name)
        elif names[region_at[ident]] is None:
            names[region_at[ident]] = name

    # measures and periods
    measures: list[Measure] = []
    measure_at: dict[tuple[str, str | None], int] = {}
    label_of: dict[str, tuple[str, str | None]] = {}

    def add_measure(name: str, unit: str | None) -> None:
        if (name, unit) not in measure_at:
            measure_at[(name, unit)] = len(measures)
            measures.append(Measure(name, unit, value_kind(name, unit)))

    if label_column is None:
        for category in categories:
            for spec in specs:
                add_measure(named(spec.measure, category), spec.unit)
    else:
        for row in rows:
            label = clean_label(_text(row, label_column))
            if label and label not in label_of:
                name, unit = split_unit(label)
                unit_text = _text(row, unit_column) if unit_column is not None else ""
                label_of[label] = (name, unit_text or unit)
        for category in categories:
            for name, unit in label_of.values():
                add_measure(named(name, category), unit)
    if time_column is None and label_column is None:
        period_set = {s.period if s.period is not None else default_period for s in specs}
    else:
        period_set = {p for row in rows for s in specs if (p := period_of(row, s)) is not None}
    truncated = len(measures) > limits.max_measures or len(period_set) > limits.max_periods
    measures = measures[: limits.max_measures]
    periods = sorted(period_set)[-limits.max_periods :]
    period_at = {period: i for i, period in enumerate(periods)}
    if len(keys) * len(measures) * len(periods) > limits.max_cells:
        raise ImportFailed("too_large")

    # cells
    store: dict[tuple[int, int], list[Cell | None]] = {}
    counts: Counter[str] = Counter()
    duplicates = 0
    for row in rows:
        region = region_at[identify(row)[0]]
        label = clean_label(_text(row, label_column)) if label_column is not None else ""
        for spec in specs:
            period = period_of(row, spec)
            text = _text(row, spec.index)
            if period not in period_at or not text:
                continue
            category = category_of(row)
            if label_column is not None:
                pair = label_of.get(label)
                measure = measure_at.get((named(pair[0], category), pair[1])) if pair is not None else None
            else:
                measure = measure_at[(named(spec.measure, category), spec.unit)]
            if measure is None or measure >= len(measures):
                continue
            column = store.setdefault((measure, period_at[period]), [None] * len(keys))
            if column[region] is not None:
                duplicates += repeats != "copy"
                continue
            column[region] = cell = parse_cell(text, spec.style, destatis=destatis)
            counts[cell.state] += 1
    columns = {key: tuple(MISSING if c is None else c for c in cells) for key, cells in sorted(store.items())}
    if key_form == "none":
        named = [name for name in names if name]
        duplicates += len(named) - len({normal_name(name) for name in named})
    layout = "long" if label_column is not None else ("wide_time" if time_column is not None else "wide")
    return Table(
        layout=layout,
        genesis=genesis,
        country=country,
        key_form=key_form,
        regions=tuple(Region(key, clean_label(names[i]) or None if names[i] else None) for i, key in enumerate(keys)),
        measures=tuple(measures),
        periods=tuple(periods),
        columns=columns,
        stated=stated,
        counts=dict(counts),
        rows_unkeyed=unkeyed,
        duplicates=duplicates,
        truncated=truncated,
        repeats=repeats,
        keys_in_name=keys_in_name,
    )


def _repeats(
    rows: Sequence[Row],
    identify: Callable[[Row], tuple[str, str, str | None]],
    candidates: Sequence[int],
    time_column: int | None,
    label_column: int | None,
    value_columns: Sequence[int],
) -> tuple[int | None, int | None, str, str]:
    """The cause of rows that repeat a key for one measure and period (F37): the time column (perhaps a column of
    periods that tells them apart), the column of a breakdown and its total, and the cause (``periods``, ``breakdown``,
    ``copy``, ``dimensions`` where a column differs within every repeat but none tells them apart alone, or ``""``).
    ``key_breakdown`` for a breakdown without a total."""
    groups: defaultdict[tuple[str, str, str], list[Row]] = defaultdict(list)
    for row in rows:
        label = _text(row, label_column) if label_column is not None else ""
        period = _text(row, time_column) if time_column is not None else ""
        groups[(identify(row)[0], label, period)].append(row)
    clashes = [group for group in groups.values() if len(group) > 1]
    if not clashes:
        return time_column, None, "", ""
    telling = next(
        (c for c in candidates if all(len({_text(row, c) for row in group}) == len(group) for group in clashes)), None
    )
    if telling is not None:
        texts = [_text(row, telling) for row in rows if _text(row, telling)]
        if time_column is None and _all_periods(texts):
            return telling, None, "", "periods"
        total = next((clean_label(t) for t in dict.fromkeys(texts) if _TOTAL.match(plain(clean_label(t)))), None)
        if total is None:
            raise ImportFailed("key_breakdown")
        return time_column, telling, total, "breakdown"
    if all(len({tuple(_text(row, c) for c in value_columns) for row in group}) == 1 for group in clashes):
        return time_column, None, "", "copy"
    if any(all(len({_text(row, c) for row in group}) > 1 for group in clashes) for c in candidates):
        return time_column, None, "", "dimensions"
    return time_column, None, "", ""


def _all_periods(texts: Sequence[str]) -> bool:
    filled = [text for text in texts if text]
    return bool(filled) and all(_is_period(text) for text in filled)


def _is_period(text: str) -> bool:
    period, rest = extract_period(text)
    return period is not None and not rest
