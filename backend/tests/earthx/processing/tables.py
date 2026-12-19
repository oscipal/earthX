"""Synthetic tables and boundary keys for the table tests of the statistics map (A21b).

The fixtures live in ``tests/fixtures/display/table/`` (see its README); the keys start with ``99``, a state that does not
exist. Nothing here comes from a real source (adr/0002).
"""

from __future__ import annotations

from pathlib import Path

from earthx.processing.table_keys import BoundaryKeys

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "display" / "table"
NAMES = ["Alpha", "Beta", "Gamma", "Delta", "Epsilon", "Zeta", "Eta", "Theta", "Iota", "Kappa", "Lambda", "My"]


def fixture(name: str) -> bytes:
    """The file with CRLF line ends, whatever the checkout did to them (the files are stored with LF)."""
    return (FIXTURES / name).read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")


def text(name: str, encoding: str = "utf-8-sig") -> str:
    return fixture(name).decode(encoding)


def districts(stand: str = "2023-12-31", *, drop: int = 0) -> BoundaryKeys:
    """Twelve districts ``99001`` to ``99012`` as a boundary set (ARS with 12 digits); ``drop`` leaves out the last ones."""
    keys = {f"99{i:03d}" + "0" * 7: f"{name}kreis" for i, name in enumerate(NAMES, start=1)}
    for key in list(keys)[len(keys) - drop :]:
        del keys[key]
    return BoundaryKeys("de-district", "DE", "district", stand, keys)


def states(stand: str = "2023-12-31") -> BoundaryKeys:
    return BoundaryKeys("de-state", "DE", "state", stand, {"99" + "0" * 10: "Testland"})


def municipalities(stand: str = "2024-12-31") -> BoundaryKeys:
    """Twelve municipalities of the district ``99001``: ARS ``99001`` + four digits of the association + three digits."""
    keys = {f"99001{'0000'}{i:03d}": f"{name}stadt" for i, name in enumerate(NAMES, start=1)}
    return BoundaryKeys("de-municipality", "DE", "municipality", stand, keys)


def swiss(stand: str = "2025-01-01") -> BoundaryKeys:
    keys = {f"CH-99{i:02d}": f"{name}wil" for i, name in enumerate(NAMES, start=1)}
    return BoundaryKeys("ch-municipality", "CH", "municipality", stand, keys)


# --- workbooks (A21b PR 2) -------------------------------------------------------------------------------------------

#: A cell of :func:`workbook`: a text (a shared string), a number, a date (a number in a date format), ``("=", formula,
#: result)`` or ``("inline", text)``.
XCell = object
_NS = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
_RNS = 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


def _column(index: int) -> str:
    letters = ""
    index += 1
    while index:
        index, rest = divmod(index - 1, 26)
        letters = chr(65 + rest) + letters
    return letters


def _escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def sheet_xml(rows: list[list[XCell]], merges: tuple[str, ...], shared: list[str]) -> str:
    """The XML of one sheet; texts go to ``shared``."""
    import datetime

    lines = []
    for r, row in enumerate(rows, start=1):
        cells = []
        for c, value in enumerate(row):
            ref = f"{_column(c)}{r}"
            if value is None or value == "":
                continue
            if isinstance(value, tuple) and value[0] == "=":
                cells.append(f'<c r="{ref}"><f>{_escape(value[1])}</f><v>{value[2]}</v></c>')
            elif isinstance(value, tuple) and value[0] == "inline":
                cells.append(f'<c r="{ref}" t="inlineStr"><is><t>{_escape(value[1])}</t></is></c>')
            elif isinstance(value, datetime.date):
                serial = (value - datetime.date(1899, 12, 30)).days
                cells.append(f'<c r="{ref}" s="1"><v>{serial}</v></c>')
            elif isinstance(value, (int, float)):
                cells.append(f'<c r="{ref}"><v>{value!r}</v></c>')
            else:
                shared.append(str(value))
                cells.append(f'<c r="{ref}" t="s"><v>{len(shared) - 1}</v></c>')
        lines.append(f'<row r="{r}">{"".join(cells)}</row>')
    merged = "".join(f'<mergeCell ref="{ref}"/>' for ref in merges)
    tail = f'<mergeCells count="{len(merges)}">{merged}</mergeCells>' if merges else ""
    return f'<?xml version="1.0" encoding="UTF-8"?><worksheet {_NS}><sheetData>{"".join(lines)}</sheetData>{tail}</worksheet>'


def workbook(
    sheets: list[tuple[str, list[list[XCell]]]],
    *,
    merges: dict[str, tuple[str, ...]] | None = None,
    hidden: tuple[str, ...] = (),
    extra: dict[str, bytes] | None = None,
) -> bytes:
    """A small XLSX workbook, byte for byte the same on each call: sheets by name with their rows, merged ranges per
    sheet, hidden sheets and extra members (a macro). Style 1 is a date (``dd.mm.yyyy``)."""
    import io
    import zipfile

    shared: list[str] = []
    parts: dict[str, str | bytes] = {}
    entries, relations = [], []
    for number, (name, rows) in enumerate(sheets, start=1):
        parts[f"xl/worksheets/sheet{number}.xml"] = sheet_xml(rows, (merges or {}).get(name, ()), shared)
        state = ' state="hidden"' if name in hidden else ""
        entries.append(f'<sheet name="{_escape(name)}" sheetId="{number}"{state} r:id="rId{number}"/>')
        relations.append(f'<Relationship Id="rId{number}" Type="{_REL}/worksheet" Target="worksheets/sheet{number}.xml"/>')
    count = len(sheets)
    relations.append(f'<Relationship Id="rId{count + 1}" Type="{_REL}/sharedStrings" Target="sharedStrings.xml"/>')
    relations.append(f'<Relationship Id="rId{count + 2}" Type="{_REL}/styles" Target="styles.xml"/>')
    strings = "".join(f"<si><t>{_escape(text)}</t></si>" for text in shared)
    head = '<?xml version="1.0" encoding="UTF-8"?>'
    parts.update({
        "[Content_Types].xml": f'{head}<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>',
        "_rels/.rels": f'{head}<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        f'<Relationship Id="rId1" Type="{_REL}/officeDocument" Target="xl/workbook.xml"/></Relationships>',
        "xl/workbook.xml": f'{head}<workbook {_NS} {_RNS}><sheets>{"".join(entries)}</sheets></workbook>',
        "xl/_rels/workbook.xml.rels": f'{head}<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/'
        f'relationships">{"".join(relations)}</Relationships>',
        "xl/sharedStrings.xml": f'{head}<sst {_NS} count="{len(shared)}">{strings}</sst>',
        "xl/styles.xml": f'{head}<styleSheet {_NS}><numFmts count="1"><numFmt numFmtId="164" formatCode="dd/mm/yyyy"/>'
        '</numFmts><cellXfs count="2"><xf numFmtId="0"/><xf numFmtId="164"/></cellXfs></styleSheet>',
        **(extra or {}),
    })
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zipped:
        for name in sorted(parts):
            info = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            content = parts[name]
            zipped.writestr(info, content.encode() if isinstance(content, str) else content)
    return buffer.getvalue()


def xlsx_kreise() -> bytes:
    """The workbook of the fixture ``xlsx_kreise.xlsx``: a sheet of notes, a hidden sheet, then twelve districts with
    keys stored as numbers, a head merged over two columns, a date as period, a formula, signs as text and a macro member
    that is never read."""
    import datetime

    notes = [["Erläuterungen"], ["Synthetische Tabelle, keine echten Werte."], ["Zeichen: . = geheim"]]
    hidden = [["Kreis", "Wert"], *[[99000 + i, i] for i in range(1, 13)]]
    rows: list[list[XCell]] = [
        ["Bevölkerung und Fläche der Kreise (synthetisch)"],
        [],
        ["Kreis", "Name", "Bevölkerung", None, "Fläche (km²)"],
        [None, None, "männlich", "weiblich", datetime.date(2023, 12, 31)],
    ]
    for i, name in enumerate(NAMES, start=1):
        male: XCell = 1000 * i + 1
        female: XCell = 1000 * i + 2
        area: XCell = 100 + i + 0.234
        if i == 3:
            male = "."
        if i == 5:
            female = ("=", f"C{4 + i}+1", 5003)
        if i == 7:
            area = "12,5"
        rows.append([99000 + i, f"{name}kreis", male, female, area])
    rows.append([])
    rows.append(["Quelle: synthetisch"])
    return workbook(
        [("Erläuterungen", notes), ("Alt", hidden), ("Kreise", rows)],
        merges={"Kreise": ("C3:D3",)},
        hidden=("Alt",),
        extra={"xl/vbaProject.bin": b"\x00" * 64},
    )
