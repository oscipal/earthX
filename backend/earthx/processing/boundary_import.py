"""The core of a boundary import of the statistics map (A21a, docs/plans/anzeige/a21-statistik-auf-der-karte.md §4).

Runs in the child of the worker (B9): no database, no object store. ``job.json`` in the work directory names one file of
one source and stand (``backend/catalog/boundaries.yaml``) and the sets cut from it, one per level; the caller hands in
how to fetch the file (through ``gateway``, as the vector import does). What it leaves per set, in a folder of its id:

* ``tiles.pmtiles`` — the areas as vector tiles, layer :data:`LAYER`, only the properties ``key`` and ``name``, written
  by ``tippecanoe --detect-shared-borders`` from zoom 0 to :attr:`BoundaryLimits.max_zoom` (§4.3);
* ``keys.json`` — per key its name, its area in km² (EPSG:3035, before any simplification), its extent and a point for a
  label, sorted by key;

and ``result.json`` with the SHA-256 and size of the file and per set the numbers and the outcome of the check of §4.3:
as many areas as the layer of the source holds, every tile decodable, the sum of the areas within
:data:`AREA_TOLERANCE` of the country's area.

**The hash first:** the file is hashed before anything reads it. A hash that differs from the one in Git ends the import
as ``hash_mismatch``; without one in Git (a first run, question F13 of the plan) the hash is only reported.

**Keys** (:func:`earthx.catalog.boundaries.normal_key`): a German key is the ARS with 12 digits (a key of 2, 3, 5 or 9
digits is filled with zeros, plan §3.1); a Swiss one ``CH-<number>``. A raw value of another form ends the set as
``key_invalid``. Parts of one area (an exclave) share key and name and count as one area; two names for one key end the
set as ``key_conflict``.

The tools run as in :mod:`earthx.processing.vector_import`: programs of their own, without network, under the time limit
of the import and a limit of their memory. Every failure is an :class:`ImportFailed` with a short code; nothing here
logs an address, a key or a name.
"""

from __future__ import annotations

import csv
import hashlib
import json
import re
import time
import zipfile
import zlib
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from earthx.catalog.boundaries import IDENTIFIER, KEY_FORMS, BoundarySource, load_boundaries, normal_key
from earthx.catalog.licences import load_licences
from earthx.catalog.sources import read_sources
from earthx.processing.vector_import import (
    ImportFailed,
    Tools,
    _copy_member,
    _member_parts,
    _Runner,
    _zip_entries,
)
from earthx.readers.mvt import MvtError, summarise
from earthx.readers.pmtiles import PMTilesError, PMTilesReader, file_reader, tile_id_to_zxy

__all__ = [
    "AREA_TOLERANCE",
    "JOB_NAME",
    "KEYS_NAME",
    "LAYER",
    "RESULT_NAME",
    "TILES_NAME",
    "BoundaryLimits",
    "registry_job",
    "run_boundary_import",
]

JOB_NAME, RESULT_NAME = "job.json", "result.json"
TILES_NAME, KEYS_NAME = "tiles.pmtiles", "keys.json"
#: The one layer of the tiles; the map joins its values on the property ``key`` (``promoteId``, plan §6.6).
LAYER = "boundaries"
#: The sum of the areas of a set may differ this much from the area of the country (plan §4.3).
AREA_TOLERANCE = 0.01
#: The name of a set and of its folder (``de-district``).
SET_ID = re.compile(r"^[a-z]{2}-[a-z_]{2,32}$")
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_GPKG_MAGIC = b"SQLite format 3\x00"


@dataclass(frozen=True, slots=True)
class BoundaryLimits:
    """Limits of one import; the source files of VG250 and swissBOUNDARIES3D are a few hundred MB [S]."""

    max_source_bytes: int = 2 * 1024**3
    max_unpacked_bytes: int = 6 * 1024**3
    max_zip_members: int = 1000
    max_areas: int = 20_000
    max_zoom: int = 11
    seconds: float = 3600.0
    memory_bytes: int = 4 * 1024**3


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        while chunk := file.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _geopackage(source: Path, workdir: Path, member: str | None, limits: BoundaryLimits) -> Path:
    """The GeoPackage of the file: the file itself, or the one ``.gpkg`` of a ZIP (``member`` names it where there are
    several). Members are read in pieces under the limit; a path outside the folder ends the import."""
    with source.open("rb") as file:
        head = file.read(16)
    if head == _GPKG_MAGIC:
        return source.rename(workdir / "source.gpkg")
    if not head.startswith(b"PK\x03\x04"):
        raise ImportFailed("format_unknown")
    if _zip_entries(source) > limits.max_zip_members:
        raise ImportFailed("zip_too_large")
    target = workdir / "source.gpkg"
    try:
        with zipfile.ZipFile(source) as zipped:
            found = []
            for info in zipped.infolist():
                parts = _member_parts(info.filename)
                if parts is None or not parts[-1].lower().endswith(".gpkg"):
                    continue
                if member is None or parts[-1] == member:
                    found.append(info)
            if not found:
                raise ImportFailed("zip_none")
            if len(found) > 1:
                raise ImportFailed("zip_many")
            _copy_member(zipped, found[0], target, limits.max_unpacked_bytes)
    except (zipfile.BadZipFile, NotImplementedError, EOFError, zipfile.LargeZipFile, zlib.error, RuntimeError):
        raise ImportFailed("zip_invalid") from None
    source.unlink()
    with target.open("rb") as file:
        if file.read(16) != _GPKG_MAGIC:
            raise ImportFailed("format_unknown")
    return target


def _quote(name: str) -> str:
    if not IDENTIFIER.match(name):
        raise ImportFailed("config_invalid")
    return '"' + name + '"'


def _literal(value: object) -> str:
    if isinstance(value, bool) or not isinstance(value, (int, str)):
        raise ImportFailed("config_invalid")
    if isinstance(value, int):
        return str(value)
    if not IDENTIFIER.match(value):
        raise ImportFailed("config_invalid")
    return "'" + value + "'"


def _where(where: Mapping[str, object]) -> str:
    """``WHERE`` of a set: equality per field, all of them; the names and values were checked by the loader and are
    checked again, since they become SQL."""
    if not where:
        return ""
    return " WHERE " + " AND ".join(f"{_quote(field)} = {_literal(value)}" for field, value in sorted(where.items()))


def _key_sql(form: str, field: str) -> str:
    raw = f"CAST({_quote(field)} AS TEXT)"
    if form == "ars":
        return f"substr(trim({raw}) || '000000000000', 1, 12)"
    if form == "bfs":
        return f"'CH-' || CAST(CAST({_quote(field)} AS INTEGER) AS TEXT)"
    raise ImportFailed("config_invalid")


class _SetFailed(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _rows(runner: _Runner, tools: Tools, workdir: Path, source: str, sql: str) -> list[dict[str, str]]:
    """Rows of an SQLite query on a local file, through ``ogr2ogr`` as CSV."""
    out = workdir / ".query.csv"
    runner.run([tools.ogr2ogr, "-f", "CSV", str(out), source, "-dialect", "SQLite", "-sql", sql], cwd=workdir)
    try:
        with out.open(encoding="utf-8", errors="replace", newline="") as file:
            return list(csv.DictReader(file))
    except OSError:
        raise ImportFailed("tool_failed") from None
    finally:
        out.unlink(missing_ok=True)


def _geometry_column(runner: _Runner, tools: Tools, workdir: Path, layer: str) -> str:
    """The name of the geometry column of ``layer`` in the GeoPackage; the set fails as ``layer_missing`` where the
    layer is not there or has no geometry."""
    out = workdir / ".info.json"
    try:
        runner.run([tools.ogrinfo, "-json", "-so", "-ro", "source.gpkg", layer], cwd=workdir, stdout=out)
    except ImportFailed as failed:
        if failed.code in ("time_limit", "memory_limit", "tool_missing"):
            raise
        raise _SetFailed("layer_missing") from None
    try:
        info = json.loads(out.read_text(encoding="utf-8"))
        name = info["layers"][0]["geometryFields"][0]["name"]
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        raise _SetFailed("layer_missing") from None
    finally:
        out.unlink(missing_ok=True)
    if not isinstance(name, str) or not IDENTIFIER.match(name):
        raise _SetFailed("layer_missing")
    return name


def _keys(rows: list[dict[str, str]], form: str) -> list[dict[str, Any]]:
    """One entry per key from the rows of the parts; :class:`_SetFailed` for a raw key of another form or a key with
    two names."""
    areas: dict[str, dict[str, Any]] = {}
    for row in rows:
        key = normal_key(form, row.get("raw") or "")
        if key is None or key != row.get("key"):
            raise _SetFailed("key_invalid")
        name = (row.get("name") or "").strip()
        part = float(row.get("area_m2") or 0.0) / 1e6
        box = [float(row[edge]) for edge in ("w", "s", "e", "n")]
        label = [float(row["lx"]), float(row["ly"])]
        known = areas.get(key)
        if known is None:
            areas[key] = {"key": key, "name": name, "area_km2": part, "bbox": box, "label": label, "_largest": part}
            continue
        if known["name"] != name:
            raise _SetFailed("key_conflict")
        known["area_km2"] += part
        known["bbox"] = [min(known["bbox"][0], box[0]), min(known["bbox"][1], box[1]),
                         max(known["bbox"][2], box[2]), max(known["bbox"][3], box[3])]
        if part > known["_largest"]:
            known["label"], known["_largest"] = label, part
    out = []
    for key in sorted(areas):
        entry = areas[key]
        del entry["_largest"]
        entry["area_km2"] = round(entry["area_km2"], 4)
        entry["bbox"] = [round(value, 6) for value in entry["bbox"]]
        entry["label"] = [round(value, 6) for value in entry["label"]]
        out.append(entry)
    return out


def _check_tiles(path: Path) -> dict[str, Any]:
    """Every tile of the archive decoded (§4.3): only the layer :data:`LAYER` with polygons. The numbers per zoom and the
    largest tile are what the trial run measures (plan §11, A21a PR 2)."""
    reader = PMTilesReader(file_reader(path))
    per_zoom: dict[str, int] = {}
    largest = 0
    for tile_id, offset, length in reader.tiles():
        layers = summarise(reader.read(offset, length))
        if [layer.name for layer in layers] != [LAYER] or not layers[0].geometry_types <= {3} or not layers[0].features:
            raise _SetFailed("invalid_tile")
        zoom = str(tile_id_to_zxy(tile_id)[0])
        per_zoom[zoom] = per_zoom.get(zoom, 0) + 1
        largest = max(largest, length)
    if not per_zoom:
        raise _SetFailed("empty")
    header = reader.header
    return {"tiles": sum(per_zoom.values()), "tiles_per_zoom": per_zoom, "largest_tile_bytes": largest,
            "tiles_bytes": path.stat().st_size, "min_zoom": header.min_zoom, "max_zoom": header.max_zoom}


def _one_set(
    runner: _Runner, tools: Tools, workdir: Path, spec: Mapping[str, Any], geometry: str, area_km2: float,
    limits: BoundaryLimits,
) -> dict[str, Any]:
    """One set cut from the GeoPackage: its folder with tiles and keys, and its result."""
    set_id, form = str(spec["set"]), str(spec["key_form"])
    if not SET_ID.match(set_id) or form not in KEY_FORMS.values():
        raise ImportFailed("config_invalid")
    folder = workdir / set_id
    folder.mkdir()
    layer, key, name = _quote(spec["layer"]), str(spec["key_field"]), _quote(spec["name_field"])
    where = _where(spec.get("where") or {})
    counted = _rows(runner, tools, workdir, "source.gpkg", f"SELECT count(*) AS n FROM {layer}{where}")
    source_parts = int(counted[0]["n"]) if counted else 0
    if source_parts == 0:
        raise _SetFailed("no_features")
    if source_parts > limits.max_areas:
        raise _SetFailed("too_many")
    parts = folder / "parts.fgb"
    runner.run([tools.ogr2ogr, "-f", "FlatGeobuf", str(parts.relative_to(workdir)), "source.gpkg", "-dialect", "SQLite",
                "-sql", f"SELECT {_key_sql(form, key)} AS key, {name} AS name, CAST({_quote(key)} AS TEXT) AS raw, "
                f"{_quote(geometry)} FROM {layer}{where}", "-nln", LAYER, "-t_srs", "EPSG:4326", "-dim", "XY",
                "-nlt", "PROMOTE_TO_MULTI", "-makevalid"], cwd=workdir)
    rows = _rows(runner, tools, workdir, str(parts.relative_to(workdir)),
                 "SELECT key, name, raw, ST_Area(ST_Transform(GEOMETRY, 3035)) AS area_m2, ST_MinX(GEOMETRY) AS w, "
                 "ST_MinY(GEOMETRY) AS s, ST_MaxX(GEOMETRY) AS e, ST_MaxY(GEOMETRY) AS n, "
                 f"ST_X(ST_PointOnSurface(GEOMETRY)) AS lx, ST_Y(ST_PointOnSurface(GEOMETRY)) AS ly FROM {LAYER}")
    if len(rows) != source_parts:
        raise _SetFailed("count_mismatch")
    keys = _keys(rows, form)
    total = sum(entry["area_km2"] for entry in keys)
    (folder / KEYS_NAME).write_text(json.dumps(keys, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    # Only key and name go into the tiles; the raw value of the source stays in the work directory.
    runner.run([tools.tippecanoe, "-q", "--force", "-t", str(workdir), "-o", str(folder / TILES_NAME), "-l", LAYER,
                "-Z0", f"-z{limits.max_zoom}", "--detect-shared-borders", "-y", "key", "-y", "name", str(parts)],
               cwd=workdir)
    parts.unlink()
    try:
        tiles = _check_tiles(folder / TILES_NAME)
    except (PMTilesError, MvtError, OSError, EOFError, ValueError):
        raise _SetFailed("invalid_tile") from None
    if abs(total - area_km2) > AREA_TOLERANCE * area_km2:
        outcome, reason = "failed", "area_mismatch"
    else:
        outcome, reason = "passed", "ok"
    boxes = [entry["bbox"] for entry in keys]
    return {
        "outcome": outcome,
        "check_reason": reason,
        "areas": len(keys),
        "parts": len(rows),
        "area_km2": round(total, 1),
        "west": min(box[0] for box in boxes),
        "south": min(box[1] for box in boxes),
        "east": max(box[2] for box in boxes),
        "north": max(box[3] for box in boxes),
        **tiles,
    }


def registry_job(
    source_id: str, stand: str, sources: Sequence[BoundarySource] | None = None
) -> tuple[dict[str, Any], str]:
    """``job.json`` for one stand of ``boundaries.yaml`` (or of ``sources``) with every level of its source, and the
    host of its file: the trial run of the worker, which reads no table (``earthx.jobs.boundaries --trial``).
    ``KeyError`` for a source or stand the file does not name."""
    if sources is None:
        sources = load_boundaries(load_licences(read_sources()).terms)
    source = next((item for item in sources if item.source_id == source_id), None)
    found = next((item for item in source.stands if item.stand == stand), None) if source else None
    if source is None or found is None:
        raise KeyError("no such source and stand in boundaries.yaml")
    sets = [{"set": source.set_id(level), "layer": level.layer, "key_field": level.key_field,
             "name_field": level.name_field, "key_form": source.key_form, "where": dict(level.where)}
            for level in source.levels]
    areas = {level.area_km2 for level in source.levels}
    if len(areas) != 1:
        raise KeyError("the levels of the source name different areas")
    return {"source": found.url, "sha256": found.sha256, "member": found.member, "area_km2": areas.pop(),
            "sets": sets}, found.host


def run_boundary_import(
    workdir: Path,
    *,
    fetch: Callable[[str, Path, int], int | tuple[int, str | None]],
    beat: Callable[[float], None] = lambda _peak: None,
    limits: BoundaryLimits = BoundaryLimits(),  # noqa: B008 - frozen
    tools: Tools = Tools(),  # noqa: B008 - frozen
) -> dict[str, Any]:
    """Import the file ``job.json`` names and cut its sets; writes the files of the module doc and returns the result.

    ``fetch(url, target, max_bytes)`` puts the file on disk and returns its size, or raises :class:`ImportFailed`.
    A failure of the file (hash, archive, tool) raises :class:`ImportFailed`; a failure of one set is its outcome in
    the result, and the other sets go on.
    """
    job = json.loads((workdir / JOB_NAME).read_text(encoding="utf-8"))
    expected = job.get("sha256")
    if expected is not None and not _SHA256.match(str(expected)):
        raise ImportFailed("config_invalid")
    area_km2 = float(job["area_km2"])
    sets: Sequence[Mapping[str, Any]] = job["sets"]
    runner = _Runner(limits, time.monotonic() + limits.seconds, beat)  # type: ignore[arg-type]

    source = workdir / "source.bin"
    fetched = fetch(str(job["source"]), source, limits.max_source_bytes)
    source_bytes = fetched[0] if isinstance(fetched, tuple) else fetched
    digest = _sha256(source)
    if expected is not None and digest != expected:
        source.unlink(missing_ok=True)
        raise ImportFailed("hash_mismatch")
    _geopackage(source, workdir, job.get("member"), limits)
    beat(0.0)

    results: dict[str, Any] = {}
    for spec in sets:
        try:
            geometry = _geometry_column(runner, tools, workdir, _quote(spec["layer"]).strip('"'))
            results[str(spec["set"])] = _one_set(runner, tools, workdir, spec, geometry, area_km2, limits)
        except _SetFailed as failed:
            results[str(spec["set"])] = {"outcome": "failed", "check_reason": failed.code}
        beat(runner.peak_bytes / 1024**2)
    (workdir / "source.gpkg").unlink(missing_ok=True)
    result = {
        "sha256": digest,
        "pinned": expected is None,
        "source_bytes": source_bytes,
        "sets": results,
        "peak_mb": round(runner.peak_bytes / 1024**2, 1),
    }
    (workdir / RESULT_NAME).write_text(json.dumps(result), encoding="utf-8")
    return result
