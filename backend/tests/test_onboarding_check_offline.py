"""The onboarding check of V5 without network (``backend/tests_onboarding``, ``.github/workflows/onboarding-check.yml``).

The five steps run against the synthetic chain of V3 for every entry with a fixture description: the real tiler over
the synthetic raster, the real intake and core for the job. Only the health check and the sample are replaced, both
checked on their own (``test_registry_smoke_offline.py``, ``test_materialize_command.py``). Then the selection, the
cache, the breaker per host, what the output never names, and the shape of the workflow.
"""

from __future__ import annotations

import asyncio
import json
import logging
import subprocess
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import numpy
import pytest
import yaml
from morecantile import Tile
from rasterio.io import MemoryFile
from rio_tiler.constants import WEB_MERCATOR_TMS

from earthx.api.intake import accept_order
from earthx.api.item_source import OrderRefused
from earthx.catalog.registry import DatasetConfig, DatasetRegistry
from earthx.discovery.health import Row as HealthRow
from earthx.gateway import UpstreamError, host_of
from earthx.processing.operators import REGISTRY as OPERATORS
from tests.catalog import synthetic_chain
from tests.catalog.entries import REGISTRY
from tests.catalog.test_entry_checks import tiler_client
from tests.catalog.test_onboarding_processing import build as build_scenario
from tests_onboarding import onboarding_check as check
from tests_onboarding.job_child import job_outcome

REPO = Path(__file__).resolve().parents[2]
WORKFLOW = REPO / ".github" / "workflows" / "onboarding-check.yml"
DESCRIBED = [config for config in REGISTRY if config.dataset_id in synthetic_chain.DESCRIPTIONS]


def _ok(config: DatasetConfig) -> HealthRow:
    return HealthRow(config.dataset_id)


@dataclass
class Rig:
    seams: check.Seams
    item: dict[str, Any]
    calls: list[str]


@pytest.fixture(params=DESCRIBED, ids=[config.dataset_id for config in DESCRIBED])
def rig(request: pytest.FixtureRequest, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Rig]:
    """The seams of one entry over the synthetic chain; the job runs in this process."""
    (tmp_path / "stores").mkdir()
    scenario = build_scenario(request.param, tmp_path / "stores", monkeypatch)
    calls: list[str] = []

    async def reach(config: DatasetConfig) -> HealthRow:
        calls.append("reach")
        return _ok(config)

    async def items(config: DatasetConfig) -> Sequence[dict[str, Any]]:
        calls.append("items")
        return [scenario.item]

    async def job(config: DatasetConfig, item: dict[str, Any], order: str) -> dict[str, Any]:
        calls.append("job")

        async def item_source(dataset_id: str, item_id: str) -> dict[str, Any]:
            return item

        accepted = await accept_order(
            order, registry=scenario.registry, operators=OPERATORS, item_source=item_source, gateway=scenario.gateway
        )
        workdir = tmp_path / "job"
        workdir.mkdir()
        return job_outcome(accepted.recipe.model_dump_json(), workdir)

    with tiler_client(scenario.registry, scenario.item) as tiler:
        yield Rig(check.Seams(reach=reach, items=items, tiler=tiler, job=job), scenario.item, calls)


def _run(ids: list[str], seams: check.Seams, *, cache: dict | None = None, registry=REGISTRY) -> list[check.Row]:
    hashes = {dataset_id: f"hash-{dataset_id}" for dataset_id in ids}
    return asyncio.run(check.check_all(ids, registry=registry, hashes=hashes, cache=cache or {}, seams=seams))


def _output(rows: list[check.Row], tmp_path: Path) -> str:
    report = tmp_path / "report.json"
    check.write_report(report, rows, started=datetime.now(UTC))
    return check.summary(rows) + report.read_text()


# --- the five steps against the synthetic chain ----------------------------------------------------------------------


def test_every_described_entry_passes_the_five_steps(rig: Rig, tmp_path: Path) -> None:
    dataset_id = rig.item["collection"]
    (row,) = _run([dataset_id], rig.seams)
    assert row.result == "ok", row.reason
    assert [(step.name, step.result) for step in row.steps] == [(name, "ok") for name in check.STEPS]
    assert rig.calls == ["reach", "items", "job"]
    output = _output([row], tmp_path)
    assert "://" not in output and rig.item["id"] not in output


def _transparent_png() -> bytes:
    with MemoryFile() as memory:
        with memory.open(driver="PNG", width=256, height=256, count=4, dtype="uint8") as png:
            png.write(numpy.zeros((4, 256, 256), dtype="uint8"))
        return memory.read()


@dataclass
class FakeTiler:
    tile: tuple[int, bytes] = (200, b"")
    statistics: tuple[int, Any] = (200, {"b1": {"count": 10}})
    asked: list[str] | None = None

    def get(self, url: str, *, params: Any = None) -> httpx.Response:
        (self.asked if self.asked is not None else []).append(url)
        status, body = self.statistics if url.endswith("/statistics") else self.tile
        return (
            httpx.Response(status, json=body) if not isinstance(body, bytes) else httpx.Response(status, content=body)
        )


ENTRY = DESCRIBED[0]
ITEM = {"id": "synthetic-item-0001", "collection": ENTRY.dataset_id, "bbox": [7.0, 46.0, 7.1, 46.1], "assets": {}}


def _seams(*, reach=None, items=None, tiler=None, job=None) -> check.Seams:
    asset = ENTRY.default_render.assets[0] if ENTRY.default_render else "data"
    item = {**ITEM, "assets": {asset: {"href": "https://example.invalid/a.tif"}}}

    async def default_reach(config: DatasetConfig) -> HealthRow:
        return _ok(config)

    async def default_items(config: DatasetConfig) -> list[dict[str, Any]]:
        return [item]

    async def default_job(config: DatasetConfig, item: dict[str, Any], order: str) -> dict[str, Any]:
        return {
            "valid_pixels": 4,
            "is_cog": True,
            "kilobytes": 1,
            "properties": {"bands": [{"statistics": {"count": 4, "minimum": 1.0, "maximum": 2.0}}]},
        }

    return check.Seams(
        reach=reach or default_reach,
        items=items or default_items,
        tiler=tiler or FakeTiler(tile=(200, _transparent_png())),
        job=job or default_job,
    )


def test_a_tile_of_nodata_only_ends_the_entry_at_the_tile() -> None:
    (row,) = _run([ENTRY.dataset_id], _seams())
    assert (row.result, row.reason) == ("failed", "tile: the tile holds nodata only")
    assert [step.result for step in row.steps] == ["ok", "ok", "failed", "not reached", "not reached"]


def test_a_job_without_valid_pixels_or_statistics_is_red(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(check, "visible_pixels", lambda png: 10)

    async def empty(config, item, order) -> dict[str, Any]:
        return {"valid_pixels": 0, "is_cog": True, "kilobytes": 1, "properties": {}}

    (row,) = _run([ENTRY.dataset_id], _seams(job=empty))
    assert row.reason == "job: the result holds no valid pixel"

    async def no_statistics(config, item, order) -> dict[str, Any]:
        return {"valid_pixels": 3, "is_cog": True, "kilobytes": 1, "properties": {"bands": []}}

    (row,) = _run([ENTRY.dataset_id], _seams(job=no_statistics))
    assert row.reason == "statistics: the result carries no statistics of its bands"


def test_a_statistics_answer_without_valid_pixels_is_red(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(check, "visible_pixels", lambda png: 10)
    tiler = FakeTiler(statistics=(200, {"b1": {"count": 0}}))
    (row,) = _run([ENTRY.dataset_id], _seams(tiler=tiler))
    assert row.reason == "statistics: no valid pixel"


def test_an_unexpected_fault_in_a_step_ends_only_its_entry() -> None:
    async def broken(config: DatasetConfig) -> list[dict[str, Any]]:
        raise RuntimeError("https://example.invalid/secret-path?token=x")

    rows = _run([ENTRY.dataset_id, DESCRIBED[1].dataset_id], _seams(items=broken))
    assert [row.result for row in rows] == ["failed", "failed"]
    assert rows[0].reason == "items: RuntimeError"


# --- the breaker per host --------------------------------------------------------------------------------------------


def _same_host_pair() -> tuple[DatasetConfig, DatasetConfig]:
    second = replace(ENTRY, dataset_id=f"{ENTRY.dataset_id}-second")
    return ENTRY, second


def _registry(*configs: DatasetConfig) -> DatasetRegistry:
    """The registry with ``configs`` added to it (an entry may lean on another one, e.g. for its overview)."""
    known = {config.dataset_id for config in REGISTRY}
    return DatasetRegistry(
        (*REGISTRY, *(config for config in configs if config.dataset_id not in known)), providers=REGISTRY.providers
    )


def test_a_host_that_answered_503_rests_and_a_404_does_not() -> None:
    first, second = _same_host_pair()
    asked: list[str] = []

    async def unavailable(config: DatasetConfig) -> list[dict[str, Any]]:
        asked.append(config.dataset_id)
        raise UpstreamError(503, "busy")

    rows = _run([first.dataset_id, second.dataset_id], _seams(items=unavailable), registry=_registry(first, second))
    assert [row.result for row in rows] == ["failed", "skipped"]
    assert rows[1].reason.startswith("host ") and asked == [first.dataset_id]

    async def gone(config: DatasetConfig) -> list[dict[str, Any]]:
        raise UpstreamError(404, "gone")

    rows = _run([first.dataset_id, second.dataset_id], _seams(items=gone), registry=_registry(first, second))
    assert [row.result for row in rows] == ["failed", "failed"]


def test_a_host_the_health_check_rested_is_skipped_for_the_next_entry() -> None:
    first, second = _same_host_pair()

    async def resting(config: DatasetConfig) -> HealthRow:
        host = host_of(config.source.endpoint)
        return HealthRow(config.dataset_id, "failed", "catalog: UpstreamError 429", resting_host=host)

    rows = _run([first.dataset_id, second.dataset_id], _seams(reach=resting), registry=_registry(first, second))
    assert [row.result for row in rows] == ["failed", "skipped"]


# --- which entries, and the cache ------------------------------------------------------------------------------------


def test_more_entries_than_the_limit_stop_before_any_request() -> None:
    asked: list[str] = []

    async def reach(config: DatasetConfig) -> HealthRow:
        asked.append(config.dataset_id)
        return _ok(config)

    with pytest.raises(check.TooManyEntries, match="too many entries"):
        _run([f"entry-{n}" for n in range(check.MAX_ENTRIES + 1)], _seams(reach=reach))
    assert asked == []


def test_an_id_the_registry_does_not_hold_is_red_without_a_request() -> None:
    (row,) = _run(["not-in-the-registry"], _seams())
    assert (row.result, row.reason, row.steps) == ("failed", "not a full entry of the registry", [])


def test_a_passed_row_of_the_same_file_is_taken_over_and_a_red_or_changed_one_runs_again(tmp_path: Path) -> None:
    cache_file = tmp_path / "cache.json"
    passed = check.Row(ENTRY.dataset_id, f"hash-{ENTRY.dataset_id}", "ok", "", [check.Step("reachable", "ok", 5)])
    check.write_cache(cache_file, [passed])
    asked: list[str] = []

    async def reach(config: DatasetConfig) -> HealthRow:
        asked.append(config.dataset_id)
        return HealthRow(config.dataset_id, "failed", "catalog: UpstreamError 404")

    (row,) = _run([ENTRY.dataset_id], _seams(reach=reach), cache=check.read_cache(cache_file))
    assert row.result == "cached" and asked == []

    changed = {ENTRY.dataset_id: {**check.read_cache(cache_file)[ENTRY.dataset_id], "sha256": "another"}}
    (row,) = _run([ENTRY.dataset_id], _seams(reach=reach), cache=changed)
    assert row.result == "failed"
    check.write_cache(cache_file, [row])
    assert check.read_cache(cache_file) == {}


def test_a_cache_file_that_is_no_json_is_an_empty_cache(tmp_path: Path) -> None:
    broken = tmp_path / "cache.json"
    broken.write_text("{not json")
    assert check.read_cache(broken) == {} and check.read_cache(tmp_path / "missing.json") == {}
    odd = {"x": {"sha256": "h", "result": "ok", "steps": [{"name": "reachable", "colour": "red"}]}}
    assert check.from_cache(odd, "x", "h") is None


def test_a_refused_sample_rolls_the_transaction_back(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []

    class Conn:
        def rollback(self) -> None:
            calls.append("rollback")

        def commit(self) -> None:
            calls.append("commit")

    async def refused(*args: Any, **kwargs: Any) -> tuple[dict[str, Any], ...]:
        raise RuntimeError("pgstac refused an item")

    monkeypatch.setattr(check, "sample_items", refused)
    materialized = next(config for config in DESCRIBED if config.source.item_holding.value == "materialized")
    seams = check.real_seams(Conn(), registry=REGISTRY, source_gateway=None, tiler=FakeTiler())  # type: ignore[arg-type]
    with pytest.raises(RuntimeError):
        asyncio.run(seams.items(materialized))
    assert calls == ["rollback"]


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True).stdout.strip()


def test_only_added_and_changed_entry_files_are_chosen(tmp_path: Path) -> None:
    folder = tmp_path / check.DATASETS
    folder.mkdir(parents=True)
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "config", "user.email", "check@example.invalid")
    _git(tmp_path, "config", "user.name", "check")
    for name in ("kept", "changed", "deleted"):
        (folder / f"{name}.yaml").write_text(f"dataset_id: {name}\n")
    (tmp_path / "backend" / "catalog" / "hosts.yaml").write_text("hosts: []\n")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-qm", "base")
    base = _git(tmp_path, "rev-parse", "HEAD")
    (folder / "changed.yaml").write_text("dataset_id: changed\n# a note\n")
    (folder / "deleted.yaml").unlink()
    (folder / "added.yaml").write_text("dataset_id: added\n")
    (folder / "README.md").write_text("not an entry\n")
    (tmp_path / "backend" / "catalog" / "hosts.yaml").write_text("hosts: [x]\n")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-qm", "head")
    assert check.changed_entries(base, repo=tmp_path) == ["added", "changed"]
    _git(tmp_path, "mv", f"{check.DATASETS}/kept.yaml", f"{check.DATASETS}/renamed.yaml")
    _git(tmp_path, "commit", "-qm", "rename")
    assert "renamed" in check.changed_entries(base, repo=tmp_path)
    assert check.file_hash(tmp_path, "added") != check.file_hash(tmp_path, "changed")


# --- the pieces of a step --------------------------------------------------------------------------------------------


def test_the_tile_lies_inside_the_item_and_the_area_of_the_job_too() -> None:
    bbox = [7.0, 46.0, 7.05, 46.03]
    zoom, x, y = check.tile_for(bbox, 2)
    assert check.FIRST_ZOOM <= zoom <= check.LAST_ZOOM
    bounds = WEB_MERCATOR_TMS.bounds(Tile(x, y, zoom))
    assert bbox[0] <= bounds.left and bounds.right <= bbox[2] and bbox[1] <= bounds.bottom and bounds.top <= bbox[3]
    (ring,) = check.job_area(bbox)["coordinates"]
    xs, ys = [point[0] for point in ring], [point[1] for point in ring]
    assert bbox[0] <= min(xs) < max(xs) <= bbox[2] and bbox[1] <= min(ys) < max(ys) <= bbox[3]
    width_m = (max(xs) - min(xs)) * 111_320 * numpy.cos(numpy.radians(46.015))
    assert 900 < width_m < 1100


def test_a_job_that_outlasts_its_limit_is_stopped() -> None:
    assert check.run_with_limit("{}", 0) == {"error": "longer than 0 s"}


def test_a_recipe_the_core_refuses_comes_back_as_its_kind() -> None:
    answer = check.run_with_limit('{"recipe_version": 1}', 120)
    assert set(answer) == {"error"} and "://" not in answer["error"]


def test_the_gateway_lines_are_counted_and_kept_out_of_the_log(caplog: pytest.LogCaptureFixture) -> None:
    with check.counted_requests() as counter:
        logging.getLogger("earthx.gateway").info("gateway request", extra={"gateway_host": "example.invalid"})
    assert counter.hosts == {"example.invalid": 1}
    assert not [record for record in caplog.records if record.name == "earthx.gateway"]


def test_no_record_reaches_a_handler_while_the_check_runs(capsys: pytest.CaptureFixture[str]) -> None:
    seen: list[str] = []

    class Keep(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            seen.append(record.getMessage())

    root = logging.getLogger()
    keep = Keep()
    root.addHandler(keep)
    try:
        with check.silenced_logs():
            logging.getLogger("earthx.request").warning("request handled /collections/x/items/secret-item")
            logging.getLogger("rasterio._env").error("HTTP response code on https://example.invalid/a.tif")
        logging.getLogger("earthx.request").warning("after the check")
    finally:
        root.removeHandler(keep)
    assert seen == ["after the check"]
    assert "secret-item" not in capsys.readouterr().err


def test_the_summary_says_when_there_is_nothing_to_check() -> None:
    assert "No new or changed entry" in check.summary([])


# --- the workflow ----------------------------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def workflow() -> dict[str, Any]:
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))


def test_the_workflow_runs_on_pull_requests_with_entry_files_and_by_hand(workflow: dict[str, Any]) -> None:
    triggers = workflow[True]  # YAML 1.1 reads the key `on` as true
    assert set(triggers) == {"pull_request", "workflow_dispatch"}
    assert triggers["pull_request"]["paths"] == ["backend/catalog/datasets/**"]
    assert triggers["workflow_dispatch"]["inputs"]["pr"]["required"] is True


def test_the_workflow_reads_only_and_never_runs_code_of_a_fork(workflow: dict[str, Any]) -> None:
    text = WORKFLOW.read_text(encoding="utf-8")
    assert workflow["permissions"] == {"contents": "read", "pull-requests": "read"}
    assert "pull_request_target" not in workflow[True] and "secrets." not in text
    (job,) = workflow["jobs"].values()
    assert "github.event.pull_request.head.repo.full_name == github.repository" in job["if"]
    assert "fork" in text  # the manual run refuses a head in a fork


def test_one_run_per_pull_request_and_the_older_one_gives_way(workflow: dict[str, Any]) -> None:
    assert "pull_request.number" in workflow["concurrency"]["group"] and "inputs.pr" in workflow["concurrency"]["group"]
    assert workflow["concurrency"]["cancel-in-progress"] is True


def test_the_workflow_runs_the_directory_of_the_check_and_nothing_else(workflow: dict[str, Any]) -> None:
    (job,) = workflow["jobs"].values()
    runs = [step.get("run", "") for step in job["steps"]]
    (check_run,) = [run for run in runs if "pytest backend/tests_onboarding" in run]
    assert "-p no:logging" in check_run and "--show-capture=no" in check_run
    assert any("pypgstac migrate" in run for run in runs)
    assert any("python -m earthx.catalog.load" in run for run in runs)
    assert not any("tests_live" in run for run in runs)
    assert job["timeout-minutes"] <= 60


# --- an entry read with a user's key: the lock, never a key (adr/0031 Nachtrag 22.12.2026, M5-47 §9a) -----------------

KEYED = REGISTRY.get("sentinel-1-grd-cdse")
KEY_PROVIDER = REGISTRY.key_provider(KEYED)
CDSE_PAGE = REPO / "backend" / "tests" / "fixtures" / "cdse" / "search_page.json"


def _keyed_item() -> dict[str, Any]:
    """The first item of the synthetic CDSE search page, as the search hands it over for the entry: its assets on the
    provider's key host, as the dialect `cdse-stac-v1` writes them."""
    (item, *_) = json.loads(CDSE_PAGE.read_text("utf-8"))["features"]
    (key_host,) = sorted(KEY_PROVIDER.key_hosts)
    assets = {
        name: {**asset, "href": asset["href"].replace("s3://eodata/", f"https://{key_host}/eodata/")}
        for name, asset in item["assets"].items()
    }
    return {**item, "assets": assets, "collection": KEYED.dataset_id}


def _keyed_seams(tiler: Any, *, job: Any = None) -> tuple[check.Seams, list[str]]:
    item = _keyed_item()
    calls: list[str] = []

    async def reach(config: DatasetConfig) -> HealthRow:
        return _ok(config)

    async def items(config: DatasetConfig) -> list[dict[str, Any]]:
        return [item]

    async def intake(config: DatasetConfig, item: dict[str, Any], order: str) -> dict[str, Any]:
        """The real intake, as the check's own job seam calls it; a core run after it would be a failure."""
        calls.append("intake")

        async def item_source(dataset_id: str, item_id: str) -> dict[str, Any]:
            return item

        await check.accept_without_key(order, registry=REGISTRY, item_source=item_source, gateway=None)
        calls.append("core")
        return {"valid_pixels": 4, "is_cog": True, "kilobytes": 1, "properties": {}}

    return check.Seams(reach=reach, items=items, tiler=tiler, job=job or intake), calls


def test_an_entry_with_a_key_passes_when_every_read_without_a_key_meets_the_lock() -> None:
    """The real tiler and the real intake: tile and statistics ``403`` with the lock, the job ``409``, no core run."""
    with tiler_client(REGISTRY, _keyed_item()) as tiler:
        seams, calls = _keyed_seams(tiler)
        (row,) = _run([KEYED.dataset_id], seams)
    assert row.result == "ok", row.reason
    assert [(step.name, step.result) for step in row.steps] == [(name, "ok") for name in check.STEPS]
    notes = {step.name: step.note for step in row.steps}
    assert notes["tile"] == notes["statistics"] == f"locked without a key (403, {KEY_PROVIDER.provider_id})"
    assert notes["job"] == "refused without a key (409)"
    assert calls == ["intake"]


def test_a_tile_without_a_key_of_an_entry_with_a_key_is_a_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    """A tile with data where a key is needed: the lock would not hold."""
    monkeypatch.setattr(check, "visible_pixels", lambda png: 10)
    seams, _ = _keyed_seams(FakeTiler(tile=(200, _transparent_png())))
    (row,) = _run([KEYED.dataset_id], seams)
    assert (row.result, row.reason) == ("failed", "tile: answered 200 without a key: the lock does not hold")
    assert [step.result for step in row.steps] == ["ok", "ok", "failed", "not reached", "not reached"]


@dataclass
class LockingTiler:
    """Answers every read ``status`` with ``headers``."""

    status: int
    headers: dict[str, str]

    def get(self, url: str, *, params: Any = None) -> httpx.Response:
        return httpx.Response(self.status, headers=self.headers, json={"detail": "locked"})


LOCK = {"X-EarthX-Locked": "cdse", "Cache-Control": "private, no-store"}


@pytest.mark.parametrize(
    ("tiler", "reason"),
    [
        (LockingTiler(404, LOCK), "tile: answered 404, expected the lock 403"),
        (LockingTiler(502, LOCK), "tile: answered 502, expected the lock 403"),
        (LockingTiler(403, {"Cache-Control": "private, no-store"}), "tile: answered 403 without the lock of cdse"),
        (LockingTiler(403, {**LOCK, "X-EarthX-Locked": "other"}), "tile: answered 403 without the lock of cdse"),
        (LockingTiler(403, {"X-EarthX-Locked": "cdse"}), "tile: the lock of cdse may be cached"),
    ],
)
def test_any_other_answer_to_a_tile_without_a_key_is_a_failure(tiler: LockingTiler, reason: str) -> None:
    seams, _ = _keyed_seams(tiler)
    (row,) = _run([KEYED.dataset_id], seams)
    assert (row.result, row.reason) == ("failed", reason)


def test_a_job_without_a_key_that_runs_or_is_refused_otherwise_is_a_failure() -> None:
    async def ran(config, item, order) -> dict[str, Any]:
        return {"valid_pixels": 4, "is_cog": True, "kilobytes": 1, "properties": {}}

    seams, _ = _keyed_seams(LockingTiler(403, LOCK), job=ran)
    (row,) = _run([KEYED.dataset_id], seams)
    assert row.reason == "job: a job ran without a key: the lock does not hold"

    async def licence(config, item, order) -> dict[str, Any]:
        raise OrderRefused(403, "licence", "license")

    seams, _ = _keyed_seams(LockingTiler(403, LOCK), job=licence)
    (row,) = _run([KEYED.dataset_id], seams)
    assert row.reason == "job: refused with 403, expected 409"


def test_a_request_without_a_key_that_reaches_a_key_host_is_a_failure() -> None:
    (key_host,) = sorted(KEY_PROVIDER.key_hosts)

    async def reach(config: DatasetConfig) -> HealthRow:
        logging.getLogger("earthx.gateway").info("gateway request", extra={"gateway_host": key_host})
        return _ok(config)

    seams, _ = _keyed_seams(LockingTiler(403, LOCK))
    seams.reach = reach
    (row,) = _run([KEYED.dataset_id], seams)
    assert (row.result, row.reason) == ("failed", "a request without a key reached a key host")
