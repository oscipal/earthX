"""The cap per host on the files a process reads, for the process that sets one (M5-36 §5.2).

GDAL opens its connections itself, so the gateway's counter (:class:`~earthx.gateway.ReadSlots`) has to be taken where a
file is opened. The tiler sets its counter here once at start (:func:`limit_reads`); every
:class:`~earthx.readers.cog.CogReader` of the process then holds a slot of its host from open to close, and the Zarr
stores share a gateway on the same counter. A process that sets nothing (worker, runner, ``materialize``, ``api``,
whose searches take their slots themselves) reads as before.

**Taken in the thread that reads, never in the event loop.** A route runs in a thread of the shared pool; had it taken
its slot in the event loop first, a request holding a slot and waiting for a thread, and a thread waiting for that slot,
could wait for each other (review of M5-36 PR 2). In threads every holder of a slot is reading.

**One holder per host and context.** A context that holds a host's slot does not take a second one for it: a reader
that opens a second file of the same host in the same thread (a download, a step over several assets) would otherwise
wait for itself. A reader that opens files in one thread and reads them in others (the first scene of a mosaic tile
with steps) opens them :func:`uncounted` and reads them under :func:`read_slots` in the thread that reads, so the
cap holds for the reads and no thread holds a slot while it waits for another.

**Turns of a run (M6-26).** The child of a run sets a :class:`ReadTurns` (:func:`pace_reads`); every read of a source
then waits for its host's turn and accounts the requests GDAL made for it afterwards (:func:`read_turn`): the opening of
a file, each window, each Zarr key (:func:`read_turn_async`). Its supervisor keeps the turns in Postgres, shared with
every other process that reads the host. Without one (tiler, runner, tests) nothing waits.
"""

from __future__ import annotations

import asyncio
import math
import weakref
from collections.abc import AsyncIterator, Iterable, Iterator
from contextlib import ExitStack, asynccontextmanager, contextmanager
from contextvars import ContextVar
from typing import Protocol

import rasterio

from earthx.gateway import ReadSlots, address_key
from earthx.gateway.gdal import counting_gdal_lines
from earthx.readers.failures import connection_failure_kind, retry_after, source_failure_kind

__all__ = [
    "ReadTurns",
    "limit_reads",
    "pace_reads",
    "paced_reads",
    "process_slots",
    "read_slot",
    "read_slots",
    "read_turn",
    "read_turn_async",
    "uncounted",
]


class ReadTurns(Protocol):
    """What a read of a source asks before it starts and tells after it ended; the child of a run speaks it to its
    supervisor (``earthx.jobs.child``)."""

    def paces(self, host: str) -> bool:
        """Whether reads of ``host`` take turns: a source with a line in ``hosts.yaml``, not the store of the results."""
        ...

    def wait(self, host: str) -> None: ...

    def account(
        self, host: str, requests: int, *, failed: bool = False, retry_after: float | None = None, kind: str | None = None
    ) -> None: ...

    def timeout_s(self, host: str) -> float | None: ...


#: What a read tells the breaker of its host as a failure: the host did not answer, or answered with a 5xx or a 429.
_BREAKER_KINDS = frozenset({"source_timeout", "source_5xx", "source_429", "source_unreachable"})
_TURNS: ReadTurns | None = None
# Whether this context reads on a turn already: a read inside another (a window that opens its file) takes none.
_IN_TURN: ContextVar[bool] = ContextVar("earthx_in_turn", default=False)
_ASYNC_TURN_LOCKS: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Lock] = weakref.WeakKeyDictionary()

_SLOTS: ReadSlots | None = None
# The hosts this context holds a slot of, one entry per hold (a reader may close after a later one opened).
_HELD: ContextVar[tuple[str, ...]] = ContextVar("earthx_held_hosts", default=())
# The addresses (as the counter keys them) this context holds a place of, one entry per hold (Takt je Adresse F16).
_HELD_ADDRESSES: ContextVar[tuple[str, ...]] = ContextVar("earthx_held_addresses", default=())

#: A file's place for the counter: its host and, where the policy groups the host, the address GDAL connects to.
Place = tuple[str | None, str | None]


def pace_reads(turns: ReadTurns | None) -> None:
    """Set the turns of this process (the child of a run), or take them away with ``None`` (tests)."""
    global _TURNS
    _TURNS = turns


def paced_reads() -> ReadTurns | None:
    """The turns of this process, ``None`` where none are set."""
    return _TURNS


def _ended(error: BaseException | None) -> tuple[bool, float | None, str | None]:
    if error is None:
        return False, None, None
    return source_failure_kind(error) in _BREAKER_KINDS, retry_after(error), connection_failure_kind(error)


@contextmanager
def read_turn(host: str | None) -> Iterator[None]:
    """Read a source in the block on its host's turn, where this process keeps turns (:func:`pace_reads`): wait for it,
    count the requests GDAL makes (``CPL_DEBUG`` for the block, the lines go to the counter only), then account them with
    how the read ended. With the host's read timeout of ``hosts.yaml`` for a file opened in the block (F7).

    Nothing waits without turns, for a file on disk (``None``), or inside a read that holds a turn already.
    """
    turns = _TURNS
    if turns is None or host is None or _IN_TURN.get() or not turns.paces(host):
        yield
        return
    options = {"CPL_DEBUG": "ON"}
    timeout = turns.timeout_s(host)
    if timeout is not None:
        options["GDAL_HTTP_TIMEOUT"] = str(math.ceil(timeout))
    with counting_gdal_lines(own_thread_only=True) as counter:
        turns.wait(host)
        token = _IN_TURN.set(True)
        error: BaseException | None = None
        try:
            with rasterio.Env(**options):
                yield
        except BaseException as raised:
            error = raised
            raise
        finally:
            _IN_TURN.reset(token)
            failed, asked, kind = _ended(error)
            turns.account(host, counter.take()[0], failed=failed, retry_after=asked, kind=kind)


@asynccontextmanager
async def read_turn_async(host: str | None) -> AsyncIterator[None]:
    """:func:`read_turn` for one request of a gateway (a Zarr key): one turn at a time per event loop, whose wait runs in
    a thread, so the loop goes on; one request accounted."""
    turns = _TURNS
    if turns is None or host is None or _IN_TURN.get() or not turns.paces(host):
        yield
        return
    loop = asyncio.get_running_loop()
    lock = _ASYNC_TURN_LOCKS.setdefault(loop, asyncio.Lock())
    async with lock:
        await asyncio.to_thread(turns.wait, host)
        error: BaseException | None = None
        try:
            yield
        except BaseException as raised:
            error = raised
            raise
        finally:
            failed, asked, kind = _ended(error)
            turns.account(host, 1, failed=failed, retry_after=asked, kind=kind)


def limit_reads(slots: ReadSlots | None) -> None:
    """Set the counter of this process, or take it away with ``None`` (tests)."""
    global _SLOTS
    _SLOTS = slots


def process_slots() -> ReadSlots | None:
    """The counter of this process, ``None`` where none is set."""
    return _SLOTS


def _counted(host: str | None) -> bool:
    slots = _SLOTS
    return slots is not None and host is not None and host not in _HELD.get() and slots.policy.allows_host(host)


def _address_to_take(host: str, address: str | None) -> str | None:
    """The address whose place a holder of ``host`` takes: only where the counter's policy groups the host, and not where
    this context holds a place of it already (a second one would make it wait for itself, as for a host)."""
    slots = _SLOTS
    if address is None or slots is None or not slots.policy.groups_by_address(host):
        return None
    return None if address_key(address) in _HELD_ADDRESSES.get() else address


def _add(hosts: Iterable[str], addresses: Iterable[str] = ()) -> None:
    _HELD.set(_HELD.get() + tuple(hosts))
    _HELD_ADDRESSES.set(_HELD_ADDRESSES.get() + tuple(address_key(a) for a in addresses))


def _remove(hosts: Iterable[str], addresses: Iterable[str] = ()) -> None:
    for var, names in ((_HELD, list(hosts)), (_HELD_ADDRESSES, [address_key(a) for a in addresses])):
        held = list(var.get())
        for name in names:
            if name in held:
                held.remove(name)
        var.set(tuple(held))


@contextmanager
def read_slot(host: str | None, address: str | None = None) -> Iterator[None]:
    """Hold a slot of ``host`` in this thread for the block, unless nothing is to be counted; and a place of its
    ``address`` where the counter's policy groups the host (Takt je Adresse F16: ``address`` comes from
    :func:`~earthx.readers.cog.asset_path`, which hands it on only for a grouped host).

    Nothing is counted without a counter, for a file on disk (``None``), for a host this context holds already and for
    a host off the counter's allowlist (the object store of the results, adr/0015 §14c, is no source).
    """
    if not _counted(host):
        yield
        return
    assert _SLOTS is not None and host is not None
    taken = _address_to_take(host, address)
    with _SLOTS.slot(host, taken):
        _add([host], [] if taken is None else [taken])
        try:
            yield
        finally:
            _remove([host], [] if taken is None else [taken])


@contextmanager
def uncounted(hosts: Iterable[str | None]) -> Iterator[None]:
    """Open files of ``hosts`` in the block without taking a slot, for a reader that reads them later under
    :func:`read_slots` in another thread: a slot held across the reads of other threads would make them wait for it."""
    names = [host for host in hosts if host is not None]
    _add(names)
    try:
        yield
    finally:
        _remove(names)


@contextmanager
def read_slots(places: Iterable[str | None | Place]) -> Iterator[None]:
    """Hold a slot of each host of ``places`` for the block, in the order of their names, then a place of each distinct
    address, in the order of their keys: every host before every address, so that two readers that take several never
    wait for each other (Takt je Adresse F16). A place is a host, or ``(host, address)`` as the reader of a file has it."""
    named: dict[str, str | None] = {}
    for place in places:
        host, address = (place, None) if place is None or isinstance(place, str) else place
        if host is not None and (host not in named or named[host] is None):
            named[host] = address
    with ExitStack() as stack:
        taken: dict[str, tuple[str, str]] = {}
        for host in sorted(named):
            if not _counted(host):
                continue
            assert _SLOTS is not None
            stack.enter_context(_SLOTS.host_slot(host))
            _add([host])
            stack.callback(_remove, [host])
            if (address := _address_to_take(host, named[host])) is not None:
                taken.setdefault(address_key(address), (host, address))
        for key in sorted(taken):
            host, address = taken[key]
            assert _SLOTS is not None
            stack.enter_context(_SLOTS.address_slot(host, address))
            _add([], [address])
            stack.callback(_remove, [], [address])
        yield
