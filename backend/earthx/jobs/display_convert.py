"""The thread that copies and reads raster files of the display way: claims a job, runs the child, uploads, reads back
(A14, docs/plans/anzeige/a14-raster-dateien.md §4.4, §4.5, §5.3; adr/0039 §6.2).

The second thread beside the vector import (:mod:`earthx.jobs.display_import`), the same pattern and, for the part that
is not about the files, the same code: it runs the child through a :class:`~earthx.jobs.display_import.DisplayImporter`
(the pipe, the turn of the host, the codes of a child that ended without a word). Not a recipe slot: a copy can take
half an hour and has no user. Its state is the row of `earthx_display_convert` (:mod:`earthx.jobs.display_converts`).

**One job, in the order it runs:**

1. ``job.json`` names the file, the way the probe chose (``direct`` or ``convert``) and the most the download may take
   (the least of 2 GB and the room left under the cap); a copy needs ``DISK_BYTES`` of the vector import free;
2. the child (:mod:`earthx.jobs.raster_child`) fetches the file through ``gateway`` on the host's turn and writes
   ``data.tif`` and ``look.json`` into the work directory (``convert``), or reads the file where it lies and writes
   nothing (``direct``); it checks tiles of the values either way and knows no database and no store;
3. a passed copy: **this thread uploads** both files to ``display/{dataset_id}/{version}/`` with ``checked-at`` and
   reads the three ranges named by the child back from the store, comparing their hashes (A4 F3). A direct block
   writes nothing;
4. the row closes as ``done`` with the numbers and the outcome of the check (a failed check uploads nothing and is
   ``done`` all the same), or with a code.

**The cap** (§4.5, F11 of A4b: one cap for all of ``display/``, ``WorkerConfig.display_store_max_bytes``). Before it
claims, the thread adds up what lies under ``display/`` and takes the room left. ``display_converts.hold`` marks the
queued copies that do not fit ``store_full`` and ``display_converts.claim`` passes over them, so a large file waits
while smaller ones behind it run. A file of unknown size runs with the room as its limit: the child says ``store_full``
where the download passes it, and the job goes back without using up an attempt, with the size it turned out to need.
Right before the upload the store is listed once more; files that no longer fit go back the same way and nothing is
uploaded. A store that cannot be listed runs no copy (a direct block, which writes nothing, still runs). Upkeep goes
on, so space comes free.

**How a job ends** besides that: as for the vector import (lease lost: nothing is written and the child is killed;
shutdown: the job is given back; the child's code; ``memory_limit``, ``child_crashed``, ``time_limit``, ``rejected``).

**Between jobs,** once an hour, the copies the step confirmed are extended and those past their term deleted.

The thread logs the outcome, the way, the attempt and the time, never an address or the id of a dataset.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import logging
import multiprocessing
import shutil
import threading
import time
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import psycopg

from earthx.jobs import display_converts
from earthx.jobs.config import WorkerConfig
from earthx.jobs.display_import import (
    DISK_BYTES,
    STORE_FULL,
    STORE_FULL_WAIT_S,
    DisplayImporter,
    Failed,
    free_bytes,
)
from earthx.jobs.entry import ChildTarget
from earthx.jobs.source_hosts import FailedConnects, HostTurns
from earthx.objectstore.display import (
    RASTER_FILES,
    delete_artifact,
    display_bytes,
    extend_artifact,
    read_range,
    upload_artifact,
)
from earthx.objectstore.errors import ObjectStoreError, ResultNotFound
from earthx.objectstore.results import Store

__all__ = ["MAX_SOURCE_BYTES", "WORKDIR", "DisplayConverter"]

LOGGER = logging.getLogger("earthx.jobs")

#: The most range requests a raster read in place may account in its one turn: a block per band and tile, 3 tiles and
#: up to 18 deeper ones, 16 bands at most (a 4-band COG with separate planes makes about 130).
MAX_DIRECT_REQUESTS = 10_000

#: The work directory of the one job of this container, inside ``WorkerConfig.workdir``.
WORKDIR = "display-convert"
#: The most a source may be (A14 §4.2); the download is limited to the least of this and the room left in the store.
MAX_SOURCE_BYTES = 2 * 1024**3
#: The names the core uses for its files; `jobs` may not import it in the supervisor, a test holds them together.
JOB_NAME, RESULT_NAME, DATA_NAME = "job.json", "result.json", "data.tif"


class _LeaseLost(Exception):
    """This attempt no longer owns the job."""


class _Shutdown(Exception):
    """The worker is stopping."""


class _NoRoom(Exception):
    """The files do not fit under the cap any more: the job goes back as ``store_full``, needing ``needed`` bytes."""

    def __init__(self, needed: int) -> None:
        super().__init__(STORE_FULL)
        self.needed = needed


class _Unlisted(Exception):
    """The store cannot be listed: the job goes back without a reason."""


class DisplayConverter:
    """The thread body: claim, copy or read, finish; one connection of its own."""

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
        source_limits: Mapping[str, HostTurns] | None = None,
        failed_connects: FailedConnects | None = None,
        address_separate: frozenset[str] = frozenset(),
    ) -> None:
        self._config = config
        self._store = store
        self._name = name
        self._stopping = stopping
        self._connect = connect
        self._database_ok = database_ok
        #: Runs the child and reads its messages, as for a vector import; only its target differs.
        self._runner = DisplayImporter(
            config, store, name=name, context=context, stopping=stopping, connect=connect, database_ok=database_ok,
            target=target if target is not None else ChildTarget("earthx.jobs.raster_child", "run_child"),
            max_requests=MAX_DIRECT_REQUESTS, source_limits=source_limits, failed_connects=failed_connects,
            address_separate=address_separate,
        )
        #: Whether jobs were held back by the cap when last looked at, so the change is logged once, not at every wait.
        self._full = False

    # --- the thread ------------------------------------------------------------------

    def run(self) -> None:
        """Claim and run until the worker stops; whatever goes wrong is logged by its class and the thread goes on."""
        conn: psycopg.Connection | None = None
        next_upkeep = time.monotonic() + self._config.cleanup_first_seconds
        while not self._stopping.is_set():
            try:
                conn = conn if conn is not None and not conn.closed else self._connect()
                # By the clock, also while jobs wait: copies run out after 30 days whatever the queue holds.
                if time.monotonic() >= next_upkeep:
                    next_upkeep = time.monotonic() + self._config.cleanup_seconds
                    self.upkeep(conn)
                if display_converts.waiting(conn) == 0:
                    self._database_ok()
                    self._stopping.wait(self._config.poll_seconds)
                    continue
                used = self.used()
                # A store that cannot be listed has no room to count: only a direct block, which writes nothing, runs.
                room = 0 if used is None else max(0, self._config.display_store_max_bytes - used)
                held = 0 if used is None else display_converts.hold(conn, room)
                if used is not None:
                    self._note(held, used)
                job = display_converts.claim(
                    conn, worker=self._name, lease_seconds=self._config.lease_seconds, room=room
                )
                self._database_ok()
                if job is None:
                    self._stopping.wait(STORE_FULL_WAIT_S if held or used is None else self._config.poll_seconds)
                    continue
                if self._stopping.is_set():
                    display_converts.release(conn, job)
                    break
                self.convert_one(conn, job, room)
            except psycopg.Error as error:
                LOGGER.warning(
                    "worker database error", extra={"where": "display_convert", "error": type(error).__name__}
                )
                if conn is not None:
                    with contextlib.suppress(psycopg.Error):
                        conn.close()
                conn = None
                self._stopping.wait(self._config.poll_seconds)
            except Exception as error:  # noqa: BLE001 - the job it held runs out its lease; only the class is logged
                LOGGER.error("display convert thread failed", extra={"error": type(error).__name__})
                self._stopping.wait(1.0)

    def used(self) -> int | None:
        """The bytes under ``display/``, vector files and raster copies together; ``None`` if it cannot be listed."""
        try:
            return display_bytes(self._store)
        except ObjectStoreError as error:
            LOGGER.warning("display store cannot be listed", extra={"error": type(error).__name__})
            return None

    def _note(self, held: int, used: int) -> None:
        """Log that jobs wait for room, and that they no longer do, once per change."""
        if held and not self._full:
            LOGGER.warning(
                "display store full",
                extra={"code": STORE_FULL, "used_gb": round(used / 1024**3, 2),
                       "cap_gb": round(self._config.display_store_max_bytes / 1024**3, 2), "held": held},
            )
        elif not held and self._full:
            LOGGER.info("display store below its cap", extra={"used_gb": round(used / 1024**3, 2)})
        self._full = bool(held)

    def upkeep(self, conn: psycopg.Connection) -> None:
        """Extend the copies the step confirmed (adr/0032 §5.3) and delete those past their term (adr/0039 §5.2).

        A row is marked before its files go, so that it is never ``done`` without them; a version whose files are no
        longer all there (the bucket rule was faster) is marked gone instead of extended.
        """
        extended = removed = 0
        try:
            for dataset_id, version, confirmed_at in display_converts.to_extend(conn):
                kept = extend_artifact(self._store, dataset_id, version, confirmed_at, files=RASTER_FILES)
                if kept < len(RASTER_FILES):
                    removed += display_converts.mark_expired(conn, dataset_id, version, gone=True)
                    continue
                extended += display_converts.mark_extended(conn, dataset_id, version, confirmed_at)
            for dataset_id, version in display_converts.expired(conn):
                if display_converts.mark_expired(conn, dataset_id, version):
                    removed += 1
                    delete_artifact(self._store, dataset_id, version)
        except ObjectStoreError as error:
            LOGGER.warning("display upkeep failed at the object store", extra={"error": type(error).__name__})
        if extended or removed:
            LOGGER.info("display copies kept up", extra={"extended": extended, "expired": removed})

    # --- one job ---------------------------------------------------------------------

    def convert_one(self, conn: psycopg.Connection, job: display_converts.Convert, room: int) -> str:
        """Run one claimed job to its end, with ``room`` bytes left in the store when it was claimed; the short name of
        how it ended, after the row says so."""
        started = time.monotonic()
        workdir = self._config.workdir / WORKDIR
        shutil.rmtree(workdir, ignore_errors=True)
        workdir.mkdir(parents=True)
        try:
            outcome = self._attempt(conn, job, workdir, started, room)
        finally:
            shutil.rmtree(workdir, ignore_errors=True)
        LOGGER.log(
            logging.INFO if outcome in ("passed", "failed_check", "released", STORE_FULL) else logging.WARNING,
            "display convert ended",
            extra={"mode": job.mode, "attempt": job.attempt, "outcome": outcome,
                   "seconds": round(time.monotonic() - started, 1)},
        )
        return outcome

    def _attempt(
        self, conn: psycopg.Connection, job: display_converts.Convert, workdir: Path, started: float, room: int
    ) -> str:
        beat = self._beater(conn, job)
        copy = job.mode == "convert"
        max_bytes = min(MAX_SOURCE_BYTES, room) if copy else MAX_SOURCE_BYTES
        try:
            if copy and free_bytes(workdir) < DISK_BYTES:
                raise Failed("disk_space")
            (workdir / JOB_NAME).write_text(
                json.dumps({"dataset_id": job.dataset_id, "source": job.source, "mode": job.mode, "format": job.format,
                            "max_bytes": max_bytes, "room_limited": copy and room < MAX_SOURCE_BYTES}),
                encoding="utf-8",
            )
            read_at = datetime.now(UTC)
            info = self._runner.child(workdir, beat, self._runner.turns(conn, job.host))
            result = json.loads((workdir / RESULT_NAME).read_text(encoding="utf-8"))
            result = {**result, "seconds": round(time.monotonic() - started, 1),
                      "peak_mb": max(float(result.get("peak_mb") or 0), float(info.get("peak_mb") or 0))}
            passed = result["outcome"] == "passed"
            if passed and copy:
                self._publish(conn, job, workdir, result, read_at, beat)
            try:
                finished = display_converts.finish_done(conn, job, result, checked_at=read_at)
            except psycopg.errors.CheckViolation:
                # A result the table refuses is a bug of the child, not of the database: nothing of it stays.
                if copy:
                    self._forget(conn, job)
                raise Failed("unknown") from None
            if not finished:
                return "lease_lost"
            return "passed" if passed else "failed_check"
        except Failed as failed:
            if failed.code == STORE_FULL:
                # The download passed the room: the file is larger than that (never counted as an attempt).
                return self._hold(conn, job, max_bytes + 1)
            if not display_converts.finish_failed(conn, job, failed.code, failed.detail):
                return "lease_lost"
            return failed.code
        except _NoRoom as no_room:
            return self._hold(conn, job, no_room.needed)
        except _Unlisted:
            display_converts.release(conn, job)
            return "released"
        except _LeaseLost:
            return "lease_lost"
        except _Shutdown:
            display_converts.release(conn, job)
            return "released"
        except psycopg.Error:
            raise
        except Exception as error:  # noqa: BLE001 - a bug is named by its class and tried once more
            LOGGER.error("display convert failed", extra={"error": type(error).__name__})
            display_converts.finish_failed(conn, job, "unknown")
            return "unknown"

    def _hold(self, conn: psycopg.Connection, job: display_converts.Convert, needed: int) -> str:
        """Give the job back as ``store_full`` needing ``needed`` bytes, so that it waits for that much room."""
        if not display_converts.release(conn, job, STORE_FULL, at_least=needed):
            return "lease_lost"
        self._note(1, self.used() or 0)
        return STORE_FULL

    def _publish(
        self,
        conn: psycopg.Connection,
        job: display_converts.Convert,
        workdir: Path,
        result: dict,
        read_at: datetime,
        beat: Callable[[], None],
    ) -> None:
        """Upload the copy and read the ranges the child named back from the store (A4 F3); a difference deletes it.

        The cap is checked once more first: other uploads may have used the room since the claim."""
        if not result.get("readback"):
            raise Failed("readback_failed")
        self._own(conn, job)
        try:
            needed = sum((workdir / name).stat().st_size for name in RASTER_FILES)
        except OSError:
            raise Failed("upload_failed") from None
        try:
            used = display_bytes(self._store)
        except ObjectStoreError as error:
            LOGGER.warning("display store cannot be listed", extra={"error": type(error).__name__})
            raise _Unlisted from None
        if used + needed > self._config.display_store_max_bytes:
            raise _NoRoom(needed)
        try:
            delete_artifact(self._store, job.dataset_id, job.version)
            # The lease is renewed while the files go up: a large `data.tif` takes longer than a lease.
            upload_artifact(self._store, job.dataset_id, job.version, workdir, checked_at=read_at, beat=beat,
                            files=RASTER_FILES)
            for place in result["readback"]:
                beat()
                try:
                    offset, length, digest = int(place["offset"]), int(place["length"]), str(place["sha256"])
                    stored = read_range(self._store, job.dataset_id, job.version, DATA_NAME, offset, length)
                except (KeyError, TypeError, ValueError):
                    raise Failed("readback_failed") from None
                if hashlib.sha256(stored).hexdigest() != digest:
                    raise Failed("readback_failed")
        except (Failed, _Shutdown):
            self._forget(conn, job)
            raise
        except (ObjectStoreError, ResultNotFound, OSError) as error:
            LOGGER.warning("display upload failed", extra={"error": type(error).__name__})
            self._forget(conn, job)
            raise Failed("upload_failed") from None

    def _beater(self, conn: psycopg.Connection, job: display_converts.Convert) -> Callable[[], None]:
        last = time.monotonic()

        def beat() -> None:
            nonlocal last
            if self._stopping.is_set():
                raise _Shutdown
            if time.monotonic() - last >= self._config.heartbeat_seconds:
                last = time.monotonic()
                if not display_converts.heartbeat(conn, job, self._config.lease_seconds):
                    raise _LeaseLost
                self._database_ok()

        return beat

    def _own(self, conn: psycopg.Connection, job: display_converts.Convert) -> None:
        if not display_converts.heartbeat(conn, job, self._config.lease_seconds):
            raise _LeaseLost
        self._database_ok()

    def _forget(self, conn: psycopg.Connection, job: display_converts.Convert) -> None:
        """Delete what this attempt uploaded, while the job is still its own."""
        if display_converts.heartbeat(conn, job, self._config.lease_seconds):
            with contextlib.suppress(ObjectStoreError):
                delete_artifact(self._store, job.dataset_id, job.version)
