"""Stand-ins for the child of a raster job (A14; :mod:`earthx.jobs.raster_child`).

They take ``(workdir, conn)`` like the real child and speak its messages. The files they leave are a few bytes each;
``data.tif`` holds ``0123456789`` and the read-back names bytes 2-5. The ``job.json`` they were given is copied to
``job-seen.json`` next to the work directory, so that a test can read what the thread asked for. They import almost
nothing, so a child that runs one stays light.
"""

from __future__ import annotations

import hashlib
import json
import os
import signal
import sys
from pathlib import Path
from typing import Any

DATA = b"0123456789"
LOOK = '{"look": "grey"}'
RESULT = {
    "mode": "convert", "outcome": "passed", "check_reason": "ok", "deep_outcome": "passed", "deep_reason": "ok",
    "bounds": [8.0, 49.0, 8.5, 49.5], "min_zoom": 0, "max_zoom": 12,
    "raster": {"mode": "convert", "format": "geotiff", "bands": 1, "data_type": "uint16", "nodata": None,
               "look": "grey", "rescale_min": 0.0, "rescale_max": 100.0, "unit": None},
    "look_data": {"colormap": None, "classes": None},
    "readback": [{"offset": 2, "length": 4, "sha256": hashlib.sha256(DATA[2:6]).hexdigest()}],
    "source_bytes": 99, "files": ["data.tif", "look.json"], "file_bytes": {"data.tif": len(DATA), "look.json": len(LOOK)},
    "peak_mb": 12.0,
}


def _turn(conn: Any, host: str) -> None:
    conn.send(("pace", host))
    assert conn.recv() == ("go",)
    conn.send(("account", host, 2, False, None))


def _job(workdir: str) -> dict:
    root = Path(workdir)
    text = (root / "job.json").read_text()
    (root.parent / "job-seen.json").write_text(text)
    job = json.loads(text)
    assert job["source"].startswith("https://") and job["dataset_id"] and job["mode"] in ("direct", "convert")
    return job


def _files(workdir: str, result: dict) -> None:
    root = Path(workdir)
    job = _job(workdir)
    if job["mode"] == "convert":
        (root / "data.tif").write_bytes(DATA)
        (root / "look.json").write_text(LOOK)
    (root / "result.json").write_text(json.dumps(result))


def succeed(workdir: str, conn: Any) -> None:
    job = _job(workdir)
    _turn(conn, os.environ.get("DISPLAY_HOST", "data.example.org"))
    if job["mode"] == "direct":
        result = {**RESULT, "mode": "direct", "source_bytes": None, "files": [], "file_bytes": {}, "readback": []}
    else:
        result = RESULT
    _files(workdir, result)
    conn.send(("progress", 0, 1, 5.0))
    conn.send(("done", {"outcome": "passed", "peak_mb": 20.0}))
    conn.close()


def check_fails(workdir: str, conn: Any) -> None:
    _turn(conn, "data.example.org")
    _files(workdir, {**RESULT, "outcome": "failed", "check_reason": "empty", "deep_outcome": None, "deep_reason": None,
                     "readback": []})
    conn.send(("done", {"outcome": "failed", "peak_mb": 1.0}))
    conn.close()


def wrong_hash(workdir: str, conn: Any) -> None:
    _files(workdir, {**RESULT, "readback": [{**RESULT["readback"][0], "sha256": "0" * 64}]})
    conn.send(("done", {"outcome": "passed", "peak_mb": 1.0}))
    conn.close()


def no_readback(workdir: str, conn: Any) -> None:
    _files(workdir, {**RESULT, "readback": []})
    conn.send(("done", {"outcome": "passed", "peak_mb": 1.0}))
    conn.close()


def bad_range(workdir: str, conn: Any) -> None:
    _files(workdir, {**RESULT, "readback": [{"offset": "two", "length": 4, "sha256": "0" * 64}]})
    conn.send(("done", {"outcome": "passed", "peak_mb": 1.0}))
    conn.close()


def refused_by_the_table(workdir: str, conn: Any) -> None:
    """A passed result that the CHECKs of migration 049 refuse: a passed check with a reason other than ``ok``."""
    _files(workdir, {**RESULT, "check_reason": "empty"})
    conn.send(("done", {"outcome": "passed", "peak_mb": 1.0}))
    conn.close()


def store_full(workdir: str, conn: Any) -> None:
    _job(workdir)
    conn.send(("failed", "store_full", []))
    conn.close()


def note(workdir: str, conn: Any) -> None:
    _job(workdir)
    conn.send(("failed", "too_large", ["head:binary"]))
    conn.close()


def bad_code(workdir: str, conn: Any) -> None:
    conn.send(("failed", "Not a code: https://data.example.org/x"))
    conn.close()


def other_host(workdir: str, conn: Any) -> None:
    import time

    conn.send(("pace", "elsewhere.example.org"))
    time.sleep(30)


def killed(workdir: str, conn: Any) -> None:
    os.kill(os.getpid(), signal.SIGKILL)


def silent(workdir: str, conn: Any) -> None:
    sys.exit(3)
