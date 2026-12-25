"""Tiles read with a user's own key, under ``/keyed/`` in `api` (adr/0034 §5.4; M5-47 plan §3.4, H6 = 1, H12–H14).

Only `api` holds the instance key (S29) and the session, so the tiles of an entry with ``W3`` come from here, and the
`tiler` locks every one of them. The routes are those of the `tiler` (:mod:`earthx.api.tiler`): the tile, TileJSON,
statistics and point of a scene, the mosaic of a pass with its selection and order, and the outline of a pixel. They run
in an application of their own, mounted at :data:`KEYED_PREFIX`, with the read errors of the `tiler` and these steps, in
this order, before any cache:

1. The entry reads with a key (``W3``), else ``404``. Since M5-48 (J9) a tile with an ``op`` reads with the key too.
2. A session from the cookie, else ``403`` with ``X-EarthX-Locked``.
3. The account's key for the entry's provider, stored and not expired; opened with S29 and kept at most
   :data:`OPENED_FOR_S` in this process (H12). Without one, ``403`` with ``X-EarthX-Locked``.

Only then the item cache, the head and block caches of the reads and the statistics, which are kept for
:data:`STATISTICS_TTL_S` in this process and never in Postgres (H14). Every answer, errors included, is
``private, no-store`` with ``Vary: Cookie``. At most :data:`KEYED_CONCURRENT` requests run here at once; one more waits
:data:`KEYED_WAIT_S`, then ``503`` (H6), so that tiles with a key leave the search its share of the process.

A read the provider refuses with a key code, asked twice (H24 = 1, :mod:`earthx.readers.keyed`), sets off the check of
:meth:`~earthx.identity.keys.Keys.recheck`: a key it deletes answers ``403`` with ``X-EarthX-Locked``, any other outcome
``502``, and the key stays. The first tile a still unconfirmed key reads confirms it (H22). Nothing of a key, an address
or a range goes into a log line.
"""

from __future__ import annotations

import asyncio
import logging
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from earthx.access.tiles import tile_size_allowed
from earthx.api import mosaic_tiles
from earthx.api.key_lock import KEYED_READ, NO_STORE, KeyedRead, locked
from earthx.api.keyed_results import keyed_result_path
from earthx.api.result_tiles import ROUTER_PREFIX as RESULT_ROUTER_PREFIX
from earthx.api.result_tiles import build_result_factory
from earthx.api.tiler import (
    MOSAIC_ROUTER_PREFIX,
    PIXEL_ROUTE,
    ROUTER_PREFIX,
    SCENE_ORDER_ROUTE,
    add_read_error_handlers,
    add_selection_route,
    mosaic_tile_factory,
    pixel_of_point,
    scene_order,
    scene_tile_factory,
)
from earthx.catalog.providers import KeyProvider
from earthx.catalog.registry import DatasetRegistry, RetiredDatasetError, UnknownDatasetError
from earthx.gateway import Gateway
from earthx.identity.keys import USABLE, Keys, KeySpec
from earthx.identity.sessions import SESSION_COOKIE
from earthx.processing.keyed import RunKey, set_for_request
from earthx.readers.block_cache import BlockCache
from earthx.readers.credential import Credential
from earthx.readers.head_cache import HeadCache
from earthx.readers.key_limits import KeyLimits, share_per_process
from earthx.readers.keyed import KeyedReadFailed, KeyedVia

__all__ = [
    "KEYED_CONCURRENT",
    "KEYED_PREFIX",
    "KEYED_WAIT_S",
    "OPENED_FOR_S",
    "KeyedTiles",
    "build_keyed_app",
]

LOGGER = logging.getLogger("earthx.api.keyed")

KEYED_PREFIX = "/keyed"
#: Requests under ``/keyed/`` at once in one process (H6, Otto 20.12.2026).
KEYED_CONCURRENT = 8
#: How long one more waits for a place before ``503``.
KEYED_WAIT_S = 2.0
#: How long an opened key stays in the memory of the process (adr/0034 §5.3, H12 = 1).
OPENED_FOR_S = 60.0
STATISTICS_TTL_S = 300.0
STATISTICS_ENTRIES = 512

_CONFIRM = "earthx_keyed_confirm"
_REFUSED = "the source refused the read"


@dataclass(frozen=True)
class _Opened:
    credential: Credential = field(repr=False)
    stored_at: datetime
    shown: str
    until: float


class StatisticsInMemory:
    """The statistics of reads with a key: in this process only, behind the check of the key (H14 = 1, C1a)."""

    def __init__(self, *, entries: int = STATISTICS_ENTRIES, ttl_s: float = STATISTICS_TTL_S,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self._entries: OrderedDict[str, tuple[float, dict[str, Any]]] = OrderedDict()
        self._max, self._ttl_s, self._clock = entries, ttl_s, clock
        self._lock = threading.Lock()

    async def get(self, key: str) -> dict[str, Any] | None:
        with self._lock:
            found = self._entries.get(key)
            if found is None or self._clock() - found[0] > self._ttl_s:
                self._entries.pop(key, None)
                return None
            self._entries.move_to_end(key)
            return found[1]

    async def set(self, key: str, value: dict[str, Any], *, dataset_id: str, ttl_s: float = STATISTICS_TTL_S) -> None:
        with self._lock:
            self._entries[key] = (self._clock(), value)
            self._entries.move_to_end(key)
            while len(self._entries) > self._max:
                self._entries.popitem(last=False)


class KeyedTiles:
    """What ``/keyed/`` keeps in one process: the opened keys, the ways of the reads and the statistics."""

    def __init__(
        self,
        providers: Mapping[str, KeyProvider],
        gateway: Gateway,
        loop: asyncio.AbstractEventLoop,
        *,
        instances: int,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.providers = providers
        # The tiles have what the runs of the worker leave of the key's connections (M5-48 J6).
        shares = share_per_process(
            {pid: spec.connections_per_key - spec.job_connections_per_key for pid, spec in providers.items()}, instances
        )
        self.blocks = BlockCache()
        self.via = KeyedVia(gateway, loop, HeadCache(), KeyLimits(shares), self.blocks)
        self.statistics = StatisticsInMemory()
        self.keys: Keys | None = None
        self._opened: dict[tuple[str, str], _Opened] = {}
        self._clock = clock

    def attach(self, keys: Keys) -> None:
        """Read the keys of ``keys``, and forget what is kept of one when it is stored, removed or deleted."""
        self.keys = keys
        keys.on_change = self.forget

    def forget(self, account: str, provider: str | None) -> None:
        """The opened key and the kept ranges of ``account`` for ``provider`` (``None``: for every provider) go."""
        for found in [found for found in self._opened if found[0] == account and provider in (None, found[1])]:
            del self._opened[found]
        for provider_id in self.providers if provider is None else (provider,):
            self.blocks.drop_scope((account, provider_id))

    def spec(self, provider: KeyProvider) -> KeySpec:
        return KeySpec(provider.provider_id, provider.title, provider.credential.value, provider.fields)

    async def opened(self, account: str, provider: KeyProvider) -> _Opened | None:
        """The account's key for ``provider``, opened, if it may read now; from memory for :data:`OPENED_FOR_S`."""
        cached = self._opened.get((account, provider.provider_id))
        if cached is not None and self._clock() < cached.until:
            return cached
        self._opened.pop((account, provider.provider_id), None)
        if self.keys is None:
            return None
        found = await self.keys.opened(account, self.spec(provider))
        if found is None or found.shown not in USABLE:
            return None
        try:
            credential = Credential(
                provider.provider_id, provider.credential.value, {k: v.reveal() for k, v in found.values.items()}
            )
        except ValueError:
            return None
        opened = _Opened(credential, found.stored_at, found.shown, self._clock() + OPENED_FOR_S)
        self._opened[(account, provider.provider_id)] = opened
        return opened

    async def confirm(self, account: str, provider: str, stored_at: datetime) -> None:
        """A read with a key that ``/keys`` does not show as ``valid`` went through: the key is confirmed (H22)."""
        if self.keys is not None and await self.keys.confirm(account, provider, stored_at):
            self._opened.pop((account, provider), None)


def _tiles(request: Request) -> KeyedTiles:
    tiles = getattr(request.app.state, "earthx_keyed", None)
    if tiles is None:
        raise HTTPException(status_code=503, detail="tiles with a key are not served by this process")
    return tiles


async def keyed_access(request: Request) -> None:
    """Steps 1 to 3 of the module doc, before anything else of the request; then :data:`KEYED_READ` for its reads."""
    registry: DatasetRegistry = request.app.state.earthx_registry
    dataset = str(request.path_params.get("dataset"))
    try:
        config = registry.get(dataset)
    except RetiredDatasetError as error:
        raise HTTPException(status_code=410, detail=error.retired.message) from None
    except UnknownDatasetError:
        raise HTTPException(status_code=404, detail=f"no dataset {dataset!r}") from None
    provider = registry.key_provider(config)
    if provider is None:
        raise HTTPException(status_code=404, detail=f"no dataset {dataset!r} read with a key")
    # Without accounts or the instance key (``earthx_keyed`` unset) nobody has a key here: locked, like no key.
    tiles = getattr(request.app.state, "earthx_keyed", None)
    accounts = getattr(request.app.state, "earthx_accounts", None)
    session = None if accounts is None or tiles is None else await accounts.session(request.cookies.get(SESSION_COOKIE))
    opened = None if session is None else await tiles.opened(session.account_id, provider)
    if opened is None:
        raise locked(provider.provider_id, provider.title, config.dataset_id)
    account = session.account_id
    KEYED_READ.set(KeyedRead(provider.provider_id, provider.s3_region, account, opened.credential, tiles.via))
    # The steps of an operator tile open their sources in `processing` (M5-48 J9): with the same key and way.
    set_for_request(RunKey(provider.provider_id, provider.s3_region, account, opened.credential, tiles.via))
    request.state.earthx_keyed_key = (account, provider, opened)
    if opened.shown != "valid":
        request.scope.setdefault("state", {})[_CONFIRM] = lambda: tiles.confirm(account, provider.provider_id, opened.stored_at)


def _statistics(request: Request) -> StatisticsInMemory:
    return _tiles(request).statistics


class KeyedGate:
    """At most :data:`KEYED_CONCURRENT` requests at once, and every answer ``private, no-store`` (module doc)."""

    def __init__(self, app: ASGIApp, *, concurrent: int = KEYED_CONCURRENT, wait_s: float = KEYED_WAIT_S) -> None:
        self.app = app
        self.places = asyncio.Semaphore(concurrent)
        self.wait_s = wait_s

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        # The links a TileJSON hands out point back under the prefix this application is mounted at.
        scope["app_root_path"] = scope.get("root_path", "")
        status: list[int] = []

        async def private(message: Message) -> None:
            if message["type"] == "http.response.start":
                status.append(message["status"])
                headers = MutableHeaders(scope=message)
                headers["Cache-Control"] = NO_STORE
                headers.append("Vary", "Cookie")
            await send(message)

        try:
            await asyncio.wait_for(self.places.acquire(), self.wait_s)
        except TimeoutError:
            response = JSONResponse(
                {"detail": "too many tiles with a key at once; ask again"}, status_code=503, headers={"Retry-After": "2"}
            )
            await response(scope, receive, private)
            return
        try:
            await self.app(scope, receive, private)
        except Exception as error:  # noqa: BLE001 - the kind only: a driver's text can name an address
            LOGGER.error("a request with a key failed", extra={"error_kind": type(error).__name__})
            if not status:
                await JSONResponse({"detail": "the tile could not be made"}, status_code=500)(scope, receive, private)
            return
        finally:
            self.places.release()
        confirm = scope.get("state", {}).pop(_CONFIRM, None)
        if confirm is not None and status and status[0] < 400:
            try:
                await confirm()
            except Exception as error:  # noqa: BLE001 - confirmed at the next tile instead
                LOGGER.warning("a key could not be confirmed", extra={"error_kind": type(error).__name__})


async def _keyed_read_failed(request: Request, error: KeyedReadFailed) -> JSONResponse:
    """The read was refused or failed: a refusal of the key starts its check (H24 = 1), the rest is the source's."""
    found = getattr(request.state, "earthx_keyed_key", None)
    LOGGER.warning("a read with a key failed", extra={"keyed_kind": error.kind})
    if error.kind == "source_429":
        return JSONResponse({"detail": "the source is busy; ask again"}, status_code=503, headers={"Retry-After": "5"})
    if error.kind not in ("credential_rejected", "credential_unknown") or found is None:
        return JSONResponse({"detail": "the asset could not be read from the source"}, status_code=502)
    account, provider, _ = found
    tiles = _tiles(request)
    tiles.forget(account, provider.provider_id)
    if tiles.keys is not None:
        status = await tiles.keys.recheck(account, tiles.spec(provider))
        if status.status == "none":
            refusal = locked(provider.provider_id, provider.title)
            return JSONResponse({"detail": refusal.detail}, status_code=403, headers=refusal.headers)
    return JSONResponse({"detail": _REFUSED}, status_code=502)


def build_keyed_app(registry: DatasetRegistry) -> FastAPI:
    """The application mounted at :data:`KEYED_PREFIX`; what it reads with is set by `api`'s lifespan on its state."""
    app = FastAPI(title="earthx-keyed", openapi_url=None, docs_url=None, redoc_url=None)
    app.add_middleware(mosaic_tiles.TileOutcomeHeaders)
    app.add_middleware(KeyedGate)
    app.state.earthx_registry = registry
    app.state.earthx_keyed = None
    app.state.earthx_accounts = None
    app.state.earthx_item_source = None
    app.state.earthx_item_batches = None
    app.state.earthx_mosaic_selections = None
    app.state.earthx_cache_pool = None
    app.state.earthx_item_fetches = mosaic_tiles.ItemFetches()
    # The results read with a key, for their owner (M5-48 §2.10): set by `api`'s lifespan with the job queue.
    app.state.earthx_results = None
    app.state.earthx_result_owners = None
    first = [Depends(keyed_access)]

    def router() -> APIRouter:
        return APIRouter(dependencies=[*first, Depends(tile_size_allowed)])

    app.include_router(scene_tile_factory(stats_cache=_statistics, router=router()).router, prefix=ROUTER_PREFIX)
    app.include_router(mosaic_tile_factory(router=router()).router, prefix=MOSAIC_ROUTER_PREFIX)
    add_selection_route(app, first)
    app.add_api_route(SCENE_ORDER_ROUTE, scene_order, methods=["POST"], dependencies=first)
    app.add_api_route(PIXEL_ROUTE, pixel_of_point, methods=["POST"], dependencies=first)
    app.include_router(build_result_factory(keyed_result_path).router, prefix=RESULT_ROUTER_PREFIX)
    add_read_error_handlers(app)
    app.add_exception_handler(KeyedReadFailed, _keyed_read_failed)
    return app
