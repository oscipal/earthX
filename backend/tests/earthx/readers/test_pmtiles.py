"""T-A: the PMTiles v3 reader (adr/0039 A4): Hilbert ids, header, directories, leaf directories and run lengths on
hand-built archives, malformed input as `PMTilesError`, and a real archive made by tippecanoe from synthetic points."""

from __future__ import annotations

import gzip
import math
import random
import struct
from pathlib import Path

import pytest

from earthx.readers import mvt
from earthx.readers.pmtiles import (
    MAX_DIRECTORY_BYTES,
    Entry,
    PMTilesError,
    PMTilesReader,
    file_reader,
    parse_directory,
    parse_header,
    tile_id_to_zxy,
    zxy_to_tile_id,
)

FIXTURE = Path(__file__).resolve().parents[2] / "fixtures" / "display" / "vector" / "points.pmtiles"
NONE, GZIP = 1, 2


def _varint(value: int) -> bytes:
    out = bytearray()
    while value > 0x7F:
        out.append((value & 0x7F) | 0x80)
        value >>= 7
    out.append(value)
    return bytes(out)


def _encode_directory(entries: list[Entry], compression: int = NONE) -> bytes:
    out = bytearray(_varint(len(entries)))
    previous = 0
    for e in entries:
        out += _varint(e.tile_id - previous)
        previous = e.tile_id
    for e in entries:
        out += _varint(e.run_length)
    for e in entries:
        out += _varint(e.length)
    for i, e in enumerate(entries):
        if i > 0 and e.offset == entries[i - 1].offset + entries[i - 1].length:
            out += _varint(0)
        else:
            out += _varint(e.offset + 1)
    return gzip.compress(bytes(out)) if compression == GZIP else bytes(out)


def _header(
    *,
    root: tuple[int, int] = (127, 0),
    leaves: tuple[int, int] = (0, 0),
    tiles: tuple[int, int] = (0, 0),
    internal: int = NONE,
    tile_compression: int = NONE,
    zooms: tuple[int, int] = (0, 3),
    version: int = 3,
    magic: bytes = b"PMTiles",
) -> bytes:
    return struct.pack(
        "<7sB11QBBBBBBiiiiBii",
        magic,
        version,
        root[0],
        root[1],
        0,
        0,
        leaves[0],
        leaves[1],
        tiles[0],
        tiles[1],
        6,
        6,
        4,
        1,
        internal,
        tile_compression,
        1,
        zooms[0],
        zooms[1],
        80_000_000,
        490_000_000,
        90_000_000,
        500_000_000,
        2,
        85_000_000,
        495_000_000,
    )


def _archive(
    root: list[Entry],
    leaves: bytes = b"",
    tile_data: bytes = b"",
    *,
    internal: int = NONE,
    zooms: tuple[int, int] = (0, 3),
) -> bytes:
    root_bytes = _encode_directory(root, internal)
    leaf_offset = 127 + len(root_bytes)
    data_offset = leaf_offset + len(leaves)
    header = _header(
        root=(127, len(root_bytes)),
        leaves=(leaf_offset, len(leaves)),
        tiles=(data_offset, len(tile_data)),
        internal=internal,
        zooms=zooms,
    )
    return header + root_bytes + leaves + tile_data


class _Source:
    """``read(offset, length)`` over bytes, remembering the calls."""

    def __init__(self, data: bytes) -> None:
        self.data = data
        self.calls: list[tuple[int, int]] = []

    def __call__(self, offset: int, length: int) -> bytes:
        self.calls.append((offset, length))
        return self.data[offset : offset + length]


def _small_archive(internal: int = NONE) -> bytes:
    # Tile data: "AA" "BBB" "C" "D"; tile ids 1..3 share "BBB" (run_length 3); ids 4 and 5 sit in a leaf directory.
    leaf = _encode_directory([Entry(4, 5, 1, 1), Entry(5, 6, 1, 1)], internal)
    root = [Entry(0, 0, 2, 1), Entry(1, 2, 3, 3), Entry(4, 0, len(leaf), 0)]
    return _archive(root, leaf, b"AABBBCD", internal=internal)


def test_hilbert_known_values() -> None:
    assert zxy_to_tile_id(0, 0, 0) == 0
    assert [zxy_to_tile_id(1, *xy) for xy in [(0, 0), (0, 1), (1, 1), (1, 0)]] == [1, 2, 3, 4]
    assert zxy_to_tile_id(2, 0, 0) == 5
    assert tile_id_to_zxy(0) == (0, 0, 0)
    assert [tile_id_to_zxy(i) for i in (1, 2, 3, 4)] == [(1, 0, 0), (1, 0, 1), (1, 1, 1), (1, 1, 0)]


def test_hilbert_round_trip_random() -> None:
    rng = random.Random(20)
    for _ in range(300):
        z = rng.randint(0, 20)
        x, y = rng.randrange(1 << z), rng.randrange(1 << z)
        assert tile_id_to_zxy(zxy_to_tile_id(z, x, y)) == (z, x, y)


def test_hilbert_levels_are_contiguous_and_unique() -> None:
    ids = sorted(zxy_to_tile_id(3, x, y) for x in range(8) for y in range(8))
    first = zxy_to_tile_id(2, 3, 0)  # last tile of z2 is before the first of z3 in id order
    assert ids == list(range(ids[0], ids[0] + 64))
    assert ids[0] > first
    assert tile_id_to_zxy(zxy_to_tile_id(26, (1 << 26) - 1, 5)) == (26, (1 << 26) - 1, 5)


@pytest.mark.parametrize("args", [(27, 0, 0), (-1, 0, 0), (1, 2, 0), (1, 0, 2), (2, -1, 0), (0, 0, 1)])
def test_hilbert_out_of_range(args: tuple[int, int, int]) -> None:
    with pytest.raises(ValueError):
        zxy_to_tile_id(*args)


def test_tile_id_out_of_range() -> None:
    with pytest.raises(ValueError):
        tile_id_to_zxy(-1)
    with pytest.raises(ValueError):
        tile_id_to_zxy(zxy_to_tile_id(26, (1 << 26) - 1, (1 << 26) - 1) + 1_000_000_000_000_000_000)


def test_parse_header() -> None:
    header = parse_header(
        _header(root=(127, 40), leaves=(200, 30), tiles=(300, 99), internal=GZIP, tile_compression=GZIP, zooms=(1, 9))
    )
    assert header.version == 3
    assert (header.root_dir_offset, header.root_dir_length) == (127, 40)
    assert (header.leaf_dirs_offset, header.leaf_dirs_length) == (200, 30)
    assert (header.tile_data_offset, header.tile_data_length) == (300, 99)
    assert (header.addressed_tiles, header.tile_entries, header.tile_contents) == (6, 6, 4)
    assert header.clustered is True
    assert (header.internal_compression, header.tile_compression, header.tile_type) == (GZIP, GZIP, 1)
    assert (header.min_zoom, header.max_zoom, header.center_zoom) == (1, 9, 2)
    assert (header.min_lon, header.min_lat, header.max_lon, header.max_lat) == pytest.approx((8.0, 49.0, 9.0, 50.0))
    assert (header.center_lon, header.center_lat) == pytest.approx((8.5, 49.5))
    with pytest.raises(AttributeError):
        header.version = 2  # type: ignore[misc]


@pytest.mark.parametrize(
    "data",
    [
        _header(magic=b"PMTilez"),
        _header(version=2),
        _header()[:126],
        b"",
        _header(zooms=(5, 2)),
        _header(zooms=(0, 27)),
        _header(root=(127, 0)),
    ],
    ids=["magic", "version", "truncated", "empty", "zoom order", "zoom too high", "no root"],
)
def test_parse_header_malformed(data: bytes) -> None:
    with pytest.raises(PMTilesError):
        parse_header(data)


@pytest.mark.parametrize("compression", [NONE, GZIP])
def test_directory_round_trip(compression: int) -> None:
    entries = [
        Entry(0, 0, 10, 1),
        Entry(3, 10, 20, 4),  # contiguous with the one before: stored as offset 0
        Entry(9, 500, 7, 1),
        Entry(10, 0, 33, 0),
        Entry(1_000_000_000_000, 2**40, 2**33, 2),
    ]
    assert parse_directory(_encode_directory(entries, compression), compression) == entries


def test_directory_empty() -> None:
    assert parse_directory(b"\x00", NONE) == []


def test_directory_malformed() -> None:
    good = _encode_directory([Entry(0, 0, 10, 1), Entry(1, 10, 10, 1), Entry(2, 20, 10, 1)])
    for cut in range(len(good)):
        with pytest.raises(PMTilesError):
            parse_directory(good[:cut], NONE)
    with pytest.raises(PMTilesError):
        parse_directory(good, 0)
    with pytest.raises(PMTilesError):
        parse_directory(good, 3)
    with pytest.raises(PMTilesError):
        parse_directory(good, 4)
    with pytest.raises(PMTilesError):
        parse_directory(b"not gzip at all", GZIP)
    with pytest.raises(PMTilesError):
        parse_directory(gzip.compress(good)[:-6], GZIP)
    with pytest.raises(PMTilesError):
        parse_directory(b"\x80" * 11, NONE)


def test_directory_not_ascending() -> None:
    raw = bytes([2, 1, 0, 1, 1, 5, 5, 1, 6])  # ids 1 and 1
    with pytest.raises(PMTilesError):
        parse_directory(raw, NONE)


def test_directory_first_entry_without_offset() -> None:
    with pytest.raises(PMTilesError):
        parse_directory(bytes([1, 0, 1, 5, 0]), NONE)


def test_directory_entry_cap() -> None:
    with pytest.raises(PMTilesError):
        parse_directory(_varint(2_000_001) + b"\x01" * 100, NONE)
    with pytest.raises(PMTilesError):
        parse_directory(_varint(1_000_000), NONE)  # a count the bytes cannot back


def test_directory_size_cap() -> None:
    bomb = gzip.compress(b"\x00" * (MAX_DIRECTORY_BYTES + 1), compresslevel=9)
    assert len(bomb) < 100_000
    with pytest.raises(PMTilesError):
        parse_directory(bomb, GZIP)
    with pytest.raises(PMTilesError):
        parse_directory(b"\x00" * (MAX_DIRECTORY_BYTES + 1), NONE)


@pytest.mark.parametrize("internal", [NONE, GZIP])
def test_reader_small_archive(internal: int) -> None:
    source = _Source(_small_archive(internal))
    reader = PMTilesReader(source)
    assert source.calls == []  # lazy
    assert reader.header.max_zoom == 3
    assert source.calls == [(0, 16384)]  # the root directory lay in the first read
    assert reader.tile(0, 0, 0) == b"AA"
    # ids 1..3 are one run and share the bytes
    assert reader.tile(1, 0, 0) == reader.tile(1, 0, 1) == reader.tile(1, 1, 1) == b"BBB"
    # ids 4 and 5 are in the leaf directory
    assert reader.tile(1, 1, 0) == b"C"
    assert reader.tile(2, 0, 0) == b"D"
    # id 6 is behind the last entry, id 7 as well
    assert reader.tile(2, 1, 0) is None
    assert reader.locate(0, 0, 0) == (reader.header.tile_data_offset, 2)


def test_reader_leaf_is_cached() -> None:
    source = _Source(_small_archive())
    reader = PMTilesReader(source)
    reader.tile(1, 1, 0)
    reader.tile(2, 0, 0)
    reader.tile(2, 1, 0)
    leaf_offset = reader.header.leaf_dirs_offset
    assert len([c for c in source.calls if c[0] == leaf_offset]) == 1


def test_reader_zoom_outside_range_reads_nothing_more() -> None:
    source = _Source(_small_archive())
    reader = PMTilesReader(source)
    _ = reader.header
    calls = len(source.calls)
    assert reader.tile(4, 0, 0) is None
    assert reader.locate(26, 0, 0) is None
    assert len(source.calls) == calls


def test_reader_zoom_range_lower_bound() -> None:
    reader = PMTilesReader(_Source(_archive([Entry(1, 0, 1, 1)], tile_data=b"X", zooms=(1, 3))))
    assert reader.tile(0, 0, 0) is None
    assert reader.tile(1, 0, 0) == b"X"


def test_reader_tile_outside_grid_is_value_error() -> None:
    reader = PMTilesReader(_Source(_small_archive()))
    with pytest.raises(ValueError):
        reader.tile(1, 2, 0)


def test_reader_root_beyond_first_read() -> None:
    entries = [Entry(i, i, 1, 1) for i in range(0, 5000, 1)]
    entries = [Entry(e.tile_id * 3, e.offset, 1, 1) for e in entries]  # sparse ids make the directory big
    data = _archive(entries, tile_data=bytes(range(256)) * 20, zooms=(0, 6))
    assert len(data) > 16384
    source = _Source(data)
    reader = PMTilesReader(source)
    assert reader.tile(*tile_id_to_zxy(3 * 7)) == bytes([7])
    assert reader.tile(*tile_id_to_zxy(3 * 7 + 1)) is None
    assert any(c[1] == reader.header.root_dir_length for c in source.calls[1:])


def test_reader_malformed_archives() -> None:
    with pytest.raises(PMTilesError):
        PMTilesReader(_Source(b"")).header  # noqa: B018
    with pytest.raises(PMTilesError):
        PMTilesReader(_Source(b"PMTiles" + b"\x03" * 10)).header  # noqa: B018
    good = _small_archive()
    # root directory cut off by the end of the file
    with pytest.raises(PMTilesError):
        PMTilesReader(_Source(good[:130])).tile(0, 0, 0)
    # unknown directory compression in the header
    bad = bytearray(good)
    bad[97] = 4
    with pytest.raises(PMTilesError):
        PMTilesReader(_Source(bytes(bad))).tile(0, 0, 0)
    # tile data cut off
    with pytest.raises(PMTilesError):
        PMTilesReader(_Source(good[:-3])).tile(2, 0, 0)


def test_reader_entry_outside_sections() -> None:
    far = _archive([Entry(0, 0, 100, 1)], tile_data=b"short")
    with pytest.raises(PMTilesError):
        PMTilesReader(_Source(far)).tile(0, 0, 0)
    empty = _archive([Entry(0, 0, 0, 1)], tile_data=b"short")
    with pytest.raises(PMTilesError):
        PMTilesReader(_Source(empty)).tile(0, 0, 0)
    leaf_out = _archive([Entry(0, 50, 20, 0)], leaves=b"", tile_data=b"x")
    with pytest.raises(PMTilesError):
        PMTilesReader(_Source(leaf_out)).tile(0, 0, 0)
    leaf_zero = _archive([Entry(0, 0, 0, 0)], leaves=b"x", tile_data=b"x")
    with pytest.raises(PMTilesError):
        PMTilesReader(_Source(leaf_zero)).tile(0, 0, 0)


def test_reader_leaf_depth_over_four() -> None:
    # One leaf directory that lists itself: any lookup would recurse forever without the depth limit.
    size = len(_encode_directory([Entry(0, 0, 0, 0)]))
    leaf = _encode_directory([Entry(0, 0, size, 0)])
    assert len(leaf) == size
    reader = PMTilesReader(_Source(_archive([Entry(0, 0, size, 0)], leaves=leaf, tile_data=b"x")))
    with pytest.raises(PMTilesError, match="deep"):
        reader.tile(0, 0, 0)


def test_reader_leaf_chain_within_limit() -> None:
    # root -> leaf A -> leaf B -> tile: three directories deep, allowed.
    leaf_b = _encode_directory([Entry(0, 0, 1, 1)])
    leaf_a = _encode_directory([Entry(0, 0, len(leaf_b), 0)])
    # leaf B sits after leaf A in the leaf section; A points at it by offset
    leaf_a = _encode_directory([Entry(0, len(leaf_a), len(leaf_b), 0)])
    leaves = leaf_a + leaf_b
    root = [Entry(0, 0, len(leaf_a), 0)]
    assert PMTilesReader(_Source(_archive(root, leaves=leaves, tile_data=b"Z"))).tile(0, 0, 0) == b"Z"


def test_reader_leaf_cache_is_bounded() -> None:
    leaf = _encode_directory([Entry(0, 0, 1, 1)])
    ids = sorted(zxy_to_tile_id(4, x, y) for x in range(16) for y in range(16))[:70]
    root = [Entry(tile_id, i * len(leaf), len(leaf), 0) for i, tile_id in enumerate(ids)]
    reader = PMTilesReader(_Source(_archive(root, leaves=leaf * 70, tile_data=b"Z", zooms=(0, 4))))
    for tile_id in ids:
        assert reader.locate(*tile_id_to_zxy(tile_id)) is None
        assert len(reader._leaves) <= 64
    assert len(reader._leaves) == 64


def test_file_reader(tmp_path: Path) -> None:
    path = tmp_path / "a.bin"
    path.write_bytes(b"0123456789")
    read = file_reader(path)
    assert read(2, 3) == b"234"
    assert read(8, 10) == b"89"
    assert read(20, 4) == b""


def _tile_of(lon: float, lat: float, z: int) -> tuple[int, int]:
    n = 1 << z
    x = int((lon + 180.0) / 360.0 * n)
    y = int((1.0 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2.0 * n)
    return x, y


def test_real_archive_from_tippecanoe() -> None:
    assert FIXTURE.stat().st_size < 50_000
    reader = PMTilesReader(file_reader(FIXTURE))
    header = reader.header
    assert header.tile_type == 1
    assert (header.min_zoom, header.max_zoom) == (0, 8)
    assert header.min_lon == pytest.approx(8.0, abs=0.1)
    assert header.max_lon == pytest.approx(9.0, abs=0.1)
    assert header.min_lat == pytest.approx(49.0, abs=0.1)
    assert header.max_lat == pytest.approx(50.0, abs=0.1)

    def decoded(raw: bytes | None) -> bytes:
        assert raw is not None
        return gzip.decompress(raw) if header.tile_compression == GZIP else raw

    world = mvt.summarise(decoded(reader.tile(0, 0, 0)))
    assert [layer.name for layer in world] == ["data"]
    assert world[0].features > 0

    x, y = _tile_of(header.center_lon, header.center_lat, 8)
    layers = mvt.summarise(decoded(reader.tile(8, x, y)))
    assert [layer.name for layer in layers] == ["data"]
    assert layers[0].features > 0
    assert layers[0].geometry_types == {1}
    assert mvt.feature_count(decoded(reader.tile(8, x, y))) == layers[0].features

    far_x, far_y = _tile_of(-100.0, 10.0, 8)
    assert reader.tile(8, far_x, far_y) is None
    assert reader.tile(9, 0, 0) is None


def test_tiles_names_every_stored_tile_once_through_the_leaves() -> None:
    reader = PMTilesReader(_Source(_small_archive(GZIP)))
    found = [(tile_id, run, reader.read(offset, length)) for tile_id, run, offset, length in reader.tiles()]
    # A run names its first tile and its length; the two tiles of the leaf follow the root.
    assert found == [(0, 1, b"AA"), (1, 3, b"BBB"), (4, 1, b"C"), (5, 1, b"D")]


def test_tiles_refuses_a_run_that_overlaps_the_next_tile() -> None:
    reader = PMTilesReader(_Source(_archive([Entry(0, 0, 1, 3), Entry(2, 1, 1, 1)], tile_data=b"xy")))
    with pytest.raises(PMTilesError, match="order"):
        list(reader.tiles())


def test_tiles_refuses_a_leaf_whose_ids_fall_back_behind_the_root() -> None:
    leaf = _encode_directory([Entry(0, 1, 1, 1)])
    reader = PMTilesReader(_Source(_archive([Entry(0, 0, 1, 1), Entry(1, 0, len(leaf), 0)], leaves=leaf, tile_data=b"xy")))
    with pytest.raises(PMTilesError, match="order"):
        list(reader.tiles())


def test_tiles_stops_at_its_limit_counting_the_runs() -> None:
    reader = PMTilesReader(_Source(_small_archive()))
    assert len(list(reader.tiles(max_tiles=6))) == 4
    with pytest.raises(PMTilesError, match="more tiles"):
        list(reader.tiles(max_tiles=5))


def test_tiles_refuses_a_directory_that_lists_itself() -> None:
    size = len(_encode_directory([Entry(0, 0, 0, 0)]))
    leaf = _encode_directory([Entry(0, 0, size, 0)])
    reader = PMTilesReader(_Source(_archive([Entry(0, 0, size, 0)], leaves=leaf, tile_data=b"x")))
    with pytest.raises(PMTilesError, match="deep"):
        list(reader.tiles())


def test_tiles_refuses_a_tile_outside_the_data() -> None:
    reader = PMTilesReader(_Source(_archive([Entry(0, 5, 10, 1)], tile_data=b"short")))
    with pytest.raises(PMTilesError, match="outside"):
        list(reader.tiles())


def test_read_of_a_truncated_tile_is_an_error() -> None:
    reader = PMTilesReader(_Source(_small_archive()))
    with pytest.raises(PMTilesError, match="truncated"):
        reader.read(10_000, 4)
