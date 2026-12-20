"""The child process of one table of the trial ``a21-probe`` (A21c, plan §17.2): the readers of A21b and nothing else.

Started like the child of a vector import (``spawn``, a pipe, :meth:`~earthx.jobs.display_import.DisplayImporter.child`)
and speaking its messages: ``("done", info)`` or ``("failed", code, detail)``. It knows no database and no object
store: it reads ``job.json`` that the trial left in the work directory, fetches the table through ``gateway`` on the
host's turn (:class:`~earthx.jobs.overview_child.PipePacer`) and describes it
(:func:`~earthx.processing.table_trial.run_trial_file`). ``info`` holds counts and codes, its seconds and the peak of
its memory (``VmHWM``), never an address, a key or a name.
"""

from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Any

from earthx.jobs.child import guard, high_water_mb
from earthx.jobs.overview_child import PipePacer
from earthx.logging import configure_logging
from earthx.processing.table_trial import TABLE_CRAWL_DELAY_S, run_trial_file
from earthx.processing.vector_import import ImportFailed, gateway_fetch

__all__ = ["run_child"]


def _run(workdir: Path, conn: Any) -> None:
    started = time.monotonic()
    try:
        result = run_trial_file(workdir, fetch=gateway_fetch(PipePacer(conn), max_crawl_delay=TABLE_CRAWL_DELAY_S))
    except ImportFailed as failed:
        conn.send(("failed", failed.code, list(failed.detail)))
    else:
        result.update(seconds=round(time.monotonic() - started, 2), peak_mb=round(high_water_mb(), 1))
        conn.send(("done", result))
    conn.close()


def run_child(workdir: str, conn: Any) -> None:
    """The target of the child process: one table in ``workdir``, in a process group of its own."""
    os.setpgrp()
    configure_logging()
    guard(conn, lambda: _run(Path(workdir), conn))
