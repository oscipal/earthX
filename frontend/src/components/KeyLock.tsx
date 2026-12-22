// The lock of a dataset a user unlocks with a key of their own (`adr/0034` §8.3, an exception to "no marks"), with the status of the key
// (M5-45 plan §6.2): open for a key that reads (M5-47 §3.9), closed otherwise. The same lock stands in the Data catalogue and in the row
// of a layer of such a dataset; all locks of a provider follow the one status of `GET /keys`.

import { useAccountStore } from '../accountStore';
import type { KeyProvider } from '../types';
import { keyStatusText } from '../userKeys';
import { LockIcon, LockOpenIcon } from './icons';

export default function KeyLock({ provider }: { provider: KeyProvider }) {
  const key = useAccountStore((s) => s.keys[provider.id]);
  const { text, open, warn } = keyStatusText(provider.title, key);
  return (
    <span className={`catalogue-lock${warn ? ' warn' : ''}`} role="img" aria-label={text} data-tip={text}>
      {open ? <LockOpenIcon size={14} /> : <LockIcon size={14} />}
    </span>
  );
}
