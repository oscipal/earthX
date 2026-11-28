"""T-D: does the source of every full entry still answer? (V4, adr/0031 §6.6, F15; docs/plans/m5/v4-live-smoke.md)

One file for every entry of the registry instead of one file per dataset, so that a new entry changes neither this
directory nor ``.github/`` (adr/0031 §9 case 11). Runs on the schedule of the live smokes in GitHub Actions, never in a
pull request and never in a cloud session (adr/0002 §2).

Three requests per entry, through the adapter's own reading where it has one (plan §3.1): the catalogue (a collection,
a bucket listing, a service feed), one item or object, and a range of 16 bytes of one of its assets whose first bytes
fit the entry's format. From :data:`ROTATION_FROM` entries on, a run checks only the seventh whose turn it is, so every
entry comes up once a week (plan §3.2).

Courtesy as on the platform (plan §3.3): one gateway for the whole run with the limits per host of ``hosts.yaml``, the
gateway's own retries and ``Retry-After``, entries one after another; a host that failed rests for the rest of the run.
Nothing names an item, a tile, a path or an address (plan §3.4): a row holds the entry, the step, a status and a time.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import time
from collections.abc import AsyncIterator, Awaitable, Callable, Iterable, Mapping
from contextlib import asynccontextmanager
from dataclasses import asdict, dataclass, field
from datetime import UTC, date, datetime
from typing import Any, TypeVar

import pytest
from defusedxml import ElementTree

from earthx.adapters import UnsupportedSource, UpstreamShapeError, bev_atom, cop_dem_bucket, stac_api
from earthx.adapters.federated_search import SearchParams
from earthx.catalog.datasets import registry
from earthx.catalog.registry import AdapterKind, DataFormat, DatasetConfig
from earthx.discovery import meteoswiss_grid
from earthx.gateway import Gateway, GatewayError, Policy, host_of
from earthx.gateway.errors import HostResting, UpstreamError, UpstreamUnreachable

pytestmark = pytest.mark.anyio

#: From this many full entries on, a run checks one seventh of them (adr/0031 §6.6).
ROTATION_FROM = 100
DAYS = 7
#: ``rotation`` (the default) or ``all``; set by the manual run's input ``share``.
SHARE_ENV = "EARTHX_LIVE_SMOKE_SHARE"
SHARES = ("rotation", "all")
#: Where the JSON report goes, if set (the workflow uploads it as an artifact).
REPORT_ENV = "EARTHX_LIVE_SMOKE_REPORT"
SUMMARY_ENV = "GITHUB_STEP_SUMMARY"
RANGE = "bytes=0-15"
#: The first bytes of a file of each format: TIFF in either byte order; HDF5 (NetCDF-4) or NetCDF classic.
SIGNATURES: Mapping[DataFormat, tuple[bytes, ...]] = {
    DataFormat.COG: (b"II", b"MM"),
    DataFormat.NETCDF_REFS: (b"\x89HDF\r\n\x1a\n", b"CDF\x01", b"CDF\x02"),
}
#: The gateway writes one line per request with its path; at WARNING pytest has none to show on a failure.
QUIET_LOGGERS = ("earthx.gateway",)

T = TypeVar("T")


class SmokeFailure(Exception):
    """One step of one entry failed; the text names the step and a reason, never an address or an id."""

    def __init__(self, step: str, reason: str, *, resting_host: str | None = None) -> None:
        super().__init__(f"{step}: {reason}")
        self.step = step
        self.reason = reason
        #: The host that should rest for the rest of the run, where the source asked to be left alone or did not answer.
        self.resting_host = resting_host


@dataclass(frozen=True, slots=True)
class Step:
    name: str
    status: int | None
    ms: int


@dataclass(slots=True)
class Row:
    dataset_id: str
    result: str = "ok"
    reason: str = ""
    steps: list[Step] = field(default_factory=list)


def _describe(error: Exception) -> str:
    """Class and status only: an ``UpstreamError`` carries an excerpt of the answer, which stays out of the log."""
    if isinstance(error, UpstreamError):
        return f"{type(error).__name__} {error.status_code}"
    return type(error).__name__


def _rests(error: GatewayError) -> bool:
    if isinstance(error, UpstreamError):
        return error.status_code == 429 or error.status_code >= 500
    return isinstance(error, (UpstreamUnreachable, HostResting))


@dataclass(slots=True)
class Probe:
    """Times the steps of one entry and turns every failure into a :class:`SmokeFailure`."""

    gateway: Gateway
    config: DatasetConfig
    steps: list[Step] = field(default_factory=list)

    async def run(self, step: str, host: str, call: Awaitable[T]) -> T:
        started = time.monotonic()
        try:
            result = await call
        except GatewayError as error:
            raise SmokeFailure(step, _describe(error), resting_host=host if _rests(error) else None) from None
        except (UpstreamShapeError, UnsupportedSource, ValueError) as error:
            raise SmokeFailure(step, _describe(error)) from None
        self.steps.append(Step(step, getattr(result, "status_code", None), round((time.monotonic() - started) * 1000)))
        return result

    async def get(self, step: str, url: str, **options: Any) -> Any:
        return await self.run(step, host_of(url), self.gateway.get(url, **options))

    async def head(self, step: str, url: str) -> Any:
        return await self.run(step, host_of(url), self.gateway.head(url))

    async def collection(self, url: str) -> None:
        answer = await self.get("catalog", url)
        try:
            found = answer.json().get("id")
        except (ValueError, AttributeError):
            found = None
        if found != self.config.source.source_collection_id:
            raise SmokeFailure("catalog", "the collection answers under another id")

    async def range(self, href: str) -> None:
        """16 bytes of the asset: ``206``, and the first bytes are a file of the entry's format."""
        try:
            on_asset_host = href.startswith("https://") and host_of(href) in self.config.source.asset_hosts
        except GatewayError:
            on_asset_host = False
        if not on_asset_host:
            raise SmokeFailure("item", "the asset lies on no asset host of the entry")
        part = await self.get("range", href, headers={"range": RANGE})
        if part.status_code != 206:
            raise SmokeFailure("range", f"answered {part.status_code}, not 206")
        signatures = SIGNATURES.get(self.config.format)
        if signatures is None:
            raise SmokeFailure("range", f"the smoke knows no signature of the format {self.config.format.value}")
        if not part.content.startswith(signatures):
            raise SmokeFailure("range", f"the first bytes are no file of the format {self.config.format.value}")


def _render_href(config: DatasetConfig, item: Mapping[str, Any]) -> str:
    """The first asset of the standard visualisation the item has (Sentinel-1: ``vv`` or ``hh``)."""
    assets = item.get("assets") if isinstance(item.get("assets"), dict) else {}
    for key in config.default_render.assets if config.default_render else ():
        href = assets.get(key, {}).get("href") if isinstance(assets.get(key), dict) else None
        if isinstance(href, str):
            return href
    raise SmokeFailure("item", "the item has no asset of the standard visualisation")


def _bucket_texts(raw: bytes, tag: str) -> list[str]:
    try:
        root = ElementTree.fromstring(raw)
    except Exception:
        raise SmokeFailure("catalog", "the bucket listing is no XML") from None
    return [element.text for element in root.iter() if element.tag.rsplit("}", 1)[-1] == tag and element.text]


async def _stac_api(probe: Probe) -> None:
    config = probe.config
    await probe.collection(f"{config.source.endpoint}/collections/{config.source.source_collection_id}")
    search = stac_api.search_items(config, SearchParams(limit=1), gateway=probe.gateway)
    page = await probe.run("item", host_of(config.source.endpoint), search)
    if not page.items:
        raise SmokeFailure("item", "the search found no item")
    await probe.range(_render_href(config, page.items[0]))


async def _cop_dem_bucket(probe: Probe) -> None:
    endpoint = probe.config.source.endpoint
    listing = await probe.get("catalog", f"{endpoint}/", params={"list-type": "2", "delimiter": "/", "max-keys": "5"})
    names = [name.rstrip("/") for name in _bucket_texts(listing.content, "Prefix")]
    tiles = [name for name in names if cop_dem_bucket._TILE_NAME_RE.match(name)]
    if not tiles:
        raise SmokeFailure("catalog", "the listing names no tile")
    href = f"{endpoint}/{tiles[0]}/{tiles[0]}.tif"
    await probe.head("item", href)
    await probe.range(href)


async def _esa_worldcover_bucket(probe: Probe) -> None:
    config = probe.config
    prefix = f"{config.source.source_collection_id}/map/"
    params = {"list-type": "2", "prefix": prefix, "max-keys": "5"}
    listing = await probe.get("catalog", f"{config.source.endpoint}/", params=params)
    keys = [key for key in _bucket_texts(listing.content, "Key") if key.endswith("_Map.tif")]
    if not keys:
        raise SmokeFailure("catalog", "the listing names no map")
    href = f"{config.source.endpoint}/{keys[0]}"
    await probe.head("item", href)
    await probe.range(href)


async def _bev_atom(probe: Probe) -> None:
    config = probe.config
    model = config.source.source_collection_id.removeprefix("ALS ")
    service = await probe.get("catalog", config.source.endpoint)
    try:
        by_date, _ = bev_atom.tiles_by_date(service.content, model)
    except UpstreamShapeError as error:
        raise SmokeFailure("catalog", _describe(error)) from None
    newest = max(by_date)
    tile, entry = min(by_date[newest].items())
    link = bev_atom.dataset_feed_of(entry)
    if link is None:
        raise SmokeFailure("catalog", "the newest tile links no dataset feed")
    feed = await probe.get("item", link)
    try:
        href = bev_atom.file_of(feed.content, model=model, tile=tile, day=newest, asset_hosts=config.source.asset_hosts)
    except UpstreamShapeError as error:
        raise SmokeFailure("item", _describe(error)) from None
    if href is None:
        raise SmokeFailure("item", "the dataset feed holds not exactly its one file")
    await probe.range(href)


async def _meteoswiss_grid(probe: Probe) -> None:
    config = probe.config
    await probe.collection(config.source.endpoint.removesuffix("/items"))
    listing = meteoswiss_grid.list_units(config, gateway=probe.gateway, known_groups={})
    units = (await probe.run("item", host_of(config.source.endpoint), listing)).units
    quantity = config.default_render.assets[0] if config.default_render else None
    mine = [
        unit
        for unit in units
        if (file := meteoswiss_grid.parse_name(config, unit.key)) is not None and file.asset_key == quantity
    ]
    if not mine:
        raise SmokeFailure("item", "the item list holds no file of the standard visualisation")
    await probe.range(max(mine, key=lambda unit: unit.key).href)


#: One check per adapter a full entry names; a new adapter is preliminary work (adr/0031 §9 case 2) and brings its line.
ENTRY_CHECKS: Mapping[AdapterKind, Callable[[Probe], Awaitable[None]]] = {
    AdapterKind.EARTH_SEARCH_V1: _stac_api,
    AdapterKind.FSDI_STAC_V1: _stac_api,
    AdapterKind.COP_DEM_BUCKET: _cop_dem_bucket,
    AdapterKind.ESA_WORLDCOVER_BUCKET: _esa_worldcover_bucket,
    AdapterKind.BEV_ATOM: _bev_atom,
    AdapterKind.METEOSWISS_GRID: _meteoswiss_grid,
}


def group_of(dataset_id: str) -> int:
    """The day of the week an entry's turn falls on, from its id alone: a new entry moves no other one."""
    return int.from_bytes(hashlib.sha256(dataset_id.encode("utf-8")).digest()[:8], "big") % DAYS


def todays_share(dataset_ids: Iterable[str], *, day: date, share: str | None) -> set[str]:
    """All entries below :data:`ROTATION_FROM` or with ``share == "all"``; else those whose group is today's."""
    share = share or "rotation"
    if share not in SHARES:
        raise ValueError(f"{SHARE_ENV} is one of {', '.join(SHARES)}")
    ids = set(dataset_ids)
    if share == "all" or len(ids) < ROTATION_FROM:
        return ids
    return {dataset_id for dataset_id in ids if group_of(dataset_id) == day.toordinal() % DAYS}


def _hosts(config: DatasetConfig) -> set[str]:
    return {host_of(config.source.endpoint), *config.source.asset_hosts}


async def check_entries(
    entries: Iterable[DatasetConfig], *, gateway: Gateway, day: date, share: str | None
) -> list[Row]:
    """One row per entry, in the order of the ids; an entry not due or on a resting host is skipped with its reason."""
    entries = sorted(entries, key=lambda config: config.dataset_id)
    due = todays_share((config.dataset_id for config in entries), day=day, share=share)
    resting: set[str] = set()
    rows: list[Row] = []
    for config in entries:
        row = Row(config.dataset_id)
        rows.append(row)
        if config.dataset_id not in due:
            row.result, row.reason = "skipped", "not today's share"
            continue
        if waiting := sorted(_hosts(config) & resting):
            row.result, row.reason = "skipped", f"host {waiting[0]} rests after an earlier failure"
            continue
        check = ENTRY_CHECKS.get(config.source.adapter)
        if check is None:
            row.result, row.reason = "failed", f"the smoke has no check for the adapter {config.source.adapter.value}"
            continue
        probe = Probe(gateway, config)
        try:
            await check(probe)
        except SmokeFailure as failure:
            row.result, row.reason = "failed", str(failure)
            if failure.resting_host:
                resting.add(failure.resting_host)
        row.steps = probe.steps
    return rows


def summary(rows: Iterable[Row]) -> str:
    """The table of the job's summary: a row per entry, each step with status and time."""
    lines = ["| Entry | Catalogue | Item | Range | Result |", "|---|---|---|---|---|"]
    for row in rows:
        cells = {step.name: f"{step.status or 'ok'} · {step.ms} ms" for step in row.steps}
        result = row.result + (f": {row.reason}" if row.reason else "")
        lines.append(
            f"| {row.dataset_id} | {cells.get('catalog', '–')} | {cells.get('item', '–')} | {cells.get('range', '–')} "
            f"| {result} |"
        )
    return "\n".join(lines) + "\n"


def write_report(rows: list[Row], *, started: datetime, environ: Mapping[str, str]) -> None:
    if path := environ.get(SUMMARY_ENV):
        with open(path, "a", encoding="utf-8") as handle:
            handle.write("## Live smoke over the registry\n\n" + summary(rows))
    if path := environ.get(REPORT_ENV):
        report = {"started": started.isoformat(), "rows": [asdict(row) for row in rows]}
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(report, handle, indent=2)


def policy_for(entries: Iterable[DatasetConfig]) -> Policy:
    """Exactly the hosts of the full entries, each with its limits of ``hosts.yaml`` (M5-36), as ``materialize`` sets them."""
    entries = list(entries)
    allowed = frozenset(host for config in entries for host in _hosts(config))
    limits = {host: limit for host, limit in registry().host_limits.items() if host in allowed}
    return Policy(
        allowed_hosts=allowed,
        host_connections={host: limit.connections for host, limit in limits.items()},
        host_intervals={host: limit.interval_s for host, limit in limits.items() if limit.interval_s is not None},
        host_read_timeouts={host: limit.timeout_s for host, limit in limits.items() if limit.timeout_s is not None},
    )


@asynccontextmanager
async def open_gateway() -> AsyncIterator[Gateway]:
    async with Gateway(policy_for(registry())) as gateway:
        yield gateway


@pytest.fixture
async def gateway() -> AsyncIterator[Gateway]:
    async with open_gateway() as gateway:
        yield gateway


async def test_every_full_entry_answers_three_requests(gateway: Gateway) -> None:
    """Every full entry of the registry, or today's seventh of them; a red entry ends only its own row."""
    levels = {name: logging.getLogger(name).level for name in QUIET_LOGGERS}
    for name in QUIET_LOGGERS:
        logging.getLogger(name).setLevel(logging.WARNING)
    started = datetime.now(UTC)
    rows: list[Row] = []
    try:
        rows = await check_entries(registry(), gateway=gateway, day=started.date(), share=os.environ.get(SHARE_ENV))
    finally:
        write_report(rows, started=started, environ=os.environ)
        for name, level in levels.items():
            logging.getLogger(name).setLevel(level)
    failed = [f"{row.dataset_id}: {row.reason}" for row in rows if row.result == "failed"]
    assert not failed, "\n".join(failed)
