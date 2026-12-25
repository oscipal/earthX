// The download of a raster layer of a listed entry (A27, plan `a27-download-gelisteter-raster.md` §5, §6): what `download.json` offers
// ("Whole file" at the publisher or as the copy of EarthX, an "AOI crop"), the line that says where the file comes from, and what the
// routes answer. Words as in `docs/ui/leitfaden.md` §2. The answer names no address; the browser follows the route's redirect to the
// publisher on its own.

import { BASE } from './api';
import { rasterMarkOf } from './listedRaster';
import { formatBytes } from './numberFormat';
import type { StyleFormat } from './preferences';
import type { EarthxDisplay } from './types';

export interface RasterOffer {
  // `source`: the file unchanged at the publisher; `copy`: the copy of EarthX as a ZIP; `null`: no whole file.
  whole: 'source' | 'copy' | null;
  crop: boolean;
  // The size of the whole file, where it is known.
  bytes: number | null;
  format: string | null;
  // The largest crop, raw, of the way of the file.
  cropMaxBytes: number | null;
  // Why there is no crop (or no whole file): `licence`, `crawl_delay` or a code of the grid of the file.
  reason: string | null;
}

export type RasterWay = 'whole' | 'crop';

export const RASTER_DIALOG_TITLE = 'Download file';
export const WHOLE_FILE = 'Whole file';
export const AOI_CROP = 'AOI crop';
export const DRAW_AOI_TO_CROP_FILE = 'Draw an AOI to crop this file';
export const LICENCE_ORIGINAL_ONLY = 'The licence allows the original file only';
export const NOT_CROPPABLE = "This file can't be cropped to an AOI";
export const READ_SLOWLY = "The publisher's server asks to be read slowly, so this file can't be cropped";
export const RASTER_DOWNLOAD_TIP = 'Download this file';
export const OFFER_FAILED = 'What can be downloaded could not be loaded. Try again later.';

// The codes of `download.json` and of a `422` for a grid that allows no crop without a warp (E2).
const GRID_REASONS = new Set(['rotated', 'south_up', 'no_crs', 'crs_unusable']);
const CODE = /^[a-z][a-z_]{0,31}$/;

const route = (entryId: string) => `${BASE}/rasters/${encodeURIComponent(entryId)}`;
export const rasterOfferUrl = (entryId: string): string => `${route(entryId)}/download.json`;
export const rasterFileUrl = (entryId: string, style: StyleFormat): string => `${route(entryId)}/file?style=${style}`;
export const rasterCropUrl = (entryId: string): string => `${route(entryId)}/download`;

const finite = (value: unknown): number | null => (typeof value === 'number' && Number.isFinite(value) && value >= 0 ? value : null);

// The answer of `download.json`, each part read on its own; `null` where it is not one.
export function parseRasterOffer(document: unknown): RasterOffer | null {
  if (!document || typeof document !== 'object' || Array.isArray(document)) return null;
  const { whole, crop, bytes, format, crop_max_bytes: cropMax, reason } = document as Record<string, unknown>;
  if (whole !== 'source' && whole !== 'copy' && whole !== null) return null;
  if (typeof crop !== 'boolean') return null;
  return {
    whole,
    crop,
    bytes: finite(bytes),
    format: typeof format === 'string' ? format : null,
    cropMaxBytes: finite(cropMax),
    reason: typeof reason === 'string' && CODE.test(reason) ? reason : null,
  };
}

// Whether the dialog has anything to give; where it has not, it links the page at the provider.
export const offersSomething = (offer: RasterOffer | null): offer is RasterOffer => offer !== null && (offer.whole !== null || offer.crop);

// The way the dialog starts with: the whole file where there is one.
export const firstWay = (offer: RasterOffer): RasterWay => (offer.whole !== null ? 'whole' : 'crop');

// The line under the choice: where the file comes from and whether it is changed.
export function originLine(offer: RasterOffer, way: RasterWay): string {
  if (way === 'crop') return 'From EarthX, cropped — marked as modified';
  if (offer.whole === 'copy') return 'From EarthX, converted to COG — marked as modified';
  const parts = ['From the publisher, unchanged', rasterMarkOf({ format: offer.format } as EarthxDisplay)];
  if (offer.bytes !== null && offer.bytes > 0) parts.push(formatBytes(offer.bytes));
  return parts.join(' · ');
}

// Why "AOI crop" is not there; `null` where it is.
export function cropAbsentNote(offer: RasterOffer): string | null {
  if (offer.crop) return null;
  if (offer.reason === 'licence') return LICENCE_ORIGINAL_ONLY;
  if (offer.reason === 'crawl_delay') return READ_SLOWLY;
  if (offer.reason !== null && GRID_REASONS.has(offer.reason)) return NOT_CROPPABLE;
  return null;
}

export interface RasterFailure {
  text: string;
  // Whether the same request may work again ("Retry").
  retry: boolean;
}

const FAILED: RasterFailure = { text: 'The download failed', retry: true };

// What the dialog says for a refusal of a route: the code or the status, never the text of the server.
export function rasterFailure(status: number, body: unknown): RasterFailure {
  const answer = body && typeof body === 'object' ? (body as Record<string, unknown>) : {};
  const code = typeof answer.code === 'string' ? answer.code : typeof answer.detail === 'string' ? answer.detail : '';
  if (status === 400) return { text: 'The AOI covers no pixel of this file with data', retry: false };
  if (status === 403) return { text: LICENCE_ORIGINAL_ONLY, retry: false };
  if (status === 404 || status === 410) return { text: 'This file is no longer available', retry: false };
  if (status === 409) {
    return code === 'crawl_delay'
      ? { text: READ_SLOWLY, retry: false }
      : { text: 'The file at the source has changed since it was checked', retry: false };
  }
  if (status === 413) return { text: 'Choose a smaller AOI or download the whole file', retry: false };
  if (status === 422) return { text: NOT_CROPPABLE, retry: false };
  if (status === 429) return { text: 'The source is busy — try again in a moment', retry: true };
  if (status === 502 || status === 503) return { text: 'The source did not answer', retry: true };
  return FAILED;
}

async function failureOf(response: Response): Promise<RasterFailure> {
  let body: unknown = null;
  try {
    body = await response.json();
  } catch {
    body = null;
  }
  return rasterFailure(response.status, body);
}

// The offer of an entry; `null` where the route does not answer with one.
export async function fetchRasterOffer(entryId: string, fetcher: typeof fetch = fetch): Promise<RasterOffer | null> {
  try {
    const response = await fetcher(rasterOfferUrl(entryId), { credentials: 'same-origin' });
    if (!response.ok) return null;
    return parseRasterOffer(await response.json());
  } catch {
    return null;
  }
}

// Before the browser opens the publisher's file: whether the route redirects to it (the version at the source is the one that was checked).
// The redirect is not followed here, so its address stays in the browser's own request.
export async function checkRasterSource(entryId: string, fetcher: typeof fetch = fetch): Promise<RasterFailure | null> {
  try {
    const response = await fetcher(rasterFileUrl(entryId, 'none'), { redirect: 'manual', credentials: 'same-origin' });
    if (response.type === 'opaqueredirect' || (response.status >= 300 && response.status < 400)) return null;
    return response.ok ? null : await failureOf(response);
  } catch {
    return FAILED;
  }
}

// The crop of the AOI, a ZIP with the file, its notice and the style.
export async function fetchRasterCrop(
  entryId: string,
  aoi: GeoJSON.Geometry,
  style: StyleFormat,
  fetcher: typeof fetch = fetch,
): Promise<{ blob: Blob } | { failure: RasterFailure }> {
  try {
    const response = await fetcher(rasterCropUrl(entryId), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      credentials: 'same-origin',
      body: JSON.stringify({ aoi, style }),
    });
    if (!response.ok) return { failure: await failureOf(response) };
    return { blob: await response.blob() };
  } catch {
    return { failure: FAILED };
  }
}

// The name of the ZIP of a crop, as the route names it.
export const rasterCropName = (entryId: string): string => `${entryId}_crop.zip`;

// An offer is asked once the dialog is open (G1 = 2), and kept per entry for a while (the server keeps its answers as long).
const OFFER_TTL_MS = 10 * 60 * 1000;
const offers = new Map<string, { at: number; offer: Promise<RasterOffer | null> }>();

export function rasterOfferOf(entryId: string, now: number = Date.now(), fetcher: typeof fetch = fetch): Promise<RasterOffer | null> {
  const kept = offers.get(entryId);
  if (kept && now - kept.at < OFFER_TTL_MS) return kept.offer;
  const offer = fetchRasterOffer(entryId, fetcher);
  offers.set(entryId, { at: now, offer });
  // A failed answer is not kept: the next row asks again.
  void offer.then((found) => {
    if (found === null && offers.get(entryId)?.offer === offer) offers.delete(entryId);
  });
  return offer;
}

// Only for tests.
export const forgetRasterOffers = (): void => offers.clear();
