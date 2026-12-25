// @vitest-environment jsdom
//
// The bar of the selection. The two download buttons (M4-11b-2, Zusatz 1a), always both, each disabled with
// its reason; UI-01g: the buttons name what they do for one scene or for several, none says "Full resolution"
// or "Clear", and they are one size.

import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';

import type { DatasetOption } from '../datasets';
import { DRAW_AOI_TO_CROP } from '../download';
import { bboxToPolygon } from '../geoUtils';
import { useAccountStore } from '../accountStore';
import { useAppStore } from '../store';
import type { Collection, StacItem } from '../types';
import ViewBar from './ViewBar';
import { tipOf } from '../fixtures/tips';

declare global {
  // eslint-disable-next-line no-var
  var IS_REACT_ACT_ENVIRONMENT: boolean;
}

const AOI = bboxToPolygon([10.2, 50.2, 10.4, 50.4]);

function item(id: string): StacItem {
  return {
    id,
    collection: 'd',
    bbox: [10, 50, 11, 51],
    properties: { datetime: '2026-07-01T10:00:00Z' },
    assets: { visual: { href: `https://data.test/${id}.tif` } },
  };
}

function dataset(format: string): DatasetOption {
  return {
    id: 'd',
    title: 'Some dataset',
    viewable: true,
    groupBy: ['datetime'],
    zoom: { min: 8, max: 14 },
    browse: 'quicklook',
    quicklookNodataMax: null,
    resultsGroupBy: ['datetime'],
    hasTimeAxis: true,
    collection: {
      id: 'd',
      'earthx:format': format,
      'earthx:default_render': { assets: ['visual'] },
      'earthx:source': { asset_hosts: ['data.test'] },
      'earthx:license_flags': { tier: 'processing' },
    } as unknown as Collection,
  };
}

function select(format: string, aoi: GeoJSON.Polygon | null) {
  const items = [item('A'), item('B')];
  useAppStore.setState({
    datasets: [dataset(format)],
    datasetId: 'd',
    items,
    groups: [{ key: ['2026-07-01'], label: '2026-07-01', items }],
    activeGroupIndex: 0,
    selectedIds: ['A', 'B'],
    aoi,
    downloadDialogLayerId: null,
    downloadSelection: false,
    downloadOutcome: null,
    error: null,
  });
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
  useAppStore.getState().closeDownloadDialog();
});

const button = (label: string) =>
  [...container.querySelectorAll('button')].find((b) => b.textContent?.trim() === label) as HTMLButtonElement;

function show() {
  act(() => root.render(<ViewBar />));
}

describe('the download buttons', () => {
  it.each([
    ['cog', AOI],
    ['cog', null],
    ['zarr', AOI],
    ['zarr', null],
  ])('are both there for a %s dataset with AOI %j', (format, aoi) => {
    select(format, aoi);
    show();
    expect(button('Download merged crop')).toBeDefined();
    expect(button('Download full scenes')).toBeDefined();
    expect([...container.querySelectorAll('button')].map((b) => b.textContent)).not.toContain('Download');
  });

  it('crop: disabled without an AOI, with the reason', () => {
    select('cog', null);
    show();
    expect(button('Download merged crop').disabled).toBe(true);
    expect(tipOf(button('Download merged crop'))).toBe(DRAW_AOI_TO_CROP);
  });

  it('crop: open with an AOI, for a Zarr dataset too', () => {
    select('zarr', AOI);
    show();
    expect(button('Download merged crop').disabled).toBe(false);
  });

  it('originals: open for a COG dataset with and without an AOI', () => {
    for (const aoi of [null, AOI]) {
      select('cog', aoi);
      show();
      expect(button('Download full scenes').disabled).toBe(false);
    }
  });

  it('originals: the tooltip says a ZIP per scene where the source lets the page read its files, with the browser prompt', () => {
    select('cog', null);
    const [only] = useAppStore.getState().datasets;
    useAppStore.setState({ datasets: [{ ...only, collection: { ...only.collection, 'earthx:access': { cors: true } } }] });
    show();
    expect(tipOf(button('Download full scenes'))).toContain('one ZIP of its original files');
    expect(tipOf(button('Download full scenes'))).toContain('may ask once to allow several downloads');
    useAppStore.setState({ selectedIds: ['A'] });
    show();
    expect(tipOf(button('Download full scene'))).toContain('as one ZIP');
    expect(tipOf(button('Download full scene'))).not.toContain('several downloads');
  });

  describe('the tooltip names the scenes and the size before the click (Otto, 31.10.2026)', () => {
    function withSizes(cors: boolean, sizes: (number | null)[]) {
      select('cog', null);
      const [only] = useAppStore.getState().datasets;
      const items = sizes.map((size, i) => ({
        id: `S${i}`,
        properties: { datetime: '2026-07-01T10:00:00Z' },
        assets: { visual: { href: `https://data.test/S${i}.tif`, ...(size === null ? {} : { 'file:size': size }) } },
      }));
      useAppStore.setState({
        datasets: [
          {
            ...only,
            collection: { ...only.collection, 'earthx:access': { cors }, 'earthx:band_units': { visual: null }, 'earthx:auxiliary_assets': ['visual'] },
          },
        ],
        items,
        groups: [{ key: ['x'], label: 'x', items }],
        selectedIds: items.map((it) => it.id),
      });
      show();
      return tipOf(button(items.length === 1 ? 'Download full scene' : 'Download full scenes'));
    }

    it('the number of scenes and the sum of the sizes, first', () => {
      expect(withSizes(true, [4_500_000_000, 5_900_000_000])).toMatch(/^2 scenes · 10\.4 GB\. Download each selected scene as one ZIP/);
      expect(withSizes(true, [887_000_000])).toMatch(/^1 scene · 887 MB\. Download the selected scene as one ZIP/);
    });

    it('where the browser downloads the files itself: the same, with no ZIP', () => {
      const title = withSizes(false, [40_000_000, 40_000_000]);
      expect(title).toMatch(/^2 scenes · 80 MB\. Download the original files/);
      expect(title).not.toContain('ZIP');
    });

    it('a size not known is said so, whole or in part', () => {
      expect(withSizes(true, [null, null])).toMatch(/^2 scenes · size unknown\./);
      expect(withSizes(true, [2_000_000, null])).toMatch(/^2 scenes · 2 MB and more, some sizes unknown\./);
    });

    it('counts the scenes the download takes: the ticked ones, else those of the open group', () => {
      withSizes(true, [1_000_000, 1_000_000, 1_000_000]);
      useAppStore.setState({ selectedIds: ['S0', 'S2'] });
      show();
      expect(tipOf(button('Download full scenes'))).toMatch(/^2 scenes · 2 MB\./);
    });
  });

  it('originals: the tooltip says "file" where the source gives no CORS, and promises no ZIP', () => {
    select('cog', null);
    show();
    expect(tipOf(button('Download full scenes'))).toContain('original files of the selected scenes');
    expect(tipOf(button('Download full scenes'))).not.toContain('ZIP');
  });

  it('originals: disabled for Zarr, with the reason', () => {
    select('zarr', AOI);
    show();
    expect(button('Download full scenes').disabled).toBe(true);
    expect(tipOf(button('Download full scenes'))).toContain('no single original file per scene');
  });

  it('each opens its own dialog: the crop, or the originals with an AOI drawn', () => {
    select('cog', AOI);
    show();
    act(() => button('Download merged crop').dispatchEvent(new MouseEvent('click', { bubbles: true })));
    expect(useAppStore.getState().downloadOutcome).toBe('crop');
    act(() => useAppStore.getState().closeDownloadDialog());
    act(() => button('Download full scenes').dispatchEvent(new MouseEvent('click', { bubbles: true })));
    expect(useAppStore.getState().downloadOutcome).toBe('originals');
    expect(useAppStore.getState().downloadOriginalLinks).toHaveLength(2);
  });
});

describe('the labels of the bar (UI-01g)', () => {
  const labels = () => [...container.querySelectorAll('button')].map((b) => b.textContent?.trim());

  it('name the action for one scene', () => {
    select('cog', AOI);
    act(() => useAppStore.setState({ selectedIds: ['A'] }));
    show();
    expect(labels()).toEqual(['Crop to AOI', 'View whole scene', 'Download crop', 'Download full scene', 'Process']);
  });

  it('say "merged" for several scenes', () => {
    select('cog', AOI);
    show();
    expect(labels()).toEqual([
      'Crop and merge to AOI',
      'View merged scenes',
      'Download merged crop',
      'Download full scenes',
      'Process',
    ]);
  });

  it('have no "Full resolution" label, no "Clear" and no "Add to layers", for one scene or for several', () => {
    for (const selectedIds of [['A'], ['A', 'B']]) {
      select('cog', AOI);
      act(() => useAppStore.setState({ selectedIds }));
      show();
      expect(container.textContent).not.toContain('Full resolution');
      expect(labels()).not.toContain('Clear');
      expect(container.textContent).not.toMatch(/add to layers/i);
    }
  });

  it('say in their tooltips that the view and the downloads are at full resolution', () => {
    select('cog', AOI);
    show();
    expect(tipOf(button('Crop and merge to AOI'))).toContain('full resolution');
    expect(tipOf(button('View merged scenes'))).toContain('full resolution');
    expect(tipOf(button('Download merged crop'))).toContain('full resolution');
  });

  it('put the number above its label, so the count has one box whether it says "scene" or "scenes"', () => {
    select('cog', AOI);
    act(() => useAppStore.setState({ selectedIds: ['A'] }));
    show();
    const count = () => [container.querySelector('.download-count strong')?.textContent, container.querySelector('.download-count span')?.textContent];
    expect(count()).toEqual(['1', 'scene selected']);
    act(() => useAppStore.setState({ selectedIds: ['A', 'B'] }));
    expect(count()).toEqual(['2', 'scenes selected']);
    expect(container.querySelectorAll('.download-count')).toHaveLength(1);
  });

  it('are one size: no button sets a width or height of its own', () => {
    select('cog', AOI);
    show();
    for (const b of container.querySelectorAll('button')) {
      expect(b.getAttribute('style')).toBeNull();
      expect(['btn primary', 'btn']).toContain(b.className);
    }
  });
});

// NM4-53: a view takes the ticks of every dataset of the search; a download and a job work on one dataset.
describe('ticks in several datasets', () => {
  const itemOf = (id: string, collection: string): StacItem => ({ ...item(id), collection });
  const sectionOf = (datasetId: string, items: StacItem[]) => ({
    datasetId,
    items,
    groups: [{ key: ['2026-07-01'], label: '2026-07-01', items }],
    notes: [],
    groupingError: null,
    origin: 'search' as const,
    incomplete: false,
  });

  function twoDatasets(ticks: string[]) {
    const d = [itemOf('A', 'd'), itemOf('B', 'd')];
    const e = [itemOf('E1', 'e')];
    const other = { ...dataset('cog'), id: 'e', title: 'Other dataset' };
    useAppStore.setState({
      datasets: [dataset('cog'), other],
      datasetId: 'd',
      openSectionId: 'd',
      sections: [sectionOf('d', d), sectionOf('e', e)],
      items: d,
      groups: sectionOf('d', d).groups,
      activeGroupIndex: 0,
      selectedIds: ticks,
      aoi: AOI,
      error: null,
    });
    show();
  }

  it('counts the ticks of every dataset and names the spread in the tooltip', () => {
    twoDatasets(['A', 'B', 'E1']);
    expect(container.querySelector('.download-count strong')?.textContent).toBe('3');
    expect(container.querySelector('.download-count')?.getAttribute('data-tip')).toBe('Some dataset 2 · Other dataset 1');
  });

  it('lets the buttons that start a view take them all', () => {
    twoDatasets(['A', 'E1']);
    expect(button('Crop and merge to AOI').disabled).toBe(false);
    expect(button('View merged scenes').disabled).toBe(false);
  });

  it('keeps the download and the job on the open dataset, and says so', () => {
    twoDatasets(['A', 'E1']);
    expect(button('Download crop').disabled).toBe(false);
    expect(tipOf(button('Download crop'))).toContain('Works on the 1 scene ticked in Some dataset only');
    expect(tipOf(button('Process'))).toContain('Works on the 1 scene ticked in Some dataset only');
  });

  it('shows the bar where the ticks are only in another dataset, with the download and the job off and the reason on them', () => {
    twoDatasets(['E1']);
    expect(container.querySelector('.download-count strong')?.textContent).toBe('1');
    expect(button('Crop to AOI').disabled).toBe(false);
    expect(button('Download crop').disabled).toBe(true);
    expect(button('Download full scene').disabled).toBe(true);
    expect(button('Process').disabled).toBe(true);
    expect(tipOf(button('Download crop'))).toContain('Tick scenes in Some dataset first');
  });

  it('says nothing more than before where all ticks are in the open dataset', () => {
    twoDatasets(['A', 'B']);
    expect(container.querySelector('.download-count')?.getAttribute('data-tip')).toBeNull();
    expect(tipOf(button('Download merged crop'))).not.toContain('Works on');
  });
});

// Otto, 23.12.2026: viewing the scenes of a dataset read with the user's own key waits for a key that reads them; a valid key, or one the
// first tile confirms, opens both buttons again.
describe('the view of a dataset read with a key', () => {
  const provider = { id: 'example', title: 'Example Space Agency', fields: ['access_key_id', 'secret_access_key'], create_key_url: 'https://www.example.org/keys' };
  const key = (status: string, more: Record<string, unknown> = {}) => ({ provider: 'example', title: 'Example Space Agency', status, expires_on: null, rejected: false, ...more });
  const views = () => [button('Crop and merge to AOI'), button('View merged scenes')];

  beforeEach(() => {
    select('cog', AOI);
    const [only] = useAppStore.getState().datasets;
    const access = { cors: null, account: 'free_account', account_provider: 'example', account_paths: ['W3'], provider };
    useAppStore.setState({ datasets: [{ ...only, collection: { ...only.collection, 'earthx:access': access } as unknown as Collection }] });
  });
  afterEach(() => useAccountStore.setState({ keys: {} }));

  it.each([
    [undefined, 'Needs a key from Example Space Agency'],
    [key('none'), 'Needs a key from Example Space Agency'],
    [key('none', { rejected: true }), 'Needs a key from Example Space Agency'],
    [key('invalid'), 'Needs a key from Example Space Agency'],
    [key('expired'), 'Needs a key from Example Space Agency'],
    [key('unavailable'), "Example Space Agency doesn't accept this key right now"],
  ])('locks "Crop to AOI" and "View whole scene" with the key %o, the reason in the tooltip', (stored, reason) => {
    useAccountStore.setState({ keys: stored ? { example: stored as never } : {} });
    show();
    for (const view of views()) {
      expect(view.disabled).toBe(true);
      expect(tipOf(view)).toBe(reason);
    }
  });

  it.each(['valid', 'unconfirmed'])('opens both with a key %s, and locks them again once it is gone', (status) => {
    useAccountStore.setState({ keys: { example: key(status) as never } });
    show();
    expect(views().map((view) => view.disabled)).toEqual([false, false]);
    act(() => useAccountStore.setState({ keys: {} }));
    expect(views().map((view) => view.disabled)).toEqual([true, true]);
  });

  it('leaves both open for a dataset without a key', () => {
    select('cog', AOI);
    show();
    expect(views().map((view) => view.disabled)).toEqual([false, false]);
  });

  // M5-48 J3 = 1: a job wants a key its provider confirmed; the crop is one (J8), and so is "Process".
  it.each([
    [undefined, 'Needs a key from Example Space Agency'],
    [key('none', { rejected: true }), 'Needs a key from Example Space Agency'],
    [key('expired'), 'Needs a key from Example Space Agency'],
    [key('unconfirmed'), 'Key stored, not confirmed yet'],
    [key('unavailable'), "Example Space Agency doesn't accept this key right now"],
  ])('locks "Download merged crop" and "Process" with the key %o, the reason in the tooltip', (stored, reason) => {
    useAccountStore.setState({ keys: stored ? { example: stored as never } : {} });
    show();
    for (const job of [button('Download merged crop'), button('Process')]) {
      expect(job.disabled).toBe(true);
      expect(tipOf(job)).toBe(reason);
    }
  });

  it('opens the crop and "Process" with a confirmed key, and locks them again once it is gone', () => {
    useAccountStore.setState({ keys: { example: key('valid') as never } });
    show();
    expect([button('Download merged crop').disabled, button('Process').disabled]).toEqual([false, false]);
    act(() => useAccountStore.setState({ keys: { example: key('unconfirmed') as never } }));
    expect([button('Download merged crop').disabled, button('Process').disabled]).toEqual([true, true]);
  });

  it('links "Download full scenes" to the page at the source, whatever the key', () => {
    const [only] = useAppStore.getState().datasets;
    const page = 'https://www.example.org/browse';
    const source = { ...(only.collection['earthx:source'] as object), page_url: page };
    useAppStore.setState({ datasets: [{ ...only, collection: { ...only.collection, 'earthx:source': source } as unknown as Collection }] });
    show();
    const link = [...container.querySelectorAll('a')].find((a) => a.textContent?.trim() === 'Download full scenes') as HTMLAnchorElement;
    expect(link.getAttribute('href')).toBe(page);
    expect([link.target, link.rel]).toEqual(['_blank', 'noopener noreferrer']);
    expect(tipOf(link)).toBe('Download at the provider');
    expect(button('Download full scenes')).toBeUndefined();
  });

  it('locks "Download full scenes" where the entry has no page at the source', () => {
    show();
    expect(button('Download full scenes').disabled).toBe(true);
    expect(tipOf(button('Download full scenes'))).toBe('No page at the provider to download from');
    expect(useAppStore.getState().downloadSelection).toBe(false);
  });
});
