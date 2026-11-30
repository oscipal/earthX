"""What the display step fetches with: one answer of a source, or no answer (A2 plan §2).

Apart from ``display_check`` so that the probes and the queue name the type without loading the image libraries.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

__all__ = ["Answer", "Fetch", "Unanswered"]


@dataclass(frozen=True, slots=True)
class Answer:
    status: int
    content_type: str | None
    body: bytes


class Unanswered(Exception):
    """The source gave no answer to judge (no connection, ``robots.txt``, the host resting); ``reason`` is a code."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


#: Fetches one address through ``gateway``; raises :class:`Unanswered` where there is no answer.
Fetch = Callable[[str], Awaitable[Answer]]
