// The click on a WMS (A13b): the tile and the pixel it asks about, the layer that answers, and the reading of the answer. Synthetic layers only.

import { afterEach, describe, expect, it, vi } from 'vitest';

import type { MapLayer } from './layers';
import { mapImageLayer } from './mapImage';
import {
  clickTargetOf,
  fetchMapImageInfo,
  imagePlaceAt,
  INFO_MAX_FEATURES,
  infoAnswerOf,
  infoAnswerOfStatus,
  infoPlace,
  retryAfterOf,
} from './mapImageInfo';
import type { Collection } from './types';

const entry = (display: Record<string, unknown> = {}, id = 'rivers'): Collection =>
  ({
    id,
    title: 'Rivers map',
    'earthx:entry': 'listed',
    'earthx:listing': { source_url: 'https://data.example.org/rivers', publisher: 'Example Office', approved_on: '2026-11-10' },
    'earthx:display': { kind: 'map_wms', tier: 'display', info: true, legend: false, bounds: [6, 47, 15, 55], min_zoom: 4, max_zoom: 16, ...display },
  }) as Collection;
const image = (display: Record<string, unknown> = {}, id = 'rivers', aoi: GeoJSON.Geometry | null = null): MapLayer => mapImageLayer(entry(display, id), `L-${id}`, aoi)!;
const vectorLayer = (id: string): MapLayer => ({ ...image({}, id), id, derived: 'vector', mapImage: undefined });

describe('the tile and the pixel a click asks about', () => {
  it('is the tile the map draws at the zoom of its 256-px source: one level above the zoom of the map, rounded', () => {
    // The point (0°, 0°) is the top left corner of tile (2^z/2, 2^z/2); a map at zoom 4.4 asks a 256-px source for level 5.
    expect(infoPlace(0, 0, 4.4, 0, 18)).toEqual({ z: 5, x: 16, y: 16, i: 0, j: 0 });
    expect(infoPlace(0, 0, 4.6, 0, 18)).toMatchObject({ z: 6 });
  });

  it('counts the pixel from the top left of the tile, as GetFeatureInfo does', () => {
    // Half a tile east of the top left corner of tile (16, 16) at level 5, and a quarter of a tile south of it.
    const lng = (0.5 / 32) * 360;
    const lat = (Math.atan(Math.sinh(Math.PI * (1 - (2 * 16.25) / 32))) * 180) / Math.PI;
    expect(infoPlace(lng, lat, 4, 0, 18)).toEqual({ z: 5, x: 16, y: 16, i: 128, j: 64 });
  });

  it('holds the level to the last level of the source: above it the picture is stretched', () => {
    expect(infoPlace(11.3, 48.3, 20, 4, 12)).toMatchObject({ z: 12 });
  });

  it('has no place under the first level of the source, where nothing is drawn', () => {
    expect(infoPlace(11.3, 48.3, 1, 4, 12)).toBeNull();
    expect(infoPlace(11.3, 48.3, 2.4, 4, 12)).toBeNull();
    expect(infoPlace(11.3, 48.3, 2.6, 4, 12)).toMatchObject({ z: 4 });
  });

  it('keeps every number inside the tile, at the edges of the world too', () => {
    for (const [lng, lat] of [[-180, 85.06], [179.9999999, -85.06], [180, 0], [-540.5, 10], [190, 91], [0, -90]]) {
      const place = infoPlace(lng, lat, 6, 0, 24)!;
      const n = 2 ** place.z;
      expect(place.x).toBeGreaterThanOrEqual(0);
      expect(place.x).toBeLessThan(n);
      expect(place.y).toBeGreaterThanOrEqual(0);
      expect(place.y).toBeLessThan(n);
      for (const pixel of [place.i, place.j]) {
        expect(pixel).toBeGreaterThanOrEqual(0);
        expect(pixel).toBeLessThan(256);
      }
    }
  });

  it('takes a longitude past the antimeridian back into the world', () => {
    expect(infoPlace(190, 10, 5, 0, 24)).toEqual(infoPlace(-170, 10, 5, 0, 24));
  });

  it('is nothing for a number that is none', () => {
    expect(infoPlace(Number.NaN, 0, 5, 0, 24)).toBeNull();
    expect(infoPlace(0, Number.POSITIVE_INFINITY, 5, 0, 24)).toBeNull();
    expect(infoPlace(0, 0, Number.NaN, 0, 24)).toBeNull();
  });
});

describe('which layers offer the click', () => {
  it('a WMS whose block says `info`, inside its extent and its levels', () => {
    expect(imagePlaceAt(image(), 11.3, 48.3, 8)).toMatchObject({ z: 9 });
  });

  it('not one whose block says nothing, or says no', () => {
    expect(image({ info: undefined }).mapImage).not.toHaveProperty('info');
    expect(imagePlaceAt(image({ info: undefined }), 11.3, 48.3, 8)).toBeNull();
    expect(imagePlaceAt(image({ info: false }), 11.3, 48.3, 8)).toBeNull();
    expect(imagePlaceAt(image({ info: null }), 11.3, 48.3, 8)).toBeNull();
  });

  it('not a picture that is shown as the source made it (K5), whatever the block says', () => {
    expect(imagePlaceAt(image({ tier: 'display_unmodified' }), 11.3, 48.3, 8)).toBeNull();
  });

  it('not another kind of map image', () => {
    expect(imagePlaceAt(image({ kind: 'map_wmts' }), 11.3, 48.3, 8)).toBeNull();
  });

  it('not a layer that is no map image', () => {
    expect(imagePlaceAt(vectorLayer('v'), 11.3, 48.3, 8)).toBeNull();
  });

  it('not outside the extent of the picture, nor under its first level', () => {
    expect(imagePlaceAt(image(), 16, 48.3, 8)).toBeNull();
    expect(imagePlaceAt(image(), 11.3, 56, 8)).toBeNull();
    expect(imagePlaceAt(image(), 11.3, 48.3, 1)).toBeNull();
  });

  it('inside an extent across the antimeridian, which is drawn over the whole width', () => {
    expect(imagePlaceAt(image({ bounds: [170, -20, -170, 20] }), 0, 0, 8)).not.toBeNull();
  });

  it('on a layer cut to an AOI only inside it, holes taken off', () => {
    const square = [[11, 48], [12, 48], [12, 49], [11, 49], [11, 48]];
    const hole = [[11.4, 48.4], [11.6, 48.4], [11.6, 48.6], [11.4, 48.6], [11.4, 48.4]];
    const layer = image({}, 'rivers', { type: 'Polygon', coordinates: [square, hole] });
    expect(layer.restore.cropToAoi).toBe(true);
    expect(imagePlaceAt(layer, 11.2, 48.2, 8)).not.toBeNull();
    expect(imagePlaceAt(layer, 11.5, 48.5, 8)).toBeNull();
    expect(imagePlaceAt(layer, 13, 48.5, 8)).toBeNull();
  });

  it('on a layer that is not cut to its AOI (K5, or a point) the whole picture', () => {
    const area: GeoJSON.Geometry = { type: 'Polygon', coordinates: [[[11, 48], [12, 48], [12, 49], [11, 49], [11, 48]]] };
    expect(imagePlaceAt(image({ tier: 'display_unmodified', info: true }, 'k5', area), 14, 50, 8)).toBeNull();
    expect(imagePlaceAt(image({}, 'point', { type: 'Point', coordinates: [11, 48] }), 14, 50, 8)).not.toBeNull();
  });
});

describe('the layer that answers a click (F5)', () => {
  const vector = { layerId: 'v', properties: { a: '1' } };
  const at = (stack: MapLayer[], hit = vector as typeof vector | null) => clickTargetOf(stack, hit, 11.3, 48.3, 8);

  it('is the topmost layer that is shown and hits', () => {
    const top = image({}, 'top');
    const below = image({}, 'below');
    expect(at([top, below], null)).toMatchObject({ kind: 'image', entryId: 'top', place: { z: 9 } });
    expect(at([below, top], null)).toMatchObject({ entryId: 'below' });
  });

  it('is a feature of a vector layer above the picture', () => {
    expect(at([vectorLayer('v'), image()])).toEqual({ kind: 'vector', ...vector });
  });

  it('is the picture where it lies above the vector layer: the picture covers the whole of its area', () => {
    expect(at([image(), vectorLayer('v')])).toMatchObject({ kind: 'image' });
  });

  it('gives a vector layer that has no feature there, or whose feature a layer above hides, nothing', () => {
    expect(at([vectorLayer('v'), image()], null)).toMatchObject({ kind: 'image' });
    expect(at([vectorLayer('other'), image()])).toMatchObject({ kind: 'image' });
    expect(at([vectorLayer('v')], null)).toBeNull();
  });

  it('skips a layer that is hidden and one that does not hit, and asks the next one down', () => {
    const hidden = { ...image({}, 'hidden'), visible: false };
    const outside = image({ bounds: [100, 0, 110, 10] }, 'outside');
    const without = image({ info: undefined }, 'without');
    expect(at([hidden, outside, without, image({}, 'last')], null)).toMatchObject({ entryId: 'last' });
  });

  it('asks only the layer that hits: what it answers does not matter, no layer below is asked', () => {
    const target = at([image({}, 'first'), image({}, 'second')], null);
    expect(target).toMatchObject({ entryId: 'first' });
  });

  it('is nothing where no layer hits', () => {
    expect(at([], null)).toBeNull();
    expect(at([image({}, 'a', null), image({ tier: 'display_unmodified' }, 'k5')], null)).toMatchObject({ entryId: 'a' });
    expect(at([image({ tier: 'display_unmodified' }, 'k5')], null)).toBeNull();
  });
});

describe('the answer of the route', () => {
  const body = (features: unknown) => ({ features });

  it('is the features with their rows as text, in the order of the answer', () => {
    expect(infoAnswerOf(body([{ layer: 'Parcels', rows: [{ name: 'zeta', value: 'Wald' }, { name: 'alpha', value: '12' }] }]))).toEqual({
      kind: 'features',
      features: [{ layer: 'Parcels', rows: [{ name: 'zeta', value: 'Wald' }, { name: 'alpha', value: '12' }] }],
    });
  });

  it('has no name of a layer where the source gave none or an empty one', () => {
    const answer = infoAnswerOf(body([{ rows: [{ name: 'a', value: 'b' }] }, { layer: '  ', rows: [{ name: 'c', value: 'd' }] }, { layer: 7, rows: [{ name: 'e', value: 'f' }] }]));
    expect(answer.kind === 'features' && answer.features.map((f) => f.layer)).toEqual([null, null, null]);
  });

  it('shows no more than five features', () => {
    const many = Array.from({ length: 9 }, (_, n) => ({ layer: `L${n}`, rows: [{ name: 'a', value: 'b' }] }));
    const answer = infoAnswerOf(body(many));
    expect(answer.kind === 'features' && answer.features).toHaveLength(INFO_MAX_FEATURES);
    expect(answer.kind === 'features' && answer.features.at(-1)?.layer).toBe('L4');
  });

  it('shows no more than a hundred rows of a feature', () => {
    const rows = Array.from({ length: 250 }, (_, n) => ({ name: `n${n}`, value: 'v' }));
    const answer = infoAnswerOf(body([{ rows }]));
    expect(answer.kind === 'features' && answer.features[0].rows).toHaveLength(100);
  });

  it('is empty where the source found nothing, and where a feature has no row', () => {
    expect(infoAnswerOf(body([]))).toEqual({ kind: 'empty' });
    expect(infoAnswerOf(body([{ layer: 'x', rows: [] }]))).toEqual({ kind: 'empty' });
  });

  it('keeps only the rows that are text: no number, no markup object, no row without a name', () => {
    const answer = infoAnswerOf(body([{ rows: [{ name: 'a', value: 1 }, { name: 'b', value: { x: 1 } }, { name: 2, value: 'c' }, { value: 'd' }, 'e', null, { name: 'ok', value: '<b>x</b>' }] }]));
    expect(answer).toEqual({ kind: 'features', features: [{ layer: null, rows: [{ name: 'ok', value: '<b>x</b>' }] }] });
  });

  it('cannot be read where the body is not the shape of the route', () => {
    for (const bad of [null, 'text', 5, [], {}, { features: 'x' }, { features: [null] }, { features: [{ layer: 'x' }] }, { features: [{ rows: 'x' }] }]) {
      expect(infoAnswerOf(bad)).toEqual({ kind: 'unavailable' });
    }
  });

  it('reads the status: 204 is nothing there, 429 busy, 404 and 410 gone, 502 refused, every other status unavailable', async () => {
    const never = () => Promise.reject(new Error('the body of this status is not read'));
    expect(infoAnswerOfStatus(204, null, never)).toEqual({ kind: 'empty' });
    expect(infoAnswerOfStatus(429, '3', never)).toEqual({ kind: 'busy', retryAfter: 3 });
    expect(infoAnswerOfStatus(404, null, never)).toEqual({ kind: 'gone' });
    expect(infoAnswerOfStatus(410, null, never)).toEqual({ kind: 'gone' });
    expect(infoAnswerOfStatus(502, null, never)).toEqual({ kind: 'refused' });
    for (const status of [400, 401, 403, 422, 500, 503, 504, 302, 201]) expect(infoAnswerOfStatus(status, null, never)).toEqual({ kind: 'unavailable' });
    expect(await infoAnswerOfStatus(200, null, async () => body([]))).toEqual({ kind: 'empty' });
    expect(await infoAnswerOfStatus(200, null, async () => Promise.reject(new SyntaxError('not JSON')))).toEqual({ kind: 'unavailable' });
  });

  it('takes the seconds of `Retry-After` as at least one and at most a minute', () => {
    expect(retryAfterOf('2')).toBe(2);
    expect(retryAfterOf(' 2.2 ')).toBe(3);
    expect(retryAfterOf('0')).toBe(1);
    expect(retryAfterOf('-5')).toBe(1);
    expect(retryAfterOf('86400')).toBe(60);
    for (const odd of [null, undefined, '', '   ', 'soon', 'Wed, 21 Oct 2026 07:28:00 GMT', 'NaN', 'Infinity']) expect(retryAfterOf(odd)).toBe(1);
  });
});

describe('the question to the route', () => {
  afterEach(() => vi.unstubAllGlobals());
  const place = { z: 9, x: 271, y: 177, i: 12, j: 250 };

  it('asks the route of the entry with the six numbers and nothing else', async () => {
    const fetchMock = vi.fn(async (_url: string) => new Response(JSON.stringify({ features: [{ rows: [{ name: 'a', value: 'b' }] }] }), { status: 200 }));
    vi.stubGlobal('fetch', fetchMock);
    const answer = await fetchMapImageInfo('govdata-ab/c d', place);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(fetchMock.mock.calls[0]?.[0]).toBe('/listed/govdata-ab%2Fc%20d/info/9/271/177/12/250');
    expect(answer.kind).toBe('features');
  });

  it('reads `Retry-After` of a `429`', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response('', { status: 429, headers: { 'Retry-After': '4' } })));
    expect(await fetchMapImageInfo('rivers', place)).toEqual({ kind: 'busy', retryAfter: 4 });
  });

  it('is unavailable where the network failed', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => Promise.reject(new TypeError('failed to fetch'))));
    expect(await fetchMapImageInfo('rivers', place)).toEqual({ kind: 'unavailable' });
  });

  it('throws where it was aborted, for the caller to drop', async () => {
    const controller = new AbortController();
    vi.stubGlobal('fetch', vi.fn(async (_url: string, init?: RequestInit) => {
      controller.abort();
      throw init?.signal?.reason ?? new DOMException('aborted', 'AbortError');
    }));
    await expect(fetchMapImageInfo('rivers', place, controller.signal)).rejects.toBeDefined();
  });
});
