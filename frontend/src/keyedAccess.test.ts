// M5-47 §3.9: datasets read with the user's own key take their routes from `/keyed/`, ask for tiles only with a key that reads, and read
// `/keys` again when a tile of `/keyed/` is refused.

import { afterEach, describe, expect, it, vi } from 'vitest';

import { useAccountStore } from './accountStore';
import { buildStatisticsUrl, buildTileTemplate, createMosaicSelection, fetchPixelOutlines, fetchSceneOrder } from './api';
import {
  filesBase,
  isKeyedResult,
  KEY_READS,
  keyedJobReason,
  keyedReadsLine,
  keyedSourcePage,
  keyJobLock,
  keyLayerNote,
  keyProviderOf,
  keyViewLock,
  rememberKeyedDatasets,
  rememberKeys,
  tilesLocked,
  watchLockedTiles,
} from './keyedAccess';
import { processBlockReason } from './processingOrder';
import type { Collection } from './types';

const PROVIDER = { id: 'example', title: 'Example Space Agency', fields: ['access_key_id', 'secret_access_key'], create_key_url: 'https://www.example.org/keys' };

function collection(id: string, access: Record<string, unknown> | null): Collection {
  return { id, title: id, extent: { spatial: { bbox: [[-180, -90, 180, 90]] }, temporal: { interval: [[null, null]] } }, ...(access ? { 'earthx:access': access } : {}) } as unknown as Collection;
}

const KEYED = collection('keyed', { account: 'free_account', account_provider: 'example', account_paths: ['W3'], provider: PROVIDER });
const OPEN = collection('open', null);
const LINKED = collection('linked', { account: 'free_account', account_provider: 'example' });

afterEach(() => {
  rememberKeyedDatasets([]);
  rememberKeys({});
  vi.unstubAllGlobals();
});

describe('which datasets are read with a key', () => {
  it('names the provider of a dataset with W3 only', () => {
    expect(keyProviderOf(KEYED)).toBe('example');
    expect(keyProviderOf(OPEN)).toBeNull();
    expect(keyProviderOf(LINKED)).toBeNull();
    expect(keyProviderOf(collection('blank', { account_paths: ['W3'], account_provider: '' }))).toBeNull();
    expect(keyProviderOf(undefined)).toBeNull();
  });

  it('puts /keyed in front of the routes of such a dataset only', () => {
    rememberKeyedDatasets([KEYED, OPEN, LINKED]);
    expect(filesBase('', 'keyed')).toBe('/keyed');
    expect(filesBase('/x', 'keyed')).toBe('/x/keyed');
    expect(filesBase('', 'open')).toBe('');
    expect(filesBase('', 'linked')).toBe('');
    expect(filesBase('', 'unknown')).toBe('');
  });

  it('forgets a dataset a new list leaves out', () => {
    rememberKeyedDatasets([KEYED]);
    rememberKeyedDatasets([OPEN]);
    expect(filesBase('', 'keyed')).toBe('');
  });
});

describe('the routes of a dataset read with a key', () => {
  it('build the tile and the statistics under /keyed and leave the others as they were', () => {
    rememberKeyedDatasets([KEYED, OPEN]);
    expect(buildTileTemplate('keyed', 'scene', 'vv')).toMatch(/^\/keyed\/collections\/keyed\/items\/scene\/tiles\/WebMercatorQuad\/\{z\}\/\{x\}\/\{y\}\?asset=vv/u);
    expect(buildStatisticsUrl('keyed', 'scene', 'vv')).toMatch(/^\/keyed\/collections\/keyed\/items\/scene\/statistics\?/u);
    expect(buildTileTemplate('open', 'scene', 'b1')).toMatch(/^\/collections\/open\/items\/scene\/tiles\//u);
  });

  it('send the selection of a mosaic, the order of a pass and the outline of a pixel to /keyed, and keep /keyed in what comes back', async () => {
    rememberKeyedDatasets([KEYED]);
    const fetchStub = vi.fn(async (url: string) => {
      if (url.endsWith('/mosaic')) return new Response(JSON.stringify({ id: 'm1', tiles: '/collections/keyed/mosaic/m1/tiles/{z}/{x}/{y}', tilejson: '/collections/keyed/mosaic/m1/tilejson.json' }));
      if (url.endsWith('/scene-order')) return new Response(JSON.stringify({ items: ['a'] }));
      return new Response(JSON.stringify({ outlines: [null] }));
    });
    vi.stubGlobal('fetch', fetchStub);
    const selection = await createMosaicSelection('keyed', ['a'], ['vv']);
    expect(selection.tiles).toBe('/keyed/collections/keyed/mosaic/m1/tiles/{z}/{x}/{y}');
    expect(selection.tilejson).toBe('/keyed/collections/keyed/mosaic/m1/tilejson.json');
    await fetchSceneOrder('keyed', ['a'], 'vv').catch(() => undefined);
    await fetchPixelOutlines('keyed', { type: 'Point', coordinates: [0, 0] }, [['a']], ['vv']).catch(() => undefined);
    expect(fetchStub.mock.calls.map(([url]) => url)).toEqual([
      '/keyed/collections/keyed/mosaic',
      '/keyed/collections/keyed/scene-order',
      '/keyed/collections/keyed/pixel',
    ]);
  });
});

describe('tiles only with a key that reads', () => {
  it.each(KEY_READS.map((status) => [status]))('asks for tiles with a key that is %s', (status) => {
    rememberKeys({ example: { status } });
    expect(tilesLocked(KEYED)).toBe(false);
  });

  it.each([['none'], ['invalid'], ['expired'], ['unchecked']])('asks for none with a key that is %s', (status) => {
    rememberKeys({ example: { status } });
    expect(tilesLocked(KEYED)).toBe(true);
  });

  it('asks for none without a key or with a key of another provider, and always for an open dataset', () => {
    expect(tilesLocked(KEYED)).toBe(true);
    rememberKeys({ other: { status: 'valid' } });
    expect(tilesLocked(KEYED)).toBe(true);
    expect(tilesLocked(OPEN)).toBe(false);
  });

  it('follows the statuses the account keeps from GET /keys', () => {
    useAccountStore.setState({ keys: { example: { provider: 'example', title: 'Example Space Agency', status: 'unconfirmed', expires_on: null, rejected: false } } });
    expect(tilesLocked(KEYED)).toBe(false);
    useAccountStore.setState({ keys: {} });
    expect(tilesLocked(KEYED)).toBe(true);
  });

  it('closes again when the account signs out', () => {
    rememberKeys({ example: { status: 'valid' } });
    rememberKeys({});
    expect(tilesLocked(KEYED)).toBe(true);
  });
});

describe('a job on data read with a key wants a confirmed key (M5-48 J3 = 1)', () => {
  const provider = { id: 'example', title: 'Example Space Agency' };

  it('says why it is locked for each status of the key', () => {
    expect(keyJobLock(provider, { status: 'valid' })).toBeNull();
    expect(keyJobLock(provider, { status: 'unconfirmed' })).toBe('Key stored, not confirmed yet');
    expect(keyJobLock(provider, { status: 'unavailable' })).toBe("Example Space Agency doesn't accept this key right now");
    for (const status of ['none', 'expired', 'unchecked', 'rejected', 'anything']) {
      expect(keyJobLock(provider, { status })).toBe('Needs a key from Example Space Agency');
    }
    expect(keyJobLock(provider, undefined)).toBe('Needs a key from Example Space Agency');
    expect(keyJobLock(null, undefined)).toBeNull();
  });

  it('locks "Process" by the statuses GET /keys gave last, and nothing for other data', () => {
    expect(processBlockReason({ viewable: true, collection: KEYED }, 1)).toBe('Needs a key from Example Space Agency');
    rememberKeys({ example: { status: 'unconfirmed' } });
    expect(keyedJobReason(KEYED)).toBe('Key stored, not confirmed yet');
    rememberKeys({ example: { status: 'valid' } });
    const processing = { ...KEYED, 'earthx:license_flags': { tier: 'processing' } } as Collection;
    expect(processBlockReason({ viewable: true, collection: processing }, 1)).toBeNull();
    expect(processBlockReason({ viewable: true, collection: processing }, 0)).toBe('Select a scene first.');
    rememberKeys({});
    expect(keyedJobReason(KEYED)).toBe('Needs a key from Example Space Agency');
    expect(keyedJobReason(OPEN)).toBeNull();
    expect(keyedJobReason(LINKED)).toBeNull();
  });

  it('says what a job reads with the key under its estimate', () => {
    expect(keyedReadsLine(KEYED, 3_200_000_000)).toBe('Reads about 3.2 GB at Example Space Agency with your key');
    expect(keyedReadsLine(OPEN, 3_200_000_000)).toBeNull();
  });
});

describe('the whole scenes and the results of data read with a key', () => {
  const withPage = () => collection('keyed', { account_paths: ['W3'], account_provider: 'example', provider: PROVIDER }) as Collection & Record<string, unknown>;

  it('links the page "Source" of the entry, https only', () => {
    const good = { ...withPage(), 'earthx:source': { page_url: 'https://www.example.org/browse' } } as unknown as Collection;
    expect(keyedSourcePage(good)).toBe('https://www.example.org/browse');
    for (const page of ['http://www.example.org/browse', 'javascript:alert(1)', '', null, 7]) {
      expect(keyedSourcePage({ ...withPage(), 'earthx:source': { page_url: page } } as unknown as Collection)).toBeNull();
    }
    expect(keyedSourcePage(KEYED)).toBeNull();
    expect(keyedSourcePage({ ...OPEN, 'earthx:source': { page_url: 'https://www.example.org/browse' } } as unknown as Collection)).toBeNull();
  });

  it('knows a result read with a key by the path of its tiles', () => {
    expect(isKeyedResult('/keyed/results/AAAAAAAAAAAAAAAAAAAAAA/WebMercatorQuad/tilejson.json')).toBe(true);
    expect(isKeyedResult('/results/AAAAAAAAAAAAAAAAAAAAAA/WebMercatorQuad/tilejson.json')).toBe(false);
    expect(isKeyedResult(null)).toBe(false);
    expect(isKeyedResult(undefined)).toBe(false);
  });
});

describe('a tile of /keyed/ refused with 403', () => {
  type Listener = (event: { error?: { status?: number; url?: string } }) => void;
  const fakeMap = () => {
    const listeners: Listener[] = [];
    return { on: (_: 'error', listener: Listener) => listeners.push(listener), fire: (event: Parameters<Listener>[0]) => listeners.forEach((l) => l(event)) };
  };

  it('reads /keys once more, at most once in the gap', () => {
    const map = fakeMap();
    const refresh = vi.fn();
    let clock = 0;
    watchLockedTiles(map, refresh, 10_000, () => clock);
    map.fire({ error: { status: 403, url: '/keyed/collections/keyed/items/a/tiles/WebMercatorQuad/1/0/0' } });
    map.fire({ error: { status: 403, url: '/keyed/collections/keyed/items/a/tiles/WebMercatorQuad/1/1/0' } });
    expect(refresh).toHaveBeenCalledTimes(1);
    clock = 10_000;
    map.fire({ error: { status: 403, url: '/keyed/collections/keyed/items/a/tiles/WebMercatorQuad/1/1/1' } });
    expect(refresh).toHaveBeenCalledTimes(2);
  });

  it('leaves every other failure alone', () => {
    const map = fakeMap();
    const refresh = vi.fn();
    watchLockedTiles(map, refresh);
    map.fire({ error: { status: 403, url: '/collections/open/items/a/tiles/WebMercatorQuad/1/0/0' } });
    map.fire({ error: { status: 502, url: '/keyed/collections/keyed/items/a/tiles/WebMercatorQuad/1/0/0' } });
    map.fire({ error: { status: 503, url: '/keyed/collections/keyed/items/a/tiles/WebMercatorQuad/1/0/0' } });
    map.fire({});
    expect(refresh).not.toHaveBeenCalled();
  });
});

// Otto, 23.12.2026: "View whole scene" and "Crop to AOI", and the warning in the row of a layer.
describe('what a key opens and what a layer says of it', () => {
  const PROVIDER = { id: 'example', title: 'Example' };
  const key = (status: string, more: Record<string, unknown> = {}) => ({ status, rejected: false, expires_on: null, ...more });

  it('opens the view with a valid key or one not confirmed yet', () => {
    expect(keyViewLock(null, undefined)).toBeNull();
    expect(keyViewLock(PROVIDER, key('valid'))).toBeNull();
    expect(keyViewLock(PROVIDER, key('unconfirmed'))).toBeNull();
    expect(keyViewLock(PROVIDER, undefined)).toBe('Needs a key from Example');
    expect(keyViewLock(PROVIDER, key('invalid'))).toBe('Needs a key from Example');
    expect(keyViewLock(PROVIDER, key('unavailable'))).toBe("Example doesn't accept this key right now");
  });

  it('warns only where the key cannot show the layer, and not before the statuses are known', () => {
    expect(keyLayerNote(PROVIDER, undefined, false)).toBeNull();
    expect(keyLayerNote(null, undefined, true)).toBeNull();
    expect(keyLayerNote(PROVIDER, key('valid'), true)).toBeNull();
    expect(keyLayerNote(PROVIDER, key('unconfirmed'), true)).toBeNull();
    expect(keyLayerNote(PROVIDER, key('unavailable'), true)).toBe('Key for Example not accepted – update it in the Data catalogue');
    expect(keyLayerNote(PROVIDER, key('none', { rejected: true }), true)).toBe('Key for Example not accepted – update it in the Data catalogue');
    expect(keyLayerNote(PROVIDER, key('expired'), true)).toBe('Key for Example expired – update it in the Data catalogue');
    expect(keyLayerNote(PROVIDER, key('none', { rejected: true, expires_on: '2026-01-31' }), true, '2026-12-23')).toBe('Key for Example expired – update it in the Data catalogue');
    expect(keyLayerNote(PROVIDER, undefined, true)).toBe('No key for Example – add one in the Data catalogue');
  });
});
