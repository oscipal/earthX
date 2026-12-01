// @vitest-environment jsdom
//
// A4: the vector layer in the interface. Its row in the layer manager ("Vector", no process, no download, with zoom, rename and remove), its
// legend from the style, and the attributes of a clicked feature in the settings bar: a page of 12 rows with arrows and a range, as text only.
// Synthetic layers only.

import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import type { MapLayer } from '../layers';
import { useLegendStore } from '../legendStore';
import { NO_CHOICE } from '../mapLegend';
import { useAppStore } from '../store';
import type { Collection } from '../types';
import { vectorLayer, withVectorStyle } from '../vector';
import { parseVectorStyle } from '../vectorStyle';
import Inspector from './Inspector';
import LayerManager from './LayerManager';

declare global {
  // eslint-disable-next-line no-var
  var IS_REACT_ACT_ENVIRONMENT: boolean;
}

const ENTRY = {
  id: 'land',
  title: 'Land use',
  'earthx:entry': 'listed',
  'earthx:listing': { source_url: 'https://data.example.org/land', publisher: 'Example Office', approved_on: '2026-11-10' },
  'earthx:display': { kind: 'vector', legend: true, bounds: [6, 47, 15, 55], min_zoom: 0, max_zoom: 14 },
} as Collection;
const CLASSES = { version: 1, layer: 'data', geometry: 'polygon', colour: 5, classes: { column: 'art', values: [{ value: 'Wald', colour: 5 }, { value: 'Wiese', colour: 6 }] } };
const PLAIN = { version: 1, layer: 'data', geometry: 'point', colour: 2, classes: null };

const layerWith = (document: unknown): MapLayer => withVectorStyle(vectorLayer(ENTRY, 'V1')!, parseVectorStyle(document)!);

let container: HTMLDivElement;
let root: Root;

beforeEach(() => {
  globalThis.IS_REACT_ACT_ENVIRONMENT = true;
  vi.stubGlobal('fetch', vi.fn(async () => new Response('{}', { status: 404 })));
  container = document.createElement('div');
  document.body.append(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
  vi.unstubAllGlobals();
  useAppStore.setState({ layers: [], resultsAt: 0, featureHit: null, focusMode: false });
  useLegendStore.setState({ choice: NO_CHOICE, folded: false, hidden: {} });
});

const rowOf = () => container.querySelector('.layer-row')!;

describe('the row of a vector layer in the layer manager', () => {
  beforeEach(() => {
    useAppStore.setState({ layers: [layerWith(CLASSES)], resultsAt: 1, datasets: [], dock: 'layers' });
    act(() => root.render(<LayerManager />));
  });

  it('is marked "Vector", with no tooltip explaining it', () => {
    const badges = [...rowOf().querySelectorAll('.lm-name .badge')];
    expect(badges.map((b) => b.textContent)).toEqual(['Vector']);
    expect(badges[0].hasAttribute('data-tip')).toBe(false);
  });

  it('has the places of a map image: eye, rename, opacity, arrows, zoom and remove; process and download stay empty', () => {
    for (const col of ['eye', 'rename', 'opacity', 'up', 'down', 'zoom', 'remove']) expect(rowOf().querySelector(`[data-col="${col}"]`), col).not.toBeNull();
    for (const col of ['process', 'download']) expect(rowOf().querySelector(`[data-col="${col}"]`)!.className, col).toBe('lm-slot');
  });

  it('shows the legend of the style under its row: a row per class, the value as written', () => {
    const legend = rowOf().querySelector('[data-col="legend"]')!;
    expect([...legend.querySelectorAll('li')].map((li) => li.textContent)).toEqual(['Wald', 'Wiese']);
    expect([...legend.querySelectorAll<HTMLElement>('.class-swatch')].map((s) => s.style.background)).toEqual(['var(--data-class-5)', 'var(--data-class-6)']);
    expect(legend.querySelector('.class-swatch')!.getAttribute('data-shape')).toBe('polygon');
  });

  it('has the name of the layer as the one row of a style without classes, and no text beside it', () => {
    act(() => useAppStore.setState({ layers: [layerWith(PLAIN)] }));
    const legend = rowOf().querySelector('[data-col="legend"]')!;
    expect([...legend.querySelectorAll('li')].map((li) => li.textContent)).toEqual(['Land use']);
    expect(legend.querySelector<HTMLElement>('.class-swatch')!.style.background).toBe('var(--data-class-2)');
    expect(legend.querySelector('.class-swatch')!.getAttribute('data-shape')).toBe('point');
    expect(legend.querySelectorAll('p, .hint')).toHaveLength(0);
  });

  it('has no legend before the style has come', () => {
    act(() => useAppStore.setState({ layers: [vectorLayer(ENTRY, 'V1')!] }));
    expect(rowOf().querySelector('[data-col="legend"]')).toBeNull();
  });
});

describe('the attributes in the settings bar', () => {
  const props = (n: number) => Object.fromEntries(Array.from({ length: n }, (_, i) => [`col_${i + 1}`, `value ${i + 1}`]));
  const hit = (properties: Record<string, unknown>) => {
    useAppStore.setState({ layers: [layerWith(CLASSES)], resultsAt: 1 });
    act(() => useAppStore.getState().setFeatureHit({ layerId: 'V1', properties }));
  };
  const bar = () => container.querySelector<HTMLElement>('aside.inspector');
  const names = () => [...bar()!.querySelectorAll('.attr-name')].map((el) => el.textContent);
  const range = () => bar()!.querySelector('.attr-pages .dataset-page-count')!.textContent;
  const arrow = (label: string) => bar()!.querySelector<HTMLButtonElement>(`.attr-pages [aria-label="${label}"]`)!;
  const click = (el: Element) => act(() => el.dispatchEvent(new MouseEvent('click', { bubbles: true })));

  beforeEach(() => {
    act(() => root.render(<Inspector />));
  });

  it('is not there without a hit', () => {
    expect(bar()).toBeNull();
  });

  it('shows the section "Attributes" with the name of the layer, name and value in the order of the properties', () => {
    hit({ zeta: 'Wald', alpha: 12 });
    expect(bar()!.getAttribute('aria-label')).toBe('Feature attributes');
    expect(bar()!.querySelector('.vc-title')!.textContent).toBe('Land use');
    expect([...bar()!.querySelectorAll('.insp-heading')].map((h) => h.textContent)).toEqual(['Attributes']);
    expect(names()).toEqual(['zeta', 'alpha']);
    expect([...bar()!.querySelectorAll('.attr-value')].map((el) => el.textContent)).toEqual(['Wald', '12']);
    expect(range()).toBe('1 / 1');
  });

  it('pages 12 rows at a time with the arrows and the page counter of the guide', () => {
    hit(props(40));
    expect(names()).toHaveLength(12);
    expect(names()[0]).toBe('col_1');
    expect(range()).toBe('1 / 4');
    expect(arrow('Previous page').getAttribute('aria-disabled')).toBe('true');
    click(arrow('Next page'));
    expect(names()[0]).toBe('col_13');
    expect(range()).toBe('2 / 4');
    click(arrow('Next page'));
    click(arrow('Next page'));
    expect(names()).toEqual(['col_37', 'col_38', 'col_39', 'col_40']);
    expect(range()).toBe('4 / 4');
    expect(arrow('Next page').getAttribute('aria-disabled')).toBe('true');
    click(arrow('Next page'));
    expect(range()).toBe('4 / 4');
    click(arrow('Previous page'));
    expect(range()).toBe('3 / 4');
  });

  it('starts at the first page for the next feature', () => {
    hit(props(40));
    click(arrow('Next page'));
    act(() => useAppStore.getState().setFeatureHit({ layerId: 'V1', properties: props(30) }));
    expect(range()).toBe('1 / 3');
  });

  it('shows a value as text, never as markup', () => {
    hit({ note: '<img src=x onerror="alert(1)"><b>bold</b>' });
    const value = bar()!.querySelector('.attr-value')!;
    expect(value.textContent).toBe('<img src=x onerror="alert(1)"><b>bold</b>');
    expect(bar()!.querySelectorAll('.attr-value *, img, b')).toHaveLength(0);
  });

  it('gives the full value as the tooltip of a cut one, and none for an empty value', () => {
    hit({ long: 'x'.repeat(300), empty: null });
    const [long, empty] = [...bar()!.querySelectorAll('.attr-value')];
    expect(long.getAttribute('data-tip')).toBe('x'.repeat(300));
    expect(empty.hasAttribute('data-tip')).toBe(false);
  });

  it('closes with the red x and gives the bar back', () => {
    hit({ a: '1' });
    click(bar()!.querySelector('.close-x')!);
    expect(bar()).toBeNull();
    expect(useAppStore.getState().featureHit).toBeNull();
  });

  it('takes the place of a view that is open and gives it back', () => {
    act(() => useAppStore.setState({ focusMode: true, downloaded: {}, datasets: [] }));
    expect(bar()).not.toBeNull();
    expect(bar()!.getAttribute('aria-label')).toBe('Image settings');
    hit({ a: '1' });
    expect(bar()!.getAttribute('aria-label')).toBe('Feature attributes');
    act(() => useAppStore.getState().setFeatureHit(null));
    expect(bar()!.getAttribute('aria-label')).toBe('Image settings');
  });

  it('fits a window too low for 12 rows: fewer rows on the page, the counter says so, nothing scrolls', () => {
    // jsdom has no layout: the body overflows while more than 7 rows stand in it.
    vi.spyOn(HTMLElement.prototype, 'scrollHeight', 'get').mockImplementation(function (this: HTMLElement) {
      return this.classList.contains('insp-body') ? 100 + 30 * this.querySelectorAll('.attr-rows li').length : 0;
    });
    vi.spyOn(HTMLElement.prototype, 'clientHeight', 'get').mockImplementation(function (this: HTMLElement) {
      return this.classList.contains('insp-body') ? 310 : 0;
    });
    hit(props(40));
    expect(names()).toHaveLength(7);
    expect(range()).toBe('1 / 6');
    vi.restoreAllMocks();
  });
});
