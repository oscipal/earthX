"""The check ``a29-probe`` (A29 plan §9): the counts of synthetic answers of a piveau search, and an output without
address, id, identifier or licence statement."""

from __future__ import annotations

import asyncio
import functools
import json
import re
from contextlib import asynccontextmanager
from urllib.parse import parse_qs, urlsplit

import psycopg
import pytest

from earthx.catalog.licences import LicenceCatalogue
from earthx.catalog.registry import ConfigError
from earthx.discovery import piveau_probe as probe
from earthx.gateway import AddressBusy, Gateway, GatewayResponse, NameNotResolved, RobotsDisallowed
from earthx.gateway.policy import KIND_CODE

CC_BY = "http://publications.europa.eu/resource/authority/licence/CC_BY_4_0"
CATALOGUE = LicenceCatalogue(terms={}, by_statement={CC_BY: "cc-by-4.0", "CC BY 4.0": "cc-by-4.0"}, grants={},
                             not_licences=frozenset({"Siehe Nutzungsbedingungen"}))
JSON = {"content-type": "application/json"}
SECRET_ID = "3f2a9c1e-5b7d-4e8f-9a0b-1c2d3e4f5a6b"


def _dataset(number: int, **extra: object) -> dict:
    return {
        "id": f"{number:08d}-aaaa-4bbb-8ccc-{number:012d}",
        "title": {"de": f"Geheimer Titel {number}"},
        "publisher": {"type": "Organization", "name": "Statistik Austria"},
        "catalog": {"id": "statistik-austria"},
        "identifier": [SECRET_ID if number == 1 else f"https://example.org/secret/{number}"],
        "modified": "2026-11-03T10:00:00Z",
        "spatial": [{"type": "Polygon", "coordinates": [[[9.5, 46.4], [17.2, 46.4], [17.2, 49.0], [9.5, 46.4]]]}],
        "temporal": [{"gte": "2020-01-01", "lte": "2024-12-31"}],
        "distributions": [
            {"format": {"id": "CSV", "resource": "http://publications.europa.eu/resource/authority/file-type/CSV"},
             "license": {"resource": CC_BY, "label": "CC BY 4.0"},
             "download_url": [f"https://data.example.org/secret/{number}.csv"]},
            {"format": {"label": "a1b2c3d4e5f6a7b8"}, "license": "Siehe Nutzungsbedingungen",
             "access_url": ["https://data.example.org/secret/page"]},
        ],
        **extra,
    }


def _search(results: list[dict], **extra: object) -> GatewayResponse:
    return GatewayResponse(200, JSON, json.dumps({"success": True, "result": {"results": results, **extra}}).encode())


def _open(route, seen: list):  # noqa: ANN001, ANN202
    @asynccontextmanager
    async def open_gateway(policy):  # noqa: ANN001, ANN202
        seen.append(policy)

        class _Gateway:
            async def head(self, url: str, **_: object) -> GatewayResponse:
                raise AssertionError("the probe asks no HEAD")

            async def get(self, url: str, **_: object) -> GatewayResponse:
                seen.append(url)
                answer = route(url)
                if isinstance(answer, Exception):
                    raise answer
                return answer

        yield _Gateway()

    return open_gateway


def _route(*, pit: bool = True, busy: list | None = None):  # noqa: ANN202
    datasets = [_dataset(n) for n in (1, 2, 3)]

    def route(url: str) -> object:
        parts = urlsplit(url)
        params = {key: values[0] for key, values in parse_qs(parts.query).items()}
        if parts.path == "/robots.txt":
            return GatewayResponse(200, {}, b"User-agent: *\nCrawl-delay: 2\nDisallow: /intern/\n")
        if parts.path.endswith("/ckan/package_search"):
            return GatewayResponse(200, {"content-type": "text/html"}, b"<!DOCTYPE html><html></html>")
        if parts.path.endswith("/scroll"):
            return _search(datasets[2:])
        if parts.path.startswith("/datasets/"):
            if busy:
                return busy.pop(0)
            return GatewayResponse(200, {"content-type": "text/html"}, b"<html>page</html>")
        if params.get("limit") == "0":
            count = 1 if "minDate" in params else len(datasets)
            facets = [{"id": "catalog", "items": [{"id": "statistik-austria", "count": 3}]},
                      {"id": "publisher", "items": [{"id": "x", "count": 2}, {"id": "y", "count": "1"}, "broken"]}]
            return _search([], count=count, facets=facets)
        if params.get("scroll") == "true":
            return _search(datasets[:2], scrollId="secret-scroll")
        if params.get("searchAfter") == "true":
            assert params["sort"] == "id+asc"
            after = params.get("searchAfterSort")
            page = [d for d in datasets if after is None or d["id"] > after][:2]
            return _search(page, pitId="secret-pit") if pit else _search(page)
        if params.get("page") == str(probe.WINDOW // probe.LIMIT):
            return GatewayResponse(400, JSON, b'{"success": false}')
        return _search(datasets if params.get("page") == "0" else [])

    return route


def _run(route, seen: list, deadline: float = 1e9):  # noqa: ANN001, ANN202
    return asyncio.run(probe.probe(_open(route, seen), {}, deadline, CATALOGUE, clock=lambda: 0.0,
                                   sleep=lambda _: asyncio.sleep(0)))


def test_format_name_gives_short_names_and_never_a_hash() -> None:
    assert probe.format_name({"resource": "http://publications.europa.eu/resource/authority/file-type/CSV"}) == "CSV"
    assert probe.format_name({"id": "ZIP", "label": "Zip archive"}) == "ZIP"
    assert probe.format_name({"label": "Shapefile (zip)"}) == "SHAPEFILEZIP"
    assert probe.format_name("text/csv") == "TEXTCSV"
    assert probe.format_name({"label": "a1b2c3d4e5f6a7b8"}) == "unknown"
    assert probe.format_name("A" * 17) == "unknown"
    assert probe.format_name(None) == probe.format_name({}) == probe.format_name({"id": "  "}) == "none"
    assert probe.format_name(["CSV"]) == "none"


def test_id_form_and_robots_counts() -> None:
    assert [probe.id_form(v) for v in (SECRET_ID, "bev-dgm-10m", "Mit Leerzeichen", "", None, 7)] == [
        "uuid", "slug", "other", "none", "none", "none"]
    assert probe.robots_counts(200, b"User-agent: *\nDisallow: /api/\nCrawl-delay: 5\n") == {
        "status": 200, "crawl_delay": 5.0, "disallow_all": False, "disallow_api": True}
    assert probe.robots_counts(404, b"Disallow: /")["disallow_all"] is False
    assert probe.robots_counts(None, b"") == {"status": "none", "crawl_delay": None, "disallow_all": False,
                                              "disallow_api": False}


def test_licence_counts_by_the_catalogue() -> None:
    assert probe.licence_counts(CC_BY + "/", CATALOGUE) == "known"
    assert probe.licence_counts(" Siehe Nutzungsbedingungen ", CATALOGUE) == "not_a_licence"
    assert probe.licence_counts("N" + "0" * 32, CATALOGUE) == "not_a_licence"
    assert probe.licence_counts("https://example.org/eigene-lizenz", CATALOGUE) == "unknown"


def test_dataset_counts_takes_broken_datasets_without_failing() -> None:
    listing = probe.Listing(CATALOGUE)
    for broken in ({}, {"id": 5, "title": "x", "publisher": "Land Tirol", "distributions": ["no", None, {}]},
                   {"publisher": {"name": None}, "spatial": "not json", "temporal": [{"gte": "2020"}],
                    "modified": "gestern", "identifier": "single", "adms_identifier": [{"identifier": "adms"}, 3]}):
        probe.dataset_counts(listing, broken)
    counts = listing.counts
    assert listing.datasets == 3 and listing.distributions == 1
    assert counts["id_form"] == {"none": 3}
    assert counts["publisher"] == {"none": 2, "str": 1}
    assert counts["modified"] == {"none": 2, "unreadable": 1}
    assert counts["temporal"] == {"none": 2, "one": 1}
    assert counts["licence none"] == {"none": 1} and counts["dataset_licence"] == {"none": 3}
    assert set(listing.names) == {"single", "adms"}


def test_matches_counts_unique_ambiguous_and_none() -> None:
    names = {"a": {0}, "b": {1}, "id-of-a": {0}, "shared": {2, 3}}
    assert probe.matches(names, [("a", "id-of-a"), ("b", "id-of-a"), ("shared", None), ("gone", None),
                                 ("x", "b")]) == {"unique": 2, "ambiguous": 2, "none": 1}
    assert probe.matches({}, []) == {"unique": 0, "ambiguous": 0, "none": 0}


def test_probe_reads_the_listing_by_search_after_and_counts_categories() -> None:
    seen: list = []
    document, listing = _run(_route(), seen)
    policy = seen[0]
    assert policy.allowed_hosts == frozenset({probe.HOST}) and policy.obey_robots and not policy.retry_rate_limited
    assert document["robots"]["crawl_delay"] == 2.0
    assert document["search"]["count"] == 3 and document["search"]["modified_7_days"] == 1
    assert document["search"]["facets"]["catalog"] == {"items": 1, "largest": 3, "sum": 3, "statistik_austria": 3}
    assert document["search"]["facets"]["publisher"] == {"items": 2, "largest": 2, "sum": 2, "statistik_austria": "none"}
    assert document["counts"]["statistik_austria"] == {"yes": 3}
    assert document["listing"] == {"way": "search_after", "order": "kept", "pit": True, "pages": 3}
    assert document["datasets"] == 3 and document["complete"] is True
    assert document["ways"]["deep_page"] == {"asked": False, "results": "none"}
    assert document["ways"]["scroll"] == {"scroll_id": True, "results": 2, "next": 1}
    assert document["ways"]["ckan_path"]["success"] is False
    assert document["catalogue_page"] == {"200_html": 2}
    counts = document["counts"]
    assert counts["format"] == {"CSV": 3, "unknown": 3}
    assert counts["licence license.resource"] == {"known": 3}
    assert counts["licence license"] == {"not_a_licence": 3}
    assert counts["dataset_licence"] == {"known": 3} and counts["licence_ref"] == {"cc-by-4.0": 3}
    assert counts["spatial"] == {"geometry": 3} and counts["temporal"] == {"both": 3}
    assert counts["identifier_form"] == {"uuid": 1, "other": 2}
    assert document["publishers"] == {"distinct": 1, "top": {"Statistik Austria": 3}}
    assert probe.matches(listing.names, [(SECRET_ID, None), (listing.ids[1], None)])["unique"] == 2


def test_probe_falls_back_to_pages_without_a_point_in_time() -> None:
    document, _ = _run(_route(pit=False), [])
    assert document["listing"]["way"] == "pages" and document["datasets"] == 3


def test_probe_waits_where_the_address_is_busy_and_names_robots() -> None:
    busy = [AddressBusy(host=probe.HOST), GatewayResponse(200, {}, b"<html></html>"),
            RobotsDisallowed(host=probe.HOST, rule=("rule:prefix", "depth:1"))]
    document, _ = _run(_route(busy=busy), [])
    assert document["requests"]["page"] == {"address_busy_wait": 1, "ok": 1, "robots": 1}


def test_probe_stops_asking_at_the_deadline() -> None:
    seen: list = []
    document, _ = _run(_route(), seen, deadline=0.0)
    assert len(seen) == 1
    assert all(set(codes) == {"deadline"} for codes in document["requests"].values())
    assert document["complete"] is False


def test_main_prints_counts_only(tmp_path, monkeypatch, capsys) -> None:  # noqa: ANN001
    monkeypatch.setenv("EARTHX_USER_AGENT", "EarthX-test/1.0 (+https://example.org/crawler)")

    def refused(*_: object, **__: object) -> None:
        raise psycopg.OperationalError("connection to secret-host refused")

    monkeypatch.setattr(probe.psycopg, "connect", refused)
    out = tmp_path / "a29.json"
    assert probe.main(["--json", str(out), "--minutes", "1"], open_gateway=_open(_route(), [])) == 0
    printed = capsys.readouterr().out
    written = out.read_text(encoding="utf-8")
    for text in (printed, written):
        assert "nicht lesbar (OperationalError)" in text
        for secret in (SECRET_ID, "secret", "Geheimer", "https://", CC_BY, "a1b2c3d4", "Nutzungsbedingungen"):
            assert secret not in text
    assert "Suche: 3 Datensaetze" in printed


@pytest.mark.parametrize("minutes", ["0", "26", "-1"])
def test_main_refuses_a_deadline_out_of_range(minutes: str) -> None:
    with pytest.raises(SystemExit):
        probe.main(["--minutes", minutes])


def _run_main(argv: list[str], monkeypatch, open_gateway) -> int:  # noqa: ANN001
    monkeypatch.setenv("EARTHX_USER_AGENT", "EarthX-test/1.0 (+https://example.org/crawler)")
    return probe.main(argv, open_gateway=open_gateway)


def test_a_kind_the_gateway_refuses_is_named_with_class_place_and_part(tmp_path, monkeypatch, capsys) -> None:  # noqa: ANN001
    """The run of 26.12.2026: the kind ``a29`` has a digit, the real ``gateway`` refuses the first request with
    ``ValueError``; the line names class, file and line, and the part, no message and no address."""
    monkeypatch.setattr(probe, "KIND", "a29")
    out = tmp_path / "a29.json"
    assert _run_main(["--json", str(out), "--no-database"], monkeypatch, Gateway) == 4
    printed = capsys.readouterr().out.strip()
    assert re.fullmatch(r"piveau-Probe abgebrochen: ValueError in earthx/gateway/client\.py:\d+ \(aus "
                        r"earthx/discovery/piveau_probe\.py:\d+\), Teil search", printed), printed
    assert json.loads(out.read_text(encoding="utf-8")) == {"aborted": printed}
    assert "lower-case" not in printed and "data.gv.at" not in printed


def test_the_kind_of_the_probe_passes_the_real_gateway(monkeypatch, capsys) -> None:  # noqa: ANN001
    assert KIND_CODE.fullmatch(probe.KIND)
    def unresolved(host: str, port: int) -> tuple[str, ...]:
        raise NameNotResolved("host does not resolve", host=host)

    # A host that does not resolve leaves every request unanswered, but none is refused before it is sent.
    opened = functools.partial(Gateway, resolve=unresolved)
    assert _run_main(["--no-database", "--minutes", "1"], monkeypatch, opened) == 0
    printed = capsys.readouterr().out
    assert "abgebrochen" not in printed and "Suche: 0 Datensaetze" in printed


def test_every_part_names_itself_in_an_abort(monkeypatch, capsys) -> None:  # noqa: ANN001
    route = _route()

    def broken(part_path: str):  # noqa: ANN202
        def answer(url: str) -> object:
            if part_path in url:
                raise ValueError("secret value https://www.data.gv.at/x")
            return route(url)
        return answer

    for marker, part in (("robots.txt", "search"), ("scroll", "paging"), ("searchAfter=true", "list")):
        assert _run_main(["--no-database"], monkeypatch, _open(broken(marker), [])) == 4
        printed = capsys.readouterr().out.strip()
        assert printed.endswith(f"Teil {part}") and "secret" not in printed and "https://" not in printed

    def failing(*_: object, **__: object) -> None:
        raise ValueError("secret row")

    monkeypatch.setattr(probe, "database_counts", failing)
    monkeypatch.setattr(probe.psycopg, "connect", lambda *_, **__: _NoConnection())
    assert _run_main([], monkeypatch, _open(route, [])) == 4
    printed = capsys.readouterr().out
    assert "Datenbank: piveau-Probe abgebrochen: ValueError in earthx/" in printed and "Teil db" in printed
    assert "secret" not in printed and "Suche: 3 Datensaetze" in printed


def test_a_setup_error_is_named_as_setup(monkeypatch, capsys) -> None:  # noqa: ANN001
    def unreadable() -> None:
        raise ConfigError("hosts.yaml: secret")

    monkeypatch.setattr(probe, "registry", unreadable)
    assert _run_main([], monkeypatch, _open(_route(), [])) == 1
    printed = capsys.readouterr().out.strip()
    assert printed.startswith("piveau-Probe abgebrochen: ConfigError in earthx/") and printed.endswith("Teil setup")
    assert "secret" not in printed


class _NoConnection:
    read_only = False

    def __enter__(self) -> _NoConnection:
        return self

    def __exit__(self, *_: object) -> None:
        return None

    def rollback(self) -> None:
        return None
