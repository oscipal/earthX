"""The tiles and the legend of a listed entry's map image (adr/0039 §4.2, §4.3, §8.6; A3 plan §5).

    GET /listed/{dataset_id}/map/{z}/{x}/{y}   the tile, as the source painted it
    GET /listed/{dataset_id}/legend            the legend of the source

The block comes from ``catalog.display_checks.servable_block``: the one rule that also approves and builds the allowlist
(visible with tier and approval, the entry published with a licence whose class allows the kind *now*, ``paid_offer``
included, its host not blocked). ``410`` for a tombstone, ``404`` where nothing may be served, ``204`` where the block
shows nothing, ``502`` where the source gave no image. The allowlist of the gateway is the set of hosts of the blocks
that may be served, kept for a minute per process and read again at once for a host it lacks.

Neither the entry, the tile nor an address is logged: the access log writes the route with placeholders
(``earthx.logging``), and the gateway of the map images writes no path.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator, Callable, Collection, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Literal

import psycopg
from fastapi import APIRouter, Request, Response

from earthx.access.map_images import Refused, Served, map_legend, map_tile
from earthx.catalog.display import DisplayRules, read_display_rules
from earthx.catalog.display_checks import servable_block, servable_hosts
from earthx.catalog.display_tiles import BlockAddress, Tile
from earthx.catalog.hosts import HostLimit
from earthx.catalog.licences import LicenceTerm, load_licences
from earthx.catalog.listed import BlockScope, load_blocked
from earthx.catalog.source_hosts import PostgresHostCoordinator
from earthx.catalog.sources import read_sources
from earthx.gateway import Gateway, Policy, host_of
from earthx.readers.mapimage import MapImage, MapImageReader, map_image_policy

__all__ = ["HOSTS_TTL_S", "MapImages", "open_map_images", "router"]

#: How long a process keeps the allowlist of the map images.
HOSTS_TTL_S = 60.0
_MAX_ID = 256

router = APIRouter()


@dataclass(slots=True)
class MapImages:
    """What the routes need: a pool of ``api``, the licence catalogue and rules of the image, the blocked hosts and the
    reader."""

    pool: object
    terms: Mapping[str, LicenceTerm]
    rules: DisplayRules
    blocked_hosts: Collection[str]
    reader: MapImageReader
    clock: Callable[[], float] = time.monotonic
    _hosts: tuple[float, frozenset[str]] | None = field(default=None, init=False)
    _lock: asyncio.Lock = field(default_factory=asyncio.Lock, init=False)

    async def block(self, dataset_id: str) -> BlockAddress | Literal["gone"] | None:
        async with self.pool.connection() as conn:  # type: ignore[attr-defined]
            return await servable_block(conn, dataset_id, self.terms, self.rules, self.blocked_hosts)

    async def hosts(self, *, fresh: bool = False) -> frozenset[str]:
        async with self._lock:
            if fresh or self._hosts is None or self.clock() - self._hosts[0] >= HOSTS_TTL_S:
                async with self.pool.connection() as conn:  # type: ignore[attr-defined]
                    found = await servable_hosts(conn, self.terms, self.rules, self.blocked_hosts)
                self._hosts = (self.clock(), found)
            return self._hosts[1]

    async def fetch(self, url: str) -> MapImage:
        """``url`` through the reader, whose gateway reaches the hosts that may be served now."""
        hosts = await self.hosts()
        if host_of(url) not in hosts:
            hosts = await self.hosts(fresh=True)
        return await self.reader.fetch(url, hosts)


class _SharedTurns:
    """The coordinator of M5-37 on a connection of its own that is opened again once it broke (a restart of Postgres, a
    connection closed while idle): one failed tile, not every tile until ``api`` restarts."""

    def __init__(self) -> None:
        self._conn: psycopg.AsyncConnection | None = None
        self._inner: PostgresHostCoordinator | None = None
        self._lock = asyncio.Lock()

    async def _current(self) -> PostgresHostCoordinator:
        async with self._lock:
            if self._inner is None or self._conn is None or self._conn.closed or self._conn.broken:
                if self._conn is not None:
                    await self._conn.close()
                self._conn = await psycopg.AsyncConnection.connect(autocommit=True)
                self._inner = PostgresHostCoordinator(self._conn)
            return self._inner

    async def reserve(self, host: str, interval_s: float, max_wait_s: float) -> float:
        return await (await self._current()).reserve(host, interval_s, max_wait_s)

    async def pause_left(self, host: str) -> float:
        return await (await self._current()).pause_left(host)

    async def report(self, host: str, *, failed: bool, retry_after_s: float | None = None) -> None:
        await (await self._current()).report(host, failed=failed, retry_after_s=retry_after_s)

    @asynccontextmanager
    async def place(self, host: str, cap: int) -> AsyncIterator[int]:
        async with (await self._current()).place(host, cap) as slot:
            yield slot

    async def aclose(self) -> None:
        if self._conn is not None:
            await self._conn.close()


@asynccontextmanager
async def open_map_images(pool: object, host_limits: Mapping[str, HostLimit]) -> AsyncIterator[MapImages]:
    """The map images of the process: the licences, ``display_rules.yaml`` and ``blocked.yaml`` of the image, and a
    reader whose gateways take their turns, places and breaker per host from Postgres on a connection of their own, as
    ``materialize`` and the harvest do (M5-37; A3 plan F3)."""
    terms = load_licences(read_sources()).terms
    rules = read_display_rules()
    blocked = frozenset(line.host for line in load_blocked() if line.scope is BlockScope.HOST and line.host)

    def policy(hosts: frozenset[str]) -> Policy:
        return map_image_policy(
            hosts,
            connections={h: limit.connections for h, limit in host_limits.items()},
            intervals={h: limit.interval_s for h, limit in host_limits.items() if limit.interval_s is not None},
            read_timeouts={h: limit.timeout_s for h, limit in host_limits.items() if limit.timeout_s is not None},
        )

    coordinator = _SharedTurns()
    reader = MapImageReader(lambda p: Gateway(p, coordinator=coordinator), policy)
    try:
        yield MapImages(pool, terms, rules, blocked, reader)
    finally:
        await reader.aclose()
        await coordinator.aclose()


def _service(request: Request) -> MapImages | None:
    return getattr(request.app.state, "earthx_map_images", None)


def _answer(result: Served | Refused) -> Response:
    if isinstance(result, Refused):
        return Response(status_code=result.status)
    return Response(content=result.body, media_type=result.content_type,
                    headers={"Cache-Control": result.cache_control, "X-EarthX-Source": "service"})


async def _servable(request: Request, dataset_id: str) -> tuple[MapImages, BlockAddress] | Response:
    service = _service(request)
    if service is None:
        return Response(status_code=503)
    if not 0 < len(dataset_id) <= _MAX_ID:
        return Response(status_code=404)
    block = await service.block(dataset_id)
    if block == "gone":
        return Response(status_code=410)
    if block is None or not block.kind.is_map_image:
        return Response(status_code=404)
    return service, block


@router.get("/listed/{dataset_id}/map/{z}/{x}/{y}")
async def listed_map_tile(request: Request, dataset_id: str, z: int, x: int, y: int) -> Response:
    if not 0 <= z <= 24 or not 0 <= x < 2**z or not 0 <= y < 2**z:
        return Response(status_code=404)
    found = await _servable(request, dataset_id)
    if isinstance(found, Response):
        return found
    service, block = found
    return _answer(await map_tile(block, Tile(z, x, y), service.fetch, service.rules))


@router.get("/listed/{dataset_id}/legend")
async def listed_map_legend(request: Request, dataset_id: str) -> Response:
    found = await _servable(request, dataset_id)
    if isinstance(found, Response):
        return found
    service, block = found
    return _answer(await map_legend(block, service.fetch, service.rules))
