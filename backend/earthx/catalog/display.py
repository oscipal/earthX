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
from pathlib import Path

from earthx.catalog.datasets import CATALOG_DIR
from earthx.catalog.entry_files import EntryFileError, read_yaml

__all__ = [
    "DISPLAY_RULES_FILE",
    "DisplayGrant",
    "DisplayKind",
    "DisplayRules",
    "DisplayTier",
    "display_grant",
    "read_display_rules",
]

DISPLAY_RULES_FILE = CATALOG_DIR / "display_rules.yaml"


class DisplayKind(Enum):
    """What a display block shows (adr/0039 §3)."""

    MAP_WMS = "map_wms"
    MAP_WMTS = "map_wmts"
    MAP_OGCAPI = "map_ogcapi"
    VECTOR = "vector"
    RASTER = "raster"

    @property
    def is_map_image(self) -> bool:
        """An image of the source, passed on unchanged."""
        return self.value.startswith("map_")


class DisplayTier(Enum):
    """``display``: every kind. ``display_unmodified``: only the unchanged map image of the source (K5, F9 = 1)."""

    DISPLAY = "display"
    DISPLAY_UNMODIFIED = "display_unmodified"

    def allows(self, kind: DisplayKind) -> bool:
        return self is DisplayTier.DISPLAY or kind.is_map_image


@dataclass(frozen=True, slots=True)
class DisplayRules:
    #: Set by the task that brings a paid offer (M6): K4 licences then allow no display (F8, Otto 28.11.2026).
    paid_offer: bool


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


def read_display_rules(path: Path = DISPLAY_RULES_FILE) -> DisplayRules:
    """The rules of the display way, read strictly: exactly the keys below, each of its kind."""
    data = read_yaml(path)
    keys = {"paid_offer"}
    if not isinstance(data, dict) or set(data) != keys:
        raise EntryFileError(f"{path.name}: holds exactly {', '.join(sorted(keys))}")
    if not isinstance(data["paid_offer"], bool):
        raise EntryFileError(f"{path.name}: paid_offer is true or false")
    return DisplayRules(paid_offer=data["paid_offer"])
