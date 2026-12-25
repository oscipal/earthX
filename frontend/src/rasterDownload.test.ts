// A27 PR 2: the offer of `download.json`, the line of the origin, the reasons for a missing "AOI crop" and the answers of the routes.
// Synthetic answers only.

import { afterEach, describe, expect, it, vi } from 'vitest';

import {
  checkRasterSource,
  cropAbsentNote,
  fetchRasterCrop,
  forgetRasterOffers,
  LICENCE_ORIGINAL_ONLY,
  NOT_CROPPABLE,
  offersSomething,
  originLine,
  parseRasterOffer,
  rasterFailure,
  rasterOfferOf,
  READ_SLOWLY,
  type RasterOffer,
} from './rasterDownload';

const OFFER: RasterOffer = { whole: 'source', crop: true, bytes: 71_000_000, format: 'cog', cropMaxBytes: 100_000_000, reason: null };

afterEach(() => forgetRasterOffers());

describe('the offer of download.json', () => {
  it('reads the answer of the route', () => {
    expect(parseRasterOffer({ whole: 'source', crop: true, bytes: 71_000_000, format: 'cog', crop_max_bytes: 100_000_000, reason: null })).toEqual(OFFER);
    expect(parseRasterOffer({ whole: null, crop: false, bytes: null, format: 'geotiff', crop_max_bytes: 500_000_000, reason: 'licence' })).toEqual({
      whole: null, crop: false, bytes: null, format: 'geotiff', cropMaxBytes: 500_000_000, reason: 'licence',
    });
  });

  it('refuses what is not an offer and keeps no free text as a reason', () => {
    expect(parseRasterOffer(null)).toBeNull();
    expect(parseRasterOffer([])).toBeNull();
    expect(parseRasterOffer({ whole: 'elsewhere', crop: true })).toBeNull();
    expect(parseRasterOffer({ whole: 'copy', crop: 'yes' })).toBeNull();
    const odd = parseRasterOffer({ whole: 'copy', crop: false, bytes: -1, reason: 'https://files.example.org/x.tif' })!;
    expect(odd.reason).toBeNull();
    expect(odd.bytes).toBeNull();
  });

  it('offers something with a whole file or a crop, nothing without either', () => {
    expect(offersSomething(OFFER)).toBe(true);
    expect(offersSomething({ ...OFFER, crop: false })).toBe(true);
    expect(offersSomething({ ...OFFER, whole: null, crop: false })).toBe(false);
    expect(offersSomething(null)).toBe(false);
  });
});

describe('the line of the origin', () => {
  it('names the publisher, the format and the size of a file in place', () => {
    expect(originLine(OFFER, 'whole')).toBe('From the publisher, unchanged · GeoTIFF · 71 MB');
    expect(originLine({ ...OFFER, bytes: null, format: 'jp2' }, 'whole')).toBe('From the publisher, unchanged · JPEG2000');
    expect(originLine({ ...OFFER, format: null, bytes: null }, 'whole')).toBe('From the publisher, unchanged · Raster');
  });

  it('marks a copy and a crop as modified', () => {
    expect(originLine({ ...OFFER, whole: 'copy' }, 'whole')).toBe('From EarthX, converted to COG — marked as modified');
    expect(originLine(OFFER, 'crop')).toBe('From EarthX, cropped — marked as modified');
    expect(originLine({ ...OFFER, whole: 'copy' }, 'crop')).toBe('From EarthX, cropped — marked as modified');
  });
});

describe('why there is no AOI crop', () => {
  it('names the licence, the Crawl-delay and a grid that needs a warp', () => {
    expect(cropAbsentNote({ ...OFFER, crop: false, reason: 'licence' })).toBe(LICENCE_ORIGINAL_ONLY);
    expect(cropAbsentNote({ ...OFFER, crop: false, reason: 'crawl_delay' })).toBe(READ_SLOWLY);
    for (const reason of ['rotated', 'south_up', 'no_crs', 'crs_unusable']) {
      expect(cropAbsentNote({ ...OFFER, crop: false, reason })).toBe(NOT_CROPPABLE);
    }
  });

  it('says nothing where the crop is offered or the code is unknown', () => {
    expect(cropAbsentNote(OFFER)).toBeNull();
    expect(cropAbsentNote({ ...OFFER, crop: false, reason: 'not_served' })).toBeNull();
  });
});

describe('the answers of the routes', () => {
  it('maps each refusal to its words, never to the text of the server', () => {
    expect(rasterFailure(409, { detail: 'source_changed' }).text).toBe('The file at the source has changed since it was checked');
    expect(rasterFailure(409, { detail: 'crawl_delay' }).text).toBe(READ_SLOWLY);
    expect(rasterFailure(413, { detail: 'Choose a smaller AOI or download the whole file' })).toEqual({ text: 'Choose a smaller AOI or download the whole file', retry: false });
    expect(rasterFailure(422, { code: 'rotated' }).text).toBe(NOT_CROPPABLE);
    expect(rasterFailure(429, { detail: 'busy' })).toEqual({ text: 'The source is busy — try again in a moment', retry: true });
    expect(rasterFailure(502, { detail: 'source_failed' })).toEqual({ text: 'The source did not answer', retry: true });
    expect(rasterFailure(403, { detail: 'licence' }).text).toBe(LICENCE_ORIGINAL_ONLY);
    expect(rasterFailure(500, { detail: 'https://files.example.org/secret' }).text).toBe('The download failed');
  });

  it('lets the browser follow the redirect to the publisher, and says why it does not', async () => {
    const redirected = vi.fn(async () => ({ type: 'opaqueredirect', status: 0, ok: false }) as Response);
    await expect(checkRasterSource('entry a', redirected)).resolves.toBeNull();
    expect(redirected).toHaveBeenCalledWith('/rasters/entry%20a/file?style=none', expect.objectContaining({ redirect: 'manual' }));
    const changed = vi.fn(async () => new Response(JSON.stringify({ detail: 'source_changed' }), { status: 409 }));
    await expect(checkRasterSource('e', changed)).resolves.toEqual({ text: 'The file at the source has changed since it was checked', retry: false });
    await expect(checkRasterSource('e', vi.fn(async () => { throw new TypeError('offline'); }))).resolves.toEqual({ text: 'The download failed', retry: true });
  });

  it('posts the AOI and the style for a crop and returns the ZIP', async () => {
    const aoi: GeoJSON.Polygon = { type: 'Polygon', coordinates: [[[7, 46], [7.1, 46], [7.1, 46.1], [7, 46]]] };
    const fetcher = vi.fn(async () => new Response(new Blob(['PK']), { status: 200 }));
    const got = await fetchRasterCrop('e', aoi, 'sld', fetcher);
    expect('blob' in got).toBe(true);
    const [url, init] = fetcher.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe('/rasters/e/download');
    expect(init.method).toBe('POST');
    expect(JSON.parse(String(init.body))).toEqual({ aoi, style: 'sld' });
    const refused = await fetchRasterCrop('e', aoi, 'qml', vi.fn(async () => new Response('{"detail":"busy"}', { status: 429 })));
    expect(refused).toEqual({ failure: { text: 'The source is busy — try again in a moment', retry: true } });
  });
});

describe('asking for an offer', () => {
  it('asks once per entry for a while, and again once that is over', async () => {
    const fetcher = vi.fn(async () => new Response(JSON.stringify({ whole: 'copy', crop: true }), { status: 200 }));
    await rasterOfferOf('e', 0, fetcher);
    await rasterOfferOf('e', 60_000, fetcher);
    expect(fetcher).toHaveBeenCalledTimes(1);
    await rasterOfferOf('e', 11 * 60_000, fetcher);
    expect(fetcher).toHaveBeenCalledTimes(2);
  });

  it('does not keep a failed answer', async () => {
    const fetcher = vi.fn(async () => new Response('', { status: 503 }));
    await expect(rasterOfferOf('e', 0, fetcher)).resolves.toBeNull();
    await Promise.resolve();
    await rasterOfferOf('e', 1, fetcher);
    expect(fetcher).toHaveBeenCalledTimes(2);
  });
});
