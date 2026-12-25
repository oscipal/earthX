"""The core of a boundary import of the statistics map (A21a, docs/plans/anzeige/a21-statistik-auf-der-karte.md §4).

Runs in the child of the worker (B9): no database, no object store. ``job.json`` in the work directory names one file of
one source and stand (``backend/catalog/boundaries.yaml``) and the sets cut from it, one per level with the area its
areas must reach; all of it is checked before the file is fetched (``config_invalid``). The caller hands in how to fetch
the file (through ``gateway``, as the vector import does). What it leaves per set, in a folder of its id:

* ``tiles.pmtiles`` — the areas as vector tiles, layer :data:`LAYER`, only the properties ``key`` and ``name``, written
  by ``tippecanoe --detect-shared-borders`` from zoom 0 to :attr:`BoundaryLimits.max_zoom` (§4.3);
* ``keys.json`` — per key its name, its area in km² (EPSG:3035, before any simplification), its extent and a point for a
  label, sorted by key;

and ``result.json`` with the SHA-256 and size of the file, the memory peak of the tools (``peak_mb``, per set and the
largest of them for the import) and per set the numbers and the outcome of the check of §4.3:
as many areas as the layer of the source holds, every tile decodable, the sum of the areas within
:data:`AREA_TOLERANCE` of the country's area. A layer without a field the set names fails as ``field_missing`` (with
the names of the fields it has), a part without a usable geometry as ``geometry_invalid``. Known limit: the count and the
areas are taken from the parts before ``tippecanoe``; that every key is in the tiles is not checked (plan §15.1).

**No overlapping areas** (A21f plan §3.1, B6): before ``tippecanoe`` the sum of the areas of a set is compared with the
area of their union; more than :data:`OVERLAP_TOLERANCE` apart, the set fails as ``overlapping_areas``. Every set, of
every country, is checked; the result names both areas and the deviation.

**Selection** (``select`` of a set, A21f plan §3.1): ranges of keys left out (``omit``) or required (``expect``), a range
merged into one area (``merge``) or the areas united by the first digits of their key (``dissolve``), each by union of
the parts before any simplification. A range that does not hit the number of areas it names, or a prefix without a name,
fails the set as ``selection_mismatch``.

**Formats:** a GeoPackage, a ZIP with one, or a GeoJSON (the WFS of Statistik Austria); a GeoJSON has one layer, which
gets the name of the layer of the first set. An exception report of a web service ends the import as
``service_error``.

**The hash first:** the file is hashed before any tool reads it. A hash that differs from the one in Git ends the import
as ``hash_mismatch``; without one in Git (a first run, question F13 of the plan) the hash is only reported. A GeoJSON is
hashed by its content (:func:`content_sha256`, A21f F17 = 1): a web service writes each answer anew, with a time stamp,
and its file would never hash the same twice.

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
import math
import re
import time
import zipfile
import zlib
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from earthx.catalog.boundaries import (
    AREA_NAME,
    IDENTIFIER,
    KEY_FORMS,
    MEMBER,
    BoundarySource,
    is_normal_key,
    normal_key,
)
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
    "OVERLAP_TOLERANCE",
    "RESULT_NAME",
    "TILES_NAME",
    "BoundaryLimits",
    "content_sha256",
    "registry_job",
    "run_boundary_import",
]

JOB_NAME, RESULT_NAME = "job.json", "result.json"
TILES_NAME, KEYS_NAME = "tiles.pmtiles", "keys.json"
#: The one layer of the tiles; the map joins its values on the property ``key`` (``promoteId``, plan §6.6).
LAYER = "boundaries"
#: The sum of the areas of a set may differ this much from the area of the country (plan §4.3).
AREA_TOLERANCE = 0.01
#: The sum of the areas of a set may exceed the area of their union this much (A21f plan §3.1, B6).
OVERLAP_TOLERANCE = 0.001
#: The name of a set and of its folder (``de-district``).
SET_ID = re.compile(r"^[a-z]{2}-[a-z_]{2,32}$")
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_JOB_KEYS = frozenset({"source", "sha256", "member", "sets"})
_SET_KEYS = frozenset({"set", "key_form", "layer", "key_field", "name_field", "where", "area_km2"})
_SELECTION_KEYS = frozenset({"omit", "expect", "merge", "dissolve"})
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


_JSON_SPACE = re.compile(r"[ \t\n\r]*")
_CONTENT_HASH = b"earthx geojson content 1\n"


def _is_json(head: bytes) -> bool:
    return head.removeprefix(b"\xef\xbb\xbf").lstrip().startswith(b"{")


def _as_float(value: Any) -> Any:
    """Coordinates as floats at every depth, so that ``7`` and ``7.0`` are the same point."""
    if isinstance(value, list):
        return [_as_float(item) for item in value]
    return float(value) if type(value) is int else value


def _canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode()


def _feature_digest(feature: Any) -> bytes:
    if not isinstance(feature, dict) or not isinstance(feature.get("geometry"), dict):
        raise ValueError("feature")
    geometry = dict(feature["geometry"])
    geometry.pop("bbox", None)
    if "coordinates" in geometry:
        geometry["coordinates"] = _as_float(geometry["coordinates"])
    return hashlib.sha256(_canonical({"geometry": geometry, "properties": feature.get("properties")})).digest()


def _expect(text: str, pos: int, char: str) -> int:
    if text[pos] != char:
        raise ValueError(char)
    return _JSON_SPACE.match(text, pos + 1).end()  # type: ignore[union-attr]


def content_sha256(path: Path) -> str:
    """The hash of a GeoJSON by its content: geometry and properties of every feature, each as canonical JSON (keys
    sorted, coordinates as floats, no ``bbox``), the hashes of the features sorted, and the ``crs`` of the collection.
    Everything else is left out: the members a web service writes anew with each answer (``timeStamp``,
    ``numberMatched``, ``totalFeatures``, links), the ``id`` of a feature and the order of the features. The features are
    read one by one, so that the memory stays near the size of the file. Not a GeoJSON collection: ``format_unknown``."""
    decoder = json.JSONDecoder()
    digests: list[bytes] = []
    crs: Any = None
    try:
        text = path.read_text(encoding="utf-8-sig")
        pos = _expect(text, _JSON_SPACE.match(text, 0).end(), "{")  # type: ignore[union-attr]
        found = False
        while text[pos] != "}":
            key, pos = decoder.raw_decode(text, pos)
            if not isinstance(key, str):
                raise ValueError("key")
            pos = _expect(text, _JSON_SPACE.match(text, pos).end(), ":")  # type: ignore[union-attr]
            if key == "features":
                if found:
                    raise ValueError("features")
                found = True
                pos = _expect(text, pos, "[")
                while text[pos] != "]":
                    feature, pos = decoder.raw_decode(text, pos)
                    digests.append(_feature_digest(feature))
                    pos = _JSON_SPACE.match(text, pos).end()  # type: ignore[union-attr]
                    if text[pos] == ",":
                        pos = _expect(text, pos, ",")
                        if text[pos] == "]":
                            raise ValueError("]")
                    elif text[pos] != "]":
                        raise ValueError(",")
                pos = _expect(text, pos, "]")
            else:
                value, pos = decoder.raw_decode(text, pos)
                if key == "crs":
                    crs = value
            pos = _JSON_SPACE.match(text, pos).end()  # type: ignore[union-attr]
            if text[pos] == ",":
                pos = _expect(text, pos, ",")
                if text[pos] == "}":
                    raise ValueError("}")
            elif text[pos] != "}":
                raise ValueError(",")
        if not found or _JSON_SPACE.match(text, pos + 1).end() != len(text):  # type: ignore[union-attr]
            raise ValueError("end")
        digest = hashlib.sha256(_CONTENT_HASH + _canonical(crs) + b"\n")
    except (ValueError, IndexError, UnicodeDecodeError, RecursionError):
        raise ImportFailed("format_unknown") from None
    for one in sorted(digests):
        digest.update(one)
    return digest.hexdigest()


def _from_geojson(source: Path, workdir: Path, layer: str, runner: _Runner, tools: Tools) -> Path:
    """The GeoJSON as a GeoPackage with the one layer ``layer``; a JSON the tool cannot read is ``format_unknown``."""
    text = source.rename(workdir / "source.geojson")
    try:
        runner.run([tools.ogr2ogr, "-f", "GPKG", "source.gpkg", "source.geojson", "-nln", layer], cwd=workdir,
                   step="convert")
    except ImportFailed as failed:
        if failed.code not in ("tool_failed", "format_error"):
            raise
        raise ImportFailed("format_unknown") from None
    finally:
        text.unlink(missing_ok=True)
    return workdir / "source.gpkg"


def _geopackage(source: Path, workdir: Path, member: str | None, limits: BoundaryLimits,
                convert: Callable[[Path], Path] | None = None) -> Path:
    """The GeoPackage of the file: the file itself, the one ``.gpkg`` of a ZIP (``member`` names it where there are
    several), or a GeoJSON converted by ``convert``. Members are read in pieces under the limit; a path outside the
    folder ends the import."""
    with source.open("rb") as file:
        head = file.read(1024)
    if head[:16] == _GPKG_MAGIC:
        return source.rename(workdir / "source.gpkg")
    if b"ExceptionReport" in head:
        raise ImportFailed("service_error")
    if convert is not None and _is_json(head):
        return convert(source)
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
    if not isinstance(name, str) or not IDENTIFIER.match(name):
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
    if form == "gkz":
        return f"'AT-' || CAST(CAST({_quote(field)} AS INTEGER) AS TEXT)"
    raise ImportFailed("config_invalid")


class _SetFailed(Exception):
    """A set that fails; ``numbers`` go into its result (the areas of the overlap check, the fields of the layer)."""

    def __init__(self, code: str, numbers: Mapping[str, Any] | None = None) -> None:
        super().__init__(code)
        self.code = code
        self.numbers = dict(numbers or {})


def _rows(runner: _Runner, tools: Tools, workdir: Path, source: str, sql: str) -> list[dict[str, str]]:
    """Rows of an SQLite query on a local file, through ``ogr2ogr`` as CSV."""
    out = workdir / ".query.csv"
    runner.run([tools.ogr2ogr, "-f", "CSV", str(out), source, "-dialect", "SQLite", "-sql", sql], cwd=workdir,
               step="query")
    try:
        with out.open(encoding="utf-8", errors="replace", newline="") as file:
            return list(csv.DictReader(file))
    except OSError:
        raise ImportFailed("tool_failed") from None
    finally:
        out.unlink(missing_ok=True)


def _layer_fields(runner: _Runner, tools: Tools, workdir: Path, layer: str) -> tuple[str, frozenset[str]]:
    """The name of the geometry column of ``layer`` in the GeoPackage and the names of its fields, folded as SQLite
    folds them; the set fails as ``layer_missing`` where the layer is not there or has no geometry."""
    out = workdir / ".info.json"
    try:
        runner.run([tools.ogrinfo, "-json", "-so", "-ro", "source.gpkg", layer], cwd=workdir, step="info",
                   stdout=out)
    except ImportFailed as failed:
        if failed.code in ("time_limit", "memory_limit", "tool_missing"):
            raise
        raise _SetFailed("layer_missing") from None
    try:
        info = json.loads(out.read_text(encoding="utf-8"))
        name = info["layers"][0]["geometryFields"][0]["name"]
        layer_info = info["layers"][0]
        # The FID column is no field of ogrinfo's list, but a set may name it.
        names = [field["name"] for field in layer_info.get("fields") or []] + [layer_info.get("fidColumnName") or ""]
        fields = frozenset(str(name).casefold() for name in names if name)
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        raise _SetFailed("layer_missing") from None
    finally:
        out.unlink(missing_ok=True)
    if not isinstance(name, str) or not IDENTIFIER.match(name):
        raise _SetFailed("layer_missing")
    return name, fields


def _range_sql(spec: Mapping[str, Any]) -> str:
    """The keys of a range, compared as texts of the same length (``AT-901`` to ``AT-923``, never ``AT-90101``); the
    keys were checked by :func:`_checked_job`."""
    first, last = spec["first"], spec["last"]
    return f"(length(key) = {len(first)} AND key BETWEEN '{first}' AND '{last}')"


def _hits(runner: _Runner, tools: Tools, workdir: Path, base: str, condition: str) -> int:
    rows = _rows(runner, tools, workdir, base, f"SELECT count(DISTINCT key) AS n FROM {LAYER} WHERE {condition}")
    return int(rows[0]["n"] or 0) if rows else 0


def _derive(runner: _Runner, tools: Tools, workdir: Path, base: Path, parts: Path, selection: Mapping[str, Any],
            ) -> float:
    """``parts`` from the parts of the layer in ``base`` by the selection of the set; the sum of the areas of the parts
    it takes before any union (km²), for the overlap check. Every range must hit the areas it names."""
    source = str(base.relative_to(workdir))
    omit = selection.get("omit") or []
    for spec in (*omit, *(selection.get("expect") or [])):
        if _hits(runner, tools, workdir, source, _range_sql(spec)) != spec["count"]:
            raise _SetFailed("selection_mismatch")
    kept = f"NOT ({' OR '.join(_range_sql(spec) for spec in omit)})" if omit else "1"
    merge, dissolve = selection.get("merge"), selection.get("dissolve")
    if merge and _hits(runner, tools, workdir, source, f"{kept} AND {_range_sql(merge)}") != merge["count"]:
        raise _SetFailed("selection_mismatch")
    if dissolve:
        size = len(next(iter(dissolve["names"])))
        prefixes = _rows(runner, tools, workdir, source, f"SELECT DISTINCT substr(key, 1, {size}) AS p FROM {LAYER} "
                         f"WHERE {kept}")
        if {row["p"] for row in prefixes} != set(dissolve["names"]):
            raise _SetFailed("selection_mismatch")
        names = " ".join(f"WHEN '{key}' THEN '{name}'" for key, name in dissolve["names"].items())
        sql = (f"SELECT substr(key, 1, {size}) AS key, CASE substr(key, 1, {size}) {names} END AS name, "
               f"substr(key, 4, {dissolve['digits']}) AS raw, ST_Union(GEOMETRY) AS geometry FROM {LAYER} "
               f"WHERE {kept} GROUP BY 1")
    elif merge:
        inside = _range_sql(merge)
        sql = (f"SELECT key, name, raw, GEOMETRY AS geometry FROM {LAYER} WHERE {kept} AND NOT {inside} UNION ALL "
               f"SELECT '{merge['key']}' AS key, '{merge['name']}' AS name, '{merge['key'][3:]}' AS raw, "
               f"ST_Union(GEOMETRY) AS geometry FROM {LAYER} WHERE {kept} AND {inside}")
    else:
        sql = f"SELECT key, name, raw, GEOMETRY AS geometry FROM {LAYER} WHERE {kept}"
    taken = _rows(runner, tools, workdir, source, "SELECT sum(ST_Area(ST_Transform(GEOMETRY, 3035))) AS area_m2, "
                  f"count(*) - count(ST_Area(ST_Transform(GEOMETRY, 3035))) AS broken FROM {LAYER} WHERE {kept}")
    if not taken or int(taken[0]["broken"] or 0):
        # An area without a measurable geometry would lower the sum and read as an overlap.
        raise _SetFailed("geometry_invalid")
    runner.run([tools.ogr2ogr, "-f", "FlatGeobuf", str(parts.relative_to(workdir)), source, "-dialect", "SQLite",
                "-sql", sql, "-nln", LAYER, "-nlt", "MULTIPOLYGON"], cwd=workdir, step="convert")
    return _number(taken[0]["area_m2"] if taken else None) / 1e6


def _overlap(runner: _Runner, tools: Tools, workdir: Path, parts: str, total_km2: float) -> dict[str, float]:
    """The sum of the areas against the area of their union (B6); :class:`_SetFailed` ``overlapping_areas`` beyond
    :data:`OVERLAP_TOLERANCE`, with both numbers."""
    rows = _rows(runner, tools, workdir, parts,
                 f"SELECT ST_Area(ST_Transform(ST_Union(GEOMETRY), 3035)) AS area_m2 FROM {LAYER}")
    union = _number(rows[0]["area_m2"] if rows else None) / 1e6
    if union <= 0:
        raise _SetFailed("geometry_invalid")
    deviation = (total_km2 - union) / union
    numbers = {"union_km2": round(union, 1), "overlap_pct": round(100 * deviation, 4)}
    if abs(deviation) > OVERLAP_TOLERANCE:
        raise _SetFailed("overlapping_areas", {"area_km2": round(total_km2, 1), **numbers})
    return numbers


def _number(value: object) -> float:
    """A coordinate or an area of the query; an empty or broken geometry gives none, and the set fails."""
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        raise _SetFailed("geometry_invalid") from None
    if not math.isfinite(number):
        raise _SetFailed("geometry_invalid")
    return number


def _keys(rows: list[dict[str, str]], form: str) -> list[dict[str, Any]]:
    """One entry per key from the rows of the parts; :class:`_SetFailed` for a raw key of another form or a key with
    two names."""
    areas: dict[str, dict[str, Any]] = {}
    for row in rows:
        key = normal_key(form, row.get("raw") or "")
        if key is None or key != row.get("key"):
            raise _SetFailed("key_invalid")
        name = (row.get("name") or "").strip()
        part = _number(row.get("area_m2")) / 1e6
        box = [_number(row.get(edge)) for edge in ("w", "s", "e", "n")]
        label = [_number(row.get("lx")), _number(row.get("ly"))]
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
    for first, run, offset, length in reader.tiles():
        layers = summarise(reader.read(offset, length))
        if [layer.name for layer in layers] != [LAYER] or not layers[0].geometry_types <= {3} or not layers[0].features:
            raise _SetFailed("invalid_tile")
        for tile_id in range(first, first + run):
            zoom = str(tile_id_to_zxy(tile_id)[0])
            per_zoom[zoom] = per_zoom.get(zoom, 0) + 1
        largest = max(largest, length)
    if not per_zoom:
        raise _SetFailed("empty")
    header = reader.header
    return {"tiles": sum(per_zoom.values()), "tiles_per_zoom": per_zoom, "largest_tile_bytes": largest,
            "tiles_bytes": path.stat().st_size, "min_zoom": header.min_zoom, "max_zoom": header.max_zoom}


def _one_set(runner: _Runner, tools: Tools, workdir: Path, spec: Mapping[str, Any], limits: BoundaryLimits,
             ) -> dict[str, Any]:
    """One set cut from the GeoPackage: its folder with tiles and keys, and its result."""
    set_id, form, area_km2 = str(spec["set"]), str(spec["key_form"]), float(spec["area_km2"])
    geometry, fields = _layer_fields(runner, tools, workdir, spec["layer"])
    if not {spec["key_field"].casefold(), spec["name_field"].casefold(), *(f.casefold() for f in spec["where"])} <= fields:
        # The names of the fields of the layer, so that a wrong name in boundaries.yaml shows in one run.
        raise _SetFailed("field_missing", {"fields": sorted(name for name in fields if IDENTIFIER.match(name))[:30]})
    folder = workdir / set_id
    folder.mkdir()
    layer, key, name = _quote(spec["layer"]), str(spec["key_field"]), _quote(spec["name_field"])
    where = _where(spec["where"])
    column = _quote(geometry)
    counted = _rows(runner, tools, workdir, "source.gpkg",
                    f"SELECT count(*) AS n, sum(CASE WHEN {column} IS NULL OR ST_IsEmpty({column}) THEN 1 ELSE 0 END) "
                    f"AS empty FROM {layer}{where}")
    source_parts = int(counted[0]["n"] or 0) if counted else 0
    if source_parts == 0:
        raise _SetFailed("no_features")
    if int(counted[0]["empty"] or 0):
        raise _SetFailed("geometry_invalid")
    if source_parts > limits.max_areas:
        raise _SetFailed("too_many")
    selection = spec.get("select") or {}
    parts = folder / "parts.fgb"
    base = folder / "base.fgb" if selection else parts
    runner.run([tools.ogr2ogr, "-f", "FlatGeobuf", str(base.relative_to(workdir)), "source.gpkg", "-dialect", "SQLite",
                "-sql", f"SELECT {_key_sql(form, key)} AS key, {name} AS name, CAST({_quote(key)} AS TEXT) AS raw, "
                f"{column} FROM {layer}{where}", "-nln", LAYER, "-t_srs", "EPSG:4326", "-dim", "XY",
                "-nlt", "PROMOTE_TO_MULTI", "-makevalid"], cwd=workdir, step="convert")
    taken_km2 = None
    if selection:
        counted = _rows(runner, tools, workdir, str(base.relative_to(workdir)), f"SELECT count(*) AS n FROM {LAYER}")
        if not counted or int(counted[0]["n"] or 0) != source_parts:
            raise _SetFailed("count_mismatch")
        try:
            # A raw key of another form ends the set before a range compares it.
            _keys(_rows(runner, tools, workdir, str(base.relative_to(workdir)),
                        f"SELECT key, name, raw, 0 AS area_m2, 0 AS w, 0 AS s, 0 AS e, 0 AS n, 0 AS lx, 0 AS ly "
                        f"FROM {LAYER}"), form)
            taken_km2 = _derive(runner, tools, workdir, base, parts, selection)
        finally:
            base.unlink(missing_ok=True)
    rows = _rows(runner, tools, workdir, str(parts.relative_to(workdir)),
                 "SELECT key, name, raw, ST_Area(ST_Transform(GEOMETRY, 3035)) AS area_m2, ST_MinX(GEOMETRY) AS w, "
                 "ST_MinY(GEOMETRY) AS s, ST_MaxX(GEOMETRY) AS e, ST_MaxY(GEOMETRY) AS n, "
                 f"ST_X(ST_PointOnSurface(GEOMETRY)) AS lx, ST_Y(ST_PointOnSurface(GEOMETRY)) AS ly FROM {LAYER}")
    if not selection and len(rows) != source_parts:
        raise _SetFailed("count_mismatch")
    if not rows:
        raise _SetFailed("no_features")
    keys = _keys(rows, form)
    total = sum(entry["area_km2"] for entry in keys)
    overlap = _overlap(runner, tools, workdir, str(parts.relative_to(workdir)),
                       total if taken_km2 is None else taken_km2)
    (folder / KEYS_NAME).write_text(json.dumps(keys, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    # Only key and name go into the tiles; the raw value of the source stays in the work directory.
    runner.run([tools.tippecanoe, "-q", "--force", "-t", str(workdir), "-o", str(folder / TILES_NAME), "-l", LAYER,
                "-Z0", f"-z{limits.max_zoom}", "--detect-shared-borders", "-y", "key", "-y", "name", str(parts)],
               cwd=workdir, step="tiles")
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
        **overlap,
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
        # Only the trial reads the files of the registry; a build takes its sets from the table.
        from earthx.catalog.boundaries import load_boundaries
        from earthx.catalog.licences import load_licences
        from earthx.catalog.sources import read_sources

        sources = load_boundaries(load_licences(read_sources()).terms)
    source = next((item for item in sources if item.source_id == source_id), None)
    found = next((item for item in source.stands if item.stand == stand), None) if source else None
    if source is None or found is None:
        raise KeyError("no such source and stand in boundaries.yaml")
    sets = [{"set": source.set_id(level), "layer": level.layer, "key_field": level.key_field,
             "name_field": level.name_field, "key_form": source.key_form, "where": dict(level.where),
             "area_km2": level.area_km2, **({"select": dict(level.selection)} if level.selection else {})}
            for level in source.levels]
    return {"source": found.url, "sha256": found.sha256, "member": found.member, "sets": sets}, found.host


def _checked_job(path: Path) -> dict[str, Any]:
    """``job.json``, all of it checked before anything is fetched: what becomes SQL, a path or the check of a set has
    the form the loader gave it (:mod:`earthx.catalog.boundaries`); anything else is ``config_invalid``."""
    try:
        job = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise ImportFailed("config_invalid") from None
    if not isinstance(job, dict) or set(job) != _JOB_KEYS:
        raise ImportFailed("config_invalid")
    source, expected, member, sets = job["source"], job["sha256"], job["member"], job["sets"]
    if not isinstance(source, str) or not source.startswith("https://"):
        raise ImportFailed("config_invalid")
    if expected is not None and (not isinstance(expected, str) or not _SHA256.match(expected)):
        raise ImportFailed("config_invalid")
    if member is not None and (not isinstance(member, str) or not MEMBER.match(member)):
        raise ImportFailed("config_invalid")
    if not isinstance(sets, list) or not sets:
        raise ImportFailed("config_invalid")
    seen: set[str] = set()
    for spec in sets:
        if not isinstance(spec, dict) or not _SET_KEYS <= set(spec) <= _SET_KEYS | {"select"}:
            raise ImportFailed("config_invalid")
        set_id, area = spec["set"], spec["area_km2"]
        if not isinstance(set_id, str) or not SET_ID.match(set_id) or set_id in seen:
            raise ImportFailed("config_invalid")
        seen.add(set_id)
        if spec["key_form"] not in KEY_FORMS.values() or not isinstance(spec["where"], dict):
            raise ImportFailed("config_invalid")
        for name in ("layer", "key_field", "name_field"):
            _quote(spec[name])
        _where(spec["where"])
        if isinstance(area, bool) or not isinstance(area, (int, float)) or not math.isfinite(area) or area <= 0:
            raise ImportFailed("config_invalid")
        if "select" in spec:
            _checked_selection(spec["select"], spec["key_form"])
    return job


def _checked_range(spec: object, form: str) -> None:
    if not isinstance(spec, dict) or not {"first", "last", "count"} <= set(spec):
        raise ImportFailed("config_invalid")
    first, last, count = spec["first"], spec["last"], spec["count"]
    if not is_normal_key(form, first) or not is_normal_key(form, last) or len(first) != len(last) or first > last:
        raise ImportFailed("config_invalid")
    if isinstance(count, bool) or not isinstance(count, int) or count <= 0:
        raise ImportFailed("config_invalid")


def _checked_name(name: object) -> None:
    if not isinstance(name, str) or len(name) > 64 or not AREA_NAME.fullmatch(name):
        raise ImportFailed("config_invalid")


def _checked_selection(selection: object, form: str) -> None:
    """The selection of a set as the loader gives it: keys and names become SQL, so each is checked again."""
    if not isinstance(selection, dict) or not set(selection) <= _SELECTION_KEYS:
        raise ImportFailed("config_invalid")
    for name in ("omit", "expect"):
        ranges = selection.get(name, [])
        if not isinstance(ranges, list):
            raise ImportFailed("config_invalid")
        for spec in ranges:
            if not isinstance(spec, dict) or set(spec) != {"first", "last", "count"}:
                raise ImportFailed("config_invalid")
            _checked_range(spec, form)
    merge, dissolve = selection.get("merge"), selection.get("dissolve")
    if merge is not None and dissolve is not None:
        raise ImportFailed("config_invalid")
    if merge is not None:
        if not isinstance(merge, dict) or set(merge) != {"first", "last", "count", "key", "name"}:
            raise ImportFailed("config_invalid")
        _checked_range(merge, form)
        _checked_name(merge["name"])
        if form != "gkz" or not is_normal_key(form, merge["key"]):
            raise ImportFailed("config_invalid")
    if dissolve is not None:
        if form != "gkz" or not isinstance(dissolve, dict) or set(dissolve) != {"digits", "names"}:
            raise ImportFailed("config_invalid")
        digits, names = dissolve["digits"], dissolve["names"]
        if type(digits) is not int or digits not in (1, 3) or not isinstance(names, dict) or not names:
            raise ImportFailed("config_invalid")
        for key, name in names.items():
            if not is_normal_key(form, key) or len(key) != 3 + digits:
                raise ImportFailed("config_invalid")
            _checked_name(name)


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
    job = _checked_job(workdir / JOB_NAME)
    expected, sets = job["sha256"], job["sets"]
    runner = _Runner(limits, time.monotonic() + limits.seconds, beat)  # type: ignore[arg-type]

    source = workdir / "source.bin"
    fetched = fetch(str(job["source"]), source, limits.max_source_bytes)
    source_bytes = fetched[0] if isinstance(fetched, tuple) else fetched
    with source.open("rb") as file:
        geojson = _is_json(file.read(1024))
    digest = content_sha256(source) if geojson else _sha256(source)
    if expected is not None and digest != expected:
        source.unlink(missing_ok=True)
        raise ImportFailed("hash_mismatch")
    layer = str(sets[0]["layer"])
    _geopackage(source, workdir, job["member"], limits,
                convert=lambda path: _from_geojson(path, workdir, layer, runner, tools))
    beat(0.0)

    results: dict[str, Any] = {}
    peak_bytes = 0
    for spec in sets:
        # The peak of the tools of this set; the peak of the import is the largest of them.
        runner.peak_bytes = 0
        try:
            results[str(spec["set"])] = _one_set(runner, tools, workdir, spec, limits)
        except _SetFailed as failed:
            results[str(spec["set"])] = {"outcome": "failed", "check_reason": failed.code, **failed.numbers}
        results[str(spec["set"])]["peak_mb"] = round(runner.peak_bytes / 1024**2, 1)
        peak_bytes = max(peak_bytes, runner.peak_bytes)
        beat(peak_bytes / 1024**2)
    (workdir / "source.gpkg").unlink(missing_ok=True)
    result = {
        "sha256": digest,
        "hash_of": "content" if geojson else "file",
        "pinned": expected is None,
        "source_bytes": source_bytes,
        "sets": results,
        "peak_mb": round(peak_bytes / 1024**2, 1),
    }
    (workdir / RESULT_NAME).write_text(json.dumps(result), encoding="utf-8")
    return result
