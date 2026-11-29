"""The display tier of listed entries per licence class and the switch ``paid_offer`` (adr/0039 §7.2, A1 plan §2)."""

from __future__ import annotations

from pathlib import Path

import pytest

from earthx.catalog.display import (
    DisplayGrant,
    DisplayKind,
    DisplayRules,
    DisplayTier,
    display_grant,
    read_display_rules,
)
from earthx.catalog.entry_files import EntryFileError

OFF = DisplayRules(paid_offer=False)
ON = DisplayRules(paid_offer=True)


@pytest.mark.parametrize(
    ("licence_class", "expected"),
    [
        ("K1", DisplayGrant(DisplayTier.DISPLAY, export=True)),
        ("K2", DisplayGrant(DisplayTier.DISPLAY, export=True)),
        ("K3", DisplayGrant(DisplayTier.DISPLAY, export=False)),
        ("K4", DisplayGrant(DisplayTier.DISPLAY, export=False)),
        ("K5", DisplayGrant(DisplayTier.DISPLAY_UNMODIFIED, export=False)),
        ("K6", DisplayGrant(None, export=False, reason="licence")),
        ("K7", DisplayGrant(None, export=False, reason="licence")),
        (None, DisplayGrant(None, export=False, reason="licence")),
        ("k1", DisplayGrant(None, export=False, reason="licence")),
    ],
)
def test_each_class_has_its_tier_while_there_is_no_paid_offer(licence_class: str | None, expected: DisplayGrant) -> None:
    assert display_grant([licence_class], OFF) == expected


def test_the_switch_takes_only_k4_off_the_map() -> None:
    assert display_grant(["K4"], ON) == DisplayGrant(None, export=False, reason="licence_switch")
    for licence_class in ("K1", "K2", "K3", "K5"):
        assert display_grant([licence_class], ON) == display_grant([licence_class], OFF)


def test_several_licences_give_the_narrowest_grant() -> None:
    assert display_grant(["K1", "K2"], OFF) == DisplayGrant(DisplayTier.DISPLAY, export=True)
    assert display_grant(["K1", "K3"], OFF) == DisplayGrant(DisplayTier.DISPLAY, export=False)
    assert display_grant(["K2", "K5"], OFF) == DisplayGrant(DisplayTier.DISPLAY_UNMODIFIED, export=False)
    assert display_grant(["K1", "K4"], ON).reason == "licence_switch"
    # A class that allows nothing wins over the switch: setting it back would not bring the entry back.
    assert display_grant(["K4", "K6"], ON).reason == "licence"
    assert display_grant(["K1", None], OFF).reason == "licence"


def test_no_licence_at_all_allows_no_display() -> None:
    assert display_grant([], OFF) == DisplayGrant(None, export=False, reason="licence")


def test_the_unmodified_tier_allows_only_map_images() -> None:
    maps = {kind for kind in DisplayKind if DisplayTier.DISPLAY_UNMODIFIED.allows(kind)}
    assert maps == {DisplayKind.MAP_WMS, DisplayKind.MAP_WMTS, DisplayKind.MAP_OGCAPI}
    assert all(DisplayTier.DISPLAY.allows(kind) for kind in DisplayKind)


def test_the_rules_of_the_checkout_have_no_paid_offer() -> None:
    assert read_display_rules() == OFF


@pytest.mark.parametrize("value", ["true", "false"])
def test_the_switch_is_read_in_both_positions(tmp_path: Path, value: str) -> None:
    path = tmp_path / "display_rules.yaml"
    path.write_text(f"paid_offer: {value}\n", encoding="utf-8")
    assert read_display_rules(path) == DisplayRules(paid_offer=value == "true")


@pytest.mark.parametrize(
    "text",
    [
        "",
        "- paid_offer\n",
        "{}\n",
        "paid_offer: yes\n",
        "paid_offer: 1\n",
        "paid_offer: 'false'\n",
        "paid_offer: null\n",
        "paid_offer: false\nmax_entries: 5000\n",
        "paid_offer: false\npaid_offer: true\n",
    ],
)
def test_a_wrong_rules_file_is_refused(tmp_path: Path, text: str) -> None:
    path = tmp_path / "display_rules.yaml"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(EntryFileError, match="display_rules.yaml"):
        read_display_rules(path)


def test_a_missing_rules_file_is_refused(tmp_path: Path) -> None:
    with pytest.raises(EntryFileError, match="file not found"):
        read_display_rules(tmp_path / "display_rules.yaml")
