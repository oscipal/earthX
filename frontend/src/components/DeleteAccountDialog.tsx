// The question before "Delete account" (M6-18 PR 1, plan §2.3), in the pattern of "Remove this layer?": "Cancel" has the focus, Escape and a
// click beside the dialog cancel. `api` deletes only after a sign-in of the last 10 minutes; otherwise the dialog sends the user to sign in once
// more, and the page asks the same question again after the return.

import { useEffect, useRef } from 'react';
import { createPortal } from 'react-dom';

import { useAccountStore } from '../accountStore';

export const DELETE_TITLE = 'Delete this account?';

export default function DeleteAccountDialog({ host }: { host: Element }) {
  const step = useAccountStore((s) => s.deleteStep);
  const error = useAccountStore((s) => s.deleteError);
  const reauth = useAccountStore((s) => s.reauth);
  const { cancelDelete, confirmDelete, follow } = useAccountStore.getState();
  const cancel = useRef<HTMLButtonElement>(null);
  const action = useRef<HTMLButtonElement>(null);
  useEffect(() => cancel.current?.focus(), [step]);

  const busy = step === 'busy';
  const onKeyDown = (event: React.KeyboardEvent) => {
    if (event.key === 'Escape') {
      event.preventDefault();
      event.stopPropagation();
      if (!busy) cancelDelete();
    } else if (event.key === 'Tab') {
      event.preventDefault();
      (document.activeElement === cancel.current ? action.current : cancel.current)?.focus();
    }
  };

  return createPortal(
    <div className="dialog-backdrop" onClick={() => !busy && cancelDelete()}>
      <div
        className="panel dialog-panel"
        role="alertdialog"
        aria-modal="true"
        aria-labelledby="delete-account-title"
        aria-describedby="delete-account-body"
        onClick={(event) => event.stopPropagation()}
        onKeyDown={onKeyDown}
      >
        <div className="results-head">
          <h2 id="delete-account-title">{DELETE_TITLE}</h2>
        </div>
        <div className="dialog-body" id="delete-account-body">
          <p>Your jobs, results, permalinks and passkeys go for good. This cannot be undone.</p>
          {step === 'reauth' && <p className="hint warn">For safety, sign in once more first.</p>}
          {error && (
            <p className="error" role="alert">
              {error}
            </p>
          )}
        </div>
        <div className="dialog-actions">
          <button type="button" className="btn" ref={cancel} onClick={cancelDelete} disabled={busy}>
            Cancel
          </button>
          {step === 'reauth' && reauth ? (
            <button type="button" className="btn primary" ref={action} onClick={() => follow(reauth, 'delete')}>
              Sign in again
            </button>
          ) : (
            <button type="button" className="btn danger" ref={action} onClick={() => void confirmDelete()} disabled={busy}>
              Delete account
            </button>
          )}
        </div>
      </div>
    </div>,
    host,
  );
}
