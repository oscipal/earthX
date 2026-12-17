// @vitest-environment jsdom
//
// UI-13 F7 (Otto, 09.12.2026; replaces the entry "Results" of NM4-59): the search results are never in the layer manager.
// They lie over every pinned layer; the eye in the head of the results list is their switch on the map.

import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import App from './App';
import { HIDE_RESULTS_TIP, SHOW_RESULTS_TIP } from './components/ResultsEye';
import { datasetsFrom } from './datasets';
import { bboxToPolygon } from './geoUtils';
import { resetJobs, useProcessingStore } from './processingStore';
import { useAppStore } from './store';
import type { Collection, StacItem } from './types';
import { tipOf } from './fixtures/tips';

vi.mock('./components/MapView', () => ({ default: () => null }));

declare global {
  // eslint-disable-next-line no-var
  var IS_REACT_ACT_ENVIRONMENT: boolean;
}

const DATASET = 'optical';
const COLLECTION = {
  id: DATASET,
  title: 'Optical imagery',
  'earthx:format': 'cog',
  'earthx:capabilities': { roi: true, time_range: true, band_math: true, interpolation: true },
  'earthx:default_render': { title: 'True colour', assets: ['visual'], rescale: [[0, 3000]], colormap_name: null, expression: null, resampling: 'nearest' },
  'earthx:viewer': { group_by: ['datetime'], min_zoom: 8, max_zoom: 14, browse: 'quicklook', quicklook_nodata_max: null, results_group_by: ['datetime'], overview: 'substitute' as const, overview_resampling: null, overview_substitute: 'not-in-the-list' },
} as unknown as Collection;

function scene(id: string, day: string): StacItem {
  const bbox: [number, number, number, number] = [10, 50, 11, 51];
  return { id, collection: DATASET, bbox, geometry: bboxToPolygon(bbox), properties: { datetime: `${day}T10:00:00Z` }, assets: {} };
}
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
  if (url === '/stac/collections?entry=full&limit=1000') return json({ collections: [COLLECTION] });
  if (url === '/stac/search' && init?.method === 'POST') return json({ features: [scene('a0', '2026-07-24'), scene('b0', '2026-07-25')], numberReturned: 2, links: [] });
  return json({ detail: 'not found' }, 404);
});

let container: HTMLDivElement;
let root: Root;
const state = () => useAppStore.getState();
const click = (el: Element) => act(() => el.dispatchEvent(new MouseEvent('click', { bubbles: true })));
const flush = () => act(async () => { for (let i = 0; i < 40; i++) await Promise.resolve(); });

// The rows of the layer manager, top to bottom, by name.
const rowNames = () => [...container.querySelectorAll('.layer-manager .layer-row')].map((row) => row.querySelector('[data-col="name"]')?.textContent);
const rowOf = (name: string) => [...container.querySelectorAll('.layer-manager .layer-row')].find((row) => row.querySelector('[data-col="name"]')?.textContent === name)!;
const eye = () => container.querySelector<HTMLButtonElement>('.results-head-switches [data-col="eye"]')!;

function pin(name: string) {
  act(() =>
    state().pinDerivedLayer({
      name,
      derived: 'result',
      overlays: [{ kind: 'raster', tileUrl: `https://t/${name}/{z}/{x}/{y}`, bounds: [10, 50, 11, 51], minZoom: 0, maxZoom: 14 }],
      itemIds: [],
      cropToAoi: false,
    }),
  );
}

beforeEach(async () => {
  globalThis.IS_REACT_ACT_ENVIRONMENT = true;
  localStorage.clear();
  resetJobs();
  vi.stubGlobal('fetch', fetchMock);
  container = document.createElement('div');
  document.body.append(container);
  root = createRoot(container);
  act(() => root.render(<App />));
  await flush();
  useAppStore.setState({
    dock: 'controls', datasets: datasetsFrom([COLLECTION]), selectedDatasetIds: [DATASET], datasetId: DATASET, aoi: bboxToPolygon([10.1, 50.1, 10.2, 50.2]),
    dateFrom: '', dateTo: '', sections: [], openSectionId: null, items: [], groups: [], selectedIds: [], layers: [], searchContext: null,
    focusMode: false, error: null, notice: null, resultsOnMap: true,
  });
  useProcessingStore.setState({ open: false, jobs: [] });
  await act(() => state().runSearch());
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
  resetJobs();
  localStorage.clear();
  vi.unstubAllGlobals();
});

describe('the layer manager with search results', () => {
  it('has no row for them, and its count is that of the pinned layers', () => {
    act(() => useAppStore.setState({ dock: 'layers' }));
    expect(rowNames()).toEqual([]);
    expect(container.querySelector('.layer-manager .results-row')).toBeNull();
    expect(container.querySelector('.layer-manager')?.textContent).not.toContain('Search results');
    expect(container.querySelector('.layer-manager .results-head > div')?.textContent).toBe('0');
  });

  it('lists the pinned layers alone, the newest on top, and ▲/▼ move them among themselves', () => {
    act(() => useAppStore.setState({ dock: 'layers' }));
    pin('Job one');
    pin('Job two');
    expect(rowNames()).toEqual(['Job two', 'Job one']);
    expect(rowOf('Job two').querySelector<HTMLButtonElement>('[data-col="up"]')!.disabled).toBe(true);
    click(rowOf('Job two').querySelector<HTMLButtonElement>('[data-col="down"]')!);
    expect(rowNames()).toEqual(['Job one', 'Job two']);
    expect(rowOf('Job two').querySelector<HTMLButtonElement>('[data-col="down"]')!.disabled).toBe(true);
  });

  it('has no "to top" in the head of the results list', () => {
    act(() => useAppStore.setState({ dock: 'results' }));
    expect(container.querySelector('.results-head-switches')?.querySelectorAll('button')).toHaveLength(1);
    expect(container.querySelector('[aria-label="Put search results on top of the layers"]')).toBeNull();
  });
});

describe('the eye of the search results', () => {
  beforeEach(() => act(() => useAppStore.setState({ dock: 'results' })));

  it('is the switch of the results on the map, with what a click does in its tooltip', () => {
    expect(eye().getAttribute('aria-pressed')).toBe('true');
    expect(tipOf(eye())).toBe(HIDE_RESULTS_TIP);
    click(eye());
    expect(state().resultsOnMap).toBe(false);
    expect(eye().getAttribute('aria-pressed')).toBe('false');
    expect(tipOf(eye())).toBe(SHOW_RESULTS_TIP);
    expect(eye().querySelector('svg.lucide-eye-off')).not.toBeNull();
    click(eye());
    expect(state().resultsOnMap).toBe(true);
  });

  it('follows the exceptions: a tick opens it, a search opens it', async () => {
    const pressed = () => eye().getAttribute('aria-pressed');
    click(eye());
    expect(pressed()).toBe('false');
    act(() => state().toggleSelected('b0'));
    expect(pressed()).toBe('true');
    click(eye());
    await act(() => state().runSearch());
    await flush();
    act(() => useAppStore.setState({ dock: 'results' }));
    expect(pressed()).toBe('true');
  });

  it('leaves the pinned layers alone', () => {
    pin('Job one');
    click(eye());
    expect(state().layers.map((l) => l.name)).toEqual(['Job one']);
    expect(state().layers[0].visible).toBe(true);
  });
});
