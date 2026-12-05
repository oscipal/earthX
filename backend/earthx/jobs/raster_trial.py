"""A small trial of the raster job on real files, for Otto's machine (A14a, a14-raster-dateien.md §10a).

``python -m earthx.jobs.raster_trial --drafts /tmp/raster-drafts.json --max-files N --json /run/raster.json`` in the
container of the worker (stage ``worker``, with its memory limit), after :mod:`earthx.discovery.raster_trial_probe` has
probed the files as the step does and written its drafts (P1, Otto 05.12.2026). It runs each draft through the real
child of a raster job (:mod:`earthx.jobs.raster_child`): as a copy (``convert``, the way that costs most) where the
copy is allowed, else as a direct read (a file over the limit with overviews, F4). It reads the drafts file once and
deletes it, since it holds addresses. It **writes nothing** to the database or the object store: the files stay in a
temporary folder that is deleted after each one, and the turns per host are kept in this process (one request per host
at a time, :data:`~earthx.jobs.display_import.SPACING_S` apart).

Its output names hosts, codes and numbers, never an address, a dataset id or a title.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import tempfile
import threading
import time
from collections import Counter
from pathlib import Path
from typing import Any, TypedDict

from earthx.jobs.config import WorkerConfig
from earthx.jobs.display_convert import DATA_NAME, JOB_NAME, MAX_DIRECT_REQUESTS, MAX_SOURCE_BYTES, RESULT_NAME
from earthx.jobs.display_import import DISK_BYTES, DisplayImporter, Failed, free_bytes
from earthx.jobs.display_trial import MAX_FILES, LocalTurns
from earthx.jobs.entry import ChildTarget
from earthx.jobs.worker import spawn_context
from earthx.logging import configure_logging

__all__ = ["MAX_FILES", "Draft", "main", "read_drafts"]

_MB = 1024**2
_FORMAT = re.compile(r"[a-z0-9_]{2,32}")


class Draft(TypedDict):
    """One draft of the probe: ``host``, ``format``, ``mode`` (how the child runs it), ``size`` and ``href``."""

    host: str
    format: str
    mode: str
    size: int | None
    href: str


def read_drafts(path: Path, count: int) -> list[Draft]:
    """At most ``count`` drafts of ``path``, which is deleted afterwards; :class:`ValueError` for a broken file."""
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    finally:
        path.unlink(missing_ok=True)
    if not isinstance(document, list):
        raise ValueError("the drafts are no list")
    drafts = []
    for item in document[:count]:
        if not isinstance(item, dict):
            raise ValueError("a draft is no object")
        host, fmt, mode, href, size = (item.get(key) for key in ("host", "format", "mode", "href", "size"))
        if not (isinstance(host, str) and isinstance(href, str) and href.startswith("https://")
                and isinstance(fmt, str) and _FORMAT.fullmatch(fmt) and mode in ("direct", "convert")
                and (size is None or (isinstance(size, int) and not isinstance(size, bool) and size >= 0))):
            raise ValueError("a draft lacks host, format, mode, size or address")
        # A copy as long as one is allowed; over the limit only the direct read the probe found (F4).
        way = "direct" if size is not None and size > MAX_SOURCE_BYTES else "convert"
        if way == "direct" and mode != "direct":
            raise ValueError("a draft over the limit that is not read in place")
        drafts.append(Draft(host=host, format=fmt, mode=way, size=size, href=href))
    return drafts


def _one(importer: DisplayImporter, root: Path, draft: Draft) -> dict[str, Any]:
    """The child on one draft: its code and the numbers of the run; the folder is gone afterwards."""
    workdir = Path(tempfile.mkdtemp(prefix="file-", dir=root))
    started = time.monotonic()
    try:
        if free_bytes(workdir) < DISK_BYTES:
            return {"code": "disk_space", "seconds": 0.0}
        (workdir / JOB_NAME).write_text(
            json.dumps({"dataset_id": "trial", "source": draft["href"], "mode": draft["mode"], "format": draft["format"],
                        "max_bytes": MAX_SOURCE_BYTES, "room_limited": False}),
            encoding="utf-8",
        )
        try:
            info = importer.child(workdir, lambda: None, LocalTurns(draft["host"]))  # type: ignore[arg-type]
        except Failed as failed:
            return {"code": failed.code, "detail": list(failed.detail), "seconds": round(time.monotonic() - started, 1)}
        result = json.loads((workdir / RESULT_NAME).read_text(encoding="utf-8"))
        data = workdir / DATA_NAME
        return {
            "code": "passed" if result["outcome"] == "passed" else f"check_{result['check_reason']}",
            "check_reason": result["check_reason"],
            "seconds": round(time.monotonic() - started, 1),
            "peak_mb": max(float(result.get("peak_mb") or 0), float(info.get("peak_mb") or 0)),
            "source_mb": round((result.get("source_bytes") or 0) / _MB, 1),
            "copy_mb": round(data.stat().st_size / _MB, 1) if data.exists() else 0.0,
        }
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


def _parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m earthx.jobs.raster_trial", description=__doc__.splitlines()[0])
    parser.add_argument("--drafts", type=Path, required=True, help="the drafts of earthx.discovery.raster_trial_probe")
    parser.add_argument("--max-files", type=int, required=True, help=f"at most this many files, 1 to {MAX_FILES}")
    parser.add_argument("--json", type=Path, default=None, help="also write the results as JSON")
    args = parser.parse_args(argv)
    if not 1 <= args.max_files <= MAX_FILES:
        parser.error(f"--max-files lies between 1 and {MAX_FILES}")
    return args


def _sums(files: list[dict[str, Any]]) -> dict[str, float]:
    return {key: round(sum(float(item.get(key) or 0) for item in files), 1)
            for key in ("seconds", "source_mb", "copy_mb")}


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(sys.argv[1:] if argv is None else argv)
    configure_logging()
    try:
        drafts = read_drafts(args.drafts, args.max_files)
    except (OSError, ValueError) as error:
        # The kind only: a broken file must not echo an address.
        print(f"Entwuerfe nicht lesbar ({type(error).__name__})", flush=True)
        return 3
    print(f"Raster-Probelauf: {len(drafts)} Dateien aus der Probe", flush=True)
    root = Path(tempfile.mkdtemp(prefix="earthx-raster-trial-"))
    importer = DisplayImporter(
        WorkerConfig(workdir=root), None, name="trial", context=spawn_context(),  # type: ignore[arg-type]
        stopping=threading.Event(), connect=lambda: None, database_ok=lambda: None,  # type: ignore[arg-type,return-value]
        target=ChildTarget("earthx.jobs.raster_child", "run_child"), max_requests=MAX_DIRECT_REQUESTS,
    )
    files: list[dict[str, Any]] = []
    try:
        for index, draft in enumerate(drafts, start=1):
            size = None if draft["size"] is None else round(draft["size"] / _MB, 1)
            outcome = {"host": draft["host"], "format": draft["format"], "mode": draft["mode"], "probe_mb": size,
                       **_one(importer, root, draft)}
            files.append(outcome)
            numbers = ", ".join(
                f"{key} {' '.join(value) if isinstance(value, list) else value}"
                for key, value in outcome.items() if key not in ("host", "format", "mode", "code") and value != []
            )
            print(f"  {index}/{len(drafts)} {draft['host']} {draft['format']} {draft['mode']}: {outcome['code']}"
                  f" ({numbers})", flush=True)
    finally:
        shutil.rmtree(root, ignore_errors=True)
    codes = Counter(item["code"] for item in files)
    sums = _sums(files)
    print("Ergebnis je Code: " + (", ".join(f"{code} {n}" for code, n in sorted(codes.items())) or "keine"), flush=True)
    print(f"Summen: {sums['seconds']} s, Quellen {sums['source_mb']} MB, Kopien {sums['copy_mb']} MB", flush=True)
    if args.json is not None:
        args.json.write_text(json.dumps({"files": files, "codes": dict(sorted(codes.items())), "sums": sums}, indent=2),
                             encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
