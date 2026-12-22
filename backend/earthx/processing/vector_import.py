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

**A feature service** (``profile`` ``vector-service`` in ``job.json``; A4b, docs/plans/anzeige/a4b-a12c-vektoren.md
§4.3, §4.4) is read page by page instead of one file: ``source`` is the address the probe made (WFS ``GetFeature``,
with ``COUNT`` where the service pages; OGC API Features ``items``), :func:`_service_pages` asks for the number of a WFS
and then for the pages, each on the host's turn, until a page holds fewer features than asked for, the number is
reached or the ``next`` link of OGC API Features ends. Every page is a file in the work directory; it is counted (and
its ids checked) before ``ogr2ogr`` reads it, GML only with ``defusedxml`` and never with a document type. The pages are
complete (:func:`_complete`) or the import fails as ``paging_unstable`` or ``truncated``; then ``ogr2ogr`` appends them
into one local GeoPackage, and from there on everything is as for a file.

**A block of all types of a WFS** (A24b, docs/plans/anzeige/a24-typwahl-wfs.md §10.3, §10.7) names its types in
``TYPENAMES``, separated by commas. That address only identifies the block: in WFS 2.0 such a list would be a join, so
each type is asked for alone (:func:`_type_source`), with its own number and pages, all in the one session of the host
and on its turns. The limits hold for the sum (:class:`_Spent`), the pages of each type are complete or the import ends,
and each feature gets the column ``earthx_type`` with the label of its type from ``job.json`` (``types``), else the local
name; the style colours by it (A24b F16).

**Points, lines and areas together** (A24b F13), in a block or in one source, make one layer of geometry ``mixed``:
``data.fgb`` holds them all, and ``tippecanoe`` gets one file per kind, since it reads a FlatGeobuf of one kind only. A
collection of geometries in one feature stays ``geometry_mixed``.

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
import itertools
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
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Literal, NamedTuple, Protocol

from defusedxml import ElementTree as DefusedET
from defusedxml.common import DefusedXmlException

from earthx.catalog.display_tiles import Tile, check_tiles, split_query, unquote_value, with_query
from earthx.processing.vector_style import CLASS_NAMES, MAX_CLASSES, ColumnValues, auto_style, validate_style
from earthx.readers.mvt import MvtError, summarise
from earthx.readers.pmtiles import COMPRESSION_GZIP, COMPRESSION_NONE, PMTilesError, PMTilesReader, file_reader
from earthx.readers.vector_source import MAX_CRAWL_DELAY_S, Pacer, PageSession, SourceFailed, fetch_source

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
    "SERVICE",
    "gateway_fetch",
    "gateway_pages",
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
#: The first read of the memory of a tool; the time between two reads doubles up to :data:`_POLL_S`.
_FIRST_POLL_S = 0.005
_BEAT_S = 10.0


class ImportFailed(Exception):
    """The import ends here; ``code`` is the abort rule as a short name, ``detail`` what the run counts of it (the
    extensions in a ZIP, the media type of a page, the kind of robots rule), never an address or a name."""

    def __init__(self, code: str, detail: tuple[str, ...] = ()) -> None:
        super().__init__(code)
        self.code = code
        self.detail = detail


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
    #: A feature service (A4b F5, adr/0039 §5.4): at most this many features, pages, and bytes in one page; the pages
    #: together stay within ``max_source_bytes``.
    max_service_features: int = 500_000
    max_pages: int = 500
    max_page_bytes: int = 64 * 1024**2


@dataclass(frozen=True, slots=True)
class Tools:
    """The programs, by name on ``PATH``; a test may name a double."""

    ogr2ogr: str = "ogr2ogr"
    ogrinfo: str = "ogrinfo"
    tippecanoe: str = "tippecanoe"


# --- the source file -------------------------------------------------------------------------------------------------

#: The datasets a ZIP may hold, by extension; a shapefile is its `.shp` with the files of the same stem, a FileGDB the
#: folder ending in `.gdb`, a `.json` counts where its content is GeoJSON and a `.xml` where it is GML (`_looks_like_gml`). INTERLIS (`.xtf`, `.itf`) and MapInfo are
#: only counted: GDAL reads INTERLIS only with its model, and a MapInfo table may name other files (Otto, 01.12.2026:
#: only what the drivers read safely).
_DATASET_EXTENSIONS = (".shp", ".gpkg", ".geojson", ".kml", ".fgb", ".gml", ".parquet")
_SHAPEFILE_PARTS = (".shp", ".shx", ".dbf", ".prj", ".cpg")
_SAFE_NAME = re.compile(r"^[A-Za-z0-9._-]{1,128}$")
_EXTENSION = re.compile(r"^\.[a-z0-9]{1,8}$")
#: The most extensions a note names (the most frequent first).
_MOST_EXTENSIONS = 8
_HTML = (b"<!doctype html", b"<html", b"<head", b"<body")


def _token(prefix: str, value: str) -> str:
    """A detail of a note: lowercase letters, digits and ``.+/-`` only, at most 32 after the prefix; never an address."""
    cleaned = re.sub(r"[^a-z0-9.+/-]", "", value.lower())[:32]
    return f"{prefix}:{cleaned or 'none'}"


def _head_kind(head: bytes) -> str:
    """What the first bytes of a file look like, as one word: no content is kept."""
    text = head.lstrip(b"\xef\xbb\xbf \t\r\n").lower()
    if not head:
        return "empty"
    if text.startswith(_HTML) or b"<html" in text[:1024]:
        return "html"
    if text.startswith(b"%pdf"):
        return "pdf"
    if head.startswith(b"\x00\x00\x27\x0a"):
        return "shp"  # the main file of a shapefile alone, without its .dbf and .shx
    if text[:1] == b"<":
        return "xml"
    if text[:1] in (b"{", b"["):
        return "json"
    if all(32 <= byte < 127 or byte in (9, 10, 13) for byte in head[:512]):
        return "text"
    return "binary"


def _sniff(path: Path, content_type: str | None = None) -> str:
    """The extension the content of a downloaded file calls for; the address is never read for it (B8). A page instead
    of a file is ``landing_page``; anything else unknown is ``format_unknown`` with its media type and the kind of its
    first bytes as detail (Otto, 01.12.2026)."""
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
    kind = _head_kind(head)
    detail = (_token("ctype", (content_type or "none").split(";")[0].strip()), f"head:{kind}")
    if kind == "html" or (content_type or "").split(";")[0].strip().lower() in ("text/html", "application/xhtml+xml"):
        raise ImportFailed("landing_page", detail)
    text = head.lstrip(b"\xef\xbb\xbf \t\r\n")
    if text[:1] in (b"{", b"["):
        return ".geojson"
    if text[:1] == b"<":
        lower = text.lower()
        if b"<kml" in lower:
            return ".kml"
        if b"gml" in lower or b"featurecollection" in lower:
            return ".gml"
    raise ImportFailed("format_unknown", detail)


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


def _extensions(names: list[str]) -> tuple[str, ...]:
    """The extensions of the files of a ZIP, most frequent first, as details of a note; ``dir:yes`` where files lie in
    folders. No name of a file is kept."""
    counts: dict[str, int] = {}
    for name in names:
        leaf = name.rsplit("/", 1)[-1]
        extension = "." + leaf.rsplit(".", 1)[1] if "." in leaf else "none"
        if extension != "none" and not _EXTENSION.match(extension):
            extension = ".other"
        counts[extension] = counts.get(extension, 0) + 1
    ordered = sorted(counts.items(), key=lambda item: (-item[1], item[0]))[:_MOST_EXTENSIONS]
    folders = ("dir:yes",) if any("/" in name for name in names) else ()
    return (*(f"ext:{extension}" for extension, _ in ordered), *folders)


#: The namespaces of GML and WFS whose ``FeatureCollection`` is a dataset the GML driver reads (Otto, 01.12.2026).
_GML_NAMESPACES = frozenset(
    {
        "http://www.opengis.net/gml",
        "http://www.opengis.net/gml/3.2",
        "http://www.opengis.net/wfs",
        "http://www.opengis.net/wfs/2.0",
    }
)
_PROLOG = re.compile(rb"^(?:\s|<\?xml[^>]*\?>|<!--.*?-->)*", re.DOTALL)
_ROOT = re.compile(rb"^<(?:([A-Za-z_][\w.-]*):)?FeatureCollection\b([^>]*)>", re.DOTALL)
_XMLNS = re.compile(rb"""\bxmlns(?::([A-Za-z_][\w.-]*))?\s*=\s*["']([^"']*)["']""")


def _looks_like_gml(zipped: zipfile.ZipFile, info: zipfile.ZipInfo) -> bool:
    """Whether a ``.xml`` is GML: its root element, the first after the prolog, is a ``FeatureCollection`` in the
    namespace of GML or WFS. Only the first 16 KB are read, as bytes, never parsed; a document type (``<!DOCTYPE``, which
    could declare entities) is never taken."""
    with zipped.open(info) as member:
        head = member.read(16384)
    head = head.removeprefix(b"\xef\xbb\xbf")
    start = _PROLOG.match(head)
    rest = head[start.end() if start else 0 :]
    if rest.startswith(b"<!DOCTYPE") or b"<!DOCTYPE" in head[: len(head) - len(rest)]:
        return False
    root = _ROOT.match(rest)
    if root is None:
        return False
    prefix = root.group(1) or b""
    namespaces = {(found or b""): uri.decode("ascii", errors="replace") for found, uri in _XMLNS.findall(root.group(2))}
    return namespaces.get(prefix) in _GML_NAMESPACES


def _looks_like_geojson(zipped: zipfile.ZipFile, info: zipfile.ZipInfo) -> bool:
    with zipped.open(info) as member:
        head = member.read(4096)
    return b'"FeatureCollection"' in head or b'"Feature"' in head


def _unpack(archive: Path, target: Path, limits: ImportLimits, *, depth: int = 0) -> Path:
    """The one dataset of a ZIP, extracted into ``target``; abort rule 9 for none, several, a path outside or too much.

    Never trusts the sizes the ZIP declares: every member is read in pieces with a running total. A ZIP that holds
    nothing but one ZIP is opened once more (``depth`` 1). ``zip_none`` and ``zip_many`` name the extensions found.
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
            names = sorted(files)
            gdbs = sorted({name[: name.index(".gdb/") + 4] for name in names if ".gdb/" in name})
            datasets = [name for name in names if name.endswith(_DATASET_EXTENSIONS) and ".gdb/" not in name]
            datasets += [name for name in names if name.endswith(".json") and ".gdb/" not in name
                         and _looks_like_geojson(zipped, files[name])]
            datasets += [name for name in names if name.endswith(".xml") and ".gdb/" not in name
                         and _looks_like_gml(zipped, files[name])]
            datasets += gdbs
            if not datasets:
                inner = [name for name in names if name.endswith(".zip")]
                if len(inner) == 1 and len(names) - 1 <= 3 and depth == 0:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    nested = target.parent / "nested.zip"
                    _copy_member(zipped, files[inner[0]], nested, limits.max_unpacked_bytes)
                    return _unpack(nested, target, limits, depth=1)
                raise ImportFailed("zip_none", _extensions(names))
            if len(datasets) > 1:
                raise ImportFailed("zip_many", _extensions(names))
            chosen = datasets[0]
            target.mkdir(parents=True, exist_ok=True)
            if chosen in gdbs:
                return _unpack_gdb(zipped, files, chosen, target, limits)
            stem, extension = chosen.rsplit(".", 1)
            if extension == "json":
                extension = "geojson"
            elif extension == "xml":
                extension = "gml"
            wanted = (
                {f"{stem}{part}": part for part in _SHAPEFILE_PARTS}
                if extension == "shp"
                else {chosen: f".{extension}", f"{stem}.xsd": ".xsd"}
            )
            total = 0
            for name, suffix in wanted.items():
                info = files.get(name)
                if info is not None:
                    total += _copy_member(zipped, info, target / f"dataset{suffix}", limits.max_unpacked_bytes - total)
    except (zipfile.BadZipFile, NotImplementedError, EOFError, zipfile.LargeZipFile, zlib.error, RuntimeError):
        # RuntimeError: an encrypted member (its text names the member, so it is not kept).
        raise ImportFailed("zip_invalid") from None
    main = target / f"dataset.{extension}"
    if extension == "shp" and not ((target / "dataset.dbf").exists() and (target / "dataset.shx").exists()):
        raise ImportFailed("zip_shapefile_incomplete")
    return main


def _copy_member(zipped: zipfile.ZipFile, info: zipfile.ZipInfo, path: Path, budget: int) -> int:
    """Copy one member to ``path`` in pieces under ``budget`` bytes; the bytes written."""
    written = 0
    with zipped.open(info) as source, path.open("wb") as out:
        while chunk := source.read(1024 * 1024):
            written += len(chunk)
            if written > budget:
                raise ImportFailed("zip_too_large")
            out.write(chunk)
    return written


def _unpack_gdb(
    zipped: zipfile.ZipFile, files: dict[str, zipfile.ZipInfo], folder: str, target: Path, limits: ImportLimits
) -> Path:
    """A FileGDB: the files directly in its folder, read by GDAL's own driver ``OpenFileGDB`` (no SDK)."""
    gdb = target / "dataset.gdb"
    gdb.mkdir(parents=True, exist_ok=True)
    total = 0
    for name, info in files.items():
        if not name.startswith(folder + "/"):
            continue
        leaf = name[len(folder) + 1 :]
        if "/" in leaf or not _SAFE_NAME.match(leaf):
            continue  # a FileGDB is one flat folder; anything else is not part of it
        total += _copy_member(zipped, info, gdb / leaf, limits.max_unpacked_bytes - total)
    if total == 0:
        raise ImportFailed("zip_none", ("ext:.gdb",))
    return gdb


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
            # GML: no schema fetched for a WFS answer (GDAL 3.10 names it GML_DOWNLOAD_SCHEMA), no xlink resolved (the
            # wall above is the second guard).
            "GML_DOWNLOAD_WFS_SCHEMA": "NO",
            "GML_DOWNLOAD_SCHEMA": "NO",
            "GML_SKIP_RESOLVE_ELEMS": "ALL",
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


#: The steps of an import that run a tool, as a failure names them (``step:tiles``).
Step = Literal["formats", "info", "merge", "convert", "query", "tiles"]


@dataclass
class _Runner:
    """Runs the tools of one import under its deadline and the memory limit; keeps the peak for the result."""

    limits: ImportLimits
    deadline: float
    beat: Callable[[float], None]
    peak_bytes: int = 0

    def run(self, args: Sequence[str], *, cwd: Path, step: Step, stdout: Path | None = None) -> str:
        """Run one tool; its standard error (at most 64 KB, for the class of a failure only), or :class:`ImportFailed`.

        A failure says in its detail at which ``step``, with which tool and exit status, and the class of the first GDAL
        error, never the message (A4b, probe of 17.12.2026). The memory is read from the first few milliseconds on, the
        time between two reads doubling up to :data:`_POLL_S`: a short tool counts towards the peak, too.
        """
        errors = cwd / ".tool-stderr"
        out = stdout if stdout is not None else Path(os.devnull)
        last_beat = time.monotonic()
        poll = _FIRST_POLL_S
        try:
            with out.open("wb") as out_file, errors.open("wb") as error_file:
                process = subprocess.Popen(  # noqa: S603 - the arguments are ours, the paths local
                    list(args), cwd=cwd, stdout=out_file, stderr=error_file, stdin=subprocess.DEVNULL,
                    env=_tool_environment(cwd),
                )
                try:
                    while process.poll() is None:
                        time.sleep(poll)
                        poll = min(poll * 2, _POLL_S)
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
            raise ImportFailed(_tool_failure(text), _failure_detail(step, args[0], process.returncode, text))
        return text


#: The class of a GDAL error (``CPLErrorNum``) at the start of its line; the message after it is never kept.
_GDAL_ERROR = re.compile(r"^ERROR ([0-9]{1,3}):(.*)$", re.MULTILINE)
_TOOL_NAME = re.compile(r"[^a-z0-9.+-]")
#: What the first GDAL error is about, from words of its message; only the fixed name on the right is kept. `ERROR 1`
#: (CPLE_AppDefined) is the class of nearly every error of a driver and tells nothing alone (A4b, probe of 17.12.2026).
_CAUSES = (
    ("null geometry", "null-geometry"),
    ("geometry type", "geometry-type"),
    ("utf-8", "encoding"),
    ("utf8", "encoding"),
    ("encoding", "encoding"),
    ("field", "field"),
)


def _failure_detail(step: Step, tool: str, status: int, text: str) -> tuple[str, ...]:
    """Where a tool failed, as details of the failure: the step, the name of the tool, its exit status, the class of
    its first GDAL error and, where its words name one, what that error is about."""
    name = _TOOL_NAME.sub("", Path(tool).name.lower())[:32] or "tool"
    detail = (f"step:{step}", f"tool:{name}", f"exit:{status}")
    found = _GDAL_ERROR.search(text)
    if found is None:
        return detail
    words = found.group(2).lower()
    cause = next((known for said, known in _CAUSES if said in words), None)
    return (*detail, f"gdal:{found.group(1)}", *((f"cause:{cause}",) if cause else ()))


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


#: The kinds of geometry in the order they are drawn and listed, and the multi type each is written as.
_MULTI = {"point": "MULTIPOINT", "line": "MULTILINESTRING", "polygon": "MULTIPOLYGON"}


def _kind(geometry_type: str) -> str | None:
    """``point``, ``line`` or ``polygon`` of an OGR geometry type; ``None`` for another (unknown, a collection)."""
    return _FAMILIES.get(re.sub(r"(25d| z| m| zm)$", "", geometry_type.strip().lower()).replace(" ", ""))


def _family(geometry_type: str) -> str:
    """``point``, ``line`` or ``polygon`` from an OGR geometry type; another (mixed, a collection) stays listed."""
    family = _kind(geometry_type)
    if family is None:
        raise ImportFailed("geometry_mixed")
    return family


def _families(runner: _Runner, tools: Tools, workdir: Path, path: Path, name: str, declared: str) -> list[str]:
    """The kinds of geometry of a layer, in the order of :data:`_MULTI`: the one it declares, else those its features
    have (A24b F13). A collection in a feature is ``geometry_mixed``; a layer of no geometry at all names none."""
    if (kind := _kind(declared)) is not None:
        return [kind]
    rows = _query(runner, tools, workdir, f"SELECT DISTINCT OGR_GEOMETRY AS g FROM {_quote(name)}",
                  source=str(path.relative_to(workdir)), dialect="OGRSQL")
    found: set[str] = set()
    for row in rows:
        text = (row.get("g") or "").strip()
        if text and text.upper() != "NONE":
            found.add(_family(text))
    return [kind for kind in _MULTI if kind in found]


#: The driver a file is read with, by the extension the content called for (``-if``): never the one GDAL would guess.
_DRIVERS = {
    ".shp": ("ESRI Shapefile",),
    ".gpkg": ("GPKG",),
    ".geojson": ("GeoJSON",),
    ".kml": ("LIBKML", "KML"),
    ".fgb": ("FlatGeobuf",),
    ".gml": ("GML",),
    ".parquet": ("Parquet",),
    ".gdb": ("OpenFileGDB",),
}


def _input_drivers(path: Path) -> list[str]:
    """``-if`` for each driver that may read ``path``."""
    return [argument for driver in _DRIVERS[path.suffix] for argument in ("-if", driver)]


def _has_driver(runner: _Runner, tools: Tools, workdir: Path, name: str) -> bool:
    """Whether the GDAL of the tools has the driver ``name`` (Debian builds it without Parquet, A4 F1)."""
    out = workdir / ".formats.txt"
    runner.run([tools.ogrinfo, "--formats"], cwd=workdir, step="formats", stdout=out)
    try:
        return any(line.strip().startswith(f"{name} ") for line in out.read_text(errors="replace").splitlines())
    finally:
        out.unlink(missing_ok=True)


def _info(runner: _Runner, tools: Tools, path: Path, workdir: Path) -> dict[str, Any]:
    """``ogrinfo -json -so`` of a file with its one driver: its layers with count, extent, CRS and fields."""
    out = workdir / ".info.json"
    runner.run([tools.ogrinfo, "-json", "-so", "-ro", *_input_drivers(path), str(path)], cwd=workdir, step="info",
               stdout=out)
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


def _query(
    runner: _Runner, tools: Tools, workdir: Path, sql: str, *, source: str = DATA_NAME, dialect: str = "SQLite"
) -> list[dict[str, str]]:
    """Rows of an SQLite query (or one of ``dialect``) on ``data.fgb`` (or ``source``), through ``ogr2ogr`` as CSV."""
    out = workdir / ".query.csv"
    runner.run([tools.ogr2ogr, "-f", "CSV", str(out), source, *_input_drivers(Path(source)), "-dialect", dialect,
                "-sql", sql], cwd=workdir, step="query")
    try:
        with out.open(encoding="utf-8", errors="replace", newline="") as file:
            return list(csv.DictReader(file))
    except OSError:
        raise ImportFailed("tool_failed", ("step:query",)) from None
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
    that passes its schema; no cluster at 0°/0°. The tiles found are named with their place and hash for the read-back.

    The three tiles are those at the centre and the corners of the extent. Where they hold nothing, the tiles of the
    same zoom within the extent that the archive holds are read, nearest to the centre first: features in two places
    leave the centre and the corners empty (A4b, probe of 17.12.2026)."""
    tiles: list[dict[str, Any]] = []
    if validate_style(style):
        return {"outcome": "failed", "check_reason": "style_invalid", "readback": tiles}
    if max(abs(value) for value in bounds) < _NULL_ISLAND_DEGREES:
        return {"outcome": "failed", "check_reason": "null_island", "readback": tiles}
    try:
        reader = PMTilesReader(file_reader(workdir / TILES_NAME))
        header = reader.header
        if header.tile_compression not in (COMPRESSION_NONE, COMPRESSION_GZIP):
            return {"outcome": "failed", "check_reason": "invalid_tile", "readback": tiles}
        chosen = check_tiles(
            bounds, outside_degrees=_OUTSIDE_DEGREES, min_zoom=header.min_zoom, max_zoom=header.max_zoom
        )
        inside = chosen.inside if chosen is not None else (Tile(header.min_zoom, 0, 0),)
        features = _read_tiles(reader, inside, tiles)
        if features == 0:
            features = _read_tiles(reader, _held_within(reader, inside), tiles)
    except (PMTilesError, MvtError, OSError, EOFError, ValueError):
        return {"outcome": "failed", "check_reason": "invalid_tile", "readback": []}
    if features == 0:
        return {"outcome": "failed", "check_reason": "empty", "readback": tiles}
    return {"outcome": "passed", "check_reason": "ok", "readback": tiles}


#: At most this many places of tiles are looked up when the three tiles of the check hold nothing.
_SEARCH_TILES = 4096


def _read_tiles(reader: PMTilesReader, chosen: Sequence[Tile], tiles: list[dict[str, Any]]) -> int:
    """The features of the layer in those of ``chosen`` the archive holds; each tile read is added to ``tiles``."""
    features = 0
    for tile in chosen:
        place = reader.locate(tile.z, tile.x, tile.y)
        if place is None:
            continue
        stored = reader.tile(tile.z, tile.x, tile.y) or b""
        # `summarise` unpacks a gzip tile itself, with a cap on its size.
        features += sum(layer.features for layer in summarise(stored) if layer.name == LAYER)
        tiles.append({"z": tile.z, "x": tile.x, "y": tile.y, "offset": place[0], "length": place[1],
                      "sha256": hashlib.sha256(stored).hexdigest()})
    return features


def _held_within(reader: PMTilesReader, inside: Sequence[Tile]) -> list[Tile]:
    """Up to three tiles the archive holds in the box of ``inside`` (centre, south-west and north-east corner at one
    zoom), nearest to the centre first and other than those; at most :data:`_SEARCH_TILES` are looked up."""
    centre, z = inside[0], inside[0].z
    xs, ys = [tile.x for tile in inside], [tile.y for tile in inside]
    places = sorted(
        ((x, y) for x in range(min(xs), max(xs) + 1) for y in range(min(ys), max(ys) + 1)),
        key=lambda place: (abs(place[0] - centre.x) + abs(place[1] - centre.y), place),
    )[:_SEARCH_TILES]
    held = (Tile(z, x, y) for x, y in places if Tile(z, x, y) not in inside and reader.locate(z, x, y) is not None)
    return list(itertools.islice(held, 3))


# --- the pages of a feature service (A4b) -----------------------------------------------------------------------------

#: The profile whose ``source`` is a feature service.
SERVICE = "vector-service"
#: What the import asks a feature service for; GeoJSON or GML of a WFS comes by ``OUTPUTFORMAT``.
_ACCEPT = "application/geo+json, application/json;q=0.9, application/gml+xml;q=0.8, */*;q=0.5"
_GML_IDS = ("{http://www.opengis.net/gml/3.2}id", "{http://www.opengis.net/gml}id", "fid")
_PAGES_NAME = "pages.gpkg"
#: The FID column of the GeoPackage of a block (:func:`_merge_block`).
_BLOCK_FID = "earthx_fid"
#: The largest answer to ``RESULTTYPE=hits`` (a collection without members).
MAX_HITS_BYTES = 1024**2
#: The parameters that name the types of a WFS request (2.0, 1.1).
_NAME_KEYS = ("typenames", "typename")
#: A type of a block without pages is read in one answer only up to this many features: ``PAGE_MAX`` of the probe
#: (``discovery.feature_capabilities``, which `processing` may not import; a test holds the two together).
ONE_ANSWER_MAX = 5_000
#: The column that names the type of each feature of a block, and the longest label it takes from ``job.json``.
TYPE_COLUMN = "earthx_type"
MAX_LABEL_CHARS = 200
#: The most types of a block (``MAX_WHOLE_TYPES`` of the probe, held together by a test): all are counted for its style.
MAX_BLOCK_TYPES = 25


class Pages(Protocol):
    """What the core asks of a session of pages (:class:`~earthx.readers.vector_source.PageSession` behind
    :func:`gateway_pages`): a small answer and a page into a file; a refusal is an :class:`ImportFailed`."""

    def __enter__(self) -> Pages: ...

    def __exit__(self, *_: object) -> None: ...

    def get(self, url: str) -> tuple[int, bytes]: ...

    def download(self, url: str, target: Path, *, max_bytes: int) -> Any: ...


@dataclass(frozen=True, slots=True)
class _Page:
    """What one page holds: its features, the ids it names (``None`` for a feature without one), the number of the
    whole collection where the page names one, and the ``next`` link of OGC API Features."""

    features: int
    ids: tuple[str | None, ...]
    json: bool
    matched: int | None = None
    next: str | None = None


def _whole(value: object) -> int | None:
    text = str(value).strip() if isinstance(value, (int, str)) and not isinstance(value, bool) else ""
    return int(text) if text.isascii() and text.isdigit() and len(text) <= 12 else None


def _local(tag: object) -> str:
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _read_gml(path: Path) -> _Page:
    """Count the features of a GML page (``wfs:member``, ``gml:featureMember``, the children of ``gml:featureMembers``)
    and read their ids, streaming, with ``defusedxml``: a document type, an entity or an external reference fails as
    ``format_error`` with ``head:doctype``. An exception of the service, or another root, is ``format_error``."""
    ids: list[str | None] = []
    stack: list[str] = []
    matched: int | None = None
    try:
        for event, element in DefusedET.iterparse(str(path), events=("start", "end"), forbid_dtd=True):
            name = _local(element.tag)
            if event == "start":
                if not stack:
                    if name != "FeatureCollection":
                        raise ImportFailed("format_error", ("head:" + ("exception" if "Exception" in name else "xml"),))
                    matched = _whole(element.get("numberMatched") or element.get("numberOfFeatures"))
                if len(stack) == 2 and stack[1] in ("member", "featureMember", "featureMembers"):
                    ids.append(next((str(element.get(key)) for key in _GML_IDS if element.get(key)), None))
                stack.append(name)
            else:
                stack.pop()
                if len(stack) <= 2:
                    element.clear()
    except DefusedXmlException:
        raise ImportFailed("format_error", ("head:doctype",)) from None
    except (DefusedET.ParseError, ValueError, OSError):
        raise ImportFailed("format_error", ("head:xml",)) from None
    return _Page(len(ids), tuple(ids), False, matched)


#: The geometries of GeoJSON, as the type of a whole answer (A24b F15).
_JSON_GEOMETRIES = frozenset({"Point", "MultiPoint", "LineString", "MultiLineString", "Polygon", "MultiPolygon",
                              "GeometryCollection"})
#: Keys of an answer that reports an error instead of features.
_JSON_ERRORS = frozenset({"exception", "exceptions", "error", "errors", "exceptionreport"})


def _json_kind(document: object) -> str:
    """What a JSON answer that is no page of features is (A24b F15), never what it says: ``no-object``, ``feature``,
    ``geometry``, ``exception``, ``no-features`` (a collection without a list) or ``other-type``."""
    if not isinstance(document, dict):
        return "no-object"
    kind = document.get("type")
    if kind == "Feature":
        return "feature"
    if kind in _JSON_GEOMETRIES:
        return "geometry"
    if {str(key).lower() for key in document} & _JSON_ERRORS:
        return "exception"
    return "no-features" if kind == "FeatureCollection" else "other-type"


def _answer_facts(facts: object, size: int) -> tuple[str, ...]:
    """The media type and the size of an answer as details: a media type of other characters is ``other``."""
    media = getattr(facts, "content_type", None)
    shown = media if isinstance(media, str) and re.fullmatch(r"(?!/)(?!.*//)[a-z0-9.+/-]{1,32}", media) else "other"
    return (f"ctype:{shown}" if media else "ctype:none", f"size:{size}")


def _read_json(path: Path) -> _Page:
    """Count the features of a GeoJSON page and read their ids, ``numberMatched`` and the ``next`` link. An answer that
    is no collection of features names its kind (:func:`_json_kind`)."""
    try:
        document = json.loads(path.read_bytes())
    except (ValueError, UnicodeDecodeError, RecursionError, OSError):
        raise ImportFailed("format_error", ("head:json", "json:invalid")) from None
    features = document.get("features") if isinstance(document, dict) else None
    if not isinstance(features, list) or document.get("type") != "FeatureCollection":
        raise ImportFailed("format_error", ("head:json", f"json:{_json_kind(document)}"))
    ids = tuple(str(f["id"]) if isinstance(f, dict) and isinstance(f.get("id"), (str, int)) else None for f in features)
    links = document.get("links")
    nexts = [link for link in links if isinstance(link, dict) and link.get("rel") == "next"
             and isinstance(link.get("href"), str)] if isinstance(links, list) else []
    # A `next` of another media type (HTML of the same page) only where no GeoJSON one is named.
    nexts.sort(key=lambda link: str(link.get("type") or "application/geo+json") not in (
        "application/geo+json", "application/json"))
    return _Page(len(features), ids, True, _whole(document.get("numberMatched", document.get("totalFeatures"))),
                 str(nexts[0]["href"]).strip() if nexts else None)


def _read_page(path: Path) -> _Page:
    with path.open("rb") as file:
        head = file.read(1024).lstrip(b"\xef\xbb\xbf \t\r\n")
    if head[:1] == b"<":
        if b"<!DOCTYPE" in head.upper() or b"<!ENTITY" in head.upper():
            raise ImportFailed("format_error", ("head:doctype",))
        return _read_gml(path)
    if head[:1] == b"{":
        return _read_json(path)
    raise ImportFailed("format_error", (f"head:{_head_kind(head)}",))


def _page_url(source: str, offset: int) -> str:
    """The address of the page at ``offset``: ``source`` with ``STARTINDEX`` (WFS 2.0)."""
    base, pairs = split_query(source)
    return with_query(base, [(k, v) for k, v in pairs if k.lower() != "startindex"], {"STARTINDEX": str(offset)})


def _hits_url(source: str) -> str:
    """The number of a WFS: ``source`` without format and size, with ``RESULTTYPE=hits`` (answered as GML)."""
    base, pairs = split_query(source)
    keep = [(k, v) for k, v in pairs if k.lower() not in ("outputformat", "count", "maxfeatures", "startindex")]
    return with_query(base, keep, {"RESULTTYPE": "hits"})


def _count_of(source: str) -> int | None:
    """``COUNT`` of the address: the size of a page, where the service pages (the probe left it out otherwise)."""
    return next((_whole(value) for key, value in split_query(source)[1] if key.lower() == "count"), None)


def _matched(session: Pages, source: str) -> int | None:
    """The number of a WFS, ``None`` where it names none. A refusal of the number that says nothing about the pages (a
    ``4xx``, an answer above its bytes) is no number, as in the probe; one of the host (``5xx``, ``429``, robots, no
    connection) ends the import."""
    try:
        status, body = session.get(_hits_url(source))
    except ImportFailed as failed:
        if failed.code == "too_large" or (failed.code.startswith("http_4") and failed.code != "http_429"):
            return None
        raise
    if status != 200:
        return None
    try:
        root = DefusedET.fromstring(body, forbid_dtd=True)
    except (DefusedET.ParseError, DefusedXmlException, ValueError):
        return None
    if _local(root.tag) != "FeatureCollection":
        return None
    return _whole(root.get("numberMatched") or root.get("numberOfFeatures"))


class _Read(NamedTuple):
    """What the pages of a feature service gave: the files with features, their bytes, the number the service named, the
    features read, whether the pages ended on a full page without a next one being asked (OGC API Features without a
    ``next`` link; where the service names no number, that is a server's limit), and the pages asked for."""

    files: list[Path]
    bytes: int
    matched: int | None
    features: int
    cut: bool
    pages: int


def _counts(**values: int | None) -> tuple[str, ...]:
    """The numbers of an import as details (``pages:12``, ``read:1200``, ``matched:1200``, ``dup:2``, ``dropped:5``): what
    the report of the harvest counts per host (A4b F14, F16); a number that is not known stays out."""
    return tuple(f"{name}:{value}" for name, value in values.items() if value is not None)


@dataclass(slots=True)
class _Spent:
    """What the pages of one import took so far, over all types of a block, whose limits hold for the sum (A24b §10.3)."""

    pages: int = 0
    features: int = 0
    bytes: int = 0


def _service_pages(
    source: str, folder: Path, session: Pages, limits: ImportLimits, *, deadline: float, beat: Callable[[float], None],
    spent: _Spent | None = None, block: bool = False,
) -> _Read:
    """Fetch the pages of a feature service into ``folder`` (:class:`_Read`). A feature that comes twice ends the
    pages as ``paging_unstable``, with the numbers up to there as details: more pages would only ask the provider for
    what cannot be used. ``spent``: what the types of the block before took of the limits. ``block``: one type of a block
    (A24b §10.7), whose probe asked for no number: without pages it needs a number of at most :data:`ONE_ANSWER_MAX` and
    an answer that holds it all (else ``paging_missing``). A page that is no page (``format_error``) names the media type
    and size of the answer too, never its content (A24b F15)."""
    spent = spent if spent is not None else _Spent()
    oapif = "request=getfeature" not in source.lower()
    page_size = _count_of(source) if not oapif else next(
        (_whole(value) for key, value in split_query(source)[1] if key.lower() == "limit"), None)
    matched = None if oapif else _matched(session, source)
    if matched is not None and spent.features + matched > limits.max_service_features:
        raise ImportFailed("too_many")
    if block and not oapif and not page_size and (matched is None or matched > ONE_ANSWER_MAX):
        raise ImportFailed("paging_missing", _counts(matched=matched))
    folder.mkdir(parents=True, exist_ok=True)
    files: list[Path] = []
    seen: set[str] = set()
    total_bytes = features = 0
    url: str | None = _page_url(source, 0) if (page_size and not oapif) else source
    number = 0
    cut = False
    while url is not None:
        number += 1
        if spent.pages + number > limits.max_pages:
            raise ImportFailed("too_many")
        if time.monotonic() > deadline:
            raise ImportFailed("time_limit")
        target = folder / f"page-{number:05d}.part"
        budget = min(limits.max_page_bytes, limits.max_source_bytes - spent.bytes - total_bytes)
        if budget <= 0:
            raise ImportFailed("too_large")
        facts = session.download(url, target, max_bytes=budget)
        total_bytes += target.stat().st_size
        try:
            page = _read_page(target)
        except ImportFailed as failed:
            if failed.code != "format_error":
                raise
            raise ImportFailed("format_error", (*failed.detail, *_answer_facts(facts, target.stat().st_size))) from None
        beat(0.0)
        if oapif and number == 1:
            matched = page.matched
            if matched is not None and spent.features + matched > limits.max_service_features:
                raise ImportFailed("too_many")
        twice = 0
        for found in page.ids:
            if found is not None:
                twice += found in seen
                seen.add(found)
        if twice:
            raise ImportFailed("paging_unstable", _counts(
                pages=number, read=features + page.features, matched=matched, dup=twice))
        features += page.features
        if spent.features + features > limits.max_service_features:
            raise ImportFailed("too_many")
        if page.features:
            files.append(target.rename(target.with_suffix(".json" if page.json else ".gml")))
        else:
            target.unlink()
        if oapif:
            url = page.next if page.features else None
            cut = url is None and bool(page_size) and page.features >= (page_size or 0)
        elif page_size and page.features >= page_size and (matched is None or features < matched):
            url = _page_url(source, features)
        else:
            url = None
    if block and not oapif and not page_size and matched is not None and features < matched:
        raise ImportFailed("paging_missing", _counts(read=features, matched=matched))
    spent.pages, spent.features, spent.bytes = spent.pages + number, spent.features + features, spent.bytes + total_bytes
    return _Read(files, total_bytes, matched, features, cut, number)


def _complete(matched: int | None, features: int, cut: bool, pages: int = 0, *, empty: bool = False) -> None:
    """The pages are the whole collection (§4.3): as many features as the service named; where it named none, an end on
    a full page without a next one is taken for a limit of the server that cut the rest off silently (``truncated``). A
    full page followed by an empty one shows that the service pages. A failure names the pages and the features read
    and, where the service named it, the number (:func:`_counts`): the gap or the surplus is their difference.
    ``empty``: one type of a block, which may have no features where the service names none or ``0``; one that names
    more is a gap like any other."""
    if features <= 0:
        if empty and not cut and not matched:
            return
        if not empty or not matched:
            raise ImportFailed("no_features")
    if matched is not None:
        if features != matched:
            raise ImportFailed("paging_unstable", _counts(pages=pages, read=features, matched=matched))
    elif cut:
        raise ImportFailed("truncated", _counts(pages=pages, read=features))


def _merge(
    runner: _Runner, tools: Tools, workdir: Path, pages: Sequence[Path], *, append: bool = False, fid: str | None = None
) -> Path:
    """The pages into one GeoPackage, appended in order with every field any page has; read with their one driver.
    ``append``: the GeoPackage holds pages already (an earlier type of a block); ``fid``: the name of its FID column
    where it is created."""
    target = workdir / _PAGES_NAME
    for index, page in enumerate(pages):
        driver = ("-if", "GeoJSON") if page.suffix == ".json" else ("-if", "GML", "-oo", "DOWNLOAD_SCHEMA=NO")
        # A layer of any geometry: a page of points and one of areas may follow each other (A24b F13).
        arguments = [tools.ogr2ogr, "-f", "GPKG", *driver, "-nln", LAYER, "-nlt", "GEOMETRY"]
        if index or append:
            arguments += ["-append", "-addfields"]
        elif fid:
            arguments += ["-lco", f"FID={fid}"]
        runner.run([*arguments, _PAGES_NAME, str(page.relative_to(workdir))], cwd=workdir, step="merge")
        page.unlink()
    return target


def _block_types(source: str) -> list[str]:
    """The names of a block of all types of a WFS (A24b): those in ``TYPENAMES`` (``TYPENAME`` in 1.1) where it names
    more than one; ``[]`` for one type and for OGC API Features."""
    for key, value in split_query(source)[1]:
        if key.lower() in _NAME_KEYS:
            names = [name.strip() for name in unquote_value(value).split(",")]
            return names if len(names) > 1 else []
    return []


def _type_source(source: str, name: str) -> str:
    """``source`` asking for the one type ``name``: the list of a block never goes to the service (F10)."""
    base, pairs = split_query(source)
    key = next(key for key, _ in pairs if key.lower() in _NAME_KEYS)
    return with_query(base, [(k, v) for k, v in pairs if k.lower() not in _NAME_KEYS], {key: name})


def _label(types: object, name: str) -> str:
    """The label of type ``name`` from ``types`` of ``job.json``: printable text of at most :data:`MAX_LABEL_CHARS`,
    else the local name."""
    label = types.get(name) if isinstance(types, dict) else None
    if isinstance(label, str) and 0 < len(label.strip()) <= MAX_LABEL_CHARS and label.isprintable():
        return label.strip()
    return name.split(":")[-1]


def _gpkg_sql(runner: _Runner, tools: Tools, workdir: Path, sql: str) -> None:
    """A statement on the GeoPackage of the pages."""
    runner.run([tools.ogrinfo, "-q", "-if", "GPKG", _PAGES_NAME, "-sql", sql], cwd=workdir, step="merge")


def _merge_block(
    runner: _Runner, tools: Tools, workdir: Path, groups: Sequence[tuple[str, Sequence[Path]]]
) -> Path:
    """The pages of each type of a block into one GeoPackage, in order, and the label of each type into
    :data:`TYPE_COLUMN` of the features it added (by their FID; a column of that name in the source is overwritten).

    The FID column is :data:`_BLOCK_FID`: a GeoPackage takes an integer field ``fid`` of the source as its FID, so two
    types each counting their ``fid`` from 1 would collide; under another name it stays a field like any other."""
    target = workdir / _PAGES_NAME
    column = False
    for label, pages in groups:
        if not pages:
            continue
        before = int(_query(runner, tools, workdir, f"SELECT coalesce(max({_BLOCK_FID}), 0) AS m FROM {LAYER}",
                            source=_PAGES_NAME)[0]["m"]) if column else 0
        _merge(runner, tools, workdir, pages, append=column, fid=_BLOCK_FID)
        if not column:
            fields = _the_layer(_info(runner, tools, target, workdir)).get("fields") or []
            if not any(isinstance(f, dict) and str(f.get("name")).lower() == TYPE_COLUMN for f in fields):
                _gpkg_sql(runner, tools, workdir, f"ALTER TABLE {LAYER} ADD COLUMN {TYPE_COLUMN} TEXT")
            column = True
        literal = "'" + label.replace("'", "''") + "'"
        _gpkg_sql(runner, tools, workdir, f"UPDATE {LAYER} SET {TYPE_COLUMN} = {literal} WHERE {_BLOCK_FID} > {before}")
    return target


def _block_pages(
    url: str, names: Sequence[str], job: Mapping[str, Any], workdir: Path, session: Pages, limits: ImportLimits,
    runner: _Runner, beat: Callable[[float], None],
) -> tuple[list[tuple[str, list[Path]]], _Read, list[dict[str, int | None]]]:
    """The pages of each type of a block (:func:`_type_source`), each complete, within the limits of the sum: the files
    per label, the sum as one :class:`_Read`, and per type (by its place, never its name) its numbers for the trial."""
    spent = _Spent()
    groups: list[tuple[str, list[Path]]] = []
    per_type: list[dict[str, int | None]] = []
    matched: int | None = 0
    for index, name in enumerate(names):
        read = _service_pages(_type_source(url, name), workdir / "pages" / f"type-{index:02d}", session, limits,
                              deadline=runner.deadline, beat=beat, spent=spent, block=True)
        _complete(read.matched, read.features, read.cut, read.pages, empty=True)
        groups.append((_label(job.get("types"), name), read.files))
        per_type.append({"pages": read.pages, "read": read.features, "matched": read.matched})
        matched = None if matched is None or read.matched is None else matched + read.matched
    if spent.features <= 0:
        raise ImportFailed("no_features")
    return groups, _Read([], spent.bytes, matched, spent.features, False, spent.pages), per_type


class _GatewayPages:
    """A :class:`~earthx.readers.vector_source.PageSession` whose refusals end the import with their code, as those of
    :func:`gateway_fetch` do (a ``503`` is ``http_503``, robots ``robots`` with its rule, a ``next`` link to another host
    ``redirect_offhost``)."""

    def __init__(self, session: PageSession) -> None:
        self._session = session

    def __enter__(self) -> _GatewayPages:
        try:
            self._session.__enter__()
        except SourceFailed as failed:
            raise ImportFailed(failed.code, failed.detail) from None
        return self

    def __exit__(self, *_: object) -> None:
        self._session.__exit__(None, None, None)

    def get(self, url: str) -> tuple[int, bytes]:
        try:
            return self._session.get(url)
        except SourceFailed as failed:
            raise ImportFailed(failed.code, failed.detail) from None

    def download(self, url: str, target: Path, *, max_bytes: int) -> Any:
        try:
            return self._session.download(url, target, max_bytes=max_bytes)
        except SourceFailed as failed:
            raise ImportFailed(failed.code, failed.detail) from None


def gateway_pages(pacer: Pacer, max_hits_bytes: int = MAX_HITS_BYTES) -> Callable[[str], Pages]:
    """The session of pages of :func:`run_import` in the worker: one gateway for the host of the source, on its turn;
    every refusal of the gateway is an :class:`ImportFailed` with its code."""

    def open_pages(url: str) -> Pages:
        try:
            return _GatewayPages(PageSession(url, pacer=pacer, max_small_bytes=max_hits_bytes, accept=_ACCEPT))
        except SourceFailed as failed:
            raise ImportFailed(failed.code, failed.detail) from None

    return open_pages


def gateway_fetch(
    pacer: Pacer, *, max_crawl_delay: float = MAX_CRAWL_DELAY_S,
) -> Callable[[str, Path, int], tuple[int, str | None]]:
    """The ``fetch`` of :func:`run_import` in the worker: the file through ``gateway`` on the host's turn, which the
    supervisor keeps (:mod:`earthx.readers.vector_source`); `jobs` itself may not reach `readers`. ``max_crawl_delay``:
    the longest Crawl-delay a host may ask for (the pace of a map layer unless a table passes its own)."""

    def fetch(url: str, target: Path, max_bytes: int) -> tuple[int, str | None]:
        try:
            facts = fetch_source(url, target, max_bytes=max_bytes, pacer=pacer, max_crawl_delay=max_crawl_delay)
        except SourceFailed as failed:
            raise ImportFailed(failed.code, failed.detail) from None
        return facts.bytes, facts.content_type

    return fetch


def run_import(
    workdir: Path,
    *,
    fetch: Callable[[str, Path, int], int | tuple[int, str | None]],
    pages: Callable[[str], Pages] | None = None,
    beat: Callable[[float], None] = lambda _peak: None,
    limits: ImportLimits = ImportLimits(),  # noqa: B008 - frozen
    tools: Tools = Tools(),  # noqa: B008 - frozen
) -> dict[str, Any]:
    """Import the file or feature service ``job.json`` names; writes the files of the module doc and returns the result.

    ``fetch(url, target, max_bytes)`` puts the source on disk and returns its size (and its media type, which names a
    page instead of a file), or raises :class:`ImportFailed`. ``pages(url)`` opens the session of pages of a feature
    service (a context manager, :func:`gateway_pages`); without it a service fails as ``tool_missing``.
    ``beat(peak_mb)`` is called at least every few seconds while a tool runs, so that the worker sees the child live.
    """
    job = json.loads((workdir / JOB_NAME).read_text(encoding="utf-8"))
    dataset_id, url = str(job["dataset_id"]), str(job["source"])
    runner = _Runner(limits, time.monotonic() + limits.seconds, beat)
    counts: tuple[str, ...] = ()
    names: list[str] = []
    per_type: list[dict[str, int | None]] = []

    if job.get("profile") == SERVICE:
        if pages is None:
            raise ImportFailed("tool_missing")
        bound = job.get("max_pages")
        if isinstance(bound, int) and not isinstance(bound, bool) and 0 < bound < limits.max_pages:
            limits = replace(limits, max_pages=bound)  # a trial bounds its pages (A4b §10a); the worker never does
        names = _block_types(url)
        with pages(url) as session:
            if names:
                groups, read, per_type = _block_pages(url, names, job, workdir, session, limits, runner, beat)
            else:
                read = _service_pages(url, workdir / "pages", session, limits, deadline=runner.deadline, beat=beat)
        if names:
            path = _merge_block(runner, tools, workdir, groups)
        else:
            _complete(read.matched, read.features, read.cut, read.pages)
            path = _merge(runner, tools, workdir, read.files)
        source_bytes = read.bytes
        counts = _counts(pages=read.pages, read=read.features, matched=read.matched)
        if names:
            # A type without features is part of the block, but of neither its legend nor its colours (A24b F14).
            counts += _counts(types_empty=sum(not item["read"] for item in per_type))
        shutil.rmtree(workdir / "pages", ignore_errors=True)
    else:
        source = workdir / "source.bin"
        fetched = fetch(url, source, limits.max_source_bytes)
        source_bytes, content_type = fetched if isinstance(fetched, tuple) else (fetched, None)
        kind = _sniff(source, content_type)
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
    if names:
        # The type of each feature is the point of a block (A24b): it never falls to the limit of columns.
        fields.sort(key=lambda field: field != TYPE_COLUMN)
    # `-select` takes a list with commas; a name with a comma in it cannot be named and stays out.
    selected = [name for name in fields if "," not in name][: limits.max_columns]
    columns_dropped = len(fields) - len(selected)
    has_crs = bool(layer["geometryFields"][0].get("coordinateSystem"))
    declared = str(layer["geometryFields"][0].get("type") or "")
    families = _families(runner, tools, workdir, path, name, declared)
    # Arcs (a `gml:Arc` of a WFS, curves of a GeoPackage) become segments: `tippecanoe` reads no curve of a FlatGeobuf.
    # A layer that declares no kind but holds one is written as that kind; one of several kinds as a layer of any.
    shape = (["-nlt", _MULTI[families[0]]] if len(families) == 1 and _kind(declared) is None
             else ["-nlt", "CONVERT_TO_LINEAR", "-nlt", "PROMOTE_TO_MULTI"])
    arguments = [tools.ogr2ogr, "-f", "FlatGeobuf", *_input_drivers(path), DATA_NAME, str(path.relative_to(workdir))]
    translate = ["-nln", LAYER, "-t_srs", "EPSG:4326", "-dim", "XY", *shape]
    if not has_crs:
        # Without a CRS only coordinates in degrees are taken as EPSG:4326 (GeoJSON, abort rule 11 for the rest).
        _bounds(layer)
        translate += ["-s_srs", "EPSG:4326"]
    without_geometry = False
    try:
        select = ["-select", ",".join(selected)] if len(selected) < len(fields) else []
        runner.run([*arguments, name, *translate, *select], cwd=workdir, step="convert")
    except ImportFailed as failed:
        if "cause:null-geometry" not in failed.detail:
            raise
        # F16 and F19 (Otto, 17.12. and 18.12.2026): a feature without a geometry (null or empty) is dropped and
        # counted, in a service and in a file; FlatGeobuf takes none. The import goes on with those that have one:
        # `-skipfailures` skips the features the driver refuses, and what is missing in the result is counted. Only
        # after the failure, so that a source without such features is read once. (An SQL filter on the geometry does
        # not catch empty geometries.)
        (workdir / DATA_NAME).unlink(missing_ok=True)
        runner.run([*arguments, name, *translate, *select, "-skipfailures"], cwd=workdir, step="convert")
        without_geometry = True
    if path.is_dir():
        shutil.rmtree(path, ignore_errors=True)  # a FileGDB is a folder
    else:
        path.unlink(missing_ok=True)
    shutil.rmtree(workdir / "unpacked", ignore_errors=True)
    (workdir / "nested.zip").unlink(missing_ok=True)

    data = _the_layer(_info(runner, tools, workdir / DATA_NAME, workdir))
    features = int(data.get("featureCount") or 0)
    if without_geometry:
        total = layer.get("featureCount")
        counts += _counts(dropped=max(0, total - features) if isinstance(total, int) and not isinstance(total, bool)
                          else None)
    if features <= 0:
        # Where every feature lacked a geometry, the layer has none, as one without a geometry field does (F19).
        raise ImportFailed("no_geometry" if without_geometry else "no_features", counts)
    if features > limits.max_features:
        raise ImportFailed("too_many")
    geometry = (families[0] if len(families) == 1 else "mixed") if families \
        else _family(str(data["geometryFields"][0].get("type") or ""))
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
    # A block is coloured by the type of each feature, all its types counted (A24b F16); other columns are not asked.
    named = [name for name in texts if name.lower() in CLASS_NAMES and name not in long_columns]
    others = [name for name in texts if name not in named and name not in long_columns]
    candidates = [TYPE_COLUMN] if names else (named + others)[:_CLASS_CANDIDATES]
    counted = []
    for name in candidates:
        rows = _query(runner, tools, workdir, f"SELECT {_quote(name)} AS v, count(*) AS c FROM {LAYER} "
                      f"WHERE {_quote(name)} IS NOT NULL AND {_quote(name)} <> '' GROUP BY {_quote(name)} "
                      f"ORDER BY c DESC LIMIT {(MAX_BLOCK_TYPES if names else MAX_CLASSES) + 1}")
        counted.append(ColumnValues(name, {row.get("v", ""): int(row.get("c") or 0) for row in rows}))
    style = auto_style(dataset_id, geometry, counted, features, layer=LAYER, class_column=TYPE_COLUMN if names else None)
    (workdir / STYLE_NAME).write_text(json.dumps(style, ensure_ascii=False), encoding="utf-8")
    beat(runner.peak_bytes / 1024**2)

    # `-t .`: its temporary files go into the work directory, whose free space the worker checked.
    arguments = [tools.tippecanoe, "-q", "--force", "-t", ".", "-o", TILES_NAME, "-l", LAYER, "-Z0",
                 f"-z{limits.max_zoom}", "--drop-densest-as-needed"]
    for name in long_columns:
        arguments += ["-x", name]
    inputs = [DATA_NAME]
    if len(families) > 1:
        # `tippecanoe` reads a FlatGeobuf of one kind of geometry only: one file per kind, all into the one layer.
        # `PROMOTE_TO_MULTI` made every feature of `data.fgb` a MULTI* of its family, so the parts hold all of them.
        inputs = [f"part-{kind}.fgb" for kind in families]
        for kind, part in zip(families, inputs, strict=True):
            runner.run([tools.ogr2ogr, "-f", "FlatGeobuf", part, DATA_NAME, "-nln", LAYER, "-where",
                        f"OGR_GEOMETRY = '{_MULTI[kind]}'", "-nlt", _MULTI[kind]], cwd=workdir, step="convert")
    runner.run([*arguments, *inputs], cwd=workdir, step="tiles")
    for part in inputs if len(families) > 1 else ():
        (workdir / part).unlink(missing_ok=True)

    try:
        header = PMTilesReader(file_reader(workdir / TILES_NAME)).header
    except (PMTilesError, OSError):
        raise ImportFailed("tool_failed", ("step:header",)) from None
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
        "tiles": header.addressed_tiles,
        "peak_mb": round(runner.peak_bytes / 1024**2, 1),
        "detail": list(counts),
        **({"types": per_type} if names else {}),
    }
    (workdir / RESULT_NAME).write_text(json.dumps(result), encoding="utf-8")
    return result

