"""The picture of a listed raster block: one tile of its file in its standard look, or in the look a request names
(A14b; ``docs/plans/anzeige/a14-raster-dateien.md`` §7.1, §7.3; adr/0041).

The file is a path that passed ``readers.cog`` (the copy in the platform's store, or the source over ``gateway``); this
module only reads and paints. The look comes from the block (:class:`~earthx.catalog.listed_raster.RasterLook`):

* ``colormap``: the colour table of the file, ``nearest``;
* ``rgb``: bands 1 to 3 as they are (``uint8``);
* ``classes``: each whole value in a colour of its own, the ``i``-th class in the ``i``-th of :data:`CLASS_COLOURS`;
* ``grey``: band 1 in physical values (``scale``, ``offset``), stretched from the 2nd to the 98th percentile.

"Apply" (§7.1) may name a band (``bidx``), a stretch in physical values (``rescale``) and a ramp (``colormap_name``) for
a picture of one band stretched: a ``grey`` look, or one band of an ``rgb`` look. A colour table and classes are drawn
as they are (the rule of a class band, ``docs/ui/leitfaden.md``). The values of a request change nothing in the block.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass

import numpy
from rio_tiler.colormap import cmap as RIO_TILER_COLORMAPS
from rio_tiler.errors import TileOutsideBounds
from rio_tiler.utils import render

from earthx.catalog.listed_raster import RasterLook
from earthx.readers.cog import AssetPath, CogReader

__all__ = [
    "CLASS_COLOURS",
    "TILE_SIZE",
    "LookRequest",
    "LookRefused",
    "class_colours",
    "legend_of",
    "look_request",
    "render_tile",
]

TILE_SIZE = 256
#: The colours of classes without a table of their own: the 20 of the qualitative colormap ``tab20`` (matplotlib, as
#: rio-tiler holds it in 256 steps: the middle of each twentieth), repeated beyond 20 classes.
CLASS_COLOURS: tuple[tuple[int, int, int, int], ...] = tuple(
    tuple(int(c) for c in RIO_TILER_COLORMAPS.get("tab20")[int(k * 256 / 20 + 6)])  # type: ignore[misc]
    for k in range(20)
)
_RESAMPLING = {"colormap": "nearest", "classes": "nearest"}


class LookRefused(ValueError):
    """A request names a look the block cannot take (``400``); the text says which part."""


@dataclass(frozen=True, slots=True)
class LookRequest:
    """What a request names of the look: a band (1-based), a stretch in physical values, a ramp (its table)."""

    band: int | None = None
    rescale: tuple[float, float] | None = None
    colormap: Mapping[int, tuple[int, int, int, int]] | None = None


def look_request(
    look: RasterLook, *, bidx: str | None, rescale: str | None, colormap: Mapping[int, tuple[int, int, int, int]] | None
) -> LookRequest:
    """The look a request names, checked against the block; :class:`LookRefused` for one it cannot take."""
    if bidx is None and rescale is None and colormap is None:
        return LookRequest()
    if look.look in ("colormap", "classes"):
        raise LookRefused("a raster of classes or with a colour table is drawn as it is")
    band = None
    if bidx is not None:
        try:
            band = int(bidx)
        except ValueError:
            raise LookRefused(f"bidx is one band, 1 to {look.bands}") from None
        if not 1 <= band <= look.bands:
            raise LookRefused(f"bidx is one band, 1 to {look.bands}")
    if look.look == "rgb" and band is None:
        raise LookRefused("a colour picture is stretched one band at a time: name it with bidx")
    stretch = None
    if rescale is not None:
        parts = rescale.split(",")
        try:
            low, high = (float(part) for part in parts)
        except ValueError:
            raise LookRefused("rescale is two numbers, min,max") from None
        if not (math.isfinite(low) and math.isfinite(high) and low < high):
            raise LookRefused("rescale is two finite numbers, min below max")
        stretch = (low, high)
    return LookRequest(band, stretch, colormap)


def class_colours(look: RasterLook) -> dict[int, tuple[int, int, int, int]]:
    """The colour of each class of a ``classes`` look: the ``i``-th value in the ``i``-th colour."""
    return {value: CLASS_COLOURS[i % len(CLASS_COLOURS)] for i, value in enumerate(look.classes or ())}


def legend_of(look: RasterLook) -> dict[str, object]:
    """The legend of the standard look, for the TileJSON: classes as value and colour, a stretch as its range and unit.
    A colour picture has none."""
    legend: dict[str, object] = {"look": look.look}
    if look.unit is not None:
        legend["unit"] = look.unit
    if look.look == "classes":
        legend["classes"] = [{"value": v, "colour": _hex(c)} for v, c in class_colours(look).items()]
    elif look.look == "colormap" and look.colormap is not None:
        legend["classes"] = [{"value": v, "colour": _hex(c)} for v, c in sorted(look.colormap.items()) if c[3] > 0]
    elif look.look == "grey" and look.rescale is not None:
        legend["rescale"] = list(look.rescale)
    return legend


def _hex(colour: tuple[int, int, int, int]) -> str:
    return "#{:02x}{:02x}{:02x}".format(*colour[:3])


def _table(values: numpy.ndarray, valid: numpy.ndarray, table: Mapping[int, tuple[int, int, int, int]]) -> numpy.ndarray:
    """RGBA of ``values`` by ``table``; a value the table lacks, and an invalid pixel, see-through."""
    out = numpy.zeros((4, *values.shape), dtype="uint8")
    for value, colour in table.items():
        hit = valid & (values == value)
        if hit.any():
            for channel in range(4):
                out[channel][hit] = colour[channel]
    return out


def _stretched(
    values: numpy.ndarray, valid: numpy.ndarray, low: float, high: float,
    ramp: Mapping[int, tuple[int, int, int, int]] | None,
) -> numpy.ndarray:
    """``values`` from ``low`` to ``high`` onto 0–255, grey or through ``ramp``; an invalid pixel see-through."""
    scaled = numpy.clip((values.astype("float64") - low) / (high - low), 0.0, 1.0)
    index = numpy.round(scaled * 255).astype("uint8")
    valid = valid & numpy.isfinite(values)
    if ramp is None:
        out = numpy.stack([index, index, index, numpy.full(index.shape, 255, dtype="uint8")])
    else:
        lookup = numpy.zeros((256, 4), dtype="uint8")
        for key, colour in ramp.items():
            if 0 <= key <= 255:
                lookup[key] = colour
        out = numpy.moveaxis(lookup[index], -1, 0)
    out[3][~valid] = 0
    return out


def render_tile(
    path: AssetPath, look: RasterLook, z: int, x: int, y: int, asked: LookRequest | None = None
) -> bytes | None:
    """The PNG of tile ``z/x/y`` of the file at ``path``; ``None`` where the file has nothing there. Blocking: GDAL reads.
    The caller holds the places of the host and sets the GDAL options."""
    asked = asked or LookRequest()
    band = asked.band or 1
    single = look.look != "rgb" or asked.band is not None
    indexes = (band,) if single else (1, 2, 3)
    with CogReader(path) as src:
        if not src.tile_exists(x, y, z):
            return None
        try:
            image = src.tile(x, y, z, tilesize=TILE_SIZE, indexes=indexes,
                             resampling_method=_RESAMPLING.get(look.look, "bilinear"))
        except TileOutsideBounds:
            return None
    data = numpy.ma.getdata(image.array)
    valid = ~numpy.ma.getmaskarray(image.array).any(axis=0)
    if not valid.any():
        return None
    if not single:
        rgba = numpy.concatenate([data.astype("uint8"), numpy.where(valid, 255, 0).astype("uint8")[None]])
    elif look.look == "colormap" and look.colormap is not None:
        rgba = _table(data[0], valid, look.colormap)
    elif look.look == "classes":
        rgba = _table(data[0], valid, class_colours(look))
    else:
        values = data[0].astype("float64") * (look.scale if look.scale is not None else 1.0) + (look.offset or 0.0)
        # The stretch of the block holds for each band of a grey look (it is measured on band 1); one band of a colour
        # picture is ``uint8``.
        stretch = asked.rescale or (look.rescale if look.look == "grey" else None) or (0.0, 255.0)
        rgba = _stretched(values, valid, stretch[0], stretch[1], asked.colormap)
    return render(rgba[:3], mask=rgba[3], img_format="PNG")

