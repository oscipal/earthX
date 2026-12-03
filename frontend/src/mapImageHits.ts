// The hits of "WMS" in "Search results" (A12b, A12e §10d, `docs/plans/anzeige/a12-anzeige-in-der-suche.md` §5): the listed entries with a map image
// that lie in the AOI, from the Collection Search with `display`. Pure functions only; the store holds the state, `mapImagesSearch.ts` asks.

import { listedSourceOf, NONE, temporalExtentText } from './catalogue';
import { mapImageOf } from './mapImage';
import type { Bbox, Collection, EarthxDisplay } from './types';

// The name of the entry in "Search and area" and of the section in "Search results".
export const MAP_IMAGES_TITLE = 'WMS';
// The id the section has in the switcher of the sections; no dataset has it.
export const MAP_IMAGES_SECTION_ID = 'earthx:map-images';

export type MapImagesOrder = 'fit' | 'title';

// The tooltip of a row whose entry has no time extent; the Collection Search keeps such an entry under any period.
export const NO_PERIOD_TIP = 'No time extent: shown for any period';

export const ORDER_HEAD: Record<MapImagesOrder, string> = { fit: 'WMS by fit', title: 'WMS by title' };
// Behind the (i) of the head: what the order is.
export const ORDER_TIP: Record<MapImagesOrder, string> = {
  fit: 'The overlap of the extent of the image with the AOI, as a share of the larger of the two',
  title: 'More matches than can be ranked by fit',
};

export interface MapImageHit {
  id: string;
  title: string;
  publisher: string;
  // "2019-01-01 – 2023-12-31", or empty where the entry has no time extent.
  period: string;
  // The tier of the block (`earthx:display.tier`); `display_unmodified` is a map image that is never cut (K5).
  tier: string | null;
  // The extent of the block, outlined on the map while the row is chosen; `null` where the block names none.
  bounds: Bbox | null;
  // Whether the block has a legend (`earthx:display.legend`); a row without one is marked "No legend" (A12e, E4).
  legend: boolean;
  // The link "Source" at the end of the row (A12e, E5): `https` only, else `null` and the place stays empty.
  source: string | null;
  collection: Collection;
}

function boundsOf(display: EarthxDisplay): Bbox | null {
  const b = display.bounds;
  if (!Array.isArray(b) || b.length !== 4 || !b.every((v) => typeof v === 'number' && Number.isFinite(v))) return null;
  return [b[0], b[1], b[2], b[3]];
}

// The row of an entry, or `null` for one that has no map image to show (the API only answers such entries, but a row is never made of
// anything else).
export function hitOf(collection: Collection): MapImageHit | null {
  const display = mapImageOf(collection);
  if (!display) return null;
  const period = temporalExtentText(collection);
  return {
    id: collection.id,
    title: collection.title?.trim() || collection.id,
    publisher: collection['earthx:listing']?.publisher?.trim() ?? '',
    period: period === NONE ? '' : period,
    tier: display.tier ?? null,
    bounds: boundsOf(display),
    legend: display.legend === true,
    source: listedSourceOf(collection),
    collection,
  };
}

// The hits of a page of entries, in their order; entries without a map image are left out.
export function hitsOf(collections: readonly Collection[]): MapImageHit[] {
  return collections.flatMap((c) => hitOf(c) ?? []);
}

// The outline of a row on the map: the extent of its block as a polygon. An extent across the antimeridian (west > east) is drawn in two
// parts so that it does not wrap the world the long way round.
export function outlineOf(bounds: Bbox): GeoJSON.Geometry {
  const [west, south, east, north] = bounds;
  const ring = (w: number, e: number): GeoJSON.Position[] => [
    [w, south],
    [e, south],
    [e, north],
    [w, north],
    [w, south],
  ];
  return west > east
    ? { type: 'MultiPolygon', coordinates: [[ring(west, 180)], [ring(-180, east)]] }
    : { type: 'Polygon', coordinates: [ring(west, east)] };
}

// The outlines of the chosen rows, one feature each, for the map.
export function outlinesOf(hits: readonly MapImageHit[], chosen: readonly string[]): GeoJSON.FeatureCollection {
  const ids = new Set(chosen);
  return {
    type: 'FeatureCollection',
    features: hits.flatMap((hit) =>
      ids.has(hit.id) && hit.bounds ? [{ type: 'Feature' as const, properties: { id: hit.id }, geometry: outlineOf(hit.bounds) }] : [],
    ),
  };
}

// Rows on a page of the list: as many as the section holds without scrolling (`datasetPages.ts::rowsThatFit`), at least one.
export const START_ROWS = 6;

export interface PageView {
  // The page shown, within the pages the list has.
  page: number;
  pages: number;
  rows: MapImageHit[];
  // Whether the page asked for lies past what is loaded and the source still has more: the caller asks for the next batch.
  needsMore: boolean;
}

// The page of the loaded hits. `more` says that the source has hits beyond those loaded; with an exact `matched` the pages are those of that
// number (the last page is the last that can be reached), else the loaded pages plus the one the next batch brings.
export function pageOfHits(hits: readonly MapImageHit[], page: number, pageSize: number, more: boolean, matched: number | null): PageView {
  const size = Math.max(1, pageSize);
  const loaded = Math.max(1, Math.ceil(hits.length / size));
  // Without more to load the pages are those of the hits there are, whatever the count said (entries without a map image are left out, doubles go).
  const total = !more ? loaded : matched !== null ? Math.max(loaded, Math.ceil(matched / size)) : loaded + 1;
  const shown = Math.min(Math.max(0, page), total - 1);
  const start = shown * size;
  return {
    page: shown,
    pages: total,
    rows: hits.slice(start, start + size),
    // The page is not full while the source has more, or lies past the loaded hits.
    needsMore: more && hits.length < start + size,
  };
}

// What the store holds of the search for WMS.
export interface MapImagesState {
  // `idle`: no search yet or the results are gone; `loading`: the first batch is on its way; `ready`: hits (possibly none); `error`: the
  // first batch failed (`error` says why, "Retry" asks again).
  phase: 'idle' | 'loading' | 'ready' | 'error';
  hits: MapImageHit[];
  // The token of the next batch, `null` at the end.
  next: string | null;
  // The number of matches where the API counts them (up to 10 000).
  matched: number | null;
  order: MapImagesOrder | null;
  error: string | null;
  // A later batch is on its way.
  loadingMore: boolean;
  // The AOI the search was made for: what the view and the layers of the chosen rows are cut to, whatever the panel holds later.
  aoi: GeoJSON.Geometry | null;
  // The place in the list of the first row of the page shown: a change of the number of rows a page holds keeps the row at the top where it was.
  first: number;
  // Why a later batch could not be loaded (the first one has `error`): the list says so with "Retry" where a page lies past what is loaded.
  loadError: string | null;
}

export const NO_MAP_IMAGES: MapImagesState = {
  phase: 'idle',
  hits: [],
  next: null,
  matched: null,
  order: null,
  error: null,
  loadingMore: false,
  aoi: null,
  first: 0,
  loadError: null,
};

// Whether the section has anything to show: hits, an empty answer, or the error of the first batch. Not before the search, not while the first
// batch is on its way (the panel opens with the answer).
export const hasMapImagesResults = (state: Pick<MapImagesState, 'phase'>): boolean => state.phase === 'ready' || state.phase === 'error';

// Up to here the API counts the hits exactly (`MAX_COUNTED` of `collection_search.py`); above it `numberMatched` is left out.
export const COUNTED_UP_TO = 10_000;

// The number of hits for the head of the section: exact where the API counts them, "10,000+" above that, else those loaded.
export function mapImagesCountText(state: Pick<MapImagesState, 'hits' | 'matched' | 'next'>, format: (n: number) => string): string {
  if (state.matched !== null) return format(Math.max(state.hits.length, state.matched));
  return state.next !== null ? `${format(COUNTED_UP_TO)}+` : format(state.hits.length);
}
