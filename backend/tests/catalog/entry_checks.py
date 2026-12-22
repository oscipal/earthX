"""What the general checks per entry share with the onboarding check (V3, V5; adr/0031 §6.3, §10.2).

The check step of an entry and its parameters, the tile query of its standard visualisation and whether a rendered
tile shows data. Read off the entry and its profile alone, without fixtures: the offline checks of V3
(``test_entry_checks.py``, ``test_onboarding_processing.py``) run them against synthetic rasters, the onboarding check
in ``backend/tests_onboarding`` against the real source.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from rasterio.io import MemoryFile

from earthx.catalog.profiles import read_profiles
from earthx.catalog.registry import DatasetConfig

#: The entries without a profile, which no onboarding by profile adds (Q14): band math for the Sentinel-2 entry and the
#: Zarr test entry; a stretch of the TPS raster for Sentinel-1 GRD (DS-04 plan §4.7, Checkliste Punkt 9). An entry with
#: a profile takes the check step of its profile.
OPERATOR_FOR = {
    "sentinel-2-c1-l2a": ("band_math", 1),
    # Never reprojected (DS-04d F6): stretched in its own grid.
    "sentinel-1-grd": ("normalize", 1),
    # The same products read with a key (M5-47); jobs with a key come with M5-48, the operator is checked here already.
    "sentinel-1-grd-cdse": ("normalize", 1),
    "synthetic-zarr": ("band_math", 1),
}
PROFILES = read_profiles()
REPROJECT = {"crs": "EPSG:32632", "resolution": 100.0, "resampling": "bilinear"}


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


def order_json(
    dataset_id: str,
    item_id: str,
    *,
    assets: Sequence[str],
    aoi: Mapping[str, Any],
    step: Mapping[str, Any],
    output_bands: Sequence[str] | None = None,
) -> str:
    """An order of one step on one item; with ``output_bands`` an order of recipe version 2 (adr/0020 §4)."""
    output: dict[str, Any] = {"kind": "raster", "format": "cog", "dtype": "float32"}
    if output_bands is not None:
        output["bands"] = list(output_bands)
    source: dict[str, Any] = {"name": "input", "dataset": dataset_id, "groups": [[item_id]]}
    if output_bands is None:
        # In version 2 the assets follow from output.bands and the steps (recipe.py).
        source["assets"] = list(assets)
    return json.dumps(
        {
            "recipe_version": 1 if output_bands is None else 2,
            "inputs": [source],
            "aoi": dict(aoi),
            "steps": [dict(step)],
            "output": output,
        }
    )


def statistics_hold(properties: Mapping[str, Any]) -> bool:
    """Every band of a job's result counts valid pixels and has a range (adr/0031 §6.3 step 4, V3 F5)."""
    bands = properties.get("bands") or []
    return bool(bands) and all(
        band["statistics"]["count"] > 0 and band["statistics"]["minimum"] <= band["statistics"]["maximum"]
        for band in bands
    )
