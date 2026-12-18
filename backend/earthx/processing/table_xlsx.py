"""XLSX to grid: the sheets of an Office Open XML workbook as rows of cell texts (A21b PR 2, plan §5.1, §5.5).

Read with :mod:`zipfile` and :mod:`defusedxml` only (no DTD, no entity, nothing external), by local names, so strict
OOXML reads like the usual one. Nothing in the workbook is run or evaluated:

* **Formulas stay text** (Otto, A21b PR 2): a cell with a formula is the text ``=<formula>``, its stored result is not
  read, and :func:`~earthx.processing.table_cells.parse_cell` reads it as ``text``. Macros (``vbaProject.bin``),
  external links, pictures and the like are never opened: only the workbook, its relations, the shared strings, the
  styles and the sheets.
* **Numbers** are :class:`~earthx.processing.table_cells.Number` cells, read as their value whatever the decimal sign of
  the column; a number in a date format is its date (``2022-12-31``), so a head of dates names periods. Text cells go
  through the signs and number styles of :mod:`earthx.processing.table_cells` like a CSV cell.
* **Merged cells:** the text of a merged cell is put into each cell of its range (a head over several columns). A number
  is not copied: it is one value.
* **Sheets:** the visible sheets in order, at most :attr:`~earthx.processing.table_layout.TableLimits.max_sheets`; the first
  with a key column wins, else the first that reads by names, else the failure of the first.

**Limits** against bombs (plan §5.5, like A4): the file (50 MB), the members the ZIP declares at its end (read before
:mod:`zipfile` reads its directory), the bytes unpacked over all parts (200 MB, counted while reading, the sizes the ZIP
declares are not trusted), the depth of the XML, rows, columns and cells as for a CSV. An element is dropped from memory
once it is read. Failures: ``not_a_table``, ``too_large``, ``zip_too_large``, ``xlsx_invalid`` and those of
:func:`~earthx.processing.table_layout.read_grid`.

Pure functions on bytes, no file and no network (B9).
"""

from __future__ import annotations

import datetime
import io
import posixpath
import re
import zipfile
import zlib
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import IO
from xml.etree.ElementTree import Element, ParseError

from defusedxml import ElementTree as DefusedET
from defusedxml.common import DefusedXmlException

from earthx.processing.table_cells import Number, parse_cell
from earthx.processing.table_layout import DEFAULT_LIMITS, Row, Table, TableLimits, read_grid
from earthx.processing.vector_import import ImportFailed

__all__ = ["read_xlsx"]

_MAX_DEPTH = 32
_MAX_MERGES = 10_000
_REF = re.compile(r"^\$?([A-Z]{1,3})\$?(\d{1,7})$")
#: The built-in number formats of dates (ECMA-376 §18.8.30); a custom one is a date where it holds d, m or y outside
#: quotes, brackets and escapes.
_DATE_FORMATS = frozenset({14, 15, 16, 17, 18, 19, 20, 21, 22, 45, 46, 47})
_DATE_CODE = re.compile(r'"[^"]*"|\[[^\]]*\]|\\.')


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _attr(element: Element, name: str) -> str | None:
    """An attribute by its local name, whatever its namespace (``r:id``)."""
    return next((value for key, value in element.attrib.items() if _local(key) == name), None)


@dataclass
class _Budget:
    """The bytes all parts may still unpack to."""

    left: int


class _Counted(io.RawIOBase):
    """A member of the ZIP that counts what it hands out against the budget."""

    def __init__(self, member: IO[bytes], budget: _Budget) -> None:
        self._member = member
        self._budget = budget

    def readable(self) -> bool:
        return True

    def readinto(self, buffer: memoryview) -> int:  # type: ignore[override]
        data = self._member.read(len(buffer))
        self._budget.left -= len(data)
        if self._budget.left < 0:
            raise ImportFailed("too_large")
        buffer[: len(data)] = data
        return len(data)


@dataclass
class _Book:
    zipped: zipfile.ZipFile
    budget: _Budget
    names: frozenset[str]
    shared: list[str] = field(default_factory=list)
    dates: frozenset[int] = frozenset()
    date1904: bool = False


def _elements(book: _Book, name: str, keep: frozenset[str] = frozenset()) -> Iterator[Element]:
    """Each element of a part at its end, a ``keep`` element with its children, then dropped from its parent: memory holds
    one branch of the tree. Deeper than :data:`_MAX_DEPTH` is ``xlsx_invalid``."""
    if name not in book.names:
        return
    stack: list[Element] = []
    kept = 0
    with book.zipped.open(name) as member:
        stream = io.BufferedReader(_Counted(member, book.budget))
        for event, element in DefusedET.iterparse(stream, events=("start", "end"), forbid_dtd=True):
            if event == "start":
                stack.append(element)
                kept += _local(element.tag) in keep
                if len(stack) > _MAX_DEPTH:
                    raise ImportFailed("xlsx_invalid")
                continue
            stack.pop()
            kept -= _local(element.tag) in keep
            if kept:
                continue
            yield element
            if stack:
                stack[-1].remove(element)


def _text_of(element: Element) -> str:
    """The text of a string item (``si``, ``is``): its ``t`` and the ``t`` of its runs, without phonetic hints."""
    if _local(element.tag) == "t":
        return element.text or ""
    return "".join(_text_of(child) for child in element if _local(child.tag) in {"t", "r"})


def _relations(book: _Book, part: str) -> dict[str, tuple[str, str]]:
    """Id to type (its last path segment) and target of the relations of a part, the target as a member name."""
    folder, base = posixpath.split(part)
    found: dict[str, tuple[str, str]] = {}
    for element in _elements(book, posixpath.join(folder, "_rels", f"{base}.rels")):
        if _local(element.tag) != "Relationship" or element.get("TargetMode") == "External":
            continue
        target = element.get("Target") or ""
        path = target.lstrip("/") if target.startswith("/") else posixpath.normpath(posixpath.join(folder, target))
        found[element.get("Id") or ""] = ((element.get("Type") or "").rsplit("/", 1)[-1], path)
    return found


def _is_date_code(code: str) -> bool:
    return bool(re.search(r"[dmy]", _DATE_CODE.sub("", code.lower())))


def _date_styles(book: _Book, part: str | None) -> frozenset[int]:
    """The indexes of the cell formats (``cellXfs``) that show a date."""
    if part is None:
        return frozenset()
    custom: dict[int, str] = {}
    formats: list[int] = []
    for element in _elements(book, part, keep=frozenset({"cellXfs"})):
        tag = _local(element.tag)
        if tag == "numFmt" and (element.get("numFmtId") or "").isdigit():
            custom[int(element.get("numFmtId") or 0)] = element.get("formatCode") or ""
        elif tag == "cellXfs":
            for xf in element:
                number = xf.get("numFmtId") or "0"
                formats.append(int(number) if number.isdigit() else 0)
    return frozenset(
        index
        for index, number in enumerate(formats)
        if number in _DATE_FORMATS or (number in custom and _is_date_code(custom[number]))
    )


def _date_text(serial: float, date1904: bool) -> str | None:
    if not 1 <= serial < 2_958_466:
        return None
    base = datetime.date(1904, 1, 1) if date1904 else datetime.date(1899, 12, 30)
    return (base + datetime.timedelta(days=int(serial))).isoformat()


def _cell(book: _Book, element: Element) -> str:
    """The text of a cell (see the module text)."""
    kind = element.get("t") or "n"
    value: str | None = None
    for child in element:
        tag = _local(child.tag)
        if tag == "f":
            return "=" + (child.text or "")
        if tag == "v":
            value = child.text
        elif tag == "is":
            return _text_of(child)
    if value is None:
        return ""
    if kind == "s":
        index = int(value) if value.strip().isdigit() else -1
        return book.shared[index] if 0 <= index < len(book.shared) else ""
    if kind == "b":
        return "TRUE" if value.strip() == "1" else "FALSE"
    if kind == "d":
        return value.strip()[:10]
    if kind != "n":
        return value
    try:
        number = float(value)
    except ValueError:
        return value
    style = element.get("s") or "0"
    if style.isdigit() and int(style) in book.dates:
        date = _date_text(number, book.date1904)
        if date is not None:
            return date
    return Number(number)


def _position(ref: str | None) -> tuple[int, int] | None:
    """Row and column (from 0) of a reference such as ``B7``."""
    found = _REF.match(ref or "")
    if not found:
        return None
    column = 0
    for letter in found.group(1):
        column = column * 26 + ord(letter) - 64
    return int(found.group(2)) - 1, column - 1


def _sheet(book: _Book, part: str, limits: TableLimits, cells_left: int) -> tuple[list[Row], int]:
    """The grid of one sheet and the cells left of the budget of the workbook."""
    rows: dict[int, dict[int, str]] = {}
    merges: list[tuple[int, int, int, int]] = []
    # a cell without a reference follows the one before it; a row without one follows the row before it
    current, column_at = 0, -1
    for element in _elements(book, part, keep=frozenset({"c"})):
        tag = _local(element.tag)
        if tag == "row":
            number = element.get("r") or ""
            current = int(number) if number.isdigit() else current + 1
            column_at = -1
            continue
        if tag == "mergeCell" and len(merges) < _MAX_MERGES:
            parts = [_position(ref) for ref in (element.get("ref") or "").split(":")]
            if len(parts) == 2 and parts[0] is not None and parts[1] is not None:
                merges.append((*parts[0], *parts[1]))
            continue
        if tag != "c":
            continue
        where = _position(element.get("r"))
        row, column = (current, column_at + 1) if where is None else where
        current, column_at = row, column
        if row >= limits.max_rows or column >= limits.max_columns:
            raise ImportFailed("too_large")
        text = _cell(book, element)
        if text == "":
            continue
        cells_left -= 1
        if cells_left < 0:
            raise ImportFailed("too_large")
        rows.setdefault(row, {})[column] = text
    if not rows:
        return [], cells_left
    grid: list[list[str]] = [[] for _ in range(max(rows) + 1)]
    for index, cells in rows.items():
        line = [""] * (max(cells) + 1)
        for column, text in cells.items():
            line[column] = text
        grid[index] = line
    return _merged(grid, merges, cells_left)


def _merged(grid: list[list[str]], merges: list[tuple[int, int, int, int]], cells_left: int) -> tuple[list[Row], int]:
    """Put the text of each merged cell into its range, within the rows and columns the sheet has."""
    width = max((len(line) for line in grid), default=0)
    for top, left, bottom, right in merges:
        if top >= len(grid) or left >= len(grid[top]):
            continue
        text = grid[top][left]
        if not text or parse_cell(text).state != "text":
            continue
        for row in range(top, min(bottom, len(grid) - 1) + 1):
            line = grid[row]
            for column in range(left, min(right, width - 1) + 1):
                if column >= len(line):
                    line.extend([""] * (column + 1 - len(line)))
                if not line[column]:
                    cells_left -= 1
                    if cells_left < 0:
                        raise ImportFailed("too_large")
                    line[column] = text
    return grid, cells_left


def _declared_members(data: bytes) -> int:
    """The number of members the end of the ZIP declares, read before :mod:`zipfile` reads its directory; ZIP64 (65 535
    and more) counts as that many."""
    end = data.rfind(b"PK\x05\x06", max(0, len(data) - 22 - 65_535))
    if end < 0 or end + 22 > len(data):
        raise ImportFailed("xlsx_invalid")
    return int.from_bytes(data[end + 10 : end + 12], "little")


def _sheets(book: _Book, limits: TableLimits) -> list[str]:
    """The members of the visible sheets in the order of the workbook, after reading shared strings, styles and the
    date system."""
    office = next((path for kind, path in _relations(book, "").values() if kind == "officeDocument"), "xl/workbook.xml")
    if office not in book.names:
        raise ImportFailed("xlsx_invalid")
    relations = _relations(book, office)
    sheets: list[str] = []
    for element in _elements(book, office):
        tag = _local(element.tag)
        if tag == "workbookPr":
            book.date1904 = (element.get("date1904") or "").lower() in {"1", "true"}
        elif tag == "sheet" and (element.get("state") or "visible") == "visible":
            kind, path = relations.get(_attr(element, "id") or "", ("", ""))
            if kind == "worksheet":
                sheets.append(path)
    by_kind = {kind: path for kind, path in relations.values()}
    for element in _elements(book, by_kind.get("sharedStrings", ""), keep=frozenset({"si"})):
        if _local(element.tag) == "si":
            if len(book.shared) >= limits.max_cells:
                raise ImportFailed("too_large")
            book.shared.append(_text_of(element))
    book.dates = _date_styles(book, by_kind.get("styles"))
    return sheets


def read_xlsx(
    data: bytes,
    *,
    country: str,
    title: str | None = None,
    limits: TableLimits = DEFAULT_LIMITS,
    destatis_signs: bool | None = None,
) -> Table:
    """The table of an XLSX workbook (see the module text). ``country`` and ``title`` as for
    :func:`~earthx.processing.table_csv.read_csv`; text numbers without a clear decimal sign fall back to a comma in
    Germany, else to a point."""
    if len(data) > limits.max_bytes:
        raise ImportFailed("too_large")
    if not data.startswith(b"PK\x03\x04"):
        raise ImportFailed("not_a_table")
    if _declared_members(data) > limits.max_zip_members:
        raise ImportFailed("zip_too_large")
    style = "comma" if country == "DE" else "point"
    first: ImportFailed | None = None
    named: Table | None = None
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zipped:
            if len(zipped.infolist()) > limits.max_zip_members:
                raise ImportFailed("zip_too_large")
            book = _Book(zipped, _Budget(limits.max_unpacked_bytes), frozenset(zipped.namelist()))
            sheets = _sheets(book, limits)
            cells_left = limits.max_cells
            for part in sheets[: limits.max_sheets]:
                grid, cells_left = _sheet(book, part, limits, cells_left)
                try:
                    table = read_grid(
                        grid, country=country, title=title, limits=limits, destatis_signs=destatis_signs, style=style
                    )
                except ImportFailed as failed:
                    if failed.code == "too_large":
                        raise
                    first = first or failed
                    continue
                if table.key_form != "none":
                    return table
                named = named or table
    except (zipfile.BadZipFile, zipfile.LargeZipFile, NotImplementedError, EOFError, zlib.error, RuntimeError):
        raise ImportFailed("xlsx_invalid") from None
    except (ParseError, DefusedXmlException, ValueError):
        raise ImportFailed("xlsx_invalid") from None
    if named is not None:
        return named
    raise first or ImportFailed("empty")
