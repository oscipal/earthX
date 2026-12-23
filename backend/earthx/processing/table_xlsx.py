"""XLSX to grid: the sheets of an Office Open XML workbook as rows of cell texts (A21b PR 2, plan §5.1, §5.5).

Read with :mod:`zipfile` and :mod:`defusedxml` only (no DTD, no entity, nothing external), by local names, so strict
OOXML reads like the usual one. Nothing in the workbook is run or evaluated:

* **Formulas stay text** (Otto, A21b PR 2): a cell with a formula is the text ``=<formula>``, its stored result is not
  read, and :func:`~earthx.processing.table_cells.parse_cell` reads it as ``text``. Only XML parts are opened: the
  workbook, its relations, the shared strings, the styles and the sheets; macros (``vbaProject.bin``), pictures and
  external links never, not even where a relation names them as a sheet.
* **Numbers** are :class:`~earthx.processing.table_cells.Number` cells, read as their value whatever the decimal sign of
  the column; a number in a date format is its date (``2022-12-31``), so a head of dates names periods. Text cells go
  through the signs and number styles of :mod:`earthx.processing.table_cells` like a CSV cell.
* **Merged cells:** the text of a merged range of at most :data:`_MAX_MERGE_CELLS` cells is put into each of its cells
  (a head over several columns). A number is not copied: it is one value.
* **Sheets** (A21c F38): the visible sheets in order, at most
  :attr:`~earthx.processing.table_layout.TableLimits.max_sheets`; the one with the most key rows wins (a cover and a list
  of contents before the data do not), else the one with the most names; a sheet whose keys stand with their names in
  one cell, as a list of contents does, only where no other sheet holds a table; else the failure of the first.

**Limits** against bombs (plan §5.5, like A4), checked while reading:

* the file (50 MB); the members (1000) and the size of the central directory, both from the end record of the ZIP before
  :mod:`zipfile` reads the directory; a ZIP64 end is ``zip_too_large``; only stored and deflated members (bzip2 and LZMA
  unpack whole blocks before anything could count them): else ``xlsx_invalid``;
* the bytes unpacked over all parts (200 MB, counted as they are read, the sizes the ZIP declares are not trusted);
* the XML: depth 32, elements over all parts three times the cell limit, elements inside one cell or string item
  (:data:`_MAX_INSIDE`), cell formats 64 000; an element is dropped from memory once read;
* rows, columns and cells as for a CSV, a text of at most 32 767 characters (the limit of Excel) and all texts of the
  grid together, merged copies included, at most the size of the file limit.

Failures: ``not_a_table``, ``too_large``, ``zip_too_large``, ``xlsx_invalid`` and those of
:func:`~earthx.processing.table_layout.read_grid`. Pure functions on bytes, no file and no network (B9).
"""

from __future__ import annotations

import dataclasses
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

__all__ = ["named_sheet_grids", "read_xlsx", "sheet_grids"]

_MAX_DEPTH = 32
_MAX_TEXT = 32_767
_MAX_INSIDE = 1_000
_MAX_FORMATS = 64_000
_MAX_MERGES = 10_000
_MAX_MERGE_CELLS = 10_000
_DIRECTORY_ENTRY = 1024
_REF = re.compile(r"^\$?([A-Z]{1,3})\$?([1-9]\d{0,6})$")
#: The built-in number formats of dates (ECMA-376 §18.8.30); a custom one is a date where it holds d, m or y outside
#: quotes, brackets and escapes.
_DATE_FORMATS = frozenset({14, 15, 16, 17, 18, 19, 20, 21, 22, 45, 46, 47})
_DATE_CODE = re.compile(r'"[^"]*"|\[[^\]]*\]|\\.')


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _attr(element: Element, name: str) -> str | None:
    """An attribute by its local name, whatever its namespace (``r:id``)."""
    return next((value for key, value in element.attrib.items() if _local(key) == name), None)


def _digits(text: str | None) -> int | None:
    return int(text) if text and text.isascii() and text.isdigit() else None


@dataclass
class _Budget:
    """What the parts may still unpack to, the XML elements they may still hold, and the cells and characters of the
    grid."""

    unpacked: int
    elements: int
    cells: int
    chars: int

    def cell(self, text: str) -> None:
        self.cells -= 1
        self.chars -= len(text)
        if self.cells < 0 or self.chars < 0:
            raise ImportFailed("too_large")


class _Counted(io.RawIOBase):
    """A member of the ZIP that counts what it hands out against the budget."""

    def __init__(self, member: IO[bytes], budget: _Budget) -> None:
        self._member = member
        self._budget = budget

    def readable(self) -> bool:
        return True

    def readinto(self, buffer: memoryview) -> int:  # type: ignore[override]
        data = self._member.read(len(buffer))
        self._budget.unpacked -= len(data)
        if self._budget.unpacked < 0:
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


def _elements(
    book: _Book, name: str, keep: frozenset[str] = frozenset(), starts: frozenset[str] = frozenset(), inside: int = _MAX_INSIDE
) -> Iterator[tuple[str, Element]]:
    """``("end", element)`` for each element of an XML part, a ``keep`` element with at most ``inside`` elements below
    it, then dropped from its parent: memory holds one branch of the tree. ``("start", element)`` for the tags of
    ``starts``, without children yet. A part that is no XML file, or deeper than :data:`_MAX_DEPTH`, is ``xlsx_invalid``."""
    if name not in book.names:
        return
    if not name.lower().endswith((".xml", ".rels")) or book.zipped.getinfo(name).compress_type not in (
        zipfile.ZIP_STORED,
        zipfile.ZIP_DEFLATED,
    ):
        raise ImportFailed("xlsx_invalid")
    stack: list[Element] = []
    kept = below = 0
    with book.zipped.open(name) as member:
        stream = io.BufferedReader(_Counted(member, book.budget))
        for event, element in DefusedET.iterparse(stream, events=("start", "end"), forbid_dtd=True):
            tag = _local(element.tag)
            if event == "start":
                stack.append(element)
                book.budget.elements -= 1
                if len(stack) > _MAX_DEPTH or book.budget.elements < 0:
                    raise ImportFailed("xlsx_invalid" if len(stack) > _MAX_DEPTH else "too_large")
                if kept:
                    below += 1
                    if below > inside:
                        raise ImportFailed("xlsx_invalid")
                kept += tag in keep
                if tag in starts:
                    yield "start", element
                continue
            stack.pop()
            kept -= tag in keep
            if kept:
                continue
            below = 0
            yield "end", element
            if stack:
                stack[-1].remove(element)


def _text_of(element: Element) -> str:
    """The text of a string item (``si``, ``is``): its ``t`` and the ``t`` of its runs, without phonetic hints."""
    if _local(element.tag) == "t":
        return element.text or ""
    return "".join(_text_of(child) for child in element if _local(child.tag) in {"t", "r"})[:_MAX_TEXT]


def _relations(book: _Book, part: str) -> dict[str, tuple[str, str]]:
    """Id to type (its last path segment) and target of the relations of a part, the target as a member name."""
    folder, base = posixpath.split(part)
    found: dict[str, tuple[str, str]] = {}
    for _, element in _elements(book, posixpath.join(folder, "_rels", f"{base}.rels")):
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
    for _, element in _elements(book, part, keep=frozenset({"cellXfs"}), inside=_MAX_FORMATS):
        tag = _local(element.tag)
        if tag == "numFmt" and (number := _digits(element.get("numFmtId"))) is not None:
            custom[number] = element.get("formatCode") or ""
        elif tag == "cellXfs":
            formats.extend(_digits(xf.get("numFmtId")) or 0 for xf in element)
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
            return ("=" + (child.text or ""))[:_MAX_TEXT]
        if tag == "v":
            value = child.text
        elif tag == "is":
            return _text_of(child)
    if value is None:
        return ""
    if kind == "s":
        index = _digits(value.strip())
        return book.shared[index] if index is not None and index < len(book.shared) else ""
    if kind == "b":
        return "TRUE" if value.strip() == "1" else "FALSE"
    if kind == "d":
        return value.strip()[:10]
    if kind != "n":
        return value[:_MAX_TEXT]
    try:
        number = float(value)
    except ValueError:
        return value[:_MAX_TEXT]
    style = _digits(element.get("s") or "0")
    if style is not None and style in book.dates:
        date = _date_text(number, book.date1904)
        if date is not None:
            return date
    return Number(number)


def _position(ref: str) -> tuple[int, int]:
    """Row and column (from 0) of a reference such as ``B7``; another text is ``xlsx_invalid``."""
    found = _REF.match(ref)
    if not found:
        raise ImportFailed("xlsx_invalid")
    column = 0
    for letter in found.group(1):
        column = column * 26 + ord(letter) - 64
    return int(found.group(2)) - 1, column - 1


def _sheet(book: _Book, part: str, limits: TableLimits) -> list[Row]:
    """The grid of one sheet. A row without a number follows the row before it, a cell without a reference the cell
    before it."""
    rows: dict[int, list[str]] = {}
    merges: set[tuple[int, int, int, int]] = set()
    current, column_at = -1, -1
    for event, element in _elements(book, part, keep=frozenset({"c"}), starts=frozenset({"row"})):
        tag = _local(element.tag)
        if event == "start":
            number = element.get("r")
            current = current + 1 if number is None else (_digits(number) or 0) - 1
            if current < 0:
                raise ImportFailed("xlsx_invalid")
            column_at = -1
            continue
        if tag == "mergeCell" and len(merges) < _MAX_MERGES:
            ends = (element.get("ref") or "").split(":")
            if len(ends) == 2:
                (top, left), (bottom, right) = _position(ends[0]), _position(ends[1])
                merges.add((top, left, bottom, right))
            continue
        if tag != "c":
            continue
        reference = element.get("r")
        row, column = (max(current, 0), column_at + 1) if reference is None else _position(reference)
        current, column_at = row, column
        text = _cell(book, element)
        if text == "":
            continue
        if row >= limits.max_rows or column >= limits.max_columns:
            raise ImportFailed("too_large")
        book.budget.cell(text)
        line = rows.setdefault(row, [])
        if column >= len(line):
            line.extend([""] * (column + 1 - len(line)))
        line[column] = text
    if not rows:
        return []
    grid: list[list[str]] = [rows.get(index, []) for index in range(max(rows) + 1)]
    _merged(grid, merges, book.budget)
    return grid


def _merged(grid: list[list[str]], merges: set[tuple[int, int, int, int]], budget: _Budget) -> None:
    """Put the text of each merged cell into its range, within the rows and columns the sheet has; a range of more than
    :data:`_MAX_MERGE_CELLS` cells is no head and is left alone."""
    width = max((len(line) for line in grid), default=0)
    for top, left, bottom, right in sorted(merges):
        bottom, right = min(bottom, len(grid) - 1), min(right, width - 1)
        if top > bottom or left > right or (bottom - top + 1) * (right - left + 1) > _MAX_MERGE_CELLS:
            continue
        if left >= len(grid[top]):
            continue
        text = grid[top][left]
        if not text or parse_cell(text).state != "text":
            continue
        for row in range(top, bottom + 1):
            line = grid[row]
            if right >= len(line):
                line.extend([""] * (right + 1 - len(line)))
            for column in range(left, right + 1):
                if not line[column]:
                    budget.cell(text)
                    line[column] = text


def _check_end(data: bytes, limits: TableLimits) -> None:
    """The members and the size of the central directory that the end record of the ZIP declares, read before
    :mod:`zipfile` reads the directory; a ZIP64 end is ``zip_too_large``."""
    end = data.rfind(b"PK\x05\x06", max(0, len(data) - 22 - 65_535))
    if end < 0 or end + 22 > len(data):
        raise ImportFailed("xlsx_invalid")
    members = int.from_bytes(data[end + 10 : end + 12], "little")
    directory = int.from_bytes(data[end + 12 : end + 16], "little")
    zip64 = end >= 20 and data[end - 20 : end - 16] == b"PK\x06\x07"
    if zip64 or members > limits.max_zip_members or directory > limits.max_zip_members * _DIRECTORY_ENTRY:
        raise ImportFailed("zip_too_large")


def _sheets(book: _Book) -> list[tuple[str, str]]:
    """The names and members of the visible sheets in the order of the workbook, after reading shared strings, styles
    and the date system."""
    office = next((path for kind, path in _relations(book, "").values() if kind == "officeDocument"), "xl/workbook.xml")
    if office not in book.names:
        raise ImportFailed("xlsx_invalid")
    relations = _relations(book, office)
    sheets: list[tuple[str, str]] = []
    for _, element in _elements(book, office):
        tag = _local(element.tag)
        if tag == "workbookPr":
            book.date1904 = (element.get("date1904") or "").lower() in {"1", "true"}
        elif tag == "sheet" and (element.get("state") or "visible") == "visible":
            kind, path = relations.get(_attr(element, "id") or "", ("", ""))
            if kind == "worksheet":
                sheets.append((element.get("name") or "", path))
    by_kind = {kind: path for kind, path in relations.values()}
    for _, element in _elements(book, by_kind.get("sharedStrings", ""), keep=frozenset({"si"})):
        if _local(element.tag) == "si":
            book.budget.cell("")
            book.shared.append(_text_of(element))
    book.budget.cells += len(book.shared)
    book.dates = _date_styles(book, by_kind.get("styles"))
    return sheets


#: The order of the codes of the sheets of a workbook without a table: the most telling first.
_TELLS = {"level_resting": 0, "too_few_areas": 0, "no_region_key": 2, "empty": 3}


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
    style = "comma" if country == "DE" else "point"
    failures: list[ImportFailed] = []
    keyed: list[Table] = []
    named: list[Table] = []
    sheets = 0
    for grid in _grids(data, limits):
        sheets += 1
        try:
            table = read_grid(grid, country=country, title=title, limits=limits, destatis_signs=destatis_signs, style=style)
        except (RuntimeError, EOFError, zlib.error):
            raise ImportFailed("xlsx_invalid") from None
        except ImportFailed as failed:
            if failed.code == "too_large":
                raise
            # which sheet said it (B3): the number of the sheet, counted from 1, among the visible ones
            failures.append(ImportFailed(failed.code, (*failed.detail, f"sheet:{sheets}")))
            continue
        # which sheet the table is on, counted from 1 among the visible ones: the layout print of A28 reads it again
        (keyed if table.key_form != "none" else named).append(dataclasses.replace(table, sheet=sheets))
    # F38: the sheet with the most key rows, else the sheet with the most names. A sheet whose keys stand with their
    # names in one cell, as on a sheet of contents, does not count while another sheet holds a table. The first sheet
    # wins a tie.
    contents = [t for t in keyed if t.keys_in_name]
    keyed = [t for t in keyed if not t.keys_in_name]
    for tables in (keyed, named, contents):
        if tables:
            return max(tables, key=lambda t: (len(t.regions), -tables.index(t)))
    # The sheet that tells most why there is no table: few keys before any other code, a sheet without keys last, the
    # first sheet on a tie (A4: a cover sheet before a sheet of eight keys).
    told = min(failures, key=lambda f: (_TELLS.get(f.code, 1), failures.index(f)), default=ImportFailed("empty"))
    raise ImportFailed(told.code, (*told.detail, f"sheets:{sheets}"))


def sheet_grids(data: bytes, limits: TableLimits = DEFAULT_LIMITS) -> list[list[Row]]:
    """The grids of the visible sheets in order, at most :attr:`~earthx.processing.table_layout.TableLimits.max_sheets`,
    read under the limits of :func:`read_xlsx` and with its failures: for the form of a workbook the reader refused
    (A21c F38)."""
    return [grid for _, grid in _named_grids(data, limits)]


def named_sheet_grids(data: bytes, limits: TableLimits = DEFAULT_LIMITS) -> Iterator[tuple[str, list[Row]]]:
    """:func:`sheet_grids` with the name of each sheet, one sheet at a time: for the layout print of A28, which keeps
    only the sheet it needs."""
    return _named_grids(data, limits)


def _grids(data: bytes, limits: TableLimits) -> Iterator[list[Row]]:
    for _, grid in _named_grids(data, limits):
        yield grid


def _named_grids(data: bytes, limits: TableLimits) -> Iterator[tuple[str, list[Row]]]:
    if len(data) > limits.max_bytes:
        raise ImportFailed("too_large")
    if not data.startswith(b"PK\x03\x04"):
        raise ImportFailed("not_a_table")
    _check_end(data, limits)
    budget = _Budget(limits.max_unpacked_bytes, 3 * limits.max_cells, limits.max_cells, limits.max_bytes)
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zipped:
            if len(zipped.infolist()) > limits.max_zip_members:
                raise ImportFailed("zip_too_large")
            book = _Book(zipped, budget, frozenset(zipped.namelist()))
            for name, part in _sheets(book)[: limits.max_sheets]:
                yield name, _sheet(book, part, limits)
    except (zipfile.BadZipFile, zipfile.LargeZipFile, NotImplementedError, EOFError, zlib.error, RuntimeError):
        raise ImportFailed("xlsx_invalid") from None
    except (ParseError, DefusedXmlException):
        raise ImportFailed("xlsx_invalid") from None
