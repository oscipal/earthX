"""From a CSV to the table of the map, per host and layout (A21b PR 1, plan §5.2, §5.6): GENESIS table output and flat
file of Destatis, Bayern, Sachsen and IT.NRW, a table in the manner of the BFS, one that went through Excel, a long one."""

from __future__ import annotations

import csv
import datetime
import re
import time

import pytest

from earthx.processing.table_csv import read_csv
from earthx.processing.table_keys import match_regions
from earthx.processing.table_layout import Table, TableLimits, genesis_frame
from earthx.processing.vector_import import ImportFailed
from tests.earthx.processing.tables import districts, fixture, text


def _read(name: str, country: str = "DE", **kwargs: object) -> Table:
    return read_csv(fixture(name), country=country, **kwargs)  # type: ignore[arg-type]


def _code(data: bytes, **kwargs: object) -> str:
    with pytest.raises(ImportFailed) as failed:
        read_csv(data, country="DE", **kwargs)  # type: ignore[arg-type]
    return failed.value.code


def _destatis(replace: dict[str, str] | None = None, drop_from: str | None = None) -> bytes:
    content = text("genesis_destatis_kreise.csv")
    for old, new in (replace or {}).items():
        assert old in content
        content = content.replace(old, new)
    if drop_from is not None:
        content = content[: content.index(drop_from)]
    return content.encode()


def _values(table: Table, measure: int, period: int = 0) -> list[tuple[float | None, str, str | None]]:
    return [(c.value, c.state, c.flag) for c in table.columns[(measure, period)]]


# --- GENESIS table output (Destatis, Regionalstatistik) -------------------------------------------------------------


def test_genesis_table_output_of_destatis() -> None:
    table = _read("genesis_destatis_kreise.csv")
    assert (table.layout, table.genesis, table.key_form, table.country) == ("wide", True, "strict", "DE")
    assert [(m.name, m.unit, m.kind) for m in table.measures] == [
        ("Bevölkerung / insgesamt", "Anzahl", "count"),
        ("Bevölkerung / weiblich", "Anzahl", "count"),
        ("Fläche", "km²", "unknown"),
    ]
    # the period comes from "Stichtag 31.12.2023" in the preamble, the Gebietsstand from its own line
    assert table.periods == ("2023-12-31",)
    assert [(s.kind, s.date) for s in table.stated] == [("date", datetime.date(2023, 12, 31))]
    # the state row stays (the match tells levels by length), the sum row "Deutschland" is skipped and counted
    assert [(r.key, r.name) for r in table.regions[:3]] == [("99", "Testland"), ("99001", "Alphakreis"), ("99002", "Betakreis")]
    assert len(table.regions) == 13 and table.rows_unkeyed == 1 and table.duplicates == 0 and not table.truncated


def test_the_signs_of_every_value_column_are_read_by_their_meaning() -> None:
    table = _read("genesis_destatis_kreise.csv")
    insgesamt, weiblich = _values(table, 0), _values(table, 1)
    assert insgesamt[1] == (109137.0, "value", None)
    assert insgesamt[3] == (None, "confidential", None)  # "."
    assert insgesamt[4] == (12345.0, "value", "limited")  # "(12.345)"
    assert insgesamt[5] == (98760.0, "value", "provisional")  # "98.760 p"
    assert insgesamt[6] == (None, "unreliable", None)  # "/"
    assert weiblich[3] == (None, "not_applicable", None)  # "x"
    assert weiblich[4] == (0.0, "zero", None)  # "-": zero, as the footer of this output says
    assert weiblich[5] == (49000.0, "value", "revised")
    assert weiblich[6] == (None, "missing", None)  # "…"
    assert table.counts == {"value": 34, "confidential": 1, "not_applicable": 1, "zero": 1, "unreliable": 1, "missing": 1}


def test_the_head_is_joined_by_column_and_a_merged_cell_does_not_run_on() -> None:
    table = _read("genesis_destatis_kreise.csv")
    # "Bevölkerung" spans two columns, "Fläche" next to it does not take over "weiblich" of the row below
    assert [m.name for m in table.measures] == ["Bevölkerung / insgesamt", "Bevölkerung / weiblich", "Fläche"]


def test_a_genesis_table_without_footer_and_with_one_are_the_same_table() -> None:
    with_footer = _read("genesis_destatis_kreise.csv")
    without = read_csv(_destatis(drop_from='"_____'), country="DE")
    assert without.columns == with_footer.columns and without.regions == with_footer.regions


def test_a_footnote_that_starts_with_a_number_is_no_area() -> None:
    footnote = '"_______________________________"'
    # after a blank line: fewer than ten keys behind it are no areas
    data = _destatis(replace={footnote: ";;;;\r\n\"12345 Fußnote zur Tabelle\";;;;\r\n" + footnote})
    assert len(read_csv(data, country="DE").regions) == 13
    # the footer marker alone cuts the table too
    data = _destatis(replace={footnote: '"Quelle: Test"\r\n"12345 Fußnote zur Tabelle"'})
    assert len(read_csv(data, country="DE").regions) == 13


def test_a_table_cut_off_in_the_head_still_reads_with_distinct_names() -> None:
    data = _destatis(replace={'"Kreise";;"Bevölkerung";;"Fläche"\r\n;;"insgesamt";"weiblich";\r\n;;"Anzahl";"Anzahl";"km²"\r\n': ""})
    table = read_csv(data, country="DE")
    assert [m.name for m in table.measures] == ["Column 3", "Column 4", "Column 5"]
    assert table.duplicates == 0


def test_a_cell_of_a_formula_is_text_and_a_label_with_one_stays_a_label() -> None:
    data = _destatis(replace={'"109.137"': '"=HYPERLINK(""https://example.org"",""x"")"', '"Fläche"': '"=cmd|\' /C calc\'!A0"'})
    table = read_csv(data, country="DE")
    assert table.columns[(0, 0)][1].state == "text" and table.counts["text"] == 1
    assert table.measures[2].name == "=cmd|' /C calc'!A0"


def test_an_empty_column_is_no_measure_and_a_column_of_signs_only_neither() -> None:
    rows = text("genesis_destatis_kreise.csv").replace('"km²"', '"km²";"leer"').replace('"341,50"', '"341,50";""')
    table = read_csv(rows.encode(), country="DE")
    assert [m.name for m in table.measures] == ["Bevölkerung / insgesamt", "Bevölkerung / weiblich", "Fläche"]
    signs = [f"99{i:03d};{'.' if i % 2 else 'x'}" for i in range(1, 13)]
    assert _code(("Kreis;Wert\n" + "\n".join(signs)).encode()) == "layout_unknown"


def test_a_key_that_comes_twice_with_other_values_is_counted_for_every_measure() -> None:
    rows = text("genesis_destatis_kreise.csv").splitlines()
    index = next(i for i, row in enumerate(rows) if row.startswith('"99002"'))
    other = '"99002";"Betakreis";"1";"2";"3,00"'
    table = read_csv("\n".join([*rows[: index + 1], other, *rows[index + 1 :]]).encode(), country="DE")
    assert table.duplicates == 3 and len(table.regions) == 13 and table.repeats == ""


def test_a_row_that_comes_twice_with_the_same_values_is_one_row() -> None:
    # F37: a copy has one value for its area.
    rows = text("genesis_destatis_kreise.csv").splitlines()
    index = next(i for i, row in enumerate(rows) if row.startswith('"99002"'))
    table = read_csv("\n".join([*rows[: index + 1], rows[index], *rows[index + 1 :]]).encode(), country="DE")
    assert table.duplicates == 0 and table.repeats == "copy" and len(table.regions) == 13


def _breakdown(categories: list[str]) -> bytes:
    rows = ["Kreis;Name;Geschlecht;Einwohner"]
    for i in range(1, 13):
        rows += [f"99{i:03d};Kreis {i};{category};{1000 * i + n}" for n, category in enumerate(categories)]
    return "\n".join(rows).encode()


def test_a_breakdown_becomes_part_of_the_measures_with_the_total_first() -> None:
    table = read_csv(_breakdown(["männlich", "weiblich", "Insgesamt"]), country="DE")
    assert table.repeats == "breakdown" and table.duplicates == 0 and len(table.regions) == 12
    assert [m.name for m in table.measures] == ["Einwohner / Insgesamt", "Einwohner / männlich", "Einwohner / weiblich"]
    assert table.columns[(0, 0)][0].value == 1002


def test_a_breakdown_without_a_total_is_never_summed_up() -> None:
    with pytest.raises(ImportFailed) as failed:
        read_csv(_breakdown(["männlich", "weiblich"]), country="DE")
    assert failed.value.code == "key_breakdown"


def test_repeats_that_a_column_tells_apart_only_with_another_are_an_extra_dimension() -> None:
    # A6: a long table with two further dimensions; refused as extra_dimension, read only in A21d/e.
    rows = ["Kreis;Name;Geschlecht;Alter;Einwohner"]
    for i in range(1, 13):
        rows += [f"99{i:03d};Kreis {i};{sex};{age};{1000 * i + n}"
                 for n, (sex, age) in enumerate([(s, a) for s in ("männlich", "weiblich") for a in ("jung", "alt")])]
    table = read_csv("\n".join(rows).encode(), country="DE")
    assert table.repeats == "dimensions" and table.duplicates > 0
    assert match_regions(table, [districts()]).note == "extra_dimension"


def test_a_column_of_periods_that_tells_repeats_apart_is_the_time() -> None:
    rows = ["Kreis;Name;Stand;Einwohner"]
    for i in range(1, 13):
        rows += [f"99{i:03d};Kreis {i};{year};{1000 * i + year - 2020}" for year in (2021, 2022)]
    table = read_csv("\n".join(rows).encode(), country="DE")
    assert table.repeats == "periods" and table.periods == ("2021", "2022") and table.duplicates == 0


def test_a_table_of_the_sum_row_alone_or_with_few_areas_has_no_region_key() -> None:
    assert _code(b"Land;Einwohner\nDG;Deutschland;83.000.000\n") == "no_region_key"
    rows = ["Kreis;Wert"] + [f"99{i:03d};{i}" for i in range(1, 6)]
    # A4: a few keys are fewer areas than a map needs, not a table without keys.
    assert _code("\n".join(rows).encode()) == "too_few_areas"


def test_a_few_keys_of_a_level_that_rests_say_so() -> None:
    rows = ["Bezirk;Wert"] + [f"09{i};{100 * i}" for i in range(1, 8)]
    assert _code("\n".join(rows).encode()) == "level_resting"


def test_a_few_small_numbers_among_values_are_no_keys() -> None:
    rows = ["Merkmal;Wert"] + [f"Merkmal {i};{10 + 3 * i}" for i in range(1, 6)]
    assert _code("\n".join(rows).encode()) == "no_region_key"


def test_numbers_that_look_like_keys_are_no_keys_when_they_carry_a_decimal_sign() -> None:
    rows = ["Fläche;Wert"] + [f"{10000 + i},5;{i}" for i in range(1, 13)]
    assert _code("\n".join(rows).encode()) == "no_region_key"


def test_the_table_limits_of_measures_and_periods_cut_and_say_so() -> None:
    rows = ["Kreis;" + ";".join(f"M{m}" for m in range(40))]
    rows += [f"99{i:03d};" + ";".join(str(i + m) for m in range(40)) for i in range(1, 13)]
    table = read_csv("\n".join(rows).encode(), country="DE")
    assert len(table.measures) == 30 and table.truncated
    years = ["Kreis;" + ";".join(str(1950 + y) for y in range(60))]
    years += [f"99{i:03d};" + ";".join(str(i + y) for y in range(60)) for i in range(1, 13)]
    table = read_csv("\n".join(years).encode(), country="DE")
    assert len(table.periods) == 50 and table.periods[-1] == "2009" and table.truncated


def test_a_table_over_the_cell_limit_is_too_large() -> None:
    assert _code(fixture("genesis_destatis_kreise.csv"), limits=TableLimits(max_cells=20)) == "too_large"


# --- other hosts -------------------------------------------------------------------------------------------------------


def test_statistik_bayern_in_windows_1252_with_key_and_name_in_one_cell() -> None:
    table = _read("genesis_bayern_gemeinden.csv")
    assert (table.layout, table.key_form, table.periods) == ("wide", "strict", ("",))
    assert table.regions[0] == table.regions[0].__class__("99001001", "Alphastadt, Stadt")
    assert [(m.name, m.unit, m.kind) for m in table.measures] == [
        ("Einwohner insgesamt", None, "count"),
        ("Einwohner je km²", None, "rate"),
        ("Fläche", "ha", "count"),
    ]
    assert _values(table, 0)[0] == (8733.0, "value", None) and _values(table, 1)[0] == (123.7, "value", None)
    assert [(s.kind, s.date) for s in table.stated] == [("date", datetime.date(2024, 12, 31))]  # 01.01.2025 -> 31.12.2024


def test_statistik_sachsen_flat_file_has_one_row_per_area_and_period() -> None:
    table = _read("genesis_sachsen_kreise_flat.csv")
    assert (table.layout, table.genesis, table.periods) == ("wide_time", True, ("2022", "2023"))
    # the constant Statistik_Code is no key and no measure, the Zeit columns are no measures
    assert [(m.name, m.unit) for m in table.measures] == [("Bevoelkerung", "Anzahl"), ("Flaeche", "km2")]
    assert len(table.regions) == 12 and table.duplicates == 0
    assert _values(table, 0, 0)[0][0] == 105000.0 and _values(table, 0, 1)[0][0] == 105321.0
    assert _values(table, 1, 0)[0][0] == 312.5


def test_it_nrw_has_key_and_name_apart_and_the_periods_in_the_head() -> None:
    table = _read("genesis_nrw_gemeinden.csv")
    assert table.periods == ("2022", "2023")
    assert [(m.name, m.unit) for m in table.measures] == [("Bevölkerung", None), ("Erwerbstätige", None)]
    assert table.regions[0].key == "99001001" and table.regions[0].name == "Alphahausen"
    assert [_values(table, 0, p)[0][0] for p in (0, 1)] == [5300.0, 5400.0]
    assert [_values(table, 1, p)[0][0] for p in (0, 1)] == [2090.0, 2140.0]
    assert [(s.kind, s.date) for s in table.stated] == [("date", datetime.date(2024, 12, 31))]


def test_a_table_in_the_manner_of_the_bfs() -> None:
    table = _read("bfs_gemeinden.csv", "CH")
    assert (table.layout, table.key_form, table.country, table.genesis) == ("wide_time", "strict", "CH", False)
    assert [(m.name, m.unit, m.kind) for m in table.measures] == [("Einwohner", None, "count"), ("Auslaenderanteil", "%", "rate")]
    assert table.periods == ("2022", "2023")
    assert _values(table, 0, 0)[0] == (13456.0, "value", None)  # 13'456
    # a dash is no zero outside the German key of signs, "…" is missing
    anteil = _values(table, 1, 0), _values(table, 1, 1)
    assert anteil[0][3] == (None, "missing", None) and anteil[1][4] == (None, "missing", None)
    assert table.counts == {"value": 46, "missing": 2}


def test_a_table_that_went_through_excel_has_lost_its_leading_zero() -> None:
    table = _read("excel_lost_zero.csv")
    assert (table.key_form, table.regions[0].key) == ("repairable", "7901")
    assert _values(table, 0)[0] == (1017.0, "value", None)


def test_a_long_table_has_a_label_column_a_unit_column_and_a_time_column() -> None:
    table = _read("long_kreise.csv")
    assert table.layout == "long" and table.periods == ("2022", "2023")
    assert [(m.name, m.unit, m.kind) for m in table.measures] == [("Einwohner", "Anzahl", "count"), ("Arbeitslosenquote", "%", "rate")]
    assert _values(table, 0, 1)[0][0] == 105100.0 and _values(table, 1, 0)[0][0] == 4.3
    assert len(table.regions) == 12 and table.duplicates == 0


def test_a_long_table_with_a_row_twice_is_counted() -> None:
    rows = text("long_kreise.csv").splitlines()
    table = read_csv("\n".join([*rows, rows[1].rsplit(";", 1)[0] + ";1"]).encode(), country="DE")
    assert table.duplicates == 1
    assert read_csv("\n".join([*rows, rows[1]]).encode(), country="DE").repeats == "copy"


def test_swiss_numbers_are_no_german_keys() -> None:
    # 9901 has four digits: a German key that lost a zero, by shape; the match refuses it by the sets (test_table_keys)
    table = _read("bfs_gemeinden.csv", "DE")
    assert table.key_form == "repairable" and table.regions[0].key == "9901"


def test_a_table_with_names_only_is_read_for_the_match_by_name() -> None:
    rows = ["Bundesland;Einwohner;Anteil (%)"] + [f"{name}land;{1000 + i};{i},5" for i, name in enumerate("ABCDEFGHIJKL")]
    table = read_csv("\n".join(rows).encode(), country="DE")
    assert table.key_form == "none" and table.regions[0].name == "Aland" and table.regions[0].key == ""
    assert [m.name for m in table.measures] == ["Einwohner", "Anteil"] and table.measures[1].unit == "%"


def _rows(count: int, *, blank_between: bool = False) -> bytes:
    lines = ["Kreis;Name;Wert"]
    for i in range(1, count + 1):
        lines.append(f"{10000 + i:05d}0000000;Name {i};{i}")
        if blank_between:
            lines.append("")
    return "\n".join(lines).encode()


def test_blank_lines_between_the_rows_cut_nothing_and_cost_no_quadratic_time() -> None:
    # review of A21b: a blank after every row cut the table at 21 of 30 areas, without a count
    assert len(read_csv(_rows(30, blank_between=True), country="DE").regions) == 30
    started = time.monotonic()
    table = read_csv(_rows(8000, blank_between=True), country="DE")
    assert len(table.regions) == 8000 and time.monotonic() - started < 5


def test_a_footnote_that_starts_with_a_number_is_still_cut() -> None:
    data = _rows(12) + b'\n\n"99999 Fussnote zur Tabelle"\n'
    assert len(read_csv(data, country="DE").regions) == 12


def test_a_name_is_cleaned_and_cut() -> None:
    long = "A" * 5000 + "\x07\x1b[31m"
    data = _rows(11) + f"\n990120000000;{long};12".encode()
    names = [region.name or "" for region in read_csv(data, country="DE").regions]
    assert max(map(len, names)) <= 200 and not any(char < " " for name in names for char in name)


def test_a_genesis_output_of_the_states_by_name_and_year_is_framed_and_read_by_name() -> None:
    table = _read("genesis_destatis_laender_jahre.csv")
    assert (table.layout, table.genesis, table.key_form, table.repeats) == ("wide_time", True, "none", "periods")
    assert len(table.regions) == 12 and table.periods == ("2021", "2022", "2023", "2024") and table.duplicates == 0
    assert [(m.name, m.unit) for m in table.measures] == [
        ("Bevölkerung", "Anzahl"), ("männlich", "Anzahl"), ("weiblich", "Anzahl"), ("Fläche", "km²"),
    ]
    assert _values(table, 0, 3)[0][0] == 10051.0 and _values(table, 2, 1)[2][1] == "confidential"
    assert all("Testdaten" not in region.name and "©" not in region.name for region in table.regions)


@pytest.mark.parametrize("digits", ["5", "3"])
def test_counts_with_the_length_of_a_key_after_a_column_of_names_are_no_keys(digits: str) -> None:
    content = text("genesis_destatis_laender_jahre.csv")
    if digits == "3":  # three digits look like a Regierungsbezirk, five like a Kreis
        content = re.sub(r";(\d{5})(?=;)", lambda m: f";{int(m[1]) % 900 + 100}", content)
    table = read_csv(content.encode(), country="DE")
    assert table.key_form == "none" and len(table.regions) == 12 and table.duplicates == 0


def test_a_column_of_keys_after_a_constant_label_stays_the_key() -> None:
    assert _read("genesis_sachsen_kreise_flat.csv").key_form == "strict"


@pytest.mark.parametrize(
    ("change", "framed"),
    [
        (lambda rows: rows, True),
        (lambda rows: rows[5:], False),  # no preamble
        (lambda rows: [*rows[:-3], '"__________";"x"', *rows[-2:]], False),  # the line is not alone in its row
        (lambda rows: [*rows, *['"Fußnote"'] * 8], False),  # more notes after the line than a foot has
        (lambda rows: [r for r in rows if not r.startswith('"__')], False),  # no line
    ],
)
def test_the_frame_of_a_genesis_output(change: object, framed: bool) -> None:
    rows = change(text("genesis_destatis_laender_jahre.csv").splitlines())  # type: ignore[operator]
    grid = [[cell.strip() for cell in row] for row in csv.reader(rows, delimiter=";")]
    assert (genesis_frame(grid) is not None) == framed


def _detail(data: bytes) -> tuple[str, ...]:
    with pytest.raises(ImportFailed) as failed:
        read_csv(data, country="DE")
    assert failed.value.code == "layout_unknown"
    return failed.value.detail


def test_a_layout_unknown_says_why_and_how_wide_without_a_cell() -> None:
    # B3: no column of values at all, or a column naming the measure beside more than one column of values
    signs = [f"99{i:03d};{'.' if i % 2 else 'x'}" for i in range(1, 13)]
    assert _detail(("Kreis;Wert\n" + "\n".join(signs)).encode()) == ("cause:no-values", "cols:1")
    wide = [f"99{i:03d};Kreis {i};Einwohner;{i};{2 * i}" for i in range(1, 13)]
    head = "Schluessel;Kreis;Merkmal;Anzahl;Anteil\n"
    assert _detail((head + "\n".join(wide)).encode()) == ("cause:label-values-2", "cols:3")
