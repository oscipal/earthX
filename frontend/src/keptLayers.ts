// Ties the layers kept across a reload (`layerStore.ts`, M6-39) to the store of the page.

import type { AccountState } from './account';
import { startKeepingLayers } from './layerStore';
import { useAppStore } from './store';

// Only a signed-in account has a key of its own; without accounts (`404`), signed out (`401`) and without an answer (any other status, no
// network) the layers are those of the browser.
export const keepsAccountLayers = (state: AccountState): boolean => state === 'signedIn';

export function keepLayersOfPage(signedIn: boolean): void {
  startKeepingLayers(
    {
      layers: () => useAppStore.getState().layers,
      restore: (layers) => useAppStore.getState().restoreKeptLayers(layers),
      clear: () => useAppStore.getState().clearLayers(),
      subscribe: (listener) => useAppStore.subscribe((s, prev) => {
        if (s.layers !== prev.layers) listener();
      }),
      notify: (text) => useAppStore.setState({ notice: text }),
      mark: (notKept) => useAppStore.setState({ notKeptLayers: notKept }),
    },
    signedIn,
  );
}
