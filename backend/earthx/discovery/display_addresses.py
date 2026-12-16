"""Which hosts of a display run share an address, and how many blocks of one address are in work at once
(docs/plans/querschnitt/takt-je-adresse.md §3.6).

The gateway keeps the turn and the places of an address (``Policy.group_by_address``); this module is what the run
plans with. An address is a value to compare and to count by, never a text: it goes into no output, log or report
(§3.8). Nothing here sends a request; resolving a host is what :meth:`~earthx.gateway.Gateway.address_of` does, once per
host and run.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Iterable, Mapping
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from typing import AsyncIterator

from earthx.gateway import AddressGroup, Gateway

__all__ = ["AddressPlans", "Hold", "Places"]

#: Hosts resolved at the same time when a run plans.
RESOLVE_PARALLEL = 16

#: What a step holds around one block of a host: its place on the host's address, nothing for a host alone.
Hold = Callable[[str], AbstractAsyncContextManager[None]]


def _address_of(gateway: Gateway, host: str) -> AddressGroup | None:
    """The address of ``host`` as a value to compare, ``None`` for a host that is not grouped or cannot be resolved now
    (its requests then fail with their own reason, and it plans alone). Never the text of an error: it may hold an
    address (``AddressRejected``)."""
    ask = getattr(gateway, "address_of", None)
    if not callable(ask):
        return None
    try:
        return ask(host)
    except Exception:  # noqa: BLE001 - a host that does not resolve plans alone; the request finds out why
        return None


class AddressPlans:
    """The address of each host of one run, asked once (§3.9: no resolution besides ``address_of``). Kept in memory for
    the run; ``None`` means the host is its own group."""

    def __init__(self) -> None:
        self._groups: dict[str, AddressGroup | None] = {}

    async def resolve(self, gateway: Gateway, hosts: Iterable[str]) -> None:
        """Ask ``gateway`` for the address of every host not asked yet, :data:`RESOLVE_PARALLEL` at a time."""
        todo = sorted(set(hosts) - self._groups.keys())
        if not todo:
            return
        turn = asyncio.Semaphore(RESOLVE_PARALLEL)

        async def one(host: str) -> None:
            async with turn:
                self._groups[host] = await asyncio.to_thread(_address_of, gateway, host)

        await asyncio.gather(*(one(host) for host in todo))

    def group_of(self, host: str) -> AddressGroup | None:
        return self._groups.get(host)

    def groups(self) -> Mapping[str, AddressGroup | None]:
        """A copy: host → address (``None`` for a host that stands alone)."""
        return dict(self._groups)


class Places:
    """At most ``places`` blocks in work for one address at once, in one step of the run: the blocks of 23 hosts on one
    address would otherwise fill the ``PARALLEL`` blocks of the step, wait for the turn of the address, and leave the
    other hosts with nothing until the budget ends (§3.6). Taken before the step's own limit, so that a block that
    waits for its address holds no place of the others. Built in the loop of the step."""

    def __init__(self, plans: AddressPlans | None, places: int) -> None:
        self._plans = plans
        self._places = max(1, places)
        self._turns: dict[AddressGroup, asyncio.Semaphore] = {}

    @asynccontextmanager
    async def hold(self, host: str) -> AsyncIterator[None]:
        group = None if self._plans is None else self._plans.group_of(host)
        if group is None:
            yield
            return
        async with self._turns.setdefault(group, asyncio.Semaphore(self._places)):
            yield


async def places_of(
    plans: AddressPlans | None, gateway: Gateway, hosts: Iterable[str], places: int
) -> tuple[AddressPlans, Places]:
    """The plans with every host of ``hosts`` resolved (a run that handed none in gets its own), and the places for one
    step."""
    plans = plans if plans is not None else AddressPlans()
    await plans.resolve(gateway, hosts)
    return plans, Places(plans, places)
