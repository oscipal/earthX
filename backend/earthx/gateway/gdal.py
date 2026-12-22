"""Central GDAL configuration for remote reads (adr/0001 Z8).

The VSI cache is a read cache over immutable remote objects and may stay; what
moves here is its configuration, out of the prototype's ``cog.py`` and into the
one module that decides about outgoing traffic (KLAERUNGEN B8). No token: token
logic is not part of the gateway and not part of the target architecture at all
(ENTSCHEIDUNGEN §3).

**What this cannot do.** GDAL resolves the name itself and follows redirects
itself, so neither the address pinning nor the redirect loop from
:mod:`earthx.gateway.client` reaches it. B8 says so plainly: the network policy
in M6 is what closes that. Until then the one guarantee here is that a URL has
passed :func:`earthx.gateway.check_url` before GDAL sees it — which is why
:func:`vsicurl_path` takes a :class:`CheckedUrl` and nothing else.
"""

from __future__ import annotations

import logging
import os
import re
import threading
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager

from earthx.gateway.checks import CheckedUrl
from earthx.gateway.policy import Policy

# Unchanged from the prototype: a read cache over immutable remote objects
# (adr/0001 Z8), 64 MiB per environment.
VSI_CACHE_BYTES = 64 * 1024 * 1024

# The global ``/vsicurl/`` region cache of the tiler (NM4-26 §8–§10, §18). GDAL's default is 16 MB and
# it reads the size once per process, in a static initializer (``port/cpl_vsil_curl.cpp`` of GDAL
# 3.12.2, l. 133–214), so it belongs in both tiler profiles: the first ``/vsicurl/`` access of the
# process may be a crop.
TILER_CURL_CACHE_BYTES = 256 * 1024 * 1024
#: The variable that sets that size in MB for the process (QS-6 F3); unset means :data:`TILER_CURL_CACHE_BYTES`.
TILER_CURL_CACHE_ENV = "EARTHX_TILER_CURL_CACHE_MB"
_MAX_CURL_CACHE_MB = 4096
_DIGITS = re.compile(r"[0-9]{1,6}")

# GDAL (3.10 and later) drops everything it kept of an address when a response says ``Cache-Control: no-cache``: the
# size and every range, as soon as the file is closed (``port/cpl_vsil_curl.cpp`` of 3.12.2, l. 522-525 and 1452-1458).
# The tiler opens the file for each tile, so each tile of such a source starts from nothing. The option is read for each
# response, in the calling thread. It is named in the code and not in ``configoptions.rst`` (QS-6 plan §2.1).
HONOR_CACHE_CONTROL = "CPL_VSIL_CURL_HONOR_CACHE_CONTROL"

# Both spellings, because the prototype carried both and GDAL matches the
# extension as written.
ALLOWED_EXTENSIONS = ".tif,.tiff,.TIF,.TIFF"


def gdal_options(policy: Policy) -> dict[str, str]:
    """The GDAL and VSI settings for reading a remote COG.

    Returned as a plain dict rather than a ``rasterio.Env``: the settings are
    checkable without GDAL installed, and `readers` builds the environment.
    """
    return {
        # A range read must not turn into a directory listing of the bucket.
        "GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR",
        "CPL_VSIL_CURL_ALLOWED_EXTENSIONS": ALLOWED_EXTENSIONS,
        "GDAL_HTTP_MULTIRANGE": "YES",
        "GDAL_HTTP_MERGE_CONSECUTIVE_RANGES": "YES",
        "GDAL_HTTP_VERSION": "2",
        "VSI_CACHE": "TRUE",
        "VSI_CACHE_SIZE": str(VSI_CACHE_BYTES),
        # The same limits the client keeps, so the numbers live in one place.
        "GDAL_HTTP_CONNECTTIMEOUT": str(int(policy.connect_timeout_s)),
        "GDAL_HTTP_TIMEOUT": str(int(policy.read_timeout_s)),
        "GDAL_HTTP_MAX_RETRY": "2",
        "GDAL_HTTP_RETRY_DELAY": "1",
        # Named rather than left to the default, because switching it on would
        # quietly drop certificate verification.
        "GDAL_HTTP_UNSAFESSL": "NO",
        # GDAL opens its own connections; the same User-Agent as the client (adr/0025 F9).
        "GDAL_HTTP_USERAGENT": policy.user_agent,
    }


def tiler_curl_cache_bytes(environ: Mapping[str, str] | None = None) -> int:
    """The size of GDAL's ``/vsicurl/`` region cache for this process: ``EARTHX_TILER_CURL_CACHE_MB`` in MB, else 256 MB.

    GDAL reads it once per process, so a change takes a restart. A bad value stops the start; the error names the
    variable, never the value.
    """
    raw = (environ if environ is not None else os.environ).get(TILER_CURL_CACHE_ENV, "").strip()
    if not raw:
        return TILER_CURL_CACHE_BYTES
    if not _DIGITS.fullmatch(raw) or not 16 <= int(raw) <= _MAX_CURL_CACHE_MB:
        raise ValueError(f"{TILER_CURL_CACHE_ENV}: a whole number of MB from 16 to {_MAX_CURL_CACHE_MB}")
    return int(raw) * 1024 * 1024


def listed_raster_gdal_options(policy: Policy, *, ignore_no_cache: bool) -> dict[str, str]:
    """:func:`tile_gdal_options` for a raster file of a listed entry read in place (QS-6).

    With ``ignore_no_cache`` GDAL keeps the size and the ranges of the file across tiles although its source says
    ``Cache-Control: no-cache``. Only the tile route of such a file sets it, per read with ``rasterio.Env``, and only where
    the process holds the version of the file for each address (``readers.source_versions``): no other read, no copy and no
    job ignores that header. It sends fewer requests, never more; every request still passes ``check_url`` and the places
    of ``gateway``.
    """
    options = tile_gdal_options(policy)
    if ignore_no_cache:
        options[HONOR_CACHE_CONTROL] = "NO"
    return options


def tile_gdal_options(policy: Policy) -> dict[str, str]:
    """:func:`gdal_options` for the tile routes of `tiler`: serial reads and a cache that holds (NM4-26 §8–§10).

    With ``GDAL_HTTP_MULTIRANGE=YES`` the GeoTIFF driver fetches the blocks of a tile in parallel
    through ``VSICurlHandle::ReadMultiRange`` (GDAL 3.12.2, ``port/cpl_vsil_curl.cpp`` l. 2507–2772),
    which neither reads nor fills the global ``/vsicurl/`` region cache; the bytes it fetched are gone
    when the read ends. The next tile over fetches the same blocks again: 1.72 GB from the source for a
    view of 13 scenes that needs 284 MB. ``SERIAL`` goes through ``VSICurlHandle::Read()`` (l. 2361),
    which reads the cache (l. 2402) and fills it (l. 2350), so each byte is fetched once; the tiles are
    byte-identical (adr/0014 §6.3 is untouched). It only helps with a cache that holds the blocks of a
    view, which is why the size comes with it (:data:`TILER_CURL_CACHE_BYTES`); either alone leaves most of the
    double fetching (measured: 1.75 GB with ``SERIAL`` only, 1.18 GB with the cache only).

    ``rasterio.Env`` sets its options per thread and GDAL reads ``GDAL_HTTP_MULTIRANGE`` at every call, in
    the calling thread (l. 2523). That is what lets the crop of the same process keep ``YES``
    (:func:`crop_gdal_options`). The worker and the runner build on :func:`gdal_options` and are not
    touched by this (``readers.process_gdal_options``).
    """
    return {
        **gdal_options(policy),
        "CPL_VSIL_CURL_CACHE_SIZE": str(tiler_curl_cache_bytes()),
        "GDAL_HTTP_MULTIRANGE": "SERIAL",
    }


def crop_gdal_options(policy: Policy) -> dict[str, str]:
    """:func:`gdal_options` for the AOI crop of `tiler`: the base ``MULTIRANGE`` and the tile cache size.

    A crop reads many blocks at once and gains from fetching them in parallel: measured with
    ``SERIAL`` a 0.3° crop took 17 % longer (NM4-26 §13, §18 point 1). So only the tiles change their
    ``MULTIRANGE`` (:func:`tile_gdal_options`). The cache size is in this profile too, though the crop
    does not use the cache itself: GDAL reads ``CPL_VSIL_CURL_CACHE_SIZE`` once per process (l. 133–214),
    and the first ``/vsicurl/`` access of the process may be a crop, which would fix the 16 MB for the
    tiles after it.
    """
    return {**gdal_options(policy), "CPL_VSIL_CURL_CACHE_SIZE": str(tiler_curl_cache_bytes())}


def vsicurl_path(checked: CheckedUrl) -> str:
    """Turn a cleared URL into the ``/vsicurl/`` path GDAL reads.

    Takes a :class:`CheckedUrl` on purpose: the only way to hold one is to have
    passed :func:`earthx.gateway.check_url`, so a raw string cannot reach GDAL
    by way of this module. The name stays in the path — GDAL does its own DNS
    and its own TLS, and an address here would break the certificate check.
    """
    if not isinstance(checked, CheckedUrl):
        raise TypeError("a GDAL path is built from a CheckedUrl, not from a plain string")
    return f"/vsicurl/{checked.url}"


# The range of one request in GDAL's debug line; the address that follows it is never read.
_DOWNLOADING = re.compile(r"Downloading ((?:\d+-\d+(?:,\s*)?)+)")
_RANGE = re.compile(r"(\d+)-(\d+)")
# The size of a file, asked once when it is opened (a ``HEAD``, or with ``CPL_VSIL_CURL_USE_HEAD=NO`` a ``GET`` that GDAL
# breaks off); one line however many attempts it took (M5-37).
_SIZE_PROBE = re.compile(r"VSICURL: GetFileSize\(")
# One more attempt of the request before it. A range read logs each attempt with a ``Downloading`` line of its own; the
# attempts of a size probe log only this line, before the one ``GetFileSize`` line (GDAL 3.12, measured in M5-37).
_RETRYING = re.compile(r"Retrying again in")
_GOT = re.compile(r"Got response_code=(\d+)")
_COMPLETED = re.compile(r"VSICURL: Download completed")
# The header line of a response in GDAL's debug lines (``CPL_CURL_VERBOSE=YES``), exactly the value GDAL acts on.
_NO_CACHE = re.compile(r"CURL_INFO_HEADER_IN: Cache-Control:\s*no-cache\s*$", re.IGNORECASE)
_GDAL_LOGGER = "rasterio"
_counting_lock = threading.Lock()
# The logger is shared by the process: how many counters are in, and what it was before the first one.
_users = 0
_saved: tuple[int, bool] = (logging.NOTSET, True)


class _Lines:
    """The requests and bytes of one thread's GDAL lines, in the order GDAL logged them.

    Every request GDAL makes to the source counts (M5-37, Otto 17.11.2026): each ``Downloading a-b[, c-d]`` line (a range
    read, each attempt its own line), each ``GetFileSize(`` line (the size probe when a file is opened), and each
    ``Retrying again`` line that does not follow a range read still under way (an attempt of a size probe, which has no
    line of its own). A range read is under way from its ``Downloading`` line until a ``Got response_code=2xx`` or, for
    several ranges at once, ``Download completed``.
    """

    def __init__(self) -> None:
        self.requests = 0
        #: Of those, the ones that ask for the size of the file (``HEAD``, or the ``GET`` GDAL breaks off); the others
        #: read ranges.
        self.sizes = 0
        self.bytes = 0
        #: Whether a response said ``Cache-Control: no-cache``; only the fact is kept, never the line.
        self.no_cache = False
        self._reading = False

    def feed(self, message: str) -> None:
        if _NO_CACHE.search(message):
            self.no_cache = True
            return
        found = _DOWNLOADING.search(message)
        if found is not None:
            self.requests += 1
            self.bytes += sum(int(end) - int(start) + 1 for start, end in _RANGE.findall(found.group(1)))
            self._reading = True
        elif _SIZE_PROBE.search(message):
            self.requests += 1
            self.sizes += 1
            self._reading = False
        elif _RETRYING.search(message):
            if not self._reading:
                self.requests += 1
                self.sizes += 1
        elif _COMPLETED.search(message) or ((got := _GOT.search(message)) is not None and 200 <= int(got.group(1)) < 300):
            self._reading = False


def count_downloads(messages: Sequence[str]) -> tuple[int, int]:
    """Requests and bytes in GDAL's lines of one thread, in their order (:class:`_Lines` says what counts)."""
    lines = _Lines()
    for message in messages:
        lines.feed(message)
    return lines.requests, lines.bytes


class DownloadCounter(logging.Handler):
    """Counts the requests GDAL makes and the bytes it downloads, from its debug lines; keeps the numbers, never the text.

    With ``thread`` set it counts only the lines logged by that thread (GDAL logs in the thread that reads), so
    readers in several threads of one process each see their own requests. Without it the lines of each thread are
    still read in their own order.
    """

    def __init__(self, thread: int | None = None) -> None:
        super().__init__(logging.DEBUG)
        self.thread = thread
        self._threads: dict[int | None, _Lines] = {}

    @property
    def requests(self) -> int:
        return sum(lines.requests for lines in self._threads.values())

    @property
    def bytes(self) -> int:
        return sum(lines.bytes for lines in self._threads.values())

    @property
    def size_requests(self) -> int:
        """The requests that asked for the size of a file; ``requests - size_requests`` read ranges."""
        return sum(lines.sizes for lines in self._threads.values())

    @property
    def no_cache(self) -> bool:
        """Whether any response said ``Cache-Control: no-cache`` (needs ``CPL_CURL_VERBOSE=YES`` for the read)."""
        return any(lines.no_cache for lines in self._threads.values())

    def emit(self, record: logging.LogRecord) -> None:
        if self.thread is not None and record.thread != self.thread:
            return
        self._threads.setdefault(record.thread, _Lines()).feed(record.getMessage())

    def take(self) -> tuple[int, int]:
        taken = self.requests, self.bytes
        for lines in self._threads.values():
            lines.requests = lines.sizes = lines.bytes = 0
            lines.no_cache = False
        return taken


@contextmanager
def counting_gdal_lines(*, own_thread_only: bool = False) -> Iterator[DownloadCounter]:
    """GDAL's lines go to a counter and nowhere else while the read runs; the logger is as it was afterwards.

    The lines name the address, so they must not reach a handler of the process during a read. The caller sets
    ``CPL_DEBUG=ON`` for the read. The logger is shared by the process: the first reader in changes it, the last
    one out restores it, so readers in several threads can count at once (``own_thread_only=True``) and a test in
    the process of pytest leaves nothing behind (#336).
    """
    global _users, _saved
    counter = DownloadCounter(threading.get_ident() if own_thread_only else None)
    logger = logging.getLogger(_GDAL_LOGGER)
    with _counting_lock:
        if _users == 0:
            _saved = (logger.level, logger.propagate)
            logger.setLevel(logging.DEBUG)
            logger.propagate = False
        _users += 1
        logger.addHandler(counter)
    try:
        yield counter
    finally:
        with _counting_lock:
            logger.removeHandler(counter)
            _users -= 1
            if _users == 0:
                logger.setLevel(_saved[0])
                logger.propagate = _saved[1]
