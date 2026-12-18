"""T-C: a run of the check step with the probes and tile requests of A3 (adr/0039 §4, §8; A3 plan §2, §4).

Nothing is hooked in by hand: the run takes ``PROBES`` and ``TILE_REQUESTS`` as A3 left them. The gateway is a fake that
answers ``GetCapabilities`` with the synthetic capabilities of ``tests/fixtures/display`` and ``GetMap`` with a map where
the entry lies. Rows under ``example.org`` on the rolled-back connection of the tests; licence classes made up.
"""

from __future__ import annotations

import json
import math
import warnings
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from types import MappingProxyType

import numpy as np
import psycopg
from rasterio.io import MemoryFile

from earthx.catalog.display import DisplayRules
from earthx.catalog.display_approvals import read_display_approvals
from earthx.catalog.display_checks import apply_display_approvals, guard_checks, servable_blocks
from earthx.catalog.display_profiles import read_display_profiles
from earthx.catalog.display_tiles import split_query, unquote_value
from earthx.catalog.licences import LicenceTerm
from earthx.catalog.registry import LicenseInfo, LicenseTier
from earthx.discovery.cycle import display_file, display_findings
from earthx.discovery.display_run import run_display, run_numbers, summary_text
from earthx.discovery.steering import Steering
from earthx.gateway import GatewayResponse, HostResting, RobotsDisallowed, UpstreamError
from tests.integration.listed_rows import insert_row

RULES = DisplayRules(paid_offer=False)
DAY = date(2026, 12, 1)
BOX = (11.2, 48.2, 11.6, 48.4)
HALF = 20037508.342789244
FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "display"
WMS = (FIXTURES / "wms-1.3.0.xml").read_text(encoding="utf-8")
PROFILES = read_display_profiles()


def _term(ref: str, licence_class: str) -> LicenceTerm:
    licence = LicenseInfo(
        spdx_id=None, name=f"Licence {ref}", url=f"https://licence.example.org/{ref}", commercial_use=True,
        distribution=True, derivatives=True, share_alike=False, attribution_required=True, tier=LicenseTier.CATALOG,
        attribution_modified=None, attribution_unmodified=None, terms=None,
    )
    return LicenceTerm(ref, licence_class, (f"statement {ref}",), licence, date(2026, 11, 1))


TERMS = MappingProxyType({f"lic-{c.lower()}": _term(f"lic-{c.lower()}", c) for c in ("K1", "K2", "K3")})


def _png(cover: bool, seed: int) -> bytes:
    bands = np.zeros((4, 256, 256), dtype=np.uint8)
    if cover:
        bands[:, :, 60:] = np.array([235, 225, 190, 255], dtype=np.uint8)[:, None, None]
        bands[2, 90 + seed % 40:130 + seed % 40] = 170
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        with MemoryFile() as memory:
            with memory.open(driver="PNG", width=256, height=256, count=4, dtype="uint8") as image:
                image.write(bands)
            return memory.read()


def _degrees(x: float, y: float) -> tuple[float, float]:
    return x / HALF * 180.0, math.degrees(math.atan(math.sinh(y / HALF * math.pi)))


class _Services:
    """A WMS per host: ``water`` with EPSG:3857, ``plain`` only EPSG:25832, ``google`` only EPSG:900913, ``wide`` with an
    extent far beyond the entry's."""

    def __init__(self) -> None:
        self.asked: list[tuple[str, str]] = []
        #: The fingerprint of each host's robots.txt (A3b F17), and the hosts whose robots.txt alone was read.
        self.robots: dict[str, str] = {}
        self.robots_read: list[str] = []

    def answer(self, url: str) -> GatewayResponse:
        host = url.split("/")[2]
        query = {key.upper(): unquote_value(value) for key, value in split_query(url)[1]}
        self.asked.append((host, query.get("REQUEST", "")))
        if host.startswith("resting"):
            raise HostResting("the host was paused after repeated failures", host=host)
        if host.startswith("misdirected"):
            raise UpstreamError(421)
        if host.startswith("shut"):
            raise RobotsDisallowed(host=host)
        if query.get("REQUEST") == "GetCapabilities":
            text = WMS.replace("maps.example.org", host)
            if host.startswith("plain"):
                text = text.replace("<CRS>EPSG:3857</CRS>", "")
            if host.startswith("google"):
                text = text.replace("<CRS>EPSG:3857</CRS>", "<CRS>EPSG:900913</CRS>").replace(
                    "<Name>water</Name>", '<Name>water</Name><Dimension name="time" units="ISO8601"/>', 1)
            if host.startswith("wide"):
                text = text.replace("<westBoundLongitude>11.2", "<westBoundLongitude>5.0").replace(
                    "<eastBoundLongitude>11.6", "<eastBoundLongitude>16.0")
            return GatewayResponse(200, {"content-type": "text/xml"}, text.encode("utf-8"))
        if host.startswith("closed") and query.get("REQUEST") == "GetMap":
            raise RobotsDisallowed(host=host)
        if "/legend/" in url:
            return GatewayResponse(200, {"content-type": "image/png"}, _png(True, 0))
        assert query["REQUEST"] == "GetMap" and query["LAYERS"] == "water" and "TIME" not in query
        assert query["CRS"] == ("EPSG:900913" if host.startswith("google") else "EPSG:3857")
        west, south, east, north = (float(v) for v in query["BBOX"].split(","))
        (lon0, lat0), (lon1, lat1) = _degrees(west, south), _degrees(east, north)
        inside = lon0 < BOX[2] + 1 and lon1 > BOX[0] - 1 and lat0 < BOX[3] + 1 and lat1 > BOX[1] - 1
        return GatewayResponse(200, {"content-type": "image/png"}, _png(inside, int(west) % 97))


def _open(services: _Services) -> Callable:
    @asynccontextmanager
    async def open_gateway(policy) -> AsyncIterator:
        class _Gateway:
            async def get(self, url: str, **_: object) -> GatewayResponse:
                assert url.split("/")[2] in policy.allowed_hosts
                return services.answer(url)

            def crawl_delay(self, host: str) -> float | None:
                return 5.0 if host.startswith("slow") else 1.0 if host.startswith("calm") else None

            def robots_fingerprint(self, host: str) -> str | None:
                return services.robots.get(host)

            async def read_robots(self, host: str) -> str | None:
                assert host in policy.allowed_hosts
                services.robots_read.append(host)
                return services.robots.get(host)

        yield _Gateway()

    return open_gateway


def _entry(conn: psycopg.Connection, dataset_id: str, host: str, licence: str) -> None:
    insert_row(conn, dataset_id)
    resources = [{"format": "WMS", "href": f"https://{host}/ows?map=/srv/water.map&service=WMS"}]
    conn.execute(
        "UPDATE public.earthx_listed_entry SET license_ref = %s,"
        " content = content || jsonb_build_object('earthx:distributions', %s::jsonb) WHERE dataset_id = %s",
        (licence, json.dumps(resources), dataset_id),
    )


def _run(conn: psycopg.Connection, tmp_path: Path, services: _Services, *, day: date = DAY, **options: object):
    return run_display(conn, rules=RULES, profiles=PROFILES, terms=TERMS, blocked=(), steering=Steering(), hosts={},
                       approvals=tmp_path, day=day, dry_run=False, open_gateway=_open(services), **options)


def test_a_wms_with_3857_is_probed_checked_and_shown_by_the_rules(conn: psycopg.Connection, tmp_path: Path) -> None:
    _entry(conn, "entry-water", "maps.example.org", "lic-k1")
    _entry(conn, "entry-plain", "plain.example.org", "lic-k2")
    _entry(conn, "entry-google", "google.example.org", "lic-k1+lic-k2")
    _entry(conn, "entry-shared", "plain2.example.org", "lic-k3")
    _entry(conn, "entry-wide", "wide.example.org", "lic-k1")
    services = _Services()
    first = _run(conn, tmp_path, services)
    assert first.probed == {
        ("map-wms", "K1", "block"): 1,
        ("map-wms", "K2", "no_3857"): 1,
        ("map-wms", "K1+K2", "3857_alias"): 1,
        ("map-wms", "K3", "no_3857"): 1,
        ("map-wms", "K1", "extent_mismatch"): 1,
    }
    assert first.trial and first.decision == "pending" and first.checked == {("map-wms", "passed", "ok"): 2}
    assert first.note_details == {("map-wms", "no_3857", "EPSG:25832"): 2, ("map-wms", "no_3857", "EPSG:4326"): 2}
    assert first.deep == {("map-wms", "passed", "ok"): 2}
    # The time axis of the one service that has one is counted, and the tiles are still asked for without TIME.
    assert first.time_axes == {("map-wms", "K1+K2"): 1}
    numbers = run_numbers(first)
    assert numbers["time_axes"] == [["map-wms", "K1+K2", 1]]
    assert ["map-wms", "K2", "no_3857", 1] in numbers["probed"]
    assert ["map-wms", "passed", "ok", 2] in numbers["deep"]
    assert numbers["deep_missed"] == [] and numbers["deep_narrowed"] == {}
    page = display_file(numbers)
    assert "- map-wms K1+K2: 1" in page and "- map-wms no_3857 EPSG:25832: 2" in page and "## Stichprobe tiefer je Profil, Ergebnis und Grund" in page
    text = summary_text(first)
    assert "map-wms K1+K2 3857_alias: 1" in text
    asked_maps = {host for host, request in services.asked if request == "GetMap"}
    assert asked_maps == {"maps.example.org", "google.example.org"}

    second = _run(conn, tmp_path, services, day=DAY + timedelta(days=1))
    assert second.decision == "approved"
    apply_display_approvals(conn, read_display_approvals(tmp_path))
    served = servable_blocks(conn, TERMS, RULES, ())
    assert {i for i, _ in served} == {"entry-water", "entry-google"} and served[("entry-water", "map")].layer == "water"
    assert "CRS=EPSG:900913" in served[("entry-google", "map")].endpoint
    row = conn.execute("SELECT kind, attribution, legend FROM public.earthx_listed_display"
                       " WHERE dataset_id = 'entry-water'").fetchone()
    assert row == ("map_wms", "Synthetic Survey Office", "https://maps.example.org/legend/water.png")


def test_the_report_counts_services_without_3857_per_class_and_names_a11(
    conn: psycopg.Connection, tmp_path: Path
) -> None:
    _entry(conn, "entry-water", "maps.example.org", "lic-k1")
    _entry(conn, "entry-plain", "plain.example.org", "lic-k2")
    _entry(conn, "entry-google", "google.example.org", "lic-k2")
    numbers = run_numbers(_run(conn, tmp_path, _Services()))
    page = display_file(numbers)
    assert "## Ohne EPSG:3857 je Profil und Lizenzklasse" in page and "- map-wms K2 no_3857: 1" in page
    assert "`3857_alias`" in page and "- map-wms K2: 1" in page
    assert "K1/K2 zusammen: 1 von 3" in page
    assert [f.key for f in display_findings(numbers) if f.key.startswith("A11")] == ["A11 UMPROJEKTION"]
    one_in_twenty = {**numbers, "probed": [["map-wms", "K1", "block", 19], ["map-wms", "K2", "no_3857", 1]]}
    assert not [f for f in display_findings(one_in_twenty) if f.key.startswith("A11")]
    many = {**numbers, "probed": [["map-wms", "K1", "block", 10_000], ["map-wmts", "K2", "no_3857", 501]]}
    aliases = {**numbers, "probed": [["map-wms", "K1", "block", 10], ["map-wms", "K1", "3857_alias", 900]]}
    assert not [f for f in display_findings(aliases) if f.key.startswith("A11")]
    assert [f.key for f in display_findings(many) if f.key.startswith("A11")] == ["A11 UMPROJEKTION"]
    only_k3 = {**numbers, "probed": [["map-wms", "K3", "no_3857", 900]]}
    assert not [f for f in display_findings(only_k3) if f.key.startswith("A11")]


def test_a_small_run_probes_at_most_its_number_per_profile(conn: psycopg.Connection, tmp_path: Path) -> None:
    for n in range(3):
        _entry(conn, f"entry-{n}", f"maps{n}.example.org", "lic-k1")
    run = _run(conn, tmp_path, _Services(), max_per_profile=2)
    assert run.queue["due"] == {"map-wms": 2} and run.queue["later"] == {"map-wms": 1}
    assert sum(run.probed.values()) == 2


def test_a_block_whose_tiles_robots_txt_forbids_is_never_stacked(conn: psycopg.Connection, tmp_path: Path) -> None:
    _entry(conn, "entry-closed", "closed.example.org", "lic-k1")
    services = _Services()
    for day in (DAY, DAY + timedelta(days=1), DAY + timedelta(days=2)):
        run = _run(conn, tmp_path, services, day=day)
        assert run.checked == {("map-wms", "unchecked", "robots"): 1} and run.decision is None
    apply_display_approvals(conn, read_display_approvals(tmp_path))
    assert servable_blocks(conn, TERMS, RULES, ()) == {}
    state = conn.execute("SELECT state FROM public.earthx_listed_display WHERE dataset_id = 'entry-closed'").fetchone()
    assert state == ("display_review",)


def test_a_host_asking_for_a_long_crawl_delay_gets_no_map_image(conn: psycopg.Connection, tmp_path: Path) -> None:
    _entry(conn, "entry-slow", "slow.example.org", "lic-k1")
    _entry(conn, "entry-calm", "calm.example.org", "lic-k1")
    run = _run(conn, tmp_path, _Services())
    assert run.probed == {("map-wms", "K1", "crawl_delay"): 1, ("map-wms", "K1", "block"): 1}
    assert run.checked == {("map-wms", "passed", "ok"): 1}


def test_a_resting_host_is_asked_again_next_run_without_an_attempt(conn: psycopg.Connection, tmp_path: Path) -> None:
    _entry(conn, "entry-resting", "resting.example.org", "lic-k1")
    for day in (DAY, DAY + timedelta(days=1), DAY + timedelta(days=2), DAY + timedelta(days=3)):
        run = _run(conn, tmp_path, _Services(), day=day)
        assert run.probed == {("map-wms", "K1", "host_resting"): 1}
    row = conn.execute("SELECT outcome, reason, attempts FROM public.earthx_display_check").fetchone()
    assert row == ("unchecked", "host_resting", 1)


def test_a_misdirected_host_is_asked_again_and_costs_no_attempt(conn: psycopg.Connection, tmp_path: Path) -> None:
    _entry(conn, "entry-misdirected", "misdirected.example.org", "lic-k1")
    for day in (DAY, DAY + timedelta(days=1)):
        assert _run(conn, tmp_path, _Services(), day=day).probed == {("map-wms", "K1", "misdirected"): 1}
    row = conn.execute("SELECT outcome, reason, attempts FROM public.earthx_display_check").fetchone()
    assert row == ("unchecked", "misdirected", 1)


def _results(conn: psycopg.Connection, rows: list[tuple[str, str, str, str]], prefix: str = "g",
             version: str | None = "v1") -> datetime:
    """Results of this run as (host, profile, outcome, reason), each for an entry of its own: checks of a block, or
    with ``version`` ``None`` probes."""
    since = datetime(2026, 12, 1, 6, tzinfo=UTC)
    for n, (host, profile, outcome, reason) in enumerate(rows):
        insert_row(conn, f"entry-{prefix}{n}")
        conn.execute(
            "INSERT INTO public.earthx_display_check (dataset_id, art, profile, host, version, outcome, reason,"
            " checked_at) VALUES (%s, 'map', %s, %s, %s, %s, %s, %s)",
            (f"entry-{prefix}{n}", profile, host, version, outcome, reason, since + timedelta(minutes=1)),
        )
    return since


def _guarded(conn: psycopg.Connection, since: datetime, rules: DisplayRules = RULES) -> set[tuple[str, str]]:
    return {(g.kind, g.key) for g in guard_checks(conn, since, rules) if g.guarded}


def test_a_refusal_of_robots_txt_never_counts_for_the_guard(conn: psycopg.Connection) -> None:
    rows = [("maps.example.org", "map-wms", "passed", "ok")] * 14 + [("maps.example.org", "map-wms", "unchecked", "robots")] * 10
    assert _guarded(conn, _results(conn, rows)) == set()


def test_results_without_an_answer_count_only_from_their_least_number(conn: psycopg.Connection) -> None:
    few = [("a.example.org", "map-wms", "passed", "ok")] * 16 + [("a.example.org", "map-wms", "unchecked", "unreachable")] * 4
    many = [("b.example.org", "map-wms", "passed", "ok")] * 15 + [("b.example.org", "map-wms", "unchecked", "http_503")] * 5
    assert _guarded(conn, _results(conn, few + many)) == {("host", "b.example.org")}


def test_probes_without_an_answer_guard_nothing(conn: psycopg.Connection) -> None:
    # A3b F16 (Otto, 01.12.2026): like mdi.niedersachsen.de on 30.11., a host whose capabilities rested; no block held.
    resting = [("mdi.example.org", "map-wms", "unchecked", "host_resting")] * 69
    since = _results(conn, resting, "p", version=None)
    assert _guarded(conn, since) == set()
    _results(conn, [("mdi.example.org", "map-wms", "unchecked", "http_503")] * 20, "c")
    assert _guarded(conn, since) == {("host", "mdi.example.org")}  # checks of blocks still count


def test_blocks_that_met_a_busy_address_guard_nothing(conn: psycopg.Connection) -> None:
    # Takt je Adresse §3.6: the wait for an address says nothing about the host; it never counts for the guard.
    busy = [("busy.example.org", "map-wms", "unchecked", "address_busy")] * 69
    assert _guarded(conn, _results(conn, busy, "b")) == set()
    assert _guarded(conn, _results(conn, busy, "q", version=None)) == set()


def test_otto_s_trial_run_guards_nothing(conn: psycopg.Connection) -> None:
    rows = ([("h1.example.org", "map-wms", "passed", "ok")] * 16 + [("h2.example.org", "map-wms", "failed", "empty")]
            + [("h3.example.org", "map-wms", "unchecked", "robots")] * 5 + [("h4.example.org", "map-wms", "unchecked",
                                                                              "unreachable")])
    assert _guarded(conn, _results(conn, rows)) == set()


def test_a_whole_profile_is_guarded_only_on_broad_failure(conn: psycopg.Connection) -> None:
    hosts = [f"h{n}.example.org" for n in range(20)]
    narrow = [(h, "map-wms", "failed", "empty") for h in hosts[:2] for _ in range(19)] + \
             [(h, "map-wms", "passed", "ok") for h in hosts[2:] for _ in range(10)]
    since = _results(conn, narrow)
    assert ("profile", "map-wms") not in _guarded(conn, since)  # 38 of 218 failed
    broad = [(h, "map-wmts", "failed", "empty") for h in hosts for _ in range(6)] + \
            [(h, "map-wmts", "passed", "ok") for h in hosts for _ in range(5)]
    conn.execute("DELETE FROM public.earthx_display_check")
    assert ("profile", "map-wmts") in _guarded(conn, _results(conn, broad, "b"))  # 120 of 220 failed
    conn.execute("DELETE FROM public.earthx_display_check")
    # A large host failing alone: guarded as a host, never the whole profile (F14).
    one = [("big.example.org", "map-wms", "failed", "empty")] * 150 + [(h, "map-wms", "passed", "ok") for h in hosts
                                                                        for _ in range(5)]
    assert _guarded(conn, _results(conn, one, "o")) == {("host", "big.example.org")}
    nine = [(h, "map-wms", "failed", "empty") for h in hosts[:9] for _ in range(20)] + \
           [(h, "map-wms", "passed", "ok") for h in hosts[9:] for _ in range(5)]
    conn.execute("DELETE FROM public.earthx_display_check")
    assert ("profile", "map-wms") not in _guarded(conn, _results(conn, nine, "n"))  # 180 of 235 failed, 9 hosts


def test_a_refusing_robots_txt_is_remembered_and_its_host_not_asked_while_it_stays(
    conn: psycopg.Connection, tmp_path: Path
) -> None:
    # A3b F17 (Otto, 01.12.2026): 702 blocks of one host were refused by its robots.txt in every run.
    _entry(conn, "entry-closed", "closed.example.org", "lic-k1")
    _entry(conn, "entry-shut", "shut.example.org", "lic-k1")
    services = _Services()
    services.robots = {"closed.example.org": "a" * 64, "shut.example.org": "b" * 64}
    first = _run(conn, tmp_path, services)
    assert first.probed[("map-wms", "K1", "robots")] == 1 and first.checked == {("map-wms", "unchecked", "robots"): 1}
    assert dict(conn.execute("SELECT host, fingerprint FROM public.earthx_display_robots").fetchall()) == services.robots

    before = conn.execute("SELECT checked_at FROM public.earthx_display_check ORDER BY dataset_id").fetchall()
    services.asked.clear()
    second = _run(conn, tmp_path, services, day=DAY + timedelta(days=1))
    assert sorted(services.robots_read) == ["closed.example.org", "shut.example.org"] and services.asked == []
    assert second.robots_read == {"same": 2} and second.robots_held == {"closed.example.org": 1}
    assert ["robots_known", "map-wms", 1] in second.queue["stops"] and second.due == 0
    numbers = run_numbers(second)
    assert numbers["robots_held"] == {"closed.example.org": 1} and numbers["robots_read"] == {"same": 2}
    assert "Blöcke nicht gefragt (robots.txt unverändert): {'closed.example.org': 1}" in summary_text(second)
    # Nothing was checked again: the refused results stay as they were, without an attempt.
    assert conn.execute("SELECT checked_at FROM public.earthx_display_check ORDER BY dataset_id").fetchall() == before

    # A changed robots.txt: both are asked again; the one that now allows its tiles is forgotten.
    services.robots = {"closed.example.org": "c" * 64, "shut.example.org": "d" * 64}
    services.asked.clear()
    third = _run(conn, tmp_path, services, day=DAY + timedelta(days=2))
    assert third.robots_read == {"changed": 2} and not third.robots_held
    assert {host for host, _ in services.asked} == {"closed.example.org", "shut.example.org"}
    assert dict(conn.execute("SELECT host, fingerprint FROM public.earthx_display_robots").fetchall()) == services.robots


def test_a_host_whose_robots_txt_no_longer_refuses_is_forgotten(conn: psycopg.Connection, tmp_path: Path) -> None:
    _entry(conn, "entry-water", "maps.example.org", "lic-k1")
    conn.execute("INSERT INTO public.earthx_display_robots VALUES ('maps.example.org', %s, now())", ("e" * 64,))
    services = _Services()
    services.robots = {"maps.example.org": "f" * 64}
    run = _run(conn, tmp_path, services)
    assert run.robots_read == {"changed": 1} and run.checked == {("map-wms", "passed", "ok"): 1}
    assert conn.execute("SELECT count(*) FROM public.earthx_display_robots").fetchone() == (0,)


def test_an_unreadable_robots_txt_keeps_the_memory_and_asks_as_before(conn: psycopg.Connection, tmp_path: Path) -> None:
    _entry(conn, "entry-closed", "closed.example.org", "lic-k1")
    conn.execute("INSERT INTO public.earthx_display_robots VALUES ('closed.example.org', %s, now())", ("a" * 64,))
    run = _run(conn, tmp_path, _Services())  # read_robots answers None
    assert run.robots_read == {"unreadable": 1} and not run.robots_held
    assert conn.execute("SELECT host FROM public.earthx_display_robots").fetchall() == [("closed.example.org",)]
