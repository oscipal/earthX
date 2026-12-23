"""The layout print of a statistics table: what a reading recipe of the catalog is chosen by (A28; plan
docs/plans/anzeige/a28-leserezepte.md §2, F1 = 1).

A print describes one grid, a CSV file or one sheet of a workbook, as a readable text of a few lines; it does not
understand the layout, it only has to be the same for every file of that layout and stay so while the layout stays:

* ``v1 <country> <format>[ genesis]``: the version of this procedure, the country of the source, the format
  (``csv-semicolon``, ``csv-comma``, ``csv-tab``, ``csv-pipe``, ``xlsx``, ``px``, ``jsonstat``) and whether the frame of a
  GENESIS output was found (:func:`~earthx.processing.table_layout.genesis_frame`);
* ``sheet <name>``: the name of the sheet, for a workbook only;
* ``head <cell> | <cell> …``: up to :data:`MAX_HEAD_ROWS` rows right above the body, up to the first blank row or a title
  (one cell in the first column, longer than :data:`MAX_CELL_CHARS`);
* ``body <kind> <kind> …``: per column the most frequent kind of the first :data:`BODY_ROWS` rows of the body, which
  starts at the first row with two filled cells and a number that is no bare year: ``n`` number (a key without its name
  too, as its size alone tells it from a count), ``kn`` key and name in one cell, ``s`` sign, ``p`` period other than a
  bare year, ``t`` text, ``b`` blank; ``body none`` where no row has a number.

**Normal form of a cell:** :func:`~earthx.processing.table_cells.plain`, blanks collapsed; an address is ``<link>``, a
period (year, date, month, ``2019/20``) is ``<p>``, any other run of digits ``#``; at most :data:`MAX_CELL_CHARS`
characters; an empty cell is ``_``. **A cell or kind equal to the one before it is written once**, in the head and in
the body: a new year as a column, as a row or in a head text, new rows and new areas leave the print as it is; a new
or renamed measure changes it. At most :data:`MAX_COLUMNS` columns, then ``…``.

**Not in the print:** the preamble (title, table code, Gebietsstand), the footer, the number of rows, any value of the
body, the address, the host and the entry. A print longer than :data:`MAX_PRINT_CHARS` is its first line and
``too_long``; PX and JSON-stat are their first line alone. Neither can be named by a recipe, which reads only CSV and
XLSX.

:data:`LAYOUT_CODES` (from :mod:`earthx.catalog.table_recipes`, where ``catalog-load`` reads them too) are the codes of
the reader and the match that another reading of the same file could change (F10 = 1): only an import that ended with
one of them gets a print. Pure functions on bytes (B9).
"""

from __future__ import annotations

import csv
import io
import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

from earthx.catalog.table_recipes import LAYOUT_CODES, MAX_PRINT
from earthx.processing.table_cells import Number, plain
from earthx.processing.table_csv import decode, delimiter_of
from earthx.processing.table_formats import format_of
from earthx.processing.table_layout import DEFAULT_LIMITS, Row, TableLimits, genesis_frame
from earthx.processing.table_xlsx import named_sheet_grids
from earthx.processing.vector_import import ImportFailed

__all__ = [
    "LAYOUT_CODES",
    "FileGrid",
    "GridParts",
    "MAX_PRINT_CHARS",
    "PRINT_VERSION",
    "file_grid",
    "grid_parts",
    "grid_print",
    "layout_print",
    "normal_cell",
    "sheet_of",
]

PRINT_VERSION = "v1"
#: The longest print stored and compared (migration 066).
MAX_PRINT_CHARS = MAX_PRINT
MAX_HEAD_ROWS = 8
MAX_CELL_CHARS = 40
MAX_COLUMNS = 40
BODY_ROWS = 200
_FORMATS = {";": "csv-semicolon", ",": "csv-comma", "\t": "csv-tab", "|": "csv-pipe"}

_LINK = re.compile(r"(?:https?|ftp)://\S+|www\.\S+")
_MONTHS = (r"januar|februar|marz|april|mai|juni|juli|august|september|oktober|november|dezember"
           r"|jan|feb|mar|apr|jun|jul|aug|sep|sept|okt|nov|dez|january|february|march|may|june|july|october|december"
           r"|janvier|fevrier|mars|avril|juin|juillet|aout|septembre|octobre|novembre|decembre")
_PERIODS = (
    re.compile(r"\b\d{1,2}\.\s?\d{1,2}\.\s?(?:19|20)\d{2}\b"),
    re.compile(r"\b(?:19|20)\d{2}-\d{2}(?:-\d{2})?\b"),
    re.compile(rf"\b(?:{_MONTHS})\.?\s+(?:19|20)\d{{2}}\b"),
    re.compile(r"\b(?:19|20)\d{2}\s*(?:[-–/]|bis)\s*(?:(?:19|20)\d{2}|\d{2})\b"),
    re.compile(r"\b(?:19|20)\d{2}\b"),
)
_PERIOD_TOKEN = re.compile(r"^(?:<p>[\s.,:;/()-]*)+$")
_DIGITS = re.compile(r"\d+")
#: Control characters (NUL and the like) are no text of a head, and Postgres stores no NUL.
_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f]")
_YEAR = re.compile(r"(?:19|20)\d{2}")
_KEY_NAME = re.compile(r"(?:\d{2}|\d{3}|\d{5}|\d{8,9}|\d{12})[\s,;:-]+\D.*")
_NUMBER = re.compile(r"[-+]?(?:\d{1,3}(?:[ .,'\u00a0]\d{3})+|\d+)(?:[.,]\d+)?")
_SIGNS = frozenset({"-", "–", "—", ".", "...", "…", "x", "/", "•", "()", "_", "*"})


def normal_cell(text: str) -> str:
    """A cell in the normal form of the print (see the module text)."""
    low = " ".join(_CONTROL.sub(" ", plain(str(text))).split())
    if not low:
        return "_"
    low = _LINK.sub("<link>", low)
    for pattern in _PERIODS:
        low = pattern.sub("<p>", low)
    low = _DIGITS.sub("#", low).replace("|", "/")
    # Cut, then no blank at the end: the print is compared without blanks at the ends of its lines.
    return low[:MAX_CELL_CHARS].rstrip()


def _kind(cell: str) -> str:
    """The kind of a cell. Any number is ``n``, a key without a name too: whether ``123`` is a key or a count depends on
    its size, and new rows would change the print."""
    if isinstance(cell, Number):
        return "n"
    text = " ".join(str(cell).split())
    if not text:
        return "b"
    if _NUMBER.fullmatch(text):
        return "n"
    if _KEY_NAME.fullmatch(text):
        return "kn"
    if _PERIOD_TOKEN.fullmatch(normal_cell(text)):
        return "p"
    if text.lower() in _SIGNS:
        return "s"
    return "t"


def _value(cell: str) -> bool:
    """Whether a cell starts the body: a number that is no bare year (a row of years is a head)."""
    if _kind(cell) != "n":
        return False
    if isinstance(cell, Number):
        return not (cell.value.is_integer() and 1900 <= cell.value <= 2100)
    return not _YEAR.fullmatch(" ".join(str(cell).split()))


def _once(tokens: Sequence[str]) -> list[str]:
    """``tokens`` with each run of equal ones written once."""
    out: list[str] = []
    for token in tokens:
        if not out or out[-1] != token:
            out.append(token)
    return out


def _filled(row: Row) -> int:
    return sum(1 for cell in row if str(cell).strip())


def _width(rows: Sequence[Row]) -> int:
    return max((max((i + 1 for i, cell in enumerate(row) if str(cell).strip()), default=0) for row in rows), default=0)


def _row_tokens(row: Row, width: int) -> list[str]:
    cells = [normal_cell(str(row[i])) if i < len(row) else "_" for i in range(min(width, MAX_COLUMNS))]
    return [*_once(cells), *(["…"] if width > MAX_COLUMNS else [])]


@dataclass(frozen=True, slots=True)
class GridParts:
    """Where the parts of a grid lie: the head ``head:start``, the body ``start:end``, the foot from ``end``; rows
    before ``head`` are the preamble. ``start`` is ``None`` where no row has a value (then all is preamble)."""

    framed: bool
    head: int
    start: int | None
    end: int


def grid_parts(grid: Sequence[Row], *, frame: bool = True) -> GridParts:
    """The parts of ``grid`` as the print reads them: a GENESIS frame ends the body (``frame``: whether one may be told,
    as :func:`~earthx.processing.table_layout.read_grid` asks: a CSV only with a semicolon); the body starts at the
    first row with two filled cells and a value; the head is the run of filled rows above it, at most
    :data:`MAX_HEAD_ROWS`, up to a blank row or a title."""
    framed = genesis_frame(grid) if frame else None
    end = len(grid) if framed is None else framed
    start = next((i for i, row in enumerate(grid[:end]) if _filled(row) >= 2 and any(_value(cell) for cell in row)),
                 None)
    if start is None:
        return GridParts(framed is not None, end, None, end)
    head = start
    while head > max(0, start - MAX_HEAD_ROWS):
        row = grid[head - 1]
        if not _filled(row):
            break
        if _filled(row) == 1 and str(row[0]).strip() and len(" ".join(str(row[0]).split())) > MAX_CELL_CHARS:
            break
        head -= 1
    if framed is None:
        end = max(i + 1 for i in range(start, end) if _filled(grid[i]) >= 2 and any(_value(c) for c in grid[i]))
    return GridParts(framed is not None, head, start, end)


def grid_print(grid: Sequence[Row], *, country: str, fmt: str, frame: bool = True, sheet: str | None = None) -> str:
    """The print of one grid (see the module text). ``fmt`` is the name of the format, ``frame`` as for
    :func:`grid_parts`."""
    parts = grid_parts(grid, frame=frame)
    lines = [f"{PRINT_VERSION} {country} {fmt}" + (" genesis" if parts.framed else "")]
    if sheet is not None:
        lines.append(f"sheet {normal_cell(sheet)}")
    if parts.start is None:
        lines.append("body none")
        return _bounded(lines)
    # The body to its last row with a value: notes below it are the foot, however many there are.
    body = grid[parts.start: min(parts.start + BODY_ROWS, parts.end)]
    width = _width(body)
    lines += ["head " + " | ".join(_row_tokens(row, width)) for row in grid[parts.head: parts.start]]
    kinds = []
    for column in range(min(width, MAX_COLUMNS)):
        counted = Counter(_kind(row[column]) if column < len(row) else "b" for row in body)
        kinds.append(min(counted.items(), key=lambda item: (-item[1], item[0]))[0])
    lines.append("body " + " ".join([*_once(kinds), *(["…"] if width > MAX_COLUMNS else [])]))
    return _bounded(lines)


def _bounded(lines: list[str]) -> str:
    text = "\n".join(lines)
    return text if len(text) <= MAX_PRINT_CHARS else f"{lines[0]}\ntoo_long"


def sheet_of(detail: Sequence[str]) -> int:
    """The sheet a failure of a workbook names (``sheet:<i>``, counted from 1), else 0."""
    found = next((item.split(":", 1)[1] for item in detail if item.startswith("sheet:")), "")
    return int(found) if found.isdigit() else 0


@dataclass(frozen=True, slots=True)
class FileGrid:
    """The grid a print or an excerpt is made of: its format name, rows, whether a frame may be told, and for a
    workbook the name and number of its sheet (from 1) and the number of sheets."""

    fmt: str
    grid: list[Row]
    frame: bool
    sheet_name: str | None = None
    sheet: int = 0
    sheets: int = 0


def file_grid(data: bytes, *, sheet: int = 0, sheet_label: str | None = None,
              limits: TableLimits = DEFAULT_LIMITS) -> FileGrid | None:
    """The grid of a CSV file or of one sheet of a workbook: the first whose name has the normal form ``sheet_label``
    (the line ``sheet`` of a print), else the ``sheet`` counted from 1 (0 or one out of range: the first). Only that
    sheet is kept in memory. ``None`` for PX and JSON-stat, which have no grid; :class:`ImportFailed` where the bytes
    are no grid at all."""
    kind = format_of(data)
    if kind in ("px", "jsonstat"):
        return None
    if kind == "xlsx":
        first: tuple[int, str, list[Row]] | None = None
        chosen: tuple[int, str, list[Row]] | None = None
        count = 0
        for count, (name, grid) in enumerate(named_sheet_grids(data, limits), start=1):
            if first is None:
                first = (count, name, grid)
            if chosen is None and (normal_cell(name) == sheet_label if sheet_label is not None else count == sheet):
                chosen = (count, name, grid)
        if first is None:
            raise ImportFailed("empty")
        number, name, grid = chosen or first
        return FileGrid("xlsx", list(grid), True, name, number, count)
    text = decode(data, limits)
    delimiter = delimiter_of(text)
    try:
        grid = [[cell.strip() for cell in row] for row in csv.reader(io.StringIO(text), delimiter=delimiter)]
    except csv.Error:
        raise ImportFailed("csv_invalid") from None
    while grid and not any(grid[-1]):
        grid.pop()
    return FileGrid(_FORMATS[delimiter], list(grid[: limits.max_rows]), delimiter == ";")


def layout_print(data: bytes, *, country: str, sheet: int = 0, limits: TableLimits = DEFAULT_LIMITS) -> str:
    """The print of a file the reader or the match refused for its layout: of a CSV file, of the ``sheet`` of a
    workbook, and the first line alone for PX and JSON-stat (:func:`file_grid`)."""
    found = file_grid(data, sheet=sheet, limits=limits)
    if found is None:
        return f"{PRINT_VERSION} {country} {format_of(data)}"
    return grid_print(found.grid, country=country, fmt=found.fmt, frame=found.frame, sheet=found.sheet_name)
