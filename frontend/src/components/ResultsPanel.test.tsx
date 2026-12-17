// @vitest-environment jsdom
//
// M3-10 (Otto, 30.09.2026): the results list has a box with a dropdown at the top
// to choose the dataset whose scenes are shown — the choice is the active
// dataset. Title, scene count and the dataset's notes are in the box and in the
// dropdown; the time-step groups below stay grouped per overpass. The panel does
// not disappear by choosing.

import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import CSS from '../index.css?raw';
import { datasetsFrom } from '../datasets';
import { buildSections } from '../sections';
import { useAppStore } from '../store';
import type { Collection, StacItem } from '../types';
import ResultsPanel from './ResultsPanel';
import { HIDE_RESULTS_TIP, SHOW_RESULTS_TIP } from './ResultsEye';
import { tipOf } from '../fixtures/tips';

declare global {
  // eslint-disable-next-line no-var
  var IS_REACT_ACT_ENVIRONMENT: boolean;
}

const CAPABILITIES = {
  roi: true,
  time_range: true,
  band_math: true,
  interpolation: true,
  ml_processing: true,
  quad_pol: false,
  single_coverage_product: false,
};

function collection(id: string, title: string, extra: Partial<Collection> = {}): Collection {
  return {
    id,
    title,
    'earthx:capabilities': CAPABILITIES,
    'earthx:viewer': {
      group_by: ['datetime'],
      min_zoom: 0,
      max_zoom: 14,
      browse: 'quicklook',
      quicklook_nodata_max: null,
      results_group_by: ['datetime'],
      overview: 'own' as const,
      overview_resampling: null,
      overview_substitute: null,
    },
    ...extra,
  };
}

const COLLECTIONS = [
  collection('optical', 'Optical imagery', { 'earthx:maturity': 'staging' }),
  collection('zarr', 'Optical (Zarr)'),
  collection('dem', 'Elevation model', {
    extent: { temporal: { interval: [['2010-12-01T00:00:00Z', '2015-01-31T23:59:59Z']] } },
    'earthx:capabilities': { ...CAPABILITIES, time_range: false },
    'earthx:viewer': {
      group_by: ['start_datetime'],
      min_zoom: 0,
      max_zoom: 14,
      browse: 'full_resolution',
      quicklook_nodata_max: null,
      results_group_by: ['start_datetime'],
      overview: 'own' as const,
      overview_resampling: null,
      overview_substitute: null,
    },
  }),
];

function scene(id: string, collectionId: string, properties: Record<string, unknown>): StacItem {
  return { id, collection: collectionId, bbox: [0, 0, 1, 1], properties, assets: {} };
}

let container: HTMLDivElement;
let root: Root;

function load(features: StacItem[], answer = { ignoredFilters: [] as string[], ignoredFiltersByCollection: {}, incompleteCollections: [] as { collection: string; reason: string }[] }) {
  const datasets = datasetsFrom(COLLECTIONS);
  const chosen = datasets.filter((d): d is Extract<typeof d, { viewable: true }> => d.viewable);
  const { sections } = buildSections(features, chosen, answer);
  const open = sections.find((s) => s.items.length > 0) ?? null;
  useAppStore.setState({
    datasets,
    sections,
    openSectionId: open?.datasetId ?? null,
    datasetId: open?.datasetId ?? 'optical',
    items: open?.items ?? [],
    groups: open?.groups ?? [],
    activeGroupIndex: 0,
    expandedGroupIndex: 0,
    selectedIds: [],
  });
  act(() => root.render(<ResultsPanel />));
}

function box(): HTMLButtonElement {
  return container.querySelector('.dataset-select-box') as HTMLButtonElement;
}
function options(): HTMLButtonElement[] {
  return [...container.querySelectorAll('.dataset-select-option')] as HTMLButtonElement[];
}
function openList(): void {
  act(() => box().click());
}
function text(el: Element | null): string {
  return el?.textContent ?? '';
}

beforeEach(() => {
  globalThis.IS_REACT_ACT_ENVIRONMENT = true;
  container = document.createElement('div');
  // Dropdowns open in `.app` (`Popover`), outside the panel.
  container.className = 'app';
  document.body.append(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
});

const MIXED = [
  scene('o1', 'optical', { datetime: '2026-07-24T10:00:00Z' }),
  scene('o2', 'optical', { datetime: '2026-07-25T10:00:00Z' }),
  scene('d1', 'dem', { start_datetime: '2011-01-01T00:00:00Z' }),
];

describe('ResultsPanel dataset dropdown', () => {
  it('sets the dropdown apart as a selector card of its own, labelled, above the scenes', () => {
    load(MIXED);
    const card = container.querySelector('.dataset-select')!;
    expect(card.querySelector('.eyebrow')?.textContent).toBe('Showing dataset');
    expect(box().getAttribute('aria-labelledby')).toBe('dataset-select-label');
    const eyebrows = [...container.querySelectorAll('.eyebrow')].map((e) => e.textContent);
    expect(eyebrows).toEqual(['Showing dataset', 'Scenes by time step']);
    // the card comes before the list of scenes in the panel
    const panel = container.querySelector('.results-panel')!;
    expect(card.compareDocumentPosition(panel.querySelector('.results-list')!) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it('shows the dataset chosen in the box with its title, chip and scene count, and the total', () => {
    load(MIXED);
    expect(text(box())).toContain('Optical imagery');
    expect(text(box())).toContain('staging');
    expect(text(box().querySelector('.rg-count'))).toBe('2');
    expect(container.querySelector('h2')?.textContent).toBe('Search results (0/3)');
  });

  it('starts on the first dataset with scenes and shows its time steps', () => {
    load(MIXED);
    expect(container.querySelectorAll('.result-group')).toHaveLength(2);
    expect(useAppStore.getState().openSectionId).toBe('optical');
  });

  it('keeps the list closed until the box is clicked, then lists every searched dataset with its count', () => {
    load(MIXED);
    expect(options()).toHaveLength(0);
    openList();
    expect(options().map((o) => text(o.querySelector('.dataset-select-title')))).toEqual([
      'Optical imagery',
      'Optical (Zarr)',
      'Elevation model',
    ]);
    expect(options().map((o) => text(o.querySelector('.rg-count')))).toEqual(['2', '0', '1']);
    expect(options().map((o) => o.getAttribute('aria-selected'))).toEqual(['true', 'false', 'false']);
  });

  it('choosing a dataset shows its scenes, makes it the active dataset and closes the list', () => {
    load(MIXED);
    openList();
    act(() => options()[2].click());
    expect(useAppStore.getState().datasetId).toBe('dem');
    expect(useAppStore.getState().openSectionId).toBe('dem');
    expect(text(box())).toContain('Elevation model');
    expect(container.querySelectorAll('.result-group')).toHaveLength(1);
    expect(options()).toHaveLength(0);
  });

  it('the panel stays whatever is chosen — also a dataset without scenes', () => {
    load(MIXED);
    openList();
    act(() => options()[1].click());
    expect(container.querySelector('.results-panel')).not.toBeNull();
    expect(container.querySelectorAll('.result-group')).toHaveLength(0);
    expect(text(box())).toContain('Optical (Zarr)');
    expect(text(box())).toContain('No scenes for this area.');
    // and back again
    openList();
    act(() => options()[0].click());
    expect(container.querySelectorAll('.result-group')).toHaveLength(2);
  });

  it('clicking the box again closes the list without changing the choice', () => {
    load(MIXED);
    openList();
    act(() => box().click());
    expect(options()).toHaveLength(0);
    expect(useAppStore.getState().openSectionId).toBe('optical');
  });

  it('a click outside closes the list; Escape does not (Otto, 2.11.2026)', () => {
    load(MIXED);
    openList();
    act(() => {
      document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
    });
    expect(options().length).toBeGreaterThan(0);
    act(() => {
      document.body.dispatchEvent(new Event('pointerdown', { bubbles: true }));
    });
    expect(options()).toHaveLength(0);
  });

  it("shows a dataset's notes in the box and in its option of the dropdown", () => {
    load(MIXED, {
      ignoredFilters: ['datetime'],
      ignoredFiltersByCollection: { dem: ['datetime'] },
      incompleteCollections: [{ collection: 'zarr', reason: 'unreachable' }],
    });
    // the box shows the chosen dataset's notes (none for the optical one) …
    expect(box().querySelectorAll('.dataset-select-note')).toHaveLength(0);
    openList();
    const notes = options().map((o) => [...o.querySelectorAll('.dataset-select-note')].map((n) => n.textContent));
    expect(notes).toEqual([
      [],
      ['Results incomplete: the source was not reachable.'],
      ['No time axis – acquired Dec 2010 to Jan 2015'],
    ]);
    // … and choosing the DEM brings its note into the box
    act(() => options()[2].click());
    expect(text(box())).toContain('No time axis – acquired Dec 2010 to Jan 2015');
  });

  it('keeps time-step grouping inside the list', () => {
    load(MIXED);
    const labels = [...container.querySelectorAll('.result-group .rg-label')].map((l) => l.textContent);
    expect(labels).toEqual(['2026-07-25', '2026-07-24']);
  });

  it('shows the panel with several datasets even when none has scenes, so the box can say why', () => {
    load([]);
    expect(container.querySelector('.results-panel')).not.toBeNull();
    expect(text(box())).toContain('No scenes for this area.');
  });

  it('for a single dataset shows the box, without a dropdown to open', () => {
    const datasets = datasetsFrom(COLLECTIONS);
    const single = datasets.filter((d) => d.id === 'optical') as Extract<(typeof datasets)[number], { viewable: true }>[];
    const { sections } = buildSections(MIXED.slice(0, 2), single, { ignoredFilters: [], ignoredFiltersByCollection: {}, incompleteCollections: [] });
    useAppStore.setState({
      datasets,
      sections,
      openSectionId: 'optical',
      datasetId: 'optical',
      items: sections[0].items,
      groups: sections[0].groups,
    });
    act(() => root.render(<ResultsPanel />));
    expect(box().disabled).toBe(true);
    expect(box().querySelector('.rg-caret')).toBeNull();
  });

  it('shows nothing for a single dataset with nothing found (the search notice speaks)', () => {
    const datasets = datasetsFrom(COLLECTIONS);
    const single = datasets.filter((d) => d.id === 'optical') as Extract<(typeof datasets)[number], { viewable: true }>[];
    const { sections } = buildSections([], single, { ignoredFilters: [], ignoredFiltersByCollection: {}, incompleteCollections: [] });
    useAppStore.setState({ datasets, sections, openSectionId: 'optical', items: [], groups: [] });
    act(() => root.render(<ResultsPanel />));
    expect(container.querySelector('.results-panel')).toBeNull();
  });

  it('renders nothing before any search', () => {
    useAppStore.setState({ sections: [], openSectionId: null, items: [], groups: [] });
    act(() => root.render(<ResultsPanel />));
    expect(container.querySelector('.results-panel')).toBeNull();
  });

  it('has no "Clear all" in its head, only "Results" on top of the layers and the eye of the results on the map', () => {
    load(MIXED);
    expect([...container.querySelectorAll<HTMLButtonElement>('.results-head button')].map((b) => tipOf(b))).toEqual([HIDE_RESULTS_TIP]);
  });

  // NM4-59: the eye replaces "Hide results" / "Show results"; it is the eye of the entry "Results" in the layer manager.
  it('names in its tooltip what the eye does, shows the state by the eye, and takes nothing from the list', () => {
    load(MIXED);
    const toggle = () => container.querySelector('.results-head button[aria-pressed]') as HTMLButtonElement;
    expect(useAppStore.getState().resultsOnMap).toBe(true);
    expect(toggle().getAttribute('aria-pressed')).toBe('true');
    act(() => toggle().click());
    expect(useAppStore.getState().resultsOnMap).toBe(false);
    expect(tipOf(toggle())).toBe(SHOW_RESULTS_TIP);
    expect(toggle().getAttribute('aria-pressed')).toBe('false');
    expect(toggle().querySelector('svg.lucide-eye-off')).not.toBeNull();
    expect(container.querySelectorAll('.result-group')).toHaveLength(2);
    expect(container.querySelector('h2')?.textContent).toBe('Search results (0/3)');
    act(() => toggle().click());
    expect(useAppStore.getState().resultsOnMap).toBe(true);
    expect(tipOf(toggle())).toBe(HIDE_RESULTS_TIP);
  });
});

describe('the dataset dropdown lies over the scenes (Otto, 30.09.2026)', () => {
  it('opens outside the panel without moving anything in it', () => {
    load(MIXED);
    const panel = container.querySelector('.results-panel')!;
    const before = panel.innerHTML;
    openList();
    const list = container.querySelector('.dataset-select-list') as HTMLElement;
    expect(panel.contains(list)).toBe(false);
    expect(list.style.position).toBe('fixed');
    // The caret of the box turns from down to up while the list is open; the rest stays.
    const withoutCaret = (html: string) => html.replace(/<span class="rg-caret">.*?<\/span>/u, '');
    expect(withoutCaret(panel.innerHTML.replace(/aria-expanded="true"/, 'aria-expanded="false"'))).toBe(withoutCaret(before));
  });

  it('is worked with the keyboard: arrow down opens it at the chosen dataset, Escape closes nothing', () => {
    load(MIXED);
    box().focus();
    act(() => box().dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowDown', bubbles: true })));
    expect(document.activeElement).toBe(options()[0]);
    expect(options()[0].getAttribute('aria-selected')).toBe('true');
    act(() => options()[0].dispatchEvent(new KeyboardEvent('keydown', { key: 'End', bubbles: true })));
    expect(document.activeElement).toBe(options()[2]);
    act(() => options()[2].dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })));
    expect(options()).toHaveLength(3);
    expect(document.activeElement).toBe(options()[2]);
  });

  it('closes on a click beside it, and on Tab', () => {
    load(MIXED);
    openList();
    act(() => document.body.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true })));
    expect(options()).toEqual([]);
    openList();
    act(() => options()[0].dispatchEvent(new KeyboardEvent('keydown', { key: 'Tab', bubbles: true })));
    expect(options()).toEqual([]);
  });
});

describe('ResultsPanel: loading on at the end of the list and the fallback (M3-10b; UI-13 point 8, Otto 17.12.2026)', () => {
  type Context = NonNullable<ReturnType<typeof useAppStore.getState>['searchContext']>;
  const withToken = (nextToken: string | null, openCollections: string[] | null = null) => ({
    searchContext: { nextToken, openCollections } as Context,
  });
  const endRow = () => container.querySelector('.load-more');
  const original = useAppStore.getState().loadMore;
  // A gesture on the list while its end shows (jsdom lays nothing out: the end always shows).
  const scrollToEnd = (event: Event = new Event('scroll')) => act(() => container.querySelector('.results-list')!.dispatchEvent(event));
  beforeEach(() => useAppStore.setState({ searchContext: null, loadingMore: false, loadMoreError: null, fallbackDatasetIds: [] }));
  afterEach(() => useAppStore.setState({ loadMore: original }));

  it('loads the next scenes by itself when the list is scrolled to its end, with no button and no hint', () => {
    const loadMore = vi.fn(async () => {});
    useAppStore.setState({ ...withToken('p4'), loadMore });
    load(MIXED);
    expect(loadMore).not.toHaveBeenCalled();
    const list = container.querySelector('.results-list')!;
    expect(list.contains(endRow())).toBe(true);
    expect(container.querySelector('.load-more button')).toBeNull();
    expect(text(endRow())).toBe('');
    scrollToEnd();
    expect(loadMore).toHaveBeenCalledTimes(1);
  });

  it('loads on a wheel or a swipe down at the end of a list that does not scroll, never on a wheel up', () => {
    const loadMore = vi.fn(async () => {});
    useAppStore.setState({ ...withToken('p4'), loadMore });
    load(MIXED);
    scrollToEnd(new WheelEvent('wheel', { deltaY: -40 }));
    expect(loadMore).not.toHaveBeenCalled();
    scrollToEnd(new WheelEvent('wheel', { deltaY: 40 }));
    scrollToEnd(new Event('touchmove'));
    expect(loadMore).toHaveBeenCalledTimes(2);
  });

  it('belongs to the dataset whose source has pages: another dataset does not load on', () => {
    const loadMore = vi.fn(async () => {});
    useAppStore.setState({ ...withToken('p4', ['optical']), loadMore });
    load(MIXED);
    expect(useAppStore.getState().openSectionId).toBe('optical');
    expect(endRow()).not.toBeNull();
    openList();
    act(() => options()[2].click());
    expect(useAppStore.getState().openSectionId).toBe('dem');
    expect(endRow()).toBeNull();
    scrollToEnd();
    expect(loadMore).not.toHaveBeenCalled();
  });

  it('says nothing at the end once the source has no more pages', () => {
    load(MIXED);
    act(() => useAppStore.setState({ ...withToken(null), loadMoreUsed: true }));
    expect(endRow()).toBeNull();
    expect(text(container)).not.toContain('No more results');
    useAppStore.setState({ loadMoreUsed: false });
  });

  it('says "Loading…" while it loads and asks nothing more meanwhile', () => {
    const loadMore = vi.fn(async () => {});
    useAppStore.setState({ ...withToken('p4'), loadingMore: true, loadMore });
    load(MIXED);
    expect(text(endRow())).toBe('Loading…');
    scrollToEnd();
    expect(loadMore).not.toHaveBeenCalled();
  });

  it('is not there without a token; after a failure it says to search again and stops loading', () => {
    const loadMore = vi.fn(async () => {});
    useAppStore.setState({ loadMore });
    load(MIXED);
    expect(endRow()).toBeNull();
    act(() => useAppStore.setState({ ...withToken('p4'), loadMoreError: 'Could not load more results — search again.' }));
    expect(text(endRow())).toBe('Could not load more results — search again.');
    scrollToEnd();
    expect(loadMore).not.toHaveBeenCalled();
  });

  it('says in the box that the nearest date is being looked for, in place of the notes', () => {
    load([scene('d1', 'dem', { start_datetime: '2011-01-01T00:00:00Z' })]);
    openList();
    act(() => options()[0].click());
    act(() => useAppStore.setState({ fallbackDatasetIds: ['optical'] }));
    expect(text(box())).toContain('Looking for the nearest date with scenes…');
    expect(text(box())).not.toContain('No scenes for this area.');
  });
});

describe('"Select all" boxes (M4-29)', () => {
  const TWO_STEPS = [
    scene('o1', 'optical', { datetime: '2026-07-24T10:00:00Z' }),
    scene('o2', 'optical', { datetime: '2026-07-24T10:00:05Z' }),
    scene('o3', 'optical', { datetime: '2026-07-25T10:00:00Z' }),
  ];
  const selected = () => useAppStore.getState().selectedIds.slice().sort();
  const allBox = () => container.querySelector('.selection-row input') as HTMLInputElement;
  const groupBox = () => container.querySelector('.result-group-row .rg-select') as HTMLInputElement;
  const onlyOptical = () =>
    useAppStore.setState({ sections: useAppStore.getState().sections.filter((x) => x.datasetId === 'optical') });
  const withMatched = (numberMatched: number | null) =>
    useAppStore.setState({ searchContext: { numberMatched, nextToken: null } as never });

  // M5-56 (Otto, 18.11.2026): the head names the true total where the search gives one, never only what is loaded.
  it('names the true total in the head and in the box while more are matched than loaded', () => {
    load(TWO_STEPS);
    onlyOptical();
    act(() => withMatched(2814));
    expect(container.querySelector('h2')?.textContent).toBe('Search results (0/2,814)');
    expect(allBox().closest('label')?.textContent).toBe('Select all 3 loaded (of 2,814)');
    act(() => allBox().click());
    expect(container.querySelector('h2')?.textContent).toBe('Search results (3/2,814)');
  });

  // M5-56 (Otto, 18.11.2026): from 100 000 hits on pgstac may estimate; the total carries "≈" and no text.
  it('marks a total the search may have estimated with "≈", in the head and in the box', () => {
    load(TWO_STEPS);
    onlyOptical();
    act(() => useAppStore.setState({ searchContext: { numberMatched: 990268, matchedEstimated: true, nextToken: null } as never }));
    expect(container.querySelector('h2')?.textContent).toBe('Search results (0/≈990,268)');
    expect(allBox().closest('label')?.textContent).toBe('Select all 3 loaded (of ≈990,268)');
  });

  it('names what is loaded where the search gives no total, or one below it', () => {
    load(TWO_STEPS);
    onlyOptical();
    act(() => withMatched(null));
    expect(container.querySelector('h2')?.textContent).toBe('Search results (0/3)');
    act(() => withMatched(2));
    expect(container.querySelector('h2')?.textContent).toBe('Search results (0/3)');
  });

  it('ticking the box selects every loaded scene, unticking deselects them', () => {
    load(TWO_STEPS);
    expect(allBox().checked).toBe(false);
    act(() => allBox().click());
    expect(selected()).toEqual(['o1', 'o2', 'o3']);
    expect(allBox().checked).toBe(true);
    act(() => allBox().click());
    expect(selected()).toEqual([]);
  });

  it('shows the box in between while only some scenes are selected', () => {
    load(TWO_STEPS);
    act(() => useAppStore.getState().toggleSelected('o1'));
    expect(allBox().checked).toBe(false);
    expect(allBox().indeterminate).toBe(true);
  });

  it('puts a small box left of each group name, acting on that group', () => {
    load(TWO_STEPS);
    expect(container.querySelectorAll('.result-group-row > .rg-select')).toHaveLength(2);
    expect(groupBox().nextElementSibling?.classList.contains('result-group-head')).toBe(true);
    const open = useAppStore.getState().groups[0].items.map((it) => it.id).sort();
    act(() => groupBox().click());
    expect(selected()).toEqual(open);
    expect(groupBox().checked).toBe(true);
    act(() => groupBox().click());
    expect(selected()).toEqual([]);
  });

  it('has no clickable "Clear selection" in the list', () => {
    load(TWO_STEPS);
    act(() => allBox().click());
    expect(container.textContent).not.toContain('Clear selection');
  });

  it('names the total when the source reports more scenes than are loaded', () => {
    load(TWO_STEPS);
    onlyOptical();
    withMatched(135);
    act(() => root.render(<ResultsPanel />));
    expect(text(container.querySelector('.selection-row label'))).toBe('Select all 3 loaded (of 135)');
  });

  it('says nothing about a total when everything is loaded', () => {
    load(TWO_STEPS);
    onlyOptical();
    withMatched(3);
    act(() => root.render(<ResultsPanel />));
    expect(text(container.querySelector('.selection-row label'))).toBe('Select all 3');
  });

  it('does not claim a single total over several datasets', () => {
    load(MIXED);
    withMatched(40);
    act(() => root.render(<ResultsPanel />));
    const label = text(container.querySelector('.selection-row label'));
    expect(label).not.toContain('(of 40)');
    expect(label).toContain('more matched in total');
  });
});

// Sticking cannot be laid out in jsdom: what the CSS promises is read off the file, and `e2e/group-heads.cjs` scrolls
// it in a real browser (NM4-09).
describe('the group heads in index.css', () => {
  const rule = (selector: string): string => {
    const start = CSS.indexOf(`\n${selector} {`);
    expect(start, `no rule for ${selector}`).toBeGreaterThanOrEqual(0);
    return CSS.slice(start, CSS.indexOf('}', start));
  };

  it('pins the row of the head, with its select box and caret, to the top of the list', () => {
    const head = rule('.result-group-row');
    expect(head).toContain('position: sticky');
    expect(head).toContain('top: 0');
  });

  it('gives the pinned head a solid background, so that scenes do not show through', () => {
    expect(rule('.result-group-row')).toMatch(/background: linear-gradient\(var\(--panel-bg\), var\(--panel-bg\)\), var\(--map-bg\)/);
  });

  it('lets the list scroll with no padding above, or the head would stop below its edge', () => {
    const list = rule('.results-list');
    expect(list).toContain('overflow-y: auto');
    expect(list).toMatch(/padding: 0 var\(--space-[\w-]+\) var\(--space-[\w-]+\)/);
  });

  it('scrolls a focused scene into view below the head, not under it', () => {
    expect(rule('.results-list')).toContain('scroll-padding-top: var(--group-head-h)');
    expect(rule('.result-group-row')).toContain('min-height: var(--group-head-h)');
  });

  it('keeps the head in the group, in the markup, so that the next group pushes it out', () => {
    load(MIXED);
    const group = container.querySelector('.result-group')!;
    expect(group.querySelector(':scope > .result-group-row .result-group-head')).not.toBeNull();
    expect(container.querySelector('.results-list > .result-group')).not.toBeNull();
  });
});

describe('a provisional day in the results (M5-58 F1)', () => {
  const DAYS = [
    scene('p1', 'optical', { datetime: '2026-11-17T00:00:00Z', 'earthx:state': 'provisional' }),
    scene('f1', 'optical', { datetime: '2026-11-16T00:00:00Z', 'earthx:state': 'final' }),
  ];

  it('draws a warning triangle beside the time of a provisional scene, its text on the triangle, not as a tooltip of the time', () => {
    load(DAYS);
    const date = container.querySelector('.rg-items .result-date');
    const warning = date?.querySelector('.tip.warn');
    expect(warning).not.toBeNull();
    expect(tipOf(warning)).toBe('Provisional values');
    expect(warning?.getAttribute('aria-label')).toBe('Provisional values');
    expect(tipOf(date)).toBe('');
    expect(date?.textContent).toBe('00:00:00Z');
  });

  it('draws the triangle beside the title of a provisional group too, never as a tooltip of the title', () => {
    load(DAYS);
    const heads = [...container.querySelectorAll('.result-group .rg-label')];
    expect(heads.map((head) => [head.textContent, tipOf(head), tipOf(head.querySelector('.tip.warn'))])).toEqual([
      ['2026-11-17', '', 'Provisional values'],
      ['2026-11-16', '', ''],
    ]);
  });

  it('draws nothing at a final day', () => {
    load(DAYS);
    act(() => useAppStore.setState({ expandedGroupIndex: 1 }));
    expect(container.querySelector('.rg-items .result-date .tip')).toBeNull();
  });
});
