"""Onboarding checklist point 9, version v2, per registry entry: one operator run against fixtures.

Fassung v2 (M4 Q14, adr/0014 §11) replaces the chain of v1, which stays as its own test in
``test_onboarding_endtoend.py`` because it checks the clip. The chain here has six links:

1. the search through the entry's own adapter,
2. ``access.resolve_asset``,
3. an order, accepted by ``api`` as a validated, hashed recipe,
4. the run of the core (T2),
5. a readable result COG with transformed metadata, ``recipe.json`` and ``citation.bib``,
6. for band math: the tile (T1) equals the job on the native level.

Which operator proves the point for which entry is a decision of the project, not a property of the
dataset (adr/0014 §11): for an entry with a profile the ``check_step`` of its profile (adr/0031 §6.3, V3), with
parameters derived from the entry; for the others :data:`OPERATOR_FOR`. An entry with neither fails
:func:`test_every_registry_entry_has_an_operator`. What is synthetic is spelled out in
`synthetic_chain.py`; here the stores additionally carry ``scale``/``offset`` or CF attributes like
the real sources, otherwise the scaling rule of §5.4 would go unchecked.
"""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import Iterable
from contextlib import asynccontextmanager
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx
import numpy
import pytest
import rasterio
from fastapi.testclient import TestClient
from morecantile import Tile
from rasterio.io import MemoryFile
from rasterio.warp import transform as warp_transform
from rasterio.warp import transform_bounds
from rio_cogeo.cogeo import cog_validate
from rio_tiler.constants import WEB_MERCATOR_TMS, WGS84_CRS
from rio_tiler.io import Reader

from earthx.access.download import attribution_years
from earthx.access.resolve import ResolvedAsset, resolve_asset
from earthx.adapters import ADAPTER_SPECS, SearchParams, materialize_items, search_items
from earthx.api.citation import citation_bib
from earthx.api.intake import AcceptedOrder, accept_order, job_recipe_json
from earthx.api.tiler import build_app
from earthx.catalog.profiles import read_profiles
from earthx.catalog.registry import (
    ChangeDetection,
    DataFormat,
    DatasetConfig,
    DatasetRegistry,
    Georeferencing,
    ItemHolding,
)
from earthx.discovery.materialize import MATERIALIZE_SPECS
from earthx.discovery.meteoswiss_grid import PRODUCTS
from earthx.gateway import Gateway
from earthx.processing import RunResult, run
from earthx.processing.operators import REGISTRY as OPERATORS
from earthx.processing.operators import applicable
from earthx.processing.recipe import recipe_hash
from tests.catalog import synthetic_chain
from tests.catalog.entries import REGISTRY, registry_of
from tests.catalog.synthetic_chain import UnsupportedFormat
from tests.catalog.synthetic_zarr import SYNTHETIC_ZARR, TEST_ENTRIES
from tests.catalog.test_onboarding_checklist import CHECKED_ELSEWHERE, CHECKLIST
from tests.earthx.discovery import mini_archive
from tests.earthx.processing import sources
from tests.earthx.readers import mini_netcdf, mini_zarr, mini_zarr_cf

#: The entries without a profile, which no onboarding by profile adds (Q14): band math for the Sentinel-2 entry and the
#: Zarr test entry; a stretch of the TPS raster for Sentinel-1 GRD (DS-04 plan §4.7, Checkliste Punkt 9); reprojection
#: out of LV95 for MeteoSwiss (M5-11 PR 2). An entry with a profile takes the check step of its profile.
OPERATOR_FOR = {
    "sentinel-2-c1-l2a": ("band_math", 1),
    # Never reprojected (DS-04d F6): stretched in its own grid.
    "sentinel-1-grd": ("normalize", 1),
    "synthetic-zarr": ("band_math", 1),
    # One day of a quantity read through its chunk references.
    "meteoswiss-daily-1km": ("reproject", 2),
    "meteoswiss-daily-precip-1km": ("reproject", 2),
}
PROFILES = read_profiles()

ENTRIES = list(TEST_ENTRIES)

SIDE = 300  # pixels of a synthetic Sentinel-2 band
ZOOM = 14  # a level that reads the native resolution of both stores
ZARR_ASSET = "SR_10m:b04,b08"
REPROJECT = {"crs": "EPSG:32632", "resolution": 100.0, "resampling": "bilinear"}
#: Stretch digital numbers onto 0..1, the panel's form of version 1.
NORMALIZE = {"in_min": 0.0, "in_max": 1000.0, "out_min": 0.0, "out_max": 1.0, "clip": True}
BAND = {"data_type": "uint16", "nodata": 0, "raster:scale": sources.SCALE, "raster:offset": sources.OFFSET}


def operator_of(config: DatasetConfig) -> tuple[str, int] | None:
    """The operator and its version that prove point 9 for ``config``: its profile's check step, else its row."""
    if config.profile is not None and config.profile in PROFILES:
        step = PROFILES[config.profile].check_step
        return step.op, step.op_version
    return OPERATOR_FOR.get(config.dataset_id)


def missing_assignments(entries: Iterable[DatasetConfig]) -> list[str]:
    return sorted(config.dataset_id for config in entries if operator_of(config) is None)


def check_params(config: DatasetConfig, op: str) -> dict[str, Any]:
    """The parameters of the check step ``op``, from the entry (plan V3 §4.1): two classes of its own legend for the
    mask, its standard stretch for a normalisation, a fixed target grid for a reprojection."""
    if op == "reproject":
        return REPROJECT
    if op == "mask":
        assert config.mask is not None, f"{config.dataset_id}: a mask needs the classes of the entry"
        return {"source": config.mask.asset, "classes": [entry.value for entry in config.mask.classes[:2]]}
    if op == "normalize":
        assert config.default_render is not None and config.default_render.rescale, config.dataset_id
        low, high = config.default_render.rescale[0]
        return {"in_min": low, "in_max": high, "out_min": 0.0, "out_max": 1.0, "clip": True}
    raise AssertionError(f"no parameters derived for the check step {op!r}")


BAND_MATH_ENTRIES = [config for config in ENTRIES if (operator_of(config) or ("",))[0] == "band_math"]


@dataclass(frozen=True)
class Scenario:
    """One entry wired to synthetic stores, and the order that runs one operator on them."""

    config: DatasetConfig
    registry: DatasetRegistry
    item: dict[str, Any]
    assets: list[str]
    aoi: dict[str, Any]
    step: dict[str, Any]
    #: Where the scaling comes from (adr/0014 §5.4): ``item``, ``store-cf`` or ``none``.
    scaling: str
    gateway: Gateway
    #: Names of the bands the result carries.
    result_bands: list[str]
    #: The tile for link 6 (band math only).
    tile: tuple[int, int, int] | None
    #: Recipe version 2 names the bands of the result (adr/0020 §4); ``None`` is an order of version 1.
    output_bands: list[str] | None = None

    @property
    def order(self) -> str:
        output: dict[str, Any] = {"kind": "raster", "format": "cog", "dtype": "float32"}
        if self.output_bands is not None:
            output["bands"] = self.output_bands
        return json.dumps(
            {
                "recipe_version": 1 if self.output_bands is None else 2,
                "inputs": [
                    # In version 2 the assets follow from output.bands and the steps (recipe.py).
                    {"name": "input", "dataset": self.config.dataset_id, "groups": [[self.item["id"]]]}
                    | ({"assets": self.assets} if self.output_bands is None else {})
                ],
                "aoi": self.aoi,
                "steps": [self.step],
                "output": output,
            }
        )


def _ndvi(red: str, nir: str) -> dict[str, Any]:
    params = {"expression": f"({nir} - {red}) / ({nir} + {red})"}
    return {"op": "band_math", "op_version": 1, "params": params}


def _whole(bounds: tuple[float, ...]) -> dict[str, Any]:
    """The AOI that is the whole store, so the job covers every pixel a tile may ask for."""
    return sources.aoi_around(*bounds)


def _central_tile(bounds: tuple[float, ...], crs: str) -> tuple[int, int, int]:
    west, south, east, north = transform_bounds(crs, WGS84_CRS, *bounds)
    tile = WEB_MERCATOR_TMS.tile((west + east) / 2, (south + north) / 2, ZOOM)
    return tile.z, tile.x, tile.y


def build(config: DatasetConfig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Scenario:
    """A scenario for one entry, or :class:`UnsupportedFormat` — never a quiet pass."""
    if config.dataset_id in synthetic_chain.DESCRIPTIONS:
        return _described(config, tmp_path, monkeypatch)
    if config.georeferencing is Georeferencing.GCP_TPS:
        return _gcp(config, tmp_path, monkeypatch)
    if config.format is DataFormat.COG:
        return _cog_pair(config, tmp_path, monkeypatch)
    if config.format is DataFormat.ZARR:
        return _zarr_pair(config, tmp_path, monkeypatch)
    if config.format is DataFormat.NETCDF_REFS:
        return _netcdf_day(config, tmp_path, monkeypatch)
    raise UnsupportedFormat(f"no synthetic store for format {config.format.value!r}")


def _federated(
    config: DatasetConfig, item: dict[str, Any], assets: list[str], aoi: dict[str, Any], step: dict[str, Any], **rest: Any
) -> Scenario:
    synthetic = replace(config, source=replace(config.source, asset_hosts=(synthetic_chain.HOST,), asset_href_rewrites=()))
    gateway, _ = synthetic_chain.gateway_answering_search(synthetic, item)
    return Scenario(
        config=synthetic,
        registry=registry_of(synthetic),
        item=item,
        assets=assets,
        aoi=aoi,
        step=step,
        gateway=gateway,
        **rest,
    )


def _cog_pair(config: DatasetConfig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Scenario:
    files = {
        name: sources.build_band_cog(tmp_path / f"{name}.tif", sources.ramp(SIDE, SIDE, base))
        for name, base in (("red", 1200), ("nir", 3400))
    }
    sources.serve({sources.url(name): path for name, path in files.items()}, monkeypatch)
    synthetic_chain.resolve_from_memory(monkeypatch)
    bounds = (
        sources.ORIGIN_X,
        sources.ORIGIN_Y - SIDE * sources.RESOLUTION,
        sources.ORIGIN_X + SIDE * sources.RESOLUTION,
        sources.ORIGIN_Y,
    )
    item = synthetic_chain.stac_item("red", sources.url("red"), bounds, sources.RESOLUTION)
    item["assets"] = {
        name: {
            "href": sources.url(name),
            "gsd": sources.RESOLUTION,
            "raster:bands": [BAND],
            "file:checksum": f"1220{name:0<64}",
        }
        for name in files
    }
    return _federated(
        config, item, ["red", "nir"], _whole(bounds), _ndvi("red", "nir"),
        scaling="item", result_bands=["band_math"], tile=_central_tile(bounds, sources.CRS),
    )


def _zarr_pair(config: DatasetConfig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Scenario:
    root = mini_zarr_cf.build_mini_zarr_cf(tmp_path / "mini.zarr")
    sources.serve({}, monkeypatch, zarr_root=root)
    synthetic_chain.resolve_from_memory(monkeypatch)
    bounds = mini_zarr_cf.store_bounds()
    # The item carries no scaling: the store's CF attributes do (F7a).
    item = synthetic_chain.stac_item("SR_10m", mini_zarr_cf.GROUP_URL, bounds, mini_zarr_cf.RESOLUTION_M)
    item["properties"]["updated"] = "2026-01-03T00:00:00Z"
    # The variables a Zarr group offers, as the adapters mirror them into `bands` (M4-23): an order names bands, and
    # the asset of a band is found from these names (adr/0020 §5).
    item["assets"]["SR_10m"]["bands"] = [{"name": "b04"}, {"name": "b08"}]
    return _federated(
        config, item, [ZARR_ASSET], _whole(bounds), _ndvi("b04", "b08"),
        scaling="store-cf", result_bands=["band_math"], tile=_central_tile(bounds, mini_zarr_cf.ITEM_CRS),
    )


def _described(config: DatasetConfig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Scenario:
    """An entry with a fixture description (V3): the chain's raster and item, the check step of its profile."""
    sources.serve({}, monkeypatch)  # the resolver; the COG itself is served by the chain
    chain = synthetic_chain.build(config, tmp_path, monkeypatch)
    assignment = operator_of(config)
    if assignment is None:
        raise UnsupportedFormat(f"{config.dataset_id} has no profile with a check step")
    op, op_version = assignment
    asset = chain.render_asset
    return Scenario(
        config=chain.config,
        registry=chain.registry,
        item=chain.item,
        assets=[asset],
        aoi=chain.aoi,
        step={"op": op, "op_version": op_version, "params": check_params(config, op)},
        scaling="none",
        gateway=chain.gateway,
        result_bands=[asset],
        tile=None,
        # Version 2 keeps the layer of a mask (NM4-43c): the map is the data and its own mask at once.
        output_bands=[asset] if op == "mask" else None,
    )


def _netcdf_day(config: DatasetConfig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Scenario:
    """One day of the entry's default quantity in an annual file of the archive, reprojected out of LV95 (M5-11 PR 2)."""
    sources.serve({}, monkeypatch)  # the resolver; the file is served below
    assert config.default_render is not None
    quantity = config.default_render.assets[0]
    body = mini_archive.annual_file(tmp_path, 2024, days=[0])
    archive = mini_archive.Archive({mini_archive.name(quantity, PRODUCTS[quantity].grid, 2024): body})
    mini_netcdf.Source(body).serve_readers(monkeypatch)
    synthetic = mini_archive.entry(config)
    west, south = mini_netcdf.WEST, mini_netcdf.SOUTH
    east, north = west + mini_netcdf.COLUMNS * mini_netcdf.CELL, south + mini_netcdf.ROWS * mini_netcdf.CELL
    return Scenario(
        config=synthetic,
        registry=registry_of(synthetic),
        item={"id": f"{config.dataset_id}-20240101"},
        assets=[quantity],
        aoi=synthetic_chain.aoi_wgs84(transform_bounds("EPSG:2056", WGS84_CRS, west, south, east, north)),
        step={"op": "reproject", "op_version": 2, "params": REPROJECT},
        scaling="store-cf",
        gateway=archive.gateway(),
        result_bands=[quantity],
        tile=None,
    )


def _gcp(config: DatasetConfig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Scenario:
    """A file placed by its GCPs only, stretched in its own grid (DS-04 plan §4.7, DS-04d)."""
    sources.serve({}, monkeypatch)  # the resolver; the COG itself is served by the chain
    chain = synthetic_chain.build(config, tmp_path, monkeypatch)
    asset = chain.render_asset
    # The version without a `HEAD` the synthetic source does not answer; the host's checksum has tests of its own.
    chain.item["assets"][asset]["file:checksum"] = f"1220{asset:0<64}"
    return Scenario(
        config=chain.config,
        registry=chain.registry,
        item=chain.item,
        assets=[asset],
        aoi=chain.aoi,
        step={"op": "normalize", "op_version": 1, "params": NORMALIZE},
        scaling="none",
        gateway=chain.gateway,
        result_bands=[asset],
        tile=None,
    )


@dataclass(frozen=True)
class Walk:
    """Everything the six links produced."""

    found: dict[str, Any]
    ref: ResolvedAsset
    accepted: AcceptedOrder
    result: RunResult
    ticks: list[tuple[int, int]]
    recipe_json: dict[str, Any]
    citation: str


async def _found_and_accepted(s: Scenario) -> tuple[dict[str, Any], AcceptedOrder]:
    if s.config.source.item_holding is ItemHolding.MATERIALIZED:
        if s.config.updates.detect is ChangeDetection.UNITS:
            # Per unit of the source (M5-58): listed and built through the dispatch of `discovery`.
            (found,) = await mini_archive.units_items(s.config, s.gateway)
        else:
            outcome = await materialize_items(s.config, adapters=MATERIALIZE_SPECS, gateway=s.gateway, known_version=None)
            (found,) = outcome.items
    else:
        page = await search_items(s.config, SearchParams(limit=10), adapters=ADAPTER_SPECS, gateway=s.gateway)
        (found,) = page.items

    async def item_source(dataset_id: str, item_id: str) -> dict[str, Any]:
        return found

    accepted = await accept_order(
        s.order, registry=s.registry, operators=OPERATORS, item_source=item_source, gateway=s.gateway
    )
    return found, accepted


def walk(s: Scenario, workdir: Path) -> Walk:
    found, accepted = asyncio.run(_found_and_accepted(s))
    ref = resolve_asset(found, s.config, s.assets[0])
    ticks: list[tuple[int, int]] = []
    workdir.mkdir()
    result = run(accepted.recipe, workdir=workdir, progress=lambda done, total: ticks.append((done, total)))
    now = datetime.now(UTC)
    years = attribution_years(s.config, [found])
    document = job_recipe_json(
        accepted.recipe.model_dump(mode="json"),
        config=s.config,
        result={"engine": result.engine, "scaling": [applied.model_dump(mode="json") for applied in result.scaling]},
        started=now,
        finished=now,
        years=years,
    )
    return Walk(
        found=found,
        ref=ref,
        accepted=accepted,
        result=result,
        ticks=ticks,
        recipe_json=json.loads(document),
        citation=citation_bib(s.config, downloaded=date.today(), years=years).decode("utf-8"),
    )


@pytest.fixture(params=ENTRIES, ids=[config.dataset_id for config in ENTRIES])
def scenario(request: pytest.FixtureRequest, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Scenario:
    (tmp_path / "stores").mkdir()
    return build(request.param, tmp_path / "stores", monkeypatch)


@pytest.fixture
def walked(scenario: Scenario, tmp_path: Path) -> Walk:
    return walk(scenario, tmp_path / "job")


def _on_band_math_entries(entries: list[DatasetConfig]) -> pytest.MarkDecorator:
    return pytest.mark.parametrize("band_math", entries, indirect=True, ids=[config.dataset_id for config in entries])


@pytest.fixture
def band_math(request: pytest.FixtureRequest, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Scenario:
    (tmp_path / "stores").mkdir()
    return build(request.param, tmp_path / "stores", monkeypatch)


# --------------------------------------------------------------------------------
# The guards: a point that cannot pass by accident.
# --------------------------------------------------------------------------------


def test_this_module_is_the_one_the_checklist_points_at() -> None:
    assert CHECKED_ELSEWHERE[9] == __name__
    assert "Fassung v2" in CHECKLIST[9]


def test_every_registry_entry_has_an_operator() -> None:
    assert missing_assignments(ENTRIES) == []


def test_an_entry_without_profile_or_row_is_found(valid_config: DatasetConfig) -> None:
    """The guard names the entry; ``test_every_registry_entry_has_an_operator`` turns that into a failure."""
    stray = replace(valid_config, dataset_id="fourth-dataset", profile=None)
    assert missing_assignments([*ENTRIES, stray]) == ["fourth-dataset"]


def test_an_entry_with_a_profile_takes_the_check_step_of_its_profile(valid_config: DatasetConfig) -> None:
    """A new entry by profile needs no row here (adr/0031 §9 case 11)."""
    for name, profile in PROFILES.items():
        assert operator_of(replace(valid_config, profile=name)) == (profile.check_step.op, profile.check_step.op_version)


def test_every_assigned_operator_exists_and_applies_to_its_entry() -> None:
    for config in ENTRIES:
        op, op_version = operator_of(config)
        operator = OPERATORS.operator(op, op_version)
        if config.dataset_id in synthetic_chain.DESCRIPTIONS:
            values = check_params(config, op)
        else:
            values = {"reproject": REPROJECT, "normalize": NORMALIZE}.get(op, {"expression": "a + b"})
        params = operator.params.model_validate(values)
        assert applicable(operator, config, params) == [], config.dataset_id


@pytest.mark.parametrize("name", sorted(PROFILES))
def test_the_check_step_of_every_profile_is_an_operator_with_derived_parameters(name: str) -> None:
    step = PROFILES[name].check_step
    OPERATORS.operator(step.op, step.op_version)
    model = next(config for config in REGISTRY if config.dataset_id in PROFILES[name].derived_from)
    assert check_params(model, step.op)


def _zarr_case_missing(entries: Iterable[DatasetConfig]) -> str | None:
    if any(config.format is DataFormat.ZARR for config in entries):
        return None
    return "no Zarr entry: the tile-equals-job comparison on the Zarr store (adr/0014 §15d) would silently vanish"


def _entries_of(test: Any) -> list[DatasetConfig]:
    (mark,) = [m for m in test.pytestmark if m.name == "parametrize" and m.args[0] == "band_math"]
    return list(mark.args[1])


def test_the_zarr_case_of_the_native_level_comes_from_the_test_entry() -> None:
    """The registry has no Zarr dataset; the Zarr comparison (adr/0014 §15d) runs on the test entry alone."""
    assert _zarr_case_missing(REGISTRY) is not None, "the registry has a Zarr entry: this case no longer needs the test entry"
    assert _zarr_case_missing(ENTRIES) is None, _zarr_case_missing(ENTRIES)
    parametrized = _entries_of(test_the_tile_equals_the_job_on_the_native_level)
    assert SYNTHETIC_ZARR in parametrized, _zarr_case_missing(parametrized)
    assert _zarr_case_missing(parametrized) is None


def test_a_run_over_the_registry_alone_is_found_to_lack_the_zarr_case() -> None:
    """The counter-check: without the test entry the guard names what goes missing."""
    assert "adr/0014 §15d" in (_zarr_case_missing(list(REGISTRY)) or "")


def test_a_format_without_a_synthetic_store_fails_instead_of_passing(
    valid_config: DatasetConfig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with pytest.raises(UnsupportedFormat, match="legacy"):
        build(replace(valid_config, format=DataFormat.LEGACY), tmp_path, monkeypatch)


# --------------------------------------------------------------------------------
# Links 1 to 5, per entry.
# --------------------------------------------------------------------------------


def test_the_search_finds_the_item_through_the_entrys_own_adapter(scenario: Scenario, walked: Walk) -> None:
    """Link 1. The item that went on is the one the adapter returned, not the fixture's own."""
    assert walked.found["id"] == scenario.item["id"]


def test_the_asset_resolves_to_a_reader_and_a_host_the_entry_names(scenario: Scenario, walked: Walk) -> None:
    """Link 2."""
    # Chunk references are read by the Zarr reader (M5-11 A10); they name their array themselves, no variable.
    expected = "zarr" if scenario.config.format in (DataFormat.ZARR, DataFormat.NETCDF_REFS) else "cog"
    assert walked.ref.reader == expected
    assert walked.ref.dataset_id == scenario.config.dataset_id
    assert httpx.URL(walked.ref.href).host in scenario.config.source.asset_hosts
    assert (walked.ref.variable is not None) == (scenario.config.format is DataFormat.ZARR)


def test_the_order_becomes_a_validated_hashed_recipe_that_carries_the_scaling_source(
    scenario: Scenario, walked: Walk
) -> None:
    """Link 3. The recipe has an id of its own and a hash that does not depend on it (adr/0014 §4.4)."""
    recipe = walked.accepted.recipe
    assert recipe.recipe_id
    assert re.fullmatch(r"c1:[0-9a-f]{64}", recipe_hash(recipe))
    assert recipe_hash(recipe.model_copy(update={"recipe_id": "another"})) == recipe_hash(recipe)
    assert [step.op for step in recipe.steps] == [scenario.step["op"]]
    assert {entry.scaling for entry in recipe.inputs[0].resolved} == {scenario.scaling}
    assert walked.ref.href in {entry.asset.href for entry in recipe.inputs[0].resolved}
    if scenario.config.source.item_holding is not ItemHolding.MATERIALIZED:
        assert all(entry.version is not None for entry in recipe.inputs[0].resolved)
        assert walked.accepted.cacheable


def test_the_core_ran_block_by_block_and_said_where_the_scaling_came_from(scenario: Scenario, walked: Walk) -> None:
    """Link 4."""
    assert walked.ticks and walked.ticks[-1][0] == walked.ticks[-1][1] == walked.result.blocks
    assert [applied.source for applied in walked.result.scaling] == [scenario.scaling] * len(walked.result.scaling)
    assert walked.result.valid_pixels > 0


def test_the_result_is_a_readable_cog_with_transformed_metadata(scenario: Scenario, walked: Walk) -> None:
    """Link 5, first half."""
    result = walked.result
    is_valid, errors, _ = cog_validate(str(result.path))
    assert is_valid, errors
    with rasterio.open(result.path) as dataset:
        assert dataset.count == len(scenario.result_bands) and dataset.dtypes[0] == "float32"
        assert (dataset.width, dataset.height) == (result.meta.width, result.meta.height)
        crs = None if dataset.crs is None else dataset.crs.to_string()
        if scenario.config.georeferencing is Georeferencing.GCP_TPS:
            # Radar geometry (DS-04d): no CRS, the GCPs of the source.
            assert crs is None and dataset.gcps[0]
    assert [band.name for band in result.meta.bands] == scenario.result_bands
    # The statistics of the result (adr/0031 §6.3 step 4, V3 F5): every band counts valid pixels and has a range.
    for band in result.properties["bands"]:
        statistics = band["statistics"]
        assert statistics["count"] > 0 and statistics["minimum"] <= statistics["maximum"], band["name"]
    assert result.properties["processing:lineage"].startswith(scenario.step["op"].replace("_", " "))
    if scenario.step["op"] == "reproject":
        assert crs == REPROJECT["crs"] and result.meta.resampled is True
        assert result.properties["earthx:resampled"] is True


def test_recipe_json_and_citation_are_there_and_say_what_ran(scenario: Scenario, walked: Walk) -> None:
    """Link 5, second half."""
    document = walked.recipe_json
    assert document["recipe_id"] == walked.accepted.recipe.recipe_id
    assert [step["op"] for step in document["steps"]] == [scenario.step["op"]]
    assert document["provenance"]["kind"] == "job" and document["provenance"]["engine"] == walked.result.engine
    assert {entry["source"] for entry in document["provenance"]["scaling"]} == {scenario.scaling}
    assert walked.citation.startswith("@misc{") and scenario.config.title in walked.citation


# --------------------------------------------------------------------------------
# Link 6: for band math, the tile is the job on the native level (adr/0014 §6.4).
# --------------------------------------------------------------------------------


def _client(s: Scenario, found: dict[str, Any]) -> TestClient:
    async def item_source(dataset_id: str, item_id: str) -> dict[str, Any]:
        return found

    @asynccontextmanager
    async def lifespan(app):
        app.state.earthx_item_source = item_source
        yield

    app = build_app(s.registry, lifespan=lifespan)
    app.state.earthx_resolver = mini_zarr.from_memory
    return TestClient(app)


def _decode(content: bytes) -> numpy.ma.MaskedArray:
    """Band 1 of the GeoTIFF tile is the data, band 2 the alpha, whose sign is the mask."""
    with MemoryFile(content) as memory, memory.open() as dataset:
        data, alpha = dataset.read(1), dataset.read(2)
    return numpy.ma.masked_array(data, mask=alpha <= 0)


def _zarr_boundary_distance(tile: tuple[int, int, int]) -> numpy.ndarray:
    """Per tile pixel, how far its centre lies from the nearest source pixel boundary (in source pixels)."""
    bounds = WEB_MERCATOR_TMS.xy_bounds(Tile(x=tile[1], y=tile[2], z=tile[0]))
    step = (bounds.right - bounds.left) / 256
    grid_x, grid_y = numpy.meshgrid(
        bounds.left + (numpy.arange(256) + 0.5) * step, bounds.top - (numpy.arange(256) + 0.5) * step
    )
    x, y = warp_transform("EPSG:3857", mini_zarr_cf.ITEM_CRS, grid_x.ravel().tolist(), grid_y.ravel().tolist())
    col = (numpy.array(x).reshape(256, 256) - mini_zarr_cf.ORIGIN_X) / mini_zarr_cf.RESOLUTION_M
    row = (mini_zarr_cf.ORIGIN_Y - numpy.array(y).reshape(256, 256)) / mini_zarr_cf.RESOLUTION_M
    return numpy.minimum(numpy.abs(col - numpy.round(col)), numpy.abs(row - numpy.round(row)))


@_on_band_math_entries(BAND_MATH_ENTRIES)
def test_the_tile_equals_the_job_on_the_native_level(band_math: Scenario, tmp_path: Path) -> None:
    s = band_math
    walked = walk(s, tmp_path / "job")
    assert s.tile is not None
    zoom, x, y = s.tile
    asset = "&".join(f"asset={quote(asset)}" for asset in s.assets)
    params = quote(json.dumps(s.step["params"]))
    with _client(s, walked.found) as client:
        response = client.get(
            f"/collections/{s.config.dataset_id}/items/{walked.found['id']}/tiles/WebMercatorQuad/{zoom}/{x}/{y}.tif"
            f"?{asset}&op=band_math&op_version=1&params={params}"
        )
    assert response.status_code == 200, response.text
    from_tile = _decode(response.content)
    with Reader(str(walked.result.path)) as reader:
        from_job = reader.tile(x, y, zoom, resampling_method="nearest", tilesize=256).array[0]

    assert (~from_tile.mask).sum() > 1000
    job_mask = numpy.ma.getmaskarray(from_job)
    differing = (from_tile.mask != job_mask) | (~from_tile.mask & ~job_mask & (from_tile.data != from_job.data))
    if s.scaling == "item":
        assert not differing.any()  # COG: one warp on both sides, no tolerance (§6.4)
    else:
        # Zarr: where nearest may pick the neighbour, within 0.125 source pixel of a boundary (§15d).
        assert not (differing & (_zarr_boundary_distance(s.tile) > 0.125)).any()


@_on_band_math_entries(BAND_MATH_ENTRIES)
def test_a_tile_of_a_different_expression_is_not_the_job(band_math: Scenario, tmp_path: Path) -> None:
    """The comparison can fail: another expression gives other pixels."""
    s = band_math
    walked = walk(s, tmp_path / "job")
    assert s.tile is not None
    zoom, x, y = s.tile
    other = {"expression": s.step["params"]["expression"].replace("-", "+", 1)}
    asset = "&".join(f"asset={quote(asset)}" for asset in s.assets)
    with _client(s, walked.found) as client:
        response = client.get(
            f"/collections/{s.config.dataset_id}/items/{walked.found['id']}/tiles/WebMercatorQuad/{zoom}/{x}/{y}.tif"
            f"?{asset}&op=band_math&op_version=1&params={quote(json.dumps(other))}"
        )
    assert response.status_code == 200, response.text
    from_tile = _decode(response.content)
    with Reader(str(walked.result.path)) as reader:
        from_job = reader.tile(x, y, zoom, resampling_method="nearest", tilesize=256).array[0]
    valid = ~from_tile.mask & ~numpy.ma.getmaskarray(from_job)
    assert (from_tile.data[valid] != from_job.data[valid]).any()
