"""Stand-ins for the child of a vector import (adr/0039 A4; :mod:`earthx.jobs.display_child`).

They take ``(workdir, conn)`` like the real child and speak its messages: a turn on the host of the source, then the end.
The files they leave are a few bytes each; ``tiles.pmtiles`` holds ``0123456789`` and the read-back names bytes 2–5.
They import almost nothing, so a child that runs one stays light.
"""

from __future__ import annotations

import hashlib
import json
import os
import signal
import sys
import time
from pathlib import Path
from typing import Any

TILES = b"0123456789"
RESULT = {
    "outcome": "passed", "check_reason": "ok", "geometry": "polygon", "features": 3, "source_bytes": 99,
    "columns_dropped": 0, "west": 8.0, "south": 49.0, "east": 8.5, "north": 49.5, "min_zoom": 0, "max_zoom": 14,
    "tiles": 1, "peak_mb": 12.0, "readback": [{"z": 0, "x": 0, "y": 0, "offset": 2, "length": 4,
                                   "sha256": hashlib.sha256(TILES[2:6]).hexdigest()}],
}


def _turn(conn: Any, host: str) -> None:
    conn.send(("pace", host))
    assert conn.recv() == ("go",)
    conn.send(("account", host, 2, False, None))


def _files(workdir: str, result: dict) -> None:
    root = Path(workdir)
    job = json.loads((root / "job.json").read_text())
    assert job["source"].startswith("https://") and job["dataset_id"]
    assert "types" not in job or job["profile"] == "vector-service"
    (root / "data.fgb").write_bytes(b"fgb")
    (root / "tiles.pmtiles").write_bytes(TILES)
    (root / "style.json").write_text('{"version": 1}')
    (root / "result.json").write_text(json.dumps(result))


def succeed(workdir: str, conn: Any) -> None:
    _turn(conn, os.environ.get("DISPLAY_HOST", "data.example.org"))
    _files(workdir, RESULT)
    conn.send(("progress", 0, 1, 5.0))
    conn.send(("done", {"outcome": "passed", "peak_mb": 20.0}))
    conn.close()


def block_types(workdir: str, conn: Any) -> None:
    """A block of all types of a WFS (A24b): ``job.json`` carries the labels of its types, a file none."""
    job = json.loads((Path(workdir) / "job.json").read_text())
    assert job["types"] == {"bsp:a": "Gewässer", "bsp:b": "b"}, job
    succeed(workdir, conn)


def check_fails(workdir: str, conn: Any) -> None:
    _turn(conn, "data.example.org")
    _files(workdir, {**RESULT, "outcome": "failed", "check_reason": "empty", "readback": []})
    conn.send(("done", {"outcome": "failed", "peak_mb": 1.0}))
    conn.close()


def wrong_hash(workdir: str, conn: Any) -> None:
    _files(workdir, {**RESULT, "readback": [{**RESULT["readback"][0], "sha256": "0" * 64}]})
    conn.send(("done", {"outcome": "passed", "peak_mb": 1.0}))
    conn.close()


def note(workdir: str, conn: Any) -> None:
    conn.send(("failed", "zip_many"))
    conn.close()


def bad_code(workdir: str, conn: Any) -> None:
    conn.send(("failed", "Not a code: https://data.example.org/x"))
    conn.close()


def other_host(workdir: str, conn: Any) -> None:
    conn.send(("pace", "elsewhere.example.org"))
    time.sleep(30)


def killed(workdir: str, conn: Any) -> None:
    os.kill(os.getpid(), signal.SIGKILL)


def silent(workdir: str, conn: Any) -> None:
    sys.exit(3)


def tool_in_group(workdir: str, conn: Any) -> None:
    """Like the real child: leads a group, starts a long tool in it, then is killed for a turn it was not given."""
    import subprocess

    os.setpgrp()
    tool = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    (Path(workdir).parent / "tool.pid").write_text(str(tool.pid))
    conn.send(("pace", "elsewhere.example.org"))
    time.sleep(30)


def waits(workdir: str, conn: Any) -> None:
    conn.send(("pace", "data.example.org"))
    conn.recv()
    time.sleep(30)


def note_with_detail(workdir: str, conn: Any) -> None:
    conn.send(("failed", "zip_none", ["ext:.xtf", "ext:.ili", "dir:yes", "https://data.example.org/x", 7]))
    conn.close()


def service_pages(workdir: str, conn: Any) -> None:
    """A feature service (A4b): the job names its profile; three pages, each on its own turn of the host."""
    job = json.loads((Path(workdir) / "job.json").read_text())
    if job.get("profile") != "vector-service":
        conn.send(("failed", "tool_missing"))
        conn.close()
        return
    for _ in range(3):
        conn.send(("pace", "wfs.example.org"))
        assert conn.recv() == ("go",)
        conn.send(("account", "wfs.example.org", 1, False, None))
    _files(workdir, RESULT)
    conn.send(("done", {"outcome": "passed", "peak_mb": 8.0}))
    conn.close()
