"""Tiles with a user's own key under ``/keyed/`` (M5-47 plan §3.4, H6, H12–H14, H22, H24; adr/0034 §5.4).

The routes are the tiler's, in the application ``api`` mounts at ``/keyed``. The store is the S3 fixture with the
scene ``mini_gcp``; the item is the synthetic page of CDSE, rewritten as the adapter does; the session and the stored
keys are stand-ins with canary keys. Each test says which step of the order (W3, session, key, then caches) it holds.
"""

from __future__ import annotations

import asyncio
import json
import logging
import warnings
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from urllib.parse import urlsplit

import httpx
import morecantile
import pytest
import rasterio.shutil
from fastapi import FastAPI
from fastapi.testclient import TestClient
from rasterio.errors import NotGeoreferencedWarning

from earthx.api.dependencies import policy_from_registry
from earthx.api.key_lock import KEYED_READ, LOCKED_HEADER, NO_STORE
from earthx.api.keyed_tiles import KEYED_PREFIX, KeyedGate, KeyedTiles, build_keyed_app
from earthx.api.mosaic_tiles import ItemFetches
from earthx.gateway.gdal import crop_gdal_options, tile_gdal_options
from earthx.identity.keys import KeySpec, KeyStatus, OpenedKey
from earthx.identity.sessions import SESSION_COOKIE
from earthx.identity.user_keys import Secret
from tests.canaries import found_in
from tests.catalog.entries import REGISTRY
from tests.earthx.readers import mini_gcp
from tests.earthx.readers.keyed_support import gateway_on_loop
from tests.s3_fixture import S3Fixture

ENTRY = REGISTRY.get("sentinel-1-grd-cdse")
PROVIDER = REGISTRY.key_provider(ENTRY)
STORE = PROVIDER.check_host
PAGE = json.loads((Path(__file__).resolve().parents[2] / "fixtures" / "cdse" / "search_page.json").read_text("utf-8"))
KEY_A = "AKIAFANGWERTKEYEDA01"
SECRET_A = "fangwert/keyed-a+secret0000000000000000"
KEY_B = "AKIAFANGWERTKEYEDB01"
SECRET_B = "fangwert/keyed-b+secret0000000000000000"
CANARIES = (KEY_A, SECRET_A, KEY_B, SECRET_B)
TMS = morecantile.tms.get("WebMercatorQuad")
PUBLIC = ("93.184.216.34",)


def _item() -> dict[str, Any]:
    item = json.loads(json.dumps(PAGE["features"][0]))
    for asset in item["assets"].values():
        asset["href"] = asset["href"].replace("s3://eodata/", f"https://{STORE}/eodata/")
    return item


ITEM = _item()
ITEM_ID = ITEM["id"]
SCENE_PATH = urlsplit(ITEM["assets"]["vv"]["href"]).path
GCP = mini_gcp.gcps()[len(mini_gcp.gcps()) // 2]
TILE = TMS.tile(GCP.x, GCP.y, 12)
TILE_URL = f"{KEYED_PREFIX}/collections/{ENTRY.dataset_id}/items/{ITEM_ID}/tiles/WebMercatorQuad/{TILE.z}/{TILE.x}/{TILE.y}.png"


@pytest.fixture(scope="module")
def scene(tmp_path_factory: pytest.TempPathFactory) -> bytes:
    directory = tmp_path_factory.mktemp("keyed-tiles")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", NotGeoreferencedWarning)
        plain = mini_gcp.build_mini_gcp(directory / "plain.tif")
        rasterio.shutil.copy(plain, directory / "scene.tif", driver="COG", BLOCKSIZE=32, COMPRESS="ZSTD")
    return (directory / "scene.tif").read_bytes()


class Keys:
    """The stored keys of the accounts, as `identity` answers: what ``/keyed/`` asks of :class:`~earthx.identity.keys.Keys`."""

    def __init__(self) -> None:
        self.stored: dict[str, tuple[str, str, str]] = {}
        self.opened_calls = 0
        self.rechecks: list[str] = []
        self.recheck_answer = "valid"
        self.confirmed: list[str] = []
        self.on_change = None
        self.stored_at = datetime(2026, 12, 20, tzinfo=UTC)

    async def opened(self, account_id: str, spec: KeySpec) -> OpenedKey | None:
        self.opened_calls += 1
        found = self.stored.get(account_id)
        if found is None:
            return None
        key, secret, shown = found
        return OpenedKey(self.stored_at, shown, {"access_key_id": Secret(key), "secret_access_key": Secret(secret)})

    async def recheck(self, account_id: str, spec: KeySpec) -> KeyStatus:
        self.rechecks.append(account_id)
        if self.recheck_answer == "none":
            self.stored.pop(account_id, None)
            if self.on_change is not None:
                self.on_change(account_id, spec.provider)
        return KeyStatus(spec.provider, spec.title, self.recheck_answer)

    async def confirm(self, account_id: str, provider: str, stored_at: datetime) -> bool:
        self.confirmed.append(account_id)
        return True


class Accounts:
    def __init__(self, keys: Keys) -> None:
        self.user_keys = keys

    async def session(self, session_id: str | None) -> Any:
        return None if session_id in (None, "") or not session_id.startswith("session-") else SimpleNamespace(
            account_id=session_id.removeprefix("session-")
        )


class Rig:
    def __init__(self, client: TestClient, s3: S3Fixture, keys: Keys, tiles: KeyedTiles, items: list[str]) -> None:
        self.client, self.s3, self.keys, self.tiles, self.items = client, s3, keys, tiles, items

    def get(self, url: str, account: str | None = "a", **params: Any) -> httpx.Response:
        cookies = {} if account is None else {SESSION_COOKIE: f"session-{account}"}
        self.client.cookies.clear()
        for name, value in cookies.items():
            self.client.cookies.set(name, value)
        return self.client.get(url, params={"asset": "vv", **params})


@pytest.fixture
def rig(scene: bytes) -> Iterator[Rig]:
    s3 = S3Fixture(region=PROVIDER.s3_region, secrets={KEY_A: SECRET_A, KEY_B: SECRET_B})
    s3.put(STORE, SCENE_PATH, scene, KEY_A, KEY_B)
    policy = policy_from_registry(REGISTRY)
    items: list[str] = []

    async def item_source(dataset_id: str, item_id: str) -> dict[str, Any]:
        items.append(item_id)
        if item_id != ITEM_ID:
            from earthx.api.mosaic_tiles import OrderRefused

            raise OrderRefused(404, f"no item {item_id!r}", "items")
        return ITEM

    with gateway_on_loop(s3.transport(), policy) as (gateway, loop):
        keyed = build_keyed_app(REGISTRY)
        keys = Keys()
        tiles = KeyedTiles(REGISTRY.providers, gateway, loop, instances=1)
        tiles.attach(keys)
        state = keyed.state
        state.earthx_policy = policy
        state.earthx_resolver = lambda host, port: PUBLIC
        state.earthx_adapters = None
        state.earthx_gdal_options = tile_gdal_options(policy)
        state.earthx_crop_gdal_options = crop_gdal_options(policy)
        state.earthx_item_source = item_source
        state.earthx_item_fetches = ItemFetches()
        state.earthx_accounts = Accounts(keys)
        state.earthx_keyed = tiles
        parent = FastAPI()
        parent.mount(KEYED_PREFIX, keyed)
        with TestClient(parent, base_url="https://testserver") as client:
            yield Rig(client, s3, keys, tiles, items)


def _private(response: httpx.Response) -> None:
    assert response.headers["cache-control"] == NO_STORE
    assert "Cookie" in response.headers.get("vary", "")


# --- Steps 1 to 3: before anything else -------------------------------------------------------------------------------


def test_without_a_session_the_tile_is_locked_and_nothing_is_asked(rig: Rig) -> None:
    response = rig.get(TILE_URL, account=None)
    assert response.status_code == 403 and response.headers[LOCKED_HEADER] == PROVIDER.provider_id
    _private(response)
    assert rig.items == [] and rig.s3.seen == [] and rig.keys.opened_calls == 0


def test_without_a_key_the_tile_is_locked_before_the_item_is_fetched(rig: Rig) -> None:
    response = rig.get(TILE_URL)
    assert response.status_code == 403 and response.headers[LOCKED_HEADER] == PROVIDER.provider_id
    _private(response)
    assert rig.items == [] and rig.s3.seen == []


@pytest.mark.parametrize("shown", ["expired", "rejected", "none"])
def test_a_key_that_may_not_read_is_locked(rig: Rig, shown: str) -> None:
    rig.keys.stored["a"] = (KEY_A, SECRET_A, shown)
    response = rig.get(TILE_URL)
    assert response.status_code == 403
    assert rig.items == [] and rig.s3.seen == []


def test_an_entry_read_without_a_key_is_no_tile_here(rig: Rig) -> None:
    rig.keys.stored["a"] = (KEY_A, SECRET_A, "valid")
    response = rig.get(TILE_URL.replace(ENTRY.dataset_id, "sentinel-1-grd"))
    assert response.status_code == 404
    _private(response)
    assert rig.keys.opened_calls == 0


@pytest.mark.parametrize("dataset", ["no-such-dataset", "../keys"])
def test_an_unknown_entry_is_404(rig: Rig, dataset: str) -> None:
    response = rig.get(TILE_URL.replace(ENTRY.dataset_id, dataset))
    assert response.status_code == 404
    _private(response)


def test_a_tile_with_steps_reads_with_the_key_too(rig: Rig) -> None:
    """M5-48 J9: the sources of an operator tile are opened in `processing` with the same key and way."""
    rig.keys.stored["a"] = (KEY_A, SECRET_A, "valid")
    params = json.dumps({"bands": ["vv"], "quantity": "amplitude", "name": "vv_db"})
    response = rig.get(TILE_URL, op="sar_db", op_version="1", params=params, band="vv_db")
    assert response.status_code == 200, response.text
    _private(response)
    assert rig.s3.seen and all(seen.key_id == KEY_A for seen in rig.s3.seen)


def test_a_tile_with_steps_without_a_key_is_locked_and_reads_nothing(rig: Rig) -> None:
    response = rig.get(TILE_URL, op="sar_db", op_version="1", params="{}")
    assert response.status_code == 403 and response.headers[LOCKED_HEADER] == PROVIDER.provider_id
    assert rig.items == [] and rig.s3.seen == []


def test_the_mosaic_and_its_selection_are_locked_the_same_way(rig: Rig) -> None:
    mosaic = f"{KEYED_PREFIX}/collections/{ENTRY.dataset_id}/mosaic"
    tile = f"{mosaic}/{'a' * 64}/tiles/WebMercatorQuad/{TILE.z}/{TILE.x}/{TILE.y}.png"
    rig.client.cookies.clear()
    for response in (rig.client.get(tile, params={"asset": "vv"}), rig.client.post(mosaic, json={"items": [ITEM_ID], "assets": ["vv"]})):
        assert response.status_code == 403 and response.headers[LOCKED_HEADER] == PROVIDER.provider_id
        _private(response)
    rig.keys.stored["a"] = (KEY_A, SECRET_A, "valid")
    rig.client.cookies.set(SESSION_COOKIE, "session-a")
    response = rig.client.post(mosaic, json={"items": [ITEM_ID], "assets": ["vv"]})
    assert response.status_code != 403 and LOCKED_HEADER not in response.headers, "past the key, the route itself"
    _private(response)
    assert rig.s3.seen == []


def test_without_accounts_every_tile_is_locked() -> None:
    from earthx.api.main import build_app

    client = TestClient(build_app(REGISTRY), base_url="https://testserver")  # no lifespan: nothing to read with
    client.cookies.set(SESSION_COOKIE, "session-a")
    response = client.get(TILE_URL, params={"asset": "vv"})
    assert response.status_code == 403 and response.headers[LOCKED_HEADER] == PROVIDER.provider_id
    _private(response)


# --- A tile with the key ----------------------------------------------------------------------------------------------


def test_a_tile_with_the_key_is_read_with_it_and_kept_by_nobody(rig: Rig) -> None:
    rig.keys.stored["a"] = (KEY_A, SECRET_A, "valid")
    response = rig.get(TILE_URL)
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "image/png"
    _private(response)
    assert rig.s3.seen and all(seen.key_id == KEY_A and seen.status == 206 for seen in rig.s3.seen)
    assert {seen.host for seen in rig.s3.seen} == {STORE}
    assert rig.keys.confirmed == [], "a confirmed key needs no yes"
    assert KEYED_READ.get() is None


def test_two_accounts_read_with_their_own_keys(rig: Rig) -> None:
    rig.keys.stored["a"] = (KEY_A, SECRET_A, "valid")
    rig.keys.stored["b"] = (KEY_B, SECRET_B, "valid")
    assert rig.get(TILE_URL).status_code == 200
    first = len(rig.s3.seen)
    assert rig.get(TILE_URL, account="b").status_code == 200
    second = rig.s3.seen[first:]
    assert second and {seen.key_id for seen in second} == {KEY_B}


def test_the_opened_key_is_kept_a_minute_and_goes_when_the_key_changes(rig: Rig) -> None:
    rig.keys.stored["a"] = (KEY_A, SECRET_A, "valid")
    for _ in range(3):
        assert rig.get(TILE_URL).status_code == 200
    assert rig.keys.opened_calls == 1
    rig.keys.on_change("a", PROVIDER.provider_id)
    assert rig.tiles.blocks.scope_size(("a", PROVIDER.provider_id)) == 0
    assert rig.get(TILE_URL).status_code == 200
    assert rig.keys.opened_calls == 2


def test_a_removed_key_locks_the_next_tile_at_once(rig: Rig) -> None:
    rig.keys.stored["a"] = (KEY_A, SECRET_A, "valid")
    assert rig.get(TILE_URL).status_code == 200
    del rig.keys.stored["a"]
    rig.keys.on_change("a", PROVIDER.provider_id)
    assert rig.get(TILE_URL).status_code == 403


@pytest.mark.parametrize("shown", ["unconfirmed", "unavailable"])
def test_the_first_tile_confirms_a_key_not_shown_as_valid(rig: Rig, shown: str) -> None:
    rig.keys.stored["a"] = (KEY_A, SECRET_A, shown)
    assert rig.get(TILE_URL).status_code == 200
    assert rig.keys.confirmed == ["a"]


def test_a_tile_that_fails_confirms_nothing(rig: Rig) -> None:
    rig.keys.stored["a"] = (KEY_A, SECRET_A, "unconfirmed")
    outside = TMS.tile(-120.0, -40.0, 12)
    url = TILE_URL.rsplit("/", 3)[0] + f"/{outside.z}/{outside.x}/{outside.y}.png"
    assert rig.get(url).status_code == 404
    assert rig.keys.confirmed == []


def test_the_tilejson_points_back_under_keyed(rig: Rig) -> None:
    rig.keys.stored["a"] = (KEY_A, SECRET_A, "valid")
    url = f"{KEYED_PREFIX}/collections/{ENTRY.dataset_id}/items/{ITEM_ID}/WebMercatorQuad/tilejson.json"
    response = rig.get(url)
    assert response.status_code == 200, response.text
    _private(response)
    (tiles,) = response.json()["tiles"]
    assert urlsplit(tiles).path.startswith(f"{KEYED_PREFIX}/collections/{ENTRY.dataset_id}/items/")


def test_statistics_stay_in_the_process_and_only_behind_the_key(rig: Rig) -> None:
    rig.keys.stored["a"] = (KEY_A, SECRET_A, "valid")
    url = f"{KEYED_PREFIX}/collections/{ENTRY.dataset_id}/items/{ITEM_ID}/statistics"
    first = rig.get(url)
    assert first.status_code == 200, first.text
    asked = len(rig.s3.seen)
    assert rig.get(url).json() == first.json()
    assert len(rig.s3.seen) == asked
    assert rig.get(url, account="nobody").status_code == 403


# --- A read the provider refuses (H24 = 1) ----------------------------------------------------------------------------


def _refuse(rig: Rig, code: str) -> None:
    """The provider no longer knows the key (``InvalidAccessKeyId``) or no longer takes its secret."""
    if code == "InvalidAccessKeyId":
        del rig.s3.secrets[KEY_A]
    else:
        rig.s3.secrets[KEY_A] = "fangwert/another+secret000000000000000"


@pytest.mark.parametrize("code", ["InvalidAccessKeyId", "SignatureDoesNotMatch"])
@pytest.mark.parametrize(("answer", "status"), [("none", 403), ("valid", 502), ("unavailable", 502)])
def test_a_refused_read_checks_the_key_and_locks_only_a_deleted_one(
    rig: Rig, code: str, answer: str, status: int, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    rig.keys.stored["a"] = (KEY_A, SECRET_A, "valid")
    _refuse(rig, code)
    rig.keys.recheck_answer = answer
    response = rig.get(TILE_URL)
    assert response.status_code == status, response.text
    _private(response)
    assert rig.keys.rechecks == ["a"]
    assert (LOCKED_HEADER in response.headers) is (status == 403)
    text = response.text + "\n".join(f"{record.getMessage()} {vars(record)}" for record in caplog.records)
    assert not found_in(text, CANARIES) and SCENE_PATH not in text


def test_a_refused_read_is_asked_twice_before_the_check(rig: Rig) -> None:
    rig.keys.stored["a"] = (KEY_A, SECRET_A, "valid")
    _refuse(rig, "InvalidAccessKeyId")
    rig.get(TILE_URL)
    refused = [seen for seen in rig.s3.seen if seen.status == 403]
    assert len(refused) == 2


def test_another_refusal_of_the_source_starts_no_check(rig: Rig, scene: bytes) -> None:
    rig.keys.stored["a"] = (KEY_A, SECRET_A, "valid")
    rig.s3.put(STORE, SCENE_PATH, scene, KEY_B)
    response = rig.get(TILE_URL)
    assert response.status_code == 502
    assert rig.keys.rechecks == []


# --- The gate (H6 = 1) ------------------------------------------------------------------------------------------------


def test_the_nine_th_request_waits_and_then_hears_503_while_the_search_goes_on() -> None:
    async def run() -> None:
        release = asyncio.Event()
        running = 0

        async def slow(scope: Any, receive: Any, send: Any) -> None:
            nonlocal running
            running += 1
            await release.wait()
            await send({"type": "http.response.start", "status": 200, "headers": []})
            await send({"type": "http.response.body", "body": b"tile"})

        parent = FastAPI()

        @parent.get("/search")
        async def search() -> dict[str, str]:
            return {"found": "yes"}

        parent.mount(KEYED_PREFIX, KeyedGate(slow, concurrent=8, wait_s=0.2))
        transport = httpx.ASGITransport(app=parent)
        async with httpx.AsyncClient(transport=transport, base_url="https://testserver") as client:
            held = [asyncio.create_task(client.get(f"{KEYED_PREFIX}/t/{n}")) for n in range(8)]
            while running < 8:
                await asyncio.sleep(0.01)
            started = asyncio.get_running_loop().time()
            ninth = await client.get(f"{KEYED_PREFIX}/t/9")
            waited = asyncio.get_running_loop().time() - started
            assert ninth.status_code == 503 and ninth.headers["retry-after"] == "2"
            assert ninth.headers["cache-control"] == NO_STORE
            assert 0.2 <= waited < 1.0
            searched = await asyncio.wait_for(client.get("/search"), 0.5)
            assert searched.json() == {"found": "yes"}
            release.set()
            answers = await asyncio.gather(*held)
            assert all(answer.status_code == 200 for answer in answers)
            assert all(answer.headers["cache-control"] == NO_STORE for answer in answers)
            assert (await client.get(f"{KEYED_PREFIX}/t/10")).status_code == 200

    asyncio.run(run())


def test_an_error_nobody_handled_is_private_and_names_no_text(caplog: pytest.LogCaptureFixture) -> None:
    async def broken(scope: Any, receive: Any, send: Any) -> None:
        raise RuntimeError(f"failed at https://{STORE}{SCENE_PATH} with {KEY_A}")

    async def run() -> httpx.Response:
        transport = httpx.ASGITransport(app=KeyedGate(broken))
        async with httpx.AsyncClient(transport=transport, base_url="https://testserver") as client:
            return await client.get("/t")

    response = asyncio.run(run())
    assert response.status_code == 500 and response.headers["cache-control"] == NO_STORE
    text = response.text + "\n".join(f"{record.getMessage()} {vars(record)}" for record in caplog.records)
    assert not found_in(text, CANARIES) and SCENE_PATH not in text
