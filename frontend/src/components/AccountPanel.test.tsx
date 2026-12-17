// @vitest-environment jsdom
//
// M6-18 PR 1 (plan §2.3, §2.10): the panel "Account". Signed out one button "Sign in"; signed in the address with "Not confirmed" where it is
// not, the passkeys with a bin each, the export as a link, "Sign out" and "Delete account". No link to the account console of the IdP. The
// symbol of the rail stands below "Settings" and only where there are accounts.

import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { profileOf, type AccountState } from '../account';
import { navigation, useAccountStore } from '../accountStore';
import { accountDocument } from '../fixtures/account';
import { lockedWithoutReason } from '../fixtures/lockedControls';
import { useAppStore } from '../store';
import AccountPanel, { SIGN_IN_TIP } from './AccountPanel';
import AppRail from './AppRail';

declare global {
  // eslint-disable-next-line no-var
  var IS_REACT_ACT_ENVIRONMENT: boolean;
}

const INITIAL = useAccountStore.getState();
let container: HTMLDivElement;
let root: Root;
let went: string[];

function show(state: AccountState, overrides: Record<string, unknown> = {}) {
  useAccountStore.setState({ state, profile: state === 'signedIn' ? profileOf(accountDocument(overrides)) : null, refresh: async () => undefined });
  act(() => root.render(<AccountPanel />));
}

const buttons = () => [...container.querySelectorAll('button, a')].map((b) => b.textContent?.trim());

beforeEach(() => {
  globalThis.IS_REACT_ACT_ENVIRONMENT = true;
  useAccountStore.setState(INITIAL, true);
  useAppStore.setState({ dock: 'account' });
  container = document.createElement('div');
  container.className = 'app';
  document.body.append(container);
  root = createRoot(container);
  went = [];
  vi.spyOn(navigation, 'to').mockImplementation((href: string) => void went.push(href));
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
  vi.restoreAllMocks();
});

describe('signed out', () => {
  it('shows one button "Sign in" that leaves for the sign-in page with the page as the return', () => {
    show('signedOut');
    expect(container.querySelector('h2')?.textContent).toBe('Account');
    expect(buttons()).toEqual(['Sign in']);
    const signIn = container.querySelector<HTMLButtonElement>('.account-sign-in')!;
    expect(signIn.dataset.tip).toBe(SIGN_IN_TIP);
    act(() => signIn.click());
    expect(went).toEqual(['/account/login?return_to=%2F']);
  });
});

describe('signed in', () => {
  it('has the sections and the words of the plan, with nothing locked without a reason', () => {
    show('signedIn');
    expect([...container.querySelectorAll('h3')].map((h) => h.textContent)).toEqual(['Email', 'Passkeys', 'Your data']);
    expect(buttons()).toEqual(['Change email', 'Change password', '', 'Add passkey', 'Export my data', 'Sign out', 'Delete account']);
    expect(container.querySelector('.account-address')?.textContent).toBe('someone@example.invalid');
    expect(container.querySelector('.badge')).toBeNull();
    expect(lockedWithoutReason(container)).toEqual([]);
  });

  it('marks an address that is not confirmed', () => {
    show('signedIn', { email_verified: false });
    expect(container.querySelector('.badge')?.textContent).toBe('Not confirmed');
  });

  it('lists each passkey with its date and a bin that names it, and says when there is none', () => {
    show('signedIn');
    const row = container.querySelector('.account-passkey')!;
    expect(row.querySelector('.account-passkey-name')?.textContent).toBe('Laptop');
    expect(row.querySelector('.account-passkey-date')?.textContent).toMatch(/^2 Dec(?: 2026)?, \d\d:\d\d$/u);
    const bin = row.querySelector<HTMLButtonElement>('button')!;
    expect([bin.getAttribute('aria-label'), bin.dataset.tip]).toEqual(['Remove passkey Laptop', 'Remove passkey']);
    act(() => bin.click());
    const url = new URL(went[0], 'http://origin.invalid');
    expect([url.pathname, url.searchParams.get('action'), url.searchParams.get('return_to')]).toEqual(['/account/login', 'delete_credential:key-1', '/?account=passkey-remove']);
    show('signedIn', { passkeys: [] });
    expect(container.textContent).toContain('No passkeys yet');
  });

  it('sends each change to the IdP with the page as the return', () => {
    show('signedIn');
    const click = (text: string) => act(() => [...container.querySelectorAll<HTMLButtonElement>('button')].find((b) => b.textContent?.trim() === text)!.click());
    click('Change email');
    click('Change password');
    click('Add passkey');
    expect(went.map((href) => new URL(href, 'http://origin.invalid').searchParams.get('return_to'))).toEqual(['/?account=email', '/?account=password', '/?account=passkey-add']);
    expect(went.map((href) => new URL(href, 'http://origin.invalid').searchParams.get('action'))).toEqual(['UPDATE_EMAIL', 'UPDATE_PASSWORD', 'webauthn-register-passwordless']);
  });

  it('exports with a link that downloads account.json and links nothing of the IdP', () => {
    show('signedIn');
    const link = container.querySelector<HTMLAnchorElement>('a')!;
    expect([link.getAttribute('href'), link.getAttribute('download')]).toEqual(['/account/export', 'account.json']);
    expect(container.innerHTML).not.toMatch(/\/auth\//u);
  });

  it('shows the line of a return as an error that stays, and drops it when the panel closes', () => {
    show('signedIn');
    act(() => useAccountStore.setState({ line: { text: 'No new passkey was saved.', error: true } }));
    expect(container.querySelector('[role="alert"]')?.textContent).toBe('No new passkey was saved.');
    act(() => useAppStore.setState({ dock: null }));
    expect(useAccountStore.getState().line).toBeNull();
  });

  it('asks before deleting the account', () => {
    show('signedIn');
    act(() => [...container.querySelectorAll<HTMLButtonElement>('button')].find((b) => b.textContent === 'Delete account')!.click());
    expect(document.querySelector('[role="alertdialog"] h2')?.textContent).toBe('Delete this account?');
  });
});

describe('the symbol in the rail (F3, Otto 17.12.2026)', () => {
  const labels = () => [...container.querySelectorAll('.rail-btn')].map((b) => b.getAttribute('aria-label'));

  it('is missing without accounts and while the stage is not known', () => {
    for (const state of ['off', 'unknown'] as const) {
      useAccountStore.setState({ state });
      act(() => root.render(<AppRail />));
      expect(labels()).not.toContain('Account');
    }
  });

  it('stands below "Settings", the last symbol, signed in and signed out', () => {
    for (const state of ['signedIn', 'signedOut'] as const) {
      useAccountStore.setState({ state });
      act(() => root.render(<AppRail />));
      expect(labels().slice(-2)).toEqual(['Settings', 'Account']);
      expect(container.querySelector('#rail-account')?.getAttribute('aria-controls')).toBe('dock-account');
    }
  });
});
