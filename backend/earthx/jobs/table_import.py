"""The thread that imports statistics tables of the display way: claims a table, runs the child, uploads, reads back
(A21c PR 2; docs/plans/anzeige/a21-statistik-auf-der-karte.md §8.3, §8.4, §17.9).

A third thread beside the vector import (:mod:`earthx.jobs.display_import`) and the raster copy
(:mod:`earthx.jobs.display_convert`), the same pattern and, for the child, the same code: it runs the child through a
:class:`~earthx.jobs.display_import.DisplayImporter` (the pipe, the turn of the host, the codes of a child that ended
without a word). Its state is the row of `earthx_table_import` (:mod:`earthx.jobs.table_imports`).

**One table, in the order it runs:**

1. the keys of the built boundary sets of the source's country go from `earthx_boundary_key` into ``sets.json`` of the
   work directory (name, area, extent; A21a), and ``job.json`` names the table, the country, the version and the most
   the download may take (:data:`MAX_SOURCE_BYTES`, the cap of the probe, plan §5.5);
2. the child (:mod:`earthx.jobs.table_child`) fetches the table through ``gateway`` on the host's turn, waiting out a
   Crawl-delay up to 30 s, reads it with the readers of A21b in the scheme of the country, matches its keys and checks
   it (plan §8.4); it knows no database and no store;
3. a passed table: **this thread uploads** ``values.json.gz`` to ``display/{dataset_id}/{version}/`` with
   ``checked-at`` and reads it back whole, comparing its hash (A4 F3);
4. the row closes as ``done`` with the outcome of the check and its numbers (a failed check uploads nothing and is
   ``done`` all the same), or with a code (a table the reader cannot read, a fetch that failed).

**One address, one download** (A3, Otto 21.12.2026): where another entry's import of the same address and version is
``done``, steps 1–3 fall away: its result is taken over (detail ``reused``) and a passed one's file of values is copied
within the store and read back; only when that file is gone is the table fetched.

**The cap** (F11 of A4b: one cap for all of ``display/``): before it claims, the thread adds up what lies under
``display/``; at the cap the table goes back as ``store_full`` without using up an attempt, as for the vector import.

**Between tables,** once an hour, the files the step confirmed are extended and those past their term deleted. Only
``values.json.gz`` is touched, here and at the upload: another file of the same entry under the same prefix stays.

The thread logs the outcome, the attempt and the time, never an address, a key, a name or the id of a dataset.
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

from earthx.jobs import table_imports
from earthx.jobs.config import WorkerConfig
from earthx.jobs.display_import import STORE_FULL, STORE_FULL_WAIT_S, TURN_FAILURES, DisplayImporter, Failed
from earthx.jobs.entry import ChildTarget
from earthx.jobs.source_hosts import FailedConnects, HostTurns
from earthx.objectstore.display import (
    TABLE_FILES,
    artifact_prefix,
    delete_artifact,
    display_bytes,
    extend_artifact,
    read_range,
    upload_artifact,
)
from earthx.objectstore.errors import ObjectStoreError, ResultNotFound
from earthx.objectstore.results import Store

__all__ = ["MAX_SOURCE_BYTES", "WORKDIR", "TableImporter", "result_row", "write_sets"]

LOGGER = logging.getLogger("earthx.jobs")

#: The work directory of the one table of this container, inside ``WorkerConfig.workdir``.
WORKDIR = "table-import"
#: The most a table may be, as the probe allows (``probe.max_bytes`` of the profile ``table``, plan §5.5).
MAX_SOURCE_BYTES = 50 * 1024**2
#: The most requests a table may account in its one turn: the file, a redirect or two.
MAX_REQUESTS = 10
#: The longest a table import waits for the turn of its host (B4, Otto 22.12.2026): the longest Crawl-delay it waits
#: out (30 s, the bound of the gateway) and a margin for the spacing and a place coming free. A turn further off, a
#: pause of the host or places held longer give the import back at once instead of holding the thread for minutes.
TURN_WAIT_S = 45.0
#: When an import given back for its host's turn is due again; the queue takes the others first meanwhile.
TURN_RETRY_S = 600.0
#: The names the core uses for its files; `jobs` may not import it in the supervisor, a test holds them together.
JOB_NAME, RESULT_NAME, VALUES_NAME, SETS_NAME = "job.json", "result.json", "values.json.gz", "sets.json"
PRINT_NAME = "layout-print.txt"

_SETS = """
SELECT set_id, to_char(stand, 'YYYY-MM-DD') FROM public.earthx_boundary_set
WHERE status = 'built' AND country = %s ORDER BY set_id, stand
"""
_KEYS = """
SELECT key, name, area_km2, west, south, east, north FROM public.earthx_boundary_key
WHERE set_id = %s AND stand = %s::date
"""


def _layout_print(workdir: Path) -> str | None:
    """The layout print the core left beside a refusal of the reader (A28), or ``None``: one it did not write, or one of
    the wrong size, is not stored."""
    try:
        text = (workdir / PRINT_NAME).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    return text if 0 < len(text) <= table_imports.MAX_PRINT_CHARS else None


class _LeaseLost(Exception):
    """This attempt no longer owns the table."""


class _Shutdown(Exception):
    """The worker is stopping."""


def write_sets(conn: psycopg.Connection, country: str, path: Path) -> int:
    """Write the built boundary sets of ``country`` with their keys to ``path`` in the shape the core reads
    (:func:`earthx.processing.table_import.read_area_sets`); the number of sets. None is no failure: the core then
    answers ``no_boundaries``."""
    document = []
    for set_id, stand in conn.execute(_SETS, (country,)).fetchall():
        keys = {key: [name, area, west, south, east, north]
                for key, name, area, west, south, east, north in conn.execute(_KEYS, (set_id, stand)).fetchall()}
        document.append({"set_id": set_id, "stand": stand, "keys": keys})
    path.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
    return len(document)


def result_row(result: Mapping[str, Any], *, seconds: float, peak_mb: float) -> dict[str, Any]:
    """The numbers of the core's ``result.json`` as the columns of `earthx_table_import`, with the rows of a level that
    rests, the cause of repeated keys, the measures dropped as constant and the shape of the keys as details (F37, F40,
    A2, A5)."""
    bounds = result.get("bounds") or (None, None, None, None)
    detail = []
    if result.get("rows_resting"):
        detail.append(f"resting:{int(result['rows_resting'])}")
    found = [f"repeats:{result['repeats']}" if result.get("repeats") else "",
             f"constant:{int(result['measures_constant'])}" if result.get("measures_constant") else "",
             f"form:{result['key_form']}" if result.get("key_form") else ""]
    found += [f"keylen:{int(n)}:{int(count)}" for n, count in result.get("key_lengths") or ()]
    found += [f"share:{level}:{int(share)}" for level, share in (result.get("key_shares") or {}).items()]
    # what the table does not know yet is left out, not a failed import
    detail += [item for item in found if item and table_imports.is_result_detail(item)]
    return {
        "outcome": result["outcome"], "check_reason": result["check_reason"], "format": result["format"],
        "boundary_set": result.get("boundary_set"), "boundary_stand": result.get("boundary_stand"),
        "regions": result.get("regions"), "matched": result.get("matched"),
        "rows_other_level": result.get("rows_other_level"), "measures": result.get("measures"),
        "periods": result.get("periods"), "west": bounds[0], "south": bounds[1], "east": bounds[2], "north": bounds[3],
        "source_bytes": result.get("source_bytes"), "seconds": seconds, "peak_mb": peak_mb, "detail": detail,
        "layout_print": result.get("layout_print"), "recipe": result.get("recipe"),
    }


class TableImporter:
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
            target=target if target is not None else ChildTarget("earthx.jobs.table_child", "run_child"),
            max_requests=MAX_REQUESTS, source_limits=source_limits, failed_connects=failed_connects,
            address_separate=address_separate, max_turn_wait_s=TURN_WAIT_S,
        )
        self._full = False

    # --- the thread ------------------------------------------------------------------

    def run(self) -> None:
        """Claim and import until the worker stops; whatever goes wrong is logged by its class and the thread goes on."""
        conn: psycopg.Connection | None = None
        next_upkeep = time.monotonic() + self._config.cleanup_first_seconds
        while not self._stopping.is_set():
            try:
                conn = conn if conn is not None and not conn.closed else self._connect()
                if time.monotonic() >= next_upkeep:
                    next_upkeep = time.monotonic() + self._config.cleanup_seconds
                    self.upkeep(conn)
                job = table_imports.claim(conn, worker=self._name, lease_seconds=self._config.lease_seconds)
                self._database_ok()
                if job is None:
                    self._stopping.wait(self._config.poll_seconds)
                    continue
                if self._stopping.is_set():
                    table_imports.release(conn, job)
                    break
                if not self.room(conn, job):
                    self._stopping.wait(STORE_FULL_WAIT_S)
                    continue
                self.import_one(conn, job)
            except psycopg.Error as error:
                LOGGER.warning("worker database error", extra={"where": "table_import", "error": type(error).__name__})
                if conn is not None:
                    with contextlib.suppress(psycopg.Error):
                        conn.close()
                conn = None
                self._stopping.wait(self._config.poll_seconds)
            except Exception as error:  # noqa: BLE001 - the table it held runs out its lease; only the class is logged
                LOGGER.error("table import thread failed", extra={"error": type(error).__name__})
                self._stopping.wait(1.0)

    def room(self, conn: psycopg.Connection, job: table_imports.TableImport) -> bool:
        """Whether ``display/`` is below its cap; if not, ``job`` goes back without using up its attempt."""
        cap = self._config.display_store_max_bytes
        try:
            used = display_bytes(self._store)
        except ObjectStoreError as error:
            LOGGER.warning("display store cannot be listed", extra={"error": type(error).__name__})
            table_imports.release(conn, job)
            return False
        if used < cap:
            self._full = False
            return True
        if not self._full:
            LOGGER.warning(
                "display store full",
                extra={"code": STORE_FULL, "used_gb": round(used / 1024**3, 2), "cap_gb": round(cap / 1024**3, 2)},
            )
        self._full = True
        table_imports.release(conn, job, STORE_FULL)
        return False

    def upkeep(self, conn: psycopg.Connection) -> None:
        """Extend the files the step confirmed (adr/0032 §5.3) and delete those past their term (adr/0039 §5.2); a row
        is marked before its file goes, so that it is never ``done`` without it."""
        extended = removed = 0
        try:
            for dataset_id, version, confirmed_at in table_imports.to_extend(conn):
                if extend_artifact(self._store, dataset_id, version, confirmed_at, files=TABLE_FILES) < len(TABLE_FILES):
                    removed += table_imports.mark_expired(conn, dataset_id, version, gone=True)
                    continue
                extended += table_imports.mark_extended(conn, dataset_id, version, confirmed_at)
            for dataset_id, version in table_imports.expired(conn):
                if table_imports.mark_expired(conn, dataset_id, version):
                    removed += 1
                    delete_artifact(self._store, dataset_id, version, files=TABLE_FILES)
        except ObjectStoreError as error:
            LOGGER.warning("table upkeep failed at the object store", extra={"error": type(error).__name__})
        if extended or removed:
            LOGGER.info("table files kept up", extra={"extended": extended, "expired": removed})

    # --- one table -------------------------------------------------------------------

    def import_one(self, conn: psycopg.Connection, job: table_imports.TableImport) -> str:
        """Run one claimed table to its end; the short name of how it ended, after the row says so."""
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
            "table import ended",
            extra={"attempt": job.attempt, "outcome": outcome, "seconds": round(time.monotonic() - started, 1)},
        )
        return outcome

    def _attempt(self, conn: psycopg.Connection, job: table_imports.TableImport, workdir: Path, started: float) -> str:
        beat = self._beater(conn, job)
        try:
            if (twin := table_imports.twin(conn, job)) is not None and (
                ended := self._reuse(conn, job, twin, workdir, started, beat)
            ) is not None:
                return ended
            write_sets(conn, job.country, workdir / SETS_NAME)
            (workdir / JOB_NAME).write_text(
                json.dumps({"source": job.source, "country": job.country, "version": job.version,
                            "max_bytes": MAX_SOURCE_BYTES, "sets": str(workdir / SETS_NAME)}),
                encoding="utf-8",
            )
            read_at = datetime.now(UTC)
            info = self._runner.child(workdir, beat, self._runner.turns(conn, job.host))
            result = json.loads((workdir / RESULT_NAME).read_text(encoding="utf-8"))
            row = result_row(result, seconds=round(time.monotonic() - started, 1),
                             peak_mb=max(float(result.get("peak_mb") or 0), float(info.get("peak_mb") or 0)))
            passed = row["outcome"] == "passed"
            if passed:
                self._publish(conn, job, workdir, read_at, beat)
            try:
                finished = table_imports.finish_done(conn, job, row, checked_at=read_at)
            except (psycopg.errors.CheckViolation, ValueError):
                # A result the table refuses is a bug of the core, not of the database: nothing of it stays.
                if passed:
                    self._forget(conn, job)
                raise Failed("unknown") from None
            if not finished:
                return "lease_lost"
            return "passed" if passed else "failed_check"
        except Failed as failed:
            if failed.code in TURN_FAILURES:
                # The host's turn did not come in time (B4): back to the queue at once, the attempt not used up, and
                # due again later so that the imports of other hosts go first; the thread holds nothing meanwhile.
                if not table_imports.release(conn, job, failed.code, detail=failed.detail,
                                             after_seconds=TURN_RETRY_S):
                    return "lease_lost"
                return failed.code
            if not table_imports.finish_failed(conn, job, failed.code, failed.detail,
                                               layout_print=_layout_print(workdir)):
                return "lease_lost"
            return failed.code
        except _LeaseLost:
            return "lease_lost"
        except _Shutdown:
            table_imports.release(conn, job)
            return "released"
        except psycopg.Error:
            raise
        except Exception as error:  # noqa: BLE001 - a bug is named by its class and tried once more
            LOGGER.error("table import failed", extra={"error": type(error).__name__})
            table_imports.finish_failed(conn, job, "unknown")
            return "unknown"

    def _reuse(
        self, conn: psycopg.Connection, job: table_imports.TableImport, twin: table_imports.Twin, workdir: Path,
        started: float, beat: Callable[[], None],
    ) -> str | None:
        """Close ``job`` with the result of ``twin``, the import of another entry with the same address and version
        (A3): a passed one copies its file of values within the store and reads it back, so the table is fetched once.
        ``None`` where the twin's file is gone: the table is then imported as ever."""
        row = {**twin.result, "seconds": round(time.monotonic() - started, 1)}
        passed = row["outcome"] == "passed"
        if passed:
            try:
                size = sum(n for key, n in self._store.s3.list_sizes(artifact_prefix(twin.dataset_id, twin.version))
                           if key.rsplit("/", 1)[-1] == VALUES_NAME)
                data = read_range(self._store, twin.dataset_id, twin.version, VALUES_NAME, 0, size) if size else b""
            except (ObjectStoreError, ResultNotFound):
                data = b""
            if not data:
                return None
            (workdir / VALUES_NAME).write_bytes(data)
            self._publish(conn, job, workdir, twin.checked_at, beat)
        try:
            finished = table_imports.finish_done(conn, job, row, checked_at=twin.checked_at)
        except (psycopg.errors.CheckViolation, ValueError):
            if passed:
                self._forget(conn, job)
            raise Failed("unknown") from None
        if not finished:
            return "lease_lost"
        LOGGER.info("table import reused", extra={"outcome": row["outcome"]})
        return "passed" if passed else "failed_check"

    def _publish(
        self, conn: psycopg.Connection, job: table_imports.TableImport, workdir: Path, read_at: datetime,
        beat: Callable[[], None],
    ) -> None:
        """Upload ``values.json.gz`` and read it back whole from the store (A4 F3); a difference deletes it again."""
        self._own(conn, job)
        path = workdir / VALUES_NAME
        try:
            data = path.read_bytes()
            delete_artifact(self._store, job.dataset_id, job.version, files=TABLE_FILES)
            upload_artifact(self._store, job.dataset_id, job.version, workdir, checked_at=read_at, beat=beat,
                            files=TABLE_FILES)
            beat()
            stored = read_range(self._store, job.dataset_id, job.version, VALUES_NAME, 0, len(data))
            if hashlib.sha256(stored).digest() != hashlib.sha256(data).digest():
                raise Failed("readback_failed")
        except (Failed, _Shutdown):
            self._forget(conn, job)
            raise
        except (ObjectStoreError, ResultNotFound, OSError, ValueError) as error:
            LOGGER.warning("table upload failed", extra={"error": type(error).__name__})
            self._forget(conn, job)
            raise Failed("upload_failed") from None

    def _beater(self, conn: psycopg.Connection, job: table_imports.TableImport) -> Callable[[], None]:
        last = time.monotonic()

        def beat() -> None:
            nonlocal last
            if self._stopping.is_set():
                raise _Shutdown
            if time.monotonic() - last >= self._config.heartbeat_seconds:
                last = time.monotonic()
                if not table_imports.heartbeat(conn, job, self._config.lease_seconds):
                    raise _LeaseLost
                self._database_ok()

        return beat

    def _own(self, conn: psycopg.Connection, job: table_imports.TableImport) -> None:
        if not table_imports.heartbeat(conn, job, self._config.lease_seconds):
            raise _LeaseLost
        self._database_ok()

    def _forget(self, conn: psycopg.Connection, job: table_imports.TableImport) -> None:
        """Delete what this attempt uploaded, while the table is still its own."""
        if table_imports.heartbeat(conn, job, self._config.lease_seconds):
            with contextlib.suppress(ObjectStoreError):
                delete_artifact(self._store, job.dataset_id, job.version, files=TABLE_FILES)
