"""The child process of one vector import: the worker core and nothing else (adr/0039 §5.3, adr/0013 §5.3; A4).

Started like the child of a pyramid build (``spawn``, a pipe) and speaking its messages: ``("progress", 0, 1, peak_mb)``
while a tool runs, then ``("done", info)`` or ``("failed", code)``. It knows no database and no object store: it reads
``job.json`` that `jobs` left in the work directory and writes the files of the import there
(:mod:`earthx.processing.vector_import`). The file, or each page of a feature service (A4b), is read through ``gateway``
on the host's turn, which it asks the supervisor for over the same pipe (:class:`~earthx.jobs.overview_child.PipePacer`).
"""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any

from earthx.jobs.child import guard
from earthx.jobs.overview_child import PipePacer
from earthx.logging import configure_logging
from earthx.processing.vector_import import ImportFailed, gateway_fetch, gateway_pages, run_import

__all__ = ["run_child"]

LOGGER = logging.getLogger(__name__)
#: The details of a failure that the log names field by field: where a tool failed (A4b, probe of 17.12.2026) and the
#: whole numbers of the pages (F14) and of what was dropped (F16); never a name or an address.
_LOGGED = ("step", "tool", "exit", "gdal", "cause", "pages", "read", "matched", "dup", "dropped")


def _run(workdir: Path, conn: Any) -> None:
    def beat(peak_mb: float) -> None:
        conn.send(("progress", 0, 1, peak_mb))

    try:
        pacer = PipePacer(conn)
        result = run_import(workdir, fetch=gateway_fetch(pacer), pages=gateway_pages(pacer), beat=beat)
    except ImportFailed as failed:
        said = dict(item.split(":", 1) for item in failed.detail if ":" in item)
        LOGGER.warning("display child failed",
                       extra={"code": failed.code, **{key: said[key] for key in _LOGGED if key in said}})
        conn.send(("failed", failed.code, list(failed.detail)))
    else:
        conn.send(("done", {"outcome": result["outcome"], "peak_mb": result["peak_mb"]}))
    conn.close()


def run_child(workdir: str, conn: Any) -> None:
    """The target of the child process: one import in ``workdir``.

    The child leads a process group of its own, which its tools join: the worker ends the group as a whole, so that a
    tool never runs on without its limits after the child was killed.
    """
    os.setpgrp()
    configure_logging()
    guard(conn, lambda: _run(Path(workdir), conn))
