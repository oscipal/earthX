// M5-47, Otto 23.12.2026: after a search, a dataset read with a key that cannot read its tiles shows the outlines of the scenes its preview
// would show, the same scenes; with a key that reads, the preview, and no dataset without a key draws them.

import { afterEach, describe, expect, it } from 'vitest';

import type { DatasetOption } from './datasets';
import { rememberKeys } from './keyedAccess';
import { lockedOutlines } from './mapLayers';
import type { BrowseMode, Collection, StacItem } from './types';

const PROVIDER = { id: 'example', title: 'Example Space Agency', fields: ['access_key_id', 'secret_access_key'], create_key_url: 'https://www.example.org/keys' };
const ACCESS = { cors: null, account: 'free_account', account_provider: 'example', account_paths: ['W3'], provider: PROVIDER };

function dataset(id: string, more: Record<string, unknown>, browse: BrowseMode = 'full_resolution'): DatasetOption {
  return {
    id,
    title: id,
    viewable: true,
    groupBy: ['datetime'],
    zoom: { min: 8, max: 14 },
    browse,
    quicklookNodataMax: null,
    resultsGroupBy: ['datetime'],
    hasTimeAxis: true,
    collection: { id, 'earthx:default_render': { assets: ['vv'] }, ...more } as unknown as Collection,
  };
}

const KEYED = dataset('keyed', { 'earthx:access': ACCESS, 'earthx:georeferencing': 'gcp_tps' }, 'quicklook');
const OPEN = dataset('open', {});

function item(id: string, collection: string, geometry: GeoJSON.Polygon | null = null): StacItem {
  return { id, collection, bbox: [1, 1, 2, 2], geometry, properties: { datetime: '2024-06-01T10:00:00Z' }, assets: { vv: { href: 's3://bucket/x.tif' } } } as StacItem;
}

afterEach(() => rememberKeys({}));

describe('the outlines of scenes read with a key', () => {
  it('stand for the preview without a key that reads, one per scene, from its footprint or its bbox', () => {
    const ring: GeoJSON.Polygon = { type: 'Polygon', coordinates: [[[1, 1], [2, 1.1], [2, 2], [1, 2], [1, 1]]] };
    const drawn = lockedOutlines([item('a', 'keyed', ring), item('b', 'keyed')], { dataset: KEYED, datasets: [KEYED] });
    expect(drawn.features.map((f) => f.properties?.id)).toEqual(['a', 'b']);
    expect(drawn.features[0].geometry).toEqual(ring);
    expect(drawn.features[1].geometry.type).toBe('Polygon');
  });

  it.each(['none', 'invalid', 'expired'])('stand for a key that is %s', (status) => {
    rememberKeys({ example: { status } });
    expect(lockedOutlines([item('a', 'keyed')], { dataset: KEYED, datasets: [KEYED] }).features).toHaveLength(1);
  });

  it.each(['valid', 'unconfirmed', 'unavailable'])('give way to the preview with a key that is %s', (status) => {
    rememberKeys({ example: { status } });
    expect(lockedOutlines([item('a', 'keyed')], { dataset: KEYED, datasets: [KEYED] }).features).toEqual([]);
  });

  it('are never drawn for a dataset without a key, nor for no scene', () => {
    expect(lockedOutlines([item('a', 'open')], { dataset: OPEN, datasets: [OPEN, KEYED] }).features).toEqual([]);
    expect(lockedOutlines([], { dataset: KEYED, datasets: [KEYED] }).features).toEqual([]);
    expect(lockedOutlines([item('a', 'open'), item('b', 'keyed')], { dataset: OPEN, datasets: [OPEN, KEYED] }).features.map((f) => f.properties?.id)).toEqual(['b']);
  });
});
