// M5-45 (plan §6): the statuses of `GET /keys`, the requests that store and remove a key and the words of the form. The values of a key go
// into the body of `PUT` only, and no text of a refusal carries one.

import { describe, expect, it, vi } from 'vitest';

import { keyDocument } from './fixtures/account';
import { formatDayLong } from './numberFormat';
import { deleteKey, expiresText, KEY_UNCONFIRMED_TIP, keyRejectedText, keysOf, keyButtonOf, keyStatusText, keyUnavailableText, keyUnconfirmedInfo, keyUnconfirmedText, putKey, readKeys, refusalText } from './userKeys';

const answer = (status: number, body?: unknown, headers: Record<string, string> = {}) =>
  new Response(body === undefined ? null : JSON.stringify(body), { status, headers });

describe('the statuses of GET /keys', () => {
  it('keeps a status per provider and leaves out what is none', () => {
    const keys = keysOf({ keys: [keyDocument(), keyDocument({ provider: 'other', status: 'stolen' }), { provider: 1 }, null] });
    expect(keys).toEqual({ example: { provider: 'example', title: 'Example Space Agency', status: 'valid', expires_on: '2027-03-31', rejected: false } });
    expect(keysOf(null)).toEqual({});
    expect(keysOf({ keys: 'x' })).toEqual({});
  });

  it('keeps the note of a key the provider rejected, and only a true one (M5-46 G11)', () => {
    const keys = keysOf({ keys: [keyDocument({ status: 'none', rejected: true }), keyDocument({ provider: 'other', rejected: 'yes' })] });
    expect(keys.example).toMatchObject({ status: 'none', rejected: true });
    expect(keys.other.rejected).toBe(false);
    expect(keyRejectedText('Example')).toBe('Key rejected by Example. Enter a new one.');
  });

  it('says "expired" for a key deleted past the day the user gave, else "rejected" (M5-47 H11 = 1)', () => {
    expect(keyRejectedText('Example', '2026-12-21', '2026-12-22')).toBe('Key for Example expired. Enter a new one.');
    expect(keyRejectedText('Example', '2026-12-22', '2026-12-22')).toBe('Key rejected by Example. Enter a new one.');
    expect(keyRejectedText('Example', null, '2026-12-22')).toBe('Key rejected by Example. Enter a new one.');
  });

  it('keeps the statuses a key that reads has before and after the provider confirms it (M5-47 H22, H23)', () => {
    const keys = keysOf({ keys: [keyDocument({ status: 'unconfirmed' }), keyDocument({ provider: 'other', status: 'unavailable' })] });
    expect([keys.example.status, keys.other.status]).toEqual(['unconfirmed', 'unavailable']);
  });

  it.each([
    [answer(200, { keys: [keyDocument()] }), 'on'],
    [answer(404, { detail: 'there is no such page' }), 'off'],
    [answer(401, { detail: 'sign in first' }, { 'WWW-Authenticate': 'Session' }), 'signedOut'],
    [answer(401, {}, { 'WWW-Authenticate': 'Basic' }), 'unknown'],
    [answer(500), 'unknown'],
    [new Response('not json', { status: 200 }), 'unknown'],
  ])('reads %o as %s', async (res, state) => {
    expect((await readKeys(vi.fn(async () => res))).state).toBe(state);
  });

  it('is unknown without an answer', async () => {
    expect((await readKeys(vi.fn(async () => Promise.reject(new TypeError('offline'))))).state).toBe('unknown');
  });
});

describe('storing and removing', () => {
  it('sends the values as JSON in the body of PUT, same origin, nowhere in the address', async () => {
    const fetcher = vi.fn(async () => answer(200, keyDocument()));
    const result = await putKey('example', 'Example Space Agency', { access_key_id: 'AKIATESTCANARY000001' }, fetcher);
    expect(result).toMatchObject({ ok: true, key: { status: 'valid' } });
    const [url, init] = fetcher.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe('/keys/example');
    expect(init).toMatchObject({ method: 'PUT', credentials: 'same-origin', headers: { 'Content-Type': 'application/json' } });
    expect(JSON.parse(String(init.body))).toEqual({ access_key_id: 'AKIATESTCANARY000001' });
  });

  it('writes the provider into the path as one segment', async () => {
    const fetcher = vi.fn(async () => answer(204));
    await deleteKey('a/b?c', fetcher);
    expect((fetcher.mock.calls[0] as unknown as [string])[0]).toBe('/keys/a%2Fb%3Fc');
  });

  it('says a session that ended, an answer without a status and no answer at all', async () => {
    const ended = await putKey('example', 'E', {}, vi.fn(async () => answer(401, {}, { 'WWW-Authenticate': 'Session' })));
    expect(ended).toEqual({ ok: false, signedOut: true, message: 'The key could not be stored. Try again later.' });
    expect(await putKey('example', 'E', {}, vi.fn(async () => answer(200, { status: 'odd' })))).toMatchObject({ ok: false, signedOut: false });
    expect(await putKey('example', 'E', {}, vi.fn(async () => Promise.reject(new TypeError('offline'))))).toMatchObject({ ok: false });
    expect(await deleteKey('example', vi.fn(async () => Promise.reject(new TypeError('offline'))))).toEqual({ ok: false, signedOut: false });
  });
});

describe('the words of the form (plan §6.2, §6.3)', () => {
  it.each([
    [422, 'access_key_id: want 16 to 128 letters and digits', null, "Access key ID doesn't look like a key from Example"],
    [422, 'access_key_id: missing', null, "Access key ID doesn't look like a key from Example"],
    [422, 'expires_on: the key has expired', null, 'This key has expired'],
    [422, 'Key rejected by Example', null, 'Key rejected by Example'],
    [422, 'unknown field', null, 'The key could not be stored. Try again later.'],
    [429, 'Too many tries', '61', 'Too many tries. Try again in 2 min.'],
    [429, 'Too many tries', null, 'Too many tries. Try again in 60 min.'],
    [413, 'the key is too long', null, 'The key could not be stored. Try again later.'],
    [503, "The key can't be checked at Example right now. Try again later.", null, "The key can't be checked at Example right now. Try again later."],
  ])('says %i %s as one sentence', (status, detail, retry, text) => {
    expect(refusalText(status, detail, retry, 'Example')).toBe(text);
  });

  it.each([
    [undefined, 'Needs a key from Example', false],
    [keyDocument({ status: 'none' }), 'Needs a key from Example', false],
    [keyDocument({ status: 'valid' }), 'Key for Example is valid', false],
    [keyDocument({ status: 'unchecked' }), 'Key stored, not checked yet', false],
    [keyDocument({ status: 'invalid' }), 'Key rejected – click to renew', true],
    [keyDocument({ status: 'expired' }), 'Key expired – click to renew', true],
  ])('says the status %o', (document, text, warn) => {
    const key = document ? keysOf({ keys: [document] }).example : undefined;
    expect(keyStatusText('Example', key)).toEqual({ text, warn });
  });

  it('says more of a key not confirmed yet in the form than in the tooltip, the reason behind its (i)', () => {
    const key = keysOf({ keys: [keyDocument({ status: 'unconfirmed' })] }).example;
    expect(keyStatusText('Example', key)).toEqual({
      text: 'Key stored, not confirmed yet',
      warn: false,
      line: 'Key stored. Not confirmed by Example yet.',
      info: 'A new key can take up to a day to work at Example.',
    });
  });

  it('says a key the provider does not accept right now in the warning colour, the tooltip without the stop', () => {
    const key = keysOf({ keys: [keyDocument({ status: 'unavailable' })] }).example;
    expect(keyStatusText('Example', key)).toEqual({ text: "Example doesn't accept this key right now", warn: true, line: "Example doesn't accept this key right now." });
  });

  // The knob of the Data catalogue in each state (Otto, 23.12.2026).
  it.each([
    [undefined, 'Unlock', false, 'none', 'Needs a key from Example'],
    [keyDocument({ status: 'none' }), 'Unlock', false, 'none', 'Needs a key from Example'],
    [keyDocument({ status: 'unconfirmed' }), 'Update key', true, 'pending', 'Key stored, not confirmed yet'],
    [keyDocument({ status: 'unchecked' }), 'Update key', true, 'pending', 'Key stored, not checked yet'],
    [keyDocument({ status: 'valid' }), 'Update key', true, 'valid', 'Key for Example is valid'],
    [keyDocument({ status: 'unavailable' }), 'Update key', false, 'refused', "Example doesn't accept this key right now"],
    [keyDocument({ status: 'invalid' }), 'Update key', false, 'refused', 'Key rejected – click to renew'],
    [keyDocument({ status: 'expired' }), 'Update key', false, 'refused', 'Key expired – click to renew'],
    [keyDocument({ status: 'none', rejected: true, expires_on: null }), 'Update key', false, 'refused', 'Key rejected – click to renew'],
    [keyDocument({ status: 'none', rejected: true, expires_on: '2026-01-31' }), 'Update key', false, 'refused', 'Key expired – click to renew'],
  ])('gives the knob of %o', (document, label, open, tone, tip) => {
    const key = document ? keysOf({ keys: [document] }).example : undefined;
    expect(keyButtonOf('Example', key, '2026-12-23')).toEqual({ label, open, tone, tip });
  });

  it('words the hints as Otto set them on 23.12.2026', () => {
    expect(KEY_UNCONFIRMED_TIP).toBe('Key stored, not confirmed yet');
    expect(keyUnconfirmedText('Copernicus Data Space Ecosystem')).toBe('Key stored. Not confirmed by Copernicus Data Space Ecosystem yet.');
    expect(keyUnconfirmedInfo('Copernicus Data Space Ecosystem')).toBe('A new key can take up to a day to work at Copernicus Data Space Ecosystem.');
    expect(keyUnavailableText('Copernicus Data Space Ecosystem')).toBe("Copernicus Data Space Ecosystem doesn't accept this key right now.");
    expect(keyRejectedText('Copernicus Data Space Ecosystem', '2026-12-01', '2026-12-23')).toBe('Key for Copernicus Data Space Ecosystem expired. Enter a new one.');
  });

  it('writes the end of a key as a day in English', () => {
    expect(expiresText('2027-03-31')).toBe('Expires 31 Mar 2027');
    expect(formatDayLong('2027-01-05')).toBe('5 Jan 2027');
    expect(formatDayLong('31.03.2027')).toBe('31.03.2027');
  });
});
