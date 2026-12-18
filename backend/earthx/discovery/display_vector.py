"""The check of a vector block in the display step (adr/0039 §8.4; A4, docs/plans/anzeige/a4-vektor.md §3, §6, F3).

A vector block is not checked by fetching tiles: its tiles lie in our own store, which `discovery` may not read. The worker
checks them where it makes them, on the local files, and reads them back after the upload (F3). The step does what needs
the source and the entry:

1. a ``HEAD`` of the file through ``gateway`` (:func:`~earthx.discovery.display_probe.probe_vector_file`), or the probe
   of a feature service again (:func:`~earthx.discovery.display_probe.probe_vector_service`, A4b): the version the
   source has now;
2. the same version as the import, done: a confirmation (the worker extends the files, adr/0032 §5.3); a new version, or
   files that expired, or a failure of the run past ``retry_days``: a new request, while the block keeps its old version
   until the new import passed. An import that waits or runs for the block's version needs no ``HEAD``;
3. the verdict from the import: waiting (``unchecked``, no attempt), failed (its code: an abort rule), or passed and lying
   where the entry lies: at least :data:`MIN_SHARE_INSIDE` of the extent of the data inside the entry's extent, grown by
   :data:`GROWTH` on each side and at least :data:`MIN_EXTENT_DEGREES` wide and high (a footprint may be a point; adr/0039
   §8.4, "richtige Lage"). A passed import is taken into the block (version, files, extent of the data, zoom levels)
   after the guard of the run, and only where it is not guarded (:func:`take_passed`).

The deeper sample takes this verdict as it is: there is nothing deeper to ask the source for.
"""

from __future__ import annotations

import asyncio
from collections import Counter
from collections.abc import Callable, Hashable, Mapping, Sequence
from contextlib import nullcontext
from datetime import datetime, timedelta

import psycopg

from earthx.catalog.display_checks import DueBlock
from earthx.catalog.display_imports import (
    SERVICE_VERSION_LENGTH,
    TRANSIENT_IMPORT,
    ImportRow,
    request_import,
    take_import,
)
from earthx.catalog.display_profiles import DisplayProfile
from earthx.catalog.display_tiles import Bounds
from earthx.catalog.hosts import HostLimit
from earthx.discovery.display_addresses import Hold
from earthx.discovery.display_check import BlockCheck, Verdict
from earthx.discovery.display_fetch import Fetch, Unanswered
from earthx.discovery.display_probe import Draft, Note, probe_vector_file, probe_vector_service

__all__ = [
    "GROWTH",
    "MIN_EXTENT_DEGREES",
    "MIN_SHARE_INSIDE",
    "PENDING",
    "SERVICE",
    "UNANSWERED",
    "PageBudget",
    "check_vectors",
    "head_vectors",
    "needs_head",
    "renewed_version",
    "service_fassung",
    "share_inside",
    "take_passed",
    "vector_verdict",
]

#: Of the extent of the data, at least this share lies in the extent of the entry (adr/0039 §8.4).
MIN_SHARE_INSIDE = 0.9
#: The extent of the entry grows by this share of its width and height on each side (adr/0039 §8.4: "um 10 % vergrößert").
GROWTH = 0.1
#: The least width and height the extent of an entry counts with, as in abort rule 14 (``MISMATCH_FLOOR``, about 11 km):
#: a footprint that is a point or a line holds no area of data.
MIN_EXTENT_DEGREES = 0.1
#: Waiting for the worker is no attempt (abort rule 17 counts failures and notes only), and no failure of the host.
PENDING = Verdict("unchecked", "import_pending")
#: The profile of the feature services (A4b): probed again instead of a ``HEAD``, its imports under :class:`PageBudget`.
SERVICE = "vector-service"


class PageBudget:
    """The pages the imports of feature services may take per host in one run (A4b F4: at most ``service_pages_per_host``,
    reckoned from the probe), and who waits for a later run. What waits, waits without a note and is counted by what held
    it (:meth:`refuses`):

    * ``address_shared``: hosts that share an address with another host of the run take one import of a service per
      address and run (F13, Otto 17.12.2026, option 3); ``shared`` maps each such host to its address;
    * ``host_interval``: the host's line in ``hosts.yaml`` asks for more than the worker's spacing of
      :data:`WORKER_SPACING_S` (the worker does not read it yet; ``slower``; QS-2 brings that);
    * ``pages_held``: the pages of the host are used up.
    """

    def __init__(self, pages_per_host: int, shared: Mapping[str, Hashable] | None = None,
                 slower: frozenset[str] = frozenset()) -> None:
        self._limit = pages_per_host
        self._shared = dict(shared or {})
        self._slower = slower
        self._taken: Counter[str] = Counter()
        self._addresses: set[Hashable] = set()

    def share(self, hosts: Mapping[str, Hashable]) -> None:
        """Also take the hosts of ``hosts`` with their address, found to share one once more hosts of the run were
        resolved."""
        self._shared |= hosts

    def refuses(self, host: str, pages: int) -> str | None:
        """``None`` where the import may be asked for (its pages are then taken, and the address of a shared host is
        used for this run), else what holds it: ``host_interval``, ``address_shared`` or ``pages_held``. A first import
        of a host always fits, even one above the budget."""
        if host in self._slower:
            return "host_interval"
        address = self._shared.get(host)
        if address is not None and address in self._addresses:
            return "address_shared"
        if self._taken[host] and self._taken[host] + pages > self._limit:
            return "pages_held"
        self._taken[host] += pages
        if address is not None:
            self._addresses.add(address)
        return None


#: The spacing the worker keeps per host for the pages of an import (`earthx.jobs.display_import.SPACING_S`; `discovery`
#: may not import `jobs`, a test holds the two together).
WORKER_SPACING_S = 1.0


def slower_hosts(hosts: Mapping[str, HostLimit]) -> frozenset[str]:
    """The hosts whose line in ``hosts.yaml`` asks for more than the worker's spacing, or for fewer than one connection."""
    return frozenset(host for host, limit in hosts.items()
                     if (limit.interval_s or 0.0) > WORKER_SPACING_S or limit.connections < 1)


def share_inside(data: Bounds, extent: Bounds, growth: float = GROWTH) -> float:
    """The share of the box ``data`` inside ``extent``, at least :data:`MIN_EXTENT_DEGREES` wide and high and then grown by
    ``growth`` on each side; a box across the antimeridian (west > east) on either side is not compared and counts as
    inside. A box without area counts by its overlap: 1 for a point or line inside, 0 outside."""
    if data[0] > data[2] or extent[0] > extent[2]:
        return 1.0
    half_x = max(extent[2] - extent[0], MIN_EXTENT_DEGREES) / 2
    half_y = max(extent[3] - extent[1], MIN_EXTENT_DEGREES) / 2
    centre_x, centre_y = (extent[0] + extent[2]) / 2, (extent[1] + extent[3]) / 2
    west, east = centre_x - half_x * (1 + 2 * growth), centre_x + half_x * (1 + 2 * growth)
    south, north = centre_y - half_y * (1 + 2 * growth), centre_y + half_y * (1 + 2 * growth)
    width, height = data[2] - data[0], data[3] - data[1]
    overlap_x = max(0.0, min(data[2], east) - max(data[0], west))
    overlap_y = max(0.0, min(data[3], north) - max(data[1], south))
    inside_x = overlap_x / width if width > 0 else float(west <= data[0] <= east)
    inside_y = overlap_y / height if height > 0 else float(south <= data[1] <= north)
    return inside_x * inside_y


def service_fassung(version: str) -> str:
    """The version a probe of a feature service names (16 hex digits) from the version of an import, which may have the
    mark of a renewal after it (:func:`renewed_version`)."""
    return version[:SERVICE_VERSION_LENGTH]


def renewed_version(version: str) -> str:
    """The version of the next renewal of a feature service's import: its version and ``r`` and the number of the
    renewal (A4b F6). A new import of the same description must not write into the files the visible block stands on: the
    worker deletes the files of a version before it uploads them."""
    done = version[SERVICE_VERSION_LENGTH + 1:] if version[SERVICE_VERSION_LENGTH:SERVICE_VERSION_LENGTH + 1] == "r" else ""
    return f"{service_fassung(version)}r{int(done) + 1 if done.isdigit() else 1}"


def needs_head(block: DueBlock, row: ImportRow | None) -> bool:
    """Whether the step asks the file again: not while an import of the block's version waits or runs."""
    return not (row is not None and row.status in ("queued", "running") and row.version == block.address.version)


def vector_verdict(
    block: DueBlock, found: Draft | Note, row: ImportRow | None, *, max_age_days: int | None = None,
    now: datetime | None = None,
) -> tuple[Verdict, str]:
    """The verdict on a vector block and what the step does with the import: ``request`` (a new version, expired files,
    a failure of the run to try again), ``renew`` (a feature service whose passed import is older than ``max_age_days``,
    where its version did not change: A4b F6), ``confirm`` (the same version done: its files are extended), ``take``
    (confirm, and after the guard the passed import goes into the block), ``none``.

    The version of a service is its description, its number and its first page; a change in the middle of the data shows in
    none of them. So its import is made anew after ``max_age_days`` (its ``requested_at``, which a confirmation does not
    move), under a version of its own (:func:`renewed_version`); the block keeps its old files until the new import passed.
    Only a block that already stands on the files of its import is renewed: a passed import comes first."""
    if isinstance(found, Note):
        if found.reason in UNANSWERED:
            return Verdict("unchecked", found.reason), "none"
        return Verdict("failed", found.reason), "none"
    version = found.address.version
    service = block.profile == SERVICE
    if row is None or (service_fassung(row.version) if service else row.version) != version or row.status == "expired":
        return PENDING, "request"
    if row.status in ("queued", "running"):
        return PENDING, "none"
    if row.status == "failed":
        if row.reason in TRANSIENT_IMPORT:
            # A failure of our run (time, memory, a host that rested): no finding about the file; asked again later.
            return Verdict("unchecked", row.reason or "import_failed"), "request"
        return Verdict("failed", row.reason or "import_failed"), "none"
    if (service and row.outcome == "passed" and max_age_days is not None and now is not None
            and row.requested_at is not None and now - row.requested_at > timedelta(days=max_age_days)
            and block.address.version == row.version):
        return PENDING, "renew"
    if row.outcome != "passed" or row.bounds is None:
        # Nothing was uploaded for a failed check: there are no files to extend.
        return Verdict("failed", row.check_reason or "import_failed"), "none"
    if block.bounds is None:
        if block.address.bounds is None:
            # The block learns the extent of its data first; the next run checks it against the entry's regions (F11).
            return Verdict("unchecked", "extent_pending"), "take"
        return Verdict("noted", "no_extent"), "none"
    share = share_inside(row.bounds, block.bounds)
    if share < MIN_SHARE_INSIDE:
        return Verdict("failed", "outside_extent"), "confirm"
    return Verdict("passed", "ok", round(share - MIN_SHARE_INSIDE, 4)), "take"


#: The notes of a ``HEAD`` that are no answer of the file (the gateway's own codes, as for a map image); the raster step
#: reads them the same.
UNANSWERED = frozenset(
    {"unreachable", "timeout", "host_resting", "address_busy", "guard_closed", "net_resting", "robots", "misdirected", "tls",
     "transport", "probe_error", "gateway", "http_429", "http_500", "http_502", "http_503", "http_504"}
)


async def head_vectors(
    blocks: Sequence[DueBlock], profiles: Mapping[str, DisplayProfile], fetch: Fetch, *, deadline: float,
    clock: Callable[[], float], crawl_delay: Callable[[str], float], max_crawl_delay: float, parallel: int,
    hold: Hold | None = None,
) -> dict[str, Draft | Note]:
    """The ``HEAD`` of each block's file, or the probe of its feature service, as the probe of a new entry asks it; a
    host that asks for a long Crawl-delay is a note (A3 F11). ``hold``: the block's place on its host's address, taken
    before one of the ``parallel`` places. A block whose profile is not in ``profiles`` waits."""
    found: dict[str, Draft | Note] = {}
    limit = asyncio.Semaphore(parallel)

    async def one(block: DueBlock) -> None:
        async with hold(block.host) if hold is not None else nullcontext(), limit:
            if clock() >= deadline:
                return
            profile = profiles.get(block.profile)
            if profile is None:
                return
            probe = probe_vector_service if block.profile == SERVICE else probe_vector_file
            try:
                answer = await probe({"href": block.address.endpoint}, profile, fetch)
            except Unanswered as error:
                answer = Note(error.reason)
            except Exception:  # one broken answer must not end the run; only a code is kept
                answer = Note("probe_error")
            if isinstance(answer, Draft) and crawl_delay(block.host) > max_crawl_delay:
                answer = Note("crawl_delay")
            found[block.dataset_id] = answer

    await asyncio.gather(*(one(block) for block in blocks))
    return found


def check_vectors(
    conn: psycopg.Connection, blocks: Sequence[DueBlock], found: Mapping[str, Draft | Note],
    rows: Mapping[str, ImportRow], *, retry_days: int, budget: PageBudget | None = None,
    max_age_days: int | None = None, now: datetime | None = None,
) -> tuple[dict[str, BlockCheck], dict[str, ImportRow], Counter[str]]:
    """The checks of the vector blocks, the passed imports to take after the guard, and what was asked of the worker
    (counted by answer; ``renewed`` counts the imports of services asked for anew after ``max_age_days``). A block without
    a ``HEAD`` waits for its import, or for the next run (the budget ran out). A new import of a feature service that
    ``budget`` holds is not asked for: the block waits (counted by what held it)."""
    checks: dict[str, BlockCheck] = {}
    takes: dict[str, ImportRow] = {}
    actions: Counter[str] = Counter()
    for block in blocks:
        row = rows.get(block.dataset_id)
        answer = found.get(block.dataset_id)
        if answer is None:
            if not needs_head(block, row):
                checks[block.dataset_id] = BlockCheck(PENDING)
            continue
        verdict, action = vector_verdict(block, answer, row, max_age_days=max_age_days, now=now)
        if action == "none":
            checks[block.dataset_id] = BlockCheck(verdict)
            continue
        asking = action in ("request", "renew") and isinstance(answer, Draft)
        if (asking and budget is not None and block.profile == SERVICE
                and (held := budget.refuses(block.host, answer.pages or 1)) is not None):  # type: ignore[union-attr]
            actions[held] += 1
            if action == "request":
                checks[block.dataset_id] = BlockCheck(PENDING)
                continue
            # A renewal the budget holds must not leave the block's files unconfirmed: it goes on as if it were not due.
            verdict, action = vector_verdict(block, answer, row)
            asking = False
            if action == "none":
                checks[block.dataset_id] = BlockCheck(verdict)
                continue
        if action == "renew" and row is not None:
            version = renewed_version(row.version)
        elif (action == "request" and isinstance(answer, Draft) and block.profile == SERVICE and row is not None
              and service_fassung(row.version) == answer.address.version):
            # The same description again (a renewal that failed for a reason of the run, files that expired): asked under
            # the version of the row, never under the plain one, whose files the visible block may stand on.
            version = row.version
        elif action == "request" and isinstance(answer, Draft):
            version = answer.address.version
        else:
            version = row.version if row is not None else ""
        # A service may page through another address by now (a new format); a file's address is the block's.
        source = answer.address.endpoint if asking and isinstance(answer, Draft) else block.address.endpoint
        asked = request_import(conn, block.dataset_id, profile=block.profile, version=version, source=source,
                               host=block.host, retry_days=retry_days)
        actions[asked] += 1
        if action == "renew" and asked == "requested":
            actions["renewed"] += 1
        if action == "take" and asked == "confirmed" and row is not None:
            takes[block.dataset_id] = row
        elif action == "take":
            verdict = PENDING  # the import moved on meanwhile (expired or replaced): it is asked for again
        checks[block.dataset_id] = BlockCheck(verdict)
    return checks, takes, actions


def take_passed(conn: psycopg.Connection, takes: Mapping[str, ImportRow], now: datetime) -> int:
    """After the guard: take each passed import whose result is not guarded into its block; the number taken. A guarded
    pass changes nothing, not even the version of a visible block (adr/0039 §8.4 rule 2)."""
    if not takes:
        return 0
    open_ = {
        row[0]
        for row in conn.execute(
            "SELECT dataset_id FROM public.earthx_display_check WHERE dataset_id = ANY(%s) AND art = 'vector'"
            " AND NOT guarded",
            (list(takes),),
        ).fetchall()
    }
    return sum(take_import(conn, dataset_id, row, now) for dataset_id, row in takes.items() if dataset_id in open_)
