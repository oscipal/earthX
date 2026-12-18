"""How a failed read of a source is named (adr/0013 §5.6, plan M4-08a F1).

`processing` and `jobs` may not import `gateway` or look at what rasterio raises
(architekturplan.md 3.1), yet `jobs` must decide from the failure alone whether a
second attempt can help. So this module, which may, turns a failure into one short
name and nothing else; no message, no address, no status line leaves it.

Two families reach it. A read through ``Gateway`` (Zarr, the ``HEAD`` of the
acceptance) raises the classes of ``gateway/errors.py`` with the status attached.
A read through GDAL raises ``RasterioIOError`` for every cause alike and puts the
status only in the text (adr/0013 M10, GDAL 3.12.2); two patterns of that text are
matched, any other text names nothing. ``test_failures.py`` holds both against a
local server, so a GDAL release that words them differently breaks a test rather
than the retry rule.
"""

from __future__ import annotations

import re
import ssl
from collections.abc import Iterator

from rasterio.errors import RasterioIOError

from earthx.gateway import GatewayError, UpstreamError, UpstreamTimeout, UpstreamUnreachable, failed_connection_kind
from earthx.readers.errors import GeoreferenceMismatch

__all__ = [
    "READ_FAILED",
    "RETRY_AFTER_CAP_S",
    "SOURCE_KINDS",
    "address_failure",
    "connection_failure_kind",
    "read_failure_kind",
    "retry_after",
    "source_failure_kind",
]

#: Everything :func:`source_failure_kind` can return.
SOURCE_KINDS = frozenset(
    {
        "source_timeout",
        "source_5xx",
        "source_429",
        "source_4xx",
        "source_changed",
        "source_unreachable",
        "source_georeference",
        "rejected",
    }
)

_GDAL_STATUS = re.compile(r"HTTP response code: (\d{3})\b")
_GDAL_TIMEOUT = "CURL error: Operation timed out"
#: Any other transport failure GDAL reports through libcurl (a reset connection, a failed TLS handshake, an empty reply, a
#: name that does not resolve) or a response code of 0: the source did not answer; a second read can help (M5-30b, plan §8.11).
_GDAL_TRANSPORT = re.compile(r"CURL error:|HTTP response code(?: on [^\n]*?)?: 0\b")
#: What rasterio says when a block of an open file could not be read, whatever GDAL saw: a connection that broke
#: mid-read, a block that does not decode. The cause it chains to is only the last of GDAL's messages
#: (``IReadBlock failed … TIFFReadEncodedTile() failed``); the curl line before it is not handed on (measured with a
#: server that resets the connection after the header, rasterio 1.5.2, GDAL 3.12.2).
_GDAL_READ_FAILED = "Read failed. See previous exception for details."
#: The name of that failure. Not a member of :data:`SOURCE_KINDS`: only a run's ``failure_kind`` uses it, the callers of
#: :func:`source_failure_kind` (pyramid build, raster copy) keep what they have.
READ_FAILED = "source_read_failed"
_MAX_DEPTH = 8
#: How libcurl, through GDAL, says that a read got no connection (M6-26 F4), in the order they are matched; a name that
#: does not resolve (``Could not resolve host``) and a timeout after the connection (``Operation timed out``) are none.
_GDAL_NO_CONNECTION = (
    ("refused", re.compile(r"Connection refused")),
    ("connect_timeout", re.compile(r"Connection timed out|Connection timeout|Failed to connect[^\n]*Timed out")),
    ("unreachable", re.compile(r"No route to host|Network is unreachable|Couldn't connect to server|Failed to connect")),
)


def _chain(error: BaseException) -> Iterator[BaseException]:
    """``error`` and what it was raised from or while handling, nearest first, each once."""
    seen: set[int] = set()
    pending: list[BaseException | None] = [error]
    while pending and len(seen) < _MAX_DEPTH:
        current = pending.pop(0)
        if current is None or id(current) in seen:
            continue
        seen.add(id(current))
        yield current
        pending.extend((current.__cause__, current.__context__))


def _by_status(status: int) -> str | None:
    if status >= 500:
        return "source_5xx"
    if status == 429:
        return "source_429"
    if status == 412:
        # Only a read with `If-Match` gets this: the source has replaced the file its chunk references were made from
        # (adr/0029 F7). Nothing is refused; the next discovery run writes new references.
        return "source_changed"
    if 400 <= status < 500:
        return "source_4xx"
    return None


def source_failure_kind(error: BaseException) -> str | None:
    """The name of a failed read of a source, or ``None`` when this is not one."""
    for current in _chain(error):
        if isinstance(current, UpstreamTimeout):
            return "source_timeout"
        if isinstance(current, UpstreamUnreachable):
            return "source_unreachable"
        if isinstance(current, UpstreamError):
            return _by_status(current.status_code)
        if isinstance(current, GeoreferenceMismatch):
            # The file and the registry disagree on how it is placed (DS-04a); a second attempt reads the same file.
            return "source_georeference"
        if isinstance(current, GatewayError):
            return "rejected"
        if isinstance(current, RasterioIOError):
            text = str(current)
            if _GDAL_TIMEOUT in text:
                return "source_timeout"
            match = _GDAL_STATUS.search(text)
            if match is not None:
                return _by_status(int(match[1]))
            if _GDAL_TRANSPORT.search(text):
                return "source_unreachable"
    return None


def read_failure_kind(error: BaseException) -> str | None:
    """:data:`READ_FAILED` when a block of an open file could not be read and GDAL names no cause, else ``None``.

    After :func:`source_failure_kind`, which names a failure with a cause it knows (a status, a timeout, a transport error).
    """
    for current in _chain(error):
        if isinstance(current, RasterioIOError) and _GDAL_READ_FAILED in str(current):
            return READ_FAILED
    return None


def connection_failure_kind(error: BaseException) -> str | None:
    """``connect_timeout``, ``refused`` or ``unreachable`` when a read got no connection, else ``None`` (M6-26 F4): what
    the supervisor of a job counts for the guard of every instance (M6-30 V2). From the error of a gateway its class,
    from GDAL the words of libcurl; the text itself goes nowhere."""
    for current in _chain(error):
        if isinstance(current, GatewayError):
            return failed_connection_kind(current)
        if isinstance(current, RasterioIOError):
            text = str(current)
            if "CURL error" not in text:
                continue
            for kind, pattern in _GDAL_NO_CONNECTION:
                if pattern.search(text):
                    return kind
    return None


#: The statuses a server answers for every site on it, which the breaker of an address counts (Takt je Adresse §3.4).
_ADDRESS_FAILURE_STATUS = frozenset({429, 502, 503, 504})
#: What libcurl says of a failed TLS handshake and of a name that does not resolve: one site's, or nothing sent.
_GDAL_NOT_THE_ADDRESS = re.compile(r"SSL|TLS|certificate|Could not resolve host")


def _address_status(status: int) -> bool | None:
    return None if status == 500 else status in _ADDRESS_FAILURE_STATUS


def address_failure(error: BaseException) -> bool | None:
    """What the breaker of an address makes of a failed read (Takt je Adresse §3.4, M6-26): ``True`` for no connection,
    no answer in time, a 429 or a 502 to 504; ``None`` (neither counted nor reset) for a 500, a failed TLS handshake, a
    name that does not resolve, a request that was not sent and a block GDAL could not read without saying why;
    ``False`` for any other answer, a 404 among them: the server answered, only the site did not have it."""
    for current in _chain(error):
        if isinstance(current, (UpstreamTimeout, UpstreamUnreachable)):
            return None if any(isinstance(cause, ssl.SSLError) for cause in _chain(current)) else True
        if isinstance(current, UpstreamError):
            return _address_status(current.status_code)
        if isinstance(current, GatewayError):
            return None
        if isinstance(current, RasterioIOError):
            text = str(current)
            if _GDAL_TIMEOUT in text:
                return True
            match = _GDAL_STATUS.search(text)
            if match is not None:
                return _address_status(int(match[1]))
            if _GDAL_NOT_THE_ADDRESS.search(text):
                return None
            if _GDAL_TRANSPORT.search(text):
                return True
            if _GDAL_READ_FAILED in text:
                return None
    return False


#: The most a ``Retry-After`` may ask for before a read goes on (seconds); a source that asks for more is waited for this long.
RETRY_AFTER_CAP_S = 120.0


def retry_after(error: BaseException) -> float | None:
    """The seconds a source asked to wait (``Retry-After``) if the failure carries them, else ``None``, at most :data:`RETRY_AFTER_CAP_S`.

    The errors of `gateway` may carry ``retry_after``; a read by GDAL names no header, so for it this is ``None`` and the
    caller waits its own backoff.
    """
    for current in _chain(error):
        value = getattr(current, "retry_after", None)
        if isinstance(value, (int, float)) and not isinstance(value, bool) and value >= 0:
            return min(float(value), RETRY_AFTER_CAP_S)
    return None
