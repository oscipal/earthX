// @vitest-environment jsdom
//
// NM4-53: the steps of the view of scenes (Otto, 31.10.2026, zu #257) — the dataset to choose, the images of the dataset shown to step
// through, the date and the satellite of the image that is shown; what is not possible is not there. Since Otto, 10.12.2026 (#549) the
// dataset and a timeline of the images are in the second row of the panel at the bottom (`ViewSteps`); the head keeps the date.

import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { datasetsFrom } from '../datasets';
import { useAppStore } from '../store';
import type { Collection, DownloadedInfo, StacItem, TimeStepGroup } from '../types';
import ViewActions from './ViewActions';
import ViewerControls from './ViewerControls';
import ViewSteps from './ViewSteps';
import { tipOf } from '../fixtures/tips';

declare global {
  // eslint-disable-next-line no-var
  var IS_REACT_ACT_ENVIRONMENT: boolean;
}

// Whether Sentinel-2 here has a true-colour picture (`earthx:true_color`, NM4-64), whose box of the colormap offers RGB only.
let s2TrueColor: string[] | null = null;

const base = (id: string, title: string): Collection =>
  ({
    id,
    title,
    'earthx:format': 'cog',
    'earthx:capabilities': { roi: true, time_range: id === 's2', band_math: true, interpolation: true },
    'earthx:default_render': { title: 'Standard', assets: ['visual'], rescale: [[0, 255]], colormap_name: null, expression: null, resampling: 'nearest' },
    'earthx:viewer': { group_by: ['datetime'], min_zoom: 8, max_zoom: 14, browse: 'quicklook', quicklook_nodata_max: null, results_group_by: ['datetime'], overview: 'pyramid' as const, overview_resampling: 'average' as const, overview_substitute: null },
    ...(id === 's2' && s2TrueColor ? { 'earthx:true_color': s2TrueColor } : {}),
    'earthx:search_filters':
      id === 's2'
        ? [{ property: 'platform', kind: 'values', title: 'Satellite', group: 'Acquisition', description: 'The satellite.', oneOf: [{ const: 'sentinel-2a', title: 'Sentinel-2A' }, { const: 'sentinel-2b', title: 'Sentinel-2B' }] }]
        : [],
  }) as unknown as Collection;

const scene = (id: string, collection: string, datetime: string | null, platform?: string): StacItem => ({
  id,
  collection,
  bbox: [0, 0, 1, 1],
  properties: { ...(datetime ? { datetime } : {}), ...(platform ? { platform } : {}) },
  assets: {},
});
const info = (datasetId: string): DownloadedInfo => ({ datasetId, tileUrl: '/t/{z}/{x}/{y}', bounds: [0, 0, 1, 1], asset: 'visual', minZoom: 0, maxZoom: 14 });
const group = (label: string, items: StacItem[]): TimeStepGroup => ({ key: [label], label, items });

const A = scene('A', 's2', '2025-07-29T10:00:00Z', 'sentinel-2a');
const B = scene('B', 's2', '2025-08-03T10:00:00Z', 'sentinel-2b');
const C = scene('C', 's2', '2025-08-08T10:00:00Z', 'sentinel-2a');
const D = scene('D', 'dem', null);
const section = (datasetId: string, items: StacItem[], groups: TimeStepGroup[]) => ({
  datasetId, items, groups, notes: [], groupingError: null, origin: 'search' as const, incomplete: false,
});
const S2_SECTION = section('s2', [A, B, C], [group('2025-08-08', [C]), group('2025-08-03', [B]), group('2025-07-29', [A])]);
const DEM_SECTION = section('dem', [D], [group('dem', [D])]);

let container: HTMLDivElement;
let root: Root;

function mount(downloaded: Record<string, DownloadedInfo>, sections = [S2_SECTION, DEM_SECTION], shownImage: string | null = null) {
  act(() => {
    useAppStore.setState({
      datasets: datasetsFrom([base('s2', 'Sentinel-2 L2A'), base('dem', 'Copernicus DEM')]),
      sections,
      openSectionId: 's2',
      datasetId: 's2',
      items: sections[0].items,
      groups: sections[0].groups,
      focusMode: true,
      cropToAoi: true,
      downloaded,
      shownImage,
      layers: [],
      resultsAt: 0,
      viewLooks: {},
      savedLooks: {},
      appliedRender: { rescale: '0,255' },
      showDownloaded: true,
      pendingColormapName: '',
      pendingVmin: '0',
      pendingVmax: '255',
      focusLoading: false,
      pinLoading: false,
      selectedIds: [],
      dock: null,
      resultsOnMap: true,
    });
    root.render(
      <>
        <ViewerControls />
        <ViewActions />
        <ViewSteps />
      </>,
    );
  });
}

beforeEach(() => {
  globalThis.IS_REACT_ACT_ENVIRONMENT = true;
  vi.stubGlobal('fetch', vi.fn(async () => new Response('{}', { status: 404 })));
  container = document.createElement('div');
  document.body.append(container);
  root = createRoot(container);
});
afterEach(() => {
  s2TrueColor = null;
  act(() => root.unmount());
  container.remove();
  vi.unstubAllGlobals();
});

const steps = () => container.querySelector('.vc-head .vc-stepper');
const stepText = () => container.querySelector('.vc-step-text')?.textContent;
const prev = () => container.querySelector('.view-steps button[aria-label="Previous time step"]') as HTMLButtonElement | null;
const next = () => container.querySelector('.view-steps button[aria-label="Next time step"]') as HTMLButtonElement | null;
const dataset = () => container.querySelector('.view-steps select[aria-label="Dataset"]') as HTMLSelectElement | null;
const key = (target: EventTarget, k: string, more: KeyboardEventInit = {}) => act(() => void target.dispatchEvent(new KeyboardEvent('keydown', { key: k, bubbles: true, cancelable: true, ...more })));
const title = () => container.querySelector('.vc-title')?.textContent;

const THREE = { A: info('s2'), B: info('s2'), C: info('s2') };

describe('what is not possible is not there', () => {
  // Otto, 1.11.2026: the date is there for a single image too; Otto, 2.11.2026: without arrows where there is only one date.
  it('has the date for a view of one image, without arrows, and no dataset to choose', () => {
    mount({ A: info('s2') });
    expect(dataset()).toBeNull();
    expect(stepText()).toBe('2025-07-29');
    expect(prev()).toBeNull();
    expect(next()).toBeNull();
    expect(container.querySelector('.view-steps')).toBeNull();
  });

  it('has the date without arrows for several scenes of one time step: one image, one date', () => {
    mount({ A: info('s2'), B: info('s2') }, [section('s2', [A, B], [group('same', [A, B])]), DEM_SECTION]);
    expect(steps()).not.toBeNull();
    expect(dataset()).toBeNull();
    expect(prev()).toBeNull();
    expect(next()).toBeNull();
  });

  it('puts the dataset and the timeline of the images in a row of their own, and leaves the date alone in the head (Otto, 10.12.2026)', () => {
    mount({ ...THREE, D: info('dem') });
    const [first, second] = [...container.querySelector('.vc-head')!.children].map((row) => [...row.children].map((el) => el.className));
    expect(first).toEqual(['vc-title', 'badge', 'icon-btn eye', 'close-x']);
    // "Copy original scene name" ends the row (Otto, 3.11.2026).
    expect(second).toEqual(['vc-stepper', 'vc-scene-names']);
    expect(container.querySelector('.vc-head button')?.getAttribute('aria-label')).not.toBe('Previous image');
    expect([...container.querySelector('.view-steps')!.children].map((el) => el.className)).toEqual(['view-dataset', 'time-slider']);
  });

  it('has the timeline but no dataset to choose where the view holds one dataset', () => {
    mount(THREE);
    expect(steps()).not.toBeNull();
    expect(dataset()).toBeNull();
    expect(container.querySelector('.view-steps .time-slider')).not.toBeNull();
    expect(next()).not.toBeNull();
  });

  it('has the dataset to choose and the date without arrows where each dataset has one image', () => {
    mount({ A: info('s2'), D: info('dem') });
    expect(dataset()).not.toBeNull();
    expect(stepText()).toBe('2025-07-29');
    expect(prev()).toBeNull();
    expect(next()).toBeNull();
  });

  it('has a timeline for a dataset with several images, none at the first image to go back to, and none for one with a single image', () => {
    mount({ ...THREE, D: info('dem') });
    expect(prev()).toBeNull();
    expect(tipOf(next()!)).toBe('Next time step: 2025-08-03');
    expect(container.querySelector('.view-steps .time-count')?.textContent).toBe('1 / 3');
    act(() => useAppStore.getState().chooseViewDataset('dem'));
    expect(prev()).toBeNull();
    expect(next()).toBeNull();
    expect(stepText()).toBe('dem');
  });
});

describe('the arrows', () => {
  it('say the date of the image shown and nothing else, earliest first', () => {
    mount(THREE);
    expect(stepText()).toBe('2025-07-29');
  });

  it('step to the next and the previous image', () => {
    mount(THREE);
    act(() => next()!.click());
    expect(stepText()).toBe('2025-08-03');
    expect(title()).not.toContain('2025-08-03');
    act(() => next()!.click());
    expect(stepText()).toBe('2025-08-08');
    act(() => prev()!.click());
    expect(stepText()).toBe('2025-08-03');
  });

  it('are not there at the ends, as on the timeline of the results; the slider goes to any image', () => {
    mount(THREE);
    expect(prev()).toBeNull();
    act(() => next()!.click());
    act(() => next()!.click());
    expect(next()).toBeNull();
    expect(stepText()).toBe('2025-08-08');
    const slider = container.querySelector<HTMLInputElement>('.view-steps input[type="range"]')!;
    act(() => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(slider, '0');
      slider.dispatchEvent(new Event('input', { bubbles: true }));
    });
    expect(stepText()).toBe('2025-07-29');
  });

  it('tell the satellite, the step and the group in the tooltip of the date', () => {
    mount(THREE);
    expect(container.querySelector('.vc-step-text')?.textContent).not.toContain('S2');
    expect(container.querySelector('.vc-step-text')?.getAttribute('data-tip')).toBe('2025-07-29 · S2A · step 1 of 3');
  });

  it('are ←/→ as on the timeline of the results, not in a field, not with a modifier, and not past the ends', () => {
    mount(THREE);
    key(document.body, 'ArrowRight');
    expect(stepText()).toBe('2025-08-03');
    key(document.body, 'ArrowLeft');
    key(document.body, 'ArrowLeft');
    expect(stepText()).toBe('2025-07-29');
    key(document.body, 'ArrowRight', { shiftKey: true });
    key(document.body, 'a');
    key(container.querySelector('.vc-num input')!, 'ArrowRight');
    expect(stepText()).toBe('2025-07-29');
  });

  it('leave "Hide image" as it is', () => {
    mount(THREE);
    act(() => useAppStore.setState({ showDownloaded: false }));
    act(() => next()!.click());
    expect(useAppStore.getState().showDownloaded).toBe(false);
    expect(container.querySelector('.vc-head .eye svg.lucide-eye-off')).not.toBeNull();
  });
});

describe('the dataset', () => {
  it('lists the datasets of the view in the order of the results, with the one shown selected', () => {
    mount({ ...THREE, D: info('dem') });
    expect([...dataset()!.options].map((o) => o.textContent)).toEqual(['Sentinel-2 L2A', 'Copernicus DEM']);
    expect(dataset()!.value).toBe('s2');
  });

  it('shows the first image of the dataset that is chosen, and the head follows', () => {
    mount({ ...THREE, D: info('dem') });
    act(() => {
      dataset()!.value = 'dem';
      dataset()!.dispatchEvent(new Event('change', { bubbles: true }));
    });
    expect(useAppStore.getState().shownImage).toContain('dem');
    expect(title()).toBe('Copernicus DEM · AOI crop');
  });
});

describe('a satellite the registry does not name', () => {
  it('is in the tooltip as the source gives it, and no satellite leaves no separator', () => {
    const X = scene('X', 's2', '2025-09-01T10:00:00Z', 'landsat-9');
    const Y = scene('Y', 's2', '2025-09-05T10:00:00Z');
    mount({ X: info('s2'), Y: info('s2') }, [section('s2', [X, Y], [group('2025-09-05', [Y]), group('2025-09-01', [X])]), DEM_SECTION]);
    expect(stepText()).toBe('2025-09-01');
    expect(container.querySelector('.vc-step-text')?.getAttribute('data-tip')).toBe('2025-09-01 · landsat-9 · step 1 of 2');
    act(() => next()!.click());
    expect(stepText()).toBe('2025-09-05');
    expect(container.querySelector('.vc-step-text')?.getAttribute('data-tip')).toBe('2025-09-05 · step 2 of 2');
  });
});

const button = (label: string) => [...container.querySelectorAll('button')].find((b) => b.textContent?.trim() === label) as HTMLButtonElement | undefined;
const colormapField = () => [...container.querySelectorAll('.vc-field span')].find((el) => el.textContent === 'Colormap');
const type = (vmin: string, vmax: string) => act(() => useAppStore.setState({ pendingVmin: vmin, pendingVmax: vmax }));

describe('"Apply to all" for the images of a dataset', () => {
  it('is always there, also for a dataset of one image and for the elevation model, locked with the reason', () => {
    mount({ A: info('s2'), D: info('dem') });
    expect(button('Apply to all')!.getAttribute('aria-disabled')).toBe('true');
    expect(tipOf(button('Apply to all')!)).toBe('Nothing to apply to all: this dataset has only one image in the view');
    expect(button('Save')).toBeUndefined();
    act(() => useAppStore.getState().chooseViewDataset('dem'));
    expect(button('Apply to all')!.getAttribute('aria-disabled')).toBe('true');
    expect(tipOf(button('Apply to all')!)).toBe('Nothing to apply to all: this dataset has only one image in the view');
  });

  it('is there where it has several, locked with the reason while all look alike', () => {
    mount(THREE);
    type('0', '255');
    expect(button('Apply to all')!.getAttribute('aria-disabled')).toBe('true');
    expect(tipOf(button('Apply to all')!)).toBe('Nothing to apply to all: every image of this dataset is drawn like this');
    act(() => button('Apply to all')!.click());
    expect(useAppStore.getState().savedLooks).toEqual({});
  });

  it('opens when the fields differ from what another image shows, and saves for the dataset', () => {
    mount(THREE);
    type('10', '90');
    expect(button('Apply to all')!.getAttribute('aria-disabled')).toBeNull();
    expect(tipOf(button('Apply to all')!)).toBe('Draw every image of this dataset with these values');
    act(() => button('Apply to all')!.click());
    expect(useAppStore.getState().savedLooks.s2).toMatchObject({ rescale: '10,90' });
    expect(button('Apply to all')!.getAttribute('aria-disabled')).toBe('true');
  });

  it('applies to the image shown only: "Apply" opens with a change, and the next image does not take it', () => {
    mount(THREE);
    type('10', '90');
    expect(button('Apply')!.getAttribute('aria-disabled')).toBeNull();
    act(() => button('Apply')!.click());
    expect(button('Apply')!.getAttribute('aria-disabled')).toBe('true');
    act(() => next()!.click());
    expect(useAppStore.getState().appliedRender.rescale).toBe('0,255');
    expect(container.querySelectorAll('.vc-num input')[0]).toHaveProperty('value', '0');
  });
});

// Otto, 1.11.2026: the box of the colormap is there for every dataset, so the fields and buttons do not move; an image of
// three bands offers RGB in it and nothing else.
describe('an image of three bands', () => {
  const colormapOptions = () => [...(colormapField()!.parentElement!.querySelector('select') as HTMLSelectElement).options].map((o) => o.textContent);

  it('has the box of the colormap with "none" in it, locked, and nothing else to choose, and the fields and buttons stay', () => {
    s2TrueColor = ['red', 'green', 'blue'];
    mount(THREE);
    expect(colormapField()).toBeDefined();
    expect(colormapOptions()).toEqual(['— none —']);
    // A range for each channel (UI-03d): vmin and vmax of red, green and blue.
    expect(container.querySelectorAll('.vc-num input')).toHaveLength(6);
    expect(button('Apply')).toBeDefined();
    expect([...container.querySelector('.vc-render')!.children].map((el) => el.className)).toEqual(['vc-field band-select', 'vc-field vc-scale', 'vc-field', 'vc-opacity', 'vc-buttons']);
  });

  it('has the colormaps to choose for a single band, and the same box in the same place for both', () => {
    mount(THREE);
    expect(colormapOptions()[0]).toBe('— none —');
    expect(colormapOptions().length).toBeGreaterThan(5);
    const place = (label: Element | undefined) => [...container.querySelector('.vc-render')!.children].indexOf(label!.parentElement!);
    const single = place(colormapField());
    s2TrueColor = ['red', 'green', 'blue'];
    mount({ ...THREE, D: info('dem') });
    expect(colormapOptions()).toEqual(['— none —']);
    expect(place(colormapField())).toBe(single);
    act(() => useAppStore.getState().chooseViewDataset('dem'));
    expect(colormapOptions()[0]).toBe('— none —');
    expect(place(colormapField())).toBe(single);
  });

  it('leaves the colormap of the look empty when it is RGB', () => {
    s2TrueColor = ['red', 'green', 'blue'];
    mount(THREE);
    expect(useAppStore.getState().pendingColormapName).toBe('');
    expect(tipOf((colormapField()!.parentElement!.querySelector('select') as HTMLSelectElement))).toBe('True colour: three bands, no colormap');
  });
});

describe('"Add to layers" and "Add all to layers"', () => {
  it('has "Add all to layers" always, locked with the reason where the view holds one image', () => {
    mount({ A: info('s2') });
    expect(button('Add all to layers')!.disabled).toBe(true);
    expect(tipOf(button('Add all to layers')!)).toBe('There is only one image');
    mount(THREE);
    expect(button('Add all to layers')!.disabled).toBe(false);
    expect(tipOf(button('Add all to layers')!)).toBe('Add all 3 images of the view to the layers, one layer each');
  });

  it('pins the image shown with "Add to layers" and every image of every dataset with "Add all to layers"', () => {
    mount({ ...THREE, D: info('dem') });
    act(() => button('Add to layers')!.click());
    expect(useAppStore.getState().layers.map((l) => l.restore.itemIds)).toEqual([['A']]);
    act(() => useAppStore.setState({ layers: [] }));
    act(() => button('Add all to layers')!.click());
    const { layers } = useAppStore.getState();
    expect(layers.map((l) => l.restore.itemIds)).toEqual([['D'], ['C'], ['B'], ['A']]);
    expect(layers.map((l) => l.restore.datasetId)).toEqual(['dem', 's2', 's2', 's2']);
  });

  it('names the layers after dataset, time step and satellite', () => {
    mount(THREE);
    act(() => button('Add all to layers')!.click());
    expect(useAppStore.getState().layers.map((l) => l.name)).toEqual([
      'Sentinel-2 L2A · 2025-08-08 · S2A',
      'Sentinel-2 L2A · 2025-08-03 · S2B',
      'Sentinel-2 L2A · 2025-07-29 · S2A',
    ]);
  });

  it('puts every new layer on top of the layers, under "Search results" on top (Otto, 2.11.2026)', () => {
    mount(THREE);
    act(() => useAppStore.setState({ layers: [], resultsAt: 0 }));
    act(() => button('Add all to layers')!.click());
    expect(useAppStore.getState().layers).toHaveLength(3);
    expect(useAppStore.getState().resultsAt).toBe(0);
  });
});
