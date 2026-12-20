"""The chain of an entry read with a user's key, from search to tile (M5-47 plan §3.3; `path_checked_at` of `cdse`).

The synthetic chain (`synthetic_chain.py`) reads every entry anonymously over ``/vsicurl/``; an entry with ``W3`` never
reads that way, so it leaves that chain and runs this one: CDSE's catalogue answers with the synthetic page
(``tests/fixtures/cdse``), the item's ``vv`` address passes the gateway as a key host of ``cdse``, the user's key passes
the check at the check object, and the scene, a GCP COG like a GRD COG of CDSE, comes out as a tile through the opener
and the spline. Every host is the registry's own; every answer comes from the S3 fixture or the page; the keys are
canaries.
"""

from __future__ import annotations

import asyncio
import json
import warnings
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import morecantile
import pytest
import rasterio
import rasterio.shutil
from rasterio.errors import NotGeoreferencedWarning

from earthx.adapters import ADAPTER_SPECS, search_items
from earthx.api.dependencies import policy_from_registry
from earthx.readers.cog import CogReader, keyed_asset
from earthx.readers.credential import Credential
from earthx.readers.head_cache import HeadCache
from earthx.readers.key_check import KeyState, check_key
from earthx.readers.key_limits import KeyLimits
from earthx.readers.keyed import KeyedVia
from tests.catalog.entries import REGISTRY
from tests.earthx.readers import mini_gcp
from tests.earthx.readers.keyed_support import gateway_on_loop
from tests.s3_fixture import S3Fixture

ENTRY = REGISTRY.get("sentinel-1-grd-cdse")
PROVIDER = REGISTRY.key_provider(ENTRY)
PAGE = json.loads((Path(__file__).resolve().parents[1] / "fixtures" / "cdse" / "search_page.json").read_text("utf-8"))
CATALOGUE = urlsplit(ENTRY.source.endpoint).hostname
STORE = PROVIDER.check_host
KEY = "AKIAFANGWERTCDSEKEY1"
SECRET = "fangwert/cdse+secret0000000000000000000"
TMS = morecantile.tms.get("WebMercatorQuad")


@pytest.fixture(scope="module")
def scene(tmp_path_factory: pytest.TempPathFactory) -> bytes:
    directory = tmp_path_factory.mktemp("cdse-chain")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", NotGeoreferencedWarning)
        plain = mini_gcp.build_mini_gcp(directory / "plain.tif")
        rasterio.shutil.copy(plain, directory / "scene.tif", driver="COG", BLOCKSIZE=32, COMPRESS="ZSTD")
    return (directory / "scene.tif").read_bytes()


class Sources(httpx.AsyncBaseTransport):
    """The catalogue answers with the page, the store is the S3 fixture."""

    def __init__(self, s3: S3Fixture) -> None:
        self._s3 = s3.transport()
        self.catalogue: list[httpx.Request] = []

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if request.headers["host"] == CATALOGUE:
            self.catalogue.append(request)
            return httpx.Response(200, json=PAGE)
        return await self._s3.handle_async_request(request)


def test_the_entry_names_what_the_chain_needs() -> None:
    assert PROVIDER is not None and PROVIDER.check == "s3_range" and ENTRY.georeferencing.value == "gcp_tps"
    assert set(ENTRY.source.asset_hosts) == {STORE} and CATALOGUE not in PROVIDER.key_hosts


def test_a_found_scene_is_a_tile_read_with_the_users_key(scene: bytes) -> None:
    s3 = S3Fixture(region=PROVIDER.s3_region, secrets={KEY: SECRET})
    sources = Sources(s3)
    policy = policy_from_registry(REGISTRY)
    credential = Credential(PROVIDER.provider_id, "s3", {"access_key_id": KEY, "secret_access_key": SECRET})
    with gateway_on_loop(sources, policy) as (gateway, loop):
        page = asyncio.run_coroutine_threadsafe(
            search_items(ENTRY, None, adapters=ADAPTER_SPECS, gateway=gateway), loop
        ).result(timeout=10)
        (item,) = page.items
        href = item["assets"]["vv"]["href"]
        s3.put(STORE, urlsplit(href).path, scene, KEY)
        s3.put(STORE, "/" + PROVIDER.check_object, b"<manifest/>", KEY)
        checked = asyncio.run_coroutine_threadsafe(
            check_key(credential, PROVIDER.check_url, region=PROVIDER.s3_region, gateway=gateway), loop
        ).result(timeout=10)
        assert checked.state is KeyState.VALID
        via = KeyedVia(gateway, loop, HeadCache(), KeyLimits({PROVIDER.provider_id: PROVIDER.connections_per_key}))
        asset = keyed_asset(
            href, policy, dataset_id=ENTRY.dataset_id, item_id=item["id"], asset="vv",
            georeferencing=ENTRY.georeferencing.value, provider=PROVIDER.provider_id, region=PROVIDER.s3_region,
            via=via, resolve=lambda host, port: ("93.184.216.34",),
        )
        gcp = mini_gcp.gcps()[len(mini_gcp.gcps()) // 2]
        tile = TMS.tile(gcp.x, gcp.y, 15)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", NotGeoreferencedWarning)
            with CogReader(asset, credential=credential, account="account-a", tms=TMS) as reader:
                image = reader.tile(tile.x, tile.y, tile.z)
    assert image.data.any() and image.data.dtype == "uint16"
    assert len(sources.catalogue) == 1
    assert s3.seen and {seen.host for seen in s3.seen} == {STORE}
    assert all(seen.key_id == KEY and seen.status == 206 for seen in s3.seen)
