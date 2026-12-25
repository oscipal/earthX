"""The export job: the output ``crop`` computed in the core, block by block on disk (M4-11a).

The same files as the synchronous crop (P19, P20, P21; M4-11 F1): per touched group and
asset one data COG and one mask, on the grid of :func:`~earthx.access.crop_rules.native_crop_grid`
(EPSG:4326 at the native resolution, ``nearest``), extent ``bbox(AOI ∩ footprints of the
group)``, the mask ``1`` inside the original AOI, the source's own values and nodata kept.
Unlike the crop it never holds more than one block per item: the crop builds its ZIP in
memory (3.1 GB at 500 MB raw, M3-18 §10.3), the export writes to the work directory and
packs ``export.zip`` there for `jobs` to upload.

**Several items, one after the other (Otto, 08.10.2026).** A group of several items is a
mosaic: per block the items are read in the order of the order, and the first valid
element per band and pixel wins — `rio-tiler`'s ``FirstMethod``, which the crop uses
through ``mosaic_reader``. An item is read with the same warp the crop's reader uses: one
item alone as the crop's windowed path reads it, several as ``Reader.part`` reads each of
them (nodata from the value, otherwise from an alpha band). Every item stays one open
dataset; memory follows the block, not the number of items.

**What `api` hands in** (:class:`Attachments`, M4-11 K3, F4): ``ATTRIBUTION.txt``,
``citation.bib`` and ``aoi.geojson``, finished, because only `api` reads the registry and
sees the origin of a place-search AOI; and the attribution for the provenance.
``recipe.json`` is written here, from the job's own recipe (F3).

Nothing here logs an AOI, an address or a hash (adr/0014 §4.7).
"""

from __future__ import annotations

import json
import logging
import math
import time
import zipfile
import zlib
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import ExitStack
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import numpy
import rasterio
from rasterio.errors import RasterioError
from rasterio.windows import Window
from rasterio.windows import transform as window_transform
from rio_cogeo.cogeo import cog_translate
from rio_tiler.constants import WGS84_CRS
from shapely.geometry import shape as shapely_shape
from shapely.geometry.base import BaseGeometry

from earthx.access.band_export import (
    BANDS_FILENAME,
    EXPORTS_DIR,
    BandMeta,
    BandsFile,
    ExportPlanError,
    FilePlan,
    NoFreeNodata,
    StackReader,
    aoi_on_grid,
    apply_band_tags,
    band_meta,
    bands_text,
    class_files,
    file_profile,
    kept_nodata,
    plan_files,
    resampling_for,
    write_blocks,
)
from earthx.access.crop_rules import (
    AOI_FILENAME,
    BLOCK_SIZE,
    CITATION_FILENAME,
    COG_PROFILE,
    NOTICE_FILENAME,
    RECIPE_FILENAME,
    AoiOutsideItems,
    compute_crop_region,
    crop_filename,
    group_dirname,
    mask_filename,
    mask_profile,
    merge_first_valid,
    native_crop_grid,
    rasterize_aoi,
    source_crop_grid,
)
from earthx.access.qgis_style import DEFAULT_STYLE_FORMAT, ExportStyle, check_style_format, file_style
from earthx.access.radar import (
    JoinedPass,
    RadarGrid,
    RadarGridError,
    RadarStackReader,
    Slice,
    copy_to_cog,
    gcp_key,
    notice_with_groups,
    notice_with_scenes,
    pass_runs,
    radar_profiles,
    scene_lines,
)
from earthx.processing.errors import AoiOutsideInputs, ProcessingError, UnsupportedRecipe
from earthx.processing.keyed import open_ref, provider_in_use, reader_for
from earthx.processing.methods import DatasetFacts, methods_of, recipe_with_methods
from earthx.processing.operators import REGISTRY
from earthx.processing.plan import estimate
from earthx.processing.recipe import (
    CropOutput,
    Recipe,
    RecipeNotice,
    ResolvedInput,
    engine_versions,
    job_recipe_document,
)
from earthx.processing.warped import WarpedItem, cache_per_item
from earthx.processing.workfile import open_workfile, workfile_path
from earthx.readers import process_gdal_options, read_access_for
from earthx.readers.cog import AssetPath, CogReader, source_host
from earthx.readers.limits import read_turn

__all__ = [
    "ATTACHMENTS_NAME",
    "ATTACHMENT_LIMITS",
    "EXPORT_NAME",
    "Attachments",
    "AttachmentsInvalid",
    "ExportResult",
    "MAX_ATTACHMENT_SCENES",
    "NOTICE_BYTES_PER_SCENE",
    "OutputUnreadable",
    "attachment_limits",
    "check_export",
    "export",
    "read_attachments",
]

LOGGER = logging.getLogger("earthx.processing")

#: The one file an export leaves for upload (`objectstore.RESULT_NAMES`).
EXPORT_NAME = "export.zip"

#: Where `jobs` puts what `api` handed in, next to ``recipe.json``.
ATTACHMENTS_NAME = "attachments.json"

#: The files `api` builds, and the most each may hold in UTF-8 bytes (M4-11 K3) for a small order; the notice's
#: limit grows with the scenes (:func:`attachment_limits`). The AOI may be as large as the body of an order (1 MiB)
#: and a little more as GeoJSON text.
ATTACHMENT_LIMITS: Mapping[str, int] = {
    NOTICE_FILENAME: 64 * 1024,
    CITATION_FILENAME: 64 * 1024,
    AOI_FILENAME: 2 * 1024 * 1024,
}

#: The most scenes an order names, as `api` guards it (`intake.MAX_ORDER_ITEMS`); the attachments take no more.
MAX_ATTACHMENT_SCENES = 2000

#: What one scene adds to ``NOTICE.txt`` at most, in UTF-8 bytes (plan M5-30b §6, F4 = 2). Only the notice grows with
#: the scenes: ``citation.bib`` and ``aoi.geojson`` do not name them. A scene appears once, either in the "Items:" /
#: "Group N:" lines or in the "left out" line, as its id plus ", " (or "\n\n" where a group has a line of its own):
#:   item id          255   `ITEM_ID` allows 1 + 254 characters, all ASCII, so 1 byte each
#:   separator          2   ", " or "\n\n"
#:   head of a line    48   "Group 2000 (exports/group-2000): " is 33 bytes, in the worst case one group per scene
#: 305 bytes; 2000 scenes make 610 000 bytes on top of the base limit. The longest line a scene adds fits in it.
NOTICE_BYTES_PER_SCENE = 255 + 2 + 48


def attachment_limits(scenes: int) -> dict[str, int]:
    """The most each file may hold in UTF-8 bytes for an order of ``scenes`` scenes (F4 = 2).

    :data:`ATTACHMENT_LIMITS` plus :data:`NOTICE_BYTES_PER_SCENE` per scene for ``NOTICE.txt``. `api` and `jobs`
    call this with the ``scenes`` the attachments carry, so both sides compute the same number; the AOI's
    limit is the same for every order.
    """
    limits = dict(ATTACHMENT_LIMITS)
    limits[NOTICE_FILENAME] += scenes * NOTICE_BYTES_PER_SCENE
    return limits


_ATTRIBUTION_ENTRIES = 8
_ATTACHMENT_KEYS = frozenset(
    {"files", "attribution", "dataset", "acquired_on", "bands", "notes", "notices", "scenes", "style", "true_color", "style_format"}
)

_ATTRIBUTION_CHARS = 1024

Progress = Callable[[int, int], None]


class AttachmentsInvalid(ProcessingError, ValueError):
    """What `api` hands an export is not the fixed set of files; the text names no content."""


class OutputUnreadable(ProcessingError):
    """A file the export just wrote did not read back completely (M3-22)."""


@dataclass(frozen=True, slots=True)
class Attachments:
    """The finished side files of an export, built by `api` (module docstring)."""

    files: Mapping[str, str]
    attribution: tuple[str, ...]
    #: What the methods text says of the dataset beside its identifier; ``None`` for attachments written
    #: before M4-19a, whose methods text then names the dataset by its identifier only.
    dataset: DatasetFacts | None = None
    #: The UTC day of the overpass for the methods text, as `api` found it for the file names; ``None``
    #: where there is none.
    acquired_on: date | None = None
    #: The assets of the export as the items describe them (NM4-75), by asset key, for the names of the files and
    #: ``exports/BANDS.txt``; needed where the output has a layout.
    bands: tuple[BandMeta, ...] = ()
    #: Lines for the head of ``BANDS.txt`` that `api` knows from the items, such as that scenes of several coordinate
    #: systems were combined.
    notes: tuple[str, ...] = ()
    #: The notices of the dataset for the provenance of ``recipe.json`` (DS-04 plan §4.4).
    notices: tuple[RecipeNotice, ...] = ()
    #: The scenes the notice names, counted by `api` from the order; the limit of ``NOTICE.txt`` grows with it
    #: (:func:`attachment_limits`), up to :data:`MAX_ATTACHMENT_SCENES`. 0 for attachments written before F4 = 2.
    scenes: int = 0
    #: How the layer of the export is drawn (M5-64), for the QGIS style of each file; ``None`` where the order said nothing.
    style: ExportStyle | None = None
    #: The bands of the dataset's true-colour picture, drawn as one where a file holds all three (M5-64 plan §4).
    true_color: tuple[str, ...] = ()
    #: The form of the style file beside each data file: ``qml``, ``sld`` or ``none`` (M5-64 plan §12).
    style_format: str = DEFAULT_STYLE_FORMAT

    def __post_init__(self) -> None:
        if set(self.files) != set(ATTACHMENT_LIMITS):
            raise AttachmentsInvalid(f"an export takes exactly {', '.join(sorted(ATTACHMENT_LIMITS))}")
        if type(self.scenes) is not int or not 0 <= self.scenes <= MAX_ATTACHMENT_SCENES:
            raise AttachmentsInvalid(f"an export names at most {MAX_ATTACHMENT_SCENES} scenes")
        limits = attachment_limits(self.scenes)
        for name, text in self.files.items():
            try:
                size = len(text.encode("utf-8")) if isinstance(text, str) else None
            except UnicodeEncodeError:
                size = None  # a lone surrogate: no UTF-8 form, no file
            if size is None or size > limits[name]:
                raise AttachmentsInvalid(f"{name} is UTF-8 text of at most {limits[name]} bytes")
        if len(self.attribution) > _ATTRIBUTION_ENTRIES or not all(
            isinstance(entry, str) and len(entry) <= _ATTRIBUTION_CHARS for entry in self.attribution
        ):
            raise AttachmentsInvalid("the attribution is a short list of short texts")

    def to_json(self) -> dict[str, Any]:
        data: dict[str, Any] = {"files": dict(self.files), "attribution": list(self.attribution)}
        if self.dataset is not None:
            data["dataset"] = self.dataset.to_json()
        if self.acquired_on is not None:
            data["acquired_on"] = self.acquired_on.isoformat()
        if self.bands:
            data["bands"] = [band.to_json() for band in self.bands]
        if self.notes:
            data["notes"] = list(self.notes)
        if self.notices:
            data["notices"] = [notice.model_dump(mode="json") for notice in self.notices]
        if self.scenes:
            data["scenes"] = self.scenes
        if self.style is not None:
            data["style"] = self.style.to_json()
        if self.true_color:
            data["true_color"] = list(self.true_color)
        if self.style_format != DEFAULT_STYLE_FORMAT:
            data["style_format"] = self.style_format
        return data

    @classmethod
    def from_json(cls, data: Any) -> Attachments:
        if not isinstance(data, Mapping) or not {"files", "attribution"} <= set(data) <= _ATTACHMENT_KEYS:
            raise AttachmentsInvalid("the attachments hold files and attribution")
        files, attribution = data["files"], data["attribution"]
        if not isinstance(files, Mapping) or not isinstance(attribution, list):
            raise AttachmentsInvalid("the attachments hold files and attribution")
        try:
            dataset = DatasetFacts.from_json(data["dataset"]) if "dataset" in data else None
            acquired_on = date.fromisoformat(data["acquired_on"]) if "acquired_on" in data else None
            bands = tuple(BandMeta.from_json(band) for band in data.get("bands", ()))
            notes = tuple(data.get("notes", ()))
            notices = tuple(RecipeNotice.model_validate(notice) for notice in data.get("notices", ()))
            style = ExportStyle.from_json(data["style"]) if "style" in data else None
            true_color = tuple(data.get("true_color", ()))
            style_format = check_style_format(data.get("style_format", DEFAULT_STYLE_FORMAT))
        except (ValueError, TypeError, KeyError):
            raise AttachmentsInvalid("the attachments hold files and attribution") from None
        if not all(isinstance(note, str) and len(note) <= _ATTRIBUTION_CHARS for note in notes):
            raise AttachmentsInvalid("the notes are short texts")
        if true_color and (len(true_color) != 3 or not all(isinstance(band, str) for band in true_color)):
            raise AttachmentsInvalid("the true-colour picture is three band names")
        return cls(
            dict(files), tuple(attribution), dataset, acquired_on, bands, notes, notices, data.get("scenes", 0),
            style, true_color, style_format,
        )  # fmt: skip


@dataclass(frozen=True, slots=True)
class ExportResult:
    """What an export leaves in the work directory, and what it says about it."""

    path: Path
    #: The members of the ZIP, in order.
    members: tuple[str, ...]
    groups: int
    assets: int
    blocks: int
    engine: dict[str, str]
    started: datetime
    finished: datetime
    #: The attribution its ``recipe.json`` carries, for the copy `api` serves (K4).
    attribution: tuple[str, ...]
    #: The methods text its ``recipe.json`` carries (NM4-08), for the same copy.
    methods: str
    #: The notices its ``recipe.json`` carries (DS-04 plan §4.4), for the same copy.
    notices: tuple[RecipeNotice, ...] = ()


def check_export(recipe: Recipe) -> CropOutput:
    """The crop output of a recipe the export runs, or :class:`UnsupportedRecipe` (M4-11 K1, F5, F6).

    No steps, native resolution, one input of COG assets, and a size under the cap — the
    estimate raises :class:`~earthx.processing.errors.ExportTooLarge` above it.
    """
    output = recipe.output
    if not isinstance(output, CropOutput):
        raise UnsupportedRecipe("an export has the output crop")
    if recipe.steps:
        raise UnsupportedRecipe("an export has no steps; it delivers the source's own values")
    if output.resolution_factor != 1:
        raise UnsupportedRecipe("an export job reads at native resolution only (resolution_factor 1)")
    if len(recipe.inputs) != 1:
        raise UnsupportedRecipe("an export has exactly one input")
    if any(entry.asset.reader != "cog" for entry in recipe.inputs[0].resolved):
        raise UnsupportedRecipe("export jobs read COG assets only for now")
    names = [crop_filename(asset) for asset in recipe.inputs[0].assets]
    if output.layout is None and len(set(names)) != len(names):
        raise UnsupportedRecipe("two assets of the export would get the same file name in the ZIP")
    estimate(recipe, REGISTRY)
    return output


# --- reading ------------------------------------------------------------------


def _blocks(width: int, height: int) -> Iterator[Window]:
    for row in range(0, height, BLOCK_SIZE):
        for col in range(0, width, BLOCK_SIZE):
            yield Window(col, row, min(BLOCK_SIZE, width - col), min(BLOCK_SIZE, height - row))


class _OnTurn:
    """A reader of an output file whose every block waits for the turn of its host in a run (M6-26).

    The items of an export come from one input, so they lie on one host; should they lie on several, a block takes the
    turn of the first in order, and the reads of the others in it are counted against that one.
    """

    def __init__(self, reader: Any, hosts: set[str]) -> None:
        self._reader = reader
        self.host = min(hosts, default=None)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._reader, name)

    def read(self, window: Window) -> numpy.ma.MaskedArray:
        with read_turn(self.host):
            return self._reader.read(window)


# --- one output file -------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Output:
    group: int
    asset: str
    entries: tuple[ResolvedInput, ...]
    region: BaseGeometry
    transform: Any
    width: int
    height: int

    @property
    def blocks(self) -> int:
        return -(-self.width // BLOCK_SIZE) * -(-self.height // BLOCK_SIZE)


@dataclass(frozen=True, slots=True)
class _LayoutOutput:
    """One file of an export with a layout: its plan, the bands in it, their reads per item, and its grid."""

    group: int
    plan: FilePlan
    members: tuple[BandMeta, ...]
    entries: tuple[tuple[ResolvedInput, ...], ...]
    crs: Any
    transform: Any
    width: int
    height: int

    @property
    def blocks(self) -> int:
        return -(-self.width // BLOCK_SIZE) * -(-self.height // BLOCK_SIZE)


@dataclass(frozen=True, slots=True)
class _RadarOutput:
    """One file of an export in radar geometry (DS-04d): its run of joined slices, its window, its bands' reads."""

    group: int
    plan: FilePlan
    members: tuple[BandMeta, ...]
    entries: tuple[tuple[ResolvedInput, ...], ...]
    joined: JoinedPass
    window: Window

    @property
    def blocks(self) -> int:
        return -(-int(self.window.width) // BLOCK_SIZE) * -(-int(self.window.height) // BLOCK_SIZE)


def is_radar(recipe: Recipe) -> bool:
    """Whether the recipe reads files placed by their GCPs, which are delivered in their own grid (DS-04d)."""
    return any(entry.asset.georeferencing == "gcp_tps" for entry in recipe.inputs[0].resolved)


class _Export:
    def __init__(self, recipe: Recipe, workdir: Path, progress: Progress) -> None:
        self.recipe = recipe
        self.workdir = workdir
        self.progress = progress
        self.access = read_access_for(recipe.hrefs())
        self.aoi = shapely_shape(recipe.aoi.model_dump(mode="json"))
        self.written: list[str] = []
        self.done = 0
        self.total = 0

    def tick(self) -> None:
        self.done += 1
        self.progress(self.done, self.total)

    def new_file(self, name: str) -> Path:
        path = workfile_path(self.workdir, name)
        self.written.append(name)
        return path

    def forget(self, name: str) -> None:
        workfile_path(self.workdir, name).unlink(missing_ok=True)
        self.written.remove(name)

    def cleanup(self) -> None:
        for name in self.written:
            workfile_path(self.workdir, name).unlink(missing_ok=True)

    def open_dataset(self, entry: ResolvedInput, stack: ExitStack, hosts: set[str] | None = None) -> Any:
        """The file of ``entry``; its host goes into ``hosts``, for the turns of the blocks read from it (M6-26)."""
        return self._open(entry, stack, hosts).dataset

    def open_raw(self, entry: ResolvedInput, stack: ExitStack, hosts: set[str] | None = None) -> Any:
        """The file of ``entry`` in its own pixel grid, never warped (DS-04d)."""
        return self._open(entry, stack, hosts).raw

    def _open(self, entry: ResolvedInput, stack: ExitStack, hosts: set[str] | None) -> CogReader:
        target = open_ref(entry.asset.to_asset(), self.access)
        assert isinstance(target, AssetPath)  # `check_export`: COG only
        host = source_host(target)
        if hosts is not None and host is not None:
            hosts.add(host)
        return stack.enter_context(reader_for(target))

    def plan_radar(self, bands: tuple[BandMeta, ...]) -> tuple[list[_RadarOutput], list[list[str]], list[str]]:
        """Every file of an export in radar geometry, the items of each of its groups, and the lines of its notice.

        The slices of a group that join make one group; one that does not join splits (F4), so the groups of the
        ZIP can be more than the recipe's. Without a layout every asset is a file of its own, named as before.
        """
        layout = self.recipe.output.layout  # type: ignore[union-attr]
        entry = self.recipe.inputs[0]
        if layout is None:
            plans = [FilePlan(crop_filename(asset), (asset,), None) for asset in entry.assets]
            by_asset = {asset: band_meta({}, asset) for asset in entry.assets}
        else:
            by_asset, by_plan = self.layout_plans(bands)
            plans = list({plan.name: plan for plan in by_plan.values()}.values())
            if layout.form == "multi_band" and any(
                resampling_for(by_asset[asset], layout.resolution_m) != "none" for asset in entry.assets
            ):
                raise UnsupportedRecipe("in radar geometry a multi-band file is made at the bands' own pixel size only")
        footprints = entry.footprints or {}
        times = entry.line_times or {}
        resolved = {(item.asset.item_id, item.asset.asset): item for item in entry.resolved}
        placed: list[tuple[JoinedPass, Window]] = []
        reasons: list[str] = []
        missed: list[str] = []
        for group in entry.groups:
            items = [{"geometry": _geometry(footprints.get(item_id))} for item_id in group]
            try:
                region = compute_crop_region(items, self.aoi)
            except AoiOutsideItems:
                raise AoiOutsideInputs("the AOI does not touch the footprint of a group") from None
            slices = []
            for item_id in group:
                with ExitStack() as stack:
                    try:
                        grid = RadarGrid.of(self.open_raw(resolved[(item_id, entry.assets[0])], stack))
                    except RadarGridError as error:
                        raise UnsupportedRecipe(str(error)) from None
                pair = times.get(item_id)
                slices.append(Slice(item_id, grid, *((pair.first, pair.last) if pair is not None else (None, None))))
            runs, split, lost = pass_runs(slices, region)
            placed += runs
            reasons += split
            missed += lost
        if not placed:
            raise AoiOutsideInputs("the AOI does not cover the scenes")
        outputs, lines = [], [f"Not joined into one file: {reason}." for reason in reasons]
        if missed:
            lines.append("Not covered by the AOI, left out: " + ", ".join(missed))
        for index, (joined, window) in enumerate(placed):
            prefix = f"Group {index + 1}: " if len(placed) > 1 else ""
            lines += [prefix + line for line in scene_lines(joined, window)]
            for plan in plans:
                entries = tuple(
                    tuple(resolved[(piece.item_id, asset)] for piece in joined.slices) for asset in plan.assets
                )
                members = tuple(by_asset[asset] for asset in plan.assets)
                outputs.append(_RadarOutput(index, plan, members, entries, joined, window))
        return outputs, [[piece.item_id for piece in joined.slices] for joined, _ in placed], lines

    def write_radar(self, index: int, output: _RadarOutput, form: str | None) -> tuple[str, str, str]:
        """The data COG and the mask of one file in radar geometry; their work file names and the data type."""
        stem = f"out-{index}"
        plain_name, data_name, mask_name = f"{stem}-plain.tif", f"{stem}.tif", f"{stem}-mask.tif"
        with ExitStack() as stack:
            count = max(len(entries) for entries in output.entries)
            with rasterio.Env(VSI_CACHE_SIZE=str(cache_per_item(count * len(output.entries)))):
                hosts: set[str] = set()
                datasets = [[self.open_raw(entry, stack, hosts) for entry in entries] for entries in output.entries]
            if form not in (None, "per_band") and any(dataset.count != 1 for group in datasets for dataset in group):
                raise UnsupportedRecipe("a band of a stacked file has exactly one band in its source")
            try:
                reader = _OnTurn(RadarStackReader(datasets, output.joined, output.window), hosts)
            except (ExportPlanError, NoFreeNodata) as error:
                raise UnsupportedRecipe(str(error)) from None
            profile, masks = radar_profiles(reader, block_size=BLOCK_SIZE)
            self.new_file(plain_name)
            self.new_file(mask_name)
            with (
                open_workfile(self.workdir, plain_name, "w", **profile) as dst,
                open_workfile(self.workdir, mask_name, "w", **masks) as mask_dst,
            ):
                if reader.count == len(output.members):
                    apply_band_tags(dst, output.members)
                pixel_aoi = output.joined.grid.pixel_geometry(self.aoi)
                any_valid = write_blocks(reader, dst, mask_dst, pixel_aoi, block_size=BLOCK_SIZE, on_block=self.tick)
        if not any_valid:
            raise AoiOutsideInputs("the AOI does not cover any valid pixel of a group")
        data_path = self.new_file(data_name)
        with open_workfile(self.workdir, plain_name) as plain:
            copy_to_cog(plain, str(data_path))
        self.forget(plain_name)
        _verify(self.workdir, data_name, mask_name)
        with open_workfile(self.workdir, data_name) as written:
            dtype = written.dtypes[0]
        return data_name, mask_name, dtype

    def plan(self) -> list[_Output]:
        """Every output file with its grid, before the first block is read: the total for the progress."""
        entry = self.recipe.inputs[0]
        footprints = entry.footprints or {}
        resolved = {(item.asset.item_id, item.asset.asset): item for item in entry.resolved}
        outputs = []
        for index, group in enumerate(entry.groups):
            items = [{"geometry": _geometry(footprints.get(item_id))} for item_id in group]
            try:
                region = compute_crop_region(items, self.aoi)
            except AoiOutsideItems:
                raise AoiOutsideInputs("the AOI does not touch the footprint of a group") from None
            for asset in entry.assets:
                entries = tuple(resolved[(item_id, asset)] for item_id in group)
                with ExitStack() as stack:
                    transform, width, height = native_crop_grid(self.open_dataset(entries[0], stack), region)
                outputs.append(_Output(index, asset, entries, region, transform, width, height))
        return outputs

    def write(self, index: int, output: _Output, meta: BandMeta | None = None) -> tuple[str, str]:
        """The data COG and the mask of one group and asset; returns their work file names.

        ``meta`` (NM4-75): the band's description, scale and offset go into a single-band file, as the crop's do.
        """
        stem = f"out-{index}"
        plain_name, data_name, mask_name = f"{stem}-plain.tif", f"{stem}.tif", f"{stem}-mask.tif"
        any_valid = False
        with ExitStack() as stack:
            alone = len(output.entries) == 1
            with rasterio.Env(VSI_CACHE_SIZE=str(cache_per_item(len(output.entries)))):
                hosts: list[set[str]] = [set() for _ in output.entries]
                datasets = [self.open_dataset(entry, stack, own) for entry, own in zip(output.entries, hosts, strict=True)]
            items = [
                WarpedItem(
                    dataset, output.transform, output.width, output.height, alone=alone, stack=stack,
                    host=next(iter(own), None),
                )  # fmt: skip
                for dataset, own in zip(datasets, hosts, strict=True)
            ]
            if len({(len(item.indexes), item.dtype) for item in items}) != 1:
                raise UnsupportedRecipe("the items of a group differ in their bands or data type; no mosaic")
            try:
                nodata = kept_nodata(items[0].dtype, items[0].nodata)
            except NoFreeNodata as error:
                raise UnsupportedRecipe(str(error)) from None
            profile = {
                "driver": "GTiff",
                "dtype": items[0].dtype,
                "count": len(items[0].indexes),
                "height": output.height,
                "width": output.width,
                "crs": WGS84_CRS,
                "transform": output.transform,
                "tiled": True,
                "blockxsize": BLOCK_SIZE,
                "blockysize": BLOCK_SIZE,
                "nodata": nodata,
            }
            masks = mask_profile(height=output.height, width=output.width, crs=WGS84_CRS, transform=output.transform)
            self.new_file(plain_name)
            self.new_file(mask_name)
            with (
                open_workfile(self.workdir, plain_name, "w", **profile) as dst,
                open_workfile(self.workdir, mask_name, "w", **masks) as mask_dst,
            ):
                if meta is not None and profile["count"] == 1:
                    apply_band_tags(dst, [meta])
                for window in _blocks(output.width, output.height):
                    block = merge_first_valid(item.read(window) for item in items)
                    inside = rasterize_aoi(
                        self.aoi,
                        height=int(window.height),
                        width=int(window.width),
                        transform=window_transform(window, output.transform),
                    )
                    if not any_valid and (inside.astype(bool) & ~block.mask.all(axis=0)).any():
                        any_valid = True
                    dst.write(numpy.ma.filled(block, nodata), window=window)
                    mask_dst.write(inside, 1, window=window)
                    self.tick()
        if not any_valid:
            raise AoiOutsideInputs("the AOI does not cover any valid pixel of a group")
        data_path = self.new_file(data_name)
        with open_workfile(self.workdir, plain_name) as plain:
            cog_translate(plain, str(data_path), COG_PROFILE, in_memory=False, quiet=True)
        self.forget(plain_name)
        _verify(self.workdir, data_name, mask_name)
        return data_name, mask_name

    def layout_plans(self, bands: tuple[BandMeta, ...]) -> tuple[dict[str, BandMeta], dict[str, FilePlan]]:
        """The bands of the export by asset and the file each asset ends up in (NM4-75)."""
        layout = self.recipe.output.layout  # type: ignore[union-attr]
        entry = self.recipe.inputs[0]
        if not bands:
            raise AttachmentsInvalid("an export with a layout needs the bands of its assets")
        by_asset = {meta.asset: meta for meta in bands}
        if set(by_asset) != set(entry.assets):
            raise AttachmentsInvalid("the bands of the attachments are not the assets of the export")
        try:
            plans = plan_files(layout.form, [by_asset[asset] for asset in entry.assets], layout.resolution_m)
        except ExportPlanError as error:
            raise UnsupportedRecipe(str(error)) from None
        return by_asset, {asset: plan for plan in plans for asset in plan.assets}

    def plan_layout(self, bands: tuple[BandMeta, ...]) -> list[_LayoutOutput]:
        """Every stacked file of an export with a layout, with its grid, before the first block is read (NM4-75)."""
        layout = self.recipe.output.layout  # type: ignore[union-attr]
        entry = self.recipe.inputs[0]
        by_asset, by_plan = self.layout_plans(bands)
        plans = list({plan.name: plan for plan in by_plan.values()}.values())
        footprints = entry.footprints or {}
        resolved = {(item.asset.item_id, item.asset.asset): item for item in entry.resolved}
        outputs = []
        for index, group in enumerate(entry.groups):
            items = [{"geometry": _geometry(footprints.get(item_id))} for item_id in group]
            try:
                region = compute_crop_region(items, self.aoi)
            except AoiOutsideItems:
                raise AoiOutsideInputs("the AOI does not touch the footprint of a group") from None
            for plan in plans:
                members = tuple(by_asset[asset] for asset in plan.assets)
                finest = min(range(len(members)), key=lambda i: members[i].resolution_m or math.inf)
                scale = 1.0
                if layout.form == "multi_band":
                    scale = plan.resolution_m / members[finest].resolution_m  # type: ignore[operator]
                with ExitStack() as stack:
                    first = resolved[(group[0], plan.assets[finest])]
                    try:
                        crs, transform, width, height = source_crop_grid(
                            self.open_dataset(first, stack), region, pixel_scale=scale
                        )
                    except ValueError as error:
                        raise UnsupportedRecipe(str(error)) from None
                entries = tuple(tuple(resolved[(item_id, asset)] for item_id in group) for asset in plan.assets)
                outputs.append(_LayoutOutput(index, plan, members, entries, crs, transform, width, height))
        return outputs

    def write_layout(self, index: int, output: _LayoutOutput, form: str) -> tuple[str, str, str]:
        """The data COG and the mask of one file of the layout; returns their work file names and the data type."""
        stem = f"out-{index}"
        plain_name, data_name, mask_name = f"{stem}-plain.tif", f"{stem}.tif", f"{stem}-mask.tif"
        target = output.plan.resolution_m if form == "multi_band" else None
        methods = [resampling_for(meta, target) for meta in output.members]
        with ExitStack() as stack:
            count = max(len(entries) for entries in output.entries)
            with rasterio.Env(VSI_CACHE_SIZE=str(cache_per_item(count * len(output.entries)))):
                hosts: set[str] = set()
                datasets = [[self.open_dataset(entry, stack, hosts) for entry in entries] for entries in output.entries]
            if form != "per_band" and any(dataset.count != 1 for group in datasets for dataset in group):
                raise UnsupportedRecipe("a band of a stacked file has exactly one band in its source")
            try:
                reader = _OnTurn(
                    StackReader(datasets, methods, output.crs, output.transform, output.width, output.height, stack), hosts
                )
            except ExportPlanError as error:
                raise UnsupportedRecipe(str(error)) from None
            profile = file_profile(reader, block_size=BLOCK_SIZE)
            masks = mask_profile(height=output.height, width=output.width, crs=output.crs, transform=output.transform)
            self.new_file(plain_name)
            self.new_file(mask_name)
            with (
                open_workfile(self.workdir, plain_name, "w", **profile) as dst,
                open_workfile(self.workdir, mask_name, "w", **masks) as mask_dst,
            ):
                if reader.count == len(output.members):
                    apply_band_tags(dst, output.members)
                any_valid = write_blocks(
                    reader, dst, mask_dst, aoi_on_grid(self.aoi, output.crs), block_size=BLOCK_SIZE, on_block=self.tick
                )
        if not any_valid:
            raise AoiOutsideInputs("the AOI does not cover any valid pixel of a group")
        data_path = self.new_file(data_name)
        with open_workfile(self.workdir, plain_name) as plain:
            cog_translate(plain, str(data_path), COG_PROFILE, in_memory=False, quiet=True)
        self.forget(plain_name)
        _verify(self.workdir, data_name, mask_name)
        with open_workfile(self.workdir, data_name) as written:
            dtype = written.dtypes[0]
        return data_name, mask_name, dtype

    def style(self, member: str, data_name: str, members: Sequence[BandMeta], attachments: Attachments) -> list[tuple[str, bytes]]:
        """The style file of a written data file (M5-64): the look the order carries, else that of the collection, in the
        form the order asks for; none for ``none``."""
        try:
            with open_workfile(self.workdir, data_name) as dataset:
                styled = file_style(
                    dataset, member, members, attachments.style, attachments.true_color, attachments.style_format
                )
            return [] if styled is None else [(styled[0], styled[1].encode("utf-8"))]
        except RasterioError as error:
            raise OutputUnreadable(f"a file of the export does not read back: {type(error).__name__}") from None

    def pack(self, files: list[tuple[str, str]], texts: list[tuple[str, bytes]]) -> Path:
        """``export.zip``: the rasters stored as they are, the texts deflated; each file goes once it is in."""
        path = self.new_file(EXPORT_NAME)
        with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED, allowZip64=True) as archive:
            for member, name in files:
                archive.write(workfile_path(self.workdir, name), member, compress_type=zipfile.ZIP_STORED)
                self.forget(name)
            for member, content in texts:
                archive.writestr(member, content, compress_type=zipfile.ZIP_DEFLATED)
        try:
            with zipfile.ZipFile(path) as archive:
                broken = archive.testzip()
        except (zipfile.BadZipFile, zlib.error, EOFError) as error:
            raise OutputUnreadable(f"the export ZIP does not read back: {type(error).__name__}") from None
        if broken is not None:
            raise OutputUnreadable("an entry of the export ZIP fails its CRC check")
        return path


def _geometry(footprint: Any) -> dict[str, Any] | None:
    return None if footprint is None else footprint.model_dump(mode="json")


def _read_every_block(dataset: Any) -> Any:
    peak = None
    for _, window in dataset.block_windows(1):
        block_peak = dataset.read(window=window).max()
        peak = block_peak if peak is None else max(peak, block_peak)
    return peak


def _verify(workdir: Path, data_name: str, mask_name: str) -> None:
    """Both files read back completely, overviews included, on one grid (as the crop checks, M3-22)."""
    try:
        with open_workfile(workdir, data_name) as data, open_workfile(workdir, mask_name) as mask:
            if (data.width, data.height, data.transform, data.crs, gcp_key(data)) != (
                mask.width, mask.height, mask.transform, mask.crs, gcp_key(mask)
            ):
                raise OutputUnreadable("the data file and its mask are not on the same grid")
            if mask.count != 1 or mask.dtypes[0] != "uint8":
                raise OutputUnreadable("the mask file is not a single uint8 band")
            _read_every_block(data)
            if _read_every_block(mask) > 1:
                raise OutputUnreadable("the mask file holds values other than 0 and 1")
            levels = len(data.overviews(1))
        for level in range(levels):
            with open_workfile(workdir, data_name, overview_level=level) as overview:
                _read_every_block(overview)
    except RasterioError as error:
        raise OutputUnreadable(f"a file of the export does not read back: {type(error).__name__}") from None


def export(recipe: Recipe, *, workdir: Path, progress: Progress, attachments: Attachments) -> ExportResult:
    """Compute the crop of ``recipe`` into ``workdir/export.zip``; a pure function of its inputs."""
    check_export(recipe)
    state = _Export(recipe, workdir, progress)
    started = datetime.now(UTC)
    clock = time.monotonic()
    entry = recipe.inputs[0]
    LOGGER.info("export started", extra={"dataset": entry.dataset, "groups": len(entry.groups)})
    try:
        with rasterio.Env(**process_gdal_options()):
            group_count = len(entry.groups)
            files: list[tuple[str, str]] = []
            listed: list[BandsFile] = []
            styles: list[tuple[str, bytes]] = []
            layout = recipe.output.layout  # type: ignore[union-attr]  # `check_export`: a crop
            notice = attachments.files[NOTICE_FILENAME]
            if is_radar(recipe):
                radar, groups, lines = state.plan_radar(attachments.bands if layout is not None else ())
                group_count = len(groups)
                # The groups as the ZIP holds them, which a pass that splits makes more than the recipe's (A15).
                notice = notice_with_groups(notice_with_scenes(notice, lines), groups, EXPORTS_DIR if layout else "")
                state.total = sum(output.blocks for output in radar) + 1
                for index, output in enumerate(radar):
                    data_name, mask_name, dtype = state.write_radar(index, output, layout.form if layout else None)
                    if layout is None:
                        folder = group_dirname(output.group, group_count)
                        asset = output.plan.assets[0]
                        files.append((folder + crop_filename(asset), data_name))
                        files.append((folder + mask_filename(asset), mask_name))
                        continue
                    folder = EXPORTS_DIR + group_dirname(output.group, group_count)
                    files.append((folder + output.plan.name, data_name))
                    files.append((folder + output.plan.mask_name, mask_name))
                    styles += state.style(folder + output.plan.name, data_name, output.members, attachments)
                    listed.append(
                        BandsFile(
                            folder + output.plan.name,
                            output.members,
                            ["none"] * len(output.members),
                            [meta.resolution_m for meta in output.members],
                            dtype if layout.form != "per_band" else None,
                        )
                    )
            elif layout is None:
                outputs = state.plan()
                state.total = sum(output.blocks for output in outputs) + 1
                for index, output in enumerate(outputs):
                    data_name, mask_name = state.write(index, output)
                    folder = group_dirname(output.group, group_count)
                    files.append((folder + crop_filename(output.asset), data_name))
                    files.append((folder + mask_filename(output.asset), mask_name))
            else:
                laid = state.plan_layout(attachments.bands)
                state.total = sum(output.blocks for output in laid) + 1
                for index, output in enumerate(laid):
                    data_name, mask_name, dtype = state.write_layout(index, output, layout.form)
                    folder = EXPORTS_DIR + group_dirname(output.group, group_count)
                    files.append((folder + output.plan.name, data_name))
                    files.append((folder + output.plan.mask_name, mask_name))
                    styles += state.style(folder + output.plan.name, data_name, output.members, attachments)
                    target = output.plan.resolution_m if layout.form == "multi_band" else None
                    listed.append(
                        BandsFile(
                            folder + output.plan.name,
                            output.members,
                            [resampling_for(meta, target) for meta in output.members],
                            [target if target is not None else meta.resolution_m for meta in output.members],
                            dtype if layout.form != "per_band" else None,
                        )
                    )
            engine = engine_versions()
            finished = datetime.now(UTC)
            document = recipe_with_methods(
                job_recipe_document(
                    recipe.model_dump(mode="json"),
                    attribution=attachments.attribution,
                    result={"engine": engine, "scaling": []},
                    started=started,
                    finished=finished,
                    notices=attachments.notices,
                    keyed=provider_in_use(),
                ),
                dataset=attachments.dataset,
                acquired_on=attachments.acquired_on,
            )
            methods = methods_of(document)
            assert methods is not None
            texts = [
                (AOI_FILENAME, attachments.files[AOI_FILENAME].encode("utf-8")),
                (RECIPE_FILENAME, document),
                (CITATION_FILENAME, attachments.files[CITATION_FILENAME].encode("utf-8")),
                (NOTICE_FILENAME, notice.encode("utf-8")),
            ]
            if layout is not None:
                texts += styles
                texts += [(member, text.encode("utf-8")) for member, text in class_files(listed)]
                texts.append(
                    (
                        EXPORTS_DIR + BANDS_FILENAME,
                        bands_text(
                            title=attachments.dataset.title if attachments.dataset else entry.dataset,
                            form=layout.form,
                            files=listed,
                            common_resolution=layout.resolution_m,
                            notes=attachments.notes,
                        ).encode("utf-8"),
                    )
                )
            path = state.pack(files, texts)
            state.tick()
    except BaseException:
        state.cleanup()
        LOGGER.warning("export failed", extra={"dataset": entry.dataset, "blocks": state.done})
        raise
    members = tuple(member for member, _ in files) + tuple(member for member, _ in texts)
    LOGGER.info(
        "export finished",
        extra={
            "dataset": entry.dataset,
            "groups": len(entry.groups),
            "assets": len(entry.assets),
            "blocks": state.done,
            "bytes": path.stat().st_size,
            "seconds": round(time.monotonic() - clock, 3),
        },
    )
    return ExportResult(
        path=path,
        members=members,
        groups=len(entry.groups),
        assets=len(entry.assets),
        blocks=state.done,
        engine=engine,
        started=started,
        finished=finished,
        attribution=attachments.attribution,
        methods=methods,
        notices=attachments.notices,
    )


def read_attachments(workdir: Path) -> Attachments:
    """What `jobs` wrote next to the recipe; :class:`AttachmentsInvalid` if it is not that."""
    try:
        data = json.loads(workfile_path(workdir, ATTACHMENTS_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise AttachmentsInvalid("the attachments of the export cannot be read") from None
    return Attachments.from_json(data)
