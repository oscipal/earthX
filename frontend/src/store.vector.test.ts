// @vitest-environment jsdom
//
// A4: the vector layer of a listed entry in the store: it is in the list at once, gets its style once, says so where the style does not come, and a click
// on a feature gives the settings bar its attributes. Synthetic collections only.

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { inspectorKindOf } from './inspectorKind';
import { useAppStore } from './store';
import type { Collection } from './types';

const LAND = {
  id: 'land',
  title: 'Land use',
  'earthx:entry': 'listed',
  'earthx:listing': { source_url: 'https://data.example.org/land', publisher: 'Example Office', approved_on: '2026-11-10' },
  'earthx:display': { kind: 'vector', legend: true, bounds: [6, 47, 15, 55], min_zoom: 0, max_zoom: 14 },
} as Collection;
const STYLE = { version: 1, layer: 'data', geometry: 'polygon', colour: 5, classes: null };

const state = () => useAppStore.getState();
const answer = (status: number, body: unknown = STYLE) => vi.fn(async () => new Response(JSON.stringify(body), { status }));

beforeEach(() => {
  useAppStore.setState({ layers: [], resultsAt: 0, notice: null, featureHit: null });
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('showing the vector tiles of an entry', () => {
  it('adds one layer at the top at once, and gives it the style when it comes', async () => {
    let release: (res: Response) => void = () => undefined;
    const fetcher = vi.fn(() => new Promise<Response>((resolve) => (release = resolve)));
    vi.stubGlobal('fetch', fetcher);
    const shown = state().showVectorLayer(LAND);
    expect(state().layers).toHaveLength(1);
    expect(state().layers[0]).toMatchObject({ name: 'Land use', derived: 'vector', visible: true });
    expect(state().layers[0].overlays[0]).toMatchObject({ kind: 'vector', style: null });
    release(new Response(JSON.stringify(STYLE), { status: 200 }));
    await shown;
    expect(state().layers[0].overlays[0]).toMatchObject({ kind: 'vector', style: { layer: 'data', geometry: 'polygon', colour: 5 } });
    expect(state().notice).toBe('Added "Land use" to layers.');
  });

  it('reads the style once: the second time shows the layer again and asks nothing', async () => {
    const fetcher = answer(200);
    vi.stubGlobal('fetch', fetcher);
    await state().showVectorLayer(LAND);
    state().toggleLayerVisible(state().layers[0].id);
    await state().showVectorLayer(LAND);
    expect(state().layers).toHaveLength(1);
    expect(state().layers[0].visible).toBe(true);
    expect(fetcher).toHaveBeenCalledTimes(1);
  });

  it('says so where the style does not come, keeps the layer, and asks again at the next "Show on map"', async () => {
    vi.stubGlobal('fetch', answer(404, { detail: 'gone' }));
    await state().showVectorLayer(LAND);
    expect(state().layers).toHaveLength(1);
    expect(state().layers[0].overlays[0]).toMatchObject({ style: null });
    expect(state().notice).toBe('The style of "Land use" could not be read.');
    vi.stubGlobal('fetch', answer(200));
    await state().showVectorLayer(LAND);
    expect(state().layers).toHaveLength(1);
    expect(state().layers[0].overlays[0]).toMatchObject({ style: { layer: 'data' } });
  });

  it('leaves a layer that was removed while the style was coming', async () => {
    let release: (res: Response) => void = () => undefined;
    vi.stubGlobal('fetch', vi.fn(() => new Promise<Response>((resolve) => (release = resolve))));
    const shown = state().showVectorLayer(LAND);
    state().removeLayer(state().layers[0].id);
    release(new Response(JSON.stringify(STYLE), { status: 200 }));
    await shown;
    expect(state().layers).toEqual([]);
  });

  it('adds nothing for an entry without vector tiles', async () => {
    const fetcher = answer(200);
    vi.stubGlobal('fetch', fetcher);
    await state().showVectorLayer({ ...LAND, 'earthx:display': { kind: 'map_wms' } } as Collection);
    expect(state().layers).toEqual([]);
    expect(fetcher).not.toHaveBeenCalled();
  });

  it('is not a layer whose scenes a click on its name opens', async () => {
    vi.stubGlobal('fetch', answer(200));
    await state().showVectorLayer(LAND);
    const before = state().focusMode;
    state().selectLayer(state().layers[0].id);
    expect(state().focusMode).toBe(before);
  });
});

describe('the attributes of a feature', () => {
  beforeEach(async () => {
    vi.stubGlobal('fetch', answer(200));
    await state().showVectorLayer(LAND);
  });

  it('go into the settings bar as text rows, and a click that hits none takes them away', () => {
    const id = state().layers[0].id;
    expect(inspectorKindOf(state())).toBeNull();
    state().setFeatureHit({ layerId: id, properties: { art: 'Wald', area: 12.5 } });
    expect(state().featureHit).toEqual({ layerId: id, rows: [{ name: 'art', value: 'Wald' }, { name: 'area', value: '12.5' }] });
    expect(inspectorKindOf(state())).toBe('attributes');
    state().setFeatureHit(null);
    expect(state().featureHit).toBeNull();
    expect(inspectorKindOf(state())).toBeNull();
  });

  it('go when the layer is hidden or removed', () => {
    const id = state().layers[0].id;
    state().setFeatureHit({ layerId: id, properties: { a: '1' } });
    state().toggleLayerVisible(id);
    expect(state().featureHit).toBeNull();
    state().toggleLayerVisible(id);
    state().setFeatureHit({ layerId: id, properties: { a: '1' } });
    state().removeLayer(id);
    expect(state().featureHit).toBeNull();
    expect(inspectorKindOf(state())).toBeNull();
  });

  it('are not shown for a layer that is not in the list', () => {
    state().setFeatureHit({ layerId: 'nowhere', properties: { a: '1' } });
    expect(inspectorKindOf(state())).toBeNull();
  });

  it('give way to nothing else: a view that is open comes back when the click hits none', () => {
    const id = state().layers[0].id;
    useAppStore.setState({ focusMode: true });
    expect(inspectorKindOf(state())).toBe('view');
    state().setFeatureHit({ layerId: id, properties: { a: '1' } });
    expect(inspectorKindOf(state())).toBe('attributes');
    state().setFeatureHit(null);
    expect(inspectorKindOf(state())).toBe('view');
    useAppStore.setState({ focusMode: false });
  });
});
