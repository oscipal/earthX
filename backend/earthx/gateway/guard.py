"""The guard against the pattern of a scan (M6-30, ``docs/plans/m6/m6-30-harvest-ohne-scan-muster.md`` §2).

What a hoster's detection sees is one outgoing address that tries many others: the guard counts, over every process
that shares it, the attempts that got no connection (a *failed connection*: ``connect_timeout``, ``refused``,
``unreachable``) and, past a limit, holds back the first attempt of a run to an address it has not reached yet. Only
for hosts a policy guards (``Policy.guard``, the foreign hosts of the harvest's checks); every other request only
counts.

`gateway` knows neither database nor file: the values come in as :class:`GuardLimits` (from
``backend/catalog/source_guard.yaml`` through the shell), the shared state through a :class:`GuardCoordinator`, whose
one implementation keeps it in Postgres next to the turns per host (``earthx.catalog.source_hosts``). Its keys are
fixed (:data:`FAILED_CONNECTS_KEY`) so that the worker can count into the same ones (M6-26); no key, address or net
ever goes to a log line.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Protocol

from earthx.gateway.coordinator import HostCoordinator

__all__ = [
    "FAILED_CONNECTS_KEY",
    "FAILED_CONNECTION_KINDS",
    "GUARD_KEYS",
    "Admission",
    "GuardCoordinator",
    "GuardLimits",
]

#: The window of failed connections and the pause of the guard, for the one outgoing address (M6-30 §2.8).
FAILED_CONNECTS_KEY = "out:failed"
#: Every key of the guard; a coordinator takes these besides hosts and addresses.
GUARD_KEYS = frozenset({FAILED_CONNECTS_KEY})
#: The ends of an attempt that got no connection (``gateway_error``, M6-30 V1): what the guard counts.
FAILED_CONNECTION_KINDS = frozenset({"connect_timeout", "refused", "unreachable"})

#: Bounds of the values, wide enough for any sensible setting and narrow enough to catch a typo.
MAX_FAILED = 1000
MAX_SECONDS = 86_400.0
MAX_PAUSES_PER_RUN = 100


def _whole(name: str, value: object, upper: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= upper:
        raise ValueError(f"{name} is a whole number from 1 to {upper}")
    return value


def _seconds(name: str, value: object) -> float:
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or math.isnan(value)
        or not 1 <= value <= MAX_SECONDS
    ):
        raise ValueError(f"{name} is a number of seconds from 1 to {MAX_SECONDS:g}")
    return float(value)


@dataclass(frozen=True, slots=True)
class GuardLimits:
    """The values of the guard (V2): more than ``failed_max`` failed connections within ``failed_window_s`` pause first
    attempts to new addresses for ``failed_pause_s``; at the ``pauses_per_run``-th pause a run meets, it takes no new
    address until it ends."""

    failed_max: int
    failed_window_s: float
    failed_pause_s: float
    pauses_per_run: int

    def __post_init__(self) -> None:
        _whole("failed_max", self.failed_max, MAX_FAILED)
        object.__setattr__(self, "failed_window_s", _seconds("failed_window_s", self.failed_window_s))
        object.__setattr__(self, "failed_pause_s", _seconds("failed_pause_s", self.failed_pause_s))
        _whole("pauses_per_run", self.pauses_per_run, MAX_PAUSES_PER_RUN)


@dataclass(frozen=True, slots=True)
class Admission:
    """What the coordinator says to a first attempt of the run at an address: go (``admitted``), wait ``wait_s`` for the
    pause of the guard to end, or none in this run any more (``closed``)."""

    admitted: bool
    wait_s: float = 0.0
    closed: bool = False


class GuardCoordinator(HostCoordinator, Protocol):
    """A :class:`HostCoordinator` that also keeps the guard, for every instance and every step of one run."""

    async def count(self, key: str, *, window_s: float, most: int, pause_s: float) -> tuple[int, bool]:
        """Count one event under ``key`` and say how many lie within ``window_s`` and whether this one paused the key
        for ``pause_s`` (more than ``most``; no new pause while one runs)."""
        ...

    async def admit(self, key: str, *, guard: str, pauses: int) -> Admission:
        """Whether the run may make its first attempt at the address ``key`` now. An address the run reached before is
        always admitted. Otherwise: closed once the run has met ``pauses`` pauses of ``guard``, to wait while one
        runs, else admitted and marked as reached."""
        ...
