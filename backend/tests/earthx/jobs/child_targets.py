"""Stand-ins for the child process, and the real child with its sources put behind two seams.

A target takes ``(workdir, conn)`` like :func:`earthx.jobs.child.run_child` and speaks the
same messages over the pipe. They are module-level functions because a spawned process
finds its target by import; and they import almost nothing at the top, so a child that
runs one does not carry what the test process has loaded (psycopg, botocore, rasterio).

What a target does is chosen by environment variables the test sets before it starts the
supervisor: a spawned process inherits them.
"""

from __future__ import annotations

import os
import signal
import sys
import time
from pathlib import Path
from typing import Any


def _write_result(workdir: str) -> dict[str, Any]:
    (Path(workdir) / "result.tif").write_bytes(b"result-bytes")
    (Path(workdir) / "mask.tif").write_bytes(b"mask-bytes")
    return {"blocks": 2, "bytes": 12, "peak_mb": 1.0, "width": 4, "height": 4, "bands": 1, "properties": {}}


def _delay() -> float:
    return float(os.environ.get("CHILD_DELAY", "0"))


def succeed(workdir: str, conn: Any) -> None:
    """Two progress messages, ``CHILD_DELAY`` seconds apart, then result and mask."""
    conn.send(("progress", 1, 2, 1.0))
    time.sleep(_delay())
    conn.send(("progress", 2, 2, 1.0))
    conn.send(("done", _write_result(workdir)))
    conn.close()


def paced(workdir: str, conn: Any) -> None:
    """``CHILD_TURNS`` reads of ``CHILD_HOST``, each on its turn as the real child asks for it (M6-26), then a result.

    Each read ends as ``CHILD_ENDING`` says: ``ok``, or a failed connection of that kind (``refused`` and the like)."""
    host = os.environ["CHILD_HOST"]
    ending = os.environ.get("CHILD_ENDING", "ok")
    for _ in range(int(os.environ.get("CHILD_TURNS", "1"))):
        conn.send(("pace", host))
        if conn.recv() != ("go",):
            raise SystemExit(3)
        conn.send(("account", host, 1, ending != "ok", None, None if ending == "ok" else ending))
    succeed(workdir, conn)


def paced_like_the_child(workdir: str, conn: Any) -> None:
    """``CHILD_TURNS`` reads of ``CHILD_HOST`` through the child's own turns, which a cancel ends while they wait."""
    from earthx.jobs.child import RunTurns, error_class, guard

    host = os.environ["CHILD_HOST"]
    turns = RunTurns(conn)

    def work() -> None:
        conn.send(("progress", 0, 2, 1.0))
        for _ in range(int(os.environ.get("CHILD_TURNS", "1"))):
            turns.wait(host)
            turns.account(host, 1)
        succeed(workdir, conn)

    guard(conn, work, detail=error_class)


def pace_of_the_wrong_shape(workdir: str, conn: Any) -> None:
    """Asks for a turn with something that is no host, then waits for an answer that must not come."""
    conn.send(("pace", 7))
    conn.recv()


def fail(workdir: str, conn: Any) -> None:
    """Report ``CHILD_KIND`` as the failure."""
    conn.send(("progress", 1, 2, 1.5))
    conn.send(("failed", os.environ["CHILD_KIND"]))
    conn.close()


def fail_with_error(workdir: str, conn: Any) -> None:
    """Report ``CHILD_KIND`` with ``CHILD_ERROR`` as the third part, exactly as given (a class name, or something worse)."""
    conn.send(("progress", 1, 2, 1.5))
    conn.send(("failed", os.environ["CHILD_KIND"], {"error": os.environ["CHILD_ERROR"]}))
    conn.close()


def fail_late(workdir: str, conn: Any) -> None:
    """Report ``CHILD_KIND`` after ``CHILD_DELAY`` seconds, as a child does that ends in the first second after a long stop."""
    conn.send(("progress", 1, 2, 1.5))
    time.sleep(_delay())
    conn.send(("failed", os.environ["CHILD_KIND"], {"error": "RasterioIOError"}))
    conn.close()


def die_by_signal(workdir: str, conn: Any) -> None:
    """What the kernel's out-of-memory killer does: the child ends by ``SIGKILL`` with no word."""
    conn.send(("progress", 1, 4, 321.5))
    time.sleep(0.2)
    os.kill(os.getpid(), signal.SIGKILL)


def exit_silently(workdir: str, conn: Any) -> None:
    sys.exit(0)


def hang(workdir: str, conn: Any) -> None:
    """Ignores the cancel message and keeps going: only a kill ends it."""
    conn.send(("progress", 1, 100, 1.0))
    while True:
        time.sleep(0.05)


def cooperate(workdir: str, conn: Any) -> None:
    """Runs block by block and stops at the next one after the cancel message, like the core."""
    from earthx.jobs.child import guard
    from earthx.processing import RunCancelled

    def work() -> None:
        for block in range(1, 1000):
            conn.send(("progress", block, 1000, 1.0))
            if conn.poll() and conn.recv() == "cancel":
                raise RunCancelled()
            time.sleep(0.02)

    guard(conn, work)


def run_out_of_memory(workdir: str, conn: Any) -> None:
    """A real `MemoryError`: the address space is limited, then more is asked for, through the child's guard."""
    import resource

    from earthx.jobs.child import error_class, guard

    def work() -> None:
        conn.send(("progress", 1, 2, 1.0))
        limit = 700 * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
        blocks = [bytearray(100 * 1024 * 1024) for _ in range(20)]  # 2 GB against a limit of 700 MB
        conn.send(("done", {"blocks": len(blocks)}))

    guard(conn, work, detail=error_class)


def probe_modules(conn: Any) -> None:
    """What the child has loaded after it imported what `jobs` makes it import; `boto3` hidden as in the image."""
    import multiprocessing

    sys.modules["boto3"] = None  # type: ignore[assignment]
    import earthx.jobs.child  # noqa: F401

    loaded = sorted(name for name, module in sys.modules.items() if module is not None)
    conn.send((multiprocessing.get_start_method(), loaded))
    conn.close()


def probe_overview_modules(conn: Any) -> None:
    """What the child of a pyramid build has loaded after it imported what `jobs` makes it import; `boto3` hidden."""
    import multiprocessing

    sys.modules["boto3"] = None  # type: ignore[assignment]
    import earthx.jobs.overview_child  # noqa: F401

    loaded = sorted(name for name, module in sys.modules.items() if module is not None)
    conn.send((multiprocessing.get_start_method(), loaded))
    conn.close()


def measure_high_water(conn: Any) -> None:
    """The high-water mark before a 150 MB block, with it, and after it is freed, in a process of its own.

    A mark never falls (VmHWM): in a pytest worker it holds the peak of every test that ran there
    before, so the same measurement in the worker depends on which tests the worker got.
    """
    from earthx.jobs.child import high_water_mb

    before = high_water_mb()
    block = bytearray(150 * 1024 * 1024)
    block[::4096] = b"x" * len(block[::4096])  # touch the pages
    with_block = high_water_mb()
    del block
    conn.send((before, with_block, high_water_mb()))
    conn.close()


def end_to_end(workdir: str, conn: Any) -> None:
    """The real child on a synthetic scene: the readers' two last steps point at a local COG.

    ``CHILD_COG`` is the file. Everything else — `check_url`, the allowlist, the reader,
    the core — runs as in production (the seams of tests/earthx/processing/sources.py).
    `boto3` is hidden first, so the peak measured is the image's.
    """
    sys.modules["boto3"] = None  # type: ignore[assignment]
    import earthx.readers.access as read_access
    import earthx.readers.cog as cog_reader
    from earthx.jobs.child import run_child

    cog = os.environ["CHILD_COG"]
    cog_reader.vsicurl_path = lambda checked: cog
    read_access.resolve_host = lambda host, port=443: ("93.184.216.34",)
    run_child(workdir, conn)


def overview_end_to_end(workdir: str, conn: Any) -> None:
    """The real child of a pyramid build, its sources behind the two seams of `end_to_end`: ``CHILD_FILES`` maps address to file."""
    import json

    sys.modules["boto3"] = None  # type: ignore[assignment]
    import earthx.readers.access as read_access
    import earthx.readers.cog as cog_reader
    from earthx.jobs.overview_child import run_child

    files = json.loads(os.environ["CHILD_FILES"])
    cog_reader.vsicurl_path = lambda checked: files[getattr(checked, "url", str(checked))]
    read_access.resolve_host = lambda host, port=443: ("93.184.216.34",)
    run_child(workdir, conn)


def end_to_end_killed(workdir: str, conn: Any) -> None:
    """The real child as in :func:`end_to_end`, killed by a signal as soon as the first pass file is in the work directory.

    What the OOM killer does in the middle of a run: the core cannot clean up, the supervisor has to (NM4-71).
    """
    import threading

    def kill_when_a_pass_file_appears() -> None:
        while not list(Path(workdir).glob("pass-*.tif")):
            time.sleep(0.01)
        os.kill(os.getpid(), signal.SIGKILL)

    threading.Thread(target=kill_when_a_pass_file_appears, daemon=True).start()
    end_to_end(workdir, conn)


def fail_first_attempt(workdir: str, conn: Any) -> None:
    """The first attempt of a run fails with ``CHILD_KIND``; the next ones succeed. The work directory is `<run>-<attempt>`."""
    if int(Path(workdir).name.split("-")[1]) == 1:
        fail(workdir, conn)
    else:
        succeed(workdir, conn)


def done_without_files(workdir: str, conn: Any) -> None:
    """Claims success but wrote nothing."""
    conn.send(("done", {"blocks": 1}))
    conn.close()


def write_modules(workdir: str, conn: Any) -> None:
    """Write what this child has loaded to ``PROBE_OUT``, then say it failed (there is nothing to upload)."""
    import json

    sys.modules["boto3"] = None  # type: ignore[assignment]
    import earthx.jobs.child  # noqa: F401

    loaded = sorted(name for name, module in sys.modules.items() if module is not None)
    Path(os.environ["PROBE_OUT"]).write_text(json.dumps(loaded))
    conn.send(("failed", "unknown"))
    conn.close()


def by_item(workdir: str, conn: Any) -> None:
    """Behave as the first item of the recipe says: `ITEM_OK` succeeds, `ITEM_FAIL` fails, `ITEM_DIE` is killed."""
    import json

    recipe = json.loads((Path(workdir) / "recipe.json").read_text())
    item = recipe["inputs"][0]["groups"][0][0]
    {"ITEM_OK": succeed, "ITEM_FAIL": fail, "ITEM_DIE": die_by_signal}[item](workdir, conn)


def export(workdir: str, conn: Any) -> None:
    """An export's child: it finds the attachments `jobs` wrote and leaves ``export.zip``; ``CHILD_MARKER`` says it ran."""
    import json

    if os.environ.get("CHILD_MARKER"):
        Path(os.environ["CHILD_MARKER"]).write_text("started")

    attachments = json.loads((Path(workdir) / "attachments.json").read_text())
    (Path(workdir) / "export.zip").write_bytes(json.dumps(attachments).encode())
    conn.send(("done", {"files": ["export.zip"], "blocks": 3, "bytes": 1, "peak_mb": 1.0}))
    conn.close()


def name_a_foreign_file(workdir: str, conn: Any) -> None:
    """Claims success with a file the supervisor may not upload."""
    (Path(workdir) / "result.tif").write_bytes(b"x")
    (Path(workdir) / "notes.txt").write_bytes(b"x")
    conn.send(("done", {"files": ["result.tif", "notes.txt"], "blocks": 1}))
    conn.close()


def export_without_attachments(workdir: str, conn: Any) -> None:
    """Leaves ``export.zip`` for a run that is no export (it has no attachments)."""
    (Path(workdir) / "export.zip").write_bytes(b"x")
    conn.send(("done", {"files": ["export.zip"], "blocks": 1}))
    conn.close()


def with_key(workdir: str, conn: Any) -> None:
    """A keyed run's child (M5-48): its first message must be the key; the result names the fields it got, never the
    values. ``CHILD_KIND`` set: it fails with that kind once it has the key."""
    first = conn.recv() if conn.poll(10) else None
    if not (isinstance(first, tuple) and len(first) == 2 and first[0] == "key" and isinstance(first[1], dict)):
        conn.send(("failed", "credential_missing"))
        conn.close()
        return
    kind = os.environ.get("CHILD_KIND")
    if kind:
        conn.send(("failed", kind))
        conn.close()
        return
    info = _write_result(workdir)
    (Path(workdir) / "result.tif").write_bytes(("fields:" + ",".join(sorted(first[1]))).encode())
    conn.send(("done", {**info, "bytes": len((Path(workdir) / "result.tif").read_bytes())}))
    conn.close()
