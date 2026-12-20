"""What the display step fetches with: one answer of a source, or no answer (A2 plan §2).

Apart from ``display_check`` so that the probes and the queue name the type without loading the image libraries.
"""

from __future__ import annotations

from collections.abc import Awaitable, Mapping
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Protocol

__all__ = ["REQUEST_KIND", "TRANSIENT", "Answer", "Fetch", "Unanswered", "labelled"]

#: What a request met that says nothing of the service (A3 F10): the host rested or did not answer this run, or its
#: address was busy (``address_busy``, Takt je Adresse §3.6), or the guard of the run took no new address any more
#: (``guard_closed``, M6-30 V2), or its network rested (``net_resting``, V4). Such a probe is ``unchecked``, counts for no attempt and comes again next run; a refusal
#: of robots.txt stays a note (rule 7).
TRANSIENT = frozenset({"host_resting", "unreachable", "misdirected", "address_busy", "guard_closed", "net_resting"})

#: What the display step asks for (``capabilities``, ``overview``, ``tile``, ``legend``, ``file``, ``info``), named in the log line
#: of each attempt; set around one fetch by :func:`labelled`, so that the fetch keeps taking an address alone (A3b).
REQUEST_KIND: ContextVar[str | None] = ContextVar("display_request_kind", default=None)


@dataclass(frozen=True, slots=True)
class Answer:
    status: int
    content_type: str | None
    body: bytes
    #: The headers of the answer, in lower case; a ``HEAD`` of a vector file reads its size and version here (A4).
    headers: Mapping[str, str] = field(default_factory=dict)


class Unanswered(Exception):
    """The source gave no answer to judge (no connection, ``robots.txt``, the host resting); ``reason`` is a code,
    ``cause`` the class of the error of ``gateway`` behind it (never its message, which may quote an address)."""

    def __init__(self, reason: str, cause: str = "") -> None:
        super().__init__(reason)
        self.reason = reason
        self.cause = cause


class Fetch(Protocol):
    """Fetches one address through ``gateway`` (``head``: a ``HEAD``, the body stays empty; ``first``: a ``GET`` of
    ``Range: bytes=0-<first - 1>`` that reads at most ``first`` bytes, also of a server that sends the whole file, A14;
    ``accept``: a request of a feature service with the media types asked for, where ``first`` only stops reading,
    without ``Range``, A4b);
    raises :class:`Unanswered` where there is no answer."""

    def __call__(
        self, url: str, *, head: bool = False, first: int | None = None, accept: str | None = None
    ) -> Awaitable[Answer]: ...


def labelled(kind: str, fetch: Fetch) -> Fetch:
    """``fetch`` with its requests named ``kind`` in the log (:data:`REQUEST_KIND`)."""

    async def named(url: str, *, head: bool = False, first: int | None = None, accept: str | None = None) -> Answer:
        token = REQUEST_KIND.set(kind)
        try:
            if head:
                return await fetch(url, head=True)
            if accept is not None:
                return await (fetch(url, accept=accept) if first is None else fetch(url, first=first, accept=accept))
            return await (fetch(url) if first is None else fetch(url, first=first))
        finally:
            REQUEST_KIND.reset(token)

    return named
