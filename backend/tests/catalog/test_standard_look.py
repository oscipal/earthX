"""The look of a tile that names none (adr/0041): what it takes, what the request always decides, and what it leaves alone.

The same tile as the viewer's, per entry, is in ``test_entry_checks.py``. Here the rule itself on the released entries and
the routes with a request that names a look in whole or in part; synthetic rasters, no network.
"""

from __future__ import annotations

import dataclasses
from pathlib import Path

import numpy
import pytest
from fastapi.testclient import TestClient
from rasterio.io import MemoryFile

from earthx.api.standard_look import StandardLook, standard_look
from earthx.catalog.registry import BandScaling
from tests.catalog import synthetic_chain
from tests.catalog.entries import COP_DEM_GLO_30, METEOSWISS_DAILY_1KM, SENTINEL_1_GRD, SENTINEL_2_L2A, SWISSALTI3D
from tests.catalog.entries import ESA_WORLDCOVER_2021 as WORLDCOVER
from tests.catalog.test_entry_checks import _tile_path, client_for

# --- the rule -------------------------------------------------------------------------------------------------------


def test_the_asset_of_the_standard_picture_takes_the_picture_of_the_entry() -> None:
    assert standard_look(COP_DEM_GLO_30, "data") == StandardLook(((0.0, 5000.0),), "terrain")
    assert standard_look(METEOSWISS_DAILY_1KM, "TabsD") == StandardLook(((-20.0, 30.0),), "rdbu_r")
    assert standard_look(SENTINEL_2_L2A, "visual") == StandardLook(((0.0, 255.0),) * 3, None)


def test_a_band_of_classes_takes_its_colours_and_no_stretch() -> None:
    assert standard_look(WORLDCOVER, "map") == StandardLook(None, "esa-worldcover")


def test_of_several_assets_to_choose_from_the_one_asked_for_gives_its_pair() -> None:
    assert standard_look(SENTINEL_1_GRD, "vv") == StandardLook(((90.0, 250.0),), None)
    assert standard_look(SENTINEL_1_GRD, "hh") == StandardLook(((70.0, 750.0),), None)


def test_another_band_takes_its_fixed_look_in_the_numbers_of_the_tile() -> None:
    assert standard_look(METEOSWISS_DAILY_1KM, "SrelD") == StandardLook(((0.0, 100.0),), "viridis")
    assert standard_look(METEOSWISS_DAILY_1KM, "TmaxD") == StandardLook(((-20.0, 30.0),), "rdbu_r")
    assert standard_look(SENTINEL_2_L2A, "cloud") == StandardLook(((0.0, 100.0),), "viridis")
    assert standard_look(SWISSALTI3D, "dtm_2m") == StandardLook(((0.0, 5000.0),), "terrain")


def test_a_band_that_is_scaled_is_stretched_over_the_stored_numbers() -> None:
    scaled = dataclasses.replace(SENTINEL_2_L2A, band_scaling={**SENTINEL_2_L2A.band_scaling, "cloud": BandScaling(0.5, -10.0)})
    assert standard_look(scaled, "cloud") == StandardLook(((20.0, 220.0),), "viridis")


@pytest.mark.parametrize("asset", ["blue", "aot", "wvp"])
def test_a_band_whose_look_is_measured_stays_as_it_is(asset: str) -> None:
    """Its range is that of the scene, which only a read of the scene gives: the tile makes none up."""
    assert standard_look(SENTINEL_2_L2A, asset) is None


@pytest.mark.parametrize("asset", ["scl", "nothing-of-the-item", "", "data;rm"])
def test_an_asset_that_is_no_band_with_a_look_has_none(asset: str) -> None:
    assert standard_look(SENTINEL_2_L2A, asset) is None


def test_an_entry_without_a_standard_picture_gives_the_look_of_its_bands_only() -> None:
    bare = dataclasses.replace(METEOSWISS_DAILY_1KM, default_render=None)
    assert standard_look(bare, "SrelD") == StandardLook(((0.0, 100.0),), "viridis")
    assert standard_look(bare, "TabsD") is None  # the standard picture was what gave it a look


# --- the request decides ---------------------------------------------------------------------------------------------


@pytest.fixture
def served(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    chain = synthetic_chain.build(COP_DEM_GLO_30, tmp_path, monkeypatch)
    with client_for(chain) as client:
        yield chain, client


def _rgba(client: TestClient, chain: synthetic_chain.Chain, params: list[tuple[str, str]]) -> numpy.ndarray:
    response = client.get(_tile_path(chain, chain.tile), params=[("asset", chain.render_asset), *params])
    assert response.status_code == 200, response.text
    with MemoryFile(response.content) as memory, memory.open() as picture:
        return picture.read()


def test_what_the_request_names_wins(served) -> None:
    chain, client = served
    standard = _rgba(client, chain, [])
    named = _rgba(client, chain, [("rescale", "0,1"), ("colormap_name", "viridis")])
    assert not numpy.array_equal(standard, named)
    # The elevations of the fixture are far above 1 m, so every pixel is the last colour of viridis.
    top = numpy.array([253, 231, 36])
    assert (named[:3][:, named[3] > 0].T == top).all()


def test_a_request_that_names_a_stretch_only_is_not_given_the_colours(served) -> None:
    chain, client = served
    grey = _rgba(client, chain, [("rescale", "0,5000")])
    assert grey.shape[0] == 2, "one band and its mask, no colormap"
    assert not numpy.array_equal(grey, _rgba(client, chain, []))


def test_a_request_that_names_a_colormap_only_is_not_given_the_stretch(served) -> None:
    """Its colormap is the standard one, so a tile that filled in the stretch too would be the standard tile."""
    chain, client = served
    assert not numpy.array_equal(_rgba(client, chain, [("colormap_name", "terrain")]), _rgba(client, chain, []))


def test_several_assets_have_no_standard_look(served) -> None:
    chain, client = served
    response = client.get(_tile_path(chain, chain.tile), params=[("asset", chain.render_asset), ("asset", "other")])
    assert response.status_code == 400


def test_a_dataset_that_is_none_is_refused_as_before(served) -> None:
    chain, client = served
    response = client.get(
        f"/collections/no-such-dataset/items/{chain.item['id']}/tiles/WebMercatorQuad/1/0/0.png", params={"asset": chain.render_asset}
    )
    assert response.status_code == 404
