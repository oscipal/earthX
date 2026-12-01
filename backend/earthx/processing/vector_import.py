"""The core of a vector import of the display way (adr/0039 §5.2–§5.5, §8.4; A4, docs/plans/anzeige/a4-vektor.md §3.2).

Runs in the child of the worker (B9): no database, no object store. ``job.json`` in the work directory names the file;
the caller hands in how to fetch it (through ``gateway``, :mod:`earthx.readers.vector_source`). What it leaves:

* ``data.fgb`` — the features in EPSG:4326 with their attributes (at most :attr:`ImportLimits.max_columns` columns),
  written by ``ogr2ogr``;
* ``tiles.pmtiles`` — vector tiles in EPSG:3857 from zoom 0 to :attr:`ImportLimits.max_zoom`, written by ``tippecanoe``
  (A4 F2); a column with a value longer than :attr:`ImportLimits.max_value_bytes` stays out of the tiles;
* ``style.json`` — the automatic style (:mod:`earthx.processing.vector_style`);
* ``result.json`` — numbers, the extent of the data and the result of the check of three tiles, with the place and the
  hash of each tile so that the worker can read them back from the store (A4 F3).

**Both tools run as programs of their own**, never as a library in this process: the GDAL of the rasterio wheel and
Debian's never meet. They read local files only, and their environment points every proxy at a closed port, so that a
reference inside a file (a remote GeoJSON, an XInclude) cannot reach the network (plan §2.3). Each runs under the time
limit of the whole import and a limit of its memory, measured from ``/proc`` while it runs: above it the tool is ended and
the import fails as ``memory_limit`` (A4 F2), before the container's own limit could hit the worker.

Every failure is an :class:`ImportFailed` with a short code (an abort rule of adr/0039 §8.5); nothing here logs an
address, a file name from the source or an attribute value.
"""

from __future__ import annotations

import csv
import hashlib
import json
import os
import re
import shutil
import signal
import struct
import subprocess
import time
import zipfile
import zlib
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from earthx.catalog.display_tiles import Tile, check_tiles
from earthx.processing.vector_style import CLASS_NAMES, MAX_CLASSES, ColumnValues, auto_style, validate_style
from earthx.readers.mvt import MvtError, summarise
from earthx.readers.pmtiles import COMPRESSION_GZIP, COMPRESSION_NONE, PMTilesError, PMTilesReader, file_reader
from earthx.readers.vector_source import Pacer, SourceFailed, fetch_source

__all__ = [
    "DATA_NAME",
    "JOB_NAME",
    "LAYER",
    "RESULT_NAME",
    "STYLE_NAME",
    "TILES_NAME",
    "ImportFailed",
    "ImportLimits",
    "Tools",
    "gateway_fetch",
    "run_import",
]

JOB_NAME, RESULT_NAME = "job.json", "result.json"
DATA_NAME, TILES_NAME, STYLE_NAME = "data.fgb", "tiles.pmtiles", "style.json"
#: The one layer of the FlatGeobuf file and of the tiles; the style names it.
LAYER = "data"
#: The degrees outside the extent of the check of a map image; the vector check only needs its tiles inside.
_OUTSIDE_DEGREES = 10.0
#: A cluster of all features within this many degrees of 0°/0° is no position (adr/0039 §8.4, "kein Haufen um 0°/0°").
_NULL_ISLAND_DEGREES = 0.01
#: At most this many text columns are counted for a class column (§5); the named ones first.
_CLASS_CANDIDATES = 20
_POLL_S = 0.2
_BEAT_S = 10.0


class ImportFailed(Exception):
    """The import ends here; ``code`` is the abort rule as a short name."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True, slots=True)
class ImportLimits:
    """The limits of adr/0039 §5.4, kept by Otto's answer to A4 F2."""

    max_source_bytes: int = 1024**3
    max_unpacked_bytes: int = 4 * 1024**3
    max_zip_members: int = 1000
    max_features: int = 5_000_000
    max_columns: int = 100
    max_value_bytes: int = 1024
    max_zoom: int = 14
    seconds: float = 1800.0
    memory_bytes: int = 4 * 1024**3


@dataclass(frozen=True, slots=True)
class Tools:
    """The programs, by name on ``PATH``; a test may name a double."""

    ogr2ogr: str = "ogr2ogr"
    ogrinfo: str = "ogrinfo"
    tippecanoe: str = "tippecanoe"


# --- the source file -------------------------------------------------------------------------------------------------

#: The datasets a ZIP may hold, by extension; a shapefile is its `.shp` with the files of the same stem.
_DATASET_EXTENSIONS = (".shp", ".gpkg", ".geojson", ".kml", ".fgb", ".gml", ".parquet")
_SHAPEFILE_PARTS = (".shp", ".shx", ".dbf", ".prj", ".cpg")
_SAFE_NAME = re.compile(r"^[A-Za-z0-9._-]{1,128}$")


def _sniff(path: Path) -> str:
    """The extension the content of a downloaded file calls for; the address is never read for it (B8)."""
    with path.open("rb") as file:
        head = file.read(4096)
    if head.startswith(b"PK\x03\x04"):
        return ".zip"
    if head.startswith(b"SQLite format 3\x00"):
        return ".gpkg"
    if head.startswith(b"fgb\x03"):
        return ".fgb"
    if head.startswith(b"PAR1"):
        return ".parquet"
    text = head.lstrip(b"\xef\xbb\xbf \t\r\n")
    if text[:1] in (b"{", b"["):
        return ".geojson"
    if text[:1] == b"<":
        lower = text.lower()
        if b"<kml" in lower:
            return ".kml"
        if b"gml" in lower or b"featurecollection" in lower:
            return ".gml"
    raise ImportFailed("format_unknown")


def _member_parts(name: str) -> list[str] | None:
    """The path of a ZIP member as parts, or ``None`` for one that is no file of a dataset (a folder, a sidecar)."""
    parts = [part for part in name.replace("\\", "/").split("/") if part not in ("", ".")]
    if not parts or name.endswith(("/", "\\")):
        return None
    if name.startswith(("/", "\\")) or ".." in parts or ":" in parts[0]:
        raise ImportFailed("zip_unsafe")
    if parts[0] == "__MACOSX" or parts[-1].startswith("._"):
        return None
    return parts


def _zip_entries(archive: Path) -> int:
    """The number of entries the end of a ZIP declares, read before ``zipfile`` reads the whole central directory into
    memory; 65 535 and more (ZIP64) counts as that many."""
    with archive.open("rb") as file:
        file.seek(0, os.SEEK_END)
        size = file.tell()
        file.seek(max(0, size - 65557))
        tail = file.read()
    at = tail.rfind(b"PK\x05\x06")
    if at < 0 or at + 22 > len(tail):
        raise ImportFailed("zip_invalid")
    return struct.unpack_from("<H", tail, at + 10)[0]


def _unpack(archive: Path, target: Path, limits: ImportLimits) -> Path:
    """The one dataset of a ZIP, extracted into ``target``; abort rule 9 for none, several, a path outside or too much.

    Never trusts the sizes the ZIP declares: every member is read in pieces with a running total.
    """
    if _zip_entries(archive) > limits.max_zip_members:
        raise ImportFailed("zip_too_large")
    try:
        with zipfile.ZipFile(archive) as zipped:
            infos = zipped.infolist()
            if len(infos) > limits.max_zip_members:
                raise ImportFailed("zip_too_large")
            files = {}
            for info in infos:
                parts = _member_parts(info.filename)
                if parts is not None:
                    files["/".join(parts).lower()] = info
            datasets = [name for name in files if name.endswith(_DATASET_EXTENSIONS)]
            if not datasets:
                raise ImportFailed("zip_none")
            if len(datasets) > 1:
                raise ImportFailed("zip_many")
            chosen = datasets[0]
            stem, extension = chosen.rsplit(".", 1)
            wanted = (
                {f"{stem}{part}": part for part in _SHAPEFILE_PARTS}
                if extension == "shp"
                else {chosen: f".{extension}", f"{stem}.xsd": ".xsd"}
            )
            target.mkdir(parents=True, exist_ok=True)
            total = 0
            for name, suffix in wanted.items():
                info = files.get(name)
                if info is None:
                    continue
                with zipped.open(info) as source, (target / f"dataset{suffix}").open("wb") as out:
                    while chunk := source.read(1024 * 1024):
                        total += len(chunk)
                        if total > limits.max_unpacked_bytes:
                            raise ImportFailed("zip_too_large")
                        out.write(chunk)
    except (zipfile.BadZipFile, NotImplementedError, EOFError, zipfile.LargeZipFile, zlib.error, RuntimeError):
        # RuntimeError: an encrypted member (its text names the member, so it is not kept).
        raise ImportFailed("zip_invalid") from None
    main = target / f"dataset.{extension}"
    if extension == "shp" and not ((target / "dataset.dbf").exists() and (target / "dataset.shx").exists()):
        raise ImportFailed("zip_shapefile_incomplete")
    return main


# --- the tools -------------------------------------------------------------------------------------------------------

_DEAD_PROXY = "http://127.0.0.1:9"


#: Drivers no source file may reach, whatever it claims to be: a VRT can point at any data source (a database through
#: libpq, a local file through ``CSV:``), and the others open connections of their own. ``-if`` names the one driver a
#: file is read with; this list is the second wall behind it.
_SKIPPED_DRIVERS = (
    "VRT", "OGR_VRT", "PostgreSQL", "PostGISRaster", "MySQL", "ODBC", "MSSQLSpatial", "OCI", "PGeo", "Elasticsearch",
    "WFS", "OAPIF", "CSW", "Carto", "NGW", "PLScenes", "AmigoCloud", "EEDA", "GPSBabel", "SOSI", "HANA", "MongoDBv3",
)
#: What a tool keeps of the worker's environment: nothing of the database, the store or the platform (PG*, S3_*, EARTHX_*).
_KEPT_VARIABLES = ("PATH", "GDAL_DATA", "PROJ_DATA", "PROJ_LIB")


def _tool_environment(workdir: Path) -> dict[str, str]:
    """The environment of a tool: only what it needs to run, with every way out pointing at a closed port (plan §2.3).

    ``HOME`` and ``TMPDIR`` are the work directory, so that no file of a home (a ``.pgpass``) is found and temporary
    files count towards the free space the import checked.
    """
    env = {key: os.environ[key] for key in _KEPT_VARIABLES if key in os.environ}
    env.update(
        {
            "LANG": "C.UTF-8",
            "HOME": str(workdir),
            "TMPDIR": str(workdir),
            "http_proxy": _DEAD_PROXY,
            "https_proxy": _DEAD_PROXY,
            "HTTP_PROXY": _DEAD_PROXY,
            "HTTPS_PROXY": _DEAD_PROXY,
            "GDAL_HTTP_PROXY": "127.0.0.1:9",
            "CPL_VSIL_CURL_ALLOWED_EXTENSIONS": ".none",
            "GDAL_HTTP_MAX_RETRY": "0",
            "GDAL_SKIP": " ".join(_SKIPPED_DRIVERS),
            # A GeoJSON FeatureCollection is one object; the default of 200 MB would refuse a file within the limits.
            "OGR_GEOJSON_MAX_OBJ_SIZE": "0",
        }
    )
    return env


def _rss_bytes(pid: int) -> int:
    """The resident memory of ``pid`` and all its descendants that no file backs, from ``/proc``; 0 without ``/proc``."""
    parents: dict[int, int] = {}
    for entry in Path("/proc").glob("[0-9]*"):
        try:
            fields = (entry / "stat").read_text().rsplit(")", 1)[1].split()
            parents[int(entry.name)] = int(fields[1])
        except (OSError, IndexError, ValueError):
            continue
    family, frontier = {pid}, [pid]
    while frontier:
        parent = frontier.pop()
        for child, its_parent in parents.items():
            if its_parent == parent and child not in family:
                family.add(child)
                frontier.append(child)
    total = 0
    for member in family:
        try:
            for line in Path(f"/proc/{member}/status").read_text().splitlines():
                # Anonymous and shared memory only: pages of mapped files (tippecanoe maps its input) can be dropped.
                if line.startswith(("RssAnon:", "RssShmem:")):
                    total += int(line.split()[1]) * 1024
        except (OSError, ValueError, IndexError):
            continue
    return total


@dataclass
class _Runner:
    """Runs the tools of one import under its deadline and the memory limit; keeps the peak for the result."""

    limits: ImportLimits
    deadline: float
    beat: Callable[[float], None]
    peak_bytes: int = 0

    def run(self, args: Sequence[str], *, cwd: Path, stdout: Path | None = None) -> str:
        """Run one tool; its standard error (at most 64 KB, for the class of a failure only), or :class:`ImportFailed`."""
        errors = cwd / ".tool-stderr"
        out = stdout if stdout is not None else Path(os.devnull)
        last_beat = time.monotonic()
        try:
            with out.open("wb") as out_file, errors.open("wb") as error_file:
                process = subprocess.Popen(  # noqa: S603 - the arguments are ours, the paths local
                    list(args), cwd=cwd, stdout=out_file, stderr=error_file, stdin=subprocess.DEVNULL,
                    env=_tool_environment(cwd),
                )
                try:
                    while process.poll() is None:
                        time.sleep(_POLL_S)
                        used = _rss_bytes(process.pid)
                        self.peak_bytes = max(self.peak_bytes, used)
                        if used > self.limits.memory_bytes:
                            raise ImportFailed("memory_limit")
                        if time.monotonic() > self.deadline:
                            raise ImportFailed("time_limit")
                        if time.monotonic() - last_beat >= _BEAT_S:
                            last_beat = time.monotonic()
                            self.beat(self.peak_bytes / 1024**2)
                finally:
                    # The tool stays in the process group of the child, which the worker ends as a whole (no orphan
                    # runs on without limits when the child is killed).
                    if process.poll() is None:
                        process.kill()
                        process.wait()
        except FileNotFoundError:
            raise ImportFailed("tool_missing") from None
        with errors.open("rb") as error_file:
            text = error_file.read(65536).decode("utf-8", errors="replace")
        errors.unlink(missing_ok=True)
        if process.returncode == -signal.SIGKILL:
            # Ended from outside, most likely by the container's limit (A4 F2).
            raise ImportFailed("memory_limit")
        if process.returncode != 0:
            raise ImportFailed(_tool_failure(text))
        return text


def _tool_failure(text: str) -> str:
    """The class of a failed tool from its message; the message itself is never kept (it can quote a value)."""
    lower = text.lower()
    if "transform" in lower or "coordinate system" in lower or "srs" in lower:
        return "crs_unknown"
    if "not recognized as" in lower or "unable to open" in lower or "failed to open" in lower:
        return "format_error"
    return "tool_failed"


# --- the steps -------------------------------------------------------------------------------------------------------

_FAMILIES = {
    "point": "point",
    "multipoint": "point",
    "linestring": "line",
    "multilinestring": "line",
    "circularstring": "line",
    "compoundcurve": "line",
    "multicurve": "line",
    "polygon": "polygon",
    "multipolygon": "polygon",
    "curvepolygon": "polygon",
    "multisurface": "polygon",
}


def _family(geometry_type: str) -> str:
    """``point``, ``line`` or ``polygon`` from an OGR geometry type; another (mixed, a collection) stays listed."""
    base = re.sub(r"(25d| z| m| zm)$", "", geometry_type.strip().lower()).replace(" ", "")
    family = _FAMILIES.get(base)
    if family is None:
        raise ImportFailed("geometry_mixed")
    return family


#: The driver a file is read with, by the extension the content called for (``-if``): never the one GDAL would guess.
_DRIVERS = {
    ".shp": ("ESRI Shapefile",),
    ".gpkg": ("GPKG",),
    ".geojson": ("GeoJSON",),
    ".kml": ("LIBKML", "KML"),
    ".fgb": ("FlatGeobuf",),
    ".gml": ("GML",),
    ".parquet": ("Parquet",),
}


def _input_drivers(path: Path) -> list[str]:
    """``-if`` for each driver that may read ``path``."""
    return [argument for driver in _DRIVERS[path.suffix] for argument in ("-if", driver)]


def _has_driver(runner: _Runner, tools: Tools, workdir: Path, name: str) -> bool:
    """Whether the GDAL of the tools has the driver ``name`` (Debian builds it without Parquet, A4 F1)."""
    out = workdir / ".formats.txt"
    runner.run([tools.ogrinfo, "--formats"], cwd=workdir, stdout=out)
    try:
        return any(line.strip().startswith(f"{name} ") for line in out.read_text(errors="replace").splitlines())
    finally:
        out.unlink(missing_ok=True)


def _info(runner: _Runner, tools: Tools, path: Path, workdir: Path) -> dict[str, Any]:
    """``ogrinfo -json -so`` of a file with its one driver: its layers with count, extent, CRS and fields."""
    out = workdir / ".info.json"
    runner.run([tools.ogrinfo, "-json", "-so", "-ro", *_input_drivers(path), str(path)], cwd=workdir, stdout=out)
    try:
        info = json.loads(out.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise ImportFailed("format_error") from None
    finally:
        out.unlink(missing_ok=True)
    if not isinstance(info, dict) or not isinstance(info.get("layers"), list):
        raise ImportFailed("format_error")
    return info


def _the_layer(info: Mapping[str, Any]) -> Mapping[str, Any]:
    """The one layer with a geometry; abort rules 13 (none) and 9 by analogy (several, A4 F7)."""
    layers = [layer for layer in info["layers"] if isinstance(layer, dict) and layer.get("geometryFields")]
    if not layers:
        raise ImportFailed("no_geometry")
    if len(layers) > 1:
        raise ImportFailed("layers_many")
    return layers[0]


def _query(runner: _Runner, tools: Tools, workdir: Path, sql: str) -> list[dict[str, str]]:
    """Rows of an SQLite query on ``data.fgb``, through ``ogr2ogr`` as CSV."""
    out = workdir / ".query.csv"
    runner.run([tools.ogr2ogr, "-f", "CSV", str(out), DATA_NAME, *_input_drivers(Path(DATA_NAME)), "-dialect", "SQLite",
                "-sql", sql], cwd=workdir)
    try:
        with out.open(encoding="utf-8", errors="replace", newline="") as file:
            return list(csv.DictReader(file))
    except OSError:
        raise ImportFailed("tool_failed") from None
    finally:
        out.unlink(missing_ok=True)


def _quote(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _text_columns(layer: Mapping[str, Any]) -> list[str]:
    return [
        str(field["name"])
        for field in layer.get("fields") or []
        if isinstance(field, dict) and field.get("type") == "String" and isinstance(field.get("name"), str)
    ]


def _bounds(layer: Mapping[str, Any]) -> tuple[float, float, float, float]:
    """West, south, east, north of the layer; outside of degrees it is no EPSG:4326 (abort rule 11)."""
    try:
        west, south, east, north = (float(value) for value in layer["geometryFields"][0]["extent"])
    except (KeyError, IndexError, TypeError, ValueError):
        raise ImportFailed("no_features") from None
    if not (-180 <= west <= east <= 180 and -90 <= south <= north <= 90):
        raise ImportFailed("crs_unknown")
    return west, south, east, north


def _check(workdir: Path, bounds: tuple[float, float, float, float], style: Mapping[str, Any]) -> dict[str, Any]:
    """The check of adr/0039 §8.4 for a vector block, on the local files: three tiles, decodable, not empty; a style
    that passes its schema; no cluster at 0°/0°. The tiles found are named with their place and hash for the read-back."""
    tiles: list[dict[str, Any]] = []
    if validate_style(style):
        return {"outcome": "failed", "check_reason": "style_invalid", "readback": tiles}
    if max(abs(value) for value in bounds) < _NULL_ISLAND_DEGREES:
        return {"outcome": "failed", "check_reason": "null_island", "readback": tiles}
    try:
        reader = PMTilesReader(file_reader(workdir / TILES_NAME))
        header = reader.header
        chosen = check_tiles(
            bounds, outside_degrees=_OUTSIDE_DEGREES, min_zoom=header.min_zoom, max_zoom=header.max_zoom
        )
        inside = chosen.inside if chosen is not None else (Tile(header.min_zoom, 0, 0),)
        features = 0
        for tile in inside:
            place = reader.locate(tile.z, tile.x, tile.y)
            if place is None:
                continue
            if header.tile_compression not in (COMPRESSION_NONE, COMPRESSION_GZIP):
                return {"outcome": "failed", "check_reason": "invalid_tile", "readback": tiles}
            stored = reader.tile(tile.z, tile.x, tile.y) or b""
            # `summarise` unpacks a gzip tile itself, with a cap on its size.
            features += sum(layer.features for layer in summarise(stored) if layer.name == LAYER)
            tiles.append({"z": tile.z, "x": tile.x, "y": tile.y, "offset": place[0], "length": place[1],
                          "sha256": hashlib.sha256(stored).hexdigest()})
    except (PMTilesError, MvtError, OSError, EOFError, ValueError):
        return {"outcome": "failed", "check_reason": "invalid_tile", "readback": []}
    if features == 0:
        return {"outcome": "failed", "check_reason": "empty", "readback": tiles}
    return {"outcome": "passed", "check_reason": "ok", "readback": tiles}


def gateway_fetch(pacer: Pacer) -> Callable[[str, Path, int], int]:
    """The ``fetch`` of :func:`run_import` in the worker: the file through ``gateway`` on the host's turn, which the
    supervisor keeps (:mod:`earthx.readers.vector_source`); `jobs` itself may not reach `readers`."""

    def fetch(url: str, target: Path, max_bytes: int) -> int:
        try:
            return fetch_source(url, target, max_bytes=max_bytes, pacer=pacer).bytes
        except SourceFailed as failed:
            raise ImportFailed(failed.code) from None

    return fetch


def run_import(
    workdir: Path,
    *,
    fetch: Callable[[str, Path, int], int],
    beat: Callable[[float], None] = lambda _peak: None,
    limits: ImportLimits = ImportLimits(),  # noqa: B008 - frozen
    tools: Tools = Tools(),  # noqa: B008 - frozen
) -> dict[str, Any]:
    """Import the file ``job.json`` names; writes the files of the module doc and returns the result.

    ``fetch(url, target, max_bytes)`` puts the source on disk and returns its size, or raises :class:`ImportFailed`.
    ``beat(peak_mb)`` is called at least every few seconds while a tool runs, so that the worker sees the child live.
    """
    job = json.loads((workdir / JOB_NAME).read_text(encoding="utf-8"))
    dataset_id, url = str(job["dataset_id"]), str(job["source"])
    runner = _Runner(limits, time.monotonic() + limits.seconds, beat)

    source = workdir / "source.bin"
    source_bytes = fetch(url, source, limits.max_source_bytes)
    kind = _sniff(source)
    if kind == ".zip":
        path = _unpack(source, workdir / "unpacked", limits)
        source.unlink()
    else:
        path = source.rename(workdir / f"source{kind}")
    beat(0.0)
    if path.suffix == ".parquet" and not _has_driver(runner, tools, workdir, "Parquet"):
        raise ImportFailed("driver_missing")

    layer = _the_layer(_info(runner, tools, path, workdir))
    name = layer.get("name")
    if not isinstance(name, str) or not name or name.startswith("-"):
        # The name is a positional argument of `ogr2ogr`; one that looks like an option is never handed on.
        raise ImportFailed("layer_name")
    fields = [str(field.get("name")) for field in layer.get("fields") or [] if isinstance(field, dict)]
    # `-select` takes a list with commas; a name with a comma in it cannot be named and stays out.
    selected = [name for name in fields if "," not in name][: limits.max_columns]
    columns_dropped = len(fields) - len(selected)
    has_crs = bool(layer["geometryFields"][0].get("coordinateSystem"))
    arguments = [tools.ogr2ogr, "-f", "FlatGeobuf", *_input_drivers(path), DATA_NAME, str(path.relative_to(workdir)),
                 name, "-nln", LAYER, "-t_srs", "EPSG:4326", "-dim", "XY", "-nlt", "PROMOTE_TO_MULTI"]
    if not has_crs:
        # Without a CRS only coordinates in degrees are taken as EPSG:4326 (GeoJSON, abort rule 11 for the rest).
        _bounds(layer)
        arguments += ["-s_srs", "EPSG:4326"]
    if len(selected) < len(fields):
        arguments += ["-select", ",".join(selected)]
    runner.run(arguments, cwd=workdir)
    path.unlink(missing_ok=True)
    shutil.rmtree(workdir / "unpacked", ignore_errors=True)

    data = _the_layer(_info(runner, tools, workdir / DATA_NAME, workdir))
    features = int(data.get("featureCount") or 0)
    if features <= 0:
        raise ImportFailed("no_features")
    if features > limits.max_features:
        raise ImportFailed("too_many")
    geometry = _family(str(data["geometryFields"][0].get("type") or ""))
    bounds = _bounds(data)

    texts = _text_columns(data)
    long_columns: list[str] = []
    if texts:
        lengths = _query(runner, tools, workdir, "SELECT " + ", ".join(
            # Bytes, not characters: a value of UTF-8 may take up to four bytes a character.
            f"max(length(CAST({_quote(column)} AS BLOB))) AS c{index}" for index, column in enumerate(texts))
            + f" FROM {LAYER}")
        row = lengths[0] if lengths else {}
        long_columns = [name for index, name in enumerate(texts) if int(row.get(f"c{index}") or 0) > limits.max_value_bytes]
    named = [name for name in texts if name.lower() in CLASS_NAMES and name not in long_columns]
    others = [name for name in texts if name not in named and name not in long_columns]
    counted = []
    for name in (named + others)[:_CLASS_CANDIDATES]:
        rows = _query(runner, tools, workdir, f"SELECT {_quote(name)} AS v, count(*) AS c FROM {LAYER} "
                      f"WHERE {_quote(name)} IS NOT NULL AND {_quote(name)} <> '' GROUP BY {_quote(name)} "
                      f"ORDER BY c DESC LIMIT {MAX_CLASSES + 1}")
        counted.append(ColumnValues(name, {row.get("v", ""): int(row.get("c") or 0) for row in rows}))
    style = auto_style(dataset_id, geometry, counted, features, layer=LAYER)
    (workdir / STYLE_NAME).write_text(json.dumps(style, ensure_ascii=False), encoding="utf-8")
    beat(runner.peak_bytes / 1024**2)

    # `-t .`: its temporary files go into the work directory, whose free space the worker checked.
    arguments = [tools.tippecanoe, "-q", "--force", "-t", ".", "-o", TILES_NAME, "-l", LAYER, "-Z0",
                 f"-z{limits.max_zoom}", "--drop-densest-as-needed"]
    for name in long_columns:
        arguments += ["-x", name]
    runner.run([*arguments, DATA_NAME], cwd=workdir)

    try:
        header = PMTilesReader(file_reader(workdir / TILES_NAME)).header
    except (PMTilesError, OSError):
        raise ImportFailed("tool_failed") from None
    check = _check(workdir, bounds, style)
    result = {
        **check,
        "geometry": geometry,
        "features": features,
        "source_bytes": source_bytes,
        "columns_dropped": columns_dropped + len(long_columns),
        "west": bounds[0],
        "south": bounds[1],
        "east": bounds[2],
        "north": bounds[3],
        "min_zoom": header.min_zoom,
        "max_zoom": header.max_zoom,
        "peak_mb": round(runner.peak_bytes / 1024**2, 1),
    }
    (workdir / RESULT_NAME).write_text(json.dumps(result), encoding="utf-8")
    return result

