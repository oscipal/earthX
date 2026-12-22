"""A request over a connection of its own (M5-47 plan §3.11, H22, H24): :func:`on_a_new_connection` in the gateway.

Within the block every attempt opens a client of its own and closes it after the answer, also after a failure; the
host's pool is neither used nor filled. Outside the block a host keeps its one pool as before.
"""

from __future__ import annotations

import httpx
import pytest

from earthx.gateway import Policy, UpstreamError, on_a_new_connection
from earthx.gateway.client import Gateway

HOST = "data.store.example.org"

pytestmark = pytest.mark.anyio


def public(host: str, port: int) -> tuple[str, ...]:
    return ("93.184.216.34",)


class Counting(Gateway):
    """A gateway without a transport of its own, whose clients the test sees: each new one and each one closed."""

    def __init__(self, handler) -> None:
        super().__init__(Policy(allowed_hosts=frozenset({HOST})), resolve=public)
        self.handler = handler
        self.made: list[httpx.AsyncClient] = []
        self.closed: list[httpx.AsyncClient] = []

    def _new_client(self, host: str) -> httpx.AsyncClient:
        gateway = self

        class Client(httpx.AsyncClient):
            async def aclose(self) -> None:
                gateway.closed.append(self)
                await super().aclose()

        client = Client(transport=httpx.MockTransport(self.handler), follow_redirects=False)
        self.made.append(client)
        return client


def answer(status: int):
    def handle(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, content=b"x")

    return handle


async def test_each_request_in_the_block_has_a_client_of_its_own_closed_after_it() -> None:
    gateway = Counting(answer(206))
    with on_a_new_connection():
        for _ in range(3):
            await gateway.get(f"https://{HOST}/object", retry=False)
    assert len(gateway.made) == 3 and len(set(map(id, gateway.made))) == 3
    assert gateway.closed == gateway.made
    assert gateway._clients == {}
    await gateway.aclose()


async def test_a_refused_request_in_the_block_closes_its_client_too() -> None:
    gateway = Counting(answer(403))
    with on_a_new_connection(), pytest.raises(UpstreamError):
        await gateway.get(f"https://{HOST}/object", retry=False)
    assert len(gateway.made) == 1 and gateway.closed == gateway.made
    await gateway.aclose()


async def test_outside_the_block_the_host_keeps_its_one_pool() -> None:
    gateway = Counting(answer(206))
    for _ in range(3):
        await gateway.get(f"https://{HOST}/object", retry=False)
    assert len(gateway.made) == 1 and gateway.closed == []
    with on_a_new_connection():
        await gateway.get(f"https://{HOST}/object", retry=False)
    await gateway.get(f"https://{HOST}/object", retry=False)
    assert len(gateway.made) == 2 and gateway.closed == [gateway.made[1]]
    assert list(gateway._clients.values()) == [gateway.made[0]]
    await gateway.aclose()
