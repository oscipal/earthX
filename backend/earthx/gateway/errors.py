"""What the gateway refuses, and why.

Every error names the reason without repeating the URL: the query string of an
outgoing request carries the AOI, and that must not end up in a log or a
traceback (projektplan.md 7, point 6).
"""

from __future__ import annotations

import re


class GatewayError(RuntimeError):
    """Base class for everything the gateway refuses or cannot deliver."""


class UrlRejected(GatewayError):
    """The URL is not allowed: scheme, credentials, port, host or allowlist."""

    def __init__(self, reason: str, *, host: str | None = None) -> None:
        super().__init__(f"{reason} (host {host!r})" if host else reason)
        self.reason = reason
        self.host = host


class RobotsDisallowed(UrlRejected):
    """The host's ``robots.txt`` disallows this path for our product token (RFC 9309)."""

    def __init__(self, *, host: str, rule: tuple[str, ...] = ()) -> None:
        super().__init__("robots.txt disallows this path", host=host)
        #: Whose group and what kind of rule decided, without its path (``robots.describe``).
        self.rule = rule


class HostResting(GatewayError):
    """The host rests for the rest of this run: its ``robots.txt`` could not be read
    (``429``, ``5xx``, unreachable) or asks for more delay than we wait (M5-18 §3.3)."""

    def __init__(self, reason: str, *, host: str) -> None:
        super().__init__(f"{reason}; host {host!r} rests for this run")
        self.reason = reason
        self.host = host

    @property
    def detail(self) -> str:
        """Why the host rests, as a detail that names no address (A21c F39): ``rest:robots-<status>``,
        ``rest:robots-unreadable``, ``rest:crawl-delay-<seconds>``, ``rest:connect-failed``, ``rest:paused``,
        ``rest:crowded``, ``rest:address-busy``, ``rest:guard-closed``; ``rest:other`` for a reason not foreseen."""
        return f"rest:{_rest_why(self.reason, paused=getattr(self, 'paused', False))}"


class AddressBusy(HostResting):
    """The turn of the address a grouped host connects to is more than a minute off (paused or booked), or the address
    was paused while the request waited (``paused``) (Takt je Adresse §3.1, §3.6). This attempt was not sent; the host
    does not rest, the request waits for the next run. Names the host and never the address."""

    REASON = "address_busy"

    def __init__(self, *, host: str, paused: bool = False) -> None:
        GatewayError.__init__(
            self,
            f"{self.REASON}: the address of host {host!r} is "
            + ("paused after repeated failures" if paused else "paused or booked for more than a minute"),
        )
        self.reason = self.REASON
        self.host = host
        self.paused = paused


class GuardClosed(AddressBusy):
    """The guard of the run against the pattern of a scan has paused three times in this run (M6-30 V2): no first attempt
    to an address the run has not reached yet, until the run ends. Not sent; the host does not rest, it comes again in
    the next run. Names the host and never the address."""

    REASON = "guard_closed"

    def __init__(self, *, host: str) -> None:
        GatewayError.__init__(
            self, f"{self.REASON}: no new address in this run after repeated failed connections (host {host!r})"
        )
        self.reason = self.REASON
        self.host = host
        self.paused = False


class NetResting(AddressBusy):
    """The network of the address of a new host rests after several of its addresses got no connection (M6-30 V4).
    Not sent; the host does not rest, it comes again in a later run. Names the host and never the address or the
    network."""

    REASON = "net_resting"

    def __init__(self, *, host: str) -> None:
        GatewayError.__init__(
            self, f"{self.REASON}: the network of host {host!r} rests after several addresses gave no connection"
        )
        self.reason = self.REASON
        self.host = host
        self.paused = True


class HostBlocked(HostResting):
    """The host is on the platform's list of blocked hosts (``blocked`` in ``hosts.yaml``, M6-31): no service asks it,
    whatever an allowlist says. A kind of resting host, so that a caller books it like one: no attempt, no failure of
    the host or of an entry."""

    REASON = "host_blocked"

    def __init__(self, *, host: str) -> None:
        GatewayError.__init__(self, f"{self.REASON}: host {host!r} is blocked on this platform")
        self.reason = self.REASON
        self.host = host


class SourcesStopped(BaseException):  # noqa: N818 - named for what happened, like asyncio.CancelledError
    """The immediate stop of the server is set (M6-31): no new connection to a source and no retry; an answer being
    read ends. A ``BaseException`` like :class:`asyncio.CancelledError`, not a :class:`GatewayError`: the ``except
    Exception`` and ``except GatewayError`` that keep one foreign host from ending a step let it through, so the step
    ends instead of booking the stop as the failure of a host."""

    def __init__(self) -> None:
        super().__init__("sources are stopped on this server")


class AddressRejected(GatewayError):
    """The host does not resolve, or resolves to an address we must not connect to."""

    def __init__(self, reason: str, *, host: str, address: str | None = None) -> None:
        super().__init__(f"{reason}: host {host!r}" + (f", address {address!r}" if address else ""))
        self.reason = reason
        self.host = host
        self.address = address


class NameNotResolved(AddressRejected):
    """The host does not resolve: no address, so no packet went to it (M6-30 V1). The gateway writes a log line with
    ``gateway_error = dns`` for it."""


class UrlTooLong(GatewayError):
    """The assembled URL exceeds the limit that upstream answers with 414.

    Carries both numbers so the caller can simplify its AOI and say so in its
    own answer instead of failing (adr/0004 §3.4).
    """

    def __init__(self, length: int, limit: int) -> None:
        super().__init__(f"URL is {length} bytes, the limit is {limit}")
        self.length = length
        self.limit = limit


class ResponseTooLarge(GatewayError):
    """The body exceeds the limit, either as announced or as counted while reading."""

    def __init__(self, size: int, limit: int) -> None:
        super().__init__(f"response body is at least {size} bytes, the limit is {limit}")
        self.size = size
        self.limit = limit


class TooManyRedirects(GatewayError):
    """The source kept redirecting past the limit."""

    def __init__(self, limit: int) -> None:
        super().__init__(f"more than {limit} redirects")
        self.limit = limit


class UpstreamError(GatewayError):
    """The source answered, and the answer is not one we pass on.

    The status code survives unchanged: an adapter has to tell ``400``, ``404``
    and ``429`` apart (adr/0005 §3.5, §3.8).
    """

    def __init__(
        self, status_code: int, excerpt: str = "", *, retry_after: str | None = None, code: str | None = None
    ) -> None:
        if code is not None and excerpt:
            raise ValueError("an error with an S3 code carries no excerpt")
        super().__init__(
            f"upstream answered {status_code}" + (f": {excerpt}" if excerpt else "") + (f" ({code})" if code else "")
        )
        self.status_code = status_code
        self.excerpt = excerpt
        #: The ``<Code>`` of an S3 error answer to a request with a user's key, and nothing else of that answer: such
        #: an error has no excerpt (M5-46 plan §3.2, G6).
        self.code = code
        #: The source's ``Retry-After`` as it sent it (seconds or an HTTP date), for a caller that waits on its own.
        self.retry_after = retry_after


class UpstreamUnreachable(GatewayError):
    """The source did not answer at all."""


class UpstreamTimeout(UpstreamUnreachable):
    """The source did not answer in time."""


def _rest_why(reason: str, *, paused: bool) -> str:
    if reason == GuardClosed.REASON:
        return "guard-closed"
    if reason == AddressBusy.REASON:
        return "paused" if paused else "address-busy"
    if found := re.fullmatch(r"robots\.txt answered (\d{3})", reason):
        return f"robots-{found.group(1)}"
    if reason.startswith("robots.txt is not readable"):
        return "robots-unreadable"
    if found := re.fullmatch(r"robots\.txt asks for a crawl delay of (\d{1,6}(?:\.\d{1,3})?) s.*", reason):
        return f"crawl-delay-{found.group(1)}"
    if "failed connection" in reason:
        return "connect-failed"
    if "paused" in reason and "crowded" not in reason:
        return "paused"
    return "crowded" if "minute" in reason else "other"


class HostBusy(UpstreamUnreachable):
    """Within :func:`~earthx.gateway.without_waiting`, a host with an interval of its own had no turn or no place free
    at once (M5-47): nothing was sent and nothing was booked. ``retry_after_s`` is when its next turn comes, ``None``
    when only the places were taken. Names the host only."""

    def __init__(self, *, host: str, retry_after_s: float | None = None) -> None:
        super().__init__(f"the host has no turn free now (host {host!r})")
        self.host = host
        self.retry_after_s = retry_after_s
