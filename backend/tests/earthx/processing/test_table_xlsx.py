"""XLSX to table: sheets, numbers, dates, merged heads, formulas as text, and the limits against bombs (A21b PR 2)."""

from __future__ import annotations

import datetime
import io
import time
import zipfile

import pytest

from earthx.processing.table_keys import match_regions
from earthx.processing.table_layout import TableLimits
from earthx.processing.table_xlsx import read_xlsx
from earthx.processing.vector_import import ImportFailed
from tests.earthx.processing.tables import FIXTURES, NAMES, districts, sheet_xml, workbook, xlsx_kreise


def _code(data: bytes, limits: TableLimits | None = None, country: str = "DE") -> str:
    with pytest.raises(ImportFailed) as failed:
        read_xlsx(data, country=country, limits=limits or TableLimits())
    return failed.value.code


def _districts(values: list[object] | None = None) -> list[list[object]]:
    rows: list[list[object]] = [["Kreis", "Name", "Einwohner"]]
    for i, name in enumerate(NAMES, start=1):
        rows.append([f"99{i:03d}", f"{name}kreis", (values or [])[i - 1] if values else 1000 * i])
    return rows


def _replace(data: bytes, member: str, content: bytes) -> bytes:
    """The workbook with one member replaced."""
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as source, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as target:
        for info in source.infolist():
            target.writestr(info, content if info.filename == member else source.read(info))
    return out.getvalue()


def test_the_fixture_is_the_workbook_of_the_helper() -> None:
    assert (FIXTURES / "xlsx_kreise.xlsx").read_bytes() == xlsx_kreise()


def test_the_first_visible_sheet_with_a_key_column_is_read() -> None:
    table = read_xlsx(xlsx_kreise(), country="DE")
    assert (table.layout, table.key_form, len(table.regions)) == ("wide", "strict", 12)
    assert table.regions[0].name == "Alphakreis"  # not the hidden sheet of keys before it, not the notes
    assert [measure.name for measure in table.measures] == ["Bevölkerung / männlich", "Bevölkerung / weiblich", "Fläche"]
    assert table.measures[2].unit == "km²"
    assert table.periods == ("", "2023-12-31")  # a head cell in a date format names a period
    assert table.counts == {"value": 34, "confidential": 1, "text": 1}
    assert match_regions(table, [districts()]).matched == 12


def test_a_number_is_its_value_whatever_the_decimal_sign_of_the_column() -> None:
    table = read_xlsx(xlsx_kreise(), country="DE")
    area = table.columns[(2, 1)]
    assert area[0].value == pytest.approx(101.234)  # not 101 234 in a German workbook
    assert area[6].value == 12.5  # a number stored as text "12,5" is read in the style of the country


def test_a_formula_stays_text_and_its_stored_result_is_not_read() -> None:
    female = read_xlsx(xlsx_kreise(), country="DE").columns[(1, 0)]
    assert female[4].state == "text" and female[4].value is None  # the file stores 5003 as its result


@pytest.mark.parametrize("formula", ["=HYPERLINK(\"http://example.invalid\",\"x\")", "=cmd|' /C calc'!A0", "=1+1"])
def test_a_formula_or_an_injection_as_text_is_never_a_value(formula: str) -> None:
    rows = _districts()
    rows[3][2] = ("=", formula[1:], 7)
    rows[4][2] = formula  # the same as a shared string
    column = read_xlsx(workbook([("Daten", rows)]), country="DE").columns[(0, 0)]
    assert (column[2].state, column[3].state) == ("text", "text")


def test_a_macro_member_is_never_opened() -> None:
    bomb = b"\x00" * (50 * 1024 * 1024)  # unpacks far beyond the limit below
    data = workbook([("Daten", _districts())], extra={"xl/vbaProject.bin": bomb})
    table = read_xlsx(data, country="DE", limits=TableLimits(max_unpacked_bytes=1024 * 1024))
    assert len(table.regions) == 12


def test_a_merged_head_reaches_its_columns_and_a_merged_number_is_not_copied() -> None:
    rows: list[list[object]] = [["Kreis", "Bevölkerung", None, "Fläche"], [None, "2022", "2023", "2023"]]
    rows += [[f"99{i:03d}", 10 * i, 11 * i, 5 if i == 1 else None] for i in range(1, 13)]
    data = workbook([("Daten", rows)], merges={"Daten": ("B1:C1", "D3:D14")})
    table = read_xlsx(data, country="DE")
    assert [m.name for m in table.measures] == ["Bevölkerung", "Fläche"] and table.periods == ("2022", "2023")
    area = table.columns[(1, 1)]
    assert area[0].value == 5 and [cell.state for cell in area[1:]] == ["missing"] * 11


def test_a_workbook_of_the_1904_date_system_reads_its_dates() -> None:
    data = workbook([("Daten", [["Kreis", datetime.date(2023, 12, 31)], *[[f"99{i:03d}", i] for i in range(1, 13)]])])
    book = zipfile.ZipFile(io.BytesIO(data)).read("xl/workbook.xml")
    shifted = _replace(data, "xl/workbook.xml", book.replace(b"<sheets>", b'<workbookPr date1904="1"/><sheets>'))
    assert read_xlsx(data, country="DE").periods == ("2023-12-31",)
    assert read_xlsx(shifted, country="DE").periods == ("2028-01-01",)  # the same serial, four years later


def test_cells_without_reference_follow_the_cell_before() -> None:
    rows = "".join(
        f'<row><c t="inlineStr"><is><t>99{i:03d}</t></is></c><c><v>{i}</v></c></row>' for i in range(1, 13)
    )
    head = '<row><c t="inlineStr"><is><t>Kreis</t></is></c><c t="inlineStr"><is><t>Wert</t></is></c></row>'
    xml = f'<worksheet xmlns="x"><sheetData>{head}{rows}</sheetData></worksheet>'.encode()
    table = read_xlsx(_replace(workbook([("Daten", [["a"]])]), "xl/worksheets/sheet1.xml", xml), country="DE")
    assert len(table.regions) == 12 and table.columns[(0, 0)][11].value == 12


def test_a_sheet_without_keys_is_read_by_names_when_no_sheet_has_keys() -> None:
    rows = [["Land", "Wert"], *[[f"{name}land", i] for i, name in enumerate(NAMES, start=1)]]
    assert read_xlsx(workbook([("Daten", rows)]), country="DE").key_form == "none"


@pytest.mark.parametrize(
    ("data", "code"),
    [
        (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 64, "not_a_table"),
        (b"Kreis;Wert\n", "not_a_table"),
        (b"PK\x03\x04 broken", "xlsx_invalid"),
    ],
)
def test_a_file_that_is_no_workbook_is_refused(data: bytes, code: str) -> None:
    assert _code(data) == code


def test_a_zip_without_a_workbook_is_invalid() -> None:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as zipped:
        zipped.writestr("mimetype", "application/vnd.oasis.opendocument.spreadsheet")
        zipped.writestr("content.xml", "<office:document-content/>")
    assert _code(out.getvalue()) == "xlsx_invalid"


def test_an_empty_workbook_and_one_of_text_only_say_so() -> None:
    assert _code(workbook([("Leer", [])])) == "empty"
    assert _code(workbook([("Text", [["Nur ein Satz."]])])) == "no_region_key"


def test_a_sheet_that_unpacks_beyond_the_limit_is_too_large_and_stops_early() -> None:
    rows = [["Kreis", "Wert"], *[[f"99{i:03d}", "x" * 1000] for i in range(1, 13)]] * 100
    data = workbook([("Daten", rows)])
    started = time.monotonic()
    assert _code(data, TableLimits(max_unpacked_bytes=200 * 1024)) == "too_large"
    assert time.monotonic() - started < 5


def test_a_zip_that_declares_too_many_members_is_refused() -> None:
    extra = {f"xl/media/image{i}.bin": b"" for i in range(20)}
    assert _code(workbook([("Daten", _districts())], extra=extra), TableLimits(max_zip_members=10)) == "zip_too_large"


@pytest.mark.parametrize(("ref", "code"), [("XFD1", "too_large"), ("A2000000", "too_large")])
def test_a_cell_far_out_is_too_large(ref: str, code: str) -> None:
    xml = sheet_xml(_districts(), (), []).replace("</sheetData>", f'<row><c r="{ref}"><v>1</v></c></row></sheetData>')
    assert _code(_replace(workbook([("Daten", _districts())]), "xl/worksheets/sheet1.xml", xml.encode())) == code


def test_more_cells_than_the_limit_are_too_large() -> None:
    assert _code(workbook([("Daten", _districts())]), TableLimits(max_cells=20)) == "too_large"


def test_a_merge_over_the_whole_sheet_fills_only_the_cells_it_has() -> None:
    data = workbook([("Daten", _districts())], merges={"Daten": ("A1:XFD1048576",)})
    table = read_xlsx(data, country="DE")  # "Kreis" stays in the cells that exist, the keys below keep their text
    assert len(table.regions) == 12


@pytest.mark.parametrize(
    "xml",
    [
        b'<?xml version="1.0"?><!DOCTYPE lolz [<!ENTITY lol "lol"><!ENTITY lol2 "&lol;&lol;">]><worksheet>&lol2;</worksheet>',
        b'<?xml version="1.0"?><!DOCTYPE x SYSTEM "http://example.invalid/x.dtd"><worksheet/>',
        b"<worksheet>" + b"<a>" * 1000 + b"</a>" * 1000 + b"</worksheet>",
        b"<worksheet><sheetData><row>",
    ],
)
def test_entities_a_dtd_deep_nesting_and_broken_xml_are_invalid(xml: bytes) -> None:
    assert _code(_replace(workbook([("Daten", _districts())]), "xl/worksheets/sheet1.xml", xml)) == "xlsx_invalid"


def test_only_the_first_sheets_are_tried() -> None:
    sheets = [(f"Text{i}", [["Nur Text"]]) for i in range(3)] + [("Daten", _districts())]
    assert _code(workbook(sheets), TableLimits(max_sheets=3)) == "no_region_key"
    assert len(read_xlsx(workbook(sheets), country="DE").regions) == 12


def test_a_shared_string_out_of_range_is_an_empty_cell() -> None:
    xml = sheet_xml(_districts(), (), []).replace('t="s"><v>1</v>', 't="s"><v>99999</v>', 1).encode()
    assert len(read_xlsx(_replace(workbook([("Daten", _districts())]), "xl/worksheets/sheet1.xml", xml), country="DE").regions) == 12


def _with(data: bytes, member: str, content: bytes, compression: int = zipfile.ZIP_DEFLATED) -> bytes:
    """The workbook with one member replaced, stored with ``compression``."""
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as source, zipfile.ZipFile(out, "w") as target:
        for info in source.infolist():
            if info.filename == member:
                target.writestr(zipfile.ZipInfo(member, info.date_time), content, compress_type=compression)
            else:
                target.writestr(info, source.read(info))
    return out.getvalue()


@pytest.mark.parametrize("compression", [zipfile.ZIP_BZIP2, zipfile.ZIP_LZMA])
def test_a_member_packed_otherwise_than_by_deflate_is_invalid(compression: int) -> None:
    data = workbook([("Daten", _districts())])
    xml = zipfile.ZipFile(io.BytesIO(data)).read("xl/worksheets/sheet1.xml")
    assert _code(_with(data, "xl/worksheets/sheet1.xml", xml, compression)) == "xlsx_invalid"


def test_a_long_shared_text_in_many_cells_is_too_large_and_quick() -> None:
    rows: list[list[object]] = [["Kreis", "Name"]] + [[f"99{i:03d}", "x" * 30_000] for i in range(1, 13)] * 300
    started = time.monotonic()
    assert _code(workbook([("Daten", rows)]), TableLimits(max_bytes=10 * 1024 * 1024)) == "too_large"
    assert time.monotonic() - started < 5


@pytest.mark.parametrize(
    ("member", "xml"),
    [
        ("xl/worksheets/sheet1.xml", b"<worksheet><sheetData><row><c>" + b"<x/>" * 2000 + b"</c></row></sheetData></worksheet>"),
        ("xl/sharedStrings.xml", b"<sst><si>" + b"<x/>" * 2000 + b"</si></sst>"),
    ],
)
def test_a_cell_or_string_item_of_many_elements_is_invalid(member: str, xml: bytes) -> None:
    assert _code(_replace(workbook([("Daten", _districts())]), member, xml)) == "xlsx_invalid"


def test_more_elements_than_three_times_the_cells_are_too_large() -> None:
    xml = b"<worksheet><sheetData>" + b"<x/>" * 100 + b"</sheetData></worksheet>"
    data = _replace(workbook([("Daten", _districts())]), "xl/worksheets/sheet1.xml", xml)
    assert _code(data, TableLimits(max_cells=20)) == "too_large"


def test_a_repeated_large_merge_is_left_alone_and_quick() -> None:
    rows = _districts() + [["x"] * 400 for _ in range(200)]
    xml = sheet_xml(rows, ("A1:OJ214",) * 1, [])
    merges = "".join(f'<mergeCell ref="A{i}:OJ214"/>' for i in range(1, 3000))
    xml = xml.replace("<mergeCells", f"<mergeCells>{merges}</mergeCells><mergeCells", 1)
    data = workbook([("Daten", rows)], merges={"Daten": ("A1:OJ214",)})
    started = time.monotonic()
    read_xlsx(_replace(data, "xl/worksheets/sheet1.xml", xml.encode()), country="DE")
    assert time.monotonic() - started < 10


def test_a_central_directory_larger_than_declared_members_allow_is_too_large() -> None:
    data = bytearray(workbook([("Daten", _districts())]))
    end = data.rfind(b"PK\x05\x06")
    data[end + 12 : end + 16] = (2**31).to_bytes(4, "little")
    assert _code(bytes(data)) == "zip_too_large"


def test_rows_without_cell_references_keep_their_numbers() -> None:
    xml = (
        b'<worksheet><sheetData><row r="1"><c t="inlineStr"><is><t>Kreis</t></is></c></row>'
        + b"".join(f'<row r="{i + 4}"><c t="inlineStr"><is><t>99{i:03d}</t></is></c><c><v>{i}</v></c></row>'.encode()
                   for i in range(1, 13))
        + b"</sheetData></worksheet>"
    )
    data = _replace(workbook([("Daten", [["a"]])]), "xl/worksheets/sheet1.xml", xml)
    assert len(read_xlsx(data, country="DE").regions) == 12


@pytest.mark.parametrize("ref", ['r="B0"', 'r="1A"'])
def test_a_broken_reference_is_invalid(ref: str) -> None:
    xml = sheet_xml(_districts(), (), []).replace('r="B2"', ref, 1).encode()
    assert _code(_replace(workbook([("Daten", _districts())]), "xl/worksheets/sheet1.xml", xml)) == "xlsx_invalid"


def test_an_empty_cell_far_out_is_no_cell() -> None:
    xml = sheet_xml(_districts(), (), []).replace("</sheetData>", '<row r="5000000"><c r="XFD5000000"/></row></sheetData>')
    assert len(read_xlsx(_replace(workbook([("Daten", _districts())]), "xl/worksheets/sheet1.xml", xml.encode()),
                         country="DE").regions) == 12


def test_a_sheet_relation_to_a_macro_member_is_not_opened() -> None:
    data = workbook([("Daten", _districts())], extra={"xl/vbaProject.bin": b"\x00" * 64})
    rels = zipfile.ZipFile(io.BytesIO(data)).read("xl/_rels/workbook.xml.rels")
    data = _replace(data, "xl/_rels/workbook.xml.rels", rels.replace(b"worksheets/sheet1.xml", b"vbaProject.bin"))
    assert _code(data) == "xlsx_invalid"


def _cover() -> list[list[object]]:
    return [["Statistischer Bericht (Testdaten)"], [], ["Herausgeber: Testamt"], ["Impressum"]]


def _contents() -> list[list[object]]:
    """A list of contents with the key and the name of each district in one cell, as a sheet before the data has."""
    return [["Inhalt", "Seite"], *[[f"99{i:03d} {name}kreis", i + 2] for i, name in enumerate(NAMES, start=1)]]


def _names(count: int) -> list[list[object]]:
    """Data by name, as the sheets of the Statistikamt Nord have them: counts of five digits after the names."""
    return [["Kreis", "Einwohner", "Fläche"], *[[f"{name}kreis", 10000 + 731 * i, 100 + i] for i, name in enumerate(NAMES[:count])]]


def test_the_sheet_with_the_most_key_rows_wins_not_the_first() -> None:
    few = _districts()[:11]  # ten districts
    data = workbook([("Deckblatt", _cover()), ("Wenige", few), ("Inhalt", _contents()), ("Kreise", _districts())])
    table = read_xlsx(data, country="DE")
    assert len(table.regions) == 12 and table.regions[0].name == "Alphakreis"


def test_a_list_of_contents_with_key_and_name_in_one_cell_does_not_count_against_data_by_name() -> None:
    data = workbook([("Deckblatt", _cover()), ("Inhalt", _contents()), ("Daten 1", _names(10)), ("Daten 2", _names(12))])
    table = read_xlsx(data, country="DE")
    assert (table.key_form, len(table.regions)) == ("none", 12)
    assert table.measures[0].name == "Einwohner"  # the counts after the names are no keys


def test_a_list_of_contents_alone_is_still_read() -> None:
    table = read_xlsx(workbook([("Deckblatt", _cover()), ("Inhalt", _contents())]), country="DE")
    assert table.key_form != "none" and len(table.regions) == 12


def test_a_workbook_of_cover_and_notes_only_has_no_region_key() -> None:
    assert _code(workbook([("Deckblatt", _cover()), ("Hinweise", [["Erläuterungen"], ["Zeichen: . = unbekannt"]])])) == "no_region_key"


def test_a_workbook_without_a_table_says_what_its_most_telling_sheet_says() -> None:
    # A4: a cover sheet, a sheet of eight keys; the code is that of the keys, not of the cover in front.
    cover = [["Statistischer Bericht"], ["Hamburg und Schleswig-Holstein"]]
    few = [["Bezirk", "Einwohner"], *[[f"99{i:03d}", 1000 * i] for i in range(1, 9)]]
    assert _code(workbook([("Titel", cover), ("Tabelle", few)])) == "too_few_areas"
    assert _code(workbook([("Titel", cover), ("Inhalt", cover)])) == "no_region_key"


def test_a_workbook_without_a_table_names_the_sheet_that_said_it_and_how_many_there_are() -> None:
    # B3: the cover first, then a sheet whose measures stand beside two columns of values
    cover = [["Statistischer Bericht"], ["Hamburg und Schleswig-Holstein"]]
    wide = [["Schluessel", "Kreis", "Merkmal", "Anzahl", "Anteil"],
            *[[f"99{i:03d}", f"Kreis {i}", "Einwohner", i, 2 * i] for i in range(1, 13)]]
    with pytest.raises(ImportFailed) as failed:
        read_xlsx(workbook([("Titel", cover), ("Tabelle", wide), ("Hinweise", [["Zeichen"]])]), country="DE")
    assert failed.value.code == "layout_unknown"
    assert failed.value.detail == ("cause:label-values-2", "cols:3", "sheet:2", "sheets:3")
