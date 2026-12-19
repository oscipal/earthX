"""T-C: a harvest run of the STAC Index and the source candidates it leads to, against a real Postgres (M5-21 plan
§3). The index and the catalogues are synthetic (``httpx.MockTransport``); nothing here reaches a real host."""

from __future__ import annotations

import json
import uuid
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from typing import Any

import httpx
import psycopg
import pytest

from earthx.catalog.entry_files import read_yaml
from earthx.catalog.registry import Maturity
from earthx.catalog.sources import SourceConfig, SourceProtocol, StacIndexFilter
from earthx.discovery.harvest import run_harvest
from earthx.discovery.registers import run_registers
from earthx.gateway import Gateway, Policy

pytestmark = pytest.mark.anyio

INDEX_HOST = "index.example.org"
DAY = date(2026, 11, 28)


def _entry(slug: str, **changes: Any) -> dict[str, Any]:
    entry = {
        "id": abs(hash(slug)) % 1000,
        "slug": slug,
        "url": f"https://{slug}.example.org/v1",
        "title": f"Catalogue {slug}",
        "summary": "Synthetic.",
        "access": "public",
        "isApi": True,
    }
    entry.update(changes)
    return entry


ROOT = {
    "type": "Catalog",
    "id": "root",
    "stac_version": "1.0.0",
    "conformsTo": ["https://api.stacspec.org/v1.0.0/core", "https://api.stacspec.org/v1.0.0/item-search"],
    "links": [{"rel": "search", "href": "https://x/search", "method": "POST"}],
}


class World:
    """The index and the roots of the catalogues it lists; counts what is asked."""

    def __init__(self, entries: list[dict[str, Any]]) -> None:
        self.entries = entries
        self.asked: list[str] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        host = request.headers["host"]
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        self.asked.append(f"{host}{request.url.path}")
        if host == INDEX_HOST:
            return httpx.Response(200, content=json.dumps(self.entries), headers={"etag": 'W/"1"'})
        return httpx.Response(200, json=ROOT)

    def gateway(self, policy: Policy) -> Gateway:
        now = [0.0]

        async def sleep(seconds: float) -> None:
            # Time passes only while the gateway waits: the roots on one address take their turns one by one (QS-4).
            now[0] += seconds

        return Gateway(policy, transport=httpx.MockTransport(self.handle), resolve=lambda h, p: ("93.184.216.34",),
                       clock=lambda: now[0], sleep=sleep)

    def opener(self):  # type: ignore[no-untyped-def]
        @asynccontextmanager
        async def open_gateway(policy: Policy) -> AsyncIterator[Gateway]:
            async with self.gateway(policy) as gateway:
                yield gateway

        return open_gateway


@pytest.fixture
def source() -> SourceConfig:
    return SourceConfig(
        source_id=f"t-{uuid.uuid4().hex[:12]}",
        protocol=SourceProtocol.STAC_INDEX,
        endpoint=f"https://{INDEX_HOST}",
        catalog_page=None,
        filter=StacIndexFilter(),
        max_requests_per_run=5,
        max_pages_per_run=None,
        rows_per_page=None,
        full_every_days=1,
        robots_exception=None,
        maturity=Maturity.EXPERIMENTAL,
        enabled=True,
        country=None,
        dedupe_rank=9,
    )


@pytest.fixture
def db(require_postgres_env: None, source: SourceConfig) -> Iterator[psycopg.Connection]:
    connection = psycopg.connect(autocommit=True)
    try:
        yield connection
    finally:
        for table in (
            "earthx_state_transition",
            "earthx_record_state",
            "earthx_raw_record",
            "earthx_harvest_source",
            "earthx_harvest_run",
        ):
            connection.execute(f"DELETE FROM public.{table} WHERE source_id = %s", (source.source_id,))
        connection.close()


async def _harvest(db: psycopg.Connection, source: SourceConfig, world: World):  # type: ignore[no-untyped-def]
    async with world.gateway(Policy(allowed_hosts=frozenset({INDEX_HOST}), obey_robots=True)) as gateway:
        return await run_harvest(db, source, gateway=gateway)


async def _registers(
    db: psycopg.Connection, source: SourceConfig, world: World, out: Path, day: date = DAY, limit: int = 25
):  # type: ignore[no-untyped-def]
    return await run_registers(
        db, {source.source_id: source}, out=out, day=day, limit=limit, hosts={}, open_gateway=world.opener(), known={}
    )


async def test_the_index_becomes_source_candidates(
    db: psycopg.Connection, source: SourceConfig, tmp_path: Path
) -> None:
    world = World([_entry("alpha"), _entry("beta", isApi=False), _entry("gamma", access="private"), {"slug": "x"}])
    result = await _harvest(db, source, world)
    assert (result.status, result.counts.found_new, result.counts.invalid) == ("done", 4, 1)
    run = await _registers(db, source, world, tmp_path)
    folder = tmp_path / source.source_id
    assert sorted(p.stem for p in folder.glob("*.yaml")) == ["alpha", "beta", "gamma"]
    alpha = read_yaml(folder / "alpha.yaml")
    assert alpha["registered_as"] == f"{source.source_id}.alpha" and alpha["decision"] == "pending"
    assert alpha["check"]["result"] == "passed" and alpha["check"]["capabilities"]["item_search"] is True
    assert alpha["check"]["search_methods"] == ["POST"]
    # The index said static, the root has conformance classes.
    assert read_yaml(folder / "beta.yaml")["check"]["result"] == "kind_differs"
    # A private catalogue is never asked.
    assert read_yaml(folder / "gamma.yaml")["check"] is None
    assert "gamma.example.org/v1" not in world.asked
    assert run.due == 2 and run.written["new"] == 3


async def test_a_second_day_asks_nothing_and_keeps_ottos_decision(
    db: psycopg.Connection, source: SourceConfig, tmp_path: Path
) -> None:
    world = World([_entry("alpha")])
    await _harvest(db, source, world)
    await _registers(db, source, world, tmp_path)
    path = tmp_path / source.source_id / "alpha.yaml"
    path.write_text(
        path.read_text(encoding="utf-8").replace("decision: pending", "decision: accepted"), encoding="utf-8"
    )
    asked = len(world.asked)
    run = await _registers(db, source, world, tmp_path, day=date(2026, 12, 1))
    assert len(world.asked) == asked and run.due == 0 and sum(run.written.values()) == 0
    assert read_yaml(path)["decision"] == "accepted"
    # After thirty days the root is due again, and the decision stays.
    await _registers(db, source, world, tmp_path, day=date(2026, 12, 28))
    assert len(world.asked) == asked + 1 and read_yaml(path)["decision"] == "accepted"


async def test_a_catalogue_the_index_drops_keeps_its_file(
    db: psycopg.Connection, source: SourceConfig, tmp_path: Path
) -> None:
    world = World([_entry("alpha"), _entry("beta")])
    await _harvest(db, source, world)
    await _registers(db, source, world, tmp_path)
    world.entries = [_entry("alpha")]
    await _harvest(db, source, world)
    run = await _registers(db, source, world, tmp_path, day=date(2026, 12, 1))
    beta = read_yaml(tmp_path / source.source_id / "beta.yaml")
    assert beta["gone_on"] == "2026-12-01" and run.written["gone"] == 1


async def test_the_budget_holds_across_runs(db: psycopg.Connection, source: SourceConfig, tmp_path: Path) -> None:
    world = World([_entry(name) for name in ("a1", "a2", "a3")])
    await _harvest(db, source, world)
    first = await _registers(db, source, world, tmp_path, limit=2)
    second = await _registers(db, source, world, tmp_path, limit=2)
    assert (first.due, second.due) == (2, 1)
