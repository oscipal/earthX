// The search for WMS (A12b, A12e): the Collection Search with `display` (A12a), asked beside the search of the datasets. One generation counter
// drops an answer that arrives after the results were taken away or a new search began.

import { fetchMapImages, type MapImagesQuery } from './api';
import { searchArea } from './geoUtils';
import { hitsOf, NO_MAP_IMAGES, type MapImageHit, type MapImagesState } from './mapImageHits';
import type { AppState } from './store';

// The entries asked for at a time. The list shows a page of a few rows; the next batch is asked for when the page lies past what is loaded.
export const BATCH = 100;

let generation = 0;
// What the pages after the first are asked with: the area and period of the search that is on screen.
let asked: Omit<MapImagesQuery, 'limit' | 'token'> | null = null;
let askedAoi: GeoJSON.Geometry | null = null;

// The state after the results went (and a late answer of an earlier search with them).
export function dropMapImages(): MapImagesState {
  generation += 1;
  asked = null;
  askedAoi = null;
  return NO_MAP_IMAGES;
}

type SetState = (partial: Partial<AppState>) => void;
type GetState = () => AppState;

const messageOf = (e: unknown): string => (e instanceof Error ? e.message : 'unknown error');

function appended(old: readonly MapImageHit[], more: readonly MapImageHit[]): MapImageHit[] {
  const known = new Set(old.map((hit) => hit.id));
  return [...old, ...more.filter((hit) => !known.has(hit.id))];
}

// The first batch for `question`, with a new generation.
async function firstBatch(
  set: SetState,
  get: GetState,
  question: Omit<MapImagesQuery, 'limit' | 'token'>,
  aoi: GeoJSON.Geometry | null,
  again = false,
): Promise<void> {
  const gen = (generation += 1);
  asked = question;
  askedAoi = aoi;
  // "Retry" keeps the section where it is while it asks, so that the panel does not go and come back.
  if (again) set({ mapImages: { ...get().mapImages, loadingMore: true } });
  else set({ mapImages: { ...NO_MAP_IMAGES, phase: 'loading' }, selectedMapImageIds: [] });
  // The panel of the results opens with the answer, as it does for scenes; a panel the user went to meanwhile stays.
  const opened = (): Partial<AppState> => ((get().dock ?? 'controls') === 'controls' ? { dock: 'results' } : {});
  try {
    const page = await fetchMapImages({ ...question, limit: BATCH });
    if (gen !== generation) return;
    set({
      mapImages: { ...NO_MAP_IMAGES, phase: 'ready', hits: hitsOf(page.collections), next: page.next, matched: page.matched, order: page.order, aoi },
      ...opened(),
    });
  } catch (e) {
    if (gen !== generation) return;
    set({ mapImages: { ...NO_MAP_IMAGES, phase: 'error', error: `Could not load WMS: ${messageOf(e)}` }, ...opened() });
  }
}

// The first batch, for the area and dates of the search panel. With the tile "WMS" ticked all WMS are asked for (the single ones are in them);
// else only the single WMS ticked, by `ids` (A12e, F6).
export function searchMapImages(set: SetState, get: GetState): Promise<void> {
  const { aoi, dateFrom, dateTo, mapImagesPicked, wmsPickedIds } = get();
  const area = searchArea(aoi);
  const datetime = dateFrom || dateTo ? `${dateFrom ? `${dateFrom}T00:00:00Z` : '..'}/${dateTo ? `${dateTo}T23:59:59Z` : '..'}` : undefined;
  return firstBatch(
    set,
    get,
    {
      ...(area.intersects ? { intersects: area.intersects } : area.bbox ? { bbox: area.bbox } : {}),
      ...(datetime ? { datetime } : {}),
      ...(!mapImagesPicked && wmsPickedIds.length > 0 ? { ids: [...wmsPickedIds] } : {}),
    },
    aoi,
  );
}

// "Retry" of the section: the same question once more, not the one the panel holds now.
export function retryMapImages(set: SetState, get: GetState): Promise<void> {
  return asked ? firstBatch(set, get, asked, askedAoi, true) : Promise.resolve();
}

// The next batch, once the page asked for lies past what is loaded. A failure keeps what is there and the token, and says why in `loadError`; "Retry"
// asks again with the same token.
export async function loadMoreMapImages(set: SetState, get: GetState): Promise<void> {
  const state = get().mapImages;
  if (state.phase !== 'ready' || !state.next || state.loadingMore || !asked) return;
  const gen = generation;
  const token = state.next;
  set({ mapImages: { ...state, loadingMore: true, loadError: null } });
  try {
    const page = await fetchMapImages({ ...asked, limit: BATCH, token });
    if (gen !== generation) return;
    const now = get().mapImages;
    set({ mapImages: { ...now, hits: appended(now.hits, hitsOf(page.collections)), next: page.next, loadingMore: false } });
  } catch (e) {
    if (gen !== generation) return;
    set({ mapImages: { ...get().mapImages, loadingMore: false, loadError: `Could not load more WMS: ${messageOf(e)}` } });
  }
}
