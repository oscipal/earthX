"""GDAL forgets a file whose source says ``Cache-Control: no-cache``; the tile route of a raster read in place does not
let it (QS-6; plan ``qs6-kopf-direkter-cogs.md`` §1.3, §2.1).

A range server on the loopback address counts every request it gets, GDAL does its own sockets. The file is read the way
the tiler reads a tile: opened afresh for each. Every test reads its own URL, so nothing an earlier test cached can answer.
"""

from __future__ import annotations

import logging
import re
import threading
import uuid
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin
from rasterio.windows import Window

from earthx.gateway import Policy
from earthx.gateway.gdal import (
    HONOR_CACHE_CONTROL,
    TILER_CURL_CACHE_BYTES,
    TILER_CURL_CACHE_ENV,
    DownloadCounter,
    count_downloads,
    counting_gdal_lines,
    crop_gdal_options,
    gdal_options,
    listed_raster_gdal_options,
    tile_gdal_options,
    tiler_curl_cache_bytes,
)
from earthx.readers.cog import AssetPath
from earthx.readers.source_versions import SourceVersions

POLICY = Policy(allowed_hosts=frozenset())
WINDOW = Window(0, 0, 256, 256)


class CountingServer:
    """One file, ``Range`` requests, an optional ``Cache-Control`` on each answer; counts requests by method."""

    def __init__(self, data: bytes, cache_control: str | None) -> None:
        self.data, self.cache_control = data, cache_control
        self.requests: list[str] = []
        self._lock = threading.Lock()
        owner = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args: object) -> None:
                pass

            def _send(self, status: int, start: int, end: int) -> None:
                self.send_response(status)
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Content-Length", str(end - start))
                if owner.cache_control is not None:
                    self.send_header("Cache-Control", owner.cache_control)
                if status == 206:
                    self.send_header("Content-Range", f"bytes {start}-{end - 1}/{len(owner.data)}")
                self.end_headers()

            def do_HEAD(self) -> None:
                with owner._lock:
                    owner.requests.append("HEAD")
                self._send(200, 0, len(owner.data))

            def do_GET(self) -> None:
                found = re.fullmatch(r"bytes=(\d+)-(\d*)", self.headers.get("Range", ""))
                start = int(found.group(1)) if found else 0
                end = min(int(found.group(2) or len(owner.data) - 1) + 1, len(owner.data)) if found else len(owner.data)
                with owner._lock:
                    owner.requests.append("GET")
                self._send(206 if found else 200, start, end)
                self.wfile.write(owner.data[start:end])

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.httpd.daemon_threads = True
        self.path = f"{uuid.uuid4().hex}.tif"
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    @property
    def address(self) -> str:
        return f"http://127.0.0.1:{self.httpd.server_address[1]}/{self.path}"

    @property
    def vsicurl_path(self) -> str:
        return f"/vsicurl/{self.address}"

    @property
    def count(self) -> int:
        with self._lock:
            return len(self.requests)


@pytest.fixture(scope="module")
def cog_bytes(tmp_path_factory: pytest.TempPathFactory) -> bytes:
    path: Path = tmp_path_factory.mktemp("cog") / "data.tif"
    noise = np.random.default_rng(3).integers(0, 65535, size=(512, 512), dtype=np.uint16)
    with rasterio.open(path, "w", driver="COG", width=512, height=512, count=1, dtype="uint16", crs="EPSG:32632",
                       transform=from_origin(500000.0, 5000000.0, 10.0, 10.0), blocksize=256, compress="deflate") as out:
        out.write(noise, 1)
    return path.read_bytes()


def _serve(cog_bytes: bytes, cache_control: str | None) -> Iterator[CountingServer]:
    served = CountingServer(cog_bytes, cache_control)
    served.thread.start()
    try:
        yield served
    finally:
        served.httpd.shutdown()
        served.httpd.server_close()
        served.thread.join(timeout=5)


@pytest.fixture
def no_cache_server(cog_bytes: bytes) -> Iterator[CountingServer]:
    yield from _serve(cog_bytes, "no-cache")


@pytest.fixture
def plain_server(cog_bytes: bytes) -> Iterator[CountingServer]:
    yield from _serve(cog_bytes, None)


def _tile(server: CountingServer, options: dict[str, str]) -> int:
    """The requests of one tile: the file opened afresh, a window read, the file closed."""
    before = server.count
    with rasterio.Env(**options), rasterio.open(server.vsicurl_path) as src:
        src.read(1, window=WINDOW)
    return server.count - before


def test_a_source_that_says_no_cache_is_asked_again_for_each_tile(no_cache_server: CountingServer) -> None:
    options = tile_gdal_options(POLICY)
    assert _tile(no_cache_server, options) > 0
    assert _tile(no_cache_server, options) > 0, "GDAL dropped the size and the ranges when it closed the file"


def test_the_option_keeps_the_header_and_the_ranges_across_tiles(no_cache_server: CountingServer) -> None:
    options = listed_raster_gdal_options(POLICY, ignore_no_cache=True)
    assert _tile(no_cache_server, options) > 0
    assert _tile(no_cache_server, options) == 0
    assert _tile(no_cache_server, options) == 0


def test_a_source_without_the_header_needs_no_option(plain_server: CountingServer) -> None:
    options = tile_gdal_options(POLICY)
    assert _tile(plain_server, options) > 0 and _tile(plain_server, options) == 0


@pytest.mark.parametrize("value", ["no-cache, no-store", "no-store", "max-age=0", "private"])
def test_only_the_value_no_cache_makes_gdal_forget(cog_bytes: bytes, value: str) -> None:
    for served in _serve(cog_bytes, value):
        options = tile_gdal_options(POLICY)
        assert _tile(served, options) > 0 and _tile(served, options) == 0


def test_the_option_holds_only_in_the_thread_that_sets_it(no_cache_server: CountingServer) -> None:
    """``rasterio.Env`` sets options for the thread when it is not the main one: a copy or a full entry read in another
    thread of the same process still honours ``no-cache``."""
    from concurrent.futures import ThreadPoolExecutor

    ignoring = listed_raster_gdal_options(POLICY, ignore_no_cache=True)
    plain = tile_gdal_options(POLICY)
    with ThreadPoolExecutor(2) as pool:
        assert pool.submit(_tile, no_cache_server, plain).result() > 0
        assert pool.submit(_tile, no_cache_server, plain).result() > 0, "a thread without the option asks again"
        assert pool.submit(_tile, no_cache_server, ignoring).result() > 0
        assert pool.submit(_tile, no_cache_server, ignoring).result() == 0, "a thread with it keeps what it read"


def test_without_the_option_nothing_else_changes() -> None:
    assert listed_raster_gdal_options(POLICY, ignore_no_cache=False) == tile_gdal_options(POLICY)
    on = listed_raster_gdal_options(POLICY, ignore_no_cache=True)
    assert on.pop(HONOR_CACHE_CONTROL) == "NO" and on == tile_gdal_options(POLICY)


def test_no_other_way_ignores_the_header() -> None:
    for options in (gdal_options(POLICY), tile_gdal_options(POLICY), crop_gdal_options(POLICY)):
        assert HONOR_CACHE_CONTROL not in options


def test_a_new_version_of_the_block_reads_a_replaced_file_anew(cog_bytes: bytes) -> None:
    """The memory clears the address when the block names another version: the new file is not read with the old header."""
    for served in _serve(cog_bytes, "no-cache"):
        options = listed_raster_gdal_options(POLICY, ignore_no_cache=True)
        versions = SourceVersions()
        path = AssetPath(served.vsicurl_path, dataset_id="listed", item_id="", asset="data")
        assert versions.prepare(path, "abcd1234") == "new" and _tile(served, options) > 0
        assert versions.prepare(path, "abcd1234") == "hit" and _tile(served, options) == 0
        assert versions.prepare(path, "beef5678") == "changed"
        assert _tile(served, options) > 0, "GDAL's memory of the address was cleared"
        assert versions.prepare(path, "beef5678") == "hit" and _tile(served, options) == 0


# --- the size of GDAL's cache and what the counter reads ----------------------------------------------------------


def test_the_size_of_the_cache_is_256_mb_unless_the_environment_says_more_or_less() -> None:
    assert tiler_curl_cache_bytes({}) == TILER_CURL_CACHE_BYTES == 256 * 1024 * 1024
    assert tiler_curl_cache_bytes({TILER_CURL_CACHE_ENV: "512"}) == 512 * 1024 * 1024
    assert tiler_curl_cache_bytes({TILER_CURL_CACHE_ENV: " "}) == TILER_CURL_CACHE_BYTES


@pytest.mark.parametrize("value", ["0", "15", "4097", "-1", "big", "1.5", "256MB"])
def test_a_bad_cache_size_stops_the_start_and_names_the_variable(value: str) -> None:
    with pytest.raises(ValueError, match=TILER_CURL_CACHE_ENV) as raised:
        tiler_curl_cache_bytes({TILER_CURL_CACHE_ENV: value})
    assert str(raised.value).startswith(f"{TILER_CURL_CACHE_ENV}:")
    assert not value.isalpha() or value not in str(raised.value), "words of the value do not come back"


def test_the_profiles_of_the_tiler_take_the_size_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(TILER_CURL_CACHE_ENV, "64")
    for options in (tile_gdal_options(POLICY), crop_gdal_options(POLICY)):
        assert options["CPL_VSIL_CURL_CACHE_SIZE"] == str(64 * 1024 * 1024)


HEADER = "CPLE_None in CURL_INFO_HEADER_IN: Cache-Control: no-cache\r"


def test_the_counter_keeps_that_a_source_said_no_cache_and_not_the_line() -> None:
    counter = DownloadCounter()
    assert counter.no_cache is False
    for message in ("CPLE_None in CURL_INFO_HEADER_IN: Cache-Control: max-age=60\r",
                    "CPLE_None in CURL_INFO_HEADER_IN: Cache-Control: no-cache, no-store\r",
                    "CPLE_None in CURL_INFO_HEADER_OUT: Cache-Control: no-cache\r"):
        counter.handle(logging.makeLogRecord({"msg": message}))
    assert counter.no_cache is False, "GDAL acts only on the exact value, and only on a header it received"
    counter.handle(logging.makeLogRecord({"msg": HEADER}))
    assert counter.no_cache is True and counter.requests == 0
    counter.take()
    assert counter.no_cache is False


def test_the_counter_splits_the_requests_into_size_and_ranges() -> None:
    messages = ["VSICURL: GetFileSize(https://x.example.org/f.tif)=1000  response_code=200",
                "VSICURL: Downloading 0-16383 (https://x.example.org/f.tif)...",
                "VSICURL: Got response_code=206",
                "VSICURL: Downloading 20000-30000 (https://x.example.org/f.tif)...",
                "VSICURL: Got response_code=206"]
    counter = DownloadCounter()
    for message in messages:
        counter.handle(logging.makeLogRecord({"msg": message}))
    assert (counter.requests, counter.size_requests) == (3, 1)
    assert count_downloads(messages)[0] == 3


def test_a_real_read_names_its_size_requests_and_the_header(no_cache_server: CountingServer) -> None:
    options = {**listed_raster_gdal_options(POLICY, ignore_no_cache=True), "CPL_DEBUG": "ON", "CPL_CURL_VERBOSE": "YES"}
    with rasterio.Env(**options), counting_gdal_lines() as counter, rasterio.open(no_cache_server.vsicurl_path) as src:
        src.read(1, window=WINDOW)
    assert counter.no_cache is True
    assert 0 < counter.size_requests < counter.requests
