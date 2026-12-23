"""The ranges a user's key has read lately, for that key alone (M5-47 plan H30 = 1, Otto 22.12.2026).

A tile of a GRD COG of CDSE reads 1.7-4.5 MiB from z10 on, because its blocks are 1024 pixels wide (run 4, plan §9.3);
the next tile of the same view reads most of the same blocks. So the bytes of each range a keyed read fetched are kept
for :data:`TTL_S`, under the *scope* of the key that read them (account and provider), the file's address and its
``ETag``. Whether data read with one user's key may go to another user with a key of their own is a question for the
lawyer (R29 in M6-12); until it is answered no entry is shared between scopes.

A range is found where one entry holds all of it. The cache holds at most :data:`TOTAL_BYTES`, one scope at most
:data:`SCOPE_BYTES`; past either the oldest entries go. :meth:`BlockCache.drop_scope` empties a scope at once: the
service calls it when a key is stored, removed, rejected or deleted with its account. Nothing of the cache goes into a
log, not even an address or a range.
"""

from __future__ import annotations

import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass

__all__ = ["SCOPE_BYTES", "TOTAL_BYTES", "TTL_S", "BlockCache", "Scope"]

TOTAL_BYTES = 256 * 1024 * 1024
SCOPE_BYTES = 64 * 1024 * 1024
TTL_S = 300.0

#: The key that read: the account and the provider (one key per account and provider, M5-45 F1 = 1).
Scope = tuple[str, str]


@dataclass(frozen=True, slots=True)
class _Entry:
    start: int
    data: bytes
    stored: float


class BlockCache:
    """See the module doc. Thread-safe; a read takes no lock longer than a lookup."""

    def __init__(
        self,
        *,
        total_bytes: int = TOTAL_BYTES,
        scope_bytes: int = SCOPE_BYTES,
        ttl_s: float = TTL_S,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if not 0 < scope_bytes <= total_bytes:
            raise ValueError("a scope holds at most what the cache holds")
        self._total_bytes, self._scope_bytes, self._ttl_s, self._clock = total_bytes, scope_bytes, ttl_s, clock
        self._entries: OrderedDict[tuple[Scope, str, str, int], _Entry] = OrderedDict()
        self._per_scope: dict[Scope, int] = {}
        self._size = 0
        self._lock = threading.Lock()

    @property
    def size(self) -> int:
        return self._size

    def scope_size(self, scope: Scope) -> int:
        return self._per_scope.get(scope, 0)

    def get(self, scope: Scope, url: str, etag: str, start: int, end: int) -> bytes | None:
        """Bytes ``start`` to ``end`` (inclusive) of the file at ``url`` with ``etag``, read with the key of ``scope``;
        ``None`` where no fresh entry holds all of them."""
        now = self._clock()
        with self._lock:
            for (found_scope, found_url, found_etag, _), entry in reversed(self._entries.items()):
                if (found_scope, found_url, found_etag) != (scope, url, etag) or now - entry.stored > self._ttl_s:
                    continue
                if entry.start <= start and end < entry.start + len(entry.data):
                    return entry.data[start - entry.start : end - entry.start + 1]
        return None

    def put(self, scope: Scope, url: str, etag: str, start: int, data: bytes) -> None:
        """Keep ``data``, the bytes from ``start`` on, unless it alone is larger than a scope may hold."""
        if not etag or not data or len(data) > self._scope_bytes:
            return
        key = (scope, url, etag, start)
        now = self._clock()
        with self._lock:
            self._remove(key)
            self._entries[key] = _Entry(start, bytes(data), now)
            self._size += len(data)
            self._per_scope[scope] = self._per_scope.get(scope, 0) + len(data)
            self._expire(now)
            for found in [found for found in self._entries if found[0] == scope]:
                if self._per_scope.get(scope, 0) <= self._scope_bytes:
                    break
                self._remove(found)
            while self._size > self._total_bytes:
                self._remove(next(iter(self._entries)))

    def drop_scope(self, scope: Scope) -> None:
        """Every entry read with the key of ``scope`` goes, at once."""
        with self._lock:
            for key in [key for key in self._entries if key[0] == scope]:
                self._remove(key)

    def _expire(self, now: float) -> None:
        for key in [key for key, entry in self._entries.items() if now - entry.stored > self._ttl_s]:
            self._remove(key)

    def _remove(self, key: tuple[Scope, str, str, int]) -> None:
        entry = self._entries.pop(key, None)
        if entry is None:
            return
        self._size -= len(entry.data)
        left = self._per_scope[key[0]] - len(entry.data)
        if left:
            self._per_scope[key[0]] = left
        else:
            del self._per_scope[key[0]]
