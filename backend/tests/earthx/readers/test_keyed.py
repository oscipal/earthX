"""Reads with a user's key through the opener over ``gateway`` (M5-46 plan §3.3, §6; adr/0034 T7, T8)."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import threading
import traceback
from pathlib import Path

import numpy
import pytest
import rasterio
from rasterio import _vsiopener
from rasterio.windows import Window

from earthx.gateway import UpstreamError
from earthx.readers import keyed
from earthx.readers.credential import Credential
from earthx.readers.keyed import KeyedReadFailed, keyed_dataset
from tests.canaries import found_in
from tests.earthx.readers.keyed_support import FOREIGN, KEY_HOST, PROVIDER, REGION, gateway_on_loop, random_cog
from tests.earthx.readers.mini_cog import build_mini_cog
from tests.s3_fixture import S3Fixture

KEY_A = "AKIAFANGWERTFADENA01"
SECRET_A = "fangwert/faden-a+secret00000000000000000"
KEY_B = "AKIAFANGWERTFADENB01"
SECRET_B = "fangwert/faden-b+secret00000000000000000"
CANARIES = (KEY_A, SECRET_A, KEY_B, SECRET_B)
PATH_A = "/bucket/a/scene.tif"
PATH_B = "/bucket/b/scene.tif"
SHARED = "/bucket/shared/scene.tif"


@pytest.fixture(scope="module")
def cog(tmp_path_factory: pytest.TempPathFactory) -> bytes:
    return build_mini_cog(tmp_path_factory.mktemp("keyed") / "mini.tif").read_bytes()


@pytest.fixture
def fixture(cog: bytes) -> S3Fixture:
    s3 = S3Fixture(secrets={KEY_A: SECRET_A, KEY_B: SECRET_B}, message=f"refused {KEY_A} {SECRET_A} {KEY_B} {SECRET_B}")
    s3.put(KEY_HOST, PATH_A, cog, KEY_A)
    s3.put(KEY_HOST, PATH_B, cog, KEY_B)
    s3.put(KEY_HOST, SHARED, cog, KEY_A, KEY_B)
    return s3


def _url(path: str) -> str:
    return f"https://{KEY_HOST}{path}"


def _credential(key: str = KEY_A, secret: str = SECRET_A) -> Credential:
    return Credential(PROVIDER, "s3", {"access_key_id": key, "secret_access_key": secret})


def _expected(cog: bytes, window: Window | None = None) -> numpy.ndarray:
    with rasterio.MemoryFile(cog) as memory, memory.open() as dataset:
        return dataset.read(window=window)


def _leaks(error: BaseException) -> list[str]:
    seen: list[BaseException] = []
    pending: list[BaseException | None] = [error]
    while pending:
        current = pending.pop()
        if current is None or any(current is other for other in seen):
            continue
        seen.append(current)
        pending += [current.__cause__, current.__context__]
    text = "".join(traceback.format_exception(error)) + "".join(f"{e!r} {vars(e)}" for e in seen)
    return found_in(text, CANARIES)


def test_a_keyed_read_reads_the_file_and_every_request_is_signed(fixture: S3Fixture, cog: bytes) -> None:
    with gateway_on_loop(fixture.transport()) as (gateway, loop):
        with keyed_dataset(_url(PATH_A), _credential(), region=REGION, gateway=gateway, loop=loop) as dataset:
            assert KEY_HOST not in dataset.name and "bucket" not in dataset.name
            data = dataset.read()
            window = dataset.read(window=Window(16, 16, 32, 32))
    assert numpy.array_equal(data, _expected(cog))
    assert numpy.array_equal(window, _expected(cog, Window(16, 16, 32, 32)))
    assert fixture.seen and all(seen.key_id == KEY_A and seen.status == 206 for seen in fixture.seen)
    assert {seen.host for seen in fixture.seen} == {KEY_HOST}


def test_gdal_hands_its_blocks_over_together(fixture: S3Fixture, monkeypatch: pytest.MonkeyPatch) -> None:
    """G1: the opener is a MultiByteRangeResourceContainer, so GDAL calls ``get_byte_ranges`` for several blocks."""
    calls: list[int] = []
    original = keyed._KeyedFile.get_byte_ranges

    def counted(self: keyed._KeyedFile, offsets: list[int], sizes: list[int]) -> list[bytes]:
        calls.append(len(offsets))
        return original(self, offsets, sizes)

    monkeypatch.setattr(keyed._KeyedFile, "get_byte_ranges", counted)
    wide = random_cog(1024, 128)
    fixture.put(KEY_HOST, "/bucket/a/wide.tif", wide, KEY_A)
    window = Window(0, 0, 384, 384)  # three blocks of three rows: three ranges, apart in the file
    with gateway_on_loop(fixture.transport()) as (gateway, loop):
        with keyed_dataset(_url("/bucket/a/wide.tif"), _credential(), region=REGION, gateway=gateway, loop=loop) as ds:
            data = ds.read(1, window=window)
    assert calls and max(calls) > 1
    assert numpy.array_equal(data, _expected(wide, window)[0])
    # Size, header, then the rows: fewer requests than the nine blocks.
    assert len(fixture.requests_to(KEY_HOST)) < 9


def test_ranges_close_together_go_as_one_request(fixture: S3Fixture) -> None:
    file = keyed._KeyedFile(_RecordingFetch(), size=100_000)
    pieces = file.get_byte_ranges([0, 100, 50_000, 10], [10, 10, 5, 0])
    assert pieces == [bytes(range(10)), bytes(range(100, 110)), _bytes(50_000, 5), b""]
    assert file._fetch.spans == [[(0, 109), (50_000, 50_004)]]  # type: ignore[attr-defined]


def _bytes(start: int, size: int) -> bytes:
    return bytes(value % 256 for value in range(start, start + size))


class _RecordingFetch:
    def __init__(self) -> None:
        self.spans: list[list[tuple[int, int]]] = []
        self.failure = None

    def wait(self, value: object) -> object:
        return value

    def ranges(self, spans: list[tuple[int, int]]) -> list[bytes]:
        self.spans.append(spans)
        return [_bytes(start, end - start + 1) for start, end in spans]


def test_t7_two_threads_two_keys(fixture: S3Fixture, cog: bytes, caplog: pytest.LogCaptureFixture) -> None:
    """adr/0034 T7: two users read at once, each with its own key; no key reaches the other's read or message."""
    caplog.set_level(logging.DEBUG)
    logging.getLogger("rasterio").setLevel(logging.DEBUG)
    outcome: dict[str, object] = {}
    start = threading.Barrier(2)

    def user(name: str, own: str, credential: Credential) -> None:
        start.wait()
        try:
            for _ in range(5):
                for path in (own, SHARED):
                    with keyed_dataset(_url(path), credential, region=REGION, gateway=gateway, loop=loop) as dataset:
                        assert numpy.array_equal(dataset.read(), _expected(cog))
            unknown = _credential("AKIAUNBEKANNT0000001", "fangwert-unbekannt-0000")
            with keyed_dataset(_url(own), unknown, region=REGION, gateway=gateway, loop=loop):
                pass
        except KeyedReadFailed as error:
            outcome[name] = error
        except BaseException as error:  # noqa: BLE001 - reported below
            outcome[name] = error

    with gateway_on_loop(fixture.transport()) as (gateway, loop):
        threads = [
            threading.Thread(target=user, args=("a", PATH_A, _credential(KEY_A, SECRET_A))),
            threading.Thread(target=user, args=("b", PATH_B, _credential(KEY_B, SECRET_B))),
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=60)

    for name in ("a", "b"):
        error = outcome[name]
        # A key the fixture does not know: InvalidAccessKeyId, named apart since M5-48.
        assert isinstance(error, KeyedReadFailed) and error.kind == "credential_unknown", (name, error)
        assert not _leaks(error)
    by_path = {
        path: {seen.key_id for seen in fixture.seen if seen.path == path and seen.status == 206}
        for path in (PATH_A, PATH_B, SHARED)
    }
    assert by_path == {PATH_A: {KEY_A}, PATH_B: {KEY_B}, SHARED: {KEY_A, KEY_B}}
    assert not [seen for seen in fixture.seen if seen.status == 403 and seen.key_id in {KEY_A, KEY_B}]
    assert not found_in("\n".join(f"{r.getMessage()} {vars(r)}" for r in caplog.records), CANARIES)
    with rasterio.Env() as env:
        assert not found_in(repr(env.options) + repr(rasterio.env.getenv()), CANARIES)
    assert not _vsiopener._OPENER_REGISTRY.get({})


def test_t7_nothing_stays_for_a_read_without_the_key(fixture: S3Fixture, cog: bytes) -> None:
    with gateway_on_loop(fixture.transport()) as (gateway, loop):
        with keyed_dataset(_url(PATH_A), _credential(), region=REGION, gateway=gateway, loop=loop) as dataset:
            dataset.read()
        with pytest.raises(UpstreamError) as caught:
            asyncio.run_coroutine_threadsafe(gateway.get(_url(PATH_A), headers={"Range": "bytes=0-0"}), loop).result()
        with pytest.raises(KeyedReadFailed) as other:
            with keyed_dataset(_url(PATH_A), _credential(KEY_B, SECRET_B), region=REGION, gateway=gateway, loop=loop):
                pass
    assert (caught.value.status_code, caught.value.code) == (403, "AccessDenied")
    assert other.value.kind == "source_4xx"
    assert fixture.seen[-1].key_id == KEY_B


@pytest.mark.parametrize("status", [301, 302, 307])
@pytest.mark.parametrize("target", [f"https://{FOREIGN}/bucket/a/scene.tif", f"https://{KEY_HOST}/bucket/public.tif"])
def test_t8_a_redirect_is_followed_without_the_key_and_not_used(fixture: S3Fixture, status: int, target: str) -> None:
    fixture.answers[PATH_A] = (status, {"location": target}, b"")
    fixture.hosts[FOREIGN] = (206, {"content-range": "bytes 0-0/10"}, b"x")
    fixture.put(KEY_HOST, "/bucket/public.tif", b"0123456789", None)
    with gateway_on_loop(fixture.transport()) as (gateway, loop):
        with pytest.raises(KeyedReadFailed) as caught:
            with keyed_dataset(_url(PATH_A), _credential(), region=REGION, gateway=gateway, loop=loop):
                pass
    assert caught.value.kind == "redirected" and not _leaks(caught.value)
    first, *after = fixture.seen
    assert first.key_id == KEY_A and after
    assert all("authorization" not in seen.headers and "x-amz-date" not in seen.headers for seen in after)


def test_t8_an_s3_endpoint_redirect_leaves_nothing_behind(fixture: S3Fixture, cog: bytes) -> None:
    """The answer that moves ``/vsis3/`` to a foreign host for the whole process (plan §2) moves nothing here."""
    xml = f"<Error><Code>PermanentRedirect</Code><Endpoint>{FOREIGN}</Endpoint><Message>{SECRET_A}</Message></Error>"
    fixture.answers[PATH_A] = (301, {"content-type": "application/xml"}, xml.encode())
    with gateway_on_loop(fixture.transport()) as (gateway, loop):
        with pytest.raises(KeyedReadFailed) as caught:
            with keyed_dataset(_url(PATH_A), _credential(), region=REGION, gateway=gateway, loop=loop):
                pass
        with keyed_dataset(_url(SHARED), _credential(), region=REGION, gateway=gateway, loop=loop) as dataset:
            assert numpy.array_equal(dataset.read(), _expected(cog))
    assert caught.value.kind == "source_4xx" or caught.value.kind == "unreadable"
    assert not _leaks(caught.value)
    assert {seen.host for seen in fixture.seen} == {KEY_HOST}


@pytest.mark.parametrize(
    ("answer", "kind"),
    [
        # M5-48 §2.6: a key the provider does not know (yet) is named apart, a run tries it once more.
        ((403, {}, b"<Error><Code>InvalidAccessKeyId</Code></Error>"), "credential_unknown"),
        ((403, {}, b"<Error><Code>SignatureDoesNotMatch</Code></Error>"), "credential_rejected"),
        ((403, {}, b"<Error><Code>AccessDenied</Code></Error>"), "source_4xx"),
        ((404, {}, b"<Error><Code>NoSuchKey</Code></Error>"), "source_4xx"),
        ((429, {}, b""), "source_429"),
        ((500, {}, b""), "source_5xx"),
        ((503, {}, b""), "source_5xx"),
        ((200, {}, b"whole file"), "range_ignored"),
        ((206, {"content-range": "bytes 0-0/abc"}, b"x"), "range_ignored"),
        ((206, {"content-range": "bytes 5-5/10"}, b"x"), "range_ignored"),
        ((206, {}, b"x"), "range_ignored"),
    ],
)
def test_a_failed_open_names_its_kind_and_nothing_else(
    fixture: S3Fixture, answer: tuple[int, dict[str, str], bytes], kind: str, capfd: pytest.CaptureFixture[str]
) -> None:
    status, headers, body = answer
    fixture.answers[PATH_A] = (
        status,
        headers,
        body.replace(b"</Code>", f"</Code><Message>{SECRET_A}</Message>".encode()),
    )
    with gateway_on_loop(fixture.transport()) as (gateway, loop):
        with pytest.raises(KeyedReadFailed) as caught:
            with keyed_dataset(_url(PATH_A), _credential(), region=REGION, gateway=gateway, loop=loop):
                pass
    assert caught.value.kind == kind
    assert str(caught.value) == f"read with a key failed: {kind}"
    assert not _leaks(caught.value)
    assert not found_in("".join(capfd.readouterr()), CANARIES)


class _FailAfter:
    """Lets the first ``count`` answers of a path through, then refuses the key."""

    def __init__(self, fixture: S3Fixture, count: int) -> None:
        self.fixture, self.count = fixture, count

    def __call__(self, method: str, host: str, raw_path: str, headers: dict[str, str]) -> tuple[int, dict, bytes]:
        if self.count <= 0:
            body = f"<Error><Code>SignatureDoesNotMatch</Code><Message>{SECRET_A}</Message></Error>".encode()
            return 403, {}, body
        self.count -= 1
        return S3Fixture.answer(self.fixture, method, host, raw_path, headers)


def test_a_key_rejected_while_blocks_are_read(
    fixture: S3Fixture,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The key is deleted at the provider between the header and the blocks: GDAL fails in the middle of a read."""
    caplog.set_level(logging.DEBUG)
    logging.getLogger("rasterio").setLevel(logging.DEBUG)
    monkeypatch.setattr(keyed, "CHUNK_BYTES", 512)
    monkeypatch.setattr(fixture, "answer", _FailAfter(fixture, 2))
    with gateway_on_loop(fixture.transport()) as (gateway, loop):
        with pytest.raises(KeyedReadFailed) as caught:
            with keyed_dataset(_url(PATH_A), _credential(), region=REGION, gateway=gateway, loop=loop) as dataset:
                dataset.read()
    assert caught.value.kind == "credential_rejected"
    assert not _leaks(caught.value)
    assert not found_in("".join(capfd.readouterr()), CANARIES)
    assert not found_in("\n".join(f"{r.getMessage()} {vars(r)}" for r in caplog.records), CANARIES)


def test_without_the_log_net_nothing_leaks_either(
    fixture: S3Fixture, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """Plan §6: the scrubber of :mod:`earthx.readers.credential` is a net under the net, not the reason it holds."""
    monkeypatch.setattr(keyed, "in_use", lambda credential: contextlib.nullcontext())
    caplog.set_level(logging.DEBUG)
    logging.getLogger("rasterio").setLevel(logging.DEBUG)
    fixture.answers[SHARED] = (
        403,
        {},
        f"<Error><Code>InvalidAccessKeyId</Code><Message>{KEY_A}</Message></Error>".encode(),
    )
    with gateway_on_loop(fixture.transport()) as (gateway, loop):
        with keyed_dataset(_url(PATH_A), _credential(), region=REGION, gateway=gateway, loop=loop) as dataset:
            dataset.read()
        with pytest.raises(KeyedReadFailed) as caught:
            with keyed_dataset(_url(SHARED), _credential(), region=REGION, gateway=gateway, loop=loop):
                pass
    assert not _leaks(caught.value)
    assert not found_in("\n".join(f"{r.getMessage()} {vars(r)}" for r in caplog.records), CANARIES)


def test_only_the_named_driver_opens_the_file(fixture: S3Fixture, tmp_path: Path) -> None:
    vrt = (
        f'<VRTDataset rasterXSize="1" rasterYSize="1"><VRTRasterBand dataType="Byte" band="1"><SimpleSource>'
        f"<SourceFilename>/vsicurl/https://{FOREIGN}/x.tif</SourceFilename></SimpleSource></VRTRasterBand></VRTDataset>"
    )
    fixture.put(KEY_HOST, "/bucket/a/scene.vrt", vrt.encode(), KEY_A)
    with gateway_on_loop(fixture.transport()) as (gateway, loop):
        with pytest.raises(KeyedReadFailed) as caught:
            with keyed_dataset(_url("/bucket/a/scene.vrt"), _credential(), region=REGION, gateway=gateway, loop=loop):
                pass
    assert caught.value.kind == "unreadable"
    assert {seen.host for seen in fixture.seen} == {KEY_HOST}


def test_not_on_the_gateways_own_loop(fixture: S3Fixture) -> None:
    with gateway_on_loop(fixture.transport()) as (gateway, loop):

        async def on_the_loop() -> None:
            with keyed_dataset(_url(PATH_A), _credential(), region=REGION, gateway=gateway, loop=loop):
                pass

        with pytest.raises(RuntimeError, match="cannot run on it"):
            asyncio.run_coroutine_threadsafe(on_the_loop(), loop).result(timeout=5)
    assert not fixture.seen


def test_only_an_s3_credential(fixture: S3Fixture) -> None:
    with gateway_on_loop(fixture.transport()) as (gateway, loop):
        with pytest.raises(TypeError):
            with keyed_dataset(_url(PATH_A), object(), region=REGION, gateway=gateway, loop=loop):  # type: ignore[arg-type]
                pass
    assert not fixture.seen


def test_the_open_costs_one_request_for_size_and_header(fixture: S3Fixture) -> None:
    with gateway_on_loop(fixture.transport()) as (gateway, loop):
        with keyed_dataset(_url(PATH_A), _credential(), region=REGION, gateway=gateway, loop=loop) as dataset:
            assert dataset.count == 3
    (seen,) = fixture.seen
    assert seen.headers["range"] == f"bytes=0-{keyed.CHUNK_BYTES - 1}"


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        (b"0123456789", (10, b"0123456789")),
        (b"x" * (keyed.CHUNK_BYTES + 5), (keyed.CHUNK_BYTES + 5, b"x" * keyed.CHUNK_BYTES)),
    ],
)
def test_the_head_of_a_short_and_of_a_long_file(fixture: S3Fixture, data: bytes, expected: tuple[int, bytes]) -> None:
    fixture.put(KEY_HOST, "/bucket/a/raw.bin", data, KEY_A)
    with gateway_on_loop(fixture.transport()) as (gateway, loop):
        fetch = keyed._Fetch(gateway, loop, _url("/bucket/a/raw.bin"), keyed.s3_signing(_credential(), REGION))
        assert fetch.wait(fetch.head()) == expected


def test_a_file_object_reads_across_its_window(fixture: S3Fixture) -> None:
    data = bytes(range(256)) * 200
    fixture.put(KEY_HOST, "/bucket/a/raw.bin", data, KEY_A)
    with gateway_on_loop(fixture.transport()) as (gateway, loop):
        fetch = keyed._Fetch(gateway, loop, _url("/bucket/a/raw.bin"), keyed.s3_signing(_credential(), REGION))
        size, first = fetch.wait(fetch.head())
        file = keyed._KeyedFile(fetch, size, first)
        assert file.read(10) == data[:10]
        file.seek(keyed.CHUNK_BYTES - 5)
        assert file.read(10) == data[keyed.CHUNK_BYTES - 5 : keyed.CHUNK_BYTES + 5]
        file.seek(-3, 2)
        assert file.read() == data[-3:] and file.read(5) == b""
        with pytest.raises(OSError):
            file.seek(-1)
    assert len(fixture.seen) == 3
