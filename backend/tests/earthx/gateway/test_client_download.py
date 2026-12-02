"""``Gateway.download`` streams a body to a file on the road of ``get`` (A4 §3.2).

What it must not share with ``get`` is the memory limit: a 2xx body is capped by the caller's ``max_bytes`` and
written in chunks. Everything else is the code of ``_send``; the checks here are the ones a later change to the
streaming could quietly break, and that no partial file is left behind by any of them.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from pathlib import Path

import httpx
import pytest

from earthx.gateway import Policy, UrlRejected
from earthx.gateway.client import Gateway
from earthx.gateway.errors import ResponseTooLarge, RobotsDisallowed, UpstreamError

HOST = "data.example.com"
OTHER = "cdn.example.org"
URL = f"https://{HOST}/files/layer.gpkg"
# A small memory limit: the download must ignore it for a 2xx body.
POLICY = Policy(allowed_hosts=frozenset({HOST, OTHER}), max_response_bytes=1000)

pytestmark = pytest.mark.anyio


def public(host: str, port: int) -> tuple[str, ...]:
    return ("93.184.216.34",)


def build(handler: Callable, policy: Policy = POLICY) -> Gateway:
    async def sleep(seconds: float) -> None:
        return None

    return Gateway(policy, transport=httpx.MockTransport(handler), resolve=public, sleep=sleep)


def replies(*responses: httpx.Response) -> tuple[Callable, list[httpx.Request]]:
    seen: list[httpx.Request] = []
    queue = list(responses)

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return queue.pop(0) if len(queue) > 1 else queue[0]

    return handler, seen


def chunks(count: int, size: int = 1000, *, then: Exception | None = None) -> AsyncIterator[bytes]:
    async def body() -> AsyncIterator[bytes]:
        for index in range(count):
            yield bytes([65 + index % 26]) * size
        if then is not None:
            raise then

    return body()


async def test_a_multi_chunk_body_is_streamed_to_the_file(tmp_path: Path) -> None:
    target = tmp_path / "layer.gpkg"
    expected = b"".join(bytes([65 + index]) * 1000 for index in range(5))
    handler, seen = replies(httpx.Response(200, headers={"X-Source": "a"}, content=chunks(5)))
    async with build(handler) as gateway:
        response = await gateway.download(URL, target, max_bytes=10_000)
    assert target.read_bytes() == expected
    assert len(expected) > POLICY.max_response_bytes
    assert response.status_code == 200
    assert response.content == b""
    assert response.headers["x-source"] == "a"
    assert response.url == URL
    assert response.elapsed_s >= 0
    assert [request.method for request in seen] == ["GET"]


async def test_a_declared_length_over_the_cap_is_refused_and_leaves_no_file(tmp_path: Path) -> None:
    target = tmp_path / "layer.gpkg"
    handler, _ = replies(httpx.Response(200, content=b"x" * 3000))
    async with build(handler) as gateway:
        with pytest.raises(ResponseTooLarge) as raised:
            await gateway.download(URL, target, max_bytes=2000)
    assert raised.value.limit == 2000
    assert not target.exists()


async def test_a_body_that_only_grows_while_reading_is_refused_and_leaves_no_file(tmp_path: Path) -> None:
    target = tmp_path / "layer.gpkg"
    handler, _ = replies(httpx.Response(200, content=chunks(5)))
    async with build(handler) as gateway:
        with pytest.raises(ResponseTooLarge):
            await gateway.download(URL, target, max_bytes=2500)
    assert not target.exists()


async def test_a_503_then_a_200_writes_only_the_second_body(tmp_path: Path) -> None:
    target = tmp_path / "layer.gpkg"
    handler, seen = replies(httpx.Response(503, content=b"busy"), httpx.Response(200, content=b"second"))
    async with build(handler) as gateway:
        await gateway.download(URL, target, max_bytes=100)
    assert target.read_bytes() == b"second"
    assert len(seen) == 2


async def test_a_retried_attempt_starts_the_file_afresh(tmp_path: Path) -> None:
    """The first attempt breaks off after a chunk; the second body is shorter and must not sit behind the first."""
    target = tmp_path / "layer.gpkg"
    handler, seen = replies(
        httpx.Response(200, content=chunks(2, then=httpx.ReadError("cut"))), httpx.Response(200, content=b"short")
    )
    async with build(handler) as gateway:
        await gateway.download(URL, target, max_bytes=10_000)
    assert target.read_bytes() == b"short"
    assert len(seen) == 2


async def test_a_failure_after_the_last_attempt_removes_the_partial_file(tmp_path: Path) -> None:
    target = tmp_path / "layer.gpkg"
    handler, _ = replies(httpx.Response(200, content=chunks(2, then=httpx.ReadError("cut"))))
    async with build(handler) as gateway:
        with pytest.raises(Exception, match="could not be reached"):
            await gateway.download(URL, target, max_bytes=10_000, retry=False)
    assert not target.exists()


async def test_a_404_is_an_upstream_error_with_its_excerpt_and_leaves_no_file(tmp_path: Path) -> None:
    target = tmp_path / "layer.gpkg"
    handler, _ = replies(httpx.Response(404, content=b"no such layer"))
    async with build(handler) as gateway:
        with pytest.raises(UpstreamError) as raised:
            await gateway.download(URL, target, max_bytes=100)
    assert raised.value.status_code == 404
    assert "no such layer" in str(raised.value)
    assert not target.exists()


async def test_a_non_2xx_body_is_still_capped_by_the_policy(tmp_path: Path) -> None:
    target = tmp_path / "layer.gpkg"
    handler, _ = replies(httpx.Response(500, content=b"x" * 3000))
    async with build(handler) as gateway:
        with pytest.raises(ResponseTooLarge) as raised:
            await gateway.download(URL, target, max_bytes=1_000_000, retry=False)
    assert raised.value.limit == POLICY.max_response_bytes
    assert not target.exists()


def redirecting(location: str, status: int = 302) -> tuple[Callable, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.headers["host"] == HOST:
            return httpx.Response(status, headers={"location": location}, content=b"REDIRECT-BODY")
        return httpx.Response(200, content=b"far-body")

    return handler, seen


async def test_a_redirect_to_another_allowed_host_is_followed_and_its_body_not_written(tmp_path: Path) -> None:
    target = tmp_path / "layer.gpkg"
    handler, seen = redirecting(f"https://{OTHER}/layer.gpkg")
    async with build(handler) as gateway:
        response = await gateway.download(URL, target, max_bytes=100)
    assert target.read_bytes() == b"far-body"
    assert [request.headers["host"] for request in seen] == [HOST, OTHER]
    assert response.url == f"https://{OTHER}/layer.gpkg"


async def test_a_redirect_to_a_host_outside_the_allowlist_is_refused_and_leaves_no_file(tmp_path: Path) -> None:
    target = tmp_path / "layer.gpkg"
    handler, seen = redirecting("https://evil.tld/layer.gpkg")
    async with build(handler) as gateway:
        with pytest.raises(UrlRejected):
            await gateway.download(URL, target, max_bytes=100)
    assert len(seen) == 1
    assert not target.exists()


async def test_robots_txt_disallow_is_obeyed_and_leaves_no_file(tmp_path: Path) -> None:
    target = tmp_path / "layer.gpkg"
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.path)
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /files/\n")
        return httpx.Response(200, content=b"data")

    policy = Policy(allowed_hosts=frozenset({HOST}), obey_robots=True)
    async with build(handler, policy) as gateway:
        with pytest.raises(RobotsDisallowed):
            await gateway.download(URL, target, max_bytes=100)
    assert seen == ["/robots.txt"]
    assert not target.exists()


async def test_robots_txt_allowing_the_path_lets_the_download_through(tmp_path: Path) -> None:
    target = tmp_path / "layer.gpkg"

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /private/\n")
        return httpx.Response(200, content=b"data")

    policy = Policy(allowed_hosts=frozenset({HOST}), obey_robots=True)
    async with build(handler, policy) as gateway:
        await gateway.download(URL, target, max_bytes=100)
    assert target.read_bytes() == b"data"


async def test_within_narrows_and_refuses_a_redirect_outside_it(tmp_path: Path) -> None:
    target = tmp_path / "layer.gpkg"
    handler, seen = redirecting(f"https://{OTHER}/layer.gpkg")
    async with build(handler) as gateway:
        with pytest.raises(UrlRejected):
            await gateway.download(URL, target, max_bytes=100, within=Policy(allowed_hosts=frozenset({HOST})))
    assert len(seen) == 1
    assert not target.exists()


async def test_a_host_off_the_allowlist_is_refused_before_anything_is_sent(tmp_path: Path) -> None:
    target = tmp_path / "layer.gpkg"
    handler, seen = replies(httpx.Response(200, content=b"data"))
    async with build(handler) as gateway:
        with pytest.raises(UrlRejected):
            await gateway.download("https://evil.tld/layer.gpkg", target, max_bytes=100)
    assert seen == []
    assert not target.exists()


@pytest.mark.parametrize("bad", [0, -1, True, 1.5, "100", None])
async def test_max_bytes_must_be_a_positive_int(tmp_path: Path, bad: object) -> None:
    target = tmp_path / "layer.gpkg"
    handler, seen = replies(httpx.Response(200, content=b"data"))
    async with build(handler) as gateway:
        with pytest.raises(ValueError, match="max_bytes"):
            await gateway.download(URL, target, max_bytes=bad)  # type: ignore[arg-type]
    assert seen == []
    assert not target.exists()


async def test_get_still_caps_at_the_policy_limit() -> None:
    handler, _ = replies(httpx.Response(200, content=b"x" * 3000))
    async with build(handler) as gateway:
        with pytest.raises(ResponseTooLarge) as raised:
            await gateway.get(URL)
    assert raised.value.limit == POLICY.max_response_bytes


async def test_the_log_counts_the_bytes_written_to_the_file(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """A download keeps ``content`` empty; its log line still names what came (Otto, 01.12.2026)."""
    import logging

    caplog.set_level(logging.INFO, logger="earthx.gateway")
    handler, _ = replies(httpx.Response(200, content=chunks(3)))
    async with build(handler) as gateway:
        response = await gateway.download(URL, tmp_path / "f", max_bytes=10_000)
    assert response.streamed_bytes == 3000 and response.content == b""
    assert [r.gateway_bytes for r in caplog.records if r.getMessage() == "gateway request"] == [3000]
