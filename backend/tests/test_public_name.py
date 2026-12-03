"""The public name of the platform in the texts of the backend (M6, Entscheid Otto 02.12.2026)."""

from __future__ import annotations

import pytest

from earthx.public_name import DEFAULT_NAME, public_name


def test_without_a_variable_the_internal_name_stands_in() -> None:
    assert public_name({}) == DEFAULT_NAME == "EarthX"


def test_the_process_environment_is_the_default_source(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EARTHX_PUBLIC_NAME", "Probe.Name")
    assert public_name() == "Probe.Name"


@pytest.mark.parametrize("name", ["Probe.Name", "A", "Some-Display_Name.2", "a" * 32])
def test_a_name_of_the_form_the_server_check_demands_is_used(name: str) -> None:
    assert public_name({"EARTHX_PUBLIC_NAME": name}) == name


def test_blanks_around_the_value_are_dropped() -> None:
    assert public_name({"EARTHX_PUBLIC_NAME": "  Probe.Name\n"}) == "Probe.Name"


@pytest.mark.parametrize(
    "value",
    [
        "",
        "   ",
        "1Probe",
        ".Probe",
        "a" * 33,
        "Probe Name",
        "Probe<b>",
        'Probe"x',
        "Probe'x",
        "Probe&amp;",
        "Pr\u00f6be",
        "Probe\nName",
        "{{ env }}",
    ],
)
def test_a_value_that_could_carry_markup_or_breaks_the_form_never_reaches_a_text(value: str) -> None:
    assert public_name({"EARTHX_PUBLIC_NAME": value}) == DEFAULT_NAME
