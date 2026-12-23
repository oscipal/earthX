// The account in the page (M6-18 PR 1, plan §2.1–§2.3): its state, the line the panel "Account" shows after a return from the IdP,
// and the question before deleting it. A store of its own next to `store.ts`; it only opens the panel there.

import { create } from 'zustand';

import {
  accountBlock,
  checkPasskeys,
  passkeyIdOf,
  readAccount,
  rememberPasskeys,
  returnTo,
  signInHref,
  takeReturnReason,
  withReturn,
  type AccountAction,
  type AccountProfile,
  type AccountState,
  type ReturnReason,
} from './account';
import { onSessionEnded } from './api';
import { ACCOUNT_SHELF_KEY, clearShelf } from './jobShelf';
import { flushKeptLayers, forgetAccountLayers } from './layerStore';
import { useAppStore } from './store';
import { rememberKeys } from './keyedAccess';
import { deleteKey, putKey, readKeys, type KeyAnswer, type UserKey } from './userKeys';

// The page leaves for the IdP and comes back; tests replace the way out.
export const navigation = { to: (href: string) => window.location.assign(href) };

// What the page keeps before it leaves to sign in (`signInDraft.ts`: the order of the processing panel); set from there, so that this
// store does not import the panel's.
let beforeSignIn: (() => void) | null = null;
export function onSignIn(listener: (() => void) | null): void {
  beforeSignIn = listener;
}

export interface PanelLine {
  text: string;
  error: boolean;
}

// The question of "Delete account" (plan §2.3): asked, waiting for a fresh sign-in, or sent.
export type DeleteStep = 'closed' | 'ask' | 'reauth' | 'busy';

const JSON_HEADERS = { 'Content-Type': 'application/json', Accept: 'application/json' };
// How often a focus of the window asks again; without an answer at all, less often (plan §2.1).
const FOCUS_GAP_MS = 30_000;
const UNKNOWN_GAP_MS = 60_000;

const NO_NEW_PASSKEY = 'No new passkey was saved. Try again; on a phone, finish all steps there before you close the page.';

interface AccountStore {
  state: AccountState;
  profile: AccountProfile | null;
  // Whether the first answer about the account is in; the list of jobs waits for it (plan §2.5).
  settled: boolean;
  // A route answered that the session is gone while the page thought it signed in.
  sessionEnded: boolean;
  line: PanelLine | null;
  deleteStep: DeleteStep;
  deleteError: string | null;
  reauth: string | null;
  askedAt: number;
  // The question of the terms of use (plan §2.7): sent, and what went wrong.
  termsBusy: boolean;
  termsError: string | null;
  // The status of the user's key per provider (M5-45 plan §6.3), never a value of a key; empty while signed out.
  keys: Record<string, UserKey>;
  // Whether `keys` is the answer of `GET /keys` of this session: until then a layer read with a key says nothing of its key.
  keysRead: boolean;

  refresh: () => Promise<void>;
  refreshOnFocus: (now?: number) => void;
  start: () => Promise<void>;
  signIn: () => void;
  signOut: () => Promise<void>;
  follow: (link: string, reason: ReturnReason) => void;
  sessionLost: () => void;
  dismissSessionEnded: () => void;
  clearLine: () => void;
  askDelete: () => void;
  cancelDelete: () => void;
  confirmDelete: () => Promise<void>;
  acceptTerms: () => Promise<void>;
  loadKeys: () => Promise<void>;
  storeKey: (provider: string, title: string, values: Readonly<Record<string, string>>) => Promise<KeyAnswer>;
  removeKey: (provider: string) => Promise<boolean>;
}

function openPanel() {
  const app = useAppStore.getState();
  if (app.dock !== 'account') app.toggleDock('account');
}

// What the panel says after a return (plan §2.3); a passkey that did not arrive is said plainly, never as done (C4).
function lineAfter(reason: ReturnReason, profile: AccountProfile): PanelLine | null {
  if (reason === 'email') return { text: 'Confirm the change with the link sent to the new address. Until then the old address stays.', error: false };
  if (reason === 'passkey-add' || reason === 'passkey-remove') {
    const check = checkPasskeys(reason, profile, window.sessionStorage);
    if (check.kind === 'added') return { text: `Passkey added: ${check.name}`, error: false };
    if (check.kind === 'notAdded') return { text: NO_NEW_PASSKEY, error: true };
    if (check.kind === 'removed') return { text: 'Passkey removed', error: false };
    if (check.kind === 'stillThere') return { text: 'The passkey is still there.', error: true };
    return reason === 'passkey-add' ? { text: 'It is not clear whether a passkey was saved. Check the list below.', error: true } : null;
  }
  return null;
}

export const useAccountStore = create<AccountStore>()((set, get) => ({
  state: 'unknown',
  profile: null,
  settled: false,
  sessionEnded: false,
  line: null,
  deleteStep: 'closed',
  deleteError: null,
  reauth: null,
  askedAt: 0,
  termsBusy: false,
  termsError: null,
  keys: {},
  keysRead: false,

  refresh: async () => {
    set({ askedAt: Date.now() });
    const { state, profile } = await readAccount();
    set({ state, profile, settled: true, ...(state === 'signedIn' ? { sessionEnded: false } : { keys: {}, keysRead: false }) });
  },

  refreshOnFocus: (now = Date.now()) => {
    const { state, askedAt } = get();
    if (state === 'off') return;
    if (now - askedAt < (state === 'unknown' ? UNKNOWN_GAP_MS : FOCUS_GAP_MS)) return;
    void get().refresh();
  },

  start: async () => {
    const reason = takeReturnReason(window.location, window.history);
    await get().refresh();
    const { state, profile } = get();
    if (state === 'signedIn') void get().loadKeys();
    if (!reason || state !== 'signedIn' || !profile) return;
    openPanel();
    if (reason === 'delete') set({ deleteStep: 'ask', deleteError: null, reauth: null });
    else set({ line: lineAfter(reason, profile) });
  },

  signIn: () => {
    beforeSignIn?.();
    flushKeptLayers();
    navigation.to(signInHref(returnTo(window.location)));
  },

  signOut: async () => {
    let res: Response;
    try {
      res = await fetch('/account/logout', { method: 'POST', headers: JSON_HEADERS, body: '{}' });
    } catch {
      set({ line: { text: 'Signing out did not work. Try again.', error: true } });
      return;
    }
    if (!res.ok && res.status !== 401) {
      set({ line: { text: 'Signing out did not work. Try again.', error: true } });
      return;
    }
    // What this browser kept for the account goes with it (M6-14 E7, plan §2.5; its layers, M6-39 J5); the next sign-in fetches the list again.
    clearShelf(ACCOUNT_SHELF_KEY);
    forgetAccountLayers();
    set({ state: 'signedOut', profile: null, line: null, sessionEnded: false, keys: {}, keysRead: false });
  },

  follow: (link, reason) => {
    const { profile } = get();
    if (profile && (reason === 'passkey-add' || reason === 'passkey-remove')) {
      rememberPasskeys(profile, window.sessionStorage, reason === 'passkey-remove' ? passkeyIdOf(link) : null);
    }
    navigation.to(withReturn(link, reason));
  },

  sessionLost: () => {
    if (get().state !== 'signedIn') return;
    set({ state: 'signedOut', profile: null, sessionEnded: true, deleteStep: 'closed', keys: {}, keysRead: false });
  },

  dismissSessionEnded: () => set({ sessionEnded: false }),
  clearLine: () => set({ line: null }),
  askDelete: () => set({ deleteStep: 'ask', deleteError: null, reauth: null }),
  cancelDelete: () => set({ deleteStep: 'closed', deleteError: null, reauth: null }),

  confirmDelete: async () => {
    set({ deleteStep: 'busy', deleteError: null });
    let res: Response;
    try {
      res = await fetch('/account', { method: 'DELETE', headers: JSON_HEADERS, body: '{}' });
    } catch {
      set({ deleteStep: 'ask', deleteError: 'The account could not be deleted. Try again.' });
      return;
    }
    if (res.status === 204 || res.ok) {
      clearShelf(ACCOUNT_SHELF_KEY);
      forgetAccountLayers();
      set({ state: 'signedOut', profile: null, deleteStep: 'closed', line: { text: 'Account deleted.', error: false }, keys: {}, keysRead: false });
      return;
    }
    let body: Record<string, unknown> = {};
    try {
      body = ((await res.json()) ?? {}) as Record<string, unknown>;
    } catch {
      /* no problem document: the status decides */
    }
    if (res.status === 401 && typeof body.reauth === 'string') {
      set({ deleteStep: 'reauth', reauth: body.reauth });
      return;
    }
    if (res.status === 401) {
      set({ state: 'signedOut', profile: null, deleteStep: 'closed', sessionEnded: true });
      return;
    }
    set({ deleteStep: 'ask', deleteError: 'The account could not be deleted. Try again.' });
  },

  acceptTerms: async () => {
    const version = get().profile?.terms?.version;
    if (!version) return;
    set({ termsBusy: true, termsError: null });
    let res: Response | null = null;
    try {
      res = await fetch('/account/terms', { method: 'POST', headers: JSON_HEADERS, body: JSON.stringify({ version }) });
    } catch {
      /* no answer: said below */
    }
    if (res && (res.status === 204 || res.ok || res.status === 404)) {
      // `404`: no terms are asked for any more. Either way the account says afresh what holds.
      await get().refresh();
      set({ termsBusy: false });
      return;
    }
    if (res?.status === 409) {
      await get().refresh();
      set({ termsBusy: false, termsError: 'The terms have changed since this page asked. Read them again.' });
      return;
    }
    if (res?.status === 401) {
      set({ termsBusy: false });
      get().sessionLost();
      return;
    }
    set({ termsBusy: false, termsError: 'Your answer did not arrive. Try again.' });
  },

  loadKeys: async () => {
    const { state, profile } = get();
    if (state !== 'signedIn' || !profile?.keys) return;
    const read = await readKeys();
    if (read.state === 'on') set({ keys: read.keys, keysRead: true });
    else if (read.state === 'signedOut') get().sessionLost();
  },

  storeKey: async (provider, title, values) => {
    const answer = await putKey(provider, title, values);
    if (answer.ok) set({ keys: { ...get().keys, [provider]: answer.key } });
    else if (answer.signedOut) get().sessionLost();
    return answer;
  },

  removeKey: async (provider) => {
    const { ok, signedOut } = await deleteKey(provider);
    if (signedOut) get().sessionLost();
    if (ok) {
      const { [provider]: _gone, ...keys } = get().keys;
      set({ keys });
    }
    return ok;
  },
}));

onSessionEnded(() => useAccountStore.getState().sessionLost());

// Why an action waits for the account (plan §2.4), for the tooltip of its button; `null` without accounts.
export function useAccountBlock(action: AccountAction): string | null {
  return useAccountStore((s) => accountBlock(s.state, s.profile, action));
}

// Which datasets read with a key the map may ask tiles for follows the statuses of `GET /keys` (M5-47 §3.9).
useAccountStore.subscribe((s, prev) => {
  if (s.keys !== prev.keys) rememberKeys(s.keys);
});
