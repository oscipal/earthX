"""The export of the check ``a28-export`` (A28; plan docs/plans/anzeige/a28-leserezepte.md §7, F6 = 1 with Otto's
condition of 23.12.2026): the table imports refused for their layout, grouped by their print, with an excerpt of one
example file for the largest groups, as one text file Otto uploads.

``python -m earthx.jobs.table_recipe_export --out /run/out`` in the container of the worker, **with the worker stopped
by hand before** (``docker compose stop worker``; a check block may not stop it, ``docs/lokale-pruefung.md``): the
export fetches its examples on turns of its own (:class:`~earthx.jobs.display_trial.LocalTurns`), and a running worker
would hold turns of the same hosts at the same time. The block checks that the worker is stopped and ends otherwise.

It reads ``earthx_table_import`` over a read-only connection: every import that ended with a layout code
(:data:`~earthx.jobs.table_imports.LAYOUT_CODES`), grouped by country and print, the largest group first. For the
:data:`EXCERPT_GROUPS` largest it fetches one example file, each in a child process (B9) through ``gateway``
(:mod:`earthx.jobs.table_excerpt_child`): one host at a time at the spacing of ``hosts.yaml`` (at least 1 s), with its
``robots.txt`` and a ``Crawl-delay`` up to 30 s; a file that fails gives way to the next of its group, at most
:data:`TRIES`; the whole run at most :data:`TOTAL_SECONDS`, after which the groups stand without an excerpt. It writes
nothing to the database or the object store; each file lies in a temporary folder deleted after it.

The output (``a28-export.txt``, at most :data:`MAX_BYTES`, cut at the end of a group) names a group by its number in
this run, its country, codes, formats and hosts, and gives its print and excerpt. It never names an address, an entry,
a title, a hash or anything of HTTP (plan §7.3).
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
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import psycopg

from earthx.jobs.config import WorkerConfig
from earthx.jobs.display_import import DISK_BYTES, SPACING_S, DisplayImporter, Failed, free_bytes
from earthx.jobs.display_trial import LocalTurns
from earthx.jobs.entry import ChildTarget
from earthx.jobs.source_hosts import HostTurns, display_turns
from earthx.jobs.table_imports import LAYOUT_CODES
from earthx.jobs.worker import spawn_context
from earthx.logging import configure_logging
from earthx.processing.source_turns import source_turn_limits
from earthx.processing.table_excerpt import JOB_NAME, mask_text, sheet_label
from earthx.processing.table_print import sheet_of

__all__ = ["EXCERPT_GROUPS", "LINE_GROUPS", "MAX_BYTES", "OUT_NAME", "RESTART", "Group", "export_text", "group_rows",
           "main", "read_rows"]

OUT_NAME = "a28-export.txt"
#: The groups with an excerpt and those with one line each (plan §7.2); the rest is counted.
EXCERPT_GROUPS = 25
LINE_GROUPS = 150
#: The groups with a recipe listed (their lines are counted before the limit of the output).
RECIPE_GROUPS = 50
#: The largest output, so that Otto can upload it (plan §7.2).
MAX_BYTES = 200 * 1024
#: The files tried per group, the seconds of one and of the whole run.
TRIES = 3
FILE_SECONDS = 300.0
TOTAL_SECONDS = 20 * 60.0
MAX_FILE_BYTES = 50 * 1024**2
LINE_PRINT = 160
RESTART = "worker wieder starten: docker compose start worker"
_DETAIL = re.compile(r"[a-z_]{2,24}:[a-z0-9_.-]{1,32}")
_HOST = re.compile(r"[a-z0-9.-]{1,253}")

_ROWS = """
SELECT country, layout_print, CASE WHEN status = 'failed' THEN reason ELSE check_reason END AS code, detail, format,
       host, recipe, source
FROM public.earthx_table_import
WHERE status IN ('failed', 'done') AND CASE WHEN status = 'failed' THEN reason ELSE check_reason END = ANY(%s)
ORDER BY updated_at DESC, dataset_id
"""


@dataclass(frozen=True, slots=True)
class Row:
    """One import refused for its layout; ``source`` only to fetch an example, never in the output."""

    country: str
    layout_print: str | None
    code: str
    detail: tuple[str, ...]
    fmt: str
    host: str
    recipe: str | None
    source: str


@dataclass(slots=True)
class Group:
    country: str
    layout_print: str
    rows: list[Row] = field(default_factory=list)
    excerpt: list[str] | None = None
    note: str = ""

    @property
    def code(self) -> str:
        return Counter(row.code for row in self.rows).most_common(1)[0][0]


def _fmt(layout_print: str | None, stored: str | None) -> str:
    """The format of a row: the name its print gives (``csv-semicolon``), else the stored one."""
    words = (layout_print or "").split("\n", 1)[0].split()
    return words[2] if len(words) >= 3 else (stored or "-")


def read_rows(conn: psycopg.Connection) -> list[Row]:
    """Every import that ended with a layout code, the newest first."""
    rows = conn.execute(_ROWS, (sorted(LAYOUT_CODES),)).fetchall()
    return [Row(country, print_, code, tuple(detail or ()), _fmt(print_, fmt), host, recipe, source)
            for country, print_, code, detail, fmt, host, recipe, source in rows]


def group_rows(rows: Iterable[Row]) -> list[Group]:
    """The rows with a print in groups of country and print: the most files first, then by code and print."""
    groups: dict[tuple[str, str], Group] = {}
    for row in rows:
        if row.layout_print is not None:
            groups.setdefault((row.country, row.layout_print), Group(row.country, row.layout_print)).rows.append(row)
    return sorted(groups.values(), key=lambda g: (-len(g.rows), g.code, g.country, g.layout_print))


def _details(row: Row) -> list[str]:
    return [d for d in row.detail if _DETAIL.fullmatch(d)]


def _counted(counter: Counter[str], most: int) -> str:
    shown = ", ".join(f"{name} ×{n}" for name, n in counter.most_common(most))
    rest = len(counter) - most
    return shown + (f", {rest} weitere" if rest > 0 else "")


def _hosts(group: Group) -> str:
    return _counted(Counter(row.host for row in group.rows if _HOST.fullmatch(row.host)), 3)


def _masked_print(text: str) -> tuple[str, bool]:
    lines = [mask_text(line) for line in text.splitlines()]
    shown = "\n".join(lines)
    return shown, shown != text


def _group_block(number: int, group: Group) -> str:
    codes = Counter(" ".join([row.code, *_details(row)]) for row in group.rows)
    formats = Counter(row.fmt for row in group.rows)
    shown, masked = _masked_print(group.layout_print)
    lines = [f"### Gruppe {number}: {len(group.rows)} Dateien, {group.country}",
             f"Codes: {_counted(codes, 5)}",
             f"Formate: {_counted(formats, 3)}; Hosts: {_hosts(group)}",
             "Abdruck" + (" (maskiert: kein Rezept moeglich, Otto fragen)" if masked else "") + ":",
             *(f"    {line}" for line in shown.splitlines())]
    if group.excerpt is not None:
        lines += ["Auszug:", *(f"    {line}" for line in group.excerpt)]
    else:
        lines.append(f"Auszug: keiner ({group.note or 'nicht versucht'})")
    return "\n".join(lines) + "\n"


def _one_line(number: int, group: Group) -> str:
    shown, _ = _masked_print(group.layout_print)
    flat = shown.replace("\n", " / ")
    flat = flat if len(flat) <= LINE_PRINT else flat[: LINE_PRINT - 1] + "…"
    formats = ",".join(sorted({row.fmt for row in group.rows}))
    codes = ",".join(f"{c} ×{n}" for c, n in Counter(r.code for r in group.rows).most_common())
    return f"{number}. {len(group.rows)} Dateien, {group.country}, {codes}, {formats}: {flat}\n"


def _sums(rows: Sequence[Row], groups: Sequence[Group]) -> str:
    by_code: dict[str, list[Row]] = {}
    for row in rows:
        by_code.setdefault(row.code, []).append(row)
    lines = ["## 1. Summen", f"Layout-Fehler: {len(rows)}; Gruppen: {len(groups)}"]
    for code, items in sorted(by_code.items(), key=lambda item: (-len(item[1]), item[0])):
        printed = sum(1 for row in items if row.layout_print is not None)
        tried = sum(1 for row in items if row.recipe is not None)
        lines.append(f"- {code}: {len(items)}, mit Abdruck {printed}, ohne {len(items) - printed}, "
                     f"mit Rezept versucht {tried}")
    top = sum(len(g.rows) for g in groups[:EXCERPT_GROUPS])
    share = top / len(rows) if rows else 0.0
    lines.append(f"Die {min(EXCERPT_GROUPS, len(groups))} groessten Gruppen: {top} Dateien ({share:.0%} aller "
                 "Layout-Fehler)")
    if any(row.layout_print is None for row in rows):
        lines.append("Ohne Abdruck: vor Migration 066 importiert; catalog-load fordert sie neu an (je Lauf 500).")
    return "\n".join(lines) + "\n"


def _with_recipe(groups: Sequence[Group]) -> str:
    lines = ["## 2. Gruppen mit Rezept, die trotzdem scheitern"]
    found = [(number, group) for number, group in enumerate(groups, 1) if any(r.recipe for r in group.rows)]
    for number, group in found[:RECIPE_GROUPS]:
        recipes = Counter(row.recipe for row in group.rows if row.recipe)
        codes = Counter(row.code for row in group.rows if row.recipe)
        lines.append(f"- Gruppe {number}: {_counted(recipes, 3)}; Codes {_counted(codes, 5)}")
    if not found:
        lines.append("keine")
    elif len(found) > RECIPE_GROUPS:
        lines.append(f"{len(found) - RECIPE_GROUPS} weitere Gruppen mit Rezept")
    return "\n".join(lines) + "\n"


def export_text(rows: Sequence[Row], groups: Sequence[Group], *, minutes: float, limit: int = MAX_BYTES) -> str:
    """The output (plan §7.2): sums, groups with a recipe, the largest groups with their excerpt, the next ones in a
    line each, the rest as a count; at most ``limit`` bytes, cut at the end of a group."""
    head = [f"# a28-export: {len(rows)} Layout-Fehler in {len(groups)} Gruppen; Abrufe {minutes:.1f} min\n",
            _sums(rows, groups), _with_recipe(groups), f"## 3. Die {EXCERPT_GROUPS} groessten Gruppen\n"]
    # Each block with whether it is a group, to count what a cut leaves out.
    blocks = [(_group_block(number, group), True) for number, group in enumerate(groups[:EXCERPT_GROUPS], 1)]
    blocks.append((f"## 4. Die naechsten {LINE_GROUPS} Gruppen\n", False))
    blocks += [(_one_line(number, group), True)
               for number, group in enumerate(groups[EXCERPT_GROUPS: EXCERPT_GROUPS + LINE_GROUPS], EXCERPT_GROUPS + 1)]
    rest = groups[EXCERPT_GROUPS + LINE_GROUPS:]
    blocks.append((f"## 5. Rest: {len(rest)} Gruppen, {sum(len(g.rows) for g in rest)} Dateien\n", False))
    tail = f"\n{RESTART}\n"
    reserve = 200 + len(tail.encode())
    out = "".join(head)
    size = len(out.encode())
    for index, (block, _) in enumerate(blocks):
        if size + len(block.encode()) > limit - reserve:
            left = sum(1 for _, is_group in blocks[index:] if is_group) + len(rest)
            out += f"\nAusgabe bei {limit // 1024} KB abgeschnitten: {left} Gruppen nicht gezeigt.\n"
            break
        out += block
        size += len(block.encode())
    return out + tail


def _job(workdir: Path, row: Row) -> None:
    # The sheet by the name the print gives: a refusal of the match has no detail ``sheet:<i>``.
    label = sheet_label(row.layout_print) if row.layout_print else None
    (workdir / JOB_NAME).write_text(json.dumps({"source": row.source, "max_bytes": MAX_FILE_BYTES,
                                                "sheet": sheet_of(row.detail), "sheet_label": label}),
                                    encoding="utf-8")


def _candidates(group: Group) -> list[Row]:
    """Up to :data:`TRIES` files of the group, other addresses first."""
    seen: set[str] = set()
    picked = []
    for row in group.rows:
        if row.source not in seen:
            seen.add(row.source)
            picked.append(row)
    return picked[:TRIES]


def fetch_excerpts(groups: Sequence[Group], fetch_one: Callable[[Row, LocalTurns, float], list[str]],
                   spacing: Callable[[str], float], until: float) -> None:
    """An excerpt for each of the :data:`EXCERPT_GROUPS` largest groups, one :class:`LocalTurns` per host kept over
    the run; ``fetch_one`` raises :class:`Failed` for a file that fails."""
    turns: dict[str, LocalTurns] = {}
    for group in groups[:EXCERPT_GROUPS]:
        failures: list[str] = []
        for row in _candidates(group):
            if time.monotonic() >= until:
                group.note = "Zeit um"
                break
            keeper = turns.setdefault(row.host, LocalTurns(row.host, spacing(row.host)))
            try:
                group.excerpt = fetch_one(row, keeper, until)
                break
            except Failed as failed:
                failures.append(failed.code)
        if group.excerpt is None and failures:
            group.note = "Abruf gescheitert: " + ", ".join(failures)


def _spacing(limits: Mapping[str, HostTurns]) -> Callable[[str], float]:
    return lambda host: max(1.0, display_turns(limits, host, SPACING_S).interval_s)


def _child_fetch(importer: DisplayImporter, root: Path) -> Callable[[Row, LocalTurns, float], list[str]]:
    def fetch_one(row: Row, turns: LocalTurns, until: float) -> list[str]:
        workdir = Path(tempfile.mkdtemp(prefix="excerpt-", dir=root))
        stop_at = min(until, time.monotonic() + FILE_SECONDS)

        def beat() -> None:
            if time.monotonic() > stop_at:
                raise Failed("time_limit")

        try:
            if free_bytes(workdir) < DISK_BYTES:
                raise Failed("disk_space")
            _job(workdir, row)
            info: dict[str, Any] = importer.child(workdir, beat, turns)  # type: ignore[arg-type]
            lines = info.get("lines")
            if not isinstance(lines, list) or not all(isinstance(line, str) for line in lines):
                raise Failed("unknown")
            return lines
        finally:
            shutil.rmtree(workdir, ignore_errors=True)

    return fetch_one


def _parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m earthx.jobs.table_recipe_export",
                                     description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, required=True, help="the folder of the output")
    parser.add_argument("--no-fetch", action="store_true", help="groups and prints only, no example file")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(sys.argv[1:] if argv is None else argv)
    configure_logging()
    try:
        with psycopg.connect(connect_timeout=10, application_name="earthx-table-recipe-export") as conn:
            conn.read_only = True
            rows = read_rows(conn)
    except psycopg.Error as error:
        # The class only: the text of a database error names the host and address of the database.
        print(f"Importe nicht lesbar ({type(error).__name__})", flush=True)
        print(RESTART, flush=True)
        return 1
    groups = group_rows(rows)
    print(f"a28-export: {len(rows)} Layout-Fehler in {len(groups)} Gruppen", flush=True)
    started = time.monotonic()
    if not args.no_fetch and groups:
        root = Path(tempfile.mkdtemp(prefix="earthx-recipe-export-"))
        importer = DisplayImporter(
            WorkerConfig(workdir=root), None, name="export", context=spawn_context(),  # type: ignore[arg-type]
            stopping=threading.Event(), connect=lambda: None, database_ok=lambda: None,  # type: ignore[arg-type,return-value]
            target=ChildTarget("earthx.jobs.table_excerpt_child", "run_child"),
        )
        limits = {host: HostTurns(*pair) for host, pair in source_turn_limits().items()}
        try:
            fetch_excerpts(groups, _child_fetch(importer, root), _spacing(limits), started + TOTAL_SECONDS)
        finally:
            shutil.rmtree(root, ignore_errors=True)
    text = export_text(rows, groups, minutes=(time.monotonic() - started) / 60)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / OUT_NAME).write_text(text, encoding="utf-8")
    shown = sum(1 for g in groups[:EXCERPT_GROUPS] if g.excerpt is not None)
    print(f"{OUT_NAME}: {len(text.encode()) / 1024:.1f} KB, Auszuege {shown} von {min(EXCERPT_GROUPS, len(groups))}",
          flush=True)
    print(RESTART, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
