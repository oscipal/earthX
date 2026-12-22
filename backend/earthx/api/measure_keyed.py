"""What a tile of Sentinel-1 GRD from CDSE costs, read with a user's key (M5-47 plan §4.2; adr/0034 §14 M4).

    python -m earthx.api.measure_keyed --key <file> [--json <file>]

Run by hand at Otto's, never in CI or a cloud session: it reads real files at CDSE with Otto's own key. The key file
lies outside the repository (the block of plan §4.2 checks that) and holds JSON::

    {"access_key_id": "…", "secret_access_key": "…", "files": ["s3://eodata/…/measurement/…-vv-cog.tiff", …]}

with two or three measurement files of the COG collection. **Nothing of it is printed or written**: no key, no path,
no host, no ETag, no item id; the output is fixed names and numbers, an error only its kind. GDAL's debug lines (which
name addresses) and the gateway's lines are counted, never kept.

What it measures, each step on its own, a failed step leaving the others:

* ``check``: the key at the check object of ``providers.yaml``.
* ``head``: per file its size, whether an ``ETag`` comes, how its header lies in the first 512 KiB (a fixed word and
  numbers, ``readers.head_cache.header_layout``) and the bytes the head cache keeps after a cold open.
* ``etag``: a range with ``If-Match`` of the right and of a wrong ``ETag`` (H8).
* ``tiles``: per file and zoom (z5, z8, z10, z12, z14, at the middle of the GCPs) the median of five tiles of
  (a) the opener without head cache, (b) the opener with it, (c) ``/vsicurl/`` signed through ``GDAL_HTTP_HEADERS``
  (H15 = 1: GDAL gets a signature per path, never the secret, and asks the size with a ``GET``, not a ``HEAD``);
  requests, bytes, ms. ``first`` rows: the first tile of each way on a file, cold. A failed tile counts in its row
  (``failed``: kind, for GDAL with the HTTP status of its error) and the others go on; ``statuses`` counts the answers
  of the store to the opener other than ``206``.
* ``tps``: the build of the ``WarpedVRT`` with the spline, and how far GDAL's GCP polynomial lies from it (H9).
* ``redirects``: answers of the store that sent the read elsewhere, and hosts other than the store (M4).
* ``parallel``: first ranges of 16 KiB and of 4 MiB one after another, a second apart; then 1 to 8 ranges of 4 MiB at
  once with one key, the gateway's own cap of the store lifted for this step only: answers as status and S3 code
  (``403 AccessDenied``), sorted into cases (``ok``, ``signature``, ``limit``, ``denied``, ``other``, ``no_answer``) and
  the longest wait (M4: what happens from the 5th connection on, and whether a refusal needs several at once at all).
* ``filter``: a search without a condition, then one per search filter of the entry, written as CQL2 JSON (Otto,
  21.12.2026; the query extension answered 400): how many items, and how many hold the condition (§9a)?
  Five seconds before each search (the catalogue allows one request a second, S5); a ``429`` waits the dialect's pause
  and asks once more. A failure is its status and the word of the source's ``error`` field.
* ``stretch``: 2nd, 50th and 98th percentile of the DN of each file's coarsest overview (two scenes, one stretch?).
* ``gdal_warnings``: per step the warnings of GDAL and rasterio by kind (``CPLE_…``) and Python's by category, each kind
  counted, never a line printed (Otto's run 2: 150 lines of one warning). The spline's own warning
  (``readers.cog.SPLINE_WARNINGS``) is not counted; any other option GDAL refuses counts as ``unsupported option`` and
  fails its step with ``gdal_option`` (H28 = 1).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import math
import re
import statistics
import sys
import threading
import time
import warnings
from collections.abc import Callable, Coroutine, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from typing import Any

import morecantile
import numpy as np
import rasterio
from rasterio.errors import RasterioError
from rasterio.transform import GCPTransformer
from rasterio.vrt import WarpedVRT

from earthx.adapters import ADAPTER_SPECS, SearchParams, search_items
from earthx.adapters.stac_api import dialect_of
from earthx.api.dependencies import policy_from_registry
from earthx.catalog.datasets import registry as dataset_registry
from earthx.catalog.registry import DatasetConfig, DatasetRegistry, SearchFilter, rewrite_href
from earthx.catalog.search_filters import Condition, RangeCondition, ValuesCondition
from earthx.gateway import (
    Gateway,
    Policy,
    Resolver,
    UpstreamError,
    check_url,
    host_of,
    resolve_host,
    user_agent_from_env,
)
from earthx.gateway.gdal import counting_gdal_lines, tile_gdal_options
from earthx.logging import configure_logging
from earthx.readers.cog import CogReader, asset_path, is_spline_warning, is_unsupported_option, keyed_asset
from earthx.readers.credential import Credential
from earthx.readers.head_cache import HEAD_MAX_BYTES, HeadCache
from earthx.readers.key_check import check_key
from earthx.readers.key_limits import KeyLimits
from earthx.readers.keyed import CHUNK_BYTES, INVALID_KEY_CODES, KeyedReadFailed, KeyedVia
from earthx.readers.keyed_probe import ProbeAnswer, range_answer, signed_gdal_headers

DATASET = "sentinel-1-grd-cdse"
ZOOMS = (5, 8, 10, 12, 14)
REPEATS = 5
PARALLEL = range(1, 9)
PARALLEL_BYTES = 4 * 1024 * 1024
ONE_AFTER_ANOTHER = 4
FILTER_GAP_S = 5.0
GRID = 20
WAYS = ("opener_cold", "opener_head", "vsicurl")
TMS = morecantile.tms.get("WebMercatorQuad")
_GATEWAY_LOGGER = "earthx.gateway"
_ACCOUNT = "measure"
#: S3 codes of a request whose signature or key the store does not take; and of a store that holds back.
SIGNATURE_CODES = INVALID_KEY_CODES | {
    "AuthorizationHeaderMalformed", "ExpiredToken", "IncompleteSignature", "RequestTimeTooSkewed",
}
LIMIT_CODES = frozenset({
    "QuotaExceeded", "RequestLimitExceeded", "ServiceUnavailable", "SlowDown", "Throttling", "TooManyRequests",
})
#: The HTTP status in the text of a ``/vsicurl/`` error of GDAL: three digits, nothing else of the text.
_GDAL_STATUS = re.compile(r"HTTP response code: (\d{3})")
_CPLE = re.compile(r"(CPLE_[A-Za-z]+) in ")
#: The kind of a warning of GDAL refusing an option other than the spline's; it fails its step (H28 = 1).
UNSUPPORTED_OPTION = "unsupported option"
#: A word of a catalogue's error answer (``{"error": "WAF"}``); anything else of the answer stays out.
_WORD = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,31}")
_PAUSED = "paused after the source's rate limit"


class CannotMeasure(Exception):
    """The measurement cannot start; the text names no value."""


class StepFailed(Exception):
    """The measurement stopped at ``step``; ``text`` only where the error's text is known to hold no value."""

    def __init__(self, step: str, kind: str, text: str | None) -> None:
        super().__init__(step)
        self.step, self.kind, self.text = step, kind, text

    def line(self) -> str:
        return f"measure failed at {self.step}: {self.kind}" + ("" if self.text is None else f": {self.text}")


@contextmanager
def stage(step: str, *own: type[Exception]) -> Iterator[None]:
    """Name ``step`` in an error raised within. Only the types in ``own`` keep their text: this module's own errors
    and those whose every message is fixed, naming a field or a variable and never a value. Every other error is its
    kind alone, because the text of a library, a source or the driver may name a path, a host or a key."""
    try:
        yield
    except StepFailed:
        raise
    except Exception as error:  # noqa: BLE001 - named, never passed on with its text
        text = str(error) if isinstance(error, own) else None
        raise StepFailed(step, type(error).__name__, text) from None


def read_key_file(path: Path) -> tuple[dict[str, str], list[str]]:
    """The key and the files of ``path``; raises :class:`CannotMeasure` naming the field, never a value."""
    if Path.cwd().resolve() in path.resolve().parents:
        raise CannotMeasure("the key file lies inside the working directory")
    try:
        data = json.loads(path.read_text("utf-8"))
    except (OSError, ValueError):
        raise CannotMeasure("the key file cannot be read as JSON") from None
    if not isinstance(data, dict) or set(data) != {"access_key_id", "secret_access_key", "files"}:
        raise CannotMeasure("the key file has exactly access_key_id, secret_access_key and files")
    files = data["files"]
    if not isinstance(files, list) or not 2 <= len(files) <= 3 or not all(isinstance(f, str) for f in files):
        raise CannotMeasure("files lists two or three addresses")
    for name in ("access_key_id", "secret_access_key"):
        value = data[name]
        if not isinstance(value, str) or not value or value != value.strip():
            raise CannotMeasure(f"{name} is text without spaces at either end")
    return {"access_key_id": data["access_key_id"], "secret_access_key": data["secret_access_key"]}, files


class GatewayLines(logging.Handler):
    """The numbers of the gateway's lines; never the line."""

    def __init__(self) -> None:
        super().__init__(logging.INFO)
        self.rows: list[tuple[str, int | None, int, int]] = []
        self._lock = threading.Lock()

    def emit(self, record: logging.LogRecord) -> None:
        row = (
            getattr(record, "gateway_host", ""),
            getattr(record, "gateway_status", None),
            int(getattr(record, "gateway_bytes", 0) or 0),
            int(getattr(record, "gateway_redirects", 0) or 0),
        )
        with self._lock:
            self.rows.append(row)

    def since(self, mark: int) -> list[tuple[str, int | None, int, int]]:
        with self._lock:
            return self.rows[mark:]

    def mark(self) -> int:
        with self._lock:
            return len(self.rows)


@contextmanager
def gateway_lines() -> Iterator[GatewayLines]:
    logger = logging.getLogger(_GATEWAY_LOGGER)
    saved = logger.level, logger.propagate
    lines = GatewayLines()
    logger.setLevel(logging.INFO)
    logger.propagate = False
    logger.addHandler(lines)
    try:
        yield lines
    finally:
        logger.removeHandler(lines)
        logger.setLevel(saved[0])
        logger.propagate = saved[1]


def warning_kind(message: str) -> str | None:
    """The kind of a warning of GDAL or rasterio: its ``CPLE_`` code, :data:`UNSUPPORTED_OPTION` for an option GDAL
    refuses; ``None`` for :data:`~earthx.readers.cog.SPLINE_WARNINGS`, which every read through the spline gives and
    which is not counted (H28 = 1)."""
    if is_spline_warning(message):
        return None
    if is_unsupported_option(message):
        return UNSUPPORTED_OPTION
    found = _CPLE.match(message)
    return found[1] if found else "other"


class Warnings(logging.Handler):
    """The warnings of GDAL and rasterio counted by kind per step; never the line, which may name a path."""

    def __init__(self) -> None:
        super().__init__(logging.WARNING)
        self.step = "start"
        self.counts: dict[str, dict[str, int]] = {}
        self._lock = threading.Lock()

    def count(self, kind: str) -> None:
        with self._lock:
            per_step = self.counts.setdefault(self.step, {})
            per_step[kind] = per_step.get(kind, 0) + 1

    def emit(self, record: logging.LogRecord) -> None:
        try:
            kind = warning_kind(record.getMessage())
        except Exception:  # noqa: BLE001 - a record that cannot be formatted still counts
            kind = "other"
        if kind is not None:
            self.count(kind)

    def refused_an_option(self, step: str) -> bool:
        """Whether GDAL refused an option other than the spline's during ``step``."""
        with self._lock:
            return UNSUPPORTED_OPTION in self.counts.get(step, {})


@contextmanager
def counted_warnings() -> Iterator[Warnings]:
    """GDAL's and rasterio's warnings into a :class:`Warnings` and nowhere else while the measurement runs."""
    logger = logging.getLogger("rasterio")
    saved = logger.level, logger.propagate
    counted = Warnings()
    if logger.getEffectiveLevel() > logging.WARNING:
        logger.setLevel(logging.WARNING)
    logger.propagate = False
    logger.addHandler(counted)
    try:
        yield counted
    finally:
        logger.removeHandler(counted)
        logger.setLevel(saved[0])
        logger.propagate = saved[1]


@contextmanager
def gateway_on_loop(
    policy: Policy, build_gateway: Callable[[Policy], Gateway] = Gateway
) -> Iterator[tuple[Gateway, asyncio.AbstractEventLoop]]:
    loop = asyncio.new_event_loop()
    thread = threading.Thread(target=loop.run_forever, daemon=True)
    thread.start()

    async def build() -> Gateway:
        return build_gateway(policy)

    gateway = asyncio.run_coroutine_threadsafe(build(), loop).result(timeout=30)
    try:
        yield gateway, loop
    finally:
        asyncio.run_coroutine_threadsafe(gateway.aclose(), loop).result(timeout=30)
        loop.call_soon_threadsafe(loop.stop)
        thread.join(timeout=30)
        loop.close()


def _kind(error: BaseException) -> str:
    """The kind of a failure; for GDAL's with the HTTP status of its text, the only part of it that is kept."""
    if isinstance(error, KeyedReadFailed):
        return error.kind
    if isinstance(error, RasterioError):
        found = _GDAL_STATUS.search(str(error))
        return type(error).__name__ + (f" {found[1]}" if found else "")
    return type(error).__name__


def _probe_condition(search_filter: SearchFilter, items: Sequence[dict[str, Any]]) -> Condition:
    """A condition on ``search_filter`` that should narrow ``items``: the first of its values that some but not all of
    them have (else its first value); for a range, its lower half."""
    if search_filter.values:
        values = [choice.value for choice in search_filter.values]
        for value in values:
            holding = sum(_holds(item, search_filter.property, ValuesCondition((value,))) for item in items)
            if 0 < holding < len(items):
                return ValuesCondition((value,))
        return ValuesCondition((values[0],))
    low, high = search_filter.minimum, search_filter.maximum
    if low is None or high is None:
        return RangeCondition(low, high)
    middle = (low + high) / 2
    return RangeCondition(low, math.floor(middle) if search_filter.integer else middle)


def _holds(item: dict[str, Any], name: str, condition: Condition) -> bool:
    value = item.get("properties", {}).get(name)
    if isinstance(condition, RangeCondition):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return False
        return (condition.minimum is None or value >= condition.minimum) and (
            condition.maximum is None or value <= condition.maximum
        )
    listed = value if isinstance(value, list) else [value]
    return any(str(entry) in condition.values for entry in listed)


def _condition_text(condition: Condition) -> str:
    """The condition as fixed text: values of the registry or the bounds, nothing of a source."""
    if isinstance(condition, ValuesCondition):
        return " or ".join(condition.values)
    low, high = (("" if bound is None else f"{bound:g}") for bound in (condition.minimum, condition.maximum))
    return f"{low}..{high}"


def case_of(answer: ProbeAnswer) -> str:
    """Whose refusal an answer is: ``ok``, ``signature`` (the key or the signature), ``limit`` (the store holds back),
    ``denied`` (``AccessDenied``: a right, or a limit the store does not name), ``other`` or ``no_answer``."""
    if answer.status is None:
        return "no_answer"
    if 200 <= answer.status < 300:
        return "ok"
    if answer.code in SIGNATURE_CODES:
        return "signature"
    if answer.status in (429, 503) or answer.code in LIMIT_CODES:
        return "limit"
    if answer.code == "AccessDenied":
        return "denied"
    return "other"


def _tally(answers: Sequence[ProbeAnswer]) -> dict[str, dict[str, int]]:
    outcomes: dict[str, int] = {}
    cases: dict[str, int] = {}
    for answer in answers:
        outcomes[answer.label] = outcomes.get(answer.label, 0) + 1
        cases[case_of(answer)] = cases.get(case_of(answer), 0) + 1
    return {"outcomes": outcomes, "cases": cases}


def _error_word(error: UpstreamError) -> dict[str, Any]:
    """Of a catalogue's error answer only the word of its ``error`` or ``code`` field, if it is one."""
    if error.excerpt == _PAUSED:
        return {"paused": True}
    try:
        body = json.loads(error.excerpt)
    except ValueError:
        return {}
    if not isinstance(body, dict):
        return {}
    for field in ("error", "code"):
        value = body.get(field)
        if isinstance(value, str) and _WORD.fullmatch(value):
            return {"error": value}
    return {}


def _median(values: Sequence[float]) -> float:
    return round(statistics.median(values), 1)


class Measurement:
    """The steps of the module doc over ``files``; ``build_gateway``, ``ways`` and ``resolve`` are there for the test,
    which reads the S3 fixture and leaves out the way that GDAL would take to the real host."""

    def __init__(
        self,
        registry: DatasetRegistry,
        credential: Credential,
        files: list[str],
        *,
        build_gateway: Callable[[Policy], Gateway] = Gateway,
        ways: Sequence[str] = WAYS,
        resolve: Resolver = resolve_host,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.build_gateway = build_gateway
        self.sleep = sleep
        self.resolve = resolve
        self.ways = tuple(ways)
        with stage("entry", CannotMeasure):
            self.entry: DatasetConfig = registry.get(DATASET)
            provider = registry.key_provider(self.entry)
            if provider is None:
                raise CannotMeasure(f"{DATASET} names no provider")
        self.provider = provider
        self.store = provider.check_host
        with stage("policy"):
            self.policy = policy_from_registry(registry)
        self.credential = credential
        with stage("rewrite", CannotMeasure):
            self.urls = [rewrite_href(href, self.entry.source.asset_href_rewrites) for href in files]
            if not all(url.startswith(f"https://{self.store}/") for url in self.urls):
                raise CannotMeasure("a file is no address of the store after the rewrite of the entry (s3://eodata/…)")
        self.results: dict[str, Any] = {}

    def run(self) -> dict[str, Any]:
        with stage("gateway"), counted_warnings() as counted:
            self.counted = counted
            with gateway_lines() as lines, gateway_on_loop(self.policy, self.build_gateway) as (gateway, loop):
                self.lines, self.gateway, self.loop = lines, gateway, loop
                for name, step in (
                    ("check", self.check),
                    ("head", self.head),
                    ("etag", self.etag),
                    ("tiles", self.tiles),
                    ("tps", self.tps),
                    ("redirects", self.redirects),
                    ("filter", self.filter),
                    ("stretch", self.stretch),
                ):
                    self._step(name, step)
            self._step("parallel", self.parallel)
        self.results["gdal_warnings"] = counted.counts
        return self.results

    def _step(self, name: str, step: Callable[[], Any]) -> None:
        started = time.monotonic()
        self.counted.step = name
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            try:
                self.results[name] = step()
            except Exception as error:  # noqa: BLE001 - the kind only: a source's or the driver's text can name an address
                self.results[name] = {"failed": _kind(error)}
        for warning in caught:
            self.counted.count(warning.category.__name__)
        if self.counted.refused_an_option(name):
            self.results[name] = {"failed": "gdal_option"}
        print(f"{name}: done in {time.monotonic() - started:.0f} s", file=sys.stderr)

    def _wait(self, coroutine: Any) -> Any:
        return asyncio.run_coroutine_threadsafe(coroutine, self.loop).result(timeout=300)

    def _via(self, heads: HeadCache | None = None) -> KeyedVia:
        limits = KeyLimits({self.provider.provider_id: self.provider.connections_per_key})
        return KeyedVia(self.gateway, self.loop, HeadCache() if heads is None else heads, limits)

    def _asset(self, index: int, via: KeyedVia) -> Any:
        return keyed_asset(
            self.urls[index], self.policy, dataset_id=DATASET, item_id=f"file-{index}", asset="vv",
            georeferencing=self.entry.georeferencing.value, provider=self.provider.provider_id,
            region=self.provider.s3_region, via=via, resolve=self.resolve,
        )

    def _keyed(self, index: int, heads: HeadCache | None = None) -> CogReader:
        return CogReader(self._asset(index, self._via(heads)), credential=self.credential, account=_ACCOUNT, tms=TMS)

    def check(self) -> dict[str, str]:
        result = self._wait(
            check_key(self.credential, self.provider.check_url, region=self.provider.s3_region, gateway=self.gateway)
        )
        return {"state": result.state.value, "reason": result.reason}

    def _probe(
        self, index: int, headers: dict[str, str], first_bytes: int, gateway: Gateway | None = None
    ) -> Coroutine[Any, Any, ProbeAnswer]:
        return range_answer(
            self.credential, self.urls[index], region=self.provider.s3_region, gateway=gateway or self.gateway,
            headers=headers, first_bytes=first_bytes,
        )

    def head(self) -> list[dict[str, Any]]:
        rows = []
        for index in range(len(self.urls)):
            probe = self._wait(self._probe(index, {"Range": f"bytes=0-{HEAD_MAX_BYTES - 1}"}, HEAD_MAX_BYTES))
            heads = HeadCache()
            with self._keyed(index, heads) as reader:
                size = reader.raw.width, reader.raw.height
                gcps = len(reader.raw.gcps[0])
                levels = len(reader.raw.overviews(1))
            cached = heads.get(self.urls[index])
            layout = probe.layout
            rows.append({
                "file": index, "pixels": list(size), "gcps": gcps, "overviews": levels,
                "answer": probe.label, "etag": probe.etag,
                "file_mb": round(probe.size / 2**20, 1) if probe.size else None,
                "header": layout.reason if layout else None,
                "header_bytes": layout.end if layout else None,
                "needed_bytes": layout.needed if layout else None,
                "head_bytes": len(cached.data) if cached else None,
            })
        return rows

    def etag(self) -> dict[str, int | str]:
        heads = HeadCache()
        with self._keyed(0, heads):
            pass
        cached = heads.get(self.urls[0])
        if cached is None:
            return {"failed": "no head cached"}
        return {
            name: self._wait(self._probe(0, {"Range": "bytes=0-0", "If-Match": value}, 1)).label
            for name, value in (("right", cached.etag), ("wrong", '"00000000000000000000000000000000"'))
        }

    def _middle(self, index: int) -> tuple[float, float]:
        with self._keyed(index) as reader:
            gcps = reader.raw.gcps[0]
        return statistics.fmean(gcp.x for gcp in gcps), statistics.fmean(gcp.y for gcp in gcps)

    def _vsicurl(self, index: int) -> tuple[Any, dict[str, str]]:
        url = self.urls[index]
        path = asset_path(url, self.policy, dataset_id=DATASET, item_id=f"file-{index}", asset="vv",
                          georeferencing=self.entry.georeferencing.value, resolve=self.resolve)
        checked = check_url(url, self.policy, resolve=self.resolve)
        # The path of the cleared address: no query (check_url refuses none here, the signer signs none).
        signed = signed_gdal_headers(
            self.credential, self.provider.s3_region, checked.host, "/" + checked.url.split("://", 1)[1].partition("/")[2]
        )
        # The signature is one of a GET: GDAL asks the size with a GET as well, never with a HEAD it would not cover.
        options = {
            **tile_gdal_options(self.policy), "CPL_DEBUG": "ON", "CPL_VSIL_CURL_USE_HEAD": "NO", "GDAL_HTTP_HEADERS": signed,
        }
        return path, options

    def _one_tile(self, way: str, index: int, tile: morecantile.Tile, heads: HeadCache) -> tuple[int, int, float]:
        started = time.perf_counter()
        if way == "vsicurl":
            path, options = self._vsicurl(index)
            with counting_gdal_lines() as counter, rasterio.Env(**options), CogReader(path, tms=TMS) as reader:
                self._tile(reader, tile)
            return counter.requests, counter.bytes, (time.perf_counter() - started) * 1000
        mark = self.lines.mark()
        with self._keyed(index, heads if way == "opener_head" else None) as reader:
            self._tile(reader, tile)
        rows = [row for row in self.lines.since(mark) if row[0] == self.store]
        return len(rows), sum(row[2] for row in rows), (time.perf_counter() - started) * 1000

    @staticmethod
    def _tile(reader: CogReader, tile: morecantile.Tile) -> None:
        try:
            reader.tile(tile.x, tile.y, tile.z)
        except Exception as error:  # noqa: BLE001 - a tile at the edge of the scene is outside; anything else counts
            if type(error).__name__ != "TileOutsideBounds":
                raise

    def _samples(self, way: str, index: int, tile: morecantile.Tile, heads: HeadCache, count: int) -> dict[str, Any]:
        """``count`` tiles of one way: the medians of those read, the kinds of those failed and the store's answers
        to the opener other than ``206``."""
        samples: list[tuple[int, int, float]] = []
        failed: dict[str, int] = {}
        statuses: dict[str, int] = {}
        for _ in range(count):
            mark = self.lines.mark()
            try:
                samples.append(self._one_tile(way, index, tile, heads))
            except Exception as error:  # noqa: BLE001 - the kind only, and the other ways go on
                failed[_kind(error)] = failed.get(_kind(error), 0) + 1
            for host, status, _, _ in self.lines.since(mark):
                if host == self.store and status != 206:
                    statuses[str(status)] = statuses.get(str(status), 0) + 1
        row: dict[str, Any] = {}
        if samples:
            row.update(
                requests=_median([s[0] for s in samples]), kib=round(_median([s[1] for s in samples]) / 1024),
                ms=round(_median([s[2] for s in samples])),
            )
        if failed:
            row["failed"] = failed
        if statuses:
            row["statuses"] = statuses
        return row

    def tiles(self) -> list[dict[str, Any]]:
        rows = []
        for index in range(len(self.urls)):
            lon, lat = self._middle(index)
            heads = HeadCache()
            for way in self.ways:
                row = self._samples(way, index, TMS.tile(lon, lat, ZOOMS[0]), heads, 1)
                rows.append({"file": index, "zoom": ZOOMS[0], "way": way, "first": True, **row})
            for zoom in ZOOMS:
                tile = TMS.tile(lon, lat, zoom)
                for way in self.ways:
                    rows.append({"file": index, "zoom": zoom, "way": way, "first": False,
                                 **self._samples(way, index, tile, heads, REPEATS)})
        return rows

    def tps(self) -> dict[str, Any]:
        builds = []
        for _ in range(REPEATS):
            with self._keyed(0) as reader:
                raw = reader.raw
                started = time.perf_counter()
                with WarpedVRT(raw, crs=raw.gcps[1], SRC_METHOD="GCP_TPS"):
                    builds.append((time.perf_counter() - started) * 1000)
                gcps, height, width = raw.gcps[0], raw.height, raw.width
        rows = np.linspace(0, height - 1, GRID)
        cols = np.linspace(0, width - 1, GRID)
        grid_rows, grid_cols = (a.ravel() for a in np.meshgrid(rows, cols, indexing="ij"))
        spline = GCPTransformer(gcps, tps=True).xy(grid_rows, grid_cols)
        polynomial = GCPTransformer(gcps, tps=False).xy(grid_rows, grid_cols)
        metres = [
            math.hypot((x1 - x2) * 111_320 * math.cos(math.radians(y1)), (y1 - y2) * 110_540)
            for x1, y1, x2, y2 in zip(*spline, *polynomial, strict=True)
        ]
        return {"vrt_build_ms": _median(builds), "polynomial_vs_tps_m": {"median": _median(metres), "max": round(max(metres), 1)}}

    def redirects(self) -> dict[str, int]:
        rows = self.lines.since(0)
        return {
            "answers": len(rows),
            "redirected": sum(1 for row in rows if row[3] > 0),
            "other_hosts": len({row[0] for row in rows} - {self.store, host_of(self.entry.source.endpoint)}),
        }

    def filter(self) -> dict[str, Any]:
        """One search without a condition, then one per search filter of the entry: how many items came and how many of
        them hold the condition (all of them: the source narrows; Otto, 21.12.2026: CQL2 JSON)."""
        self.sleep(FILTER_GAP_S)
        found: dict[str, Any] = {"without": self._search(SearchParams(limit=50))}
        plain = self._last_items
        for search_filter in self.entry.search_filters:
            condition = _probe_condition(search_filter, plain)
            self.sleep(FILTER_GAP_S)
            row = self._search(SearchParams(limit=50, conditions={search_filter.property: condition}))
            if "items" in row:
                row["matching"] = sum(_holds(item, search_filter.property, condition) for item in self._last_items)
            found[search_filter.property] = {"condition": _condition_text(condition), **row}
        return found

    def _search(self, params: SearchParams) -> dict[str, Any]:
        """How many items one search gave; a ``429`` waits the dialect's pause and asks once more."""
        pause = dialect_of(self.entry).rate_limit_pause_s
        refused: dict[str, Any] | None = None
        self._last_items: list[dict[str, Any]] = []
        while True:
            try:
                page = self._wait(search_items(self.entry, params, adapters=ADAPTER_SPECS, gateway=self.gateway))
            except UpstreamError as error:
                answer = {"failed": "UpstreamError", "status": error.status_code, **_error_word(error)}
                if error.status_code == 429 and pause is not None and refused is None:
                    refused = answer
                    self.sleep(pause + 1)
                    continue
                return answer if refused is None else {**answer, "before": refused}
            self._last_items = list(page.items)
            counted: dict[str, Any] = {"items": len(self._last_items)}
            return counted if refused is None else {**counted, "before": refused}

    def stretch(self) -> list[dict[str, Any]]:
        rows = []
        for index in range(len(self.urls)):
            with self._keyed(index) as reader:
                raw = reader.raw
                level = raw.overviews(1)[-1] if raw.overviews(1) else 1
                data = raw.read(1, out_shape=(max(1, raw.height // level), max(1, raw.width // level)))
            valid = data[data != 0]
            p2, p50, p98 = (float(v) for v in np.percentile(valid, [2, 50, 98])) if valid.size else (0.0, 0.0, 0.0)
            rows.append({"file": index, "p2": round(p2), "p50": round(p50), "p98": round(p98)})
        return rows

    def parallel(self) -> dict[str, list[dict[str, Any]]]:
        open_policy = replace(self.policy, host_connections={**self.policy.host_connections, self.store: max(PARALLEL)})
        sequential = []
        rows = []
        with gateway_on_loop(open_policy, self.build_gateway) as (gateway, loop):

            async def one(offset: int, size: int) -> tuple[ProbeAnswer, float]:
                started = time.monotonic()
                start = offset * size
                answer = await self._probe(0, {"Range": f"bytes={start}-{start + size - 1}"}, size, gateway)
                return answer, (time.monotonic() - started) * 1000

            async def together(count: int) -> list[tuple[ProbeAnswer, float]]:
                return list(await asyncio.gather(*(one(offset, PARALLEL_BYTES) for offset in range(count))))

            # One after another first: a refusal here needs no second connection (signature, rate or quota).
            for size in (CHUNK_BYTES, PARALLEL_BYTES):
                answers = []
                for offset in range(ONE_AFTER_ANOTHER):
                    answers.append(asyncio.run_coroutine_threadsafe(one(offset, size), loop).result(timeout=300))
                    self.sleep(1)
                sequential.append({"kib": size // 1024, **_tally([a for a, _ in answers]),
                                   "max_ms": round(max(ms for _, ms in answers))})
            self.sleep(2)
            for count in PARALLEL:
                answers = asyncio.run_coroutine_threadsafe(together(count), loop).result(timeout=300)
                rows.append({"at_once": count, **_tally([a for a, _ in answers]),
                             "max_ms": round(max(ms for _, ms in answers))})
                self.sleep(2)
        return {"one_after_another": sequential, "at_once": rows}


def render(results: dict[str, Any]) -> str:
    lines = []
    for name, value in results.items():
        if isinstance(value, list):
            lines.append(f"{name}:")
            lines.extend(f"  {json.dumps(row, sort_keys=True)}" for row in value)
        else:
            lines.append(f"{name}: {json.dumps(value, sort_keys=True)}")
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m earthx.api.measure_keyed")
    parser.add_argument("--key", type=Path, required=True, help="the key file, outside the repository")
    parser.add_argument("--json", type=Path, default=None, help="write the numbers there as well")
    args = parser.parse_args(sys.argv[1:] if argv is None else argv)
    configure_logging()
    try:
        # The ValueError of these two names the variable or the field, never a value (their messages are fixed).
        with stage("user_agent", ValueError):
            user_agent_from_env()
        with stage("key_file", CannotMeasure):
            values, files = read_key_file(args.key)
        with stage("credential", ValueError):
            credential = Credential("cdse", "s3", values)
        with stage("registry"):
            registry = dataset_registry()
        results = Measurement(registry, credential, files).run()
    except StepFailed as failed:
        print(failed.line(), file=sys.stderr)
        return 1
    except Exception as error:  # noqa: BLE001 - the kind only
        print(f"measure failed: {type(error).__name__}", file=sys.stderr)
        return 1
    print(render(results))
    if args.json is not None:
        args.json.write_text(json.dumps(results, indent=1, sort_keys=True), "utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
