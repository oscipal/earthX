"""The onboarding queue, derived from files (adr/0031 §4, §8, §9; V6 plan ``docs/plans/m5/v6-warteschlange.md``).

``python -m earthx.discovery.queue`` reads the candidates under ``catalog/candidates/``, Otto's steering
(``catalog/onboarding.yaml``), the registry, the licence catalogue, the profiles and the blocklist, and works out for
each candidate:

1. whether it leaves the queue (a full entry has its key, its id is taken, a line of ``blocked.yaml`` names it, its
   listed row is no longer visible, an open onboarding pull request carries it: ``--exclude``);
2. Otto's ``hold``, then the stops of law (licence, account, source; adr/0031 §9 cases 4–6 and Otto's rule of
   28.11.2026 on the licence statement of the probe, read as STAC reads it: F1 = 2), whatever way follows;
3. the way: the first way rule of :data:`WAYS` without a blocker (adr/0031 §8), and that way's own stops (a new host
   for a way that :attr:`WayRule.confirms_hosts`, an incomplete Verify);
4. the order of the candidates that may go: ``pin``, the rank of the way, then per way its tiers, groups in turn and
   the oldest first (adr/0031 §4.3, F2 = 1).

No network, no database, no judgement on content: what only the onboarding run can see (adr/0031 §9 cases 1–3, 8,
10–12) it records as a ``hold`` line of its own. The display way of adr/0039 is one more rule between ``full`` and
``listed`` (V6 plan §8; A1 plan §4); the forms it shows come with the display profiles of adr/0039 A2. The output never
holds the address of a file, an item id or an extent (M5 plan §10).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date
from enum import Enum
from pathlib import Path
from typing import Any, Protocol

from earthx.adapters.stac_api import DIALECTS
from earthx.catalog.datasets import CATALOG_DIR, read_registry
from earthx.catalog.display import DisplayGrant, DisplayKind, DisplayRules, display_grant, read_display_rules
from earthx.catalog.display_profiles import read_display_profiles
from earthx.catalog.entry_files import EntryFileError, read_yaml
from earthx.catalog.licences import LicenceCatalogue, load_licences, normal_statement
from earthx.catalog.listed import BlockRule, BlockScope, load_blocked
from earthx.catalog.profiles import Profile, read_profiles
from earthx.catalog.registry import ConfigError, DatasetRegistry, LicenseTier, doi_name
from earthx.catalog.sources import SourceConfig, SourceProtocol, read_sources
from earthx.discovery.display_probe import PROBES
from earthx.discovery.propose import licence_document
from earthx.discovery.steering import Steering, load_steering
from earthx.gateway import host_of

__all__ = [
    "WAYS",
    "Context",
    "Decision",
    "DisplayWay",
    "Queue",
    "QueueEntry",
    "Reason",
    "Way",
    "WayRule",
    "build_queue",
    "decide",
    "main",
    "order",
    "read_candidate",
    "read_candidates",
    "text",
]

#: The formats a full entry reads from a file of a candidate (adr/0031 §8): NetCDF and HDF5 only through the chunk
#: references of an adapter of their own (adr/0029, M5-11), a GeoTIFF without the COG layout not at all.
FULL_FORMATS = frozenset({"cog", "zarr"})
#: Values of STAC ``license`` that name no licence but point at the link ``rel=license`` (STAC 1.0 and 1.1).
SEE_LINK = frozenset({"proprietary", "other", "various"})
#: The flags of a licence block compared with the probe; ``tier`` is not: the block of a listed entry says ``catalog``,
#: its display tier follows from the class (adr/0039 A1).
_COMPARED_FLAGS = (
    "spdx_id", "name", "url", "commercial_use", "distribution", "derivatives", "share_alike", "attribution_required",
    "attribution_modified", "attribution_unmodified", "terms_url",
)
_TIER_RANK = {LicenseTier.CATALOG.value: 0, LicenseTier.DISPLAY.value: 1, LicenseTier.PROCESSING.value: 2}
_WORDS = re.compile(r"[^\W\d_]+")


class Way(Enum):
    FULL = "full"
    DISPLAY = "display"
    LISTED = "listed"


@dataclass(frozen=True, slots=True)
class Reason:
    """Why a candidate takes a way or waits: a code, the rule of the ADR, a note without the address of any file."""

    code: str
    rule: str
    note: str

    def document(self) -> dict[str, str]:
        return {"code": self.code, "rule": self.rule, "note": self.note}


@dataclass(frozen=True, slots=True)
class QueueEntry:
    """One candidate as the queue sees it, read from ``<listed id>.yaml`` and ``<listed id>.probe.json``."""

    id: str
    source_id: str
    source_key: str
    publisher: str | None
    title: str
    proposed_id: str
    listed_state: str
    first_proposed: str
    takeover_key: str | None
    source_url: str | None
    licence: Mapping[str, Any]
    statements: tuple[str, ...]
    verify: Mapping[str, Any]
    probe: Mapping[str, Any]
    onboarding: Mapping[str, Any]

    @property
    def category(self) -> str | None:
        value = self.probe.get("collection", {}).get("earthx:category")
        return value if isinstance(value, str) else None

    @property
    def decided_on(self) -> str:
        # A candidate without a day goes last, never first.
        return str(self.licence.get("decided_on") or self.first_proposed or "9999-12-31")

    @property
    def licence_url(self) -> str | None:
        return (self.licence.get("license") or {}).get("url")

    @property
    def items(self) -> list[Mapping[str, Any]]:
        return [item for item in self.probe.get("items") or () if isinstance(item, Mapping)]

    def file_hosts(self) -> frozenset[str]:
        """The hosts the files of the candidate lie on: Verify (address and final host) and the assets of its items."""
        hosts = set()
        for check in self.verify.get("files") or ():
            hosts.update(h for h in (_host(check.get("href")), _lower(check.get("final_host"))) if h)
        for item in self.items:
            for asset in (item.get("assets") or {}).values():
                if (host := _host(asset.get("href") if isinstance(asset, Mapping) else None)) is not None:
                    hosts.add(host)
        return frozenset(hosts)


@dataclass(frozen=True, slots=True)
class Context:
    """Everything a decision reads besides the candidate, from the files of one ``catalog/``."""

    steering: Steering
    sources: Mapping[str, SourceConfig]
    licences: LicenceCatalogue
    profiles: Mapping[str, Profile]
    blocked: tuple[BlockRule, ...]
    full_keys: frozenset[str]
    taken_ids: frozenset[str]
    entry_hosts: frozenset[str]
    limited_hosts: frozenset[str]
    adapter_endpoints: frozenset[str]
    series: Mapping[str, str] = field(default_factory=dict)
    excluded: frozenset[str] = frozenset()
    display_rules: DisplayRules = DisplayRules(paid_offer=False)
    #: The format of a file → the kind of display block a display profile makes of it (adr/0039 §8.2).
    display_forms: Mapping[str, DisplayKind] = field(default_factory=dict)
    #: The format of a file whose display profile has no probe yet → the task that brings it (abort rule 16).
    display_waiting: Mapping[str, str] = field(default_factory=dict)


class WayRule(Protocol):
    """One way of adr/0031 §8 (and adr/0039 §3): why it does not fit a candidate, why the candidate waits on it, and
    how its candidates are ordered. ``confirms_hosts``: a new host needs Otto (adr/0031 F11; the display way of
    adr/0039 F10 does not). ``overridable``: the blockers Otto's ``way`` forces past."""

    way: Way
    confirms_hosts: bool
    overridable: frozenset[str]

    def blockers(self, entry: QueueEntry, ctx: Context) -> list[Reason]: ...

    def stops(self, entry: QueueEntry, ctx: Context) -> list[Reason]: ...

    def order_key(self, entry: QueueEntry, ctx: Context) -> tuple[int, str, tuple[str, ...]]: ...


@dataclass(frozen=True, slots=True)
class Decision:
    entry: QueueEntry
    way: Way | None = None
    held: bool = False
    removed: Reason | None = None
    reasons: tuple[Reason, ...] = ()
    also_pending: tuple[Reason, ...] = ()
    notes: tuple[str, ...] = ()
    position: int | None = None
    order: tuple[int, str, tuple[str, ...]] = (0, "", ())

    def document(self) -> dict[str, Any]:
        entry = self.entry
        return {
            "id": entry.id,
            "proposed_id": entry.proposed_id,
            "source_id": entry.source_id,
            "title": entry.title,
            "category": entry.category,
            "profile": _profile_name(entry),
            "way": None if self.way is None else self.way.value,
            "held": self.held,
            "position": self.position,
            "removed": None if self.removed is None else self.removed.document(),
            "reasons": [reason.document() for reason in self.reasons],
            "also_pending": [reason.document() for reason in self.also_pending],
            "notes": list(self.notes),
        }


# --- Small helpers ----------------------------------------------------------------------------------------------------


def _lower(value: object) -> str | None:
    return value.strip().lower() or None if isinstance(value, str) else None


def _host(url: object) -> str | None:
    if not isinstance(url, str):
        return None
    try:
        return host_of(url.strip()) or None
    except ValueError:
        return None


def _endpoint(url: str) -> str:
    return url.strip().rstrip("/").lower()


def _profile_name(entry: QueueEntry) -> str | None:
    value = entry.onboarding.get("profile")
    return value if isinstance(value, str) and value.strip() else None


def series_key(entry: QueueEntry) -> str:
    """Source, publisher and the first two words of the title without digits and punctuation (V6 plan §4.2, F4)."""
    words = _WORDS.findall(entry.title.casefold())[:2]
    return "|".join((entry.source_id, entry.publisher or "", " ".join(words)))


def _profile(entry: QueueEntry, ctx: Context) -> tuple[Profile | None, str | None]:
    """The profile of a candidate (its own ``onboarding.profile``, else the one of its category), or why there is none."""
    named = _profile_name(entry)
    if named is not None:
        found = ctx.profiles.get(named)
        if found is None or found.way != Way.FULL.value:
            return None, f"onboarding.profile names no profile of the full way ({named})"
        return found, None
    fitting = [p for p in ctx.profiles.values() if p.way == Way.FULL.value and p.fields.get("category") == entry.category]
    if not fitting:
        return None, f"no profile for category {entry.category}"
    if len(fitting) > 1:
        return None, f"more than one profile for category {entry.category}: {', '.join(sorted(p.name for p in fitting))}"
    return fitting[0], None


# --- Ways -------------------------------------------------------------------------------------------------------------


class FullWay:
    """The full way (adr/0031 §8, last row): tier above display, format read, adapter, profile with two models."""

    way = Way.FULL
    confirms_hosts = True
    overridable = frozenset({"series", "profile_models"})

    def blockers(self, entry: QueueEntry, ctx: Context) -> list[Reason]:
        found = []
        tier = (entry.licence.get("license") or {}).get("tier")
        if _TIER_RANK.get(tier, -1) < _TIER_RANK[LicenseTier.PROCESSING.value]:
            found.append(Reason("tier", "adr/0031 §8", f"licence tier {tier}, the full way needs processing"))
        formats = sorted({_format(check) or "none" for check in entry.verify.get("files") or ()} - FULL_FORMATS)
        if formats:
            found.append(Reason("format", "adr/0031 §8", f"format {', '.join(formats)} is no format a full entry reads"))
        source = ctx.sources.get(entry.source_id)
        if source is None or source.protocol is not SourceProtocol.STAC_API or _endpoint(source.endpoint) not in (
            ctx.adapter_endpoints
        ):
            kind = "unknown" if source is None else source.protocol.value
            found.append(Reason("adapter", "adr/0031 §8", f"no adapter for source {entry.source_id} ({kind})"))
        profile, why = _profile(entry, ctx)
        if profile is None:
            found.append(Reason("profile", "adr/0031 §8", why or "no profile"))
        elif len(profile.derived_from) < 2:
            found.append(Reason("profile_models", "adr/0031 §7.2", f"profile {profile.name} has fewer than two models"))
        others = [key for key, value in ctx.series.items() if value == series_key(entry) and key != entry.id]
        if others:
            found.append(Reason("series", "adr/0031 §8", f"part of a series with {len(others)} other candidate(s)"))
        return found

    def stops(self, entry: QueueEntry, ctx: Context) -> list[Reason]:
        return _verify_stops(entry, ctx)

    def order_key(self, entry: QueueEntry, ctx: Context) -> tuple[int, str, tuple[str, ...]]:
        profile, _ = _profile(entry, ctx)
        tier = 0 if profile is not None and len(profile.derived_from) >= 2 else 1
        group = str(profile.fields.get("category")) if profile is not None else str(entry.category)
        return tier, group, (entry.decided_on, entry.first_proposed, entry.id)


class ListedWay:
    """The listed way: always open. The entry stays listed; nothing is onboarded."""

    way = Way.LISTED
    confirms_hosts = False
    overridable: frozenset[str] = frozenset()

    def blockers(self, entry: QueueEntry, ctx: Context) -> list[Reason]:
        return []

    def stops(self, entry: QueueEntry, ctx: Context) -> list[Reason]:
        return []

    def order_key(self, entry: QueueEntry, ctx: Context) -> tuple[int, str, tuple[str, ...]]:
        return 0, "", (entry.id,)


#: The cost of a form, the first key of the order of the display way (adr/0039 §8.3): map image, vector, raster.
_DISPLAY_COST = {
    DisplayKind.MAP_WMS: 0, DisplayKind.MAP_WMTS: 0, DisplayKind.MAP_OGCAPI: 0, DisplayKind.VECTOR: 1,
    DisplayKind.RASTER: 2, DisplayKind.TABLE: 3,
}


def _display_grant(entry: QueueEntry, ctx: Context) -> DisplayGrant:
    """The display tier of the candidate's licences, as the licence catalogue grades them today."""
    match = ctx.licences.match(entry.source_id, entry.publisher, entry.statements)
    classes = [ctx.licences.terms[ref].licence_class for ref in match.refs] if match.license is not None else []
    return display_grant(classes, ctx.display_rules)


class DisplayWay:
    """The display way (adr/0039 §3, A1 plan §4): a display tier for the candidate's licences and a file in a form a
    display profile recognises and the tier allows (K5 only map images). Its stops, the abort rules 2–17 of adr/0039
    §8.5, come with A2; a new host needs no confirmation (F10)."""

    way = Way.DISPLAY
    confirms_hosts = False
    overridable: frozenset[str] = frozenset()

    def _forms(self, entry: QueueEntry, ctx: Context) -> dict[str, DisplayKind]:
        """The formats of the candidate's files a display profile recognises and the tier allows, with their kind."""
        tier = _display_grant(entry, ctx).tier
        formats = {_format(check) or "" for check in entry.verify.get("files") or ()}
        return {
            fmt: kind for fmt in sorted(formats)
            if (kind := ctx.display_forms.get(fmt)) is not None and tier is not None and tier.allows(kind)
        }

    def _kinds(self, entry: QueueEntry, ctx: Context) -> list[DisplayKind]:
        kinds = set(self._forms(entry, ctx).values())
        return sorted(kinds, key=lambda kind: (_DISPLAY_COST[kind], kind.value))

    def blockers(self, entry: QueueEntry, ctx: Context) -> list[Reason]:
        grant = _display_grant(entry, ctx)
        if grant.tier is None:
            note = ("paid_offer is on: a licence of class K4 shows nothing" if grant.reason == "licence_switch"
                    else "no graded licence of a class that allows display")
            return [Reason("display_licence", "adr/0039 §7.2", note)]
        if not self._kinds(entry, ctx):
            return [Reason("display_form", "adr/0039 §8.2", f"no file in a form a display profile recognises for tier "
                                                            f"{grant.tier.value}")]
        return []

    def stops(self, entry: QueueEntry, ctx: Context) -> list[Reason]:
        """Abort rule 16 of adr/0039 §8.5: no recognised form has its probe yet. The other rules come with the probe
        in the harvest run (``discovery.display_run``), not from the files of a candidate."""
        forms = self._forms(entry, ctx)
        tasks = sorted({task for fmt in forms if (task := ctx.display_waiting.get(fmt)) is not None})
        if forms and all(fmt in ctx.display_waiting for fmt in forms):
            return [Reason("display_probe", "adr/0039 §8.5 rule 16",
                           f"the probe of its display profile comes with {', '.join(tasks)}")]
        return []

    def order_key(self, entry: QueueEntry, ctx: Context) -> tuple[int, str, tuple[str, ...]]:
        kinds = self._kinds(entry, ctx)
        cost = _DISPLAY_COST[kinds[0]] if kinds else len(_DISPLAY_COST)
        return cost, str(entry.category), (entry.decided_on, entry.first_proposed, entry.id)


#: The ways in their rank: data before picture before list (adr/0039 §3).
WAYS: tuple[WayRule, ...] = (FullWay(), DisplayWay(), ListedWay())


def _format(check: Mapping[str, Any]) -> str | None:
    found = check.get("format")
    return found.get("format") if isinstance(found, Mapping) else None


def _crs_known(entry: QueueEntry, check: Mapping[str, Any]) -> bool:
    """Whether the CRS of this file is known: from its TIFF header, or from the item asset with its address."""
    tiff = (check.get("format") or {}).get("tiff") or {}
    if tiff.get("epsg"):
        return True
    for item in entry.items:
        properties = item.get("properties") or {}
        for asset in (item.get("assets") or {}).values():
            if isinstance(asset, Mapping) and asset.get("href") == check.get("href"):
                if any(source.get(key) for source in (asset, properties) for key in ("proj:epsg", "proj:code")):
                    return True
    return False


def _verify_stops(entry: QueueEntry, ctx: Context) -> list[Reason]:
    """adr/0031 §9 case 9: no file, a file not passed, no 206, no format or no CRS; a STAC candidate without an item."""
    checks = list(entry.verify.get("files") or ())
    problems = []
    if not checks:
        problems.append("no file checked")
    for index, check in enumerate(checks, 1):
        if check.get("outcome") != "passed" or check.get("status") != 206:
            problems.append(f"file {index}: not passed with 206")
        if _format(check) in (None, "unknown", "html", "tiff_unread"):
            problems.append(f"file {index}: no format")
        elif not _crs_known(entry, check):
            problems.append(f"file {index}: no CRS")
    source = ctx.sources.get(entry.source_id)
    if source is not None and source.protocol is SourceProtocol.STAC_API and not entry.items:
        problems.append("no item")
    return [Reason("verify", "adr/0031 §9 case 9", "; ".join(problems))] if problems else []


def _host_stops(entry: QueueEntry, ctx: Context) -> list[Reason]:
    """adr/0031 §9 case 7: a host of the files in no full entry and not in ``hosts_confirmed``."""
    new = sorted(entry.file_hosts() - ctx.entry_hosts - ctx.steering.confirmed_hosts)
    return [Reason("host", "adr/0031 §9 case 7", f"new host {host}, confirm it in hosts_confirmed") for host in new]


def _host_notes(entry: QueueEntry, ctx: Context) -> list[str]:
    confirmed = sorted((entry.file_hosts() & ctx.steering.confirmed_hosts) - ctx.limited_hosts)
    return [f"hosts.yaml row missing for confirmed host {host} (M5-36)" for host in confirmed]


# --- Law: licence, account, source ------------------------------------------------------------------------------------


def _licence_stops(entry: QueueEntry, ctx: Context) -> list[Reason]:
    """adr/0031 §9 case 6 and Otto's rule of 28.11.2026: the block, the rule as of today, the statement of the probe."""
    rule = "adr/0031 §9 case 6"
    block = entry.licence.get("license")
    if not isinstance(block, Mapping) or not block or not entry.licence.get("license_rule"):
        return [Reason("licence_block", rule, "licence block empty or without license_rule")]
    found = []
    if entry.licence.get("legal_status") != "cleared":
        found.append(Reason("licence_status", rule, "legal_status is not cleared"))
    if entry.source_id not in ctx.sources:
        # Stopped as an unknown source already; no rule of the catalogue can grant it.
        return found + _probe_licence(entry, block)
    match = ctx.licences.match(entry.source_id, entry.publisher, entry.statements)
    if match.license is None or match.rule != entry.licence.get("license_rule"):
        found.append(Reason("licence_rule", rule, "the rule of the licence catalogue no longer gives this licence"))
    else:
        today = licence_document(match.license, entry.publisher)
        if differing := sorted(key for key in today if today[key] != block.get(key)):
            found.append(Reason("licence_rule", rule, f"licence block differs from its rule in {', '.join(differing)}"))
    found += _probe_licence(entry, block)
    return found


def _licence_links(links: object) -> list[Mapping[str, Any]]:
    return [link for link in links or () if isinstance(link, Mapping) and link.get("rel") == "license"]


def _probe_licence(entry: QueueEntry, block: Mapping[str, Any]) -> list[Reason]:
    """Where the licence the probe states differs from the block of the candidate file (V6 plan §5.2, F1 = 2).

    Read as STAC reads it: ``proprietary``, ``other`` and ``various`` name no licence but say "see the link
    ``rel=license``"; the link is the statement and must be the licence of the block. Such a word without any link to
    look at, an SPDX id other than the block's, another link, rule, flag or status holds the candidate.
    """
    rule = "Otto 28.11.2026 (adr/0031 §9 case 6, F1 = 2)"
    collection = entry.probe.get("collection") or {}
    stated: list[tuple[str, object, list[Mapping[str, Any]]]] = [
        ("collection", collection.get("license"), _licence_links(collection.get("links")))
    ]
    stated += [
        (f"item {index}", (item.get("properties") or {}).get("license"), _licence_links(item.get("links")))
        for index, item in enumerate(entry.items, 1)
    ]
    own = {normal_statement(u) for u in (block.get("url"), block.get("terms_url")) if isinstance(u, str) and u}
    found = []
    for where, value, links in stated:
        if isinstance(value, str) and value.strip():
            if value.strip().lower() in SEE_LINK:
                # An item without a link of its own points at the link of its collection.
                if not links and not (where != "collection" and stated[0][2]):
                    found.append(Reason("licence_probe", rule, f"{where} states {value.strip()} but links no licence"))
            elif value.strip().casefold() != str(block.get("spdx_id") or "").casefold():
                found.append(Reason("licence_probe", rule, f"{where} states licence {value.strip()}, the block "
                                    f"{block.get('spdx_id') or 'no SPDX id'}"))
        for link in links:
            href = link.get("href")
            if not isinstance(href, str) or normal_statement(href) not in own:
                found.append(Reason("licence_probe", rule, f"{where} links another licence than the block"))
    flags = collection.get("earthx:license_flags")
    if isinstance(flags, Mapping) and (differing := sorted(k for k in _COMPARED_FLAGS if flags.get(k) != block.get(k))):
        found.append(Reason("licence_probe", rule, f"licence of the probe differs in {', '.join(differing)}"))
    listing = collection.get("earthx:listing")
    if isinstance(listing, Mapping) and listing.get("license_rule") != entry.licence.get("license_rule"):
        found.append(Reason("licence_probe", rule, "the probe names another licence rule"))
    if "earthx:legal_status" in collection and collection.get("earthx:legal_status") != "cleared":
        found.append(Reason("licence_probe", rule, "the probe is not cleared"))
    return found


def _legal_stops(entry: QueueEntry, ctx: Context, forced: str | None) -> list[Reason]:
    found = []
    if entry.source_id not in ctx.sources:
        found.append(Reason("source", "adr/0031 §9 case 4", f"source {entry.source_id} is no source of sources/"))
    account = entry.verify.get("account")
    if account != "none" and forced != Way.LISTED.value:
        found.append(Reason("account", "adr/0031 §9 case 5", f"account {account}; listed only with way: listed"))
    return found + _licence_stops(entry, ctx)


# --- Decision ---------------------------------------------------------------------------------------------------------


def _removed(entry: QueueEntry, ctx: Context) -> Reason | None:
    rule = "adr/0031 §4.2"
    if entry.id in ctx.excluded:
        return Reason("open_pr", rule, "carried by an open onboarding pull request")
    if entry.takeover_key and entry.takeover_key in ctx.full_keys:
        return Reason("full_entry", rule, "a full entry takes over its listed row")
    if entry.proposed_id in ctx.taken_ids:
        return Reason("id_taken", rule, f"id {entry.proposed_id} is in datasets/ or retired.yaml")
    if entry.listed_state != "published":
        return Reason("not_visible", rule, f"its listed row is {entry.listed_state}")
    for line in ctx.blocked:
        if (
            (line.scope is BlockScope.ENTRY and (line.source_id, line.source_key) == (entry.source_id, entry.source_key))
            or (line.scope is BlockScope.PUBLISHER and (line.source_id, line.publisher) == (entry.source_id, entry.publisher))
            or (line.scope is BlockScope.SOURCE and line.source_id == entry.source_id)
            or (line.scope is BlockScope.HOST and line.host == _host(entry.source_url))
        ):
            return Reason("blocked", "adr/0033 §9", f"blocked.yaml, scope {line.scope.value}")
    return None


def decide(entry: QueueEntry, ctx: Context, ways: Sequence[WayRule] = WAYS) -> Decision:
    removed = _removed(entry, ctx)
    if removed is not None:
        steered = ("onboarding.yaml names it; the line can go",) if entry.id in ctx.steering.ids() else ()
        return Decision(entry, removed=removed, notes=steered)
    forced = ctx.steering.way.get(entry.id)
    notes = []
    if entry.onboarding.get("way"):
        notes.append("way in the candidate file is not followed; steer with onboarding.yaml")
    held: list[Reason] = []
    if (line := ctx.steering.held.get(entry.id)) is not None:
        held.append(Reason("hold", "onboarding.yaml", f"held by Otto since {line.since}: {line.reason}"))
    held += _legal_stops(entry, ctx, forced)
    blocked: list[Reason] = []
    pending: list[Reason] = []
    ranks = [rule.way.value for rule in ways]
    overridden: list[str] = []
    for rule in ways:
        if forced in ranks and ranks.index(rule.way.value) < ranks.index(forced):
            continue
        blockers = rule.blockers(entry, ctx)
        if forced == rule.way.value:
            overridden = sorted({b.code for b in blockers if b.code in rule.overridable})
            if rest := [b for b in blockers if b.code not in rule.overridable]:
                notes.append(f"way {forced} not possible: {', '.join(sorted({b.code for b in rest}))}")
            blockers = rest
        if blockers:
            blocked += blockers
            pending += rule.stops(entry, ctx) + (_host_stops(entry, ctx) if rule.confirms_hosts else [])
            continue
        stops = rule.stops(entry, ctx) + (_host_stops(entry, ctx) if rule.confirms_hosts else [])
        if rule.confirms_hosts:
            notes += _host_notes(entry, ctx)
        if rule.way.value == forced:
            over = f", over {', '.join(overridden)}" if overridden else ""
            blocked.append(Reason(f"way_{forced}", "onboarding.yaml", f"way {forced} set by Otto{over}"))
        return Decision(
            entry,
            way=rule.way,
            held=bool(held or stops),
            reasons=tuple(held + stops + blocked),
            also_pending=tuple(pending),
            notes=tuple(notes),
            order=rule.order_key(entry, ctx),
        )
    raise ValueError("the last way rule must take every candidate")


def _in_turn(decisions: list[Decision]) -> list[Decision]:
    """Per tier, the groups in turn (the group with the oldest candidate first), the oldest first in each group."""
    ordered = []
    for tier in sorted({d.order[0] for d in decisions}):
        groups: dict[str, list[Decision]] = defaultdict(list)
        for decision in sorted((d for d in decisions if d.order[0] == tier), key=lambda d: d.order[2]):
            groups[decision.order[1]].append(decision)
        queues = sorted(groups.values(), key=lambda group: group[0].order[2])
        while any(queues):
            for group in queues:
                if group:
                    ordered.append(group.pop(0))
    return ordered


def order(decisions: Sequence[Decision], ctx: Context, ways: Sequence[WayRule] = WAYS) -> list[Decision]:
    """Every decision with the position of the candidates that may go: ``pin``, then the ways by rank, each in turn."""
    ready = [d for d in decisions if d.way not in (None, Way.LISTED) and not d.held and d.removed is None]
    by_id = {d.entry.id: d for d in ready}
    first = [by_id.pop(i) for i in ctx.steering.pin if i in by_id]
    rest = []
    for rule in ways:
        rest += _in_turn([d for d in by_id.values() if d.way is rule.way])
    positions = {d.entry.id: index for index, d in enumerate(first + rest, 1)}
    pinned = set(ctx.steering.pin)
    result = []
    for decision in decisions:
        position = positions.get(decision.entry.id)
        notes = decision.notes
        if position is None and decision.entry.id in pinned and decision.removed is None:
            notes = (*notes, "pinned, but it does not go")
        result.append(replace(decision, position=position, notes=notes))
    return result


# --- Reading ----------------------------------------------------------------------------------------------------------


_TEXT = (str, type(None))
_MAP = (Mapping, type(None))
_LIST = (list, type(None))
#: The fields the queue reads, by path, and the kinds each may have (``*`` stands for every element of a list).
_SHAPE: tuple[tuple[str, tuple[type, ...]], ...] = (
    ("listed_id", (str,)), ("source_id", (str,)), ("source_key", (str,)), ("proposed_id", (str,)),
    ("listed_state", (str,)), ("first_proposed", _TEXT), ("harvested", (Mapping,)), ("harvested.title", _TEXT),
    ("harvested.publisher", _TEXT), ("harvested.source_url", _TEXT), ("harvested.licence_statements", _LIST),
    ("harvested.licence_statements.*", (str,)), ("takeover", _MAP), ("takeover.key", _TEXT), ("licence", (Mapping,)),
    ("licence.license", _MAP), ("licence.license_rule", _TEXT), ("licence.legal_status", _TEXT),
    ("licence.decided_on", _TEXT), ("verify", (Mapping,)), ("verify.files", _LIST), ("verify.files.*", (Mapping,)),
    ("verify.files.*.href", _TEXT), ("verify.files.*.final_host", _TEXT), ("verify.files.*.format", _MAP),
    ("verify.files.*.format.format", _TEXT), ("verify.files.*.format.tiff", _MAP), ("onboarding", _MAP),
    ("onboarding.profile", _TEXT), ("probe.collection", (Mapping,)), ("probe.collection.earthx:category", _TEXT),
    ("probe.collection.links", _LIST), ("probe.collection.links.*", (Mapping,)),
    ("probe.collection.earthx:license_flags", _MAP), ("probe.collection.earthx:listing", _MAP),
    ("probe.items", _LIST), ("probe.items.*", (Mapping,)), ("probe.items.*.properties", _MAP),
    ("probe.items.*.links", _LIST), ("probe.items.*.links.*", (Mapping,)), ("probe.items.*.assets", _MAP),
)


def _values(data: object, parts: list[str]) -> list[object]:
    """The values at a path below ``data``; nothing where a part above is absent or ``None``."""
    if not parts:
        return [data]
    head, rest = parts[0], parts[1:]
    if head == "*":
        return [v for element in data for v in _values(element, rest)] if isinstance(data, list) else []
    if isinstance(data, Mapping) and data.get(head) is not None:
        return _values(data[head], rest)
    if isinstance(data, Mapping) and not rest:
        return [data.get(head)]
    return []


def _wrong_field(document: Mapping[str, Any]) -> str | None:
    """The first path of :data:`_SHAPE` whose value has another kind, ``None`` where all fit."""
    for path, kinds in _SHAPE:
        if any(not isinstance(value, kinds) for value in _values(document, path.split("."))):
            return path
    for item in _values(document, "probe.items.*.assets".split(".")):
        if isinstance(item, Mapping) and any(not isinstance(asset, Mapping) for asset in item.values()):
            return "probe.items.*.assets"
    return None


def read_candidate(path: Path) -> QueueEntry:
    """One candidate from its YAML file and the probe beside it; :class:`EntryFileError` where either is unreadable or
    a field the queue reads has the wrong kind, so that one spoilt file never stops the queue (V6 plan §7.1)."""
    data = read_yaml(path)
    probe_path = path.with_name(path.name.removesuffix(".yaml") + ".probe.json")
    try:
        probe = json.loads(probe_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        raise EntryFileError(f"{probe_path.name}: missing or not readable as JSON") from None
    if not isinstance(data, Mapping) or not isinstance(probe, Mapping):
        raise EntryFileError(f"{path.name}: a candidate and its probe are mappings")
    if (wrong := _wrong_field({**data, "probe": probe})) is not None:
        raise EntryFileError(f"{path.name}: {wrong} is missing or of the wrong kind")
    harvested = data["harvested"]
    entry = QueueEntry(
        id=data["listed_id"],
        source_id=data["source_id"],
        source_key=data["source_key"],
        publisher=harvested.get("publisher"),
        title=harvested.get("title") or "",
        proposed_id=data["proposed_id"],
        listed_state=data["listed_state"],
        first_proposed=data.get("first_proposed") or "",
        takeover_key=(data.get("takeover") or {}).get("key"),
        source_url=harvested.get("source_url"),
        licence=data["licence"],
        statements=tuple(harvested.get("licence_statements") or ()),
        verify=data["verify"],
        probe=probe,
        onboarding=data.get("onboarding") or {},
    )
    if path.name != f"{entry.id}.yaml":
        raise EntryFileError(f"{path.name}: the file of a candidate is named <listed id>.yaml")
    return entry


def read_candidates(directory: Path) -> tuple[list[QueueEntry], list[str]]:
    """The candidates of every ``<source>/`` under ``directory``, and the names of the files that cannot be read."""
    entries, unreadable = [], []
    if not directory.is_dir():
        return entries, unreadable
    for path in sorted(directory.glob("*/*.yaml")):
        try:
            entries.append(read_candidate(path))
        except EntryFileError:
            unreadable.append(f"{path.parent.name}/{path.name}")
    return entries, unreadable


def _full_keys(registry: DatasetRegistry) -> frozenset[str]:
    """The keys full entries take over listed rows by (as ``discovery.report``): STAC collection, DOI, listing."""
    keys = {f"also:{listing}" for listing in registry.listings}
    for config in registry:
        collection_id = getattr(config.source, "source_collection_id", None)
        endpoint = getattr(config.source, "endpoint", None)
        if collection_id and endpoint and (host := _host(endpoint)):
            keys.add(f"coll:{host}/{collection_id}")
        if name := doi_name(config.doi):
            keys.add(f"doi:{name.lower()}")
    return frozenset(keys)


def load_context(catalog: Path, *, today: date, excluded: Iterable[str] = ()) -> Context:
    """The context of one ``catalog/`` folder; :class:`EntryFileError` or :class:`ConfigError` where a file is wrong."""
    registry = read_registry(catalog)
    sources = read_sources(catalog / "sources")
    display_profiles = read_display_profiles(catalog / "profiles" / "display")
    entry_hosts, endpoints = set(), set()
    for config in registry:
        endpoint = getattr(config.source, "endpoint", None)
        if endpoint and (host := _host(endpoint)):
            entry_hosts.add(host)
            if config.source.adapter in DIALECTS:
                endpoints.add(_endpoint(endpoint))
        entry_hosts.update(h.lower() for h in getattr(config.source, "asset_hosts", ()) or ())
    return Context(
        steering=load_steering(catalog / "onboarding.yaml", today=today),
        sources=sources,
        licences=load_licences(sources, catalog / "licenses"),
        profiles=read_profiles(catalog / "profiles"),
        blocked=load_blocked(catalog / "blocked.yaml"),
        full_keys=_full_keys(registry),
        taken_ids=frozenset(c.dataset_id for c in registry) | frozenset(r.dataset_id for r in registry.retired),
        entry_hosts=frozenset(entry_hosts),
        limited_hosts=frozenset(registry.host_limits),
        adapter_endpoints=frozenset(endpoints),
        excluded=frozenset(excluded),
        display_rules=read_display_rules(catalog / "display_rules.yaml"),
        display_forms={fmt: p.kind for p in display_profiles.values() for fmt in p.sniffed},
        display_waiting={fmt: p.probe_from for p in display_profiles.values() for fmt in p.sniffed
                         if p.name not in PROBES},
    )


# --- The queue --------------------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Queue:
    decisions: tuple[Decision, ...]
    unreadable: tuple[str, ...]
    stale: tuple[str, ...]

    def section(self, name: str) -> list[Decision]:
        if name == "go":
            return sorted((d for d in self.decisions if d.position is not None), key=lambda d: d.position or 0)
        if name == "held":
            return [d for d in self.decisions if d.removed is None and d.held]
        if name == "listed":
            return [d for d in self.decisions if d.removed is None and not d.held and d.way is Way.LISTED]
        if name == "removed":
            return [d for d in self.decisions if d.removed is not None]
        raise ValueError(f"no section {name}")

    def summary(self) -> dict[str, Any]:
        live = [d for d in self.decisions if d.removed is None]
        reasons: Counter[str] = Counter(code for d in live for code in sorted({r.code for r in d.reasons}))
        adapter: Counter[str] = Counter(d.entry.source_id for d in live if any(r.code == "adapter" for r in d.reasons))
        formats: Counter[str] = Counter(
            fmt for d in live if any(r.code == "format" for r in d.reasons)
            for fmt in sorted({_format(c) or "none" for c in d.entry.verify.get("files") or ()} - FULL_FORMATS)
        )
        return {
            "candidates": len(self.decisions) + len(self.unreadable),
            "go": len(self.section("go")),
            "held": len(self.section("held")),
            "listed": len(self.section("listed")),
            "removed": len(self.section("removed")) + len(self.unreadable),
            "reasons": dict(sorted(reasons.items())),
            "waiting_for_an_adapter": dict(sorted(adapter.items())),
            "waiting_for_a_format": dict(sorted(formats.items())),
        }

    def document(self) -> dict[str, Any]:
        return {
            "summary": self.summary(),
            **{name: [d.document() for d in self.section(name)] for name in ("go", "held", "listed", "removed")},
            "unreadable": list(self.unreadable),
            "stale_steering": list(self.stale),
        }


def build_queue(entries: Sequence[QueueEntry], ctx: Context, *, unreadable: Sequence[str] = (),
                ways: Sequence[WayRule] = WAYS) -> Queue:
    staying = [e for e in entries if _removed(e, ctx) is None]
    series: dict[str, str] = {e.id: series_key(e) for e in staying}
    counts = Counter(series.values())
    ctx = replace(ctx, series={i: key for i, key in series.items() if counts[key] > 1})
    decisions = order([decide(e, ctx, ways) for e in sorted(entries, key=lambda e: e.id)], ctx, ways)
    stale = sorted(ctx.steering.ids() - {e.id for e in entries})
    return Queue(tuple(decisions), tuple(unreadable), tuple(stale))


def text(queue: Queue) -> str:
    """The queue for people: the candidates that go in their order, then held, listed and removed, then the counts."""
    summary = queue.summary()
    lines = [f"Onboarding queue: {summary['candidates']} candidates"]
    titles = {"go": "to go, in this order", "held": "held", "listed": "listed", "removed": "removed"}
    for name, title in titles.items():
        section = queue.section(name)
        lines += ["", f"{title}: {len(section)}"]
        for d in section:
            head = f"  {d.position:>3}. " if d.position is not None else "  - "
            profile = _profile_name(d.entry) or "-"
            way = f", way {d.way.value}" if name == "go" and d.way is not None else ""
            lines.append(f"{head}{d.entry.id} -> {d.entry.proposed_id} [{d.entry.source_id}{way}, profile {profile}]")
            for reason in [*(r for r in [d.removed] if r), *d.reasons]:
                lines.append(f"        {reason.code}: {reason.note}")
            for reason in d.also_pending:
                lines.append(f"        also pending, {reason.code}: {reason.note}")
            lines += [f"        note: {note}" for note in d.notes]
    if queue.unreadable:
        lines += ["", "unreadable candidate files: " + ", ".join(queue.unreadable)]
    if queue.stale:
        lines += ["", "stale steering (no candidate of that id): " + ", ".join(queue.stale)]
    lines += ["", "summary"]
    lines += [f"  {key}: {summary[key]}" for key in ("go", "held", "listed", "removed")]
    lines.append("  reasons:")
    lines += [f"    {name}: {count}" for name, count in summary["reasons"].items()]
    for key in ("waiting_for_an_adapter", "waiting_for_a_format"):
        lines.append(f"  {key.replace('_', ' ')}: {sum(summary[key].values())}")
        lines += [f"    {name}: {count}" for name, count in summary[key].items()]
    return "\n".join(lines) + "\n"


def _parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m earthx.discovery.queue", description=__doc__.splitlines()[0])
    parser.add_argument("--json", action="store_true", help="print JSON for the onboarding run instead of text")
    parser.add_argument("--exclude", nargs="*", default=[], metavar="ID",
                        help="listed ids an open onboarding pull request carries")
    parser.add_argument("--catalog", type=Path, default=CATALOG_DIR, help="the catalog/ folder to read")
    parser.add_argument("--day", type=date.fromisoformat, default=None, help="the day of the checks (default: today)")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(sys.argv[1:] if argv is None else argv)
    try:
        ctx = load_context(args.catalog, today=args.day or date.today(), excluded=args.exclude)
    except (EntryFileError, ConfigError) as error:
        print(f"queue failed: {error}", file=sys.stderr)
        return 1
    entries, unreadable = read_candidates(args.catalog / "candidates")
    queue = build_queue(entries, ctx, unreadable=unreadable)
    if args.json:
        print(json.dumps(queue.document(), ensure_ascii=False, indent=1))
    else:
        print(text(queue), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
