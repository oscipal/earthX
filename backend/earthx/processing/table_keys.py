"""Area keys of a statistics table and their match to the boundary sets (A21b, plan §3.1–§3.4).

**Keys first, names only as a fallback** (F4): a German key is an ARS or AGS (2, 5, 8 or 12 digits; 3 and 9 digits are
Regierungsbezirk and Gemeindeverband, which rest, A21f), a Swiss one a BFS number. Excel loses the leading zero of
``01001``; a column of 4, 7 or 11 digits is padded by one zero, but only where the padded values then hit a set (§3.2).

**Stand:** a table belongs to the boundaries of its Gebietsstand and is never converted to another (F3). ``Gebietsstand
01.01.2023`` and ``GS ab 01.01.23`` are the VG250 of 31.12.2022, a stand in the middle of a year the 31.12. of that year
(F15, Otto 17.12.2026). A table that *names* a stand the platform does not hold is ``stand_missing``, even if another
stand would hit 90 %: ``Gebietsstand 2023`` and ``GS 2023`` are the 31.12.2022 (F23); the word without a readable stand
(``Gebietsstand unbekannt``) is ``stand_unclear`` (F26); ``Stand: 2023`` and ``Kreise 2023`` name none, they are the time of
the values (Otto, 18.12.2026).
Without a stated stand the one with the most hits wins; on a tie the youngest stand that is not after the youngest
period of the data (§3.4).

**Match** (§3.2): of the rows of one level at least 90 % must hit (names: 95 %, unambiguous), and no key may come twice
for one period. A table of mixed levels (Länder and Gemeinden, as GENESIS prints) shows the finest level with at least
10 areas; the other rows are counted. Every refusal is a short ``note``; nothing here names a key, a name or an address.

Pure functions, no I/O (B9).
"""

from __future__ import annotations

import calendar
import datetime
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from earthx.catalog.boundaries import normal_key
from earthx.processing.table_cells import Cell, month_of, plain

if TYPE_CHECKING:
    from earthx.processing.table_layout import Table

__all__ = [
    "MIN_AREAS",
    "RESTING_LENGTHS",
    "BoundaryKeys",
    "Match",
    "StatedStand",
    "key_cell",
    "key_index",
    "key_level",
    "key_lookup",
    "match_regions",
    "normal_name",
    "stated_stands",
    "valued_areas",
    "values_by_key",
]

#: An area table needs this many areas to be a map (plan §3.2 step 4, §6.1).
MIN_AREAS = 10
KEY_SHARE = 0.90
NAME_SHARE = 0.95
_DE_STRICT = frozenset({2, 3, 5, 8, 9, 12})
#: The lengths of a German key of a level that rests: Regierungsbezirk and Gemeindeverband (A21f).
_RESTING = frozenset({3, 9})
#: The lengths of a German key of a level that rests (Regierungsbezirk, Gemeindeverband; A21f).
RESTING_LENGTHS = _RESTING
#: A German key whose leading zero Excel took: one digit short of a valid length. A state number of one digit is not put
#: back: a column of 1 to 9 is far more often a count than a state.
_DE_REPAIR = {4: 5, 7: 8, 11: 12}
_FINER = {"municipality": 3, "district": 2, "state": 1}
_KEY_CELL = re.compile(r"^\s*(\d{1,12})(?!\d|[.,']\d)(.*)$", re.DOTALL)


# --- stated stands (F15) ---------------------------------------------------------------------------------------------

_STAND = re.compile(r"(gebietsstand|\bgs\b)\W{0,3}(?:(?:ab|vom|zum|am)\s+)?(.{0,24})")
# What follows a date or a year must not continue the number (``2023.5``, ``2023,5``); a full stop that ends the sentence
# does not (``Gebietsstand 01.01.2023.``).
_STAND_DATE = re.compile(r"(\d{1,2})\.\s?(\d{1,2})\.\s?(\d{4}|\d{2})(?!\d|[.,]\d)")
_STAND_ISO = re.compile(r"(\d{4})-(\d{2})-(\d{2})(?!\d)")
_STAND_NAMED = re.compile(r"(\d{1,2})\.?\s?([a-z]{3,9})\.?\s?(\d{4})(?!\d|[.,]\d)")
_STAND_YEAR = re.compile(r"(19\d{2}|20\d{2})(?!\d|[.,]\d)")
_STAND_DAY = re.compile(r"\d{1,2}\.\d{1,2}\.(?!\s?\d)")


@dataclass(frozen=True, slots=True)
class StatedStand:
    """What a text says of its Gebietsstand. ``kind``: ``date`` (``date`` is the reference date of the VG250 it means,
    F15; ``Gebietsstand JJJJ`` and ``GS JJJJ`` are the 31.12. of the year before), ``annual`` (a day without a year, or
    ``jeweiliger Gebietsstand``: the stand changes with the period) or ``undated`` (the word without a readable stand: ``stand_unclear``, F26)."""

    kind: str
    date: datetime.date | None = None


def _day_of(rest: str) -> tuple[int, int, int] | None:
    """Day, month and year at the start of ``rest`` (``31.12.2022``, ``31.12.22``, ``2022-12-31``, ``31. Dezember 2022``),
    ``None`` where there is none or the day does not exist."""
    if found := _STAND_DATE.match(rest):
        day, month, year = int(found[1]), int(found[2]), int(found[3])
        if year < 100:
            year += 1900 if year > 50 else 2000
    elif found := _STAND_ISO.match(rest):
        year, month, day = int(found[1]), int(found[2]), int(found[3])
    elif (found := _STAND_NAMED.match(rest)) and month_of(found[2]):
        day, month, year = int(found[1]), month_of(found[2]) or 0, int(found[3])
    else:
        return None
    if not (1900 <= year <= 2100 and 1 <= month <= 12 and 1 <= day <= calendar.monthrange(year, month)[1]):
        return None
    return day, month, year


def stated_stands(text: str) -> tuple[StatedStand, ...]:
    """Every statement of a Gebietsstand in a text, in the order they stand (plan §2.6: a date with a year first, then a
    year, a day without year is ``annual``; a number followed by a dot or a digit is never a year)."""
    low = plain(text)
    found: list[StatedStand] = []
    for match in _STAND.finditer(low):
        rest = match.group(2)
        given = _day_of(rest)
        if given is not None:
            # 01.01.JJJJ is the VG250 of the 31.12. before; 31.12. and a stand in the middle of the year are the
            # 31.12. of that year (F15).
            day, month, year = given
            found.append(StatedStand("date", datetime.date(year - 1 if (day, month) == (1, 1) else year, 12, 31)))
            continue
        year_only = _STAND_YEAR.match(rest)
        if year_only:
            # "Gebietsstand JJJJ" and "GS JJJJ" are the VG250 of the 31.12. before (F15, Otto 18.12.2026): until A21e
            # mostly stand_missing.
            found.append(StatedStand("date", datetime.date(int(year_only.group(1)) - 1, 12, 31)))
        elif _STAND_DAY.match(rest) or "jeweilig" in low:
            found.append(StatedStand("annual"))
        else:
            found.append(StatedStand("undated"))
    return tuple(found)


# --- key cells -------------------------------------------------------------------------------------------------------


def key_cell(text: str, country: str, *, repair: bool = False) -> tuple[str, str | None] | None:
    """The key and the name of a cell that holds an area key, or ``None``: ``09162 München, Landeshauptstadt`` gives
    ``("09162", "München, Landeshauptstadt")``, a cell of digits alone ``(digits, None)``. A cell of a number with a
    decimal sign or a group (``12.345``, ``12345,5``) is no key; a rest that does not start with a letter is none either.
    DE: 2, 3, 5, 8, 9, 12 digits (with ``repair`` also 4, 7, 11); CH: 1 to 4 digits."""
    found = _KEY_CELL.match(text)
    if not found:
        return None
    digits, rest = found.group(1), found.group(2).strip(" ,;:-–\t")
    if country == "DE":
        ok = len(digits) in _DE_STRICT or (repair and len(digits) in _DE_REPAIR)
    elif country == "CH":
        ok = 1 <= len(digits) <= 4 and digits[0] != "0"
    else:
        raise ValueError(f"unknown country {country!r}")
    if not ok or (rest and not rest[0].isalpha()):
        return None
    return digits, rest or None


# --- names (F4) ------------------------------------------------------------------------------------------------------

_NAME_TAIL = frozenset({"stadt", "markt", "gemeinde", "landeshauptstadt", "hansestadt"})


def normal_name(name: str) -> str:
    """The comparable form of an area name (plan §3.3): lower case, no accents, ``ß`` as ``ss``, no bracket, ``St.`` as
    ``sankt``, punctuation as blanks, a trailing ``Stadt``/``Markt``/``Gemeinde`` dropped. Compared exactly, never fuzzy."""
    text = re.sub(r"\([^()]*\)", " ", plain(name))
    text = re.sub(r"\bst\.", "sankt ", text)
    words = re.sub(r"[^a-z0-9]+", " ", text).split()
    while len(words) > 1 and words[-1] in _NAME_TAIL:
        words.pop()
    return " ".join(words)


# --- boundary sets and the match -------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class BoundaryKeys:
    """The keys of one built boundary set at one stand, as the shell reads them from ``earthx_boundary_key`` and hands to
    the core: ``keys`` maps the normalised key (plan §3.1) to the official name."""

    set_id: str
    country: str
    level: str
    stand: str
    keys: Mapping[str, str]


@dataclass(frozen=True, slots=True)
class Match:
    """The outcome of :func:`match_regions`. ``note`` is ``None`` for a match, else the reason there is no map
    (``no_region_key``, ``key_duplicate``, ``extra_dimension``, ``no_boundaries``, ``stand_unclear``, ``stand_missing``, ``too_few_areas``,
    ``names_ambiguous``, ``keys_unmatched``). ``keys`` is the boundary key of each region of the table, ``None`` for a row
    of another level or without a hit. ``wanted`` is the reference date a table names that no set holds."""

    note: str | None
    set_id: str | None = None
    level: str | None = None
    stand: str | None = None
    keys: tuple[str | None, ...] = ()
    rows_level: int = 0
    rows_other_level: int = 0
    #: Of the other rows, those of a level that rests (Regierungsbezirk, Gemeindeverband; A21f): off the map, no miss and
    #: named apart (F40, Otto 20.12.2026).
    rows_resting: int = 0
    matched: int = 0
    by_name: bool = False
    repaired: bool = False
    wanted: datetime.date | None = None
    shares: Mapping[str, float] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return self.note is None


def _ars_level(ars: str) -> str | None:
    """The level of a 12-digit ARS by its zeros; ``None`` for Regierungsbezirk and Gemeindeverband (A21f)."""
    if ars[9:] != "000":
        return "municipality"
    if ars[5:9] != "0000":
        return None
    if ars[3:5] != "00":
        return "district"
    return "state" if ars[2] == "0" else None


def _row(digits: str, repaired: bool) -> tuple[str | None, str] | None:
    """Level and lookup form of a German key: the 12-digit ARS (padded), or the 8-digit AGS of a municipality."""
    if repaired:
        digits = digits.rjust(_DE_REPAIR.get(len(digits), len(digits)), "0")
    if len(digits) == 2:
        return "state", digits.ljust(12, "0")
    if len(digits) == 5:
        return "district", digits.ljust(12, "0")
    if len(digits) == 8:
        return "municipality", digits
    if len(digits) == 12:
        return _ars_level(digits), digits
    return None


def key_level(digits: str, repaired: bool = False) -> str | None:
    """The level a German key names by its length (``state``, ``district``, ``municipality``; a 12-digit ARS by its
    parts), ``None`` for another length."""
    found = _row(digits, repaired)
    return found[0] if found else None


def key_lookup(digits: str, repaired: bool = False) -> tuple[str | None, str] | None:
    """Level and lookup form of a German key, as the match looks it up in :func:`key_index`; ``None`` for a length
    that is no key."""
    return _row(digits, repaired)


def key_index(boundary: BoundaryKeys) -> dict[str, str]:
    """Lookup form to boundary key of one set, as the match uses it."""
    return _index(boundary)


def _index(boundary: BoundaryKeys) -> dict[str, str]:
    """Lookup form to boundary key. A municipality is also found by its AGS (``ARS`` without the four digits of the
    Gemeindeverband); an AGS that two keys share is left out."""
    index = {key: key for key in boundary.keys}
    if boundary.country == "DE" and boundary.level == "municipality":
        seen: dict[str, str | None] = {}
        for key in boundary.keys:
            ags = key[:5] + key[9:]
            seen[ags] = None if ags in seen else key
        index.update({ags: key for ags, key in seen.items() if key is not None})
    return index


def _end_of(period: str) -> datetime.date | None:
    """The last day of a period (``2022``, ``2022-05``, ``2022-05-31``); ``None`` for no period or one that is no date."""
    try:
        parts = [int(part) for part in period.split("-")]
        if len(parts) == 1:
            return datetime.date(parts[0], 12, 31)
        if len(parts) == 2:
            return datetime.date(parts[0], parts[1], calendar.monthrange(parts[0], parts[1])[1])
        return datetime.date(*parts)
    except (ValueError, TypeError):
        return None


def _pick_stand(stands: Sequence[tuple[str, float, float]], periods: Sequence[str]) -> str:
    """The stand with the most hits; on a tie the youngest that is not after the youngest period, else the oldest after
    it (plan §3.4). ``stands`` holds ``(stand, share, coverage)``."""
    best = max(share for _, share, _ in stands)
    tied = sorted(stand for stand, share, _ in stands if share >= best - 1e-9)
    if len(tied) == 1 or not periods:
        return tied[-1]
    ends = [end.isoformat() for end in map(_end_of, periods) if end is not None]
    if not ends:
        return tied[-1]
    last = max(ends)
    before = [stand for stand in tied if stand <= last]
    return before[-1] if before else tied[0]


def match_regions(table: Table, sets: Sequence[BoundaryKeys]) -> Match:
    """Bring the areas of a table to the keys of a boundary set (plan §3.2–§3.4); the table is not changed."""
    if not table.regions or (table.key_form == "none" and not any(region.name for region in table.regions)):
        return Match("no_region_key")
    if table.duplicates:
        # a long table with more than one further dimension, which A21d/e reads (A6, Otto 21.12.2026)
        return Match("extra_dimension" if table.repeats == "dimensions" else "key_duplicate")
    own = [boundary for boundary in sets if boundary.country == table.country and boundary.keys]
    if not own:
        return Match("no_boundaries")
    targets = {stated.date for stated in table.stated if stated.kind == "date"}
    if len(targets) > 1 or any(stated.kind == "undated" for stated in table.stated):
        return Match("stand_unclear")
    wanted = next(iter(targets), None)
    if wanted is not None:
        own = [boundary for boundary in own if boundary.stand == wanted.isoformat()]
        if not own:
            return Match("stand_missing", wanted=wanted)
    return _match_names(table, own) if table.key_form == "none" else _match_keys(table, own)


def _repeated(keys: Sequence[str | None]) -> bool:
    """Whether two rows of the table found the same boundary key (``01001`` and ``010010000000``, or one name twice)."""
    found = [key for key in keys if key is not None]
    return len(found) != len(set(found))


def _match_keys(table: Table, own: Sequence[BoundaryKeys]) -> Match:
    repaired = table.key_form == "repairable"
    german = table.country == "DE"
    rows = [_row(region.key, repaired) if german else (None, normal_key("bfs", region.key)) for region in table.regions]
    indexes = {(boundary.set_id, boundary.stand): _index(boundary) for boundary in own}
    shares: dict[str, float] = {}
    options: list[tuple[tuple[int, float], BoundaryKeys, float]] = []
    wide_enough = False
    for level in sorted({boundary.level for boundary in own}, key=lambda name: -_FINER.get(name, 0)):
        # a German key tells its level by its length; a Swiss number does not, so every row is tried for every level
        at_level = [row for row in rows if row is not None and row[1] is not None and (not german or row[0] == level)]
        if len({row[1] for row in at_level}) < MIN_AREAS:
            continue
        wide_enough = True
        stands: list[tuple[str, float, float]] = []
        for boundary in (b for b in own if b.level == level):
            index = indexes[(boundary.set_id, boundary.stand)]
            hits = sum(1 for row in at_level if row[1] in index)
            share = hits / len(at_level)
            shares[f"{boundary.set_id}@{boundary.stand}"] = round(share, 4)
            if share >= KEY_SHARE:
                stands.append((boundary.stand, share, hits / len(boundary.keys)))
        if stands:
            stand = _pick_stand(stands, table.periods)
            boundary = next(b for b in own if b.level == level and b.stand == stand)
            coverage = next(coverage for name, _, coverage in stands if name == stand)
            # finest level first for Germany; for a number without a level the set the table covers most
            options.append(((_FINER.get(level, 0) if german else 0, coverage), boundary, coverage))
    if not options:
        return Match("keys_unmatched" if wide_enough else "too_few_areas", shares=shares)
    _, boundary, _ = max(options, key=lambda option: option[0])
    index = indexes[(boundary.set_id, boundary.stand)]
    keys: list[str | None] = []
    in_level = other = resting = matched = 0
    for region, row in zip(table.regions, rows, strict=True):
        if row is None or (german and row[0] != boundary.level):
            other += 1
            resting += german and (len(region.key) in _RESTING if row is None else row[0] is None)
            keys.append(None)
            continue
        in_level += 1
        keys.append(index.get(row[1]))
        matched += keys[-1] is not None
    if _repeated(keys):
        return Match("key_duplicate", shares=shares)
    return Match(
        None,
        set_id=boundary.set_id,
        level=boundary.level,
        stand=boundary.stand,
        keys=tuple(keys),
        rows_level=in_level,
        rows_other_level=other,
        rows_resting=resting,
        matched=matched,
        repaired=repaired,
        shares=shares,
    )


def _match_names(table: Table, own: Sequence[BoundaryKeys]) -> Match:
    names = [normal_name(region.name or "") for region in table.regions]
    rows = [i for i, name in enumerate(names) if name]
    if len(set(names[i] for i in rows)) < MIN_AREAS:
        return Match("too_few_areas")
    options: list[tuple[float, str, str, dict[str, list[str]]]] = []
    ambiguous = False
    outcome: dict[str, float] = {}
    for boundary in own:
        index: dict[str, list[str]] = {}
        for key, name in boundary.keys.items():
            index.setdefault(normal_name(name), []).append(key)
        unique = sum(1 for i in rows if len(index.get(names[i], ())) == 1)
        if any(len(index.get(names[i], ())) > 1 for i in rows):
            ambiguous = True
            continue
        share = unique / len(rows)
        outcome[f"{boundary.set_id}@{boundary.stand}"] = round(share, 4)
        if share >= NAME_SHARE:
            options.append((unique / len(boundary.keys), boundary.set_id, boundary.stand, index))
    if not options:
        return Match("names_ambiguous" if ambiguous else "keys_unmatched", by_name=True, shares=outcome)
    _, set_id, stand, index = max(options, key=lambda option: (option[0], option[2]))
    boundary = next(b for b in own if b.set_id == set_id and b.stand == stand)
    keys = tuple(index[name][0] if name and len(index.get(name, ())) == 1 else None for name in names)
    if _repeated(keys):
        return Match("key_duplicate", by_name=True, shares=outcome)
    return Match(
        None,
        set_id=set_id,
        level=boundary.level,
        stand=stand,
        keys=keys,
        rows_level=len(rows),
        matched=sum(key is not None for key in keys),
        by_name=True,
        shares=outcome,
    )


def values_by_key(table: Table, match: Match, measure: int, period: int) -> dict[str, Cell]:
    """The cells of one measure and period by boundary key: only rows that hit; a cell of state ``missing`` is left out
    (the map shows a gap there), signs stay (``confidential`` is told apart from ``missing`` on the map, plan §5.4)."""
    cells = table.columns.get((measure, period), ())
    return {
        key: cell
        for key, cell in zip(match.keys, cells, strict=False)
        if key is not None and cell.state not in ("missing", "text")
    }


def valued_areas(table: Table, match: Match) -> dict[tuple[int, int], int]:
    """The number of matched areas with a value (a number) for each measure and period: a measure with fewer than
    :data:`MIN_AREAS` of them in every period is no map (plan §5.2, §6.1)."""
    return {
        key: sum(1 for area, cell in zip(match.keys, cells, strict=False) if area is not None and cell.has_value)
        for key, cells in table.columns.items()
    }
