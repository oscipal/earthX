// Ties the layers and the search kept across a reload (`layerStore.ts`, M6-39) to the store of the page.

import type { AccountState } from './account';
import * as api from './api';
import type { MapLayer } from './layers';
import { startKeepingLayers, type StoredEntry } from './layerStore';
import { jobListComplete, jobListReady, useProcessingStore } from './processingStore';
import { quicklookOverlays, useAppStore } from './store';
import type { StacItem } from './types';

// Only a signed-in account has a key of its own; without accounts (`404`), signed out (`401`) and without an answer (any other status, no
// network) the layers are those of the browser.
export const keepsAccountLayers = (state: AccountState): boolean => state === 'signedIn';

// The scenes a layer of quicklooks is built again from (J9), at most so many.
const REBUILD_SCENES_MAX = 100;

const entryIdOf = (layer: MapLayer): string | null => layer.mapImage?.entryId ?? layer.vector?.entryId ?? layer.listedRaster?.entryId ?? null;

// A layer of quicklooks with its images from the scenes as the catalog has them now; `null` where none comes back.
async function rebuilt(layer: MapLayer): Promise<MapLayer | null> {
  const dataset = useAppStore.getState().datasets.find((d) => d.id === layer.restore.datasetId);
  if (!dataset?.viewable) return null;
  const answers = await Promise.allSettled(layer.restore.itemIds.slice(0, REBUILD_SCENES_MAX).map((id) => api.fetchItem(dataset.id, id)));
  const items = answers.flatMap((a): StacItem[] => (a.status === 'fulfilled' && a.value ? [a.value] : []));
  const overlays = quicklookOverlays(items, dataset);
  return overlays.length > 0 ? { ...layer, overlays } : null;
}

// What of the kept layers can come back (plan §5): a layer of a dataset the catalog no longer lists goes (J7), as does a listed entry it
// answers `404` or `410` for, and a result of a job the list of jobs does not know (J8); a layer of quicklooks is built again (J9).
// Where the catalog or the list says nothing (no answer), the layer stays.
export async function checkKeptLayers(entries: StoredEntry[]): Promise<{ entries: StoredEntry[]; dropped: number }> {
  await jobListReady();
  const datasets = useAppStore.getState().datasets;
  const jobs = new Set(useProcessingStore.getState().jobs.map((j) => j.jobID));
  const complete = jobListComplete();
  const listed = [...new Set(entries.flatMap((e) => entryIdOf(e.layer) ?? []))];
  const states = new Map(await Promise.all(listed.map(async (id) => [id, await api.entryState(id)] as const)));
  const kept = await Promise.all(
    entries.map(async (entry): Promise<StoredEntry | null> => {
      const l = entry.layer;
      if (l.derived === 'result') return !complete || (l.result !== undefined && jobs.has(l.result.jobID)) ? entry : null;
      const entryId = entryIdOf(l);
      if (entryId !== null) return states.get(entryId) === 'gone' ? null : entry;
      const datasetId = l.restore.datasetId;
      if (l.derived === undefined && datasetId && datasets.length > 0 && !datasets.some((d) => d.id === datasetId)) return null;
      if (!entry.rebuild) return entry;
      const layer = await rebuilt(l);
      return layer ? { ...entry, layer } : null;
    }),
  );
  const out = kept.filter((e): e is StoredEntry => e !== null);
  return { entries: out, dropped: entries.length - out.length };
}

export function keepLayersOfPage(signedIn: boolean, owner: string | null = null): Promise<void> {
  return startKeepingLayers(
    {
      layers: () => useAppStore.getState().layers,
      restore: (layers) => useAppStore.getState().restoreKeptLayers(layers),
      clear: () => {
        useAppStore.getState().clearLayers();
        // The AOI and the search of the account go with its layers ("Sign out").
        useAppStore.getState().clearSearchResults();
        useAppStore.setState({ aoi: null });
      },
      subscribe: (listener) =>
        useAppStore.subscribe((s, prev) => {
          if (s.layers !== prev.layers || s.aoi !== prev.aoi || s.lastSearch !== prev.lastSearch) listener();
        }),
      notify: (text) => useAppStore.setState({ notice: text }),
      mark: (notKept) => useAppStore.setState({ notKeptLayers: notKept }),
      search: () => {
        const { aoi, lastSearch } = useAppStore.getState();
        return { aoi, last: lastSearch };
      },
      restoreSearch: (kept) => useAppStore.getState().restoreKeptSearch(kept),
      check: checkKeptLayers,
    },
    signedIn,
    undefined,
    undefined,
    owner,
  );
}
