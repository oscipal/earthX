"""Stage 1 of the check ``a21-probe`` (A21c, plan §17.2, F29, F32, F34): what the harvest holds of tables, and the
``HEAD`` of a sample of them.

``python -m earthx.discovery.table_trial_probe --drafts /tmp/table-drafts.json --json /run/a21-probe-1.json`` in the
container of the worker, before :mod:`earthx.jobs.table_harvest_trial`, which reads the drafts (`jobs` may not import
`discovery`). It reads the listed entries over a read-only connection and

* counts by title alone, without a download, over every published entry and every one hidden as ``not_geodata`` with a
  table resource: the level of the title, whether the queue would take the table (:class:`TableScope`), the Gebietsstand
  of the title (``annual`` for ``jeweiliger Gebietsstand`` and a day without a year), ``GS`` as Grundschule or as stand,
  and which names of ``statistics_publishers`` the hidden entries carry (with other spellings of offices beside them);
* draws a sample of at most :data:`MAX_TABLES` tables, by strata (F34) and at most :data:`PER_HOST` per host, at random
  with a fixed seed, and asks each with the ``HEAD`` of the step (:func:`~earthx.discovery.display_probe.judge_table_head`)
  through ``gateway``: one connection per host, at least 1 s apart and the spacing of ``hosts.yaml``, ``robots.txt``
  obeyed. Per host it counts which of ``ETag``, ``Last-Modified`` and ``Content-Length`` come (F32).

It **writes nothing** to Postgres. The drafts file holds addresses: it belongs inside the container (``/tmp``), never in
the folder of the output. The output names hosts, codes, organisations that call themselves statistics offices and
numbers; never an address, a dataset id, a title or a key.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import logging
import os
import re
import sys
import time
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import psycopg

from earthx.catalog.datasets import registry
from earthx.catalog.display import DisplayRules, read_display_rules
from earthx.catalog.display_profiles import format_token
from earthx.catalog.hosts import HostLimit, harvest_interval
from earthx.catalog.registry import ConfigError
from earthx.catalog.sources import read_sources
from earthx.catalog.table_imports import built_levels
from earthx.catalog.table_scope import TableScope, level_of, plain, publisher_name
from earthx.discovery.display_fetch import Unanswered, labelled
from earthx.discovery.display_probe import Draft, Note, judge_table_head
from earthx.discovery.display_queue import UNRANKED, table_rank
from earthx.discovery.display_run import OpenGateway, display_policy, gateway_fetch
from earthx.gateway import Gateway, GatewayError, host_of, user_agent_from_env
from earthx.logging import configure_logging

__all__ = ["FORMATS", "MAX_TABLES", "PER_HOST", "Candidate", "Probed", "count_titles", "main", "pick_sample",
           "probe_sample", "stand_of"]

#: The formats of the profile `table-file` (backend/catalog/profiles/display/table-file.yaml); the profiles are not in
#: the image of the worker, a test holds the two together.
FORMATS = ("CSV", "TSV", "XLSX", "PX", "PCAXIS", "JSONSTAT", "JSON")
#: The extensions of the other display profiles: a table by format yields to them, as in ``recognise``; a test holds them
#: equal to the profiles.
OTHER_EXTENSIONS = (".shp", ".gpkg", ".geojson", ".kml", ".kmz", ".fgb", ".parquet", ".gml", ".zip", ".tif", ".tiff",
                    ".jp2", ".asc", ".img", ".nc", ".nc4", ".h5", ".hdf5", ".zarr", ".grib", ".grb2")
#: The tables of one trial at most, and of one host (F34).
MAX_TABLES = 60
PER_HOST = 8
#: The strata of the sample and how many each takes at most, in this order (F34); ``general`` fills up to the total.
STRATA = (("genesis", 20), ("annual", 10), ("published_no_level", 10), ("office_xlsx_json", 6), ("bfs_px", 6),
          ("general", MAX_TABLES))
#: Of one GENESIS host at most, so that the five hosts of plan §8.8 all come in (F34).
GENESIS_PER_HOST = 4
#: What a ``HEAD`` may read; it reads no body.
HEAD_BYTES = 64 * 1024
#: The largest table the import reads (`probe.max_bytes` of the profile, plan §5.5).
MAX_TABLE_BYTES = 50 * 1024**2
#: Requests at the same time; the gateway keeps one connection per host.
BATCH = 8
#: The headers that let the recheck tell a new table without reading it (F32, Otto 20.12.2026).
MARKS = ("etag", "last-modified", "content-length")

_GENESIS = re.compile(r"genesis|genonline|sequenz=|landesdatenbank")
_STAND = re.compile(r"(?:gebietsstand|\bgs\b)\W{0,3}(?:(?:ab|vom|zum|am)\s+)?(.{0,24})")
_STAND_DATE = re.compile(r"\d{1,2}\.\d{1,2}\.\s?(\d{4}|\d{2})(?![\d.])")
_STAND_YEAR = re.compile(r"(19\d{2}|20\d{2})(?![\d.])")
_STAND_DAY = re.compile(r"\d{1,2}\.\d{1,2}\.(?!\s?\d)")
_YEAR = re.compile(r"\b(19[5-9]\d|20[0-4]\d)\b")
_GS = re.compile(r"\bgs\b")
_SCHOOL = re.compile(r"\(gs\)|grundschul")
_BFS = ("bundesamt fur statistik", "bfs", "office federal de la statistique", "ufficio federale di statistica")

# The table resources of published and hidden entries: plain `https`, by format, media type or extension.
_ROWS = """
SELECT e.dataset_id, e.source_id, e.state, e.publisher, e.content ->> 'title', d
FROM public.earthx_listed_entry e,
     jsonb_array_elements(CASE WHEN jsonb_typeof(e.content -> 'earthx:distributions') = 'array'
                               THEN e.content -> 'earthx:distributions' ELSE '[]'::jsonb END) d
WHERE e.state IN ('published', 'not_geodata') AND jsonb_typeof(d) = 'object'
  AND (upper(regexp_replace(coalesce(d->>'format', ''), '[^A-Za-z0-9]', '', 'g')) = ANY(%(formats)s)
       OR lower(split_part(coalesce(d->>'media_type', ''), ';', 1)) LIKE ANY(%(media)s)
       OR lower(split_part(split_part(coalesce(d->>'href', ''), '#', 1), '?', 1)) ~ '\.(csv|tsv|xlsx|px|json)$')
ORDER BY e.dataset_id
"""
_MEDIA = ["%csv%", "%tab-separated%", "%spreadsheetml%", "%pc-axis%", "%json%"]


def stand_of(title: object) -> str:
    """What a title says of its Gebietsstand, as the block ``a21-bestand`` counted it (plan §2.2): a year, ``annual``
    (a day without a year, or ``jeweiliger``), ``undated`` (the word without a stand) or ``-`` (none)."""
    text = plain(title)
    found = _STAND.search(text)
    if not found:
        return "-"
    rest = found.group(1)
    if date := _STAND_DATE.match(rest):
        year = int(date.group(1))
        return str(year + (1900 if year > 50 else 2000) if year < 100 else year)
    if year_found := _STAND_YEAR.match(rest):
        return year_found.group(1)
    if _STAND_DAY.match(rest) or "jeweilig" in text:
        return "annual"
    return "undated"


def _stand_kind(stand: str) -> str:
    return "year" if stand[:1].isdigit() else {"-": "none"}.get(stand, stand)


def _newest_year(title: object) -> str:
    years = [int(y) for y in _YEAR.findall(plain(title))]
    if not years:
        return "none"
    newest = max(years)
    return "<2000" if newest < 2000 else "2000-2009" if newest < 2010 else "2010-2019" if newest < 2020 else "2020+"


def _is_table(resource: Mapping[str, Any]) -> bool:
    """A table as ``recognise`` finds one: by its format unless its extension is another form's, or, without a format,
    by its media type or extension. A format of no table counts as none, though the step would go on to the
    extension where no profile knows the format: the count can be lower than what the queue takes."""
    token = format_token(resource.get("format"))
    if token:
        path = str(resource.get("href") or "").split("#", 1)[0].split("?", 1)[0].strip().lower()
        return token in FORMATS and not path.endswith(OTHER_EXTENSIONS)
    return table_rank(resource) != UNRANKED


def _host(href: str) -> str | None:
    try:
        return host_of(href) or None
    except (ValueError, GatewayError):
        return None


@dataclass(frozen=True, slots=True)
class Candidate:
    """An entry with its table resources (best first); the address and the title stay in this process."""

    dataset_id: str
    source_id: str
    state: str
    publisher: str | None
    title: str | None
    resources: tuple[Mapping[str, Any], ...]


def read_candidates(conn: psycopg.Connection) -> list[Candidate]:
    """Every published or hidden entry with at least one table resource at a plain ``https`` address."""
    grouped: dict[str, list[Any]] = {}
    resources: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for dataset_id, source_id, state, publisher, title, resource in conn.execute(
            _ROWS, {"formats": list(FORMATS), "media": _MEDIA}):
        href = str(resource.get("href") or "").strip()
        if not href.lower().startswith("https://") or not _is_table(resource) or _host(href) is None:
            continue
        grouped.setdefault(dataset_id, [source_id, state, publisher, title])
        resources[dataset_id].append(resource)
    return [Candidate(i, *grouped[i], tuple(sorted(resources[i], key=table_rank))) for i in grouped]  # type: ignore[arg-type]


def count_titles(candidates: Iterable[Candidate], scope: TableScope, offices: Sequence[str]) -> dict[str, Any]:
    """The counts by title alone (module doc); names only of organisations that call themselves statistics offices."""
    entries: Counter[tuple[str, str]] = Counter()
    levels: Counter[tuple[str, str, str]] = Counter()
    taken: Counter[tuple[str, str]] = Counter()
    stands: Counter[tuple[str, str, str]] = Counter()
    gs: Counter[str] = Counter()
    named = {publisher_name(name): name for name in offices}
    hits: Counter[str] = Counter()
    other_offices: Counter[str] = Counter()
    for item in candidates:
        country = scope.country(item.source_id) or "none"
        entries[(item.state, country)] += 1
        level = level_of(item.title)
        levels[(item.state, country, level)] += 1
        if scope.stop(item.state, item.source_id, item.publisher, item.title) is None:
            taken[(item.state, country)] += 1
        stand = stand_of(item.title)
        if stand != "-":
            stands[(level, _stand_kind(stand), _newest_year(item.title))] += 1
        text = plain(item.title)
        if _GS.search(text):
            gs["school" if _SCHOOL.search(text) else "stand"] += 1
        if item.state == "not_geodata":
            name = publisher_name(item.publisher)
            if name in named:
                hits[named[name]] += 1
            elif "statist" in name and level in ("municipality", "district", "state"):
                other_offices[str(item.publisher).strip()[:120]] += 1
    return {
        "entries": [[s, c, n] for (s, c), n in sorted(entries.items())],
        "levels": [[s, c, lv, n] for (s, c, lv), n in sorted(levels.items())],
        "taken": [[s, c, n] for (s, c), n in sorted(taken.items())],
        "stands": [[lv, k, y, n] for (lv, k, y), n in sorted(stands.items())],
        "gs": dict(sorted(gs.items())),
        "offices": {name: hits.get(name, 0) for name in offices},
        "other_offices": [[name, n] for name, n in other_offices.most_common(15)],
    }


@dataclass(frozen=True, slots=True)
class Picked:
    number: int
    stratum: str
    host: str
    href: str
    country: str


def _spread(dataset_id: str, seed: str) -> str:
    return hashlib.sha256(f"{seed}:{dataset_id}".encode()).hexdigest()


def pick_sample(candidates: Sequence[Candidate], scope: TableScope, seed: str, total: int = MAX_TABLES) -> list[Picked]:
    """At most ``total`` tables by :data:`STRATA`, each entry once, at most :data:`PER_HOST` per host, in an order that
    a second run with the same seed and harvest repeats."""
    ordered = sorted(candidates, key=lambda c: _spread(c.dataset_id, seed))
    per_host: Counter[str] = Counter()
    used: set[str] = set()
    picked: list[Picked] = []

    def in_scope(c: Candidate) -> bool:
        return scope.stop(c.state, c.source_id, c.publisher, c.title) is None

    def resource_of(c: Candidate, stratum: str) -> Mapping[str, Any] | None:
        if stratum == "bfs_px":
            return next((r for r in c.resources if table_rank(r) == 2), None)
        if stratum == "office_xlsx_json":
            return next((r for r in c.resources if table_rank(r) in (1, 3)), None)
        if stratum == "genesis":
            return next((r for r in c.resources if _GENESIS.search(str(r.get("href")).lower())), None)
        return c.resources[0]

    rules: dict[str, Callable[[Candidate], bool]] = {
        "genesis": in_scope,
        "annual": lambda c: in_scope(c) and stand_of(c.title) == "annual",
        "published_no_level": lambda c: (c.state == "published" and scope.country(c.source_id) == "DE"
                                         and level_of(c.title) == "none"),
        "office_xlsx_json": lambda c: in_scope(c) and publisher_name(c.publisher) in scope.publishers,
        "bfs_px": lambda c: (scope.country(c.source_id) == "CH"
                             and any(word in publisher_name(c.publisher) for word in _BFS)),
        "general": in_scope,
    }
    for stratum, most in STRATA:
        taken = 0
        genesis_hosts: Counter[str] = Counter()
        for candidate in ordered:
            if len(picked) >= total or taken >= most:
                break
            if candidate.dataset_id in used or not rules[stratum](candidate):
                continue
            resource = resource_of(candidate, stratum)
            if resource is None:
                continue
            href = str(resource.get("href")).strip()
            host = _host(href)
            country = scope.country(candidate.source_id)
            if host is None or country is None or per_host[host] >= PER_HOST:
                continue
            if stratum == "genesis":
                if genesis_hosts[host] >= GENESIS_PER_HOST:
                    continue
                genesis_hosts[host] += 1
            used.add(candidate.dataset_id)
            per_host[host] += 1
            taken += 1
            picked.append(Picked(len(picked) + 1, stratum, host, href, country))
    return picked


@dataclass(frozen=True, slots=True)
class Probed:
    picked: Picked
    found: Draft | Note
    marks: tuple[str, ...] = ()
    status: int | None = None
    media: str | None = None
    size: int | None = None
    #: The Crawl-delay of the host's robots.txt, as the gateway read it for the HEAD.
    crawl_delay: float | None = None

    def summary(self) -> dict[str, Any]:
        """Number, stratum, host, code and numbers; nothing that names the table."""
        code = "draft" if isinstance(self.found, Draft) else self.found.reason
        detail = [] if isinstance(self.found, Draft) else list(self.found.detail)
        return {"number": self.picked.number, "stratum": self.picked.stratum, "host": self.picked.host, "code": code,
                "detail": detail, "status": self.status, "media": self.media, "marks": list(self.marks),
                "size_mb": None if self.size is None else round(self.size / 1024**2, 2)}


def _size(headers: Mapping[str, str]) -> int | None:
    value = str(headers.get("content-length", "")).strip()
    return int(value) if value.isascii() and value.isdigit() else None


async def probe_sample(
    picked: Sequence[Picked], open_gateway: OpenGateway, hosts: Mapping[str, HostLimit], deadline: float,
    clock: Callable[[], float] = time.monotonic, report: Callable[[Probed], None] = lambda _probed: None,
) -> list[Probed]:
    """The ``HEAD`` of the step on each table, :data:`BATCH` at a time, until ``deadline``."""
    if not picked:
        return []
    policy = replace(display_policy(frozenset(p.host for p in picked), hosts, probe=True, max_bytes=HEAD_BYTES),
                     log_paths=False)
    probed: list[Probed] = []
    async with open_gateway(policy) as gateway:
        fetch = labelled("file", gateway_fetch(gateway, "file"))

        async def one(item: Picked) -> Probed:
            try:
                answer = await fetch(item.href, head=True)
            except Unanswered as error:
                return Probed(item, Note(error.reason))
            except Exception:  # one broken answer must not end the trial; only a code is kept
                return Probed(item, Note("probe_error"))
            headers = {name.lower(): value for name, value in answer.headers.items()}
            found = judge_table_head(item.href, answer.status, headers, answer.content_type, MAX_TABLE_BYTES)
            media = (answer.content_type or headers.get("content-type") or "").split(";", 1)[0].strip().lower()
            delay = gateway.crawl_delay(item.host) if callable(getattr(gateway, "crawl_delay", None)) else None
            return Probed(item, found, tuple(m for m in MARKS if str(headers.get(m, "")).strip()), answer.status,
                          media[:80] or None, _size(headers), delay)

        for start in range(0, len(picked), BATCH):
            if clock() >= deadline:
                break
            for result in await asyncio.gather(*(one(item) for item in picked[start:start + BATCH])):
                probed.append(result)
                report(result)
    return probed


def head_counts(probed: Iterable[Probed]) -> dict[str, dict[str, Any]]:
    """Per host: the status of the ``HEAD``, its media types, and how many answers carried each mark (F32)."""
    hosts: dict[str, dict[str, Counter[str]]] = {}
    for item in probed:
        found = hosts.setdefault(item.picked.host, {"status": Counter(), "media": Counter(), "marks": Counter()})
        found["status"][str(item.status) if item.status is not None else item.summary()["code"]] += 1
        found["media"][item.media or "none"] += 1
        for mark in item.marks or ("none",):
            found["marks"][mark] += 1
    return {host: {key: dict(sorted(values.items())) for key, values in found.items()}
            for host, found in sorted(hosts.items())}


def _spacing(host: str, hosts: Mapping[str, HostLimit]) -> float:
    limit = hosts.get(host)
    return max(1.0, harvest_interval(limit) if limit is not None else 1.0)


def drafts_of(probed: Iterable[Probed], hosts: Mapping[str, HostLimit]) -> list[dict[str, Any]]:
    """The drafts for stage 2: what the ``HEAD`` let pass, with the spacing of its host, at least its Crawl-delay: the
    gateway of each child of stage 2 is new and has not read robots.txt before its download."""
    return [{"number": item.picked.number, "stratum": item.picked.stratum, "host": item.picked.host,
             "country": item.picked.country, "size": item.size,
             "spacing": max(_spacing(item.picked.host, hosts), item.crawl_delay or 0.0),
             "marks": list(item.marks), "href": item.picked.href}
            for item in probed if isinstance(item.found, Draft)]


def _write_private(path: Path, text: str) -> None:
    """``text`` into ``path``, readable by this user only."""
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0), 0o600)
    os.fchmod(descriptor, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as file:
        file.write(text)


def _parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m earthx.discovery.table_trial_probe",
                                     description=__doc__.splitlines()[0])
    parser.add_argument("--drafts", type=Path, required=True, help="the drafts for stage 2 (holds addresses)")
    parser.add_argument("--json", type=Path, default=None, help="also write the counts as JSON (no addresses)")
    parser.add_argument("--max-tables", type=int, default=MAX_TABLES, help=f"at most this many tables, 1 to {MAX_TABLES}")
    parser.add_argument("--minutes", type=float, default=5.0, help="stop asking after this many minutes, up to 20")
    parser.add_argument("--seed", default="a21", help="which tables: another seed picks others")
    args = parser.parse_args(argv)
    if not 1 <= args.max_tables <= MAX_TABLES:
        parser.error(f"--max-tables lies between 1 and {MAX_TABLES}")
    if not 0 < args.minutes <= 20:
        parser.error("--minutes lies above 0 and at most 20")
    return args


def _scope(conn: psycopg.Connection, rules: DisplayRules) -> TableScope:
    countries = {source_id: source.country for source_id, source in read_sources().items()}
    return TableScope.of(built_levels(conn), countries, rules.statistics_publishers)


def main(argv: list[str] | None = None, open_gateway: OpenGateway = Gateway) -> int:
    args = _parse_args(sys.argv[1:] if argv is None else argv)
    started = time.time()
    configure_logging()
    # The output goes to Otto: the lines of each request stay out of it.
    logging.getLogger("earthx.gateway").setLevel(logging.WARNING)
    try:
        user_agent_from_env()
        rules = read_display_rules()
        hosts = registry().host_limits
    except (ValueError, ConfigError) as error:
        print(f"Tabellen-Proben: {error}", flush=True)
        return 1
    try:
        with psycopg.connect(autocommit=True, connect_timeout=10, application_name="earthx-table-probe") as conn:
            conn.execute("SET default_transaction_read_only = on")
            scope = _scope(conn, rules)
            candidates = read_candidates(conn)
    except psycopg.Error as error:
        # The class only: the text of a database error names the host and address of the database.
        print(f"Postgres nicht erreichbar ({type(error).__name__})", flush=True)
        return 3
    titles = count_titles(candidates, scope, rules.statistics_publishers)
    print(f"Bestand: {len(candidates)} Eintraege mit Tabelle; gebaute Ebenen: "
          + (", ".join(f"{c} {lv}" for c, lv in sorted(scope.built)) or "keine"), flush=True)
    for state, country, n in titles["taken"]:
        print(f"  die Warteschlange naehme: {state} {country} {n}", flush=True)
    annual = sum(n for _, kind, _, n in titles["stands"] if kind == "annual")
    print(f"  Gebietsstand ohne Jahr im Titel: {annual}; GS: {titles['gs'] or 'keine'}", flush=True)
    print("  Statistikaemter der Liste (not_geodata): "
          + ", ".join(f"{name} {n}" for name, n in titles["offices"].items()), flush=True)
    picked = pick_sample(candidates, scope, args.seed, args.max_tables)
    print(f"Stichprobe: {len(picked)} Tabellen, je Schicht "
          f"{dict(sorted(Counter(p.stratum for p in picked).items()))}", flush=True)

    def report(item: Probed) -> None:
        s = item.summary()
        detail = f" {' '.join(s['detail'])}" if s["detail"] else ""
        print(f"  {s['number']} {s['stratum']} {s['host']}: {s['code']}{detail}, Merkmale "
              f"{','.join(s['marks']) or 'keine'}", flush=True)

    try:
        probed = asyncio.run(probe_sample(picked, open_gateway, hosts, time.monotonic() + 60 * args.minutes,
                                          report=report))
    except Exception as error:  # the class only: a message may quote an address
        print(f"Tabellen-Proben abgebrochen ({type(error).__name__})", flush=True)
        return 4
    drafts = drafts_of(probed, hosts)
    _write_private(args.drafts, json.dumps({"started": started, "drafts": drafts}))
    codes = Counter(item.summary()["code"] for item in probed)
    print("HEAD je Code: " + (", ".join(f"{code} {n}" for code, n in sorted(codes.items())) or "keine"), flush=True)
    heads = head_counts(probed)
    for host, found in heads.items():
        print(f"  {host}: Status {found['status']}, Merkmale {found['marks']}", flush=True)
    if args.json is not None:
        document = {"titles": titles, "sample": len(picked), "probed": len(probed), "drafts": len(drafts),
                    "codes": dict(sorted(codes.items())), "heads": heads, "tables": [p.summary() for p in probed]}
        args.json.write_text(json.dumps(document, indent=1, ensure_ascii=False), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
