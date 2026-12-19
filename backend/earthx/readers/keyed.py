"""Reads of a file on a key host, through ``gateway`` (adr/0034 §5.4; M5-46 plan §2, §3.3, G1 = 1).

GDAL never opens a connection to a key host and never sees a key. ``/vsis3/`` follows an S3 redirect with an
``<Endpoint>`` to any host, signs for it anew and keeps the new endpoint for the whole process, per bucket; there is no
switch against it (GDAL 3.12.2, plan §2). So a file on a key host is opened through a rasterio *opener*: GDAL asks a
Python file object for bytes, and every range that object needs is one ``GET`` with ``Range`` through ``gateway``,
signed there for the first hop only (``gateway.client``). Pinned addresses, the allowlist, the caps per host and the log
line apply to these reads as to every other; a redirect is followed unsigned and its answer is not used.

**What is kept, and for how long.** Each open file object keeps the one window of bytes it fetched last, so that the
many small reads of a TIFF header become one request; the first window is the request that also tells the size.
Nothing else. No range is shared between file objects, opens,
threads or users (G1: no common range cache for key data in M5-46), and nothing outlives the ``with`` of
:func:`keyed_dataset`.

**Several ranges in one go.** The opener is a :class:`rasterio.abc.MultiByteRangeResourceContainer`, so GDAL hands the
blocks of one read over together (``get_byte_ranges``). S3 answers one range per request, so ranges that lie close are
merged into one request and the rest go at the same time.

**Errors.** Whatever fails, the caller gets :class:`KeyedReadFailed` with a short ``kind`` and nothing else: no excerpt
of the source's answer, no address, no key, no text of GDAL. It is raised outside the ``except`` that caught the cause,
so neither ``__cause__`` nor ``__context__`` holds anything.

**One thread.** A dataset of :func:`keyed_dataset` is read in the thread that opened it: rasterio finds the opener in the
context of that thread. It must not be the thread of ``loop``, which the reads wait for.
"""

from __future__ import annotations

import asyncio
import io
import re
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import PurePosixPath
from typing import Any

import rasterio
from rasterio.abc import MultiByteRangeResourceContainer
from rasterio.errors import RasterioError
from rasterio.io import DatasetReader

from earthx.gateway import Gateway, GatewayError, UpstreamError
from earthx.gateway.sigv4 import S3Signing
from earthx.readers.credential import Credential, in_use, s3_signing
from earthx.readers.failures import source_failure_kind

__all__ = [
    "CHUNK_BYTES",
    "INVALID_KEY_CODES",
    "KEYED_GDAL_OPTIONS",
    "KEYED_KINDS",
    "KeyedReadFailed",
    "keyed_dataset",
]

#: A read that misses the window fetches at least this much, as ``/vsicurl/`` does (``CPL_VSIL_CURL_CHUNK_SIZE``).
CHUNK_BYTES = 16 * 1024
#: Two ranges of one ``get_byte_ranges`` closer than this go as one request; the bytes between are fetched and dropped.
MERGE_GAP_BYTES = 16 * 1024
#: The most one request asks for; a longer range is split.
MAX_REQUEST_BYTES = 4 * 1024 * 1024
#: How long a read waits for one request (or one set of ranges) before it gives up.
REQUEST_TIMEOUT_S = 60.0
#: The S3 codes that say the key itself is not accepted (Otto's measurement M1, 19.12.2026; plan §4.2).
INVALID_KEY_CODES = frozenset({"InvalidAccessKeyId", "SignatureDoesNotMatch"})
#: GDAL's options for a keyed read, set per read with ``rasterio.Env``, never for the process (plan §3.3).
KEYED_GDAL_OPTIONS: dict[str, str] = {
    "CPL_CURL_VERBOSE": "NO",
    "CPL_DEBUG": "OFF",
    "GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR",
}
#: The kinds of :class:`KeyedReadFailed`, besides those of ``readers.failures.SOURCE_KINDS``.
KEYED_KINDS = frozenset({"credential_rejected", "range_ignored", "redirected", "unreadable"})
_SUFFIX = re.compile(r"\.[A-Za-z0-9]{1,5}")
_CONTENT_RANGE = re.compile(r"bytes (\d+)-(\d+)/(\d+)")


class KeyedReadFailed(Exception):
    """A read with a user's key failed; ``kind`` says why and the text says nothing more."""

    def __init__(self, kind: str) -> None:
        super().__init__(f"read with a key failed: {kind}")
        self.kind = kind


def failure_kind(error: BaseException) -> str:
    """The kind of a failed request through ``gateway`` with a key."""
    if isinstance(error, KeyedReadFailed):
        return error.kind
    if isinstance(error, UpstreamError) and error.code in INVALID_KEY_CODES:
        return "credential_rejected"
    if isinstance(error, (asyncio.TimeoutError, TimeoutError)):
        return "source_timeout"
    return source_failure_kind(error) or "unreadable"


class _Fetch:
    """The requests of one keyed open: one URL, one signing, the gateway's loop."""

    def __init__(self, gateway: Gateway, loop: asyncio.AbstractEventLoop, url: str, signing: S3Signing) -> None:
        self._gateway = gateway
        self._loop = loop
        self._url = url
        self._signing = signing
        #: The first failure of this open, for the error the caller gets.
        self.failure: str | None = None

    def wait(self, coroutine: Any) -> Any:
        future = asyncio.run_coroutine_threadsafe(coroutine, self._loop)
        kind = None
        try:
            return future.result(timeout=REQUEST_TIMEOUT_S)
        except BaseException as error:  # noqa: BLE001 - every failure becomes a kind, nothing of it goes on
            future.cancel()
            kind = failure_kind(error)
        self.failure = self.failure or kind
        raise KeyedReadFailed(kind)

    async def range(self, start: int, end: int) -> bytes:
        """Bytes ``start`` to ``end`` (inclusive) of the file, exactly."""
        response = await self._gateway.get(
            self._url,
            headers={"Range": f"bytes={start}-{end}"},
            signing=self._signing,
            kind="keyed",
            first_bytes=end - start + 1,
        )
        if response.url != self._url:
            raise KeyedReadFailed("redirected")
        if response.status_code != 206:
            raise KeyedReadFailed("range_ignored")
        found = _CONTENT_RANGE.fullmatch(response.headers.get("content-range", ""))
        if found is None or (int(found[1]), int(found[2])) != (start, end) or len(response.content) != end - start + 1:
            raise KeyedReadFailed("range_ignored")
        return response.content

    async def head(self) -> tuple[int, bytes]:
        """The size of the file, from the ``Content-Range`` of its first :data:`CHUNK_BYTES`, and those bytes: the
        header of a TIFF is in them, so the open costs one request, not one for the size and one for the header."""
        response = await self._gateway.get(
            self._url,
            headers={"Range": f"bytes=0-{CHUNK_BYTES - 1}"},
            signing=self._signing,
            kind="keyed",
            first_bytes=CHUNK_BYTES,
        )
        if response.url != self._url:
            raise KeyedReadFailed("redirected")
        found = _CONTENT_RANGE.fullmatch(response.headers.get("content-range", ""))
        if response.status_code != 206 or found is None or found[1] != "0":
            raise KeyedReadFailed("range_ignored")
        end, size = int(found[2]), int(found[3])
        if end != min(CHUNK_BYTES, size) - 1 or len(response.content) != end + 1:
            raise KeyedReadFailed("range_ignored")
        return size, response.content

    async def ranges(self, spans: list[tuple[int, int]]) -> list[bytes]:
        return list(await asyncio.gather(*(self.range(start, end) for start, end in spans)))


def _spans(start: int, end: int) -> Iterator[tuple[int, int]]:
    """``start`` to ``end`` (inclusive) in requests of at most :data:`MAX_REQUEST_BYTES`."""
    while start <= end:
        last = min(end, start + MAX_REQUEST_BYTES - 1)
        yield start, last
        start = last + 1


class _KeyedFile(io.RawIOBase):
    """The file object GDAL reads: one window of the bytes fetched last, and the ranges GDAL asks for together."""

    def __init__(self, fetch: _Fetch, size: int, first: bytes = b"") -> None:
        super().__init__()
        self._fetch = fetch
        self._size = size
        self._pos = 0
        self._window_start = 0
        self._window = first

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return True

    def tell(self) -> int:
        return self._pos

    def seek(self, offset: int, whence: int = io.SEEK_SET) -> int:
        base = {io.SEEK_SET: 0, io.SEEK_CUR: self._pos, io.SEEK_END: self._size}[whence]
        if base + offset < 0:
            raise OSError("seek before the start of the file")
        self._pos = base + offset
        return self._pos

    def read(self, size: int | None = -1) -> bytes:
        if size is None or size < 0:
            size = self._size - self._pos
        size = min(size, max(self._size - self._pos, 0))
        if size == 0:
            return b""
        offset = self._pos - self._window_start
        if not (0 <= offset and offset + size <= len(self._window)):
            end = min(self._size, self._pos + max(size, CHUNK_BYTES)) - 1
            self._window_start = self._pos
            self._window = b"".join(self._fetch.wait(self._fetch.ranges(list(_spans(self._pos, end)))))
            offset = 0
        data = self._window[offset : offset + size]
        self._pos += len(data)
        return data

    def readinto(self, buffer: Any) -> int:
        data = self.read(len(buffer))
        buffer[: len(data)] = data
        return len(data)

    def get_byte_ranges(self, offsets: list[int], sizes: list[int]) -> list[bytes]:
        wanted = [(offset, offset + size - 1) for offset, size in zip(offsets, sizes, strict=True) if size > 0]
        merged: list[list[int]] = []
        for start, end in sorted(wanted):
            if merged and start - merged[-1][1] - 1 <= MERGE_GAP_BYTES and end - merged[-1][0] < MAX_REQUEST_BYTES:
                merged[-1][1] = max(merged[-1][1], end)
            else:
                merged.append([start, end])
        spans = [span for start, end in merged for span in _spans(start, min(end, self._size - 1))]
        fetched = self._fetch.wait(self._fetch.ranges(spans))
        pieces = list(zip(spans, fetched, strict=True))

        def cut(offset: int, size: int) -> bytes:
            out = bytearray()
            for (start, end), data in pieces:
                if start <= offset + len(out) <= end and len(out) < size:
                    begin = offset + len(out) - start
                    out += data[begin : begin + size - len(out)]
            return bytes(out)

        return [cut(offset, size) if size > 0 else b"" for offset, size in zip(offsets, sizes, strict=True)]


class _KeyedOpener(MultiByteRangeResourceContainer):
    """The one file of a keyed open; every other path does not exist (no sidecar, no listing)."""

    def __init__(self, name: str, fetch: _Fetch, size: int, first: bytes) -> None:
        self._name = name
        self._fetch = fetch
        self._size = size
        self._first = first

    def _known(self, path: str) -> bool:
        return path == self._name

    def open(self, path: str, mode: str = "rb", **_: Any) -> _KeyedFile:
        if not self._known(path) or any(flag in mode for flag in "wax+"):
            raise FileNotFoundError("no such file")
        return _KeyedFile(self._fetch, self._size, self._first)

    def isfile(self, path: str) -> bool:
        return self._known(path)

    def isdir(self, path: str) -> bool:
        return False

    def ls(self, path: str) -> list[str]:
        return []

    def mtime(self, path: str) -> int:
        return 0

    def rm(self, path: str) -> None:
        raise PermissionError("a keyed file is read only")

    def size(self, path: str) -> int:
        if not self._known(path):
            raise FileNotFoundError("no such file")
        return self._size


def _name(url: str) -> str:
    """The name GDAL sees: no host, no bucket, no key; only the suffix of the file, for the driver."""
    suffix = PurePosixPath(url.partition("?")[0]).suffix
    return "keyed/asset" + (suffix if _SUFFIX.fullmatch(suffix) else "")


@contextmanager
def keyed_dataset(
    url: str,
    credential: Credential,
    *,
    region: str,
    gateway: Gateway,
    loop: asyncio.AbstractEventLoop,
    driver: str = "GTiff",
) -> Iterator[DatasetReader]:
    """Open the file at ``url`` on a key host with ``credential``, signed for ``region``; see the module doc.

    ``driver`` is the one driver GDAL may open it with, never the one it would guess (a VRT could name other files).
    Raises :class:`KeyedReadFailed` for every failure of the source, the key or GDAL, also from the body of the
    ``with`` while it reads.
    """
    try:
        running = asyncio.get_running_loop()
    except RuntimeError:
        running = None
    if running is loop:
        raise RuntimeError("a keyed read waits for the gateway's loop and cannot run on it")
    signing = s3_signing(credential, region)
    fetch = _Fetch(gateway, loop, url, signing)
    kind: str | None = None
    with in_use(credential), rasterio.Env(**KEYED_GDAL_OPTIONS):
        try:
            name = _name(url)
            opener = _KeyedOpener(name, fetch, *fetch.wait(fetch.head()))
            with rasterio.open(name, opener=opener, driver=driver) as dataset:
                yield dataset
        except (KeyedReadFailed, RasterioError, GatewayError) as error:
            kind = fetch.failure or (error.kind if isinstance(error, KeyedReadFailed) else "unreadable")
    if kind is not None:
        raise KeyedReadFailed(kind)
