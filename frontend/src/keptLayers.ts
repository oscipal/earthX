// Ties the layers kept across a reload (`layerStore.ts`, M6-39) to the store of the page.

import { startKeepingLayers } from './layerStore';
import { useAppStore } from './store';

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
    },
    signedIn,
  );
}
