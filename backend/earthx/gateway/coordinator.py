"""Spacing, places and a breaker per host that several instances share (M5-37, docs/plans/m5/m5-37-zeiger-je-host.md §5.1).

`gateway` keeps no state beyond its object and knows no database (KLAERUNGEN B8, B9). A shell that wants a host's
limits to hold across instances hands a :class:`HostCoordinator` in (``Gateway(policy, coordinator=…)``); its one
implementation lives with the shell and keeps the state in Postgres (``earthx.catalog.source_hosts``). Without one the
gateway keeps spacing and cap in its own object, as before.
"""

from __future__ import annotations

import ipaddress
from contextlib import AbstractAsyncContextManager
from typing import Protocol

__all__ = ["ADDRESS_KEY_PREFIX", "MAX_SHARED_WAIT_S", "HostCoordinator", "address_key", "check_address_key"]

#: A caller waits at most this long for a turn; a host whose turn is further off rests for the run instead (M5-37 J4).
MAX_SHARED_WAIT_S = 60.0

#: The key of an address next to the hosts (Takt je Adresse §3.5, F5 = 1). No host name holds a ``:``
#: (``normalize_host``), so no key can be taken for a host's, and none ever goes to a log, an output or a message.
ADDRESS_KEY_PREFIX = "addr:"


def address_key(address: str) -> str:
    """The key of ``address`` in one spelling (``addr:`` and the address as :mod:`ipaddress` writes it); a value that
    is no address raises ``ValueError`` without repeating it."""
    try:
        parsed = ipaddress.ip_address(address)
    except ValueError:
        raise ValueError("not an IP address") from None
    return ADDRESS_KEY_PREFIX + str(parsed)


def check_address_key(key: str) -> str:
    """``key`` if it is an address's key in that one spelling, else ``ValueError`` without repeating it."""
    if not isinstance(key, str) or not key.startswith(ADDRESS_KEY_PREFIX):
        raise ValueError("not the key of an address")
    try:
        canonical = address_key(key[len(ADDRESS_KEY_PREFIX):])
    except ValueError:
        raise ValueError("not the key of an address") from None
    if canonical != key:
        raise ValueError("not the key of an address in its one spelling")
    return key


class HostCoordinator(Protocol):
    """What the gateway asks before and after each attempt at a host, shared by every instance that asks the same.

    ``host`` is a host or, for a host the policy groups, the key of its address (:func:`address_key`); the
    coordinator hands the key on as it is and never writes it to a log."""

    async def reserve(self, host: str, interval_s: float, max_wait_s: float) -> float:
        """Seconds until the host's next turn, at least 0; taken and moved on by ``interval_s`` unless further than
        ``max_wait_s`` off, so that a caller who will not wait does not lengthen the queue or a pause."""
        ...

    async def pause_left(self, host: str) -> float:
        """Seconds the host is still paused by the breaker, 0 if it is not."""
        ...

    def place(self, host: str, cap: int) -> AbstractAsyncContextManager[object]:
        """Hold one of the host's ``cap`` places for the block; waits for a free one, gives it back on any exit."""
        ...

    async def report(
        self,
        host: str,
        *,
        failed: bool,
        retry_after_s: float | None = None,
        trigger: str | None = None,
        hosts: int | None = None,
    ) -> None:
        """Say how an attempt ended: a failure counts towards the breaker, a ``Retry-After`` moves the turn on. For an
        address, ``trigger`` is the host of the attempt and ``hosts`` how many hosts this process saw on it: what a
        log line names in place of the address."""
        ...
