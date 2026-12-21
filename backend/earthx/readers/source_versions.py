"""The version of a raster file each address was read in, for the tiles of files read in place (QS-6;
``docs/plans/anzeige/qs6-kopf-direkter-cogs.md`` §3).

GDAL keeps the size and the ranges of a ``/vsicurl/`` file for the life of the process, keyed by the address and nothing
else. Since 3.10 it drops all of it when a response says ``Cache-Control: no-cache``, so each tile of such a source asked
for the header of the file again (4 to 5 requests for a warm tile). The tile route of a direct raster block therefore
tells GDAL to ignore that header (``gateway.gdal.listed_raster_gdal_options``) and keeps what GDAL would otherwise
forget in step with the block instead: :class:`SourceVersions` remembers, for each address, the version the block
named when GDAL last read it, and when. Before a tile is read, :meth:`SourceVersions.prepare` clears GDAL's memory of
exactly that address (``rasterio.cache.invalidate``) where

* the address is new to the process (GDAL may hold bytes of a version nobody here has checked);
* the block names another version than the one GDAL read (the source replaced the file, the run found it, and the block
  took the new version); or
* the entry is older than its lifetime (the source may have replaced the file since the last run).

So a new version does not read the header or the ranges of an old one, except for a tile that is reading at the very
moment another thread clears the address (what GDAL writes back for it is bounded by the lifetime), and a file the source
replaced between two runs is read in its old state for no longer than the lifetime. The process holds at most ``files`` addresses (the least recently
used goes first; an address it forgot is new again and cleared). It keeps no byte of a file, only the address, the
version and the time; the addresses are never logged, counted by name or put into a message.

Only the tiler (and its check, ``api.listed_raster_check``) uses this. The worker core, the crop, the copies and the jobs
read as before and never ignore the header.
"""

from __future__ import annotations

import os
import re
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Mapping
from dataclasses import dataclass

import rasterio.cache

from earthx.readers.cog import AssetPath

__all__ = [
    "FILES_ENV",
    "IGNORE_NO_CACHE_ENV",
    "TTL_ENV",
    "SourceStats",
    "SourceVersions",
    "source_versions_from_env",
]

#: The switch (QS-6 F2): ``on`` (the default) or ``off``; also ``1``/``0``, ``true``/``false`` and ``yes``/``no``.
IGNORE_NO_CACHE_ENV = "EARTHX_RASTER_IGNORE_NO_CACHE"
#: How long an address stays in the process before GDAL's memory of it is cleared again, in seconds (F3: 3600).
TTL_ENV = "EARTHX_RASTER_SOURCE_TTL_S"
#: How many addresses at most (F3: 512); 0 switches the memory off, and with it the ignoring of the header.
FILES_ENV = "EARTHX_RASTER_SOURCE_FILES"

DEFAULT_TTL_S = 3600.0
DEFAULT_FILES = 512
MAX_TTL_S = 7 * 24 * 3600
MAX_FILES = 100_000

_DIGITS = re.compile(r"[0-9]{1,9}")
_VSICURL = "/vsicurl/"
_ON = frozenset({"on", "1", "true", "yes"})
_OFF = frozenset({"off", "0", "false", "no"})


@dataclass(frozen=True, slots=True)
class SourceStats:
    """What :class:`SourceVersions` did since it was made: how often :meth:`~SourceVersions.prepare` found the address
    in the version asked for (``hits``) and how often it cleared GDAL's memory, by reason; ``evicted`` addresses were
    forgotten for room, ``files`` are held now."""

    hits: int = 0
    new: int = 0
    changed: int = 0
    expired: int = 0
    evicted: int = 0
    files: int = 0

    @property
    def calls(self) -> int:
        return self.hits + self.new + self.changed + self.expired

    @property
    def hit_rate(self) -> float | None:
        """Hits in all calls, ``None`` before the first call."""
        return None if self.calls == 0 else self.hits / self.calls


class SourceVersions:
    """The version and the time of the last clearing for each address the tiler read in place; thread-safe, bounded.

    ``invalidate`` is what clears GDAL's memory of an address (``rasterio.cache.invalidate``); a test passes its own.
    """

    def __init__(
        self,
        *,
        files: int = DEFAULT_FILES,
        ttl_s: float = DEFAULT_TTL_S,
        clock: Callable[[], float] = time.monotonic,
        invalidate: Callable[[str], None] = rasterio.cache.invalidate,
    ) -> None:
        if isinstance(files, bool) or not isinstance(files, int) or not 1 <= files <= MAX_FILES:
            raise ValueError(f"files is a whole number from 1 to {MAX_FILES}")
        if isinstance(ttl_s, bool) or not isinstance(ttl_s, (int, float)) or not 1 <= ttl_s <= MAX_TTL_S:
            raise ValueError(f"ttl_s is a number of seconds from 1 to {MAX_TTL_S}")
        self._files = files
        self._ttl_s = float(ttl_s)
        self._clock = clock
        self._invalidate = invalidate
        self._seen: OrderedDict[str, tuple[str, float]] = OrderedDict()
        self._lock = threading.Lock()
        self._hits = self._new = self._changed = self._expired = self._evicted = 0

    def __repr__(self) -> str:  # never the addresses
        return f"SourceVersions(files={self._files}, ttl_s={self._ttl_s})"

    def prepare(self, path: AssetPath, version: str) -> str:
        """Make GDAL's memory of ``path`` fit ``version`` before a tile reads it; what was found: ``hit`` (nothing to do),
        ``new``, ``changed`` or ``expired`` (GDAL's memory of this one address was cleared)."""
        if not isinstance(path, AssetPath):
            raise TypeError("a version is kept for an AssetPath built by earthx.readers.cog")
        if not isinstance(version, str) or not version:
            raise ValueError("a version is a non-empty string")
        address = str(path)
        if not address.startswith(_VSICURL):
            raise ValueError("only a file read over HTTP has a source version")
        now = self._clock()
        with self._lock:
            kept = self._seen.get(address)
            if kept is None:
                found = "new"
            elif kept[0] != version:
                found = "changed"
            elif now - kept[1] >= self._ttl_s:
                found = "expired"
            else:
                self._seen.move_to_end(address)
                self._hits += 1
                return "hit"
            self._invalidate(address[len(_VSICURL) :])
            self._seen[address] = (version, now)
            self._seen.move_to_end(address)
            if found == "new":
                self._new += 1
            elif found == "changed":
                self._changed += 1
            else:
                self._expired += 1
            while len(self._seen) > self._files:
                self._seen.popitem(last=False)
                self._evicted += 1
            return found

    def clear(self) -> None:
        """Forget every address; the next tile of each clears GDAL's memory of it. The counters stay."""
        with self._lock:
            self._seen.clear()

    def stats(self) -> SourceStats:
        with self._lock:
            return SourceStats(self._hits, self._new, self._changed, self._expired, self._evicted, len(self._seen))


def _switch(raw: str) -> bool:
    value = raw.strip().lower()
    if not value:
        return True
    if value in _ON:
        return True
    if value in _OFF:
        return False
    raise ValueError(f"{IGNORE_NO_CACHE_ENV}: on or off")


def _number(environ: Mapping[str, str], name: str, default: int, low: int, high: int) -> int:
    raw = environ.get(name, "").strip()
    if not raw:
        return default
    if not _DIGITS.fullmatch(raw) or not low <= int(raw) <= high:
        raise ValueError(f"{name}: a whole number from {low} to {high}")
    return int(raw)


def source_versions_from_env(environ: Mapping[str, str] | None = None) -> SourceVersions | None:
    """The memory of the process from the environment, or ``None`` where the tiler reads as before QS-6: the switch is
    ``off`` or ``EARTHX_RASTER_SOURCE_FILES`` is 0. A bad value stops the start; the error names the variable, never the
    value."""
    environ = os.environ if environ is None else environ
    ignore = _switch(environ.get(IGNORE_NO_CACHE_ENV, ""))
    files = _number(environ, FILES_ENV, DEFAULT_FILES, 0, MAX_FILES)
    ttl = _number(environ, TTL_ENV, int(DEFAULT_TTL_S), 1, MAX_TTL_S)
    if not ignore or files == 0:
        return None
    return SourceVersions(files=files, ttl_s=ttl)
