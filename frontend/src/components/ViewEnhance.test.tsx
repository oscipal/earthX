// @vitest-environment jsdom
//
// UI-03d (Otto, 2.11.2026) in the view of scenes: "Enhance contrast" (each band, each channel of a colour picture on its own, from its
// 2nd to its 98th percentile, at once; a second click puts back what was drawn), the histograms of "Scale" with their sliders, and what
// "Add to layers" pins: an index alone, or the whole view. `fetch` answers the statistics of the first scene.

import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { datasetsFrom } from '../datasets';
import { SENTINEL_2_PRESETS } from '../fixtures/indexPresets';
import { useAppStore, type AppState } from '../store';
import type { Collection, DownloadedInfo, StacItem } from '../types';
import { forgetHistograms } from './useHistograms';
import ViewerControls from './ViewerControls';

declare global {
  // eslint-disable-next-line no-var
  var IS_REACT_ACT_ENVIRONMENT: boolean;
}

const collection = (trueColor: boolean): Collection =>
  ({
    id: 'optical',
    title: 'Sentinel-2 L2A',
    'earthx:format': 'cog',
    'earthx:capabilities': { roi: true, time_range: true, band_math: true, interpolation: true },
    'earthx:default_render': { title: 'True colour', assets: ['visual'], rescale: [[0, 3000]], colormap_name: null, expression: null, resampling: 'nearest' },
    'earthx:viewer': { group_by: ['datetime'], min_zoom: 8, max_zoom: 14, browse: 'quicklook', quicklook_nodata_max: null, results_group_by: ['datetime'], overview: 'pyramid' as const, overview_resampling: 'average' as const, overview_substitute: null },
    ...(trueColor ? { 'earthx:true_color': ['red', 'green', 'blue'] } : {}),
    'earthx:index_presets': SENTINEL_2_PRESETS,
  }) as unknown as Collection;

const info = (id: string): DownloadedInfo => ({ datasetId: 'optical', tileUrl: `/collections/optical/items/${id}/tiles/WebMercatorQuad/{z}/{x}/{y}?asset=visual`, bounds: [0, 0, 1, 1], asset: 'visual', minZoom: 8, maxZoom: 14 });
const item = (id: string): StacItem => ({ id, collection: 'optical', bbox: [0, 0, 1, 1], properties: { datetime: '2026-07-01T10:00:00Z' }, assets: {} });

// A histogram of four bins from `low` to `high`, evenly filled.
const histogram = (low: number, high: number) => [[25, 25, 25, 25], [0, 1, 2, 3, 4].map((i) => low + ((high - low) * i) / 4)];
// The minimum and the maximum a tenth of the range beyond the two percentiles.
const band = (p2: number, p98: number) => {
  const [min, max] = [p2 - (p98 - p2) / 10, p98 + (p98 - p2) / 10];
  return { min, max, percentile_2: p2, percentile_98: p98, histogram: histogram(min, max) };
};
// The three channels of the true-colour asset, each of its own spread, and the one band of an index.
const VISUAL = { b1: band(100, 900), b2: band(200, 1200), b3: band(300, 1800) };
const INDEX = { NDVI: band(-0.2, 0.8) };

let container: HTMLDivElement;
let root: Root;
let withHistograms = true;
const fetchMock = vi.fn(async (url: string) => {
  const body = url.includes('op=band_math') ? INDEX : VISUAL;
  const answer = withHistograms ? body : Object.fromEntries(Object.entries(body).map(([k, v]) => [k, { ...v, histogram: undefined }]));
  return new Response(JSON.stringify(answer), { status: 200, headers: { 'Content-Type': 'application/json' } });
});

function mount(over: Partial<AppState> = {}, trueColor = true) {
  const items = [item('s0')];
  act(() => {
    useAppStore.setState({
      datasets: datasetsFrom([collection(trueColor)]),
      datasetId: 'optical',
      items,
      groups: [{ key: ['a'], label: '2026-07-01', items }],
      selectedIds: [],
      downloaded: { s0: info('s0') },
      focusMode: true,
      cropToAoi: false,
      viewAoi: null,
      showDownloaded: true,
      shownImage: null,
      viewLooks: {},
      savedLooks: {},
      appliedRender: { rescale: '0,3000' },
      pendingColormapName: '',
      pendingVmin: '0',
      pendingVmax: '3000',
      pendingChannels: [],
      pendingIndex: '',
      pendingBand: '',
      pendingUnit: 'value',
      enhance: null,
      mosaics: {},
      mapZoom: 12,
      layers: [],
      viewOfLayer: false,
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
  withHistograms = true;
  forgetHistograms();
  fetchMock.mockClear();
  vi.stubGlobal('fetch', fetchMock);
  container = document.createElement('div');
  document.body.append(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
  vi.unstubAllGlobals();
});

const state = () => useAppStore.getState();
const quickButton = (name: string) => [...container.querySelectorAll<HTMLButtonElement>('.vc-quick button')].find((b) => b.textContent === name)!;
const press = async (name: string) => {
  await act(async () => {
    quickButton(name).click();
  });
  await settle();
};
const settle = () =>
  act(async () => {
    await vi.waitFor(() => expect(state().focusLoading).toBe(false));
    await new Promise((r) => setTimeout(r, 10));
  });
const on = (name: string) => quickButton(name).getAttribute('aria-pressed') === 'true';
const hists = () => [...container.querySelectorAll<HTMLElement>('.range-hist')];
const slider = (label: string) => container.querySelector<HTMLInputElement>(`.range-hist input[aria-label="${label}"]`)!;
const field = (label: string) => [...container.querySelectorAll<HTMLLabelElement>('.vc-num')].find((l) => l.querySelector('.sr-only')?.textContent === label)!.querySelector('input')!;
const slide = (input: HTMLInputElement, value: number) =>
  act(() => {
    Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value')!.set!.call(input, String(value));
    input.dispatchEvent(new Event('input', { bubbles: true }));
  });

describe('"Enhance contrast"', () => {
  // Otto, 3.11.2026 (zu #282): like an index, it goes into the fields and is drawn with "Apply".
  const applyButton = () => container.querySelector('.vc-apply') as HTMLButtonElement;

  it('puts the 2nd to the 98th percentile of each channel in the fields and is on, and draws nothing until "Apply"', async () => {
    mount();
    expect(on('Enhance contrast')).toBe(false);
    await press('Enhance contrast');
    expect(state().pendingChannels.map((channel) => channel.percent)).toEqual(Array.from({ length: 3 }, () => ({ low: '2', high: '98' })));
    expect(on('Enhance contrast')).toBe(true);
    expect(state().appliedRender).toEqual({ rescale: '0,3000' });
    expect(applyButton().getAttribute('aria-disabled')).toBeNull();
    await act(async () => {
      applyButton().click();
    });
    await settle();
    // Each channel at its own percentiles: not the one shared range "auto-scale" puts in the fields.
    expect(state().appliedRender.rescale).toBe('100,900;200,1200;300,1800');
    expect(state().appliedRender.rescale).not.toBe('100,1800');
    // Still on: the fields still ask for it, whatever values the percentiles gave.
    expect(on('Enhance contrast')).toBe(true);
  });

  it('puts the fields back as they were with a second click, drawn or not', async () => {
    mount();
    await press('Enhance contrast');
    await press('Enhance contrast');
    expect(state().appliedRender).toEqual({ rescale: '0,3000' });
    expect(state().pendingChannels).toEqual([]);
    expect(state().pendingVmin).toBe('0');
    expect(on('Enhance contrast')).toBe(false);
    // And after "Apply": the second click puts the fields back, the map keeps what "Apply" drew until the next "Apply".
    await press('Enhance contrast');
    await act(async () => {
      applyButton().click();
    });
    await settle();
    await press('Enhance contrast');
    expect(state().appliedRender.rescale).toBe('100,900;200,1200;300,1800');
    expect(state().pendingChannels.some((channel) => channel.percent)).toBe(false);
    expect(on('Enhance contrast')).toBe(false);
  });

  // Otto, 3.11.2026: "Enhance contrast" is for RGB only.
  it('is there for RGB only: not for an index, nor for a band of its own', async () => {
    mount();
    expect(quickButton('Enhance contrast')).toBeDefined();
    await press('NDVI');
    expect(quickButton('Enhance contrast')).toBeUndefined();
    await press('NDVI');
    expect(quickButton('Enhance contrast')).toBeDefined();
    act(() => useAppStore.setState({ pendingBand: 'B04' }));
    expect(quickButton('Enhance contrast')).toBeUndefined();
  });

  it('is off once the fields ask for something else, or a band or an index is picked', async () => {
    mount();
    await press('Enhance contrast');
    act(() => state().setPendingChannelPercent(0, 'low', '5'));
    expect(on('Enhance contrast')).toBe(false);
    act(() => state().setPendingChannelPercent(0, 'low', '2'));
    expect(on('Enhance contrast')).toBe(true);
    await press('NDWI');
    expect(quickButton('Enhance contrast')).toBeUndefined();
    await press('NDWI');
    expect(on('Enhance contrast')).toBe(false);
  });

  it('is only the look: "Add to layers" pins the whole view', async () => {
    mount();
    await press('Enhance contrast');
    await act(async () => {
      await state().applyRender();
    });
    act(() => state().addCurrentToLayers());
    expect(state().layers).toHaveLength(1);
    expect(state().layers[0].restore.indexOnly).toBeUndefined();
    expect(state().layers[0].restore.appliedRender.rescale).toBe('100,900;200,1200;300,1800');
    // The tiles of the layer take one range per channel.
    const raster = state().layers[0].overlays.find((o) => o.kind === 'raster');
    expect(raster && raster.kind === 'raster' ? new URL(raster.tileUrl, 'http://x').searchParams.getAll('rescale') : []).toEqual(['100,900', '200,1200', '300,1800']);
  });
});

describe('"Add to layers" with an index of "Quick processing"', () => {
  // Otto, 10.12.2026: a look of "Quick processing" is pinned as a layer like any other, and what is applied after goes into it.
  it('pins a layer like any other, which follows what is applied in the view', async () => {
    mount();
    await press('NDVI');
    await act(async () => {
      await state().applyRender();
    });
    act(() => state().addCurrentToLayers());
    expect(state().layers[0].restore.indexOnly).toBeUndefined();
    expect(state().layers[0].restore.appliedRender).toMatchObject({ index: 'NDVI' });
    await press('NDVI');
    await act(async () => {
      await state().applyRender();
    });
    expect(state().layers).toHaveLength(1);
    expect(state().layers[0].restore.appliedRender.index).toBeUndefined();
  });
});

describe('the histograms of "Scale"', () => {
  it('are three for the colour picture, one for each channel in its colour, with a row of fields for each', async () => {
    mount();
    await settle();
    await vi.waitFor(() => expect(hists()).toHaveLength(3));
    expect(hists().map((h) => h.className)).toEqual(['range-hist range-hist-red', 'range-hist range-hist-green', 'range-hist range-hist-blue']);
    expect(container.querySelectorAll('.vc-num input')).toHaveLength(6);
    expect(fetchMock.mock.calls.some(([url]) => String(url).includes('histogram_bins=64'))).toBe(true);
  });

  it('move a channel of their own: the slider writes the field of that channel and no other, and a field moves its slider', async () => {
    mount();
    await vi.waitFor(() => expect(hists()).toHaveLength(3));
    slide(slider('green vmin'), 500);
    expect(state().pendingChannels).toEqual([{ vmin: '0', vmax: '3000' }, { vmin: '500', vmax: '3000' }, { vmin: '0', vmax: '3000' }]);
    expect(field('green vmin').value).toBe('500');
    act(() => state().setPendingChannel(2, 'vmax', '1500'));
    expect(slider('blue vmax').value).toBe('1500');
    // The lower slider never passes the upper one.
    slide(slider('green vmin'), 9000);
    expect(state().pendingChannels[1].vmin).toBe('3000');
  });

  // UI-03e (Otto, 3.11.2026): in a colour picture each of the three rows has its own switch "absolute / percentile".
  describe('with a unit for each channel', () => {
    const switches = () => [...container.querySelectorAll<HTMLSelectElement>('.vc-channels .vc-unit')];
    const choose = (label: string, unit: string) =>
      act(() => {
        const select = container.querySelector<HTMLSelectElement>(`select[aria-label="${label}"]`)!;
        Object.getOwnPropertyDescriptor(window.HTMLSelectElement.prototype, 'value')!.set!.call(select, unit);
        select.dispatchEvent(new Event('change', { bubbles: true }));
      });

    it('has a switch in every row, and not the one of the range', async () => {
      mount();
      await vi.waitFor(() => expect(hists()).toHaveLength(3));
      expect(switches().map((s) => s.getAttribute('aria-label'))).toEqual(['red range unit', 'green range unit', 'blue range unit']);
      expect(container.querySelectorAll('select[aria-label="Range unit"]')).toHaveLength(0);
    });

    it('turns one row to percentiles and leaves the other two in values, fields and sliders alike', async () => {
      mount();
      await vi.waitFor(() => expect(hists()).toHaveLength(3));
      choose('green range unit', 'percent');
      expect(switches().map((s) => s.value)).toEqual(['value', 'percent', 'value']);
      expect([field('green low percentile').value, field('green high percentile').value]).toEqual(['2', '98']);
      expect(field('red vmin').value).toBe('0');
      expect(field('blue vmax').value).toBe('3000');
      // The slider of green stands where the 2nd percentile of green's histogram lies; it writes a whole percent into green only.
      const [low, high] = [Number(slider('green vmin').min), Number(slider('green vmin').max)];
      slide(slider('green vmin'), low + (high - low) * 0.25);
      expect(state().pendingChannels[1].percent?.low).toBe('25');
      expect(state().pendingChannels[0].percent).toBeUndefined();
      expect(state().pendingChannels[2].percent).toBeUndefined();
      // The slider of red still writes a value.
      slide(slider('red vmin'), 500);
      expect(state().pendingChannels[0].vmin).toBe('500');
    });

    it('draws the percentiles of that row alone with "Apply": each at its own values', async () => {
      mount();
      await vi.waitFor(() => expect(hists()).toHaveLength(3));
      choose('blue range unit', 'percent');
      await act(async () => {
        await state().applyRender();
      });
      expect(state().appliedRender.rescale).toBe('0,3000;0,3000;300,1800');
      expect(state().appliedRender.percentChannels).toEqual([null, null, { low: '2', high: '98' }]);
    });

    it('is not there for one band: the one switch of the range stays', async () => {
      mount({ pendingBand: 'B04' });
      await settle();
      expect(container.querySelectorAll('.vc-channels')).toHaveLength(0);
      expect(container.querySelectorAll('select[aria-label="Range unit"]')).toHaveLength(1);
    });
  });

  it('is one for an index; "Enhance contrast" moves the sliders of the three channels to the range it draws', async () => {
    mount();
    await press('NDVI');
    await vi.waitFor(() => expect(hists()).toHaveLength(1));
    await press('NDVI');
    await vi.waitFor(() => expect(hists()).toHaveLength(3));
    await press('Enhance contrast');
    // In percentiles, the fields keep 2 and 98; each slider stands outside the bars in the range (Otto, 24.11.2026): red's 2nd percentile
    // (39.2) lies in its first bar (20–260, middle 140), so the slider stands at that bar's left edge; blue's 98th (1914) in its last
    // (1500–1950, middle 1725), so at its right edge.
    expect(state().pendingChannels.map((channel) => channel.percent)).toEqual(Array.from({ length: 3 }, () => ({ low: '2', high: '98' })));
    expect(Number(slider('red vmin').value)).toBeCloseTo(20, 5);
    expect(Number(slider('blue vmax').value)).toBeCloseTo(1950, 5);
  });

  it('write whole percents in percentiles', async () => {
    mount({ pendingUnit: 'percent', pendingPercentLow: '2', pendingPercentHigh: '98' });
    await press('NDVI');
    act(() => state().setPendingUnit('percent'));
    await vi.waitFor(() => expect(hists()).toHaveLength(1));
    slide(slider('vmin'), -0.3 + 0.25 * 1.2);
    expect(state().pendingPercentLow).toBe('25');
  });

  it('are not there where the statistics have none, and the fields are as before', async () => {
    withHistograms = false;
    mount({}, false);
    await settle();
    await new Promise((r) => setTimeout(r, 20));
    expect(hists()).toHaveLength(0);
    expect(container.querySelectorAll('.vc-num input')).toHaveLength(2);
  });
});

describe('a reversed colormap (UI-03d)', () => {
  it('is drawn, kept by "Apply to all" and pinned with the layer as the tiler\'s name with "_r"', async () => {
    mount();
    await press('NDVI');
    act(() => state().setPendingColormapName('rdylgn_r'));
    await act(async () => {
      await state().applyRender();
    });
    expect(state().appliedRender.colormapName).toBe('rdylgn_r');
    await act(async () => {
      await state().saveViewLook();
    });
    expect(state().savedLooks.optical).toMatchObject({ colormapName: 'rdylgn_r' });
    act(() => state().addCurrentToLayers());
    const raster = state().layers[0].overlays.find((o) => o.kind === 'raster');
    expect(raster && raster.kind === 'raster' ? new URL(raster.tileUrl, 'http://x').searchParams.get('colormap_name') : null).toBe('rdylgn_r');
  });
});
