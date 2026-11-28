"""Synthetic rasters from the fixture description of an entry (adr/0031 §5.2, §10.2; V3).

A full entry brings a description of its synthetic raster, ``backend/tests/fixtures/synthetic/<id>.yaml``: grid,
data type, nodata, values and the tile the adapter names. The raster is written from it when a test runs, so the
repository holds no pixels and a new entry needs no Python module of its own (docs/plans/m5/v3-allgemeine-pruefungen.md
§3). Every value is invented: the tile of a COG lies outside the real grid, the cells of a grid are a small piece of
it, and the heights, classes and quantities are random.

Two layouts, by the keys of ``raster``: ``size``, ``blocksize`` and ``compress`` describe a tiled COG (the entries of
format ``cog``); ``columns`` and ``rows`` describe the grid of one day of a NetCDF file read through its chunk
references (the entries of format ``netcdf-refs``; docs/plans/m5/v8-meteo-grid.md §4).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from pathlib import Path
from typing import Any

import numpy
import pytest
import rasterio
from rasterio.crs import CRS
from rasterio.errors import CRSError
from rasterio.transform import from_origin
from rasterio.warp import transform_bounds
from rio_cogeo.cogeo import cog_translate
from rio_cogeo.profiles import cog_profiles

from earthx.catalog.entry_files import EntryFileError, read_yaml
from earthx.catalog.registry import DataFormat, DatasetConfig
from tests.earthx.readers import mini_netcdf

FIXTURES_DIR = Path(__file__).resolve().parents[1] / "fixtures" / "synthetic"

_FILE_KEYS = {"dataset_id", "item", "raster", "assets"}
_ITEM_KEYS = {"id", "tile", "datetime"}
_RASTER_KEYS = {"crs", "bounds", "seed"}
_TILED_KEYS = {"size", "blocksize", "compress"}
_GRID_KEYS = {"columns", "rows"}
_ASSET_KEYS = {"dtype", "nodata", "values", "classes", "nodata_corner", "scale", "offset", "area_or_point"}
_DTYPES = ("uint8", "uint16", "int16", "uint32", "int32", "float32", "float64")
_COMPRESSIONS = ("deflate", "lzw")
#: The layout of the raster of each format a description can stand for.
TILED, GRID = "tiled", "grid"
LAYOUT_OF = {DataFormat.COG: TILED, DataFormat.NETCDF_REFS: GRID}
#: The grid of a NetCDF file is the LV95 grid of the sources it imitates (`mini_netcdf.build`), in cells of equal size.
_GRID_CRS = "EPSG:2056"


class DescriptionError(Exception):
    """A fixture description that cannot be read; names the file and the key, never a value."""


@dataclass(frozen=True, slots=True)
class AssetDescription:
    """One asset: its data type, nodata and either a range of values or the classes it holds."""

    key: str
    dtype: str
    nodata: float | None
    values: tuple[float, float] | None
    classes: tuple[int, ...] | None
    nodata_corner: int
    scale: float | None
    offset: float | None
    area_or_point: str | None


@dataclass(frozen=True, slots=True)
class Description:
    """The synthetic raster of one entry and the item an adapter builds over it."""

    dataset_id: str
    item_id: str | None
    tile: str | None
    datetime: datetime | None
    crs: str
    bounds: tuple[float, float, float, float]
    columns: int
    rows: int
    #: Only the tiled layout has blocks and a compression.
    blocksize: int | None
    compress: str | None
    seed: int
    assets: Mapping[str, AssetDescription]

    @property
    def layout(self) -> str:
        return TILED if self.blocksize is not None else GRID

    @property
    def bounds_wgs84(self) -> tuple[float, float, float, float]:
        if CRS.from_user_input(self.crs) == CRS.from_epsg(4326):
            return self.bounds
        return tuple(transform_bounds(self.crs, "EPSG:4326", *self.bounds))  # type: ignore[return-value]

    @property
    def epsg(self) -> int | None:
        return CRS.from_user_input(self.crs).to_epsg()

    @property
    def resolution(self) -> float:
        return (self.bounds[2] - self.bounds[0]) / self.columns


def _mapping(data: Any, keys: set[str], where: str, *, required: set[str]) -> Mapping[str, Any]:
    if not isinstance(data, Mapping):
        raise DescriptionError(f"{where} is a mapping")
    unknown = sorted(set(data) - keys)
    missing = sorted(required - set(data))
    if unknown or missing:
        raise DescriptionError(f"{where}: unknown keys {unknown}, missing keys {missing}")
    return data


def _number(value: Any, where: str) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise DescriptionError(f"{where} is a number")
    return float(value)


def _whole(value: Any, where: str, *, least: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < least:
        raise DescriptionError(f"{where} is a whole number of at least {least}")
    return value


def _asset(key: str, data: Any, where: str) -> AssetDescription:
    data = _mapping(data, _ASSET_KEYS, where, required={"dtype", "nodata"})
    if data["dtype"] not in _DTYPES:
        raise DescriptionError(f"{where}.dtype is one of {', '.join(_DTYPES)}")
    if ("values" in data) == ("classes" in data):
        raise DescriptionError(f"{where} holds either values or classes")
    values = classes = None
    if "values" in data:
        pair = data["values"]
        if not isinstance(pair, list) or len(pair) != 2:
            raise DescriptionError(f"{where}.values is [min, max]")
        low, high = (_number(value, f"{where}.values") for value in pair)
        if not low < high:
            raise DescriptionError(f"{where}.values is [min, max] with min below max")
        values = (low, high)
    else:
        listed = data["classes"]
        if not isinstance(listed, list) or not listed or len(set(listed)) != len(listed):
            raise DescriptionError(f"{where}.classes lists each class once")
        classes = tuple(_whole(value, f"{where}.classes", least=0) for value in listed)
    nodata = None if data["nodata"] is None else _number(data["nodata"], f"{where}.nodata")
    area_or_point = data.get("area_or_point")
    if area_or_point not in (None, "Area", "Point"):
        raise DescriptionError(f"{where}.area_or_point is Area or Point")
    return AssetDescription(
        key=key,
        dtype=data["dtype"],
        nodata=nodata,
        values=values,
        classes=classes,
        nodata_corner=_whole(data.get("nodata_corner", 0), f"{where}.nodata_corner", least=0),
        scale=None if data.get("scale") is None else _number(data["scale"], f"{where}.scale"),
        offset=None if data.get("offset") is None else _number(data["offset"], f"{where}.offset"),
        area_or_point=area_or_point,
    )


def read_description(path: Path) -> Description:
    """The description in ``path``, checked on its own; whether it fits its entry is :func:`check_description`."""
    try:
        data = read_yaml(path)
    except EntryFileError as error:
        raise DescriptionError(str(error)) from None
    name = path.name
    data = _mapping(data, _FILE_KEYS, name, required=_FILE_KEYS)
    if data["dataset_id"] != path.stem:
        raise DescriptionError(f"{name}: dataset_id is the name of the file")
    item = _mapping(data["item"], _ITEM_KEYS, f"{name}: item", required=set())
    for key in ("id", "tile"):
        if key in item and (not isinstance(item[key], str) or not item[key]):
            raise DescriptionError(f"{name}: item.{key} is a text")
    when = None
    if "datetime" in item:
        try:
            when = datetime.fromisoformat(item["datetime"])
        except (TypeError, ValueError):
            raise DescriptionError(f"{name}: item.datetime is a timestamp of ISO 8601") from None
        if when.tzinfo is None:
            raise DescriptionError(f"{name}: item.datetime names its time zone")
    layout = _layout_of(data["raster"], name)
    keys = _RASTER_KEYS | (_TILED_KEYS if layout == TILED else _GRID_KEYS)
    raster = _mapping(data["raster"], keys, f"{name}: raster", required=keys)
    try:
        crs = CRS.from_user_input(raster["crs"])
    except (CRSError, TypeError):
        raise DescriptionError(f"{name}: raster.crs is a known CRS") from None
    bounds = raster["bounds"]
    if not isinstance(bounds, list) or len(bounds) != 4:
        raise DescriptionError(f"{name}: raster.bounds is [west, south, east, north]")
    west, south, east, north = (_number(value, f"{name}: raster.bounds") for value in bounds)
    if not (west < east and south < north):
        raise DescriptionError(f"{name}: raster.bounds is [west, south, east, north]")
    blocksize = compress = None
    if layout == TILED:
        columns = rows = _whole(raster["size"], f"{name}: raster.size", least=2)
        blocksize = _whole(raster["blocksize"], f"{name}: raster.blocksize", least=16)
        if blocksize % 16:
            raise DescriptionError(f"{name}: raster.blocksize is a multiple of 16")
        compress = raster["compress"]
        if compress not in _COMPRESSIONS:
            raise DescriptionError(f"{name}: raster.compress is one of {', '.join(_COMPRESSIONS)}")
    else:
        columns = _whole(raster["columns"], f"{name}: raster.columns", least=2)
        rows = _whole(raster["rows"], f"{name}: raster.rows", least=2)
        if crs != CRS.from_user_input(_GRID_CRS):
            raise DescriptionError(f"{name}: the raster of a grid is in {_GRID_CRS}")
        if abs((east - west) / columns - (north - south) / rows) > 1e-6 * (east - west) / columns:
            raise DescriptionError(f"{name}: raster.bounds hold columns and rows of cells of one size")
        if when is None:
            raise DescriptionError(f"{name}: item.datetime is the first day of the file of a grid")
        if when.utcoffset() != timedelta(0) or when.time() != time(0):
            raise DescriptionError(f"{name}: item.datetime of a grid is a day stamped 00:00 UTC")
    assets = data["assets"]
    if not isinstance(assets, Mapping) or not assets:
        raise DescriptionError(f"{name}: assets maps each asset key to its description")
    described = {key: _asset(key, value, f"{name}: assets.{key}") for key, value in assets.items()}
    if layout == GRID:
        for asset in described.values():
            _grid_asset(asset, f"{name}: assets.{asset.key}")
    return Description(
        dataset_id=data["dataset_id"],
        item_id=item.get("id"),
        tile=item.get("tile"),
        datetime=when,
        crs=crs.to_string(),
        bounds=(west, south, east, north),
        columns=columns,
        rows=rows,
        blocksize=blocksize,
        compress=compress,
        seed=_whole(raster["seed"], f"{name}: raster.seed", least=0),
        assets=described,
    )


def _layout_of(raster: Any, name: str) -> str:
    """The layout the keys of ``raster`` name: ``size`` a tiled COG, ``columns`` the grid of a NetCDF file."""
    if not isinstance(raster, Mapping):
        raise DescriptionError(f"{name}: raster is a mapping")
    if "size" in raster and "columns" not in raster:
        return TILED
    if "columns" in raster and "size" not in raster:
        return GRID
    raise DescriptionError(f"{name}: raster holds either size (a tiled COG) or columns and rows (a grid)")


def _grid_asset(asset: AssetDescription, where: str) -> None:
    """What the writer of a NetCDF file takes: one array of float32 with a range of values and a fill value."""
    if asset.dtype != "float32":
        raise DescriptionError(f"{where}.dtype of a grid is float32")
    if asset.values is None or asset.nodata is None:
        raise DescriptionError(f"{where} of a grid holds values and nodata")
    if asset.scale is not None or asset.offset is not None or asset.area_or_point is not None:
        raise DescriptionError(f"{where} of a grid has no scale, offset or area_or_point")


def read_descriptions(directory: Path = FIXTURES_DIR) -> dict[str, Description]:
    """Every description of ``directory`` by its dataset id; a README may lie beside them, nothing else."""
    found = {}
    for path in sorted(directory.iterdir()):
        if path.name == "README.md":
            continue
        if path.is_dir() or path.suffix != ".yaml":
            raise DescriptionError(f"{path.name}: only <dataset id>.yaml files and a README belong here")
        description = read_description(path)
        found[description.dataset_id] = description
    return found


def required_assets(config: DatasetConfig) -> set[str]:
    """The asset keys a description of ``config`` has to hold: the standard visualisation and the mask."""
    keys = set(config.default_render.assets) if config.default_render else set()
    if config.mask is not None:
        keys.add(config.mask.asset)
    return keys


def check_description(description: Description, config: DatasetConfig) -> list[str]:
    """What keeps ``description`` from fitting ``config``; the findings name keys, never values."""
    found = []
    missing = sorted(required_assets(config) - set(description.assets))
    if missing:
        found.append(f"{config.dataset_id}: the assets {missing} of the entry are not described")
    known = set(config.band_units) | required_assets(config)
    if config.source.asset_keys:
        known |= {rule.key for rule in config.source.asset_keys}
    foreign = sorted(key for key in description.assets if key not in known)
    if foreign:
        found.append(f"{config.dataset_id}: the described assets {foreign} are no assets of the entry")
    legend = {entry.value for entry in config.mask.classes} if config.mask is not None else set()
    for asset in description.assets.values():
        if asset.classes is not None and not set(asset.classes) <= legend:
            found.append(f"{config.dataset_id}: assets.{asset.key}.classes holds classes outside mask.classes")
    expected = LAYOUT_OF.get(config.format)
    if expected is None or description.layout != expected:
        found.append(
            f"{config.dataset_id}: the raster is described as {description.layout}, which does not fit the format"
            f" {config.format.value}"
        )
    west, south, east, north = description.bounds_wgs84
    ewest, esouth, eeast, enorth = config.spatial_extent.bbox
    if not (ewest <= west and esouth <= south and east <= eeast and north <= enorth):
        found.append(f"{config.dataset_id}: raster.bounds lie outside spatial_extent.bbox of the entry")
    return found


def _data(description: Description, asset: AssetDescription) -> numpy.ndarray:
    generator = numpy.random.default_rng(seed=description.seed)
    shape = (1, description.rows, description.columns)
    if asset.classes is not None:
        data = generator.choice(asset.classes, size=shape)
    elif numpy.issubdtype(numpy.dtype(asset.dtype), numpy.integer):
        low, high = asset.values  # type: ignore[misc]
        data = generator.integers(int(low), int(high), size=shape, endpoint=True)
    else:
        data = generator.uniform(*asset.values, shape)  # type: ignore[misc]
    data = data.astype(asset.dtype)
    if asset.nodata is not None and asset.nodata_corner:
        data[0, : asset.nodata_corner, : asset.nodata_corner] = asset.nodata
    return data


def write_asset(description: Description, key: str, path: Path) -> Path:
    """Write ``key`` of ``description`` as a tiled single-band COG with overviews, and return its path."""
    if description.layout != TILED:
        raise DescriptionError(f"{description.dataset_id}: the raster of a grid is a NetCDF file, see write_grid")
    asset = description.assets[key]
    west, _, _, north = description.bounds
    resolution = description.resolution
    profile = {
        "driver": "GTiff",
        "dtype": asset.dtype,
        "count": 1,
        "height": description.rows,
        "width": description.columns,
        "crs": description.crs,
        "transform": from_origin(west, north, resolution, (north - description.bounds[1]) / description.rows),
        "nodata": asset.nodata,
    }
    plain = path.with_suffix(".plain.tif")
    with rasterio.open(plain, "w", **profile) as destination:
        destination.write(_data(description, asset))
        if asset.scale is not None or asset.offset is not None:
            destination.scales = (asset.scale if asset.scale is not None else 1.0,)
            destination.offsets = (asset.offset if asset.offset is not None else 0.0,)
        if asset.area_or_point is not None:
            destination.update_tags(AREA_OR_POINT=asset.area_or_point)
    cog_profile = cog_profiles.get(description.compress)
    cog_profile.update({"blockxsize": description.blocksize, "blockysize": description.blocksize})
    cog_translate(plain, path, cog_profile, overview_resampling="nearest", quiet=True)
    plain.unlink()
    return path


def write_grid(description: Description, key: str, path: Path) -> Path:
    """Write ``key`` of ``description`` as a NetCDF-4 file of the one day ``item.datetime`` names, and return its path.

    The layout is that of the files of MeteoSwiss (`mini_netcdf.build`): rows stored south to north, the fill value as
    ``_FillValue``, one chunk for the day. The array is named like the asset; the item takes its unit from the entry,
    not from the file, so the file's own ``units`` stay the writer's.
    """
    if description.layout != GRID:
        raise DescriptionError(f"{description.dataset_id}: the raster of a tiled COG is no NetCDF file, see write_asset")
    asset = description.assets[key]
    assert description.datetime is not None and asset.nodata is not None  # `read_description` holds both for a grid
    west, south, _, _ = description.bounds
    # Generated north first, like the pixels of a COG, so that `nodata_corner` lies north-west in both layouts.
    stored = numpy.ascontiguousarray(_data(description, asset)[:, ::-1, :])
    return mini_netcdf.build(
        path,
        stored,
        time_units=f"days since {description.datetime.date().isoformat()} 00:00:00",
        time_values=numpy.zeros(1),
        variable=key,
        fill=asset.nodata,
        west=west,
        south=south,
        cell=description.resolution,
        chunks=(1, description.rows, description.columns),
    )


def serve(local: Path, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Every COG address the readers clear is answered by ``local``; returns the cleared addresses as they come in.

    The seam is the one place `readers.cog` turns a cleared URL into a GDAL path, so ``check_url`` and the allowlist
    still run on the real address.
    """
    cleared: list[str] = []

    def vsicurl_path(checked: object) -> str:
        cleared.append(getattr(checked, "url", str(checked)))
        return str(local)

    monkeypatch.setattr("earthx.readers.cog.vsicurl_path", vsicurl_path)
    return cleared
