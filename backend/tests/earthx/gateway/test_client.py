"""What the client does with limits, errors, redirects and repetition."""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import logging
import re
import ssl
from collections.abc import AsyncIterator, Callable

import httpx
import pytest

from earthx.gateway import (
    LOG_PATHS_ENV,
    AddressRejected,
    HostResting,
    Policy,
    UrlRejected,
    UrlTooLong,
    client,
    day_key,
    log_paths_from_env,
)
from earthx.gateway.client import Gateway, GatewayResponse
from earthx.gateway.errors import ResponseTooLarge, TooManyRedirects, UpstreamError, UpstreamTimeout
from tests.conftest import format_without_timestamp, own_log_text

HOST = "earth-search.aws.element84.com"
OTHER = "cdn.example.org"
URL = f"https://{HOST}/v1/search"
POLICY = Policy(allowed_hosts=frozenset({HOST, OTHER}))

pytestmark = pytest.mark.anyio


def public(host: str, port: int) -> tuple[str, ...]:
    return ("93.184.216.34",)


def build(handler: Callable, policy: Policy = POLICY, resolve: Callable = public) -> tuple[Gateway, list[float]]:
    """A gateway whose transport, resolver and waiting are all under test control."""
    delays: list[float] = []

    async def sleep(seconds: float) -> None:
        delays.append(seconds)

    return Gateway(policy, transport=httpx.MockTransport(handler), resolve=resolve, sleep=sleep), delays


def replies(*responses: httpx.Response) -> tuple[Callable, list[httpx.Request]]:
    """A handler that answers with the given responses in order, and keeps the requests."""
    seen: list[httpx.Request] = []
    queue = list(responses)

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return queue.pop(0) if len(queue) > 1 else queue[0]

    return handler, seen


async def test_a_plain_get_comes_back_as_a_gateway_response() -> None:
    handler, _ = replies(httpx.Response(200, json={"type": "FeatureCollection"}))
    gateway, _delays = build(handler)
    async with gateway:
        response = await gateway.get(URL)
    assert isinstance(response, GatewayResponse)
    assert response.status_code == 200
    assert response.json() == {"type": "FeatureCollection"}


async def test_the_query_string_is_assembled_by_the_gateway() -> None:
    handler, seen = replies(httpx.Response(200, json={}))
    gateway, _ = build(handler)
    async with gateway:
        await gateway.get(f"https://{HOST}/v1/aggregate", params={"intersects": "POLYGON", "limit": 10})
    assert dict(seen[0].url.params) == {"intersects": "POLYGON", "limit": "10"}


async def test_a_declared_body_over_the_limit_is_refused() -> None:
    handler, _ = replies(httpx.Response(200, content=b"x" * 3000))
    gateway, _ = build(handler, policy=Policy(allowed_hosts=frozenset({HOST}), max_response_bytes=2000))
    async with gateway:
        with pytest.raises(ResponseTooLarge) as raised:
            await gateway.get(URL)
    assert raised.value.limit == 2000


async def test_a_body_that_only_grows_while_reading_is_refused_too() -> None:
    async def body() -> AsyncIterator[bytes]:
        for _ in range(5):
            yield b"x" * 1000

    handler, _ = replies(httpx.Response(200, content=body()))
    gateway, _ = build(handler, policy=Policy(allowed_hosts=frozenset({HOST}), max_response_bytes=2000))
    async with gateway:
        with pytest.raises(ResponseTooLarge):
            await gateway.get(URL)


@pytest.mark.parametrize("status", [400, 404, 422])
async def test_an_answer_we_do_not_pass_on_keeps_its_status_code(status: int) -> None:
    handler, _ = replies(httpx.Response(status, text="datetime value is invalid"))
    gateway, _ = build(handler)
    async with gateway:
        with pytest.raises(UpstreamError) as raised:
            await gateway.get(URL)
    assert raised.value.status_code == status
    assert "datetime value is invalid" in raised.value.excerpt


async def test_a_304_is_an_answer_not_an_error() -> None:
    handler, _ = replies(httpx.Response(304, headers={"etag": 'W/"abc"'}))
    gateway, _ = build(handler)
    async with gateway:
        response = await gateway.get(URL)
    assert response.status_code == 304


async def test_a_503_is_tried_again_and_then_succeeds() -> None:
    handler, seen = replies(httpx.Response(503), httpx.Response(200, json={}))
    gateway, delays = build(handler)
    async with gateway:
        response = await gateway.get(URL)
    assert (response.status_code, len(seen), len(delays)) == (200, 2, 1)


async def test_three_failures_give_up_and_keep_the_status() -> None:
    handler, seen = replies(httpx.Response(503))
    gateway, delays = build(handler)
    async with gateway:
        with pytest.raises(UpstreamError) as raised:
            await gateway.get(URL)
    assert (raised.value.status_code, len(seen), len(delays)) == (503, 3, 2)


async def test_retry_after_is_obeyed_but_capped() -> None:
    handler, _ = replies(httpx.Response(429, headers={"retry-after": "120"}), httpx.Response(200, json={}))
    gateway, delays = build(handler)
    async with gateway:
        await gateway.get(URL)
    assert delays == [10.0]


async def test_a_harvest_policy_hands_a_429_back_at_once_with_its_retry_after() -> None:
    # Otto, 18.11.2026: the harvest waits minutes on its own instead of three tries in the crawl-delay beat.
    handler, seen = replies(httpx.Response(429, headers={"retry-after": "600"}), httpx.Response(200, json={}))
    gateway, delays = build(handler, Policy(allowed_hosts=frozenset({HOST}), retry_rate_limited=False))
    async with gateway:
        with pytest.raises(UpstreamError) as raised:
            await gateway.get(URL)
    assert (raised.value.status_code, raised.value.retry_after, len(seen), delays) == (429, "600", 1, [])


async def test_a_harvest_policy_still_tries_a_503_again() -> None:
    handler, seen = replies(httpx.Response(503), httpx.Response(200, json={}))
    gateway, _ = build(handler, Policy(allowed_hosts=frozenset({HOST}), retry_rate_limited=False))
    async with gateway:
        assert (await gateway.get(URL)).status_code == 200
    assert len(seen) == 2


async def test_a_get_the_caller_marks_unsafe_to_repeat_is_not_retried() -> None:
    """M3-07a: a caller with its own request budget (the shared rate slot) can opt a
    GET out of the retry every other GET gets by default."""
    handler, seen = replies(httpx.Response(503))
    gateway, delays = build(handler)
    async with gateway:
        with pytest.raises(UpstreamError):
            await gateway.get(URL, retry=False)
    assert (len(seen), len(delays)) == (1, 0)


async def test_a_post_is_not_repeated_unless_the_caller_allows_it() -> None:
    handler, seen = replies(httpx.Response(503))
    gateway, _ = build(handler)
    async with gateway:
        with pytest.raises(UpstreamError):
            await gateway.post_json(URL, json={"limit": 10})
    assert len(seen) == 1


async def test_a_post_the_caller_calls_safe_is_repeated() -> None:
    handler, seen = replies(httpx.Response(503), httpx.Response(200, json={}))
    gateway, _ = build(handler)
    async with gateway:
        await gateway.post_json(URL, json={"limit": 10}, retry=True)
    assert len(seen) == 2


async def test_a_source_that_does_not_answer_in_time_is_a_timeout() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("too slow")

    gateway, delays = build(handler)
    async with gateway:
        with pytest.raises(UpstreamTimeout):
            await gateway.get(URL)
    assert len(delays) == 2


def redirecting(location: str, status: int = 302) -> tuple[Callable, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path == "/v1/search":
            return httpx.Response(status, headers={"location": location})
        return httpx.Response(200, json={"hop": request.url.path})

    return handler, seen


async def test_a_redirect_within_the_allowlist_is_followed() -> None:
    handler, seen = redirecting(f"https://{OTHER}/v1/items")
    gateway, _ = build(handler)
    async with gateway:
        response = await gateway.get(URL)
    assert response.json() == {"hop": "/v1/items"}
    assert [request.headers["host"] for request in seen] == [HOST, OTHER]
    # Where the link landed (M5-67): the address after the redirects, the host a name, never the resolved address.
    assert response.url == f"https://{OTHER}/v1/items"


async def test_a_response_without_a_redirect_names_its_own_address() -> None:
    handler, _ = replies(httpx.Response(200, json={}))
    gateway, _ = build(handler)
    async with gateway:
        response = await gateway.get(URL, params={"limit": 1})
    assert response.url == f"{URL}?limit=1"


@pytest.mark.parametrize("location", ["https://evil.tld/v1", f"http://{OTHER}/v1", f"https://{OTHER}:8443/v1"])
async def test_a_redirect_that_leaves_the_rules_is_refused(location: str) -> None:
    handler, _ = redirecting(location)
    gateway, _ = build(handler)
    async with gateway:
        with pytest.raises(UrlRejected):
            await gateway.get(URL)


async def test_a_redirect_to_a_private_address_is_refused() -> None:
    def resolve(host: str, port: int) -> tuple[str, ...]:
        return ("10.0.0.1",) if host == OTHER else ("93.184.216.34",)

    handler, _ = redirecting(f"https://{OTHER}/v1/items")
    gateway, _ = build(handler, resolve=resolve)
    async with gateway:
        with pytest.raises(AddressRejected):
            await gateway.get(URL)


async def test_a_redirect_chain_past_the_limit_is_refused() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"location": f"https://{HOST}/v1/search"})

    gateway, _ = build(handler)
    async with gateway:
        with pytest.raises(TooManyRedirects):
            await gateway.get(URL)


@pytest.mark.parametrize("status", [301, 302, 303])
async def test_a_redirect_that_would_drop_the_body_is_refused(status: int) -> None:
    """Changed while reviewing M1-06, where the consequence became visible.

    Turning `POST /search` into a GET drops the search body, and the source answers
    with an unfiltered default page. The caller cannot tell that from its own
    results, so it gets an error instead of a plausible wrong answer.
    """
    handler, seen = redirecting(f"https://{OTHER}/v1/items", status=status)
    gateway, _ = build(handler)
    async with gateway:
        with pytest.raises(UpstreamError) as error:
            await gateway.post_json(URL, json={"limit": 10})
    assert error.value.status_code == status
    assert [request.method for request in seen] == ["POST"]


@pytest.mark.parametrize("status", [301, 302, 303])
async def test_a_get_still_follows_these(status: int) -> None:
    """The refusal above is about a body, not about the status code.

    Assets on S3 and CDNs routinely answer a GET with a 302, and a GET has nothing
    that following could drop — so nothing changes for the reader path (M2).
    """
    handler, seen = redirecting(f"https://{OTHER}/v1/items", status=status)
    gateway, _ = build(handler)
    async with gateway:
        response = await gateway.get(URL)
    assert response.json() == {"hop": "/v1/items"}
    assert [request.method for request in seen] == ["GET", "GET"]


@pytest.mark.parametrize("status", [307, 308])
async def test_a_redirect_that_keeps_the_body_is_followed(status: int) -> None:
    """307 and 308 carry method and body over, so nothing is lost by following."""
    handler, seen = redirecting(f"https://{OTHER}/v1/items", status=status)
    gateway, _ = build(handler)
    async with gateway:
        response = await gateway.post_json(URL, json={"limit": 10})
    assert response.json() == {"hop": "/v1/items"}
    assert [request.method for request in seen] == ["POST", "POST"]
    assert json.loads(seen[1].content) == {"limit": 10}


async def test_only_six_requests_reach_one_host_at_a_time() -> None:
    live = 0
    peak = 0
    crowded = asyncio.Event()
    release = asyncio.Event()

    async def handler(request: httpx.Request) -> httpx.Response:
        nonlocal live, peak
        live += 1
        peak = max(peak, live)
        if live >= POLICY.max_connections_per_host:
            crowded.set()
        await release.wait()
        live -= 1
        return httpx.Response(200, json={})

    gateway, _ = build(handler)
    async with gateway:
        requests = [asyncio.create_task(gateway.get(URL)) for _ in range(12)]
        await asyncio.wait_for(crowded.wait(), timeout=2)
        await asyncio.sleep(0.05)  # long enough for a seventh to slip through, if it could
        assert live == POLICY.max_connections_per_host
        release.set()
        await asyncio.gather(*requests)
    assert peak == POLICY.max_connections_per_host


async def test_the_aoi_never_reaches_the_log(caplog: pytest.LogCaptureFixture) -> None:
    handler, _ = replies(httpx.Response(200, json={}))
    gateway, _ = build(handler)
    with caplog.at_level(logging.INFO, logger="earthx.gateway"):
        async with gateway:
            await gateway.get(f"https://{HOST}/v1/aggregate", params={"intersects": "POINT(7.1234 51.5678)"})

    written = " ".join(own_log_text(record) for record in caplog.records)
    assert "51.5678" not in written
    assert "7.1234" not in written
    assert caplog.records[0].gateway_host == HOST
    assert caplog.records[0].gateway_query_sha


async def test_a_policy_without_paths_logs_the_host_alone(caplog: pytest.LogCaptureFixture) -> None:
    handler, _ = replies(httpx.Response(200, content=b"png"))
    gateway, _ = build(handler, Policy(allowed_hosts=frozenset({HOST}), log_paths=False))
    with caplog.at_level(logging.INFO, logger="earthx.gateway"):
        async with gateway:
            await gateway.get(f"https://{HOST}/wmts/roads/standard/gm/12/1420/2140.png")
    written = " ".join(own_log_text(record) for record in caplog.records)
    assert "1420" not in written and "2140" not in written and "/wmts" not in written
    assert caplog.records[0].gateway_host == HOST and caplog.records[0].gateway_path is None


async def test_the_crawl_delay_of_a_host_is_known_once_its_robots_txt_was_read() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nCrawl-delay: 5\n")
        return httpx.Response(200, content=b"ok")

    gateway, _ = build(handler, Policy(allowed_hosts=frozenset({HOST}), obey_robots=True))
    assert gateway.crawl_delay(HOST) is None
    async with gateway:
        await gateway.get(f"https://{HOST}/v1/search")
    assert gateway.crawl_delay(HOST) == 5.0 and gateway.crawl_delay(f"{HOST.upper()}.") == 5.0
    assert gateway.crawl_delay(OTHER) is None


async def test_the_load_on_an_address_is_counted_by_host_and_minute_and_retries_count_too() -> None:
    """A13 F13: two names on one address, the requests per address and minute, kept in memory only."""
    now = [120.0]
    handler, _ = replies(httpx.Response(503), httpx.Response(200, content=b"ok"))
    gateway = Gateway(POLICY, transport=httpx.MockTransport(handler), resolve=public, sleep=lambda _: asyncio.sleep(0),
                      clock=lambda: now[0])
    async with gateway:
        await gateway.get(URL)  # a 503 and its retry: two requests
        now[0] = 200.0
        await gateway.get(f"https://{OTHER}/a")
    load = gateway.address_load()
    assert load == {("93.184.216.34", HOST, 2): 2, ("93.184.216.34", OTHER, 3): 1}
    load.clear()  # a copy: the caller cannot change what the gateway holds
    assert len(gateway.address_load()) == 2


async def test_a_request_the_policy_refuses_is_not_counted_as_load() -> None:
    handler, _ = replies(httpx.Response(200, content=b"ok"))
    gateway, _ = build(handler)
    async with gateway:
        with pytest.raises(UrlRejected):
            await gateway.get("https://not-allowed.example.org/")
    assert gateway.address_load() == {}


async def test_each_host_has_a_pool_of_its_own_even_on_one_address() -> None:
    handler, seen = replies(httpx.Response(200, content=b"ok"))
    gateway, _ = build(handler)  # both names resolve to the same address
    async with gateway:
        await gateway.get(f"https://{HOST}/a")
        await gateway.get(f"https://{OTHER}/b")
        assert gateway._client_for(HOST) is not gateway._client_for(OTHER)
    assert [(r.url.host, r.headers["host"], r.extensions["sni_hostname"]) for r in seen] == [
        ("93.184.216.34", HOST, HOST), ("93.184.216.34", OTHER, OTHER)]
    assert gateway.is_closed


async def test_a_misdirected_answer_is_sent_once_more_on_a_fresh_pool() -> None:
    handler, seen = replies(httpx.Response(421), httpx.Response(200, content=b"ok"))
    gateway, _ = build(handler)
    async with gateway:
        first = gateway._client_for(HOST)
        response = await gateway.get(f"https://{HOST}/a", retry=False)
        assert response.content == b"ok" and len(seen) == 2
        assert gateway._client_for(HOST) is not first


async def test_a_misdirected_answer_twice_is_raised_and_is_no_failure_of_the_host() -> None:
    class Reports:
        def __init__(self) -> None:
            self.failed: list[bool] = []

        async def reserve(self, host: str, interval_s: float, max_wait_s: float) -> float:
            return 0.0

        async def pause_left(self, host: str) -> float:
            return 0.0

        async def report(self, host: str, *, failed: bool, retry_after_s: float | None = None) -> None:
            self.failed.append(failed)

        def place(self, host: str, cap: int):
            return contextlib.nullcontext()

    reports = Reports()
    handler, seen = replies(httpx.Response(421))
    gateway = Gateway(POLICY, transport=httpx.MockTransport(handler), resolve=public, coordinator=reports)
    async with gateway:
        with pytest.raises(UpstreamError) as raised:
            await gateway.get(f"https://{HOST}/a")
    assert raised.value.status_code == 421 and len(seen) == 2 and reports.failed == [False, False]


async def test_a_misdirected_robots_txt_lets_the_host_rest_rather_than_allow_all() -> None:
    handler, seen = replies(httpx.Response(421))
    gateway, _ = build(handler, Policy(allowed_hosts=frozenset({HOST}), obey_robots=True))
    async with gateway:
        with pytest.raises(HostResting):
            await gateway.get(f"https://{HOST}/a")
    assert {r.url.path for r in seen} == {"/robots.txt"}


class TestQueryDigestIsKeyedNotAPlainHash:
    """Review of PR #85: a bbox's four floats come off a map UI with limited
    precision over a bounded range — small enough that a plain, unsalted hash of
    the query string can be brute-forced by recomputing it over candidate bboxes.
    The query's digest must be an HMAC keyed with a secret that never leaves the
    process, not `sha256(query)` on its own; since M6-16 (L4 = 1) the key of the day.
    """

    async def _logged(self, caplog: pytest.LogCaptureFixture, **params: str) -> logging.LogRecord:
        handler, _ = replies(httpx.Response(200, json={}))
        gateway, _ = build(handler)
        caplog.clear()
        with caplog.at_level(logging.INFO, logger="earthx.gateway"):
            async with gateway:
                await gateway.get(f"https://{HOST}/v1/aggregate", params=params)
        return caplog.records[0]

    async def test_the_digest_is_not_a_plain_sha256_of_the_query_string(self, caplog: pytest.LogCaptureFixture) -> None:
        record = await self._logged(caplog, bbox="5.1,45.2,15.3,55.4")
        query = httpx.URL(f"https://{HOST}/v1/aggregate", params={"bbox": "5.1,45.2,15.3,55.4"}).query
        assert record.gateway_query_sha == day_key.digest(query)
        assert record.gateway_query_sha != hashlib.sha256(query).hexdigest()[:12]

    async def test_the_same_query_digests_the_same_way_within_one_day(self, caplog: pytest.LogCaptureFixture) -> None:
        first = await self._logged(caplog, bbox="5.1,45.2,15.3,55.4")
        second = await self._logged(caplog, bbox="5.1,45.2,15.3,55.4")
        assert first.gateway_query_sha == second.gateway_query_sha

    async def test_no_query_has_no_digest(self, caplog: pytest.LogCaptureFixture) -> None:
        assert (await self._logged(caplog)).gateway_query_sha == ""


class TestThePathIsLoggedAsAnHmacOfTheDay:
    """M6-16 E2: a process that fetches for users logs an HMAC of the path, never the path; the harvest logs the path."""

    PATH = "/collections/ds-1/items/FANGWERT_SZENE_GATEWAY/asset.tif"

    async def _logged(self, caplog: pytest.LogCaptureFixture, policy: Policy | None = None) -> logging.LogRecord:
        handler, _ = replies(httpx.Response(200, content=b"x"))
        gateway, _ = build(handler, policy)
        caplog.clear()
        with caplog.at_level(logging.INFO, logger="earthx.gateway"):
            async with gateway:
                await gateway.get(f"https://{HOST}{self.PATH}")
        return caplog.records[0]

    async def test_without_the_setting_the_path_is_an_hmac(
        self, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv(LOG_PATHS_ENV, raising=False)
        record = await self._logged(caplog, Policy(allowed_hosts=frozenset({HOST})))
        assert record.gateway_path is None
        assert record.gateway_path_hmac == day_key.digest(self.PATH)
        assert re.fullmatch(r"[0-9a-f]{12}", record.gateway_path_hmac)
        assert "FANGWERT" not in format_without_timestamp(record)

    async def test_a_harvest_logs_the_path_and_no_hmac(
        self, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv(LOG_PATHS_ENV, "on")
        record = await self._logged(caplog, Policy(allowed_hosts=frozenset({HOST})))
        assert record.gateway_path == self.PATH
        assert record.gateway_path_hmac is None

    async def test_a_policy_that_says_off_wins_over_the_process(
        self, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv(LOG_PATHS_ENV, "on")
        record = await self._logged(caplog, Policy(allowed_hosts=frozenset({HOST}), log_paths=False))
        assert record.gateway_path is None and record.gateway_path_hmac


@pytest.mark.parametrize(
    ("value", "logs"),
    [
        ("on", True),
        (" on ", True),
        ("ON", False),
        ("1", False),
        ("yes", False),
        ("true", False),
        ("", False),
        ("off", False),
    ],
)
def test_only_on_turns_the_paths_on(value: str, logs: bool) -> None:
    assert log_paths_from_env({LOG_PATHS_ENV: value}) is logs
    assert log_paths_from_env({}) is False


class TestTheQueryStringStaysOurRefusal:
    """A long query string is refused in our words, not in httpx's (M2-05).

    The coverage aggregation puts an AOI into the query string, because
    ``/aggregate`` takes no POST (adr/0004 §3.1). adr/0004 §3.4 tells the caller to
    simplify and say so when the URL gets too long — which only works if the refusal
    it catches is ``UrlTooLong`` in every case, including the ones ``httpx`` would
    refuse on its own before ``check_url`` ever runs.
    """

    async def test_a_query_string_over_the_policy_limit_is_refused(self) -> None:
        handler, seen = replies(httpx.Response(200, json={}))
        gateway, _delays = build(handler)
        async with gateway:
            with pytest.raises(UrlTooLong):
                await gateway.get(URL, params={"intersects": "x" * (POLICY.max_url_bytes + 100)})
        assert seen == []

    async def test_a_query_string_over_the_httpx_limit_is_refused_the_same_way(self) -> None:
        """Without the conversion this raises ``httpx.InvalidURL`` through the seam."""
        handler, seen = replies(httpx.Response(200, json={}))
        gateway, _delays = build(handler)
        async with gateway:
            with pytest.raises(UrlTooLong) as raised:
                await gateway.get(URL, params={"intersects": "x" * 100_000})
        assert seen == []
        assert raised.value.limit == POLICY.max_url_bytes
        assert raised.value.length > raised.value.limit

    async def test_no_refusal_repeats_the_query_string(self) -> None:
        """projektplan.md 7, point 6: the AOI belongs in neither a log nor a traceback."""
        handler, _ = replies(httpx.Response(200, json={}))
        gateway, _delays = build(handler)
        area = "5.25,45.75,15.25,55.75" + "x" * 100_000
        async with gateway:
            with pytest.raises(UrlTooLong) as raised:
                await gateway.get(URL, params={"intersects": area})
        assert "45.75" not in str(raised.value)

    async def test_a_malformed_url_is_not_called_too_long(self) -> None:
        """httpx raises the same error for a bad host as for a long URL.

        Calling both "too long" would send the coverage adapter of adr/0004 §3.4 off
        shrinking an AOI that was never the problem, so the two are told apart.
        """
        handler, seen = replies(httpx.Response(200, json={}))
        gateway, _delays = build(handler)
        async with gateway:
            with pytest.raises(UrlRejected) as raised:
                await gateway.get("https://earth-search.aws.element84.com:notanumber/v1", params={"a": "b"})
        assert seen == []
        # Pins the refusal to the assembly step: check_url would word it differently.
        assert "cannot be assembled" in str(raised.value)


async def test_a_host_may_have_a_longer_read_timeout() -> None:
    # Otto, 19.11.2026: hosts.yaml timeout_s; the other hosts keep the policy's default.
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={})

    policy = Policy(allowed_hosts=frozenset({HOST, OTHER}), host_read_timeouts={HOST: 60})
    gateway, _ = build(handler, policy)
    async with gateway:
        first = await gateway.get(URL)
        await gateway.get(f"https://{OTHER}/x")
    assert [request.extensions["timeout"]["read"] for request in seen] == [60.0, 15.0]
    assert first.elapsed_s >= 0.0


@pytest.mark.parametrize("value", [0, 0.5, 301, True, "60"])
def test_a_read_timeout_is_one_to_three_hundred_seconds(value: object) -> None:
    with pytest.raises(ValueError, match="read timeout"):
        Policy(allowed_hosts=frozenset({HOST}), host_read_timeouts={HOST: value})  # type: ignore[dict-item]


def test_a_subdomain_takes_its_parents_read_timeout() -> None:
    policy = Policy(allowed_hosts=frozenset({"example.org"}), host_read_timeouts={"example.org": 40})
    assert (policy.read_timeout_for("api.example.org"), policy.read_timeout_for("other.org")) == (40.0, 15.0)


async def test_the_gateway_asks_for_a_compressed_answer() -> None:
    # Otto, 19.11.2026: opendata.swiss answers uncompressed; the gateway does ask for gzip (httpx's default, kept).
    handler, seen = replies(httpx.Response(200, json={}))
    gateway, _ = build(handler)
    async with gateway:
        await gateway.get(URL)
    assert "gzip" in seen[0].headers["accept-encoding"]


def _raised_from(cause: BaseException) -> httpx.ConnectError:
    try:
        try:
            raise cause
        except BaseException as inner:
            raise httpx.ConnectError("connect failed") from inner
    except httpx.ConnectError as outer:
        return outer


def test_a_failed_tls_handshake_is_logged_apart_from_a_dropped_connection() -> None:
    # A3b: the log of a run told only "transport"; a certificate or protocol we do not take is now "tls". M6-30 V1: a
    # connect that fails otherwise is "unreachable", and a connection dropped later stays "transport".
    assert client._failure_kind(_raised_from(ssl.SSLCertVerificationError("unable to get issuer"))) == "tls"
    assert client._failure_kind(_raised_from(ConnectionResetError())) == "unreachable"
    assert client._failure_kind(httpx.ReadError("reset")) == "transport"


async def test_a_timeout_names_what_the_request_was_for(caplog: pytest.LogCaptureFixture) -> None:
    # A3b: the log of a run tells a capabilities document, an overview, a tile and robots.txt apart on a timeout.
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow")

    gateway, _ = build(handler)
    async with gateway:
        with caplog.at_level(logging.INFO, logger="earthx.gateway"):
            with pytest.raises(UpstreamTimeout):
                await gateway.get(URL, params={"bbox": "1,2,3,4"}, retry=False, kind="overview")
            with pytest.raises(UpstreamTimeout):
                await gateway.get(URL, retry=False)
    kinds = [(record.gateway_kind, record.gateway_error) for record in caplog.records]
    assert kinds == [("overview", "read_timeout"), (None, "read_timeout")]
    assert "1,2,3,4" not in " ".join(own_log_text(record) for record in caplog.records)


async def test_robots_txt_is_named_as_such_and_a_kind_is_only_a_short_code(caplog: pytest.LogCaptureFixture) -> None:
    handler, _ = replies(httpx.Response(200, text="User-agent: *\nAllow: /\n"))
    gateway, _ = build(handler, Policy(allowed_hosts=frozenset({HOST}), obey_robots=True))
    async with gateway:
        with caplog.at_level(logging.INFO, logger="earthx.gateway"):
            await gateway.get(URL, kind="tile")
        with pytest.raises(ValueError, match="short code"):
            await gateway.get(URL, kind="tile for entry-1")
    assert [record.gateway_kind for record in caplog.records] == ["robots", "tile"]
