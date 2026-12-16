// @vitest-environment jsdom
//
// Otto, 27.10.2026 (zu #211): "Hide results" holds. Whatever happens next, no outline, quicklook or crop of a search
// result is on the map; and only the switch changes show/hide, with exceptions: a new search ("Search") shows the
// results, a crop ("Crop to AOI", "Crop and merge to AOI") hides them and unticks the scenes it was made of.
// Changed on 28.10.2026 (zu #221): the ticked scene is no exception any more, "Hide results" hides it too (its tick
// stays), and ticking a scene while the results are hidden shows them (the third exception; unticking changes nothing).
// `mapResults.ts` is the one function that says what is on the map, so the matrix
// asks it, after each thing a user can do, with the results hidden or shown and a scene ticked or not.
// The tests of Otto's own click path fail against the code before: "Clear" did not exist, and leaving a view, a
// crop, a new search and a cleared search all put the switch where they liked.

import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import App from './App';
import { datasetsFrom } from './datasets';
import { bboxToPolygon } from './geoUtils';
import { resultsOnMapOf } from './mapResults';
import { resetJobs, useProcessingStore } from './processingStore';
import { useAppStore } from './store';
import type { Collection, StacItem } from './types';
import { tipOf } from './fixtures/tips';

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

function scene(id: string, day: string): StacItem {
  const bbox: [number, number, number, number] = [10, 50, 11, 51];
  return { id, collection: DATASET, bbox, geometry: bboxToPolygon(bbox), properties: { datetime: `${day}T10:00:00Z` }, assets: {} };
}
const scenes = (prefix: string, n: number, day: string) => Array.from({ length: n }, (_, i) => scene(`${prefix}${i}`, day));
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
const page = (features: StacItem[], next: string | null, extra: Record<string, unknown> = {}) => ({
  features,
  numberReturned: features.length,
  links: next ? [{ rel: 'next', href: '/stac/search', method: 'POST', body: { token: next } }] : [],
  ...extra,
});
// Two days of scenes, and more behind "Load more".
const PAGES: Record<string, ReturnType<typeof page>> = {
  '': page([...scenes('a', 3, '2026-07-24'), ...scenes('b', 2, '2026-07-25')], 'p2', { numberMatched: 8 }),
  p2: page(scenes('c', 3, '2026-07-26'), null),
};

let container: HTMLDivElement;
let root: Root;

const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
  if (url === '/stac/collections?entry=full&limit=1000') return json({ collections: [COLLECTION] });
  if (url === '/stac/search' && init?.method === 'POST') return json(PAGES[(JSON.parse(init.body as string).token as string | undefined) ?? '']);
  return json({ detail: 'not found' }, 404);
});

const state = () => useAppStore.getState();
const click = (el: Element) => act(() => el.dispatchEvent(new MouseEvent('click', { bubbles: true })));
// By its text, or by its tooltip for a button without text (the eye of the results, NM4-59).
const buttonWith = (text: string): HTMLButtonElement => {
  const buttons = [...container.querySelectorAll<HTMLButtonElement>('button')];
  const found = buttons.find((b) => b.textContent?.includes(text)) ?? buttons.find((b) => tipOf(b).includes(text));
  if (!found) throw new Error(`no button "${text}" in ${container.textContent?.slice(0, 200)}`);
  return found;
};
// A button of the actions of the view, in the block at the bottom of the map (UI-13).
const viewButton = (text: string): HTMLButtonElement => {
  const found = [...container.querySelectorAll<HTMLButtonElement>('.view-actions button')].find((b) => b.textContent?.includes(text));
  if (!found) throw new Error(`no button "${text}" in the view`);
  return found;
};
// The red x of the settings bar: it closes the view and drops it, as "Clear" did (Otto, 2.11.2026).
const viewClose = () => container.querySelector<HTMLButtonElement>('aside.inspector .vc-head .close-x')!;
const pinnedLayer = (id: string) => ({ id, name: id, visible: true, opacity: 1, overlays: [], restore: { datasetId: DATASET, itemIds: [], groupItemIds: [], downloaded: {}, appliedRender: {}, selectedIds: [] } }) as never;
const areaClear = () => [...container.querySelectorAll<HTMLButtonElement>('.aoi-extras button')].find((b) => b.textContent?.includes('Clear'))!;
const flush = () => act(async () => { for (let i = 0; i < 40; i++) await Promise.resolve(); });

beforeEach(async () => {
  globalThis.IS_REACT_ACT_ENVIRONMENT = true;
  localStorage.clear();
  sessionStorage.clear();
  resetJobs();
  vi.stubGlobal('fetch', fetchMock);
  container = document.createElement('div');
  document.body.append(container);
  root = createRoot(container);
  act(() => root.render(<App />));
  await flush();
  useAppStore.setState({
    dock: 'controls', datasets: datasetsFrom([COLLECTION]), selectedDatasetIds: [DATASET], datasetId: DATASET, aoi: AOI, dateFrom: '', dateTo: '',
    sections: [], openSectionId: null, items: [], groups: [], selectedIds: [], layers: [], searchContext: null, searching: false, loadingMore: false,
    loadMoreError: null, loadMoreUsed: false, focusMode: false, resultViewLayerId: null, error: null, notice: null, resultsOnMap: true,
  });
  useProcessingStore.setState({ open: false, jobs: [] });
  await act(() => state().runSearch());
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
  resetJobs();
  localStorage.clear();
  vi.unstubAllGlobals();
});

const idsOf = (items: StacItem[]) => items.map((it) => it.id);
// What may be on the map with the results hidden: nothing of the search, the ticked scenes included. The view's own
// scenes are no result.
function expectNothingOnMap() {
  const shown = resultsOnMapOf(state());
  expect(shown.quicklooks).toEqual([]);
  expect(shown.overlay).toEqual([]);
  expect(shown.highlight).toEqual([]);
  for (const id of idsOf(shown.clickable)) expect(state().focusMode && Object.hasOwn(state().downloaded, id)).toBe(true);
}

// A view of the scenes open (the ticked ones, or the open time step), as the bar of the selection opens it.
async function openView(crop = false) {
  await act(() => state().enterFocus(crop));
  expect(state().focusMode).toBe(true);
}

// What each thing a user can do does to the switch and the tick: `switchTo` is what show/hide is afterwards (null: as
// before). The ticks stay but for a new search, a crop included (UI-13 F4 = 1).
interface Effect {
  switchTo?: boolean;
  startsOver?: boolean;
}
const OPERATIONS: [string, () => Promise<void> | void, Effect][] = [
  // "Crop to AOI" and "View whole scene" hide the results (UI-13 F4 = 1, Otto 09.12.2026); the red x of the view leaves them hidden.
  ['the red x of the view', async () => { await openView(); click(viewClose()); }, { switchTo: false }],
  // "Back to search results" shows them (UI-13 F5 = 1, before "Change image", Otto 2.11.2026).
  ['"Back to search results" in the view', async () => { await openView(); click(viewButton('Back to search results')); }, { switchTo: true }],
  ['"Crop to AOI"', () => openView(true), { switchTo: false }],
  ['"View whole scene"', () => openView(false), { switchTo: false }],
  ['"Clear" of the area in the control panel, in a view', async () => { await openView(); act(() => state().setToolMode('none')); act(() => state().reopenControls()); act(() => useAppStore.setState({ dock: 'controls' })); click(areaClear()); }, { switchTo: false }],
  ['"Clear" of the area in the control panel, in a crop', async () => { await openView(true); act(() => state().setToolMode('none')); act(() => state().reopenControls()); act(() => useAppStore.setState({ dock: 'controls' })); click(areaClear()); }, { switchTo: false }],
  ['a layer removed', async () => { await openView(); act(() => state().removeLayer('none')); }, { switchTo: false }],
  ['a change of the basemap', () => void act(() => state().setBasemap('streets')), {}],
  ['a change of the projection', () => void act(() => state().setProjection('globe')), {}],
  ['"Load more"', async () => { await act(() => state().loadMore()); }, { startsOver: true }],
  ['a new search', () => act(() => state().runSearch()), { switchTo: true, startsOver: true }],
];

describe.each([false, true])('with the results on the map: %s', (onMap) => {
  describe.each([false, true])('and a scene ticked: %s', (hasTick) => {
    beforeEach(() => {
      // Ticked first: ticking a scene while the results are hidden would show them.
      act(() => {
        if (hasTick) state().toggleSelected('a0');
        useAppStore.setState({ resultsOnMap: onMap });
      });
    });

    it.each(OPERATIONS)('%s leaves the switch alone but for its exceptions, and with the results hidden nothing is on the map, a ticked scene included', async (_name, run, effect) => {
      const tickBefore = [...state().selectedIds];
      await run();
      await flush();
      const expected = effect.switchTo ?? onMap;
      expect(state().resultsOnMap).toBe(expected);
      if (!expected) expectNothingOnMap();
      // The choice of scenes survives everything but a new search, which starts over.
      if (!effect.startsOver) expect(state().selectedIds).toEqual(tickBefore);
    });
  });
});

describe('a new search shows the results (Otto, 27.10.2026)', () => {
  const searchButton = () => buttonWith('Search');
  beforeEach(() => {
    act(() => useAppStore.setState({ resultsOnMap: false, dock: 'controls' }));
    window.localStorage.setItem('earthx.results', 'hide');
  });

  it('"Search" in the control menu puts "Show results" back, in the store and in the browser', async () => {
    click(searchButton());
    await flush();
    expect(state().resultsOnMap).toBe(true);
    expect(window.localStorage.getItem('earthx.results')).toBe('show');
  });

  it('so does a search for a scene by its name', async () => {
    act(() => useAppStore.setState({ sceneNameQuery: 'S2B_MSIL2A_X' }));
    await act(() => state().findSceneByName());
    expect(state().resultsOnMap).toBe(true);
  });

  it('a search that does not start (no area) leaves the switch alone', async () => {
    act(() => useAppStore.setState({ aoi: null }));
    await act(() => state().runSearch());
    expect(state().resultsOnMap).toBe(false);
  });

  it('"Load more", "Clear search results" and "Clear all" do not', async () => {
    await act(() => state().loadMore());
    expect(state().resultsOnMap).toBe(false);
    act(() => state().clearSearchResults());
    expect(state().resultsOnMap).toBe(false);
    act(() => state().clearAll());
    expect(state().resultsOnMap).toBe(false);
  });
});

describe('"Hide results" ends the playing of the timeline (NM4-18, Otto, 30.10.2026)', () => {
  it('stops it when it hides the results, and starts nothing when it shows them again', () => {
    act(() => state().setPlaying(true));
    act(() => state().toggleResultsOnMap());
    expect(state().resultsOnMap).toBe(false);
    expect(state().playing).toBe(false);
    act(() => state().toggleResultsOnMap());
    expect(state().resultsOnMap).toBe(true);
    expect(state().playing).toBe(false);
  });

  it('leaves the playing alone when it shows the results that are already hidden', () => {
    act(() => state().toggleResultsOnMap());
    act(() => state().setPlaying(true));
    act(() => state().toggleResultsOnMap());
    expect(state().playing).toBe(true);
  });
});

describe('"Hide results" hides a ticked scene too, and ticking while hidden shows the results (Otto, 28.10.2026)', () => {
  it('hiding takes the ticked scenes off the map, and their ticks stay', () => {
    act(() => { state().toggleSelected('a0'); state().toggleSelected('b0'); });
    expect(idsOf(resultsOnMapOf(state()).highlight)).toEqual(['a0', 'b0']);
    act(() => state().toggleResultsOnMap());
    expect(state().resultsOnMap).toBe(false);
    expect(state().selectedIds).toEqual(['a0', 'b0']);
    expectNothingOnMap();
  });

  it('hiding takes them off over a view as well, and a crop with them keeps working on the ticks', async () => {
    act(() => { state().toggleSelected('a0'); state().toggleSelected('b0'); });
    await act(() => state().enterFocus(false));
    // The view hides them (UI-13 F4 = 1); the eye brings them back over it, and hides them again.
    expectNothingOnMap();
    act(() => state().toggleResultsOnMap());
    expect(idsOf(resultsOnMapOf(state()).overlay)).toEqual(expect.arrayContaining(['a0', 'b0']));
    act(() => state().toggleResultsOnMap());
    expectNothingOnMap();
    expect(state().selectedIds).toEqual(['a0', 'b0']);
  });

  describe('ticking a scene while the results are hidden', () => {
    beforeEach(() => {
      act(() => { state().toggleSelected('a1'); state().toggleResultsOnMap(); });
      expect(state().resultsOnMap).toBe(false);
    });

    it('opens the eye, in the button too and in the browser', () => {
      act(() => useAppStore.setState({ dock: 'results' }));
      expect(tipOf(buttonWith('Show search results'))).toBe('Show search results on the map');
      act(() => state().toggleSelected('a0'));
      expect(state().resultsOnMap).toBe(true);
      expect(tipOf(buttonWith('Hide search results'))).toBe('Hide search results on the map');
      expect(window.localStorage.getItem('earthx.results')).toBe('show');
      expect(idsOf(resultsOnMapOf(state()).highlight)).toEqual(['a1', 'a0']);
    });

    it('does so for a click on a row of the list, for the time step and for "Select all"', () => {
      act(() => useAppStore.setState({ dock: 'results' }));
      click(container.querySelector('.result-row input')!);
      expect(state().resultsOnMap).toBe(true);
      act(() => state().toggleResultsOnMap());
      act(() => state().toggleGroupSelected(1));
      expect(state().resultsOnMap).toBe(true);
      act(() => state().toggleResultsOnMap());
      act(() => state().selectAllInActiveGroup());
      expect(state().resultsOnMap).toBe(true);
      act(() => state().toggleResultsOnMap());
      act(() => state().selectAllLoaded());
      expect(state().resultsOnMap).toBe(true);
    });

    it('is left alone by unticking: the results stay hidden', () => {
      act(() => state().toggleSelected('a1'));
      expect(state().selectedIds).toEqual([]);
      expect(state().resultsOnMap).toBe(false);
      act(() => state().toggleSelected('a1'));
      act(() => state().toggleResultsOnMap());
      act(() => state().clearSelection());
      expect(state().resultsOnMap).toBe(false);
    });

    it('is left alone by ticking a scene that is ticked already (the time step again)', () => {
      act(() => state().selectAllInActiveGroup());
      act(() => state().toggleResultsOnMap());
      act(() => state().selectAllInActiveGroup());
      expect(state().resultsOnMap).toBe(false);
    });
  });
});

describe('the order of the ticked scenes (Otto, 28.10.2026)', () => {
  it('is the order they were ticked in, the last one on top, and a scene ticked again goes to the top', () => {
    act(() => { state().toggleSelected('b0'); state().toggleSelected('a0'); state().toggleSelected('a2'); });
    expect(idsOf(resultsOnMapOf(state()).highlight)).toEqual(['b0', 'a0', 'a2']);
    act(() => state().toggleSelected('a0'));
    expect(idsOf(resultsOnMapOf(state()).highlight)).toEqual(['b0', 'a2']);
    act(() => state().toggleSelected('a0'));
    expect(idsOf(resultsOnMapOf(state()).highlight)).toEqual(['b0', 'a2', 'a0']);
  });

  it('is kept in memory only: nothing of it goes into the browser', () => {
    act(() => { state().toggleSelected('b0'); state().toggleSelected('a0'); });
    expect(JSON.stringify({ ...localStorage })).not.toContain('b0');
  });
});

describe('Otto\'s click path (27.10.2026)', () => {
  it('shown, a scene ticked, "Crop to AOI": the results are hidden and their panel shut, the tick stays (UI-13 F4 = 1)', async () => {
    act(() => { state().toggleSelected('a0'); useAppStore.setState({ dock: 'results' }); });
    expect(state().resultsOnMap).toBe(true);
    click(buttonWith('Crop to AOI'));
    await flush();
    expect(state().focusMode).toBe(true);
    expect(state().resultsOnMap).toBe(false);
    expect(state().dock).toBeNull();
    expect(state().selectedIds).toEqual(['a0']);
    const shown = resultsOnMapOf(state());
    expect(shown.quicklooks).toEqual([]);
    expect(shown.overlay).toEqual([]);
    expect(shown.highlight).toEqual([]);
    expect(Object.keys(state().downloaded)).toEqual(['a0']);
  });

  it('another scene ticked shows the results with their quicklooks and leaves the view alone', async () => {
    act(() => { state().toggleSelected('a0'); useAppStore.setState({ dock: 'results' }); });
    click(buttonWith('Crop to AOI'));
    await flush();
    const view = state().downloaded;
    act(() => state().toggleSelected('b0'));
    // The tick shows the results (the third exception): the quicklook of the scene lies over the view with the others.
    expect(state().resultsOnMap).toBe(true);
    expect(idsOf(resultsOnMapOf(state()).overlay)).toContain('b0');
    expect(idsOf(resultsOnMapOf(state()).highlight)).toEqual(['a0', 'b0']);
    expect(state().focusMode).toBe(true);
    expect(state().downloaded).toBe(view);
    act(() => state().toggleResultsOnMap());
    expect(resultsOnMapOf(state()).overlay).toEqual([]);
  });

  it('the eye with the view open puts the results on the map again (over the view, NM4-59)', async () => {
    act(() => { state().toggleSelected('a0'); useAppStore.setState({ dock: 'results' }); });
    click(buttonWith('Crop to AOI'));
    await flush();
    act(() => useAppStore.setState({ dock: 'results' }));
    click(buttonWith('Show search results'));
    expect(state().resultsOnMap).toBe(true);
    expect(state().focusMode).toBe(true);
    expect(resultsOnMapOf(state()).overlay.length).toBeGreaterThan(0);
  });

  it('"Clear" of the area, then the view\'s own x', async () => {
    act(() => { state().toggleSelected('a0'); useAppStore.setState({ dock: 'results' }); });
    click(buttonWith('Crop to AOI'));
    await flush();
    act(() => state().reopenControls());
    act(() => useAppStore.setState({ dock: 'controls' }));
    click(areaClear());
    expect(state().aoi).toBeNull();
    expect(state().focusMode).toBe(true);
    click(viewClose());
    expect(state().focusMode).toBe(false);
    expect(state().downloaded).toEqual({});
  });

  it('the eye says what a click does, and hiding takes everything off the map, a ticked scene included', async () => {
    act(() => useAppStore.setState({ dock: 'results' }));
    expect(tipOf(buttonWith('Hide search results'))).toBe('Hide search results on the map');
    act(() => state().toggleSelected('a0'));
    click(buttonWith('Hide search results'));
    expect(tipOf(buttonWith('Show search results'))).toBe('Show search results on the map');
    expectNothingOnMap();
    // Leaving a view with its x brings nothing back, and the tick stays.
    act(() => state().toggleResultsOnMap());
    await openView();
    click(viewClose());
    expect(state().resultsOnMap).toBe(false);
    expect(state().selectedIds).toEqual(['a0']);
    expectNothingOnMap();
    // Unticking changes nothing.
    act(() => state().toggleSelected('a0'));
    expect(state().resultsOnMap).toBe(false);
    expectNothingOnMap();
    // "Back to search results" goes back to the results and shows them (UI-13 F5 = 1).
    act(() => state().toggleSelected('a0'));
    act(() => useAppStore.setState({ resultsOnMap: false }));
    await openView();
    click(viewButton('Back to search results'));
    expect(state().resultsOnMap).toBe(true);
  });
});

describe('the red x and "Back to search results" in the view', () => {
  it('the red x takes the view off the map and nothing else, as "Clear" did: the tick, what was pinned, the switch and the panel stay', async () => {
    const layer = { id: 'pinned', name: 'Pinned', visible: true, opacity: 1, overlays: [], restore: { datasetId: DATASET, itemIds: [], groupItemIds: [], downloaded: {}, appliedRender: {}, selectedIds: [] } } as never;
    act(() => state().toggleSelected('a0'));
    act(() => useAppStore.setState({ layers: [layer], resultsOnMap: false, dock: 'controls' }));
    await openView();
    const pinned = state().layers;
    click(viewClose());
    const s = state();
    expect(s.focusMode).toBe(false);
    expect(s.downloaded).toEqual({});
    expect(s.selectedIds).toEqual(['a0']);
    expect(s.layers).toBe(pinned);
    expect(s.resultsOnMap).toBe(false);
    expect(s.dock).toBe('controls');
    // The results list is still there.
    expect(s.sections.length).toBe(1);
  });

  it('"Back to search results" takes the view off the map, opens the results, shows them and puts their row on top; the tick stays', async () => {
    act(() => state().toggleSelected('a0'));
    act(() => useAppStore.setState({ dock: 'controls', resultsOnMap: false, resultsAt: 2, layers: [pinnedLayer('one'), pinnedLayer('two')] }));
    await openView();
    click(viewButton('Back to search results'));
    expect(state().focusMode).toBe(false);
    expect(state().dock).toBe('results');
    expect(state().selectedIds).toEqual(['a0']);
    expect(state().resultsOnMap).toBe(true);
    expect(state().resultsAt).toBe(0);
  });

  it('have the tooltips of what they do', async () => {
    await openView();
    expect(tipOf(viewClose())).toBe('Close and drop this view');
    expect(tipOf(viewButton('Back to search results'))).toBe('Close this view and show the search results');
    expect([...container.querySelectorAll('.view-actions button')].some((b) => b.textContent?.includes('Clear'))).toBe(false);
  });
});
