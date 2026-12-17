"""A reader for PMTiles v3 archives, for the vector tiles of the display way (adr/0039 A4; A4 plan §3.5).

The reader never opens a file or a connection itself: the caller hands in ``read(offset, length)``, which a local file
(`file_reader`) or a range request on the own object store can serve. That keeps it free of the gateway and the object
store, and lets the same code check a fixture in a test and an archive in the store. Everything read is untrusted, so
every malformed input surfaces as `PMTilesError` and never as an ``IndexError``, ``struct.error`` or ``zlib.error``;
directories are capped in size and entry count so that a small hostile archive cannot grow in memory.

Tiles are returned as stored, still compressed as ``Header.tile_compression`` says; only directories are decompressed,
because the reader has to look inside them.
"""

from __future__ import annotations

import bisect
import struct
import zlib
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

__all__ = [
    "COMPRESSION_GZIP",
    "COMPRESSION_NONE",
    "HEADER_LENGTH",
    "MAX_DIRECTORY_BYTES",
    "MAX_DIRECTORY_ENTRIES",
    "MAX_ZOOM",
    "Entry",
    "Header",
    "PMTilesError",
    "PMTilesReader",
    "file_reader",
    "parse_directory",
    "parse_header",
    "tile_id_to_zxy",
    "zxy_to_tile_id",
]

HEADER_LENGTH = 127
#: The first read of an archive: header and, usually, the root directory behind it (the spec asks writers to fit 16 KiB).
INITIAL_READ = 16384
COMPRESSION_NONE = 1
COMPRESSION_GZIP = 2
#: Largest directory after decompression, and the largest stored one that is read at all.
MAX_DIRECTORY_BYTES = 16 * 1024 * 1024
MAX_DIRECTORY_ENTRIES = 2_000_000
#: Highest zoom the reader addresses; tile ids at this zoom still fit well inside 64 bits.
MAX_ZOOM = 26
#: Directories searched in one lookup: the root and up to three levels of leaf directories.
MAX_DIRECTORY_DEPTH = 4
LEAF_CACHE_SIZE = 64

_MAGIC = b"PMTiles"
_HEADER = struct.Struct("<7sB11QBBBBBBiiiiBii")
_UINT64_MAX = (1 << 64) - 1


class PMTilesError(ValueError):
    """The archive, a directory or a read of it is malformed or exceeds a limit."""


@dataclass(frozen=True, slots=True)
class Header:
    """The 127 bytes at the start of an archive; bounds and center in degrees."""

    version: int
    root_dir_offset: int
    root_dir_length: int
    metadata_offset: int
    metadata_length: int
    leaf_dirs_offset: int
    leaf_dirs_length: int
    tile_data_offset: int
    tile_data_length: int
    addressed_tiles: int
    tile_entries: int
    tile_contents: int
    clustered: bool
    internal_compression: int
    tile_compression: int
    tile_type: int
    min_zoom: int
    max_zoom: int
    min_lon: float
    min_lat: float
    max_lon: float
    max_lat: float
    center_zoom: int
    center_lon: float
    center_lat: float


@dataclass(frozen=True, slots=True)
class Entry:
    """One line of a directory: tiles ``tile_id`` to ``tile_id + run_length - 1`` share the bytes at ``offset``.

    ``run_length == 0`` marks a leaf directory instead of a tile; ``offset`` is then relative to the leaf section.
    """

    tile_id: int
    offset: int
    length: int
    run_length: int


def parse_header(data: bytes) -> Header:
    """Decode the header; magic, version and the zoom range are checked, nothing is read beyond ``data[:127]``."""
    if len(data) < HEADER_LENGTH:
        raise PMTilesError("header is truncated")
    fields = _HEADER.unpack_from(data, 0)
    magic, version = fields[0], fields[1]
    if magic != _MAGIC:
        raise PMTilesError("not a PMTiles archive")
    if version != 3:
        raise PMTilesError(f"unsupported PMTiles version {version}")
    (
        root_off,
        root_len,
        meta_off,
        meta_len,
        leaf_off,
        leaf_len,
        data_off,
        data_len,
        addressed,
        entries,
        contents,
    ) = fields[2:13]
    clustered, internal, tile_comp, tile_type, min_zoom, max_zoom = fields[13:19]
    min_lon, min_lat, max_lon, max_lat, center_zoom, center_lon, center_lat = fields[19:26]
    if min_zoom > max_zoom or max_zoom > MAX_ZOOM:
        raise PMTilesError("zoom range of the header is invalid")
    if root_len == 0:
        raise PMTilesError("root directory is empty")
    return Header(
        version=version,
        root_dir_offset=root_off,
        root_dir_length=root_len,
        metadata_offset=meta_off,
        metadata_length=meta_len,
        leaf_dirs_offset=leaf_off,
        leaf_dirs_length=leaf_len,
        tile_data_offset=data_off,
        tile_data_length=data_len,
        addressed_tiles=addressed,
        tile_entries=entries,
        tile_contents=contents,
        clustered=clustered == 1,
        internal_compression=internal,
        tile_compression=tile_comp,
        tile_type=tile_type,
        min_zoom=min_zoom,
        max_zoom=max_zoom,
        min_lon=min_lon / 1e7,
        min_lat=min_lat / 1e7,
        max_lon=max_lon / 1e7,
        max_lat=max_lat / 1e7,
        center_zoom=center_zoom,
        center_lon=center_lon / 1e7,
        center_lat=center_lat / 1e7,
    )


def _rotate(n: int, x: int, y: int, rx: int, ry: int) -> tuple[int, int]:
    if ry == 0:
        if rx == 1:
            x = n - 1 - x
            y = n - 1 - y
        x, y = y, x
    return x, y


def zxy_to_tile_id(z: int, x: int, y: int) -> int:
    """The position of a tile on the Hilbert curve over all zoom levels, as the spec numbers it."""
    if not 0 <= z <= MAX_ZOOM:
        raise ValueError(f"zoom {z} is outside 0..{MAX_ZOOM}")
    n = 1 << z
    if not (0 <= x < n and 0 <= y < n):
        raise ValueError(f"tile {z}/{x}/{y} is outside the grid")
    acc = ((1 << (2 * z)) - 1) // 3
    d = 0
    s = n >> 1
    while s > 0:
        rx = 1 if x & s else 0
        ry = 1 if y & s else 0
        d += s * s * ((3 * rx) ^ ry)
        x, y = _rotate(n, x, y, rx, ry)
        s >>= 1
    return acc + d


def tile_id_to_zxy(tile_id: int) -> tuple[int, int, int]:
    """Inverse of `zxy_to_tile_id`."""
    if tile_id < 0:
        raise ValueError("tile id is negative")
    acc = 0
    for z in range(MAX_ZOOM + 1):
        count = 1 << (2 * z)
        if acc + count > tile_id:
            t = tile_id - acc
            n = 1 << z
            x = y = 0
            s = 1
            while s < n:
                rx = 1 & (t >> 1)
                ry = 1 & (t ^ rx)
                x, y = _rotate(s, x, y, rx, ry)
                x += s * rx
                y += s * ry
                t >>= 2
                s <<= 1
            return z, x, y
        acc += count
    raise ValueError(f"tile id {tile_id} is beyond zoom {MAX_ZOOM}")


def _varint(data: bytes, pos: int) -> tuple[int, int]:
    result = 0
    shift = 0
    while True:
        if pos >= len(data):
            raise PMTilesError("directory is truncated")
        byte = data[pos]
        pos += 1
        result |= (byte & 0x7F) << shift
        if not byte & 0x80:
            break
        shift += 7
        if shift > 63:
            raise PMTilesError("varint is too long")
    if result > _UINT64_MAX:
        raise PMTilesError("varint exceeds 64 bits")
    return result, pos


def _decompress(data: bytes, compression: int) -> bytes:
    if compression == COMPRESSION_NONE:
        if len(data) > MAX_DIRECTORY_BYTES:
            raise PMTilesError("directory is too large")
        return data
    if compression != COMPRESSION_GZIP:
        raise PMTilesError(f"unsupported directory compression {compression}")
    inflater = zlib.decompressobj(wbits=31)
    try:
        out = inflater.decompress(data, MAX_DIRECTORY_BYTES + 1)
    except zlib.error as exc:
        raise PMTilesError("directory is not valid gzip") from exc
    if len(out) > MAX_DIRECTORY_BYTES:
        raise PMTilesError("directory is too large")
    if not inflater.eof:
        raise PMTilesError("directory gzip stream is truncated")
    return out


def parse_directory(data: bytes, compression: int) -> list[Entry]:
    """Decode a directory: entry count, then four columns (tile id deltas, run lengths, lengths, offsets)."""
    raw = _decompress(data, compression)
    count, pos = _varint(raw, 0)
    if count > MAX_DIRECTORY_ENTRIES:
        raise PMTilesError("directory has too many entries")
    # Every entry takes at least one byte per column; a count the data cannot back is rejected before any allocation.
    if count * 4 > len(raw) - pos:
        raise PMTilesError("directory is truncated")
    ids: list[int] = []
    last = 0
    for i in range(count):
        delta, pos = _varint(raw, pos)
        if i > 0 and delta == 0:
            raise PMTilesError("tile ids of a directory are not ascending")
        last += delta
        ids.append(last)
    runs: list[int] = []
    for _ in range(count):
        value, pos = _varint(raw, pos)
        runs.append(value)
    lengths: list[int] = []
    for _ in range(count):
        value, pos = _varint(raw, pos)
        lengths.append(value)
    entries: list[Entry] = []
    for i in range(count):
        value, pos = _varint(raw, pos)
        if value == 0:
            if i == 0:
                raise PMTilesError("first entry of a directory has no offset")
            offset = entries[i - 1].offset + entries[i - 1].length
        else:
            offset = value - 1
        entries.append(Entry(ids[i], offset, lengths[i], runs[i]))
    return entries


def file_reader(path: str | Path) -> Callable[[int, int], bytes]:
    """``read(offset, length)`` over a local file; opens the file per call, so it holds no handle."""
    target = Path(path)

    def read(offset: int, length: int) -> bytes:
        with target.open("rb") as handle:
            handle.seek(offset)
            return handle.read(length)

    return read


class PMTilesReader:
    """Locates and reads tiles of one archive through ``read(offset, length)``.

    Header and root directory are read on first use, leaf directories on demand (up to 64 stay cached). The reader is
    not safe for concurrent use from several threads; make one per request or guard it.
    """

    def __init__(self, read: Callable[[int, int], bytes]) -> None:
        self._read = read
        self._header: Header | None = None
        self._root: tuple[list[Entry], list[int]] | None = None
        self._leaves: dict[tuple[int, int], tuple[list[Entry], list[int]]] = {}

    @property
    def header(self) -> Header:
        return self._load()[0]

    def _load(self) -> tuple[Header, tuple[list[Entry], list[int]]]:
        if self._header is None or self._root is None:
            first = self._read(0, INITIAL_READ)
            header = parse_header(first)
            if header.root_dir_length > MAX_DIRECTORY_BYTES:
                raise PMTilesError("root directory is too large")
            end = header.root_dir_offset + header.root_dir_length
            if end <= len(first):
                raw = first[header.root_dir_offset : end]
            else:
                raw = self._read_exact(header.root_dir_offset, header.root_dir_length, "root directory")
            entries = parse_directory(raw, header.internal_compression)
            self._header = header
            self._root = (entries, [e.tile_id for e in entries])
        return self._header, self._root

    def _read_exact(self, offset: int, length: int, what: str) -> bytes:
        data = self._read(offset, length)
        if len(data) != length:
            raise PMTilesError(f"{what} is truncated")
        return data

    def _leaf(self, header: Header, entry: Entry) -> tuple[list[Entry], list[int]]:
        key = (entry.offset, entry.length)
        cached = self._leaves.get(key)
        if cached is not None:
            return cached
        if entry.length == 0 or entry.length > MAX_DIRECTORY_BYTES:
            raise PMTilesError("leaf directory has an invalid length")
        if entry.offset + entry.length > header.leaf_dirs_length:
            raise PMTilesError("leaf directory lies outside the leaf section")
        raw = self._read_exact(header.leaf_dirs_offset + entry.offset, entry.length, "leaf directory")
        entries = parse_directory(raw, header.internal_compression)
        parsed = (entries, [e.tile_id for e in entries])
        if len(self._leaves) >= LEAF_CACHE_SIZE:
            del self._leaves[next(iter(self._leaves))]
        self._leaves[key] = parsed
        return parsed

    def locate(self, z: int, x: int, y: int) -> tuple[int, int] | None:
        """Absolute offset and length of the stored tile, or ``None`` if the archive has none there."""
        header, directory = self._load()
        if not header.min_zoom <= z <= header.max_zoom:
            return None
        tile_id = zxy_to_tile_id(z, x, y)
        for _ in range(MAX_DIRECTORY_DEPTH):
            entries, ids = directory
            # The entry with the greatest id not above ours: the tile itself, a run that covers it, or a leaf.
            index = bisect.bisect_right(ids, tile_id) - 1
            if index < 0:
                return None
            entry = entries[index]
            if entry.run_length == 0:
                directory = self._leaf(header, entry)
                continue
            if tile_id - entry.tile_id >= entry.run_length:
                return None
            if entry.length == 0 or entry.offset + entry.length > header.tile_data_length:
                raise PMTilesError("tile lies outside the tile data section")
            return header.tile_data_offset + entry.offset, entry.length
        raise PMTilesError("directories are nested too deep")

    def tiles(self, max_tiles: int = 1_000_000) -> Iterator[tuple[int, int, int, int]]:
        """Every stored entry once as ``(tile_id, run_length, absolute offset, length)``, in the order of the
        directories: a run of ``run_length`` tiles from ``tile_id`` shares the bytes. Tile ids must rise without
        overlap, and more than ``max_tiles`` tiles in all end the walk. For a check of the whole archive, not for a
        route: leaves are read one after another."""
        header, (entries, _) = self._load()
        state = {"next": 0, "tiles": 0}

        def walk(directory: list[Entry], depth: int) -> Iterator[tuple[int, int, int, int]]:
            if depth >= MAX_DIRECTORY_DEPTH:
                raise PMTilesError("directories are nested too deep")
            for entry in directory:
                if entry.run_length == 0:
                    yield from walk(self._leaf(header, entry)[0], depth + 1)
                    continue
                if entry.length == 0 or entry.offset + entry.length > header.tile_data_length:
                    raise PMTilesError("tile lies outside the tile data section")
                if entry.tile_id < state["next"]:
                    raise PMTilesError("tile ids are not in order")
                state["next"] = entry.tile_id + entry.run_length
                state["tiles"] += entry.run_length
                if state["tiles"] > max_tiles:
                    raise PMTilesError("more tiles than the walk allows")
                yield entry.tile_id, entry.run_length, header.tile_data_offset + entry.offset, entry.length

        return walk(entries, 0)

    def read(self, offset: int, length: int) -> bytes:
        """The bytes of a tile :meth:`tiles` or :meth:`locate` named."""
        return self._read_exact(offset, length, "tile")

    def tile(self, z: int, x: int, y: int) -> bytes | None:
        """The stored bytes of a tile, compressed as ``header.tile_compression`` says, or ``None``."""
        found = self.locate(z, x, y)
        if found is None:
            return None
        offset, length = found
        return self._read_exact(offset, length, "tile")
