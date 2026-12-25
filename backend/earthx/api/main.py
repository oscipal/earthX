"""Process entrypoint for `api` (architekturplan.md 3.2): the outward STAC API.

Collections come from pgstac; items are federated per collection through
``FederatingCoreCrudClient`` (adr/0005, docs/plans/m1/m1-07-stac-api.md). Two things are
hard-set here rather than left to the environment, because both are safety
properties, not preferences:

* **The extension set.** ``ENABLED_EXTENSIONS`` would otherwise let a misconfigured
  ``.env`` re-enable ``filter``/CQL2 (adr/0005 rule VI) or ``sort`` (plan §6, F2) —
  a constructor keyword wins over the environment in ``pydantic-settings``, so
  passing it here is what actually keeps the promise, not a comment asking an
  operator to leave the variable alone.
* **The route prefix**, ``/stac`` — the prototype under ``backend/app`` already
  answers under ``/api`` and ``/`` (plan §9); this API must never shadow it.

``/health`` is added directly on the base app, not through the prefixed STAC router,
so the existing compose healthcheck (``docker-compose.yml``, ``curl .../health``)
keeps working unchanged.
"""

from __future__ import annotations

import asyncio
import logging
import os
import time
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager

from fastapi import FastAPI, Response
from psycopg_pool import AsyncConnectionPool, ConnectionPool
from stac_fastapi.extensions.collection_search import CollectionSearchPostExtension
from stac_fastapi.pgstac.app import instantiate_api
from stac_fastapi.pgstac.config import PostgresSettings, ServerSettings, Settings
from stac_fastapi.pgstac.db import close_db_connection, connect_to_db
from stac_fastapi.pgstac.models.extensions import Extensions

from earthx.adapters import ADAPTER_SPECS, AdapterSpecs, check_adapter_specs
from earthx.api.account_route import router as account_router
from earthx.api.account_sweep import jobs_step, open_accounts, sweeping
from earthx.api.aoi_cloud_filter import settle
from earthx.api.aoi_upload_route import router as aoi_upload_router
from earthx.api.boundary_tile_route import BoundaryTiles
from earthx.api.boundary_tile_route import router as boundary_tile_router
from earthx.api.catalogue_route import router as catalogue_router
from earthx.api.collection_search import collection_search_extension, keep_searches_out_of_errors
from earthx.api.coverage_route import build_router as build_coverage_router
from earthx.api.crs_info import switch_off_proj_network
from earthx.api.dependencies import (
    build_gateway,
    build_geocoder,
    cache_pool,
    policy_from_registry,
    resolve_public_base,
    resolve_tiler_base,
    vector_pool,
    warn_retired_settings,
)
from earthx.api.discoverability_route import build_router as build_discoverability_router
from earthx.api.federating_client import ESTIMATED_FROM, FederatingCoreCrudClient
from earthx.api.geocode_route import router as geocode_router
from earthx.api.item_source import build_item_batch_source, build_item_source, check_item_holdings
from earthx.api.job_events import JobEvents
from earthx.api.key_checker import KeyChecker
from earthx.api.key_socket import KeySocket
from earthx.api.keyed_results import ResultOwners
from earthx.api.keyed_tiles import KEYED_PREFIX, KeyedTiles, build_keyed_app
from earthx.api.keys_route import router as keys_router
from earthx.api.map_image_route import open_map_images
from earthx.api.map_image_route import router as map_image_router
from earthx.api.mosaic_selection import SelectionStore
from earthx.api.processing_route import JobApi
from earthx.api.processing_route import router as processing_router
from earthx.api.result_tiles import ResultSources
from earthx.api.vector_tile_route import open_vector_tiles
from earthx.api.vector_tile_route import router as vector_tile_router
from earthx.catalog.datasets import registry as dataset_registry
from earthx.catalog.embedding import load_query_vectors
from earthx.catalog.registry import DatasetRegistry
from earthx.catalog.search_index import check_embeddings, check_search_index
from earthx.gateway import CachingResolver, ReadSlots, source_instances_from_env, user_agent_from_env
from earthx.gateway.gdal import crop_gdal_options, gdal_options, tile_gdal_options
from earthx.identity.accounts import Accounts
from earthx.identity.config import from_environ as identity_config
from earthx.jobs.key_socket import socket_dir
from earthx.logging import RequestIdMiddleware, configure_logging, drop_records
from earthx.objectstore.results import Store
from earthx.processing.index_presets import check_index_presets
from earthx.processing.operators import REGISTRY as OPERATORS
from earthx.processing.operators import OperatorRegistry
from earthx.processing.quick_presets import check_quick_presets
from earthx.readers.cog import SPLINE_WARNING_FILTER
from earthx.readers.key_limits import keyed_instances

LOGGER = logging.getLogger("earthx.api.main")


class _Extensions(Extensions):
    """The extensions of pgstac, with Collection Search by ``GET`` and ``POST`` and ``q`` (M5-22 plan §3.7).

    Not from ``ENABLED_EXTENSIONS``: the library's own Collection Search is ``GET`` only, and its Free-text extension
    claims a conformance class this search does not meet (adr/0026 §4.5). The ``POST`` route gets a client of its own,
    because ``instantiate_api`` builds the one of the other routes itself.
    """

    @property
    def collection_search(self) -> CollectionSearchPostExtension:  # type: ignore[override]
        return collection_search_extension(FederatingCoreCrudClient(), self.settings)


# adr/0005 rule VI, plan §6 F2, M3-13 F5: `pagination` describes our own paging;
# `filter` (CQL2) and `sort` are two extensions the federated path cannot yet honour,
# and `query`/`fields` turned out (M3-13 plan §2.2) to be a third and fourth — both
# advertised on the landing page (K8) but silently dropped on a federated collection,
# because the federated path never builds either into the upstream request. None of
# the four is ever enabled, whatever ENABLED_EXTENSIONS says; `federating_client`'s
# own `_DISALLOWED_QUERY_KEYS` turns a request that still sets one into a `400`
# instead of a silently ignored parameter.
_ENABLED_EXTENSIONS = ["pagination"]
_PREFIX_PATH = "/stac"

# M4-08b: the job API takes jobs through the queue of `jobs`, which speaks synchronous psycopg.
# A small pool of its own, like the search cache's: this process's own traffic, never a bulk read.
_JOB_POOL_MIN_SIZE = 1
_JOB_POOL_MAX_SIZE = 4
_JOB_POOL_TIMEOUT_S = 5.0
# DS-03a2: how long the end of the process waits for the cloud-share measures a response left running.
_SETTLE_TIMEOUT_S = 10.0
# M5-56 (Otto, 18.11.2026): a search over this platform's own collections names its total, `numberMatched`, so that the results
# list says "300/2,814" and "Load more" instead of stopping at what it loaded. pgstac counts exactly where the plan expects fewer
# hits and a lower cost than its thresholds (100 000 each), and takes the estimate of the plan from there on; the answer is then
# marked (`federating_client.ESTIMATED_FROM`). A count is kept for an hour, so that "Load more" and the same search again do not
# count again. Measured over 10^6 synthetic items: plan M5-56 in `docs/plans/m5/m5-discovery-und-suche.md`.
PGSTAC_COUNT_SETTINGS = {
    "pgstac.context": "auto",
    "pgstac.context_estimated_count": str(ESTIMATED_FROM),
    # The cost of the plan, in pgstac's own units; pgstac's default as well (Otto, 18.11.2026).
    "pgstac.context_estimated_cost": "100000",
    "pgstac.context_stats_ttl": "1 hour",
}


def postgres_settings() -> PostgresSettings:
    """pgstac's settings from the environment, with :data:`PGSTAC_COUNT_SETTINGS` on every connection of its pool.

    On the server the password is a file (M6-06, adr/0042 §6.3): with PGPASSFILE and without PGPASSWORD the DSN carries
    no password, and asyncpg reads the file itself, as libpq does for the other pools. Without either, the start stops.
    """
    if "PGPASSWORD" in os.environ:
        settings = PostgresSettings()
    elif os.environ.get("PGPASSFILE"):
        settings = PostgresSettings(pgpassword="")
    else:
        raise RuntimeError("the password of Postgres is missing: set PGPASSWORD, or PGPASSFILE on the server (M6-06)")
    server = ServerSettings(**{**settings.server_settings.model_dump(), **PGSTAC_COUNT_SETTINGS})
    return settings.model_copy(update={"server_settings": server})


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    # Providing a custom lifespan to `instantiate_api` replaces its default one
    # entirely (its own docstring: "the caller is responsible for managing db
    # connections") — pgstac's own asyncpg pool is opened and closed here too.
    # M5-18 §3.1: one User-Agent per instance, checked before anything goes out; the error names the variable.
    user_agent_from_env()
    warn_retired_settings()
    # The job API signs result links, so the process does not start without the object store's
    # configuration (M4-08b F7): a missing value names itself in the error, never its value.
    store = Store.from_environ()
    # M6-17b: accounts only with EARTHX_ACCESS=accounts; a missing or unusable setting stops the start, naming itself.
    accounts_config = identity_config()
    await connect_to_db(app, postgres_settings=postgres_settings(), add_write_connection_pool=False)
    try:
        async with AsyncExitStack() as vectors_stack, cache_pool() as pool:
            # adr/0011 §7 D2: routing reads the registry, so pgstac must not say
            # otherwise; a disagreement stops the start (Otto, M4-01a F2).
            async with pool.connection() as conn:
                await check_item_holdings(app.state.earthx_registry, conn)
                # M5-22 plan §3.4, A3: a new search text never runs on an old index.
                await check_search_index(app.state.earthx_registry, conn)
                # M5-23: the vector arm, where the image has the model (plan A1); its full entries need its vectors.
                query_vectors = await asyncio.to_thread(load_query_vectors)
                if query_vectors is not None:
                    await check_embeddings(conn, query_vectors.embedder.name)
            if query_vectors is None:
                LOGGER.info("the dataset search runs without its vector arm: no embedding model configured")
            else:
                app.state.earthx_vector_pool = await vectors_stack.enter_async_context(vector_pool())
            app.state.earthx_query_vectors = query_vectors
            app.state.earthx_cache_pool = pool
            app.state.earthx_gateway = build_gateway(app.state.earthx_policy, app.state.earthx_read_slots)
            # A3: the map images of listed entries, through a gateway of their own (adr/0039 §4.2, §8.6).
            app.state.earthx_map_images = await vectors_stack.enter_async_context(
                open_map_images(pool, app.state.earthx_registry.host_limits)
            )
            # A4: the vector tiles and style of listed entries, read from the display files of the object store.
            app.state.earthx_vector_tiles = open_vector_tiles(pool, store)
            # A21a: the tiles of the boundary sets of the statistics map, from reference/boundaries/ of the store.
            app.state.earthx_boundary_tiles = BoundaryTiles(pool, store)
            # M6-17b: the accounts and their upkeep (plan §3.7); `None` while they are off, and `/account` is a 404.
            accounts = await vectors_stack.enter_async_context(open_accounts(accounts_config))
            await vectors_stack.enter_async_context(sweeping(accounts))
            if accounts is not None and accounts.user_keys is not None:
                # M5-46: a key is checked at its provider through this process's gateway before it is stored.
                accounts.user_keys.check = KeyChecker(app.state.earthx_registry.providers, app.state.earthx_gateway)
            app.state.earthx_accounts = accounts
            _open_keyed(app, pool, accounts)
            # `timeout`: a request that waits for one of the four connections waits 5 s, not 30,
            # so a flood of job requests cannot hold every worker thread of the process for long
            # (the health check shares them).
            job_pool = ConnectionPool(
                conninfo="",
                min_size=_JOB_POOL_MIN_SIZE,
                max_size=_JOB_POOL_MAX_SIZE,
                timeout=_JOB_POOL_TIMEOUT_S,
                kwargs={"autocommit": True},
                open=False,
            )
            await asyncio.to_thread(job_pool.open, True)
            if accounts is not None:
                # Step 2 of deleting an account (plan §3.6): its jobs, permalinks and bundles.
                accounts.jobs_step = jobs_step(job_pool)
            events = JobEvents(job_pool)
            key_socket: KeySocket | None = None
            try:
                await events.start()
                # M5-48 §2.1: the socket the worker opens the key of a run through, wherever its volume is mounted.
                directory = socket_dir()
                if directory is not None:
                    key_socket = KeySocket(
                        directory,
                        pool=pool,
                        keys=None if accounts is None else accounts.user_keys,
                        providers=app.state.earthx_registry.providers,
                    )
                    await key_socket.start()
                    app.state.earthx_key_socket = key_socket
                app.state.earthx_job_api = JobApi(
                    registry=app.state.earthx_registry,
                    operators=app.state.earthx_operators,
                    item_source=build_item_source(
                        app.state.earthx_registry, app.state.earthx_adapters, app.state.earthx_gateway, pool
                    ),
                    gateway=app.state.earthx_gateway,
                    store=store,
                    pool=job_pool,
                    events=events,
                    tiler_base=resolve_tiler_base(),
                )
                # M5-48 §2.10: the tiles of a result read with a key come from here, to its owner alone.
                app.state.earthx_keyed_app.state.earthx_results = ResultSources(store, clock=time.monotonic, keyed=True)
                app.state.earthx_keyed_app.state.earthx_result_owners = ResultOwners(job_pool)
                # M3-07a: a second, separate gateway that can reach only the geocoder's
                # host — never a dataset's asset host, and no dataset route can reach it
                # either. None of the attributes below are set at all when place
                # search is off; the route treats their absence as "not available".
                geocoder = build_geocoder()
                if geocoder is not None:
                    geocoder_gateway, geocoder_config = geocoder
                    app.state.earthx_geocoder_gateway = geocoder_gateway
                    app.state.earthx_geocoder_url = geocoder_config.base_url
                    app.state.earthx_geocode_cache_secret = geocoder_config.cache_secret
                try:
                    yield
                finally:
                    # Measures of the cloud share that a response left running store into the pool closed below.
                    try:
                        await asyncio.wait_for(settle(), _SETTLE_TIMEOUT_S)
                    except TimeoutError:
                        LOGGER.warning("measures of the cloud share still running at shutdown")
                    if geocoder is not None:
                        await geocoder_gateway.aclose()
            finally:
                app.state.earthx_key_socket = None
                if key_socket is not None:
                    await key_socket.stop()
                app.state.earthx_job_api = None
                app.state.earthx_accounts = None
                app.state.earthx_keyed_app.state.earthx_keyed = None
                app.state.earthx_keyed_app.state.earthx_accounts = None
                app.state.earthx_keyed_app.state.earthx_results = None
                app.state.earthx_keyed_app.state.earthx_result_owners = None
                await events.stop()
                await asyncio.to_thread(job_pool.close)
    finally:
        await close_db_connection(app)


def _open_keyed(app: FastAPI, pool: AsyncConnectionPool, accounts: Accounts | None) -> None:
    """What ``/keyed/`` reads with (M5-47 plan §3.4): this process's gateway, items, selections and the users' keys.
    Without accounts or the instance key there is no key to read with, and every tile there is locked."""
    keyed = app.state.earthx_keyed_app.state
    gateway = app.state.earthx_gateway
    registry = app.state.earthx_registry
    keyed.earthx_cache_pool = pool
    keyed.earthx_item_source = build_item_source(registry, app.state.earthx_adapters, gateway, pool)
    keyed.earthx_item_batches = build_item_batch_source(registry, app.state.earthx_adapters, gateway, pool)
    keyed.earthx_mosaic_selections = SelectionStore(pool)
    keyed.earthx_accounts = accounts
    if accounts is None or accounts.user_keys is None:
        return
    # A bad EARTHX_KEYED_INSTANCES, or one that leaves a provider no connection, stops the start (plan §3.7).
    tiles = KeyedTiles(registry.providers, gateway, asyncio.get_running_loop(), instances=keyed_instances())
    tiles.attach(accounts.user_keys)
    keyed.earthx_keyed = tiles


def build_app(
    registry: DatasetRegistry | None = None,
    *,
    adapters: AdapterSpecs = ADAPTER_SPECS,
    operators: OperatorRegistry = OPERATORS,
) -> FastAPI:
    """The api application. ``registry``, ``adapters`` and ``operators`` are arguments so that a
    test can route collections and run operators of its own (M4-01a, M4-01b, M4-08b), the same
    shape ``api.tiler.build_app`` has; the process entrypoint below takes the defaults, the registry of the process
    (:func:`~earthx.catalog.datasets.registry`) among them.

    A registry entry that asks an adapter for something ``adapters`` lacks stops
    the build (:func:`~earthx.adapters.check_adapter_specs`, M4-01b F1), and so does an index preset
    ``band_math`` would refuse (:func:`~earthx.processing.index_presets.check_index_presets`, NM4-14), and a composite or
    step preset its steps would refuse (:func:`~earthx.processing.quick_presets.check_quick_presets`, M5-14).
    """
    registry = dataset_registry() if registry is None else registry
    check_adapter_specs(registry, adapters)
    check_index_presets(registry)
    check_quick_presets(registry, operators)
    # M3-16: this process's own JSON logging, before anything can log a line
    # (K-01/K-02) — the compose command starts it with `--no-access-log`, so
    # `RequestIdMiddleware` below is this process's only access log.
    configure_logging()
    # M5-47 H21 = 1: as in the tiler; `api` reads GCP files for the area statistics and under `/keyed/`.
    drop_records(SPLINE_WARNING_FILTER)
    # M4-13c-3: the CRS route answers from the local EPSG database; PROJ fetches nothing, whatever
    # `PROJ_NETWORK` says in the environment.
    switch_off_proj_network()
    settings = Settings(enabled_extensions=_ENABLED_EXTENSIONS, prefix_path=_PREFIX_PATH)
    # `Extensions()` on its own would build a *second*, default-constructed
    # `Settings()` that never sees `_ENABLED_EXTENSIONS` — passing `settings` here
    # explicitly is what makes the hard-set extension list actually reach the
    # routes `instantiate_api` builds, not just the object this function holds.
    extensions = _Extensions(settings=settings)
    api = instantiate_api(client=FederatingCoreCrudClient, settings=settings, extensions=extensions, lifespan=_lifespan)
    app = api.app
    app.add_middleware(RequestIdMiddleware)
    keep_searches_out_of_errors(app, f"{_PREFIX_PATH}/collections")
    # What routes a collection federated or materialized (adr/0011 §7 D2), and
    # what the gateway's allowlist and the start-up comparison are built from.
    app.state.earthx_registry = registry
    # Which source answers what (adr/0011 F1): search, item fetch and coverage
    # dispatch through this table, never a module-wide default.
    app.state.earthx_adapters = adapters
    # M4-08b: the operators the job API describes and accepts; what the lifespan hands the routes
    # (`earthx_job_api`) is set once the process has its pools.
    app.state.earthx_operators = operators
    app.state.earthx_job_api = None
    # M6-17b: what the lifespan opens for `/account` (`identity`), only with EARTHX_ACCESS=accounts.
    app.state.earthx_accounts = None
    # DS-03: the search measures the cloud share of a scene itself (`api.aoi_cloud_filter`), so this process reads
    # rasters like the tiler: the registry's allowlist, the gateway's GDAL options, and one limit on the readers
    # per host that every search and the gateway of the process share (plan §6.9 F2d, M5-36 §4.1). The caps are this
    # instance's share of each source's cap (M5-36 §5.1); a bad EARTHX_SOURCE_INSTANCES stops the start.
    policy = policy_from_registry(registry, instances=source_instances_from_env())
    app.state.earthx_policy = policy
    app.state.earthx_resolver = CachingResolver()
    app.state.earthx_gdal_options = gdal_options(policy)
    app.state.earthx_read_slots = ReadSlots(policy)

    @app.get("/health")
    async def health(response: Response) -> dict:
        # M5-48 §2.1: where the volume of the key socket is mounted, the socket is part of the health (compose-topology).
        key_socket = getattr(app.state, "earthx_key_socket", None)
        if key_socket is not None and not key_socket.healthy():
            response.status_code = 503
            return {"status": "unavailable", "service": "api"}
        return {"status": "ok", "service": "api"}

    # Outside `/stac` on purpose (M2-05b, plan §6.6 F1 a): the answer is not a STAC
    # object, and `/stac` stays the namespace of the standard.
    app.include_router(build_coverage_router(registry, adapters))
    # M3-06a: an uploaded AOI file has nothing to do with STAC either, and needs
    # neither a dataset nor `gateway` — no reason to live on `tiler`.
    app.include_router(aoi_upload_router)
    # M3-07a: place search, also outside `/stac` and also not a dataset route.
    app.include_router(geocode_router)
    # M5-40: what the filters of the Data catalogue offer, read from files of the image; not STAC either.
    app.include_router(catalogue_router)
    # M4-08b: the job API under its own prefix, in the form of OGC API – Processes with no
    # conformance claimed (adr/0014 §15d).
    app.include_router(processing_router)
    # M6-17b: sign-in and account under `/account` (adr/0043 §7.1); every route a 404 while accounts are off.
    app.include_router(account_router)
    # M5-45: the users' keys under `/keys`; a 404 while accounts or the instance key (S29) are off.
    app.include_router(keys_router)
    # A3: the tiles and legend of a listed entry's map image, outside `/stac` (adr/0039 §4.2).
    app.include_router(map_image_router)
    # A4: the vector tiles and the style of a listed entry's vector block, outside `/stac` as well.
    app.include_router(vector_tile_router)
    app.include_router(boundary_tile_router)
    # M5-47: the tiles of entries read with a user's own key, in an application of their own (plan §3.4).
    keyed = build_keyed_app(registry)
    keyed.state.earthx_policy = policy
    keyed.state.earthx_resolver = app.state.earthx_resolver
    keyed.state.earthx_adapters = adapters
    keyed.state.earthx_gdal_options = tile_gdal_options(policy)
    keyed.state.earthx_crop_gdal_options = crop_gdal_options(policy)
    app.state.earthx_keyed_app = keyed
    app.mount(KEYED_PREFIX, keyed)
    # M5-25: a page with JSON-LD per dataset, the sitemap and robots.txt, for search engines; outside `/stac` as well.
    app.include_router(build_discoverability_router(registry, resolve_public_base()))

    return app


app = build_app()
