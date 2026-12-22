"""A file placed by ground control points lies the same in tile, job and runner, and only where the registry says so.

DS-04a (adr/0018 F1): the registry names ``gcp_tps``, :class:`~earthx.readers.cog.CogReader` reads the file through a
thin-plate spline, and every path reads that one grid. The synthetic file (`mini_gcp`) bends too much for an affine fit,
so a test that passes with the spline would fail with rio-tiler's own placing.
"""

from __future__ import annotations

import json
import logging
import warnings
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from typing import Any

import morecantile
import numpy
import pytest
import rasterio
from rasterio import transform as rio_transform
from rasterio.enums import Resampling
from rasterio.errors import NotGeoreferencedWarning
from rasterio.vrt import WarpedVRT
from rasterio.warp import transform as warp_points

from earthx.access.radar import gcp_key
from earthx.catalog.registry import ConfigError, DataFormat, Georeferencing
from earthx.processing import failure_kind, run
from earthx.processing.operators import REGISTRY as OPERATORS
from earthx.processing.recipe import ResolvedAssetModel, recipe_from_data, recipe_hash
from earthx.readers import GeoreferenceMismatch, source_failure_kind
from earthx.readers.cog import (
    SPLINE_WARNINGS,
    AssetPath,
    CogReader,
    _gcp_vrt_options,
    is_spline_warning,
    is_unsupported_option,
    warp_options,
)
from tests.catalog.entries import SENTINEL_2_L2A
from tests.catalog.synthetic_zarr import SYNTHETIC_ZARR
from tests.earthx.processing import sources
from tests.earthx.processing.recipes import recipe_data, resolved
from tests.earthx.readers import mini_gcp
from tests.earthx.readers.mini_cog import build_mini_cog

URL = sources.url("gcp")

#: A GCP file is never reprojected (DS-04d F6).
NO_REPROJECTION = replace(SENTINEL_2_L2A.capabilities, reprojection=False)


@pytest.fixture(scope="module")
def gcp_file(tmp_path_factory: pytest.TempPathFactory) -> Path:
    with warnings.catch_warnings():
        # The file has no geotransform on purpose; rasterio says so while writing it.
        warnings.simplefilter("ignore", NotGeoreferencedWarning)
        return mini_gcp.build_mini_gcp(tmp_path_factory.mktemp("gcp") / "gcp.tif")


def path(local: Path, georeferencing: str = "gcp_tps") -> AssetPath:
    return AssetPath(str(local), dataset_id="d", item_id="i", asset="vv", georeferencing=georeferencing)


@contextmanager
def tps_reader(local: Path):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", NotGeoreferencedWarning)
        with CogReader(path(local)) as reader:
            yield reader


def misses(dataset: Any) -> list[float]:
    """For every GCP, how many source pixels away the pixel lies that ``dataset`` shows at the GCP's position."""
    band = dataset.read(1)
    found: list[float] = []
    for gcp in mini_gcp.gcps():
        row, col = dataset.index(gcp.x, gcp.y)
        inside = 0 <= row < dataset.height and 0 <= col < dataset.width
        if not inside or band[row, col] == mini_gcp.NODATA:
            found.append(float("inf"))
            continue
        source_row, source_col = mini_gcp.source_pixel(band[row, col])
        found.append(max(abs(source_row - (gcp.row - 0.5)), abs(source_col - (gcp.col - 0.5))))
    return found


class TestTheReaderPlacesByTheSpline:
    def test_every_gcp_lands_on_its_own_pixel_within_one(self, gcp_file: Path) -> None:
        with tps_reader(gcp_file) as reader:
            assert max(misses(reader.dataset)) <= 1

    def test_an_affine_fit_through_the_same_gcps_misses_them(self, gcp_file: Path) -> None:
        """rio-tiler's own placing; the reason the reader does not leave the file to it (adr/0018 §4.1)."""
        with rasterio.open(gcp_file) as src:
            gcps, crs = src.gcps
            vrt = WarpedVRT(src, src_crs=crs, src_transform=rio_transform.from_gcps(gcps), nodata=0, src_nodata=0)
            with vrt:
                assert max(misses(vrt)) > 1

    def test_the_spline_reaches_the_transformer_though_gdal_warns_about_the_warp_options(
        self, gcp_file: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        """Otto's run 2 (21.12.2026): ``CPLE_NotSupported in warp options does not support option SRC_METHOD``.
        rasterio 1.5 puts every option of a ``WarpedVRT`` into the warp options and, where GDAL names it a transformer
        option, into the transformer options too; GDAL checks the warp options and warns. The transformer takes the
        spline: with the reader's options every GCP lands on its pixel, without ``SRC_METHOD`` GDAL's polynomial
        misses."""
        caplog.set_level(logging.WARNING, logger="rasterio")
        with rasterio.open(gcp_file) as src:
            options = _gcp_vrt_options(src)
            with WarpedVRT(src, crs=src.gcps[1], **options) as spline:
                assert max(misses(spline)) <= 1
            assert any("SRC_METHOD" in record.getMessage() for record in caplog.records)
            del options["SRC_METHOD"]
            with WarpedVRT(src, crs=src.gcps[1], **options) as polynomial:
                assert max(misses(polynomial)) > 1

    def test_the_grid_is_the_gcps_crs_and_carries_no_gcps_any_more(self, gcp_file: Path) -> None:
        with tps_reader(gcp_file) as reader:
            assert reader.crs == mini_gcp.GCP_CRS
            assert reader.dataset.gcps[0] == []
            assert reader.dataset.nodata == mini_gcp.NODATA

    def test_a_tile_shows_the_pixel_of_every_gcp_at_its_position(self, gcp_file: Path) -> None:
        tms = morecantile.tms.get("WebMercatorQuad")
        found: list[float] = []
        with tps_reader(gcp_file) as reader:
            for gcp in mini_gcp.gcps():
                tile = tms.tile(gcp.x, gcp.y, 17)
                image = reader.tile(tile.x, tile.y, tile.z, resampling_method="nearest", reproject_method="nearest")
                west, south, east, north = tms.xy_bounds(tile)
                x, y = tms.xy(gcp.x, gcp.y)
                col = int((x - west) / (east - west) * image.width)
                row = int((north - y) / (north - south) * image.height)
                value = image.data[0, row, col]
                if value == mini_gcp.NODATA:
                    found.append(float("inf"))
                    continue
                source_row, source_col = mini_gcp.source_pixel(value)
                found.append(max(abs(source_row - (gcp.row - 0.5)), abs(source_col - (gcp.col - 0.5))))
        assert max(found) <= 1

    def test_a_job_keeps_the_source_pixels_in_radar_geometry(self, gcp_file: Path, tmp_path: Path, monkeypatch) -> None:
        """DS-04d: no CRS, no geotransform, no warp; every pixel of the result is the source pixel of its row and
        column in the window, and the GCPs of the source, shifted onto the window, place it."""
        sources.serve({URL: gcp_file}, monkeypatch)
        result = run(recipe_from_data(gcp_recipe(), OPERATORS), workdir=tmp_path, progress=lambda *_: None)
        with rasterio.open(result.path) as out, rasterio.open(result.mask_path) as mask:
            assert out.crs is None and out.transform.is_identity
            gcps, gcp_crs = out.gcps
            assert gcp_crs == mini_gcp.GCP_CRS and len(gcps) == len(mini_gcp.gcps())
            assert gcp_key(mask) == gcp_key(out)
            got = out.read(1)
        rows, cols = numpy.vectorize(mini_gcp.source_pixel)(got)
        row0, col0 = int(rows[0, 0]), int(cols[0, 0])
        assert (rows == row0 + numpy.arange(got.shape[0])[:, None]).all()
        assert (cols == col0 + numpy.arange(got.shape[1])[None, :]).all()
        shifted = {(point.row, point.col) for point in gcps}
        assert {(point.row - row0, point.col - col0) for point in mini_gcp.gcps()} == shifted
        assert result.properties["earthx:georeferencing"] == "gcp_tps" and "proj:code" not in result.properties

    def test_two_runs_of_one_recipe_give_the_same_bytes(self, gcp_file: Path, tmp_path: Path, monkeypatch) -> None:
        """The local runner runs the same core: the same recipe gives the same file (adr/0014 §6.3)."""
        sources.serve({URL: gcp_file}, monkeypatch)
        (tmp_path / "a").mkdir()
        (tmp_path / "b").mkdir()
        first = run(recipe_from_data(gcp_recipe(), OPERATORS), workdir=tmp_path / "a", progress=lambda *_: None)
        second = run(recipe_from_data(gcp_recipe(), OPERATORS), workdir=tmp_path / "b", progress=lambda *_: None)
        assert Path(first.path).read_bytes() == Path(second.path).read_bytes()


#: A larger scene with a bend of 40 pixels and three overviews: wide enough apart that a polynomial misses on every
#: overview by more than the spline's bound (Otto, run 4, H28: a tile reads an overview, not the full file).
BENT_SIZE = 240
BENT_BEND = 40.0
BENT_OVERVIEWS = (2, 4, 8)
TMS = morecantile.tms.get("WebMercatorQuad")


@pytest.fixture(scope="module")
def bent_file(tmp_path_factory: pytest.TempPathFactory) -> Path:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", NotGeoreferencedWarning)
        return mini_gcp.build_mini_gcp(
            tmp_path_factory.mktemp("bent") / "bent.tif", size=BENT_SIZE, bend=BENT_BEND, overviews=BENT_OVERVIEWS
        )


def bound(source_pixels_per_pixel: float) -> float:
    """How far the spline may place a pixel, in source pixels: one and a half of the pixels read, plus two for the
    spline between the GCPs."""
    return 1.5 * max(source_pixels_per_pixel, 1.0) + 2


def worst_miss(values: numpy.ndarray, lons: numpy.ndarray, lats: numpy.ndarray) -> float:
    """The largest distance, in source pixels, between where a pixel is shown and where its source pixel lies."""
    rows, cols = numpy.divmod(values.astype(int) - 1, BENT_SIZE)
    truth = numpy.array(
        [
            mini_gcp.position(row + 0.5, col + 0.5, size=BENT_SIZE, bend=BENT_BEND)
            for row, col in zip(rows, cols, strict=True)
        ]
    )
    return float(
        numpy.maximum(abs(truth[:, 0] - lons) / mini_gcp.STEP_LON, abs(truth[:, 1] - lats) / mini_gcp.STEP_LAT).max()
    )


def overview_miss(dataset: Any, factor: int) -> float:
    """Every pixel of ``dataset`` read at ``1 / factor`` of its size, which GDAL takes from an overview."""
    height, width = dataset.height // factor, dataset.width // factor
    band = dataset.read(1, out_shape=(height, width), resampling=Resampling.nearest)
    grid = dataset.transform * dataset.transform.scale(dataset.width / width, dataset.height / height)
    rows, cols = numpy.nonzero(band)
    lons, lats = rio_transform.xy(grid, rows, cols)
    return worst_miss(band[rows, cols], numpy.asarray(lons), numpy.asarray(lats))


def tile_miss(reader: CogReader, zoom: int) -> tuple[float, float]:
    """The worst miss of the tile at the middle of the scene and the source pixels per pixel of the tile."""
    middle = mini_gcp.position(BENT_SIZE / 2, BENT_SIZE / 2, size=BENT_SIZE, bend=BENT_BEND)
    tile = TMS.tile(*middle, zoom)
    image = reader.tile(tile.x, tile.y, tile.z, resampling_method="nearest", reproject_method="nearest")
    west, south, east, north = TMS.xy_bounds(tile)
    band = image.data[0]
    rows, cols = numpy.nonzero((image.mask > 0) & (band != mini_gcp.NODATA))
    xs = west + (cols + 0.5) * (east - west) / image.width
    ys = north - (rows + 0.5) * (north - south) / image.height
    lons, lats = warp_points("EPSG:3857", "EPSG:4326", xs, ys)
    geographic = TMS.bounds(tile)
    per_pixel = (geographic.right - geographic.left) / image.width / mini_gcp.STEP_LON
    return worst_miss(band[rows, cols], numpy.asarray(lons), numpy.asarray(lats)), per_pixel


class TestTheSplineHoldsOnEveryOverview:
    """H28 (Otto, run 4, 22.12.2026): GDAL warns that the warp options do not support ``SRC_METHOD``; do the tiles
    lie by the spline all the same? A warped file builds its own overviews from those of the source, each with a
    transformer like the first; these tests read every one of them, and tiles from z10 to z16, and check every pixel
    against where its source pixel lies, not only the GCPs."""

    @pytest.mark.parametrize("factor", (1, *BENT_OVERVIEWS))
    def test_every_overview_of_the_warped_file_lies_by_the_spline_and_the_polynomial_misses(
        self, bent_file: Path, factor: int
    ) -> None:
        with rasterio.open(bent_file) as src:
            options = _gcp_vrt_options(src)
            with WarpedVRT(src, crs=src.gcps[1], **options) as spline:
                assert spline.overviews(1) == list(BENT_OVERVIEWS)
                assert overview_miss(spline, factor) <= bound(factor)
            del options["SRC_METHOD"]
            with WarpedVRT(src, crs=src.gcps[1], **options) as polynomial:
                assert overview_miss(polynomial, factor) > bound(factor)

    @pytest.mark.parametrize("zoom", (10, 11, 12, 13, 14, 15, 16))
    def test_a_tile_at_every_zoom_lies_by_the_spline(self, bent_file: Path, zoom: int) -> None:
        with tps_reader(bent_file) as reader:
            miss, per_pixel = tile_miss(reader, zoom)
        assert miss <= bound(per_pixel)

    @pytest.mark.parametrize("zoom", (10, 11, 12, 13, 14, 15, 16))
    def test_the_same_tile_without_the_spline_misses(
        self, bent_file: Path, zoom: int, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The counter test: the reader with GDAL's polynomial places the same tile outside the bound, so the test
        above can tell the two apart at every zoom."""
        monkeypatch.setattr("earthx.readers.cog.warp_options", lambda georeferencing: {})
        with tps_reader(bent_file) as reader:
            miss, per_pixel = tile_miss(reader, zoom)
        assert miss > bound(per_pixel)


def gdal_messages(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [record.getMessage() for record in caplog.records if record.name.startswith("rasterio")]


class TestOnlyTheSplinesWarningIsAllowed:
    """H28 = 1 (Otto, 22.12.2026): GDAL's warning about ``SRC_METHOD`` in the warp options is the one exception, by
    its exact text; any other option GDAL refuses is an error of the read."""

    @pytest.mark.parametrize("scene", ("gcp_file", "bent_file"))
    def test_every_gcp_reader_draws_tiles_with_no_other_refused_option(
        self, scene: str, request: pytest.FixtureRequest, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.WARNING, logger="rasterio")
        local = request.getfixturevalue(scene)
        with tps_reader(local) as reader:
            gcp = reader.raw.gcps[0][0]
            for zoom in (10, 13, 16):
                tile = TMS.tile(gcp.x, gcp.y, zoom)
                reader.tile(tile.x, tile.y, tile.z)
        messages = gdal_messages(caplog)
        assert set(SPLINE_WARNINGS) <= set(messages)
        assert [message for message in messages if is_unsupported_option(message)] == []

    def test_another_unknown_warp_option_is_still_an_error(
        self, gcp_file: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.WARNING, logger="rasterio")
        with rasterio.open(gcp_file) as src:
            with WarpedVRT(src, crs=src.gcps[1], **_gcp_vrt_options(src), NOT_AN_OPTION="1"):
                pass
        refused = [message for message in gdal_messages(caplog) if is_unsupported_option(message)]
        assert len(refused) >= 1 and all("NOT_AN_OPTION" in message for message in refused)

    @pytest.mark.parametrize(
        ("message", "spline", "refused"),
        [
            (SPLINE_WARNINGS[0], True, False),
            (SPLINE_WARNINGS[1], True, False),
            ("CPLE_NotSupported in warp options does not support option NOT_AN_OPTION", False, True),
            ("CPLE_NotSupported in transformer options does not support option SRC_METHOD", False, True),
            (SPLINE_WARNINGS[0] + " and more", False, True),
            (" " + SPLINE_WARNINGS[1], False, True),
            ("CPLE_AppDefined:warp options does not support option SRC_METHOD", False, True),
            ("CPLE_AppDefined in something else", False, False),
        ],
    )
    def test_the_exception_holds_for_exactly_that_text(self, message: str, spline: bool, refused: bool) -> None:
        assert is_spline_warning(message) is spline
        assert is_unsupported_option(message) is refused


class TestAFileThatDisagreesIsNotRead:
    def test_gcps_where_the_registry_names_a_geotransform(self, gcp_file: Path) -> None:
        with pytest.raises(GeoreferenceMismatch, match="carries GCPs"), warnings.catch_warnings():
            warnings.simplefilter("ignore", NotGeoreferencedWarning)
            CogReader(path(gcp_file, "geotransform"))

    def test_no_gcps_where_the_registry_names_gcp_tps(self, tmp_path: Path) -> None:
        with pytest.raises(GeoreferenceMismatch, match="carries none"):
            CogReader(path(build_mini_cog(tmp_path / "plain.tif")))

    def test_the_failure_has_its_own_name_and_the_message_no_address(self, gcp_file: Path) -> None:
        with pytest.raises(GeoreferenceMismatch) as caught, warnings.catch_warnings():
            warnings.simplefilter("ignore", NotGeoreferencedWarning)
            CogReader(path(gcp_file, "geotransform"))
        assert source_failure_kind(caught.value) == failure_kind(caught.value) == "source_georeference"
        assert str(gcp_file) not in str(caught.value)

    def test_a_job_whose_recipe_names_a_geotransform_fails_with_that_name(
        self, gcp_file: Path, tmp_path: Path, monkeypatch
    ) -> None:
        sources.serve({URL: gcp_file}, monkeypatch)
        with pytest.raises(GeoreferenceMismatch) as caught, warnings.catch_warnings():
            warnings.simplefilter("ignore", NotGeoreferencedWarning)
            run(recipe_from_data(gcp_recipe("geotransform"), OPERATORS), workdir=tmp_path, progress=lambda *_: None)
        assert failure_kind(caught.value) == "source_georeference"


class TestTheMethodIsChecked:
    @pytest.mark.parametrize("value", ["GCP_TPS", "affine", "", None])
    def test_an_asset_path_takes_only_the_two_names(self, value: object) -> None:
        with pytest.raises(ValueError, match="georeferencing"):
            AssetPath("/vsicurl/x", dataset_id="d", item_id="i", asset="a", georeferencing=value)  # type: ignore[arg-type]

    def test_the_options_are_the_spline_or_nothing(self) -> None:
        assert warp_options("gcp_tps") == {"SRC_METHOD": "GCP_TPS"}
        assert warp_options("geotransform") == {}
        with pytest.raises(ValueError):
            warp_options("polynomial")  # type: ignore[arg-type]

    def test_the_registry_allows_the_spline_only_for_a_cog(self) -> None:
        assert (
            replace(SENTINEL_2_L2A, georeferencing=Georeferencing.GCP_TPS, capabilities=NO_REPROJECTION).georeferencing
            is Georeferencing.GCP_TPS
        )
        with pytest.raises(ConfigError, match="needs format cog"):
            replace(SYNTHETIC_ZARR, georeferencing=Georeferencing.GCP_TPS)

    def test_the_registry_takes_no_plain_string(self) -> None:
        with pytest.raises(ConfigError, match="georeferencing"):
            replace(SENTINEL_2_L2A, georeferencing="gcp_tps")

    def test_the_collection_publishes_it(self) -> None:
        from earthx.catalog.collection import to_stac_collection

        assert to_stac_collection(SENTINEL_2_L2A)["earthx:georeferencing"] == "geotransform"
        tps = replace(
            SENTINEL_2_L2A, georeferencing=Georeferencing.GCP_TPS, format=DataFormat.COG, capabilities=NO_REPROJECTION
        )
        assert to_stac_collection(tps)["earthx:georeferencing"] == "gcp_tps"


class TestTheRecipeCarriesTheMethod:
    def test_the_spline_is_in_the_recipe_and_its_hash(self) -> None:
        plain = recipe_from_data(gcp_recipe("geotransform"), OPERATORS)
        tps = recipe_from_data(gcp_recipe(), OPERATORS)
        assert recipe_hash(plain) != recipe_hash(tps)
        assert tps.model_dump(mode="json")["inputs"][0]["resolved"][0]["asset"]["georeferencing"] == "gcp_tps"

    def test_a_geotransform_stays_out_so_earlier_recipes_keep_their_hash(self) -> None:
        written = recipe_from_data(gcp_recipe("geotransform"), OPERATORS)
        assert "georeferencing" not in written.model_dump(mode="json")["inputs"][0]["resolved"][0]["asset"]
        before = gcp_recipe("geotransform")
        del before["inputs"][0]["resolved"][0]["asset"]["georeferencing"]
        assert recipe_hash(recipe_from_data(before, OPERATORS)) == recipe_hash(written)

    def test_the_asset_the_readers_get_carries_it(self) -> None:
        entry = gcp_recipe()["inputs"][0]["resolved"][0]["asset"]
        assert ResolvedAssetModel.model_validate_json(json.dumps(entry)).to_asset().georeferencing == "gcp_tps"

    @pytest.mark.parametrize("value", ["GCP_TPS", "tps", 1, None])
    def test_another_value_is_refused(self, value: object) -> None:
        entry = {**gcp_recipe()["inputs"][0]["resolved"][0]["asset"], "georeferencing": value}
        with pytest.raises(ValueError):
            ResolvedAssetModel.model_validate_json(json.dumps(entry))

    def test_a_zarr_asset_placed_by_the_spline_is_refused_where_the_readers_take_it(self) -> None:
        entry = {
            **gcp_recipe()["inputs"][0]["resolved"][0]["asset"],
            "reader": "zarr",
            "variable": "b04",
        }
        with pytest.raises(ValueError, match="only for a COG"):
            ResolvedAssetModel.model_validate_json(json.dumps(entry)).to_asset()


def gcp_recipe(georeferencing: str = "gcp_tps") -> dict[str, Any]:
    """A recipe without steps over the middle of the GCP file, its one band unscaled ``uint16``."""
    entry = resolved("ITEM_G", "vv", scale=None, offset=None, href=URL)
    entry["asset"].update(crs=None, georeferencing=georeferencing)
    west, north = mini_gcp.position(24.5, 24.5)
    east, south = mini_gcp.position(72.5, 72.5)
    ring = [[west, south], [east, south], [east, north], [west, north], [west, south]]
    return recipe_data(
        inputs=[{"name": "s1", "dataset": "synthetic", "groups": [["ITEM_G"]], "assets": ["vv"], "resolved": [entry]}],
        aoi={"type": "Polygon", "coordinates": [ring]},
        steps=[],
        output={"kind": "raster", "format": "cog", "dtype": "uint16", "bands": ["vv"]},
    )
