// The panel "Account" of the rail (M6-18 PR 1, plan §2.3): signed out a button "Sign in"; signed in the address, the passkeys, the export of
// the own data, "Sign out" and "Delete account". It opens beside the rail like "Settings", with a head and no x. Every change of the address,
// the password or a passkey happens at the IdP: the panel follows the links of `GET /account` and comes back with a line that says how it went.
// The account console of the IdP is not linked (`adr/0043` A7).

import { useEffect, useRef, type ReactNode } from 'react';

import { useAccountStore } from '../accountStore';
import { usageRows, type Usage } from '../accountUsage';
import { formatMoment } from '../numberFormat';
import { useAppStore } from '../store';
import { expiresText, keyStatusText, type UserKey } from '../userKeys';
import Badge from './Badge';
import DeleteAccountDialog from './DeleteAccountDialog';
import RemoveKeyButton from './RemoveKeyButton';
import TermsDialog from './TermsDialog';
import { PlusIcon, TrashIcon } from './icons';
import Tip from './Tip';

export const ACCOUNT_LABEL = 'Account';
export const SIGN_IN_TIP = 'Sign in, or create an account on the sign-in page';

function Section({ label, children }: { label: string; children: ReactNode }) {
  return (
    <section className="settings-section" aria-label={label}>
      <h3 className="settings-heading">{label}</h3>
      {children}
    </section>
  );
}

// The quota beside its limits (plan §2.6): one row with a bar per count; an operator has none.
function UsageSection({ usage, operator }: { usage: Usage | null; operator: boolean }) {
  if (!usage) return operator ? <p className="hint">No limits (operator)</p> : null;
  return (
    <ul className="account-usage">
      {usageRows(usage).map((row) => (
        <li key={row.text} className="account-usage-row">
          <span className="account-usage-label">{row.label}</span>
          <span className="account-usage-text">
            {row.text}
            {row.tip && <Tip text={row.tip} />}
          </span>
          <progress className={`account-usage-bar${row.full ? ' full' : ''}`} max={1} value={row.share} aria-hidden="true" />
        </li>
      ))}
    </ul>
  );
}

// The stored keys (M5-45 plan §6.4): a row per provider with its status and the bin; no field to enter one, that is at the dataset.
function KeysSection({ keys }: { keys: UserKey[] }) {
  return (
    <ul className="account-keys">
      {keys.map((key) => (
        <li key={key.provider} className="account-key">
          <span className="account-key-name" data-tip={key.title} data-tip-cut="">
            {key.title}
          </span>
          <span className={`hint account-key-status${keyStatusText(key.title, key).warn ? ' warn' : ''}`}>
            {keyStatusText(key.title, key).text}
            {key.expires_on && ` · ${expiresText(key.expires_on)}`}
          </span>
          <RemoveKeyButton provider={key.provider} name={key.title} icon />
        </li>
      ))}
    </ul>
  );
}

export default function AccountPanel() {
  const state = useAccountStore((s) => s.state);
  const profile = useAccountStore((s) => s.profile);
  const line = useAccountStore((s) => s.line);
  const deleteStep = useAccountStore((s) => s.deleteStep);
  // The terms of use asked for and not accepted yet (plan §2.7): the dialog stands over the page, the panel open or not.
  const termsAsked = useAccountStore((s) => s.state === 'signedIn' && s.profile?.terms?.accepted === false);
  const keys = useAccountStore((s) => s.keys);
  const stored = Object.values(keys).filter((key) => key.status !== 'none');
  const { signIn, signOut, follow, askDelete, clearLine, refresh, loadKeys } = useAccountStore.getState();
  const open = useAppStore((s) => s.dock === 'account');
  const deleteButton = useRef<HTMLButtonElement>(null);

  // Asked again when the panel opens; its line goes when it closes.
  useEffect(() => {
    if (open) void refresh().then(loadKeys);
    else clearLine();
  }, [open, refresh, clearLine, loadKeys]);

  const lineView = line && (
    <p className={line.error ? 'error' : 'hint'} role={line.error ? 'alert' : 'status'}>
      {line.text}
    </p>
  );

  return (
    <div className="panel dock-panel account-panel" role="region" aria-label={ACCOUNT_LABEL}>
      <div className="results-head">
        <h2>{ACCOUNT_LABEL}</h2>
      </div>
      <div className="settings-body">
        {lineView}
        {state !== 'signedIn' || !profile ? (
          <button type="button" className="btn primary account-sign-in" data-tip-level="advanced" data-tip={SIGN_IN_TIP} onClick={signIn}>
            Sign in
          </button>
        ) : (
          <>
            <Section label="Email">
              <div className="account-email">
                <span className="account-address" data-tip={profile.email ?? ''} data-tip-cut="">
                  {profile.email ?? 'No address'}
                </span>
                {!profile.email_verified && <Badge tip="Confirm it with the link sent to this address">Not confirmed</Badge>}
              </div>
              <div className="account-actions">
                <button type="button" className="btn" onClick={() => follow(profile.links.change_email, 'email')}>
                  Change email
                </button>
                <button type="button" className="btn" onClick={() => follow(profile.links.change_password, 'password')}>
                  Change password
                </button>
              </div>
            </Section>
            <Section label="Passkeys">
              {profile.passkeys.length === 0 ? (
                <p className="hint">No passkeys yet</p>
              ) : (
                <ul className="account-passkeys">
                  {profile.passkeys.map((key) => (
                    <li key={key.remove} className="account-passkey">
                      <span className="account-passkey-name" data-tip={key.name} data-tip-cut="">
                        {key.name}
                      </span>
                      {key.created && <span className="hint account-passkey-date">{formatMoment(key.created)}</span>}
                      <button
                        type="button"
                        className="icon-btn"
                        data-tip="Remove passkey"
                        aria-label={`Remove passkey ${key.name}`}
                        onClick={() => follow(key.remove, 'passkey-remove')}
                      >
                        <TrashIcon />
                      </button>
                    </li>
                  ))}
                </ul>
              )}
              <div className="account-actions">
                <button type="button" className="btn" onClick={() => follow(profile.links.add_passkey, 'passkey-add')}>
                  <PlusIcon lead />
                  Add passkey
                </button>
              </div>
            </Section>
            {(profile.usage || profile.role === 'operator') && (
              <Section label="Usage">
                <UsageSection usage={profile.usage} operator={profile.role === 'operator'} />
              </Section>
            )}
            {stored.length > 0 && (
              <Section label="Keys">
                <KeysSection keys={stored} />
              </Section>
            )}
            <Section label="Your data">
              <div className="account-actions">
                <a className="btn" href="/account/export" download="account.json">
                  Export my data
                </a>
              </div>
            </Section>
            <div className="account-end">
              <button type="button" className="btn" onClick={() => void signOut()}>
                Sign out
              </button>
              <button type="button" ref={deleteButton} className="btn danger" onClick={askDelete}>
                Delete account
              </button>
            </div>
          </>
        )}
      </div>
      {deleteStep !== 'closed' && <DeleteAccountDialog host={deleteButton.current?.closest('.app') ?? document.body} />}
      {termsAsked && deleteStep === 'closed' && <TermsDialog host={document.querySelector('.app') ?? document.body} />}
    </div>
  );
}
