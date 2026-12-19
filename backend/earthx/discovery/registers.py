"""Source candidates from the registers of catalogues (M5-21 plan §3.2–§3.4; adr/0025 §5.2 "Stufe 0").

    python -m earthx.discovery.registers [--limit N] [--out DIR] [--day YYYY-MM-DD]

A register (the STAC Index) lists STAC catalogues; its harvest keeps one find per catalogue. This step reads the root of
the catalogues that are due, at most ``--limit`` a run, never checked first, then the oldest check, again after
:data:`RECHECK_DAYS`: one ``GET`` per catalogue through the gateway, its host only, ``robots.txt`` obeyed without an
exception, limits from ``hosts.yaml`` or one connection and 1 s apart, shared with every run (M5-37). From the root it
keeps what the general STAC dialect (V9, adr/0031 §12) needs: the STAC version, the conformance classes and the
capabilities they name, the methods of the search. It writes one file per catalogue under
``backend/catalog/source_candidates/<register>/``: a proposal, never a source; a file under ``sources/`` stays Otto's
release (adr/0033 §4). Otto's ``decision`` is kept, and a catalogue the register no longer names gets ``gone_on``; no
file is deleted.

The output names counts and results, never the address of a catalogue: those stand in the files.
"""

from __future__ import annotations

import argparse
import asyncio
import re
import sys
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import psycopg

from earthx.catalog.datasets import registry
from earthx.catalog.entry_files import EntryFileError, dump_yaml, read_yaml
from earthx.catalog.hosts import HARVEST_MIN_INTERVAL_S, HostLimit, address_separate_of, harvest_intervals
from earthx.catalog.registry import ConfigError
from earthx.catalog.sources import SourceConfig, read_sources
from earthx.discovery.source_gateway import open_source_gateway, stoppable
from earthx.gateway import (
    AddressBusy,
    Gateway,
    GatewayError,
    GuardClosed,
    HostResting,
    NetResting,
    Policy,
    ResponseTooLarge,
    RobotsDisallowed,
    UpstreamError,
    UrlRejected,
    host_of,
    user_agent_from_env,
)
from earthx.logging import configure_logging

__all__ = [
    "CANDIDATES_DIR",
    "DEFAULT_LIMIT",
    "RECHECK_DAYS",
    "RootCheck",
    "capabilities",
    "candidate_document",
    "check_root",
    "due_keys",
    "main",
    "probe_roots",
    "root_policy",
    "run_registers",
]

CANDIDATES_DIR = Path(__file__).resolve().parents[2] / "catalog" / "source_candidates"
DEFAULT_LIMIT = 25
RECHECK_DAYS = 30
MAX_ROOT_BYTES = 1024 * 1024
#: Catalogues asked at once; each host keeps its own spacing.
PARALLEL = 8
DECISIONS = frozenset({"pending", "accepted", "rejected"})
_MAX_CLASSES = 200
_CLASS = re.compile(r"https?://[A-Za-z0-9.-]+/[A-Za-z0-9._~:/#-]{1,250}")
_STAC_CLASS = re.compile(r"https?://api\.stacspec\.org/v[0-9][0-9A-Za-z.-]*/(?P<part>[a-z0-9-]+(?:#[a-z0-9-]+)?)")
_OGC_CLASS = re.compile(r"https?://www\.opengis\.net/spec/(?P<spec>[a-z0-9-]+)/[0-9.]+/conf/(?P<part>[a-z0-9-]+)")
_VERSION = re.compile(r"[0-9][0-9A-Za-z.-]{0,30}")
_HEADER = (
    "# A STAC catalogue a register lists (M5-21, docs/plans/m5/m5-21-neue-quellen.md §3.4), written by `discovery\n"
    "# registers`. A proposal, never a source: a file under sources/ is Otto's release. Otto sets `decision` to accepted\n"
    "# or rejected (with `reason`); the step keeps it and renews only what the register and the root say.\n"
)

#: The capabilities a candidate names, in this order (plan §3.3).
CAPABILITIES = (
    "core",
    "collections",
    "item_search",
    "filter",
    "cql2_json",
    "cql2_text",
    "query",
    "sort",
    "fields",
    "collection_search",
    "free_text",
)


def capabilities(conformance: Sequence[str]) -> dict[str, bool]:
    """What the conformance classes of a STAC API say it can, compared without their version (plan §3.3)."""
    stac: set[str] = set()
    ogc: set[tuple[str, str]] = set()
    for item in conformance:
        if match := _STAC_CLASS.fullmatch(item):
            stac.add(match["part"])
        elif match := _OGC_CLASS.fullmatch(item):
            ogc.add((match["spec"], match["part"]))
    cql2_json = ("cql2", "cql2-json") in ogc
    cql2_text = ("cql2", "cql2-text") in ogc
    filtering = "item-search#filter" in stac or ("ogcapi-features-3", "filter") in ogc
    return {
        "core": "core" in stac,
        "collections": bool({"collections", "ogcapi-features"} & stac) or ("ogcapi-features-1", "core") in ogc,
        "item_search": "item-search" in stac,
        "filter": filtering and (cql2_json or cql2_text or ("cql2", "basic-cql2") in ogc),
        "cql2_json": cql2_json,
        "cql2_text": cql2_text,
        "query": "item-search#query" in stac,
        "sort": "item-search#sort" in stac,
        "fields": "item-search#fields" in stac,
        "collection_search": "collection-search" in stac,
        "free_text": any(part.endswith("#free-text") for part in stac),
    }


@dataclass(frozen=True, slots=True)
class RootCheck:
    """What the root of a catalogue said, or why it could not be read (plan §3.2)."""

    result: str
    stac_version: str | None = None
    conformance: tuple[str, ...] = ()
    search_methods: tuple[str, ...] = ()
    root_type: str | None = None
    children: int | None = None

    def document(self, kind: str, day: date) -> dict[str, Any]:
        api = kind == "api"
        return {
            "result": self.result,
            "checked_on": day,
            "stac_version": self.stac_version,
            "conformance": list(self.conformance),
            "capabilities": capabilities(self.conformance) if api and self.conformance else None,
            "search_methods": list(self.search_methods),
            "root_type": self.root_type,
            "children": self.children,
        }


def _links(body: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    links = body.get("links")
    return [link for link in links if isinstance(link, dict)] if isinstance(links, list) else []


def check_root(body: object, kind: str) -> RootCheck:
    """The root document of a catalogue the register calls ``kind`` (``api`` or ``static``)."""
    if not isinstance(body, dict):
        return RootCheck("not_stac")
    version, root_type = body.get("stac_version"), body.get("type")
    if not isinstance(version, str) or not _VERSION.fullmatch(version) or root_type not in ("Catalog", "Collection"):
        return RootCheck("not_stac")
    raw = body.get("conformsTo")
    classes = raw if isinstance(raw, list) else []
    conformance = tuple(sorted({c for c in classes[:_MAX_CLASSES] if isinstance(c, str) and _CLASS.fullmatch(c)}))
    links = _links(body)
    methods = {str(link.get("method", "GET")).upper() for link in links if link.get("rel") == "search"} & {
        "GET",
        "POST",
    }
    children = sum(1 for link in links if link.get("rel") == "child")
    is_api = bool(conformance)
    return RootCheck(
        result="passed" if is_api == (kind == "api") else "kind_differs",
        stac_version=version,
        conformance=conformance,
        search_methods=tuple(sorted(methods)),
        root_type=root_type,
        # Also for an API: one that conforms only to `core` may be a tree of children without a search (M5-21 capture).
        children=children,
    )


def root_policy(hosts_due: frozenset[str], hosts: Mapping[str, HostLimit]) -> Policy:
    """Exactly the hosts of the catalogues due; those of ``hosts.yaml`` with their limits at the spacing of the harvest
    (at least 1 s, QS-4 F21), the others one connection and 1 s apart; ``robots.txt`` obeyed without an exception; a ``429`` is not tried again (the next run comes)."""
    known = {host: hosts[host] for host in hosts_due if host in hosts}
    return Policy(
        allowed_hosts=hosts_due,
        max_connections_per_host=1,
        host_connections={host: limit.connections for host, limit in known.items()},
        host_intervals=harvest_intervals(known),
        host_read_timeouts={host: limit.timeout_s for host, limit in known.items() if limit.timeout_s is not None},
        min_interval_s=HARVEST_MIN_INTERVAL_S,
        group_by_address=True,
        address_separate=address_separate_of(hosts),
        guard=True,
        obey_robots=True,
        max_redirects=3,
        max_response_bytes=MAX_ROOT_BYTES,
        read_timeout_s=20.0,
        retry_rate_limited=False,
        kind="register",
    )


async def _read_root(gateway: Gateway, url: str, kind: str) -> RootCheck | None:
    """The check of one root; ``None`` where the address of its host had no turn for it in this run (QS-4)."""
    try:
        response = await gateway.get(url, headers={"accept": "application/json"})
    except (GuardClosed, NetResting):
        # M6-30: the guard of the run and a resting network book ``resting``, as decided there.
        return RootCheck("resting")
    except AddressBusy:
        # The turn of the address is the next run's, not the next check's: the root keeps its check and stays due.
        return None
    except RobotsDisallowed:
        return RootCheck("robots")
    except UpstreamError as error:
        return RootCheck(f"http_{error.status_code}")
    except ResponseTooLarge:
        return RootCheck("too_large")
    except HostResting:
        return RootCheck("resting")
    except UrlRejected:
        # A redirect off the host, or an address the gateway refuses: the root stays unread, never followed.
        return RootCheck("refused")
    except GatewayError:
        return RootCheck("unreachable")
    if response.status_code != 200:
        return RootCheck(f"http_{response.status_code}")
    try:
        body = response.json()
    except ValueError:
        return RootCheck("not_json")
    return check_root(body, kind)


OpenGateway = Callable[[Policy], AbstractAsyncContextManager[Gateway]]


async def probe_roots(
    catalogues: Mapping[str, tuple[str, str]], hosts: Mapping[str, HostLimit], open_gateway: OpenGateway
) -> dict[str, RootCheck]:
    """The root of every catalogue of ``catalogues`` (key → url, kind), all under one policy; a root whose address had no
    turn in this run is left out, its file keeps the check it had."""
    if not catalogues:
        return {}
    policy = root_policy(frozenset(host_of(url) for url, _ in catalogues.values()), hosts)
    gate = asyncio.Semaphore(PARALLEL)
    async with open_gateway(policy) as gateway:

        async def one(key: str, url: str, kind: str) -> tuple[str, RootCheck | None]:
            async with gate:
                return key, await _read_root(gateway, url, kind)

        done = await asyncio.gather(*(one(key, url, kind) for key, (url, kind) in catalogues.items()))
    return {key: check for key, check in done if check is not None}


def _day(value: object) -> date | None:
    """A day as the file holds it: the strict reader leaves it the ISO text it was written as."""
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(value) if isinstance(value, str) else None
    except ValueError:
        return None


def due_keys(
    found: Mapping[str, Mapping[str, Any]], existing: Mapping[str, Mapping[str, Any]], day: date, limit: int
) -> list[str]:
    """The public catalogues whose root is due: never checked first (by key), then the oldest check; at most ``limit``."""
    never: list[str] = []
    older: list[tuple[date, str]] = []
    for key, catalogue in found.items():
        if catalogue.get("access") != "public":
            continue
        check = (existing.get(key) or {}).get("check")
        checked = _day(check.get("checked_on")) if isinstance(check, dict) else None
        if checked is None:
            never.append(key)
        elif checked <= day - timedelta(days=RECHECK_DAYS):
            older.append((checked, key))
    return [*sorted(never), *(key for _, key in sorted(older))][:limit]


def _normal(url: str) -> str:
    return url.rstrip("/").lower()


def known_endpoints(sources: Mapping[str, SourceConfig]) -> dict[str, str]:
    """The endpoints of the sources and of the full entries (lower case, without a trailing '/'), to their ids."""
    known = {_normal(config.source.endpoint): config.dataset_id for config in registry()}
    known.update({_normal(source.endpoint): source.source_id for source in sources.values()})
    return known


def candidate_document(
    register: str,
    key: str,
    catalogue: Mapping[str, Any] | None,
    previous: Mapping[str, Any] | None,
    check: RootCheck | None,
    day: date,
    known: Mapping[str, str],
) -> dict[str, Any]:
    """The file of one catalogue: what the register says now (or, gone, what it said), the newest check, Otto's
    decision as it was."""
    before = dict(previous or {})
    if catalogue is None:
        before.setdefault("gone_on", day)
        return before
    url = catalogue["url"]
    document: dict[str, Any] = {
        "registered_as": f"{register}.{key}",
        "title": catalogue["title"],
        "summary": catalogue.get("summary") or "",
        "url": url,
        "host": host_of(url),
        "kind": catalogue["kind"],
        "access": catalogue["access"],
        "index_updated": catalogue.get("updated"),
        "known_as": known.get(_normal(url)),
        "check": check.document(catalogue["kind"], day) if check is not None else before.get("check"),
        "decision": before.get("decision", "pending"),
    }
    if "reason" in before:
        document["reason"] = before["reason"]
    return document


def read_candidate(path: Path) -> dict[str, Any]:
    """A candidate file as it stands, with Otto's decision checked; :class:`EntryFileError` names the file."""
    data = read_yaml(path)
    if not isinstance(data, dict):
        raise EntryFileError(f"source_candidates/{path.parent.name}/{path.name}: is no mapping")
    decision = data.get("decision")
    if decision not in DECISIONS:
        raise EntryFileError(
            f"source_candidates/{path.parent.name}/{path.name}: decision is one of {sorted(DECISIONS)}"
        )
    if decision == "rejected" and not (isinstance(data.get("reason"), str) and data["reason"].strip()):
        raise EntryFileError(f"source_candidates/{path.parent.name}/{path.name}: a rejected candidate names a reason")
    # The days as the step wrote them, so that an unchanged file is written back byte for byte.
    if (gone := _day(data.get("gone_on"))) is not None:
        data["gone_on"] = gone
    check = data.get("check")
    if isinstance(check, dict) and (checked := _day(check.get("checked_on"))) is not None:
        check["checked_on"] = checked
    return data


def dump_candidate(document: Mapping[str, Any]) -> str:
    return _HEADER + dump_yaml(dict(document), width=120)


def _finds(conn: psycopg.Connection, source_id: str) -> tuple[dict[str, dict[str, Any]], set[str]]:
    """The catalogues of a register the harvest extracted, and the keys of those it marked gone."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT source_key, state, extracted FROM public.earthx_record_state"
            " WHERE source_id = %s AND state IN ('extracted', 'gone')",
            (source_id,),
        )
        rows = cur.fetchall()
    found = {key: extracted for key, state, extracted in rows if state == "extracted" and isinstance(extracted, dict)}
    return found, {key for key, state, _ in rows if state == "gone"}


@dataclass(slots=True)
class RegisterRun:
    written: Counter[str]
    results: Counter[str]
    due: int = 0


async def run_registers(
    conn: psycopg.Connection,
    sources: Mapping[str, SourceConfig],
    *,
    out: Path,
    day: date,
    limit: int,
    hosts: Mapping[str, HostLimit],
    open_gateway: OpenGateway = open_source_gateway,
    known: Mapping[str, str] | None = None,
) -> RegisterRun:
    """Every enabled register: its files read, the due roots checked, every file of a catalogue written anew."""
    run = RegisterRun(Counter(), Counter())
    endpoints = known_endpoints(sources) if known is None else known
    budget = limit
    for source in sorted(sources.values(), key=lambda s: s.source_id):
        if not (source.enabled and source.protocol.register):
            continue
        folder = out / source.source_id
        existing = {path.stem: read_candidate(path) for path in sorted(folder.glob("*.yaml"))}
        found, gone = _finds(conn, source.source_id)
        keys = due_keys(found, existing, day, budget)
        budget -= len(keys)
        run.due += len(keys)
        checks = await probe_roots({k: (found[k]["url"], found[k]["kind"]) for k in keys}, hosts, open_gateway)
        run.results.update(check.result for check in checks.values())
        if busy := len(keys) - len(checks):
            run.results["address_busy"] += busy
        folder.mkdir(parents=True, exist_ok=True)
        for key in sorted(set(found) | (gone & set(existing))):
            document = candidate_document(
                source.source_id, key, found.get(key), existing.get(key), checks.get(key), day, endpoints
            )
            text = dump_candidate(document)
            path = folder / f"{key}.yaml"
            if not path.is_file() or path.read_text(encoding="utf-8") != text:
                path.write_text(text, encoding="utf-8")
                run.written["gone" if key not in found else "new" if key not in existing else "changed"] += 1
    return run


def summary_text(run: RegisterRun) -> str:
    results = ", ".join(f"{name} {count}" for name, count in sorted(run.results.items())) or "keine"
    return (
        f"Register: Wurzeln fällig und gelesen {run.due} ({results});"
        f" Quellen-Kandidaten neu {run.written['new']}, geändert {run.written['changed']}, weg {run.written['gone']}"
    )


def _parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m earthx.discovery.registers", description=__doc__.splitlines()[0])
    parser.add_argument("--limit", type=int, default=DEFAULT_LIMIT, help="roots read at most in this run")
    parser.add_argument("--out", type=Path, default=CANDIDATES_DIR, help="the folder of the source candidates")
    parser.add_argument("--day", type=date.fromisoformat, default=None)
    args = parser.parse_args(argv)
    if not 0 <= args.limit <= 500:
        parser.error("--limit is a whole number from 0 to 500")
    return args


async def _main_async(
    args: argparse.Namespace, sources: Mapping[str, SourceConfig], hosts: Mapping[str, HostLimit]
) -> RegisterRun:
    with psycopg.connect(autocommit=True) as conn:
        return await run_registers(
            conn, sources, out=args.out, day=args.day or date.today(), limit=args.limit, hosts=hosts
        )


@stoppable
def main(argv: list[str] | None = None) -> int:
    args = _parse_args(sys.argv[1:] if argv is None else argv)
    configure_logging()
    try:
        user_agent_from_env()
        sources = read_sources()
        hosts = registry().host_limits
        run = asyncio.run(_main_async(args, sources, hosts))
    except (ValueError, ConfigError, EntryFileError) as error:
        print(f"registers failed: {error}", file=sys.stderr)
        return 1
    except psycopg.Error as error:
        print(f"registers failed: database error {type(error).__name__}", file=sys.stderr)
        return 1
    except OSError as error:
        print(f"registers failed: a candidate file cannot be written ({type(error).__name__})", file=sys.stderr)
        return 1
    print(summary_text(run))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
