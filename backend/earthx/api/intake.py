"""Order intake: from an order to the recipe a worker runs (adr/0014 §4.1, M4-07b).

`api` is the one place that sees items, the registry and the network at once, so it
is where an *order* — datasets, items, asset keys, AOI, steps, output, no address —
becomes a :class:`~earthx.processing.recipe.Recipe`. The routes that call this
(M4-08b, M4-14) come later; nothing here is a route.

:func:`accept_order` goes in stages, and each stage turns an order away before the
next one costs anything (the status in brackets):

1. the order parses and validates (422); it carries no address and no ``recipe_id``
   (400, F1), a job wants a raster output or a crop — an export, without steps and at
   native resolution (422, M4-11a). An order of recipe version 1 is rewritten as version 2 first, up to
   :data:`VERSION_1_ACCEPTED_UNTIL` (:func:`parse_order`, adr/0020 §11);
2. its size is within the caps (413, 422) — no network yet;
3. the dataset exists (422), its licence reaches *processing* (403, B11), every step
   is an operator this platform runs as a job and ``applicable`` to this dataset
   (422) — still no network;
4. the items are fetched through the item source (422 for one the source lacks,
   502/503/504 for the source's own failures);
5. a raster order names no assets: they are derived from ``output.bands`` and the steps, only those that a band of
   the output needs are read (:func:`derive_assets`, adr/0020 §5); a group the AOI does not touch drops out, as in the
   crop (M3-17); none left is 422;
6. each asset is resolved (:func:`~earthx.access.resolve.resolve_asset`), its host
   checked against the ``asset_hosts`` of **its own dataset** (502, adr/0014 §8), its
   bands, scaling source and ground sample distance read off the item (adr/0014
   §5.4, F7);
7. each input gets its version (adr/0014 §4.6, F4): the checksum, else — for a COG —
   the ETag of a ``HEAD`` through `gateway`, else the item's ``updated``. A source
   that cannot say leaves the version empty, and with it the cache (Q11);
8. an export (M4-11a) carries the footprints of its items, is refused above 5 GB by
   the cost estimate (413, F5) and for a Zarr dataset (422, F6), and gets the side
   files of its ZIP (:func:`export_attachments`).

An item without an acquisition date is refused (422) where the attribution of the dataset names
the year of acquisition (NM4-01): the year is never taken from the clock.

:func:`estimate_order` stops after stage 6: the cost estimate needs the recipe, not the
versions, so it makes no ``HEAD`` and gives the recipe no ``recipe_id`` (M4-13a). What only
stage 7 finds — an asset the source no longer has — is therefore not found by an estimate.

Nothing here logs an AOI, an address or a hash (adr/0014 §4.7); the texts of
:class:`OrderRefused` name fields, datasets, items and operators only.
"""

from __future__ import annotations

import asyncio
import json
import logging
import math
import re
import secrets
from collections.abc import Awaitable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any

from pydantic import ValidationError
from shapely.errors import ShapelyError
from shapely.geometry import box, mapping
from shapely.geometry import shape as shapely_shape
from shapely.ops import unary_union

from earthx.access.band_export import (
    EXPORTS_DIR,
    BandMeta,
    ExportPlanError,
    band_count,
    band_meta_of_items,
    plan_files,
    resampling_for,
)
from earthx.access.crop_rules import mosaic_order, target_crs
from earthx.access.download import (
    AOI_FILENAME,
    CITATION_FILENAME,
    NOTICE_FILENAME,
    RADAR_ONE_RESOLUTION,
    AoiOutsideItems,
    InvalidAoi,
    asset_gsd,
    asset_pixel_size,
    attribution_text,
    attribution_years,
    build_notice_text,
    compute_crop_region,
    filter_items_intersecting_aoi,
    parse_aoi_geometry,
)
from earthx.access.qgis_style import DEFAULT_STYLE_FORMAT, ExportStyle, collection_look
from earthx.access.radar import RADAR_GRID_LINE, item_line_times
from earthx.access.resolve import (
    AssetNotOnItem,
    InvalidAssetKey,
    MalformedItem,
    NoReader,
    ResolvedAsset,
    resolve_asset,
)
from earthx.adapters import RetiredCollection, UnknownCollection, dataset_config
from earthx.api.citation import citation_bib
from earthx.api.item_source import ItemSource, OrderRefused, fetch_item_or_refuse, malformed_item_detail
from earthx.catalog.providers import KeyProvider
from earthx.catalog.registry import (
    AcquisitionYearMissing,
    AcquisitionYears,
    AssetChecksum,
    Attributable,
    DataFormat,
    DatasetConfig,
    DatasetRegistry,
    Georeferencing,
    LicenseTier,
    MissingProperty,
    RetiredDatasetError,
    UnknownDatasetError,
    acquisition_day,
    overpass_key,
)
from earthx.gateway import (
    Gateway,
    GatewayError,
    Policy,
    UpstreamError,
    UrlRejected,
    UrlTooLong,
    day_key,
    inspect_url,
)
from earthx.processing.errors import AoiOutsideInputs, JobTooLarge, RecipeInvalid, UnknownOperator, UnsupportedRecipe
from earthx.processing.export import Attachments, AttachmentsInvalid
from earthx.processing.methods import DatasetFacts, recipe_with_methods
from earthx.processing.mosaic import lies_on_grid
from earthx.processing.operators import OperatorRegistry, Tier, applicable
from earthx.processing.plan import check_bands, estimate, needed_source_bands, plan_steps
from earthx.processing.recipe import (
    RECIPE_VERSION,
    Band,
    CropOutput,
    InputRequest,
    InputVersion,
    Provenance,
    RasterOutput,
    Recipe,
    RecipeNotice,
    RecipeRequest,
    cache_key,
    document_bytes,
    engine_versions,
    input_version,
    job_recipe_document,
    loads_i_json,
    parse_request,
    recipe_from_data,
)
from earthx.processing.upgrade import NamesOf, is_version_1, key_names, upgrade_order
from earthx.readers.reference_store import REFS_KEY
from earthx.readers.zarr_reader import split_asset_key

LOGGER = logging.getLogger("earthx.api.intake")

__all__ = [
    "MAX_ORDER_ITEMS",
    "MAX_ORDER_STEPS",
    "VERSION_1_ACCEPTED_UNTIL",
    "AcceptedOrder",
    "EstimatedOrder",
    "OrderRefused",
    "accept_order",
    "acquired_day",
    "check_recipe_hosts",
    "crop_recipe_json",
    "describe_bands",
    "estimate_order",
    "export_attachments",
    "footprint_of",
    "band_sources",
    "job_recipe_json",
    "job_side_files",
    "parse_order",
    "recipe_json_with_methods",
    "version_1_accepted",
]

# The starting values of an order's size (Otto, M4-07b F5; the cap of 16 assets fell with NM4-43c, adr/0020 §7: the
# memory estimate of a run guards the bands, `processing.plan.MAX_JOB_MEMORY_BYTES`). One input per order until
# the licence of a combination is decided (architekturplan 7.1).
# The number of items is a guard against abuse, not a limit of the subject (adr/0032 §10.3, F13, Otto 11.11.2026):
# the size of a job is decided by its estimate (bytes, memory, runtime), not by a count of 25.
MAX_ORDER_ITEMS = 2000
MAX_ORDER_STEPS = 16

#: The last day `api` takes an order of recipe version 1 and rewrites it (adr/0020 §11): 30 days after NM4-43e, the
#: panel that sends version 2, is deployed. Until that is, there is no day and version 1 is taken; NM4-43e sets it
#: and logs it, and one line here closes the door.
VERSION_1_ACCEPTED_UNTIL: date | None = None

# What a version may hold (`processing.recipe.Text`).
_ETAG_MAX_CHARS = 256

# The source says the object is not there (any more): the job would fail later.
_GONE = frozenset({404, 410})

# DS-04 plan §4.3: S3 hands out its checksum over the whole object when asked, as eight bytes in base64.
_CHECKSUM_MODE = {"x-amz-checksum-mode": "ENABLED"}
_CRC64NVME = re.compile(r"[A-Za-z0-9+/]{11}=")


@dataclass(frozen=True, slots=True)
class AcceptedOrder:
    """What an order became.

    ``skipped_items`` are the items of the order that the recipe leaves out because
    the AOI does not touch them (F4) — the answer must say so, or the recipe would
    hold fewer scenes than the person asked for without a word.
    """

    recipe: Recipe
    cacheable: bool
    skipped_items: tuple[str, ...]
    #: For an export only (M4-11a): the side files of its ZIP, built here because only `api`
    #: reads the registry and sees the origin of the AOI.
    attachments: Attachments | None = None
    #: The UTC day of acquisition of the scenes of the recipe, if they all share one (Otto, 14.10.2026);
    #: the date in the name of every download of the job. See :func:`_acquired_on`.
    acquired_on: date | None = None
    #: The years the scenes of the recipe were acquired in, if the attribution of the dataset names a year (NM4-01).
    acquired_years: AcquisitionYears | None = None
    #: The order named whole scenes and no area, so the AOI of its recipe is the union of their
    #: footprints (M4-30). Kept with the job: the recipe cannot tell it from an area somebody drew.
    scene_aoi: bool = False
    #: Where the area of a raster order came from, if the person said (M4-30). Like ``attachments`` for an
    #: export, it is kept with the job and named in the files of its ZIP; never in the recipe or its hash.
    aoi_provenance: Mapping[str, str] | None = None
    #: The provider whose key of the account the job reads with (M5-48 §2.5), ``None`` for an entry without one.
    key_provider: KeyProvider | None = None


@dataclass(frozen=True, slots=True)
class EstimatedOrder:
    """An order as far as the estimate needs it: a recipe with no versions and no ``recipe_id``."""

    recipe: Recipe
    skipped_items: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class _Prepared:
    """Stages 1 to 6: the checked order, its dataset and one target per item and asset."""

    request: RecipeRequest
    entry: InputRequest
    config: DatasetConfig
    groups: list[list[str]]
    skipped: tuple[str, ...]
    targets: list[_Target]
    #: The AOI of the recipe: the order's own, or the union of the scenes' footprints (M4-12).
    aoi: dict[str, Any]
    #: Whether that is the union, because the order had none of its own (M4-30).
    scene_aoi: bool = False
    #: The years the scenes of the targets were acquired in, if the attribution names a year (NM4-01).
    years: AcquisitionYears | None = None


async def accept_order(
    raw: bytes | str,
    *,
    registry: DatasetRegistry,
    operators: OperatorRegistry,
    item_source: ItemSource,
    gateway: Gateway,
    aoi_provenance: Mapping[str, str] | None = None,
    style: ExportStyle | None = None,
    style_format: str = DEFAULT_STYLE_FORMAT,
) -> AcceptedOrder:
    """The order as a recipe with a ``recipe_id`` — or an :class:`OrderRefused` (module docstring).

    ``aoi_provenance`` (M4-11 F4, M4-30) is where a place-search AOI came from (``attribution``,
    ``license``, ``source``), checked by the caller; it only goes into the side files of an export
    or of a raster job's ZIP, never into the recipe or its hash. ``style`` (M5-64) is how the layer of an
    export is drawn, for the style file of its files, and ``style_format`` its form; both go into the attachments, never
    into the recipe.
    """
    try:
        accepted = await _accept(raw, registry, operators, item_source, gateway, aoi_provenance, style, style_format)
    except OrderRefused as refused:
        _log_refused(refused)
        raise
    recipe = accepted.recipe
    LOGGER.info(
        "order accepted",
        extra={
            "order_recipe_id": recipe.recipe_id,
            "order_dataset": recipe.inputs[0].dataset,
            "order_items": sum(len(group) for group in recipe.inputs[0].groups),
            "order_assets": len(recipe.inputs[0].assets),
            "order_operators": [step.op for step in recipe.steps],
            "order_cacheable": accepted.cacheable,
        },
    )
    return accepted


def _log_refused(refused: OrderRefused) -> None:
    LOGGER.info(
        "order refused",
        extra={"order_stage": refused.stage, "order_status": refused.status_code, "order_reason": refused.detail},
    )


async def estimate_order(
    raw: bytes | str,
    *,
    registry: DatasetRegistry,
    operators: OperatorRegistry,
    item_source: ItemSource,
    aoi_provenance: Mapping[str, str] | None = None,
    announce: bool = True,
) -> EstimatedOrder:
    """The order as a recipe for the cost estimate — or an :class:`OrderRefused` (module docstring).

    Stages 1 to 6 of :func:`accept_order`, then the same checks of hosts and band names
    on a recipe without versions. No request to an asset is made. ``aoi_provenance`` is
    only checked (M4-11 F4, M4-30); an estimate builds no side files. Without ``announce``
    no line says "order estimated": the measure of an area (NM4-19) takes the recipe and
    writes a line of its own.
    """
    try:
        prepared = await _prepare(raw, registry, operators, item_source, aoi_provenance)
        recipe = _recipe_of(prepared, [None] * len(prepared.targets), None, registry, operators)
    except OrderRefused as refused:
        _log_refused(refused)
        raise
    if not announce:
        return EstimatedOrder(recipe, prepared.skipped)
    LOGGER.info(
        "order estimated",
        extra={
            "order_dataset": recipe.inputs[0].dataset,
            "order_items": sum(len(group) for group in recipe.inputs[0].groups),
            "order_assets": len(recipe.inputs[0].assets),
            "order_operators": [step.op for step in recipe.steps],
        },
    )
    return EstimatedOrder(recipe, prepared.skipped)


async def _prepare(
    raw: bytes | str,
    registry: DatasetRegistry,
    operators: OperatorRegistry,
    item_source: ItemSource,
    aoi_provenance: Mapping[str, str] | None = None,
) -> _Prepared:
    _refuse_a_recipe(raw)
    request, legacy = _parse_order(raw, operators, registry, None)
    entry = _check_scope(request)
    export = isinstance(request.output, CropOutput)
    if aoi_provenance is not None and request.aoi is None:
        # Whole scenes have no area to attribute: the file is the union of their footprints (M4-30).
        raise OrderRefused(
            400, "aoiProvenance says where the area of the order came from; an order without aoi has none", "order"
        )

    try:
        config = dataset_config(registry, entry.dataset)
    except RetiredCollection as error:
        raise OrderRefused(410, error.retired.message, "dataset") from None
    except UnknownCollection:
        raise OrderRefused(422, f"no dataset {entry.dataset!r}", "dataset") from None
    if config.license.tier is not LicenseTier.PROCESSING:
        raise OrderRefused(
            403, f"the licence of {config.dataset_id!r} does not permit processing (KLAERUNGEN B11)", "license"
        )
    if export and config.zarr is not None:
        raise OrderRefused(422, "export jobs read COG assets only for now; this dataset is a Zarr store", "applicable")
    _check_steps(request, config, operators)

    ids = [item for group in entry.groups for item in group]
    fetched = await _gather(fetch_item_or_refuse(item_source, entry.dataset, item, not_found=422) for item in ids)
    items = dict(zip(ids, fetched, strict=True))
    if not export:
        if legacy is not None:
            request = _rewritten_for(legacy, items[ids[0]], config, operators)
        entry = entry.model_copy(update={"assets": derive_assets(request, items[ids[0]], config, operators)})
    aoi = request.aoi.model_dump(mode="json") if request.aoi is not None else _whole_scenes_aoi(list(items.values()))
    groups, skipped = _groups_the_aoi_touches(entry.groups, items, aoi, export)

    policy = Policy(allowed_hosts=frozenset(config.source.asset_hosts))
    separator = config.zarr.variable_separator if config.zarr is not None else None
    if export:
        groups = [_mosaic_ordered(group, items, config, entry.assets[0], policy)[0] for group in groups]
    else:
        groups = _one_overpass(groups, items, config, entry.assets[0], policy)
    targets = [
        _Target(items[item_id], _resolve_checked(items[item_id], config, asset, policy), separator, policy, config)
        for group in groups
        for item_id in group
        for asset in entry.assets
    ]
    try:
        years = attribution_years(config, [target.item for target in targets])
    except AcquisitionYearMissing as error:
        raise OrderRefused(422, f"{error}; the attribution of {config.dataset_id!r} names the year", "attribution") from None
    return _Prepared(request, entry, config, groups, skipped, targets, aoi, scene_aoi=request.aoi is None, years=years)


async def _accept(
    raw: bytes | str,
    registry: DatasetRegistry,
    operators: OperatorRegistry,
    item_source: ItemSource,
    gateway: Gateway,
    aoi_provenance: Mapping[str, str] | None = None,
    style: ExportStyle | None = None,
    style_format: str = DEFAULT_STYLE_FORMAT,
) -> AcceptedOrder:
    prepared = await _prepare(raw, registry, operators, item_source, aoi_provenance)
    key_provider = registry.key_provider(prepared.config)
    # No request without the key goes to a key host (adr/0034 §5.4): a keyed input has the version its item names.
    versions = await _gather(
        _version_of(target, gateway) if key_provider is None else _own_version(target) for target in prepared.targets
    )
    recipe = _recipe_of(prepared, versions, secrets.token_urlsafe(16), registry, operators)
    try:
        estimate(recipe, operators)
    except JobTooLarge as error:
        raise OrderRefused(413, str(error), "size") from None
    except AoiOutsideInputs as error:
        raise OrderRefused(422, str(error), "aoi") from None
    except UnsupportedRecipe as error:
        # No pixel size to estimate from, or a target grid over the side the core allows (M4-25).
        raise OrderRefused(422, str(error), "scope") from None
    except RecipeInvalid:
        # A band name the item does not describe: not this stage's business, which is the size
        # alone. The queue's own estimate (`submit`) and the core meet it where they always did.
        pass
    acquired_on = _acquired_on(prepared)
    if not isinstance(recipe.output, CropOutput):
        return AcceptedOrder(
            recipe,
            cache_key(recipe) is not None,
            prepared.skipped,
            acquired_on=acquired_on,
            acquired_years=prepared.years,
            scene_aoi=prepared.scene_aoi,
            aoi_provenance=dict(aoi_provenance) if aoi_provenance else None,
            key_provider=key_provider,
        )
    kept = {item_id for group in prepared.groups for item_id in group}
    try:
        attachments = export_attachments(
            prepared.config,
            recipe,
            bands=layout_bands(prepared, recipe) if recipe.output.layout is not None else (),
            scene_aoi=prepared.scene_aoi,
            dropped=[item_id for group in prepared.entry.groups if kept.isdisjoint(group) for item_id in group],
            aoi_provenance=aoi_provenance,
            accepted_at=datetime.now(UTC),
            acquired_on=acquired_on,
            years=prepared.years,
            style=style,
            style_format=style_format,
        )
    except AttachmentsInvalid:
        # The limit of the notice grows with the scenes (F4 = 2, plan M5-30b §6): up to MAX_ORDER_ITEMS scenes with ids
        # of full length fit, so this does not trigger for an order that passed the count above. A safety net: a
        # refusal of the order's size, never a 500.
        raise OrderRefused(413, "this export names more scenes than the notes of its ZIP can list; select fewer", "size") from None
    return AcceptedOrder(
        recipe,
        False,
        prepared.skipped,
        attachments,
        acquired_on,
        prepared.years,
        scene_aoi=prepared.scene_aoi,
        key_provider=key_provider,
    )


def _acquired_on(prepared: _Prepared) -> date | None:
    """The day of acquisition all the scenes of the recipe share, else ``None`` (Otto, 14.10.2026).

    The rule for one scene is :func:`~earthx.catalog.registry.acquisition_day`. An order whose scenes
    lie on several days (an export over a month) or whose dataset has no single day (the DEM) has none,
    and its downloads are named by the day of the run, marked ``run``.
    """
    return acquired_day([target.item for target in prepared.targets], prepared.config)


def acquired_day(items: Sequence[Mapping[str, Any]], config: DatasetConfig) -> date | None:
    """The one place of the rule: the day all of ``items`` were acquired, else ``None``.

    The name of every download and the methods text take the day from here (Otto, 22.10.2026).
    """
    viewer = config.viewer
    if viewer is None:
        return None
    days = {acquisition_day(item, viewer) for item in items}
    return days.pop() if len(days) == 1 else None


def _recipe_of(
    prepared: _Prepared,
    versions: Sequence[InputVersion | None],
    recipe_id: str | None,
    registry: DatasetRegistry,
    operators: OperatorRegistry,
) -> Recipe:
    """The recipe of a prepared order, with its hosts and band names checked."""
    request, entry = prepared.request, prepared.entry
    data = {
        "recipe_version": request.recipe_version,
        "inputs": [
            {
                "name": entry.name,
                "dataset": entry.dataset,
                "groups": prepared.groups,
                "assets": entry.assets,
                "resolved": [
                    _resolved_json(target, version) for target, version in zip(prepared.targets, versions, strict=True)
                ],
                **(
                    {"footprints": {target.item["id"]: footprint_of(target.item) for target in prepared.targets}}
                    if isinstance(request.output, CropOutput)
                    else {}
                ),
                **line_times_of(prepared.config, {target.item["id"]: target.item for target in prepared.targets}.values()),
            }
        ],
        "aoi": prepared.aoi,
        "steps": [step.model_dump(mode="json") for step in request.steps],
        "output": request.output.model_dump(mode="json"),
    }
    if recipe_id is not None:
        data["recipe_id"] = recipe_id
    try:
        recipe = recipe_from_data(data, operators)
    except RecipeInvalid as error:
        # Only reachable when an item breaks a rule the recipe models state (a CRS
        # field of the wrong kind, say) — the source's mistake, not the caller's.
        raise OrderRefused(
            502, f"the items of {prepared.config.dataset_id!r} do not make a valid recipe: {error}", "recipe"
        ) from None
    check_recipe_hosts(recipe, registry)
    try:
        check_bands(recipe, operators)
    except RecipeInvalid as error:
        raise OrderRefused(422, str(error), "applicable") from None
    if isinstance(recipe.output, CropOutput) and recipe.output.layout is not None:
        layout_bands(prepared, recipe)
    return recipe


def layout_bands(prepared: _Prepared, recipe: Recipe) -> list[BandMeta]:
    """The assets of an export with a layout as the items describe them; 422 where they make no plan (NM4-75).

    The pixel size of an asset is the finest of its items, as the estimate takes it.
    """
    assert isinstance(recipe.output, CropOutput) and recipe.output.layout is not None
    layout = recipe.output.layout
    if layout.form != "per_band":
        several = [
            asset
            for asset in recipe.inputs[0].assets
            if any((band_count(target.item, asset) or 1) > 1 for target in prepared.targets if target.item_asset == asset)
        ]
        if several:
            raise OrderRefused(
                422, f"{', '.join(several)} has several bands in one file; only one file per band can hold it", "scope"
            )
    bands = [
        band_meta_of_items(
            [target.item for target in prepared.targets if target.item_asset == asset],
            asset,
            unit=prepared.config.band_unit(asset),
            categorical=prepared.config.mask is not None and prepared.config.mask.asset == asset,
            classes=prepared.config.class_rows(asset),
            look=collection_look(prepared.config, asset),
        )
        for asset in recipe.inputs[0].assets
    ]
    try:
        plan_files(layout.form, bands, layout.resolution_m)
    except ExportPlanError as error:
        raise OrderRefused(422, str(error), "scope") from None
    if prepared.config.georeferencing is Georeferencing.GCP_TPS and any(
        resampling_for(meta, layout.resolution_m) != "none" for meta in bands
    ):
        # Radar geometry is never resampled (DS-04d), refused before the queue as the download refuses it.
        raise OrderRefused(422, RADAR_ONE_RESOLUTION, "scope")
    return bands


def layout_notes(recipe: Recipe) -> list[str]:
    """The line for the head of ``BANDS.txt`` where the scenes of the export lie in more than one CRS."""
    entry = recipe.inputs[0]
    for group in entry.groups:
        crs = sorted(
            {
                item.asset.crs
                for item in entry.resolved
                if item.asset.asset == entry.assets[0] and item.asset.item_id in group and item.asset.crs
            }
        )
        if len(crs) > 1:
            target = target_crs(
                {item.asset.item_id: item.asset.crs for item in entry.resolved if item.asset.asset == entry.assets[0] and item.asset.item_id in group}
            )
            return [
                "Note: the scenes of a mosaic of this export lie in more than one coordinate reference system "
                f"({', '.join(crs)}); those not in {target} were reprojected to it and merged."
            ]
    return []


def side_files(
    config: Attributable,
    *,
    groups: Sequence[Sequence[str]],
    assets: Sequence[str],
    aoi: Mapping[str, Any],
    dropped: Sequence[str],
    accepted_at: datetime,
    years: AcquisitionYears | None,
    at: datetime | None = None,
    raster_result: bool = False,
    layout: tuple[Mapping[str, tuple[str, str]], float | None] | None = None,
) -> dict[str, str]:
    """``ATTRIBUTION.txt``, ``citation.bib`` and ``aoi.geojson`` as the synchronous crop writes them.

    The one place that builds them for a job's ZIP, the export's (:func:`export_attachments`) and
    the raster job's (:func:`job_side_files`); the crop itself has them from ``build_download_zip``
    with the same functions. ``aoi`` is the geometry with the ``properties`` that go into the file.
    ``years`` are those the scenes were acquired in, which both attributions name (NM4-01); ``at`` and
    ``raster_result`` are those of :func:`~earthx.access.download.build_notice_text`. ``layout`` (NM4-75) is the
    files of an export with a layout, ``(file names by asset, common resolution)``.
    """
    names, common = layout if layout is not None else (None, None)
    notice = build_notice_text(
        config,
        item_ids=[item_id for group in groups for item_id in group],
        assets=list(assets),
        group_item_ids=[list(group) for group in groups] if len(groups) > 1 else None,
        skipped_item_ids=list(dropped),
        aoi_geometry=aoi,
        years=years,
        at=at,
        raster_result=raster_result,
        file_names=names,
        common_resolution=common,
        group_prefix=EXPORTS_DIR if layout is not None else "",
        # DS-04d: files placed by GCPs stay in radar geometry; an export adds each scene's window when it runs.
        radar_lines=[RADAR_GRID_LINE] if getattr(config, "georeferencing", None) is Georeferencing.GCP_TPS else [],
    )
    return {
        NOTICE_FILENAME: notice,
        CITATION_FILENAME: citation_bib(config, downloaded=accepted_at.date(), years=years).decode("utf-8"),
        AOI_FILENAME: json.dumps(aoi),
    }


def export_attachments(
    config: DatasetConfig,
    recipe: Recipe,
    *,
    dropped: Sequence[str],
    aoi_provenance: Mapping[str, str] | None,
    accepted_at: datetime,
    years: AcquisitionYears | None,
    acquired_on: date | None = None,
    bands: Sequence[BandMeta] = (),
    scene_aoi: bool = False,
    style: ExportStyle | None = None,
    style_format: str = DEFAULT_STYLE_FORMAT,
) -> Attachments:
    """The side files of an export's ZIP, as the synchronous crop writes them (M4-11 F3, F4, K3).

    ``bands`` (NM4-75): the assets as the items describe them, for the files of an output with a layout; with them
    ``style`` and the true-colour bands of the entry, for the QGIS style of each file (M5-64).

    ``ATTRIBUTION.txt`` with the groups the recipe reads, the items of groups the AOI did
    not touch at all (the crop names only those, not single items left out of a group) and
    the origin of a place-search AOI; ``citation.bib`` dated the day of acceptance;
    ``aoi.geojson`` the AOI with that origin as ``properties``, like the crop's. And the
    attribution for the provenance of ``recipe.json``.
    """
    entry = recipe.inputs[0]
    aoi = recipe.aoi.model_dump(mode="json")
    if scene_aoi:
        aoi = {**aoi, "properties": dict(SCENE_AOI_PROPERTIES)}
    elif aoi_provenance:
        aoi = {**aoi, "properties": dict(aoi_provenance)}
    attribution = attribution_text(config, years=years)
    layout = recipe.output.layout if isinstance(recipe.output, CropOutput) else None
    names = None
    if layout is not None:
        plans = plan_files(layout.form, bands, layout.resolution_m)
        names = ({asset: (plan.name, plan.mask_name) for plan in plans for asset in plan.assets}, layout.resolution_m)
    return Attachments(
        files=side_files(
            config,
            groups=entry.groups,
            assets=entry.assets,
            aoi=aoi,
            dropped=dropped,
            accepted_at=accepted_at,
            years=years,
            layout=names,
        ),
        attribution=(attribution,) if attribution else (),
        notices=recipe_notices(config),
        dataset=DatasetFacts.of(config),
        acquired_on=acquired_on,
        bands=tuple(bands),
        notes=tuple(layout_notes(recipe)) if bands else (),
        scenes=sum(len(group) for group in entry.groups) + len(dropped),
        style=style if bands else None,
        true_color=tuple(config.true_color) if bands else (),
        style_format=style_format if bands else DEFAULT_STYLE_FORMAT,
    )


#: ``properties`` of ``aoi.geojson`` where the order named whole scenes and no area (M4-30).
SCENE_AOI_PROPERTIES = {"earthx:aoi": "union of the footprints of the scenes; the order named no area"}


def job_side_files(
    config: Attributable | None,
    body: Mapping[str, Any],
    *,
    finished: datetime,
    years: AcquisitionYears | None,
    scene_aoi: bool,
    aoi_provenance: Mapping[str, str] | None = None,
) -> dict[str, str]:
    """The side files of a raster job's ZIP, built at the download from the job's own recipe (M4-30).

    The same three files and the same functions as the export and the crop (:func:`side_files`), not
    stored: a result is shared between orders, the ZIP of each is its own. Built from ``finished``
    and ``years`` (those of the job's scenes, NM4-01) alone, so that two requests give the same bytes and
    the ETag of the ZIP holds. ``scene_aoi``
    marks ``aoi.geojson`` as the union of the scenes' footprints where the recipe's area is that;
    ``aoi_provenance`` is the origin of a place-search area, which goes into the same ``properties``
    and the same line of the notice as in an export. An order has the one or the other.
    What the recipe does not keep — the groups the AOI did not touch, which the answer to the order
    named once — is not in the notice. A dataset the registry no longer knows has no notice and no
    citation to build: the area is all there is.
    """
    entry = body["inputs"][0]
    aoi = dict(body["aoi"])
    if scene_aoi:
        aoi["properties"] = dict(SCENE_AOI_PROPERTIES)
    elif aoi_provenance:
        aoi["properties"] = dict(aoi_provenance)
    if config is None:
        return {AOI_FILENAME: json.dumps(aoi)}
    return side_files(
        config,
        groups=entry["groups"],
        assets=entry["assets"],
        aoi=aoi,
        dropped=(),
        accepted_at=finished,
        years=years,
        at=finished,
        raster_result=True,
    )


def _refuse_a_recipe(raw: bytes | str) -> None:
    """F1: an order carries no address. A recipe — resolved, with a ``recipe_id`` — is not one.

    Not re-resolved, not trusted: the person sends the order, and `api` makes the
    recipe. Plain ``json.loads`` is enough here; a document it cannot read goes on
    to :func:`parse_request`, which says why.
    """
    try:
        document = json.loads(raw)
    except (ValueError, TypeError):
        return
    if not isinstance(document, dict):
        return
    inputs = document.get("inputs")
    resolved = isinstance(inputs, list) and any(isinstance(entry, dict) and "resolved" in entry for entry in inputs)
    if resolved or "recipe_id" in document:
        raise OrderRefused(
            400,
            "send the order without addresses: no `resolved` and no `recipe_id`; the platform resolves it",
            "order",
        )


def _check_scope(request: RecipeRequest) -> InputRequest:
    """What an order may ask for, judged before anything is fetched (F5)."""
    if len(request.inputs) != 1:
        raise OrderRefused(422, "an order has exactly one input", "order")
    if isinstance(request.output, CropOutput):
        # An export (M4-11a): the source's own values at native resolution (K1).
        if request.aoi is None and request.output.layout is None:
            raise OrderRefused(422, "an export needs an AOI: it is the area that is cut out", "order")
        if request.steps:
            raise OrderRefused(422, "an export has no steps; it delivers the source's own values", "order")
        if request.output.resolution_factor != 1:
            raise OrderRefused(422, "an export job reads at native resolution only (resolution_factor 1)", "order")
    elif not isinstance(request.output, RasterOutput):
        raise OrderRefused(422, "an order for a job asks for a raster or a crop output", "order")
    if len(request.steps) > MAX_ORDER_STEPS:
        raise OrderRefused(422, f"an order has at most {MAX_ORDER_STEPS} steps", "size")
    entry = request.inputs[0]
    count = sum(len(group) for group in entry.groups)
    if count > MAX_ORDER_ITEMS:
        raise OrderRefused(413, f"this order names {count} items; at most {MAX_ORDER_ITEMS} fit in one order", "size")
    return entry


def _check_steps(request: RecipeRequest, config: DatasetConfig, operators: OperatorRegistry) -> None:
    for index, step in enumerate(request.steps):
        try:
            operator = operators.operator(step.op, step.op_version)
        except UnknownOperator as error:
            raise OrderRefused(422, str(error), "applicable") from None
        if Tier.T2 not in operator.tiers:
            raise OrderRefused(422, f"step {index}: {step.op!r} does not run as a job", "applicable")
        if not operator.stock and not isinstance(request.output, CropOutput):
            raise OrderRefused(
                422,
                f"step {index}: {step.op!r} version {step.op_version} replaces or removes bands, as recipe version 1 "
                f"did; an order of version {RECIPE_VERSION} takes version {step.op_version + 1} or later",
                "applicable",
            )
        params = operator.params.model_validate_json(json.dumps(step.params), strict=True)
        reasons = applicable(operator, config, params)
        if reasons:
            raise OrderRefused(422, f"step {index}: {step.op!r} cannot run here: {'; '.join(reasons)}", "applicable")


async def _gather[T](awaitables: Iterable[Awaitable[T]]) -> list[T]:
    """All of them, concurrently; the first failure *in order* is raised, so the answer is stable."""
    results = await asyncio.gather(*awaitables, return_exceptions=True)
    for result in results:
        if isinstance(result, BaseException):
            raise result
    return results  # type: ignore[return-value]


def _groups_the_aoi_touches(
    groups: Sequence[Sequence[str]], items: Mapping[str, dict[str, Any]], aoi_json: Mapping[str, Any], export: bool
) -> tuple[list[list[str]], tuple[str, ...]]:
    """As the crop does (M3-17, F4): items the AOI does not touch drop out, a group with none drops entirely.

    Both the bbox of the item and, for the group as a whole, its real footprints
    count — a rotated scene whose bbox reaches the AOI but whose footprint does not
    is the case ``compute_crop_region`` exists for (M3-18 §13). An export judges by
    the footprints its recipe will carry (:func:`footprint_of`), so that the core
    never finds a group the AOI misses (review of M4-11a).
    """
    try:
        aoi = parse_aoi_geometry(aoi_json)
    except InvalidAoi as error:
        raise OrderRefused(422, str(error), "aoi") from None
    kept: list[list[str]] = []
    skipped: list[str] = []
    for group in groups:
        try:
            matched = filter_items_intersecting_aoi([items[item_id] for item_id in group], aoi)
        except (ValueError, TypeError):
            raise OrderRefused(502, "an item of the order carries a bbox that is not four numbers", "items") from None
        if matched:
            judged = [{"geometry": footprint_of(item)} for item in matched] if export else matched
            try:
                compute_crop_region(judged, aoi)
            except AoiOutsideItems:
                matched = []
        touched = {item["id"] for item in matched}
        skipped.extend(item_id for item_id in group if item_id not in touched)
        if touched:
            kept.append([item_id for item_id in group if item_id in touched])
    if not kept:
        raise OrderRefused(422, "the AOI does not touch any of the given items", "aoi")
    return kept, tuple(skipped)


def _whole_scenes_aoi(items: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """The AOI of an order that names whole scenes: the union of their footprints (M4-12 F5).

    An item without a usable footprint counts with its ``bbox``. The recipe carries this as
    its AOI, so that the core, the hash and the cost estimate see an order like any other.
    """
    shapes = []
    for item in items:
        footprint = footprint_of(item)
        try:
            if footprint is not None:
                shapes.append(shapely_shape(footprint))
                continue
            bbox = item.get("bbox")
            if isinstance(bbox, Sequence) and len(bbox) in (4, 6):
                west, south, east, north = (float(bbox[i]) for i in ((0, 1, 2, 3) if len(bbox) == 4 else (0, 1, 3, 4)))
                shapes.append(box(west, south, east, north))
                continue
        except (ShapelyError, ValueError, TypeError):
            pass
        raise OrderRefused(502, "an item of the order carries neither a footprint nor a bbox that can be read", "items")
    union = unary_union(shapes)
    polygons = [part for part in getattr(union, "geoms", [union]) if part.geom_type in ("Polygon", "MultiPolygon")]
    if not polygons or union.is_empty:
        raise OrderRefused(422, "the scenes of the order have no area", "aoi")
    union = unary_union(polygons)
    west, _, east, _ = union.bounds
    if east - west > 180:
        raise OrderRefused(422, "the scenes of the order lie on both sides of the antimeridian", "aoi")
    return json.loads(json.dumps(mapping(union)))


def _mosaic_ordered(
    ids: Sequence[str], items: Mapping[str, dict[str, Any]], config: DatasetConfig, asset: str, policy: Policy
) -> tuple[list[str], dict[str, str | None]]:
    """``ids`` in the order the core reads a mosaic (:func:`~earthx.access.crop_rules.mosaic_order`), and the CRS of each.

    The CRS is that of ``asset``, resolved and checked against the hosts of the dataset. A single
    scene has no order, and nothing is resolved for it.
    """
    if len(ids) < 2:
        return list(ids), {}
    crs_by_item = {item_id: _resolve_checked(items[item_id], config, asset, policy).crs for item_id in ids}
    return mosaic_order(crs_by_item), crs_by_item


def _one_overpass(
    groups: list[list[str]],
    items: Mapping[str, dict[str, Any]],
    config: DatasetConfig,
    asset: str,
    policy: Policy,
) -> list[list[str]]:
    """A raster job with several scenes is the mosaic of one overpass, in the order the core reads (M4-12).

    The scenes share the overpass key of the registry (``results_group_by``, P19), the dataset
    offers reprojection (a scene off the grid is warped), and a Zarr store lies in one CRS. The
    list is then sorted by :func:`~earthx.access.crop_rules.mosaic_order`, so that the same
    overpass gives the same recipe however the order named its scenes. A group of one scene
    is left alone; more than one group is not a raster job.
    """
    if len(groups) != 1:
        raise OrderRefused(422, "a raster job takes one group: one scene, or the scenes of one overpass", "order")
    ids = groups[0]
    if len(ids) == 1:
        return groups
    if config.viewer is None:
        raise OrderRefused(422, f"{config.dataset_id!r} names no overpass, so its scenes are not mosaicked", "applicable")
    if not config.capabilities.reprojection and config.georeferencing is not Georeferencing.GCP_TPS:
        # Scenes in radar geometry are hung one under the other, never warped (DS-04d F6).
        raise OrderRefused(
            422, f"{config.dataset_id!r} does not allow reprojection, which a mosaic of scenes may need", "applicable"
        )
    keys: dict[str, tuple[str, ...]] = {}
    for item_id in ids:
        try:
            keys[item_id] = overpass_key(items[item_id], config.viewer)
        except MissingProperty as error:
            raise OrderRefused(502, f"item {item_id!r} lacks {error}, which names its overpass", "items") from None
    if len(set(keys.values())) > 1:
        first = keys[ids[0]]
        apart = [item_id for item_id in ids if keys[item_id] != first]
        raise OrderRefused(
            422,
            f"the scenes of a mosaic belong to one overpass; {', '.join(apart[:10])} differ from {ids[0]}",
            "items",
        )
    ordered, crs_by_item = _mosaic_ordered(ids, items, config, asset, policy)
    if config.zarr is not None:
        if len(set(crs_by_item.values())) > 1:
            raise OrderRefused(
                422, "a mosaic of Zarr scenes needs all scenes in one CRS; warping Zarr is not done yet", "applicable"
            )
        apart = _zarr_scenes_off_the_grid(ordered, items, asset, config.zarr.variable_separator)
        if apart:
            raise OrderRefused(
                422,
                f"the Zarr scenes {', '.join(apart[:10])} do not lie on the pixel grid of {ordered[0]} "
                "(another pixel size, or an origin that is no whole number of pixels away); "
                "warping Zarr is not done yet, so they cannot be mosaicked",
                "applicable",
            )
    return [ordered]


def _zarr_scenes_off_the_grid(
    ordered: Sequence[str], items: Mapping[str, dict[str, Any]], asset: str, separator: str | None
) -> list[str]:
    """The scenes whose own metadata proves that they are not on the grid of the first (M4-12a).

    A Zarr item carries neither ``proj:transform`` nor ``proj:shape``; it does carry the extent of its
    raster as ``proj:bbox`` (metres, for the EOPF Zarr collection) and the pixel size as ``gsd`` of its asset.
    That is enough to *prove* a scene off the grid with the rule of the core (``lies_on_grid``), not to
    prove it on: a scene without a usable ``proj:bbox`` or ``gsd`` is left to the run, which opens the
    store and refuses a scene off the grid with the same words.
    """
    group = split_asset_key(asset, separator)[0]

    def raster(item_id: str) -> tuple[float, float, float, float] | None:
        properties = items[item_id].get("properties")
        bbox = properties.get("proj:bbox") if isinstance(properties, Mapping) else None
        gsd = asset_gsd(items[item_id], group)
        if gsd is None or not isinstance(bbox, Sequence) or len(bbox) != 4:
            return None
        try:
            west, _, _, north = (float(value) for value in bbox)
        except (TypeError, ValueError):
            return None
        if not all(math.isfinite(value) for value in (west, north)) or max(abs(west), abs(north)) <= 360:
            return None  # not metres: the older collection's degrees (adr/0007 §3.4) say nothing about the grid
        return west, north, gsd, gsd

    anchor = raster(ordered[0])
    if anchor is None:
        return []
    return [
        item_id
        for item_id in ordered[1:]
        if (other := raster(item_id)) is not None and not lies_on_grid(anchor, other)
    ]


@dataclass(frozen=True, slots=True)
class _Target:
    item: Mapping[str, Any]
    ref: ResolvedAsset
    separator: str | None
    policy: Policy
    config: DatasetConfig

    @property
    def item_asset(self) -> str:
        """The key the item itself carries — the group side of a Zarr key."""
        return split_asset_key(self.ref.asset, self.separator)[0]


def _resolve_checked(item: Mapping[str, Any], config: DatasetConfig, asset: str, policy: Policy) -> ResolvedAsset:
    """:func:`resolve_asset`, then the address against this dataset's ``asset_hosts`` (adr/0014 §8)."""
    try:
        ref = resolve_asset(item, config, asset)
    except NoReader as error:
        raise OrderRefused(501, str(error), "resolve") from None
    except (InvalidAssetKey, AssetNotOnItem) as error:
        raise OrderRefused(422, str(error), "resolve") from None
    except MalformedItem as error:
        raise OrderRefused(502, str(error), "resolve") from None
    try:
        inspect_url(ref.href, policy)
    except (UrlRejected, UrlTooLong):
        raise OrderRefused(
            502, "the item points at a host this dataset does not declare (asset_hosts)", "hosts"
        ) from None
    return ref


def check_recipe_hosts(recipe: Recipe, registry: DatasetRegistry) -> None:
    """Every address of a recipe lies on the ``asset_hosts`` of its own dataset, or it is refused (adr/0014 §8).

    The intake calls it on what it just built; whoever takes a recipe from
    anywhere else — a queue row, a stored permalink — calls it before the recipe is
    run. A recipe is never passed on with an address nobody declared.
    """
    for entry in recipe.inputs:
        try:
            config = registry.get(entry.dataset)
        except RetiredDatasetError as error:
            raise OrderRefused(410, error.retired.message, "dataset") from None
        except UnknownDatasetError:
            raise OrderRefused(400, f"no dataset {entry.dataset!r}", "dataset") from None
        _check_hosts_of(recipe, config)


def _check_hosts_of(recipe: Recipe, config: DatasetConfig) -> None:
    """The addresses of the inputs of ``config``'s dataset, against its ``asset_hosts``."""
    policy = Policy(allowed_hosts=frozenset(config.source.asset_hosts))
    for entry in recipe.inputs:
        if entry.dataset != config.dataset_id:
            continue
        for resolved in entry.resolved:
            try:
                inspect_url(resolved.asset.href, policy)
            except (UrlRejected, UrlTooLong):
                raise OrderRefused(400, "the recipe names an address its dataset does not declare", "hosts") from None


# --- orders of version 1, the assets of a raster order -----------------------


def version_1_accepted(today: date | None = None) -> bool:
    """Whether an order of recipe version 1 is still taken today (UTC), up to and including the last day."""
    if VERSION_1_ACCEPTED_UNTIL is None:
        return True
    return (today or datetime.now(UTC).date()) <= VERSION_1_ACCEPTED_UNTIL


def _names_of(registry: DatasetRegistry | None, document: Any) -> NamesOf | None:
    """How an asset key gets its band names, where the dataset of the order is known (a Zarr key names variables)."""
    if registry is None:
        return None
    try:
        config = registry.get(document["inputs"][0]["dataset"])
    except (LookupError, TypeError, KeyError, IndexError):
        return None  # the order is refused for its dataset later, with the words that belong to that
    return key_names(config.zarr.variable_separator if config.zarr is not None else None)


def parse_order(
    raw: bytes | str,
    operators: OperatorRegistry,
    *,
    registry: DatasetRegistry | None = None,
    today: date | None = None,
) -> RecipeRequest:
    """The order of ``raw`` as a :class:`RecipeRequest`; an order of version 1 is rewritten as version 2 first.

    Version 1 is taken until :data:`VERSION_1_ACCEPTED_UNTIL` (adr/0020 §11), after that it is refused with the way
    out. The refusals name no value of the order (:class:`OrderRefused`, 422).
    """
    return _parse_order(raw, operators, registry, today)[0]


def _parse_order(
    raw: bytes | str, operators: OperatorRegistry, registry: DatasetRegistry | None, today: date | None
) -> tuple[RecipeRequest, dict[str, Any] | None]:
    """The request and, for an order of version 1, the document as it came: the assets of its items are not known yet,
    so the names it was rewritten with are those of the asset keys, and :func:`_rewritten_for` writes it again once the
    first item is there."""
    try:
        document = loads_i_json(raw)
        if is_version_1(document):
            if not version_1_accepted(today):
                raise OrderRefused(422, "recipe_version 1 is no longer accepted; send version 2", "order")
            upgraded = json.dumps(upgrade_order(document, _names_of(registry, document)), allow_nan=False)
            return parse_request(upgraded, operators), document
        return parse_request(raw, operators), None
    except RecipeInvalid as error:
        raise OrderRefused(422, str(error), "order") from None


def _rewritten_for(
    legacy: dict[str, Any], item: Mapping[str, Any], config: DatasetConfig, operators: OperatorRegistry
) -> RecipeRequest:
    """An order of version 1 written again with the band names its first item gives its assets.

    The panel orders assets, and an asset can hold several bands (``visual`` is ``visual_1`` … ``visual_3``): what
    the order asked for is every band of the assets it named, as version 1 read it. The names of a key come from the
    item where it lists the key, else from the key (:func:`~earthx.processing.upgrade.key_names`).
    """
    separator = config.zarr.variable_separator if config.zarr is not None else None
    known = dict(band_sources(item, config))
    fallback = key_names(separator)

    def names(key: str) -> list[str]:
        return known.get(key) or list(fallback(key))

    try:
        return parse_request(json.dumps(upgrade_order(legacy, names), allow_nan=False), operators)
    except RecipeInvalid as error:
        raise OrderRefused(422, str(error), "order") from None


def _may_carry_bands(asset: Mapping[str, Any]) -> bool:
    """An asset that is no thumbnail and, where it names a media type, a GeoTIFF; the panel offers the same, less
    strictly for an item that names no type at all (a dataset's own items do, the panel's filter is for the mixed bag
    of a catalogue)."""
    kind, roles = asset.get("type"), asset.get("roles")
    typed = not isinstance(kind, str) or kind.lower().startswith("image/tiff")
    return typed and "thumbnail" not in (roles or [])


def band_sources(item: Mapping[str, Any], config: DatasetConfig) -> list[tuple[str, list[str]]]:
    """Every asset key an order can read from ``item``, and the names its bands carry, in the item's own order.

    The rule of the panel (``bandSources`` in ``processingOrder.ts``) and of the core
    (:func:`~earthx.processing.source.expected_band_names`): a COG asset is one band named like the asset or
    ``<asset>_1`` … per band; a Zarr group is addressed per variable as ``<asset><separator><variable>``, named by
    the variable; an asset with chunk references (``netcdf-refs``) is one band named like the asset. An asset the item does not count the bands of is listed with its own name, and
    :func:`derive_assets` takes ``<asset>_<n>`` for it as well: only the file knows how many there are.
    """
    sources: list[tuple[str, list[str]]] = []
    assets = item.get("assets")
    for key, asset in (assets.items() if isinstance(assets, Mapping) else ()):
        if not isinstance(asset, Mapping):
            continue
        if config.format is DataFormat.NETCDF_REFS:
            # One time step of one array per asset, named like the asset (M5-11, `processingOrder.ts`).
            if REFS_KEY in asset:
                sources.append((key, [key]))
            continue
        if config.zarr is None:
            if not _may_carry_bands(asset):
                continue
            try:
                count = len(_entries(asset))
            except OrderRefused:
                count = 0  # an asset nobody asked for is not refused for how it describes itself
            sources.append((key, [key] if count <= 1 else [f"{key}_{i + 1}" for i in range(count)]))
            continue
        separator = config.zarr.variable_separator
        # The adapters mirror ``eo:bands`` into ``bands`` (M4-23); an item that did not pass one still names them.
        bands = asset.get("bands") if isinstance(asset.get("bands"), list) else asset.get("eo:bands")
        if separator is None or not isinstance(bands, list):
            continue
        for band in bands:
            name = band.get("name") if isinstance(band, Mapping) else None
            if isinstance(name, str) and name:
                sources.append((f"{key}{separator}{name}", [name]))
    return sources


def _uncounted(item: Mapping[str, Any], key: str) -> bool:
    """Whether the item says nothing of how many bands the COG asset ``key`` has: only the file knows."""
    asset = item["assets"][key]
    try:
        return not _entries(asset)
    except OrderRefused:
        return True


def derive_assets(
    request: RecipeRequest, item: Mapping[str, Any], config: DatasetConfig, operators: OperatorRegistry
) -> list[str]:
    """The assets a raster order reads, from ``output.bands`` and the steps (adr/0020 §4, §5), in the item's order.

    Only the bands the output needs are read: the planner works the chain from the end
    (:func:`~earthx.processing.plan.needed_source_bands`), and each name maps to the one asset that carries it. The
    names of the bands the steps add are checked here against every band of the data, the ones nobody reads included
    (adr/0020 §6): they are free, and each is used once, ignoring case. ``422`` with the name for a band that no asset
    carries, or that two assets carry (two Zarr groups can both have ``b04``: the order does not choose for the person).
    """
    assert isinstance(request.output, RasterOutput)
    sources = band_sources(item, config)
    owners: dict[str, str | None] = {}
    for key, names in sources:
        for name in names:
            owners[name] = key if owners.get(name, key) == key else None
    uncounted = {
        key: re.compile(rf"{re.escape(key)}_[0-9]+")
        for key, _ in sources
        if config.zarr is None and _uncounted(item, key)
    }
    taken = {name.casefold() for name in owners}
    added: set[str] = set()
    for index, step in enumerate(request.steps):
        name = step.params.get("name") if step.op == "band_math" and step.op_version >= 2 else None
        if not isinstance(name, str):
            continue
        if name.casefold() in taken:
            raise OrderRefused(422, f"step {index}: {name} is a band of the data", "applicable")
        if name.casefold() in added:
            raise OrderRefused(422, f"step {index}: {name} is used twice", "applicable")
        added.add(name.casefold())
    needed = needed_source_bands(plan_steps(request.steps, operators), request.output.bands)
    for name in needed - owners.keys():
        # ``dem_2`` of an asset the item does not count: the file decides whether it exists (the core checks it).
        owner = next((key for key, pattern in uncounted.items() if pattern.fullmatch(name)), None)
        if owner is not None:
            owners[name] = owner
    unknown = sorted(name for name in needed if name not in owners)
    if unknown:
        raise OrderRefused(
            422,
            f"the order names unknown band(s): {', '.join(unknown)}; the data has: {', '.join(sorted(owners))}",
            "applicable",
        )
    shared = sorted(name for name in needed if owners[name] is None)
    if shared:
        raise OrderRefused(422, f"the band(s) {', '.join(shared)} are carried by more than one asset", "applicable")
    wanted = {owners[name] for name in needed}
    return [key for key, _ in sources if key in wanted]


# --- bands, scaling source, version ------------------------------------------


def _number(value: Any, what: str, item: str) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise OrderRefused(502, malformed_item_detail(item) + f" ({what} is not a finite number)", "bands")
    return float(value)


def _entries(asset_entry: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    """The band descriptions of an item asset: ``raster:bands`` (raster v1), else ``bands`` (STAC 1.1)."""
    for key in ("raster:bands", "bands"):
        found = asset_entry.get(key)
        if found is None:
            continue
        # A description that is not a list of objects is not skipped past: dropping an
        # entry shifts the bands behind it, and that is a silent change of numbers (K7).
        if not isinstance(found, list) or not all(isinstance(entry, Mapping) for entry in found):
            raise OrderRefused(
                502, f"the item describes its bands in a form this platform does not read ({key})", "bands"
            )
        if found:
            return list(found)
    return []


def _band(entry: Mapping[str, Any], item: str, registry_unit: str | None) -> Band:
    """One band of the item. Its own ``unit`` goes first; the registry's stands in where it names none (M4-19b)."""
    nodata = entry.get("nodata")
    if not isinstance(nodata, str):  # a string is "nan", "inf" or "-inf", or the model refuses it
        nodata = _number(nodata, "nodata", item)
    try:
        return Band(
            data_type=entry.get("data_type"),
            nodata=nodata,
            scale=_number(entry.get("scale", entry.get("raster:scale")), "scale", item),
            offset=_number(entry.get("offset", entry.get("raster:offset")), "offset", item),
            unit=entry["unit"] if entry.get("unit") is not None else registry_unit,
        )
    except ValidationError:
        raise OrderRefused(502, malformed_item_detail(item) + " (a band is not described correctly)", "bands") from None


_NO_BAND = Band(data_type=None, nodata=None, scale=None, offset=None)


def _band_with_unit(unit: str) -> Band:
    """The band of a Zarr variable the item does not describe, as far as the registry does: nothing but the unit."""
    return Band(data_type=None, nodata=None, scale=None, offset=None, unit=unit)


def _bands_of(target: _Target) -> list[Band]:
    """The bands of one resolved asset, as the item describes them (adr/0014 §5.4, F7, M4-07b F3).

    A COG asset keeps its list as it is. A Zarr asset is addressed per variable
    (``SR_10m:b04,b08``): by name where the entries have names; one entry without
    names describes the whole asset and holds for every variable (that is how the EOPF
    adapter normalises); anything else is an empty description, and the store's own
    CF attributes decide the scaling. The item says nothing it does not say.

    The unit is the one place the registry adds to what the item says (``DatasetConfig.band_units``,
    adr/0014 §15n): the item's own goes first, the registry's stands in for a band that names none. A
    COG asset the item describes with no band at all has no band to carry it: see :func:`_asset_unit`.
    """
    item_id = str(target.item.get("id"))
    entry = target.item["assets"][target.item_asset]
    entries = _entries(entry)
    config = target.config
    if target.ref.reader == "cog":
        registry = config.band_unit(target.ref.asset)
        return [_band(raw, item_id, registry) for raw in entries]
    names = [raw["name"] for raw in entries if isinstance(raw.get("name"), str)]
    if len(set(names)) != len(names):
        raise OrderRefused(502, malformed_item_detail(item_id) + " (two bands share a name)", "bands")
    named = {raw["name"]: raw for raw in entries if isinstance(raw.get("name"), str)}
    bands = []
    for name in target.ref.variable.split(",") if target.ref.variable else [None]:
        if named:
            raw = named.get(name) if name is not None else None
        else:
            raw = entries[0] if len(entries) == 1 else None
        grouped = target.separator is not None and name is not None
        registry = config.band_unit(f"{target.item_asset}{target.separator}{name}" if grouped else target.ref.asset)
        if raw is not None:
            bands.append(_band(raw, item_id, registry))
        else:
            bands.append(_NO_BAND if registry is None else _band_with_unit(registry))
    return bands


def _asset_unit(target: _Target, bands: Sequence[Band]) -> str | None:
    """The registry's unit for a COG asset whose item describes no band, else ``None``.

    Such an asset has no :class:`Band` to put it on, and inventing one would claim a number of bands
    that only the file knows (the DEM item says nothing of its bands, ``check_bands`` waits for the
    file). The unit stands for every band of the asset (:func:`~earthx.processing.source.units_of`).
    """
    if bands or target.ref.reader != "cog":
        return None
    return target.config.band_unit(target.ref.asset)


def _scaling_of(target: _Target, bands: Sequence[Band]) -> str:
    if any(band.scaled for band in bands):
        return "item"
    return "store-cf" if target.ref.reader == "zarr" else "none"


def describe_bands(
    item: Mapping[str, Any], config: DatasetConfig, ref: ResolvedAsset
) -> tuple[list[Band], str, str | None]:
    """The bands the item describes for ``ref``, where their scaling comes from (``item``, ``store-cf``, ``none``),
    and the unit of an asset the item describes with no band (:func:`_asset_unit`).

    The one reading of ``raster:bands`` the job and the tile share (adr/0014 §5.4,
    F7): a tile that scaled differently from a job would break their agreement.
    Raises :class:`OrderRefused` (502) for a description it cannot read.
    """
    separator = config.zarr.variable_separator if config.zarr is not None else None
    target = _Target(item, ref, separator, Policy(allowed_hosts=frozenset(config.source.asset_hosts)), config)
    bands = _bands_of(target)
    return bands, _scaling_of(target, bands), _asset_unit(target, bands)


def _usable_etag(value: str | None) -> str | None:
    """A strong ETag that fits; a weak one says "equivalent", not "identical" (RFC 9110 §8.8.1)."""
    if not value or value.startswith("W/") or len(value) > _ETAG_MAX_CHARS:
        return None
    return value


def _full_object_crc64nvme(headers: Mapping[str, str]) -> str | None:
    """The CRC64NVME of the whole object, where the host gives one; a checksum of parts says nothing about the file."""
    value = headers.get("x-amz-checksum-crc64nvme")
    if headers.get("x-amz-checksum-type") != "FULL_OBJECT" or not value or not _CRC64NVME.fullmatch(value):
        return None
    return value


def _version(
    item: Mapping[str, Any], key: str, *, crc64nvme: str | None = None, etag: str | None = None
) -> InputVersion | None:
    """:func:`input_version`, where a value the model refuses (over 256 characters) is the source's mistake."""
    try:
        return input_version(item, key, crc64nvme=crc64nvme, etag=etag)
    except ValidationError:
        raise OrderRefused(
            502, malformed_item_detail(str(item.get("id"))) + " (a version is not usable)", "version"
        ) from None


async def _version_of(target: _Target, gateway: Gateway) -> InputVersion | None:
    """The version of one input (adr/0014 §4.6, F4; M4-07b F2, F6).

    A ``HEAD`` is asked only of a COG with no ``file:checksum``, with the checksum mode where the registry names
    the host's checksum (DS-04 plan §4.3); the value never goes into a log. A Zarr address is a
    group of many objects, and an ETag on it would not describe the data. A source
    that says the object is gone (404, 410) refuses the order — the job would fail
    later anyway. Any other failure leaves the version empty: no cache hit, a
    warning without the address, the order goes on.
    """
    key = target.item_asset
    own = _version(target.item, key)
    if (own is None or own.kind != "file:checksum") and target.ref.refs is not None:
        # The ETag the chunk references were made from, which every read sends as `If-Match` (adr/0029 §8a.3, §8a.5).
        etag = target.ref.refs.get("etag")
        return _version(target.item, key, etag=_usable_etag(etag if isinstance(etag, str) else None))
    if (own is not None and own.kind == "file:checksum") or target.ref.reader != "cog":
        return own
    checksum = target.config.source.asset_checksum is AssetChecksum.CRC64NVME
    try:
        response = await gateway.head(target.ref.href, headers=_CHECKSUM_MODE if checksum else None, within=target.policy)
    except UpstreamError as error:
        if error.status_code in _GONE:
            raise OrderRefused(
                502,
                f"an input of the order is no longer at its source ({target.ref.dataset_id}/{target.ref.item_id})",
                "version",
            ) from None
        _warn_no_version(target, error)
        return None
    except GatewayError as error:
        _warn_no_version(target, error)
        return None
    crc64nvme = _full_object_crc64nvme(response.headers) if checksum else None
    return _version(target.item, key, crc64nvme=crc64nvme, etag=_usable_etag(response.headers.get("etag")))


async def _own_version(target: _Target) -> InputVersion | None:
    """The version the item of an input names itself (``file:checksum``), asked of no source (M5-48 §2.9)."""
    return _version(target.item, target.item_asset)


def _warn_no_version(target: _Target, error: GatewayError) -> None:
    LOGGER.warning(
        "no version for an input; the result will not be cached",
        extra={
            "order_dataset": target.ref.dataset_id,
            "order_item_hmac": day_key.digest(target.ref.item_id),  # M6-16: no scene in a log line
            "order_asset": target.ref.asset,
            "order_error": type(error).__name__,
            "order_upstream_status": getattr(error, "status_code", None),
        },
    )


def _resolved_json(target: _Target, version: InputVersion | None) -> dict[str, Any]:
    bands = _bands_of(target)
    return {
        "asset": target.ref.to_json(),
        "version": None if version is None else version.model_dump(mode="json"),
        "bands": [band.model_dump(mode="json") for band in bands],
        "scaling": _scaling_of(target, bands),
        "unit": _asset_unit(target, bands),
        # The pixel size the estimate plans with (M5-48): the item's ``gsd``, else what else it says of its pixels.
        "gsd": asset_pixel_size(target.item, target.item_asset),
        **({"state": state} if (state := _state_of(target)) is not None else {}),
        **({"classes": classes} if (classes := _classes_of(target)) is not None else {}),
    }


def _classes_of(target: _Target) -> list[dict[str, Any]] | None:
    """The classes the registry names for the asset (M5-62, F9); ``None`` for an asset whose values are no classes."""
    rows = target.config.class_rows(target.ref.asset)
    return None if rows is None else [{"value": row.value, "name": row.name, "colour": row.colour} for row in rows]


def _state_of(target: _Target) -> str | None:
    """The ``earthx:state`` of the asset where its dataset names one (M5-58): the provenance says what was provisional."""
    assets = target.item.get("assets")
    asset = assets.get(target.item_asset) if isinstance(assets, Mapping) else None
    state = asset.get("earthx:state") if isinstance(asset, Mapping) else None
    return state if state in ("provisional", "final") else None


# --- recipe.json of the synchronous crop (adr/0014 §10.1) --------------------


def footprint_of(item: Mapping[str, Any]) -> dict[str, Any] | None:
    """The item's ``geometry`` for the recipe of a crop, or ``None`` where it is no polygon (M4-11a).

    The crop's extent takes a footprint it cannot read as none (``compute_crop_region``);
    a geometry of another type is no footprint either, so the recipe says ``null``.
    """
    geometry = item.get("geometry")
    if isinstance(geometry, Mapping) and geometry.get("type") in ("Polygon", "MultiPolygon"):
        return {"type": geometry["type"], "coordinates": geometry.get("coordinates")}
    return None


def line_times_of(config: DatasetConfig, items: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """``{"line_times": ...}`` for the recipe where the registry names them (DS-04d F2), else nothing.

    Per item the times of its first and last line, ``None`` for an item that gives no readable pair: such a scene
    is read alone, never joined to another (``access.radar.join_slices``).
    """
    if config.line_times is None:
        return {}
    times: dict[str, Any] = {}
    for item in items:
        pair = item_line_times(item, config.line_times.first, config.line_times.last)
        times[item["id"]] = None if pair is None else {"first": pair[0].isoformat(), "last": pair[1].isoformat()}
    return {"line_times": times}


def crop_recipe_json(
    config: DatasetConfig,
    *,
    groups: Sequence[Sequence[Mapping[str, Any]]],
    assets: Sequence[str],
    aoi: Mapping[str, Any],
    accepted_at: datetime,
    years: AcquisitionYears | None,
    layout: Mapping[str, Any] | None = None,
) -> bytes:
    """``recipe.json`` for the ZIP of a crop, as bytes (M4-14 puts it in).

    ``layout`` (NM4-75) is the form of the files, ``{"form": ..., "resolution_m": ...}``, so that the recipe
    names the files the ZIP holds.

    The same schema as a job's recipe, ``steps: []``, the output described as the
    crop it is (§10.1). ``groups`` are the items the crop actually reads, already
    filtered by the AOI; each is resolved and its address checked like an order's.
    Versions are those that need no request — the checksum, ``updated`` — so a DEM
    tile carries ``null``: a ``HEAD`` per tile for a side file is not worth it, and
    Q11 concerns the cache, which a crop has none of. No ``recipe_id`` (a crop is
    not stored, D3), no hash; ``provenance`` says how it came about.

    Bytes, so that `access.download` can write the file without importing
    `processing`; it is the person's own file, so the AOI is in it, like in
    ``aoi.geojson``.
    """
    policy = Policy(allowed_hosts=frozenset(config.source.asset_hosts))
    separator = config.zarr.variable_separator if config.zarr is not None else None
    targets = [
        _Target(item, _resolve_checked(item, config, asset, policy), separator, policy, config)
        for group in groups
        for item in group
        for asset in assets
    ]
    data = {
        "recipe_version": RECIPE_VERSION,
        "inputs": [
            {
                "name": "input",
                "dataset": config.dataset_id,
                "groups": [[item["id"] for item in group] for group in groups],
                "assets": list(assets),
                "resolved": [_resolved_json(target, _version(target.item, target.item_asset)) for target in targets],
                "footprints": {item["id"]: footprint_of(item) for group in groups for item in group},
                **line_times_of(config, [item for group in groups for item in group]),
            }
        ],
        # The geometry alone: a place-search AOI carries `properties` for the notice and
        # `aoi.geojson`, and the recipe model forbids them (M4-07b review).
        "aoi": {key: aoi[key] for key in ("type", "coordinates") if key in aoi},
        "steps": [],
        "output": {
            "kind": "crop",
            "format": "cog",
            "resolution_factor": 1,
            "extent": "bbox(aoi ∩ footprints)",
            "mask": "file",
            **({"layout": dict(layout)} if layout is not None else {}),
        },
    }
    try:
        recipe = recipe_from_data(data, OperatorRegistry())
    except RecipeInvalid as error:
        raise OrderRefused(
            502, f"the items of {config.dataset_id!r} do not make a valid recipe: {error}", "recipe"
        ) from None
    _check_hosts_of(recipe, config)
    attribution = attribution_text(config, years=years)
    provenance = Provenance(
        execution="cloud",
        kind="sync-download",
        runner_version=None,
        self_attested=False,
        engine=engine_versions(),
        scaling=[],
        started=accepted_at,
        finished=None,
        attribution=[attribution] if attribution else [],
        notices=list(recipe_notices(config)),
    )
    document = {
        **recipe.model_dump(mode="json", exclude={"recipe_id"}),
        "provenance": provenance.model_dump(mode="json"),
    }
    return document_bytes(document)


def recipe_json_with_methods(
    recipe_json: bytes,
    config: Attributable | None,
    operators: OperatorRegistry | None = None,
    acquired_on: date | None = None,
) -> bytes:
    """``recipe_json`` with the methods text in ``provenance.methods`` (M4-19a, NM4-08): the one function every download calls.

    The crop's ZIP, the job's link and ZIP and the export's own copy all write the text into the
    ``recipe.json`` they carry, from that document, so the link ``methods`` says what the file says. A
    dataset the registry no longer knows is named by its identifier only. ``operators`` is the registry
    the recipe was validated with, the platform's own where none is given.
    """
    dataset = DatasetFacts.of(config) if config is not None else None
    registry = {} if operators is None else {"operators": operators}
    return recipe_with_methods(recipe_json, dataset=dataset, acquired_on=acquired_on, **registry)


def job_recipe_json(
    body: Mapping[str, Any],
    *,
    config: Attributable | None,
    result: Mapping[str, Any],
    started: datetime | None,
    finished: datetime | None,
    years: AcquisitionYears | None,
    keyed: str | None = None,
) -> bytes:
    """``recipe.json`` of a job, from the job's **own** recipe and what the run reported (adr/0014 §10.1).

    ``body`` is the recipe stored for this job, with its own ``recipe_id``: two equal orders share
    a run but never a recipe, so this file never shows another order's identifier (M4-08a F4). No
    hash. ``provenance`` is the cloud run: the versions and the scaling the core reported
    (``result``), the times of the run that computed it — for a cache hit those of the first
    order — and the attribution of the dataset, if the registry still knows it, with the ``years``
    the job's scenes were acquired in (NM4-01). The document
    itself is :func:`~earthx.processing.recipe.job_recipe_document`, which the export job also
    writes into its ZIP.
    """
    attribution = attribution_text(config, years=years) if config else None
    return job_recipe_document(
        body,
        attribution=[attribution] if attribution else [],
        result=result,
        started=started,
        finished=finished,
        notices=recipe_notices(config) if config else (),
        keyed=keyed,
    )


def recipe_notices(config: Attributable) -> tuple[RecipeNotice, ...]:
    """The notices of the dataset as the provenance of ``recipe.json`` holds them (DS-04 plan §4.4)."""
    return tuple(
        RecipeNotice(code=notice.code, label=notice.label, tooltip=notice.tooltip) for notice in config.notices
    )
