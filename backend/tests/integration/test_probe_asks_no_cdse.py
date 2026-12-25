"""Nothing reaches CDSE by itself (M5-47 PR 2, Auflage Otto 23.12.2026 zur Stack-Probe).

The probe runs api with the catalogue of the image plus the synthetic provider ``probe`` (``deploy/probe/keys/prepare.py``),
so ``cdse`` and ``sentinel-1-grd-cdse`` are in it as they are in ``backend/catalog``. Only a key the user types in the
browser may lead to CDSE. Here api starts with the real registry, every outbound request of the process is recorded, and
the start, the catalogue, a search without collections and the keys of an account without one ask none of the two hosts
of CDSE. That the probe has no tiler and no harvest, that the worker of its overlay keys (M5-48) asks by itself
only for pyramids, which no entry with a key has, and that it has no way out of its network, says
``tests/test_deploy_probe.py``. Real Postgres, no network (adr/0002).
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
import pytest

from earthx.api import main
from earthx.catalog.datasets import registry as dataset_registry
from earthx.gateway import Gateway

pytestmark = pytest.mark.anyio

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "earth_search"
CDSE_HOSTS = frozenset({"stac.dataspace.copernicus.eu", "eodata.dataspace.copernicus.eu"})


def _public(host: str, port: int) -> tuple[str, ...]:
    return ("93.184.216.34",)


def _host(request: httpx.Request) -> str:
    """The name asked for: gateway connects to the address it checked and names the host in ``Host`` (and SNI)."""
    return request.headers.get("host", request.url.host).split(":")[0]


@asynccontextmanager
async def started(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[tuple[httpx.AsyncClient, list[str]]]:
    """api with the registry of the image, a gateway that records every host it is asked for, and every other httpx
    request of the process refused and recorded too."""
    hosts: list[str] = []
    empty = json.loads((FIXTURES / "search_empty.json").read_text(encoding="utf-8"))

    def answer(request: httpx.Request) -> httpx.Response:
        hosts.append(_host(request))
        return httpx.Response(200, json=empty)

    async def refused(self, request: httpx.Request) -> httpx.Response:
        hosts.append(_host(request))
        raise httpx.ConnectError("no network in this test", request=request)

    async def no_wait(seconds: float) -> None:
        return None

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", refused)
    monkeypatch.setattr(
        main, "build_gateway",
        lambda policy, slots: Gateway(policy, slots=slots, transport=httpx.MockTransport(answer), resolve=_public,
                                      sleep=no_wait),
    )
    app = main.build_app(dataset_registry())
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            yield client, hosts


async def test_the_registry_of_the_probe_names_cdse(catalogue_loaded: None) -> None:
    """Without it the test below would prove nothing: the copy of the probe keeps the provider and its entry."""
    registry = dataset_registry()
    assert "cdse" in registry.providers
    assert "sentinel-1-grd-cdse" in {entry.dataset_id for entry in registry}


async def test_nothing_asks_cdse_at_the_start_or_without_a_key(catalogue_loaded: None,
                                                               monkeypatch: pytest.MonkeyPatch) -> None:
    async with started(monkeypatch) as (client, hosts):
        assert hosts == [], "the start asks no host at all"
        assert (await client.get("/health")).status_code == 200
        assert (await client.get("/stac/collections")).status_code == 200
        assert (await client.post("/stac/collections", json={"q": "sentinel-1"})).status_code == 200
        searched = await client.post("/stac/search", json={"bbox": [10.0, 46.0, 11.0, 47.0], "limit": 10})
        assert searched.status_code == 200
        assert hosts, "the search without collections asked the anonymous sources, so the recording works"
        # Accounts are off in this process: `/keys` is a 404 and checks nothing (with an account, `test_user_key_check.py`).
        assert (await client.get("/keys")).status_code == 404
        tile = await client.get("/keyed/collections/sentinel-1-grd-cdse/items/any/tiles/WebMercatorQuad/3/4/2")
        assert tile.status_code in (403, 404) and tile.headers["cache-control"] == "private, no-store"
        assert (await client.get("/collections/sentinel-1-grd-cdse/items/any/tiles/WebMercatorQuad/3/4/2")).status_code
    assert CDSE_HOSTS.isdisjoint(hosts), sorted(set(hosts) & CDSE_HOSTS)


async def test_a_search_that_names_the_entry_does_ask_cdse(catalogue_loaded: None, monkeypatch: pytest.MonkeyPatch) -> None:
    """The counter-check: the recording would see CDSE, and the user asks it only by naming the entry (H20 = 1)."""
    async with started(monkeypatch) as (client, hosts):
        await client.post("/stac/search", json={"collections": ["sentinel-1-grd-cdse"], "limit": 10})
    assert set(hosts) == {"stac.dataspace.copernicus.eu"}
