// @vitest-environment jsdom
//
// A14b: the raster layer of a listed entry — which entries have one, the layer and its tiles on the route of the tiler, the mark of its format,
// the legend from the TileJSON, the store and the download at the provider. Synthetic collections only.

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { providerPageOf } from './layers';
import {
  fetchRasterLegend,
  listedRasterLayer,
  listedRasterOf,
  parseRasterLegend,
  RASTER_MARK,
  rasterMarkOf,
  rasterTileJsonUrl,
  rasterTileUrl,
} from './listedRaster';
import { layerLegend } from './mapLegend';
import { useAppStore } from './store';
import type { Collection } from './types';

const DEM = (extra: Partial<Collection> = {}): Collection =>
  ({
    id: 'opendata-ab/c d',
    title: 'Elevation model',
    'earthx:entry': 'listed',
    'earthx:listing': { source_url: 'https://data.example.org/dem', publisher: 'Example Office', approved_on: '2026-12-10' },
    'earthx:display': { kind: 'raster', tier: 'display', attribution: 'Example Survey', bounds: [7.4, 46.9, 7.5, 47], min_zoom: 0, max_zoom: 13, format: 'cog' },
    ...extra,
  }) as Collection;

const TILEJSON = { tilejson: '3.0.0', 'earthx:legend': { look: 'grey', unit: 'm', rescale: [3, 800] } };

describe('which entries have a raster layer', () => {
  it('a listed entry with a block of kind raster', () => {
    expect(listedRasterOf(DEM())?.kind).toBe('raster');
  });

  it('not a full entry, not a map image or vector block, not an entry without a block', () => {
    expect(listedRasterOf(DEM({ 'earthx:entry': 'full' }))).toBeNull();
    expect(listedRasterOf(DEM({ 'earthx:display': { kind: 'map_wms' } }))).toBeNull();
    expect(listedRasterOf(DEM({ 'earthx:display': { kind: 'vector' } }))).toBeNull();
    expect(listedRasterOf(DEM({ 'earthx:display': null }))).toBeNull();
  });
});

describe('the mark of the format', () => {
  it.each([
    ['cog', 'GeoTIFF'],
    ['geotiff', 'GeoTIFF'],
    ['JP2', 'JPEG2000'],
    ['aaigrid', 'ASCII Grid'],
    ['hfa', 'ERDAS IMG'],
    ['netcdf', 'NetCDF'],
    ['hdf5', 'HDF5'],
  ])('%s is %s', (format, mark) => {
    expect(rasterMarkOf({ kind: 'raster', format })).toBe(mark);
  });

  it('a format it does not know, or none, is "Raster"', () => {
    expect(rasterMarkOf({ kind: 'raster', format: 'tiff_unread' })).toBe(RASTER_MARK);
    expect(rasterMarkOf({ kind: 'raster' })).toBe(RASTER_MARK);
    expect(rasterMarkOf(null)).toBe(RASTER_MARK);
  });
});

describe('the layer of raster tiles', () => {
  it('draws the tiles of the tiler, never an address of the source', () => {
    expect(rasterTileUrl('opendata-ab/c d')).toBe('/rasters/opendata-ab%2Fc%20d/{z}/{x}/{y}.png');
    expect(rasterTileJsonUrl('opendata-ab/c d')).toBe('/rasters/opendata-ab%2Fc%20d/tilejson.json');
    const layer = listedRasterLayer(DEM(), 'M10')!;
    expect(layer).toMatchObject({
      id: 'M10',
      name: 'Elevation model',
      derived: 'listed_raster',
      listedRaster: { entryId: 'opendata-ab/c d', mark: 'GeoTIFF', legend: null, source: 'https://data.example.org/dem' },
    });
    expect(layer.overlays).toEqual([
      { kind: 'raster', tileUrl: '/rasters/opendata-ab%2Fc%20d/{z}/{x}/{y}.png', bounds: [7.4, 46.9, 7.5, 47], minZoom: 0, maxZoom: 13, attribution: 'Example Survey' },
    ]);
  });

  it('takes the world for a broken extent, the whole width across the antimeridian and keeps the levels in order', () => {
    const world = listedRasterLayer(DEM({ 'earthx:display': { kind: 'raster', bounds: [1, 2] } }), 'M1')!.overlays[0];
    expect(world).toMatchObject({ bounds: [-180, -85.051129, 180, 85.051129], minZoom: 0, maxZoom: 14 });
    const across = listedRasterLayer(DEM({ 'earthx:display': { kind: 'raster', bounds: [170, -20, -170, -10] } }), 'M2')!.overlays[0];
    expect(across).toMatchObject({ bounds: [-180, -20, 180, -10] });
    const odd = listedRasterLayer(DEM({ 'earthx:display': { kind: 'raster', min_zoom: 9, max_zoom: 3 } }), 'M3')!.overlays[0];
    expect(odd).toMatchObject({ minZoom: 9, maxZoom: 9 });
  });

  it('has no layer for an entry without a raster block', () => {
    expect(listedRasterLayer(DEM({ 'earthx:display': { kind: 'vector' } }), 'M1')).toBeNull();
  });

  it('downloads at the page of the provider, and is locked without one', () => {
    expect(providerPageOf(listedRasterLayer(DEM(), 'M1')!)).toBe('https://data.example.org/dem');
    expect(providerPageOf(listedRasterLayer(DEM({ 'earthx:listing': {} } as Partial<Collection>), 'M1')!)).toBeNull();
  });
});

describe('the legend of the TileJSON', () => {
  it('a grey picture is a bar of its stretch with its unit', () => {
    expect(parseRasterLegend(TILEJSON)).toEqual({ kind: 'bar', min: 3, max: 800, unit: 'm' });
  });

  it('classes are value and colour; a row that does not read is left out', () => {
    const classes = [{ value: 1, colour: '#1f77b4' }, { value: 2.5, colour: '#ff0000' }, { value: 3, colour: 'red' }, null, { value: 7, colour: '#aec7e8' }];
    expect(parseRasterLegend({ 'earthx:legend': { look: 'classes', classes } })).toEqual({
      kind: 'classes',
      classes: [
        { value: 1, name: '', colour: '#1f77b4' },
        { value: 7, name: '', colour: '#aec7e8' },
      ],
    });
  });

  it.each([
    [null],
    ['text'],
    [{}],
    [{ 'earthx:legend': { look: 'rgb' } }],
    [{ 'earthx:legend': { look: 'grey', rescale: [5, 5] } }],
    [{ 'earthx:legend': { look: 'grey', rescale: [1, 'x'] } }],
    [{ 'earthx:legend': { look: 'classes', classes: [] } }],
  ])('%j has none', (document) => {
    expect(parseRasterLegend(document)).toBeNull();
  });

  it('a TileJSON that does not come or is no JSON gives none', async () => {
    expect(await fetchRasterLegend('x', vi.fn(async () => new Response('', { status: 404 })))).toBeNull();
    expect(await fetchRasterLegend('x', vi.fn(async () => new Response('not json', { status: 200 })))).toBeNull();
    expect(await fetchRasterLegend('x', vi.fn(async () => Promise.reject(new Error('offline'))))).toBeNull();
  });

  it('the legend box shows the bar or the classes of the layer', () => {
    const layer = listedRasterLayer(DEM(), 'M1')!;
    expect(layerLegend(layer, [])).toBeNull();
    const grey = { ...layer, listedRaster: { ...layer.listedRaster!, legend: parseRasterLegend(TILEJSON) } };
    expect(layerLegend(grey, [])?.content).toEqual({ kind: 'bar', colormap: '', min: 3, max: 800, unit: 'm' });
  });
});

describe('the store', () => {
  const state = () => useAppStore.getState();

  beforeEach(() => {
    useAppStore.setState({ layers: [], notice: null });
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('adds the layer at the top at once and gives it the legend when the TileJSON comes', async () => {
    const fetcher = vi.fn(async () => new Response(JSON.stringify(TILEJSON), { status: 200 }));
    vi.stubGlobal('fetch', fetcher);
    await state().showListedRaster(DEM());
    expect(state().layers).toHaveLength(1);
    expect(state().layers[0]).toMatchObject({ derived: 'listed_raster', visible: true, listedRaster: { legend: { kind: 'bar', min: 3, max: 800 } } });
    expect(state().notice).toBe('Added "Elevation model" to layers.');
    expect(fetcher).toHaveBeenCalledWith('/rasters/opendata-ab%2Fc%20d/tilejson.json');
  });

  it('shows a layer already there again without asking for its TileJSON again', async () => {
    const fetcher = vi.fn(async () => new Response('', { status: 503 }));
    vi.stubGlobal('fetch', fetcher);
    await state().showListedRaster(DEM());
    expect(state().layers[0].listedRaster?.legend).toBeNull();
    state().toggleLayerVisible(state().layers[0].id);
    await state().showListedRaster(DEM());
    await state().showListedRaster(DEM());
    expect(state().layers).toHaveLength(1);
    expect(state().layers[0].visible).toBe(true);
    expect(fetcher).toHaveBeenCalledTimes(1);
    expect(state().notice).toBe('"Elevation model" is in layers.');
  });

  it('leaves a layer that was removed while the TileJSON was coming', async () => {
    let release: (res: Response) => void = () => undefined;
    vi.stubGlobal('fetch', vi.fn(() => new Promise<Response>((resolve) => (release = resolve))));
    const shown = state().showListedRaster(DEM());
    useAppStore.setState({ layers: [] });
    release(new Response(JSON.stringify(TILEJSON), { status: 200 }));
    await shown;
    expect(state().layers).toEqual([]);
  });
});
