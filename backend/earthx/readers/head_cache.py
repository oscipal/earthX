"""The head of a file read with a key, kept a few minutes in the process (adr/0034 §7, C1a; M5-47 plan §3.6, H8 = 1).

Opening a COG reads its header first: the IFDs, the GCPs, the tables of tile offsets. For a Sentinel-1 GRD COG that is
a few dozen KiB before the first data block, the same for every user and every tile. :class:`HeadCache` keeps exactly
these bytes, from 0 to the first data block, and nothing of the data (Otto, 20.12.2026: only the head).

**Under which key.** The URL after ``check_url`` and nothing else: no key, no account, no session. The entry carries
the ``ETag`` it was read with; a read that starts from it sends ``If-Match`` with every range, and a ``412`` drops it
(``readers.keyed``). Only a read that passed the check of a valid key of the same provider reaches the cache, as fill
or as hit (C1a, F6): the check is the caller's, before it opens.

**How long, how much.** :data:`HEAD_TTL_S` per entry, at most :data:`HEAD_MAX_BYTES` per file and
:data:`HEAD_CACHE_BYTES` in all, the least recently used going first. One process, memory only.
"""

from __future__ import annotations

import struct
import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass

__all__ = [
    "HEAD_CACHE_BYTES",
    "HEAD_MAX_BYTES",
    "HEAD_TTL_S",
    "LAYOUT_REASONS",
    "Head",
    "HeadCache",
    "HeaderLayout",
    "header_end",
    "header_layout",
]

HEAD_TTL_S = 300.0
HEAD_MAX_BYTES = 512 * 1024
HEAD_CACHE_BYTES = 64 * 1024 * 1024

# The tags whose values point at data: strips and tiles (TIFF 6.0 §3, §15).
_OFFSET_TAGS = frozenset({273, 324})
# Bytes per value of each TIFF type (TIFF 6.0 §2, BigTIFF), and the letters of those an offset can have.
_TYPE_SIZES = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 6: 1, 7: 1, 8: 2, 9: 4, 10: 8, 11: 4, 12: 8, 13: 4, 16: 8, 17: 8, 18: 8}
_OFFSET_LETTERS = {3: "H", 4: "I", 16: "Q"}
_MAX_IFDS = 64
#: Why a prefix gives no head (:attr:`HeaderLayout.reason`): fixed words, for the measuring tool too.
LAYOUT_REASONS = frozenset({"found", "no_tiff", "short", "data_first", "no_data", "unknown_type", "offset_type", "no_end"})


@dataclass(frozen=True, slots=True)
class Head:
    """The first bytes of a file up to its first data block, its size and the ``ETag`` they were read with."""

    size: int
    etag: str
    data: bytes


@dataclass(frozen=True, slots=True)
class HeaderLayout:
    """What ``prefix`` tells of the header of a TIFF: ``end``, where its first data block begins, once every IFD and
    every value it points at lies in ``prefix`` before that block; else ``None`` and the ``reason`` (one of
    :data:`LAYOUT_REASONS`). For ``short``, ``needed`` is the end of the bytes the next missing piece lies in: a
    prefix up to there may hold the header, or show the next piece missing."""

    end: int | None
    reason: str
    needed: int | None = None


def header_end(prefix: bytes) -> int | None:
    """Where the first data block of the TIFF starting with ``prefix`` begins, if the file is laid out header first (as
    a COG is) and every IFD and every value it points at lies inside ``prefix`` before that block; else ``None``, and
    nothing is kept."""
    return header_layout(prefix).end


def header_layout(prefix: bytes) -> HeaderLayout:
    """:func:`header_end` with the reason why not, and how far a prefix must reach for the next piece."""
    try:
        return _header_layout(prefix)
    except (struct.error, IndexError, ValueError):
        return HeaderLayout(None, "no_tiff")


def _short(needed: int) -> HeaderLayout:
    return HeaderLayout(None, "short", needed)


def _header_layout(prefix: bytes) -> HeaderLayout:
    if len(prefix) < 16:
        return _short(16) if prefix[:2] in (b"II", b"MM", b"I", b"M", b"") else HeaderLayout(None, "no_tiff")
    order = {b"II": "<", b"MM": ">"}.get(prefix[:2])
    if order is None:
        return HeaderLayout(None, "no_tiff")
    (version,) = struct.unpack(order + "H", prefix[2:4])
    if version == 42:
        offset_format, count_format, value_count_format, entry_size, inline = "I", "H", "I", 12, 4
        (ifd,) = struct.unpack(order + "I", prefix[4:8])
    elif version == 43:
        offset_format, count_format, value_count_format, entry_size, inline = "Q", "Q", "Q", 20, 8
        (ifd,) = struct.unpack(order + "Q", prefix[8:16])
    else:
        return HeaderLayout(None, "no_tiff")
    count_size, offset_size = struct.calcsize(count_format), struct.calcsize(offset_format)
    value_count_size = struct.calcsize(value_count_format)
    first: int | None = None
    structures = 0
    for _ in range(_MAX_IFDS):
        if ifd == 0:
            if first is None:
                return HeaderLayout(None, "no_data")
            return HeaderLayout(first, "found") if structures <= first else HeaderLayout(None, "data_first")
        if ifd + count_size > len(prefix):
            return _short(ifd + count_size)
        (entries,) = struct.unpack(order + count_format, prefix[ifd : ifd + count_size])
        end = ifd + count_size + entries * entry_size + offset_size
        if end > len(prefix):
            return _short(end)
        structures = max(structures, end)
        for index in range(entries):
            at = ifd + count_size + index * entry_size
            tag, kind = struct.unpack(order + "HH", prefix[at : at + 4])
            if kind not in _TYPE_SIZES:
                return HeaderLayout(None, "unknown_type")
            (count,) = struct.unpack(order + value_count_format, prefix[at + 4 : at + 4 + value_count_size])
            size = _TYPE_SIZES[kind] * count
            values_at = at + 4 + value_count_size
            if size > inline:
                (values_at,) = struct.unpack(order + offset_format, prefix[values_at : values_at + offset_size])
                if values_at + size > len(prefix):
                    return _short(values_at + size)
                structures = max(structures, values_at + size)
            if tag not in _OFFSET_TAGS:
                continue
            if kind not in _OFFSET_LETTERS:
                return HeaderLayout(None, "offset_type")
            raw = prefix[values_at : values_at + size]
            offsets = [value for value in struct.unpack(f"{order}{count}{_OFFSET_LETTERS[kind]}", raw) if value]
            if offsets:
                first = min(offsets) if first is None else min(first, *offsets)
        (ifd,) = struct.unpack(order + offset_format, prefix[end - offset_size : end])
    return HeaderLayout(None, "no_end")


class HeadCache:
    """Heads by URL; see the module doc. Safe across the threads of a process."""

    def __init__(
        self,
        *,
        ttl_s: float = HEAD_TTL_S,
        max_bytes: int = HEAD_CACHE_BYTES,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if ttl_s <= 0 or max_bytes <= 0:
            raise ValueError("a head cache keeps something for some time")
        self._ttl_s = ttl_s
        self._max_bytes = max_bytes
        self._clock = clock
        self._entries: OrderedDict[str, tuple[float, Head]] = OrderedDict()
        self._bytes = 0
        self._lock = threading.Lock()

    def get(self, url: str) -> Head | None:
        with self._lock:
            found = self._entries.get(url)
            if found is None:
                return None
            if self._clock() - found[0] >= self._ttl_s:
                self._remove(url)
                return None
            self._entries.move_to_end(url)
            return found[1]

    def put(self, url: str, head: Head) -> None:
        """Keep ``head`` for ``url``; a head over :data:`HEAD_MAX_BYTES`, or without an ``ETag``, is not kept."""
        if not head.etag or len(head.data) > HEAD_MAX_BYTES or len(head.data) > self._max_bytes:
            return
        with self._lock:
            if url in self._entries:
                self._remove(url)
            self._entries[url] = (self._clock(), head)
            self._bytes += len(head.data)
            while self._bytes > self._max_bytes:
                self._remove(next(iter(self._entries)))

    def drop(self, url: str, etag: str) -> None:
        """Forget the head of ``url`` read with ``etag``: the file changed (``412``). A newer head stays."""
        with self._lock:
            found = self._entries.get(url)
            if found is not None and found[1].etag == etag:
                self._remove(url)

    def __len__(self) -> int:
        with self._lock:
            return len(self._entries)

    def _remove(self, url: str) -> None:
        _, head = self._entries.pop(url)
        self._bytes -= len(head.data)
