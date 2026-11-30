// The map image of a listed entry (A3): which entries have one, the layer it makes and its legend. Synthetic collections only.

import { describe, expect, it } from 'vitest';

import { layerLegend } from './mapLegend';
import { MAP_IMAGE_MARK, mapImageAttribution, mapImageLayer, mapImageLegendUrl, mapImageOf, mapImageTileUrl } from './mapImage';
import type { Collection } from './types';

const listed = (extra: Partial<Collection> = {}): Collection =>
  ({
    id: 'govdata-ab/c d',
    title: 'Rivers map',
    'earthx:entry': 'listed',
    'earthx:listing': { source_url: 'https://data.example.org/rivers', publisher: 'Example Office', approved_on: '2026-11-10' },
    'earthx:display': { kind: 'map_wms', tier: 'display', attribution: 'Example Survey', legend: true, bounds: [6, 47, 15, 55], min_zoom: 4, max_zoom: 16 },
    ...extra,
  }) as Collection;

describe('which entries have a map image', () => {
  it('a listed entry with a block of a map kind', () => {
    expect(mapImageOf(listed())?.kind).toBe('map_wms');
    expect(mapImageOf(listed({ 'earthx:display': { kind: 'map_wmts' } }))).not.toBeNull();
  });

  it('not a full entry, not a vector or raster block, not an entry without a block', () => {
    expect(mapImageOf(listed({ 'earthx:entry': 'full' }))).toBeNull();
    expect(mapImageOf(listed({ 'earthx:display': { kind: 'vector' } }))).toBeNull();
    expect(mapImageOf(listed({ 'earthx:display': null }))).toBeNull();
    expect(mapImageOf(listed({ 'earthx:display': undefined }))).toBeNull();
  });
});

describe('the layer of a map image', () => {
  it('draws the tiles of the route of `api`, never an address of the source', () => {
    const layer = mapImageLayer(listed(), 'M10')!;
    expect(mapImageTileUrl('govdata-ab/c d')).toBe('/listed/govdata-ab%2Fc%20d/map/{z}/{x}/{y}');
    expect(layer).toMatchObject({ id: 'M10', name: 'Rivers map', visible: true, opacity: 1, derived: 'map_image' });
    expect(layer.mapImage).toEqual({ entryId: 'govdata-ab/c d', legendUrl: mapImageLegendUrl('govdata-ab/c d') });
    expect(layer.overlays).toEqual([
      { kind: 'raster', tileUrl: '/listed/govdata-ab%2Fc%20d/map/{z}/{x}/{y}', bounds: [6, 47, 15, 55], minZoom: 4, maxZoom: 16, attribution: 'Example Survey' },
    ]);
    expect(layer.restore.itemIds).toEqual([]);
    expect(layer.restore.datasetId).toBeNull();
  });

  it('takes the world where the extent is missing or broken, and the whole width across the antimeridian', () => {
    const world = mapImageLayer(listed({ 'earthx:display': { kind: 'map_wms', bounds: [1, 2, 3] } }), 'M1')!.overlays[0];
    expect(world).toMatchObject({ bounds: [-180, -85.051129, 180, 85.051129], minZoom: 0, maxZoom: 22 });
    const across = mapImageLayer(listed({ 'earthx:display': { kind: 'map_wms', bounds: [170, -20, -170, -10] } }), 'M2')!.overlays[0];
    expect(across).toMatchObject({ bounds: [-180, -20, 180, -10] });
  });

  it('keeps zoom levels in order and in range', () => {
    const odd = mapImageLayer(listed({ 'earthx:display': { kind: 'map_wms', min_zoom: 12, max_zoom: 3 } }), 'M3')!.overlays[0];
    expect(odd).toMatchObject({ minZoom: 12, maxZoom: 12 });
    const wild = mapImageLayer(listed({ 'earthx:display': { kind: 'map_wms', min_zoom: -1, max_zoom: 99 } }), 'M4')!.overlays[0];
    expect(wild).toMatchObject({ minZoom: 0, maxZoom: 22 });
  });

  it('has no legend where the block names none, and no layer without a map image', () => {
    expect(mapImageLayer(listed({ 'earthx:display': { kind: 'map_wmts', legend: false } }), 'M5')!.mapImage?.legendUrl).toBeNull();
    expect(mapImageLayer(listed({ 'earthx:display': { kind: 'raster' } }), 'M6')).toBeNull();
  });
});

describe('the attribution', () => {
  const display = { kind: 'map_wms' };

  it("is the source's own, else the statement of the licence, else the publisher", () => {
    expect(mapImageAttribution(listed(), { ...display, attribution: '  Example Survey ' })).toBe('Example Survey');
    const flags = { attribution_unmodified: '© Example Office {year}' } as Collection['earthx:license_flags'];
    expect(mapImageAttribution(listed({ 'earthx:license_flags': flags }), display, 2026)).toBe('© Example Office 2026');
    expect(mapImageAttribution(listed(), display)).toBe('Example Office');
    expect(mapImageAttribution(listed({ 'earthx:listing': null }), display)).toBeUndefined();
  });
});

describe('the legend', () => {
  it('is the picture of the source on the route of `api`, or none', () => {
    const layer = mapImageLayer(listed(), 'M7')!;
    expect(layerLegend(layer, [])).toEqual({ id: 'M7', title: 'Rivers map', content: { kind: 'image', url: '/listed/govdata-ab%2Fc%20d/legend' } });
    const without = mapImageLayer(listed({ 'earthx:display': { kind: 'map_wms', legend: false } }), 'M8')!;
    expect(layerLegend(without, [])).toBeNull();
  });

  it('names the mark of the layer in English', () => {
    expect(MAP_IMAGE_MARK).toBe('Map image');
  });
});
