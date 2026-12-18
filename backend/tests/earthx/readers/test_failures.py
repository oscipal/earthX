"""How a failed read of a source is named (adr/0013 §5.6 and M10, plan M4-08a F1).

Two families: the classes `gateway` raises with the status attached, and the one
`RasterioIOError` GDAL raises for every cause with the status only in its text. The
second is read against a local server that answers `503`, `404`, `429` and not at
all, so a GDAL release that words the text differently breaks this test and not
the retry rule silently (adr/0013 §5.6, "Anmerkung").
"""

from __future__ import annotations

import re
import socket
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import numpy as np
import pytest
import rasterio
from rasterio.errors import RasterioIOError
from rasterio.transform import from_origin

from earthx.gateway import (
    AddressRejected,
    ResponseTooLarge,
    TooManyRedirects,
    UpstreamError,
    UpstreamTimeout,
    UpstreamUnreachable,
    UrlRejected,
    UrlTooLong,
)
from earthx.processing import failure_kind, run_failure_kind
from earthx.readers import AssetRejected, read_failure_kind, source_failure_kind
from earthx.readers.failures import READ_FAILED, SOURCE_KINDS, address_failure


class TestGatewayClasses:
    @pytest.mark.parametrize(
        ("error", "kind"),
        [
            (UpstreamTimeout("slow"), "source_timeout"),
            (UpstreamUnreachable("refused"), "source_unreachable"),
            (UpstreamError(500), "source_5xx"),
            (UpstreamError(503, "x"), "source_5xx"),
            (UpstreamError(429), "source_429"),
            # Only a read with `If-Match` gets 412: the file was replaced (adr/0029 F7).
            (UpstreamError(412), "source_changed"),
            (UpstreamError(404), "source_4xx"),
            (UpstreamError(403), "source_4xx"),
            (UpstreamError(400), "source_4xx"),
            (UrlRejected("host not allowed"), "rejected"),
            (AssetRejected("a key"), "rejected"),
            (AddressRejected("private", host="x.example.invalid"), "rejected"),
            (UrlTooLong(9000, 2048), "rejected"),
            (ResponseTooLarge(10, 5), "rejected"),
            (TooManyRedirects(5), "rejected"),
        ],
    )
    def test_each_class_has_its_name(self, error: BaseException, kind: str) -> None:
        assert source_failure_kind(error) == kind

    def test_a_timeout_is_not_taken_for_the_unreachable_class_it_derives_from(self) -> None:
        assert source_failure_kind(UpstreamTimeout("slow")) == "source_timeout"

    def test_a_redirect_status_names_nothing(self) -> None:
        assert source_failure_kind(UpstreamError(302)) is None


class TestWhatIsNotASourceFailure:
    @pytest.mark.parametrize(
        "error",
        [
            ValueError("HTTP response code: 503"),
            RuntimeError("CURL error: Operation timed out"),
            KeyError("x"),
            RasterioIOError("not recognized as a supported file format"),
            RasterioIOError("HTTP response code: 302"),
            RasterioIOError(""),
        ],
    )
    def test_any_other_error_names_nothing(self, error: BaseException) -> None:
        assert source_failure_kind(error) is None


class TestTheChain:
    def test_a_failure_wrapped_by_another_is_found_through_its_cause(self) -> None:
        try:
            try:
                raise UpstreamError(503)
            except UpstreamError as inner:
                raise RuntimeError("the store could not be read") from inner
        except RuntimeError as outer:
            assert source_failure_kind(outer) == "source_5xx"

    def test_and_through_the_context_of_an_error_raised_while_handling_it(self) -> None:
        try:
            try:
                raise UpstreamTimeout("slow")
            except UpstreamTimeout:
                raise KeyError("chunk") from None
        except KeyError as outer:
            outer.__context__ = UpstreamTimeout("slow")
            assert source_failure_kind(outer) == "source_timeout"

    def test_a_cycle_ends(self) -> None:
        first, second = RuntimeError("a"), RuntimeError("b")
        first.__cause__ = second
        second.__cause__ = first
        assert source_failure_kind(first) is None

    def test_the_nearest_failure_wins(self) -> None:
        outer = UpstreamError(404)
        outer.__cause__ = UpstreamTimeout("slow")
        assert source_failure_kind(outer) == "source_4xx"


class _Answers(BaseHTTPRequestHandler):
    """`/503/x.tif` answers 503, `/404/…` 404, `/429/…` 429, `/silent/…` not at all."""

    release = threading.Event()

    def _answer(self) -> None:
        code = self.path.split("/")[1]
        if code == "silent":
            self.release.wait(10)
            return
        self.send_response(int(code))
        self.send_header("Content-Length", "0")
        self.end_headers()

    do_GET = do_HEAD = _answer

    def log_message(self, *args: object) -> None:
        pass


@pytest.fixture
def server() -> Iterator[str]:
    _Answers.release.clear()
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Answers)
    httpd.daemon_threads = True
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{httpd.server_address[1]}"
    finally:
        _Answers.release.set()
        httpd.shutdown()
        httpd.server_close()


def _read(base: str, code: str) -> RasterioIOError:
    """The error GDAL raises, with the time limits `gateway/gdal.py` sets, shortened."""
    options = {
        "GDAL_HTTP_TIMEOUT": "1",
        "GDAL_HTTP_CONNECTTIMEOUT": "1",
        "GDAL_HTTP_MAX_RETRY": "0",
        "GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR",
        "CPL_VSIL_CURL_ALLOWED_EXTENSIONS": ".tif",
    }
    with rasterio.Env(**options), pytest.raises(RasterioIOError) as caught:
        rasterio.open(f"/vsicurl/{base}/{code}/x.tif")
    return caught.value


class TestWhatGdalSays:
    """The texts measured in adr/0013 M10, GDAL 3.12.2: same class, status only in the text."""

    @pytest.mark.parametrize(
        ("code", "kind"),
        [("503", "source_5xx"), ("500", "source_5xx"), ("404", "source_4xx"), ("429", "source_429")],
    )
    def test_the_status_in_the_text_names_the_failure(self, server: str, code: str, kind: str) -> None:
        error = _read(server, code)
        assert f"HTTP response code: {code}" in str(error)
        assert source_failure_kind(error) == kind

    def test_no_answer_is_a_timeout(self, server: str) -> None:
        error = _read(server, "silent")
        assert "timed out" in str(error)
        assert source_failure_kind(error) == "source_timeout"


def test_the_names_are_the_declared_ones() -> None:
    assert {
        "source_timeout",
        "source_5xx",
        "source_429",
        "source_4xx",
        "source_changed",
        "source_unreachable",
        "source_georeference",
        "rejected",
    } == SOURCE_KINDS


class TestTheTransportErrorsOfGdal:
    """The errors libcurl reports through GDAL are the source not answering (a retry can help), not an unknown failure."""

    @pytest.mark.parametrize(
        "text",
        [
            "CURL error: Connection reset by peer",
            "CURL error: SSL connect error",
            "CURL error: Could not resolve host: bucket.example.invalid",
            "CURL error: Recv failure: Connection reset by peer",
            "HTTP response code on https://bucket.example.invalid/a.tif: 0",
            "HTTP response code: 0",
        ],
    )
    def test_they_are_source_unreachable(self, text: str) -> None:
        from earthx.readers import source_failure_kind

        assert source_failure_kind(RasterioIOError(text)) == "source_unreachable"

    def test_a_timeout_and_a_status_keep_their_own_names(self) -> None:
        from earthx.readers import source_failure_kind

        assert source_failure_kind(RasterioIOError("CURL error: Operation timed out after 30000 ms")) == "source_timeout"
        assert source_failure_kind(RasterioIOError("HTTP response code: 503")) == "source_5xx"

    @pytest.mark.parametrize("text", ["not recognized as a supported file format", "HTTP response code: 302", "no such file"])
    def test_a_file_problem_is_not_the_source_not_answering(self, text: str) -> None:
        from earthx.readers import source_failure_kind

        assert source_failure_kind(RasterioIOError(text)) is None


class TestWhatTheAddressMakesOfIt:
    """Takt je Adresse §3.4: what tells of the server counts for its address, what tells of one site or of nothing sent
    neither counts nor resets, any other answer resets (M6-26, the raster copy through GDAL)."""

    @pytest.mark.parametrize(
        ("error", "expected"),
        [
            (RasterioIOError("CURL error: Failed to connect to x port 443: Connection refused"), True),
            (RasterioIOError("CURL error: Operation timed out after 30000 ms"), True),
            (RasterioIOError("CURL error: Connection reset by peer"), True),
            (RasterioIOError("HTTP response code: 429"), True),
            (RasterioIOError("HTTP response code: 503"), True),
            (RasterioIOError("HTTP response code: 500"), None),
            (RasterioIOError("HTTP response code: 404"), False),
            (RasterioIOError("HTTP response code: 403"), False),
            (RasterioIOError("CURL error: SSL connect error"), None),
            (RasterioIOError("CURL error: Could not resolve host: bucket.example.invalid"), None),
            (RasterioIOError("Read failed. See previous exception for details."), None),
            (RasterioIOError("not recognized as a supported file format"), False),
            (UpstreamTimeout("slow"), True),
            (UpstreamUnreachable("refused"), True),
            (UpstreamError(502), True),
            (UpstreamError(500), None),
            (UpstreamError(404), False),
            (UrlRejected("x"), None),
            (ValueError("not the source's fault"), False),
        ],
    )
    def test_each_end(self, error: BaseException, expected: bool | None) -> None:
        assert address_failure(error) is expected

    def test_a_failed_tls_handshake_through_the_gateway_is_one_site_s(self) -> None:
        import ssl

        error = UpstreamUnreachable("tls")
        error.__cause__ = ssl.SSLError("handshake")
        assert address_failure(error) is None


class TestRetryAfter:
    def test_it_reads_the_seconds_a_failure_carries_even_from_its_cause(self) -> None:
        from earthx.readers import retry_after

        inner = RuntimeError("slow down")
        inner.retry_after = 7  # type: ignore[attr-defined]
        try:
            raise ValueError("outer") from inner
        except ValueError as outer:
            assert retry_after(outer) == 7.0

    def test_it_is_capped_and_ignores_what_is_no_wait(self) -> None:
        from earthx.readers import retry_after
        from earthx.readers.failures import RETRY_AFTER_CAP_S

        for value, expected in ((86_400, RETRY_AFTER_CAP_S), (-1, None), (True, None), ("7", None)):
            error = RuntimeError("x")
            error.retry_after = value  # type: ignore[attr-defined]
            assert retry_after(error) == expected
        assert retry_after(RuntimeError("no header")) is None


class TestAReadThatBreaksMidWay:
    """M6-36: a block that cannot be read after the file was opened carries no cause GDAL hands on.

    A local run once ended `unknown` after 13 192 s against a limit of 600 s; its connections had broken while the
    machine slept. The name `source_read_failed` says that a read failed in the middle, which `unknown` does not.
    """

    TEXT = "Read failed. See previous exception for details."

    def test_it_is_named_by_the_text_of_rasterio(self) -> None:
        assert read_failure_kind(RasterioIOError(self.TEXT)) == READ_FAILED == "source_read_failed"
        assert run_failure_kind(RasterioIOError(self.TEXT)) == "source_read_failed"

    def test_it_is_found_through_the_error_that_wraps_it(self) -> None:
        try:
            try:
                raise RasterioIOError(self.TEXT)
            except RasterioIOError as inner:
                raise RuntimeError("a step of the run") from inner
        except RuntimeError as outer:
            assert run_failure_kind(outer) == "source_read_failed"

    def test_a_cause_that_has_a_name_keeps_it(self) -> None:
        error = RasterioIOError(self.TEXT)
        error.__cause__ = RasterioIOError("HTTP response code: 503")
        assert run_failure_kind(error) == "source_5xx"
        assert run_failure_kind(RasterioIOError("CURL error: Operation timed out")) == "source_timeout"

    def test_only_the_child_of_a_run_names_it(self) -> None:
        # The pyramid build, the raster copy and the vector import keep what they have: for the last two `unknown` is a
        # code they repeat, a name they do not know would end the repetition.
        assert source_failure_kind(RasterioIOError(self.TEXT)) is None
        assert failure_kind(RasterioIOError(self.TEXT)) == "unknown"
        assert READ_FAILED not in SOURCE_KINDS

    @pytest.mark.parametrize(
        "error",
        [
            RasterioIOError("not recognized as a supported file format"),
            RasterioIOError("Write failed. See previous exception for details."),
            RasterioIOError(""),
            RuntimeError(TEXT),
            ValueError("Read failed"),
        ],
    )
    def test_nothing_else_is_taken_for_it(self, error: BaseException) -> None:
        assert read_failure_kind(error) is None
        assert run_failure_kind(error) == "unknown"

    @pytest.fixture
    def breaking_url(self, tmp_path: Path) -> Iterator[str]:
        """A tiled GeoTIFF whose header is served whole and whose data connections reset after ten bytes."""
        path = tmp_path / "x.tif"
        with rasterio.open(
            path, "w", driver="GTiff", width=1024, height=1024, count=1, dtype="uint8", tiled=True, blockxsize=256,
            blockysize=256, crs="EPSG:4326", transform=from_origin(0, 1, 0.001, 0.001),
        ) as target:  # fmt: skip
            target.write((np.arange(1024 * 1024, dtype="uint32") % 251).astype("uint8").reshape(1, 1024, 1024))
        blob = path.read_bytes()
        header = 20_000

        class Breaks(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def do_HEAD(self) -> None:
                self.send_response(200)
                self.send_header("Content-Length", str(len(blob)))
                self.send_header("Accept-Ranges", "bytes")
                self.end_headers()

            def do_GET(self) -> None:
                found = re.match(r"bytes=(\d+)-(\d*)", self.headers.get("Range") or "")
                first = int(found[1]) if found else 0
                last = min(int(found[2]) if found and found[2] else len(blob) - 1, len(blob) - 1)
                self.send_response(206)
                self.send_header("Content-Range", f"bytes {first}-{last}/{len(blob)}")
                self.send_header("Content-Length", str(last - first + 1))
                self.end_headers()
                if first < header:
                    self.wfile.write(blob[first : last + 1])
                    return
                self.wfile.write(blob[first : first + 10])
                self.wfile.flush()
                self.connection.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, b"\x01\x00\x00\x00\x00\x00\x00\x00")
                self.connection.close()
                self.close_connection = True

            def log_message(self, *args: object) -> None:
                pass

        httpd = ThreadingHTTPServer(("127.0.0.1", 0), Breaks)
        httpd.daemon_threads = True
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        try:
            yield f"/vsicurl/http://127.0.0.1:{httpd.server_address[1]}/x.tif"
        finally:
            httpd.shutdown()
            httpd.server_close()

    def test_a_connection_that_breaks_while_a_block_is_read_is_named(self, breaking_url: str) -> None:
        options = {
            "GDAL_HTTP_TIMEOUT": "2",
            "GDAL_HTTP_CONNECTTIMEOUT": "2",
            "GDAL_HTTP_MAX_RETRY": "0",
            "GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR",
            "CPL_VSIL_CURL_ALLOWED_EXTENSIONS": ".tif",
            "VSI_CACHE": False,
            "CPL_VSIL_CURL_CHUNK_SIZE": 16384,
        }
        with rasterio.Env(**options), rasterio.open(breaking_url) as source, pytest.raises(RasterioIOError) as caught:
            source.read(1, window=((600, 800), (600, 800)))
        assert self.TEXT in str(caught.value), "GDAL words it differently: look at the text again (readers/failures.py)"
        assert source_failure_kind(caught.value) is None
        assert run_failure_kind(caught.value) == "source_read_failed"
