"""The count ``a24-typen`` (A24 §3): the offer of a service, the rules that would name a type, and one request per service
through the gateway.

Every answer is made up here and served by a mock transport (adr/0002); the capabilities are those of
``tests/fixtures/display/features``.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
import psycopg
import pytest

from earthx.discovery import type_survey as survey
from earthx.discovery.type_survey import Entry, Offer, Service, TypeInfo
from earthx.gateway import Gateway, Policy

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "display" / "features"
XPLAN = (FIXTURES / "wfs-2.0.0-xplan.xml").read_bytes()
WFS_20 = (FIXTURES / "wfs-2.0.0.xml").read_bytes()
WFS_11 = (FIXTURES / "wfs-1.1.0.xml").read_bytes()
OAPIF = (FIXTURES / "oapif-collections.json").read_bytes()
PLAN_ID = "00000000-0000-4000-8000-0000000a2402"
INSPIRE = b"""<wfs:WFS_Capabilities version="2.0.0" xmlns:wfs="http://www.opengis.net/wfs/2.0"
  xmlns:cp="http://inspire.ec.europa.eu/schemas/cp/4.0" xmlns:au="http://inspire.ec.europa.eu/schemas/au/4.0">
  <wfs:FeatureTypeList>
    <wfs:FeatureType><wfs:Name>cp:CadastralParcel</wfs:Name></wfs:FeatureType>
    <wfs:FeatureType><wfs:Name>cp:CadastralZoning</wfs:Name></wfs:FeatureType>
    <wfs:FeatureType><wfs:Name>au:AdministrativeUnit</wfs:Name></wfs:FeatureType>
  </wfs:FeatureTypeList>
</wfs:WFS_Capabilities>"""


def _offer(body: bytes = XPLAN, kind: str = "wfs") -> Offer:
    found = survey.read_offer(body, kind)
    assert isinstance(found, Offer)
    return found


def test_a_wfs_offer_names_its_types_metadata_datasets_and_filters() -> None:
    offer = _offer()
    assert offer.version == "2.0.0" and [t.name for t in offer.types][:2] == ["xplan:BP_Plan", "xplan:BP_Bereich"]
    assert offer.types[0].keywords == ("Bauleitplanung",) and PLAN_ID in offer.types[0].metadata[0]
    assert offer.datasets == ("00000000-0000-4000-8000-0000000a2401",)
    assert offer.filter_equal is True and offer.resource_id is True
    assert offer.namespaces["xplan"] == "http://www.xplanung.de/xplangml/5/4"


def test_a_wfs_without_filter_capabilities_offers_no_filter_and_wfs_11_and_oapif_are_read() -> None:
    plain = _offer(WFS_20)
    assert (plain.filter_equal, plain.resource_id, plain.datasets) == (False, False, ())
    assert [t.title for t in _offer(WFS_11).types] == ["Wanderwege"]
    assert _offer(XPLAN.replace(b'version="2.0.0"', b'version="2.0 secret"', 1)).version == "other"
    oapif = _offer(OAPIF, "oapif")
    assert [t.name for t in oapif.types] == ["seen"] and oapif.filter_equal is None


@pytest.mark.parametrize(("body", "kind", "code"), [
    (b"<html><body>no</body></html>", "wfs", "capabilities_invalid"),
    (b"not xml at all", "wfs", "capabilities_invalid"),
    (b"<WFS_Capabilities version='2.0.0'><FeatureTypeList/></WFS_Capabilities>", "wfs", "type_missing"),
    (b'{"collections": "none"}', "oapif", "capabilities_invalid"),
    (b"[1, 2]", "oapif", "capabilities_invalid"),
    (b'{"collections": [{"id": "dem", "itemType": "coverage"}]}', "oapif", "type_missing"),
    (b"\xff\xfe", "oapif", "capabilities_invalid"),
])
def test_what_is_no_offer_is_a_code(body: bytes, kind: str, code: str) -> None:
    assert survey.read_offer(body, kind) == code


def test_an_entity_in_the_capabilities_is_refused() -> None:
    body = b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY e SYSTEM "file:///etc/passwd">]><WFS_Capabilities>&e;</WFS_Capabilities>'
    assert survey.read_offer(body, "wfs") == "capabilities_invalid"


def test_the_pattern_of_the_type_names() -> None:
    xplan = survey.type_pattern(_offer())
    assert (xplan["pattern"], xplan["xplan_types"], xplan["xplan_plans"]) == ("xplan", 4, 2)
    inspire = survey.type_pattern(_offer(INSPIRE))
    assert (inspire["pattern"], inspire["inspire_themes"], inspire["prefixes"]) == ("inspire", ["au", "cp"], 2)
    assert survey.type_pattern(_offer(WFS_20))["pattern"] == "one_namespace"
    mixed = Offer("2.0.0", (TypeInfo("a:x"), TypeInfo("b:y")))
    assert survey.type_pattern(mixed)["pattern"] == "mixed"
    many = survey.read_offer(b'{"collections": [{"id": "a"}, {"id": "b"}]}', "oapif")
    assert survey.type_pattern(many)["pattern"] == "no_prefix"  # type: ignore[arg-type]


@pytest.mark.parametrize("uri", ["http://evil.example/inspire.ec.europa.eu/schemas/geheimer-plan/",
                                 "https://inspire.ec.europa.eu/schemas/geheimer-plan/4.0"])
def test_a_theme_is_only_a_known_code_of_an_inspire_namespace(uri: str) -> None:
    body = INSPIRE.replace(b"http://inspire.ec.europa.eu/schemas/cp/4.0", uri.encode())
    themes = survey.type_pattern(_offer(body))["inspire_themes"]
    assert "geheimer-plan" not in themes and set(themes) <= {"au", "other"}


@pytest.mark.parametrize(("entry", "rule", "outcome"), [
    (Entry("Bebauungsplan Nr. 7", identifier=PLAN_ID), "uuid", "many"),
    (Entry("x", links=(f"https://catalogue.example.org/record/{PLAN_ID.replace('-', '')}",)), "uuid", "many"),
    (Entry("x", identifier="https://registry.example.org/id/00000000-0000-4000-8000-0000000a2402"), "identifier", "none"),
    (Entry("Flächennutzungsplan"), "entry_title", "one"),
    (Entry("FLÄCHENNUTZUNGSPLAN  "), "entry_title", "one"),
    (Entry("x", resource_title="Baugebiete"), "resource_title", "one"),
    (Entry("x", resource_title="WFS"), "resource_title", "none"),
    (Entry("x", keywords=("bp_plan",)), "keyword", "one"),
    (Entry("Bebauungspläne der Gemeinde"), "title_part", "one"),
    (Entry("Plan"), "title_part", "none"),
    (Entry("Gewässer"), "entry_title", "none"),
])
def test_each_rule_counts_the_types_it_would_name(entry: Entry, rule: str, outcome: str) -> None:
    assert survey.match_entry(entry, _offer())[rule] == outcome


def test_the_first_rule_with_one_type_is_named_and_an_id_in_one_metadata_link_wins() -> None:
    offer = Offer("2.0.0", (TypeInfo("a:x", metadata=(f"https://example.org/csw?ID={PLAN_ID}",)), TypeInfo("a:y")))
    found = survey.match_entry(Entry("y", identifier=PLAN_ID.upper()), offer)
    assert (found["uuid"], found["entry_title"], found["first_one"]) == ("one", "one", "uuid")
    assert survey.match_entry(Entry("z"), offer)["first_one"] == "none"


def test_an_entry_is_in_the_datasets_of_a_service_only_by_its_own_id() -> None:
    service = Service("a.example.org", "wfs", "https://a.example.org/wfs", [
        Entry("x", identifier="https://registry.example.org/id/00000000-0000-4000-8000-0000000a2401"), Entry("y")])
    assert survey.describe(service, _offer())["entries_in_datasets"] == 1
    odd = Offer("2.0.0", (TypeInfo("a:x"),), datasets=("--",))
    assert survey.describe(service, odd)["entries_in_datasets"] == 0


@pytest.mark.parametrize(("title", "kind"), [
    (None, "none"), ("", "none"), ("WFS", "generic"), ("Download-Dienst (WFS 2.0)", "generic"),
    ("INSPIRE Download Service", "generic"), ("WFS Bebauungspläne", "specific"),
])
def test_the_title_of_a_resource_is_none_generic_or_specific(title: str | None, kind: str) -> None:
    assert survey.resource_title_kind(title) == kind


def _distributions(href: str, fmt: str = "WFS", title: str | None = "WFS") -> list[dict[str, object]]:
    return [{"href": "https://example.org/page.html", "format": "HTML"}, {"href": href, "format": fmt, "title": title}]


def _row(href: str, title: str = "Plan", **values: object) -> tuple[object, ...]:
    """A row of ``_AMBIGUOUS``: the host of the check first."""
    host = href.split("/")[2]
    return (host, _distributions(href), title, values.get("keywords", ["a"]), values.get("source"),
            values.get("identifier"), None)


def test_the_service_of_an_entry_is_its_first_https_feature_service_by_capabilities() -> None:
    host, kind, url, resource = survey.service_of(_distributions("https://a.example.org/wfs?SERVICE=WFS&TYPENAMES=x"))
    assert (host, kind, resource["title"]) == ("a.example.org", "wfs", "WFS")
    assert "GetCapabilities" in url and "TYPENAMES" not in url
    assert survey.service_of(_distributions("https://a.example.org/ogc/collections", "OGCAPIFEATURES"))[2] == (
        "https://a.example.org/ogc/collections")
    assert survey.service_of(_distributions("http://a.example.org/wfs?SERVICE=WFS")) is None
    assert survey.service_of([{"href": "https://a.example.org/a.zip", "format": "ZIP"}, "x"]) is None
    assert survey.service_of(None) is None


def test_the_service_is_one_the_queue_could_take_on_the_host_of_the_check() -> None:
    keyed = {"href": "https://a.example.org/wfs?SERVICE=WFS&apikey=s3cret", "format": "WFS"}
    other = {"href": "https://b.example.org/wfs?SERVICE=WFS", "format": "WFS"}
    third = {"href": "https://c.example.org/wfs?SERVICE=WFS", "format": "WFS"}
    assert survey.service_of([keyed, other])[0] == "b.example.org"
    assert survey.service_of([{**keyed, "href": "https://user:pw@a.example.org/wfs?SERVICE=WFS"}]) is None
    assert survey.service_of([other, third], frozenset({"b.example.org"}))[0] == "c.example.org"
    assert survey.service_of([other, third], probed="c.example.org")[0] == "c.example.org"
    assert survey.service_of([other], probed="c.example.org") is None


def test_one_service_per_host_the_one_with_the_most_entries_hosts_by_entries() -> None:
    rows = [
        _row("https://a.example.org/wfs1?SERVICE=WFS"),
        _row("https://a.example.org/wfs2?SERVICE=WFS&TYPENAMES=x"),
        _row("https://a.example.org/wfs2?SERVICE=WFS&TYPENAMES=y"),
        _row("https://b.example.org/wfs?SERVICE=WFS"),
        ("c.example.org", [{"href": "https://c.example.org/x.zip"}], *(None,) * 5),
    ]
    picked, total = survey.pick_services(rows, {}, 10)
    assert total == 4 and [(s.host, len(s.entries)) for s in picked] == [("a.example.org", 2), ("b.example.org", 1)]
    assert "wfs2" in picked[0].url
    assert len(survey.pick_services(rows, {}, 1)[0]) == 1
    assert [s.host for s in survey.pick_services(rows, {}, 10, frozenset({"a.example.org"}))[0]] == ["b.example.org"]


def test_entries_that_share_a_service_are_counted_per_source() -> None:
    rows = [(f"e{i}", "govdata", _distributions(f"https://a.example.org/wfs?SERVICE=WFS&TYPENAMES=t{i}"))
            for i in range(7)]
    rows += [("f1", "other", _distributions("https://b.example.org/wfs?SERVICE=WFS")), ("f2", "other", [])]
    on_service, buckets = survey.shared(rows)
    assert sorted(on_service.values()) == [1, 7]
    assert buckets["all"] == {"1": {"services": 1, "entries": 1}, "6-20": {"services": 1, "entries": 7}}
    assert buckets["govdata"] == {"6-20": {"services": 1, "entries": 7}}


# --- through the gateway --------------------------------------------------------------------------------------------


def _public(host: str, _port: int) -> tuple[str, ...]:
    return (f"93.184.{sum(host.encode()) % 200}.{len(host) % 200 + 1}",)


def _server(asked: list[str], robots: dict[str, str] | None = None) -> Callable[[httpx.Request], httpx.Response]:
    def handler(request: httpx.Request) -> httpx.Response:
        host = request.headers["host"]
        if request.url.path == "/robots.txt":
            text = (robots or {}).get(host)
            return httpx.Response(200, text=text) if text else httpx.Response(404)
        asked.append(f"{host} {request.url.params.get('REQUEST', request.url.path)}")
        if host.startswith("down."):
            return httpx.Response(503)
        if host.startswith("big."):
            return httpx.Response(200, content=XPLAN + b" " * survey.PROFILE.max_bytes)
        return httpx.Response(200, content=OAPIF if request.url.path.endswith("/collections") else XPLAN)

    return handler


def _opener(handler: Callable[[httpx.Request], httpx.Response], policies: list[Policy]):  # type: ignore[no-untyped-def]
    now = [0.0]

    async def nosleep(seconds: float) -> None:
        now[0] += seconds

    @asynccontextmanager
    async def open_gateway(policy: Policy) -> AsyncIterator[Gateway]:
        policies.append(policy)
        async with Gateway(policy, transport=httpx.MockTransport(handler), resolve=_public, sleep=nosleep,
                           clock=lambda: now[0]) as gateway:
            yield gateway

    return open_gateway


def _services(hosts: list[str]) -> list[Service]:
    entries = [Entry("Flächennutzungsplan", identifier=PLAN_ID), Entry("Gewässer", resource_title="WFS")]
    found = []
    for host in hosts:
        oapif = host.startswith("o.")
        url = f"https://{host}/ogc/collections" if oapif else f"https://{host}/wfs?SERVICE=WFS&REQUEST=GetCapabilities"
        found.append(Service(host, "oapif" if oapif else "wfs", url, list(entries), shared_by=9))
    return found


def _survey(hosts: list[str], minutes: float = 15, clock: Callable[[], float] = lambda: 0.0, **server: object):  # type: ignore[no-untyped-def]
    asked: list[str] = []
    policies: list[Policy] = []
    opener = _opener(_server(asked, **server), policies)  # type: ignore[arg-type]
    rows = asyncio.run(survey.survey(_services(hosts), opener, {}, minutes, clock=clock))
    return rows, asked, policies


def test_each_service_is_asked_once_for_its_capabilities_and_only_that() -> None:
    rows, asked, policies = _survey(["a.example.org", "o.example.org", "down.example.org", "big.example.org"])
    # A 503 is tried again as in the probe of the step; every other service is asked once.
    assert sorted(line for line in asked if not line.startswith("down.")) == [
        "a.example.org GetCapabilities", "big.example.org GetCapabilities", "o.example.org /ogc/collections"]
    assert {line for line in asked if line.startswith("down.")} == {"down.example.org GetCapabilities"}
    codes = {row["host"]: row["code"] for row in rows}
    # The gateway stops reading above `probe.max_bytes`, as in the step.
    assert codes == {"a.example.org": "ok", "o.example.org": "ok", "down.example.org": "capabilities_http",
                     "big.example.org": "gateway"}
    policy = policies[0]
    assert policy.obey_robots and not policy.log_paths and policy.max_connections_per_host == 1
    assert policy.group_by_address and policy.allowed_hosts == frozenset(codes)
    row = rows[0]
    assert (row["types"], row["pattern"], row["entries_on_service"], row["entries_in_datasets"]) == (4, "xplan", 9, 0)
    assert row["first_one"] == {"entry_title": 1, "none": 1} and row["resource_title"] == {"generic": 1, "none": 1}
    assert row["chosen"] == {"entry_title": 1, "type_ambiguous": 1}, "what the probe of the step would choose (A24 F8)"
    assert "Probe waehlt entry_title:1 type_ambiguous:1, eindeutig uuid:0 uuid_1912:0 uuid_metadata:0" in survey._line(row)
    oapif = next(row for row in rows if row["host"] == "o.example.org")
    assert oapif["filter_equal"] is None and "Filter unbekannt" in survey._line(oapif)


def test_a_broken_answer_is_a_code_and_does_not_end_the_count(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(_body: bytes, _kind: str) -> Offer:
        raise RuntimeError("https://a.example.org/secret")

    monkeypatch.setattr(survey, "read_offer", broken)
    rows, _, _ = _survey(["a.example.org", "b.example.org"])
    assert [row["code"] for row in rows] == ["survey_error", "survey_error"]


def test_robots_is_a_code_and_the_host_is_not_asked() -> None:
    rows, asked, _ = _survey(["a.example.org"], robots={"a.example.org": "User-agent: *\nDisallow: /"})
    assert rows[0]["code"] == "robots" and asked == []


def test_after_the_budget_of_time_nothing_more_is_asked() -> None:
    ticks = iter([0.0, 0.0, 61.0])
    hosts = [f"h{i}.example.org" for i in range(survey.BATCH + 2)]
    rows, asked, _ = _survey(hosts, minutes=1, clock=lambda: next(ticks))
    assert len(asked) == survey.BATCH and [row["code"] for row in rows[survey.BATCH:]] == ["not_asked"] * 2


def test_no_service_asks_nothing() -> None:
    assert asyncio.run(survey.survey([], _opener(_server([]), []), {}, 1)) == []


def test_the_output_names_no_address_type_title_keyword_or_id() -> None:
    rows, _, _ = _survey(["a.example.org", "down.example.org"])
    text = json.dumps({"totals": survey.totals(rows, 4), "services": rows}, ensure_ascii=False)
    assert "://" not in text and "example.org/" not in text
    for secret in ("BP_Plan", "Bebauungspläne", "Bauleitplanung", "Flächennutzungsplan", "Gewässer", PLAN_ID, "a2401"):
        assert secret not in text
    summed = survey.totals(rows, 4)
    assert summed["codes"] == {"capabilities_http": 1, "ok": 1} and summed["entries_on_services_asked"] == 4
    assert summed["size_pattern"] == {"types_le_10 xplan": 1} and summed["filter_equal"] == 1


@pytest.mark.parametrize("argv", [["--max-services", "0"], ["--max-services", "61"], ["--max-minutes", "0"],
                                  ["--max-minutes", "31"]])
def test_the_numbers_are_bounded(argv: list[str]) -> None:
    with pytest.raises(SystemExit):
        survey._parse_args(argv)


class _Connection:
    """The two queries of ``main`` answered with made-up rows."""

    def __init__(self, ambiguous: list[tuple[object, ...]], services: list[tuple[object, ...]]) -> None:
        self.answers = {survey._AMBIGUOUS: ambiguous, survey._SERVICES: services}
        self.asked: list[str] = []

    def __enter__(self) -> _Connection:
        return self

    def __exit__(self, *_: object) -> None:
        return None

    def execute(self, query: str, *_: object) -> _Connection:
        self.asked.append(query)
        self.rows = self.answers.get(query, [])
        return self

    def fetchall(self) -> list[tuple[object, ...]]:
        return self.rows


def test_a_whole_run_prints_and_writes_hosts_codes_and_numbers_only(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    href = "https://a.example.org/wfs?SERVICE=WFS&TYPENAMES=xplan:BP_Plan"
    ambiguous = [_row(href, "Flächennutzungsplan", identifier=PLAN_ID), _row(href, "Gewässer")]
    connection = _Connection(ambiguous, [("e1", "govdata", _distributions(href)), ("e2", "govdata", _distributions(href))])
    monkeypatch.setenv("EARTHX_USER_AGENT", "EarthX-test/1.0 (+https://example.org/contact)")
    monkeypatch.setattr(survey.psycopg, "connect", lambda *_a, **_k: connection)
    monkeypatch.setattr(survey, "load_blocked", lambda: ())
    out = tmp_path / "typen.json"
    assert survey.main(["--max-services", "2", "--json", str(out)], _opener(_server([]), [])) == 0
    printed = capsys.readouterr().out
    assert connection.asked[0] == "SET default_transaction_read_only = on"
    assert "a.example.org wfs: 2 Eintraege (2 am Dienst), 4 Typen xplan" in printed
    assert "Dienste nach Eintraegen je Dienst (govdata): 2-5: 1 Dienste/2 Eintraege" in printed
    for text in (printed, out.read_text(encoding="utf-8")):
        assert "://" not in text and "BP_Plan" not in text and PLAN_ID not in text and "Gewässer" not in text


def test_a_bad_user_agent_ends_with_1_before_any_connection(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("no connection without a user agent")

    monkeypatch.setenv("EARTHX_USER_AGENT", "x" * 500)
    monkeypatch.setattr(survey.psycopg, "connect", refuse)
    assert survey.main(["--max-services", "1"]) == 1


def test_without_a_database_it_ends_with_3_and_names_no_address(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def refuse(*_args: object, **_kwargs: object) -> None:
        raise psycopg.OperationalError("connection to server at db.internal.example (10.0.0.9) failed")

    monkeypatch.setenv("EARTHX_USER_AGENT", "EarthX-test/1.0 (+https://example.org/contact)")
    monkeypatch.setattr(survey.psycopg, "connect", refuse)
    assert survey.main(["--max-services", "1"]) == 3
    out = capsys.readouterr().out
    assert "OperationalError" in out and "10.0.0.9" not in out and "internal" not in out


# --- F8 (A24 §6.4): which way the rule uuid takes, and what the probe of the step chooses -----------------------------


def test_the_ways_of_uuid_are_counted_apart_and_the_probe_chooses_by_the_metadata_link_alone() -> None:
    linked = TypeInfo("sh:a", metadata=(f"https://example.org/md/{PLAN_ID}",))
    named = TypeInfo(f"sh:{PLAN_ID.replace('-', '')}")
    offer = Offer("2.0.0", (linked, named, TypeInfo("sh:c")))
    landing = Entry("x", links=(f"https://geocat.example.org/#/metadata/{PLAN_ID}",))
    found = survey.match_entry(landing, offer)
    assert (found["uuid"], found["uuid_1912"], found["uuid_metadata"], found["uuid_identifier"]) == (
        "many", "many", "one", "none")
    assert found["chosen"] == "uuid" and found["first_one"] == "none"
    by_id = survey.match_entry(Entry("x", identifier=f"{PLAN_ID}@kanton"), offer)
    assert (by_id["uuid_identifier"], by_id["chosen"]) == ("one", "uuid")
    assert survey.match_entry(Entry("x"), offer)["chosen"] == "type_ambiguous"


def test_the_uuid_of_19_12_also_took_a_piece_of_a_longer_hash_and_the_probe_never_does() -> None:
    offer = Offer("2.0.0", (TypeInfo("a:x", metadata=("https://example.org/md/" + PLAN_ID.replace("-", "") + "beef",)),
                            TypeInfo("a:y")))
    found = survey.match_entry(Entry("z", identifier=PLAN_ID), offer)
    assert (found["uuid_1912"], found["uuid"], found["uuid_metadata"], found["chosen"]) == (
        "one", "none", "none", "type_ambiguous")


def test_first_one_is_only_a_rule_a_probe_would_try() -> None:
    offer = Offer("2.0.0", (TypeInfo("a:x", metadata=(f"https://example.org/md/{PLAN_ID}",)),
                            TypeInfo(f"a:{PLAN_ID}")))
    found = survey.match_entry(Entry("z", identifier=PLAN_ID), offer)
    assert found["uuid"] == "many" and found["uuid_metadata"] == "one" and found["first_one"] == "none"
