"""The core of a raster copy or direct read of the display way (A14, docs/plans/anzeige/a14-raster-dateien.md §4, §5.4, §7.1).

Runs in the child of the worker (B9): no database, no object store. ``job.json`` in the work directory names the file and
the way the probe chose; the caller hands in how to fetch it and how to open it in place (both through ``gateway``). What
it leaves:

* ``convert``: ``data.tif``, a lossless COG (same values, data type, CRS and nodata; DEFLATE, tiles of 512, overviews),
  ``look.json`` (the standard look, §7.1) and ``result.json``; the source is deleted once the copy is written;
* ``direct``: ``result.json`` only; the file is read where it lies and nothing is written.

``result.json`` holds the verdict of the check on values (§5.4: three tiles, then up to nine tiles under those that show
something in each of two deeper zoom levels, as the check of A3b), the extent in EPSG:4326 (the step compares it with the
entry's, as ``discovery.display_vector.share_inside`` does), the columns of ``earthx_display_raster`` (migration 050),
the numbers of the run and, for a copy, three byte ranges of ``data.tif`` with their hashes for the read-back after the
upload.

**The file is read by GDAL of the rasterio wheel, in this process**, opened through ``readers`` (:func:`~earthx.readers.cog.
open_file`) with one driver named by the file's first bytes (never the one GDAL would guess, so a VRT behind a ``.tif`` is
``format_unknown``); the path of a file on disk comes from :func:`~earthx.readers.cog.local_path`. While a local file is read, GDAL runs
with every way out closed: a dead proxy, no retry and no ``/vsicurl/`` extension allowed, so that nothing inside a file
can reach the network (plan §2.3). A direct read goes through ``open_remote``, which clears the address first
(:func:`gateway_open`, KLAERUNGEN B8).

Every failure is a :class:`RasterFailed` with a short code; nothing here logs or returns an address, a file name or a
hash of an address.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import shutil
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import numpy as np
import rasterio
import rasterio.shutil
from rasterio.enums import ColorInterp
from rasterio.warp import transform as warp_transform
from rasterio.warp import transform_bounds
from rio_tiler.errors import TileOutsideBounds

from earthx.catalog.display_tiles import Tile
from earthx.readers.access import counting_gdal_lines, read_access_for
from earthx.readers.cog import AssetPath, CogReader, asset_host, asset_path, local_path, open_file, source_address_key
from earthx.readers.errors import AssetRejected
from earthx.readers.failures import address_failure, connection_failure_kind, retry_after, source_failure_kind
from earthx.readers.vector_source import Pacer, SourceFailed, fetch_source

__all__ = [
    "ALLOWED_DRIVERS",
    "DATA_NAME",
    "JOB_NAME",
    "LOOK_NAME",
    "RESULT_NAME",
    "SOURCE_NAME",
    "RasterFailed",
    "RasterLimits",
    "gateway_fetch",
    "gateway_open",
    "run_convert",
]

JOB_NAME, RESULT_NAME, LOOK_NAME = "job.json", "result.json", "look.json"
DATA_NAME, SOURCE_NAME = "data.tif", "source"
#: The drivers a file may be read with (A14 §4.1); ``COG`` is a way of writing, GDAL reads the file with ``GTiff``.
ALLOWED_DRIVERS = ("GTiff", "COG", "JP2OpenJPEG", "AAIGrid", "HFA")
#: At most this many distinct whole values make a class raster (§7.1) and let the overviews take the most frequent value.
MAX_CLASSES = 64
#: A tile counts as showing something where at least this share of its pixels is valid (``min_cover_share``, §5.4).
MIN_COVER_SHARE = 0.005
#: The most a value of the standard look is read from: the coarsest overview is the one that is about this wide.
_LOOK_PX = 1024
_TILE_PX = 256
#: The last zoom level of the check and of a block (migration 049: 0–24).
_MAX_ZOOM = 24
#: The header range of the read-back, the first bytes of the file with its directories.
_HEADER_BYTES = 16384
_BLOCK_SIZE = 512
_METRES_PER_PIXEL_Z0 = 156543.03392804097
_JOB_FORMAT = re.compile(r"^[a-z0-9_]{2,32}$")
_UNIT_MAX = 64
#: The values of ``classes`` are stored as PostgreSQL ``integer`` (migration 050).
_INT32 = (-(2**31), 2**31 - 1)
#: Below this much free space in the work directory a failed write of the copy is a full disk.
_DISK_MARGIN = 64 * 1024**2
#: What GDAL says of a full disk: its errors are no ``OSError`` with an ``errno``.
_FULL_DISK_WORDS = ("no space", "file too large")
#: How far past the edge of the globe a transformed extent may reach (the rounding of a pixel edge) before it is no extent.
_EDGE_DEGREES = 1e-6
#: What GDAL reads of a local file (no ``/vsicurl/`` can be followed from inside a file), set around every local read.
_OFFLINE = {
    "GDAL_HTTP_PROXY": "127.0.0.1:9",
    "GDAL_HTTP_MAX_RETRY": "0",
    "CPL_VSIL_CURL_ALLOWED_EXTENSIONS": ".none",
    "GDAL_DISABLE_READDIR_ON_OPEN": "TRUE",
    "GDAL_PAM_ENABLED": "NO",
}
#: A failure of the read of a source the step may try again later; its code is the one of ``gateway_fetch``.
_SOURCE_CODES = {
    "source_timeout": "timeout",
    "source_5xx": "http_5xx",
    "source_429": "http_429",
    "source_4xx": "http_4xx",
    "source_unreachable": "unreachable",
}


class RasterFailed(Exception):
    """The run ends here; ``code`` is the abort rule as a short name, ``detail`` what the run counts of it (numbers and
    kinds, never an address or a name from the source)."""

    def __init__(self, code: str, detail: tuple[str, ...] = ()) -> None:
        super().__init__(code)
        self.code = code
        self.detail = detail


@dataclass(frozen=True, slots=True)
class RasterLimits:
    """The limits of A14 §4.2."""

    max_source_bytes: int = 2 * 1024**3
    max_pixels_per_band: int = 4 * 10**9
    max_bands: int = 16
    seconds: float = 1800.0
    gdal_cache_mb: int = 512
    #: The most the copy may take: the worker guarantees 8 GB free at the start and the source is at most 2 GB.
    max_copy_bytes: int = 6 * 1024**3


# --- the source file -------------------------------------------------------------------------------------------------


def _head_kind(head: bytes) -> str:
    """What the first bytes of a file look like, as one word; no content is kept."""
    text = head.lstrip(b"\xef\xbb\xbf \t\r\n").lower()
    if not head:
        return "empty"
    if head.startswith((b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08")):
        # A raster in a ZIP comes with A14g (P2, Otto 05.12.2026).
        return "zip"
    if head.startswith(b"\x1f\x8b"):
        return "gzip"
    if text.startswith((b"<!doctype html", b"<html", b"<head", b"<body")) or b"<html" in text[:1024]:
        return "html"
    if text.startswith(b"%pdf"):
        return "pdf"
    if text[:1] == b"<":
        return "xml"
    if text[:1] in (b"{", b"["):
        return "json"
    if all(32 <= byte < 127 or byte in (9, 10, 13) for byte in head[:512]):
        return "text"
    return "binary"


def _driver_of(path: Path) -> str:
    """The one driver the first bytes of a file call for; ``format_unknown`` for anything else (a VRT, a page)."""
    with path.open("rb") as file:
        head = file.read(4096)
    if head[:4] in (b"II*\x00", b"MM\x00*", b"II+\x00", b"MM\x00+"):
        return "GTiff"
    if head.startswith((b"\x00\x00\x00\x0cjP  \r\n\x87\n", b"\xff\x4f\xff\x51")):
        return "JP2OpenJPEG"
    if head.startswith(b"EHFA_HEADER_TAG"):
        return "HFA"
    if re.match(rb"\s*(ncols|nrows)\s", head[:64], re.IGNORECASE):
        return "AAIGrid"
    raise RasterFailed("format_unknown", (f"head:{_head_kind(head)}",))


def gateway_fetch(pacer: Pacer) -> Callable[[str, Path, int], tuple[int, str | None]]:
    """The ``fetch`` of :func:`run_convert` in the worker: the file through ``gateway`` on the host's turn, which the
    supervisor keeps (:mod:`earthx.readers.vector_source`); `jobs` itself may not reach `readers`."""

    def fetch(url: str, target: Path, max_bytes: int) -> tuple[int, str | None]:
        try:
            facts = fetch_source(url, target, max_bytes=max_bytes, pacer=pacer)
        except SourceFailed as failed:
            raise RasterFailed(failed.code, failed.detail) from None
        return facts.bytes, facts.content_type

    return fetch


def gateway_open(
    pacer: Pacer, *, cache_mb: int = RasterLimits().gdal_cache_mb, resolve: Any = None
) -> Callable[[str], AbstractContextManager[AssetPath]]:
    """The ``open_remote`` of :func:`run_convert` in the worker: the address passes ``check_url`` (``asset_path``), the host
    gets one turn through ``pacer`` before the first read, and the requests GDAL makes are accounted after the last one.
    The turn names the address GDAL connects to (M6-26 §2.5): the supervisor keeps its turn for a host without a line.
    The address is told what :func:`~earthx.readers.failures.address_failure` makes of a failed read (Takt je Adresse
    §3.4): a 404 or a 500 of one site does not pause the other sites on its server.

    Gives the ``/vsicurl/`` path as an :class:`~earthx.readers.cog.AssetPath`, with the GDAL options of ``gateway`` active
    for the length of the block. ``resolve`` replaces the system resolver (tests).
    """

    @contextmanager
    def open_remote(url: str) -> Iterator[AssetPath]:
        try:
            access = read_access_for([url])
            path = asset_path(url, replace(access.policy, group_by_address=True), dataset_id="raster", item_id="file",
                              asset="data", resolve=resolve if resolve is not None else access.resolve)
        except AssetRejected:
            raise RasterFailed("address") from None
        host = asset_host(path)
        if not url.split("?", 1)[0].split("#", 1)[0].lower().endswith((".tif", ".tiff")):
            # The GDAL options of `gateway` read only files with these extensions (`gateway.gdal.ALLOWED_EXTENSIONS`).
            raise RasterFailed("direct_extension")
        options = {**access.gdal_options, "GDAL_CACHEMAX": cache_mb * 1024**2, "CPL_DEBUG": "ON"}
        failed, asked, kind, address_failed = False, None, None, False
        with counting_gdal_lines(own_thread_only=True) as counter:
            pacer.wait(host, address=source_address_key(path))
            try:
                with rasterio.Env(**options):
                    yield path
            except Exception as error:
                failed, asked = source_failure_kind(error) in _SOURCE_CODES, retry_after(error)
                kind, address_failed = connection_failure_kind(error), address_failure(error)
                raise
            finally:
                pacer.account(host, counter.take()[0], failed=failed, retry_after=asked, kind=kind,
                              address_failed=address_failed)

    return open_remote


# --- what the file is ------------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Facts:
    bands: int
    data_type: str
    nodata: float | None
    scale: float | None
    offset: float | None
    unit: str | None
    palette: dict[int, tuple[int, int, int, int]] | None
    bounds: tuple[float, float, float, float]
    width: int
    height: int

    @property
    def integer(self) -> bool:
        return bool(np.issubdtype(np.dtype(self.data_type), np.integer))


@dataclass(frozen=True, slots=True)
class _Look:
    kind: str
    rescale: tuple[float, float] | None = None
    colormap: dict[str, list[int]] | None = None
    classes: list[int] | None = None


def _finite(value: Any) -> float | None:
    """``value`` as a float where it is a finite number, else ``None`` (JSON has no NaN)."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _unit(text: str | None) -> str | None:
    cleaned = "".join(char for char in (text or "") if char.isprintable()).strip()
    return cleaned if 0 < len(cleaned) <= _UNIT_MAX else None


def _extent(src: Any) -> tuple[float, float, float, float]:
    """West, south, east, north in EPSG:4326 (west > east across the antimeridian); ``crs_unknown`` where the file has
    no CRS, no geotransform or a CRS that does not transform."""
    if src.crs is None or src.transform.is_identity:
        raise RasterFailed("crs_unknown")
    try:
        west, south, east, north = (float(v) for v in transform_bounds(src.crs, "EPSG:4326", *src.bounds))
    except Exception:
        raise RasterFailed("crs_unknown") from None
    # Outside the globe: the CRS says something the coordinates do not (abort rule 11, as for vectors).
    if not all(math.isfinite(v) for v in (west, south, east, north)):
        raise RasterFailed("crs_unknown")
    if max(abs(west), abs(east)) > 180.0 + _EDGE_DEGREES or max(abs(south), abs(north)) > 90.0 + _EDGE_DEGREES:
        raise RasterFailed("crs_unknown")
    return (min(180.0, max(-180.0, west)), min(90.0, max(-90.0, south)), min(180.0, max(-180.0, east)),
            min(90.0, max(-90.0, north)))


def _facts(src: Any, limits: RasterLimits) -> _Facts:
    """The facts of an open file, and the abort rules that need nothing but them."""
    if src.driver not in ALLOWED_DRIVERS:
        raise RasterFailed("format_unknown")
    if src.count < 1 or src.width < 1 or src.height < 1:
        raise RasterFailed("undecodable")
    if src.count > limits.max_bands:
        raise RasterFailed("too_many_bands", (f"bands:{src.count}",))
    if src.width * src.height > limits.max_pixels_per_band:
        raise RasterFailed("too_large", ("size:pixels",))
    if len(set(src.dtypes)) != 1 or np.dtype(src.dtypes[0]).kind not in "uif":
        kind = src.dtypes[0] if len(set(src.dtypes)) == 1 else "mixed"
        raise RasterFailed("undecodable", (f"dtype:{kind}",))
    bounds = _extent(src)
    palette = None
    if src.colorinterp[0] == ColorInterp.palette:
        try:
            palette = {int(index): tuple(int(c) for c in colour) for index, colour in src.colormap(1).items()}
        except ValueError:
            palette = None
    scale, offset = _finite(src.scales[0]), _finite(src.offsets[0])
    return _Facts(
        bands=src.count,
        data_type=src.dtypes[0],
        nodata=_finite(src.nodata),
        scale=None if scale in (None, 1.0) else scale,
        offset=None if offset in (None, 0.0) else offset,
        unit=_unit(src.units[0]),
        palette=palette,
        bounds=bounds,
        width=src.width,
        height=src.height,
    )


def _valid(array: np.ma.MaskedArray) -> np.ndarray:
    """The pixels that hold a value in every band: not masked (nodata, mask band, alpha) and, for floats, finite."""
    invalid = np.ma.getmaskarray(array).any(axis=0)
    raw = np.ma.getdata(array)
    if raw.dtype.kind == "f":
        invalid = invalid | ~np.isfinite(raw).all(axis=0)
    return ~invalid


def _sample(src: Any) -> np.ndarray:
    """The valid values of band 1 at about :data:`_LOOK_PX` pixels on the longer side: GDAL reads the overview that fits."""
    factor = min(1.0, _LOOK_PX / max(src.width, src.height))
    shape = (max(1, round(src.height * factor)), max(1, round(src.width * factor)))
    block = src.read(1, out_shape=shape, masked=True)[None]
    return np.ma.getdata(block)[0][_valid(block)]


def _look(src: Any, facts: _Facts) -> _Look:
    """The standard look of §7.1 from the coarsest overview (:func:`_sample`)."""
    if facts.palette is not None:
        return _Look("colormap", colormap={str(index): list(colour) for index, colour in facts.palette.items()})
    if facts.bands in (3, 4) and src.dtypes[0] == "uint8":
        return _Look("rgb")
    values = _sample(src)
    classes = np.unique(values)
    if facts.bands == 1 and facts.integer and 0 < classes.size <= MAX_CLASSES:
        found = [int(v) for v in classes]
        if _INT32[0] <= found[0] and found[-1] <= _INT32[1]:  # the column is an ``integer``: a wider value is a grey one
            return _Look("classes", classes=found)
    return _Look("grey", rescale=_percentiles(values, facts))


def _percentiles(values: np.ndarray, facts: _Facts) -> tuple[float, float] | None:
    """The 2nd to 98th percentile of the values in physical units (``scale``, ``offset`` applied), ``None`` for none."""
    if values.size == 0:
        return None
    physical = values.astype("float64") * (facts.scale if facts.scale is not None else 1.0) + (facts.offset or 0.0)
    low, high = (float(v) for v in np.percentile(physical, (2, 98)))
    if low == high:
        low, high = float(physical.min()), float(physical.max())
    return low, high


# --- the tiles of the check ------------------------------------------------------------------------------------------


def _wrap(lon: float) -> float:
    return (lon + 180.0) % 360.0 - 180.0


def _width(bounds: tuple[float, float, float, float]) -> float:
    """Degrees of longitude from west to east; an extent across the antimeridian has west > east."""
    return (bounds[2] - bounds[0]) % 360.0 or (360.0 if bounds[2] != bounds[0] else 0.0)


def _tile_at(lon: float, lat: float, z: int) -> Tile:
    n = 2**z
    lat = max(-85.05112878, min(85.05112878, lat))
    y = (1.0 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2.0
    return Tile(z, min(n - 1, max(0, int((lon + 180.0) / 360.0 * n))), min(n - 1, max(0, int(y * n))))


def _centre_of(tile: Tile) -> tuple[float, float]:
    n = 2**tile.z
    return ((tile.x + 0.5) / n * 360.0 - 180.0,
            math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * (tile.y + 0.5) / n)))))


def _check_zoom(bounds: tuple[float, float, float, float]) -> int:
    """The least zoom at which the extent is at least 2 tiles wide, so below 4 (§5.4)."""
    share = _width(bounds) / 360.0
    return _MAX_ZOOM if share <= 0 else max(0, min(_MAX_ZOOM, math.ceil(math.log2(2.0 / share))))


def _inside_tiles(bounds: tuple[float, float, float, float]) -> list[Tile]:
    """The tiles at the centre, the south-west and the north-east corner of the extent (slightly inside it)."""
    z, width = _check_zoom(bounds), _width(bounds)
    inset_x, inset_y = width * 0.001, (bounds[3] - bounds[1]) * 0.001
    points = [
        (_wrap(bounds[0] + width / 2), (bounds[1] + bounds[3]) / 2),
        (_wrap(bounds[0] + inset_x), bounds[1] + inset_y),
        (_wrap(bounds[0] + width - inset_x), bounds[3] - inset_y),
    ]
    return list(dict.fromkeys(_tile_at(lon, lat, z) for lon, lat in points))


def _grid(tile: Tile, z: int) -> list[Tile]:
    """The 3 × 3 tiles around the centre of ``tile`` at zoom ``z``."""
    centre, n = _tile_at(*_centre_of(tile), z), 2**z
    return list(dict.fromkeys(
        Tile(z, (centre.x + dx) % n, centre.y + dy) for dy in (-1, 0, 1) for dx in (-1, 0, 1) if 0 <= centre.y + dy < n
    ))


def _under(shown: Sequence[Tile], centre: Tile) -> list[Tile]:
    """The tiles of the next zoom under the tiles of ``shown``, nearest ``centre`` first, at most nine (the deep check of
    A3b: a level fails as empty only where no tile under a parent that showed something shows anything)."""
    children = dict.fromkeys(Tile(t.z + 1, 2 * t.x + dx, 2 * t.y + dy) for t in shown for dy in (0, 1) for dx in (0, 1))
    return sorted(children, key=lambda t: ((t.x - centre.x) ** 2 + (t.y - centre.y) ** 2, t))[:9]


def _deep_levels(z: int) -> list[int]:
    """The two zoom levels below ``z`` the deep check reads, or ``z`` itself at the last level."""
    return [level for level in (z + 1, z + 2) if level <= _MAX_ZOOM] or [z]


def _native_zoom(facts: _Facts) -> int:
    """The zoom at which a tile pixel is about as large as a pixel of the file, at the extent's centre latitude."""
    cover = max(math.cos(math.radians((facts.bounds[1] + facts.bounds[3]) / 2)), 1e-6)
    metres = _width(facts.bounds) / facts.width * 111_320.0 * cover
    if metres <= 0:
        return _MAX_ZOOM
    return max(0, min(_MAX_ZOOM, round(math.log2(_METRES_PER_PIXEL_Z0 * cover / metres))))


@dataclass(slots=True)
class _Stat:
    """What one tile shows: the share of valid pixels, the extremes of each band over them and the values of band 1."""

    share: float
    low: np.ndarray
    high: np.ndarray
    values: np.ndarray

    @property
    def content(self) -> bool:
        return self.share >= MIN_COVER_SHARE


def _stat(array: np.ma.MaskedArray) -> _Stat:
    valid = _valid(array)
    raw = np.ma.getdata(array)
    if not valid.any():
        return _Stat(0.0, np.zeros(raw.shape[0]), np.zeros(raw.shape[0]), raw[0][valid])
    picked = raw[:, valid].astype("float64")
    return _Stat(float(valid.mean()), picked.min(axis=1), picked.max(axis=1), raw[0][valid])


def _flat(stats: Sequence[_Stat]) -> bool:
    """Whether the valid values of all tiles have no spread in any band."""
    shown = [stat for stat in stats if stat.content]
    if not shown:
        return True
    low = np.min([stat.low for stat in shown], axis=0)
    high = np.max([stat.high for stat in shown], axis=0)
    return bool((high <= low).all())


@dataclass(slots=True)
class _Verdict:
    outcome: str = "passed"
    reason: str = "ok"
    deep_outcome: str | None = None
    deep_reason: str | None = None
    content: list[Tile] | None = None
    values: np.ndarray | None = None


def _read_tiles(reader: CogReader, tiles: Sequence[Tile], ctx: _Clock) -> list[tuple[Tile, _Stat]]:
    """Each tile the file touches with what it shows; a tile outside the file is left out."""
    found = []
    for tile in tiles:
        ctx.tick()
        try:
            image = reader.tile(tile.x, tile.y, tile.z, tilesize=_TILE_PX, resampling_method="nearest",
                                reproject_method="nearest")
        except TileOutsideBounds:
            continue
        found.append((tile, _stat(image.array)))
    return found


def _fail(verdict: _Verdict, phase: str, reason: str) -> _Verdict:
    if phase == "deep":
        verdict.deep_outcome, verdict.deep_reason = "failed", reason
    else:
        verdict.outcome, verdict.reason = "failed", reason
    return verdict


def _check(src: Any, path: AssetPath, facts: _Facts, look: _Look, ctx: _Clock) -> _Verdict:
    """The check on values of §5.4: three tiles, and if they show something, up to nine tiles under the ones that do in each
    of two deeper zoom levels (:func:`_under`).

    A read that fails for the source (a timeout, a 5xx) is no verdict but a :class:`RasterFailed` the step tries again; any
    other failure of a read is ``undecodable``. The place of the extent is not checked here (the step compares).
    """
    verdict = _Verdict()
    exempt = look.kind == "colormap"  # a colour table with one class has no spread and is no fault
    try:
        with CogReader(path, dataset=src) as reader:
            shallow = _read_tiles(reader, _inside_tiles(facts.bounds), ctx)
            verdict.values = np.concatenate([stat.values for _, stat in shallow]) if shallow else None
            verdict.content = [tile for tile, stat in shallow if stat.content]
            if not verdict.content:
                return _fail(verdict, "shallow", "empty")
            if not exempt and _flat([stat for _, stat in shallow]):
                return _fail(verdict, "shallow", "monochrome")
            verdict.deep_outcome, verdict.deep_reason = "passed", "ok"
            deep: list[_Stat] = []
            shown = verdict.content
            for level in _deep_levels(shown[0].z):
                if level == shown[0].z + 1:
                    wanted = _under(shown, _tile_at(*_centre_of(verdict.content[0]), level))
                else:  # the extent stops at the zoom of the check: the 3 × 3 tiles there
                    wanted = _grid(verdict.content[0], level)
                found = _read_tiles(reader, wanted, ctx)
                if not any(stat.content for _, stat in found):
                    return _fail(verdict, "deep", "empty")
                shown = [tile for tile, stat in found if stat.content]
                deep += [stat for _, stat in found]
            if not exempt and _flat(deep):
                return _fail(verdict, "deep", "monochrome")
    except RasterFailed:
        raise
    except Exception as error:
        kind = source_failure_kind(error)
        if kind in _SOURCE_CODES:
            raise RasterFailed(_SOURCE_CODES[kind]) from None
        if verdict.deep_outcome is not None:
            return _fail(verdict, "deep", "undecodable")
        return _fail(verdict, "shallow", "undecodable")
    return verdict


# --- the run ---------------------------------------------------------------------------------------------------------


class _Clock:
    """The deadline of the run and the heartbeat to the worker."""

    def __init__(self, limits: RasterLimits, beat: Callable[[float], None]) -> None:
        self.deadline = time.monotonic() + limits.seconds
        self._beat = beat

    def tick(self) -> None:
        if time.monotonic() > self.deadline:
            raise RasterFailed("time_limit")
        self._beat(_peak_mb())


def _peak_mb() -> float:
    """Peak resident memory of this process in MB from ``/proc`` (``VmHWM``); 0 without it."""
    try:
        for line in Path("/proc/self/status").read_text().splitlines():
            if line.startswith("VmHWM:"):
                return round(int(line.split()[1]) / 1024, 1)
    except (OSError, ValueError, IndexError):
        pass
    return 0.0


def _read_job(workdir: Path) -> dict[str, Any]:
    try:
        job = json.loads((workdir / JOB_NAME).read_text(encoding="utf-8"))
        dataset_id, source, mode, name = (str(job[key]) for key in ("dataset_id", "source", "mode", "format"))
        max_bytes = int(job["max_bytes"])
        room_limited = bool(job.get("room_limited", False))
    except (OSError, ValueError, KeyError, TypeError):
        raise RasterFailed("job_invalid") from None
    if mode not in ("direct", "convert") or not source.startswith("https://") or max_bytes < 1 or not dataset_id:
        raise RasterFailed("job_invalid")
    if not _JOB_FORMAT.match(name):
        raise RasterFailed("job_invalid")
    return {"dataset_id": dataset_id, "source": source, "mode": mode, "format": name, "max_bytes": max_bytes,
            "room_limited": room_limited}


def _env(workdir: Path, limits: RasterLimits, *, local: bool) -> rasterio.Env:
    options: dict[str, Any] = {"GDAL_CACHEMAX": limits.gdal_cache_mb * 1024**2, "CPL_TMPDIR": str(workdir)}
    if local:
        options.update(_OFFLINE)
    return rasterio.Env(**options)


def _download(job: Mapping[str, Any], target: Path, fetch: Callable[..., Any], limits: RasterLimits) -> int:
    """The source at ``target``; the limit is the least of 2 GB and the room the worker computed (``store_full`` where the
    room set it)."""
    allowed = min(limits.max_source_bytes, job["max_bytes"])
    room = job["room_limited"] and job["max_bytes"] <= limits.max_source_bytes
    try:
        fetched = fetch(job["source"], target, allowed)
        size = fetched[0] if isinstance(fetched, tuple) else int(fetched)
        if not target.exists():
            raise RasterFailed("unreachable")
        if size > allowed or target.stat().st_size > allowed:
            raise RasterFailed("too_large")
    except RasterFailed as failed:
        target.unlink(missing_ok=True)
        if failed.code == "too_large" and room:
            raise RasterFailed("store_full", failed.detail) from None
        raise
    except OSError:
        target.unlink(missing_ok=True)
        raise RasterFailed("disk_space") from None
    return size


def _cog_options(facts: _Facts, classes: bool) -> dict[str, Any]:
    """The creation options of the copy, all named so that a default of a later GDAL changes nothing (§4.1)."""
    modal = facts.bands == 1 and (facts.palette is not None or (facts.integer and classes))
    return {
        "COMPRESS": "DEFLATE",
        "PREDICTOR": 2 if facts.integer else 3,
        "BLOCKSIZE": _BLOCK_SIZE,
        "OVERVIEW_RESAMPLING": "MODE" if modal else "AVERAGE",
        "BIGTIFF": "IF_SAFER",
    }


def _layout(dataset: Any) -> tuple[Any, ...]:
    """What a lossless copy keeps: the grid, the data type, the nodata value of each band, the place on the globe and the
    scaling.
    The place, not the CRS object: a copy may spell the same geographic CRS with the other axis order."""
    place = tuple(round(value, 9) for value in transform_bounds(dataset.crs, "EPSG:4326", *dataset.bounds))
    return (dataset.width, dataset.height, dataset.count, dataset.dtypes, repr(dataset.nodatavals), place,
            dataset.transform, dataset.scales, dataset.offsets)


def _copy_bytes(facts: _Facts) -> int:
    """What the copy takes at most: the pixels as they are, a third more for the overviews, no gain from DEFLATE."""
    return facts.width * facts.height * facts.bands * np.dtype(facts.data_type).itemsize * 4 // 3


def _free_bytes(path: Path) -> int:
    """The free bytes of the file system of ``path`` (the seam of the tests)."""
    return shutil.disk_usage(path).free


def _disk_is_full(workdir: Path, error: Exception) -> bool:
    """Whether a failed write of the copy ran out of disk: the system says so, GDAL says so, or hardly any room is left."""
    if type(error) is OSError or any(word in str(error).lower() for word in _FULL_DISK_WORDS):
        return True
    try:
        return _free_bytes(workdir) < _DISK_MARGIN
    except OSError:
        return False


#: The format of an opened file by its driver (P3, Otto 05.12.2026); a GeoTIFF is ``cog`` where GDAL reads its layout so.
_FORMATS = {"JP2OpenJPEG": "jpeg2000", "HFA": "img", "AAIGrid": "asciigrid"}


def _format_of(src: Any) -> str:
    """The format of the file ``src`` is, as the block and the badge of the search name it (F9): ``cog``, ``geotiff``,
    ``jpeg2000``, ``img``, ``asciigrid``. Not the guess of the probe, which may not have seen the first directory."""
    if src.driver in _FORMATS:
        return _FORMATS[src.driver]
    return "cog" if src.tags(ns="IMAGE_STRUCTURE").get("LAYOUT") == "COG" else "geotiff"


def _local(workdir: Path, name: str, item: str) -> AssetPath:
    """The path ``readers`` gives a file of the run in ``workdir``: the fetched source or the copy."""
    try:
        return local_path(workdir, name, dataset_id="raster", item_id=item, asset="data")
    except (OSError, ValueError):
        raise RasterFailed("undecodable") from None


def _write_copy(workdir: Path, limits: RasterLimits) -> tuple[int, str]:
    """Open the source, refuse what is not a raster of ours, and write ``data.tif``; the source goes afterwards. Returns
    the size of the copy and the format of the source."""
    root = workdir.resolve()
    source = _local(workdir, SOURCE_NAME, "source")
    driver = _driver_of(Path(source))
    try:
        src = open_file(source, driver=driver)
    except Exception:
        raise RasterFailed("undecodable") from None
    with src:
        outside = [name for name in src.files if not Path(name).resolve().is_relative_to(root)]
        if outside:
            raise RasterFailed("format_unknown", ("files:outside",))
        facts = _facts(src, limits)
        if len({repr(value) for value in src.nodatavals}) > 1:
            # GeoTIFF holds one nodata value for all bands: a copy would change what the other bands mean.
            raise RasterFailed("convert_failed")
        if _copy_bytes(facts) > limits.max_copy_bytes:
            raise RasterFailed("too_large", ("size:copy",))
        classes = False
        if facts.bands == 1 and facts.integer and facts.palette is None:
            try:
                values = _sample(src)
            except Exception:
                raise RasterFailed("undecodable") from None
            classes = 0 < values.size and len(np.unique(values)) <= MAX_CLASSES
        target = workdir / DATA_NAME
        try:
            rasterio.shutil.copy(src, str(target), driver="COG", **_cog_options(facts, classes))
        except Exception as error:
            # Measured before the half-written copy goes: GDAL reports a full disk as its own error, not as an ``OSError``.
            full = _disk_is_full(workdir, error)
            target.unlink(missing_ok=True)
            raise RasterFailed("disk_space" if full else "undecodable") from None
        files = [Path(name) for name in src.files]
        original = _layout(src)
        source_format = _format_of(src)
    with open_file(_local(workdir, DATA_NAME, "copy"), driver="GTiff") as copy:
        written = _layout(copy)
    if written != original:
        target.unlink(missing_ok=True)
        raise RasterFailed("convert_failed")
    for name in files:
        name.unlink(missing_ok=True)
    return target.stat().st_size, source_format


def _blocks(src: Any, tiles: Sequence[Tile], facts: _Facts) -> list[dict[str, Any]]:
    """Two blocks of the base image the check read (those at the centre of its tiles), as places in ``data.tif`` where the
    worker reads them back; the centre of the file and its first block make up for tiles that fall into empty blocks."""
    rows, cols = src.block_shapes[0]
    points = [_centre_of(tile) for tile in tiles]
    points.append(((facts.bounds[0] + _width(facts.bounds) / 2), (facts.bounds[1] + facts.bounds[3]) / 2))
    found: dict[tuple[int, int], dict[str, int]] = {}
    for lon, lat in points:
        try:
            x, y = warp_transform("EPSG:4326", src.crs, [_wrap(lon)], [lat])
            row, col = src.index(x[0], y[0])
        except Exception:
            continue
        key = (col // cols, row // rows)
        offset = src.get_tag_item(f"BLOCK_OFFSET_{key[0]}_{key[1]}", "TIFF", bidx=1)
        length = src.get_tag_item(f"BLOCK_SIZE_{key[0]}_{key[1]}", "TIFF", bidx=1)
        if key not in found and offset and length and int(length) > 0:
            found[key] = {"offset": int(offset), "length": int(length)}
        if len(found) == 2:
            break
    return list(found.values())


def _readback(target: Path, src: Any, tiles: Sequence[Tile], facts: _Facts) -> list[dict[str, Any]]:
    size = target.stat().st_size
    ranges = [{"offset": 0, "length": min(size, _HEADER_BYTES)}, *_blocks(src, tiles, facts)]
    with target.open("rb") as file:
        for place in ranges:
            file.seek(place["offset"])
            place["sha256"] = hashlib.sha256(file.read(place["length"])).hexdigest()
    return ranges


def _raster(job: Mapping[str, Any], format_: str, facts: _Facts, look: _Look) -> dict[str, Any]:
    """The columns of ``earthx_display_raster`` (migration 050) that the file decides; ``format_`` that of the source."""
    return {
        "mode": job["mode"],
        "format": format_,
        "bands": facts.bands,
        "data_type": facts.data_type,
        "nodata": facts.nodata,
        "value_scale": facts.scale,
        "value_offset": facts.offset,
        "unit": facts.unit,
        "look": look.kind,
        "rescale_min": look.rescale[0] if look.rescale else None,
        "rescale_max": look.rescale[1] if look.rescale else None,
    }


def _examine(
    path: AssetPath, job: Mapping[str, Any], limits: RasterLimits, ctx: _Clock, *, copy: Path | None,
    source_format: str | None = None,
) -> dict[str, Any]:
    """The facts, the look and the check of the file at ``path``; for a copy also its read-back. ``source_format``: the
    format of the source a copy was made from; a file read in place names its own."""
    try:
        src = open_file(path, driver="GTiff")
    except Exception as error:
        kind = source_failure_kind(error)
        raise RasterFailed(_SOURCE_CODES.get(kind or "", "undecodable")) from None
    with src:
        facts = _facts(src, limits)
        format_ = source_format or _format_of(src)
        ctx.tick()
        try:
            look = _look(src, facts)
        except Exception as error:
            kind = source_failure_kind(error)
            raise RasterFailed(_SOURCE_CODES.get(kind or "", "undecodable")) from None
        verdict = _check(src, path, facts, look, ctx)
        if look.kind == "grey" and look.rescale is None and verdict.values is not None:
            # The coarsest overview held no value, a tile does: the stretch is taken from the tiles (nothing is guessed).
            look = _Look("grey", rescale=_percentiles(verdict.values, facts))
        readback = _readback(copy, src, verdict.content or [], facts) if copy is not None else []
    west, south, east, north = facts.bounds
    result: dict[str, Any] = {
        "mode": job["mode"],
        "outcome": verdict.outcome,
        "check_reason": verdict.reason,
        "deep_outcome": verdict.deep_outcome,
        "deep_reason": verdict.deep_reason,
        "bounds": [west, south, east, north],
        "min_zoom": 0,
        "max_zoom": _native_zoom(facts),
        "raster": _raster(job, format_, facts, look),
        "look_data": {"colormap": look.colormap, "classes": look.classes},
        "readback": readback,
    }
    return result


def run_convert(
    workdir: Path,
    *,
    fetch: Callable[[str, Path, int], int | tuple[int, str | None]],
    open_remote: Callable[[str], AbstractContextManager[Any]],
    beat: Callable[[float], None] = lambda _peak: None,
    limits: RasterLimits = RasterLimits(),  # noqa: B008 - frozen
) -> dict[str, Any]:
    """Copy or read the file ``job.json`` names; writes the files of the module doc and returns the result.

    ``fetch(url, target, max_bytes)`` puts the source on disk and returns its size (and its media type), or raises
    :class:`RasterFailed`; ``open_remote(url)`` is a context manager that gives the path of a checked address with the GDAL
    options of ``gateway`` active. ``beat(peak_mb)`` is called while the check reads tiles, so that the worker sees the
    child live.
    """
    job = _read_job(workdir)
    ctx = _Clock(limits, beat)
    if job["mode"] == "direct":
        with _env(workdir, limits, local=False), open_remote(job["source"]) as remote:
            if not isinstance(remote, AssetPath):
                raise TypeError("a remote file is opened from an AssetPath built by readers (KLAERUNGEN B8)")
            result = _examine(remote, job, limits, ctx, copy=None)
        result.update(source_bytes=None, files=[], file_bytes={})
    else:
        source_bytes = _download(job, workdir / SOURCE_NAME, fetch, limits)
        ctx.tick()
        with _env(workdir, limits, local=True):
            size, source_format = _write_copy(workdir, limits)
            ctx.tick()
            target = workdir / DATA_NAME
            result = _examine(_local(workdir, DATA_NAME, "copy"), job, limits, ctx, copy=target,
                              source_format=source_format)
        look = {**result["raster"], **result["look_data"]}
        (workdir / LOOK_NAME).write_text(json.dumps(look, allow_nan=False), encoding="utf-8")
        result.update(source_bytes=source_bytes, files=[DATA_NAME, LOOK_NAME],
                      file_bytes={DATA_NAME: size, LOOK_NAME: (workdir / LOOK_NAME).stat().st_size})
    result["peak_mb"] = _peak_mb()
    (workdir / RESULT_NAME).write_text(json.dumps(result, allow_nan=False), encoding="utf-8")
    return result
