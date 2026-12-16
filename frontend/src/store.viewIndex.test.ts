// @vitest-environment jsdom
//
// The index in the look of the view (NM4-14b): choosing it, taking it away, "Apply to all", the step to the next image, "Add to layers",
// and the measure of "auto-scale". The view draws it (`mapLayers.index.test.ts`); the dropdown is `ViewIndex.test.tsx`.

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { datasetsFrom } from './datasets';
import { SENTINEL_2_PRESETS } from './fixtures/indexPresets';
import { selectionServer, selectionIdOf, json } from './fixtures/selectionTiler';
import { assetsOfExpression } from './viewIndex';
import { indexKeyOf, mosaicKeyOf } from './mosaic';
import { resetSelections } from './mosaicSelection';
import { lookChanged } from './render';
import { datasetSavable, useAppStore } from './store';
import type { Collection, DownloadedInfo, StacItem } from './types';

const collection = (id: string, presets: unknown[]): Collection =>
  ({
    id,
    title: id,
    'earthx:capabilities': { roi: true, time_range: true, band_math: true, interpolation: true },
    'earthx:viewer': { group_by: ['datetime'], min_zoom: 8, max_zoom: 14, browse: 'quicklook', quicklook_nodata_max: null, results_group_by: ['datetime'], overview: 'pyramid' as const, overview_resampling: 'average' as const, overview_substitute: null },
    'earthx:default_render': { title: 'True colour', assets: ['visual'], rescale: [[0, 3000]], colormap_name: null, expression: null, resampling: 'nearest' },
    'earthx:index_presets': presets,
  }) as unknown as Collection;

const item = (id: string, day: string, dataset = 's2'): StacItem => ({ id, collection: dataset, bbox: [10, 47, 11, 48], properties: { datetime: `${day}T10:00:00Z` }, assets: {} });
const info = (id: string, dataset = 's2'): DownloadedInfo => ({
  datasetId: dataset,
  tileUrl: `/collections/${dataset}/items/${id}/tiles/WebMercatorQuad/{z}/{x}/{y}?asset=visual`,
  bounds: [10, 47, 11, 48],
  asset: 'visual',
  minZoom: 8,
  maxZoom: 14,
});

const state = () => useAppStore.getState();
const DEFAULT = { rescale: '0,3000' };
const NDWI = { index: 'NDWI', colormapName: 'rdbu', rescale: '-1,1' };
const NDVI = { index: 'NDVI', colormapName: 'rdylgn', rescale: '-1,1' };

// A view of two time steps of Sentinel-2 (one scene each) and one scene of the DEM.
function openView(presets: unknown[] = SENTINEL_2_PRESETS) {
  const items = [item('a1', '2026-07-01'), item('b1', '2026-07-06')];
  useAppStore.setState({
    datasets: datasetsFrom([collection('s2', presets), collection('dem', [])]),
    datasetId: 's2',
    sections: [],
    openSectionId: null,
    items,
    groups: [
      { key: ['2026-07-01'], label: '2026-07-01', items: [items[0]] },
      { key: ['2026-07-06'], label: '2026-07-06', items: [items[1]] },
    ],
    selectedIds: ['a1', 'b1'],
    downloaded: { a1: info('a1'), b1: info('b1') },
    focusMode: true,
    cropToAoi: true,
    viewAoi: { type: 'Polygon', coordinates: [[[10, 47], [11, 47], [11, 48], [10, 47]]] },
    shownImage: null,
    viewLooks: {},
    savedLooks: {},
    appliedRender: DEFAULT,
    pendingColormapName: '',
    pendingVmin: '0',
    pendingVmax: '3000',
    pendingIndex: '',
    layers: [],
    mosaics: {},
    mapZoom: 12,
    error: null,
    notice: null,
  });
}

beforeEach(() => {
  vi.stubGlobal('fetch', vi.fn(async () => new Response('{}', { status: 404 })));
  openView();
});
afterEach(() => vi.unstubAllGlobals());

// The index is chosen into the fields of the view and drawn once "Apply" is pressed, like the colormap and the range (Otto, 1.11.2026).
const apply = (name: string | null) => {
  state().chooseViewIndex(name);
  state().applyRender();
};

describe('choosing the index', () => {
  it('puts the index into the fields with its range and colormap, and draws nothing yet', () => {
    state().chooseViewIndex('NDWI');
    expect([state().pendingIndex, state().pendingColormapName, state().pendingVmin, state().pendingVmax]).toEqual(['NDWI', 'rdbu', '-1', '1']);
    expect(state().appliedRender).toEqual(DEFAULT);
  });

  it('draws it once "Apply" is pressed', () => {
    state().chooseViewIndex('NDWI');
    state().applyRender();
    expect(state().appliedRender).toEqual(NDWI);
  });

  it('changes from one index to the other, in the fields first', () => {
    apply('NDWI');
    state().chooseViewIndex('NDVI');
    expect(state().appliedRender).toEqual(NDWI);
    expect(state().pendingIndex).toBe('NDVI');
    state().applyRender();
    expect(state().appliedRender).toEqual(NDVI);
  });

  it('puts the standard look into the fields with "none", and draws it with "Apply"', () => {
    apply('NDWI');
    state().chooseViewIndex(null);
    expect(state().appliedRender).toEqual(NDWI);
    expect([state().pendingIndex, state().pendingVmax]).toEqual(['', '3000']);
    state().applyRender();
    expect(state().appliedRender).toEqual({ rescale: '0,3000' });
    expect(state().appliedRender.index).toBeUndefined();
  });

  it('puts the look saved for the dataset there, unless that is an index', () => {
    useAppStore.setState({ savedLooks: { s2: { rescale: '0,1000', colormapName: 'viridis' } } });
    apply('NDWI');
    apply(null);
    expect(state().appliedRender).toEqual({ rescale: '0,1000', colormapName: 'viridis' });
    useAppStore.setState({ savedLooks: { s2: NDVI } });
    apply(null);
    expect(state().appliedRender).toEqual(DEFAULT);
  });

  it('does nothing for an index the dataset does not offer, or without a view', () => {
    state().chooseViewIndex('SAVI');
    expect(state().pendingIndex).toBe('');
    useAppStore.setState({ focusMode: false });
    state().chooseViewIndex('NDWI');
    expect(state().pendingIndex).toBe('');
  });

  it('does nothing for a dataset without presets (the DEM): the index is of the dataset of the image shown', () => {
    useAppStore.setState({ datasetId: 'dem', items: [item('d1', '2026-07-01', 'dem')], groups: [], downloaded: { d1: info('d1', 'dem') }, selectedIds: ['d1'] });
    state().chooseViewIndex('NDWI');
    expect(state().pendingIndex).toBe('');
  });

  it('keeps the index while the range is changed by hand ("Apply")', () => {
    apply('NDWI');
    state().setPendingVmin('-0.5');
    state().setPendingVmax('0.5');
    state().applyRender();
    expect(state().appliedRender).toEqual({ index: 'NDWI', colormapName: 'rdbu', rescale: '-0.5,0.5' });
  });

  it('is an unapplied change, which "Apply" would draw: lookChanged sees the index alone', () => {
    apply('NDVI');
    state().chooseViewIndex('EVI'); // the same range and colormap
    expect(lookChanged(state().appliedRender, state())).toBe(true);
    state().applyRender();
    expect(lookChanged(state().appliedRender, state())).toBe(false);
  });
});

describe('the index and the images of the view', () => {
  it('is the look of the image it was chosen for; the next image keeps what it had, and the index is back on return', () => {
    apply('NDWI');
    state().stepImage(1);
    expect(state().appliedRender).toEqual(DEFAULT);
    state().stepImage(-1);
    expect(state().appliedRender).toEqual(NDWI);
  });

  it('is taken by every image of the dataset with "Apply to all"', () => {
    apply('NDWI');
    state().saveViewLook();
    expect(state().savedLooks.s2).toEqual(NDWI);
    state().stepImage(1);
    expect(state().appliedRender).toEqual(NDWI);
  });

  it('is taken off all images again by "none" and "Apply to all"', () => {
    apply('NDWI');
    state().saveViewLook();
    apply(null);
    expect(state().appliedRender).toEqual(DEFAULT);
    state().saveViewLook();
    state().stepImage(1);
    expect(state().appliedRender).toEqual(DEFAULT);
  });
});

// NDVI, EVI and NBR have one range and colormap (−1…1, rdylgn): only the index tells them apart. Otto, 1.11.2026: with one of them
// shown the others could not be applied to all.
describe('indices that look alike', () => {
  const EVI = { index: 'EVI', colormapName: 'rdylgn', rescale: '-1,1' };
  const NBR = { index: 'NBR', colormapName: 'rdylgn', rescale: '-1,1' };

  it('are three looks: what is chosen is told from what the other images show', () => {
    apply('NDVI');
    state().stepImage(1);
    apply('EVI');
    expect(state().appliedRender).toEqual(EVI);
    // The first image shows NDVI, the one in view EVI: "Apply to all" has something to do.
    expect(datasetSavable(state())).toBe(true);
    state().saveViewLook();
    expect(state().savedLooks.s2).toEqual(EVI);
    state().stepImage(-1);
    expect(state().appliedRender).toEqual(EVI);
    expect(datasetSavable(state())).toBe(false);
  });

  it('can each be applied to all in turn, whichever of them the other images show', () => {
    for (const [from, to] of [['NDVI', 'EVI'], ['EVI', 'NBR'], ['NBR', 'NDVI']]) {
      apply(from);
      state().saveViewLook();
      apply(to);
      expect(datasetSavable(state()), `${from} → ${to}`).toBe(true);
    }
  });

  // Otto, 10.12.2026: what is applied goes into the layer "Add to layers" made of the image (before, only "Save" put it there).
  it('go into the layer of the view: another index of the same range is a change of it', () => {
    // One image of one scene, so that the layer is the picture of the whole view.
    const [scene] = state().items;
    useAppStore.setState({ items: [scene], groups: [{ key: ['a'], label: 'a', items: [scene] }], downloaded: { a1: info('a1') }, selectedIds: ['a1'] });
    apply('NDVI');
    state().addCurrentToLayers();
    apply('NBR');
    expect(state().layers[0].restore.appliedRender).toEqual(NBR);
    state().saveViewLook();
    expect(state().layers[0].restore.appliedRender).toEqual(NBR);
  });
});

describe('"Add to layers" with an index', () => {
  it('pins the image as a layer that computes the index and keeps it in its look, with no quicklook under it', () => {
    apply('NDVI');
    state().addCurrentToLayers();
    const [layer] = state().layers;
    expect(layer.restore.appliedRender).toEqual(NDVI);
    expect(layer.overlays.every((o) => o.kind === 'raster')).toBe(true);
    const query = new URL((layer.overlays[0] as { tileUrl: string }).tileUrl, 'http://x').searchParams;
    expect(query.getAll('op')).toEqual(['band_math']);
    expect(query.get('band')).toBe('NDVI');
    expect(query.get('rescale')).toBe('-1,1');
    expect(state().error).toBeNull();
  });

  it('pins every image with the look each has: the index for one, the standard look for the other', () => {
    apply('NDVI');
    state().addAllToLayers();
    const looks = Object.fromEntries(state().layers.map((l) => [l.restore.itemIds[0], l.restore.appliedRender]));
    expect(looks).toEqual({ a1: NDVI, b1: DEFAULT });
  });

  it('is not pinned where the tiler did not take the selection of the assets of the index: an error with what to do, no empty layer', () => {
    const ids = ['a1', 'a2', 'a3'];
    const items = ids.map((id) => item(id, '2026-07-01'));
    const downloaded = Object.fromEntries(ids.map((id) => [id, info(id)]));
    const entries = ids.map((id) => [id, downloaded[id]] as [string, DownloadedInfo]);
    useAppStore.setState({
      items,
      groups: [{ key: ['a'], label: 'a', items }],
      downloaded,
      selectedIds: ids,
      mosaics: {
        [mosaicKeyOf('s2', entries)!]: { tileUrl: '/m/{z}/{x}/{y}', bounds: [10, 47, 11, 48], minZoom: 8, maxZoom: 14, order: ids },
        [indexKeyOf('s2', ['nir', 'red', 'blue'], entries)]: null,
      },
    });
    apply('EVI');
    state().addCurrentToLayers();
    expect(state().layers).toEqual([]);
    expect(state().error).toBe('EVI cannot be computed here. Start a job in Processing for the whole scenes.');
  });

  it('is pinned at any map zoom: the layer draws from the level the scenes start at', () => {
    useAppStore.setState({ mapZoom: 3 });
    apply('NDVI');
    state().addCurrentToLayers();
    expect(state().layers).toHaveLength(1);
  });
});

describe('"auto-scale" with an index', () => {
  it('measures the index as it is drawn: the statistics of the tile route with the step, not of the asset', async () => {
    const fetchMock = vi.fn(async () => new Response(JSON.stringify({ NDWI: { percentile_2: -0.6, percentile_98: 0.3, min: -1, max: 1 } }), { status: 200, headers: { 'Content-Type': 'application/json' } }));
    vi.stubGlobal('fetch', fetchMock);
    state().chooseViewIndex('NDWI');
    await state().autoStretch();
    const url = new URL(String((fetchMock.mock.calls[0] as unknown[])[0]), 'http://x');
    expect(url.pathname).toBe('/collections/s2/items/a1/statistics');
    expect(url.searchParams.getAll('asset')).toEqual(['green', 'nir']);
    expect(url.searchParams.get('band')).toBe('NDWI');
    expect([state().pendingVmin, state().pendingVmax]).toEqual(['-0.6', '0.3']);
    // Nothing is drawn differently until "Apply".
    expect(state().appliedRender).toEqual(DEFAULT);
  });

  it('measures the asset of the scene without an index, as before', async () => {
    const fetchMock = vi.fn(async () => new Response(JSON.stringify({ '1': { percentile_2: 5, percentile_98: 250, min: 0, max: 255 } }), { status: 200, headers: { 'Content-Type': 'application/json' } }));
    vi.stubGlobal('fetch', fetchMock);
    await state().autoStretch();
    const url = new URL(String((fetchMock.mock.calls[0] as unknown[])[0]), 'http://x');
    expect(url.searchParams.getAll('asset')).toEqual(['visual']);
    expect(url.searchParams.has('op')).toBe(false);
  });
});

// The tile of an index over a mosaic is asked from the selection of the assets the index reads (M5-30b part 3): created once the index is
// applied, shared with the layer that is pinned from it, and the same id wherever the same scenes are listed.
describe('the selection of the assets of an index', () => {
  const ids = ['a1', 'a2', 'a3'];
  const entries = () => ids.map((id) => [id, info(id)] as [string, DownloadedInfo]);
  const plain = () => ({
    [mosaicKeyOf('s2', entries())!]: { tileUrl: '/m/{z}/{x}/{y}?tilesize=512', bounds: [10, 47, 11, 48] as [number, number, number, number], minZoom: 8, maxZoom: 14, order: ids },
  });
  const created = (server: ReturnType<typeof selectionServer>) => server.created.map((c) => ({ items: c.items, assets: c.assets }));

  function openMosaic(server: ReturnType<typeof selectionServer>) {
    vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => (await server.answer(url, init)) ?? new Response('{}', { status: 404 })));
    const items = ids.map((id) => item(id, '2026-07-01'));
    useAppStore.setState({
      items,
      groups: [{ key: ['a'], label: 'a', items }],
      downloaded: Object.fromEntries(entries()),
      selectedIds: [],
      mosaics: plain(),
    });
  }

  beforeEach(() => resetSelections());

  it('is created for the assets the index reads once it is applied, and kept under the key of the pass', async () => {
    const server = selectionServer();
    openMosaic(server);
    apply('NDVI');
    await vi.waitFor(() => expect(state().mosaics[indexKeyOf('s2', ['nir', 'red'], entries())]).toBeDefined());
    expect(created(server)).toEqual([{ items: ids, assets: ['nir', 'red'] }]);
    expect(state().mosaics[indexKeyOf('s2', ['nir', 'red'], entries())]).toMatchObject({ selection: { id: selectionIdOf('s2', ['nir', 'red'], ids) } });
  });

  it('is created once for an index however often the look is applied, and again for another index', async () => {
    const server = selectionServer();
    openMosaic(server);
    apply('NDVI');
    await vi.waitFor(() => expect(created(server)).toHaveLength(1));
    apply('NDWI');
    await vi.waitFor(() => expect(created(server)).toHaveLength(2));
    apply('NDVI');
    await state().loadMosaics();
    expect(created(server).map((c) => c.assets)).toEqual([['nir', 'red'], ['green', 'nir']]);
  });

  it('leaves the pass of the view as it is: the mosaic without an index is not asked again', async () => {
    const server = selectionServer();
    openMosaic(server);
    apply('NDVI');
    await vi.waitFor(() => expect(created(server)).toHaveLength(1));
    expect(server.tilejsonCalls).toEqual([]);
    expect(state().mosaics[mosaicKeyOf('s2', entries())!]).toEqual(plain()[mosaicKeyOf('s2', entries())!]);
  });

  it('is kept as refused when the tiler does not take it, and the index cannot be computed there', async () => {
    const server = selectionServer({ create: () => json({ detail: 'the scenes differ in their unit' }, 422) });
    openMosaic(server);
    apply('NDVI');
    const key = indexKeyOf('s2', ['nir', 'red'], entries());
    await vi.waitFor(() => expect(state().mosaics[key]).toBeNull());
  });

  it('is waited for by "Add to layers", which pins by itself once it is created, with the URL of the selection and the step', async () => {
    const server = selectionServer();
    openMosaic(server);
    apply('NDVI');
    state().addCurrentToLayers();
    await vi.waitFor(() => expect(state().layers).toHaveLength(1));
    const [raster] = state().layers[0].overlays;
    const url = new URL((raster as { tileUrl: string }).tileUrl, 'http://x');
    expect(decodeURIComponent(url.pathname)).toContain(`/mosaic/${selectionIdOf('s2', ['nir', 'red'], ids)}/tiles/`);
    expect(url.searchParams.getAll('op')).toEqual(['band_math']);
    expect(url.searchParams.get('band')).toBe('NDVI');
    expect(url.searchParams.has('item') || url.searchParams.has('asset')).toBe(false);
    expect(state().error).toBeNull();
  });

  it('is refused for a pin with the reason, not with a layer that stays empty', async () => {
    const server = selectionServer({ create: () => json({ detail: 'no' }, 422) });
    openMosaic(server);
    apply('NDVI');
    state().addCurrentToLayers();
    await vi.waitFor(() => expect(state().error).toBe('NDVI cannot be computed here. Start a job in Processing for the whole scenes.'));
    expect(state().layers).toEqual([]);
  });

  it('asks for the assets the expression names, which are the ones of the preset', () => {
    expect(assetsOfExpression('(nir - red) / (nir + red)')).toEqual(['nir', 'red']);
  });
});
