"""The child process of one table import: the core of A21c PR 2 and nothing else (plan §8.3; B9).

Started like the child of a vector import (``spawn``, a pipe, :meth:`~earthx.jobs.display_import.DisplayImporter.child`)
and speaking its messages: ``("done", info)`` or ``("failed", code, detail)``. It knows no database and no object
store: it reads ``job.json`` and the file of boundary keys that :mod:`earthx.jobs.table_import` left in the work
directory, fetches the table through ``gateway`` on the host's turn (:class:`~earthx.jobs.overview_child.PipePacer`),
waiting out a Crawl-delay up to :data:`~earthx.processing.table_trial.TABLE_CRAWL_DELAY_S`, and writes ``result.json``
and, for a passed check, ``values.json.gz`` (:func:`~earthx.processing.table_import.run_table_import`). ``info`` holds the
outcome and the peak of its memory (``VmHWM``), never an address, a key or a name.
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any

from earthx.jobs.child import guard, high_water_mb
from earthx.jobs.overview_child import PipePacer
from earthx.logging import configure_logging
from earthx.processing.table_import import JOB_NAME, run_table_import
from earthx.processing.table_trial import TABLE_CRAWL_DELAY_S
from earthx.processing.vector_import import ImportFailed, gateway_fetch

__all__ = ["run_child"]

LOGGER = logging.getLogger(__name__)


def _run(workdir: Path, conn: Any) -> None:
    try:
        seed = str(json.loads((workdir / JOB_NAME).read_text(encoding="utf-8")).get("version", ""))
        result = run_table_import(
            workdir, fetch=gateway_fetch(PipePacer(conn), max_crawl_delay=TABLE_CRAWL_DELAY_S), seed=seed
        )
    except ImportFailed as failed:
        LOGGER.warning("table child failed", extra={"code": failed.code})
        conn.send(("failed", failed.code, list(failed.detail)))
    else:
        conn.send(("done", {"outcome": result["outcome"], "peak_mb": max(result["peak_mb"], round(high_water_mb(), 1))}))
    conn.close()


def run_child(workdir: str, conn: Any) -> None:
    """The target of the child process: one table in ``workdir``, in a process group of its own."""
    os.setpgrp()
    configure_logging()
    guard(conn, lambda: _run(Path(workdir), conn))
