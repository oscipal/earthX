"""Table blocks in the display step (A21c PR 2; docs/plans/anzeige/a21-statistik-auf-der-karte.md §8.3, §8.4, §8.7).

A table block is not checked by fetching tiles: the worker reads the table, matches its keys and checks its values
(:mod:`earthx.jobs.table_import`), and the step does what needs the source, the entry and the built sets, as for a
raster block (:mod:`earthx.discovery.display_raster`):

1. after the probe of a run, the import of the table is asked for (``display_run``);
2. a due block gets one ``HEAD`` of its table (:func:`~earthx.discovery.display_probe.probe_table_file`, F32): the same
   version as the import, done, is a confirmation (the worker extends ``values.json.gz``, adr/0032 §5.3); a new version,
   a file that expired, or a failure of the run past ``retry_days`` is a new request. A table whose ``HEAD`` names no
   ``ETag``, ``Last-Modified`` or size, or a server without ``HEAD``, is versioned by its address and the month, so it is
   imported anew about every 30 days (F35). An import that waits or runs for the block's version needs no ``HEAD``: the
   block waits (``unchecked import_pending``, as a vector block: no attempt, no finding about the host);
3. the verdict from the import (§8.4): failed (its code, or the reason of its check: keys, values, sample), or passed
   with its boundary set and stand still built ("Grenzen", ``boundary_gone`` otherwise) and its matched areas meeting
   the extent the entry is checked against ("Lage", ``outside_extent``). A passed import is taken into the block after
   the guard of the run, and only where it is not guarded (:func:`take_passed`).

A block of an entry hidden as ``not_geodata`` is checked the same way (F41): a passed block is a geo signal for the next
classification and nothing more; it is stacked and shown only once its entry is ``published``.
"""

from __future__ import annotations

import asyncio
from collections import Counter
from collections.abc import Callable, Collection, Mapping, Sequence
from contextlib import nullcontext
from datetime import datetime

import psycopg

from earthx.catalog.display_checks import DueBlock
from earthx.catalog.display_imports import TRANSIENT_IMPORT
from earthx.catalog.display_profiles import DisplayProfile
from earthx.catalog.table_imports import (
    REFUSED,
    TAKEN,
    TableRow,
    confirm_table_import,
    request_table_import,
    take_table_import,
)
from earthx.discovery.display_addresses import Hold
from earthx.discovery.display_check import BlockCheck, Verdict
from earthx.discovery.display_fetch import Fetch, Unanswered
from earthx.discovery.display_probe import Draft, Note, probe_table_file
from earthx.discovery.display_vector import UNANSWERED, share_inside

__all__ = ["PENDING", "TABLE_MAX_CRAWL_DELAY_S", "TableTurns", "check_tables", "head_tables", "needs_head",
           "table_verdict", "take_passed"]

#: The longest Crawl-delay a table waits out, in the full run as in the check (F44, Otto 22.12.2026): the bound of the
#: gateway, a test holds the two together. A table is asked by one ``HEAD`` and one download; the 1 s of
#: ``max_crawl_delay`` is for the tiles of a map. Above it the table is put off and Otto decides on the host.
TABLE_MAX_CRAWL_DELAY_S = 30.0

class TableTurns:
    """The turn of each host for the tables of one step (F44): after a table of a host, the next waits out the host's
    Crawl-delay **before** it takes one of the parallel places, so that a host that asks for seconds holds no place the
    other hosts need. The gateway keeps spacing by ``robots.txt`` and ``hosts.yaml`` as ever, so no request goes sooner
    than they ask; this wait only moves where the waiting happens. A turn past ``deadline`` is not taken: the table is
    left for the next run and counted in :attr:`left`, no failure."""

    def __init__(self, clock: Callable[[], float], crawl_delay: Callable[[str], float]) -> None:
        self._clock = clock
        self._crawl_delay = crawl_delay
        self._next: dict[str, float] = {}
        self.left = 0

    async def turn(self, host: str, deadline: float) -> bool:
        """Wait for the turn of ``host``; ``False`` (and counted) where it would come only at or after ``deadline``."""
        ready = self._next.get(host, 0.0)
        if max(ready, self._clock()) >= deadline:
            self.left += 1
            return False
        if ready > self._clock():
            await asyncio.sleep(ready - self._clock())
        return True

    def asked(self, host: str) -> None:
        """A table of ``host`` was asked: the next waits its Crawl-delay from now."""
        self._next[host] = self._clock() + min(self._crawl_delay(host), TABLE_MAX_CRAWL_DELAY_S)

    def over(self, host: str) -> Note | None:
        """The note of a host whose robots.txt asks for more than :data:`TABLE_MAX_CRAWL_DELAY_S`, as the gateway read
        it with the first table: its next tables are put off without a request or a wait (Otto decides on the host)."""
        delay = self._crawl_delay(host)
        return Note("crawl_delay", (f"delay:{delay:g}",)) if delay > TABLE_MAX_CRAWL_DELAY_S else None


#: Waiting for the worker is no attempt (abort rule 17 counts failures and notes only), and no failure of the host.
PENDING = Verdict("unchecked", "import_pending")


def needs_head(block: DueBlock, row: TableRow | None) -> bool:
    """Whether the step asks the table again: not while an import of the block's version waits or runs."""
    return not (row is not None and row.status in ("queued", "running") and row.version == block.address.version)


def table_verdict(
    block: DueBlock, found: Draft | Note, row: TableRow | None, built: Collection[tuple[str, str]]
) -> tuple[Verdict, str]:
    """The verdict on a table block and what the step does with the import: ``request`` (a new version, a file that
    expired, a failure of the run to try again), ``confirm`` (the same version done: its file is extended), ``take``
    (confirm, and after the guard the passed import goes into the block), ``none``. ``built``: the boundary sets and
    stands built now."""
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
            return Verdict("unchecked", row.reason or "import_failed"), "request"
        return Verdict("failed", row.reason or "import_failed"), "none"
    if row.outcome != "passed" or row.bounds is None or row.boundary_set is None:
        # A failed check of keys or values: nothing was uploaded, so there is no file to extend.
        return Verdict("failed", row.check_reason or "import_failed"), "none"
    if (row.boundary_set, row.boundary_stand or "") not in built:
        # The set its keys hit is no longer built (a new stand, a failed build): the file stays until a new import.
        return Verdict("failed", "boundary_gone"), "confirm"
    if block.bounds is None:
        if block.address.bounds is None:
            # The block learns the extent of its areas first; the next run checks it against the entry's regions.
            return Verdict("unchecked", "extent_pending"), "take"
        return Verdict("noted", "no_extent"), "none"
    share = share_inside(row.bounds, block.bounds)
    if share <= 0:
        return Verdict("failed", "outside_extent"), "confirm"
    return Verdict("passed", "ok", round(share, 4)), "take"


async def head_tables(
    blocks: Sequence[DueBlock], profile: DisplayProfile, fetch: Fetch, *, deadline: float,
    clock: Callable[[], float], crawl_delay: Callable[[str], float], max_crawl_delay: float, parallel: int,
    hold: Hold | None = None, turns: TableTurns | None = None,
) -> dict[str, Draft | Note]:
    """The ``HEAD`` of each block's table (F32). A host that asks for a Crawl-delay above ``max_crawl_delay`` is a note
    (A3 F11); up to that the next table of a host waits its turn in ``turns`` outside the parallel places (F44). A block
    not asked before ``deadline`` has no answer and is due again in the next run."""
    found: dict[str, Draft | Note] = {}
    limit = asyncio.Semaphore(parallel)

    async def one(block: DueBlock) -> None:
        async with hold(block.host) if hold is not None else nullcontext():
            if turns is not None and (note := turns.over(block.host)) is not None:
                found[block.dataset_id] = note
                return
            if turns is not None and not await turns.turn(block.host, deadline):
                return
            async with limit:
                if clock() >= deadline:
                    return
                try:
                    answer = await probe_table_file({"href": block.address.endpoint}, profile, fetch)
                except Unanswered as error:
                    answer = Note(error.reason)
                except Exception:  # one broken answer must not end the run; only a code is kept
                    answer = Note("probe_error")
                if turns is not None:
                    turns.asked(block.host)
                delay = crawl_delay(block.host)
                if isinstance(answer, Draft) and delay > max_crawl_delay:
                    answer = Note("crawl_delay", (f"delay:{delay:g}",))
                found[block.dataset_id] = answer

    await asyncio.gather(*(one(block) for block in blocks))
    return found


def check_tables(
    conn: psycopg.Connection, blocks: Sequence[DueBlock], found: Mapping[str, Draft | Note],
    rows: Mapping[str, TableRow], *, built: Collection[tuple[str, str]], country: Callable[[str], str | None],
    retry_days: int,
) -> tuple[dict[str, BlockCheck], dict[str, TableRow], Counter[str]]:
    """The checks of the table blocks, the passed imports to take after the guard, and what was asked of the worker
    (counted by answer). A block without a ``HEAD`` waits for its import, or for the next run (the budget ran out).
    ``country`` names the country of a block's source; a block whose source has none is not asked for again."""
    checks: dict[str, BlockCheck] = {}
    takes: dict[str, TableRow] = {}
    actions: Counter[str] = Counter()
    for block in blocks:
        row = rows.get(block.dataset_id)
        answer = found.get(block.dataset_id)
        if answer is None:
            if not needs_head(block, row):
                checks[block.dataset_id] = BlockCheck(PENDING)
            continue
        verdict, action = table_verdict(block, answer, row, built)
        if action == "none":
            checks[block.dataset_id] = BlockCheck(verdict)
            continue
        if action == "request" and isinstance(answer, Draft):
            land = country(block.source_id)
            if land is None:
                checks[block.dataset_id] = BlockCheck(Verdict("noted", "no_country"))
                continue
            actions[request_table_import(conn, block.dataset_id, version=answer.address.version,
                                         source=block.address.endpoint, host=block.host, country=land,
                                         retry_days=retry_days)] += 1
        elif row is not None:
            asked = "confirmed" if confirm_table_import(conn, block.dataset_id, row.version) else "moved"
            actions[asked] += 1
            if action == "take" and asked == "confirmed":
                takes[block.dataset_id] = row
            elif action == "take":
                verdict = PENDING  # the import moved on meanwhile (expired or replaced): it is asked for again
        checks[block.dataset_id] = BlockCheck(verdict)
    return checks, takes, actions


def take_passed(conn: psycopg.Connection, takes: Mapping[str, TableRow], now: datetime) -> Counter[str]:
    """After the guard: take each passed import whose result is not guarded into its block; the number by answer
    (``taken``, or ``refused`` where the table of blocks refused it). A guarded pass changes nothing, not even the version
    of a visible block (adr/0039 §8.4 rule 2)."""
    taken: Counter[str] = Counter()
    if not takes:
        return taken
    open_ = {
        row[0]
        for row in conn.execute(
            "SELECT dataset_id FROM public.earthx_display_check WHERE dataset_id = ANY(%s) AND art = 'table'"
            " AND NOT guarded",
            (list(takes),),
        ).fetchall()
    }
    for dataset_id, row in takes.items():
        if dataset_id in open_ and (outcome := take_table_import(conn, dataset_id, row, now)) in (TAKEN, REFUSED):
            taken[outcome] += 1
    return taken
