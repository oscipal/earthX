// @vitest-environment jsdom
// The layers kept across a reload, tied to the store of the page (M6-39): they come back below those on the page, a vector layer asks for
// its style again, and "Sign out" takes them off the page. Synthetic layers only.

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { keepLayersOfPage } from './keptLayers';
import type { MapLayer } from './layers';
import { ACCOUNT_LAYERS_KEY, forgetAccountLayers, LAYERS_KEY, stopKeepingLayers } from './layerStore';
import { useAppStore } from './store';

const INITIAL = useAppStore.getState();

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
  window.localStorage.clear();
  fetcher = vi.fn(async () => new Response(null, { status: 404 }));
  vi.stubGlobal('fetch', fetcher);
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
    keepLayersOfPage(false);
    expect(useAppStore.getState().layers.map((l) => l.id)).toEqual(['N1', 'V1']);
    await vi.waitFor(() => expect(fetcher).toHaveBeenCalled());
    expect(String(fetcher.mock.calls[0][0])).toContain('e2');
  });

  it('does not bring back a layer the page has already', () => {
    useAppStore.setState({ layers: [vectorLayer] });
    keep(LAYERS_KEY, [vectorLayer]);
    keepLayersOfPage(false);
    expect(useAppStore.getState().layers).toHaveLength(1);
  });

  it('"Sign out" takes the layers of the account off the page', () => {
    keep(ACCOUNT_LAYERS_KEY, [vectorLayer]);
    keepLayersOfPage(true);
    expect(useAppStore.getState().layers).toHaveLength(1);
    forgetAccountLayers();
    expect(useAppStore.getState().layers).toEqual([]);
    expect(window.localStorage.getItem(ACCOUNT_LAYERS_KEY)).toBeNull();
  });

  it('says in the status line when kept layers could not be read', () => {
    window.localStorage.setItem(LAYERS_KEY, '{oops');
    keepLayersOfPage(false);
    expect(useAppStore.getState().notice).toBe('Some layers could not be restored.');
  });
});
