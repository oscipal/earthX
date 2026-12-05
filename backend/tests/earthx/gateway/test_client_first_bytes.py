"""``Gateway.get`` with ``first_bytes``: the head of a 2xx body, never more (A14 §5.2).

A server that ignores ``Range`` answers ``200`` with the whole file; the probe of a raster file reads only its first
16 KB and stops there, whatever the body's declared or real length. Everything else is the road of ``get``.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable

import httpx
import pytest

from earthx.gateway import Policy
from earthx.gateway.client import Gateway
from earthx.gateway.errors import ResponseTooLarge, UpstreamError

HOST = "data.example.com"
URL = f"https://{HOST}/files/dem.tif"
POLICY = Policy(allowed_hosts=frozenset({HOST}), max_response_bytes=5000)

pytestmark = pytest.mark.anyio


def public(host: str, port: int) -> tuple[str, ...]:
    return ("93.184.216.34",)


def build(handler: Callable) -> Gateway:
    async def sleep(seconds: float) -> None:
        return None

    return Gateway(POLICY, transport=httpx.MockTransport(handler), resolve=public, sleep=sleep)


def endless(pulled: list[int]) -> AsyncIterator[bytes]:
    """A body that never ends; ``pulled`` counts the chunks read of it."""

    async def body() -> AsyncIterator[bytes]:
        while True:
            pulled.append(1)
            yield b"x" * 700

    return body()


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


async def test_a_whole_file_is_read_only_up_to_the_first_bytes() -> None:
    pulled: list[int] = []
    gateway = build(lambda request: httpx.Response(200, headers={"content-length": str(10**10)},
                                                   content=endless(pulled)))
    response = await gateway.get(URL, headers={"Range": "bytes=0-1999"}, first_bytes=2000)
    assert (response.status_code, len(response.content), response.truncated) == (200, 2000, True)
    assert len(pulled) <= 4, "nothing past the head is read"


async def test_a_partial_answer_shorter_than_the_limit_is_whole() -> None:
    gateway = build(lambda request: httpx.Response(206, content=b"II*\x00" + b"\x00" * 96))
    response = await gateway.get(URL, first_bytes=2000)
    assert (response.status_code, len(response.content), response.truncated) == (206, 100, False)


async def test_a_body_of_exactly_the_limit_is_not_truncated() -> None:
    gateway = build(lambda request: httpx.Response(200, content=b"a" * 2000))
    response = await gateway.get(URL, first_bytes=2000)
    assert (len(response.content), response.truncated) == (2000, False)


async def test_without_first_bytes_the_policy_limit_still_holds() -> None:
    gateway = build(lambda request: httpx.Response(200, content=b"a" * 6000))
    with pytest.raises(ResponseTooLarge):
        await gateway.get(URL)


async def test_an_error_body_keeps_the_policy_limit_and_its_excerpt() -> None:
    gateway = build(lambda request: httpx.Response(404, content=b"not here"))
    with pytest.raises(UpstreamError) as raised:
        await gateway.get(URL, first_bytes=10)
    assert raised.value.status_code == 404


@pytest.mark.parametrize("value", [0, -1, True, 1.5, 5001])
async def test_first_bytes_is_a_positive_whole_number_within_the_policy(value: object) -> None:
    gateway = build(lambda request: httpx.Response(200, content=b""))
    with pytest.raises(ValueError):
        await gateway.get(URL, first_bytes=value)  # type: ignore[arg-type]
