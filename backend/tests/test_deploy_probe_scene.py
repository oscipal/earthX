"""The one scene of ``probe-keyed`` in the stack probe (M5-47 plan §4.3; ``deploy/probe/keys/prepare.py``, ``load.py``).

Before Otto's browser steps see a tile read with a key from Silo, this reads one here: the scene and the item that
``prepare.py`` writes, the copy of the catalogue it makes, the routes of ``/keyed/`` and the S3 fixture in Silo's place.
The scene is in the form of CDSE's GRD-COG (GCPs alone, its own overviews) at a smaller size, and it is drawn with the
thin-plate spline at every level (F7, adr/0032). No network, no Postgres.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import morecantile
import pytest
import rasterio
from fastapi import FastAPI
from fastapi.testclient import TestClient
from rasterio.io import MemoryFile

from earthx.api.dependencies import policy_from_registry
from earthx.api.key_lock import NO_STORE
from earthx.api.keyed_tiles import KEYED_PREFIX, KeyedTiles, build_keyed_app
from earthx.api.mosaic_tiles import ItemFetches, OrderRefused
from earthx.catalog.datasets import CATALOG_DIR, read_registry
from earthx.catalog.registry import Georeferencing, ItemHolding
from earthx.gateway.gdal import crop_gdal_options, tile_gdal_options
from earthx.identity.sessions import SESSION_COOKIE
from tests.earthx.api.test_keyed_tiles import Accounts, Keys
from tests.earthx.readers.keyed_support import gateway_on_loop
from tests.s3_fixture import S3Fixture
from tests.test_deploy_probe import _keys_script

TMS = morecantile.tms.get("WebMercatorQuad")
USER, SECRET = "AKIAPROBEGUELTIG0001", "probe-gueltig-secret-0000-0001"


@pytest.fixture(scope="module")
def prepared(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("probe-scene")
    prepare = _keys_script("prepare")
    assert prepare.main([str(CATALOG_DIR), str(out / "catalog"), str(out / "certs"), str(out / "trust"), str(out / "scene")]) == 0
    return out


def _item(prepared: Path) -> dict[str, Any]:
    return json.loads((prepared / "scene" / "item.json").read_text(encoding="utf-8"))


def test_the_scene_has_the_form_of_cdses_and_no_geotransform(prepared: Path) -> None:
    with rasterio.open(prepared / "scene" / "scene.tif") as scene:
        assert scene.driver == "GTiff" and scene.dtypes == ("uint16",) and scene.nodata == 0
        assert scene.transform.is_identity and len(scene.gcps[0]) == 9 and scene.gcps[1].to_epsg() == 4326
        assert scene.block_shapes == [(512, 512)] and scene.overviews(1) == [2, 4]
        assert scene.profile["compress"] == "zstd" and scene.tags(ns="IMAGE_STRUCTURE").get("LAYOUT") == "COG"
        assert scene.read(1, out_shape=(64, 64)).min() > 0


def test_the_item_names_the_scene_in_silo_and_nothing_else(prepared: Path) -> None:
    item, prepare = _item(prepared), _keys_script("prepare")
    assert item["collection"] == "probe-keyed" and list(item["assets"]) == ["data"]
    href = urlsplit(item["assets"]["data"]["href"])
    assert (href.scheme, href.hostname, href.path) == ("https", "data.probe.invalid", "/probe-keyed/scenes/probe-keyed-scene.tif")
    west, south, east, north = item["bbox"]
    for lon, lat in prepare.SCENE_CORNERS:
        assert west <= lon <= east and south <= lat <= north
    # The bucket of the check object, and the one path s3.sh puts the file at.
    script = (Path(prepare.__file__).parent / "s3.sh").read_text(encoding="utf-8")
    assert f'"root/$BUCKET/{prepare.SCENE_KEY}"' in script and prepare.PROVIDER["check_object"].startswith("probe-keyed/")


def test_the_copy_makes_the_entry_a_materialized_scene_with_gcps(prepared: Path) -> None:
    entry = read_registry(prepared / "catalog").get("probe-keyed")
    assert entry.source.item_holding is ItemHolding.MATERIALIZED and entry.georeferencing is Georeferencing.GCP_TPS
    assert entry.source.asset_hosts == ("data.probe.invalid",) and entry.default_render.assets == ("data",)
    assert entry.viewer.min_zoom == 0 and entry.viewer.overview.value == "scenes"


@pytest.fixture
def client(prepared: Path) -> Iterator[tuple[TestClient, S3Fixture, Keys]]:
    registry = read_registry(prepared / "catalog")
    item = _item(prepared)
    provider = registry.key_provider(registry.get("probe-keyed"))
    s3 = S3Fixture(region=provider.s3_region, secrets={USER: SECRET})
    s3.put("data.probe.invalid", urlsplit(item["assets"]["data"]["href"]).path, (prepared / "scene" / "scene.tif").read_bytes(), USER)
    policy = policy_from_registry(registry)

    async def item_source(dataset_id: str, item_id: str) -> dict[str, Any]:
        if (dataset_id, item_id) != ("probe-keyed", item["id"]):
            raise OrderRefused(404, f"no item {item_id!r}", "items")
        return item

    with gateway_on_loop(s3.transport(), policy) as (gateway, loop):
        keyed, keys = build_keyed_app(registry), Keys()
        tiles = KeyedTiles(registry.providers, gateway, loop, instances=1)
        tiles.attach(keys)
        state = keyed.state
        state.earthx_policy, state.earthx_resolver, state.earthx_adapters = policy, lambda host, port: ("93.184.216.34",), None
        state.earthx_gdal_options, state.earthx_crop_gdal_options = tile_gdal_options(policy), crop_gdal_options(policy)
        state.earthx_item_source, state.earthx_item_fetches = item_source, ItemFetches()
        state.earthx_accounts, state.earthx_keyed = Accounts(keys), tiles
        parent = FastAPI()
        parent.mount(KEYED_PREFIX, keyed)
        with TestClient(parent, base_url="https://testserver") as test_client:
            test_client.cookies.set(SESSION_COOKIE, "session-a")
            yield test_client, s3, keys


@pytest.mark.parametrize("zoom", [5, 8, 12])
def test_a_tile_of_the_scene_is_read_with_the_key_at_every_level(prepared: Path, client, zoom: int) -> None:
    test_client, s3, keys = client
    keys.stored["a"] = (USER, SECRET, "valid")
    lon, lat = _keys_script("prepare")._corner(1024, 1024)
    tile = TMS.tile(lon, lat, zoom)
    url = f"{KEYED_PREFIX}/collections/probe-keyed/items/probe-keyed-scene/tiles/WebMercatorQuad/{tile.z}/{tile.x}/{tile.y}.png"
    response = test_client.get(url, params={"asset": "data", "rescale": "1,3000"})
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == NO_STORE
    with MemoryFile(response.content) as memory, memory.open() as picture:
        assert picture.read(picture.count).any(), "the scene covers the tile"
    assert s3.seen and all(request.headers["authorization"].startswith("AWS4-HMAC-SHA256 Credential=" + USER) for request in s3.seen)


def test_without_a_key_the_tile_of_the_scene_is_locked_and_silo_is_not_asked(client) -> None:
    test_client, s3, _ = client
    url = f"{KEYED_PREFIX}/collections/probe-keyed/items/probe-keyed-scene/tiles/WebMercatorQuad/8/130/126.png"
    response = test_client.get(url, params={"asset": "data"})
    assert response.status_code == 403 and response.headers["x-earthx-locked"] == "probe"
    assert s3.seen == []


def test_load_refuses_another_item_and_wrong_input_before_it_connects(tmp_path: Path, prepared: Path) -> None:
    load = _keys_script("load")
    assert load.main([]) == 2
    other = {**_item(prepared), "collection": "sentinel-1-grd-cdse"}
    (tmp_path / "item.json").write_text(json.dumps(other), encoding="utf-8")
    with pytest.raises(SystemExit, match="not one of probe-keyed"):
        load.main([str(tmp_path / "item.json")])
