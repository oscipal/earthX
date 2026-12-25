"""Stage 1 of the check ``a21f-probe`` (A21f, plan ``docs/plans/anzeige/a21f-statistik-at-eu.md`` §10): what Statistik
Austria and Eurostat with GISCO offer of tables and boundaries, counted.

``python -m earthx.discovery.statistics_probe --drafts /tmp/table-drafts.json --json /run/a21f-probe-1.json`` in the
container of the worker, before :mod:`earthx.jobs.table_harvest_trial` (with ``--no-boundaries``), which reads the
tables of the drafts with the readers of A21b. It asks through ``gateway``, on the way of the display probe (one
connection per host, at least 1 s apart and the spacing of ``hosts.yaml``, ``robots.txt`` obeyed, a ``429`` not tried
again):

* **AT tables:** the entries of Statistik Austria in the CKAN of data.gv.at (formats, hosts of the resources) and, of
  a sample of its OGD tables, the metadata, the head file and the code lists of the classifications: how many columns
  classify and how many hold values, how the codes are formed (digits of the number behind the prefix);
* **AT boundaries:** the feature types of the WFS of Statistik Austria by family and stand, and the newest stand of each
  family of municipalities, districts and states as GeoJSON: features, fields, digits of the key, bytes, vertices;
* **EU boundaries:** the file lists of GISCO for NUTS 2021 and 2024 by kind, scale, level and format, and the regions
  at 1:1 million per level (features, countries, fields, bytes, vertices);
* **EU tables:** the catalogue of Eurostat by type, and a fixed list of regional datasets as JSON-stat: dimensions,
  cells, status signs, the codes of ``geo`` by length and whether NUTS 2021 or 2024 knows them.

It writes the drafts of the tables for stage 2, readable by its owner only (they hold addresses), and prints numbers
and categories only: no address, dataset code, key, area name or hash. It writes nothing to the database or the object
store.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import random
import re
import sys
import time
from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from defusedxml import ElementTree as DefusedET
from defusedxml.common import DefusedXmlException

from earthx.catalog.datasets import registry
from earthx.catalog.display_profiles import format_token
from earthx.catalog.hosts import HostLimit, harvest_interval
from earthx.catalog.registry import ConfigError
from earthx.discovery.display_fetch import Unanswered, labelled
from earthx.discovery.display_run import OpenGateway, display_policy, gateway_fetch
from earthx.discovery.table_trial_probe import disallow_code, resting_code
from earthx.gateway import Gateway, GatewayError, HostResting, RobotsDisallowed, host_of, user_agent_from_env
from earthx.logging import configure_logging

__all__ = ["EU_DATASETS", "HOSTS", "code_forms", "geojson_counts", "gisco_file_counts", "header_columns",
           "jsonstat_counts", "main", "ogd_tables", "probe", "toc_counts", "wfs_layers"]

CKAN = "https://www.data.gv.at/katalog/api/3/action/package_search"
#: The organisation of Statistik Austria in the CKAN of data.gv.at [S]; a run without entries says so.
ORGANISATION = "statistik-austria"
OGD = "https://data.statistik.gv.at"
WFS = "https://www.statistik.at/gs-open/GEODATA/ows"
GISCO = "https://gisco-services.ec.europa.eu/distribution/v2/nuts"
EUROSTAT = "https://ec.europa.eu/eurostat/api/dissemination"
HOSTS = frozenset({"www.data.gv.at", "data.statistik.gv.at", "www.statistik.at", "gisco-services.ec.europa.eu",
                   "ec.europa.eu"})
NUTS_YEARS = ("2021", "2024")
NUTS_LEVELS = (0, 1, 2, 3)
#: The scale of the regions GISCO is asked for: 1:1 million, the finest Otto allowed (19.12.2026).
SCALE = "01M"
#: Regional datasets of Eurostat at NUTS 2 and 3 (plan §4.2); the output names them by their number in this list.
EU_DATASETS = ("demo_r_pjanaggr3", "demo_r_d3dens", "nama_10r_3gdp", "demo_r_gind3", "lfst_r_lfu3rt", "demo_r_mlifexp")
AT_SAMPLE = 12
CKAN_ROWS, CKAN_PAGES = 1000, 3
CODE_LISTS_PER_TABLE = 4
#: What one answer may hold: the regions of NUTS 3 at 1:1 million and the municipalities of Austria lie below [S].
MAX_BYTES = 128 * 1024**2
#: The families of the feature types of the WFS, by a part of their name [S]; the rest counts as ``other``.
AT_FAMILIES = (("POLBEZ", "district"), ("BEZ", "district"), ("GEM", "municipality"), ("BUNDESL", "state"),
               ("BL", "state"), ("NUTS", "nuts"))

_OGD_CSV = re.compile(r"^https://data\.statistik\.gv\.at/data/(OGD_[A-Za-z0-9_]{1,80})\.csv$")
_COLUMN = re.compile(r"^C-[A-Za-z0-9_-]{1,40}$")
_CODE_NUMBER = re.compile(r"(?:^|[-_])(\d+)$")
_LAYER = re.compile(r"^[A-Za-z0-9_:.-]{1,80}$")
_LAYER_STAND = re.compile(r"(\d{8}|\d{4})$")
_NUTS = re.compile(r"^[A-Z]{2}(?:[A-Z]|[0-9A-Z]{0,2}[0-9][0-9A-Z]{0,2})?$")
_AGGREGATE = re.compile(r"^(?:EU|EA|EZ|EFTA)\d|^(?:EU|EA|EZ)_")
_GISCO_FILE = re.compile(r"NUTS_(RG|BN|LB)_(?:(\d{2}M)_)?(\d{4})_(\d{4})(?:_LEVL_(\d))?\.([a-z0-9.]{2,12})")
_NAME = re.compile(r"[^A-Za-z0-9_.-]")
#: The name of a publisher, for the exact names of ``statistics_publishers``: letters, spaces and ``-.&``.
_PUBLISHER = re.compile(r"[^\w .&-]")


def _name(value: object) -> str:
    """A field or key name of a source as a category: letters, digits, ``_.-``, at most 30 characters."""
    return _NAME.sub("", str(value))[:30] or "-"


def _query(params: Mapping[str, object]) -> str:
    """A query string; `urllib` stays in `gateway` (KLAERUNGEN B8), and every value here is plain but ``:``."""
    def encoded(value: object) -> str:
        return "".join(c if c.isascii() and (c.isalnum() or c in "_.-") else "".join(f"%{b:02X}" for b in c.encode())
                       for c in str(value))
    return "&".join(f"{encoded(key)}={encoded(value)}" for key, value in params.items())


def _text(body: bytes) -> str:
    try:
        return body.decode("utf-8-sig")
    except UnicodeDecodeError:
        return body.decode("latin-1")


def _first_fields(text: str) -> Iterable[str]:
    for line in text.splitlines():
        if line.strip():
            yield line.split(";", 1)[0].strip().strip('"')


def ogd_tables(results: Iterable[Mapping[str, Any]]) -> tuple[dict[str, Any], list[str]]:
    """The counts of the CKAN entries (formats, hosts of the resources) and the OGD tables among them, sorted."""
    formats: Counter[str] = Counter()
    hosts: Counter[str] = Counter()
    publishers: Counter[str] = Counter()
    tables: set[str] = set()
    entries = resources = 0
    for entry in results:
        entries += 1
        organisation = entry.get("organization")
        title = organisation.get("title") if isinstance(organisation, Mapping) else None
        publishers[_PUBLISHER.sub("", str(title))[:60] if title else "none"] += 1
        for resource in entry.get("resources") or ():
            if not isinstance(resource, Mapping):
                continue
            resources += 1
            formats[format_token(resource.get("format")) or "none"] += 1
            url = str(resource.get("url") or "").strip()
            try:
                host = host_of(url) if url else ""
            except (ValueError, GatewayError):
                host = ""
            hosts[host if host in HOSTS else "other"] += 1
            if found := _OGD_CSV.match(url):
                tables.add(found.group(1))
    return ({"entries": entries, "resources": resources, "formats": dict(formats.most_common(12)),
             "hosts": dict(sorted(hosts.items())), "publishers": dict(publishers.most_common(5)),
             "ogd_tables": len(tables)}, sorted(tables))


def header_columns(text: str) -> tuple[dict[str, int], list[str]]:
    """Of the head file of an OGD table: how many columns classify (``C-``), hold values (``F-``) or neither, and the
    classifications, whose code lists the probe reads next."""
    counts = Counter[str]()
    classifications: list[str] = []
    for first in _first_fields(text):
        if first.startswith("C-"):
            counts["classifications"] += 1
            if _COLUMN.match(first):
                classifications.append(first)
        elif first.startswith("F-"):
            counts["values"] += 1
        else:
            counts["other"] += 1
    return {key: counts[key] for key in ("classifications", "values", "other")}, classifications


def code_forms(text: str) -> dict[str, Any]:
    """How the codes of an OGD code list are formed: with a prefix before the number, by the digits of that number
    (``1``, ``3``, ``5``: the levels of the Gemeindekennziffer), and the most frequent form as ``kind``."""
    digits: Counter[str] = Counter()
    prefixed = codes = 0
    for first in _first_fields(text):
        codes += 1
        found = _CODE_NUMBER.search(first)
        if not found:
            digits["none"] += 1
            continue
        digits[str(len(found.group(1))) if len(found.group(1)) <= 8 else "9+"] += 1
        prefixed += found.start(1) > 0
    kind = "empty"
    if codes:
        top, n = digits.most_common(1)[0]
        kind = f"digits_{top}" if n >= 0.8 * codes else "mixed"
    return {"codes": codes, "prefixed": prefixed, "digits": dict(sorted(digits.items())), "kind": kind}


def _family(name: str) -> str:
    plain = name.rsplit(":", 1)[-1].upper()
    for part, family in AT_FAMILIES:
        if re.search(rf"(?:^|_){part}(?:_|\d|$)", plain):
            return family
    return "other"


def _stand(name: str) -> str:
    found = _LAYER_STAND.search(name)
    if not found:
        return "none"
    value = found.group(1)
    return f"{value[:4]}-{value[4:6]}-{value[6:]}" if len(value) == 8 else value


def _local(element: Any) -> str:
    return str(element.tag).rsplit("}", 1)[-1]


def wfs_layers(body: bytes) -> tuple[dict[str, Any], dict[str, str]]:
    """Of the capabilities of the WFS: the feature types by family with their stands, the output formats by kind, and
    per family the name of the newest stand (stays in this process)."""
    root = DefusedET.fromstring(body)
    types: list[str] = []
    formats: set[str] = set()
    for element in root.iter():
        tag = _local(element)
        if tag == "FeatureType":
            name = next(((child.text or "").strip() for child in element if _local(child) == "Name"), "")
            if _LAYER.match(name):
                types.append(name)
        elif tag in ("Value", "Format") and (text := (element.text or "").strip().lower()):
            formats.update(kind for kind in ("shape-zip", "json", "gml", "csv", "kml") if kind in text)
    families: dict[str, dict[str, Any]] = {}
    newest: dict[str, tuple[str, str]] = {}
    for name in types:
        family, stand = _family(name), _stand(name)
        found = families.setdefault(family, {"types": 0, "stands": set()})
        found["types"] += 1
        found["stands"].add(stand)
        if family != "other" and (family not in newest or stand > newest[family][0]):
            newest[family] = (stand, name)
    counts = {"feature_types": len(types), "formats": sorted(formats),
              "families": {family: {"types": found["types"], "stands": len(found["stands"]),
                                    "first": min(found["stands"]), "last": max(found["stands"])}
                           for family, found in sorted(families.items())}}
    return counts, {family: name for family, (_, name) in newest.items()}


def _vertices(coordinates: object) -> int:
    if isinstance(coordinates, list) and coordinates and isinstance(coordinates[0], (int, float)):
        return 1
    if isinstance(coordinates, list):
        return sum(_vertices(part) for part in coordinates)
    return 0


def _digits_of(values: list[object]) -> dict[str, int] | None:
    """The digits of a field whose every value is a number, as text or integer; ``None`` for any other field."""
    lengths: Counter[str] = Counter()
    for value in values:
        text = str(value).strip() if isinstance(value, (str, int)) and not isinstance(value, bool) else ""
        if not text.isdigit():
            return None
        lengths[str(len(text))] += 1
    return dict(sorted(lengths.items())) if lengths else None


def geojson_counts(body: bytes) -> tuple[dict[str, Any], set[str]]:
    """Of a GeoJSON of boundaries: features, geometry types, fields, the digits of each field of numbers, vertices
    (in all and of the largest feature), ``LEVL_CODE`` and ``CNTR_CODE`` of NUTS; and the NUTS codes (in this
    process only)."""
    document = json.loads(body)
    features = [f for f in document.get("features") or () if isinstance(f, Mapping)]
    geometry: Counter[str] = Counter()
    values: dict[str, list[object]] = {}
    vertices: list[int] = []
    for feature in features:
        shape = feature.get("geometry") or {}
        geometry[_name(shape.get("type") if isinstance(shape, Mapping) else "none")] += 1
        vertices.append(_vertices(shape.get("coordinates") if isinstance(shape, Mapping) else None))
        for key, value in (feature.get("properties") or {}).items():
            values.setdefault(str(key), []).append(value)
    numeric = {_name(key): digits for key, found in values.items() if (digits := _digits_of(found)) is not None}
    codes = {str(v) for v in values.get("NUTS_ID", ()) if isinstance(v, str) and _NUTS.match(v)}
    counts: dict[str, Any] = {
        "bytes": len(body), "features": len(features), "geometry": dict(geometry),
        "fields": sorted(_name(key) for key in values)[:20], "numbers": dict(sorted(numeric.items())[:6]),
        "vertices": sum(vertices), "vertices_max": max(vertices, default=0),
    }
    if "LEVL_CODE" in values:
        counts["levels"] = dict(sorted(Counter(str(v) for v in values["LEVL_CODE"]).items()))
    if "CNTR_CODE" in values:
        counts["countries"] = len({str(v) for v in values["CNTR_CODE"]})
    return counts, codes


def gisco_file_counts(document: object) -> dict[str, dict[str, int]]:
    """Of a file list of GISCO: the files by kind (``RG`` regions, ``BN`` lines, ``LB`` points), scale, CRS, level and
    format, wherever their names stand in the document."""
    found: dict[str, Counter[str]] = {key: Counter() for key in ("kind", "scale", "crs", "level", "format")}
    seen: set[str] = set()

    def walk(value: object) -> None:
        if isinstance(value, Mapping):
            for key, item in value.items():
                walk(key)
                walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)
        elif isinstance(value, str):
            for match in _GISCO_FILE.finditer(value):
                if match.group(0) in seen:
                    continue
                seen.add(match.group(0))
                kind, scale, _, crs, level, extension = match.groups()
                found["kind"][kind] += 1
                found["scale"][scale or "none"] += 1
                found["crs"][crs] += 1
                found["level"][level or "all"] += 1
                found["format"][extension] += 1

    walk(document)
    return {key: dict(sorted(counter.items())) for key, counter in found.items()}


def toc_counts(text: str) -> dict[str, int]:
    """Of the catalogue of Eurostat as text (tab-separated, a head row naming ``type``): the entries by type."""
    rows = [line.split("\t") for line in text.splitlines() if line.strip()]
    if not rows:
        return {}
    head = [cell.strip().strip('"').lower() for cell in rows[0]]
    if "type" not in head:
        return {"no_type_column": len(rows)}
    column = head.index("type")
    types = Counter(_name(row[column].strip().strip('"').lower()) if len(row) > column else "short" for row in rows[1:])
    return dict(types.most_common(8))


def _codes(index: object) -> list[str]:
    if isinstance(index, Mapping):
        return [str(key) for key in index]
    if isinstance(index, list):
        return [str(key) for key in index]
    return []


def jsonstat_counts(body: bytes, nuts: Mapping[str, set[str]]) -> dict[str, Any]:
    """Of a JSON-stat dataset of Eurostat: version, class, dimensions, cells and values, status signs, the codes of
    ``geo`` by length (aggregates apart) and which year of NUTS (:data:`NUTS_YEARS`) knows them."""
    document = json.loads(body)
    ids = [str(i) for i in document.get("id") or ()]
    sizes = [int(s) for s in document.get("size") or ()]
    cells = 1
    for size in sizes:
        cells *= size
    value = document.get("value")
    status = document.get("status")
    signs = Counter(str(s) for s in (status.values() if isinstance(status, Mapping) else status or ()))
    dimension = document.get("dimension") or {}
    geo = _codes(((dimension.get("geo") or {}).get("category") or {}).get("index")) if isinstance(dimension, Mapping) \
        else []
    lengths: Counter[str] = Counter()
    known: Counter[str] = Counter()
    for code in geo:
        if _AGGREGATE.match(code):
            lengths["aggregate"] += 1
            continue
        if not _NUTS.match(code):
            lengths["other"] += 1
            continue
        lengths[f"nuts{len(code) - 2}"] += 1
        years = [year for year in NUTS_YEARS if code in nuts.get(year, ())]
        known["+".join(years) if years else "neither"] += 1
    extension = document.get("extension")
    return {"bytes": len(body), "version": _name(document.get("version")), "class": _name(document.get("class")),
            "dimensions": len(ids), "geo": "geo" in ids, "time": "time" in ids, "cells": cells,
            "values": len(value) if isinstance(value, (list, Mapping)) else 0,
            "status": {_name(sign): n for sign, n in signs.most_common(10)},
            "geo_codes": dict(sorted(lengths.items())), "nuts_years": dict(sorted(known.items())),
            "extension": sorted(_name(key) for key in extension)[:10] if isinstance(extension, Mapping) else []}


@dataclass
class _Asker:
    """One request at a time per part, until the deadline; every answer counted by its code per part."""

    gateway: Any
    deadline: float
    clock: Callable[[], float]
    codes: dict[str, Counter[str]] = field(default_factory=dict)
    rest: Counter[str] = field(default_factory=Counter)

    def __post_init__(self) -> None:
        self._fetch = labelled("file", gateway_fetch(self, "file"))  # type: ignore[arg-type]

    async def get(self, url: str, **kwargs: Any) -> Any:
        try:
            return await self.gateway.get(url, **kwargs)
        except HostResting as error:
            self.rest[f"{_host(url)} {resting_code(error)}"] += 1
            raise
        except RobotsDisallowed as error:
            self.rest[f"{_host(url)} {' '.join(disallow_code(error))}"] += 1
            raise

    def crawl_delay(self, host: str) -> float | None:
        known = getattr(self.gateway, "crawl_delay", None)
        return known(host) if callable(known) else None

    async def body(self, part: str, url: str) -> bytes | None:
        codes = self.codes.setdefault(part, Counter())
        if self.clock() >= self.deadline:
            codes["deadline"] += 1
            return None
        try:
            answer = await self._fetch(url)
        except Unanswered as error:
            codes[error.reason] += 1
            return None
        except Exception:  # one broken answer must not end the probe; only a code is kept
            codes["probe_error"] += 1
            return None
        codes["ok" if answer.status == 200 else f"status_{answer.status}"] += 1
        return answer.body if answer.status == 200 else None

    def unreadable(self, part: str) -> None:
        self.codes.setdefault(part, Counter())["unreadable"] += 1


def _host(url: str) -> str:
    try:
        return host_of(url) or "-"
    except (ValueError, GatewayError):
        return "-"


def _spacing(asker: _Asker, host: str, hosts: Mapping[str, HostLimit]) -> float:
    return max(1.0, harvest_interval(hosts.get(host)), asker.crawl_delay(host) or 0.0)


async def _at_tables(asker: _Asker, seed: str, sample: int) -> tuple[dict[str, Any], list[str]]:
    results: list[Mapping[str, Any]] = []
    total = 0
    for page in range(CKAN_PAGES):
        query = _query({"fq": f"organization:{ORGANISATION}", "rows": CKAN_ROWS, "start": page * CKAN_ROWS})
        body = await asker.body("at_ckan", f"{CKAN}?{query}")
        if body is None:
            break
        try:
            result = json.loads(body)["result"]
            total = int(result.get("count") or 0)
            results.extend(r for r in result.get("results") or () if isinstance(r, Mapping))
        except (ValueError, KeyError, TypeError, AttributeError):
            asker.unreadable("at_ckan")
            break
        if len(results) >= total:
            break
    counts, tables = ogd_tables(results)
    counts["count"] = total
    picked = random.Random(f"a21f:{seed}").sample(tables, min(sample, len(tables)))
    found: list[dict[str, Any]] = []
    for number, table in enumerate(picked, 1):
        item: dict[str, Any] = {"number": number}
        meta = await asker.body("at_meta", f"{OGD}/ogd/json?{_query({'dataset': table})}")
        if meta is not None:
            try:
                document = json.loads(meta)
                item["meta_fields"] = sorted(_name(k) for k in document)[:12] if isinstance(document, Mapping) else []
            except ValueError:
                asker.unreadable("at_meta")
        head = await asker.body("at_head", f"{OGD}/data/{table}_HEADER.csv")
        if head is not None:
            item["head"], classifications = header_columns(_text(head))
            lists = []
            for column in classifications[:CODE_LISTS_PER_TABLE]:
                codes = await asker.body("at_codes", f"{OGD}/data/{table}_{column}.csv")
                if codes is not None:
                    lists.append(code_forms(_text(codes)))
            item["code_lists"] = lists
        found.append(item)
    counts["sample"] = found
    return counts, picked


async def _at_boundaries(asker: _Asker) -> dict[str, Any]:
    capabilities = await asker.body("at_wfs", f"{WFS}?service=WFS&version=2.0.0&request=GetCapabilities")
    if capabilities is None:
        return {}
    try:
        counts, newest = wfs_layers(capabilities)
    except (DefusedET.ParseError, DefusedXmlException, ValueError):
        asker.unreadable("at_wfs")
        return {}
    sets: dict[str, Any] = {}
    for family in ("state", "district", "municipality"):
        if family not in newest:
            continue
        query = _query({"service": "WFS", "version": "2.0.0", "request": "GetFeature", "typeNames": newest[family],
                           "outputFormat": "application/json", "srsName": "EPSG:4326"})
        body = await asker.body("at_features", f"{WFS}?{query}")
        if body is None:
            continue
        try:
            sets[family], _ = geojson_counts(body)
            sets[family]["stand"] = _stand(newest[family])
        except (ValueError, TypeError, AttributeError, RecursionError):
            asker.unreadable("at_features")
    counts["sets"] = sets
    return counts


async def _eu(asker: _Asker) -> tuple[dict[str, Any], list[str]]:
    lists: dict[str, Any] = {}
    regions: dict[str, dict[str, Any]] = {}
    nuts: dict[str, set[str]] = {}
    for year in NUTS_YEARS:
        body = await asker.body("eu_gisco_list", f"{GISCO}/nuts-{year}-files.json")
        if body is not None:
            try:
                lists[year] = gisco_file_counts(json.loads(body))
            except ValueError:
                asker.unreadable("eu_gisco_list")
        for level in NUTS_LEVELS:
            body = await asker.body("eu_gisco", f"{GISCO}/geojson/NUTS_RG_{SCALE}_{year}_4326_LEVL_{level}.geojson")
            if body is None:
                continue
            try:
                counted, codes = geojson_counts(body)
            except (ValueError, TypeError, AttributeError, RecursionError):
                asker.unreadable("eu_gisco")
                continue
            regions.setdefault(year, {})[str(level)] = counted
            nuts.setdefault(year, set()).update(codes)
    toc: dict[str, int] = {}
    body = await asker.body("eu_toc", f"{EUROSTAT}/catalogue/toc/txt?lang=en")
    if body is not None:
        toc = toc_counts(_text(body))
    tables: list[dict[str, Any]] = []
    hrefs: list[str] = []
    for number, code in enumerate(EU_DATASETS, 1):
        href = f"{EUROSTAT}/statistics/1.0/data/{code}?format=JSON&lang=EN&lastTimePeriod=1"
        body = await asker.body("eu_jsonstat", href)
        if body is None:
            tables.append({"number": number})
            continue
        try:
            tables.append({"number": number, **jsonstat_counts(body, nuts)})
            hrefs.append(href)
        except (ValueError, TypeError, AttributeError):
            asker.unreadable("eu_jsonstat")
            tables.append({"number": number})
    return {"file_lists": lists, "regions": regions, "nuts_codes": {y: len(c) for y, c in sorted(nuts.items())},
            "toc": toc, "tables": tables}, hrefs


async def probe(open_gateway: OpenGateway, hosts: Mapping[str, HostLimit], deadline: float, *, seed: str = "a21f",
                sample: int = AT_SAMPLE, clock: Callable[[], float] = time.monotonic,
                ) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """The counts of the module doc and the drafts of stage 2; the three parts run side by side (other hosts)."""
    policy = replace(display_policy(HOSTS, hosts, probe=True, max_bytes=MAX_BYTES), log_paths=False)
    async with open_gateway(policy) as gateway:
        asker = _Asker(gateway, deadline, clock)
        (at_tables, picked), at_boundaries, (eu, hrefs) = await asyncio.gather(
            _at_tables(asker, seed, sample), _at_boundaries(asker), _eu(asker))
        drafts = [{"number": n, "stratum": "at_ogd", "host": "data.statistik.gv.at", "country": "AT",
                   "spacing": _spacing(asker, "data.statistik.gv.at", hosts), "size": None, "marks": [],
                   "href": f"{OGD}/data/{table}.csv", "level": None, "queue": False,
                   "dataset_id": f"statistik-austria:{table}"} for n, table in enumerate(picked, 1)]
        drafts += [{"number": len(picked) + n, "stratum": "eu_jsonstat", "host": "ec.europa.eu", "country": "EU",
                    "spacing": _spacing(asker, "ec.europa.eu", hosts), "size": None, "marks": [], "href": href,
                    "level": None, "queue": False, "dataset_id": f"eurostat:{n}"} for n, href in enumerate(hrefs, 1)]
        document = {"at": {"tables": at_tables, "boundaries": at_boundaries}, "eu": eu,
                    "requests": {part: dict(sorted(c.items())) for part, c in sorted(asker.codes.items())},
                    "rest": dict(sorted(asker.rest.items())), "drafts": len(drafts)}
    return document, drafts


def _print(document: Mapping[str, Any]) -> None:
    def line(text: str) -> None:
        print(text, flush=True)

    tables = document["at"]["tables"]
    line(f"AT CKAN: {tables.get('count', 0)} Eintraege, {tables['resources']} Ressourcen, OGD-Tabellen "
         f"{tables['ogd_tables']}; Formate {tables['formats']}; Hosts {tables['hosts']}; Herausgeber "
         f"{tables['publishers']}")
    for item in tables.get("sample", ()):
        lists = "; ".join(f"{c['kind']} ({c['codes']} Codes, Praefix {c['prefixed']}, Stellen {c['digits']})"
                          for c in item.get("code_lists", ())) or "keine"
        line(f"  AT Tabelle {item['number']}: Metadaten {item.get('meta_fields', '-')}, Kopf {item.get('head', '-')}, "
             f"Codelisten {lists}")
    boundaries = document["at"]["boundaries"]
    line(f"AT WFS: {boundaries.get('feature_types', 0)} Typen, Formate {boundaries.get('formats', [])}, "
         f"Familien {boundaries.get('families', {})}")
    for family, found in boundaries.get("sets", {}).items():
        line(f"  AT {family} {found['stand']}: {found['features']} Flaechen, {found['bytes'] // 1024} KB, Felder "
             f"{found['fields']}, Zahlenfelder {found['numbers']}, Stuetzpunkte {found['vertices']} "
             f"(groesste {found['vertices_max']})")
    eu = document["eu"]
    for year, found in eu["file_lists"].items():
        line(f"EU GISCO-Liste {year}: {found}")
    for year, levels in eu["regions"].items():
        for level, found in levels.items():
            line(f"  NUTS {year} Ebene {level} ({SCALE}): {found['features']} Flaechen, {found.get('countries', 0)} "
                 f"Laender, {found['bytes'] // 1024} KB, Stuetzpunkte {found['vertices']} "
                 f"(groesste {found['vertices_max']}), Felder {found['fields']}")
    line(f"EU NUTS-Codes je Jahr: {eu['nuts_codes']}; Katalog nach Typ: {eu['toc']}")
    for item in eu["tables"]:
        if "cells" not in item:
            line(f"  EU Tabelle {item['number']}: nicht gelesen")
            continue
        line(f"  EU Tabelle {item['number']}: JSON-stat {item['version']} {item['class']}, {item['dimensions']} "
             f"Dimensionen, {item['cells']} Zellen, {item['values']} Werte, {item['bytes'] // 1024} KB, Zeichen "
             f"{item['status']}, geo {item['geo_codes']}, NUTS-Jahre {item['nuts_years']}, Erweiterung "
             f"{item['extension']}")
    line(f"Anfragen je Teil: {document['requests']}")
    line(f"Ruhe und Verbote: {document['rest'] or '-'}")
    line(f"Entwuerfe fuer Stufe 2: {document['drafts']}")


def _write_private(path: Path, text: str) -> None:
    """``text`` into ``path``, readable by this user only."""
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0), 0o600)
    os.fchmod(descriptor, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as file:
        file.write(text)


def _parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m earthx.discovery.statistics_probe",
                                     description=__doc__.splitlines()[0])
    parser.add_argument("--drafts", type=Path, required=True, help="the drafts for stage 2 (holds addresses)")
    parser.add_argument("--json", type=Path, default=None, help="also write the counts as JSON (no addresses)")
    parser.add_argument("--sample", type=int, default=AT_SAMPLE, help=f"OGD tables of the sample, 0 to {AT_SAMPLE}")
    parser.add_argument("--minutes", type=float, default=8.0, help="stop asking after this many minutes, up to 15")
    parser.add_argument("--seed", default="a21f", help="which OGD tables: another seed picks others")
    args = parser.parse_args(argv)
    if not 0 <= args.sample <= AT_SAMPLE:
        parser.error(f"--sample lies between 0 and {AT_SAMPLE}")
    if not 0 < args.minutes <= 15:
        parser.error("--minutes lies above 0 and at most 15")
    return args


def main(argv: list[str] | None = None, open_gateway: OpenGateway = Gateway) -> int:
    args = _parse_args(sys.argv[1:] if argv is None else argv)
    started = time.time()
    configure_logging()
    # The output goes to Otto: the lines of each request stay out of it.
    logging.getLogger("earthx.gateway").setLevel(logging.WARNING)
    try:
        user_agent_from_env()
        hosts = registry().host_limits
    except (ValueError, ConfigError) as error:
        print(f"Statistik-Probe: {error}", flush=True)
        return 1
    try:
        document, drafts = asyncio.run(probe(open_gateway, hosts, time.monotonic() + 60 * args.minutes,
                                             seed=args.seed, sample=args.sample))
    except Exception as error:  # the class only: a message may quote an address
        print(f"Statistik-Probe abgebrochen ({type(error).__name__})", flush=True)
        return 4
    _write_private(args.drafts, json.dumps({"started": started, "drafts": drafts}))
    _print(document)
    if args.json is not None:
        args.json.write_text(json.dumps(document, indent=1, ensure_ascii=False), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
