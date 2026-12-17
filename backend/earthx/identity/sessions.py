"""The session of `api` after a login (adr/0043 §7.1; docs/plans/m6/m6-17b-konten-backend.md §3.2, §3.3).

The cookie carries 256 bits of randomness; Postgres keeps only their SHA-256. 14 days without use, at most 30; a new ID
at every login. A process keeps what it read for at most 60 s (adr/0034 §5.3), so a deleted session may answer for up
to that long in another process; the process that deletes it forgets it at once.
"""

from __future__ import annotations

import hashlib
import secrets
import time
from collections import OrderedDict
from dataclasses import dataclass
from datetime import datetime, timedelta

SESSION_COOKIE = "__Host-earthx-session"
LOGIN_COOKIE = "__Host-earthx-login"

IDLE = timedelta(days=14)
LIFETIME = timedelta(days=30)
TOUCH_EVERY = timedelta(minutes=5)
LOGIN_LIFETIME = timedelta(minutes=10)
FRESH_LOGIN = timedelta(minutes=10)
CACHE_SECONDS = 60.0
CACHE_SIZE = 10_000


def new_secret() -> str:
    """256 bits, URL-safe, 43 characters."""
    return secrets.token_urlsafe(32)


def new_account_id() -> str:
    """The internal ID of an account: 128 bits, 22 characters (§3.2)."""
    return secrets.token_urlsafe(16)


def digest(value: str) -> bytes:
    """SHA-256 of an ID, a `sub` or a key: what the tables keep instead of the value."""
    return hashlib.sha256(value.encode("utf-8")).digest()


def plausible(value: str | None) -> bool:
    """Whether a cookie value can be one of ours at all, before anything is looked up."""
    return value is not None and len(value) == 43 and all(c.isalnum() or c in "-_" for c in value)


def set_cookie(name: str, value: str, *, max_age: int, same_site: str = "Strict") -> str:
    """The ``Set-Cookie`` value: ``__Host-`` wants ``Secure``, ``Path=/`` and no ``Domain`` (RFC 6265bis)."""
    return f"{name}={value}; Max-Age={max_age}; Path=/; Secure; HttpOnly; SameSite={same_site}"


def clear_cookie(name: str, *, same_site: str = "Strict") -> str:
    return set_cookie(name, "", max_age=0, same_site=same_site)


@dataclass(frozen=True)
class Session:
    session_hash: bytes
    account_id: str
    subject: str
    role: str
    email_verified: bool
    auth_time: datetime
    last_seen_at: datetime
    expires_at: datetime
    #: The version of the terms of use the account accepted last (migration 055), ``None`` if none.
    terms_version: str | None = None


class SessionCache:
    """What this process read, for at most :data:`CACHE_SECONDS`, by the hash of the session ID."""

    def __init__(self, seconds: float = CACHE_SECONDS, size: int = CACHE_SIZE, clock=time.monotonic) -> None:
        self._seconds = seconds
        self._size = size
        self._clock = clock
        self._entries: OrderedDict[bytes, tuple[float, Session]] = OrderedDict()

    def get(self, session_hash: bytes) -> Session | None:
        entry = self._entries.get(session_hash)
        if entry is None:
            return None
        if self._clock() - entry[0] > self._seconds:
            del self._entries[session_hash]
            return None
        return entry[1]

    def put(self, session: Session) -> None:
        self._entries[session.session_hash] = (self._clock(), session)
        self._entries.move_to_end(session.session_hash)
        while len(self._entries) > self._size:
            self._entries.popitem(last=False)

    def forget(self, session_hash: bytes) -> None:
        self._entries.pop(session_hash, None)

    def forget_account(self, account_id: str) -> None:
        for key in [key for key, (_, session) in self._entries.items() if session.account_id == account_id]:
            del self._entries[key]
