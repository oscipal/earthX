// @vitest-environment jsdom
//
// A13b: what the settings bar shows after a click on a WMS (`docs/plans/anzeige/a13-wms-klick.md` §7.2): the rows of each feature under a head, and for no rows
// the state of the answer in the section "Attributes". The map is not drawn. Synthetic entries only.

import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { mapImageLayer } from '../mapImage';
import { cancelInfoQuestion } from '../mapImageAsk';
import { INFO_MIN_GAP_MS, type InfoAnswer } from '../mapImageInfo';
import { tipOf } from '../fixtures/tips';
import { listedMap } from '../fixtures/mapImageCollections';
import { useAppStore } from '../store';
import Inspector from './Inspector';

vi.mock('./MapView', () => ({ default: () => null }));

declare global {
  // eslint-disable-next-line no-var
  var IS_REACT_ACT_ENVIRONMENT: boolean;
}

const layer = mapImageLayer(listedMap('rivers', { 'earthx:display': { kind: 'map_wms', tier: 'display', info: true, bounds: [10, 50, 11, 51], min_zoom: 0, max_zoom: 16 } }), 'L1')!;
const place = { z: 9, x: 1, y: 2, i: 3, j: 4 };

let container: HTMLDivElement;
let root: Root;

const bar = () => container.querySelector<HTMLElement>('aside.inspector');
const names = () => [...bar()!.querySelectorAll('.attr-name')].map((el) => el.textContent);
const heads = () => [...bar()!.querySelectorAll('.attr-head')].map((el) => el.textContent);
const range = () => bar()!.querySelector('.attr-pages .dataset-page-count')?.textContent;
const click = (el: Element) => act(() => el.dispatchEvent(new MouseEvent('click', { bubbles: true })));
const retryButton = () => [...bar()!.querySelectorAll('button')].find((b) => b.textContent === 'Retry');

function answer(value: InfoAnswer, retryAt: number | null = null) {
  act(() => useAppStore.setState({ layers: [layer], resultsAt: 1, imageHit: { layerId: 'L1', name: 'Map rivers', entryId: 'rivers', place, answer: value, retryAt } }));
}
const feature = (layerName: string | null, n: number, prefix = 'col') => ({ layer: layerName, rows: Array.from({ length: n }, (_, i) => ({ name: `${prefix}_${i + 1}`, value: `value ${i + 1}` })) });

beforeEach(() => {
  globalThis.IS_REACT_ACT_ENVIRONMENT = true;
  vi.stubGlobal('fetch', vi.fn(() => new Promise<Response>(() => undefined)));
  container = document.createElement('div');
  document.body.append(container);
  root = createRoot(container);
  act(() => root.render(<Inspector />));
});

afterEach(() => {
  cancelInfoQuestion();
  act(() => root.unmount());
  container.remove();
  vi.unstubAllGlobals();
  vi.useRealTimers();
  useAppStore.setState({ layers: [], resultsAt: 0, featureHit: null, imageHit: null, imageAsk: null });
});

describe('the attributes of a WMS in the settings bar', () => {
  it('is not there without an answer', () => {
    expect(bar()).toBeNull();
  });

  it('shows the section "Attributes" with the name of the layer, a head for each feature and its rows under it', () => {
    answer({ kind: 'features', features: [{ layer: 'Rivers', rows: [{ name: 'name', value: 'Isar' }, { name: 'length', value: '295' }] }, { layer: null, rows: [{ name: 'gauge', value: 'Munich' }] }] });
    expect(bar()!.getAttribute('aria-label')).toBe('Feature attributes');
    expect(bar()!.querySelector('.vc-title')!.textContent).toBe('Map rivers');
    expect([...bar()!.querySelectorAll('.insp-heading')].map((h) => h.textContent)).toEqual(['Attributes']);
    expect(heads()).toEqual(['Rivers', 'Feature 2']);
    expect(names()).toEqual(['name', 'length', 'gauge']);
    expect([...bar()!.querySelectorAll('.attr-value')].map((el) => el.textContent)).toEqual(['Isar', '295', 'Munich']);
    expect(range()).toBe('1 / 1');
  });

  it('numbers a feature without a layer name by its place: the first is "Feature 1"', () => {
    answer({ kind: 'features', features: [feature(null, 1)] });
    expect(heads()).toEqual(['Feature 1']);
  });

  it('pages the heads and the rows together, 12 lines at a time, a head again where a feature goes on, never a head alone at the end', () => {
    answer({ kind: 'features', features: [feature('First', 14), feature('Second', 14)] });
    expect(bar()!.querySelectorAll('.attr-rows li')).toHaveLength(12);
    expect(range()).toBe('1 / 3');
    click(bar()!.querySelector('.attr-pages [aria-label="Next page"]')!);
    expect(range()).toBe('2 / 3');
    expect(heads()).toEqual(['First', 'Second']);
    expect(bar()!.querySelectorAll('.attr-rows li')).toHaveLength(12);
    click(bar()!.querySelector('.attr-pages [aria-label="Next page"]')!);
    expect(range()).toBe('3 / 3');
    expect(heads()).toEqual(['Second']);
    expect(bar()!.querySelectorAll('.attr-rows li')).toHaveLength(8);
  });

  it('shows a value as text, never as markup, and a link as text', () => {
    answer({ kind: 'features', features: [{ layer: '<b>L</b>', rows: [{ name: 'note', value: '<img src=x onerror="alert(1)">' }, { name: 'web', value: 'https://data.example.org/a' }] }] });
    const values = [...bar()!.querySelectorAll('.attr-value')].map((el) => el.textContent);
    expect(values).toEqual(['<img src=x onerror="alert(1)">', 'https://data.example.org/a']);
    expect(heads()).toEqual(['<b>L</b>']);
    expect(bar()!.querySelectorAll('.attr-rows img, .attr-rows b, .attr-rows a')).toHaveLength(0);
  });

  it('closes with the red x, drops the attributes and gives the bar back', () => {
    answer({ kind: 'features', features: [feature('L', 2)] });
    click(bar()!.querySelector('.close-x')!);
    expect(bar()).toBeNull();
    expect(useAppStore.getState().imageHit).toBeNull();
  });

  it('starts at the first page for the next answer', () => {
    answer({ kind: 'features', features: [feature('First', 30)] });
    click(bar()!.querySelector('.attr-pages [aria-label="Next page"]')!);
    expect(range()).toBe('2 / 3');
    answer({ kind: 'features', features: [feature('Other', 30)] });
    expect(range()).toBe('1 / 3');
  });
});

describe('a WMS that gives no rows', () => {
  it('says so where the source found nothing, and what to do; no "Retry", no pages', () => {
    answer({ kind: 'empty' });
    expect(bar()!.querySelector('.attr-state')!.textContent).toBe('No features at this point — click on something the image shows');
    expect(bar()!.querySelector('.attr-state')!.className).toContain('hint');
    expect(retryButton()).toBeUndefined();
    expect(bar()!.querySelector('.attr-pages')).toBeNull();
    expect(bar()!.querySelector('.vc-title')!.textContent).toBe('Map rivers');
  });

  it('says a refusing source gave no attributes, with "Retry", which asks the same place again', () => {
    answer({ kind: 'refused' });
    const state = bar()!.querySelector('.attr-state')!;
    expect(state.querySelector('.error')!.textContent).toBe('The source gave no attributes');
    expect(state.querySelector('.error')!.getAttribute('role')).toBe('alert');
    expect(retryButton()).toBeDefined();
    expect(retryButton()!.getAttribute('aria-disabled')).toBeNull();
    expect(retryButton()!.querySelector('svg')).not.toBeNull();
    vi.useFakeTimers();
    click(retryButton()!);
    expect(useAppStore.getState().imageAsk).toMatchObject({ layerId: 'L1', place });
    vi.advanceTimersByTime(INFO_MIN_GAP_MS);
    expect(fetch).toHaveBeenCalledWith('/listed/rivers/info/9/1/2/3/4', expect.anything());
  });

  it('says the attributes could not be loaded where the network or the answer failed, with "Retry"', () => {
    answer({ kind: 'unavailable' });
    const state = bar()!.querySelector('.attr-state')!;
    expect(state.querySelector('.error')!.textContent).toBe('Attributes could not be loaded');
    expect(state.querySelector('.error')!.getAttribute('role')).toBe('alert');
    expect(retryButton()).toBeDefined();
    expect(retryButton()!.getAttribute('aria-disabled')).toBeNull();
  });

  it('locks "Retry" of a busy source with the reason until the time it named has passed', () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date('2026-12-03T10:00:00Z'));
    answer({ kind: 'busy', retryAfter: 2 }, Date.now() + 2000);
    expect(bar()!.querySelector('.error')!.textContent).toBe('The source gave no attributes');
    expect(retryButton()!.getAttribute('aria-disabled')).toBe('true');
    expect(tipOf(retryButton())).toBe('The source is busy — try again in a moment');
    click(retryButton()!);
    expect(useAppStore.getState().imageAsk).toBeNull();
    act(() => vi.advanceTimersByTime(2100));
    expect(retryButton()!.getAttribute('aria-disabled')).toBeNull();
    expect(tipOf(retryButton())).toBe('');
    click(retryButton()!);
    expect(useAppStore.getState().imageAsk).not.toBeNull();
  });

  it('says a WMS that is gone is gone, without "Retry"', () => {
    answer({ kind: 'gone' });
    expect(bar()!.querySelector('.attr-state')!.textContent).toBe('This WMS is no longer available');
    expect(bar()!.querySelector('.error')).not.toBeNull();
    expect(retryButton()).toBeUndefined();
  });

  it('shows the state in place of the old rows when the answer changes', () => {
    answer({ kind: 'features', features: [feature('L', 3)] });
    expect(names()).toHaveLength(3);
    answer({ kind: 'empty' });
    expect(bar()!.querySelectorAll('.attr-rows')).toHaveLength(0);
    expect(bar()!.querySelector('.attr-state')).not.toBeNull();
  });

  it('closes with the red x in each state', () => {
    for (const kind of ['empty', 'refused', 'unavailable', 'gone'] as const) {
      answer({ kind });
      click(bar()!.querySelector('.close-x')!);
      expect(bar()).toBeNull();
    }
  });
});
