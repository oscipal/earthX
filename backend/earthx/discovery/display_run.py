"""The check step of the display way in a harvest run (adr/0039 §8.1, §8.4; A2 plan §6, §8).

    python -m earthx.discovery.display_run [--dry-run] [--json FILE] [--approvals DIR] [--day DAY] [--minutes N]
                                           [--max-per-profile N] [--info-only]

1. The display queue (``discovery.display_queue``): for each entry due, the probe of its profile (``display_probe``)
   makes a block in ``display_review`` or a note with the code of an abort rule; a block whose source names an extent
   more than ten times the entry's own is the note ``extent_mismatch`` (abort rule 14, A3 F1). ``probed`` counts every
   probe per profile and licence class: ``block``, ``3857_alias`` (a block of a service that names EPSG:3857 by an
   alias, A3 F2) or the note (``no_3857`` is the number A11 waits for, Otto 30.11.2026). ``--max-per-profile`` lowers the amount
   per profile of this run, for a small trial (A3 plan §8).
2. Every block due (the rotation of visible ones and every block waiting for an approval) is checked
   (``discovery.display_check``) within ``budget_minutes``; the results go to ``earthx_display_check``.
3. Guard per host and per profile (rule 2); a visible block that failed unguarded is hidden (``check_failed``), one so
   hidden that passes comes back.
4. The stack: blocks that passed unguarded and wait for an approval. The sample (15 at random, 15 aimed at new hosts,
   new profiles and narrow passes) is checked deeper. Only a hard failure there counts for rule 4; a block of the sample
   that is ``empty``, ``crawl_delay`` or without an answer leaves this stack and waits for the next run (``deferred``;
   A3b F15, Otto 01.12.2026). Rules 3 and 4 decide; the file goes to
   ``approvals/display/<day>-<n>.yaml`` with ``decided_by: rules`` or ``pending``. Until the first file exists the
   stack stays pending (trial, F4).

5. ``GetFeatureInfo`` (A13): a map service whose capabilities offer it is asked once at a place its check showed
   (``discovery.display_info``), and so are the visible blocks made before A13 that were not asked for ``recheck_days``
   (the step ``info``; the capabilities again, up to three tiles for a place, the request). ``info_state`` is
   ``offered`` or ``failed`` and never hides an image. ``--info-only`` does this step alone. The run counts
   ``info`` per step, profile and licence class, and the highest load it put on one address (F13).

Every request goes through ``gateway`` with ``robots.txt``; tiles with two connections per host and no spacing,
probes one connection and 1 s apart (adr/0039 §8.6), ``hosts.yaml`` where it has a line. ``--dry-run`` does all of it
in a transaction that is rolled back and writes no file. Nothing of a tile and no address, title or id of an entry is
logged or goes into the numbers of the run; the summary holds counts per profile, reason, host and source. Only the
approval file names entries: the ids of its sample, as the approval files of the listed way do (plan §6.4).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import random
import sys
import time
from collections import Counter
from collections.abc import AsyncIterator, Callable, Collection, Hashable, Mapping, Sequence
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime
from pathlib import Path
from statistics import median
from typing import Any

import psycopg

from earthx.catalog.datasets import CATALOG_DIR, registry
from earthx.catalog.display import DisplayKind, DisplayRules, read_display_rules
from earthx.catalog.display_approvals import (
    DISPLAY_APPROVALS_DIR,
    dump_display_approval,
    next_stem,
    read_display_approvals,
    stack_fingerprint,
)
from earthx.catalog.display_checks import (
    NOT_UNANSWERED,
    CheckResult,
    DueBlock,
    Group,
    StackRow,
    apply_rechecks,
    assign_batch,
    drop_legend,
    due_blocks,
    due_info_blocks,
    guard_checks,
    mark_deep,
    record_checks,
    record_info,
    remember_robots,
    robots_memory,
    stack_rows,
    used_stems,
    visible_hosts_and_profiles,
    write_block,
)
from earthx.catalog.display_converts import ConvertRow, held_converts, read_converts, request_convert
from earthx.catalog.display_imports import (
    COUNT_DETAILS,
    SERVICE_COUNTS,
    SERVICE_NUMBERS,
    held_by_store,
    read_imports,
    request_import,
    service_import_counts,
)
from earthx.catalog.display_profiles import DisplayProfile, read_display_profiles
from earthx.catalog.display_store import grant_of_ref
from earthx.catalog.display_tiles import BlockAddress, extent_mismatch
from earthx.catalog.entry_files import EntryFileError
from earthx.catalog.hosts import HARVEST_MIN_INTERVAL_S, HostLimit, address_separate_of, harvest_intervals
from earthx.catalog.licences import LicenceTerm, load_licences
from earthx.catalog.listed import BlockRule, BlockScope, load_blocked
from earthx.catalog.registry import ConfigError
from earthx.catalog.sources import read_sources
from earthx.catalog.table_imports import (
    built_levels,
    built_sets,
    held_tables,
    read_table_imports,
    request_table_import,
)
from earthx.catalog.table_scope import TableScope
from earthx.discovery.display_addresses import AddressPlans, places_of
from earthx.discovery.display_check import BlockCheck, Spot, Verdict, check_block
from earthx.discovery.display_fetch import REQUEST_KIND, TRANSIENT, Answer, Fetch, Unanswered, labelled
from earthx.discovery.display_info import REQUESTS_PER_BLOCK, InfoProbe, InfoStep, ask_all, probe_info
from earthx.discovery.display_load import AddressLoad
from earthx.discovery.display_probe import PROBES, Draft, Note, RasterDraft
from earthx.discovery.display_queue import (
    DisplayCandidate,
    build_display_queue,
    host_cap,
    licence_class_of,
    queue_hosts,
    read_rows,
    service_entries,
)
from earthx.discovery.display_raster import by_size, check_rasters, count_visible_heads, head_rasters, size_class
from earthx.discovery.display_raster import needs_head as raster_needs_head
from earthx.discovery.display_raster import take_passed as take_passed_rasters
from earthx.discovery.display_table import TABLE_MAX_CRAWL_DELAY_S, TableTurns, check_tables, head_tables
from earthx.discovery.display_table import needs_head as table_needs_head
from earthx.discovery.display_table import take_passed as take_passed_tables
from earthx.discovery.display_vector import PENDING as IMPORT_PENDING
from earthx.discovery.display_vector import (
    SERVICE,
    PageBudget,
    check_vectors,
    head_vectors,
    needs_head,
    take_passed,
)
from earthx.discovery.map_capabilities import InfoOffer
from earthx.discovery.source_gateway import guard_line, guard_pauses, open_source_gateway, stoppable
from earthx.discovery.steering import Steering, load_steering
from earthx.gateway import (
    AddressBusy,
    Gateway,
    GatewayError,
    HostResting,
    Policy,
    RobotsDisallowed,
    UpstreamError,
    UpstreamUnreachable,
    UrlRejected,
    host_of,
    user_agent_from_env,
)
from earthx.logging import configure_logging

__all__ = ["HARD_FAILURES", "DisplayRun", "choose_sample", "decide_stack", "deferred_by_sample", "main", "run_display", "summary_text"]

OpenGateway = Callable[[Policy], AbstractAsyncContextManager[Gateway]]
#: Blocks checked at the same time; each host keeps its own limits in the gateway.
PARALLEL = 32
#: Notes of a raster probe counted per host as well (A14 §5.2): a page or another file behind the resource.
SHAM_LINKS = frozenset({"landing_page", "not_raster"})


def _reason(error: GatewayError) -> str:
    if isinstance(error, RobotsDisallowed):
        return "robots"
    if type(error) is UrlRejected and error.host:
        # The first hop is the source's own host, which the policy allows: this is a redirect elsewhere (Otto 01.12.2026).
        return "redirect_offhost"
    if isinstance(error, AddressBusy):
        # Before HostResting, which it is a kind of: the host does not rest, the address was busy (Takt je Adresse §3.6)
        # or the guard of the run closed to new addresses (``guard_closed``, M6-30 V2).
        return error.reason
    if isinstance(error, HostResting):
        return "host_resting"
    if isinstance(error, UpstreamUnreachable):
        return "unreachable"
    return "gateway"


def _counted(open_gateway: OpenGateway, load: AddressLoad) -> OpenGateway:
    """``open_gateway`` that hands what each gateway sent, by address, to ``load`` when it closes (F13)."""

    @asynccontextmanager
    async def opened(policy: Policy) -> AsyncIterator[Gateway]:
        async with open_gateway(policy) as gateway:
            try:
                yield gateway
            finally:
                load.absorb(gateway)

    return opened


def _crawl_delay(gateway: object, host: str) -> float:
    """The Crawl-delay the gateway read for ``host``, 0 without one (a gateway of a test may not read robots.txt)."""
    ask = getattr(gateway, "crawl_delay", None)
    return (ask(host) or 0.0) if callable(ask) else 0.0


#: The largest robots.txt read again (RFC 9309 §2.5 asks for at least 500 KiB).
ROBOTS_BYTES = 512 * 1024


def _fingerprint(gateway: object, host: str) -> str | None:
    """The fingerprint of the robots.txt the gateway read for ``host`` (A3b F17); ``None`` without one."""
    ask = getattr(gateway, "robots_fingerprint", None)
    return ask(host) if callable(ask) else None


async def _read_robots(
    remembered: Collection[str], open_gateway: OpenGateway, hosts: Mapping[str, HostLimit]
) -> dict[str, str | None]:
    """The fingerprint of the robots.txt each remembered host has now: one request per host, nothing else asked."""
    if not remembered:
        return {}
    async with open_gateway(display_policy(frozenset(remembered), hosts, probe=True,
                                           max_bytes=ROBOTS_BYTES)) as gateway:
        read = getattr(gateway, "read_robots", None)
        if not callable(read):
            return {}
        return {host: await read(host) for host in sorted(remembered)}


def gateway_fetch(gateway: Gateway, kind: str) -> Fetch:
    """A fetch through ``gateway``: an answer of the source with its status, or :class:`Unanswered` with a code. Its
    log lines name the request ``kind``, or what :func:`labelled` set around it (A3b)."""

    async def fetch(url: str, *, head: bool = False, first: int | None = None, accept: str | None = None) -> Answer:
        named = REQUEST_KIND.get() or kind
        try:
            if accept is not None:
                # A service (A4b): no Range, which a generated answer ignores; ``first`` only stops reading there.
                response = await gateway.get(url, headers={"Accept": accept}, retry=True, kind=named, first_bytes=first)
            elif head:
                response = await gateway.head(url, retry=True, kind=named)
            elif first is not None:
                # Unencoded: the bytes and the total of a 206 are those of the file GDAL reads later.
                response = await gateway.get(url, headers={"Range": f"bytes=0-{first - 1}", "Accept-Encoding": "identity"},
                                             retry=True, kind=named, first_bytes=first)
            else:
                response = await gateway.get(url, retry=True, kind=named)
        except UpstreamError as error:
            if error.status_code == 421:
                # Misdirected even on a fresh connection: nothing the service said (Otto, 30.11.2026).
                raise Unanswered("misdirected") from None
            return Answer(error.status_code, None, b"")
        except GatewayError as error:
            raise Unanswered(_reason(error), type(error).__name__) from None
        return Answer(response.status_code, response.headers.get("content-type"), response.content,
                      dict(response.headers))

    return fetch


def display_policy(allowed: frozenset[str], hosts: Mapping[str, HostLimit], *, probe: bool, max_bytes: int) -> Policy:
    """Exactly ``allowed``; tiles two connections per host, probes one; every step at least 1 s apart, also on a host with a
    line in ``hosts.yaml`` (QS-4 F21: the spacing of the harvest, :func:`~earthx.catalog.hosts.harvest_interval`; a host
    without a line keeps it for its address too, Takt je Adresse F13 = 1); ``robots.txt`` obeyed; a ``429`` not tried
    again (the next run comes)."""
    known = {host: hosts[host] for host in allowed if host in hosts}
    return Policy(
        allowed_hosts=allowed,
        max_connections_per_host=1 if probe else 2,
        host_connections={host: limit.connections for host, limit in known.items()},
        host_intervals=harvest_intervals(known),
        host_read_timeouts={host: limit.timeout_s for host, limit in known.items() if limit.timeout_s is not None},
        min_interval_s=HARVEST_MIN_INTERVAL_S,
        group_by_address=True,
        address_separate=address_separate_of(hosts),
        guard=True,
        obey_robots=True,
        max_redirects=3,
        max_response_bytes=max_bytes,
        read_timeout_s=20.0,
        retry_rate_limited=False,
        kind="display",
    )


@dataclass(slots=True)
class DisplayRun:
    """What one run did, as counts; ``dry_run``: rolled back, no file."""

    dry_run: bool
    trial: bool
    queue: dict[str, Any] = field(default_factory=dict)
    notes: Counter[tuple[str, str]] = field(default_factory=Counter)
    #: Every probe by profile, licence class and result (``block`` or the code of the note).
    probed: Counter[tuple[str, str, str]] = field(default_factory=Counter)
    #: The blocks of a map service with a time axis, by profile and licence class (A12a, T-b, Otto 02.12.2026): counted
    #: for the decision whether TIME comes into the block, used for nothing.
    time_axes: Counter[tuple[str, str]] = field(default_factory=Counter)
    #: What notes tell beyond their code, by profile, code and item: the CRS of ``no_3857``, the kind of
    #: ``layer_ambiguous`` (A3 plan §13).
    note_details: Counter[tuple[str, str, str]] = field(default_factory=Counter)
    #: The drafts of feature services by profile and the rule that chose their type (A24 §6.1, ``TYPE_RULES``); those
    #: left ``type_ambiguous`` are in ``note_details`` with what the entry offered.
    type_by: Counter[tuple[str, str]] = field(default_factory=Counter)
    #: The deeper check of the sample, by profile, outcome and reason; what did not pass by host, profile and reason; and
    #: per profile how often it left out tiles under an empty parent (A3, Otto 30.11.2026).
    deep: Counter[tuple[str, str, str]] = field(default_factory=Counter)
    deep_missed: Counter[tuple[str, str, str]] = field(default_factory=Counter)
    deep_narrowed: Counter[str] = field(default_factory=Counter)
    #: Per profile, the blocks of the sample that were ``empty`` deeper and left the stack for the next run (A3b).
    deferred: Counter[str] = field(default_factory=Counter)
    #: Per profile, what the overview did in the check of this run (``BlockCheck.overview``; A3b).
    overview: Counter[tuple[str, str]] = field(default_factory=Counter)
    blocks_made: Counter[str] = field(default_factory=Counter)
    #: Per host, the blocks not asked because the robots.txt that refused them is unchanged (A3b F17); entries so held
    #: stop in the queue as ``robots_known``.
    robots_held: Counter[str] = field(default_factory=Counter)
    #: Remembered refusing hosts by what their robots.txt did: ``same``, ``changed``, ``unreadable``.
    robots_read: Counter[str] = field(default_factory=Counter)
    #: What the step asked of the vector imports (A4): ``requested``, ``confirmed``, ``kept``, ``taken`` into a block;
    #: ``store_full``: imports the worker holds back while ``display/`` is at its cap (F11 of the A4b plan).
    imports: Counter[str] = field(default_factory=Counter)
    #: Where the imports of the feature services stand at the end of the run, per host: by state and failure, and the pages,
    #: features read, gaps against the count of the service, duplicates and dropped objects the worker counted (A4b F14).
    service_hosts: dict[str, Counter[str]] = field(default_factory=dict)
    #: What the step asked of the raster jobs (A14), by way (``direct``, ``convert``) and answer (``requested``,
    #: ``confirmed``, ``kept``, ``taken`` into a block, ``refused`` by the table of the values); ``held_newer``: a new version noted for a block read in place that
    #: waits for its job (F-A14b-3); ``all store_full``: jobs the worker holds back while ``display/`` is at its cap;
    #: ``all head_visible`` and ``all head_left``: the ``HEAD`` of visible blocks read in place, asked or left to the next
    #: run by the budget (QS-6). And by way and size class of the ``HEAD``.
    converts: Counter[tuple[str, str]] = field(default_factory=Counter)
    raster_sizes: Counter[tuple[str, str]] = field(default_factory=Counter)
    #: Seconds and peak MB of the raster jobs taken in a new version, by profile and way (F7 of A14a); ``None`` where the
    #: worker wrote none.
    convert_costs: dict[tuple[str, str], list[tuple[float | None, float | None]]] = field(default_factory=dict)
    #: Pages and other files behind a raster resource, by profile, note and host (A14 §5.2).
    sham_links: Counter[tuple[str, str, str]] = field(default_factory=Counter)
    #: What the step asked of the table imports (A21c): ``requested``, ``confirmed``, ``kept``, ``moved``, ``taken`` into a
    #: block, ``refused`` by the table of blocks; ``store_full``: tables the worker holds back while ``display/`` is full;
    #: ``profile_missing``: due table blocks no one asks for, because the display profiles have no ``table-file``;
    #: ``probe_left``, ``head_left``: tables and table blocks the budget of the run did not reach, a Crawl-delay waited
    #: out among it (F44), due again in the next run.
    tables: Counter[str] = field(default_factory=Counter)
    #: Whether the run did the step ``info`` alone (``--info-only``).
    info_only: bool = False
    #: Pauses of the guard the run met, and of them during this step (M6-30 §2.10); ``None`` where not counted.
    guard: tuple[int, int] | None = None
    #: ``GetFeatureInfo`` (A13 §2.2), per step (``new``: the request for a block that was just made or is checked now,
    #: ``recheck``: the step for visible blocks made before), profile and licence class: the results (``offered_<class>``
    #: of the format taken, the codes of §2.1, ``failed_<code>``, ``unchecked_<code>``), the classes of format the sources
    #: offered, how many layers of a block are queryable, and the answers that found nothing at the place.
    info: Counter[tuple[str, str, str, str]] = field(default_factory=Counter)
    info_offered: Counter[tuple[str, str, str, str]] = field(default_factory=Counter)
    info_layers: Counter[tuple[str, str, str, str]] = field(default_factory=Counter)
    info_empty: Counter[tuple[str, str, str]] = field(default_factory=Counter)
    #: The highest load on one address (F13); only the three numbers are ever read out.
    load: AddressLoad = field(default_factory=AddressLoad)
    due: int = 0
    checked: Counter[tuple[str, str, str]] = field(default_factory=Counter)
    #: What did not pass, by host, profile and reason (adr/0039 §8.4 rule 1: findings by pattern).
    missed: Counter[tuple[str, str, str]] = field(default_factory=Counter)
    groups: list[Group] = field(default_factory=list)
    hidden: int = 0
    restored: int = 0
    stack: Counter[str] = field(default_factory=Counter)
    new_hosts: Counter[str] = field(default_factory=Counter)
    sample: list[dict[str, Any]] = field(default_factory=list)
    decision: str | None = None
    reasons: list[str] = field(default_factory=list)
    file: str | None = None


def choose_sample(
    stack: Sequence[StackRow], rules: DisplayRules, *, known_hosts: frozenset[str], known_profiles: frozenset[str],
    seed: int,
) -> list[tuple[StackRow, str]]:
    """15 aimed (new hosts, new profiles, then the narrowest passes) and 15 at random (seeded by the day), or the whole
    stack where it is smaller."""
    def aim(row: StackRow) -> tuple[int, float, str]:
        rank = 0 if row.host not in known_hosts else 1 if row.profile not in known_profiles else 2
        return rank, row.margin, row.dataset_id

    aimed = sorted(stack, key=aim)[: rules.sample_targeted]
    picked = [(row, ("new_host", "new_profile", "narrow")[aim(row)[0]]) for row in aimed]
    taken = {row.dataset_id for row in aimed}
    rest = [row for row in stack if row.dataset_id not in taken]
    drawn = random.Random(seed).sample(rest, min(rules.sample_random, len(rest)))
    return picked + [(row, "random") for row in sorted(drawn, key=lambda r: r.dataset_id)]


#: What the deeper check of the sample counts against the stack (rule 4), besides an HTTP error ``http_4xx`` (A3b F15,
#: Otto 01.12.2026).
HARD_FAILURES = frozenset({"not_image", "outside_not_empty", "monochrome", "identical", "undecodable"})


def deferred_by_sample(verdict: Verdict) -> bool:
    """Whether a block of the sample leaves the stack for the next run, without an attempt, instead of counting against
    it: every result but a pass and a hard failure (:data:`HARD_FAILURES`, ``http_4xx``), so ``empty``, ``crawl_delay``
    and a result without an answer (A3b F15, Otto 01.12.2026)."""
    if verdict.outcome == "passed":
        return False
    hard = verdict.reason in HARD_FAILURES or verdict.reason.startswith("http_")
    return not (verdict.outcome == "failed" and hard)


def decide_stack(
    stack: Sequence[StackRow], deep: Mapping[str, Verdict], rules: DisplayRules, *, trial: bool
) -> list[str]:
    """Why the stack waits for Otto, in German; empty where the rules approve it (adr/0039 §8.4 rules 3 and 4). A block
    of the sample that leaves the stack does not count (:func:`deferred_by_sample`)."""
    reasons = []
    for source, count in sorted(Counter(row.source_id for row in stack).items()):
        if count > rules.max_new_per_source:
            reasons.append(f"{count} neue Blöcke von {source}, mehr als {rules.max_new_per_source}")
    deep = {key: verdict for key, verdict in deep.items() if not deferred_by_sample(verdict)}
    failed = sum(1 for verdict in deep.values() if verdict.outcome != "passed")
    if failed > rules.sample_max_failed:
        reasons.append(f"{failed} von {len(deep)} der Stichprobe nicht bestanden, erlaubt {rules.sample_max_failed}")
    if trial:
        reasons.append("Probelauf: die erste Datei der Anzeige wird nie freigegeben"
                       + (" (die Regeln hätten freigegeben)" if not reasons else ""))
    return reasons


def _from_job(block: DueBlock) -> bool:
    """A vector, raster or table block: the worker checks it where it reads the file (A4 F3, A14 F4, A21c); no tile is
    fetched."""
    return block.address.kind in (DisplayKind.VECTOR, DisplayKind.RASTER, DisplayKind.TABLE)


def _host(url: object) -> str:
    try:
        return (host_of(url.strip()) if isinstance(url, str) else "") or "invalid"
    except (ValueError, GatewayError):
        return "invalid"


async def _probe_all(
    due: Sequence[DisplayCandidate], open_gateway: OpenGateway, hosts: Mapping[str, HostLimit], deadline: float,
    clock: Callable[[], float], max_crawl_delay: float, refused: dict[str, str] | None = None,
    rules: DisplayRules | None = None, plans: AddressPlans | None = None,
) -> list[tuple[DisplayCandidate, Draft | Note]]:
    if not due:
        return []
    allowed = frozenset(_host(c.resource.get("href")) for c in due if c.resource is not None)
    # A table is asked by HEAD alone, which the gateway reads no body of: its 50 MB bound weighs Content-Length in
    # judge_table_head and must not raise the bound of every other probe of the run.
    read = [c.profile.max_bytes for c in due if c.profile.kind is not DisplayKind.TABLE]
    biggest = max(read) if read else min(c.profile.max_bytes for c in due)
    results: list[tuple[DisplayCandidate, Draft | Note]] = []
    policy = display_policy(allowed, hosts, probe=True, max_bytes=biggest)
    async with open_gateway(policy) as gateway:
        fetch = gateway_fetch(gateway, "capabilities")
        limit = asyncio.Semaphore(PARALLEL)
        _, places = await places_of(plans, gateway, allowed, policy.max_connections_per_host)

        turns = TableTurns(clock, lambda host: _crawl_delay(gateway, host))

        async def ask(candidate: DisplayCandidate, resource: Mapping[str, Any]) -> Draft | Note:
            try:
                probe = PROBES[candidate.profile.name]
                if candidate.profile.kind is DisplayKind.RASTER:
                    # The probe of a file knows the limit of a copy (F3); the others take no rules.
                    return await probe(resource, candidate.profile, labelled("file", fetch), rules=rules)
                return await probe(resource, candidate.profile, fetch)
            except Unanswered as error:
                return Note(error.reason)
            except Exception:  # one broken document must not end the run; only a code is kept
                return Note("probe_error")

        async def one(candidate: DisplayCandidate) -> None:
            if candidate.resource is None:
                return
            host = _host(candidate.resource.get("href"))
            table = candidate.profile.kind is DisplayKind.TABLE
            found: Draft | Note | None = None
            async with places.hold(host):
                # The next table of the entry on the same host where this one got a note (A21 §8.1, F11). Before each,
                # a table waits the Crawl-delay of its host outside the parallel places, so that the other hosts go on
                # (F44); one whose turn would come only after the deadline is left for the next run.
                for resource in (candidate.resource, *candidate.more):
                    if found is not None and not isinstance(found, Note):
                        break
                    if table and (note := turns.over(host)) is not None:
                        found = note
                        break
                    if (table and not await turns.turn(host, deadline)) or clock() >= deadline:
                        break
                    async with limit:
                        if clock() >= deadline:
                            break
                        found = await ask(candidate, resource)
                    if table:
                        turns.asked(host)
            if found is None:
                return
            # A host that asks for a long Crawl-delay would load a tile every few seconds: no map image (F11). A table
            # is one HEAD and one download: it waits up to the bound of the gateway (F44).
            delay = _crawl_delay(gateway, host)
            if isinstance(found, Draft) and delay > (TABLE_MAX_CRAWL_DELAY_S if table else max_crawl_delay):
                found = Note("crawl_delay", (f"delay:{delay:g}",))
            _note_refusal(refused, gateway, host, found)
            results.append((candidate, found))

        await asyncio.gather(*(one(c) for c in due))
    return results


def _note_refusal(refused: dict[str, str] | None, gateway: object, host: str, found: object) -> None:
    """Keep the fingerprint of the robots.txt that refused a probe or a check on ``host`` (A3b F17)."""
    if refused is None or getattr(found, "reason", None) != "robots":
        return
    if (fingerprint := _fingerprint(gateway, host)) is not None:
        refused[host] = fingerprint


async def _check_all(
    blocks: Sequence[DueBlock], deep: frozenset[str], rules: DisplayRules, open_gateway: OpenGateway,
    hosts: Mapping[str, HostLimit], deadline: float, clock: Callable[[], float], refused: dict[str, str] | None = None,
    plans: AddressPlans | None = None,
) -> dict[str, BlockCheck]:
    """The check of every block; one whose tile host asks for a Crawl-delay above ``max_crawl_delay`` fails it (F11),
    so it is never stacked and a visible one is hidden."""
    checkable = [b for b in blocks if b.bounds is not None]
    if not checkable:
        return {}
    allowed = frozenset(b.host for b in checkable) | frozenset(
        _host(b.address.legend) for b in checkable if b.address.legend and b.address.legend != "style"
    )
    results: dict[str, BlockCheck] = {}
    policy = display_policy(allowed, hosts, probe=False, max_bytes=2 * rules.max_tile_bytes)
    async with open_gateway(policy) as gateway:
        fetch = gateway_fetch(gateway, "tile")
        limit = asyncio.Semaphore(PARALLEL)
        _, places = await places_of(plans, gateway, allowed, policy.max_connections_per_host)

        async def one(block: DueBlock) -> None:
            async with places.hold(block.host), limit:
                if clock() >= deadline:
                    return
                assert block.bounds is not None
                try:
                    results[block.dataset_id] = await check_block(
                        block.address, block.bounds, fetch, rules, deep=block.dataset_id in deep
                    )
                    if _crawl_delay(gateway, block.host) > rules.max_crawl_delay:
                        results[block.dataset_id] = BlockCheck(Verdict("failed", "crawl_delay"))
                except Exception:  # one broken answer must not end the run; only a code is kept
                    results[block.dataset_id] = BlockCheck(Verdict("unchecked", "check_error"))
                _note_refusal(refused, gateway, block.host, results[block.dataset_id].verdict)

        await asyncio.gather(*(one(b) for b in checkable))
    return results


async def _head_all(
    blocks: Sequence[DueBlock], profiles: Mapping[str, DisplayProfile], rules: DisplayRules,
    open_gateway: OpenGateway, hosts: Mapping[str, HostLimit], deadline: float, clock: Callable[[], float],
    plans: AddressPlans | None = None, entries: Mapping[str, int] | None = None,
) -> dict[str, Draft | Note]:
    """The ``HEAD`` of the files of the due vector blocks and the probe of their feature services (A4b), one connection
    per host 1 s apart like a probe (A4); ``entries`` as in :func:`~earthx.discovery.display_vector.head_vectors`."""
    wanted = {name: profiles[name] for name in ("vector-file", SERVICE) if name in profiles}
    if not wanted or not blocks:
        return {}
    biggest = max(profile.max_bytes for profile in wanted.values())
    policy = display_policy(frozenset(b.host for b in blocks), hosts, probe=True, max_bytes=biggest)
    async with open_gateway(policy) as gateway:
        _, places = await places_of(plans, gateway, policy.allowed_hosts, policy.max_connections_per_host)
        return await head_vectors(blocks, wanted, gateway_fetch(gateway, "file"), deadline=deadline, clock=clock,
                                  crawl_delay=lambda host: _crawl_delay(gateway, host),
                                  max_crawl_delay=rules.max_crawl_delay, parallel=PARALLEL, hold=places.hold,
                                  entries=entries)


def _shared(plans: AddressPlans) -> dict[str, Hashable]:
    """The hosts of this run whose address another host of the run shares, with that address (Takt je Adresse §3.6)."""
    groups = plans.groups()
    hosts_of = Counter(group for group in groups.values() if group is not None)
    return {host: group for host, group in groups.items() if group is not None and hosts_of[group] > 1}


async def _head_raster_all(
    blocks: Sequence[DueBlock], rows: Mapping[str, ConvertRow], profiles: Mapping[str, DisplayProfile],
    rules: DisplayRules, open_gateway: OpenGateway, hosts: Mapping[str, HostLimit], deadline: float,
    clock: Callable[[], float], plans: AddressPlans | None = None,
) -> dict[str, Draft | Note]:
    """The ``HEAD`` of the files of the due raster blocks, one connection per host 1 s apart like a probe (A14 §5.4)."""
    profile = profiles.get("raster-file")
    if profile is None or not blocks:
        return {}
    policy = display_policy(frozenset(b.host for b in blocks), hosts, probe=True, max_bytes=profile.max_bytes)
    async with open_gateway(policy) as gateway:
        _, places = await places_of(plans, gateway, policy.allowed_hosts, policy.max_connections_per_host)
        return await head_rasters(blocks, rows, labelled("file", gateway_fetch(gateway, "file")), rules=rules,
                                  deadline=deadline, clock=clock, crawl_delay=lambda host: _crawl_delay(gateway, host),
                                  max_crawl_delay=rules.max_crawl_delay, parallel=PARALLEL, hold=places.hold)


#: What a ``HEAD`` of a table may bring of a body: none is read, the bound only has to be set.
TABLE_HEAD_BYTES = 64 * 1024


async def _head_table_all(
    blocks: Sequence[DueBlock], profiles: Mapping[str, DisplayProfile], rules: DisplayRules, open_gateway: OpenGateway,
    hosts: Mapping[str, HostLimit], deadline: float, clock: Callable[[], float], plans: AddressPlans | None = None,
    refused: dict[str, str] | None = None,
) -> dict[str, Draft | Note]:
    """The ``HEAD`` of the tables of the due table blocks, one connection per host 1 s apart like a probe (A21c, F32);
    a refusal of robots.txt is kept in ``refused`` like that of any other block (A3b F17), so the block is not asked
    again while that robots.txt stands."""
    profile = profiles.get("table-file")
    if profile is None or not blocks:
        return {}
    policy = display_policy(frozenset(b.host for b in blocks), hosts, probe=True, max_bytes=TABLE_HEAD_BYTES)
    async with open_gateway(policy) as gateway:
        _, places = await places_of(plans, gateway, policy.allowed_hosts, policy.max_connections_per_host)
        delay = lambda host: _crawl_delay(gateway, host)  # noqa: E731
        found = await head_tables(blocks, profile, labelled("file", gateway_fetch(gateway, "file")), deadline=deadline,
                                  clock=clock, crawl_delay=delay, max_crawl_delay=TABLE_MAX_CRAWL_DELAY_S,
                                  parallel=PARALLEL, hold=places.hold, turns=TableTurns(clock, delay))
        hosts_of = {block.dataset_id: block.host for block in blocks}
        for dataset_id, answer in found.items():
            _note_refusal(refused, gateway, hosts_of[dataset_id], answer)
        return found


async def _info_all(
    asks: Sequence[tuple[DueBlock, Spot]], visits: Sequence[DueBlock], rules: DisplayRules, capabilities_bytes: int,
    open_gateway: OpenGateway, hosts: Mapping[str, HostLimit], deadline: float, clock: Callable[[], float],
    plans: AddressPlans | None = None,
) -> tuple[dict[str, InfoProbe], Mapping[str, InfoStep]]:
    """The query of ``GetFeatureInfo`` (A13): the request for each block of ``asks`` at its place, and the step of
    :func:`~earthx.discovery.display_info.ask_all` for each block of ``visits``; one connection per host, 1 s apart."""
    blocks = [block for block, _ in asks] + list(visits)
    if not blocks:
        return {}, {}
    policy = display_policy(frozenset(b.host for b in blocks), hosts, probe=True,
                            max_bytes=max(capabilities_bytes, 2 * rules.max_info_bytes, 2 * rules.max_tile_bytes))
    probes: dict[str, InfoProbe] = {}
    async with open_gateway(policy) as gateway:
        fetch = gateway_fetch(gateway, "info")
        limit = asyncio.Semaphore(PARALLEL)
        _, places = await places_of(plans, gateway, policy.allowed_hosts, policy.max_connections_per_host)

        async def one(block: DueBlock, spot: Spot) -> None:
            async with places.hold(block.host), limit:
                if clock() >= deadline:
                    return
                try:
                    probes[block.dataset_id] = await probe_info(block.address, spot, fetch, rules)
                except Exception:  # one broken answer must not end the run; only a code is kept
                    probes[block.dataset_id] = InfoProbe("unchecked", "info_error")

        await asyncio.gather(*(one(block, spot) for block, spot in asks))
        steps = await ask_all(visits, rules, fetch, capabilities_bytes, deadline, clock, PARALLEL, hold=places.hold)
    return probes, steps


def _result_of(probe: InfoProbe) -> str:
    """The code of a request's result for the count: ``offered_<class of the reader>``, ``failed_<code>``,
    ``unchecked_<code>``."""
    return f"offered_{probe.kind}" if probe.state == "offered" else f"{probe.state}_{probe.reason}"


def _count_offer(run: DisplayRun, label: tuple[str, str, str], offer: InfoOffer, *, reason: bool) -> None:
    """What the capabilities of one service offered (A13 §2.2): each class of format, how many of the block's layers
    are queryable and, with ``reason``, the code why there is no query (a step counts that with its own result)."""
    for kind in offer.offered:
        run.info_offered[(*label, kind)] += 1
    if offer.share is not None:
        run.info_layers[(*label, offer.share)] += 1
    if reason and offer.endpoint is None:
        run.info[(*label, offer.reason or "info_none")] += 1


def _info_fresh(
    conn: psycopg.Connection, run: DisplayRun, blocks: Sequence[DueBlock], checks: Mapping[str, BlockCheck],
    terms: Mapping[str, LicenceTerm], rules: DisplayRules, capabilities_bytes: int, open_gateway: OpenGateway,
    hosts: Mapping[str, HostLimit], deadline: float, clock: Callable[[], float], at: datetime,
    plans: AddressPlans | None = None,
) -> None:
    """The request of ``GetFeatureInfo`` for each block that passed its check this run with a place to ask at, that has
    the offer of its capabilities and was not asked yet (A13 §6); K5 has no query (F1)."""
    asks = [(block, check.spot) for block in blocks
            if (check := checks.get(block.dataset_id)) is not None and check.spot is not None
            and check.verdict.outcome == "passed" and block.address.kind is DisplayKind.MAP_WMS
            and block.address.info_endpoint is not None and block.info_state is None and block.tier == "display"]
    probes, _ = asyncio.run(_info_all(asks, [], rules, capabilities_bytes, open_gateway, hosts, deadline, clock, plans))
    items = {}
    for block, _spot in asks:
        if (probe := probes.get(block.dataset_id)) is None:
            continue
        label = (block.profile, licence_class_of(block.license_ref, terms))
        run.info[("new", *label, _result_of(probe))] += 1
        run.info_empty[("new", *label)] += probe.empty
        if probe.state != "unchecked":
            items[block.dataset_id] = (block.address.info_endpoint, block.address.info_layers,
                                       block.address.info_format, probe.state)
    record_info(conn, items, at)


def _info_recheck(
    conn: psycopg.Connection, run: DisplayRun, profiles: Mapping[str, DisplayProfile], terms: Mapping[str, LicenceTerm],
    rules: DisplayRules, blocked_hosts: Collection[str], open_gateway: OpenGateway, hosts: Mapping[str, HostLimit],
    deadline: float, clock: Callable[[], float], at: datetime, limit: int | None, plans: AddressPlans | None = None,
) -> None:
    """The step ``info`` (A13 §2.4, F9): the visible WMS blocks not asked for ``recheck_days`` read ``GetFeatureInfo``
    from their capabilities again and are asked once; at most ``info_per_run`` blocks, ``limit`` where the run is
    lowered, and per host as many as fit into the budget at its spacing, and the hosts of one address together as many
    as fit for one host (Takt je Adresse §3.6)."""
    profile = profiles.get("map-wms")
    if profile is None:
        return
    plans = plans if plans is not None else AddressPlans()
    due = list(due_info_blocks(conn, rules, at, blocked_hosts=blocked_hosts))
    asyncio.run(_plan_addresses(plans, {block.host for block in due}, open_gateway, hosts))
    taken: list[DueBlock] = []
    per_host: Counter[str] = Counter()
    per_address: Counter[Hashable] = Counter()
    for block in due:
        spacing = hosts[block.host].interval_s if block.host in hosts else None
        group = plans.group_of(block.host)
        if len(taken) >= min(rules.info_per_run, limit or rules.info_per_run) \
                or per_host[block.host] >= host_cap(rules, spacing, REQUESTS_PER_BLOCK) \
                or (group is not None and per_address[group] >= host_cap(rules, None, REQUESTS_PER_BLOCK)):
            continue
        per_host[block.host] += 1
        if group is not None:
            per_address[group] += 1
        taken.append(block)
    _, steps = asyncio.run(_info_all([], taken, rules, profile.max_bytes, open_gateway, hosts, deadline, clock, plans))
    items = {}
    for block in taken:
        if (step := steps.get(block.dataset_id)) is None:
            continue
        label = ("recheck", block.profile, licence_class_of(block.license_ref, terms))
        if step.offer is not None:
            _count_offer(run, label, step.offer, reason=False)
        offered = step.probe is not None and step.probe.state == "offered"
        run.info[(*label, _result_of(step.probe) if offered and step.probe is not None else step.result)] += 1
        if step.probe is not None:
            run.info_empty[label] += step.probe.empty
        if step.write and step.offer is not None:
            state = step.probe.state if step.probe is not None and step.probe.state in ("offered", "failed") else None
            items[block.dataset_id] = (step.offer.endpoint, step.offer.layers, step.offer.format, state)
    record_info(conn, items, at)


async def _plan_addresses(
    plans: AddressPlans, names: Collection[str], open_gateway: OpenGateway, hosts: Mapping[str, HostLimit]
) -> None:
    """Ask for the address of each of ``names`` not asked yet in this run: one resolution per host, nothing sent (§3.9)."""
    todo = sorted(set(names) - plans.groups().keys())
    if not todo:
        return
    async with open_gateway(display_policy(frozenset(todo), hosts, probe=True, max_bytes=1024)) as gateway:
        await plans.resolve(gateway, todo)


def run_display(
    conn: psycopg.Connection,
    *,
    rules: DisplayRules,
    profiles: Mapping[str, DisplayProfile],
    terms: Mapping[str, LicenceTerm],
    blocked: Sequence[BlockRule],
    steering: Steering,
    hosts: Mapping[str, HostLimit],
    approvals: Path,
    day: date,
    dry_run: bool,
    minutes: float | None = None,
    max_per_profile: int | None = None,
    info_only: bool = False,
    open_gateway: OpenGateway = open_source_gateway,
    clock: Callable[[], float] = time.monotonic,
    countries: Mapping[str, str | None] | None = None,
    tables_only: bool = False,
    checks_only: bool = False,
    chosen: Mapping[str, str] | None = None,
) -> DisplayRun:
    """One run of the check step (module doc). The file is written only where the transaction commits; ``info_only`` does
    the step ``info`` alone. ``countries`` names the country of each source (``sources/*.yaml``): a table goes only where
    a boundary set is built for the level of its title in that country (A21c, F31); without it no table goes.
    ``tables_only`` (the check ``a21-import``, A21c F43) takes only tables and checks only table blocks, and stacks
    nothing: no file is written, and the next full run stacks what passed. ``checks_only`` probes no new entry: the
    queue is counted, and only the due blocks are checked (its third step, which takes the passed imports).
    ``chosen`` takes only these entries' tables, each by its address (its first step, from :func:`chosen_drafts`; B2,
    Otto 22.12.2026), and pins them for this run: a note of an earlier run does not keep them waiting."""
    if tables_only:
        profiles = {name: p for name, p in profiles.items() if p.kind is DisplayKind.TABLE}
    files = read_display_approvals(approvals)
    run = DisplayRun(dry_run=dry_run, trial=not files, info_only=info_only)
    open_gateway = _counted(open_gateway, run.load)
    # Otto's tools: a revoked or rejected stack never comes back on its own (adr/0039 §8.4 no. 6). A stack pending for
    # him (not the trial, the first file) keeps its file valid for retry_days.
    revoked = [a.stem for a in files if a.revoked_on is not None or a.decision == "rejected"]
    pending = [a.stem for a in files[1:] if a.decision == "pending"]
    blocked_hosts = frozenset(line.host for line in blocked if line.scope is BlockScope.HOST and line.host)
    deadline = clock() + 60 * (rules.budget_minutes if minutes is None else minutes)
    started = datetime.now(UTC)
    if not rules.show_wms:
        # A20: while WMS is off, no WMS service is probed, checked or asked for its query; the blocks keep their state.
        profiles = {name: p for name, p in profiles.items() if p.kind is not DisplayKind.MAP_WMS}
    if max_per_profile is not None:
        profiles = {name: replace(p, per_run=min(p.per_run, max_per_profile)) for name, p in profiles.items()}
    plans = AddressPlans()
    with conn.transaction(force_rollback=dry_run):
        if info_only:
            _info_recheck(conn, run, profiles, terms, rules, blocked_hosts, open_gateway, hosts, deadline, clock, started,
                          max_per_profile, plans)
            return run
        intervals = harvest_intervals(hosts)
        # A robots.txt that refused us is read again, and nothing else asked of its host while it is the same (F17).
        remembered = robots_memory(conn)
        now_read = asyncio.run(_read_robots(remembered, open_gateway, hosts))
        known = frozenset(h for h, f in remembered.items() if now_read.get(h) == f)
        run.robots_read = Counter("same" if h in known else "unreadable" if now_read.get(h) is None else "changed"
                                  for h in remembered)
        refused: dict[str, str] = {}
        listed = read_rows(conn)
        asyncio.run(_plan_addresses(plans, queue_hosts(listed, blocked_hosts, profiles), open_gateway, hosts))
        tables = TableScope.of(built_levels(conn), countries or {}, rules.statistics_publishers, chosen)
        if chosen:
            # the tables the check names wait for no note of an earlier run; robots.txt and the spacing still hold
            steering = replace(steering, pin=tuple(dict.fromkeys([*steering.pin, *sorted(chosen)])))
        queue = build_display_queue(listed, profiles=profiles, terms=terms, rules=rules, blocked=blocked,
                                    steering=steering, probes=frozenset(PROBES), now=started, host_intervals=intervals,
                                    robots_known=known, address_of=plans.groups(), tables=tables)
        if checks_only:
            queue.later.extend(queue.due)
            queue.due.clear()
        run.queue = queue.numbers()
        results: list[CheckResult] = []
        rasters: list[tuple[tuple[DisplayCandidate, BlockAddress, str], RasterDraft]] = []
        budget = PageBudget(rules.service_pages_per_host, _shared(plans))
        held_now: set[str] = set()
        probed = asyncio.run(_probe_all(queue.due, open_gateway, hosts, deadline, clock, rules.max_crawl_delay, refused,
                                        rules, plans))
        # What did not fit into the budget of the run, a Crawl-delay waited out among it, is due again next run (F44).
        if left := sum(c.profile.kind is DisplayKind.TABLE for c in queue.due) - sum(
                c.profile.kind is DisplayKind.TABLE for c, _ in probed):
            run.tables["probe_left"] = left
        for candidate, found in probed:
            host = _host(candidate.resource.get("href") if candidate.resource else None)
            if isinstance(found, Draft) and found.type_by is not None:
                run.type_by[(candidate.profile.name, found.type_by)] += 1
            if isinstance(found, Draft) and extent_mismatch(found.address.bounds, candidate.row.footprint,
                                                            candidate.row.extent_basis):
                found = Note("extent_mismatch")
            result = found.reason if isinstance(found, Note) else found.raster.mode if found.raster else "_".join(
                ["whole_service"] * found.whole + ["3857_alias"] * found.crs_alias) or "block"
            run.probed[(candidate.profile.name, candidate.licence_class, result)] += 1
            if isinstance(found, Draft) and found.time_axis:
                run.time_axes[(candidate.profile.name, candidate.licence_class)] += 1
            if isinstance(found, Note):
                run.notes[(candidate.profile.name, found.reason)] += 1
                for item in found.detail:
                    run.note_details[(candidate.profile.name, found.reason, item)] += 1
                if found.reason in SHAM_LINKS and candidate.profile.kind is DisplayKind.RASTER:
                    # Per host, so that a source with many sham links shows (A14 §5.2, Otto 03.12.2026).
                    run.sham_links[(candidate.profile.name, found.reason, host)] += 1
                outcome = "unchecked" if found.reason in TRANSIENT else "noted"
                results.append(CheckResult(candidate.row.dataset_id, candidate.profile.name, host, None, outcome,
                                           found.reason))
                continue
            tier = grant_of_ref(candidate.row.license_ref or "", terms, rules).tier
            if tier is None or not tier.allows(found.address.kind):
                continue
            write_block(conn, candidate.row.dataset_id, found.address, found.attribution, tier.value, started)
            run.blocks_made[candidate.profile.name] += 1
            if candidate.profile.name == "map-wms" and tier.value == "display":
                _count_offer(run, ("new", candidate.profile.name, candidate.licence_class), found.info, reason=True)
            if found.address.kind is DisplayKind.VECTOR and candidate.profile.name == SERVICE:
                # Its check names the profile, so the block is checked again as a service, not with a HEAD (A4b).
                results.append(CheckResult(candidate.row.dataset_id, SERVICE, host, found.address.version,
                                           IMPORT_PENDING.outcome, IMPORT_PENDING.reason))
            if found.address.kind is DisplayKind.VECTOR and candidate.profile.name == SERVICE and (
                    held := budget.refuses(host, found.pages or 1)) is not None:
                # The block waits for a run with room for its pages, or for the turn of its address (A4b F4, F13); it
                # is not probed again in this run.
                run.imports[held] += 1
                held_now.add(candidate.row.dataset_id)
            elif found.address.kind is DisplayKind.VECTOR:
                # The block waits for its import (A4): the worker reads the file, the check takes its result.
                run.imports[request_import(conn, candidate.row.dataset_id, profile=candidate.profile.name,
                                           version=found.address.version, source=found.address.endpoint,
                                           host=host, types=dict(found.types) or None)] += 1
            if found.address.kind is DisplayKind.TABLE:
                # The block waits for its import (A21c): the worker reads the table once, in the scheme of the country
                # of the entry's source.
                run.tables[request_table_import(conn, candidate.row.dataset_id, version=found.address.version,
                                                source=found.address.endpoint, host=host,
                                                country=tables.country(candidate.row.source_id) or "",
                                                retry_days=rules.retry_days)] += 1
                results.append(CheckResult(candidate.row.dataset_id, candidate.profile.name, host,
                                           found.address.version, IMPORT_PENDING.outcome, IMPORT_PENDING.reason))
            if found.raster is not None:
                rasters.append(((candidate, found.address, host), found.raster))
        for (candidate, address, host), raster in by_size(rasters):
            # The block waits for its job (A14), asked for the smallest first (F13).
            asked = request_convert(conn, candidate.row.dataset_id, profile=candidate.profile.name,
                                    version=address.version, source=address.endpoint, host=host, mode=raster.mode,
                                    format_=raster.format, size=raster.size, retry_days=rules.retry_days)
            run.converts[(raster.mode, asked)] += 1
            run.raster_sizes[(raster.mode, size_class(raster.size))] += 1
        record_checks(conn, results, started)

        def held_by_robots(block: DueBlock) -> bool:
            return block.refused and block.host in known and block.dataset_id not in steering.pin

        blocks = due_blocks(conn, rules, started, revoked, pending=pending, pinned=steering.pin,
                            blocked_hosts=blocked_hosts, held=held_by_robots)
        if tables_only:
            blocks = [b for b in blocks if b.address.kind is DisplayKind.TABLE]
        run.robots_held = Counter(b.host for b in blocks if held_by_robots(b))
        blocks = [b for b in blocks if not held_by_robots(b)]
        run.due = len(blocks)
        # Vector blocks first: one HEAD each, and their files run out if they are not confirmed in time (A4).
        vectors = [block for block in blocks if block.address.kind is DisplayKind.VECTOR]
        rows = read_imports(conn, [block.dataset_id for block in vectors])
        heads = asyncio.run(_head_all([b for b in vectors if needs_head(b, rows.get(b.dataset_id))
                                       and b.dataset_id not in held_now], profiles, rules, open_gateway, hosts,
                                      deadline, clock, plans, service_entries(listed, profiles)))
        budget.share(_shared(plans))  # the hosts of the due blocks are resolved by now
        checks, takes, actions = check_vectors(conn, vectors, heads, rows, retry_days=rules.retry_days, budget=budget,
                                               max_age_days=rules.service_max_age_days, now=started)
        run.imports.update(actions)
        if waiting := held_by_store(conn):
            # Waiting for room under `display/`, not for the host (F11 of the A4b plan).
            run.imports["store_full"] = waiting
        for block in vectors:
            # What the worker counted of a failed import (extensions in a ZIP, the media type of a page, the kind of a
            # robots rule; Otto, 01.12.2026), as the details of a note of a map service are counted.
            row = rows.get(block.dataset_id)
            if row is not None and row.status == "failed" and block.dataset_id in checks:
                for item in row.detail:
                    if item.partition(":")[0] not in COUNT_DETAILS:  # the numbers have their own lines per host
                        run.note_details[(block.profile, row.reason or "import_failed", item)] += 1
        # Raster blocks: one HEAD each like the vector files, then the verdict of their job (A14 F4, §5.4).
        raster_blocks = [block for block in blocks if block.address.kind is DisplayKind.RASTER]
        converts = read_converts(conn, [block.dataset_id for block in raster_blocks])
        raster_heads = asyncio.run(_head_raster_all(
            [b for b in raster_blocks if raster_needs_head(b, converts.get(b.dataset_id))], converts, profiles, rules,
            open_gateway, hosts, deadline, clock, plans))
        raster_checks, raster_takes, raster_actions = check_rasters(conn, raster_blocks, raster_heads, converts,
                                                                    retry_days=rules.retry_days)
        checks.update(raster_checks)
        run.converts.update(raster_actions)
        run.converts.update(count_visible_heads(raster_blocks, converts, raster_heads))
        if waiting := held_converts(conn):
            run.converts[("all", "store_full")] = waiting
        for block in raster_blocks:
            row = converts.get(block.dataset_id)
            if row is not None and row.status == "failed" and block.dataset_id in checks:
                for item in row.detail:
                    run.note_details[(block.profile, row.reason or "convert_failed", item)] += 1
        # Table blocks: one HEAD each, then the verdict of their import (A21c PR 2, §8.4, F32).
        table_blocks = [block for block in blocks if block.address.kind is DisplayKind.TABLE]
        table_rows = read_table_imports(conn, [block.dataset_id for block in table_blocks])
        if table_blocks and "table-file" not in profiles:
            # Without the profile no table is asked for: the blocks stay due, and the run says so (A21c §17.11).
            run.tables["profile_missing"] = len(table_blocks)
        asked = [b for b in table_blocks if table_needs_head(b, table_rows.get(b.dataset_id))]
        table_heads = asyncio.run(_head_table_all(asked, profiles, rules, open_gateway, hosts, deadline, clock, plans,
                                                  refused))
        if "table-file" in profiles and (left := sum(b.dataset_id not in table_heads for b in asked)):
            run.tables["head_left"] = left
        table_checks, table_takes, table_actions = check_tables(
            conn, table_blocks, table_heads, table_rows, built=built_sets(conn), country=tables.country,
            retry_days=rules.retry_days)
        checks.update(table_checks)
        run.tables.update(table_actions)
        if waiting := held_tables(conn):
            run.tables["store_full"] = waiting
        for block in table_blocks:
            row = table_rows.get(block.dataset_id)
            if row is not None and row.status == "failed" and block.dataset_id in checks:
                for item in row.detail:
                    run.note_details[(block.profile, row.reason or "import_failed", item)] += 1
        checks.update(asyncio.run(_check_all([block for block in blocks if not _from_job(block)],
                                             frozenset(), rules, open_gateway, hosts, deadline, clock, refused, plans)))
        by_id = {block.dataset_id: block for block in blocks}
        results = []
        for block in blocks:
            if block.bounds is None and not _from_job(block):
                results.append(CheckResult(block.dataset_id, block.profile, block.host, block.address.version,
                                           "noted", "no_extent"))
            elif (check := checks.get(block.dataset_id)) is not None:
                v = check.verdict
                run.overview[(block.profile, check.overview)] += 1
                results.append(CheckResult(block.dataset_id, block.profile, block.host, block.address.version,
                                           v.outcome, v.reason, v.margin))
        for result in results:
            run.checked[(result.profile, result.outcome, result.reason)] += 1
            # A block waiting for its import is our backlog, no finding about the host (A4).
            if result.outcome != "passed" and not (result.outcome == "unchecked" and result.reason in NOT_UNANSWERED):
                run.missed[(result.host, result.profile, result.reason)] += 1
        record_checks(conn, results, started)
        remember_robots(conn, refused, [h for h in remembered if h not in known and now_read.get(h) is not None],
                        started)
        drop_legend(conn, [i for i, c in checks.items() if c.legend is False])
        run.groups = guard_checks(conn, started, rules)
        # A passed import goes into its block only now, and only where the guard did not hold its result (A4).
        run.imports["taken"] += take_passed(conn, takes, started)
        run.service_hosts = service_import_counts(conn)
        run.converts.update(take_passed_rasters(conn, raster_takes, started, run.convert_costs))
        run.tables.update(take_passed_tables(conn, table_takes, started))
        run.hidden, run.restored = apply_rechecks(conn, started)
        wms = profiles.get("map-wms")
        if wms is not None:
            _info_fresh(conn, run, blocks, checks, terms, rules, wms.max_bytes, open_gateway, hosts, deadline, clock,
                        started, plans)
            _info_recheck(conn, run, profiles, terms, rules, blocked_hosts, open_gateway, hosts, deadline, clock, started,
                          max_per_profile, plans)
        if tables_only:
            return run
        stack = stack_rows(conn, started, revoked=revoked, blocked_hosts=blocked_hosts)
        if stack:
            known_hosts, known_profiles = visible_hosts_and_profiles(conn)
            sample = choose_sample(stack, rules, known_hosts=known_hosts, known_profiles=known_profiles,
                                   seed=day.toordinal())
            deep_checks = asyncio.run(_check_all(
                [by_id[row.dataset_id] for row, _ in sample if not _from_job(by_id[row.dataset_id])],
                frozenset(row.dataset_id for row, _ in sample), rules, open_gateway, hosts, float("inf"), clock,
                plans=plans))
            # A vector or raster block has nothing deeper to ask the source for: its job checked it where it read it (F3;
            # A14 F4).
            deep_checks.update({row.dataset_id: checks[row.dataset_id] for row, _ in sample
                                if _from_job(by_id[row.dataset_id]) and row.dataset_id in checks})
            deep = {i: c.deep or c.verdict for i, c in deep_checks.items()}
            deep.update({row.dataset_id: Verdict("unchecked", "not_checked") for row, _ in sample
                         if row.dataset_id not in deep})
            mark_deep(conn, {(i, by_id[i].art): v.outcome if v.outcome != "noted" else "unchecked" for i, v in deep.items()
                             if i in by_id})
            run.deep = Counter((by_id[i].profile, v.outcome, v.reason) for i, v in deep.items() if i in by_id)
            run.deep_missed = Counter((by_id[i].host, by_id[i].profile, v.reason) for i, v in deep.items()
                                      if i in by_id and v.outcome != "passed")
            run.deep_narrowed = Counter(by_id[i].profile for i, c in deep_checks.items() if c.narrowed and i in by_id)
            # A deferred block of the sample leaves this stack, unbatched: it stays waiting and comes again next run.
            deferred = {i for i, v in deep.items() if deferred_by_sample(v)}
            run.deferred = Counter(by_id[i].profile for i in deferred if i in by_id)
            stack = [row for row in stack if row.dataset_id not in deferred]
            if not stack:
                return run
            run.reasons = decide_stack(stack, deep, rules, trial=run.trial)
            run.decision = "pending" if run.reasons else "approved"
            run.stack = Counter(row.source_id for row in stack)
            run.new_hosts = Counter(row.host for row in stack if row.host not in known_hosts)
            run.sample = [{"dataset_id": row.dataset_id, "profile": row.profile, "why": why,
                           "check": {"outcome": deep[row.dataset_id].outcome if deep[row.dataset_id].outcome != "noted"
                                     else "unchecked", "reason": deep[row.dataset_id].reason}}
                          for row, why in sample]
            stem = next_stem(approvals, day, used_stems(conn, day))
            assign_batch(conn, [(row.dataset_id, row.art) for row in stack], stem)
            approved = run.decision == "approved"
            document: dict[str, Any] = {
                "created_on": day, "run": int(stem.rsplit("-", 1)[1]), "entries": len(stack),
                "sources": dict(sorted(run.stack.items())),
                "fingerprint": stack_fingerprint((row.dataset_id, row.version) for row in stack),
                "decision": run.decision, "decided_on": day if approved else None,
                "decided_by": "rules" if approved else None, "revoked_on": None, "reasons": run.reasons,
                "sample": run.sample,
            }
            if not dry_run:
                run.file = f"{stem}.yaml"
                # Written before the commit: a file that cannot be written or read back rolls the run back with it.
                path = approvals / run.file
                approvals.mkdir(parents=True, exist_ok=True)
                try:
                    path.write_text(dump_display_approval(document), encoding="utf-8")
                    read_display_approvals(approvals)
                except BaseException:
                    path.unlink(missing_ok=True)
                    raise
    return run


def cost_summary(
    values: list[tuple[float | None, float | None]],
) -> tuple[int, tuple[float, float] | None, tuple[float, float] | None]:
    """The number of jobs and, of those the worker measured, the median and maximum of the seconds and of the MB."""

    def median_max(found: list[float]) -> tuple[float, float] | None:
        return (round(median(found), 1), round(max(found), 1)) if found else None

    return (len(values), median_max([s for s, _ in values if s is not None]),
            median_max([m for _, m in values if m is not None]))


def _pair(pair: tuple[float, float] | None) -> str:
    return "–" if pair is None else f"{pair[0]:g}/{pair[1]:g}"


def run_numbers(run: DisplayRun) -> dict[str, Any]:
    """The run as numbers for the files of a harvest run: no id, address or title outside the sample's ids."""
    return {
        "dry_run": run.dry_run,
        "trial": run.trial,
        "guard_pauses": None if run.guard is None else {"run": run.guard[0], "step": run.guard[1]},
        "queue": run.queue,
        "notes": [[p, r, n] for (p, r), n in sorted(run.notes.items())],
        "probed": [[p, k, r, n] for (p, k, r), n in sorted(run.probed.items())],
        "time_axes": [[p, k, n] for (p, k), n in sorted(run.time_axes.items())],
        "note_details": [[p, r, d, n] for (p, r, d), n in sorted(run.note_details.items())],
        "type_by": [[p, r, n] for (p, r), n in sorted(run.type_by.items())],
        "deep": [[p, o, r, n] for (p, o, r), n in sorted(run.deep.items())],
        "deep_missed": [[h, p, r, n] for (h, p, r), n in sorted(run.deep_missed.items())],
        "deep_narrowed": dict(sorted(run.deep_narrowed.items())),
        "deferred": dict(sorted(run.deferred.items())),
        "overview": [[p, r, n] for (p, r), n in sorted(run.overview.items())],
        "blocks_made": dict(sorted(run.blocks_made.items())),
        "robots_held": dict(sorted(run.robots_held.items())),
        "robots_read": dict(sorted(run.robots_read.items())),
        "imports": dict(sorted(run.imports.items())),
        "service_hosts": {host: dict(sorted(counts.items())) for host, counts in sorted(run.service_hosts.items())},
        "converts": [[m, a, n] for (m, a), n in sorted(run.converts.items())],
        "raster_sizes": [[m, c, n] for (m, c), n in sorted(run.raster_sizes.items())],
        "convert_costs": [[p, m, n, sec and list(sec), mb and list(mb)]
                          for (p, m), values in sorted(run.convert_costs.items())
                          for n, sec, mb in [cost_summary(values)]],
        "sham_links": [[p, r, h, n] for (p, r, h), n in sorted(run.sham_links.items())],
        "tables": dict(sorted(run.tables.items())),
        "info_only": run.info_only,
        "info": [[s, p, k, r, n] for (s, p, k, r), n in sorted(run.info.items())],
        "info_offered": [[s, p, k, c, n] for (s, p, k, c), n in sorted(run.info_offered.items())],
        "info_layers": [[s, p, k, c, n] for (s, p, k, c), n in sorted(run.info_layers.items())],
        "info_empty": [[s, p, k, n] for (s, p, k), n in sorted(run.info_empty.items()) if n],
        "address_load": run.load.peaks(),
        "due": run.due,
        "checked": [[p, o, r, n] for (p, o, r), n in sorted(run.checked.items())],
        "missed": [[h, p, r, n] for (h, p, r), n in sorted(run.missed.items())],
        "guarded": [{"kind": g.kind, "key": g.key, "passed": g.passed, "failed": g.failed, "unchecked": g.unchecked}
                    for g in run.groups if g.guarded],
        "hidden": run.hidden,
        "restored": run.restored,
        "stack": dict(sorted(run.stack.items())),
        "new_hosts": dict(sorted(run.new_hosts.items())),
        "decision": run.decision,
        "reasons": run.reasons,
        "file": run.file,
    }


def service_host_lines(run: DisplayRun) -> list[str]:
    """The imports of feature services per host in German (A4b F14): by state, with the pages, features read, gaps against
    the count of the service, duplicates and dropped objects. Hosts only, never an address, an id or a title."""
    lines = ["  Vektor-Dienste je Host (Importe nach Zustand; Seiten, gelesen, Lücke zur Zahl des Dienstes, Doppelte, verworfen):"]
    for host, counts in sorted(run.service_hosts.items()):
        states = ", ".join(f"{k} {n}" for k, n in sorted(counts.items()) if k not in SERVICE_COUNTS)
        numbers = ", ".join(f"{name} {counts.get(key, 0)}" for name, key in SERVICE_NUMBERS)
        lines.append(f"    {host}: {states}; {numbers}")
    return lines + ([] if run.service_hosts else ["    keine"])


def info_lines(run: DisplayRun) -> list[str]:
    """``GetFeatureInfo`` of the run in German (A13 §2.2, F13): counts per step, profile and licence class, never an id,
    a host or an address."""
    load = run.load.peaks()
    lines = ["  GetFeatureInfo je Schritt (new: Anfrage für neue Blöcke, recheck: Nachprobe), Profil, Lizenzklasse und"
             " Ergebnis:"]
    lines += [f"    {s} {p} {k} {r}: {n}" for (s, p, k, r), n in sorted(run.info.items())] or ["    keine"]
    lines.append("  GetFeatureInfo angeboten je Formatklasse (ein Dienst bietet meist mehrere):")
    lines += [f"    {s} {p} {k} {c}: {n}" for (s, p, k, c), n in sorted(run.info_offered.items())] or ["    keine"]
    lines.append("  GetFeatureInfo, abfragbare Layer des Blocks (all, some, none):")
    lines += [f"    {s} {p} {k} {c}: {n}" for (s, p, k, c), n in sorted(run.info_layers.items())] or ["    keine"]
    lines.append(f"  GetFeatureInfo ohne Treffer an der Stelle: {sum(run.info_empty.values())}")
    lines.append(f"  Höchste Last je Adresse: Hosts {load['hosts']}, Anfragen im Lauf {load['requests']}, in der"
                 f" dichtesten Minute {load['per_minute']}")
    return lines


def summary_text(run: DisplayRun) -> str:
    """The run in German for the window and the log: counts per profile, reason, host and source."""
    lines = ["Anzeige-Prüfung" + (" (nur GetFeatureInfo)" if run.info_only else "")
             + (" (Probelauf: nichts wird freigegeben)" if run.trial and not run.info_only else "")
             + (" (Trockenlauf: nichts gespeichert)" if run.dry_run else "")]
    lines.append("  Warteschlange, erkannt je Profil und Lizenzklasse:")
    lines += [f"    {p} {k}: {n}" for p, k, n in run.queue.get("recognised", [])] or ["    keine"]
    lines.append("  Gestoppt je Grund und Profil:")
    lines += [f"    {s} {p}: {n}" for s, p, n in run.queue.get("stops", [])] or ["    keine"]
    lines.append(f"  dran je Profil: {run.queue.get('due') or 'keine'}; im nächsten Lauf: {run.queue.get('later') or 'keine'};"
                 f" mit Block: {run.queue.get('with_block', 0)}")
    lines.append(f"  Tabellen verborgener Einträge (not_geodata) nicht genommen je Grund:"
                 f" {run.queue.get('tables_outside') or 'keine'}")
    lines.append(f"  Tabellen nicht genommen, weil robots.txt des Hosts uns abwies (je Host):"
                 f" {run.queue.get('tables_robots') or 'keine'}")
    lines.append(f"  Notizen der Probe: {sum(run.notes.values())}, neue Blöcke: {sum(run.blocks_made.values())}")
    lines.append("  Probe je Profil, Lizenzklasse und Ergebnis:")
    lines += [f"    {p} {k} {r}: {n}" for (p, k, r), n in sorted(run.probed.items())] or ["    keine"]
    lines.append("  Blöcke mit Zeitachse (TIME, nur gezählt) je Profil und Lizenzklasse:")
    lines += [f"    {p} {k}: {n}" for (p, k), n in sorted(run.time_axes.items())] or ["    keine"]
    lines.append("  Einzelheiten der Notizen (CRS ohne EPSG:3857, Art der mehrdeutigen Layer):")
    lines += [f"    {p} {r} {d}: {n}" for (p, r, d), n in sorted(run.note_details.items())] or ["    keine"]
    lines.append("  Typ eines Vektor-Dienstes je Regel, Entwürfe der Probe (der Rest steht als type_ambiguous unter den"
                 " Einzelheiten):")
    lines += [f"    {p} type_by:{r}: {n}" for (p, r), n in sorted(run.type_by.items())] or ["    keine"]
    lines.append(f"  Vektor-Importe: {dict(sorted(run.imports.items())) or 'keine'}")
    lines.append(f"  Tabellen-Importe: {dict(sorted(run.tables.items())) or 'keine'}")
    lines += service_host_lines(run)
    lines.append(f"  Raster-Aufträge je Weg: {', '.join(f'{m} {a} {n}' for (m, a), n in sorted(run.converts.items())) or 'keine'};"
                 f" je Größe: {', '.join(f'{m} {c} {n}' for (m, c), n in sorted(run.raster_sizes.items())) or 'keine'}")
    lines.append("  Raster-Aufträge bei erster Übernahme je Profil und Weg (Jobs; Sekunden und MB je Job, Median/Max):")
    lines += [f"    {p} {m}: {n}; {_pair(sec)} s; {_pair(mb)} MB"
              for (p, m), values in sorted(run.convert_costs.items())
              for n, sec, mb in [cost_summary(values)]] or ["    keine"]
    lines.append(f"  robots.txt gemerkter Hosts: {dict(sorted(run.robots_read.items())) or 'keine'}; Blöcke nicht"
                 f" gefragt (robots.txt unverändert): {dict(sorted(run.robots_held.items())) or 'keine'}")
    lines += info_lines(run)
    lines += guard_line(run.guard)
    lines.append(f"  Blöcke fällig: {run.due}, geprüft: {sum(run.checked.values())}")
    lines += [f"    {p} {o} {r}: {n}" for (p, o, r), n in sorted(run.checked.items())]
    lines.append("  Übersichtsbild je Profil (changed: ohne Übersicht wäre es empty gewesen):")
    lines += [f"    {p} {r}: {n}" for (p, r), n in sorted(run.overview.items())] or ["    keine"]
    guarded = [g for g in run.groups if g.guarded]
    lines.append("  Geschützt (nichts freigegeben, nichts verborgen): " + ("keine" if not guarded else ""))
    lines += [f"    {g.kind} {g.key}: bestanden {g.passed}, durchgefallen {g.failed}, ohne Antwort {g.unchecked}"
              for g in guarded]
    lines.append(f"  Nachprüfung: verborgen {run.hidden}, zurückgeholt {run.restored}")
    if run.deferred:
        lines.append(f"  Aus dem Stapel zurückgestellt (Stichprobe tiefer empty, nächster Lauf):"
                     f" {dict(sorted(run.deferred.items()))}")
    if run.decision is None:
        lines.append("  Stapel: keiner")
    else:
        lines.append(f"  Stapel: {sum(run.stack.values())} ({dict(sorted(run.stack.items()))}), neue Hosts"
                     f" {len(run.new_hosts)}, Datei {run.file or 'keine (Trockenlauf)'}: {run.decision}")
        lines += [f"    {reason}" for reason in run.reasons]
        lines.append("  Stichprobe tiefer je Profil, Ergebnis und Grund:")
        lines += [f"    {p} {o} {r}: {n}" for (p, o, r), n in sorted(run.deep.items())]
        lines += [f"    nicht bestanden {h} {p} {r}: {n}" for (h, p, r), n in sorted(run.deep_missed.items())]
        lines.append(f"    nur unter Kacheln mit Inhalt geprüft: {dict(sorted(run.deep_narrowed.items())) or 'keine'}")
    return "\n".join(lines)


def chosen_drafts(path: Path) -> dict[str, str]:
    """The entries whose table passed the check of the import in ``table-drafts.json`` of the check ``a21-probe``
    (``drafts``: ``dataset_id``, ``href``, ``queue``, ``check``), each with the address of that table; the first step of
    the check ``a21-import`` takes exactly these (B2, Otto 22.12.2026). :class:`ValueError` for a file of another shape;
    the message names no entry and no address."""
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError(f"{path.name} is not readable ({type(error).__name__})") from None
    drafts = document.get("drafts") if isinstance(document, dict) else None
    if not isinstance(drafts, list):
        raise ValueError(f"{path.name} has no list of drafts of a21-probe")
    chosen: dict[str, str] = {}
    for item in drafts:
        if not isinstance(item, dict) or item.get("check") != "ok" or item.get("queue") is not True:
            continue
        dataset_id, href = item.get("dataset_id"), str(item.get("href") or "").strip()
        if isinstance(dataset_id, str) and dataset_id and href.startswith("https://"):
            chosen[dataset_id] = href
    return chosen


def _parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m earthx.discovery.display_run",
                                     description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run", action="store_true", help="check and count, then roll back; no file")
    parser.add_argument("--json", type=Path, default=None, help="also write the numbers as JSON (harvest cycle)")
    parser.add_argument("--approvals", type=Path, default=DISPLAY_APPROVALS_DIR, help="the folder of the files")
    parser.add_argument("--day", type=date.fromisoformat, default=None, help="the day of the run (default: today)")
    parser.add_argument("--minutes", type=float, default=None, help="budget of this run (else display_rules.yaml)")
    parser.add_argument("--max-per-profile", type=int, default=None,
                        help="at most this many entries per profile in this run (below per_run of the profile)")
    parser.add_argument("--info-only", action="store_true",
                        help="only the step info: ask the visible map services for GetFeatureInfo (A13)")
    parser.add_argument("--tables-only", action="store_true",
                        help="only tables and table blocks, nothing stacked (the check a21-import, A21c)")
    parser.add_argument("--checks-only", action="store_true",
                        help="with --tables-only: probe no new entry, only check the due table blocks")
    parser.add_argument("--from-drafts", type=Path, default=None,
                        help="with --tables-only: exactly the tables that passed in table-drafts.json of a21-probe")
    args = parser.parse_args(argv)
    if args.info_only and args.tables_only:
        parser.error("--info-only and --tables-only exclude each other")
    if args.checks_only and not args.tables_only:
        parser.error("--checks-only goes only with --tables-only")
    if args.from_drafts is not None and (not args.tables_only or args.checks_only):
        parser.error("--from-drafts goes only with --tables-only, without --checks-only")
    return args


@stoppable
def main(argv: list[str] | None = None) -> int:
    args = _parse_args(sys.argv[1:] if argv is None else argv)
    configure_logging()
    day = args.day or date.today()
    if args.minutes is not None and not 0 < args.minutes <= 24 * 60:
        print("display check failed: --minutes lies above 0 and at most 1440", file=sys.stderr)
        return 1
    if args.max_per_profile is not None and not 1 <= args.max_per_profile <= 100_000:
        print("display check failed: --max-per-profile lies between 1 and 100000", file=sys.stderr)
        return 1
    try:
        user_agent_from_env()
        rules = read_display_rules()
        profiles = read_display_profiles()
        sources = read_sources()
        licences = load_licences(sources)
        countries = {source_id: source.country for source_id, source in sources.items()}
        blocked = load_blocked()
        steering = load_steering(CATALOG_DIR / "onboarding.yaml", today=day)
        hosts = registry().host_limits
        chosen = chosen_drafts(args.from_drafts) if args.from_drafts is not None else None
    except (ValueError, ConfigError, EntryFileError) as error:
        print(f"display check failed: {error}", file=sys.stderr)
        return 1
    if chosen is not None:
        if not chosen:
            print(f"display check failed: {args.from_drafts.name} names no table that passed the check of the import",
                  file=sys.stderr)
            return 1
        by_host = Counter(_host(href) for href in chosen.values())
        print(f"Genau die {len(chosen)} Tabellen, die in der Probe bestanden: "
              + ", ".join(f"{host} {n}" for host, n in sorted(by_host.items())), flush=True)
    try:
        with psycopg.connect(autocommit=True) as conn:
            before = guard_pauses(conn)
            run = run_display(conn, rules=rules, profiles=profiles, terms=licences.terms, blocked=blocked,
                              steering=steering, hosts=hosts, approvals=args.approvals, day=day,
                              dry_run=args.dry_run, minutes=args.minutes, max_per_profile=args.max_per_profile,
                              info_only=args.info_only, countries=countries, tables_only=args.tables_only,
                              checks_only=args.checks_only, chosen=chosen)
            after = guard_pauses(conn)
            run.guard = (after, after - before)
    except psycopg.Error as error:
        # Only the kind: the text of a database error can quote a row of foreign content.
        print(f"display check failed: database error {type(error).__name__}", file=sys.stderr)
        return 1
    except EntryFileError as error:
        print(f"display check failed: {error}", file=sys.stderr)
        return 1
    if args.json is not None:
        args.json.write_text(json.dumps(run_numbers(run), ensure_ascii=False, default=str), encoding="utf-8")
    print(summary_text(run))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
