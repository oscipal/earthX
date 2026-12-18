"""The cells of a statistics table (A21b, docs/plans/anzeige/a21-statistik-auf-der-karte.md §5.3, §5.4).

A cell is first read for its **sign** (``.`` confidential, ``x`` not applicable, ``…`` missing, ``/`` unreliable, a dash
zero or missing, plan §5.4) and only then as a number, so a sign is never read as a number or as 0. Numbers follow the
style of their column (comma or point as the decimal sign, grouped thousands with a dot, comma, space or apostrophe), the
Swiss apostrophe included. Text that is neither a sign nor a number is a cell of state ``text``; a spreadsheet formula
(``=HYPERLINK(...)``) is such text: nothing here evaluates a cell, and a label keeps its words only (:func:`clean_label`
drops control characters). A future export of a label to a spreadsheet must escape it again.

Pure functions, no I/O: the worker core (KLAERUNGEN B9).
"""

from __future__ import annotations

import calendar
import math
import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass

__all__ = [
    "FLAGS",
    "MISSING",
    "STATES",
    "Cell",
    "Number",
    "clean_label",
    "column_style",
    "extract_period",
    "is_unit",
    "parse_cell",
    "plain",
    "split_unit",
    "value_kind",
]

#: The state of a cell. ``zero`` is the dash of a German table (value 0), ``text`` a cell that is neither sign nor number.
STATES = ("value", "zero", "confidential", "not_applicable", "unreliable", "missing", "text")
#: The marks of a number (plan §5.4): ``( )``, ``p``, ``r``, ``s``/``e``.
FLAGS = ("limited", "provisional", "revised", "estimated")
_SIGNS = {
    ".": "confidential",
    "*": "confidential",
    "x": "not_applicable",
    "…": "missing",
    "...": "missing",
    "..": "missing",
    "/": "unreliable",
}
_DASHES = frozenset({"-", "–", "—", "−"})
_EMPTY = frozenset({"", "na", "n.a.", "n.a", "k.a.", "k.a", "n/a"})
_FLAG_LETTERS = {"p": "provisional", "r": "revised", "s": "estimated", "e": "estimated"}
_SPACES = re.compile("[\u00a0\u2007\u2009\u202f]")
#: Grouped thousands: a dot, an apostrophe or a space with a decimal comma; a comma, an apostrophe or a space with a point.
#: A group of thousands never starts with 0: ``0.125`` is a decimal fraction in a file with a decimal point.
_COMMA = re.compile(r"^[+-]?([1-9]\d{0,2}(?:[. ']\d{3})+|\d+)(,\d+)?$")
_POINT = re.compile(r"^[+-]?([1-9]\d{0,2}(?:[, ']\d{3})+|\d+)(\.\d+)?$")
_FLAG_TAIL = re.compile(r"^(.*\d)\s?([prse])$", re.IGNORECASE)
MAX_LABEL = 200
#: A number of a statistics table is shorter than this and below this value; anything else is text, not a value.
MAX_NUMBER_CHARS = 64
MAX_VALUE = 1e15


@dataclass(frozen=True, slots=True)
class Cell:
    """One value cell: ``value`` is set for the states ``value`` and ``zero`` only; ``flag`` is one of :data:`FLAGS`."""

    value: float | None
    state: str
    flag: str | None = None

    @property
    def has_value(self) -> bool:
        return self.value is not None


MISSING = Cell(None, "missing")
_TEXT = Cell(None, "text")


class Number(str):
    """A cell a spreadsheet stored as a number (A21b PR 2): its text is the plain form of the value, and it is read as
    that value whatever the decimal sign of its column, so ``1.234`` of a German workbook stays 1.234. No attributes, so
    it costs no more memory than its text."""

    __slots__ = ()

    def __new__(cls, value: float) -> Number:
        text = str(int(value)) if math.isfinite(value) and value.is_integer() and abs(value) < MAX_VALUE else repr(value)
        return super().__new__(cls, text)

    @property
    def value(self) -> float:
        return float(self)


def plain(text: object) -> str:
    """Lower case without accents, ``ß`` as ``ss``: the form in which names and words are compared."""
    folded = unicodedata.normalize("NFKD", str(text or "").replace("ß", "ss").replace("ẞ", "ss").lower())
    return "".join(char for char in folded if not unicodedata.combining(char))


def clean_label(text: str) -> str:
    """A label as it is shown: control characters gone, blanks collapsed, at most :data:`MAX_LABEL` characters.
    Nothing else changes, so the wording of the source stays (plan §6.6)."""
    kept = "".join(" " if unicodedata.category(char) in {"Cc", "Cf", "Zl", "Zp"} else char for char in text)
    return " ".join(kept.split())[:MAX_LABEL]


def _number(text: str, style: str) -> float | None:
    if not (_COMMA if style == "comma" else _POINT).match(text):
        return None
    digits = re.sub(r"[ ']", "", text)
    digits = digits.replace(".", "").replace(",", ".") if style == "comma" else digits.replace(",", "")
    return float(digits)


def _normal(text: str) -> str:
    text = _SPACES.sub(" ", str(text)).replace("’", "'").strip()
    return "-" + text[1:] if text.startswith("−") and len(text) > 1 else text


def parse_cell(text: str, style: str = "comma", *, destatis: bool = False) -> Cell:
    """The cell of a text. ``style`` is ``comma`` (decimal comma) or ``point`` (:func:`column_style`); ``destatis`` says
    that a dash means zero (plan §5.4: only tables whose publisher uses the sign key of the Federal Statistical Office),
    otherwise it means ``missing``."""
    if isinstance(text, Number):
        return Cell(text.value, "value") if math.isfinite(text.value) and abs(text.value) <= MAX_VALUE else _TEXT
    cell = _normal(text)
    low = cell.lower()
    if low in _EMPTY:
        return MISSING
    if low in _SIGNS:
        return Cell(None, _SIGNS[low])
    if cell in _DASHES:
        return Cell(0.0, "zero") if destatis else MISSING
    if len(cell) > MAX_NUMBER_CHARS:
        return _TEXT
    limited = len(cell) > 2 and cell.startswith("(") and cell.endswith(")")
    if limited:
        cell = cell[1:-1].strip()
    flag: str | None = None
    tail = _FLAG_TAIL.match(cell)
    if tail:
        cell, flag = tail.group(1).strip(), _FLAG_LETTERS[tail.group(2).lower()]
    if cell.endswith("%"):
        cell = cell[:-1].rstrip()
    value = _number(cell, style)
    if value is None or abs(value) > MAX_VALUE:
        return _TEXT
    return Cell(value, "value", "limited" if limited else flag)


def column_style(texts: Iterable[str], fallback: str) -> str:
    """The number style of one column (plan §5.1): ``comma`` or ``point``, by the cells that only one style reads
    (``1,5`` and ``1.234,5`` are comma, ``1.5`` and ``1,234.5`` are point); ``fallback`` where the column has none."""
    comma = point = 0
    for text in texts:
        if isinstance(text, Number):
            continue
        cell = _normal(text)
        in_comma, in_point = bool(_COMMA.match(cell)), bool(_POINT.match(cell))
        comma += in_comma and not in_point
        point += in_point and not in_comma
    if comma == point:
        return fallback
    return "comma" if comma > point else "point"


# --- units and kinds (plan §5.3) -------------------------------------------------------------------------------------

_UNIT = re.compile(
    r"^(?:in\s+)?(?:anzahl|number|nombre|prozent|percent|%|‰|promille|eur(?:o)?|chf|fr\.?|mio\.?(?:\s+\w+)?|tsd\.?(?:\s+\w+)?"
    r"|1[\s.]?000(?:\s+\w+)?|km[²2]|m[²2]|ha|t|kg|personen|einwohner|betriebe|je\s+.+|pro\s+.+|per\s+.+)$",
    re.IGNORECASE,
)
_UNIT_BRACKET = re.compile(r"^(.*\S)\s*[(\[]([^()\[\]]{1,40})[)\]]$")
_UNIT_IN = re.compile(r"^(.*\S)\s+in\s+(.{1,30})$", re.IGNORECASE)
_RATE_EXACT = frozenset({"je", "pro", "per", "prozent", "percent", "percentage", "rate", "%", "‰"})
_RATE_PART = ("anteil", "quote", "durchschnitt", "mittel", "median", "dichte", "index")
_COUNT_EXACT = frozenset(
    {"anzahl", "personen", "einwohner", "betriebe", "eur", "euro", "t", "ha", "number", "persons", "inhabitants"}
)


def is_unit(text: str) -> bool:
    """Whether the whole text is a unit of the vocabulary of plan §5.3 (``Anzahl``, ``%``, ``in 1 000``, ``je km²``)."""
    return bool(_UNIT.match(" ".join(text.split())))


def split_unit(label: str) -> tuple[str, str | None]:
    """A column label and its unit: ``Fläche (km²)`` and ``Fläche in km²`` give ``Fläche`` and ``km²`` where the part
    in brackets or after ``in`` is a unit; a code-and-label name of a GENESIS flat file (``BEV__Bevölkerung__Anzahl``)
    gives its label and unit. The wording of the source stays."""
    text = " ".join(label.split())
    parts = [part.strip() for part in text.split("__") if part.strip()]
    if len(parts) >= 2:
        unit = parts[-1] if len(parts) >= 3 and is_unit(parts[-1]) else None
        body = parts[1:-1] if unit else parts[1:]
        return clean_label(" ".join(body) or parts[0]), unit
    for pattern in (_UNIT_BRACKET, _UNIT_IN):
        found = pattern.match(text)
        if found and is_unit(found.group(2)):
            return clean_label(found.group(1)), found.group(2).strip()
    return clean_label(text), None


def value_kind(name: str, unit: str | None) -> str:
    """``rate`` where unit or name says %, ``je``, ``pro``, share, average and the like, ``count`` for ``Anzahl``,
    persons, EUR and the like without ``je``, otherwise ``unknown`` (shown as a rate, never converted; plan §5.3)."""
    text = f"{name} {unit or ''}".lower()
    words = re.findall(r"[a-zäöüß²]+", text)
    if "%" in text or "‰" in text or any(word in _RATE_EXACT for word in words):
        return "rate"
    if any(part in word for word in words for part in _RATE_PART):
        return "rate"
    if any(word in _COUNT_EXACT or word.startswith("einwohner") for word in words):
        return "count"
    return "unknown"


# --- periods ---------------------------------------------------------------------------------------------------------

_MONTHS = {
    name: number
    for number, names in enumerate(
        (
            ("januar", "jan", "january"),
            ("februar", "feb", "february"),
            ("märz", "marz", "maerz", "mär", "mar", "march"),
            ("april", "apr"),
            ("mai", "may"),
            ("juni", "jun", "june"),
            ("juli", "jul", "july"),
            ("august", "aug"),
            ("september", "sep", "sept"),
            ("oktober", "okt", "oct", "october"),
            ("november", "nov"),
            ("dezember", "dez", "dec", "december"),
        ),
        start=1,
    )
    for name in names
}
_DATE_DMY = re.compile(r"(?<![\d.])(\d{1,2})\.\s?(\d{1,2})\.\s?(\d{4})(?!\d)")
_DATE_ISO = re.compile(r"(?<![\d-])(\d{4})-(\d{2})-(\d{2})(?![\d-])")
_MONTH_ISO = re.compile(r"(?<![\d-])(\d{4})-(\d{2})(?![\d-])")
_MONTH_NAME = re.compile(r"(?<![a-zäöü])([a-zäöü]{3,9})\.?\s+(\d{4})(?!\d)", re.IGNORECASE)
_YEAR = re.compile(r"(?<![\d.,/-])((?:19|20)\d{2})(?![\d/-]|[.,]\d)")
_GLUE = re.compile(r"\b(?:am|zum|im|per|stichtag|jahr|year|monat|zeit|datum|stand|vom|ab|zur)\b", re.IGNORECASE)


def month_of(word: str) -> int | None:
    """The number of a month named by a German or English word or abbreviation, else ``None``."""
    return _MONTHS.get(plain(word).strip("."))


def _valid(year: int, month: int, day: int) -> bool:
    return 1900 <= year <= 2100 and 1 <= month <= 12 and 1 <= day <= calendar.monthrange(year, month)[1]


def extract_period(text: str) -> tuple[str | None, str]:
    """The period named in a header text and the rest of it: ``2022`` (a year), ``2022-12-31`` (a date), ``2022-05`` (a
    month). ``Bevölkerung am 31.12.2022`` gives ``("2022-12-31", "Bevölkerung")``; a text with two years (``2022/23``,
    ``2019-2021``) or with ``Gebietsstand`` names no period. The rest loses the words that only introduce a date."""
    low = plain(text)
    if re.search(r"gebietsstand|\bgs\b", low):
        return None, text
    found: tuple[str, re.Match[str]] | None = None
    for pattern, build in (
        (_DATE_DMY, lambda m: (int(m[3]), int(m[2]), int(m[1]))),
        (_DATE_ISO, lambda m: (int(m[1]), int(m[2]), int(m[3]))),
    ):
        match = pattern.search(text)
        if match and _valid(*build(match)):
            year, month, day = build(match)
            found = (f"{year:04d}-{month:02d}-{day:02d}", match)
            break
    if found is None:
        match = _MONTH_ISO.search(text)
        if match and _valid(int(match[1]), int(match[2]), 1):
            found = (f"{int(match[1]):04d}-{int(match[2]):02d}", match)
    if found is None:
        for match in _MONTH_NAME.finditer(text):
            month = month_of(match[1])
            if month and _valid(int(match[2]), month, 1):
                found = (f"{int(match[2]):04d}-{month:02d}", match)
                break
    if found is None:
        years = {match[1] for match in _YEAR.finditer(text)}
        if len(years) != 1 or re.search(r"(?:19|20)\d{2}\s*(?:[-–/]|bis)\s*\d{2,4}", text):
            return None, text
        match = _YEAR.search(text)
        assert match is not None
        found = (match[1], match)
    period, match = found
    rest = text[: match.start()] + " " + text[match.end() :]
    rest = _GLUE.sub(" ", rest)
    return period, " ".join(rest.replace("()", " ").replace(":", " ").split()).strip(" ,;-–/")
