"""The count ``a24-typen`` (A24, docs/plans/anzeige/a24-typwahl-wfs.md §3): what the feature services look like whose
probe ended in ``type_ambiguous``, and which key of their entries would name one type.

``python -m earthx.discovery.type_survey --max-services 40 --json /run/typen.json`` in the container of the worker. It
reads the entries whose check of a vector service ended in ``type_ambiguous`` (read-only connection), groups them by
service (the address of its capabilities), takes at most one service per host, the one with the most such entries, and
asks each for its capabilities only: through ``gateway`` as the probe of the step does (robots.txt, the turn of host and
address, the limits of ``hosts.yaml``, at most ``probe.max_bytes``), within a budget of time. It writes nothing to
Postgres.

The output names hosts, codes and numbers: never an address, a type name, a title, a keyword or an id.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import re
import sys
import time
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import psycopg

from earthx.catalog.datasets import registry
from earthx.catalog.display_profiles import format_token, recognise
from earthx.catalog.hosts import HostLimit
from earthx.catalog.listed import BlockScope, load_blocked
from earthx.catalog.registry import ConfigError
from earthx.discovery.display_fetch import Unanswered, labelled
from earthx.discovery.display_queue import _open
from earthx.discovery.display_run import OpenGateway, display_policy, gateway_fetch
from earthx.discovery.feature_capabilities import (
    JSON_ACCEPT,
    TypeKeys,
    _chosen,
    _size,
    _Type,
    loose,
    oapif_start,
    service_kind,
    uuids,
    wfs_capabilities_url,
)
from earthx.discovery.map_capabilities import _href, _key, _kid, _kids, _local, _parse, _text
from earthx.discovery.vector_service_trial_probe import PROFILE
from earthx.gateway import Gateway, GatewayError, host_of, user_agent_from_env
from earthx.logging import configure_logging

__all__ = ["RULES", "UUID_WAYS", "Entry", "Offer", "Service", "TypeInfo", "ambiguous_entries", "chosen_by", "describe",
           "entry_counts", "main", "match_entry", "pick_services", "read_offer", "resource_title_kind", "service_of",
           "shared", "survey", "totals", "type_pattern"]

MAX_SERVICES = 60
#: Capabilities asked at the same time, each of another host; the gateway keeps the turn of each host and address.
BATCH = 5

_XPLAN = re.compile(r"(?:BP|FP|SO|RP|LP)_[A-Za-z]")
_INSPIRE = re.compile(r"https?://inspire\.(?:jrc\.)?ec\.europa\.eu/schemas/([^/]{1,20})/", re.IGNORECASE)
#: The short names of the INSPIRE application schemas that name a theme; any other counts as ``other`` (never the text of
#: a foreign namespace).
_THEMES = frozenset(
    "ad af ac-mf am au base bio br bu-base bu-core2d bu-core3d cp ef el-bas el-cov el-tin el-vec er-b er-c ge-core gg gn "
    "hb hh hy hy-n hy-p lc lcr lcv lu elu plu mr-core nz-core of oi pd pf ps sd so sr su-grid su-vector tn tn-a tn-c "
    "tn-ra tn-ro tn-w us-emf us-govserv us-net-common".split()
)
_XMLNS = re.compile(rb"""xmlns:([A-Za-z_][\w.\-]{0,40})\s*=\s*["']([^"'<>]{1,300})["']""")
#: Words of a resource title that only name the kind of access, not the data (``generic``).
_GENERIC = frozenset(
    "wfs web feature features service services dienst dienste download downloaddienst downloadservice ogc inspire api "
    "daten data geodaten geodatendienst geodienst zugang access link url version format gml xml json geojson "
    "capabilities getcapabilities getfeature request rest der die das des für und and of the zum zur über via als im "
    "in".split()
)


@dataclass(frozen=True, slots=True)
class TypeInfo:
    """One feature type or collection: its name (with prefix), title, keywords and metadata links."""

    name: str
    title: str | None = None
    keywords: tuple[str, ...] = ()
    metadata: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Offer:
    """What the capabilities say: the types, the namespaces by prefix, the INSPIRE data set ids, and whether a filter
    on a property (``PropertyIsEqualTo``) or by id may be sent (``None``: the capabilities cannot tell)."""

    version: str
    types: tuple[TypeInfo, ...]
    namespaces: Mapping[str, str] = field(default_factory=dict)
    datasets: tuple[str, ...] = ()
    filter_equal: bool | None = None
    resource_id: bool | None = None


@dataclass(frozen=True, slots=True)
class Entry:
    """What an entry offers to name its type: title, keywords, the title of its resource, its DCAT identifier and the
    links whose UUIDs may be the id of its metadata."""

    title: str
    keywords: tuple[str, ...] = ()
    resource_title: str | None = None
    identifier: str | None = None
    links: tuple[str, ...] = ()


@dataclass(slots=True)
class Service:
    """A service of ``type_ambiguous`` entries; ``url`` (its capabilities) stays in this process."""

    host: str
    kind: str
    url: str
    entries: list[Entry] = field(default_factory=list)
    shared_by: int = 0


def _local_name(name: str) -> str:
    return name.rsplit(":", 1)[-1]


def _bool(text: str | None) -> bool:
    return (text or "").strip().upper() == "TRUE"


def _read_wfs(body: bytes) -> Offer | str:
    root = _parse(body)
    if root is None or _local(root.tag) != "WFS_Capabilities":
        return "capabilities_invalid"
    types = []
    for element in _kids(_kid(root, "FeatureTypeList"), "FeatureType"):
        if not (name := _text(element, "Name")):
            continue
        keywords = tuple(word for group in _kids(element, "Keywords") for item in _kids(group, "Keyword")
                         if (word := _text(item)))
        metadata = tuple(link for item in _kids(element, "MetadataURL") if (link := _href(item) or _text(item)))
        types.append(TypeInfo(name, _text(element, "Title"), keywords, metadata))
    if not types:
        return "type_missing"
    namespaces = {prefix.decode(): uri.decode("utf-8", "replace") for prefix, uri in _XMLNS.findall(body)}
    datasets = tuple(code for element in root.iter() if _local(element.tag) == "SpatialDataSetIdentifier"
                     if (code := _text(element, "Code")))
    found = next((element for element in root.iter() if _local(element.tag) == "Filter_Capabilities"), None)
    operators = {(item.get("name") or _text(item) or "").strip() for item in (found.iter() if found is not None else ())
                 if _local(item.tag) == "ComparisonOperator"}
    conformance = {item.get("name") or "": _text(item, "DefaultValue")
                   for item in _kids(_kid(found, "Conformance"), "Constraint")}
    equal = bool(operators & {"PropertyIsEqualTo", "EqualTo"}) or any(
        _bool(conformance.get(name)) for name in ("ImplementsMinStandardFilter", "ImplementsStandardFilter"))
    by_id = _bool(conformance.get("ImplementsResourceId")) or _kid(found, "Id_Capabilities") is not None
    version = (root.get("version") or "").strip()
    return Offer(version if re.fullmatch(r"[0-9.]{1,8}", version) else "other", tuple(types), namespaces, datasets,
                 equal, by_id)


def _read_oapif(body: bytes) -> Offer | str:
    try:
        document = json.loads(body)
    except (ValueError, UnicodeDecodeError, RecursionError):
        return "capabilities_invalid"
    listed = document.get("collections") if isinstance(document, dict) else None
    if not isinstance(listed, list):
        return "capabilities_invalid"
    types = []
    for item in listed:
        if not isinstance(item, dict) or str(item.get("itemType") or "feature") != "feature" or not item.get("id"):
            continue
        words = item.get("keywords")
        links = item.get("links")
        types.append(TypeInfo(
            str(item["id"]), item.get("title") if isinstance(item.get("title"), str) else None,
            tuple(word for word in words if isinstance(word, str)) if isinstance(words, list) else (),
            tuple(str(link["href"]) for link in links if isinstance(link, dict) and isinstance(link.get("href"), str)
                  and link.get("rel") in ("describedby", "metadata")) if isinstance(links, list) else (),
        ))
    return Offer("oapif", tuple(types)) if types else "type_missing"


def read_offer(body: bytes, kind: str) -> Offer | str:
    """The offer of a WFS (``kind`` ``wfs``) or of the list of collections of OGC API Features, or a code:
    ``capabilities_invalid``, ``type_missing``."""
    return _read_oapif(body) if kind == "oapif" else _read_wfs(body)


def type_pattern(offer: Offer) -> dict[str, Any]:
    """The pattern of the type names: ``xplan`` (most types are XPlanGML classes ``BP_``, ``FP_``, ``SO_``, ``RP_``,
    ``LP_`` or in an XPlan namespace), ``inspire`` (most in an INSPIRE application schema), ``one_namespace`` (all under
    one prefix, as a portal that serves a type per layer), else ``mixed``; with the numbers behind it and the INSPIRE
    themes as their codes."""
    namespaces = [offer.namespaces.get(t.name.split(":", 1)[0], "") if ":" in t.name else "" for t in offer.types]
    xplan = [t for t, uri in zip(offer.types, namespaces, strict=True)
             if _XPLAN.match(_local_name(t.name)) or "xplan" in uri.lower()]
    themes = [found.group(1).lower() for uri in namespaces if (found := _INSPIRE.match(uri))]
    prefixes = {t.name.split(":", 1)[0] for t in offer.types if ":" in t.name}
    count = len(offer.types)
    pattern = ("xplan" if 2 * len(xplan) >= count else "inspire" if 2 * len(themes) >= count
               else "no_prefix" if not prefixes else "one_namespace" if len(prefixes) == 1 else "mixed")
    return {"pattern": pattern, "xplan_types": len(xplan),
            "xplan_plans": sum(_local_name(t.name).endswith("_Plan") for t in xplan),
            "inspire_types": len(themes),
            "inspire_themes": sorted({theme if theme in _THEMES else "other" for theme in themes}),
            "prefixes": len(prefixes)}


def _names(item: TypeInfo) -> set[str]:
    return {key for key in (_key(_local_name(item.name)), _key(item.title)) if key}


def _part(entry: Entry, item: TypeInfo) -> bool:
    title = loose(entry.title)
    names = [name for name in (loose(_local_name(item.name)), loose(item.title)) if len(name) >= 5]
    return len(title) >= 5 and any(name in title or title in name for name in names)


def _identifier(entry: Entry, item: TypeInfo) -> bool:
    wanted = loose(entry.identifier)
    return len(wanted) >= 8 and any(wanted in loose(text) for text in (*item.metadata, item.name, item.title))


#: The UUID of the count of 19.12.2026: hyphens anywhere or not, and no bound, so also 32 digits of a longer hash. Only to
#: compare with that count (``uuid_1912``); every rule that chooses takes the bounded UUID of ``feature_capabilities``.
_UUID_1912 = re.compile(r"[0-9a-f]{8}-?[0-9a-f]{4}-?[0-9a-f]{4}-?[0-9a-f]{4}-?[0-9a-f]{12}", re.IGNORECASE)


def _uuids_1912(texts: Iterable[str | None]) -> set[str]:
    return {found.group(0).replace("-", "").lower() for text in texts if text for found in _UUID_1912.finditer(text)}


#: The keys of an entry that may name its type, in the order a rule would try them; each says whether ``item`` matches.
#: ``resource_title`` is the rule of the probe before A24. After ``title_part`` only for the decision on F8 (A24 §6.4):
#: ``uuid_1912`` the rule ``uuid`` exactly as on 19.12.2026, ``uuid_metadata`` the way the probe takes (UUIDs of
#: identifier, landing page and source page in ``MetadataURL`` alone), ``uuid_identifier`` that of PR 2 before F8 (the
#: identifier alone).
RULES: dict[str, Callable[[Entry, TypeInfo], bool]] = {
    "uuid": lambda e, t: bool(uuids((e.identifier, *e.links)) & uuids((*t.metadata, t.name, t.title, *t.keywords))),
    "identifier": _identifier,
    "resource_title": lambda e, t: bool(_key(e.resource_title)) and _key(e.resource_title) in _names(t),
    "entry_title": lambda e, t: _key(e.title) in _names(t),
    "keyword": lambda e, t: bool({_key(word) for word in e.keywords} & _names(t)),
    "title_part": _part,
    "uuid_1912": lambda e, t: bool(_uuids_1912((e.identifier, *e.links))
                                   & _uuids_1912((*t.metadata, t.name, t.title, *t.keywords))),
    "uuid_metadata": lambda e, t: bool(uuids((e.identifier, *e.links)) & uuids(t.metadata)),
    "uuid_identifier": lambda e, t: bool(uuids((e.identifier,)) & uuids(t.metadata)),
}
#: The rules that may be ``first_one``: those a probe would try, not the comparisons for F8.
_FIRST = ("uuid", "identifier", "resource_title", "entry_title", "keyword", "title_part")
#: The ways of ``uuid`` counted apart for F8 (A24 §6.4).
UUID_WAYS = ("uuid", "uuid_1912", "uuid_metadata", "uuid_identifier")


def chosen_by(entry: Entry, offer: Offer) -> str:
    """What the probe of the step chooses for ``entry`` (``feature_capabilities._chosen`` without a type in the
    address): the rule, else ``type_ambiguous``."""
    keys = TypeKeys(entry.resource_title, entry.title or None, entry.keywords, entry.identifier, entry.links)
    found = _chosen([_Type(t.name, t.title, t.metadata) for t in offer.types], None, keys)
    return found[1] if isinstance(found, tuple) else str(found)


def match_entry(entry: Entry, offer: Offer) -> dict[str, str]:
    """Per rule ``one``, ``many`` or ``none`` types that match ``entry``; ``first_one`` the first rule with one."""
    found = {}
    for name, rule in RULES.items():
        hits = sum(rule(entry, item) for item in offer.types)
        found[name] = "one" if hits == 1 else "many" if hits else "none"
    found["first_one"] = next((name for name in _FIRST if found[name] == "one"), "none")
    found["chosen"] = chosen_by(entry, offer)
    return found


def resource_title_kind(title: str | None) -> str:
    """``none``, ``generic`` (only words of access such as ``WFS``, ``Download-Dienst``) or ``specific``."""
    words = re.findall(r"[^\W\d_]+", (title or "").casefold())
    if not words:
        return "none"
    return "generic" if all(word in _GENERIC for word in words) else "specific"


def describe(service: Service, offer: Offer | str) -> dict[str, Any]:
    """A service as host, kind, code and numbers; nothing that names it, its types or its entries."""
    titles = Counter(resource_title_kind(entry.resource_title) for entry in service.entries)
    row: dict[str, Any] = {"host": service.host, "service": service.kind, "entries_ambiguous": len(service.entries),
                           "entries_on_service": service.shared_by, "resource_title": dict(sorted(titles.items()))}
    if isinstance(offer, str):
        return {**row, "code": offer}
    metadata = {link for item in offer.types for link in item.metadata}
    matches = [match_entry(entry, offer) for entry in service.entries]
    ids = (uuids(offer.datasets) | {loose(code) for code in offer.datasets}) - {""}
    listed = sum(bool(ids & (uuids((entry.identifier, *entry.links)) | {loose(entry.identifier)})) for entry in
                 service.entries)
    return {
        **row, "code": "ok", "version": offer.version, "types": len(offer.types), "size": _size(len(offer.types)),
        **type_pattern(offer),
        "types_with_title": sum(bool(t.title) for t in offer.types),
        "types_with_keywords": sum(bool(t.keywords) for t in offer.types),
        "types_with_metadata": sum(bool(t.metadata) for t in offer.types),
        "metadata_links": "0" if not metadata else "1" if len(metadata) == 1 else "many",
        "datasets": len(offer.datasets), "entries_in_datasets": listed,
        "filter_equal": offer.filter_equal, "resource_id": offer.resource_id,
        "rules": {name: dict(sorted(Counter(m[name] for m in matches).items())) for name in RULES},
        "first_one": dict(sorted(Counter(m["first_one"] for m in matches).items())),
        "chosen": dict(sorted(Counter(m["chosen"] for m in matches).items())),
    }


# --- the database ----------------------------------------------------------------------------------------------------

_AMBIGUOUS = """
SELECT c.host, e.content -> 'earthx:distributions', e.content ->> 'title', e.content -> 'keywords',
       e.content -> 'earthx:listing' ->> 'source_url', s.extracted ->> 'identifier', s.extracted ->> 'landing_url'
FROM public.earthx_display_check c
JOIN public.earthx_listed_entry e ON e.dataset_id = c.dataset_id AND e.state = 'published'
LEFT JOIN public.earthx_record_state s ON s.source_id = e.source_id AND s.source_key = e.source_key
WHERE c.art = 'vector' AND c.profile = 'vector-service' AND c.reason = 'type_ambiguous'
ORDER BY e.dataset_id
"""
#: The same entries on some hosts only (the trial of A24, :func:`ambiguous_entries`).
_AMBIGUOUS_ON = """
SELECT c.host, e.content -> 'earthx:distributions', e.content ->> 'title', e.content -> 'keywords',
       e.content -> 'earthx:listing' ->> 'source_url', s.extracted ->> 'identifier', s.extracted ->> 'landing_url'
FROM public.earthx_display_check c
JOIN public.earthx_listed_entry e ON e.dataset_id = c.dataset_id AND e.state = 'published'
LEFT JOIN public.earthx_record_state s ON s.source_id = e.source_id AND s.source_key = e.source_key
WHERE c.art = 'vector' AND c.profile = 'vector-service' AND c.reason = 'type_ambiguous' AND c.host = ANY(%(hosts)s)
ORDER BY e.dataset_id
"""
# Every published entry that may have a feature service; `recognise` decides in Python, as the queue does.
_SERVICES = """
SELECT e.dataset_id, e.source_id, e.content -> 'earthx:distributions'
FROM public.earthx_listed_entry e
WHERE e.state = 'published' AND jsonb_typeof(e.content -> 'earthx:distributions') = 'array'
  AND (e.content -> 'earthx:distributions')::text ~* '(wfs|ogc ?api|features)'
"""
_PROFILES = {PROFILE.name: PROFILE}


def service_of(
    distributions: object, blocked: frozenset[str] = frozenset(), probed: str | None = None
) -> tuple[str, str, str, Mapping[str, Any]] | None:
    """Host, kind and capabilities of the first feature service of an entry the queue could take: ``https``, without
    user, password or key (abort rule 2), not on a host of ``blocked.yaml`` and, where ``probed`` names it, on the host
    of the check."""
    for resource in distributions if isinstance(distributions, list) else ():
        if not isinstance(resource, dict) or recognise(resource, _PROFILES) is None or not _open(resource):
            continue
        href = str(resource.get("href") or "").strip()
        try:
            host = host_of(href)
        except (GatewayError, ValueError):
            continue
        if not href.lower().startswith("https://") or host in blocked or (probed is not None and host != probed):
            continue
        kind = service_kind(href, format_token(resource.get("format")))
        return host, kind, oapif_start(href)[1] if kind == "oapif" else wfs_capabilities_url(href), resource
    return None


def _texts(value: object) -> tuple[str, ...]:
    return tuple(item for item in value if isinstance(item, str)) if isinstance(value, list) else ()


def pick_services(
    rows: Iterable[Sequence[Any]], shared_by: Mapping[str, int], count: int, blocked: frozenset[str] = frozenset()
) -> tuple[list[Service], int]:
    """At most ``count`` services of the ``type_ambiguous`` entries, one per host (the one with the most entries), the
    hosts with the most entries first; and how many entries there were."""
    services = _by_service(rows, shared_by, blocked)
    total = sum(len(service.entries) for service in services.values())
    best: dict[str, Service] = {}
    for service in sorted(services.values(), key=lambda s: (-len(s.entries), s.url)):
        best.setdefault(service.host, service)
    ordered = sorted(best.values(), key=lambda s: (-len(s.entries), s.host))
    return ordered[:count], total


def _by_service(
    rows: Iterable[Sequence[Any]], shared_by: Mapping[str, int], blocked: frozenset[str]
) -> dict[str, Service]:
    """The ``type_ambiguous`` entries by the capabilities address of their service, with identifier, source page and
    landing page."""
    services: dict[str, Service] = {}
    for probed, distributions, title, keywords, source_url, identifier, landing in rows:
        found = service_of(distributions, blocked, probed)
        if found is None:
            continue
        host, kind, url, resource = found
        service = services.setdefault(url, Service(host, kind, url, shared_by=shared_by.get(url, 0)))
        links = tuple(link for link in (source_url, landing) if isinstance(link, str))
        resource_title = resource.get("title") if isinstance(resource.get("title"), str) else None
        service.entries.append(Entry(str(title or ""), _texts(keywords), resource_title, identifier, links))
    return services


def ambiguous_entries(conn: psycopg.Connection, hosts: Iterable[str]) -> dict[str, tuple[Entry, ...]]:
    """Per capabilities address on ``hosts`` the entries whose vector service was ``type_ambiguous``, read as the count
    reads them (A24 §6.4): the trial judges the same entries with the same keys."""
    wanted = sorted(set(hosts))
    if not wanted:
        return {}
    rows = conn.execute(_AMBIGUOUS_ON, {"hosts": wanted}).fetchall()
    return {url: tuple(service.entries) for url, service in _by_service(rows, {}, frozenset()).items()}


def entry_counts(body: bytes, kind: str, entries: Sequence[Entry]) -> dict[str, Any]:
    """For the capabilities ``body`` of a service and its ``entries``: per entry what the probe chooses (``chosen``,
    :func:`chosen_by`) and how many entries each way of :data:`UUID_WAYS` names exactly one type; or the code of the
    capabilities. Numbers only."""
    offer = read_offer(body, kind)
    if isinstance(offer, str):
        return {"entries": len(entries), "code": offer}
    matches = [match_entry(entry, offer) for entry in entries]
    return {"entries": len(entries), "code": "ok",
            "chosen": dict(sorted(Counter(m["chosen"] for m in matches).items())),
            "uuid_one": {name: sum(m[name] == "one" for m in matches) for name in UUID_WAYS}}


def _bucket(size: int) -> str:
    return "1" if size == 1 else "2-5" if size <= 5 else "6-20" if size <= 20 else "21-100" if size <= 100 else ">100"


def shared(
    rows: Iterable[Sequence[Any]], blocked: frozenset[str] = frozenset()
) -> tuple[dict[str, int], dict[str, dict[str, dict[str, int]]]]:
    """Per capabilities address the entries on it; and per source (and ``all``) the services and entries by how many
    entries share a service (one service, many entries)."""
    entries: dict[str, set[str]] = defaultdict(set)
    sources: dict[str, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
    for dataset, source, distributions in rows:
        if (found := service_of(distributions, blocked)) is None:
            continue
        entries[found[2]].add(dataset)
        sources[str(source)][found[2]].add(dataset)
    buckets: dict[str, dict[str, dict[str, int]]] = {}
    for name, by_url in {"all": entries, **sources}.items():
        counted: dict[str, dict[str, int]] = defaultdict(lambda: {"services": 0, "entries": 0})
        for members in by_url.values():
            counted[_bucket(len(members))]["services"] += 1
            counted[_bucket(len(members))]["entries"] += len(members)
        buckets[name] = dict(sorted(counted.items()))
    return {url: len(members) for url, members in entries.items()}, buckets


# --- the requests ----------------------------------------------------------------------------------------------------


async def survey(
    services: Sequence[Service], open_gateway: OpenGateway, hosts: Mapping[str, HostLimit], minutes: float,
    report: Callable[[dict[str, Any]], None] = lambda _row: None, clock: Callable[[], float] = time.monotonic,
) -> list[dict[str, Any]]:
    """Each service's capabilities, :data:`BATCH` at a time, one request each; after ``minutes`` the rest is
    ``not_asked``. Per service :func:`describe`."""
    if not services:
        return []
    policy = replace(display_policy(frozenset(s.host for s in services), hosts, probe=True, max_bytes=PROFILE.max_bytes),
                     log_paths=False)
    deadline = clock() + minutes * 60
    rows: list[dict[str, Any]] = []
    async with open_gateway(policy) as gateway:
        fetch = labelled("service", gateway_fetch(gateway, "service"))

        async def one(service: Service) -> dict[str, Any]:
            oapif = service.kind == "oapif"
            try:
                answer = await fetch(service.url, accept=JSON_ACCEPT if oapif else "*/*")
                if answer.status != 200:
                    return describe(service, "capabilities_http")
                return describe(service, read_offer(answer.body, service.kind))
            except Unanswered as error:
                return describe(service, error.reason)
            except Exception:  # one broken answer must not end the count; only a code is kept
                return describe(service, "survey_error")

        for start in range(0, len(services), BATCH):
            batch = services[start:start + BATCH]
            found = ([describe(s, "not_asked") for s in batch] if clock() >= deadline
                     else await asyncio.gather(*(one(s) for s in batch)))
            for row in found:
                rows.append(row)
                report(row)
    return rows


def totals(rows: Sequence[dict[str, Any]], ambiguous: int) -> dict[str, Any]:
    """The sums over the services asked: codes, size and pattern, rules, and how many entries the services cover."""
    done = [row for row in rows if row["code"] == "ok"]
    rules = {name: dict(sorted(sum((Counter(row["rules"][name]) for row in done), Counter()).items())) for name in RULES}
    return {
        "entries_ambiguous": ambiguous, "services": len(rows),
        "entries_on_services_asked": sum(row["entries_ambiguous"] for row in rows),
        "codes": dict(sorted(Counter(row["code"] for row in rows).items())),
        "size_pattern": dict(sorted(Counter(f"{row['size']} {row['pattern']}" for row in done).items())),
        "rules": rules,
        "first_one": dict(sorted(sum((Counter(row["first_one"]) for row in done), Counter()).items())),
        "chosen": dict(sorted(sum((Counter(row["chosen"]) for row in done), Counter()).items())),
        "filter_equal": sum(row["filter_equal"] is True for row in done),
        "filter_unknown": sum(row["filter_equal"] is None for row in done),
        "resource_id": sum(bool(row["resource_id"]) for row in done),
        "metadata_links": dict(sorted(Counter(row["metadata_links"] for row in done).items())),
        "entries_in_datasets": sum(row["entries_in_datasets"] for row in done),
    }


_FILTER = {True: "ja", False: "nein", None: "unbekannt"}


def _line(row: dict[str, Any]) -> str:
    head = f"  {row['host']} {row['service']}: {row['entries_ambiguous']} Eintraege ({row['entries_on_service']} am Dienst)"
    if row["code"] != "ok":
        return f"{head}, {row['code']}"
    first = " ".join(f"{k}:{v}" for k, v in row["first_one"].items())
    chosen = " ".join(f"{k}:{v}" for k, v in row["chosen"].items())
    uuid = " ".join(f"{name}:{row['rules'][name].get('one', 0)}" for name in UUID_WAYS)
    return (f"{head}, {row['types']} Typen {row['pattern']}, Metadaten {row['types_with_metadata']}"
            f" ({row['metadata_links']}), Filter {_FILTER[row['filter_equal']]}, erste Regel {first},"
            f" Probe waehlt {chosen}, eindeutig {uuid}")


def _parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m earthx.discovery.type_survey", description=__doc__.splitlines()[0])
    parser.add_argument("--max-services", type=int, default=40, help=f"at most this many services, 1 to {MAX_SERVICES}")
    parser.add_argument("--max-minutes", type=int, default=15, help="ask nothing after this many minutes, 1 to 30")
    parser.add_argument("--json", type=Path, default=None, help="also write the counts as JSON (no addresses)")
    args = parser.parse_args(argv)
    if not 1 <= args.max_services <= MAX_SERVICES:
        parser.error(f"--max-services lies between 1 and {MAX_SERVICES}")
    if not 1 <= args.max_minutes <= 30:
        parser.error("--max-minutes lies between 1 and 30")
    return args


def main(argv: list[str] | None = None, open_gateway: OpenGateway = Gateway) -> int:
    args = _parse_args(sys.argv[1:] if argv is None else argv)
    configure_logging()
    # The output is attached to a PR: the lines of each request (with the digest of a query) stay out of it.
    logging.getLogger("earthx.gateway").setLevel(logging.WARNING)
    try:
        user_agent_from_env()
        hosts = registry().host_limits
        blocked = frozenset(line.host for line in load_blocked() if line.scope is BlockScope.HOST and line.host)
    except (ValueError, ConfigError) as error:
        print(f"Typen-Zaehlung: {error}", flush=True)
        return 1
    try:
        with psycopg.connect(autocommit=True, connect_timeout=10, application_name="earthx-type-survey") as conn:
            conn.execute("SET default_transaction_read_only = on")
            on_service, buckets = shared(conn.execute(_SERVICES).fetchall(), blocked)
            services, ambiguous = pick_services(conn.execute(_AMBIGUOUS).fetchall(), on_service, args.max_services,
                                                blocked)
    except psycopg.Error as error:
        # The class only: the text of a database error names the host and address of the database.
        print(f"Postgres nicht erreichbar ({type(error).__name__})", flush=True)
        return 3
    print(f"Typen-Zaehlung: {ambiguous} Eintraege mit type_ambiguous und Dienst, {len(services)} Dienste (je Host einer)",
          flush=True)
    try:
        rows = asyncio.run(survey(services, open_gateway, hosts, args.max_minutes, lambda row: print(_line(row),
                                                                                                        flush=True)))
    except Exception as error:  # the class only: a message may quote an address
        print(f"Typen-Zaehlung abgebrochen ({type(error).__name__})", flush=True)
        return 4
    summed = totals(rows, ambiguous)
    for name in ("codes", "size_pattern", "first_one", "chosen", "metadata_links"):
        print(f"{name}: " + (", ".join(f"{k} {v}" for k, v in summed[name].items()) or "keine"), flush=True)
    for name, counts in summed["rules"].items():
        print(f"Regel {name}: " + ", ".join(f"{k} {v}" for k, v in counts.items()), flush=True)
    for scope in ("all", *sorted(set(buckets) - {"all"})):
        print(f"Dienste nach Eintraegen je Dienst ({scope}): "
              + ", ".join(f"{k}: {v['services']} Dienste/{v['entries']} Eintraege" for k, v in buckets[scope].items()),
              flush=True)
    if args.json is not None:
        document = {"totals": summed, "shared": buckets, "services": rows}
        args.json.write_text(json.dumps(document, indent=2, ensure_ascii=False), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
