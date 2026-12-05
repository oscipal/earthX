"""The onboarding queue from files (V6 plan §4–§8): ways, stops, order and output on synthetic candidates.

The context is built here, not read from the catalogue: sources, a licence catalogue, profiles and the hosts of full
entries are made up, so that no harvest run and no grant of Otto's changes what these tests expect. Only the last tests
run the command on the catalogue of the checkout and check what holds for any set of candidates.
"""

from __future__ import annotations

import copy
import json
import shutil
from dataclasses import replace
from datetime import date
from pathlib import Path
from types import MappingProxyType
from typing import Any

import pytest
import yaml

from earthx.catalog.display import DisplayKind, DisplayRules
from earthx.catalog.licences import LicenceCatalogue, LicenceTerm
from earthx.catalog.listed import BlockReason, BlockRule, BlockScope
from earthx.catalog.profiles import CheckStep, Profile
from earthx.catalog.registry import LicenseInfo, LicenseTier, Maturity
from earthx.catalog.sources import CkanFilter, SourceConfig, SourceProtocol, StacFilter
from earthx.discovery import queue as queue_module
from earthx.discovery.propose import licence_document
from earthx.discovery.queue import (
    WAYS,
    Context,
    ListedWay,
    QueueEntry,
    Reason,
    Way,
    build_queue,
    decide,
    read_candidate,
    read_candidates,
    text,
)
from earthx.discovery.steering import ConfirmedHost, Hold, Steering

STAC_ENDPOINT = "https://stac.example.org/v1"
LICENCE_URL = "https://licence.example.org/by"
STATEMENT = "https://licence.example.org/by/"
PUBLISHER = "Office A"
FILE_HREF = "https://data.example.org/secret-path/file.tif"
ITEM_ID = "secret-item-id"


def _source(source_id: str, protocol: SourceProtocol) -> SourceConfig:
    stac = protocol is SourceProtocol.STAC_API
    return SourceConfig(
        source_id=source_id,
        protocol=protocol,
        endpoint=STAC_ENDPOINT if stac else "https://ckan.example.org/api/3/action",
        catalog_page=None,
        filter=StacFilter(()) if stac else CkanFilter(None, "organization"),
        max_requests_per_run=20,
        max_pages_per_run=None,
        rows_per_page=None,
        full_every_days=7,
        robots_exception=None,
        maturity=Maturity.STABLE,
        enabled=True,
        country="CH",
        dedupe_rank=1,
    )


def _licence(tier: LicenseTier = LicenseTier.PROCESSING, spdx: str | None = None) -> LicenseInfo:
    return LicenseInfo(
        spdx_id=spdx, name="Open use, attribution", url=LICENCE_URL, commercial_use=True, distribution=True,
        derivatives=True, share_alike=False, attribution_required=True, tier=tier,
        attribution_modified="© {publisher} (modified)", attribution_unmodified="© {publisher}", terms=None,
    )


def _catalogue(licence: LicenseInfo) -> LicenceCatalogue:
    term = LicenceTerm("open-by", "K1", (STATEMENT,), licence, date(2026, 11, 1))
    grants = {"stac": {PUBLISHER: frozenset({"open-by"})}, "portal": {PUBLISHER: frozenset({"open-by"})}}
    return LicenceCatalogue(
        terms=MappingProxyType({"open-by": term}),
        by_statement=MappingProxyType({"https://licence.example.org/by": "open-by"}),
        grants=MappingProxyType(grants),
    )


def _profile(name: str, way: str, derived_from: tuple[str, ...], fields: dict[str, Any]) -> Profile:
    return Profile(name, way, derived_from, CheckStep("normalize", 1), fields)


PROFILES = {
    "elevation": _profile("elevation", "full", ("dem-a", "dem-b"), {"category": "elevation"}),
    "orthophoto": _profile("orthophoto", "full", ("ortho-a",), {"category": "optical"}),
}


def _context(**changes: Any) -> Context:
    ctx = Context(
        steering=Steering(),
        sources={"stac": _source("stac", SourceProtocol.STAC_API), "portal": _source("portal", SourceProtocol.CKAN)},
        licences=_catalogue(_licence()),
        profiles=PROFILES,
        blocked=(),
        full_keys=frozenset({"coll:stac.example.org/already-full"}),
        taken_ids=frozenset({"taken-id"}),
        entry_hosts=frozenset({"stac.example.org", "data.example.org"}),
        limited_hosts=frozenset({"stac.example.org", "data.example.org"}),
        adapter_endpoints=frozenset({STAC_ENDPOINT}),
    )
    return replace(ctx, **changes)


def _document(key: str, *, source: str = "stac", category: str = "elevation", title: str | None = None,
              decided_on: str = "2026-11-20") -> dict[str, Any]:
    """A candidate file and its probe that take the full way in :func:`_context`."""
    block = licence_document(_licence(), PUBLISHER)
    listed_id = f"{source}.{key}"
    return {
        "candidate": {
            "source_id": source,
            "source_key": key,
            "listed_id": listed_id,
            "listed_state": "published",
            "first_proposed": "2026-11-20",
            "proposed_id": key,
            "takeover": {"via": "coll", "key": f"coll:stac.example.org/{key}"},
            "harvested": {
                "title": title or f"Model {key}",
                "publisher": PUBLISHER,
                "licence_statements": [STATEMENT],
                "source_url": f"https://catalogue.example.org/{key}",
            },
            "licence": {
                "license_ref": ["open-by"],
                "license_rule": f"{source}/{PUBLISHER}/open-by",
                "license": block,
                "legal_status": "cleared",
                "decided_by": "rules",
                "decided_on": decided_on,
            },
            "verify": {
                "checked_on": "2026-11-20",
                "files": [{
                    "href": FILE_HREF, "outcome": "passed", "reason": "ok", "status": 206,
                    "final_host": "data.example.org",
                    "format": {"format": "cog", "tiff": {"epsg": 2056, "bands": 1, "data_type": "float32"}},
                }],
                "items": 1,
                "account": "none",
            },
            "onboarding": {"way": None, "profile": None, "notes": None},
        },
        "probe": {
            "collection": {
                "id": listed_id,
                "license": "proprietary",
                "links": [{"rel": "license", "href": LICENCE_URL}],
                "earthx:category": category,
                "earthx:legal_status": "cleared",
                "earthx:license_flags": {**block, "tier": "catalog", "terms_notice": None},
                "earthx:listing": {"license_rule": f"{source}/{PUBLISHER}/open-by", "source_id": source},
            },
            "items": [{"id": ITEM_ID, "assets": {"data": {"href": FILE_HREF, "proj:epsg": 2056}}, "properties": {}}],
        },
    }


def _entry(key: str = "dem-1", change=None, **kwargs: Any) -> QueueEntry:
    document = _document(key, **kwargs)
    if change is not None:
        change(document)
    candidate, probe = document["candidate"], document["probe"]
    return QueueEntry(
        id=candidate["listed_id"], source_id=candidate["source_id"], source_key=candidate["source_key"],
        publisher=candidate["harvested"]["publisher"], title=candidate["harvested"]["title"],
        proposed_id=candidate["proposed_id"], listed_state=candidate["listed_state"],
        first_proposed=candidate["first_proposed"], takeover_key=candidate["takeover"]["key"],
        source_url=candidate["harvested"]["source_url"], licence=candidate["licence"],
        statements=tuple(candidate["harvested"]["licence_statements"]), verify=candidate["verify"], probe=probe,
        onboarding=candidate["onboarding"],
    )


STEERING = Steering()


def _codes(decision) -> set[str]:
    return {reason.code for reason in decision.reasons}


# --- The full way and its blockers (adr/0031 §8) ----------------------------------------------------------------------


def test_a_complete_candidate_takes_the_full_way() -> None:
    decision = decide(_entry(), _context(steering=STEERING))
    assert (decision.way, decision.held, decision.reasons) == (Way.FULL, False, ())


def _set_catalog_tier(d: dict[str, Any]) -> None:
    d["candidate"]["licence"]["license"].update(tier="catalog")


def _named_display_profile(d: dict[str, Any]) -> None:
    d["candidate"]["onboarding"].update(profile="map-wms")


@pytest.mark.parametrize(
    ("change", "tier", "code"),
    [
        (_set_catalog_tier, LicenseTier.CATALOG, "tier"),
        (lambda d: d["candidate"]["verify"]["files"][0]["format"].update(format="hdf5"), LicenseTier.PROCESSING, "format"),
        (lambda d: d["candidate"]["verify"]["files"][0]["format"].update(format="geotiff"), LicenseTier.PROCESSING,
         "format"),
        (lambda d: d["probe"]["collection"].update({"earthx:category": "radar"}), LicenseTier.PROCESSING, "profile"),
        (lambda d: d["probe"]["collection"].update({"earthx:category": "optical"}), LicenseTier.PROCESSING,
         "profile_models"),
        (lambda d: d["candidate"]["onboarding"].update(profile="no-such-profile"), LicenseTier.PROCESSING, "profile"),
        (_named_display_profile, LicenseTier.PROCESSING, "profile"),
    ],
)
def test_each_row_of_section_8_keeps_the_candidate_listed(change, tier: LicenseTier, code: str) -> None:
    profiles = {**PROFILES, "map-wms": _profile("map-wms", "display", (), {"category": "elevation"})}
    ctx = _context(steering=STEERING, licences=_catalogue(_licence(tier)), profiles=profiles)
    decision = decide(_entry(change=change), ctx)
    assert decision.way is Way.LISTED and not decision.held
    assert code in _codes(decision)


def test_a_source_without_adapter_keeps_it_listed_and_counts_it_as_waiting() -> None:
    entry = _entry(source="portal")
    queue = build_queue([entry], _context(steering=STEERING))
    decision = queue.decisions[0]
    assert decision.way is Way.LISTED and "adapter" in _codes(decision)
    assert queue.summary()["waiting_for_an_adapter"] == {"portal": 1}


def test_a_stac_source_on_an_endpoint_without_dialect_has_no_adapter() -> None:
    decision = decide(_entry(), _context(steering=STEERING, adapter_endpoints=frozenset()))
    assert "adapter" in _codes(decision)


def test_an_own_profile_of_the_candidate_wins_over_its_category() -> None:
    entry = _entry(category="boundaries", change=lambda d: d["candidate"]["onboarding"].update(profile="elevation"))
    assert decide(entry, _context(steering=STEERING)).way is Way.FULL


def test_two_profiles_for_one_category_are_named() -> None:
    profiles = {**PROFILES, "dem-two": _profile("dem-two", "full", ("x", "y"), {"category": "elevation"})}
    decision = decide(_entry(), _context(steering=STEERING, profiles=profiles))
    assert any("more than one profile" in r.note for r in decision.reasons)


def test_a_series_keeps_its_parts_listed() -> None:
    entries = [_entry("dem-1", title="Terrain model 2017 (1 m)"), _entry("dem-2", title="Terrain model 2019 (0.5 m)"),
               _entry("dem-3", title="Lake depth 2005")]
    queue = build_queue(entries, _context(steering=STEERING))
    ways = {d.entry.id: (d.way, _codes(d)) for d in queue.decisions}
    listed = (Way.LISTED, {"series", "display_form"})
    assert ways["stac.dem-1"] == listed and ways["stac.dem-2"] == listed
    assert ways["stac.dem-3"] == (Way.FULL, set())


# --- Otto's way (F3) --------------------------------------------------------------------------------------------------


def test_way_listed_keeps_a_complete_candidate_listed() -> None:
    steering = replace(STEERING, way={"stac.dem-1": "listed"})
    decision = decide(_entry(), _context(steering=steering))
    assert decision.way is Way.LISTED and _codes(decision) == {"way_listed"}


def test_way_full_overrides_a_series_and_a_profile_with_one_model() -> None:
    entries = [_entry("dem-1", category="optical", title="Ortho 2017"), _entry("dem-2", title="Ortho 2019")]
    steering = replace(STEERING, way={"stac.dem-1": "full"})
    decision = next(d for d in build_queue(entries, _context(steering=steering)).decisions if d.entry.id == "stac.dem-1")
    assert decision.way is Way.FULL and decision.position == 1
    assert [r.note for r in decision.reasons] == ["way full set by Otto, over profile_models, series"]


def test_a_candidate_forced_past_a_profile_with_one_model_goes_after_the_others() -> None:
    entries = [_entry("o", category="optical", title="Ortho one", decided_on="2026-11-01"), _entry("e", title="Dem two")]
    steering = replace(STEERING, way={"stac.o": "full"})
    assert [d.entry.proposed_id for d in build_queue(entries, _context(steering=steering)).section("go")] == ["e", "o"]


@pytest.mark.parametrize(
    ("source", "change", "tier", "code"),
    [
        ("portal", None, LicenseTier.PROCESSING, "adapter"),
        ("stac", lambda d: d["candidate"]["verify"]["files"][0]["format"].update(format="hdf5"), LicenseTier.PROCESSING,
         "format"),
        ("stac", _set_catalog_tier, LicenseTier.CATALOG, "tier"),
    ],
)
def test_way_full_does_not_override_format_adapter_or_tier(source: str, change, tier: LicenseTier, code: str) -> None:
    entry = _entry(source=source, change=change)
    ctx = _context(steering=replace(STEERING, way={entry.id: "full"}), licences=_catalogue(_licence(tier)))
    decision = decide(entry, ctx)
    assert decision.way is Way.LISTED
    assert any(note == f"way full not possible: {code}" for note in decision.notes)


def test_a_way_in_the_candidate_file_is_not_followed() -> None:
    entry = _entry(change=lambda d: d["candidate"]["onboarding"].update(way="listed"))
    decision = decide(entry, _context(steering=STEERING))
    assert decision.way is Way.FULL and any("steer with onboarding.yaml" in n for n in decision.notes)


# --- Stops (adr/0031 §9) ----------------------------------------------------------------------------------------------


def test_a_hold_of_otto_holds() -> None:
    steering = replace(STEERING, hold=(Hold("stac.dem-1", "unit unclear", date(2026, 11, 27)),))
    decision = decide(_entry(), _context(steering=steering))
    assert decision.held and decision.way is Way.FULL and "hold" in _codes(decision)


@pytest.mark.parametrize("account", ["free_account", "requester_pays"])
def test_an_account_holds_unless_otto_sets_way_listed(account: str) -> None:
    entry = _entry(change=lambda d: d["candidate"]["verify"].update(account=account))
    assert "account" in _codes(decide(entry, _context(steering=STEERING)))
    listed = decide(entry, _context(steering=replace(STEERING, way={"stac.dem-1": "listed"})))
    assert (listed.way, listed.held) == (Way.LISTED, False)


def test_a_source_that_is_not_in_sources_holds() -> None:
    decision = decide(_entry(source="elsewhere"), _context(steering=STEERING))
    assert decision.held and "source" in _codes(decision)


@pytest.mark.parametrize(
    ("change", "code"),
    [
        (lambda d: d["candidate"]["licence"].update(license={}), "licence_block"),
        (lambda d: d["candidate"]["licence"].update(license_rule=None), "licence_block"),
        (lambda d: d["candidate"]["licence"].update(legal_status="unclear"), "licence_status"),
        (lambda d: d["candidate"]["harvested"].update(licence_statements=["https://other.example.org/l"]), "licence_rule"),
        (lambda d: d["candidate"]["licence"]["license"].update(commercial_use=False), "licence_rule"),
    ],
)
def test_a_licence_that_no_rule_carries_holds(change, code: str) -> None:
    decision = decide(_entry(change=change), _context(steering=STEERING))
    assert decision.held and code in _codes(decision)


def test_a_licence_stop_holds_a_listed_candidate_too() -> None:
    entry = _entry(source="portal", change=lambda d: d["candidate"]["licence"].update(legal_status="unclear"))
    decision = decide(entry, _context(steering=STEERING))
    assert decision.held and decision.way is Way.LISTED


def test_a_new_host_holds_the_full_way_until_confirmed() -> None:
    ctx = _context(steering=STEERING, entry_hosts=frozenset({"stac.example.org"}))
    decision = decide(_entry(), ctx)
    assert decision.held and [r.note for r in decision.reasons] == [
        "new host data.example.org, confirm it in hosts_confirmed"
    ]
    confirmed = replace(STEERING, hosts_confirmed=(ConfirmedHost("data.example.org", date(2026, 11, 28)),))
    assert not decide(_entry(), replace(ctx, steering=confirmed)).held


def test_a_confirmed_host_without_a_row_in_hosts_yaml_is_named() -> None:
    confirmed = replace(STEERING, hosts_confirmed=(ConfirmedHost("data.example.org", date(2026, 11, 28)),))
    ctx = _context(steering=confirmed, entry_hosts=frozenset(), limited_hosts=frozenset())
    decision = decide(_entry(), ctx)
    assert not decision.held
    assert any("hosts.yaml row missing for confirmed host data.example.org" in n for n in decision.notes)


def test_a_new_host_of_a_listed_candidate_is_only_pending() -> None:
    ctx = _context(steering=STEERING, entry_hosts=frozenset())
    decision = decide(_entry(source="portal"), ctx)
    assert not decision.held and decision.way is Way.LISTED
    assert {r.code for r in decision.also_pending} == {"host"}


@pytest.mark.parametrize(
    "change",
    [
        lambda d: d["candidate"]["verify"].update(files=[]),
        lambda d: d["candidate"]["verify"]["files"][0].update(status=200),
        lambda d: d["candidate"]["verify"]["files"][0].update(outcome="failed"),
        lambda d: (d["candidate"]["verify"]["files"][0]["format"]["tiff"].update(epsg=None),
                   d["probe"]["items"][0]["assets"]["data"].pop("proj:epsg")),
        lambda d: d["probe"].update(items=[]),
    ],
)
def test_an_incomplete_verify_holds_the_full_way(change) -> None:
    decision = decide(_entry(change=change), _context(steering=STEERING))
    assert decision.held and "verify" in _codes(decision)


def test_the_crs_of_an_asset_stands_in_for_the_tiff_header() -> None:
    entry = _entry(change=lambda d: d["candidate"]["verify"]["files"][0]["format"]["tiff"].update(epsg=None))
    assert not decide(entry, _context(steering=STEERING)).held


# --- The licence statement of the probe (Otto, 28.11.2026, F1 = 2; V6 plan §5.2) ------------------------------------


@pytest.mark.parametrize("word", ["proprietary", "other", "various", "Proprietary"])
def test_a_word_that_points_at_the_licence_link_does_not_hold(word: str) -> None:
    entry = _entry(change=lambda d: d["probe"]["collection"].update(license=word))
    decision = decide(entry, _context())
    assert (decision.way, decision.held, decision.reasons) == (Way.FULL, False, ())


def test_proprietary_without_any_licence_link_holds() -> None:
    entry = _entry(change=lambda d: d["probe"]["collection"].update(links=[]))
    decision = decide(entry, _context())
    assert decision.held and [r.note for r in decision.reasons] == ["collection states proprietary but links no licence"]


def test_an_item_that_says_proprietary_points_at_the_link_of_its_collection() -> None:
    entry = _entry(change=lambda d: d["probe"]["items"][0]["properties"].update(license="proprietary"))
    assert not decide(entry, _context()).held
    bare = _entry(change=lambda d: (d["probe"]["items"][0]["properties"].update(license="proprietary"),
                                    d["probe"]["collection"].update(links=[])))
    assert any(r.note == "item 1 states proprietary but links no licence" for r in decide(bare, _context()).reasons)


def test_an_spdx_id_equal_to_the_block_does_not_hold() -> None:
    licence = _licence(spdx="CC-BY-4.0")

    def change(d):
        d["candidate"]["licence"]["license"].update(spdx_id="CC-BY-4.0")
        d["probe"]["collection"].update(license="CC-BY-4.0")
        d["probe"]["collection"]["earthx:license_flags"].update(spdx_id="CC-BY-4.0")

    assert not decide(_entry(change=change), _context(licences=_catalogue(licence))).held


@pytest.mark.parametrize(
    ("change", "fragment"),
    [
        (lambda d: d["probe"]["collection"].update(license="CC-BY-NC-4.0"), "states licence CC-BY-NC-4.0"),
        (lambda d: d["probe"]["collection"]["links"][0].update(href="https://other.example.org/l"), "links another"),
        (lambda d: d["probe"]["collection"]["earthx:license_flags"].update(derivatives=False), "differs in derivatives"),
        (lambda d: d["probe"]["collection"]["earthx:listing"].update(license_rule="x/y/z"), "another licence rule"),
        (lambda d: d["probe"]["collection"].update({"earthx:legal_status": "unclear"}), "not cleared"),
        (lambda d: d["probe"]["items"][0]["properties"].update(license="CC-BY-SA-4.0"), "item 1 states licence"),
    ],
)
def test_a_differing_licence_of_the_probe_holds(change, fragment: str) -> None:
    decision = decide(_entry(change=change), _context(steering=STEERING))
    assert decision.held and any(fragment in r.note for r in decision.reasons if r.code == "licence_probe")


def test_the_tier_of_the_listed_entry_is_not_a_difference() -> None:
    entry = _entry()
    assert entry.probe["collection"]["earthx:license_flags"]["tier"] == "catalog"
    assert "licence_probe" not in _codes(decide(entry, _context(steering=STEERING)))


# --- What leaves the queue (adr/0031 §4.2) ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("entry", "ctx", "code"),
    [
        (_entry("already-full"), _context(), "full_entry"),
        (_entry("taken-id"), _context(), "id_taken"),
        (_entry(change=lambda d: d["candidate"].update(listed_state="hidden")), _context(), "not_visible"),
        (_entry(), _context(excluded=frozenset({"stac.dem-1"})), "open_pr"),
    ],
)
def test_a_candidate_leaves_the_queue(entry: QueueEntry, ctx: Context, code: str) -> None:
    decision = decide(entry, ctx)
    assert decision.removed is not None and decision.removed.code == code and decision.way is None


@pytest.mark.parametrize(
    "line",
    [
        BlockRule(BlockScope.ENTRY, BlockReason.QUALITY, date(2026, 11, 1), source_id="stac", source_key="dem-1"),
        BlockRule(BlockScope.PUBLISHER, BlockReason.LEGAL, date(2026, 11, 1), source_id="stac", publisher=PUBLISHER),
        BlockRule(BlockScope.SOURCE, BlockReason.OTHER, date(2026, 11, 1), source_id="stac"),
        BlockRule(BlockScope.HOST, BlockReason.PROVIDER_REQUEST, date(2026, 11, 1), host="catalogue.example.org"),
    ],
)
def test_each_scope_of_the_blocklist_removes(line: BlockRule) -> None:
    decision = decide(_entry(), _context(blocked=(line,)))
    assert decision.removed is not None and decision.removed.code == "blocked"


def test_a_line_of_the_blocklist_for_others_removes_nothing() -> None:
    line = BlockRule(BlockScope.SOURCE, BlockReason.OTHER, date(2026, 11, 1), source_id="portal")
    assert decide(_entry(), _context(blocked=(line,), steering=STEERING)).removed is None


# --- Order (adr/0031 §4.3) --------------------------------------------------------------------------------------------


def _land_cover_profiles() -> dict[str, Profile]:
    return {**PROFILES, "land-cover": _profile("land-cover", "full", ("lc-a", "lc-b"), {"category": "land_cover"})}


def test_categories_take_turns_and_the_oldest_goes_first() -> None:
    entries = [
        _entry("e-new", decided_on="2026-11-22", title="Alpha one"),
        _entry("e-old", decided_on="2026-11-10", title="Beta two"),
        _entry("e-mid", decided_on="2026-11-15", title="Gamma three"),
        _entry("l-old", category="land_cover", decided_on="2026-11-12", title="Delta four"),
        _entry("l-new", category="land_cover", decided_on="2026-11-25", title="Epsilon five"),
    ]
    queue = build_queue(entries, _context(steering=STEERING, profiles=_land_cover_profiles()))
    assert [d.entry.proposed_id for d in queue.section("go")] == ["e-old", "l-old", "e-mid", "l-new", "e-new"]


def test_pin_goes_before_the_rule_in_its_own_order() -> None:
    entries = [_entry("a", title="Alpha one", decided_on="2026-11-01"), _entry("b", title="Beta two"),
               _entry("c", title="Gamma three")]
    steering = replace(STEERING, pin=("stac.c", "stac.b"))
    queue = build_queue(entries, _context(steering=steering))
    assert [d.entry.proposed_id for d in queue.section("go")] == ["c", "b", "a"]


def test_a_pinned_candidate_that_does_not_go_says_so() -> None:
    steering = replace(STEERING, pin=("portal.x",))
    queue = build_queue([_entry("x", source="portal")], _context(steering=steering))
    assert queue.decisions[0].position is None and "pinned, but it does not go" in queue.decisions[0].notes


def test_ties_fall_back_to_the_id() -> None:
    entries = [_entry("b", title="Beta two"), _entry("a", title="Alpha one")]
    assert [d.entry.proposed_id for d in build_queue(entries, _context(steering=STEERING)).section("go")] == ["a", "b"]


# --- A further way without touching the core (adr/0039, V6 plan §8) ---------------------------------------------------


class _Picture:
    """A value of a way that :class:`Way` does not have."""

    value = "picture"


class _PictureWay(ListedWay):
    """A further way: takes what the full way leaves for a CKAN source and confirms no host, like the display way."""

    way = _Picture()  # type: ignore[assignment]

    def blockers(self, entry: QueueEntry, ctx: Context) -> list[Reason]:
        return [] if entry.source_id == "portal" else [Reason("no_picture", "test", "no picture")]


def test_a_way_between_full_and_listed_comes_without_touching_the_core() -> None:
    ways = (WAYS[0], _PictureWay(), WAYS[-1])
    ctx = _context(steering=STEERING, entry_hosts=frozenset({"stac.example.org"}))
    queue = build_queue([_entry(), _entry("p", source="portal"), _entry("q", source="elsewhere")], ctx, ways=ways)
    by_id = {d.entry.id: d for d in queue.decisions}
    assert by_id["stac.dem-1"].way is Way.FULL and by_id["stac.dem-1"].held  # new host on the full way
    picture = by_id["portal.p"]
    assert (picture.way.value, picture.held, picture.position) == ("picture", False, 1)
    assert {r.code for r in picture.also_pending} == {"host"}
    assert by_id["elsewhere.q"].held  # law before way, whatever way follows


# --- The display way (adr/0039 §3, A1 plan §4) ------------------------------------------------------------------------


def _graded(licence_class: str) -> LicenceCatalogue:
    catalogue = _catalogue(_licence())
    term = replace(catalogue.terms["open-by"], licence_class=licence_class)
    return replace(catalogue, terms=MappingProxyType({"open-by": term}))


def _format_of(fmt: str):
    def change(document: dict[str, Any]) -> None:
        document["candidate"]["verify"]["files"][0]["format"]["format"] = fmt

    return change


def test_the_display_way_lies_between_full_and_listed() -> None:
    assert [rule.way for rule in WAYS] == [Way.FULL, Way.DISPLAY, Way.LISTED]
    assert not WAYS[1].confirms_hosts and not WAYS[1].overridable


def test_without_a_display_form_a_candidate_stays_listed() -> None:
    decision = decide(_entry("p", source="portal"), _context(steering=STEERING))
    assert decision.way is Way.LISTED and {"adapter", "display_form"} <= _codes(decision)


def test_a_recognised_form_takes_the_display_way_without_confirming_its_host() -> None:
    ctx = _context(steering=STEERING, display_forms={"cog": DisplayKind.RASTER}, entry_hosts=frozenset())
    queue = build_queue([_entry("p", source="portal")], ctx)
    decision = queue.decisions[0]
    assert (decision.way, decision.held, decision.position) == (Way.DISPLAY, False, 1)
    assert "display_form" not in _codes(decision) and "host" not in _codes(decision)
    assert "way display" in text(queue)


def test_the_full_way_goes_first_when_it_is_open() -> None:
    decision = decide(_entry(), _context(steering=STEERING, display_forms={"cog": DisplayKind.RASTER}))
    assert decision.way is Way.FULL


@pytest.mark.parametrize("licence_class", ["K1", "K2", "K3", "K4"])
def test_the_classes_that_allow_display_take_the_way(licence_class: str) -> None:
    ctx = _context(steering=STEERING, licences=_graded(licence_class), display_forms={"cog": DisplayKind.RASTER})
    assert decide(_entry("p", source="portal"), ctx).way is Way.DISPLAY


def test_k5_shows_only_a_map_image() -> None:
    licences = _graded("K5")
    raster = _context(steering=STEERING, licences=licences, display_forms={"cog": DisplayKind.RASTER})
    decision = decide(_entry("p", source="portal"), raster)
    assert decision.way is Way.LISTED and "display_form" in _codes(decision)
    picture = replace(raster, display_forms={"wms": DisplayKind.MAP_WMS})
    assert decide(_entry("p", source="portal", change=_format_of("wms")), picture).way is Way.DISPLAY


def test_way_listed_passes_over_the_display_way() -> None:
    ctx = _context(steering=replace(STEERING, way={"portal.p": "listed"}), display_forms={"cog": DisplayKind.RASTER})
    decision = decide(_entry("p", source="portal"), ctx)
    assert decision.way is Way.LISTED and _codes(decision) == {"way_listed"}


def test_a_licence_not_granted_to_the_publisher_allows_no_display() -> None:
    licences = replace(_catalogue(_licence()), grants=MappingProxyType({}))
    ctx = _context(steering=STEERING, licences=licences, display_forms={"cog": DisplayKind.RASTER})
    decision = decide(_entry("p", source="portal"), ctx)
    assert decision.way is Way.LISTED and "display_licence" in _codes(decision)


def test_k6_and_k4_with_a_paid_offer_stay_listed() -> None:
    forms = {"cog": DisplayKind.RASTER}
    closed = decide(_entry("p", source="portal"), _context(steering=STEERING, licences=_graded("K6"), display_forms=forms))
    assert closed.way is Way.LISTED and "display_licence" in _codes(closed)
    paid = _context(steering=STEERING, licences=_graded("K4"), display_forms=forms,
                    display_rules=DisplayRules(paid_offer=True))
    decision = decide(_entry("p", source="portal"), paid)
    assert decision.way is Way.LISTED
    assert [r.note for r in decision.reasons if r.code == "display_licence"] == [
        "paid_offer is on: a licence of class K4 shows nothing"
    ]


def test_the_display_way_orders_map_images_before_rasters() -> None:
    ctx = _context(steering=STEERING, display_forms={"cog": DisplayKind.RASTER, "wms": DisplayKind.MAP_WMS})
    entries = [_entry("a", source="portal", decided_on="2026-11-01"),
               _entry("b", source="portal", change=_format_of("wms"), decided_on="2026-11-20")]
    queue = build_queue(entries, ctx)
    assert [d.entry.id for d in queue.section("go")] == ["portal.b", "portal.a"]


def test_a_form_whose_probe_is_not_hooked_in_waits_for_its_task() -> None:
    ctx = _context(steering=STEERING, display_forms={"cog": DisplayKind.RASTER}, display_waiting={"cog": "A6"})
    decision = decide(_entry("p", source="portal"), ctx)
    assert (decision.way, decision.held) == (Way.DISPLAY, True)
    assert [r.note for r in decision.reasons if r.code == "display_probe"] == [
        "the probe of its display profile comes with A6"
    ]
    ready = replace(ctx, display_forms={"cog": DisplayKind.RASTER, "wms": DisplayKind.MAP_WMS})
    entry = _entry("p", source="portal", change=_format_of("wms"))
    assert not decide(entry, ready).held


def test_way_display_skips_the_full_way() -> None:
    ctx = _context(steering=replace(STEERING, way={"stac.dem-1": "display"}), display_forms={"cog": DisplayKind.RASTER})
    decision = decide(_entry(), ctx)
    assert decision.way is Way.DISPLAY and "way_display" in _codes(decision)


def test_the_context_takes_the_forms_from_the_display_profiles() -> None:
    from earthx.catalog.datasets import CATALOG_DIR
    from earthx.discovery.queue import load_context

    ctx = load_context(CATALOG_DIR, today=date(2026, 11, 29))
    assert ctx.display_forms == {name: DisplayKind.RASTER for name in ("cog", "geotiff", "tiff", "netcdf", "hdf5")}
    # raster-file has its probe since A14a; raster-cube's comes with A14c and only counts until then. Zarr is not
    # sniffed until A14f (F5): such a candidate is listed, not held.
    assert ctx.display_waiting == {"netcdf": "A14", "hdf5": "A14"}


def test_a_zarr_candidate_is_listed_until_a14f() -> None:
    """F5 (Otto 05.12.2026): Zarr has no display profile that sniffs it, so it is not held on the display way."""
    from earthx.catalog.datasets import CATALOG_DIR
    from earthx.discovery.queue import load_context

    forms = load_context(CATALOG_DIR, today=date(2026, 11, 29)).display_forms
    ctx = _context(steering=STEERING, display_forms=forms)
    decision = decide(_entry("p", source="portal", change=_format_of("zarr")), ctx)
    assert decision.way is Way.LISTED and "display_form" in _codes(decision)
    assert decide(_entry("p", source="portal", change=_format_of("netcdf")), ctx).way is Way.DISPLAY


# --- Reading and output -----------------------------------------------------------------------------------------------


def _write(folder: Path, document: dict[str, Any]) -> Path:
    candidate = document["candidate"]
    path = folder / candidate["source_id"] / f"{candidate['listed_id']}.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(candidate, sort_keys=False), encoding="utf-8")
    path.with_name(f"{candidate['listed_id']}.probe.json").write_text(json.dumps(document["probe"]), encoding="utf-8")
    return path


def test_a_candidate_is_read_from_its_files(tmp_path: Path) -> None:
    entry = read_candidate(_write(tmp_path, _document("dem-1")))
    assert entry == _entry()


def test_unreadable_candidate_files_are_counted_not_fatal(tmp_path: Path) -> None:
    _write(tmp_path, _document("dem-1"))
    broken = copy.deepcopy(_document("dem-2"))
    del broken["candidate"]["proposed_id"]
    _write(tmp_path, broken)
    (tmp_path / "stac" / "stac.dem-3.yaml").write_text("- not a mapping\n", encoding="utf-8")
    wrong = _document("dem-4")
    wrong["candidate"]["listed_id"] = "stac.other"
    path = _write(tmp_path, wrong)
    path.rename(path.with_name("stac.dem-4.yaml"))
    entries, unreadable = read_candidates(tmp_path)
    assert [e.id for e in entries] == ["stac.dem-1"]
    assert unreadable == ["stac/stac.dem-2.yaml", "stac/stac.dem-3.yaml", "stac/stac.dem-4.yaml"]


def test_the_output_never_carries_a_file_address_or_an_item_id() -> None:
    queue = build_queue([_entry(), _entry("p", source="portal")], _context(entry_hosts=frozenset()))
    for output in (text(queue), json.dumps(queue.document())):
        assert FILE_HREF not in output and "secret-path" not in output and ITEM_ID not in output


def test_stale_steering_is_named_not_fatal() -> None:
    steering = replace(STEERING, pin=("stac.gone",))
    queue = build_queue([_entry()], _context(steering=steering))
    assert queue.stale == ("stac.gone",) and "stale steering" in text(queue)


def test_the_command_runs_on_the_catalogue_of_the_checkout(capsys: pytest.CaptureFixture[str]) -> None:
    assert queue_module.main(["--json"]) == 0
    document = json.loads(capsys.readouterr().out)
    sections = [d["id"] for name in ("go", "held", "listed", "removed") for d in document[name]]
    assert len(sections) == len(set(sections))
    assert document["summary"]["candidates"] == len(sections) + len(document["unreadable"])
    assert "href" not in json.dumps(document)


def test_the_command_fails_on_a_broken_steering_file(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    catalog = tmp_path / "catalog"
    shutil.copytree(queue_module.CATALOG_DIR, catalog, ignore=shutil.ignore_patterns("candidates", "prototype"))
    (catalog / "onboarding.yaml").write_text("pin: []\n", encoding="utf-8")
    assert queue_module.main(["--catalog", str(catalog)]) == 1
    assert "queue failed: onboarding.yaml" in capsys.readouterr().err


def test_the_compose_service_reads_the_catalogue_of_the_checkout_and_nothing_else() -> None:
    compose = Path(queue_module.__file__).resolve().parents[3] / "docker-compose.yml"
    service = yaml.safe_load(compose.read_text(encoding="utf-8"))["services"]["onboarding-queue"]
    assert service["entrypoint"] == ["python", "-m", "earthx.discovery.queue"]
    assert service["volumes"] == ["./backend/catalog:/app/catalog:ro"]
    assert service["network_mode"] == "none"
    assert "depends_on" not in service and not any(key.startswith("PG") for key in service.get("environment", {}))


# --- Review findings: edge cases ----------------------------------------------------------------------------------------


def test_a_licence_stop_holds_even_with_way_listed() -> None:
    entry = _entry(change=lambda d: d["candidate"]["licence"].update(legal_status="unclear"))
    decision = decide(entry, _context(steering=replace(STEERING, way={"stac.dem-1": "listed"})))
    assert decision.held and decision.way is Way.LISTED and "licence_status" in _codes(decision)


def test_a_new_host_counts_from_the_final_host_and_from_an_asset() -> None:
    def moved(d):
        d["candidate"]["verify"]["files"][0]["final_host"] = "cdn.example.net"
        d["probe"]["items"][0]["assets"]["thumb"] = {"href": "https://thumbs.example.com/t.png"}

    decision = decide(_entry(change=moved), _context(steering=STEERING))
    assert {r.note for r in decision.reasons if r.code == "host"} == {
        "new host cdn.example.net, confirm it in hosts_confirmed",
        "new host thumbs.example.com, confirm it in hosts_confirmed",
    }


def test_the_crs_of_another_asset_does_not_stand_in_for_this_file() -> None:
    def other(d):
        d["candidate"]["verify"]["files"][0]["format"]["tiff"]["epsg"] = None
        d["probe"]["items"][0]["assets"]["data"]["href"] = "https://data.example.org/another.tif"

    decision = decide(_entry(change=other), _context(steering=STEERING))
    assert decision.held and any("no CRS" in r.note for r in decision.reasons)


def test_an_spdx_id_is_compared_without_case() -> None:
    def change(d):
        d["candidate"]["licence"]["license"].update(spdx_id="CC-BY-4.0")
        d["probe"]["collection"].update(license="cc-by-4.0")
        d["probe"]["collection"]["earthx:license_flags"].update(spdx_id="CC-BY-4.0")

    assert not decide(_entry(change=change), _context(licences=_catalogue(_licence(spdx="CC-BY-4.0")))).held


def test_a_differing_terms_url_of_the_probe_holds() -> None:
    entry = _entry(change=lambda d: d["probe"]["collection"]["earthx:license_flags"].update(
        terms_url="https://terms.example.org/other"))
    decision = decide(entry, _context(steering=STEERING))
    assert any("differs in terms_url" in r.note for r in decision.reasons)


def test_an_unknown_source_is_one_reason_not_a_licence_rule_too() -> None:
    codes = _codes(decide(_entry(source="elsewhere"), _context(steering=STEERING)))
    assert "source" in codes and "licence_rule" not in codes


def test_a_series_counts_only_the_candidates_that_stay() -> None:
    line = BlockRule(BlockScope.ENTRY, BlockReason.QUALITY, date(2026, 11, 1), source_id="stac", source_key="dem-2")
    entries = [_entry("dem-1", title="Terrain model 2017"), _entry("dem-2", title="Terrain model 2019")]
    queue = build_queue(entries, _context(steering=STEERING, blocked=(line,)))
    assert [d.entry.id for d in queue.section("go")] == ["stac.dem-1"]


def test_a_candidate_without_a_day_goes_last() -> None:
    def no_day(d):
        d["candidate"]["licence"]["decided_on"] = None
        d["candidate"]["first_proposed"] = None

    entries = [_entry("a", title="Alpha one", change=no_day), _entry("b", title="Beta two")]
    assert [d.entry.proposed_id for d in build_queue(entries, _context(steering=STEERING)).section("go")] == ["b", "a"]


def test_steering_of_a_removed_candidate_is_named() -> None:
    steering = replace(STEERING, pin=("stac.taken-id",))
    decision = build_queue([_entry("taken-id")], _context(steering=steering)).decisions[0]
    assert decision.removed is not None and decision.notes == ("onboarding.yaml names it; the line can go",)


def test_an_unknown_section_is_an_error() -> None:
    with pytest.raises(ValueError, match="no section"):
        build_queue([], _context()).section("gone")


@pytest.mark.parametrize(
    "spoil",
    [
        lambda d: d["probe"].update(collection=None),
        lambda d: d["probe"].update(collection=[]),
        lambda d: d["candidate"]["verify"].update(files=["x"]),
        lambda d: d["candidate"].update(licence="x"),
        lambda d: d["candidate"]["licence"].update(license="x"),
        lambda d: d["candidate"]["harvested"].update(publisher=5),
        lambda d: d["candidate"]["takeover"].update(key=["a"]),
        lambda d: d["candidate"]["harvested"].update(licence_statements=[1]),
        lambda d: d["probe"]["items"][0].update(assets={"data": "x"}),
        lambda d: d["probe"].update(items=["x"]),
        lambda d: d["candidate"].pop("verify"),
    ],
)
def test_a_field_of_the_wrong_kind_makes_the_file_unreadable_not_the_queue(tmp_path: Path, spoil) -> None:
    good, bad = _document("dem-1"), _document("dem-2")
    spoil(bad)
    _write(tmp_path, good)
    _write(tmp_path, bad)
    entries, unreadable = read_candidates(tmp_path)
    assert [e.id for e in entries] == ["stac.dem-1"] and unreadable == ["stac/stac.dem-2.yaml"]
    assert build_queue(entries, _context(steering=STEERING), unreadable=unreadable).summary()["removed"] == 1


@pytest.mark.parametrize("probe", [None, "{not json", "[]"])
def test_a_missing_or_broken_probe_makes_the_file_unreadable(tmp_path: Path, probe: str | None) -> None:
    path = _write(tmp_path, _document("dem-1"))
    probe_path = path.with_name("stac.dem-1.probe.json")
    if probe is None:
        probe_path.unlink()
    else:
        probe_path.write_text(probe, encoding="utf-8")
    assert read_candidates(tmp_path) == ([], ["stac/stac.dem-1.yaml"])


def test_exclude_and_day_reach_the_queue_through_the_command(capsys: pytest.CaptureFixture[str]) -> None:
    entries, _ = read_candidates(queue_module.CATALOG_DIR / "candidates")
    if not entries:
        pytest.skip("no candidates in the checkout")
    first = entries[0].id
    assert queue_module.main(["--json", "--exclude", first, "--day", "2030-01-01"]) == 0
    removed = {d["id"]: d["removed"]["code"] for d in json.loads(capsys.readouterr().out)["removed"]}
    assert removed[first] == "open_pr"
