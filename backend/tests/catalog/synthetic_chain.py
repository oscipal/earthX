"""One synthetic source per registry entry, for onboarding checklist point 9.

Point 9 in its v1 wording (D4) is the chain **search → display → clipped
download**, run against fixtures. Running it per registry entry means the chain
has to work out what a given entry needs, and there are exactly two things that
differ: which adapter answers a search, and which reader opens the bytes. Both
follow from the entry itself, so this module dispatches on it rather than on the
dataset id — a third dataset in either format gets point 9 without a line here.

What is synthetic and what is real, precisely:

* **Real:** the entry, its adapter, the search request the adapter builds from
  the endpoint, the tile and download routes, the gateway allowlist, the
  ``check_url`` on every address, the readers, and the rendering.
* **Synthetic:** the answers. The search comes back from an
  ``httpx.MockTransport``, and the asset is a file written on the spot: from
  the entry's fixture description under ``tests/fixtures/synthetic/`` where it
  has one (V3; a tiled COG, or the day of a NetCDF file, V8), else by a module
  of its format (`mini_cog.py`, `mini_zarr_composite.py`, …).
* **Replaced, and only this:** ``asset_hosts`` on the entry's copy, so the
  synthetic store's host is the one the allowlist admits. The endpoint stays the
  real one, so the adapter builds the URL it really builds.

Both synthetic stores sit on the same ground in the same UTM zone, which is why
one AOI and one tile serve either format.
"""

from __future__ import annotations

import asyncio
import concurrent.futures
import math
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

import httpx
import pytest
from rasterio.warp import transform_bounds
from rio_tiler.constants import WEB_MERCATOR_TMS, WGS84_CRS

from earthx.adapters import bev_atom
from earthx.adapters.stac_api import STATE_PROPERTY, TILE_PROPERTY, dialect_of, normalize_for
from earthx.catalog.registry import (
    AdapterKind,
    DataFormat,
    DatasetConfig,
    DatasetRegistry,
    Georeferencing,
    ItemHolding,
    ViewerInfo,
)
from earthx.gateway import Gateway, Policy, check_url, host_of
from tests.catalog import synthetic_raster
from tests.catalog.entries import registry_of
from tests.catalog.synthetic_raster import Description
from tests.earthx.readers import (
    mini_cog,
    mini_gcp,
    mini_netcdf,
    mini_zarr,
    mini_zarr_composite,
)

if TYPE_CHECKING:
    from tests.earthx.discovery.mini_archive import Archive

#: The one host both synthetic stores live on.
HOST = mini_zarr.HOST

#: The item every chain searches for and then renders.
ITEM_ID = "SYNTH_CHAIN_20260102T100000"

#: What the mini stores have in common: UTM 32N, upper left at the same corner.
CRS = mini_zarr.ITEM_CRS

#: href, bounds in :data:`CRS`, the ground sample distance and a reader of the
#: read log. The `gsd` (M3-18) is each format's own real resolution constant,
#: not invented: without it on the item, the download route's size estimate
#: (`access.download.plan_outputs`, F1) falls back to its conservative worst
#: case and refuses even this chain's small AOI.
_Asset = tuple[str, tuple[float, ...], float, Callable[[], list[str]]]

#: What the synthetic source of an adapter hands the chain: the entry's copy on the synthetic host, the item the
#: materialization writes, and a gateway answering as the source with its request log.
_Source = tuple[DatasetConfig, dict[str, Any], Gateway, list[httpx.Request]]

#: The fixture description of every entry that has one, by dataset id (adr/0031 §5.2, V3).
DESCRIPTIONS = synthetic_raster.read_descriptions()


class UnsupportedFormat(Exception):
    """No synthetic asset for this format — the right answer, not a skip.

    A dataset in a third format must not pass point 9 quietly just because the
    chain has nothing to run it against.
    """


@dataclass(frozen=True)
class Chain:
    """Everything one run of the chain needs, already wired to one entry."""

    config: DatasetConfig
    registry: DatasetRegistry
    item: dict[str, Any]
    #: The asset key as a tile URL carries it — the entry's own standard
    #: visualisation (checklist point 8), so display uses what the registry says.
    render_asset: str
    aoi: dict[str, Any]
    tile: tuple[int, int, int]
    gateway: Gateway
    #: Every search request the adapter sent, in order.
    searched: list[httpx.Request]
    #: The asset addresses the read path fetched, read at call time. A callable
    #: rather than a list, because the two formats keep their log in different
    #: shapes and both fill it *while* the chain runs.
    read_addresses: Callable[[], list[str]]

    @property
    def dataset_id(self) -> str:
        return self.config.dataset_id


def item_asset_key(config: DatasetConfig, render_asset: str) -> str:
    """The key the *item* carries, from the key a *tile URL* carries.

    For a Zarr entry with a separator the two differ: the item names a group
    (``SR_10m``) and the URL names group and variables (``SR_10m:b04,b03,b02``,
    M2-09b F2). Everywhere else they are the same string.
    """
    separator = config.zarr.variable_separator if config.zarr else None
    return render_asset.split(separator)[0] if separator else render_asset


def build(config: DatasetConfig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Chain:
    """A chain for one registry entry, or :class:`UnsupportedFormat`."""
    if config.default_render is None:
        # Point 8 has already fallen for such an entry; point 9 would then be
        # testing an asset key this module invented.
        raise UnsupportedFormat(f"{config.dataset_id} has no standard visualisation to display")
    render_asset = config.default_render.assets[0]

    description = DESCRIPTIONS.get(config.dataset_id)
    if description is not None:
        return _build_described(config, description, render_asset, tmp_path, monkeypatch)

    if config.source.item_holding is ItemHolding.MATERIALIZED:
        # M3-11b F9: link 1 is *creation*, not search — a materialized entry has no search API to answer one. Its item
        # comes from the adapter over a synthetic source, which a fixture description describes.
        raise UnsupportedFormat(
            f"{config.dataset_id}: no fixture description under tests/fixtures/synthetic/, and no synthetic chain for"
            " a materialized entry without one"
        )

    if config.georeferencing is Georeferencing.GCP_TPS:
        href, bounds, gsd, read_addresses = _gcp_asset(tmp_path, monkeypatch)
    elif config.format is DataFormat.COG:
        href, bounds, gsd, read_addresses = _cog_asset(tmp_path, monkeypatch)
    elif config.format is DataFormat.ZARR:
        href, bounds, gsd, read_addresses = _zarr_asset(tmp_path, monkeypatch)
    else:
        raise UnsupportedFormat(f"no synthetic asset for format {config.format.value!r}")

    synthetic = replace(config, source=replace(config.source, asset_hosts=(HOST,), asset_href_rewrites=()))
    item = stac_item(item_asset_key(config, render_asset), href, bounds, gsd)
    gateway, searched = gateway_answering_search(synthetic, item)
    resolve_from_memory(monkeypatch)

    return Chain(
        config=synthetic,
        registry=registry_of(synthetic),
        item=item,
        render_asset=render_asset,
        aoi=_aoi(bounds),
        tile=_covering_tile(bounds, config.viewer),
        gateway=gateway,
        searched=searched,
        read_addresses=read_addresses,
    )


def _cog_asset(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> _Asset:
    path = mini_cog.build_mini_cog(tmp_path / "mini.tif")
    cleared = mini_cog.serve_cog(path, monkeypatch)
    side = mini_cog.SIZE * mini_cog.RESOLUTION
    bounds = (mini_cog.ORIGIN_X, mini_cog.ORIGIN_Y - side, mini_cog.ORIGIN_X + side, mini_cog.ORIGIN_Y)
    return mini_cog.ASSET_URL, bounds, mini_cog.RESOLUTION, lambda: list(cleared)


def _gcp_asset(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> _Asset:
    """A file placed by ground control points only, for an entry read through a thin-plate spline (DS-04b, Checkliste
    Punkt 9): the whole chain then runs on the TPS raster of ``readers``."""
    path = mini_gcp.build_mini_gcp(tmp_path / "mini-gcp.tif")
    cleared = mini_cog.serve_cog(path, monkeypatch)
    corners = [mini_gcp.position(row, col) for row in (0, mini_gcp.SIZE) for col in (0, mini_gcp.SIZE)]
    lons, lats = [lon for lon, _ in corners], [lat for _, lat in corners]
    bounds = transform_bounds(WGS84_CRS, CRS, min(lons), min(lats), max(lons), max(lats))
    # The step of the file in metres, as a GRD item gives it in `sar:pixel_spacing_range`.
    return mini_cog.ASSET_URL, bounds, 10.0, lambda: list(cleared)


def _zarr_asset(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> _Asset:
    """The composite store, because its variables are the ones the Zarr
    entry's standard visualisation names (``b04``, ``b03``, ``b02``)."""
    root = mini_zarr_composite.build_mini_zarr_composite(tmp_path / "mini.zarr")
    requests = mini_zarr_composite.serve_store(root, monkeypatch)
    side = mini_zarr_composite.SIZE * mini_zarr_composite.RESOLUTION_M
    bounds = (
        mini_zarr_composite.ORIGIN_X,
        mini_zarr_composite.ORIGIN_Y - side,
        mini_zarr_composite.ORIGIN_X + side,
        mini_zarr_composite.ORIGIN_Y,
    )
    # Every byte of a Zarr read is a gateway request, so the request log *is* the
    # list of fetched addresses — a stronger statement than the COG side can make,
    # where GDAL owns the socket (readers/cog.py docstring, KLAERUNGEN B8).
    href = f"{mini_zarr.BASE_URL}/{mini_zarr_composite.GROUP}"
    return href, bounds, mini_zarr_composite.RESOLUTION_M, lambda: [str(request.url) for request in requests]


def stac_item(asset_key: str, href: str, bounds: tuple[float, ...], gsd: float) -> dict[str, Any]:
    """The item the synthetic source answers with.

    It carries a real footprint in WGS84, because the download route filters the
    given items by their geometry before it opens anything (M2-06) — an item
    without one is not a stand-in for a scene, it is a scene that is nowhere.
    """
    west, south, east, north = transform_bounds(CRS, WGS84_CRS, *bounds)
    ring = [[west, south], [east, south], [east, north], [west, north], [west, south]]
    return {
        "id": ITEM_ID,
        "type": "Feature",
        "stac_version": "1.0.0",
        "collection": "synthetic",
        "bbox": [west, south, east, north],
        "geometry": {"type": "Polygon", "coordinates": [ring]},
        "properties": {
            # `datetime` and `grid:code` are what both entries group by
            # (earthx:viewer, D19), so the grouping key of the viewer can be
            # built from this item without a second fixture.
            "datetime": "2026-01-02T10:00:00Z",
            "grid:code": "MGRS-32TNS",
            # The pass Sentinel-1 GRD groups by (DS-04 plan F3).
            "s1:datatake_id": "12345",
            # The Zarr store carries no CRS of its own (adr/0007 §3.4); for the
            # COG it is redundant and harmless.
            "proj:code": CRS,
            # M3-18's download size estimate (`plan_outputs`, F1) falls back here
            # for a Zarr composite key (`SR_10m:b04,b03,b02`), which never matches
            # the bare group name this item's own `assets` carries — the same
            # fallback the `properties.gsd` of a Zarr item serves
            # (plan §3), not this fixture's own workaround.
            "gsd": gsd,
        },
        "assets": {asset_key: {"href": href, "gsd": gsd}},
        "links": [],
    }


def gateway_answering_search(
    config: DatasetConfig, item: dict[str, Any]
) -> tuple[Gateway, list[httpx.Request]]:
    """A gateway that answers any search with one page holding ``item``."""
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(
            200,
            json={
                "type": "FeatureCollection",
                "stac_version": "1.0.0",
                "features": [item],
                "numberMatched": 1,
                "links": [],
            },
        )

    async def sleep(seconds: float) -> None:
        return None

    # The entry's own endpoint, so the adapter's real URL building is what gets
    # cleared — not a host this module invented.
    policy = Policy(allowed_hosts=frozenset({HOST, host_of(config.source.endpoint)}))
    return (
        Gateway(policy, transport=httpx.MockTransport(handler), resolve=mini_zarr.from_memory, sleep=sleep),
        seen,
    )


def resolve_from_memory(monkeypatch: pytest.MonkeyPatch) -> None:
    """Both readers resolve from memory. ``tests/conftest.py`` forbids a real lookup."""
    for module in ("earthx.readers.cog", "earthx.readers.zarr_reader"):
        monkeypatch.setattr(
            f"{module}.check_url",
            lambda url, policy, **_: check_url(url, policy, resolve=mini_zarr.from_memory),
        )


def _aoi(bounds: tuple[float, ...]) -> dict[str, Any]:
    """A small box in the middle of the data, as WGS84 GeoJSON."""
    return aoi_wgs84(transform_bounds(CRS, WGS84_CRS, *bounds))


def aoi_wgs84(bounds: tuple[float, float, float, float]) -> dict[str, Any]:
    """The same shrink-to-quarter box as :func:`_aoi`, for bounds already in WGS84
    (the DEM branch, whose nominal cell needs no transform, M3-11b F3)."""
    west, south, east, north = bounds
    dx, dy = (east - west) / 4, (north - south) / 4
    left, right = west + dx, east - dx
    bottom, top = south + dy, north - dy
    return {
        "type": "Polygon",
        "coordinates": [[[left, bottom], [right, bottom], [right, top], [left, top], [left, bottom]]],
    }


def _covering_tile(bounds: tuple[float, ...], viewer: ViewerInfo | None) -> tuple[int, int, int]:
    """A web-mercator tile over the middle of the data, at a level the entry releases.

    The finest released level, which is what a client asks for once it has zoomed
    in (`earthx:viewer`, M2-10). The level has to come from the entry rather than
    from the grid: since M2-10 the tile route refuses anything outside the released
    range, so a chain that picked the first level fitting the synthetic store would
    prove nothing about the dataset — it would test a request no client may send.

    A tile that *contains* the centre always intersects the data, so the finest
    released level always answers; whether it is filled edge to edge is not what
    point 9 is about.
    """
    return _covering_tile_wgs84(transform_bounds(CRS, WGS84_CRS, *bounds), viewer)


def _covering_tile_wgs84(bounds: tuple[float, float, float, float], viewer: ViewerInfo | None) -> tuple[int, int, int]:
    """The same search as :func:`_covering_tile`, for bounds already in WGS84."""
    west, south, east, north = bounds
    centre = ((west + east) / 2, (south + north) / 2)
    lowest = WEB_MERCATOR_TMS.minzoom if viewer is None else viewer.min_zoom
    finest = WEB_MERCATOR_TMS.maxzoom if viewer is None else viewer.max_zoom
    for zoom in range(finest, lowest - 1, -1):
        tile = WEB_MERCATOR_TMS.tile(*centre, zoom)
        tile_bounds = WEB_MERCATOR_TMS.bounds(tile)
        if tile_bounds.left < east and tile_bounds.right > west:
            if tile_bounds.bottom < north and tile_bounds.top > south:
                return (zoom, tile.x, tile.y)
    raise AssertionError("no released level of the grid touches the synthetic store")


# --------------------------------------------------------------------------------
# Entries with a fixture description (V3): the raster from the description, the answers from the adapter's source.
# --------------------------------------------------------------------------------

#: The widest side of the clipped download in pixels of the item's resolution: well under the limits of
#: `access.download` for every data type, and still several pixels of the synthetic raster.
DOWNLOAD_SIDE_PX = 1000


def download_aoi(bounds: tuple[float, float, float, float], gsd: float) -> dict[str, Any]:
    """A box in the middle of ``bounds`` (WGS84): the middle half, at most :data:`DOWNLOAD_SIDE_PX` of ``gsd`` metres a
    side, so that a clip at the resolution of the item stays under the download limit (plan V3 §4.1)."""
    west, south, east, north = bounds
    centre_x, centre_y = (west + east) / 2, (south + north) / 2
    half_m = DOWNLOAD_SIDE_PX * gsd / 2
    half_y = min((north - south) / 4, half_m / 111_320)
    half_x = min((east - west) / 4, half_m / (111_320 * math.cos(math.radians(centre_y))))
    left, right, bottom, top = centre_x - half_x, centre_x + half_x, centre_y - half_y, centre_y + half_y
    return {
        "type": "Polygon",
        "coordinates": [[[left, bottom], [right, bottom], [right, top], [left, top], [left, bottom]]],
    }


def _on_host(config: DatasetConfig, endpoint: str | None = None) -> DatasetConfig:
    """The entry's copy whose assets lie on the synthetic host, and its endpoint there where the source is one host."""
    source = replace(config.source, asset_hosts=(HOST,), asset_href_rewrites=())
    if endpoint is not None:
        source = replace(source, endpoint=endpoint)
    return replace(config, source=source)


async def _no_sleep(seconds: float) -> None:
    return None


def _answering(config: DatasetConfig, handler: Callable[[httpx.Request], httpx.Response]) -> tuple[Gateway, list[httpx.Request]]:
    """A gateway whose every request is logged and answered by ``handler``, on the synthetic host and the endpoint."""
    seen: list[httpx.Request] = []

    def logged(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return handler(request)

    policy = Policy(allowed_hosts=frozenset({HOST, host_of(config.source.endpoint)}))
    transport = httpx.MockTransport(logged)
    return Gateway(policy, transport=transport, resolve=mini_zarr.from_memory, sleep=_no_sleep), seen


def _ring(bounds: tuple[float, float, float, float]) -> list[list[float]]:
    west, south, east, north = bounds
    return [[west, south], [east, south], [east, north], [west, north], [west, south]]


def dem_item(
    name: str, bbox: tuple[float, float, float, float], *, config: DatasetConfig, gsd: float
) -> dict[str, Any]:
    """A DEM-shaped item, hand-built like :func:`stac_item` is for a federated entry: no `datetime`, a
    `start_/end_datetime` period instead (M3-11b F1), and its geometry the tile's own *nominal* cell (F3)."""
    west, south, east, north = bbox
    href = f"{config.source.endpoint}/{name}/{name}.tif"
    return {
        "id": name,
        "type": "Feature",
        "stac_version": "1.0.0",
        "collection": config.dataset_id,
        "bbox": [west, south, east, north],
        "geometry": {"type": "Polygon", "coordinates": [_ring(bbox)]},
        "properties": {
            "datetime": None,
            "start_datetime": "2010-12-01T00:00:00Z",
            "end_datetime": "2015-01-31T23:59:59Z",
            "gsd": gsd,
            "proj:code": "EPSG:4326",
        },
        "assets": {"data": {"href": href, "gsd": gsd}},
        "links": [],
    }


def gateway_answering_materialize(config: DatasetConfig, item: dict[str, Any]) -> tuple[Gateway, list[httpx.Request]]:
    """A gateway that answers `tileList.txt`, `blacklist.txt` and the bucket listing with exactly the one tile `item`
    names — enough for `adapters.materialize_items` to build that same item for real."""
    name = item["id"]

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("/tileList.txt"):
            return httpx.Response(200, content=f"{name}\r\n".encode(), headers={"etag": '"synthetic"'})
        if path.endswith("/blacklist.txt"):
            return httpx.Response(200, content=b"")
        body = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/">'
            f"<CommonPrefixes><Prefix>{name}/</Prefix></CommonPrefixes>"
            "</ListBucketResult>"
        ).encode()
        return httpx.Response(200, content=body)

    return _answering(config, handler)


def _cop_dem_source(config: DatasetConfig, description: Description, gsd: float) -> _Source:
    # Only the host has to match what the adapter builds an href from (`endpoint/<name>/<name>.tif`): the seam of
    # `synthetic_raster.serve` answers every cleared address with the one file.
    synthetic = _on_host(config, endpoint=f"https://{HOST}")
    item = dem_item(_required(description, "id"), description.bounds_wgs84, config=synthetic, gsd=gsd)
    return (synthetic, item, *gateway_answering_materialize(synthetic, item))


def worldcover_key(config: DatasetConfig, tile: str) -> tuple[str, str]:
    """The item id and the object key of the map of ``tile`` in the state of ``config``."""
    version, year = config.source.source_collection_id.split("/")
    return f"ESA_WorldCover_10m_{year}_{version}_{tile}", f"{version}/{year}/map/ESA_WorldCover_10m_{year}_{version}_{tile}_Map.tif"


def gateway_answering_worldcover(
    config: DatasetConfig, tile: str, bounds: tuple[float, float, float, float]
) -> tuple[Gateway, list[httpx.Request]]:
    """A gateway that answers the WorldCover grid and the listing of the state's map files with exactly ``tile``
    (M5-07), enough for `adapters.materialize_items` to build its item for real."""
    _, key = worldcover_key(config, tile)
    feature = {"properties": {"ll_tile": tile}, "geometry": {"type": "Polygon", "coordinates": [_ring(bounds)]}}
    grid = {"type": "FeatureCollection", "features": [feature]}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/esa_worldcover_grid.geojson"):
            return httpx.Response(200, json=grid, headers={"etag": '"synthetic"'})
        body = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/">'
            f"<Contents><Key>{key}</Key></Contents></ListBucketResult>"
        ).encode()
        return httpx.Response(200, content=body)

    return _answering(config, handler)


def _worldcover_source(config: DatasetConfig, description: Description, gsd: float) -> _Source:
    from earthx.adapters.esa_worldcover_bucket import _item as worldcover_item

    synthetic = _on_host(config, endpoint=f"https://{HOST}")
    tile = _required(description, "tile")
    item_id, key = worldcover_key(synthetic, tile)
    item = worldcover_item(item_id, key, description.bounds_wgs84, config=synthetic)
    return (synthetic, item, *gateway_answering_worldcover(synthetic, tile, description.bounds_wgs84))


def fsdi_feature(config: DatasetConfig, description: Description) -> dict[str, Any]:
    """The item of the description as the FSDI writes it (M5-08 plan §2): each asset keyed by its file name, one asset
    per rule of ``source.asset_keys``, all on the synthetic host."""
    item_id = _required(description, "id")
    when = description.datetime or datetime(2025, 1, 1, tzinfo=UTC)
    west, south, east, north = description.bounds_wgs84
    epsg = description.epsg
    assets = {}
    for index, rule in enumerate(config.source.asset_keys):
        name = f"{item_id}_{rule.gsd}_{epsg}.{'tif' if 'geotiff' in rule.media_type else 'xyz.zip'}"
        assets[name] = {
            "href": f"https://{HOST}/{config.source.source_collection_id}/{item_id}/{name}",
            "type": rule.media_type,
            "gsd": rule.gsd,
            "proj:epsg": epsg,
            "file:checksum": f"1220{index:0>64}",
        }
    return {
        "type": "Feature",
        "stac_version": "1.0.0",
        "id": item_id,
        "collection": config.source.source_collection_id,
        "bbox": [west, south, east, north],
        "geometry": {"type": "Polygon", "coordinates": [_ring((west, south, east, north))]},
        "properties": {
            "datetime": when.isoformat().replace("+00:00", "Z"),
            "created": "2026-01-01T00:00:00Z",
            "updated": "2026-01-01T00:00:00Z",
        },
        "assets": assets,
        "links": [],
    }


def gateway_answering_stac_materialize(
    config: DatasetConfig, feature: dict[str, Any]
) -> tuple[Gateway, list[httpx.Request]]:
    """A gateway that answers the collection with an ETag and the search with one page holding ``feature``, enough for
    `adapters.materialize_items` over a STAC API (M5-08b) to build the item for real."""

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.method == "GET" and path.endswith(f"/collections/{config.source.source_collection_id}"):
            collection = {"id": config.source.source_collection_id, "updated": "2026-01-01T00:00:00Z"}
            return httpx.Response(200, json=collection, headers={"etag": '"synthetic"'})
        if request.method == "POST" and path.endswith("/search"):
            return httpx.Response(200, json={"type": "FeatureCollection", "features": [feature], "links": []})
        raise AssertionError(f"the synthetic STAC API has no answer for {request.method} {request.url}")

    return _answering(config, handler)


def _fsdi_source(config: DatasetConfig, description: Description, gsd: float) -> _Source:
    """The item as the materialization over the STAC API writes it (M5-08b): the fixed keys, our collection, and where
    the entry chooses a state per tile, the tile and the state. Link 1 of the end-to-end test runs the real
    materialization against the same gateway and compares its item with this one, so the two cannot drift apart."""
    synthetic = _on_host(config, endpoint=f"https://{HOST}/api/stac/v1")
    feature = fsdi_feature(synthetic, description)
    item = normalize_for(dialect_of(synthetic), synthetic, feature)
    properties = item["properties"]
    states = synthetic.source.item_states
    if states is not None:
        properties = {**properties, TILE_PROPERTY: states.tile_of(feature["id"]), STATE_PROPERTY: states.rule.value}
    item = {**item, "collection": synthetic.dataset_id, "links": [], "properties": properties}
    return (synthetic, item, *gateway_answering_stac_materialize(synthetic, feature))


#: The paths of the ATOM service of the BEV the synthetic source answers (M5-09).
ATOM_SERVICE_PATH = "/geonetwork/srv/atom/describe/service"
ATOM_DATASET_PATH = "/geonetwork/srv/atom/describe/dataset"
#: A made-up DOI in the form the feed carries (M5-09 plan §2.4).
ATOM_DOI = "10.48677/00000000-0000-4000-8000-000000000000"


def atom_href(config: DatasetConfig, tile: str, day: date) -> str:
    """The file of a tile as the dataset feed links it; `bev_atom.file_of` reads model, date and tile from the path."""
    model = bev_atom._model(config)
    return f"https://{HOST}/download/ALS/{model}/{day.strftime('%Y%m%d')}/ALS_{model}_{tile}.tif"


def gateway_answering_atom_materialize(
    config: DatasetConfig, tile: str, day: date
) -> tuple[Gateway, list[httpx.Request]]:
    """A gateway that answers the service feed with the one tile and its dataset feed with its file, enough for
    `adapters.materialize_items` over the ATOM service (M5-09) to build the item for real."""
    namespaces = (
        'xmlns="http://www.w3.org/2005/Atom" xmlns:inspire_dls="http://inspire.ec.europa.eu/schemas/inspire_dls/1.0"'
    )
    href = atom_href(config, tile, day)
    title = f"ALS {bev_atom._model(config)} {tile} Höhenraster 1m Stichtag {day.strftime('%d.%m.%Y')}"
    service = (
        f"<feed {namespaces}><entry><title>{title}</title><updated>2025-10-01T00:00:00Z</updated>"
        "<inspire_dls:spatial_dataset_identifier_code>"
        f"https://doi.org/{ATOM_DOI}</inspire_dls:spatial_dataset_identifier_code>"
        f'<link rel="alternate" type="application/atom+xml" href="https://{HOST}{ATOM_DATASET_PATH}"/></entry></feed>'
    )
    dataset = f'<feed {namespaces}><entry><link rel="alternate" type="image/tiff" href="{href}"/></entry></feed>'

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == ATOM_SERVICE_PATH:
            return httpx.Response(200, content=service.encode())
        if request.url.path == ATOM_DATASET_PATH:
            return httpx.Response(200, content=dataset.encode())
        if request.method == "HEAD" and request.url.path == httpx.URL(href).path:
            # The version of an input without `file:checksum` is the ETag of the file (plan §2.4).
            return httpx.Response(200, headers={"etag": '"synthetic-atom"'})
        raise AssertionError(f"the synthetic ATOM service has no answer for {request.method} {request.url}")

    return _answering(config, handler)


def _atom_source(config: DatasetConfig, description: Description, gsd: float) -> _Source:
    """The item as the materialization over the ATOM service writes it (M5-09); link 1 compares the two."""
    synthetic = _on_host(config, endpoint=f"https://{HOST}{ATOM_SERVICE_PATH}?uuid=synthetic")
    tile = _required(description, "tile")
    day = _required(description, "datetime").date()
    item = bev_atom.tile_item(synthetic, tile=tile, day=day, href=atom_href(synthetic, tile, day), doi=ATOM_DOI)
    return (synthetic, item, *gateway_answering_atom_materialize(synthetic, tile, day))


#: The synthetic source of each adapter an entry with a description can name. A new entry of one of these adapters
#: needs only its description; a new adapter is preparatory work, not onboarding (adr/0031 §9 case 2).
DESCRIBED_SOURCES: dict[AdapterKind, Callable[[DatasetConfig, Description, float], _Source]] = {
    AdapterKind.COP_DEM_BUCKET: _cop_dem_source,
    AdapterKind.ESA_WORLDCOVER_BUCKET: _worldcover_source,
    AdapterKind.FSDI_STAC_V1: _fsdi_source,
    AdapterKind.BEV_ATOM: _atom_source,
}


def _required(description: Description, key: str) -> Any:
    value = {"id": description.item_id, "tile": description.tile, "datetime": description.datetime}[key]
    if value is None:
        raise UnsupportedFormat(f"the fixture description of {description.dataset_id} names no item.{key}")
    return value


def _build_described(
    config: DatasetConfig, description: Description, render_asset: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Chain:
    if config.format is DataFormat.NETCDF_REFS:
        return _build_described_grid(config, description, render_asset, tmp_path, monkeypatch)
    if config.format is not DataFormat.COG:
        raise UnsupportedFormat(f"no synthetic raster from a description for format {config.format.value!r}")
    source = DESCRIBED_SOURCES.get(config.source.adapter)
    if source is None:
        raise UnsupportedFormat(f"no synthetic source for adapter {config.source.adapter.value!r}")
    if render_asset not in description.assets:
        raise UnsupportedFormat(f"the fixture description of {config.dataset_id} does not describe {render_asset!r}")
    path = synthetic_raster.write_asset(description, render_asset, tmp_path / f"{config.dataset_id}.tif")
    read_addresses = synthetic_raster.serve(path, monkeypatch)
    gsd = min(config.gsd)
    synthetic, item, gateway, searched = source(config, description, gsd)
    resolve_from_memory(monkeypatch)
    bounds = description.bounds_wgs84
    return Chain(
        config=synthetic,
        registry=registry_of(synthetic),
        item=item,
        render_asset=render_asset,
        aoi=download_aoi(bounds, gsd),
        tile=_covering_tile_wgs84(bounds, config.viewer),
        gateway=gateway,
        searched=searched,
        read_addresses=lambda: list(read_addresses),
    )


def grid_archive(
    config: DatasetConfig, description: Description, quantity: str, directory: Path
) -> tuple[Archive, bytes, DatasetConfig]:
    """The synthetic archive of a MeteoSwiss entry (M5-11 PR 2): the file of ``quantity`` written from the description
    (V8) as the annual file of its day, behind a fake host. Returns the archive, the bytes of the file and the entry's
    copy on that host."""
    from earthx.discovery import meteoswiss_grid
    from tests.earthx.discovery import mini_archive

    if config.source.adapter is not AdapterKind.METEOSWISS_GRID:
        raise UnsupportedFormat(f"no synthetic source for the grid of adapter {config.source.adapter.value!r}")
    if quantity not in description.assets or quantity not in meteoswiss_grid.PRODUCTS:
        raise UnsupportedFormat(
            f"the fixture description of {config.dataset_id} does not describe {quantity!r}, or it is no quantity of"
            " MeteoSwiss"
        )
    day = _required(description, "datetime")
    body = synthetic_raster.write_grid(description, quantity, directory / f"{config.dataset_id}.nc").read_bytes()
    archive = mini_archive.Archive({mini_archive.name(quantity, meteoswiss_grid.PRODUCTS[quantity].grid, day.year): body})
    return archive, body, mini_archive.entry(config)


def _build_described_grid(
    config: DatasetConfig, description: Description, render_asset: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Chain:
    """A MeteoSwiss entry: one day of an annual file in a synthetic archive, read through its references. The item is
    the one the real materialization writes from that archive, so the two cannot drift apart."""
    from tests.earthx.discovery import mini_archive

    archive, body, synthetic = grid_archive(config, description, render_asset, tmp_path)
    source = mini_netcdf.Source(body)
    source.serve_readers(monkeypatch)

    with concurrent.futures.ThreadPoolExecutor(1) as pool:
        item = pool.submit(asyncio.run, mini_archive.materialized_items(archive, synthetic)).result()[0]
    archive.seen.clear()
    bounds = tuple(item["bbox"])
    return Chain(
        config=synthetic,
        registry=registry_of(synthetic),
        item=item,
        render_asset=render_asset,
        aoi=aoi_wgs84(bounds),
        tile=_covering_tile_wgs84(bounds, config.viewer),
        gateway=archive.gateway(),
        searched=archive.seen,
        read_addresses=lambda: [str(request.url) for request in source.seen],
    )
