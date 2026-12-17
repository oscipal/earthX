// @vitest-environment jsdom
//
// The search for map images (A12b): the Collection Search with `display`, beside the datasets or alone. Fetch is stubbed; entries are synthetic.

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { datasetsFrom } from './datasets';
import { listedMap, listedWithoutPeriod, mapImagesAnswer } from './fixtures/mapImageCollections';
import { bboxToPolygon } from './geoUtils';
import { NO_MAP_IMAGES } from './mapImageHits';
import { useAppStore } from './store';
import type { Collection } from './types';

const AOI_BOX = bboxToPolygon([10.1, 50.1, 10.2, 50.2]);
// A triangle, so that the search asks by `intersects`, not by its box.
const AOI_TRIANGLE: GeoJSON.Polygon = { type: 'Polygon', coordinates: [[[10, 50], [10.4, 50], [10.2, 50.3], [10, 50]]] };

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });

let calls: { url: string; body: Record<string, unknown> | null }[];
let answers: (() => Response | Promise<Response>)[];

beforeEach(() => {
  calls = [];
  answers = [];
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: RequestInit) => {
      calls.push({ url: String(url), body: typeof init?.body === 'string' ? (JSON.parse(init.body) as Record<string, unknown>) : null });
      const next = answers.shift();
      if (!next) throw new Error('no answer prepared');
      return next();
    }),
  );
  useAppStore.setState({
    datasets: [],
    addedDatasetIds: [],
    selectedDatasetIds: [],
    lastPickedDatasetId: null,
    datasetId: null,
    wmsEnabled: true,
    mapImagesPicked: true,
    wmsAdded: [],
    wmsPickedIds: [],
    multiSelect: false,
    mapImages: NO_MAP_IMAGES,
    selectedMapImageIds: [],
    mapImagesOpen: false,
    aoi: AOI_TRIANGLE,
    dateFrom: '',
    dateTo: '',
    dock: 'controls',
    searching: false,
    sections: [],
    error: null,
  });
});

afterEach(() => {
  vi.unstubAllGlobals();
  useAppStore.getState().clearSearchResults();
});

const state = () => useAppStore.getState();

describe('the search for map images alone', () => {
  it('asks the Collection Search for map images by POST, with the area in the body and never in the address', async () => {
    answers.push(() => json(mapImagesAnswer([listedMap('a'), listedWithoutPeriod('b')], { matched: 2 })));
    await state().runSearch();
    expect(calls).toHaveLength(1);
    expect(calls[0].url).toBe('/stac/collections');
    expect(calls[0].url).not.toMatch(/10|50|coordinates|intersects/u);
    expect(calls[0].body).toMatchObject({ display: ['wms'], intersects: AOI_TRIANGLE, limit: 100 });
    expect(calls[0].body).not.toHaveProperty('datetime');
    expect(state().mapImages).toMatchObject({ phase: 'ready', matched: 2, order: 'fit', next: null });
    expect(state().mapImages.hits.map((h) => h.id)).toEqual(['a', 'b']);
    expect(state().searching).toBe(false);
  });

  it('asks a rectangle by its box and carries the dates of the panel', async () => {
    useAppStore.setState({ aoi: AOI_BOX, dateFrom: '2020-01-01', dateTo: '2021-06-30' });
    answers.push(() => json(mapImagesAnswer([])));
    await state().runSearch();
    expect(calls[0].body).toMatchObject({ bbox: [10.1, 50.1, 10.2, 50.2], datetime: '2020-01-01T00:00:00Z/2021-06-30T23:59:59Z' });
    expect(calls[0].body).not.toHaveProperty('intersects');
  });

  it('opens the panel of the results with the answer, also for none, and holds a panel the user went to', async () => {
    answers.push(() => json(mapImagesAnswer([])));
    await state().runSearch();
    expect(state().dock).toBe('results');
    expect(state().mapImages.phase).toBe('ready');
    useAppStore.setState({ dock: 'layers' });
    answers.push(() => json(mapImagesAnswer([listedMap('a')])));
    await state().runSearch();
    expect(state().dock).toBe('layers');
  });

  it('needs an area, as a search of datasets does', async () => {
    useAppStore.setState({ aoi: null });
    await state().runSearch();
    expect(calls).toHaveLength(0);
    expect(state().error).toBe('Draw or search an area of interest first.');
  });

  it('says why the first batch failed, with no word of the area, and asks the same question again with "Retry"', async () => {
    answers.push(() => json({ detail: 'broken' }, 500));
    await state().runSearch();
    expect(state().mapImages.phase).toBe('error');
    expect(state().mapImages.error).toMatch(/^Could not load WMS: /u);
    expect(state().mapImages.error).not.toMatch(/coordinates|10\.4/u);
    expect(state().dock).toBe('results');
    // The area changed since; "Retry" asks what failed.
    useAppStore.setState({ aoi: AOI_BOX });
    answers.push(() => json(mapImagesAnswer([listedMap('a')])));
    await state().retryMapImages();
    expect(calls[1].body).toMatchObject({ intersects: AOI_TRIANGLE });
    expect(state().mapImages).toMatchObject({ phase: 'ready', error: null });
  });

  it('drops an answer that arrives after the results were taken away', async () => {
    let finish!: (r: Response) => void;
    answers.push(() => new Promise<Response>((resolve) => (finish = resolve)));
    const searching = state().runSearch();
    await vi.waitFor(() => expect(calls).toHaveLength(1));
    expect(state().mapImages.phase).toBe('loading');
    state().clearSearchResults();
    finish(json(mapImagesAnswer([listedMap('late')])));
    await searching;
    expect(state().mapImages).toEqual(NO_MAP_IMAGES);
  });

  it('takes the hits of a later batch, once and in order, and keeps the token where a batch fails, with the reason', async () => {
    answers.push(() => json(mapImagesAnswer([listedMap('a'), listedMap('b')], { next: 'tok1' })));
    await state().runSearch();
    expect(state().mapImages.next).toBe('tok1');
    expect(state().mapImages.matched).toBeNull();
    answers.push(() => json(mapImagesAnswer([listedMap('b'), listedMap('c')], { next: 'tok2' })));
    await state().loadMoreMapImages();
    expect(calls[1].body).toMatchObject({ token: 'tok1', display: ['wms'], intersects: AOI_TRIANGLE });
    expect(state().mapImages.hits.map((h) => h.id)).toEqual(['a', 'b', 'c']);
    answers.push(() => json({}, 500));
    await state().loadMoreMapImages();
    expect(state().mapImages).toMatchObject({ next: 'tok2', loadingMore: false });
    expect(state().mapImages.loadError).toMatch(/^Could not load more WMS: /u);
    expect(state().mapImages.hits).toHaveLength(3);
    // "Retry" asks for the same batch again and clears the reason.
    answers.push(() => json(mapImagesAnswer([listedMap('d')])));
    await state().loadMoreMapImages();
    expect(calls[3].body).toMatchObject({ token: 'tok2' });
    expect(state().mapImages).toMatchObject({ next: null, loadError: null });
    expect(state().mapImages.hits.map((h) => h.id)).toEqual(['a', 'b', 'c', 'd']);
    // No token, no request.
    await state().loadMoreMapImages();
    expect(calls).toHaveLength(4);
  });

  it('drops the answer of a later batch that arrives after the results were taken away or a new search began', async () => {
    answers.push(() => json(mapImagesAnswer([listedMap('a')], { next: 'tok1' })));
    await state().runSearch();
    let finish!: (r: Response) => void;
    answers.push(() => new Promise<Response>((resolve) => (finish = resolve)));
    const late = state().loadMoreMapImages();
    await vi.waitFor(() => expect(calls).toHaveLength(2));
    answers.push(() => json(mapImagesAnswer([listedMap('x')])));
    await state().runSearch();
    finish(json(mapImagesAnswer([listedMap('late')])));
    await late;
    expect(state().mapImages.hits.map((h) => h.id)).toEqual(['x']);
  });

  it('keeps the section where it is while "Retry" asks, and brings the rows with the answer', async () => {
    answers.push(() => json({ detail: 'broken' }, 500));
    await state().runSearch();
    let finish!: (r: Response) => void;
    answers.push(() => new Promise<Response>((resolve) => (finish = resolve)));
    const retrying = state().retryMapImages();
    await vi.waitFor(() => expect(calls).toHaveLength(2));
    expect(state().mapImages).toMatchObject({ phase: 'error', loadingMore: true });
    finish(json(mapImagesAnswer([listedMap('a')])));
    await retrying;
    expect(state().mapImages).toMatchObject({ phase: 'ready', loadingMore: false });
  });

  it('asks for one batch at a time', async () => {
    answers.push(() => json(mapImagesAnswer([listedMap('a')], { next: 'tok1' })));
    await state().runSearch();
    let finish!: (r: Response) => void;
    answers.push(() => new Promise<Response>((resolve) => (finish = resolve)));
    const first = state().loadMoreMapImages();
    void state().loadMoreMapImages();
    await vi.waitFor(() => expect(calls).toHaveLength(2));
    finish(json(mapImagesAnswer([listedMap('b')])));
    await first;
    expect(calls).toHaveLength(2);
  });
});

describe('the search of datasets and map images together', () => {
  const OPTICAL = {
    id: 'optical',
    title: 'Optical imagery',
    'earthx:capabilities': { roi: true, time_range: true, band_math: true, interpolation: true },
    'earthx:viewer': {
      group_by: ['datetime'], min_zoom: 8, max_zoom: 14, browse: 'quicklook', quicklook_nodata_max: null, results_group_by: ['datetime'],
      overview: 'pyramid', overview_resampling: 'average', overview_substitute: null,
    },
  } as unknown as Collection;

  beforeEach(() => {
    useAppStore.setState({ datasets: datasetsFrom([OPTICAL]), addedDatasetIds: ['optical'], selectedDatasetIds: ['optical'], datasetId: 'optical', multiSelect: true });
  });

  // The two searches run side by side, so the answers are given by the address, not by the order of the calls.
  const answerBy = (byUrl: Record<string, () => Response>) => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url: string, init?: RequestInit) => {
        calls.push({ url: String(url), body: typeof init?.body === 'string' ? (JSON.parse(init.body) as Record<string, unknown>) : null });
        return byUrl[String(url)]();
      }),
    );
  };

  it('asks both, and the scenes and the map images answer in their own places', async () => {
    answerBy({
      '/stac/search': () => json({ type: 'FeatureCollection', features: [], links: [] }),
      '/stac/collections': () => json(mapImagesAnswer([listedMap('a')], { matched: 1 })),
    });
    await state().runSearch();
    expect(calls.map((c) => c.url).sort()).toEqual(['/stac/collections', '/stac/search']);
    expect(state().mapImages.hits.map((h) => h.id)).toEqual(['a']);
    expect(state().searching).toBe(false);
  });

  it('keeps the map images where the search of the datasets fails', async () => {
    answerBy({
      '/stac/search': () => json({ detail: 'down' }, 500),
      '/stac/collections': () => json(mapImagesAnswer([listedMap('a')], { matched: 1 })),
    });
    await state().runSearch();
    expect(state().error).toMatch(/^Search failed/u);
    expect(state().mapImages.phase).toBe('ready');
    // The panel of the map images stays open, whichever answer came first.
    expect(state().dock).toBe('results');
  });

  it('opens the panel for the map images that answer after the search of the datasets failed', async () => {
    let finish!: (r: Response) => void;
    answerBy({
      '/stac/search': () => json({ detail: 'down' }, 500),
      '/stac/collections': () => new Promise<Response>((resolve) => (finish = resolve)) as never,
    });
    const searching = state().runSearch();
    await vi.waitFor(() => expect(state().error).toMatch(/^Search failed/u));
    expect(state().dock).toBe('controls');
    finish(json(mapImagesAnswer([listedMap('a')], { matched: 1 })));
    await searching;
    expect(state().dock).toBe('results');
  });
});

describe('the entry "Map images" in the choice of datasets', () => {
  beforeEach(() => {
    useAppStore.setState({ mapImagesPicked: false, selectedDatasetIds: [], datasetId: null });
  });

  it('is picked and dropped by a click, and a search with it needs no dataset', () => {
    state().toggleMapImages();
    expect(state().mapImagesPicked).toBe(true);
    state().toggleMapImages();
    expect(state().mapImagesPicked).toBe(false);
  });

  it('drops the datasets when it is picked, and is dropped by picking a dataset, while only one entry may be picked', () => {
    useAppStore.setState({ datasets: datasetsFrom([{ id: 'optical', title: 'Optical imagery', 'earthx:capabilities': { roi: true, time_range: true, band_math: true, interpolation: true }, 'earthx:viewer': { group_by: ['datetime'], min_zoom: 8, max_zoom: 14, browse: 'quicklook', quicklook_nodata_max: null, results_group_by: ['datetime'], overview: 'pyramid', overview_resampling: 'average', overview_substitute: null } } as unknown as Collection]), addedDatasetIds: ['optical'] });
    state().toggleDatasetSelected('optical');
    state().toggleMapImages();
    expect(state()).toMatchObject({ mapImagesPicked: true, selectedDatasetIds: [] });
    state().toggleDatasetSelected('optical');
    expect(state()).toMatchObject({ mapImagesPicked: false, selectedDatasetIds: ['optical'] });
  });

  it('stays beside the datasets with "Select multiple datasets", and leaves it for the dataset when that ends', () => {
    useAppStore.setState({ datasets: datasetsFrom([{ id: 'optical', title: 'Optical imagery', 'earthx:capabilities': { roi: true, time_range: true, band_math: true, interpolation: true }, 'earthx:viewer': { group_by: ['datetime'], min_zoom: 8, max_zoom: 14, browse: 'quicklook', quicklook_nodata_max: null, results_group_by: ['datetime'], overview: 'pyramid', overview_resampling: 'average', overview_substitute: null } } as unknown as Collection]), addedDatasetIds: ['optical'] });
    state().setMultiSelect(true);
    state().toggleDatasetSelected('optical');
    state().toggleMapImages();
    expect(state()).toMatchObject({ mapImagesPicked: true, selectedDatasetIds: ['optical'] });
    state().setMultiSelect(false);
    expect(state()).toMatchObject({ mapImagesPicked: false, selectedDatasetIds: ['optical'], multiSelect: false });
  });

  it('takes the results of the last search away with a new choice', async () => {
    useAppStore.setState({ mapImagesPicked: true, aoi: AOI_BOX });
    answers.push(() => json(mapImagesAnswer([listedMap('a')])));
    await state().runSearch();
    expect(state().mapImages.hits).toHaveLength(1);
    state().toggleMapImages();
    expect(state().mapImages).toEqual(NO_MAP_IMAGES);
    expect(state().selectedMapImageIds).toEqual([]);
  });

  it('is not changed while a search runs', () => {
    useAppStore.setState({ searching: true });
    state().toggleMapImages();
    expect(state().mapImagesPicked).toBe(false);
  });

  it('chooses and unchooses rows, and the choice goes with a new search', async () => {
    state().toggleMapImageSelected('a');
    state().toggleMapImageSelected('b');
    state().toggleMapImageSelected('a');
    expect(state().selectedMapImageIds).toEqual(['b']);
    useAppStore.setState({ mapImagesPicked: true, aoi: AOI_BOX });
    answers.push(() => json(mapImagesAnswer([listedMap('b')])));
    await state().runSearch();
    expect(state().selectedMapImageIds).toEqual([]);
  });
});

// A12e (E3, F6): single WMS added in the Data catalogue are tiles of their own, picked like a dataset and searched by `ids`.
describe('the single WMS in the choice of datasets (A12e)', () => {
  const OPTICAL = { id: 'optical', title: 'Optical imagery', 'earthx:capabilities': { roi: true, time_range: true, band_math: true, interpolation: true }, 'earthx:viewer': { group_by: ['datetime'], min_zoom: 8, max_zoom: 14, browse: 'quicklook', quicklook_nodata_max: null, results_group_by: ['datetime'], overview: 'pyramid', overview_resampling: 'average', overview_substitute: null } } as unknown as Collection;

  beforeEach(() => {
    localStorage.clear();
    useAppStore.setState({
      mapImagesPicked: false,
      datasets: datasetsFrom([OPTICAL]),
      addedDatasetIds: ['optical'],
      wmsAdded: [{ id: 'a', title: 'Map a' }, { id: 'b', title: 'Map b' }],
      wmsPickedIds: [],
      revealedDataset: null,
    });
  });
  afterEach(() => localStorage.clear());

  it('is added once, not picked, remembered with its title, and its page is shown', () => {
    useAppStore.setState({ wmsAdded: [] });
    state().addWms({ id: 'c', title: 'Map c' });
    state().addWms({ id: 'c', title: 'Map c again' });
    expect(state().wmsAdded).toEqual([{ id: 'c', title: 'Map c' }]);
    expect(state().wmsPickedIds).toEqual([]);
    expect(state().revealedDataset).toMatchObject({ id: 'c' });
    expect(JSON.parse(localStorage.getItem('earthx.wms')!)).toEqual([{ id: 'c', title: 'Map c' }]);
    expect(localStorage.getItem('earthx.datasets')).toBeNull();
  });

  it('is picked alone without "Select multiple datasets", and drops the dataset and the tile "WMS"', () => {
    state().toggleDatasetSelected('optical');
    state().toggleWmsPicked('a');
    expect(state()).toMatchObject({ wmsPickedIds: ['a'], selectedDatasetIds: [], mapImagesPicked: false });
    state().toggleWmsPicked('b');
    expect(state().wmsPickedIds).toEqual(['b']);
    state().toggleMapImages();
    expect(state()).toMatchObject({ wmsPickedIds: [], mapImagesPicked: true });
    state().toggleWmsPicked('a');
    state().toggleDatasetSelected('optical');
    expect(state()).toMatchObject({ wmsPickedIds: [], selectedDatasetIds: ['optical'] });
    state().toggleDatasetSelected('optical');
    state().toggleWmsPicked('a');
    state().toggleWmsPicked('a');
    expect(state().wmsPickedIds).toEqual([]);
  });

  it('stays beside the others with "Select multiple datasets"; when that ends a dataset stays, else the tile "WMS", else the WMS picked last', () => {
    state().setMultiSelect(true);
    state().toggleDatasetSelected('optical');
    state().toggleWmsPicked('a');
    state().toggleMapImages();
    expect(state()).toMatchObject({ selectedDatasetIds: ['optical'], wmsPickedIds: ['a'], mapImagesPicked: true });
    state().setMultiSelect(false);
    expect(state()).toMatchObject({ selectedDatasetIds: ['optical'], wmsPickedIds: [], mapImagesPicked: false, multiSelect: false });

    state().toggleDatasetSelected('optical');
    state().setMultiSelect(true);
    state().toggleWmsPicked('b');
    state().toggleMapImages();
    state().toggleWmsPicked('a');
    state().setMultiSelect(false);
    expect(state()).toMatchObject({ selectedDatasetIds: [], wmsPickedIds: [], mapImagesPicked: true });

    state().setMultiSelect(true);
    state().toggleMapImages();
    state().toggleWmsPicked('b');
    state().toggleWmsPicked('a');
    state().setMultiSelect(false);
    expect(state()).toMatchObject({ selectedDatasetIds: [], wmsPickedIds: ['a'], mapImagesPicked: false });
  });

  it('is not picked where it is not added, nor while a search runs', () => {
    state().toggleWmsPicked('unknown');
    expect(state().wmsPickedIds).toEqual([]);
    useAppStore.setState({ searching: true });
    state().toggleWmsPicked('a');
    expect(state().wmsPickedIds).toEqual([]);
    useAppStore.setState({ searching: false });
  });

  it('searches the picked ones alone by ids, and all WMS without ids with the tile "WMS"', async () => {
    state().setMultiSelect(true);
    state().toggleWmsPicked('b');
    state().toggleWmsPicked('a');
    answers.push(() => json(mapImagesAnswer([listedMap('a'), listedMap('b')], { next: 'tok1' })));
    await state().runSearch();
    expect(calls[0].body).toMatchObject({ display: ['wms'], ids: ['b', 'a'], intersects: AOI_TRIANGLE, limit: 100 });
    answers.push(() => json(mapImagesAnswer([])));
    await state().loadMoreMapImages();
    expect(calls[1].body).toMatchObject({ display: ['wms'], ids: ['b', 'a'], token: 'tok1' });
    state().toggleMapImages();
    answers.push(() => json(mapImagesAnswer([listedMap('a'), listedMap('c')])));
    await state().runSearch();
    expect(calls[2].body).toMatchObject({ display: ['wms'], intersects: AOI_TRIANGLE });
    expect(calls[2].body).not.toHaveProperty('ids');
    // One section for all hits, the single ones without a mark of their own (F6).
    expect(state().mapImages.hits.map((hit) => hit.id)).toEqual(['a', 'c']);
  });

  it('says why a failed search found nothing, and "Retry" asks the same ids again', async () => {
    state().toggleWmsPicked('a');
    answers.push(() => json({ detail: 'broken' }, 503));
    await state().runSearch();
    expect(state().mapImages.phase).toBe('error');
    expect(state().mapImages.error).toMatch(/^Could not load WMS: /u);
    useAppStore.setState({ aoi: AOI_BOX });
    answers.push(() => json(mapImagesAnswer([listedMap('a')])));
    await state().retryMapImages();
    expect(calls[1].body).toMatchObject({ ids: ['a'], intersects: AOI_TRIANGLE });
    expect(state().mapImages.phase).toBe('ready');
  });

  it('asks nothing for WMS where none is picked', async () => {
    state().toggleDatasetSelected('optical');
    answers.push(() => json({ type: 'FeatureCollection', features: [] }));
    await state().runSearch();
    expect(calls.some((call) => call.body !== null && 'display' in call.body)).toBe(false);
  });

  it('is taken out with "Remove", unpicked, the results kept, and forgotten in this browser; not while a search with it runs', async () => {
    state().toggleWmsPicked('a');
    answers.push(() => json(mapImagesAnswer([listedMap('a')])));
    await state().runSearch();
    useAppStore.setState({ searching: true });
    state().removeWms('a');
    expect(state().wmsAdded.map((x) => x.id)).toEqual(['a', 'b']);
    useAppStore.setState({ searching: false });
    state().removeWms('a');
    expect(state()).toMatchObject({ wmsAdded: [{ id: 'b', title: 'Map b' }], wmsPickedIds: [] });
    expect(state().mapImages.hits).toHaveLength(1);
    expect(JSON.parse(localStorage.getItem('earthx.wms')!)).toEqual([{ id: 'b', title: 'Map b' }]);
    state().removeWms('unknown');
    expect(state().wmsAdded).toHaveLength(1);
  });
});

describe('the AOI of the search for map images (A12b PR 2)', () => {
  beforeEach(() => {
    useAppStore.setState({ mapImagesPicked: true, aoi: AOI_TRIANGLE });
  });

  it('stays the AOI of the search when the panel gets another, after "Retry" and after a later batch; a failed first batch has none', async () => {
    answers.push(() => json(mapImagesAnswer([listedMap('a')], { next: 'tok1' })));
    await state().runSearch();
    expect(state().mapImages.aoi).toBe(AOI_TRIANGLE);
    useAppStore.setState({ aoi: AOI_BOX });
    answers.push(() => json(mapImagesAnswer([listedMap('b')])));
    await state().loadMoreMapImages();
    expect(state().mapImages.aoi).toBe(AOI_TRIANGLE);
    useAppStore.setState({ aoi: AOI_TRIANGLE });
    answers.length = 0;
    answers.push(() => json({ detail: 'x' }, 500));
    await state().runSearch();
    expect(state().mapImages).toMatchObject({ phase: 'error', aoi: null });
    useAppStore.setState({ aoi: AOI_BOX });
    answers.push(() => json(mapImagesAnswer([listedMap('a')])));
    await state().retryMapImages();
    expect(state().mapImages.aoi).toBe(AOI_TRIANGLE);
  });
});
