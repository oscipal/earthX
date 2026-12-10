// @vitest-environment jsdom
//
// Otto, 27.10.2026 (zu #211): a band that was moved stays at its place on the screen, whether other bands appear,
// disappear or change their height; a band that was not moved stands at the bottom edge as before, and every band stays
// completely inside the window. Since UI-03a (2.11.2026) the view and the settings of a result are no bands any more: they stand
// in the settings bar at the right edge, at a fixed place; the block of the selection bar and the timeline is the one band left.
//
// jsdom has no layout. The tests give the bottom stack (`.overlay.bottom`) the one the style sheet describes: a column
// that grows upwards from 20 px above the bottom edge of the window, a gap of 10 px, items centred, a left edge that
// stays where it is when the dock opens (NM4-66), and the heights of the kinds of band. The place of a band on the screen is then
// where this layout puts it, shifted by the `transform` and the `margin-top` the band sets on itself, so the tests ask
// for the position, not for how a band gets there. They run against the earlier ways of keeping a band's shift
// (per component, per band) and fail on the position.

import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import App from './App';
import { useBandPositions } from './bandPositions';
import { datasetsFrom } from './datasets';
import CSS from './index.css?raw';
import { bboxToPolygon } from './geoUtils';
import { resetJobs, useProcessingStore } from './processingStore';
import { useAppStore } from './store';
import type { Collection, StacItem } from './types';

vi.mock('./components/MapView', () => ({ default: () => null }));

declare global {
  // eslint-disable-next-line no-var
  var IS_REACT_ACT_ENVIRONMENT: boolean;
}

const DATASET = 'optical';
const AOI = bboxToPolygon([10.1, 50.1, 10.2, 50.2]);
const COLLECTION = {
  id: DATASET,
  title: 'Optical imagery',
  'earthx:format': 'cog',
  'earthx:capabilities': { roi: true, time_range: true, band_math: true, interpolation: true },
  'earthx:default_render': { title: 'True colour', assets: ['visual'], rescale: [[0, 3000]], colormap_name: null, expression: null, resampling: 'nearest' },
  'earthx:viewer': { group_by: ['datetime'], min_zoom: 8, max_zoom: 14, browse: 'quicklook', quicklook_nodata_max: null, results_group_by: ['datetime'], overview: 'pyramid' as const, overview_resampling: 'average' as const, overview_substitute: null },
} as unknown as Collection;

const scene = (id: string, day: string): StacItem => {
  const bbox: [number, number, number, number] = [10, 50, 11, 51];
  return { id, collection: DATASET, bbox, geometry: bboxToPolygon(bbox), properties: { datetime: `${day}T10:00:00Z` }, assets: {} };
};
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
  if (url === '/stac/collections?entry=full&limit=1000') return json({ collections: [COLLECTION] });
  if (url === '/stac/search' && init?.method === 'POST') {
    const features = [scene('a0', '2026-07-24'), scene('a1', '2026-07-24'), scene('b0', '2026-07-25')];
    return json({ features, numberReturned: features.length, links: [], numberMatched: 3 });
  }
  return json({ detail: 'not found' }, 404);
});

// --- the layout of the bottom stack ---------------------------------------------------------------------------------
const WINDOW = { width: 1280, height: 800 };
const BOTTOM_EDGE = 20;
const GAP = 10;
const STACK_WIDTH = 760;
const HEAD = 22; // the head of the block with its "x"
const BAR_ALONE = HEAD + 66;
const ACTIONS = 60; // the actions of a view (UI-13 F6)
const BAR_AND_ACTIONS = BAR_ALONE + ACTIONS; // the block with a view open: the buttons and the actions; no timeline of the passes (Otto, 10.12.2026)
const HINT = 52; // "Select a scene" in the place of the buttons
const TIMELINE_ALONE = HEAD + HINT + 72;
const STACK_LEFT = 284; // `left: calc((100% + var(--rail-width)) / 2)` less half the width, the dock open or not

let container: HTMLDivElement;
let root: Root;

// The block of the bar and the timeline: a head for the "x", the bar, the timeline, as far as they are there.
const heightOf = (band: HTMLElement) =>
  HEAD + (band.querySelector('.download-bar') ? 66 : 0) + (band.querySelector('.select-hint') ? HINT : 0) + (band.querySelector('.view-actions') ? ACTIONS : 0) + (band.querySelector('.time-slider') ? 72 : 0);
// The block is as wide as the stack, with or without a ticked scene (Otto, 2.11.2026).
const widthOf = (band: HTMLElement) => (band.classList.contains('fill') ? STACK_WIDTH : 300);
const number = (value: string) => parseFloat(value) || 0;

// Where the stack puts each band on its own (no transform), the margin of the band taken into account.
function flowPlaces(): Map<Element, { left: number; top: number }> {
  const stack = container.querySelector('.overlay.bottom');
  const bands = [...(stack?.children ?? [])] as HTMLElement[];
  const total = bands.reduce((sum, band) => sum + number(band.style.marginTop) + heightOf(band), 0) + GAP * Math.max(0, bands.length - 1);
  const left = STACK_LEFT;
  const places = new Map<Element, { left: number; top: number }>();
  let top = WINDOW.height - BOTTOM_EDGE - total;
  for (const band of bands) {
    places.set(band, { left: left + (STACK_WIDTH - widthOf(band)) / 2, top: top + number(band.style.marginTop) });
    top += number(band.style.marginTop) + heightOf(band) + GAP;
  }
  return places;
}

function screenPlace(band: HTMLElement) {
  const flow = flowPlaces().get(band);
  const shift = /translate\((-?[\d.]+)px, (-?[\d.]+)px\)/u.exec(band.style.transform);
  return { left: (flow?.left ?? 0) + number(shift?.[1] ?? '0'), top: (flow?.top ?? 0) + number(shift?.[2] ?? '0') };
}

const originals = {
  rect: Element.prototype.getBoundingClientRect,
  height: Object.getOwnPropertyDescriptor(HTMLElement.prototype, 'offsetHeight'),
  width: Object.getOwnPropertyDescriptor(HTMLElement.prototype, 'offsetWidth'),
  style: window.getComputedStyle,
};

function installLayout() {
  Element.prototype.getBoundingClientRect = function (this: Element) {
    if (!this.classList.contains('draggable')) return originals.rect.call(this);
    const band = this as HTMLElement;
    const { left, top } = screenPlace(band);
    const [width, height] = [widthOf(band), heightOf(band)];
    return { left, top, x: left, y: top, width, height, right: left + width, bottom: top + height, toJSON: () => ({}) } as DOMRect;
  };
  Object.defineProperty(HTMLElement.prototype, 'offsetHeight', { configurable: true, get(this: HTMLElement) { return this.classList.contains('draggable') ? heightOf(this) : 0; } });
  Object.defineProperty(HTMLElement.prototype, 'offsetWidth', { configurable: true, get(this: HTMLElement) { return this.classList.contains('draggable') ? widthOf(this) : 0; } });
  window.getComputedStyle = ((el: Element, pseudo?: string | null) =>
    el.classList.contains('bottom') ? ({ rowGap: `${GAP}px` } as CSSStyleDeclaration) : originals.style(el, pseudo)) as typeof window.getComputedStyle;
  Object.defineProperty(window, 'innerWidth', { configurable: true, writable: true, value: WINDOW.width });
  Object.defineProperty(window, 'innerHeight', { configurable: true, writable: true, value: WINDOW.height });
}

function removeLayout() {
  Element.prototype.getBoundingClientRect = originals.rect;
  if (originals.height) Object.defineProperty(HTMLElement.prototype, 'offsetHeight', originals.height);
  if (originals.width) Object.defineProperty(HTMLElement.prototype, 'offsetWidth', originals.width);
  window.getComputedStyle = originals.style;
}

// --- the bands -------------------------------------------------------------------------------------------------------
const state = () => useAppStore.getState();
const flush = () => act(async () => { for (let i = 0; i < 40; i++) await Promise.resolve(); });
const click = (el: Element) => act(() => el.dispatchEvent(new MouseEvent('click', { bubbles: true })));

// The band by what is in it, not by an attribute of the band; the view is in the settings bar.
const selectionBar = () => container.querySelector('.download-bar')?.closest<HTMLElement>('.draggable') ?? null;
const view = () => container.querySelector<HTMLElement>('.inspector .scene-view');
const timeline = () => container.querySelector('.time-slider')?.closest<HTMLElement>('.draggable') ?? null;
const placeOf = (find: () => HTMLElement | null) => {
  const band = find();
  if (!band) throw new Error('the band is not there');
  return screenPlace(band);
};

// What a user does: presses on the grip of the band, moves the pointer, lets go.
function dragBy(band: HTMLElement, dx: number, dy: number) {
  const { left, top } = screenPlace(band);
  const [x, y] = [left + 40, top + 3];
  act(() => band.querySelector('.drag-grip')?.dispatchEvent(new MouseEvent('pointerdown', { bubbles: true, clientX: x, clientY: y })));
  act(() => void window.dispatchEvent(new MouseEvent('pointermove', { clientX: x + dx, clientY: y + dy })));
  act(() => void window.dispatchEvent(new MouseEvent('pointerup')));
}

const changeImage = () => click([...container.querySelectorAll<HTMLButtonElement>('.view-actions button')].find((b) => b.textContent?.includes('Back to search results'))!);

beforeEach(async () => {
  globalThis.IS_REACT_ACT_ENVIRONMENT = true;
  localStorage.clear();
  resetJobs();
  useBandPositions.setState({ places: {} });
  installLayout();
  vi.stubGlobal('fetch', fetchMock);
  container = document.createElement('div');
  document.body.append(container);
  root = createRoot(container);
  act(() => root.render(<App />));
  await flush();
  useAppStore.setState({
    dock: null, datasets: datasetsFrom([COLLECTION]), selectedDatasetIds: [DATASET], datasetId: DATASET, aoi: AOI, dateFrom: '', dateTo: '',
    sections: [], openSectionId: null, items: [], groups: [], selectedIds: [], layers: [], searchContext: null, searching: false, loadingMore: false,
    focusMode: false, resultViewLayerId: null, error: null, notice: null, resultsOnMap: true,
  });
  useProcessingStore.setState({ open: false, jobs: [] });
  await act(() => state().runSearch());
  act(() => useAppStore.setState({ dock: null }));
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
  removeLayout();
  resetJobs();
  vi.unstubAllGlobals();
});

// A crop of a0 is open, a1 is ticked beside it (the bar of the selection shows), the dock is closed.
async function cropWithBarBeside() {
  act(() => state().toggleSelected('a0'));
  await act(() => state().enterFocus(true));
  act(() => state().toggleSelected('a1'));
  act(() => useAppStore.setState({ dock: null }));
  expect(selectionBar()).not.toBeNull();
  expect(view()).not.toBeNull();
}

describe('a band that was moved stays where it was put (Otto, 27.10.2026)', () => {
  it('"Back to search results" in the view, which makes room for the time line and opens the dock, leaves the bar of the selection where it was put', async () => {
    await cropWithBarBeside();
    dragBy(selectionBar()!, -80, -200);
    const put = placeOf(selectionBar as () => HTMLElement);
    expect(put).not.toEqual(flowPlaces().get(selectionBar()!));

    changeImage();
    await flush();
    expect(view()).toBeNull();
    expect(timeline()).not.toBeNull();
    expect(state().dock).toBe('results'); // the dock opened: the stack moved to the right
    expect(placeOf(selectionBar as () => HTMLElement)).toEqual(put);
  });

  it('the view stands in the settings bar, not in the stack: nothing there to move, and the timeline stands on the bottom edge after "Back to search results"', async () => {
    act(() => state().toggleSelected('a0'));
    await act(() => state().enterFocus(true));
    act(() => useAppStore.setState({ dock: null }));
    expect(view()!.closest('.draggable')).toBeNull();
    expect(container.querySelector('.overlay.bottom')!.contains(view())).toBe(false);

    changeImage();
    await flush();
    expect(view()).toBeNull();
    // The crop took the results off the map; "Back to search results" shows them again, and the timeline with them (Otto, 2.11.2026).
    expect(state().resultsOnMap).toBe(true);
    // The tick stays (UI-13 F4 = 1); untick it and the timeline stands alone.
    expect(state().selectedIds).toEqual(['a0']);
    act(() => state().toggleSelected('a0'));
    // Not moved, the timeline stands where the stack puts it: on the bottom edge of the window, nothing above.
    const bottom = placeOf(timeline as () => HTMLElement);
    expect(bottom.top).toBe(WINDOW.height - BOTTOM_EDGE - TIMELINE_ALONE);
    expect(bottom.left).toBe(STACK_LEFT);
  });

  it('the band, back after it went, stands where it was left', async () => {
    act(() => state().toggleSelected('a0'));
    await flush();
    dragBy(selectionBar()!, -150, -200);
    const put = placeOf(selectionBar as () => HTMLElement);
    act(() => state().toggleSelected('a0')); // nothing ticked: the bar goes
    expect(selectionBar()).toBeNull();
    act(() => state().toggleSelected('b0'));
    expect(placeOf(selectionBar as () => HTMLElement)).toEqual(put);
  });

  it('stays when the content of the block changes its height: a view instead of the time line', async () => {
    act(() => state().toggleSelected('a0'));
    await flush();
    dragBy(selectionBar()!, 0, -120);
    const put = placeOf(selectionBar as () => HTMLElement);
    expect(timeline()).not.toBeNull();
    await act(() => state().enterFocus(false)); // the view of a0: no tick beside it, the bar goes
    act(() => state().toggleSelected('a1')); // and comes back, beside the view
    expect(view()).not.toBeNull();
    expect(placeOf(selectionBar as () => HTMLElement)).toEqual(put);
  });
});

describe('the block that was not moved stands on the bottom edge as before', () => {
  it('with a view open it stands on the bottom edge: the view is in the settings bar and takes no room of the stack', async () => {
    await cropWithBarBeside();
    // The buttons of the scene beside the view and the actions of the view under them; the view holds one image, so no timeline.
    expect(placeOf(selectionBar as () => HTMLElement).top).toBe(WINDOW.height - BOTTOM_EDGE - BAR_AND_ACTIONS);
  });
});

// Otto, 31.10.2026 (NM4-66): the boxes do not give way to a panel any more. They stand where they are anchored or put,
// whether a panel is open or not; the rail is all that is left of the map.
describe('the bands and the panels beside the rail (NM4-66)', () => {
  const PANELS = ['controls', 'layers', 'results', 'jobs'] as const;

  it('stay where they are when a panel opens, changes or closes: put by hand and not moved', async () => {
    await cropWithBarBeside();
    dragBy(selectionBar()!, -120, -40);
    const put = placeOf(selectionBar as () => HTMLElement);
    const bar = view();
    for (const dock of [...PANELS, null]) {
      act(() => useAppStore.setState({ dock }));
      expect(placeOf(selectionBar as () => HTMLElement), `moved band, dock ${dock}`).toEqual(put);
      expect(view(), `settings bar, dock ${dock}`).toBe(bar);
    }
  });

  it('are not shifted by a class or a variable of the open panel: the style sheet knows neither for them', () => {
    expect(CSS).not.toMatch(/dock-offset|dock-open/u);
    expect(container.querySelector('.app')!.className).toBe('app');
    act(() => useAppStore.setState({ dock: 'results' }));
    // The open panel marks `.app` for the status box alone (`mapEdges.ts`, Otto, 14.11.2026); no rule of the bands reads the mark.
    expect(container.querySelector('.app')!.className).toBe('app has-dock');
    expect(CSS).not.toMatch(/\.has-dock[^{]*\.(?:overlay\.)?bottom|\.bottom[^{]*\.has-dock/u);
    // The stack is centred in the map beside the rail, left of a bar at the right, and leaves the column of the map buttons free (UI-12);
    // the panel of the rail does not move it.
    const bottom = CSS.slice(CSS.indexOf('\n.bottom {'), CSS.indexOf('}', CSS.indexOf('\n.bottom {')));
    expect(bottom).toContain('left: calc((100% + var(--rail-width) - var(--map-right)) / 2)');
    expect(bottom).toContain('width: min(760px, calc(100% - var(--rail-width) - var(--map-right) - 2 * var(--map-controls-room)))');
    expect(bottom).not.toContain('--map-left');
  });

  it('has no "x" in a view of the search: the block is the panel of the view (UI-13 F6 = 1)', async () => {
    await cropWithBarBeside();
    expect(selectionBar()!.querySelector('.close-x')).toBeNull();
    expect(selectionBar()!.querySelector('.view-actions')).not.toBeNull();
    expect(view()).not.toBeNull();
  });

  it('are still kept inside the window, 8 px from every edge (the clamp stays)', async () => {
    await cropWithBarBeside();
    act(() => useAppStore.setState({ dock: 'controls' }));
    dragBy(selectionBar()!, -9000, -9000);
    expect(placeOf(selectionBar as () => HTMLElement)).toEqual({ left: 8, top: 8 });
  });
});

describe('a band stays completely inside the window', () => {
  it('is kept there while it is dragged', async () => {
    await flush();
    dragBy(timeline()!, 5000, 5000);
    const place = placeOf(timeline as () => HTMLElement);
    expect(place.left).toBe(WINDOW.width - STACK_WIDTH - 8);
    expect(place.top).toBe(WINDOW.height - TIMELINE_ALONE - 8);
    dragBy(timeline()!, -9000, -9000);
    expect(placeOf(timeline as () => HTMLElement)).toEqual({ left: 8, top: 8 });
  });

  it('is brought back into the visible area when the window gets smaller', async () => {
    await flush();
    dragBy(timeline()!, 400, 0);
    expect(placeOf(timeline as () => HTMLElement).left).toBe(WINDOW.width - STACK_WIDTH - 8);
    Object.defineProperty(window, 'innerWidth', { configurable: true, writable: true, value: 800 });
    Object.defineProperty(window, 'innerHeight', { configurable: true, writable: true, value: 500 });
    act(() => void window.dispatchEvent(new Event('resize')));
    const place = placeOf(timeline as () => HTMLElement);
    expect(place.left).toBeLessThanOrEqual(800 - STACK_WIDTH - 8);
    expect(place.top).toBeLessThanOrEqual(500 - TIMELINE_ALONE - 8);
    expect(place.left).toBeGreaterThanOrEqual(8);
    expect(place.top).toBeGreaterThanOrEqual(8);
  });
});
