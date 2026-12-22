"""The shared turn, places and breaker per host for the supervisors of the children that read sources (M5-37, M6-26).

The rules are the functions of migrations 022 and 023, the same that ``earthx.catalog.source_hosts`` calls for
`materialize` and the harvester: `jobs` may import neither `catalog` nor `gateway` (architekturplan.md 3.1), so it
calls them itself, synchronously, on the supervisor's own connection in autocommit. The numbers of the breaker and of a
place are the same as there; a test holds both modules together.

Nothing here reaches a source: the child reads, and asks the supervisor for each turn over its pipe (B9). The runs of
the users, the pyramid build and the copies of the display way speak the same messages (:func:`take_turn_message`).

**Address and Crawl-delay (M6-26 §2.5):** a copy of the display way names the address its request connects to. For a
host without a line of its own (Takt je Adresse §3.3) the turn and a place of that address are taken too, under its key
``addr:…`` and in the order of `gateway` (§3.1, F17): the place of the host before the address's, the turns of address
and host in turn until one is free at once after the other was waited for. The key goes to the functions unchanged and
into no log line. A ``Crawl-delay`` the child read (up to 30 s) spaces the host's next turn in Postgres, which every instance waits for,
and this copy's later ones; another copy reads ``robots.txt`` itself.

**Failed connections (M6-26, M6-30 F5 = 1):** a turn that ended without a connection counts towards the guard of every
instance under ``out:failed`` (migration 053), as `gateway` counts its own; the supervisor never asks the guard whether
to go on, so the guard's pause holds back no job.
"""

from __future__ import annotations

import ipaddress
import logging
import math
import random
import time
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

import psycopg

__all__ = [
    "ADDRESS_KEY_PREFIX",
    "BREAKER_THRESHOLD",
    "FAILED_CONNECTION_KINDS",
    "FAILED_CONNECTS_KEY",
    "HEARTBEAT_S",
    "LEASE_TERM_S",
    "MAX_CRAWL_DELAY_S",
    "MAX_PAUSE_S",
    "MAX_RETRY_AFTER_S",
    "PAUSE_S",
    "FailedConnects",
    "HostTurns",
    "SourceHosts",
    "TurnKeeper",
    "display_turns",
    "is_address_key",
    "keeps_address_turn",
    "take_turn_message",
]

LOGGER = logging.getLogger("earthx.jobs")

#: As in ``earthx.catalog.source_hosts`` (J3; Otto, 16.11.2026).
BREAKER_THRESHOLD = 3
PAUSE_S = 300.0
MAX_PAUSE_S = 3600.0
MAX_RETRY_AFTER_S = 600.0
LEASE_TERM_S = 30.0
HEARTBEAT_S = 10.0
#: A pyramid build waits out a pause (J4): any turn within this is taken.
BUILD_MAX_WAIT_S = 2 * MAX_PAUSE_S
#: The wait before asking again for a place when all are held, drawn between these bounds.
PLACE_POLL_S = (0.25, 1.0)
#: The key and the kinds of `gateway`'s guard (``earthx.gateway.guard``), which `jobs` may not import; a test holds them
#: together.
FAILED_CONNECTS_KEY = "out:failed"
FAILED_CONNECTION_KINDS = frozenset({"connect_timeout", "refused", "unreachable"})
#: The longest ``Retry-After`` a child may pass on, and the most requests of one turn, whatever its kind.
_MAX_SECONDS = 86400.0
#: The longest ``Crawl-delay`` a host's turn keeps, as ``gateway.client.MAX_CRAWL_DELAY_S``; a longer one is cut to it.
MAX_CRAWL_DELAY_S = 30.0
#: The prefix of an address's key, as ``gateway.coordinator.ADDRESS_KEY_PREFIX``; a test holds them together.
ADDRESS_KEY_PREFIX = "addr:"

_RESERVE = "SELECT public.earthx_source_reserve(%s, %s, %s)"
_PAUSE_LEFT = "SELECT public.earthx_source_pause_left(%s)"
_REPORT = "SELECT opened, recovered, pause_s FROM public.earthx_source_report(%s, %s, %s, %s, %s, %s)"
_ACQUIRE = "SELECT public.earthx_source_acquire(%s, %s, %s, %s)"
_RENEW = "SELECT public.earthx_source_renew(%s, %s, %s, %s)"
_RELEASE = "SELECT public.earthx_source_release(%s, %s, %s)"
_ACCOUNT = "SELECT public.earthx_source_account(%s, %s, %s)"
_COUNT = "SELECT counted, opened FROM public.earthx_source_count(%s, NULL, %s, %s, %s)"


@dataclass(frozen=True, slots=True)
class HostTurns:
    """What a pyramid build may take of one host: places at once and the spacing between two requests."""

    connections: int
    interval_s: float

    def __post_init__(self) -> None:
        if isinstance(self.connections, bool) or not isinstance(self.connections, int) or self.connections < 1:
            raise ValueError("a cap of places is a whole number, 1 or more")
        if math.isnan(self.interval_s) or not 0 <= self.interval_s <= 300:
            raise ValueError("an interval per host lies between 0 and 300 seconds")


@dataclass(frozen=True, slots=True)
class FailedConnects:
    """The limits of the guard's failed connections (``failed_connects`` of ``source_guard.yaml``) as plain data."""

    max: int
    window_s: float
    pause_s: float


def display_turns(limits: Mapping[str, HostTurns], host: str, spacing_s: float) -> HostTurns:
    """What a copy of the display way may take of ``host``: one place, and the longer of its own spacing and the line
    of the host (or its nearest parent) in ``hosts.yaml`` (M6-26 F5)."""
    limit = _nearest(limits, host)
    return HostTurns(1, spacing_s if limit is None else max(spacing_s, limit.interval_s))


def keeps_address_turn(limits: Mapping[str, HostTurns], separate: frozenset[str], host: str) -> bool:
    """Whether a copy from ``host`` also keeps the turn of its address (Takt je Adresse §3.3): the host has no line in
    ``hosts.yaml`` (nor a parent with one) and is neither in ``address_separate`` nor a subdomain of one there."""
    return _nearest(limits, host) is None and not any(host == s or host.endswith("." + s) for s in separate)


def _nearest(limits: Mapping[str, HostTurns], host: str) -> HostTurns | None:
    labels = host.split(".")
    for start in range(len(labels) - 1):
        limit = limits.get(".".join(labels[start:]))
        if limit is not None:
            return limit
    return None


class SourceHosts:
    """The calls of the supervisor, one statement each, on a connection in autocommit."""

    def __init__(self, conn: psycopg.Connection) -> None:
        if not conn.autocommit:
            raise ValueError("the shared turns need a connection in autocommit")
        self._conn = conn

    def reserve(self, host: str, interval_s: float, max_wait_s: float) -> float:
        """Seconds until the host's next turn, taken unless further than ``max_wait_s`` off."""
        return max(0.0, self._one(_RESERVE, (host, float(interval_s), float(max_wait_s))))

    def pause_left(self, host: str) -> float:
        return self._one(_PAUSE_LEFT, (host,))

    def account(self, host: str, interval_s: float, requests: int) -> None:
        """Charge the requests GDAL made for one file to the host's turn (migration 023)."""
        self._one(_ACCOUNT, (host, float(interval_s), int(requests)))

    def report(self, host: str, *, failed: bool, retry_after_s: float | None = None) -> tuple[bool, bool, float]:
        """``(opened, recovered, pause_s)``: whether this failure paused the host, or this success ended a pause."""
        retry_after = 0.0 if retry_after_s is None or math.isnan(retry_after_s) else float(retry_after_s)
        row = self._row(
            _REPORT,
            (
                host,
                bool(failed),
                min(max(retry_after, 0.0), MAX_RETRY_AFTER_S),
                BREAKER_THRESHOLD,
                PAUSE_S,
                MAX_PAUSE_S,
            ),
        )
        return bool(row[0]), bool(row[1]), float(row[2])

    def count_failed(self, limits: FailedConnects) -> tuple[int, bool]:
        """One failed connection under the guard's key: how many lie in its window, and whether this one paused it."""
        counted, opened = self._row(_COUNT, (FAILED_CONNECTS_KEY, limits.window_s, limits.max, limits.pause_s))
        return int(counted), bool(opened)

    def acquire(self, host: str, cap: int, holder: uuid.UUID) -> int | None:
        """One of the host's ``cap`` places for :data:`LEASE_TERM_S`, its number; ``None`` while all are held."""
        return self._one(_ACQUIRE, (host, cap, holder, LEASE_TERM_S))

    def renew(self, host: str, slot: int, holder: uuid.UUID) -> bool:
        return bool(self._one(_RENEW, (host, slot, holder, LEASE_TERM_S)))

    def release(self, host: str, slot: int, holder: uuid.UUID) -> None:
        self._one(_RELEASE, (host, slot, holder))

    def _one(self, sql: str, params: tuple[Any, ...]) -> Any:
        return self._row(sql, params)[0]

    def _row(self, sql: str, params: tuple[Any, ...]) -> tuple[Any, ...]:
        row = self._conn.execute(sql, params).fetchone()
        if row is None:
            raise psycopg.DataError("a function of migrations 022 or 023 returned no row")
        return row


def is_address_key(key: object) -> bool:
    """Whether ``key`` is the key of an address in its one spelling (``addr:`` and the address as :mod:`ipaddress`
    writes it), as ``gateway.check_address_key`` checks it."""
    if not isinstance(key, str) or not key.startswith(ADDRESS_KEY_PREFIX):
        return False
    try:
        return str(ipaddress.ip_address(key[len(ADDRESS_KEY_PREFIX):])) == key[len(ADDRESS_KEY_PREFIX):]
    except ValueError:
        return False


class TurnKeeper:
    """The turn of the one file a child reads at a time: asked for, waited for without blocking, held, then charged.

    The supervisor's loop calls :meth:`ask` on ``("pace", host)``, :meth:`step` whenever :meth:`due_in` says (it is
    ``True`` once the child may start: the supervisor sends ``("go",)``), and :meth:`account` on ``("account", …)``.
    While a turn is asked for and not yet given the child waits on the supervisor and is not stalled (:attr:`waiting`);
    once it reads, it is. :meth:`close` gives back a place still held when the child ends. A message out of order is a
    ``ValueError``. ``clock`` and ``draw`` are seams for tests.

    With ``group_addresses`` a turn asked for with the key of an address also takes the address's turn and a place of it,
    with the host's cap and spacing (module doc); without, an address is not used. A host with no line is refused. A
    turn asked for ``until`` a moment of
    ``clock`` is :attr:`missed` once it lies beyond it (the end of a run's time, M6-26 F2); without one a turn further
    off than :data:`BUILD_MAX_WAIT_S` is asked for again then, as a pyramid build waits out a pause.
    """

    def __init__(
        self,
        hosts: SourceHosts,
        limits: Mapping[str, HostTurns],
        *,
        clock: Callable[[], float] = time.monotonic,
        draw: Callable[[float, float], float] = random.uniform,
        failed_connects: FailedConnects | None = None,
        group_addresses: bool = False,
    ) -> None:
        self._hosts = hosts
        self._limits = limits
        self._failed_connects = failed_connects
        self._group_addresses = group_addresses
        self._address: str | None = None
        self._address_slot: int | None = None
        #: The keys whose turns are taken in turn (the address first), the next one, how many were taken for this read,
        #: and whether they are good now (the read may go on to its places once ``_due`` comes).
        self._keys: tuple[str, ...] = ()
        self._next = 0
        self._reserved = 0
        self._ready = False
        #: The ``Crawl-delay`` each host asked the child for, as far as it read one.
        self._crawl: dict[str, float] = {}
        self._until: float | None = None
        self._clock = clock
        self._draw = draw
        self._host: str | None = None
        self._limit: HostTurns | None = None
        self._due = 0.0
        self._taken = False
        self._slot: int | None = None
        self._holder = uuid.uuid4()
        self._renewed = 0.0
        self._lost = False

    @property
    def missed(self) -> bool:
        """The turn asked for lies beyond its ``until``: the child would wait past the time it has."""
        return self.waiting and self._until is not None and not self._taken

    @property
    def waiting(self) -> bool:
        """A turn is asked for and not yet given: the child waits on the supervisor."""
        return self._host is not None and not self._placed

    @property
    def _placed(self) -> bool:
        return self._slot is not None and (self._address is None or self._address_slot is not None)

    def holdup(self) -> str | None:
        """What keeps a turn asked for from being given, as a code (B4): ``pause`` (the host or its address rests after
        failures or a ``Retry-After``), ``turn`` (the spacing or ``Crawl-delay`` of the host or its address puts it
        later), ``place`` (all places of the host are held), ``address`` (all of its address); ``None`` with no turn
        waiting. One query per key for the pause, only when asked."""
        if not self.waiting:
            return None
        if any(self._hosts.pause_left(key) > 0 for key in self._keys):
            return "pause"
        if not self._ready or self._clock() < self._due and self._slot is None and not self._taken:
            return "turn"
        return "place" if self._slot is None else "address"

    def limit_for(self, host: str) -> HostTurns | None:
        """The limits of ``host`` or of its nearest parent, as the gateway's allowlist matches a subdomain."""
        return _nearest(self._limits, host)

    def ask(self, host: str, *, address: str | None = None, until: float | None = None) -> None:
        """Take the host's next turn, and its address's where this keeper groups; ``ValueError`` for a host the child may
        not read, a key that is no address's or a turn already under way."""
        if self._host is not None:
            raise ValueError("the child asked for a turn while another is under way")
        limit = self.limit_for(host)
        if limit is None:
            raise ValueError("the child asked for a turn on a host it does not read")
        if address is not None and not is_address_key(address):
            raise ValueError("the child named an address that is no address's key")
        self._host, self._limit, self._holder, self._lost, self._until = host, limit, uuid.uuid4(), False, until
        self._address = address if self._group_addresses else None
        self._start(self._clock())

    def due_in(self) -> float | None:
        """Seconds until :meth:`step` has something to do, ``None`` with no turn asked for or held."""
        if self._host is None:
            return None
        if self._placed:
            return None if self._lost else max(0.0, self._renewed + HEARTBEAT_S - self._clock())
        return max(0.0, self._due - self._clock())

    def step(self) -> bool:
        """Renew a held place, or, once the turn is due and no pause runs, take a place: ``True`` when the child may go."""
        if self._host is None or self._limit is None:
            return False
        now = self._clock()
        if self._placed:
            if not self._lost and now - self._renewed >= HEARTBEAT_S:
                self._renewed = now
                if not self._renew_places():
                    self._lost = True
                    LOGGER.warning("source place lost", extra={"host": self._host})
            return False
        if now < self._due:
            return False
        if self.missed:
            return False
        if self._slot is None and not self._ready:
            if self._taken:
                self._take_turns(now)
            else:
                self._start(now)
            return False
        if not self._taken or any(self._hosts.pause_left(key) > 0 for key in self._keys):
            # A pause began, or the turn was further off than a build waits: a turn of its own after it, not the old one,
            # so that the first request after a pause is one probe and not every turn handed out before it.
            self._start(now)
            return False
        if self._slot is None:
            self._slot = self._hosts.acquire(self._host, self._limit.connections, self._holder)
        if self._slot is not None and self._address is not None and self._address_slot is None:
            # The host's place first, then the address's (as ``gateway.ReadSlots``), and both or neither: a host's place
            # held while the address is waited for would not be renewed and could run out to another holder, and a
            # pause in between would leave it held for a turn taken afresh.
            self._address_slot = self._hosts.acquire(self._address, self._limit.connections, self._holder)
            if self._address_slot is None:
                self._give_back(self._host, self._slot)
                self._slot = None
        if not self._placed:
            self._due = now + self._draw(*PLACE_POLL_S)
            return False
        self._renewed = now
        return True

    def _renew_places(self) -> bool:
        assert self._host is not None and self._slot is not None
        held = self._hosts.renew(self._host, self._slot, self._holder)
        if self._address is not None and self._address_slot is not None:
            held = self._hosts.renew(self._address, self._address_slot, self._holder) and held
        return held

    def account(
        self,
        host: str,
        requests: int,
        failed: bool,
        retry_after: float | None,
        kind: str | None = None,
        *,
        address_failed: bool | None = None,
        crawl_delay: float | None = None,
    ) -> None:
        """Charge the read's requests, tell the breakers how it ended, count a failed connection, give the places back.

        A read that sent nothing (GDAL answered from its cache) and did not fail tells the breaker nothing: the host was
        not asked, and a success would end a pause another instance opened. ``kind`` is how a read without a connection
        failed; one of :data:`FAILED_CONNECTION_KINDS` counts for the guard, with one line when it pauses it. The
        address of a grouped turn is charged with the host's spacing and told ``address_failed`` (``None``: an end it
        neither counts nor resets on). ``crawl_delay`` (at most :data:`MAX_CRAWL_DELAY_S`) stretches this turn of the
        host and its later ones.
        """
        if host != self._host or not self._placed or self._limit is None:
            raise ValueError("the child accounted for a turn it was not given")
        if crawl_delay is not None:
            self._crawl[host] = max(self._crawl.get(host, 0.0), min(float(crawl_delay), MAX_CRAWL_DELAY_S))
        self._hosts.account(host, self._own_interval(), requests)
        if requests > 0 or failed:
            opened, recovered, pause_s = self._hosts.report(host, failed=failed, retry_after_s=retry_after)
            if opened:
                LOGGER.warning("source host paused", extra={"host": host, "pause_s": round(pause_s)})
            elif recovered:
                LOGGER.info("source host answers again", extra={"host": host})
        if self._address is not None:
            self._account_address(host, requests, address_failed, retry_after)
        if kind in FAILED_CONNECTION_KINDS and self._failed_connects is not None:
            limits = self._failed_connects
            counted, opened = self._hosts.count_failed(limits)
            if opened:
                LOGGER.warning(
                    "source guard tripped",
                    extra={"guard_failed": counted, "guard_window_s": limits.window_s, "guard_pause_s": limits.pause_s},
                )
        self.close()

    def _account_address(self, host: str, requests: int, failed: bool | None, retry_after: float | None) -> None:
        """The address's share of a grouped turn; a line about it names the host whose read it was, never the address."""
        assert self._address is not None and self._limit is not None
        self._hosts.account(self._address, self._limit.interval_s, requests)
        if failed is None or not (requests > 0 or failed):
            return
        opened, recovered, pause_s = self._hosts.report(self._address, failed=failed, retry_after_s=retry_after)
        if opened:
            LOGGER.warning("source address paused", extra={"host": host, "pause_s": round(pause_s)})
        elif recovered:
            LOGGER.info("source address answers again", extra={"host": host})

    def close(self) -> None:
        """Give back the places still held and forget the turn; a database that fails here is logged, a place runs out."""
        host, slot, address, address_slot = self._host, self._slot, self._address, self._address_slot
        self._host, self._slot, self._limit, self._address, self._address_slot = None, None, None, None, None
        self._keys, self._ready = (), False
        for key, held in ((address, address_slot), (host, slot)):
            if key is not None and held is not None:
                self._give_back(key, held, host=host)

    def _give_back(self, key: str, slot: int, *, host: str | None = None) -> None:
        """Give one place back; a line about a failure names the host, never an address."""
        try:
            self._hosts.release(key, slot, self._holder)
        except psycopg.Error as error:
            LOGGER.warning("source place not given back", extra={"host": host or key, "error": type(error).__name__})

    def _own_interval(self) -> float:
        """The host's spacing: its line's, or the longer ``Crawl-delay`` it asked for."""
        assert self._host is not None and self._limit is not None
        return max(self._limit.interval_s, self._crawl.get(self._host, 0.0))

    def _start(self, now: float) -> None:
        """Take the turns of this read afresh: the address's first, where there is one, then the host's."""
        assert self._host is not None
        self._keys = (self._address, self._host) if self._address is not None else (self._host,)
        self._next, self._reserved, self._ready = 0, 0, False
        self._take_turns(now)

    def _take_turns(self, now: float) -> None:
        """Take the next key's turn. A turn free at once after another was waited for, or the only key's, lets the read
        go on to its places; one further off is waited for and then the other key's taken (``gateway.Gateway._space``),
        so that a turn of the host is never used long after it came (a pause or its ``Crawl-delay`` in between)."""
        assert self._host is not None and self._limit is not None
        most = BUILD_MAX_WAIT_S if self._until is None else max(0.0, self._until - now)
        while True:
            key = self._keys[self._next]
            interval = self._own_interval() if key == self._host else self._limit.interval_s
            wait = self._hosts.reserve(key, interval, most)
            self._next = (self._next + 1) % len(self._keys)
            self._reserved += 1
            self._taken = wait <= most
            self._due = now + min(wait, most)
            if len(self._keys) == 1 or (wait <= 0 and self._reserved > 1):
                # The only key's turn, or one free at once after the other's was taken: on to the places when it comes.
                self._ready = True
                return
            if wait > 0:
                # Waited for: the other key's turn is taken once this one comes (``step``).
                return


def take_turn_message(turns: TurnKeeper, message: tuple[Any, ...], *, max_requests: int, until: float | None = None) -> bool:
    """Answer ``("pace", host[, address])`` or ``("account", host, requests, failed, retry_after[, kind[,
    address_failed, crawl_delay]])``; ``False`` for any other message. One of these of the wrong shape, a host the child
    may not read, a key that is no address's or a turn out of order is a ``ValueError``: the numbers go to the database,
    and a child that asks for what it was not given must not hold a place."""
    if not message or message[0] not in ("pace", "account"):
        return False
    if message[0] == "pace" and len(message) in (2, 3) and isinstance(message[1], str):
        address = message[2] if len(message) == 3 else None
        if address is None:
            turns.ask(message[1], until=until)
        else:
            turns.ask(message[1], address=address, until=until)
        return True
    if message[0] == "account" and len(message) in (5, 6, 8):
        host, requests, failed, retry_after = message[1:5]
        kind = message[5] if len(message) >= 6 else None
        address_failed, crawl_delay = message[6:8] if len(message) == 8 else (None, None)
        if (
            isinstance(host, str)
            and isinstance(requests, int) and not isinstance(requests, bool) and 0 <= requests <= max_requests
            and isinstance(failed, bool)
            and (retry_after is None or _seconds(retry_after))
            and (kind is None or kind in FAILED_CONNECTION_KINDS)
            and (address_failed is None or isinstance(address_failed, bool))
            and (crawl_delay is None or _seconds(crawl_delay))
        ):  # fmt: skip
            asked = None if retry_after is None else float(retry_after)
            if len(message) == 8:
                turns.account(host, requests, failed, asked, kind, address_failed=address_failed,
                              crawl_delay=None if crawl_delay is None else float(crawl_delay))
            else:
                turns.account(host, requests, failed, asked, kind)
            return True
    raise ValueError("a message about a turn of the wrong shape")


def _seconds(value: object) -> bool:
    """A ``Retry-After`` a child may pass on: a finite number of seconds, 0 or more, not a bool."""
    return isinstance(value, (int, float)) and not isinstance(value, bool) and 0 <= value < _MAX_SECONDS
