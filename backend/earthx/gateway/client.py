"""The only code that fetches.

Every request is cleared by :func:`check_url` first, and it is the cleared
address the client connects to — the name is not resolved a second time, so
nothing can move between the check and the connection. The hostname still
carries the TLS handshake: it goes out as SNI and as the ``Host`` header, and
the certificate is therefore verified against the name, not the address
(``httpcore`` passes ``sni_hostname`` on as ``server_hostname``).

Each host has a connection pool of its own. A pool keys its connections by the address it connects to, and many hosts
share one address (a provider that serves the sites of many towns): a connection opened with the name of one host as
SNI would carry the next host's request, and the server answers ``421 Misdirected Request`` (Otto's trial run of A3,
30.11.2026). Should a ``421`` come all the same, the host gets a fresh pool and the request is sent once more; it is
not counted as a failure of the host.

Redirects are followed here, not by ``httpx``, because every hop has to pass
the same check (KLAERUNGEN B8) — that is the point where ``pystac_client``
fails (adr/0005 §3.8). One exception to the allowlist: a ``robots.txt`` that
redirects is followed up to five hops to any host (RFC 9309 §2.3.1.2; Otto, A3
F12, 30.11.2026), each hop over ``https`` to a public address like every other,
and only to read the rules; nothing of it goes to a caller.

Takt je Adresse (``docs/plans/querschnitt/takt-je-adresse.md`` §3): for a host the policy groups, the address the
request connects to is a second step next to the host, never in its place. Each attempt keeps the host's places and
turn as before and then the address's, with the host's own cap and interval; ``Crawl-delay`` stays the host's. The
address goes to no log line, output or message: its key only to the coordinator, and to the caller of
:meth:`Gateway.address_of` as a value that prints nothing.
"""

from __future__ import annotations

import asyncio
import errno
import functools
import json
import logging
import random
import re
import ssl
import threading
import time
from collections import Counter, defaultdict
from collections.abc import Awaitable, Callable, Iterator, Mapping
from contextlib import AbstractAsyncContextManager, contextmanager, nullcontext
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, cast
from urllib.parse import urlencode

import httpx

from earthx.gateway import day_key
from earthx.gateway.checks import CheckedUrl, check_url
from earthx.gateway.coordinator import MAX_SHARED_WAIT_S, HostCoordinator, address_key
from earthx.gateway.errors import (
    AddressBusy,
    AddressRejected,
    GuardClosed,
    HostBlocked,
    HostBusy,
    HostResting,
    NameNotResolved,
    NetResting,
    ResponseTooLarge,
    RobotsDisallowed,
    SourcesStopped,
    TooManyRedirects,
    UpstreamError,
    UpstreamTimeout,
    UpstreamUnreachable,
    UrlRejected,
    UrlTooLong,
)
from earthx.gateway.guard import (
    FAILED_CONNECTION_KINDS,
    FAILED_CONNECTS_KEY,
    NEW_ADDRESSES_KEY,
    Admission,
    GuardCoordinator,
    GuardLimits,
    net_key,
)
from earthx.gateway.policy import KIND_CODE, PROBE_CA_FILE_ENV, Policy, host_of, inspect_url, product_token
from earthx.gateway.resolver import resolve_host
from earthx.gateway.robots import ROBOTS_PATH, RobotsRules, describe, robots_fingerprint
from earthx.gateway.sigv4 import SIGNED_HEADER_NAMES, S3Signing
from earthx.gateway.slots import ReadSlots

LOGGER = logging.getLogger("earthx.gateway")

#: What a request is for, as a caller names it (``capabilities``, ``tile`` …), logged with each attempt; never more than
#: a short code, so no address, id or AOI can travel in it (A3b). Without one, the line names the way of the policy (QS-4).
_KIND: ContextVar[str | None] = ContextVar("gateway_kind", default=None)


@contextmanager
def _named(kind: str | None) -> Iterator[None]:
    """Name the requests within as ``kind`` in their log lines."""
    if kind is not None and not KIND_CODE.fullmatch(kind):
        raise ValueError("kind is a short code of lower-case letters")
    token = _KIND.set(kind)
    try:
        yield
    finally:
        _KIND.reset(token)


_NO_WAIT: ContextVar[bool] = ContextVar("gateway_no_wait", default=False)


@contextmanager
def without_waiting() -> Iterator[None]:
    """Within the block, a request to a host with an interval of its own in the policy waits neither for its turn nor
    for a place: if either is not free at once it raises :class:`HostBusy`, sent and booked nothing (M5-47, Otto
    20.12.2026: a search never waits for a paced source). Every other host is asked as before."""
    token = _NO_WAIT.set(True)
    try:
        yield
    finally:
        _NO_WAIT.reset(token)


_NEW_CONNECTION: ContextVar[bool] = ContextVar("gateway_new_connection", default=False)


@contextmanager
def on_a_new_connection() -> Iterator[None]:
    """Within the block, every attempt goes over a connection of its own, opened for it and closed after it, never one of
    the host's pool (M5-47 plan §3.11, H22, H24: a key a provider does not know yet on one connection may be known on
    the next). Allowlist, resolved address, places and log line stay those of any request."""
    token = _NEW_CONNECTION.set(True)
    try:
        yield
    finally:
        _NEW_CONNECTION.reset(token)


RETRY_STATUS = frozenset({429, 502, 503, 504})
# What a shared breaker counts as a failure of the host besides no answer at all (M5-37 §4.1): every other answer is one.
FAILURE_STATUS = frozenset({429, 500, 502, 503, 504})
# What counts for the breaker of an address (Takt je Adresse §3.4, F4 = 1): only what tells of the server, besides no
# connection and no answer in time. A 500 is one site's fault and counts for its host alone; nor does a failed TLS
# handshake, which is about one name's certificate.
ADDRESS_FAILURE_STATUS = frozenset({429, 502, 503, 504})
REDIRECT_STATUS = frozenset({301, 302, 303, 307, 308})
#: A connection that carried another host's name (module doc): ours to fix, never the host's failure.
MISDIRECTED_STATUS = 421
MAX_ATTEMPTS = 3
BACKOFF_S = (0.5, 1.0, 2.0)
MAX_RETRY_AFTER_S = 10.0
EXCERPT_CHARS = 500
#: Of the error answer to a request with a key, only the S3 code is read, from this many bytes (M5-46 plan §3.2, G6).
_CODE_BYTES = 4096
# No XML parser for an answer of a source: a plain match of the one element, so no entity can expand.
_S3_CODE = re.compile(rb"<Code>([A-Za-z]{1,64})</Code>")
#: RFC 9309 §2.3.1.2: a crawler follows at least five redirects of a robots.txt.
MAX_ROBOTS_REDIRECTS = 5
# RFC 9309 §2.4: a robots.txt is cached for at most 24 hours.
ROBOTS_MAX_AGE_S = 24 * 3600.0
# A Crawl-delay above this lets the host rest for the run instead of stalling it (M5-18 F5).
MAX_CRAWL_DELAY_S = 30.0
#: How often a grouped request takes the turns of host and address again before it ends as ``AddressBusy`` (``_space``).
_MAX_TURN_ROUNDS = 4
#: What a grouped request may wait for its turns in all, as long as a host's turn and pause together could take before.
_MAX_GROUPED_WAIT_S = 2 * MAX_SHARED_WAIT_S
#: While a body is read, the stop is asked at most this often (M6-31): an answer being read ends within about as long.
_HALT_EVERY_S = 1.0
#: A first attempt that waits for the pause of the guard asks again at least this often (M6-30), and the stop with it.
_GUARD_POLL_S = 5.0


@dataclass(frozen=True)
class GatewayResponse:
    """What a source answered, with ``httpx`` left behind the seam."""

    status_code: int
    headers: Mapping[str, str]
    content: bytes
    #: Seconds from sending the request to the end of the body, without the waits for spacing and turns.
    elapsed_s: float = 0.0
    #: The bytes :meth:`Gateway.download` wrote to its file; ``content`` stays empty there.
    streamed_bytes: int = 0
    #: ``content`` is only the head of a longer body: :meth:`Gateway.get` with ``first_bytes`` stopped reading there.
    truncated: bool = False
    #: The address that answered, after the redirects the gateway followed (M5-67: a link check needs to see where a
    #: link lands). Empty where a response was built by hand.
    url: str = ""

    def json(self) -> Any:
        return json.loads(self.content)


@dataclass(frozen=True)
class AddressGroup:
    """The address a grouped host's requests go to (:meth:`Gateway.address_of`), to compare and count hosts by. Prints
    nothing of the address: a run plans with it and never writes it (Takt je Adresse §3.6, §3.8). ``repr`` hides it,
    ``dataclasses.asdict``, ``vars`` and ``pickle`` do not: such a value never goes into an output."""

    _key: str = field(repr=False)

    @property
    def coordinator_key(self) -> str:
        """The key the turn and places of the address are kept under (:func:`address_key`): only for a child that asks
        its supervisor for them over its pipe (M6-26 §2.5), which hands it to the database as it is. Never logged."""
        return self._key


#: The hosts this process saw on each address it grouped by, for ``gateway_address_hosts``; in memory only.
_ADDRESS_HOSTS: defaultdict[str, set[str]] = defaultdict(set)
_ADDRESS_HOSTS_LOCK = threading.Lock()


#: Past this many addresses the count starts afresh, so that a long-running process does not grow with every address
#: DNS ever gave it.
_MAX_ADDRESSES_COUNTED = 4096


def _hosts_on(key: str, host: str) -> int:
    with _ADDRESS_HOSTS_LOCK:
        if key not in _ADDRESS_HOSTS and len(_ADDRESS_HOSTS) >= _MAX_ADDRESSES_COUNTED:
            _ADDRESS_HOSTS.clear()
        seen = _ADDRESS_HOSTS[key]
        seen.add(host)
        return len(seen)


@dataclass(frozen=True)
class _Group:
    """The address of one hop of a grouped host: its key and how many hosts this process saw on it."""

    key: str
    hosts: int


@dataclass(frozen=True)
class _Head:
    """A 2xx body is read only up to ``max_bytes`` and then dropped (:meth:`Gateway.get` with ``first_bytes``)."""

    max_bytes: int


@dataclass(frozen=True)
class _Sink:
    """Where a 2xx body goes instead of memory (:meth:`Gateway.download`), and how much of it may."""

    path: Path
    max_bytes: int


def _causes(error: BaseException) -> Iterator[BaseException]:
    """``error`` and what it was raised from, a few steps down (httpx wraps httpcore, which wraps the socket's error)."""
    seen: BaseException | None = error
    for _ in range(8):
        if seen is None:
            return
        yield seen
        seen = seen.__cause__ or seen.__context__


def _refused(error: BaseException) -> bool:
    return isinstance(error, ConnectionRefusedError) or (
        isinstance(error, OSError) and error.errno == errno.ECONNREFUSED
    )


def _failure_kind(error: BaseException) -> str:
    """The ``gateway_error`` of an attempt that got no answer, without the text of the error (A3b, M6-30 V1).

    No connection: ``connect_timeout``, ``refused`` (the host said no), ``unreachable`` (any other failure to connect:
    no route, a reset during the connect); these the guard counts (:data:`FAILED_CONNECTION_KINDS`). With a connection:
    ``tls`` (a certificate or protocol of the host we do not take), ``read_timeout``, ``transport`` (dropped later).
    ``timeout`` is left for a write or pool timeout."""
    if isinstance(error, httpx.ConnectTimeout):
        return "connect_timeout"
    if isinstance(error, httpx.ReadTimeout):
        return "read_timeout"
    if isinstance(error, httpx.TimeoutException):
        return "timeout"
    causes = list(_causes(error))
    if any(isinstance(cause, ssl.SSLError) for cause in causes):
        return "tls"
    if isinstance(error, httpx.ConnectError):
        return "refused" if any(_refused(cause) for cause in causes) else "unreachable"
    return "transport"


def failed_connection_kind(error: BaseException) -> str | None:
    """How a request of a gateway (in a process that keeps no guard, the child of a job) got no connection: one of
    :data:`FAILED_CONNECTION_KINDS`, which its supervisor counts for the guard of every instance (M6-26), else ``None``.
    Reads the error and its causes, never its text."""
    seen: set[int] = set()
    current: BaseException | None = error
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        if isinstance(current, (httpx.TimeoutException, httpx.TransportError)):
            kind = _failure_kind(current)
            return kind if kind in FAILED_CONNECTION_KINDS else None
        current = current.__cause__ or current.__context__
    return None


def _resting_after(resting: HostResting, error: Exception) -> HostResting:
    """``resting`` with the failure of ``robots.txt`` as its cause, so that the supervisor of a job can tell a server that
    did not answer (M6-26: guard and breaker of the address) from one that refused; the text stays as it is."""
    resting.__cause__ = error
    return resting


def _retry_after_seconds(value: str | None) -> float | None:
    """A ``Retry-After`` in whole seconds, else ``None``: an HTTP date is not read, and only ASCII digits count
    (``"²".isdigit()`` is true, and a source may send any byte that httpx decodes as Latin-1)."""
    text = (value or "").strip()
    return float(text) if text.isascii() and text.isdigit() else None


def _dumps(payload: Any) -> bytes:
    """Serialize a JSON body here, where the ``json`` module is not shadowed."""
    return json.dumps(payload, separators=(",", ":")).encode("utf-8")


@functools.lru_cache(maxsize=2)
def probe_tls(path: str) -> ssl.SSLContext:
    """The TLS context for the hosts of the stack probe: their certificate is checked against ``path`` only, with the
    name checked as for any host (M5-46 G8). A file that cannot be read is an error naming the switch, not the path."""
    try:
        return ssl.create_default_context(cafile=path)
    except (OSError, ssl.SSLError):
        raise ValueError(f"{PROBE_CA_FILE_ENV}: the file cannot be read as a certificate") from None


class Gateway:
    """Fetches, and refuses. Holds no state that a restart would miss."""

    def __init__(
        self,
        policy: Policy,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        resolve: Callable[[str, int], tuple[str, ...]] = resolve_host,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        clock: Callable[[], float] = time.monotonic,
        slots: ReadSlots | None = None,
        coordinator: HostCoordinator | None = None,
        halt: Callable[[], bool] | None = None,
        guard: GuardLimits | None = None,
    ) -> None:
        if slots is not None and not slots.policy.allowed_hosts >= policy.allowed_hosts:
            raise ValueError("the slots must cover every host the policy allows")
        if guard is not None and not all(
            callable(getattr(coordinator, name, None)) for name in ("count", "admit", "mark")
        ):
            raise ValueError("the guard needs a coordinator that keeps it for every instance")
        if policy.probe_ca_file is not None:
            probe_tls(policy.probe_ca_file)  # a certificate of the probe that cannot be read stops the start
        self._policy = policy
        self._resolve = resolve
        self._sleep = sleep
        self._clock = clock
        # The per-host cap, not httpx's global pool limit: it is a rule about the source (adr/0005 §6). A process
        # hands in its one counter, shared with its GDAL readers (M5-36 §4.1); without it the cap is this object's.
        self._slots = ReadSlots(policy) if slots is None else slots
        # Spacing, places and breaker shared with every other instance that hands in the same kind (M5-37); without it,
        # spacing is this object's and the cap the counter's above.
        self._coordinator = coordinator
        # The immediate stop of the server (M6-31), handed in by the shell that knows where it lies; asked before every
        # attempt and hop, after every wait and, at most every _HALT_EVERY_S, while a body is read.
        self._halt = halt
        self._halt_asked = float("-inf")
        # The guard against the pattern of a scan (M6-30): its limits, the addresses this object knows the run has
        # reached and those that rest for the run, so that only a first attempt asks the coordinator.
        self._guard = guard
        self._guard_reached: set[str] = set()
        self._guard_resting: set[str] = set()
        # New addresses admitted whose first attempt is still to come: that attempt's line says so (gateway_first).
        self._guard_first: set[str] = set()
        self._guard_closed_told = False
        # The spacing per host (adr/0025 §6.2): the earliest start of the next request.
        self._spacing_locks: dict[str, asyncio.Lock] = {}
        self._next_start: dict[str, float] = {}
        # robots.txt per host, for this object's life and at most 24 h (M5-18 §3.3, A5).
        self._robots_locks: dict[str, asyncio.Lock] = {}
        self._robots: dict[str, tuple[float, RobotsRules | HostResting]] = {}
        self._crawl_delays: dict[str, float] = {}
        # SHA-256 of each robots.txt read with rules, so that a caller can tell a changed one (A3b F17).
        self._robots_fingerprints: dict[str, str] = {}
        #: Hosts where a robots.txt Disallow was waived by the policy's exception (a harvest report names it).
        self.robots_waived: set[str] = set()
        # The requests sent by (address, host, minute of the clock); only in memory, for a caller that counts the load on
        # one address (A13 F13). Never logged, stored or put into a message.
        self._load: Counter[tuple[str, str, int]] = Counter()
        self._transport = transport
        #: One pool per host, never shared between hosts (module doc).
        self._clients: dict[str, httpx.AsyncClient] = {}
        self._closed = False

    async def __aenter__(self) -> Gateway:
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.aclose()

    @property
    def is_closed(self) -> bool:
        return self._closed

    def _check_halt(self, *, reading: bool = False) -> None:
        """Raise :class:`SourcesStopped` when the stop is set; a stop that cannot be asked counts as set. While a body
        is read, at most once every ``_HALT_EVERY_S``."""
        if self._halt is None:
            return
        now = self._clock()
        if reading and now - self._halt_asked < _HALT_EVERY_S:
            return
        self._halt_asked = now
        try:
            stopped = self._halt()
        except Exception:  # noqa: BLE001 - a stop that cannot be read must not let requests through
            stopped = True
        if stopped:
            raise SourcesStopped

    def _client_for(self, host: str) -> httpx.AsyncClient:
        client = self._clients.get(host)
        if client is None:
            client = self._clients[host] = self._new_client(host)
        return client

    def _new_client(self, host: str) -> httpx.AsyncClient:
        probe_ca = self._policy.probe_ca_file if host in self._policy.probe_hosts else None
        return httpx.AsyncClient(
            transport=self._transport,
            # A host of the stack probe is verified against the probe's certificate alone (M5-46 G8); every other
            # host against the usual roots.
            verify=True if probe_ca is None else probe_tls(probe_ca),
            follow_redirects=False,
            timeout=httpx.Timeout(
                connect=self._policy.connect_timeout_s,
                read=self._policy.read_timeout_s,
                write=self._policy.connect_timeout_s,
                pool=self._policy.connect_timeout_s,
            ),
        )

    async def _fresh_pool(self, host: str) -> None:
        """Drop the host's pool, so that its next request opens a new connection (a ``421``)."""
        client = self._clients.pop(host, None)
        if client is not None and self._transport is None:
            await client.aclose()

    async def aclose(self) -> None:
        self._closed = True
        clients, self._clients = list(self._clients.values()), {}
        for client in clients:
            await client.aclose()

    def crawl_delay(self, host: str) -> float | None:
        """The Crawl-delay the robots.txt of ``host`` asked for, once this object has read it; ``None`` before or
        without one. The display step keeps a host that asks for a long one off the map (A3 F11)."""
        return self._crawl_delays.get(host.strip().lower().rstrip("."))

    def address_load(self) -> Mapping[tuple[str, str, int], int]:
        """The requests this object sent, by the address they went to, the host named and the minute (of its clock) they
        were sent in, retries included. Held in memory only, for a run that counts how many hosts and requests fall on
        one address (A13 F13, Otto 03.12.2026); the caller must not store or print the addresses."""
        return dict(self._load)

    def address_of(self, host: str, *, ungrouped: bool = False) -> AddressGroup | None:
        """The address a request to ``host`` would connect to now, for a run that plans per address (Takt je Adresse
        §3.6); ``None`` for a host the policy does not group, unless ``ungrouped`` (the child of a job, whose supervisor
        decides whether the address keeps a turn, M6-26 §2.5). The same resolver and check as a request, and nothing
        sent; refused for the same reasons (:class:`UrlRejected`, :class:`AddressRejected`)."""
        url = f"https://{host}/"
        if not ungrouped and not self._policy.groups_by_address(inspect_url(url, self._policy).host):
            return None  # a host with a line of its own is not resolved for this
        return AddressGroup(address_key(self._check(None, url, self._policy, 0).address))

    def robots_fingerprint(self, host: str) -> str | None:
        """SHA-256 (hex) of the robots.txt of ``host`` this object read, with our tokens (``robots.robots_fingerprint``);
        ``None`` before, or where it gave no rules (a 4xx allows all, an unreadable one lets the host rest). The display
        step remembers a refusing one (A3b F17)."""
        return self._robots_fingerprints.get(host.strip().lower().rstrip("."))

    async def read_robots(self, host: str) -> str | None:
        """Read the robots.txt of ``host`` as before any request to it (once per object, at most 24 h) and return its
        :meth:`robots_fingerprint`. Nothing else is asked of the host; it must be on the allowlist."""
        name = host.strip().lower().rstrip(".")
        try:
            await self._robots_for(name)
        except HostResting:
            return None
        return self.robots_fingerprint(name)

    async def get(
        self,
        url: str,
        *,
        params: Mapping[str, Any] | None = None,
        headers: Mapping[str, str] | None = None,
        retry: bool = True,
        kind: str | None = None,
        first_bytes: int | None = None,
        signing: S3Signing | None = None,
    ) -> GatewayResponse:
        """Fetch a URL, assembling the query string here.

        ``/aggregate`` at Earth Search takes no POST (adr/0004 §3.1), so an AOI
        has to survive as a query parameter — up to the length limit, which
        ``check_url`` enforces before anything is sent.

        ``retry=True`` by default, unlike ``post_json``: a plain GET is always
        safe to repeat. ``retry=False`` exists for a caller with its own budget
        for the request itself (M3-07a: the shared rate slot allows one send,
        not a retried one).

        ``kind`` names what the request is for in its log lines (``gateway_kind``), a short code such as ``tile``.

        ``first_bytes`` reads at most that many bytes of a 2xx body and closes the connection there, whatever the body's
        length (A14: a server that ignores ``Range`` sends a whole file of gigabytes); ``truncated`` says whether more
        followed. Any other body is read under the policy's limit as without it; ``first_bytes`` never raises it.

        ``signing`` signs the request with a user's key (M5-46 plan §3.2), but only the first hop, only to a host whose
        line in ``key_hosts`` names the same provider, and only a URL without query; anything else goes unsigned, with
        no error. An error answer to it carries no excerpt, only the S3 code (``UpstreamError.code``).
        """
        if first_bytes is not None and (isinstance(first_bytes, bool) or not isinstance(first_bytes, int)
                                        or not 0 < first_bytes <= self._policy.max_response_bytes):
            raise ValueError("first_bytes must be a positive integer within the policy's max_response_bytes")
        with _named(kind):
            return await self._send("GET", url, params=params, headers=headers, retry=retry, signing=signing,
                                    sink=None if first_bytes is None else _Head(first_bytes))

    async def head(
        self,
        url: str,
        *,
        headers: Mapping[str, str] | None = None,
        retry: bool = True,
        within: Policy | None = None,
        kind: str | None = None,
        signing: S3Signing | None = None,
    ) -> GatewayResponse:
        """``HEAD`` a URL: the headers only, ``content`` stays empty (M4-07b).

        The same road as :meth:`get` — ``check_url`` on every hop, the per-host cap,
        redirects followed here, a status from 400 up raised as
        :class:`UpstreamError`. The size limit of a body does not apply, because
        there is none: a ``Content-Length`` of a whole COG is what a ``HEAD`` is for.

        ``within`` narrows, never widens: every hop has to pass this policy's
        allowlist as well. The process's own policy names every dataset's hosts, and a
        caller that asks about one dataset's object must not take its answer from
        another's host after a redirect. ``signing`` as for :meth:`get`.
        """
        with _named(kind):
            return await self._send("HEAD", url, headers=headers, retry=retry, within=within, signing=signing)

    async def download(
        self,
        url: str,
        target: Path,
        *,
        max_bytes: int,
        headers: Mapping[str, str] | None = None,
        retry: bool = True,
        within: Policy | None = None,
        signing: S3Signing | None = None,
    ) -> GatewayResponse:
        """``GET`` a URL and stream a 2xx body to the file ``target`` instead of into memory.

        The same road as :meth:`get`: ``check_url`` on every hop, the allowlist, robots.txt, spacing and places, the
        breaker, redirects, the retry rules and the logging are the same code. ``within`` narrows as for :meth:`head`.

        ``max_bytes`` caps the body (a declared ``Content-Length`` above it is refused before a byte is read) and
        replaces ``policy.max_response_bytes`` for a 2xx body; any other body is still read into memory under that
        policy limit, so an :class:`UpstreamError` keeps its excerpt. The answer comes back with ``content=b""``.

        Every attempt starts the file afresh, a redirect's body is never written, and on any error the partial file
        is removed before the error goes on. A non-error answer that is not 2xx (a ``304``) leaves no file.
        ``signing`` as for :meth:`get`.
        """
        if isinstance(max_bytes, bool) or not isinstance(max_bytes, int) or max_bytes <= 0:
            raise ValueError("max_bytes must be a positive integer")
        try:
            return await self._send(
                "GET", url, headers=headers, retry=retry, within=within, sink=_Sink(Path(target), max_bytes),
                signing=signing,
            )
        except BaseException:
            Path(target).unlink(missing_ok=True)
            raise

    async def post_json(
        self,
        url: str,
        *,
        json: Any,
        headers: Mapping[str, str] | None = None,
        retry: bool = False,
    ) -> GatewayResponse:
        """POST a JSON body. Retried only if the caller says the call is safe to repeat."""
        body = _dumps(json)
        merged = {"content-type": "application/json", **(dict(headers) if headers else {})}
        return await self._send("POST", url, headers=merged, content=body, retry=retry)

    async def _send(
        self,
        method: str,
        url: str,
        *,
        params: Mapping[str, Any] | None = None,
        headers: Mapping[str, str] | None = None,
        content: bytes | None = None,
        retry: bool = True,
        within: Policy | None = None,
        robots: bool = True,
        robots_redirects: bool = False,
        sink: _Sink | _Head | None = None,
        signing: S3Signing | None = None,
    ) -> GatewayResponse:
        target = self._assemble(url, params)
        redirects = 0
        misdirected = False
        most = max(self._policy.max_redirects, MAX_ROBOTS_REDIRECTS) if robots_redirects else self._policy.max_redirects
        while True:
            self._check_halt()
            if within is not None:
                inspect_url(target, within)  # before anything is resolved
            policy = self._policy
            if robots_redirects and redirects:
                # A robots.txt that redirects elsewhere (module doc): this hop may reach its own host, and only it.
                try:
                    hop_host = host_of(target)
                except ValueError as error:
                    raise UrlRejected("robots.txt redirects to an address without a host") from error
                policy = replace(self._policy, allowed_hosts=frozenset({hop_host} if hop_host else ()))
            checked = self._check(method, target, policy, redirects)
            await self._admit(checked)
            if robots and self._policy.obey_robots:
                await self._check_robots(checked)
            group = self._group(checked)
            may_wait = not (_NO_WAIT.get() and self._policy.host_interval(checked.host) is not None)
            if not self._policy.allows_host(checked.host):
                slot: AbstractAsyncContextManager[object] = nullcontext()
            elif group is None:
                slot = self._slots.aslot(checked.host, wait=may_wait)
            else:
                slot = self._slots.aslot(checked.host, checked.address, wait=may_wait)
            cap = self._policy.connections_for(checked.host)
            asked = self._clock()
            sign = self._signing_for(checked, signing) if redirects == 0 else None
            async with slot, self._place(checked.host, cap), self._place(group.key if group else None, cap):
                response = await self._attempt(
                    method, checked, headers=headers, content=content, retry=retry, redirects=redirects, sink=sink,
                    group=group, waited=self._clock() - asked, signing=sign, may_wait=may_wait,
                )
            if response.status_code == MISDIRECTED_STATUS and not misdirected:
                # Our connection, not the host: once more on a fresh one (module doc).
                misdirected = True
                await self._fresh_pool(checked.host)
                continue
            if response.status_code not in REDIRECT_STATUS:
                if response.status_code >= 400 and (signing is not None or checked.host in self._policy.key_hosts):
                    # Nothing of what a source answers to a key goes into an error (M5-46 plan §3.2, G6).
                    raise UpstreamError(
                        response.status_code,
                        code=_s3_code(response.content),
                        retry_after=response.headers.get("retry-after"),
                    )
                if response.status_code >= 400:
                    raise UpstreamError(
                        response.status_code,
                        response.content[:EXCERPT_CHARS].decode(errors="replace"),
                        retry_after=response.headers.get("retry-after"),
                    )
                return replace(response, url=checked.url)
            location = response.headers.get("location")
            if not location:
                raise UpstreamError(response.status_code, "redirect without a location")
            redirects += 1
            if redirects > most:
                raise TooManyRedirects(most)
            target = str(httpx.URL(checked.url).join(location))
            if response.status_code in {301, 302, 303} and content is not None:
                # Following this would drop the body and ask a different question:
                # `POST /search` reduced to `GET /search` comes back as an unfiltered
                # default page, which the caller cannot tell from its own results
                # (found reviewing M1-06). 307 and 308 keep method and body, so they
                # are followed as before.
                raise UpstreamError(response.status_code, "redirect would drop the request body")

    def _signing_for(self, checked: CheckedUrl, signing: S3Signing | None) -> S3Signing | None:
        """``signing`` if this hop may carry it (M5-46 plan §3.2), else ``None``: the host's line in ``key_hosts`` names
        its provider, and the URL has no query (no presigned way, no listing). The caller learns nothing either way."""
        if signing is None or self._policy.key_hosts.get(checked.host) != signing.provider:
            return None
        return None if httpx.URL(checked.url).query else signing

    def _check(self, method: str | None, url: str, policy: Policy, redirects: int) -> CheckedUrl:
        """:func:`check_url` with this gateway's resolver; a name that does not resolve gets its log line (M6-30 V1):
        ``gateway_error = dns``, attempt 0, no status, nothing sent to the host."""
        started = time.monotonic()
        try:
            return check_url(url, policy, resolve=self._resolve)
        except NameNotResolved as error:
            self._line(method, error.host, url, started, 0, redirects, error="dns")
            raise

    async def _admit(self, checked: CheckedUrl) -> None:
        """Let an attempt at an address of a guarded host through the guard (M6-30 §2.6). In this order: an address that rests for the run after a failed connection is not asked
        (V3, :class:`HostResting`); a run closed to new addresses takes none (V2, :class:`GuardClosed`); while the
        guard pauses, a new address waits (V2); a network that rests takes no new address (V4, :class:`NetResting`);
        then the turns of the network (V4) and of all new addresses (V5), the longer first, and only then is the
        address marked as reached. A turn further off than its limit ends as :class:`AddressBusy`. Every wait asks the
        stop on the way. A known address passes; an unguarded request is not asked at all. The next attempt at a new
        address (often the one for its ``robots.txt``) is marked as the first in its line."""
        if self._guard is None or not self._policy.guards(checked.host):
            return
        key = address_key(checked.address)
        if key in self._guard_resting:
            raise HostResting("its address rests for the run after a failed connection", host=checked.host)
        if key in self._guard_reached:
            return
        coordinator = cast(GuardCoordinator, self._coordinator)
        guard = self._guard
        while True:
            answer = await coordinator.admit(key, guard=FAILED_CONNECTS_KEY, pauses=guard.pauses_per_run)
            if answer.state == Admission.KNOWN:
                self._guard_reached.add(key)
                return
            if answer.state == Admission.RESTING:
                self._guard_resting.add(key)
                raise HostResting("its address rests for the run after a failed connection", host=checked.host)
            if answer.state == Admission.CLOSED:
                if not self._guard_closed_told:
                    self._guard_closed_told = True
                    LOGGER.warning("source guard closed for the run", extra={"guard_pauses": guard.pauses_per_run})
                raise GuardClosed(host=checked.host)
            if answer.state == Admission.NEW:
                break
            # One step, then ask again: a pause that ends early (or a stop) is seen within _GUARD_POLL_S.
            await self._guard_wait(min(max(answer.wait_s, 0.1), _GUARD_POLL_S))
        net = net_key(checked.address)
        if await coordinator.pause_left(net) > 0:
            raise NetResting(host=checked.host)
        await self._guard_turn(net, guard.net_interval_s, guard.net_max_wait_s, host=checked.host)
        await self._guard_turn(NEW_ADDRESSES_KEY, guard.new_interval_s, guard.new_max_wait_s, host=checked.host)
        await coordinator.mark(key, resting=False)
        self._guard_reached.add(key)
        self._guard_first.add(key)

    def _take_first(self, checked: CheckedUrl) -> bool:
        """Whether this attempt is the first at a new address the guard admitted (once per address)."""
        if not self._guard_first:
            return False
        key = address_key(checked.address)
        if key not in self._guard_first:
            return False
        self._guard_first.discard(key)
        return True

    async def _guard_turn(self, key: str, interval: float, most: float, *, host: str) -> None:
        """Take the turn of a network or of all new addresses and wait for it; one further off than ``most`` is not
        taken, and the request waits for a later run (:class:`AddressBusy`)."""
        wait = await cast(GuardCoordinator, self._coordinator).reserve(key, interval, most)
        if wait > most:
            raise AddressBusy(host=host)
        await self._guard_wait(wait)

    async def _guard_wait(self, seconds: float) -> None:
        """Wait ``seconds`` for the guard in steps of at most :data:`_GUARD_POLL_S`, asking the stop after each."""
        left = max(seconds, 0.0)
        while left > 0:
            step = min(max(left, 0.1), _GUARD_POLL_S)
            await self._sleep(step)
            self._check_halt()
            left -= step

    async def _failed(self, checked: CheckedUrl, kind: str) -> bool:
        """What a failed connection does to the guard of every instance; whether the address now rests for the run.

        Every failed connection counts for the pause of V2, whatever the policy, with one line when it pauses. For a
        guarded host the address also rests for the run (V3, no further attempt) and counts once for its network,
        which rests past the limit (V4), with one line naming the host and the number of addresses. No line names an
        address or a network."""
        if self._guard is None or kind not in FAILED_CONNECTION_KINDS:
            return False
        coordinator = cast(GuardCoordinator, self._coordinator)
        guard = self._guard
        counted, opened = await coordinator.count(
            FAILED_CONNECTS_KEY, window_s=guard.failed_window_s, most=guard.failed_max, pause_s=guard.failed_pause_s
        )
        if opened:
            LOGGER.warning(
                "source guard tripped",
                extra={
                    "guard_failed": counted,
                    "guard_window_s": guard.failed_window_s,
                    "guard_pause_s": guard.failed_pause_s,
                },
            )
        if not self._policy.guards(checked.host):
            return False
        key = address_key(checked.address)
        self._guard_resting.add(key)
        await coordinator.mark(key, resting=True)
        LOGGER.info("source address rests for the run", extra={"host": checked.host})
        dead, net_opened = await coordinator.count(
            net_key(checked.address),
            member=key,
            window_s=guard.net_dead_window_s,
            most=guard.net_dead - 1,
            pause_s=guard.net_rest_s,
        )
        if net_opened:
            LOGGER.warning(
                "source net paused", extra={"host": checked.host, "net_addresses": dead, "pause_s": guard.net_rest_s}
            )
        return True

    async def _check_robots(self, checked: CheckedUrl) -> None:
        """Raise unless the host's robots.txt lets us fetch this path (RFC 9309), on every hop."""
        url = httpx.URL(checked.url)
        if url.path == ROBOTS_PATH:
            return
        rules = await self._robots_for(checked.host)
        target = url.raw_path.decode("ascii", errors="replace")
        refused = rules.refusal(target)
        if refused is None:
            return
        # A documented metadata API the source's file names (Otto, 18.11.2026): the Disallow is waived for its path
        # only; robots.txt was read all the same, so its Crawl-delay still spaces the requests.
        if self._policy.robots_waived(checked.host, url.path):
            self.robots_waived.add(checked.host)
            return
        whose, decided = refused
        raise RobotsDisallowed(host=checked.host, rule=(f"group:{whose}", *describe(decided)))

    async def _robots_for(self, host: str) -> RobotsRules:
        lock = self._robots_locks.setdefault(host, asyncio.Lock())
        async with lock:
            cached = self._robots.get(host)
            if cached is None or self._clock() - cached[0] >= ROBOTS_MAX_AGE_S:
                cached = (self._clock(), await self._fetch_robots(host))
                self._robots[host] = cached
                rules = cached[1]
                if isinstance(rules, RobotsRules) and rules.crawl_delay is not None:
                    self._crawl_delays[host] = rules.crawl_delay
        result = cached[1]
        if isinstance(result, HostResting):
            raise result
        return result

    async def _fetch_robots(self, host: str) -> RobotsRules | HostResting:
        """The rules, or why the host rests: 4xx but 429 allows all, the rest is not readable. Tried again like any
        request, so that one dropped connection does not let the host rest for the whole run (A3b)."""
        token = _KIND.set("robots")
        try:
            response = await self._send(
                "GET", f"https://{host}{ROBOTS_PATH}", retry=True, robots=False, robots_redirects=True
            )
        except UpstreamError as error:
            # A 421 is our connection, not a robots.txt that is missing: the host rests for the run instead.
            if 400 <= error.status_code < 500 and error.status_code not in (429, MISDIRECTED_STATUS):
                return RobotsRules.allow_all()
            return _resting_after(HostResting(f"robots.txt answered {error.status_code}", host=host), error)
        except (
            UpstreamUnreachable, UrlRejected, AddressRejected, HostBlocked, TooManyRedirects, ResponseTooLarge
        ) as error:
            return _resting_after(HostResting(f"robots.txt is not readable ({type(error).__name__})", host=host), error)
        finally:
            _KIND.reset(token)
        if not 200 <= response.status_code < 300:
            return HostResting(f"robots.txt answered {response.status_code}", host=host)
        product = product_token(self._policy.user_agent)
        rules = RobotsRules.parse(response.content, product, self._policy.former_tokens)
        self._robots_fingerprints[host] = robots_fingerprint(response.content, (product, *self._policy.former_tokens))
        if rules.crawl_delay is not None and rules.crawl_delay > MAX_CRAWL_DELAY_S:
            return HostResting(
                f"robots.txt asks for a crawl delay of {round(rules.crawl_delay, 3):g} s, longer than we wait", host=host
            )
        return rules

    def _group(self, checked: CheckedUrl) -> _Group | None:
        """The address of this hop, for a host the policy groups (Takt je Adresse §3.3); else ``None``."""
        if not self._policy.groups_by_address(checked.host):
            return None
        key = address_key(checked.address)
        return _Group(key, _hosts_on(key, checked.host))

    def _place(self, key: str | None, cap: int) -> AbstractAsyncContextManager[object]:
        """One of the ``cap`` places of a host or address across all instances when a coordinator is handed in, else
        nothing more to hold."""
        if self._coordinator is None or key is None:
            return nullcontext()
        return self._coordinator.place(key, cap)

    async def _space(self, host: str, group: _Group | None, *, wait: bool = True) -> None:
        """Wait until the spacing of this host, and of its address, allows the next start (adr/0025 §6.2).

        The start is reserved under the lock and waited for outside it, so six
        concurrent requests still start one interval apart. With a coordinator the
        turn is the shared one (M5-37), taken even without an interval, because a
        paused host moves it; a turn more than a minute off lets the host rest.

        For a grouped host (Takt je Adresse §3.1, §3.4) the address keeps the host's interval without its
        ``Crawl-delay``. A turn waited for is only good for the moment it comes: had the request waited for the
        address after the host's turn, two requests to one host could go out closer than its ``Crawl-delay``, and a
        host paused meanwhile would be asked. So the two turns are taken again in turn until one is free at once
        after the other was waited for; a turn given up that way is lost, which is only slower. The address comes
        first, so that ``AddressBusy`` (a turn more than a minute off, with or without a coordinator) costs no turn
        of the host. More than ``_MAX_TURN_ROUNDS`` rounds, or more than ``_MAX_GROUPED_WAIT_S`` of waiting in all,
        end as ``AddressBusy`` too; a host rests only when it is paused itself.
        """
        interval = self._policy.interval_for(host)
        own = max(interval, self._crawl_delays.get(host, 0.0))
        if group is None:
            await self._turn(host, own, host=host, wait=wait)
            return
        budget = _MAX_GROUPED_WAIT_S
        budget -= await self._turn(group.key, interval, host=host, address=True, within=budget, wait=wait)
        for _ in range(_MAX_TURN_ROUNDS):
            waited = await self._turn(host, own, host=host, within=budget, wait=wait)
            if not waited:
                return
            budget -= waited
            waited = await self._turn(group.key, interval, host=host, address=True, within=budget, wait=wait)
            if not waited:
                return
            budget -= waited
        raise AddressBusy(host=host)

    async def _turn(
        self,
        key: str,
        interval: float,
        *,
        host: str,
        address: bool = False,
        within: float | None = None,
        wait: bool = True,
    ) -> float:
        """Take the next turn of a host or an address and wait for it; the seconds waited.

        ``within`` is what a grouped request may still wait in all: a turn further off is not taken and ends the
        request as :class:`AddressBusy`, unless the host itself is paused, which lets it rest as before. Without it a
        host's turn is kept as it always was. ``wait=False`` takes a turn only if it is free at once, else raises
        :class:`HostBusy` and books nothing (:func:`without_waiting`).
        """
        limit = MAX_SHARED_WAIT_S if within is None else max(0.0, min(MAX_SHARED_WAIT_S, within))
        if self._coordinator is not None:
            delay = await self._coordinator.reserve(key, interval, limit if wait else 0.0)
            if not wait and delay > 0:
                raise HostBusy(host=host, retry_after_s=delay)
            if delay > limit:
                if address:
                    raise AddressBusy(host=host)
                if within is not None and await self._coordinator.pause_left(key) <= 0:
                    raise AddressBusy(host=host)
                raise HostResting("the host's next turn is more than a minute away (paused or crowded)", host=host)
            if delay <= 0:
                return 0.0
            await self._sleep(delay)
            # The breaker may have paused the host while this turn was waiting; a paused host is asked by no one.
            left = await self._coordinator.pause_left(key)
            if left > MAX_SHARED_WAIT_S:
                if address:
                    raise AddressBusy(host=host, paused=True)
                raise HostResting("the host was paused after repeated failures", host=host)
            if left > 0:
                await self._sleep(left)
            return delay + left
        if interval <= 0:
            return 0.0
        lock = self._spacing_locks.setdefault(key, asyncio.Lock())
        async with lock:
            now = self._clock()
            start = max(now, self._next_start.get(key, now))
            if within is not None and start - now > limit:
                raise AddressBusy(host=host)
            if not wait and start > now:
                raise HostBusy(host=host, retry_after_s=start - now)
            self._next_start[key] = start + interval
        if start <= now:
            return 0.0
        await self._sleep(start - now)
        return start - now

    def _assemble(self, url: str, params: Mapping[str, Any] | None) -> str:
        """Put the query string on, and name what is wrong with the result ourselves.

        ``httpx`` has a URL limit of its own and raises ``InvalidURL`` past it —
        before ``check_url`` ever sees the address. It raises the *same* error for a
        bad host, a bad port and a malformed path, so catching it and calling every
        case "too long" would answer a caller's question wrongly: ``adr/0004`` §3.4
        has the coverage adapter simplify its AOI on ``UrlTooLong``, and it would then
        keep shrinking an area that was never the problem.

        So the length is measured here, before ``httpx`` is asked, and only that is
        ``UrlTooLong``. Whatever ``httpx`` still objects to afterwards is a malformed
        URL and says so.
        """
        if not params:
            return url
        query = urlencode({str(key): str(value) for key, value in params.items()})
        length = len(url.encode("utf-8")) + len("?") + len(query.encode("utf-8"))
        if length > self._policy.max_url_bytes:
            # Refused on our own limit, which is below the one httpx and the source
            # enforce — so the caller always gets the error it is written to handle.
            raise UrlTooLong(length, self._policy.max_url_bytes)
        try:
            return str(httpx.URL(url, params=params))
        except httpx.InvalidURL as error:
            # Not a length: httpx says the same for a bad host, port or path. Its text
            # can quote the offending component, and no error here repeats a URL
            # (errors.py) — so the reason is named, not the value.
            raise UrlRejected("URL cannot be assembled from these parameters") from error

    async def _attempt(
        self,
        method: str,
        checked: CheckedUrl,
        *,
        headers: Mapping[str, str] | None,
        content: bytes | None,
        retry: bool,
        redirects: int,
        sink: _Sink | _Head | None = None,
        group: _Group | None = None,
        waited: float = 0.0,
        signing: S3Signing | None = None,
        may_wait: bool = True,
    ) -> GatewayResponse:
        # `get()` defaults `retry` to True and `post_json()` to False — this is no
        # longer a per-method rule (M3-07a): the caller's flag decides for both.
        may_retry = retry
        for attempt in range(1, MAX_ATTEMPTS + 1):
            asked = self._clock()
            await self._space(checked.host, group, wait=may_wait)
            # A stop set while the request waited for places, turns or a retry: no attempt, nothing for the breakers.
            self._check_halt()
            # The places were waited for once, before the first attempt; each attempt waits for its own turns.
            wait = self._clock() - asked + (waited if attempt == 1 else 0.0)
            first = self._take_first(checked)
            self._load[(checked.address, checked.host, int(self._clock() // 60))] += 1
            started = time.monotonic()
            last = attempt == MAX_ATTEMPTS
            try:
                response = await self._once(
                    method, checked, headers=headers, content=content, sink=sink, signing=signing
                )
            except SourcesStopped:
                # Ended by the stop while its body was read: no failure of the host or address, no retry.
                self._log(
                    method, checked, started, attempt, redirects, error="stopped", wait=wait, group=group,
                    first=first, signed=signing is not None,
                )
                raise
            except httpx.TimeoutException as exc:
                kind = _failure_kind(exc)
                self._log(
                    method, checked, started, attempt, redirects, error=kind, wait=wait, group=group,
                    first=first, signed=signing is not None,
                )
                await self._report(checked.host, group, failed=True, address_failed=True)
                rests = await self._failed(checked, kind)
                if last or not may_retry or rests:
                    raise UpstreamTimeout(f"{checked.host} did not answer in time") from exc
            except httpx.TransportError as exc:
                kind = _failure_kind(exc)
                self._log(
                    method, checked, started, attempt, redirects, error=kind, wait=wait, group=group,
                    first=first, signed=signing is not None,
                )
                await self._report(checked.host, group, failed=True, address_failed=None if kind == "tls" else True)
                rests = await self._failed(checked, kind)
                if last or not may_retry or rests:
                    raise UpstreamUnreachable(f"{checked.host} could not be reached") from exc
            else:
                self._log(
                    method, checked, started, attempt, redirects, response=response, wait=wait, group=group,
                    first=first, signed=signing is not None,
                )
                await self._report(
                    checked.host,
                    group,
                    failed=response.status_code in FAILURE_STATUS,
                    address_failed=(
                        None if response.status_code == 500 else response.status_code in ADDRESS_FAILURE_STATUS
                    ),
                    retry_after=response.headers.get("retry-after"),
                )
                rate_limited = response.status_code == 429 and not self._policy.retry_rate_limited
                if not (response.status_code in RETRY_STATUS and may_retry and not last) or rate_limited:
                    return response
                await self._wait(attempt, response.headers.get("retry-after"))
                continue
            await self._wait(attempt, None)
        raise AssertionError("unreachable: the last attempt either returns or raises")

    async def _report(
        self,
        host: str,
        group: _Group | None,
        *,
        failed: bool,
        address_failed: bool | None,
        retry_after: str | None = None,
    ) -> None:
        """Tell the coordinator how the attempt ended, for the host and then its address; a ``Retry-After`` in whole
        seconds goes with both. ``address_failed`` is ``None`` for an end the address neither counts nor resets on (a
        ``500``, a failed TLS handshake; Takt je Adresse §3.4, F14, F15)."""
        if self._coordinator is None:
            return
        seconds = _retry_after_seconds(retry_after)
        await self._coordinator.report(host, failed=failed, retry_after_s=seconds)
        if group is not None and address_failed is not None:
            await self._coordinator.report(
                group.key, failed=address_failed, retry_after_s=seconds, trigger=host, hosts=group.hosts
            )

    async def _once(
        self,
        method: str,
        checked: CheckedUrl,
        *,
        headers: Mapping[str, str] | None,
        content: bytes | None,
        sink: _Sink | _Head | None = None,
        signing: S3Signing | None = None,
    ) -> GatewayResponse:
        # A caller does not get to set Host: it decides which certificate the
        # connection is checked against, and that is the gateway's call. Nor the
        # User-Agent: one value per instance, on every request (adr/0025 F9).
        # Nor a signature: only this hop's own, made here (M5-46 plan §3.2).
        given = {
            name: value
            for name, value in (headers or {}).items()
            if name.lower() not in {"host", "user-agent", *SIGNED_HEADER_NAMES}
        }
        url = httpx.URL(checked.url).copy_with(host=checked.address)
        if signing is not None:
            # Signed per attempt, for the host checked and its path as it goes on the wire: encoded once, never
            # normalized (S3). The clock of each attempt, so a retry carries a fresh date.
            path, signed = signing.headers(method, checked.host, url.path)
            url = url.copy_with(raw_path=path.encode("ascii"))
            given.update(signed)
        read_timeout = self._policy.read_timeout_for(checked.host)
        own = _NEW_CONNECTION.get()
        client = self._new_client(checked.host) if own else self._client_for(checked.host)
        request = client.build_request(
            method,
            url,
            content=content,
            headers={**given, "Host": checked.host, "User-Agent": self._policy.user_agent},
            extensions={"sni_hostname": checked.host},
            timeout=httpx.Timeout(
                connect=self._policy.connect_timeout_s,
                read=read_timeout,
                write=self._policy.connect_timeout_s,
                pool=self._policy.connect_timeout_s,
            ),
        )
        if self._policy.probe_delay_s and checked.host in self._policy.probe_hosts:
            # The stack probe only (M5-48, J-K4): a job on its scene runs long enough to be stopped while it reads.
            await self._sleep(self._policy.probe_delay_s)
        started = time.monotonic()
        try:
            response = await client.send(request, stream=True)
            streamed = 0
            truncated = False
            try:
                if method == "HEAD":
                    body = b""
                elif isinstance(sink, _Head) and 200 <= response.status_code < 300:
                    body, truncated = await self._head_of(response, sink.max_bytes)
                elif isinstance(sink, _Sink) and 200 <= response.status_code < 300:
                    streamed = await self._stream(response, sink)
                    body = b""
                else:
                    body = await self._read(response)
            finally:
                await response.aclose()
        finally:
            if own and self._transport is None:
                # A transport handed in (tests) is the caller's to close.
                await client.aclose()
        return GatewayResponse(
            status_code=response.status_code,
            headers={name.lower(): value for name, value in response.headers.items()},
            content=body,
            elapsed_s=time.monotonic() - started,
            streamed_bytes=streamed,
            truncated=truncated,
        )

    async def _read(self, response: httpx.Response) -> bytes:
        limit = self._policy.max_response_bytes
        declared = response.headers.get("content-length", "")
        if declared.isdigit() and int(declared) > limit:
            raise ResponseTooLarge(int(declared), limit)
        chunks: list[bytes] = []
        size = 0
        async for chunk in response.aiter_bytes():
            self._check_halt(reading=True)
            size += len(chunk)
            if size > limit:
                raise ResponseTooLarge(size, limit)
            chunks.append(chunk)
        return b"".join(chunks)

    async def _head_of(self, response: httpx.Response, limit: int) -> tuple[bytes, bool]:
        """The first ``limit`` bytes of the body and whether more followed; the rest is never read."""
        chunks: list[bytes] = []
        size = 0
        async for chunk in response.aiter_bytes():
            self._check_halt(reading=True)
            if not chunk:
                continue
            if size >= limit:
                return b"".join(chunks), True
            chunks.append(chunk[: limit - size])
            size += len(chunks[-1])
            if len(chunk) > len(chunks[-1]):
                return b"".join(chunks), True
        return b"".join(chunks), False

    async def _stream(self, response: httpx.Response, sink: _Sink) -> int:
        """Write the body to ``sink.path`` from the start, in chunks, under the sink's cap; the bytes written."""
        declared = response.headers.get("content-length", "")
        if declared.isdigit() and int(declared) > sink.max_bytes:
            raise ResponseTooLarge(int(declared), sink.max_bytes)
        size = 0
        with open(sink.path, "wb") as out:
            async for chunk in response.aiter_bytes():
                self._check_halt(reading=True)
                size += len(chunk)
                if size > sink.max_bytes:
                    raise ResponseTooLarge(size, sink.max_bytes)
                out.write(chunk)
        return size

    async def _wait(self, attempt: int, retry_after: str | None) -> None:
        delay = BACKOFF_S[min(attempt, len(BACKOFF_S)) - 1] * random.uniform(0.8, 1.2)
        asked = _retry_after_seconds(retry_after)
        if asked is not None:
            delay = min(asked, MAX_RETRY_AFTER_S)
        await self._sleep(delay)

    def _log(
        self,
        method: str,
        checked: CheckedUrl,
        started: float,
        attempt: int,
        redirects: int,
        *,
        response: GatewayResponse | None = None,
        error: str | None = None,
        wait: float = 0.0,
        group: _Group | None = None,
        first: bool = False,
        signed: bool = False,
    ) -> None:
        """One line per attempt. Never the query string — the AOI lives there — but an HMAC of it under the key of the
        day (M6-16 E2, L4 = 1); the path likewise unless the policy logs paths (harvest only). Pseudonymous, not
        anonymous: see :mod:`earthx.gateway.day_key`. Of the address only two numbers (Takt je Adresse §3.8, F8 = 1):
        the wait for places and turns of host and address, and how many hosts this process saw on the address."""
        self._line(
            method,
            checked.host,
            checked.url,
            started,
            attempt,
            redirects,
            response=response,
            error=error,
            wait=wait,
            group=group,
            first=first,
            signed=signed,
        )

    def _line(
        self,
        method: str | None,
        host: str,
        target: str,
        started: float,
        attempt: int,
        redirects: int,
        *,
        response: GatewayResponse | None = None,
        error: str | None = None,
        wait: float = 0.0,
        group: _Group | None = None,
        first: bool = False,
        signed: bool = False,
    ) -> None:
        url = httpx.URL(target)
        LOGGER.info(
            "gateway request",
            extra={
                "gateway_host": host,
                "gateway_method": method,
                "gateway_path": url.path if self._policy.log_paths else None,
                "gateway_path_hmac": None if self._policy.log_paths else day_key.digest(url.path),
                "gateway_query_sha": day_key.digest(url.query),
                "gateway_status": response.status_code if response else None,
                "gateway_bytes": len(response.content) + response.streamed_bytes if response else 0,
                "gateway_duration_ms": round((time.monotonic() - started) * 1000, 1),
                "gateway_attempt": attempt,
                "gateway_redirects": redirects,
                "gateway_error": error,
                "gateway_kind": _KIND.get() or self._policy.kind,
                "gateway_wait_ms": round(wait * 1000),
                "gateway_address_hosts": group.hosts if group else None,
                # The run's first attempt at a new address of a guarded host (M6-30 V5); absent otherwise.
                "gateway_first": True if first else None,
                # Whether the attempt carried a user's key (M5-46 plan §3.2); never which key.
                "gateway_signed": signed,
            },
        )


def _s3_code(content: bytes) -> str | None:
    """The ``<Code>`` of an S3 error answer, read from its first bytes, or ``None``; nothing else of the answer."""
    found = _S3_CODE.search(content[:_CODE_BYTES])
    return found.group(1).decode("ascii") if found else None
