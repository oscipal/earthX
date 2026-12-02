// @vitest-environment jsdom
//
// The view of the chosen rows of "Map images" in the settings bar (A12b): the head, the mark "Temporary" while no layer holds the pictures, "Add to layers", and
// the red x. The map is not drawn. Synthetic entries only.

import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { listedMap } from '../fixtures/mapImageCollections';
import { tipOf } from '../fixtures/tips';
import { UNMODIFIED_TIER } from '../mapImage';
import { hitsOf, NO_MAP_IMAGES } from '../mapImageHits';
import { useAppStore } from '../store';
import Inspector from './Inspector';

vi.mock('./MapView', () => ({ default: () => null }));

declare global {
  // eslint-disable-next-line no-var
  var IS_REACT_ACT_ENVIRONMENT: boolean;
}

const TRIANGLE: GeoJSON.Polygon = { type: 'Polygon', coordinates: [[[10, 50], [10.4, 50], [10.2, 50.3], [10, 50]]] };
const hits = hitsOf([listedMap('a'), listedMap('b'), listedMap('k', { 'earthx:display': { kind: 'map_wms', tier: UNMODIFIED_TIER, bounds: [10, 50, 11, 51] } })]);

let container: HTMLDivElement;
let root: Root;

const state = () => useAppStore.getState();
function choose(...ids: string[]) {
  act(() => useAppStore.setState({ selectedMapImageIds: ids }));
}
const button = (text: RegExp) => [...container.querySelectorAll('button')].find((b) => text.test(b.textContent ?? ''));
const mark = () => [...container.querySelectorAll('.badge')].map((b) => b.textContent);

beforeEach(() => {
  globalThis.IS_REACT_ACT_ENVIRONMENT = true;
  container = document.createElement('div');
  container.className = 'app';
  document.body.append(container);
  root = createRoot(container);
  useAppStore.setState({
    layers: [],
    resultsAt: 0,
    notice: null,
    focusMode: false,
    featureHit: null,
    resultViewLayerId: null,
    mapImages: { ...NO_MAP_IMAGES, phase: 'ready', hits, matched: 3, aoi: TRIANGLE },
    selectedMapImageIds: [],
  });
  act(() => root.render(<Inspector />));
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
  useAppStore.getState().clearSearchResults();
  useAppStore.setState({ layers: [] });
});

describe('the bar', () => {
  it('is not there while no row is chosen, and opens with the first row chosen', () => {
    expect(container.querySelector('aside')).toBeNull();
    choose('a');
    expect(container.querySelector('aside')?.getAttribute('aria-label')).toBe('Map images view');
  });

  it('names the row, with "Temporary" beside it, and offers "Add to layers" and nothing of a scene: no Process, no download, no band', () => {
    choose('a');
    expect(container.querySelector('.vc-title')?.textContent).toBe('Map a');
    expect(mark()).toEqual(['Temporary']);
    expect(tipOf(container.querySelector('.badge'))).toBe('This image is not a layer: add it to the layers to keep it');
    expect([...container.querySelectorAll('.vc-actions button')].map((b) => b.textContent)).toEqual(['Add to layers']);
    expect(container.textContent).not.toMatch(/Process|Download|Scale|Colormap|Band/u);
  });

  it('counts the rows where several are chosen, and offers "Add all to layers"', () => {
    choose('a', 'b');
    expect(container.querySelector('.vc-title')?.textContent).toBe('2 map images');
    expect(button(/Add all to layers/u)).toBeDefined();
    expect(tipOf(button(/Add all to layers/u))).toBe('Add the 2 map images of the view to the layers, one layer each');
  });

  it('drops the view with the red x: no row is chosen after it', () => {
    choose('a', 'b');
    act(() => (container.querySelector('.close-x') as HTMLElement).click());
    expect(state().selectedMapImageIds).toEqual([]);
    expect(container.querySelector('aside')).toBeNull();
  });
});

describe('"Add to layers"', () => {
  it('makes a layer of the row, cut to the AOI of the search and marked as a map image, and takes "Temporary" off', () => {
    choose('a');
    act(() => button(/Add to layers/u)!.click());
    const [layer] = state().layers;
    expect(state().layers).toHaveLength(1);
    expect(layer).toMatchObject({ name: 'Map a', derived: 'map_image', mapImage: { entryId: 'a' } });
    expect(layer.restore).toMatchObject({ aoi: TRIANGLE, cropToAoi: true });
    expect(state().notice).toBe('Added "Map a" to layers.');
    expect(mark()).toEqual([]);
  });

  it('makes one layer for each row chosen, the row chosen last on top, with the rows a layer holds left out', () => {
    choose('a');
    act(() => button(/Add to layers/u)!.click());
    choose('a', 'b', 'k');
    act(() => button(/Add all to layers/u)!.click());
    expect(state().layers.map((l) => l.mapImage?.entryId)).toEqual(['k', 'b', 'a']);
    expect(state().notice).toBe('Added 2 map images to layers.');
    expect(new Set(state().layers.map((l) => l.id)).size).toBe(3);
  });

  it('keeps the unmodified row whole with the outline of the AOI over it', () => {
    choose('k');
    act(() => button(/Add to layers/u)!.click());
    const [layer] = state().layers;
    expect(layer.restore).toMatchObject({ aoi: TRIANGLE, cropToAoi: false });
    expect(layer.overlays[0]).toMatchObject({ outline: TRIANGLE });
    expect(layer.overlays[0]).toMatchObject({ tileUrl: '/listed/k/map/{z}/{x}/{y}' });
  });

  it('puts the layers above the rest and keeps "Search results" where the user put it', () => {
    useAppStore.setState({ layers: [{ id: 'old', name: 'Old', visible: true, opacity: 1, overlays: [], restore: { datasetId: null } as never }], resultsAt: 1 });
    choose('a', 'b');
    act(() => button(/Add all to layers/u)!.click());
    expect(state().layers.map((l) => l.name)).toEqual(['Map b', 'Map a', 'Old']);
    expect(state().resultsAt).toBe(3);
  });

  it('is locked with its reason where every chosen row is a layer already, and a click adds nothing', () => {
    choose('a');
    act(() => button(/Add to layers/u)!.click());
    const again = button(/Add to layers/u)!;
    expect(again.getAttribute('aria-disabled')).toBe('true');
    expect(tipOf(again)).toBe('Already in the layers');
    act(() => again.click());
    expect(state().layers).toHaveLength(1);
  });

  it('names the rows still to add with their number and noun', () => {
    choose('a');
    act(() => button(/Add to layers/u)!.click());
    choose('a', 'b');
    expect(tipOf(button(/Add all to layers/u))).toBe('Add the 1 map image of the view to the layers, one layer each');
  });

  it('"Show on map" in the Data catalogue still makes the whole image where a layer is cut to an AOI', () => {
    choose('a');
    act(() => button(/Add to layers/u)!.click());
    act(() => state().showMapImage(hits[0].collection));
    expect(state().layers).toHaveLength(2);
    expect(state().layers[0].restore).toMatchObject({ aoi: null, cropToAoi: false });
    act(() => state().showMapImage(hits[0].collection));
    expect(state().layers).toHaveLength(2);
  });

  it('adds a row again for another AOI, as a second layer', () => {
    choose('a');
    act(() => button(/Add to layers/u)!.click());
    const elsewhere: GeoJSON.Polygon = { type: 'Polygon', coordinates: [[[1, 1], [2, 1], [2, 2], [1, 1]]] };
    act(() => useAppStore.setState({ mapImages: { ...state().mapImages, aoi: elsewhere } }));
    expect(mark()).toEqual(['Temporary']);
    act(() => button(/Add to layers/u)!.click());
    expect(state().layers).toHaveLength(2);
  });
});
