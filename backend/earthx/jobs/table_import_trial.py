"""Step 2 of the check ``a21-import`` (A21c, plan §17.11, F43): the table imports the step asked for, run by the import
of the worker on Otto's local instance, at most :data:`MAX_TABLES`.

``python -m earthx.jobs.table_import_trial --json /run/a21-import-2.json`` in the container of the worker, after
``harvest-display --tables-only`` asked for the imports and before it runs again to take what passed into the blocks.
It claims the queued tables one after the other and runs each through :class:`~earthx.jobs.table_import.TableImporter`
as the thread of the worker does: the child on the host's turn, ``robots.txt`` obeyed, a Crawl-delay waited out up to
30 s, the cap of ``display/``, the upload of ``values.json.gz`` read back whole. It writes what the worker writes: the
row of ``earthx_table_import`` and the file in the local object store.

With ``--blocks`` it only reads: the table blocks by state, set and legend, after the third step.

The output names the number of the table in this run, the host, codes and numbers; never an address, a dataset id, a
title, a key or the name of an area.
"""

from __future__ import annotations

import argparse
import json
import sys
import threading
import time
from collections import Counter
from pathlib import Path
from typing import Any

import psycopg

from earthx.jobs import table_imports
from earthx.jobs.config import WorkerConfig
from earthx.jobs.main import open_object_store
from earthx.jobs.source_hosts import FailedConnects, HostTurns
from earthx.jobs.table_import import TableImporter
from earthx.jobs.worker import spawn_context
from earthx.logging import configure_logging
from earthx.objectstore.display import artifact_prefix
from earthx.objectstore.errors import ObjectStoreError
from earthx.objectstore.results import Store
from earthx.processing import check_instance_settings
from earthx.processing.source_turns import address_separate_hosts, failed_connect_limits, source_turn_limits

__all__ = ["MAX_TABLES", "count_blocks", "main", "numbers_of", "run_imports"]

#: The most tables of one check (F43).
MAX_TABLES = 20
#: The name of this check as the worker of the claims.
NAME = "a21-import"

_ROW = """
SELECT status, outcome, check_reason, reason, format, boundary_set, to_char(boundary_stand, 'YYYY-MM-DD'), regions,
       matched, rows_other_level, measures, periods, source_bytes, seconds, peak_mb, detail
FROM public.earthx_table_import WHERE dataset_id = %s AND version = %s
"""
_BLOCKS = """
SELECT e.state, d.state, d.boundary_set, to_char(d.boundary_stand, 'YYYY-MM-DD'), d.legend IS NOT NULL,
       d.bounds IS NOT NULL, count(*)
FROM public.earthx_listed_display d JOIN public.earthx_listed_entry e USING (dataset_id)
WHERE d.art = 'table'
GROUP BY 1, 2, 3, 4, 5, 6 ORDER BY 1, 2, 3, 4, 5, 6
"""


def numbers_of(row: tuple[Any, ...] | None, values_bytes: int) -> dict[str, Any]:
    """The row of one import as numbers and codes; the details are codes with numbers (``resting:N``, ``repeats:…``,
    ``rest:…``), never an address."""
    if row is None:
        return {"status": "gone"}
    (status, outcome, check_reason, reason, fmt, set_id, stand, regions, matched, other_level, measures, periods,
     source_bytes, seconds, peak_mb, detail) = row
    return {"status": status, "outcome": outcome, "check": check_reason, "reason": reason, "format": fmt,
            "set": set_id, "stand": stand, "regions": regions, "matched": matched, "rows_other_level": other_level,
            "measures": measures, "periods": periods,
            "source_kb": None if source_bytes is None else round(source_bytes / 1024, 1),
            "values_kb": round(values_bytes / 1024, 1) if values_bytes else None,
            "seconds": None if seconds is None else round(float(seconds), 1),
            "peak_mb": None if peak_mb is None else round(float(peak_mb), 1), "detail": list(detail or [])}


def _values_bytes(store: Store, dataset_id: str, version: str) -> int:
    return sum(size for _, size in store.s3.list_sizes(artifact_prefix(dataset_id, version)))


def run_imports(conn: psycopg.Connection, importer: TableImporter, store: Store, *, config: WorkerConfig,
                most: int, until: float) -> list[dict[str, Any]]:
    """Claim and import queued tables until ``most`` ran, none waits or the time is up; one entry per table."""
    tables: list[dict[str, Any]] = []
    while len(tables) < most and time.monotonic() < until:
        job = table_imports.claim(conn, worker=NAME, lease_seconds=config.lease_seconds)
        if job is None:
            break
        if not importer.room(conn, job):
            tables.append({"number": len(tables) + 1, "host": job.host, "country": job.country, "ended": "store_full"})
            break
        ended = importer.import_one(conn, job)
        row = conn.execute(_ROW, (job.dataset_id, job.version)).fetchone()
        tables.append({"number": len(tables) + 1, "host": job.host, "country": job.country, "ended": ended,
                       **numbers_of(row, _values_bytes(store, job.dataset_id, job.version))})
    return tables


def count_blocks(conn: psycopg.Connection) -> list[dict[str, Any]]:
    """The table blocks by the state of their entry and their own, set, stand, legend and extent (read only)."""
    return [{"entry": entry, "block": block, "set": set_id, "stand": stand, "legend": legend, "bounds": bounds,
             "count": count} for entry, block, set_id, stand, legend, bounds, count in conn.execute(_BLOCKS)]


def _line(table: dict[str, Any]) -> str:
    if "status" not in table:
        return f"  {table['number']} {table['host']}: {table['ended']}"
    match = (f"{table['set']} {table['stand']}, {table['matched']} von {table['regions']} Gebieten"
             if table["set"] else "kein Satz")
    detail = f", Details {' '.join(table['detail'])}" if table["detail"] else ""
    return (f"  {table['number']} {table['host']}: {table['ended']}, {table['status']} {table['outcome'] or '-'} "
            f"{table['check'] or table['reason'] or '-'}; {table['format'] or '-'}, {match}, "
            f"{table['measures'] or 0} Messgroessen, {table['periods'] or 0} Zeitpunkte; Quelle {table['source_kb']} KB, "
            f"Werte {table['values_kb'] or 0} KB; {table['seconds']} s, Spitze {table['peak_mb']} MB{detail}")


def _parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m earthx.jobs.table_import_trial", description=__doc__.splitlines()[0])
    parser.add_argument("--json", type=Path, default=None, help="also write the numbers as JSON (no addresses)")
    parser.add_argument("--max-tables", type=int, default=MAX_TABLES, help=f"at most this many, 1 to {MAX_TABLES}")
    parser.add_argument("--minutes", type=float, default=20.0, help="claim no table after this many minutes, up to 30")
    parser.add_argument("--blocks", action="store_true", help="only count the table blocks (read only)")
    args = parser.parse_args(argv)
    if not 1 <= args.max_tables <= MAX_TABLES:
        parser.error(f"--max-tables lies between 1 and {MAX_TABLES}")
    if not 0 < args.minutes <= 30:
        parser.error("--minutes lies above 0 and at most 30")
    return args


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(sys.argv[1:] if argv is None else argv)
    configure_logging()
    try:
        with psycopg.connect(autocommit=True, connect_timeout=10, application_name=f"earthx-{NAME}") as conn:
            if args.blocks:
                blocks = count_blocks(conn)
                for item in blocks:
                    print(f"Tabellen-Bloecke: Eintrag {item['entry']}, Block {item['block']}, Satz {item['set'] or '-'} "
                          f"{item['stand'] or ''}, Legende {item['legend']}, Rahmen {item['bounds']}: {item['count']}",
                          flush=True)
                if not blocks:
                    print("Tabellen-Bloecke: keine", flush=True)
                document: dict[str, Any] = {"blocks": blocks}
            else:
                check_instance_settings()
                store = open_object_store()
                config = WorkerConfig.from_environ()
                importer = TableImporter(
                    config, store, name=NAME, context=spawn_context(), stopping=threading.Event(),
                    connect=lambda: psycopg.connect(autocommit=True), database_ok=lambda: None,
                    source_limits={host: HostTurns(*pair) for host, pair in source_turn_limits().items()},
                    failed_connects=FailedConnects(*failed_connect_limits()),
                    address_separate=address_separate_hosts(),
                )
                waiting = conn.execute("SELECT count(*) FROM public.earthx_table_import WHERE status = 'queued'"
                                       ).fetchone()[0]
                print(f"Tabellen-Importe: {waiting} warten, hoechstens {args.max_tables} in "
                      f"{args.minutes:g} min", flush=True)
                tables = run_imports(conn, importer, store, config=config, most=args.max_tables,
                                     until=time.monotonic() + 60 * args.minutes)
                for table in tables:
                    print(_line(table), flush=True)
                summary = {
                    "ended": dict(sorted(Counter(t["ended"] for t in tables).items())),
                    "checks": dict(sorted(Counter(t.get("check") or t.get("reason") or "-" for t in tables).items())),
                    "formats": dict(sorted(Counter(t.get("format") or "-" for t in tables).items())),
                    "sets": dict(sorted(Counter(f"{t['set']} {t['stand']}" for t in tables if t.get("set")).items())),
                    "seconds_max": max((t.get("seconds") or 0 for t in tables), default=0),
                    "peak_mb_max": max((t.get("peak_mb") or 0 for t in tables), default=0),
                    "values_kb_max": max((t.get("values_kb") or 0 for t in tables), default=0),
                }
                print(f"Ergebnis: {summary['ended']}; Pruefung {summary['checks']}; Formate {summary['formats']}; "
                      f"Saetze {summary['sets'] or '-'}; laengste {summary['seconds_max']} s, Spitze "
                      f"{summary['peak_mb_max']} MB, Werte hoechstens {summary['values_kb_max']} KB", flush=True)
                document = {"tables": tables, "summary": summary}
    except psycopg.Error as error:
        # The class only: the text of a database error names the host and address of the database.
        print(f"Postgres nicht erreichbar ({type(error).__name__})", flush=True)
        return 3
    except (ValueError, RuntimeError, OSError, ObjectStoreError) as error:
        # The class only: our own texts would name a variable, the store's an S3 code.
        print(f"Tabellen-Importe nicht gestartet ({type(error).__name__})", flush=True)
        return 1
    if args.json is not None:
        args.json.write_text(json.dumps(document, indent=1, ensure_ascii=False), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
