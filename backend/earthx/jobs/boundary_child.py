"""The child process of one boundary file: the worker core and nothing else (A21a; B9).

Like the child of a vector import (:mod:`earthx.jobs.display_child`): it reads ``job.json`` that the build left in the
work directory, fetches the file through ``gateway`` on the host's turn, which it asks the build for over the pipe, and
writes the files of :mod:`earthx.processing.boundary_import` there. It knows no database and no object store.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from earthx.jobs.child import guard
from earthx.jobs.overview_child import PipePacer
from earthx.logging import configure_logging
from earthx.processing.boundary_import import run_boundary_import
from earthx.processing.vector_import import ImportFailed, gateway_fetch

__all__ = ["run_child"]


def _run(workdir: Path, conn: Any) -> None:
    def beat(peak_mb: float) -> None:
        conn.send(("progress", 0, 1, peak_mb))

    try:
        result = run_boundary_import(workdir, fetch=gateway_fetch(PipePacer(conn)), beat=beat)
    except ImportFailed as failed:
        conn.send(("failed", failed.code, list(failed.detail)))
    else:
        conn.send(("done", {"peak_mb": result["peak_mb"]}))
    conn.close()


def run_child(workdir: str, conn: Any) -> None:
    """The target of the child process: one boundary file in ``workdir``, in a process group of its own."""
    os.setpgrp()
    configure_logging()
    guard(conn, lambda: _run(Path(workdir), conn))
