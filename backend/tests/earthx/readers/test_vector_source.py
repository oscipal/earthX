"""The source file of a vector import through ``gateway`` (adr/0039 §5.3; A4 plan §2.3).

The gateway answers from an ``httpx.MockTransport`` under ``example.org``; nothing leaves the process.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path

import httpx
import pytest

from earthx.gateway import Gateway, Policy
from earthx.readers.vector_source import PageSession, SourceFailed, fetch_source

HOST = "data.example.org"
URL = f"https://{HOST}/download/roads"


class Turns:
    """The supervisor's side of the pipe: records the turns asked for and the accounts given."""

    def __init__(self) -> None:
        self.waited: list[str] = []
        self.accounts: list[tuple[str, int, bool, float | None]] = []
        #: The key of the address each turn named; ``(kind, address_failed, crawl_delay)`` of each account (M6-26).
        self.addresses: list[str | None] = []
        self.ends: list[tuple[str | None, bool | None, float | None]] = []

    def wait(self, host: str, *, address: str | None = None) -> None:
        self.waited.append(host)
        self.addresses.append(address)

    def account(
        self, host: str, requests: int, *, failed: bool = False, retry_after: float | None = None,
        kind: str | None = None, address_failed: bool | None = None, crawl_delay: float | None = None,
    ) -> None:
        self.accounts.append((host, requests, failed, retry_after))
        self.ends.append((kind, address_failed, crawl_delay))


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
    assert turns.addresses == ["addr:93.184.216.34"], "the key of the address, for the supervisor (M6-26 §2.5)"
    assert turns.ends == [(None, False, None)]
    policy = policies[0]
    assert policy.allowed_hosts == frozenset({HOST}) and policy.obey_robots and not policy.log_paths
    assert policy.min_interval_s == 1.0 and not policy.retry_rate_limited


#: What the breaker of the address makes of each end: a failure, a success, or nothing (``None``).
_ADDRESS_FAILED = {
    "robots": False, "http_404": False, "http_503": True, "http_429": True, "too_large": False,
    "redirect_offhost": None, "address": None, "crawl_delay": False,
}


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
    assert turns.ends[0][1] is _ADDRESS_FAILED[code], "Takt je Adresse §3.4: what tells of the server, nothing unsent"
    assert not (tmp_path / "s.bin").exists()
    if code == "crawl_delay":
        assert turns.ends[0][2] == 5.0, "the supervisor spaces the host's next turn by it, in Postgres (M6-26 §2.5)"
    if code == "http_429":
        assert turns.accounts[0][3] == 120.0
    if code == "robots":
        assert caught.value.detail == ("group:star", "rule:prefix", "depth:1"), "the kind of rule, no path"


def test_a_table_waits_a_crawl_delay_up_to_the_bound_its_caller_gives(tmp_path: Path) -> None:
    # A map layer gives up at more than 1 s; a table (A21c) waits up to the gateway's bound and is read.
    turns = Turns()
    site = _site(robots="User-agent: *\nCrawl-delay: 5\n")
    facts = fetch_source(URL, tmp_path / "s.bin", max_bytes=1000, pacer=turns, gateway_factory=_factory(site, []),
                         max_crawl_delay=30.0)
    assert facts.bytes == 8 and turns.ends[0][2] == 5.0, "the supervisor still spaces the next turn by it"
    with pytest.raises(SourceFailed, match="crawl_delay"):
        fetch_source(URL, tmp_path / "t.bin", max_bytes=1000, pacer=Turns(), gateway_factory=_factory(site, []),
                     max_crawl_delay=4.0)


def test_no_answer_is_unreachable(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        raise httpx.ConnectError("refused", request=request)

    turns = Turns()
    with pytest.raises(SourceFailed, match="unreachable"):
        fetch_source(URL, tmp_path / "s.bin", max_bytes=1000, pacer=turns, gateway_factory=_factory(handler, []))
    assert turns.accounts[0][2] is True
    assert turns.ends[0][:2] == ("unreachable", True), "a failed connection, for the guard and the address (M6-26)"


@pytest.mark.parametrize(
    ("robots", "kind", "address_failed"),
    [("refused", "unreachable", True), (503, None, True), (500, None, None)],
)
def test_a_robots_txt_that_cannot_be_read_tells_the_guard_and_the_address_why(
    tmp_path: Path, robots: str | int, kind: str | None, address_failed: bool | None
) -> None:
    """The host rests, and the supervisor still learns that the server did not answer (M6-26, Takt je Adresse §3.4):
    every file of a copy asks for robots.txt on a gateway of its own, so a dead server is seen there first."""

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt" and isinstance(robots, int):
            return httpx.Response(robots)
        raise httpx.ConnectError("refused", request=request)

    turns = Turns()
    with pytest.raises(SourceFailed, match="host_resting"):
        fetch_source(URL, tmp_path / "s.bin", max_bytes=1000, pacer=turns, gateway_factory=_factory(handler, []))
    assert turns.accounts[0][2] is True
    assert turns.ends[0][:2] == (kind, address_failed)


@pytest.mark.parametrize("url", ["https:///nohost", "not a url"])
def test_an_address_without_a_host_asks_for_no_turn(tmp_path: Path, url: str) -> None:
    turns = Turns()
    with pytest.raises(SourceFailed, match="address"):
        fetch_source(url, tmp_path / "s.bin", max_bytes=1000, pacer=turns, gateway_factory=_factory(_site(), []))
    assert turns.waited == [] and turns.accounts == []


# --- The pages of a feature service (A4b) ----------------------------------------------------------------------------

SERVICE = f"https://{HOST}/wfs?SERVICE=WFS&REQUEST=GetFeature&TYPENAMES=roads"


def _service(pages: dict[str, httpx.Response], seen: list[httpx.Request]) -> Callable[[httpx.Request], httpx.Response]:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="")
        seen.append(request)
        return pages.get(request.url.params.get("STARTINDEX", "hits"), httpx.Response(404))

    return handler


def test_the_pages_come_on_the_hosts_turn_with_accept_and_the_first_counts_robots(tmp_path: Path) -> None:
    seen: list[httpx.Request] = []
    pages = {"hits": httpx.Response(200, content=b'<FeatureCollection numberMatched="2"/>'),
             "0": httpx.Response(200, content=b'{"type": "FeatureCollection", "features": []}',
                                 headers={"content-type": "application/geo+json; charset=utf-8"})}
    turns, policies = Turns(), []
    with PageSession(SERVICE, pacer=turns, max_small_bytes=1000, accept="application/geo+json",
                     gateway_factory=_factory(_service(pages, seen), policies)) as session:
        status, body = session.get(SERVICE + "&RESULTTYPE=hits")
        facts = session.download(SERVICE + "&STARTINDEX=0", tmp_path / "p.part", max_bytes=1000)
    assert (status, body) == (200, b'<FeatureCollection numberMatched="2"/>')
    assert facts.content_type == "application/geo+json" and (tmp_path / "p.part").exists()
    assert turns.waited == [HOST, HOST] and [a[1] for a in turns.accounts] == [2, 1]
    assert turns.addresses == ["addr:93.184.216.34"] * 2, "resolved once, named with every turn (M6-26 §2.5)"
    assert all(request.headers["accept"] == "application/geo+json" for request in seen)
    assert policies[0].allowed_hosts == frozenset({HOST}) and policies[0].obey_robots and not policies[0].log_paths


def test_a_page_that_is_no_200_is_a_code_and_leaves_no_file(tmp_path: Path) -> None:
    seen: list[httpx.Request] = []
    turns = Turns()
    with PageSession(SERVICE, pacer=turns, max_small_bytes=1000,
                     gateway_factory=_factory(_service({"0": httpx.Response(204)}, seen), [])) as session:
        with pytest.raises(SourceFailed, match="http_204"):
            session.download(SERVICE + "&STARTINDEX=0", tmp_path / "p.part", max_bytes=1000)
    assert not (tmp_path / "p.part").exists()


def test_a_page_above_its_bytes_is_too_large_and_accounted(tmp_path: Path) -> None:
    turns = Turns()
    pages = {"0": httpx.Response(200, content=b"x" * 2000)}
    with PageSession(SERVICE, pacer=turns, max_small_bytes=1000,
                     gateway_factory=_factory(_service(pages, []), [])) as session:
        with pytest.raises(SourceFailed, match="too_large"):
            session.download(SERVICE + "&STARTINDEX=0", tmp_path / "p.part", max_bytes=1000)
    assert turns.accounts == [(HOST, 2, False, None)]


def test_a_next_link_to_another_host_asks_nothing(tmp_path: Path) -> None:
    turns = Turns()
    with PageSession(SERVICE, pacer=turns, max_small_bytes=1000,
                     gateway_factory=_factory(_service({}, []), [])) as session:
        with pytest.raises(SourceFailed, match="redirect_offhost"):
            session.download("https://other.example.org/items?offset=10", tmp_path / "p.part", max_bytes=1000)
        with pytest.raises(SourceFailed, match="address"):
            session.get("not a url")
    assert turns.waited == [] and turns.accounts == []


def test_a_session_outside_its_context_sends_nothing() -> None:
    session = PageSession(SERVICE, pacer=Turns(), max_small_bytes=1000, gateway_factory=_factory(_service({}, []), []))
    with pytest.raises(RuntimeError):
        session.get(SERVICE)


def test_the_log_of_the_pages_names_no_path_query_or_type_field_by_field(tmp_path: Path,
                                                                         caplog: pytest.LogCaptureFixture) -> None:
    """A17: the address of a service holds its type and may hold an area; only host, kind and numbers are logged."""
    caplog.set_level(logging.DEBUG)
    pages = {"0": httpx.Response(200, content=b'{"type": "FeatureCollection", "features": []}')}
    with PageSession(SERVICE, pacer=Turns(), max_small_bytes=1000,
                     gateway_factory=_factory(_service(pages, []), [])) as session:
        session.download(SERVICE + "&STARTINDEX=0&BBOX=11.1,48.1,11.2,48.2", tmp_path / "p.part", max_bytes=1000)
    lines = [record for record in caplog.records if record.getMessage() == "gateway request"]
    assert lines, "the gateway logs its requests"
    for record in lines:
        assert record.gateway_path is None and record.gateway_host == HOST
        fields = {key: value for key, value in vars(record).items() if key.startswith("gateway_")}
        for key, value in fields.items():
            text = str(value)
            assert "roads" not in text and "wfs" not in text.lower() and "48.1" not in text, key
    for record in caplog.records:
        assert "TYPENAMES" not in record.getMessage() and "STARTINDEX" not in record.getMessage()
