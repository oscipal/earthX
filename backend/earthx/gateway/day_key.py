"""The key of the day for the gateway's log lines (M6-16 E2; plan `docs/plans/m6/m6-16-logs-ohne-kennungen.md` §3.2).

A path or query that ``gateway`` fetches for someone names a scene, a file or an area. Its log line carries an HMAC of
it instead (``gateway_path_hmac``, ``gateway_query_sha``): repeats of one request find each other within a day and a
process, never across either. **Pseudonymous, not anonymous:** whoever holds the key of the day can recompute the HMAC
of every scene id there is, and so read the line back; that is why the key never leaves the process's memory.

The key belongs to one process (L2 = 1) and one UTC day (L3 = 1): it is drawn at the first use of a new day and the old
one is dropped. It is never written anywhere, not to a log, a file, the database or a backup; a forked child draws its
own. Python does not overwrite the memory of a dropped key, it only lets go of it.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import threading
from collections.abc import Callable
from datetime import date, datetime, timezone

__all__ = ["DIGEST_HEX", "DayKey", "digest"]

#: Hex characters of a digest: 48 bits, enough to tell the requests of a day apart.
DIGEST_HEX = 12


def _utc_today() -> date:
    return datetime.now(timezone.utc).date()


class DayKey:
    """A random key per UTC day, held in memory only."""

    def __init__(self, today: Callable[[], date] = _utc_today) -> None:
        self._today = today
        self._lock = threading.Lock()
        self._day: date | None = None
        self._key = b""

    def __repr__(self) -> str:
        return "DayKey()"

    def forget(self) -> None:
        """Drop the key; the next digest draws a new one."""
        with self._lock:
            self._day, self._key = None, b""

    def _after_fork(self) -> None:
        """In a forked child: a new lock (another thread may have held the old one at the fork) and no key."""
        self._lock = threading.Lock()
        self._day, self._key = None, b""

    def digest(self, data: str | bytes) -> str:
        """The HMAC-SHA256 of ``data`` under the key of today, its first :data:`DIGEST_HEX` hex characters; ``""`` for
        nothing."""
        if not data:
            return ""
        raw = data.encode("utf-8") if isinstance(data, str) else data
        with self._lock:
            today = self._today()
            if today != self._day:
                self._day, self._key = today, secrets.token_bytes(32)
            key = self._key
        return hmac.new(key, raw, hashlib.sha256).hexdigest()[:DIGEST_HEX]


_DAY_KEY = DayKey()
os.register_at_fork(after_in_child=_DAY_KEY._after_fork)


def digest(data: str | bytes) -> str:
    """:meth:`DayKey.digest` with this process's key."""
    return _DAY_KEY.digest(data)
