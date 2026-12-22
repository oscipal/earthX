// The vector layer of a listed entry (A4): which entries have one, the layer it makes, the style it reads and the legend. Synthetic collections only.

import { describe, expect, it, vi } from 'vitest';

import { layerBox } from './layerExtent';
import { layerLegend } from './mapLegend';
import type { Collection } from './types';
import { fetchVectorStyle, styleOfLayer, VECTOR_MARK, vectorLayer, vectorOf, vectorStyleUrl, vectorTileUrl, withVectorStyle } from './vector';
import { parseVectorStyle } from './vectorStyle';
import { isDrawnAt, zoomReasonOf } from './zoomHint';

const listed = (extra: Partial<Collection> = {}): Collection =>
  ({
    id: 'govdata-ab/c d',
    title: 'Land use',
    'earthx:entry': 'listed',
    'earthx:listing': { source_url: 'https://data.example.org/land', publisher: 'Example Office', approved_on: '2026-11-10' },
    'earthx:display': { kind: 'vector', tier: 'display', attribution: 'Example Survey', legend: true, bounds: [6, 47, 15, 55], min_zoom: 4, max_zoom: 14 },
    ...extra,
  }) as Collection;

const CLASSES = { version: 1, layer: 'data', geometry: 'polygon', colour: 5, classes: { column: 'art', values: [{ value: 'Wald', colour: 5 }, { value: 'Wiese', colour: 6 }] } };
const PLAIN = { version: 1, layer: 'data', geometry: 'line', colour: 2, classes: null };

describe('which entries have a vector layer', () => {
  it('a listed entry with a block of kind vector', () => {
    expect(vectorOf(listed())?.kind).toBe('vector');
  });

  it('not a full entry, not a map image or raster block, not an entry without a block', () => {
    expect(vectorOf(listed({ 'earthx:entry': 'full' }))).toBeNull();
    expect(vectorOf(listed({ 'earthx:display': { kind: 'map_wms' } }))).toBeNull();
    expect(vectorOf(listed({ 'earthx:display': { kind: 'raster' } }))).toBeNull();
    expect(vectorOf(listed({ 'earthx:display': null }))).toBeNull();
    expect(vectorOf(listed({ 'earthx:display': undefined }))).toBeNull();
  });
});

describe('the layer of vector tiles', () => {
  it('draws the tiles of the route of `api`, never an address of the source, and has no style yet', () => {
    expect(vectorTileUrl('govdata-ab/c d')).toBe('/listed/govdata-ab%2Fc%20d/vector/{z}/{x}/{y}.mvt');
    expect(vectorStyleUrl('govdata-ab/c d')).toBe('/listed/govdata-ab%2Fc%20d/style');
    const layer = vectorLayer(listed(), 'M10')!;
    expect(layer).toMatchObject({ id: 'M10', name: 'Land use', visible: true, opacity: 1, derived: 'vector', vector: { entryId: 'govdata-ab/c d', legend: true } });
    expect(layer.overlays).toEqual([
      { kind: 'vector', tileUrl: '/listed/govdata-ab%2Fc%20d/vector/{z}/{x}/{y}.mvt', bounds: [6, 47, 15, 55], minZoom: 4, maxZoom: 14, attribution: 'Example Survey', style: null },
    ]);
    expect(layer.restore.itemIds).toEqual([]);
    expect(layer.restore.datasetId).toBeNull();
    expect(styleOfLayer(layer)).toBeNull();
  });

  it('takes the world where the extent is missing or broken, and the whole width across the antimeridian', () => {
    const world = vectorLayer(listed({ 'earthx:display': { kind: 'vector', bounds: [1, 2, 3] } }), 'M1')!.overlays[0];
    expect(world).toMatchObject({ bounds: [-180, -85.051129, 180, 85.051129], minZoom: 0, maxZoom: 14 });
    const across = vectorLayer(listed({ 'earthx:display': { kind: 'vector', bounds: [170, -20, -170, -10] } }), 'M2')!.overlays[0];
    expect(across).toMatchObject({ bounds: [-180, -20, 180, -10] });
  });

  it('keeps zoom levels in order and in range', () => {
    expect(vectorLayer(listed({ 'earthx:display': { kind: 'vector', min_zoom: 12, max_zoom: 3 } }), 'M3')!.overlays[0]).toMatchObject({ minZoom: 12, maxZoom: 12 });
    expect(vectorLayer(listed({ 'earthx:display': { kind: 'vector', min_zoom: -1, max_zoom: 99 } }), 'M4')!.overlays[0]).toMatchObject({ minZoom: 0, maxZoom: 14 });
  });

  it('takes the statement of the licence for the attribution where the block has none, as the map image does', () => {
    const flags = { attribution_unmodified: '© Example Office {year}' } as Collection['earthx:license_flags'];
    const layer = vectorLayer(listed({ 'earthx:display': { kind: 'vector' }, 'earthx:license_flags': flags }), 'M5')!;
    expect(layer.overlays[0]).toMatchObject({ attribution: `© Example Office ${new Date().getUTCFullYear()}` });
    expect(vectorLayer(listed({ 'earthx:display': { kind: 'vector' } }), 'M6')!.overlays[0]).toMatchObject({ attribution: 'Example Office' });
  });

  it('is none without a vector block', () => {
    expect(vectorLayer(listed({ 'earthx:display': { kind: 'map_wms' } }), 'M7')).toBeNull();
  });

  it('gets its style as a new overlay and keeps the rest of the layer', () => {
    const layer = { ...vectorLayer(listed(), 'M8')!, name: 'Renamed', opacity: 0.4 };
    const style = parseVectorStyle(CLASSES)!;
    const styled = withVectorStyle(layer, style);
    expect(styleOfLayer(styled)).toEqual(style);
    expect(styled).toMatchObject({ name: 'Renamed', opacity: 0.4 });
    expect(styled.overlays[0]).not.toBe(layer.overlays[0]);
    expect(styleOfLayer(layer)).toBeNull();
  });
});

describe('reading the style', () => {
  const answer = (body: unknown, status = 200) => vi.fn(async () => new Response(typeof body === 'string' ? body : JSON.stringify(body), { status })) as unknown as typeof fetch;

  it('asks the route of `api` once and returns the style', async () => {
    const fetcher = answer(CLASSES);
    expect((await fetchVectorStyle('govdata-ab/c d', fetcher))?.classes?.column).toBe('art');
    expect(fetcher).toHaveBeenCalledTimes(1);
    expect(fetcher).toHaveBeenCalledWith('/listed/govdata-ab%2Fc%20d/style');
  });

  it('is none for an answer that is an error, is no JSON or is no style, and for a request that fails', async () => {
    expect(await fetchVectorStyle('x', answer({ detail: 'gone' }, 404))).toBeNull();
    expect(await fetchVectorStyle('x', answer('<html>', 200))).toBeNull();
    expect(await fetchVectorStyle('x', answer({ version: 1, layer: 'data' }))).toBeNull();
    expect(await fetchVectorStyle('x', vi.fn(async () => Promise.reject(new TypeError('offline'))) as unknown as typeof fetch)).toBeNull();
  });
});

describe('the legend', () => {
  const styled = (document: unknown, over: Partial<Collection> = {}) => withVectorStyle(vectorLayer(listed(over), 'M9')!, parseVectorStyle(document)!);

  it('is a row per class with the value as written, in the colours of the style', () => {
    expect(layerLegend(styled(CLASSES), [])).toEqual({
      id: 'M9',
      title: 'Land use',
      content: { kind: 'vector', geometry: 'polygon', rows: [{ label: 'Wald', colour: 5 }, { label: 'Wiese', colour: 6 }] },
    });
  });

  it('is one row of the layer colour with the name of the layer where the style has no classes', () => {
    expect(layerLegend(styled(PLAIN), [])?.content).toEqual({ kind: 'vector', geometry: 'line', rows: [{ label: 'Land use', colour: 2 }] });
  });

  it('of a block of more than twelve types ends with one row for the types that share a colour (A24b F16)', () => {
    const values = Array.from({ length: 11 }, (_, n) => ({ value: `Type ${n}`, colour: n }));
    const block = { version: 1, layer: 'data', geometry: 'mixed', colour: 0, classes: { column: 'earthx_type', values, other: { colour: 11, count: 3 } } };
    const content = layerLegend(styled(block), [])?.content;
    expect(content).toMatchObject({ kind: 'vector', geometry: 'mixed' });
    const rows = content?.kind === 'vector' ? content.rows : [];
    expect(rows).toHaveLength(12);
    expect(rows.at(-1)).toEqual({ label: 'Other types (3)', colour: 11 });
  });

  it('is none before the style has come, and where the block asks for none', () => {
    expect(layerLegend(vectorLayer(listed(), 'M9')!, [])).toBeNull();
    expect(layerLegend(styled(CLASSES, { 'earthx:display': { kind: 'vector', legend: false } }), [])).toBeNull();
  });

  it('names the mark of the layer in English', () => {
    expect(VECTOR_MARK).toBe('Vector');
  });
});

describe('where the layer is', () => {
  it('has the extent of the block for "Zoom to layer", also before the style has come', () => {
    expect(layerBox(vectorLayer(listed(), 'M1')!)).toEqual([6, 47, 15, 55]);
  });

  it('is drawn from half a level under the first zoom level, and its row says from which zoom when it is not', () => {
    const [overlay] = vectorLayer(listed(), 'M1')!.overlays;
    expect([3, 3.4, 3.5, 4, 10].map((zoom) => isDrawnAt(overlay, zoom))).toEqual([false, false, true, true, true]);
    expect(zoomReasonOf([overlay], 2)).toBe('Nothing shown at this zoom: this layer is drawn from zoom 4.');
    expect(zoomReasonOf([overlay], 6)).toBeNull();
  });
});
