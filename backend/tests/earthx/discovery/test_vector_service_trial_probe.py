"""The probes of the trial of feature services (A4b §10): the probe of the step through the gateway, one per host.

Every answer is made up here and served by a mock transport (adr/0002); the capabilities are those of
``tests/fixtures/display/features``.
"""

from __future__ import annotations

import asyncio
import json
import stat
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import replace
from pathlib import Path

import httpx
import pytest

from earthx.catalog.display import DisplayRules
from earthx.catalog.display_profiles import format_token, read_display_profiles
from earthx.discovery import type_survey as survey
from earthx.discovery import vector_service_trial_probe as trial
from earthx.discovery.display_probe import Draft, Note
from earthx.discovery.feature_capabilities import entry_resource
from earthx.gateway import Gateway, Policy

RULES = DisplayRules(paid_offer=False)
FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "display" / "features"
WFS_20 = (FIXTURES / "wfs-2.0.0.xml").read_text(encoding="utf-8")
HITS = (FIXTURES / "hits-2.0.xml").read_bytes()
PAGE = (FIXTURES / "page.gml").read_bytes()


def test_the_profile_is_that_of_the_catalogue() -> None:
    profile = read_display_profiles()["vector-service"]
    assert trial.PROFILE == profile
    assert frozenset(trial.FORMATS) == profile.formats
    assert all(format_token(name) == name for name in trial.FORMATS)


def test_the_pages_of_a_trial_are_bounded_alike_in_the_probe_and_the_child() -> None:
    from earthx.jobs import display_trial

    assert trial.MAX_PAGES == display_trial.MAX_PAGES
    assert trial.MAX_SERVICES == display_trial.MAX_SERVICES


def _public(host: str, _port: int) -> tuple[str, ...]:
    return (f"93.184.{sum(host.encode()) % 200}.{len(host) % 200 + 1}",)


def _server(asked: list[str], robots: dict[str, str] | None = None) -> Callable[[httpx.Request], httpx.Response]:
    """A WFS on every host: capabilities with its GetFeature on that host, the number, a GML page; a host named
    ``down`` answers 503."""

    def handler(request: httpx.Request) -> httpx.Response:
        host = request.headers["host"]
        if request.url.path == "/robots.txt":
            text = (robots or {}).get(host)
            return httpx.Response(200, text=text) if text else httpx.Response(404)
        query = {key.upper(): value.lower() for key, value in request.url.params.multi_items()}
        asked.append(f"{host} {query.get('REQUEST', '')}{query.get('RESULTTYPE', '')}")
        if host.startswith("down."):
            return httpx.Response(503)
        if query.get("REQUEST") == "getcapabilities":
            return httpx.Response(200, content=WFS_20.replace("https://example.org/", f"https://{host}/").encode())
        if query.get("RESULTTYPE") == "hits":
            return httpx.Response(200, content=HITS)
        return httpx.Response(200, content=PAGE)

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


def _source(host: str) -> trial.Source:
    return trial.Source(host, "WFS", f"https://{host}/wfs?SERVICE=WFS&TYPENAMES=bsp:schutzgebiete")


def _probe(  # type: ignore[no-untyped-def]
    hosts: list[str], want: int = 10, pages: tuple[int, int] = (1, trial.MAX_PAGES), **server: object
):
    asked: list[str] = []
    policies: list[Policy] = []
    opener = _opener(_server(asked, **server), policies)  # type: ignore[arg-type]
    probed = asyncio.run(trial.probe_sources([_source(host) for host in hosts], opener, {}, RULES, want, pages=pages))
    return probed, asked, policies


def test_each_service_gets_the_probe_of_the_step_through_the_gateway() -> None:
    probed, asked, policies = _probe(["a.example.org", "down.example.org"])
    found = {item.host: item.found for item, _ in probed}
    assert isinstance(found["a.example.org"], Draft) and found["a.example.org"].pages == 3
    assert found["down.example.org"] == Note("capabilities_http")
    assert sorted(line for line in asked if line.startswith("a.")) == [
        "a.example.org getcapabilities", "a.example.org getfeature", "a.example.org getfeaturehits"]
    assert {line for line in asked if line.startswith("down.")} == {"down.example.org getcapabilities"}
    policy = policies[0]
    assert policy.obey_robots and not policy.log_paths and policy.max_connections_per_host == 1
    assert policy.allowed_hosts == frozenset({"a.example.org", "down.example.org"})


def test_the_probes_stop_once_enough_drafts() -> None:
    probed, _, _ = _probe([f"h{i}.example.org" for i in range(12)], want=2)
    assert len(probed) == trial.BATCH and sum(isinstance(item.found, Draft) for item, _ in probed) == trial.BATCH


def test_drafts_outside_the_pages_of_the_trial_do_not_stop_the_probes() -> None:
    probed, _, _ = _probe([f"h{i}.example.org" for i in range(12)], want=2, pages=(4, 100))
    assert len(probed) == 12, "each service has 3 pages, none counts for a trial of 4 pages or more"


def test_robots_and_a_long_crawl_delay_are_notes_as_in_the_step() -> None:
    robots = {"r.example.org": "User-agent: *\nDisallow: /\n",
              "c.example.org": f"User-agent: *\nCrawl-delay: {RULES.max_crawl_delay + 5:g}\n"}
    probed, asked, _ = _probe(["r.example.org", "c.example.org"], robots=robots)
    found = {item.host: item.found for item, _ in probed}
    assert found == {"r.example.org": Note("robots"), "c.example.org": Note("crawl_delay")}
    assert not any(line.startswith("r.") for line in asked)


def test_the_drafts_hold_the_pages_address_fewest_pages_first_and_a_summary_names_none() -> None:
    probed, _, _ = _probe(["a.example.org", "b.example.org"])
    drafts = trial._drafts(probed, 10)
    assert len(drafts) == 2 and [draft["pages"] for draft in drafts] == [3, 3]
    assert all("REQUEST=GetFeature" in draft["href"] and "COUNT=2000" in draft["href"] for draft in drafts)
    assert trial._drafts(probed, 1) == drafts[:1]
    assert trial._drafts(probed, 10, max_pages=2) == [], "a service above the pages of the trial is only probed"
    assert trial._drafts(probed, 10, min_pages=3) == drafts
    assert trial._drafts(probed, 10, min_pages=4) == [], "a trial of paging takes no service of fewer pages"
    for item, _ in probed:
        text = json.dumps(item.summary())
        assert "schutzgebiete" not in text and "https" not in text and "wfs?" not in text


@pytest.mark.parametrize("argv", [["--max-services", "0"], ["--max-services", "11"], ["--max-probes", "41"],
                                  ["--max-pages", "0"], ["--max-pages", "101"], ["--min-pages", "0"],
                                  ["--min-pages", "5", "--max-pages", "4"]])
def test_the_numbers_are_bounded(argv: list[str]) -> None:
    with pytest.raises(SystemExit):
        trial._parse_args([*argv, "--drafts", "/tmp/x.json"])


def test_the_drafts_file_is_readable_by_its_user_only(tmp_path: Path) -> None:
    path = tmp_path / "drafts.json"
    trial._write_private(path, "[]")
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


def _keyed(host: str, title: str | None, ambiguous: bool = True) -> trial.Source:
    """A service whose address names no type: only the keys of the entry can choose one (A24 §6.1)."""
    resource = entry_resource({"title": "WFS"}, title, ["Umwelt"], "DE-EX-0000-0001")
    return trial.Source(host, "WFS", f"https://{host}/wfs?SERVICE=WFS", resource, ambiguous)


def test_the_trial_hands_the_keys_of_the_entry_to_the_probe_and_counts_the_rules() -> None:
    asked: list[str] = []
    sources = [_keyed("a.example.org", "Pegelstellen"), _keyed("b.example.org", "Alles"),
               trial.Source("c.example.org", "WFS", "https://c.example.org/wfs?SERVICE=WFS&TYPENAMES=bsp:pegel")]
    probed = asyncio.run(trial.probe_sources(sources, _opener(_server(asked), []), {}, RULES, 10))
    found = {item.host: item for item, _ in probed}
    assert isinstance(found["a.example.org"].found, Draft) and found["a.example.org"].found.type_by == "entry_title"
    assert found["b.example.org"].found == Note("type_ambiguous", ("no_match", "keys:id+resource+title+keywords",
                                                                   "types_le_10", "whole:shared"))
    counts = trial.type_counts([item for item, _ in probed])
    assert counts["all"] == {"type_by": {"address": 1, "entry_title": 1},
                             "type_ambiguous": {"no_match keys:id+resource+title+keywords types_le_10 whole:shared": 1}}
    assert counts["ambiguous_before"]["type_by"] == {"entry_title": 1}
    summary = found["a.example.org"].summary()
    assert summary["type_by"] == "entry_title" and summary["ambiguous_before"] is True
    text = json.dumps([item.summary() for item, _ in probed]) + json.dumps(counts)
    assert "Pegelstellen" not in text and "Umwelt" not in text and "DE-EX" not in text and "pegel" not in text


def test_a_whole_trial_prints_the_rules_and_names_no_key(monkeypatch: pytest.MonkeyPatch,
                                                         capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    class _Connection:
        def __enter__(self) -> _Connection:
            return self

        def __exit__(self, *_: object) -> None:
            return None

        def execute(self, *_: object) -> None:
            return None

    monkeypatch.setenv("EARTHX_USER_AGENT", "EarthX-test/1.0 (+https://example.org/contact)")
    monkeypatch.setattr(trial.psycopg, "connect", lambda *_a, **_k: _Connection())
    monkeypatch.setattr(trial, "services_entries", lambda _conn: {})
    monkeypatch.setattr(trial, "pick_sources", lambda *_a, **_k: (
        [_keyed("a.example.org", "Pegelstellen"), _keyed("b.example.org", "Alles", ambiguous=False)], 0))
    monkeypatch.setattr(survey, "ambiguous_entries", lambda _conn, hosts: {
        trial.capabilities_of("https://a.example.org/wfs?SERVICE=WFS", "WFS"): (survey.Entry("Pegelstellen"),
                                                                              survey.Entry("Nichts"))})
    out = tmp_path / "probe.json"
    drafts = tmp_path / "drafts.json"
    argv = ["--max-probes", "2", "--ambiguous-first", "--drafts", str(drafts), "--json", str(out)]
    assert trial.main(argv, _opener(_server([]), [])) == 0
    printed = capsys.readouterr().out
    assert "1 vorher type_ambiguous" in printed
    assert "a.example.org wfs: Entwurf, 3 Seiten, Typ ueber entry_title, 1 Typen (vorher type_ambiguous)" in printed
    assert "Typ je Regel (alle Proben): entry_title 1; type_ambiguous je Einzelheit: no_match" \
           " keys:id+resource+title+keywords types_le_10 whole:shared 1" in printed
    assert "Typ je Regel (vorher type_ambiguous): entry_title 1; type_ambiguous je Einzelheit: keine" in printed
    assert "     2 Eintraege mit type_ambiguous am Dienst, Probe waehlt entry_title:1 type_ambiguous:1, eindeutig" \
           " uuid:0 uuid_1912:0 uuid_metadata:0 uuid_identifier:0" in printed
    assert "Eintraege mit type_ambiguous an den geprobten Diensten: 2, beurteilt 2; Probe waehlt entry_title 1," \
           " type_ambiguous 1; eindeutig uuid 0" in printed
    document = json.loads(out.read_text(encoding="utf-8"))
    assert document["types"]["all"]["type_by"] == {"entry_title": 1}
    assert document["entries_on_services"]["chosen"] == {"entry_title": 1, "type_ambiguous": 1}
    assert document["services"][0]["entries"]["entries"] == 2 and "entries" not in document["services"][1]
    for text in (printed, out.read_text(encoding="utf-8")):
        assert "://" not in text and "Pegelstellen" not in text and "Umwelt" not in text and "DE-EX" not in text


# --- A24 §6.4: the entries with type_ambiguous on a probed service, judged as the count judges them -------------------

KEYS_WFS = (FIXTURES / "wfs-2.0.0-keys.xml").read_text(encoding="utf-8")
UUID_A = "00000000-0000-4000-8000-00000000a241"


def _keys_server(asked: list[str]) -> Callable[[httpx.Request], httpx.Response]:
    """The server of ``_server``; a host named ``k`` answers its capabilities with four types and metadata links."""
    base = _server(asked)

    def handler(request: httpx.Request) -> httpx.Response:
        query = {key.upper(): value.lower() for key, value in request.url.params.multi_items()}
        host = request.headers["host"]
        if host.startswith("k.") and query.get("REQUEST") == "getcapabilities":
            asked.append(f"{host} getcapabilities")
            return httpx.Response(200, content=KEYS_WFS.replace("https://example.org/wfs", f"https://{host}/wfs").encode())
        return base(request)

    return handler


def _shared_entries() -> tuple[survey.Entry, ...]:
    return (survey.Entry("Anders", identifier=UUID_A),
            survey.Entry("Anders", identifier="DE-EX-ANDERS-0001", links=(f"https://geocat.example.org/#/metadata/{UUID_A}",)),
            survey.Entry("Flurstücke"),
            survey.Entry("Nichts"))


def test_the_capabilities_of_a_probe_judge_every_ambiguous_entry_of_its_service_without_another_request() -> None:
    asked: list[str] = []
    keyed = replace(_keyed("k.example.org", "Alles"), entries=_shared_entries())
    down = replace(_keyed("down.example.org", "Alles"), entries=_shared_entries()[:1])
    probed = asyncio.run(trial.probe_sources([keyed, down, _keyed("a.example.org", "Pegelstellen")],
                                             _opener(_keys_server(asked), []), {}, RULES, 10))
    found = {item.host: item for item, _ in probed}
    assert found["k.example.org"].found == Note("type_ambiguous", ("no_match", "keys:id+resource+title+keywords",
                                                                   "types_le_10", "whole:shared"))
    assert found["k.example.org"].entries == {
        "entries": 4, "code": "ok", "chosen": {"entry_title": 1, "type_ambiguous": 1, "uuid": 2},
        "uuid_one": {"uuid": 2, "uuid_1912": 2, "uuid_metadata": 2, "uuid_identifier": 1}}
    assert [line for line in asked if line.startswith("k.")] == ["k.example.org getcapabilities"]
    assert found["down.example.org"].entries == {"entries": 1, "code": "not_read"}
    assert found["a.example.org"].entries is None and "entries" not in found["a.example.org"].summary()
    totals = trial.entry_totals([item for item, _ in probed])
    assert totals == {"entries": 5, "entries_judged": 4, "chosen": {"entry_title": 1, "type_ambiguous": 1, "uuid": 2},
                      "uuid_one": {"uuid": 2, "uuid_1912": 2, "uuid_metadata": 2, "uuid_identifier": 1}}
    text = json.dumps([item.summary() for item, _ in probed]) + json.dumps(totals)
    assert UUID_A not in text and "a241" not in text and "Flurst" not in text and "geocat" not in text


def test_a_document_the_count_cannot_read_is_a_code_and_does_not_end_the_trial(monkeypatch: pytest.MonkeyPatch) -> None:
    assert trial._judged(b"<nothing/>", "wfs", _shared_entries()[:2]) == {"entries": 2, "code": "capabilities_invalid"}

    def broken(*_: object) -> None:
        raise RecursionError

    monkeypatch.setattr(survey, "entry_counts", broken)
    assert trial._judged(b"", "wfs", _shared_entries()[:1]) == {"entries": 1, "code": "count_error"}


def test_the_entries_go_to_the_source_whose_capabilities_address_they_share() -> None:
    entries = _shared_entries()
    sources = [trial.Source("k.example.org", "WFS", "https://k.example.org/wfs?SERVICE=WFS&REQUEST=GetFeature"),
               trial.Source("k.example.org", "WFS", "https://k.example.org/other?SERVICE=WFS"),
               trial.Source("o.example.org", "OGCAPIFEATURES", "https://o.example.org/ogc/collections/x/items")]
    shared = {trial.capabilities_of("https://k.example.org/wfs?service=wfs&request=GetCapabilities", ""): entries,
              "https://o.example.org/ogc/collections/x": entries[:1]}
    assert [len(source.entries) for source in trial.with_entries(sources, shared)] == [4, 0, 1]


def test_a_note_gateway_names_the_class_of_the_error_and_never_its_message() -> None:
    asked: list[str] = []
    base = _server(asked)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.headers["host"].startswith("loop.") and request.url.path != "/robots.txt":
            return httpx.Response(302, headers={"Location": f"https://loop.example.org/wfs{len(asked)}?SERVICE=WFS"})
        return base(request)

    probed = asyncio.run(trial.probe_sources([_source("loop.example.org"), _source("down.example.org")],
                                             _opener(handler, []), {}, RULES, 10))
    found = {item.host: item.found for item, _ in probed}
    assert found["loop.example.org"] == Note("gateway", ("TooManyRedirects",))
    assert found["down.example.org"] == Note("capabilities_http") and found["down.example.org"].detail == ()
    assert "/wfs" not in json.dumps([item.summary() for item, _ in probed])


# --- A24b: a block of all types of a WFS --------------------------------------------------------------------------------


def test_a_block_of_all_types_counts_its_types_and_hands_their_labels_only_to_the_drafts() -> None:
    from earthx.catalog.display import DisplayKind
    from earthx.catalog.display_tiles import BlockAddress
    from earthx.discovery.feature_capabilities import ENTRY_COUNT

    href = "https://a.example.org/wfs?SERVICE=WFS&REQUEST=GetFeature&TYPENAMES=bsp:pegel,bsp:schutzgebiete"
    found = Draft(BlockAddress(DisplayKind.VECTOR, href, "0123456789abcdef", legend="style"), whole=True, pages=100,
                  type_by="whole", types=(("bsp:pegel", "Pegelstellen"), ("bsp:schutzgebiete", "Schutzgebiete")))
    item = trial.Probed("a.example.org", "wfs", found)
    assert item.summary()["types"] == 2 and item.summary()["type_by"] == "whole"
    assert "Pegel" not in json.dumps(item.summary()) and "bsp:" not in json.dumps(item.summary())
    drafts = trial._drafts([(item, href)], 10)
    assert drafts[0]["types"] == {"bsp:pegel": "Pegelstellen", "bsp:schutzgebiete": "Schutzgebiete"}
    big = trial.Probed("b.example.org", "wfs", Draft(found.address, whole=True, pages=500, type_by="whole",
                                                      types=found.types))
    probed, _, _ = _probe(["c.example.org"])
    picked = trial._drafts([*probed, (big, href), (item, href)], 2, max_pages=100, min_pages=3)
    assert [draft["host"] for draft in picked] == ["a.example.org", "b.example.org"], \
        "blocks first, whatever their estimate: the child stops them at its own pages"
    source = trial.Source("a.example.org", "WFS", "https://a.example.org/wfs?SERVICE=WFS&REQUEST=GetCapabilities")
    counted = trial.with_counts([source], {trial.capabilities_of("https://a.example.org/wfs", "WFS"): 1})
    assert counted[0].resource[ENTRY_COUNT] == 1
    assert trial.with_counts([source], {})[0].resource[ENTRY_COUNT] is None
