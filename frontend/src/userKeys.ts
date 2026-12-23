// A user's own key for a provider, stored at the account (M5-45, docs/plans/m5/m5-45-keys-am-konto.md §6; `adr/0034` §5.2): the status per
// provider from `GET /keys`, storing with `PUT /keys/{provider}` and removing with `DELETE`. Since M5-46 the provider checks every key before
// it is stored, and `GET /keys` deletes a key the provider rejects and says so once (`rejected`, docs/plans/m5/m5-46-gateway-nachweis.md §5). The values of a key go into the body of the one
// request that stores them and nowhere else: not into a store, the browser's storage, an address or the console.

import { endsSession } from './account';
import { KEY_FIELD_LABELS } from './catalogue';
import { formatDayLong } from './numberFormat';

// `unconfirmed`: stored, the provider has not said yes yet; `unavailable`: confirmed, refused lately (M5-47 H22, H23). `unchecked` is a key
// of M5-45 before `GET /keys` checks it.
export type KeyState = 'none' | 'unchecked' | 'unconfirmed' | 'unavailable' | 'valid' | 'invalid' | 'expired';

export interface UserKey {
  provider: string;
  title: string;
  status: KeyState;
  expires_on: string | null;
  // The provider rejected the stored key just now and it was deleted (G11): said once, by the answer that deleted it.
  rejected: boolean;
}

const STATES: readonly KeyState[] = ['none', 'unchecked', 'unconfirmed', 'unavailable', 'valid', 'invalid', 'expired'];
const JSON_HEADERS = { 'Content-Type': 'application/json', Accept: 'application/json' };

function keyOf(value: unknown): UserKey | null {
  if (!value || typeof value !== 'object') return null;
  const v = value as Record<string, unknown>;
  if (typeof v.provider !== 'string' || typeof v.title !== 'string' || !STATES.includes(v.status as KeyState)) return null;
  return {
    provider: v.provider,
    title: v.title,
    status: v.status as KeyState,
    expires_on: typeof v.expires_on === 'string' ? v.expires_on : null,
    rejected: v.rejected === true,
  };
}

// The statuses of `GET /keys` by provider; what is not a status is left out.
export function keysOf(body: unknown): Record<string, UserKey> {
  const list = (body as { keys?: unknown } | null)?.keys;
  const keys: Record<string, UserKey> = {};
  for (const value of Array.isArray(list) ? list : []) {
    const key = keyOf(value);
    if (key) keys[key.provider] = key;
  }
  return keys;
}

// `off`: keys can't be stored here (`404`, no instance key); `signedOut`: the session is gone; `unknown`: no answer.
export type KeysRead = { state: 'on'; keys: Record<string, UserKey> } | { state: 'off' | 'signedOut' | 'unknown' };

export async function readKeys(fetcher: typeof fetch = fetch): Promise<KeysRead> {
  let res: Response;
  try {
    res = await fetcher('/keys', { headers: { Accept: 'application/json' }, cache: 'no-store', credentials: 'same-origin' });
  } catch {
    return { state: 'unknown' };
  }
  if (res.status === 404) return { state: 'off' };
  if (endsSession(res)) return { state: 'signedOut' };
  if (!res.ok) return { state: 'unknown' };
  try {
    return { state: 'on', keys: keysOf(await res.json()) };
  } catch {
    return { state: 'unknown' };
  }
}

export type KeyAnswer = { ok: true; key: UserKey } | { ok: false; signedOut: boolean; message: string };

export const KEY_STORED = 'Key stored.';
export const KEY_NOT_STORED = 'The key could not be stored. Try again later.';
export const KEY_NOT_REMOVED = 'The key could not be removed. Try again later.';

// What the form says of a refusal (plan §6.3): the label of a field at most, never a value; `api` names no value either.
export function refusalText(status: number, detail: string, retryAfter: string | null, title: string): string {
  if (status === 429) {
    const minutes = Math.max(1, Math.ceil(Number(retryAfter ?? '') / 60) || 60);
    return `Too many tries. Try again in ${minutes} min.`;
  }
  if (status === 422) {
    if (/: the key has expired$/u.test(detail)) return 'This key has expired';
    if (detail.startsWith('Key rejected by ')) return detail;
    const label = KEY_FIELD_LABELS[detail.split(':')[0]];
    if (label) return `${label} doesn't look like a key from ${title}`;
  }
  if (status === 503 && detail) return `The key can't be checked at ${title} right now. Try again later.`;
  return KEY_NOT_STORED;
}

async function detailOf(res: Response): Promise<string> {
  try {
    const body = (await res.json()) as { detail?: unknown } | null;
    return typeof body?.detail === 'string' ? body.detail : '';
  } catch {
    return '';
  }
}

// Stores a key: the values go into this one body only. The answer is the new status, or a text for the form.
export async function putKey(provider: string, title: string, values: Readonly<Record<string, string>>, fetcher: typeof fetch = fetch): Promise<KeyAnswer> {
  let res: Response;
  try {
    res = await fetcher(`/keys/${encodeURIComponent(provider)}`, {
      method: 'PUT',
      headers: JSON_HEADERS,
      credentials: 'same-origin',
      cache: 'no-store',
      body: JSON.stringify(values),
    });
  } catch {
    return { ok: false, signedOut: false, message: KEY_NOT_STORED };
  }
  if (endsSession(res)) return { ok: false, signedOut: true, message: KEY_NOT_STORED };
  if (res.ok) {
    try {
      const key = keyOf(await res.json());
      if (key) return { ok: true, key };
    } catch {
      /* no status in the answer: said below */
    }
    return { ok: false, signedOut: false, message: KEY_NOT_STORED };
  }
  return { ok: false, signedOut: false, message: refusalText(res.status, await detailOf(res), res.headers.get('Retry-After'), title) };
}

export async function deleteKey(provider: string, fetcher: typeof fetch = fetch): Promise<{ ok: boolean; signedOut: boolean }> {
  let res: Response;
  try {
    res = await fetcher(`/keys/${encodeURIComponent(provider)}`, { method: 'DELETE', headers: JSON_HEADERS, credentials: 'same-origin', body: '{}' });
  } catch {
    return { ok: false, signedOut: false };
  }
  return { ok: res.ok, signedOut: endsSession(res) };
}

// What the form says after `GET /keys` deleted a key the provider rejected (G11); the lock says "Needs a key" again. Past the day the user
// gave, the key has expired: the provider says the same of both (M5-47 H11 = 1).
export function keyRejectedText(title: string, expiresOn: string | null = null, today: string = new Date().toISOString().slice(0, 10)): string {
  return expiresOn !== null && expiresOn < today ? `Key for ${title} expired. Enter a new one.` : `Key rejected by ${title}. Enter a new one.`;
}

// A key the provider has not confirmed yet (M5-47 H22): the tooltip of the lock, and in the form the line with its (i) (Otto, 23.12.2026).
export const KEY_UNCONFIRMED_TIP = 'Key stored, not confirmed yet';
export function keyUnconfirmedText(title: string): string {
  return `Key stored. Not confirmed by ${title} yet.`;
}
export function keyUnconfirmedInfo(title: string): string {
  return `A new key can take up to a day to work at ${title}.`;
}

// A key the provider does not accept at the moment, kept until it rejects it again and again (M5-47 H23); the tooltip without the stop.
export function keyUnavailableText(title: string): string {
  return `${title} doesn't accept this key right now.`;
}

// The knob of a provider's key in the Data catalogue (Otto, 23.12.2026): "Unlock" without a key, "Update key" with one, the lock inside
// it closed without a key, open and grey for a key not confirmed yet, open and green for a valid one, closed and red for one the provider
// does not accept right now, rejected or expired; the tooltip says the status.
export type KeyTone = 'none' | 'pending' | 'valid' | 'refused';
export interface KeyButton {
  label: 'Unlock' | 'Update key';
  open: boolean;
  tone: KeyTone;
  tip: string;
}

export function keyButtonOf(title: string, key: UserKey | undefined, today: string = new Date().toISOString().slice(0, 10)): KeyButton {
  if (!key || (key.status === 'none' && !key.rejected)) return { label: 'Unlock', open: false, tone: 'none', tip: `Needs a key from ${title}` };
  if (key.status === 'none') {
    const expired = key.expires_on !== null && key.expires_on < today;
    return { label: 'Update key', open: false, tone: 'refused', tip: expired ? 'Key expired – click to renew' : 'Key rejected – click to renew' };
  }
  if (key.status === 'valid') return { label: 'Update key', open: true, tone: 'valid', tip: `Key for ${title} is valid` };
  if (key.status === 'unconfirmed') return { label: 'Update key', open: true, tone: 'pending', tip: KEY_UNCONFIRMED_TIP };
  if (key.status === 'unchecked') return { label: 'Update key', open: true, tone: 'pending', tip: 'Key stored, not checked yet' };
  return { label: 'Update key', open: false, tone: 'refused', tip: keyStatusText(title, key).text };
}

// "Expires 31 Mar 2027", from the day the user gave.
export function expiresText(day: string): string {
  return `Expires ${formatDayLong(day)}`;
}

// The status of a provider's key in words (plan §6.2), for the account panel and the line of the form; `warn` for the warning colour.
// Where the line of the form says more than the tooltip, `line` holds it and `info` its (i).
export interface KeyStatus {
  text: string;
  warn: boolean;
  line?: string;
  info?: string;
}

export function keyStatusText(title: string, key: UserKey | undefined): KeyStatus {
  if (!key || key.status === 'none') return { text: `Needs a key from ${title}`, warn: false };
  if (key.status === 'valid') return { text: `Key for ${title} is valid`, warn: false };
  if (key.status === 'invalid') return { text: 'Key rejected – click to renew', warn: true };
  if (key.status === 'expired') return { text: 'Key expired – click to renew', warn: true };
  // Both read: the first tile confirms the one, the other may read again any time (M5-47 §3.11).
  if (key.status === 'unconfirmed') return { text: KEY_UNCONFIRMED_TIP, warn: false, line: keyUnconfirmedText(title), info: keyUnconfirmedInfo(title) };
  if (key.status === 'unavailable') {
    const line = keyUnavailableText(title);
    return { text: line.slice(0, -1), warn: true, line };
  }
  return { text: 'Key stored, not checked yet', warn: false };
}
