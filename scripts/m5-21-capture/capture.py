#!/usr/bin/env python3
"""Raw answers of the three new harvest sources of M5-21, for their fixtures (docs/plans/m5/m5-21-neue-quellen.md §8).

One-time network step on Otto's machine (adr/0002), never in a cloud session or CI: every request goes through
`earthx.gateway` with robots.txt obeyed, one connection per host, 1 s apart (16 s at GeoSphere, 240 requests an hour).
From the repository root (service `m5-21-capture` of `docker-compose.yml`, which mounts this directory read-only and
`..\\earthx-ausgaben\\m5-21` as /out):

    docker compose run --build --rm m5-21-capture stac-index --roots 10   # the index and the roots of 10 catalogues
    docker compose run --build --rm m5-21-capture geosphere --resources 5  # the dataset list and 5 metadata answers
    docker compose run --build --rm m5-21-capture bev-atom                 # the service feed of the BEV

The answers go to /out/<source>/ unchanged, under numbered names that say nothing about their content. The console
shows only their shape: status codes, caching headers (present or not), field names with their JSON types and counts,
element names and link relations; text values never, with every digit of a form written as ``#``. It names no URL, no
identifier and no title, so it can be pasted into the pull request as it is.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from defusedxml import ElementTree as DefusedET

from earthx.gateway import Gateway, GatewayError, Policy, UpstreamError, host_of

STAC_INDEX = "https://stacindex.org/api/catalogs"
GEOSPHERE = "https://dataset.api.hub.geosphere.at/v1/datasets"
# The service feed the entry bev-als-dgm names (backend/catalog/datasets/bev-als-dgm.yaml, source.endpoint).
BEV_FEED = "https://data.bev.gv.at/geonetwork/srv/atom/describe/service?uuid=208cff7a-c8aa-42fe-bf4f-2b8156e37528"
OUT = Path("/out")
INTERVALS = {"stacindex.org": 1.0, "dataset.api.hub.geosphere.at": 16.0, "data.bev.gv.at": 1.0}
MAX_BYTES = 8 * 1024 * 1024
_DIGITS = re.compile(r"[0-9]")


def say(key: str, value: object) -> None:
    print(f"{key:52} {value}")


def policy(hosts: set[str]) -> Policy:
    return Policy(
        allowed_hosts=frozenset(hosts),
        max_connections_per_host=1,
        host_intervals={h: INTERVALS.get(h, 1.0) for h in hosts},
        min_interval_s=1.0,
        obey_robots=True,
        max_redirects=3,
        max_response_bytes=MAX_BYTES,
        read_timeout_s=30.0,
        retry_rate_limited=False,
    )


def form(text: str) -> str:
    """The form of a short code-like text (a version, a date), digits as ``#``; anything longer is only its length."""
    return _DIGITS.sub("#", text) if len(text) <= 24 and " " not in text else f"<text {len(text)}>"


def json_shape(value: Any, path: str, shapes: Counter[str], depth: int = 0) -> None:
    """``path: type`` for every field, lists merged as ``[]``; objects whose keys are paths or ids as ``{*}``."""
    kind = type(value).__name__
    shapes[f"{path}: {kind}"] += 1
    if depth > 6:
        return
    if isinstance(value, dict):
        keyed = len(value) > 20 or any("/" in k or _DIGITS.search(k) for k in value)
        for key, item in value.items():
            json_shape(item, f"{path}.{{*}}" if keyed else f"{path}.{key}", shapes, depth + 1)
    elif isinstance(value, list):
        for item in value:
            json_shape(item, f"{path}[]", shapes, depth + 1)


def say_json(name: str, body: Any) -> None:
    shapes: Counter[str] = Counter()
    json_shape(body, name, shapes)
    for line, count in sorted(shapes.items()):
        say(f"  {line}", count)


def say_values(name: str, values: list[Any]) -> None:
    """Counts of the forms of a field that holds codes (``isApi``, ``access``, ``type``, ``mode``, ``stac_version``)."""
    counted = Counter(form(v) if isinstance(v, str) else repr(v) for v in values)
    for value, count in sorted(counted.items()):
        say(f"  {name} = {value}", count)


def say_headers(name: str, headers: Any) -> None:
    lower = {k.lower(): v for k, v in headers.items()}
    say(f"{name} content-type", lower.get("content-type", "-").split(";")[0])
    for header in ("etag", "last-modified", "x-ratelimit-limit", "x-ratelimit-remaining"):
        say(f"{name} {header}", "yes" if header in lower else "no")


async def get(gateway: Gateway, url: str, name: str, target: Path) -> bytes | None:
    try:
        response = await gateway.get(url)
    except UpstreamError as error:
        say(f"{name} status", error.status_code)
        return None
    except GatewayError as error:
        say(f"{name} status", type(error).__name__)
        return None
    say(f"{name} status", response.status_code)
    say_headers(name, response.headers)
    target.write_bytes(response.content)
    return response.content


async def conditional(gateway: Gateway, url: str, name: str) -> None:
    first = await gateway.get(url)
    lower = {k.lower(): v for k, v in first.headers.items()}
    for header, condition in (("etag", "if-none-match"), ("last-modified", "if-modified-since")):
        if header in lower:
            try:
                answer = await gateway.get(url, headers={condition: lower[header]})
                say(f"{name} {condition}", answer.status_code)
            except UpstreamError as error:
                say(f"{name} {condition}", error.status_code)


async def stac_index(roots: int) -> int:
    folder = OUT / "stac-index"
    folder.mkdir(parents=True, exist_ok=True)
    async with Gateway(policy({host_of(STAC_INDEX)})) as gateway:
        raw = await get(gateway, STAC_INDEX, "index", folder / "index.json")
        if raw is None:
            return 1
        await conditional(gateway, STAC_INDEX, "index")
    body = json.loads(raw)
    say_json("index", body)
    entries = [e for e in body if isinstance(e, dict)] if isinstance(body, list) else []
    say("index entries", len(entries))
    for field in ("isApi", "access", "isPrivate"):
        say_values(field, [e.get(field) for e in entries])
    chosen = [e for e in entries if e.get("access") == "public" and isinstance(e.get("url"), str)]
    chosen = [e for e in chosen if e["url"].startswith("https://")][:roots]
    if not chosen:
        return 0
    async with Gateway(policy({host_of(e["url"]) for e in chosen})) as gateway:
        for number, entry in enumerate(chosen, 1):
            name = f"root-{number:03d} ({'api' if entry.get('isApi') else 'static'})"
            raw = await get(gateway, entry["url"], name, folder / f"root-{number:03d}.json")
            if raw is None:
                continue
            try:
                root = json.loads(raw)
            except ValueError:
                say(f"{name} json", "no")
                continue
            if isinstance(root, dict):
                say_values(f"{name} type", [root.get("type")])
                say_values(f"{name} stac_version", [root.get("stac_version")])
                classes = root.get("conformsTo") if isinstance(root.get("conformsTo"), list) else []
                say(f"{name} conformsTo", len(classes))
                for item in sorted(c for c in classes if isinstance(c, str)):
                    say(f"  class {item}", "")
                rels = Counter(
                    f"{link.get('rel')} {link.get('method', 'GET')}"
                    for link in root.get("links", [])
                    if isinstance(link, dict) and isinstance(link.get("rel"), str)
                )
                for rel, count in sorted(rels.items()):
                    say(f"  link {rel}", count)
    return 0


async def geosphere(resources: int) -> int:
    folder = OUT / "geosphere"
    folder.mkdir(parents=True, exist_ok=True)
    async with Gateway(policy({host_of(GEOSPHERE)})) as gateway:
        raw = await get(gateway, GEOSPHERE, "datasets", folder / "datasets.json")
        if raw is None:
            return 1
        body = json.loads(raw)
        say_json("datasets", body)
        values = list(body.values()) if isinstance(body, dict) else []
        for field in ("type", "mode"):
            say_values(field, [v.get(field) for v in values if isinstance(v, dict)])
        urls = [v["url"] for v in values if isinstance(v, dict) and isinstance(v.get("url"), str)]
        for number, url in enumerate(urls[:resources], 1):
            name = f"metadata-{number:03d}"
            raw = await get(gateway, f"{url}/metadata", name, folder / f"{name}.json")
            if raw is not None:
                say_json(name, json.loads(raw))
    return 0


def tag(element: Any) -> str:
    uri, _, local = element.tag[1:].partition("}") if element.tag.startswith("{") else ("", "", element.tag)
    return f"{{{uri}}}{local}" if uri else local


async def bev_atom() -> int:
    folder = OUT / "bev-atom"
    folder.mkdir(parents=True, exist_ok=True)
    async with Gateway(policy({host_of(BEV_FEED)})) as gateway:
        raw = await get(gateway, BEV_FEED, "service feed", folder / "service-feed.xml")
        if raw is None:
            return 1
    root = DefusedET.fromstring(raw)
    say("feed children", ", ".join(sorted({tag(child) for child in root})))
    entries = [child for child in root if tag(child).endswith("}entry")]
    say("entries", len(entries))
    children: Counter[str] = Counter()
    links: Counter[str] = Counter()
    for entry in entries:
        children.update({tag(child) for child in entry})
        for link in entry:
            if tag(link).endswith("}link"):
                links[f"rel={link.get('rel', '-')} type={link.get('type', '-')}"] += 1
    for name, count in sorted(children.items()):
        say(f"  entry child {name}", count)
    for name, count in sorted(links.items()):
        say(f"  link {name}", count)
    codes = Counter(
        form(child.text or "")
        for entry in entries
        for child in entry
        if tag(child).endswith("spatial_dataset_identifier_code")
    )
    say("distinct identifier codes", len(codes))
    say("entries per identifier code (most)", max(codes.values()) if codes else 0)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("source", choices=["stac-index", "geosphere", "bev-atom"])
    parser.add_argument("--roots", type=int, default=10, help="stac-index: roots of public catalogues to read")
    parser.add_argument("--resources", type=int, default=5, help="geosphere: metadata answers to read")
    args = parser.parse_args()
    if not (0 <= args.roots <= 50 and 0 <= args.resources <= 20):
        parser.error("--roots is 0 to 50, --resources 0 to 20")
    if args.source == "stac-index":
        return asyncio.run(stac_index(args.roots))
    if args.source == "geosphere":
        return asyncio.run(geosphere(args.resources))
    return asyncio.run(bev_atom())


if __name__ == "__main__":
    sys.exit(main())
