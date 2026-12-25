"""Build the boundary sets of the statistics map (A21a; docs/plans/anzeige/a21-statistik-auf-der-karte.md §4.2, §15).

``python -m earthx.jobs.boundaries [--pin --out DIR] [--retry-failed]`` in the container of the worker (stage
``worker``), after ``catalog-load`` wrote the rows of ``earthx_boundary_set`` from ``boundaries.yaml``. A run by hand,
not a thread of the supervisor: a new stand comes once a year.

Per file (one source and stand, every set cut from it): the child (:mod:`earthx.jobs.boundary_child`) fetches it
through ``gateway`` on the host's turn, which this process takes from Postgres like an import of the display way (one
place, :data:`~earthx.jobs.display_import.SPACING_S` apart), checks the hash and cuts the sets; this process uploads
``tiles.pmtiles`` and ``keys.json`` of each passed set to ``reference/boundaries/{set_id}/{stand}/``, writes its keys to
``earthx_boundary_key`` and closes the row as ``built``, else as ``failed`` with the code.

**Without a hash in Git** (plan F13) a file is fetched only with ``--pin``: the run writes its SHA-256 (of the content
for a GeoJSON, A21f F17) to ``boundary-pins.json`` in ``--out`` (never to the output or the log), and the rows say
``pinned``; the hash then goes into ``boundaries.yaml``. Without ``--pin`` such a file is skipped and its rows stay
``pending``.

**A trial** (``--trial STAND --out DIR [--source ID]``, the check ``a21-grenzen`` of plan §15) cuts every level of one
stand of ``boundaries.yaml`` the same way, but **writes nothing** to the database or the object store and needs no
migration: the turns of the host are kept in this process, the numbers go to ``boundaries.json`` and the hash to
``boundary-pins.json`` in ``DIR``.

One build at a time (an advisory lock); a set closes only the row it read (``written_at``), so a set that
``catalog-load`` wrote anew meanwhile stays ``pending`` (``changed``), as do the rows of a file the disk has no room
for (``disk_space``). **After a run without a failed set**, and with no row left ``failed``, the files of every set and
stand without a row, i.e. no longer in ``boundaries.yaml``, are deleted (plan F19); otherwise they stay. Exit codes: 0
every set built, 1 a set did not get built (also ``changed`` and ``disk_space``) or the store refused the clean-up, 2
tools missing or a trial stand ``boundaries.yaml`` does not name, 3 Postgres, 4 another build is running.

The output and the log name country, level, stand, codes and numbers, never an address, a hash or a key.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import logging
import math
import os
import shutil
import sys
import tempfile
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import psycopg

from earthx.jobs.config import WorkerConfig
from earthx.jobs.display_import import DISK_BYTES, SPACING_S, DisplayImporter, Failed, free_bytes, tools_present
from earthx.jobs.display_trial import LocalTurns
from earthx.jobs.entry import ChildTarget
from earthx.jobs.source_hosts import HostTurns, SourceHosts, TurnKeeper
from earthx.jobs.worker import spawn_context
from earthx.logging import configure_logging
from earthx.objectstore.errors import ObjectStoreError
from earthx.objectstore.reference import delete_boundaries, stored_boundaries, upload_boundaries
from earthx.objectstore.results import Store

__all__ = ["PINS_NAME", "TRIAL_NAME", "BoundaryFile", "build_file", "main", "pending_files", "remove_stale", "trial"]

LOGGER = logging.getLogger("earthx.jobs")

#: The file of the hashes of a ``--pin`` or ``--trial`` run, and the numbers of a trial, in ``--out``.
PINS_NAME, TRIAL_NAME = "boundary-pins.json", "boundaries.json"
#: The names the core uses for its files. The build imports the core only in its child (the trial lazily), so the names
#: are repeated here; a test holds them together.
JOB_NAME, RESULT_NAME, KEYS_NAME = "job.json", "result.json", "keys.json"

#: The advisory lock of a build: a second run at the same time ends before it reads a row.
_LOCK = (0x413231, 1)

_PENDING = """
SELECT set_id, stand::text, source_id, source, sha256, member, area_km2, layer, key_field, name_field, key_form,
       where_equal, selection, lower(substring(source from '^https://([^/:?#@]+)')) AS host, written_at
FROM public.earthx_boundary_set
WHERE status = ANY(%(states)s)
ORDER BY source_id, stand, source, set_id
"""
_BUILT = """
UPDATE public.earthx_boundary_set
SET status = 'built', reason = NULL, built_sha256 = %(sha256)s, pinned = %(pinned)s, areas = %(areas)s,
    area_sum_km2 = %(area_km2)s, tiles = %(tiles)s, tiles_bytes = %(tiles_bytes)s,
    largest_tile_bytes = %(largest_tile_bytes)s, west = %(west)s, south = %(south)s, east = %(east)s,
    north = %(north)s, min_zoom = %(min_zoom)s, max_zoom = %(max_zoom)s, built_at = now(), updated_at = now()
WHERE set_id = %(set_id)s AND stand = %(stand)s AND written_at = %(generation)s
  AND sha256 IS NOT DISTINCT FROM %(expected)s
"""
_FAILED = """
UPDATE public.earthx_boundary_set SET status = 'failed', reason = %(code)s, updated_at = now()
WHERE set_id = %(set_id)s AND stand = %(stand)s AND written_at = %(generation)s
  AND sha256 IS NOT DISTINCT FROM %(expected)s
"""
_KEY = """
INSERT INTO public.earthx_boundary_key (set_id, stand, key, name, area_km2, west, south, east, north, label_lon, label_lat)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
"""


@dataclass(frozen=True, slots=True)
class BoundaryFile:
    """One file to fetch and the sets cut from it; ``source`` and ``sha256`` stay in this process. ``generations``
    holds per set the ``written_at`` of the row read: only that row is closed."""

    source_id: str
    stand: str
    source: str
    sha256: str | None
    member: str | None
    host: str
    sets: list[dict[str, Any]] = field(default_factory=list)
    generations: dict[str, datetime] = field(default_factory=dict)


def pending_files(conn: psycopg.Connection, *, retry_failed: bool = False) -> list[BoundaryFile]:
    """The files of the rows to build, each with its sets in the form of ``job.json``."""
    states = ["pending", "failed"] if retry_failed else ["pending"]
    files: dict[tuple[Any, ...], BoundaryFile] = {}
    for row in conn.execute(_PENDING, {"states": states}).fetchall():
        (set_id, stand, source_id, source, sha256, member, area_km2, layer, key_field, name_field, form, where,
         selection, host, written_at) = row
        place = (source_id, stand, source, sha256, member)
        found = files.setdefault(place, BoundaryFile(source_id, stand, source, sha256, member, host))
        found.sets.append({"set": set_id, "layer": layer, "key_field": key_field, "name_field": name_field,
                           "key_form": form, "where": where, "area_km2": area_km2,
                           **({"select": selection} if selection else {})})
        found.generations[set_id] = written_at
    return list(files.values())


def _close(conn: psycopg.Connection, file: BoundaryFile, set_id: str, code: str) -> None:
    conn.execute(_FAILED, {"code": code, "set_id": set_id, "stand": file.stand,
                           "generation": file.generations[set_id], "expected": file.sha256})


#: The numbers of a passed set that ``_BUILT`` writes.
_NUMBERS = ("areas", "area_km2", "tiles", "tiles_bytes", "largest_tile_bytes", "west", "south", "east", "north",
            "min_zoom", "max_zoom")


def _number(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError("a number of the core is not a finite number")
    return value


def _built(conn: psycopg.Connection, file: BoundaryFile, set_id: str, numbers: dict[str, Any], digest: str,
           rows: list[tuple[Any, ...]]) -> None:
    """Keys and row in one transaction; a row that changed meanwhile (``catalog-load``) is left as it is."""
    with conn.transaction():
        updated = conn.execute(_BUILT, {**numbers, "sha256": digest, "pinned": file.sha256 is None, "set_id": set_id,
                                        "stand": file.stand, "generation": file.generations[set_id],
                                        "expected": file.sha256}).rowcount
        if updated != 1:
            raise _Changed
        conn.execute("DELETE FROM public.earthx_boundary_key WHERE set_id = %s AND stand = %s", (set_id, file.stand))
        with conn.cursor() as cursor:
            cursor.executemany(_KEY, rows)


def _key_row(set_id: str, stand: str, key: dict[str, Any]) -> tuple[Any, ...]:
    """One row of ``earthx_boundary_key`` from an entry of ``keys.json``; ``ValueError`` for an entry of another shape
    or with a value that is no finite number (the table checks the ranges)."""
    box, label = key["bbox"], key["label"]
    if not isinstance(box, list) or len(box) != 4 or not isinstance(label, list) or len(label) != 2:
        raise ValueError("an entry of keys.json has another shape")
    if not isinstance(key["key"], str) or not isinstance(key["name"], str):
        raise ValueError("key and name of keys.json are texts")
    numbers = [_number(value) for value in (key["area_km2"], *box, *label)]
    return (set_id, stand, key["key"], key["name"], *numbers)


class _Changed(Exception):
    """The row was written anew while its file was built."""


def build_file(
    conn: psycopg.Connection, store: Store, importer: DisplayImporter, file: BoundaryFile, root: Path,
    beat: Callable[[], None] = lambda: None,
) -> tuple[dict[str, dict[str, Any]], str | None]:
    """Build the sets of one file: per set its outcome and numbers, and the SHA-256 of the file (``None`` when the
    file failed). ``conn`` is in autocommit, as the turns of the hosts need."""
    workdir = Path(tempfile.mkdtemp(prefix="file-", dir=root))
    try:
        (workdir / JOB_NAME).write_text(json.dumps({
            "source": file.source, "sha256": file.sha256, "member": file.member, "sets": file.sets,
        }), encoding="utf-8")
        turns = TurnKeeper(SourceHosts(conn), {file.host: HostTurns(1, SPACING_S)})
        try:
            if free_bytes(workdir) < DISK_BYTES:
                raise Failed("disk_space")
            importer.child(workdir, beat, turns)
        except Failed as failed:
            if failed.code != "disk_space":
                # A full disk is no fault of the file: its rows stay pending for the next run.
                for spec in file.sets:
                    _close(conn, file, spec["set"], failed.code)
            return {spec["set"]: {"outcome": "failed", "check_reason": failed.code} for spec in file.sets}, None
        result = json.loads((workdir / RESULT_NAME).read_text(encoding="utf-8"))
        outcomes: dict[str, dict[str, Any]] = {}
        for spec in file.sets:
            set_id = spec["set"]
            numbers = {"peak_mb": 0.0, **result["sets"].get(set_id, {"outcome": "failed", "check_reason": "missing"})}
            if numbers["outcome"] == "passed":
                numbers = _publish(conn, store, file, set_id, workdir / set_id, numbers, result["sha256"], beat)
            else:
                _close(conn, file, set_id, numbers["check_reason"])
            outcomes[set_id] = numbers
        return outcomes, result["sha256"]
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


def _publish(conn: psycopg.Connection, store: Store, file: BoundaryFile, set_id: str, folder: Path,
             numbers: dict[str, Any], digest: str, beat: Callable[[], None]) -> dict[str, Any]:
    """Keys checked, files uploaded, row and keys written; else the set fails with its code and leaves no file."""
    try:
        keys = json.loads((folder / KEYS_NAME).read_text(encoding="utf-8"))
        rows = [_key_row(set_id, file.stand, key) for key in keys]
        values = {name: _number(numbers[name]) for name in _NUMBERS}
    except (OSError, ValueError, KeyError, TypeError, IndexError) as error:
        # A keys.json or numbers of the core that are not what the build writes; nothing is uploaded.
        LOGGER.warning("boundary keys rejected", extra={"error": type(error).__name__})
        return _fail(conn, file, set_id, numbers, "keys_rejected")
    try:
        upload_boundaries(store, set_id, file.stand, folder, beat=beat)
    except (ObjectStoreError, OSError) as error:
        LOGGER.warning("boundary upload failed", extra={"error": type(error).__name__})
        return _fail(conn, file, set_id, numbers, "upload_failed", store)
    try:
        _built(conn, file, set_id, values, digest, rows)
    except _Changed:
        return _fail(conn, file, set_id, numbers, "changed", store)
    except (psycopg.IntegrityError, psycopg.DataError) as error:
        # Keys the table refuses; the transaction is rolled back.
        LOGGER.warning("boundary keys rejected", extra={"error": type(error).__name__})
        return _fail(conn, file, set_id, numbers, "keys_rejected", store)
    return numbers


def _fail(conn: psycopg.Connection, file: BoundaryFile, set_id: str, numbers: dict[str, Any], code: str,
          store: Store | None = None) -> dict[str, Any]:
    """The files of the set deleted where they went up, the row closed with ``code``; a row written anew meanwhile
    (``changed``) is left ``pending`` for its next build."""
    if store is not None:
        with contextlib.suppress(ObjectStoreError):
            delete_boundaries(store, set_id, file.stand)
    if code != "changed":
        _close(conn, file, set_id, code)
    return {**numbers, "outcome": "failed", "check_reason": code}


def _overlap_text(numbers: dict[str, Any]) -> str:
    """The overlap check of the core (A21f B6): the sum of the areas against their union."""
    if "union_km2" not in numbers:
        return ""
    return (f", Vereinigung {numbers['union_km2']:.0f} km², Abweichung Summe/Vereinigung "
            f"{numbers['overlap_pct']:+.3f} %")


def _line(set_id: str, stand: str, numbers: dict[str, Any]) -> str:
    country, level = set_id.split("-", 1)
    head = f"  {country.upper()} {level} {stand}:"
    if numbers["outcome"] != "passed":
        area = f", Fläche {numbers['area_km2']:.0f} km²" if "area_km2" in numbers else ""
        fields = f", Felder der Quelle: {' '.join(numbers['fields'])}" if numbers.get("fields") else ""
        return f"{head} failed {numbers['check_reason']}{area}{_overlap_text(numbers)}{fields}"
    per_zoom = " ".join(f"z{zoom} {count}" for zoom, count in sorted(numbers["tiles_per_zoom"].items(),
                                                                       key=lambda item: int(item[0])))
    return (f"{head} built, {numbers['areas']} Gebiete ({numbers['parts']} Teile), Fläche {numbers['area_km2']:.0f} km²"
            f"{_overlap_text(numbers)}, {numbers['tiles']} Kacheln ({per_zoom}), "
            f"{numbers['tiles_bytes'] / 1024**2:.1f} MB, größte Kachel {numbers['largest_tile_bytes'] / 1024:.0f} KB, "
            f"Spitze {numbers['peak_mb']:.0f} MB, Ausdehnung W {numbers['west']:.1f} S {numbers['south']:.1f} "
            f"O {numbers['east']:.1f} N {numbers['north']:.1f}")


def trial(importer: DisplayImporter, root: Path, out: Path, source_id: str, stand: str) -> int:
    """Cut every level of one stand of ``boundaries.yaml`` without database and store, for Otto's machine (plan §15,
    ``a21-grenzen``): the numbers go to the output and ``boundaries.json``, the hash to ``boundary-pins.json`` in
    ``out``. The turns of the host are kept in this process (:class:`~earthx.jobs.display_trial.LocalTurns`)."""
    # The core only here: the build reads its sets from the table, the trial from the file of the registry.
    from earthx.processing.boundary_import import registry_job

    try:
        job, host = registry_job(source_id, stand)
    except KeyError:
        print("Quelle oder Stand steht nicht in boundaries.yaml", flush=True)
        return 2
    workdir = Path(tempfile.mkdtemp(prefix="file-", dir=root))
    try:
        (workdir / JOB_NAME).write_text(json.dumps(job), encoding="utf-8")
        try:
            if free_bytes(workdir) < DISK_BYTES:
                raise Failed("disk_space")
            info = importer.child(workdir, lambda: None, LocalTurns(host))  # type: ignore[arg-type]
        except Failed as failed:
            print(f"  {source_id[:2].upper()} {stand}: Datei fehlgeschlagen {failed.code} {' '.join(failed.detail)}",
                  flush=True)
            return 1
        result = json.loads((workdir / RESULT_NAME).read_text(encoding="utf-8"))
    finally:
        shutil.rmtree(workdir, ignore_errors=True)
    # The peak of the import, the largest of its sets; each line names the peak of the tools of its own set.
    peak = max(float(result.get("peak_mb") or 0), float(info.get("peak_mb") or 0))
    sets = {spec["set"]: {"peak_mb": 0.0, **result["sets"].get(spec["set"], {"outcome": "failed",
                                                                             "check_reason": "missing"})}
            for spec in job["sets"]}
    print(f"Datei: {result['source_bytes'] / 1024**2:.1f} MB, Spitze des Imports {peak:.0f} MB", flush=True)
    for set_id, numbers in sets.items():
        print(_line(set_id, stand, numbers), flush=True)
    (out / TRIAL_NAME).write_text(json.dumps({"stand": stand, "source_bytes": result["source_bytes"], "peak_mb": peak,
                                              "sets": sets}, indent=2) + "\n", encoding="utf-8")
    if job["sha256"] is None:
        pins = [{"source_id": source_id, "stand": stand, "sha256": result["sha256"]}]
        (out / PINS_NAME).write_text(json.dumps(pins, indent=2) + "\n", encoding="utf-8")
        of = "des Inhalts" if result.get("hash_of") == "content" else "der Datei"
        print(f"Hash {of} in {PINS_NAME} geschrieben", flush=True)
    return 0 if all(numbers["outcome"] == "passed" for numbers in sets.values()) else 1


def _parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m earthx.jobs.boundaries", description=__doc__.splitlines()[0])
    parser.add_argument("--pin", action="store_true", help="also build files without a hash in boundaries.yaml")
    parser.add_argument("--out", type=Path, default=None, help="the folder for boundary-pins.json (--pin, --trial)")
    parser.add_argument("--retry-failed", action="store_true", help="build failed rows again, too")
    parser.add_argument("--trial", metavar="STAND", default=None,
                        help="cut one stand of boundaries.yaml without database and store (YYYY-MM-DD)")
    parser.add_argument("--source", default=None, help="the source of the trial, as in boundaries.yaml (de-vg250)")
    args = parser.parse_args(argv)
    if (args.pin or args.trial) and (args.out is None or not args.out.is_dir()):
        parser.error("--pin and --trial need --out, an existing folder")
    if args.trial and (args.pin or args.retry_failed):
        parser.error("--trial builds nothing; --pin and --retry-failed belong to the build")
    if args.source is not None and not args.trial:
        parser.error("--source names the source of a trial; the build takes every pending row")
    return args


def _write_pins(out: Path, pins: list[dict[str, str]]) -> None:
    """The hashes reported so far, written whole after each file: a run that ends early keeps what it read."""
    part = out / f".{PINS_NAME}.part"
    part.write_text(json.dumps(pins, indent=2) + "\n", encoding="utf-8")
    os.replace(part, out / PINS_NAME)


def _importer(root: Path, store: Store | None) -> DisplayImporter:
    return DisplayImporter(
        WorkerConfig(workdir=root), store, name="boundaries", context=spawn_context(),  # type: ignore[arg-type]
        stopping=threading.Event(), connect=lambda: None, database_ok=lambda: None,  # type: ignore[arg-type,return-value]
        target=ChildTarget("earthx.jobs.boundary_child", "run_child"),
    )


def _build_all(conn: psycopg.Connection, store: Store, importer: DisplayImporter, root: Path, args: argparse.Namespace,
               pins: list[dict[str, str]]) -> tuple[int, int, int]:
    """Every pending file in turn; the numbers built, failed and skipped. The pins are written after each file."""
    built = failed = skipped = 0
    files = pending_files(conn, retry_failed=args.retry_failed)
    print(f"Grenzen: {len(files)} Dateien, {sum(len(file.sets) for file in files)} Sätze zu bauen", flush=True)
    for file in files:
        if file.sha256 is None and not args.pin:
            skipped += len(file.sets)
            print(f"  {file.sets[0]['set'][:2].upper()} {file.stand}: ohne Hash in boundaries.yaml, nur mit --pin",
                  flush=True)
            continue
        started = time.monotonic()
        outcomes, digest = build_file(conn, store, importer, file, root)
        for set_id, numbers in outcomes.items():
            print(_line(set_id, file.stand, numbers), flush=True)
            passed = numbers["outcome"] == "passed"
            built, failed = built + passed, failed + (not passed)
            LOGGER.info("boundary set ended", extra={
                "country": set_id[:2].upper(), "level": set_id[3:], "stand": file.stand,
                "outcome": "built" if passed else "failed", "code": numbers["check_reason"],
                "areas": numbers.get("areas"), "seconds": round(time.monotonic() - started, 1)})
        if digest is not None and file.sha256 is None:
            pins.append({"source_id": file.source_id, "stand": file.stand, "sha256": digest})
            _write_pins(args.out, pins)
    return built, failed, skipped


def remove_stale(conn: psycopg.Connection, store: Store) -> int | None:
    """Delete the files of every set and stand without a row, i.e. no longer in ``boundaries.yaml`` (plan F19); the
    number deleted. Called after a run without a failed set, under the lock of the build; a row still ``failed`` from
    an earlier run is no successful build either, and then nothing is deleted (``None``)."""
    # The stand as ISO text whatever the DateStyle of the session: the keys of the store are ISO.
    found = conn.execute(
        "SELECT set_id, to_char(stand, 'YYYY-MM-DD'), status FROM public.earthx_boundary_set").fetchall()
    if any(status == "failed" for _, _, status in found):
        return None
    stale = sorted(stored_boundaries(store) - {(set_id, stand) for set_id, stand, _ in found})
    for set_id, stand in stale:
        delete_boundaries(store, set_id, stand)
    if stale:
        LOGGER.info("boundary sets removed", extra={"count": len(stale)})
    return len(stale)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(sys.argv[1:] if argv is None else argv)
    configure_logging()
    if not tools_present():
        print("ogr2ogr oder tippecanoe fehlt: der Bau braucht das Image der Stufe worker", flush=True)
        return 2
    root = Path(tempfile.mkdtemp(prefix="earthx-boundaries-"))
    if args.trial:
        try:
            return trial(_importer(root, None), root, args.out, args.source or "de-vg250", args.trial)
        finally:
            shutil.rmtree(root, ignore_errors=True)
    pins: list[dict[str, str]] = []
    built = failed = skipped = 0
    removed: int | str | None = None
    try:
        store = Store.from_environ()
        importer = _importer(root, store)
        with psycopg.connect(autocommit=True, connect_timeout=10, application_name="earthx-boundaries") as conn:
            if not conn.execute("SELECT pg_try_advisory_lock(%s, %s)", _LOCK).fetchone()[0]:  # type: ignore[index]
                print("Ein anderer Bau der Grenzen läuft schon", flush=True)
                return 4
            try:
                built, failed, skipped = _build_all(conn, store, importer, root, args, pins)
                if failed == 0:
                    try:
                        removed = remove_stale(conn, store)
                    except ObjectStoreError as error:
                        removed = type(error).__name__
            finally:
                # Closing the connection frees the lock too; a failed unlock must not hide the error of the build.
                with contextlib.suppress(psycopg.Error):
                    conn.execute("SELECT pg_advisory_unlock(%s, %s)", _LOCK)
    except psycopg.Error as error:
        # The class only: the text of a database error names the host and address of the database.
        what = "nicht erreichbar" if isinstance(error, psycopg.OperationalError) else "meldet einen Fehler"
        print(f"Postgres {what} ({type(error).__name__})", flush=True)
        return 3
    finally:
        shutil.rmtree(root, ignore_errors=True)
    if pins:
        print(f"Hash von {len(pins)} Dateien in {PINS_NAME} geschrieben", flush=True)
    print(f"Ergebnis: {built} gebaut, {failed} fehlgeschlagen, {skipped} ohne Hash übersprungen", flush=True)
    if isinstance(removed, str):
        print(f"Aufräumen fehlgeschlagen ({removed}): Dateien entfernter Sätze bleiben bis zum nächsten Bau",
              flush=True)
        return 1
    if removed is None:
        print("Dateien entfernter Sätze bleiben: ein Satz ist fehlgeschlagen (in diesem oder einem früheren Lauf)",
              flush=True)
    elif removed:
        print(f"Gelöscht: Dateien von Sätzen, die nicht mehr in boundaries.yaml stehen: {removed}", flush=True)
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
