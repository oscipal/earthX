// The layers kept across a reload (M6-39, J1–J16 = 1, §9a). Synthetic layers and an in-memory storage only.

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import type { LayerOverlay, MapLayer } from './layers';
import {
  ACCOUNT_LAYERS_KEY,
  entryOf,
  flushKeptLayers,
  forgetAccountLayers,
  isKeepableUrl,
  LAYERS_KEPT_MS,
  LAYERS_KEY,
  layerOf,
  MAX_STORED_BYTES,
  NOT_KEPT_NOTICE,
  NOT_RESTORED_NOTICE,
  notKeptNotice,
  readLayers,
  startKeepingLayers,
  stopKeepingLayers,
  WRITE_GAP_MS,
  type LayerKeeperHost,
  type NotKept,
} from './layerStore';
import { clipTileUrl, parseClipUrl } from './aoiClip';
import { adoptSelectionList, resetSelections, selectionListOf } from './mosaicSelection';

const NOW = Date.parse('2026-12-23T12:00:00Z');
const SELECTION = '0123456789abcdef0123456789abcdef';
const AOI: GeoJSON.Polygon = { type: 'Polygon', coordinates: [[[8.1234567891, 47.1], [8.2, 47.1], [8.2, 47.2], [8.1234567891, 47.1]]] };

class MemoryStorage {
  values = new Map<string, string>();
  failWrites = false;
  getItem(key: string) {
    return this.values.get(key) ?? null;
  }
  setItem(key: string, value: string) {
    if (this.failWrites) throw new DOMException('full', 'QuotaExceededError');
    this.values.set(key, value);
  }
  removeItem(key: string) {
    this.values.delete(key);
  }
}

const raster = (tileUrl: string): LayerOverlay => ({ kind: 'raster', tileUrl, bounds: [8, 47, 9, 48], minZoom: 8, maxZoom: 14 });

function scenes(id: string, over: Partial<MapLayer> = {}, restore: Partial<MapLayer['restore']> = {}): MapLayer {
  return {
    id,
    name: `Layer ${id}`,
    visible: true,
    opacity: 0.8,
    overlays: [raster('/collections/s2/items/a/tiles/WebMercatorQuad/{z}/{x}/{y}?asset=visual')],
    restore: {
      focusMode: true,
      downloaded: { a: { datasetId: 's2', tileUrl: '/collections/s2/items/a/tiles/WebMercatorQuad/{z}/{x}/{y}?asset=visual', bounds: [8, 47, 9, 48], asset: 'visual', minZoom: 8, maxZoom: 14 } },
      appliedRender: { band: 'red', colormapName: 'viridis', rescale: '0,3000' },
      activeGroupIndex: 0,
      selectedIds: ['a'],
      itemIds: ['a'],
      groupItemIds: [['a']],
      aoi: AOI,
      cropToAoi: false,
      datasetId: 's2',
      ...restore,
    },
    ...over,
  };
}

const quicklook = (id: string): MapLayer =>
  scenes(id, { overlays: [{ kind: 'image', url: 'https://source.example/a/thumb.png', coords: [[8, 48], [9, 48], [9, 47], [8, 47]], nodataMax: null, clipRings: [[[1.23456, 2.34567], [3, 4], [1.23456, 2.34567]]] }] }, { focusMode: false, downloaded: {} });

const mosaic = (id: string): MapLayer => scenes(id, { overlays: [raster(`/collections/s2/mosaic/${SELECTION}/tiles/WebMercatorQuad/{z}/{x}/{y}?tilesize=512`)] }, { downloaded: {} });

const result = (id: string): MapLayer => ({
  ...scenes(id, { overlays: [raster('/processing/jobs/J/results/tiles/{z}/{x}/{y}?rescale=0,2')] }, { downloaded: {}, focusMode: false }),
  derived: 'result',
  result: {
    jobID: 'AbCdEfGhIjKlMnOpQrSt_-',
    expires: '2026-12-30T00:00:00Z',
    gsd: 10,
    resampled: false,
    expired: false,
    dataType: 'float32',
    stats: null,
    savedTileUrl: '/processing/jobs/J/results/tiles/{z}/{x}/{y}?rescale=0,1',
    savedPercent: null,
    percent: { low: '2', high: '98' },
  },
});

const listed = (id: string, derived: 'map_image' | 'vector' | 'listed_raster'): MapLayer => {
  const base = scenes(id, {}, { downloaded: {}, focusMode: false, datasetId: null, itemIds: [], selectedIds: [], groupItemIds: [] });
  if (derived === 'map_image') return { ...base, derived, overlays: [raster('/listed/e1/map/{z}/{x}/{y}')], mapImage: { entryId: 'e1', legendUrl: '/listed/e1/legend' } };
  if (derived === 'vector')
    return { ...base, derived, overlays: [{ kind: 'vector', tileUrl: '/listed/e2/tiles/{z}/{x}/{y}', bounds: [8, 47, 9, 48], minZoom: 0, maxZoom: 14, style: null }], vector: { entryId: 'e2', legend: false } };
  return { ...base, derived, overlays: [raster('/listed/e3/tiles/{z}/{x}/{y}')], listedRaster: { entryId: 'e3', mark: 'COG', legend: null } };
};

function host(initial: MapLayer[] = []) {
  let layers = [...initial];
  const listeners = new Set<() => void>();
  const notices: string[] = [];
  const marks: Record<string, NotKept>[] = [];
  const set = (next: MapLayer[]) => {
    layers = next;
    for (const l of listeners) l();
  };
  const h: LayerKeeperHost = {
    layers: () => layers,
    restore: (kept) => set([...layers, ...kept]),
    clear: () => set([]),
    subscribe: (listener) => {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
    notify: (text) => notices.push(text),
    mark: (notKept) => marks.push({ ...notKept }),
  };
  return { h, set, notices, marks, notKept: () => marks.at(-1) ?? {}, get: () => layers };
}

const stored = (storage: MemoryStorage, key = LAYERS_KEY) => JSON.parse(storage.getItem(key) ?? 'null') as { v: number; layers: { layer: MapLayer }[] } | null;
const write = (storage: MemoryStorage, layers: unknown[], key = LAYERS_KEY, saved = new Date(NOW).toISOString(), v: unknown = 1) =>
  storage.setItem(key, JSON.stringify({ v, saved, layers }));

let storage: MemoryStorage;
beforeEach(() => {
  storage = new MemoryStorage();
  resetSelections();
});
afterEach(() => {
  stopKeepingLayers();
  vi.useRealTimers();
});

describe('what is kept of a layer', () => {
  it.each([
    ['scenes', scenes('S')],
    ['a quicklook', quicklook('Q')],
    ['a mosaic', mosaic('M')],
    ['a result', result('R')],
    ['a map image', listed('I', 'map_image')],
    ['a vector entry', listed('V', 'vector')],
    ['a listed raster', listed('L', 'listed_raster')],
  ])('comes back the same for %s', (_kind, layer) => {
    const entry = entryOf(layer, '');
    expect(entry).not.toBeNull();
    const back = layerOf(JSON.parse(JSON.stringify(entry!.layer)), '');
    expect(back?.id).toBe(layer.id);
    expect(back?.name).toBe(layer.name);
    expect(back?.opacity).toBe(layer.opacity);
    expect(back?.restore.appliedRender).toEqual(layer.restore.appliedRender);
    expect(back?.derived).toBe(layer.derived);
  });

  it('never keeps a preview of the processing panel (J1)', () => {
    expect(entryOf({ ...scenes('P'), derived: 'preview' }, '')).toBeNull();
  });

  it('keeps the saved look, not one that is only applied (J3)', () => {
    const applied = scenes('A', {
      opacity: 0.3,
      overlays: [raster('/collections/s2/items/a/tiles/WebMercatorQuad/{z}/{x}/{y}?asset=nir')],
      saved: { opacity: 0.9, overlays: [raster('/collections/s2/items/a/tiles/WebMercatorQuad/{z}/{x}/{y}?asset=red')], appliedRender: { band: 'red' } },
    });
    const kept = entryOf(applied, '')!.layer;
    expect(kept.opacity).toBe(0.9);
    expect((kept.overlays[0] as { tileUrl: string }).tileUrl).toContain('asset=red');
    expect(kept.restore.appliedRender).toEqual({ band: 'red' });
    expect(kept.saved).toBeUndefined();
  });

  it('keeps the saved look of a result and drops the applied range in percentiles', () => {
    const kept = entryOf(result('R'), '')!.layer;
    expect((kept.overlays[0] as { tileUrl: string }).tileUrl).toContain('rescale=0,1');
    expect(kept.result?.savedTileUrl).toBeUndefined();
    expect(kept.result?.percent).toBeUndefined();
  });

  it('keeps the AOI only of a layer cut to it, rounded (J13)', () => {
    expect(entryOf(scenes('W'), '')!.layer.restore.aoi).toBeNull();
    const cut = entryOf(scenes('C', {}, { cropToAoi: true }), '')!.layer.restore.aoi as GeoJSON.Polygon;
    expect(cut.coordinates[0][0]).toEqual([8.123457, 47.1]);
    expect(entryOf(quicklook('Q'), '')!.layer.restore.aoi).not.toBeNull();
    expect((entryOf(quicklook('Q'), '')!.layer.overlays[0] as { clipRings: number[][][] }).clipRings[0][0]).toEqual([1.23, 2.35]);
  });

  it('keeps the list of a mosaic selection the page made', () => {
    adoptSelectionList(SELECTION, { kind: 'mosaic', datasetId: 's2', ids: ['a', 'b'], assets: ['visual'] });
    expect(entryOf(mosaic('M'), '')!.selections).toEqual([{ id: SELECTION, kind: 'mosaic', datasetId: 's2', ids: ['a', 'b'], assets: ['visual'] }]);
  });
});

describe('a layer cut to the AOI in the browser', () => {
  // Its overlays draw through `earthx-clip://` with a key that lives only in the page (Otto's Teil A, R1/R2: such layers were dropped).
  const TILE = '/collections/s2/items/a/tiles/WebMercatorQuad/{z}/{x}/{y}?asset=visual';
  const cut = () => scenes('C', { overlays: [raster(clipTileUrl(TILE, AOI))] }, { cropToAoi: true });

  it('is kept without the cut and cut again to its AOI when it comes back', () => {
    const entry = entryOf(cut(), '')!;
    expect(entry).not.toBeNull();
    expect((entry.layer.overlays[0] as { tileUrl: string }).tileUrl).toBe(TILE);
    expect(entry.clipped).toEqual([0]);
    write(storage, [entry]);
    const back = readLayers(LAYERS_KEY, NOW, storage, '').entries[0].layer;
    const url = (back.overlays[0] as { tileUrl: string }).tileUrl;
    expect(url.startsWith('earthx-clip://')).toBe(true);
    expect(parseClipUrl(url.replaceAll('{z}', '9').replaceAll('{x}', '268').replaceAll('{y}', '180'))?.inner).toContain('/collections/s2/items/a/tiles');
  });

  it('keeps its AOI even where the layer would not need it otherwise', () => {
    const layer = scenes('C', { overlays: [raster(clipTileUrl(TILE, AOI))] }, { cropToAoi: false });
    expect(entryOf(layer, '')!.layer.restore.aoi).not.toBeNull();
  });

  it('comes back whole where the kept record has no AOI', () => {
    const entry = entryOf(cut(), '')!;
    write(storage, [{ ...entry, layer: { ...entry.layer, restore: { ...entry.layer.restore, aoi: null } } }]);
    expect((readLayers(LAYERS_KEY, NOW, storage, '').entries[0].layer.overlays[0] as { tileUrl: string }).tileUrl).toBe(TILE);
  });

  it('is the same layer at "Sign in" whatever key its cut has', () => {
    write(storage, [entryOf(cut(), '')], ACCOUNT_LAYERS_KEY);
    write(storage, [entryOf(cut(), '')]);
    const page = host();
    startKeepingLayers(page.h, true, NOW, storage);
    expect(page.get()).toHaveLength(1);
  });
});

describe('addresses', () => {
  it.each([
    ['/collections/a/tiles/{z}/{x}/{y}', true],
    ['https://source.example/a.png', true],
    ['//other.example/a.png', false],
    ['http://source.example/a.png', false],
    ['javascript:alert(1)', false],
    ['data:image/png;base64,AAAA', false],
    ['blob:https://x/1', false],
    ['earthx-clip://c0/{z}/{x}/{y}//collections/a', false],
    ['https://blob.example/a.png?sv=2024&sig=abc', false],
    ['https://bucket.example/a.png?X-Amz-Signature=abc', false],
    ['/collections/a/tiles?token=abc', false],
    ['', false],
  ])('%s keepable: %s', (url, ok) => {
    expect(isKeepableUrl(url, '')).toBe(ok);
  });

  it('does not keep a layer with a signed address (§2.1)', () => {
    const signed = scenes('X', { overlays: [{ kind: 'image', url: 'https://blob.example/a.png?se=2026&sig=s3cr3t', coords: [[8, 48], [9, 48], [9, 47], [8, 47]], nodataMax: null }] });
    expect(entryOf(signed, '')).toBeNull();
  });
});

describe('reading back', () => {
  it.each([
    ['no JSON', '{oops'],
    ['null', 'null'],
    ['an array', '[]'],
    ['a version as text', JSON.stringify({ v: '1', saved: '2026-12-23T12:00:00Z', layers: [] })],
    ['an old version', JSON.stringify({ v: 0, saved: '2026-12-23T12:00:00Z', layers: [] })],
    ['layers that are no list', JSON.stringify({ v: 1, saved: '2026-12-23T12:00:00Z', layers: {} })],
  ])('brings nothing back from %s and says so', (_what, text) => {
    storage.setItem(LAYERS_KEY, text);
    const read = readLayers(LAYERS_KEY, NOW, storage, '');
    expect(read.entries).toEqual([]);
    expect(read.dropped).toBe(1);
    expect(read.foreign).toBe(false);
  });

  it('drops each malformed layer on its own and keeps the others (J11)', () => {
    const good = entryOf(scenes('G'), '')!;
    const bad = [
      { layer: { ...scenes('B1'), opacity: 2 } },
      { layer: { ...scenes('B2'), overlays: [raster('javascript:alert(1)')] } },
      { layer: { ...scenes('B3'), derived: 'something' } },
      { layer: { ...scenes('B4'), result: undefined, derived: 'result' } },
      { layer: { ...scenes('B5'), restore: null } },
      'text',
    ];
    write(storage, [good, ...bad]);
    storage.setItem(LAYERS_KEY, storage.getItem(LAYERS_KEY)!.replace('"name":"Layer B1"', '"__proto__":{"x":1},"name":"Layer B1"'));
    const read = readLayers(LAYERS_KEY, NOW, storage, '');
    expect(read.entries.map((e) => e.layer.id)).toEqual(['G']);
    expect(read.dropped).toBe(bad.length);
  });

  it('refuses numbers that are not finite and a key that reaches a prototype', () => {
    expect(layerOf({ ...scenes('N'), opacity: Number.NaN }, '')).toBeNull();
    expect(layerOf({ ...scenes('N'), overlays: [{ ...raster('/a'), bounds: [8, 47, Infinity, 48] }] }, '')).toBeNull();
    expect(layerOf(JSON.parse(`{"constructor":{},${JSON.stringify(scenes('N')).slice(1)}`), '')).toBeNull();
  });

  it('leaves a later version alone, neither read nor overwritten', () => {
    write(storage, [], LAYERS_KEY, new Date(NOW).toISOString(), 2);
    const before = storage.getItem(LAYERS_KEY);
    const page = host([scenes('A')]);
    startKeepingLayers(page.h, false, NOW, storage);
    flushKeptLayers();
    expect(storage.getItem(LAYERS_KEY)).toBe(before);
    expect(page.notices).toEqual([]);
  });

  it('drops the whole list after 30 days without a write (J13)', () => {
    write(storage, [entryOf(scenes('A'), '')], LAYERS_KEY, new Date(NOW - LAYERS_KEPT_MS - 1).toISOString());
    expect(readLayers(LAYERS_KEY, NOW, storage, '').entries).toEqual([]);
    write(storage, [entryOf(scenes('A'), '')], LAYERS_KEY, new Date(NOW - LAYERS_KEPT_MS + 60_000).toISOString());
    expect(readLayers(LAYERS_KEY, NOW, storage, '').entries).toHaveLength(1);
  });
});

describe('the page', () => {
  it('brings the layers back below those on the page, in their order, and says when some could not be', () => {
    write(storage, [entryOf(scenes('A'), ''), entryOf(result('B'), ''), { layer: 'broken' }]);
    const page = host([scenes('N')]);
    startKeepingLayers(page.h, false, NOW, storage);
    expect(page.get().map((l) => l.id)).toEqual(['N', 'A', 'B']);
    expect(page.notices).toEqual([NOT_RESTORED_NOTICE]);
  });

  it('gives a kept mosaic its list, so that a 410 renews it', () => {
    write(storage, [{ ...entryOf(mosaic('M'), ''), selections: [{ id: SELECTION, kind: 'mosaic', datasetId: 's2', ids: ['a'], assets: ['visual'] }] }]);
    startKeepingLayers(host().h, false, NOW, storage);
    expect(selectionListOf(SELECTION)).toEqual({ kind: 'mosaic', datasetId: 's2', ids: ['a'], assets: ['visual'] });
  });

  it('writes a change after the gap, not at once', () => {
    vi.useFakeTimers();
    const page = host();
    startKeepingLayers(page.h, false, NOW, storage);
    expect(storage.getItem(LAYERS_KEY)).toBeNull();
    page.set([scenes('A')]);
    page.set([scenes('A'), scenes('B')]);
    expect(storage.getItem(LAYERS_KEY)).toBeNull();
    vi.advanceTimersByTime(WRITE_GAP_MS);
    expect(stored(storage)?.layers.map((e) => e.layer.id)).toEqual(['A', 'B']);
    page.set([]);
    vi.advanceTimersByTime(WRITE_GAP_MS);
    expect(storage.getItem(LAYERS_KEY)).toBeNull();
  });

  it('says once that a full browser keeps nothing, and goes on (J10)', () => {
    storage.failWrites = true;
    const page = host([scenes('A')]);
    startKeepingLayers(page.h, false, NOW, storage);
    page.set([scenes('A'), scenes('B')]);
    flushKeptLayers();
    expect(page.notices).toEqual([NOT_KEPT_NOTICE]);
    expect(page.get()).toHaveLength(2);
  });

  it('marks the layers a full storage does not keep, and only those (Otto, 26.12.2026)', () => {
    const page = host([scenes('A')]);
    startKeepingLayers(page.h, false, NOW, storage);
    expect(page.notKept()).toEqual({});
    storage.failWrites = true;
    page.set([scenes('A'), scenes('B'), scenes('C', { name: 'renamed' })]);
    flushKeptLayers();
    expect(page.notKept()).toEqual({ B: 'full', C: 'full' });
    page.set([scenes('A', { name: 'changed' }), scenes('B'), scenes('C', { name: 'renamed' })]);
    flushKeptLayers();
    expect(page.notKept()).toEqual({ A: 'full', B: 'full', C: 'full' });
    // Room again: the next write keeps every layer, and the ⚠ goes.
    storage.failWrites = false;
    page.set([scenes('A', { name: 'changed' }), scenes('B')]);
    flushKeptLayers();
    expect(page.notKept()).toEqual({});
    expect(stored(storage)?.layers.map((e) => e.layer.id)).toEqual(['A', 'B']);
  });

  it('marks every layer where the storage keeps nothing', () => {
    const page = host([scenes('A'), scenes('B')]);
    startKeepingLayers(page.h, false, NOW, null);
    expect(page.notKept()).toEqual({ A: 'off', B: 'off' });
    const locked = new MemoryStorage();
    locked.setItem = () => {
      throw new DOMException('denied', 'SecurityError');
    };
    const other = host([scenes('C')]);
    startKeepingLayers(other.h, false, NOW, locked);
    expect(other.notKept()).toEqual({ C: 'off' });
  });

  it('tells the marks only when they change', () => {
    storage.failWrites = true;
    const page = host([scenes('A')]);
    startKeepingLayers(page.h, false, NOW, storage);
    flushKeptLayers();
    flushKeptLayers();
    expect(page.marks).toEqual([{ A: 'full' }]);
  });

  it('marks no preview: it is never kept', () => {
    storage.failWrites = true;
    const page = host([scenes('P', { derived: 'preview' })]);
    startKeepingLayers(page.h, false, NOW, storage);
    expect(page.marks).toEqual([]);
  });

  it('says once that a storage which cannot be reached keeps nothing', () => {
    const page = host([scenes('A')]);
    startKeepingLayers(page.h, false, NOW, null);
    expect(page.notices).toEqual([NOT_KEPT_NOTICE]);
  });

  it('leaves out the lowest layers past 256 KiB and keeps them on the page (J10)', () => {
    const big = (id: string) => scenes(id, { name: id.padEnd(390, '.') }, { itemIds: Array.from({ length: 300 }, (_, i) => `item-${id}-${i}-${'x'.repeat(60)}`) });
    const layers = Array.from({ length: 14 }, (_, i) => big(`L${i}`));
    const page = host(layers);
    startKeepingLayers(page.h, false, NOW, storage);
    const text = storage.getItem(LAYERS_KEY)!;
    expect(new TextEncoder().encode(text).length).toBeLessThanOrEqual(MAX_STORED_BYTES);
    const kept = stored(storage)!.layers.map((e) => e.layer.id);
    expect(kept).toEqual(layers.slice(0, kept.length).map((l) => l.id));
    expect(kept.length).toBeLessThan(layers.length);
    expect(page.notices).toEqual([notKeptNotice(layers.length - kept.length)]);
    expect(Object.keys(page.notKept())).toEqual(layers.slice(kept.length).map((l) => l.id));
    expect(new Set(Object.values(page.notKept()))).toEqual(new Set(['full']));
    expect(page.get()).toHaveLength(14);
    flushKeptLayers();
    expect(page.notices).toHaveLength(1);
  });

  it('never writes a key, a cookie or a signature', () => {
    const page = host([
      scenes('K', { overlays: [raster('/keyed/collections/cdse/items/a/tiles/WebMercatorQuad/{z}/{x}/{y}?asset=B04')] }),
      quicklook('Q'),
      scenes('X', { overlays: [{ kind: 'image', url: 'https://blob.example/a.png?sig=s3cr3t', coords: [[8, 48], [9, 48], [9, 47], [8, 47]], nodataMax: null }] }),
    ]);
    startKeepingLayers(page.h, false, NOW, storage);
    const text = storage.getItem(LAYERS_KEY)!;
    expect(text).not.toMatch(/s3cr3t|sig=|cookie|authorization|secret/iu);
    expect(stored(storage)!.layers.map((e) => e.layer.id)).toEqual(['K', 'Q']);
  });
});

describe('accounts (J5, §9a)', () => {
  it('takes the layers of the browser to the end of the account, each once, and empties the browser key', () => {
    write(storage, [entryOf(scenes('A'), ''), entryOf(result('R'), '')], ACCOUNT_LAYERS_KEY);
    write(storage, [entryOf(scenes('A2', { name: 'other name' }), ''), entryOf(listed('V', 'vector'), ''), entryOf(scenes('R', { name: 'same id' }, { itemIds: ['b'] }), '')]);
    const page = host();
    startKeepingLayers(page.h, true, NOW, storage);
    expect(page.get().map((l) => l.name)).toEqual(['Layer A', 'Layer R', 'Layer V', 'same id']);
    expect(page.get().map((l) => l.id)).toEqual(['A', 'R', 'V', 'Rr']);
    expect(storage.getItem(LAYERS_KEY)).toBeNull();
    expect(stored(storage, ACCOUNT_LAYERS_KEY)!.layers).toHaveLength(4);
  });

  it('does not take them again at a second sign-in', () => {
    write(storage, [entryOf(scenes('A'), '')]);
    startKeepingLayers(host().h, true, NOW, storage);
    stopKeepingLayers();
    const page = host();
    startKeepingLayers(page.h, true, NOW, storage);
    expect(page.get().map((l) => l.id)).toEqual(['A']);
  });

  it('keeps the 256 KiB after taking them over', () => {
    const big = (id: string) => scenes(id, {}, { itemIds: Array.from({ length: 400 }, (_, i) => `item-${id}-${i}-${'x'.repeat(80)}`) });
    write(storage, Array.from({ length: 4 }, (_, i) => entryOf(big(`A${i}`), '')), ACCOUNT_LAYERS_KEY);
    write(storage, Array.from({ length: 4 }, (_, i) => entryOf(big(`B${i}`), '')));
    const page = host();
    startKeepingLayers(page.h, true, NOW, storage);
    expect(new TextEncoder().encode(storage.getItem(ACCOUNT_LAYERS_KEY)!).length).toBeLessThanOrEqual(MAX_STORED_BYTES);
    expect(page.notices.some((n) => n.endsWith('not kept after a reload.'))).toBe(true);
  });

  it('takes nothing over from a browser key of a later version', () => {
    write(storage, [], LAYERS_KEY, new Date(NOW).toISOString(), 2);
    startKeepingLayers(host().h, true, NOW, storage);
    expect(storage.getItem(LAYERS_KEY)).not.toBeNull();
  });

  it('"Sign out" empties the account key and the page; what comes after is kept without an account', () => {
    vi.useFakeTimers();
    write(storage, [entryOf(scenes('A'), '')], ACCOUNT_LAYERS_KEY);
    const page = host();
    startKeepingLayers(page.h, true, NOW, storage);
    forgetAccountLayers(storage);
    expect(storage.getItem(ACCOUNT_LAYERS_KEY)).toBeNull();
    expect(page.get()).toEqual([]);
    page.set([scenes('B')]);
    vi.advanceTimersByTime(WRITE_GAP_MS);
    expect(storage.getItem(ACCOUNT_LAYERS_KEY)).toBeNull();
    expect(stored(storage)!.layers.map((e) => e.layer.id)).toEqual(['B']);
  });

  it('"Sign out" without the keeper running still empties the account key', () => {
    write(storage, [entryOf(scenes('A'), '')], ACCOUNT_LAYERS_KEY);
    forgetAccountLayers(storage);
    expect(storage.getItem(ACCOUNT_LAYERS_KEY)).toBeNull();
  });
});
