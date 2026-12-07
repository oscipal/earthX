"""Targets of the child of a raster copy for spawned processes (:mod:`earthx.jobs.raster_child`; A14)."""

from __future__ import annotations

import sys
from typing import Any


def probe_modules(conn: Any) -> None:
    """What the child has loaded after it imported what `jobs` makes it import; `boto3` hidden as in the image."""
    import multiprocessing

    sys.modules["boto3"] = None  # type: ignore[assignment]
    import earthx.jobs.raster_child  # noqa: F401

    loaded = sorted(name for name, module in sys.modules.items() if module is not None)
    conn.send((multiprocessing.get_start_method(), loaded))
    conn.close()
