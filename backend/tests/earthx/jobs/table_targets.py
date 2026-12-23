"""Stand-ins for the child of a table import (A21c; :mod:`earthx.jobs.table_child`).

They take ``(workdir, conn)`` like the real child and speak its messages. The ``job.json`` and the ``sets.json`` they
were given are copied next to the work directory, so that a test can read what the thread asked for. They import
almost nothing, so a child that runs one stays light.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

VALUES = b"\x1f\x8b values of a table"
RESULT = {
    "outcome": "passed", "check_reason": "ok", "peak_mb": 11.0, "format": "csv", "source_bytes": 321, "regions": 4,
    "measures": 2, "periods": 3, "repeats": "breakdown", "boundary_set": "de-municipality", "boundary_stand": "2099-12-31",
    "matched": 4, "rows_other_level": 1, "rows_resting": 2, "bounds": [9.0, 53.0, 10.0, 54.0], "read_seconds": 0.1,
}


def _turn(conn: Any) -> None:
    conn.send(("pace", "stat.example.org"))
    assert conn.recv() == ("go",)
    conn.send(("account", "stat.example.org", 1, False, None))


def _seen(workdir: str) -> dict:
    root = Path(workdir)
    shutil.copy(root / "job.json", root.parent / "job-seen.json")
    job = json.loads((root / "job.json").read_text())
    shutil.copy(job["sets"], root.parent / "sets-seen.json")
    return job


def _finish(workdir: str, conn: Any, result: dict, *, values: bool) -> None:
    _seen(workdir)
    _turn(conn)
    root = Path(workdir)
    if values:
        (root / "values.json.gz").write_bytes(VALUES)
    (root / "result.json").write_text(json.dumps(result))
    conn.send(("done", {"outcome": result["outcome"], "peak_mb": 20.0}))
    conn.close()


def succeed(workdir: str, conn: Any) -> None:
    _finish(workdir, conn, RESULT, values=True)


def check_fails(workdir: str, conn: Any) -> None:
    _finish(workdir, conn, {**RESULT, "outcome": "failed", "check_reason": "values_constant", "boundary_set": None,
                            "boundary_stand": None, "bounds": None, "repeats": "", "rows_resting": 0}, values=False)


def unmatched_without_print(workdir: str, conn: Any) -> None:
    """A refusal for its layout as a worker before migration 066 left it: no print (A28)."""
    _finish(workdir, conn, {**RESULT, "outcome": "failed", "check_reason": "keys_unmatched", "boundary_set": None,
                            "boundary_stand": None, "bounds": None, "repeats": "", "rows_resting": 0}, values=False)


def bad_result(workdir: str, conn: Any) -> None:
    """A passed check without a set: the table refuses it."""
    _finish(workdir, conn, {**RESULT, "boundary_set": None, "boundary_stand": None}, values=True)


def no_values(workdir: str, conn: Any) -> None:
    """A passed check whose file is missing: the upload cannot read it."""
    _finish(workdir, conn, RESULT, values=False)


def unreadable(workdir: str, conn: Any) -> None:
    _seen(workdir)
    _turn(conn)
    conn.send(("failed", "not_a_table", ["ctype:text/html", "html"]))
    conn.close()


#: A layout print as the core writes it (A28), synthetic.
PRINT = "v1 DE csv-semicolon\nhead gemeinde | einwohner\nbody t n"


def layout_refused(workdir: str, conn: Any) -> None:
    """The reader refused the file for its layout: the core left its print beside the code."""
    _seen(workdir)
    _turn(conn)
    (Path(workdir) / "layout-print.txt").write_text(PRINT, encoding="utf-8")
    conn.send(("failed", "no_region_key", []))
    conn.close()


def layout_unmatched(workdir: str, conn: Any) -> None:
    """The match refused the table for its layout: the print is in the result."""
    _finish(workdir, conn, {**RESULT, "outcome": "failed", "check_reason": "keys_unmatched", "boundary_set": None,
                            "boundary_stand": None, "bounds": None, "repeats": "", "rows_resting": 0,
                            "layout_print": PRINT}, values=False)


def print_too_long(workdir: str, conn: Any) -> None:
    """A print longer than the table holds: the code is stored, the print is not."""
    _seen(workdir)
    _turn(conn)
    (Path(workdir) / "layout-print.txt").write_text("x" * 4097, encoding="utf-8")
    conn.send(("failed", "layout_unknown", ["cause:no-values"]))
    conn.close()


def waits(workdir: str, conn: Any) -> None:
    """Asks for the turn of its host and waits for an answer the supervisor does not give."""
    import time

    conn.send(("pace", "stat.example.org"))
    conn.recv()
    time.sleep(60)
