// @vitest-environment jsdom
//
// The Data catalogue (UI-05 §4): a window opened and closed with its symbol in the rail and closed with the red x, never by
// Esc or a click beside it; groups in the order of `earthx:category`, "Add" and "Remove" for "Search and area", the
// details of one dataset, and marks for a prototype source and one that needs an account. Synthetic collections only.

import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import App from '../App';
import { openDatasetInAddress } from '../datasetLink';
import { datasetsFrom } from '../datasets';
import { resetJobs, useProcessingStore } from '../processingStore';
import { profileOf } from '../account';
import { useAccountStore } from '../accountStore';
import { accountDocument, keyDocument } from '../fixtures/account';
import { useAppStore } from '../store';
import type { Collection } from '../types';

vi.mock('./MapView', () => ({ default: () => null }));

declare global {
  // eslint-disable-next-line no-var
  var IS_REACT_ACT_ENVIRONMENT: boolean;
}

let container: HTMLDivElement;
let root: Root;

const VIEWER = { group_by: ['datetime'], min_zoom: 0, max_zoom: 14, browse: 'preview_tiles' as const, quicklook_nodata_max: null, results_group_by: ['datetime'], overview: 'own' as const, overview_resampling: null, overview_substitute: null };
const CAPABILITIES = { roi: true, time_range: true, band_math: true, interpolation: false, quad_pol: false, single_coverage_product: false, ml_processing: false };

function collection(id: string, title: string, category: string | null, extra: Partial<Collection> = {}): Collection {
  return {
    id,
    title,
    'earthx:category': category,
    'earthx:viewer': VIEWER,
    'earthx:capabilities': CAPABILITIES,
    'earthx:source': { asset_hosts: ['assets.example.org'], endpoint: 'https://stac.example.org/v1', page_url: 'https://viewer.example.org/collections/' + id, source_collection_id: id },
    extent: { spatial: { bbox: [[-180, -60, 180, 84]] }, temporal: { interval: [['2020-01-01T00:00:00Z', null]] } },
    ...extra,
  } as Collection;
}

// A listed entry (M5-40): a catalogue entry with a link, no viewer, keywords from its source.
function listed(id: string, title: string, category: string, extra: Partial<Collection> = {}): Collection {
  return {
    id,
    title,
    keywords: ['flood', 'gauges'],
    'earthx:entry': 'listed',
    'earthx:category': category,
    'earthx:access': { cors: null, account: 'paid', delivery: 'order' },
    'earthx:listing': { source_url: `https://data.example.org/${id}`, publisher: 'Example Office', approved_on: '2026-11-10' },
    links: [{ rel: 'via', href: `https://data.example.org/${id}` }],
    extent: { spatial: { bbox: [[6, 47, 15, 55]] }, temporal: { interval: [[null, null]] } },
    ...extra,
  } as Collection;
}

// Synthetic classes of a band (M5-62), as the collection publishes them.
const RAW_CLASSES = [
  { value: 1, name: 'low', title: 'Low', color_hint: '1F77B4' },
  { value: 2, name: 'high', title: 'High', color_hint: 'FF7F0E' },
];

const FULL = [
  collection('relief', 'Relief model', 'elevation', {
    'earthx:band_units': { data: 'm', raw: 'DN', ratio: '1' },
    'earthx:bands': [{ name: 'data', description: 'Surface height (DSM)' }, { name: 'raw', description: 'Raw counts', 'classification:classes': RAW_CLASSES }, { name: 'ratio', description: 'Share' }],
    'earthx:health': {
      status: 'ok', checked_at: '2026-11-28T06:15:00Z', result: 'failed', reason: 'range: answered 200, not 206', last_passed_at: '2026-11-27T06:14:00Z',
    },
  }),
  collection('beta', 'Beta optical', 'optical'),
  collection('alpha', 'Alpha optical', 'optical'),
  // The backend publishes `earthx:notices` (DS-04b); the viewer shows none of them (Otto, 10.11.2026).
  collection('odd', 'Odd one', 'other', {
    'earthx:notices': [
      { code: 'approximate_geolocation', label: 'Approximate geolocation', tooltip: 'Placed by ground control points.' },
    ],
  } as Partial<Collection>),
  collection('broken', 'Broken entry', 'optical', { 'earthx:viewer': null }),
  collection('closed', 'Closed source', 'radar', { 'earthx:access': { cors: null, account: 'free_account' } }),
  collection('proto', 'Prototype source', 'radar', { 'earthx:legal_status': 'unclear', 'earthx:legal_note': 'The terms of reuse are not published' }),
];
const LISTED = [
  listed('gauges', 'Gauges of the Danube', 'water'),
  listed('coast', 'Coastline', 'water'),
  listed('aerial', 'Aerial photos 1950', 'optical'),
];
const COLLECTIONS = [...FULL, ...LISTED];

// What `/stac/collections` answers (M5-40): pages of one category or of the full entries, by title, with a token.
const CATEGORIES = [
  { id: 'optical', title: 'Optical imagery' },
  { id: 'radar', title: 'Radar' },
  { id: 'elevation', title: 'Elevation' },
  { id: 'land_cover', title: 'Land cover and land use' },
  { id: 'weather_climate', title: 'Weather and climate' },
  { id: 'water', title: 'Water and sea' },
  { id: 'nature', title: 'Nature and environment' },
  { id: 'geology_soil', title: 'Geology and soil' },
  { id: 'boundaries', title: 'Boundaries, addresses and cadastre' },
  { id: 'infrastructure', title: 'Buildings, transport and utilities' },
  { id: 'population', title: 'Population and society' },
  { id: 'agriculture', title: 'Agriculture and forestry' },
  { id: 'other', title: 'Other' },
];
const REGIONS = [
  { code: 'AT', name: 'Austria', level: 'state' },
  { code: 'DE', name: 'Germany', level: 'state' },
  { code: 'DE-BY', name: 'Bayern', level: 'subdivision', state: 'DE' },
];

// What the backend answers (M5-40): pages of one category or of the full entries, by title, with a token, by GET or by
// POST with filters; and the lists of `/catalogue`. The filters of a POST are recorded, not applied, except `region`.
function backend(pool: Collection[]) {
  const requests: URLSearchParams[] = [];
  const bodies: Record<string, unknown>[] = [];
  const fetchStub = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(String(input), 'http://test');
    if (url.pathname === '/catalogue/categories') return new Response(JSON.stringify({ categories: CATEGORIES }), { status: 200 });
    if (url.pathname === '/catalogue/regions') return new Response(JSON.stringify({ regions: REGIONS }), { status: 200 });
    const body = init?.method === 'POST' ? (JSON.parse(String(init.body)) as Record<string, unknown>) : null;
    if (body) bodies.push(body);
    const params = body
      ? new URLSearchParams(Object.entries(body).filter(([, v]) => typeof v !== 'object').map(([k, v]) => [k, String(v)]))
      : url.searchParams;
    if (Array.isArray(body?.display)) params.set('display', body.display.join(','));
    requests.push(params);
    let hits = pool;
    // The search for display blocks (A12e): listed entries with a WMS block; it takes no `entry=full`.
    if (Array.isArray(body?.display)) {
      if (params.has('entry')) return new Response(JSON.stringify({ detail: 'display finds listed entries, not entry=full' }), { status: 400 });
      hits = hits.filter((c) => c['earthx:entry'] === 'listed' && c['earthx:display']?.kind === 'map_wms');
    }
    if (params.get('entry') === 'full') hits = hits.filter((c) => c['earthx:entry'] !== 'listed');
    if (params.has('category')) hits = hits.filter((c) => c['earthx:category'] === params.get('category'));
    const region = (body?.region as string[] | undefined)?.[0];
    if (region) hits = hits.filter((c) => ((c as { 'earthx:regions'?: string[] })['earthx:regions'] ?? []).includes(region));
    hits = [...hits].sort((a, b) => (a.title!.toLowerCase() < b.title!.toLowerCase() ? -1 : 1));
    if (body && typeof body.q === 'string') {
      // The search with text (M5-22c): full entries only (M5-40 F7), 20 a page by offset; here the title holds the text.
      const q = body.q.toLowerCase();
      const found = hits.filter((c) => c['earthx:entry'] !== 'listed' && c.title!.toLowerCase().includes(q));
      const offset = Number(body.offset ?? 0);
      const more = offset + 20 < found.length;
      return new Response(
        JSON.stringify({
          collections: found.slice(offset, offset + 20),
          links: more ? [{ rel: 'next', method: 'POST', href: '/stac/collections', body: { ...body, offset: offset + 20 } }] : [],
          numberMatched: found.length,
        }),
        { status: 200 },
      );
    }
    const start = Number(params.get('token') ?? '0');
    const limit = Number(params.get('limit') ?? '100');
    const page = hits.slice(start, start + limit);
    const nextToken = start + limit < hits.length ? String(start + limit) : null;
    const next = nextToken
      ? body
        ? { rel: 'next', method: 'POST', href: 'http://api.example.org/stac/collections', body: { ...body, token: nextToken } }
        : { rel: 'next', href: `http://api.example.org/stac/collections?${new URLSearchParams({ ...Object.fromEntries(params), token: nextToken })}` }
      : null;
    const answer = {
      collections: page,
      links: next ? [next] : [],
      ...(params.has('token') || hits.length > 10_000 ? {} : { numberMatched: hits.length }),
    };
    return new Response(JSON.stringify(answer), { status: 200 });
  });
  return { fetchStub, requests, bodies };
}

// IntersectionObserver as the window would drive it: a test says when the end of a group shows.
const observed: { target: Element; callback: IntersectionObserverCallback }[] = [];
class FakeObserver {
  private readonly callback: IntersectionObserverCallback;
  constructor(callback: IntersectionObserverCallback) {
    this.callback = callback;
  }
  observe(target: Element) {
    observed.push({ target, callback: this.callback });
  }
  disconnect() {
    for (let i = observed.length - 1; i >= 0; i -= 1) if (observed[i].callback === this.callback) observed.splice(i, 1);
  }
}
async function scrollToEnds() {
  await act(async () => {
    for (const { target, callback } of [...observed]) {
      callback([{ isIntersecting: true, target } as IntersectionObserverEntry], {} as IntersectionObserver);
    }
  });
  await act(async () => {});
}

const catalogueWindow = () => container.querySelector<HTMLElement>('#data-catalogue');
const symbol = () => container.querySelector<HTMLButtonElement>('#rail-catalogue')!;
const click = (el: Element) => act(() => el.dispatchEvent(new MouseEvent('click', { bubbles: true })));
const groupNames = () => [...container.querySelectorAll('.catalogue-group-name')].map((el) => el.textContent);
// The groups of the categories, without the group "WMS" above them (A12e).
const categoryNames = () => groupNames().filter((name) => name !== 'WMS');
// The entries of the groups of the categories and of the hits; the group "WMS" above them has entries of its own (A12e).
const entryTitles = () =>
  [...container.querySelectorAll('.catalogue-list .catalogue-group:not([aria-label="WMS"]) .catalogue-entry-title, .catalogue-list .catalogue-hits .catalogue-entry-title')].map(
    (el) => el.textContent,
  );
const entry = (title: string) =>
  [...container.querySelectorAll<HTMLElement>('.catalogue-entry')].find((el) => el.querySelector('.catalogue-entry-title')?.textContent === title)!;
const action = (title: string) => entry(title).querySelector<HTMLElement>('.catalogue-action')!;

beforeEach(async () => {
  globalThis.IS_REACT_ACT_ENVIRONMENT = true;
  localStorage.clear();
  observed.length = 0;
  vi.stubGlobal('IntersectionObserver', FakeObserver);
  vi.stubGlobal('fetch', backend(COLLECTIONS).fetchStub);
  useProcessingStore.setState({ open: false, detailJobID: null, jobs: [] });
  container = document.createElement('div');
  document.body.append(container);
  root = createRoot(container);
  act(() => root.render(<App />));
  // The App loads the full entries of the stubbed backend first; the datasets of the test come after.
  await act(async () => {});
  act(() =>
    useAppStore.setState({
      datasets: datasetsFrom(FULL),
      catalogueCategories: CATEGORIES,
      catalogueRegions: null,
      catalogueFilter: { bySearchPanel: false, addableOnly: false, region: '', from: '', to: '', category: '' },
      catalogueSearch: '',
      dateFrom: '',
      dateTo: '',
      aoi: null,
      addedDatasetIds: ['relief'],
      selectedDatasetIds: [],
      datasetId: null,
      catalogueOpen: false,
      wmsEnabled: true,
      sections: [],
      dock: null,
      searching: false,
      sceneLookupLoading: false,
    }),
  );
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
  resetJobs();
  localStorage.clear();
  vi.unstubAllGlobals();
});

describe('the address `?dataset=` (M5-25)', () => {
  afterEach(() => window.history.replaceState(null, '', '/'));

  it('opens the window at the details of a known dataset and leaves the address', () => {
    window.history.replaceState(null, '', '/?dataset=alpha');
    act(() => openDatasetInAddress());
    expect(catalogueWindow()).not.toBeNull();
    expect(container.querySelector('.catalogue-details h3')?.textContent).toBe('Alpha optical');
    expect(useAppStore.getState().catalogueShowId).toBeNull();
    expect(window.location.search).toBe('');
  });

  it.each(['/?dataset=unknown', '/?dataset=Alpha', '/?dataset=../alpha', '/?dataset='])('opens nothing for %s', (address) => {
    window.history.replaceState(null, '', address);
    act(() => openDatasetInAddress());
    expect(catalogueWindow()).toBeNull();
    expect(window.location.search).toBe('');
  });

  it('keeps the other parameters of the address', () => {
    window.history.replaceState(null, '', '/?dataset=alpha&other=1');
    act(() => openDatasetInAddress());
    expect(window.location.search).toBe('?other=1');
  });

  it('does nothing without the parameter', () => {
    window.history.replaceState(null, '', '/?other=1');
    act(() => openDatasetInAddress());
    expect(catalogueWindow()).toBeNull();
    expect(window.location.search).toBe('?other=1');
  });
});

describe('the window', () => {
  it('opens with its symbol, the second in the rail, and closes with a second click', () => {
    expect(catalogueWindow()).toBeNull();
    expect(symbol().getAttribute('aria-expanded')).toBe('false');
    click(symbol());
    expect(catalogueWindow()).not.toBeNull();
    expect(symbol().getAttribute('aria-expanded')).toBe('true');
    expect(symbol().getAttribute('aria-controls')).toBe('data-catalogue');
    click(symbol());
    expect(catalogueWindow()).toBeNull();
  });

  it('closes with the red x in its head', () => {
    click(symbol());
    click(catalogueWindow()!.querySelector('.catalogue-head .close-x')!);
    expect(catalogueWindow()).toBeNull();
  });

  it('does not close with Esc, nor with a click beside it on the map', () => {
    click(symbol());
    act(() => document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })));
    act(() => catalogueWindow()!.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })));
    click(container.querySelector('.app')!);
    expect(catalogueWindow()).not.toBeNull();
  });

  it('leaves the panel of the dock as it is', () => {
    act(() => useAppStore.setState({ dock: 'controls' }));
    click(symbol());
    expect(useAppStore.getState().dock).toBe('controls');
    expect(catalogueWindow()!.classList.contains('beside-dock')).toBe(true);
  });

  it('gives way to a panel of the rail in a narrow window, where it would cover it, and shows the panel open under it', () => {
    const narrow = vi.fn(() => ({ matches: true, addEventListener() {}, removeEventListener() {} }));
    vi.stubGlobal('matchMedia', narrow);
    act(() => useAppStore.setState({ dock: 'controls' }));
    click(symbol());
    click(container.querySelector('#rail-controls')!);
    expect(catalogueWindow()).toBeNull();
    expect(useAppStore.getState().dock).toBe('controls');
    click(symbol());
    click(container.querySelector('#rail-layers')!);
    expect(catalogueWindow()).toBeNull();
    expect(useAppStore.getState().dock).toBe('layers');
  });

  it('stays open beside a panel opened in a wide window', () => {
    vi.stubGlobal('matchMedia', vi.fn(() => ({ matches: false, addEventListener() {}, removeEventListener() {} })));
    click(symbol());
    click(container.querySelector('#rail-layers')!);
    expect(catalogueWindow()).not.toBeNull();
    expect(useAppStore.getState().dock).toBe('layers');
  });

  it('has a head of its own with the title, the place for the search later', () => {
    click(symbol());
    expect(catalogueWindow()!.querySelector('.catalogue-head h2')?.textContent).toBe('Data catalogue');
  });
});

describe('the row "WMS" (A12b, F1, A12e)', () => {
  const row = () => container.querySelector<HTMLElement>('section[aria-label="WMS"] .catalogue-entry')!;
  const button = () => row().querySelector<HTMLButtonElement>('.catalogue-action')!;

  beforeEach(async () => {
    localStorage.clear();
    act(() => useAppStore.setState({ mapImagesAdded: true, mapImagesPicked: false }));
    click(symbol());
    await act(async () => {});
  });

  it('stands first in the group "WMS" above the groups, with "Remove" while it is in "Search and area", as the row of a dataset that is added', () => {
    expect(groupNames()[0]).toBe('WMS');
    expect(container.querySelector('.catalogue-list > .catalogue-group')?.getAttribute('aria-label')).toBe('WMS');
    expect(row().previousElementSibling).toBeNull();
    expect(row().querySelector('.catalogue-entry-title')?.textContent).toBe('WMS');
    expect(button().textContent).toBe('Remove');
    expect(button().getAttribute('aria-label')).toBe('Remove WMS');
    expect(button().getAttribute('data-tip')).toBe('Remove from Search and area');
  });

  // F3: the description stands in the details, as an entry's does; no text under the group.
  it('shows what a WMS is in the details when its name is clicked, and goes back with "Back"', () => {
    click(row().querySelector('button.catalogue-entry-name')!);
    const details = container.querySelector<HTMLElement>('.catalogue-details')!;
    expect(details.getAttribute('aria-label')).toBe('Details of WMS');
    expect(details.querySelector('h3')?.textContent).toBe('WMS');
    expect(details.querySelector('dt')?.textContent).toBe('Description');
    expect(details.querySelector('dd')?.textContent).toBe(
      'A WMS (Web Map Service) is a service that draws map images on request. These are the providers’ own maps, shown as the provider draws them: for viewing only, without processing and without download.',
    );
    expect(row().getAttribute('aria-current')).toBe('true');
    expect(catalogueWindow()!.classList.contains('showing-details')).toBe(true);
    click(entry('Alpha optical').querySelector('button.catalogue-entry-name')!);
    expect(container.querySelector('.catalogue-details h3')?.textContent).toBe('Alpha optical');
    expect(row().hasAttribute('aria-current')).toBe(false);
    click(row().querySelector('button.catalogue-entry-name')!);
    click(container.querySelector('.catalogue-back')!);
    expect(container.querySelector('.catalogue-details')).toBeNull();
  });

  it('takes the entry out of "Search and area" with "Remove", unticks it, keeps the results, and the choice stays in this browser', () => {
    act(() => useAppStore.setState({ mapImagesPicked: true }));
    click(button());
    expect(useAppStore.getState()).toMatchObject({ mapImagesAdded: false, mapImagesPicked: false });
    expect(localStorage.getItem('earthx.mapimages')).toBe('0');
    expect(button().textContent).toBe('Add');
    expect(button().getAttribute('data-tip')).toBe('Add to Search and area');
  });

  it('brings it back with "Add"', () => {
    click(button());
    click(button());
    expect(useAppStore.getState().mapImagesAdded).toBe(true);
    expect(localStorage.getItem('earthx.mapimages')).toBe('1');
  });

  it('is locked with its reason while a search runs on it, and a click removes nothing', () => {
    act(() => useAppStore.setState({ mapImagesPicked: true, searching: true }));
    expect(button().getAttribute('aria-disabled')).toBe('true');
    expect(button().getAttribute('data-tip')).toBe('Wait until the search is finished');
    click(button());
    expect(useAppStore.getState().mapImagesAdded).toBe(true);
    act(() => useAppStore.setState({ searching: false }));
  });

  it('is not locked by a search that does not ask for it', () => {
    act(() => useAppStore.setState({ searching: true }));
    expect(button().hasAttribute('aria-disabled')).toBe(false);
    act(() => useAppStore.setState({ searching: false }));
  });
});

describe('the list', () => {
  beforeEach(async () => {
    click(symbol());
    await act(async () => {});
  });

  it('groups full and listed entries by category in the order of categories.yaml, each by title, "Other" last, under the group "WMS"', () => {
    expect(groupNames()).toEqual(['WMS', 'Optical imagery', 'Radar', 'Elevation', 'Water and sea', 'Other']);
    expect(entryTitles()).toEqual([
      'Aerial photos 1950', 'Alpha optical', 'Beta optical', 'Broken entry', 'Closed source', 'Prototype source',
      'Relief model', 'Coastline', 'Gauges of the Danube', 'Odd one',
    ]);
  });

  it('shows no group without entries', () => {
    expect(groupNames()).not.toContain('Nature and environment');
  });

  it('counts the entries of a group in its head', () => {
    const head = [...container.querySelectorAll('.catalogue-group-head')].find((h) => h.textContent?.includes('Water and sea'))!;
    expect(head.querySelector('.catalogue-group-count')?.textContent).toBe('2');
  });

  it('links a listed entry to its page at the source, without a mark and without "Add"', () => {
    const link = action('Gauges of the Danube');
    expect(link.tagName).toBe('A');
    expect(link.textContent).toBe('Source');
    expect(link.getAttribute('href')).toBe('https://data.example.org/gauges');
    expect(link.getAttribute('rel')).toBe('noopener noreferrer');
    expect(entry('Gauges of the Danube').querySelector('.badge')).toBeNull();
  });

  it('folds a group with its head and opens it again', () => {
    const head = container.querySelector<HTMLButtonElement>('.catalogue-group[aria-label="Optical imagery"] .catalogue-group-head')!;
    expect(head.getAttribute('aria-expanded')).toBe('true');
    click(head);
    expect(head.getAttribute('aria-expanded')).toBe('false');
    expect(entryTitles()).not.toContain('Alpha optical');
    click(head);
    expect(entryTitles()).toContain('Alpha optical');
  });

  it('offers "Remove" for a dataset in the panel and "Add" for the others', () => {
    expect(action('Relief model').textContent).toBe('Remove');
    expect(action('Alpha optical').textContent).toBe('Add');
  });

  it('"Add" puts the dataset at the end of the panel without choosing it, and saves the list', () => {
    click(action('Alpha optical'));
    const s = useAppStore.getState();
    expect(s.addedDatasetIds).toEqual(['relief', 'alpha']);
    expect(s.selectedDatasetIds).toEqual([]);
    expect(s.revealedDataset?.id).toBe('alpha');
    expect(JSON.parse(localStorage.getItem('earthx.datasets')!)).toEqual(['relief', 'alpha']);
    expect(action('Alpha optical').textContent).toBe('Remove');
  });

  it('"Remove" takes a chosen dataset out of the panel and unchooses it, and keeps the results', () => {
    const sections = [{ datasetId: 'relief', items: [], groups: [] }] as never;
    act(() => useAppStore.setState({ selectedDatasetIds: ['relief'], datasetId: 'relief', sections }));
    click(action('Relief model'));
    const s = useAppStore.getState();
    expect(s.addedDatasetIds).toEqual([]);
    expect(s.selectedDatasetIds).toEqual([]);
    expect(s.sections).toBe(sections);
    expect(JSON.parse(localStorage.getItem('earthx.datasets')!)).toEqual([]);
  });

  it('locks "Remove" of a chosen dataset while a search runs, with the reason', () => {
    act(() => useAppStore.setState({ selectedDatasetIds: ['relief'], searching: true }));
    const remove = action('Relief model');
    expect(remove.getAttribute('aria-disabled')).toBe('true');
    expect(remove.getAttribute('data-tip')).toBe('Wait until the search is finished');
    click(remove);
    expect(useAppStore.getState().addedDatasetIds).toEqual(['relief']);
  });

  it('locks "Add" of a dataset that cannot be shown, with the reason, and adds nothing', () => {
    const add = action('Broken entry');
    expect(add.getAttribute('aria-disabled')).toBe('true');
    expect(add.getAttribute('data-tip')).toMatch(/^Not viewable: earthx:viewer/u);
    click(add);
    expect(useAppStore.getState().addedDatasetIds).toEqual(['relief']);
  });

  it('links a dataset that needs an account to its source instead of "Add", marked "Account"', () => {
    const link = action('Closed source');
    expect(link.tagName).toBe('A');
    expect(link.getAttribute('href')).toBe('https://viewer.example.org/collections/closed');
    expect(link.getAttribute('rel')).toBe('noopener noreferrer');
    expect(entry('Closed source').querySelector('.badge')?.textContent).toBe('Account');
    expect(useAppStore.getState().addDataset('closed')).toBeUndefined();
    expect(useAppStore.getState().addedDatasetIds).toEqual(['relief']);
  });

  it('marks a prototype source, and only that one, as "Prototype"', () => {
    expect(entry('Prototype source').querySelector('.badge')?.textContent).toBe('Prototype');
    const marked = [...container.querySelectorAll('.catalogue-entry')].filter((el) => el.querySelector('.badge')?.textContent === 'Prototype');
    expect(marked).toHaveLength(1);
  });

  it('shows the notices of a dataset as no mark: they are a sentence of its description (Otto, 10.11.2026)', () => {
    expect(entry('Odd one').querySelector('.badge')).toBeNull();
    expect(container.textContent).not.toContain('Approximate geolocation');
  });

  it('has no tooltip at the name of a dataset', () => {
    for (const name of container.querySelectorAll('.catalogue-entry-name')) expect(name.hasAttribute('data-tip')).toBe(false);
  });
});

describe('a dataset unlocked with a key (M5-44)', () => {
  const PROVIDER = { id: 'example', title: 'Example Space Agency', fields: ['access_key_id', 'secret_access_key', 'expires_on'], create_key_url: 'https://www.example.org/keys' };
  const KEYED = collection('keyed', 'Keyed radar', 'radar', {
    'earthx:access': { cors: null, account: 'free_account', account_provider: 'example', account_paths: ['W3'], provider: PROVIDER },
  });
  const popup = () => document.querySelector<HTMLElement>('.catalogue-key-popup');

  beforeEach(async () => {
    vi.stubGlobal('fetch', backend([...COLLECTIONS, KEYED]).fetchStub);
    act(() => useAppStore.setState({ datasets: datasetsFrom([...FULL, KEYED]) }));
    click(symbol());
    await act(async () => {});
  });

  it('carries the lock in "Unlock", not beside the name, and no mark "Account" (Otto, 23.12.2026)', () => {
    const knob = entry('Keyed radar').querySelector('.catalogue-unlock')!;
    expect(knob.getAttribute('data-tip')).toBe('Needs a key from Example Space Agency');
    expect(knob.querySelector('svg')!.getAttribute('class')!.includes('lock-open')).toBe(false);
    expect(entry('Keyed radar').querySelector('.catalogue-title svg, .catalogue-lock')).toBeNull();
    expect(entry('Keyed radar').querySelector('.badge')).toBeNull();
    expect(entry('Closed source').querySelector('.badge')?.textContent).toBe('Account');
    expect(entry('Closed source').querySelector('.catalogue-unlock')).toBeNull();
  });

  it('offers "Unlock" and "Add" instead of "Source" (M5-47 §3.9)', () => {
    const actions = [...entry('Keyed radar').querySelectorAll<HTMLElement>('.catalogue-action')];
    expect(actions.map((el) => el.textContent)).toEqual(['Unlock', 'Add']);
    expect(actions[0].getAttribute('aria-label')).toBe('Unlock Keyed radar');
    expect(actions[1].getAttribute('aria-label')).toBe('Add Keyed radar');
    click(actions[1]);
    expect(useAppStore.getState().addedDatasetIds).toEqual(['relief', 'keyed']);
    // "Unlock" stays once the dataset is added, beside "Remove" (Otto, 23.12.2026).
    const added = [...entry('Keyed radar').querySelectorAll<HTMLElement>('.catalogue-action')];
    expect(added.map((el) => el.textContent)).toEqual(['Unlock', 'Remove']);
    click(added[1]);
    expect([...entry('Keyed radar').querySelectorAll('.catalogue-action')].map((el) => el.textContent)).toEqual(['Unlock', 'Add']);
  });

  it('opens a form with the fields of the provider, all locked with the reason, and the link to create a key', () => {
    const fetchStub = vi.mocked(fetch);
    const calls = fetchStub.mock.calls.length;
    click(action('Keyed radar'));
    const form = popup()!;
    expect(form.getAttribute('aria-label')).toBe('Key for Example Space Agency');
    expect([...form.querySelectorAll('.catalogue-key-field')].map((el) => el.firstChild?.textContent)).toEqual([
      'Access key ID', 'Secret access key', 'Expires on',
    ]);
    const secret = form.querySelector<HTMLInputElement>('input[name="secret_access_key"]')!;
    expect(secret.type).toBe('password');
    for (const input of form.querySelectorAll<HTMLInputElement>('input[name]')) {
      expect(input.readOnly).toBe(true);
      expect(input.getAttribute('aria-disabled')).toBe('true');
      expect(input.getAttribute('data-tip')).toBe('Sign in to store a key');
      expect(input.getAttribute('autocomplete')).toBe('off');
    }
    expect(form.querySelector<HTMLInputElement>('.date-field input')!.disabled).toBe(true);
    const create = form.querySelector<HTMLAnchorElement>('.catalogue-key-create')!;
    expect(create.textContent).toBe('Create a key at Example Space Agency');
    expect(create.getAttribute('href')).toBe('https://www.example.org/keys');
    expect(create.getAttribute('rel')).toBe('noopener noreferrer');
    const unlock = form.querySelector<HTMLButtonElement>('.catalogue-key-unlock')!;
    expect(unlock.getAttribute('aria-disabled')).toBe('true');
    expect(unlock.getAttribute('data-tip')).toBe('Sign in to store a key');
    // Nothing is stored or sent: no request and nothing in the browser's storage.
    click(unlock);
    expect(fetchStub.mock.calls.length).toBe(calls);
    expect(Object.keys(localStorage).filter((key) => /key/iu.test(localStorage.getItem(key) ?? ''))).toEqual([]);
    expect(document.cookie).toBe('');
  });

  it('says that keys cannot be stored here, signed in on a platform without an instance key (M5-45 §6.1)', () => {
    useAccountStore.setState({ state: 'signedIn', profile: profileOf(accountDocument({ keys: false })) });
    click(action('Keyed radar'));
    const form = popup()!;
    expect(form.querySelector('.catalogue-key-unlock')!.getAttribute('data-tip')).toBe("Keys can't be stored here");
    expect(form.querySelector('input[name="secret_access_key"]')!.getAttribute('data-tip')).toBe("Keys can't be stored here");
    useAccountStore.setState({ state: 'unknown', profile: null });
  });

  it('closes the form with a second click on "Unlock"', () => {
    click(action('Keyed radar'));
    expect(popup()).not.toBeNull();
    click(action('Keyed radar'));
    expect(popup()).toBeNull();
  });
});

// M5-45 §6: signed in, where keys can be stored, the form stores the key and shows its status; one key holds for every dataset of its provider.
describe('the key of a dataset stored at the account (M5-45)', () => {
  const PROVIDER = { id: 'example', title: 'Example Space Agency', fields: ['access_key_id', 'secret_access_key', 'expires_on'], create_key_url: 'https://www.example.org/keys' };
  const access = { cors: null, account: 'free_account', account_provider: 'example', account_paths: ['W3'], provider: PROVIDER };
  const KEYED = collection('keyed', 'Keyed radar', 'radar', { 'earthx:access': access });
  const SECOND = collection('keyed-2', 'Keyed optical', 'radar', { 'earthx:access': access });
  const ID = 'AKIATESTCANARY000001';
  const SECRET = 'test-canary-secret-0000-0000';
  const popup = () => document.querySelector<HTMLElement>('.catalogue-key-popup');
  const field = (name: string) => popup()!.querySelector<HTMLInputElement>(`input[name="${name}"]`)!;
  const unlock = () => popup()!.querySelector<HTMLElement>('.catalogue-key-unlock')!;
  const lock = (title: string) => entry(title).querySelector<HTMLElement>('.catalogue-unlock')!;
  const lockOpen = (title: string) => lock(title).querySelector('svg')!.getAttribute('class')!.includes('lock-open');
  const type = (input: HTMLInputElement, value: string) =>
    act(() => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(input, value);
      input.dispatchEvent(new Event('input', { bubbles: true }));
    });
  let stored: Record<string, unknown>[];
  let putAnswer: () => Response;
  let sent: { method: string; body: string; url: string }[];

  beforeEach(async () => {
    stored = [];
    sent = [];
    putAnswer = () => new Response(JSON.stringify(keyDocument()), { status: 200 });
    const catalogue = backend([...COLLECTIONS, KEYED, SECOND]).fetchStub;
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        if (!url.startsWith('/keys')) return catalogue(input, init);
        sent.push({ method: init?.method ?? 'GET', body: String(init?.body ?? ''), url });
        if (init?.method === 'PUT') return putAnswer();
        if (init?.method === 'DELETE') return new Response(null, { status: 204 });
        return new Response(JSON.stringify({ keys: stored }), { status: 200 });
      }),
    );
    useAccountStore.setState({ state: 'signedIn', profile: profileOf(accountDocument({ keys: true })), keys: {} });
    act(() => useAppStore.setState({ datasets: datasetsFrom([...FULL, KEYED, SECOND]) }));
    click(symbol());
    await act(async () => {});
  });

  afterEach(() => useAccountStore.setState({ state: 'unknown', profile: null, keys: {} }));

  it('asks for the statuses when the window opens and shows the closed lock without a key', () => {
    expect(sent.filter((r) => r.method === 'GET')).toHaveLength(1);
    expect(lock('Keyed radar').getAttribute('data-tip')).toBe('Needs a key from Example Space Agency');
  });

  it('stores a key, empties the fields at once and keeps the values nowhere but in the one body', async () => {
    click(action('Keyed radar'));
    expect(field('access_key_id').readOnly).toBe(false);
    expect(unlock().getAttribute('aria-disabled')).toBeNull();
    type(field('access_key_id'), ID);
    type(field('secret_access_key'), SECRET);
    click(unlock());
    expect(field('access_key_id').value).toBe('');
    expect(field('secret_access_key').value).toBe('');
    await act(async () => {});
    const put = sent.find((r) => r.method === 'PUT')!;
    expect(put.url).toBe('/keys/example');
    expect(JSON.parse(put.body)).toEqual({ access_key_id: ID, secret_access_key: SECRET });
    expect(popup()!.querySelector('[role="status"]')!.textContent).toBe('Key stored.');
    expect(popup()!.querySelector('.catalogue-key-status')!.textContent).toBe('Key for Example Space Agency is valid · Expires 31 Mar 2027');
    // Both datasets of the provider change together: the provider accepted the key (M5-46).
    for (const title of ['Keyed radar', 'Keyed optical']) {
      expect(lock(title).getAttribute('data-tip')).toBe('Key for Example Space Agency is valid');
    }
    const kept = JSON.stringify(useAccountStore.getState()) + JSON.stringify({ ...localStorage }) + JSON.stringify({ ...sessionStorage });
    expect(kept.includes(ID) || kept.includes(SECRET)).toBe(false);
    expect(window.location.href.includes(ID)).toBe(false);
    expect(document.body.innerHTML.includes(ID) || document.body.innerHTML.includes(SECRET)).toBe(false);
  });

  it.each([
    [422, { detail: 'secret_access_key: want 16 to 256 printable characters' }, null, "Secret access key doesn't look like a key from Example Space Agency"],
    [422, { detail: 'expires_on: the key has expired' }, null, 'This key has expired'],
    [422, { detail: 'Key rejected by Example Space Agency' }, null, 'Key rejected by Example Space Agency'],
    [503, { detail: "The key can't be checked at Example Space Agency right now. Try again later." }, null, "The key can't be checked at Example Space Agency right now. Try again later."],
    [429, { detail: 'Too many tries; try again later' }, '1200', 'Too many tries. Try again in 20 min.'],
    [500, {}, null, 'The key could not be stored. Try again later.'],
  ])('says a refusal %i in the form, naming a field at most, and empties the fields', async (status, body, retry, text) => {
    putAnswer = () => new Response(JSON.stringify(body), { status, headers: retry ? { 'Retry-After': retry } : {} });
    click(action('Keyed radar'));
    type(field('secret_access_key'), SECRET);
    click(unlock());
    await act(async () => {});
    expect(field('secret_access_key').value).toBe('');
    const alert = popup()!.querySelector('[role="alert"]')!;
    expect(alert.textContent).toBe(text);
    expect(alert.textContent!.includes(SECRET)).toBe(false);
    expect(lock('Keyed radar').getAttribute('data-tip')).toBe('Needs a key from Example Space Agency');
  });

  it('says in the form, once GET /keys deleted a rejected key, that it was rejected, the lock closed and red (G11, Otto 23.12.2026)', async () => {
    stored = [keyDocument({ status: 'none', rejected: true, expires_on: null, checked_at: null, stored: null })];
    await act(async () => useAccountStore.getState().loadKeys());
    expect(lock('Keyed radar').getAttribute('data-tip')).toBe('Key rejected – click to renew');
    expect(lock('Keyed radar').textContent).toBe('Update key');
    click(action('Keyed radar'));
    const status = popup()!.querySelector('.catalogue-key-status')!;
    expect(status.textContent).toBe('Key rejected by Example Space Agency. Enter a new one.');
    expect(status.classList.contains('warn')).toBe(true);
    expect(popup()!.querySelector('.catalogue-key-remove')).toBeNull();
    stored = [keyDocument({ status: 'none', expires_on: null, checked_at: null, stored: null })];
    await act(async () => useAccountStore.getState().loadKeys());
    expect(popup()!.querySelector('.catalogue-key-status')).toBeNull();
  });

  it('says once that a key the provider has not confirmed yet is stored, the reason behind its (i), the lock open (M5-47 H22)', async () => {
    putAnswer = () => new Response(JSON.stringify(keyDocument({ status: 'unconfirmed', expires_on: null, checked_at: null })), { status: 200 });
    click(action('Keyed radar'));
    type(field('access_key_id'), ID);
    type(field('secret_access_key'), SECRET);
    click(unlock());
    await act(async () => {});
    expect(popup()!.querySelector('[role="status"]')).toBeNull();
    const status = popup()!.querySelector('.catalogue-key-status')!;
    expect(status.textContent).toBe('Key stored. Not confirmed by Example Space Agency yet.');
    expect(status.classList.contains('warn')).toBe(false);
    expect(status.querySelector('.tip')!.getAttribute('data-tip')).toBe('A new key can take up to a day to work at Example Space Agency.');
    expect(popup()!.querySelectorAll('p').length).toBe(1);
    expect(lock('Keyed radar').getAttribute('data-tip')).toBe('Key stored, not confirmed yet');
    expect(lock('Keyed radar').textContent).toBe('Update key');
    expect(lockOpen('Keyed radar')).toBe(true);
    expect(lock('Keyed radar').classList.contains('pending')).toBe(true);
  });

  it("says in the form that the provider doesn't accept a key right now, in the warning colour, the key kept (M5-47 H23)", async () => {
    stored = [keyDocument({ status: 'unavailable' })];
    await act(async () => useAccountStore.getState().loadKeys());
    expect(lock('Keyed radar').getAttribute('data-tip')).toBe("Example Space Agency doesn't accept this key right now");
    expect(lock('Keyed radar').textContent).toBe('Update key');
    expect(lockOpen('Keyed radar')).toBe(false);
    expect(lock('Keyed radar').classList.contains('refused')).toBe(true);
    click(action('Keyed radar'));
    const status = popup()!.querySelector('.catalogue-key-status')!;
    expect(status.textContent).toBe("Example Space Agency doesn't accept this key right now. · Expires 31 Mar 2027");
    expect(status.classList.contains('warn')).toBe(true);
    expect(popup()!.querySelector('.catalogue-key-remove')).not.toBeNull();
  });

  it('says a key deleted past the day the user gave expired, not rejected (M5-47 H11)', async () => {
    stored = [keyDocument({ status: 'none', rejected: true, expires_on: '2026-01-31', checked_at: null, stored: null })];
    await act(async () => useAccountStore.getState().loadKeys());
    click(action('Keyed radar'));
    expect(popup()!.querySelector('.catalogue-key-status')!.textContent).toBe('Key for Example Space Agency expired. Enter a new one.');
  });

  // The knob in each state of the key (Otto, 23.12.2026): the label, the lock inside it and its colour, the tooltip.
  it.each([
    [{ status: 'unchecked' }, 'Update key', 'Key stored, not checked yet', true, 'pending'],
    [{ status: 'unconfirmed' }, 'Update key', 'Key stored, not confirmed yet', true, 'pending'],
    [{ status: 'valid' }, 'Update key', 'Key for Example Space Agency is valid', true, 'valid'],
    [{ status: 'unavailable' }, 'Update key', "Example Space Agency doesn't accept this key right now", false, 'refused'],
    [{ status: 'invalid' }, 'Update key', 'Key rejected – click to renew', false, 'refused'],
    [{ status: 'expired' }, 'Update key', 'Key expired – click to renew', false, 'refused'],
    [{ status: 'none', rejected: true, expires_on: null, checked_at: null, stored: null }, 'Update key', 'Key rejected – click to renew', false, 'refused'],
    [{ status: 'none', rejected: true, expires_on: '2026-01-31', checked_at: null, stored: null }, 'Update key', 'Key expired – click to renew', false, 'refused'],
    [{ status: 'none', expires_on: null, checked_at: null, stored: null }, 'Unlock', 'Needs a key from Example Space Agency', false, 'none'],
  ])('shows the status %o in the knob', async (status, label, text, open, tone) => {
    stored = [keyDocument(status)];
    await act(async () => useAccountStore.getState().loadKeys());
    expect(lock('Keyed radar').textContent).toBe(label);
    expect(lock('Keyed radar').getAttribute('data-tip')).toBe(text);
    expect(lockOpen('Keyed radar')).toBe(open);
    expect(['none', 'pending', 'valid', 'refused'].filter((t) => lock('Keyed radar').classList.contains(t))).toEqual([tone]);
  });

  it('says "Update key" in the form of a stored key, which shows its status and replaces it', async () => {
    stored = [keyDocument()];
    await act(async () => useAccountStore.getState().loadKeys());
    click(action('Keyed radar'));
    expect(unlock().textContent).toBe('Update key');
    expect(popup()!.querySelector('.catalogue-key-status')!.textContent).toBe('Key for Example Space Agency is valid · Expires 31 Mar 2027');
    type(field('access_key_id'), ID);
    type(field('secret_access_key'), SECRET);
    click(unlock());
    await act(async () => {});
    expect(sent.filter((r) => r.method === 'PUT').map((r) => r.url)).toEqual(['/keys/example']);
    expect(popup()!.querySelector('.catalogue-key-remove')!.textContent).toBe('Remove key');
  });

  it('removes a stored key after its question, Cancel keeping it', async () => {
    stored = [keyDocument()];
    await act(async () => useAccountStore.getState().loadKeys());
    click(action('Keyed radar'));
    const remove = popup()!.querySelector<HTMLElement>('.catalogue-key-remove')!;
    expect(remove.textContent).toBe('Remove key');
    click(remove);
    const dialog = () => document.querySelector<HTMLElement>('[role="alertdialog"]');
    expect(dialog()!.querySelector('h2')!.textContent).toBe('Remove the key for Example Space Agency?');
    expect(document.activeElement?.textContent).toBe('Cancel');
    click(dialog()!.querySelector<HTMLElement>('.btn:not(.danger)')!);
    expect(dialog()).toBeNull();
    expect(sent.some((r) => r.method === 'DELETE')).toBe(false);
    click(popup()!.querySelector<HTMLElement>('.catalogue-key-remove')!);
    click(dialog()!.querySelector<HTMLElement>('.btn.danger')!);
    await act(async () => {});
    expect(sent.find((r) => r.method === 'DELETE')!.url).toBe('/keys/example');
    expect(lock('Keyed radar').getAttribute('data-tip')).toBe('Needs a key from Example Space Agency');
    expect(popup()!.querySelector('.catalogue-key-remove')).toBeNull();
  });

  it('ends the session on a 401 of api and forgets the statuses', async () => {
    stored = [keyDocument()];
    await act(async () => useAccountStore.getState().loadKeys());
    putAnswer = () => new Response(JSON.stringify({ detail: 'sign in first' }), { status: 401, headers: { 'WWW-Authenticate': 'Session' } });
    click(action('Keyed radar'));
    click(unlock());
    await act(async () => {});
    expect(useAccountStore.getState()).toMatchObject({ state: 'signedOut', sessionEnded: true, keys: {} });
  });
});

describe('the details', () => {
  beforeEach(async () => {
    click(symbol());
    await act(async () => {});
  });

  const value = (label: string) =>
    [...container.querySelectorAll('.catalogue-row-pair')].find((el) => el.querySelector('dt')?.textContent === label)?.querySelector('dd');

  it('ask for a choice until a dataset is clicked', () => {
    expect(container.querySelector('.catalogue-empty')?.textContent).toBe('Choose a dataset to see its details');
    click(entry('Alpha optical').querySelector('.catalogue-entry-name')!);
    expect(container.querySelector('.catalogue-details h3')?.textContent).toBe('Alpha optical');
    expect(entry('Alpha optical').getAttribute('aria-current')).toBe('true');
  });

  it('show the rows in the order of a STAC browser, "—" where the collection carries nothing', () => {
    click(entry('Alpha optical').querySelector('.catalogue-entry-name')!);
    const labels = [...container.querySelectorAll('.catalogue-row-pair dt')].map((dt) => dt.textContent);
    expect(labels).toEqual([
      'Description', 'Provider', 'Source', 'License', 'Attribution', 'Spatial extent', 'Temporal extent', 'Resolution',
      'Bands', 'Data region', 'Citation', 'Last checked', 'Maturity', 'Processing', 'Quick processing',
    ]);
    expect(value('Provider')?.textContent).toBe('—');
    expect(value('Spatial extent')?.textContent).toBe('180° W – 180° E · 60° S – 84° N');
    expect(value('Temporal extent')?.textContent).toBe('2020-01-01 – today');
    expect(value('Last checked')?.textContent).toBe('—');
  });

  it('show the bands as a table Band | Description | Unit, without a text around it (M5-59)', () => {
    click(entry('Relief model').querySelector('.catalogue-entry-name')!);
    const table = value('Bands')!.querySelector('table.catalogue-bands')!;
    expect([...table.querySelectorAll('thead th')].map((th) => th.textContent)).toEqual(['Band', 'Description', 'Unit']);
    expect([...table.querySelectorAll('tbody tr')].map((tr) => [...tr.children].map((cell) => cell.textContent))).toEqual([
      ['data', 'Surface height (DSM)', 'm'],
      ['raw', 'Raw counts', 'DN, uncalibrated digital numbers'],
      ['ratio', 'Share', '–'],
    ]);
    expect(value('Bands')!.querySelectorAll('p, .hint')).toHaveLength(0);
  });

  it('show the classes of a band under the bands: the band as heading, Value | Class | Colour, a swatch and the hex (M5-62)', () => {
    click(entry('Relief model').querySelector('.catalogue-entry-name')!);
    const tables = value('Bands')!.querySelectorAll('table');
    expect(tables).toHaveLength(2);
    const classes = value('Bands')!.querySelector('table.catalogue-classes')!;
    expect(classes.querySelector('caption')?.textContent).toBe('raw');
    expect([...classes.querySelectorAll('thead th')].map((th) => th.textContent)).toEqual(['Value', 'Class', 'Colour']);
    expect([...classes.querySelectorAll('tbody tr')].map((tr) => [...tr.children].map((cell) => cell.textContent))).toEqual([
      ['1', 'Low', '#1f77b4'],
      ['2', 'High', '#ff7f0e'],
    ]);
    const swatches = [...classes.querySelectorAll<HTMLElement>('.class-swatch')];
    expect(swatches.map((swatch) => swatch.style.background)).toEqual(['rgb(31, 119, 180)', 'rgb(255, 127, 14)']);
    expect(value('Bands')!.querySelectorAll('p, .hint')).toHaveLength(0);
  });

  it('show no table of classes for a dataset whose bands have none', () => {
    click(entry('Alpha optical').querySelector('.catalogue-entry-name')!);
    expect(container.querySelector('table.catalogue-classes')).toBeNull();
  });

  it('keep "—" and no table where a dataset has no bands', () => {
    click(entry('Alpha optical').querySelector('.catalogue-entry-name')!);
    expect(value('Bands')!.querySelector('table')).toBeNull();
    expect(value('Bands')!.textContent).toBe('—');
  });

  it('say "Not checked yet" behind the (i) of "Last checked"', () => {
    click(entry('Alpha optical').querySelector('.catalogue-entry-name')!);
    const row = [...container.querySelectorAll('.catalogue-row-pair')].find((el) => el.querySelector('dt')?.textContent === 'Last checked')!;
    expect(row.querySelector('.tip')?.getAttribute('data-tip')).toBe('Not checked yet');
  });

  it('show a red health check with a warning at "Last checked", and keep the dataset in the list (M5-24)', () => {
    click(entry('Relief model').querySelector('.catalogue-entry-name')!);
    expect(value('Last checked')?.textContent).toBe('2026-11-28 · failed');
    const row = [...container.querySelectorAll('.catalogue-row-pair')].find((el) => el.querySelector('dt')?.textContent === 'Last checked')!;
    expect(row.querySelector('.tip.warn')?.getAttribute('data-tip')).toBe('range: answered 200, not 206\nLast passed 2026-11-27');
    expect(entry('Relief model')).toBeTruthy();
  });

  it('put the note of a prototype source behind a warning at the title', () => {
    click(entry('Prototype source').querySelector('.catalogue-entry-name')!);
    expect(container.querySelector('.catalogue-title .tip.warn')?.getAttribute('data-tip')).toBe('The terms of reuse are not published');
  });

  it('go back to the list with "Back"', () => {
    click(entry('Alpha optical').querySelector('.catalogue-entry-name')!);
    expect(catalogueWindow()!.classList.contains('showing-details')).toBe(true);
    click(container.querySelector('.catalogue-back')!);
    expect(catalogueWindow()!.classList.contains('showing-details')).toBe(false);
    expect(container.querySelector('.catalogue-details')).toBeNull();
  });
});

describe('a listed entry in the details', () => {
  beforeEach(async () => {
    click(symbol());
    await act(async () => {});
    click(entry('Gauges of the Danube').querySelector('.catalogue-entry-name')!);
  });

  const labels = () => [...container.querySelectorAll('.catalogue-row-pair dt')].map((dt) => dt.textContent);
  const value = (label: string) =>
    [...container.querySelectorAll('.catalogue-row-pair')].find((el) => el.querySelector('dt')?.textContent === label)?.querySelector('dd');

  // UI-12 (1): the keywords stay in the registry, the API and the text a search reads, not in the details.
  it('show its source and no row of keywords, nor rows that belong to display or processing', () => {
    expect(labels()).not.toContain('Keywords');
    expect(value('Source')?.querySelector('a')?.getAttribute('href')).toBe('https://data.example.org/gauges');
    expect(labels()).not.toContain('Bands');
    expect(labels()).not.toContain('Processing');
    expect(labels()).not.toContain('Quick processing');
  });

  it('carry no mark at the title', () => {
    expect(container.querySelector('.catalogue-title .badge')).toBeNull();
  });
});

// A3: a listed entry whose map image may be shown carries `earthx:display`; "Show on map" puts its layer on the map.
describe('a listed entry with a map image', () => {
  const DISPLAY = { kind: 'map_wms', tier: 'display', attribution: 'Example Survey', legend: true, bounds: [6, 47, 15, 55], min_zoom: 4, max_zoom: 18 };

  beforeEach(async () => {
    vi.stubGlobal('fetch', backend([...COLLECTIONS, listed('rivers', 'Rivers map', 'water', { 'earthx:display': DISPLAY })]).fetchStub);
    act(() => useAppStore.setState({ layers: [] }));
    click(symbol());
    await act(async () => {});
  });

  const buttons = (title: string) => [...entry(title).querySelectorAll<HTMLElement>('.catalogue-action')].map((el) => el.textContent);

  // A12e (F4): a WMS has "Add" in the group "WMS" and in the group of its theme alike.
  it('offers "Show on map" beside its source, and only there, with "Add" for a WMS in either group', () => {
    const rows = [...container.querySelectorAll<HTMLElement>('.catalogue-entry')].filter((el) => el.querySelector('.catalogue-entry-title')?.textContent === 'Rivers map');
    expect(rows.map((row) => row.closest('.catalogue-group')?.getAttribute('aria-label'))).toEqual(['WMS', 'Water and sea']);
    for (const row of rows) expect([...row.querySelectorAll('.catalogue-action')].map((el) => el.textContent)).toEqual(['Show on map', 'Source', 'Add']);
    expect(buttons('Gauges of the Danube')).toEqual(['Source']);
  });

  it('puts one layer "Map image" on the map, and shows it again rather than twice', () => {
    click(action('Rivers map'));
    const [layer] = useAppStore.getState().layers;
    expect(layer.derived).toBe('map_image');
    expect(layer.overlays[0]).toMatchObject({ kind: 'raster', tileUrl: '/listed/rivers/map/{z}/{x}/{y}', minZoom: 4, maxZoom: 18, attribution: 'Example Survey' });
    act(() => useAppStore.getState().toggleLayerVisible(layer.id));
    click(action('Rivers map'));
    expect(useAppStore.getState().layers).toHaveLength(1);
    expect(useAppStore.getState().layers[0].visible).toBe(true);
  });
});

// A20: while WMS is off the catalogue lists its entries as before A1: no group "WMS", no "Add", no "Show on map" for a WMS.
describe('the catalogue while WMS is off (A20)', () => {
  const WMS = { kind: 'map_wms', tier: 'display', legend: true, bounds: [6, 47, 15, 55] };
  const rivers = () => entry('Rivers map');

  async function open(pool: Collection[]) {
    vi.stubGlobal('fetch', backend(pool).fetchStub);
    act(() => useAppStore.setState({ wmsEnabled: false, wmsAdded: [], wmsPickedIds: [], mapImagesAdded: true, mapImagesPicked: false, layers: [] }));
    click(symbol());
    await act(async () => {});
  }

  it('has no group "WMS", no row "WMS" and no word of it', async () => {
    await open([...COLLECTIONS, listed('rivers', 'Rivers map', 'water')]);
    expect(container.querySelector('section[aria-label="WMS"]')).toBeNull();
    expect(groupNames()).not.toContain('WMS');
    expect(container.querySelector('.catalogue-list')?.textContent).not.toContain('WMS');
    expect([...rivers().querySelectorAll('.catalogue-action')].map((el) => el.textContent)).toEqual(['Source']);
  });

  it('gives a WMS that a backend still names neither "Add" nor "Show on map", and keeps its "Source"', async () => {
    await open([...COLLECTIONS, listed('rivers', 'Rivers map', 'water', { 'earthx:display': WMS })]);
    expect([...rivers().querySelectorAll('.catalogue-action')].map((el) => el.textContent)).toEqual(['Source']);
    expect(container.querySelector('section[aria-label="WMS"]')).toBeNull();
  });

  it('brings group and actions back where the switch is on', async () => {
    await open([...COLLECTIONS, listed('rivers', 'Rivers map', 'water', { 'earthx:display': WMS })]);
    act(() => useAppStore.setState({ wmsEnabled: true }));
    await act(async () => {});
    expect(groupNames()[0]).toBe('WMS');
    expect([...rivers().querySelectorAll('.catalogue-action')].map((el) => el.textContent)).toEqual(['Show on map', 'Source', 'Add']);
  });
});

// A12e (E3, F4, F5): the group "WMS" lists the entries with a WMS block, each with "Add" or "Remove", "Show on map" and "Source".
describe('the group "WMS" (A12e)', () => {
  const WMS = { kind: 'map_wms', tier: 'display', legend: true, bounds: [6, 47, 15, 55] };
  const group = () => container.querySelector<HTMLElement>('section[aria-label="WMS"]')!;
  const titles = () => [...group().querySelectorAll('.catalogue-entry-title')].map((el) => el.textContent);
  const addOf = (row: Element) => [...row.querySelectorAll<HTMLButtonElement>('button.catalogue-action')].at(-1)!;
  let stub: ReturnType<typeof backend>;

  beforeEach(async () => {
    stub = backend([
      ...COLLECTIONS,
      listed('rivers', 'Rivers map', 'water', { 'earthx:display': WMS }),
      listed('soils', 'Soil map', 'geology_soil', { 'earthx:display': WMS, 'earthx:listing': { publisher: 'Example Office' }, links: [] } as Partial<Collection>),
      listed('tiles', 'Tiled map', 'water', { 'earthx:display': { ...WMS, kind: 'map_wmts' } }),
    ]);
    vi.stubGlobal('fetch', stub.fetchStub);
    act(() => useAppStore.setState({ wmsAdded: [], wmsPickedIds: [], mapImagesAdded: true, mapImagesPicked: false }));
    click(symbol());
    await act(async () => {});
  });

  it('holds the row "WMS" and then the entries with a WMS block, by title, with their count', () => {
    expect(titles()).toEqual(['WMS', 'Rivers map', 'Soil map']);
    expect(group().querySelector('.catalogue-group-count')?.textContent).toBe('2');
  });

  it('has "Show on map", "Source" where the entry has one, and "Add" at each entry', () => {
    const rows = [...group().querySelectorAll('.catalogue-entry')].slice(1);
    expect(rows.map((row) => [...row.querySelectorAll('.catalogue-action')].map((el) => el.textContent))).toEqual([
      ['Show on map', 'Source', 'Add'],
      ['Show on map', 'Add'],
    ]);
    expect(addOf(rows[0]).getAttribute('aria-label')).toBe('Add Rivers map');
    expect(addOf(rows[0]).getAttribute('data-tip')).toBe('Add to Search and area');
  });

  it('gives no "Add" to a map image of another kind', () => {
    expect([...entry('Tiled map').querySelectorAll('.catalogue-action')].map((el) => el.textContent)).toEqual(['Show on map', 'Source']);
  });

  it('"Add" puts the entry into "Search and area" without picking it, remembers it, and turns into "Remove" in every group', () => {
    click(addOf(entry('Rivers map')));
    expect(useAppStore.getState()).toMatchObject({ wmsAdded: [{ id: 'rivers', title: 'Rivers map' }], wmsPickedIds: [] });
    expect(JSON.parse(localStorage.getItem('earthx.wms')!)).toEqual([{ id: 'rivers', title: 'Rivers map' }]);
    const rows = [...container.querySelectorAll('.catalogue-entry')].filter((el) => el.querySelector('.catalogue-entry-title')?.textContent === 'Rivers map');
    expect(rows).toHaveLength(2);
    for (const row of rows) expect(addOf(row).textContent).toBe('Remove');
  });

  it('"Remove" takes it out and unpicks it; locked with its reason while a search with it runs', () => {
    act(() => useAppStore.setState({ wmsAdded: [{ id: 'rivers', title: 'Rivers map' }], wmsPickedIds: ['rivers'], searching: true }));
    const remove = () => addOf(entry('Rivers map'));
    expect(remove().getAttribute('aria-disabled')).toBe('true');
    expect(remove().getAttribute('data-tip')).toBe('Wait until the search is finished');
    click(remove());
    expect(useAppStore.getState().wmsAdded).toHaveLength(1);
    act(() => useAppStore.setState({ searching: false }));
    click(remove());
    expect(useAppStore.getState()).toMatchObject({ wmsAdded: [], wmsPickedIds: [] });
    expect(remove().textContent).toBe('Add');
  });

  it('locks "Add" with its reason at 1,000 single WMS and still lets one of them be removed', () => {
    const many = Array.from({ length: 1000 }, (_, i) => ({ id: `wms-${i}`, title: `WMS ${i}` }));
    act(() => useAppStore.setState({ wmsAdded: many }));
    const add = addOf(entry('Rivers map'));
    expect(add.textContent).toBe('Add');
    expect(add.getAttribute('aria-disabled')).toBe('true');
    expect(add.getAttribute('data-tip')).toBe('At most 1,000 WMS in Search and area');
    click(add);
    expect(useAppStore.getState().wmsAdded).toHaveLength(1000);
    act(() => useAppStore.setState({ wmsAdded: [...many.slice(1), { id: 'rivers', title: 'Rivers map' }] }));
    const remove = addOf(entry('Rivers map'));
    expect(remove.textContent).toBe('Remove');
    expect(remove.hasAttribute('aria-disabled')).toBe(false);
    click(remove);
    expect(useAppStore.getState().wmsAdded).toHaveLength(999);
    expect(addOf(entry('Rivers map')).hasAttribute('aria-disabled')).toBe(false);
  });

  it('stays with "Addable only", while the other listed entries go', async () => {
    act(() => useAppStore.setState({ catalogueFilter: { bySearchPanel: false, addableOnly: true, region: '', from: '', to: '', category: '' } }));
    await act(async () => {});
    expect(titles()).toEqual(['WMS', 'Rivers map', 'Soil map']);
    expect(entryTitles()).not.toContain('Gauges of the Danube');
    expect(entryTitles()).not.toContain('Rivers map');
  });

  it('asks with the AOI and the period of the search panel where "Filter by search panel" is on', async () => {
    const aoi: GeoJSON.Polygon = { type: 'Polygon', coordinates: [[[10, 50], [10.4, 50], [10.2, 50.3], [10, 50]]] };
    stub.bodies.length = 0;
    act(() =>
      useAppStore.setState({
        aoi,
        dateFrom: '2019-01-01',
        dateTo: '2019-06-30',
        catalogueFilter: { bySearchPanel: true, addableOnly: false, region: '', from: '', to: '', category: '' },
      }),
    );
    await act(async () => {});
    expect(stub.bodies.filter((b) => 'display' in b)).toEqual([
      { display: ['wms'], limit: 50, intersects: aoi, datetime: '2019-01-01T00:00:00Z/2019-06-30T23:59:59Z' },
    ]);
  });

  it('says so where a page cannot be loaded, and keeps the row "WMS"', async () => {
    act(() => useAppStore.setState({ catalogueOpen: false }));
    vi.stubGlobal('fetch', vi.fn(async () => new Response('{"detail":"broken"}', { status: 500 })));
    click(symbol());
    await act(async () => {});
    expect(titles()).toEqual(['WMS']);
    expect(group().querySelector('.catalogue-error')?.textContent).toMatch(/^Could not load/u);
  });
});

// A4: a listed entry whose vector tiles may be shown carries `earthx:display` of kind `vector`; "Show on map" puts its layer on the map and reads its
// style once.
describe('a listed entry with vector tiles', () => {
  const DISPLAY = { kind: 'vector', tier: 'display', attribution: 'Example Survey', legend: true, bounds: [6, 47, 15, 55], min_zoom: 4, max_zoom: 14 };
  const STYLE = { version: 1, layer: 'data', geometry: 'polygon', colour: 5, classes: { column: 'art', values: [{ value: 'Wald', colour: 5 }] } };
  let styleRequests: string[];

  beforeEach(async () => {
    const { fetchStub } = backend([...COLLECTIONS, listed('land', 'Land use', 'land_cover', { 'earthx:display': DISPLAY })]);
    styleRequests = [];
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const path = new URL(String(input), 'http://test').pathname;
        if (!path.startsWith('/listed/')) return fetchStub(input, init);
        styleRequests.push(path);
        return new Response(JSON.stringify(STYLE), { status: 200 });
      }),
    );
    act(() => useAppStore.setState({ layers: [], notice: null }));
    click(symbol());
    await act(async () => {});
  });

  const buttons = (title: string) => [...entry(title).querySelectorAll<HTMLElement>('.catalogue-action')].map((el) => el.textContent);

  it('offers "Show on map" beside its source, and only there', () => {
    expect(buttons('Land use')).toEqual(['Show on map', 'Source']);
    expect(buttons('Gauges of the Danube')).toEqual(['Source']);
  });

  it('puts one layer on the map with its style, and shows it again rather than twice', async () => {
    click(action('Land use'));
    await act(async () => {});
    const [layer] = useAppStore.getState().layers;
    expect(layer.derived).toBe('vector');
    expect(layer.overlays[0]).toMatchObject({ kind: 'vector', tileUrl: '/listed/land/vector/{z}/{x}/{y}.mvt', minZoom: 4, maxZoom: 14, attribution: 'Example Survey', style: { layer: 'data', geometry: 'polygon' } });
    act(() => useAppStore.getState().toggleLayerVisible(layer.id));
    click(action('Land use'));
    await act(async () => {});
    expect(useAppStore.getState().layers).toHaveLength(1);
    expect(useAppStore.getState().layers[0].visible).toBe(true);
    expect(styleRequests).toEqual(['/listed/land/style']);
  });
});

describe('paging', () => {
  const many = Array.from({ length: 120 }, (_, i) => listed(`entry-${String(i).padStart(3, '0')}`, `Entry ${String(i).padStart(3, '0')}`, 'nature'));

  it('loads a group a page at a time, the next one when the end of the group shows, until the last', async () => {
    const { fetchStub, requests } = backend([...COLLECTIONS, ...many]);
    vi.stubGlobal('fetch', fetchStub);
    click(symbol());
    await act(async () => {});
    const nature = () => [...container.querySelectorAll('.catalogue-group')].find((g) => g.getAttribute('aria-label') === 'Nature and environment')!;
    const titles = () => [...nature().querySelectorAll('.catalogue-entry-title')].map((el) => el.textContent);
    expect(titles()).toHaveLength(50);
    expect(nature().querySelector('.catalogue-group-count')?.textContent).toBe('120');
    await scrollToEnds();
    expect(titles()).toHaveLength(100);
    await scrollToEnds();
    expect(titles()).toEqual(many.map((c) => c.title));
    expect(nature().querySelector('.catalogue-more')).toBeNull();
    const pages = requests.filter((p) => p.get('category') === 'nature');
    expect(pages.map((p) => [p.get('limit'), p.get('token')])).toEqual([['50', null], ['50', '50'], ['50', '100']]);
  });

  it('asks for every group by its category, never for the whole list', async () => {
    const { fetchStub, requests } = backend(COLLECTIONS);
    vi.stubGlobal('fetch', fetchStub);
    click(symbol());
    await act(async () => {});
    const asked = requests.map((p) => p.get('category')).filter((c): c is string => c !== null);
    expect(new Set(asked)).toEqual(new Set([
      'optical', 'radar', 'elevation', 'land_cover', 'weather_climate', 'water', 'nature', 'geology_soil', 'boundaries',
      'infrastructure', 'population', 'agriculture', 'other',
    ]));
    expect(requests.every((p) => p.has('category') || p.get('entry') === 'full' || p.get('display') === 'wms')).toBe(true);
    // The group "WMS" asks once, for the blocks of a WMS (A12e).
    expect(requests.filter((p) => p.has('display')).map((p) => [p.get('display'), p.get('limit'), p.has('category')])).toEqual([['wms', '50', false]]);
  });

  it('says so in the group where a page cannot be loaded, and keeps what it has', async () => {
    const { fetchStub } = backend([...COLLECTIONS, ...many]);
    vi.stubGlobal('fetch', fetchStub);
    click(symbol());
    await act(async () => {});
    vi.stubGlobal('fetch', vi.fn(async () => new Response('{"detail":"broken"}', { status: 500 })));
    await scrollToEnds();
    const nature = [...container.querySelectorAll('.catalogue-group')].find((g) => g.getAttribute('aria-label') === 'Nature and environment')!;
    expect(nature.querySelectorAll('.catalogue-entry-title')).toHaveLength(50);
    expect(nature.querySelector('.catalogue-error')?.textContent).toMatch(/^Could not load/u);
  });
});


describe('the filters (Otto, 16.11.2026)', () => {
  const change = (el: HTMLInputElement | HTMLSelectElement, value: string) =>
    act(() => {
      const setter = Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el), 'value')!.set!;
      setter.call(el, value);
      el.dispatchEvent(new Event(el instanceof HTMLSelectElement ? 'change' : 'input', { bubbles: true }));
    });
  const filtersButton = () => container.querySelector<HTMLButtonElement>('.catalogue-head .catalogue-filters-btn')!;
  const popup = () => document.querySelector<HTMLElement>('.catalogue-filters-popup');
  const panelSwitch = () => popup()!.querySelector<HTMLInputElement>('input[role="switch"]')!;
  const select = (label: string) => popup()?.querySelector<HTMLSelectElement>(`select[aria-label="${label}"]`) ?? null;
  const day = (label: string) => popup()?.querySelector<HTMLInputElement>(`input[aria-label="${label}"]`) ?? null;
  const clear = (label: string) => popup()?.querySelector<HTMLButtonElement>(`button[aria-label="${label}"]`) ?? null;
  const aoi = { type: 'Polygon', coordinates: [[[7, 46], [8, 46], [8, 47], [7, 47], [7, 46]]] } as GeoJSON.Geometry;
  let stub: ReturnType<typeof backend>;

  beforeEach(async () => {
    stub = backend(COLLECTIONS);
    vi.stubGlobal('fetch', stub.fetchStub);
    click(symbol());
    await act(async () => {});
  });

  const openFilters = async () => {
    click(filtersButton());
    await act(async () => {});
  };

  it('are a button "Filters" in the head that opens a pop-up, not a row of their own', async () => {
    expect(container.querySelector('.catalogue-head + .catalogue-filters')).toBeNull();
    expect(filtersButton().textContent).toBe('Filters');
    expect(filtersButton().getAttribute('aria-expanded')).toBe('false');
    await openFilters();
    expect(filtersButton().getAttribute('aria-expanded')).toBe('true');
    expect(popup()!.querySelector('label')?.textContent).toBe('Filter by search panel');
    expect([...popup()!.querySelectorAll('select')].map((s) => s.getAttribute('aria-label'))).toEqual(['Region', 'Category']);
    expect([...popup()!.querySelectorAll('.date-field input')].map((i) => i.getAttribute('aria-label'))).toEqual(['From date', 'To date']);
  });

  it('give every field an "×" to empty it while it has a value', async () => {
    await openFilters();
    expect(clear('Clear region')).toBeNull();
    change(select('Region')!, 'DE-BY');
    change(day('From date')!, '2020-01-01');
    change(day('To date')!, '2020-12-31');
    change(select('Category')!, 'water');
    for (const label of ['Clear region', 'Clear from date', 'Clear to date', 'Clear category']) {
      click(clear(label)!);
    }
    await act(async () => {});
    expect(useAppStore.getState().catalogueFilter).toEqual({ bySearchPanel: false, addableOnly: false, region: '', from: '', to: '', category: '' });
  });

  // UI-12 (7): "Addable only" stands in the pop-up like every other filter and goes with its "×"; it asks for the full entries only.
  it('have "Addable only", which asks for the full entries only, counts on the button and goes with its "×"', async () => {
    await openFilters();
    const addable = () => popup()!.querySelector<HTMLInputElement>('.catalogue-addable input[role="switch"]')!;
    expect(addable().checked).toBe(false);
    expect(clear('Clear addable only')).toBeNull();
    stub.bodies.length = 0;
    click(addable());
    await act(async () => {});
    expect(useAppStore.getState().catalogueFilter.addableOnly).toBe(true);
    expect(filtersButton().textContent).toBe('Filters · 1');
    expect(stub.bodies.length).toBeGreaterThan(0);
    // The group "WMS" stays, asked without `entry=full` (A12e, F5).
    expect(stub.bodies.filter((b) => !('display' in b)).every((b) => b.entry === 'full')).toBe(true);
    expect(stub.bodies.filter((b) => 'display' in b)).toEqual([{ display: ['wms'], limit: 50 }]);
    expect(groupNames()[0]).toBe('WMS');
    stub.bodies.length = 0;
    click(clear('Clear addable only')!);
    await act(async () => {});
    expect(useAppStore.getState().catalogueFilter.addableOnly).toBe(false);
    expect(filtersButton().textContent).toBe('Filters');
    expect(stub.bodies.length).toBeGreaterThan(0);
    expect(stub.bodies.some((b) => 'entry' in b)).toBe(false);
  });

  it('count what is set on the button, like "Advanced search"', async () => {
    await openFilters();
    change(select('Region')!, 'DE-BY');
    change(select('Category')!, 'water');
    expect(filtersButton().textContent).toBe('Filters · 2');
  });

  it('lock "Filter by search panel" without an AOI in the search panel, with the reason, and leave it off', async () => {
    await openFilters();
    expect(panelSwitch().getAttribute('aria-disabled')).toBe('true');
    expect(panelSwitch().closest('label')?.getAttribute('data-tip')).toBe('Draw an AOI to use this filter');
    click(panelSwitch());
    expect(useAppStore.getState().catalogueFilter.bySearchPanel).toBe(false);
  });

  it('take AOI and period of the search panel once the switch is on, and hide region and from/to', async () => {
    act(() => useAppStore.setState({ aoi, dateFrom: '2019-01-01', dateTo: '2019-06-30' }));
    await openFilters();
    change(select('Region')!, 'DE-BY');
    await act(async () => {});
    stub.bodies.length = 0;
    click(panelSwitch());
    await act(async () => {});
    expect(panelSwitch().checked).toBe(true);
    expect(select('Region')).toBeNull();
    expect(day('From date')).toBeNull();
    expect(day('To date')).toBeNull();
    expect(select('Category')).not.toBeNull();
    expect(stub.bodies.length).toBeGreaterThan(0);
    for (const body of stub.bodies) {
      expect(body.intersects).toEqual(aoi);
      expect(body.datetime).toBe('2019-01-01T00:00:00Z/2019-06-30T23:59:59Z');
      expect(body.region).toBeUndefined();
    }
    expect(filtersButton().textContent).toBe('Filters · 1');
  });

  it('keep the switch on for the session, and fall back to region and from/to when the AOI goes', async () => {
    act(() => useAppStore.setState({ aoi }));
    await openFilters();
    click(panelSwitch());
    click(symbol());
    click(symbol());
    await act(async () => {});
    await openFilters();
    expect(panelSwitch().checked).toBe(true);
    act(() => useAppStore.setState({ aoi: null }));
    await act(async () => {});
    expect(panelSwitch().checked).toBe(false);
    expect(panelSwitch().getAttribute('aria-disabled')).toBe('true');
    expect(select('Region')).not.toBeNull();
  });

  it('offer the regions, states with their subdivisions after them, and ask with the one chosen', async () => {
    await openFilters();
    expect([...select('Region')!.options].map((o) => o.textContent)).toEqual(['All regions', 'Austria', 'Germany', '   Bayern']);
    stub.bodies.length = 0;
    change(select('Region')!, 'DE-BY');
    await act(async () => {});
    expect(stub.bodies.every((b) => JSON.stringify(b.region) === '["DE-BY"]')).toBe(true);
    expect(categoryNames()).toEqual([]);
    expect(container.querySelector('.catalogue-list .hint')?.textContent).toBe('No datasets to show');
  });

  it('ask with the period of the two days, either end open', async () => {
    await openFilters();
    change(day('From date')!, '2020-01-01');
    await act(async () => {});
    expect(stub.bodies.at(-1)?.datetime).toBe('2020-01-01T00:00:00Z/..');
    change(day('To date')!, '2020-12-31');
    await act(async () => {});
    expect(stub.bodies.at(-1)?.datetime).toBe('2020-01-01T00:00:00Z/2020-12-31T23:59:59Z');
    expect(day('From date')!.getAttribute('max')).toBe('2020-12-31');
    expect(day('To date')!.getAttribute('min')).toBe('2020-01-01');
  });

  it('show only the group of the category chosen', async () => {
    await openFilters();
    expect([...select('Category')!.options].map((o) => o.textContent)).toEqual(['All categories', ...CATEGORIES.map((c) => c.title)]);
    change(select('Category')!, 'water');
    await act(async () => {});
    expect(categoryNames()).toEqual(['Water and sea']);
    expect(stub.bodies.filter((b) => 'display' in b).at(-1)).toMatchObject({ display: ['wms'], category: 'water' });
    change(select('Category')!, '');
    await act(async () => {});
    expect(categoryNames()).toEqual(['Optical imagery', 'Radar', 'Elevation', 'Water and sea', 'Other']);
  });
});

describe('the search field (Otto, 16.11.2026)', () => {
  const field = () => container.querySelector<HTMLInputElement>('.catalogue-head .catalogue-search input')!;
  const type = async (text: string) => {
    act(() => {
      const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!;
      setter.call(field(), text);
      field().dispatchEvent(new Event('input', { bubbles: true }));
    });
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 350));
    });
    await act(async () => {});
  };
  let stub: ReturnType<typeof backend>;

  beforeEach(async () => {
    stub = backend(COLLECTIONS);
    vi.stubGlobal('fetch', stub.fetchStub);
    click(symbol());
    await act(async () => {});
  });

  it('stands in the head beside "Filters", with a magnifier, a placeholder and no "×" while empty', () => {
    const tools = container.querySelector('.catalogue-head .catalogue-tools')!;
    expect(tools.querySelector('.catalogue-search svg')).not.toBeNull();
    expect(field().getAttribute('placeholder')).toBe('Search datasets');
    expect(field().getAttribute('maxlength')).toBe('200');
    expect(tools.querySelector('.catalogue-search .clear-btn')).toBeNull();
    expect(tools.lastElementChild?.classList.contains('catalogue-filters-btn')).toBe(true);
  });

  it('shows the hits in the order of the search instead of the groups, and asks with q', async () => {
    await type('optical');
    expect(groupNames()).toEqual([]);
    expect([...container.querySelectorAll('.catalogue-hits .catalogue-entry-title')].map((e) => e.textContent)).toEqual(['Alpha optical', 'Beta optical']);
    expect(stub.bodies.at(-1)).toMatchObject({ q: 'optical' });
  });

  it('asks only once the typing stops', async () => {
    stub.bodies.length = 0;
    act(() => {
      const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!;
      for (const text of ['o', 'op', 'opt']) {
        setter.call(field(), text);
        field().dispatchEvent(new Event('input', { bubbles: true }));
      }
    });
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 350));
    });
    expect(stub.bodies.filter((b) => 'q' in b).map((b) => b.q)).toEqual(['opt']);
  });

  it('keeps the filters: the category and the period go with the text', async () => {
    act(() => useAppStore.setState({ catalogueFilter: { bySearchPanel: false, addableOnly: false, region: '', from: '2020-01-01', to: '', category: 'optical' } }));
    await type('optical');
    expect(stub.bodies.at(-1)).toMatchObject({ q: 'optical', category: 'optical', datetime: '2020-01-01T00:00:00Z/..' });
  });

  it('says so where nothing matches, and brings the groups back with its "×"', async () => {
    await type('nothing like this');
    expect(container.querySelector('.catalogue-list .hint')?.textContent).toBe('No datasets to show');
    click(container.querySelector('.catalogue-search .clear-btn')!);
    await act(async () => {});
    expect(field().value).toBe('');
    expect(groupNames()).toEqual(['WMS', 'Optical imagery', 'Radar', 'Elevation', 'Water and sea', 'Other']);
  });

  it('keeps the text for the session when the window closes and opens again', async () => {
    await type('relief');
    click(symbol());
    click(symbol());
    await act(async () => {});
    expect(field().value).toBe('relief');
    expect([...container.querySelectorAll('.catalogue-hits .catalogue-entry-title')].map((e) => e.textContent)).toEqual(['Relief model']);
  });

  it('loads more hits when their end shows', async () => {
    const many = Array.from({ length: 45 }, (_, i) => collection(`m${i}`, `Match ${String(i).padStart(2, '0')}`, 'optical'));
    vi.stubGlobal('fetch', backend([...COLLECTIONS, ...many]).fetchStub);
    await type('match');
    const hits = () => container.querySelectorAll('.catalogue-hits .catalogue-entry').length;
    expect(hits()).toBe(20);
    await scrollToEnds();
    expect(hits()).toBe(40);
    await scrollToEnds();
    expect(hits()).toBe(45);
  });
});

describe('the count in the head of a group (M5-40 H5)', () => {
  it('says "10,000+" where the API counts no further', async () => {
    const many = Array.from({ length: 10_001 }, (_, i) => listed(`e${i}`, `Entry ${String(i).padStart(5, '0')}`, 'population'));
    vi.stubGlobal('fetch', backend([...COLLECTIONS, ...many]).fetchStub);
    click(symbol());
    await act(async () => {});
    const head = [...container.querySelectorAll('.catalogue-group-head')].find((h) => h.textContent?.includes('Population and society'))!;
    expect(head.querySelector('.catalogue-group-count')?.textContent).toBe('10,000+');
  });
});

describe('without the categories of the backend', () => {
  it('says so instead of showing groups', async () => {
    act(() => useAppStore.setState({ catalogueCategories: [] }));
    click(symbol());
    await act(async () => {});
    expect(categoryNames()).toEqual([]);
    expect(container.querySelector('.catalogue-list .hint')?.textContent).toBe('Could not load the categories');
  });
});
