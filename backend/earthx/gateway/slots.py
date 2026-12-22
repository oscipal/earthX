"""One limit per host and process, for GDAL readers and for the gateway's own requests (adr/0005 §6, M5-36 §4.1).

The gateway's client asks on an event loop; GDAL opens its connections itself, in threads, and never meets the client.
If each kept a counter of its own, one process could put twice the cap on a host. :class:`ReadSlots` is the one counter
both ask: ``with slots.slot(host):`` in a thread, ``async with slots.aslot(host):`` on an event loop.

For a host the policy groups by address (Takt je Adresse §3.5, F11 = 1) the caller hands in the address it connects
to as well; the holder then takes one of the address's places too, after the host's, with the host's own cap.
"""

from __future__ import annotations

import asyncio
import threading
from collections import deque
from collections.abc import AsyncIterator, Iterator
from contextlib import AsyncExitStack, asynccontextmanager, contextmanager

from earthx.gateway.coordinator import address_key
from earthx.gateway.errors import HostBusy, UrlRejected
from earthx.gateway.policy import Policy, normalize_host


class _Waiter:
    """One caller in the queue of a host or address, with the cap it keeps; ``granted`` is set under the lock of
    :class:`ReadSlots`."""

    __slots__ = ("event", "future", "granted", "limit", "loop")

    def __init__(self, loop: asyncio.AbstractEventLoop | None, limit: int) -> None:
        self.limit = limit
        self.granted = False
        self.loop = loop
        self.event = threading.Event() if loop is None else None
        self.future: asyncio.Future[None] | None = None if loop is None else loop.create_future()

    def wake(self) -> bool:
        """Hand the slot over; False if the waiter can no longer take it (its loop is gone)."""
        if self.event is not None:
            self.granted = True
            self.event.set()
            return True
        future, loop = self.future, self.loop
        assert future is not None and loop is not None
        try:
            loop.call_soon_threadsafe(_resolve, future)
        except RuntimeError:
            return False
        self.granted = True
        return True


def _resolve(future: asyncio.Future[None]) -> None:
    if not future.done():
        future.set_result(None)


class _Held:
    __slots__ = ("held", "waiters")

    def __init__(self) -> None:
        self.held = 0
        self.waiters: deque[_Waiter] = deque()


class ReadSlots:
    """At most ``policy.connections_for(host)`` holders per host in this process, threads and event loops together.

    A holder is a GDAL reader (from open to close) or one request of the gateway (with its retries). Waiters are
    served in the order they asked, whichever side they wait on; an event loop is woken through
    ``call_soon_threadsafe`` and never blocks a thread. A slot comes back at the end of the block, by an error or a
    cancellation too. This caps holders, not sockets: GDAL decides how many connections a reader opens.

    One instance per process, shared by every caller, so the load on a source stays fixed however many users ask at
    once (DS-03 plan §6.9 F2d, M5-36). The host is compared in the gateway's one spelling (``normalize_host``). A host
    the policy does not allow gets no slot (:class:`~earthx.gateway.UrlRejected`). Knows nothing of datasets. A slot
    is not reentrant: a holder must not ask for the same host again, or it may wait for itself.

    An address (Takt je Adresse F11) is counted like a host, wherever the caller hands one in; the caller does so only
    for a host its policy groups (the counter does not check, and counting more is only slower). Each holder brings its
    host's cap, so a holder of a host with cap 1 waits until no one holds the
    address. The same goes for reentrance: a holder must not ask for a second host on the address it holds.
    """

    def __init__(self, policy: Policy) -> None:
        self._policy = policy
        self._lock = threading.Lock()
        self._hosts: dict[str, _Held] = {}

    @property
    def policy(self) -> Policy:
        return self._policy

    @contextmanager
    def slot(self, host: str, address: str | None = None) -> Iterator[None]:
        """Wait in this thread for a free slot of ``host`` (and then of ``address``), hold them for the block."""
        with self.host_slot(host), self.address_slot(host, address):
            yield

    @contextmanager
    def host_slot(self, host: str) -> Iterator[None]:
        """Only the slot of ``host``: for a caller that takes several hosts and then the addresses, in that order
        (:meth:`address_slot`), as the reader of a mosaic does (Takt je Adresse F16)."""
        name = self._name(host)
        with self._hold(name, self._policy.connections_for(name)):
            yield

    @contextmanager
    def address_slot(self, host: str, address: str | None) -> Iterator[None]:
        """One place of ``address`` with the cap of ``host``; nothing for ``None``. The caller holds the slot of every
        host it takes before the places of the addresses it takes, and takes those in the order of their keys: two
        callers then never wait for each other."""
        if address is None:
            yield
            return
        name = self._name(host)
        with self._hold(address_key(address), self._policy.connections_for(name)):
            yield

    @asynccontextmanager
    async def aslot(self, host: str, address: str | None = None, *, wait: bool = True) -> AsyncIterator[None]:
        """Wait on the running event loop for a free slot of ``host`` (and then of ``address``), hold them for the
        block. ``wait=False`` waits for none: a slot that is not free at once, or a queue in front of it, raises
        :class:`~earthx.gateway.HostBusy` and leaves nothing held."""
        name = self._name(host)
        limit = self._policy.connections_for(name)
        async with AsyncExitStack() as stack:
            for key in self._keys(name, address):
                await stack.enter_async_context(self._ahold(key, limit, wait=wait, host=name))
            yield

    @staticmethod
    def _keys(name: str, address: str | None) -> tuple[str, ...]:
        """The host first, then its address: in this order, two holders never wait for each other."""
        return (name,) if address is None else (name, address_key(address))

    @contextmanager
    def _hold(self, key: str, limit: int) -> Iterator[None]:
        waiter = self._take_or_queue(key, limit, None)
        if waiter is not None:
            assert waiter.event is not None
            try:
                waiter.event.wait()
            except BaseException:
                self._give_up(key, waiter)
                raise
        try:
            yield
        finally:
            self._release(key)

    @asynccontextmanager
    async def _ahold(self, key: str, limit: int, *, wait: bool = True, host: str = "") -> AsyncIterator[None]:
        if not wait and not self._take_at_once(key, limit):
            raise HostBusy(host=host)
        waiter = None if not wait else self._take_or_queue(key, limit, asyncio.get_running_loop())
        if waiter is not None:
            assert waiter.future is not None
            try:
                await waiter.future
            except BaseException:
                self._give_up(key, waiter)
                raise
        try:
            yield
        finally:
            self._release(key)

    def _name(self, host: str) -> str:
        if ":" in host:
            # No host name holds one; an address or its key must not come back in the error (Takt je Adresse §3.8).
            raise UrlRejected("a host name holds no ':'")
        name = normalize_host(host)
        if not self._policy.allows_host(name):
            raise UrlRejected("host is not on the allowlist", host=name)
        return name

    def _take_at_once(self, key: str, limit: int) -> bool:
        """Take a slot if one is free and no one waits for it; else take nothing."""
        with self._lock:
            state = self._hosts.setdefault(key, _Held())
            if state.held < limit and not state.waiters:
                state.held += 1
                return True
            return False

    def _take_or_queue(self, key: str, limit: int, loop: asyncio.AbstractEventLoop | None) -> _Waiter | None:
        with self._lock:
            state = self._hosts.get(key)
            if state is None:
                state = self._hosts[key] = _Held()
            if state.held < limit and not state.waiters:
                state.held += 1
                return None
            waiter = _Waiter(loop, limit)
            state.waiters.append(waiter)
            return waiter

    def _give_up(self, key: str, waiter: _Waiter) -> None:
        """A waiter that stops waiting (cancelled, interrupted) leaves the queue, or passes on the slot it was handed."""
        with self._lock:
            if not waiter.granted:
                state = self._hosts[key]
                state.waiters.remove(waiter)
                self._grant(state)
                return
        self._release(key)

    def _release(self, key: str) -> None:
        with self._lock:
            state = self._hosts[key]
            state.held -= 1
            self._grant(state)

    @staticmethod
    def _grant(state: _Held) -> None:
        """Under the lock: hand free slots to the queue in order; the first waiter whose cap is reached stops it, so a
        waiter with a lower cap is not overtaken."""
        while state.waiters and state.held < state.waiters[0].limit:
            if state.waiters.popleft().wake():
                state.held += 1
