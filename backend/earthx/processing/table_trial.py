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
from collections import Counter
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from earthx.processing.table_formats import format_of, read_table
from earthx.processing.table_keys import (
    BoundaryKeys,
    Match,
    key_index,
    key_level,
    key_lookup,
    match_regions,
    normal_name,
    valued_areas,
)
from earthx.processing.table_layout import Table
from earthx.processing.table_px import px_symbols
from earthx.processing.vector_import import ImportFailed

__all__ = ["JOB_NAME", "SOURCE_NAME", "TABLE_CRAWL_DELAY_S", "describe", "describe_head", "looks", "misses",
           "missing_by_period", "one_line", "read_sets", "run_trial_file"]

JOB_NAME = "job.json"
SOURCE_NAME = "source.bin"
#: The longest Crawl-delay a table waits for: the bound of the gateway, past which a host rests. A table is read once,
#: so a longer pace than the 1 s of a map layer costs time and nothing else; the gateway spaces each request by it.
TABLE_CRAWL_DELAY_S = 30.0
#: Words beside an area name that the official name does not carry (``Landkreis``, ``Kreis``, ``Stadt`` …).
_AFFIXES = frozenset({"landkreis", "kreis", "lk", "sk", "stadtkreis", "kreisfreie", "stadt", "region", "regionalverband",
                      "bezirk", "verbandsgemeinde", "samtgemeinde", "amt", "vg", "sg", "gemeinde", "markt",
                      "landeshauptstadt", "hansestadt", "universitatsstadt", "grosse", "kreisstadt"})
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


def looks(data: bytes) -> str:
    """What the first bytes of a file look like, for a file the reader refused: ``empty``, ``html``, ``xml``, ``json``,
    ``zip``, ``pdf``, ``text`` or ``binary``. Nothing of the content itself."""
    head = data[:1024].lstrip(b"\xef\xbb\xbf \t\r\n")
    low = head[:256].lower()
    if not head:
        return "empty"
    if low.startswith(b"<!doctype html") or b"<html" in low:
        return "html"
    if head.startswith(b"<"):
        return "xml"
    if head[:1] in (b"{", b"["):
        return "json"
    if head.startswith(b"PK"):
        return "zip"
    if head.startswith(b"%PDF"):
        return "pdf"
    return "text" if all(byte >= 32 or byte in (9, 10, 13) for byte in head) else "binary"


def _failed(data: bytes, code: str) -> dict[str, Any]:
    return {"bytes": len(data), "format": format_of(data) if data else "-", "outcome": "failed", "code": code,
            "looks": looks(data)}


def _variants(name: str) -> dict[str, str]:
    """The forms of a normalised name by class: without the words beside the name (``suffix``), with ``ae``, ``oe`` and
    ``ue`` as one vowel as the official names lose their umlauts (``umlaut``)."""
    words = name.split()
    bare = " ".join(word for word in words if word not in _AFFIXES) or name
    return {"suffix": bare, "umlaut": _vowels(name)}


def _vowels(name: str) -> str:
    return name.replace("ae", "a").replace("oe", "o").replace("ue", "u")


def misses(table: Table, sets: Sequence[BoundaryKeys], level: str | None) -> dict[str, Any]:
    """Per row of the table, why it would or would not find its area in the built sets of its country, counted by
    class: ``hit``, ``level_mismatch`` (an area of another level than the title names), ``level_unbuilt`` (a level
    without a built set), ``level_resting`` (Regierungsbezirk, Gemeindeverband: A21f), ``key_length`` (no key length),
    ``not_in_set`` (a key of the level that the set lacks), and for names ``suffix``, ``umlaut``, ``ambiguous``,
    ``absent``. ``level`` is the level of the title. Counts only: no key, no name."""
    own = [boundary for boundary in sets if boundary.country == table.country and boundary.keys]
    classes: Counter[str] = Counter()
    if not own:
        classes["no_boundaries"] = len(table.regions)
    elif table.key_form != "none" and table.country == "DE":
        indexes: dict[str, set[str]] = {}
        for boundary in own:
            indexes.setdefault(boundary.level, set()).update(key_index(boundary))
        for region in table.regions:
            found = key_lookup(region.key, table.key_form == "repairable")
            if found is None:
                classes["level_resting" if len(region.key) in (3, 9) else "key_length"] += 1
            elif found[0] is None:
                classes["level_resting"] += 1
            elif level is not None and found[0] != level:
                classes["level_mismatch"] += 1
            elif found[0] not in indexes:
                classes["level_unbuilt"] += 1
            else:
                classes["hit" if found[1] in indexes[found[0]] else "not_in_set"] += 1
    else:
        classes.update(_name_classes(table, own, level))
    rows = sum(classes.values())
    hits = classes.pop("hit", 0)
    return {"title_level": level, "rows": rows, "hit": hits, "top": [[name, n] for name, n in classes.most_common(3)]}


def _name_classes(table: Table, own: Sequence[BoundaryKeys], level: str | None) -> Counter[str]:
    names: dict[str, dict[str, set[str]]] = {}
    for boundary in own:
        for key, name in boundary.keys.items():
            normal = normal_name(name)
            forms = {"plain": normal, **_variants(normal)}
            for kind, form in forms.items():
                names.setdefault(boundary.level, {}).setdefault(f"{kind}:{form}", set()).add(key)
    wanted = [level] if level in names else list(names)
    classes: Counter[str] = Counter()
    for region in table.regions:
        name = normal_name(region.name or "")
        if not name:
            classes["no_name"] += 1
            continue
        found = [names[lv].get(f"plain:{name}", set()) for lv in wanted]
        hits = set().union(*found)
        if len(hits) == 1:
            classes["hit"] += 1
        elif hits:
            classes["ambiguous"] += 1
        elif any(names[lv].get(f"suffix:{_variants(name)['suffix']}") for lv in wanted):
            classes["suffix"] += 1
        elif any(names[lv].get(f"umlaut:{_vowels(name)}") for lv in wanted):
            classes["umlaut"] += 1
        elif any(names[lv].get(f"plain:{name}") for lv in names if lv not in wanted):
            classes["level_mismatch"] += 1
        else:
            classes["absent"] += 1
    return classes


def describe_head(data: bytes) -> dict[str, Any]:
    """Only the head of a PX file (the trial's stratum of the BFS, F31): the meanings of its signs, no table, no match."""
    if not data:
        return _failed(data, "empty_file")
    try:
        symbols = px_symbols(data)
    except ImportFailed as failed:
        return _failed(data, failed.code)
    except Exception as error:  # only the type is told
        return _failed(data, f"crashed_{type(error).__name__}")
    return {"bytes": len(data), "format": "px", "outcome": "head",
            "symbols": [[keyword, one_line(text)] for keyword, text in symbols]}


def describe(data: bytes, country: str, sets: Sequence[BoundaryKeys] | None, level: str | None = None) -> dict[str, Any]:
    """What the reader and the match make of one file: counts and codes only. ``sets`` is ``None`` for no match;
    ``level`` is the level the title names (``None`` where it names none)."""
    if not data:
        return _failed(data, "empty_file")
    try:
        table = read_table(data, country=country)
    except ImportFailed as failed:
        return _failed(data, failed.code)
    except Exception as error:  # a file the reader did not foresee ends this file, not the run; only the type is told
        return _failed(data, f"crashed_{type(error).__name__}")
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
    try:
        result["misses"] = misses(table, sets, level)
    except Exception as error:  # the count must not end the file
        result["misses"] = {"title_level": level, "error": f"crashed_{type(error).__name__}"}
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
    """The table ``job.json`` names (``source``, ``country``, ``max_bytes``, ``sets``: the path of the sets file;
    ``level``: the level of the title; ``mode`` ``head``: only the head of a PX file),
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
    if job.get("mode") == "head":
        result = describe_head(data)
    else:
        result = describe(data, job["country"], sets, job.get("level"))
    result["read_seconds"] = round(time.monotonic() - started, 2)
    result["media"] = (media or "").split(";", 1)[0].strip().lower()[:80] or None
    return result
