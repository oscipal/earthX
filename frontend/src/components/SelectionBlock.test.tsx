// @vitest-environment jsdom
//
// NM4-66 (Otto, 31.10.2026): the bar of the selection and the timeline are one block with one grip, one place and one
// "x". The "x" hides the block and changes nothing else; a click on a scene, an opened group or new results bring it back.

import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { useBandPositions } from '../bandPositions';
import { STEP_DWELL_MS } from '../playback';
import CSS from '../index.css?raw';
import type { MapLayer } from '../layers';
import { useAppStore, viewImagesOf } from '../store';
import type { StacItem } from '../types';
import { selectionBlockModeOf } from '../selectionBlockMode';
import SelectionBlock from './SelectionBlock';
import { REMOVE_ALL_FROM_LAYERS, REMOVE_FROM_LAYERS } from './ViewActions';
import { tipOf } from '../fixtures/tips';

declare global {
  // eslint-disable-next-line no-var
  var IS_REACT_ACT_ENVIRONMENT: boolean;
}

const item = (id: string, day: string): StacItem => ({
  id,
  collection: 'd',
  bbox: [10, 50, 11, 51],
  properties: { datetime: `${day}T10:00:00Z` },
  assets: { visual: { href: `https://data.test/${id}.tif` } },
});
const GROUPS = [
  { key: ['2026-07-25'], label: '2026-07-25', items: [item('a', '2026-07-25')] },
  { key: ['2026-07-24'], label: '2026-07-24', items: [item('b', '2026-07-24')] },
  { key: ['2026-07-23'], label: '2026-07-23', items: [item('c', '2026-07-23')] },
];

let container: HTMLDivElement;
let root: Root;
const state = () => useAppStore.getState();
const render = (bar: boolean, timeline: boolean, actions = false) => act(() => root.render(<SelectionBlock bar={bar} timeline={timeline} actions={actions} />));
const block = () => container.querySelector('.selection-block');
const closeButton = () => container.querySelector<HTMLButtonElement>('.selection-block .close-x');

beforeEach(() => {
  globalThis.IS_REACT_ACT_ENVIRONMENT = true;
  useBandPositions.setState({ places: {} });
  useAppStore.setState({
    groups: GROUPS,
    items: GROUPS.flatMap((g) => g.items),
    activeGroupIndex: 0,
    expandedGroupIndex: 0,
    selectedIds: ['a'],
    selectionBlockClosed: false,
    playing: false,
    resultsOnMap: true,
    layers: [{ id: 'layer-1' } as unknown as MapLayer],
    focusMode: false,
    datasets: [],
  });
  container = document.createElement('div');
  document.body.append(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
});

describe('one block', () => {
  it('holds the bar and the timeline in one panel, the bar over the timeline, with one grip and one place', () => {
    render(true, true);
    const parts = [...container.querySelectorAll('.selection-block > *')].map((el) => el.className.split(' ')[0]);
    expect(parts).toEqual(['block-head', 'download-bar', 'time-slider']);
    expect(container.querySelectorAll('.panel')).toHaveLength(1);
    expect(container.querySelectorAll('.drag-grip')).toHaveLength(1);
    expect(container.querySelectorAll('.draggable')).toHaveLength(1);
    expect(container.querySelector('.draggable')!.getAttribute('data-band')).toBe('selection');
  });

  it('makes the timeline as wide as the bar: both fill the block, and neither has a width or a minimum of its own', () => {
    const rule = (selector: string) => CSS.slice(CSS.indexOf(`\n${selector} {`), CSS.indexOf('}', CSS.indexOf(`\n${selector} {`)));
    render(true, true);
    expect(container.querySelector('.draggable')!.classList.contains('fill')).toBe(true);
    expect(rule('.draggable.fill')).toContain('width: 100%');
    expect(rule('.selection-block')).toContain('width: 100%');
    expect(rule('.time-slider')).toContain('width: 100%');
    expect(rule('.time-slider')).not.toMatch(/min-width|max-width/u);
    expect(rule('.download-bar')).not.toMatch(/\bwidth:|min-width|max-width/u);
  });

  it('keeps its width with nothing ticked and says "Select a scene" in the place of the buttons; the bar alone where there are no time steps', () => {
    render(false, true);
    expect(container.querySelector('.download-bar button')).toBeNull();
    expect(container.querySelector('.select-hint')!.textContent).toBe('Select a scene');
    // Plain text: no symbol, no box (Otto, 2.11.2026); the line above the timeline stands as it does with the buttons.
    expect(container.querySelector('.select-hint svg')).toBeNull();
    const hint = /\.selection-block > \.select-hint \{[^}]*\}/u.exec(CSS)![0];
    expect(hint).not.toMatch(/border|background|border-radius/u);
    expect(CSS).toMatch(/\.select-hint \+ \.time-slider,\s*\.selection-block > \.download-bar \+ \.time-slider \{[^}]*border-top/u);
    expect(container.querySelector('.time-slider')).not.toBeNull();
    expect(container.querySelector('.draggable')!.classList.contains('fill')).toBe(true);
    expect(container.querySelector('.draggable')!.classList.contains('time-only')).toBe(false);
    expect(CSS).not.toContain('.time-only');
    render(true, false);
    expect(container.querySelector('.download-bar')).not.toBeNull();
    expect(container.querySelector('.time-slider')).toBeNull();
    expect(container.querySelector('.draggable')!.classList.contains('fill')).toBe(true);
  });

  it('is not there with neither', () => {
    render(false, false);
    expect(container.innerHTML).toBe('');
  });

  it('keeps its place when the timeline comes to the bar or goes: one place for the block', () => {
    render(false, true);
    act(() => useBandPositions.getState().move('selection', { x: 120, y: 90 }));
    render(true, true);
    expect(useBandPositions.getState().places.selection).toEqual({ x: 120, y: 90 });
    expect(Object.keys(useBandPositions.getState().places)).toEqual(['selection']);
  });

  it('has its "x" in a head of its own, over no button of the bar', () => {
    render(true, true);
    const head = container.querySelector('.block-head')!;
    expect(head.querySelectorAll('button')).toHaveLength(1);
    expect(tipOf(head.querySelector('button')!)).toBe('Close');
    expect(container.querySelector('.download-bar .close-x')).toBeNull();
  });
});

describe('the "x"', () => {
  it('hides the block, and ticks, results on the map and layers stay as they are', () => {
    render(true, true);
    const before = { ids: state().selectedIds, results: state().resultsOnMap, layers: state().layers, group: state().activeGroupIndex };
    act(() => closeButton()!.click());
    expect(state().selectionBlockClosed).toBe(true);
    expect(block()).toBeNull();
    expect(state().selectedIds).toBe(before.ids);
    expect(state().resultsOnMap).toBe(before.results);
    expect(state().layers).toBe(before.layers);
    expect(state().activeGroupIndex).toBe(before.group);
  });

  it('has no block at all while the results are hidden, so there is nothing to close that shows or hides them', () => {
    act(() => useAppStore.setState({ resultsOnMap: false }));
    render(true, true);
    expect(block()).toBeNull();
    expect(state().resultsOnMap).toBe(false);
  });

  it('ends the playing, which has no button left to stop it', () => {
    act(() => useAppStore.setState({ playing: true }));
    render(true, true);
    act(() => closeButton()!.click());
    expect(state().playing).toBe(false);
  });

  it('closes the timeline alone as well', () => {
    render(false, true);
    act(() => closeButton()!.click());
    expect(block()).toBeNull();
  });
});

describe('what shows the block again', () => {
  const closed = () => {
    render(true, true);
    act(() => closeButton()!.click());
    expect(block()).toBeNull();
  };

  it('a tick on a scene, in the list or on the map', () => {
    closed();
    act(() => state().toggleSelected('b'));
    expect(block()).not.toBeNull();
  });

  it('a click that unticks a scene as well: it is a click on a scene', () => {
    closed();
    act(() => state().toggleSelected('a'));
    expect(block()).not.toBeNull();
  });

  it('the box of a group, "Select all" and "Select all in the group"', () => {
    for (const act1 of [() => state().toggleGroupSelected(1), () => state().selectAllLoaded(), () => state().selectAllInActiveGroup()]) {
      closed();
      act(act1);
      expect(block(), String(act1)).not.toBeNull();
    }
  });

  it('a group opened in the list, and a scene that is focused', () => {
    closed();
    act(() => state().toggleResultsGroup(2));
    expect(block()).not.toBeNull();
    closed();
    act(() => state().focusItem('b'));
    expect(block()).not.toBeNull();
  });

  it('new results, and none', () => {
    closed();
    act(() => state().clearSearchResults());
    expect(state().selectionBlockClosed).toBe(false);
  });

  // The other way round: what is no click on a scene and opens no group leaves it closed.
  it('does not: a group that is closed, the playing that moves on, "Clear selection"', () => {
    act(() => useAppStore.setState({ expandedGroupIndex: 1, activeGroupIndex: 1 }));
    closed();
    act(() => state().toggleResultsGroup(1)); // closes the open group
    expect(state().expandedGroupIndex).toBeNull();
    expect(block()).toBeNull();
    act(() => state().setActiveGroupIndex(2)); // what the playing does
    expect(block()).toBeNull();
    act(() => state().clearSelection());
    expect(block()).toBeNull();
    expect(state().selectionBlockClosed).toBe(true);
  });
});

// NM4-65 (Otto, 1.11.2026): "Wenn die results ausgeblendet sind dann soll auch nicht die box erscheinen mit „crop and merge to AOI“".
describe('with the results hidden on the map', () => {
  const hide = () => act(() => useAppStore.setState({ resultsOnMap: false }));
  const bar = () => container.querySelector('.download-bar');

  it('has no bar of the selection: nothing of it is on the map to act on', () => {
    render(true, false);
    expect(bar()).not.toBeNull();
    hide();
    expect(block()).toBeNull();
    expect(bar()).toBeNull();
  });

  // Otto, 1.11.2026 (zu #272): the eye of "Search results" off takes the whole block, bar and timeline; ticks and time step stay.
  it('has neither the bar nor the timeline, and brings both back with the results', () => {
    render(true, true);
    expect(bar()).not.toBeNull();
    expect(container.querySelector('.time-slider')).not.toBeNull();
    hide();
    expect(block()).toBeNull();
    expect(bar()).toBeNull();
    expect(container.querySelector('.time-slider')).toBeNull();
    act(() => useAppStore.setState({ resultsOnMap: true }));
    expect(bar()).not.toBeNull();
    expect(container.querySelector('.time-slider')).not.toBeNull();
  });

  it('keeps the ticks and the time step while it is away, and is back when a scene is ticked', () => {
    render(true, true);
    act(() => useAppStore.setState({ selectedIds: ['a0'] }));
    const before = { ticks: state().selectedIds, group: state().activeGroupIndex };
    hide();
    expect(block()).toBeNull();
    expect({ ticks: state().selectedIds, group: state().activeGroupIndex }).toEqual(before);
    act(() => state().toggleSelected('b0'));
    expect(state().resultsOnMap).toBe(true);
    expect(block()).not.toBeNull();
    expect(state().selectedIds).toEqual(['a0', 'b0']);
    expect(state().activeGroupIndex).toBe(before.group);
  });

  it('is the same beside a view: the bar of the ticked scenes is gone, the view is not touched', () => {
    render(true, false);
    hide();
    expect(block()).toBeNull();
    expect(bar()).toBeNull();
  });
});

// Otto, 3.11.2026 (zu #282): with a view open from the layer manager the block is there as long as the search results are shown.
describe('with a view of a layer open', () => {
  const view = { focusMode: true, viewOfLayer: true, resultView: false, hasSelection: false, tickedBesideView: false, hasGroups: true };

  it('says "Select a scene" and has the timeline with nothing ticked beside the view', () => {
    expect(selectionBlockModeOf(view)).toEqual({ bar: false, timeline: true, actions: false });
    const { bar, timeline } = selectionBlockModeOf(view);
    useAppStore.setState({ focusMode: true, viewOfLayer: true, selectedIds: [] });
    render(bar, timeline);
    expect(container.querySelector('.select-hint')!.textContent).toBe('Select a scene');
    expect(container.querySelector('.time-slider')).not.toBeNull();
  });

  it('has the buttons of the scenes ticked beside the view', () => {
    expect(selectionBlockModeOf({ ...view, tickedBesideView: true })).toEqual({ bar: true, timeline: true, actions: false });
    useAppStore.setState({ focusMode: true, viewOfLayer: true, selectedIds: ['b'] });
    render(true, true);
    expect([...container.querySelectorAll('.download-bar button')].map((b) => b.textContent)).toContain('Crop to AOI');
    expect(container.querySelector('.select-hint')).toBeNull();
  });

  it('is not there while the results are hidden, and is back with the eye', () => {
    useAppStore.setState({ focusMode: true, viewOfLayer: true, resultsOnMap: false });
    render(false, true);
    expect(container.innerHTML).toBe('');
    useAppStore.setState({ resultsOnMap: true });
    render(false, true);
    expect(container.querySelector('.select-hint')).not.toBeNull();
  });

  it('has no timeline where the search has no time steps: the hint alone', () => {
    expect(selectionBlockModeOf({ ...view, hasGroups: false })).toEqual({ bar: false, timeline: false, actions: false });
  });

  it('is what it was for a result of a job and for browsing', () => {
    const other = { focusMode: false, viewOfLayer: false, tickedBesideView: false, hasGroups: true };
    expect(selectionBlockModeOf({ ...other, resultView: true, hasSelection: true })).toEqual({ bar: true, timeline: false, actions: false });
    expect(selectionBlockModeOf({ ...other, resultView: true, hasSelection: false })).toEqual({ bar: false, timeline: false, actions: false });
    expect(selectionBlockModeOf({ ...other, resultView: false, hasSelection: true })).toEqual({ bar: true, timeline: true, actions: false });
    // Ticks the view is made of are no scenes beside it: the buttons are not shown for them.
    expect(selectionBlockModeOf({ ...view, hasSelection: true, tickedBesideView: false }).bar).toBe(false);
  });
});

// UI-13 F6 = 1 (Otto, 09.12.2026): a view of the search makes the block the panel of the view.
describe('with a view of the search open', () => {
  const view = { focusMode: true, viewOfLayer: false, resultView: false, hasSelection: false, tickedBesideView: false, hasGroups: true };
  const labels = () => [...container.querySelectorAll('.view-actions button')].map((b) => b.textContent);
  const ALL = ['Back to search results', 'Process', 'Add to layers', 'Add all to layers', 'Download crop', 'Download full scene'];

  // Two images of one dataset, a day apart, and one of a second dataset.
  const scene = (id: string, collection: string, day: string) => ({ id, collection, bbox: [0, 0, 1, 1], properties: { datetime: `${day}T10:00:00Z` }, assets: {} });
  const [P, Q, R] = [scene('P', 'x', '2026-07-01'), scene('Q', 'x', '2026-07-02'), scene('R', 'y', '2026-07-01')];
  const X_GROUPS = [{ key: ['2026-07-02'], label: '2026-07-02', items: [Q] }, { key: ['2026-07-01'], label: '2026-07-01', items: [P] }];
  const twoImages = (withY = false) =>
    useAppStore.setState({
      sections: [
        { datasetId: 'x', items: [P, Q], groups: X_GROUPS },
        ...(withY ? [{ datasetId: 'y', items: [R], groups: [{ key: ['2026-07-01'], label: '2026-07-01', items: [R] }] }] : []),
      ] as never,
      openSectionId: 'x',
      datasetId: 'x',
      items: [P, Q] as never,
      groups: X_GROUPS as never,
      downloaded: { P: { datasetId: 'x' }, Q: { datasetId: 'x' }, ...(withY ? { R: { datasetId: 'y' } } : {}) } as never,
      shownImage: null,
    });

  it('has the actions of the view, no hint and no "x", and never the timeline of the passes of the results', () => {
    expect(selectionBlockModeOf(view)).toEqual({ bar: false, timeline: true, actions: true });
    useAppStore.setState({ focusMode: true, cropToAoi: false, downloaded: {} });
    render(false, true, true);
    expect(labels()).toEqual(ALL);
    expect(container.querySelector('.time-slider')).toBeNull();
    expect(container.querySelector('.view-steps')).toBeNull();
    expect(container.querySelector('.select-hint')).toBeNull();
    expect(closeButton()).toBeNull();
  });

  // Otto, 10.12.2026 (#549): the dataset and a timeline of the images of the view in the second row.
  it('has the timeline of the images of the view under the actions where the dataset shown has several, and the dataset where there are several', () => {
    useAppStore.setState({ focusMode: true, cropToAoi: true });
    twoImages();
    render(false, true, true);
    const steps = container.querySelector('.view-steps')!;
    expect(steps.previousElementSibling?.classList.contains('view-actions')).toBe(true);
    expect(steps.querySelector('select')).toBeNull();
    expect(steps.querySelector('.time-dates strong')?.textContent).toBe('2026-07-01');
    expect(steps.querySelector('input[type="range"]')?.getAttribute('aria-label')).toBe('Images of the view');
    act(() => steps.querySelector<HTMLButtonElement>('button[aria-label="Next time step"]')!.click());
    expect(steps.querySelector('.time-dates strong')?.textContent).toBe('2026-07-02');
    expect(steps.querySelector('.time-count')?.textContent).toBe('2 / 2');
    twoImages(true);
    render(false, true, true);
    expect([...container.querySelectorAll('.view-steps select option')].map((o) => o.getAttribute('value'))).toEqual(['x', 'y']);
  });

  it('plays round the images of the dataset shown, and a step by hand ends it', () => {
    vi.useFakeTimers();
    try {
      useAppStore.setState({ focusMode: true, cropToAoi: true });
      twoImages();
      render(false, true, true);
      const date = () => container.querySelector('.view-steps .time-dates strong')?.textContent;
      act(() => container.querySelector<HTMLButtonElement>('.view-steps button[aria-label="Play"]')!.click());
      act(() => void vi.advanceTimersByTime(STEP_DWELL_MS));
      expect(date()).toBe('2026-07-02');
      act(() => void vi.advanceTimersByTime(STEP_DWELL_MS));
      expect(date()).toBe('2026-07-01');
      act(() => container.querySelector<HTMLButtonElement>('.view-steps button[aria-label="Next time step"]')!.click());
      act(() => void vi.advanceTimersByTime(3 * STEP_DWELL_MS));
      expect(date()).toBe('2026-07-02');
      expect(container.querySelector('.view-steps button[aria-label="Play"]')).not.toBeNull();
    } finally {
      vi.useRealTimers();
    }
  });

  it('is there while the results are hidden and after the "x" of the block was pressed, without the timeline of their passes', () => {
    useAppStore.setState({ focusMode: true, cropToAoi: false, resultsOnMap: false, selectionBlockClosed: true });
    render(false, true, true);
    expect(labels()).toEqual(ALL);
    expect(container.querySelector('.time-slider')).toBeNull();
  });

  // Otto, 10.12.2026: an image in the layers turns "Add to layers" green with a tick; a second press takes it out again.
  it('shows "Add to layers" pressed while the layer of the image shown is there, and "Add all to layers" when all are', () => {
    useAppStore.setState({ focusMode: true, cropToAoi: true });
    twoImages();
    const [first, second] = viewImagesOf(state());
    const add = vi.fn();
    const addAll = vi.fn();
    useAppStore.setState({ addCurrentToLayers: add, addAllToLayers: addAll, shownImage: first.key, viewPins: { [first.key]: 'L1' }, layers: [{ id: 'L1' } as unknown as MapLayer] });
    render(false, true, true);
    const button = (name: string) => [...container.querySelectorAll<HTMLButtonElement>('.view-actions button')].find((b) => b.textContent === name)!;
    expect(button('Add to layers').classList.contains('done')).toBe(true);
    expect(button('Add to layers').getAttribute('aria-pressed')).toBe('true');
    expect(button('Add to layers').disabled).toBe(false);
    expect(button('Add to layers').querySelector('.lucide-check')).not.toBeNull();
    expect(tipOf(button('Add to layers'))).toBe(REMOVE_FROM_LAYERS);
    act(() => button('Add to layers').click());
    expect(add).toHaveBeenCalledTimes(1);
    expect(button('Add all to layers').getAttribute('aria-pressed')).toBe('false');
    act(() => useAppStore.setState({ viewPins: { [first.key]: 'L1', [second.key]: 'L2' }, layers: [{ id: 'L2' }, { id: 'L1' }] as unknown as MapLayer[] }));
    expect(button('Add all to layers').classList.contains('done')).toBe(true);
    expect(tipOf(button('Add all to layers'))).toBe(REMOVE_ALL_FROM_LAYERS);
    act(() => button('Add all to layers').click());
    expect(addAll).toHaveBeenCalledTimes(1);
    // The layer is gone: the plus again.
    act(() => useAppStore.setState({ layers: [{ id: 'L2' } as unknown as MapLayer] }));
    expect(button('Add to layers').classList.contains('done')).toBe(false);
    expect(button('Add to layers').getAttribute('aria-pressed')).toBe('false');
    expect(button('Add to layers').querySelector('.lucide-plus')).not.toBeNull();
  });

  it('draws a pressed "Add to layers" green, also under the pointer', () => {
    const rule = CSS.match(/\.btn\.done\[aria-pressed='true'\],\s*\.btn\.done\[aria-pressed='true'\]:hover:not\(:disabled\) \{([^}]*)\}/u)?.[1] ?? '';
    expect(rule).toMatch(/color: var\(--success\);/u);
    expect(rule).toMatch(/border-color: var\(--success\);/u);
  });

  it('has no "Download full scene" in a view cut to the AOI: hidden, not locked', () => {
    useAppStore.setState({ focusMode: true, cropToAoi: true });
    render(false, true, true);
    expect(labels()).toEqual(ALL.filter((label) => label !== 'Download full scene'));
  });

  it('puts the buttons of scenes ticked beside the view above the actions while the results are shown', () => {
    expect(selectionBlockModeOf({ ...view, tickedBesideView: true })).toEqual({ bar: true, timeline: true, actions: true });
    useAppStore.setState({ focusMode: true, selectedIds: ['b'], resultsOnMap: true });
    render(true, true, true);
    const bar = container.querySelector('.download-bar')!;
    expect(bar.nextElementSibling?.classList.contains('view-actions')).toBe(true);
    useAppStore.setState({ resultsOnMap: false });
    render(true, true, true);
    expect(container.querySelector('.download-bar')).toBeNull();
  });

  it('"Back to search results" closes the view, shows the results and opens their panel', () => {
    useAppStore.setState({ focusMode: true, resultsOnMap: false, dock: null, sections: [{ datasetId: 'x', items: [], groups: [] }] as never });
    render(false, true, true);
    const back = [...container.querySelectorAll<HTMLButtonElement>('.view-actions button')][0];
    expect(back.getAttribute('data-tip')).toBe('Close this view and show the search results');
    act(() => back.click());
    expect(state().focusMode).toBe(false);
    expect(state().resultsOnMap).toBe(true);
  });

  // Otto, 09.12.2026: under 900 px there is no room above the sheet for the actions and the timeline.
  describe('in a narrow window', () => {
    const narrow = (matches: boolean) => vi.stubGlobal('matchMedia', (query: string) => ({ matches: matches && query === '(max-width: 899px)', addEventListener: () => {}, removeEventListener: () => {} }));
    afterEach(() => vi.unstubAllGlobals());

    it('leaves the actions to the sheet: the timeline of the images alone, or no block where there is none', () => {
      narrow(true);
      useAppStore.setState({ focusMode: true, cropToAoi: true, resultsOnMap: false });
      twoImages();
      render(false, true, true);
      expect(labels()).toEqual([]);
      expect(container.querySelector('.view-steps .time-slider')).not.toBeNull();
      useAppStore.setState({ downloaded: { P: { datasetId: 'x' } } as never });
      render(false, true, true);
      expect(container.querySelector('[data-testid="selection-block"]')).toBeNull();
    });

    it('keeps the buttons of scenes ticked beside the view', () => {
      narrow(true);
      useAppStore.setState({ focusMode: true, selectedIds: ['b'], resultsOnMap: true, sections: [] });
      render(true, false, true);
      expect(container.querySelector('.download-bar')).not.toBeNull();
      expect(labels()).toEqual([]);
    });
  });
});
