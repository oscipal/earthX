"""The thread that imports vector files of the display way: claims an import, runs the child, uploads, reads back
(adr/0039 §5.2–§5.4, §8.4; A4, docs/plans/anzeige/a4-vektor.md §3.2).

One thread of the supervisor, **not a recipe slot**, like the pyramid build: an import can take half an hour and has no
user. Its state is the row of `earthx_display_import` (:mod:`earthx.jobs.display_imports`).

**One import, in the order it runs:**

1. ``job.json`` names the entry and the checked address of the file; the work directory needs :data:`DISK_BYTES` free;
2. the child (:mod:`earthx.jobs.display_child`) fetches the file through ``gateway`` on the host's turn, which this thread
   takes from Postgres (:class:`~earthx.jobs.source_hosts.TurnKeeper`, the defaults of the display way: one place,
   :data:`SPACING_S` apart), runs ``ogr2ogr`` and ``tippecanoe`` and checks three tiles; it knows no database and no store;
3. a passed check: **this thread uploads** the three files to ``display/{dataset_id}/{version}/`` with ``checked-at`` and
   reads the three tiles back from the store by their place, comparing their hashes with what the child saw (A4 F3);
4. the row closes as ``done`` with the numbers and the outcome of the check, or with a code.

**How an import ends** besides that: the lease was lost (nothing is written, the child is killed); shutdown (the import is
given back); the child said ``failed`` (its code); it ended without a word (``memory_limit`` when it was killed, as the
container's limit does, else ``child_crashed``; A4 F2: an import that meets a limit is a note, never a crash of the
worker); it said nothing for longer than the time of an import (``time_limit``).

**Between imports,** once an hour, the files the step confirmed are extended and those past their term deleted.

**A cap on ``display/``** (F10, F11 of the A4b plan, Otto 03.12.2026): before an import runs, the thread adds up every
object under ``display/``, the raster copies of A14 included. At ``EARTHX_DISPLAY_STORE_CAP_GB`` or above
(:attr:`WorkerConfig.display_store_max_bytes`), it gives the import back as ``queued`` with the reason ``store_full``,
without using up an attempt, logs that once and waits :data:`STORE_FULL_WAIT_S`; the step counts the imports held back.
A store it cannot list holds the import back the same way, without the reason. Upkeep goes on, so space comes free.

The thread logs the dataset id, the outcome and the code, never an address.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import logging
import multiprocessing
import os
import shutil
import signal
import threading
import time
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import psycopg

from earthx.jobs import display_imports
from earthx.jobs.config import WorkerConfig
from earthx.jobs.entry import ChildTarget
from earthx.jobs.source_hosts import (
    FailedConnects,
    HostTurns,
    SourceHosts,
    TurnKeeper,
    display_turns,
    keeps_address_turn,
    take_turn_message,
)
from earthx.objectstore.display import (
    DISPLAY_FILES,
    delete_artifact,
    display_bytes,
    extend_artifact,
    read_range,
    upload_artifact,
)
from earthx.objectstore.errors import ObjectStoreError, ResultNotFound
from earthx.objectstore.results import Store

__all__ = [
    "DISK_BYTES",
    "SPACING_S",
    "STALL_SECONDS",
    "STORE_FULL",
    "STORE_FULL_WAIT_S",
    "WORKDIR",
    "DisplayImporter",
    "Failed",
    "tools_present",
]

LOGGER = logging.getLogger("earthx.jobs")

#: The work directory of the one import of this container, inside ``WorkerConfig.workdir``.
WORKDIR = "display-import"
#: Free space an import needs before it starts (adr/0039 §5.4: 8 GB of disk).
DISK_BYTES = 8 * 1024**3
#: The spacing of the display way for import and probe (adr/0039 §8.6), one place per host.
SPACING_S = 1.0
#: A child that says nothing for longer than the time of an import (30 min, §5.4) and a margin is ended.
STALL_SECONDS = 1800.0 + 300.0
#: The longest wait for the turn of a paused or crowded host; the thread is the only one of the imports, and one host
#: must not hold the others up for hours. The import goes back with ``host_resting`` and is tried again an hour later.
MAX_TURN_WAIT_S = 600.0
#: The codes an import gives up with when its turn is not given in time: the host or its address rests or spaces it
#: later (``host_resting``), or another holder has its places (``host_busy``; B4).
TURN_CODES = {"pause": "host_resting", "turn": "host_resting", "place": "host_busy", "address": "host_busy"}
TURN_FAILURES = frozenset(TURN_CODES.values())
#: The reason an import waits with while ``display/`` is at its cap, and how long the thread waits then before it looks
#: again: the upkeep frees space once an hour, and listing the store before every poll would cost more than it finds.
STORE_FULL = "store_full"
STORE_FULL_WAIT_S = 600.0
#: The most requests one turn of a child may account: a vector file is one download, a page of a feature service one
#: request (A4b). A raster read in place makes one range request per block and band it reads
#: (``earthx.jobs.display_convert`` passes its own limit).
MAX_REQUESTS = 100
#: The names the core uses for its files; `jobs` may not import it in the supervisor, a test holds them together.
JOB_NAME, RESULT_NAME = "job.json", "result.json"
_TILES = "tiles.pmtiles"
_TOOLS = ("ogr2ogr", "ogrinfo", "tippecanoe")


def tools_present() -> bool:
    """Whether this container carries the tools of the import (the stage ``worker``, A4 F1)."""
    return all(shutil.which(tool) for tool in _TOOLS)


def free_bytes(path: Path) -> int:
    """Free bytes on the file system of ``path``; a seam of its own, so tests can set it."""
    return shutil.disk_usage(path).free


class _LeaseLost(Exception):
    """This attempt no longer owns the import."""


class _Shutdown(Exception):
    """The worker is stopping."""


class Failed(Exception):
    """An import ended with a code, and what the run counts of it (``detail``)."""

    def __init__(self, code: str, detail: tuple[str, ...] = ()) -> None:
        super().__init__(code)
        self.code = code
        self.detail = detail


class DisplayImporter:
    """The thread body: claim, import, finish; one connection of its own."""

    def __init__(
        self,
        config: WorkerConfig,
        store: Store,
        *,
        name: str,
        context: multiprocessing.context.BaseContext,
        stopping: threading.Event,
        connect: Callable[[], psycopg.Connection],
        database_ok: Callable[[], None],
        target: Callable[[str, Any], None] | None = None,
        max_requests: int = MAX_REQUESTS,
        source_limits: Mapping[str, HostTurns] | None = None,
        failed_connects: FailedConnects | None = None,
        address_separate: frozenset[str] = frozenset(),
        max_turn_wait_s: float | None = None,
    ) -> None:
        #: The longest wait for a turn; ``None`` for :data:`MAX_TURN_WAIT_S`, read when it is needed (a test sets it).
        self._max_turn_wait_s = max_turn_wait_s
        self._config = config
        #: The lines of ``hosts.yaml`` of every host (M6-26 F5): a copy takes the stricter of them and its own default.
        self._limits = dict(source_limits or {})
        #: The hosts that keep their own turn although they have no line (``address_separate``, M6-26 §2.5).
        self._separate = frozenset(address_separate)
        self._failed_connects = failed_connects
        self._store = store
        self._name = name
        self._context = context
        self._stopping = stopping
        self._connect = connect
        self._database_ok = database_ok
        self._target = target if target is not None else ChildTarget("earthx.jobs.display_child", "run_child")
        self._max_requests = max_requests
        #: Whether ``display/`` was at its cap when last looked at, so that the change is logged once, not every wait.
        self._full = False

    # --- the thread ------------------------------------------------------------------

    def run(self) -> None:
        """Claim and import until the worker stops; whatever goes wrong is logged by its class and the thread goes on."""
        conn: psycopg.Connection | None = None
        next_upkeep = time.monotonic() + self._config.cleanup_first_seconds
        while not self._stopping.is_set():
            try:
                conn = conn if conn is not None and not conn.closed else self._connect()
                # By the clock, also while imports wait: files run out after 30 days whatever the queue holds.
                if time.monotonic() >= next_upkeep:
                    next_upkeep = time.monotonic() + self._config.cleanup_seconds
                    self.upkeep(conn)
                job = display_imports.claim(conn, worker=self._name, lease_seconds=self._config.lease_seconds)
                self._database_ok()
                if job is None:
                    self._stopping.wait(self._config.poll_seconds)
                    continue
                if self._stopping.is_set():
                    display_imports.release(conn, job)
                    break
                if not self.room(conn, job):
                    self._stopping.wait(STORE_FULL_WAIT_S)
                    continue
                self.import_one(conn, job)
            except psycopg.Error as error:
                LOGGER.warning("worker database error", extra={"where": "display", "error": type(error).__name__})
                if conn is not None:
                    with contextlib.suppress(psycopg.Error):
                        conn.close()
                conn = None
                self._stopping.wait(self._config.poll_seconds)
            except Exception as error:  # noqa: BLE001 - the import it held runs out its lease; only the class is logged
                LOGGER.error("display import thread failed", extra={"error": type(error).__name__})
                self._stopping.wait(1.0)

    def room(self, conn: psycopg.Connection, job: display_imports.Import) -> bool:
        """Whether ``display/`` is below its cap; if not, ``job`` goes back to the queue without using up its attempt."""
        cap = self._config.display_store_max_bytes
        try:
            used = display_bytes(self._store)
        except ObjectStoreError as error:
            LOGGER.warning("display store cannot be listed", extra={"error": type(error).__name__})
            display_imports.release(conn, job)
            return False
        if used < cap:
            if self._full:
                LOGGER.info("display store below its cap", extra={"used_gb": round(used / 1024**3, 2)})
            self._full = False
            return True
        if not self._full:
            LOGGER.warning(
                "display store full",
                extra={"code": STORE_FULL, "used_gb": round(used / 1024**3, 2), "cap_gb": round(cap / 1024**3, 2)},
            )
        self._full = True
        display_imports.release(conn, job, STORE_FULL)
        return False

    def upkeep(self, conn: psycopg.Connection) -> None:
        """Extend the files the step confirmed (adr/0032 §5.3) and delete those past their term (adr/0039 §5.2).

        A row is marked before its files go, so that it is never ``done`` without them; a version whose files are no
        longer all there (the bucket rule was faster) is marked gone instead of extended.
        """
        extended = removed = 0
        try:
            for dataset_id, version, confirmed_at in display_imports.to_extend(conn):
                if extend_artifact(self._store, dataset_id, version, confirmed_at) < len(DISPLAY_FILES):
                    removed += display_imports.mark_expired(conn, dataset_id, version, gone=True)
                    continue
                extended += display_imports.mark_extended(conn, dataset_id, version, confirmed_at)
            for dataset_id, version in display_imports.expired(conn):
                if display_imports.mark_expired(conn, dataset_id, version):
                    removed += 1
                    delete_artifact(self._store, dataset_id, version)
        except ObjectStoreError as error:
            LOGGER.warning("display upkeep failed at the object store", extra={"error": type(error).__name__})
        if extended or removed:
            LOGGER.info("display files kept up", extra={"extended": extended, "expired": removed})

    # --- one import ------------------------------------------------------------------

    def import_one(self, conn: psycopg.Connection, job: display_imports.Import) -> str:
        """Run one claimed import to its end; the short name of how it ended, after the row says so."""
        started = time.monotonic()
        workdir = self._config.workdir / WORKDIR
        shutil.rmtree(workdir, ignore_errors=True)
        workdir.mkdir(parents=True)
        try:
            outcome = self._attempt(conn, job, workdir, started)
        finally:
            shutil.rmtree(workdir, ignore_errors=True)
        LOGGER.log(
            logging.INFO if outcome in ("passed", "failed_check", "released") else logging.WARNING,
            "display import ended",
            extra={"dataset": job.dataset_id, "attempt": job.attempt, "outcome": outcome,
                   "seconds": round(time.monotonic() - started, 1)},
        )
        return outcome

    def _attempt(self, conn: psycopg.Connection, job: display_imports.Import, workdir: Path, started: float) -> str:
        beat = self._beater(conn, job)
        try:
            if free_bytes(workdir) < DISK_BYTES:
                raise Failed("disk_space")
            (workdir / JOB_NAME).write_text(json.dumps(
                {"dataset_id": job.dataset_id, "source": job.source, "profile": job.profile,
                 **({"types": job.types} if job.types else {})}), encoding="utf-8")
            read_at = datetime.now(UTC)
            info = self.child(workdir, beat, self.turns(conn, job.host))
            result = json.loads((workdir / RESULT_NAME).read_text(encoding="utf-8"))
            result = {**result, "seconds": round(time.monotonic() - started, 1),
                      "peak_mb": max(float(result.get("peak_mb") or 0), float(info.get("peak_mb") or 0))}
            if result["outcome"] == "passed":
                self._publish(conn, job, workdir, result, read_at, beat)
            if not display_imports.finish_done(conn, job, result, checked_at=read_at):
                return "lease_lost"
            return "passed" if result["outcome"] == "passed" else "failed_check"
        except Failed as failed:
            if not display_imports.finish_failed(conn, job, failed.code, failed.detail):
                return "lease_lost"
            return failed.code
        except _LeaseLost:
            return "lease_lost"
        except _Shutdown:
            display_imports.release(conn, job)
            return "released"
        except psycopg.Error:
            raise
        except Exception as error:  # noqa: BLE001 - a bug is named by its class and tried once more
            LOGGER.error("display import failed", extra={"dataset": job.dataset_id, "error": type(error).__name__})
            display_imports.finish_failed(conn, job, "unknown")
            return "unknown"

    def _publish(
        self,
        conn: psycopg.Connection,
        job: display_imports.Import,
        workdir: Path,
        result: dict,
        read_at: datetime,
        beat: Callable[[], None],
    ) -> None:
        """Upload the files and read the checked tiles back from the store (A4 F3); a difference deletes them again."""
        if not result.get("readback"):
            raise Failed("readback_failed")
        self._own(conn, job)
        try:
            delete_artifact(self._store, job.dataset_id, job.version)
            # The lease is renewed while the files go up: a large `data.fgb` takes longer than a lease.
            upload_artifact(self._store, job.dataset_id, job.version, workdir, checked_at=read_at, beat=beat)
            for tile in result.get("readback") or []:
                beat()
                stored = read_range(self._store, job.dataset_id, job.version, _TILES, int(tile["offset"]),
                                    int(tile["length"]))
                if hashlib.sha256(stored).hexdigest() != tile["sha256"]:
                    raise Failed("readback_failed")
        except (Failed, _Shutdown):
            self._forget(conn, job)
            raise
        except (ObjectStoreError, ResultNotFound, OSError) as error:
            LOGGER.warning("display upload failed", extra={"error": type(error).__name__})
            self._forget(conn, job)
            raise Failed("upload_failed") from None

    def _beater(self, conn: psycopg.Connection, job: display_imports.Import) -> Callable[[], None]:
        last = time.monotonic()

        def beat() -> None:
            nonlocal last
            if self._stopping.is_set():
                raise _Shutdown
            if time.monotonic() - last >= self._config.heartbeat_seconds:
                last = time.monotonic()
                if not display_imports.heartbeat(conn, job, self._config.lease_seconds):
                    raise _LeaseLost
                self._database_ok()

        return beat

    def _own(self, conn: psycopg.Connection, job: display_imports.Import) -> None:
        if not display_imports.heartbeat(conn, job, self._config.lease_seconds):
            raise _LeaseLost
        self._database_ok()

    def _forget(self, conn: psycopg.Connection, job: display_imports.Import) -> None:
        """Delete what this attempt uploaded, while the import is still its own."""
        if display_imports.heartbeat(conn, job, self._config.lease_seconds):
            with contextlib.suppress(ObjectStoreError):
                delete_artifact(self._store, job.dataset_id, job.version)

    # --- the child -------------------------------------------------------------------

    def turns(self, conn: psycopg.Connection, host: str) -> TurnKeeper:
        """The turns of one copy from ``host``: one place, the longer of :data:`SPACING_S` and the host's line; for a
        host without a line also its address's (M6-26 §2.5)."""
        limit = display_turns(self._limits, host, SPACING_S)
        return TurnKeeper(
            SourceHosts(conn), {host: limit}, failed_connects=self._failed_connects,
            group_addresses=keeps_address_turn(self._limits, self._separate, host),
        )

    def child(self, workdir: Path, beat: Callable[[], None], turns: TurnKeeper) -> dict[str, Any]:
        """Run the child of one import in ``workdir`` (``job.json`` written) with ``turns`` for the source's host; its
        ``done`` info, or :class:`Failed` with the code. Also the road of the trial run (``display_trial``)."""
        parent, child = self._context.Pipe(duplex=True)
        process = self._context.Process(target=self._target, args=(str(workdir), child), name="earthx-display",
                                        daemon=True)
        process.start()
        child.close()
        try:
            return self._watch(process, parent, beat, turns)
        finally:
            # The child leads a group with its tools (`display_child`): the whole group ends, never only the child.
            if process.pid is not None:
                with contextlib.suppress(ProcessLookupError, PermissionError):
                    os.killpg(process.pid, signal.SIGKILL)
            if process.is_alive():
                process.kill()
            process.join(10)
            parent.close()
            turns.close()

    def _watch(
        self, process: multiprocessing.process.BaseProcess, pipe: Any, beat: Callable[[], None], turns: TurnKeeper
    ) -> dict[str, Any]:
        final: tuple[str, Any] | None = None
        pipe_open = True
        last_word = time.monotonic()
        waiting_since: float | None = None
        while final is None:
            if pipe_open:
                due = turns.due_in()
                try:
                    if pipe.poll(min(0.5, due if due is not None else 0.5)):
                        message = pipe.recv()
                        last_word = time.monotonic()
                        final = self._read(message, turns, process, self._max_requests)
                    if turns.step():
                        pipe.send(("go",))
                except (EOFError, OSError):
                    pipe_open = False
                if turns.waiting:
                    last_word = time.monotonic()
                    waiting_since = waiting_since if waiting_since is not None else time.monotonic()
                    most = MAX_TURN_WAIT_S if self._max_turn_wait_s is None else self._max_turn_wait_s
                    waited = time.monotonic() - waiting_since
                    off = turns.due_in()
                    # Given up at once where the turn lies beyond the wait that is left (a pause, a far turn), else
                    # once the wait is over; the reason says what held it (B4).
                    if waited > most or (off is not None and off > most - waited):
                        holdup = getattr(turns, "holdup", lambda: None)()
                        raise Failed(TURN_CODES.get(holdup or "", "host_resting"),
                                     (f"rest:{holdup}",) if holdup else ())
                else:
                    waiting_since = None
            else:
                time.sleep(0.05)
            if final is None and not process.is_alive() and not (pipe_open and pipe.poll()):
                break
            beat()
            if final is None and time.monotonic() - last_word > STALL_SECONDS:
                process.kill()
                raise Failed("time_limit")
        process.join(self._config.terminate_grace_seconds)
        if final is None:
            killed = process.exitcode == -signal.SIGKILL
            LOGGER.warning("display child ended without a word", extra={"exitcode": process.exitcode})
            raise Failed("memory_limit" if killed else "child_crashed")
        if final[0] == "failed":
            raise Failed(*final[1])
        return final[1]

    @staticmethod
    def _read(
        message: Any, turns: TurnKeeper, process: multiprocessing.process.BaseProcess, max_requests: int = MAX_REQUESTS
    ) -> tuple[str, Any] | None:
        """One message of the child: its end, or a turn asked for or accounted; another shape ends it as ``rejected``."""
        try:
            if isinstance(message, tuple) and message:
                if message[0] == "progress":
                    return None
                if message[0] == "done" and len(message) == 2 and isinstance(message[1], dict):
                    return ("done", message[1])
                if message[0] == "failed" and len(message) in (2, 3) and isinstance(message[1], str):
                    code = message[1]
                    if not display_imports.is_code(code):
                        return ("failed", ("unknown", ()))
                    said = message[2] if len(message) == 3 and isinstance(message[2], list) else []
                    detail = tuple(item for item in said if display_imports.is_detail(item))[: display_imports.MAX_DETAIL]
                    return ("failed", (code, detail))
                if take_turn_message(turns, message, max_requests=max_requests):
                    return None
            raise ValueError("a message of the wrong shape")
        except ValueError:
            process.kill()
            raise Failed("rejected") from None
