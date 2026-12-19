"""PX to table: header, codepage, data, signs, time formats and the limits (A21b PR 2)."""

from __future__ import annotations

import time

import pytest

from earthx.processing.table_keys import match_regions
from earthx.processing.table_layout import TableLimits
from earthx.processing.table_px import is_px, read_px
from earthx.processing.vector_import import ImportFailed
from tests.earthx.processing.tables import NAMES, districts, fixture, swiss


def _px(
    *,
    variables: tuple[tuple[str, list[str]], ...] | None = None,
    extra: str = "",
    data: str | None = None,
    codepage: str | None = "utf-8",
) -> str:
    """A small PX file: by default twelve Swiss municipalities and two years, values 1 to 24."""
    variables = variables or (
        ("Gemeinde", [f"......99{i:02d} {name}wil" for i, name in enumerate(NAMES, start=1)]),
        ("Jahr", ["2022", "2023"]),
    )
    lines = [f'CODEPAGE="{codepage}";'] if codepage else []
    lines.append('TITLE="Synthetisch";')
    lines.append(f'STUB="{variables[0][0]}";')
    if len(variables) > 1:
        lines.append("HEADING=" + ",".join(f'"{name}"' for name, _ in variables[1:]) + ";")
    for name, values in variables:
        lines.append(f'VALUES("{name}")=' + ",".join(f'"{value}"' for value in values) + ";")
    lines.append(extra)
    size = 1
    for _, values in variables:
        size *= len(values)
    lines.append("DATA=")
    lines.append((data if data is not None else " ".join(str(i) for i in range(1, size + 1))) + ";")
    return "\n".join(lines)


def _code(text: str | bytes, limits: TableLimits | None = None) -> str:
    with pytest.raises(ImportFailed) as failed:
        read_px(text.encode() if isinstance(text, str) else text, country="CH", limits=limits or TableLimits())
    return failed.value.code


def test_the_fixture_reads_as_twelve_swiss_municipalities() -> None:
    table = read_px(fixture("px_bfs_gemeinden.px"), country="CH")
    assert (table.layout, table.country, table.key_form) == ("cube", "CH", "strict")
    assert (len(table.regions), table.rows_unkeyed) == (12, 2)  # Schweiz and the canton have no key
    assert (table.regions[0].key, table.regions[0].name) == ("9901", "Alphawil")
    assert [(m.name, m.unit, m.kind) for m in table.measures] == [("Schweiz", "Personen", "count"), ("Ausland", "Personen", "count")]
    assert table.periods == ("2022", "2023")
    assert table.counts == {"value": 44, "missing": 3, "not_applicable": 1}
    match = match_regions(table, [swiss()])
    assert (match.ok, match.matched) == (True, 12)


def test_the_dots_and_the_dash_of_px_are_gaps_never_values() -> None:
    dots = ['"."', '".."', '"..."', '"...."', '"....."', '"......"', '"-"', "-"]
    data = " ".join([*dots, '"x"', '"/"', '"*"', "1.5"] + ["1"] * 12)
    cells = read_px(_px(data=data).encode(), country="CH").columns
    states = [cells[(0, p)][r].state for r in range(6) for p in range(2)]
    assert states == ["missing"] * 8 + ["not_applicable", "unreliable", "confidential", "value"]  # F28 = 1
    assert cells[(0, 1)][5].value == 1.5


def test_the_meanings_of_the_signs_are_kept_but_never_applied() -> None:
    table = read_px(fixture("px_bfs_gemeinden.px"), country="CH")
    assert table.symbols == (
        ("DATASYMBOL2", "Angabe nicht verfügbar (synthetisch)"),
        ("DATASYMBOLNIL", "Keine Angabe (synthetisch)"),
    )  # the French one is another language
    extra = 'DATASYMBOL1="0";\nDATASYMBOLNIL="Null";\nDATANOTE="#";'
    applied = read_px(_px(extra=extra, data=" ".join(['"."', '"-"'] + ["1"] * 22)).encode(), country="CH")
    assert [keyword for keyword, _ in applied.symbols] == ["DATASYMBOL1", "DATASYMBOLNIL"]
    assert applied.counts == {"missing": 2, "value": 22}  # "." is no zero though the head says so
    assert read_px(_px().encode(), country="CH").symbols == ()


def test_the_meanings_of_the_signs_are_bounded() -> None:
    extra = "\n".join(f'DATASYMBOL{i}("{i}")="{"a" * 300}";' for i in range(30))
    symbols = read_px(_px(extra=extra).encode(), country="CH").symbols
    assert len(symbols) == 20 and {len(text) for _, text in symbols} == {200}


def test_the_main_language_is_read_and_long_texts_are_joined() -> None:
    extra = 'TITLE[fr]="Titre";\nNOTE="Gebietsstand "\n"01.01.2023";\nVALUES[fr]("Commune")="a","b";'
    table = read_px(_px(extra=extra).encode(), country="CH")
    assert [stated.kind for stated in table.stated] == ["date"]  # the note over two lines names the stand


def test_a_subkey_with_brackets_and_a_content_variable_with_units() -> None:
    variables = (
        ("Gemeinde", [f"......99{i:02d} {name}wil" for i, name in enumerate(NAMES, start=1)]),
        ("Merkmal (Art)", ["Einwohner", "Dichte"]),
    )
    extra = 'CONTVARIABLE="Merkmal (Art)";\nUNITS("Einwohner")="Personen";\nUNITS("Dichte")="Personen je km2";'
    table = read_px(_px(variables=variables, extra=extra).encode(), country="CH")
    assert [(m.name, m.unit, m.kind) for m in table.measures] == [
        ("Einwohner", "Personen", "count"),
        ("Dichte", "Personen je km2", "rate"),
    ]


@pytest.mark.parametrize(
    ("form", "codes", "periods"),
    [("A1", ["2022", "2023"], ("2022", "2023")), ("M1", ["202211", "202212"], ("2022-11", "2022-12")),
     ("Q1", ["20221", "20222"], ("2022Q1", "2022Q2"))],
)
def test_the_time_formats_of_tlist_are_periods(form: str, codes: list[str], periods: tuple[str, ...]) -> None:
    variables = (("Gemeinde", [f"......99{i:02d} {name}wil" for i, name in enumerate(NAMES, start=1)]), ("Zeit", codes))
    extra = f'TIMEVAL("Zeit")=TLIST({form}),' + ",".join(f'"{code}"' for code in codes) + ";"
    assert read_px(_px(variables=variables, extra=extra).encode(), country="CH").periods == periods


def test_an_age_of_numbers_is_no_area_and_codes_serve_where_labels_have_none() -> None:
    variables = (
        ("Alter", [str(age) for age in range(1, 21)]),
        ("Gemeinde", [f"{name}wil" for name in NAMES]),
    )
    codes = 'CODES("Gemeinde")=' + ",".join(f'"{9900 + i}"' for i in range(1, 13)) + ";"
    table = read_px(_px(variables=variables, extra=codes).encode(), country="CH")
    assert [region.key for region in table.regions][:2] == ["9901", "9902"] and table.regions[0].name == "Alphawil"
    assert len(table.measures) == 20


def test_a_german_px_is_matched_to_the_german_sets() -> None:
    variables = (("Kreis", [f"99{i:03d} {name}kreis" for i, name in enumerate(NAMES, start=1)]), ("Jahr", ["2023"]))
    table = read_px(_px(variables=variables).encode(), country="DE")
    assert match_regions(table, [districts()]).matched == 12


def test_the_codepage_decides_the_encoding() -> None:
    text = _px(extra='NOTE="Größe";', codepage="iso-8859-1")
    assert read_px(text.encode("latin-1"), country="CH").regions[0].name == "Alphawil"
    assert _code(_px(extra='NOTE="Größe";', codepage="utf-8").encode("latin-1")) == "encoding"  # a wrong codepage
    assert _code(_px(codepage="ebcdic-cp-de")) == "encoding"
    assert _code(_px(codepage=None).encode("utf-16")) == "encoding"
    assert read_px(_px(codepage=None, extra='NOTE="Größe";').encode("cp1252"), country="CH").regions


@pytest.mark.parametrize(
    "text",
    [
        _px(data="1 2 3"),
        _px(data=" ".join(["1"] * 25)),
        _px(data=" ".join(["1"] * 24)).replace(";", "", 2).rsplit(";", 1)[0],
        'STUB="Gemeinde";\nDATA=\n1;',
        'STUB="a","a";\nVALUES("a")="1";\nDATA=\n1;',
        _px().replace('TITLE="Synthetisch";', 'TITLE="offen;'),
    ],
)
def test_a_broken_px_is_invalid(text: str) -> None:
    assert _code(text) == "px_invalid"


def test_sparse_data_with_keys_is_not_read() -> None:
    assert _code(_px(extra='KEYS("Gemeinde")=CODES;')) == "layout_unknown"


def test_a_cube_beyond_the_cell_limit_is_refused_before_its_data_is_read() -> None:
    variables = (("Gemeinde", [str(i) for i in range(3000)]), ("Merkmal", [str(i) for i in range(3000)]))
    started = time.monotonic()
    assert _code(_px(variables=variables, data="1")) == "too_large"
    assert time.monotonic() - started < 5


def test_too_many_dimensions_are_too_large() -> None:
    variables = tuple((f"V{i}", ["a"]) for i in range(25))
    assert _code(_px(variables=variables, data="1")) == "too_large"


def test_a_file_that_is_no_px_is_not_a_table() -> None:
    assert _code(b"Kreis;Wert\n99001;1\n") == "not_a_table"
    assert not is_px(b"Kreis;Wert\n99001;1\n") and is_px(_px().encode())
    assert not is_px(b"TITLE=a;\n")  # a keyword but no data


def test_without_areas_there_is_no_region_key() -> None:
    variables = (("Merkmal", [f"M{i}" for i in range(12)]), ("Jahr", ["2023"]))
    assert _code(_px(variables=variables)) == "no_region_key"


def test_a_text_of_many_pieces_is_joined_in_linear_time() -> None:
    started = time.monotonic()
    read_px(_px(extra="NOTE=" + '"ab"' * 400_000 + ";").encode(), country="CH")
    assert time.monotonic() - started < 5


@pytest.mark.parametrize("name", ["Gemeindegrößenklasse", "Kreistyp", "Regionaltyp", "Gemeindetyp (BFS)"])
def test_a_class_of_areas_is_no_area_dimension(name: str) -> None:
    variables = ((name, [f"{i:02d} Klasse {i}" for i in range(1, 12)]), ("Jahr", ["2023"]))
    with pytest.raises(ImportFailed) as failed:
        read_px(_px(variables=variables).encode(), country="DE")
    assert failed.value.code == "no_region_key"


def test_weeks_and_quarters_out_of_range_are_no_periods() -> None:
    variables = (("Gemeinde", [f"......99{i:02d} {name}wil" for i, name in enumerate(NAMES, start=1)]),
                 ("Woche", ["2022W5", "2022W10", "2022Q5"]))
    extra = 'TIMEVAL("Woche")=TLIST(W1),"2022W5","2022W10","2022Q5";'
    assert read_px(_px(variables=variables, extra=extra).encode(), country="CH").periods == ("2022Q5", "2022W05", "2022W10")
