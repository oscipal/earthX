"""A small trial of the vector import on real files, for Otto's machine (A4, docs/plans/anzeige/a4-vektor.md §14).

``python -m earthx.jobs.display_trial --max-files N --json /run/vektor.json`` in the container of the worker (stage
``worker``, with its memory limit). It picks at most ``N`` vector files of published listed entries, one per host, and
runs each through the real child of an import (:mod:`earthx.jobs.display_child`): download through ``gateway``,
``ogr2ogr``, ``tippecanoe``, the check of three tiles. It **writes nothing** to the database or the object store and needs
no migration of this branch: the files stay in a temporary folder that is deleted after each one, and the turns per host
are kept in this process (one request per host at a time, :data:`~earthx.jobs.display_import.SPACING_S` apart), not in
Postgres.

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
from earthx.jobs.display_import import SPACING_S, DisplayImporter, Failed, tools_present
from earthx.jobs.worker import spawn_context
from earthx.logging import configure_logging

__all__ = ["LocalTurns", "MAX_FILES", "main", "pick_sources"]

#: The upper bound of a trial: a handful of files, never a run.
MAX_FILES = 50

# The formats of the profile `vector-file` (backend/catalog/profiles/display/vector-file.yaml), as the count of §9 read
# them; `jobs` may not read the profile through `catalog`. Plain `https` only, one file per host, spread by a hash.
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
  WHERE href ~ '^https://[^/?#\\s@]+([/?#]|$)'
    AND fmt IN ('SHP', 'SHAPE', 'SHAPEFILE', 'ESRISHAPEFILE', 'GPKG', 'GEOPACKAGE', 'GEOJSON', 'KML', 'KMZ',
                'FLATGEOBUF', 'FGB', 'GEOPARQUET', 'PARQUET', 'GML', 'ZIP')
)
SELECT host, fmt, href FROM (
  SELECT DISTINCT ON (host) host, fmt, href, md5(dataset_id || %(seed)s) AS spread
  FROM f WHERE host IS NOT NULL ORDER BY host, md5(dataset_id || %(seed)s)
) one ORDER BY spread LIMIT %(limit)s
"""


def pick_sources(conn: psycopg.Connection, count: int, seed: str) -> list[tuple[str, str, str]]:
    """At most ``count`` files, one per host: ``(host, format, address)``. The address stays in this process."""
    return [(row[0], row[1], row[2]) for row in conn.execute(_SOURCES, {"seed": seed, "limit": count}).fetchall()]


class LocalTurns:
    """The turns of one host for the trial, in this process: one request at a time, ``spacing`` apart.

    The interface of :class:`~earthx.jobs.source_hosts.TurnKeeper` that the watch of a child uses; nothing goes to the
    database, so the trial writes nothing there.
    """

    def __init__(self, host: str, spacing: float = SPACING_S) -> None:
        self._host = host
        self._spacing = spacing
        self._next = 0.0
        self._asked = False
        self._given = False

    @property
    def waiting(self) -> bool:
        return self._asked and not self._given

    def ask(self, host: str, *, until: float | None = None) -> None:
        # The host as the child names it (`host_of`, IDNA) may be spelt otherwise than the one from SQL: the first one
        # asked for is the host of this file.
        if self._asked:
            raise ValueError("a second turn while one is under way")
        self._host = host
        self._asked = True

    def due_in(self) -> float | None:
        return max(0.0, self._next - time.monotonic()) if self.waiting else None

    def step(self) -> bool:
        if self.waiting and time.monotonic() >= self._next:
            self._given = True
            return True
        return False

    def account(
        self, host: str, requests: int, failed: bool, retry_after: float | None, kind: str | None = None
    ) -> None:
        if host != self._host or not self._given:
            raise ValueError("an account for a turn not given")
        self._next = time.monotonic() + max(self._spacing * max(requests, 1), retry_after or 0.0)
        self.close()

    def close(self) -> None:
        self._asked = self._given = False


def _one(importer: DisplayImporter, root: Path, host: str, href: str) -> dict[str, Any]:
    workdir = Path(tempfile.mkdtemp(prefix="file-", dir=root))
    started = time.monotonic()
    try:
        (workdir / "job.json").write_text(json.dumps({"dataset_id": "trial", "source": href}), encoding="utf-8")
        try:
            info = importer.child(workdir, lambda: None, LocalTurns(host))  # type: ignore[arg-type]
        except Failed as failed:
            return {"code": failed.code, "detail": list(failed.detail), "seconds": round(time.monotonic() - started, 1)}
        result = json.loads((workdir / "result.json").read_text(encoding="utf-8"))
        return {
            "code": "passed" if result["outcome"] == "passed" else f"check_{result['check_reason']}",
            "seconds": round(time.monotonic() - started, 1),
            "peak_mb": max(float(result.get("peak_mb") or 0), float(info.get("peak_mb") or 0)),
            "features": result["features"],
            "geometry": result["geometry"],
            "source_mb": round(result["source_bytes"] / 1024**2, 1),
            "tiles_mb": round((workdir / "tiles.pmtiles").stat().st_size / 1024**2, 1),
            "columns_dropped": result["columns_dropped"],
        }
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


def _parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m earthx.jobs.display_trial", description=__doc__.splitlines()[0])
    parser.add_argument("--max-files", type=int, required=True, help=f"at most this many files, 1 to {MAX_FILES}")
    parser.add_argument("--json", type=Path, default=None, help="also write the results as JSON")
    parser.add_argument("--seed", default="a4", help="which files: another seed picks others")
    args = parser.parse_args(argv)
    if not 1 <= args.max_files <= MAX_FILES:
        parser.error(f"--max-files lies between 1 and {MAX_FILES}")
    return args


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(sys.argv[1:] if argv is None else argv)
    configure_logging()
    if not tools_present():
        print("ogr2ogr oder tippecanoe fehlt: der Probelauf braucht das Image der Stufe worker", flush=True)
        return 2
    try:
        with psycopg.connect(autocommit=True, connect_timeout=10, application_name="earthx-display-trial") as conn:
            conn.execute("SET default_transaction_read_only = on")
            sources = pick_sources(conn, args.max_files, args.seed)
    except psycopg.Error as error:
        # The class only: the text of a database error names the host and address of the database.
        print(f"Postgres nicht erreichbar ({type(error).__name__})", flush=True)
        return 3
    print(f"Vektor-Probelauf: {len(sources)} Dateien, je Host eine", flush=True)
    root = Path(tempfile.mkdtemp(prefix="earthx-display-trial-"))
    config = WorkerConfig(workdir=root)
    importer = DisplayImporter(
        config, None, name="trial", context=spawn_context(),  # type: ignore[arg-type]
        stopping=threading.Event(), connect=lambda: None, database_ok=lambda: None,  # type: ignore[arg-type,return-value]
    )
    files: list[dict[str, Any]] = []
    try:
        for index, (host, fmt, href) in enumerate(sources, start=1):
            outcome = {"host": host, "format": fmt, **_one(importer, root, host, href)}
            files.append(outcome)
            numbers = ", ".join(
                f"{key} {' '.join(value) if isinstance(value, list) else value}"
                for key, value in outcome.items() if key not in ("host", "format", "code") and value != []
            )
            print(f"  {index}/{len(sources)} {host} {fmt}: {outcome['code']} ({numbers})", flush=True)
    finally:
        shutil.rmtree(root, ignore_errors=True)
    codes = Counter(item["code"] for item in files)
    print("Ergebnis je Code: " + (", ".join(f"{code} {n}" for code, n in sorted(codes.items())) or "keine"), flush=True)
    if args.json is not None:
        args.json.write_text(json.dumps({"files": files, "codes": dict(sorted(codes.items()))}, indent=2),
                             encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
