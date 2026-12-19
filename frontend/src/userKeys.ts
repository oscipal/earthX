// A user's own key for a provider, stored at the account (M5-45, docs/plans/m5/m5-45-keys-am-konto.md §6; `adr/0034` §5.2): the status per
// provider from `GET /keys`, storing with `PUT /keys/{provider}` and removing with `DELETE`. The values of a key go into the body of the one
// request that stores them and nowhere else: not into a store, the browser's storage, an address or the console.

import { endsSession } from './account';
import { KEY_FIELD_LABELS } from './catalogue';
import { formatDayLong } from './numberFormat';

export type KeyState = 'none' | 'unchecked' | 'valid' | 'invalid' | 'expired';

export interface UserKey {
  provider: string;
  title: string;
  status: KeyState;
  // Whether this browser opens the stored key (its cookie); a key stored in another browser is `false` here (F1).
  here: boolean;
  expires_on: string | null;
}

const STATES: readonly KeyState[] = ['none', 'unchecked', 'valid', 'invalid', 'expired'];
const JSON_HEADERS = { 'Content-Type': 'application/json', Accept: 'application/json' };

function keyOf(value: unknown): UserKey | null {
  if (!value || typeof value !== 'object') return null;
  const v = value as Record<string, unknown>;
  if (typeof v.provider !== 'string' || typeof v.title !== 'string' || !STATES.includes(v.status as KeyState)) return null;
  return {
    provider: v.provider,
    title: v.title,
    status: v.status as KeyState,
    here: v.here === true,
    expires_on: typeof v.expires_on === 'string' ? v.expires_on : null,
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

export const KEY_STORED = 'Key stored. It is not checked yet.';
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
  if (status === 503 && detail) return 'The key could not be checked right now. Try again later.';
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

// "Expires 31 Mar 2027", from the day the user gave.
export function expiresText(day: string): string {
  return `Expires ${formatDayLong(day)}`;
}

// The status of a provider's key in words (plan §6.2), for the tooltip of the lock and the line of the form; `warn` for the warning colour.
export function keyStatusText(title: string, key: UserKey | undefined): { text: string; open: boolean; warn: boolean } {
  if (!key || key.status === 'none') return { text: `Needs a key from ${title}`, open: false, warn: false };
  if (!key.here) return { text: 'Key stored in another browser – enter it here to use it', open: false, warn: false };
  if (key.status === 'valid') return { text: `Key for ${title} is valid`, open: true, warn: false };
  if (key.status === 'invalid') return { text: 'Key rejected – click to renew', open: false, warn: true };
  if (key.status === 'expired') return { text: 'Key expired – click to renew', open: false, warn: true };
  return { text: 'Key stored, not checked yet', open: false, warn: false };
}
