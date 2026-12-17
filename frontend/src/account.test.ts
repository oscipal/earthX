// M6-18 PR 1 (plan §2.1–§2.4, §8b): the stage from `GET /account`, the way to the IdP and back, the check of a passkey after the return and
// the reasons an action waits for the account.

import { describe, expect, it, vi } from 'vitest';

import {
  accountBlock,
  checkPasskeys,
  endsSession,
  PASSKEYS_KEY,
  passkeyIdOf,
  profileOf,
  readAccount,
  rememberPasskeys,
  returnTo,
  signInHref,
  stateOfStatus,
  takeReturnReason,
  TERMS_FIRST,
  UNCONFIRMED,
  withReturn,
  type AccountProfile,
} from './account';
import { accountDocument, LOGIN, usageDocument } from './fixtures/account';

const profile = (overrides: Record<string, unknown> = {}) => profileOf(accountDocument(overrides)) as AccountProfile;

function memory(initial: Record<string, string> = {}) {
  const values = new Map(Object.entries(initial));
  return {
    getItem: (key: string) => values.get(key) ?? null,
    setItem: (key: string, value: string) => void values.set(key, value),
    removeItem: (key: string) => void values.delete(key),
    values,
  };
}

describe('the stage from GET /account (§2.1, F2 = 1)', () => {
  it('reads 404 as no accounts, 401 as signed out, 200 as signed in and anything else as unknown', () => {
    expect([404, 401, 200, 500, 502, 403, 204].map(stateOfStatus)).toEqual(['off', 'signedOut', 'signedIn', 'unknown', 'unknown', 'unknown', 'unknown']);
  });

  it('asks once, without the cache, and keeps the document of a signed-in account', async () => {
    const fetcher = vi.fn(async () => new Response(JSON.stringify(accountDocument()), { status: 200 }));
    const answer = await readAccount(fetcher as unknown as typeof fetch);
    expect(fetcher).toHaveBeenCalledWith('/account', expect.objectContaining({ cache: 'no-store' }));
    expect(answer.state).toBe('signedIn');
    expect(answer.profile?.email).toBe('someone@example.invalid');
    expect(answer.profile?.passkeys).toEqual([{ name: 'Laptop', created: '2026-12-02T10:00:00+00:00', remove: `${LOGIN}delete_credential:key-1` }]);
  });

  it('is unknown when the network fails, the body is no JSON or the document lacks its links', async () => {
    const failing = vi.fn(async () => {
      throw new TypeError('offline');
    });
    expect((await readAccount(failing as unknown as typeof fetch)).state).toBe('unknown');
    const html = vi.fn(async () => new Response('<html>', { status: 200 }));
    expect((await readAccount(html as unknown as typeof fetch)).state).toBe('unknown');
    const partial = vi.fn(async () => new Response(JSON.stringify({ role: 'user', links: {} }), { status: 200 }));
    expect(await readAccount(partial as unknown as typeof fetch)).toEqual({ state: 'unknown', profile: null });
  });

  it('keeps no document when there are no accounts or no session', async () => {
    for (const status of [404, 401]) {
      const fetcher = vi.fn(async () => new Response(JSON.stringify(accountDocument()), { status }));
      expect((await readAccount(fetcher as unknown as typeof fetch)).profile).toBeNull();
    }
  });

  it('drops passkeys without a link to remove them and names one without a name', () => {
    const read = profile({ passkeys: [{ name: 'A' }, { remove: `${LOGIN}delete_credential:key-2` }, 'nonsense', null] });
    expect(read.passkeys).toEqual([{ name: 'Passkey', created: null, remove: `${LOGIN}delete_credential:key-2` }]);
    expect(profile({ email_verified: 'yes' }).email_verified).toBe(false);
  });
});

describe('the end of a session (§2.1)', () => {
  const answer = (status: number, challenge?: string) => ({ status, headers: new Headers(challenge ? { 'WWW-Authenticate': challenge } : {}) });

  it('is a 401 of api that asks for the session, never the Basic Auth of the proxy', () => {
    expect(endsSession(answer(401, 'Session'))).toBe(true);
    expect(endsSession(answer(401, 'Basic realm="EarthX"'))).toBe(false);
    expect(endsSession(answer(401))).toBe(false);
    expect(endsSession(answer(403, 'Session'))).toBe(false);
    expect(endsSession({ status: 401 })).toBe(false);
  });
});

describe('the way to the IdP and back (§2.2, §2.3, §8b)', () => {
  it('returns to the path and query of the page, never to a whole address', () => {
    expect(returnTo({ pathname: '/', search: '?dataset=s2-l2a' })).toBe('/?dataset=s2-l2a');
    expect(returnTo({ pathname: '/', search: '' })).toBe('/');
    expect(returnTo({ pathname: '//elsewhere.example.invalid', search: '' })).toBe('/');
    expect(returnTo({ pathname: 'relative', search: '?x=1' })).toBe('/?x=1');
  });

  it('leaves out an earlier reason of a return and falls back to the path when the query is too long', () => {
    expect(returnTo({ pathname: '/', search: '?account=email&dataset=x' })).toBe('/?dataset=x');
    expect(returnTo({ pathname: '/map', search: `?q=${'a'.repeat(600)}` })).toBe('/map');
    expect(returnTo({ pathname: `/${'a'.repeat(600)}`, search: '' })).toBe('/');
  });

  it('signs in with the return as one encoded value', () => {
    expect(signInHref('/?dataset=s2-l2a&permalink=abc')).toBe('/account/login?return_to=%2F%3Fdataset%3Ds2-l2a%26permalink%3Dabc');
  });

  it('sends the links of the account back to the page with the reason, the action unchanged', () => {
    const link = withReturn(`${LOGIN}webauthn-register-passwordless`, 'passkey-add');
    const url = new URL(link, 'http://origin.invalid');
    expect(url.pathname).toBe('/account/login');
    expect(url.searchParams.get('return_to')).toBe('/?account=passkey-add');
    expect(url.searchParams.get('action')).toBe('webauthn-register-passwordless');
    expect(link.startsWith('/')).toBe(true);
    const fresh = new URL(withReturn('/account/login?return_to=/account&fresh=1', 'delete'), 'http://origin.invalid');
    expect([fresh.searchParams.get('return_to'), fresh.searchParams.get('fresh')]).toEqual(['/?account=delete', '1']);
  });

  it('keeps a link on this site, whatever form it has', () => {
    for (const link of ['https://elsewhere.invalid/x?action=UPDATE_EMAIL', '//elsewhere.invalid/x?action=UPDATE_EMAIL', 'javascript:alert(1)?action=UPDATE_EMAIL', '/\\elsewhere.invalid?action=UPDATE_EMAIL']) {
      const back = withReturn(link, 'email');
      expect(back.startsWith('/account/login?')).toBe(true);
      expect(new URLSearchParams(back.slice(back.indexOf('?') + 1)).get('return_to')).toBe('/?account=email');
    }
    expect(withReturn('/account/login?action=UPDATE_EMAIL#top', 'email')).toBe('/account/login?action=UPDATE_EMAIL&return_to=%2F%3Faccount%3Demail');
    expect(passkeyIdOf('/account/login?action=delete_credential:key-2#x')).toBe('key-2');
  });

  it('reads the reason of a return once and takes it out of the address', () => {
    const history = { state: { kept: true }, replaceState: vi.fn() };
    expect(takeReturnReason({ pathname: '/', search: '?dataset=x&account=passkey-add', hash: '#h' }, history)).toBe('passkey-add');
    expect(history.replaceState).toHaveBeenCalledWith({ kept: true }, '', '/?dataset=x#h');
  });

  it('ignores a reason it does not know, but still takes it out, and does nothing without one', () => {
    const history = { state: null, replaceState: vi.fn() };
    expect(takeReturnReason({ pathname: '/', search: '?account=console', hash: '' }, history)).toBeNull();
    expect(history.replaceState).toHaveBeenCalledWith(null, '', '/');
    history.replaceState.mockClear();
    expect(takeReturnReason({ pathname: '/', search: '?dataset=x', hash: '' }, history)).toBeNull();
    expect(history.replaceState).not.toHaveBeenCalled();
  });
});

describe('the passkey after the return (§2.3, C4 of the probe)', () => {
  it('reads the ID of a passkey from its link and nothing from another action', () => {
    expect(passkeyIdOf(`${LOGIN}delete_credential:key-1`)).toBe('key-1');
    expect(passkeyIdOf(`${LOGIN}delete_credential:`)).toBeNull();
    expect(passkeyIdOf(`${LOGIN}UPDATE_EMAIL`)).toBeNull();
  });

  it('names a passkey that came, and says plainly when none did', () => {
    const storage = memory();
    rememberPasskeys(profile(), storage);
    const two = profile({
      passkeys: [
        { name: 'Laptop', remove: `${LOGIN}delete_credential:key-1` },
        { name: 'Phone', remove: `${LOGIN}delete_credential:key-2` },
      ],
    });
    expect(checkPasskeys('passkey-add', two, storage)).toEqual({ kind: 'added', name: 'Phone' });
    expect(storage.values.has(PASSKEYS_KEY)).toBe(false);
    rememberPasskeys(profile(), storage);
    expect(checkPasskeys('passkey-add', profile(), storage)).toEqual({ kind: 'notAdded' });
  });

  it('cannot tell without the remembered list, unless there is no passkey at all', () => {
    expect(checkPasskeys('passkey-add', profile(), memory())).toEqual({ kind: 'unknown' });
    expect(checkPasskeys('passkey-add', profile({ passkeys: [] }), memory())).toEqual({ kind: 'notAdded' });
    expect(checkPasskeys('passkey-add', profile(), memory({ [PASSKEYS_KEY]: '{broken' }))).toEqual({ kind: 'unknown' });
    expect(checkPasskeys('passkey-add', profile(), memory({ [PASSKEYS_KEY]: '{"ids":"key-1"}' }))).toEqual({ kind: 'unknown' });
  });

  it('says whether the passkey to remove is gone', () => {
    const storage = memory();
    rememberPasskeys(profile(), storage, 'key-1');
    expect(checkPasskeys('passkey-remove', profile({ passkeys: [] }), storage)).toEqual({ kind: 'removed' });
    rememberPasskeys(profile(), storage, 'key-1');
    expect(checkPasskeys('passkey-remove', profile(), storage)).toEqual({ kind: 'stillThere' });
    expect(checkPasskeys('passkey-remove', profile(), memory())).toEqual({ kind: 'unknown' });
  });

  it('keeps going when the storage refuses', () => {
    const refusing = {
      setItem: () => {
        throw new Error('quota');
      },
    };
    expect(() => rememberPasskeys(profile(), refusing)).not.toThrow();
  });
});

describe('what waits for the account (§2.4)', () => {
  it('locks nothing without accounts or while the stage is not known', () => {
    for (const state of ['off', 'unknown'] as const) {
      for (const action of ['run', 'upload', 'share'] as const) expect(accountBlock(state, null, action)).toBeNull();
    }
  });

  it('names the account for each action when signed out', () => {
    expect(accountBlock('signedOut', null, 'run')).toBe('Sign in to run jobs');
    expect(accountBlock('signedOut', null, 'upload')).toBe('Sign in to upload an AOI');
    expect(accountBlock('signedOut', null, 'share')).toBe('Sign in to share a link');
  });

  it('holds jobs back until the address is confirmed, in the words of api, but nothing else', () => {
    const unconfirmed = profile({ email_verified: false });
    expect(accountBlock('signedIn', unconfirmed, 'run')).toBe(UNCONFIRMED);
    expect(UNCONFIRMED).toBe('Confirm your email address to run jobs');
    expect(accountBlock('signedIn', unconfirmed, 'upload')).toBeNull();
    expect(accountBlock('signedIn', unconfirmed, 'share')).toBeNull();
    expect(accountBlock('signedIn', profile(), 'run')).toBeNull();
  });
});

describe('the terms and the quota (§2.6, §2.7)', () => {
  const asked = { terms: { version: '2027-01', accepted: false } };

  it('reads the terms and the counts, and neither where the document has none or a bad one', () => {
    expect(profile({ ...asked, usage: usageDocument() })).toMatchObject({ terms: { version: '2027-01', accepted: false }, usage: { permalinks: { used: 0, limit: 50 } } });
    expect(profile()).toMatchObject({ terms: null, usage: null });
    expect(profile({ terms: { version: 7, accepted: 'yes' } }).terms).toBeNull();
  });

  it('holds every action back until the terms are accepted, after the address', () => {
    for (const action of ['run', 'upload', 'share'] as const) expect(accountBlock('signedIn', profile(asked), action)).toBe(TERMS_FIRST);
    expect(TERMS_FIRST).toBe('Accept the terms of use first');
    expect(accountBlock('signedIn', profile({ ...asked, email_verified: false }), 'run')).toBe(UNCONFIRMED);
    expect(accountBlock('signedIn', profile({ terms: { version: '2027-01', accepted: true } }), 'run')).toBeNull();
  });

  it('holds jobs back at a limit reached already, but not an upload or a link', () => {
    const full = profile({ usage: usageDocument({ waiting_jobs: 3 }) });
    expect(accountBlock('signedIn', full, 'run')).toBe('3 jobs are waiting already. Start this one when one of them runs.');
    expect(accountBlock('signedIn', full, 'upload')).toBeNull();
    expect(accountBlock('signedIn', full, 'share')).toBeNull();
  });
});
