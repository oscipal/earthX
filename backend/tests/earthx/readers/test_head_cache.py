"""The head cache of reads with a key and where a TIFF's first data block begins (M5-47 plan §3.6, H8 = 1)."""

from __future__ import annotations

import struct

import numpy
import pytest
from rasterio.io import MemoryFile
from rasterio.transform import from_origin

from earthx.readers.head_cache import HEAD_MAX_BYTES, LAYOUT_REASONS, Head, HeadCache, header_end, header_layout
from tests.earthx.readers.keyed_support import random_cog


def _first_blocks(data: bytes) -> list[int]:
    """The offset of the first block of the full image and of each overview, as GDAL names them."""
    with MemoryFile(data) as memory:
        with memory.open() as dataset:
            levels = len(dataset.overviews(1))
        found = []
        for level in (None, *range(levels)):
            with memory.open(overview_level=level) as dataset:
                found.append(int(dataset.get_tag_item("BLOCK_OFFSET_0_0", "TIFF", bidx=1)))
    return found


def _cog(bigtiff: str) -> bytes:
    with MemoryFile() as memory:
        with memory.open(
            driver="COG", width=512, height=512, count=1, dtype="uint16", BLOCKSIZE=128, COMPRESS="ZSTD",
            BIGTIFF=bigtiff, OVERVIEWS="AUTO", crs="EPSG:3857", transform=from_origin(0, 5120, 10, 10),
        ) as dataset:
            dataset.write(numpy.random.default_rng(7).integers(1, 999, (1, 512, 512), dtype="uint16"))
        return memory.read()


class TestWhereTheDataBegins:
    @pytest.mark.parametrize("bigtiff", ["NO", "YES"])
    def test_it_is_the_first_block_of_any_level_and_no_byte_of_data_lies_before(self, bigtiff: str) -> None:
        data = _cog(bigtiff)
        end = header_end(data)
        assert end is not None and end == min(_first_blocks(data))

    def test_a_tiff_with_its_ifd_after_the_data_has_no_head(self) -> None:
        # The block at 16, the IFD behind it at 32: a head up to the block would not hold the IFD.
        entry = struct.pack("<HHII", 324, 4, 1, 16)
        prefix = b"II*\x00" + struct.pack("<I", 32) + b"\x00" * 24 + struct.pack("<H", 1) + entry + struct.pack("<I", 0)
        assert header_end(prefix) is None

    def test_the_cog_of_the_keyed_tests_has_its_header_in_the_first_window(self) -> None:
        data = random_cog(512, 128)
        end = header_end(data)
        assert end is not None and end < 16 * 1024

    def test_a_prefix_that_ends_inside_an_ifd_gives_nothing(self) -> None:
        data = _cog("NO")
        assert header_end(data[:40]) is None

    @pytest.mark.parametrize(
        "prefix",
        [b"", b"PK\x03\x04" + b"\x00" * 60, b"II\x2b\x00" + b"\x00" * 4, b"II\x2a\x00\xff\xff\xff\x7f", b"II\x63\x00" + b"\x00" * 8],
        ids=["empty", "zip", "bigtiff-cut", "ifd-beyond", "no-tiff-version"],
    )
    def test_what_is_no_tiff_or_cut_off_gives_nothing(self, prefix: bytes) -> None:
        assert header_end(prefix) is None

    def test_an_ifd_chain_that_loops_ends_without_hanging(self) -> None:
        # One IFD with no entries whose next IFD is itself.
        prefix = b"II*\x00" + struct.pack("<I", 8) + struct.pack("<H", 0) + struct.pack("<I", 8)
        assert header_end(prefix) is None

    def test_an_unknown_type_gives_nothing(self) -> None:
        entry = struct.pack("<HHII", 999, 99, 1, 0)
        prefix = b"II*\x00" + struct.pack("<I", 8) + struct.pack("<H", 1) + entry + struct.pack("<I", 0)
        assert header_end(prefix) is None

    def test_an_offset_table_outside_the_prefix_gives_nothing(self) -> None:
        # Tag 324 with two LONG values stored at 4000, beyond the prefix.
        entry = struct.pack("<HHII", 324, 4, 2, 4000)
        prefix = b"II*\x00" + struct.pack("<I", 8) + struct.pack("<H", 1) + entry + struct.pack("<I", 0)
        assert header_end(prefix) is None

    def test_an_offset_of_another_type_than_short_long_or_long8_gives_nothing(self) -> None:
        entry = struct.pack("<HHII", 324, 2, 1, 7)
        prefix = b"II*\x00" + struct.pack("<I", 8) + struct.pack("<H", 1) + entry + struct.pack("<I", 0)
        assert header_end(prefix) is None


class TestWhyNot:
    """The reason and the reach of :func:`header_layout`: what the open fills and what the measuring tool reports."""

    def test_a_whole_header_is_found_where_header_end_finds_it(self) -> None:
        data = _cog("NO")
        assert header_layout(data).reason == "found" and header_layout(data).end == header_end(data)

    def test_a_cut_header_is_short_and_names_how_far_the_next_piece_reaches(self) -> None:
        data = _cog("NO")
        end = header_end(data)
        assert end is not None
        prefix = data[:40]
        for _ in range(16):
            layout = header_layout(prefix)
            if layout.reason != "short":
                break
            assert layout.needed is not None and layout.needed > len(prefix)
            prefix = data[: layout.needed]
        assert header_layout(prefix).reason == "found" and len(prefix) <= end

    def test_an_ifd_after_the_data_is_data_first(self) -> None:
        entry = struct.pack("<HHII", 324, 4, 1, 16)
        prefix = b"II*\x00" + struct.pack("<I", 32) + b"\x00" * 24 + struct.pack("<H", 1) + entry + struct.pack("<I", 0)
        assert header_layout(prefix).reason == "data_first"

    @pytest.mark.parametrize(
        ("prefix", "reason"),
        [
            (b"PK\x03\x04" + b"\x00" * 60, "no_tiff"),
            (b"II\x2a\x00" + struct.pack("<I", 8) + struct.pack("<H", 1) + struct.pack("<HHII", 999, 99, 1, 0) + b"\0" * 4, "unknown_type"),
            (b"II\x2a\x00" + struct.pack("<I", 8) + struct.pack("<H", 1) + struct.pack("<HHII", 324, 2, 1, 7) + b"\0" * 4, "offset_type"),
            (b"II\x2a\x00" + struct.pack("<I", 8) + struct.pack("<H", 0) + struct.pack("<I", 0) + b"\0" * 4, "no_data"),
            (b"II\x2a\x00" + struct.pack("<I", 8) + struct.pack("<H", 0) + struct.pack("<I", 8) + b"\0" * 4, "no_end"),
        ],
        ids=["zip", "unknown-type", "offset-type", "no-data", "loop"],
    )
    def test_every_other_reason_is_one_word_of_the_list(self, prefix: bytes, reason: str) -> None:
        layout = header_layout(prefix)
        assert layout.reason == reason and layout.end is None and reason in LAYOUT_REASONS


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


class TestTheCache:
    def test_a_head_comes_back_for_its_url_only(self) -> None:
        cache = HeadCache()
        cache.put("https://a/x.tif", Head(10, '"e"', b"II*"))
        assert cache.get("https://a/x.tif") == Head(10, '"e"', b"II*")
        assert cache.get("https://a/y.tif") is None

    def test_it_is_gone_after_five_minutes(self) -> None:
        clock = Clock()
        cache = HeadCache(clock=clock)
        cache.put("u", Head(1, '"e"', b"x"))
        clock.now = 299.9
        assert cache.get("u") is not None
        clock.now = 300.0
        assert cache.get("u") is None and len(cache) == 0

    def test_the_least_recently_used_goes_first_when_it_is_full(self) -> None:
        cache = HeadCache(max_bytes=10)
        cache.put("a", Head(1, '"e"', b"12345"))
        cache.put("b", Head(1, '"e"', b"12345"))
        cache.get("a")
        cache.put("c", Head(1, '"e"', b"12345"))
        assert cache.get("a") is not None and cache.get("b") is None and cache.get("c") is not None

    @pytest.mark.parametrize("head", [Head(1, "", b"x"), Head(1, '"e"', b"x" * (HEAD_MAX_BYTES + 1))], ids=["no-etag", "too-big"])
    def test_a_head_without_etag_or_over_the_cap_is_not_kept(self, head: Head) -> None:
        cache = HeadCache()
        cache.put("u", head)
        assert cache.get("u") is None

    def test_a_drop_removes_only_the_head_of_that_etag(self) -> None:
        cache = HeadCache()
        cache.put("u", Head(1, '"new"', b"x"))
        cache.drop("u", '"old"')
        assert cache.get("u") is not None
        cache.drop("u", '"new"')
        assert cache.get("u") is None

    def test_a_second_put_replaces_the_first_and_counts_once(self) -> None:
        cache = HeadCache(max_bytes=6)
        cache.put("u", Head(1, '"a"', b"12345"))
        cache.put("u", Head(1, '"b"', b"12345"))
        assert cache.get("u") == Head(1, '"b"', b"12345") and len(cache) == 1

    @pytest.mark.parametrize(("ttl", "size"), [(0, 1), (1, 0), (-1, 1)])
    def test_a_cache_that_keeps_nothing_is_refused(self, ttl: float, size: int) -> None:
        with pytest.raises(ValueError):
            HeadCache(ttl_s=ttl, max_bytes=size)
