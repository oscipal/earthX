// @vitest-environment jsdom
//
// M5-48 J3 = 1, J8: the ⇩ of a layer of data read with the user's own key. Its crop is an export job, which wants a key the provider
// confirmed; its whole scenes are at the provider, behind the link "Source" of the entry. Synthetic entries only.

import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { useAccountStore } from '../accountStore';
import { datasetsFrom } from '../datasets';
import type { MapLayer } from '../layers';
import { useAppStore } from '../store';
import type { Collection, DownloadedInfo } from '../types';
import LayerManager from './LayerManager';
import { tipOf } from '../fixtures/tips';

declare global {
  // eslint-disable-next-line no-var
  var IS_REACT_ACT_ENVIRONMENT: boolean;
}

const PAGE = 'https://www.example.org/browse';
const PROVIDER = { id: 'example', title: 'Example Space Agency', fields: ['access_key_id', 'secret_access_key'], create_key_url: 'https://www.example.org/keys' };
const AOI: GeoJSON.Polygon = { type: 'Polygon', coordinates: [[[10.1, 50.1], [10.2, 50.1], [10.2, 50.2], [10.1, 50.2], [10.1, 50.1]]] };
const collection = (page: string | null) =>
  ({
    id: 'keyed',
    title: 'Keyed scenes',
    'earthx:format': 'cog',
    'earthx:license_flags': { tier: 'processing' },
    'earthx:viewer': { group_by: ['datetime'], min_zoom: 8, max_zoom: 14, browse: 'quicklook', quicklook_nodata_max: null, results_group_by: ['datetime'], overview: 'own' as const, overview_resampling: null, overview_substitute: null },
    'earthx:default_render': { title: 'VV', assets: ['vv'], rescale: [[0, 1]], colormap_name: null, expression: null, resampling: 'nearest' },
    'earthx:source': { asset_hosts: ['data.example.org'], page_url: page },
    'earthx:access': { account: 'free_account', account_provider: 'example', account_paths: ['W3'], provider: PROVIDER },
  }) as unknown as Collection;
const info: DownloadedInfo = { datasetId: 'keyed', tileUrl: '/keyed/t/S1/{z}/{x}/{y}', bounds: [10, 50, 11, 51], asset: 'vv', minZoom: 8, maxZoom: 14 };
const key = (status: string) => ({ provider: 'example', title: 'Example Space Agency', status, expires_on: null, rejected: false });

const layer = (cropToAoi: boolean): MapLayer => ({
  id: 'L1',
  name: 'Keyed scenes · day',
  visible: true,
  opacity: 1,
  overlays: [{ kind: 'raster', tileUrl: info.tileUrl, bounds: info.bounds, minZoom: 8, maxZoom: 14 }],
  restore: {
    focusMode: true,
    downloaded: { S1: info },
    appliedRender: { rescale: '0,1' },
    activeGroupIndex: 0,
    selectedIds: ['S1'],
    itemIds: ['S1'],
    groupItemIds: [['S1']],
    aoi: cropToAoi ? AOI : null,
    cropToAoi,
    datasetId: 'keyed',
  },
});

let container: HTMLDivElement;
let root: Root;

beforeEach(() => {
  globalThis.IS_REACT_ACT_ENVIRONMENT = true;
  vi.stubGlobal('fetch', vi.fn(async () => new Response('{}', { status: 404 })));
  container = document.createElement('div');
  document.body.append(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
  vi.unstubAllGlobals();
  useAccountStore.setState({ keys: {} });
  useAppStore.setState({ layers: [] });
});

function show(cropToAoi: boolean, page: string | null = PAGE): HTMLElement {
  act(() => {
    useAppStore.setState({ datasets: datasetsFrom([collection(page)]), layers: [layer(cropToAoi)], dock: 'layers' });
    root.render(<LayerManager />);
  });
  return container.querySelector<HTMLElement>('.layer-row [data-col="download"]')!;
}

describe('the ⇩ of a layer of data read with a key', () => {
  it.each([
    [undefined, 'Needs a key from Example Space Agency'],
    [key('unconfirmed'), 'Key stored, not confirmed yet'],
    [key('unavailable'), "Example Space Agency doesn't accept this key right now"],
    [key('expired'), 'Needs a key from Example Space Agency'],
  ])('locks the crop with the key %o, the reason in the tooltip', (stored, reason) => {
    useAccountStore.setState({ keys: stored ? { example: stored as never } : {} });
    const place = show(true);
    expect(place.tagName).toBe('BUTTON');
    expect(place.hasAttribute('disabled')).toBe(true);
    expect(tipOf(place)).toBe(reason);
  });

  it('opens the crop with a confirmed key, and locks it again once the key is gone', () => {
    useAccountStore.setState({ keys: { example: key('valid') as never } });
    const place = show(true);
    expect(place.hasAttribute('disabled')).toBe(false);
    expect(tipOf(place)).toBe('Download the AOI crop, one file per group');
    act(() => useAccountStore.setState({ keys: {} }));
    expect(container.querySelector('.layer-row [data-col="download"]')!.hasAttribute('disabled')).toBe(true);
  });

  it('links the whole scenes to the page at the source, whatever the key', () => {
    const place = show(false);
    expect(place.tagName).toBe('A');
    expect(place.getAttribute('href')).toBe(PAGE);
    expect([place.getAttribute('target'), place.getAttribute('rel')]).toEqual(['_blank', 'noopener noreferrer']);
    expect(tipOf(place)).toBe('Download at the provider');
  });

  it('locks the whole scenes where the entry has no page at the source', () => {
    for (const page of [null, 'http://www.example.org/browse']) {
      const place = show(false, page);
      expect(place.tagName).toBe('BUTTON');
      expect(place.hasAttribute('disabled')).toBe(true);
      expect(tipOf(place)).toBe('No page at the provider to download from');
    }
  });
});
