"""The onboarding check with real data on the batch pull request (V5, adr/0031 §6; docs/plans/m5/v5-pruef-lauf.md).

Every entry the pull request adds or changes under ``backend/catalog/datasets/`` (at most :data:`MAX_ENTRIES`) is
checked in five steps against its real source, one entry after another (adr/0031 §6.3):

1. **reachable** — the health check of the platform (:mod:`earthx.discovery.health`, M5-24);
2. **items** — a sample of :data:`CHECK_ITEMS` items into the throwaway database of the job
   (:func:`earthx.discovery.materialize.sample_items`), or one search page for a federated entry;
3. **tile** — a tile of the first item through the real tiler, with the query of the standard visualisation (V3);
4. **job** — the check step of the entry's profile (V3) over about a square kilometre of the first item, run by the
   core in a process of its own with a time limit;
5. **statistics** — ``/statistics`` of the tiler on the first item, and the band statistics of the job's result.

An entry read with a user's own key (``access.account_paths: [W3]``) passes steps 1 and 2 as every other; steps 3 to 5
need a key, which the check never has (not in CI, not as a secret). There they must meet the platform's lock: the
tiler answers ``403`` with ``X-EarthX-Locked`` and ``no-store`` before any request to the source, the job route
refuses the job with ``409`` (the intake takes it, then the check of the key refuses it, M5-48), and no request
reaches a key host. A tile or a job without a key is a failure: the lock would
not hold (adr/0031 Nachtrag 22.12.2026, M5-47 plan §9a). The tile with a key is checked by the overall probe of
M5-47 PR 2.

A red step ends its entry; a host that failed with ``429``, ``5xx`` or no answer rests for the rest of the run, and
the entries on it are skipped. Nothing written by this module names an item, a tile, a path, an address or the area
of the job (adr/0031 §6.3, M5-Plan §10): a row holds the entry, the step, a status, a time and a short note.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import math
import multiprocessing
import os
import queue
import subprocess
import tempfile
import time
from collections import Counter
from collections.abc import Awaitable, Callable, Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

from rio_tiler.constants import WEB_MERCATOR_TMS

from earthx.adapters import ADAPTER_SPECS, SearchParams, search_items
from earthx.api.intake import AcceptedOrder, accept_order
from earthx.api.item_source import OrderRefused
from earthx.api.key_lock import LOCKED_HEADER
from earthx.api.keyed_orders import KeyedOrderRefused, keyed_order
from earthx.catalog.providers import KeyProvider
from earthx.catalog.registry import DatasetConfig, DatasetRegistry, ItemHolding
from earthx.discovery.health import check_entries, describe_error
from earthx.discovery.materialize import sample_items
from earthx.gateway import Gateway, GatewayError, host_of
from earthx.gateway.errors import HostResting, UpstreamError, UpstreamUnreachable
from earthx.processing.operators import REGISTRY as OPERATORS
from tests.catalog.entry_checks import (
    check_params,
    operator_of,
    order_json,
    render_params,
    statistics_hold,
    visible_pixels,
)
from tests_onboarding.job_child import run_job

DATASETS = "backend/catalog/datasets"
#: Items per entry (F2): enough for a tile and a job; the BEV feed takes 1 + 5 requests (adr/0031 §6.3: at most 10).
CHECK_ITEMS = 5
#: More entries than this in one pull request and the run stops before it asks any source (adr/0031 §6.4).
MAX_ENTRIES = 10
#: The time limit of one job (adr/0031 §6.3 step 4).
JOB_SECONDS = 300
#: Half the side of the job's area, in metres: about one square kilometre.
HALF_SIDE_M = 500.0
#: The tile: the lowest level from the entry's ``viewer.min_zoom`` (else this) whose tile lies inside the item.
FIRST_ZOOM = 10
LAST_ZOOM = 18
STEPS = ("reachable", "items", "tile", "job", "statistics")

#: What the tiler answers a read without a key of an entry with ``W3``, and the intake an order for one (M5-47 §3.4).
LOCKED_STATUS = 403
LOCKED_ORDER_STATUS = 409


class TooManyEntries(Exception):
    pass


@dataclass(slots=True)
class Step:
    name: str
    result: str  # ok, failed, skipped, not reached
    ms: int = 0
    note: str = ""


@dataclass(slots=True)
class Row:
    dataset_id: str
    sha256: str
    result: str = "ok"  # ok, failed, skipped, cached
    reason: str = ""
    steps: list[Step] = field(default_factory=list)
    #: Metadata requests per host through the gateway; GDAL's reads of the rasters pass it by (B8) and are not counted.
    requests: dict[str, int] = field(default_factory=dict)


class StepFailed(Exception):
    def __init__(self, note: str, *, resting_host: str | None = None) -> None:
        super().__init__(note)
        self.note = note
        #: The host that rests for the rest of the run after this failure.
        self.resting_host = resting_host


class TileClient(Protocol):
    def get(self, url: str, *, params: Any = None) -> Any: ...


# --- which entries ---------------------------------------------------------------------------------------------------


def changed_entries(base: str, *, repo: Path) -> list[str]:
    """The ids of the entry files the pull request adds or changes against ``base`` (a renamed file is a new one);
    deleted ones and other files do not count."""
    listed = subprocess.run(
        ["git", "diff", "--name-only", "--no-renames", "--diff-filter=AM", base, "HEAD", "--", DATASETS],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    return sorted(Path(line).stem for line in listed.splitlines() if line.endswith(".yaml"))


def file_hash(repo: Path, dataset_id: str) -> str:
    return hashlib.sha256((repo / DATASETS / f"{dataset_id}.yaml").read_bytes()).hexdigest()


def read_cache(path: Path | None) -> dict[str, Any]:
    if path is None or not path.is_file():
        return {}
    try:
        cached = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        return {}
    return cached if isinstance(cached, dict) else {}


def from_cache(cache: Mapping[str, Any], dataset_id: str, sha256: str) -> Row | None:
    """The passed row of an earlier run of the same file (F5: a red one runs again)."""
    entry = cache.get(dataset_id)
    if not isinstance(entry, dict) or entry.get("sha256") != sha256 or entry.get("result") != "ok":
        return None
    try:
        steps = [Step(**step) for step in entry.get("steps", [])]
    except TypeError:
        return None
    return Row(dataset_id, sha256, "cached", "passed in an earlier run of this file", steps, entry.get("requests", {}))


def write_cache(path: Path, rows: Iterable[Row]) -> None:
    kept = {row.dataset_id: asdict(row) | {"result": "ok"} for row in rows if row.result in ("ok", "cached")}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(kept, indent=2), encoding="utf-8")


# --- one entry -------------------------------------------------------------------------------------------------------


def hosts_of(config: DatasetConfig) -> set[str]:
    return {host_of(config.source.endpoint), *config.source.asset_hosts}


def _resting_host(error: GatewayError, config: DatasetConfig) -> str | None:
    """The host to rest after ``error``: the one the gateway names, else the entry's endpoint, whose metadata the
    gateway reads in steps 1, 2 and the intake of the job; ``None`` for an answer that is the entry's own fault."""
    if isinstance(error, HostResting):
        return error.host
    if isinstance(error, UpstreamError) and (error.status_code == 429 or error.status_code >= 500):
        return host_of(config.source.endpoint)
    if isinstance(error, UpstreamUnreachable):
        return host_of(config.source.endpoint)
    return None


def render_asset(config: DatasetConfig, item: Mapping[str, Any]) -> str:
    assets = item.get("assets") or {}
    for key in config.default_render.assets if config.default_render else ():
        if key in assets:
            return key
    if not assets:
        raise StepFailed("the item has no asset")
    return sorted(assets)[0]


def tile_for(bbox: Sequence[float], first_zoom: int) -> tuple[int, int, int]:
    """The tile around the middle of ``bbox`` at the lowest level from ``first_zoom`` that lies wholly inside it."""
    west, south, east, north = bbox[:4]
    lon, lat = (west + east) / 2, (south + north) / 2
    for zoom in range(first_zoom, LAST_ZOOM + 1):
        tile = WEB_MERCATOR_TMS.tile(lon, lat, zoom)
        bounds = WEB_MERCATOR_TMS.bounds(tile)
        if bounds.left >= west and bounds.right <= east and bounds.bottom >= south and bounds.top <= north:
            return tile.z, tile.x, tile.y
    tile = WEB_MERCATOR_TMS.tile(lon, lat, LAST_ZOOM)
    return tile.z, tile.x, tile.y


def job_area(bbox: Sequence[float]) -> dict[str, Any]:
    """About a square kilometre around the middle of ``bbox``, inside it; made here and named nowhere."""
    west, south, east, north = bbox[:4]
    lon, lat = (west + east) / 2, (south + north) / 2
    dlat = HALF_SIDE_M / 111_320.0
    dlon = HALF_SIDE_M / (111_320.0 * max(math.cos(math.radians(lat)), 0.01))
    w, e = max(west, lon - dlon), min(east, lon + dlon)
    s, n = max(south, lat - dlat), min(north, lat + dlat)
    return {"type": "Polygon", "coordinates": [[[w, s], [e, s], [e, n], [w, n], [w, s]]]}


@dataclass(slots=True)
class Seams:
    """What the check of one entry asks of the outside, each replaceable by a test."""

    #: Step 1: the health check's row for the entry.
    reach: Callable[[DatasetConfig], Awaitable[Any]]
    #: Step 2: the items of the sample.
    items: Callable[[DatasetConfig], Awaitable[Sequence[dict[str, Any]]]]
    #: Steps 3 and 5: the tiler.
    tiler: TileClient
    #: Step 4: the order accepted and run; what the job left.
    job: Callable[[DatasetConfig, dict[str, Any], str], Awaitable[Mapping[str, Any]]]


@contextmanager
def _timed(row: Row, name: str) -> Iterator[Step]:
    step = Step(name, "ok")
    started = time.monotonic()
    try:
        yield step
    except StepFailed as failure:
        step.result, step.note = "failed", failure.note
        raise
    except Exception as error:  # a fault inside one step ends its entry, never the run of the others
        step.result, step.note = "failed", f"unexpected {describe_error(error)}"
        raise StepFailed(step.note) from None
    finally:
        step.ms = round((time.monotonic() - started) * 1000)
        row.steps.append(step)


async def _guarded(call: Awaitable[Any], config: DatasetConfig) -> Any:
    try:
        return await call
    except StepFailed:
        raise
    except GatewayError as error:
        raise StepFailed(describe_error(error), resting_host=_resting_host(error, config)) from None
    except Exception as error:  # what one source hands over never ends the run of the others
        raise StepFailed(describe_error(error)) from None


def _item_path(config: DatasetConfig, item: Mapping[str, Any]) -> str:
    return f"/collections/{config.dataset_id}/items/{item['id']}"


def expect_lock(answer: Any, provider: KeyProvider) -> str:
    """The note of a read refused by the lock on an entry with a user's key; :class:`StepFailed` for anything else,
    above all a ``200``: a tile or statistics without a key mean the lock does not hold."""
    status = answer.status_code
    if status == 200:
        raise StepFailed("answered 200 without a key: the lock does not hold")
    if status != LOCKED_STATUS:
        raise StepFailed(f"answered {status}, expected the lock {LOCKED_STATUS}")
    if answer.headers.get(LOCKED_HEADER) != provider.provider_id:
        raise StepFailed(f"answered {LOCKED_STATUS} without the lock of {provider.provider_id}")
    if "no-store" not in answer.headers.get("cache-control", ""):
        raise StepFailed(f"the lock of {provider.provider_id} may be cached")
    return f"locked without a key ({LOCKED_STATUS}, {provider.provider_id})"


def _order(config: DatasetConfig, item: Mapping[str, Any], asset: str) -> tuple[str, str] | None:
    """The check step's operator and the order over about a square kilometre of ``item``; ``None`` without one."""
    assignment = operator_of(config)
    if assignment is None:
        return None
    op, op_version = assignment
    try:
        params = check_params(config, op)
    except AssertionError:
        raise StepFailed(f"no parameters for the check step {op}") from None
    order = order_json(
        config.dataset_id,
        item["id"],
        assets=[asset],
        aoi=job_area(item["bbox"]),
        step={"op": op, "op_version": op_version, "params": params},
        output_bands=[asset] if op == "mask" else None,
    )
    return op, order


async def check_entry(config: DatasetConfig, row: Row, seams: Seams, *, provider: KeyProvider | None = None) -> None:
    """The five steps of one entry into ``row``; :class:`StepFailed` from the step that ended it. ``provider``: the
    provider whose key the entry needs; steps 3 to 5 then expect the lock (:func:`check_locked`)."""
    with _timed(row, "reachable") as step:
        reached = await seams.reach(config)
        if reached.result != "ok":
            raise StepFailed(reached.reason or reached.result, resting_host=reached.resting_host)

    with _timed(row, "items") as step:
        items = list(await _guarded(seams.items(config), config))
        if not items:
            raise StepFailed("the source gave no item")
        step.note = f"{len(items)} items"
        item = items[0]
        asset = render_asset(config, item)
    path = _item_path(config, item)
    if provider is not None:
        await check_locked(config, row, seams, item, asset, provider)
        return

    with _timed(row, "tile") as step:
        answer = seams.tiler.get(_tile_path(config, item, path), params=render_params(config, asset))
        if answer.status_code != 200:
            raise StepFailed(f"answered {answer.status_code}")
        visible = visible_pixels(answer.content)
        if visible == 0:
            raise StepFailed("the tile holds nodata only")
        step.note = f"zoom {_tile_of(config, item)[0]}, {round(100 * visible / (256 * 256))} % visible"

    with _timed(row, "job") as step:
        ordered = _order(config, item, asset)
        if ordered is None:
            step.result, step.note = "skipped", "no check step for this entry"
            done: Mapping[str, Any] | None = None
        else:
            op, order = ordered
            done = await _guarded(seams.job(config, item, order), config)
            if "error" in done:
                raise StepFailed(str(done["error"]))
            if not done["is_cog"]:
                raise StepFailed("the result is no valid COG")
            if done["valid_pixels"] <= 0:
                raise StepFailed("the result holds no valid pixel")
            step.note = f"{op}, {done['kilobytes']} KB"

    with _timed(row, "statistics") as step:
        answer = seams.tiler.get(f"{path}/statistics", params={"asset": asset})
        if answer.status_code != 200:
            raise StepFailed(f"answered {answer.status_code}")
        bands = answer.json()
        if not bands or any(band.get("count", 0) <= 0 for band in bands.values()):
            raise StepFailed("no valid pixel")
        if done is not None and not statistics_hold(done["properties"]):
            raise StepFailed("the result carries no statistics of its bands")


def _tile_of(config: DatasetConfig, item: Mapping[str, Any]) -> tuple[int, int, int]:
    first = config.viewer.min_zoom if config.viewer is not None and config.viewer.min_zoom is not None else FIRST_ZOOM
    return tile_for(item["bbox"], first)


def _tile_path(config: DatasetConfig, item: Mapping[str, Any], path: str) -> str:
    zoom, x, y = _tile_of(config, item)
    return f"{path}/tiles/WebMercatorQuad/{zoom}/{x}/{y}.png"


async def check_locked(
    config: DatasetConfig, row: Row, seams: Seams, item: dict[str, Any], asset: str, provider: KeyProvider
) -> None:
    """Steps 3 to 5 of an entry read with a user's key, without one: each must meet the lock (M5-47 §9a)."""
    path = _item_path(config, item)
    with _timed(row, "tile") as step:
        step.note = expect_lock(
            seams.tiler.get(_tile_path(config, item, path), params=render_params(config, asset)), provider
        )

    with _timed(row, "job") as step:
        ordered = _order(config, item, asset)
        if ordered is None:
            step.result, step.note = "skipped", "no check step for this entry"
        else:
            try:
                await seams.job(config, item, ordered[1])
            except (OrderRefused, KeyedOrderRefused) as refused:
                status = refused.status_code if isinstance(refused, OrderRefused) else refused.status
                if status != LOCKED_ORDER_STATUS:
                    raise StepFailed(f"refused with {status}, expected {LOCKED_ORDER_STATUS}") from None
                step.note = f"refused without a key ({LOCKED_ORDER_STATUS})"
            else:
                raise StepFailed("a job ran without a key: the lock does not hold")

    with _timed(row, "statistics") as step:
        step.note = expect_lock(seams.tiler.get(f"{path}/statistics", params={"asset": asset}), provider)


class _RequestCounter(logging.Handler):
    """Counts the gateway's one line per request by host, and keeps the lines (with their paths) out of every log."""

    def __init__(self) -> None:
        super().__init__(logging.INFO)
        self.hosts: Counter[str] = Counter()

    def emit(self, record: logging.LogRecord) -> None:
        host = getattr(record, "gateway_host", None)
        if host:
            self.hosts[host] += 1


@contextmanager
def silenced_logs() -> Iterator[None]:
    """No log record reaches a handler while the check runs (adr/0031 §6.3, M5-Plan §10).

    The tiler logs every request with its path, which names the item and the tile; GDAL's messages carry the
    address of the file. The table and the report are the check's only output; pytest's capture and Python's last
    resort get nothing to show.
    """
    root = logging.getLogger()
    saved = root.handlers[:], logging.lastResort
    root.handlers[:] = [logging.NullHandler()]
    logging.lastResort = None
    try:
        yield
    finally:
        root.handlers[:] = saved[0]
        logging.lastResort = saved[1]


@contextmanager
def counted_requests() -> Iterator[_RequestCounter]:
    logger = logging.getLogger("earthx.gateway")
    counter = _RequestCounter()
    saved = (logger.level, logger.propagate)
    logger.setLevel(logging.INFO)
    logger.propagate = False
    logger.addHandler(counter)
    try:
        yield counter
    finally:
        logger.removeHandler(counter)
        logger.setLevel(saved[0])
        logger.propagate = saved[1]


async def check_all(
    ids: Sequence[str],
    *,
    registry: DatasetRegistry,
    hashes: Mapping[str, str],
    cache: Mapping[str, Any],
    seams: Seams,
) -> list[Row]:
    """One row per id, in order: cached, skipped, or checked; :class:`TooManyEntries` before any request."""
    if len(ids) > MAX_ENTRIES:
        raise TooManyEntries(f"{len(ids)} entries, more than {MAX_ENTRIES}: too many entries for one run")
    known = {config.dataset_id: config for config in registry}
    resting: set[str] = set()
    rows: list[Row] = []
    for dataset_id in ids:
        sha256 = hashes.get(dataset_id, "")
        cached = from_cache(cache, dataset_id, sha256)
        if cached is not None:
            rows.append(cached)
            continue
        row = Row(dataset_id, sha256)
        rows.append(row)
        config = known.get(dataset_id)
        if config is None:
            row.result, row.reason = "failed", "not a full entry of the registry"
            continue
        if waiting := sorted(hosts_of(config) & resting):
            row.result, row.reason = "skipped", f"host {waiting[0]} rests after an earlier failure"
            continue
        provider = registry.key_provider(config)
        with counted_requests() as counter:
            try:
                await check_entry(config, row, seams, provider=provider)
            except StepFailed as failure:
                row.result, row.reason = "failed", f"{row.steps[-1].name}: {failure.note}"
                if failure.resting_host:
                    resting.add(failure.resting_host)
        row.requests = dict(sorted(counter.hosts.items()))
        if provider is not None and row.result == "ok" and set(row.requests) & provider.key_hosts:
            row.result, row.reason = "failed", "a request without a key reached a key host"
        reached = {step.name for step in row.steps}
        row.steps += [Step(name, "not reached") for name in STEPS if name not in reached]
    return rows


# --- the real seams --------------------------------------------------------------------------------------------------


def real_seams(conn: Any, *, registry: DatasetRegistry, source_gateway: Gateway, tiler: TileClient) -> Seams:
    """The health check, the sample and the job against the real source, the throwaway database and the core."""

    async def reach(config: DatasetConfig) -> Any:
        (row,) = await check_entries([config], gateway=source_gateway, day=datetime.now(UTC).date(), share="all")
        return row

    async def items(config: DatasetConfig) -> Sequence[dict[str, Any]]:
        if config.source.item_holding is ItemHolding.MATERIALIZED:
            try:
                written = await sample_items(conn, config, gateway=source_gateway, limit=CHECK_ITEMS)
            except BaseException:
                # A refused item ends the transaction; the next entry starts on a clean one.
                conn.rollback()
                raise
            conn.commit()
            return written
        page = await search_items(
            config, SearchParams(limit=CHECK_ITEMS), adapters=ADAPTER_SPECS, gateway=source_gateway
        )
        return page.items

    async def job(config: DatasetConfig, item: dict[str, Any], order: str) -> Mapping[str, Any]:
        async def item_source(dataset_id: str, item_id: str) -> dict[str, Any]:
            return item

        accepted = await accept_without_key(order, registry=registry, item_source=item_source, gateway=source_gateway)
        return await asyncio.to_thread(run_with_limit, accepted.recipe.model_dump_json(), JOB_SECONDS)

    return Seams(reach=reach, items=items, tiler=tiler, job=job)


async def accept_without_key(order: str, *, registry: Any, item_source: Any, gateway: Any) -> AcceptedOrder:
    """The job route for a visitor without a key: the intake, then the check of the key (M5-48 §2.5), which refuses an
    order on an entry read with a key with :class:`KeyedOrderRefused` (``409``) before anything is placed or read."""
    accepted = await accept_order(order, registry=registry, operators=OPERATORS, item_source=item_source, gateway=gateway)
    if accepted.key_provider is not None:
        await keyed_order(None, None, accepted.key_provider)
    return accepted


def run_with_limit(recipe: str, seconds: float) -> Mapping[str, Any]:
    """The recipe (its JSON) in a spawned process, stopped after ``seconds``.

    The answer is taken off the queue before the process is joined: a child whose answer fills the pipe cannot end
    until it is read.
    """
    context = multiprocessing.get_context("spawn")
    answer = context.Queue()
    with tempfile.TemporaryDirectory(prefix="onboarding-job-") as workdir:
        process = context.Process(target=run_job, args=(recipe, workdir, answer), daemon=True)
        process.start()
        deadline = time.monotonic() + seconds
        try:
            while True:
                try:
                    return answer.get(timeout=max(0.0, min(1.0, deadline - time.monotonic())))
                except queue.Empty:
                    if not process.is_alive():
                        return {"error": f"the job process ended with code {process.exitcode}"}
                    if time.monotonic() >= deadline:
                        return {"error": f"longer than {seconds:.0f} s"}
        finally:
            if process.is_alive():
                process.terminate()
            process.join()


# --- the result ------------------------------------------------------------------------------------------------------


def _cell(row: Row, name: str) -> str:
    step = next((step for step in row.steps if step.name == name), None)
    if step is None:
        return "—"
    text = f"{step.result} {step.ms} ms" if step.result in ("ok", "failed") else step.result
    return f"{text} ({step.note})" if step.note else text


def summary(rows: Iterable[Row], *, note: str = "") -> str:
    """The table of the job's summary (adr/0031 §6.3), one line per entry."""
    lines = ["## Onboarding check", ""]
    if note:
        lines += [note, ""]
    rows = list(rows)
    if not rows:
        return "\n".join([*lines, "No new or changed entry under `backend/catalog/datasets/`."]) + "\n"
    lines += [
        "| Entry | Result | Reachable | Items | Tile | Job | Statistics | Requests per host | Note |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for row in rows:
        requests = ", ".join(f"{host} {count}" for host, count in row.requests.items()) or "—"
        cells = [_cell(row, name) for name in STEPS]
        lines.append(f"| {row.dataset_id} | {row.result} | {' | '.join(cells)} | {requests} | {row.reason or '—'} |")
    return "\n".join(lines) + "\n"


def write_report(path: Path, rows: Iterable[Row], *, started: datetime) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"started": started.isoformat(), "rows": [asdict(row) for row in rows]}, indent=2))


def env_path(name: str) -> Path | None:
    value = os.environ.get(name)
    return Path(value) if value else None
