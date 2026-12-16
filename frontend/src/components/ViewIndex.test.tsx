// @vitest-environment jsdom
//
// The presets of the view of scenes (NM4-14b, review of Otto 31.10.2026), since UI-03d buttons in "Quick processing" (Otto, 2.11.2026):
// into the fields and drawn with "Apply" (Otto, 3.11.2026), on or off, the tooltip with the formula, the short note where the index
// cannot be drawn (and its explanation).

import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import CSS from '../index.css?raw';
import { datasetsFrom } from '../datasets';
import { SENTINEL_2_PRESETS } from '../fixtures/indexPresets';
import { indexKeyOf, mosaicKeyOf } from '../mosaic';
import { SHORT_COLORMAPS } from '../colormaps';
import { useAppStore, type AppState } from '../store';
import type { Collection, DownloadedInfo, StacItem } from '../types';
import ViewerControls from './ViewerControls';
import { tipOf } from '../fixtures/tips';

declare global {
  // eslint-disable-next-line no-var
  var IS_REACT_ACT_ENVIRONMENT: boolean;
}

const collection = (presets: unknown[] | null, trueColor = true): Collection =>
  ({
    id: 'optical',
    title: 'Sentinel-2 L2A',
    'earthx:format': 'cog',
    'earthx:capabilities': { roi: true, time_range: true, band_math: true, interpolation: true },
    'earthx:default_render': { title: 'True colour', assets: ['visual'], rescale: [[0, 3000]], colormap_name: null, expression: null, resampling: 'nearest' },
    'earthx:viewer': { group_by: ['datetime'], min_zoom: 8, max_zoom: 14, browse: 'quicklook', quicklook_nodata_max: null, results_group_by: ['datetime'], overview: 'pyramid' as const, overview_resampling: 'average' as const, overview_substitute: null },
    ...(trueColor ? { 'earthx:true_color': ['red', 'green', 'blue'] } : {}),
    ...(presets ? { 'earthx:index_presets': presets } : {}),
  }) as unknown as Collection;

const info = (id: string): DownloadedInfo => ({ datasetId: 'optical', tileUrl: `/collections/optical/items/${id}/tiles/WebMercatorQuad/{z}/{x}/{y}?asset=visual`, bounds: [0, 0, 1, 1], asset: 'visual', minZoom: 8, maxZoom: 14 });
const item = (id: string): StacItem => ({ id, collection: 'optical', bbox: [0, 0, 1, 1], properties: { datetime: '2026-07-01T10:00:00Z' }, assets: {} });

let container: HTMLDivElement;
let root: Root;

// `null`: a collection with no field (a backend before NM4-14a).
function mount(presets: unknown[] | null = SENTINEL_2_PRESETS, over: Partial<AppState> = {}) {
  const items = [item('s0'), item('s1')];
  act(() => {
    useAppStore.setState({
      datasets: datasetsFrom([collection(presets)]),
      datasetId: 'optical',
      items,
      groups: [{ key: ['a'], label: '2026-07-01', items }],
      selectedIds: [],
      downloaded: { s0: info('s0'), s1: info('s1') },
      focusMode: true,
      cropToAoi: true,
      showDownloaded: true,
      shownImage: null,
      viewLooks: {},
      savedLooks: {},
      appliedRender: { rescale: '0,3000' },
      pendingColormapName: '',
      pendingVmin: '0',
      pendingVmax: '3000',
      pendingIndex: over.appliedRender?.index ?? '',
      pendingBand: '',
      pendingChannels: [],
      pendingUnit: 'value',
      enhance: null,
      mosaics: {},
      mapZoom: 12,
      layers: [],
      focusLoading: false,
      pinLoading: false,
      dock: null,
      ...over,
    });
    root.render(<ViewerControls />);
  });
}

beforeEach(() => {
  globalThis.IS_REACT_ACT_ENVIRONMENT = true;
  vi.stubGlobal('fetch', vi.fn(async () => new Response('{}', { status: 404 })));
  container = document.createElement('div');
  document.body.append(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
  vi.unstubAllGlobals();
});

const field = () => [...container.querySelectorAll<HTMLLabelElement>('.vc-render label')].find((l) => l.querySelector('span')?.textContent === 'Band') ?? null;
const select = () => field()?.querySelector('select') as HTMLSelectElement;
const colormapSelect = () => [...container.querySelectorAll<HTMLLabelElement>('.vc-render label')].find((l) => l.querySelector('span')?.textContent === 'Colormap')!.querySelector('select')!;
const note = () => container.querySelector<HTMLElement>('.hint.warn[role="status"]');
const apply = () => act(() => (container.querySelector('.vc-apply') as HTMLButtonElement).dispatchEvent(new MouseEvent('click', { bubbles: true })));
const choose = (value: string) =>
  act(() => {
    Object.getOwnPropertyDescriptor(window.HTMLSelectElement.prototype, 'value')!.set!.call(select(), value);
    select().dispatchEvent(new Event('change', { bubbles: true }));
  });

const quick = () => [...container.querySelectorAll<HTMLButtonElement>('.vc-quick button')];
const quickButton = (name: string) => quick().find((b) => b.textContent === name)!;
const press = async (name: string) => {
  await act(async () => {
    quickButton(name).click();
  });
};
const pressed = () => quick().filter((b) => b.getAttribute('aria-pressed') === 'true').map((b) => b.textContent);

describe('"Quick processing" (UI-03d, Otto, 2.11.2026)', () => {
  it('has the presets of the dataset in the order of the registry and "Enhance contrast", none of them on', () => {
    mount();
    expect(quick().map((b) => b.textContent)).toEqual(['NDVI', 'NDWI', 'NDSI', 'NBR', 'EVI', 'Enhance contrast']);
    expect(pressed()).toEqual([]);
  });

  it('stands under "Display"; the actions are in the block at the bottom (UI-13 F6)', () => {
    mount();
    expect([...container.querySelectorAll('.insp-heading')].map((h) => h.textContent)).toEqual(['Display', 'Quick processing']);
  });

  it('has three in a row, in two rows', () => {
    expect(CSS).toMatch(/\.inspector \.vc-quick \{[^}]*grid-template-columns: repeat\(3, minmax\(0, 1fr\)\)/u);
  });

  it('leaves the presets out of the dropdown "Band": the original and its bands only', () => {
    mount();
    expect([...select().options].map((o) => o.textContent)).toEqual(['RGB']);
    expect(select().value).toBe('');
    expect(tipOf(field()!)).toBe('This image has one band');
  });

  it.each([
    ['an empty list (the DEM)', []],
    ['no field (a backend before NM4-14a)', null],
  ])('has "Enhance contrast" alone for a dataset with %s', (_, presets) => {
    mount(presets);
    expect(quick().map((b) => b.textContent)).toEqual(['Enhance contrast']);
  });

  // Otto, 3.11.2026: only what applies; the elevation model has no index and no colour picture.
  it('is not there for a dataset without presets and without a colour picture', () => {
    mount([], { datasets: datasetsFrom([collection([], false)]) });
    expect(container.querySelector('.insp-heading')).not.toBeNull();
    expect(quick()).toEqual([]);
    expect([...container.querySelectorAll('.insp-heading')].map((h) => h.textContent)).toEqual(['Display']);
    // Counter-check: with a colour picture "Enhance contrast" is there.
    mount([]);
    expect(quick().map((b) => b.textContent)).toEqual(['Enhance contrast']);
  });

  it('says what an index is in the tooltip: title and formula', () => {
    mount();
    expect(tipOf(quickButton('NDVI'))).toContain('Normalized Difference Vegetation Index: (N - R)/(N + R). Formula: Awesome Spectral Indices.');
    expect(tipOf(quickButton('NDWI'))).toContain('(McFeeters 1996)');
    expect(tipOf(quickButton('Enhance contrast'))).toContain('2nd to the 98th percentile');
  });

  // Otto, 3.11.2026: an index goes into the fields and is drawn with "Apply", as a band is.
  it('puts an index into the fields and on, and "Apply" draws it with no job; a second click and "Apply" give the picture of the dataset', async () => {
    mount();
    const applyButton = () => container.querySelector('.vc-apply') as HTMLButtonElement;
    await press('NDWI');
    expect(pressed()).toEqual(['NDWI']);
    // Counter-check: nothing is drawn before "Apply", which is open.
    expect(useAppStore.getState().appliedRender).toEqual({ rescale: '0,3000' });
    expect(applyButton().getAttribute('aria-disabled')).toBeNull();
    apply();
    expect(useAppStore.getState().appliedRender).toEqual({ index: 'NDWI', colormapName: 'rdbu', rescale: '-1,1' });
    expect(applyButton().getAttribute('aria-disabled')).toBe('true');
    // The field "Band" says what is drawn, and the index is no band to pick there.
    expect(select().value).toBe('index:NDWI');
    expect([...select().options].find((o) => o.value === 'index:NDWI')!.disabled).toBe(true);
    // No request but the statistics and the selection of the mosaic for the assets of the index: no job is placed.
    const calls = vi.mocked(fetch).mock.calls.map(([url]) => String(url));
    expect(calls.every((url) => url.includes('/statistics') || url.endsWith('/colormaps') || /\/collections\/[^/]+\/mosaic$/.test(url))).toBe(true);
    await press('NDWI');
    expect(pressed()).toEqual([]);
    expect(useAppStore.getState().appliedRender.index).toBe('NDWI');
    apply();
    expect(useAppStore.getState().appliedRender).toEqual({ rescale: '0,3000' });
    expect(select().value).toBe('');
  });

  it('takes one index at a time: another one puts the first away', async () => {
    mount();
    await press('NDVI');
    await press('EVI');
    expect(pressed()).toEqual(['EVI']);
    apply();
    expect(useAppStore.getState().appliedRender.index).toBe('EVI');
  });

  it('is put away by a band picked in the dropdown', async () => {
    mount(SENTINEL_2_PRESETS, { items: [{ ...item('s0'), assets: { red: { href: 'r.tif', type: 'image/tiff; application=geotiff; profile=cloud-optimized', 'eo:bands': [{ name: 'red' }] } } }, item('s1')] as StacItem[] });
    await press('NDVI');
    choose('band:red');
    expect(pressed()).toEqual([]);
  });

  it('shows the colormap and the range of the preset in the fields, and a colormap to choose where the dataset draws RGB', async () => {
    mount();
    expect([...colormapSelect().options].map((o) => o.textContent)).toEqual(['— none —']);
    await press('NDWI');
    expect(colormapSelect().value).toBe('rdbu');
    // The few of the field and "More…" (UI-03d); the whole list is the tiler's.
    expect([...colormapSelect().options].map((o) => o.textContent)).toEqual(['— none —', ...SHORT_COLORMAPS, 'More…']);
    expect(SHORT_COLORMAPS).toContain('rdbu');
    const [vmin, vmax] = container.querySelectorAll<HTMLInputElement>('.vc-num input');
    expect([vmin.value, vmax.value]).toEqual(['-1', '1']);
  });
});

describe('"Apply to all" with indices of one range (Otto, 1.11.2026)', () => {
  const applyAll = () => [...container.querySelectorAll<HTMLButtonElement>('.vc-buttons button')].find((b) => b.textContent?.trim() === 'Apply to all')!;
  const locked = () => applyAll().getAttribute('aria-disabled') === 'true';
  // Two images (two time steps), each of one scene.
  const twoImages = () => {
    const items = [item('s0'), item('s1')];
    mount(SENTINEL_2_PRESETS, { items, groups: [{ key: ['a'], label: 'a', items: [items[0]] }, { key: ['b'], label: 'b', items: [items[1]] }] });
  };

  it('is open when the image shown has another index than the other image, though NDVI and EVI are drawn alike', () => {
    twoImages();
    act(() => useAppStore.getState().chooseViewIndex('NDVI'));
    act(() => void useAppStore.getState().applyRender());
    act(() => useAppStore.getState().stepImage(1));
    act(() => useAppStore.getState().chooseViewIndex('EVI'));
    act(() => void useAppStore.getState().applyRender());
    expect(useAppStore.getState().appliedRender).toMatchObject({ index: 'EVI', colormapName: 'rdylgn', rescale: '-1,1' });
    expect(locked()).toBe(false);
  });

  it('is locked again once every image shows it, and for any other of the three the moment it is chosen', () => {
    twoImages();
    act(() => useAppStore.getState().chooseViewIndex('NDVI'));
    act(() => void useAppStore.getState().saveViewLook());
    expect(locked()).toBe(true);
    // Chosen but not applied: "Apply to all" takes what the fields hold, so it has something to do.
    act(() => useAppStore.getState().chooseViewIndex('NBR'));
    expect(locked()).toBe(false);
    expect(tipOf(applyAll())).toContain('Draw every image of this dataset with these values');
  });
});

describe('the note under the settings', () => {
  const none = () => expect(note()).toBeNull();

  it('is not there without an index, wherever the map is', () => {
    mount(SENTINEL_2_PRESETS, { mapZoom: 2 });
    none();
    mount(null, { mapZoom: 2 });
    none();
  });

  it('asks to zoom in where the map is too far out, and says why in its tooltip', () => {
    mount(SENTINEL_2_PRESETS, { mapZoom: 5, appliedRender: { index: 'NDVI', colormapName: 'rdylgn', rescale: '-1,1' } });
    expect(note()!.textContent).toBe('Zoom in to compute NDVI');
    expect(tipOf(note()!)).toBe('The quick calculation starts at the zoom where the image does. For whole scenes start a job in Processing.');
    expect(select().value).toBe('index:NDVI'); // the choice stays
  });

  it('is gone once the map is zoomed in, and comes back when it is zoomed out again', () => {
    const render = { index: 'NDVI', colormapName: 'rdylgn', rescale: '-1,1' };
    mount(SENTINEL_2_PRESETS, { mapZoom: 5, appliedRender: render });
    act(() => useAppStore.setState({ mapZoom: 9 }));
    none();
    act(() => useAppStore.setState({ mapZoom: 4 }));
    expect(note()!.textContent).toBe('Zoom in to compute NDVI');
  });

  it('names the index drawn, and is there the moment it is drawn out of reach', async () => {
    mount(SENTINEL_2_PRESETS, { mapZoom: 5 });
    none();
    await press('NDWI');
    none(); // in the fields, not drawn yet
    apply();
    expect(note()!.textContent).toBe('Zoom in to compute NDWI');
    expect(note()!.closest('.insp-section')!.querySelector('.insp-heading')!.textContent).toBe('Quick processing');
  });

  it('says it cannot be computed where the tiler did not take the selection for the assets of the index, at any zoom', () => {
    const ids = Array.from({ length: 4 }, (_, i) => `S2_${i}`);
    const items = ids.map(item);
    const downloaded = Object.fromEntries(ids.map((id) => [id, info(id)]));
    const entries = ids.map((id) => [id, downloaded[id]] as [string, DownloadedInfo]);
    mount(SENTINEL_2_PRESETS, {
      items,
      groups: [{ key: ['a'], label: 'a', items }],
      downloaded,
      mosaics: {
        [mosaicKeyOf('optical', entries)!]: { tileUrl: '/m/{z}/{x}/{y}', bounds: [0, 0, 1, 1], minZoom: 8, maxZoom: 14, order: ids },
        [indexKeyOf('optical', ['nir', 'red', 'blue'], entries)]: null,
      },
      mapZoom: 14,
      appliedRender: { index: 'EVI', colormapName: 'rdylgn', rescale: '-1,1' },
    });
    expect(note()!.textContent).toBe('EVI cannot be computed here');
    expect(tipOf(note()!)).toContain('start a job in Processing');
    expect(select().value).toBe('index:EVI');
  });

  it('is one short line, no more than a sentence', () => {
    mount(SENTINEL_2_PRESETS, { mapZoom: 5, appliedRender: { index: 'NDVI', colormapName: 'rdylgn', rescale: '-1,1' } });
    expect(note()!.textContent!.length).toBeLessThan(40);
  });
});

describe('the layout (the CSS the view is made with)', () => {
  it('colours the yellow note with the token of the warning, which is a darker yellow on the light theme', () => {
    expect(CSS).toMatch(/\.hint\.warn \{\s*color: var\(--accent-2\);/u);
    expect(CSS).not.toMatch(/#8a5a00/u);
  });
});
