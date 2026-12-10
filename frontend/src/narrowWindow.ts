// Whether the window is narrow (under 900 px, the bound of `index.css`), as a hook that follows the window as it changes. Without
// `matchMedia` (the tests) the window is wide.

import { useSyncExternalStore } from 'react';

const QUERY = '(max-width: 899px)';

const query = (): MediaQueryList | null => (typeof window !== 'undefined' && typeof window.matchMedia === 'function' ? window.matchMedia(QUERY) : null);

function subscribe(onChange: () => void): () => void {
  const list = query();
  list?.addEventListener('change', onChange);
  return () => list?.removeEventListener('change', onChange);
}

const narrowNow = (): boolean => query()?.matches ?? false;

export function useNarrowWindow(): boolean {
  return useSyncExternalStore(subscribe, narrowNow, () => false);
}
