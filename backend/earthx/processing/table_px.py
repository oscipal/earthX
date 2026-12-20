"""PX (PC-Axis) to the table of the map (A21b PR 2, plan §5.1): the format of the Swiss Federal Statistical Office (A21e).

A PX file is a header of keywords (``KEYWORD[lang]("subkey")=value;``) and a block ``DATA=`` of one value per
combination of the variables of ``STUB`` and ``HEADING``, the last variable varying fastest. Read here, by an own reader
(``pyaxis`` brings ``requests``, plan §5.1):

* **Encoding:** ``CODEPAGE`` names it (UTF-8, ISO-8859-1/-15, Windows-1252); another name, or bytes that the named one
  does not read, are ``encoding``. Without ``CODEPAGE``: UTF-8, else Windows-1252, as for a CSV.
* **Header:** ``STUB``, ``HEADING``, ``VALUES``, ``CODES``, ``TIMEVAL`` (the variable of time and its format ``A1``,
  ``H1``, ``Q1``, ``M1``, ``W1``), ``UNITS`` (also per value of ``CONTVARIABLE``), ``TITLE``, ``CONTENTS``,
  ``DESCRIPTION``, ``NOTE``, ``NOTEX`` (they may name the Gebietsstand). Only the main language is read. ``KEYS`` (sparse
  data) is ``layout_unknown``.
* **Data:** a number with a decimal point; the dots of PX (``"."`` to ``"......"``) have the meaning their producer
  gives them in a note, so they are ``missing``, never a value; a dash is ``missing`` too (F24: zero only with the sign
  key of Destatis; F28). Other signs as in :func:`~earthx.processing.table_cells.parse_cell` (``x``, ``/``, ``*``). A
  number of values other than the product of the variables is ``px_invalid``.
* **Meanings of the signs:** ``DATASYMBOL1`` to ``DATASYMBOL6`` (the dots), ``DATASYMBOLNIL`` (the dash) and
  ``DATASYMBOLSUM`` are kept as :attr:`~earthx.processing.table_layout.Table.symbols` (main language, at most 20, each
  cut to 200 characters) and not applied, so the probe of A21c can show what the BFS means by them (F28).

Areas, periods and measures as in :mod:`earthx.processing.table_cube`. Limits: the file (50 MB), the dimensions, and the
product of the variables against the cell limit, checked before the data is read. Pure functions on bytes (B9).
"""

from __future__ import annotations

import dataclasses
import math
import re
from collections.abc import Sequence

from earthx.processing.table_cells import MISSING, Cell, parse_cell
from earthx.processing.table_csv import decode
from earthx.processing.table_cube import Cube, Dimension, cube_table
from earthx.processing.table_layout import DEFAULT_LIMITS, Table, TableLimits
from earthx.processing.vector_import import ImportFailed

__all__ = ["is_px", "px_symbols", "read_px"]

_CODEPAGES = {
    "utf-8": "utf-8",
    "utf8": "utf-8",
    "iso-8859-1": "latin-1",
    "iso8859-1": "latin-1",
    "latin1": "latin-1",
    "latin-1": "latin-1",
    "iso-8859-15": "iso-8859-15",
    "iso8859-15": "iso-8859-15",
    "windows-1252": "cp1252",
    "cp1252": "cp1252",
}
_CODEPAGE = re.compile(rb'(?:^|[;\n])\s*CODEPAGE\s*=\s*"([^"\r\n]{0,40})"')
_START = re.compile(r'^[A-Z][A-Z0-9-]*(?:\[[^\]\r\n]*\])?(?:\("[^\r\n]*"\))?\s*=')
_DATA = re.compile(rb"(?:^|[;\n])\s*DATA\s*=")
_TOKEN = re.compile(r'\s*(?:("[^"]*")|([;,=()\[\]])|([^\s";,=()\[\]]+))')
_DATA_TOKEN = re.compile(r'"[^"]*"|;|[^\s;",]+')
_DASHES = frozenset({"-", "–", "—", "−"})
_TLIST = {"A1": 4, "H1": 5, "Q1": 5, "M1": 6, "W1": 6}
_CONTEXT = ("TITLE", "CONTENTS", "DESCRIPTION", "NOTE", "NOTEX")
_SYMBOLS = 20
_SYMBOL_TEXT = 200

Key = tuple[str, tuple[str, ...]]


def is_px(data: bytes) -> bool:
    """Whether the bytes start like a PX file: a keyword first and a block ``DATA=``."""
    head = data[:4096].lstrip(b"\xef\xbb\xbf \t\r\n")
    return bool(_START.match(head[:400].decode("latin-1"))) and _DATA.search(data) is not None


def _decode(data: bytes, limits: TableLimits) -> str:
    if len(data) > limits.max_bytes:
        raise ImportFailed("too_large")
    data_at = _DATA.search(data)
    named = _CODEPAGE.search(data, 0, data_at.start() if data_at else len(data))
    if named is None:
        return decode(data, limits)
    codec = _CODEPAGES.get(named.group(1).decode("latin-1").strip().lower())
    if codec is None or b"\x00" in data[:65536]:
        raise ImportFailed("encoding")
    try:
        return data.decode(codec).lstrip("\ufeff")
    except UnicodeDecodeError:
        raise ImportFailed("encoding") from None


class _Tokens:
    """The tokens of the header: kind (``s`` a quoted text, ``p`` a sign, ``w`` a word), text, and where the token ends."""

    def __init__(self, text: str) -> None:
        self._text = text
        self.end = 0

    def next(self) -> tuple[str, str]:
        found = _TOKEN.match(self._text, self.end)
        if found is None or found.end() == self.end:
            raise ImportFailed("px_invalid")
        self.end = found.end()
        if found.group(1) is not None:
            return "s", found.group(1)[1:-1]
        if found.group(2) is not None:
            return "p", found.group(2)
        return "w", found.group(3)


def _statement(tokens: _Tokens) -> tuple[str, str | None, tuple[str, ...]]:
    """Keyword, language and subkeys up to the ``=``."""
    kind, word = tokens.next()
    if kind != "w":
        raise ImportFailed("px_invalid")
    language: str | None = None
    subkeys: list[str] = []
    kind, sign = tokens.next()
    if (kind, sign) == ("p", "["):
        language = tokens.next()[1]
        if tokens.next() != ("p", "]"):
            raise ImportFailed("px_invalid")
        kind, sign = tokens.next()
    if (kind, sign) == ("p", "("):
        while (token := tokens.next()) != ("p", ")"):
            if token[0] == "s":
                subkeys.append(token[1])
        kind, sign = tokens.next()
    if (kind, sign) != ("p", "="):
        raise ImportFailed("px_invalid")
    return word.upper(), language, tuple(subkeys)


def _header(text: str, limits: TableLimits) -> tuple[dict[Key, list[str]], int]:
    """The keywords of the main language with their values, and the position after ``DATA=``. Quoted texts that follow
    each other without a comma are one text; ``TLIST(A1, ...)`` is the item ``TLIST:A1``."""
    found: dict[Key, list[str]] = {}
    tokens = _Tokens(text)
    items = 0
    while True:
        items += 1
        keyword, language, subkeys = _statement(tokens)
        if keyword == "DATA":
            return found, tokens.end
        parts: list[list[str]] = []
        joined = False
        while (token := tokens.next()) != ("p", ";"):
            kind, word = token
            items += 1
            if items > limits.max_cells:
                raise ImportFailed("too_large")
            if kind == "w" and word.upper() == "TLIST":
                inner = []
                while (part := tokens.next()) != ("p", ")"):
                    inner.append(part[1])
                parts.append(["TLIST:" + (inner[1].upper() if len(inner) > 1 else "")])
            elif kind == "s" and joined:
                parts[-1].append(word)
            elif token != ("p", ","):
                parts.append([word])
            joined = kind == "s"
        if language is None:
            found[(keyword, subkeys)] = ["".join(part) for part in parts]


def _data(text: str, start: int, size: int) -> list[str]:
    """The tokens of the block ``DATA``, exactly ``size`` of them before the closing ``;``."""
    values: list[str] = []
    for found in _DATA_TOKEN.finditer(text, start):
        token = found.group(0)
        if token == ";":
            break
        if len(values) == size:
            raise ImportFailed("px_invalid")
        values.append(token)
    if len(values) != size:
        raise ImportFailed("px_invalid")
    return values


def _cell(token: str) -> Cell:
    """The cell of a data token (see the module text)."""
    text = token[1:-1].strip() if token.startswith('"') else token
    if not text or set(text) == {"."} or text in _DASHES:
        return MISSING
    return parse_cell(text, "point")


def _time_codes(codes: Sequence[str], form: str) -> tuple[str, ...]:
    """``20221`` of a quarter as ``2022Q1``, ``202205`` of a month as ``2022M05`` (``TLIST``), so the periods are read."""
    length = _TLIST.get(form)
    if length is None or form == "A1":
        return tuple(codes)
    letter = form[0]
    return tuple(
        f"{code[:4]}{letter}{code[4:]}" if len(code) == length and code.isdigit() else code for code in codes
    )


def _text(header: dict[Key, list[str]], keyword: str) -> str:
    return " ".join(" ".join(values) for (name, _), values in header.items() if name == keyword)


def _symbols(header: dict[Key, list[str]]) -> tuple[tuple[str, str], ...]:
    """The meanings of the signs the head states (``DATASYMBOL…``), in the order of the file."""
    found = [(name, " ".join(values)[:_SYMBOL_TEXT]) for (name, _), values in header.items() if name.startswith("DATASYMBOL")]
    return tuple(found[:_SYMBOLS])


def px_symbols(data: bytes, limits: TableLimits = DEFAULT_LIMITS) -> tuple[tuple[str, str], ...]:
    """Only the head of a PX file: the meanings of its signs (``DATASYMBOL…``), the data block left unread. Failures:
    ``not_a_table``, ``encoding``, ``too_large``, ``px_invalid``."""
    if not is_px(data):
        raise ImportFailed("not_a_table")
    header, _ = _header(_decode(data, limits), limits)
    return _symbols(header)


def read_px(data: bytes, *, country: str, title: str | None = None, limits: TableLimits = DEFAULT_LIMITS) -> Table:
    """The table of a PX file (see the module text). ``country`` and ``title`` as for
    :func:`~earthx.processing.table_csv.read_csv`. Failures: ``not_a_table``, ``encoding``, ``too_large``,
    ``px_invalid``, ``layout_unknown``, ``empty`` and those of :func:`~earthx.processing.table_cube.cube_table`."""
    text = _decode(data, limits)
    if not _START.match(text.lstrip()[:400]):
        raise ImportFailed("not_a_table")
    header, data_at = _header(text, limits)
    if any(name == "KEYS" for name, _ in header):
        raise ImportFailed("layout_unknown")
    variables = header.get(("STUB", ()), []) + header.get(("HEADING", ()), [])
    if not variables or len(set(variables)) != len(variables):
        raise ImportFailed("px_invalid")
    if len(variables) > limits.max_dimensions:
        raise ImportFailed("too_large")
    content = (header.get(("CONTVARIABLE", ())) or [""])[0]
    dimensions: list[Dimension] = []
    for name in variables:
        labels = header.get(("VALUES", (name,)))
        if not labels:
            raise ImportFailed("px_invalid")
        codes = header.get(("CODES", (name,)))
        codes = codes if codes and len(codes) == len(labels) else list(labels)
        timeval = header.get(("TIMEVAL", (name,)))
        role = None
        if timeval is not None:
            role = "time"
            form = next((item[6:] for item in timeval if item.startswith("TLIST:")), "")
            codes = list(_time_codes(codes, form))
        units = None
        if name == content:
            units = tuple((header.get(("UNITS", (label,))) or [None])[0] for label in labels)
        dimensions.append(Dimension(name, tuple(codes), tuple(labels), role, units))
    size = math.prod(len(dimension.codes) for dimension in dimensions)
    if size > limits.max_cells:
        raise ImportFailed("too_large")
    values = _data(text, data_at, size)
    cube = Cube(
        dimensions=tuple(dimensions),
        cell=lambda index: _cell(values[index]),
        context="\n".join(_text(header, keyword) for keyword in _CONTEXT),
        unit=(header.get(("UNITS", ())) or [None])[0],
        label=_text(header, "CONTENTS") or _text(header, "TITLE") or None,
    )
    table = cube_table(cube, country=country, title=title, limits=limits)
    return dataclasses.replace(table, symbols=_symbols(header))
