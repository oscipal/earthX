// @vitest-environment jsdom
//
// A27 PR 2: "Download file" of a raster layer of a listed entry, by what `download.json` offers: a file in place (the publisher's file or an
// AOI crop), a copy of EarthX, a rotated raster (no "AOI crop") and a licence without an export (K3/K4: the original file only, and the
// page at the provider). The button of the layer always opens it and asks nothing (G1 = 2, Otto 24.12.2026): the offer is asked once the
// dialog is open, so showing a layer sends no request to the server or the source. Synthetic entries, `example.org` only.

import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { NO_PROVIDER_PAGE_TIP, PROVIDER_DOWNLOAD_TIP, type MapLayer } from '../layers';
import { listedRasterLayer } from '../listedRaster';
import { forgetRasterOffers, LICENCE_ORIGINAL_ONLY, NOT_CROPPABLE, OFFER_FAILED, RASTER_DOWNLOAD_TIP } from '../rasterDownload';
import { useAppStore } from '../store';
import type { Collection } from '../types';
import DownloadDialog from './DownloadDialog';
import LayerManager from './LayerManager';

declare global {
  // eslint-disable-next-line no-var
  var IS_REACT_ACT_ENVIRONMENT: boolean;
}

const ENTRY = {
  id: 'raster-a',
  title: 'Entry raster-a',
  'earthx:entry': 'listed',
  'earthx:listing': { publisher: 'Example Office', approved_on: '2026-11-10', source_url: 'https://data.example.org/page' },
  'earthx:display': { kind: 'raster', format: 'cog', bounds: [6, 47, 15, 55], min_zoom: 0, max_zoom: 14 },
} as unknown as Collection;

const AOI: GeoJSON.Polygon = { type: 'Polygon', coordinates: [[[7, 47], [7.1, 47], [7.1, 47.1], [7, 47]]] };

const DIRECT = { whole: 'source', crop: true, bytes: 71_000_000, format: 'cog', crop_max_bytes: 100_000_000, reason: null };
const COPY = { whole: 'copy', crop: true, bytes: 4_000_000, format: 'geotiff', crop_max_bytes: 500_000_000, reason: null };
const ROTATED = { ...COPY, crop: false, reason: 'rotated' };
const LICENCE_ONLY = { ...DIRECT, crop: false, reason: 'licence' };
const NOTHING = { whole: null, crop: false, bytes: null, format: 'geotiff', crop_max_bytes: 500_000_000, reason: 'licence' };

let container: HTMLDivElement;
let root: Root;
let offer: unknown;
let fetches: { url: string; init?: RequestInit }[];
let answer: (url: string, init?: RequestInit) => Response;
let clicked: HTMLAnchorElement[];

beforeEach(() => {
  globalThis.IS_REACT_ACT_ENVIRONMENT = true;
  forgetRasterOffers();
  fetches = [];
  clicked = [];
  answer = (url) => (url.endsWith('/download.json') ? new Response(JSON.stringify(offer), { status: 200 }) : new Response('{}', { status: 404 }));
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    fetches.push({ url, init });
    return answer(url, init);
  }));
  vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (this: HTMLAnchorElement) {
    clicked.push(this);
  });
  URL.createObjectURL = vi.fn(() => 'blob:zip');
  URL.revokeObjectURL = vi.fn();
  container = document.createElement('div');
  document.body.append(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  useAppStore.setState({ layers: [], downloadDialogLayerId: null, aoi: null });
});

const flush = async () => {
  for (let i = 0; i < 4; i += 1) await act(async () => { await Promise.resolve(); });
};

const layer = (): MapLayer => listedRasterLayer(ENTRY, 'L1')!;

async function open(found: unknown, aoi: GeoJSON.Geometry | null = AOI) {
  offer = found;
  useAppStore.setState({ layers: [layer()], datasets: [], downloadDialogLayerId: 'L1', downloadSelection: false, aoi });
  act(() => root.render(<DownloadDialog />));
  await flush();
}

const text = () => container.textContent ?? '';
const button = (name: string) => [...container.querySelectorAll<HTMLButtonElement>('button')].find((b) => b.textContent === name);
const origin = () => container.querySelector('.raster-download-origin')?.textContent;

describe('Download file of a raster in place', () => {
  it('offers the whole file at the publisher and an AOI crop', async () => {
    await open(DIRECT);
    expect(container.querySelector('h2')?.textContent).toBe('Download file');
    expect(button('Whole file')?.getAttribute('aria-pressed')).toBe('true');
    expect(button('AOI crop')?.getAttribute('aria-pressed')).toBe('false');
    expect(origin()).toBe('From the publisher, unchanged · GeoTIFF · 71 MB');
    expect(text()).not.toContain('Style file');
  });

  it('opens the publisher\'s file in a new tab once the route redirects there', async () => {
    await open(DIRECT);
    answer = (url) => (url.includes('/file') ? ({ type: 'opaqueredirect', status: 0, ok: false } as Response) : new Response(JSON.stringify(offer)));
    await act(async () => button('Download')!.click());
    await flush();
    const check = fetches.find((f) => f.url.includes('/file'))!;
    expect(check.init?.redirect).toBe('manual');
    expect(clicked).toHaveLength(1);
    expect(clicked[0].getAttribute('href')).toBe('/rasters/raster-a/file?style=none');
    expect(clicked[0].target).toBe('_blank');
    expect(clicked[0].rel).toBe('noopener noreferrer');
    expect(useAppStore.getState().downloadDialogLayerId).toBeNull();
  });

  it('says so and opens nothing when the file at the source has changed', async () => {
    await open(DIRECT);
    answer = (url) => (url.includes('/file') ? new Response('{"detail":"source_changed"}', { status: 409 }) : new Response(JSON.stringify(offer)));
    await act(async () => button('Download')!.click());
    await flush();
    expect(container.querySelector('[role="alert"]')?.textContent).toBe('The file at the source has changed since it was checked');
    expect(clicked).toHaveLength(0);
    expect(button('Download')?.disabled).toBe(true);
  });

  it('crops to the AOI, marked as modified, with the style file', async () => {
    await open(DIRECT);
    act(() => button('AOI crop')!.click());
    expect(origin()).toBe('From EarthX, cropped — marked as modified');
    expect(text()).toContain('Style file');
    answer = (url) => (url.endsWith('/download') ? new Response('PK', { status: 200 }) : new Response(JSON.stringify(offer)));
    await act(async () => button('Download')!.click());
    await flush();
    const crop = fetches.find((f) => f.url.endsWith('/download'))!;
    expect(crop.init?.method).toBe('POST');
    expect(JSON.parse(String(crop.init?.body))).toEqual({ aoi: AOI, style: 'qml' });
    expect(clicked[0].download).toBe('raster-a_crop.zip');
  });

  it('offers a retry when the source is busy', async () => {
    await open(DIRECT);
    act(() => button('AOI crop')!.click());
    answer = (url) => (url.endsWith('/download') ? new Response('{"detail":"busy"}', { status: 429 }) : new Response(JSON.stringify(offer)));
    await act(async () => button('Download')!.click());
    await flush();
    expect(container.querySelector('[role="alert"]')?.textContent).toBe('The source is busy — try again in a moment');
    expect(button('Retry')?.disabled).toBe(false);
  });

  it('locks the AOI crop without an AOI and says why', async () => {
    await open(DIRECT, null);
    const crop = button('AOI crop')!;
    expect(crop.disabled).toBe(true);
    expect(crop.getAttribute('data-tip')).toBe('Draw an AOI to crop this file');
  });
});

describe('Download file of a copy of EarthX', () => {
  it('downloads the whole copy as a ZIP, marked as modified, with the style file', async () => {
    await open(COPY);
    expect(origin()).toBe('From EarthX, converted to COG — marked as modified');
    expect(text()).toContain('Style file');
    await act(async () => button('Download')!.click());
    expect(clicked[0].getAttribute('href')).toBe('/rasters/raster-a/file?style=qml');
    expect(clicked[0].hasAttribute('download')).toBe(true);
    expect(fetches.some((f) => f.url.includes('/file'))).toBe(false);
  });
});

describe('Download file of a rotated raster', () => {
  it('has no AOI crop, only the whole file, and says why', async () => {
    await open(ROTATED);
    expect(button('AOI crop')).toBeUndefined();
    expect(button('Whole file')).toBeUndefined();
    expect(origin()).toBe('From EarthX, converted to COG — marked as modified');
    expect(text()).toContain(NOT_CROPPABLE);
  });
});

describe('Download file where the licence allows the original only (K3/K4)', () => {
  it('has the publisher\'s file, no AOI crop, the reason and the page at the provider', async () => {
    await open(LICENCE_ONLY);
    expect(button('AOI crop')).toBeUndefined();
    expect(origin()).toBe('From the publisher, unchanged · GeoTIFF · 71 MB');
    expect(text()).toContain(LICENCE_ORIGINAL_ONLY);
    const link = [...container.querySelectorAll('a')].find((a) => a.textContent === PROVIDER_DOWNLOAD_TIP)!;
    expect(link.getAttribute('href')).toBe('https://data.example.org/page');
    expect(link.getAttribute('target')).toBe('_blank');
  });
});

describe('Download file where nothing is offered', () => {
  it('links the page at the provider, with the reason (a copy under K3/K4)', async () => {
    await open(NOTHING);
    expect(button('Download')).toBeUndefined();
    expect(text()).toContain(LICENCE_ORIGINAL_ONLY);
    const link = [...container.querySelectorAll('a')].find((a) => a.textContent === PROVIDER_DOWNLOAD_TIP)!;
    expect(link.getAttribute('href')).toBe('https://data.example.org/page');
  });

  it('says so and links the page at the provider where the offer does not come', async () => {
    answer = () => new Response('', { status: 503 });
    await open(DIRECT);
    expect(text()).toContain(OFFER_FAILED);
    expect([...container.querySelectorAll('a')].some((a) => a.textContent === PROVIDER_DOWNLOAD_TIP)).toBe(true);
    expect(button('Download')).toBeUndefined();
  });

  it('says that there is no page where the entry has none', async () => {
    const bare = { ...ENTRY, 'earthx:listing': { publisher: 'Example Office', approved_on: '2026-11-10' } } as unknown as Collection;
    offer = NOTHING;
    useAppStore.setState({ layers: [listedRasterLayer(bare, 'L1')!], datasets: [], downloadDialogLayerId: 'L1', downloadSelection: false, aoi: AOI });
    act(() => root.render(<DownloadDialog />));
    await flush();
    expect(text()).toContain(NO_PROVIDER_PAGE_TIP);
    expect(container.querySelector('a')).toBeNull();
  });
});

describe('the download button of a raster layer', () => {
  const place = async () => {
    useAppStore.setState({ layers: [layer()], datasets: [], dock: 'layers' });
    act(() => root.render(<LayerManager />));
    await flush();
    return container.querySelector('.layer-row')!.querySelector<HTMLElement>('[data-col="download"]')!;
  };

  it('asks nothing when the layer is shown: no offer, no request to the source', async () => {
    const at = await place();
    expect(at.tagName).toBe('BUTTON');
    expect(at.getAttribute('data-tip')).toBe(RASTER_DOWNLOAD_TIP);
    expect(fetches.filter((f) => f.url.includes('/rasters/') && !/\/\d+\/\d+\/\d+\.png$/.test(f.url) && !f.url.endsWith('tilejson.json'))).toEqual([]);
    expect(fetches.some((f) => f.url.includes('example.org'))).toBe(false);
  });

  it('opens Download file, which asks for the offer once it is open', async () => {
    offer = DIRECT;
    const at = await place();
    act(() => at.click());
    expect(useAppStore.getState().downloadDialogLayerId).toBe('L1');
    act(() => root.render(<><LayerManager /><DownloadDialog /></>));
    await flush();
    expect(fetches.filter((f) => f.url.endsWith('/download.json')).map((f) => f.url)).toEqual(['/rasters/raster-a/download.json']);
    expect(text()).toContain('From the publisher, unchanged');
  });
});
