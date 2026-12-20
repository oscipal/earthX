"""How many requests one user's key of one provider has in flight, across all instances (adr/0034 §5.5, §7.3; M5-47
plan §3.7, H7 = 1).

A provider counts connections per account (CDSE: 4). Every range of a keyed read waits for a place of its
``(account, provider)``; it waits, it is never refused (M5-36 §5.3), and the wait counts against the tile's budget.
The places are a fixed share per process, as M5-36 shares a host: ``floor(connections_per_key / instances)``, with
``instances`` from :data:`KEYED_INSTANCES_ENV` (default 1), so the sum over every process stays within the provider's
number. A share of 0 is an error at start, naming the variable.

The count is by account, never by anything taken from the key. The places live on the gateway's event loop, where the
ranges run; an account's entry goes away when its last request ends.
"""

from __future__ import annotations

import asyncio
import os
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager

__all__ = ["KEYED_INSTANCES_ENV", "KeyLimits", "keyed_instances", "share_per_process"]

#: The number of processes that read with keys at the same time (``api`` processes serving tiles with a key).
KEYED_INSTANCES_ENV = "EARTHX_KEYED_INSTANCES"
_MAX_INSTANCES = 64


def keyed_instances(environ: Mapping[str, str] = os.environ) -> int:
    """The number of processes in :data:`KEYED_INSTANCES_ENV`; 1 where it is not set."""
    raw = environ.get(KEYED_INSTANCES_ENV, "1")
    if not raw.isdigit() or not 1 <= int(raw) <= _MAX_INSTANCES:
        raise ValueError(f"{KEYED_INSTANCES_ENV} is a whole number from 1 to {_MAX_INSTANCES}")
    return int(raw)


def share_per_process(connections_per_key: Mapping[str, int], instances: int) -> dict[str, int]:
    """The places per process of each provider's key; raises where a provider would get none."""
    shares = {provider: count // instances for provider, count in connections_per_key.items()}
    starved = sorted(provider for provider, share in shares.items() if share < 1)
    if starved:
        raise ValueError(
            f"{KEYED_INSTANCES_ENV}={instances} leaves no connection per process for the key of {', '.join(starved)}"
        )
    return shares


class KeyLimits:
    """The places of every ``(account, provider)`` in this process; see the module doc."""

    def __init__(self, shares: Mapping[str, int]) -> None:
        if any(not isinstance(share, int) or share < 1 for share in shares.values()):
            raise ValueError("each provider has at least one place per process")
        self._shares = dict(shares)
        self._places: dict[tuple[str, str], tuple[asyncio.Semaphore, list[int]]] = {}

    def share(self, provider: str) -> int:
        return self._shares[provider]

    def in_use(self, account: str, provider: str) -> int:
        """Requests of this account's key that hold a place or wait for one; for the tests."""
        found = self._places.get((account, provider))
        return 0 if found is None else found[1][0]

    @asynccontextmanager
    async def place(self, account: str, provider: str) -> AsyncIterator[None]:
        """Wait for a place of ``account``'s key of ``provider`` and hold it for the ``async with``."""
        if provider not in self._shares:
            raise KeyError("no limit for the key of this provider")
        if not isinstance(account, str) or not account:
            raise ValueError("a place is counted by account")
        key = (account, provider)
        semaphore, users = self._places.setdefault(key, (asyncio.Semaphore(self._shares[provider]), [0]))
        users[0] += 1
        try:
            async with semaphore:
                yield
        finally:
            users[0] -= 1
            if users[0] == 0:
                del self._places[key]
