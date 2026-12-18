"""The reader of a statistics table by what its bytes are, not by what a portal calls them (A21b PR 2, plan §5.1).

A ZIP is read as XLSX, JSON (an object or an array) as JSON-stat, a file that starts with a PX keyword and has a block ``DATA=`` as PX,
anything else as CSV (which refuses a page or a PDF as ``not_a_table``). XLS, ODS and SDMX rest (F7):
an XLS (a compound file) is ``not_a_table``, an ODS ``xlsx_invalid``. Pure functions on bytes (B9).
"""

from __future__ import annotations

from earthx.processing.table_csv import read_csv
from earthx.processing.table_jsonstat import read_jsonstat
from earthx.processing.table_layout import DEFAULT_LIMITS, Table, TableLimits
from earthx.processing.table_px import is_px, read_px
from earthx.processing.table_xlsx import read_xlsx
from earthx.processing.vector_import import ImportFailed

__all__ = ["format_of", "read_table"]


def format_of(data: bytes) -> str:
    """``xlsx``, ``jsonstat``, ``px`` or ``csv`` (see the module text)."""
    head = data[:4096].lstrip(b"\xef\xbb\xbf \t\r\n")
    if head.startswith(b"PK\x03\x04"):
        return "xlsx"
    if head.startswith((b"{", b"[")):
        return "jsonstat"
    return "px" if is_px(data) else "csv"


def read_table(
    data: bytes,
    *,
    country: str,
    title: str | None = None,
    limits: TableLimits = DEFAULT_LIMITS,
    destatis_signs: bool | None = None,
) -> Table:
    """The table of a file in any of the formats read (arguments as for :func:`~earthx.processing.table_csv.read_csv`;
    ``destatis_signs`` only counts for CSV and XLSX)."""
    if data.startswith(b"\xd0\xcf\x11\xe0"):
        raise ImportFailed("not_a_table")
    kind = format_of(data)
    if kind == "xlsx":
        return read_xlsx(data, country=country, title=title, limits=limits, destatis_signs=destatis_signs)
    if kind == "jsonstat":
        return read_jsonstat(data, country=country, title=title, limits=limits)
    if kind == "px":
        return read_px(data, country=country, title=title, limits=limits)
    return read_csv(data, country=country, title=title, limits=limits, destatis_signs=destatis_signs)
