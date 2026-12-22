"""The tiles and TileJSON of a listed entry's raster block in the tiler (A14b; plan ``a14-raster-dateien.md`` §7.3).

``servable_block`` and the values of the block are stubbed with the answer a test needs; their rule is tested against
the database (``tests/integration/test_listed_raster_ready.py``). The file is a synthetic COG on disk: the copy stands
in for the signed URL of the store, the file of a source for the path ``readers.cog`` clears.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import asynccontextmanager, contextmanager
from dataclasses import replace
from pathlib import Path
from types import MappingProxyType

import numpy as np
import pytest
import rasterio
from fastapi import FastAPI
from fastapi.testclient import TestClient
from rasterio.transform import from_origin

from earthx.api import listed_raster_route
from earthx.api.listed_raster_route import HOSTS_TTL_S, URL_REUSED_S, ListedRasters, router
from earthx.catalog.display import DisplayKind, DisplayRules
from earthx.catalog.display_tiles import BlockAddress
from earthx.catalog.hosts import HostLimit
from earthx.catalog.listed_raster import RasterLook
from earthx.gateway import ReadSlots
from earthx.logging import RequestIdMiddleware
from earthx.objectstore.errors import StoreUnavailable
from earthx.objectstore.results import Store
from earthx.readers.cog import AssetPath
from earthx.readers.errors import AssetRejected
from earthx.readers.source_versions import SourceVersions

from ..objectstore import conftest as objectstore_fixtures

ENTRY, VERSION, HOST = "entry-a", "abcd1234", "files.example.org"
BOUNDS = (7.40, 46.926, 7.464, 46.99)
INSIDE, OUTSIDE = "12/2132/1441", "12/0/0"
RULES = DisplayRules(paid_offer=False)
LOOK = RasterLook(mode="convert", format="geotiff", bands=1, data_type="uint16", nodata=0.0, scale=None, offset=None,
                  unit="m", look="grey", rescale=(100.0, 900.0), colormap=None, classes=None)

store_env = objectstore_fixtures.store_env
store = objectstore_fixtures.store


class _Pool:
    @asynccontextmanager
    async def connection(self) -> Iterator[object]:
        yield object()


class _Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def _block(**changes: object) -> BlockAddress:
    fields: dict[str, object] = {"kind": DisplayKind.RASTER, "endpoint": f"https://{HOST}/data/dem.tif",
                                 "version": VERSION, "bounds": BOUNDS, "min_zoom": 0, "max_zoom": 14}
    return BlockAddress(**{**fields, **changes})  # type: ignore[arg-type]


@pytest.fixture
def cog(tmp_path: Path) -> Path:
    array = np.full((1, 64, 64), 500, dtype="uint16")
    path = tmp_path / "data.tif"
    with rasterio.open(path, "w", driver="COG", height=64, width=64, count=1, dtype="uint16", crs="EPSG:4326",
                       transform=from_origin(7.40, 46.99, 0.001, 0.001), nodata=0) as out:
        out.write(array)
    return path


class _Rig:
    def __init__(self, store: Store | None, cog: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self.answer: object = (_block(), LOOK)
        self.hosts: frozenset[str] = frozenset({HOST})
        self.host_queries = 0
        self.held: list[tuple[str, str | None]] = []
        self.clock = _Clock()
        limits = {HOST: HostLimit(connections=4, interval_s=1.0, reason="test")}
        self.service = ListedRasters(_Pool(), MappingProxyType({}), RULES, frozenset(), store, limits, clock=self.clock)
        rig = self

        self.fail: Exception | None = None

        async def servable(conn, dataset_id, art, terms, rules, blocked):  # noqa: ANN001, ANN202
            assert art == "raster"
            if rig.fail is not None:
                raise rig.fail
            return rig.answer[0] if isinstance(rig.answer, tuple) else rig.answer

        async def look(conn, dataset_id, version):  # noqa: ANN001, ANN202
            assert isinstance(rig.answer, tuple) and version == rig.answer[0].version
            return rig.answer[1]

        async def servable_hosts(conn, terms, rules, blocked, *, art=None):  # noqa: ANN001, ANN202
            assert art == "raster"
            rig.host_queries += 1
            return rig.hosts

        def local(path: object, **_: object) -> AssetPath:
            return AssetPath(str(cog), dataset_id="listed", item_id="", asset="data", georeferencing="as_written")

        class Slots(ReadSlots):
            @contextmanager
            def slot(self, host: str, address: str | None = None) -> Iterator[None]:
                rig.held.append((host, address))
                yield

        monkeypatch.setattr(listed_raster_route, "servable_block", servable)
        monkeypatch.setattr(listed_raster_route, "raster_look", look)
        monkeypatch.setattr(listed_raster_route, "servable_hosts", servable_hosts)
        monkeypatch.setattr(listed_raster_route, "stored_path", local)
        monkeypatch.setattr(listed_raster_route, "ReadSlots", Slots)
        self.cleared: list[str] = []

        def cleared(href: str, policy, **kwargs: object) -> AssetPath:  # noqa: ANN001
            rig.cleared.append(href)
            assert policy.allows_host(HOST) and policy.kind == "listed_raster"
            return local(href)

        monkeypatch.setattr(listed_raster_route, "asset_path", cleared)
        self.app = FastAPI()
        self.app.add_middleware(RequestIdMiddleware)
        self.app.include_router(router)
        self.app.state.earthx_listed_rasters = self.service
        self.client = TestClient(self.app)

    def get(self, path: str, dataset_id: str = ENTRY, **params: str):
        return self.client.get(f"/rasters/{dataset_id}/{path}", params=params)


@pytest.fixture
def rig(store: Store, cog: Path, monkeypatch: pytest.MonkeyPatch) -> _Rig:
    return _Rig(store, cog, monkeypatch)


def test_a_copy_is_drawn_from_the_store(rig: _Rig) -> None:
    response = rig.get(f"{INSIDE}.png")
    assert response.status_code == 200 and response.headers["content-type"] == "image/png"
    assert response.content.startswith(b"\x89PNG")
    assert response.headers["x-earthx-source"] == "copy"
    assert response.headers["cache-control"] == "public, max-age=3600"
    assert rig.cleared == [] and rig.host_queries == 0, "a copy never asks the source"


def test_a_file_in_place_is_cleared_by_the_policy_and_holds_a_place_of_its_host(rig: _Rig) -> None:
    rig.answer = (_block(), replace(LOOK, mode="direct"))
    response = rig.get(f"{INSIDE}.png")
    assert response.status_code == 200 and response.headers["x-earthx-source"] == "source"
    assert rig.cleared == [f"https://{HOST}/data/dem.tif"]
    assert [host for host, _ in rig.held] == [HOST]


def _watch_memory(rig: _Rig, monkeypatch: pytest.MonkeyPatch) -> tuple[list[tuple[str, str]], list[bool]]:
    """The versions the route prepares and what it tells GDAL about ``no-cache``, for each tile."""
    prepared: list[tuple[str, str]] = []
    asked: list[bool] = []
    versions = SourceVersions()
    monkeypatch.setattr(versions, "prepare", lambda path, version: prepared.append((str(path), version)) or "hit")
    rig.service.versions = versions
    real = listed_raster_route.listed_raster_gdal_options

    def options(policy, *, ignore_no_cache):  # noqa: ANN001, ANN202
        asked.append(ignore_no_cache)
        return real(policy, ignore_no_cache=False)  # the file of the test is on disk

    monkeypatch.setattr(listed_raster_route, "listed_raster_gdal_options", options)
    return prepared, asked


def test_a_file_in_place_keeps_gdals_memory_in_step_with_the_version_of_the_block(
    rig: _Rig, cog: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    prepared, asked = _watch_memory(rig, monkeypatch)
    rig.answer = (_block(), replace(LOOK, mode="direct"))
    assert rig.get(f"{INSIDE}.png").status_code == 200
    assert prepared == [(str(cog), VERSION)] and asked == [True]
    rig.answer = (_block(version="beef5678"), replace(LOOK, mode="direct"))
    assert rig.get(f"{INSIDE}.png").status_code == 200
    assert [version for _, version in prepared] == [VERSION, "beef5678"], "each tile names the version of its block"


def test_without_the_memory_a_file_in_place_is_read_as_before(rig: _Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    _, asked = _watch_memory(rig, monkeypatch)
    rig.service.versions = None
    rig.answer = (_block(), replace(LOOK, mode="direct"))
    assert rig.get(f"{INSIDE}.png").status_code == 200
    assert asked == [False], "the header is ignored only where the process holds the version of each address"


def test_a_copy_never_touches_the_memory_or_the_header(rig: _Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    prepared, asked = _watch_memory(rig, monkeypatch)
    assert rig.get(f"{INSIDE}.png").status_code == 200
    assert prepared == [] and asked == []


def test_a_tile_that_is_refused_prepares_nothing(rig: _Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    prepared, _ = _watch_memory(rig, monkeypatch)
    rig.answer = (_block(), replace(LOOK, mode="direct"))
    rig.hosts = frozenset({"other.example.org"})
    assert rig.get(f"{INSIDE}.png").status_code == 404 and prepared == []


def test_the_hosts_are_kept_for_a_minute_and_asked_again_for_one_they_lack(rig: _Rig) -> None:
    rig.answer = (_block(), replace(LOOK, mode="direct"))
    for _ in range(3):
        assert rig.get(f"{INSIDE}.png").status_code == 200
    assert rig.host_queries == 1
    rig.clock.now += HOSTS_TTL_S
    assert rig.get(f"{INSIDE}.png").status_code == 200 and rig.host_queries == 2
    rig.answer = (_block(endpoint="https://other.example.org/x.tif"), replace(LOOK, mode="direct"))
    assert rig.get(f"{INSIDE}.png").status_code == 404, "a host no servable raster block names is not read"
    assert rig.host_queries == 3 and rig.cleared.count("https://other.example.org/x.tif") == 0


def test_the_policy_of_the_hosts_takes_the_share_of_the_cap_of_hosts_yaml(rig: _Rig) -> None:
    rig.answer = (_block(), replace(LOOK, mode="direct"))
    rig.service.instances = 2
    rig.get(f"{INSIDE}.png")
    policy = rig.service._reads.policy  # type: ignore[union-attr]
    assert policy.connections_for(HOST) == 2 and policy.group_by_address
    assert HOST in policy.address_separate


def test_a_signed_url_is_reused_and_signed_again_after_ten_minutes(store: Store, cog: Path,
                                                                     monkeypatch: pytest.MonkeyPatch) -> None:
    rig = _Rig(store, cog, monkeypatch)
    first = rig.service.copy_url(ENTRY, VERSION)
    assert f"display/{ENTRY}/{VERSION}/data.tif" in first
    assert rig.service.copy_url(ENTRY, VERSION) is first
    rig.clock.now += URL_REUSED_S
    assert rig.service.copy_url(ENTRY, VERSION) is not first


def test_without_a_key_for_the_store_a_copy_is_503(cog: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    rig = _Rig(None, cog, monkeypatch)
    assert rig.get(f"{INSIDE}.png").status_code == 503
    rig.answer = (_block(), replace(LOOK, mode="direct"))
    assert rig.get(f"{INSIDE}.png").status_code == 200, "a file in place needs no store"


def test_a_store_that_fails_is_503(rig: _Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(*_: object) -> str:
        raise StoreUnavailable("down")

    monkeypatch.setattr(ListedRasters, "copy_url", fail)
    assert rig.get(f"{INSIDE}.png").status_code == 503


@pytest.mark.parametrize(
    ("answer", "status"),
    [(None, 404), ("gone", 410), ((_block(kind=DisplayKind.VECTOR), LOOK), 404), ((_block(), None), 404)],
)
def test_what_may_not_be_served_is_404_and_a_tombstone_410(rig: _Rig, answer: object, status: int) -> None:
    rig.answer = answer
    assert rig.get(f"{INSIDE}.png").status_code == status
    assert rig.get("tilejson.json").status_code == status


@pytest.mark.parametrize("dataset_id", ["Upper", "proto-dem", "-x", "a" * 129, "a%20b"])
def test_an_id_that_is_no_listed_entry_is_404(rig: _Rig, dataset_id: str) -> None:
    rig.answer = (_block(), LOOK)
    assert rig.get(f"{INSIDE}.png", dataset_id=dataset_id).status_code == 404


@pytest.mark.parametrize("tile", ["25/0/0", "2/4/0", "2/0/4", "-1/0/0"])
def test_a_tile_outside_the_grid_is_404(rig: _Rig, tile: str) -> None:
    assert rig.get(f"{tile}.png").status_code in (404, 422)


def test_beyond_the_last_level_outside_the_extent_and_without_data_is_204(rig: _Rig, tmp_path: Path) -> None:
    assert rig.get("15/17064/11533.png").status_code == 204, "F6: up to the pixel size of the file"
    assert rig.get(f"{OUTSIDE}.png").status_code == 204
    rig.answer = (_block(bounds=(-180.0, -85.0, 180.0, 85.0)), LOOK)
    assert rig.get(f"{OUTSIDE}.png").status_code == 204, "the file has nothing there"


def test_a_look_the_block_cannot_take_is_400_and_says_why(rig: _Rig) -> None:
    for params, word in (({"bidx": "2"}, "bidx"), ({"rescale": "9,1"}, "rescale"), ({"colormap_name": "nope"}, "colormap")):
        response = rig.get(f"{INSIDE}.png", **params)
        assert response.status_code == 400 and word in response.json()["detail"]
        assert rig.get("tilejson.json", **params).status_code == 400


def test_a_look_the_block_takes_is_drawn(rig: _Rig) -> None:
    response = rig.get(f"{INSIDE}.png", rescale="0,1000", colormap_name="viridis")
    assert response.status_code == 200


def test_the_tilejson_names_levels_extent_and_legend(rig: _Rig) -> None:
    document = rig.get("tilejson.json").json()
    assert document["tiles"] == [f"http://testserver/rasters/{ENTRY}/{{z}}/{{x}}/{{y}}.png"]
    assert (document["minzoom"], document["maxzoom"], document["bounds"]) == (0, 14, list(BOUNDS))
    assert document["earthx:format"] == "geotiff" and document["earthx:bands"] == 1
    assert document["earthx:legend"] == {"look": "grey", "unit": "m", "rescale": [100.0, 900.0]}


def test_the_tilejson_writes_the_checked_look_not_the_request(rig: _Rig) -> None:
    document = rig.get("tilejson.json", rescale="1e1,2E2", colormap_name="viridis", extra="<x>").json()
    assert document["tiles"][0].endswith(".png?rescale=10.0,200.0&colormap_name=viridis")


def test_an_unreadable_file_is_502_and_the_log_names_the_class_only(
    rig: _Rig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    broken = tmp_path / "broken.tif"
    broken.write_bytes(b"not a tiff")
    monkeypatch.setattr(listed_raster_route, "stored_path",
                        lambda *_, **__: AssetPath(str(broken), dataset_id="listed", item_id="", asset="data",
                                                   georeferencing="as_written"))
    with caplog.at_level(logging.WARNING, logger="earthx.api.listed_raster_route"):
        assert rig.get(f"{INSIDE}.png").status_code == 502
    (record,) = [r for r in caplog.records if r.name == "earthx.api.listed_raster_route"]
    assert record.getMessage() == "raster tile: the file is not readable: RasterioIOError"
    for field in (ENTRY, VERSION, HOST, str(broken), "2132", "1441"):
        assert field not in record.getMessage() and all(field not in str(a) for a in (record.args or ()))


def test_a_refused_address_is_502_without_the_address(rig: _Rig, monkeypatch: pytest.MonkeyPatch,
                                                      caplog: pytest.LogCaptureFixture) -> None:
    rig.answer = (_block(), replace(LOOK, mode="direct"))

    def refuse(href: str, *_: object, **__: object) -> AssetPath:
        raise AssetRejected(f"{href} resolves to a private address")

    monkeypatch.setattr(listed_raster_route, "asset_path", refuse)
    with caplog.at_level(logging.WARNING, logger="earthx.api.listed_raster_route"):
        assert rig.get(f"{INSIDE}.png").status_code == 502
    assert [r.getMessage() for r in caplog.records if r.name == "earthx.api.listed_raster_route"] == [
        "raster tile: the address of the file was refused"
    ]


def test_a_catalogue_that_fails_is_503(rig: _Rig) -> None:
    rig.fail = OSError("connection refused")
    assert rig.get(f"{INSIDE}.png").status_code == 503


def test_without_the_service_every_route_is_503(rig: _Rig) -> None:
    rig.app.state.earthx_listed_rasters = None
    assert rig.get(f"{INSIDE}.png").status_code == 503 and rig.get("tilejson.json").status_code == 503


def test_the_tiler_serves_the_route(monkeypatch: pytest.MonkeyPatch) -> None:
    from earthx.api.tiler import build_app

    app = build_app()
    paths = set(app.openapi()["paths"])
    assert {"/rasters/{dataset_id}/{z}/{x}/{y}.png", "/rasters/{dataset_id}/tilejson.json"} <= paths
    assert app.state.earthx_listed_rasters is None, "until the lifespan opens it with the pool"


def test_the_tiler_hands_the_memory_of_the_process_to_the_raster_blocks(monkeypatch: pytest.MonkeyPatch) -> None:
    from earthx.api.tiler import _listed_rasters, build_app

    monkeypatch.delenv("S3_ENDPOINT_URL", raising=False)
    app = build_app()
    versions = SourceVersions()
    assert _listed_rasters(app, _Pool(), versions).versions is versions  # type: ignore[union-attr]
    assert _listed_rasters(app, _Pool(), None).versions is None  # type: ignore[union-attr]
    assert _listed_rasters(app, None, versions) is None, "without a database there are no raster blocks"


@pytest.mark.parametrize(("name", "value"), [("EARTHX_RASTER_SOURCE_TTL_S", "soon"), ("EARTHX_RASTER_SOURCE_FILES", "-3"),
                                             ("EARTHX_RASTER_IGNORE_NO_CACHE", "maybe")])
def test_a_bad_value_of_the_memory_stops_the_start_of_the_tiler(
    monkeypatch: pytest.MonkeyPatch, name: str, value: str
) -> None:
    from earthx.api.tiler import build_app

    monkeypatch.setenv(name, value)
    with pytest.raises(ValueError, match=name), TestClient(build_app()):
        pass


def test_a_bad_size_of_the_cache_stops_the_tiler_before_it_is_built(monkeypatch: pytest.MonkeyPatch) -> None:
    from earthx.api.tiler import build_app

    monkeypatch.setenv("EARTHX_TILER_CURL_CACHE_MB", "huge")
    with pytest.raises(ValueError, match="EARTHX_TILER_CURL_CACHE_MB"):
        build_app()


def test_a_copy_url_is_signed_for_its_version(store: Store) -> None:
    url = ListedRasters(_Pool(), {}, RULES, frozenset(), store).copy_url(ENTRY, VERSION)
    assert "X-Amz-Expires=900" in url
