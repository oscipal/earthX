"""The download of a listed raster block in the tiler (A27; plan ``a27-download-gelisteter-raster.md`` §3–§5, §7).

``servable_block``, the values and the entry are stubbed with what a test needs; the file is a synthetic GeoTIFF on disk,
standing in for the copy in the store and for the file at a source. The ``HEAD`` at a click and the robots.txt go through
a real ``Gateway`` on a mock transport, so that the version is computed as the probe computes it.
"""

from __future__ import annotations

import asyncio
import io
import logging
import threading
import zipfile
from collections.abc import Iterator
from contextlib import asynccontextmanager, contextmanager
from dataclasses import replace
from pathlib import Path
from types import MappingProxyType

import httpx
import numpy as np
import pytest
import rasterio
from fastapi import FastAPI
from fastapi.testclient import TestClient
from rasterio.io import MemoryFile
from rasterio.shutil import copy as copy_dataset
from rasterio.transform import Affine, from_origin

from earthx.access.listed_raster_download import GridRefused
from earthx.api import listed_raster_download, listed_raster_route
from earthx.api.listed_raster_download import CROPS_ENV, HEAD_TTL_ENV, ListedDownloads, downloads_from_env
from earthx.api.listed_raster_download import copy_path as stored_copy_path
from earthx.api.listed_raster_download import router as download_router
from earthx.api.listed_raster_route import ListedRasters
from earthx.api.listed_raster_route import router as tile_router
from earthx.catalog.display import DisplayKind, DisplayRules
from earthx.catalog.display_tiles import BlockAddress
from earthx.catalog.hosts import HostLimit
from earthx.catalog.listed_raster import ListedFile, RasterLook, raster_file_version
from earthx.gateway import ReadSlots
from earthx.logging import RequestIdMiddleware
from earthx.objectstore.display import artifact_prefix
from earthx.readers.cog import AssetPath
from earthx.readers.errors import AssetRejected
from tests.s3_fixture import S3Fixture, serve

ENTRY, HOST = "entry-a", "files.example.org"
HREF = f"https://{HOST}/data/dem.tif"
ETAG, MODIFIED = '"abc"', "Tue, 01 Dec 2026 10:00:00 GMT"
BOUNDS = (7.40, 46.926, 7.464, 46.99)
RULES = DisplayRules(paid_offer=False)
LOOK = RasterLook(mode="direct", format="cog", bands=1, data_type="uint16", nodata=0.0, scale=None, offset=None,
                  unit="m", look="grey", rescale=(100.0, 900.0), colormap=None, classes=None)
FILE = ListedFile(title="Elevation", publisher="Example office", license_ref="cc-by-4.0",
                  source_url="https://portal.example.org/dataset/dem", source_bytes=None)
AOI = {"type": "Polygon", "coordinates": [[[7.41, 46.93], [7.43, 46.93], [7.43, 46.95], [7.41, 46.95], [7.41, 46.93]]]}
INSIDE_TILE = "12/2132/1441"


class _Pool:
    @asynccontextmanager
    async def connection(self) -> Iterator[object]:
        yield object()


class _Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def cog(tmp_path: Path) -> Path:
    path = tmp_path / "data.tif"
    with rasterio.open(path, "w", driver="COG", height=64, width=64, count=1, dtype="uint16", crs="EPSG:4326",
                       transform=from_origin(7.40, 46.99, 0.001, 0.001), nodata=0) as out:
        out.write(np.arange(64 * 64, dtype="uint16").reshape(1, 64, 64) + 1)
    return path


class _Source:
    """The publisher's host on a mock transport: its robots.txt and the headers of the file."""

    def __init__(self, size: int) -> None:
        self.size = size
        self.robots = "User-agent: *\nAllow: /\n"
        self.heads = 0
        self.ranges = 0
        self.head_status = 200
        self.etag = ETAG

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text=self.robots)
        if request.method == "HEAD":
            self.heads += 1
            if self.head_status != 200:
                return httpx.Response(self.head_status)
            return httpx.Response(200, headers={"ETag": self.etag, "Last-Modified": MODIFIED,
                                                "Content-Length": str(self.size)})
        self.ranges += 1
        return httpx.Response(206, content=b"I", headers={"ETag": self.etag, "Last-Modified": MODIFIED,
                                                         "Content-Range": f"bytes 0-0/{self.size}"})


def _version(size: int) -> str:
    return raster_file_version(HREF, {"etag": ETAG, "last-modified": MODIFIED}, size)


class _Rig:
    def __init__(self, cog: Path, monkeypatch: pytest.MonkeyPatch, *, crops: int = 2) -> None:
        self.source = _Source(cog.stat().st_size)
        self.block = BlockAddress(DisplayKind.RASTER, HREF, _version(self.source.size), bounds=BOUNDS, min_zoom=0,
                                  max_zoom=14, export=True)
        self.look = LOOK
        self.entry = FILE
        self.tile_slots: list[str] = []
        self.clock = _Clock()
        limits = {HOST: HostLimit(connections=4, interval_s=1.0, reason="test")}
        rasters = ListedRasters(_Pool(), MappingProxyType({}), RULES, frozenset(), None, limits, clock=self.clock,
                                resolve=lambda host, port: ("93.184.216.34",))
        self.service = ListedDownloads(rasters, crops=crops, clock=self.clock,
                                       transport=httpx.MockTransport(self.source))
        rig = self

        async def servable(conn, dataset_id, art, terms, rules, blocked):  # noqa: ANN001, ANN202
            return rig.block if dataset_id == ENTRY else ("gone" if dataset_id == "tombstone" else None)

        async def look(conn, dataset_id, version):  # noqa: ANN001, ANN202
            return rig.look

        async def servable_hosts(conn, terms, rules, blocked, *, art=None):  # noqa: ANN001, ANN202
            return frozenset({HOST})

        async def listed(conn, dataset_id, version):  # noqa: ANN001, ANN202
            return rig.entry

        def local(path: object, *_: object, **__: object) -> AssetPath:
            return AssetPath(str(cog), dataset_id="listed", item_id="", asset="data", georeferencing="as_written")

        class TileSlots(ReadSlots):
            @contextmanager
            def slot(self, host: str, address: str | None = None) -> Iterator[None]:
                rig.tile_slots.append(host)
                yield

        monkeypatch.setattr(listed_raster_route, "servable_block", servable)
        monkeypatch.setattr(listed_raster_route, "raster_look", look)
        monkeypatch.setattr(listed_raster_route, "servable_hosts", servable_hosts)
        monkeypatch.setattr(listed_raster_route, "asset_path", local)
        monkeypatch.setattr(listed_raster_route, "ReadSlots", TileSlots)
        monkeypatch.setattr(listed_raster_download, "listed_file", listed)
        monkeypatch.setattr(listed_raster_download, "asset_path", local)
        monkeypatch.setattr(listed_raster_download, "copy_path", local)
        app = FastAPI()
        app.add_middleware(RequestIdMiddleware)
        app.include_router(tile_router)
        app.include_router(download_router)
        app.state.earthx_listed_rasters = rasters
        app.state.earthx_listed_downloads = self.service
        self.client = TestClient(app)

    def offer(self, dataset_id: str = ENTRY) -> httpx.Response:
        return self.client.get(f"/rasters/{dataset_id}/download.json")

    def file(self, dataset_id: str = ENTRY) -> httpx.Response:
        return self.client.get(f"/rasters/{dataset_id}/file", follow_redirects=False)

    def crop(self, aoi: object = AOI, **body: object) -> httpx.Response:
        return self.client.post(f"/rasters/{ENTRY}/download", json={"aoi": aoi, **body})

    def as_copy(self, *, export: bool = True) -> None:
        self.look = replace(LOOK, mode="convert", format="geotiff")
        self.block = replace(self.block, export=export)


@pytest.fixture
def rig(cog: Path, monkeypatch: pytest.MonkeyPatch) -> _Rig:
    return _Rig(cog, monkeypatch)


# --- what may be downloaded ---------------------------------------------------------------------------------------


def test_a_file_in_place_offers_the_original_and_a_crop_where_the_licence_allows_an_export(rig: _Rig) -> None:
    rig.entry = replace(FILE, source_bytes=123_456)
    offer = rig.offer().json()
    assert offer == {"whole": "source", "crop": True, "bytes": 123_456, "format": "cog",
                     "crop_max_bytes": 100_000_000, "reason": None}
    assert HOST not in rig.offer().text


def test_without_an_export_a_file_in_place_still_offers_the_original_but_no_crop(rig: _Rig) -> None:
    rig.block = replace(rig.block, export=False)
    offer = rig.offer().json()
    assert offer["whole"] == "source" and offer["crop"] is False and offer["reason"] == "licence"
    assert rig.source.heads == 0, "the offer asks the source nothing"


def test_a_copy_without_an_export_offers_nothing(rig: _Rig) -> None:
    rig.as_copy(export=False)
    offer = rig.offer().json()
    assert offer["whole"] is None and offer["crop"] is False and offer["reason"] == "licence"


def test_a_crawl_delay_takes_the_crop_of_a_file_in_place_away(rig: _Rig) -> None:
    rig.source.robots = "User-agent: *\nCrawl-delay: 5\n"
    offer = rig.offer().json()
    assert offer["whole"] == "source" and offer["crop"] is False and offer["reason"] == "crawl_delay"
    assert rig.crop().status_code == 409 and rig.crop().json()["detail"] == "crawl_delay"


def test_an_unknown_or_hidden_entry_is_not_found(rig: _Rig) -> None:
    assert rig.offer("other").status_code == 404
    assert rig.file("other").status_code == 404
    assert rig.client.post("/rasters/other/download", json={"aoi": AOI}).status_code == 404
    assert rig.offer("../etc").status_code == 404
    assert rig.offer("tombstone").status_code == 410 and rig.file("tombstone").status_code == 410


# --- the original at the source -----------------------------------------------------------------------------------


def test_the_original_is_a_303_to_the_file_named_only_in_the_header(rig: _Rig) -> None:
    response = rig.file()
    assert response.status_code == 303 and response.headers["location"] == HREF
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert HOST not in response.text
    assert rig.source.heads == 1


def test_the_answer_of_the_head_is_kept_per_block_for_the_ttl(rig: _Rig) -> None:
    assert rig.file().status_code == 303
    rig.clock.now += 599
    assert rig.file().status_code == 303
    assert rig.source.heads == 1, "repeated clicks do not ask the source again"
    rig.clock.now += 2
    assert rig.file().status_code == 303
    assert rig.source.heads == 2
    rig.block = replace(rig.block, version="0" * 16)
    assert rig.file().status_code == 409, "another version of the block is asked on its own"
    assert rig.source.heads == 3


def test_a_new_version_at_the_source_is_a_409_and_writes_nothing(rig: _Rig) -> None:
    rig.source.etag = '"new"'
    response = rig.file()
    assert response.status_code == 409 and response.json() == {"detail": "source_changed"}
    assert "location" not in response.headers
    assert rig.crop().status_code == 409, "nor is a crop of a changed file made"


def test_a_server_without_head_is_asked_for_its_first_byte(rig: _Rig) -> None:
    rig.source.head_status = 405
    assert rig.file().status_code == 303
    assert rig.source.ranges == 1


def test_a_failed_head_is_a_502_and_is_not_kept(rig: _Rig) -> None:
    rig.source.head_status = 500
    assert rig.file().status_code == 502
    rig.source.head_status = 200
    assert rig.file().status_code == 303
    assert rig.source.heads >= 2


# --- through EarthX -----------------------------------------------------------------------------------------------


def test_the_whole_copy_is_a_streamed_zip_with_the_modified_notice(
    rig: _Rig, cog: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rig.as_copy()
    data = cog.read_bytes()
    monkeypatch.setattr(listed_raster_download, "_copy_size", lambda service, dataset_id, version: len(data))
    monkeypatch.setattr(listed_raster_download, "raster_copy_chunks",
                        lambda store, dataset_id, version, size: iter([data[:1000], data[1000:]]))
    rig.service.rasters.store = object()  # type: ignore[assignment]
    response = rig.file()
    assert response.status_code == 200 and response.headers["content-type"] == "application/zip"
    archive = zipfile.ZipFile(io.BytesIO(response.content))
    assert archive.read("data.tif") == data
    assert "Converted to a Cloud Optimized GeoTIFF" in archive.read("ATTRIBUTION.txt").decode()
    assert rig.source.heads == 0


def test_a_copy_without_an_export_is_refused(rig: _Rig) -> None:
    rig.as_copy(export=False)
    assert rig.file().status_code == 403
    assert rig.crop().status_code == 403


def test_a_crop_of_a_file_in_place_is_a_zip_on_its_grid(rig: _Rig) -> None:
    response = rig.crop()
    assert response.status_code == 200
    archive = zipfile.ZipFile(io.BytesIO(response.content))
    assert {"data.tif", "data_mask.tif", "aoi.geojson", "BANDS.txt", "data.qml", "ATTRIBUTION.txt"} == set(
        archive.namelist())
    assert "Cropped to the AOI from the publisher's file" in archive.read("ATTRIBUTION.txt").decode()
    assert rig.tile_slots == [], "a crop never takes a place of the tiles"


def test_a_crop_of_a_copy_says_it_was_converted(rig: _Rig) -> None:
    rig.as_copy()
    response = rig.crop(style="none")
    assert response.status_code == 200
    archive = zipfile.ZipFile(io.BytesIO(response.content))
    assert "data.qml" not in archive.namelist()
    assert "Converted to a Cloud Optimized GeoTIFF and cropped" in archive.read("ATTRIBUTION.txt").decode()
    assert rig.source.heads == 0


@pytest.mark.parametrize("aoi", [
    {"type": "LineString", "coordinates": [[7.41, 46.93], [7.42, 46.94]]},
    {"type": "Polygon", "coordinates": [[[7.41, 46.93], [7.43, 46.95], [7.43, 46.93], [7.41, 46.95], [7.41, 46.93]]]},
    {"type": "Polygon", "coordinates": []},
    "not a geometry",
])
def test_a_malformed_aoi_is_refused(rig: _Rig, aoi: object) -> None:
    assert rig.crop(aoi).status_code in (400, 422)


def test_an_aoi_beside_the_file_or_an_unknown_style_is_refused(rig: _Rig) -> None:
    beside = {"type": "Polygon", "coordinates": [[[1, 1], [2, 1], [2, 2], [1, 2], [1, 1]]]}
    assert rig.crop(beside).status_code == 400
    assert rig.crop(style="png").status_code == 400
    assert rig.client.get(f"/rasters/{ENTRY}/file", params={"style": "png"}).status_code == 400
    assert rig.client.post(f"/rasters/{ENTRY}/download", json={"aoi": AOI, "extra": 1}).status_code == 422


def test_a_crop_over_the_limit_of_its_way_is_a_413(rig: _Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(listed_raster_download, "MAX_DIRECT_CROP_BYTES", 100)
    response = rig.crop()
    assert response.status_code == 413 and "smaller AOI" in response.json()["detail"]
    rig.as_copy()
    assert rig.crop().status_code == 200, "a copy has its own, higher limit"


# --- a pool of its own: tiles never wait for a crop -----------------------------------------------------------------


@pytest.fixture
def held(monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[threading.Event, threading.Event]]:
    """Crops that stop inside their thread until released."""
    started, release = threading.Event(), threading.Event()
    real = listed_raster_download._CropWork._crop

    def hold(self, path, limit, way):  # noqa: ANN001, ANN202
        started.set()
        assert release.wait(10)
        return real(self, path, limit, way)

    monkeypatch.setattr(listed_raster_download._CropWork, "_crop", hold)
    yield started, release
    release.set()


def _in_background(call) -> tuple[threading.Thread, list[httpx.Response]]:  # noqa: ANN001
    answers: list[httpx.Response] = []
    thread = threading.Thread(target=lambda: answers.append(call()))
    thread.start()
    return thread, answers


def test_tiles_never_wait_for_a_crop(cog: Path, monkeypatch: pytest.MonkeyPatch, held) -> None:  # noqa: ANN001
    started, release = held
    rig = _Rig(cog, monkeypatch, crops=1)
    thread, answers = _in_background(rig.crop)
    assert started.wait(10)
    tile = rig.client.get(f"/rasters/{ENTRY}/{INSIDE_TILE}.png")
    assert tile.status_code == 200, "a tile is drawn while every place of the crops is held"
    assert rig.tile_slots == [HOST], "with a place of the tiles, not of the crops"
    busy = rig.crop()
    assert busy.status_code == 429 and busy.headers["retry-after"] == "30", "a second crop is refused, never queued"
    release.set()
    thread.join(10)
    assert answers[0].status_code == 200


def test_one_crop_per_host_and_address_beside_the_cap_of_the_system(
    cog: Path, monkeypatch: pytest.MonkeyPatch, held  # noqa: ANN001
) -> None:
    started, release = held
    rig = _Rig(cog, monkeypatch, crops=2)
    thread, answers = _in_background(rig.crop)
    assert started.wait(10)
    assert rig.crop().status_code == 429, "the host has its one crop"
    rig.as_copy()
    copy_thread, copy_answers = _in_background(rig.crop)
    release.set()
    thread.join(10)
    copy_thread.join(10)
    assert answers[0].status_code == 200 and copy_answers[0].status_code == 200, "a copy needs no place of the host"


def test_places_are_given_back_after_a_failed_crop(rig: _Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(self, path, limit, way):  # noqa: ANN001, ANN202
        raise rasterio.errors.RasterioIOError("cut off")

    monkeypatch.setattr(listed_raster_download._CropWork, "_crop", broken)
    for _ in range(3):
        assert rig.crop().status_code == 502
    assert rig.service._running == 0 and rig.service._hosts == set() and rig.service._addresses == set()


# --- settings and logs ----------------------------------------------------------------------------------------------


def test_the_settings_come_from_the_environment_and_a_bad_one_names_only_its_variable() -> None:
    rasters = ListedRasters(_Pool(), MappingProxyType({}), RULES, frozenset(), None, {}, instances=2)
    downloads = downloads_from_env(rasters, {CROPS_ENV: "4", HEAD_TTL_ENV: "60"})
    assert downloads.crops == 2 and downloads.head_ttl_s == 60.0, "this instance's share of the cap"
    assert downloads_from_env(rasters, {}).crops == 1 and downloads_from_env(rasters, {}).head_ttl_s == 600.0
    for name, value in ((CROPS_ENV, "0"), (CROPS_ENV, "two"), (HEAD_TTL_ENV, "-1"), (HEAD_TTL_ENV, "1e9")):
        with pytest.raises(ValueError, match=name) as raised:
            downloads_from_env(rasters, {name: value})
        assert value not in str(raised.value)


def test_no_log_line_names_the_entry_the_file_or_the_aoi(rig: _Rig, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    rig.source.head_status = 500
    rig.file()
    rig.source.head_status = 200
    rig.file()
    rig.crop()
    text = "\n".join(record.getMessage() for record in caplog.records)
    for secret in (HOST, "dem.tif", ENTRY, "46.93", ETAG.strip('"')):
        assert secret not in text


def test_a_tiler_without_the_service_answers_503(rig: _Rig) -> None:
    rig.client.app.state.earthx_listed_downloads = None
    assert rig.offer().status_code == 503 and rig.file().status_code == 503 and rig.crop().status_code == 503


def test_without_an_export_the_original_is_still_a_303(rig: _Rig) -> None:
    rig.block = replace(rig.block, export=False)
    response = rig.file()
    assert response.status_code == 303 and response.headers["location"] == HREF


@pytest.mark.parametrize("headers", [{"Content-Length": "0"}, {"Content-Length": "4096", "Content-Encoding": "gzip"}])
def test_a_head_without_a_usable_size_asks_the_first_byte_as_the_probe_does(
    rig: _Rig, monkeypatch: pytest.MonkeyPatch, headers: dict[str, str]
) -> None:
    real = rig.source.__call__

    def answer(request: httpx.Request) -> httpx.Response:
        if request.method == "HEAD":
            rig.source.heads += 1
            return httpx.Response(200, headers={"ETag": ETAG, "Last-Modified": MODIFIED, **headers})
        return real(request)

    rig.service.transport = httpx.MockTransport(answer)
    assert rig.file().status_code == 303, "the size comes from Content-Range, as in the probe"
    assert rig.source.ranges == 1


def test_a_robots_txt_that_forbids_the_file_is_a_503(rig: _Rig) -> None:
    rig.source.robots = "User-agent: *\nDisallow: /data/\n"
    assert rig.file().status_code == 503


def test_a_page_source_that_is_the_file_itself_is_not_named(rig: _Rig) -> None:
    rig.entry = replace(FILE, source_url=HREF)
    archive = zipfile.ZipFile(io.BytesIO(rig.crop().content))
    assert HOST not in archive.read("ATTRIBUTION.txt").decode()


def _large_copy(rig: _Rig, cog: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    rig.as_copy()
    data = cog.read_bytes()
    monkeypatch.setattr(listed_raster_download, "_copy_size", lambda service, dataset_id, version: 150_000_000)
    monkeypatch.setattr(listed_raster_download, "copy_zip", lambda *args, **kwargs: iter([data]))
    rig.service.rasters.store = object()  # type: ignore[assignment]


def test_a_whole_copy_over_100_mb_runs_one_at_a_time(rig: _Rig, cog: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _large_copy(rig, cog, monkeypatch)
    assert rig.service.take_large()
    busy = rig.file()
    assert busy.status_code == 429 and busy.headers["retry-after"] == "30"
    rig.service.give_large()
    assert rig.file().status_code == 200
    assert rig.file().status_code == 200, "the place came back after the stream"


def test_the_place_of_a_large_copy_comes_back_when_its_stream_never_starts(
    rig: _Rig, cog: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _large_copy(rig, cog, monkeypatch)
    async def gone_before_the_body() -> None:
        response = await listed_raster_download._whole_copy(rig.service, ENTRY, rig.block, rig.look, "none")
        assert response.status_code == 200 and not rig.service.take_large()
        sent: list[dict] = []

        async def receive() -> dict:
            return {"type": "http.disconnect"}

        async def send(message: dict) -> None:
            sent.append(message)

        await response({"type": "http", "asgi": {"spec_version": "2.3"}}, receive, send)
        assert not any(message.get("body") for message in sent), "no byte of the body was sent"

    asyncio.run(gone_before_the_body())
    assert rig.service.take_large(), "the browser went away before the body: the place came back"


def test_a_crop_cancelled_before_its_thread_started_gives_its_place_back(rig: _Rig) -> None:
    rig.service.crops = 1
    blocker = threading.Event()
    pool = rig.service.pool()
    pool.submit(blocker.wait, 10)
    assert rig.service.take_crop()

    queued = pool.submit(lambda: None)
    listed_raster_download.give_back_if_cancelled(rig.service, queued)
    assert queued.cancel()
    blocker.set()
    assert rig.service.take_crop()
    rig.service.give_crop()
    ran = pool.submit(lambda: None)
    listed_raster_download.give_back_if_cancelled(rig.service, ran)
    ran.result(5)
    assert rig.service._running == 0, "a crop that ran gives its place back itself, not twice"


def test_more_than_one_instance_warns_that_the_places_of_the_crops_are_not_shared(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A27 F10 (Otto, 23.12.2026): the places per host and address are each process's own."""
    caplog.set_level(logging.WARNING, logger="earthx.api.listed_raster_download")
    one = ListedRasters(_Pool(), MappingProxyType({}), RULES, frozenset(), None, {}, instances=1)
    downloads_from_env(one, {})
    assert caplog.records == []
    two = ListedRasters(_Pool(), MappingProxyType({}), RULES, frozenset(), None, {}, instances=2)
    downloads_from_env(two, {})
    assert len(caplog.records) == 1 and "EARTHX_SOURCE_INSTANCES" in caplog.records[0].getMessage()
    assert "only once these places are shared" in caplog.records[0].getMessage()
    caplog.clear()
    downloads_from_env(ListedRasters(_Pool(), MappingProxyType({}), RULES, frozenset(), None, {}, instances=3), {})
    assert [CROPS_ENV in record.getMessage() for record in caplog.records] == [False, True], "and the cap of the system"


def _store_copy(tmp_path: Path, transform: Affine) -> bytes:
    """A copy as A14b writes it (``raster_convert``: COG, DEFLATE, predictor 2, blocks of 512): uint8 with a colour
    table, in a metric CRS."""
    plain = tmp_path / "plain.tif"
    with rasterio.open(plain, "w", driver="GTiff", height=1500, width=1500, count=1, dtype="uint8", crs="EPSG:2056",
                       transform=transform) as out:
        out.write((np.arange(1500 * 1500).reshape(1, 1500, 1500) % 4).astype("uint8"))
        out.write_colormap(1, {0: (0, 0, 0, 255), 1: (200, 0, 0, 255), 2: (0, 200, 0, 255), 3: (0, 0, 200, 255)})
    target = tmp_path / "copy.tif"
    with rasterio.open(plain) as source:
        copy_dataset(source, target, driver="COG", COMPRESS="DEFLATE", PREDICTOR=2, BLOCKSIZE=512,
                     OVERVIEW_RESAMPLING="MODE", BIGTIFF="IF_SAFER")
    return target.read_bytes()


def _aoi_2056(left: float, bottom: float, right: float, top: float) -> dict:
    from rasterio.warp import transform_bounds
    from shapely.geometry import box, mapping

    return dict(mapping(box(*transform_bounds("EPSG:2056", "EPSG:4326", left, bottom, right, top))))


@pytest.mark.parametrize("rests", [0.0, 1e-13], ids=["north-up", "rests-of-a-full-matrix"])
def test_a_crop_of_a_copy_in_the_store_with_a_colour_table(
    rig: _Rig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, rests: float
) -> None:
    """A27 E1: the copy under ``display/`` read as the tiler reads it, a signed URL of the store through ``/vsicurl/``."""
    rig.as_copy()
    rig.look = replace(rig.look, look="colormap", data_type="uint8", nodata=None, rescale=None,
                       colormap={0: (0, 0, 0, 255), 1: (200, 0, 0, 255)})
    fixture = S3Fixture(secrets={})
    key = "/earthx/" + artifact_prefix(ENTRY, rig.block.version) + "data.tif"
    fixture.put("127.0.0.1", key, _store_copy(tmp_path, Affine(2.0, rests, 2_600_000, -rests, -2.0, 1_200_000)), None)
    monkeypatch.setattr(listed_raster_download, "copy_path", stored_copy_path)
    with serve(fixture) as port:
        monkeypatch.setattr(ListedRasters, "copy_url",
                            lambda self, dataset_id, version: f"http://127.0.0.1:{port}{key}?X-Amz-Signature=test")
        response = rig.crop(_aoi_2056(2_600_400, 1_198_400, 2_601_600, 1_199_600), style="qml")
    assert response.status_code == 200, response.text
    assert [seen for seen in fixture.seen if key in seen.path], "read from the store"
    archive = zipfile.ZipFile(io.BytesIO(response.content))
    with MemoryFile(archive.read("data.tif")) as memory, memory.open() as crop:
        assert crop.colormap(1)[3] == (0, 0, 200, 255) and crop.dtypes[0] == "uint8"
        assert crop.transform.b == 0.0 and crop.transform.a == 2.0
    assert "data.qml" in archive.namelist()


def test_a_grid_that_needs_a_warp_answers_422_with_its_code(
    rig: _Rig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rotated = tmp_path / "rotated.tif"
    with rasterio.open(rotated, "w", driver="GTiff", height=64, width=64, count=1, dtype="uint16", crs="EPSG:4326",
                       transform=Affine(0.001, 0.0002, 7.40, 0.0002, -0.001, 46.99)) as out:
        out.write(np.ones((1, 64, 64), dtype="uint16"))
    rig.as_copy()
    monkeypatch.setattr(listed_raster_download, "copy_path", lambda *_: AssetPath(
        str(rotated), dataset_id="listed", item_id="", asset="data", georeferencing="as_written"))
    response = rig.crop()
    assert response.status_code == 422 and response.json()["code"] == "rotated"


def _grid_file(tmp_path: Path, transform: Affine) -> Path:
    path = tmp_path / "grid.tif"
    with rasterio.open(path, "w", driver="GTiff", height=64, width=64, count=1, dtype="uint16", crs="EPSG:4326",
                       transform=transform) as out:
        out.write(np.ones((1, 64, 64), dtype="uint16"))
    return path


ROTATED = Affine(0.001, 0.0002, 7.40, 0.0002, -0.001, 46.99)
SOUTH_UP = Affine(0.001, 0.0, 7.40, 0.0, 0.001, 46.93)


def _opened(monkeypatch: pytest.MonkeyPatch, name: str, path: Path) -> list[str]:
    """Serve ``path`` for ``name`` (``copy_path`` or ``asset_path``) and count how often the route builds it."""
    built: list[str] = []

    def at(*_: object, **__: object) -> AssetPath:
        built.append(name)
        return AssetPath(str(path), dataset_id="listed", item_id="", asset="data", georeferencing="as_written")

    monkeypatch.setattr(listed_raster_download, name, at)
    return built


def test_a_rotated_copy_offers_the_whole_copy_and_no_crop_with_the_code(
    rig: _Rig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A27 E2 (Otto 23.12.2026): the offer names why, so the browser shows no "AOI crop"; the route stays at 422."""
    rig.as_copy()
    monkeypatch.setattr(listed_raster_download, "_copy_size", lambda service, dataset_id, version: 4_096)
    built = _opened(monkeypatch, "copy_path", _grid_file(tmp_path, ROTATED))
    offer = rig.offer().json()
    assert offer["whole"] == "copy" and offer["crop"] is False and offer["reason"] == "rotated"
    assert rig.offer().json() == offer and built == ["copy_path"], "the grid of a version is read once"
    response = rig.crop()
    assert response.status_code == 422 and response.json()["code"] == "rotated"
    assert built == ["copy_path"], "the crop answers from the grid it knows, without opening the file"


def test_a_south_up_file_in_place_offers_the_original_and_no_crop(
    rig: _Rig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    built = _opened(monkeypatch, "asset_path", _grid_file(tmp_path, SOUTH_UP))
    offer = rig.offer().json()
    assert offer["whole"] == "source" and offer["crop"] is False and offer["reason"] == "south_up"
    assert rig.source.heads == 1, "the version is checked through the gateway before the header is read"
    response = rig.crop()
    assert response.status_code == 422 and response.json()["code"] == "south_up"
    assert built == ["asset_path"] and rig.source.heads == 1, "the crop answers from what the offer read and kept"


def test_a_new_version_reads_the_grid_again(rig: _Rig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    rig.as_copy()
    monkeypatch.setattr(listed_raster_download, "_copy_size", lambda service, dataset_id, version: 4_096)
    built = _opened(monkeypatch, "copy_path", _grid_file(tmp_path, ROTATED))
    assert rig.offer().json()["reason"] == "rotated"
    rig.block = replace(rig.block, version="0123456789abcdef")
    assert rig.offer().json()["reason"] == "rotated" and built == ["copy_path", "copy_path"]


def test_a_north_up_copy_still_offers_the_crop(rig: _Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    rig.as_copy()
    monkeypatch.setattr(listed_raster_download, "_copy_size", lambda service, dataset_id, version: 4_096)
    offer = rig.offer().json()
    assert offer["whole"] == "copy" and offer["crop"] is True and offer["reason"] is None


def test_a_header_that_cannot_be_read_leaves_the_crop_offered_and_is_not_kept(
    rig: _Rig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    rig.as_copy()
    monkeypatch.setattr(listed_raster_download, "_copy_size", lambda service, dataset_id, version: 4_096)
    broken = tmp_path / "broken.tif"
    broken.write_bytes(b"not a tiff")
    built = _opened(monkeypatch, "copy_path", broken)
    with caplog.at_level(logging.WARNING):
        assert rig.offer().json()["crop"] is True
    assert rig.service.known_grid(ENTRY, rig.block.version) == (False, None)
    assert str(tmp_path) not in caplog.text and built == ["copy_path"]


def test_a_file_in_place_whose_version_changed_is_not_read_for_the_offer(
    rig: _Rig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    built = _opened(monkeypatch, "asset_path", _grid_file(tmp_path, SOUTH_UP))
    rig.source.etag = '"other"'
    offer = rig.offer().json()
    assert offer["crop"] is True and offer["reason"] is None and built == []
    assert rig.crop().status_code == 409


def test_a_robots_txt_that_forbids_the_file_keeps_the_offer_and_reads_no_header(
    rig: _Rig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    built = _opened(monkeypatch, "asset_path", _grid_file(tmp_path, SOUTH_UP))
    rig.source.robots = "User-agent: *\nDisallow: /data/\n"
    response = rig.offer()
    assert response.status_code == 200 and response.json()["whole"] == "source" and built == []


def test_an_address_refused_for_the_header_keeps_the_offer_and_is_not_kept(
    rig: _Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refused(*_: object, **__: object) -> AssetPath:
        raise AssetRejected("refused")

    monkeypatch.setattr(listed_raster_download, "asset_path", refused)
    response = rig.offer()
    assert response.status_code == 200 and response.json()["whole"] == "source" and response.json()["crop"] is True
    assert rig.service.known_grid(ENTRY, rig.block.version) == (False, None)


def test_no_header_is_read_where_no_crop_could_be_offered(
    rig: _Rig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    built = _opened(monkeypatch, "copy_path", _grid_file(tmp_path, ROTATED))
    rig.as_copy(export=False)
    assert rig.offer().json()["reason"] == "licence"
    direct = _opened(monkeypatch, "asset_path", _grid_file(tmp_path, ROTATED))
    rig.look, rig.block = LOOK, replace(rig.block, export=True)
    rig.source.robots = "User-agent: *\nCrawl-delay: 5\n"
    assert rig.offer().json()["reason"] == "crawl_delay"
    assert built == [] and direct == []


def test_a_crop_refused_by_the_header_is_kept_for_the_next_offer(
    rig: _Rig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rig.as_copy()
    monkeypatch.setattr(listed_raster_download, "_copy_size", lambda service, dataset_id, version: 4_096)
    built = _opened(monkeypatch, "copy_path", _grid_file(tmp_path, ROTATED))
    assert rig.crop().json()["code"] == "rotated"
    assert rig.offer().json()["reason"] == "rotated" and built == ["copy_path"]


def test_a_refusal_that_may_depend_on_the_aoi_is_not_kept(rig: _Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    def unusable(dataset: object, aoi: object) -> None:
        raise GridRefused("crs_unusable")

    rig.as_copy()
    monkeypatch.setattr(listed_raster_download, "plan_crop", unusable)
    assert rig.crop().json()["code"] == "crs_unusable"
    assert rig.service.known_grid(ENTRY, rig.block.version) == (False, None)


def test_offers_that_ask_at_once_share_one_read_of_the_header(rig: _Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    reads: list[str] = []
    started = threading.Event()

    def slow(service: object, dataset_id: str, block: object, policy: object) -> str:
        reads.append(dataset_id)
        started.wait(1)
        return "rotated"

    monkeypatch.setattr(listed_raster_download, "_read_grid", slow)

    async def both() -> list[str | None]:
        first = asyncio.ensure_future(rig.service.grid(ENTRY, rig.block, None))
        second = asyncio.ensure_future(rig.service.grid(ENTRY, rig.block, None))
        await asyncio.sleep(0.05)
        started.set()
        return list(await asyncio.gather(first, second))

    assert asyncio.run(both()) == ["rotated", "rotated"] and reads == [ENTRY]
    assert rig.service.known_grid(ENTRY, rig.block.version) == (True, "rotated")
