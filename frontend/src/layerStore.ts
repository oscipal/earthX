// The layers of the layer manager and the last search across a reload of the page (M6-39, plan `docs/plans/m6/m6-39-ebenen-nach-reload.md`,
// J1–J16 = 1, with Otto's additions of 24., 25. and 26.12.2026).
//
// - One key of `localStorage`: `earthx.layers` without an account, `earthx.layers.account` while signed in (J5). At "Sign in" the layers of
//   the first go to the end of the second, each once, and the first is emptied (§9a); "Sign out" empties the second.
// - Format `{ v: 1, saved, owner?, search?, layers: [{ layer, selections?, clipped?, rebuild? }] }`, top of the list first. A higher `v` is
//   left as it is, and the page keeps its layers in memory only; a value that is no such object is replaced at the next write (J11).
// - `owner` is the tag of the account (`GET /account`): a key of another tag is dropped unseen; one written before the tags is taken as
//   the account's own.
// - Every layer is read on its own: one that is malformed is dropped, the others come back (J11). Before they come back, the host checks
//   them against the catalog and the list of jobs (§5) and builds layers of quicklooks again (J9).
// - What is kept is the saved look, never one that is only applied (J3). Never a preview of the processing panel (J1), never a key,
//   a `data:` or `blob:` address or one with a signature (§2.1). The AOI of the page always, and of a layer where it is cut to it, rounded
//   (J13); the parameters of the last search, never its results.
// - At most 256 KiB: what does not fit are the lowest layers, which stay in the list but not in the browser (J10); they, and every layer a
//   full or closed storage does not keep, carry a ⚠ beside the pencil.
// - A list not written for 30 days is dropped as a whole (J13). Every load writes it again.

import { selectionIdOfUrl, selectionListOf, adoptSelectionList, type SelectionList } from './mosaicSelection';
import type { LayerOverlay, MapLayer } from './layers';
import { AOI_CLIP_PROTOCOL, clipTileUrl } from './aoiClip';
import { BASE } from './api';
import type { Evaluate } from './aoiFilter';
import { counted } from './plural';
import type { FilterInputs } from './searchFilters';

export const LAYERS_KEY = 'earthx.layers';
export const ACCOUNT_LAYERS_KEY = 'earthx.layers.account';
export const LAYERS_FORMAT = 1;
export const MAX_STORED_BYTES = 256 * 1024;
export const LAYERS_KEPT_MS = 30 * 86_400_000;
export const WRITE_GAP_MS = 500;

export const NOT_KEPT_NOTICE = 'This browser does not keep your layers.';
export const NOT_RESTORED_NOTICE = 'Some layers could not be restored.';
export const notKeptNotice = (count: number): string =>
  `${counted(count, 'layer')} ${count === 1 ? 'is' : 'are'} not kept after a reload.`;
// The ⚠ of a layer that is not kept (Otto, 26.12.2026): the storage is full (or the 256 KiB are), or the browser keeps nothing.
export type NotKept = 'full' | 'off';
export const NOT_KEPT_TIP: Record<NotKept, string> = {
  full: "Not kept after a reload – this browser's storage is full",
  off: 'Not kept after a reload – this browser does not keep layers',
};

const DERIVED = new Set(['result', 'map_image', 'vector', 'listed_raster']);
const FORBIDDEN_KEYS = new Set(['__proto__', 'constructor', 'prototype']);
// Query parameters that sign an address or carry a token (S3, Azure SAS, bearer in the query): such an address is never kept.
const SIGNED_PARAMS = /^(x-amz-signature|x-amz-credential|x-amz-security-token|sig|se|sv|token|access_token|signature)$/iu;
const MAX_DEPTH = 24;
const MAX_TEXT = 8192;
const AOI_DIGITS = 6;
const RING_DIGITS = 2;

export interface StoredEntry {
  layer: MapLayer;
  selections?: (SelectionList & { id: string })[];
  // The places of the overlays the map cuts to the AOI in the browser (`aoiClip.ts`): kept without the cut, whose key lives only in the
  // page, and cut again to the layer's AOI when they come back.
  clipped?: number[];
  // A layer of quicklooks whose images have addresses that are not kept (a signature, a token, another scheme): kept without them, and
  // built again from its scenes after the reload (J9).
  rebuild?: true;
}

// The parameters of the last search (Otto, 25.12.2026, change of J2): run again after a reload. Never its results.
export interface KeptSearchParams {
  datasetIds: string[];
  dateFrom: string;
  dateTo: string;
  filters: Record<string, FilterInputs>;
  within: Record<string, boolean>;
  evaluate: Evaluate;
}

// What is kept besides the layers: the AOI ("Search area"), always, rounded, and the last search, if there was one since the results
// were last cleared.
export interface KeptSearch {
  aoi: GeoJSON.Geometry | null;
  last: KeptSearchParams | null;
}

interface KeptStorage {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
  removeItem(key: string): void;
}

const storageOf = (): KeptStorage | null => {
  try {
    return globalThis.localStorage ?? null;
  } catch {
    return null;
  }
};

const isObject = (v: unknown): v is Record<string, unknown> => typeof v === 'object' && v !== null && !Array.isArray(v);
const isText = (v: unknown, max = MAX_TEXT): v is string => typeof v === 'string' && v.length <= max;
const isNumber = (v: unknown): v is number => typeof v === 'number' && Number.isFinite(v);

// A copy that holds only what JSON can and the page expects: no key that reaches a prototype, no number that is not finite, no text of
// unbounded length, no endless nesting. `undefined` where the value fails.
function plain(value: unknown, depth = 0): unknown {
  if (depth > MAX_DEPTH) return undefined;
  if (value === null || typeof value === 'boolean') return value;
  if (typeof value === 'number') return Number.isFinite(value) ? value : undefined;
  if (typeof value === 'string') return value.length <= MAX_TEXT ? value : undefined;
  if (Array.isArray(value)) {
    const out: unknown[] = [];
    for (const item of value) {
      const copy = plain(item, depth + 1);
      if (copy === undefined) return undefined;
      out.push(copy);
    }
    return out;
  }
  if (!isObject(value)) return undefined;
  const out: Record<string, unknown> = {};
  for (const [key, item] of Object.entries(value)) {
    if (FORBIDDEN_KEYS.has(key)) return undefined;
    if (item === undefined) continue;
    const copy = plain(item, depth + 1);
    if (copy === undefined) return undefined;
    out[key] = copy;
  }
  return out;
}

// An address the page may draw from: its own routes (relative, or below the API base) or `https://`. Never `data:`, `blob:`, another
// scheme or a signature in the query.
export function isKeepableUrl(url: unknown, base: string = BASE): url is string {
  if (!isText(url) || url.length === 0) return false;
  const own = url.startsWith('/') && !url.startsWith('//');
  const below = base !== '' && url.startsWith(base);
  if (!own && !below && !/^https:\/\/[^/\s]/u.test(url)) return false;
  const query = url.indexOf('?');
  if (query < 0) return true;
  const params = new URLSearchParams(url.slice(query + 1));
  for (const name of params.keys()) if (SIGNED_PARAMS.test(name)) return false;
  return true;
}

const isBbox = (v: unknown): boolean =>
  Array.isArray(v) && v.length === 4 && v.every(isNumber) && Math.abs(v[0] as number) <= 360 && Math.abs(v[2] as number) <= 360 && Math.abs(v[1] as number) <= 90 && Math.abs(v[3] as number) <= 90;

function overlayOk(o: unknown, base: string): boolean {
  if (!isObject(o)) return false;
  if (o.kind === 'image') return isKeepableUrl(o.url, base) && Array.isArray(o.coords) && o.coords.length === 4;
  if (o.kind === 'raster' || o.kind === 'vector') return isKeepableUrl(o.tileUrl, base) && isBbox(o.bounds) && isNumber(o.minZoom) && isNumber(o.maxZoom);
  return false;
}

// The layer as it is to be read back, or `null` where it is not one (J11). Checks the parts the page draws from and leaves the rest of
// the shape to the types: it is the page's own record, read back.
export function layerOf(value: unknown, base: string = BASE): MapLayer | null {
  const v = plain(value);
  if (!isObject(v)) return null;
  if (!isText(v.id, 128) || v.id.length === 0 || !isText(v.name, 400) || typeof v.visible !== 'boolean') return null;
  if (!isNumber(v.opacity) || v.opacity < 0 || v.opacity > 1) return null;
  if (v.derived !== undefined && (typeof v.derived !== 'string' || !DERIVED.has(v.derived))) return null;
  if (!Array.isArray(v.overlays) || !v.overlays.every((o) => overlayOk(o, base))) return null;
  const r = v.restore;
  if (!isObject(r) || typeof r.focusMode !== 'boolean' || typeof r.cropToAoi !== 'boolean') return null;
  if (!isObject(r.downloaded) || !isObject(r.appliedRender) || !Array.isArray(r.itemIds) || !Array.isArray(r.groupItemIds) || !Array.isArray(r.selectedIds)) return null;
  if (!r.itemIds.every((id) => isText(id, 512))) return null;
  if (r.datasetId !== null && !isText(r.datasetId, 256)) return null;
  if (r.aoi !== null && !isObject(r.aoi)) return null;
  for (const d of Object.values(r.downloaded)) if (!isObject(d) || !isKeepableUrl(d.tileUrl, base) || !isBbox(d.bounds)) return null;
  if (v.derived === 'result' && (!isObject(v.result) || !isText(v.result.jobID, 64) || !isText(v.result.expires, 64) || typeof v.result.expired !== 'boolean')) return null;
  if (v.derived === 'map_image' && (!isObject(v.mapImage) || !isText(v.mapImage.entryId, 256))) return null;
  if (v.derived === 'map_image' && isObject(v.mapImage) && v.mapImage.legendUrl !== null && !isKeepableUrl(v.mapImage.legendUrl, base)) return null;
  if (v.derived === 'vector' && (!isObject(v.vector) || !isText(v.vector.entryId, 256))) return null;
  if (v.derived === 'listed_raster' && (!isObject(v.listedRaster) || !isText(v.listedRaster.entryId, 256))) return null;
  if (v.saved !== undefined) return null;
  return v as unknown as MapLayer;
}

// The layer as it was saved: an applied look that is not saved goes, as it does when the settings close (J3; `store.ts` `revertLayer`,
// `revertResultLayer`).
export function savedLook(layer: MapLayer): MapLayer {
  let l: MapLayer = layer;
  if (l.saved) {
    const { opacity, overlays, downloaded, appliedRender } = l.saved;
    l = {
      ...l,
      opacity,
      overlays: overlays ?? l.overlays,
      restore: { ...l.restore, downloaded: downloaded ?? l.restore.downloaded, appliedRender: appliedRender ?? l.restore.appliedRender },
    };
  }
  const { saved: _saved, ...rest } = l;
  l = rest;
  const result = l.result;
  if (result && result.savedTileUrl !== undefined) {
    const { savedTileUrl, savedPercent, savedPercentChannels, percent: _p, percentChannels: _c, ...info } = result;
    let first = true;
    const overlays = l.overlays.map((o): LayerOverlay => {
      if (o.kind !== 'raster' || !first) return o;
      first = false;
      return { ...o, tileUrl: savedTileUrl };
    });
    l = { ...l, overlays, result: { ...info, ...(savedPercent ? { percent: savedPercent } : {}), ...(savedPercentChannels ? { percentChannels: savedPercentChannels } : {}) } };
  }
  return l;
}

const round = (digits: number) => {
  const f = 10 ** digits;
  return (n: number) => Math.round(n * f) / f;
};

function roundCoords(value: unknown, r: (n: number) => number): unknown {
  if (typeof value === 'number') return r(value);
  if (Array.isArray(value)) return value.map((v) => roundCoords(v, r));
  return value;
}

function roundGeometry(g: GeoJSON.Geometry): GeoJSON.Geometry {
  if (g.type === 'GeometryCollection') return { ...g, geometries: g.geometries.map(roundGeometry) };
  return { ...g, coordinates: roundCoords(g.coordinates, round(AOI_DIGITS)) } as GeoJSON.Geometry;
}

// Whether a layer needs its AOI after a reload (J13): it is cut to it, or it is a quicklook of scenes whose download is the crop.
const needsAoi = (layer: MapLayer): boolean => layer.restore.cropToAoi || (layer.derived === undefined && !layer.restore.focusMode);

// `earthx-clip://<key>/{z}/{x}/{y}/<template>` (`aoiClip.ts::clipTileUrl`): the template inside, or `null` for an address not cut.
const CLIPPED = new RegExp(`^${AOI_CLIP_PROTOCOL}://[^/]+/\\{z\\}/\\{x\\}/\\{y\\}/(.+)$`, 'u');
export const unclippedUrl = (url: string): string | null => CLIPPED.exec(url)?.[1] ?? null;

// The record kept for a layer, or `null` for one that is never kept (J1, §2.1).
export function entryOf(layer: MapLayer, base: string = BASE): StoredEntry | null {
  if (layer.derived === 'preview') return null;
  const look = savedLook(layer);
  const r = look.restore;
  const rebuild =
    look.derived === undefined && !r.focusMode && r.datasetId !== null && r.itemIds.length > 0 && look.overlays.some((o) => o.kind === 'image' && !isKeepableUrl(o.url, base));
  const clipped: number[] = [];
  const overlays = (rebuild ? [] : look.overlays).map((o, place): LayerOverlay => {
    if (o.kind === 'image') return o.clipRings ? { ...o, clipRings: roundCoords(o.clipRings, round(RING_DIGITS)) as [number, number][][] } : o;
    const inner = unclippedUrl(o.tileUrl);
    if (inner === null) return o;
    clipped.push(place);
    return { ...o, tileUrl: inner };
  });
  const aoi = (needsAoi(look) || clipped.length > 0) && look.restore.aoi ? roundGeometry(look.restore.aoi) : null;
  const kept = layerOf({ ...look, overlays, restore: { ...look.restore, aoi } }, base);
  if (!kept) return null;
  const urls = [...kept.overlays.map((o) => (o.kind === 'image' ? o.url : o.tileUrl)), ...Object.values(kept.restore.downloaded).map((d) => d.tileUrl)];
  const selections: (SelectionList & { id: string })[] = [];
  for (const id of new Set(urls.map(selectionIdOfUrl).filter((id): id is string => id !== null))) {
    const list = selectionListOf(id);
    if (list) selections.push({ id, ...list });
  }
  return { layer: kept, ...(selections.length > 0 ? { selections } : {}), ...(clipped.length > 0 ? { clipped } : {}), ...(rebuild ? { rebuild: true as const } : {}) };
}

// The overlays at `clipped` cut again to the layer's AOI; without an AOI they stay whole.
function clippedAgain(layer: MapLayer, clipped: unknown): MapLayer {
  if (!Array.isArray(clipped) || !layer.restore.aoi) return layer;
  const places = new Set(clipped.filter((p): p is number => Number.isInteger(p)));
  if (places.size === 0) return layer;
  const aoi = layer.restore.aoi;
  return { ...layer, overlays: layer.overlays.map((o, place) => (o.kind !== 'image' && places.has(place) ? { ...o, tileUrl: clipTileUrl(o.tileUrl, aoi) } : o)) };
}

const selectionOk = (v: unknown): v is SelectionList & { id: string } =>
  isObject(v) &&
  isText(v.id, 64) &&
  (v.kind === 'mosaic' || v.kind === 'footprints') &&
  isText(v.datasetId, 256) &&
  Array.isArray(v.ids) &&
  v.ids.every((id) => isText(id, 512)) &&
  Array.isArray(v.assets) &&
  v.assets.every((a) => isText(a, 256));

const MAX_AOI_POSITIONS = 20_000;

// A point, polygon or multipolygon of positions on the globe, at most so many of them; `null` where it is none.
function geometryOf(value: unknown): GeoJSON.Geometry | null {
  if (!isObject(value) || !['Point', 'Polygon', 'MultiPolygon'].includes(value.type as string)) return null;
  let count = 0;
  const position = (p: unknown): boolean =>
    Array.isArray(p) && p.length >= 2 && isNumber(p[0]) && isNumber(p[1]) && Math.abs(p[0]) <= 360 && Math.abs(p[1]) <= 90 && ++count <= MAX_AOI_POSITIONS;
  const ring = (r: unknown): boolean => Array.isArray(r) && r.length >= 4 && r.every(position);
  const polygon = (p: unknown): boolean => Array.isArray(p) && p.length >= 1 && p.every(ring);
  const c = value.coordinates;
  const ok = value.type === 'Point' ? position(c) : value.type === 'Polygon' ? polygon(c) : Array.isArray(c) && c.length >= 1 && c.every(polygon);
  return ok ? (roundGeometry({ type: value.type, coordinates: c } as GeoJSON.Geometry)) : null;
}

const DAY = /^(\d{4}-\d{2}-\d{2})?$/u;
const textList = (v: unknown, max: number): v is string[] => Array.isArray(v) && v.length <= 200 && v.every((x) => isText(x, max));

function filtersOf(value: unknown): Record<string, FilterInputs> | null {
  if (!isObject(value)) return null;
  const out: Record<string, FilterInputs> = {};
  for (const [datasetId, inputs] of Object.entries(value)) {
    if (!isText(datasetId, 256) || !isObject(inputs)) return null;
    const fields: FilterInputs = {};
    for (const [property, input] of Object.entries(inputs)) {
      if (!isText(property, 256) || !isObject(input)) return null;
      if (input.kind === 'range' && isText(input.from, 64) && isText(input.to, 64)) fields[property] = { kind: 'range', from: input.from, to: input.to };
      else if (input.kind === 'values' && textList(input.values, 256)) fields[property] = { kind: 'values', values: [...input.values] };
      else return null;
    }
    out[datasetId] = fields;
  }
  return out;
}

// The search kept with the layers, or `null` where there is none or it is malformed (it then goes, the layers stay).
export function searchOf(value: unknown): KeptSearch | null {
  const v = plain(value);
  if (!isObject(v)) return null;
  const aoi = v.aoi === null ? null : geometryOf(v.aoi);
  if (v.aoi !== null && aoi === null) return null;
  const l = v.last;
  if (l === null) return { aoi, last: null };
  if (!isObject(l) || !textList(l.datasetIds, 256) || !isText(l.dateFrom, 10) || !isText(l.dateTo, 10) || !DAY.test(l.dateFrom) || !DAY.test(l.dateTo)) return null;
  const filters = filtersOf(l.filters);
  if (!filters || !isObject(l.within) || !Object.values(l.within).every((b) => typeof b === 'boolean')) return null;
  if (l.evaluate !== 'pass' && l.evaluate !== 'scene') return null;
  return { aoi, last: { datasetIds: [...l.datasetIds], dateFrom: l.dateFrom, dateTo: l.dateTo, filters, within: { ...(l.within as Record<string, boolean>) }, evaluate: l.evaluate } };
}

// The search as it is written: the AOI rounded, nothing else of the page.
export const keptSearchOf = (search: KeptSearch | null): KeptSearch | null =>
  search && (search.aoi || search.last) ? searchOf({ aoi: search.aoi, last: search.last }) : null;

export interface ReadLayers {
  entries: StoredEntry[];
  search: KeptSearch | null;
  // Entries that were there and could not be read (J11).
  dropped: number;
  // A value of a later format: neither read nor overwritten.
  foreign: boolean;
  // A list of another account (§9a, Nachtrag 24.12.2026): dropped, never shown, nothing said of it.
  other: boolean;
}

const NOTHING: ReadLayers = { entries: [], search: null, dropped: 0, foreign: false, other: false };

// `owner`: the tag of the account signed in (`GET /account`), for its key; a list written with another tag is another account's. A list
// written without one (before the tags) is taken as the account's own.
export function readLayers(key: string, now: number, storage: KeptStorage | null = storageOf(), base: string = BASE, owner: string | null = null): ReadLayers {
  let text: string | null = null;
  try {
    text = storage?.getItem(key) ?? null;
  } catch {
    return NOTHING;
  }
  if (text === null) return NOTHING;
  let value: unknown;
  try {
    value = JSON.parse(text);
  } catch {
    return { ...NOTHING, dropped: 1 };
  }
  if (!isObject(value) || !isNumber(value.v)) return { ...NOTHING, dropped: 1 };
  if (value.v > LAYERS_FORMAT) return { ...NOTHING, foreign: true };
  if (value.v !== LAYERS_FORMAT || !Array.isArray(value.layers)) return { ...NOTHING, dropped: 1 };
  if (owner !== null && value.owner !== undefined && value.owner !== owner) return { ...NOTHING, other: true };
  const saved = isText(value.saved, 64) ? Date.parse(value.saved) : NaN;
  if (!Number.isFinite(saved) || now - saved > LAYERS_KEPT_MS) return NOTHING;
  const entries: StoredEntry[] = [];
  let dropped = 0;
  for (const item of value.layers) {
    const layer = isObject(item) ? layerOf(item.layer, base) : null;
    if (!layer || !isObject(item)) {
      dropped += 1;
      continue;
    }
    const selections = Array.isArray(item.selections) ? item.selections.filter(selectionOk) : [];
    const clipped = Array.isArray(item.clipped) ? item.clipped.filter((p): p is number => Number.isInteger(p)) : [];
    const rebuild = item.rebuild === true && layer.derived === undefined && layer.restore.itemIds.length > 0 ? { rebuild: true as const } : {};
    entries.push({ layer: clippedAgain(layer, clipped), ...(selections.length > 0 ? { selections } : {}), ...(clipped.length > 0 ? { clipped } : {}), ...rebuild });
  }
  const search = value.search === undefined ? null : searchOf(value.search);
  return { entries, search, dropped, foreign: false, other: false };
}

const bytes = (text: string): number => new TextEncoder().encode(text).length;

// The value written for these entries, the lowest left out until it fits (J10), and how many were left out.
// `extra`: the owner and the search, kept with the layers; a search too large for the whole is left out.
export function fitted(
  entries: readonly StoredEntry[],
  now: number,
  max = MAX_STORED_BYTES,
  extra: { owner?: string; search?: KeptSearch } = {},
): { text: string | null; left: number } {
  const saved = new Date(now).toISOString();
  let extras: { owner?: string; search?: KeptSearch } = extra;
  if (bytes(JSON.stringify({ v: LAYERS_FORMAT, saved, ...extras, layers: [] })) > max) extras = extra.owner ? { owner: extra.owner } : {};
  const head = bytes(JSON.stringify({ v: LAYERS_FORMAT, saved, ...extras, layers: [] }));
  let size = head;
  const kept: StoredEntry[] = [];
  for (const entry of entries) {
    const more = bytes(JSON.stringify(entry)) + (kept.length > 0 ? 1 : 0);
    if (size + more > max) break;
    size += more;
    kept.push(entry);
  }
  const left = entries.length - kept.length;
  if (kept.length === 0 && !extras.search) return { text: null, left };
  return { text: JSON.stringify({ v: LAYERS_FORMAT, saved, ...extras, layers: kept }), left };
}

// What makes two layers the same at "Sign in" (§9a): the same source, the same scenes, the same look.
export function sameLayerKey(layer: MapLayer): string {
  return JSON.stringify([
    layer.derived ?? 'scenes',
    layer.restore.datasetId,
    layer.mapImage?.entryId ?? layer.vector?.entryId ?? layer.listedRaster?.entryId ?? null,
    layer.result?.jobID ?? null,
    [...layer.restore.itemIds].sort(),
    layer.restore.cropToAoi,
    layer.overlays.map((o) => (o.kind === 'image' ? o.url : (unclippedUrl(o.tileUrl) ?? o.tileUrl))),
    layer.restore.appliedRender,
  ]);
}

// The layers of the account with those of the browser below, each once; a browser layer whose id the account has gets another.
export function mergedEntries(account: readonly StoredEntry[], browser: readonly StoredEntry[]): StoredEntry[] {
  const seen = new Set(account.map((e) => sameLayerKey(e.layer)));
  const ids = new Set(account.map((e) => e.layer.id));
  const out = [...account];
  for (const entry of browser) {
    const key = sameLayerKey(entry.layer);
    if (seen.has(key)) continue;
    seen.add(key);
    let id = entry.layer.id;
    while (ids.has(id)) id = `${id}r`;
    ids.add(id);
    out.push(id === entry.layer.id ? entry : { ...entry, layer: { ...entry.layer, id } });
  }
  return out;
}

// --- the page ---------------------------------------------------------------

export interface LayerKeeperHost {
  layers: () => readonly MapLayer[];
  // Puts the kept layers below those of the page.
  restore: (layers: MapLayer[]) => void;
  // Takes every layer off the page ("Sign out").
  clear: () => void;
  subscribe: (listener: () => void) => () => void;
  notify: (text: string) => void;
  // The layers the last write could not keep, by id; empty when every layer is kept.
  mark: (notKept: Readonly<Record<string, NotKept>>) => void;
  // The AOI and the last search of the page, and their way back after a reload (Otto, 25.12.2026); without them only layers are kept.
  search?: () => KeptSearch | null;
  // Its promise ends with the search it runs again, whose own message would otherwise stand over the one of the layers.
  restoreSearch?: (search: KeptSearch) => Promise<void> | void;
  // The checks of §5 before anything comes back: what the catalog and the list of jobs still know, the quicklooks built again (J9).
  // Gives the entries that stay and how many went. Without it every entry that reads comes back.
  check?: (entries: StoredEntry[]) => Promise<{ entries: StoredEntry[]; dropped: number }>;
}

interface Keeper {
  host: LayerKeeperHost;
  storage: KeptStorage | null;
  key: string | null;
  // The tag of the account its key is bound to; `null` for the browser's key, or where the platform gives none.
  owner: string | null;
  foreign: boolean;
  timer: ReturnType<typeof setTimeout> | null;
  saidFull: boolean;
  saidLeft: boolean;
  unsubscribe: (() => void) | null;
  // What the storage holds of each layer since the last write that went through, by id.
  written: Map<string, string>;
  marked: string;
}

// A write refused for want of room (`QuotaExceededError`, in older engines code 22 or 1014), else a storage that keeps nothing.
const isFull = (error: unknown): boolean =>
  error instanceof DOMException && (error.name === 'QuotaExceededError' || error.name === 'NS_ERROR_DOM_QUOTA_REACHED' || error.code === 22 || error.code === 1014);

function mark(k: Keeper, notKept: Record<string, NotKept>): void {
  const text = JSON.stringify(Object.entries(notKept).sort(([a], [b]) => a.localeCompare(b)));
  if (text === k.marked) return;
  k.marked = text;
  k.host.mark(notKept);
}

let keeper: Keeper | null = null;

// Whether the storage holds what was written.
function writeNow(now: number = Date.now()): boolean {
  const k = keeper;
  if (!k || !k.key || k.foreign) return false;
  const storage = k.storage;
  if (k.timer) {
    clearTimeout(k.timer);
    k.timer = null;
  }
  const entries = k.host.layers().map((l) => entryOf(l)).filter((e): e is StoredEntry => e !== null);
  const search = keptSearchOf(k.host.search?.() ?? null);
  const { text, left } = fitted(entries, now, MAX_STORED_BYTES, { ...(k.owner ? { owner: k.owner } : {}), ...(search ? { search } : {}) });
  const lowest = entries.slice(entries.length - left);
  try {
    if (!storage) throw new Error('no storage');
    if (text === null) storage.removeItem(k.key);
    else storage.setItem(k.key, text);
  } catch (error) {
    if (!k.saidFull) k.host.notify(NOT_KEPT_NOTICE);
    k.saidFull = true;
    // What the storage still holds from before stays kept; every other layer is not.
    const why: NotKept = storage && isFull(error) ? 'full' : 'off';
    mark(k, Object.fromEntries(entries.filter((e) => k.written.get(e.layer.id) !== JSON.stringify(e)).map((e) => [e.layer.id, why])));
    return false;
  }
  k.written = new Map(entries.slice(0, entries.length - left).map((e) => [e.layer.id, JSON.stringify(e)]));
  mark(k, Object.fromEntries(lowest.map((e) => [e.layer.id, 'full' as const])));
  if (left > 0 && !k.saidLeft) {
    k.saidLeft = true;
    k.host.notify(notKeptNotice(left));
  }
  return true;
}

const scheduleWrite = () => {
  const k = keeper;
  if (!k || !k.key || k.foreign || k.timer) return;
  k.timer = setTimeout(flush, WRITE_GAP_MS);
};

const flush = () => {
  writeNow();
};

const removeKey = (storage: KeptStorage | null, key: string) => {
  try {
    storage?.removeItem(key);
  } catch {
    /* a storage that throws keeps nothing anyway */
  }
};

// Once the datasets and the first answer about the account are there: the kept layers and search come back, after the checks of the host,
// and from then on every change is written. `signedIn` takes the browser's layers into the account's key (§9a); `owner` is the tag of
// the account, and a key of another tag is dropped unseen (Nachtrag 24.12.2026). Until the checks are done nothing is written, so that
// a page left meanwhile loses nothing.
let starts = 0;

export async function startKeepingLayers(
  host: LayerKeeperHost,
  signedIn: boolean,
  now: number = Date.now(),
  storage: KeptStorage | null = storageOf(),
  owner: string | null = null,
): Promise<void> {
  stopKeepingLayers();
  const start = ++starts;
  const key = signedIn ? ACCOUNT_LAYERS_KEY : LAYERS_KEY;
  const own = readLayers(key, now, storage, BASE, signedIn ? owner : null);
  if (own.other) removeKey(storage, key);
  let entries = own.entries;
  let search = own.search;
  let dropped = own.dropped;
  let browserTaken = false;
  if (signedIn && !own.foreign) {
    const browser = readLayers(LAYERS_KEY, now, storage);
    if (!browser.foreign) {
      entries = mergedEntries(entries, browser.entries);
      search = search ?? browser.search;
      dropped += browser.dropped;
      browserTaken = true;
    }
  }
  if (host.check && entries.length > 0) {
    const checked = await host.check(entries);
    if (start !== starts) return;
    entries = checked.entries;
    dropped += checked.dropped;
  }
  keeper = {
    host,
    storage,
    key,
    owner: signedIn ? owner : null,
    foreign: own.foreign,
    timer: null,
    saidFull: false,
    saidLeft: false,
    unsubscribe: null,
    written: new Map(own.entries.map((e) => [e.layer.id, JSON.stringify(e)])),
    marked: '[]',
  };
  for (const entry of entries) for (const s of entry.selections ?? []) adoptSelectionList(s.id, s);
  if (entries.length > 0) host.restore(entries.map((e) => e.layer));
  keeper.unsubscribe = host.subscribe(scheduleWrite);
  globalThis.addEventListener?.('pagehide', flush);
  // The browser's layers are in the account's key now (§9a); where that write fails, they stay where they were.
  if (writeNow(now) && browserTaken) removeKey(storage, LAYERS_KEY);
  // Every layer that went, when read or in the checks of §5, is said once, after the search the page runs again (Otto, 26.12.2026).
  if (search) await host.restoreSearch?.(search);
  if (dropped > 0 && start === starts) host.notify(NOT_RESTORED_NOTICE);
}

// "Sign out" and "Delete account": the account's layers go from the browser and from the page; what comes after is kept without an
// account (J5).
export function forgetAccountLayers(storage: KeptStorage | null = storageOf()): void {
  removeKey(storage, ACCOUNT_LAYERS_KEY);
  const k = keeper;
  if (!k || k.key !== ACCOUNT_LAYERS_KEY) return;
  if (k.timer) clearTimeout(k.timer);
  k.timer = null;
  k.key = null;
  k.host.clear();
  k.key = LAYERS_KEY;
  k.owner = null;
  k.written = new Map();
  k.foreign = readLayers(LAYERS_KEY, Date.now(), storage).foreign;
}

export function stopKeepingLayers(): void {
  starts += 1;
  if (!keeper) return;
  if (keeper.timer) clearTimeout(keeper.timer);
  keeper.unsubscribe?.();
  globalThis.removeEventListener?.('pagehide', flush);
  keeper = null;
}

// Writes what is waiting at once (tests, and the page before it leaves).
export const flushKeptLayers = (): void => {
  writeNow();
};
