"""What the readers of A21b make of one table, as counts and codes for the trials of A21b and A21c (plan §16, §17.2).

:func:`describe` reads the bytes of a table with :func:`~earthx.processing.table_formats.read_table` and matches it to
the built boundary sets (:func:`~earthx.processing.table_keys.match_regions`); for a matched German table with more than
one period it also counts, per period, the matched level's rows with a value whose key the set does not hold
(``missing``): what the stand with the most hits gets wrong for older periods, as far as a key that went shows it
(plan §17.2). :func:`run_trial_file` is the core of the child of the trial ``a21-probe``: it reads ``job.json`` of its
work directory, fetches the table through the ``fetch`` it is given (``gateway`` on the host's turn, in the worker) and
describes it. It reads only files given to it, the job of its work directory and the sets that job names, and writes
none (B9): no database, no object store.

The numbers name no key, no area, no address. The one text is what a PX head says its signs mean (``DATASYMBOL…``,
F28): counted and shown, never applied, on one line, a link replaced by ``[Link]``.
"""

from __future__ import annotations

import json
import re
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from earthx.processing.table_formats import format_of, read_table
from earthx.processing.table_keys import BoundaryKeys, Match, key_level, match_regions, valued_areas
from earthx.processing.table_layout import Table
from earthx.processing.vector_import import ImportFailed

__all__ = ["JOB_NAME", "SOURCE_NAME", "describe", "missing_by_period", "one_line", "read_sets", "run_trial_file"]

JOB_NAME = "job.json"
SOURCE_NAME = "source.bin"
_LINK = re.compile(r"(?:https?|ftp)://\S+|www\.\S+", re.IGNORECASE)


def one_line(text: str) -> str:
    """``text`` printable, on one line, a link replaced by ``[Link]``."""
    return " ".join(_LINK.sub("[Link]", "".join(c if c.isprintable() else " " for c in text)).split())


def missing_by_period(table: Table, match: Match, keys: frozenset[str]) -> list[float]:
    """Per period, oldest first: the share of the rows of the matched level with a value in that period whose key the
    set (``keys``, its 12-digit keys) does not hold; ``[]`` for a table matched by name or not of Germany."""
    if not match.ok or match.by_name or table.country != "DE" or not keys:
        return []
    at_level = [index for index, region in enumerate(table.regions)
                if key_level(region.key, match.repaired) == match.level]
    shares = []
    for period in range(len(table.periods)):
        with_value = [index for index in at_level
                      if any(cells[index].has_value for (_, p), cells in table.columns.items()
                             if p == period and index < len(cells))]
        lacking = sum(1 for index in with_value if match.keys[index] is None)
        shares.append(round(lacking / len(with_value), 4) if with_value else 0.0)
    return shares


def describe(data: bytes, country: str, sets: Sequence[BoundaryKeys] | None) -> dict[str, Any]:
    """What the reader and the match make of one file: counts and codes only. ``sets`` is ``None`` for no match."""
    try:
        table = read_table(data, country=country)
    except ImportFailed as failed:
        return {"bytes": len(data), "format": format_of(data), "outcome": "failed", "code": failed.code}
    except Exception as error:  # a file the reader did not foresee ends this file, not the run; only the type is told
        return {"bytes": len(data), "format": format_of(data), "outcome": "failed",
                "code": f"crashed_{type(error).__name__}"}
    result: dict[str, Any] = {
        "bytes": len(data), "format": format_of(data), "outcome": "read", "layout": table.layout,
        "genesis": table.genesis, "scheme": table.country,
        "key_form": table.key_form, "regions": len(table.regions), "rows_unkeyed": table.rows_unkeyed,
        "duplicates": table.duplicates, "measures": len(table.measures), "periods": len(table.periods),
        "cells": dict(table.counts), "stated": sorted({stated.kind for stated in table.stated}),
        "symbols": [[keyword, one_line(text)] for keyword, text in table.symbols],
    }
    if sets is None:
        return result
    try:
        match = match_regions(table, sets)
    except Exception as error:
        result["match"] = {"note": f"crashed_{type(error).__name__}", "set": None, "stand": None, "wanted": None,
                           "rows": 0, "rows_other_level": 0, "matched": 0, "by_name": False, "repaired": False}
        return result
    result["match"] = {
        "note": match.note, "set": match.set_id, "stand": match.stand,
        "wanted": match.wanted.isoformat() if match.wanted else None, "rows": match.rows_level,
        "rows_other_level": match.rows_other_level, "matched": match.matched, "by_name": match.by_name,
        "repaired": match.repaired,
    }
    if match.ok:
        valued = valued_areas(table, match)
        result["match"]["valued_min"] = min(valued.values(), default=0)
        result["match"]["valued_max"] = max(valued.values(), default=0)
        if len(table.periods) > 1:
            own = next((s for s in sets if s.set_id == match.set_id and s.stand == match.stand), None)
            result["match"]["missing"] = missing_by_period(table, match, frozenset(own.keys) if own else frozenset())
    return result


def read_sets(path: Path) -> list[BoundaryKeys]:
    """The boundary sets the trial wrote for its children: ``[{set_id, stand, keys: {key: name}}]``."""
    document = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(document, list):
        raise ValueError("the sets are no list")
    sets = []
    for item in document:
        set_id, stand, keys = item.get("set_id"), item.get("stand"), item.get("keys")
        if not (isinstance(set_id, str) and re.fullmatch(r"[a-z]{2}-[a-z_]{2,32}", set_id) and isinstance(stand, str)
                and isinstance(keys, dict)):
            raise ValueError("a set lacks its id, stand or keys")
        sets.append(BoundaryKeys(set_id, set_id[:2].upper(), set_id[3:], stand, {str(k): str(v) for k, v in keys.items()}))
    return sets


def run_trial_file(workdir: Path, *, fetch: Callable[[str, Path, int], tuple[int, str | None]]) -> dict[str, Any]:
    """The table ``job.json`` names (``source``, ``country``, ``max_bytes``, ``sets``: the path of the sets file),
    fetched into the work directory, described and deleted again; :class:`ImportFailed` where the fetch fails. Adds the
    media type the source named (the type only) and the seconds of the reading and matching alone (``read_seconds``),
    without the wait for the host's turn and the download."""
    job = json.loads((workdir / JOB_NAME).read_text(encoding="utf-8"))
    target = workdir / SOURCE_NAME
    try:
        _, media = fetch(job["source"], target, int(job["max_bytes"]))
        data = target.read_bytes()
    finally:
        target.unlink(missing_ok=True)
    sets = read_sets(Path(job["sets"])) if job.get("sets") else None
    started = time.monotonic()
    result = describe(data, job["country"], sets)
    result["read_seconds"] = round(time.monotonic() - started, 2)
    result["media"] = (media or "").split(";", 1)[0].strip().lower()[:80] or None
    return result
