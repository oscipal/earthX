"""The guard against the pattern of a scan (M6-30, ``docs/plans/m6/m6-30-harvest-ohne-scan-muster.md`` §2).

What a hoster's detection sees is one outgoing address that tries many others: the guard counts, over every process
that shares it, the attempts that got no connection (a *failed connection*: ``connect_timeout``, ``refused``,
``unreachable``) and, past a limit, holds back the first attempt of a run to an address it has not reached yet (V2).
For hosts a policy guards (``Policy.guard``, the foreign hosts of the harvest's checks) it also lets an address rest for
the run after one failed connection (V3), spaces and rests new addresses per network (V4, ``net:``) and spaces new
addresses over all steps (V5, ``out:new``). Every other request only counts.

`gateway` knows neither database nor file: the values come in as :class:`GuardLimits` (from
``backend/catalog/source_guard.yaml`` through the shell), the shared state through a :class:`GuardCoordinator`, whose
one implementation keeps it in Postgres next to the turns per host (``earthx.catalog.source_hosts``). Its keys are
fixed (:data:`FAILED_CONNECTS_KEY`) so that the worker can count into the same ones (M6-26); no key, address or net
ever goes to a log line.
"""

from __future__ import annotations

import ipaddress
import math
from dataclasses import dataclass
from typing import Protocol

from earthx.gateway.coordinator import HostCoordinator

__all__ = [
    "FAILED_CONNECTS_KEY",
    "FAILED_CONNECTION_KINDS",
    "GUARD_KEYS",
    "NET_KEY_PREFIX",
    "NEW_ADDRESSES_KEY",
    "Admission",
    "GuardCoordinator",
    "GuardLimits",
    "check_net_key",
    "net_key",
]

#: The window of failed connections and the pause of the guard, for the one outgoing address (M6-30 §2.8).
FAILED_CONNECTS_KEY = "out:failed"
#: The turn of new addresses over every step and process of the harvest (M6-30 V5).
NEW_ADDRESSES_KEY = "out:new"
#: Every fixed key of the guard; a coordinator takes these, the keys of networks, hosts and addresses.
GUARD_KEYS = frozenset({FAILED_CONNECTS_KEY, NEW_ADDRESSES_KEY})
#: The key of the network of an address (V4): its /24, or the /64 of an IPv6 address.
NET_KEY_PREFIX = "net:"
#: The ends of an attempt that got no connection (``gateway_error``, M6-30 V1): what the guard counts.
FAILED_CONNECTION_KINDS = frozenset({"connect_timeout", "refused", "unreachable"})

#: Bounds of the values, wide enough for any sensible setting and narrow enough to catch a typo.
MAX_FAILED = 1000
MAX_SECONDS = 86_400.0
MAX_PAUSES_PER_RUN = 100
MAX_PER_MINUTE = 600
#: The longest wait for a turn of the guard: the coordinator takes no turn further off than its longest pause.
MAX_WAIT_S = 3600.0
MAX_DEAD = 100


def net_key(address: str) -> str:
    """The key of the network ``address`` lies in: ``net:a.b.c.0/24``, for IPv6 its /64. Raises ``ValueError``
    without repeating a value that is no address. Never goes to a log line."""
    try:
        parsed = ipaddress.ip_address(address)
    except ValueError:
        raise ValueError("not an IP address") from None
    prefix = 24 if parsed.version == 4 else 64
    return NET_KEY_PREFIX + str(ipaddress.ip_network(f"{parsed}/{prefix}", strict=False))


def check_net_key(key: str) -> str:
    """``key`` if it is the key of a network in its one spelling, else ``ValueError`` without repeating it."""
    if not isinstance(key, str) or not key.startswith(NET_KEY_PREFIX):
        raise ValueError("not the key of a network")
    try:
        network = ipaddress.ip_network(key[len(NET_KEY_PREFIX):])
    except ValueError:
        raise ValueError("not the key of a network") from None
    if network.prefixlen != (24 if network.version == 4 else 64) or net_key(str(network.network_address)) != key:
        raise ValueError("not the key of a network in its one spelling")
    return key


def _whole(name: str, value: object, upper: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= upper:
        raise ValueError(f"{name} is a whole number from 1 to {upper}")
    return value


def _seconds(name: str, value: object, upper: float = MAX_SECONDS) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or math.isnan(value) or not 1 <= value <= upper:
        raise ValueError(f"{name} is a number of seconds from 1 to {upper:g}")
    return float(value)


@dataclass(frozen=True, slots=True)
class GuardLimits:
    """The values of the guard.

    V2: more than ``failed_max`` failed connections within ``failed_window_s`` pause first attempts to new addresses
    for ``failed_pause_s``; at the ``pauses_per_run``-th pause a run meets, it takes no new address until it ends.
    V4: at most ``net_new_per_minute`` new addresses of one network a minute, waited for up to ``net_max_wait_s``;
    ``net_dead`` addresses of a network without a connection within ``net_dead_window_s`` let it rest for
    ``net_rest_s``. V5: at most ``new_per_minute`` new addresses a minute over all steps, waited for up to
    ``new_max_wait_s``."""

    failed_max: int
    failed_window_s: float
    failed_pause_s: float
    pauses_per_run: int
    new_per_minute: int
    new_max_wait_s: float
    net_new_per_minute: int
    net_max_wait_s: float
    net_dead: int
    net_dead_window_s: float
    net_rest_s: float

    def __post_init__(self) -> None:
        _whole("failed_max", self.failed_max, MAX_FAILED)
        object.__setattr__(self, "failed_window_s", _seconds("failed_window_s", self.failed_window_s))
        object.__setattr__(self, "failed_pause_s", _seconds("failed_pause_s", self.failed_pause_s))
        _whole("pauses_per_run", self.pauses_per_run, MAX_PAUSES_PER_RUN)
        _whole("new_per_minute", self.new_per_minute, MAX_PER_MINUTE)
        object.__setattr__(self, "new_max_wait_s", _seconds("new_max_wait_s", self.new_max_wait_s, MAX_WAIT_S))
        _whole("net_new_per_minute", self.net_new_per_minute, MAX_PER_MINUTE)
        object.__setattr__(self, "net_max_wait_s", _seconds("net_max_wait_s", self.net_max_wait_s, MAX_WAIT_S))
        _whole("net_dead", self.net_dead, MAX_DEAD)
        object.__setattr__(self, "net_dead_window_s", _seconds("net_dead_window_s", self.net_dead_window_s))
        object.__setattr__(self, "net_rest_s", _seconds("net_rest_s", self.net_rest_s))

    @property
    def new_interval_s(self) -> float:
        return 60.0 / self.new_per_minute

    @property
    def net_interval_s(self) -> float:
        return 60.0 / self.net_new_per_minute


@dataclass(frozen=True, slots=True)
class Admission:
    """What the coordinator says to a first attempt of this process at an address, for the run.

    ``known``: the run reached it before, go. ``resting``: it rests for the run after a failed connection (V3).
    ``closed``: the run takes no new address any more. ``wait``: the guard pauses, ask again in ``wait_s``. ``new``:
    go once the turns of V4 and V5 came, and mark it as reached."""

    KNOWN = "known"
    RESTING = "resting"
    CLOSED = "closed"
    WAIT = "wait"
    NEW = "new"

    state: str
    wait_s: float = 0.0

    def __post_init__(self) -> None:
        if self.state not in (self.KNOWN, self.RESTING, self.CLOSED, self.WAIT, self.NEW):
            raise ValueError("not a state of an admission")


class GuardCoordinator(HostCoordinator, Protocol):
    """A :class:`HostCoordinator` that also keeps the guard, for every instance and every step of one run."""

    async def count(
        self, key: str, *, window_s: float, most: int, pause_s: float, member: str | None = None
    ) -> tuple[int, bool]:
        """Count one event under ``key`` (of ``member``: each counts once) and say how many lie within ``window_s`` and
        whether this one paused the key for ``pause_s`` (more than ``most``; no new pause while one runs)."""
        ...

    async def admit(self, key: str, *, guard: str, pauses: int) -> Admission:
        """What the run says to an attempt at the address ``key``: known, resting, closed once the run has met
        ``pauses`` pauses of ``guard``, to wait while one runs, else new. Marks nothing as reached."""
        ...

    async def mark(self, key: str, *, resting: bool) -> None:
        """The run reached the address ``key`` (``resting``: and it rests for the run after a failed connection)."""
        ...
