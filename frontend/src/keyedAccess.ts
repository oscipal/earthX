// Datasets read with the user's own key (W3, `adr/0034` §5.4; M5-47 plan §3.9). Their tiles, and the routes beside them (the selection of a
// mosaic, the order of a pass, the outline of a pixel, the statistics), come from `/keyed/` in `api`, never from the tiler, which locks them.
// The map asks for them only while `GET /keys` says the provider's key may read; coverage and footprints are drawn either way. A tile that
// comes back `403` from `/keyed/` means the key was removed or deleted after a refusal: `/keys` is read again, once, and the locks close.
// Since M5-48 a job reads them with the account's key, in the worker: "Process", "Download crop" and the download of a layer want a confirmed
// key (J3 = 1, `keyJobLock`), the crop is always an export job (J8), and "Download full scene" links the page at the source.

import { formatBytes } from './numberFormat';
import type { Collection } from './types';

// The statuses of `GET /keys` with which a key reads (`identity.keys.USABLE`): the first tile confirms an unconfirmed key (H22).
export const KEY_READS: readonly string[] = ['valid', 'unconfirmed', 'unavailable'];

// The provider whose key reads a dataset, or `null`.
export function keyProviderOf(collection: Collection | undefined): string | null {
  const access = collection?.['earthx:access'];
  const provider = access?.provider?.id ?? access?.account_provider;
  return access?.account_paths?.includes('W3') && typeof provider === 'string' && provider !== '' ? provider : null;
}

const keyedDatasets = new Map<string, string>();
let readingProviders = new Set<string>();
let keyStatuses = new Map<string, string>();

// Called with every list of collections the page loads.
export function rememberKeyedDatasets(collections: readonly Collection[]): void {
  keyedDatasets.clear();
  for (const collection of collections) {
    const provider = keyProviderOf(collection);
    if (provider) keyedDatasets.set(collection.id, provider);
  }
}

// The base of the routes of a dataset's files: `/keyed` in front for a dataset read with a key.
export function filesBase(base: string, datasetId: string): string {
  return keyedDatasets.has(datasetId) ? `${base}/keyed` : base;
}

// Called whenever the statuses of `GET /keys` change, and with none when the account signs out.
export function rememberKeys(keys: Readonly<Record<string, { status: string }>>): void {
  readingProviders = new Set(Object.entries(keys).filter(([, key]) => KEY_READS.includes(key.status)).map(([provider]) => provider));
  keyStatuses = new Map(Object.entries(keys).map(([provider, key]) => [provider, key.status]));
}

// Whether the map must not ask for the tiles of a dataset: it is read with a key, and the user has none that reads.
export function tilesLocked(collection: Collection | undefined): boolean {
  const provider = keyProviderOf(collection);
  return provider !== null && !readingProviders.has(provider);
}

// The statuses with which a new view of the scenes opens (Otto, 23.12.2026): a valid key, or one the first tile confirms. A key the provider
// does not accept right now still reads the tiles of a layer that is there, so that it shows again by itself once it is accepted.
const KEY_VIEWS: readonly string[] = ['valid', 'unconfirmed'];

// Why "View whole scene" and "Crop to AOI" are locked for a dataset read with a key, or `null`.
export function keyViewLock(provider: { id: string; title: string } | null, key: { status: string } | undefined): string | null {
  if (!provider || (key && KEY_VIEWS.includes(key.status))) return null;
  return key?.status === 'unavailable' ? `${provider.title} doesn't accept this key right now` : `Needs a key from ${provider.title}`;
}

// What the row of a layer of such a dataset says beside its warning when the key cannot show it, or `null` while it can, or while the
// statuses are not known yet (Otto, 23.12.2026).
export function keyLayerNote(
  provider: { id: string; title: string } | null,
  key: { status: string; rejected?: boolean; expires_on?: string | null } | undefined,
  known: boolean,
  today: string = new Date().toISOString().slice(0, 10),
): string | null {
  if (!provider || !known) return null;
  if (key && ['valid', 'unconfirmed', 'unchecked'].includes(key.status)) return null;
  const expired = key?.status === 'expired' || (key?.rejected === true && key.expires_on != null && key.expires_on < today);
  if (expired) return `Key for ${provider.title} expired – update it in the Data catalogue`;
  if (key && (key.status !== 'none' || key.rejected)) return `Key for ${provider.title} not accepted – update it in the Data catalogue`;
  return `No key for ${provider.title} – add one in the Data catalogue`;
}

// Why a job on a dataset read with a key is locked, or `null` (M5-48 J3 = 1): a job wants a key the provider has confirmed, an unconfirmed
// one stays locked until a tile or the check confirms it.
export function keyJobLock(provider: { id: string; title: string } | null, key: { status: string } | undefined): string | null {
  if (!provider || key?.status === 'valid') return null;
  if (key?.status === 'unconfirmed') return 'Key stored, not confirmed yet';
  if (key?.status === 'unavailable') return `${provider.title} doesn't accept this key right now`;
  return `Needs a key from ${provider.title}`;
}

// `keyJobLock` for a dataset, with the statuses `GET /keys` gave last (`rememberKeys`): processing, the crop and the download of a layer.
export function keyedJobReason(collection: Collection | undefined): string | null {
  const id = keyProviderOf(collection);
  if (id === null) return null;
  const title = collection?.['earthx:access']?.provider?.title;
  const status = keyStatuses.get(id);
  return keyJobLock({ id, title: typeof title === 'string' && title !== '' ? title : id }, status === undefined ? undefined : { status });
}

interface ErrorMap {
  on(type: 'error', listener: (event: { error?: { status?: number; url?: string } }) => void): unknown;
}

// A tile of `/keyed/` refused with `403`: `/keys` once more, at most every `gapMs`.
export function watchLockedTiles(map: ErrorMap, refresh: () => unknown, gapMs = 10_000, now: () => number = Date.now): void {
  let last = -Infinity;
  map.on('error', ({ error }) => {
    if (error?.status !== 403 || !String(error.url ?? '').includes('/keyed/')) return;
    if (now() - last < gapMs) return;
    last = now();
    void refresh();
  });
}

// The page "Download full scene" opens for a dataset read with a key (M5-48 J8): the link "Source" of the entry, `https` only. The browser
// cannot read the files at the provider without the key, and no byte of them passes the platform (NM4-33).
export function keyedSourcePage(collection: Collection | undefined): string | null {
  const page = collection?.['earthx:source']?.page_url;
  return keyProviderOf(collection) !== null && typeof page === 'string' && page.startsWith('https://') ? page : null;
}

// The line under the estimate of a job on such a dataset (M5-48 §2.5, `adr/0034` §7.3): what the run reads at the provider with the key.
export function keyedReadsLine(collection: Collection | undefined, inputBytes: number): string | null {
  const id = keyProviderOf(collection);
  if (id === null) return null;
  const title = collection?.['earthx:access']?.provider?.title;
  return `Reads about ${formatBytes(inputBytes)} at ${typeof title === 'string' && title !== '' ? title : id} with your key`;
}

// Why a result read with the user's own key goes into no ZIP of a batch (M5-48 J7): a bundle is read by its identifier alone, and such a
// result is its owner's until the question of sharing is answered.
export const KEYED_NOT_SHARED = "Results from data that needs your own key can't be shared yet";

// Whether the tiles of a result are drawn under `/keyed/`: it was read with the user's own key (`resultLayer.ts::tilesHref`).
export const isKeyedResult = (tilesHref: string | null | undefined): boolean => typeof tilesHref === 'string' && tilesHref.startsWith('/keyed/');
