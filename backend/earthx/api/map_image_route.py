"""The tiles, the legend and the click of a listed entry's map image (adr/0039 §4.2, §4.3, §8.6; A3 plan §5; A13 §4).

    GET /listed/{dataset_id}/map/{z}/{x}/{y}                    the tile, as the source painted it
    GET /listed/{dataset_id}/legend                             the legend of the source
    GET /listed/{dataset_id}/info/{z}/{x}/{y}/{i}/{j}           the attributes of the source at one pixel of a tile

The block comes from ``catalog.display_checks.servable_block``: the one rule that also approves and builds the allowlist
(visible with tier and approval, the entry published with a licence whose class allows the kind *now*, ``paid_offer``
included, its host not blocked). ``410`` for a tombstone, ``404`` where nothing may be served, ``204`` where the block
shows nothing, ``502`` where the source gave no image. The allowlist of the gateway is the set of hosts of the blocks
that may be served, kept for a minute per process and read again at once for a host it lacks.

The click asks the source through a reader of its own policy (at most ``max_info_bytes``, ten seconds to read), whose
gateway shares the places, the breaker and the turns of the tiles in Postgres. Its own turn per host (``info_interval_s``,
over every user and process, under a key of its own so that tiles do not wait for it) and at most ``info_concurrent``
queries at once per process: whoever would wait longer than ``info_max_wait_s`` gets ``429`` with ``Retry-After``,
without a request to the source (A13 §4.3). Nothing of the answer is kept in the server (A13 §4.4).

Neither the entry, the tile, the place of a click nor an address is logged: the access log writes the route with
placeholders (``earthx.logging``), and the gateway of the map images writes no path.
"""

from __future__ import annotations

import asyncio
import math
import time
from collections.abc import AsyncIterator, Awaitable, Callable, Collection, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Literal, Protocol

import psycopg
from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse

from earthx.access.feature_info import InfoServed, feature_info
from earthx.access.map_images import Refused, Served, map_legend, map_tile
from earthx.catalog.display import DisplayRules, read_display_rules
from earthx.catalog.display_checks import servable_block, servable_hosts
from earthx.catalog.display_tiles import BlockAddress, Tile
from earthx.catalog.hosts import HostLimit, address_separate_of
from earthx.catalog.licences import LicenceTerm, load_licences
from earthx.catalog.listed import BlockScope, load_blocked
from earthx.catalog.source_hosts import PostgresHostCoordinator
from earthx.catalog.sources import read_sources
from earthx.gateway import Gateway, Policy, host_of
from earthx.readers.mapimage import (
    INFO_DEADLINE_S,
    INFO_READ_TIMEOUT_S,
    MapImage,
    MapImageReader,
    MapImageUnavailable,
    map_image_policy,
)

__all__ = ["HOSTS_TTL_S", "MapImages", "open_map_images", "router"]

#: How long a process keeps the allowlist of the map images.
HOSTS_TTL_S = 60.0
_MAX_ID = 256

router = APIRouter()


class _Turns(Protocol):
    async def reserve(self, host: str, interval_s: float, max_wait_s: float) -> float: ...


def info_key(host: str) -> str:
    """The turn of the queries of a host, apart from its tiles: ``invalid`` is a top-level domain no source can have
    (RFC 6761), so the key is no host of a source."""
    return f"{host}.info.invalid"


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
    #: The click (A13): a reader with the policy of the query and the shared turns of the hosts; without them the route
    #: answers ``503``.
    info_reader: MapImageReader | None = None
    turns: _Turns | None = None
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep
    _hosts: tuple[float, frozenset[str]] | None = field(default=None, init=False)
    _lock: asyncio.Lock = field(default_factory=asyncio.Lock, init=False)
    _asking: int = field(default=0, init=False)

    async def block(self, dataset_id: str) -> BlockAddress | Literal["gone"] | None:
        async with self.pool.connection() as conn:  # type: ignore[attr-defined]
            return await servable_block(conn, dataset_id, "map", self.terms, self.rules, self.blocked_hosts)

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

    async def ask(self, url: str) -> MapImage:
        """The query of a click: within the number of queries at once, after the turn of its host, through the reader
        of the query. ``MapImageUnavailable`` with ``retry_after_s`` where it would have to wait longer than the rules
        allow (``429``, no request to the source)."""
        if self.info_reader is None or self.turns is None:
            raise MapImageUnavailable("no_info_reader")
        if self._asking >= self.rules.info_concurrent:
            raise MapImageUnavailable("busy", 1.0)
        self._asking += 1
        try:
            host = host_of(url)
            hosts = await self.hosts()
            if host not in hosts:
                hosts = await self.hosts(fresh=True)
            wait = await self.turns.reserve(info_key(host), self.rules.info_interval_s, self.rules.info_max_wait_s)
            if wait > self.rules.info_max_wait_s:
                raise MapImageUnavailable("rhythm", float(max(1, math.ceil(wait))))
            if wait > 0:
                await self.sleep(wait)
            async with asyncio.timeout(INFO_DEADLINE_S):
                return await self.info_reader.fetch(url, hosts)
        except MapImageUnavailable:
            raise
        except TimeoutError:
            raise MapImageUnavailable("timeout") from None
        except Exception:  # the shared turns or the allowlist (Postgres) failed: no answer for this click, the next one asks
            raise MapImageUnavailable("coordinator") from None
        finally:
            self._asking -= 1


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

    async def report(
        self,
        host: str,
        *,
        failed: bool,
        retry_after_s: float | None = None,
        trigger: str | None = None,
        hosts: int | None = None,
    ) -> None:
        await (await self._current()).report(
            host, failed=failed, retry_after_s=retry_after_s, trigger=trigger, hosts=hosts
        )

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
            address_separate=address_separate_of(host_limits),
        )

    def info_policy(hosts: frozenset[str]) -> Policy:
        return map_image_policy(
            hosts,
            connections={h: limit.connections for h, limit in host_limits.items()},
            intervals={h: limit.interval_s for h, limit in host_limits.items() if limit.interval_s is not None},
            read_timeouts={h: limit.timeout_s for h, limit in host_limits.items() if limit.timeout_s is not None},
            address_separate=address_separate_of(host_limits),
            max_bytes=rules.max_info_bytes,
            read_timeout_s=INFO_READ_TIMEOUT_S,
        )

    coordinator = _SharedTurns()
    reader = MapImageReader(lambda p: Gateway(p, coordinator=coordinator), policy)
    info_reader = MapImageReader(lambda p: Gateway(p, coordinator=coordinator), info_policy, retry=False)
    try:
        yield MapImages(pool, terms, rules, blocked, reader, info_reader=info_reader, turns=coordinator)
    finally:
        await info_reader.aclose()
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


def _answer_info(result: InfoServed | Refused) -> Response:
    if isinstance(result, Refused):
        if result.retry_after_s is not None:
            return Response(status_code=result.status, headers={"Retry-After": str(math.ceil(result.retry_after_s))})
        return Response(status_code=result.status)
    return JSONResponse(result.body, headers={"Cache-Control": result.cache_control, "X-EarthX-Source": "service"})


@router.get("/listed/{dataset_id}/info/{z}/{x}/{y}/{i}/{j}")
async def listed_map_info(request: Request, dataset_id: str, z: int, x: int, y: int, i: int, j: int) -> Response:
    service = _service(request)
    if service is None or service.info_reader is None or service.turns is None:
        return Response(status_code=503)
    size = service.rules.tile_size
    if not 0 <= z <= 24 or not 0 <= x < 2**z or not 0 <= y < 2**z or not 0 <= i < size or not 0 <= j < size:
        return Response(status_code=404)
    found = await _servable(request, dataset_id)
    if isinstance(found, Response):
        return found
    service, block = found
    if block.info_endpoint is None:
        return Response(status_code=404)
    return _answer_info(await feature_info(block, Tile(z, x, y), i, j, service.ask, service.rules))
