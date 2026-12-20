"""A trial of the table reader on files from a folder, for Otto's machine (A21b, plan §16, check ``a21-tabellen``).

``python -m earthx.jobs.table_trial --in /in --out /run`` in the container of the worker. It reads every ``.csv``,
``.xlsx``, ``.px`` and ``.json`` file of the read-only folder ``--in`` with :func:`earthx.processing.table_formats.read_table`
(the reader by the bytes, A21b PR 2) and matches it to the boundary sets that are ``built`` in the database. A ``.px``
file is read as Swiss (the format of the BFS, A21e), the others as ``--country``. It **writes nothing** to the database (the session is read-only) or the object
store, calls no source, and needs no migration of this branch; its only output besides the lines on the screen is
``--result`` (``tabellen.json``) in ``--out``. Without a database (``--no-boundaries``) it only reads.

The output names a file by its number in the sorted folder, never by its name, and gives codes and numbers only: no key,
no area name, no address (``CLAUDE.md``, Unverrückbar). Each line names the scheme of the keys (``DE``, ``CH``, ``EU``).
The one text it shows is what a PX head says its signs mean (``DATASYMBOL…``, F28): counted and shown, never applied,
on one line, a link replaced by ``[Link]``.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import psycopg

from earthx.logging import configure_logging
from earthx.processing.table_keys import BoundaryKeys
from earthx.processing.table_trial import describe

__all__ = ["describe", "load_sets", "main"]

RESULT_NAME = "tabellen.json"
SUFFIXES = (".csv", ".xlsx", ".px", ".json")

_SETS = """
SELECT set_id, to_char(stand, 'YYYY-MM-DD') FROM public.earthx_boundary_set WHERE status = 'built' ORDER BY set_id, stand
"""
_KEYS = "SELECT key, name FROM public.earthx_boundary_key WHERE set_id = %s AND stand = %s::date"


def load_sets(conn: psycopg.Connection) -> list[BoundaryKeys]:
    """The built boundary sets with their keys (country and level from the set id ``de-district``)."""
    sets = []
    for set_id, stand in conn.execute(_SETS).fetchall():
        keys = {key: name for key, name in conn.execute(_KEYS, (set_id, stand)).fetchall()}
        sets.append(BoundaryKeys(set_id, set_id[:2].upper(), set_id[3:], stand, keys))
    return sets


def _line(number: int, numbers: dict[str, Any]) -> str:
    head = f"Tabelle {number}: {numbers['bytes'] / 1024:.1f} KB"
    if numbers["outcome"] == "failed":
        return f"{head}, nicht gelesen {numbers['code']}"
    cells = " ".join(f"{state} {count}" for state, count in sorted(numbers["cells"].items()))
    line = (f"{head}, {numbers['layout']}{' GENESIS' if numbers['genesis'] else ''}, Schlüssel {numbers['key_form']}"
            f" {numbers['scheme']}, "
            f"{numbers['regions']} Gebiete ({numbers['rows_unkeyed']} Zeilen ohne Schlüssel, {numbers['duplicates']} "
            f"doppelt), {numbers['measures']} Messgrößen, {numbers['periods']} Zeitpunkte, Zellen: {cells}, "
            f"Gebietsstand genannt: {','.join(numbers['stated']) or 'nein'}")
    if numbers["symbols"]:
        told = "; ".join(f'{keyword} "{text}"' for keyword, text in numbers["symbols"])
        line += f"\n  Zeichen im Kopf (nicht ausgewertet): {len(numbers['symbols'])}: {told}"
    match = numbers.get("match")
    if match is None:
        return line
    if match["note"] is not None:
        wanted = f" (verlangt {match['wanted']})" if match["wanted"] else ""
        return f"{line}\n  Zuordnung: keine Karte {match['note']}{wanted}, {match['matched']} Treffer"
    how = "Namen" if match["by_name"] else "Schlüssel" + (" mit Reparatur" if match["repaired"] else "")
    return (f"{line}\n  Zuordnung: {match['set']} {match['stand']} über {how}, {match['matched']} von {match['rows']} "
            f"Zeilen, {match['rows_other_level']} einer anderen Ebene, Gebiete mit Wert je Spalte "
            f"{match['valued_min']} bis {match['valued_max']}")


def _parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Read the tables of a folder and match them to the built boundaries.")
    parser.add_argument("--in", dest="source", type=Path, required=True, help="the folder with the tables (read-only)")
    parser.add_argument("--out", type=Path, required=True, help="the folder for tabellen.json")
    parser.add_argument("--result", default=RESULT_NAME, help="the name of the result file in --out")
    parser.add_argument("--country", default="DE", choices=("DE", "CH"))
    parser.add_argument("--no-boundaries", action="store_true", help="only read, no database")
    args = parser.parse_args(argv)
    if not args.source.is_dir() or not args.out.is_dir():
        parser.error("--in and --out must be existing folders")
    if not args.result.endswith(".json") or "/" in args.result or "\\" in args.result:
        parser.error("--result is the name of a .json file")
    return args


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(sys.argv[1:] if argv is None else argv)
    configure_logging()
    files = sorted(path for path in args.source.iterdir() if path.is_file() and path.suffix.lower() in SUFFIXES)
    if not files:
        print("Keine Tabelle (.csv, .xlsx, .px, .json) im Ordner", flush=True)
        return 2
    sets: list[BoundaryKeys] | None = None
    if not args.no_boundaries:
        try:
            with psycopg.connect(connect_timeout=10, application_name="earthx-table-trial") as conn:
                conn.read_only = True
                sets = load_sets(conn)
        except psycopg.Error as error:
            print(f"Grenzen nicht lesbar ({type(error).__name__}); nur Lesen", flush=True)
        else:
            print("Grenzen: " + (", ".join(f"{s.set_id} {s.stand} ({len(s.keys)})" for s in sets) or "keine gebaut"), flush=True)
    results = []
    for number, path in enumerate(files, start=1):
        numbers = describe(path.read_bytes(), "CH" if path.suffix.lower() == ".px" else args.country, sets)
        results.append(numbers)
        print(_line(number, numbers), flush=True)
    (args.out / args.result).write_text(json.dumps(results, indent=1), encoding="utf-8")
    return 1 if any(item["outcome"] == "failed" for item in results) else 0


if __name__ == "__main__":
    raise SystemExit(main())
