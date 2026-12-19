// "Remove key" with its question (M5-45 plan §6.1, §6.4), in the pattern of "Remove this layer?": "Cancel" has the focus, Escape and a click
// beside the dialog keep the key. In the form of "Unlock" a button with its text, in the panel "Account" the bin.

import { useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';

import { useAccountStore } from '../accountStore';
import { TrashIcon } from './icons';

export const REMOVE_KEY = 'Remove key';

function RemoveKeyDialog({ host, name, onRemove, onCancel }: { host: Element; name: string; onRemove: () => void; onCancel: () => void }) {
  const cancel = useRef<HTMLButtonElement>(null);
  const remove = useRef<HTMLButtonElement>(null);
  useEffect(() => cancel.current?.focus(), []);
  const onKeyDown = (event: React.KeyboardEvent) => {
    if (event.key === 'Escape') {
      event.preventDefault();
      event.stopPropagation();
      onCancel();
    } else if (event.key === 'Tab') {
      event.preventDefault();
      (document.activeElement === cancel.current ? remove.current : cancel.current)?.focus();
    }
  };
  return createPortal(
    // The question stands over the form of "Unlock": a press on it is no press beside that form.
    <div className="dialog-backdrop over-popover" onClick={onCancel} onPointerDown={(event) => event.stopPropagation()}>
      <div
        className="panel dialog-panel"
        role="alertdialog"
        aria-modal="true"
        aria-labelledby="remove-key-title"
        aria-describedby="remove-key-body"
        onClick={(event) => event.stopPropagation()}
        onKeyDown={onKeyDown}
      >
        <div className="results-head">
          <h2 id="remove-key-title">Remove the key for {name}?</h2>
        </div>
        <div className="dialog-body" id="remove-key-body">
          <p className="hint">Its datasets stay locked until you enter a key again.</p>
        </div>
        <div className="dialog-actions">
          <button type="button" className="btn" ref={cancel} onClick={onCancel}>
            Cancel
          </button>
          <button type="button" className="btn danger" ref={remove} onClick={onRemove}>
            {REMOVE_KEY}
          </button>
        </div>
      </div>
    </div>,
    host,
  );
}

interface Props {
  provider: string;
  // The provider's name in the question.
  name: string;
  // The bin of the panel "Account", or the button with its text in the form.
  icon?: boolean;
  onDone?: (removed: boolean) => void;
}

export default function RemoveKeyButton({ provider, name, icon, onDone }: Props) {
  const removeKey = useAccountStore((s) => s.removeKey);
  const [asking, setAsking] = useState(false);
  const button = useRef<HTMLButtonElement>(null);
  const label = `${REMOVE_KEY} for ${name}`;
  return (
    <>
      {icon ? (
        <button type="button" ref={button} className="icon-btn" data-tip={REMOVE_KEY} aria-label={label} onClick={() => setAsking(true)}>
          <TrashIcon />
        </button>
      ) : (
        <button type="button" ref={button} className="btn catalogue-key-remove" aria-label={label} onClick={() => setAsking(true)}>
          <TrashIcon lead />
          {REMOVE_KEY}
        </button>
      )}
      {asking && (
        <RemoveKeyDialog
          host={button.current?.closest('.app') ?? document.body}
          name={name}
          onCancel={() => setAsking(false)}
          onRemove={() => {
            setAsking(false);
            void removeKey(provider).then((removed) => onDone?.(removed));
          }}
        />
      )}
    </>
  );
}
