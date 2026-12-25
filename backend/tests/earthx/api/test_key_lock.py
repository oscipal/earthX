"""An entry read with a user's own key is locked before any read, until tiles with a key come (M5-47 plan §3.4).

Every route of the tiler that names a dataset answers ``403`` with ``X-EarthX-Locked: cdse`` and ``private, no-store``
for ``sentinel-1-grd-cdse``, and asks neither the catalogue nor the store: the item source refuses to be called and the
gateway has no host to answer. A job on it is ``409`` until M5-48. The anonymous Sentinel-1 entry is not locked.
"""

from __future__ import annotations

import re
from typing import Any

import pytest
from fastapi.testclient import TestClient

from earthx.api.key_lock import LOCKED_HEADER, NO_STORE
from earthx.api.tiler import build_app as build_tiler_app
from tests.catalog.entries import REGISTRY
from tests.earthx.api.conftest import Rig
from tests.earthx.api.test_intake import order
from tests.earthx.api.test_keyed_orders import ITEM
from tests.earthx.api.test_processing_route import place

KEYED = "sentinel-1-grd-cdse"
ANONYMOUS = "sentinel-1-grd"
SCENES = ["SYNTH_A", "SYNTH_B"]
POINT = {"type": "Point", "coordinates": [9.05, 47.05]}
POLYGON = {"type": "Polygon", "coordinates": [[[9.0, 47.0], [9.1, 47.0], [9.1, 47.1], [9.0, 47.0]]]}
#: A body each route of the tiler with a body accepts, so the route itself answers and not its validation.
BODIES: dict[str, dict[str, Any]] = {
    "/collections/{dataset}/mosaic": {"items": SCENES, "assets": ["vv"]},
    "/collections/{dataset}/overview/footprints": {"items": SCENES, "assets": ["vv"]},
    "/collections/{dataset}/scene-order": {"items": SCENES, "asset": "vv"},
    "/collections/{dataset}/bands": {"items": SCENES},
    "/collections/{dataset}/pixel": {"point": POINT, "groups": [SCENES], "assets": ["vv"]},
    "/collections/{dataset}/download": {"groups": [SCENES], "assets": ["vv"], "aoi": POLYGON},
    "/collections/{dataset}/statistics": {"inputs": {"recipe": {}}},
}
_FILL = {"item": "SYNTH_A", "selection": "a" * 64, "z": "8", "x": "134", "y": "90", "tileMatrixSetId": "WebMercatorQuad"}


@pytest.fixture(scope="module")
def client() -> TestClient:
    app = build_tiler_app(REGISTRY)

    async def item_source(dataset_id: str, item_id: str) -> dict[str, Any]:
        raise AssertionError("a locked entry must not reach the source")

    app.state.earthx_item_source = item_source
    app.state.earthx_cache_pool = None
    return TestClient(app)


def _routes(client: TestClient) -> list[tuple[str, str]]:
    paths = client.app.openapi()["paths"]
    return sorted((method, path) for path, operations in paths.items() if "{dataset}" in path for method in operations)


def _call(client: TestClient, method: str, path: str, dataset: str) -> Any:
    fill = {**_FILL, "dataset": dataset, "format": "png", "lon": "9.05", "lat": "47.05"}
    url = re.sub(r"\{(\w+)\}", lambda match: fill.get(match[1], "1"), path)
    return client.request(method.upper(), url, params={"asset": "vv"}, json=BODIES.get(path))


def test_every_route_of_the_tiler_that_names_a_dataset_is_covered(client: TestClient) -> None:
    posts = {path for method, path in _routes(client) if method == "post"}
    assert posts == set(BODIES)
    assert len(_routes(client)) > len(BODIES)


@pytest.mark.parametrize("method_path", _routes(TestClient(build_tiler_app(REGISTRY))), ids=lambda mp: f"{mp[0]} {mp[1]}")
def test_each_route_answers_403_with_the_provider_and_no_store(client: TestClient, method_path: tuple[str, str]) -> None:
    response = _call(client, *method_path, KEYED)
    assert response.status_code == 403, response.text
    assert response.headers[LOCKED_HEADER] == "cdse"
    assert response.headers["cache-control"] == NO_STORE
    assert "Copernicus Data Space Ecosystem" in response.json()["detail"]


def test_the_anonymous_entry_of_the_same_scenes_is_not_locked(client: TestClient) -> None:
    with pytest.raises(AssertionError, match="must not reach the source"):
        _call(client, "get", "/collections/{dataset}/items/{item}/statistics", ANONYMOUS)


def test_an_unknown_dataset_stays_a_404_without_the_lock(client: TestClient) -> None:
    response = _call(client, "get", "/collections/{dataset}/items/{item}/statistics", "never-existed")
    assert response.status_code == 404 and LOCKED_HEADER not in response.headers


@pytest.mark.anyio
async def test_a_job_on_it_without_an_account_is_a_409_and_creates_no_job(rig: Rig) -> None:
    """Jobs with the account's key in test_keyed_orders.py (M5-48); without accounts there is no key to read with."""
    rig.source.items[(KEYED, ITEM["id"])] = ITEM
    response = await place(rig, order(KEYED, ((ITEM["id"],),), assets=("vv",)))
    assert response.status_code == 409, response.text
    assert response.headers[LOCKED_HEADER] == "cdse"
    row = rig.db.execute("SELECT count(*) FROM public.earthx_job").fetchone()
    assert row is not None and row[0] == 0
