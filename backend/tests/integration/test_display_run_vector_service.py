"""T-C: feature services (WFS, OGC API Features) through the display step (A4b plan §4.2, F4; adr/0039 §5.4, §8.5).

The step probes a service with its capabilities, its number and its first page, writes the block and the request of its
import with the address the worker pages through, and asks no more pages of a host per run than the budget allows. The
gateway is faked with the synthetic answers of ``tests/fixtures/display/features``; addresses lie under ``example.org``.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field, replace
from datetime import date
from pathlib import Path
from types import MappingProxyType

import psycopg

from earthx.catalog.display import DisplayRules
from earthx.catalog.display_profiles import read_display_profiles
from earthx.catalog.display_tiles import split_query, unquote_value
from earthx.catalog.licences import LicenceTerm
from earthx.catalog.registry import LicenseInfo, LicenseTier
from earthx.discovery.display_run import run_display, run_numbers, summary_text
from earthx.discovery.feature_capabilities import TypeKeys, type_keys
from earthx.discovery.steering import Steering
from earthx.discovery.vector_service_trial_probe import pick_sources
from earthx.gateway import GatewayResponse
from tests.integration.listed_rows import insert_row

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "display" / "features"
WFS_20 = (FIXTURES / "wfs-2.0.0.xml").read_text(encoding="utf-8")
#: The fixture with both types in one CRS, as a block of all types needs it (A24b).
ONE_CRS = WFS_20.replace("urn:ogc:def:crs:EPSG::4326", "urn:ogc:def:crs:EPSG::25832")
HITS = (FIXTURES / "hits-2.0.xml").read_bytes()
PAGE = (FIXTURES / "page.gml").read_bytes()
RULES = DisplayRules(paid_offer=False)
DAY = date(2026, 12, 1)
BOX = (9.6, 47.3, 13.8, 50.5)
PROFILES = read_display_profiles()


def _term(ref: str, licence_class: str) -> LicenceTerm:
    licence = LicenseInfo(
        spdx_id=None, name=f"Licence {ref}", url=f"https://licence.example.org/{ref}", commercial_use=True,
        distribution=True, derivatives=True, share_alike=False, attribution_required=True, tier=LicenseTier.CATALOG,
        attribution_modified=None, attribution_unmodified=None, terms=None,
    )
    return LicenceTerm(ref, licence_class, (f"statement {ref}",), licence, date(2026, 11, 1))


TERMS = MappingProxyType({f"lic-{c.lower()}": _term(f"lic-{c.lower()}", c) for c in ("K1", "K5")})


@dataclass
class _Services:
    """What the fake services answer: capabilities with ``GetFeature`` on the host asked, the number, a first page.
    ``address`` puts hosts on one address, as the gateway's ``address_of`` would."""

    hits: bytes = HITS
    address: dict[str, str] = field(default_factory=dict)
    capabilities: str = WFS_20
    asked: list[tuple[str, str, str | None]] = field(default_factory=list)

    def get(self, url: str, headers: dict[str, str] | None) -> GatewayResponse:
        host = url.split("/")[2]
        query = {key.upper(): unquote_value(value).lower() for key, value in split_query(url)[1]}
        request = query.get("REQUEST", "")
        self.asked.append((host, request + query.get("RESULTTYPE", ""), (headers or {}).get("Accept")))
        if request == "getcapabilities":
            body = self.capabilities.replace("https://example.org/", f"https://{host}/").encode("utf-8")
        elif query.get("RESULTTYPE") == "hits":
            body = self.hits
        else:
            body = PAGE
        return GatewayResponse(200, {"content-type": "text/xml"}, body)


def _open(services: _Services) -> Callable:
    @asynccontextmanager
    async def open_gateway(policy) -> AsyncIterator:
        class _Gateway:
            async def head(self, url: str, **_: object) -> GatewayResponse:
                raise AssertionError("a feature service is never asked with a HEAD")

            async def get(self, url: str, headers: dict[str, str] | None = None, **_: object) -> GatewayResponse:
                assert url.split("/")[2] in policy.allowed_hosts
                assert not any(key.lower() == "range" for key in headers or {}), "a generated answer ignores Range"
                return services.get(url, headers)

            def crawl_delay(self, host: str) -> None:
                return None

            def address_of(self, host: str) -> str | None:
                return services.address.get(host)

        yield _Gateway()

    return open_gateway


def _entry(conn: psycopg.Connection, dataset_id: str, *, host: str = "wfs.example.org", licence: str = "lic-k1",
           href: str | None = None) -> None:
    insert_row(conn, dataset_id, bbox=BOX)
    resources = [{"format": "WFS", "href": href or f"https://{host}/wfs?SERVICE=WFS&TYPENAMES=bsp:schutzgebiete"}]
    conn.execute(
        "UPDATE public.earthx_listed_entry SET license_ref = %s,"
        " content = content || jsonb_build_object('earthx:distributions', %s::jsonb) WHERE dataset_id = %s",
        (licence, json.dumps(resources), dataset_id),
    )


def _run(conn: psycopg.Connection, tmp_path: Path, services: _Services, rules: DisplayRules = RULES):
    return run_display(conn, rules=rules, profiles=PROFILES, terms=TERMS, blocked=(), steering=Steering(), hosts={},
                       approvals=tmp_path, day=DAY, dry_run=False, open_gateway=_open(services))


def _imports(conn: psycopg.Connection) -> dict[str, tuple[str, str, str, str]]:
    rows = conn.execute("SELECT dataset_id, status, profile, host, source FROM public.earthx_display_import").fetchall()
    return {row[0]: tuple(row[1:]) for row in rows}


def _query(url: str) -> dict[str, str]:
    return {key.upper(): unquote_value(value) for key, value in split_query(url)[1]}


def test_a_wfs_is_probed_and_its_import_pages_through_its_getfeature(conn: psycopg.Connection, tmp_path: Path) -> None:
    _entry(conn, "schutz")
    services = _Services()
    run = _run(conn, tmp_path, services)
    block = conn.execute("SELECT kind, legend, state, version FROM public.earthx_listed_display"
                         " WHERE dataset_id = 'schutz'").fetchone()
    assert block[:3] == ("vector", "style", "display_review") and len(block[3]) == 16
    status, profile, host, source = _imports(conn)["schutz"]
    assert (status, profile, host) == ("queued", "vector-service", "wfs.example.org")
    assert source.startswith("https://wfs.example.org/wfs?")
    assert _query(source) | {"OUTPUTFORMAT": ""} == {
        "MAP": "schutz", "SERVICE": "WFS", "VERSION": "2.0.0", "REQUEST": "GetFeature",
        "TYPENAMES": "bsp:schutzgebiete", "OUTPUTFORMAT": "", "COUNT": "2000"}
    assert [request for _, request, _ in services.asked] == ["getcapabilities", "getfeaturehits", "getfeature"]
    assert all(accept for _, _, accept in services.asked), "a service is asked with Accept"
    assert run.imports["requested"] == 1
    check = conn.execute("SELECT outcome, reason FROM public.earthx_display_check WHERE dataset_id = 'schutz'").fetchone()
    assert check == ("unchecked", "import_pending")


def test_the_imports_of_one_host_stay_within_its_pages_and_the_rest_waits(conn: psycopg.Connection,
                                                                           tmp_path: Path) -> None:
    for name in ("schutz-a", "schutz-b", "schutz-c"):
        _entry(conn, name)
    _entry(conn, "other", host="geo.example.org")
    rules = replace(RULES, service_pages_per_host=4)
    run = _run(conn, tmp_path, _Services(), rules)
    imports = _imports(conn)
    on_host = [name for name, row in imports.items() if row[2] == "wfs.example.org"]
    assert len(on_host) == 1, "4500 features are 3 pages of 2000; a second import would take 6 of 4"
    assert "other" in imports, "the budget is per host"
    assert run.imports["pages_held"] == 2 and run.imports["requested"] == 2
    checks = conn.execute("SELECT profile, outcome, reason FROM public.earthx_display_check").fetchall()
    assert checks == [("vector-service", "unchecked", "import_pending")] * 4, "a held block waits without a note"


def test_the_first_import_of_a_host_fits_even_above_the_budget(conn: psycopg.Connection, tmp_path: Path) -> None:
    _entry(conn, "schutz")
    run = _run(conn, tmp_path, _Services(), replace(RULES, service_pages_per_host=1))
    assert run.imports["requested"] == 1 and "schutz" in _imports(conn)


def test_hosts_on_one_address_take_one_import_per_run(conn: psycopg.Connection, tmp_path: Path) -> None:
    # F13 (Otto, 17.12.2026), option 3: one import per shared address and run; a host alone on its address is not held.
    _entry(conn, "a", host="a.example.org")
    _entry(conn, "b", host="b.example.org")
    _entry(conn, "c", host="c.example.org")
    services = _Services(address={"a.example.org": "one", "b.example.org": "one"})
    run = _run(conn, tmp_path, services)
    imports = _imports(conn)
    assert "c" in imports and len(imports) == 2 and len(set(imports) & {"a", "b"}) == 1
    assert run.imports["address_shared"] == 1 and run.imports["requested"] == 2


def test_the_held_import_of_a_shared_address_comes_in_the_next_run(conn: psycopg.Connection, tmp_path: Path) -> None:
    _entry(conn, "a", host="a.example.org")
    _entry(conn, "b", host="b.example.org")
    services = _Services(address={"a.example.org": "one", "b.example.org": "one"})
    _run(conn, tmp_path, services)
    (first,) = _imports(conn)
    conn.execute("UPDATE public.earthx_display_import SET status = 'failed', reason = 'http_404'")
    run = _run(conn, tmp_path, services)
    assert set(_imports(conn)) == {"a", "b"} and run.imports["requested"] == 1
    assert first in _imports(conn)


def test_the_next_run_checks_a_service_block_as_a_service_and_a_held_one_gets_its_import(
        conn: psycopg.Connection, tmp_path: Path) -> None:
    _entry(conn, "schutz-a")
    _entry(conn, "schutz-b")
    services = _Services()
    rules = replace(RULES, service_pages_per_host=4)
    _run(conn, tmp_path, services, rules)
    assert len(_imports(conn)) == 1
    requested = next(iter(_imports(conn)))
    conn.execute("UPDATE public.earthx_display_import SET status = 'failed', reason = 'http_404'")
    services.asked.clear()
    run = _run(conn, tmp_path, services, rules)
    assert run.imports["requested"] == 1 and len(_imports(conn)) == 2
    assert {request for _, request, _ in services.asked} == {"getcapabilities", "getfeaturehits", "getfeature"}
    assert conn.execute("SELECT outcome, reason FROM public.earthx_display_check WHERE dataset_id = %s",
                        (requested,)).fetchone() == ("failed", "http_404")


def test_a_service_above_the_limit_is_a_note_and_asks_no_page(conn: psycopg.Connection, tmp_path: Path) -> None:
    _entry(conn, "schutz")
    services = _Services(hits=b'<FeatureCollection numberMatched="600000"/>')
    _run(conn, tmp_path, services)
    assert _imports(conn) == {}
    assert [request for _, request, _ in services.asked] == ["getcapabilities", "getfeaturehits"]
    assert conn.execute("SELECT count(*) FROM public.earthx_listed_display").fetchone()[0] == 0


def test_the_trial_picks_one_service_per_host_and_never_one_without_a_licence_for_vectors(
        conn: psycopg.Connection) -> None:
    _entry(conn, "a1", host="a.example.org")
    _entry(conn, "a2", host="a.example.org")
    _entry(conn, "b", host="b.example.org")
    _entry(conn, "k5", host="k5.example.org", licence="lic-k5")
    _entry(conn, "unknown", host="u.example.org", licence="lic-gone")
    picked, refused = pick_sources(conn, 10, "a4b", TERMS, RULES)
    assert sorted(source.host for source in picked) == ["a.example.org", "b.example.org"]
    assert refused == 2
    assert all(s.fmt == "WFS" and s.href.startswith(f"https://{s.host}/") and not s.ambiguous for s in picked)
    assert len(pick_sources(conn, 1, "a4b", TERMS, RULES)[0]) == 1


def _find(conn: psycopg.Connection, dataset_id: str, identifier: str, landing: str | None = None) -> None:
    """The find of an entry in ``earthx_record_state`` with its DCAT identifier and landing page (A24 F2, F8)."""
    run = conn.execute("INSERT INTO public.earthx_harvest_run (source_id, kind, status, lease_until, finished_at)"
                       " VALUES ('src-1', 'full', 'done', now(), clock_timestamp()) RETURNING run_id").fetchone()
    conn.execute(
        "INSERT INTO public.earthx_record_state (source_id, source_key, state, extracted, extracted_sha256, extent_known,"
        " last_seen_run) VALUES ('src-1', %s, 'extracted', %s::jsonb, %s, true, %s)",
        (dataset_id, json.dumps({"identifier": identifier, "landing_url": landing}), "0" * 64, run[0]))


def _keys(conn: psycopg.Connection, dataset_id: str, title: str, keywords: list[str], source: str | None = None) -> None:
    values = {"title": title, "keywords": keywords, **({"earthx:listing": {"source_url": source}} if source else {})}
    conn.execute("UPDATE public.earthx_listed_entry SET content = content || %s::jsonb WHERE dataset_id = %s",
                 (json.dumps(values), dataset_id))


def test_the_queue_reads_title_keywords_and_the_identifier_of_the_find(conn: psycopg.Connection) -> None:
    from earthx.discovery.display_queue import read_rows

    _entry(conn, "with-find")
    _entry(conn, "without-find")
    _keys(conn, "with-find", "Pegelstellen", ["Wasser", "Pegel"], "https://catalogue.example.org/record/p")
    _find(conn, "with-find", "DE-EX-PEGEL-0001", "https://geocat.example.org/md/p")
    rows = {row.dataset_id: row for row in read_rows(conn)}
    assert (rows["with-find"].title, rows["with-find"].keywords, rows["with-find"].identifier) == (
        "Pegelstellen", ("Wasser", "Pegel"), "DE-EX-PEGEL-0001")
    assert rows["with-find"].links == ("https://geocat.example.org/md/p", "https://catalogue.example.org/record/p")
    assert rows["without-find"].identifier is None and rows["without-find"].keywords == ()
    assert rows["without-find"].links == ()


def test_the_step_chooses_the_type_by_the_title_of_the_entry_and_counts_the_rule(conn: psycopg.Connection,
                                                                                tmp_path: Path) -> None:
    _entry(conn, "pegel", href="https://wfs.example.org/wfs?SERVICE=WFS")
    _entry(conn, "alles", host="geo.example.org", href="https://geo.example.org/wfs?SERVICE=WFS")
    _entry(conn, "alles-2", host="geo.example.org", href="https://geo.example.org/wfs?SERVICE=WFS")  # no block (A24b)
    _keys(conn, "pegel", "Pegelstellen", [])
    _keys(conn, "alles", "Alle Daten", ["Umwelt"])
    run = _run(conn, tmp_path, _Services())
    assert _query(_imports(conn)["pegel"][3])["TYPENAMES"] == "bsp:pegel"
    assert run.type_by == {("vector-service", "entry_title"): 1}
    assert run.note_details[("vector-service", "type_ambiguous", "keys:title+keywords")] == 1
    assert run.note_details[("vector-service", "type_ambiguous", "no_match")] == 2
    assert run.note_details[("vector-service", "type_ambiguous", "whole:shared")] == 2
    numbers = run_numbers(run)
    assert numbers["type_by"] == [["vector-service", "entry_title", 1]]
    assert "vector-service type_by:entry_title: 1" in summary_text(run)
    for text in (json.dumps(numbers), summary_text(run)):
        assert "Pegelstellen" not in text and "Umwelt" not in text and "Alle Daten" not in text


def test_the_trial_takes_the_keys_of_an_entry_and_first_the_hosts_that_were_ambiguous(
        conn: psycopg.Connection) -> None:
    for name, host in (("plain", "a.example.org"), ("other", "b.example.org"), ("unclear", "b.example.org")):
        _entry(conn, name, host=host, href=f"https://{host}/wfs?SERVICE=WFS")
    _keys(conn, "unclear", "Pegelstellen", ["Pegel"], "https://catalogue.example.org/record/p")
    _find(conn, "unclear", "DE-EX-PEGEL-0001", "https://geocat.example.org/md/p")
    conn.execute("INSERT INTO public.earthx_display_check (dataset_id, art, profile, host, outcome, reason, checked_at)"
                 " VALUES ('unclear', 'vector', 'vector-service', 'b.example.org', 'noted', 'type_ambiguous', now())")
    picked, _ = pick_sources(conn, 10, "a4b", TERMS, RULES, ambiguous_first=True)
    assert [(s.host, s.ambiguous) for s in picked] == [("b.example.org", True), ("a.example.org", False)]
    assert type_keys(picked[0].resource) == TypeKeys(None, "Pegelstellen", ("Pegel",), "DE-EX-PEGEL-0001", (
        "https://geocat.example.org/md/p", "https://catalogue.example.org/record/p"))
    assert not any(s.ambiguous for s in pick_sources(conn, 10, "a4b", TERMS, RULES)[0]), "only when asked"


def test_a_host_with_a_longer_spacing_in_its_line_gets_its_import_like_any_other(conn: psycopg.Connection,
                                                                                  tmp_path: Path) -> None:
    """QS-2 is done (Otto, 18.12.2026): the worker keeps the interval of the line, so the step no longer holds the host."""
    from earthx.catalog.hosts import HostLimit

    _entry(conn, "slow", host="slow.example.org")
    run = run_display(conn, rules=RULES, profiles=PROFILES, terms=TERMS, blocked=(), steering=Steering(),
                      hosts={"slow.example.org": HostLimit(1, 16.0, "rule")}, approvals=tmp_path, day=DAY,
                      dry_run=False, open_gateway=_open(_Services()))
    assert list(_imports(conn)) == ["slow"] and run.imports["requested"] == 1 and "host_interval" not in run.imports


def _worker_done(conn: psycopg.Connection, dataset_id: str) -> None:
    conn.execute(
        "UPDATE public.earthx_display_import SET status = 'done', outcome = 'passed', check_reason = 'ok',"
        " geometry = 'point', features = 40, west = 11.25, south = 48.22, east = 11.55, north = 48.38, min_zoom = 0,"
        " max_zoom = 14, checked_at = now() WHERE dataset_id = %s", (dataset_id,))


def test_a_service_import_older_than_the_longest_age_is_renewed_under_its_own_version(
        conn: psycopg.Connection, tmp_path: Path) -> None:
    """A4b F6: the version of a service does not see a change in the middle of its data; its import is made anew after
    ``service_max_age_days``. The visible block stands on its old files until the new import passed."""
    _entry(conn, "schutz")
    services = _Services()
    _run(conn, tmp_path, services)
    old = conn.execute("SELECT version FROM public.earthx_display_import WHERE dataset_id = 'schutz'").fetchone()[0]
    _worker_done(conn, "schutz")
    _run(conn, tmp_path, services)
    conn.execute("UPDATE public.earthx_listed_display SET state = 'display_visible', approved_on = now()")
    assert conn.execute("SELECT version FROM public.earthx_listed_display").fetchone()[0] == old
    # 25 days since its files were last confirmed (due), 200 days since the import was made.
    conn.execute("UPDATE public.earthx_display_import SET checked_at = now() - interval '25 days', confirmed_at = NULL,"
                 " requested_at = now() - interval '200 days'")
    run = _run(conn, tmp_path, services)
    assert run.imports["renewed"] == 1 and run.imports["requested"] == 1
    row = conn.execute("SELECT version, status FROM public.earthx_display_import").fetchone()
    assert row == (f"{old}r1", "queued")
    block = conn.execute("SELECT version, state FROM public.earthx_listed_display").fetchone()
    assert block == (old, "display_visible"), "the block keeps its files until the new import passed"
    assert conn.execute("SELECT outcome, reason FROM public.earthx_display_check").fetchone() == (
        "unchecked", "import_pending")
    # The worker passes it; the next run takes it and asks for nothing more.
    _worker_done(conn, "schutz")
    run = _run(conn, tmp_path, services)
    assert conn.execute("SELECT version FROM public.earthx_listed_display").fetchone()[0] == f"{old}r1"
    assert run.imports["renewed"] == 0
    conn.execute("UPDATE public.earthx_display_import SET checked_at = now() - interval '25 days', confirmed_at = NULL")
    run = _run(conn, tmp_path, services)
    assert run.imports["renewed"] == 0 and run.imports["confirmed"] == 1, "the renewed version is the same description"


def test_a_service_import_below_the_longest_age_is_only_confirmed(conn: psycopg.Connection, tmp_path: Path) -> None:
    _entry(conn, "schutz")
    services = _Services()
    _run(conn, tmp_path, services)
    _worker_done(conn, "schutz")
    _run(conn, tmp_path, services)
    conn.execute("UPDATE public.earthx_listed_display SET state = 'display_visible', approved_on = now()")
    conn.execute("UPDATE public.earthx_display_import SET checked_at = now() - interval '25 days', confirmed_at = NULL,"
                 " requested_at = now() - interval '170 days'")
    run = _run(conn, tmp_path, services)
    assert run.imports["confirmed"] == 1 and run.imports["renewed"] == 0


def test_a_renewal_waits_for_the_pages_of_its_host_like_a_new_import(conn: psycopg.Connection, tmp_path: Path) -> None:
    for name in ("schutz-a", "schutz-b"):
        _entry(conn, name)
    services = _Services()
    rules = replace(RULES, service_pages_per_host=4)
    _run(conn, tmp_path, services, rules)
    first = next(iter(_imports(conn)))
    _worker_done(conn, first)
    _run(conn, tmp_path, services, rules)
    conn.execute("UPDATE public.earthx_listed_display SET state = 'display_visible', approved_on = now()"
                 " WHERE dataset_id = %s", (first,))
    conn.execute("UPDATE public.earthx_display_import SET checked_at = now() - interval '25 days', confirmed_at = NULL,"
                 " requested_at = now() - interval '200 days' WHERE dataset_id = %s", (first,))
    run = _run(conn, tmp_path, services, rules)
    assert run.imports["renewed"] + run.imports["pages_held"] >= 1


def test_the_run_reports_where_the_imports_of_a_host_stand_and_keeps_their_numbers_out_of_the_notes(
        conn: psycopg.Connection, tmp_path: Path) -> None:
    """A4b F14: per host the states and the numbers of the worker; the failure of a host shows in them, not in a note."""
    from earthx.discovery.display_run import run_numbers, summary_text

    _entry(conn, "schutz-a")
    _entry(conn, "schutz-b")
    services = _Services()
    _run(conn, tmp_path, services)
    _worker_done(conn, "schutz-a")
    conn.execute("UPDATE public.earthx_display_import SET detail = ARRAY['pages:3','read:250','matched:250','dropped:4']"
                 " WHERE dataset_id = 'schutz-a'")
    conn.execute("UPDATE public.earthx_display_import SET status = 'failed', reason = 'truncated',"
                 " detail = ARRAY['pages:5','read:400','matched:500'] WHERE dataset_id = 'schutz-b'")
    run = _run(conn, tmp_path, services)
    host = run_numbers(run)["service_hosts"]["wfs.example.org"]
    assert host == {"done": 1, "failed:truncated": 1, "pages": 8, "read": 650, "matched": 750, "dropped": 4, "gap": 100}
    text = summary_text(run)
    assert "wfs.example.org: done 1, failed:truncated 1; Seiten 8, gelesen 650, Lücke 100, Doppelte 0, verworfen 4" in text
    assert not any(item.startswith(("pages:", "read:", "matched:", "dropped:")) for *_, item in run.note_details), (
        "the numbers are no notes")
    assert "schutz-a" not in text and "schutz-b" not in text


def _passed_and_visible(conn: psycopg.Connection, tmp_path: Path, services: _Services, *names: str) -> str:
    """Entries with a passed import taken into a visible block; the version they stand on."""
    for name in names:
        _entry(conn, name, host=f"{name}.example.org")
    _run(conn, tmp_path, services)
    for name in names:
        _worker_done(conn, name)
    _run(conn, tmp_path, services)
    conn.execute("UPDATE public.earthx_listed_display SET state = 'display_visible', approved_on = now()"
                 " WHERE dataset_id = ANY(%s)", (list(names),))
    return conn.execute("SELECT version FROM public.earthx_listed_display WHERE dataset_id = %s", (names[0],)).fetchone()[0]


def _due_for_renewal(conn: psycopg.Connection, *names: str) -> None:
    conn.execute("UPDATE public.earthx_display_import SET checked_at = now() - interval '25 days', confirmed_at = NULL,"
                 " requested_at = now() - interval '200 days' WHERE dataset_id = ANY(%s)", (list(names),))


def test_a_renewal_that_failed_for_a_reason_of_the_run_is_asked_again_under_its_own_version(
        conn: psycopg.Connection, tmp_path: Path) -> None:
    """The plain version names the files the visible block stands on; the worker deletes the files of a version before it
    uploads them, so a retry of the renewal must never ask for it."""
    services = _Services()
    old = _passed_and_visible(conn, tmp_path, services, "schutz")
    _due_for_renewal(conn, "schutz")
    assert _run(conn, tmp_path, services).imports["renewed"] == 1
    conn.execute("UPDATE public.earthx_display_import SET status = 'failed', reason = 'time_limit',"
                 " updated_at = now() - interval '8 days', requested_at = now() - interval '8 days'"
                 " WHERE dataset_id = 'schutz'")
    run = _run(conn, tmp_path, services)
    row = conn.execute("SELECT version, status FROM public.earthx_display_import WHERE dataset_id = 'schutz'").fetchone()
    assert row == (f"{old}r1", "queued") and run.imports["requested"] == 1
    assert conn.execute("SELECT version FROM public.earthx_listed_display WHERE dataset_id = 'schutz'").fetchone()[0] == old


def test_a_renewal_the_budget_holds_still_confirms_the_files_of_the_block(
        conn: psycopg.Connection, tmp_path: Path) -> None:
    """Two services on one address are due for a renewal; one is asked, the other waits for the next run, and its files
    are extended meanwhile, so they do not run out under the visible block."""
    services = _Services()
    _passed_and_visible(conn, tmp_path, services, "schutz-a", "schutz-b")
    _due_for_renewal(conn, "schutz-a", "schutz-b")
    services.address = {"schutz-a.example.org": "one", "schutz-b.example.org": "one"}
    run = _run(conn, tmp_path, services)
    assert run.imports["renewed"] == 1 and run.imports["address_shared"] == 1 and run.imports["confirmed"] == 1
    held = conn.execute("SELECT dataset_id, version, confirmed_at IS NOT NULL FROM public.earthx_display_import"
                        " WHERE version NOT LIKE '%%r1'").fetchall()
    assert len(held) == 1 and held[0][2], "the held import is confirmed, not renewed"


def test_the_trial_probes_the_address_most_ambiguous_entries_share_and_reads_them_as_the_count(
        conn: psycopg.Connection) -> None:
    from earthx.discovery.type_survey import ambiguous_entries
    from earthx.discovery.vector_service_trial_probe import with_entries

    shared, alone = "https://b.example.org/wfs?SERVICE=WFS", "https://b.example.org/other/wfs?SERVICE=WFS"
    for name, href in (("s-1", shared), ("s-2", shared), ("s-3", shared), ("lone", alone), ("plain", alone)):
        _entry(conn, name, host="b.example.org", href=href)
    for name in ("s-1", "s-2", "s-3", "lone"):
        conn.execute("INSERT INTO public.earthx_display_check (dataset_id, art, profile, host, outcome, reason,"
                     " checked_at) VALUES (%s, 'vector', 'vector-service', 'b.example.org', 'noted', 'type_ambiguous',"
                     " now())", (name,))
    _find(conn, "s-2", "DE-EX-0002", "https://geocat.example.org/md/s2")
    for seed in ("a4b", "x", "y", "z"):
        picked, _ = pick_sources(conn, 10, seed, TERMS, RULES, ambiguous_first=True)
        assert [(s.host, s.href, s.ambiguous) for s in picked] == [("b.example.org", shared, True)], seed
    found = ambiguous_entries(conn, ["b.example.org", "elsewhere.example.org"])
    assert sorted(len(entries) for entries in found.values()) == [1, 3]
    judged = with_entries(picked, found)[0].entries
    assert len(judged) == 3 and any(e.identifier == "DE-EX-0002" and e.links == ("https://geocat.example.org/md/s2",)
                                    for e in judged)
    assert ambiguous_entries(conn, []) == {} and ambiguous_entries(conn, ["elsewhere.example.org"]) == {}


# --- A24b: all types of a WFS as one block -----------------------------------------------------------------------------


def _types(conn: psycopg.Connection, dataset_id: str) -> object:
    return conn.execute("SELECT types FROM public.earthx_display_import WHERE dataset_id = %s",
                        (dataset_id,)).fetchone()[0]


def test_a_service_with_one_entry_and_no_rule_is_one_block_of_all_its_types(conn: psycopg.Connection,
                                                                           tmp_path: Path) -> None:
    _entry(conn, "alles", href="https://wfs.example.org/wfs?SERVICE=WFS")
    services = _Services(capabilities=ONE_CRS)
    run = _run(conn, tmp_path, services)
    assert _query(_imports(conn)["alles"][3])["TYPENAMES"] == "bsp:schutzgebiete,bsp:pegel"
    assert _types(conn, "alles") == {"bsp:schutzgebiete": "Schutzgebiete", "bsp:pegel": "Pegelstellen"}
    assert [request for _, request, _ in services.asked] == ["getcapabilities", "getfeature"], "no number (§10.3)"
    assert run.type_by == {("vector-service", "whole"): 1}
    assert run.probed[("vector-service", "K1", "whole_service")] == 1
    for text in (json.dumps(run_numbers(run)), summary_text(run)):
        assert "Pegelstellen" not in text and "bsp:" not in text


def test_types_of_two_crs_are_no_block(conn: psycopg.Connection, tmp_path: Path) -> None:
    """The types of the fixture answer in EPSG:25832 and EPSG:4326: one layer would mix them (review B1)."""
    _entry(conn, "alles", href="https://wfs.example.org/wfs?SERVICE=WFS")
    run = _run(conn, tmp_path, _Services())
    assert "alles" not in _imports(conn) and run.notes[("vector-service", "type_ambiguous")] == 1


def test_the_recheck_of_a_block_of_all_types_counts_the_entries_at_its_service(conn: psycopg.Connection,
                                                                              tmp_path: Path) -> None:
    """F10 = 1: the rule of §10.1 holds on the recheck too; a second entry at the service ends the block."""
    _entry(conn, "alles", href="https://wfs.example.org/wfs?SERVICE=WFS")
    services = _Services(capabilities=ONE_CRS)
    _run(conn, tmp_path, services)
    _worker_done(conn, "alles")
    _run(conn, tmp_path, services)
    conn.execute("UPDATE public.earthx_listed_display SET state = 'display_visible', approved_on = now()")
    conn.execute("UPDATE public.earthx_display_import SET checked_at = now() - interval '25 days', confirmed_at = NULL")
    run = _run(conn, tmp_path, services)
    assert run.imports["confirmed"] == 1, "the same block again"
    assert _types(conn, "alles") == {"bsp:schutzgebiete": "Schutzgebiete", "bsp:pegel": "Pegelstellen"}
    _entry(conn, "zweit", href="https://wfs.example.org/wfs?SERVICE=WFS")
    conn.execute("UPDATE public.earthx_display_import SET checked_at = now() - interval '25 days', confirmed_at = NULL")
    run = _run(conn, tmp_path, services)
    assert run.imports["confirmed"] == 0
    assert conn.execute("SELECT reason FROM public.earthx_display_check WHERE dataset_id = 'alles'").fetchone() == (
        "type_ambiguous",)
