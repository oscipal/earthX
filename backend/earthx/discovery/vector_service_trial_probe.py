"""The probes of the trial of feature services (A4b, a4b-a12c-vektoren.md §10): which services reach an import.

``python -m earthx.discovery.vector_service_trial_probe --max-services 10 --drafts /tmp/service-drafts.json`` in the
container of the worker, before ``python -m earthx.jobs.display_trial --profile vector-service``, which takes the drafts
(`jobs` may not import `discovery`). It picks feature services (WFS, OGC API Features) of published listed entries whose
licence allows a vector (never K5), one per host, and runs the probe of the step on each
(:func:`~earthx.discovery.display_probe.probe_vector_service`): capabilities, the number, the first page, through
``gateway`` with robots.txt, one connection per host 1 s apart and the limits of ``hosts.yaml``. The probe gets the
title of the resource and the title, keywords and identifier of the entry, as in the step (A24 §6.1), and the output
counts per rule how the type was chosen; ``--ambiguous-first`` asks first the hosts of entries whose last probe ended in
``type_ambiguous``, on each host the address that most of them share. Each address is probed with the keys of **one** of
its entries; the capabilities it read then judge every entry with ``type_ambiguous`` on that service, read as the count
``a24-typen`` reads them (:func:`~earthx.discovery.type_survey.ambiguous_entries`, A24 §6.4), without another request.

It **writes nothing** to Postgres: the connection is read-only. The drafts file holds addresses: it belongs inside the
container (``/tmp``), never in the folder of the output. The output names hosts, codes and numbers, never an address, a
type name, a dataset id or a title.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any

import psycopg

from earthx.catalog.datasets import registry
from earthx.catalog.display import DisplayKind, DisplayRules, read_display_rules
from earthx.catalog.display_profiles import DisplayProfile
from earthx.catalog.display_store import grant_of_ref
from earthx.catalog.hosts import HostLimit
from earthx.catalog.licences import LicenceTerm, load_licences
from earthx.catalog.registry import ConfigError
from earthx.catalog.sources import read_sources
from earthx.discovery.display_fetch import Answer, Unanswered, labelled
from earthx.discovery.display_probe import Draft, Note, probe_vector_service
from earthx.discovery.display_queue import read_rows, service_counts
from earthx.discovery.display_run import OpenGateway, display_policy, gateway_fetch
from earthx.discovery.feature_capabilities import (
    ENTRY_COUNT,
    TYPE_RULES,
    entry_resource,
    oapif_start,
    service_key,
    service_kind,
    wfs_capabilities_url,
)
from earthx.discovery.raster_trial_probe import _crawl_delay, _write_private
from earthx.gateway import Gateway, GatewayError, host_of, user_agent_from_env
from earthx.logging import configure_logging

if TYPE_CHECKING:
    from earthx.discovery.type_survey import Entry

__all__ = ["FORMATS", "MAX_PAGES", "MAX_SERVICES", "PROFILE", "Probed", "Source", "capabilities_of", "entry_totals",
           "main", "pick_sources", "probe_sources", "services_entries", "type_counts", "with_counts", "with_entries"]

#: The profile `vector-service` (backend/catalog/profiles/display/vector-service.yaml); the profiles are not in the
#: image, a test holds the two together.
FORMATS = ("WFS", "WFSSRVC", "OGCWFS", "OGCAPIFEATURES")
PROFILE = DisplayProfile(
    name="vector-service", kind=DisplayKind.VECTOR, cost=3, per_run=200, probe_from="A4", formats=frozenset(FORMATS),
    media_types=frozenset({"application/vnd.ogc.wfs_xml"}), services=frozenset({"wfs"}), extensions=frozenset(),
    sniffed=frozenset(), max_bytes=2 * 1024**2,
)
#: The upper bound of the services of one trial (§10: at most ten, one per host); the probes may try a few more.
MAX_SERVICES = 10
MAX_PROBES = 40
#: The most pages of a draft the trial hands on (about 100 s at 1 s a page); a larger service is probed, not imported.
MAX_PAGES = 100
#: Probes at the same time; each on its own host, the gateway keeps one connection per host, 1 s apart.
BATCH = 5

# Plain `https` only; each address once; one per host (the trial asks no host twice), spread by a hash. A WFS by its format, by `SERVICE=WFS`, or OGC
# API Features by its format; the licence is judged in Python as the step does (`grant_of_ref`). With each address the
# keys of one of its entries (A24 §6.1); `%(ambiguous)s` puts the entries whose vector service was `type_ambiguous` first,
# and on a host the address most of them share (`shared`), as the count `a24-typen` takes its service (A24 §6.4).
_SOURCES = """
WITH r AS (
  SELECT e.dataset_id, coalesce(e.license_ref, '') AS licence,
         upper(regexp_replace(coalesce(d->>'format', ''), '[^A-Za-z0-9]', '', 'g')) AS fmt,
         d->>'href' AS href, d->>'title' AS resource_title, e.content ->> 'title' AS title,
         e.content -> 'keywords' AS keywords, s.extracted ->> 'identifier' AS identifier,
         s.extracted ->> 'landing_url' AS landing, e.content -> 'earthx:listing' ->> 'source_url' AS source_page,
         %(ambiguous)s AND EXISTS (SELECT 1 FROM public.earthx_display_check c WHERE c.dataset_id = e.dataset_id
                                    AND c.art = 'vector' AND c.profile = 'vector-service'
                                    AND c.reason = 'type_ambiguous') AS ambiguous
  FROM public.earthx_listed_entry e
  LEFT JOIN public.earthx_record_state s ON s.source_id = e.source_id AND s.source_key = e.source_key
  CROSS JOIN LATERAL jsonb_array_elements(CASE WHEN jsonb_typeof(e.content -> 'earthx:distributions') = 'array'
                                               THEN e.content -> 'earthx:distributions' ELSE '[]'::jsonb END) d
  WHERE e.state = 'published'
), f AS (
  SELECT DISTINCT ON (href) href, fmt, licence, resource_title, title, keywords, identifier, landing, source_page,
         ambiguous, count(*) FILTER (WHERE ambiguous) OVER (PARTITION BY href) AS shared,
         lower(substring(href from '^https://([^/:?#@]+)')) AS host, md5(dataset_id || %(seed)s) AS spread
  FROM r
  WHERE href ~ '^https://[^/?#\\s@]+([/?#]|$)'
    AND (fmt = ANY(%(formats)s) OR href ~* '[?&]service=wfs(&|$)')
  ORDER BY href, NOT ambiguous, md5(dataset_id || %(seed)s)
), ranked AS (
  SELECT f.*, row_number() OVER (PARTITION BY host ORDER BY NOT ambiguous, shared DESC, spread) AS nth
  FROM f WHERE host IS NOT NULL
)
SELECT host, fmt, licence, href, resource_title, title, keywords, identifier, landing, source_page, ambiguous
FROM ranked WHERE nth = 1 ORDER BY NOT ambiguous, spread LIMIT %(limit)s
"""


@dataclass(frozen=True, slots=True)
class Source:
    """A service to probe: host, format and address, the resource as the step hands it to the probe (its title and the
    keys of its entry, A24 §6.1), whether the last probe of the entry ended in ``type_ambiguous`` and the entries with
    ``type_ambiguous`` on its service, which the capabilities judge as well (A24 §6.4)."""

    host: str
    fmt: str
    href: str
    resource: Mapping[str, Any] = field(default_factory=dict)
    ambiguous: bool = False
    entries: tuple[Entry, ...] = ()


@dataclass(frozen=True, slots=True)
class Probed:
    """One service and what its probe found; the address stays in this process and in the drafts file."""

    host: str
    service: str
    found: Draft | Note
    ambiguous: bool = False
    #: What the rules choose for each entry with ``type_ambiguous`` on the service (``entry_counts``), if it had any.
    entries: Mapping[str, Any] | None = None

    def summary(self) -> dict[str, Any]:
        """Host, kind of service, code and numbers, nothing that names the service or its type."""
        head: dict[str, Any] = {"host": self.host, "service": self.service, "ambiguous_before": self.ambiguous}
        if self.entries is not None:
            head["entries"] = dict(self.entries)
        if isinstance(self.found, Note):
            return {**head, "code": self.found.reason, "detail": list(self.found.detail)}
        return {**head, "code": "draft", "pages": self.found.pages, "type_by": self.found.type_by,
                "types": len(self.found.types) or 1}


def pick_sources(
    conn: psycopg.Connection, count: int, seed: str, terms: Mapping[str, LicenceTerm], rules: DisplayRules,
    ambiguous_first: bool = False,
) -> tuple[list[Source], int]:
    """At most ``count`` services whose licence allows a vector, one per host, with the keys of one of their entries
    (``ambiguous_first``: of an entry that was ``type_ambiguous``, and those hosts first); and how many were left out for
    their licence."""
    rows = conn.execute(_SOURCES, {"seed": seed, "limit": 4 * count, "formats": list(FORMATS),
                                   "ambiguous": ambiguous_first}).fetchall()
    picked: list[Source] = []
    refused = 0
    for host, fmt, licence, href, resource_title, title, keywords, identifier, landing, source_page, ambiguous in rows:
        tier = grant_of_ref(licence, terms, rules).tier
        if tier is None or not tier.allows(DisplayKind.VECTOR):
            refused += 1
            continue
        if len(picked) < count:
            resource = entry_resource({"title": resource_title}, title, keywords, identifier, [landing, source_page])
            picked.append(Source(host, fmt, href, resource, bool(ambiguous)))
    return picked, refused


def capabilities_of(href: str, fmt: str) -> str:
    """The address the probe reads first, as the count names a service: the capabilities of a WFS, the collection or
    list of OGC API Features."""
    return oapif_start(href)[1] if service_kind(href, fmt) == "oapif" else wfs_capabilities_url(href)


def services_entries(conn: psycopg.Connection) -> Mapping[str, int]:
    """Per service (:func:`~earthx.discovery.feature_capabilities.service_key`), the published entries whose first
    feature service it is, as the queue counts them (A24b §10.1)."""
    return service_counts(read_rows(conn), {PROFILE.name: PROFILE})[1]


def with_counts(sources: Sequence[Source], counts: Mapping[str, int]) -> list[Source]:
    """``sources``, each resource with the number of entries at its service, as the queue hands it to the probe."""
    return [replace(source, resource={**source.resource, ENTRY_COUNT: counts.get(
        service_key(source.href, service_kind(source.href, source.fmt) == "oapif"))}) for source in sources]


def with_entries(sources: Sequence[Source], shared: Mapping[str, tuple[Entry, ...]]) -> list[Source]:
    """``sources``, each with the entries ``shared`` lists for its capabilities address."""
    return [replace(source, entries=shared.get(capabilities_of(source.href, source.fmt), ())) for source in sources]


def _judged(body: bytes, kind: str, entries: Sequence[Entry]) -> dict[str, Any]:
    # Here, not at the top: `type_survey` imports this module for the profile.
    from earthx.discovery.type_survey import entry_counts

    try:
        return entry_counts(body, kind, entries)
    except Exception:  # a broken document must not end the trial; only a code is kept
        return {"entries": len(entries), "code": "count_error"}


async def probe_sources(
    sources: Sequence[Source], open_gateway: OpenGateway, hosts: Mapping[str, HostLimit],
    rules: DisplayRules, want: int, report: Callable[[int, Probed], None] = lambda _index, _probed: None,
    pages: tuple[int, int] = (1, MAX_PAGES),
) -> list[tuple[Probed, str]]:
    """The probe of the step on ``sources`` in their order, :data:`BATCH` at a time, until ``want`` drafts with
    between ``pages`` pages (least and most). A host that asks for a Crawl-delay above ``max_crawl_delay`` gives
    ``crawl_delay`` as in the step. Each result with the address of its resource (for nothing but the drafts)."""
    checked = []
    for source in sources:
        try:
            checked.append(replace(source, host=host_of(source.href)))
        except (ValueError, GatewayError):
            continue
    if not checked:
        return []
    probed: list[tuple[Probed, str]] = []
    # Without paths in the lines of the gateway, as the pages of the child (`readers.vector_source`).
    policy = replace(display_policy(frozenset(source.host for source in checked), hosts, probe=True,
                                    max_bytes=PROFILE.max_bytes), log_paths=False)
    async with open_gateway(policy) as gateway:
        fetch = labelled("service", gateway_fetch(gateway, "service"))

        async def one(source: Source) -> tuple[Probed, str]:
            host, href = source.host, source.href
            kind = service_kind(href, source.fmt)
            read: list[Answer] = []

            async def keep(url: str, **options: Any) -> Answer:
                answer = await fetch(url, **options)
                if not read:
                    read.append(answer)
                return answer

            try:
                found: Draft | Note = await probe_vector_service({**source.resource, "href": href, "format": source.fmt},
                                                                 PROFILE, keep)
            except Unanswered as error:
                # The class behind `gateway` tells a source that answered too much from one that redirected (A24 §6.4).
                found = Note(error.reason, (error.cause,) if error.reason == "gateway" and error.cause else ())
            except Exception:  # one broken answer must not end the trial; only a code is kept
                found = Note("probe_error")
            if isinstance(found, Draft) and _crawl_delay(gateway, host) > rules.max_crawl_delay:
                found = Note("crawl_delay")
            entries: dict[str, Any] | None = None
            if source.entries:
                capabilities = read[0] if read else None
                entries = (await asyncio.to_thread(_judged, capabilities.body, kind, source.entries)
                           if capabilities is not None and capabilities.status == 200
                           and len(capabilities.body) <= PROFILE.max_bytes
                           else {"entries": len(source.entries), "code": "not_read"})
            return Probed(host, kind, found, source.ambiguous, entries), href

        for start in range(0, len(checked), BATCH):
            for result in await asyncio.gather(*(one(source) for source in checked[start:start + BATCH])):
                probed.append(result)
                report(len(probed), result[0])
            if len(_fitting(probed, *pages)) >= want:
                break
    return probed


def type_counts(probed: Sequence[Probed]) -> dict[str, dict[str, dict[str, int]]]:
    """Per rule the drafts whose type it chose, and ``type_ambiguous`` by its details together (A24 §6.1); over all
    probes and over those of entries that were ``type_ambiguous`` before."""

    def count(items: Sequence[Probed]) -> dict[str, dict[str, int]]:
        by = Counter(item.found.type_by or "" for item in items if isinstance(item.found, Draft))
        left = Counter(" ".join(item.found.detail) for item in items
                       if isinstance(item.found, Note) and item.found.reason == "type_ambiguous")
        return {"type_by": {rule: by[rule] for rule in TYPE_RULES if by[rule]}, "type_ambiguous": dict(sorted(left.items()))}

    return {"all": count(probed), "ambiguous_before": count([item for item in probed if item.ambiguous])}


def entry_totals(probed: Sequence[Probed]) -> dict[str, Any]:
    """The entries with ``type_ambiguous`` on the services probed: how many, what the probe chooses for them and how many
    each way of ``uuid`` names exactly one type; over the services whose capabilities were read."""
    judged = [item.entries for item in probed if item.entries is not None]
    read = [counts for counts in judged if counts.get("code") == "ok"]
    return {"entries": sum(counts["entries"] for counts in judged), "entries_judged": sum(c["entries"] for c in read),
            "chosen": dict(sorted(sum((Counter(c["chosen"]) for c in read), Counter()).items())),
            "uuid_one": {name: sum(c["uuid_one"][name] for c in read) for name in (read[0]["uuid_one"] if read else ())}}


def _entries_line(counts: Mapping[str, Any]) -> str:
    if counts.get("code") != "ok":
        return f"{counts['entries']} Eintraege mit type_ambiguous am Dienst, {counts.get('code')}"
    chosen = " ".join(f"{k}:{v}" for k, v in counts["chosen"].items()) or "-"
    ways = " ".join(f"{k}:{v}" for k, v in counts["uuid_one"].items())
    return f"{counts['entries']} Eintraege mit type_ambiguous am Dienst, Probe waehlt {chosen}, eindeutig {ways}"


def _fitting(probed: Sequence[tuple[Probed, str]], least: int, most: int) -> list[tuple[Probed, Draft]]:
    # A block (A24b) reckons pages from the number of its types, not from a count (§10.3): it goes on whatever that
    # sum, and the child stops it at its own budget of pages for all types together.
    return [(item, item.found) for item, _ in probed
            if isinstance(item.found, Draft) and (bool(item.found.types) or least <= (item.found.pages or 0) <= most)]


def _drafts(
    probed: Sequence[tuple[Probed, str]], want: int, max_pages: int = MAX_PAGES, min_pages: int = 1
) -> list[dict[str, Any]]:
    """The drafts for the child: at most ``want`` of ``min_pages`` to ``max_pages``, blocks of all types first, then
    fewest pages first; the address is the one the import pages through (the ``endpoint`` of the block)."""
    drafts = _fitting(probed, min_pages, max_pages)
    drafts.sort(key=lambda pair: (not pair[1].types, pair[1].pages or 0))
    return [{"host": item.host, "format": item.service, "pages": found.pages, "href": found.address.endpoint,
             **({"types": dict(found.types)} if found.types else {})} for item, found in drafts[:want]]


def _parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m earthx.discovery.vector_service_trial_probe",
                                     description=__doc__.splitlines()[0])
    parser.add_argument("--max-services", type=int, default=MAX_SERVICES,
                        help=f"stop once this many services can be imported, 1 to {MAX_SERVICES}")
    parser.add_argument("--max-probes", type=int, default=20,
                        help=f"at most this many probes (hosts), 1 to {MAX_PROBES}")
    parser.add_argument("--max-pages", type=int, default=MAX_PAGES,
                        help=f"hand on only services of at most this many pages, 1 to {MAX_PAGES}")
    parser.add_argument("--min-pages", type=int, default=1,
                        help="hand on only services of at least this many pages (a trial of paging: 2)")
    parser.add_argument("--drafts", type=Path, required=True, help="the drafts for the child (holds addresses)")
    parser.add_argument("--json", type=Path, default=None, help="also write the counts as JSON (no addresses)")
    parser.add_argument("--seed", default="a4b", help="which services: another seed picks others")
    parser.add_argument("--ambiguous-first", action="store_true",
                        help="first the hosts of entries whose last probe ended in type_ambiguous (A24)")
    args = parser.parse_args(argv)
    if not 1 <= args.max_services <= MAX_SERVICES:
        parser.error(f"--max-services lies between 1 and {MAX_SERVICES}")
    if not 1 <= args.max_probes <= MAX_PROBES:
        parser.error(f"--max-probes lies between 1 and {MAX_PROBES}")
    if not 1 <= args.max_pages <= MAX_PAGES:
        parser.error(f"--max-pages lies between 1 and {MAX_PAGES}")
    if not 1 <= args.min_pages <= args.max_pages:
        parser.error("--min-pages lies between 1 and --max-pages")
    return args


def main(argv: list[str] | None = None, open_gateway: OpenGateway = Gateway) -> int:
    args = _parse_args(sys.argv[1:] if argv is None else argv)
    configure_logging()
    # The output is attached to a PR: the lines of each request (with the digest of a query) stay out of it.
    logging.getLogger("earthx.gateway").setLevel(logging.WARNING)
    try:
        user_agent_from_env()
        rules = read_display_rules()
        hosts = registry().host_limits
        terms = load_licences(read_sources()).terms
    except (ValueError, ConfigError) as error:
        print(f"Dienst-Proben: {error}", flush=True)
        return 1
    try:
        with psycopg.connect(autocommit=True, connect_timeout=10, application_name="earthx-service-trial") as conn:
            conn.execute("SET default_transaction_read_only = on")
            sources, refused = pick_sources(conn, args.max_probes, args.seed, terms, rules, args.ambiguous_first)
            sources = with_counts(sources, services_entries(conn))
            if args.ambiguous_first:
                from earthx.discovery.type_survey import ambiguous_entries  # here: it imports this module

                sources = with_entries(sources, ambiguous_entries(conn, [source.host for source in sources]))
    except psycopg.Error as error:
        # The class only: the text of a database error names the host and address of the database.
        print(f"Postgres nicht erreichbar ({type(error).__name__})", flush=True)
        return 3
    print(f"Dienst-Proben: bis {len(sources)} Dienste, je Host einer, Ziel {args.max_services} Entwuerfe;"
          f" {refused} ohne Lizenz fuer Vektoren ausgelassen;"
          f" {sum(source.ambiguous for source in sources)} vorher type_ambiguous", flush=True)

    def report(index: int, item: Probed) -> None:
        summary = item.summary()
        before = " (vorher type_ambiguous)" if item.ambiguous else ""
        if summary["code"] == "draft":
            print(f"  {index} {item.host} {item.service}: Entwurf, {summary['pages']} Seiten, Typ ueber"
                  f" {summary['type_by']}, {summary['types']} Typen{before}", flush=True)
        else:
            detail = f" {' '.join(summary['detail'])}" if summary["detail"] else ""
            print(f"  {index} {item.host} {item.service}: {summary['code']}{detail}{before}", flush=True)
        if item.entries is not None:
            print(f"     {_entries_line(item.entries)}", flush=True)

    try:
        probed = asyncio.run(probe_sources(sources, open_gateway, hosts, rules, args.max_services, report,
                                                  (args.min_pages, args.max_pages)))
    except Exception as error:  # the class only: a message may quote an address
        print(f"Dienst-Proben abgebrochen ({type(error).__name__})", flush=True)
        return 4
    drafts = _drafts(probed, args.max_services, args.max_pages, args.min_pages)
    _write_private(args.drafts, json.dumps(drafts))
    codes = Counter(item.summary()["code"] for item, _ in probed)
    print("Proben je Code: " + (", ".join(f"{code} {n}" for code, n in sorted(codes.items())) or "keine"), flush=True)
    rules_found = type_counts([item for item, _ in probed])
    for scope, label in (("all", "alle Proben"), ("ambiguous_before", "vorher type_ambiguous")):
        counted = rules_found[scope]
        print(f"Typ je Regel ({label}): " + (", ".join(f"{r} {n}" for r, n in counted["type_by"].items()) or "keine")
              + "; type_ambiguous je Einzelheit: "
              + (", ".join(f"{d} {n}" for d, n in counted["type_ambiguous"].items()) or "keine"), flush=True)
    on_services = entry_totals([item for item, _ in probed])
    if args.ambiguous_first:
        print(f"Eintraege mit type_ambiguous an den geprobten Diensten: {on_services['entries']}, beurteilt"
              f" {on_services['entries_judged']}; Probe waehlt "
              + (", ".join(f"{k} {v}" for k, v in on_services["chosen"].items()) or "keine") + "; eindeutig "
              + (", ".join(f"{k} {v}" for k, v in on_services["uuid_one"].items()) or "keine"), flush=True)
    larger = sum(isinstance(item.found, Draft) and not item.found.types and (item.found.pages or 0) > args.max_pages
                 for item, _ in probed)
    smaller = sum(isinstance(item.found, Draft) and not item.found.types and (item.found.pages or 0) < args.min_pages
                  for item, _ in probed)
    print(f"Entwuerfe: {len(drafts)} aus {len(probed)} Proben; {larger} ueber {args.max_pages} und {smaller} unter"
          f" {args.min_pages} Seiten nur geprobt", flush=True)
    if args.json is not None:
        document = {"probed": len(probed), "drafts": len(drafts), "refused_licence": refused, "over_pages": larger,
                    "under_pages": smaller,
                    "codes": dict(sorted(codes.items())), "types": rules_found, "entries_on_services": on_services,
                    "services": [item.summary() for item, _ in probed]}
        args.json.write_text(json.dumps(document, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
