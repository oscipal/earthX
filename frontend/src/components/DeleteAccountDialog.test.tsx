// @vitest-environment jsdom
//
// M6-18 PR 1 (plan §2.3): the question before "Delete account". "Cancel" has the focus, Escape and a click beside it cancel; after `204` the
// account is gone, a `401` with `reauth` sends to a fresh sign-in and comes back to the same question, an error keeps the account.

import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { profileOf } from '../account';
import { navigation, useAccountStore } from '../accountStore';
import { accountDocument } from '../fixtures/account';
import DeleteAccountDialog, { DELETE_TITLE } from './DeleteAccountDialog';

declare global {
  // eslint-disable-next-line no-var
  var IS_REACT_ACT_ENVIRONMENT: boolean;
}

const INITIAL = useAccountStore.getState();
let container: HTMLDivElement;
let root: Root;
let went: string[];
let fetcher: ReturnType<typeof vi.fn>;

const dialog = () => document.querySelector<HTMLElement>('[role="alertdialog"]');
const button = (text: string) => [...document.querySelectorAll<HTMLButtonElement>('[role="alertdialog"] button')].find((b) => b.textContent === text);

function open() {
  useAccountStore.setState({ state: 'signedIn', profile: profileOf(accountDocument()), deleteStep: 'ask' });
  act(() => root.render(useAccountStore.getState().deleteStep === 'closed' ? null : <DeleteAccountDialog host={container} />));
}

const rerender = () => act(() => root.render(useAccountStore.getState().deleteStep === 'closed' ? null : <DeleteAccountDialog host={container} />));

beforeEach(() => {
  globalThis.IS_REACT_ACT_ENVIRONMENT = true;
  useAccountStore.setState(INITIAL, true);
  container = document.createElement('div');
  document.body.append(container);
  root = createRoot(container);
  went = [];
  vi.spyOn(navigation, 'to').mockImplementation((href: string) => void went.push(href));
  fetcher = vi.fn(async () => new Response(null, { status: 204 }));
  vi.stubGlobal('fetch', fetcher);
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe('the question', () => {
  it('names what goes and gives the focus to "Cancel"', () => {
    open();
    expect(dialog()?.querySelector('h2')?.textContent).toBe(DELETE_TITLE);
    expect(dialog()?.textContent).toContain('Your jobs, results, permalinks and passkeys go for good. This cannot be undone.');
    expect(document.activeElement).toBe(button('Cancel'));
  });

  it('cancels with Escape, with a click beside it and with "Cancel", and sends nothing', () => {
    for (const how of ['escape', 'beside', 'cancel'] as const) {
      open();
      act(() => {
        if (how === 'escape') dialog()!.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
        else if (how === 'beside') (container.querySelector('.dialog-backdrop') as HTMLElement).click();
        else button('Cancel')!.click();
      });
      expect(useAccountStore.getState().deleteStep).toBe('closed');
    }
    expect(fetcher).not.toHaveBeenCalled();
  });

  it('keeps the focus between its two buttons', () => {
    open();
    act(() => dialog()!.dispatchEvent(new KeyboardEvent('keydown', { key: 'Tab', bubbles: true })));
    expect(document.activeElement).toBe(button('Delete account'));
  });
});

describe('the answers of api', () => {
  it('deletes after 204', async () => {
    open();
    await act(async () => button('Delete account')!.click());
    expect(useAccountStore.getState()).toMatchObject({ state: 'signedOut', deleteStep: 'closed' });
  });

  it('asks for a fresh sign-in and comes back to the question', async () => {
    fetcher.mockResolvedValue(new Response(JSON.stringify({ reauth: '/account/login?return_to=/account&fresh=1' }), { status: 401, headers: { 'WWW-Authenticate': 'Session' } }));
    open();
    await act(async () => button('Delete account')!.click());
    rerender();
    expect(dialog()?.textContent).toContain('For safety, sign in once more first.');
    act(() => button('Sign in again')!.click());
    const url = new URL(went[0], 'http://origin.invalid');
    expect([url.pathname, url.searchParams.get('fresh'), url.searchParams.get('return_to')]).toEqual(['/account/login', '1', '/?account=delete']);
  });

  it('shows an error and keeps the account', async () => {
    fetcher.mockResolvedValue(new Response(JSON.stringify({ detail: 'boom' }), { status: 503 }));
    open();
    await act(async () => button('Delete account')!.click());
    rerender();
    expect(dialog()?.querySelector('[role="alert"]')?.textContent).toBe('The account could not be deleted. Try again.');
    expect(useAccountStore.getState().state).toBe('signedIn');
  });
});
