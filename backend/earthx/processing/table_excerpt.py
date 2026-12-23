"""The excerpt of an example file for the export ``a28-export`` (A28; plan docs/plans/anzeige/a28-leserezepte.md §7.2,
§7.3): enough of the file to write its recipe, no more.

* The preamble and the foot only as a number of rows, never their text (they name titles, sources and addresses).
* The head whole, then the first :data:`FIRST_ROWS` and the last :data:`LAST_ROWS` rows of the body, each with its
  row number in the file (from 1), as :func:`~earthx.processing.table_print.grid_parts` finds the parts.
* The first :data:`FIRST_COLUMNS` and the last :data:`LAST_COLUMNS` columns, ``…`` between; a column number above.
* Each cell at most :data:`MAX_CELL` characters, masked: addresses ``[Link]``, mail addresses ``[Mail]``, runs of 16 or
  more hex characters, UUIDs and the table codes of the offices (``12411-0015``, ``12411-01-03-4``, ``px-x-…``)
  ``[Code]``; a host with a path also ``[Link]``; control characters a blank.
* Of a workbook only the sheet of the group, with its number and the number of sheets; PX and JSON-stat have none.

Public cell values (areas, numbers) are in it, as Otto asked; nothing else. The child of the export
(:mod:`earthx.jobs.table_excerpt_child`) fetches the file through ``gateway`` and calls :func:`run_excerpt_file`.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Sequence
from pathlib import Path

from earthx.processing.table_layout import DEFAULT_LIMITS, Row, TableLimits
from earthx.processing.table_print import file_grid, grid_parts

__all__ = ["FIRST_COLUMNS", "FIRST_ROWS", "JOB_NAME", "LAST_COLUMNS", "LAST_ROWS", "MAX_CELL", "SOURCE_NAME",
           "excerpt_lines", "mask_cell", "mask_text", "run_excerpt_file", "sheet_label"]

JOB_NAME = "job.json"
SOURCE_NAME = "source.bin"
FIRST_ROWS = 6
LAST_ROWS = 3
FIRST_COLUMNS = 12
LAST_COLUMNS = 2
MAX_CELL = 32
_MASKS = (
    (re.compile(r"(?:https?|ftp)://\S*|\bwww\.\S*", re.IGNORECASE), "[Link]"),
    (re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"), "[Mail]"),
    (re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.IGNORECASE), "[Code]"),
    (re.compile(r"\b[0-9a-f]{16,}\b", re.IGNORECASE), "[Code]"),
    (re.compile(r"\b\d{5}-\d{4}\b|\b\d{5}(?:-\d{1,2}){2,3}\b|\bpx-x-[\w-]+", re.IGNORECASE), "[Code]"),
    (re.compile(r"\b(?:[a-z0-9-]+\.)+[a-z]{2,}/\S*", re.IGNORECASE), "[Link]"),
    (re.compile(r"[\x00-\x1f\x7f-\x9f]"), " "),
)


def mask_text(text: str) -> str:
    """``text`` with addresses, mail addresses and codes masked (see the module text)."""
    for pattern, mask in _MASKS:
        text = pattern.sub(mask, text)
    return text


def mask_cell(value: object) -> str:
    """A cell for the excerpt: one line, masked, at most :data:`MAX_CELL` characters."""
    text = mask_text(" ".join(str(value).split()).replace("|", "/"))
    return text if len(text) <= MAX_CELL else text[: MAX_CELL - 1] + "…"


def _columns(width: int) -> list[int | None]:
    """The columns shown: the first and the last ones, ``None`` for the gap."""
    if width <= FIRST_COLUMNS + LAST_COLUMNS:
        return list(range(width))
    return [*range(FIRST_COLUMNS), None, *range(width - LAST_COLUMNS, width)]


def _line(label: str, row: Row, columns: Sequence[int | None]) -> str:
    cells = ["…" if c is None else (mask_cell(row[c]) if c < len(row) else "") for c in columns]
    return f"{label} | " + " | ".join(cells)


def sheet_label(layout_print: str) -> str | None:
    """The name of the sheet a print of a workbook names (its second line ``sheet <name>``), else ``None``."""
    lines = layout_print.splitlines()
    return lines[1][6:] if len(lines) > 1 and lines[1].startswith("sheet ") else None


def excerpt_lines(data: bytes, *, sheet: int = 0, label: str | None = None,
                  limits: TableLimits = DEFAULT_LIMITS) -> list[str]:
    """The excerpt of ``data`` as lines of text (see the module text): of a workbook the sheet whose name ``label``
    gives (as the print has it), else the ``sheet`` counted from 1."""
    found = file_grid(data, sheet=sheet, sheet_label=label, limits=limits)
    if found is None:
        return ["PX oder JSON-stat: kein Auszug, der Abdruck ist nur die erste Zeile"]
    grid = found.grid
    lines = [f"Blatt {found.sheet} von {found.sheets}"] if found.fmt == "xlsx" else []
    parts = grid_parts(grid, frame=found.frame)
    if parts.start is None:
        return [*lines, f"{len(grid)} Zeilen, keine mit einem Wert"]
    shown = grid[parts.head: parts.end]
    width = max((len(row) for row in shown), default=0)
    columns = _columns(width)
    lines.append(f"Vorspann: {parts.head} Zeilen; Rumpf: {parts.end - parts.start} Zeilen; "
                 f"Fuss: {len(grid) - parts.end} Zeilen; {width} Spalten")
    lines.append("Spalte | " + " | ".join("…" if c is None else str(c) for c in columns))
    lines += [_line(f"K{i + 1}", grid[i], columns) for i in range(parts.head, parts.start)]
    body = range(parts.start, parts.end)
    picked = list(body) if len(body) <= FIRST_ROWS + LAST_ROWS else [*body[:FIRST_ROWS], -1, *body[-LAST_ROWS:]]
    lines += ["…" if i < 0 else _line(f"Z{i + 1}", grid[i], columns) for i in picked]
    return lines


def run_excerpt_file(workdir: Path, *, fetch: Callable[[str, Path, int], tuple[int, str | None]]) -> dict[str, object]:
    """The excerpt of the file ``job.json`` names (``source``, ``max_bytes``, ``sheet``, ``sheet_label``), fetched into the work
    directory and deleted again: ``lines`` and the ``bytes`` fetched. :class:`ImportFailed` where the fetch or the
    file fails."""
    job = json.loads((workdir / JOB_NAME).read_text(encoding="utf-8"))
    target = workdir / SOURCE_NAME
    try:
        size, _ = fetch(job["source"], target, int(job["max_bytes"]))
        data = target.read_bytes()
    finally:
        target.unlink(missing_ok=True)
    return {"lines": excerpt_lines(data, sheet=int(job.get("sheet") or 0), label=job.get("sheet_label")),
            "bytes": size}
