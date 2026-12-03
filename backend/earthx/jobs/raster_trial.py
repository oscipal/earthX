"""A small trial of the raster job on real files, for Otto's machine (A14a, a14-raster-dateien.md §10).

``python -m earthx.jobs.raster_trial --max-files N --json /run/raster.json`` in the container of the worker (stage
``worker``, with its memory limit). It picks at most ``N`` raster files of published listed entries, one per host, and
runs each through the real child of a raster job (:mod:`earthx.jobs.raster_child`) as a copy (``convert``, the way that
costs most): download through ``gateway``, the lossless COG, the look and the check of the values. It **writes nothing**
to the database or the object store: the files stay in a temporary folder that is deleted after each one, and the turns
per host are kept in this process (one request per host at a time, :data:`~earthx.jobs.display_import.SPACING_S` apart),
not in Postgres.

Its output names hosts, codes and numbers, never an address, a dataset id or a title.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
import threading
import time
from collections import Counter
from pathlib import Path
from typing import Any

import psycopg

from earthx.jobs.config import WorkerConfig
from earthx.jobs.display_convert import DATA_NAME, JOB_NAME, MAX_SOURCE_BYTES, RESULT_NAME
from earthx.jobs.display_import import DISK_BYTES, DisplayImporter, Failed, free_bytes
from earthx.jobs.display_trial import MAX_FILES, LocalTurns
from earthx.jobs.entry import ChildTarget
from earthx.jobs.worker import spawn_context
from earthx.logging import configure_logging

__all__ = ["FORMATS", "MAX_FILES", "main", "pick_sources"]

#: The formats of the profile `raster-file` (backend/catalog/profiles/display/raster-file.yaml), as the count reads them
#: (upper case, letters and digits only); `jobs` may not read the profile through `catalog`, a test holds the two
#: together.
FORMATS = ("TIFF", "TIF", "GEOTIFF", "COG", "JPEG2000", "JP2", "ASCIIGRID", "AAIGRID", "GRIDASCII", "ASC",
           "ESRIASCIIGRID", "IMG", "HFA", "ERDASIMAGINE")

# Plain `https` only, one file per host, spread by a hash.
_SOURCES = """
WITH r AS (
  SELECT e.dataset_id,
         upper(regexp_replace(coalesce(d->>'format', ''), '[^A-Za-z0-9]', '', 'g')) AS fmt,
         d->>'href' AS href
  FROM public.earthx_listed_entry e,
       jsonb_array_elements(CASE WHEN jsonb_typeof(e.content -> 'earthx:distributions') = 'array'
                                 THEN e.content -> 'earthx:distributions' ELSE '[]'::jsonb END) d
  WHERE e.state = 'published'
), f AS (
  SELECT dataset_id, href, fmt, lower(substring(href from '^https://([^/:?#@]+)')) AS host
  FROM r
  WHERE href ~ '^https://[^/?#\\s@]+([/?#]|$)' AND fmt = ANY(%(formats)s)
)
SELECT host, fmt, href FROM (
  SELECT DISTINCT ON (host) host, fmt, href, md5(dataset_id || %(seed)s) AS spread
  FROM f WHERE host IS NOT NULL ORDER BY host, md5(dataset_id || %(seed)s)
) one ORDER BY spread LIMIT %(limit)s
"""
_MB = 1024**2


def pick_sources(conn: psycopg.Connection, count: int, seed: str) -> list[tuple[str, str, str]]:
    """At most ``count`` files, one per host: ``(host, format, address)``. The address stays in this process."""
    rows = conn.execute(_SOURCES, {"seed": seed, "limit": count, "formats": list(FORMATS)}).fetchall()
    return [(row[0], row[1], row[2]) for row in rows]


def _one(importer: DisplayImporter, root: Path, host: str, fmt: str, href: str) -> dict[str, Any]:
    """The child on one file as a copy: its code and the numbers of the run; the folder is gone afterwards."""
    workdir = Path(tempfile.mkdtemp(prefix="file-", dir=root))
    started = time.monotonic()
    try:
        if free_bytes(workdir) < DISK_BYTES:
            return {"code": "disk_space", "seconds": 0.0}
        (workdir / JOB_NAME).write_text(
            json.dumps({"dataset_id": "trial", "source": href, "mode": "convert", "format": fmt.lower(),
                        "max_bytes": MAX_SOURCE_BYTES, "room_limited": False}),
            encoding="utf-8",
        )
        try:
            info = importer.child(workdir, lambda: None, LocalTurns(host))  # type: ignore[arg-type]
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
    parser.add_argument("--max-files", type=int, required=True, help=f"at most this many files, 1 to {MAX_FILES}")
    parser.add_argument("--json", type=Path, default=None, help="also write the results as JSON")
    parser.add_argument("--seed", default="a14", help="which files: another seed picks others")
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
        with psycopg.connect(autocommit=True, connect_timeout=10, application_name="earthx-raster-trial") as conn:
            conn.execute("SET default_transaction_read_only = on")
            sources = pick_sources(conn, args.max_files, args.seed)
    except psycopg.Error as error:
        # The class only: the text of a database error names the host and address of the database.
        print(f"Postgres nicht erreichbar ({type(error).__name__})", flush=True)
        return 3
    print(f"Raster-Probelauf: {len(sources)} Dateien, je Host eine", flush=True)
    root = Path(tempfile.mkdtemp(prefix="earthx-raster-trial-"))
    importer = DisplayImporter(
        WorkerConfig(workdir=root), None, name="trial", context=spawn_context(),  # type: ignore[arg-type]
        stopping=threading.Event(), connect=lambda: None, database_ok=lambda: None,  # type: ignore[arg-type,return-value]
        target=ChildTarget("earthx.jobs.raster_child", "run_child"),
    )
    files: list[dict[str, Any]] = []
    try:
        for index, (host, fmt, href) in enumerate(sources, start=1):
            outcome = {"host": host, "format": fmt, **_one(importer, root, host, fmt, href)}
            files.append(outcome)
            numbers = ", ".join(
                f"{key} {' '.join(value) if isinstance(value, list) else value}"
                for key, value in outcome.items() if key not in ("host", "format", "code") and value != []
            )
            print(f"  {index}/{len(sources)} {host} {fmt}: {outcome['code']} ({numbers})", flush=True)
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
