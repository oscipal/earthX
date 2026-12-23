"""The child process of one example file of the export ``a28-export`` (A28, plan §7.1): the excerpt and nothing else.

Started like the child of the trial ``a21-probe`` (:mod:`earthx.jobs.table_trial_child`) and speaking its messages:
``("done", info)`` or ``("failed", code, detail)``. It knows no database and no object store (B9): it reads ``job.json``
that the export left in the work directory, fetches the file through ``gateway`` on the host's turn
(:class:`~earthx.jobs.overview_child.PipePacer`), with its ``robots.txt`` and a ``Crawl-delay`` up to 30 s, and makes
its excerpt (:func:`~earthx.processing.table_excerpt.run_excerpt_file`).
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from earthx.jobs.child import guard
from earthx.jobs.overview_child import PipePacer
from earthx.logging import configure_logging
from earthx.processing.table_excerpt import run_excerpt_file
from earthx.processing.table_trial import TABLE_CRAWL_DELAY_S
from earthx.processing.vector_import import ImportFailed, gateway_fetch

__all__ = ["run_child"]


def _run(workdir: Path, conn: Any) -> None:
    try:
        result = run_excerpt_file(workdir, fetch=gateway_fetch(PipePacer(conn), max_crawl_delay=TABLE_CRAWL_DELAY_S))
    except ImportFailed as failed:
        conn.send(("failed", failed.code, list(failed.detail)))
    else:
        conn.send(("done", result))
    conn.close()


def run_child(workdir: str, conn: Any) -> None:
    """The target of the child process: one file in ``workdir``, in a process group of its own."""
    os.setpgrp()
    configure_logging()
    guard(conn, lambda: _run(Path(workdir), conn))
