"""Item search and item fetch for STAC APIs, one dialect per source (adr/0005, adr/0011 F6 and §8.2, M5-08).

The source holds the items; we hold the collection. This module is the translation
between the two: it builds the upstream request, reads the upstream answer, and hands
back STAC items plus a page marker of our own. Everything it sends goes through
``gateway`` (KLAERUNGEN B8) — there is no HTTP client here and no ``pystac_client``
(adr/0005 rule IV).

What every source with a search API shares is ``earthx.adapters.federated_search``:
our own page marker (rule III), the input checks of ``SearchParams`` (rule V), the
cache. What every *STAC* API shares is here: the search body, the item path, the
reading of an item collection. What differs from one STAC API to the next is a
:class:`StacDialect` — measured per source, like ``FilterSupport`` (adr/0011 F1), and
therefore code, not registry data. adr/0011 §3.2 B2 found three such places:

* **the page marker** — the field of the ``next`` link's body that carries it
  (``next`` at Earth Search, ``cursor`` at the FSDI of swisstopo, M5-08 plan §2);
* **the conditions** of a dataset's search filters — how they go on the wire, if the
  source takes them at all (Earth Search: the STAC query extension, DS-02; CDSE: CQL2 JSON, M5-47);
* **the normalisation** an item needs before it looks like ours.

Rule I stays in front of all of it: the caller hands in our own registry entry, looked
up *first* by ``adapters.dataset_config``. A STAC API answers an unknown collection
with ``200`` and an empty result (adr/0005 §3.5, measured at the FSDI too), which would
turn "there is no such dataset" into "there is nothing in it".

Input checks that are not source-specific (bbox, limit, the time window) already
ran inside ``SearchParams.__post_init__`` before anything reaches this module. A
bbox outside ±90 is *silently accepted* by Earth Search (§3.5), which is the worst of
the three possible answers — checking it ourselves is why ``SearchParams`` exists at all.
"""

from __future__ import annotations

import logging
import time
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from types import MappingProxyType
from typing import Any

from earthx.adapters.cache import CacheValue, SearchCache
from earthx.adapters.cop_dem_bucket import MAX_NOT_LOADABLE_FRACTION, MaterializeOutcome
from earthx.adapters.errors import (
    InvalidQuery,
    ItemOffAssetKeys,
    NotMaterialized,
    UnsupportedFilter,
    UnsupportedSource,
    UpstreamShapeError,
)
from earthx.adapters.federated_search import (
    ITEM_ID,
    SORTBY,
    TTL_ITEM_S,
    FilterSupport,
    ItemPage,
    SearchParams,
    cache_get,
    cache_set,
    decode_page_token,
    endpoint_of,
    item_cache_key,
    matched_count,
    page_from_stored,
    require_feature_list,
    search_cache_key,
    search_fingerprint,
    stac_interval,
    ttl_for_window,
    with_core_bands,
)
from earthx.catalog.registry import (
    AdapterKind,
    AssetKeyRule,
    DatasetConfig,
    HrefRewrite,
    ItemHolding,
    ItemStates,
    rewrite_href,
)
from earthx.catalog.search_filters import FilterConditions, RangeCondition
from earthx.gateway import Gateway, GatewayResponse, UpstreamError, host_of

Item = dict[str, Any]

LOGGER = logging.getLogger("earthx.adapters.stac_api")

# The longest pause after a source's 429 a dialect may name: longer, and a user would take the source for gone.
MAX_RATE_LIMIT_PAUSE_S = 300.0

# The fields our own search body may carry; a dialect's marker or conditions must not take one of them over.
BODY_FIELDS = frozenset({"collections", "limit", "sortby", "bbox", "intersects", "ids", "datetime"})


@dataclass(frozen=True, slots=True)
class StacDialect:
    """What one STAC API does its own way (adr/0011 §8.2). No field has a default (B10).

    ``write_conditions`` turns the conditions of a dataset's search filters into the
    fields of the search body that carry them, or is ``None`` where the source applies
    none; ``filters.query`` says the same for the dispatch, which refuses such a search
    before it reaches this module.

    ``rate_limit_pause_s``: a source that answers a burst with ``429`` and names no wait (M5-47 S5) is asked once per
    request, never again at once, and not at all for this many seconds after a ``429``; ``None`` keeps the gateway's
    retries.
    """

    kind: AdapterKind
    marker_field: str
    filters: FilterSupport
    write_conditions: Callable[[FilterConditions], dict[str, Any]] | None
    normalize_item: Callable[[Item], Item]
    rate_limit_pause_s: float | None = None

    def __post_init__(self) -> None:
        if self.rate_limit_pause_s is not None and not 0 < self.rate_limit_pause_s <= MAX_RATE_LIMIT_PAUSE_S:
            raise ValueError(f"{self.kind}: the pause after a 429 is more than 0 and at most {MAX_RATE_LIMIT_PAUSE_S} s")
        if (self.write_conditions is None) == self.filters.query:
            raise ValueError(f"{self.kind}: conditions are written exactly when the source applies a query")
        if self.marker_field in BODY_FIELDS:
            raise ValueError(f"{self.kind}: the page marker cannot take over the body field {self.marker_field!r}")


def query_extension(conditions: FilterConditions) -> dict[str, dict[str, Any]]:
    """The conditions in the STAC query extension (DS-02 plan §6.5).

    Only ``gte``, ``lte`` and ``in``: measured to narrow at Earth Search on 28.10.2026, where an operator the
    source does not know is passed over without a word (plan §6.2).
    """
    query: dict[str, dict[str, Any]] = {}
    for name, condition in conditions.items():
        if isinstance(condition, RangeCondition):
            bounds = {"gte": condition.minimum, "lte": condition.maximum}
            query[name] = {operator: bound for operator, bound in bounds.items() if bound is not None}
        else:
            query[name] = {"in": list(condition.values)}
    return query


#: Properties of CDSE whose value is a list; a condition on them holds where one listed value is among the chosen.
CDSE_ARRAY_PROPERTIES = frozenset({"sar:polarizations"})


def cql2_json(conditions: FilterConditions, *, arrays: frozenset[str] = frozenset()) -> dict[str, Any]:
    """The conditions as a CQL2 JSON filter (M5-47, Otto 21.12.2026: the query extension answered 400 at CDSE).

    Basic CQL2 for a single value (``=``, ``or`` of several, ``>=`` and ``<=`` for a range, ``and`` between the
    properties); a property in ``arrays`` holds a list, so its values go in ``a_overlaps`` of the class Array
    Functions. Which classes CDSE answers beyond ``filter`` the measuring block checks per search filter (plan §4.2).
    """
    parts: list[dict[str, Any]] = []
    for name, condition in conditions.items():
        found = {"property": name}
        if isinstance(condition, RangeCondition):
            parts.extend(
                {"op": operator, "args": [found, bound]}
                for operator, bound in ((">=", condition.minimum), ("<=", condition.maximum))
                if bound is not None
            )
        elif name in arrays:
            parts.append({"op": "a_overlaps", "args": [found, list(condition.values)]})
        else:
            equal = [{"op": "=", "args": [found, value]} for value in condition.values]
            parts.append(equal[0] if len(equal) == 1 else {"op": "or", "args": equal})
    if not parts:
        return {}
    return {"filter-lang": "cql2-json", "filter": parts[0] if len(parts) == 1 else {"op": "and", "args": parts}}


def with_core_bands_on_assets(item: Item) -> Item:
    """The item with the core field ``bands`` mirrored from ``eo:bands`` on every asset (M4-23).

    Earth Search speaks STAC 1.0 already, so this is the only change: ``eo:bands``
    stays, ``stac_version`` stays, nothing is asked of the source.
    """
    assets = item.get("assets")
    if not isinstance(assets, dict):
        return item
    return {**item, "assets": {key: with_core_bands(asset) for key, asset in assets.items()}}


EARTH_SEARCH = StacDialect(
    kind=AdapterKind.EARTH_SEARCH_V1,
    # The `next` link is a POST link whose body carries the keyset marker as `next` (adr/0005 §3.3).
    marker_field="next",
    # CQL2 is not answered by this source (measured, M3-13 plan §2.3); `query` is (DS-02 plan §6.2).
    filters=FilterSupport(intersects=True, ids=True, cql2=False, query=True),
    write_conditions=lambda conditions: {"query": query_extension(conditions)},
    normalize_item=with_core_bands_on_assets,
)


def as_given(item: Item) -> Item:
    """The item unchanged: a source whose items need no translation of their own."""
    return item


FSDI = StacDialect(
    kind=AdapterKind.FSDI_STAC_V1,
    # The `next` link is a POST link with `merge: true` whose body carries only `cursor` (M5-08 plan §2).
    marker_field="cursor",
    # `ids` and `intersects` narrow; CQL2 and every `query` on an item property answer 400 (measured, M5-08 plan §2).
    filters=FilterSupport(intersects=True, ids=True, cql2=False, query=False),
    write_conditions=None,
    normalize_item=as_given,
)


# The extensions of STAC 1.1 that CDSE names, as their releases for STAC 1.0 (adr/0011 §5.3: items are 1.0.0).
_EXTENSIONS_FOR_1_0 = {
    "https://stac-extensions.github.io/eo/v2.0.0/schema.json": "https://stac-extensions.github.io/eo/v1.1.0/schema.json",
    "https://stac-extensions.github.io/projection/v2.0.0/schema.json": (
        "https://stac-extensions.github.io/projection/v1.1.0/schema.json"
    ),
    "https://stac-extensions.github.io/raster/v2.0.0/schema.json": (
        "https://stac-extensions.github.io/raster/v1.1.0/schema.json"
    ),
}
_BAND_FIELDS = ("nodata", "data_type")


def _projection_for_1_0(fields: dict[str, Any]) -> dict[str, Any]:
    """``proj:code`` as 1.0 has it: ``proj:epsg``, ``null`` for a file located by GCPs only (M5-47 S2)."""
    if "proj:code" not in fields:
        return fields
    code = fields["proj:code"]
    number = code.removeprefix("EPSG:") if isinstance(code, str) and code.startswith("EPSG:") else None
    if code is not None and not (number and number.isdigit()):
        return fields
    out = {name: value for name, value in fields.items() if name != "proj:code"}
    out["proj:epsg"] = int(number) if number else None
    return out


def _asset_for_1_0(asset: dict[str, Any]) -> dict[str, Any]:
    """An asset of CDSE as ours: no ``alternate`` links (OData behind OIDC, never used), the band fields of 1.1 on the
    asset (``nodata``, ``data_type``) as the one entry of ``raster:bands``."""
    out = _projection_for_1_0({name: value for name, value in asset.items() if name != "alternate"})
    band = {name: out.pop(name) for name in _BAND_FIELDS if name in out}
    if band and "raster:bands" not in out:
        out["raster:bands"] = [band]
    return out


def cdse_item(item: Item) -> Item:
    """An item of CDSE as ours (M5-47 S2): STAC 1.0.0 as the item contract asks (adr/0011 §5.3; CDSE serves 1.1.0),
    only the assets in its S3 store, the one a user's key reads; and without ``properties._private``, which is the
    provider's own and never ours to pass on."""
    assets = item.get("assets")
    properties = item.get("properties")
    extensions = item.get("stac_extensions")
    kept = dict(item)
    kept["stac_version"] = "1.0.0"
    if isinstance(extensions, list):
        kept["stac_extensions"] = [_EXTENSIONS_FOR_1_0.get(name, name) for name in extensions]
    if isinstance(assets, dict):
        kept["assets"] = {
            key: _asset_for_1_0(asset)
            for key, asset in assets.items()
            if isinstance(asset, dict) and isinstance(asset.get("href"), str) and asset["href"].startswith("s3://")
        }
    if isinstance(properties, dict):
        kept["properties"] = _projection_for_1_0({name: value for name, value in properties.items() if name != "_private"})
    return kept


CDSE = StacDialect(
    kind=AdapterKind.CDSE_STAC_V1,
    # The `next` link is a POST link whose body carries the marker as `token` (M5-47 S3).
    marker_field="token",
    # Filter (CQL2), query, sort and fields, no aggregation (M5-47 S3). The query extension answered 400 to a condition
    # on `sat:orbit_state` (measuring block, run 3, 21.12.2026); the conditions go as CQL2 JSON (Otto, 21.12.2026).
    filters=FilterSupport(intersects=True, ids=True, cql2=True, query=True),
    write_conditions=lambda conditions: cql2_json(conditions, arrays=CDSE_ARRAY_PROPERTIES),
    normalize_item=cdse_item,
    # The 7th request within a few seconds answered 429 without Retry-After (M5-47 S5).
    rate_limit_pause_s=30.0,
)


def dialect_table(*dialects: StacDialect) -> Mapping[AdapterKind, StacDialect]:
    """A read-only table keyed by each dialect's own ``kind``; a kind twice is an error."""
    table = {dialect.kind: dialect for dialect in dialects}
    if len(table) != len(dialects):
        raise ValueError("an adapter kind has two dialects")
    return MappingProxyType(table)


# Looked up by the entry's own adapter kind rather than bound into the spec table: the functions keep the
# signatures of `SearchItems` and `FetchItem`, and `spec.check_adapter_specs` refuses a spec that serves a kind
# with these functions but has no dialect here (M5-08 plan §11).
DIALECTS: Mapping[AdapterKind, StacDialect] = dialect_table(EARTH_SEARCH, FSDI, CDSE)

# Per dialect, the moment of this process until which its source is not asked after a 429 (`rate_limit_pause_s`).
_PAUSED_UNTIL: dict[AdapterKind, float] = {}


async def _ask(dialect: StacDialect, send: Callable[[bool], Awaitable[GatewayResponse]]) -> GatewayResponse:
    """One request of a search or an item fetch: ``send(retry)`` as the dialect allows (M5-47 S5).

    Without a pause the gateway retries as the caller says. With one: a single attempt; a ``429`` pauses the source for
    ``rate_limit_pause_s`` in this process, and every request meanwhile ends as that ``429`` without being sent.
    """
    if dialect.rate_limit_pause_s is None:
        return await send(True)
    if time.monotonic() < _PAUSED_UNTIL.get(dialect.kind, 0.0):
        raise UpstreamError(429, "paused after the source's rate limit")
    try:
        return await send(False)
    except UpstreamError as error:
        if error.status_code == 429:
            _PAUSED_UNTIL[dialect.kind] = time.monotonic() + dialect.rate_limit_pause_s
        raise


def dialect_of(config: DatasetConfig) -> StacDialect:
    """The dialect of the source serving ``config``, or :class:`UnsupportedSource` for one that is no STAC API.

    The dispatch never hands over such an entry (``adapters.spec``); this guards a direct call, which would
    otherwise ask a source about a collection it does not hold.
    """
    dialect = DIALECTS.get(config.source.adapter)
    if dialect is None:
        raise UnsupportedSource(f"{config.dataset_id} is served by {config.source.adapter}, which is no STAC API")
    return dialect


def with_fixed_asset_keys(item: Item, rules: tuple[AssetKeyRule, ...]) -> Item:
    """The item with every asset under the key of the one rule its media type and gsd fit (M5-08 plan §4.3).

    No rules: the item unchanged, keys as the source gives them. Otherwise an asset that fits no rule, two assets on
    one rule or a rule no asset fits is :class:`ItemOffAssetKeys`: an asset never stays under the source's own key,
    where nothing the entry names would find it. The message names no key of the source, which is a file name.
    """
    if not rules:
        return item
    assets = item.get("assets")
    if not isinstance(assets, dict):
        raise ItemOffAssetKeys("item carries no assets to key")
    keyed: dict[str, Any] = {}
    for asset in assets.values():
        rule = next((rule for rule in rules if isinstance(asset, dict) and _fits(asset, rule)), None)
        if rule is None:
            raise ItemOffAssetKeys("an asset of the item fits no rule of source.asset_keys")
        if rule.key in keyed:
            raise ItemOffAssetKeys(f"two assets of the item fit the asset key {rule.key}")
        keyed[rule.key] = asset
    missing = [rule.key for rule in rules if rule.key not in keyed]
    if missing:
        raise ItemOffAssetKeys(f"the item has no asset for {', '.join(missing)}")
    return {**item, "assets": {rule.key: keyed[rule.key] for rule in rules}}


def _fits(asset: dict[str, Any], rule: AssetKeyRule) -> bool:
    gsd = asset.get("gsd")
    return asset.get("type") == rule.media_type and not isinstance(gsd, bool) and gsd == rule.gsd


def normalize_for(dialect: StacDialect, config: DatasetConfig, item: Item) -> Item:
    """An item of the source as ours: the dialect's translation first, then what the entry fixes (M5-08 plan §4.1):
    the asset keys, and the asset addresses under its rewrites (DS-04 plan §4.2)."""
    fixed = with_fixed_asset_keys(dialect.normalize_item(item), config.source.asset_keys)
    return _rewritten(fixed, config.source.asset_href_rewrites)


async def search_items(
    config: DatasetConfig,
    params: SearchParams | None = None,
    *,
    gateway: Gateway,
    cache: SearchCache | None = None,
) -> ItemPage:
    """Search items of one federated collection.

    ``cache=None`` is a valid call: without a cache this is slower, never wrong (E5).
    """
    params = params or SearchParams()
    dialect = dialect_of(config)
    if params.conditions is not None and dialect.write_conditions is None:
        # Refused before the cache is read, like the dispatch does (`adapters._check_filters`).
        raise UnsupportedFilter(f"{config.dataset_id} does not support search filters")
    dataset_id = config.dataset_id
    fingerprint = search_fingerprint(dataset_id, params)
    marker = None if params.page_token is None else decode_page_token(params.page_token, dataset_id, fingerprint)

    key = search_cache_key(fingerprint, marker, params.limit)
    cached = await cache_get(cache, key)
    if cached is not None and isinstance(cached.get("features"), list):
        return page_from_stored(dataset_id, fingerprint, _rewritten_page(cached, config), from_cache=True)

    body = _search_body(dialect, config, params, marker)
    # A search is a read; repeating it after a 503 is safe. The gateway leaves that judgement to the caller, because
    # only the caller knows what the POST means; the dialect may forbid it (`_ask`).
    response = await _ask(
        dialect, lambda retry: gateway.post_json(f"{endpoint_of(config)}/search", json=body, retry=retry)
    )
    stored = _storable(dialect, config, response.json())
    await cache_set(cache, key, stored, ttl_s=ttl_for_window(params.end), dataset_id=dataset_id)
    return page_from_stored(dataset_id, fingerprint, stored, from_cache=False)


async def get_item(
    config: DatasetConfig,
    item_id: str,
    *,
    gateway: Gateway,
    cache: SearchCache | None = None,
) -> Item:
    """One item by id, without a search in front of it (adr/0001 Z1).

    A missing item stays the source's ``404``: the gateway carries the status code
    through unchanged, which is exactly what ``pystac_client`` would have lost.
    """
    dialect = dialect_of(config)
    dataset_id = config.dataset_id
    if not ITEM_ID.match(item_id):
        raise InvalidQuery("item id contains characters we do not put into a URL path")

    key = item_cache_key(dataset_id, item_id)
    cached = await cache_get(cache, key)
    if isinstance(cached, dict) and isinstance(cached.get("item"), dict):
        return _rewritten(cached["item"], config.source.asset_href_rewrites)

    url = f"{endpoint_of(config)}/collections/{config.source.source_collection_id}/items/{item_id}"
    item = (await _ask(dialect, lambda retry: gateway.get(url) if retry else gateway.get(url, retry=False))).json()
    if not isinstance(item, dict):
        # Same reason as for a search answer: what is not an item must not become one
        # by being passed on, and must not be cached as one either.
        raise UpstreamShapeError("item answer is not a JSON object")
    item = normalize_for(dialect, config, item)
    await cache_set(cache, key, {"item": item}, ttl_s=TTL_ITEM_S, dataset_id=dataset_id)
    return item


def _rewritten_page(stored: CacheValue, config: DatasetConfig) -> CacheValue:
    """A search page out of the cache with the addresses under the entry's rewrites, as an item out of it (`get_item`).

    The rewrite runs before an answer is stored, and again on what comes out of the cache: an entry kept without it (by
    the first form of DS-04b, which rewrote only on the way out, or from before a rewrite was added) would hand a reader
    the source's own ``s3://`` address, which `gateway` refuses (Otto's browser check, 10.11.2026: "the item points at a
    host this dataset does not declare"). A second rewrite changes nothing: an old prefix is never `https`, a new one
    always is (registry check).
    """
    rewrites = config.source.asset_href_rewrites
    if not rewrites:
        return stored
    return {**stored, "features": [_rewritten(f, rewrites) if isinstance(f, dict) else f for f in stored["features"]]}


def _rewritten(item: Item, rewrites: tuple[HrefRewrite, ...]) -> Item:
    """The item with each asset's ``href`` rewritten; every other field stays as the source wrote it (Auslegung A4)."""
    assets = item.get("assets")
    if not rewrites or not isinstance(assets, dict):
        return item
    return {
        **item,
        "assets": {
            key: (
                {**asset, "href": rewrite_href(asset["href"], rewrites)}
                if isinstance(asset, dict) and isinstance(asset.get("href"), str)
                else asset
            )
            for key, asset in assets.items()
        },
    }


def _search_body(
    dialect: StacDialect, config: DatasetConfig, params: SearchParams, marker: str | None
) -> dict[str, Any]:
    """Our own search body, the same for every dialect but the conditions and the marker's field.

    A source may refuse any field it does not know (the FSDI answers ``400``, M5-08 plan §2), so nothing goes
    in that the caller did not ask for.
    """
    body: dict[str, Any] = {
        "collections": [config.source.source_collection_id],
        "limit": params.limit,
        "sortby": list(SORTBY),
    }
    if params.bbox is not None:
        body["bbox"] = [float(value) for value in params.bbox]
    if params.intersects is not None:
        body["intersects"] = params.intersects
    if params.ids is not None:
        # Measured (M3-08 plan §2.1): `ids` is AND-combined with a spatial or time
        # filter by Earth Search, not a shortcut around them — a caller who narrows
        # both gets the intersection, not just the ids.
        body["ids"] = list(params.ids)
    window = stac_interval(params.start, params.end)
    if window is not None:
        body["datetime"] = window
    if params.conditions is not None and dialect.write_conditions is not None:
        written = dialect.write_conditions(params.conditions)
        if not written.keys().isdisjoint(body.keys() | BODY_FIELDS | {dialect.marker_field}):
            raise ValueError(f"{dialect.kind}: the conditions would take over a field of the search body")
        body.update(written)
    if marker is not None:
        # Keyset paging: the marker is what the source handed out for the page after
        # this one, so the same search body plus this field is the next page (§3.3).
        # Our body is complete either way, whether the source's own link says to merge
        # its body into the last request (`merge: true`) or to send it alone.
        body[dialect.marker_field] = marker
    return body


def _storable(dialect: StacDialect, config: DatasetConfig, payload: Any) -> CacheValue:
    """What we keep of an upstream answer: the items, the count, the marker.

    Reduced here rather than at the cache, so that a cache hit and a live answer go
    through exactly the same translation afterwards.
    """
    features: list[Any] = []
    skipped = 0
    for feature in require_feature_list(payload):
        if not isinstance(feature, dict):
            features.append(feature)
            continue
        try:
            features.append(normalize_for(dialect, config, feature))
        except ItemOffAssetKeys:
            # Skipped and counted, not the whole page refused (Otto, 08.11.2026). The log names the dataset and the
            # number, never an item: an id of the source is a file name.
            skipped += 1
    stored: CacheValue = {"features": features, "matched": matched_count(payload), "marker": _next_marker(dialect, payload)}
    if skipped:
        # Only where something was skipped: a page without one is stored exactly as before (M5-08a, bit-identical).
        stored["skipped"] = skipped
        LOGGER.warning("search skipped items that fit no asset key", extra={"dataset_id": config.dataset_id, "skipped": skipped})
    return stored


def _next_marker(dialect: StacDialect, payload: dict[str, Any]) -> str | None:
    """The upstream page marker out of the ``next`` link, which is a POST link with a body."""
    for link in payload.get("links") or []:
        if not isinstance(link, dict) or link.get("rel") != "next":
            continue
        body = link.get("body")
        if isinstance(body, dict) and isinstance(body.get(dialect.marker_field), str):
            return body[dialect.marker_field]
        # There are more items and we cannot reach them. Returning None here would
        # hand the caller a page that looks like the last one — the same silent
        # truncation adr/0005 rule I refuses for an unknown collection.
        raise UpstreamShapeError("the next link carries no marker we can follow")
    return None


# One page of a materialization: the FSDI's own maximum (`limit` 101 answers 100 items, M5-08 plan §2).
MATERIALIZE_PAGE_LIMIT = 100
# One progress line per this many pages: a full run of the FSDI is about a thousand (M5-08 plan §2).
PROGRESS_EVERY_PAGES = 10
# By id alone: no time window and no area, so every item of the collection comes, each once (M5-08 plan §4.2).
MATERIALIZE_SORTBY: tuple[dict[str, str], ...] = ({"field": "id", "direction": "asc"},)
# What a materialized item of an entry with states per tile carries besides the source's properties (M5-08 plan §4.4).
TILE_PROPERTY = "earthx:tile"
STATE_PROPERTY = "earthx:state"
# The source version of a run is the collection's ETag and its `updated` (M5-08 plan §7 R1).
_VERSION_UPDATED = ";updated="


@dataclass(slots=True)
class _Tile:
    """The states of one tile read so far: every ``datetime``, and the items of the youngest."""

    instants: list[datetime] = field(default_factory=list)
    latest: list[Item] = field(default_factory=list)

    def add(self, instant: datetime, item: Item) -> None:
        if not self.instants or instant > max(self.instants):
            self.latest = [item]
        elif instant == max(self.instants):
            self.latest.append(item)
        self.instants.append(instant)


async def materialize_items(
    config: DatasetConfig,
    *,
    gateway: Gateway,
    known_version: str | None,
    expected_items: int | None = None,
    limit: int | None = None,
) -> MaterializeOutcome:
    """Every item of the collection, read page by page and checked against the entry, or "unchanged" (M5-08 §4.2).

    With ``limit`` (the onboarding check, V5): one search page of ``limit`` items, checked like any other; never
    "unchanged".

    The collection is asked first, without ``If-None-Match``: the same ETag and ``updated`` as last time is
    "unchanged" without a search. A conditional request would leave the decision to the ETag alone, and whether the
    FSDI changes its ETag when only items are added is not measured; ``updated`` follows the items (M5-08 plan §13,
    Otto's answer to question 1). Otherwise ``POST /search`` over the whole collection, sorted by id, to the last page.
    An item the entry cannot take (collection, geometry, ``datetime``, an asset off ``asset_hosts``, the asset keys,
    an id without a tile) counts as ``unknown``; above 1 % of what was read the run aborts without an item. Where the
    entry names ``item_states``, one state per tile is loaded and the others count as ``withheld``. ``in_bucket`` is
    ``listed`` and ``missing`` is 0: the source lists nothing apart from its items. No asset is opened.

    Every :data:`PROGRESS_EVERY_PAGES` pages one log line says how far the run is; ``expected_items`` (the count of the
    last run) lets it name the pages to expect, the source gives no total (M5-08 plan §2).
    """
    if config.source.item_holding is not ItemHolding.MATERIALIZED:
        raise NotMaterialized(
            f"{config.dataset_id} is not materialized; adapters.materialize_items does not build its items"
        )
    dialect = dialect_of(config)
    url = f"{endpoint_of(config)}/collections/{config.source.source_collection_id}"
    response = await gateway.get(url)
    if response.status_code != 200:
        # A 304 to a request that asked nothing conditional, or another answer without the collection in it.
        raise UpstreamShapeError(f"the collection answered {response.status_code}, not 200")
    version = _collection_version(config, response.headers.get("etag", ""), response.json())
    if version == known_version and limit is None:
        return _unchanged(version)

    states = config.source.item_states
    tiles: dict[str, _Tile] = {}
    items: list[Item] = []
    seen: set[str] = set()
    listed = unknown = 0
    async for feature in _every_item(dialect, config, gateway, expected_items, limit=limit):
        listed += 1
        item_id = feature.get("id") if isinstance(feature, dict) else None
        if isinstance(item_id, str):
            if item_id in seen:
                raise UpstreamShapeError("the source returned an item twice; its paging cannot be trusted")
            seen.add(item_id)
        try:
            item, instant, tile = _checked_item(dialect, config, feature)
        except UpstreamShapeError:
            unknown += 1
            continue
        if states is None or tile is None:
            items.append(item)
        else:
            tiles.setdefault(tile, _Tile()).add(instant, _with_state(item, tile, states))

    withheld = 0
    for tile_states in tiles.values():
        twice = {instant for instant in tile_states.instants if tile_states.instants.count(instant) > 1}
        # Which of two states with the same `datetime` is the younger one cannot be told: neither is loaded.
        tied = sum(1 for instant in tile_states.instants if instant in twice)
        unknown += tied
        loaded = tile_states.latest if len(tile_states.latest) == 1 else []
        items.extend(loaded)
        withheld += len(tile_states.instants) - tied - len(loaded)

    if not listed:
        raise UpstreamShapeError(f"the source lists no item of {config.source.source_collection_id}")
    if unknown / listed > MAX_NOT_LOADABLE_FRACTION:
        raise UpstreamShapeError(
            f"{unknown} of {listed} items do not fit the registry entry — over the 1% abort threshold (M5-08 plan §4.2)"
        )
    return MaterializeOutcome(
        status="loaded",
        source_version=version,
        listed=listed,
        in_bucket=listed,
        missing=0,
        withheld=withheld,
        unknown=unknown,
        items=tuple(items),
    )


def _progress(pages: int, items: int, expected_items: int | None) -> str:
    """``page 120 / ~450, 12 000 items``: numbers only, no item id and no address."""
    of = f" / ~{max(pages, -(-expected_items // MATERIALIZE_PAGE_LIMIT))}" if expected_items else ""
    count = f"{items:,}".replace(",", " ")
    return f"materialize: page {pages}{of}, {count} items"


def _unchanged(version: str) -> MaterializeOutcome:
    return MaterializeOutcome(
        status="unchanged", source_version=version, listed=0, in_bucket=0, missing=0, withheld=0, unknown=0, items=()
    )


def _collection_version(config: DatasetConfig, etag: str, collection: Any) -> str:
    """ETag and ``updated`` of the collection; without either a later run could not compare (M5-08 plan §7 R1)."""
    if not etag:
        raise UpstreamShapeError("the collection answered without an ETag; a later run could not compare")
    if not isinstance(collection, dict) or collection.get("id") != config.source.source_collection_id:
        raise UpstreamShapeError("the collection answer is not the collection the entry names")
    updated = collection.get("updated")
    if not isinstance(updated, str) or not updated:
        raise UpstreamShapeError("the collection carries no updated; a later run could not compare")
    return f"{etag}{_VERSION_UPDATED}{updated}"


async def _every_item(
    dialect: StacDialect,
    config: DatasetConfig,
    gateway: Gateway,
    expected_items: int | None = None,
    *,
    limit: int | None = None,
) -> AsyncIterator[Any]:
    """The features of every page of a search over the whole collection, page after page; with ``limit`` the features
    of the first page of that size only."""
    body: dict[str, Any] = {
        "collections": [config.source.source_collection_id],
        "limit": MATERIALIZE_PAGE_LIMIT if limit is None else min(limit, MATERIALIZE_PAGE_LIMIT),
        "sortby": list(MATERIALIZE_SORTBY),
    }
    markers: set[str] = set()
    pages = items = 0
    while True:
        payload = (await gateway.post_json(f"{endpoint_of(config)}/search", json=body, retry=True)).json()
        features = require_feature_list(payload)
        pages += 1
        items += len(features)
        for feature in features[:limit]:
            yield feature
        if limit is not None:
            return
        if pages % PROGRESS_EVERY_PAGES == 0:
            LOGGER.info(_progress(pages, items, expected_items))
        marker = _next_marker(dialect, payload)
        if marker is None:
            return
        if marker in markers:
            # The same page again would be read forever.
            raise UpstreamShapeError("the source handed out the same page marker twice")
        markers.add(marker)
        body = {**body, dialect.marker_field: marker}


def _checked_item(dialect: StacDialect, config: DatasetConfig, feature: Any) -> tuple[Item, datetime, str | None]:
    """Our item for one feature of the source, its ``datetime`` and its tile (``None`` without ``item_states``), or
    :class:`UpstreamShapeError`.

    The item names our collection and carries no links of the source; pgstac and ``api`` give it links of our own.
    """
    if not isinstance(feature, dict):
        raise UpstreamShapeError("a feature is not a JSON object")
    item_id = feature.get("id")
    if not isinstance(item_id, str) or not ITEM_ID.match(item_id):
        raise UpstreamShapeError("an item has no id we can keep")
    if feature.get("collection") != config.source.source_collection_id:
        raise UpstreamShapeError("an item names another collection")
    geometry = feature.get("geometry")
    if not isinstance(geometry, dict) or not isinstance(geometry.get("type"), str) or "coordinates" not in geometry:
        raise UpstreamShapeError("an item has no geometry")
    properties = feature.get("properties")
    instant = _instant(properties.get("datetime") if isinstance(properties, dict) else None)
    if not isinstance(feature.get("assets"), dict) or not feature["assets"]:
        raise UpstreamShapeError("an item has no assets")
    item = normalize_for(dialect, config, feature)
    for asset in item["assets"].values():
        if not _on_asset_host(asset, config.source.asset_hosts):
            raise UpstreamShapeError("an asset of an item lies off the entry's asset hosts")
    states = config.source.item_states
    tile = None if states is None else states.tile_of(item_id)
    if states is not None and tile is None:
        raise UpstreamShapeError("an item id names no tile of item_states.tile_pattern")
    return {**item, "collection": config.dataset_id, "links": []}, instant, tile


def _instant(value: Any) -> datetime:
    if not isinstance(value, str):
        raise UpstreamShapeError("an item has no datetime")
    try:
        instant = datetime.fromisoformat(value)
    except ValueError:
        raise UpstreamShapeError("the datetime of an item is no instant") from None
    if instant.tzinfo is None:
        raise UpstreamShapeError("the datetime of an item has no offset")
    return instant


def _on_asset_host(asset: Any, hosts: tuple[str, ...]) -> bool:
    href = asset.get("href") if isinstance(asset, dict) else None
    if not isinstance(href, str) or not href.startswith("https://"):
        return False
    try:
        return host_of(href) in hosts
    except ValueError:
        return False


def _with_state(item: Item, tile: str, states: ItemStates) -> Item:
    """``earthx:tile`` for the tile, ``earthx:state`` for the rule: one value for all, so one mosaic (A3)."""
    return {**item, "properties": {**item["properties"], TILE_PROPERTY: tile, STATE_PROPERTY: states.rule.value}}
