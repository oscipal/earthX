"""The display queue of a harvest run over published listed entries (adr/0039 §8.3, §8.5; A2 plan §4).

Rows are made here; the licence classes come from a made-up catalogue, so that no grade of Otto's changes what these
tests expect. The probes are named per test: before A3 none is hooked in.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from types import MappingProxyType

import pytest

from earthx.catalog.display import DisplayRules
from earthx.catalog.display_profiles import read_display_profiles
from earthx.catalog.licences import LicenceTerm
from earthx.catalog.listed import BlockReason, BlockRule, BlockScope
from earthx.catalog.registry import LicenseInfo, LicenseTier
from earthx.discovery.display_queue import ArtState, ListedRow, build_display_queue, host_cap, queue_hosts
from earthx.discovery.steering import Hold, Steering

NOW = datetime(2026, 11, 29, 12, tzinfo=UTC)
RULES = DisplayRules(paid_offer=False)
PROFILES = read_display_profiles()
ALL_PROBES = frozenset(PROFILES)
WMS = {"format": "WMS", "href": "https://maps.example.org/wms?service=WMS"}
SHP = {"format": "SHP", "href": "https://files.example.org/roads.zip"}
TIF = {"format": "GeoTIFF", "href": "https://files.example.org/dem.tif"}
WFS = {"format": "WFS", "href": "https://maps.example.org/wfs"}


def _term(ref: str, licence_class: str) -> LicenceTerm:
    licence = LicenseInfo(
        spdx_id=None, name=f"Licence {ref}", url=f"https://licence.example.org/{ref}", commercial_use=True,
        distribution=True, derivatives=True, share_alike=False, attribution_required=True, tier=LicenseTier.CATALOG,
        attribution_modified=None, attribution_unmodified=None, terms=None,
    )
    return LicenceTerm(ref, licence_class, (f"statement {ref}",), licence, date(2026, 11, 1))


TERMS = MappingProxyType({f"lic-{c.lower()}": _term(f"lic-{c.lower()}", c) for c in ("K1", "K2", "K4", "K5", "K6")})


def _row(dataset_id: str, *resources: dict, **values: object) -> ListedRow:
    fields = {"source_id": "src", "source_key": dataset_id.split(".")[-1], "category": "elevation", "publisher": "Example Office", "license_ref": "lic-k1",
              "account": "none", "approved_on": date(2026, 11, 20), **values}
    return ListedRow(dataset_id, resources=tuple(resources), **fields)


NO_STEERING = Steering()


def _queue(rows, *, probes=ALL_PROBES, rules=RULES, blocked=(), steering=NO_STEERING):
    return build_display_queue(rows, profiles=PROFILES, terms=TERMS, rules=rules, blocked=blocked,
                               steering=steering, probes=probes, now=NOW)


def _stops(queue) -> dict[str, str]:
    return {c.row.dataset_id: c.stop for c in queue.stopped}


def test_an_entry_with_a_recognised_form_and_an_open_licence_is_due() -> None:
    queue = _queue([_row("src.a", WMS), _row("src.csv", {"format": "CSV", "href": "https://x.example.org/t.csv"})])
    assert [(c.row.dataset_id, c.profile.name, c.licence_class) for c in queue.due] == [("src.a", "map-wms", "K1")]
    assert queue.due[0].resource == WMS and not queue.stopped


def test_before_a3_every_form_only_counts() -> None:
    queue = _queue([_row("src.a", WMS), _row("src.b", TIF)], probes=frozenset())
    assert _stops(queue) == {"src.a": "display_probe", "src.b": "display_probe"}
    assert queue.numbers()["recognised"] == [["map-wms", "K1", 1], ["raster-file", "K1", 1]]


@pytest.mark.parametrize(
    ("values", "stop"),
    [
        ({"license_ref": None}, "display_licence"),
        ({"license_ref": "lic-unknown"}, "display_licence"),
        ({"license_ref": "lic-k6"}, "display_licence"),
        ({"license_ref": "lic-k1+lic-k6"}, "display_licence"),
        ({"account": "free_account"}, "account"),
    ],
)
def test_licence_and_account_stop_an_entry(values: dict, stop: str) -> None:
    assert _stops(_queue([_row("src.a", WMS, **values)])) == {"src.a": stop}


def test_k4_stops_only_while_there_is_a_paid_offer() -> None:
    row = _row("src.a", WMS, license_ref="lic-k4")
    assert _queue([row]).due
    assert _stops(_queue([row], rules=DisplayRules(paid_offer=True))) == {"src.a": "display_licence"}


def test_k5_shows_only_a_map_image() -> None:
    assert _stops(_queue([_row("src.a", SHP, license_ref="lic-k5")])) == {"src.a": "display_form"}
    queue = _queue([_row("src.b", SHP, WMS, license_ref="lic-k5")])
    assert [c.profile.name for c in queue.due] == ["map-wms"]


@pytest.mark.parametrize(
    ("resource", "stop"),
    [
        ({"format": "WMS", "href": "http://maps.example.org/wms"}, "http_only"),
        ({"format": "WMS"}, "http_only"),
        ({"format": "ECW", "href": "https://files.example.org/ortho.ecw"}, "proprietary"),
    ],
)
def test_a_resource_the_map_cannot_reach_stops(resource: dict, stop: str) -> None:
    assert _stops(_queue([_row("src.a", resource)])) == {"src.a": stop}
    # Another resource of the entry may still go.
    assert [c.resource for c in _queue([_row("src.b", resource, TIF)]).due] == [TIF]


def test_a_blocked_host_of_the_resource_stops_it() -> None:
    blocked = (BlockRule(BlockScope.HOST, BlockReason.OTHER, date(2026, 11, 1), host="maps.example.org"),)
    assert _stops(_queue([_row("src.a", WMS)], blocked=blocked)) == {"src.a": "blocked_host"}


@pytest.mark.parametrize(
    "line",
    [
        BlockRule(BlockScope.ENTRY, BlockReason.PROVIDER_REQUEST, date(2026, 11, 1), source_id="src", source_key="a"),
        BlockRule(BlockScope.PUBLISHER, BlockReason.LEGAL, date(2026, 11, 1), source_id="src",
                  publisher="Example Office"),
        BlockRule(BlockScope.SOURCE, BlockReason.QUALITY, date(2026, 11, 1), source_id="src"),
    ],
)
def test_every_scope_of_the_blocklist_stops_an_entry_before_the_next_catalog_load(line: BlockRule) -> None:
    queue = _queue([_row("src.a", WMS), _row("other.b", WMS, source_id="other", publisher="Other Office")],
                   blocked=(line,))
    assert _stops(queue) == {"src.a": "blocked"} and [c.row.dataset_id for c in queue.due] == ["other.b"]


@pytest.mark.parametrize(
    "href",
    [
        "https://user:secret@maps.example.org/wms",
        "https://maps.example.org/wms?service=WMS&apikey=abc",
        "https://maps.example.org/wms?TOKEN=abc#x",
    ],
)
def test_an_address_with_a_login_or_key_stops(href: str) -> None:
    assert _stops(_queue([_row("src.a", {"format": "WMS", "href": href})])) == {"src.a": "credentials"}
    assert _queue([_row("src.b", {"format": "WMS", "href": "https://maps.example.org/wms?monkey=1"})]).due


def test_pin_brings_back_an_entry_after_its_attempts() -> None:
    row = _row("src.a", WMS, outcome="failed", attempts=3, checked_at=NOW - timedelta(days=40))
    assert _stops(_queue([row])) == {"src.a": "attempts"}
    assert _queue([row], steering=Steering(pin=("src.a",))).due


def test_otto_holds_or_lists_an_entry_and_pins_one_first() -> None:
    steering = Steering(
        pin=("src.z",), hold=(Hold("src.a", "asked by the publisher", date(2026, 11, 1)),), way={"src.b": "listed"}
    )
    queue = _queue([_row("src.a", WMS), _row("src.b", WMS), _row("src.c", WMS), _row("src.z", WFS)],
                   steering=steering)
    assert _stops(queue) == {"src.a": "hold", "src.b": "way_listed"}
    assert [c.row.dataset_id for c in queue.due] == ["src.z", "src.c"]


@pytest.mark.parametrize(
    ("outcome", "attempts", "days_ago", "stop"),
    [
        ("noted", 1, 2, "waiting"),
        ("failed", 2, 6, "waiting"),
        ("failed", 1, 8, None),
        ("noted", 3, 8, "attempts"),
        ("failed", 3, 400, "attempts"),
        ("unchecked", 1, 0, None),
    ],
)
def test_a_note_or_failure_waits_its_days(outcome: str, attempts: int, days_ago: int, stop: str | None) -> None:
    row = _row("src.a", WMS, outcome=outcome, attempts=attempts, checked_at=NOW - timedelta(days=days_ago))
    queue = _queue([row])
    assert _stops(queue).get("src.a") == stop and bool(queue.due) == (stop is None)


def test_an_entry_with_a_block_is_left_to_the_rotation() -> None:
    queue = _queue([_row("src.a", WMS, has_block=True)])
    assert (queue.due, queue.stopped, queue.with_block) == ([], [], 1)


def test_the_order_is_cost_then_categories_in_turn_then_age() -> None:
    rows = [
        _row("src.old-raster", TIF, approved_on=date(2026, 1, 1)),
        _row("src.vector", SHP),
        _row("src.wfs", WFS, approved_on=date(2026, 1, 1)),
        _row("src.map-b", WMS, category="land_cover", approved_on=date(2026, 11, 2)),
        _row("src.map-a", WMS, approved_on=date(2026, 11, 1)),
        _row("src.map-c", WMS, approved_on=date(2026, 11, 3)),
    ]
    assert [c.row.dataset_id for c in _queue(rows).due] == [
        "src.map-a", "src.map-b", "src.map-c", "src.vector", "src.old-raster", "src.wfs"
    ]


def test_a_profile_takes_at_most_its_amount_per_run() -> None:
    small = {**PROFILES, "raster-file": replace(PROFILES["raster-file"], per_run=2)}
    rows = [_row(f"src.r{i}", TIF) for i in range(4)]
    queue = build_display_queue(rows, profiles=small, terms=TERMS, rules=RULES, blocked=(), steering=Steering(),
                                probes=ALL_PROBES, now=NOW)
    assert [c.row.dataset_id for c in queue.due] == ["src.r0", "src.r1"]
    assert queue.numbers()["later"] == {"raster-file": 2}


@pytest.mark.parametrize(
    ("rules", "interval", "cap"),
    [
        (RULES, None, 450),  # 60 min at 1 s and 8 requests (the query of A13 is the eighth); max_per_host 500
        (RULES, 2.0, 225),
        (RULES, 0.2, 450),  # a probe never goes faster than 1 s
        (replace(RULES, budget_minutes=10), None, 75),
        (replace(RULES, budget_minutes=1, max_per_host=500), 30.0, 1),
    ],
)
def test_a_host_takes_what_its_spacing_fits_into_the_budget(rules: DisplayRules, interval, cap: int) -> None:
    assert host_cap(rules, interval) == cap


def test_a_step_with_fewer_requests_per_entry_takes_more_entries_up_to_the_most_per_host() -> None:
    assert host_cap(RULES, None, requests=5) == 500  # 720 would fit, max_per_host 500
    assert host_cap(replace(RULES, budget_minutes=10), None, requests=5) == 120


def test_a_host_takes_at_most_its_amount_per_run_and_the_rest_waits_without_a_note() -> None:
    rules = replace(RULES, max_per_host=2)
    other = {"format": "WMS", "href": "https://tiles.example.org/wms?service=WMS"}
    rows = [_row(f"src.m{i}", WMS) for i in range(4)] + [_row("src.t0", other)]
    queue = _queue(rows, rules=rules)
    assert [c.row.dataset_id for c in queue.due] == ["src.m0", "src.m1", "src.t0"]
    assert [c.row.dataset_id for c in queue.later] == ["src.m2", "src.m3"] and not queue.stopped
    slow = build_display_queue(rows, profiles=PROFILES, terms=TERMS, rules=replace(RULES, budget_minutes=1),
                               blocked=(), steering=NO_STEERING, probes=ALL_PROBES, now=NOW,
                               host_intervals={"maps.example.org": 20.0})
    assert [c.row.dataset_id for c in slow.due] == ["src.m0", "src.t0"]


# --- A robots.txt that refused us, remembered by its fingerprint (A3b F17) --------------------------------------------


def test_an_entry_refused_by_an_unchanged_robots_txt_is_not_asked_again() -> None:
    refused = {"outcome": "noted", "reason": "robots", "attempts": 1, "checked_at": NOW - timedelta(days=1)}
    rows = [_row("src.r1", WMS, **refused), _row("src.n1", WMS, outcome="noted", reason="no_3857", attempts=1,
                                                checked_at=NOW - timedelta(days=1))]
    queue = build_display_queue(rows, profiles=PROFILES, terms=TERMS, rules=RULES, blocked=(), steering=NO_STEERING,
                                probes=ALL_PROBES, now=NOW, robots_known={"maps.example.org"})
    assert _stops(queue) == {"src.r1": "robots_known", "src.n1": "waiting"}


def test_a_refusal_waits_for_its_robots_txt_not_for_days_or_attempts() -> None:
    # Not remembered as unchanged (new, changed or unreadable robots.txt): asked now, whatever its age and attempts.
    row = _row("src.r1", WMS, outcome="noted", reason="robots", attempts=RULES.max_attempts,
               checked_at=NOW - timedelta(hours=1))
    assert [c.row.dataset_id for c in _queue([row]).due] == ["src.r1"]
    pinned = build_display_queue([row], profiles=PROFILES, terms=TERMS, rules=RULES, blocked=(),
                                 steering=Steering(pin=("src.r1",)), probes=ALL_PROBES, now=NOW,
                                 robots_known={"maps.example.org"})
    assert [c.row.dataset_id for c in pinned.due] == ["src.r1"]


def test_an_entry_of_several_raster_files_stops_as_many_files() -> None:
    """A14 F5 (Otto, 03.12.2026): only an entry of one raster file is probed; a mosaic is A14f."""
    second = {**TIF, "href": "https://files.example.org/dem_2.tif"}
    queue = _queue([_row("src.many", TIF, second), _row("src.twice", TIF, dict(TIF)), _row("src.one", TIF)])
    assert _stops(queue) == {"src.many": "many_files"}
    assert sorted(c.row.dataset_id for c in queue.due) == ["src.one", "src.twice"]
    assert queue.numbers()["stops"] == [["many_files", "raster-file", 1]]


def test_a_second_resource_of_another_form_or_over_http_is_no_second_raster_file() -> None:
    plain = {**TIF, "href": "http://files.example.org/dem_2.tif"}
    queue = _queue([_row("src.mixed", TIF, SHP), _row("src.http", TIF, plain)])
    assert not queue.stopped
    assert {c.row.dataset_id: c.profile.name for c in queue.due} == {"src.mixed": "vector-file", "src.http": "raster-file"}


def test_a_cube_only_counts_until_its_probe_comes() -> None:
    from earthx.discovery.display_probe import PROBES

    queue = _queue([_row("src.nc", {"format": "NetCDF", "href": "https://files.example.org/sst.nc"})],
                   probes=frozenset(PROBES))
    assert _stops(queue) == {"src.nc": "display_probe"}
    assert queue.numbers()["recognised"] == [["raster-cube", "K1", 1]]


# --- One block per art (A23, migration 057) ---------------------------------------------------------------------------


def _arts(row: ListedRow, **states: ArtState) -> ListedRow:
    return replace(row, arts=states, has_block=any(state.has_block for state in states.values()))


def test_a_map_block_does_not_keep_the_vector_of_its_entry_out() -> None:
    row = _arts(_row("src.a", WMS, SHP), map=ArtState("passed", "ok", 1, NOW, has_block=True))
    queue = _queue([row])
    assert [(c.row.dataset_id, c.profile.name) for c in queue.due] == [("src.a", "vector-file")]
    assert queue.numbers()["with_block"] == 1 and not queue.stopped


def test_an_entry_with_a_block_of_every_art_it_has_is_not_in_the_queue() -> None:
    row = _arts(_row("src.a", WMS, SHP), map=ArtState(has_block=True), vector=ArtState(has_block=True))
    queue = _queue([row])
    assert not queue.due and not queue.later and not queue.stopped and queue.numbers()["with_block"] == 2


def test_a_run_takes_one_block_of_an_entry_the_cheapest_and_the_other_waits() -> None:
    queue = _queue([_arts(_row("src.a", SHP, WMS))])
    assert [c.profile.name for c in queue.due] == ["map-wms"]
    assert [c.profile.name for c in queue.later] == ["vector-file"]
    assert queue.numbers()["later"] == {"vector-file": 1}


def test_a_run_takes_the_art_checked_longest_ago_so_a_source_that_never_answers_does_not_starve_the_other() -> None:
    """The map image is the cheaper form, but its host was asked yesterday and did not answer (``unchecked``)."""
    silent = ArtState("unchecked", "host_resting", 0, NOW - timedelta(days=1))
    queue = _queue([_arts(_row("src.a", WMS, SHP), map=silent)])
    assert [c.profile.name for c in queue.due] == ["vector-file"]
    assert [c.profile.name for c in queue.later] == ["map-wms"]
    older = ArtState("unchecked", "host_resting", 0, NOW - timedelta(days=3))
    queue = _queue([_arts(_row("src.a", WMS, SHP), map=silent, vector=older)])
    assert [c.profile.name for c in queue.due] == ["vector-file"]


def test_the_note_of_one_art_waits_for_its_days_and_leaves_the_other_art_alone() -> None:
    note = ArtState("noted", "no_3857", 1, NOW - timedelta(days=1))
    queue = _queue([_arts(_row("src.a", WMS, SHP), map=note)])
    assert [c.profile.name for c in queue.due] == ["vector-file"]
    assert _stops(queue) == {"src.a": "waiting"} and queue.stopped[0].profile.name == "map-wms"


def test_the_attempts_of_one_art_never_count_for_the_other() -> None:
    spent = ArtState("failed", "http_404", RULES.max_attempts, NOW - timedelta(days=30))
    queue = _queue([_arts(_row("src.a", SHP, WMS), vector=spent)])
    assert [c.profile.name for c in queue.due] == ["map-wms"]
    assert _stops(queue) == {"src.a": "attempts"}


def test_a_pin_brings_back_one_art_without_the_others_note() -> None:
    spent = ArtState("failed", "http_404", RULES.max_attempts, NOW - timedelta(days=30))
    queue = _queue([_arts(_row("src.a", SHP, WMS), vector=spent)], steering=Steering(pin=("src.a",)))
    assert [c.profile.name for c in queue.due] == ["map-wms"] and not queue.stopped
    assert [c.profile.name for c in queue.later] == ["vector-file"]


def test_a_map_service_is_not_asked_while_it_is_off_but_its_vector_goes() -> None:
    quiet = {name: p for name, p in PROFILES.items() if name != "map-wms"}
    queue = build_display_queue([_arts(_row("src.a", WMS, SHP), map=ArtState(has_block=True))], profiles=quiet,
                                terms=TERMS, rules=RULES, blocked=(), steering=NO_STEERING, probes=frozenset(quiet),
                                now=NOW)
    assert [c.profile.name for c in queue.due] == ["vector-file"]


def test_the_hosts_to_plan_are_those_of_a_resource_without_a_block_of_its_art() -> None:
    row = _arts(_row("src.a", WMS, SHP), map=ArtState(has_block=True))
    assert queue_hosts([row], profiles=PROFILES) == {"files.example.org"}
    both = _arts(_row("src.b", WMS, SHP), map=ArtState(has_block=True), vector=ArtState(has_block=True))
    assert queue_hosts([both], profiles=PROFILES) == frozenset()
    assert queue_hosts([both]) == frozenset()  # without profiles an entry with any block is left out, as before
    assert queue_hosts([_row("src.c", WMS)]) == {"maps.example.org"}


def test_only_the_resource_of_a_feature_service_gets_the_keys_of_its_entry() -> None:
    from earthx.discovery.feature_capabilities import TypeKeys, type_keys

    keys = {"title": "Gewässer", "keywords": ("Wasser",), "identifier": "00000000-0000-4000-8000-00000000a241",
            "links": ("https://geocat.example.org/md/x",)}
    queue = _queue([_row("src.wfs", {**WFS, "title": "WFS"}, **keys), _row("src.wms", WMS, **keys)])
    by_id = {c.row.dataset_id: c.resource for c in queue.due}
    assert type_keys(by_id["src.wfs"]) == TypeKeys("WFS", "Gewässer", ("Wasser",), keys["identifier"], keys["links"],
                                                   entries=1)
    assert by_id["src.wfs"]["href"] == WFS["href"]
    assert by_id["src.wms"] == WMS, "a map service is chosen by the title of its resource alone, as before"
    bare = _queue([_row("src.wfs", WFS)]).due[0].resource
    assert type_keys(bare) == TypeKeys(entries=1)


# --- A24b §10.1: the entries at a feature service ---------------------------------------------------------------------


def test_the_entries_at_a_service_are_counted_by_the_capabilities_of_their_first_feature_service() -> None:
    from earthx.discovery.display_queue import service_entries
    from earthx.discovery.feature_capabilities import ENTRY_COUNT

    same = {"format": "WFS", "href": "https://MAPS.example.org/wfs/?VERSION=2.0.0&REQUEST=GetFeature&TYPENAMES=x"}
    other = {"format": "WFS", "href": "https://maps.example.org/wfs2"}
    closed = {"format": "WFS", "href": "https://user:pw@maps.example.org/wfs?SERVICE=WFS"}
    rows = [_row("src.a", WFS), _row("src.b", same), _row("src.c", other), _row("src.d", WMS, WFS),
            _row("src.e", {**WFS, "href": "http://maps.example.org/wfs"}), _row("src.f", WMS), _row("src.g", closed)]
    counted = service_entries(rows, PROFILES)
    assert counted == {"src.a": 5, "src.b": 5, "src.c": 1, "src.d": 5, "src.e": 5, "src.g": 5}, \
        "the host in any case, any scheme or user, a closing slash and the parameters of a request name one service; " \
        "an entry the queue does not take (closed, plain http) counts all the same"
    by_id = {c.row.dataset_id: c.resource for c in _queue(rows).due}
    assert by_id["src.a"][ENTRY_COUNT] == 5 and by_id["src.c"][ENTRY_COUNT] == 1
    assert ENTRY_COUNT not in by_id["src.f"], "a map service gets no keys"
