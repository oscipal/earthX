"""``POST /collections/{dataset}/download`` (M2-06), against a fake item source
and a fake reader — no network, no GDAL read, no database (adr/0002 §2).

The acceptance criteria of M2-06, each as its own test: too large an AOI, an
AOI outside the item, a malformed geometry, an unknown item, no disk write
(covered at the module level in ``test_download.py``, exercised here through
the route once for the wiring), the notice file's content, and that no AOI
coordinate reaches the one log line the route writes.
"""

from __future__ import annotations

import json
import logging
import zipfile
from collections.abc import Iterator
from contextlib import asynccontextmanager, contextmanager
from dataclasses import replace
from datetime import date
from io import BytesIO
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import rasterio.errors
from fastapi.testclient import TestClient
from rio_tiler.models import ImageData

from earthx.access import download as download_module
from earthx.access.crop_rules import TEXT_FILES
from earthx.api.item_source import OrderRefused
from earthx.api.tiler import build_app, estimated_crop_seconds
from earthx.catalog.registry import DatasetRegistry, LicenseInfo, LicenseTier
from earthx.gateway import UpstreamError, check_url
from earthx.processing.methods import DatasetFacts, methods_text
from tests.catalog.entries import REGISTRY, SENTINEL_2_L2A
from tests.catalog.synthetic_zarr import SYNTHETIC_ZARR

FIXTURE = Path(__file__).resolve().parents[3] / "tests" / "fixtures" / "earth_search" / "item_asset_hosts.json"
DATASET = SENTINEL_2_L2A.dataset_id
ITEM_ID = "SYNTH_T00AAA_20260724T100000_L2A"
# M3-22: the shape a request ID is taken in (M6-16 L5 = 1).
REQUEST_ID = "3e22a0000000000000000000000000aa"

GOOD_AOI = {"type": "Polygon", "coordinates": [[[7.1, 46.1], [7.2, 46.1], [7.2, 46.2], [7.1, 46.2], [7.1, 46.1]]]}
OUTSIDE_AOI = {"type": "Polygon", "coordinates": [[[50, 50], [51, 50], [51, 51], [50, 51], [50, 50]]]}
BAD_GEOMETRY = {"type": "LineString", "coordinates": [[1, 2], [3, 4]]}


@pytest.fixture(scope="module")
def item() -> dict[str, Any]:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


class FakeReader:
    """No network: ``part()`` hands back a tiny, fixed image."""

    def __init__(self, src_path: object) -> None:
        self.src_path = src_path

    def __enter__(self) -> "FakeReader":
        return self

    def __exit__(self, *exc: object) -> bool:
        return False

    def part(
        self, bbox: tuple[float, float, float, float], *, width: int | None = None, height: int | None = None
    ) -> ImageData:
        data = (np.random.default_rng(0).random((3, 8, 8)) * 255).astype("uint8")
        # `bbox`, not a fixed placeholder: `access.download` now rasterises the
        # real AOI polygon against this image's own transform (bug A/M3-18 §3)
        # to decide whether any of it is real data — a bounds that does not
        # even overlap the request's own AOI would always fail that check.
        # nodata as rio-tiler's own reader hands on the file's (M5-28: a uint8 crop without one is refused).
        return ImageData(data, crs="EPSG:4326", bounds=bbox, nodata=0)


class SourceReadFailureReader(FakeReader):
    """A genuine read failure: GDAL could not get bytes from the source."""

    def part(
        self, bbox: tuple[float, float, float, float], *, width: int | None = None, height: int | None = None
    ) -> ImageData:
        raise rasterio.errors.RasterioIOError("simulated: could not open the remote asset")


class InternalBugReader(FakeReader):
    """A `RasterioError` that is *not* about the source being unreachable — the
    same kind of mistake a bad transform, block size or array shape in our own
    COG-writing code could raise (Otto, 23.09.2026, PR #86 review, bug A)."""

    def part(
        self, bbox: tuple[float, float, float, float], *, width: int | None = None, height: int | None = None
    ) -> ImageData:
        raise rasterio.errors.RasterBlockError("simulated: an internal bug, not a read failure")


@pytest.fixture
def client(item: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    yield from _client_for(REGISTRY, item, monkeypatch)


def _client_for(registry: DatasetRegistry, item: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    async def item_source(dataset_id: str, item_id: str) -> dict[str, Any]:
        # `ITEM_ID#n` (M3-17): a distinct id sharing the fixture's own bbox and
        # geometry, so a test can name several "different" items — for the
        # item-count cap, or for a second group — without the fixture needing
        # a second real item on disk.
        if item_id == ITEM_ID or item_id.startswith(f"{ITEM_ID}#"):
            return {**item, "id": item_id}
        # `ITEM_ID~outside#n` (M3-17): the fixture's own bbox, moved to
        # `OUTSIDE_AOI` — a group made of these never survives
        # `filter_items_intersecting_aoi` against `GOOD_AOI`.
        if item_id.startswith(f"{ITEM_ID}~outside"):
            return {**item, "id": item_id, "bbox": [50.0, 50.0, 51.0, 51.0]}
        raise UpstreamError(404, "not found")

    @asynccontextmanager
    async def lifespan(app):
        app.state.earthx_item_source = item_source
        yield

    # The name is resolved from memory, the same way test_tiler.py does it: the
    # network guard in tests/conftest.py rightly refuses a real DNS lookup, and
    # everything this route checks (catalogue, allowlist, path building) already
    # runs for real before that point.
    monkeypatch.setattr(
        "earthx.readers.cog.check_url",
        # `**_` swallows the resolver `asset_path` hands on (M2-14): these tests
        # answer from memory whatever the caller would have resolved with.
        lambda url, policy, **_: check_url(url, policy, resolve=lambda host, port: ("93.184.216.34",)),
    )
    monkeypatch.setattr("earthx.api.tiler.open_asset", lambda src_path, **_: FakeReader(src_path))
    app = build_app(registry, lifespan=lifespan)
    with TestClient(app) as test_client:
        yield test_client


def _download(client: TestClient, dataset: str = DATASET, **body: Any) -> Any:
    payload = {"groups": [[ITEM_ID]], "assets": ["visual"], "aoi": GOOD_AOI, **body}
    return client.post(f"/collections/{dataset}/download", json=payload)


class TestTheBandsOfSomeScenes:
    """NM4-75: the bands the dialog offers come from the items and the registry, not from a list in the frontend."""

    def _bands(self, client: TestClient, items: list[str], dataset: str = DATASET) -> Any:
        return client.post(f"/collections/{dataset}/bands", json={"items": items})

    def test_the_bands_are_the_geotiffs_without_the_pictures_and_the_thumbnail(self, client: TestClient) -> None:
        response = self._bands(client, [ITEM_ID])
        assert response.status_code == 200
        bands = response.json()["bands"]
        # `visual` is auxiliary, the thumbnail is no GeoTIFF; `elsewhere` is a GeoTIFF the item lists like any other.
        assert [band["asset"] for band in bands] == ["red", "elsewhere"]
        assert (bands[0]["name"], bands[0]["common_name"], bands[0]["wavelength_um"]) == ("B04", "red", 0.665)
        assert [band["preselected"] for band in bands] == [True, False]  # a centre wavelength ticks a band, none does not

    def test_several_scenes_give_one_table(self, client: TestClient) -> None:
        response = self._bands(client, [ITEM_ID, f"{ITEM_ID}#2"])
        assert response.status_code == 200 and len(response.json()["bands"]) == 2

    @pytest.mark.parametrize("body", [{"items": []}, {"items": [ITEM_ID, ITEM_ID]}, {"items": ["a"] * 26}, {"items": [ITEM_ID], "aoi": {}}, {}])
    def test_a_body_that_is_not_a_list_of_scenes_is_422(self, client: TestClient, body: dict[str, Any]) -> None:
        assert client.post(f"/collections/{DATASET}/bands", json=body).status_code == 422

    def test_an_unknown_dataset_or_scene_is_404(self, client: TestClient) -> None:
        assert self._bands(client, [ITEM_ID], dataset="no-such-dataset").status_code == 404
        assert self._bands(client, ["NOPE"]).status_code == 404


class TestTheFormOfTheFiles:
    """NM4-75: the request names how the bands are laid into files; what does not fit is refused before any read."""

    @pytest.mark.parametrize(
        "body",
        [
            {"form": "zip"},
            {"form": "multi_band"},
            {"form": "per_band", "common_resolution": 20},
            {"form": "per_resolution", "common_resolution": 20},
            {"form": "multi_band", "common_resolution": 0},
            {"form": "multi_band", "common_resolution": 5000},
        ],
    )
    def test_a_form_that_does_not_fit_its_resolution_is_422(self, client: TestClient, body: dict[str, Any]) -> None:
        assert _download(client, **body).status_code == 422

    def test_the_default_is_one_file_per_band_and_the_recipe_says_so(self, client: TestClient) -> None:
        explicit = _download(client, form="per_band")
        with _zip_of(_download(client)) as default, _zip_of(explicit) as named:
            assert default.namelist() == named.namelist()
            assert json.loads(default.read("recipe.json"))["output"]["layout"] == {"form": "per_band"}

    @pytest.mark.parametrize(
        "style", [{}, "viridis", {"band": "visual", "colormap": "nope", "range": [0, 1]}, {"rgb": ["a"], "ranges": None}]
    )
    def test_a_style_this_platform_does_not_draw_is_422(self, client: TestClient, style: Any) -> None:
        assert _download(client, style=style).status_code == 422

    @pytest.mark.parametrize("style_format", ["QML", "xml", "", None, 1])
    def test_a_style_file_this_platform_does_not_write_is_422(self, client: TestClient, style_format: Any) -> None:
        assert _download(client, style_format=style_format).status_code == 422

    def test_the_style_file_is_the_one_asked_for(self, client: TestClient) -> None:
        with _zip_of(_download(client, style_format="sld")) as archive:
            assert "exports/visual_10m.sld" in archive.namelist() and "exports/visual_10m.qml" not in archive.namelist()
        with _zip_of(_download(client, style_format="none")) as archive:
            assert not [n for n in archive.namelist() if n.endswith((".qml", ".sld"))]

    def test_an_asset_of_three_bands_is_a_colour_picture_of_0_to_255_in_qgis(self, client: TestClient) -> None:
        """M5-64 §12.1 point 2: `visual` is drawn as its own picture, whatever style of one band the layer had."""
        style = {"band": "visual", "colormap": None, "range": [10, 200]}
        with _zip_of(_download(client, style=style)) as archive:
            qml = archive.read("exports/visual_10m.qml").decode()
        assert 'type="multibandcolor"' in qml and 'redBand="1"' in qml and 'blueBand="3"' in qml
        assert qml.count("<maxValue>255.0</maxValue>") == 3

    def test_a_source_that_offers_no_raster_to_stack_is_422(self, client: TestClient) -> None:
        response = _download(client, form="per_resolution")
        assert response.status_code == 422


class TestAcceptanceCriteria:
    def test_an_unknown_dataset_is_404(self, client: TestClient) -> None:
        response = _download(client, dataset="no-such-dataset")
        assert response.status_code == 404

    def test_an_unknown_item_is_a_defined_error(self, client: TestClient) -> None:
        response = _download(client, groups=[["NOPE"]])
        assert response.status_code == 404
        assert "NOPE" in response.json()["detail"]

    def test_a_malformed_geometry_is_400(self, client: TestClient) -> None:
        response = _download(client, aoi=BAD_GEOMETRY)
        assert response.status_code == 400

    def test_an_aoi_outside_every_item_is_a_defined_error(self, client: TestClient) -> None:
        response = _download(client, aoi=OUTSIDE_AOI)
        assert response.status_code == 400
        assert "does not touch" in response.json()["detail"]

    def test_more_than_the_item_guard_is_413(self, client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
        """adr/0032 §10.3: 2001 scenes are refused as abuse, before anything is read, and no job is offered."""
        reads: list[object] = []
        monkeypatch.setattr("earthx.api.tiler.open_asset", lambda src_path, **_: reads.append(src_path))
        too_many = download_module.MAX_DOWNLOAD_ITEMS + 1
        response = _download(client, groups=[[f"{ITEM_ID}#{i}" for i in range(too_many)]])
        assert response.status_code == 413
        assert f"{too_many} scenes" in response.json()["detail"]
        assert "X-Export-Job" not in response.headers
        assert reads == []

    def test_an_asset_without_size_metadata_falls_back_to_the_worst_case_and_is_413(
        self, client: TestClient
    ) -> None:
        """`thumbnail` has neither `gsd` nor `raster:bands` on this item (F1/F2): the
        estimate falls back to the conservative worst case M2-06 used for the whole
        request — big enough on its own to trip the 500 MB cap."""
        response = _download(client, assets=["thumbnail"])
        assert response.status_code == 413
        assert "MB" in response.json()["detail"]

    def test_over_the_cap_the_message_never_shrinks_the_request_itself(
        self, client: TestClient
    ) -> None:
        """Otto, 23.09.2026 (M3-18 §10): over the cap is always a refusal, never a
        silent downscale — no zip is ever returned, whatever the message suggests."""
        response = _download(client, assets=["thumbnail"])
        assert response.status_code == 413
        assert response.headers["content-type"] != "application/zip"

    def test_over_the_cap_suggests_no_factor_because_none_is_offered_any_more(self, client: TestClient) -> None:
        """Otto, 03.11.2026 (NM4-75): the refusal names what can be changed, and no resolution factor."""
        response = _download(client, assets=["thumbnail"])
        assert response.status_code == 413
        detail = response.json()["detail"]
        assert "x would fit" not in detail and "coarser resolution in the download dialog" not in detail
        assert "smaller area" in detail and "fewer bands" in detail

    @pytest.mark.parametrize("factor", [2, 3, 4, 10, 0, -1, "2"])
    def test_a_resolution_factor_is_refused_not_ignored(self, client: TestClient, factor: Any) -> None:
        """Gegenprobe: a client that still sends a coarser factor must not get native files without being told."""
        assert _download(client, resolution=factor).status_code == 422

    def test_resolution_one_is_still_accepted_for_clients_that_send_it(self, client: TestClient) -> None:
        response = _download(client, resolution=1)
        assert response.status_code == 200
        with zipfile.ZipFile(BytesIO(response.content)) as archive:
            assert "exports/visual_10m.tif" in archive.namelist()

    def test_native_resolution_names_no_factor_in_filename_or_notice(self, client: TestClient) -> None:
        response = _download(client)
        assert response.status_code == 200
        with zipfile.ZipFile(BytesIO(response.content)) as archive:
            assert "exports/visual_10m.tif" in archive.namelist()
            notice = archive.read("ATTRIBUTION.txt").decode("utf-8")
            assert "Resolution: native" in notice

    def test_a_dataset_without_processing_tier_licence_is_refused(
        self, item: dict[str, Any], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        display_tier = replace(
            SENTINEL_2_L2A,
            license=LicenseInfo(
                spdx_id="CC-BY-4.0",
                name="CC BY 4.0",
                url="https://creativecommons.org/licenses/by/4.0/",
                commercial_use=True,
                distribution=True,
                derivatives=True,
                share_alike=False,
                attribution_required=False,
                tier=LicenseTier.DISPLAY,
                attribution_modified=None,
                attribution_unmodified=None,
                terms=None,
            ),
        )
        registry = DatasetRegistry((display_tier,))

        async def item_source(dataset_id: str, item_id: str) -> dict[str, Any]:
            return item

        @asynccontextmanager
        async def lifespan(app):
            app.state.earthx_item_source = item_source
            yield

        monkeypatch.setattr(
            "earthx.readers.cog.check_url",
            # `**_` swallows the resolver `asset_path` hands on (M2-14): these tests
        # answer from memory whatever the caller would have resolved with.
        lambda url, policy, **_: check_url(url, policy, resolve=lambda host, port: ("93.184.216.34",)),
        )
        monkeypatch.setattr("earthx.api.tiler.open_asset", lambda src_path, **_: FakeReader(src_path))
        app = build_app(registry, lifespan=lifespan)
        with TestClient(app) as test_client:
            response = _download(test_client)
        assert response.status_code == 403

    def test_a_successful_crop_is_a_zip_with_the_notice_file(self, client: TestClient) -> None:
        response = _download(client)
        assert response.status_code == 200
        assert response.headers["content-type"] == "application/zip"
        assert "attachment" in response.headers["content-disposition"]
        with zipfile.ZipFile(BytesIO(response.content)) as archive:
            names = set(archive.namelist())
            assert names == {
                "exports/visual_10m.tif",
                "exports/visual_10m_mask.tif",
                "exports/visual_10m.qml",
                "exports/BANDS.txt",
                "ATTRIBUTION.txt",
                "aoi.geojson",
                "recipe.json",
                "citation.bib",
            }
            notice = archive.read("ATTRIBUTION.txt").decode("utf-8")
            assert "Contains modified Copernicus Sentinel data" in notice

    def test_the_text_files_are_the_ones_of_the_definition_in_its_order(self, client: TestClient) -> None:
        """M4-19a: the crop lays out `TEXT_FILES`, the one definition the job's ZIP, the export and the runner follow."""
        response = _download(client)
        assert response.status_code == 200
        with zipfile.ZipFile(BytesIO(response.content)) as archive:
            assert [name for name in archive.namelist() if name in TEXT_FILES] == list(TEXT_FILES)

    def test_the_methods_text_lies_in_the_recipe_and_in_no_file_of_its_own(self, client: TestClient) -> None:
        response = _download(client)
        with zipfile.ZipFile(BytesIO(response.content)) as archive:
            assert "methods.txt" not in archive.namelist()
            raw = archive.read("recipe.json")
        recipe = json.loads(raw)
        text = recipe["provenance"]["methods"] + "\n"
        assert text == methods_text(raw, dataset=DatasetFacts.of(SENTINEL_2_L2A), acquired_on=date(2026, 7, 24))
        assert "The scenes were acquired on 2026-07-24 (UTC)." in text, "the day of the overpass, not the day of the run"
        assert text.startswith(f"The dataset {SENTINEL_2_L2A.title} (sentinel-2-c1-l2a")
        assert "cropped to the bounding box" in text and "It was cut on the EarthX platform" in text
        assert "Contains modified Copernicus Sentinel data" in text
        assert "https://" not in text and "c1:" not in text

    def test_a_place_search_aoi_names_openstreetmap_in_the_notice_too(self, client: TestClient) -> None:
        """M3-07b, Otto's second local check (26.09.2026): the exact request
        shape `frontend/src/api.ts::downloadCrop` sends for an AOI that came
        from `placeSearch.ts::placeAoi` — properties on the geometry itself,
        never a `Feature`, exactly as `body.aoi: dict[str, Any]` receives it.
        `aoi.geojson` already carried this; this is the route-level proof that
        `ATTRIBUTION.txt` now does too, not just a direct call to
        `build_notice_text` (`TestBuildNoticeText` covers that unit in every
        variant already)."""
        place_search_aoi = {
            **GOOD_AOI,
            "properties": {
                "source": "OpenStreetMap / Nominatim",
                "attribution": "© OpenStreetMap contributors",
                "license": "ODbL-1.0",
            },
        }
        response = _download(client, aoi=place_search_aoi)
        assert response.status_code == 200
        with zipfile.ZipFile(BytesIO(response.content)) as archive:
            notice = archive.read("ATTRIBUTION.txt").decode("utf-8")
        assert "AOI geometry: © OpenStreetMap contributors, ODbL-1.0 (via OpenStreetMap / Nominatim)" in notice

    def test_a_drawn_or_uploaded_aoi_names_nothing_extra_in_the_notice(self, client: TestClient) -> None:
        """The default request shape (`GOOD_AOI`, no `properties`) — a drawn or
        uploaded AOI, both before and after M3-07b."""
        response = _download(client)
        assert response.status_code == 200
        with zipfile.ZipFile(BytesIO(response.content)) as archive:
            notice = archive.read("ATTRIBUTION.txt").decode("utf-8")
        assert "AOI geometry" not in notice

    def test_two_groups_with_a_place_search_aoi_still_name_openstreetmap_once(
        self, client: TestClient
    ) -> None:
        """M3-17's multi-group path (`additional_groups`) writes the notice the
        same way the single-group path does — a second way through
        `build_download_zip` that could, in principle, have forwarded a
        different (or no) `aoi_geometry` to `build_notice_text`."""
        place_search_aoi = {
            **GOOD_AOI,
            "properties": {"attribution": "© OpenStreetMap contributors", "license": "ODbL-1.0"},
        }
        response = _download(client, groups=[[ITEM_ID], [f"{ITEM_ID}#2"]], aoi=place_search_aoi)
        assert response.status_code == 200
        with zipfile.ZipFile(BytesIO(response.content)) as archive:
            notice = archive.read("ATTRIBUTION.txt").decode("utf-8")
        assert "AOI geometry: © OpenStreetMap contributors, ODbL-1.0" in notice

    def test_two_groups_land_in_separate_folders_of_the_same_zip(self, client: TestClient) -> None:
        """P19: separate groups as separate files, together in one ZIP (M3-17)."""
        response = _download(client, groups=[[ITEM_ID], [f"{ITEM_ID}#2"]])
        assert response.status_code == 200
        with zipfile.ZipFile(BytesIO(response.content)) as archive:
            names = set(archive.namelist())
            assert names == {
                "exports/group-01/visual_10m.tif",
                "exports/group-01/visual_10m_mask.tif",
                "exports/group-01/visual_10m.qml",
                "exports/group-02/visual_10m.tif",
                "exports/group-02/visual_10m_mask.tif",
                "exports/group-02/visual_10m.qml",
                "exports/BANDS.txt",
                "ATTRIBUTION.txt",
                "aoi.geojson",
                "recipe.json",
                "citation.bib",
            }
            notice = archive.read("ATTRIBUTION.txt").decode("utf-8")
            assert f"Group 1 (exports/group-01/): {ITEM_ID}" in notice
            assert f"Group 2 (exports/group-02/): {ITEM_ID}#2" in notice

    def test_a_single_group_stays_the_flat_layout_from_before_m3_17(self, client: TestClient) -> None:
        response = _download(client, groups=[[ITEM_ID]])
        assert response.status_code == 200
        with zipfile.ZipFile(BytesIO(response.content)) as archive:
            assert set(archive.namelist()) == {
                "exports/visual_10m.tif",
                "exports/visual_10m_mask.tif",
                "exports/visual_10m.qml",
                "exports/BANDS.txt",
                "ATTRIBUTION.txt",
                "aoi.geojson",
                "recipe.json",
                "citation.bib",
            }

    def test_a_group_that_misses_the_aoi_is_dropped_the_others_still_download(
        self, client: TestClient
    ) -> None:
        """M3-17 plan §5: a group is dropped, not a failure, as long as another survives."""
        response = _download(client, groups=[[ITEM_ID], [f"{ITEM_ID}~outside"]])
        assert response.status_code == 200
        with zipfile.ZipFile(BytesIO(response.content)) as archive:
            # One surviving group: the flat layout, not a `group-01/` folder.
            assert set(archive.namelist()) == {
                "exports/visual_10m.tif",
                "exports/visual_10m_mask.tif",
                "exports/visual_10m.qml",
                "exports/BANDS.txt",
                "ATTRIBUTION.txt",
                "aoi.geojson",
                "recipe.json",
                "citation.bib",
            }
            notice = archive.read("ATTRIBUTION.txt").decode("utf-8")
            assert f"Not covered by the AOI, left out: {ITEM_ID}~outside" in notice
        # Review finding 1: the dropped group must be visible before the file
        # is even opened, not only inside ATTRIBUTION.txt — a header the
        # dialog can read straight off the response.
        assert response.headers["X-Total-Groups"] == "2"
        assert response.headers["X-Skipped-Groups"] == "1"

    def test_a_successful_download_with_no_dropped_group_names_zero_skipped(
        self, client: TestClient
    ) -> None:
        response = _download(client, groups=[[ITEM_ID], [f"{ITEM_ID}#2"]])
        assert response.status_code == 200
        assert response.headers["X-Total-Groups"] == "2"
        assert response.headers["X-Skipped-Groups"] == "0"

    def test_every_group_missing_the_aoi_is_the_same_400_as_a_single_group_always_was(
        self, client: TestClient
    ) -> None:
        response = _download(client, groups=[[f"{ITEM_ID}~outside"]])
        assert response.status_code == 400
        assert "does not touch" in response.json()["detail"]

    def test_a_language_field_in_the_body_is_ignored_the_notice_stays_english(
        self, client: TestClient
    ) -> None:
        """Otto, 22.09.2026: the route offers no language choice at all."""
        response = _download(client, language="de")
        assert response.status_code == 200
        with zipfile.ZipFile(BytesIO(response.content)) as archive:
            notice = archive.read("ATTRIBUTION.txt").decode("utf-8")
        notice_en = SENTINEL_2_L2A.license.terms.notice["en"].format(
            terms_url=SENTINEL_2_L2A.license.terms.url
        )
        assert notice_en in notice

    def test_the_same_asset_asked_for_twice_is_one_file(self, client: TestClient) -> None:
        """`assets` is a caller's list and may repeat a key. Without deduplication the
        archive got two entries of the same name — legal in a ZIP, and untangleable by
        nobody (M2-10 review)."""
        response = _download(client, assets=["visual", "visual"])

        assert response.status_code == 200
        with zipfile.ZipFile(BytesIO(response.content)) as archive:
            assert archive.namelist().count("exports/visual_10m.tif") == 1
            assert archive.namelist().count("exports/visual_10m_mask.tif") == 1

    def test_an_empty_group_list_group_or_asset_list_is_a_validation_error(self, client: TestClient) -> None:
        assert _download(client, groups=[]).status_code == 422
        assert _download(client, groups=[[]]).status_code == 422
        assert _download(client, groups=[[ITEM_ID], []]).status_code == 422
        assert _download(client, assets=[]).status_code == 422

    def test_the_same_item_named_in_two_groups_is_a_validation_error(self, client: TestClient) -> None:
        """M3-17 plan §5: an item cannot belong to two merged files at once."""
        response = _download(client, groups=[[ITEM_ID], [ITEM_ID]])
        assert response.status_code == 422

    def test_no_aoi_coordinate_reaches_the_log(
        self, client: TestClient, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.INFO, logger="earthx.api.tiler"):
            response = _download(client)
        assert response.status_code == 200
        logged = "\n".join(record.getMessage() for record in caplog.records)
        for coordinate in ("7.1", "7.2", "46.1", "46.2"):
            assert coordinate not in logged

    def test_the_access_log_line_carries_no_aoi_and_a_request_id(
        self, client: TestClient, access_log_lines: list[str]
    ) -> None:
        """M3-16: `build_app` wires `RequestIdMiddleware` in — this is the one access-log
        line the process writes for this request, method/path/status/duration only.
        The AOI travels in the POST body (M2-06), which this line never reads either way.
        """
        response = _download(client)
        assert response.status_code == 200
        assert access_log_lines
        for line in access_log_lines:
            payload = json.loads(line)
            # Checked on the deserialised path, not the raw line: `duration_ms` is an
            # arbitrary float and can coincidentally contain a short digit sequence
            # like "7.1" — the field that could ever carry an AOI is `path`, and the
            # exact key set proves no further field (an `aoi`/`bbox` extra) ever joined it.
            for coordinate in ("7.1", "7.2", "46.1", "46.2"):
                assert coordinate not in payload["path"]
            assert set(payload) == {
                "timestamp",
                "level",
                "logger",
                "message",
                "request_id",
                "method",
                "path",
                "status",
                "duration_ms",
            }
            assert payload["request_id"]
            assert payload["method"] == "POST"
            assert payload["status"] == 200
            assert isinstance(payload["duration_ms"], int | float)

    def test_a_second_large_download_is_refused_with_503_and_retry_after(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """F10a (M3-18 §10): the process allows only one download near/above
        `LARGE_DOWNLOAD_THRESHOLD_BYTES` at a time — a second one gets a 503 with
        `Retry-After`, never queued and never silently downscaled."""

        class _AlreadyRunning:
            def locked(self) -> bool:
                return True

        monkeypatch.setattr("earthx.api.tiler.LARGE_DOWNLOAD_THRESHOLD_BYTES", 0)
        monkeypatch.setattr("earthx.api.tiler._LARGE_DOWNLOAD_LOCK", _AlreadyRunning())

        response = _download(client)
        assert response.status_code == 503
        assert response.headers["retry-after"] == "30"
        assert "another large download is running" in response.json()["detail"]

    def test_a_small_download_is_never_refused_by_the_concurrency_gate(
        self, client: TestClient
    ) -> None:
        """The concurrency gate only applies once the process-wide lock is
        actually held — an ordinary small request always goes through."""
        response = _download(client)
        assert response.status_code == 200

    def test_a_genuine_read_failure_is_502_with_the_source_message(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Otto, 23.09.2026 (PR #86 review, bug A): only `RasterioIOError` — GDAL
        genuinely could not get bytes from the source — earns this message."""
        monkeypatch.setattr(
            "earthx.api.tiler.open_asset", lambda src_path, **_: SourceReadFailureReader(src_path)
        )
        response = _download(client)
        assert response.status_code == 502
        assert response.json()["detail"] == "the asset could not be read from the source"

    def test_an_internal_bug_is_500_not_mislabelled_as_a_read_failure(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        """The exact bug A this route used to have: a `RasterioError` that has
        nothing to do with the source being unreachable (a bad transform, a block
        size, an array shape — the kind of mistake our own COG-writing code can
        make) was relabelled "could not be read from the source", hiding a code
        bug behind the message a real upstream failure gets. It must come back as
        a 500 with a different message, and the real exception must reach the
        tiler's own log — `build_app`'s `_rasterio_error` handler, not the route's
        local `except`, is what has to catch it now."""
        monkeypatch.setattr(
            "earthx.api.tiler.open_asset", lambda src_path, **_: InternalBugReader(src_path)
        )
        with caplog.at_level(logging.ERROR, logger="earthx.api.tiler"):
            response = _download(client)
        assert response.status_code == 500
        assert response.json()["detail"] != "the asset could not be read from the source"
        assert response.json()["detail"] == "the asset could not be processed"
        logged = "\n".join(record.getMessage() for record in caplog.records)
        assert "could not be processed" in logged
        assert any(record.exc_info for record in caplog.records), (
            "the real exception must reach the log, not just the generic message"
        )


class TestAFileThatDoesNotReadBack:
    """M3-22, F1: every generated file is read back before delivery; a failed
    check writes the crop once more, a second failure is a 500 with the request
    id — never a file nobody could open."""

    def test_one_failed_check_is_retried_and_the_download_succeeds(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        real_verify = download_module._verify_asset_crop
        calls = []

        def fails_once(crop: Any) -> None:
            calls.append(crop)
            if len(calls) == 1:
                raise download_module.CorruptOutput("simulated: a tile does not decode")
            real_verify(crop)

        monkeypatch.setattr(download_module, "_verify_asset_crop", fails_once)
        with caplog.at_level(logging.WARNING):
            response = _download(client)
        assert response.status_code == 200
        assert len(calls) == 2
        with zipfile.ZipFile(BytesIO(response.content)) as archive:
            assert archive.testzip() is None
            assert "exports/visual_10m.tif" in archive.namelist()
        warnings_logged = [record for record in caplog.records if record.levelno == logging.WARNING]
        assert len(warnings_logged) == 1
        assert "once more" in warnings_logged[0].getMessage()
        # No AOI in the log (M3-16): none of the request's coordinates.
        assert "46.1" not in warnings_logged[0].getMessage()
        assert "7.1" not in warnings_logged[0].getMessage()

    def test_two_failed_checks_are_a_500_with_the_request_id(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        def always_fails(crop: Any) -> None:
            raise download_module.CorruptOutput("simulated: a tile does not decode")

        monkeypatch.setattr(download_module, "_verify_asset_crop", always_fails)
        with caplog.at_level(logging.ERROR, logger="earthx.api.tiler"):
            response = client.post(
                f"/collections/{DATASET}/download",
                json={"groups": [[ITEM_ID]], "assets": ["visual"], "aoi": GOOD_AOI},
                headers={"x-request-id": REQUEST_ID},
            )
        assert response.status_code == 500
        assert response.headers["x-request-id"] == REQUEST_ID
        detail = response.json()["detail"]
        assert detail.startswith("a generated file did not pass verification")
        assert REQUEST_ID in detail
        assert "could not be read from the source" not in detail
        assert any(record.exc_info for record in caplog.records)


def _zip_of(response: Any) -> zipfile.ZipFile:
    assert response.status_code == 200
    return zipfile.ZipFile(BytesIO(response.content))


class TestRecipeAndCitation:
    """adr/0014 §10 (M4-14): the crop's ZIP carries ``recipe.json`` and ``citation.bib``."""

    def test_recipe_json_describes_the_crop_with_no_steps(self, client: TestClient) -> None:
        with _zip_of(_download(client)) as archive:
            recipe = json.loads(archive.read("recipe.json"))
        assert recipe["steps"] == []
        assert recipe["output"] == {
            "kind": "crop",
            "format": "cog",
            "resolution_factor": 1,
            "extent": "bbox(aoi ∩ footprints)",
            "mask": "file",
            "layout": {"form": "per_band"},
        }
        assert recipe["aoi"] == GOOD_AOI
        assert recipe["inputs"][0]["dataset"] == DATASET
        assert recipe["inputs"][0]["groups"] == [[ITEM_ID]]
        assert recipe["inputs"][0]["assets"] == ["visual"]
        assert recipe["provenance"]["kind"] == "sync-download"
        assert recipe["provenance"]["execution"] == "cloud"

    def test_recipe_json_has_neither_hash_nor_identifier(self, client: TestClient) -> None:
        """A crop is not stored (D3), so it has no ``recipe_id``; the hash stays internal (§10.1)."""
        with _zip_of(_download(client)) as archive:
            text = archive.read("recipe.json").decode("utf-8")
        assert "recipe_id" not in text
        assert "c1:" not in text

    def test_recipe_json_has_the_native_factor_the_field_stays_for_old_recipes(self, client: TestClient) -> None:
        with _zip_of(_download(client)) as archive:
            recipe = json.loads(archive.read("recipe.json"))
        assert recipe["output"]["resolution_factor"] == 1

    def test_recipe_json_holds_the_aoi_without_a_place_search_provenance(self, client: TestClient) -> None:
        """The recipe model forbids ``properties``; the notice and ``aoi.geojson`` keep them."""
        place_search_aoi = {**GOOD_AOI, "properties": {"attribution": "© OpenStreetMap contributors"}}
        with _zip_of(_download(client, aoi=place_search_aoi)) as archive:
            recipe = json.loads(archive.read("recipe.json"))
            assert json.loads(archive.read("aoi.geojson"))["properties"]["attribution"]
        assert recipe["aoi"] == GOOD_AOI

    def test_several_groups_make_one_recipe_at_the_root(self, client: TestClient) -> None:
        with _zip_of(_download(client, groups=[[ITEM_ID], [f"{ITEM_ID}#2"]])) as archive:
            names = archive.namelist()
            recipe = json.loads(archive.read("recipe.json"))
        assert names.count("recipe.json") == 1
        assert names.count("citation.bib") == 1
        assert recipe["inputs"][0]["groups"] == [[ITEM_ID], [f"{ITEM_ID}#2"]]

    def test_a_dropped_group_is_not_in_the_recipe(self, client: TestClient) -> None:
        """The recipe says what was read, as the notice says what was left out."""
        with _zip_of(_download(client, groups=[[ITEM_ID], [f"{ITEM_ID}~outside"]])) as archive:
            recipe = json.loads(archive.read("recipe.json"))
        assert recipe["inputs"][0]["groups"] == [[ITEM_ID]]

    def test_an_asset_listed_twice_is_one_asset_in_the_recipe(self, client: TestClient) -> None:
        with _zip_of(_download(client, assets=["visual", "visual"])) as archive:
            recipe = json.loads(archive.read("recipe.json"))
        assert recipe["inputs"][0]["assets"] == ["visual"]

    def test_citation_bib_is_the_datasets_misc_entry(self, client: TestClient) -> None:
        with _zip_of(_download(client)) as archive:
            bib = archive.read("citation.bib").decode("utf-8")
        assert bib.startswith(f"@misc{{{DATASET},\n")
        assert "doi     = {10.5270/S2_-742ikth}" in bib
        assert "url     = {https://doi.org/10.5270/S2_-742ikth}" in bib
        assert "Contains modified Copernicus Sentinel data" in bib

    def test_a_dataset_without_a_doi_cites_its_citation_text(
        self, item: dict[str, Any], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        config = replace(SENTINEL_2_L2A, doi=None, citation="Test publisher (2026): Test dataset, version 1.")
        for test_client in _client_for(DatasetRegistry((config,)), item, monkeypatch):
            with _zip_of(_download(test_client)) as archive:
                bib = archive.read("citation.bib").decode("utf-8")
        assert "doi " not in bib
        assert "url " not in bib
        assert "Test publisher (2026): Test dataset, version 1." in bib

    @pytest.mark.parametrize(("stage", "status"), [("hosts", 400), ("version", 502)])
    def test_a_foreign_host_or_a_vanished_input_stops_the_download(
        self,
        client: TestClient,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
        stage: str,
        status: int,
    ) -> None:
        """Otto, 07.10.2026: these two causes are refused, not delivered without the recipe."""

        def refuse(*_args: Any, **_kwargs: Any) -> bytes:
            raise OrderRefused(status, f"refused at {stage}", stage)  # type: ignore[arg-type]

        monkeypatch.setattr("earthx.api.intake.crop_recipe_json", refuse)
        with caplog.at_level(logging.WARNING, logger="earthx.api.tiler"):
            response = _download(client)
        assert response.status_code == status
        assert response.headers["content-type"] != "application/zip"
        refusals = [record for record in caplog.records if record.getMessage() == "crop recipe refused"]
        assert [record.stage for record in refusals] == [stage]
        assert "7.1" not in caplog.text

    @pytest.mark.parametrize("stage", ["bands", "recipe", "resolve"])
    def test_any_other_recipe_failure_delivers_the_zip_without_recipe_json(
        self,
        client: TestClient,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
        stage: str,
    ) -> None:
        def refuse(*_args: Any, **_kwargs: Any) -> bytes:
            raise OrderRefused(502, "an item at 7.1,46.1 is odd", stage)  # type: ignore[arg-type]

        monkeypatch.setattr("earthx.api.intake.crop_recipe_json", refuse)
        with caplog.at_level(logging.WARNING, logger="earthx.api.tiler"):
            response = _download(client)
        with _zip_of(response) as archive:
            names = set(archive.namelist())
            notice = archive.read("ATTRIBUTION.txt").decode("utf-8")
        assert "recipe.json" not in names
        assert {"exports/visual_10m.tif", "exports/visual_10m_mask.tif", "aoi.geojson", "citation.bib"} <= names
        assert f"recipe.json is not included: the recipe could not be built from the source's item metadata (cause: {stage})." in notice
        # Not in the "Generated:" line: its timestamp holds "7.1" by chance (…14:25:17.100083Z).
        assert "7.1" not in _without_generated(notice)
        omitted = [record for record in caplog.records if record.getMessage() == "crop recipe omitted"]
        assert [record.stage for record in omitted] == [stage]
        assert "7.1" not in caplog.text

    def test_an_item_whose_bands_are_described_in_a_form_nobody_reads_costs_only_the_recipe(
        self, item: dict[str, Any], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The real path, no patch: `raster:bands` that is no list is refused at stage `bands`."""
        odd = {**item, "assets": {**item["assets"], "visual": {**item["assets"]["visual"], "raster:bands": "garbage"}}}
        for test_client in _client_for(REGISTRY, odd, monkeypatch):
            response = _download(test_client)
            if response.status_code != 200:
                pytest.skip(f"the crop planning itself refuses this item first ({response.status_code})")
            with _zip_of(response) as archive:
                assert "recipe.json" not in archive.namelist()
                assert "(cause: bands)" in archive.read("ATTRIBUTION.txt").decode("utf-8")

    def test_a_zip_with_its_recipe_says_nothing_about_a_missing_one(self, client: TestClient) -> None:
        with _zip_of(_download(client)) as archive:
            assert "is not included" not in archive.read("ATTRIBUTION.txt").decode("utf-8")


class TestOverTheCapAnExportJob:
    """M4-11 K5: a crop over 500 MB says whether the same selection fits an export job."""

    @staticmethod
    def _native_total(item: dict[str, Any]) -> int:
        aoi = download_module.parse_aoi_geometry(GOOD_AOI)
        region = download_module.compute_crop_region([item], aoi)
        return sum(output.total_bytes for output in download_module.plan_outputs([item], ["visual"], region))

    @staticmethod
    def _caps(monkeypatch: pytest.MonkeyPatch, crop: int, job: int) -> None:
        monkeypatch.setattr(
            "earthx.api.tiler.check_output_size_cap",
            lambda planned: download_module.check_output_size_cap(planned, max_bytes=crop),
        )
        monkeypatch.setattr("earthx.api.tiler.MAX_JOB_BYTES", job)

    def test_exactly_at_the_cap_the_crop_runs(
        self, client: TestClient, item: dict[str, Any], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        total = self._native_total(item)
        self._caps(monkeypatch, crop=total, job=10 * total)
        response = _download(client)
        assert response.status_code == 200
        assert "X-Export-Job" not in response.headers

    def test_one_byte_over_it_is_a_413_that_offers_the_job(
        self, client: TestClient, item: dict[str, Any], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        total = self._native_total(item)
        self._caps(monkeypatch, crop=total - 1, job=total)
        response = _download(client)
        assert response.status_code == 413
        assert response.headers["X-Export-Job"] == "available"

    def test_over_the_jobs_cap_too_no_job_is_offered_and_the_header_says_why(
        self, client: TestClient, item: dict[str, Any], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """M4-11b K9: native resolution and COG, but over the job's cap: ``too-large``, not silence."""
        total = self._native_total(item)
        self._caps(monkeypatch, crop=total - 1, job=total - 1)
        response = _download(client)
        assert response.status_code == 413
        assert response.headers["X-Export-Job"] == "too-large"

    def test_the_header_is_one_of_two_words_and_names_no_size(
        self, client: TestClient, item: dict[str, Any], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        total = self._native_total(item)
        for job in (total, total - 1):
            self._caps(monkeypatch, crop=total - 1, job=job)
            value = _download(client).headers["X-Export-Job"]
            assert value in {"available", "too-large"}

    def test_too_many_scenes_is_offered_no_job(self, client: TestClient) -> None:
        response = _download(client, groups=[[f"{ITEM_ID}#{i}" for i in range(download_module.MAX_DOWNLOAD_ITEMS + 1)]])
        assert response.status_code == 413
        assert "X-Export-Job" not in response.headers

    def test_a_zarr_dataset_is_offered_no_job(self, client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
        """F6: the export job reads COG only; the crop route is asked with a Zarr entry in its place."""
        zarr = SYNTHETIC_ZARR.zarr

        class AsZarr:
            def __getattr__(self, name: str) -> Any:
                return zarr if name == "zarr" else getattr(SENTINEL_2_L2A, name)

        monkeypatch.setattr("earthx.api.tiler._dataset_config", lambda state, dataset: AsZarr())
        self._caps(monkeypatch, crop=1, job=10**12)
        response = _download(client)
        assert response.status_code == 413
        assert "X-Export-Job" not in response.headers


class TestTheDurationOfACrop:
    """adr/0032 §10.3 (F13): the estimated duration decides, not a count of 25 scenes."""

    @staticmethod
    def _reads(monkeypatch: pytest.MonkeyPatch) -> list[object]:
        reads: list[object] = []
        monkeypatch.setattr("earthx.api.tiler.open_asset", lambda src_path, **_: reads.append(src_path))
        return reads

    @staticmethod
    def _scenes(count: int) -> list[list[str]]:
        return [[f"{ITEM_ID}#{i}" for i in range(count)]]

    @pytest.mark.parametrize("count", [26, 40])
    def test_more_than_the_old_25_scenes_run_when_the_estimate_is_cheap(self, client: TestClient, count: int) -> None:
        assert _download(client, groups=self._scenes(count)).status_code == 200

    def test_a_few_hundred_scenes_pass_the_guard_and_meet_the_duration(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """300 scenes are no refusal of their own: only the estimate, here raised, may stop them."""
        monkeypatch.setattr("earthx.api.tiler.MAX_CROP_SECONDS", 10_000.0)
        assert _download(client, groups=self._scenes(300)).status_code == 200
        monkeypatch.setattr("earthx.api.tiler.MAX_CROP_SECONDS", 60.0)
        refused = _download(client, groups=self._scenes(300))
        assert refused.status_code == 413
        assert "scenes" not in refused.json()["detail"]
        assert "Run it as a job" in refused.json()["detail"]

    def test_an_estimate_over_60_seconds_is_413_with_the_job_offer_and_reads_nothing(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        reads = self._reads(monkeypatch)
        response = _download(client, groups=self._scenes(61))
        assert response.status_code == 413
        detail = response.json()["detail"]
        assert "about 6" in detail and "at most 60 s run here" in detail and detail.endswith("Run it as a job.")
        assert response.headers["X-Export-Job"] == "available"
        assert reads == []

    def test_the_estimate_counts_scenes_times_assets(self, client: TestClient) -> None:
        """31 scenes of one asset are 31 s; of two assets 62 s."""
        assert _download(client, groups=self._scenes(31), assets=["visual"]).status_code == 200
        response = _download(client, groups=self._scenes(31), assets=["visual", "red"])
        assert response.status_code == 413
        assert "Run it as a job" in response.json()["detail"]

    def test_the_estimate_is_the_plan_s_cost_per_asset_plus_per_megabyte(self) -> None:
        from earthx.processing.plan import SECONDS_PER_ASSET, SECONDS_PER_INPUT_MB

        assert estimated_crop_seconds(10, 0) == 10 * SECONDS_PER_ASSET
        assert estimated_crop_seconds(0, 100_000_000) == pytest.approx(100 * SECONDS_PER_INPUT_MB)

    def test_a_zarr_dataset_over_the_duration_is_offered_no_job(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        zarr = SYNTHETIC_ZARR.zarr

        class AsZarr:
            def __getattr__(self, name: str) -> Any:
                return zarr if name == "zarr" else getattr(SENTINEL_2_L2A, name)

        monkeypatch.setattr("earthx.api.tiler._dataset_config", lambda state, dataset: AsZarr())
        monkeypatch.setattr("earthx.api.tiler.MAX_CROP_SECONDS", 0.5)
        response = _download(client)
        assert response.status_code == 413
        assert "X-Export-Job" not in response.headers
        # No job reads Zarr (F6): the refusal does not send anyone to one.
        assert "job" not in response.json()["detail"] and "smaller area" in response.json()["detail"]

    def test_over_the_jobs_size_too_the_header_says_too_large(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr("earthx.api.tiler.MAX_CROP_SECONDS", 0.5)
        monkeypatch.setattr("earthx.api.tiler.MAX_JOB_BYTES", 1)
        response = _download(client)
        assert response.status_code == 413
        assert response.headers["X-Export-Job"] == "too-large"

    def test_the_size_refusal_comes_before_the_duration_refusal(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Over both: the message is the size one, as it always was."""
        monkeypatch.setattr("earthx.api.tiler.MAX_CROP_SECONDS", 0.5)
        response = _download(client, assets=["thumbnail"])
        assert response.status_code == 413
        detail = response.json()["detail"]
        assert "MB" in detail and "Run it as a job" not in detail


class TestTheYearOfTheAttribution:
    """NM4-01: the crop's files name the year the scenes were acquired in, not the year of the download."""

    MODIFIED = "Contains modified Copernicus Sentinel data"

    @staticmethod
    @contextmanager
    def serving(item: dict[str, Any], monkeypatch: pytest.MonkeyPatch, **properties: Any) -> Iterator[TestClient]:
        changed = {**item, "properties": {**item["properties"], **properties}}
        yield from _client_for(REGISTRY, changed, monkeypatch)

    def test_a_scene_of_2025_gives_2025_in_the_notice_the_citation_and_the_recipe(
        self, item: dict[str, Any], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        with self.serving(item, monkeypatch, datetime="2025-07-29T10:15:00Z") as served:
            with _zip_of(_download(served)) as archive:
                notice = archive.read("ATTRIBUTION.txt").decode("utf-8")
                bib = archive.read("citation.bib").decode("utf-8")
                recipe = json.loads(archive.read("recipe.json"))
        assert f"{self.MODIFIED} 2025" in notice
        assert f"{self.MODIFIED} 2025" in bib
        assert recipe["provenance"]["attribution"] == [f"{self.MODIFIED} 2025"]

    def test_scenes_of_two_years_give_the_span_in_all_three(
        self, item: dict[str, Any], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        span = f"{self.MODIFIED} 2024\N{EN DASH}2025"

        async def source(dataset_id: str, item_id: str) -> dict[str, Any]:
            year = "2024-12-30" if item_id == ITEM_ID else "2025-01-02"
            return {**item, "id": item_id, "properties": {"datetime": f"{year}T10:00:00Z"}}

        monkeypatch.setattr("earthx.readers.cog.check_url", lambda url, policy, **_: check_url(url, policy, resolve=lambda host, port: ("93.184.216.34",)))
        monkeypatch.setattr("earthx.api.tiler.open_asset", lambda src_path, **_: FakeReader(src_path))

        @asynccontextmanager
        async def lifespan(app):
            app.state.earthx_item_source = source
            yield

        with TestClient(build_app(REGISTRY, lifespan=lifespan)) as served:
            with _zip_of(_download(served, groups=[[ITEM_ID], [f"{ITEM_ID}#2"]])) as archive:
                assert span in archive.read("ATTRIBUTION.txt").decode("utf-8")
                assert span in archive.read("citation.bib").decode("utf-8")
                assert json.loads(archive.read("recipe.json"))["provenance"]["attribution"] == [span]

    def test_a_scene_without_a_date_is_refused_before_anything_is_read(
        self, item: dict[str, Any], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        undated = {**item, "properties": {}}
        with self.serving(undated, monkeypatch) as served:
            response = _download(served)
        assert response.status_code == 422
        assert "acquisition date" in response.json()["detail"] and ITEM_ID not in response.json()["detail"]

    def test_a_dataset_whose_attribution_names_no_year_needs_no_date(
        self, item: dict[str, Any], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The DEM's wording is fixed by its licence, with the years of its production in it."""
        dem = REGISTRY.get("cop-dem-glo-30")
        (host,) = dem.source.asset_hosts
        asset = {"href": f"https://{host}/tile.tif", "type": "image/tiff; application=geotiff", "gsd": 30}
        undated = {**item, "properties": {}, "assets": {"data": asset}}
        registry = DatasetRegistry((dem,))
        for generated in _client_for(registry, undated, monkeypatch):
            response = _download(generated, dataset=dem.dataset_id, assets=["data"])
            assert response.status_code == 200, response.text
            with _zip_of(response) as archive:
                assert "2010-2014" in archive.read("ATTRIBUTION.txt").decode("utf-8")


def _without_generated(notice: str) -> str:
    """The notice without its "Generated:" line, whose timestamp a digit marker can match by chance."""
    return "\n".join(line for line in notice.splitlines() if not line.startswith("Generated: "))


def test_the_search_without_the_timestamp_still_finds_a_real_coordinate() -> None:
    notice = "Sentinel-2 L2A\n\nItems: at 7.1,46.1\n\nGenerated: 2026-10-10T14:25:17.100083Z\n"
    assert "7.1" in _without_generated(notice)
    assert "7.1" not in _without_generated("Sentinel-2 L2A\n\nGenerated: 2026-10-10T14:25:17.100083Z\n")


class _DatasetReader:
    """A reader with a raster dataset of its own, as rio-tiler's ``Reader`` has one (M5-69)."""

    def __init__(self, dataset: Any) -> None:
        self.dataset = dataset

    def __enter__(self) -> "_DatasetReader":
        return self

    def __exit__(self, *exc: object) -> bool:
        return False


class TestThePixelOfAPoint:
    """M5-69: the outline of the pixel a point AOI cuts out, for the view on the map; the point only in the body."""

    POINT = {"type": "Point", "coordinates": [7.5, 46.5]}

    @pytest.fixture
    def grid(self, client: TestClient, monkeypatch: pytest.MonkeyPatch) -> Iterator[Any]:
        from pyproj import Transformer
        from rasterio.io import MemoryFile
        from rasterio.transform import from_origin

        x, y = Transformer.from_crs("EPSG:4326", "EPSG:32632", always_xy=True).transform(7.5, 46.5)
        left, top = (x // 10) * 10 - 500, (y // 10) * 10 + 500
        profile = {"driver": "GTiff", "dtype": "uint8", "count": 1, "width": 100, "height": 100, "crs": "EPSG:32632",
                   "transform": from_origin(left, top, 10, 10)}  # fmt: skip
        with MemoryFile() as memory:
            with memory.open(**profile) as dataset:
                dataset.write(np.ones((1, 100, 100), dtype="uint8"))
            with memory.open() as dataset:
                monkeypatch.setattr("earthx.api.tiler.open_asset", lambda src_path, **_: _DatasetReader(dataset))
                yield (x // 10) * 10, (y // 10) * 10

    def test_each_group_gets_the_outline_of_its_pixel(self, client: TestClient, grid: Any) -> None:
        response = client.post(
            f"/collections/{DATASET}/pixel",
            json={"point": self.POINT, "groups": [[ITEM_ID], [f"{ITEM_ID}~outside#1"]], "assets": ["red", "visual"]},
        )
        assert response.status_code == 200, response.text
        pixel, beside = response.json()["pixels"]
        assert beside is None  # no scene of the group holds the point
        from rasterio.warp import transform_geom
        from shapely.geometry import shape

        on_the_ground = shape(transform_geom("EPSG:4326", "EPSG:32632", pixel))
        left, bottom = grid
        assert on_the_ground.bounds == pytest.approx((left, bottom, left + 10, bottom + 10), abs=1e-3)

    @pytest.mark.parametrize(
        "body",
        [
            {"point": GOOD_AOI, "groups": [[ITEM_ID]], "assets": ["red"]},
            {"point": {"type": "Point", "coordinates": [7.5, 96.5]}, "groups": [[ITEM_ID]], "assets": ["red"]},
            {"point": {"type": "Point", "coordinates": []}, "groups": [[ITEM_ID]], "assets": ["red"]},
        ],
    )
    def test_anything_but_a_point_on_the_globe_is_400(self, client: TestClient, body: dict) -> None:
        assert client.post(f"/collections/{DATASET}/pixel", json=body).status_code == 400

    @pytest.mark.parametrize(
        "body",
        [
            {"point": POINT, "groups": [], "assets": ["red"]},
            {"point": POINT, "groups": [[]], "assets": ["red"]},
            {"point": POINT, "groups": [[ITEM_ID, ITEM_ID]], "assets": ["red"]},
            {"point": POINT, "groups": [[ITEM_ID]], "assets": []},
            {"point": POINT, "groups": [[ITEM_ID]], "assets": ["red"], "aoi": POINT},
        ],
    )
    def test_a_malformed_request_is_422(self, client: TestClient, body: dict) -> None:
        assert client.post(f"/collections/{DATASET}/pixel", json=body).status_code == 422

    def test_an_unknown_dataset_or_item_is_404(self, client: TestClient) -> None:
        body = {"point": self.POINT, "groups": [[ITEM_ID]], "assets": ["red"]}
        assert client.post("/collections/no-such-dataset/pixel", json=body).status_code == 404
        assert client.post(f"/collections/{DATASET}/pixel", json={**body, "groups": [["NOPE"]]}).status_code == 404

    def test_an_asset_no_scene_has_gives_no_outline(self, client: TestClient, grid: Any) -> None:
        body = {"point": self.POINT, "groups": [[ITEM_ID]], "assets": ["no-such-asset"]}
        assert client.post(f"/collections/{DATASET}/pixel", json=body).json() == {"pixels": [None]}

    def test_the_point_is_not_logged(self, client: TestClient, grid: Any, caplog: pytest.LogCaptureFixture) -> None:
        with caplog.at_level(logging.DEBUG):
            client.post(f"/collections/{DATASET}/pixel", json={"point": self.POINT, "groups": [[ITEM_ID]], "assets": ["red"]})
        assert "46.5" not in caplog.text and "7.5," not in caplog.text
