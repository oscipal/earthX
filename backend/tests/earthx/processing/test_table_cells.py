"""Cells of a statistics table: signs, numbers, units, kinds, periods (A21b, plan §5.3, §5.4)."""

from __future__ import annotations

import time

import pytest

from earthx.processing.table_cells import (
    Cell,
    clean_label,
    column_style,
    extract_period,
    is_unit,
    parse_cell,
    plain,
    split_unit,
    value_kind,
)


@pytest.mark.parametrize(
    ("text", "state"),
    [
        (".", "confidential"),
        (" . ", "confidential"),
        ("*", "confidential"),
        ("x", "not_applicable"),
        ("X", "not_applicable"),
        ("…", "missing"),
        ("...", "missing"),
        ("/", "unreliable"),
        ("", "missing"),
        ("   ", "missing"),
        ("NA", "missing"),
        ("n.a.", "missing"),
        ("k.A.", "missing"),
    ],
)
def test_a_sign_is_never_read_as_a_number(text: str, state: str) -> None:
    cell = parse_cell(text)
    assert (cell.state, cell.value) == (state, None)


@pytest.mark.parametrize("dash", ["-", "–", "—", "−"])
def test_a_dash_is_zero_only_under_the_german_key_of_signs(dash: str) -> None:
    assert parse_cell(dash, destatis=True) == Cell(0.0, "zero")
    assert parse_cell(dash, destatis=False) == Cell(None, "missing")


@pytest.mark.parametrize(
    ("text", "style", "value"),
    [
        ("1.234,5", "comma", 1234.5),
        ("1234", "comma", 1234.0),
        ("0,5", "comma", 0.5),
        ("-5,5", "comma", -5.5),
        ("−3", "comma", -3.0),
        ("1 234,5", "comma", 1234.5),
        ("1\u00a0234,5", "comma", 1234.5),
        ("1.234", "comma", 1234.0),
        ("1,234.5", "point", 1234.5),
        ("1'234.5", "point", 1234.5),
        ("1’234", "point", 1234.0),
        ("1.234", "point", 1.234),
        ("12,5 %", "comma", 12.5),
        ("+7", "point", 7.0),
    ],
)
def test_numbers_follow_the_style_of_their_column(text: str, style: str, value: float) -> None:
    cell = parse_cell(text, style)
    assert (cell.state, cell.value) == ("value", value)


@pytest.mark.parametrize(
    ("text", "style"),
    [
        ("31.12.2023", "comma"),
        ("12.34.56", "comma"),
        ("1,5", "point"),
        ("1e5", "point"),
        ("abc", "comma"),
        ("12 abc", "comma"),
        ("=1+1", "comma"),
        ('=HYPERLINK("https://example.org","x")', "comma"),
        ("@SUM(A1:A2)", "comma"),
        ("+cmd|' /C calc'!A0", "comma"),
    ],
)
def test_text_and_formulas_stay_text_and_are_never_evaluated(text: str, style: str) -> None:
    cell = parse_cell(text, style)
    assert (cell.state, cell.value) == ("text", None)


@pytest.mark.parametrize(
    ("text", "flag", "value"),
    [
        ("(123)", "limited", 123.0),
        ("( 1,5 )", "limited", 1.5),
        ("98.760 p", "provisional", 98760.0),
        ("98.760p", "provisional", 98760.0),
        ("12 r", "revised", 12.0),
        ("12 s", "estimated", 12.0),
        ("12 e", "estimated", 12.0),
        ("12", None, 12.0),
    ],
)
def test_marks_on_a_number_are_flags(text: str, flag: str | None, value: float) -> None:
    cell = parse_cell(text)
    assert (cell.state, cell.value, cell.flag) == ("value", value, flag)


def test_a_mark_without_a_number_is_no_number() -> None:
    assert parse_cell("p").state == "text"
    assert parse_cell("(Stadt)").state == "text"


def test_a_column_reads_its_style_from_the_cells_only_one_style_reads() -> None:
    assert column_style(["1,5", "2,25", "3"], "point") == "comma"
    assert column_style(["1.5", "2.25"], "comma") == "point"
    assert column_style(["1.234,5", "2"], "point") == "comma"
    assert column_style(["1,234.5", "2"], "comma") == "point"
    assert column_style(["1'234.5"], "comma") == "point"


def test_a_column_without_evidence_takes_the_fallback() -> None:
    assert column_style(["1.234", "2.345", "12"], "comma") == "comma"
    assert column_style(["1.234", "2.345", "12"], "point") == "point"
    assert column_style([], "comma") == "comma"


def test_split_unit() -> None:
    assert split_unit("Fläche (km²)") == ("Fläche", "km²")
    assert split_unit("Fläche in ha") == ("Fläche", "ha")
    assert split_unit("Bruttoinlandsprodukt in 1 000 EUR") == ("Bruttoinlandsprodukt", "1 000 EUR")
    assert split_unit("BEV001__Bevoelkerung__Anzahl") == ("Bevoelkerung", "Anzahl")
    assert split_unit("Einwohner je km²") == ("Einwohner je km²", None)
    assert split_unit("Wirtschaft (insgesamt)") == ("Wirtschaft (insgesamt)", None)


def test_is_unit() -> None:
    assert all(is_unit(text) for text in ["Anzahl", "%", "in 1 000", "je 1 000 Einwohner", "km²", "EUR", "Mio. EUR"])
    assert not any(is_unit(text) for text in ["insgesamt", "weiblich", "Bevölkerung", ""])


@pytest.mark.parametrize(
    ("name", "unit", "kind"),
    [
        ("Einwohner", "Anzahl", "count"),
        ("Betriebe", None, "count"),
        ("Bruttoinlandsprodukt", "EUR", "count"),
        ("Einwohner je km²", None, "rate"),
        ("Anteil Ausländer", "%", "rate"),
        ("Arbeitslosenquote", None, "rate"),
        ("Durchschnittsalter", "Jahre", "rate"),
        ("Einwohnerdichte", None, "rate"),
        ("Preisindex", None, "rate"),
        ("Bevölkerung je Haushalt", "Anzahl", "rate"),
        ("Fläche", "km²", "unknown"),
        ("Bevölkerung", None, "unknown"),
    ],
)
def test_value_kind(name: str, unit: str | None, kind: str) -> None:
    assert value_kind(name, unit) == kind


@pytest.mark.parametrize(
    ("text", "period", "rest"),
    [
        ("2023", "2023", ""),
        ("Jahr 2023", "2023", ""),
        ("31.12.2023", "2023-12-31", ""),
        ("1.1.2023", "2023-01-01", ""),
        ("2023-12-31", "2023-12-31", ""),
        ("Stichtag 31.12.2022", "2022-12-31", ""),
        ("Bevölkerung am 31.12.2022", "2022-12-31", "Bevölkerung"),
        ("Bevölkerung 2022", "2022", "Bevölkerung"),
        ("2022-05", "2022-05", ""),
        ("Dezember 2022", "2022-12", ""),
        ("Mär 2021", "2021-03", ""),
    ],
)
def test_extract_period(text: str, period: str, rest: str) -> None:
    assert extract_period(text) == (period, rest)


@pytest.mark.parametrize(
    "text", ["Anzahl", "2022/23", "2019-2021", "2019 bis 2021", "Gebietsstand 01.01.2023", "99001", "20123", "31.13.2022", ""]
)
def test_a_text_without_one_clear_period_names_none(text: str) -> None:
    assert extract_period(text)[0] is None


def test_labels_keep_their_words_and_lose_control_characters() -> None:
    assert clean_label("  Fläche\t(km²)\x00 \n in ha ") == "Fläche (km²) in ha"
    assert clean_label("=HYPERLINK(x)") == "=HYPERLINK(x)"
    assert len(clean_label("a" * 1000)) == 200


def test_plain_folds_accents_and_sharp_s() -> None:
    assert plain("Straße Köln-Müller") == "strasse koln-muller"
    assert plain(None) == ""


def test_a_decimal_fraction_with_three_places_is_no_group_of_thousands() -> None:
    # review of A21b: "0.125" in a file with a decimal point was read as 125 (and "0,125" in the other style too)
    assert parse_cell("0.125", "point").value == 0.125
    assert parse_cell("0,125", "comma").value == 0.125
    assert parse_cell("1.125", "comma").value == 1125.0  # a real group of thousands stays one
    assert column_style(["0.101", "0.102", "0.115"], "comma") == "point"
    assert column_style(["0,125", "0,250", "1,500"], "point") == "comma"


def test_a_cell_that_is_no_number_in_size_is_text_and_costs_no_time() -> None:
    bomb = "(1" + " " * 120_000 + "2"
    started = time.monotonic()
    assert parse_cell(bomb).state == "text"
    assert parse_cell("(" + "1" * 70 + ")").state == "text"
    assert time.monotonic() - started < 1


@pytest.mark.parametrize("text", ["9" * 400, "1e300", "1" * 30, "-" + "9" * 30])
def test_a_number_beyond_any_statistic_is_text_not_infinity(text: str) -> None:
    cell = parse_cell(text)
    assert cell.state == "text" and cell.value is None


def test_a_day_that_the_month_does_not_have_is_no_date() -> None:
    period, _ = extract_period("Bevölkerung am 31.02.2022")
    assert period != "2022-02-31"
    assert extract_period("Bevölkerung am 29.02.2024")[0] == "2024-02-29"
    assert extract_period("Bevölkerung am 29.02.2023")[0] != "2023-02-29"


def test_march_in_german_is_a_month() -> None:
    assert extract_period("Bevölkerung März 2022") == ("2022-03", "Bevölkerung")
