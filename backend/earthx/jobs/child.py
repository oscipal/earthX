"""The child process of one run: the worker core and nothing else (adr/0013 §5.3, §6.2).

`jobs` starts it with ``multiprocessing.get_context("spawn")`` and a pipe. It knows no
database, no queue and no object store (KLAERUNGEN B9): this module imports `processing`,
`earthx.logging` and the standard library, and `earthx/jobs/__init__.py` imports nothing, so a child never
loads psycopg or the supervisor. ``test_child.py`` starts one and reads ``sys.modules``.

What goes over the pipe, child to supervisor:

* ``("progress", done, total, peak_mb)`` after every block;
* ``("done", info)`` when the run finished and its files lie in the work directory:
  ``result.tif`` and ``mask.tif``, or ``export.zip`` for an export (M4-11a), named in
  ``info["files"]``; ``info`` is plain data about the result, never an address or a coordinate;
* ``("failed", kind, {"error": name})``, ``kind`` a short name from :func:`~earthx.processing.failure_kind` and
  ``name`` the class of the error (never its text), which the supervisor writes to its log (M6-36).

And supervisor to child: ``("key", values)`` first, for a run whose files lie on a key host (M5-48 §2.3): the values
of the user's key, which the supervisor had from `api` over the socket and keeps nothing of. The child decides itself
from the hosts of its recipe whether it needs one, waits :data:`~earthx.processing.keyed.KEY_WAIT_S` for it and
otherwise fails as ``credential_missing``; it writes the key nowhere and dumps no core. Then ``"cancel"``, read between
blocks. The callback then raises
:class:`~earthx.processing.RunCancelled`, the core removes its files, and the child
reports ``("failed", "cancelled")``.

Turns of the hosts it reads (M6-26): before every read of a source with a line in ``hosts.yaml`` the child sends
``("pace", host)`` and waits for ``("go",)``; after it, ``("account", host, requests, failed, retry_after, kind)``,
``kind`` one of the failed connections the guard counts (``connect_timeout``, ``refused``, ``unreachable``) or ``None``.
A ``"cancel"`` while it waits for its turn ends the run as between blocks (:class:`RunTurns`).

``peak_mb`` is ``VmHWM`` from ``/proc/self/status``, not ``ru_maxrss``: on Linux
``ru_maxrss`` survives ``exec`` and reports the parent's peak (plan M4-07a §9.3).
"""

from __future__ import annotations

import resource
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from earthx.logging import configure_logging
from earthx.processing import RunCancelled, failure_kind, run, run_failure_kind, worker_environment
from earthx.processing.errors import CredentialMissing
from earthx.processing.export import ExportResult, read_attachments
from earthx.processing.keyed import KEY_WAIT_S, key_provider_of, run_key_for
from earthx.processing.operators import REGISTRY
from earthx.processing.recipe import CropOutput
from earthx.processing.source_turns import host_line, pace_reads
from earthx.processing.upgrade import recipe_of_any_version

__all__ = ["RunTurns", "error_class", "guard", "high_water_mb", "run_child", "wait_for_key"]

RECIPE_NAME = "recipe.json"
#: How often a read waiting for its turn looks whether the run ended meanwhile (seconds).
_ANSWER_POLL_S = 0.2


def high_water_mb() -> float:
    """Peak resident memory of this process in MB; ``0.0`` where ``/proc`` has none."""
    try:
        for line in Path("/proc/self/status").read_text().splitlines():
            if line.startswith("VmHWM:"):
                return int(line.split()[1]) / 1024
    except (OSError, ValueError, IndexError):
        pass
    return 0.0


def error_class(error: BaseException) -> dict[str, str]:
    """What a run's failure tells the supervisor besides its kind: the class of the error, never its text (Q8).

    A kind of ``unknown`` says nothing; the class says where to look (M6-36).
    """
    return {"error": type(error).__name__}


def guard(
    conn: Any,
    work: Callable[[], None],
    *,
    detail: Callable[[BaseException], dict[str, str]] | None = None,
    name: Callable[[BaseException], str] = failure_kind,
) -> None:
    """Run ``work``; whatever it raises becomes ``("failed", kind)`` and nothing else leaves the child.

    With ``detail`` the message carries a third part, ``detail(error)``: short strings the supervisor writes to its log
    (the pyramid build says where and why; a run says the class of the error, :func:`error_class`). ``name`` gives
    the kind (a run also names a block that could not be read: :func:`~earthx.processing.run_failure_kind`).
    """
    try:
        work()
    except BaseException as error:  # noqa: BLE001 - the child's edge: every failure is named, none escapes
        try:
            kind = name(error)
            conn.send(("failed", kind) if detail is None else ("failed", kind, detail(error)))
        except OSError:
            pass  # the supervisor is gone; the run is its to settle
        finally:
            conn.close()


class RunTurns:
    """The turns of a run's reads (:class:`~earthx.readers.limits.ReadTurns`), asked of the supervisor over the pipe:
    it keeps them in Postgres with every other process that reads the host. The child knows no database (B9).

    Zarr asks from the threads of its loop, and a gathered read goes on in them after another key failed: one turn is
    asked at a time (a lock), and once the run is cancelled or over (:meth:`end`) no read asks again, it ends at once.
    """

    def __init__(self, conn: Any) -> None:
        self._conn = conn
        self._lock = threading.Lock()
        self._ended = threading.Event()

    def end(self) -> None:
        """The run is over: a read still under way in another thread asks for no turn and waits for none."""
        self._ended.set()

    def paces(self, host: str) -> bool:
        return host_line(host) is not None

    def timeout_s(self, host: str) -> float | None:
        line = host_line(host)
        return None if line is None else line.timeout_s

    def wait(self, host: str) -> None:
        """Ask for the host's turn and block until the supervisor gives it; a cancel in between ends the run."""
        with self._lock:
            if self._ended.is_set():
                raise RunCancelled()
            self._conn.send(("pace", host))
            while not self._conn.poll(_ANSWER_POLL_S):
                if self._ended.is_set():
                    raise RunCancelled()
            answer = self._conn.recv()
            if answer == "cancel":
                self._ended.set()
                raise RunCancelled()
            if answer != ("go",):
                raise RuntimeError("the supervisor answered a turn with something else")

    def account(
        self, host: str, requests: int, *, failed: bool = False, retry_after: float | None = None, kind: str | None = None
    ) -> None:
        """Tell the supervisor how many requests the read took and how it ended; with the supervisor gone, nothing."""
        try:
            self._conn.send(("account", host, int(requests), bool(failed), retry_after, kind))
        except OSError:
            self._ended.set()


def wait_for_key(conn: Any, timeout_s: float | None = None) -> dict[str, str]:
    """The values of the key, the first message of the supervisor; :class:`CredentialMissing` if none comes within
    ``timeout_s`` (:data:`KEY_WAIT_S`), :class:`RunCancelled` for a cancel instead."""
    deadline = time.monotonic() + (KEY_WAIT_S if timeout_s is None else timeout_s)
    while (left := deadline - time.monotonic()) > 0:
        if not conn.poll(min(left, _ANSWER_POLL_S)):
            continue
        message = conn.recv()
        if message == "cancel":
            raise RunCancelled()
        if (
            isinstance(message, tuple)
            and len(message) == 2
            and message[0] == "key"
            and isinstance(message[1], dict)
        ):
            return message[1]
        raise CredentialMissing("the supervisor sent something else before the key")
    raise CredentialMissing("no key came for a run that reads with one")


def _no_core() -> None:
    """A child that holds a key writes no core file of its memory (M5-48 §2.3)."""
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))


def _run(workdir: Path, conn: Any, transport: Any = None, resolve: Any = None) -> None:
    # A recipe the queue still holds from before version 2 is rewritten here, and gives the same values (adr/0020 §11).
    recipe = recipe_of_any_version((workdir / RECIPE_NAME).read_bytes(), REGISTRY)
    provider = key_provider_of(recipe.hrefs())
    if provider is None:
        _compute(workdir, conn, recipe, None)
        return
    _no_core()
    values = wait_for_key(conn)
    with run_key_for(provider, values, recipe.hrefs(), transport=transport, resolve=resolve) as key:
        _compute(workdir, conn, recipe, key)


def _compute(workdir: Path, conn: Any, recipe: Any, key: Any) -> None:
    def progress(done: int, total: int) -> None:
        conn.send(("progress", done, total, high_water_mb()))
        if conn.poll() and conn.recv() == "cancel":
            raise RunCancelled()

    attachments = read_attachments(workdir) if isinstance(recipe.output, CropOutput) else None
    turns = RunTurns(conn)
    pace_reads(turns)
    try:
        with worker_environment():
            result = run(recipe, workdir=workdir, progress=progress, attachments=attachments, key=key)
    finally:
        # Ended, not taken away: a read Zarr still has under way must not go to the source without a turn.
        turns.end()
    if isinstance(result, ExportResult):
        conn.send(("done", _export_info(result)))
        conn.close()
        return
    conn.send(
        (
            "done",
            {
                "files": ["result.tif", "mask.tif"],
                "properties": result.properties,
                "scaling": [applied.model_dump(mode="json") for applied in result.scaling],
                "blocks": result.blocks,
                "valid_pixels": result.valid_pixels,
                "resampled": result.meta.resampled,
                "engine": result.engine,
                "width": result.meta.width,
                "height": result.meta.height,
                "bands": len(result.meta.bands),
                "bytes": result.path.stat().st_size,
                "peak_mb": round(high_water_mb(), 1),
            },
        )
    )
    conn.close()


def _export_info(result: ExportResult) -> dict[str, Any]:
    """What the job knows of an export: counts, sizes, versions and the times of the run."""
    return {
        "files": [result.path.name],
        "members": list(result.members),
        "groups": result.groups,
        "assets": result.assets,
        "blocks": result.blocks,
        "engine": result.engine,
        "scaling": [],
        "attribution": list(result.attribution),
        "methods": result.methods,
        "notices": [notice.model_dump(mode="json") for notice in result.notices],
        "started": result.started.isoformat(),
        "finished": result.finished.isoformat(),
        "bytes": result.path.stat().st_size,
        "peak_mb": round(high_water_mb(), 1),
    }


def run_child(workdir: str, conn: Any) -> None:
    """The target of the child process: run the recipe in ``workdir/recipe.json`` there."""
    # A spawned child starts without the logging of its supervisor, and GDAL names the address of a file it could
    # not read in its messages; the lines would go to stderr as plain text (NM4-57).
    configure_logging()
    guard(conn, lambda: _run(Path(workdir), conn), detail=error_class, name=run_failure_kind)
