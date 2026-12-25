"""Reads of a file on a key host, through ``gateway`` (adr/0034 §5.4; M5-46 plan §2, §3.3, G1 = 1).

GDAL never opens a connection to a key host and never sees a key. ``/vsis3/`` follows an S3 redirect with an
``<Endpoint>`` to any host, signs for it anew and keeps the new endpoint for the whole process, per bucket; there is no
switch against it (GDAL 3.12.2, plan §2). So a file on a key host is opened through a rasterio *opener*: GDAL asks a
Python file object for bytes, and every range that object needs is one ``GET`` with ``Range`` through ``gateway``,
signed there for the first hop only (``gateway.client``). Pinned addresses, the allowlist, the caps per host and the log
line apply to these reads as to every other; a redirect is followed unsigned and its answer is not used.

**What is kept, and for how long.** Each open file object keeps the one window of bytes it fetched last, so that the
many small reads of a TIFF header become one request, and the first bytes of the file: the request that also tells the
size, or the head a :class:`~earthx.readers.head_cache.HeadCache` handed in. Beyond that head (M5-47 H8: the bytes up
to the first data block, ``If-Match`` on every later range, ``412`` drops it) no range is shared between file objects,
opens, threads or users (G1), and nothing else outlives the ``with`` of :func:`keyed_dataset`, except the ranges a
:class:`~earthx.readers.block_cache.BlockCache` keeps for the key that read them, and for no other (M5-47 H30 = 1).

**A key not known on one connection.** Behind the load balancer of CDSE a key is for a while known on some connections
and not on others (M5-47 plan §9.2). A range the provider answers with ``InvalidAccessKeyId`` or
``SignatureDoesNotMatch`` is asked once more over a connection of its own, in the same place of the key (H24 = 1);
only a second refusal fails the read: as ``credential_rejected`` for ``SignatureDoesNotMatch``, as
``credential_unknown`` for ``InvalidAccessKeyId`` (a run tries that once more, M5-48 §2.6).

**In the child of a run** (M5-48 §2.3) :func:`child_via` builds the way of the reads: a gateway of its own with the hosts
of the recipe, on a loop in a thread of its own, the head cache and the run's share of the key's connections; no block
cache, a run reads each block once.

**How many at once.** Every request waits for a place of its user's key (``place``, from
:class:`~earthx.readers.key_limits.KeyLimits`), on the gateway's loop (M5-47 H7).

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
import contextlib
import io
import re
import threading
from collections.abc import Callable, Iterable, Iterator, Mapping
from contextlib import AbstractAsyncContextManager, contextmanager
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any

import rasterio
from rasterio.abc import MultiByteRangeResourceContainer
from rasterio.errors import RasterioError
from rasterio.io import DatasetReader

from earthx.gateway import (
    Gateway,
    GatewayError,
    GatewayResponse,
    Policy,
    Resolver,
    UpstreamError,
    on_a_new_connection,
    resolve_host,
)
from earthx.gateway.sigv4 import S3Signing
from earthx.readers.block_cache import BlockCache, Scope
from earthx.readers.credential import KINDS, Credential, in_use, s3_signing
from earthx.readers.failures import source_failure_kind
from earthx.readers.head_cache import HEAD_MAX_BYTES, Head, HeadCache, header_layout
from earthx.readers.key_limits import KeyLimits

__all__ = [
    "CHUNK_BYTES",
    "Place",
    "INVALID_KEY_CODES",
    "KEYED_GDAL_OPTIONS",
    "KEYED_KINDS",
    "KeyedReadFailed",
    "KeyedVia",
    "child_via",
    "credential_of",
    "hidden_in_logs",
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
#: The most requests that fill a head GDAL did not read without a gap (each at least doubles it, up to the cap).
HEAD_FILL_REQUESTS = 4
#: The S3 codes that say the key itself is not accepted (Otto's measurement M1, 19.12.2026; plan §4.2).
INVALID_KEY_CODES = frozenset({"InvalidAccessKeyId", "SignatureDoesNotMatch"})
#: GDAL's options for a keyed read, set per read with ``rasterio.Env``, never for the process (plan §3.3).
KEYED_GDAL_OPTIONS: dict[str, str] = {
    "CPL_CURL_VERBOSE": "NO",
    "CPL_DEBUG": "OFF",
    "GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR",
}
#: The kinds of :class:`KeyedReadFailed`, besides those of ``readers.failures.SOURCE_KINDS``.
KEYED_KINDS = frozenset(
    {"changed", "credential_rejected", "credential_unknown", "range_ignored", "redirected", "unreadable"}
)
#: The S3 code of a key the provider does not know (yet), as against one whose signature it rejects.
UNKNOWN_KEY_CODE = "InvalidAccessKeyId"
#: A place of the user's key for one request (``KeyLimits.place`` bound to an account and a provider).
Place = Callable[[], AbstractAsyncContextManager[None]]
_SUFFIX = re.compile(r"\.[A-Za-z0-9]{1,5}")
_CONTENT_RANGE = re.compile(r"bytes (\d+)-(\d+)/(\d+)")


@dataclass(frozen=True, slots=True, eq=False)
class KeyedVia:
    """How this process reads with keys: its gateway and that gateway's loop, the head cache and the places per key.
    One per process, built by the service that holds the keys; no key in it."""

    gateway: Gateway
    loop: asyncio.AbstractEventLoop
    heads: HeadCache
    limits: KeyLimits
    #: The ranges read per key (H30); ``None`` keeps none.
    blocks: BlockCache | None = None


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
        return "credential_unknown" if error.code == UNKNOWN_KEY_CODE else "credential_rejected"
    if isinstance(error, (asyncio.TimeoutError, TimeoutError)):
        return "source_timeout"
    return source_failure_kind(error) or "unreadable"


class _Fetch:
    """The requests of one keyed open: one URL, one signing, the gateway's loop."""

    def __init__(
        self,
        gateway: Gateway,
        loop: asyncio.AbstractEventLoop,
        url: str,
        signing: S3Signing,
        *,
        place: Place | None = None,
        if_match: str | None = None,
        keep_prefix: bool = False,
        blocks: BlockCache | None = None,
        scope: Scope | None = None,
    ) -> None:
        self._gateway = gateway
        self._blocks = blocks if scope is not None else None
        self._scope = scope
        self._loop = loop
        self._url = url
        self._signing = signing
        self._place = place or contextlib.nullcontext
        #: The ETag of the cached head this open started from: every range must still be of that file.
        self._if_match = if_match
        #: The first failure of this open, for the error the caller gets.
        self.failure: str | None = None
        #: The ETag of the first answer, and the bytes from 0 on fetched without a gap, for the head cache.
        self.etag: str | None = None
        self.prefix: bytearray | None = bytearray() if keep_prefix else None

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

    async def _get(self, headers: dict[str, str], first_bytes: int) -> GatewayResponse:
        """One signed ``GET`` in a place of the key; a refusal of the key once more over a connection of its own."""
        async with self._place():
            try:
                return await self._gateway.get(
                    self._url, headers=headers, signing=self._signing, kind="keyed", first_bytes=first_bytes
                )
            except UpstreamError as error:
                if error.code not in INVALID_KEY_CODES:
                    raise
            with on_a_new_connection():
                return await self._gateway.get(
                    self._url, headers=headers, signing=self._signing, kind="keyed", first_bytes=first_bytes
                )

    def _kept(self, start: int, end: int) -> bytes | None:
        etag = self._if_match or self.etag
        if self._blocks is None or self._scope is None or not etag:
            return None
        return self._blocks.get(self._scope, self._url, etag, start, end)

    async def range(self, start: int, end: int, *, if_match: str | None = None) -> bytes:
        """Bytes ``start`` to ``end`` (inclusive) of the file, exactly; of the file of ``if_match`` where given."""
        kept = None if if_match else self._kept(start, end)
        if kept is not None:
            self._keep_prefix(start, kept)
            return kept
        headers = {"Range": f"bytes={start}-{end}"}
        if if_match or self._if_match:
            headers["If-Match"] = if_match or self._if_match
        try:
            response = await self._get(headers, end - start + 1)
        except UpstreamError as error:
            if error.status_code != 412:
                raise
            kind = "changed"
        else:
            kind = None
        if kind is not None:
            raise KeyedReadFailed(kind)
        if response.url != self._url:
            raise KeyedReadFailed("redirected")
        if response.status_code != 206:
            raise KeyedReadFailed("range_ignored")
        found = _CONTENT_RANGE.fullmatch(response.headers.get("content-range", ""))
        if found is None or (int(found[1]), int(found[2])) != (start, end) or len(response.content) != end - start + 1:
            raise KeyedReadFailed("range_ignored")
        self._keep_prefix(start, response.content)
        etag = self._if_match or self.etag
        if self._blocks is not None and self._scope is not None and etag:
            self._blocks.put(self._scope, self._url, etag, start, response.content)
        return response.content

    def _keep_prefix(self, start: int, data: bytes) -> None:
        if self.prefix is not None and start == len(self.prefix) < HEAD_MAX_BYTES:
            self.prefix += data[: HEAD_MAX_BYTES - start]

    async def head(self) -> tuple[int, bytes]:
        """The size of the file, from the ``Content-Range`` of its first :data:`CHUNK_BYTES`, and those bytes: the
        header of a TIFF is in them, so the open costs one request, not one for the size and one for the header."""
        response = await self._get({"Range": f"bytes=0-{CHUNK_BYTES - 1}"}, CHUNK_BYTES)
        if response.url != self._url:
            raise KeyedReadFailed("redirected")
        found = _CONTENT_RANGE.fullmatch(response.headers.get("content-range", ""))
        if response.status_code != 206 or found is None or found[1] != "0":
            raise KeyedReadFailed("range_ignored")
        end, size = int(found[2]), int(found[3])
        if end != min(CHUNK_BYTES, size) - 1 or len(response.content) != end + 1:
            raise KeyedReadFailed("range_ignored")
        self.etag = response.headers.get("etag") or None
        if self.prefix is not None:
            self.prefix[:] = response.content
        return size, response.content

    async def ranges(self, spans: list[tuple[int, int]]) -> list[bytes]:
        return list(await asyncio.gather(*(self.range(start, end) for start, end in spans)))

    def fill(self, size: int) -> Head | None:
        """The head of the file, from the bytes kept from 0 on; where GDAL read the header with gaps (its first request
        is :data:`CHUNK_BYTES`, the rest of a header lies where its IFDs point), the missing bytes are fetched, of the
        file of the first ``ETag`` only, in at most :data:`HEAD_FILL_REQUESTS` requests. ``None`` where the file has no
        head to keep: no ``ETag``, no TIFF laid out header first, a header over :data:`HEAD_MAX_BYTES`, or a request
        that failed. A failure here is no failure of the read (M5-47 plan §3.6; Otto's run 2, 21.12.2026)."""
        if self.prefix is None or not self.etag:
            return None
        layout = header_layout(bytes(self.prefix))
        for _ in range(HEAD_FILL_REQUESTS):
            have = len(self.prefix)
            if layout.reason != "short" or layout.needed is None or layout.needed > min(size, HEAD_MAX_BYTES):
                break
            until = min(size, HEAD_MAX_BYTES, max(layout.needed, 2 * have))
            future = asyncio.run_coroutine_threadsafe(self.range(have, until - 1, if_match=self.etag), self._loop)
            try:
                future.result(timeout=REQUEST_TIMEOUT_S)
            except Exception:  # noqa: BLE001 - no head then; the read itself goes on
                future.cancel()
                return None
            layout = header_layout(bytes(self.prefix))
        if layout.end is None or layout.end > len(self.prefix):
            return None
        return Head(size, self.etag, bytes(self.prefix[: layout.end]))


def _spans(start: int, end: int) -> Iterator[tuple[int, int]]:
    """``start`` to ``end`` (inclusive) in requests of at most :data:`MAX_REQUEST_BYTES`."""
    while start <= end:
        last = min(end, start + MAX_REQUEST_BYTES - 1)
        yield start, last
        start = last + 1


class _KeyedFile(io.RawIOBase):
    """The file object GDAL reads: the first bytes of the file, one window of the bytes fetched last, and the ranges
    GDAL asks for together."""

    def __init__(self, fetch: _Fetch, size: int, first: bytes = b"") -> None:
        super().__init__()
        self._fetch = fetch
        self._size = size
        self._first = first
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
        if self._pos + size <= len(self._first):
            data = self._first[self._pos : self._pos + size]
            self._pos += size
            return data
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
        first = len(self._first)
        wanted = [
            (offset, offset + size - 1)
            for offset, size in zip(offsets, sizes, strict=True)
            if size > 0 and offset + size > first
        ]
        merged: list[list[int]] = []
        for start, end in sorted(wanted):
            if merged and start - merged[-1][1] - 1 <= MERGE_GAP_BYTES and end - merged[-1][0] < MAX_REQUEST_BYTES:
                merged[-1][1] = max(merged[-1][1], end)
            else:
                merged.append([start, end])
        spans = [span for start, end in merged for span in _spans(start, min(end, self._size - 1))]
        fetched = self._fetch.wait(self._fetch.ranges(spans)) if spans else []
        pieces = [((0, first - 1), self._first), *zip(spans, fetched, strict=True)] if first else list(zip(spans, fetched, strict=True))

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


def _open(
    url: str,
    signing: S3Signing,
    *,
    gateway: Gateway,
    loop: asyncio.AbstractEventLoop,
    driver: str,
    place: Place | None,
    heads: HeadCache | None,
    blocks: BlockCache | None = None,
    scope: Scope | None = None,
) -> tuple[DatasetReader, _Fetch, Head | None]:
    """The dataset of a keyed open, its requests and the cached head it started from; once more without that head if
    the file changed under it (``412``)."""
    cached = heads.get(url) if heads is not None else None
    name = _name(url)
    kind = "unreadable"
    for head in (cached, None) if cached is not None else (None,):
        fetch = _Fetch(
            gateway, loop, url, signing,
            place=place, if_match=head.etag if head else None, keep_prefix=heads is not None and head is None,
            blocks=blocks, scope=scope,
        )
        try:
            size, first = (head.size, head.data) if head else fetch.wait(fetch.head())
            dataset = rasterio.open(name, opener=_KeyedOpener(name, fetch, size, first), driver=driver)
        except (KeyedReadFailed, RasterioError, GatewayError) as error:
            kind = fetch.failure or (error.kind if isinstance(error, KeyedReadFailed) else "unreadable")
        else:
            if heads is not None and head is None:
                filled = fetch.fill(size)
                if filled is not None:
                    heads.put(url, filled)
            return dataset, fetch, head
        if kind != "changed" or head is None:
            break
        heads.drop(url, head.etag)
    raise KeyedReadFailed(kind)


@contextmanager
def keyed_dataset(
    url: str,
    credential: Credential,
    *,
    region: str,
    gateway: Gateway,
    loop: asyncio.AbstractEventLoop,
    driver: str = "GTiff",
    place: Place | None = None,
    heads: HeadCache | None = None,
    blocks: BlockCache | None = None,
    scope: Scope | None = None,
) -> Iterator[DatasetReader]:
    """Open the file at ``url`` on a key host with ``credential``, signed for ``region``; see the module doc.

    ``driver`` is the one driver GDAL may open it with, never the one it would guess (a VRT could name other files).
    ``place`` is the user's place per request; ``heads`` the cache of heads, which only a caller that checked the key
    of this provider hands in (C1a); ``blocks`` the ranges kept per key, used under ``scope`` only, the key's own (H30).
    Raises :class:`KeyedReadFailed` for every failure of the source, the key or GDAL,
    also from the body of the ``with`` while it reads. A ``changed`` there (the file changed under a cached head) has
    dropped the head: asked again, the read starts afresh.
    """
    try:
        running = asyncio.get_running_loop()
    except RuntimeError:
        running = None
    if running is loop:
        raise RuntimeError("a keyed read waits for the gateway's loop and cannot run on it")
    signing = s3_signing(credential, region)
    kind: str | None = None
    with in_use(credential), rasterio.Env(**KEYED_GDAL_OPTIONS):
        dataset, fetch, head = _open(
            url, signing, gateway=gateway, loop=loop, driver=driver, place=place, heads=heads, blocks=blocks,
            scope=scope,
        )
        try:
            with dataset:
                yield dataset
        except (KeyedReadFailed, RasterioError, GatewayError) as error:
            kind = fetch.failure or (error.kind if isinstance(error, KeyedReadFailed) else "unreadable")
        finally:
            if fetch.failure == "changed" and head is not None and heads is not None:
                heads.drop(url, head.etag)
    if kind is not None:
        raise KeyedReadFailed(kind)


def credential_of(provider: str, kind: str, values: Mapping[str, str]) -> Credential:
    """The :class:`Credential` of a run from the values `api` opened (M5-48 §2.3): just the fields of ``kind``, nothing
    else of what came; :class:`ValueError` (naming no value) if they are not those of the kind."""
    names = KINDS.get(kind)
    if names is None or not isinstance(values, Mapping) or not all(name in values for name in names):
        raise ValueError("the values are not those of a key of this kind")
    return Credential(provider, kind, {name: values[name] for name in names})


@contextmanager
def hidden_in_logs(credential: Credential) -> Iterator[None]:
    """Every log record of the block with the values of ``credential`` hidden, also the core's own (§2.13)."""
    with in_use(credential):
        yield


@contextmanager
def child_via(
    hosts: Iterable[str],
    key_hosts: Mapping[str, str],
    shares: Mapping[str, int],
    *,
    transport: Any = None,
    resolve: Resolver = resolve_host,
) -> Iterator[tuple[KeyedVia, Policy]]:
    """The way of the reads with a key in the child of a run (module doc), and the policy its assets are cleared with:
    ``hosts`` allowed, ``key_hosts`` the hosts the key may go to and their provider, ``shares`` the run's places per
    provider (``job_connections_per_key``). The gateway closes and the loop ends with the block.
    """
    policy = Policy(allowed_hosts=frozenset(hosts), key_hosts=dict(key_hosts), kind="read")
    loop = asyncio.new_event_loop()
    thread = threading.Thread(target=loop.run_forever, name="keyed-reads", daemon=True)
    thread.start()

    async def build() -> Gateway:
        return Gateway(policy, transport=transport, resolve=resolve)

    try:
        gateway = asyncio.run_coroutine_threadsafe(build(), loop).result(timeout=REQUEST_TIMEOUT_S)
        try:
            yield KeyedVia(gateway, loop, HeadCache(), KeyLimits(shares)), policy
        finally:
            with contextlib.suppress(Exception):
                asyncio.run_coroutine_threadsafe(gateway.aclose(), loop).result(timeout=REQUEST_TIMEOUT_S)
    finally:
        loop.call_soon_threadsafe(loop.stop)
        thread.join(timeout=REQUEST_TIMEOUT_S)
        loop.close()
