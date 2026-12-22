"""Which listed entries the display queue takes for a table of a statistics office (A21c; plan §8.1, §17, F30, F31,
F33).

An entry with a table resource is taken where its title names a level a boundary set is built for in the country of its
source (``municipality``, ``district``, ``state``; F30, F31), whether it is ``published`` or hidden as ``not_geodata``;
one hidden as ``not_geodata`` only where its publisher is a statistics office of ``statistics_publishers`` in
``display_rules.yaml`` (F1). The words of the levels are those the block ``a21-bestand`` counted with (plan §2.2), in its
order: a title of a smaller area (``Stadtteile``) or of one area alone (``Kreis X: …``) names no level of a set. PX and
JSON-stat follow the same rule as CSV (F33).

Only codes leave this module, never a title or a name.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

__all__ = ["LEVELS", "TableScope", "level_of", "plain", "publisher_name"]

#: The levels a title can name, in the order the first that matches wins (plan §2.2, block ``a21-bestand``).
LEVELS: tuple[tuple[str, re.Pattern[str]], ...] = tuple((code, re.compile(pattern)) for code, pattern in (
    ("sub_municipal", r"stadtteil|ortsteil|stadtbezirk|quartier|stimmbezirk|wahlbezirk|statistische bezirke"),
    ("municipality", r"\bgemeinden\b|\bgemeindeebene\b|\bcommunes\b|\bcomuni\b|\bmunicipalities\b"),
    ("municipal_assoc", r"verwaltungsgemeinschaft|gemeindeverband|samtgemeinde|verbandsgemeinde|\bamter\b"),
    ("district", r"\bkreise\b|\bkreisen\b|landkreise|kreisfreie|\bbezirke\b|\bbezirken\b|\bdistricts\b|\bdistretti\b"),
    ("gov_region", r"regierungsbezirk"),
    ("state", r"bundeslander|\blander\b|\bkantone\b|\bkantonen\b|\bcantons\b|\bcantoni\b"),
    ("nuts", r"\bnuts\b|\blau\b"),
))
#: A title of one area alone (``Musterstadt, St: …``, ``(Lkr): …``, ``… in Musterstadt``): no map of a level (A21e).
_ONE_REGION = tuple(re.compile(pattern) for pattern in (
    r"^[^:]{2,80}, (m|st|gkst|gem|vgem|markt)\s*:", r"\((lkr|st|krfr\.? ?st)\)\s*:", r"\bin [a-z][a-z-]+( [a-z][a-z-]+)?$",
))


def plain(text: object) -> str:
    """Lower case without accents, ``ß`` as ``ss``: the form titles and publishers are compared in."""
    folded = unicodedata.normalize("NFKD", str(text or "").replace("\u00df", "ss").lower())
    return "".join(c for c in folded if not unicodedata.combining(c))


def publisher_name(text: object) -> str:
    """A publisher as ``statistics_publishers`` names it: :func:`plain`, each run of blanks one blank."""
    return " ".join(plain(text).split())


def level_of(title: object) -> str:
    """The level a title names (:data:`LEVELS`), ``one_region`` for a title of one area, ``none`` for neither."""
    text = plain(title).strip()
    if any(pattern.search(text) for pattern in _ONE_REGION):
        return "one_region"
    return next((code for code, pattern in LEVELS if pattern.search(text)), "none")


@dataclass(frozen=True, slots=True)
class TableScope:
    """What the queue of one run knows for tables: the levels with a built set per country (``earthx_boundary_set``),
    the country of each source (``sources/*.yaml``) and the statistics offices (:func:`publisher_name` of each).
    ``chosen`` limits the tables to these entries, each with the address of its table (``None``: any); only the check
    ``a21-import`` sets it, with the tables that passed the check of the import in ``a21-probe`` (A21c, Otto
    22.12.2026: B2)."""

    built: frozenset[tuple[str, str]] = frozenset()
    countries: Mapping[str, str | None] | None = None
    publishers: frozenset[str] = frozenset()
    chosen: Mapping[str, str] | None = None

    @classmethod
    def of(
        cls, built: Iterable[tuple[str, str]], countries: Mapping[str, str | None], publishers: Iterable[str],
        chosen: Mapping[str, str] | None = None,
    ) -> TableScope:
        return cls(frozenset(built), dict(countries), frozenset(publisher_name(p) for p in publishers),
                   None if chosen is None else dict(chosen))

    def country(self, source_id: str) -> str | None:
        return (self.countries or {}).get(source_id)

    def stop(self, state: str, source_id: str, publisher: str | None, title: str | None) -> str | None:
        """Why the table of an entry is not taken, ``None`` where it is: ``not_statistics`` (``not_geodata`` of
        another publisher), ``no_level`` (the title names none or one area), ``no_boundaries`` (no set is built for the
        level in the country of the source)."""
        if state != "published" and publisher_name(publisher) not in self.publishers:
            return "not_statistics"
        level = level_of(title)
        if level in ("none", "one_region"):
            return "no_level"
        country = self.country(source_id)
        if country is None or (country, level) not in self.built:
            return "no_boundaries"
        return None
