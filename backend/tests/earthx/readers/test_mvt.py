"""T-A: the minimal vector-tile decoder (adr/0039 A4): small tiles encoded by hand in this file, gzip, and every kind of
defect (truncated varint, wrong wire type, a command running past the end, no geometry, a gzip bomb, too many layers)
as `MvtError`."""

from __future__ import annotations

import gzip

import pytest

from earthx.readers import mvt
from earthx.readers.mvt import (
    MAX_DECOMPRESSED_BYTES,
    MAX_LAYERS,
    LayerSummary,
    MvtError,
    feature_count,
    summarise,
)


def varint(value: int) -> bytes:
    out = bytearray()
    while value > 0x7F:
        out.append((value & 0x7F) | 0x80)
        value >>= 7
    out.append(value)
    return bytes(out)


def field_varint(number: int, value: int) -> bytes:
    return varint(number << 3) + varint(value)


def field_bytes(number: int, payload: bytes) -> bytes:
    return varint(number << 3 | 2) + varint(len(payload)) + payload


def zigzag(value: int) -> int:
    return (value << 1) ^ (value >> 63)


def command(cid: int, count: int) -> int:
    return count << 3 | cid


def packed(values: list[int]) -> bytes:
    return b"".join(varint(v) for v in values)


def feature(kind: int, geometry: list[int], *, tags: list[int] | None = None, fid: int | None = 1) -> bytes:
    out = b""
    if fid is not None:
        out += field_varint(1, fid)
    if tags is not None:
        out += field_bytes(2, packed(tags))
    out += field_varint(3, kind)
    out += field_bytes(4, packed(geometry))
    return out


def layer(name: str, features: list[bytes], *, extent: int | None = 4096, version: int = 2) -> bytes:
    out = field_varint(15, version) + field_bytes(1, name.encode())
    for f in features:
        out += field_bytes(2, f)
    out += field_bytes(3, b"class") + field_bytes(4, field_bytes(1, b"a"))
    if extent is not None:
        out += field_varint(5, extent)
    return out


def tile(*layers: bytes) -> bytes:
    return b"".join(field_bytes(3, layer_bytes) for layer_bytes in layers)


POINT = feature(1, [command(1, 1), zigzag(25), zigzag(17)], tags=[0, 0])
LINE = feature(2, [command(1, 1), zigzag(2), zigzag(2), command(2, 2), zigzag(3), 0, 0, zigzag(3)])
POLYGON = feature(3, [command(1, 1), zigzag(0), zigzag(0), command(2, 2), zigzag(10), 0, 0, zigzag(10), command(7, 1)])


def test_point_line_polygon_layers() -> None:
    data = tile(layer("pts", [POINT, POINT]), layer("lines", [LINE], extent=512), layer("areas", [POLYGON]))
    assert summarise(data) == [
        LayerSummary("pts", 2, 4096, frozenset({1})),
        LayerSummary("lines", 1, 512, frozenset({2})),
        LayerSummary("areas", 1, 4096, frozenset({3})),
    ]
    assert feature_count(data) == 4


def test_default_extent_and_mixed_geometry_types() -> None:
    data = tile(layer("mixed", [POINT, LINE, POLYGON], extent=None))
    (summary,) = summarise(data)
    assert summary.extent == 4096
    assert summary.geometry_types == frozenset({1, 2, 3})


def test_multipoint_and_empty_tile() -> None:
    multi = feature(1, [command(1, 3)] + [zigzag(1), zigzag(1)] * 3)
    assert summarise(tile(layer("m", [multi])))[0].features == 1
    assert summarise(b"") == []
    assert feature_count(b"") == 0
    assert summarise(tile(layer("empty", []))) == [LayerSummary("empty", 0, 4096, frozenset())]


def test_unknown_and_fixed_width_fields_are_skipped() -> None:
    extra = field_varint(20, 7) + varint(21 << 3 | 1) + b"\x00" * 8 + varint(22 << 3 | 5) + b"\x00" * 4
    data = tile(layer("x", [POINT])) + extra
    assert feature_count(data) == 1
    assert feature_count(tile(layer("x", [POINT + extra]))) == 1


def test_gzip_variant() -> None:
    raw = tile(layer("pts", [POINT]))
    assert summarise(gzip.compress(raw)) == summarise(raw)


def test_gzip_errors() -> None:
    raw = gzip.compress(tile(layer("pts", [POINT])))
    with pytest.raises(MvtError):
        summarise(raw[:-8])  # stream cut off
    with pytest.raises(MvtError):
        summarise(b"\x1f\x8b" + b"garbage")


def test_gzip_bomb() -> None:
    bomb = gzip.compress(b"\x00" * (MAX_DECOMPRESSED_BYTES + 1), compresslevel=9)
    assert len(bomb) < 100_000
    with pytest.raises(MvtError, match="too large"):
        summarise(bomb)


def test_truncated_varint() -> None:
    with pytest.raises(MvtError):
        summarise(b"\x1a\x80")  # field 3 whose length varint never ends
    with pytest.raises(MvtError):
        summarise(b"\x80")  # key never ends
    with pytest.raises(MvtError):
        summarise(b"\x1a" + b"\xff" * 11)  # varint too long


def test_length_runs_past_the_end() -> None:
    with pytest.raises(MvtError):
        summarise(b"\x1a\x10abc")
    with pytest.raises(MvtError):
        summarise(varint(21 << 3 | 1) + b"\x00" * 4)  # fixed64 cut short


def test_wrong_wire_type() -> None:
    with pytest.raises(MvtError):
        summarise(field_varint(3, 5))  # a layer must be length-delimited
    with pytest.raises(MvtError):
        summarise(tile(field_varint(1, 5)))  # the name is a varint
    with pytest.raises(MvtError):
        summarise(tile(field_bytes(5, b"\x01")))  # the extent is length-delimited
    with pytest.raises(MvtError):
        summarise(tile(field_bytes(1, b"n") + field_varint(2, 1)))  # a feature as a varint
    with pytest.raises(MvtError):
        summarise(tile(field_bytes(1, b"n") + field_bytes(2, field_bytes(3, b"\x01"))))  # type length-delimited
    with pytest.raises(MvtError):
        summarise(tile(field_bytes(1, b"n") + field_bytes(2, field_varint(4, 1))))  # geometry as a varint
    with pytest.raises(MvtError):
        summarise(varint(3 << 3 | 3))  # start group


def test_field_number_zero_and_bad_name() -> None:
    with pytest.raises(MvtError):
        summarise(b"\x00\x01")
    with pytest.raises(MvtError):
        summarise(tile(field_bytes(1, b"\xff\xfe")))
    with pytest.raises(MvtError, match="no name"):
        summarise(tile(field_varint(5, 4096)))


@pytest.mark.parametrize(
    "geometry",
    [
        [command(1, 1), zigzag(1)],  # MoveTo announces two integers, one is there
        [command(1, 2), 0, 0, 0],  # two MoveTo points, three integers
        [command(1, 1), 0, 0, command(2, 5), 0, 0],  # LineTo runs past the end
        [command(1, 1), 0, 0, command(2, 1)],  # LineTo without its integers
        [command(1, 1), 0, 0, command(5, 1), 0, 0],  # unknown command
        [command(1, 1), 0, 0, command(1, 0)],  # a command with count 0
        [command(2, 1), 0, 0],  # not starting with MoveTo
    ],
)
def test_broken_geometry_stream(geometry: list[int]) -> None:
    with pytest.raises(MvtError):
        summarise(tile(layer("l", [feature(2, geometry)])))


def test_command_rules_per_geometry_type() -> None:
    with pytest.raises(MvtError):
        summarise(tile(layer("l", [feature(1, [command(1, 1), 0, 0, command(2, 1), 2, 2])])))  # LineTo in a point
    with pytest.raises(MvtError):
        summarise(tile(layer("l", [feature(2, [command(1, 1), 0, 0, command(7, 1)])])))  # ClosePath in a line
    with pytest.raises(MvtError):
        summarise(tile(layer("l", [feature(3, [command(1, 1), 0, 0, command(2, 2), 2, 0, 0, 2, command(7, 2)])])))
    with pytest.raises(MvtError):
        summarise(tile(layer("l", [feature(2, [command(1, 2), 0, 0, 2, 2])])))  # two MoveTo points in a line


def test_empty_geometry() -> None:
    with pytest.raises(MvtError, match="no geometry"):
        summarise(tile(layer("l", [feature(1, [])])))
    no_geometry = field_varint(1, 1) + field_varint(3, 1)
    with pytest.raises(MvtError, match="no geometry"):
        summarise(tile(layer("l", [no_geometry])))


def test_feature_type_missing_or_unknown() -> None:
    with pytest.raises(MvtError):
        summarise(tile(layer("l", [feature(0, [command(1, 1), 0, 0])])))
    with pytest.raises(MvtError):
        summarise(tile(layer("l", [feature(4, [command(1, 1), 0, 0])])))
    with pytest.raises(MvtError):
        summarise(tile(layer("l", [field_bytes(4, packed([command(1, 1), 0, 0]))])))


def test_odd_tags() -> None:
    with pytest.raises(MvtError, match="tags"):
        summarise(tile(layer("l", [feature(1, [command(1, 1), 0, 0], tags=[0])])))


def test_too_many_layers() -> None:
    ok = tile(*[layer(str(i), []) for i in range(MAX_LAYERS)])
    assert len(summarise(ok)) == MAX_LAYERS
    with pytest.raises(MvtError, match="too many layers"):
        summarise(tile(*[layer(str(i), []) for i in range(MAX_LAYERS + 1)]))


def test_too_many_features(monkeypatch: pytest.MonkeyPatch) -> None:
    # The real cap is a million; the same code path is walked with a small one so the test stays fast.
    monkeypatch.setattr(mvt, "MAX_FEATURES", 100)
    one = field_bytes(2, feature(1, [command(1, 1), 0, 0], fid=None))
    body = field_bytes(1, b"l") + one * 100
    assert len(summarise(field_bytes(3, body))) == 1
    with pytest.raises(MvtError, match="too many features"):
        summarise(field_bytes(3, body + one))
    # the cap counts over layers, not per layer
    half = field_bytes(3, field_bytes(1, b"a") + one * 51)
    with pytest.raises(MvtError, match="too many features"):
        summarise(half + half)


def test_feature_cap_is_a_million() -> None:
    assert mvt.MAX_FEATURES == 1_000_000
