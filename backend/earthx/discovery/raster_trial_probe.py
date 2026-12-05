"""The probes of the raster trial (A14a, a14-raster-dateien.md §10a; P1, Otto 05.12.2026): which files reach a copy.

``python -m earthx.discovery.raster_trial_probe --want N --drafts /tmp/raster-drafts.json --json /run/raster-probe.json``
in the container of the worker, before :mod:`earthx.jobs.raster_trial`, which takes the drafts (`jobs` may not import
`discovery`). It picks raster files of published listed entries, addresses with a raster extension first and one per
host before a second of the same host, and runs the probe of the step on each, as the step does: ``HEAD`` and the first
16 KB (:func:`~earthx.discovery.display_probe.head_raster_file` without a job), through ``gateway`` with robots.txt, one
connection per host and the limits of ``hosts.yaml``. It stops once ``N`` drafts can be copied (at most 2 GB or of
unknown size) or ``--max-probes`` files are probed.

It **writes nothing** to Postgres: the connection is read-only and the turns per host stay in this process. The drafts
file holds addresses: it belongs inside the container (``/tmp``), never in the folder of the output. The output names
hosts, codes and numbers, never an address, a dataset id or a title.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import sys
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import psycopg

from earthx.catalog.datasets import registry
from earthx.catalog.display import DisplayRules, read_display_rules
from earthx.catalog.hosts import HostLimit
from earthx.catalog.registry import ConfigError
from earthx.discovery.display_fetch import Unanswered, labelled
from earthx.discovery.display_probe import Draft, Note, head_raster_file
from earthx.discovery.display_run import OpenGateway, display_policy, gateway_fetch
from earthx.gateway import Gateway, GatewayError, host_of, user_agent_from_env
from earthx.logging import configure_logging

__all__ = ["EXTENSIONS", "FORMATS", "Probed", "main", "pick_sources", "probe_sources"]

#: The formats and extensions of the profile `raster-file` (backend/catalog/profiles/display/raster-file.yaml), as the
#: count reads them; the profiles are not in the image, a test holds the two together.
FORMATS = ("TIFF", "TIF", "GEOTIFF", "COG", "JPEG2000", "JP2", "ASCIIGRID", "AAIGRID", "GRIDASCII", "ASC",
           "ESRIASCIIGRID", "IMG", "HFA", "ERDASIMAGINE")
EXTENSIONS = (".tif", ".tiff", ".jp2", ".asc", ".img")
#: Files of one host at most: a host with good files may fill in where others gave none.
PER_HOST = 3
#: The upper bound of the probes of one trial.
MAX_PROBES = 200
#: Probes at the same time; the gateway keeps one connection per host, 1 s apart.
BATCH = 8
#: Direct reads over the limit at most, after the copies: a direct read may make many requests (F4).
MAX_DIRECT = 2
#: What a probe may read at most (`probe.max_bytes` of the profile); the Range asks for 16 KB.
PROBE_BYTES = 2 * 1024**2

# Plain `https` only; each address once; extension first, then the first file of every host before a second one.
_SOURCES = """
WITH r AS (
  SELECT e.dataset_id,
         upper(regexp_replace(coalesce(d->>'format', ''), '[^A-Za-z0-9]', '', 'g')) AS fmt,
         d->>'href' AS href
  FROM public.earthx_listed_entry e,
       jsonb_array_elements(CASE WHEN jsonb_typeof(e.content -> 'earthx:distributions') = 'array'
                                 THEN e.content -> 'earthx:distributions' ELSE '[]'::jsonb END) d
  WHERE e.state = 'published'
), f AS (
  SELECT DISTINCT ON (href) href, fmt, lower(substring(href from '^https://([^/:?#@]+)')) AS host,
         lower(split_part(split_part(href, '#', 1), '?', 1)) ~ %(extensions)s AS ext
  FROM r
  WHERE href ~ '^https://[^/?#\\s@]+([/?#]|$)'
  ORDER BY href, (fmt = ANY(%(formats)s)) DESC, md5(dataset_id || %(seed)s)
), ranked AS (
  SELECT host, fmt, href, ext, md5(href || %(seed)s) AS spread,
         row_number() OVER (PARTITION BY host ORDER BY ext DESC, md5(href || %(seed)s)) AS nth
  FROM f
  WHERE host IS NOT NULL AND (fmt = ANY(%(formats)s) OR ext)
)
SELECT host, fmt, href FROM ranked WHERE nth <= %(per_host)s ORDER BY nth, ext DESC, spread LIMIT %(limit)s
"""
_EXTENSION_PATTERN = r"\.(" + "|".join(name.lstrip(".") for name in EXTENSIONS) + r")$"
_MB = 1024**2


@dataclass(frozen=True, slots=True)
class Probed:
    """One file and what its probe found; the address stays in this process and in the drafts file."""

    host: str
    href: str
    found: Draft | Note

    def copyable(self, limit: int) -> bool:
        """A draft the child may copy: at most ``limit`` or of unknown size (a larger one is only read in place)."""
        raster = self.found.raster if isinstance(self.found, Draft) else None
        return raster is not None and (raster.size is None or raster.size <= limit)

    def summary(self) -> dict[str, Any]:
        """Host, code and numbers, nothing that names the file."""
        if isinstance(self.found, Note):
            return {"host": self.host, "code": self.found.reason, "detail": list(self.found.detail)}
        raster = self.found.raster
        assert raster is not None
        size = None if raster.size is None else round(raster.size / _MB, 1)
        return {"host": self.host, "code": "draft", "mode": raster.mode, "format": raster.format, "size_mb": size}


def pick_sources(conn: psycopg.Connection, count: int, seed: str) -> list[str]:
    """At most ``count`` addresses, in the order they are probed."""
    rows = conn.execute(_SOURCES, {"seed": seed, "limit": count, "formats": list(FORMATS), "per_host": PER_HOST,
                                   "extensions": _EXTENSION_PATTERN}).fetchall()
    return [row[2] for row in rows]


def _crawl_delay(gateway: object, host: str) -> float:
    ask = getattr(gateway, "crawl_delay", None)
    return float(ask(host) or 0.0) if callable(ask) else 0.0


async def probe_sources(
    sources: Sequence[str], open_gateway: OpenGateway, hosts: Mapping[str, HostLimit],
    rules: DisplayRules, want: int, report: Callable[[int, Probed], None] = lambda _index, _probed: None,
) -> list[Probed]:
    """The probe of the step on ``sources`` in their order, :data:`BATCH` at a time, until ``want`` drafts can be
    copied; a host that asks for a Crawl-delay above ``max_crawl_delay`` gives ``crawl_delay`` as in the step."""
    checked = []
    for href in sources:
        try:
            checked.append((host_of(href), href))
        except (ValueError, GatewayError):
            continue
    if not checked:
        return []
    probed: list[Probed] = []
    # Without paths in the lines of the gateway, as the download of the child (`readers.vector_source`).
    policy = replace(display_policy(frozenset(host for host, _ in checked), hosts, probe=True, max_bytes=PROBE_BYTES),
                     log_paths=False)
    async with open_gateway(policy) as gateway:
        fetch = labelled("file", gateway_fetch(gateway, "file"))

        async def one(host: str, href: str) -> Probed:
            try:
                found: Draft | Note = await head_raster_file({"href": href}, fetch, rules=rules)
            except Unanswered as error:
                found = Note(error.reason)
            except Exception:  # one broken answer must not end the trial; only a code is kept
                found = Note("probe_error")
            if isinstance(found, Draft) and _crawl_delay(gateway, host) > rules.max_crawl_delay:
                found = Note("crawl_delay")
            return Probed(host, href, found)

        for start in range(0, len(checked), BATCH):
            for result in await asyncio.gather(*(one(host, href) for host, href in checked[start:start + BATCH])):
                probed.append(result)
                report(len(probed), result)
            if sum(item.copyable(rules.max_raster_bytes) for item in probed) >= want:
                break
    return probed


def _drafts(probed: Sequence[Probed], want: int, limit: int) -> list[dict[str, Any]]:
    """The drafts for the child: at most ``want`` copies, smallest first and of unknown size last (F13), then at most
    :data:`MAX_DIRECT` read in place over ``limit``, so that no direct read pushes a copy out."""
    drafts = [item for item in probed if isinstance(item.found, Draft)]
    copies = [item for item in drafts if item.copyable(limit)][:want]
    direct = [item for item in drafts if not item.copyable(limit)][:MAX_DIRECT]

    def row(item: Probed) -> dict[str, Any]:
        raster = item.found.raster  # type: ignore[union-attr]
        assert raster is not None
        return {"host": item.host, "format": raster.format, "mode": raster.mode, "size": raster.size,
                "href": item.href}

    by_size = sorted((row(item) for item in copies), key=lambda draft: (draft["size"] is None, draft["size"] or 0))
    return by_size + [row(item) for item in direct]


def _parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m earthx.discovery.raster_trial_probe",
                                     description=__doc__.splitlines()[0])
    parser.add_argument("--want", type=int, required=True, help="stop once this many drafts can be copied, 1 to 50")
    parser.add_argument("--max-probes", type=int, default=80, help=f"at most this many probes, 1 to {MAX_PROBES}")
    parser.add_argument("--drafts", type=Path, required=True, help="the drafts for the child (holds addresses)")
    parser.add_argument("--json", type=Path, default=None, help="also write the counts as JSON (no addresses)")
    parser.add_argument("--seed", default="a14", help="which files: another seed picks others")
    args = parser.parse_args(argv)
    if not 1 <= args.want <= 50:
        parser.error("--want lies between 1 and 50")
    if not 1 <= args.max_probes <= MAX_PROBES:
        parser.error(f"--max-probes lies between 1 and {MAX_PROBES}")
    return args


def _write_private(path: Path, text: str) -> None:
    """``text`` into ``path``, readable by this user only."""
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0), 0o600)
    os.fchmod(descriptor, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as file:
        file.write(text)


def main(argv: list[str] | None = None, open_gateway: OpenGateway = Gateway) -> int:
    args = _parse_args(sys.argv[1:] if argv is None else argv)
    configure_logging()
    # The output is attached to a PR: the lines of each request (with the digest of a query) stay out of it.
    logging.getLogger("earthx.gateway").setLevel(logging.WARNING)
    try:
        user_agent_from_env()
        rules = read_display_rules()
        hosts = registry().host_limits
    except (ValueError, ConfigError) as error:
        print(f"Raster-Proben: {error}", flush=True)
        return 1
    try:
        with psycopg.connect(autocommit=True, connect_timeout=10, application_name="earthx-raster-trial") as conn:
            conn.execute("SET default_transaction_read_only = on")
            sources = pick_sources(conn, args.max_probes, args.seed)
    except psycopg.Error as error:
        # The class only: the text of a database error names the host and address of the database.
        print(f"Postgres nicht erreichbar ({type(error).__name__})", flush=True)
        return 3
    print(f"Raster-Proben: bis {len(sources)} Dateien, Ziel {args.want} kopierbare Entwuerfe", flush=True)

    def report(index: int, item: Probed) -> None:
        summary = item.summary()
        if summary["code"] == "draft":
            size = "?" if summary["size_mb"] is None else f"{summary['size_mb']} MB"
            print(f"  {index} {item.host}: {summary['mode']} {summary['format']} {size}", flush=True)
        else:
            detail = f" {' '.join(summary['detail'])}" if summary["detail"] else ""
            print(f"  {index} {item.host}: {summary['code']}{detail}", flush=True)

    try:
        probed = asyncio.run(probe_sources(sources, open_gateway, hosts, rules, args.want, report))
    except Exception as error:  # the class only: a message may quote an address
        print(f"Raster-Proben abgebrochen ({type(error).__name__})", flush=True)
        return 4
    drafts = _drafts(probed, args.want, rules.max_raster_bytes)
    _write_private(args.drafts, json.dumps(drafts))
    copies = sum(item.copyable(rules.max_raster_bytes) for item in probed)
    codes = Counter(item.summary()["code"] for item in probed)
    print("Proben je Code: " + (", ".join(f"{code} {n}" for code, n in sorted(codes.items())) or "keine"), flush=True)
    print(f"Entwuerfe: {len(drafts)} ({min(copies, args.want)} als Kopie) aus {len(probed)} Proben", flush=True)
    if copies < min(5, args.want):
        print(f"Weniger als {min(5, args.want)} kopierbare Entwuerfe: der Bestand gibt in {len(probed)} Proben"
              " nicht mehr her", flush=True)
    if args.json is not None:
        by_host: dict[str, Counter[str]] = {}
        for item in probed:
            by_host.setdefault(item.host, Counter())[item.summary()["code"]] += 1
        document = {"probed": len(probed), "drafts": len(drafts), "codes": dict(sorted(codes.items())),
                    "by_host": {host: dict(sorted(found.items())) for host, found in sorted(by_host.items())},
                    "files": [item.summary() for item in probed]}
        args.json.write_text(json.dumps(document, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
