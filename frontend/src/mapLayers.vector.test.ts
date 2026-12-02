// @vitest-environment jsdom
//
// A4: the vector layers on the map. A vector overlay is a source and the layers its style asks for (a fill and its outline for a polygon), laid
// where the list puts them, with the colours of the theme; its opacity and eye reach every layer of it; a click finds its topmost feature.

import { beforeEach, describe, expect, it, vi } from 'vitest';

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
    expect(stack.filter((id) => id.startsWith('layer-lyr-K1'))).toEqual([lyr('K1'), `${lyr('K1')}-outline`]);
    const line = layers.get(`${lyr('K1')}-outline`)!;
    // The paint is the one of the AOI line (`aoi-line`), not a colour of its own.
    expect(line.paint).toMatchObject({ 'line-color': '#19e0ff', 'line-width': 1.6, 'line-dasharray': [3, 2] });
  });

  it('goes with the eye of the layer, and takes no part of its opacity', () => {
    const { map, visible, layers } = fakeMap();
    syncLayers(map, [outlined('K1')]);
    syncLayers(map, [outlined('K1', { visible: false, opacity: 0.4 })]);
    expect(visible(lyr('K1'))).toBe(false);
    expect(visible(`${lyr('K1')}-outline`)).toBe(false);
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
  });
});
