// `?dataset=<id>` (M5-25, plan F3): the link "Open in <name>" of a dataset's own page opens the app with the Data
// catalogue at that dataset's details. The parameter goes from the address once it has been read, like `?permalink=`, so
// that a reload does not open the window again.

import { useAppStore } from './store';

export const DATASET_PARAM = 'dataset';

// The ids the registry allows (`catalog.registry`), nothing else.
const isDatasetId = (value: string | null): value is string => value !== null && /^[a-z0-9][a-z0-9._-]{0,127}$/.test(value);

// The id in `?dataset=…`, or `null` when there is none or it cannot be one.
export function datasetIdIn(search: string): string | null {
  const value = new URLSearchParams(search).get(DATASET_PARAM);
  return isDatasetId(value) ? value : null;
}

// After the datasets are loaded: a known dataset opens in the Data catalogue; an unknown one opens nothing.
export function openDatasetInAddress(): void {
  const url = new URL(window.location.href);
  if (!url.searchParams.has(DATASET_PARAM)) return;
  const id = datasetIdIn(url.search);
  const app = useAppStore.getState();
  if (id !== null && app.datasets.some((d) => d.id === id)) app.showInCatalogue(id);
  url.searchParams.delete(DATASET_PARAM);
  window.history.replaceState(window.history.state, '', url);
}
