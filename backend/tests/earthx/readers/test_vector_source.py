"""The source file of a vector import through ``gateway`` (adr/0039 §5.3; A4 plan §2.3).

The gateway answers from an ``httpx.MockTransport`` under ``example.org``; nothing leaves the process.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import httpx
import pytest

from earthx.gateway import Gateway, Policy
from earthx.readers.vector_source import SourceFailed, fetch_source

HOST = "data.example.org"
URL = f"https://{HOST}/download/roads"


class Turns:
    """The supervisor's side of the pipe: records the turns asked for and the accounts given."""

    def __init__(self) -> None:
        self.waited: list[str] = []
        self.accounts: list[tuple[str, int, bool, float | None]] = []

    def wait(self, host: str) -> None:
        self.waited.append(host)

    def account(self, host: str, requests: int, *, failed: bool = False, retry_after: float | None = None) -> None:
        self.accounts.append((host, requests, failed, retry_after))


def _factory(handler: Callable[[httpx.Request], httpx.Response], seen: list[Policy]) -> Callable[[Policy], Gateway]:
    async def sleep(seconds: float) -> None:
        return None

    def build(policy: Policy) -> Gateway:
        seen.append(policy)
        return Gateway(policy, transport=httpx.MockTransport(handler), resolve=lambda h, p: ("93.184.216.34",),
                       sleep=sleep)

    return build


def _site(robots: str = "", file: httpx.Response | None = None) -> Callable[[httpx.Request], httpx.Response]:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text=robots)
        if request.url.host == "93.184.216.34" and request.headers["host"] == HOST:
            return file or httpx.Response(200, content=b"PK\x03\x04data", headers={"content-type": "application/zip"})
        return httpx.Response(404)

    return handler


def test_the_file_comes_through_the_gateway_on_the_hosts_turn(tmp_path: Path) -> None:
    turns, policies = Turns(), []
    facts = fetch_source(URL, tmp_path / "s.bin", max_bytes=1000, pacer=turns, gateway_factory=_factory(_site(), policies))
    assert (tmp_path / "s.bin").read_bytes() == b"PK\x03\x04data"
    assert (facts.bytes, facts.content_type) == (8, "application/zip")
    assert turns.waited == [HOST] and turns.accounts == [(HOST, 2, False, None)]
    policy = policies[0]
    assert policy.allowed_hosts == frozenset({HOST}) and policy.obey_robots and not policy.log_paths
    assert policy.min_interval_s == 1.0 and not policy.retry_rate_limited


@pytest.mark.parametrize(
    ("site", "code", "failed"),
    [
        (_site(robots="User-agent: *\nDisallow: /download/"), "robots", False),
        (_site(file=httpx.Response(404)), "http_404", False),
        (_site(file=httpx.Response(503)), "http_503", True),
        (_site(file=httpx.Response(429, headers={"retry-after": "120"})), "http_429", True),
        (_site(file=httpx.Response(200, content=b"x" * 2000)), "too_large", False),
        (_site(file=httpx.Response(302, headers={"location": "https://cdn.example.org/roads.zip"})), "redirect_offhost",
         False),
        (_site(file=httpx.Response(302, headers={"location": "http://data.example.org/roads.zip"})), "address", False),
        (_site(robots="User-agent: *\nCrawl-delay: 5\n"), "crawl_delay", False),
    ],
)
def test_a_refusal_is_a_code_and_still_accounted(tmp_path: Path, site: Callable, code: str, failed: bool) -> None:
    turns = Turns()
    with pytest.raises(SourceFailed) as caught:
        fetch_source(URL, tmp_path / "s.bin", max_bytes=1000, pacer=turns, gateway_factory=_factory(site, []))
    assert caught.value.code == code
    assert turns.accounts[0][:3] == (HOST, 2, failed)
    assert not (tmp_path / "s.bin").exists()
    if code == "http_429":
        assert turns.accounts[0][3] == 120.0
    if code == "robots":
        assert caught.value.detail == ("group:star", "rule:prefix", "depth:1"), "the kind of rule, no path"


def test_no_answer_is_unreachable(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        raise httpx.ConnectError("refused", request=request)

    turns = Turns()
    with pytest.raises(SourceFailed, match="unreachable"):
        fetch_source(URL, tmp_path / "s.bin", max_bytes=1000, pacer=turns, gateway_factory=_factory(handler, []))
    assert turns.accounts[0][2] is True


@pytest.mark.parametrize("url", ["https:///nohost", "not a url"])
def test_an_address_without_a_host_asks_for_no_turn(tmp_path: Path, url: str) -> None:
    turns = Turns()
    with pytest.raises(SourceFailed, match="address"):
        fetch_source(url, tmp_path / "s.bin", max_bytes=1000, pacer=turns, gateway_factory=_factory(_site(), []))
    assert turns.waited == [] and turns.accounts == []
