"""A14b: the picture of a listed raster block — the look a request may name, the legend, and one tile of a synthetic
COG in each standard look (``docs/plans/anzeige/a14-raster-dateien.md`` §7.1)."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
import rasterio
from rasterio.enums import ColorInterp
from rasterio.io import MemoryFile
from rasterio.transform import from_origin

from earthx.access.colormaps import COLORMAPS
from earthx.access.listed_raster import (
    CLASS_COLOURS,
    LookRefused,
    LookRequest,
    class_colours,
    legend_of,
    look_request,
    render_tile,
)
from earthx.catalog.listed_raster import RasterLook
from earthx.readers.cog import AssetPath

GREY = RasterLook(mode="convert", format="geotiff", bands=1, data_type="uint16", nodata=0.0, scale=None, offset=None,
                  unit="m", look="grey", rescale=(100.0, 900.0), colormap=None, classes=None)
RGB = replace(GREY, bands=3, data_type="uint8", nodata=None, unit=None, look="rgb", rescale=None)
CLASSES = replace(GREY, data_type="uint8", unit=None, look="classes", rescale=None, classes=(1, 2, 7))
TABLE = {1: (255, 0, 0, 255), 2: (0, 0, 255, 255), 3: (0, 0, 0, 0)}
COLOURED = replace(CLASSES, look="colormap", classes=None, colormap=TABLE)

# A small area near Bern, 0.001° pixels: the tile of zoom 12 that holds its middle.
WEST, NORTH, PIXEL, SIZE = 7.40, 46.99, 0.001, 64
TILE = (12, 2132, 1441)


def _cog(path: Path, array: np.ndarray, *, nodata: float | None = None, table: dict | None = None) -> AssetPath:
    # A colour table is written while the file is made: a COG may not be changed after (a tiled GTiff is as good here).
    with rasterio.open(path, "w", driver="COG" if table is None else "GTiff", height=array.shape[1], width=array.shape[2],
                       count=array.shape[0], dtype=array.dtype, crs="EPSG:4326",
                       transform=from_origin(WEST, NORTH, PIXEL, PIXEL), nodata=nodata) as out:
        out.write(array)
        if table is not None:
            out.write_colormap(1, table)
            out.colorinterp = [ColorInterp.palette]
    return AssetPath(str(path), dataset_id="listed", item_id="", asset="data", georeferencing="as_written")


def _pixels(png: bytes | None) -> np.ndarray:
    assert png is not None
    with MemoryFile(png) as file, file.open() as image:
        assert image.count == 4, "RGB with alpha"
        return np.moveaxis(image.read(), 0, -1)


def _seen(png: bytes | None) -> set[tuple[int, ...]]:
    pixels = _pixels(png)
    return {tuple(int(c) for c in p) for p in pixels.reshape(-1, 4) if p[3] > 0}


@pytest.fixture
def grey(tmp_path: Path) -> AssetPath:
    array = np.full((1, SIZE, SIZE), 500, dtype="uint16")
    array[0, :, : SIZE // 2] = 900
    array[0, :4, :4] = 0
    return _cog(tmp_path / "grey.tif", array, nodata=0)


def test_no_request_is_the_standard_look() -> None:
    assert look_request(GREY, bidx=None, rescale=None, colormap=None) == LookRequest()


@pytest.mark.parametrize("bidx", ["0", "2", "-1", "1.5", "one", ""])
def test_a_band_outside_the_file_is_refused(bidx: str) -> None:
    with pytest.raises(LookRefused, match="bidx"):
        look_request(GREY, bidx=bidx, rescale=None, colormap=None)


@pytest.mark.parametrize("rescale", ["1", "1,2,3", "a,b", "5,5", "9,1", "nan,1", "0,inf", ",", ""])
def test_a_stretch_that_is_no_range_is_refused(rescale: str) -> None:
    with pytest.raises(LookRefused, match="rescale"):
        look_request(GREY, bidx=None, rescale=rescale, colormap=None)


@pytest.mark.parametrize("look", [CLASSES, COLOURED])
def test_classes_and_a_colour_table_take_no_request(look: RasterLook) -> None:
    for asked in ({"bidx": "1"}, {"rescale": "0,10"}, {"colormap": COLORMAPS.get("viridis")}):
        with pytest.raises(LookRefused, match="as it is"):
            look_request(look, **{"bidx": None, "rescale": None, "colormap": None, **asked})


def test_a_colour_picture_is_stretched_one_named_band_at_a_time() -> None:
    with pytest.raises(LookRefused, match="bidx"):
        look_request(RGB, bidx=None, rescale="0,100", colormap=None)
    assert look_request(RGB, bidx="3", rescale="0,100", colormap=None) == LookRequest(3, (0.0, 100.0), None)


def test_the_legend_says_what_the_standard_look_shows() -> None:
    assert legend_of(GREY) == {"look": "grey", "unit": "m", "rescale": [100.0, 900.0]}
    assert legend_of(RGB) == {"look": "rgb"}
    assert legend_of(CLASSES)["classes"] == [
        {"value": v, "colour": "#{:02x}{:02x}{:02x}".format(*CLASS_COLOURS[i][:3])} for i, v in enumerate((1, 2, 7))
    ]
    assert legend_of(COLOURED)["classes"] == [{"value": 1, "colour": "#ff0000"}, {"value": 2, "colour": "#0000ff"}]


def test_class_colours_repeat_beyond_twenty_and_are_distinct_within() -> None:
    many = replace(CLASSES, classes=tuple(range(25)))
    colours = class_colours(many)
    assert len(set(CLASS_COLOURS)) == 20 and colours[20] == colours[0]


def test_grey_is_stretched_by_the_block_and_nodata_is_see_through(grey: AssetPath) -> None:
    pixels = _pixels(render_tile(grey, GREY, *TILE))
    assert pixels.shape == (256, 256, 4)
    assert {(255, 255, 255), (128, 128, 128)} <= {tuple(int(c) for c in p[:3]) for p in pixels.reshape(-1, 4) if p[3]}
    assert (pixels[..., 3] == 0).any(), "outside the file and its nodata are see-through"


def test_a_requested_stretch_and_ramp_change_the_picture(grey: AssetPath) -> None:
    asked = look_request(GREY, bidx=None, rescale="500,900", colormap=COLORMAPS.get("viridis"))
    seen = _seen(render_tile(grey, GREY, *TILE, asked))
    viridis = COLORMAPS.get("viridis")
    assert seen == {tuple(viridis[0]), tuple(viridis[255])}


def test_scale_and_offset_give_physical_values(grey: AssetPath) -> None:
    scaled = replace(GREY, scale=0.1, offset=-10.0, rescale=(40.0, 80.0))  # 500 → 40, 900 → 80
    assert {p[:3] for p in _seen(render_tile(grey, scaled, *TILE))} == {(0, 0, 0), (255, 255, 255)}


def test_rgb_is_drawn_as_it_is(tmp_path: Path) -> None:
    array = np.stack([np.full((SIZE, SIZE), v, dtype="uint8") for v in (10, 20, 30)])
    path = _cog(tmp_path / "rgb.tif", array)
    assert {p[:3] for p in _seen(render_tile(path, RGB, *TILE))} == {(10, 20, 30)}
    one = look_request(RGB, bidx="2", rescale="0,40", colormap=None)
    assert {p[:3] for p in _seen(render_tile(path, RGB, *TILE, one))} == {(128, 128, 128)}


def test_classes_take_the_colour_of_their_rank(tmp_path: Path) -> None:
    array = np.ones((1, SIZE, SIZE), dtype="uint8")
    array[0, : SIZE // 2] = 7
    path = _cog(tmp_path / "classes.tif", array)
    assert _seen(render_tile(path, CLASSES, *TILE)) == {CLASS_COLOURS[0], CLASS_COLOURS[2]}


def test_a_colour_table_is_drawn_and_its_see_through_entry_stays_so(tmp_path: Path) -> None:
    array = np.ones((1, SIZE, SIZE), dtype="uint8")
    array[0, : SIZE // 2] = 3
    path = _cog(tmp_path / "table.tif", array, table=TABLE)
    assert _seen(render_tile(path, COLOURED, *TILE)) == {(255, 0, 0, 255)}


def test_a_tile_outside_the_file_or_without_data_is_none(tmp_path: Path, grey: AssetPath) -> None:
    assert render_tile(grey, GREY, 12, 0, 0) is None
    empty = _cog(tmp_path / "empty.tif", np.zeros((1, SIZE, SIZE), dtype="uint16"), nodata=0)
    assert render_tile(empty, GREY, *TILE) is None
