// The click on a WMS (A13b, `docs/plans/anzeige/a13-wms-klick.md` §7): which layer answers a click, which tile and which pixel of it the source is asked
// about, what the answer of the route is read as, and the one question to the route. The store holds the state (`store.ts`).

import type { AttributeRow } from './featureAttributes';
import type { MapLayer } from './layers';
import { holdsPoint } from './processingOrder';
import { levelAskedAt, TILE_SIZE } from './tileSize';
import { mapImageInfoUrl } from './mapImage';

// The browser asks at the earliest this long after the last click, and never more than one question at a time (A13 §4.3, F6).
export const INFO_MIN_GAP_MS = 500;
// At most so many features of an answer are shown (F4); the route reads no more, and a longer answer is cut here too.
export const INFO_MAX_FEATURES = 5;
const MAX_ROWS = 100;
const MAX_RETRY_S = 60;
const MAX_LEVEL = 24;

// The pixel of a tile the click lies on; `i` is the column and `j` the row counted from the top left, as `GetFeatureInfo` counts them.
export interface InfoPlace {
  z: number;
  x: number;
  y: number;
  i: number;
  j: number;
}

// The tile the source of a map image shows at a click and the pixel in it. The map asks a source of 256-px tiles for level `round(zoom + 1)`
// (`tileSize.ts::levelAskedAt`); above `max_zoom` the picture of that level is stretched, below `min_zoom` nothing is drawn, so the level is held to
// `max_zoom` and there is no place under `min_zoom`.
export function infoPlace(lng: number, lat: number, mapZoom: number, minZoom: number, maxZoom: number): InfoPlace | null {
  if (!Number.isFinite(lng) || !Number.isFinite(lat) || !Number.isFinite(mapZoom)) return null;
  const asked = levelAskedAt(mapZoom, TILE_SIZE);
  if (asked < minZoom) return null;
  const z = Math.max(0, Math.min(asked, maxZoom, MAX_LEVEL));
  const n = 2 ** z;
  // The map may be panned past the antimeridian: the longitude is taken back into the world.
  const wrapped = (((lng + 180) % 360) + 360) % 360;
  const phi = (Math.max(-85.051129, Math.min(85.051129, lat)) * Math.PI) / 180;
  const fx = (wrapped / 360) * n;
  const fy = ((1 - Math.log(Math.tan(phi) + 1 / Math.cos(phi)) / Math.PI) / 2) * n;
  const x = Math.min(n - 1, Math.floor(fx));
  const y = Math.min(n - 1, Math.max(0, Math.floor(fy)));
  const pixel = (fraction: number) => Math.min(TILE_SIZE - 1, Math.max(0, Math.floor(fraction * TILE_SIZE)));
  return { z, x, y, i: pixel(fx - x), j: pixel(fy - y) };
}

// What a click on the map hits: a feature of a vector layer, or the picture of a map image that may be asked.
export type ClickTarget =
  | { kind: 'vector'; layerId: string; properties: Record<string, unknown> }
  | { kind: 'image'; layer: MapLayer; entryId: string; place: InfoPlace };

const holdsLngLat = (bounds: readonly number[], lng: number, lat: number): boolean => {
  const wrapped = ((((lng + 180) % 360) + 360) % 360) - 180;
  return wrapped >= bounds[0] && wrapped <= bounds[2] && lat >= bounds[1] && lat <= bounds[3];
};

// The place a click asks of a layer that is a map image offering the click, or `null`: the layer has no click (the block says `info`, and a block of the
// tier `display_unmodified` never does, A13 F1: `mapImageLayer` leaves it off), the click lies outside the extent of its picture or, where the layer is cut to an AOI, outside the
// AOI, or the map zoom is under the first level of the source.
export function imagePlaceAt(layer: MapLayer, lng: number, lat: number, mapZoom: number): InfoPlace | null {
  const image = layer.mapImage;
  const overlay = layer.overlays[0];
  if (!image?.info || overlay?.kind !== 'raster') return null;
  if (!holdsLngLat(overlay.bounds, lng, lat)) return null;
  const aoi = layer.restore.aoi;
  if (layer.restore.cropToAoi && aoi && !holdsPoint(aoi, { type: 'Point', coordinates: [lng, lat] })) return null;
  return infoPlace(lng, lat, mapZoom, overlay.minZoom, overlay.maxZoom);
}

// The layer that answers a click: the topmost one that is shown and hits (A13 §7.1, F5). `stack` is the layers from the top down, the
// temporary pictures of the search first; `vector` is the topmost feature of a vector layer under the click. A layer that does not hit gives the click to
// the next one down; a layer that hits is the only one asked, whatever it answers.
export function clickTargetOf(
  stack: readonly MapLayer[],
  vector: { layerId: string; properties: Record<string, unknown> } | null,
  lng: number,
  lat: number,
  mapZoom: number,
): ClickTarget | null {
  for (const layer of stack) {
    if (!layer.visible) continue;
    if (layer.derived === 'vector') {
      if (vector?.layerId === layer.id) return { kind: 'vector', ...vector };
      continue;
    }
    const place = layer.mapImage ? imagePlaceAt(layer, lng, lat, mapZoom) : null;
    if (place && layer.mapImage) return { kind: 'image', layer, entryId: layer.mapImage.entryId, place };
  }
  return null;
}

// --- The answer ---

// One feature of an answer: the name of its layer where the source gave one, and its rows as text.
export interface InfoFeature {
  layer: string | null;
  rows: AttributeRow[];
}

// What a question to the route came to. `busy` is `429` (`retryAfter` seconds), `gone` is `404` or `410`, `refused` is `502` (the source gave no
// attributes; the route names no reason, A13 §17.1, so none is told apart), `unavailable` is every other failure: another status, a network that failed,
// an answer that is no JSON of the shape (F17).
export type InfoAnswer =
  | { kind: 'features'; features: InfoFeature[] }
  | { kind: 'empty' }
  | { kind: 'busy'; retryAfter: number }
  | { kind: 'gone' }
  | { kind: 'refused' }
  | { kind: 'unavailable' };

const isRecord = (value: unknown): value is Record<string, unknown> => typeof value === 'object' && value !== null && !Array.isArray(value);

// The seconds a `Retry-After` header names, at least 1 and at most a minute; 1 where it names none.
export function retryAfterOf(header: string | null | undefined): number {
  const seconds = Number(header?.trim());
  return Number.isFinite(seconds) && header?.trim() !== '' ? Math.min(MAX_RETRY_S, Math.max(1, Math.ceil(seconds))) : 1;
}

// The features of a `200`: the body of the route (`{features: [{layer?, rows: [{name, value}]}]}`) read strictly, text only, so many as are shown. A body
// of another shape is `unavailable`; a source that found nothing (`features: []`) is `empty`, and so is a feature without a row.
export function infoAnswerOf(body: unknown): InfoAnswer {
  if (!isRecord(body) || !Array.isArray(body.features)) return { kind: 'unavailable' };
  const features: InfoFeature[] = [];
  for (const item of body.features.slice(0, INFO_MAX_FEATURES)) {
    if (!isRecord(item) || !Array.isArray(item.rows)) return { kind: 'unavailable' };
    const rows = item.rows.slice(0, MAX_ROWS).flatMap((row): AttributeRow[] =>
      isRecord(row) && typeof row.name === 'string' && typeof row.value === 'string' ? [{ name: row.name, value: row.value }] : [],
    );
    if (rows.length > 0) features.push({ layer: typeof item.layer === 'string' && item.layer.trim() !== '' ? item.layer : null, rows });
  }
  return features.length > 0 ? { kind: 'features', features } : { kind: 'empty' };
}

// The answer of the route by its status; `body` is read only for `200`.
export function infoAnswerOfStatus(status: number, retryAfter: string | null | undefined, body: () => Promise<unknown>): Promise<InfoAnswer> | InfoAnswer {
  if (status === 204) return { kind: 'empty' };
  if (status === 429) return { kind: 'busy', retryAfter: retryAfterOf(retryAfter) };
  if (status === 404 || status === 410) return { kind: 'gone' };
  if (status === 502) return { kind: 'refused' };
  if (status !== 200) return { kind: 'unavailable' };
  return body().then(infoAnswerOf, (): InfoAnswer => ({ kind: 'unavailable' }));
}

// The attributes of a map image at a place (A13, `GET /listed/{id}/info/{z}/{x}/{y}/{i}/{j}`). A network that failed is `unavailable`; an aborted question
// throws, as `fetch` does, and is the caller's to drop. Nothing here is logged: the place of a click is the user's.
export async function fetchMapImageInfo(entryId: string, place: InfoPlace, signal?: AbortSignal): Promise<InfoAnswer> {
  let res: Response;
  try {
    res = await fetch(mapImageInfoUrl(entryId, place), { signal });
  } catch (error) {
    if (signal?.aborted) throw error;
    return { kind: 'unavailable' };
  }
  return infoAnswerOfStatus(res.status, res.headers?.get('Retry-After'), () => res.json());
}
