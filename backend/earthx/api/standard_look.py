"""The look of a tile that asks for none (adr/0041).

The viewer sends ``rescale`` and ``colormap_name`` with every tile; a request from QGIS, a TileJSON client or, later, the
API sends the asset only. Without a stretch a float raster has no picture: the conversion to PNG does not stretch, and
every value above 1 is white or, past the mask, nothing. So a tile that names neither takes the look the viewer starts
with, from the registry: the standard picture for the asset it draws, else the fixed look of the band. What the request
names always wins, and a request that names any part of a look keeps all of it as it names it.

A band whose look is measured (the usual scale of what the scene holds) has no numbers to take without reading the
scene; its tile stays as it is, and the viewer, which measures, draws it.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated, Any

from fastapi import Depends, Request
from titiler.core.dependencies import ImageRenderingParams

from earthx.access.colormaps import COLORMAP_PARAMS, COLORMAPS
from earthx.catalog.registry import AssetSelection, DatasetConfig, DatasetRegistry, UnknownDatasetError

__all__ = ["StandardLook", "standard_look"]

#: The parameters of a tile that draw it: one of them in the query and the request has said how it looks.
LOOK_PARAMETERS = ("rescale", "colormap_name", "colormap", "color_formula", "op")


@dataclass(frozen=True, slots=True)
class StandardLook:
    """The stretch (in the numbers the tile reads) and the colormap a tile of one asset starts with."""

    rescale: tuple[tuple[float, float], ...] | None
    colormap_name: str | None


def standard_look(config: DatasetConfig, asset: str) -> StandardLook | None:
    """What a tile of ``asset`` draws with where its request names no look, or ``None`` where the entry has none to give.

    The asset of the standard picture takes the picture as the entry states it (``default_render``, in the stored
    numbers the tile reads; of several assets to choose from, the pair of the one asked for). Any other band takes the look
    the collection publishes for it (:meth:`DatasetConfig.look_of`) where that has a fixed range, turned from the unit of
    the band back into the stored numbers with its scaling.
    """
    render = config.default_render
    if render is not None and asset in render.assets:
        if render.asset_selection is AssetSelection.FIRST_PRESENT:
            rescale = None if render.rescale is None else (render.rescale[render.assets.index(asset)],)
        elif len(render.assets) == 1:
            rescale = render.rescale
        else:
            return None
        return None if rescale is None and render.colormap_name is None else StandardLook(rescale, render.colormap_name)
    resolved = config.look_of(asset)
    scaling = config.scaling_of(asset)
    if resolved is None or resolved.look.scale != "fixed" or not scaling.scale > 0:
        return None
    assert resolved.look.low is not None and resolved.look.high is not None  # a fixed look has both ends
    low, high = ((float(f"{(end - scaling.offset) / scaling.scale:.12g}")) for end in (resolved.look.low, resolved.look.high))
    return StandardLook(((low, high),), resolved.look.colormap)


def look_asked_for(request: Request) -> StandardLook | None:
    """The look a tile or TileJSON request draws with where it names none: of the dataset in its path and the one asset it
    names. ``None`` for a request that names any part of a look, one with several assets and a dataset that is none or
    retired: the path dependency refuses those."""
    assets = request.query_params.getlist("asset")
    if len(assets) != 1 or any(name in request.query_params for name in LOOK_PARAMETERS):
        return None
    registry: DatasetRegistry = request.app.state.earthx_registry
    try:
        config = registry.get(str(request.path_params["dataset"]))
    except UnknownDatasetError:  # a retired one too
        return None
    return standard_look(config, assets[0])


def rendering_params(
    request: Request,
    params: Annotated[ImageRenderingParams, Depends()],
) -> ImageRenderingParams:
    """TiTiler's ``render_dependency`` with the standard stretch where the request names no look."""
    if (look := look_asked_for(request)) is not None and look.rescale is not None:
        params.rescale = [tuple(pair) for pair in look.rescale]  # type: ignore[assignment]
    return params


def colormap(
    request: Request,
    named: Annotated[Any, Depends(COLORMAP_PARAMS)],
) -> Any:
    """TiTiler's ``colormap_dependency`` with the standard colormap where the request names no look."""
    if named is None and (look := look_asked_for(request)) is not None and look.colormap_name is not None:
        return COLORMAPS.get(look.colormap_name)
    return named
