// The question of the terms of use after a sign-in (M6-18 PR 2, plan §2.7; `adr/0043` T4): asked while the operator names a version
// (`EARTHX_TERMS_VERSION`) the account has not accepted. It does not close by itself, neither by Escape nor by a click beside it: the way
// out is "Accept" or "Sign out". The terms themselves are a page of their own (`/terms`, M6-12 part B); nothing of their text is here.

import { useEffect, useRef } from 'react';
import { createPortal } from 'react-dom';

import { useAccountStore } from '../accountStore';

export const TERMS_TITLE = 'Terms of use';
export const TERMS_PATH = '/terms';

export default function TermsDialog({ host }: { host: Element }) {
  const busy = useAccountStore((s) => s.termsBusy);
  const error = useAccountStore((s) => s.termsError);
  const { acceptTerms, signOut } = useAccountStore.getState();
  const read = useRef<HTMLAnchorElement>(null);
  const leave = useRef<HTMLButtonElement>(null);
  const accept = useRef<HTMLButtonElement>(null);
  useEffect(() => read.current?.focus(), []);

  // The focus stays in the dialog; Escape is not read, so it closes nothing (Leitfaden §5).
  const onKeyDown = (event: React.KeyboardEvent) => {
    if (event.key === 'Tab') {
      event.preventDefault();
      const order = [read.current, leave.current, accept.current].filter((el): el is HTMLAnchorElement | HTMLButtonElement => !!el);
      const at = order.indexOf(document.activeElement as HTMLAnchorElement | HTMLButtonElement);
      order[(at + (event.shiftKey ? order.length - 1 : 1)) % order.length]?.focus();
    }
  };

  return createPortal(
    <div className="dialog-backdrop">
      <div
        className="panel dialog-panel terms-dialog"
        role="alertdialog"
        aria-modal="true"
        aria-labelledby="terms-title"
        aria-describedby="terms-body"
        onKeyDown={onKeyDown}
      >
        <div className="results-head">
          <h2 id="terms-title">{TERMS_TITLE}</h2>
        </div>
        <div className="dialog-body" id="terms-body">
          <p>To use your account, accept the terms of use.</p>
          <p>
            <a ref={read} className="terms-read" href={TERMS_PATH} target="_blank" rel="noopener noreferrer">
              Read the terms
            </a>
          </p>
          {error && (
            <p className="error" role="alert">
              {error}
            </p>
          )}
        </div>
        <div className="dialog-actions">
          <button type="button" className="btn" ref={leave} onClick={() => void signOut()} disabled={busy}>
            Sign out
          </button>
          <button type="button" className="btn primary" ref={accept} onClick={() => void acceptTerms()} disabled={busy}>
            Accept
          </button>
        </div>
      </div>
    </div>,
    host,
  );
}
