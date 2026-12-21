// @vitest-environment jsdom
//
// A4: the vector layers on the map. A vector overlay is a source and the layers its style asks for (a fill and its outline for a polygon), laid
// where the list puts them, with the colours of the theme; its opacity and eye reach every layer of it; a click finds its topmost feature.

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { AOI_CORE_PAINT, AOI_EDGE_PAINT } from './aoiLine';
import { liveMap, lyr } from './fixtures/liveMap';
import type { MapLayer } from './layers';
import { repaintVectorLayers, syncLayers, vectorFeatureAt } from './mapLayers';
import { vectorLayer, withVectorStyle } from './vector';
import { dataClassToken, parseVectorStyle } from './vectorStyle';
import type { Collection } from './types';

const ENTRY = {
  id: 'land',
  title: 'Land use',
  'earthx:entry': 'listed',
  'earthx:listing': { source_url: 'https://data.example.org/land', publisher: 'Example Office', approved_on: '2026-11-10' },
  'earthx:display': { kind: 'vector', legend: true, bounds: [6, 47, 15, 55], min_zoom: 0, max_zoom: 14 },
} as Collection;
const CLASSES = { version: 1, layer: 'data', geometry: 'polygon', colour: 5, classes: { column: 'art', values: [{ value: 'Wald', colour: 1 }] } };
const POINTS = { version: 1, layer: 'data', geometry: 'point', colour: 3, classes: null };

const palette = (prefix: string) => ({ ...Object.fromEntries(Array.from({ length: 12 }, (_, n) => [dataClassToken(n), `${prefix}${n}`])), '--panel-bg': `${prefix}-edge` });
// In the document: the computed style of an element outside it is not made again after a change.
const element = document.createElement('div');
document.body.append(element);
const theme = (prefix: string) => {
  for (const [token, value] of Object.entries(palette(prefix))) element.style.setProperty(token, value);
};
const withStyle = (id: string, document: unknown, over: Partial<MapLayer> = {}): MapLayer => ({ ...withVectorStyle(vectorLayer(ENTRY, id)!, parseVectorStyle(document)!), ...over });
const raster = (id: string): MapLayer => ({
  id,
  name: id,
  visible: true,
  opacity: 1,
  overlays: [{ kind: 'raster', tileUrl: `t/${id}/{z}/{x}/{y}`, bounds: [0, 0, 1, 1], minZoom: 0, maxZoom: 12 }],
  restore: { datasetId: 'optical' } as never,
});

function fakeMap(features: { layer: { id: string }; properties: Record<string, unknown> }[] = []) {
  const live = liveMap();
  const query = vi.fn(() => features);
  const map = { ...live.map, getContainer: () => element, queryRenderedFeatures: query };
  return { ...live, map: map as never, query };
}

beforeEach(() => {
  theme('light');
});

describe('a vector layer on the map', () => {
  it('is a vector source with the tiles of the route, the range of the block and its attribution', () => {
    const { map, sources } = fakeMap();
    syncLayers(map, [withStyle('V1', CLASSES)]);
    expect(sources.get('layer-src-V1-0')).toEqual({
      type: 'vector',
      tiles: ['/listed/land/vector/{z}/{x}/{y}.mvt'],
      bounds: [6, 47, 15, 55],
      minzoom: 0,
      maxzoom: 14,
      attribution: 'Example Office',
    });
  });

  it('is a fill and its outline from the style, in the colours the page has, with the layer opacity', () => {
    const { map, layers, stack } = fakeMap();
    syncLayers(map, [withStyle('V1', CLASSES, { opacity: 0.5 })]);
    const fill = layers.get(lyr('V1'))!;
    const line = layers.get(`${lyr('V1')}-line`)!;
    expect(stack).toEqual(['layers-top', lyr('V1'), `${lyr('V1')}-line`, 'aoi-fill', 'aoi-line']);
    expect(fill.source).toBe('layer-src-V1-0');
    expect(fill.paint['fill-opacity']).toBe(0.175);
    expect(line.paint['line-opacity']).toBe(0.5);
    expect(JSON.stringify(fill.paint['fill-color'])).toContain('light1');
    expect(JSON.stringify(fill.paint['fill-color'])).toContain('light5');
    expect(JSON.stringify(fill.paint['fill-color'])).not.toContain('dark');
  });

  it('draws nothing before the style has come, and lays the layers when it has', () => {
    const { map, sources, layers } = fakeMap();
    syncLayers(map, [vectorLayer(ENTRY, 'V1')!]);
    expect(sources.size).toBe(0);
    expect(layers.size).toBe(0);
    syncLayers(map, [withStyle('V1', CLASSES)]);
    expect([...sources.keys()]).toEqual(['layer-src-V1-0']);
    expect(layers.has(lyr('V1'))).toBe(true);
  });

  it('draws nothing where the page has no palette, and does not fail', () => {
    for (const token of Object.keys(palette(''))) element.style.removeProperty(token);
    const { map, layers } = fakeMap();
    expect(() => syncLayers(map, [withStyle('V1', CLASSES)])).not.toThrow();
    expect(layers.size).toBe(0);
  });

  it('hides and shows every layer of it with the eye, and scales every opacity with the slider', () => {
    const { map, layers, visible } = fakeMap();
    const layer = withStyle('V1', CLASSES);
    syncLayers(map, [layer]);
    syncLayers(map, [{ ...layer, visible: false }]);
    expect([lyr('V1'), `${lyr('V1')}-line`].map(visible)).toEqual([false, false]);
    syncLayers(map, [{ ...layer, visible: true, opacity: 0.2 }]);
    expect([lyr('V1'), `${lyr('V1')}-line`].map(visible)).toEqual([true, true]);
    expect(layers.get(lyr('V1'))!.paint['fill-opacity']).toBeCloseTo(0.07);
    expect(layers.get(`${lyr('V1')}-line`)!.paint['line-opacity']).toBe(0.2);
  });

  it('is drawn as a circle for points', () => {
    const { map, layers } = fakeMap();
    syncLayers(map, [withStyle('V1', POINTS)]);
    expect([...layers.keys()]).toEqual([lyr('V1')]);
    expect(layers.get(lyr('V1'))!.paint).toMatchObject({ 'circle-radius': 4, 'circle-stroke-color': 'light-edge' });
  });

  it('moves with its place in the list, both layers together, and goes with its layer', () => {
    const { map, pinnedOrder, sources } = fakeMap();
    const vector = withStyle('V1', CLASSES);
    syncLayers(map, [vector, raster('R1')]);
    expect(pinnedOrder()).toEqual([lyr('R1'), lyr('V1'), `${lyr('V1')}-line`]);
    syncLayers(map, [raster('R1'), vector]);
    expect(pinnedOrder()).toEqual([lyr('V1'), `${lyr('V1')}-line`, lyr('R1')]);
    syncLayers(map, [raster('R1')]);
    expect(pinnedOrder()).toEqual([lyr('R1')]);
    expect(sources.has('layer-src-V1-0')).toBe(false);
  });

  it('takes the colours of the other theme when asked, and changes nothing else', () => {
    const { map, layers } = fakeMap();
    syncLayers(map, [withStyle('V1', CLASSES, { opacity: 0.6 })]);
    theme('dark');
    repaintVectorLayers(map);
    expect(JSON.stringify(layers.get(lyr('V1'))!.paint['fill-color'])).toContain('dark5');
    expect(JSON.stringify(layers.get(`${lyr('V1')}-line`)!.paint['line-color'])).toContain('dark1');
    expect(layers.get(lyr('V1'))!.paint['fill-opacity']).toBeCloseTo(0.21);
  });
});

describe('a click on the map', () => {
  it('finds the topmost feature of the vector layers that are shown, with its properties in order', () => {
    const hit = { layer: { id: `${lyr('V1')}-line` }, properties: { zeta: 1, alpha: 'Wald' } };
    const { map, query } = fakeMap([hit, { layer: { id: lyr('V1') }, properties: { other: 1 } }]);
    syncLayers(map, [withStyle('V1', CLASSES), raster('R1')]);
    const found = vectorFeatureAt(map, { x: 100, y: 50 });
    expect(found).toEqual({ layerId: 'V1', properties: { zeta: 1, alpha: 'Wald' } });
    expect(Object.keys(found!.properties)).toEqual(['zeta', 'alpha']);
    // Asks only for the layers of vector overlays, in a small box round the click.
    expect(query).toHaveBeenCalledWith([[97, 47], [103, 53]], { layers: [lyr('V1'), `${lyr('V1')}-line`] });
  });

  it('is none where nothing is hit, where the vector layer is hidden, and without a vector layer at all', () => {
    const { map, query } = fakeMap([]);
    syncLayers(map, [withStyle('V1', CLASSES)]);
    expect(vectorFeatureAt(map, { x: 1, y: 1 })).toBeNull();
    syncLayers(map, [withStyle('V1', CLASSES, { visible: false })]);
    query.mockClear();
    expect(vectorFeatureAt(map, { x: 1, y: 1 })).toBeNull();
    expect(query).not.toHaveBeenCalled();
    syncLayers(map, [raster('R1')]);
    expect(vectorFeatureAt(map, { x: 1, y: 1 })).toBeNull();
    expect(query).not.toHaveBeenCalled();
  });

  it('is none for a feature of a layer that is not one of the vector layers', () => {
    const { map } = fakeMap([{ layer: { id: 'basemap-water' }, properties: { a: 1 } }]);
    syncLayers(map, [withStyle('V1', CLASSES)]);
    expect(vectorFeatureAt(map, { x: 1, y: 1 })).toBeNull();
  });
});

// Reach of a click: a point or a line is found within a few pixels, more on a touch screen; an area keeps its small reach.
describe('the reach of a click', () => {
  type Box = [[number, number], [number, number]];
  const LINES = { version: 1, layer: 'data', geometry: 'line', colour: 3, classes: null };
  const touch = (coarse: boolean) => vi.stubGlobal('matchMedia', (q: string) => ({ matches: coarse && q === '(pointer: coarse)' }));
  // A map that answers by distance: `at` gives the pixel distance of each feature from the click.
  const mapWith = (at: Record<string, number>, properties: Record<string, Record<string, unknown>> = {}) => {
    const fake = fakeMap();
    fake.query.mockImplementation(((box: Box, opts: { layers: string[] }) => {
      const reach = (box[1][0] - box[0][0]) / 2;
      return opts.layers.filter((id) => id in at && at[id] <= reach).map((id) => ({ layer: { id }, properties: properties[id] ?? { id } }));
    }) as never);
    return fake;
  };
  afterEach(() => vi.unstubAllGlobals());

  it('is 5 pixels for a point and a line with a mouse, and 22 on a touch screen', () => {
    for (const [coarse, reach] of [[false, 5], [true, 22]] as const) {
      touch(coarse);
      const { map, query } = fakeMap();
      syncLayers(map, [withStyle('P1', POINTS)]);
      vectorFeatureAt(map, { x: 100, y: 50 });
      expect(query).toHaveBeenLastCalledWith([[100 - reach, 50 - reach], [100 + reach, 50 + reach]], { layers: [lyr('P1')] });
      syncLayers(map, [withStyle('L1', LINES)]);
      vectorFeatureAt(map, { x: 100, y: 50 });
      expect(query).toHaveBeenLastCalledWith([[100 - reach, 50 - reach], [100 + reach, 50 + reach]], { layers: [lyr('L1')] });
    }
  });

  it('finds a point 15 pixels away on a touch screen, but not with a mouse', () => {
    const { map } = mapWith({ [lyr('P1')]: 15 });
    syncLayers(map, [withStyle('P1', POINTS)]);
    touch(false);
    expect(vectorFeatureAt(map, { x: 100, y: 50 })).toBeNull();
    touch(true);
    expect(vectorFeatureAt(map, { x: 100, y: 50 })?.layerId).toBe('P1');
  });

  it('does not widen for an area: a click 4 pixels beside it hits nothing, also on a touch screen', () => {
    touch(true);
    const { map, query } = mapWith({ [lyr('V1')]: 4, [`${lyr('V1')}-line`]: 4 });
    syncLayers(map, [withStyle('V1', CLASSES)]);
    expect(vectorFeatureAt(map, { x: 100, y: 50 })).toBeNull();
    expect(query).toHaveBeenCalledWith([[97, 47], [103, 53]], { layers: [lyr('V1'), `${lyr('V1')}-line`] });
  });

  it('keeps the order of the layers where a point lies beside an area that is not hit', () => {
    touch(false);
    const props = { [lyr('V1')]: { kind: 'area' }, [lyr('P1')]: { kind: 'point' } };
    // The list puts the area above the point, but the click is beside the area (4 px) and on the point (5 px).
    const beside = mapWith({ [lyr('V1')]: 4, [lyr('P1')]: 5 }, props);
    syncLayers(beside.map, [withStyle('V1', CLASSES), withStyle('P1', POINTS)]);
    expect(vectorFeatureAt(beside.map, { x: 100, y: 50 })).toEqual({ layerId: 'P1', properties: { kind: 'point' } });
    // On the area (2 px) the topmost layer answers, as before.
    const on = mapWith({ [lyr('V1')]: 2, [lyr('P1')]: 5 }, props);
    syncLayers(on.map, [withStyle('V1', CLASSES), withStyle('P1', POINTS)]);
    expect(vectorFeatureAt(on.map, { x: 100, y: 50 })?.layerId).toBe('V1');
  });

  it('of a layer of mixed geometry widens for its points and lines, but not for its areas (A24b F13)', () => {
    touch(false);
    const MIXED = { version: 1, layer: 'data', geometry: 'mixed', colour: 3, classes: null };
    const id = lyr('M1');
    const parts = [id, `${id}-line`, `${id}-lines`, `${id}-points`];
    const beside = mapWith({ [id]: 4, [`${id}-points`]: 5 }, { [id]: { kind: 'area' }, [`${id}-points`]: { kind: 'point' } });
    syncLayers(beside.map, [withStyle('M1', MIXED)]);
    expect(vectorFeatureAt(beside.map, { x: 100, y: 50 })).toEqual({ layerId: 'M1', properties: { kind: 'point' } });
    expect(beside.query).toHaveBeenCalledWith([[95, 45], [105, 55]], { layers: parts });
    expect(beside.query).toHaveBeenCalledWith([[97, 47], [103, 53]], { layers: [id, `${id}-line`] });
  });
});

// A12b: a map image that stays whole (K5) carries the outline of the AOI as a line over its picture.
describe('a raster with the outline of an area', () => {
  const AREA: GeoJSON.Polygon = { type: 'Polygon', coordinates: [[[0.2, 0.2], [0.8, 0.2], [0.5, 0.8], [0.2, 0.2]]] };
  const outlined = (id: string, over: Partial<MapLayer> = {}): MapLayer => ({
    ...raster(id),
    overlays: [{ kind: 'raster', tileUrl: `t/${id}/{z}/{x}/{y}`, bounds: [0, 0, 1, 1], minZoom: 0, maxZoom: 12, outline: AREA }],
    ...over,
  });

  it('is a line over the picture in the style of the AOI line of the map, and a source of its own', () => {
    const { map, layers, sources, stack } = fakeMap();
    syncLayers(map, [outlined('K1')]);
    expect(sources.get('layer-src-K1-0-outline')).toEqual({ type: 'geojson', data: { type: 'Feature', properties: {}, geometry: AREA } });
    expect(stack.filter((id) => id.startsWith('layer-lyr-K1'))).toEqual([lyr('K1'), `${lyr('K1')}-outline-edge`, `${lyr('K1')}-outline`]);
    // The line of the AOI (`aoi-edge` under `aoi-line`, UI-13 F11 = 1), not a colour of its own.
    expect(layers.get(`${lyr('K1')}-outline-edge`)!.paint).toEqual(AOI_EDGE_PAINT);
    expect(layers.get(`${lyr('K1')}-outline`)!.paint).toEqual(AOI_CORE_PAINT);
  });

  it('goes with the eye of the layer, and takes no part of its opacity', () => {
    const { map, visible, layers } = fakeMap();
    syncLayers(map, [outlined('K1')]);
    syncLayers(map, [outlined('K1', { visible: false, opacity: 0.4 })]);
    expect(visible(lyr('K1'))).toBe(false);
    expect(visible(`${lyr('K1')}-outline`)).toBe(false);
    expect(visible(`${lyr('K1')}-outline-edge`)).toBe(false);
    expect(layers.get(lyr('K1'))!.paint['raster-opacity']).toBe(0.4);
    expect(layers.get(`${lyr('K1')}-outline`)!.paint).not.toHaveProperty('line-opacity');
    syncLayers(map, [outlined('K1')]);
    expect(visible(`${lyr('K1')}-outline`)).toBe(true);
  });

  it('goes with the layer when it goes, source and line, and a layer without an outline has none', () => {
    const { map, layers, sources, log } = fakeMap();
    syncLayers(map, [outlined('K1'), raster('R1')]);
    expect(layers.has(`${lyr('R1')}-outline`)).toBe(false);
    syncLayers(map, [raster('R1')]);
    expect(layers.has(`${lyr('K1')}-outline`)).toBe(false);
    expect(layers.has(`${lyr('K1')}-outline-edge`)).toBe(false);
    expect(sources.has('layer-src-K1-0-outline')).toBe(false);
    expect(log.sourcesRemoved).toEqual(expect.arrayContaining(['layer-src-K1-0', 'layer-src-K1-0-outline']));
  });

  it('is laid again where the area changes, and stays where it does not', () => {
    const { map, log } = fakeMap();
    syncLayers(map, [outlined('K1')]);
    const added = log.sourcesAdded.length;
    syncLayers(map, [outlined('K1')]);
    expect(log.sourcesAdded).toHaveLength(added);
    const other: GeoJSON.Polygon = { type: 'Polygon', coordinates: [[[0.1, 0.1], [0.9, 0.1], [0.5, 0.9], [0.1, 0.1]]] };
    syncLayers(map, [outlined('K1', { overlays: [{ kind: 'raster', tileUrl: 't/K1/{z}/{x}/{y}', bounds: [0, 0, 1, 1], minZoom: 0, maxZoom: 12, outline: other }] })]);
    expect(log.sourcesAdded.length).toBeGreaterThan(added);
  });
});

describe('the outline of a raster with a smallest zoom', () => {
  it('is not drawn under the zoom where the picture starts', () => {
    const { map, layers } = fakeMap();
    const AREA: GeoJSON.Polygon = { type: 'Polygon', coordinates: [[[0.2, 0.2], [0.8, 0.2], [0.5, 0.8], [0.2, 0.2]]] };
    syncLayers(map, [{ ...raster('K2'), overlays: [{ kind: 'raster', tileUrl: 't/K2/{z}/{x}/{y}', bounds: [0, 0, 1, 1], minZoom: 7, maxZoom: 12, outline: AREA }] }]);
    expect((layers.get(`${lyr('K2')}-outline`) as unknown as { minzoom?: number }).minzoom).toBe(7);
    expect((layers.get(`${lyr('K2')}-outline-edge`) as unknown as { minzoom?: number }).minzoom).toBe(7);
  });
});
