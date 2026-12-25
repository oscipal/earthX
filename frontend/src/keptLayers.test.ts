// @vitest-environment jsdom
// The layers kept across a reload, tied to the store of the page (M6-39): they come back below those on the page, a vector layer asks for
// its style again, and "Sign out" takes them off the page. Synthetic layers only.

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { useAccountStore } from './accountStore';
import { keepLayersOfPage, keepsAccountLayers } from './keptLayers';
import type { MapLayer } from './layers';
import { ACCOUNT_LAYERS_KEY, flushKeptLayers, forgetAccountLayers, LAYERS_KEY, stopKeepingLayers } from './layerStore';
import { resetJobs, useProcessingStore } from './processingStore';
import { useAppStore } from './store';

const INITIAL = useAppStore.getState();
const ACCOUNT = useAccountStore.getState();

const restore: MapLayer['restore'] = {
  focusMode: false,
  downloaded: {},
  appliedRender: {},
  activeGroupIndex: 0,
  selectedIds: [],
  itemIds: [],
  groupItemIds: [],
  aoi: null,
  cropToAoi: false,
  datasetId: null,
};

const vectorLayer: MapLayer = {
  id: 'V1',
  name: 'Roads',
  visible: true,
  opacity: 1,
  derived: 'vector',
  overlays: [{ kind: 'vector', tileUrl: '/listed/e2/tiles/{z}/{x}/{y}', bounds: [8, 47, 9, 48], minZoom: 0, maxZoom: 14, style: null }],
  vector: { entryId: 'e2', legend: false },
  restore,
};

const keep = (key: string, layers: MapLayer[]) =>
  window.localStorage.setItem(key, JSON.stringify({ v: 1, saved: new Date().toISOString(), layers: layers.map((layer) => ({ layer })) }));

let fetcher: ReturnType<typeof vi.fn>;
beforeEach(() => {
  useAppStore.setState(INITIAL, true);
  useAccountStore.setState(ACCOUNT, true);
  window.localStorage.clear();
  // The catalog has the entry `e2`; everything else (its style) answers 404.
  fetcher = vi.fn(async (url: string) => (String(url).endsWith('/stac/collections/e2') ? Response.json({ id: 'e2' }) : new Response(null, { status: 404 })));
  vi.stubGlobal('fetch', fetcher);
  resetJobs();
  useProcessingStore.getState().setJobSource('off');
});
afterEach(() => {
  stopKeepingLayers();
  vi.unstubAllGlobals();
});

describe('keepLayersOfPage', () => {
  it('puts the kept layers below those on the page and asks for the style of a vector layer', async () => {
    const pinned = { ...vectorLayer, id: 'N1', name: 'New' };
    useAppStore.setState({ layers: [pinned] });
    keep(LAYERS_KEY, [vectorLayer]);
    await keepLayersOfPage(false);
    expect(useAppStore.getState().layers.map((l) => l.id)).toEqual(['N1', 'V1']);
    await vi.waitFor(() => expect(fetcher.mock.calls.map(([url]) => String(url)).filter((url) => !url.endsWith('/stac/collections/e2'))).not.toEqual([]));
  });

  it('does not bring back a layer the page has already', async () => {
    useAppStore.setState({ layers: [vectorLayer] });
    keep(LAYERS_KEY, [vectorLayer]);
    await keepLayersOfPage(false);
    expect(useAppStore.getState().layers).toHaveLength(1);
  });

  it('"Sign out" takes the layers of the account off the page', async () => {
    keep(ACCOUNT_LAYERS_KEY, [vectorLayer]);
    await keepLayersOfPage(true);
    expect(useAppStore.getState().layers).toHaveLength(1);
    forgetAccountLayers();
    expect(useAppStore.getState().layers).toEqual([]);
    expect(window.localStorage.getItem(ACCOUNT_LAYERS_KEY)).toBeNull();
  });

  it('says in the status line when kept layers could not be read', async () => {
    window.localStorage.setItem(LAYERS_KEY, '{oops');
    await keepLayersOfPage(false);
    expect(useAppStore.getState().notice).toBe('Some layers could not be restored.');
  });
});

// Teil A of the browser steps (plan §10.4) failed in a stack without accounts: the layers must be kept whatever `/account` answers.
describe('without a signed-in account', () => {
  it.each([
    ['404, no accounts', () => new Response(null, { status: 404 }), 'off'],
    ['401, signed out', () => new Response(null, { status: 401 }), 'signedOut'],
    ['503', () => new Response(null, { status: 503 }), 'unknown'],
    ['a failed request', () => Promise.reject(new TypeError('offline')), 'unknown'],
  ])('after %s the answer is in and the layers go to the browser key at once', async (_what, reply, state) => {
    fetcher.mockImplementation(async (url: string) => (String(url).endsWith('/account') ? reply() : new Response(null, { status: 404 })));
    await useAccountStore.getState().refresh();
    const account = useAccountStore.getState();
    expect(account.settled).toBe(true);
    expect(account.state).toBe(state);
    expect(keepsAccountLayers(account.state)).toBe(false);
    keepLayersOfPage(keepsAccountLayers(account.state));
    useAppStore.setState({ layers: [vectorLayer] });
    flushKeptLayers();
    expect(JSON.parse(window.localStorage.getItem(LAYERS_KEY) ?? 'null')?.layers?.[0]?.layer?.id).toBe('V1');
    expect(window.localStorage.getItem(ACCOUNT_LAYERS_KEY)).toBeNull();
  });

  it('keeps the key of the account only while signed in', () => {
    expect(keepsAccountLayers('signedIn')).toBe(true);
  });
});


// Plan §5 (PR 2): what the catalog and the list of jobs no longer know does not come back; nothing is shown before the checks.
describe('the checks before the kept layers come back', () => {
  const optical = {
    id: 'optical', title: 'Optical', 'earthx:license_flags': { tier: 'processing' }, 'earthx:format': 'cog',
    'earthx:capabilities': { roi: true, time_range: true, band_math: true, interpolation: true, ml_processing: true, quad_pol: false, single_coverage_product: false },
    'earthx:default_render': { title: 'Red', assets: ['data'], rescale: [[0, 3000]], colormap_name: null, expression: null, resampling: 'nearest' },
    'earthx:viewer': { group_by: ['datetime'], min_zoom: 0, max_zoom: 14, browse: 'quicklook', quicklook_nodata_max: null, results_group_by: ['datetime'] },
  };
  const scenes = (id: string, datasetId: string, over: Partial<MapLayer> = {}): MapLayer => ({
    id, name: id, visible: true, opacity: 1,
    overlays: [{ kind: 'raster', tileUrl: `/collections/${datasetId}/items/a/tiles/WebMercatorQuad/{z}/{x}/{y}`, bounds: [8, 47, 9, 48], minZoom: 0, maxZoom: 14 }],
    restore: { ...restore, focusMode: true, itemIds: ['a'], datasetId },
    ...over,
  });
  const resultOf = (id: string, jobID: string): MapLayer => ({
    ...scenes(id, 'optical'), derived: 'result',
    result: { jobID, expires: '2099-01-01T00:00:00Z', gsd: 10, resampled: null, expired: false, dataType: 'float32', stats: null } as never,
  });
  const ids = () => useAppStore.getState().layers.map((l) => l.id);

  beforeEach(async () => {
    const { datasetsFrom } = await import('./datasets');
    useAppStore.setState({ datasets: datasetsFrom([optical] as never) });
  });

  it('drops a layer of a dataset the catalog no longer lists, and says so (J7)', async () => {
    keep(LAYERS_KEY, [scenes('S1', 'optical'), scenes('S2', 'retired')]);
    await keepLayersOfPage(false);
    expect(ids()).toEqual(['S1']);
    expect(useAppStore.getState().notice).toBe('Some layers could not be restored.');
    expect(JSON.parse(window.localStorage.getItem(LAYERS_KEY)!).layers.map((e: { layer: MapLayer }) => e.layer.id)).toEqual(['S1']);
  });

  it('keeps every layer where the catalog did not answer', async () => {
    useAppStore.setState({ datasets: [] });
    keep(LAYERS_KEY, [scenes('S2', 'retired')]);
    await keepLayersOfPage(false);
    expect(ids()).toEqual(['S2']);
  });

  it('drops a listed entry the catalog answers 404 for, and keeps one it cannot ask', async () => {
    const gone = { ...vectorLayer, id: 'V2', vector: { entryId: 'e9', legend: false } };
    const unknown = { ...vectorLayer, id: 'V3', vector: { entryId: 'e5', legend: false } };
    fetcher.mockImplementation(async (url: string) => {
      const u = String(url);
      if (u.endsWith('/stac/collections/e2')) return Response.json({ id: 'e2' });
      if (u.endsWith('/stac/collections/e5')) return new Response(null, { status: 503 });
      return new Response(null, { status: 404 });
    });
    keep(LAYERS_KEY, [vectorLayer, gone, unknown]);
    await keepLayersOfPage(false);
    expect(ids()).toEqual(['V1', 'V3']);
  });

  it('drops a result of a job the list does not know, after the list is in (J8)', async () => {
    resetJobs();
    keep(LAYERS_KEY, [resultOf('R1', 'job-known'), resultOf('R2', 'job-unknown')]);
    const started = keepLayersOfPage(false);
    await Promise.resolve();
    // Nothing comes back before the list of jobs.
    expect(ids()).toEqual([]);
    useProcessingStore.setState({ jobs: [{ jobID: 'job-known' } as never] });
    useProcessingStore.getState().setJobSource('off');
    useProcessingStore.setState({ jobs: [{ jobID: 'job-known' } as never] });
    await started;
    expect(ids()).toEqual(['R1']);
  });

  it('builds a layer of quicklooks again from its scene, without the signed address (J9)', async () => {
    const signed = 'https://source.example/a.png?X-Amz-Signature=abc';
    const fresh = 'https://source.example/a.png?X-Amz-Signature=def';
    const quicklook: MapLayer = {
      ...scenes('Q1', 'optical'),
      overlays: [{ kind: 'image', url: signed, coords: [[8, 48], [9, 48], [9, 47], [8, 47]], nodataMax: null }],
      restore: { ...restore, focusMode: false, itemIds: ['a'], datasetId: 'optical' },
    };
    useAppStore.setState({ layers: [quicklook] });
    await keepLayersOfPage(false);
    const text = window.localStorage.getItem(LAYERS_KEY)!;
    expect(text).not.toContain('Signature');
    expect(JSON.parse(text).layers[0].rebuild).toBe(true);
    stopKeepingLayers();
    useAppStore.setState({ layers: [] });
    const item = {
      type: 'Feature', id: 'a', collection: 'optical', bbox: [8, 47, 9, 48],
      geometry: { type: 'Polygon', coordinates: [[[8, 47], [9, 47], [9, 48], [8, 48], [8, 47]]] },
      properties: { datetime: '2026-07-03T10:00:00Z', 'proj:code': 'EPSG:4326' }, links: [],
      assets: {
        thumbnail: { href: fresh, type: 'image/png', roles: ['thumbnail'] },
        data: { href: 'https://source.example/a.tif', type: 'image/tiff; application=geotiff', roles: ['data'], 'proj:shape': [100, 100], 'proj:transform': [0.01, 0, 8, 0, -0.01, 48] },
      },
    };
    fetcher.mockImplementation(async (url: string) => (String(url).endsWith('/stac/collections/optical/items/a') ? Response.json(item) : new Response(null, { status: 404 })));
    await keepLayersOfPage(false);
    const back = useAppStore.getState().layers;
    expect(back.map((l) => l.id)).toEqual(['Q1']);
    expect(back[0].overlays).toEqual([expect.objectContaining({ kind: 'image', url: fresh })]);
    expect(window.localStorage.getItem(LAYERS_KEY)).not.toContain('Signature');
  });

  it('drops a layer of quicklooks whose scene is gone', async () => {
    window.localStorage.setItem(LAYERS_KEY, JSON.stringify({
      v: 1, saved: new Date().toISOString(),
      layers: [{ layer: { ...scenes('Q2', 'optical'), overlays: [], restore: { ...restore, focusMode: false, itemIds: ['gone'], datasetId: 'optical' } }, rebuild: true }],
    }));
    await keepLayersOfPage(false);
    expect(ids()).toEqual([]);
    expect(useAppStore.getState().notice).toBe('Some layers could not be restored.');
  });
});

// §9a, Nachtrag 24.12.2026: the key of the account is bound to its tag; another account's list is dropped unseen.
describe('the tag of the account', () => {
  const TAG = 'a'.repeat(32);
  const OTHER = 'b'.repeat(32);

  it('writes the tag with the layers and reads them back for the same account', async () => {
    useAppStore.setState({ layers: [vectorLayer] });
    await keepLayersOfPage(true, TAG);
    expect(JSON.parse(window.localStorage.getItem(ACCOUNT_LAYERS_KEY)!).owner).toBe(TAG);
    stopKeepingLayers();
    useAppStore.setState({ layers: [] });
    await keepLayersOfPage(true, TAG);
    expect(useAppStore.getState().layers.map((l) => l.id)).toEqual(['V1']);
  });

  it('drops the list of another account, says nothing and keeps nothing of it', async () => {
    useAppStore.setState({ layers: [vectorLayer] });
    await keepLayersOfPage(true, OTHER);
    stopKeepingLayers();
    useAppStore.setState({ layers: [], notice: null });
    await keepLayersOfPage(true, TAG);
    expect(useAppStore.getState().layers).toEqual([]);
    expect(useAppStore.getState().notice).toBeNull();
    expect(window.localStorage.getItem(ACCOUNT_LAYERS_KEY)).toBeNull();
  });

  it('takes a list written before the tags as the account\'s own, and binds it', async () => {
    keep(ACCOUNT_LAYERS_KEY, [vectorLayer]);
    await keepLayersOfPage(true, TAG);
    expect(useAppStore.getState().layers.map((l) => l.id)).toEqual(['V1']);
    expect(JSON.parse(window.localStorage.getItem(ACCOUNT_LAYERS_KEY)!).owner).toBe(TAG);
  });
});

// Otto, 25.12.2026 (change of J2 and J13): the AOI and the parameters of the last search are kept, and the search runs again after the
// reload; never its results.
describe('the AOI and the last search', () => {
  const AOI: GeoJSON.Polygon = { type: 'Polygon', coordinates: [[[8.1234567891, 47.1], [8.5, 47.1], [8.5, 47.5], [8.1234567891, 47.1]]] };
  const optical = {
    id: 'optical', title: 'Optical', 'earthx:format': 'cog', 'earthx:license_flags': { tier: 'processing' },
    'earthx:capabilities': { roi: true, time_range: true, band_math: true, interpolation: true, ml_processing: true, quad_pol: false, single_coverage_product: false },
    'earthx:viewer': { group_by: ['datetime'], min_zoom: 0, max_zoom: 14, browse: 'quicklook', quicklook_nodata_max: null, results_group_by: ['datetime'] },
    'earthx:default_render': { title: 'Red', assets: ['data'], rescale: [[0, 3000]], colormap_name: null, expression: null, resampling: 'nearest' },
  };
  const LAST = {
    datasetIds: ['optical'], dateFrom: '2026-07-01', dateTo: '2026-07-31',
    filters: { optical: { 'eo:cloud_cover': { kind: 'range' as const, from: '0', to: '20' } } }, within: { optical: true }, evaluate: 'scene' as const,
  };
  const searches = () => fetcher.mock.calls.filter(([url, init]) => String(url).includes('/search') && (init as RequestInit | undefined)?.method === 'POST');

  beforeEach(async () => {
    const { datasetsFrom } = await import('./datasets');
    useAppStore.setState({ datasets: datasetsFrom([optical] as never), addedDatasetIds: ['optical'] });
  });

  it('keeps the AOI rounded and the last search, nothing of its results', async () => {
    await keepLayersOfPage(false);
    useAppStore.setState({ aoi: AOI, lastSearch: LAST, sections: [{ datasetId: 'optical', items: [{ id: 'secret-scene' }], groups: [] }] as never });
    flushKeptLayers();
    const kept = JSON.parse(window.localStorage.getItem(LAYERS_KEY)!);
    expect(kept.layers).toEqual([]);
    expect(kept.search.aoi.coordinates[0][0]).toEqual([8.123457, 47.1]);
    expect(kept.search.last).toEqual(LAST);
    expect(JSON.stringify(kept)).not.toContain('secret-scene');
  });

  it('brings the AOI back and runs the search again with its parameters', async () => {
    window.localStorage.setItem(LAYERS_KEY, JSON.stringify({ v: 1, saved: new Date().toISOString(), layers: [], search: { aoi: AOI, last: LAST } }));
    await keepLayersOfPage(false);
    const s = useAppStore.getState();
    expect(s.aoi).toEqual({ type: 'Polygon', coordinates: [[[8.123457, 47.1], [8.5, 47.1], [8.5, 47.5], [8.123457, 47.1]]] });
    expect([s.selectedDatasetIds, s.dateFrom, s.dateTo, s.searchEvaluate]).toEqual([['optical'], '2026-07-01', '2026-07-31', 'scene']);
    expect(s.searchFilters.optical).toEqual(LAST.filters.optical);
    expect(s.searchWithin.optical).toBe(true);
    await vi.waitFor(() => expect(searches()).toHaveLength(1));
    expect(JSON.parse(String((searches()[0][1] as RequestInit).body)).collections).toEqual(['optical']);
  });

  it('keeps the AOI of the page and runs nothing where the page searched or a dataset is gone', async () => {
    const mine: GeoJSON.Point = { type: 'Point', coordinates: [1, 2] };
    useAppStore.setState({ aoi: mine });
    window.localStorage.setItem(LAYERS_KEY, JSON.stringify({ v: 1, saved: new Date().toISOString(), layers: [], search: { aoi: AOI, last: { ...LAST, datasetIds: ['retired'] } } }));
    await keepLayersOfPage(false);
    expect(useAppStore.getState().aoi).toBe(mine);
    expect(useAppStore.getState().selectedDatasetIds).toEqual([]);
    expect(searches()).toEqual([]);
  });

  it('forgets the last search with its results', async () => {
    useAppStore.setState({ lastSearch: LAST });
    useAppStore.getState().clearSearchResults();
    expect(useAppStore.getState().lastSearch).toBeNull();
  });

  it('ignores a malformed search and keeps the layers', async () => {
    window.localStorage.setItem(LAYERS_KEY, JSON.stringify({
      v: 1, saved: new Date().toISOString(), layers: [{ layer: vectorLayer }],
      search: { aoi: { type: 'Polygon', coordinates: [[[1e9, 0]]] }, last: { ...LAST, dateFrom: 'javascript:' } },
    }));
    await keepLayersOfPage(false);
    expect(useAppStore.getState().layers.map((l) => l.id)).toEqual(['V1']);
    expect(useAppStore.getState().aoi).toBeNull();
    expect(searches()).toEqual([]);
  });

  // Teil A of PR 2 (Otto, 26.12.2026, S3 and S4): the search run again said its own message over the one of the layers.
  it.each([
    ['a dataset the catalog no longer lists', { ...vectorLayer, id: 'S2', derived: undefined, vector: undefined, overlays: [], restore: { ...restore, focusMode: true, itemIds: ['a'], datasetId: 'retired' } }],
    ['a result of a job the list does not know', { ...vectorLayer, id: 'R2', derived: 'result', vector: undefined, result: { jobID: 'job-unknown', expires: '2099-01-01T00:00:00Z' } }],
    ['a layer that does not read', { id: 'X' }],
  ])('says once that layers went, after the search runs again: %s', async (_what, gone) => {
    const notices: (string | null)[] = [];
    const stop = useAppStore.subscribe((st, prev) => {
      if (st.notice !== prev.notice) notices.push(st.notice);
    });
    window.localStorage.setItem(LAYERS_KEY, JSON.stringify({
      v: 1, saved: new Date().toISOString(), layers: [{ layer: vectorLayer }, { layer: gone }, { layer: { id: 'Y' } }], search: { aoi: AOI, last: LAST },
    }));
    await keepLayersOfPage(false);
    stop();
    expect(useAppStore.getState().layers.map((l) => l.id)).toEqual(['V1']);
    expect(searches()).toHaveLength(1);
    expect(useAppStore.getState().notice).toBe('Some layers could not be restored.');
    expect(notices.filter((n) => n === 'Some layers could not be restored.')).toHaveLength(1);
  });

  it('"Sign out" takes the AOI of the account off the page as well', async () => {
    window.localStorage.setItem(ACCOUNT_LAYERS_KEY, JSON.stringify({ v: 1, saved: new Date().toISOString(), layers: [], search: { aoi: AOI, last: null } }));
    await keepLayersOfPage(true);
    expect(useAppStore.getState().aoi).not.toBeNull();
    forgetAccountLayers();
    expect(useAppStore.getState().aoi).toBeNull();
    expect(window.localStorage.getItem(ACCOUNT_LAYERS_KEY)).toBeNull();
  });
});
