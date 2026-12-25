// @vitest-environment jsdom
//
// M3-10 (Otto, 30.09.2026): the coverage map is switched in the control panel;
// the layer manager lists pinned layers only.

import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { datasetsFrom } from '../datasets';
import { LOCKED_LAYER_TIP, type MapLayer } from '../layers';
import { useAccountStore } from '../accountStore';
import { useAppStore } from '../store';
import { jobEntry, jobId, NOW } from '../fixtures/jobEntries';
import { lockedWithoutReason } from '../fixtures/lockedControls';
import { resetJobs, useProcessingStore } from '../processingStore';
import LayerManager, { EXPIRED_LAYER_TEXT, HIDE_LAYER_TIP, SHOW_LAYER_TIP } from './LayerManager';
import { confirmRemoval } from '../fixtures/confirmRemoval';

declare global {
  // eslint-disable-next-line no-var
  var IS_REACT_ACT_ENVIRONMENT: boolean;
}

let container: HTMLDivElement;
let root: Root;

beforeEach(() => {
  globalThis.IS_REACT_ACT_ENVIRONMENT = true;
  container = document.createElement('div');
  document.body.append(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
});

describe('LayerManager', () => {
  it('has no coverage row, with or without an active dataset', () => {
    const datasets = datasetsFrom([
      {
        id: 'optical',
        title: 'Optical',
        'earthx:capabilities': {
          roi: true,
          time_range: true,
          band_math: true,
          interpolation: true,
          ml_processing: true,
          quad_pol: false,
          single_coverage_product: false,
        },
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
      },
    ]);
    useAppStore.setState({ datasets, datasetId: 'optical', selectedDatasetIds: ['optical'], layers: [], dock: 'layers' });
    act(() => root.render(<LayerManager />));
    expect(container.textContent).not.toContain('Coverage');
    expect(container.querySelector('.coverage-row')).toBeNull();
    expect(container.textContent).toContain('No layers yet');
  });

  // Otto, 24.10.2026: no kind of layer shows a unit; they stay on the band chips and in the data.
  it('shows no unit on a layer of a dataset that names units', () => {
    const datasets = datasetsFrom([{ id: 'dem', title: 'Elevation', 'earthx:band_units': { data: 'm' } }]);
    const layer: MapLayer = {
      id: 'dem-layer',
      name: 'Elevation · tile',
      visible: true,
      opacity: 1,
      overlays: [{ kind: 'raster', tileUrl: 'https://t/dem/{z}/{x}/{y}', bounds: [0, 0, 1, 1], minZoom: 0, maxZoom: 12 }],
      restore: { datasetId: 'dem', itemIds: [] } as never,
    };
    useAppStore.setState({ datasets, datasetId: 'dem', selectedDatasetIds: ['dem'], layers: [layer], dock: 'layers' });
    act(() => root.render(<LayerManager />));
    expect(container.querySelector('.layer-row')).not.toBeNull();
    expect(container.textContent).not.toMatch(/\bm\b/u);
  });

  // Otto, 23.12.2026: the row of a layer of a dataset read with the user's own key carries no lock. A ⚠ stands where the download would be
  // only while the key cannot show the layer; a valid key or one not confirmed yet says nothing, nor does a layer of any other dataset.
  describe('the warning of a layer read with a key', () => {
    const provider = { id: 'example', title: 'Example Space Agency', fields: ['access_key_id', 'secret_access_key'], create_key_url: 'https://www.example.org/keys' };
    const datasets = datasetsFrom([
      { id: 'keyed', title: 'Keyed radar', 'earthx:access': { cors: null, account: 'free_account', account_provider: 'example', account_paths: ['W3'], provider } },
      { id: 'dem', title: 'Elevation' },
    ] as never);
    const layer = (id: string, datasetId: string): MapLayer => ({
      id,
      name: id,
      visible: true,
      opacity: 1,
      overlays: [{ kind: 'raster', tileUrl: 'https://t/x/{z}/{x}/{y}', bounds: [0, 0, 1, 1], minZoom: 0, maxZoom: 12 }],
      restore: { datasetId, itemIds: [] } as never,
    });
    const key = (status: string, more: Record<string, unknown> = {}) => ({ provider: 'example', title: 'Example Space Agency', status, expires_on: null, rejected: false, ...more });
    const warnings = () => [...container.querySelectorAll('.layer-row')].map((row) => row.querySelector('[data-col="warn"] .tip.warn')?.getAttribute('data-tip') ?? null);

    beforeEach(() => {
      useAppStore.setState({ datasets, layers: [layer('a', 'keyed'), layer('b', 'dem')], dock: 'layers' });
    });
    afterEach(() => useAccountStore.setState({ state: 'unknown', profile: null, keys: {}, keysRead: false }));

    it('carries no lock in the row', () => {
      useAccountStore.setState({ state: 'signedIn', keys: {}, keysRead: true });
      act(() => root.render(<LayerManager />));
      expect(container.querySelector('.layer-row .catalogue-lock, .layer-row .lm-name svg')).toBeNull();
    });

    it.each([
      ['valid', {}, null],
      ['unconfirmed', {}, null],
      ['unchecked', {}, null],
      ['unavailable', {}, 'Key for Example Space Agency not accepted – update it in the Data catalogue'],
      ['invalid', {}, 'Key for Example Space Agency not accepted – update it in the Data catalogue'],
      ['none', { rejected: true }, 'Key for Example Space Agency not accepted – update it in the Data catalogue'],
      ['expired', {}, 'Key for Example Space Agency expired – update it in the Data catalogue'],
      ['none', { rejected: true, expires_on: '2026-01-31' }, 'Key for Example Space Agency expired – update it in the Data catalogue'],
      ['none', {}, 'No key for Example Space Agency – add one in the Data catalogue'],
    ])('warns for a key %s %o only where it cannot show the layer', (status, more, text) => {
      useAccountStore.setState({ state: 'signedIn', keys: { example: key(status, more) as never }, keysRead: true });
      act(() => root.render(<LayerManager />));
      expect(warnings()).toEqual([text, null]);
    });

    it('says nothing before the statuses are read, and warns for a removed key at once', () => {
      useAccountStore.setState({ state: 'signedIn', profile: { keys: true } as never, keys: {}, keysRead: false });
      act(() => root.render(<LayerManager />));
      expect(warnings()).toEqual([null, null]);
      act(() => useAccountStore.setState({ keys: { example: key('valid') as never }, keysRead: true }));
      expect(warnings()).toEqual([null, null]);
      act(() => useAccountStore.setState({ keys: {} }));
      expect(warnings()).toEqual(['No key for Example Space Agency – add one in the Data catalogue', null]);
    });

    // Otto, 26.12.2026 (M6-39 J10): a layer the browser does not keep has its own ⚠; beside another ⚠ it is the second line.
    it.each([
      ['full', "Not kept after a reload – this browser's storage is full"],
      ['off', 'Not kept after a reload – this browser does not keep layers'],
    ] as const)('warns for a layer not kept (%s), below another warning', (why, text) => {
      useAccountStore.setState({ state: 'signedIn', keys: {}, keysRead: true });
      useAppStore.setState({ notKeptLayers: { a: why, b: why } });
      act(() => root.render(<LayerManager />));
      expect(warnings()).toEqual([`No key for Example Space Agency – add one in the Data catalogue\n${text}`, text]);
      act(() => useAppStore.setState({ notKeptLayers: {} }));
      expect(warnings()).toEqual(['No key for Example Space Agency – add one in the Data catalogue', null]);
    });

    it('warns signed out, where no key reads the tiles', () => {
      useAccountStore.setState({ state: 'signedOut', keys: {}, keysRead: false });
      act(() => root.render(<LayerManager />));
      expect(warnings()).toEqual(['No key for Example Space Agency – add one in the Data catalogue', null]);
    });
  });

  // M4-28: a click arrives at the row it was made on — also when every row has the
  // same name and shows the same picture, and after the list was reordered.
  describe('a click on a row', () => {
    const layer = (id: string): MapLayer => ({
      id,
      name: 'Optical · same name',
      visible: true,
      opacity: 1,
      overlays: [{ kind: 'raster', tileUrl: 'https://t/same/{z}/{x}/{y}', bounds: [0, 0, 1, 1], minZoom: 0, maxZoom: 12 }],
      restore: { datasetId: null, itemIds: [] } as never,
    });
    const rows = () => [...container.querySelectorAll('.layer-row')];
    const click = (el: Element | null | undefined) => act(() => el?.dispatchEvent(new MouseEvent('click', { bubbles: true })));
    const flags = () => useAppStore.getState().layers.map((l) => `${l.id}:${l.visible ? 1 : 0}`);

    beforeEach(() => {
      useAppStore.setState({ datasets: [], layers: ['one', 'two', 'three', 'four', 'five'].map(layer), dock: 'layers' });
      act(() => root.render(<LayerManager />));
    });

    it('switches the layer of that row and no other', () => {
      click(rows()[2].querySelector('[data-col="eye"]'));
      expect(flags()).toEqual(['one:1', 'two:1', 'three:0', 'four:1', 'five:1']);
      click(rows()[2].querySelector('[data-col="eye"]'));
      expect(flags()).toEqual(['one:1', 'two:1', 'three:1', 'four:1', 'five:1']);
    });

    it('still reaches its own layer after the rows were moved', () => {
      click(rows()[3].querySelector('button[data-tip="Move up"]'));
      click(rows()[2].querySelector('button[data-tip="Move up"]'));
      expect(useAppStore.getState().layers.map((l) => l.id)).toEqual(['one', 'four', 'two', 'three', 'five']);
      click(rows()[1].querySelector('[data-col="eye"]')); // "four", now second
      expect(flags()).toEqual(['one:1', 'four:0', 'two:1', 'three:1', 'five:1']);
      click(rows()[4].querySelector('button[data-tip="Remove layer"]')); // "five"
      confirmRemoval();
      click(rows()[3].querySelector('[data-col="eye"]')); // "three"
      expect(flags()).toEqual(['one:1', 'four:0', 'two:1', 'three:0']);
    });

    it('lands on the layers clicked in quick succession, each once', () => {
      for (const i of [0, 4, 2, 0, 3, 4]) click(rows()[i].querySelector('[data-col="eye"]'));
      expect(flags()).toEqual(['one:1', 'two:1', 'three:0', 'four:0', 'five:1']);
    });

    it('on the name chooses the layer for the view and leaves the order of the list alone', () => {
      const restore = {
        focusMode: true,
        downloaded: {},
        appliedRender: {},
        activeGroupIndex: 0,
        selectedIds: [],
        itemIds: [],
        groupItemIds: [],
        aoi: null,
        cropToAoi: false,
        datasetId: null,
      };
      useAppStore.setState({ layers: useAppStore.getState().layers.map((l) => ({ ...l, restore })) });
      click(rows()[3].querySelector('.lm-name'));
      expect(useAppStore.getState().viewLayerId).toBe('four');
      expect(useAppStore.getState().layers.map((l) => l.id)).toEqual(['one', 'two', 'three', 'four', 'five']);
      click(rows()[1].querySelector('.lm-name'));
      expect(useAppStore.getState().viewLayerId).toBe('two');
      expect(useAppStore.getState().layers.map((l) => l.id)).toEqual(['one', 'two', 'three', 'four', 'five']);
    });

    it('sets the opacity of that row only', () => {
      const slider = rows()[1].querySelector('input.lm-opacity') as HTMLInputElement;
      const set = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!;
      act(() => {
        set.call(slider, '0.25');
        slider.dispatchEvent(new Event('input', { bubbles: true }));
      });
      expect(useAppStore.getState().layers.map((l) => l.opacity)).toEqual([1, 0.25, 1, 1, 1]);
    });
  });

  // Otto, 20.10.2026: every row has the same places, and a button that is missing leaves its place empty.
  describe('the rows', () => {
    const base = { visible: true, opacity: 1, overlays: [] };
    const restore = { datasetId: 'ds', itemIds: ['scene'], groupItemIds: [['scene']], aoi: null, cropToAoi: false } as unknown as MapLayer['restore'];
    const result = (over: object) => ({
      jobID: 'AbCdEfGhIjKlMnOpQrSt_-',
      expires: new Date(Date.now() + 86_400_000).toISOString(),
      gsd: 10,
      resampled: null,
      expired: false,
      dataType: 'float32',
      stats: null,
      ...over,
    });
    const kinds: MapLayer[] = [
      { ...base, id: 'scene', name: 'Optical · a scene with a download', restore },
      { ...base, id: 'bare', name: 'Optical · a layer without scenes', restore: { ...restore, itemIds: [] } },
      { ...base, id: 'preview', name: 'Preview · NDVI', derived: 'preview', restore },
      { ...base, id: 'result', name: 'Result · Band math', derived: 'result', result: result({}), restore },
      { ...base, id: 'old', name: 'Result · expired and resampled', derived: 'result', result: result({ expired: true, resampled: true }), restore },
      { ...base, id: 'long', name: 'Optical · '.padEnd(200, 'long name '), restore },
    ];
    const rows = () => [...container.querySelectorAll('.layer-row')];
    const places = (row: Element) => [...row.children].map((c) => c.getAttribute('data-col'));

    beforeEach(() => {
      useAppStore.setState({ datasets: [], layers: kinds, dock: 'layers' });
      act(() => root.render(<LayerManager />));
    });

    it('have the thirteen places in the same order, whatever the kind of layer (the button of the legend since M5-62)', () => {
      expect(rows()).toHaveLength(kinds.length);
      for (const row of rows()) {
        expect(places(row)).toEqual(['grip', 'legend-toggle', 'eye', 'name', 'warn', 'rename', 'opacity', 'up', 'down', 'process', 'zoom', 'download', 'remove']);
      }
    });

    it('keep every button at its place when the download or the note is missing', () => {
      const at = (id: string, col: string) => rows()[kinds.findIndex((k) => k.id === id)].querySelector(`[data-col="${col}"]`)!;
      // A layer without scenes, a preview: no download; the place is there and empty.
      for (const id of ['bare', 'preview']) {
        const empty = at(id, 'download');
        expect(empty.getAttribute('aria-hidden')).toBe('true');
        expect(empty.tagName).toBe('SPAN');
        expect(empty.textContent).toBe('');
        expect(empty.className).toBe('lm-slot');
      }
      expect(at('scene', 'download').tagName).toBe('BUTTON');
      expect(at('result', 'download').tagName).toBe('A');
      // These layers draw nothing yet, so they have no extent: the place of "Zoom to layer" is empty, as the one of the download (UI-09).
      for (const k of kinds) {
        const zoom = at(k.id, 'zoom');
        expect([zoom.tagName, zoom.getAttribute('aria-hidden'), zoom.className]).toEqual(['SPAN', 'true', 'lm-slot']);
      }
      // The other buttons are the ones of every row, in the same class.
      for (const col of ['eye', 'up', 'down', 'remove']) {
        for (const row of rows()) expect(row.querySelector(`[data-col="${col}"]`)?.tagName).toBe('BUTTON');
      }
      // ⚙ is a button on every row; a result's is one where the browser keeps the order of its job (NM4-05b), and its place is empty
      // where it does not (these results have no job in the list).
      for (const k of kinds) {
        const gear = at(k.id, 'process');
        expect(gear.tagName).toBe(k.result ? 'SPAN' : 'BUTTON');
        expect(gear.getAttribute('aria-hidden') === 'true').toBe(Boolean(k.result));
      }
      // Nothing lies between the download and the bin (UI-09): a layer has no place of its own for a note.
      for (const row of rows()) {
        expect(row.querySelector('[data-col="note"]')).toBeNull();
        expect(row.querySelector('[data-col="remove"]')?.previousElementSibling?.getAttribute('data-col')).toBe('download');
      }
    });

    it('say their notes in a symbol with a tooltip, in the place of a warning left of the pencil (Otto, 23.12.2026)', () => {
      const row = rows()[kinds.findIndex((k) => k.id === 'old')];
      const note = row.querySelector('.lm-note')!;
      expect(note.getAttribute('data-col')).toBe('warn');
      expect(note.nextElementSibling?.getAttribute('data-col')).toBe('rename');
      expect(row.querySelector('[data-col="download"]')!.className).toBe('lm-slot');
      // Every other row keeps the place, empty.
      for (const other of rows().filter((r) => r !== row)) expect(other.querySelector('[data-col="warn"]')!.className).toBe('lm-slot');
      expect(note.className).toBe('lm-note');
      expect(note.querySelector('.tip')?.getAttribute('data-tip')).toBe(EXPIRED_LAYER_TEXT);
      // No text of a note lies in the row, which keeps its height.
      // A result that was resampled has no note any more (NM4-65 part 7): the warning came before its job.
      expect(rows()[kinds.findIndex((k) => k.id === 'old')].textContent).not.toContain('Resampled');
    });

    it('have no tooltip at a name, also not at one that is cut (Otto, 4.11.2026)', () => {
      const name = rows()[kinds.length - 1].querySelector<HTMLElement>('[data-col="name"]')!;
      expect(name.hasAttribute('data-tip')).toBe(false);
    });
  });
});

// NM4-27 (Otto, 27.10.2026): while a job is deleted its result stays in the list, locked and not drawn; "Restore" shows it
// again, and when the day is over the entry goes.
// NM4-50 (Otto, 28.10.2026): the switch of a layer is an eye, open while the layer is shown and struck through while it is
// hidden; the tooltip says what a click does.
describe('the eye of a layer', () => {
  const scene = (id: string, visible: boolean): MapLayer => ({
    id,
    name: id,
    visible,
    opacity: 1,
    overlays: [{ kind: 'raster', tileUrl: 'https://t/{z}/{x}/{y}', bounds: [0, 0, 1, 1], minZoom: 0, maxZoom: 12 }],
    restore: { datasetId: 'dem', itemIds: [] } as never,
  });
  const eye = (id: string) => container.querySelectorAll('.layer-row')[id === 'shown' ? 0 : 1].querySelector('[data-col="eye"]') as HTMLButtonElement;

  beforeEach(() => {
    useAppStore.setState({ layers: [scene('shown', true), scene('hidden', false)], dock: 'layers' });
    act(() => root.render(<LayerManager />));
  });

  it('is open for a shown layer and struck through for a hidden one, with a drawing and no text glyph', () => {
    expect(eye('shown').querySelector('svg')).not.toBeNull();
    expect(eye('shown').querySelector('svg.lucide-eye')).not.toBeNull();
    expect(eye('shown').classList.contains('off')).toBe(false); // no colour for "hidden": the crossed eye says it
    expect(eye('hidden').querySelector('svg.lucide-eye-off')).not.toBeNull();
    expect(eye('hidden').classList.contains('off')).toBe(false);
    expect(eye('shown').textContent).toBe('');
  });

  it('says "Hide layer" while shown and "Show layer" while hidden', () => {
    expect(eye('shown').getAttribute('data-tip')).toBe(HIDE_LAYER_TIP);
    expect(eye('shown').getAttribute('aria-label')).toBe(HIDE_LAYER_TIP);
    expect(eye('hidden').getAttribute('data-tip')).toBe(SHOW_LAYER_TIP);
    expect(eye('shown').getAttribute('aria-pressed')).toBe('true');
    expect(eye('hidden').getAttribute('aria-pressed')).toBe('false');
  });

  it('switches the layer with a click, and the eye follows', () => {
    act(() => eye('shown').click());
    expect(useAppStore.getState().layers.map((l) => l.visible)).toEqual([false, false]);
    expect(eye('shown').getAttribute('data-tip')).toBe(SHOW_LAYER_TIP);
    expect(eye('shown').querySelector('svg.lucide-eye-off')).not.toBeNull();
    act(() => eye('hidden').click());
    expect(useAppStore.getState().layers.map((l) => l.visible)).toEqual([false, true]);
    expect(eye('hidden').getAttribute('data-tip')).toBe(HIDE_LAYER_TIP);
  });
});

describe('the result layer of a deleted job', () => {
  const DAY = 86_400_000;
  const restore = { datasetId: 'ds', itemIds: [], groupItemIds: [], aoi: null, cropToAoi: false } as unknown as MapLayer['restore'];
  const resultLayer = (id: string, job: string, over: object = {}): MapLayer => ({
    id,
    name: `Result · ${id}`,
    visible: true,
    opacity: 1,
    overlays: [],
    derived: 'result',
    restore,
    result: { jobID: job, expires: new Date(NOW + 7 * DAY).toISOString(), gsd: 10, resampled: null, expired: false, dataType: 'float32', stats: null, ...over },
  });
  const rows = () => [...container.querySelectorAll<HTMLElement>('.layer-row')];
  const deleteJobAt = (n: number, until: number) =>
    act(() => useProcessingStore.setState({ jobs: [jobEntry(n, { phase: 'dismissed', deletedUntil: new Date(until).toISOString(), serverDeleted: true })] }));

  beforeEach(() => {
    vi.useFakeTimers({ toFake: ['Date', 'setTimeout', 'clearTimeout'], now: NOW });
    resetJobs();
    useAppStore.setState({ datasets: [], layers: [resultLayer('a', jobId(1)), resultLayer('b', jobId(2))], dock: 'layers' });
    act(() => root.render(<LayerManager />));
  });

  afterEach(() => {
    resetJobs();
    vi.useRealTimers();
  });

  it('is locked once the job is deleted: the reason is the tooltip, the row says nothing', () => {
    deleteJobAt(1, NOW + DAY);
    const [locked, free] = rows();
    expect(locked.classList.contains('locked')).toBe(true);
    expect(free.classList.contains('locked')).toBe(false);
    const eye = locked.querySelector<HTMLElement>('[data-col="eye"]')!;
    // One reason for every control the deleted job locks, the eye and the download too (Otto, 11.11.2026).
    expect(eye.getAttribute('data-tip')).toBe(LOCKED_LAYER_TIP);
    expect(eye.getAttribute('aria-disabled')).toBe('true');
    expect(locked.querySelector('[data-col="opacity"]')?.hasAttribute('disabled')).toBe(true);
    const download = locked.querySelector<HTMLButtonElement>('[data-col="download"]')!;
    expect([download.tagName, download.disabled, download.getAttribute('data-tip')]).toEqual(['BUTTON', true, LOCKED_LAYER_TIP]);
    expect(locked.querySelector('[data-col="note"]')).toBeNull();
    expect(locked.textContent).not.toMatch(/delet|restore|job/iu);
    expect(useAppStore.getState().layers[0].result?.deleted).toBe(true);
    expect(useAppStore.getState().layers[1].result?.deleted).toBeFalsy();
  });

  it('names the reason of everything it locks, and of the arrows at the ends of the list (UI-04)', () => {
    deleteJobAt(1, NOW + DAY);
    expect(lockedWithoutReason(container)).toEqual([]);
    const [first, last] = rows();
    expect(first.querySelector('[data-col="up"]')?.getAttribute('data-tip')).toBe('Already at the top');
    expect(last.querySelector('[data-col="down"]')?.getAttribute('data-tip')).toBe('Already at the bottom');
    expect(first.querySelector('[data-col="rename"]')?.getAttribute('data-tip')).toBe('Job deleted: restore it first');
  });

  it('finds a locked control without a reason (counter-check of the rule)', () => {
    const probe = document.createElement('div');
    probe.innerHTML = '<button disabled>Find</button><button disabled data-tip="Find">Find</button><button disabled data-tip="Type a place name first">Find</button><button disabled title="Type a place name first">Find</button>';
    expect(lockedWithoutReason(probe)).toEqual(['Find', 'Find', 'Find']);
  });

  it('keeps its thirteen places', () => {
    deleteJobAt(1, NOW + DAY);
    expect([...rows()[0].children].map((c) => c.getAttribute('data-col'))).toEqual(['grip', 'legend-toggle', 'eye', 'name', 'warn', 'rename', 'opacity', 'up', 'down', 'process', 'zoom', 'download', 'remove']);
  });

  it('cannot be switched on with the eye while it is locked, and can still be removed', () => {
    deleteJobAt(1, NOW + DAY);
    act(() => rows()[0].querySelector<HTMLElement>('[data-col="eye"]')!.dispatchEvent(new MouseEvent('click', { bubbles: true })));
    expect(useAppStore.getState().layers[0].visible).toBe(true);
    act(() => rows()[0].querySelector<HTMLElement>('[data-col="remove"]')!.dispatchEvent(new MouseEvent('click', { bubbles: true })));
    confirmRemoval();
    expect(useAppStore.getState().layers.map((l) => l.id)).toEqual(['b']);
  });

  it('is shown again, as it was, once the job is restored', () => {
    act(() => useAppStore.getState().toggleLayerVisible('a'));
    act(() => useAppStore.getState().toggleLayerVisible('a'));
    deleteJobAt(1, NOW + DAY);
    act(() => useProcessingStore.setState({ jobs: [jobEntry(1)] }));
    const layer = useAppStore.getState().layers[0];
    expect(layer.result?.deleted).toBe(false);
    expect(layer.visible).toBe(true);
    expect(rows()[0].classList.contains('locked')).toBe(false);
    expect(rows()[0].querySelector('[data-col="eye"]')?.getAttribute('data-tip')).toBe('Hide layer');
  });

  it('goes from the list when the day is over, on the minute and not before', () => {
    deleteJobAt(1, NOW + 5000);
    expect(rows()).toHaveLength(2);
    act(() => {
      vi.advanceTimersByTime(4900);
    });
    expect(rows()).toHaveLength(2);
    act(() => {
      vi.advanceTimersByTime(400);
    });
    expect(useAppStore.getState().layers.map((l) => l.id)).toEqual(['b']);
    expect(rows()).toHaveLength(1);
  });

  it('is not there at all for a job whose day was over before the page was open', () => {
    deleteJobAt(1, NOW - 1000);
    expect(useAppStore.getState().layers.map((l) => l.id)).toEqual(['b']);
  });

  it('closes the view of the layer that goes', () => {
    act(() => useAppStore.setState({ resultViewLayerId: 'a' }));
    deleteJobAt(1, NOW - 1000);
    expect(useAppStore.getState().resultViewLayerId).toBeNull();
  });

  it('leaves the layers of other jobs, and a layer that is no result, alone', () => {
    const scene: MapLayer = { id: 'scene', name: 'Optical · scene', visible: true, opacity: 1, overlays: [], restore };
    act(() => useAppStore.setState({ layers: [resultLayer('a', jobId(1)), scene] }));
    deleteJobAt(2, NOW + DAY);
    expect(useAppStore.getState().layers.map((l) => [l.id, l.result?.deleted])).toEqual([['a', undefined], ['scene', undefined]]);
  });
});

// Otto, 3.11.2026: the row removes with a bin and renames with a pencil, as the settings bar does.
describe('the bin and the pencil of a row', () => {
  const plain = (id: string, name: string): MapLayer => ({
    id,
    name,
    visible: true,
    opacity: 1,
    overlays: [],
    restore: { focusMode: false, downloaded: {}, appliedRender: {}, activeGroupIndex: 0, selectedIds: [], itemIds: [], groupItemIds: [], aoi: null, cropToAoi: false, datasetId: null },
  });
  const row = () => container.querySelector('.layer-row')!;
  const nameField = () => row().querySelector<HTMLInputElement>('input[aria-label="Layer name"]');
  const typeName = (text: string, key: string) =>
    act(() => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(nameField(), text);
      nameField()!.dispatchEvent(new Event('input', { bubbles: true }));
      nameField()!.dispatchEvent(new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true }));
    });

  beforeEach(() => {
    useAppStore.setState({ datasets: [], layers: [plain('A', 'Optical · day')], dock: 'layers' });
    act(() => root.render(<LayerManager />));
  });

  it('removes the layer with a bin named "Remove layer", no ✕ any more', () => {
    const bin = row().querySelector<HTMLButtonElement>('[data-col="remove"]')!;
    expect(bin.getAttribute('aria-label')).toBe('Remove layer');
    expect(bin.querySelector('svg')).not.toBeNull();
    expect(bin.textContent).not.toContain('✕');
    act(() => bin.click());
    confirmRemoval();
    expect(useAppStore.getState().layers).toEqual([]);
  });

  it('renames the layer with its pencil; Enter keeps the name, the settings bar shows it too', () => {
    act(() => row().querySelector<HTMLButtonElement>('[data-col="rename"]')!.click());
    expect(nameField()!.value).toBe('Optical · day');
    typeName('Lake', 'Enter');
    expect(useAppStore.getState().layers[0].name).toBe('Lake');
    expect(row().querySelector('.lm-name')!.textContent).toBe('Lake');
  });

  it('keeps the name it had for an empty one, and Esc ends the renaming without a change', () => {
    act(() => row().querySelector<HTMLButtonElement>('[data-col="rename"]')!.click());
    typeName('  ', 'Enter');
    expect(useAppStore.getState().layers[0].name).toBe('Optical · day');
    act(() => row().querySelector<HTMLButtonElement>('[data-col="rename"]')!.click());
    typeName('Other', 'Escape');
    expect(useAppStore.getState().layers[0].name).toBe('Optical · day');
    expect(nameField()).toBeNull();
  });
});
