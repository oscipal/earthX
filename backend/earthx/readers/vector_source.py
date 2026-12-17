"""The source file of a vector import, fetched through ``gateway`` into the work directory (adr/0039 §5.3; A4 plan §2.3).

``ogr2ogr`` and ``tippecanoe`` run as programs of their own and never see an address: whatever they read was put on the
local disk here, by one request through ``gateway`` with everything it does on every request (the check of each hop,
``robots.txt``, the user agent, the cap of the body). The allowlist holds only the host of the source, so a redirect to
another host is refused, not followed (a host is cleared for the display way by its block, adr/0039 §8.6).

**Turns per host:** the worker keeps the turns of every host in Postgres, shared with every instance (M5-37); the child
that calls this knows no database and asks the supervisor through a :class:`Pacer` before the request and tells it after.
The defaults of the display way apply (adr/0039 §8.6, F10): one request at a time, 1 s apart.

**Pages of a feature service** (A4b, docs/plans/anzeige/a4b-a12c-vektoren.md §4.3): :class:`PageSession` keeps one
gateway for all requests of one import, so that ``robots.txt`` is read once, and takes the host's turn for each of
them; which page comes next is the core's to say (``earthx.processing.vector_import``). A page on another host is
``redirect_offhost`` before anything is sent.

Every failure is a short code (:class:`SourceFailed`), never an address: the log of the worker and the row of the import
carry only the code.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, TypeVar

from earthx.gateway import (
    AddressRejected,
    Gateway,
    HostResting,
    Policy,
    ResponseTooLarge,
    RobotsDisallowed,
    TooManyRedirects,
    UpstreamError,
    UpstreamTimeout,
    UpstreamUnreachable,
    UrlRejected,
    UrlTooLong,
    host_of,
)

__all__ = ["MAX_CRAWL_DELAY_S", "Pacer", "PageSession", "SourceFacts", "SourceFailed", "fetch_source"]

#: A host whose ``robots.txt`` asks for more gets no layer on the map (A3 F11, the same rule as for map images).
MAX_CRAWL_DELAY_S = 1.0
#: The spacing of the display way for import and probe (adr/0039 §8.6).
SPACING_S = 1.0
#: Between two pieces of a large file; the whole transfer is bounded by the time limit of the import.
READ_TIMEOUT_S = 60.0


class Pacer(Protocol):
    """What the supervisor offers the child: a turn per host before a request, the account after it."""

    def wait(self, host: str) -> None: ...

    def account(self, host: str, requests: int, *, failed: bool = False, retry_after: float | None = None) -> None: ...


class SourceFailed(Exception):
    """The source gave no file to import; ``code`` is the reason as a short name, never an address; ``detail`` what the
    run counts of it (for ``robots``: whose group and what kind of rule decided, without its path)."""

    def __init__(self, code: str, detail: tuple[str, ...] = ()) -> None:
        super().__init__(code)
        self.code = code
        self.detail = detail


@dataclass(frozen=True, slots=True)
class SourceFacts:
    """What the answer said about the file: its size on disk and the declared media type."""

    bytes: int
    content_type: str | None


_REFUSALS = (
    UpstreamError,
    RobotsDisallowed,
    HostResting,
    ResponseTooLarge,
    UpstreamUnreachable,
    TooManyRedirects,
    UrlRejected,
    UrlTooLong,
    AddressRejected,
)


def _code(error: Exception, host: str) -> str:
    """The short name of a refusal of the gateway. A hop to a host outside the allowlist can only be a redirect away
    from the source's own host (the first hop is that host): counted apart as ``redirect_offhost`` (Otto, 01.12.2026)."""
    if isinstance(error, UpstreamError):
        return f"http_{error.status_code}"
    if type(error) is UrlRejected and error.host and error.host != host:
        return "redirect_offhost"
    return {
        RobotsDisallowed: "robots",
        HostResting: "host_resting",
        ResponseTooLarge: "too_large",
        UpstreamTimeout: "timeout",
        UpstreamUnreachable: "unreachable",
        TooManyRedirects: "redirects",
        UrlRejected: "address",
        UrlTooLong: "address",
        AddressRejected: "address",
    }.get(type(error), "unreachable")


def _source_policy(host: str, **limits: object) -> Policy:
    """The display way's defaults for the one host of an import: one connection, 1 s apart, ``robots.txt``, no path in
    the log; a 429 is not tried again here (the import is, an hour later)."""
    return Policy(
        allowed_hosts=frozenset({host}),
        max_connections_per_host=1,
        min_interval_s=SPACING_S,
        obey_robots=True,
        retry_rate_limited=False,
        read_timeout_s=READ_TIMEOUT_S,
        log_paths=False,
        **limits,  # type: ignore[arg-type]
    )


def _host(url: str) -> str:
    try:
        host = host_of(url)
    except (ValueError, UrlRejected):
        raise SourceFailed("address") from None
    if not host:
        raise SourceFailed("address")
    return host


def _refusal(error: Exception, host: str) -> tuple[SourceFailed, bool, float | None]:
    """The code of a refusal, whether the breaker counts it (no answer, a 5xx, a 429; M5-37 §4.1) and its Retry-After."""
    failed = isinstance(error, (UpstreamUnreachable, HostResting)) or (
        isinstance(error, UpstreamError) and (error.status_code >= 500 or error.status_code == 429)
    )
    retry_after = None
    if isinstance(error, UpstreamError) and error.retry_after and error.retry_after.strip().isdigit():
        retry_after = float(error.retry_after.strip())
    detail = getattr(error, "rule", ()) if isinstance(error, RobotsDisallowed) else ()
    return SourceFailed(_code(error, host), detail), failed, retry_after


def fetch_source(
    url: str,
    target: Path,
    *,
    max_bytes: int,
    pacer: Pacer,
    gateway_factory: Callable[[Policy], Gateway] = Gateway,
) -> SourceFacts:
    """Download ``url`` to ``target`` (at most ``max_bytes``); raises :class:`SourceFailed` with a code.

    A Crawl-delay above :data:`MAX_CRAWL_DELAY_S` ends the import as ``crawl_delay`` even after a download: the host asks
    for a pace the map could not keep.
    """
    host = _host(url)
    pacer.wait(host)
    gateway = gateway_factory(_source_policy(host))
    failed, retry_after = False, None
    try:
        response = asyncio.run(_download(gateway, url, target, max_bytes))
    except _REFUSALS as error:
        refused, failed, retry_after = _refusal(error, host)
        raise refused from None
    except OSError:
        # The gateway maps every error of the wire; what is left is the local disk, no fault of the host.
        raise SourceFailed("disk_space") from None
    finally:
        # robots.txt and the file: two requests at most on the host's turn.
        pacer.account(host, 2, failed=failed, retry_after=retry_after)
    delay = gateway.crawl_delay(host)
    if delay is not None and delay > MAX_CRAWL_DELAY_S:
        target.unlink(missing_ok=True)
        raise SourceFailed("crawl_delay")
    if response.status_code != 200 or not target.exists():
        target.unlink(missing_ok=True)
        raise SourceFailed(f"http_{response.status_code}")
    content_type = response.headers.get("content-type")
    return SourceFacts(target.stat().st_size, content_type.split(";")[0].strip().lower() if content_type else None)


async def _download(gateway: Gateway, url: str, target: Path, max_bytes: int):  # noqa: ANN202 - GatewayResponse
    async with gateway:
        # No second attempt here: a failed import is tried again an hour later (abort rule 10), and the account stays exact.
        return await gateway.download(url, target, max_bytes=max_bytes, retry=False)


_T = TypeVar("_T")


class PageSession:
    """The requests of one import of a feature service, on one gateway for the host of ``url``, each on the host's turn
    (A4b §4.3): :meth:`get` for a small answer (the number of a WFS), :meth:`download` for a page. Used as a context; the
    gateway is opened on a loop of its own, since the child calls it between its own synchronous steps.

    ``accept`` is sent with every request (OGC API Features answers a browser with HTML). The first request is
    accounted as two (``robots.txt`` and the request), every further one as one. A Crawl-delay above
    :data:`MAX_CRAWL_DELAY_S` ends the import as ``crawl_delay``.
    """

    def __init__(
        self, url: str, *, pacer: Pacer, max_small_bytes: int, accept: str | None = None,
        gateway_factory: Callable[[Policy], Gateway] = Gateway,
    ) -> None:
        self.host = _host(url)
        self._pacer = pacer
        self._headers = {"Accept": accept} if accept else None
        self._gateway = gateway_factory(_source_policy(self.host, max_response_bytes=max_small_bytes))
        self._loop: asyncio.AbstractEventLoop | None = None
        self._asked = 0

    def __enter__(self) -> PageSession:
        self._loop = asyncio.new_event_loop()
        self._loop.run_until_complete(self._gateway.__aenter__())
        return self

    def __exit__(self, *_: object) -> None:
        assert self._loop is not None
        try:
            self._loop.run_until_complete(self._gateway.__aexit__(None, None, None))
        finally:
            self._loop.close()
            self._loop = None

    @property
    def requests(self) -> int:
        """The requests sent so far, ``robots.txt`` included."""
        return self._asked

    def get(self, url: str) -> tuple[int, bytes]:
        """The status and body of ``url`` (at most ``max_small_bytes``)."""
        response = self._turn(url, lambda: self._gateway.get(url, headers=self._headers, retry=False))
        return response.status_code, response.content

    def download(self, url: str, target: Path, *, max_bytes: int) -> SourceFacts:
        """``url`` into ``target`` (at most ``max_bytes``); a status other than ``200`` is ``http_<status>``."""
        response = self._turn(url, lambda: self._gateway.download(url, target, max_bytes=max_bytes,
                                                                    headers=self._headers, retry=False))
        if response.status_code != 200 or not target.exists():
            target.unlink(missing_ok=True)
            raise SourceFailed(f"http_{response.status_code}")
        content_type = response.headers.get("content-type")
        return SourceFacts(target.stat().st_size, content_type.split(";")[0].strip().lower() if content_type else None)

    def _turn(self, url: str, send: Callable[[], Awaitable[_T]]) -> _T:
        if self._loop is None:
            raise RuntimeError("a page session is used as a context")
        if _host(url) != self.host:
            raise SourceFailed("redirect_offhost")
        self._pacer.wait(self.host)
        counted = 1 if self._asked else 2
        failed, retry_after = False, None
        try:
            answer = self._loop.run_until_complete(send())
        except _REFUSALS as error:
            refused, failed, retry_after = _refusal(error, self.host)
            raise refused from None
        except OSError:
            raise SourceFailed("disk_space") from None
        finally:
            self._asked += counted
            self._pacer.account(self.host, counted, failed=failed, retry_after=retry_after)
        delay = self._gateway.crawl_delay(self.host)
        if delay is not None and delay > MAX_CRAWL_DELAY_S:
            raise SourceFailed("crawl_delay")
        return answer
