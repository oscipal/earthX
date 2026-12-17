// @vitest-environment jsdom
//
// The section "WMS" of "Search results" (A12b, A12e): the rows, their marks and tooltips, the pages that replace scrolling, the empty state, the error with "Retry", and
// the section in the switcher beside a dataset. Synthetic entries only; the map is not drawn.

import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { bboxToPolygon } from '../geoUtils';
import { listedMap, listedWithoutPeriod, mapImagesAnswer } from '../fixtures/mapImageCollections';
import { tipOf } from '../fixtures/tips';
import { datasetsFrom } from '../datasets';
import type { Collection } from '../types';
import { hitsOf, NO_MAP_IMAGES, type MapImagesState } from '../mapImageHits';
import { useAppStore } from '../store';
import ResultsPanel from './ResultsPanel';

declare global {
  // eslint-disable-next-line no-var
  var IS_REACT_ACT_ENVIRONMENT: boolean;
}

let container: HTMLDivElement;
let root: Root;

const ready = (n: number, extra: Partial<MapImagesState> = {}): MapImagesState => ({
  ...NO_MAP_IMAGES,
  phase: 'ready',
  hits: hitsOf(Array.from({ length: n }, (_, i) => listedMap(`e${i}`))),
  matched: n,
  order: 'fit',
  ...extra,
});

function show(mapImages: MapImagesState, more: Record<string, unknown> = {}) {
  useAppStore.setState({ mapImages, selectedMapImageIds: [], sections: [], dock: 'results', mapImagesOpen: false, ...more });
  act(() => root.render(<ResultsPanel />));
}

const rows = () => [...container.querySelectorAll('.map-image-row')] as HTMLElement[];
const titles = () => rows().map((r) => r.querySelector('.map-image-title')?.textContent);
const pager = (name: string) => container.querySelector(`.map-image-pages [aria-label="${name}"]`) as HTMLButtonElement;
const count = () => container.querySelector('.map-image-pages .dataset-page-count')?.textContent;

beforeEach(() => {
  globalThis.IS_REACT_ACT_ENVIRONMENT = true;
  container = document.createElement('div');
  container.className = 'app';
  document.body.append(container);
  root = createRoot(container);
  useAppStore.setState({ wmsEnabled: true });
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  useAppStore.getState().clearSearchResults();
});

describe('a row', () => {
  it('shows the title, the publisher, the time extent and the mark, and nothing else: no picture, no Process, no download', () => {
    show({ ...ready(0), hits: hitsOf([listedMap('a')]), matched: 1 });
    const [row] = rows();
    expect(row.querySelector('.map-image-title')?.textContent).toBe('Map a');
    expect(row.querySelector('.map-image-sub')?.textContent).toBe('Example Office · 2019-01-01 – 2023-12-31');
    expect([...row.querySelectorAll('.badge')].map((b) => b.textContent)).toEqual(['WMS', 'No legend']);
    expect(row.querySelector('img, .result-thumb')).toBeNull();
    expect(row.querySelectorAll('button')).toHaveLength(0);
    expect([...row.querySelectorAll('a')].map((a) => a.textContent)).toEqual(['Source']);
    expect(row.textContent).not.toMatch(/Process|Download|Preview/u);
  });

  // A12e (E4): "No legend" beside "WMS" where the block has none, a missing value included.
  it('carries "No legend" beside "WMS" only where the block has no legend', () => {
    const display = { kind: 'map_wms', tier: 'display', bounds: [10, 50, 11, 51] };
    show({
      ...ready(0),
      hits: hitsOf([listedMap('a', { 'earthx:display': { ...display, legend: true } }), listedMap('b', { 'earthx:display': { ...display, legend: false } }), listedMap('c', { 'earthx:display': display })]),
      matched: 3,
    });
    expect(rows().map((row) => [...row.querySelectorAll('.badge')].map((b) => b.textContent))).toEqual([['WMS'], ['WMS', 'No legend'], ['WMS', 'No legend']]);
  });

  // A12e (E5): the link "Source" at the end of the row, `https` only; a click on it leaves the row unchosen.
  it('ends with the link "Source" to the source, which opens it apart and does not choose the row', () => {
    show({ ...ready(0), hits: hitsOf([listedMap('a')]), matched: 1 });
    const link = rows()[0].querySelector<HTMLAnchorElement>('a.map-image-source')!;
    expect(rows()[0].lastElementChild).toBe(link);
    expect(link.classList.contains('btn')).toBe(true);
    expect(link.getAttribute('href')).toBe('https://data.example.org/maps');
    expect(link.getAttribute('target')).toBe('_blank');
    expect(link.getAttribute('rel')).toBe('noopener noreferrer');
    expect(tipOf(link)).toBe('Open at the source');
    expect(link.getAttribute('data-tip-level')).toBe('advanced');
    link.addEventListener('click', (e) => e.preventDefault());
    act(() => link.click());
    expect(useAppStore.getState().selectedMapImageIds).toEqual([]);
  });

  it('leaves the place of "Source" empty without a link, or with one that is not https', () => {
    show({
      ...ready(0),
      hits: hitsOf([
        listedMap('a', { 'earthx:listing': { publisher: 'Example Office' } }),
        listedMap('b', { 'earthx:listing': { source_url: 'http://data.example.org/maps', publisher: 'Example Office' } }),
        listedMap('c', { 'earthx:listing': { source_url: 'javascript:alert(1)', publisher: 'Example Office' } }),
      ]),
      matched: 3,
    });
    expect(rows()).toHaveLength(3);
    for (const row of rows()) expect(row.querySelector('a')).toBeNull();
  });

  it('keeps an entry without a time extent, with the reason in the tooltip of its line and none on the others', () => {
    show({ ...ready(0), hits: hitsOf([listedWithoutPeriod('b'), listedMap('a')]), matched: 2 });
    const [without, withPeriod] = rows();
    expect(without.querySelector('.map-image-sub')?.textContent).toBe('Example Office');
    expect(tipOf(without.querySelector('.map-image-sub'))).toBe('No time extent: shown for any period');
    // At the level "Simple" as well (Otto, 02.12.2026): the tooltip shows always, so that an entry that stays does not look like a fault.
    expect(without.querySelector('.map-image-sub')?.hasAttribute('data-tip-level')).toBe(false);
    expect(tipOf(withPeriod.querySelector('.map-image-sub'))).toBe('');
  });

  it('has the full title for the tooltip where it is cut, and no other text under the row', () => {
    show({ ...ready(0), hits: hitsOf([listedMap('a')]), matched: 1 });
    const title = container.querySelector('.map-image-title')!;
    expect(tipOf(title)).toBe('Map a');
    expect(title.hasAttribute('data-tip-cut')).toBe(true);
    expect(title.hasAttribute('data-tip-level')).toBe(false);
  });

  it('is chosen by a click on the row or on its box, and unchosen by the same', () => {
    show(ready(3));
    const box = (n: number) => rows()[n].querySelector('input') as HTMLInputElement;
    act(() => rows()[1].click());
    expect(useAppStore.getState().selectedMapImageIds).toEqual(['e1']);
    expect(box(1).checked).toBe(true);
    expect(rows()[1].classList.contains('selected')).toBe(true);
    act(() => box(2).click());
    expect(useAppStore.getState().selectedMapImageIds).toEqual(['e1', 'e2']);
    act(() => box(1).click());
    expect(useAppStore.getState().selectedMapImageIds).toEqual(['e2']);
  });
});

describe('the head and the count', () => {
  it('names the order of the answer, with the explanation behind the (i)', () => {
    show(ready(2));
    expect(container.querySelector('.map-image-head .eyebrow')?.textContent).toBe('WMS by fit');
    expect(tipOf(container.querySelector('.map-image-head .tip'))).toMatch(/overlap/u);
    show(ready(2, { order: 'title' }));
    expect(container.querySelector('.map-image-head .eyebrow')?.textContent).toBe('WMS by title');
    expect(tipOf(container.querySelector('.map-image-head .tip'))).toMatch(/More matches/u);
  });

  it('counts the chosen of the found in the head of the panel, "10,000+" where the API stops counting', () => {
    show(ready(3), { selectedMapImageIds: ['e0', 'e2', 'gone'] });
    expect(container.querySelector('.results-head h2')?.textContent).toBe('Search results (2/3)');
    expect(tipOf(container.querySelector('.results-head h2'))).toBe('Selected WMS / WMS found');
    show(ready(3, { matched: null, next: 'tok' }));
    expect(container.querySelector('.results-head h2')?.textContent).toBe('Search results (0/10,000+)');
  });

  it('has no eye and no "to top" of the scenes', () => {
    show(ready(2));
    expect(container.querySelector('.results-head-switches')).toBeNull();
  });
});

describe('the pages', () => {
  it('hold six rows without a layout to measure, and turn with the arrows; the ends are locked with their reason', () => {
    show(ready(14));
    expect(titles()).toEqual(['Map e0', 'Map e1', 'Map e2', 'Map e3', 'Map e4', 'Map e5']);
    expect(count()).toBe('1 / 3');
    expect(pager('Previous page').getAttribute('aria-disabled')).toBe('true');
    expect(tipOf(pager('Previous page'))).toBe('Already on the first page');
    act(() => pager('Next page').click());
    expect(titles()[0]).toBe('Map e6');
    act(() => pager('Next page').click());
    expect(titles()).toEqual(['Map e12', 'Map e13']);
    expect(count()).toBe('3 / 3');
    expect(tipOf(pager('Next page'))).toBe('Already on the last page');
    act(() => pager('Next page').click());
    expect(count()).toBe('3 / 3');
  });

  it('never scroll: the list holds no more than the room has', () => {
    show(ready(14));
    expect(container.querySelector('.map-image-list')?.hasAttribute('style')).toBe(false);
    expect(container.querySelector('.load-more')).toBeNull();
    expect(container.textContent).not.toContain('Load more');
  });

  it('hold as many rows as fit the room', () => {
    vi.stubGlobal('ResizeObserver', class {
      callback: () => void;
      constructor(callback: () => void) {
        this.callback = callback;
      }
      observe() {
        this.callback();
      }
      disconnect() {}
    });
    // Rows of 40 px with a gap of 4 px in a list 190 px tall: four rows (4 × 44 − 4 = 172 ≤ 190 < 5 × 44 − 4).
    vi.spyOn(HTMLElement.prototype, 'offsetHeight', 'get').mockReturnValue(40);
    vi.spyOn(HTMLElement.prototype, 'clientHeight', 'get').mockReturnValue(190);
    const real = window.getComputedStyle.bind(window);
    vi.spyOn(window, 'getComputedStyle').mockImplementation((el) => ({ ...real(el), rowGap: '4px' }) as CSSStyleDeclaration);
    show(ready(14));
    expect(rows()).toHaveLength(4);
    expect(count()).toBe('1 / 4');
  });

  it('ask for the next batch when a page lies past what is loaded, and show what comes', async () => {
    const first = mapImagesAnswer(Array.from({ length: 6 }, (_, i) => listedMap(`e${i}`)), { next: 'tok', matched: 9 });
    const second = mapImagesAnswer(Array.from({ length: 3 }, (_, i) => listedMap(`n${i}`)), { matched: 9 });
    const fetchMock = vi.fn(async (_url: string, init?: RequestInit) => new Response(JSON.stringify(JSON.parse(String(init?.body)).token ? second : first), { status: 200 }));
    vi.stubGlobal('fetch', fetchMock);
    // The batches are asked for the area of a real search.
    useAppStore.setState({ aoi: bboxToPolygon([10.1, 50.1, 10.2, 50.2]), mapImagesPicked: true, selectedDatasetIds: [], datasetId: null, searching: false });
    await act(async () => {
      await useAppStore.getState().runSearch();
    });
    act(() => root.render(<ResultsPanel />));
    // 6 loaded of 9 counted: nothing more is asked while the pages loaded are enough.
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(count()).toBe('1 / 2');
    await act(async () => pager('Next page').click());
    await vi.waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2));
    await act(async () => {});
    expect(titles()).toEqual(['Map n0', 'Map n1', 'Map n2']);
    expect(count()).toBe('2 / 2');
  });
});

describe('the pages with a layout', () => {
  // Rows of 40 px with a gap of 4 px in a list 190 px tall: four rows. A page without a row measures nothing.
  function layOut() {
    vi.stubGlobal('ResizeObserver', class {
      callback: () => void;
      constructor(callback: () => void) {
        this.callback = callback;
      }
      observe() {
        this.callback();
      }
      disconnect() {}
    });
    vi.spyOn(HTMLElement.prototype, 'offsetHeight', 'get').mockReturnValue(40);
    vi.spyOn(HTMLElement.prototype, 'clientHeight', 'get').mockReturnValue(190);
    const real = window.getComputedStyle.bind(window);
    vi.spyOn(window, 'getComputedStyle').mockImplementation((el) => ({ ...real(el), rowGap: '4px' }) as CSSStyleDeclaration);
  }

  it('keep the row at the top of the page where it was when the section is mounted again with another size of the page', () => {
    show({ ...ready(14), first: 12 });
    // Six rows a page without a layout: the row at the top is the 13th, on the third page.
    expect(titles()[0]).toBe('Map e12');
    act(() => root.unmount());
    root = createRoot(container);
    layOut();
    act(() => root.render(<ResultsPanel />));
    // Four rows a page: the 13th row is the first of the fourth page.
    expect(titles()[0]).toBe('Map e12');
    expect(count()).toBe('4 / 4');
  });

  it('turn to the page past what is loaded without jumping back, with "Loading…" where the rows will be', async () => {
    layOut();
    let finish!: (r: Response) => void;
    const first = mapImagesAnswer(Array.from({ length: 8 }, (_, i) => listedMap(`e${i}`)), { next: 'tok', matched: 12 });
    vi.stubGlobal('fetch', vi.fn((_url: string, init?: RequestInit) =>
      JSON.parse(String(init?.body)).token ? new Promise<Response>((resolve) => (finish = resolve)) : Promise.resolve(new Response(JSON.stringify(first), { status: 200 })),
    ));
    // 8 loaded, four a page: the second page is full, the third lies past what is loaded.
    useAppStore.setState({ aoi: bboxToPolygon([10.1, 50.1, 10.2, 50.2]), mapImagesPicked: true, selectedDatasetIds: [], datasetId: null, searching: false });
    await act(async () => {
      await useAppStore.getState().runSearch();
    });
    act(() => root.render(<ResultsPanel />));
    await act(async () => pager('Next page').click());
    await act(async () => pager('Next page').click());
    expect(count()).toBe('3 / 3');
    await act(async () => {});
    expect(container.querySelector('.map-image-list .hint')?.textContent).toBe('Loading…');
    expect(useAppStore.getState().mapImages.first).toBe(8);
    await act(async () => finish(new Response(JSON.stringify(mapImagesAnswer(Array.from({ length: 4 }, (_, i) => listedMap(`n${i}`)), { matched: 12 })), { status: 200 })));
    expect(titles()).toEqual(['Map n0', 'Map n1', 'Map n2', 'Map n3']);
    expect(count()).toBe('3 / 3');
  });
});

describe('the states', () => {
  it('says what to do where there is no WMS in the AOI, with no pages', () => {
    show(ready(0));
    expect(container.querySelector('.map-image-state')?.textContent).toBe('No WMS in the AOI — draw a larger AOI or change the dates.');
    expect(container.querySelector('.map-image-pages')).toBeNull();
    expect(rows()).toHaveLength(0);
  });

  it('names the error of the first batch with "Retry", which asks again', async () => {
    const retry = vi.fn(async () => {});
    show({ ...NO_MAP_IMAGES, phase: 'error', error: 'Could not load WMS: HTTP 503' }, { retryMapImages: retry });
    expect(container.querySelector('[role="alert"]')?.textContent).toBe('Could not load WMS: HTTP 503');
    const button = [...container.querySelectorAll('button')].find((b) => b.textContent === 'Retry')!;
    await act(async () => button.click());
    expect(retry).toHaveBeenCalledTimes(1);
  });

  it('says why a later batch failed, in place of the page that cannot be shown, with "Retry" that asks for the same batch', async () => {
    const loadMore = vi.fn(async () => {});
    show(ready(6, { matched: 9, next: 'tok', loadError: 'Could not load more WMS: HTTP 503', first: 6 }), { loadMoreMapImages: loadMore });
    expect(container.querySelector('[role="alert"]')?.textContent).toBe('Could not load more WMS: HTTP 503');
    expect(rows()).toHaveLength(0);
    // Nothing asks again by itself.
    expect(loadMore).not.toHaveBeenCalled();
    await act(async () => [...container.querySelectorAll('button')].find((b) => b.textContent === 'Retry')!.click());
    expect(loadMore).toHaveBeenCalledTimes(1);
  });

  it('keeps the panel and shows "Loading…" on the button while "Retry" asks again', () => {
    show({ ...NO_MAP_IMAGES, phase: 'error', error: 'Could not load WMS: HTTP 503', loadingMore: true });
    const button = [...container.querySelectorAll('button')].find((b) => b.textContent === 'Loading…') as HTMLButtonElement;
    expect(button.disabled).toBe(true);
    expect(container.querySelector('.results-panel')).not.toBeNull();
  });

  it('opens with nothing while the first batch is on its way', () => {
    show({ ...NO_MAP_IMAGES, phase: 'loading' });
    expect(container.querySelector('.results-panel')).toBeNull();
  });
});

describe('the section in the switcher of "Search results"', () => {
  const dataset = {
    id: 'optical',
    title: 'Optical imagery',
    'earthx:capabilities': { roi: true, time_range: true, band_math: true, interpolation: true },
    'earthx:viewer': {
      group_by: ['datetime'], min_zoom: 8, max_zoom: 14, browse: 'quicklook', quicklook_nodata_max: null, results_group_by: ['datetime'],
      overview: 'pyramid', overview_resampling: 'average', overview_substitute: null,
    },
  } as unknown as Collection;

  it('is the only section where no dataset has scenes to show', () => {
    show(ready(2));
    expect(container.querySelector('.dataset-select-title')?.textContent).toBe('WMS');
    expect(container.querySelector('.dataset-select .rg-count')?.textContent).toBe('2');
    // The one entry is no list to open.
    expect(container.querySelector('.dataset-select-box')?.hasAttribute('disabled')).toBe(true);
  });

  it('is one more entry beside a dataset, chosen from the list, and the dataset comes back with its own', () => {
    const scene = { id: 's1', collection: 'optical', bbox: [10, 50, 11, 51], geometry: null, properties: { datetime: '2026-01-01T10:00:00Z' }, assets: {} };
    const section = { datasetId: 'optical', items: [scene], groups: [], notes: [], groupingError: null, origin: 'search', incomplete: false };
    show(ready(2), { sections: [section], openSectionId: 'optical', datasets: datasetsFrom([dataset]) });
    // The scenes first: the user has not chosen "WMS".
    expect(container.querySelector('.results-list-eyebrow')?.textContent).toBe('Scenes by time step');
    act(() => (container.querySelector('.dataset-select-box') as HTMLElement).click());
    const options = [...document.querySelectorAll('.dataset-select-option')] as HTMLElement[];
    expect(options.map((o) => o.querySelector('.dataset-select-title')?.textContent)).toEqual(['Optical imagery', 'WMS']);
    act(() => options[1].click());
    expect(useAppStore.getState().mapImagesOpen).toBe(true);
    expect(container.querySelector('.map-image-head .eyebrow')?.textContent).toBe('WMS by fit');
    expect(rows()).toHaveLength(2);
    act(() => useAppStore.getState().setOpenSection('optical'));
    expect(useAppStore.getState().mapImagesOpen).toBe(false);
  });
});
