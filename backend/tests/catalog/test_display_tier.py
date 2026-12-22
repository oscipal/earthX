"""The display tier of listed entries per licence class and the switch ``paid_offer`` (adr/0039 §7.2, A1 plan §2)."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from earthx.catalog.display import (
    DISPLAY_RULES_FILE,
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


def test_the_rules_of_the_checkout_have_no_paid_offer_no_wms_and_show_only_displayable_entries() -> None:
    assert replace(read_display_rules(), statistics_publishers=()) == replace(OFF, show_wms=False,
                                                                             listed_visible="displayable")


def _rules_file(tmp_path: Path, old: str = "", new: str = "") -> Path:
    """The checkout's rules with one line changed."""
    text = DISPLAY_RULES_FILE.read_text(encoding="utf-8")
    if old:
        assert old in text
        text = text.replace(old, new)
    path = tmp_path / "display_rules.yaml"
    path.write_text(text, encoding="utf-8")
    return path


@pytest.mark.parametrize("value", ["true", "false"])
def test_the_switch_is_read_in_both_positions(tmp_path: Path, value: str) -> None:
    path = _rules_file(tmp_path, "paid_offer: false", f"paid_offer: {value}")
    assert replace(read_display_rules(path), statistics_publishers=()) == DisplayRules(
        paid_offer=value == "true", show_wms=False, listed_visible="displayable")


@pytest.mark.parametrize("value", ["true", "false"])
def test_the_wms_switch_is_read_in_both_positions(tmp_path: Path, value: str) -> None:
    path = _rules_file(tmp_path, "show_wms: false", f"show_wms: {value}")
    assert read_display_rules(path).show_wms is (value == "true")


@pytest.mark.parametrize("value", ["yes", "1", "'false'", "null", "[]"])
def test_a_wms_switch_that_is_no_boolean_is_refused(tmp_path: Path, value: str) -> None:
    with pytest.raises(EntryFileError, match="show_wms is true or false"):
        read_display_rules(_rules_file(tmp_path, "show_wms: false", f"show_wms: {value}"))


def test_a_rules_file_without_the_wms_switch_is_refused(tmp_path: Path) -> None:
    with pytest.raises(EntryFileError, match="show_wms"):
        read_display_rules(_rules_file(tmp_path, "show_wms: false\n", ""))


def test_rules_made_by_hand_show_wms_so_that_callers_that_never_name_it_are_unchanged() -> None:
    assert DisplayRules(paid_offer=False).show_wms is True


@pytest.mark.parametrize("value", ["displayable", "all"])
def test_listed_visible_is_read_in_both_positions(tmp_path: Path, value: str) -> None:
    path = _rules_file(tmp_path, "listed_visible: displayable", f"listed_visible: {value}")
    assert read_display_rules(path).listed_visible == value


@pytest.mark.parametrize("value", ["true", "none", "'All'", "null", "[]", "1"])
def test_a_listed_visible_that_is_neither_displayable_nor_all_is_refused(tmp_path: Path, value: str) -> None:
    with pytest.raises(EntryFileError, match="listed_visible is displayable or all"):
        read_display_rules(_rules_file(tmp_path, "listed_visible: displayable", f"listed_visible: {value}"))


def test_a_rules_file_without_listed_visible_is_refused(tmp_path: Path) -> None:
    with pytest.raises(EntryFileError, match="listed_visible"):
        read_display_rules(_rules_file(tmp_path, "listed_visible: displayable\n", ""))


def test_rules_made_by_hand_name_every_listed_entry_so_that_callers_that_never_name_it_are_unchanged() -> None:
    assert DisplayRules(paid_offer=False).listed_visible == "all"


def test_the_rules_of_the_check_are_read_as_written(tmp_path: Path) -> None:
    rules = read_display_rules(_rules_file(tmp_path, "min_spread: 2.0", "min_spread: 3"))
    assert rules.min_spread == 3.0 and isinstance(rules.min_spread, float)
    assert (rules.guard_min_checked, rules.guard_failed_share) == (20, 0.25)
    assert (rules.sample_random, rules.sample_targeted, rules.sample_max_failed) == (15, 15, 1)
    assert read_display_rules(_rules_file(tmp_path, "service_max_age_days: 180", "service_max_age_days: 90")
                              ).service_max_age_days == 90


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("budget_minutes: 60", "budget_minutes: 0"),
        ("budget_minutes: 60", "budget_minutes: 60.5"),
        ("tile_size: 256", "tile_size: 300"),
        ("min_colours: 2", "min_colours: 1"),
        ("min_cover_share: 0.005", "min_cover_share: 0"),
        ("guard_failed_share: 0.25", "guard_failed_share: 1.5"),
        ("guard_failed_share: 0.25", "guard_failed_share: true"),
        ("max_attempts: 3", "max_attempts: '3'"),
        ("recheck_days: 30", "recheck_days: null"),
        ("min_spread: 2.0", "min_spread: -1"),
        ("sample_max_failed: 1", ""),
        ("service_max_age_days: 180", "service_max_age_days: 7"),
        ("service_max_age_days: 180", "service_max_age_days: 3651"),
        ("service_max_age_days: 180", "service_max_age_days: 90.5"),
    ],
)
def test_a_rule_of_the_check_out_of_range_is_refused(tmp_path: Path, old: str, new: str) -> None:
    with pytest.raises(EntryFileError, match="display_rules.yaml"):
        read_display_rules(_rules_file(tmp_path, old, new))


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
