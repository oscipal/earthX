// Thin client for earthx's own STAC API (`/stac`). Same-origin relative URLs
// by default (the Vite dev server proxies /stac to the backend). Override
// with VITE_API_BASE. Never talks to the prototype's `/api/…` routes.

import type { StyleFormat } from './preferences';
import type { ExportStyle } from './exportStyle';
import { endsSession } from './account';
import { parseClasses } from './bandClasses';
import type { DownloadBand } from './bandChoice';
import type { FilterQuery, FilterQueryByCollection } from './searchFilters';
import { AOI_BODY_KEY, aoiCountsOf, EVALUATE_BODY_KEY, type AoiCounts } from './aoiFilter';
import { filesBase } from './keyedAccess';
import { MOSAIC_TILE_SIZE } from './tileSize';
import { HISTOGRAM_BINS } from './histogram';
import type { Bbox, Collection, StacItem } from './types';

export const BASE = (import.meta.env.VITE_API_BASE as string | undefined) ?? '';

interface StacLink {
  rel: string;
  href: string;
  method?: string;
  // Present on a `POST`-shaped link (M3-08, `PagingLinks.link_next` on the
  // backend): the whole next request body, our own page token under `token`.
  body?: Record<string, unknown>;
}

interface StacErrorBody {
  detail?: unknown;
  code?: string;
  description?: string;
}

// The STAC error body carries either FastAPI's `{detail}` or the OGC API
// `{code, description}` shape — both are read, neither is assumed.
export function errorDetail(body: unknown, status: number, statusText: string): string {
  const fallback = `${status} ${statusText}`;
  if (!body || typeof body !== 'object') return fallback;
  const b = body as StacErrorBody;
  if (typeof b.detail === 'string') return b.detail;
  if (b.detail !== undefined) return JSON.stringify(b.detail);
  if (typeof b.description === 'string') return b.description;
  return fallback;
}

// Carries the HTTP status alongside the message `errorDetail` already builds, so a
// caller that cares about the distinction (M2-17: a malformed name is `400`, an
// unknown one is `404`, anything else is an upstream failure) does not have to
// re-parse `.message` to get it back.
export class HttpError extends Error {
  readonly status: number;
  // The raw `detail` field of a JSON error body, when there was one and it was
  // a string — `undefined` for a non-JSON body, a missing `detail`, or a
  // `detail` that wasn't a string (M3-06b: lets a caller (`aoiFile.ts`) tell "the
  // route gave an actual reason" apart from `message`'s status-line fallback,
  // which `errorDetail` also uses when there is no real detail to show).
  readonly detail?: string;
  // The raw `Retry-After` response header, if the route sent one (M3-07b:
  // `placeSearch.ts` uses its presence to tell a `503` that is only briefly
  // busy — the shared rate slot, a cache/Postgres hiccup — apart from a `503`
  // that means place search is not enabled on this server at all, which never
  // carries this header). Not parsed into seconds: the value can be `5` or
  // `30` depending on which of those it is, and showing either as a promised
  // countdown would claim more than the next attempt actually holds.
  readonly retryAfter?: string;
  // The `title` of a problem document (M4-13b: a failed job's `/results` names
  // its failure there, e.g. "The source failed"), when it was a string.
  readonly title?: string;
  // The `type` of a problem document (M4-11b-2: a failed job names its kind as
  // `urn:earthx:job-failed:<kind>`, which picks the text the panel shows).
  readonly type?: string;
  // `X-Export-Job` of a crop's `413` (M4-11 K5, M4-11b K9): the same selection
  // fits an export job, or is too large for one as well; unset for every other
  // answer and for any other value of the header.
  readonly exportJob?: ExportJobHint;
  // The limit of the quota a `429` names, and when it ends (M6-18 §2.6, `jobs.limits.CODES`); unset for every other answer.
  readonly limit?: string;
  readonly until?: string;

  constructor(
    status: number,
    message: string,
    detail?: string,
    retryAfter?: string,
    title?: string,
    extra: { type?: string; exportJob?: ExportJobHint; limit?: string; until?: string } = {},
  ) {
    super(message);
    this.name = 'HttpError';
    this.status = status;
    this.detail = detail;
    this.retryAfter = retryAfter;
    this.title = title;
    this.type = extra.type;
    this.exportJob = extra.exportJob;
    this.limit = extra.limit;
    this.until = extra.until;
  }
}

export type ExportJobHint = 'available' | 'too-large';

function exportJobHint(res: Response): ExportJobHint | undefined {
  const value = res.headers?.get('X-Export-Job');
  return value === 'available' || value === 'too-large' ? value : undefined;
}

// M6-18 §2.1: a `401` of `api` for a missing session tells the account in the page (`accountStore.ts`) that it ended.
let sessionEnded: (() => void) | null = null;
export function onSessionEnded(listener: (() => void) | null): void {
  sessionEnded = listener;
}

async function httpErrorOf(res: Response, extra: { exportJob?: ExportJobHint } = {}): Promise<HttpError> {
  if (endsSession(res)) sessionEnded?.();
  let body: unknown;
  try {
    body = await res.json();
  } catch {
    /* non-JSON error body — errorDetail falls back to the status line */
  }
  const field = (name: 'detail' | 'title' | 'type' | 'limit' | 'until') => {
    const value = (body as Record<string, unknown> | undefined)?.[name];
    return typeof value === 'string' ? value : undefined;
  };
  return new HttpError(
    res.status,
    errorDetail(body, res.status, res.statusText),
    field('detail'),
    res.headers?.get('Retry-After') ?? undefined,
    field('title'),
    { type: field('type'), ...(res.status === 429 ? { limit: field('limit'), until: field('until') } : {}), ...extra },
  );
}

export async function jsonOrThrow<T>(res: Response): Promise<T> {
  if (!res.ok) throw await httpErrorOf(res);
  return (await res.json()) as T;
}

interface CollectionPage {
  collections: Collection[];
  links?: { rel?: string; href?: string; body?: { token?: unknown } }[];
  numberMatched?: number;
}

// The `token` of the page after this one, read off its `next` link; the link's own host is not used, every request goes
// to `BASE` (M5-40: the API pages `/stac/collections` by a keyset token).
function nextToken(page: CollectionPage): string | null {
  const next = page.links?.find((l) => l.rel === 'next');
  // A page asked by POST names the next one in the body of its link.
  if (typeof next?.body?.token === 'string') return next.body.token;
  const href = next?.href;
  if (typeof href !== 'string' || !URL.canParse(href, 'http://local')) return null;
  return new URL(href, 'http://local').searchParams.get('token');
}

async function collectionPage(params: Record<string, string>): Promise<CollectionPage> {
  return jsonOrThrow<CollectionPage>(await fetch(`${BASE}/stac/collections?${new URLSearchParams(params)}`));
}

// The most pages `fetchCollections` follows: 10⁶ full entries at 1 000 a page would be a mistake to load at all.
const MAX_FULL_PAGES = 20;

// Every full entry (M5-40 plan §5.7): the ones "Search and area", the search, the layers and the downloads work with.
// They are few (10³ at most); the listed entries come a page at a time with `fetchCataloguePage`.
export async function fetchCollections(): Promise<Collection[]> {
  const collections: Collection[] = [];
  let token: string | null = null;
  for (let page = 0; page < MAX_FULL_PAGES; page += 1) {
    const data = await collectionPage({ entry: 'full', limit: '1000', ...(token ? { token } : {}) });
    collections.push(...data.collections);
    token = nextToken(data);
    if (!token) return collections;
  }
  throw new Error(`more than ${MAX_FULL_PAGES} pages of full entries`);
}

// Whether the catalog still has an entry, for a layer kept across a reload (M6-39 §5): `gone` only for `404` and `410`; any other answer
// and a failed request say nothing, and the layer stays.
export async function entryState(id: string): Promise<'there' | 'gone' | 'unknown'> {
  try {
    const res = await fetch(`${BASE}/stac/collections/${encodeURIComponent(id)}`, { headers: { Accept: 'application/json' } });
    if (res.ok) return 'there';
    return res.status === 404 || res.status === 410 ? 'gone' : 'unknown';
  } catch {
    return 'unknown';
  }
}

export interface CatalogueRegion {
  code: string;
  name: string;
  level: 'state' | 'subdivision';
  // The state of a subdivision.
  state?: string;
}

// What the filters of the Data catalogue offer (M5-40 H3, H4), from files of the backend's image.
export async function fetchCatalogueCategories(): Promise<{ id: string; title: string }[]> {
  const data = await jsonOrThrow<{ categories?: unknown }>(await fetch(`${BASE}/catalogue/categories`));
  if (!Array.isArray(data.categories)) throw new Error('the categories are no list');
  return data.categories.filter(
    (c): c is { id: string; title: string } => typeof c?.id === 'string' && typeof c?.title === 'string',
  );
}

// What the Data catalogue and the search may show of the display way (A20): `wms` is the switch `show_wms` of the backend. Anything but `true` is "off".
export async function fetchDisplayKinds(): Promise<{ wms: boolean }> {
  const data = await jsonOrThrow<{ wms?: unknown }>(await fetch(`${BASE}/catalogue/display`));
  return { wms: data.wms === true };
}

export async function fetchCatalogueRegions(): Promise<CatalogueRegion[]> {
  const data = await jsonOrThrow<{ regions?: unknown }>(await fetch(`${BASE}/catalogue/regions`));
  if (!Array.isArray(data.regions)) throw new Error('the regions are no list');
  return data.regions.filter((r): r is CatalogueRegion => typeof r?.code === 'string' && typeof r?.name === 'string');
}

export interface CataloguePage {
  collections: Collection[];
  // The token of the next page, or `null` at the end.
  next: string | null;
  // How many entries the group has, where the API counts them (up to 10 000, on the first page only).
  matched: number | null;
}

// The filters of the Data catalogue (M5-40 H1): an area, a region code, a period of whole days, either end open.
export interface CatalogueFilter {
  area: GeoJSON.Geometry | null;
  region: string | null;
  from: string | null;
  to: string | null;
  // Only the full entries (`entry=full`), for "Addable only" (UI-12).
  fullOnly?: boolean;
}

export const NO_FILTER: CatalogueFilter = { area: null, region: null, from: null, to: null };

// The period as `datetime` of the API: the first instant of `from` to the last of `to`, `..` for an open end.
export function catalogueDatetime(from: string | null, to: string | null): string | null {
  if (!from && !to) return null;
  return `${from ? `${from}T00:00:00Z` : '..'}/${to ? `${to}T23:59:59Z` : '..'}`;
}

function filterBody(filter: CatalogueFilter): Record<string, unknown> {
  const datetime = catalogueDatetime(filter.from, filter.to);
  return {
    ...(filter.area ? { intersects: filter.area } : {}),
    ...(filter.region ? { region: [filter.region] } : {}),
    ...(datetime ? { datetime } : {}),
    ...(filter.fullOnly ? { entry: 'full' } : {}),
  };
}

export interface CatalogueHits {
  collections: Collection[];
  // The offset of the next page of hits, or `null` at the end.
  next: number | null;
}

// One page of the hits of the search field of the Data catalogue (Otto, 16.11.2026): the Collection Search with `q`
// (M5-22c) in rank order, within the filters and the category, by POST like the groups; pages go by offset.
export async function fetchCatalogueSearch(
  q: string,
  offset: number,
  filter: CatalogueFilter = NO_FILTER,
  category: string | null = null,
): Promise<CatalogueHits> {
  const body = { q, ...(offset > 0 ? { offset } : {}), ...(category ? { category } : {}), ...filterBody(filter) };
  const data = await jsonOrThrow<CollectionPage>(
    await fetch(`${BASE}/stac/collections`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }),
  );
  const next = data.links?.find((l) => l.rel === 'next') as { body?: { offset?: unknown } } | undefined;
  return { collections: data.collections, next: typeof next?.body?.offset === 'number' ? next.body.offset : null };
}

// One page of a group of the Data catalogue (M5-40 plan §9): full and listed entries of one category, by title, within
// the filters. Asked by POST, so that an area never stands in a URL (adr/0026 F6).
export async function fetchCataloguePage(
  category: string,
  token: string | null,
  limit = 50,
  filter: CatalogueFilter = NO_FILTER,
): Promise<CataloguePage> {
  const body = { category, limit, ...(token ? { token } : {}), ...filterBody(filter) };
  const data = await jsonOrThrow<CollectionPage>(
    await fetch(`${BASE}/stac/collections`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }),
  );
  return {
    collections: data.collections,
    next: nextToken(data),
    matched: typeof data.numberMatched === 'number' ? data.numberMatched : null,
  };
}

// What the Collection Search with `display` is asked (A12a, `adr/0026` §17): the area and period of the search panel, by POST so that the area
// never stands in a URL. `token` is the page after another.
export interface MapImagesQuery {
  bbox?: Bbox;
  intersects?: GeoJSON.Geometry;
  datetime?: string;
  // Only these entries (A12e, F6): the single WMS ticked in "Search and area".
  ids?: string[];
  limit: number;
  token?: string | null;
}

export interface MapImagesPage {
  collections: Collection[];
  next: string | null;
  // The number of matches, where the API counts them (up to 10 000, on the first page only).
  matched: number | null;
  // How the page is ordered: by the fit of the extent to the area, or by title (`earthx:order`); `null` where the answer says none.
  order: 'fit' | 'title' | null;
}

export async function fetchMapImages(query: MapImagesQuery, signal?: AbortSignal): Promise<MapImagesPage> {
  const { token, ...rest } = query;
  // Only blocks of the kind `map_wms` (A12e, E2): `map` stays for other clients.
  return fetchMapImagesBody({ display: ['wms'], ...rest, ...(token ? { token } : {}) }, signal);
}

async function fetchMapImagesBody(body: Record<string, unknown>, signal?: AbortSignal): Promise<MapImagesPage> {
  const data = await jsonOrThrow<CollectionPage & { 'earthx:order'?: unknown }>(
    await fetch(`${BASE}/stac/collections`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
      signal,
    }),
  );
  const order = data['earthx:order'];
  return {
    collections: data.collections,
    next: nextToken(data),
    matched: typeof data.numberMatched === 'number' ? data.numberMatched : null,
    order: order === 'fit' || order === 'title' ? order : null,
  };
}

// One page of the group "WMS" of the Data catalogue (A12e, E3): the entries with a WMS block that may be shown, within the filters and the category
// like the other groups, by POST. "Addable only" leaves them in, since each of them can be added (F5); `display` takes no `entry=full`.
export async function fetchWmsCataloguePage(
  token: string | null,
  limit = 50,
  filter: CatalogueFilter = NO_FILTER,
  category: string | null = null,
): Promise<CataloguePage> {
  const { collections, next, matched } = await fetchMapImagesBody({
    display: ['wms'],
    limit,
    ...(token ? { token } : {}),
    ...(category ? { category } : {}),
    ...filterBody({ ...filter, fullOnly: false }),
  });
  return { collections, next, matched };
}

// M3-06b: `POST /aoi/upload` (M3-06a, `backend/earthx/api/aoi_upload_route.py`)
// checks an uploaded GeoJSON/KML/Shapefile-ZIP file and returns the geometry it
// found, in EPSG:4326. No `multipart/form-data` (the route's plan §6 measured
// that Starlette spools any file part over 1 MiB to disk regardless of a size
// cap, which the "never on disk" upload is built to avoid): the file goes as
// the raw request body, its name as a query parameter. `jsonOrThrow` turns a
// `400`/`413`/other error into an `HttpError` the caller (`aoiFile.ts`) maps to
// a message; a successful response is the bare geometry object, no envelope.
//
// NM4-57 (Otto, 30.10.2026): only the extension goes, as `aoi.<extension>`. A file name often names a person or a
// place, and a URL stands in access logs; the route reads nothing but the extension anyway.
export function uploadName(filename: string): string {
  const extension = /\.([A-Za-z0-9]{1,8})$/.exec(filename)?.[1];
  return extension ? `aoi.${extension}` : 'aoi';
}

export async function uploadAoi(file: Blob, filename: string): Promise<GeoJSON.Geometry> {
  return jsonOrThrow<GeoJSON.Geometry>(
    await fetch(`${BASE}/aoi/upload?filename=${uploadName(filename)}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/octet-stream' },
      body: file,
    }),
  );
}

// M3-07b: `POST /geocode` (M3-07a, `backend/earthx/api/geocode_route.py`) — a
// place name resolved to an outline and a bounding box via Nominatim, over the
// backend's own gateway. `outline` is `Polygon`/`MultiPolygon` or `null` (a
// point/line hit, or an outline that stayed too large even simplified);
// `bbox` is always `[west, south, east, north]` and already sanity-checked by
// the route. `attribution`/`attribution_url`/`license` come on every answer,
// even an empty `results: []` (the plan's placeSearch.ts shows them either way).
export interface PlaceResult {
  name: string;
  display_name: string;
  kind: string;
  bbox: [number, number, number, number];
  outline: GeoJSON.Polygon | GeoJSON.MultiPolygon | null;
  outline_simplified: boolean;
}

export interface PlaceSearchResponse {
  results: PlaceResult[];
  attribution: string;
  attribution_url: string;
  license: string;
}

export async function geocodePlace(q: string): Promise<PlaceSearchResponse> {
  return jsonOrThrow<PlaceSearchResponse>(
    await fetch(`${BASE}/geocode`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ q }),
    }),
  );
}

export interface SearchQuery {
  // M3-13: a list, not one dataset — the backend answers a search naming more
  // than one collection with a genuine mixed page (`api/mixed_search.py`); the
  // viewer sends every dataset ticked in the control panel (M3-10). Empty: every full dataset (UI-13, a scene name with
  // no dataset chosen), and no `collections` in the body.
  collections: string[];
  // Scene names, exact (M3-08). UI-13 F2 = 1 sends one name and nothing else.
  ids?: string[];
  bbox?: Bbox;
  // M3-08: a polygon or point AOI searches by its true shape instead of its bbox
  // (`geoUtils.ts::searchArea` decides which of the two a caller sends — never
  // both, the backend rejects that combination). Never sent as a `GET` query
  // parameter, only in the `POST` body below.
  intersects?: GeoJSON.Geometry;
  datetime?: string;
  // DS-02c: the search filters of each dataset on its own (`query_by_collection`, plan §6.4 rule 3a) — a dataset
  // gets only what its registry entry offers, so nothing is dropped on the way. Only datasets with a filter set
  // are named; every key must be one of `collections`.
  queryByCollection?: FilterQueryByCollection;
  // DS-03b: the AOI itself, sent beside the `bbox` that stands for it when it is too long to search by its shape, so that
  // the cloud share in the AOI is measured in the AOI and not in its box (plan §6.5). Only ever in the body.
  aoi?: GeoJSON.Geometry;
  // DS-03c: the filters of the datasets that offer it are judged over the overpass (`earthx:evaluate`); without it, per scene.
  // Never sent as a query parameter.
  evaluate?: 'pass';
  // The datasets that will be judged per pass: the client's note for walking on and counting, not part of the body.
  judgedByPass?: string[];
  limit?: number;
  token?: string;
  // Ends the request ("Stop", or a change of the search the request belongs to).
  signal?: AbortSignal;
}

// One collection a mixed search could not reach on a given page (M3-13,
// `api/mixed_search.py::IncompleteSource`) — `reason` is one of `timeout`,
// `unreachable`, `upstream_error`, `unrecognised_answer`. Not shown in the UI
// in the results list's section head (M3-10).
export interface IncompleteCollection {
  collection: string;
  reason: string;
}

export interface ItemPage {
  features: StacItem[];
  numberMatched: number | null;
  // Set where the total may be estimated: pgstac counts our own collections exactly below 100 000 hits and estimates from there
  // on (`earthx:matched_estimated`, M5-56). The list shows such a total with "≈".
  matchedEstimated?: true;
  numberReturned: number;
  nextToken: string | null;
  // M3-12: filters the backend could not honour for at least one searched
  // collection and dropped rather than silently applying — `datetime` for a
  // dataset with `capabilities.time_range=False`. Empty when nothing was
  // dropped. Mirrors the coverage route's own `ignored_filters`
  // (`api/coverage_route.py`).
  ignoredFilters: string[];
  // M3-13 F4: the same, broken down per collection — what a mixed search's
  // results list needs to say which dataset a note belongs to (M3-10). Empty
  // where the backend names none (a search over a single source may not).
  ignoredFiltersByCollection: Record<string, string[]>;
  // M3-13: collections a mixed search could not reach on this page. Empty for
  // a single-collection search, which never partially fails this way.
  incompleteCollections: IncompleteCollection[];
  // M3-10b: the collections whose source still has pages after this one
  // (collections sharing a source are open together). `null` where the answer
  // does not say — the caller then cannot rule out more for any of them.
  openCollections: string[] | null;
  // DS-03b: how far the server has got with the cloud share in the AOI, by dataset, over the whole search up to this
  // page. Empty without that filter, and for a source that is done and is not named any more.
  aoiFilter: Record<string, AoiCounts>;
}

function openCollectionsFrom(value: unknown): string[] | null {
  if (!Array.isArray(value)) return null;
  return value.filter((c): c is string => typeof c === 'string');
}

// A body field that should be `{collection: [filter, …]}`; anything else —
// including entries of the wrong type — reads as "nothing named", never as a
// crash: a note is only ever a hint, it must not take the results list down.
function ignoredByCollectionFrom(value: unknown): Record<string, string[]> {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return {};
  const result: Record<string, string[]> = Object.create(null);
  for (const [collection, filters] of Object.entries(value)) {
    if (!Array.isArray(filters)) continue;
    const names = filters.filter((f): f is string => typeof f === 'string');
    if (names.length > 0) result[collection] = names;
  }
  return result;
}

// M3-08: every search goes over `POST` now (F7a — keeps an AOI out of the access
// log, which a `GET` query string cannot avoid), so the response's `next` link is
// always the `POST`-shaped one: the token sits in `body.token`, not in `href`'s
// query string (`PagingLinks.link_next` on the backend). The `href`-based reading
// is kept as a fallback for a link this client did not itself ask for.
export function nextTokenFrom(links: StacLink[] | undefined): string | null {
  const next = links?.find((l) => l.rel === 'next');
  if (!next) return null;
  const fromBody = next.body?.token;
  if (typeof fromBody === 'string') return fromBody;
  const url = new URL(next.href, 'http://localhost');
  return url.searchParams.get('token');
}

// The `POST /stac/search` body, in the same field names as `SearchParams`
// (`backend/earthx/adapters/federated_search.py`) — `bbox`/`intersects` are
// mutually exclusive there, so a caller sends at most one (`geoUtils.searchArea`).
export function buildSearchBody(q: SearchQuery): Record<string, unknown> {
  const body: Record<string, unknown> = q.collections.length > 0 ? { collections: q.collections } : {};
  if (q.ids && q.ids.length > 0) body.ids = q.ids;
  if (q.bbox) body.bbox = q.bbox;
  if (q.intersects) body.intersects = q.intersects;
  if (q.datetime) body.datetime = q.datetime;
  if (q.queryByCollection && Object.keys(q.queryByCollection).length > 0) body.query_by_collection = q.queryByCollection;
  if (q.aoi) body[AOI_BODY_KEY] = q.aoi;
  if (q.evaluate) body[EVALUATE_BODY_KEY] = q.evaluate;
  if (q.limit) body.limit = q.limit;
  if (q.token) body.token = q.token;
  return body;
}

export async function searchItems(q: SearchQuery): Promise<ItemPage> {
  const body = await jsonOrThrow<{
    features: StacItem[];
    numberMatched?: number;
    'earthx:matched_estimated'?: unknown;
    numberReturned: number;
    links?: StacLink[];
    ignored_filters?: string[];
    ignored_filters_by_collection?: unknown;
    incomplete_collections?: IncompleteCollection[];
    open_collections?: unknown;
  }>(
    await fetch(`${BASE}/stac/search`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(buildSearchBody(q)),
      signal: q.signal,
    }),
  );
  noteItemVersions(body.features);
  return {
    features: body.features,
    numberMatched: body.numberMatched ?? null,
    ...(body['earthx:matched_estimated'] === true ? { matchedEstimated: true as const } : {}),
    numberReturned: body.numberReturned,
    nextToken: nextTokenFrom(body.links),
    ignoredFilters: body.ignored_filters ?? [],
    ignoredFiltersByCollection: ignoredByCollectionFrom(body.ignored_filters_by_collection),
    incompleteCollections: body.incomplete_collections ?? [],
    openCollections: openCollectionsFrom(body.open_collections),
    aoiFilter: aoiCountsOf(body as Record<string, unknown>, q.queryByCollection, q.judgedByPass),
  };
}

// One scene by its exact name, no search in front of it (M2-17, adr/0001 Z1).
// `undefined` — not a thrown error — means the collection does not have a scene
// by that name (the source's own `404`, adr/0005 rule I): a real answer for a
// well-formed name, not the exceptional case `jsonOrThrow` is for. A malformed
// name or an upstream failure still throws, same as `searchItems`.
export async function fetchItem(datasetId: string, itemId: string): Promise<StacItem | undefined> {
  const url = `${BASE}/stac/collections/${encodeURIComponent(datasetId)}/items/${encodeURIComponent(itemId)}`;
  const res = await fetch(url);
  if (res.status === 404) return undefined;
  const item = await jsonOrThrow<StacItem>(res);
  noteItemVersions([item]);
  return item;
}

// The state of an item whose assets are read through chunk references (M5-11 F3, adr/0029 F7): `properties.updated`,
// carried as `v` by every tile, TileJSON and statistics URL of the item. The tiler does not read it; it only keeps the
// caches of the browser apart once the source replaced a file and the next run gave the item new references. Every item
// reaches the page through `searchItems` or `fetchItem`, which note it here; an item without references has no `v`.
const itemVersions = new Map<string, string>();

function noteItemVersions(items: readonly StacItem[]): void {
  for (const item of items) {
    const updated = item.properties?.updated;
    const referenced = Object.values(item.assets ?? {}).some((asset) => asset?.['earthx:refs'] !== undefined);
    if (item.collection && referenced && typeof updated === 'string') itemVersions.set(`${item.collection}\u0000${item.id}`, updated);
  }
}

function withItemVersion(url: string, datasetId: string, itemId: string): string {
  const version = itemVersions.get(`${datasetId}\u0000${itemId}`);
  return version === undefined ? url : `${url}${url.includes('?') ? '&' : '?'}${new URLSearchParams({ v: version }).toString()}`;
}

// The tiler process (adr/0006), a separate service from `/stac` — same-origin
// relative URLs here too, dev-proxied under `/collections` (vite.config.ts).
const TILE_MATRIX_SET = 'WebMercatorQuad';

function itemBase(datasetId: string, itemId: string): string {
  return `${filesBase(BASE, datasetId)}/collections/${encodeURIComponent(datasetId)}/items/${encodeURIComponent(itemId)}`;
}

// A MapLibre-ready tile template: literal `{z}/{x}/{y}` placeholders, `asset`
// already baked in (adr/0001 Z4 — the URL alone determines the image). Stretch
// and colormap are added on top of this by `buildTileUrl` (mapLayers.ts) once
// they are known/applied.
export function buildTileTemplate(datasetId: string, itemId: string, asset: string): string {
  const params = new URLSearchParams({ asset });
  return withItemVersion(`${itemBase(datasetId, itemId)}/tiles/${TILE_MATRIX_SET}/{z}/{x}/{y}?${params.toString()}`, datasetId, itemId);
}

// A mosaic is a *selection* (M5-30b part 3, `adr/0032` §10.2): the scenes of a pass and the assets they are read from are
// created once (`POST /collections/{dataset}/mosaic`), and the tile URL carries only the id the tiler gives back, which is the
// hash of that content. The URL still says what the picture is, and a selection made again from the same list has the same id.
// Never a search id, never an AOI.
export interface MosaicSelection {
  id: string;
  datasetId: string;
  // The tile template and the TileJSON of the selection behind the address of the API, without a query.
  tiles: string;
  tilejson: string;
}

const isText = (v: unknown): v is string => typeof v === 'string' && v.length > 0;

// The assets and the scenes travel in the body, sorted: the id does not depend on their order. A selection the tiler does not take
// (a pass of several overpasses, a scale or unit that differs, too many scenes) is an `HttpError` with the tiler's words.
export async function createMosaicSelection(datasetId: string, itemIds: readonly string[], assets: readonly string[]): Promise<MosaicSelection> {
  const res = await fetch(`${filesBase(BASE, datasetId)}/collections/${encodeURIComponent(datasetId)}/mosaic`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ items: [...new Set(itemIds)].sort(), assets: [...new Set(assets)].sort() }),
    signal: AbortSignal.timeout(MOSAIC_TILEJSON_TIMEOUT_MS),
  });
  const body = await jsonOrThrow<Record<string, unknown>>(res);
  const { id, tiles, tilejson } = body;
  if (!isText(id) || !isText(tiles) || !isText(tilejson)) throw new Error('The tile server sent a selection this page cannot read.');
  const base = filesBase(BASE, datasetId);
  return { id, datasetId, tiles: `${base}${tiles}`, tilejson: `${base}${tilejson}` };
}

// A mosaic tile is 512 px (`tileSize.ts`); the TileJSON of the same selection names no size, the tiler gives its own.
export function buildMosaicTileTemplate(selection: MosaicSelection): string {
  return `${selection.tiles}?tilesize=${MOSAIC_TILE_SIZE}`;
}

// The tile route of the substitute a dataset shows below its first level (registry `viewer.overview: substitute`, plan
// M5-30b §4.8): no items and no asset, the tiler chooses both, so the template is the same for every user. 512 px like a
// mosaic tile; the display parameters are added by `buildTileUrl`. With `steps` the tiler runs them on the picture of the
// overview (M5-10 part B, G1), as the tile of a scene takes them, and `band` is the band shown.
export function buildOverviewTileTemplate(datasetId: string, steps: readonly TileStep[] = [], band: ShownBands = null): string {
  const base = `${BASE}/collections/${encodeURIComponent(datasetId)}/overview/tiles/${TILE_MATRIX_SET}/{z}/{x}/{y}`;
  return steps.length > 0 ? `${base}?${operatorQuery([], steps, band)}&tilesize=${MOSAIC_TILE_SIZE}` : `${base}?tilesize=${MOSAIC_TILE_SIZE}`;
}

// The footprint selection of the hits of a search (adr/0032 Nachtrag 15.11.2026): the item ids go in the body, the id is the hash of
// the dataset and the ids, so the same hits are the same id and the same tile URL. `tiles` is the overview route of the id, which draws
// the picture below the first level of the dataset over the footprints of the hits only (`overviewHits.ts`). The tiler refuses
// a dataset without a pyramid or a substitute, a federated one, an unknown id and more than 10 000 ids with an `HttpError`.
export interface FootprintSelection {
  id: string;
  tiles: string;
}

export async function createFootprintSelection(datasetId: string, itemIds: readonly string[]): Promise<FootprintSelection> {
  const res = await fetch(`${BASE}/collections/${encodeURIComponent(datasetId)}/overview/footprints`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ items: [...new Set(itemIds)].sort() }),
    signal: AbortSignal.timeout(MOSAIC_TILEJSON_TIMEOUT_MS),
  });
  const body = await jsonOrThrow<Record<string, unknown>>(res);
  const { id, tiles } = body;
  if (!isText(id) || !isText(tiles)) throw new Error('The tile server sent a footprint selection this page cannot read.');
  return { id, tiles: `${BASE}${tiles}` };
}

// The tile template of the overview of a footprint selection: 512 px like every overview tile; the display parameters are added by `buildTileUrl`.
export function buildMaskedOverviewTileTemplate(selection: FootprintSelection): string {
  return `${selection.tiles}?tilesize=${MOSAIC_TILE_SIZE}`;
}

// What the client reads of a mosaic's TileJSON: the surface (`bounds`), the levels it
// serves, and `earthx:order` — the scene ids in the order a tile reads them, which the
// map below the first level stacks single scenes by.
export interface MosaicTileJson {
  bounds: Bbox;
  minzoom: number;
  maxzoom: number;
  order: string[];
}

const isNumber = (v: unknown): v is number => typeof v === 'number' && Number.isFinite(v);

// A time step waits for its TileJSON and draws nothing meanwhile, so an answer that never comes must end in an error, not in a
// map that stays empty. The creation of a selection of a thousand cold scenes takes the time (the tiler asks the source in batches).
export const MOSAIC_TILEJSON_TIMEOUT_MS = 60_000;

// The TileJSON of a selection answers from what the tiler stored at the creation, without a request to the source. `HttpError` `410`:
// the selection expired, and it is created again from its list (`mosaicSelection.ts`).
export async function fetchMosaicTileJson(selection: MosaicSelection): Promise<MosaicTileJson> {
  const url = selection.tilejson;
  const body = await jsonOrThrow<Record<string, unknown>>(
    await fetch(url, { signal: AbortSignal.timeout(MOSAIC_TILEJSON_TIMEOUT_MS) }),
  );
  const { bounds, minzoom, maxzoom } = body;
  const order = body['earthx:order'];
  if (
    !Array.isArray(bounds) ||
    bounds.length !== 4 ||
    !bounds.every(isNumber) ||
    !isNumber(minzoom) ||
    !isNumber(maxzoom) ||
    !Array.isArray(order) ||
    !order.every((id) => typeof id === 'string')
  ) {
    throw new Error('The tile server sent a mosaic description this page cannot read.');
  }
  return { bounds: bounds as Bbox, minzoom, maxzoom, order };
}

// The order the tiler reads the scenes of a pass in (the one of the mosaic, the crop and the export), for a pass that is drawn
// scene by scene: no mosaic is built, nothing is read of a scene (NM4-24). The ids travel in the body, as there can be more
// of them than a URL takes.
export async function fetchSceneOrder(datasetId: string, itemIds: readonly string[], asset: string): Promise<string[]> {
  const res = await fetch(`${filesBase(BASE, datasetId)}/collections/${encodeURIComponent(datasetId)}/scene-order`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ items: [...itemIds].sort(), asset }),
    signal: AbortSignal.timeout(MOSAIC_TILEJSON_TIMEOUT_MS),
  });
  const body = await jsonOrThrow<{ order?: unknown }>(res);
  const { order } = body;
  if (!Array.isArray(order) || !order.every((id) => typeof id === 'string')) {
    throw new Error('The tile server sent a scene order this page cannot read.');
  }
  return order;
}

// The band an operator tile shows: one, or three in the order red, green, blue for a colour picture (NM4-64); `null`: the
// tiler chooses (the last Band math result, else the first band).
export type ShownBands = string | readonly string[] | null;

// One step of an operator tile: the operator, its version and its parameters as
// canonical JSON (`processing.ts::canonicalJson`), so equal parameters are one URL,
// one cache entry.
export interface TileStep {
  op: string;
  opVersion: number;
  paramsJson: string;
}

// The tile template of an operator or a chain of them (T1, adr/0014 §6.1, §6.2): the
// assets the steps read — one `asset` each, in the order of the order — and `op`,
// `op_version` and `params` once per step, in the order of the steps, as the tiler
// takes them (`api/tiler.py`, at most four). `band` is the one band of what the steps leave that the tile shows, or
// three for a colour picture (NM4-43d, NM4-64); left out, the tiler shows the last one a Band math step added, else the first.
export function buildOperatorTileTemplate(
  datasetId: string,
  itemId: string,
  assets: readonly string[],
  steps: readonly TileStep[],
  band: ShownBands = null,
): string {
  return withItemVersion(`${itemBase(datasetId, itemId)}/tiles/${TILE_MATRIX_SET}/{z}/{x}/{y}?${operatorQuery(assets, steps, band)}`, datasetId, itemId);
}

// The TileJSON of the same chain. The tiler opens the inputs and judges every step on
// the bands the one before leaves, so a `422` of it says which step it refuses and why
// (`api/tiler.py`, `processing/tile.py`) — the panel asks it instead of judging bands itself.
export function buildOperatorTileJsonUrl(
  datasetId: string,
  itemId: string,
  assets: readonly string[],
  steps: readonly TileStep[],
  band: ShownBands = null,
): string {
  return withItemVersion(`${itemBase(datasetId, itemId)}/${TILE_MATRIX_SET}/tilejson.json?${operatorQuery(assets, steps, band)}`, datasetId, itemId);
}

// The statistics of the same chain (M4-19c): one measure of what the steps make of the scene, for the colour
// scale and the unit of the preview. At most 1024 pixels on the long side (`processing/tile.py`).
export function buildOperatorStatisticsUrl(
  datasetId: string,
  itemId: string,
  assets: readonly string[],
  steps: readonly TileStep[],
  band: ShownBands = null,
): string {
  return withItemVersion(`${itemBase(datasetId, itemId)}/statistics?${operatorQuery(assets, steps, band)}`, datasetId, itemId);
}

// The mosaic of a selection with the steps over it (NM4-04, `api/mosaic_tiles.py`): the assets are the selection's, the steps are
// `op`, `op_version` and `params` once each, as the tile of one scene takes them. Never an AOI, never an id of a job or a recipe.
export function buildMosaicOperatorTileTemplate(selection: MosaicSelection, steps: readonly TileStep[], band: ShownBands = null): string {
  return `${selection.tiles}?${operatorQuery([], steps, band)}&tilesize=${MOSAIC_TILE_SIZE}`;
}

// Its TileJSON: the cheap question, with the refusals of the tiles (a step, a band, a unit that differs) and `earthx:order`, the
// scenes in the order a tile reads them.
export function buildMosaicOperatorTileJsonUrl(selection: MosaicSelection, steps: readonly TileStep[], band: ShownBands = null): string {
  return `${selection.tilejson}?${operatorQuery([], steps, band)}`;
}

function operatorQuery(assets: readonly string[], steps: readonly TileStep[], band: ShownBands): string {
  const params = new URLSearchParams();
  for (const asset of assets) params.append('asset', asset);
  for (const step of steps) {
    params.append('op', step.op);
    params.append('op_version', String(step.opVersion));
    params.append('params', step.paramsJson);
  }
  for (const name of band === null ? [] : typeof band === 'string' ? [band] : band) params.append('band', name);
  return params.toString();
}

// `percentiles`: whole percents the tiler adds to its answer as `percentile_N` (at most 20, `p` of the route); the two of
// "vmin"/"vmax" typed in percentiles (NM4-65 part 4).
export const withPercentiles = (url: string, percentiles: readonly number[]): string =>
  percentiles.length === 0 ? url : `${url}${url.includes('?') ? '&' : '?'}${percentiles.map((n) => `p=${n}`).join('&')}`;

// The same statistics with the histogram of each band in `HISTOGRAM_BINS` bins, for the sliders of "Scale" (UI-03d).
export const withHistogram = (url: string): string => `${url}${url.includes('?') ? '&' : '?'}histogram_bins=${HISTOGRAM_BINS}`;

export function buildStatisticsUrl(datasetId: string, itemId: string, asset: string, percentiles: readonly number[] = []): string {
  const params = new URLSearchParams({ asset });
  return withPercentiles(withItemVersion(`${itemBase(datasetId, itemId)}/statistics?${params.toString()}`, datasetId, itemId), percentiles);
}

// The statistics of a result over the pixels its mask marks (`GET /results/{id}/statistics`, NM4-65 part 4): the bands as the
// results document has them, each with its `statistics` and every whole percent as `percentile_N`. `410` once the result is gone.
export async function fetchResultStatistics(resultPath: string, signal?: AbortSignal): Promise<{ statistics?: Record<string, unknown> }[]> {
  const body = await jsonOrThrow<{ bands?: { statistics?: Record<string, unknown> }[] }>(await fetch(`${BASE}${resultPath}/statistics`, { signal }));
  if (!Array.isArray(body.bands)) throw new Error('the tiler answered with statistics the page cannot read');
  return body.bands;
}

// rio-tiler's `BandStatistics`, plain JSON (backend/earthx/access/tiles.py) —
// only the fields the stretch calculation reads are named, the rest passes
// through untyped.
export interface BandStatistics {
  min: number;
  max: number;
  percentile_2: number;
  percentile_98: number;
  // Of an operator's statistics: the unit of this band of the result, `null` where it is not known.
  unit?: string | null;
  [key: string]: unknown;
}

export async function fetchStatistics(
  datasetId: string,
  itemId: string,
  asset: string,
  percentiles: readonly number[] = [],
): Promise<Record<string, BandStatistics>> {
  return jsonOrThrow(await fetch(buildStatisticsUrl(datasetId, itemId, asset, percentiles)));
}

// The statistics at an address the panel built (`buildOperatorStatisticsUrl`).
export async function fetchStatisticsAt(url: string): Promise<Record<string, BandStatistics>> {
  return jsonOrThrow(await fetch(url));
}

// The statistics over the AOI of an order (NM4-19, `api/area_statistics.py`): the tiler counts them as the job does,
// so that the colour scale of the preview is the one of the result. The AOI goes in the body and nowhere else: the
// path names the dataset alone, and no error text of the answer is kept.
export interface AreaStatistics {
  bands: { name: string; unit: string | null; statistics: Record<string, unknown> }[];
  // `false`: read on a coarser raster (a window above 2048² pixels), the values can differ from the result's.
  exact: boolean;
  factor: number;
}

export function parseAreaStatistics(body: unknown): AreaStatistics {
  const { bands, exact, factor } = (body ?? {}) as Record<string, unknown>;
  if (!Array.isArray(bands) || bands.length === 0 || typeof exact !== 'boolean') {
    throw new Error('the server answered with statistics the panel cannot read');
  }
  return {
    bands: bands.map((band) => {
      const { name, unit, statistics } = (band ?? {}) as Record<string, unknown>;
      return {
        name: typeof name === 'string' ? name : '',
        unit: typeof unit === 'string' ? unit : null,
        statistics: statistics !== null && typeof statistics === 'object' ? (statistics as Record<string, unknown>) : {},
      };
    }),
    exact,
    factor: typeof factor === 'number' && Number.isFinite(factor) ? factor : 1,
  };
}

// `order`: the order of the job (`processing.ts::Order`), without the envelope of the job route.
export async function postAreaStatistics(datasetId: string, order: unknown): Promise<AreaStatistics> {
  const res = await fetch(`${BASE}/collections/${encodeURIComponent(datasetId)}/statistics`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(order),
  });
  return parseAreaStatistics(await jsonOrThrow<unknown>(res));
}

// What a walk through the pages has up to a page, or all of it once it is done.
export interface PagesSoFar {
  features: StacItem[];
  numberMatched: number | null;
  // The first page's: whether its total may be estimated (`ItemPage`).
  matchedEstimated?: true;
  ignoredFilters: string[];
  ignoredFiltersByCollection: Record<string, string[]>;
  incompleteCollections: IncompleteCollection[];
  nextToken: string | null;
  openCollections: string[] | null;
  // By dataset, the last the walk was told (a source that is done is not named on later pages).
  aoiFilter: Record<string, AoiCounts>;
}

export interface WalkOptions {
  // Called after every page with what the walk has so far (DS-03b: the cloud share in the AOI answers in short steps,
  // and the list shows each step). Not called for a page that arrives after `signal` ended the walk.
  onPage?: (soFar: PagesSoFar) => void;
  // Ends the walk: the request in flight is dropped, and `nextToken` of the last `onPage` is where it can go on.
  signal?: AbortSignal;
}

// Pages through `nextToken` until the result is complete or `maxItems` is
// reached — the API never sorts (D8, `earthx.api.main`), so both "the nearest
// date" (runSearch) and "the footprints for a coverage cell" (M2-07c) have to
// walk every page rather than trust the first one. `startToken` continues an
// earlier walk ("Load more", M3-10b); `nextToken` is what is left once
// `maxItems` stopped it, `null` when the result is complete. A page may hold
// no scene at all (the cloud share in the AOI is measured scene by scene and an
// answer ends after a few seconds), and the walk goes on while the token does.
export async function searchAllPages(
  q: Omit<SearchQuery, 'limit' | 'token'>,
  maxItems: number,
  startToken?: string,
  options: WalkOptions = {},
): Promise<PagesSoFar> {
  let token = startToken;
  // The last page's: it says where the walk stopped.
  let openCollections: string[] | null = null;
  const features: StacItem[] = [];
  let numberMatched: number | null = null;
  let matchedEstimated = false;
  // Every page of one search drops the same filter for the same reason, so
  // the first page's answer already speaks for the whole set.
  let ignoredFilters: string[] = [];
  const ignoredFiltersByCollection: Record<string, string[]> = {};
  // Unlike `ignoredFilters`, a mixed search's own failing source can change
  // from page to page (M3-13: it stops being asked again once it fails, but a
  // *different* source could still fail later) — collected across every page,
  // deduplicated by collection so a repeated notice does not pile up.
  const incompleteByCollection = new Map<string, IncompleteCollection>();
  const aoiFilter: Record<string, AoiCounts> = {};
  const soFar = (): PagesSoFar => ({
    features: [...features],
    numberMatched,
    ...(matchedEstimated ? { matchedEstimated: true as const } : {}),
    ignoredFilters,
    ignoredFiltersByCollection: { ...ignoredFiltersByCollection },
    incompleteCollections: [...incompleteByCollection.values()],
    nextToken: token ?? null,
    openCollections,
    aoiFilter: { ...aoiFilter },
  });
  do {
    const page: ItemPage = await searchItems({ ...q, limit: 100, token, signal: options.signal });
    if (options.signal?.aborted) throw new DOMException('The search was stopped.', 'AbortError');
    features.push(...page.features);
    if (numberMatched === null) {
      numberMatched = page.numberMatched;
      matchedEstimated = page.matchedEstimated === true;
    }
    if (ignoredFilters.length === 0) ignoredFilters = page.ignoredFilters;
    // Kept per collection like the flat list: the first page that names a
    // collection speaks for the whole search.
    for (const [collection, filters] of Object.entries(page.ignoredFiltersByCollection)) {
      if (!Object.hasOwn(ignoredFiltersByCollection, collection)) ignoredFiltersByCollection[collection] = filters;
    }
    for (const entry of page.incompleteCollections) {
      if (!incompleteByCollection.has(entry.collection)) incompleteByCollection.set(entry.collection, entry);
    }
    Object.assign(aoiFilter, page.aoiFilter);
    token = page.nextToken ?? undefined;
    openCollections = page.openCollections;
    options.onPage?.(soFar());
  } while (token && features.length < maxItems);
  return soFar();
}

// The coverage route (`/coverage/{dataset_id}`, M2-05b: GET for the map extent, POST for an AOI since NM4-57)
// lives on the `api` process's base app, outside `/stac` — a different namespace, same same-origin dev-proxy
// pattern (vite.config.ts).
export type CoverageCompleteness = 'complete' | 'truncated' | 'sample';

export interface CoverageCell {
  k: string; // geotile key "z/x/y"
  n: number;
}

export interface CoverageHistogramPoint {
  t: string; // ISO instant, start of the bucket
  n: number;
}

// Mirrors `earthx.api.coverage_route._serialise` field for field.
export interface CoverageResponse {
  dataset_id: string;
  grid: string;
  level: number;
  counting: string;
  cells: CoverageCell[];
  counted: number;
  total_count: number | null;
  completeness: CoverageCompleteness;
  max_count: number;
  histogram: CoverageHistogramPoint[];
  histogram_interval: string;
  footprints_advised: boolean;
  from_cache: boolean;
  extent: Bbox | null;
  // Set only by the `local-sql` area way (M3-11c): the union of a materialized
  // one-off product's own item footprints, as a GeoJSON MultiPolygon. `null`
  // everywhere else. Drawing it is M3-12 (M3-02 F-07); not read yet.
  area: GeoJSON.MultiPolygon | null;
  // Filters the request carried that this dataset could not honour and this
  // answer silently dropped rather than reject, e.g. `["datetime"]` for a
  // dataset without a time axis. Not surfaced in the UI yet (M3-12).
  ignored_filters: string[];
}

interface CoverageQuestion {
  datasetId: string;
  zoom: number;
  datetime?: string;
  // DS-02c: the search filters of the dataset, as JSON in the form of the STAC query extension (`query` of
  // `GET /coverage/{id}`, DS-02b). Replaces `max_cloud_cover`.
  query?: FilterQuery;
}

// The question carries no AOI (UI-04 part 4, Otto, 4.11.2026): the map shows the coverage of what is in view, drawn AOI or none.
// `bbox` is the visible map extent, rounded to the block grid of `coverage.ts` (`roundBboxToGrid`), so it may stand in the URL of a GET;
// the route refuses a box that is off that grid.
export interface CoverageParams extends CoverageQuestion {
  bbox?: Bbox;
}

const hasFilters = (query?: FilterQuery): query is FilterQuery => !!query && Object.keys(query).length > 0;

// The URL of a coverage question. It carries the map extent, never the box of an AOI (NM4-57).
export function buildCoverageUrl(p: CoverageParams): string {
  const params = new URLSearchParams({ zoom: String(p.zoom) });
  if (p.bbox) params.set('bbox', p.bbox.join(','));
  if (p.datetime) params.set('datetime', p.datetime);
  if (hasFilters(p.query)) params.set('query', JSON.stringify(p.query));
  return `${BASE}/coverage/${encodeURIComponent(p.datasetId)}?${params.toString()}`;
}

export async function fetchCoverage(p: CoverageParams): Promise<CoverageResponse> {
  return jsonOrThrow(await fetch(buildCoverageUrl(p)));
}

// POST /collections/{dataset}/download (M2-06): the AOI crop as a ZIP, streamed
// synchronously and never cached (D3, D11). The body mirrors `DownloadRequest`
// in `api/tiler.py`.
// An export is always in the resolution of the source (one multi-band file: in the common resolution chosen); there is no factor to send.

// The three forms of the files of a download (NM4-75), named as the server names them.
export type DownloadForm = 'per_band' | 'per_resolution' | 'multi_band';

// How many scenes of the selection are named to the platform for the table of bands (it asks for 1 to 25; the first few tell as much).
export const BANDS_SCENES = 5;

const textOf = (value: unknown): string | null => (typeof value === 'string' && value !== '' ? value : null);
const numberOf = (value: unknown): number | null => (typeof value === 'number' && Number.isFinite(value) ? value : null);

// The answer of `POST /collections/{dataset}/bands` as the dialog holds it; a row that does not read (no asset key) is left out.
export function parseBands(value: unknown): DownloadBand[] {
  const rows = value && typeof value === 'object' ? (value as { bands?: unknown }).bands : undefined;
  if (!Array.isArray(rows)) throw new Error('the server answered with a list of bands the dialog cannot read');
  return rows.flatMap((row: unknown) => {
    const r = row && typeof row === 'object' ? (row as Record<string, unknown>) : {};
    const asset = textOf(r.asset);
    if (asset === null) return [];
    const classes = parseClasses(r.classes);
    return [
      {
        asset,
        name: textOf(r.name) ?? asset,
        commonName: textOf(r.common_name),
        wavelength: numberOf(r.wavelength_um),
        resolution: numberOf(r.resolution_m),
        categorical: r.categorical === true,
        dataType: textOf(r.data_type),
        scale: numberOf(r.scale),
        offset: numberOf(r.offset),
        nodata: numberOf(r.nodata),
        unit: textOf(r.unit),
        preselected: r.preselected === true,
        stackable: r.stackable !== false,
        ...(classes ? { classes } : {}),
      },
    ];
  });
}

// The bands of the scenes named (the first `BANDS_SCENES` of a selection): in the order of the item, without the pictures made from the
// bands; empty for a dataset with no file per band. The scene ids go in the body.
export async function fetchBands(datasetId: string, itemIds: readonly string[], signal?: AbortSignal): Promise<DownloadBand[]> {
  const res = await fetch(`${BASE}/collections/${encodeURIComponent(datasetId)}/bands`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ items: itemIds.slice(0, BANDS_SCENES) }),
    signal,
  });
  return parseBands(await jsonOrThrow<unknown>(res));
}

// The outline of the pixel a point AOI cuts out of each group of scenes (M5-69), `null` for a group none of whose scenes holds the
// point. The point goes in the body, never in a URL.
export async function fetchPixelOutlines(
  datasetId: string,
  point: GeoJSON.Point,
  groups: readonly (readonly string[])[],
  assets: readonly string[],
  signal?: AbortSignal,
): Promise<(GeoJSON.Polygon | null)[]> {
  const res = await fetch(`${filesBase(BASE, datasetId)}/collections/${encodeURIComponent(datasetId)}/pixel`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ point: { type: 'Point', coordinates: point.coordinates.slice(0, 2) }, groups, assets }),
    signal,
  });
  const body = await jsonOrThrow<unknown>(res);
  const pixels = body && typeof body === 'object' ? (body as { pixels?: unknown }).pixels : undefined;
  if (!Array.isArray(pixels)) throw new Error('the server answered with pixels the map cannot read');
  return pixels.map((pixel) =>
    pixel && typeof pixel === 'object' && (pixel as { type?: unknown }).type === 'Polygon' ? (pixel as GeoJSON.Polygon) : null,
  );
}

// `groups` (M3-17, replacing the flat `items` list): item ids per group,
// mirroring `DownloadRequest.groups` in `api/tiler.py` — one merged file per
// group, separate groups as separate files in the same ZIP (P19). A single
// group is simply a list of one, the shape every download had before M3-17.
export interface DownloadCropRequest {
  datasetId: string;
  groups: string[][];
  assets: string[];
  aoi: GeoJSON.Geometry;
  // NM4-75: how the chosen bands lie in files; `commonResolution` (metres) goes with `multi_band` and with no other. Left out, the
  // server writes one file per band, as before.
  form?: DownloadForm;
  commonResolution?: number;
  // How the layer is drawn, for the QGIS style beside each file (M5-64).
  style?: ExportStyle;
  styleFormat?: StyleFormat;
}

// `totalGroups`/`skippedGroups` (M3-17, review finding 1): `X-Total-Groups`/
// `X-Skipped-Groups` off the response — a group dropped for never touching
// the AOI is otherwise only named inside the ZIP's ATTRIBUTION.txt, which the
// user only sees after the file is already saved. Counts only, read here
// before the dialog's own notice ever mentions them (`store.confirmDownload`).
export interface DownloadCropResult {
  blob: Blob;
  totalGroups: number;
  skippedGroups: number;
}

// A missing/non-numeric header is `0`, never `NaN` propagating into a user
// message — an older or misconfigured backend that does not send the header
// at all just means "nothing to report", not "something is wrong here".
function headerCount(res: Response, name: string): number {
  const value = Number(res.headers.get(name));
  return Number.isFinite(value) && value >= 0 ? value : 0;
}

// A refusal throws an `HttpError`; a `413` carries `exportJob` (M4-11b-2).
export async function downloadCrop(req: DownloadCropRequest): Promise<DownloadCropResult> {
  const res = await fetch(`${BASE}/collections/${encodeURIComponent(req.datasetId)}/download`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      groups: req.groups,
      assets: req.assets,
      aoi: req.aoi,
      ...(req.form ? { form: req.form } : {}),
      ...(req.form === 'multi_band' && req.commonResolution !== undefined ? { common_resolution: req.commonResolution } : {}),
      ...(req.style ? { style: req.style } : {}),
      ...(req.styleFormat ? { style_format: req.styleFormat } : {}),
    }),
  });
  if (!res.ok) throw await httpErrorOf(res, { exportJob: res.status === 413 ? exportJobHint(res) : undefined });
  const totalGroups = headerCount(res, 'X-Total-Groups');
  const skippedGroups = headerCount(res, 'X-Skipped-Groups');
  return { blob: await res.blob(), totalGroups, skippedGroups };
}
