// The map image of a listed entry (A3): which entries have one, the layer it makes and its legend. Synthetic collections only.

import { describe, expect, it } from 'vitest';

import { parseClipUrl } from './aoiClip';
import { layerBox } from './layerExtent';
import type { LayerOverlay } from './layers';
import { layerLegend } from './mapLegend';
import { holdsMapImage, layerMarkOf, MAP_IMAGE_MARK, mapImageAttribution, mapImageLayer, mapImageLegendUrl, mapImageOf, mapImageTileUrl, UNMODIFIED_TIER } from './mapImage';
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
    expect(layer.mapImage).toEqual({ entryId: 'govdata-ab/c d', legendUrl: mapImageLegendUrl('govdata-ab/c d'), kind: 'map_wms', source: 'https://data.example.org/rivers' });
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

  // A12e (E2): a WMS is marked "WMS"; another kind keeps "Map image", as does a layer kept from before the kind was noted.
  it('marks the layer by the kind of its block', () => {
    expect(layerMarkOf(mapImageLayer(listed(), 'M1')!)).toBe('WMS');
    expect(layerMarkOf(mapImageLayer(listed({ 'earthx:display': { kind: 'map_wmts' } }), 'M2')!)).toBe('Map image');
    const old = mapImageLayer(listed(), 'M3')!;
    expect(layerMarkOf({ ...old, mapImage: { entryId: 'x', legendUrl: null } })).toBe('Map image');
  });
});

// A12b: the layer of a row of "Map images" is cut to the AOI of the search in the browser, or outlined with it where the tier says it stays whole.
describe('the layer of a map image for an AOI', () => {
  const triangle: GeoJSON.Polygon = { type: 'Polygon', coordinates: [[[10, 50], [10.4, 50], [10.2, 50.3], [10, 50]]] };
  const holes: GeoJSON.MultiPolygon = { type: 'MultiPolygon', coordinates: [triangle.coordinates, [[[12, 50], [12.4, 50], [12.2, 50.3], [12, 50]]]] };
  const k5 = () => listed({ 'earthx:display': { kind: 'map_wms', tier: UNMODIFIED_TIER, bounds: [6, 47, 15, 55] } });
  const raster = (layer: NonNullable<ReturnType<typeof mapImageLayer>>) => layer.overlays[0] as Extract<LayerOverlay, { kind: 'raster' }>;

  it('is cut to the AOI in the browser: the tiles go through the protocol of `aoiClip.ts`, the route and the address of the tiles are the same', () => {
    const layer = mapImageLayer(listed(), 'M1', triangle)!;
    // MapLibre fills in the tile; the protocol reads it back with the address of the route behind it.
    const parsed = parseClipUrl(raster(layer).tileUrl.replaceAll('{z}', '3').replaceAll('{x}', '4').replaceAll('{y}', '5'))!;
    expect(parsed).toMatchObject({ z: 3, x: 4, y: 5 });
    expect(parsed.inner).toBe(mapImageTileUrl('govdata-ab/c d').replaceAll('{z}', '3').replaceAll('{x}', '4').replaceAll('{y}', '5'));
    expect(raster(layer).tileUrl).toMatch(/^earthx-clip:\/\/c\d+\/\{z\}\/\{x\}\/\{y\}\//u);
    expect(raster(layer).outline).toBeUndefined();
    expect(layer.restore).toMatchObject({ aoi: triangle, cropToAoi: true, datasetId: null, itemIds: [] });
  });

  it('never has the AOI in the address of a tile', () => {
    const url = raster(mapImageLayer(listed(), 'M1', triangle)!).tileUrl;
    expect(url).not.toMatch(/10\.4|50\.3|coordinates|Polygon/u);
  });

  it('is cut to a polygon with holes or to several polygons as well', () => {
    const layer = mapImageLayer(listed(), 'M2', holes)!;
    expect(parseClipUrl(raster(layer).tileUrl.replaceAll('{z}', '3').replaceAll('{x}', '4').replaceAll('{y}', '5'))).not.toBeNull();
    expect(layer.restore.cropToAoi).toBe(true);
  });

  it('keeps the image whole where the tier is unmodified (K5), remembers its AOI and outlines it', () => {
    const layer = mapImageLayer(k5(), 'M3', triangle)!;
    expect(raster(layer).tileUrl).toBe('/listed/govdata-ab%2Fc%20d/map/{z}/{x}/{y}');
    expect(raster(layer).outline).toBe(triangle);
    expect(layer.restore).toMatchObject({ aoi: triangle, cropToAoi: false });
  });

  it('is whole, without a cut or an outline, for a point: there is no area to cut to', () => {
    const point: GeoJSON.Point = { type: 'Point', coordinates: [10, 50] };
    for (const entry of [listed(), k5()]) {
      const layer = mapImageLayer(entry, 'M4', point)!;
      expect(raster(layer).tileUrl).toBe('/listed/govdata-ab%2Fc%20d/map/{z}/{x}/{y}');
      expect(raster(layer).outline).toBeUndefined();
      expect(layer.restore).toMatchObject({ aoi: point, cropToAoi: false });
    }
  });

  it('is whole with no AOI, as "Show on map" makes it', () => {
    const layer = mapImageLayer(k5(), 'M5')!;
    expect(raster(layer).outline).toBeUndefined();
    expect(layer.restore).toMatchObject({ aoi: null, cropToAoi: false });
  });

  it('is held by a layer of the same entry made for the same AOI, and by no other', () => {
    const layer = mapImageLayer(listed(), 'M6', triangle)!;
    expect(holdsMapImage(layer, 'govdata-ab/c d', JSON.parse(JSON.stringify(triangle)))).toBe(true);
    expect(holdsMapImage(layer, 'govdata-ab/c d', null)).toBe(false);
    expect(holdsMapImage(layer, 'other', triangle)).toBe(false);
    expect(holdsMapImage(mapImageLayer(listed(), 'M7')!, 'govdata-ab/c d', null)).toBe(true);
  });

  it('is fitted to the AOI by "Zoom to layer" where it is cut to it, and to its extent where it is whole', () => {
    expect(layerBox(mapImageLayer(listed(), 'M8', triangle)!)).toEqual([10, 50, 10.4, 50.3]);
    expect(layerBox(mapImageLayer(k5(), 'M9', triangle)!)).toEqual([6, 47, 15, 55]);
  });
});
