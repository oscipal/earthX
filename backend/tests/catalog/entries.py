"""The registry entries by the names the tests know them by (M5-13 plan §3.3, A3).

Up to M4 these were constants of `earthx.catalog.datasets`; since M5-13 the entries are YAML files and the package
keeps no names for them. The tests keep theirs, read from the released files alone: the environment of the shell that
runs the tests (a prototype switch, a profile) does not reach them.
"""

from __future__ import annotations

from earthx.catalog.datasets import read_registry
from earthx.catalog.registry import DatasetConfig, DatasetRegistry

REGISTRY = read_registry()
RETIRED = REGISTRY.retired

SENTINEL_2_L2A = REGISTRY.get("sentinel-2-c1-l2a")
COP_DEM_GLO_30 = REGISTRY.get("cop-dem-glo-30")
ESA_WORLDCOVER_2020 = REGISTRY.get("esa-worldcover-2020")
ESA_WORLDCOVER_2021 = REGISTRY.get("esa-worldcover-2021")
SENTINEL_1_GRD = REGISTRY.get("sentinel-1-grd")
SWISSALTI3D = REGISTRY.get("swissalti3d")
BEV_ALS_DGM = REGISTRY.get("bev-als-dgm")
METEOSWISS_DAILY_1KM = REGISTRY.get("meteoswiss-daily-1km")
METEOSWISS_DAILY_PRECIP_1KM = REGISTRY.get("meteoswiss-daily-precip-1km")

# The acquisition period of the DEM, the same for every tile (M3-11b F1).
DEM_ACQUISITION_START = COP_DEM_GLO_30.temporal_extent.start
DEM_ACQUISITION_END = COP_DEM_GLO_30.temporal_extent.end


def registry_of(*entries: DatasetConfig) -> DatasetRegistry:
    """A registry of these entries, plus the dataset each of them draws below its ``min_zoom`` (plan M5-30b §4.8) or
    shows the coverage of (``coverage.same_as``, M5-47), and the providers of those read with a user's key.

    A test that builds a registry of one released entry would otherwise fail the checks of ``overview_substitute`` and
    ``same_as``, which look for the other entry in the same registry, and of ``W3``, which looks for its provider.
    """
    named = {entry.dataset_id for entry in entries}
    wanted = {entry.viewer.overview_substitute for entry in entries if entry.viewer is not None}
    wanted |= {entry.coverage.same_as for entry in entries}
    extra = tuple(REGISTRY.get(name) for name in sorted(name for name in wanted if name and name not in named))
    providers = {
        entry.access.account_provider: REGISTRY.providers[entry.access.account_provider]
        for entry in entries
        if entry.access.account_paths and entry.access.account_provider in REGISTRY.providers
    }
    return DatasetRegistry((*entries, *extra), providers=providers)
