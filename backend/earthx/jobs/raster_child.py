"""The child process of one raster copy or direct read: the worker core and nothing else (A14; adr/0013 §5.3).

Started like the child of a vector import (``spawn``, a pipe) and speaking its messages: ``("progress", 0, 1, peak_mb)``
while the check reads tiles, then ``("done", info)`` or ``("failed", code, detail)``. It knows no database and no object
store: it reads ``job.json`` that `jobs` left in the work directory and writes the files of the run there
(:mod:`earthx.processing.raster_convert`). The file is read through ``gateway`` on the host's turn, which it asks the
supervisor for over the same pipe (:class:`~earthx.jobs.overview_child.PipePacer`): downloaded for a copy, read in place for
a direct block. GDAL's block cache is the limit of the core (``RasterLimits.gdal_cache_mb``, 512 MB), set around its reads.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from earthx.jobs.child import guard
from earthx.jobs.overview_child import PipePacer
from earthx.logging import configure_logging
from earthx.processing.raster_convert import RasterFailed, gateway_fetch, gateway_open, run_convert

__all__ = ["run_child"]


def _run(workdir: Path, conn: Any) -> None:
    def beat(peak_mb: float) -> None:
        conn.send(("progress", 0, 1, peak_mb))

    try:
        result = run_convert(
            workdir, fetch=gateway_fetch(PipePacer(conn)), open_remote=gateway_open(PipePacer(conn)), beat=beat
        )
    except RasterFailed as failed:
        conn.send(("failed", failed.code, list(failed.detail)))
    else:
        conn.send(("done", {"outcome": result["outcome"], "peak_mb": result["peak_mb"]}))
    conn.close()


def run_child(workdir: str, conn: Any) -> None:
    """The target of the child process: one run in ``workdir``.

    The child leads a process group of its own: the worker ends the group as a whole, so that nothing the child started
    runs on without its limits after the child was killed.
    """
    os.setpgrp()
    configure_logging()
    guard(conn, lambda: _run(Path(workdir), conn))
