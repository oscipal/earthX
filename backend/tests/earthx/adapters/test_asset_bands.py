"""Every registry entry's items: an asset with band names also carries the core field ``bands`` (M4-23).

One synthetic item per dataset, taken through the adapter path that item would take: the Earth Search pass-through
for a COG and for a Zarr item, the MeteoSwiss archive, and for every entry with a fixture description the item its
adapter's synthetic source writes (V3). A new entry with a description is covered without a line here; any other new
entry fails ``test_every_registry_entry_is_covered`` until it is added.
"""

from __future__ import annotations

import tempfile
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import httpx
import pytest

from earthx.adapters.federated_search import with_core_bands
from earthx.adapters.stac_api import get_item as earth_search_item
from earthx.catalog.registry import DatasetConfig
from earthx.discovery.meteoswiss_grid import PRODUCTS
from earthx.gateway import Policy
from tests.catalog.entries import (
    METEOSWISS_DAILY_1KM,
    METEOSWISS_DAILY_PRECIP_1KM,
    REGISTRY,
    SENTINEL_1_GRD,
    SENTINEL_2_L2A,
)
from tests.catalog.synthetic_chain import DESCRIBED_SOURCES, DESCRIPTIONS
from tests.catalog.synthetic_zarr import SYNTHETIC_ZARR
from tests.earthx.discovery import mini_archive
from tests.earthx.readers import mini_zarr

from .conftest import answering, load

pytestmark = pytest.mark.anyio


def assets_missing_bands(item: Mapping[str, Any]) -> list[str]:
    """The assets that name bands (``eo:bands``) but do not carry ``bands``."""
    return [
        key
        for key, asset in item["assets"].items()
        if isinstance(asset, Mapping) and asset.get("eo:bands") and not asset.get("bands")
    ]


async def zarr_fixture() -> dict[str, Any]:
    """A Zarr dataset's item as its source states it: ``eo:bands`` per group, no core ``bands``."""
    href = f"https://{mini_zarr.HOST}/synth/1.zarr/measurements/reflectance"
    assets = {
        "SR_10m": {
            "href": f"{href}/r10m",
            "eo:bands": [{"name": "b04", "common_name": "red"}, {"name": "b08", "common_name": "nir"}],
        },
        "SR_20m": {"href": f"{href}/r20m", "eo:bands": [{"name": "b05"}]},
        "product_metadata": {"href": f"https://{mini_zarr.HOST}/synth/1.zarr/product"},
    }
    item = {"type": "Feature", "id": "SYNTH_A", "stac_version": "1.0.0", "assets": assets}
    policy = Policy(allowed_hosts=frozenset({"stac.example.invalid"}))
    gateway, _ = answering(httpx.Response(200, json=item), policy=policy)
    async with gateway:
        return await earth_search_item(SYNTHETIC_ZARR, "SYNTH_A", gateway=gateway)


async def earth_search_fixture() -> dict[str, Any]:
    gateway, _ = answering(httpx.Response(200, json=load("item")))
    async with gateway:
        return await earth_search_item(SENTINEL_2_L2A, "SYNTH_T00AAA_20240601T100000_L2A", gateway=gateway)


async def sentinel_1_fixture() -> dict[str, Any]:
    """A Sentinel-1 item as Earth Search serves it: `raster:bands` on the data, no `eo:bands` anywhere (DS-04b)."""
    item = load("sentinel_1_search")["features"][0]
    gateway, _ = answering(httpx.Response(200, json=item))
    async with gateway:
        return await earth_search_item(SENTINEL_1_GRD, item["id"], gateway=gateway)


def described_fixture(entry: DatasetConfig) -> dict[str, Any]:
    """The item the synthetic source of the entry's adapter writes over its fixture description."""
    _, item, _, _ = DESCRIBED_SOURCES[entry.source.adapter](entry, DESCRIPTIONS[entry.dataset_id], min(entry.gsd))
    return item


async def meteoswiss_fixture(entry: DatasetConfig) -> dict[str, Any]:
    """A day of the archive as `discovery` writes it (M5-11): `raster:bands` per quantity, no band names."""
    quantity = next(iter(entry.band_units))
    with tempfile.TemporaryDirectory() as directory:
        body = mini_archive.annual_file(Path(directory), 2024, days=[0])
    archive = mini_archive.Archive({mini_archive.name(quantity, PRODUCTS[quantity].grid, 2024): body})
    return (await mini_archive.materialized_items(archive, mini_archive.entry(entry)))[0]


async def items_by_dataset() -> dict[str, dict[str, Any]]:
    return {
        SENTINEL_2_L2A.dataset_id: await earth_search_fixture(),
        SENTINEL_1_GRD.dataset_id: await sentinel_1_fixture(),
        SYNTHETIC_ZARR.dataset_id: await zarr_fixture(),
        **{entry.dataset_id: described_fixture(entry) for entry in REGISTRY if entry.dataset_id in DESCRIPTIONS},
        **{entry.dataset_id: await meteoswiss_fixture(entry) for entry in (METEOSWISS_DAILY_1KM, METEOSWISS_DAILY_PRECIP_1KM)},
    }


async def test_every_registry_entry_is_covered() -> None:
    assert {entry.dataset_id for entry in REGISTRY} <= set(await items_by_dataset())


async def test_every_asset_with_bands_carries_the_core_field() -> None:
    for dataset_id, item in (await items_by_dataset()).items():
        assert assets_missing_bands(item) == [], dataset_id


async def test_the_zarr_item_does_name_its_bands_so_the_check_is_not_vacuous() -> None:
    item = (await items_by_dataset())[SYNTHETIC_ZARR.dataset_id]
    assert [band["name"] for band in item["assets"]["SR_10m"]["bands"]] == ["b04", "b08"]
    assert "bands" not in item["assets"]["product_metadata"]


async def test_the_earth_search_item_names_its_bands_too() -> None:
    item = (await items_by_dataset())[SENTINEL_2_L2A.dataset_id]
    assert [band["name"] for band in item["assets"]["red"]["bands"]] == ["B04"]
    assert "bands" not in item["assets"]["thumbnail"]


def test_core_bands_are_a_copy_that_leaves_the_input_alone() -> None:
    asset = {"href": "https://x.invalid/a", "eo:bands": [{"name": "B04"}]}
    mirrored = with_core_bands(asset)
    assert mirrored["bands"] == [{"name": "B04"}]
    assert mirrored["bands"] is not mirrored["eo:bands"]
    assert "bands" not in asset


def test_core_bands_leave_an_existing_bands_and_a_missing_or_odd_eo_bands_alone() -> None:
    with_both = {"bands": [{"name": "b04"}], "eo:bands": [{"name": "B04"}]}
    assert with_core_bands(with_both) is with_both
    for odd in ({}, {"eo:bands": None}, {"eo:bands": "B04"}, {"eo:bands": {"name": "B04"}}):
        assert with_core_bands(odd) is odd
    assert with_core_bands("asset") == "asset"


async def test_the_check_notices_an_asset_that_lost_its_bands() -> None:
    item = await zarr_fixture()
    del item["assets"]["SR_10m"]["bands"]
    assert assets_missing_bands(item) == ["SR_10m"]
    item["assets"]["SR_20m"]["bands"] = []
    assert assets_missing_bands(item) == ["SR_10m", "SR_20m"]
