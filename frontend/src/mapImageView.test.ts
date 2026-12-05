// The view of the chosen rows of "Map images" (A12b): which pictures it draws, in which order, and what "Add to layers" makes of it. Synthetic entries only.

import { describe, expect, it } from 'vitest';

import { listedMap } from './fixtures/mapImageCollections';
import { inspectorKindOf } from './inspectorKind';
import type { MapLayer } from './layers';
import { mapImageLayer, UNMODIFIED_TIER } from './mapImage';
import { hitsOf, NO_MAP_IMAGES } from './mapImageHits';
import { chosenHits, layersToAdd, temporaryHits, VIEW_LAYER_PREFIX, viewLayersOf } from './mapImageView';

const TRIANGLE: GeoJSON.Polygon = { type: 'Polygon', coordinates: [[[10, 50], [10.4, 50], [10.2, 50.3], [10, 50]]] };
const OTHER: GeoJSON.Polygon = { type: 'Polygon', coordinates: [[[1, 1], [2, 1], [2, 2], [1, 1]]] };
const hits = hitsOf([listedMap('a'), listedMap('b'), listedMap('c', { 'earthx:display': { kind: 'map_wms', tier: UNMODIFIED_TIER, bounds: [10, 50, 11, 51] } })]);
const slice = (chosen: string[], layers: MapLayer[] = [], aoi: GeoJSON.Geometry | null = TRIANGLE) => ({
  mapImages: { ...NO_MAP_IMAGES, hits, aoi },
  selectedMapImageIds: chosen,
  layers,
});

describe('the chosen rows', () => {
  it('are those of the list, in the order they were chosen; one that is not in the list is left out', () => {
    expect(chosenHits(slice(['c', 'a', 'gone'])).map((h) => h.id)).toEqual(['c', 'a']);
    expect(chosenHits(slice([]))).toEqual([]);
  });
});

describe('the view', () => {
  it('draws every chosen row, the one chosen last on top, with layers of its own that the list of layers does not know', () => {
    const layers = viewLayersOf(slice(['a', 'b']));
    expect(layers.map((l) => l.id)).toEqual([`${VIEW_LAYER_PREFIX}b`, `${VIEW_LAYER_PREFIX}a`]);
    expect(layers.every((l) => l.derived === 'map_image' && l.visible && l.opacity === 1)).toBe(true);
  });

  it('is cut to the AOI of the search, not to whatever the panel holds later', () => {
    const [layer] = viewLayersOf(slice(['a'], [], TRIANGLE));
    expect(layer.restore.aoi).toBe(TRIANGLE);
    expect(layer.restore.cropToAoi).toBe(true);
    expect(viewLayersOf(slice(['a'], [], null))[0].restore).toMatchObject({ aoi: null, cropToAoi: false });
  });

  it('shows a row of the unmodified tier whole, with the outline of the AOI over it', () => {
    const [layer] = viewLayersOf(slice(['c']));
    expect(layer.restore.cropToAoi).toBe(false);
    expect(layer.overlays[0]).toMatchObject({ kind: 'raster', outline: TRIANGLE });
  });

  it('leaves out a row a layer holds for the same AOI, and keeps one a layer holds for another', () => {
    const held = mapImageLayer(hits[0].collection, 'M1', TRIANGLE)!;
    const heldElsewhere = mapImageLayer(hits[1].collection, 'M2', OTHER)!;
    const s = slice(['a', 'b'], [held, heldElsewhere]);
    expect(temporaryHits(s).map((h) => h.id)).toEqual(['b']);
    expect(viewLayersOf(s).map((l) => l.id)).toEqual([`${VIEW_LAYER_PREFIX}b`]);
  });

  it('draws nothing where nothing is chosen', () => {
    expect(viewLayersOf(slice([]))).toEqual([]);
  });
});

describe('"Add to layers"', () => {
  it('makes a layer of each chosen row no layer holds, the row chosen last on top, each with its own id', () => {
    const held = mapImageLayer(hits[0].collection, 'M0', TRIANGLE)!;
    const made = layersToAdd(slice(['a', 'b', 'c'], [held]), (n) => `N${n}`);
    expect(made.map((l) => l.mapImage?.entryId)).toEqual(['c', 'b']);
    expect(made.map((l) => l.id)).toEqual(['N1', 'N0']);
    expect(made.every((l) => !l.id.startsWith(VIEW_LAYER_PREFIX))).toBe(true);
  });

  it('makes none where every chosen row is a layer', () => {
    const held = mapImageLayer(hits[0].collection, 'M0', TRIANGLE)!;
    expect(layersToAdd(slice(['a'], [held]), (n) => `N${n}`)).toEqual([]);
  });
});

describe('the bar for the view', () => {
  const base = { focusMode: true, resultViewLayerId: null, layers: [], featureHit: null, imageHit: null };

  it('opens for chosen rows, before the view of scenes, and gives the bar back when none is chosen', () => {
    expect(inspectorKindOf({ ...base, ...slice(['a']) })).toBe('mapImages');
    expect(inspectorKindOf({ ...base, ...slice([]) })).toBe('view');
    expect(inspectorKindOf({ ...base, focusMode: false, ...slice(['gone']) })).toBeNull();
  });

  it('gives way to the attributes of a feature that was clicked', () => {
    const layer = { id: 'V1', visible: true } as MapLayer;
    expect(inspectorKindOf({ ...base, ...slice(['a']), layers: [layer], featureHit: { layerId: 'V1', rows: [] } })).toBe('attributes');
  });
});

describe('the legend of the view', () => {
  it('is the picture of the source for a chosen row whose block has one, before any layer holds it', async () => {
    const { layerLegend } = await import('./mapLegend');
    const withLegend = hitsOf([listedMap('l', { 'earthx:display': { kind: 'map_wms', tier: 'display', legend: true, bounds: [10, 50, 11, 51] } })]);
    const [layer] = viewLayersOf({ mapImages: { ...NO_MAP_IMAGES, hits: withLegend, aoi: TRIANGLE }, selectedMapImageIds: ['l'], layers: [] });
    expect(layerLegend(layer, [])?.content).toEqual({ kind: 'image', url: '/listed/l/legend' });
  });
});
