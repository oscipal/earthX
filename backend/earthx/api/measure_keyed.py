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
* ``head``: per file its size and the bytes up to the first data block (what the head cache keeps).
* ``etag``: a range with ``If-Match`` of the right and of a wrong ``ETag`` (H8).
* ``tiles``: per file and zoom (z5, z8, z10, z12, z14, at the middle of the GCPs) the median of five tiles of
  (a) the opener without head cache, (b) the opener with it, (c) ``/vsicurl/`` signed through ``GDAL_HTTP_HEADERS``
  (H15 = 1: GDAL gets a signature per path, never the secret); requests, bytes, ms. ``first`` rows: the first tile of
  each way on a file, cold.
* ``tps``: the build of the ``WarpedVRT`` with the spline, and how far GDAL's GCP polynomial lies from it (H9).
* ``redirects``: answers of the store that sent the read elsewhere, and hosts other than the store (M4).
* ``parallel``: 1 to 8 ranges of 4 MiB at once with one key, the gateway's own cap of the store lifted for this step
  only: statuses and the longest wait (M4: what happens from the 5th connection on).
* ``filter``: a search with ``sat:orbit_state`` against one without, in the query extension: does it narrow (§9a)?
* ``stretch``: 2nd, 50th and 98th percentile of the DN of each file's coarsest overview (two scenes, one stretch?).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import math
import statistics
import sys
import threading
import time
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from typing import Any

import morecantile
import numpy as np
import rasterio
from rasterio.transform import GCPTransformer
from rasterio.vrt import WarpedVRT

from earthx.adapters import ADAPTER_SPECS, SearchParams, search_items
from earthx.api.dependencies import policy_from_registry
from earthx.catalog.datasets import registry as dataset_registry
from earthx.catalog.registry import DatasetConfig, DatasetRegistry, rewrite_href
from earthx.catalog.search_filters import ValuesCondition
from earthx.gateway import (
    Gateway,
    Policy,
    Resolver,
    check_url,
    host_of,
    resolve_host,
    user_agent_from_env,
)
from earthx.gateway.gdal import counting_gdal_lines, tile_gdal_options
from earthx.logging import configure_logging
from earthx.readers.cog import CogReader, asset_path, keyed_asset
from earthx.readers.credential import Credential
from earthx.readers.head_cache import HeadCache
from earthx.readers.key_check import check_key
from earthx.readers.key_limits import KeyLimits
from earthx.readers.keyed import KeyedReadFailed, KeyedVia
from earthx.readers.keyed_probe import range_outcome, signed_gdal_headers

DATASET = "sentinel-1-grd-cdse"
ZOOMS = (5, 8, 10, 12, 14)
REPEATS = 5
PARALLEL = range(1, 9)
PARALLEL_BYTES = 4 * 1024 * 1024
GRID = 20
WAYS = ("opener_cold", "opener_head", "vsicurl")
TMS = morecantile.tms.get("WebMercatorQuad")
_GATEWAY_LOGGER = "earthx.gateway"
_ACCOUNT = "measure"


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
    return error.kind if isinstance(error, KeyedReadFailed) else type(error).__name__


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
    ) -> None:
        self.build_gateway = build_gateway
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
        with stage("gateway"), gateway_lines() as lines, gateway_on_loop(self.policy, self.build_gateway) as (gateway, loop):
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
        return self.results

    def _step(self, name: str, step: Callable[[], Any]) -> None:
        started = time.monotonic()
        try:
            self.results[name] = step()
        except Exception as error:  # noqa: BLE001 - the kind only: a source's or the driver's text can name an address
            self.results[name] = {"failed": _kind(error)}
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

    def head(self) -> list[dict[str, Any]]:
        rows = []
        for index in range(len(self.urls)):
            heads = HeadCache()
            with self._keyed(index, heads):
                pass
            cached = heads.get(self.urls[index])
            with self._keyed(index) as reader:
                size = reader.raw.width, reader.raw.height
                gcps = len(reader.raw.gcps[0])
                levels = len(reader.raw.overviews(1))
            rows.append({
                "file": index, "pixels": list(size), "gcps": gcps, "overviews": levels,
                "head_bytes": len(cached.data) if cached else None, "file_mb": round(cached.size / 2**20, 1) if cached else None,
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
            name: self._wait(range_outcome(
                self.credential, self.urls[0], region=self.provider.s3_region, gateway=self.gateway,
                headers={"Range": "bytes=0-0", "If-Match": value}, first_bytes=1,
            ))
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
        options = {**tile_gdal_options(self.policy), "CPL_DEBUG": "ON", "GDAL_HTTP_HEADERS": signed}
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

    def tiles(self) -> list[dict[str, Any]]:
        rows = []
        for index in range(len(self.urls)):
            lon, lat = self._middle(index)
            heads = HeadCache()
            for way in self.ways:
                requests, sent, millis = self._one_tile(way, index, TMS.tile(lon, lat, ZOOMS[0]), heads)
                rows.append({"file": index, "zoom": ZOOMS[0], "way": way, "first": True, "requests": requests,
                             "kib": round(sent / 1024), "ms": round(millis)})
            for zoom in ZOOMS:
                tile = TMS.tile(lon, lat, zoom)
                for way in self.ways:
                    samples = [self._one_tile(way, index, tile, heads) for _ in range(REPEATS)]
                    rows.append({
                        "file": index, "zoom": zoom, "way": way, "first": False,
                        "requests": _median([s[0] for s in samples]), "kib": round(_median([s[1] for s in samples]) / 1024),
                        "ms": round(_median([s[2] for s in samples])),
                    })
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
        plain = self._wait(search_items(self.entry, SearchParams(limit=50), adapters=ADAPTER_SPECS, gateway=self.gateway))
        narrowed = self._wait(search_items(
            self.entry,
            SearchParams(limit=50, conditions={"sat:orbit_state": ValuesCondition(("ascending",))}),
            adapters=ADAPTER_SPECS, gateway=self.gateway,
        ))

        def states(items: list[dict[str, Any]]) -> dict[str, int]:
            found: dict[str, int] = {}
            for item in items:
                state = str(item.get("properties", {}).get("sat:orbit_state"))
                found[state] = found.get(state, 0) + 1
            return found

        return {"without": states(list(plain.items)), "ascending_only": states(list(narrowed.items))}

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

    def parallel(self) -> list[dict[str, Any]]:
        open_policy = replace(self.policy, host_connections={**self.policy.host_connections, self.store: max(PARALLEL)})
        rows = []
        with gateway_on_loop(open_policy, self.build_gateway) as (gateway, loop):

            async def one(offset: int) -> tuple[str, float]:
                started = time.monotonic()
                start = offset * PARALLEL_BYTES
                outcome = await range_outcome(
                    self.credential, self.urls[0], region=self.provider.s3_region, gateway=gateway,
                    headers={"Range": f"bytes={start}-{start + PARALLEL_BYTES - 1}"}, first_bytes=PARALLEL_BYTES,
                )
                return outcome, (time.monotonic() - started) * 1000

            async def together(count: int) -> list[tuple[str, float]]:
                return list(await asyncio.gather(*(one(offset) for offset in range(count))))

            for count in PARALLEL:
                answers = asyncio.run_coroutine_threadsafe(together(count), loop).result(timeout=300)
                outcomes: dict[str, int] = {}
                for outcome, _ in answers:
                    outcomes[outcome] = outcomes.get(outcome, 0) + 1
                rows.append({"at_once": count, "outcomes": outcomes, "max_ms": round(max(ms for _, ms in answers))})
                time.sleep(2)
        return rows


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
