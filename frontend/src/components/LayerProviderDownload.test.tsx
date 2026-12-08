// @vitest-environment jsdom
//
// A12g: the download of a layer made of a listed entry (WMS, vector) is the page at the provider, the same link as "Source"; without a link the
// button is locked and says why. A layer of full scenes keeps its own download. Synthetic entries only.

import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { listedSourceOf } from '../catalogue';
import { NO_PROVIDER_PAGE_TIP, PROVIDER_DOWNLOAD_TIP, type MapLayer } from '../layers';
import { mapImageLayer } from '../mapImage';
import { useAppStore } from '../store';
import type { Collection } from '../types';
import { vectorLayer } from '../vector';
import LayerManager from './LayerManager';

declare global {
  // eslint-disable-next-line no-var
  var IS_REACT_ACT_ENVIRONMENT: boolean;
}

const entry = (id: string, kind: string, listing: Record<string, unknown>, links?: unknown[]): Collection =>
  ({
    id,
    title: `Entry ${id}`,
    'earthx:entry': 'listed',
    'earthx:listing': { publisher: 'Example Office', approved_on: '2026-11-10', ...listing },
    'earthx:display': { kind, bounds: [6, 47, 15, 55], min_zoom: 0, max_zoom: 14 },
    ...(links ? { links } : {}),
  }) as unknown as Collection;

const WMS = entry('wms-a', 'map_wms', { source_url: 'https://data.example.org/page' });
const WMS_NONE = entry('wms-b', 'map_wms', {});
const WMS_HTTP = entry('wms-c', 'map_wms', { source_url: 'http://data.example.org/page' });
const WMS_VIA = entry('wms-d', 'map_wms', {}, [{ rel: 'via', href: 'https://via.example.org/dataset' }]);
const VECTOR = entry('vec-a', 'vector', { source_url: 'https://data.example.org/vec' });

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
  useAppStore.setState({ layers: [], resultsAt: 0 });
});

const show = (layers: MapLayer[]) => {
  useAppStore.setState({ layers, resultsAt: layers.length, datasets: [], dock: 'layers' });
  act(() => root.render(<LayerManager />));
  return container.querySelector('.layer-row')!.querySelector<HTMLElement>('[data-col="download"]')!;
};

describe('the download of a layer of a listed entry', () => {
  it('opens the page of the provider in a new tab, with the link of "Source"', () => {
    const place = show([mapImageLayer(WMS, 'M1')!]);
    expect(place.tagName).toBe('A');
    expect(place.getAttribute('href')).toBe(listedSourceOf(WMS));
    expect(place.getAttribute('href')).toBe('https://data.example.org/page');
    expect(place.getAttribute('target')).toBe('_blank');
    expect(place.getAttribute('rel')).toBe('noopener noreferrer');
    expect(place.getAttribute('data-tip')).toBe(PROVIDER_DOWNLOAD_TIP);
    expect(PROVIDER_DOWNLOAD_TIP).toBe('Download at the provider');
    expect(place.getAttribute('aria-label')).toBe(PROVIDER_DOWNLOAD_TIP);
  });

  it('does the same for a vector layer', () => {
    const place = show([vectorLayer(VECTOR, 'V1')!]);
    expect(place.getAttribute('href')).toBe('https://data.example.org/vec');
  });

  it('falls back to the link "via" like "Source" does', () => {
    expect(show([mapImageLayer(WMS_VIA, 'M1')!]).getAttribute('href')).toBe('https://via.example.org/dataset');
  });

  it('is locked, not hidden, with the reason, where the entry has no link', () => {
    const place = show([mapImageLayer(WMS_NONE, 'M1')!]);
    expect(place.tagName).toBe('BUTTON');
    expect(place.hasAttribute('disabled')).toBe(true);
    expect(place.hasAttribute('href')).toBe(false);
    expect(place.getAttribute('data-tip')).toBe(NO_PROVIDER_PAGE_TIP);
  });

  it('is locked for a link that is not https', () => {
    const place = show([mapImageLayer(WMS_HTTP, 'M1')!]);
    expect(place.tagName).toBe('BUTTON');
    expect(place.hasAttribute('disabled')).toBe(true);
  });

  it('is locked for a vector layer without a link', () => {
    const place = show([vectorLayer(entry('vec-b', 'vector', {}), 'V1')!]);
    expect(place.hasAttribute('disabled')).toBe(true);
  });

  it('is not offered by a layer that is none of these: its place stays empty', () => {
    const own: MapLayer = { ...mapImageLayer(WMS, 'M1')!, derived: 'preview', mapImage: undefined };
    expect(show([own]).className).toBe('lm-slot');
    expect(container.querySelector('[data-col="download"][href]')).toBeNull();
  });
});
