// The order in the processing panel across "Sign in" (M6-18 PR 2, plan §2.4): the page leaves for the IdP and loads afresh, so an order
// that is complete is kept in `sessionStorage` with the view of the map, the way a permalink keeps it, and comes back after the return.
// A draft that is not complete yet, or a batch, is not kept: there is no order to keep.

import { onSignIn } from './accountStore';
import { parseView, viewOf } from './permalink';
import { handRangeOnShownBand, orderView, selectionState, useProcessingStore } from './processingStore';
import { readRecipe } from './recipeFile';
import { useAppStore } from './store';

export const DRAFT_KEY = 'earthx.processing.signInDraft';

export function keepDraft(storage: Pick<Storage, 'setItem'> | undefined = globalThis.sessionStorage): void {
  const processing = useProcessingStore.getState();
  const app = useAppStore.getState();
  if (!processing.open || !app.viewportBbox) return;
  const view = orderView(selectionState(app), processing);
  const order = view.runAs === 'one' ? view.built?.order : undefined;
  if (!order) return;
  const range = handRangeOnShownBand(view, processing);
  try {
    storage?.setItem(DRAFT_KEY, JSON.stringify({ order, view: viewOf(app.viewportBbox, app.mapZoom, range, { basemap: app.basemap, projection: app.projection }) }));
  } catch {
    /* storage off or full: the order is lost as before */
  }
}

// After the start of the page, once the datasets are there: the kept order goes back into the panel, once.
export async function takeDraft(storage: Pick<Storage, 'getItem' | 'removeItem'> | undefined = globalThis.sessionStorage): Promise<void> {
  let text: string | null = null;
  try {
    text = storage?.getItem(DRAFT_KEY) ?? null;
    storage?.removeItem(DRAFT_KEY);
  } catch {
    return;
  }
  if (!text) return;
  let kept: Record<string, unknown>;
  try {
    kept = JSON.parse(text) as Record<string, unknown>;
  } catch {
    return;
  }
  const read = readRecipe(JSON.stringify(kept?.order ?? null));
  const view = parseView(kept?.view);
  if (!read.ok || !view) return;
  const app = useAppStore.getState();
  const result = await useProcessingStore.getState().restoreOrder(read.order, view, { converted: read.converted });
  if (!result.ok) return app.setError(`The order of before the sign-in could not be restored: ${result.reason}`);
  for (const input of read.order.inputs) app.ensureDatasetAdded(input.dataset);
  if (result.notes.length > 0) app.setNotice(result.notes.join(' '));
}

onSignIn(() => keepDraft());
