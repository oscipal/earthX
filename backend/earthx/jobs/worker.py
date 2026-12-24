"""The supervisor: picks up runs, starts a child for each, keeps its lease, ends it (adr/0013 §5.2–§5.7).

One supervisor per worker container. It holds ``slots`` threads, each with a connection of
its own, one connection that listens for the wake-up call, and one for the sweeper and the
clean-up: with the default two slots, four connections. With ``pyramids`` it holds one more thread, ``overview``, with
a connection of its own: it builds overview pyramids in a child and is no slot (:mod:`earthx.jobs.overview_builder`).
With ``display`` it holds one more, ``display``, for the vector imports of the display way
(:mod:`earthx.jobs.display_import`), and with ``raster`` one more, ``display-convert``, for the raster copies of the same
way (:mod:`earthx.jobs.display_convert`), and with ``tables`` one more, ``table-import``, for the statistics tables
(:mod:`earthx.jobs.table_import`, A21c). A slot picks up a run, writes the recipe into a work directory, starts a child
through ``get_context("spawn")``, and then only watches: it reads the pipe, renews the lease, writes the progress,
passes on a cancel, and decides from what the child said, or did not say, how the run ends.

**What the supervisor never does.** It imports neither `processing` nor `submit`: it needs
no GDAL and no recipe model (plan M4-08a K3), and the child, which does, is named by
:class:`~earthx.jobs.entry.ChildTarget` and imported only there. It does not log a recipe,
a hash, an address, a coordinate or a job ID: a run's number, attempt and the name of the
failure (Q8, adr/0014 §4.7). Database errors are logged by their class name alone, because
the text of one can carry the value that violated a key.

**Why a thread watches rather than a heartbeat thread.** The lease is renewed from the slot's
own loop. A slot that hangs stops renewing, its lease runs out and the sweeper queues the
run again; a separate heartbeat thread would keep a hung slot's lease alive for ever.

**How a run ends**, in the order the checks run:

* the lease was lost (the heartbeat found another attempt or none, or a lease that had already run out: M6-36): the
  child is killed and nothing is written, the run is not ours; the sweeper ends an expired attempt as ``lease_lost``.
  The same check comes once more before a failure, a cancel or the runtime limit is written, for a child that ended
  before the next heartbeat; a result that is done is kept;
* shutdown: the child is terminated and the run goes back at once (:func:`~earthx.jobs.queue.release`);
* more than ``max_seconds`` of its own: the child is killed, ``runtime_exceeded``, no second attempt. The time it
  waited for the turns of its hosts does not count, up to :data:`MAX_STRETCH` times ``max_seconds`` in all (M6-26 §2.4),
  both on the supervisor's monotonic clock; a turn that lies beyond that ends the run as ``source_timeout`` (F2);
* a cancel was asked for: the child is told, and killed after ``cancel_grace_seconds``;
* the child sent ``done``: the result is uploaded under a result ID of this attempt and the
  run closes only if this attempt still owns it, else the upload is deleted again;
* the child sent ``failed``: its name decides, by :data:`~earthx.jobs.queue.RETRYABLE`;
* the child ended with no word, by a signal or not: ``child_crashed``, never a second
  attempt. An out-of-memory kill cannot be told from another ``SIGKILL`` (adr/0013 §5.6);
  the log line carries the signal number and the last peak the child reported.

**Turns per host (M6-26):** the child asks for the turn of each read of a source (``("pace", host)``, then
``("account", …)``, :mod:`earthx.jobs.source_hosts`); the slot takes it from Postgres with the places and spacing of
``hosts.yaml``, shared with the harvest, the pyramid builds and every other run, and answers ``("go",)``. A message of
the wrong shape ends the run as ``rejected``. One line ``source turns`` per host at the end: turns, requests, the seconds
waited; no address, no file.
"""

from __future__ import annotations

import contextlib
import json
import logging
import multiprocessing
import os
import re
import secrets
import shutil
import socket
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import Future, ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import psycopg

from earthx.jobs import key_socket, overview_upkeep, overviews, queue
from earthx.jobs.cleanup import cleanup
from earthx.jobs.config import WorkerConfig
from earthx.jobs.display_convert import WORKDIR as CONVERT_WORKDIR
from earthx.jobs.display_convert import DisplayConverter
from earthx.jobs.display_import import WORKDIR as DISPLAY_WORKDIR
from earthx.jobs.display_import import DisplayImporter
from earthx.jobs.entry import ChildTarget
from earthx.jobs.overview_builder import WORKDIR as OVERVIEW_WORKDIR
from earthx.jobs.overview_builder import OverviewBuilder
from earthx.jobs.source_hosts import FailedConnects, HostTurns, SourceHosts, TurnKeeper, take_turn_message
from earthx.jobs.table_import import WORKDIR as TABLE_WORKDIR
from earthx.jobs.table_import import TableImporter
from earthx.objectstore.errors import ObjectStoreError
from earthx.objectstore.results import FILES_META, Store, delete_result, file_facts, new_result_id, upload_result

__all__ = ["DISK_SPACE", "EXPORT_FILES", "RESULT_FILES", "Supervisor", "free_bytes", "spawn_context"]

LOGGER = logging.getLogger("earthx.jobs")

#: What a finished child leaves in its work directory and what is uploaded (plan M4-08a F4).
RESULT_FILES = ("result.tif", "mask.tif")

#: The error kind of a run that would not fit on the worker's disk (M4-11a); never tried again.
DISK_SPACE = "disk_space"


def free_bytes(path: Path) -> int:
    """Free bytes on the file system of ``path``; a seam of its own, so tests can set it."""
    return shutil.disk_usage(path).free


#: What an export leaves instead (M4-11a). The child names its files; a run with attachments is
#: an export and uploads these, any other run the two above, and nothing else.
EXPORT_FILES = ("export.zip",)

#: A run may take this many times its ``max_seconds`` in all, the time it waited for turns included (M6-26 §2.4).
MAX_STRETCH = 4
#: More requests than this for one read is no count a child can mean.
RUN_MAX_REQUESTS = 100_000

_RUN_DIRECTORY = re.compile(r"^\d+-\d+$")
_CLASS_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,63}")
#: The kinds of a keyed run's failure that `api` hears of, with the S3 code it checks the key for (M5-48 §2.6, H23).
_REFUSAL_CODES = {"credential_rejected": "SignatureDoesNotMatch", "credential_unknown": "InvalidAccessKeyId"}
_SPAWN = multiprocessing.get_context("spawn")


def spawn_context() -> multiprocessing.context.BaseContext:
    """The one way a child of `jobs` is started (adr/0013 §10a F3), also for the trial of the vector import."""
    return _SPAWN


@dataclass
class _Watched:
    """What the supervisor learned about one child while it ran."""

    final: tuple[str, Any] | None = None
    killed_for: str | None = None
    peak_mb: float = 0.0
    blocks: int = 0
    exitcode: int | None = None
    cancel_sent_at: float | None = None
    #: The class of the error the child failed with (``("failed", kind, {"error": name})``); only the name, for the log.
    error_class: str | None = None
    last_percent: int = -1
    last_write: float = field(default=0.0)
    #: Seconds the child waited for its turns, and since when it waits for the one it asked for (M6-26 §2.4).
    waited: float = 0.0
    asked_at: float | None = None
    asked_host: str = ""
    #: Per host: turns, requests and seconds waited, for the line ``source turns``.
    hosts: dict[str, list[float]] = field(default_factory=dict)

    def waited_until(self, now: float) -> float:
        """The seconds waited for turns, the one asked for now included."""
        return self.waited + (now - self.asked_at if self.asked_at is not None else 0.0)

    def took(self, message: tuple[Any, ...]) -> None:
        """Note a turn asked for (from now on the child waits) or the requests of one accounted for."""
        host = message[1]
        counts = self.hosts.setdefault(host, [0, 0, 0.0])
        if message[0] == "pace":
            counts[0] += 1
            self.asked_at, self.asked_host = time.monotonic(), host
        else:
            counts[1] += message[2]

    def given(self, now: float) -> None:
        """The turn asked for is given: its wait counts, the child reads."""
        if self.asked_at is not None:
            seconds = now - self.asked_at
            self.waited += seconds
            self.hosts[self.asked_host][2] += seconds
            self.asked_at = None


class Supervisor:
    """The slots, the listener and the maintenance thread of one worker container."""

    def __init__(
        self,
        config: WorkerConfig,
        store: Store,
        *,
        target: Callable[[str, Any], None] | None = None,
        name: str | None = None,
        pyramids: Mapping[str, Sequence[str]] | None = None,
        overview_target: Callable[[str, Any], None] | None = None,
        source_limits: Mapping[str, HostTurns] | None = None,
        turn_limits: Mapping[str, HostTurns] | None = None,
        failed_connects: FailedConnects | None = None,
        address_separate: frozenset[str] = frozenset(),
        display: bool = False,
        display_target: Callable[[str, Any], None] | None = None,
        raster: bool = False,
        raster_target: Callable[[str, Any], None] | None = None,
        tables: bool = False,
        table_target: Callable[[str, Any], None] | None = None,
        key_socket: Path | None = None,
    ) -> None:
        self.config = config
        self.store = store
        #: The directory of `api`'s sockets that open the key of a keyed run (M5-48 §2.1); ``None``: no such runs here.
        self.key_socket = key_socket
        #: The datasets with an overview pyramid (``viewer.overview: pyramid``) and the hosts each one is read from
        #: (M5-30b part 8b). Plain data from the caller: the supervisor imports no registry and no `processing`.
        self.pyramids = {dataset_id: tuple(hosts) for dataset_id, hosts in (pyramids or {}).items()}
        self.target = target if target is not None else ChildTarget()
        self.name = name or f"{socket.gethostname()}-{os.getpid()}-{secrets.token_hex(2)}"
        self._context = _SPAWN
        self._stopping = threading.Event()
        #: The places and spacing of every host of ``hosts.yaml`` for runs and copies (M6-26), and the guard's limits.
        self.turn_limits = dict(turn_limits or {})
        self.failed_connects = failed_connects
        self._overview_builder = (
            OverviewBuilder(
                config,
                store,
                name=self.name,
                pyramids=self.pyramids,
                context=self._context,
                stopping=self._stopping,
                connect=self._connect,
                database_ok=self._database_ok,
                target=overview_target,
                source_limits=source_limits,
                failed_connects=failed_connects,
            )
            if self.pyramids
            else None
        )
        #: The vector imports of the display way (adr/0039 A4), only where the image carries their tools (stage `worker`).
        self._display_importer = (
            DisplayImporter(
                config,
                store,
                name=self.name,
                context=self._context,
                stopping=self._stopping,
                connect=self._connect,
                database_ok=self._database_ok,
                target=display_target,
                source_limits=self.turn_limits,
                failed_connects=failed_connects,
                address_separate=address_separate,
            )
            if display
            else None
        )
        #: The raster copies of the display way (A14): they need no tool of the image but the raster libraries every
        #: worker carries, so they do not wait for the tools of the vector imports.
        self._display_converter = (
            DisplayConverter(
                config,
                store,
                name=self.name,
                context=self._context,
                stopping=self._stopping,
                connect=self._connect,
                database_ok=self._database_ok,
                target=raster_target,
                source_limits=self.turn_limits,
                failed_connects=failed_connects,
                address_separate=address_separate,
            )
            if raster
            else None
        )
        #: The statistics tables of the display way (A21c): the readers of A21b, no tool of the image.
        self._table_importer = (
            TableImporter(
                config,
                store,
                name=self.name,
                context=self._context,
                stopping=self._stopping,
                connect=self._connect,
                database_ok=self._database_ok,
                target=table_target,
                source_limits=self.turn_limits,
                failed_connects=failed_connects,
                address_separate=address_separate,
            )
            if tables
            else None
        )
        self._wakes = [threading.Event() for _ in range(config.slots)]
        self._threads: list[threading.Thread] = []
        self._last_database_ok = 0.0
        self._started = False

    # --- life cycle -------------------------------------------------------------------

    def start(self) -> None:
        """Check the database, clear the work directory, start the threads. Raises if the database is not ready."""
        self._check_database()
        self._clear_workdir()
        self._stopping.clear()
        self._threads = [
            threading.Thread(target=self._listen, name="listen", daemon=True),
            threading.Thread(target=self._maintain, name="maintain", daemon=True),
            *(
                threading.Thread(target=self._slot, args=(index,), name=f"slot-{index}", daemon=True)
                for index in range(self.config.slots)
            ),
        ]
        if self._overview_builder is not None:
            # A thread of its own, not a slot: a build takes hours and must not hold one of the slots of the runs.
            self._threads.append(threading.Thread(target=self._overview_builder.run, name="overview", daemon=True))
        if self._display_importer is not None:
            # Like the pyramid: an import takes up to half an hour and must not hold a slot of the users' runs.
            self._threads.append(threading.Thread(target=self._display_importer.run, name="display", daemon=True))
        if self._display_converter is not None:
            self._threads.append(
                threading.Thread(target=self._display_converter.run, name="display-convert", daemon=True)
            )
        if self._table_importer is not None:
            self._threads.append(threading.Thread(target=self._table_importer.run, name="table-import", daemon=True))
        for thread in self._threads:
            thread.start()
        self._started = True
        LOGGER.info("worker started with %d slots", self.config.slots)

    def stop(self, timeout: float = 60.0) -> None:
        """Stop picking up, end the children, give their runs back, and wait for the threads."""
        self._stopping.set()
        for wake in self._wakes:
            wake.set()
        deadline = time.monotonic() + timeout
        for thread in self._threads:
            thread.join(max(0.0, deadline - time.monotonic()))
        self._started = False
        LOGGER.info("worker stopped")

    def healthy(self) -> bool:
        """The database was reached within ``health_seconds`` and every thread is alive (adr/0013 §5.3)."""
        if not self._started or self._stopping.is_set():
            return False
        recent = time.monotonic() - self._last_database_ok <= self.config.health_seconds
        socket_ready = self.key_socket is None or key_socket.socket_dir_ready(self.key_socket)
        return recent and socket_ready and all(thread.is_alive() for thread in self._threads)

    # --- database ---------------------------------------------------------------------

    def _connect(self) -> psycopg.Connection:
        return psycopg.connect(autocommit=True, connect_timeout=10, application_name="earthx-worker")

    def _database_ok(self) -> None:
        self._last_database_ok = time.monotonic()

    def _check_database(self) -> None:
        with self._connect() as conn:
            row = conn.execute("SELECT to_regclass('public.earthx_run')").fetchone()
            if row is None or row[0] is None:
                raise RuntimeError("the queue tables are missing: migration 006 (catalog-load) has not run")
        self._database_ok()

    def _clear_workdir(self) -> None:
        root = self.config.workdir
        root.mkdir(parents=True, exist_ok=True)
        for entry in root.iterdir():
            ours = _RUN_DIRECTORY.match(entry.name) or entry.name in (
                OVERVIEW_WORKDIR, DISPLAY_WORKDIR, CONVERT_WORKDIR, TABLE_WORKDIR
            )
            if ours and entry.is_dir() and not entry.is_symlink():
                shutil.rmtree(entry, ignore_errors=True)

    @staticmethod
    def _close(conn: psycopg.Connection | None) -> None:
        """Close a connection that failed; its own error says nothing more."""
        if conn is not None:
            with contextlib.suppress(psycopg.Error):
                conn.close()

    def _database_error(self, where: str, error: Exception) -> None:
        # The class only: the text of a database error can name the value that broke a key.
        LOGGER.warning("worker database error", extra={"where": where, "error": type(error).__name__})

    # --- the three kinds of thread ----------------------------------------------------

    def _listen(self) -> None:
        """Wake the slots when a run is placed, retried or cancelled; reconnect when the connection drops."""
        while not self._stopping.is_set():
            try:
                with self._connect() as conn:
                    conn.execute(f"LISTEN {queue.WAKE_CHANNEL}")
                    self._wake_all()  # whatever came in while there was no connection
                    while not self._stopping.is_set():
                        for _ in conn.notifies(timeout=1.0):
                            self._wake_all()
            except psycopg.Error as error:
                self._database_error("listen", error)
                self._stopping.wait(self.config.poll_seconds)
            except Exception as error:  # noqa: BLE001 - a thread that dies prints its text to stderr; only the class is logged
                LOGGER.error("listener failed", extra={"error": type(error).__name__})
                self._stopping.wait(self.config.poll_seconds)

    def _wake_all(self) -> None:
        for wake in self._wakes:
            wake.set()

    def _maintain(self) -> None:
        """Queue runs whose lease ran out; hourly ask for the pyramids that are missing, clean up what expired and sweep the pyramids.

        The sweep runs on one worker per round (:func:`~earthx.jobs.overview_upkeep.sweep_in_turn`).
        """
        conn: psycopg.Connection | None = None
        next_cleanup = time.monotonic() + self.config.cleanup_first_seconds
        while not self._stopping.is_set():
            try:
                conn = conn if conn is not None and not conn.closed else self._connect()
                handled = queue.requeue_expired(conn, backoff_seconds=self.config.backoff_seconds)
                self._database_ok()
                if handled:
                    LOGGER.warning("runs with a lost lease handled", extra={"runs": handled})
                if time.monotonic() >= next_cleanup:
                    round_started = time.monotonic()
                    next_cleanup = round_started + self.config.cleanup_seconds
                    # Database only, so before the clean-up, which can fail at the object store.
                    asked = overviews.request_missing(conn, self.pyramids)
                    if asked:
                        LOGGER.info("overview pyramids asked for", extra={"datasets": asked})
                    cleanup(conn, self.store)
                    # Its own step: the object store failing under the sweep leaves the clean-up above done.
                    try:
                        overview_upkeep.sweep_in_turn(
                            conn, self.store, worker=self.name, config=self.config, round_started=round_started
                        )
                    except ObjectStoreError as error:
                        LOGGER.warning("overview sweep failed at the object store", extra={"error": type(error).__name__})
            except psycopg.Error as error:
                self._database_error("maintain", error)
                self._close(conn)
                conn = None
            except ObjectStoreError as error:
                LOGGER.warning("clean-up failed at the object store", extra={"error": type(error).__name__})
            except Exception as error:  # noqa: BLE001 - see `_listen`
                LOGGER.error("maintenance failed", extra={"error": type(error).__name__})
            self._stopping.wait(self.config.sweep_seconds)

    def _slot(self, index: int) -> None:
        wake = self._wakes[index]
        conn: psycopg.Connection | None = None
        while not self._stopping.is_set():
            try:
                conn = conn if conn is not None and not conn.closed else self._connect()
                picked = queue.claim(conn, worker=self.name, lease_seconds=self.config.lease_seconds)
                self._database_ok()
                if picked is None:
                    wake.wait(self.config.poll_seconds)
                    wake.clear()
                    continue
                if self._stopping.is_set():
                    # Picked up in the moment of the shutdown: give it back before a child is started for it.
                    queue.release(conn, picked.run_id, picked.attempt)
                    break
                self._run_one(conn, picked)
            except psycopg.Error as error:
                self._database_error("slot", error)
                self._close(conn)
                conn = None
                self._stopping.wait(self.config.poll_seconds)
            except Exception as error:  # noqa: BLE001
                # Whatever it was, the run it held is not ended here: its lease runs out and the
                # sweeper queues it again. The class only, never the text (Q8).
                LOGGER.error("slot failed", extra={"error": type(error).__name__})
                self._stopping.wait(1.0)

    # --- one run ----------------------------------------------------------------------

    def _run_one(self, conn: psycopg.Connection, picked: queue.Claim) -> None:
        run_id, attempt = picked.run_id, picked.attempt
        workdir = self.config.workdir / f"{run_id}-{attempt}"
        started = time.monotonic()
        shutil.rmtree(workdir, ignore_errors=True)
        workdir.mkdir(parents=True)
        free = free_bytes(workdir)
        if free < picked.disk_bytes:
            shutil.rmtree(workdir, ignore_errors=True)
            # Before a child starts and without a second attempt (`disk_space` is not retryable):
            # the same run would find the same disk (Otto, 08.10.2026).
            queue.finish_failed(conn, run_id, attempt, DISK_SPACE, backoff_seconds=self.config.backoff_seconds)
            LOGGER.warning(
                "too little disk space for the run",
                extra={
                    "run": run_id,
                    "attempt": attempt,
                    "need_mb": round(picked.disk_bytes / 1e6),
                    "free_mb": round(free / 1e6),
                },
            )
            return
        try:
            (workdir / "recipe.json").write_text(json.dumps(picked.recipe), encoding="utf-8")
            if picked.attachments is not None:
                (workdir / "attachments.json").write_text(json.dumps(picked.attachments), encoding="utf-8")
            values = self._open_key(conn, picked) if picked.key_provider is not None else None
            if picked.key_provider is not None and values is None:
                return
            process, pipe = self._start_child(workdir)
            if values is not None:
                # The first message, before the child reads anything; the supervisor keeps nothing of it (§2.3).
                with contextlib.suppress(OSError):
                    pipe.send(("key", values))
                values = None
            try:
                watched = self._watch(conn, picked, process, pipe, started)
            finally:
                self._end_child(process, kill=True)
                pipe.close()
            outcome = self._conclude(conn, picked, watched, workdir)
        finally:
            shutil.rmtree(workdir, ignore_errors=True)
        LOGGER.info(
            "run ended",
            extra={
                "run": run_id,
                "attempt": attempt,
                "outcome": outcome,
                "seconds": round(time.monotonic() - started, 1),
                "peak_mb": round(watched.peak_mb, 1),
                "blocks": watched.blocks,
                "exitcode": watched.exitcode,
                **({"error_class": watched.error_class} if watched.error_class else {}),
            },
        )
        for host, (turns, requests, waited) in sorted(watched.hosts.items()):
            LOGGER.info(
                "source turns",
                extra={"run": run_id, "attempt": attempt, "host": host, "turns": int(turns), "requests": int(requests),
                       "waited_s": round(waited)},
            )

    def _open_key(self, conn: psycopg.Connection, picked: queue.Claim) -> dict[str, str] | None:
        """The values of the key of a keyed run from `api` (M5-48 §2.1), or ``None`` with the attempt ended: as
        ``credential_missing`` where `api` refuses, as ``key_unreachable`` (tried again) where no socket answers."""
        run_id, attempt = picked.run_id, picked.attempt
        kind: str | None = None
        if self.key_socket is None or picked.key_ticket is None:
            kind = "credential_missing"
        else:
            try:
                values = key_socket.open_key(self.key_socket, run_id, attempt, picked.key_ticket)
            except key_socket.KeyUnreachable:
                kind = "key_unreachable"
            else:
                if values is not None:
                    return values
                kind = "credential_missing"
        queue.finish_failed(conn, run_id, attempt, kind, backoff_seconds=self.config.backoff_seconds)
        LOGGER.warning("the key of the run was not opened", extra={"run": run_id, "attempt": attempt, "kind": kind})
        return None

    def _report_refusal(self, picked: queue.Claim, kind: str) -> None:
        """A refusal of the source goes to `api`, which checks the key (H23); the worker locks and deletes nothing."""
        code = _REFUSAL_CODES.get(kind)
        if kind in queue.ONCE_AGAIN and picked.attempt <= 1:
            return  # tried once more first: behind the provider's balancer a new key is not known everywhere yet
        if code is None or picked.key_provider is None or self.key_socket is None or picked.report_ticket is None:
            return
        if not key_socket.report_refusal(self.key_socket, picked.run_id, picked.attempt, picked.report_ticket, code):
            LOGGER.warning("the refusal of the key was not reported", extra={"run": picked.run_id,
                                                                            "attempt": picked.attempt})

    def _start_child(self, workdir: Path) -> tuple[multiprocessing.process.BaseProcess, Any]:
        parent, child = self._context.Pipe(duplex=True)
        process = self._context.Process(target=self.target, args=(str(workdir), child), name="earthx-run", daemon=True)
        process.start()
        child.close()
        return process, parent

    def _end_child(self, process: multiprocessing.process.BaseProcess, *, kill: bool = False) -> None:
        if process.is_alive():
            if kill:
                process.kill()
            else:
                process.terminate()
                process.join(self.config.terminate_grace_seconds)
                if process.is_alive():
                    process.kill()
        process.join(10)

    def _watch(
        self,
        conn: psycopg.Connection,
        picked: queue.Claim,
        process: multiprocessing.process.BaseProcess,
        pipe: Any,
        started: float,
    ) -> _Watched:
        """Read the child until it is over; keep the lease; give its turns; carry a cancel to it."""
        config, watched = self.config, _Watched()
        run_id, attempt = picked.run_id, picked.attempt
        last_beat = time.monotonic()
        pipe_open = True
        stretch = MAX_STRETCH * picked.max_seconds
        turns = TurnKeeper(SourceHosts(conn), self.turn_limits, failed_connects=self.failed_connects)
        try:
            while True:
                if pipe_open:
                    due = turns.due_in()
                    try:
                        if pipe.poll(min(0.5, config.heartbeat_seconds / 2, 0.5 if due is None else due)):
                            self._take(conn, picked, pipe, watched, turns, started + stretch)
                        if watched.killed_for is None and watched.final is None and turns.step():
                            pipe.send(("go",))
                            watched.given(time.monotonic())
                    except (EOFError, OSError):
                        pipe_open = False
                else:
                    time.sleep(0.05)
                now = time.monotonic()
                if watched.final is not None:
                    break
                if watched.killed_for == "rejected":
                    process.kill()
                    break
                if not process.is_alive() and not (pipe_open and pipe.poll()):
                    break
                if self._stopping.is_set():
                    watched.killed_for = "shutdown"
                    self._end_child(process)
                    break
                elapsed = now - started
                if turns.waiting and (turns.missed or elapsed > stretch):
                    # The turn lies beyond the time the run has: the host rests or is crowded (F2).
                    watched.killed_for = "turn"
                    process.kill()
                    break
                if elapsed - watched.waited_until(now) > picked.max_seconds or elapsed > stretch:
                    watched.killed_for = "runtime"
                    process.kill()
                    break
                if now - last_beat >= config.heartbeat_seconds:
                    last_beat = now
                    flag = queue.heartbeat(conn, run_id, attempt, config.lease_seconds)
                    self._database_ok()
                    if flag is None:
                        watched.killed_for = "lost"
                        process.kill()
                        break
                    self._pass_on_cancel(pipe, watched, flag)
                if (
                    watched.cancel_sent_at is not None
                    and now - watched.cancel_sent_at > config.cancel_grace_seconds
                    and process.is_alive()
                ):
                    watched.killed_for = "cancel"
                    process.kill()
                    break
        finally:
            turns.close()
        process.join(config.terminate_grace_seconds)
        watched.exitcode = process.exitcode
        return watched

    def _take(
        self,
        conn: psycopg.Connection,
        picked: queue.Claim,
        pipe: Any,
        watched: _Watched,
        turns: TurnKeeper,
        until: float,
    ) -> None:
        """One message of the child."""
        message = pipe.recv()
        if not isinstance(message, tuple) or not message:
            return
        kind = message[0]
        if kind in ("pace", "account"):
            try:
                take_turn_message(turns, message, max_requests=RUN_MAX_REQUESTS, until=until)
            except ValueError:
                watched.killed_for = "rejected"
                return
            watched.took(message)
        elif kind == "progress" and len(message) == 4:
            _, done, total, peak = message
            watched.peak_mb = max(watched.peak_mb, float(peak))
            watched.blocks = int(done)
            percent = int(100 * done / total) if total else 0
            now = time.monotonic()
            if percent != watched.last_percent and now - watched.last_write >= self.config.progress_seconds:
                watched.last_percent, watched.last_write = percent, now
                flag = queue.write_progress(conn, picked.run_id, picked.attempt, percent)
                self._database_ok()
                if flag is not None:
                    self._pass_on_cancel(pipe, watched, flag)
        elif kind == "done" and len(message) == 2 and isinstance(message[1], dict):
            watched.final = ("done", message[1])
            watched.peak_mb = max(watched.peak_mb, float(message[1].get("peak_mb", 0.0)))
        elif kind == "failed" and len(message) in (2, 3) and isinstance(message[1], str):
            watched.final = ("failed", message[1])
            said = message[2] if len(message) == 3 and isinstance(message[2], dict) else {}
            name = said.get("error")
            # A class name and nothing else gets into the log, whatever the child sent (Q8).
            watched.error_class = name if isinstance(name, str) and _CLASS_NAME.fullmatch(name) else None

    def _pass_on_cancel(self, pipe: Any, watched: _Watched, requested: bool) -> None:
        if requested and watched.cancel_sent_at is None:
            watched.cancel_sent_at = time.monotonic()
            with contextlib.suppress(OSError):
                pipe.send("cancel")

    def _conclude(self, conn: psycopg.Connection, picked: queue.Claim, watched: _Watched, workdir: Path) -> str:
        """Write how the run ended, as its attempt; returns a short name for the log."""
        run_id, attempt, config = picked.run_id, picked.attempt, self.config
        if watched.killed_for == "lost":
            return "lease_lost_here"
        if watched.killed_for == "shutdown":
            queue.release(conn, run_id, attempt)
            return "released"
        if watched.final is not None and watched.final[0] == "done":
            return self._upload_and_finish(conn, picked, watched.final[1], workdir)
        # The child may have ended in the first second after the machine woke, before the heartbeat came (its clock stood
        # still too): a lease that ran out is not ours to write an end under; the sweeper ends the attempt as `lease_lost`
        # and the run starts afresh (M6-36).
        if queue.heartbeat(conn, run_id, attempt, config.lease_seconds) is None:
            return "lease_lost_here"
        if watched.killed_for == "runtime":
            queue.finish_failed(conn, run_id, attempt, "runtime_exceeded", backoff_seconds=config.backoff_seconds)
            return "runtime_exceeded"
        if watched.killed_for in ("turn", "rejected"):
            kind = "source_timeout" if watched.killed_for == "turn" else "rejected"
            queue.finish_failed(conn, run_id, attempt, kind, backoff_seconds=config.backoff_seconds)
            return kind
        if watched.killed_for == "cancel" or watched.final == ("failed", "cancelled"):
            queue.finish_cancelled(conn, run_id, attempt)
            return "cancelled"
        if watched.final is not None:
            kind = watched.final[1]
            self._report_refusal(picked, kind)
        else:
            kind = "child_crashed"
            signal = -watched.exitcode if watched.exitcode is not None and watched.exitcode < 0 else None
            LOGGER.warning(
                "child ended without a word",
                extra={"run": run_id, "attempt": attempt, "signal": signal, "peak_mb": round(watched.peak_mb, 1)},
            )
        queue.finish_failed(conn, run_id, attempt, kind, backoff_seconds=config.backoff_seconds)
        return kind

    def _upload_and_finish(
        self, conn: psycopg.Connection, picked: queue.Claim, info: dict[str, Any], workdir: Path
    ) -> str:
        run_id, attempt = picked.run_id, picked.attempt
        files = tuple(info.get("files") or RESULT_FILES)
        expected = EXPORT_FILES if picked.attachments is not None else RESULT_FILES
        if files != expected:
            LOGGER.warning("child reported files it may not leave", extra={"run": run_id, "attempt": attempt})
            queue.finish_failed(conn, run_id, attempt, "unknown", backoff_seconds=self.config.backoff_seconds)
            return "unknown"
        result_id = new_result_id()
        facts: dict[str, dict[str, int]] = {}

        def upload() -> None:
            for name in files:
                if files == RESULT_FILES:
                    # Size and CRC of the bytes about to go up: `api` builds the ZIP of the result
                    # from them (M4-11b-1). Read here, under the heartbeat, not by the child (B9).
                    facts[name] = file_facts(workdir / name)
                upload_result(self.store, result_id, name, workdir / name, keyed=picked.key_provider)

        try:
            self._while_beating(conn, picked, upload)
        except ObjectStoreError as error:
            LOGGER.warning("upload failed", extra={"run": run_id, "attempt": attempt, "error": type(error).__name__})
            self._forget(result_id)
            queue.finish_failed(conn, run_id, attempt, "upload_failed", backoff_seconds=self.config.backoff_seconds)
            return "upload_failed"
        except OSError:
            self._forget(result_id)
            queue.finish_failed(conn, run_id, attempt, "unknown", backoff_seconds=self.config.backoff_seconds)
            return "unknown"
        except psycopg.Error:
            # The lease could not be renewed, so the run is probably not ours any more: the upload
            # belongs to no run. The bucket rule is the net if this delete fails too.
            self._forget(result_id)
            raise
        try:
            finished = queue.finish_successful(
                conn, run_id, attempt, result_id, {**info, FILES_META: facts} if facts else info
            )
        except psycopg.Error:
            self._forget(result_id)
            raise
        if finished:
            return "successful"
        # Another attempt owns the run now: this upload belongs to no run (adr/0013 §5.6).
        self._forget(result_id)
        return "shielded"

    def _forget(self, result_id: str) -> None:
        with contextlib.suppress(ObjectStoreError):
            delete_result(self.store, result_id)

    def _while_beating(self, conn: psycopg.Connection, picked: queue.Claim, work: Callable[[], None]) -> None:
        """Run ``work`` in a thread and renew the lease meanwhile: an upload can outlast a lease.

        If the heartbeat finds the run taken over, the upload still runs to its end; closing the
        run then fails on the attempt number and the upload is deleted again.
        """
        with ThreadPoolExecutor(max_workers=1, thread_name_prefix="upload") as pool:
            future: Future[None] = pool.submit(work)
            while True:
                try:
                    future.result(timeout=self.config.heartbeat_seconds)
                    return
                except FutureTimeout:
                    queue.heartbeat(conn, picked.run_id, picked.attempt, self.config.lease_seconds)
                    self._database_ok()
