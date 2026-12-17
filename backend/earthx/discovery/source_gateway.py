"""The gateway of `materialize` and the harvester: limits per host shared by all their instances (M5-37 §5.3).

:func:`open_source_gateway` opens a connection of its own, in autocommit and apart from the run's transaction, and
hands the gateway a :class:`~earthx.catalog.source_hosts.PostgresHostCoordinator` on it: spacing and connections from
``hosts.yaml`` (in the policy) then hold for every run of every instance together, and a host that keeps failing rests
for all of them. Connection details come from the environment (``PGHOST`` and friends), like the run's own connection.

The immediate stop of the server (M6-31, ``docs/betrieb.md`` §16): ``EARTHX_SOURCE_STOP`` names a file, whose folder
``compose.prod.yaml`` mounts read-only from the server into every step of a harvest run and the harvester. While the file
is there, no gateway opened here starts a request; one under way ends with :class:`~earthx.gateway.SourcesStopped`, and
a step wrapped in :func:`stoppable` exits with :data:`EXIT_STOPPED`. Without the variable there is no stop (a local run,
tests); with it and without its folder, nothing opens, so a forgotten mount never lets requests through unseen.

The guard against the pattern of a scan (M6-30, ``docs/betrieb.md`` §16): every gateway opened here counts its failed
connections with all others and admits new addresses of guarded hosts by the limits of ``source_guard.yaml``, for the
run ``EARTHX_HARVEST_RUN`` names (the stamp the harvest's cycle sets for all its steps). Without the variable the run is
this process: "until the run ends" then means until it ends.
"""

from __future__ import annotations

import functools
import os
import re
import sys
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import psycopg

from earthx.catalog.source_guard import load_source_guard
from earthx.catalog.source_hosts import PostgresHostCoordinator, run_pauses
from earthx.gateway import Gateway, Policy, SourcesStopped

__all__ = [
    "EXIT_STOPPED",
    "HARVEST_RUN_ENV",
    "SOURCE_STOP_ENV",
    "ends_on_stop",
    "guard_line",
    "guard_pauses",
    "harvest_run",
    "open_source_gateway",
    "sources_stopped",
    "stop_switch",
    "stoppable",
]

SOURCE_STOP_ENV = "EARTHX_SOURCE_STOP"
#: The exit code of a step ended by the stop, next to ``EXIT_PAUSED`` (75) of the harvest; harvest-cycle.sh knows both.
EXIT_STOPPED = 76
STOPPED_LINE = "stopped: sources are stopped on this server (earthx-harvest status)"
HARVEST_RUN_ENV = "EARTHX_HARVEST_RUN"
#: The stamp of harvest-cycle.sh and harvest-cycle.ps1 (date and time of the start, a number if two start in a minute).
_RUN_STAMP = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}_[0-9]{4}(?:-[0-9]{1,6})?")
#: The run of a process without a stamp (a step by hand): one for all gateways it opens.
_PROCESS_RUN = f"process-{uuid.uuid4().hex}"


def harvest_run(environ: Mapping[str, str] | None = None) -> str:
    """The run the guard admits new addresses for: ``EARTHX_HARVEST_RUN``, else one of this process.

    Raises :class:`RuntimeError` for a value that is no stamp of the cycle; it repeats nothing of the value."""
    raw = (environ if environ is not None else os.environ).get(HARVEST_RUN_ENV, "").strip()
    if not raw:
        return _PROCESS_RUN
    if not _RUN_STAMP.fullmatch(raw):
        raise RuntimeError(f"{HARVEST_RUN_ENV} is the stamp of the harvest's cycle, YYYY-MM-DD_HHMM")
    return f"harvest-{raw}"


def stop_switch(environ: Mapping[str, str] | None = None) -> Callable[[], bool] | None:
    """Whether the stop is set, as a callable for the gateway; ``None`` without ``EARTHX_SOURCE_STOP``.

    Any entry at the path counts, a dangling link too. A folder that vanishes while a step runs counts as a stop: it can
    no longer say otherwise. Raises :class:`RuntimeError` when the folder is missing from the start.
    """
    raw = (environ if environ is not None else os.environ).get(SOURCE_STOP_ENV, "").strip()
    if not raw:
        return None
    path = Path(raw)
    if not path.is_absolute() or not path.parent.is_dir():
        raise RuntimeError(f"{SOURCE_STOP_ENV}: the folder of the stop is not there (mount of compose.prod.yaml)")

    def stopped() -> bool:
        return not path.parent.is_dir() or os.path.lexists(path)

    return stopped


def sources_stopped(environ: Mapping[str, str] | None = None) -> bool:
    """Whether the stop is set now; false without ``EARTHX_SOURCE_STOP``."""
    halt = stop_switch(environ)
    return halt is not None and halt()


def ends_on_stop(error: BaseException) -> bool:
    """Whether ``error`` is the stop, alone or in a group (``asyncio.TaskGroup`` raises one)."""
    if isinstance(error, SourcesStopped):
        return True
    return isinstance(error, BaseExceptionGroup) and error.subgroup(SourcesStopped) is not None


def stoppable(main: Callable[..., int]) -> Callable[..., int]:
    """The ``main`` of a step, which exits with :data:`EXIT_STOPPED` and one line when the stop ended it."""

    @functools.wraps(main)
    def wrapper(*args: Any, **kwargs: Any) -> int:
        try:
            return main(*args, **kwargs)
        except BaseException as error:
            if not ends_on_stop(error):
                raise
            print(STOPPED_LINE, file=sys.stderr, flush=True)
            return EXIT_STOPPED

    return wrapper


def guard_pauses(conn: psycopg.Connection) -> int:
    """How many pauses of the guard this run met so far (M6-30 §2.10), for the line of a step's report."""
    return run_pauses(conn, harvest_run())


def guard_line(pauses: tuple[int, int] | None) -> list[str]:
    """The report's line on the guard: pauses of the run, and of them during this step; none without a count."""
    if pauses is None:
        return []
    return [f"  Schutz des Laufs: Pausen {pauses[0]}, davon in diesem Schritt {pauses[1]}"]


async def _connect() -> psycopg.AsyncConnection:
    return await psycopg.AsyncConnection.connect(autocommit=True)


@asynccontextmanager
async def open_source_gateway(
    policy: Policy, *, connect: Callable[[], Awaitable[psycopg.AsyncConnection]] = _connect, **options: Any
) -> AsyncIterator[Gateway]:
    """A gateway under ``policy`` whose turns, places and breaker per host live in Postgres; closed with the block.

    ``options`` go to the :class:`~earthx.gateway.Gateway` as they are (its transport and resolver are seams for tests);
    without ``halt`` among them the stop of the server is handed in (:func:`stop_switch`), without ``guard`` the limits
    of ``source_guard.yaml`` (``guard=None``: no guard). A stop set already raises
    :class:`~earthx.gateway.SourcesStopped` before Postgres is asked.
    """
    if "halt" not in options:
        options["halt"] = stop_switch()
    if "guard" not in options:
        options["guard"] = load_source_guard()
    run = harvest_run()
    halt = options["halt"]
    if halt is not None and halt():
        raise SourcesStopped
    async with (
        await connect() as conn,
        Gateway(policy, coordinator=PostgresHostCoordinator(conn, run=run), **options) as gateway,
    ):
        yield gateway
