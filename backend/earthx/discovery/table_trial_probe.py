"""Stage 1 of the check ``a21-probe`` (A21c, plan §17.2, F29, F32, F34): what the harvest holds of tables, and the
``HEAD`` of a sample of them.

``python -m earthx.discovery.table_trial_probe --drafts /tmp/table-drafts.json --json /run/a21-probe-1.json`` in the
container of the worker, before :mod:`earthx.jobs.table_harvest_trial`, which reads the drafts (`jobs` may not import
`discovery`). It reads the listed entries over a read-only connection and

* counts by title alone, without a download, over every published entry and every one hidden as ``not_geodata`` with a
  table resource: the level of the title, whether the queue would take the table (:class:`TableScope`), the Gebietsstand
  of the title (``annual`` for ``jeweiliger Gebietsstand`` and a day without a year), ``GS`` as Grundschule or as stand,
  and which names of ``statistics_publishers`` the hidden entries carry (with other spellings of offices beside them);
* counts, per host of a statistics office, the publishers of its entries as they are spelt (for exact names in
  ``statistics_publishers``);
* draws a sample of at most :data:`MAX_TABLES` tables, by strata (F34), most of them what the queue takes, and at most
  :data:`PER_HOST` per host, at random with a fixed seed, and asks each with the ``HEAD`` of the step
  (:func:`~earthx.discovery.display_probe.judge_table_head`) through ``gateway``: one connection per host, at least 1 s
  apart and the spacing of ``hosts.yaml``, ``robots.txt`` obeyed. The first table of each host goes first: a host that
  rests, or whose ``robots.txt`` refuses us, gives up its tables to others of the same stratum (the reason is kept with
  its value: ``disallow`` with the kind of rule, ``crawl-delay-<s>``, ``robots-<status>``, ``robots-unreadable``; F39).
  Per host it counts which of ``ETag``, ``Last-Modified`` and ``Content-Length`` come (F32);
* counts, per host whose ``robots.txt`` refused a table now or refused the step before (its memory, A3b F17), how many
  tables the queue would take there: while that ``robots.txt`` stands, it takes none of them (``robots_host``).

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
from earthx.catalog.display_checks import robots_memory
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
from earthx.gateway import Gateway, GatewayError, HostResting, RobotsDisallowed, host_of, user_agent_from_env
from earthx.logging import configure_logging

__all__ = ["FORMATS", "MAX_TABLES", "PER_HOST", "STRATA", "Candidate", "Probed", "Sampler", "count_titles", "main", "office_publishers", "pick_sample", "probe_sample", "resting_code", "robots_hosts", "stand_of"]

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
#: The strata of the sample in this order (F34; Otto 20.12.2026 after the first run): how many tables each takes at most
#: and whether the queue would take them. Most are what the queue takes; ``general`` fills up to the total.
#: ``published_no_level`` (F30: the queue leaves them) lies outside the queue. The PX of the BFS are a service, no file:
#: that part of F31 fell away (Otto 20.12.2026).
STRATA = (("genesis", 16, True), ("annual", 8, True), ("office_xlsx_json", 6, True), ("published_no_level", 4, False),
          ("general", MAX_TABLES, True))
#: Of a host whose first answer was a note (a page, a redirect elsewhere): at most this many tables.
WEAK_PER_HOST = 2
#: Probes in all: the sample and the tables that replace those of hosts that rest (one probe for each such host).
MAX_PROBES = MAX_TABLES + 30
#: What tells of the host, not of the table: its other tables are left out and others of the same stratum taken.
HOST_DOWN = frozenset({"host_resting", "unreachable", "misdirected", "robots"})
#: The hosts of statistics offices whose entries are counted by the name of their publisher (the names of
#: ``statistics_publishers`` must be exact).
OFFICE_HOSTS = ("www.landesdatenbank.nrw.de", "landesdatenbank.nrw.de", "www.statistik.sachsen.de",
                "statistik.sachsen.de", "www.regionalstatistik.de", "genesis.destatis.de", "www-genesis.destatis.de",
                "www.statistik-nord.de", "www.statistik.bayern.de", "statistik.hessen.de")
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

# The table resources of published and hidden entries: plain `https`, by format, media type or extension.
_ROWS = r"""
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
# Per host of an office: the publishers of the entries with a resource there, as they are spelt.
_BY_HOST = r"""
SELECT x.host, e.publisher, count(DISTINCT e.dataset_id)
FROM public.earthx_listed_entry e,
     jsonb_array_elements(CASE WHEN jsonb_typeof(e.content -> 'earthx:distributions') = 'array'
                               THEN e.content -> 'earthx:distributions' ELSE '[]'::jsonb END) d,
     LATERAL (SELECT lower(substring(coalesce(d->>'href', '') from '^[A-Za-z]+://([^/:?#]+)')) AS host) x
WHERE e.state IN ('published', 'not_geodata') AND jsonb_typeof(d) = 'object' AND x.host = ANY(%(hosts)s)
GROUP BY x.host, e.publisher
ORDER BY x.host, 3 DESC, 2
"""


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


def robots_hosts(candidates: Iterable[Candidate], scope: TableScope, refused: Iterable[str]) -> dict[str, int]:
    """Per host of ``refused``, the tables the queue would take there by title (:class:`TableScope`): while the
    ``robots.txt`` that refused us stands, it takes none of them (``robots_host``, F39)."""
    counts: Counter[str] = Counter({host: 0 for host in refused})
    for item in candidates:
        if scope.stop(item.state, item.source_id, item.publisher, item.title) is not None:
            continue
        for host in {_host(str(r.get("href") or "").strip()) for r in item.resources}:
            if host in counts:
                counts[host] += 1  # type: ignore[index]
    return dict(sorted(counts.items()))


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
    #: The level the title names (``none`` where it names none), handed to stage 2 for the count of misses.
    level: str = "none"
    #: The entry, only in the drafts (B2): the check ``a21-import`` takes exactly the tables that passed.
    dataset_id: str = ""

    @property
    def queue(self) -> bool:
        """Whether the queue would take this table (F30): the strata outside it are told apart in the output."""
        return _QUEUE[self.stratum]


_QUEUE = {name: queue for name, _, queue in STRATA}


def _spread(dataset_id: str, seed: str) -> str:
    return hashlib.sha256(f"{seed}:{dataset_id}".encode()).hexdigest()


class Sampler:
    """The sample by :data:`STRATA`: each entry once, at most :data:`PER_HOST` per host (:data:`WEAK_PER_HOST` for a host
    whose first answer was a note), in an order that a second run with the same seed and harvest repeats. A host that
    rests is left out with its other tables, and :meth:`draw` takes others of the same stratum in their place."""

    def __init__(self, candidates: Sequence[Candidate], scope: TableScope, seed: str, total: int = MAX_TABLES) -> None:
        self._total = total
        self._options: dict[str, list[tuple[Candidate, Mapping[str, Any], str, str]]] = {}
        ordered = sorted(candidates, key=lambda c: _spread(c.dataset_id, seed))
        for stratum, _, _ in STRATA:
            options = []
            for candidate in ordered:
                if not _RULES[stratum](candidate, scope):
                    continue
                resource = _resource_of(candidate, stratum)
                href = str(resource.get("href")).strip() if resource is not None else ""
                host = _host(href) if href else None
                country = scope.country(candidate.source_id)
                if host is not None and country is not None:
                    options.append((candidate, resource, host, country))  # type: ignore[arg-type]
            self._options[stratum] = options
        self._taken: Counter[str] = Counter()
        self._per_host: Counter[str] = Counter()
        self._genesis: Counter[str] = Counter()
        self._used: set[str] = set()
        self._down: set[str] = set()
        self._weak: set[str] = set()
        self._number = 0

    @property
    def eligible(self) -> dict[str, int]:
        """Per stratum, how many tables could be drawn."""
        return {stratum: len(options) for stratum, options in self._options.items()}

    @property
    def hosts(self) -> frozenset[str]:
        return frozenset(host for options in self._options.values() for _, _, host, _ in options)

    def cap(self, host: str) -> int:
        return WEAK_PER_HOST if host in self._weak else PER_HOST

    def draw(self) -> list[Picked]:
        """The tables that fill the strata up to their share and the total, after what was drawn and released."""
        drawn: list[Picked] = []
        for stratum, most, _ in STRATA:
            for candidate, resource, host, country in self._options[stratum]:
                if sum(self._taken.values()) >= self._total or self._taken[stratum] >= most:
                    break
                if (candidate.dataset_id in self._used or host in self._down or self._per_host[host] >= self.cap(host)
                        or (stratum == "genesis" and self._genesis[host] >= GENESIS_PER_HOST)):
                    continue
                self._used.add(candidate.dataset_id)
                self._taken[stratum] += 1
                self._per_host[host] += 1
                self._genesis[host] += stratum == "genesis"
                self._number += 1
                drawn.append(Picked(self._number, stratum, host, str(resource.get("href")).strip(), country,
                                    level_of(candidate.title), candidate.dataset_id))
        return drawn

    def release(self, picked: Picked) -> None:
        """Give the place of ``picked`` back to its stratum (its entry is not drawn again)."""
        self._taken[picked.stratum] -= 1
        self._per_host[picked.host] -= 1
        self._genesis[picked.host] -= picked.stratum == "genesis"

    def down(self, host: str) -> None:
        self._down.add(host)

    def weaken(self, host: str) -> None:
        self._weak.add(host)

    def over(self, host: str) -> bool:
        """Whether ``host`` holds more places than its cap allows now."""
        return host in self._down or self._per_host[host] > self.cap(host)


def _in_scope(c: Candidate, scope: TableScope) -> bool:
    return scope.stop(c.state, c.source_id, c.publisher, c.title) is None


_RULES: dict[str, Callable[[Candidate, TableScope], bool]] = {
    "genesis": _in_scope,
    "annual": lambda c, scope: _in_scope(c, scope) and stand_of(c.title) == "annual",
    "office_xlsx_json": lambda c, scope: _in_scope(c, scope) and publisher_name(c.publisher) in scope.publishers,
    "published_no_level": lambda c, scope: (c.state == "published" and scope.country(c.source_id) == "DE"
                                            and level_of(c.title) == "none"),
    "general": _in_scope,
}


def _resource_of(c: Candidate, stratum: str) -> Mapping[str, Any] | None:
    if stratum == "office_xlsx_json":
        return next((r for r in c.resources if table_rank(r) in (1, 3)), None)
    if stratum == "genesis":
        return next((r for r in c.resources if _GENESIS.search(str(r.get("href")).lower())), None)
    return c.resources[0]


def pick_sample(candidates: Sequence[Candidate], scope: TableScope, seed: str, total: int = MAX_TABLES) -> list[Picked]:
    """The first draw of a :class:`Sampler`: what the sample is before any host was asked."""
    return Sampler(candidates, scope, seed, total).draw()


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

    @property
    def code(self) -> str:
        return "draft" if isinstance(self.found, Draft) else self.found.reason

    def summary(self) -> dict[str, Any]:
        """Number, stratum, host, code and numbers; nothing that names the table."""
        detail = [] if isinstance(self.found, Draft) else list(self.found.detail)
        return {"number": self.picked.number, "stratum": self.picked.stratum, "queue": self.picked.queue,
                "level": self.picked.level, "host": self.picked.host, "code": self.code, "detail": detail,
                "status": self.status, "media": self.media, "marks": list(self.marks),
                "size_kb": None if self.size is None else round(self.size / 1024, 2),
                "crawl_delay": self.crawl_delay}


def _size(headers: Mapping[str, str]) -> int | None:
    value = str(headers.get("content-length", "")).strip()
    return int(value) if value.isascii() and value.isdigit() else None


def resting_code(error: HostResting) -> str:
    """Why a host rests for this run, as a code with its value (F39; the gateway's own words name no address):
    ``robots-<status>``, ``robots-unreadable``, ``crawl-delay-<seconds>`` (more than the gateway waits: Otto decides
    after the run), ``connect-failed``, ``paused``, ``crowded``, ``address-busy``."""
    return error.detail.removeprefix("rest:")


def disallow_code(error: RobotsDisallowed) -> tuple[str, ...]:
    """A refusal of ``robots.txt`` with its value (F39): ``disallow`` and the kind of rule that decided, never its path
    (``rule:root``, ``rule:prefix``, ``rule:pattern`` and ``depth:<n>``)."""
    return ("disallow", *error.rule)


class _Telling:
    """The gateway of stage 1, which keeps why a host rested or refused (:func:`resting_code`, :func:`disallow_code`)
    for the output."""

    def __init__(self, gateway: Any) -> None:
        self._gateway = gateway
        self.resting: dict[str, tuple[str, ...]] = {}

    async def head(self, url: str, **kwargs: Any) -> Any:
        try:
            return await self._gateway.head(url, **kwargs)
        except HostResting as error:
            self.resting[url] = (resting_code(error),)
            raise
        except RobotsDisallowed as error:
            self.resting[url] = disallow_code(error)
            raise

    def crawl_delay(self, host: str) -> float | None:
        known = getattr(self._gateway, "crawl_delay", None)
        return known(host) if callable(known) else None


async def _ask(gateway: _Telling, fetch: Any, item: Picked) -> Probed:
    try:
        answer = await fetch(item.href, head=True)
    except Unanswered as error:
        return Probed(item, Note(error.reason, gateway.resting.get(item.href, ())))
    except Exception:  # one broken answer must not end the trial; only a code is kept
        return Probed(item, Note("probe_error"))
    headers = {name.lower(): value for name, value in answer.headers.items()}
    found = judge_table_head(item.href, answer.status, headers, answer.content_type, MAX_TABLE_BYTES)
    media = (answer.content_type or headers.get("content-type") or "").split(";", 1)[0].strip().lower()
    return Probed(item, found, tuple(m for m in MARKS if str(headers.get(m, "")).strip()), answer.status,
                  media[:80] or None, _size(headers), gateway.crawl_delay(item.host))


async def probe_sample(
    picked: Sequence[Picked] | Sampler, open_gateway: OpenGateway, hosts: Mapping[str, HostLimit], deadline: float,
    clock: Callable[[], float] = time.monotonic, report: Callable[[Probed], None] = lambda _probed: None,
) -> list[Probed]:
    """The ``HEAD`` of the step on each table, :data:`BATCH` at a time, until ``deadline``. With a :class:`Sampler`, the
    first table of each host goes first: a host that rests (:data:`HOST_DOWN`) gives up its other tables to others of
    the same stratum, a host whose first answer is a note keeps :data:`WEAK_PER_HOST`; at most :data:`MAX_PROBES`."""
    sampler = picked if isinstance(picked, Sampler) else None
    pending = list(sampler.draw() if sampler is not None else picked)
    if not pending:
        return []
    allowed = sampler.hosts if sampler is not None else frozenset(p.host for p in pending)
    policy = replace(display_policy(allowed, hosts, probe=True, max_bytes=HEAD_BYTES), log_paths=False)
    probed: list[Probed] = []
    seen: set[str] = set()
    async with open_gateway(policy) as opened:
        gateway = _Telling(opened)
        fetch = labelled("file", gateway_fetch(gateway, "file"))  # type: ignore[arg-type]
        while pending and clock() < deadline and len(probed) < MAX_PROBES:
            first: dict[str, Picked] = {}
            for item in pending:
                if item.host not in seen:
                    first.setdefault(item.host, item)
            batch = (list(first.values()) or pending)[:min(BATCH, MAX_PROBES - len(probed))]
            pending = [item for item in pending if item not in batch]
            for result in await asyncio.gather(*(_ask(gateway, fetch, item) for item in batch)):
                probed.append(result)
                report(result)
                host = result.picked.host
                if sampler is not None:
                    if result.code in HOST_DOWN:
                        sampler.down(host)
                        sampler.release(result.picked)
                    elif host not in seen and result.code != "draft":
                        sampler.weaken(host)
                seen.add(host)
            if sampler is not None:
                kept = []
                for item in pending:
                    if sampler.over(item.host):
                        sampler.release(item)
                    else:
                        kept.append(item)
                pending = kept + sampler.draw()
    return probed


def head_counts(probed: Iterable[Probed]) -> dict[str, dict[str, Any]]:
    """Per host: the status of the ``HEAD``, its media types, which answers carried each mark (F32), and why it rested
    or what its ``robots.txt`` refused (F39)."""
    hosts: dict[str, dict[str, Counter[str]]] = {}
    for item in probed:
        found = hosts.setdefault(item.picked.host, {"status": Counter(), "media": Counter(), "marks": Counter(),
                                                    "resting": Counter()})
        found["status"][str(item.status) if item.status is not None else item.code] += 1
        found["media"][item.media or "none"] += 1
        for mark in item.marks or ("none",):
            found["marks"][mark] += 1
        if item.code in ("host_resting", "robots"):
            found["resting"][" ".join(item.summary()["detail"]) or "unknown"] += 1
    return {host: {key: dict(sorted(values.items())) for key, values in found.items() if values or key != "resting"}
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
             "marks": list(item.marks), "href": item.picked.href, "dataset_id": item.picked.dataset_id,
             "level": None if item.picked.level == "none" else item.picked.level, "queue": item.picked.queue}
            for item in probed if isinstance(item.found, Draft)]


def office_publishers(conn: psycopg.Connection) -> dict[str, list[list[Any]]]:
    """Per host of :data:`OFFICE_HOSTS`: the five most frequent publishers of the entries with a resource there."""
    found: dict[str, list[list[Any]]] = {}
    for host, publisher, count in conn.execute(_BY_HOST, {"hosts": list(OFFICE_HOSTS)}):
        names = found.setdefault(host, [])
        if len(names) < 5:
            names.append([str(publisher or "-").strip()[:120], count])
    return found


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
            by_host = office_publishers(conn)
            remembered = robots_memory(conn)
    except psycopg.Error as error:
        # The class only: the text of a database error names the host and address of the database.
        print(f"Postgres nicht erreichbar ({type(error).__name__})", flush=True)
        return 3
    titles = count_titles(candidates, scope, rules.statistics_publishers)
    titles["office_hosts"] = by_host
    print(f"Bestand: {len(candidates)} Eintraege mit Tabelle; gebaute Ebenen: "
          + (", ".join(f"{c} {lv}" for c, lv in sorted(scope.built)) or "keine"), flush=True)
    for state, country, n in titles["taken"]:
        print(f"  die Warteschlange naehme: {state} {country} {n}", flush=True)
    annual = sum(n for _, kind, _, n in titles["stands"] if kind == "annual")
    print(f"  Gebietsstand ohne Jahr im Titel: {annual}; GS: {titles['gs'] or 'keine'}", flush=True)
    print("  Statistikaemter der Liste (not_geodata): "
          + ", ".join(f"{name} {n}" for name, n in titles["offices"].items()), flush=True)
    for host, names in by_host.items():
        print(f"  Herausgeber an {host}: " + "; ".join(f"{name} {n}" for name, n in names), flush=True)
    sampler = Sampler(candidates, scope, args.seed, args.max_tables)
    outside = [name for name, _, queue in STRATA if not queue]
    print(f"Stichprobe: moeglich je Schicht {sampler.eligible}; ausserhalb der Warteschlange: {', '.join(outside)}",
          flush=True)

    def report(item: Probed) -> None:
        s = item.summary()
        detail = f" {' '.join(s['detail'])}" if s["detail"] else ""
        size = f", {s['size_kb']} KB" if s["size_kb"] is not None else ""
        print(f"  {s['number']} {s['stratum']}{'' if s['queue'] else ' (nicht Warteschlange)'} {s['host']}: "
              f"{s['code']}{detail}{size}, Merkmale {','.join(s['marks']) or 'keine'}", flush=True)

    try:
        probed = asyncio.run(probe_sample(sampler, open_gateway, hosts, time.monotonic() + 60 * args.minutes,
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
        rest = f", Ruhe {found['resting']}" if found.get("resting") else ""
        print(f"  {host}: Status {found['status']}, Merkmale {found['marks']}{rest}", flush=True)
    rest = {host: found["resting"] for host, found in heads.items() if found.get("resting")}
    print(f"Ruhe der Hosts (Stufe 1): {rest or '-'}", flush=True)
    now_refused = {item.picked.host for item in probed if item.code == "robots"}
    refused_hosts = robots_hosts(candidates, scope, now_refused | set(remembered))

    def since(host: str) -> str:
        return "+".join(word for word, yes in (("jetzt", host in now_refused), ("gemerkt", host in remembered)) if yes)

    print("Verbot aus robots.txt, Tabellen der Warteschlange dort (nimmt keine): "
          + (", ".join(f"{host} {n} ({since(host)})" for host, n in refused_hosts.items()) or "-"), flush=True)
    if args.json is not None:
        strata = {name: {"queue": queue, "most": most, "eligible": sampler.eligible[name],
                         "probed": sum(1 for p in probed if p.picked.stratum == name),
                         "drafts": sum(1 for d in drafts if d["stratum"] == name)} for name, most, queue in STRATA}
        document = {"titles": titles, "strata": strata, "probed": len(probed), "drafts": len(drafts),
                    "codes": dict(sorted(codes.items())), "heads": heads, "rest": rest,
                    "robots_hosts": {host: {"queue_tables": n, "now": host in now_refused,
                                            "remembered": host in remembered} for host, n in refused_hosts.items()},
                    "tables": [p.summary() for p in probed]}
        args.json.write_text(json.dumps(document, indent=1, ensure_ascii=False), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
