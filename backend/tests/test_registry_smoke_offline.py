"""The general live smoke (V4, docs/plans/m5/v4-live-smoke.md §3.8), replayed without the network.

``backend/tests_live/test_registry_smoke.py`` checks every full entry against its real source, and only in GitHub
Actions (adr/0002 §2). Here it runs against one synthetic source per adapter, through the same seam as the replay of
M4-27 (``tests/test_live_smoke_dry_run.py``): a gateway over a ``MockTransport``, with resolving and waiting replaced.

What this proves: every entry of the registry passes with three requests, each step can fail and says so without an
address, the rotation gives every entry one day a week, and a failing host rests. What it cannot prove is the source.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from collections import Counter
from collections.abc import Callable
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path
from types import ModuleType
from typing import Any

import httpx
import pytest
import yaml

from earthx.catalog.hosts import HARVEST_MIN_INTERVAL_S, harvest_interval
from earthx.catalog.registry import AdapterKind, DataFormat, DatasetConfig
from earthx.discovery import health as HEALTH
from earthx.discovery import meteoswiss_grid
from earthx.gateway import Gateway, host_of
from tests.catalog.entries import REGISTRY

pytestmark = pytest.mark.anyio

TESTS = Path(__file__).resolve().parent
REPO = TESTS.parents[1]
WORKFLOW = REPO / ".github" / "workflows" / "live-smoke.yml"

Handler = Callable[[httpx.Request], httpx.Response]

TIFF_HEADER = b"II*\x00\x08\x00\x00\x00" + b"\x00" * 8
HDF5_HEADER = b"\x89HDF\r\n\x1a\n" + b"\x00" * 8
#: Made-up names that never denote a real tile or scene; the tests below look for them in every output.
SECRET_TILE = "S99_00_W999_00"
SECRET_SCENE = "SYNTH_SCENE_0"


def _load() -> ModuleType:
    path = TESTS.parent / "tests_live" / "test_registry_smoke.py"
    spec = importlib.util.spec_from_file_location("tests_live_offline.test_registry_smoke", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    # Its dataclasses look their module up by name.
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


SMOKE = _load()


def _fixture(name: str) -> dict[str, Any]:
    return json.loads((TESTS / "fixtures" / "earth_search" / f"{name}.json").read_text(encoding="utf-8"))


def _json(payload: Any) -> httpx.Response:
    return httpx.Response(200, json=payload)


def _entry(adapter: AdapterKind) -> DatasetConfig:
    return next(config for config in REGISTRY if config.source.adapter is adapter)


def _stac_item(config: DatasetConfig) -> dict[str, Any]:
    """One item of a STAC API: the recorded Sentinel item, or a swissALTI3D one keyed by its file names (M5-08)."""
    if config.dataset_id == "sentinel-1-grd":
        return {**_fixture("sentinel_1_search")["features"][0], "id": SECRET_SCENE}
    if config.source.adapter is AdapterKind.CDSE_STAC_V1:
        page = json.loads((TESTS / "fixtures" / "cdse" / "search_page.json").read_text(encoding="utf-8"))
        return {**page["features"][0], "id": SECRET_SCENE}
    if config.source.adapter is AdapterKind.EARTH_SEARCH_V1:
        visual = {"href": f"https://{config.source.asset_hosts[0]}/synth/{SECRET_SCENE}/TCI.tif", "type": "image/tiff"}
        item = _fixture("item")
        return {**item, "id": SECRET_SCENE, "assets": {**item["assets"], "visual": visual}}
    item_id = f"swissalti3d_2025_{SECRET_TILE}"
    base = f"{config.source.endpoint.rsplit('/api/', 1)[0]}/{config.source.source_collection_id}/{item_id}"
    assets = {}
    for rule in config.source.asset_keys:
        name = f"{item_id}_{rule.gsd}_2056.{'tif' if 'geotiff' in rule.media_type else 'xyz.zip'}"
        assets[name] = {
            "href": f"{base}/{name}",
            "type": rule.media_type,
            "gsd": rule.gsd,
            "file:checksum": "1220" + "00" * 32,
        }
    return {
        "type": "Feature",
        "stac_version": "1.0.0",
        "id": item_id,
        "collection": config.source.source_collection_id,
        "geometry": {"type": "Polygon", "coordinates": [[[7.5, 46.7], [7.51, 46.7], [7.51, 46.71], [7.5, 46.7]]]},
        "properties": {"datetime": "2025-01-01T00:00:00Z", "updated": "2026-01-01T00:00:00Z"},
        "assets": assets,
        "links": [],
    }


BEV_ATOM = 'xmlns="http://www.w3.org/2005/Atom" xmlns:inspire_dls="http://inspire.ec.europa.eu/schemas/inspire_dls/1.0"'


def _bev_service(config: DatasetConfig) -> bytes:
    """The service feed in the shape M5-09 measured (plan §2.4): two tiles at the entry's date; cells and DOIs made up."""
    year = config.temporal_extent.start.year
    entries = ""
    for row in range(2):
        tile = f"CRS3035RES50000mN{2_550_000 + 50_000 * row}E4300000"
        feed = f"https://data.bev.gv.at/geonetwork/srv/atom/describe/dataset?tile={tile}&amp;day={year}0915"
        entries += (
            f"<entry><title>ALS DTM {tile} Höhenraster 1m Stichtag 15.09.{year}</title>"
            f"<inspire_dls:spatial_dataset_identifier_code>https://doi.org/10.48677/{row:08x}-0000-4000-8000-"
            f"{year:012x}</inspire_dls:spatial_dataset_identifier_code>"
            f'<link rel="alternate" type="application/atom+xml" href="{feed}"/></entry>'
        )
    return f"<feed {BEV_ATOM}>{entries}</feed>".encode()


def _meteoswiss_features() -> list[dict[str, Any]]:
    """One source item with a provisional day file of every quantity of the MeteoSwiss entries (M5-58 PR 2)."""
    assets = {}
    for quantity, product in meteoswiss_grid.PRODUCTS.items():
        provisional = "rprelimd" if quantity == "RhiresD" else quantity.lower()
        name = f"ogd-surface-derived-grid.{provisional}_{product.grid}.swiss.lv95_20261116000000_20261116000000.nc"
        assets[name] = {"href": f"https://data.geo.admin.ch/files/{name}", "updated": "2026-11-17T08:00:00Z"}
    return [{"type": "Feature", "id": "day", "properties": {}, "assets": assets}]


def registry_double() -> Handler:
    """Every source of the registry as one handler, by the host the gateway names in the ``Host`` header."""
    # By host and collection: the two Sentinel-1 entries name the same collection at two sources (M5-47).
    collections = {(host_of(config.source.endpoint), config.source.source_collection_id): config for config in REGISTRY}

    def handler(request: httpx.Request) -> httpx.Response:
        host, path, params = request.headers["host"], request.url.path, request.url.params
        if request.method == "GET" and "range" in request.headers:
            return httpx.Response(206, content=HDF5_HEADER if path.endswith(".nc") else TIFF_HEADER)
        if request.method == "HEAD":
            return httpx.Response(200, headers={"etag": '"synthetic"'})
        if host.endswith("amazonaws.com") and params.get("list-type"):
            if params.get("delimiter"):
                prefixes = f"<CommonPrefixes><Prefix>Copernicus_DSM_COG_10_{SECRET_TILE}_DEM/</Prefix></CommonPrefixes>"
                return httpx.Response(200, content=f"<ListBucketResult>{prefixes}</ListBucketResult>".encode())
            version, year = params["prefix"].split("/")[:2]
            key = f"{params['prefix']}ESA_WorldCover_10m_{year}_{version}_{SECRET_TILE}_Map.tif"
            return httpx.Response(
                200, content=f"<ListBucketResult><Contents><Key>{key}</Key></Contents></ListBucketResult>".encode()
            )
        if path.endswith("/atom/describe/service"):
            return httpx.Response(200, content=_bev_service(REGISTRY.get("bev-als-dgm")))
        if path.endswith("/atom/describe/dataset"):
            href = f"https://data.bev.gv.at/download/ALS/DTM/{params['day']}/ALS_DTM_{params['tile']}.tif"
            body = f'<feed {BEV_ATOM}><entry><link rel="alternate" type="image/tiff" href="{href}"/></entry></feed>'
            return httpx.Response(200, content=body.encode())
        if request.method == "POST" and path.endswith("/search"):
            config = collections[(host, json.loads(request.content)["collections"][0])]
            return _json({"type": "FeatureCollection", "features": [_stac_item(config)], "links": []})
        if path.endswith("/items"):
            return _json({"type": "FeatureCollection", "features": _meteoswiss_features(), "links": []})
        if "/collections/" in path:
            return _json({"type": "Collection", "id": path.rsplit("/collections/", 1)[1]})
        raise AssertionError(f"the double has no answer for {request.method} {request.url}")

    return handler


def _gateway(handler: Handler, *, entries: Any = REGISTRY, log: list[httpx.Request] | None = None) -> Gateway:
    async def no_sleep(seconds: float) -> None:
        return None

    def logged(request: httpx.Request) -> httpx.Response:
        if log is not None:
            log.append(request)
        return handler(request)

    return Gateway(
        HEALTH.policy_for(entries),
        transport=httpx.MockTransport(logged),
        resolve=lambda host, port: ("93.184.216.34",),
        sleep=no_sleep,
    )


async def _check(handler: Handler, entries: Any = REGISTRY, **options: Any) -> list[Any]:
    async with _gateway(handler, entries=entries, log=options.pop("log", None)) as gateway:
        return await HEALTH.check_entries(
            entries, gateway=gateway, day=date(2026, 11, 28), share=options.pop("share", None)
        )


def _answering(when: Callable[[httpx.Request], bool], answer: Handler) -> Handler:
    """The registry's double, but ``answer`` where ``when`` holds."""
    base = registry_double()
    return lambda request: answer(request) if when(request) else base(request)


def _failing(status: int, *, when: Callable[[httpx.Request], bool]) -> Handler:
    return _answering(when, lambda request: httpx.Response(status))


# --------------------------------------------------------------------------------
# Every entry, three requests.
# --------------------------------------------------------------------------------


def _steps(config: DatasetConfig) -> list[str]:
    """Three steps; an entry read with a user's key has no range, since the smoke has no key (M5-47)."""
    return ["catalog", "item"] if config.access.account_paths else ["catalog", "item", "range"]


async def test_every_entry_of_the_registry_passes_with_three_requests() -> None:
    log: list[httpx.Request] = []
    rows = await _check(registry_double(), log=log)
    assert [row.dataset_id for row in rows] == sorted(config.dataset_id for config in REGISTRY)
    assert {row.dataset_id: (row.result, row.reason) for row in rows} == {
        config.dataset_id: ("ok", "") for config in REGISTRY
    }
    assert all([step.name for step in row.steps] == _steps(REGISTRY.get(row.dataset_id)) for row in rows)
    assert len(log) == sum(len(_steps(config)) for config in REGISTRY)
    assert all(request.headers["host"] in HEALTH.policy_for(REGISTRY).allowed_hosts for request in log)


async def test_the_gateway_keeps_the_spacing_of_the_harvest() -> None:
    """Courtesy as on the platform (plan §3.3): the smoke uses the health check's policy, a way of the harvest, so every
    host keeps the spacing of the harvest (QS-4 F21 = 3): at least 1 s, 3 s for the FSDI, not the worker's 0.25 s."""
    policy = HEALTH.policy_for(REGISTRY)
    limits = REGISTRY.host_limits
    assert policy.interval_for("data.geo.admin.ch") == harvest_interval(limits["data.geo.admin.ch"]) == 3.0
    assert policy.interval_for("data.bev.gv.at") == harvest_interval(limits["data.bev.gv.at"]) == HARVEST_MIN_INTERVAL_S
    assert all(policy.interval_for(host) >= HARVEST_MIN_INTERVAL_S for host in policy.allowed_hosts)
    assert policy.allowed_hosts == {host for config in REGISTRY for host in HEALTH._hosts(config)}


async def test_the_test_itself_replays_and_writes_its_summary(tmp_path, monkeypatch) -> None:
    """The test function of the smoke, end to end: the table in the job's summary and the JSON report."""
    summary, report = tmp_path / "summary.md", tmp_path / "report.json"
    monkeypatch.setenv(SMOKE.SUMMARY_ENV, str(summary))
    monkeypatch.setenv(SMOKE.REPORT_ENV, str(report))
    monkeypatch.setenv(SMOKE.SHARE_ENV, "all")
    async with _gateway(registry_double()) as gateway:
        await SMOKE.test_every_full_entry_answers_three_requests(gateway=gateway)
    table = summary.read_text(encoding="utf-8")
    assert all(f"| {config.dataset_id} |" in table for config in REGISTRY)
    rows = json.loads(report.read_text(encoding="utf-8"))["rows"]
    assert {row["result"] for row in rows} == {"ok"}
    assert SECRET_TILE not in table + report.read_text(encoding="utf-8")


# --------------------------------------------------------------------------------
# Each step can fail, and says which, without an address.
# --------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("adapter", "when", "status", "expected"),
    [
        (
            AdapterKind.FSDI_STAC_V1,
            lambda r: "/collections/" in r.url.path and r.method == "GET",
            404,
            "catalog: UpstreamError 404",
        ),
        (AdapterKind.COP_DEM_BUCKET, lambda r: r.method == "HEAD", 403, "item: UpstreamError 403"),
        (AdapterKind.BEV_ATOM, lambda r: r.url.path.endswith("/atom/describe/dataset"), 410, "item: UpstreamError 410"),
        (AdapterKind.ESA_WORLDCOVER_BUCKET, lambda r: "range" in r.headers, 200, "range: answered 200, not 206"),
    ],
    ids=["catalog-404", "head-403", "dataset-feed-410", "range-200"],
)
async def test_a_failing_step_is_named(adapter: AdapterKind, when: Any, status: int, expected: str) -> None:
    (row,) = await _check(_failing(status, when=when), [_entry(adapter)])
    assert (row.result, row.reason) == ("failed", expected)


async def test_a_collection_under_another_id_fails_the_catalogue() -> None:
    handler = _answering(
        lambda r: r.url.path.endswith("/collections/sentinel-1-grd"), lambda r: _json({"id": "another"})
    )
    (row,) = await _check(handler, [REGISTRY.get("sentinel-1-grd")])
    assert row.reason == "catalog: the collection answers under another id"


async def test_an_item_without_an_asset_of_the_standard_visualisation_fails() -> None:
    config = REGISTRY.get("sentinel-1-grd")
    item = {**_stac_item(config), "assets": {}}
    handler = _answering(lambda r: r.method == "POST", lambda r: _json({"features": [item], "links": []}))
    (row,) = await _check(handler, [config])
    assert row.reason == "item: the item has no asset of the standard visualisation"


async def test_an_asset_off_the_asset_hosts_is_refused_before_it_is_read() -> None:
    config = REGISTRY.get("sentinel-2-c1-l2a")
    item = _stac_item(config)
    item["assets"]["visual"]["href"] = "https://elsewhere.example/visual.tif"
    log: list[httpx.Request] = []
    handler = _answering(lambda r: r.method == "POST", lambda r: _json({"features": [item], "links": []}))
    (row,) = await _check(handler, [config], log=log)
    assert row.reason == "item: the asset lies on no asset host of the entry"
    assert len(log) == 2


async def test_an_asset_address_the_gateway_refuses_fails_the_row_not_the_run() -> None:
    config = REGISTRY.get("sentinel-2-c1-l2a")
    item = _stac_item(config)
    item["assets"]["visual"]["href"] = "https://[::1]/visual.tif"
    handler = _answering(
        lambda r: r.method == "POST" and b"sentinel-2" in r.content, lambda r: _json({"features": [item], "links": []})
    )
    rows = await _check(handler, [config, REGISTRY.get("swissalti3d")])
    assert [(row.result, row.reason) for row in rows] == [
        ("failed", "item: the asset lies on no asset host of the entry"),
        ("ok", ""),
    ]


async def test_bytes_of_another_format_fail_the_range() -> None:
    handler = _answering(
        lambda r: "range" in r.headers, lambda r: httpx.Response(206, content=b"PK\x03\x04" + b"\x00" * 12)
    )
    (row,) = await _check(handler, [REGISTRY.get("swissalti3d")])
    assert row.reason == "range: the first bytes are no file of the format cog"


async def test_a_service_feed_without_tiles_fails_the_catalogue() -> None:
    empty = httpx.Response(200, content=f"<feed {BEV_ATOM}></feed>".encode())
    handler = _answering(lambda r: r.url.path.endswith("/atom/describe/service"), lambda r: empty)
    (row,) = await _check(handler, [REGISTRY.get("bev-als-dgm")])
    assert row.reason == "catalog: UpstreamShapeError"


async def test_an_item_list_without_the_quantity_fails_the_item() -> None:
    handler = _answering(lambda r: r.url.path.endswith("/items"), lambda r: _json({"features": [], "links": []}))
    (row,) = await _check(handler, [REGISTRY.get("meteoswiss-daily-1km")])
    assert row.reason == "item: UpstreamShapeError"


async def test_an_adapter_without_a_check_and_a_format_without_a_signature_fail() -> None:
    cop = _entry(AdapterKind.COP_DEM_BUCKET)
    (row,) = await _check(registry_double(), [replace(cop, format=DataFormat.ZARR)])
    assert row.reason == "range: no check knows a signature of the format zarr"
    smoke_without = {kind: check for kind, check in HEALTH.ENTRY_CHECKS.items() if kind is not AdapterKind.BEV_ATOM}
    original, HEALTH.ENTRY_CHECKS = HEALTH.ENTRY_CHECKS, smoke_without
    try:
        (row,) = await _check(registry_double(), [REGISTRY.get("bev-als-dgm")])
    finally:
        HEALTH.ENTRY_CHECKS = original
    assert row.reason == "no check knows the adapter bev-atom"


async def test_no_output_names_a_tile_a_scene_or_an_address() -> None:
    """Failures at every step of every adapter: the rows, the summary and the report hold no id and no path."""
    rows = []
    for status, when in ((404, lambda r: "range" in r.headers), (500, lambda r: r.method == "POST")):
        rows += await _check(
            _failing(status, when=when), [REGISTRY.get("sentinel-2-c1-l2a"), _entry(AdapterKind.COP_DEM_BUCKET)]
        )
    text = SMOKE.summary(rows) + json.dumps([row.reason for row in rows])
    assert any(row.result == "failed" for row in rows)
    for secret in (SECRET_TILE, SECRET_SCENE, "https://", "/synth/"):
        assert secret not in text


# --------------------------------------------------------------------------------
# A failing host rests.
# --------------------------------------------------------------------------------


async def test_a_host_that_failed_rests_for_the_rest_of_the_run() -> None:
    """``503`` from the FSDI: the next entry on it is skipped, one on another host is not."""
    log: list[httpx.Request] = []
    entries = [REGISTRY.get("meteoswiss-daily-1km"), REGISTRY.get("swissalti3d"), REGISTRY.get("bev-als-dgm")]
    handler = _failing(503, when=lambda r: r.headers["host"] == "data.geo.admin.ch")
    rows = {row.dataset_id: row for row in await _check(handler, entries, log=log)}
    assert rows["meteoswiss-daily-1km"].reason == "catalog: UpstreamError 503"
    assert (rows["swissalti3d"].result, rows["swissalti3d"].reason) == (
        "skipped",
        "host data.geo.admin.ch rests after an earlier failure",
    )
    assert rows["bev-als-dgm"].result == "ok"
    assert Counter(request.headers["host"] for request in log)["data.geo.admin.ch"] < 3 * 2


async def test_a_refusal_that_is_no_rest_keeps_the_host_open() -> None:
    """A ``404`` is the entry's fault, not the host's: the next entry on the same host still runs."""
    entries = [REGISTRY.get("meteoswiss-daily-1km"), REGISTRY.get("swissalti3d")]
    handler = _failing(404, when=lambda r: r.url.path.endswith("/items"))
    rows = {row.dataset_id: row for row in await _check(handler, entries)}
    assert rows["meteoswiss-daily-1km"].result == "failed"
    assert rows["swissalti3d"].result == "ok"


# --------------------------------------------------------------------------------
# The rotation.
# --------------------------------------------------------------------------------

MANY = [f"entry-{index:03d}" for index in range(HEALTH.ROTATION_FROM)]


def test_below_the_threshold_every_entry_is_due_every_day() -> None:
    few = MANY[: HEALTH.ROTATION_FROM - 1]
    assert HEALTH.todays_share(few, day=date(2026, 11, 28), share=None) == set(few)


def test_from_the_threshold_on_every_entry_is_due_once_a_week() -> None:
    week = [date(2026, 11, 28) + timedelta(days=offset) for offset in range(HEALTH.DAYS)]
    shares = [HEALTH.todays_share(MANY, day=day, share="rotation") for day in week]
    assert Counter(entry for share in shares for entry in share) == Counter(MANY)
    assert all(0 < len(share) < len(MANY) / 3 for share in shares)


def test_a_new_entry_moves_no_other_one() -> None:
    day = date(2026, 11, 28)
    before = HEALTH.todays_share(MANY, day=day, share=None)
    after = HEALTH.todays_share([*MANY, "entry-new"], day=day, share=None)
    assert after - {"entry-new"} == before


def test_all_is_every_entry_and_another_share_is_an_error() -> None:
    assert HEALTH.todays_share(MANY, day=date(2026, 11, 28), share="all") == set(MANY)
    with pytest.raises(ValueError, match="rotation, all"):
        HEALTH.todays_share(MANY, day=date(2026, 11, 28), share="everything")


async def test_an_entry_not_due_is_skipped_without_a_request(monkeypatch) -> None:
    monkeypatch.setattr(HEALTH, "ROTATION_FROM", 1)
    config = REGISTRY.get("bev-als-dgm")
    day = next(
        date(2026, 11, 28) + timedelta(days=offset)
        for offset in range(7)
        if (date(2026, 11, 28) + timedelta(days=offset)).toordinal() % 7 != HEALTH.group_of(config.dataset_id)
    )
    log: list[httpx.Request] = []
    async with _gateway(registry_double(), entries=[config], log=log) as gateway:
        (row,) = await HEALTH.check_entries([config], gateway=gateway, day=day, share=None)
    assert (row.result, row.reason, log) == ("skipped", "not today's share", [])


# --------------------------------------------------------------------------------
# The workflow: one job over the directory, scheduled and by hand, nothing more.
# --------------------------------------------------------------------------------


def _workflow() -> dict[Any, Any]:
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))


def test_the_workflow_runs_the_whole_directory_in_one_job() -> None:
    (job,) = _workflow()["jobs"].values()
    runs = [step["run"] for step in job["steps"] if "pytest" in step.get("run", "")]
    assert runs == ["pytest backend/tests_live"]


def test_the_workflow_is_scheduled_and_manual_and_never_a_pull_request() -> None:
    # PyYAML reads the key `on` as True.
    triggers = _workflow()[True]
    assert set(triggers) == {"schedule", "workflow_dispatch"}
    assert triggers["workflow_dispatch"]["inputs"]["share"]["options"] == list(HEALTH.SHARES)


def test_the_workflow_reads_nothing_secret_and_writes_nothing() -> None:
    text = WORKFLOW.read_text(encoding="utf-8")
    assert _workflow()["permissions"] == {"contents": "read"}
    assert "secrets." not in text
    assert "pull_request" not in text


def test_the_workflow_hands_the_smoke_its_share_and_report() -> None:
    (job,) = _workflow()["jobs"].values()
    (step,) = [step for step in job["steps"] if "pytest" in step.get("run", "")]
    assert set(step["env"]) == {SMOKE.SHARE_ENV, SMOKE.REPORT_ENV}
