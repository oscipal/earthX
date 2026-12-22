"""Stage 2 of the check ``a21-probe`` (A21c, plan §17.2, F29, F34): real tables of the harvest through the readers of
A21b, each in a child process of its own, with its seconds and the peak of its memory.

``python -m earthx.jobs.table_harvest_trial --drafts /tmp/table-drafts.json --json /run/a21-probe-2.json`` in the
container of the worker (stage ``worker``, with its memory limit), after :mod:`earthx.discovery.table_trial_probe` asked
the tables with a ``HEAD`` and wrote its drafts. It reads the drafts once and deletes them, since they hold addresses;
it reads the built boundary sets of each country over a read-only connection and hands them to every child as the file
the worker's import writes (:func:`~earthx.jobs.table_import.write_sets`), so that the child also runs the check of the
import (F43). For a refused file it prints the form of its rows or sheets (F36, F38), for a read one the cause of its
repeated keys (F37), and for a host that rests the reason with its value (F39); a Crawl-delay above 30 s is listed for
Otto to decide. Each child
(:mod:`earthx.jobs.table_trial_child`) fetches its table through ``gateway`` on the host's turn: one request per host at
a time, at the spacing the probe took from ``hosts.yaml`` and the host's ``Crawl-delay`` (at least 1 s), the first
only one spacing after the probe's ``HEAD``, the hosts in turn (:func:`interleave`). A ``Crawl-delay`` up to the bound
of the gateway (30 s) is waited for, never given up on. For a table whose title names a level, each row is counted as a hit or by the class of its miss. A table may take :data:`FILE_SECONDS` (plan §5.5); the whole check, both stages, stops after
:data:`TOTAL_SECONDS` (F34). It **writes nothing** to the database or the object store: the files stay in a temporary
folder that is deleted after each table.

Its output names a table by its number in the sample, its stratum and its host, and gives codes and numbers only: no
address, no dataset id, no title, no key, no area name. The one text is what a PX head says its signs mean (F28).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import time
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any, TypedDict

import psycopg

from earthx.jobs.config import WorkerConfig
from earthx.jobs.display_import import DISK_BYTES, DisplayImporter, Failed, free_bytes
from earthx.jobs.display_trial import LocalTurns
from earthx.jobs.entry import ChildTarget
from earthx.jobs.table_import import write_sets
from earthx.jobs.worker import spawn_context
from earthx.logging import configure_logging
from earthx.processing.table_trial import JOB_NAME

__all__ = ["FILE_SECONDS", "MAX_TABLES", "TOTAL_SECONDS", "Draft", "crawl_delays", "interleave", "kept_drafts", "main",
           "read_drafts",
           "summarize"]

#: The tables of one trial at most (F34), the seconds of one table (plan §5.5) and of the whole check (F34).
MAX_TABLES = 60
FILE_SECONDS = 300.0
TOTAL_SECONDS = 20 * 60.0
#: The largest table read (plan §5.5).
MAX_BYTES = 50 * 1024**2
_CODE = re.compile(r"[a-z0-9_]{2,40}")
_HOST = re.compile(r"[a-z0-9.-]{1,253}")
#: A country of a source with a built set: the readers say which schemes they know (A21e brings more).
_COUNTRY = re.compile(r"[A-Z]{2}")


class Draft(TypedDict):
    """One draft of stage 1."""

    number: int
    stratum: str
    host: str
    country: str
    spacing: float
    size: int | None
    marks: list[str]
    href: str
    level: str | None
    queue: bool
    #: The entry (B2): only in the drafts kept for the check ``a21-import``, never in the output.
    dataset_id: str


def read_drafts(path: Path) -> tuple[float, list[Draft]]:
    """When stage 1 started (seconds since the epoch) and at most :data:`MAX_TABLES` drafts of ``path``, which is
    deleted afterwards; :class:`ValueError` for a broken file."""
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    finally:
        path.unlink(missing_ok=True)
    if not isinstance(document, dict) or not isinstance(document.get("drafts"), list):
        raise ValueError("the drafts are no object with a list")
    started = document.get("started")
    if isinstance(started, bool) or not isinstance(started, (int, float)):
        raise ValueError("the drafts do not say when stage 1 started")
    drafts = []
    for item in document["drafts"][:MAX_TABLES]:
        if not isinstance(item, dict):
            raise ValueError("a draft is no object")
        number, stratum, host, country, spacing, size, marks, href, level, queue, dataset_id = (
            item.get(key) for key in ("number", "stratum", "host", "country", "spacing", "size", "marks", "href",
                                      "level", "queue", "dataset_id"))
        if not (isinstance(number, int) and not isinstance(number, bool) and number > 0
                and isinstance(stratum, str) and _CODE.fullmatch(stratum)
                and isinstance(host, str) and _HOST.fullmatch(host)
                and isinstance(country, str) and _COUNTRY.fullmatch(country)
                and isinstance(spacing, (int, float)) and not isinstance(spacing, bool) and 1.0 <= spacing <= 600.0
                and (size is None or (isinstance(size, int) and not isinstance(size, bool) and size >= 0))
                and isinstance(marks, list) and all(isinstance(m, str) for m in marks)
                and isinstance(href, str) and href.startswith("https://")
                and (level is None or (isinstance(level, str) and _CODE.fullmatch(level)))
                and isinstance(queue, bool)
                and isinstance(dataset_id, str) and 0 < len(dataset_id) <= 300):
            raise ValueError("a draft lacks number, stratum, host, country, spacing, size, marks, address, level, queue"
                             " or entry")
        drafts.append(Draft(number=number, stratum=stratum, host=host, country=country, spacing=float(spacing),
                            size=size, marks=list(marks), href=href, level=level, queue=queue, dataset_id=dataset_id))
    return float(started), drafts


def _one(importer: DisplayImporter, root: Path, draft: Draft, turns: LocalTurns, sets: Mapping[str, Path] | None,
         until: float) -> dict[str, Any]:
    """The child on one table: its numbers, or a code; the folder is gone afterwards."""
    workdir = Path(tempfile.mkdtemp(prefix="table-", dir=root))
    started = time.monotonic()
    stop_at = min(until, started + FILE_SECONDS)

    def beat() -> None:
        if time.monotonic() > stop_at:
            raise Failed("time_limit")

    try:
        if free_bytes(workdir) < DISK_BYTES:
            return {"outcome": "failed", "code": "disk_space"}
        (workdir / JOB_NAME).write_text(
            json.dumps({"source": draft["href"], "country": draft["country"], "max_bytes": MAX_BYTES,
                        "sets": str(sets[draft["country"]]) if sets and draft["country"] in sets else None,
                        "level": draft["level"]}),
            encoding="utf-8",
        )
        try:
            return importer.child(workdir, beat, turns)  # type: ignore[arg-type]
        except Failed as failed:
            return {"outcome": "failed", "code": failed.code, "detail": list(failed.detail),
                    "seconds": round(time.monotonic() - started, 1)}
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


_KINDS = {"key": "k", "key_name": "kn", "number": "n", "sign": "s", "text": "t", "blank": "b"}
_DELAY = re.compile(r"rest:crawl-delay-(\d+(?:\.\d+)?)")


def _grid_text(form: dict[str, Any]) -> str:
    if not form.get("width"):
        return f"{form.get('rows', 0)} Zeilen, keine gefuellt"
    columns = " | ".join(" ".join(f"{_KINDS.get(kind, kind)}{n}" for kind, n in column.items())
                         for column in form["columns"])
    key, key_name = form["key_column"], form["key_name_column"]
    return (f"{form['rows']} Zeilen, Breite {form['width']} ({form['width_share']:.0%}, haeufigste {form['widths']}), "
            f"Kopf {form['head']}, Fuss {form['foot']}, leer {form['blank']}, eine Zelle {form['single']}, "
            f"Linien {form['rules']}, Schluesselspalte {key or '-'}, Schluessel+Name {key_name or '-'}; "
            f"Spalten {columns}")


def _form_text(form: dict[str, Any]) -> str:
    """The form of a refused file (F36, F38) on one or more lines, counts only."""
    if "error" in form and "sheets" not in form:
        return f"\n  Form: nicht lesbar {form['error']}"
    if "sheets" in form:
        return "".join(f"\n  Blatt {i}: {_grid_text(sheet)}" for i, sheet in enumerate(form["sheets"], 1)) or (
            "\n  Form: keine sichtbaren Blaetter")
    return f"\n  Form: Trennzeichen {form['delimiter']}, Zeilen mit Anfuehrung {form['quoted_lines']}, {_grid_text(form)}"


def crawl_delays(files: Sequence[dict[str, Any]]) -> dict[str, float]:
    """Per host the longest Crawl-delay its robots.txt asked for above the bound of 30 s (F39: Otto decides after the
    run)."""
    found: dict[str, float] = {}
    for item in files:
        for detail in item.get("detail") or []:
            if (delay := _DELAY.fullmatch(detail)) and float(delay.group(1)) > 30.0:
                found[item["host"]] = max(found.get(item["host"], 0.0), float(delay.group(1)))
    return dict(sorted(found.items()))


def _line(draft: Draft, numbers: dict[str, Any]) -> str:
    head = f"Tabelle {draft['number']} ({draft['stratum']}, {draft['host']})"
    if numbers.get("outcome") == "skipped":
        return f"{head}: nicht gelesen, Zeit um"
    cost = f"{numbers.get('seconds', 0)} s, Spitze {numbers.get('peak_mb', 0)} MB"
    if numbers.get("outcome") != "read":
        detail = " ".join(numbers.get("detail") or [])
        looked = f", sieht aus wie {numbers['looks']}" if numbers.get("looks") else ""
        size = f" {numbers['bytes'] / 1024:.1f} KB" if "bytes" in numbers else ""
        over = crawl_delays([{"host": draft["host"], **numbers}])
        decide = " (Crawl-delay ueber 30 s: Otto entscheidet)" if over else ""
        form = _form_text(numbers["form"]) if numbers.get("form") else ""
        return (f"{head}: {numbers.get('format', '-')}{size} nicht gelesen {numbers.get('code')}"
                f"{' ' + detail if detail else ''}{decide}{looked}; {cost}{form}")
    cells = " ".join(f"{state} {count}" for state, count in sorted(numbers["cells"].items()))
    line = (f"{head}: {numbers['format']} {numbers['bytes'] / 1024:.1f} KB, {numbers['layout']}"
            f"{' GENESIS' if numbers['genesis'] else ''}, Schluessel {numbers['key_form']} {numbers['scheme']}, "
            f"{numbers['regions']} Gebiete, {numbers['measures']} Messgroessen, {numbers['periods']} Zeitpunkte, "
            f"Zellen: {cells}, Gebietsstand genannt: {','.join(numbers['stated']) or 'nein'}, doppelte Schluessel "
            f"{numbers['duplicates']}, Wiederholung {numbers.get('repeats') or 'keine'}; {cost}, Lesen "
            f"{numbers.get('read_seconds', 0)} s")
    checked = numbers.get("import")
    if checked:
        kept = (f", {checked['measures_kept']} Messgroessen, Werte {checked['values_kb']} KB, {checked['seconds']} s"
                if "seconds" in checked else "")
        line += f"\n  Import: Pruefung {checked['check']}{kept}"
    if numbers["symbols"]:
        told = "; ".join(f'{keyword} "{text}"' for keyword, text in numbers["symbols"])
        line += f"\n  Zeichen im Kopf (nicht ausgewertet): {len(numbers['symbols'])}: {told}"
    match = numbers.get("match")
    if match is None:
        return line
    found = numbers.get("misses") or {}
    if "rows" in found:
        top = ", ".join(f"{name} {n}" for name, n in found["top"]) or "keine"
        line += (f"\n  Ebene im Titel {found['title_level'] or 'keine'}: {found['hit']} von {found['rows']} Zeilen "
                 f"treffen; haeufigste Nicht-Treffer: {top}; ruhende Ebene (nicht gezaehlt) {found.get('resting', 0)}")
    if match["note"] is not None:
        return f"{line}\n  Zuordnung: keine Karte {match['note']}, {match['matched']} Treffer"
    missing = match.get("missing") or []
    older = f", fehlend je Zeitpunkt (alt bis neu) {missing}" if missing else ""
    return (f"{line}\n  Zuordnung: {match['set']} {match['stand']}, {match['matched']} von {match['rows']} Zeilen, "
            f"{match['rows_other_level']} einer anderen Ebene{older}")


def summarize(files: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """The counts over all tables: formats, key forms, stands, notes of the match, sets, time and memory."""
    read = [item for item in files if item.get("outcome") == "read"]
    matched = [item["match"] for item in read if item.get("match")]
    costs = [item for item in files if "seconds" in item]
    missing = [max(m["missing"]) for m in matched if m.get("missing")]
    levelled = [item for item in read if (item.get("misses") or {}).get("title_level") and "rows" in item["misses"]]
    classes: Counter[str] = Counter()
    for item in levelled:
        classes.update({name: n for name, n in item["misses"]["top"]})
    return {
        "outcomes": dict(sorted(Counter(item.get("code") or item.get("outcome") for item in files).items())),
        "queue": {"read": sum(1 for item in read if item.get("queue")),
                  "read_with_level": sum(1 for item in levelled if item.get("queue")),
                  "rows": sum(item["misses"]["rows"] for item in levelled),
                  "hits": sum(item["misses"]["hit"] for item in levelled),
                  "resting": sum(item["misses"].get("resting", 0) for item in levelled),
                  "misses": dict(classes.most_common())},
        "looks": dict(sorted(Counter(item["looks"] for item in files if item.get("looks")).items())),
        "formats": dict(sorted(Counter(item.get("format", "-") for item in files if item.get("outcome") != "skipped").items())),
        "key_forms": dict(sorted(Counter(f"{item['key_form']} {item['scheme']}" for item in read).items())),
        "layouts": dict(sorted(Counter(item["layout"] for item in read).items())),
        "stated": dict(sorted(Counter(kind for item in read for kind in item["stated"] or ["none"]).items())),
        "notes": dict(sorted(Counter(m["note"] or "map" for m in matched).items())),
        "sets": dict(sorted(Counter(f"{m['set']} {m['stand']}" for m in matched if m["set"]).items())),
        "symbols": dict(sorted(Counter(keyword for item in read for keyword, _ in item["symbols"]).items())),
        "repeats": dict(sorted(Counter(item.get("repeats") or "none" for item in read).items())),
        "duplicates": sum(1 for item in read if item.get("duplicates")),
        "imports": dict(sorted(Counter(item["import"]["check"] for item in read if item.get("import")).items())),
        "rest": dict(sorted(Counter(d for item in files for d in item.get("detail") or [] if d.startswith("rest:")).items())),
        "crawl_delay_over_30": crawl_delays(files),
        "forms": dict(sorted(Counter(item.get("format", "-") for item in files if item.get("form")).items())),
        "missing_max": {"tables": len(missing), "any": sum(1 for share in missing if share > 0),
                        "over_5_percent": sum(1 for share in missing if share > 0.05)},
        "seconds": {"sum": round(sum(float(i["seconds"]) for i in costs), 1),
                    "max": max((float(i["seconds"]) for i in costs), default=0.0),
                    "read_max": max((float(i.get("read_seconds") or 0) for i in read), default=0.0)},
        "peak_mb_max": max((float(i.get("peak_mb") or 0) for i in files), default=0.0),
    }


def _parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m earthx.jobs.table_harvest_trial", description=__doc__.splitlines()[0])
    parser.add_argument("--drafts", type=Path, required=True, help="the drafts of earthx.discovery.table_trial_probe")
    parser.add_argument("--json", type=Path, default=None, help="also write the results as JSON")
    parser.add_argument("--no-boundaries", action="store_true", help="only read, no database")
    parser.add_argument("--keep-drafts", type=Path, default=None,
                        help="also write the drafts with the check of each (entries and addresses: not for sending)")
    return parser.parse_args(argv)


def kept_drafts(drafts: Sequence[Draft], files: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """The drafts with the check of the import of each (``check``: its reason, ``None`` for a table not read), for the
    check ``a21-import`` (B2, Otto 22.12.2026): it takes exactly those that passed. Entries and addresses: the file stays
    in the output folder, readable by its owner only, and goes to no one."""
    checks = {item["number"]: (item.get("import") or {}).get("check") for item in files}
    return {"drafts": [{"number": d["number"], "dataset_id": d["dataset_id"], "href": d["href"], "host": d["host"],
                        "queue": d["queue"], "check": checks.get(d["number"])} for d in drafts]}


def _write_private(path: Path, text: str) -> None:
    """``text`` into ``path``, readable by this user only."""
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0), 0o600)
    os.fchmod(descriptor, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as file:
        file.write(text)


def _sets(no_boundaries: bool, countries: Sequence[str], root: Path) -> dict[str, Path] | None:
    """The built sets of each country of the drafts, in the file the worker's import writes (with areas and extents),
    one per country; ``None`` for no match. Prints how many sets and keys each country has."""
    if no_boundaries:
        return None
    paths: dict[str, Path] = {}
    try:
        with psycopg.connect(connect_timeout=10, application_name="earthx-table-harvest-trial") as conn:
            conn.read_only = True
            for country in sorted(set(countries)):
                path = root / f"sets-{country}.json"
                if write_sets(conn, country, path):
                    paths[country] = path
    except psycopg.Error as error:
        # The class only: the text of a database error names the host and address of the database.
        print(f"Grenzen nicht lesbar ({type(error).__name__}); nur Lesen", flush=True)
        return None
    for country, path in paths.items():
        sets = json.loads(path.read_text(encoding="utf-8"))
        print(f"Grenzen {country}: " + ", ".join(f"{s['set_id']} {s['stand']} ({len(s['keys'])})" for s in sets),
              flush=True)
    if not paths:
        print("Grenzen: keine gebaut", flush=True)
    return paths


def interleave(drafts: Sequence[Draft]) -> list[Draft]:
    """The drafts with the hosts in turn (one table of each host, then the next of each): the wait for one host's
    spacing passes while the tables of others are read, instead of one host's tables waiting one after the other."""
    by_host: dict[str, list[Draft]] = {}
    for draft in drafts:
        by_host.setdefault(draft["host"], []).append(draft)
    ordered: list[Draft] = []
    while any(by_host.values()):
        for queue in by_host.values():
            if queue:
                ordered.append(queue.pop(0))
    return ordered


def run_drafts(drafts: Sequence[Draft], importer: DisplayImporter, root: Path, sets: Mapping[str, Path] | None,
               until: float,
               report: Callable[[Draft, dict[str, Any]], None] = lambda _d, _n: None) -> list[dict[str, Any]]:
    """Every draft in turn, one :class:`LocalTurns` per host kept over its tables; what is left at ``until`` is
    ``skipped``."""
    turns: dict[str, LocalTurns] = {}
    files = []
    for draft in interleave(drafts):
        if time.monotonic() >= until:
            numbers: dict[str, Any] = {"outcome": "skipped"}
        else:
            keeper = turns.setdefault(draft["host"], LocalTurns(draft["host"], draft["spacing"], draft["spacing"]))
            numbers = _one(importer, root, draft, keeper, sets, until)
        numbers = {"number": draft["number"], "stratum": draft["stratum"], "queue": draft["queue"],
                   "host": draft["host"], "marks": draft["marks"], **numbers}
        files.append(numbers)
        report(draft, numbers)
    return files


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(sys.argv[1:] if argv is None else argv)
    configure_logging()
    try:
        started, drafts = read_drafts(args.drafts)
    except (OSError, ValueError) as error:
        # The kind only: a broken file must not echo an address.
        print(f"Entwuerfe nicht lesbar ({type(error).__name__})", flush=True)
        return 3
    until = time.monotonic() + max(0.0, TOTAL_SECONDS - (time.time() - started))
    print(f"Tabellen-Probelauf: {len(drafts)} Tabellen aus der Probe, "
          f"{max(0, round((until - time.monotonic()) / 60, 1))} min uebrig", flush=True)
    root = Path(tempfile.mkdtemp(prefix="earthx-table-trial-"))
    importer = DisplayImporter(
        WorkerConfig(workdir=root), None, name="trial", context=spawn_context(),  # type: ignore[arg-type]
        stopping=threading.Event(), connect=lambda: None, database_ok=lambda: None,  # type: ignore[arg-type,return-value]
        target=ChildTarget("earthx.jobs.table_trial_child", "run_child"),
    )
    try:
        sets = _sets(args.no_boundaries, [draft["country"] for draft in drafts], root)
        files = run_drafts(drafts, importer, root, sets, until,
                           lambda draft, numbers: print(_line(draft, numbers), flush=True))
    finally:
        shutil.rmtree(root, ignore_errors=True)
    summary = summarize(files)
    print(f"Ergebnis: {summary['outcomes']}; Formate {summary['formats']}; Zuordnung {summary['notes']}", flush=True)
    queue = summary["queue"]
    print(f"Was die Warteschlange naehme: {queue['read']} gelesen, {queue['read_with_level']} mit Ebene im Titel; "
          f"{queue['hits']} von {queue['rows']} Zeilen treffen; Nicht-Treffer {queue['misses'] or 'keine'}; "
          f"ruhende Ebene (nicht gezaehlt) {queue['resting']}", flush=True)
    print(f"Nicht gelesene Dateien sehen aus wie {summary['looks'] or '-'}; Form ausgegeben {summary['forms'] or '-'}",
          flush=True)
    print(f"Wiederholte Schluessel: {summary['repeats']}, Tabellen mit doppelten {summary['duplicates']}; "
          f"Import-Pruefung {summary['imports'] or '-'}", flush=True)
    print(f"Ruhe der Hosts: {summary['rest'] or '-'}; Crawl-delay ueber 30 s (Otto entscheidet): "
          f"{summary['crawl_delay_over_30'] or '-'}", flush=True)
    print(f"Zeit: Summe {summary['seconds']['sum']} s, laengste {summary['seconds']['max']} s (Lesen "
          f"{summary['seconds']['read_max']} s); Spitze {summary['peak_mb_max']} MB", flush=True)
    if args.json is not None:
        args.json.write_text(json.dumps({"files": files, "summary": summary}, indent=1, ensure_ascii=False),
                             encoding="utf-8")
    if args.keep_drafts is not None:
        kept = kept_drafts(drafts, files)
        _write_private(args.keep_drafts, json.dumps(kept))
        passed = sum(1 for d in kept["drafts"] if d["check"] == "ok" and d["queue"])
        print(f"Entwuerfe fuer a21-import behalten ({args.keep_drafts.name}, nicht weitergeben): {passed} bestanden",
              flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
