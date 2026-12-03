"""Raster blocks in the display step (A14; docs/plans/anzeige/a14-raster-dateien.md §4.5, §5.3, §5.4).

A raster block is not checked by fetching tiles: the worker checks its values where it reads or copies the file (F4).
The step asks for the job after the probe and reads its verdict:

1. after the probes of a run, the raster jobs are asked for with the size the probe found (F13, Otto 03.12.2026); the
   worker claims them by that size, the smallest first and those without a size last, older runs before newer ones at
   equal size (the index of migration 049). The step asks in the same order (:func:`by_size`), which only the counts
   see: ``requested_at`` is the time of the run's transaction, the same for all its jobs;
2. a due raster block waits for its job (``unchecked convert_pending``: no attempt, no finding about the host); a failed
   job is its code, a failure of the run (time, memory, a resting host) is ``unchecked``, as for the vector imports.

The take of a passed job into its block, the ``HEAD`` that confirms a version or asks for a new one, and a new request
after a failure of the run come with the worker (A14a PR 2).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import TypeVar

from earthx.catalog.display_checks import DueBlock
from earthx.catalog.display_converts import ConvertRow
from earthx.catalog.display_imports import TRANSIENT_IMPORT
from earthx.discovery.display_check import BlockCheck, Verdict
from earthx.discovery.display_probe import RasterDraft

__all__ = ["PENDING", "SIZE_CLASSES", "by_size", "check_rasters", "raster_verdict", "size_class"]

#: Waiting for the worker is no attempt (abort rule 17 counts failures and notes only), and no failure of the host.
PENDING = Verdict("unchecked", "convert_pending")
#: The size classes of the run files (as ``a14-bestand``, §4.5): upper bound in bytes (10^6) and name.
SIZE_CLASSES = ((10**7, "a <10 MB"), (10**8, "b 10-100 MB"), (10**9, "c 100 MB-1 GB"), (2 * 10**9, "d 1-2 GB"),
                (None, "e >2 GB"))

T = TypeVar("T")


def size_class(size: int | None) -> str:
    """The size class of a file for the run files; ``unknown`` where the source named no size."""
    if size is None:
        return "unknown"
    return next(name for limit, name in SIZE_CLASSES if limit is None or size < limit)


def by_size(drafts: Sequence[tuple[T, RasterDraft]]) -> list[tuple[T, RasterDraft]]:
    """The raster jobs of a run in the order the worker takes them (F13): by size, the smallest first, without a size
    last; equal sizes keep the order of the queue."""
    return sorted(drafts, key=lambda pair: (pair[1].size is None, pair[1].size or 0))


def raster_verdict(block: DueBlock, row: ConvertRow | None) -> Verdict:
    """The verdict on a raster block from its job: waiting, failed with its code, or a failure of the run."""
    if row is None or row.version != block.address.version or row.status in ("queued", "running", "done", "expired"):
        # A passed job goes into its block with the worker (A14a PR 2); until then it waits as well.
        return PENDING
    if row.reason in TRANSIENT_IMPORT:
        return Verdict("unchecked", row.reason or "convert_failed")
    return Verdict("failed", row.reason or "convert_failed")


def check_rasters(blocks: Sequence[DueBlock], rows: Mapping[str, ConvertRow]) -> dict[str, BlockCheck]:
    """The checks of the due raster blocks."""
    return {block.dataset_id: BlockCheck(raster_verdict(block, rows.get(block.dataset_id))) for block in blocks}
