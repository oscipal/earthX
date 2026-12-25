import { describe, expect, it } from 'vitest';

import { SENTINEL_2_PRESETS } from './fixtures/indexPresets';
import { indexPresetsOf } from './indexPresets';
import { RGB } from './processingBands';
import { DEFAULT_RANGE } from './processingPreview';
import { parseTileJson } from './processing';
import type { Collection } from './types';
import {
  bandTileUrl,
  colourPlacesOf,
  colourStats,
  colourTileUrl,
  defaultRange,
  classRender,
  isClassBand,
  isOverview,
  isResultExpired,
  MIN_REMAINING_MS,
  ownRangeOf,
  presetOfResultBand,
  rangeOfRender,
  rangeOfTileUrl,
  renderOfRange,
  restyledTileUrl,
  resultBands,
  resultGsd,
  resultLayerName,
  resultRender,
  resultStats,
  resultPathOfTileUrl,
  resultTileTemplate,
  startPlaceOf,
  tilesHref,
} from './resultLayer';

const ID = 'ZyXwVuTsRqPoNmLkJiHg_-';
const HREF = `/results/${ID}/WebMercatorQuad/tilejson.json`;

describe('the link to the tiles of a result', () => {
  it('is the one path the tiler serves', () => {
    expect(tilesHref({ tiles: { href: HREF } })).toBe(HREF);
  });

  it('is the path alone for an absolute link: the tiles are read through this host, never from the one named', () => {
    expect(tilesHref({ tiles: { href: `http://localhost:8001${HREF}` } })).toBe(HREF);
    expect(tilesHref({ tiles: { href: `https://tiles.example.org${HREF}` } })).toBe(HREF);
  });

  it.each([
    ['no link', {}],
    ['a link without an address', { tiles: {} }],
    ['an address that is not text', { tiles: { href: 5 } }],
    ['an address with credentials', { tiles: { href: `https://user:pw@example.org${HREF}` } }],
    ['an absolute address with a query', { tiles: { href: `https://example.org${HREF}?x=1` } }],
    ['an absolute address with a fragment', { tiles: { href: `https://example.org${HREF}#x` } }],
    ['an address of another scheme', { tiles: { href: `javascript://example.org${HREF}` } }],
    ['an absolute address of another path', { tiles: { href: 'https://example.org/processing/x' } }],
    ['a host-relative address with two slashes', { tiles: { href: `/${HREF}` } }],
    ['an identifier of the wrong length', { tiles: { href: `/results/${ID}x/WebMercatorQuad/tilejson.json` } }],
    ['an identifier with a dot', { tiles: { href: `/results/${ID.slice(0, 20)}../WebMercatorQuad/tilejson.json` } }],
    ['a path that climbs out', { tiles: { href: `/results/../${ID}/WebMercatorQuad/tilejson.json` } }],
    ['another matrix set', { tiles: { href: `/results/${ID}/WorldCRS84Quad/tilejson.json` } }],
    ['a query', { tiles: { href: `${HREF}?x=1` } }],
    ['a line break', { tiles: { href: `${HREF}\n` } }],
    ['a file of the job API', { tiles: { href: '/processing/jobs/AbCdEfGhIjKlMnOpQrSt_-/results/result.tif' } }],
  ])('is none for %s', (_, doc) => {
    expect(tilesHref(doc as never)).toBeNull();
  });

  it('takes the tiles of a result read with a key from /keyed/ of the api, for its owner (M5-48 §2.10)', () => {
    const keyed = `/keyed${HREF}`;
    expect(tilesHref({ tiles: { href: keyed } })).toBe(keyed);
    expect(tilesHref({ tiles: { href: `https://earthx.example.org${keyed}` } })).toBe(keyed);
    expect(resultTileTemplate(keyed)).toBe(`/keyed/results/${ID}/tiles/WebMercatorQuad/{z}/{x}/{y}?tilesize=256`);
    expect(resultPathOfTileUrl(resultTileTemplate(keyed))).toBe(`/keyed/results/${ID}`);
    expect(resultPathOfTileUrl(resultTileTemplate(HREF))).toBe(`/results/${ID}`);
    for (const other of [`/keyed/keyed${HREF}`, `/other${HREF}`, `/keyed/collections/x/results/${ID}/WebMercatorQuad/tilejson.json`]) {
      expect(tilesHref({ tiles: { href: other } })).toBeNull();
    }
  });

  it('gives a tile template for 256-pixel tiles, and refuses any other address', () => {
    expect(resultTileTemplate(HREF)).toBe(`/results/${ID}/tiles/WebMercatorQuad/{z}/{x}/{y}?tilesize=256`);
    expect(() => resultTileTemplate('https://example.org/x')).toThrow('not the tiles of a result');
  });
});

describe('the TileJSON of a result', () => {
  const good = { bounds: [10, 50, 11, 51], minzoom: 8, maxzoom: 14, data_type: 'float32', tiles: ['x'] };

  it('is read for its bounds, levels and data type', () => {
    expect(parseTileJson(good)).toEqual({ bounds: [10, 50, 11, 51], minZoom: 8, maxZoom: 14, dataType: 'float32' });
    expect(parseTileJson({ ...good, data_type: undefined })?.dataType).toBeNull();
  });

  it.each([
    ['nothing', null],
    ['text', 'x'],
    ['no bounds', { ...good, bounds: undefined }],
    ['three bounds', { ...good, bounds: [1, 2, 3] }],
    ['bounds that are text', { ...good, bounds: ['1', '2', '3', '4'] }],
    ['bounds that are not finite', { ...good, bounds: [1, 2, 3, null] }],
    ['no levels', { ...good, minzoom: undefined }],
    ['levels the wrong way round', { ...good, minzoom: 12, maxzoom: 4 }],
  ])('is nothing for %s', (_, value) => {
    expect(parseTileJson(value)).toBeNull();
  });
});

describe('how a result is drawn', () => {
  it('gives a float result the range and colormap of the preview', () => {
    expect(resultRender('float32', DEFAULT_RANGE)).toEqual({ rescale: '-1,1', colormapName: 'rdylgn' });
    expect(resultRender('float64', { vmin: '0', vmax: '0.5', colormap: '' })).toEqual({ rescale: '0,0.5' });
  });

  it.each(['uint16', 'int16', 'uint8'])('draws a %s result with the range of the panel, as a float one', (dataType) => {
    expect(resultRender(dataType, DEFAULT_RANGE)).toEqual({ rescale: '-1,1', colormapName: 'rdylgn' });
  });

  it('draws a band of classes, and a result of no known type, as it is', () => {
    expect(resultRender('uint8', DEFAULT_RANGE, null, null, false, null, true)).toEqual({});
    expect(resultRender(null, DEFAULT_RANGE)).toEqual({});
  });

  it('draws a float result without a range when the range is no range', () => {
    expect(resultRender('float32', { vmin: '1', vmax: '1', colormap: 'rdylgn' })).toEqual({ colormapName: 'rdylgn' });
  });
});

// The statistics of the AOI as the results document carries them (`properties.bands[].statistics`, M4-32a).
const band = (statistics: Record<string, unknown> | undefined) => ({ name: 'b', data_type: 'float32', statistics });
const dem = { minimum: 100, maximum: 2400, mean: 900, count: 1000, valid_percent: 100, percentile_2: 180, percentile_98: 1900 };
const ndvi = { minimum: -0.3, maximum: 0.9, mean: 0.4, count: 1000, valid_percent: 90, percentile_2: -0.05, percentile_98: 0.8 };
const stats = (statistics: Record<string, unknown>, expression = false) =>
  resultStats({ bands: [band(statistics)], ...(expression ? { 'processing:expression': { format: 'numexpr', expression: 'a' } } : {}) });

describe('the statistics of a result', () => {
  it('are read from the bands of the properties, with the 2nd and 98th percentile', () => {
    expect(stats(dem)).toEqual({
      bands: [{ minimum: 100, maximum: 2400, percentile2: 180, percentile98: 1900 }],
      expression: false,
    });
  });

  it('know a Band math result by its expression', () => {
    expect(stats(ndvi, true)?.expression).toBe(true);
  });

  it.each([
    ['no properties', undefined],
    ['no bands', {}],
    ['no bands in a list', { bands: [] }],
    ['bands that are not a list', { bands: 'x' }],
    ['a band without statistics (a result from before M4-32a)', { bands: [band(undefined)] }],
    ['bands that are not objects', { bands: [null, 7] }],
    ['a band without a valid pixel', { bands: [band({ count: 0, valid_percent: 0 })] }],
    ['values that are not numbers', { bands: [band({ count: 5, minimum: 'a', maximum: null })] }],
  ])('are nothing for %s', (_, properties) => {
    expect(resultStats(properties as never)).toBeNull();
  });

  it('keep the band that has values where another has none', () => {
    const read = resultStats({ bands: [band({ count: 0, valid_percent: 0 }), band(dem)] });
    expect(read?.bands).toEqual([
      { minimum: null, maximum: null, percentile2: null, percentile98: null },
      { minimum: 100, maximum: 2400, percentile2: 180, percentile98: 1900 },
    ]);
  });
});

describe('the colour scale of a result (plan §6.7)', () => {
  // Otto, 11.11.2026: drawn as it is only for classes; Sentinel-2 as uint16 and heights as int16 are quantities.
  it.each(['uint8', 'uint16', 'int16', 'uint32', 'int32'])('is the 2nd to 98th percentile in viridis for whole numbers of %s too', (dataType) => {
    expect(resultRender(dataType, DEFAULT_RANGE, stats(dem))).toEqual({ rescale: '180,1900', colormapName: 'viridis' });
  });

  it('is nothing for a band of classes, and for a result of no known type', () => {
    expect(resultRender('uint8', DEFAULT_RANGE, stats(dem), null, false, null, true)).toEqual({});
    expect(resultRender(null, DEFAULT_RANGE, stats(dem))).toEqual({});
    expect(defaultRange({ dataType: 'uint8', stats: stats(dem), classes: true }, DEFAULT_RANGE)).toBeNull();
    expect(defaultRange({ dataType: 'uint16', stats: stats(dem) }, DEFAULT_RANGE)).toEqual({ vmin: '180', vmax: '1900', colormap: 'viridis' });
  });

  it('is 2–98 % of the statistics in viridis for a float result of an unknown quantity (rule 4)', () => {
    expect(resultRender('float32', DEFAULT_RANGE, stats(dem))).toEqual({ rescale: '180,1900', colormapName: 'viridis' });
  });

  it('is the lowest 2nd and the highest 98th percentile over the bands', () => {
    const two = resultStats({ bands: [band(dem), band({ ...dem, percentile_2: 50, percentile_98: 1500 })] });
    expect(resultRender('float32', DEFAULT_RANGE, two)).toEqual({ rescale: '50,1900', colormapName: 'viridis' });
  });

  it('leaves an index at −1…1 in rdylgn, judged by its values (rule 3)', () => {
    expect(resultRender('float32', DEFAULT_RANGE, stats(ndvi, true))).toEqual({ rescale: '-1,1', colormapName: 'rdylgn' });
  });

  it.each([
    ['a 98th percentile above 1', { ...ndvi, percentile_98: 1.2 }],
    ['a 2nd percentile below −1', { ...ndvi, percentile_2: -1.5 }],
  ])('does not call a Band math result an index with %s', (_, statistics) => {
    const { percentile_2: low, percentile_98: high } = statistics;
    expect(resultRender('float32', DEFAULT_RANGE, stats(statistics, true))).toEqual({
      rescale: `${low},${high}`,
      colormapName: 'viridis',
    });
  });

  // NM4-19, Frage 8 (Otto, 28.10.2026): the NDVI of a real scene has single pixels beyond ±1 (exactly −1.3…1.5 here), and a
  // coarser read smooths them away. The index is judged by the 2–98 %, so that the exact and the coarse measure agree.
  it('calls a Band math result an index when only single pixels lie beyond −1…1 (the 2–98 % do not)', () => {
    const outliers = { ...ndvi, minimum: -1.3, maximum: 1.5, percentile_2: 0, percentile_98: 0.91 };
    expect(resultRender('float32', DEFAULT_RANGE, stats(outliers, true))).toEqual({ rescale: '-1,1', colormapName: 'rdylgn' });
    expect(defaultRange({ dataType: 'float32', stats: stats(outliers, true) }, DEFAULT_RANGE)).toEqual({ vmin: '-1', vmax: '1', colormap: 'rdylgn' });
  });

  it('never calls the outlier case an index without a Band math step', () => {
    const outliers = { ...ndvi, minimum: -1.3, maximum: 1.5, percentile_2: 0, percentile_98: 0.91 };
    expect(resultRender('float32', DEFAULT_RANGE, stats(outliers))).toEqual({ rescale: '0,0.91', colormapName: 'viridis' });
  });

  it('judges an index by the minimum and maximum where a band has no percentiles', () => {
    const flat = { ...ndvi, percentile_2: null, percentile_98: null };
    expect(resultRender('float32', DEFAULT_RANGE, stats(flat, true))).toEqual({ rescale: '-1,1', colormapName: 'rdylgn' });
    expect(resultRender('float32', DEFAULT_RANGE, stats({ ...flat, maximum: 1.5 }, true))).toEqual({ rescale: '-0.3,1.5', colormapName: 'viridis' });
  });

  it('does not call a result an index by its values alone: a DEM scaled into 0…1 without an expression is not one', () => {
    expect(resultRender('float32', DEFAULT_RANGE, stats({ ...ndvi, minimum: 0, maximum: 1 }))).toEqual({
      rescale: '-0.05,0.8',
      colormapName: 'viridis',
    });
  });

  it('takes an index from the bands that have values when another has none', () => {
    const mixed = resultStats({
      bands: [band({ count: 0, valid_percent: 0 }), band(ndvi)],
      'processing:expression': { format: 'numexpr', expression: 'a' },
    });
    expect(resultRender('float32', DEFAULT_RANGE, mixed)).toEqual({ rescale: '-1,1', colormapName: 'rdylgn' });
  });

  it('holds the range the job was started with by hand, before the statistics (rule 2)', () => {
    const hand = { vmin: '0', vmax: '3000', colormap: 'terrain' };
    expect(resultRender('float32', DEFAULT_RANGE, stats(dem), hand)).toEqual({ rescale: '0,3000', colormapName: 'terrain' });
    expect(resultRender('float32', DEFAULT_RANGE, stats(ndvi, true), { ...DEFAULT_RANGE, vmax: '2' })).toEqual({
      rescale: '-1,2',
      colormapName: 'rdylgn',
    });
    expect(resultRender('float32', DEFAULT_RANGE, null, hand)).toEqual({ rescale: '0,3000', colormapName: 'terrain' });
  });

  it('does not take the range of the panel for a result with statistics: it is that of another job', () => {
    const hand = { vmin: '0', vmax: '3000', colormap: 'terrain' };
    expect(resultRender('float32', hand, stats(dem))).toEqual({ rescale: '180,1900', colormapName: 'viridis' });
    expect(resultRender('float32', hand, stats(ndvi, true))).toEqual({ rescale: '-1,1', colormapName: 'rdylgn' });
    expect(resultRender('float32', hand, stats(dem), null)).toEqual({ rescale: '180,1900', colormapName: 'viridis' });
  });

  it('draws a band of classes as it is, with or without statistics or a range of its own (rule 1)', () => {
    expect(resultRender('uint16', DEFAULT_RANGE, stats(dem), null, false, null, true)).toEqual({});
    expect(resultRender('int32', { vmin: '0', vmax: '3', colormap: 'terrain' }, stats(dem), DEFAULT_RANGE, false, null, true)).toEqual({});
  });

  it('draws whole numbers that are no classes with the range set by hand (rule 2)', () => {
    expect(resultRender('int16', DEFAULT_RANGE, stats(dem), { vmin: '0', vmax: '3000', colormap: 'terrain' })).toEqual({ rescale: '0,3000', colormapName: 'terrain' });
  });

  it('is the range of the panel without statistics (rule 5)', () => {
    expect(resultRender('float32', DEFAULT_RANGE, null)).toEqual({ rescale: '-1,1', colormapName: 'rdylgn' });
    expect(resultRender('float32', DEFAULT_RANGE)).toEqual({ rescale: '-1,1', colormapName: 'rdylgn' });
  });

  it('is minimum…maximum where the percentiles meet, and the panel where those meet too', () => {
    const flat = { ...dem, percentile_2: 500, percentile_98: 500 };
    expect(resultRender('float32', DEFAULT_RANGE, stats(flat))).toEqual({ rescale: '100,2400', colormapName: 'viridis' });
    const constant = { count: 9, valid_percent: 100, minimum: 7, maximum: 7, mean: 7, percentile_2: 7, percentile_98: 7 };
    expect(resultRender('float32', DEFAULT_RANGE, stats(constant))).toEqual({ rescale: '-1,1', colormapName: 'rdylgn' });
  });

  it('is minimum…maximum where a statistics has no percentiles', () => {
    const { percentile_2: _low, percentile_98: _high, ...bare } = dem;
    expect(resultRender('float32', DEFAULT_RANGE, stats(bare))).toEqual({ rescale: '100,2400', colormapName: 'viridis' });
  });

  it('is never a range the tiler would refuse: no NaN, no infinity, low below high', () => {
    for (const statistics of [{ ...dem, percentile_2: Infinity }, { ...dem, percentile_98: NaN }, { ...dem, minimum: NaN }]) {
      const { rescale } = resultRender('float32', DEFAULT_RANGE, stats(statistics));
      const [low, high] = (rescale ?? '').split(',').map(Number);
      expect(Number.isFinite(low) && Number.isFinite(high) && low < high).toBe(true);
    }
  });

  it('draws a result of an unknown data type as it is, statistics or not', () => {
    expect(resultRender(null, DEFAULT_RANGE, stats(dem))).toEqual({});
  });
});

describe('the pixel size of a result', () => {
  it('is the stated one for a projected CRS', () => {
    expect(resultGsd(10, 1000, [10, 50, 11, 51])).toBe(10);
  });

  it('is worked out from the columns for a geographic CRS, at the middle latitude', () => {
    // A degree of longitude is 111.3 km at the equator and half of that at 60 degrees.
    const equator = resultGsd(null, 1000, [0, -0.5, 1, 0.5])!;
    const sixty = resultGsd(null, 1000, [0, 59.5, 1, 60.5])!;
    expect(equator).toBeCloseTo(111.32, 1);
    expect(sixty).toBeCloseTo(equator / 2, 1);
  });

  it.each([null, 0, -5])('is not known with %s columns and no stated size', (width) => {
    expect(resultGsd(null, width, [0, 0, 1, 1])).toBeNull();
  });
});

describe('"Overview"', () => {
  const base = { gsd: 10, viewport: null, maxZoom: 14 };

  it('is shown where the tile of the map is coarser than the result', () => {
    // Tile level round(zoom + 1): level 6 is 2.4 km, level 14 is 9.5 m.
    expect(isOverview({ ...base, mapZoom: 5 })).toBe(true);
    expect(isOverview({ ...base, mapZoom: 11.4 })).toBe(true); // level 12: 38 m
  });

  it('is not shown once the tile is as fine as the result', () => {
    expect(isOverview({ ...base, mapZoom: 13 })).toBe(false);
    expect(isOverview({ ...base, mapZoom: 20 })).toBe(false);
  });

  it('holds the level at the finest one of the result', () => {
    // The tiler has nothing finer than level 11 here; the map stretches it, and it stays an overview.
    expect(isOverview({ gsd: 10, viewport: null, maxZoom: 11, mapZoom: 18 })).toBe(true);
  });

  it('judges by the part of the view nearest the equator, where the tile is coarsest', () => {
    // Level 13: 19 m at the equator, 12 m at 50 degrees north.
    expect(isOverview({ gsd: 15, mapZoom: 12, maxZoom: 14, viewport: [10, 50, 11, 51] })).toBe(false);
    expect(isOverview({ gsd: 15, mapZoom: 12, maxZoom: 14, viewport: [10, -1, 11, 1] })).toBe(true);
    expect(isOverview({ gsd: 15, mapZoom: 12, maxZoom: 14, viewport: [10, -1, 11, 51] })).toBe(true);
    expect(isOverview({ gsd: 15, mapZoom: 12, maxZoom: 14, viewport: [10, -51, 11, -50] })).toBe(false);
  });

  it('is not claimed for a result whose pixel size is not known', () => {
    expect(isOverview({ ...base, gsd: null, mapZoom: 2 })).toBe(false);
  });

  it('copes with the poles', () => {
    expect(() => isOverview({ ...base, mapZoom: 10, viewport: [0, 89.9, 1, 90] })).not.toThrow();
  });
});

describe('when a result layer expires', () => {
  const now = Date.parse('2026-10-20T12:00:00Z');
  const at = (ms: number) => new Date(now + ms).toISOString();

  it('is a minute before the results go', () => {
    expect(isResultExpired(at(MIN_REMAINING_MS + 1), now)).toBe(false);
    expect(isResultExpired(at(MIN_REMAINING_MS), now)).toBe(true);
    expect(isResultExpired(at(-1000), now)).toBe(true);
  });

  it('is expired when the time is not a time', () => {
    expect(isResultExpired('soon', now)).toBe(true);
  });
});

describe('the name of the layer', () => {
  it.each([
    ['Band math · Sentinel-2 L2A', 'Result · Band math'],
    ['Band math · Sentinel-2 L2A · 3/25', 'Result · Band math'],
    ['Reproject and resample, Band math · Copernicus DEM', 'Result · Reproject and resample, Band math'],
    ['', 'Result'],
    [null, 'Result'],
  ])('is made from the title %j', (title, name) => {
    expect(resultLayerName(title)).toBe(name);
  });
});

describe('the range of a result layer in its view', () => {
  const TEMPLATE = resultTileTemplate(HREF);
  const DEM = resultStats({ bands: [{ statistics: { count: 9, minimum: 100, maximum: 2400, percentile_2: 180, percentile_98: 1900 } }] });

  it('is read from the tile URL the layer draws with, or empty where it asks for none', () => {
    expect(rangeOfTileUrl(`${TEMPLATE}&colormap_name=terrain&rescale=0%2C3000`)).toEqual({ vmin: '0', vmax: '3000', colormap: 'terrain' });
    expect(rangeOfTileUrl(`${TEMPLATE}&rescale=-1%2C1`)).toEqual({ vmin: '-1', vmax: '1', colormap: '' });
    expect(rangeOfTileUrl(TEMPLATE)).toEqual({ vmin: '', vmax: '', colormap: '' });
    expect(rangeOfTileUrl('no query at all')).toEqual({ vmin: '', vmax: '', colormap: '' });
  });

  it('comes back to the same render and URL, and a bad range makes none', () => {
    const range = { vmin: '0', vmax: '3000', colormap: 'terrain' };
    expect(renderOfRange(range)).toEqual({ rescale: '0,3000', colormapName: 'terrain' });
    expect(rangeOfRender({ rescale: '0,3000', colormapName: 'terrain' })).toEqual(range);
    expect(renderOfRange({ vmin: '', vmax: '1', colormap: '' })).toBeNull();
    expect(renderOfRange({ vmin: '2', vmax: '1', colormap: '' })).toBeNull();
    expect(renderOfRange({ vmin: '1', vmax: '1', colormap: '' })).toBeNull();
  });

  it('restyles the URL from its template: the style is replaced, never added to', () => {
    const once = restyledTileUrl(`${TEMPLATE}&colormap_name=viridis&rescale=180%2C1900`, { rescale: '0,3000', colormapName: 'terrain' });
    expect(once).toBe(`${TEMPLATE}&colormap_name=terrain&rescale=0%2C3000`);
    expect(restyledTileUrl(once, { rescale: '1,2' })).toBe(`${TEMPLATE}&rescale=1%2C2`);
    expect(restyledTileUrl(once, {})).toBe(TEMPLATE);
    expect(restyledTileUrl(TEMPLATE, { rescale: '1,2' })).toBe(`${TEMPLATE}&rescale=1%2C2`);
  });

  it('keeps the band (`bidx`) of a result when the style is replaced, and sets it from the place in the file', () => {
    const second = bandTileUrl(TEMPLATE, 1, { rescale: '0,1', colormapName: 'greys' });
    expect(second).toBe(`${TEMPLATE}&bidx=2&colormap_name=greys&rescale=0%2C1`);
    expect(restyledTileUrl(second, { rescale: '1,2' })).toBe(`${TEMPLATE}&bidx=2&rescale=1%2C2`);
    expect(restyledTileUrl(second, {})).toBe(`${TEMPLATE}&bidx=2`);
    expect(bandTileUrl(second, 0, {})).toBe(`${TEMPLATE}&bidx=1`);
    expect(rangeOfTileUrl(second)).toEqual({ vmin: '0', vmax: '1', colormap: 'greys' });
  });

  it('has the default of the statistics for "auto", the range of the panel without them, none for classes', () => {
    expect(defaultRange({ dataType: 'float32', stats: DEM }, DEFAULT_RANGE)).toEqual({ vmin: '180', vmax: '1900', colormap: 'viridis' });
    expect(defaultRange({ dataType: 'float32', stats: null }, { vmin: '0', vmax: '2', colormap: 'plasma' })).toEqual({ vmin: '0', vmax: '2', colormap: 'plasma' });
    expect(defaultRange({ dataType: 'uint16', stats: DEM }, DEFAULT_RANGE)).toEqual({ vmin: '180', vmax: '1900', colormap: 'viridis' });
    expect(defaultRange({ dataType: 'uint16', stats: DEM, classes: true }, DEFAULT_RANGE)).toBeNull();
    expect(defaultRange({ dataType: null, stats: DEM }, DEFAULT_RANGE)).toBeNull();
  });
});

describe('the bands of a result (NM4-43e PR 2)', () => {
  const band = (name: unknown, minimum: number, maximum: number) => ({ name, statistics: { count: 9, minimum, maximum } });
  const steps = [{ op: 'band_math', params: { expression: 'a', name: 'ndvi' } }, { op: 'mask', params: { source: 'scl' } }];

  it('keeps the order of the file and the name of each band', () => {
    expect(resultBands({ bands: [band('ndvi', -1, 1), band('red', 0, 1)] }, { steps }).map((b) => b.name)).toEqual(['ndvi', 'red']);
  });

  it('gives a band with no name an empty one, and a result without bands none', () => {
    expect(resultBands({ bands: [band(7, 0, 1)] }, null)[0].name).toBe('');
    expect(resultBands({}, null)).toEqual([]);
    expect(resultBands(undefined, null)).toEqual([]);
    expect(resultBands({ bands: 'x' }, null)).toEqual([]);
  });

  it('leaves the statistics of a band without a valid pixel empty', () => {
    expect(resultBands({ bands: [{ name: 'a', statistics: { count: 0, minimum: 1, maximum: 2 } }] }, null)[0].stats).toBeNull();
  });

  it('judges the band by the steps of the order when it is known, else by the property of the job', () => {
    const bands = { bands: [band('ndvi', -1, 1), band('red', 0, 1)], 'processing:expression': {} };
    expect(resultBands(bands, { steps }).map((b) => b.stats?.expression)).toEqual([true, false]);
    expect(resultBands(bands, null).map((b) => b.stats?.expression)).toEqual([true, true]);
  });

  it('gives a band the look of the source band where the result says it holds its values (M5-68), and no other band', () => {
    const look = { colormap: 'viridis', scale: 'fixed' as const, low: 0, high: 100 };
    const kept = (name: string) => (name === 'cloud' || name === 'ndvi' || name === 'red' ? look : null);
    const source = (one: ReturnType<typeof band>) => ({ ...one, 'earthx:source_values': true });
    const bands = resultBands({ bands: [band('ndvi', -1, 1), source(band('cloud', 0, 100)), band('red', 0, 1)] }, { steps }, () => null, kept);
    expect(bands.map((b) => b.look)).toEqual([null, look, null]);
    // The result says it, not the order: a band of the source is known without it, and nothing is guessed from the steps.
    expect(resultBands({ bands: [source(band('cloud', 0, 100))] }, null, () => null, kept)[0].look).toEqual(look);
    expect(resultBands({ bands: [band('red', 0, 1)] }, { steps: [] }, () => null, kept)[0].look).toBeNull();
    // Only `true` says it.
    expect(resultBands({ bands: [{ ...band('cloud', 0, 100), 'earthx:source_values': 'yes' }] }, null, () => null, kept)[0].look).toBeNull();
    // Where no preset is the band, its look draws it.
    expect(presetOfResultBand(bands[1], [])).toEqual({ vmin: '0', vmax: '100', colormap: 'viridis' });
  });

  it('draws a band with the range saved for it, a result of one band with the range of the job', () => {
    const own = { vmin: '0', vmax: '1', colormap: 'greys' };
    const job = { range: own, bandRanges: { red: { vmin: '2', vmax: '3', colormap: '' } } };
    const two = resultBands({ bands: [band('ndvi', 0, 1), band('red', 0, 1)] }, null);
    expect(ownRangeOf(job, two, 0)).toBeNull(); // the range of the job is for a result of one band
    expect(ownRangeOf(job, two, 1)).toEqual({ vmin: '2', vmax: '3', colormap: '' });
    expect(ownRangeOf(job, two, 5)).toBeNull();
    expect(ownRangeOf(job, two.slice(0, 1), 0)).toEqual(own);
    expect(ownRangeOf(job, [], 0)).toEqual(own);
  });
});

describe('the band a result layer starts with (Otto, 31.10.2026)', () => {
  const bands = ['red', 'ndvi', 'ndwi', 'green'].map((name) => ({ name, stats: null }));
  const order = (...names: string[]) => ({ steps: names.map((name) => ({ op: 'band_math', params: { expression: 'a', name } })) });

  it('is the band the preview showed when the job was started, if the result has it', () => {
    expect(startPlaceOf(bands, order('ndvi', 'ndwi'), 'green')).toBe(3);
    expect(startPlaceOf(bands, null, 'ndvi')).toBe(1);
  });

  it('is the last result of the order where that band is unknown or not in the result', () => {
    expect(startPlaceOf(bands, order('ndvi', 'ndwi'), null)).toBe(2);
    expect(startPlaceOf(bands, order('ndvi', 'ndwi'), 'blue')).toBe(2);
    expect(startPlaceOf(bands, order('ndvi', 'gone'), null)).toBe(1);
  });

  it('is the first band without a result of Band math, or without the order', () => {
    expect(startPlaceOf(bands, { steps: [{ op: 'mask', params: { source: 'scl' } }] }, null)).toBe(0);
    expect(startPlaceOf(bands, null, null)).toBe(0);
    expect(startPlaceOf([], null, 'x')).toBe(0);
  });
});

describe('the colour picture of a result (NM4-64)', () => {
  const stats = (p2: number, p98: number) => ({ count: 9, minimum: p2 - 0.01, maximum: p98 + 0.01, percentile_2: p2, percentile_98: p98 });
  const file = (...names: string[]) => names.map((name) => ({ name, stats: resultBands({ bands: [{ name, statistics: stats(0.1, 0.5) }] }, null)[0].stats }));
  const order = (...names: string[]) => ({ steps: names.map((name) => ({ op: 'band_math', params: { expression: 'a', name } })) });
  const TRUE_COLOR = ['red', 'green', 'blue'];

  describe('the places of red, green and blue', () => {
    it('are found by name, in the order red, green, blue, wherever they lie in the file', () => {
      expect(colourPlacesOf(file('ndvi', 'blue', 'green', 'red'), TRUE_COLOR)).toEqual([3, 2, 1]);
    });

    it('are none where the dataset has no colour picture or the file lacks a band of it', () => {
      expect(colourPlacesOf(file('red', 'green', 'blue'), null)).toBeNull();
      expect(colourPlacesOf(file('red', 'green'), TRUE_COLOR)).toBeNull();
      expect(colourPlacesOf(file('red', 'green', 'blue'), ['red', 'green'])).toBeNull();
      expect(colourPlacesOf([], TRUE_COLOR)).toBeNull();
    });
  });

  describe('the statistics of the three bands', () => {
    const bands = ['red', 'green', 'blue'].map((name, i) => ({
      name,
      stats: resultBands({ bands: [{ name, statistics: stats(0.1 * (i + 1), 0.4 + 0.1 * (i + 1)) }] }, null)[0].stats,
    }));

    it('are one measure of all three, which is no index', () => {
      const measure = colourStats(bands, [0, 1, 2])!;
      expect(measure.bands).toHaveLength(3);
      expect(measure.expression).toBe(false);
    });

    it('leave out a band without statistics, and are none where none has any', () => {
      expect(colourStats([bands[0], { name: 'x', stats: null }, bands[2]], [0, 1, 2])!.bands).toHaveLength(2);
      expect(colourStats([{ name: 'x', stats: null }], [0])).toBeNull();
    });
  });

  describe('where the layer starts', () => {
    const bands = file('ndvi', 'red', 'green', 'blue');
    const colour = [1, 2, 3];

    it('is RGB where the preview showed RGB and the result has it', () => {
      expect(startPlaceOf(bands, order('ndvi'), RGB, colour)).toBe(RGB);
    });

    it('is the band the preview showed, a result of the order or RGB otherwise', () => {
      expect(startPlaceOf(bands, order('ndvi'), 'green', colour)).toBe(2);
      expect(startPlaceOf(bands, order('ndvi'), null, colour)).toBe(0); // the result of the step, not RGB
      expect(startPlaceOf(file('red', 'green', 'blue'), null, null, [0, 1, 2])).toBe(RGB);
      expect(startPlaceOf(file('red', 'green', 'blue'), { steps: [{ op: 'mask', params: { source: 'scl' } }] }, null, [0, 1, 2])).toBe(RGB);
    });

    it('is as before where the result has no colour picture', () => {
      expect(startPlaceOf(file('red', 'green', 'blue'), null, RGB, null)).toBe(0);
      expect(startPlaceOf(file('red', 'green', 'blue'), null, null)).toBe(0);
    });
  });

  describe('the range saved for it', () => {
    const hand = { vmin: '0', vmax: '1', colormap: '' };
    const job = { range: null, bandRanges: { [RGB]: hand, red: { vmin: '2', vmax: '3', colormap: '' } } };

    it('is the one under RGB, and no band is drawn with it', () => {
      const bands = file('red', 'green', 'blue');
      expect(ownRangeOf(job, bands, RGB)).toEqual(hand);
      expect(ownRangeOf(job, bands, 0)).toEqual({ vmin: '2', vmax: '3', colormap: '' });
      expect(ownRangeOf(job, bands, 1)).toBeNull();
    });
  });

  describe('how it is drawn', () => {
    const measure = { bands: [{ minimum: 0, maximum: 1, percentile2: 0.1, percentile98: 0.6 }, { minimum: 0, maximum: 1, percentile2: 0.05, percentile98: 0.5 }], expression: false };

    it('has one range of all bands and no colormap, where a single band has its colormap', () => {
      expect(resultRender('float32', DEFAULT_RANGE, measure, null, true)).toEqual({ rescale: '0.05,0.6' });
      expect(resultRender('float32', DEFAULT_RANGE, measure, null, false)).toEqual({ rescale: '0.05,0.6', colormapName: 'viridis' });
    });

    it('takes the range saved for it, and drops its colormap', () => {
      const own = { vmin: '0', vmax: '2', colormap: 'terrain' };
      expect(resultRender('float32', DEFAULT_RANGE, measure, own, true)).toEqual({ rescale: '0,2' });
    });

    it('has one range for whole numbers too, and nothing for a band of classes', () => {
      expect(resultRender('uint16', DEFAULT_RANGE, measure, null, true)).toEqual({ rescale: '0.05,0.6' });
      expect(resultRender('uint8', DEFAULT_RANGE, measure, null, true, null, true)).toEqual({});
    });

    it('puts no colormap in the fields of "auto"', () => {
      expect(defaultRange({ dataType: 'float32', stats: measure, band: RGB }, DEFAULT_RANGE)).toEqual({ vmin: '0.05', vmax: '0.6', colormap: '' });
      expect(defaultRange({ dataType: 'float32', stats: measure, band: 1 }, DEFAULT_RANGE)).toMatchObject({ colormap: 'viridis' });
    });
  });

  describe('the tile URL', () => {
    const template = `/results/${ID}/tiles/WebMercatorQuad/{z}/{x}/{y}?tilesize=256`;
    const params = (url: string) => new URL(url, 'http://localhost').searchParams;

    it('asks for the three bands as one bidx each, in the order red, green, blue', () => {
      const url = colourTileUrl(template, [3, 2, 1], { rescale: '0,1' });
      expect(params(url).getAll('bidx')).toEqual(['4', '3', '2']);
      expect(params(url).getAll('rescale')).toEqual(['0,1']);
      expect(url.startsWith(template)).toBe(true);
    });

    it('never asks for a colormap with three bands', () => {
      const url = colourTileUrl(template, [0, 1, 2], { rescale: '0,1', colormapName: 'viridis' });
      expect(params(url).has('colormap_name')).toBe(false);
    });

    it('keeps the three bands when the result is drawn another way, and refuses a colormap on them', () => {
      const url = colourTileUrl(template, [2, 1, 0], { rescale: '0,1' });
      const again = restyledTileUrl(url, { rescale: '0,5', colormapName: 'terrain' });
      expect(params(again).getAll('bidx')).toEqual(['3', '2', '1']);
      expect(params(again).getAll('rescale')).toEqual(['0,5']);
      expect(params(again).has('colormap_name')).toBe(false);
    });

    it('goes back to one band with its colormap', () => {
      const url = colourTileUrl(template, [2, 1, 0], { rescale: '0,1' });
      const one = bandTileUrl(url, 1, { rescale: '0,5', colormapName: 'terrain' });
      expect(params(one).getAll('bidx')).toEqual(['2']);
      expect(params(one).get('colormap_name')).toBe('terrain');
    });
  });
});

describe('the preset of an index (NM4-14b, D2)', () => {
  const presets = indexPresetsOf({ id: 'sentinel-2-c1-l2a', 'earthx:index_presets': SENTINEL_2_PRESETS } as never);
  const NDWI = { vmin: '-1', vmax: '1', colormap: 'rdbu' };
  const wide = { ...ndvi, percentile_2: -2.5, percentile_98: 3.5 };

  it('draws a band with the expression of a preset with the range and colormap of the preset, before the rule of an index', () => {
    // The values lie in −1…1: the rule of an index would say rdylgn.
    expect(resultRender('float32', DEFAULT_RANGE, stats(ndvi, true), null, false, NDWI)).toEqual({ rescale: '-1,1', colormapName: 'rdbu' });
  });

  it('draws it so whatever the values are: the index of a scene with snow beyond −1…1 keeps its range', () => {
    expect(resultRender('float32', DEFAULT_RANGE, stats(wide, true), null, false, NDWI)).toEqual({ rescale: '-1,1', colormapName: 'rdbu' });
  });

  it('lets the range of the user go first', () => {
    const own = { vmin: '0', vmax: '0.5', colormap: 'magma' };
    expect(resultRender('float32', DEFAULT_RANGE, stats(ndvi, true), own, false, NDWI)).toEqual({ rescale: '0,0.5', colormapName: 'magma' });
  });

  it('draws a band of classes as it is, a preset notwithstanding', () => {
    expect(resultRender('uint8', DEFAULT_RANGE, stats(ndvi, true), null, false, NDWI, true)).toEqual({});
  });

  it('draws any other band by the rule it had: the index rule, then the 2–98 %', () => {
    expect(resultRender('float32', DEFAULT_RANGE, stats(ndvi, true), null, false, null)).toEqual({ rescale: '-1,1', colormapName: 'rdylgn' });
    expect(resultRender('float32', DEFAULT_RANGE, stats(wide, true), null, false, null)).toEqual({ rescale: '-2.5,3.5', colormapName: 'viridis' });
  });

  it('takes the colormap away from a colour picture, whatever the preset says', () => {
    expect(resultRender('float32', DEFAULT_RANGE, stats(ndvi), null, true, NDWI)).toEqual({ rescale: '-1,1' });
  });

  it('gives "Auto" of a layer the look of the preset, and the rule when the band has none', () => {
    expect(defaultRange({ dataType: 'float32', stats: stats(wide, true), preset: NDWI }, DEFAULT_RANGE)).toEqual(NDWI);
    expect(defaultRange({ dataType: 'float32', stats: stats(wide, true), preset: null }, DEFAULT_RANGE)).toEqual({ vmin: '-2.5', vmax: '3.5', colormap: 'viridis' });
    expect(defaultRange({ dataType: 'float32', stats: stats(wide, true) }, DEFAULT_RANGE)).toEqual({ vmin: '-2.5', vmax: '3.5', colormap: 'viridis' });
  });

  describe('the expression of a band of a result', () => {
    const doc = (...names: string[]) => ({ bands: names.map((name) => ({ name, statistics: ndvi })) });
    const step = (name: string, expression: string) => ({ op: 'band_math', params: { name, expression } });

    it('is read for every band from the order of the job', () => {
      const read = resultBands(doc('NDVI', 'water', 'red'), {
        steps: [step('NDVI', '(nir-red)/(nir+red)'), step('water', '(green - nir) / (green + nir)')],
      });
      expect(read.map((b) => b.expression ?? null)).toEqual(['(nir-red)/(nir+red)', '(green - nir) / (green + nir)', null]);
      expect(read.map((b) => presetOfResultBand(b, presets))).toEqual([
        { vmin: '-1', vmax: '1', colormap: 'rdylgn' },
        NDWI,
        null,
      ]);
    });

    it('is the last step the results name, for a band when the order is not there (a result from a file or an older shelf)', () => {
      const properties = {
        ...doc('NDVI', 'red'),
        'processing:expression': { format: 'numexpr', expression: '(nir - red) / (nir + red)', name: 'NDVI' },
      };
      expect(resultBands(properties, null).map((b) => b.expression ?? null)).toEqual(['(nir - red) / (nir + red)', null]);
    });

    it('is nothing where the order has no Band math step, or the results name none', () => {
      expect(resultBands(doc('red'), { steps: [{ op: 'normalize', params: { bands: 'red' } }] })[0].expression ?? null).toBeNull();
      expect(resultBands(doc('red'), null)[0].expression ?? null).toBeNull();
    });

    it('never makes a preset of an expression of another dataset or of a typed one that differs', () => {
      const typed = resultBands(doc('X'), { steps: [step('X', '(red - nir) / (red + nir)')] })[0];
      expect(presetOfResultBand(typed, presets)).toBeNull();
      expect(presetOfResultBand(typed, [])).toBeNull();
      expect(presetOfResultBand(undefined, presets)).toBeNull();
    });
  });
});

describe('a band of classes (Otto, 11.11.2026)', () => {
  const mask = { asset: 'scl', band: 'scl', classes: [{ value: 4, label: 'VEGETATION' }], suggested: [], reference: '', note: '' };
  const collection = { id: 's2', 'earthx:mask': mask } as unknown as Collection;

  it('is the mask band of the registry, passed on as whole numbers', () => {
    expect(isClassBand({ name: 'scl', expression: null }, 'uint8', collection)).toBe(true);
    expect(isClassBand({ name: 'scl' }, 'uint16', collection)).toBe(true);
  });

  it.each([
    ['another band', { name: 'red', expression: null }, 'uint16', collection],
    ['a band of the same name made by Band math', { name: 'scl', expression: 'scl * 2' }, 'uint8', collection],
    ['the mask band in floating point (interpolated)', { name: 'scl', expression: null }, 'float32', collection],
    ['a type the tiler did not name', { name: 'scl', expression: null }, null, collection],
    ['a dataset without a mask', { name: 'scl', expression: null }, 'uint8', { id: 's2' } as unknown as Collection],
    ['a mask the registry did not write in full', { name: 'scl', expression: null }, 'uint8', { id: 's2', 'earthx:mask': { band: 'scl' } } as unknown as Collection],
    ['no dataset', { name: 'scl', expression: null }, 'uint8', undefined],
    ['no band', undefined, 'uint8', collection],
  ])('is not %s', (_, band, dataType, where) => {
    expect(isClassBand(band, dataType, where)).toBe(false);
  });
});

describe('the classes a result names (M5-62, F9)', () => {
  const STAC = [{ value: 10, name: 'tree_cover', title: 'Tree cover', color_hint: '006400' }];

  it('are read for each band from classification:classes, and a band without them has no key', () => {
    const bands = resultBands({ bands: [{ name: 'map', 'classification:classes': STAC }, { name: 'red' }, { name: 'odd', 'classification:classes': [{ value: 'x' }] }] }, null);
    expect(bands[0].classes).toEqual([{ value: 10, name: 'Tree cover', colour: '#006400' }]);
    expect(bands[1]).not.toHaveProperty('classes');
    expect(bands[2]).not.toHaveProperty('classes');
  });

  it('make a band a band of classes whatever its type, never one made by Band math', () => {
    const classes = [{ value: 10, name: 'Tree cover', colour: '#006400' }];
    expect(isClassBand({ name: 'scl', classes }, 'uint8', undefined)).toBe(true);
    // A float32 result keeps the values of its classes (plan A3); it is drawn in their colours, not stretched.
    expect(isClassBand({ name: 'scl', classes }, 'float32', undefined)).toBe(true);
    expect(isClassBand({ name: 'scl', classes }, null, undefined)).toBe(false);
    expect(isClassBand({ name: 'scl', classes, expression: 'scl * 2' }, 'uint8', undefined)).toBe(false);
    expect(isClassBand({ name: 'scl', classes: null }, 'uint8', undefined)).toBe(false);
  });

  it('are drawn in their colours, as the tiler takes them: value to RGBA', () => {
    const render = classRender([{ value: 10, name: 'Tree cover', colour: '#006400' }, { value: 95, name: 'Mangroves', colour: '#00cf75' }]);
    expect(JSON.parse(render.colormap!)).toEqual({ 10: [0, 100, 0, 255], 95: [0, 207, 117, 255] });
    expect(render).not.toHaveProperty('rescale');
    expect(render).not.toHaveProperty('colormapName');
  });

  // Otto's browser test (24.11.2026): WorldCover, "Mask by classes", Tree cover hidden. The bands the job writes
  // (`backend/tests/earthx/api/test_class_job_chain.py` compares them with the same file) give the legend without Tree cover.
  const chain = import.meta.glob('../../backend/tests/fixtures/classes/worldcover_mask_result.json', { eager: true, query: '?raw', import: 'default' }) as Record<string, string>;
  const written = Object.values(chain)[0];
  it.skipIf(written === undefined)('of the WorldCover job of the browser test are those left, without the hidden one', () => {
    const [band] = resultBands(JSON.parse(written) as Record<string, unknown>, null);
    expect(band.classes?.map((entry) => entry.name)).not.toContain('Tree cover');
    expect(band.classes).toHaveLength(10);
    expect(isClassBand(band, 'uint8', undefined)).toBe(true);
    expect(JSON.parse(classRender(band.classes!).colormap!)).not.toHaveProperty('10');
  });
});
