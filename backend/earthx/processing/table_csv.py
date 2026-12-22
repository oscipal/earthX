"""CSV to grid: encoding, delimiter and limits of a statistics table (A21b, plan §5.1, §5.5, §5.6).

* **Not a table:** a page of HTML or XML, JSON or a ZIP is ``not_a_table`` (a link that leads to a page, plan §8.2).
* **Encoding:** UTF-8 with or without BOM, else Windows-1252 (older GENESIS output is ISO-8859-1, which it reads),
  else ``encoding``. UTF-16 and a NUL byte are ``encoding``: nothing is guessed beyond that.
* **Delimiter:** semicolon, comma, tab or bar, by the rows of the first 64 KB that carry the same number of fields. The
  rows of a GENESIS preamble have fewer fields than the data and do not decide (``csv.Sniffer`` does not cope with
  them, so it is not used). The delimiter also sets the decimal sign a column without clear sign falls back to:
  ``;`` a comma, the others a point.
* **Limits** (:class:`~earthx.processing.table_layout.TableLimits`): 50 MB, a million rows, 500 columns; beyond them
  ``too_large``. A field longer than the limit of :mod:`csv` is ``csv_invalid``.

Nothing is evaluated: a cell that starts with ``=`` stays text (:mod:`earthx.processing.table_cells`). Pure functions
on bytes, no file and no network (B9).
"""

from __future__ import annotations

import csv
import io
from collections import Counter

from earthx.processing.table_layout import DEFAULT_LIMITS, Table, TableLimits, read_grid
from earthx.processing.vector_import import ImportFailed

__all__ = ["decode", "delimiter_of", "read_csv"]

_SAMPLE_BYTES = 64 * 1024
_SAMPLE_LINES = 300
_DELIMITERS = (";", ",", "\t", "|")
_STYLE = {";": "comma", ",": "point", "\t": "point", "|": "point"}
_PAGE = (b"<html", b"<!doctype", b"<body", b"<head", b"<?xml", b"<svg")


def decode(data: bytes, limits: TableLimits = DEFAULT_LIMITS) -> str:
    """The text of a CSV file (see the module text)."""
    if len(data) > limits.max_bytes:
        raise ImportFailed("too_large")
    head = data[:2048].lstrip(b"\xef\xbb\xbf \t\r\n").lower()
    if head.startswith((b"pk\x03\x04", b"%pdf", b"{", b"[", b"\x1f\x8b")) or any(tag in head for tag in _PAGE):
        raise ImportFailed("not_a_table")
    if data.startswith((b"\xff\xfe", b"\xfe\xff")) or b"\x00" in data[:_SAMPLE_BYTES]:
        raise ImportFailed("encoding")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        pass
    try:
        return data.decode("cp1252")
    except UnicodeDecodeError:
        raise ImportFailed("encoding") from None


def delimiter_of(text: str) -> str:
    """The delimiter of the rows that carry the most fields alike (see the module text); a semicolon for a text of one
    field per row."""
    sample = "\n".join(text[:_SAMPLE_BYTES].splitlines()[:_SAMPLE_LINES])
    best, best_score = ";", (0, 0)
    for delimiter in _DELIMITERS:
        try:
            widths = [len(row) for row in csv.reader(io.StringIO(sample), delimiter=delimiter) if row]
        except csv.Error:
            continue
        mode, rows = Counter(width for width in widths if width >= 2).most_common(1)[0] if any(
            width >= 2 for width in widths
        ) else (0, 0)
        if (rows, mode) > best_score:
            best, best_score = delimiter, (rows, mode)
    return best


def read_csv(
    data: bytes,
    *,
    country: str,
    title: str | None = None,
    limits: TableLimits = DEFAULT_LIMITS,
    destatis_signs: bool | None = None,
) -> Table:
    """The table of a CSV file: GENESIS output (table and flat file) and other CSV. ``country`` (``DE``, ``CH``) comes
    from the source and the regions of the entry, ``title`` is the title of the entry (it may name the Gebietsstand).
    Failures are an :class:`~earthx.processing.vector_import.ImportFailed` with ``not_a_table``, ``encoding``,
    ``too_large``, ``csv_invalid``, ``empty``, ``layout_unknown`` or ``no_region_key``."""
    text = decode(data, limits)
    delimiter = delimiter_of(text)
    grid: list[list[str]] = []
    cells = 0
    try:
        for row in csv.reader(io.StringIO(text), delimiter=delimiter):
            cells += len(row)
            if len(grid) >= limits.max_rows or len(row) > limits.max_columns or cells > limits.max_cells:
                raise ImportFailed("too_large")
            grid.append([cell.strip() for cell in row])
    except csv.Error:
        raise ImportFailed("csv_invalid") from None
    while grid and not any(grid[-1]):
        grid.pop()
    return read_grid(
        grid, country=country, title=title, limits=limits, destatis_signs=destatis_signs, style=_STYLE[delimiter],
        frame=delimiter == ";",
    )
