"""Source candidates from the STAC Index (M5-21 plan §3.2–§3.4): the root of a catalogue, the capabilities its
conformance classes name, which roots are due, the file of a candidate. Synthetic answers through a gateway with a mock
transport; nothing here reaches a catalogue."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from typing import Any

import httpx
import pytest

from earthx.catalog.entry_files import EntryFileError, read_yaml
from earthx.catalog.hosts import HostLimit
from earthx.discovery.registers import (
    CAPABILITIES,
    RegisterRun,
    RootCheck,
    candidate_document,
    capabilities,
    check_root,
    due_keys,
    dump_candidate,
    probe_roots,
    read_candidate,
    root_policy,
    summary_text,
)
from earthx.gateway import AddressBusy, Gateway, Policy

DAY = date(2026, 11, 28)
V1 = "https://api.stacspec.org/v1.0.0"
RC = "https://api.stacspec.org/v1.0.0-rc.1"
CQL2 = "http://www.opengis.net/spec/cql2/1.0/conf"

API_ROOT: dict[str, Any] = {
    "type": "Catalog",
    "id": "example",
    "stac_version": "1.0.0",
    "conformsTo": [
        f"{V1}/core",
        f"{V1}/collections",
        f"{V1}/item-search",
        f"{V1}/item-search#query",
        f"{V1}/item-search#sort",
        "http://www.opengis.net/spec/ogcapi-features-1/1.0/conf/core",
    ],
    "links": [
        {"rel": "self", "href": "https://stac.example.org/v1"},
        {"rel": "search", "href": "https://stac.example.org/v1/search", "method": "GET"},
        {"rel": "search", "href": "https://stac.example.org/v1/search", "method": "POST"},
        {"rel": "data", "href": "https://stac.example.org/v1/collections"},
    ],
}
STATIC_ROOT: dict[str, Any] = {
    "type": "Catalog",
    "id": "static",
    "stac_version": "1.1.0",
    "links": [{"rel": "child", "href": f"./c{n}/catalog.json"} for n in range(3)],
}


class TestCapabilities:
    def test_a_search_api_without_filter(self) -> None:
        assert capabilities(API_ROOT["conformsTo"]) == {
            "core": True,
            "collections": True,
            "item_search": True,
            "filter": False,
            "cql2_json": False,
            "cql2_text": False,
            "query": True,
            "sort": True,
            "fields": False,
            "collection_search": False,
            "free_text": False,
        }
        assert tuple(capabilities([])) == CAPABILITIES

    def test_filter_needs_the_extension_and_a_cql2_class(self) -> None:
        assert not capabilities([f"{V1}/item-search#filter"])["filter"]
        assert not capabilities([f"{CQL2}/cql2-json"])["filter"]
        found = capabilities([f"{RC}/item-search#filter", f"{CQL2}/cql2-json", f"{CQL2}/basic-cql2"])
        assert found["filter"] and found["cql2_json"] and not found["cql2_text"]
        assert capabilities(["http://www.opengis.net/spec/ogcapi-features-3/1.0/conf/filter", f"{CQL2}/cql2-text"])[
            "filter"
        ]

    def test_classes_are_compared_without_their_version(self) -> None:
        for version in ("v1.0.0", "v1.0.0-rc.2", "v1.0.0-beta.4", "v1.1.0"):
            base = f"https://api.stacspec.org/{version}"
            found = capabilities([f"{base}/core", f"{base}/collection-search", f"{base}/collection-search#free-text"])
            assert found["core"] and found["collection_search"] and found["free_text"], version

    @pytest.mark.parametrize(
        "item",
        [
            "https://api.stacspec.org.evil.example/v1.0.0/core",
            "https://example.org/api.stacspec.org/v1.0.0/core",
            "https://api.stacspec.org/core",
            "https://api.stacspec.org/v1.0.0/core/extra",
            "core",
        ],
    )
    def test_a_class_of_another_form_names_nothing(self, item: str) -> None:
        assert not any(capabilities([item]).values())


class TestRoot:
    def test_an_api(self) -> None:
        check = check_root(API_ROOT, "api")
        assert check.result == "passed" and check.stac_version == "1.0.0" and check.root_type == "Catalog"
        assert check.conformance == tuple(sorted(API_ROOT["conformsTo"]))
        assert check.search_methods == ("GET", "POST") and check.children == 0

    def test_an_api_with_only_core_and_children(self) -> None:
        # Otto's capture (28.11.2026): an API of the index conforms only to core and holds its data as 78 children.
        body = {**STATIC_ROOT, "conformsTo": [f"{V1}/core"], "links": [{"rel": "child", "href": "x"}] * 78}
        check = check_root(body, "api")
        assert (check.result, check.children, check.search_methods) == ("passed", 78, ())
        assert capabilities(check.conformance) == {name: name == "core" for name in CAPABILITIES}

    def test_the_classes_of_a_captured_api(self) -> None:
        # The forms of root-007 of the capture: versions rc.1, rc.2 and 1.0.0 side by side, extensions with paths.
        found = capabilities(
            [
                f"{CQL2}/basic-cql2",
                f"{CQL2}/cql2-json",
                f"{CQL2}/cql2-text",
                "http://www.opengis.net/spec/ogcapi-features-3/1.0/conf/features-filter",
                f"{RC}/collection-search",
                f"{RC}/collection-search#free-text",
                "https://api.stacspec.org/v1.0.0-rc.2/item-search#filter",
                f"{V1}/collections/extensions/transaction",
                f"{V1}/core",
                f"{V1}/item-search",
                "https://api.stacspec.org/v1.1.0/item-search#sort",
            ]
        )
        assert found == {
            "core": True,
            "collections": False,
            "item_search": True,
            "filter": True,
            "cql2_json": True,
            "cql2_text": True,
            "query": False,
            "sort": True,
            "fields": False,
            "collection_search": True,
            "free_text": True,
        }

    def test_a_static_catalogue(self) -> None:
        check = check_root(STATIC_ROOT, "static")
        assert (check.result, check.conformance, check.children, check.stac_version) == ("passed", (), 3, "1.1.0")

    def test_the_index_and_the_root_disagree(self) -> None:
        assert check_root(STATIC_ROOT, "api").result == "kind_differs"
        assert check_root(API_ROOT, "static").result == "kind_differs"

    @pytest.mark.parametrize(
        "body",
        [
            [],
            "Catalog",
            {"type": "FeatureCollection", "stac_version": "1.0.0"},
            {"type": "Catalog"},
            {"type": "Catalog", "stac_version": 1},
            {"type": "Catalog", "stac_version": "<script>"},
        ],
    )
    def test_a_root_that_is_no_stac(self, body: object) -> None:
        assert check_root(body, "api").result == "not_stac"

    def test_foreign_classes_and_links_are_dropped_or_bounded(self) -> None:
        body = {
            **API_ROOT,
            "conformsTo": [f"{V1}/core", 7, "javascript:alert(1)", "x" * 400, *[f"{V1}/c{n}" for n in range(500)]],
            "links": ["no link", {"rel": "search", "method": "DELETE"}, {"rel": "search"}],
        }
        check = check_root(body, "api")
        assert f"{V1}/core" in check.conformance and len(check.conformance) <= 200
        assert all(c.startswith("https://") for c in check.conformance)
        assert check.search_methods == ("GET",)

    def test_the_document_names_capabilities_only_for_an_api(self) -> None:
        assert check_root(API_ROOT, "api").document("api", DAY)["capabilities"]["item_search"] is True
        assert check_root(STATIC_ROOT, "static").document("static", DAY)["capabilities"] is None
        assert RootCheck("robots").document("api", DAY) == {
            "result": "robots",
            "checked_on": DAY,
            "stac_version": None,
            "conformance": [],
            "capabilities": None,
            "search_methods": [],
            "root_type": None,
            "children": None,
        }


def _found(**catalogues: str) -> dict[str, dict[str, Any]]:
    return {
        key: {"access": access, "url": f"https://{key}.example.org", "kind": "api"}
        for key, access in catalogues.items()
    }


def _checked(day: date) -> dict[str, Any]:
    return {"check": {"checked_on": day}}


class TestDue:
    def test_never_checked_first_then_the_oldest_and_only_public(self) -> None:
        found = _found(a="public", b="public", c="public", d="private", e="unknown", f="public")
        existing = {
            "a": _checked(date(2026, 10, 1)),
            "b": _checked(date(2026, 9, 1)),
            "f": _checked(date(2026, 11, 20)),
        }
        assert due_keys(found, existing, DAY, 10) == ["c", "b", "a"]
        assert due_keys(found, existing, DAY, 2) == ["c", "b"]
        assert due_keys(found, existing, DAY, 0) == []

    def test_a_check_inside_the_thirty_days_is_not_due(self) -> None:
        assert due_keys(_found(a="public"), {"a": _checked(date(2026, 10, 30))}, DAY, 5) == []
        assert due_keys(_found(a="public"), {"a": _checked(date(2026, 10, 29))}, DAY, 5) == ["a"]

    def test_a_day_read_back_from_a_file_counts(self) -> None:
        assert due_keys(_found(a="public"), {"a": {"check": {"checked_on": "2026-11-20"}}}, DAY, 5) == []

    @pytest.mark.parametrize("check", ["soon", {"checked_on": "never"}, {"checked_on": 20261120}, None])
    def test_a_file_without_a_readable_check_is_due(self, check: object) -> None:
        assert due_keys(_found(a="public"), {"a": {"check": check}}, DAY, 5) == ["a"]


CATALOGUE = {
    "url": "https://stac.example.org/v1",
    "title": "Example",
    "summary": "",
    "kind": "api",
    "access": "public",
    "updated": "2026-05-01",
}


class TestCandidate:
    def test_a_new_candidate(self) -> None:
        check = check_root(API_ROOT, "api")
        document = candidate_document("stac-index", "example", CATALOGUE, None, check, DAY, {})
        assert document["registered_as"] == "stac-index.example" and document["host"] == "stac.example.org"
        assert document["decision"] == "pending" and document["known_as"] is None
        assert document["check"]["capabilities"]["query"] is True and document["check"]["checked_on"] == DAY

    def test_ottos_decision_and_the_last_check_are_kept(self) -> None:
        before = {"decision": "rejected", "reason": "a mirror of Earth Search", "check": {"result": "robots"}}
        document = candidate_document("stac-index", "example", CATALOGUE, before, None, DAY, {})
        assert (document["decision"], document["reason"], document["check"]) == (
            "rejected",
            "a mirror of Earth Search",
            {"result": "robots"},
        )

    def test_a_catalogue_the_platform_knows_is_named(self) -> None:
        known = {"https://stac.example.org/v1": "fsdi-stac"}
        assert candidate_document("stac-index", "x", CATALOGUE, None, None, DAY, known)["known_as"] == "fsdi-stac"

    def test_a_catalogue_the_register_no_longer_names_keeps_its_file_with_a_day(self) -> None:
        before = {"registered_as": "stac-index.x", "decision": "accepted"}
        gone = candidate_document("stac-index", "x", None, before, None, DAY, {})
        assert gone == {**before, "gone_on": DAY}
        later = candidate_document("stac-index", "x", None, gone, None, date(2026, 12, 5), {})
        assert later["gone_on"] == DAY

    def test_the_file_reads_back(self, tmp_path: Path) -> None:
        document = candidate_document("stac-index", "x", CATALOGUE, None, check_root(API_ROOT, "api"), DAY, {})
        path = tmp_path / "x.yaml"
        path.write_text(dump_candidate(document), encoding="utf-8")
        assert path.read_text(encoding="utf-8").startswith("# A STAC catalogue a register lists")
        # The strict reader resolves no timestamps; the step reads its days back as days, so an unchanged file is
        # written back byte for byte.
        assert read_yaml(path)["check"]["checked_on"] == "2026-11-28"
        assert read_candidate(path) == document
        assert dump_candidate(read_candidate(path)) == path.read_text(encoding="utf-8")

    @pytest.mark.parametrize(
        ("text", "message"),
        [
            ("- a list\n", "is no mapping"),
            ("decision: maybe\n", "decision is one of"),
            ("title: x\n", "decision is one of"),
            ("decision: rejected\n", "names a reason"),
            ("decision: rejected\nreason: '  '\n", "names a reason"),
            ("decision: [pending\n", "not valid YAML"),
        ],
    )
    def test_a_file_otto_edited_wrongly_stops_the_step(self, tmp_path: Path, text: str, message: str) -> None:
        path = tmp_path / "x.yaml"
        path.write_text(text, encoding="utf-8")
        with pytest.raises(EntryFileError, match=message):
            read_candidate(path)


def _public(host: str, port: int) -> tuple[str, ...]:
    return ("93.184.216.34",)


def _opener(handler: Callable[[httpx.Request], httpx.Response], policies: list[Policy]):  # type: ignore[no-untyped-def]
    now = [0.0]

    async def sleep(seconds: float) -> None:
        # Time passes only while the gateway waits: the roots on one address take their turns one by one (QS-4).
        now[0] += seconds

    @asynccontextmanager
    async def open_gateway(policy: Policy) -> AsyncIterator[Gateway]:
        policies.append(policy)
        async with Gateway(policy, transport=httpx.MockTransport(handler), resolve=_public, clock=lambda: now[0],
                           sleep=sleep) as gateway:
            yield gateway

    return open_gateway


def _site(roots: dict[str, httpx.Response], robots: dict[str, str] | None = None):  # type: ignore[no-untyped-def]
    asked: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        # The gateway connects to the address it resolved; the name stands in the Host header.
        host = request.headers["host"]
        if request.url.path == "/robots.txt":
            text = (robots or {}).get(host)
            return httpx.Response(200, text=text) if text else httpx.Response(404)
        asked.append(f"https://{host}{request.url.path}")
        return roots.get(f"{host}{request.url.path}", httpx.Response(404))

    return handler, asked


class TestProbe:
    @pytest.mark.anyio
    async def test_each_root_once_through_one_policy(self) -> None:
        handler, asked = _site(
            {
                "a.example.org/v1": httpx.Response(200, json=API_ROOT),
                "b.example.org/catalog.json": httpx.Response(200, json=STATIC_ROOT),
                "c.example.org/v1": httpx.Response(503),
                "d.example.org/v1": httpx.Response(200, text="<html>"),
            }
        )
        policies: list[Policy] = []
        checks = await probe_roots(
            {
                "a": ("https://a.example.org/v1", "api"),
                "b": ("https://b.example.org/catalog.json", "static"),
                "c": ("https://c.example.org/v1", "api"),
                "d": ("https://d.example.org/v1", "api"),
            },
            {"a.example.org": HostLimit(connections=3, interval_s=2.0, reason="test")},
            _opener(handler, policies),
        )
        assert {key: check.result for key, check in checks.items()} == {
            "a": "passed",
            "b": "passed",
            "c": "http_503",
            "d": "not_json",
        }
        # One request each; only the 5xx is asked again by the gateway's own few tries.
        assert set(asked) == {
            "https://a.example.org/v1",
            "https://b.example.org/catalog.json",
            "https://c.example.org/v1",
            "https://d.example.org/v1",
        }
        assert all(asked.count(url) == 1 for url in asked if not url.startswith("https://c."))
        (policy,) = policies
        assert policy.allowed_hosts == {"a.example.org", "b.example.org", "c.example.org", "d.example.org"}
        assert policy.obey_robots and not policy.robots_exceptions and not policy.retry_rate_limited
        assert policy.host_interval("a.example.org") == 2.0 and policy.min_interval_s == 1.0

    @pytest.mark.anyio
    async def test_robots_txt_keeps_the_root_unread(self) -> None:
        handler, asked = _site(
            {"a.example.org/v1": httpx.Response(200, json=API_ROOT)},
            robots={"a.example.org": "User-agent: *\nDisallow: /"},
        )
        checks = await probe_roots({"a": ("https://a.example.org/v1", "api")}, {}, _opener(handler, []))
        assert checks["a"].result == "robots" and asked == []

    @pytest.mark.anyio
    async def test_a_redirect_to_another_host_is_never_followed(self) -> None:
        handler, asked = _site(
            {"a.example.org/v1": httpx.Response(302, headers={"location": "https://elsewhere.example.net/v1"})}
        )
        checks = await probe_roots({"a": ("https://a.example.org/v1", "api")}, {}, _opener(handler, []))
        assert checks["a"].result == "refused" and asked == ["https://a.example.org/v1"]

    @pytest.mark.anyio
    async def test_a_root_whose_address_has_no_turn_keeps_its_check_and_stays_due(self) -> None:
        """``AddressBusy`` of the turn is the next run's, not a check: no ``resting`` that holds the root for 30 days
        (QS-4); the guard and a resting network still book ``resting`` (M6-30, ``test_guard_closed.py``)."""

        class Busy:
            async def get(self, url: str, **_: object) -> httpx.Response:
                if "b.example.org" in url:
                    raise AddressBusy(host="b.example.org")
                return httpx.Response(200, json=API_ROOT, request=httpx.Request("GET", url))

        @asynccontextmanager
        async def open_gateway(policy: Policy) -> AsyncIterator[Busy]:
            yield Busy()

        checks = await probe_roots(
            {"a": ("https://a.example.org/v1", "api"), "b": ("https://b.example.org/v1", "api")}, {}, open_gateway
        )
        assert set(checks) == {"a"} and checks["a"].result == "passed"
        before = {"check": {"result": "passed", "checked_on": date(2026, 10, 1)}, "decision": "pending"}
        catalogue = {"url": "https://b.example.org/v1", "title": "B", "kind": "api", "access": "public"}
        document = candidate_document("reg", "b", catalogue, before, checks.get("b"), date(2026, 12, 19), {})
        assert document["check"] == before["check"]
        assert due_keys({"b": catalogue}, {"b": document}, date(2026, 12, 19), 5) == ["b"]

    @pytest.mark.anyio
    async def test_nothing_due_asks_nothing(self) -> None:
        policies: list[Policy] = []
        assert await probe_roots({}, {}, _opener(lambda r: httpx.Response(500), policies)) == {}
        assert policies == []

    def test_the_policy_bounds_the_answer(self) -> None:
        policy = root_policy(frozenset({"a.example.org"}), {})
        assert policy.max_response_bytes == 1024 * 1024 and policy.max_connections_per_host == 1


def test_the_summary_names_no_address(caplog: pytest.LogCaptureFixture) -> None:
    from collections import Counter

    caplog.set_level(logging.DEBUG)
    text = summary_text(RegisterRun(Counter({"new": 2}), Counter({"passed": 1, "robots": 1}), due=2))
    assert "https://" not in text and "passed 1" in text and "neu 2" in text
