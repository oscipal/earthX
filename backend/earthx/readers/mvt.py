"""A minimal Mapbox Vector Tile decoder for checking a tile, not for drawing it (adr/0039 A4; A4 plan §3.5).

The check step needs to know that a tile from a source is a well-formed vector tile with the layers and geometry kinds
it claims, without a protobuf or geometry library. The wire format is read by hand: varints, length-delimited fields,
and fixed-width fields that are only skipped. Geometry is not turned into coordinates; its command stream is walked so
that a truncated or inconsistent one is caught. The input is untrusted: gzip is inflated under a cap, and layer and
feature counts are limited, so that a small tile cannot make the check expensive. Every defect is an `MvtError`.
"""

from __future__ import annotations

import zlib
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

__all__ = [
    "MAX_DECOMPRESSED_BYTES",
    "MAX_FEATURES",
    "MAX_LAYERS",
    "LayerSummary",
    "MvtError",
    "feature_count",
    "summarise",
]

MAX_DECOMPRESSED_BYTES = 16 * 1024 * 1024
MAX_LAYERS = 1000
MAX_FEATURES = 1_000_000
DEFAULT_EXTENT = 4096

_POINT, _LINE, _POLYGON = 1, 2, 3
_MOVE_TO, _LINE_TO, _CLOSE_PATH = 1, 2, 7
_VARINT, _FIXED64, _LENGTH_DELIMITED, _FIXED32 = 0, 1, 2, 5


class MvtError(ValueError):
    """The tile is not a well-formed vector tile, or exceeds a limit of the check."""


@dataclass(frozen=True, slots=True)
class LayerSummary:
    """What a check needs of a layer; ``geometry_types`` holds 1 (point), 2 (line) and 3 (polygon)."""

    name: str
    features: int
    extent: int
    geometry_types: frozenset[int]


def _varint(data: memoryview, pos: int) -> tuple[int, int]:
    result = 0
    shift = 0
    while True:
        if pos >= len(data):
            raise MvtError("varint is truncated")
        byte = data[pos]
        pos += 1
        result |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return result, pos
        shift += 7
        if shift > 63:
            raise MvtError("varint is too long")


def _fields(data: memoryview) -> Iterator[tuple[int, int, Any]]:
    """Fields of one message as (number, wire type, value); fixed-width ones are skipped, groups are rejected."""
    pos = 0
    end = len(data)
    while pos < end:
        key, pos = _varint(data, pos)
        number, wire = key >> 3, key & 7
        if number == 0:
            raise MvtError("field number 0")
        if wire == _VARINT:
            value, pos = _varint(data, pos)
            yield number, wire, value
        elif wire == _LENGTH_DELIMITED:
            size, pos = _varint(data, pos)
            if size > end - pos:
                raise MvtError("length-delimited field runs past the end")
            yield number, wire, data[pos : pos + size]
            pos += size
        elif wire in (_FIXED64, _FIXED32):
            width = 8 if wire == _FIXED64 else 4
            if width > end - pos:
                raise MvtError("fixed-width field runs past the end")
            pos += width
        else:
            raise MvtError(f"unsupported wire type {wire}")


def _expect(wire: int, wanted: int, what: str) -> None:
    if wire != wanted:
        raise MvtError(f"{what} has the wrong wire type")


def _check_tags(tags: memoryview) -> None:
    pos = 0
    count = 0
    while pos < len(tags):
        _, pos = _varint(tags, pos)
        count += 1
    if count % 2:
        raise MvtError("feature tags are not key/value pairs")


def _check_geometry(stream: memoryview, kind: int) -> None:
    """Walk the command stream: every command has the integers it announces, and the stream ends with a command."""
    if len(stream) == 0:
        raise MvtError("feature has no geometry")
    pos = 0
    first = True
    while pos < len(stream):
        header, pos = _varint(stream, pos)
        command, count = header & 7, header >> 3
        if first and command != _MOVE_TO:
            raise MvtError("geometry does not start with MoveTo")
        if command == _MOVE_TO:
            if count == 0 or (kind != _POINT and count != 1):
                raise MvtError("MoveTo has an invalid count")
            skip = 2 * count
        elif command == _LINE_TO:
            if kind == _POINT or count == 0:
                raise MvtError("LineTo is not valid here")
            skip = 2 * count
        elif command == _CLOSE_PATH:
            if kind != _POLYGON or count != 1:
                raise MvtError("ClosePath is not valid here")
            skip = 0
        else:
            raise MvtError(f"unknown geometry command {command}")
        for _ in range(skip):
            _, pos = _varint(stream, pos)
        first = False


def _check_feature(data: memoryview) -> int:
    kind = 0
    geometry = bytearray()
    for number, wire, value in _fields(data):
        if number == 1:
            _expect(wire, _VARINT, "feature id")
        elif number == 2:
            _expect(wire, _LENGTH_DELIMITED, "feature tags")
            _check_tags(value)
        elif number == 3:
            _expect(wire, _VARINT, "feature type")
            kind = value
        elif number == 4:
            _expect(wire, _LENGTH_DELIMITED, "feature geometry")
            geometry += value
    if kind not in (_POINT, _LINE, _POLYGON):
        raise MvtError("feature type is missing or unknown")
    _check_geometry(memoryview(geometry), kind)
    return kind


def _summarise_layer(data: memoryview, features_so_far: int) -> LayerSummary:
    name: str | None = None
    extent = DEFAULT_EXTENT
    count = 0
    kinds: set[int] = set()
    for number, wire, value in _fields(data):
        if number == 1:
            _expect(wire, _LENGTH_DELIMITED, "layer name")
            try:
                name = bytes(value).decode("utf-8")
            except UnicodeDecodeError as exc:
                raise MvtError("layer name is not UTF-8") from exc
        elif number == 2:
            _expect(wire, _LENGTH_DELIMITED, "layer feature")
            if features_so_far + count >= MAX_FEATURES:
                raise MvtError("tile has too many features")
            kinds.add(_check_feature(value))
            count += 1
        elif number in (3, 4):
            _expect(wire, _LENGTH_DELIMITED, "layer keys or values")
        elif number == 5:
            _expect(wire, _VARINT, "layer extent")
            extent = value
        elif number == 15:
            _expect(wire, _VARINT, "layer version")
    if name is None:
        raise MvtError("layer has no name")
    return LayerSummary(name=name, features=count, extent=extent, geometry_types=frozenset(kinds))


def _inflate(data: bytes) -> bytes:
    inflater = zlib.decompressobj(wbits=31)
    try:
        out = inflater.decompress(data, MAX_DECOMPRESSED_BYTES + 1)
    except zlib.error as exc:
        raise MvtError("tile is not valid gzip") from exc
    if len(out) > MAX_DECOMPRESSED_BYTES:
        raise MvtError("tile is too large after decompression")
    if not inflater.eof:
        raise MvtError("tile gzip stream is truncated")
    return out


def summarise(data: bytes) -> list[LayerSummary]:
    """Layers of a tile in order, each with its feature count, extent and geometry kinds; gzip is detected."""
    if data[:2] == b"\x1f\x8b":
        data = _inflate(data)
    layers: list[LayerSummary] = []
    total = 0
    for number, wire, value in _fields(memoryview(data)):
        if number != 3:
            continue
        _expect(wire, _LENGTH_DELIMITED, "tile layer")
        if len(layers) >= MAX_LAYERS:
            raise MvtError("tile has too many layers")
        layer = _summarise_layer(value, total)
        total += layer.features
        layers.append(layer)
    return layers


def feature_count(data: bytes) -> int:
    """Number of features over all layers of a tile."""
    return sum(layer.features for layer in summarise(data))
