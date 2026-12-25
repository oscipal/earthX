// @vitest-environment jsdom
//
// M6-18 PR 1 (plan §2.1–§2.3): the account in the page. The start reads the stage and a return from the IdP, a focus asks again but not
// too often, "Sign out" and "Delete account" talk JSON to `api`, and a `401` of `api` for a missing session ends the account in the page.

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { PASSKEYS_KEY, profileOf } from './account';
import { navigation, useAccountStore } from './accountStore';
import { jsonOrThrow } from './api';
import { accountDocument, keyDocument, LOGIN } from './fixtures/account';
import { ACCOUNT_LAYERS_KEY, LAYERS_KEY } from './layerStore';
import { useAppStore } from './store';

const INITIAL = useAccountStore.getState();

function answer(status: number, body: unknown = null, headers: Record<string, string> = {}) {
  return new Response(body === null ? null : JSON.stringify(body), { status, headers });
}

let fetcher: ReturnType<typeof vi.fn>;
let went: string[];

beforeEach(() => {
  useAccountStore.setState(INITIAL, true);
  useAppStore.setState({ dock: 'controls' });
  window.sessionStorage.clear();
  window.history.replaceState(null, '', '/');
  fetcher = vi.fn(async () => answer(404));
  vi.stubGlobal('fetch', fetcher);
  went = [];
  vi.spyOn(navigation, 'to').mockImplementation((href: string) => void went.push(href));
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe('the start (§2.1, §2.3)', () => {
  it('keeps everything as it was without accounts', async () => {
    await useAccountStore.getState().start();
    expect(useAccountStore.getState().state).toBe('off');
    expect(useAppStore.getState().dock).toBe('controls');
  });

  it('opens the panel after a return and says plainly that no passkey came (C4)', async () => {
    window.sessionStorage.setItem(PASSKEYS_KEY, JSON.stringify({ ids: ['key-1'], target: null }));
    window.history.replaceState(null, '', '/?dataset=x&account=passkey-add');
    fetcher.mockResolvedValue(answer(200, accountDocument()));
    await useAccountStore.getState().start();
    expect(useAppStore.getState().dock).toBe('account');
    expect(useAccountStore.getState().line).toEqual({
      text: 'No new passkey was saved. Try again; on a phone, finish all steps there before you close the page.',
      error: true,
    });
    expect(window.location.search).toBe('?dataset=x');
  });

  it('names the new passkey', async () => {
    window.sessionStorage.setItem(PASSKEYS_KEY, JSON.stringify({ ids: [], target: null }));
    window.history.replaceState(null, '', '/?account=passkey-add');
    fetcher.mockResolvedValue(answer(200, accountDocument()));
    await useAccountStore.getState().start();
    expect(useAccountStore.getState().line).toEqual({ text: 'Passkey added: Laptop', error: false });
  });

  it('asks the question of deleting again after the fresh sign-in', async () => {
    window.history.replaceState(null, '', '/?account=delete');
    fetcher.mockResolvedValue(answer(200, accountDocument()));
    await useAccountStore.getState().start();
    expect(useAccountStore.getState().deleteStep).toBe('ask');
  });

  it('opens nothing after a return that ended signed out', async () => {
    window.history.replaceState(null, '', '/?account=email');
    fetcher.mockResolvedValue(answer(401, { detail: 'sign in first' }, { 'WWW-Authenticate': 'Session' }));
    await useAccountStore.getState().start();
    expect(useAccountStore.getState().state).toBe('signedOut');
    expect(useAppStore.getState().dock).toBe('controls');
    expect(window.location.search).toBe('');
  });
});

describe('asking again on focus (§2.1)', () => {
  it('asks at most every 30 s, every minute while the stage is unknown, and never without accounts', () => {
    const refresh = vi.fn(async () => undefined);
    useAccountStore.setState({ state: 'signedIn', askedAt: 1_000_000, refresh });
    useAccountStore.getState().refreshOnFocus(1_000_000 + 29_000);
    expect(refresh).not.toHaveBeenCalled();
    useAccountStore.getState().refreshOnFocus(1_000_000 + 30_000);
    expect(refresh).toHaveBeenCalledTimes(1);
    useAccountStore.setState({ state: 'unknown' });
    useAccountStore.getState().refreshOnFocus(1_000_000 + 59_000);
    expect(refresh).toHaveBeenCalledTimes(1);
    useAccountStore.getState().refreshOnFocus(1_000_000 + 60_000);
    expect(refresh).toHaveBeenCalledTimes(2);
    useAccountStore.setState({ state: 'off' });
    useAccountStore.getState().refreshOnFocus(1_000_000 + 10_000_000);
    expect(refresh).toHaveBeenCalledTimes(2);
  });
});

describe('the way out to the IdP (§2.2, §2.3)', () => {
  it('signs in with the page as the return', () => {
    window.history.replaceState(null, '', '/?dataset=s2-l2a');
    useAccountStore.getState().signIn();
    expect(went).toEqual(['/account/login?return_to=%2F%3Fdataset%3Ds2-l2a']);
  });

  it('remembers the passkey to remove before the jump', () => {
    useAccountStore.setState({ state: 'signedIn', profile: profileOf(accountDocument()) });
    useAccountStore.getState().follow(`${LOGIN}delete_credential:key-1`, 'passkey-remove');
    expect(JSON.parse(window.sessionStorage.getItem(PASSKEYS_KEY)!)).toEqual({ ids: ['key-1'], target: 'key-1' });
    expect(new URL(went[0], 'http://origin.invalid').searchParams.get('return_to')).toBe('/?account=passkey-remove');
  });
});

describe('signing out (§2.2)', () => {
  it('posts JSON and ends the account in the page', async () => {
    useAccountStore.setState({ state: 'signedIn' });
    fetcher.mockResolvedValue(answer(204));
    await useAccountStore.getState().signOut();
    const [url, init] = fetcher.mock.calls[0] as [string, RequestInit];
    expect([url, init.method, (init.headers as Record<string, string>)['Content-Type']]).toEqual(['/account/logout', 'POST', 'application/json']);
    expect(useAccountStore.getState().state).toBe('signedOut');
  });

  it('takes the layers of the account out of this browser, and leaves those without an account (M6-39 J5)', async () => {
    window.localStorage.setItem(ACCOUNT_LAYERS_KEY, '{"v":1}');
    window.localStorage.setItem(LAYERS_KEY, '{"v":1}');
    useAccountStore.setState({ state: 'signedIn' });
    fetcher.mockResolvedValue(answer(204));
    await useAccountStore.getState().signOut();
    expect(window.localStorage.getItem(ACCOUNT_LAYERS_KEY)).toBeNull();
    expect(window.localStorage.getItem(LAYERS_KEY)).toBe('{"v":1}');
    window.localStorage.clear();
  });

  it('keeps the layers of the account when signing out fails', async () => {
    window.localStorage.setItem(ACCOUNT_LAYERS_KEY, '{"v":1}');
    useAccountStore.setState({ state: 'signedIn' });
    fetcher.mockResolvedValue(answer(503));
    await useAccountStore.getState().signOut();
    expect(window.localStorage.getItem(ACCOUNT_LAYERS_KEY)).toBe('{"v":1}');
    window.localStorage.clear();
  });

  it('stays signed in and says so when the server fails', async () => {
    useAccountStore.setState({ state: 'signedIn' });
    fetcher.mockResolvedValue(answer(503));
    await useAccountStore.getState().signOut();
    expect(useAccountStore.getState().state).toBe('signedIn');
    expect(useAccountStore.getState().line?.error).toBe(true);
    fetcher.mockRejectedValue(new TypeError('offline'));
    await useAccountStore.getState().signOut();
    expect(useAccountStore.getState().state).toBe('signedIn');
  });
});

describe('deleting the account (§2.3)', () => {
  beforeEach(() => useAccountStore.setState({ state: 'signedIn', deleteStep: 'ask' }));

  it('signs out after 204, with a line that says it', async () => {
    fetcher.mockResolvedValue(answer(204));
    await useAccountStore.getState().confirmDelete();
    const [url, init] = fetcher.mock.calls[0] as [string, RequestInit];
    expect([url, init.method, (init.headers as Record<string, string>)['Content-Type']]).toEqual(['/account', 'DELETE', 'application/json']);
    expect(useAccountStore.getState()).toMatchObject({ state: 'signedOut', deleteStep: 'closed', line: { text: 'Account deleted.', error: false } });
  });

  it('takes the layers of the account out of this browser (M6-39 J5)', async () => {
    window.localStorage.setItem(ACCOUNT_LAYERS_KEY, '{"v":1}');
    fetcher.mockResolvedValue(answer(204));
    await useAccountStore.getState().confirmDelete();
    expect(window.localStorage.getItem(ACCOUNT_LAYERS_KEY)).toBeNull();
  });

  it('asks for a fresh sign-in after a 401 with reauth, without ending the session', async () => {
    fetcher.mockResolvedValue(answer(401, { detail: 'sign in again to delete the account', reauth: '/account/login?return_to=/account&fresh=1' }, { 'WWW-Authenticate': 'Session' }));
    await useAccountStore.getState().confirmDelete();
    expect(useAccountStore.getState()).toMatchObject({ state: 'signedIn', deleteStep: 'reauth', reauth: '/account/login?return_to=/account&fresh=1', sessionEnded: false });
  });

  it('ends the account in the page after a 401 without reauth', async () => {
    fetcher.mockResolvedValue(answer(401, { detail: 'sign in first' }));
    await useAccountStore.getState().confirmDelete();
    expect(useAccountStore.getState()).toMatchObject({ state: 'signedOut', deleteStep: 'closed', sessionEnded: true });
  });

  it('keeps the account and the question when the server or the network fails', async () => {
    fetcher.mockResolvedValue(answer(500, { detail: 'boom' }));
    await useAccountStore.getState().confirmDelete();
    expect(useAccountStore.getState()).toMatchObject({ state: 'signedIn', deleteStep: 'ask', deleteError: 'The account could not be deleted. Try again.' });
    fetcher.mockRejectedValue(new TypeError('offline'));
    await useAccountStore.getState().confirmDelete();
    expect(useAccountStore.getState()).toMatchObject({ state: 'signedIn', deleteStep: 'ask' });
  });
});

describe('a session that ends during the visit (§2.1)', () => {
  it('turns a signed-in page signed out on a 401 of api that asks for the session', async () => {
    useAccountStore.setState({ state: 'signedIn' });
    await expect(jsonOrThrow(answer(401, { detail: 'sign in first' }, { 'WWW-Authenticate': 'Session' }))).rejects.toThrow('sign in first');
    expect(useAccountStore.getState()).toMatchObject({ state: 'signedOut', sessionEnded: true });
  });

  it('changes nothing on the Basic Auth of the proxy or when the page was not signed in', async () => {
    useAccountStore.setState({ state: 'signedIn' });
    await expect(jsonOrThrow(answer(401, null, { 'WWW-Authenticate': 'Basic realm="x"' }))).rejects.toThrow();
    expect(useAccountStore.getState().state).toBe('signedIn');
    useAccountStore.setState({ state: 'off' });
    await expect(jsonOrThrow(answer(401, null, { 'WWW-Authenticate': 'Session' }))).rejects.toThrow();
    expect(useAccountStore.getState()).toMatchObject({ state: 'off', sessionEnded: false });
  });
});

describe('accepting the terms of use (§2.7)', () => {
  const asked = (accepted: boolean, version = '2027-01') => profileOf(accountDocument({ terms: { version, accepted } }));
  beforeEach(() => useAccountStore.setState({ state: 'signedIn', profile: asked(false) }));
  const sent = () => fetcher.mock.calls.filter(([url]) => url === '/account/terms') as [string, RequestInit][];

  it('sends the version asked for as JSON, and reads the account afresh after 204', async () => {
    fetcher.mockImplementation(async (url: string) => (url === '/account/terms' ? answer(204) : answer(200, accountDocument({ terms: { version: '2027-01', accepted: true } }))));
    await useAccountStore.getState().acceptTerms();
    const [[, init]] = sent();
    expect([init.method, (init.headers as Record<string, string>)['Content-Type'], init.body]).toEqual(['POST', 'application/json', '{"version":"2027-01"}']);
    expect(useAccountStore.getState()).toMatchObject({ termsBusy: false, termsError: null, profile: { terms: { accepted: true } } });
  });

  it('asks again with the new version after 409, and says why', async () => {
    fetcher.mockImplementation(async (url: string) => (url === '/account/terms' ? answer(409, { detail: 'x' }) : answer(200, accountDocument({ terms: { version: '2027-02', accepted: false } }))));
    await useAccountStore.getState().acceptTerms();
    expect(useAccountStore.getState()).toMatchObject({ profile: { terms: { version: '2027-02', accepted: false } }, termsError: expect.stringContaining('changed') });
  });

  it('keeps the question when the answer does not arrive', async () => {
    fetcher.mockRejectedValue(new TypeError('offline'));
    await useAccountStore.getState().acceptTerms();
    expect(useAccountStore.getState()).toMatchObject({ termsBusy: false, termsError: 'Your answer did not arrive. Try again.', profile: { terms: { accepted: false } } });
  });

  it('ends the account in the page after a 401', async () => {
    fetcher.mockResolvedValue(answer(401, { detail: 'sign in first' }));
    await useAccountStore.getState().acceptTerms();
    expect(useAccountStore.getState()).toMatchObject({ state: 'signedOut', sessionEnded: true });
  });

  it('sends nothing while no terms are asked for', async () => {
    useAccountStore.setState({ profile: profileOf(accountDocument()) });
    await useAccountStore.getState().acceptTerms();
    expect(sent()).toEqual([]);
  });
});

describe('the statuses of the keys (M5-45 plan §6.3)', () => {
  const signedIn = (keys: boolean) => useAccountStore.setState({ state: 'signedIn', profile: profileOf(accountDocument({ keys })) });

  it('asks GET /keys only signed in on a platform with keys', async () => {
    signedIn(false);
    await useAccountStore.getState().loadKeys();
    useAccountStore.setState({ state: 'signedOut', profile: null });
    await useAccountStore.getState().loadKeys();
    expect(fetcher).not.toHaveBeenCalled();
    signedIn(true);
    fetcher.mockResolvedValue(answer(200, { keys: [keyDocument()] }));
    await useAccountStore.getState().loadKeys();
    expect(fetcher.mock.calls[0][0]).toBe('/keys');
    expect(useAccountStore.getState().keys.example.status).toBe('valid');
  });

  it('forgets them on signing out, on a lost session and when the account is gone', async () => {
    for (const end of [
      async () => {
        fetcher.mockResolvedValue(answer(204));
        await useAccountStore.getState().signOut();
      },
      async () => useAccountStore.getState().sessionLost(),
      async () => {
        fetcher.mockResolvedValue(answer(204));
        await useAccountStore.getState().confirmDelete();
      },
      async () => {
        fetcher.mockResolvedValue(answer(401, {}, { 'WWW-Authenticate': 'Session' }));
        await useAccountStore.getState().loadKeys();
      },
    ]) {
      signedIn(true);
      useAccountStore.setState({ keys: { example: { provider: 'example', title: 'E', status: 'valid', expires_on: null, rejected: false } } });
      await end();
      expect(useAccountStore.getState().keys).toEqual({});
    }
  });
});
