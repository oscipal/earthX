// @vitest-environment jsdom
// The order of the processing panel across "Sign in" (M6-18 PR 2, plan §2.4): kept when it is complete, back once after the return,
// nothing from a value that cannot be read.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { navigation, useAccountStore } from './accountStore';
import type { Order } from './processing';
import { useProcessingStore } from './processingStore';
import { DRAFT_KEY, keepDraft, takeDraft } from './signInDraft';
import { useAppStore } from './store';

const ORDER: Order = {
  recipe_version: 2,
  inputs: [{ name: 'input', dataset: 'sentinel-2-l2a', groups: [['S2B_A']] }],
  aoi: { type: 'Polygon', coordinates: [[[9.01, 47.01], [9.02, 47.01], [9.02, 47.02], [9.01, 47.02], [9.01, 47.01]]] },
  steps: [{ op: 'band_math', op_version: 2, params: { expression: '(nir - red) / (nir + red)', name: 'NDVI' } }],
  output: { kind: 'raster', format: 'cog', dtype: 'float32', bands: ['NDVI'] },
};
const VIEW = { center: [11, 47], zoom: 9, range: null };

let built: { runAs: string; built: { order: Order } | null };

vi.mock('./processingStore', async (importOriginal) => {
  const actual = await importOriginal<typeof import('./processingStore')>();
  return { ...actual, orderView: () => built, handRangeOnShownBand: () => null };
});

const INITIAL_APP = useAppStore.getState();
const INITIAL_PROCESSING = useProcessingStore.getState();

beforeEach(() => {
  sessionStorage.clear();
  built = { runAs: 'one', built: { order: ORDER } };
  useAppStore.setState({ viewportBbox: [10, 46, 12, 48], mapZoom: 9 });
  useProcessingStore.setState({ open: true });
});

afterEach(() => {
  useAppStore.setState(INITIAL_APP, true);
  useProcessingStore.setState(INITIAL_PROCESSING, true);
  vi.restoreAllMocks();
});

const keptValue = () => JSON.parse(sessionStorage.getItem(DRAFT_KEY)!);

describe('keeping the order before the sign-in', () => {
  it('keeps a complete order with the view of the map', () => {
    keepDraft();
    expect(keptValue()).toMatchObject({ order: ORDER, view: { zoom: 9, range: null } });
  });

  it.each([
    ['the panel is closed', () => useProcessingStore.setState({ open: false })],
    ['the order is not complete', () => (built = { runAs: 'one', built: null })],
    ['the panel makes a batch', () => (built = { runAs: 'many', built: { order: ORDER } })],
  ])('keeps nothing when %s', (_what, arrange) => {
    arrange();
    keepDraft();
    expect(sessionStorage.getItem(DRAFT_KEY)).toBeNull();
  });

  it('is asked by "Sign in" before the page leaves', () => {
    const went: string[] = [];
    vi.spyOn(navigation, 'to').mockImplementation(() => {
      went.push(sessionStorage.getItem(DRAFT_KEY) ? 'kept' : 'lost');
    });
    useAccountStore.getState().signIn();
    expect(went).toEqual(['kept']);
  });

  it('says nothing when the browser keeps nothing', () => {
    expect(() =>
      keepDraft({
        setItem: () => {
          throw new Error('full');
        },
      }),
    ).not.toThrow();
  });
});

describe('the order after the return', () => {
  it('goes back into the panel once, with its datasets in the list', async () => {
    const restoreOrder = vi.fn(async () => ({ ok: true as const, notes: [] }));
    useProcessingStore.setState({ restoreOrder });
    const ensureDatasetAdded = vi.fn();
    useAppStore.setState({ ensureDatasetAdded });
    sessionStorage.setItem(DRAFT_KEY, JSON.stringify({ order: ORDER, view: VIEW }));
    await takeDraft();
    await takeDraft();
    expect(restoreOrder).toHaveBeenCalledTimes(1);
    const [order, view] = restoreOrder.mock.calls[0] as unknown as [Order, { zoom: number }];
    expect([order.steps, view.zoom]).toEqual([ORDER.steps, 9]);
    expect(ensureDatasetAdded).toHaveBeenCalledWith('sentinel-2-l2a');
    expect(sessionStorage.getItem(DRAFT_KEY)).toBeNull();
  });

  it.each([
    ['no JSON', '{'],
    ['no order', JSON.stringify({ view: VIEW })],
    ['a view it cannot read', JSON.stringify({ order: ORDER, view: { center: 'here' } })],
    ['an order it cannot read', JSON.stringify({ order: { steps: 'all' }, view: VIEW })],
  ])('restores nothing from %s, and drops it', async (_what, value) => {
    const restoreOrder = vi.fn();
    useProcessingStore.setState({ restoreOrder });
    sessionStorage.setItem(DRAFT_KEY, value);
    await takeDraft();
    expect(restoreOrder).not.toHaveBeenCalled();
    expect(sessionStorage.getItem(DRAFT_KEY)).toBeNull();
  });

  it('says so when the order cannot be taken up any more', async () => {
    useProcessingStore.setState({ restoreOrder: vi.fn(async () => ({ ok: false as const, reason: 'The dataset is gone.' })) });
    sessionStorage.setItem(DRAFT_KEY, JSON.stringify({ order: ORDER, view: VIEW }));
    await takeDraft();
    expect(useAppStore.getState().error).toBe('The order of before the sign-in could not be restored: The dataset is gone.');
  });
});
