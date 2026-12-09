// @vitest-environment jsdom
//
// NM4-65 (Otto, 1.11.2026): "Verschiedene Layer haben verschiedene Boxen. Das darf nicht sein." A layer opened from the layer
// manager has the box of every layer — its name (with the date), the red x, the fields, "Apply" and "Apply to all" in one row,
// as before — and none of the actions of the search (pin, process, change image, clear). A view that is still open from the search keeps
// all of it, also once its image is pinned. In the settings bar (UI-03a) the layer's actions are its download.

import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { datasetsFrom } from '../datasets';
import type { MapLayer } from '../layers';
import { useAppStore } from '../store';
import type { Collection, DownloadedInfo, StacItem } from '../types';
import ViewActions from './ViewActions';
import ViewerControls from './ViewerControls';

vi.mock('./MapView', () => ({ default: () => null }));

declare global {
  // eslint-disable-next-line no-var
  var IS_REACT_ACT_ENVIRONMENT: boolean;
}

const collection = {
  id: 'optical',
  title: 'Optical',
  'earthx:format': 'cog',
  'earthx:capabilities': { roi: true, time_range: true, band_math: true, interpolation: true },
  'earthx:default_render': { title: 'Colour', assets: ['band'], rescale: [[0, 3000]], colormap_name: null, expression: null, resampling: 'nearest' },
  'earthx:viewer': { group_by: ['datetime'], min_zoom: 8, max_zoom: 14, browse: 'quicklook', quicklook_nodata_max: null, results_group_by: ['datetime'], overview: 'pyramid' as const, overview_resampling: 'average' as const, overview_substitute: null },
} as unknown as Collection;
const info: DownloadedInfo = { datasetId: 'optical', tileUrl: '/collections/optical/items/s0/tiles/WebMercatorQuad/{z}/{x}/{y}?asset=band', bounds: [0, 0, 1, 1], asset: 'band', minZoom: 8, maxZoom: 14 };
const scene: StacItem = { id: 's0', collection: 'optical', bbox: [0, 0, 1, 1], properties: { datetime: '2026-07-01T10:00:00Z' }, assets: {} };

const layer = (): MapLayer => ({
  id: 'L1',
  name: 'Optical · crop',
  date: '2026-07-01',
  visible: true,
  opacity: 0.6,
  overlays: [],
  restore: {
    focusMode: true,
    downloaded: { s0: info },
    appliedRender: { rescale: '0,3000' },
    activeGroupIndex: 0,
    selectedIds: ['s0'],
    itemIds: ['s0'],
    groupItemIds: [['s0']],
    aoi: null,
    cropToAoi: false,
    datasetId: 'optical',
  },
});

let container: HTMLDivElement;
let root: Root;
const state = () => useAppStore.getState();

function mount(viewOfLayer: boolean, layers: MapLayer[] = [layer()]) {
  act(() => {
    useAppStore.setState({
      datasets: datasetsFrom([collection]),
      datasetId: 'optical',
      items: [scene],
      groups: [{ key: ['a'], label: 'a', items: [scene] }],
      selectedIds: [],
      downloaded: { s0: info },
      focusMode: true,
      cropToAoi: false,
      showDownloaded: true,
      shownImage: null,
      viewLooks: {},
      savedLooks: {},
      appliedRender: { rescale: '0,3000' },
      pendingColormapName: '',
      pendingVmin: '0',
      pendingVmax: '3000',
      pendingIndex: '',
      layers,
      viewLayerId: 'L1',
      viewOfLayer,
      mosaics: {},
      focusLoading: false,
      pinLoading: false,
      dock: null,
    });
    root.render(
      <>
        <ViewerControls />
        {!useAppStore.getState().viewOfLayer && <ViewActions />}
      </>,
    );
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

const labels = () => [...container.querySelectorAll('.vc-field > span')].map((s) => s.textContent);
const actions = () => [...container.querySelectorAll('.vc-actions > *, .view-actions > *')].map((b) => b.textContent?.trim());
const buttons = () => [...container.querySelectorAll('.vc-buttons button')].map((b) => b.textContent?.trim());

describe('a layer opened from the layer manager', () => {
  beforeEach(() => mount(true));

  // Otto, 2.11.2026: the actions of a layer, not those of the search.
  it('has the actions of a layer and none of the search: no pinning of the view, no "Back to search results", no "Clear"', () => {
    expect(actions()).toEqual(['Process', 'Download', 'Add current view to layers', '']);
    const text = container.textContent!;
    for (const gone of ['Add to layers', 'Add all to layers', 'Back to search results', 'Clear', 'Download crop']) expect(text, gone).not.toContain(gone);
  });

  it('has the head of every layer: its name with the date, in the style of a title, the date without arrows, and the red x', () => {
    expect(container.querySelector('.vc-title')!.textContent).toBe('Optical · crop · 2026-07-01');
    expect(container.querySelector('.vc-title')!.hasAttribute('data-tip')).toBe(false); // no tooltip at the name of a layer (Otto, 4.11.2026)
    expect(container.querySelectorAll('.vc-head .close-x')).toHaveLength(1);
    expect(container.querySelector('.vc-head .close-x')!.getAttribute('data-tip')).toBe('Close');
    // The place of the time step of the view holds the date of the layer and no arrows; no dataset box, no eye of the view: the layer has its own eye in the manager.
    expect(container.querySelector('.vc-step-text')!.textContent).toBe('2026-07-01');
    expect(container.querySelectorAll('.vc-step')).toHaveLength(0);
    expect(container.querySelector('.vc-dataset, .vc-head button[aria-label$=" image"]')).toBeNull();
  });

  // Otto, 1.11.2026 (NM4-54 part 5): the box of a layer of scenes is the box of a result: the fields, the opacity and the buttons in one place.
  it('has the fields, the opacity and the buttons of the settings of any layer, in that order', () => {
    expect(labels()).toEqual(['Band', 'Scale', 'vmin', 'vmax', 'Colormap', 'Opacity']);
    expect(buttons()).toEqual(['Auto-scale', 'Apply', 'Save']);
    const box = container.querySelector('.scene-view')!;
    expect([...box.children].map((c) => c.className.split(' ')[0])).toEqual(['vc-head', 'insp-body']);
    expect([...container.querySelector('.vc-render')!.children].map((c) => c.className.split(' ')[0])).toEqual(['vc-field', 'vc-field', 'vc-field', 'vc-opacity', 'vc-buttons']);
    expect(container.querySelectorAll('.vc-opacity input[type="range"]')).toHaveLength(1);
  });

  it('changes the opacity of the layer from its box', () => {
    const slider = container.querySelector<HTMLInputElement>('.vc-opacity input[type="range"]')!;
    act(() => {
      Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value')!.set!.call(slider, '0.5');
      slider.dispatchEvent(new Event('input', { bubbles: true }));
    });
    expect(state().layers[0].opacity).toBe(0.5);
  });

  it('closes with the x: the view goes, the layer stays', () => {
    act(() => container.querySelector<HTMLButtonElement>('.vc-head .close-x')!.click());
    expect(state().focusMode).toBe(false);
    expect(state().layers.map((l) => l.id)).toEqual(['L1']);
  });

  it('is the same box for a layer that is a crop and for one that is not', () => {
    const crop = layer();
    crop.restore = { ...crop.restore, cropToAoi: true, aoi: { type: 'Polygon', coordinates: [[[0, 0], [1, 0], [1, 1], [0, 0]]] } };
    act(() => useAppStore.setState({ cropToAoi: true, viewAoi: crop.restore.aoi, layers: [crop] }));
    expect(actions()).toEqual(['Process', 'Download', 'Add current view to layers', '']);
    expect(labels()).toEqual(['Band', 'Scale', 'vmin', 'vmax', 'Colormap', 'Opacity']);
    expect(buttons()).toEqual(['Auto-scale', 'Apply', 'Save']);
  });
});

describe('a view that is still open from the search', () => {
  it('keeps all of it with no layer, and with its image pinned', () => {
    mount(false, []);
    expect(actions()).toContain('Add to layers');
    expect(container.querySelector('.vc-stepper')).not.toBeNull();
    mount(false);
    expect(actions()).toContain('Add to layers');
    expect(container.textContent).toContain('Add to layers');
    expect(container.querySelectorAll('.vc-head .close-x')).toHaveLength(1);
    expect(actions()).toContain('Back to search results');
    expect(container.querySelector('.vc-title')!.textContent).not.toContain('2026-07-01 ·');
  });
});

// Otto, 1.11.2026: "es sollte auch die Box der Layer verschwinden, wenn ich wieder ein Result anklicke und die Box der Results
// erscheint".
describe('a click on a search result while a layer is open from the layer manager', () => {
  const item2: StacItem = { ...scene, id: 's9' };

  it('closes the box of the layer, so that the box of the results takes its place; the layer stays', () => {
    mount(true);
    act(() => useAppStore.setState({ items: [scene, item2], groups: [{ key: ['a'], label: 'a', items: [scene, item2] }] }));
    expect(state().focusMode).toBe(true);
    act(() => state().toggleSelected('s9'));
    expect(state().selectedIds).toEqual(['s9']);
    expect(state().focusMode).toBe(false);
    expect(state().viewOfLayer).toBe(false);
    expect(state().viewLayerId).toBeNull();
    // `App` shows the box of a view only while `focusMode` holds.
    expect(state().layers.map((l) => l.id)).toEqual(['L1']);
  });

  it('does so for "Select all" and a whole group too', () => {
    mount(true);
    act(() => useAppStore.setState({ items: [scene, item2], groups: [{ key: ['a'], label: 'a', items: [scene, item2] }], activeGroupIndex: 0 }));
    act(() => state().selectAllInActiveGroup());
    expect(state().focusMode).toBe(false);
  });

  it('does not for taking a tick off: nothing was clicked that the results show', () => {
    mount(true);
    act(() => useAppStore.setState({ items: [scene, item2], selectedIds: ['s9'] }));
    act(() => state().toggleSelected('s9'));
    expect(state().focusMode).toBe(true);
  });

  it('leaves a view that is still open from the search as it is, with the tick beside it', () => {
    mount(false);
    act(() => useAppStore.setState({ items: [scene, item2], groups: [{ key: ['a'], label: 'a', items: [scene, item2] }] }));
    act(() => state().toggleSelected('s9'));
    expect(state().focusMode).toBe(true);
    expect(actions()).toContain('Add to layers');
  });
});
