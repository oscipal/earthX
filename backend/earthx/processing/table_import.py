"""The core of a table import: one statistics table to the file of values of the map (A21c PR 2; plan §8.3, §8.4).

Runs in the child of the worker (:mod:`earthx.jobs.table_child`) and knows no database and no object store (B9). The
shell leaves ``job.json`` (``source``, ``country``, ``max_bytes``, ``sets``: the path of the file of boundary keys it read
from ``earthx_boundary_key``) in the work directory; this module fetches the table through the ``fetch`` it is given,
and writes into the work directory:

* ``values.json.gz`` (gzip, only for a passed check): the set and stand, the measures with unit, kind and their classes
  (quantiles, natural breaks, equal intervals over all periods; for a count also per km², plan §6.3), the periods, the
  default measure and period, the area of each key in km², and per measure and period each key's value, state and mark;
* ``result.json``: the outcome of the check and its numbers (codes and counts only, no key, name or address), with the
  shape of the keys (:func:`key_shape`: form, lengths, share per level) also for a table that matched nothing.
* ``layout_print`` in ``result.json`` for a table the match refused with a layout code, or ``layout-print.txt`` for a file
  the reader refused with one (:mod:`earthx.processing.table_print`, A28): the print of its layout, no value of its body.

**Steps:** read (A21b: :func:`~earthx.processing.table_formats.read_table`, in the scheme of the source's country), match
(:func:`~earthx.processing.table_keys.match_regions`), drop the measures with fewer than :data:`MIN_AREAS` areas with a
value in every period (§5.2), classes (§6.1) and density (§6.3), and the check of §8.4 that needs the values:

* **Keys:** what the match demands (90 % of the rows of one level, no key twice, :data:`MIN_AREAS` areas); rows of a
  level that rests are no miss (F40);
* **Values:** a measure with one value for every area in every period says nothing on a map and is dropped by itself
  (``measures_constant``; Otto 21.12.2026: A5); the default measure (the first that stays) has a value for at least
  half of the matched areas in the newest period (``values_sparse``) and not one value for all of them there
  (``values_constant``, also where every measure was constant);
* **Sample:** three areas, drawn with the version as seed, have in the written ``values.json.gz`` the value of their row
  in the table (``sample_differs``).

The place of the data against the entry and the set being still built are checked by the step, which has both. A file of
values above :data:`MAX_VALUES_BYTES` loses its last measures until it fits (``truncated``, §5.5).
"""

from __future__ import annotations

import gzip
import json
import random
import resource
import time
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from earthx.processing.table_classes import METHODS, classify
from earthx.processing.table_formats import format_of, read_table
from earthx.processing.table_keys import MIN_AREAS, BoundaryKeys, Match, match_regions
from earthx.processing.table_layout import Table
from earthx.processing.table_print import LAYOUT_CODES, PRINT_VERSION, layout_print, sheet_of
from earthx.processing.vector_import import ImportFailed

__all__ = [
    "JOB_NAME",
    "MAX_VALUES_BYTES",
    "PRINT_NAME",
    "RESULT_NAME",
    "SAMPLE",
    "SOURCE_NAME",
    "VALUES_NAME",
    "Area",
    "build_values",
    "check_matched",
    "check_values",
    "key_shape",
    "read_area_sets",
    "run_table_import",
]

JOB_NAME, RESULT_NAME, SOURCE_NAME, VALUES_NAME = "job.json", "result.json", "source.bin", "values.json.gz"
#: The layout print of a file the reader refused with a layout code (A28): the child ends with the code, the shell reads
#: this file beside it.
PRINT_NAME = "layout-print.txt"
#: The file of values at most, packed (plan §5.5).
MAX_VALUES_BYTES = 5 * 1024**2
#: Areas compared between the file of values and the table (plan §8.4).
SAMPLE = 3
#: The default measure needs a value for this share of the matched areas in the newest period (plan §8.4).
MIN_VALUED_SHARE = 0.5
#: The version of the shape of ``values.json.gz``, for the route of A21d.
VALUES_FORMAT = 1


@dataclass(frozen=True, slots=True)
class Area:
    """What the map needs of one boundary key besides its value: area in km² and extent (west, south, east, north)."""

    km2: float
    box: tuple[float, float, float, float]


def read_area_sets(path: Path) -> tuple[list[BoundaryKeys], dict[tuple[str, str], dict[str, Area]]]:
    """The boundary sets the shell wrote: ``[{set_id, stand, keys: {key: [name, km2, west, south, east, north]}}]``."""
    document = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(document, list):
        raise ValueError("the sets are no list")
    sets: list[BoundaryKeys] = []
    areas: dict[tuple[str, str], dict[str, Area]] = {}
    for item in document:
        set_id, stand, keys = item.get("set_id"), item.get("stand"), item.get("keys")
        if not (isinstance(set_id, str) and len(set_id) > 3 and isinstance(stand, str) and isinstance(keys, dict)):
            raise ValueError("a set lacks its id, stand or keys")
        names: dict[str, str] = {}
        own: dict[str, Area] = {}
        for key, row in keys.items():
            if not (isinstance(row, list) and len(row) == 6):
                raise ValueError("a key of a set is no row of name, area and extent")
            names[str(key)] = str(row[0])
            own[str(key)] = Area(float(row[1]), (float(row[2]), float(row[3]), float(row[4]), float(row[5])))
        sets.append(BoundaryKeys(set_id, set_id[:2].upper(), set_id[3:], stand, names))
        areas[(set_id, stand)] = own
    return sets, areas


def _kept_measures(table: Table, match: Match) -> tuple[list[int], int]:
    """The measures with at least :data:`MIN_AREAS` matched areas with a value in some period (plan §5.2) and more than
    one value over all areas and periods (A5), and the number of those dropped as constant."""
    kept: list[int] = []
    constant = 0
    for m in range(len(table.measures)):
        best = 0
        values: set[float] = set()
        for p in range(len(table.periods)):
            found = [cell.value for key, cell in zip(match.keys, table.columns.get((m, p), ()), strict=False)
                     if key is not None and cell.has_value]
            best = max(best, len(found))
            if len(values) < 2:
                values.update(found)
        if best < MIN_AREAS:
            continue
        if len(values) < 2:
            constant += 1
            continue
        kept.append(m)
    return kept, constant


def _cells(table: Table, match: Match, m: int, p: int) -> dict[str, list[Any]]:
    """Key to ``[value, state, mark]`` of the matched areas of one measure and period; a missing cell is left out."""
    found: dict[str, list[Any]] = {}
    for key, cell in zip(match.keys, table.columns.get((m, p), ()), strict=False):
        if key is None or cell.state in ("missing", "text"):
            continue
        found[key] = [cell.value, cell.state, cell.flag]
    return found


def _classes(values: Sequence[float]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for method in METHODS:
        found = classify(values, method)
        out[method] = {"bounds": list(found.bounds), "counts": list(found.counts), "diverging": found.diverging,
                       "exact": found.exact}
    return out


def build_values(table: Table, match: Match, areas: Mapping[str, Area], measures: Sequence[int]) -> dict[str, Any]:
    """The document of ``values.json.gz`` for the kept ``measures`` (see the module text)."""
    matched = sorted({key for key in match.keys if key is not None})
    out_measures: list[dict[str, Any]] = []
    data: list[list[dict[str, list[Any]]]] = []
    for m in measures:
        measure = table.measures[m]
        per_period = [_cells(table, match, m, p) for p in range(len(table.periods))]
        values = [cell[0] for cells in per_period for cell in cells.values() if cell[0] is not None]
        entry: dict[str, Any] = {"name": measure.name, "unit": measure.unit, "kind": measure.kind,
                                 "classes": _classes(values)}
        if measure.kind == "count":
            dense = [cell[0] / areas[key].km2 for cells in per_period for key, cell in cells.items()
                     if cell[0] is not None and key in areas and areas[key].km2 > 0]
            if dense:
                entry["density_classes"] = _classes(dense)
        out_measures.append(entry)
        data.append(per_period)
    return {
        "format": VALUES_FORMAT,
        "set": match.set_id,
        "stand": match.stand,
        "level": match.level,
        "measures": out_measures,
        "periods": list(table.periods),
        "default": {"measure": 0, "period": len(table.periods) - 1},
        "areas": {key: round(areas[key].km2, 6) for key in matched if key in areas},
        "values": data,
        "truncated": table.truncated,
    }


def key_shape(table: Table, match: Match) -> dict[str, Any]:
    """What the keys of a table are, without a key (A2, Otto 21.12.2026): their form (``strict``, ``repairable``,
    ``none`` for names), the three most frequent lengths with their number, and per level of the built sets the best
    share of the rows of that level that a set holds, in percent (what the match compared, also where it found none)."""
    lengths = Counter(len(region.key) for region in table.regions if region.key)
    best: dict[str, int] = {}
    for name, share in match.shares.items():
        level = name.split("@", 1)[0].split("-", 1)[-1]
        best[level] = max(best.get(level, 0), int(share * 100))
    return {"key_form": table.key_form, "key_lengths": [[n, count] for n, count in lengths.most_common(3)],
            "key_shares": dict(sorted(best.items()))}


def check_values(document: Mapping[str, Any], matched: int, constant: int = 0) -> str:
    """``ok``, or why the default measure is no map (plan §8.4): ``values_sparse`` or ``values_constant``. Without a
    measure left it is ``values_constant`` where ``constant`` measures were dropped as constant, else ``values_sparse``."""
    if not document["measures"]:
        return "values_constant" if constant else "values_sparse"
    newest = document["values"][0][document["default"]["period"]]
    valued = [cell[0] for cell in newest.values() if cell[0] is not None]
    if len(valued) < max(MIN_AREAS, MIN_VALUED_SHARE * matched):
        return "values_sparse"
    if len(set(valued)) < 2:
        return "values_constant"
    return "ok"


def _sample_differs(path: Path, table: Table, match: Match, measures: Sequence[int], seed: str) -> bool:
    """Whether :data:`SAMPLE` areas of the default measure and period read back from the written file differ from the
    cells of their rows in the table (plan §8.4)."""
    written = json.loads(gzip.decompress(path.read_bytes()))
    period = len(table.periods) - 1
    cells = table.columns.get((measures[0], period), ())
    rows = [(key, cell) for key, cell in zip(match.keys, cells, strict=False) if key is not None and cell.has_value]
    stored = written["values"][0][period]
    for key, cell in random.Random(seed).sample(rows, min(SAMPLE, len(rows))):
        if key not in stored or stored[key][0] != cell.value or stored[key][1] != cell.state:
            return True
    return False


def _write_packed(path: Path, document: Mapping[str, Any]) -> int:
    data = gzip.compress(json.dumps(document, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), mtime=0)
    path.write_bytes(data)
    return len(data)


def _bounds(match: Match, areas: Mapping[str, Area]) -> tuple[float, float, float, float] | None:
    boxes = [areas[key].box for key in match.keys if key is not None and key in areas]
    if not boxes:
        return None
    return (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))


def _peak_mb() -> float:
    return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1)


def _result(outcome: str, reason: str, **numbers: Any) -> dict[str, Any]:
    return {"outcome": outcome, "check_reason": reason, "peak_mb": _peak_mb(), **numbers}


def check_matched(
    table: Table, match: Match, areas: Mapping[tuple[str, str], Mapping[str, Area]], workdir: Path, seed: str,
) -> tuple[str, dict[str, Any]]:
    """The check of §8.4 for a matched table: ``ok`` or why not, and the numbers it adds (set, stand, extent, the
    measures kept). Leaves ``values.json.gz`` in ``workdir`` only for ``ok``; the trial ``a21-probe`` runs it too."""
    own = areas.get((match.set_id or "", match.stand or ""), {})
    measures, constant = _kept_measures(table, match)
    # The default is the first measure that differs between areas in the newest period, so that one constant there does
    # not take the map of the others (A5); the order stays otherwise, ``Insgesamt`` of a breakdown first.
    newest = len(table.periods) - 1
    measures.sort(key=lambda m: len({cell.value for key, cell in zip(match.keys, table.columns.get((m, newest), ()),
                                                                      strict=False) if key is not None
                                     and cell.has_value}) < 2)
    found: dict[str, Any] = {"boundary_set": match.set_id, "boundary_stand": match.stand, "bounds": _bounds(match, own),
                             "measures_constant": constant}
    document = build_values(table, match, own, measures)
    reason = check_values(document, match.matched, constant)
    if reason == "ok" and found["bounds"] is None:
        reason = "no_extent"
    if reason == "ok":
        path = workdir / VALUES_NAME
        while _write_packed(path, document) > MAX_VALUES_BYTES and len(document["measures"]) > 1:
            document = {**document, "measures": document["measures"][:-1], "values": document["values"][:-1],
                        "truncated": True}
        found["measures"] = len(document["measures"])
        if path.stat().st_size > MAX_VALUES_BYTES:
            reason = "too_large"
        elif _sample_differs(path, table, match, measures, seed):
            reason = "sample_differs"
        if reason != "ok":
            path.unlink(missing_ok=True)
    return reason, found


def _print(data: bytes, country: str, sheet: int) -> str:
    """The layout print of a refused file (A28), or the first line alone where the bytes are no grid it can read."""
    try:
        return layout_print(data, country=country, sheet=sheet)
    except ImportFailed:
        return f"{PRINT_VERSION} {country} {format_of(data)}"


def run_table_import(
    workdir: Path,
    *,
    fetch: Callable[[str, Path, int], tuple[int, str | None]],
    seed: str = "",
) -> dict[str, Any]:
    """Import the table ``job.json`` names (see the module text); writes ``result.json`` (and ``values.json.gz`` for a
    passed check) and returns the result. :class:`ImportFailed` for a fetch or a file the reader cannot read: the shell
    closes the import with that code. ``seed`` draws the sample (the version, so a second run draws the same areas)."""
    job = json.loads((workdir / JOB_NAME).read_text(encoding="utf-8"))
    target = workdir / SOURCE_NAME
    try:
        size, _ = fetch(str(job["source"]), target, int(job["max_bytes"]))
        data = target.read_bytes()
    finally:
        target.unlink(missing_ok=True)
    if not data:
        raise ImportFailed("empty_file")
    started = time.monotonic()
    country = str(job["country"])
    try:
        table = read_table(data, country=country)
    except ImportFailed as failed:
        if failed.code in LAYOUT_CODES:
            # the shell stores it with the code (A28): the file comes in the export of the layouts that fail
            (workdir / PRINT_NAME).write_text(_print(data, country, sheet_of(failed.detail)), encoding="utf-8")
        raise
    fmt = format_of(data)
    sets, areas = read_area_sets(Path(job["sets"])) if job.get("sets") else ([], {})
    match = match_regions(table, sets)
    layout = _print(data, country, table.sheet) if not match.ok and (match.note or "keys_unmatched") in LAYOUT_CODES else None
    del data
    numbers: dict[str, Any] = {
        "format": fmt, "source_bytes": size, "regions": len(table.regions), "measures": len(table.measures),
        "periods": len(table.periods), "repeats": table.repeats, "boundary_set": None, "boundary_stand": None,
        "matched": match.matched, "rows_other_level": match.rows_other_level, "rows_resting": match.rows_resting,
        "bounds": None, "layout_print": layout, **key_shape(table, match),
    }
    if not match.ok:
        result = _result("failed", match.note or "keys_unmatched", **numbers)
    else:
        reason, found = check_matched(table, match, areas, workdir, seed)
        numbers.update(found)
        result = _result("passed" if reason == "ok" else "failed", reason, **numbers)
    result["read_seconds"] = round(time.monotonic() - started, 2)
    (workdir / RESULT_NAME).write_text(json.dumps(result), encoding="utf-8")
    return result
