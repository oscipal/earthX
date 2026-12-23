"""A small trial of the vector import on real files, for Otto's machine (A4, docs/plans/anzeige/a4-vektor.md §14).

``python -m earthx.jobs.display_trial --max-files N --json /run/vektor.json`` in the container of the worker (stage
``worker``, with its memory limit). It picks at most ``N`` vector files of published listed entries, one per host, and
runs each through the real child of an import (:mod:`earthx.jobs.display_child`): download through ``gateway``,
``ogr2ogr``, ``tippecanoe``, the check of three tiles. It **writes nothing** to the database or the object store and needs
no migration of this branch: the files stay in a temporary folder that is deleted after each one, and the turns per host
are kept in this process (one request per host at a time, :data:`~earthx.jobs.display_import.SPACING_S` apart), not in
Postgres.

With ``--profile vector-service --drafts /tmp/service-drafts.json`` it imports feature services instead (A4b,
a4b-a12c-vektoren.md §10): the drafts of :mod:`earthx.discovery.vector_service_trial_probe` (at most
:data:`MAX_SERVICES`, one per host), each paged through by the child on the turns of its host, one page per turn; each
service ends with whether its pages were whole (:func:`paging_of`, A24 §6.1) and the run with their sum.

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

__all__ = ["LocalTurns", "MAX_FILES", "MAX_SERVICES", "PAGING", "SERVICE", "main", "paging_line", "paging_of",
           "pick_sources", "read_drafts"]

#: The upper bound of a trial: a handful of files, never a run.
MAX_FILES = 50
#: The profile of a feature service and the most services of one trial (A4b §10).
SERVICE = "vector-service"
MAX_SERVICES = 10
#: The most pages the child fetches of one service in a trial (`MAX_PAGES` of the probe of services, which `jobs` may
#: not import; a test holds the two together): about 100 s at 1 s a page.
MAX_PAGES = 100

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

    def __init__(self, host: str, spacing: float = SPACING_S, start_in: float = 0.0) -> None:
        self._host = host
        self._spacing = spacing
        # ``start_in``: the first turn not before then (the trial of A21c asked the host a moment ago, in stage 1).
        self._next = time.monotonic() + start_in if start_in > 0 else 0.0
        self._asked = False
        self._given = False

    @property
    def waiting(self) -> bool:
        return self._asked and not self._given

    def ask(self, host: str, *, address: str | None = None, until: float | None = None) -> None:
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
        self, host: str, requests: int, failed: bool, retry_after: float | None, kind: str | None = None, *,
        address_failed: bool | None = None, crawl_delay: float | None = None,
    ) -> None:
        if host != self._host or not self._given:
            raise ValueError("an account for a turn not given")
        # A Crawl-delay of robots.txt holds over the spacing as in the gateway (Gateway._pace).
        self._next = time.monotonic() + max(self._spacing * max(requests, 1), retry_after or 0.0, crawl_delay or 0.0)
        self.close()

    def close(self) -> None:
        # A turn given and never accounted (a child stopped by its time limit) still waits out the spacing (A28).
        if self._given:
            self._next = max(self._next, time.monotonic() + self._spacing)
        self._asked = self._given = False


def read_drafts(path: Path) -> list[tuple[str, str, str, dict[str, str] | None]]:
    """The drafts of the probe of services, at most :data:`MAX_SERVICES` and one per host: ``(host, kind, address,
    types)``, ``types`` the labels of a block of all types of a WFS (A24b) or ``None``. A file that is no list of drafts
    raises ``ValueError``."""
    drafts = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(drafts, list) or not all(
            isinstance(d, dict) and all(isinstance(d.get(key), str) and d[key] for key in ("host", "format", "href"))
            for d in drafts):
        raise ValueError("the drafts are no list of host, format and address")
    picked: list[tuple[str, str, str, dict[str, str] | None]] = []
    for draft in drafts:
        if len(picked) < MAX_SERVICES and draft["host"] not in {host for host, *_ in picked}:
            types = draft.get("types")
            picked.append((draft["host"], draft["format"], draft["href"], types if isinstance(types, dict) else None))
    return picked


def _one(
    importer: DisplayImporter, root: Path, host: str, href: str, profile: str = "vector-file",
    types: dict[str, str] | None = None,
) -> dict[str, Any]:
    workdir = Path(tempfile.mkdtemp(prefix="file-", dir=root))
    started = time.monotonic()
    try:
        job: dict[str, Any] = {"dataset_id": "trial", "source": href, "profile": profile}
        if profile == SERVICE:
            job["max_pages"] = MAX_PAGES  # the estimate of the probe may be short (A4b §10a); for a block their sum
        if types:
            job["types"] = types
        (workdir / "job.json").write_text(json.dumps(job), encoding="utf-8")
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
            # In KB: the services of a probe are often a few KB, which shows as 0.0 MB (A4b, probe of 17.12.2026).
            "source_kb": round(result["source_bytes"] / 1024, 1),
            "tiles_kb": round((workdir / "tiles.pmtiles").stat().st_size / 1024, 1),
            "tiles": result.get("tiles"),
            "columns_dropped": result["columns_dropped"],
            "detail": result.get("detail") or [],
            # A block of all types (A24b): per type by its place, never its name, its features and pages.
            **({"types": len(result["types"]), "type_features": [t.get("read") for t in result["types"]],
                "type_pages": [t.get("pages") for t in result["types"]]} if result.get("types") else {}),
        }
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


#: What the import of a service tells of its pages (A4b PR 2, A24 §6.1), in the order of the sum.
PAGING = ("complete", "complete_no_count", "gap", "duplicates", "truncated", "paging_missing", "time_limit", "too_many",
          "other")


def _numbers(detail: list[str]) -> dict[str, int]:
    pairs = (item.partition(":") for item in detail)
    return {name: int(value) for name, _, value in pairs if value.isascii() and value.isdigit() and len(value) <= 12}


def paging_of(outcome: dict[str, Any]) -> str:
    """Whether the pages of a service were whole (:data:`PAGING`): ``complete`` with as many features as the service
    named, ``complete_no_count`` where it named none, ``gap`` where they differ, ``duplicates`` for a feature that came
    twice, ``truncated``, ``paging_missing`` (a type of a block without pages that does not fit one answer, A24b),
    ``time_limit`` and ``too_many`` (more pages than the trial reads) by their codes, ``other`` for any other
    failure."""
    code = str(outcome.get("code") or "")
    numbers = _numbers([str(item) for item in outcome.get("detail") or []])
    if code in ("time_limit", "too_many"):
        return code
    if numbers.get("dup"):
        return "duplicates"
    if code in ("truncated", "paging_missing"):
        return code
    if code == "paging_unstable" or ("matched" in numbers and numbers.get("read") != numbers["matched"]):
        return "gap"
    if code == "passed" or code.startswith("check_"):
        return "complete" if "matched" in numbers else "complete_no_count"
    return "other"


def paging_line(files: list[dict[str, Any]]) -> str:
    """The sum of :func:`paging_of` over the services, with the objects dropped for want of a geometry (A4b F16)."""
    kinds = Counter(item["paging"] for item in files)
    dropped = [_numbers(item.get("detail") or []).get("dropped", 0) for item in files]
    return ("Paging je Dienst: " + ", ".join(f"{kind} {kinds[kind]}" for kind in PAGING if kinds[kind])
            + f"; verworfen (ohne Geometrie): {sum(dropped)} Objekte in {sum(n > 0 for n in dropped)} Diensten")


def outcome_line(index: int, count: int, outcome: dict[str, Any]) -> str:
    """One line per service or file: its host, format and code, then its numbers; lists of a block (A24b) by place."""
    numbers = ", ".join(
        f"{key} {' '.join(map(str, value)) if isinstance(value, list) else value}"
        for key, value in outcome.items() if key not in ("host", "format", "code") and value != []
    )
    return f"  {index}/{count} {outcome['host']} {outcome['format']}: {outcome['code']} ({numbers})"


def _parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m earthx.jobs.display_trial", description=__doc__.splitlines()[0])
    parser.add_argument("--profile", choices=("vector-file", SERVICE), default="vector-file",
                        help="files picked from the listed entries, or the drafts of the probe of services")
    parser.add_argument("--max-files", type=int, default=None, help=f"at most this many files, 1 to {MAX_FILES}")
    parser.add_argument("--drafts", type=Path, default=None, help="the drafts of the probe of services (A4b)")
    parser.add_argument("--json", type=Path, default=None, help="also write the results as JSON")
    parser.add_argument("--seed", default="a4", help="which files: another seed picks others")
    args = parser.parse_args(argv)
    if args.profile == SERVICE:
        if args.drafts is None:
            parser.error("--profile vector-service takes its services from --drafts")
    elif args.max_files is None or not 1 <= args.max_files <= MAX_FILES:
        parser.error(f"--max-files lies between 1 and {MAX_FILES}")
    return args


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(sys.argv[1:] if argv is None else argv)
    configure_logging()
    if not tools_present():
        print("ogr2ogr oder tippecanoe fehlt: der Probelauf braucht das Image der Stufe worker", flush=True)
        return 2
    if args.profile == SERVICE:
        try:
            sources = read_drafts(args.drafts)
        except (OSError, ValueError) as error:
            print(f"Entwuerfe nicht lesbar ({type(error).__name__})", flush=True)
            return 3
        print(f"Dienst-Probelauf: {len(sources)} Dienste, je Host einer", flush=True)
    else:
        try:
            with psycopg.connect(autocommit=True, connect_timeout=10, application_name="earthx-display-trial") as conn:
                conn.execute("SET default_transaction_read_only = on")
                sources = [(*source, None) for source in pick_sources(conn, args.max_files, args.seed)]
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
        for index, (host, fmt, href, types) in enumerate(sources, start=1):
            outcome = {"host": host, "format": fmt, **_one(importer, root, host, href, args.profile, types)}
            if args.profile == SERVICE:
                outcome["paging"] = paging_of(outcome)
            files.append(outcome)
            print(outcome_line(index, len(sources), outcome), flush=True)
    finally:
        shutil.rmtree(root, ignore_errors=True)
    codes = Counter(item["code"] for item in files)
    print("Ergebnis je Code: " + (", ".join(f"{code} {n}" for code, n in sorted(codes.items())) or "keine"), flush=True)
    if args.profile == SERVICE and files:
        print(paging_line(files), flush=True)
    if args.json is not None:
        args.json.write_text(json.dumps({"files": files, "codes": dict(sorted(codes.items()))}, indent=2),
                             encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
