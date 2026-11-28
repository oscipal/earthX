"""General checks per registry entry, read off the entry, its profile and its fixture description (adr/0031 §10.2, V3).

Search, display and the clipped download run in ``test_onboarding_endtoend.py``, the job of checklist point 9 in
``test_onboarding_processing.py``. Here the rest of what the onboarding check of adr/0031 §6.3 does per entry, against
fixtures and without network: the collection, a tile that shows data, the statistics, and the refusals that follow from
the capabilities (docs/plans/m5/v3-allgemeine-pruefungen.md §4.2). Nothing here names a dataset: a new entry by
profile is checked by its own files alone (adr/0031 §9 case 11).
"""

from __future__ import annotations

import asyncio
import dataclasses
import json
from collections.abc import Iterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import numpy
import pystac
import pytest
from fastapi.testclient import TestClient
from rasterio.io import MemoryFile
from rio_tiler.constants import WEB_MERCATOR_TMS

from earthx.api.federating_client import _apply_time_axis
from earthx.api.intake import accept_order
from earthx.api.item_source import OrderRefused
from earthx.api.tiler import build_app
from earthx.catalog.collection import to_stac_collection
from earthx.catalog.registry import Capabilities, DatasetConfig
from earthx.processing.operators import REGISTRY as OPERATORS
from earthx.processing.operators import applicable
from tests.catalog import synthetic_chain
from tests.catalog.entries import REGISTRY
from tests.catalog.synthetic_chain import Chain
from tests.catalog.synthetic_zarr import TEST_ENTRIES
from tests.catalog.test_onboarding_processing import REPROJECT, Scenario, _found_and_accepted
from tests.catalog.test_onboarding_processing import build as build_scenario

ENTRIES = list(TEST_ENTRIES)
IDS = [config.dataset_id for config in ENTRIES]


@pytest.fixture(params=ENTRIES, ids=IDS)
def chain(request: pytest.FixtureRequest, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Chain:
    return synthetic_chain.build(request.param, tmp_path, monkeypatch)


def client_for(chain: Chain) -> TestClient:
    """The real app over the chain's synthetic source, with no database behind it."""

    async def item_source(dataset_id: str, item_id: str) -> dict[str, Any]:
        return chain.item

    @asynccontextmanager
    async def lifespan(app):
        app.state.earthx_item_source = item_source
        yield

    app = build_app(chain.registry, lifespan=lifespan)
    app.state.earthx_resolver = synthetic_chain.mini_zarr.from_memory
    return TestClient(app)


@pytest.fixture
def client(chain: Chain) -> Iterator[TestClient]:
    with client_for(chain) as test_client:
        yield test_client


def _tile_path(chain: Chain, tile: tuple[int, int, int], suffix: str = "png") -> str:
    zoom, x, y = tile
    return f"/collections/{chain.dataset_id}/items/{chain.item['id']}/tiles/WebMercatorQuad/{zoom}/{x}/{y}.{suffix}"


def render_params(config: DatasetConfig, asset: str) -> list[tuple[str, str]]:
    """The tile query of the entry's standard visualisation, as the viewer sends it (adr/0006 §5)."""
    render = config.default_render
    params = [("asset", asset)]
    if render is None:
        return params
    params += [("rescale", f"{low},{high}") for low, high in render.rescale or ()]
    if render.colormap_name is not None:
        params.append(("colormap_name", render.colormap_name))
    params.append(("resampling", render.resampling))
    return params


def visible_pixels(png: bytes) -> int:
    """How many pixels of a rendered tile are not transparent: the last band of a PNG with alpha is the mask."""
    with MemoryFile(png) as memory, memory.open() as dataset:
        bands = dataset.read()
    if bands.shape[0] in (2, 4):
        return int((bands[-1] > 0).sum())
    return int(bands[0].size)


# --- the collection -------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("entry", list(REGISTRY), ids=lambda entry: entry.dataset_id)
def test_the_collection_of_every_entry_is_a_stac_collection_of_its_own_values(entry: DatasetConfig) -> None:
    collection = json.loads(json.dumps(to_stac_collection(entry)))
    parsed = pystac.Collection.from_dict(collection)
    assert parsed.id == entry.dataset_id and parsed.title == entry.title
    assert parsed.extent.spatial.bboxes == [list(entry.spatial_extent.bbox)]
    assert collection["earthx:capabilities"] == {
        field.name: getattr(entry.capabilities, field.name) for field in dataclasses.fields(Capabilities)
    }
    assert collection["earthx:format"] == entry.format.value
    assert collection["keywords"] == list(entry.keywords)


# --- a tile that shows data -----------------------------------------------------------------------------------------


def test_the_tile_of_the_standard_visualisation_shows_data(chain: Chain, client: TestClient) -> None:
    """Checklist point 8 on the synthetic raster (adr/0031 §10.2): a tile, and not one of nodata only."""
    response = client.get(_tile_path(chain, chain.tile), params=render_params(chain.config, chain.render_asset))
    assert response.status_code == 200, response.text
    assert visible_pixels(response.content) > 0, "the tile holds nodata only"


def test_a_tile_without_a_look_is_the_tile_of_the_standard_look(chain: Chain, client: TestClient) -> None:
    """What QGIS or a TileJSON client sends — the asset alone — is not empty and is the tile the viewer asks for (adr/0041).

    Once per entry, so once per profile and for Sentinel-2: the float rasters of the elevation and meteo-grid profiles had
    no picture without a stretch, the land cover one without its colours.
    """
    bare = client.get(_tile_path(chain, chain.tile), params={"asset": chain.render_asset})
    standard = client.get(_tile_path(chain, chain.tile), params=render_params(chain.config, chain.render_asset))
    assert bare.status_code == 200, bare.text
    assert visible_pixels(bare.content) > 0, "the tile without a look holds nothing to see"
    assert bare.content == standard.content


def test_the_tilejson_without_a_look_gives_a_tile_url_with_a_picture(chain: Chain, client: TestClient) -> None:
    """The TileJSON an outside client follows (adr/0041): its tile URL, taken as it stands, draws the standard look."""
    path = f"/collections/{chain.dataset_id}/items/{chain.item['id']}/WebMercatorQuad/tilejson.json"
    document = client.get(path, params={"asset": chain.render_asset})
    assert document.status_code == 200, document.text
    zoom, x, y = chain.tile
    url = document.json()["tiles"][0].replace("{z}", str(zoom)).replace("{x}", str(x)).replace("{y}", str(y))
    response = client.get(url)
    # The URL of the document names no format, so the tile is the one the route picks for its mask; the viewer's own asks for PNG.
    standard = client.get(
        _tile_path(chain, chain.tile, suffix="").removesuffix("."),
        params=[*render_params(chain.config, chain.render_asset), ("tilesize", "256")],
    )
    assert response.status_code == 200, response.text
    assert response.content == standard.content
    assert response.headers["content-type"] == standard.headers["content-type"]
    assert visible_pixels(response.content) > 0


def test_a_tile_beyond_the_item_is_the_empty_answer_not_an_error(chain: Chain, client: TestClient) -> None:
    zoom, x, y = chain.tile
    far = WEB_MERCATOR_TMS.tile(-170.0, -70.0, zoom)
    assert (far.x, far.y) != (x, y)
    response = client.get(_tile_path(chain, (zoom, far.x, far.y)), params={"asset": chain.render_asset})
    assert response.status_code == 404, response.text
    assert response.json()["detail"] == "the tile does not touch this item"


# --- statistics -----------------------------------------------------------------------------------------------------


def _statistics(chain: Chain, client: TestClient) -> dict[str, Any]:
    path = f"/collections/{chain.dataset_id}/items/{chain.item['id']}/statistics"
    response = client.get(path, params={"asset": chain.render_asset})
    assert response.status_code == 200, response.text
    return response.json()


def test_the_statistics_of_the_standard_visualisation_count_valid_pixels(chain: Chain, client: TestClient) -> None:
    """adr/0031 §6.3: statistics are there; for an entry with a description, within its values or classes."""
    body = _statistics(chain, client)
    assert body
    for band in body.values():
        assert band["count"] > 0, "no valid pixel"
    description = synthetic_chain.DESCRIPTIONS.get(chain.dataset_id)
    if description is None:
        return
    asset = description.assets[chain.render_asset]
    (band,) = body.values()
    low, high = asset.values if asset.values is not None else (min(asset.classes), max(asset.classes))
    assert low <= band["min"] <= band["max"] <= high


# --- what the capabilities refuse -----------------------------------------------------------------------------------


@pytest.mark.parametrize("entry", ENTRIES, ids=IDS)
def test_every_operator_of_a_capability_the_entry_does_not_set_is_refused(entry: DatasetConfig) -> None:
    for key, operator in OPERATORS.items():
        unset = [flag for flag in operator.requires.capabilities if not getattr(entry.capabilities, flag)]
        if unset:
            assert applicable(operator, entry), f"{entry.dataset_id}: {key} runs without {unset}"


@pytest.mark.parametrize("entry", ENTRIES, ids=IDS)
def test_a_datetime_is_ignored_where_the_entry_has_no_time_axis(entry: DatasetConfig) -> None:
    _, ignored = _apply_time_axis("2024-01-01T00:00:00Z/2024-12-31T23:59:59Z", [entry.capabilities.time_range])
    assert ("datetime" in ignored) is (not entry.capabilities.time_range)


@pytest.fixture(params=ENTRIES, ids=IDS)
def scenario(request: pytest.FixtureRequest, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Scenario:
    return build_scenario(request.param, tmp_path, monkeypatch)


def accepted_or_refused(s: Scenario, step: dict[str, Any]) -> OrderRefused | None:
    """``None`` if the order with ``step`` in place of the check step is accepted, else the refusal."""
    order = dataclasses.replace(s, step=step, output_bands=None).order

    async def accept() -> None:
        # The item as the entry's adapter finds or builds it, as for the check step itself.
        found, _ = await _found_and_accepted(s)

        async def item_source(dataset_id: str, item_id: str) -> dict[str, Any]:
            return found

        await accept_order(order, registry=s.registry, operators=OPERATORS, item_source=item_source, gateway=s.gateway)

    try:
        asyncio.run(accept())
    except OrderRefused as refused:
        return refused
    return None


def _band_math(expression: str) -> dict[str, Any]:
    return {"op": "band_math", "op_version": 1, "params": {"expression": expression}}


def test_band_math_is_refused_without_its_capability_and_an_unknown_band_with_it(scenario: Scenario) -> None:
    """adr/0031 §10.2: `band_math` on an entry that does not set it is refused; where it is set, so is a band the
    entry does not have."""
    known = scenario.assets[0].split(":")[-1].split(",")[0]
    if not scenario.config.capabilities.band_math:
        refused = accepted_or_refused(scenario, _band_math(f"{known} * 2"))
        assert refused is not None and "band_math" in str(refused)
        return
    refused = accepted_or_refused(scenario, _band_math("no_such_band * 2"))
    assert refused is not None, "an expression over a band the entry does not have was accepted"
    assert "no_such_band" in str(refused)


def test_bilinear_resampling_is_refused_without_interpolation(scenario: Scenario) -> None:
    step = {"op": "reproject", "op_version": 2, "params": {**REPROJECT, "resampling": "bilinear"}}
    refused = accepted_or_refused(scenario, step)
    capabilities = scenario.config.capabilities
    if not capabilities.reprojection:
        assert refused is not None and "reprojection" in str(refused)
    elif not capabilities.interpolation:
        assert refused is not None and "interpolation" in str(refused)
    else:
        assert refused is None, refused


# --- the checks can fail ---------------------------------------------------------------------------------------------


def test_a_tile_of_nodata_only_shows_nothing() -> None:
    transparent = numpy.zeros((4, 8, 8), dtype="uint8")
    with MemoryFile() as memory:
        with memory.open(driver="PNG", width=8, height=8, count=4, dtype="uint8") as dataset:
            dataset.write(transparent)
        assert visible_pixels(memory.read()) == 0


def test_an_entry_that_sets_band_math_is_not_refused_it(valid_config: DatasetConfig) -> None:
    """The counter-check of the capability test: the same operator applies where the flag is set."""
    band_math = OPERATORS.operator("band_math", 1)
    on = dataclasses.replace(valid_config, capabilities=dataclasses.replace(valid_config.capabilities, band_math=True))
    off = dataclasses.replace(valid_config, capabilities=dataclasses.replace(valid_config.capabilities, band_math=False))
    assert applicable(band_math, on) == []
    assert applicable(band_math, off) == [f"{valid_config.dataset_id} does not allow band_math"]
