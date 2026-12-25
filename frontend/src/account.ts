// The account of this browser (M6-18 PR 1, plan §2.1–§2.4; `adr/0043` §5.2). `api` keeps the session in an HttpOnly cookie, so the page
// never holds a token: it only asks `GET /account`, whose answer also says the stage of the platform. `404` means there are no accounts
// (`EARTHX_ACCESS=locked`), and everything stays as it was; `401` means signed out; `200` carries the account.

import { reachedLimit, usageOf, type Usage } from './accountUsage';

export type AccountState = 'off' | 'signedOut' | 'signedIn' | 'unknown';

// Why the page came back from the IdP (plan §2.3): the panel says how it went.
export type ReturnReason = 'email' | 'password' | 'passkey-add' | 'passkey-remove' | 'delete';
const REASONS: readonly ReturnReason[] = ['email', 'password', 'passkey-add', 'passkey-remove', 'delete'];
export const RETURN_PARAM = 'account';

export interface Passkey {
  name: string;
  created: string | null;
  // The link that removes it at the IdP; it carries the ID of the passkey (`delete_credential:<id>`).
  remove: string;
}

export interface AccountLinks {
  change_email: string;
  change_password: string;
  add_passkey: string;
  delete_account: string;
}

// The terms of use the operator asks for (`EARTHX_TERMS_VERSION`, plan §2.7), and whether the account accepted them.
export interface AccountTerms {
  version: string;
  accepted: boolean;
}

export interface AccountProfile {
  role: string;
  email: string | null;
  email_verified: boolean;
  passkeys: Passkey[];
  links: AccountLinks;
  // The quota beside its limits; `null` for an operator or without the queue (plan §2.6).
  usage: Usage | null;
  // `null` while no terms are asked for.
  terms: AccountTerms | null;
  // Whether keys of the user can be stored here (M5-45): the platform has an instance key.
  keys: boolean;
  // The tag the layers and the search kept for the account are bound to (M6-39 PR 2); `null` where the platform gives none.
  browser_tag: string | null;
}

function termsOf(value: unknown): AccountTerms | null {
  if (!value || typeof value !== 'object') return null;
  const v = value as Record<string, unknown>;
  return typeof v.version === 'string' && typeof v.accepted === 'boolean' ? { version: v.version, accepted: v.accepted } : null;
}

export function stateOfStatus(status: number): AccountState {
  if (status === 404) return 'off';
  if (status === 401) return 'signedOut';
  if (status === 200) return 'signedIn';
  return 'unknown';
}

const text = (value: unknown): string | null => (typeof value === 'string' ? value : null);

export function profileOf(body: unknown): AccountProfile | null {
  if (!body || typeof body !== 'object') return null;
  const b = body as Record<string, unknown>;
  const links = (b.links ?? {}) as Record<string, unknown>;
  const change_email = text(links.change_email);
  const change_password = text(links.change_password);
  const add_passkey = text(links.add_passkey);
  const delete_account = text(links.delete_account);
  if (!change_email || !change_password || !add_passkey || !delete_account) return null;
  const passkeys = Array.isArray(b.passkeys)
    ? b.passkeys.flatMap((key: unknown) => {
        const k = (key ?? {}) as Record<string, unknown>;
        const remove = text(k.remove);
        return remove ? [{ name: text(k.name) ?? 'Passkey', created: text(k.created), remove }] : [];
      })
    : [];
  return {
    role: text(b.role) ?? 'user',
    email: text(b.email),
    email_verified: b.email_verified === true,
    passkeys,
    links: { change_email, change_password, add_passkey, delete_account },
    usage: usageOf(b.usage),
    terms: termsOf(b.terms),
    keys: b.keys === true,
    browser_tag: typeof b.browser_tag === 'string' && /^[0-9a-f]{32}$/u.test(b.browser_tag) ? b.browser_tag : null,
  };
}

export async function readAccount(fetcher: typeof fetch = fetch): Promise<{ state: AccountState; profile: AccountProfile | null }> {
  let res: Response;
  try {
    res = await fetcher('/account', { headers: { Accept: 'application/json' }, cache: 'no-store' });
  } catch {
    return { state: 'unknown', profile: null };
  }
  const state = stateOfStatus(res.status);
  if (state !== 'signedIn') return { state, profile: null };
  try {
    const profile = profileOf(await res.json());
    return profile ? { state, profile } : { state: 'unknown', profile: null };
  } catch {
    return { state: 'unknown', profile: null };
  }
}

// A `401` that `api` sends for a missing session; the `401` of the proxy's Basic Auth says `Basic` and ends nothing.
export function endsSession(res: { status: number; headers?: Headers }): boolean {
  return res.status === 401 && /\bsession\b/i.test(res.headers?.get('WWW-Authenticate') ?? '');
}

// --- the way to the IdP and back ------------------------------------------------------------------------------------

// `api` takes a return of at most 512 characters; a longer one would end on the start page anyway.
const RETURN_MAX = 512;

// The page to come back to: path and query of this origin only, never a whole address (plan §8b).
export function returnTo(location: Pick<Location, 'pathname' | 'search'>): string {
  const params = new URLSearchParams(location.search);
  params.delete(RETURN_PARAM);
  const query = params.toString();
  const path = location.pathname.startsWith('/') && !location.pathname.startsWith('//') ? location.pathname : '/';
  const whole = query ? `${path}?${query}` : path;
  return whole.length <= RETURN_MAX ? whole : path.length <= RETURN_MAX ? path : '/';
}

export function signInHref(back: string): string {
  return `${SIGN_IN_PATH}?${new URLSearchParams({ return_to: back })}`;
}

const SIGN_IN_PATH = '/account/login';

// A link of `GET /account` in its path and its query, without a base address. Anything but a path of this site becomes
// the sign-in path, so a link never leads off the site.
function partsOf(link: string): { path: string; params: URLSearchParams } {
  const [rest = ''] = link.split('#', 1);
  const at = rest.indexOf('?');
  const path = at < 0 ? rest : rest.slice(0, at);
  const local = path.startsWith('/') && !path.startsWith('//') && !path.includes('\\');
  return { path: local ? path : SIGN_IN_PATH, params: new URLSearchParams(at < 0 ? '' : rest.slice(at + 1)) };
}

// The links of `GET /account` lead back to `/account`, the JSON; the page sends them back to itself with the reason instead.
export function withReturn(link: string, reason: ReturnReason): string {
  const { path, params } = partsOf(link);
  params.set('return_to', `/?${RETURN_PARAM}=${reason}`);
  return `${path}?${params}`;
}

// Reads the reason of a return and takes it out of the address, so a reload does not repeat it.
export function takeReturnReason(location: Pick<Location, 'pathname' | 'search' | 'hash'>, history: Pick<History, 'replaceState' | 'state'>): ReturnReason | null {
  const params = new URLSearchParams(location.search);
  if (!params.has(RETURN_PARAM)) return null;
  const value = params.get(RETURN_PARAM);
  params.delete(RETURN_PARAM);
  const query = params.toString();
  history.replaceState(history.state, '', `${location.pathname}${query ? `?${query}` : ''}${location.hash}`);
  return REASONS.find((reason) => reason === value) ?? null;
}

// --- passkeys -------------------------------------------------------------------------------------------------------

const PASSKEY_PREFIX = 'delete_credential:';
export const PASSKEYS_KEY = 'earthx.account.passkeys';

export function passkeyIdOf(remove: string): string | null {
  const action = partsOf(remove).params.get('action');
  return action?.startsWith(PASSKEY_PREFIX) ? action.slice(PASSKEY_PREFIX.length) || null : null;
}

const idsOf = (profile: AccountProfile) => profile.passkeys.map((key) => passkeyIdOf(key.remove)).filter((id): id is string => id !== null);

// Before the jump to the IdP: the passkeys there are now, and the one to remove, if any (plan §2.3, C4 of the probe).
export function rememberPasskeys(profile: AccountProfile, storage: Pick<Storage, 'setItem'>, target: string | null = null): void {
  try {
    storage.setItem(PASSKEYS_KEY, JSON.stringify({ ids: idsOf(profile), target }));
  } catch {
    /* a full or closed storage: the check after the return says it cannot tell */
  }
}

export type PasskeyCheck =
  | { kind: 'added'; name: string }
  | { kind: 'notAdded' }
  | { kind: 'removed' }
  | { kind: 'stillThere' }
  | { kind: 'unknown' };

// After the return: what changed against the remembered list. The remembered list is used once.
export function checkPasskeys(reason: 'passkey-add' | 'passkey-remove', profile: AccountProfile, storage: Pick<Storage, 'getItem' | 'removeItem'>): PasskeyCheck {
  let before: { ids: string[]; target: string | null } | null = null;
  try {
    const raw = JSON.parse(storage.getItem(PASSKEYS_KEY) ?? 'null') as unknown;
    if (raw && typeof raw === 'object' && Array.isArray((raw as { ids?: unknown }).ids)) {
      const r = raw as { ids: unknown[]; target?: unknown };
      before = { ids: r.ids.filter((id): id is string => typeof id === 'string'), target: typeof r.target === 'string' ? r.target : null };
    }
    storage.removeItem(PASSKEYS_KEY);
  } catch {
    before = null;
  }
  const now = idsOf(profile);
  if (reason === 'passkey-add') {
    if (!before) return now.length > 0 ? { kind: 'unknown' } : { kind: 'notAdded' };
    const fresh = profile.passkeys.find((key) => {
      const id = passkeyIdOf(key.remove);
      return id !== null && !before.ids.includes(id);
    });
    return fresh ? { kind: 'added', name: fresh.name } : { kind: 'notAdded' };
  }
  if (!before?.target) return { kind: 'unknown' };
  return now.includes(before.target) ? { kind: 'stillThere' } : { kind: 'removed' };
}

// --- what an account allows -----------------------------------------------------------------------------------------

export type AccountAction = 'run' | 'upload' | 'share';

const SIGNED_OUT: Record<AccountAction, string> = {
  run: 'Sign in to run jobs',
  upload: 'Sign in to upload an AOI',
  share: 'Sign in to share a link',
};
// The words of `api` for the same refusals (`processing_route._may_run`, `viewer.TERMS_FIRST`).
export const UNCONFIRMED = 'Confirm your email address to run jobs';
export const TERMS_FIRST = 'Accept the terms of use first';

// Why an action needs the account first (plan §2.4, §2.6, §2.7); `null` without accounts, so nothing changes under `locked`. The order is
// that of `api`: the address, then the terms, then a limit that is reached already.
export function accountBlock(state: AccountState, profile: AccountProfile | null, action: AccountAction): string | null {
  if (state === 'signedOut') return SIGNED_OUT[action];
  if (state !== 'signedIn' || !profile) return null;
  if (action === 'run' && !profile.email_verified) return UNCONFIRMED;
  if (profile.terms && !profile.terms.accepted) return TERMS_FIRST;
  if (action === 'run') return reachedLimit(profile.usage);
  return null;
}
