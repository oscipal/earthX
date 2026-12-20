"""The licence tier of the display way: which class of licence may show a listed entry on the map (adr/0039 §3, §7.2).

The tier of ``terms.yaml`` is the tier of a full entry and stays so (Otto, 25.11.2026). The display tier stands in no
file: it follows from the class of each licence of an entry and from the switch ``paid_offer`` of
``backend/catalog/display_rules.yaml`` (F7–F9 = 1, Otto 28.11.2026). ``catalog-load`` works it out anew for every
display block (``catalog.display_store``), so a change of either takes effect without a harvest run.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from enum import Enum
from functools import cache
from pathlib import Path

from earthx.catalog.datasets import CATALOG_DIR
from earthx.catalog.entry_files import EntryFileError, read_yaml
from earthx.catalog.table_scope import publisher_name

__all__ = [
    "DISPLAY_RULES_FILE",
    "LISTED_VISIBLE",
    "DisplayGrant",
    "DisplayKind",
    "DisplayRules",
    "DisplayTier",
    "ARTS",
    "art_of_profile",
    "display_grant",
    "read_display_rules",
    "wms_shown",
]

DISPLAY_RULES_FILE = CATALOG_DIR / "display_rules.yaml"

#: The values of ``listed_visible`` (A22).
LISTED_VISIBLE = ("displayable", "all")


class DisplayKind(Enum):
    """What a display block shows (adr/0039 §3)."""

    MAP_WMS = "map_wms"
    MAP_WMTS = "map_wmts"
    MAP_OGCAPI = "map_ogcapi"
    VECTOR = "vector"
    RASTER = "raster"
    #: A table of a statistics office coloured onto built boundaries (A21; migration ``061``).
    TABLE = "table"

    @property
    def is_map_image(self) -> bool:
        """An image of the source, passed on unchanged."""
        return self.value.startswith("map_")

    @property
    def art(self) -> str:
        """The art of the block (A23): an entry has one block per art, ``map`` for every way to an image."""
        return self.value.split("_", 1)[0]


#: The arts of a block (migration ``058`` lets an entry hold one block of each; ``061`` brings the table of A21).
ARTS = ("map", "vector", "raster", "table")


def art_of_profile(profile: str) -> str:
    """The art a display profile makes blocks of: the first part of its name (``vector-file`` → ``vector``), which the
    files under ``backend/catalog/profiles/display/`` all follow; any other name is a map image."""
    art = profile.split("-", 1)[0]
    return art if art in ARTS else "map"


class DisplayTier(Enum):
    """``display``: every kind. ``display_unmodified``: only the unchanged map image of the source (K5, F9 = 1)."""

    DISPLAY = "display"
    DISPLAY_UNMODIFIED = "display_unmodified"

    def allows(self, kind: DisplayKind) -> bool:
        return self is DisplayTier.DISPLAY or kind.is_map_image


@dataclass(frozen=True, slots=True)
class DisplayRules:
    """``display_rules.yaml``: the switch of A1 and the rules of the check and the approval by rules (adr/0039 §8.3,
    §8.4; A2 plan §3). The defaults are the values of the checkout, so that a caller that only needs the switch can name
    it alone; the file names every key."""

    #: Set by the task that brings a paid offer (M6): K4 licences then allow no display (F8, Otto 28.11.2026).
    paid_offer: bool
    budget_minutes: int = 60
    tile_size: int = 256
    max_tile_bytes: int = 2 * 1024 * 1024
    max_legend_bytes: int = 1024 * 1024
    min_cover_share: float = 0.005
    outside_max_cover_share: float = 0.005
    outside_min_degrees: float = 10.0
    min_colours: int = 2
    min_spread: float = 2.0
    guard_min_checked: int = 20
    guard_failed_share: float = 0.25
    #: Results without an answer (not ``robots``) count for the guard only from this many in a group (A3).
    guard_min_unanswered: int = 5
    #: The guard of a whole profile, only on broad failure (A3 F14; adr/0039 §8.4 rule 2 names host or profile).
    guard_profile_min_checked: int = 200
    guard_profile_failed_share: float = 0.5
    #: ... and failures at this many hosts at least: one large host never guards a whole profile (F14).
    guard_profile_min_hosts: int = 10
    max_new_per_source: int = 5000
    sample_random: int = 15
    sample_targeted: int = 15
    sample_max_failed: int = 1
    retry_days: int = 7
    max_attempts: int = 3
    recheck_days: int = 30
    #: At most this many entries of one host per run (A3 F10), fewer where its spacing would not fit the budget.
    max_per_host: int = 500
    #: A host whose robots.txt asks for a longer Crawl-delay gets no map image (A3 F11): its map would load a tile
    #: every few seconds.
    max_crawl_delay: float = 1.0
    #: A search for map images orders by fit up to this many hits and by title above it (A12 plan F3 = 1): the rank costs
    #: time with the number of hits, and above it ``numberMatched`` is no longer exact either.
    search_rank_up_to: int = 10_000
    #: GetFeatureInfo (A13): the largest answer read, and how many features of it (``FEATURE_COUNT``).
    max_info_bytes: int = 1024 * 1024
    info_feature_count: int = 5
    #: The route spaces its queries this far apart per host over all users, waits at most ``info_max_wait_s`` for its
    #: turn and runs at most ``info_concurrent`` at once per process (A13 §4.3; used by the route, A13a PR 2).
    info_interval_s: float = 1.0
    info_max_wait_s: float = 2.0
    info_concurrent: int = 8
    #: At most this many visible blocks per run get their query asked for after the fact (A13 §2.4, F9).
    info_per_run: int = 2000
    #: The largest raster file read or copied (A14 F3: 2 GB); a larger one is the note ``too_large``.
    max_raster_bytes: int = 2 * 1024**3
    #: The pages the imports of feature services may take per host and run (A4b F4: 30 min at 1 s), reckoned from the
    #: number of features of the probe; what does not fit waits for the next run.
    service_pages_per_host: int = 1800
    #: A visible vector block of a feature service gets a new import after this many days without one, also where its
    #: version (description of the type, number, first page) stayed the same: a change in the middle of the data shows in
    #: none of the three (A4b F6, Otto 03.12.2026: 180).
    service_max_age_days: int = 180
    #: Whether map images of a WMS are shown at all (A20, Otto 16.12.2026). Off: no route, search or entry of ``api`` names
    #: a WMS block and the harvest asks no WMS service; tables, code and checks stay. The file says false; a
    #: ``DisplayRules`` made by hand shows them, so that callers that never name the switch behave as before A20.
    show_wms: bool = True
    #: Which listed entries the Data catalogue, the search and the entry route name (A22, Otto 17.12.2026): ``displayable``,
    #: only those with a block that may be served now (the rule of :func:`~earthx.catalog.display_checks.servable_sql`),
    #: or ``all``, as before A22. The file says ``displayable``; a ``DisplayRules`` made by hand says ``all``, so that
    #: callers that never name the switch behave as before.
    listed_visible: str = "all"
    #: The statistics offices whose tables the queue takes also from entries hidden as ``not_geodata`` (A21c, F30), as
    #: written in the file; :class:`~earthx.catalog.table_scope.TableScope` compares them in a plain form.
    statistics_publishers: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class DisplayGrant:
    """The display tier of an entry's licences, whether they allow an export (F12: K1 and K2), and why there is no tier:
    ``licence`` (the class allows none) or ``licence_switch`` (K4 while ``paid_offer`` is on)."""

    tier: DisplayTier | None
    export: bool
    reason: str | None = None


_BY_CLASS = {
    "K1": DisplayGrant(DisplayTier.DISPLAY, export=True),
    "K2": DisplayGrant(DisplayTier.DISPLAY, export=True),
    "K3": DisplayGrant(DisplayTier.DISPLAY, export=False),
    "K4": DisplayGrant(DisplayTier.DISPLAY, export=False),
    "K5": DisplayGrant(DisplayTier.DISPLAY_UNMODIFIED, export=False),
}
_NONE = DisplayGrant(None, export=False, reason="licence")
_SWITCHED_OFF = DisplayGrant(None, export=False, reason="licence_switch")


def _grant(licence_class: str | None, rules: DisplayRules) -> DisplayGrant:
    if licence_class == "K4" and rules.paid_offer:
        return _SWITCHED_OFF
    return _BY_CLASS.get(licence_class or "", _NONE)


def display_grant(classes: Iterable[str | None], rules: DisplayRules) -> DisplayGrant:
    """The narrowest grant of the classes of an entry's licences; ``None`` stands for a licence ``terms.yaml`` does not
    know. No class at all allows no display."""
    grants = [_grant(licence_class, rules) for licence_class in classes]
    if not grants:
        return _NONE
    for blocked in (_NONE, _SWITCHED_OFF):
        if blocked in grants:
            return blocked
    unmodified = any(grant.tier is DisplayTier.DISPLAY_UNMODIFIED for grant in grants)
    return DisplayGrant(
        DisplayTier.DISPLAY_UNMODIFIED if unmodified else DisplayTier.DISPLAY,
        export=all(grant.export for grant in grants),
    )


#: The whole numbers of ``display_rules.yaml`` and their least and largest value.
_WHOLE = {
    "budget_minutes": (1, 24 * 60),
    "max_tile_bytes": (1024, 16 * 1024 * 1024),
    "max_legend_bytes": (1024, 16 * 1024 * 1024),
    "min_colours": (2, 256),
    "guard_min_checked": (1, 100_000),
    "guard_min_unanswered": (1, 100_000),
    "guard_profile_min_checked": (1, 1_000_000),
    "guard_profile_min_hosts": (1, 100_000),
    "max_new_per_source": (1, 1_000_000),
    "sample_random": (0, 1000),
    "sample_targeted": (0, 1000),
    "sample_max_failed": (0, 1000),
    "retry_days": (1, 365),
    "max_attempts": (1, 100),
    "recheck_days": (1, 365),
    "max_per_host": (1, 100_000),
    "search_rank_up_to": (1, 1_000_000),
    "max_info_bytes": (1024, 16 * 1024 * 1024),
    "info_feature_count": (1, 50),
    "info_concurrent": (1, 1000),
    "info_per_run": (1, 100_000),
    "max_raster_bytes": (1024 * 1024, 64 * 1024**3),
    "service_pages_per_host": (1, 100_000),
    "service_max_age_days": (21, 3650),
}
#: The other numbers and their range (a share lies above 0 and at most 1).
_NUMBER = {
    "min_cover_share": (0.0, 1.0),
    "outside_max_cover_share": (0.0, 1.0),
    "guard_failed_share": (0.0, 1.0),
    "guard_profile_failed_share": (0.0, 1.0),
    "outside_min_degrees": (0.0, 90.0),
    # The spread of a brightness of 0-255 is at most 127.5.
    "min_spread": (0.0, 127.5),
    # gateway waits at most 30 s for a Crawl-delay (M5-18 F5).
    "max_crawl_delay": (0.0, 30.0),
    "info_interval_s": (0.0, 60.0),
    "info_max_wait_s": (0.0, 60.0),
}


def read_display_rules(path: Path = DISPLAY_RULES_FILE) -> DisplayRules:
    """The rules of the display way, read strictly: exactly the keys of :class:`DisplayRules`, each of its kind."""
    data = read_yaml(path)
    keys = {"paid_offer", "show_wms", "listed_visible", "tile_size", "statistics_publishers", *_WHOLE, *_NUMBER}
    if not isinstance(data, dict) or set(data) != keys:
        raise EntryFileError(f"{path.name}: holds exactly {', '.join(sorted(keys))}")
    for key in ("paid_offer", "show_wms"):
        if not isinstance(data[key], bool):
            raise EntryFileError(f"{path.name}: {key} is true or false")
    if data["listed_visible"] not in LISTED_VISIBLE:
        raise EntryFileError(f"{path.name}: listed_visible is {' or '.join(LISTED_VISIBLE)}")
    if isinstance(data["tile_size"], bool) or data["tile_size"] not in (256, 512):
        raise EntryFileError(f"{path.name}: tile_size is 256 or 512")
    for key, (low, high) in _WHOLE.items():
        value = data[key]
        if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
            raise EntryFileError(f"{path.name}: {key} is a whole number from {low} to {high}")
    for key, (low, high) in _NUMBER.items():
        value = data[key]
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not low < value <= high:
            raise EntryFileError(f"{path.name}: {key} lies above {low:g} and at most {high:g}")
    publishers = data["statistics_publishers"]
    if not isinstance(publishers, list) or not all(isinstance(p, str) and 0 < len(p.strip()) <= 200 for p in publishers):
        raise EntryFileError(f"{path.name}: statistics_publishers is a list of names")
    if len({publisher_name(p) for p in publishers}) != len(publishers):
        raise EntryFileError(f"{path.name}: statistics_publishers names each office once")
    values = {key: float(v) if key in _NUMBER else v for key, v in data.items()}
    values["statistics_publishers"] = tuple(p.strip() for p in publishers)
    return DisplayRules(**values)


@cache
def wms_shown() -> bool:
    """``show_wms`` of the file of the image, read once per process like the other files ``api`` answers from; a change
    takes effect with the next process."""
    return read_display_rules().show_wms
