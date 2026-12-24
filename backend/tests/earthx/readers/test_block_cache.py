"""The ranges a key read lately, for that key alone (M5-47 H30 = 1): :class:`BlockCache` and its use in a keyed read."""

from __future__ import annotations

import logging

import httpx
import numpy
import pytest
import rasterio
from rasterio.windows import Window

from earthx.readers.block_cache import BlockCache
from earthx.readers.credential import Credential
from earthx.readers.keyed import KeyedReadFailed, keyed_dataset
from tests.canaries import found_in
from tests.earthx.readers.keyed_support import KEY_HOST, PROVIDER, REGION, gateway_on_loop, random_cog
from tests.s3_fixture import S3Fixture

A = ("account-a", PROVIDER)
B = ("account-b", PROVIDER)
URL = f"https://{KEY_HOST}/bucket/scene.tif"
KEY_A = "AKIAFANGWERTBLOCKA01"
SECRET_A = "fangwert/block-a+secret0000000000000000"
KEY_B = "AKIAFANGWERTBLOCKB01"
SECRET_B = "fangwert/block-b+secret0000000000000000"


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def test_a_range_is_found_inside_an_entry_of_its_scope_file_and_etag_only() -> None:
    cache = BlockCache()
    cache.put(A, URL, '"e1"', 100, bytes(range(200)))
    assert cache.get(A, URL, '"e1"', 100, 299) == bytes(range(200))
    assert cache.get(A, URL, '"e1"', 150, 159) == bytes(range(50, 60))
    assert cache.get(A, URL, '"e1"', 99, 120) is None
    assert cache.get(A, URL, '"e1"', 280, 300) is None
    assert cache.get(B, URL, '"e1"', 150, 159) is None, "another key"
    assert cache.get(A, URL, '"e2"', 150, 159) is None, "the file changed"
    assert cache.get(A, URL + "x", '"e1"', 150, 159) is None


def test_an_entry_lives_five_minutes() -> None:
    clock = Clock()
    cache = BlockCache(clock=clock)
    cache.put(A, URL, '"e"', 0, b"abc")
    clock.now = 300.0
    assert cache.get(A, URL, '"e"', 0, 2) == b"abc"
    clock.now = 300.1
    assert cache.get(A, URL, '"e"', 0, 2) is None
    cache.put(A, URL, '"e"', 10, b"x")
    assert cache.size == 1


def test_a_scope_holds_at_most_its_share_and_the_oldest_go_first() -> None:
    cache = BlockCache(total_bytes=100, scope_bytes=40)
    for start in range(0, 50, 10):
        cache.put(A, URL, '"e"', start, b"x" * 10)
    assert cache.scope_size(A) == 40
    assert cache.get(A, URL, '"e"', 0, 9) is None and cache.get(A, URL, '"e"', 40, 49) == b"x" * 10
    for start in range(0, 100, 10):
        cache.put(B, URL, '"e"', start, b"y" * 10)
    assert cache.scope_size(B) == 40 and cache.size == 80


def test_the_whole_cache_holds_at_most_its_bytes() -> None:
    cache = BlockCache(total_bytes=50, scope_bytes=30)
    for index, scope in enumerate([("a", "p"), ("b", "p"), ("c", "p"), ("d", "p")]):
        cache.put(scope, URL, '"e"', 0, b"z" * 20)
        assert cache.size <= 50, index
    assert cache.get(("a", "p"), URL, '"e"', 0, 19) is None
    assert cache.get(("d", "p"), URL, '"e"', 0, 19) == b"z" * 20


def test_dropping_a_scope_leaves_the_others() -> None:
    cache = BlockCache()
    cache.put(A, URL, '"e"', 0, b"a" * 10)
    cache.put(B, URL, '"e"', 0, b"b" * 10)
    cache.drop_scope(A)
    assert cache.get(A, URL, '"e"', 0, 9) is None and cache.get(B, URL, '"e"', 0, 9) == b"b" * 10
    assert cache.scope_size(A) == 0 and cache.size == 10


@pytest.mark.parametrize(("etag", "data"), [("", b"x"), ('"e"', b"")])
def test_nothing_without_an_etag_or_bytes_is_kept(etag: str, data: bytes) -> None:
    cache = BlockCache()
    cache.put(A, URL, etag, 0, data)
    assert cache.size == 0


def test_a_range_larger_than_a_scope_is_not_kept() -> None:
    cache = BlockCache(total_bytes=100, scope_bytes=10)
    cache.put(A, URL, '"e"', 0, b"x" * 11)
    assert cache.size == 0


def test_a_scope_larger_than_the_cache_is_refused() -> None:
    with pytest.raises(ValueError):
        BlockCache(total_bytes=10, scope_bytes=11)


# --- In a keyed read ---------------------------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def cog() -> bytes:
    return random_cog(512, 128)


@pytest.fixture
def s3(cog: bytes) -> S3Fixture:
    fixture = S3Fixture(secrets={KEY_A: SECRET_A, KEY_B: SECRET_B})
    fixture.put(KEY_HOST, "/bucket/scene.tif", cog, KEY_A, KEY_B)
    return fixture


def _credential(key: str, secret: str) -> Credential:
    return Credential(PROVIDER, "s3", {"access_key_id": key, "secret_access_key": secret})


def _read(gateway, loop, blocks: BlockCache | None, scope, key=KEY_A, secret=SECRET_A) -> numpy.ndarray:
    with keyed_dataset(
        URL, _credential(key, secret), region=REGION, gateway=gateway, loop=loop, blocks=blocks, scope=scope
    ) as dataset:
        return dataset.read(1, window=Window(0, 0, 256, 256))


def _expected(cog: bytes) -> numpy.ndarray:
    with rasterio.MemoryFile(cog) as memory, memory.open() as dataset:
        return dataset.read(1, window=Window(0, 0, 256, 256))


def test_the_second_read_of_the_same_key_takes_its_blocks_from_the_cache(s3: S3Fixture, cog: bytes) -> None:
    blocks = BlockCache()
    with gateway_on_loop(s3.transport()) as (gateway, loop):
        first = _read(gateway, loop, blocks, A)
        after_first = len(s3.seen)
        second = _read(gateway, loop, blocks, A)
    assert numpy.array_equal(first, _expected(cog)) and numpy.array_equal(second, first)
    # Only the head of the file is asked again (it tells the ETag the blocks are kept under).
    assert len(s3.seen) - after_first == 1
    assert s3.seen[-1].headers["range"] == "bytes=0-16383"


def test_another_key_reads_its_own_blocks(s3: S3Fixture, cog: bytes) -> None:
    blocks = BlockCache()
    with gateway_on_loop(s3.transport()) as (gateway, loop):
        _read(gateway, loop, blocks, A)
        after_first = len(s3.seen)
        data = _read(gateway, loop, blocks, B, KEY_B, SECRET_B)
    assert numpy.array_equal(data, _expected(cog))
    asked = s3.seen[after_first:]
    assert len(asked) > 1 and {seen.key_id for seen in asked} == {KEY_B}


def test_a_dropped_scope_reads_again(s3: S3Fixture) -> None:
    blocks = BlockCache()
    with gateway_on_loop(s3.transport()) as (gateway, loop):
        _read(gateway, loop, blocks, A)
        once = len(s3.seen)
        blocks.drop_scope(A)
        _read(gateway, loop, blocks, A)
    assert len(s3.seen) - once == once


def test_a_changed_file_is_read_anew(s3: S3Fixture, cog: bytes) -> None:
    blocks = BlockCache()
    with gateway_on_loop(s3.transport()) as (gateway, loop):
        _read(gateway, loop, blocks, A)
        once = len(s3.seen)
        other = random_cog(512, 128, seed=7)
        s3.put(KEY_HOST, "/bucket/scene.tif", other, KEY_A)
        data = _read(gateway, loop, blocks, A)
    assert len(s3.seen) - once == once
    assert numpy.array_equal(data, _expected(other))


def test_nothing_of_the_cache_goes_into_a_log(s3: S3Fixture, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    blocks = BlockCache()
    with gateway_on_loop(s3.transport()) as (gateway, loop):
        _read(gateway, loop, blocks, A)
        caplog.clear()
        _read(gateway, loop, blocks, A)
    text = "\n".join(f"{record.getMessage()} {vars(record)}" for record in caplog.records)
    assert "bytes=" in text, "the one request of the head logs as any request does"
    cached = "\n".join(f"{record.getMessage()} {vars(record)}" for record in caplog.records if "block" in record.name)
    assert cached == ""
    assert not found_in(text, ["bucket/scene.tif", "account-a", KEY_A, SECRET_A])


# --- A key not known on one connection (H24 = 1) -----------------------------------------------------------------------


class Refusing(httpx.AsyncBaseTransport):
    """The S3 fixture, but the requests named in ``refuse`` (by their number) hear ``code``."""

    def __init__(self, s3: S3Fixture, refuse: set[int], code: str = "InvalidAccessKeyId") -> None:
        self.inner, self.refuse, self.code, self.seen = s3.transport(), refuse, code, 0

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        self.seen += 1
        if self.seen in self.refuse:
            return httpx.Response(403, content=f"<Error><Code>{self.code}</Code></Error>".encode())
        return await self.inner.handle_async_request(request)


@pytest.mark.parametrize("code", ["InvalidAccessKeyId", "SignatureDoesNotMatch"])
@pytest.mark.parametrize("refused", [1, 2])
def test_one_refusal_of_the_key_is_asked_again_over_a_connection_of_its_own(
    s3: S3Fixture, cog: bytes, code: str, refused: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    from earthx.gateway.client import Gateway

    made: list[str] = []
    original = Gateway._new_client

    def counting(self: Gateway, host: str) -> httpx.AsyncClient:
        made.append(host)
        return original(self, host)

    monkeypatch.setattr(Gateway, "_new_client", counting)
    transport = Refusing(s3, {refused}, code)
    with gateway_on_loop(transport) as (gateway, loop):
        data = _read(gateway, loop, None, None)
    assert numpy.array_equal(data, _expected(cog))
    # One pooled client for the host, one of its own for the second ask.
    assert made == [KEY_HOST, KEY_HOST]


@pytest.mark.parametrize(
    ("code", "kind"),
    [("SignatureDoesNotMatch", "credential_rejected"), ("InvalidAccessKeyId", "credential_unknown")],
)
def test_a_second_refusal_fails_the_read(s3: S3Fixture, code: str, kind: str) -> None:
    with gateway_on_loop(Refusing(s3, {1, 2}, code)) as (gateway, loop):
        with pytest.raises(KeyedReadFailed) as failed:
            _read(gateway, loop, None, None)
    assert failed.value.kind == kind


def test_another_refusal_is_not_asked_again(s3: S3Fixture) -> None:
    transport = Refusing(s3, {1}, "AccessDenied")
    with gateway_on_loop(transport) as (gateway, loop):
        with pytest.raises(KeyedReadFailed):
            _read(gateway, loop, None, None)
    assert transport.seen == 1
