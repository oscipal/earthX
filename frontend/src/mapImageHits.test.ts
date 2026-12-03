// The rows of "Map images" (A12b): what an entry shows, the extent outlined on the map, and the pages of the list. Synthetic entries only.

import { describe, expect, it } from 'vitest';

import { listedMap, listedWithoutPeriod } from './fixtures/mapImageCollections';
import {
  COUNTED_UP_TO,
  hitOf,
  hitsOf,
  mapImagesCountText,
  NO_PERIOD_TIP,
  ORDER_HEAD,
  outlineOf,
  outlinesOf,
  pageOfHits,
} from './mapImageHits';
import type { Collection } from './types';

describe('the row of an entry', () => {
  it('has the title, the publisher, the time extent and the tier', () => {
    expect(hitOf(listedMap('a'))).toMatchObject({
      id: 'a',
      title: 'Map a',
      publisher: 'Example Office',
      period: '2019-01-01 – 2023-12-31',
      tier: 'display',
      bounds: [10, 50, 11, 51],
    });
  });

  it('has no time extent where the entry has none, and keeps the entry', () => {
    expect(hitOf(listedWithoutPeriod('b'))?.period).toBe('');
    expect(NO_PERIOD_TIP).toBe('No time extent: shown for any period');
  });

  it('writes an open end as "today", as the catalogue does', () => {
    const open = listedMap('c', { extent: { temporal: { interval: [['2020-05-01T00:00:00Z', null]] } } } as Partial<Collection>);
    expect(hitOf(open)?.period).toBe('2020-05-01 – today');
  });

  it('takes the identifier for a title that is missing and an empty publisher for none', () => {
    const bare = listedMap('d', { title: '  ', 'earthx:listing': null });
    expect(hitOf(bare)).toMatchObject({ title: 'd', publisher: '' });
  });

  it('has no extent where the block names none or a broken one', () => {
    expect(hitOf(listedMap('e', { 'earthx:display': { kind: 'map_wmts' } }))?.bounds).toBeNull();
    expect(hitOf(listedMap('f', { 'earthx:display': { kind: 'map_wmts', bounds: [1, 2, 3] } }))?.bounds).toBeNull();
    expect(hitOf(listedMap('g', { 'earthx:display': { kind: 'map_wmts', bounds: [1, 2, 3, Number.NaN] } }))?.bounds).toBeNull();
  });

  // A12e (E4, E5): whether the block has a legend, and the link to the source (`https` only).
  it('knows whether the block has a legend and where the source is', () => {
    expect(hitOf(listedMap('n'))).toMatchObject({ legend: false, source: 'https://data.example.org/maps' });
    expect(hitOf(listedMap('o', { 'earthx:display': { kind: 'map_wms', legend: true } }))?.legend).toBe(true);
    expect(hitOf(listedMap('p', { 'earthx:display': { kind: 'map_wms' } }))?.legend).toBe(false);
    expect(hitOf(listedMap('q', { 'earthx:listing': { publisher: 'Example Office' } }))?.source).toBeNull();
    expect(hitOf(listedMap('r', { 'earthx:listing': { source_url: 'http://data.example.org/maps' } }))?.source).toBeNull();
  });

  it('is made of an entry with a map image only', () => {
    expect(hitOf(listedMap('h', { 'earthx:display': { kind: 'vector' } }))).toBeNull();
    expect(hitOf(listedMap('i', { 'earthx:display': null }))).toBeNull();
    expect(hitOf(listedMap('j', { 'earthx:entry': 'full' }))).toBeNull();
    expect(hitsOf([listedMap('k'), listedMap('l', { 'earthx:display': { kind: 'raster' } }), listedMap('m')]).map((h) => h.id)).toEqual(['k', 'm']);
  });
});

describe('the outline of a row', () => {
  it('is the extent as a ring', () => {
    expect(outlineOf([10, 50, 11, 51])).toEqual({
      type: 'Polygon',
      coordinates: [[[10, 50], [11, 50], [11, 51], [10, 51], [10, 50]]],
    });
  });

  it('is cut at the antimeridian where the extent crosses it, so that it does not wrap the world', () => {
    const geometry = outlineOf([170, -20, -170, -10]) as GeoJSON.MultiPolygon;
    expect(geometry.type).toBe('MultiPolygon');
    expect(geometry.coordinates.map((poly) => poly[0].map(([x]) => x))).toEqual([
      [170, 180, 180, 170, 170],
      [-180, -170, -170, -180, -180],
    ]);
  });

  it('is drawn for the chosen rows with an extent, and for no other', () => {
    const hits = hitsOf([listedMap('a'), listedMap('b'), listedMap('c', { 'earthx:display': { kind: 'map_wms' } })]);
    expect(outlinesOf(hits, ['a', 'c', 'zzz']).features.map((f) => f.properties?.id)).toEqual(['a']);
    expect(outlinesOf(hits, []).features).toEqual([]);
  });
});

describe('the pages of the list', () => {
  const hits = hitsOf(Array.from({ length: 25 }, (_, i) => listedMap(`e${i}`)));

  it('cuts the loaded hits into pages of the size the room holds', () => {
    const view = pageOfHits(hits, 1, 10, false, null);
    expect(view).toMatchObject({ page: 1, pages: 3, needsMore: false });
    expect(view.rows.map((h) => h.id)).toEqual(Array.from({ length: 10 }, (_, i) => `e${10 + i}`));
    expect(pageOfHits(hits, 2, 10, false, null).rows).toHaveLength(5);
  });

  it('holds a page that lies past the end on the last, and one before the start on the first', () => {
    expect(pageOfHits(hits, 9, 10, false, null).page).toBe(2);
    expect(pageOfHits(hits, -3, 10, false, null).page).toBe(0);
  });

  it('keeps at least one row to a page, and one page for no hits', () => {
    expect(pageOfHits(hits, 0, 0, false, null).rows).toHaveLength(1);
    expect(pageOfHits([], 0, 10, false, 0)).toMatchObject({ page: 0, pages: 1, rows: [] });
  });

  it('counts the pages of the total where the API counts, and asks for more where a page lies past what is loaded', () => {
    const view = pageOfHits(hits, 3, 10, true, 80);
    expect(view).toMatchObject({ pages: 8, page: 3, rows: [], needsMore: true });
    expect(pageOfHits(hits, 1, 10, true, 80).needsMore).toBe(false);
  });

  it('adds one page for the next batch where the total is not known', () => {
    expect(pageOfHits(hits, 0, 10, true, null).pages).toBe(4);
    expect(pageOfHits(hits, 0, 10, false, null).pages).toBe(3);
  });

  it('has the pages of the hits there are where nothing more is to come, whatever the count said', () => {
    expect(pageOfHits(hits, 0, 10, false, 500).pages).toBe(3);
  });

  it('asks for more while the last page loaded is not full and the source has more', () => {
    expect(pageOfHits(hits, 2, 10, true, null).needsMore).toBe(true);
    expect(pageOfHits(hits, 2, 10, false, null).needsMore).toBe(false);
  });
});

describe('the count and the head', () => {
  const format = (n: number) => String(n);

  it('is exact where the API counts, "10000+" above that, else the hits loaded', () => {
    expect(mapImagesCountText({ hits: hitsOf([listedMap('a')]), matched: 7, next: null }, format)).toBe('7');
    expect(mapImagesCountText({ hits: hitsOf([listedMap('a')]), matched: null, next: 't' }, format)).toBe(`${COUNTED_UP_TO}+`);
    expect(mapImagesCountText({ hits: hitsOf([listedMap('a')]), matched: null, next: null }, format)).toBe('1');
  });

  it('names the order in the head', () => {
    expect(ORDER_HEAD).toEqual({ fit: 'WMS by fit', title: 'WMS by title' });
  });
});
