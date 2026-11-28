"""Otto's steering file of the onboarding queue (V6 plan §3): strict, and never a value in a message."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from earthx.catalog.entry_files import EntryFileError
from earthx.discovery.steering import STEERING_FILE, load_steering

TODAY = date(2026, 11, 28)
EMPTY = "pin: []\nhold: []\nway: {}\nhosts_confirmed: []\nlicence_links_checked: []\n"
FULL = """\
pin: [stac.alpha]
hold:
- {id: portal.beta, reason: unit of the heights unclear, since: 2026-11-27}
way: {stac.gamma: listed, stac.delta: full}
hosts_confirmed:
- {host: data.example.org, confirmed_on: 2026-11-28}
licence_links_checked:
- {url: "https://licence.example.org/by", checked_on: 2026-11-28}
"""


def _load(tmp_path: Path, text: str):
    path = tmp_path / "onboarding.yaml"
    path.write_text(text, encoding="utf-8")
    return load_steering(path, today=TODAY)


def test_the_file_of_the_repository_loads() -> None:
    steering = load_steering(STEERING_FILE)
    assert isinstance(steering.ids(), frozenset)


def test_every_key_is_read(tmp_path: Path) -> None:
    steering = _load(tmp_path, FULL)
    assert steering.pin == ("stac.alpha",)
    assert steering.held["portal.beta"].since == date(2026, 11, 27)
    assert steering.way == {"stac.gamma": "listed", "stac.delta": "full"}
    assert steering.confirmed_hosts == {"data.example.org"}
    assert steering.checked_links == {"https://licence.example.org/by"}
    assert steering.ids() == {"stac.alpha", "portal.beta", "stac.gamma", "stac.delta"}


def test_nothing_steered_is_an_empty_steering(tmp_path: Path) -> None:
    assert _load(tmp_path, EMPTY).ids() == frozenset()


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("", "a mapping"),
        ("pin: []\nhold: []\nway: {}\nhosts_confirmed: []\n", "licence_links_checked"),
        (EMPTY + "withdraw: []\n", "withdraw"),
        (EMPTY.replace("pin: []", "pin: [stac.a, stac.a]"), "pin\\[1\\]: names the same line"),
        (EMPTY.replace("pin: []", "pin: [Not An Id]"), "pin\\[0\\]: is no listed id"),
        (
            EMPTY.replace("pin: []", "pin: [stac.a]").replace("hold: []", "hold: [{id: stac.a, reason: x, since: 2026-11-01}]"),
            "in pin and in hold",
        ),
        (EMPTY.replace("hold: []", "hold: [{id: stac.a, reason: ' ', since: 2026-11-01}]"), "one sentence"),
        (EMPTY.replace("hold: []", 'hold: [{id: stac.a, reason: "two\\nlines", since: 2026-11-01}]'), "one sentence"),
        (EMPTY.replace("hold: []", "hold: [{id: stac.a, reason: why, since: 2026-12-01}]"), "after today"),
        (EMPTY.replace("hold: []", "hold: [{id: stac.a, reason: why}]"), "since"),
        (EMPTY.replace("way: {}", "way: {stac.a: display}"), "adr/0039 A2"),
        (EMPTY.replace("way: {}", "way: {stac.a: anything}"), "is one of full, listed"),
        (EMPTY.replace("hosts_confirmed: []", "hosts_confirmed: [{host: 'https://x.org', confirmed_on: 2026-11-01}]"),
         "lower-case host"),
        (EMPTY.replace("hosts_confirmed: []", "hosts_confirmed: [{host: X.org, confirmed_on: 2026-11-01}]"),
         "lower-case host"),
        (
            EMPTY.replace(
                "hosts_confirmed: []",
                "hosts_confirmed: [{host: x.org, confirmed_on: 2026-11-01}, {host: x.org, confirmed_on: 2026-11-02}]",
            ),
            "same line",
        ),
        (
            EMPTY.replace("licence_links_checked: []", "licence_links_checked: [{url: 'http://x.org/l', checked_on: 2026-11-01}]"),
            "https address",
        ),
        ("pin: &a []\nhold: *a\nway: {}\nhosts_confirmed: []\nlicence_links_checked: []\n", "onboarding.yaml"),
        ("pin: []\npin: []\nhold: []\nway: {}\nhosts_confirmed: []\nlicence_links_checked: []\n", "onboarding.yaml"),
        ("- pin\n", "a mapping"),
    ],
)
def test_a_wrong_file_is_refused_with_its_place(tmp_path: Path, text: str, message: str) -> None:
    with pytest.raises(EntryFileError, match=message):
        _load(tmp_path, text)


def test_a_message_never_carries_the_value(tmp_path: Path) -> None:
    with pytest.raises(EntryFileError) as raised:
        _load(tmp_path, EMPTY.replace("way: {}", "way: {stac.a: secret-way-value}"))
    assert "secret-way-value" not in str(raised.value)


def test_a_missing_file_names_the_file(tmp_path: Path) -> None:
    with pytest.raises(EntryFileError, match="onboarding.yaml: file not found"):
        load_steering(tmp_path / "onboarding.yaml", today=TODAY)


@pytest.mark.parametrize(
    ("text", "message"),
    [
        (EMPTY.replace("hosts_confirmed: []", "hosts_confirmed: [{host: x.org, confirmed_on: 2026-12-01}]"),
         "confirmed_on: is a day after today"),
        (EMPTY.replace("licence_links_checked: []", "licence_links_checked: [{url: 'https://x.org/l', checked_on: 2026-12-01}]"),
         "checked_on: is a day after today"),
        (EMPTY.replace(
            "licence_links_checked: []",
            "licence_links_checked: [{url: 'https://x.org/l', checked_on: 2026-11-01}, {url: 'https://x.org/l', checked_on: 2026-11-02}]",
        ), "licence_links_checked\\[1\\]: names the same line"),
        (EMPTY.replace("licence_links_checked: []", "licence_links_checked: [{url: 'https://?', checked_on: 2026-11-01}]"),
         "https address"),
        (EMPTY.replace("hold: []", "hold: [{id: 'no id', reason: why, since: 2026-11-01}]"), "hold\\[0\\]: is no listed id"),
        (EMPTY.replace("way: {}", "way: {'no id': listed}"), "way\\[0\\]: is no listed id"),
    ],
)
def test_further_wrong_lines_are_refused(tmp_path: Path, text: str, message: str) -> None:
    with pytest.raises(EntryFileError, match=message):
        _load(tmp_path, text)


def test_a_message_names_the_file_it_read(tmp_path: Path) -> None:
    path = tmp_path / "other.yaml"
    path.write_text(EMPTY.replace("way: {}", "way: {stac.a: anything}"), encoding="utf-8")
    with pytest.raises(EntryFileError, match="^other.yaml: way.stac.a"):
        load_steering(path, today=TODAY)
