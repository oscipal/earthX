"""The display queue of a harvest run: which published listed entries get a probe of their display form next
(adr/0039 §8.3, §8.5; A2 plan §4).

Derived, no second list: a published entry with a resource a display profile recognises, a licence whose class allows
that kind (``catalog.display``), and no display block of that art yet (A23: an entry has a block and a check for each
art, ``map``, ``vector`` and ``raster``; a map image does not keep the vector of the same entry out). A run takes one
block of an entry: of several arts that could go, the one checked longest ago; the others wait for the next run,
without a note. It leaves the queue where its resource is only ``http``, names a user, password or key, or lies behind
an account; its format needs a proprietary SDK; a line of ``blocked.yaml`` names it, its publisher, its source or the
host of the resource; Otto holds it or sends it ``way: listed``; or its last note or failure is younger than
``retry_days``, or came ``max_attempts`` times (then only ``pin`` brings it back: abort rule 17 wants a new version,
which only a probe could tell).
A profile without a probe
recognises and counts only (abort rule 16); an entry of several raster files of one profile stops as ``many_files``
(A14 F5).
A table (A21c) goes only where :class:`~earthx.catalog.table_scope.TableScope` lets it: its title names a level with a
built boundary set in the country of its source; an entry hidden as ``not_geodata`` is read for its table alone, and only
of a statistics office. Of several tables of an entry the first in the order CSV, XLSX, PX, JSON-stat is probed, the
next two of the same host after it where it gets a note.

Order: ``pin``, then the cost of the form (map image, vector file, raster, vector service), the categories in turn,
the oldest approval first; per profile at most its amount per run, and per host at most what its spacing fits into the
budget of a run, at most ``max_per_host`` (A3 F10). Hosts that share an address share that amount too, handed out to
its hosts in turn (Takt je Adresse §3.6). What is left waits for the next run, without a note. Entries with a block
are not here: the step checks those again by rotation. Only codes and numbers leave this module; never an address or a
title.
"""

from __future__ import annotations

from collections import Counter, defaultdict, deque
from collections.abc import Collection, Hashable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
from typing import Any

import psycopg

from earthx.catalog.display import DisplayKind, DisplayRules
from earthx.catalog.display_profiles import DisplayProfile, format_token, recognise
from earthx.catalog.display_store import grant_of_ref
from earthx.catalog.display_tiles import Bounds
from earthx.catalog.licences import LicenceTerm
from earthx.catalog.listed import BlockRule, BlockScope
from earthx.catalog.table_scope import TableScope
from earthx.discovery.feature_capabilities import entry_resource, service_key, service_kind
from earthx.discovery.steering import Steering
from earthx.gateway import host_of

__all__ = ["REQUESTS_PER_ENTRY", "DisplayCandidate", "DisplayQueue", "ListedRow", "build_display_queue", "host_cap",
           "licence_class_of", "queue_hosts", "read_rows", "service_counts", "service_entries", "table_rank",
           "UNRANKED"]

#: The requests a map service costs at first: capabilities, the overview (A3b), three tiles inside, one outside, one
#: legend, one query of ``GetFeatureInfo`` (A13; Otto 03.12.2026: 8 instead of 7).
REQUESTS_PER_ENTRY = 8
#: The spacing of a probe on a host without a line in ``hosts.yaml`` (adr/0039 §8.6).
PROBE_INTERVAL_S = 1.0
#: The table resources of one entry probed in one run at most, one after the other (A21 plan §8.1, F11).
TABLES_PER_ENTRY = 3
#: The order in which the table resources of an entry are tried (F11): CSV, XLSX, PX, JSON-stat; within a format, as the
#: entry lists them.
_TABLE_ORDER = {"CSV": 0, "TSV": 0, "XLSX": 1, "PX": 2, "PCAXIS": 2, "JSONSTAT": 3, "JSON": 3}
_TABLE_MEDIA = {"text/csv": 0, "application/csv": 0, "text/tab-separated-values": 0,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": 1, "text/x-pc-axis": 2,
                "application/x-pc-axis": 2, "application/json": 3}
_TABLE_EXTENSION = {".csv": 0, ".tsv": 0, ".xlsx": 1, ".px": 2, ".json": 3}
#: The rank of a resource that is no table by format, media type or extension: after every table.
UNRANKED = 4
#: The profile of feature services, whose probe chooses a type with the keys of the entry (A24 §6.1); the same name as
#: ``display_vector.SERVICE``, which imports this module.
SERVICE = "vector-service"


def host_cap(rules: DisplayRules, interval_s: float | None = None, requests: int = REQUESTS_PER_ENTRY) -> int:
    """How many entries of one host a run takes (A3 F10): what fits into ``budget_minutes`` at the host's spacing and
    ``requests`` each (:data:`REQUESTS_PER_ENTRY` unless the step says otherwise), at most ``max_per_host``, at least
    one."""
    spacing = max(PROBE_INTERVAL_S, interval_s or 0.0)
    return max(1, min(rules.max_per_host, int(rules.budget_minutes * 60 / (requests * spacing))))


def queue_hosts(
    rows: Iterable[ListedRow], blocked_hosts: Collection[str] = (), profiles: Mapping[str, DisplayProfile] | None = None
) -> frozenset[str]:
    """The hosts of the resources that have no block of their art yet, but not those ``blocked.yaml`` names: the hosts
    a run may plan by address before it knows which entries it takes (a superset, resolved once per run); of an entry
    hidden as ``not_geodata`` only its tables (A21c). Without ``profiles`` the art of a resource is not known, and an
    entry counts when it has no block at all."""
    found = {
        _host(r.get("href")) for row in rows for r in row.resources
        if (not row.has_block if profiles is None or row.arts is None
            else (p := recognise(r, profiles)) is not None and not row.has_block_of(p.kind.art)
            and (row.state == "published" or p.kind is DisplayKind.TABLE))
    }
    return frozenset(host for host in found if host is not None and host not in blocked_hosts)


@dataclass(frozen=True, slots=True)
class ArtState:
    """The last check and the block of one art of an entry (A23)."""

    outcome: str | None = None
    reason: str | None = None
    attempts: int = 0
    checked_at: datetime | None = None
    has_block: bool = False


@dataclass(frozen=True, slots=True)
class ListedRow:
    """A published listed entry as the display queue reads it, with its last check and whether it has a block."""

    dataset_id: str
    source_id: str
    source_key: str
    category: str | None
    publisher: str | None
    license_ref: str | None
    account: str | None
    approved_on: date | None
    resources: tuple[Mapping[str, Any], ...]
    outcome: str | None = None
    #: The code of the last check (``robots``: the host's robots.txt refused the probe; A3b F17).
    reason: str | None = None
    attempts: int = 0
    checked_at: datetime | None = None
    has_block: bool = False
    #: The entry's own extent and its basis, for abort rule 14 after the probe (``catalog.display_tiles.extent_mismatch``).
    footprint: Bounds | None = None
    extent_basis: str | None = None
    #: The last check and the block of each art the entry has either of (A23); the five fields above are then those of
    #: the art a candidate is made for. :func:`read_rows` always sets it. ``None`` is a row made by hand without a state
    #: per art (unit tests): the fields are those of the entry, whatever its resources are.
    arts: Mapping[str, ArtState] | None = None
    #: ``published``, or ``not_geodata`` for an entry hidden as no geodata whose table may still go (A21c, F1, F30).
    state: str = "published"
    #: What may name the type of a feature service (A24 §6.1, F8): the title and keywords of the entry, the identifier
    #: and the landing page of its find (``earthx_record_state``) and its source page; handed to the probe with the
    #: resource, never logged. The title also gives the level of a table
    #: (:func:`~earthx.catalog.table_scope.level_of`, A21c).
    title: str | None = None
    keywords: tuple[str, ...] = ()
    identifier: str | None = None
    links: tuple[str, ...] = ()

    def has_block_of(self, art: str | None) -> bool:
        """Whether the entry has a block of ``art`` (any block where the row carries no state per art)."""
        return self.has_block if self.arts is None or art is None else art in self.arts and self.arts[art].has_block


@dataclass(frozen=True, slots=True)
class DisplayCandidate:
    """An entry with a recognised form: the profile and resource a probe takes, or why it stops."""

    row: ListedRow
    profile: DisplayProfile
    licence_class: str
    resource: Mapping[str, Any] | None = None
    stop: str | None = None
    #: The next table resources of the entry on the same host, probed in turn where ``resource`` gets a note (plan §8.1,
    #: F11: at most three per entry and run).
    more: tuple[Mapping[str, Any], ...] = ()


@dataclass(slots=True)
class DisplayQueue:
    due: list[DisplayCandidate] = field(default_factory=list)
    #: Could go, but its profile has reached its amount for this run.
    later: list[DisplayCandidate] = field(default_factory=list)
    stopped: list[DisplayCandidate] = field(default_factory=list)
    #: Blocks (one per entry and art) of a recognised form that already exist (checked by rotation).
    with_block: int = 0
    #: Tables of entries hidden as ``not_geodata`` the queue leaves out, by code of :meth:`TableScope.stop` (A21c).
    tables_outside: Counter[str] = field(default_factory=Counter)
    #: Per host, the tables the queue leaves out because the host's robots.txt refused us and is unchanged (A21c F39).
    tables_robots: Counter[str] = field(default_factory=Counter)

    def numbers(self) -> dict[str, Any]:
        """The queue as counts for the files of a run: per profile and licence class, per stop and profile."""
        recognised: Counter[tuple[str, str]] = Counter()
        for candidate in (*self.due, *self.later, *self.stopped):
            recognised[(candidate.profile.name, candidate.licence_class)] += 1
        stops: Counter[tuple[str, str]] = Counter((c.stop or "", c.profile.name) for c in self.stopped)
        return {
            "recognised": [[p, k, n] for (p, k), n in sorted(recognised.items())],
            "stops": [[s, p, n] for (s, p), n in sorted(stops.items())],
            "due": dict(sorted(Counter(c.profile.name for c in self.due).items())),
            "later": dict(sorted(Counter(c.profile.name for c in self.later).items())),
            "with_block": self.with_block,
            "tables_outside": dict(sorted(self.tables_outside.items())),
            "tables_robots": dict(sorted(self.tables_robots.items())),
        }


_ROWS = """
    SELECT e.dataset_id, e.source_id, e.source_key, e.category, e.publisher, e.license_ref, e.account, e.approved_on,
           e.content -> 'earthx:distributions', ST_XMin(e.footprint), ST_YMin(e.footprint), ST_XMax(e.footprint),
           ST_YMax(e.footprint), e.extent_basis, e.state, e.content ->> 'title', e.content -> 'keywords',
           s.extracted ->> 'identifier', s.extracted ->> 'landing_url', e.content -> 'earthx:listing' ->> 'source_url'
    FROM public.earthx_listed_entry e
    LEFT JOIN public.earthx_record_state s ON s.source_id = e.source_id AND s.source_key = e.source_key
    WHERE e.state IN ('published', 'not_geodata') AND jsonb_typeof(e.content -> 'earthx:distributions') = 'array'
      AND jsonb_array_length(e.content -> 'earthx:distributions') > 0
    ORDER BY e.dataset_id
"""

#: The check and the block of each art, of the entries that have either (migration ``058``).
_ARTS = """
    SELECT coalesce(c.dataset_id, d.dataset_id), coalesce(c.art, d.art), c.outcome, c.reason, c.attempts, c.checked_at,
           d.dataset_id IS NOT NULL
    FROM public.earthx_display_check c
    FULL JOIN public.earthx_listed_display d ON d.dataset_id = c.dataset_id AND d.art = c.art
"""


def read_rows(conn: psycopg.Connection) -> list[ListedRow]:
    """Every published entry with at least one resource, and every one hidden as ``not_geodata`` (only its table may go,
    A21c), with the last display check and the block of each art (``arts``; an entry without either has none, ``{}``),
    its title, keywords, the identifier and landing page of its find (A24 F2, F8: joined from ``earthx_record_state``,
    no migration) and its source page."""
    with conn.cursor() as cur:
        cur.execute(_ARTS)
        states: dict[str, dict[str, ArtState]] = defaultdict(dict)
        for dataset_id, art, outcome, reason, attempts, checked_at, has_block in cur.fetchall():
            states[dataset_id][art] = ArtState(outcome, reason, attempts or 0, checked_at, has_block)
        cur.execute(_ROWS)
        rows = cur.fetchall()
    listed = []
    for row in rows:
        own = states.get(row[0], {})
        listed.append(ListedRow(
            dataset_id=row[0], source_id=row[1], source_key=row[2], category=row[3], publisher=row[4],
            license_ref=row[5], account=row[6], approved_on=row[7],
            resources=tuple(r for r in row[8] if isinstance(r, Mapping)),
            has_block=any(state.has_block for state in own.values()),
            footprint=None if None in row[9:13] else (row[9], row[10], row[11], row[12]), extent_basis=row[13],
            arts=own, state=row[14], title=row[15], identifier=row[17],
            links=tuple(link for link in (row[18], row[19]) if isinstance(link, str)),
            keywords=tuple(word for word in row[16] if isinstance(word, str)) if isinstance(row[16], list) else (),
        ))
    return listed


def _class(license_ref: str | None, terms: Mapping[str, LicenceTerm]) -> str:
    if not license_ref:
        return "none"
    classes = [term.licence_class if (term := terms.get(ref)) else None for ref in license_ref.split("+")]
    return "unknown" if None in classes else "+".join(sorted(set(c for c in classes if c)))


#: The class of the licences of an entry as the run counts it (``K1``, ``K2+K3``, ``unknown``, ``none``).
licence_class_of = _class


def _host(href: object) -> str | None:
    if not isinstance(href, str):
        return None
    try:
        return host_of(href.strip()) or None
    except ValueError:
        return None


#: Parts of a query that carry a secret: such an address is behind a key (abort rule 2), whatever its value.
_SECRET_KEYS = frozenset({"token", "access_token", "apikey", "api_key", "key", "auth", "password", "sig", "signature"})


def _https(resource: Mapping[str, Any]) -> bool:
    href = resource.get("href")
    return isinstance(href, str) and href.strip().lower().startswith("https://")


def _open(resource: Mapping[str, Any]) -> bool:
    """No user or password in the address and no key in its query (abort rule 2: login, key or token)."""
    href = str(resource.get("href") or "").strip()
    authority = href.split("://", 1)[-1].split("/", 1)[0].split("?", 1)[0].split("#", 1)[0]
    query = href.split("#", 1)[0].partition("?")[2]
    keys = {pair.partition("=")[0].strip().lower() for pair in query.split("&")}
    return "@" not in authority and not keys & _SECRET_KEYS


def _service_address(row: ListedRow, profiles: Mapping[str, DisplayProfile]) -> str | None:
    """The service (:func:`~earthx.discovery.feature_capabilities.service_key`) of the first feature service of an
    entry; ``None`` without one. Any such entry counts, open or not, on a blocked host or not: an entry the queue does
    not take is still an entry the types of the service may belong to (F10)."""
    for resource in row.resources:
        profile = recognise(resource, profiles)
        if profile is None or profile.name != SERVICE:
            continue
        href = str(resource.get("href") or "").strip()
        return service_key(href, service_kind(href, format_token(resource.get("format"))) == "oapif")
    return None


def service_counts(
    rows: Iterable[ListedRow], profiles: Mapping[str, DisplayProfile]
) -> tuple[dict[str, str], Counter[str]]:
    """The service of each entry's first feature service, and per service how many published entries have it (A24b
    §10.1)."""
    address = {row.dataset_id: found for row in rows if (found := _service_address(row, profiles))}
    return address, Counter(address.values())


def service_entries(rows: Iterable[ListedRow], profiles: Mapping[str, DisplayProfile]) -> dict[str, int]:
    """Per entry with a feature service, how many published entries have the same service for their first one (A24b
    §10.1): a block of all its types needs exactly one, or a ``MetadataURL`` all types share. Counted from the rows the
    queue reads anyway; the step hands the number to the recheck of a block too (F10)."""
    address, counts = service_counts(rows, profiles)
    return {dataset_id: counts[found] for dataset_id, found in address.items()}


def _blocks(line: BlockRule, row: ListedRow) -> bool:
    """A line of ``blocked.yaml`` for the entry itself, its publisher or its source; the hosts of its resources are
    checked per resource. Applied here too, so that a line works before the next ``catalog-load``."""
    if line.scope is BlockScope.ENTRY:
        return (line.source_id, line.source_key) == (row.source_id, row.source_key)
    if line.scope is BlockScope.PUBLISHER:
        return (line.source_id, line.publisher) == (row.source_id, row.publisher)
    return line.scope is BlockScope.SOURCE and line.source_id == row.source_id


def _refused(row: ListedRow) -> bool:
    return row.outcome == "noted" and row.reason == "robots"


def _waits(row: ListedRow, rules: DisplayRules, now: datetime) -> str | None:
    """Why the last note or failure keeps the entry out of this run (adr/0039 §8.3, abort rule 17)."""
    if row.outcome not in ("noted", "failed") or row.checked_at is None:
        return None
    if _refused(row):
        # A refusal of robots.txt waits for its robots.txt to change, not for days, and counts no attempt (A3b F17).
        return None
    if row.attempts >= rules.max_attempts:
        # Abort rule 17: after that only with a new version of the source, which only a probe could tell; the
        # entry stays out until its check row goes (a full entry, a tombstone) or Otto pins it.
        return "attempts"
    if row.checked_at > now - timedelta(days=rules.retry_days):
        return "waiting"
    return None


def _decide(
    row: ListedRow,
    found: list[tuple[DisplayProfile, Mapping[str, Any]]],
    *,
    terms: Mapping[str, LicenceTerm],
    rules: DisplayRules,
    blocked: Sequence[BlockRule],
    steering: Steering,
    probes: Collection[str],
    now: datetime,
    robots_known: Collection[str] = (),
    entries: int | None = None,
) -> DisplayCandidate:
    cheapest = min(found, key=lambda pair: (pair[0].cost, pair[0].name))[0]
    licence_class = _class(row.license_ref, terms)

    def stop(code: str, profile: DisplayProfile = cheapest) -> DisplayCandidate:
        return DisplayCandidate(row, profile, licence_class, stop=code)

    blocked_hosts = frozenset(line.host for line in blocked if line.scope is BlockScope.HOST and line.host)
    grant = grant_of_ref(row.license_ref, terms, rules) if row.license_ref else None
    if grant is None or grant.tier is None:
        return stop("display_licence")
    tier = grant.tier
    steps: list[tuple[str, Any]] = [
        ("display_form", lambda p, r: tier.allows(p.kind)),
        ("proprietary", lambda p, r: format_token(r.get("format")) not in p.proprietary),
        ("http_only", lambda p, r: _https(r)),
        ("credentials", lambda p, r: _open(r)),
        ("blocked_host", lambda p, r: _host(r.get("href")) not in blocked_hosts),
    ]
    for code, keep in steps:
        found = [(p, r) for p, r in found if keep(p, r)]
        if not found:
            return stop(code)
    if row.account not in (None, "none"):
        return stop("account")
    if any(_blocks(line, row) for line in blocked):
        return stop("blocked")
    if row.dataset_id in steering.held:
        return stop("hold")
    if steering.way.get(row.dataset_id) == "listed":
        return stop("way_listed")
    if row.dataset_id not in steering.pin and (why := _waits(row, rules, now)) is not None:
        return stop(why)
    ready = [(p, r) for p, r in found if p.name in probes]
    if not ready:
        return stop("display_probe", min(found, key=lambda pair: (pair[0].cost, pair[0].name))[0])
    profile, resource = min(ready, key=lambda pair: (pair[0].cost, pair[0].name))
    if profile.kind is DisplayKind.RASTER and len({str(r.get("href") or "").strip() for p, r in ready if p is profile}) > 1:
        # An entry of several raster files waits for a mosaic (A14 F5, Otto 03.12.2026: A14f); counted, not probed.
        return stop("many_files", profile)
    if _refused(row) and row.dataset_id not in steering.pin and _host(resource.get("href")) in robots_known:
        # The robots.txt that refused it is the one the host still has: it is not asked again (A3b F17).
        return stop("robots_known", profile)
    more: tuple[Mapping[str, Any], ...] = ()
    if profile.kind is DisplayKind.TABLE:
        host = _host(resource.get("href"))
        if host in robots_known and row.dataset_id not in steering.pin:
            # A host whose robots.txt refused us gives no table while that robots.txt stands (A21c F39): its tables
            # sit under the same paths, and each would only be refused and stay due.
            return DisplayCandidate(row, profile, licence_class, resource=resource, stop="robots_host")
        seen = {str(resource.get("href")).strip()}
        rest = []
        for p, r in ready:
            href = str(r.get("href") or "").strip()
            if p is profile and href not in seen and _host(href) == host:
                seen.add(href)
                rest.append(r)
        more = tuple(rest[:TABLES_PER_ENTRY - 1])
    if profile.name == SERVICE:
        # The keys of the entry that may name the type of the service (A24 §6.1), and the entries at it (A24b §10.1).
        resource = entry_resource(resource, row.title, row.keywords, row.identifier, row.links, entries)
    return DisplayCandidate(row, profile, licence_class, resource=resource, more=more)


def _by_art(
    row: ListedRow, found: list[tuple[DisplayProfile, Mapping[str, Any]]]
) -> list[tuple[str | None, list[tuple[DisplayProfile, Mapping[str, Any]]]]]:
    """The recognised resources of an entry by the art of their profile; for a row that carries no state per art, all
    of them under ``None`` but its tables, which go their own way (A21c)."""
    if row.arts is None:
        tables = [pair for pair in found if pair[0].kind is DisplayKind.TABLE]
        rest = [pair for pair in found if pair[0].kind is not DisplayKind.TABLE]
        return [(art, group) for art, group in ((None, rest), (DisplayKind.TABLE.art, tables)) if group]
    groups: dict[str, list[tuple[DisplayProfile, Mapping[str, Any]]]] = defaultdict(list)
    for pair in found:
        groups[pair[0].kind.art].append(pair)
    return sorted(groups.items())


def table_rank(resource: Mapping[str, Any]) -> int:
    """The place of a table resource in the order of F11, by its format, else its media type, else its extension."""
    if (rank := _TABLE_ORDER.get(format_token(resource.get("format")))) is not None:
        return rank
    media = str(resource.get("media_type") or "").split(";", 1)[0].strip().lower()
    if (rank := _TABLE_MEDIA.get(media)) is not None:
        return rank
    path = str(resource.get("href") or "").split("#", 1)[0].split("?", 1)[0].lower()
    return next((rank for ext, rank in _TABLE_EXTENSION.items() if path.endswith(ext)), UNRANKED)


def _in_turn(candidates: Sequence[DisplayCandidate]) -> list[DisplayCandidate]:
    """Per cost, the categories in turn (the one with the oldest approval first), the oldest approval first in each."""
    ordered: list[DisplayCandidate] = []

    def age(c: DisplayCandidate) -> tuple[date, str]:
        return c.row.approved_on or date.max, c.row.dataset_id

    for cost in sorted({c.profile.cost for c in candidates}):
        groups: dict[str, list[DisplayCandidate]] = defaultdict(list)
        for candidate in sorted((c for c in candidates if c.profile.cost == cost), key=age):
            groups[candidate.row.category or ""].append(candidate)
        queues = sorted(groups.values(), key=lambda group: age(group[0]))
        while any(queues):
            for group in queues:
                if group:
                    ordered.append(group.pop(0))
    return ordered


def _in_turn_of_hosts(
    ordered: Sequence[DisplayCandidate], address_of: Mapping[str, Hashable | None]
) -> list[DisplayCandidate]:
    """``ordered`` with the entries of each address handed out to its hosts in turn: the places the address's entries
    hold in the order stay, the entries on them change, so that the first host of the order does not take the whole
    amount of the address (Takt je Adresse §3.6)."""
    places: dict[Hashable, list[int]] = defaultdict(list)
    for index, candidate in enumerate(ordered):
        if (group := address_of.get(_host(candidate.resource.get("href") if candidate.resource else None) or "")) is not None:
            places[group].append(index)
    result = list(ordered)
    for positions in places.values():
        by_host: dict[str, deque[DisplayCandidate]] = {}
        for index in positions:
            candidate = ordered[index]
            by_host.setdefault(_host(candidate.resource.get("href")) or "", deque()).append(candidate)  # type: ignore[union-attr]
        turn: list[DisplayCandidate] = []
        while any(by_host.values()):
            turn += [queue.popleft() for queue in by_host.values() if queue]
        for index, candidate in zip(positions, turn, strict=True):
            result[index] = candidate
    return result


def build_display_queue(
    rows: Iterable[ListedRow],
    *,
    profiles: Mapping[str, DisplayProfile],
    terms: Mapping[str, LicenceTerm],
    rules: DisplayRules,
    blocked: Sequence[BlockRule],
    steering: Steering,
    probes: Collection[str],
    now: datetime,
    host_intervals: Mapping[str, float] | None = None,
    robots_known: Collection[str] = (),
    address_of: Mapping[str, Hashable | None] | None = None,
    tables: TableScope | None = None,
) -> DisplayQueue:
    """The queue of one run from the published entries (:func:`read_rows`); ``host_intervals`` are the spacings of
    ``hosts.yaml``, for the amount per host; ``robots_known`` the hosts whose robots.txt is still the one that refused
    (A3b F17): an entry it refused stops there (``robots_known``), and every table at such a host (``robots_host``,
    counted per host in ``tables_robots``, A21c F39). ``address_of`` names the address each host
    shares with others (``None``: it stands alone): the hosts of one address together take what fits into the budget
    at the spacing of one host (:func:`host_cap`), as the gateway lets them send no more than one host would.
    ``tables`` says which tables go (A21c, :class:`~earthx.catalog.table_scope.TableScope`; without it none): a table
    of a published entry that does not stops with its code, one of an entry hidden as ``not_geodata`` is only counted
    (``tables_outside``), like the other resources of such an entry, which the queue never takes."""
    queue = DisplayQueue()
    scope = tables or TableScope()
    ready: list[DisplayCandidate] = []
    rows = list(rows)
    entries = service_entries(rows, profiles)
    for row in rows:
        found = [(p, r) for r in row.resources if (p := recognise(r, profiles)) is not None]
        if row.state != "published":
            found = [(p, r) for p, r in found if p.kind is DisplayKind.TABLE]
        if not found:
            continue
        candidates: list[DisplayCandidate] = []
        for art, group in _by_art(row, found):
            if row.has_block_of(art):
                queue.with_block += 1
                if scope.chosen is not None and row.dataset_id in scope.chosen and group[0][0].kind is DisplayKind.TABLE:
                    queue.tables_outside["chosen_with_block"] += 1
                continue
            if group[0][0].kind is DisplayKind.TABLE:
                if (why := scope.stop(row.state, row.source_id, row.publisher, row.title)) is not None:
                    if row.state == "published":
                        candidates.append(DisplayCandidate(row, group[0][0], _class(row.license_ref, terms), stop=why))
                    else:
                        queue.tables_outside[why] += 1
                    continue
                if scope.chosen is not None:
                    # the check a21-import takes only the tables it names, each by its address; the others are
                    # counted, not stopped, so that no block remembers them (B2)
                    href = scope.chosen.get(row.dataset_id)
                    group = [pair for pair in group if str(pair[1].get("href") or "").strip() == href]
                    if not group:
                        queue.tables_outside["not_chosen" if href is None else "chosen_gone"] += 1
                        continue
                group = sorted(group, key=lambda pair: table_rank(pair[1]))
            state = ArtState() if row.arts is None or art is None else row.arts.get(art, ArtState())
            candidates.append(_decide(
                row if row.arts is None else replace(
                    row, outcome=state.outcome, reason=state.reason, attempts=state.attempts,
                    checked_at=state.checked_at),
                group, terms=terms, rules=rules, blocked=blocked, steering=steering, probes=probes, now=now,
                robots_known=robots_known, entries=entries.get(row.dataset_id)))
        queue.stopped.extend(c for c in candidates if c.stop)
        queue.tables_robots.update(_host(c.resource.get("href")) or "" for c in candidates
                                   if c.stop == "robots_host" and c.resource is not None)
        # A run takes one block of an entry (A23): the art checked longest ago (never checked first, then the cheaper
        # profile), so a source that never answers does not keep the other art of its entry out; the others come at
        # the next run.
        could = sorted((c for c in candidates if not c.stop),
                       key=lambda c: (c.row.checked_at or datetime.min.replace(tzinfo=UTC), c.profile.cost,
                                      c.profile.name))
        ready.extend(could[:1])
        queue.later.extend(could[1:])
    by_id = {c.row.dataset_id: c for c in ready}
    first = [by_id.pop(i) for i in steering.pin if i in by_id]
    taken: Counter[str] = Counter()
    per_host: Counter[str] = Counter()
    per_address: Counter[Hashable] = Counter()
    intervals = host_intervals or {}
    groups = address_of or {}
    rest = _in_turn(list(by_id.values()))
    ordered = first + (_in_turn_of_hosts(rest, groups) if groups else rest)  # a pinned entry keeps its place
    for candidate in ordered:
        host = _host(candidate.resource.get("href") if candidate.resource else None) or ""
        group = groups.get(host)
        if (taken[candidate.profile.name] < candidate.profile.per_run
                and per_host[host] < host_cap(rules, intervals.get(host))
                and (group is None or per_address[group] < host_cap(rules))):
            taken[candidate.profile.name] += 1
            per_host[host] += 1
            if group is not None:
                per_address[group] += 1
            queue.due.append(candidate)
        else:
            queue.later.append(candidate)
    return queue
