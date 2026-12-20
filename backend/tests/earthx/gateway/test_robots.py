"""robots.txt after RFC 9309: the parser alone, and the gateway that asks it (M5-18 §3.3)."""

from __future__ import annotations

import asyncio
import hashlib

import httpx
import pytest

from earthx.gateway import HostResting, Policy, RobotsDisallowed, RobotsRules, UrlRejected
from earthx.gateway.client import MAX_ATTEMPTS, Gateway
from earthx.gateway.errors import AddressBusy, GuardClosed
from earthx.gateway.robots import MAX_ROBOTS_BYTES, robots_fingerprint

HOST = "catalog.example.org"
OTHER = "mirror.example.net"
AGENT = "EarthX/0.1 (+https://github.com/oscipal/earthX)"

pytestmark = pytest.mark.anyio


def rules(text: str, product: str = "EarthX") -> RobotsRules:
    return RobotsRules.parse(text.encode(), product)


class TestParser:
    def test_our_group_wins_over_the_star_group(self) -> None:
        parsed = rules("User-agent: *\nDisallow: /\n\nUser-agent: earthx\nDisallow: /private\n")
        assert parsed.allows("/collections")
        assert not parsed.allows("/private/x")

    def test_the_star_group_applies_without_ours(self) -> None:
        parsed = rules("User-agent: OtherBot\nDisallow: /\n\nUser-agent: *\nDisallow: /search\n")
        assert parsed.allows("/collections")
        assert not parsed.allows("/search?q=1")

    def test_no_matching_group_allows_everything(self) -> None:
        assert rules("User-agent: OtherBot\nDisallow: /\n").allows("/anything")

    def test_two_groups_for_us_are_merged(self) -> None:
        parsed = rules("User-agent: EarthX\nDisallow: /a\n\nUser-agent: EARTHX\nDisallow: /b\n")
        assert not parsed.allows("/a")
        assert not parsed.allows("/b")

    def test_consecutive_agent_lines_share_one_group(self) -> None:
        parsed = rules("User-agent: OtherBot\nUser-agent: EarthX\nDisallow: /x\n")
        assert not parsed.allows("/x")

    def test_the_longest_rule_decides(self) -> None:
        parsed = rules("User-agent: *\nDisallow: /data\nAllow: /data/public\n")
        assert parsed.allows("/data/public/x")
        assert not parsed.allows("/data/private")

    def test_allow_wins_a_tie(self) -> None:
        assert rules("User-agent: *\nDisallow: /page\nAllow: /page\n").allows("/page")

    def test_star_and_dollar_in_paths(self) -> None:
        parsed = rules("User-agent: *\nDisallow: /*.json$\nDisallow: /tmp*/cache\n")
        assert not parsed.allows("/a/b.json")
        assert parsed.allows("/a/b.json?x=1")
        assert not parsed.allows("/tmp-1/cache/z")

    def test_percent_encoding_compares_in_one_spelling(self) -> None:
        parsed = rules("User-agent: *\nDisallow: /karte/über\nDisallow: /a%3cb\n")
        assert not parsed.allows("/karte/%C3%BCber")
        assert not parsed.allows("/a%3Cb")

    def test_an_empty_disallow_allows_everything(self) -> None:
        assert rules("User-agent: *\nDisallow:\n").allows("/x")

    def test_comments_unknown_lines_and_sitemaps_are_skipped(self) -> None:
        text = "# hello\nSitemap: https://x/s.xml\nUser-agent: * # all\nNoise\nFoo: bar\nDisallow: /x # no\n"
        assert not rules(text).allows("/x")

    def test_rules_before_any_agent_line_belong_to_no_group(self) -> None:
        assert rules("Disallow: /\nUser-agent: OtherBot\n").allows("/x")

    def test_robots_txt_itself_is_never_disallowed(self) -> None:
        assert rules("User-agent: *\nDisallow: /\n").allows("/robots.txt")

    def test_an_empty_file_allows_everything(self) -> None:
        assert RobotsRules.parse(b"", "EarthX").allows("/x")

    def test_binary_garbage_does_not_crash(self) -> None:
        assert RobotsRules.parse(bytes(range(256)) * 4, "EarthX").allows("/x")

    def test_only_the_first_500_kib_count(self) -> None:
        padding = b"# " + b"x" * MAX_ROBOTS_BYTES + b"\n"
        parsed = RobotsRules.parse(b"User-agent: *\nDisallow: /a\n" + padding + b"Disallow: /b\n", "EarthX")
        assert not parsed.allows("/a")
        assert parsed.allows("/b")

    @pytest.mark.parametrize(("value", "delay"), [("2", 2.0), ("0.5", 0.5), ("soon", None), ("-3", None)])
    def test_crawl_delay(self, value: str, delay: float | None) -> None:
        assert rules(f"User-agent: *\nCrawl-delay: {value}\n").crawl_delay == delay


def public(host: str, port: int) -> tuple[str, ...]:
    return ("93.184.216.34",)


class Source:
    """Answers robots.txt per host as configured and records every request."""

    def __init__(self, robots: dict[str, httpx.Response | Exception]) -> None:
        self.robots = robots
        self.seen: list[str] = []
        self.now = 0.0

    def handle(self, request: httpx.Request) -> httpx.Response:
        host = request.headers["host"]
        self.seen.append(f"{host}{request.url.raw_path.decode()}")
        if request.url.path == "/robots.txt":
            answer = self.robots[host]
            if isinstance(answer, Exception):
                raise answer
            return answer
        return httpx.Response(200, json={})

    def clock(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.now += seconds
        await asyncio.sleep(0)

    def gateway(self, policy: Policy) -> Gateway:
        return Gateway(
            policy, transport=httpx.MockTransport(self.handle), resolve=public, sleep=self.sleep, clock=self.clock
        )


def obeying(*hosts: str, **limits: object) -> Policy:
    return Policy(allowed_hosts=frozenset(hosts or {HOST}), user_agent=AGENT, obey_robots=True, **limits)  # type: ignore[arg-type]


def text(body: str) -> httpx.Response:
    return httpx.Response(200, text=body)


class TestGateway:
    async def test_a_disallowed_path_is_never_requested(self) -> None:
        source = Source({HOST: text("User-agent: EarthX\nDisallow: /private\n")})
        async with source.gateway(obeying()) as gateway:
            with pytest.raises(RobotsDisallowed) as raised:
                await gateway.get(f"https://{HOST}/private/x", params={"bbox": "1,2,3,4"})
            await gateway.get(f"https://{HOST}/collections")
        assert source.seen == [f"{HOST}/robots.txt", f"{HOST}/collections"]
        assert isinstance(raised.value, UrlRejected)
        assert "private" not in str(raised.value)
        assert "bbox" not in str(raised.value)

    async def test_the_query_counts_for_the_rule(self) -> None:
        source = Source({HOST: text("User-agent: *\nDisallow: /search?*page=\n")})
        async with source.gateway(obeying()) as gateway:
            with pytest.raises(RobotsDisallowed):
                await gateway.get(f"https://{HOST}/search", params={"q": "x", "page": "2"})
            await gateway.get(f"https://{HOST}/search", params={"q": "x"})

    async def test_robots_txt_is_read_once_per_host(self) -> None:
        source = Source({HOST: text("User-agent: *\nAllow: /\n")})
        async with source.gateway(obeying()) as gateway:
            await asyncio.gather(*(gateway.get(f"https://{HOST}/{index}") for index in range(4)))
        assert source.seen.count(f"{HOST}/robots.txt") == 1

    async def test_after_24_hours_it_is_read_again(self) -> None:
        source = Source({HOST: text("User-agent: *\nAllow: /\n")})
        async with source.gateway(obeying()) as gateway:
            await gateway.get(f"https://{HOST}/a")
            source.now += 24 * 3600
            await gateway.get(f"https://{HOST}/b")
        assert source.seen.count(f"{HOST}/robots.txt") == 2

    @pytest.mark.parametrize("status", [401, 403, 404, 410])
    async def test_a_4xx_allows_everything(self, status: int) -> None:
        source = Source({HOST: httpx.Response(status)})
        async with source.gateway(obeying()) as gateway:
            await gateway.get(f"https://{HOST}/anything")
        assert source.seen[-1] == f"{HOST}/anything"

    @pytest.mark.parametrize(
        "answer",
        [
            pytest.param(httpx.Response(429), id="429"),
            pytest.param(httpx.Response(500), id="500"),
            pytest.param(httpx.Response(503), id="503"),
            pytest.param(httpx.ReadTimeout("slow"), id="timeout"),
            pytest.param(httpx.ConnectError("refused"), id="unreachable"),
            pytest.param(httpx.Response(302), id="redirect-without-location"),
            pytest.param(httpx.Response(302, headers={"location": "http://elsewhere.example.com/robots.txt"}),
                         id="off-list-over-http"),
        ],
    )
    async def test_an_unreadable_robots_txt_lets_the_host_rest(self, answer: httpx.Response | Exception) -> None:
        source = Source({HOST: answer})
        async with source.gateway(obeying()) as gateway:
            for _ in range(2):
                with pytest.raises(HostResting) as raised:
                    await gateway.get(f"https://{HOST}/collections")
        # Tried again like any request (A3b), then the answer holds for the run: nothing else is asked.
        assert set(source.seen) == {f"{HOST}/robots.txt"} and len(source.seen) <= MAX_ATTEMPTS
        assert raised.value.host == HOST
        assert "collections" not in str(raised.value)

    async def test_one_dropped_connection_to_robots_txt_does_not_let_the_host_rest(self) -> None:
        answers: list[httpx.Response | Exception] = [httpx.ConnectError("reset"), text("User-agent: *\nAllow: /\n")]

        class Flaky(Source):
            def handle(self, request: httpx.Request) -> httpx.Response:
                if request.url.path == "/robots.txt":
                    self.robots[HOST] = answers.pop(0)
                return super().handle(request)

        source = Flaky({})
        async with source.gateway(obeying()) as gateway:
            await gateway.get(f"https://{HOST}/collections")
        assert source.seen == [f"{HOST}/robots.txt", f"{HOST}/robots.txt", f"{HOST}/collections"]

    async def test_a_robots_txt_redirected_to_another_host_is_followed_and_obeyed(self) -> None:
        # RFC 9309 §2.3.1.2, Otto A3 F12: up to five hops, to any host, only to read the rules.
        moved = httpx.Response(302, headers={"location": "https://rules.example.com/robots.txt"})
        source = Source({HOST: moved, "rules.example.com": text("User-agent: *\nDisallow: /collections\n")})
        async with source.gateway(obeying()) as gateway:
            with pytest.raises(RobotsDisallowed):
                await gateway.get(f"https://{HOST}/collections")
            await gateway.get(f"https://{HOST}/items")
        assert source.seen == [f"{HOST}/robots.txt", "rules.example.com/robots.txt", f"{HOST}/items"]

    async def test_only_the_rules_are_read_off_the_allowlist(self) -> None:
        moved = httpx.Response(302, headers={"location": "https://rules.example.com/robots.txt"})
        source = Source({HOST: moved, "rules.example.com": text("User-agent: *\nAllow: /\n")})
        async with source.gateway(obeying()) as gateway:
            await gateway.get(f"https://{HOST}/items")
            with pytest.raises(UrlRejected):
                await gateway.get("https://rules.example.com/data")

    async def test_a_robots_txt_redirected_to_a_private_address_lets_the_host_rest(self) -> None:
        moved = httpx.Response(302, headers={"location": "https://inside.example.com/robots.txt"})
        source = Source({HOST: moved, "inside.example.com": text("")})

        def resolve(host: str, port: int) -> tuple[str, ...]:
            return ("10.0.0.7",) if host == "inside.example.com" else ("93.184.216.34",)

        gateway = Gateway(obeying(), transport=httpx.MockTransport(source.handle), resolve=resolve, sleep=source.sleep,
                          clock=source.clock)
        async with gateway:
            with pytest.raises(HostResting):
                await gateway.get(f"https://{HOST}/collections")
        assert source.seen == [f"{HOST}/robots.txt"]

    async def test_more_than_five_redirects_of_a_robots_txt_let_the_host_rest(self) -> None:
        hops = {f"hop{n}.example.com": httpx.Response(302, headers={"location": f"https://hop{n + 1}.example.com/robots.txt"})
                for n in range(6)}
        source = Source({HOST: httpx.Response(302, headers={"location": "https://hop0.example.com/robots.txt"}), **hops})
        async with source.gateway(obeying()) as gateway:
            with pytest.raises(HostResting):
                await gateway.get(f"https://{HOST}/collections")
        assert len(source.seen) == 6

    async def test_more_redirects_than_the_limit_let_the_host_rest(self) -> None:
        loop = httpx.Response(302, headers={"location": f"https://{HOST}/robots.txt"})
        source = Source({HOST: loop})
        async with source.gateway(obeying()) as gateway:
            with pytest.raises(HostResting):
                await gateway.get(f"https://{HOST}/collections")

    async def test_a_resting_host_does_not_stop_another(self) -> None:
        source = Source({HOST: httpx.Response(500), OTHER: text("")})
        async with source.gateway(obeying(HOST, OTHER)) as gateway:
            with pytest.raises(HostResting):
                await gateway.get(f"https://{HOST}/a")
            await gateway.get(f"https://{OTHER}/a")
        assert source.seen[-1] == f"{OTHER}/a"

    async def test_every_redirect_hop_is_asked(self) -> None:
        source = Source({HOST: text(""), OTHER: text("User-agent: *\nDisallow: /blocked\n")})

        def handle(request: httpx.Request) -> httpx.Response:
            if request.headers["host"] == HOST and request.url.path == "/moved":
                source.seen.append(f"{HOST}/moved")
                return httpx.Response(302, headers={"location": f"https://{OTHER}/blocked"})
            return source.handle(request)

        policy = obeying(HOST, OTHER)
        gateway = Gateway(policy, transport=httpx.MockTransport(handle), resolve=public, sleep=source.sleep)
        async with gateway:
            with pytest.raises(RobotsDisallowed):
                await gateway.get(f"https://{HOST}/moved")
        assert f"{OTHER}/blocked" not in source.seen

    async def test_a_crawl_delay_raises_the_spacing(self) -> None:
        source = Source({HOST: text("User-agent: *\nCrawl-delay: 5\n")})
        starts: list[float] = []
        original = source.handle

        def handle(request: httpx.Request) -> httpx.Response:
            if request.url.path != "/robots.txt":
                starts.append(source.now)
            return original(request)

        gateway = Gateway(
            obeying(min_interval_s=1.0),
            transport=httpx.MockTransport(handle),
            resolve=public,
            sleep=source.sleep,
            clock=source.clock,
        )
        async with gateway:
            await gateway.get(f"https://{HOST}/a")
            await gateway.get(f"https://{HOST}/b")
        assert starts[1] - starts[0] >= 5.0

    async def test_a_crawl_delay_above_30_s_lets_the_host_rest(self) -> None:
        source = Source({HOST: text("User-agent: *\nCrawl-delay: 120\n")})
        async with source.gateway(obeying()) as gateway:
            with pytest.raises(HostResting) as resting:
                await gateway.get(f"https://{HOST}/a")
        assert resting.value.detail == "rest:crawl-delay-120"
        assert HOST not in resting.value.detail

    async def test_a_robots_txt_that_fails_names_its_status_as_why_the_host_rests(self) -> None:
        source = Source({HOST: httpx.Response(503)})
        async with source.gateway(obeying()) as gateway:
            with pytest.raises(HostResting) as resting:
                await gateway.get(f"https://{HOST}/a")
        assert resting.value.detail == "rest:robots-503"

    async def test_robots_txt_goes_out_with_our_user_agent(self) -> None:
        agents: list[str] = []

        def handle(request: httpx.Request) -> httpx.Response:
            agents.append(request.headers["user-agent"])
            return httpx.Response(200, text="")

        gateway = Gateway(obeying(), transport=httpx.MockTransport(handle), resolve=public)
        async with gateway:
            await gateway.get(f"https://{HOST}/a")
        assert agents == [AGENT, AGENT]

    async def test_without_the_switch_robots_txt_is_never_asked(self) -> None:
        source = Source({HOST: text("User-agent: *\nDisallow: /\n")})
        policy = Policy(allowed_hosts=frozenset({HOST}), user_agent=AGENT)
        async with source.gateway(policy) as gateway:
            await gateway.get(f"https://{HOST}/a")
            await gateway.head(f"https://{HOST}/b")
        assert source.seen == [f"{HOST}/a", f"{HOST}/b"]

    async def test_within_cannot_switch_robots_txt_off(self) -> None:
        source = Source({HOST: text("User-agent: *\nDisallow: /\n")})
        narrower = Policy(allowed_hosts=frozenset({HOST}), user_agent=AGENT)
        async with source.gateway(obeying()) as gateway:
            with pytest.raises(RobotsDisallowed):
                await gateway.head(f"https://{HOST}/a", within=narrower)


CKAN_ROBOTS = "User-agent: *\nDisallow: /api/\nDisallow: /dataset/rate/\nCrawl-delay: 10\n"


class TestException:
    """A waived Disallow for the documented metadata API of a harvest source (Otto, 18.11.2026; adr/0025 §6.2)."""

    async def test_the_exception_path_is_read_and_nothing_else_of_the_host(self) -> None:
        source = Source({HOST: text(CKAN_ROBOTS)})
        policy = obeying(robots_exceptions={HOST: ("/api/3/action/",)})
        async with source.gateway(policy) as gateway:
            await gateway.get(f"https://{HOST}/api/3/action/package_search", params={"rows": 100})
            for path in ("/api/2/rest/dataset", "/api/3/action", "/dataset/rate/x"):
                with pytest.raises(RobotsDisallowed):
                    await gateway.get(f"https://{HOST}{path}")
            assert gateway.robots_waived == {HOST}
        assert source.seen == [f"{HOST}/robots.txt", f"{HOST}/api/3/action/package_search?rows=100"]

    @pytest.mark.parametrize(
        "path",
        ["/api/3/action/../../admin", "/api/3/action/%2E%2E/%2E%2E/admin", "/api/3/action/./x/../../y"],
    )
    async def test_no_path_climbs_out_of_the_exception(self, path: str) -> None:
        source = Source({HOST: text(CKAN_ROBOTS)})
        async with source.gateway(obeying(robots_exceptions={HOST: ("/api/3/action/",)})) as gateway:
            with pytest.raises((RobotsDisallowed, UrlRejected)):
                await gateway.get(f"https://{HOST}{path}")
            assert gateway.robots_waived == set()

    async def test_the_exception_holds_for_its_host_only(self) -> None:
        sub = f"api.{HOST}"
        source = Source({HOST: text(CKAN_ROBOTS), sub: text(CKAN_ROBOTS)})
        async with source.gateway(obeying(HOST, robots_exceptions={HOST: ("/api/3/action/",)})) as gateway:
            with pytest.raises(RobotsDisallowed):
                await gateway.get(f"https://{sub}/api/3/action/package_search")

    async def test_without_an_exception_robots_txt_stays_strict(self) -> None:
        source = Source({HOST: text(CKAN_ROBOTS)})
        async with source.gateway(obeying()) as gateway:
            with pytest.raises(RobotsDisallowed):
                await gateway.get(f"https://{HOST}/api/3/action/package_search")
            assert gateway.robots_waived == set()

    async def test_an_allowed_path_is_no_waiver(self) -> None:
        source = Source({HOST: text("User-agent: *\nAllow: /\n")})
        async with source.gateway(obeying(robots_exceptions={HOST: ("/api/3/action/",)})) as gateway:
            await gateway.get(f"https://{HOST}/api/3/action/package_search")
            assert gateway.robots_waived == set()

    async def test_the_crawl_delay_holds_under_the_exception(self) -> None:
        # The larger of the source's interval (hosts.yaml) and the Crawl-delay spaces the requests.
        source = Source({HOST: text(CKAN_ROBOTS)})
        starts: list[float] = []
        original = source.handle

        def handle(request: httpx.Request) -> httpx.Response:
            if request.url.path != "/robots.txt":
                starts.append(source.now)
            return original(request)

        gateway = Gateway(
            obeying(host_intervals={HOST: 1.0}, robots_exceptions={HOST: ("/api/3/action/",)}),
            transport=httpx.MockTransport(handle),
            resolve=public,
            sleep=source.sleep,
            clock=source.clock,
        )
        async with gateway:
            await gateway.get(f"https://{HOST}/api/3/action/package_search", params={"start": 0})
            await gateway.get(f"https://{HOST}/api/3/action/package_search", params={"start": 99})
        assert starts[1] - starts[0] >= 10.0

    @pytest.mark.parametrize(
        "path", ["/", "", "api/3/", "/api/3", "/api/../x/", "/api/./x/", "/api//x/", "/api/3/?x=1/", "/api/%2e/", 5]
    )
    def test_an_exception_names_a_plain_path_prefix(self, path: object) -> None:
        with pytest.raises(ValueError, match="robots.txt exception"):
            obeying(robots_exceptions={HOST: (path,)})  # type: ignore[arg-type]


# --- what decided, without the path (A4, Otto 01.12.2026) -------------------------------------------------------------

from earthx.gateway.robots import describe  # noqa: E402 - the section's own import


@pytest.mark.parametrize(
    ("text", "path", "group", "kind"),
    [
        ("User-agent: *\nDisallow: /\n", "/files/roads.zip", "star", ("rule:root", "depth:0")),
        ("User-agent: *\nDisallow: /files/\n", "/files/roads.zip", "star", ("rule:prefix", "depth:1")),
        ("User-agent: *\nDisallow: /*.zip$\n", "/files/roads.zip", "star", ("rule:pattern", "depth:0")),
        ("User-agent: *\nDisallow: /api/v2/*\n", "/api/v2/x/exports/kml?a=1", "star", ("rule:pattern", "depth:2")),
        ("User-agent: earthx\nDisallow: /data\nUser-agent: *\nDisallow: /\n", "/data/x.gpkg", "product",
         ("rule:prefix", "depth:1")),
    ],
)
def test_the_rule_that_decides_is_named_by_its_kind(text: str, path: str, group: str, kind: tuple) -> None:
    rules = RobotsRules.parse(text.encode(), "earthx")
    rule = rules.deciding(path)
    assert rule is not None and not rule.allow and rules.group == group and describe(rule) == kind
    assert not rules.allows(path)


@pytest.mark.parametrize(
    ("text", "path"),
    [
        ("User-agent: *\nDisallow: /api/\n", "/files/roads.zip"),
        ("User-agent: *\nDisallow: /files/private/\n", "/files/roads.zip"),
        ("User-agent: *\nDisallow: /*.pdf$\n", "/files/roads.zip"),
        ("User-agent: *\nDisallow: /files\nAllow: /files/roads\n", "/files/roads.zip"),
        ("User-agent: other-bot\nDisallow: /\n", "/files/roads.zip"),
        ("User-agent: *\nDisallow:\n", "/files/roads.zip"),
        ("Disallow: /\nUser-agent: *\nAllow: /\n", "/files/roads.zip"),
        ("<html><body>Disallow: /</body></html>", "/files/roads.zip"),
    ],
)
def test_a_rule_for_another_part_of_the_site_does_not_bar_the_file(text: str, path: str) -> None:
    assert RobotsRules.parse(text.encode(), "earthx").allows(path)


def test_the_refusal_carries_the_kind_of_rule_not_the_path() -> None:
    async def scenario() -> RobotsDisallowed:
        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/robots.txt":
                return httpx.Response(200, text="User-agent: *\nDisallow: /secret-area/\n")
            return httpx.Response(200, content=b"x")

        policy = Policy(allowed_hosts=frozenset({"data.example.org"}), obey_robots=True)
        async with Gateway(policy, transport=httpx.MockTransport(handler), resolve=lambda h, p: ("93.184.216.34",)) as gw:
            with pytest.raises(RobotsDisallowed) as caught:
                await gw.get("https://data.example.org/secret-area/roads.zip")
        return caught.value

    refusal = asyncio.run(scenario())
    assert refusal.rule == ("group:star", "rule:prefix", "depth:1")
    assert "secret" not in " ".join(refusal.rule)


class TestFingerprint:
    """The fingerprint of a robots.txt, so that the display step can tell a changed one (A3b F17)."""

    async def test_reading_robots_txt_gives_its_sha256_and_asks_nothing_else(self) -> None:
        body = "User-agent: *\nDisallow: /wms\n"
        source = Source({HOST: text(body)})
        async with source.gateway(obeying()) as gateway:
            assert gateway.robots_fingerprint(HOST) is None
            fingerprint = await gateway.read_robots(HOST)
            assert fingerprint == hashlib.sha256(b"earthx\n" + body.encode()).hexdigest() == gateway.robots_fingerprint(
                HOST.upper()
            )
            assert await gateway.read_robots(HOST) == fingerprint
        assert source.seen == [f"{HOST}/robots.txt"]

    @pytest.mark.parametrize("answer", [httpx.Response(404), httpx.Response(503), httpx.ConnectError("refused")])
    async def test_a_missing_or_unreadable_robots_txt_has_no_fingerprint(self, answer) -> None:
        source = Source({HOST: answer})
        async with source.gateway(obeying()) as gateway:
            assert await gateway.read_robots(HOST) is None

    async def test_a_host_off_the_allowlist_is_not_read(self) -> None:
        source = Source({"other.example.com": text("User-agent: *\nAllow: /\n")})
        async with source.gateway(obeying()) as gateway:
            assert await gateway.read_robots("other.example.com") is None
        assert source.seen == []


class TestFormerTokens:
    """robots.txt groups for tokens we fetched under before count as ours (M6-32, plan §2.2: Neu is the current token,
    Alt a former one). Path /api/x throughout."""

    @pytest.mark.parametrize(
        ("text", "today", "now", "whose"),
        [
            ("User-agent: Alt\nDisallow: /\n\nUser-agent: *\nAllow: /\n", True, False, "former"),
            ("User-agent: Neu\nAllow: /\n\nUser-agent: Alt\nDisallow: /api\n", True, False, "former"),
            ("User-agent: Neu\nAllow: /api\n\nUser-agent: Alt\nDisallow: /api\n", True, False, "former"),
            ("User-agent: *\nDisallow: /\n\nUser-agent: Alt\nAllow: /\n", False, True, None),
            ("USER-AGENT: ALT\nDisallow: /\n", True, False, "former"),
            ("User-agent: *\nDisallow: /api\n", False, False, "star"),
            ("User-agent: Neu\nDisallow: /api\n\nUser-agent: Alt\nDisallow: /\n", False, False, "product"),
        ],
        ids=["only-old", "both-longer-old", "both-tie", "old-allows-against-star", "case", "star-only", "current-first"],
    )
    def test_the_examples_of_the_plan(self, text: str, today: bool, now: bool, whose: str | None) -> None:
        assert RobotsRules.parse(text.encode(), "Neu").allows("/api/x") is today
        parsed = RobotsRules.parse(text.encode(), "Neu", ("alt",))
        assert parsed.allows("/api/x") is now
        refused = parsed.refusal("/api/x")
        assert (refused[0] if refused else None) == whose

    def test_the_longest_crawl_delay_of_our_groups_counts(self) -> None:
        text = "User-agent: Neu\nCrawl-delay: 5\n\nUser-agent: Alt\nCrawl-delay: 20\n\nUser-agent: *\nCrawl-delay: 60\n"
        assert RobotsRules.parse(text.encode(), "Neu").crawl_delay == 5
        assert RobotsRules.parse(text.encode(), "Neu", ("Alt",)).crawl_delay == 20

    def test_an_empty_list_is_todays_answer(self) -> None:
        for text in ("User-agent: Alt\nDisallow: /\n", "User-agent: *\nDisallow: /api\n", "User-agent: Neu\nAllow: /\n"):
            before, after = RobotsRules.parse(text.encode(), "Neu"), RobotsRules.parse(text.encode(), "Neu", ())
            assert before == after

    def test_groups_of_one_former_token_are_merged(self) -> None:
        parsed = RobotsRules.parse(b"User-agent: Alt\nDisallow: /a\n\nUser-agent: alt\nDisallow: /b\n", "Neu", ("Alt",))
        assert not parsed.allows("/a") and not parsed.allows("/b") and parsed.allows("/c")

    def test_a_token_is_matched_whole_not_as_a_part(self) -> None:
        parsed = RobotsRules.parse(b"User-agent: Alte\nDisallow: /\n\nUser-agent: Al\nDisallow: /\n", "Neu", ("Alt",))
        assert parsed.allows("/api/x") and parsed.group == "none"

    def test_the_current_token_named_again_as_former_changes_nothing(self) -> None:
        text = b"User-agent: Neu\nDisallow: /api\n"
        assert RobotsRules.parse(text, "Neu", ("NEU",)) == RobotsRules.parse(text, "Neu")


class TestFormerTokensInTheGateway:
    async def test_a_former_tokens_group_refuses_and_says_whose(self) -> None:
        source = Source({HOST: text("User-agent: Alt\nDisallow: /data/\n\nUser-agent: *\nAllow: /\n")})
        async with source.gateway(obeying(former_tokens=("Alt",))) as gateway:
            with pytest.raises(RobotsDisallowed) as raised:
                await gateway.get(f"https://{HOST}/data/x")
        assert raised.value.rule == ("group:former", "rule:prefix", "depth:1")
        assert "Alt" not in str(raised.value) and "Alt" not in " ".join(raised.value.rule)
        assert source.seen == [f"{HOST}/robots.txt"]

    async def test_without_the_list_the_same_file_allows(self) -> None:
        source = Source({HOST: text("User-agent: Alt\nDisallow: /data/\n")})
        async with source.gateway(obeying()) as gateway:
            await gateway.get(f"https://{HOST}/data/x")

    async def test_the_group_of_the_local_default_token_counts_on_the_server(self) -> None:
        source = Source({HOST: text("User-agent: EarthX\nDisallow: /\n")})
        policy = Policy(allowed_hosts=frozenset({HOST}), user_agent="Neu/abc (+https://x.invalid/about/crawler)",
                        obey_robots=True, former_tokens=())
        async with source.gateway(policy) as gateway:
            with pytest.raises(RobotsDisallowed):
                await gateway.get(f"https://{HOST}/a")

    async def test_a_former_tokens_crawl_delay_above_30_s_lets_the_host_rest(self) -> None:
        source = Source({HOST: text("User-agent: Alt\nCrawl-delay: 40\n\nUser-agent: *\nAllow: /\n")})
        async with source.gateway(obeying(former_tokens=("Alt",))) as gateway:
            with pytest.raises(HostResting):
                await gateway.get(f"https://{HOST}/a")

    async def test_the_exception_holds_against_a_former_tokens_group(self) -> None:
        source = Source({HOST: text("User-agent: Alt\nDisallow: /api/\n\nUser-agent: *\nAllow: /\n")})
        policy = obeying(former_tokens=("Alt",), robots_exceptions={HOST: ("/api/3/action/",)})
        async with source.gateway(policy) as gateway:
            await gateway.get(f"https://{HOST}/api/3/action/package_search")
            with pytest.raises(RobotsDisallowed):
                await gateway.get(f"https://{HOST}/api/other")
        assert gateway.robots_waived == {HOST}

    async def test_the_fingerprint_changes_with_the_list_not_with_its_spelling(self) -> None:
        body = "User-agent: *\nDisallow: /wms\n"
        prints = []
        for former in [(), ("Alt",), ("ALT",), ("Alt", "Older")]:
            async with Source({HOST: text(body)}).gateway(obeying(former_tokens=former)) as gateway:
                prints.append(await gateway.read_robots(HOST))
        assert prints[1] == prints[2]
        assert len({prints[0], prints[1], prints[3]}) == 3
        assert prints[1] == robots_fingerprint(body.encode(), ("EarthX", "alt"))


@pytest.mark.parametrize(
    ("error", "detail"),
    [(AddressBusy(host=HOST), "rest:address-busy"), (AddressBusy(host=HOST, paused=True), "rest:paused"),
     (GuardClosed(host=HOST), "rest:guard-closed"),
     (HostResting("robots.txt is not readable (UpstreamUnreachable)", host=HOST), "rest:robots-unreadable"),
     (HostResting("its address rests for the run after a failed connection", host=HOST), "rest:connect-failed"),
     (HostResting("something new", host=HOST), "rest:other")],
)
def test_why_a_host_rests_is_a_detail_without_its_name(error: HostResting, detail: str) -> None:
    assert error.detail == detail and HOST not in error.detail
