"""T-C: the materialize command against a real pgstac (M3-11b plan §5).

``run_materialize`` is exercised directly, against a mocked bucket
(``httpx.MockTransport``) — the command's own network calls go nowhere near a
real source here (CLAUDE.md: external sources only through synthetic
fixtures); ``main``'s real-``Gateway`` wrapper is exercised in
``backend/tests_live`` instead (T-D).

The collection this file writes and reads is a synthetic *materialized* entry
of its own, not the real ``cop-dem-glo-30`` — ``TestSearchOverACopDemShapedCollection``
is the one exception, using the real registry entry (and real tile-name ids)
to prove the DEM specifically is findable end to end, per the plan's own T-C
bullet (§5).
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import replace
from typing import Any

import httpx
import psycopg
import pytest

from earthx.adapters import NotMaterialized, UnsupportedSource, UpstreamShapeError
from earthx.api.main import app
from earthx.catalog.datasets import registry
from earthx.catalog.hosts import HostLimit
from earthx.catalog.pgstac import (
    MaterializeRunRecord,
    delete_items_except,
    last_loaded_count,
    last_source_version,
    load_collection,
    record_materialize_run,
    upsert_items,
    use_pgstac_search_path,
)
from earthx.catalog.registry import (
    AdapterKind,
    CoverageProvider,
    ItemHolding,
    OverviewMode,
    OverviewResampling,
    SearchCapabilities,
)
from earthx.discovery import materialize as materialize_module
from earthx.discovery.materialize import _policy_for, main, run_materialize, sample_items
from earthx.gateway import Policy, UpstreamError
from earthx.gateway.client import Gateway
from tests.catalog.entries import COP_DEM_GLO_30, SENTINEL_2_L2A
from tests.earthx.adapters.test_fsdi_stac import ENTRY as FSDI_ENTRY
from tests.earthx.adapters.test_fsdi_stac import ETAG as FSDI_ETAG
from tests.earthx.adapters.test_fsdi_stac import HOST as FSDI_HOST
from tests.earthx.adapters.test_fsdi_stac import Source as FsdiSource
from tests.earthx.adapters.test_fsdi_stac import item as fsdi_item

pytestmark = pytest.mark.anyio

HOST = "bucket.example.invalid"

MATERIALIZED = replace(
    SENTINEL_2_L2A,
    dataset_id="earthx-test-materialize-command",
    source=replace(
        SENTINEL_2_L2A.source,
        adapter=AdapterKind.COP_DEM_BUCKET,
        endpoint=f"https://{HOST}",
        asset_hosts=(HOST,),
        item_holding=ItemHolding.MATERIALIZED,
        source_collection_id="earthx-test-materialize-command",
    ),
    coverage=replace(SENTINEL_2_L2A.coverage, provider=CoverageProvider.LOCAL_SQL),
    search_filters=(),
    search_capabilities=SearchCapabilities(evaluate=False, aoi_coverage=False),
    # The DEM adapter stamps every item with the entry's own acquisition period
    # (adr/0011 F3), so this entry needs a closed one, as the real DEM entry has.
    temporal_extent=COP_DEM_GLO_30.temporal_extent,
)

PYRAMID = replace(
    MATERIALIZED,
    dataset_id="earthx-test-materialize-pyramid",
    source=replace(MATERIALIZED.source, source_collection_id="earthx-test-materialize-pyramid"),
    viewer=replace(
        MATERIALIZED.viewer, overview=OverviewMode.PYRAMID, overview_resampling=OverviewResampling.AVERAGE, min_zoom=7
    ),
)

TILE_A = "Copernicus_DSM_COG_10_N46_00_E010_00_DEM"
TILE_B = "Copernicus_DSM_COG_10_S34_00_W058_00_DEM"


def _public(host: str, port: int) -> tuple[str, ...]:
    return ("93.184.216.34",)


def _bucket_gateway(*, tile_names: list[str], etag: str, blacklist: list[str] | None = None) -> Gateway:
    """Answers the three requests `materialize_items` makes for `MATERIALIZED`."""
    body = ("\r\n".join(tile_names) + "\r\n" if tile_names else "").encode()
    blacklist_body = "\n".join(blacklist or []).encode()

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("/tileList.txt"):
            if request.headers.get("if-none-match") == etag:
                return httpx.Response(304)
            return httpx.Response(200, content=body, headers={"etag": etag})
        if path.endswith("/blacklist.txt"):
            return httpx.Response(200, content=blacklist_body)
        prefixes = "".join(f"<CommonPrefixes><Prefix>{name}/</Prefix></CommonPrefixes>" for name in tile_names)
        xml = (
            '<?xml version="1.0"?><ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/">'
            f"{prefixes}</ListBucketResult>"
        ).encode()
        return httpx.Response(200, content=xml)

    async def sleep(seconds: float) -> None:
        return None

    policy = Policy(allowed_hosts=frozenset({HOST}))
    return Gateway(policy, transport=httpx.MockTransport(handler), resolve=_public, sleep=sleep)


def _item_count(conn: psycopg.Connection, collection_id: str) -> int:
    with conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM pgstac.items WHERE collection = %s", (collection_id,))
        return cur.fetchone()[0]


async def _run(conn: psycopg.Connection, *, tile_names: list[str], etag: str, force: bool = False, config=MATERIALIZED):
    """`run_materialize` against `MATERIALIZED` (or ``config``) and a bucket answering `tile_names`."""
    gateway = _bucket_gateway(tile_names=tile_names, etag=etag)
    return await run_materialize(conn, config, gateway=gateway, force=force)


def _requests(conn: psycopg.Connection, dataset_id: str) -> list[tuple[str, str]]:
    """``(source_version, version)`` of the overview requests of a dataset, oldest first."""
    return conn.execute(
        "SELECT source_version, version FROM public.earthx_overview_request WHERE dataset_id = %s ORDER BY requested_at",
        (dataset_id,),
    ).fetchall()


class TestRunMaterializeLoadsAndIsIdempotent:
    async def test_a_fresh_run_writes_every_item(self, conn: psycopg.Connection) -> None:
        load_collection(conn, MATERIALIZED)
        result = await _run(conn, tile_names=[TILE_A, TILE_B], etag='"v1"')

        assert result.outcome.status == "loaded"
        assert result.items_written == 2
        assert result.items_deleted == 0
        assert _item_count(conn, MATERIALIZED.dataset_id) == 2
        assert last_source_version(conn, MATERIALIZED.dataset_id) == '"v1"'

    async def test_a_second_run_with_the_same_version_changes_nothing(self, conn: psycopg.Connection) -> None:
        load_collection(conn, MATERIALIZED)
        first = await _run(conn, tile_names=[TILE_A], etag='"v1"')
        assert first.outcome.status == "loaded"

        second = await _run(conn, tile_names=[TILE_A], etag='"v1"')

        assert second.outcome.status == "unchanged"
        assert second.items_written == 0
        assert second.items_deleted == 0
        assert _item_count(conn, MATERIALIZED.dataset_id) == 1

    async def test_running_a_loaded_batch_twice_leaves_the_same_rows(self, conn: psycopg.Connection) -> None:
        """`upsert` (M3-11a): a repeated *load* (not just an unchanged skip) is
        idempotent too — a version bump that lists the same tiles again."""
        load_collection(conn, MATERIALIZED)
        await _run(conn, tile_names=[TILE_A, TILE_B], etag='"v1"')
        result = await _run(conn, tile_names=[TILE_A, TILE_B], etag='"v2"')

        assert result.outcome.status == "loaded"
        assert result.items_written == 2
        assert _item_count(conn, MATERIALIZED.dataset_id) == 2


class TestOverviewRequest:
    """A run that loads a new source version of a pyramid dataset asks for its pyramid (M5-30b part 8b, F1)."""

    async def test_a_loaded_run_of_a_pyramid_dataset_asks_for_the_pyramid_of_its_version(
        self, conn: psycopg.Connection
    ) -> None:
        load_collection(conn, PYRAMID)
        await _run(conn, tile_names=[TILE_A], etag='"v1"', config=PYRAMID)

        [(source_version, version)] = _requests(conn, PYRAMID.dataset_id)
        assert source_version == '"v1"'
        assert conn.execute("SELECT public.earthx_overview_version(%s)", (source_version,)).fetchone() == (version,)

    async def test_a_new_version_adds_a_request_and_an_unchanged_run_adds_none(self, conn: psycopg.Connection) -> None:
        load_collection(conn, PYRAMID)
        await _run(conn, tile_names=[TILE_A], etag='"v1"', config=PYRAMID)
        unchanged = await _run(conn, tile_names=[TILE_A], etag='"v1"', config=PYRAMID)
        assert unchanged.outcome.status == "unchanged"
        assert [r[0] for r in _requests(conn, PYRAMID.dataset_id)] == ['"v1"']

        await _run(conn, tile_names=[TILE_A], etag='"v2"', config=PYRAMID)
        assert [r[0] for r in _requests(conn, PYRAMID.dataset_id)] == ['"v1"', '"v2"']

    async def test_a_forced_run_of_the_same_version_asks_once(self, conn: psycopg.Connection) -> None:
        load_collection(conn, PYRAMID)
        await _run(conn, tile_names=[TILE_A], etag='"v1"', config=PYRAMID)
        await _run(conn, tile_names=[TILE_A], etag='"v1"', config=PYRAMID, force=True)
        assert [r[0] for r in _requests(conn, PYRAMID.dataset_id)] == ['"v1"']

    async def test_a_dataset_without_a_pyramid_asks_for_none(self, conn: psycopg.Connection) -> None:
        load_collection(conn, MATERIALIZED)
        result = await _run(conn, tile_names=[TILE_A], etag='"v1"')
        assert result.outcome.status == "loaded"
        assert _requests(conn, MATERIALIZED.dataset_id) == []

    async def test_a_failed_run_asks_for_nothing(self, conn: psycopg.Connection) -> None:
        load_collection(conn, PYRAMID)

        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(500)

        async def sleep(seconds: float) -> None:
            return None

        gateway = Gateway(
            Policy(allowed_hosts=frozenset({HOST})), transport=httpx.MockTransport(handler), resolve=_public, sleep=sleep
        )
        with pytest.raises(UpstreamError):
            await run_materialize(conn, PYRAMID, gateway=gateway, force=False)
        assert _requests(conn, PYRAMID.dataset_id) == []


def _ready(conn: psycopg.Connection, dataset_id: str, source_version: str) -> str:
    """A ready pyramid of ``source_version``, built long ago and never confirmed; its version."""
    row = conn.execute(
        """
        INSERT INTO public.earthx_overview (dataset_id, version, status, checked_at)
        VALUES (%s, public.earthx_overview_version(%s), 'ready', now() - interval '20 days') RETURNING version
        """,
        (dataset_id, source_version),
    ).fetchone()
    return row[0]


def _confirmed(conn: psycopg.Connection, dataset_id: str, version: str) -> object:
    return conn.execute(
        "SELECT confirmed_at FROM public.earthx_overview WHERE dataset_id = %s AND version = %s", (dataset_id, version)
    ).fetchone()[0]


class TestConfirmation:
    """An unchanged run says the source still has the version the pyramid was built from (M5-30b part 8b-3, adr/0032 §5.3)."""

    async def test_an_unchanged_run_confirms_the_pyramid_of_that_version(self, conn: psycopg.Connection) -> None:
        load_collection(conn, PYRAMID)
        await _run(conn, tile_names=[TILE_A], etag='"v1"', config=PYRAMID)
        version = _ready(conn, PYRAMID.dataset_id, '"v1"')
        assert _confirmed(conn, PYRAMID.dataset_id, version) is None

        unchanged = await _run(conn, tile_names=[TILE_A], etag='"v1"', config=PYRAMID)

        assert unchanged.outcome.status == "unchanged"
        assert _confirmed(conn, PYRAMID.dataset_id, version) is not None

    async def test_a_run_that_loads_a_new_version_confirms_nothing_and_leaves_the_old_pyramid_as_it_is(
        self, conn: psycopg.Connection
    ) -> None:
        load_collection(conn, PYRAMID)
        await _run(conn, tile_names=[TILE_A], etag='"v1"', config=PYRAMID)
        version = _ready(conn, PYRAMID.dataset_id, '"v1"')
        await _run(conn, tile_names=[TILE_A], etag='"v2"', config=PYRAMID)
        assert _confirmed(conn, PYRAMID.dataset_id, version) is None

    async def test_a_forced_reload_is_no_confirmation(self, conn: psycopg.Connection) -> None:
        """Only an unchanged run confirms (Otto, 13.11.2026); a forced one is a load."""
        load_collection(conn, PYRAMID)
        await _run(conn, tile_names=[TILE_A], etag='"v1"', config=PYRAMID)
        version = _ready(conn, PYRAMID.dataset_id, '"v1"')
        await _run(conn, tile_names=[TILE_A], etag='"v1"', config=PYRAMID, force=True)
        assert _confirmed(conn, PYRAMID.dataset_id, version) is None

    async def test_a_source_that_cannot_be_reached_confirms_nothing(self, conn: psycopg.Connection) -> None:
        load_collection(conn, PYRAMID)
        await _run(conn, tile_names=[TILE_A], etag='"v1"', config=PYRAMID)
        version = _ready(conn, PYRAMID.dataset_id, '"v1"')

        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(503)

        async def sleep(seconds: float) -> None:
            return None

        gateway = Gateway(
            Policy(allowed_hosts=frozenset({HOST})), transport=httpx.MockTransport(handler), resolve=_public, sleep=sleep
        )
        with pytest.raises(UpstreamError):
            await run_materialize(conn, PYRAMID, gateway=gateway, force=False)
        assert _confirmed(conn, PYRAMID.dataset_id, version) is None

    async def test_an_unchanged_run_without_a_ready_pyramid_is_no_error_and_writes_nothing(
        self, conn: psycopg.Connection
    ) -> None:
        load_collection(conn, PYRAMID)
        await _run(conn, tile_names=[TILE_A], etag='"v1"', config=PYRAMID)
        building = conn.execute(
            """
            INSERT INTO public.earthx_overview (dataset_id, version, status, lease_until)
            VALUES (%s, public.earthx_overview_version('"v1"'), 'building', now() + interval '1 minute') RETURNING version
            """,
            (PYRAMID.dataset_id,),
        ).fetchone()[0]
        unchanged = await _run(conn, tile_names=[TILE_A], etag='"v1"', config=PYRAMID)
        assert unchanged.outcome.status == "unchanged"
        assert _confirmed(conn, PYRAMID.dataset_id, building) is None

    async def test_a_dataset_without_a_pyramid_confirms_nothing_even_if_a_row_of_that_name_exists(
        self, conn: psycopg.Connection
    ) -> None:
        load_collection(conn, MATERIALIZED)
        await _run(conn, tile_names=[TILE_A], etag='"v1"')
        version = _ready(conn, MATERIALIZED.dataset_id, '"v1"')
        await _run(conn, tile_names=[TILE_A], etag='"v1"')
        assert _confirmed(conn, MATERIALIZED.dataset_id, version) is None

    async def test_the_pyramid_of_another_dataset_with_the_same_version_is_not_confirmed(
        self, conn: psycopg.Connection
    ) -> None:
        load_collection(conn, PYRAMID)
        await _run(conn, tile_names=[TILE_A], etag='"v1"', config=PYRAMID)
        other = _ready(conn, "some-other-dataset", '"v1"')
        await _run(conn, tile_names=[TILE_A], etag='"v1"', config=PYRAMID)
        assert _confirmed(conn, "some-other-dataset", other) is None


def _failed(conn: psycopg.Connection, dataset_id: str, source_version: str, kind: str = "expired", attempts: int = 1) -> None:
    conn.execute(
        """
        INSERT INTO public.earthx_overview (dataset_id, version, status, failure_kind, attempts)
        VALUES (%s, public.earthx_overview_version(%s), 'failed', %s, %s)
        """,
        (dataset_id, source_version, kind, attempts),
    )


def _rows(conn: psycopg.Connection, dataset_id: str) -> list[tuple[str, str]]:
    return conn.execute(
        "SELECT status, failure_kind FROM public.earthx_overview WHERE dataset_id = %s", (dataset_id,)
    ).fetchall()


class TestRebuildAfterASuccessfulRun:
    """"The next successful run builds anew" (adr/0032 §5): a run that sees a failed or expired version makes it buildable."""

    @pytest.mark.parametrize("force", [False, True])
    async def test_an_expired_pyramid_is_made_buildable_again_by_an_unchanged_or_a_forced_run(
        self, conn: psycopg.Connection, force: bool
    ) -> None:
        load_collection(conn, PYRAMID)
        await _run(conn, tile_names=[TILE_A], etag='"v1"', config=PYRAMID)
        _failed(conn, PYRAMID.dataset_id, '"v1"', "expired")

        result = await _run(conn, tile_names=[TILE_A], etag='"v1"', config=PYRAMID, force=force)

        assert result.outcome.status == ("loaded" if force else "unchanged")
        assert _rows(conn, PYRAMID.dataset_id) == [], "no row: the worker's claim takes the request"
        assert [r[0] for r in _requests(conn, PYRAMID.dataset_id)] == ['"v1"']

    async def test_a_failure_that_is_not_retried_is_made_buildable_too_and_a_waiting_retry_is_not(
        self, conn: psycopg.Connection
    ) -> None:
        load_collection(conn, PYRAMID)
        await _run(conn, tile_names=[TILE_A], etag='"v1"', config=PYRAMID)
        _failed(conn, PYRAMID.dataset_id, '"v1"', "source_4xx")
        await _run(conn, tile_names=[TILE_A], etag='"v1"', config=PYRAMID)
        assert _rows(conn, PYRAMID.dataset_id) == []
        _failed(conn, PYRAMID.dataset_id, '"v1"', "source_timeout", 1)
        await _run(conn, tile_names=[TILE_A], etag='"v1"', config=PYRAMID)
        assert _rows(conn, PYRAMID.dataset_id) == [("failed", "source_timeout")]

    async def test_an_unchanged_run_after_an_unknown_failure_says_it_asked_for_a_rebuild(
        self, conn: psycopg.Connection
    ) -> None:
        """Otto's run of 15.11.2026: a pyramid that failed with ``unknown`` and an unchanged source."""
        load_collection(conn, PYRAMID)
        first = await _run(conn, tile_names=[TILE_A], etag='"v1"', config=PYRAMID)
        assert first.pyramid == "requested"
        _failed(conn, PYRAMID.dataset_id, '"v1"', "unknown")

        result = await _run(conn, tile_names=[TILE_A], etag='"v1"', config=PYRAMID)

        assert (result.outcome.status, result.pyramid) == ("unchanged", "rebuild requested")
        assert _rows(conn, PYRAMID.dataset_id) == []
        assert [r[0] for r in _requests(conn, PYRAMID.dataset_id)] == ['"v1"']

    async def test_the_run_says_what_it_did_to_the_pyramid_and_nothing_for_a_dataset_without_one(
        self, conn: psycopg.Connection
    ) -> None:
        load_collection(conn, PYRAMID)
        await _run(conn, tile_names=[TILE_A], etag='"v1"', config=PYRAMID)
        assert (await _run(conn, tile_names=[TILE_A], etag='"v1"', config=PYRAMID)).pyramid == "left as it is"
        _ready(conn, PYRAMID.dataset_id, '"v1"')
        assert (await _run(conn, tile_names=[TILE_A], etag='"v1"', config=PYRAMID)).pyramid == "confirmed"

        load_collection(conn, MATERIALIZED)
        assert (await _run(conn, tile_names=[TILE_A], etag='"v1"')).pyramid is None
        assert (await _run(conn, tile_names=[TILE_A], etag='"v1"')).pyramid is None

    async def test_a_run_that_cannot_reach_the_source_rebuilds_nothing(self, conn: psycopg.Connection) -> None:
        load_collection(conn, PYRAMID)
        await _run(conn, tile_names=[TILE_A], etag='"v1"', config=PYRAMID)
        _failed(conn, PYRAMID.dataset_id, '"v1"', "expired")

        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(503)

        async def sleep(seconds: float) -> None:
            return None

        gateway = Gateway(
            Policy(allowed_hosts=frozenset({HOST})), transport=httpx.MockTransport(handler), resolve=_public, sleep=sleep
        )
        with pytest.raises(UpstreamError):
            await run_materialize(conn, PYRAMID, gateway=gateway, force=False)
        assert _rows(conn, PYRAMID.dataset_id) == [("failed", "expired")]

    async def test_a_new_version_leaves_the_failure_of_the_old_one_and_a_dataset_without_a_pyramid_is_untouched(
        self, conn: psycopg.Connection
    ) -> None:
        load_collection(conn, PYRAMID)
        await _run(conn, tile_names=[TILE_A], etag='"v1"', config=PYRAMID)
        _failed(conn, PYRAMID.dataset_id, '"v1"', "expired")
        await _run(conn, tile_names=[TILE_A], etag='"v2"', config=PYRAMID)
        assert _rows(conn, PYRAMID.dataset_id) == [("failed", "expired")], "the failure belongs to the old version"
        load_collection(conn, MATERIALIZED)
        await _run(conn, tile_names=[TILE_A], etag='"v1"')
        _failed(conn, MATERIALIZED.dataset_id, '"v1"', "expired")
        await _run(conn, tile_names=[TILE_A], etag='"v1"')
        assert _rows(conn, MATERIALIZED.dataset_id) == [("failed", "expired")]


class TestForce:
    async def test_force_reloads_even_though_the_version_is_unchanged(self, conn: psycopg.Connection) -> None:
        load_collection(conn, MATERIALIZED)
        await _run(conn, tile_names=[TILE_A], etag='"v1"')

        result = await _run(conn, tile_names=[TILE_A], etag='"v1"', force=True)

        assert result.outcome.status == "loaded"
        assert result.items_written == 1


class TestDeletesStaleItems:
    async def test_a_tile_no_longer_listed_is_removed(self, conn: psycopg.Connection) -> None:
        load_collection(conn, MATERIALIZED)
        await _run(conn, tile_names=[TILE_A, TILE_B], etag='"v1"')
        assert _item_count(conn, MATERIALIZED.dataset_id) == 2

        result = await _run(conn, tile_names=[TILE_A], etag='"v2"')

        assert result.items_written == 1
        assert result.items_deleted == 1
        assert _item_count(conn, MATERIALIZED.dataset_id) == 1
        with conn.cursor() as cur:
            cur.execute("SELECT pgstac.get_item(%s, %s)", (TILE_B, MATERIALIZED.dataset_id))
            assert cur.fetchone()[0] is None


class TestAbortLeavesTheDatabaseUnchanged:
    async def test_a_source_error_writes_nothing_and_records_no_run(self, conn: psycopg.Connection) -> None:
        load_collection(conn, MATERIALIZED)

        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/tileList.txt"):
                return httpx.Response(500)
            raise AssertionError("should not be reached after tileList.txt fails")

        async def sleep(seconds: float) -> None:
            return None

        gateway = Gateway(
            Policy(allowed_hosts=frozenset({HOST})),
            transport=httpx.MockTransport(handler),
            resolve=_public,
            sleep=sleep,
        )

        with pytest.raises(UpstreamError):
            await run_materialize(conn, MATERIALIZED, gateway=gateway, force=False)

        assert _item_count(conn, MATERIALIZED.dataset_id) == 0
        assert last_source_version(conn, MATERIALIZED.dataset_id) is None


class TestAStacApiSource:
    """M5-08b: the run over the pages of a STAC API, with one state per tile, in the same one transaction."""

    async def test_the_latest_states_are_written_and_the_next_run_is_unchanged(self, conn: psycopg.Connection) -> None:
        load_collection(conn, FSDI_ENTRY)
        pages = [[fsdi_item(2019), fsdi_item(2025)], [fsdi_item(2019, "2601-1200"), fsdi_item(2024, "2601-1200")]]
        async with FsdiSource(pages).gateway() as gateway:
            result = await run_materialize(conn, FSDI_ENTRY, gateway=gateway, force=False)

        assert (result.items_written, result.outcome.withheld) == (2, 2)
        with conn.cursor() as cur:
            cur.execute(
                "SELECT content->'properties'->>'earthx:state', count(*) FROM pgstac.items WHERE collection = %s GROUP BY 1",
                (FSDI_ENTRY.dataset_id,),
            )
            assert cur.fetchall() == [("latest", 2)]
        assert last_source_version(conn, FSDI_ENTRY.dataset_id).startswith(FSDI_ETAG)

        source = FsdiSource(pages)
        async with source.gateway() as gateway:
            again = await run_materialize(conn, FSDI_ENTRY, gateway=gateway, force=False)
        assert again.outcome.status == "unchanged" and len(source.seen) == 1

    async def test_too_many_items_off_the_entry_write_nothing(self, conn: psycopg.Connection) -> None:
        load_collection(conn, FSDI_ENTRY)
        pages = [[fsdi_item(2019), fsdi_item(2025, collection="ch.example.other")]]
        async with FsdiSource(pages).gateway() as gateway:
            with pytest.raises(UpstreamShapeError, match="1 of 2 items"):
                await run_materialize(conn, FSDI_ENTRY, gateway=gateway, force=False)

        assert _item_count(conn, FSDI_ENTRY.dataset_id) == 0
        assert last_source_version(conn, FSDI_ENTRY.dataset_id) is None


class TestCommandLimits:
    """M5-08 plan §4.2 and M5-36: the caps and spacing per host come from the registry's hosts.yaml."""

    def test_the_fsdi_gets_the_three_seconds_of_the_harvest_and_six_connections_from_the_registry(self) -> None:
        # QS-4 F21 = 3: materialize is a way of the harvest; the line's 0.25 s (M6-26 F9) is the worker's.
        policy = _policy_for(registry().get("swissalti3d"), registry().host_limits)
        assert policy.interval_for("data.geo.admin.ch") == 3.0
        assert policy.connections_for("data.geo.admin.ch") == 6

    def test_a_bucket_keeps_the_floor_of_the_harvest(self) -> None:
        # QS-4 F21 = 3: a line without spacing gets the floor of one second; a run lists a few dozen pages.
        policy = _policy_for(COP_DEM_GLO_30, registry().host_limits)
        assert policy.interval_for("copernicus-dem-30m.s3.amazonaws.com") == 1.0
        assert policy.connections_for("copernicus-dem-30m.s3.amazonaws.com") == 32

    def test_only_the_hosts_of_the_run_are_taken(self) -> None:
        limits = {FSDI_HOST: HostLimit(2, 3.0, "synthetic"), "other.example.invalid": HostLimit(1, 9.0, "synthetic")}
        policy = _policy_for(FSDI_ENTRY, limits)
        assert (policy.interval_for(FSDI_HOST), policy.connections_for(FSDI_HOST)) == (3.0, 2)
        assert "other.example.invalid" not in policy.host_intervals


class TestRefusesAFederatedDataset:
    async def test_nothing_is_asked_of_the_source_or_written(self, conn: psycopg.Connection) -> None:
        load_collection(conn, SENTINEL_2_L2A)
        gateway = _bucket_gateway(tile_names=[TILE_A], etag='"v1"')
        with pytest.raises(NotMaterialized):
            await run_materialize(conn, SENTINEL_2_L2A, gateway=gateway, force=False)


class TestSample:
    """The sample of the onboarding check (V5): items into the throwaway database, and nothing that vouches for a run."""

    async def test_a_sample_writes_its_items_and_no_run_deletes_nothing_and_asks_for_no_pyramid(
        self, conn: psycopg.Connection
    ) -> None:
        load_collection(conn, PYRAMID)
        await _run(conn, tile_names=[TILE_B], etag='"v1"', config=PYRAMID)
        requests = _requests(conn, PYRAMID.dataset_id)
        gateway = _bucket_gateway(tile_names=[TILE_A, TILE_B], etag='"v2"')

        written = await sample_items(conn, PYRAMID, gateway=gateway, limit=1)

        assert [item["id"] for item in written] == [TILE_A]
        assert _item_count(conn, PYRAMID.dataset_id) == 2
        assert last_source_version(conn, PYRAMID.dataset_id) == '"v1"'
        assert _requests(conn, PYRAMID.dataset_id) == requests

    async def test_a_federated_entry_is_refused_before_any_request(self, conn: psycopg.Connection) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            raise AssertionError("no request for a federated entry")

        gateway = Gateway(Policy(allowed_hosts=frozenset({HOST})), transport=httpx.MockTransport(handler), resolve=_public)
        with pytest.raises(UnsupportedSource):
            await sample_items(conn, SENTINEL_2_L2A, gateway=gateway, limit=1)


class TestDeleteItemsExceptRefusesAFederatedEntry:
    def test_it_matches_upsert_items_own_guard(self, conn: psycopg.Connection) -> None:
        from earthx.catalog.pgstac import PgstacError

        load_collection(conn, SENTINEL_2_L2A)
        with pytest.raises(PgstacError, match="federated"):
            delete_items_except(conn, SENTINEL_2_L2A, [])


class TestRunLog:
    def test_last_source_version_is_none_before_any_run(self, conn: psycopg.Connection) -> None:
        assert last_source_version(conn, "no-run-has-ever-happened-for-this-id") is None

    def test_the_most_recent_run_wins(self, conn: psycopg.Connection) -> None:
        from datetime import datetime, timedelta, timezone

        now = datetime.now(timezone.utc)
        earlier = MaterializeRunRecord(
            dataset_id=MATERIALIZED.dataset_id,
            started_at=now - timedelta(hours=1),
            finished_at=now - timedelta(hours=1),
            status="loaded",
            source_version='"older"',
            items_written=1,
            items_deleted=0,
            listed=1,
            missing=0,
            withheld=0,
        )
        later = replace(earlier, started_at=now, finished_at=now, source_version='"newer"')
        record_materialize_run(conn, earlier)
        record_materialize_run(conn, later)
        assert last_source_version(conn, MATERIALIZED.dataset_id) == '"newer"'


class TestTheLengthOfTheLastRun:
    """The estimate a progress line names: ``listed`` of the last run that loaded items."""

    def test_none_before_any_run(self, conn: psycopg.Connection) -> None:
        assert last_loaded_count(conn, "no-run-has-ever-happened-for-this-id") is None

    async def test_the_count_of_the_last_loaded_run_and_an_unchanged_run_does_not_reset_it(
        self, conn: psycopg.Connection
    ) -> None:
        load_collection(conn, MATERIALIZED)
        await _run(conn, tile_names=[TILE_A, TILE_B], etag='"v1"')
        await _run(conn, tile_names=[TILE_A, TILE_B], etag='"v1"')  # unchanged: lists nothing
        assert last_loaded_count(conn, MATERIALIZED.dataset_id) == 2

    async def test_a_forced_run_with_fewer_tiles_is_the_new_estimate(self, conn: psycopg.Connection) -> None:
        load_collection(conn, MATERIALIZED)
        await _run(conn, tile_names=[TILE_A, TILE_B], etag='"v1"')
        await _run(conn, tile_names=[TILE_A], etag='"v2"')
        assert last_loaded_count(conn, MATERIALIZED.dataset_id) == 1

    async def test_the_run_hands_it_to_the_adapter(self, conn: psycopg.Connection, monkeypatch: pytest.MonkeyPatch) -> None:
        load_collection(conn, MATERIALIZED)
        await _run(conn, tile_names=[TILE_A, TILE_B], etag='"v1"')
        seen: list[int | None] = []
        original = materialize_module.materialize_items

        async def spy(*args: Any, **kwargs: Any) -> Any:
            seen.append(kwargs["expected_items"])
            return await original(*args, **kwargs)

        monkeypatch.setattr(materialize_module, "materialize_items", spy)
        await _run(conn, tile_names=[TILE_A, TILE_B], etag='"v2"')
        assert seen == [2]


# --------------------------------------------------------------------------------
# The real cop-dem-glo-30 entry, found over the STAC API (plan §5).
# --------------------------------------------------------------------------------


def _dem_item(name: str, bbox: list[float]) -> dict[str, Any]:
    west, south, east, north = bbox
    ring = [[west, south], [east, south], [east, north], [west, north], [west, south]]
    return {
        "id": name,
        "type": "Feature",
        "stac_version": "1.0.0",
        "collection": COP_DEM_GLO_30.dataset_id,
        "bbox": bbox,
        "geometry": {"type": "Polygon", "coordinates": [ring]},
        "properties": {
            "datetime": None,
            "start_datetime": "2010-12-01T00:00:00Z",
            "end_datetime": "2015-01-31T23:59:59Z",
            "gsd": 30.0,
            "proj:code": "EPSG:4326",
        },
        "assets": {"data": {"href": f"{COP_DEM_GLO_30.source.endpoint}/{name}/{name}.tif"}},
        "links": [],
    }


@pytest.fixture
def dem_loaded(require_postgres_env: None):
    with psycopg.connect(autocommit=True) as conn:
        load_collection(conn, COP_DEM_GLO_30)
        upsert_items(
            conn,
            COP_DEM_GLO_30,
            [_dem_item(TILE_A, [10.0, 46.0, 11.0, 47.0]), _dem_item(TILE_B, [-58.0, -34.0, -57.0, -33.0])],
        )
    yield
    with psycopg.connect(autocommit=True) as conn:
        use_pgstac_search_path(conn)
        conn.execute("SELECT pgstac.delete_collection(%s)", (COP_DEM_GLO_30.dataset_id,))


@asynccontextmanager
async def _client() -> AsyncIterator[httpx.AsyncClient]:
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            yield client


class TestSearchOverACopDemShapedCollection:
    async def test_a_bbox_over_one_tile_finds_only_that_tile(self, dem_loaded: None) -> None:
        async with _client() as client:
            response = await client.get(
                "/stac/search",
                params={"collections": COP_DEM_GLO_30.dataset_id, "bbox": "10,46,11,47"},
            )
        assert response.status_code == 200, response.text
        ids = [feature["id"] for feature in response.json()["features"]]
        assert ids == [TILE_A]

    async def test_the_item_is_reachable_by_id(self, dem_loaded: None) -> None:
        async with _client() as client:
            response = await client.get(f"/stac/collections/{COP_DEM_GLO_30.dataset_id}/items/{TILE_B}")
        assert response.status_code == 200, response.text
        assert response.json()["id"] == TILE_B


def test_a_bad_user_agent_stops_the_command_without_its_value(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """M5-18 §3.1: checked before the registry, the database or a source is touched."""
    monkeypatch.setenv("EARTHX_USER_AGENT", "EarthX/0.1 (person@example.org)")
    assert main(["cop-dem-glo-30"]) == 1
    err = capsys.readouterr().err
    assert "EARTHX_USER_AGENT" in err
    assert "person@example.org" not in err
