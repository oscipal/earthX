"""T-C: the health check of every full entry, its results in Postgres and on the API (M5-24 plan §3.2, §3.3, §3.9).

The check runs against the synthetic sources of the offline live smoke (``tests/test_registry_smoke_offline.py``): a
gateway over a ``MockTransport``, nothing goes out. The API tests commit their rows, since the app reads through a pool
of its own, and delete them again.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import httpx
import psycopg
import pytest

from earthx.api.main import app
from earthx.catalog.health_checks import WITHHELD, HealthResult, record_results
from earthx.catalog.schema import apply_migrations
from earthx.discovery import health
from earthx.gateway import Gateway
from tests.catalog.entries import REGISTRY
from tests.integration.conftest import Catalogue
from tests.test_registry_smoke_offline import SECRET_SCENE, SECRET_TILE, registry_double

pytestmark = pytest.mark.anyio

NOW = datetime(2026, 11, 28, 6, 15, tzinfo=UTC)


def _row(conn: psycopg.Connection, dataset_id: str) -> dict | None:
    with conn.cursor(row_factory=psycopg.rows.dict_row) as cur:
        cur.execute("SELECT * FROM public.earthx_health_check WHERE dataset_id = %s", (dataset_id,))
        return cur.fetchone()


@pytest.fixture
def db(conn: psycopg.Connection) -> psycopg.Connection:
    apply_migrations(conn)
    conn.execute("DELETE FROM public.earthx_health_check")
    return conn


def _gateway(handler) -> Gateway:
    async def no_sleep(seconds: float) -> None:
        return None

    return Gateway(
        health.policy_for(REGISTRY),
        transport=httpx.MockTransport(handler),
        resolve=lambda host, port: ("93.184.216.34",),
        sleep=no_sleep,
    )


# --- what is stored ----------------------------------------------------------------------------------------------------


def test_a_pass_is_stored_with_its_time_as_the_last_pass(db):
    assert record_results(db, [HealthResult("cop-dem-glo-30", True)], NOW) == 1
    row = _row(db, "cop-dem-glo-30")
    assert (row["outcome"], row["reason"], row["checked_at"], row["last_passed_at"]) == ("passed", None, NOW, NOW)


def test_a_failure_keeps_the_last_pass_and_a_later_pass_moves_it(db):
    record_results(db, [HealthResult("cop-dem-glo-30", True)], NOW)
    later = NOW + timedelta(days=1)
    record_results(db, [HealthResult("cop-dem-glo-30", False, "range: answered 200, not 206")], later)
    row = _row(db, "cop-dem-glo-30")
    assert (row["outcome"], row["reason"], row["checked_at"], row["last_passed_at"]) == (
        "failed",
        "range: answered 200, not 206",
        later,
        NOW,
    )
    record_results(db, [HealthResult("cop-dem-glo-30", True)], later + timedelta(days=1))
    assert _row(db, "cop-dem-glo-30")["last_passed_at"] == later + timedelta(days=1)


def test_a_failure_that_never_passed_has_no_last_pass(db):
    record_results(db, [HealthResult("swissalti3d", False, "catalog: UpstreamError 404")], NOW)
    assert _row(db, "swissalti3d")["last_passed_at"] is None


def test_a_reason_with_an_address_is_withheld_and_a_long_one_is_cut(db):
    record_results(
        db,
        [
            HealthResult("swissalti3d", False, "item: see https://data.example.org/tile.tif"),
            HealthResult("bev-als-dgm", False, "x" * 500),
        ],
        NOW,
    )
    assert _row(db, "swissalti3d")["reason"] == WITHHELD
    assert len(_row(db, "bev-als-dgm")["reason"]) == 200


def test_the_table_refuses_an_address_and_a_pass_with_a_reason(db):
    with pytest.raises(psycopg.errors.CheckViolation), db.transaction():
        db.execute(
            "INSERT INTO public.earthx_health_check VALUES ('a', 'failed', 'see https://x.example/y', now(), NULL)"
        )
    with pytest.raises(psycopg.errors.CheckViolation), db.transaction():
        db.execute("INSERT INTO public.earthx_health_check VALUES ('a', 'passed', 'why', now(), now())")


def test_a_result_must_say_why_exactly_when_it_failed():
    with pytest.raises(ValueError):
        HealthResult("a", True, "why")
    with pytest.raises(ValueError):
        HealthResult("a", False)


def test_nothing_to_store_writes_nothing(db):
    assert record_results(db, [], NOW) == 0


# --- a run -------------------------------------------------------------------------------------------------------------


async def test_a_run_checks_every_full_entry_and_stores_its_result(db):
    async with _gateway(registry_double()) as gateway:
        rows = await health.run_check(db, REGISTRY, gateway=gateway, now=NOW)
    assert {row.result for row in rows} == {"ok"}
    stored = db.execute("SELECT dataset_id, outcome FROM public.earthx_health_check ORDER BY 1").fetchall()
    assert stored == [(config.dataset_id, "passed") for config in sorted(REGISTRY, key=lambda c: c.dataset_id)]


async def test_a_red_entry_is_stored_as_failed_without_an_address_and_the_others_pass(db):
    base = registry_double()

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "HEAD":
            return httpx.Response(403)
        return base(request)

    async with _gateway(handler) as gateway:
        await health.run_check(db, REGISTRY, gateway=gateway, now=NOW)
    failed = db.execute("SELECT dataset_id, reason FROM public.earthx_health_check WHERE outcome = 'failed'").fetchall()
    buckets = {c.dataset_id for c in REGISTRY if c.source.adapter.value.endswith("bucket")}
    assert {dataset_id for dataset_id, _ in failed} == buckets
    assert {reason for _, reason in failed} == {"item: UpstreamError 403"}
    text = " ".join(reason for _, reason in failed)
    assert SECRET_TILE not in text and SECRET_SCENE not in text and "://" not in text


async def test_an_entry_not_due_keeps_its_last_check(db, monkeypatch):
    monkeypatch.setattr(health, "ROTATION_FROM", 1)
    record_results(db, [HealthResult(config.dataset_id, True) for config in REGISTRY], NOW - timedelta(days=1))
    async with _gateway(registry_double()) as gateway:
        rows = await health.run_check(db, REGISTRY, gateway=gateway, now=NOW)
    checked = {row.dataset_id for row in rows if row.result != "skipped"}
    assert 0 < len(checked) < len(REGISTRY)
    times = dict(db.execute("SELECT dataset_id, checked_at FROM public.earthx_health_check").fetchall())
    assert {dataset_id for dataset_id, at in times.items() if at == NOW} == checked


async def test_an_entry_with_an_unknown_adapter_fails_its_row_and_is_stored(db, monkeypatch):
    cop = REGISTRY.get("cop-dem-glo-30")
    monkeypatch.setattr(health, "ENTRY_CHECKS", {})
    async with _gateway(registry_double()) as gateway:
        await health.run_check(db, [replace(cop)], gateway=gateway, now=NOW)
    assert _row(db, "cop-dem-glo-30")["reason"] == "no check knows the adapter cop-dem-bucket"


async def test_an_unexpected_error_of_one_entry_fails_its_row_and_the_others_are_stored(db, monkeypatch):
    async def broken(probe):
        raise KeyError("entry")

    monkeypatch.setattr(
        health, "ENTRY_CHECKS", {**health.ENTRY_CHECKS, REGISTRY.get("bev-als-dgm").source.adapter: broken}
    )
    async with _gateway(registry_double()) as gateway:
        await health.run_check(db, REGISTRY, gateway=gateway, now=NOW)
    assert _row(db, "bev-als-dgm")["reason"] == "unexpected KeyError"
    assert db.execute("SELECT count(*) FROM public.earthx_health_check WHERE outcome = 'passed'").fetchone()[0] == (
        len(REGISTRY) - 1
    )


def test_the_output_names_entry_result_and_times_only():
    row = health.Row("cop-dem-glo-30", "failed", "range: answered 200, not 206", [health.Step("catalog", 200, 12)])
    assert health.describe(row) == "cop-dem-glo-30: failed: range: answered 200, not 206 (catalog 200 12 ms)"
    skipped = health.Row("swissalti3d", "skipped", "not today's share")
    assert health.tally([row, skipped, health.Row("bev-als-dgm")]) == (
        "health: 2 checked, 1 passed, 1 failed, 1 skipped"
    )


def test_the_command_refuses_another_share():
    with pytest.raises(SystemExit):
        health.main(["--share", "everything"])


# --- on the API --------------------------------------------------------------------------------------------------------


@pytest.fixture
def stored(catalogue_state: Catalogue) -> Iterator[None]:
    catalogue_state.ensure()
    with psycopg.connect() as conn:
        record_results(conn, [HealthResult("cop-dem-glo-30", True)], NOW)
        record_results(conn, [HealthResult("swissalti3d", False, "range: answered 200, not 206")], NOW)
        conn.commit()
    try:
        yield
    finally:
        with psycopg.connect() as conn:
            conn.execute("DELETE FROM public.earthx_health_check")
            conn.commit()


@pytest.fixture
async def client(stored: None) -> AsyncIterator[httpx.AsyncClient]:
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as http:
            yield http


async def test_a_collection_carries_its_last_check_under_earthx_health(client):
    found = (await client.get("/stac/collections/cop-dem-glo-30")).json()["earthx:health"]
    assert found == {
        "status": "ok",
        "checked_at": "2026-11-28T06:15:00Z",
        "result": "passed",
        "reason": None,
        "last_passed_at": "2026-11-28T06:15:00Z",
    }


async def test_a_red_check_is_served_with_its_reason_and_the_entry_stays_in_the_catalogue(client):
    found = (await client.get("/stac/collections/swissalti3d")).json()["earthx:health"]
    assert (found["result"], found["reason"], found["last_passed_at"]) == (
        "failed",
        "range: answered 200, not 206",
        None,
    )
    listing = (await client.get("/stac/collections", params={"limit": 50, "entry": "full"})).json()["collections"]
    by_id = {collection["id"]: collection["earthx:health"] for collection in listing}
    assert by_id["swissalti3d"]["result"] == "failed"
    assert by_id["cop-dem-glo-30"]["result"] == "passed"


async def test_an_entry_never_checked_carries_only_its_status(client):
    found = (await client.get("/stac/collections/bev-als-dgm")).json()["earthx:health"]
    assert set(found) == {"status"}


async def test_a_search_with_text_serves_the_check_too(client):
    found = (await client.get("/stac/collections", params={"q": "swissALTI3D"})).json()["collections"]
    assert next(c for c in found if c["id"] == "swissalti3d")["earthx:health"]["result"] == "failed"
