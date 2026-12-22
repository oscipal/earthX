"""Raster blocks in the display step (A14; docs/plans/anzeige/a14-raster-dateien.md §4.4, §4.5, §5.3, §5.4).

A raster block is not checked by fetching tiles: the worker checks its values where it reads or copies the file (F4),
and the step does what needs the source and the entry, as for a vector block (:mod:`earthx.discovery.display_vector`):

1. after the probes of a run, the raster jobs are asked for with the size the probe found (F13, Otto 03.12.2026); the
   worker claims them by that size, the smallest first and those without a size last, older runs before newer ones at
   equal size (the index of migration 049). The step asks in the same order (:func:`by_size`), which only the counts
   see: ``requested_at`` is the time of the run's transaction, the same for all its jobs;
2. a due block gets one ``HEAD`` of its file (:func:`~earthx.discovery.display_probe.head_raster_file`; the whole probe
   where it has no job to take the way from): the same version as the job, done, is a confirmation (the worker extends
   a copy, adr/0032 §5.3); a copy that expired, or a failure of the run past ``retry_days`` is a new request with the
   way and format of the block's last job; a new version is probed whole (16 KB), as it may have another way and
   format, and asked for as that. The block keeps its old version until the new job passed. A job that waits or runs for the block's version needs no ``HEAD``: the block waits (``unchecked
   convert_pending``: no attempt, no finding about the host);
3. the verdict from the job: failed (its code: an abort rule; a failure of the run is ``unchecked``), or passed and
   lying where the entry lies (:data:`~earthx.discovery.display_vector.MIN_SHARE_INSIDE` of the extent of the data
   inside the entry's, "richtige Lage"). A passed job is taken into the block (version, files of a copy, extent, zoom
   levels, the values of its display) after the guard of the run, and only where it is not guarded
   (:func:`take_passed`).

The deeper sample takes the job's own deeper verdict (``deep_outcome``, ``deep_reason``): there is nothing deeper to ask
the source for (§5.4, as A4 §6).
"""

from __future__ import annotations

import asyncio
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from contextlib import nullcontext
from datetime import datetime
from typing import TypeVar

import psycopg

from earthx.catalog.display import DisplayRules
from earthx.catalog.display_checks import DueBlock
from earthx.catalog.display_converts import (
    REFUSED,
    TAKEN,
    ConvertRow,
    note_newer,
    request_convert,
    take_convert_outcome,
)
from earthx.catalog.display_imports import TRANSIENT_IMPORT
from earthx.discovery.display_addresses import Hold
from earthx.discovery.display_check import BlockCheck, Verdict
from earthx.discovery.display_fetch import Fetch, Unanswered
from earthx.discovery.display_probe import Draft, Note, RasterDraft, head_raster_file
from earthx.discovery.display_vector import MIN_SHARE_INSIDE, UNANSWERED, share_inside

__all__ = [
    "PENDING",
    "SIZE_CLASSES",
    "by_size",
    "check_rasters",
    "count_visible_heads",
    "head_rasters",
    "needs_head",
    "raster_verdict",
    "size_class",
    "take_passed",
]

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


def needs_head(block: DueBlock, row: ConvertRow | None) -> bool:
    """Whether the step asks the file again: not while a job of the block's version waits or runs."""
    return not (row is not None and row.status in ("queued", "running") and row.version == block.address.version)


def count_visible_heads(
    blocks: Sequence[DueBlock], rows: Mapping[str, ConvertRow], heads: Mapping[str, Draft | Note],
) -> Counter[tuple[str, str]]:
    """The ``HEAD`` of the visible blocks read in place (QS-6, F-A14b-3): ``head_visible`` for each one the run asked,
    ``head_left`` for each one it was due to ask and the budget of the run left to the next run (``all``: no way of its own).
    A block that waits for its job (no ``HEAD`` due) counts for neither."""
    counted: Counter[tuple[str, str]] = Counter()
    for block in blocks:
        row = rows.get(block.dataset_id)
        if block.state != "display_visible" or row is None or row.mode != "direct" or not needs_head(block, row):
            continue
        counted[("all", "head_visible" if block.dataset_id in heads else "head_left")] += 1
    return counted


def raster_verdict(block: DueBlock, found: Draft | Note, row: ConvertRow | None) -> tuple[Verdict, str]:
    """The verdict on a raster block and what the step does with the job: ``request`` (a new version, an expired copy, a
    failure of the run to try again), ``confirm`` (the same version done: its copy is extended), ``take`` (confirm, and
    after the guard the passed job goes into the block), ``none``."""
    if isinstance(found, Note):
        if found.reason in UNANSWERED:
            return Verdict("unchecked", found.reason), "none"
        return Verdict("failed", found.reason), "none"
    version = found.address.version
    if row is None or row.version != version or row.status == "expired":
        return PENDING, "request"
    if row.status in ("queued", "running"):
        return PENDING, "none"
    if row.status == "failed":
        if row.reason in TRANSIENT_IMPORT:
            # A failure of our run (time, memory, a host that rested): no finding about the file; asked again later.
            return Verdict("unchecked", row.reason or "convert_failed"), "request"
        return Verdict("failed", row.reason or "convert_failed"), "none"
    if row.outcome != "passed" or row.bounds is None:
        # A failed check of the values: nothing was uploaded, so there is no copy to extend.
        return Verdict("failed", row.check_reason or "convert_failed"), "none"
    if block.bounds is None:
        if block.address.bounds is None:
            # The block learns the extent of its data first; the next run checks it against the entry's regions (F11).
            return Verdict("unchecked", "extent_pending"), "take"
        return Verdict("noted", "no_extent"), "none"
    share = share_inside(row.bounds, block.bounds)
    if share < MIN_SHARE_INSIDE:
        return Verdict("failed", "outside_extent"), "confirm"
    return Verdict("passed", "ok", round(share - MIN_SHARE_INSIDE, 4)), "take"


async def head_rasters(
    blocks: Sequence[DueBlock], rows: Mapping[str, ConvertRow], fetch: Fetch, *, rules: DisplayRules, deadline: float,
    clock: Callable[[], float], crawl_delay: Callable[[str], float], max_crawl_delay: float, parallel: int,
    hold: Hold | None = None,
) -> dict[str, Draft | Note]:
    """The ``HEAD`` of each block's file (:func:`~earthx.discovery.display_probe.head_raster_file`), the way and format
    of the block's last job in the answer where the version is that of the job; a block without a job, and a new version,
    get the whole probe. A host that asks for a long Crawl-delay is a note (A3 F11)."""
    found: dict[str, Draft | Note] = {}
    limit = asyncio.Semaphore(parallel)

    async def one(block: DueBlock) -> None:
        async with hold(block.host) if hold is not None else nullcontext(), limit:
            if clock() >= deadline:
                return
            row = rows.get(block.dataset_id)
            last = None if row is None else RasterDraft(row.mode, row.format, None)
            try:
                answer = await head_raster_file({"href": block.address.endpoint}, fetch, rules=rules, last=last,
                                                last_version=None if row is None else row.version)
            except Unanswered as error:
                answer = Note(error.reason)
            except Exception:  # one broken answer must not end the run; only a code is kept
                answer = Note("probe_error")
            if isinstance(answer, Draft) and crawl_delay(block.host) > max_crawl_delay:
                answer = Note("crawl_delay")
            found[block.dataset_id] = answer

    await asyncio.gather(*(one(block) for block in blocks))
    return found


def check_rasters(
    conn: psycopg.Connection, blocks: Sequence[DueBlock], found: Mapping[str, Draft | Note],
    rows: Mapping[str, ConvertRow], *, retry_days: int,
) -> tuple[dict[str, BlockCheck], dict[str, ConvertRow], Counter[tuple[str, str]]]:
    """The checks of the raster blocks, the passed jobs to take after the guard, and what was asked of the worker
    (counted by way and answer). A block without a ``HEAD`` waits for its job, or for the next run (the budget ran
    out)."""
    checks: dict[str, BlockCheck] = {}
    takes: dict[str, ConvertRow] = {}
    actions: Counter[tuple[str, str]] = Counter()
    for block in blocks:
        row = rows.get(block.dataset_id)
        answer = found.get(block.dataset_id)
        if answer is None:
            if not needs_head(block, row):
                checks[block.dataset_id] = BlockCheck(PENDING)
            continue
        verdict, action = raster_verdict(block, answer, row)
        deep = None
        if verdict.outcome == "passed" and row is not None and row.deep_outcome is not None:
            deep = Verdict(row.deep_outcome, row.deep_reason or "ok")
        if action == "none":
            checks[block.dataset_id] = BlockCheck(verdict)
            continue
        if action == "request" and isinstance(answer, Draft):
            # The probe of a new version found its own way; the same version keeps that of the last job (§5.4).
            way = answer.raster or (RasterDraft(row.mode, row.format, None) if row is not None else None)
            version = answer.address.version
        else:
            way = RasterDraft(row.mode, row.format, None) if row is not None else None
            version = row.version if row is not None else ""
        if way is None:
            # No job and no way: nothing to ask for (a probe that gave no way is a bug, not a finding).
            checks[block.dataset_id] = BlockCheck(Verdict("unchecked", "probe_error"))
            continue
        asked = request_convert(conn, block.dataset_id, profile=block.profile, version=version,
                                source=block.address.endpoint, host=block.host, mode=way.mode, format_=way.format,
                                size=way.size, retry_days=retry_days)
        actions[(way.mode, asked)] += 1
        if (asked == "kept" and action == "request" and row is not None and version != row.version
                and note_newer(conn, block.dataset_id, version)):
            # A new version within the week of the last job: the job waits, the block of a file read in place does not
            # show the old version meanwhile (F-A14b-3).
            actions[(row.mode, "held_newer")] += 1
        if action == "take" and asked == "confirmed" and row is not None:
            takes[block.dataset_id] = row
        elif action == "take":
            verdict, deep = PENDING, None  # the job moved on meanwhile (expired or replaced): it is asked for again
        checks[block.dataset_id] = BlockCheck(verdict, deep)
    return checks, takes, actions


def take_passed(
    conn: psycopg.Connection, takes: Mapping[str, ConvertRow], now: datetime,
    costs: dict[tuple[str, str], list[tuple[float | None, float | None]]] | None = None,
) -> Counter[tuple[str, str]]:
    """After the guard: take each passed job whose result is not guarded into its block; the number by way and answer
    (``taken``, or ``refused`` where the table of the values refused what the job brought). A guarded pass changes
    nothing, not even the version of a visible block (adr/0039 §8.4 rule 2).

    ``costs`` gets the seconds and MB of each job taken in a version whose values the block did not hold yet, by profile
    and way (F7 of A14a, Otto 05.12.2026): a job is counted once, at its first take, not at every check after. The
    values, not the version of the block: the probe writes a new version into the block before its job is done."""
    taken: Counter[tuple[str, str]] = Counter()
    if not takes:
        return taken
    held = dict(
        conn.execute(
            "SELECT dataset_id, version FROM public.earthx_display_raster WHERE dataset_id = ANY(%s)",
            (list(takes),),
        ).fetchall()
    )
    open_ = {
        row[0]
        for row in conn.execute(
            "SELECT dataset_id FROM public.earthx_display_check WHERE dataset_id = ANY(%s) AND art = 'raster'"
            " AND NOT guarded",
            (list(takes),),
        ).fetchall()
    }
    for dataset_id, row in takes.items():
        if dataset_id in open_ and (outcome := take_convert_outcome(conn, dataset_id, row, now)) in (TAKEN, REFUSED):
            taken[(row.mode, outcome)] += 1
            if costs is not None and outcome == TAKEN and held.get(dataset_id) != row.version:
                costs.setdefault((row.profile, row.mode), []).append((row.seconds, row.peak_mb))
    return taken
