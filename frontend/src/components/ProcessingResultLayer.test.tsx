// @vitest-environment jsdom
//
// The result of a finished job as a layer (M4-13c-5): "Add to layers" in the details of the job,
// the layer it makes, "Overview" and "Expired". No backend: `fetch` answers the
// TileJSON of the tiler only; the tiles are never requested (the map is not here).

import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { saveShelf } from '../jobShelf';
import type { DatasetOption } from '../datasets';
import type { MapLayer } from '../layers';
import type { Order } from '../processing';
import { layerProcessBlock, NO_COPY_TEXT, setTrackerOptions, useProcessingStore, type JobEntry } from '../processingStore';
import { MIN_REMAINING_MS, resultStats } from '../resultLayer';
import { useAppStore } from '../store';
import JobDetails from './JobDetails';
import LayerManager, { EXPIRED_LAYER_TEXT } from './LayerManager';
import PreviewBadge, { OVERVIEW_TITLE } from './PreviewBadge';

declare global {
  // eslint-disable-next-line no-var
  var IS_REACT_ACT_ENVIRONMENT: boolean;
}

const JOB = 'AbCdEfGhIjKlMnOpQrSt_-';
const RESULT = 'ZyXwVuTsRqPoNmLkJiHg_-';
const HREF = `/results/${RESULT}/WebMercatorQuad/tilejson.json`;
// What the tiler names for any result: every level, from a tile of the coarsest overview to the finest source's.
const TILE_JSON = { bounds: [10, 50, 11, 51], minzoom: 0, maxzoom: 19, data_type: 'float32', tiles: ['http://tiler/x'] };

function entry(over: Partial<JobEntry> = {}): JobEntry {
  return {
    jobID: JOB,
    expires: new Date(Date.now() + 86_400_000).toISOString(),
    status: null,
    phase: 'successful',
    archive: 'result.zip',
    bytes: null,
    resampled: false,
    failure: null,
    failureKind: null,
    normalize: null,
    error: null,
    cancelling: false,
    retrying: false,
    retryRefused: false,
    retryError: null,
    deleting: false,
    deletedUntil: null,
    serverDeleted: false,
    lost: false,
    superseded: false,
    expired: false,
    title: 'Band math · Sentinel-2 L2A',
    tiles: { href: HREF, width: 1000, gsd: 10 },
    statistics: null,
    bands: [],
    range: null,
    bandRanges: {},
    shownBand: null,
    dates: null,
    archived: false,
    groupId: null,
    batchId: null,
    part: null,
    order: null,
    createdAt: '2026-10-10T12:00:00Z',
    titleDefault: null,
    ...over,
  };
}

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': status === 200 ? 'application/json' : 'application/problem+json' },
  });
}

let container: HTMLDivElement;
let root: Root;
let fetchMock: ReturnType<typeof vi.fn>;
let tileJson: () => Response | Promise<Response>;

// The notes of the rows of the layer manager: the tooltip of the symbol in the note place of each row.
const notesOfRows = () => [...container.querySelectorAll('.layer-row .lm-note .tip')].map((tip) => tip.getAttribute('data-tip'));

beforeEach(() => {
  globalThis.IS_REACT_ACT_ENVIRONMENT = true;
  sessionStorage.clear();
  localStorage.clear();
  tileJson = () => json(TILE_JSON);
  fetchMock = vi.fn(async (url: string) => {
    if (url === HREF) return tileJson();
    return json({ title: 'Not found' }, 404);
  });
  vi.stubGlobal('fetch', fetchMock);
  useProcessingStore.getState().resetDraft();
  useProcessingStore.setState({ open: true, detailJobID: JOB, jobs: [entry()], preview: null });
  useAppStore.setState({ layers: [], dock: 'layers', mapZoom: 5, viewportBbox: null, notice: null, datasets: [], mapOverview: false });
  container = document.createElement('div');
  document.body.append(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

async function flush() {
  await act(async () => {
    for (let i = 0; i < 5; i++) await Promise.resolve();
  });
}

function button(label: string | RegExp, within: Element = container): HTMLButtonElement | undefined {
  return [...within.querySelectorAll('button')].find((b) =>
    typeof label === 'string' ? b.textContent?.trim() === label || b.getAttribute('aria-label') === label : label.test(b.textContent ?? '') || label.test(b.getAttribute('aria-label') ?? ''),
  ) as HTMLButtonElement | undefined;
}

function click(element: HTMLElement | undefined) {
  if (!element) throw new Error(`nothing to click in ${container.textContent}`);
  act(() => element.dispatchEvent(new MouseEvent('click', { bubbles: true })));
}

const layers = () => useAppStore.getState().layers;

async function showOnMap() {
  act(() => root.render(<JobDetails />));
  click(button('Add to layers'));
  await flush();
}

describe('"Add to layers" in the details of a finished job', () => {
  it('is one button, with no menu behind it', () => {
    act(() => root.render(<JobDetails />));
    const add = button('Add to layers');
    expect(add).toBeDefined();
    expect(add?.hasAttribute('aria-expanded')).toBe(false);
    click(add);
    expect(container.textContent).not.toContain('As a new layer');
    expect(container.textContent).not.toContain('Replace');
  });

  it('is not offered for a job without tiles (an export, a result from before the link)', () => {
    useProcessingStore.setState({ jobs: [entry({ tiles: null })] });
    act(() => root.render(<JobDetails />));
    expect(button('Add to layers')).toBeUndefined();
  });

  it.each([
    ['still running', { phase: 'active' as const }],
    ['failed', { phase: 'failed' as const }],
    ['dismissed', { phase: 'dismissed' as const }],
    ['gone', { phase: 'gone' as const }],
    ['known to be expired', { expired: true }],
  ])('is not offered for a job that is %s', (_, over) => {
    useProcessingStore.setState({ jobs: [entry(over)] });
    act(() => root.render(<JobDetails />));
    expect(button('Add to layers')).toBeUndefined();
  });

  it('is gone from a minute before the results go, and the row says "Expired"', () => {
    vi.useFakeTimers();
    useProcessingStore.setState({ jobs: [entry({ expires: new Date(Date.now() + MIN_REMAINING_MS + 5000).toISOString() })] });
    act(() => root.render(<JobDetails />));
    expect(button('Add to layers')).toBeDefined();
    act(() => {
      vi.advanceTimersByTime(5100);
    });
    expect(button('Add to layers')).toBeUndefined();
    expect(container.querySelector('.pm-facts dd')?.textContent).toBe('Expired');
  });
});

describe('the layer a result becomes', () => {
  it('is named after the operator and holds the tiles of the result', async () => {
    await showOnMap();
    expect(fetchMock).toHaveBeenCalledWith(HREF, expect.anything());
    expect(layers()).toHaveLength(1);
    const layer = layers()[0];
    expect(layer.name).toBe('Result · Band math');
    expect(layer.derived).toBe('result');
    expect(layer.visible).toBe(true);
    expect(layer.result).toEqual({ jobID: JOB, expires: expect.any(String), gsd: 10, resampled: false, expired: false, dataType: 'float32', stats: null, preset: null, look: null });
    expect(layer.overlays).toEqual([
      {
        kind: 'raster',
        tileUrl: `/results/${RESULT}/tiles/WebMercatorQuad/{z}/{x}/{y}?tilesize=256&colormap_name=rdylgn&rescale=-1%2C1`,
        bounds: [10, 50, 11, 51],
        minZoom: 0,
        maxZoom: 19, // the map asks the tiler for the levels the TileJSON names and stretches none past them
      },
    ]);
  });

  // NM4-65 part 3: the acquisition date of the scenes of the job, kept with the job, shows on the layer of its result.
  it('carries the day of the scenes of its job, and none where the job has none', async () => {
    useProcessingStore.setState({ jobs: [entry({ dates: '2026-07-01 – 2026-07-06' })] });
    await showOnMap();
    expect(layers()[0].date).toBe('2026-07-01 – 2026-07-06');
    act(() => useAppStore.setState({ layers: [] }));
    useProcessingStore.setState({ jobs: [entry({ dates: null })] });
    await showOnMap();
    expect(layers()[0]).not.toHaveProperty('date');
  });

  // NM4-65 part 4: a range the job was saved with, typed in percentiles, shows "%" again on the layer.
  it('carries the percentiles the range of its job was typed as', async () => {
    useProcessingStore.setState({ jobs: [entry({ range: { vmin: '3', vmax: '97', colormap: 'viridis', percent: { low: '3', high: '97' } } })] });
    await showOnMap();
    expect(layers()[0].result).toMatchObject({ percent: { low: '3', high: '97' } });
    act(() => useAppStore.setState({ layers: [] }));
    useProcessingStore.setState({ jobs: [entry({ range: { vmin: '3', vmax: '97', colormap: 'viridis' } })] });
    await showOnMap();
    expect(layers()[0].result).not.toHaveProperty('percent');
  });

  it('is drawn with the range of the preview, as it stands', async () => {
    useProcessingStore.setState({ range: { vmin: '0', vmax: '0.5', colormap: 'viridis' } });
    await showOnMap();
    expect(layers()[0].overlays[0]).toMatchObject({
      tileUrl: expect.stringContaining('colormap_name=viridis&rescale=0%2C0.5'),
    });
  });

  describe('with the statistics of the result (M4-32b)', () => {
    const DEM = { minimum: 100, maximum: 2400, mean: 900, count: 1000, valid_percent: 100, percentile_2: 180, percentile_98: 1900 };
    const NDVI = { minimum: -0.3, maximum: 0.9, mean: 0.4, count: 1000, valid_percent: 90, percentile_2: -0.05, percentile_98: 0.8 };
    const properties = (statistics: object, extra: object = {}) => ({ bands: [{ name: 'b', data_type: 'float32', statistics }], ...extra });
    const EXPRESSION = { 'processing:expression': { format: 'numexpr', expression: '(a-b)/(a+b)' } };
    const urlOfLayer = () => (layers()[0].overlays[0] as { tileUrl: string }).tileUrl;

    it('is drawn with 2–98 % of the AOI in viridis for a DEM, not a single colour', async () => {
      useProcessingStore.setState({ jobs: [entry({ statistics: resultStats(properties(DEM)) })] });
      await showOnMap();
      expect(urlOfLayer()).toContain('colormap_name=viridis&rescale=180%2C1900');
    });

    it('is drawn like before for an index: −1…1 in rdylgn', async () => {
      useProcessingStore.setState({ jobs: [entry({ statistics: resultStats(properties(NDVI, EXPRESSION)) })] });
      await showOnMap();
      expect(urlOfLayer()).toContain('colormap_name=rdylgn&rescale=-1%2C1');
    });

    it('is drawn with the range the job was started with by hand, before the statistics', async () => {
      const hand = { vmin: '0', vmax: '3000', colormap: 'terrain' };
      useProcessingStore.setState({ jobs: [entry({ statistics: resultStats(properties(DEM)), range: hand })] });
      await showOnMap();
      expect(urlOfLayer()).toContain('colormap_name=terrain&rescale=0%2C3000');
    });

    it('is drawn at −1…1 in rdylgn when the user applied that very range by hand, whatever the statistics say', async () => {
      useProcessingStore.setState({
        jobs: [entry({ statistics: resultStats(properties(DEM)), range: { vmin: '-1', vmax: '1', colormap: 'rdylgn' } })],
      });
      await showOnMap();
      expect(urlOfLayer()).toContain('colormap_name=rdylgn&rescale=-1%2C1');
    });

    it('is drawn with its own statistics when the range of the panel was set by hand for another job', async () => {
      // An NDVI preview with a range by hand; the DEM job before it was started without one.
      useProcessingStore.setState({
        range: { vmin: '0', vmax: '0.5', colormap: 'greys' },
        jobs: [entry({ statistics: resultStats(properties(DEM)), range: null })],
      });
      await showOnMap();
      expect(urlOfLayer()).toContain('colormap_name=viridis&rescale=180%2C1900');
    });

    it('keeps the range of one job from the result of another', async () => {
      const OTHER = 'QrStUvWxYzAbCdEfGhIjKl';
      const OTHER_HREF = `/results/${OTHER}/WebMercatorQuad/tilejson.json`;
      fetchMock.mockImplementation(async (url: string) => (url === HREF || url === OTHER_HREF ? tileJson() : json({}, 404)));
      useProcessingStore.setState({
        jobs: [
          entry({ statistics: resultStats(properties(DEM)), range: { vmin: '0', vmax: '3000', colormap: 'terrain' } }),
          entry({ jobID: 'ZZCdEfGhIjKlMnOpQrSt_-', tiles: { href: OTHER_HREF, width: 1000, gsd: 10 }, statistics: resultStats(properties(DEM)) }),
        ],
      });
      await useProcessingStore.getState().showResultOnMap(JOB);
      await useProcessingStore.getState().showResultOnMap('ZZCdEfGhIjKlMnOpQrSt_-');
      const urls = layers().map((l) => (l.overlays[0] as { tileUrl: string }).tileUrl);
      expect(urls.filter((u) => u.includes('terrain'))).toHaveLength(1);
      expect(urls.filter((u) => u.includes('colormap_name=viridis&rescale=180%2C1900'))).toHaveLength(1);
    });

    it('is drawn with the range of the panel for a job without statistics', async () => {
      useProcessingStore.setState({ jobs: [entry({ statistics: null })] });
      await showOnMap();
      expect(urlOfLayer()).toContain('colormap_name=rdylgn&rescale=-1%2C1');
    });

    describe('read from the results document of a job', () => {
      const STATUS = { jobID: JOB, status: 'successful', message: '', progress: 100, expires: new Date(Date.now() + 86_400_000).toISOString() };

      afterEach(() => setTrackerOptions({}));

      async function readJob(result: Record<string, unknown>, range: JobEntry['range'] = null) {
        const document = { result: { href: `/processing/jobs/${JOB}/results/result.tif`, properties: result }, tiles: { href: HREF } };
        fetchMock.mockImplementation(async (url: string) => {
          if (url === HREF) return tileJson();
          if (url === `/processing/jobs/${JOB}/results`) return json(document);
          return json({ title: 'Not found' }, 404);
        });
        setTrackerOptions({ EventSource: null, fetchJob: async () => STATUS as never, pollMs: 60_000 });
        useProcessingStore.setState({ jobs: [] });
        // As a reload does: the browser remembers the job, the server says it is done, the results are read.
        saveShelf({
          jobs: [
            {
              jobID: JOB, expires: STATUS.expires, title: 'Reproject · Copernicus DEM', titleDefault: null, createdAt: '2026-10-10T12:00:00Z',
              archived: false, groupId: null, batchId: null, part: null, range, bandRanges: {}, shownBand: null, dates: null, order: null,
              deletedUntil: null, serverDeleted: false, lost: false, superseded: false,
            },
          ],
          batches: [],
          groups: [],
        });
        act(() => useProcessingStore.getState().resumeJobs());
        await flush();
        return useProcessingStore.getState().jobs[0];
      }

      it('keeps the statistics of the AOI at the job, and draws the layer from them', async () => {
        const job = await readJob(properties(DEM));
        expect(job.statistics).toEqual({
          bands: [{ minimum: 100, maximum: 2400, percentile2: 180, percentile98: 1900 }],
          expression: false,
        });
        act(() => root.render(<JobDetails />));
        click(button('Add to layers'));
        await flush();
        expect(urlOfLayer()).toContain('colormap_name=viridis&rescale=180%2C1900');
      });

      it('keeps the expression, so that an index is known by its values', async () => {
        const job = await readJob(properties(NDVI, EXPRESSION));
        expect(job.statistics?.expression).toBe(true);
      });

      it('has no range of its own where none was set by hand', async () => {
        const job = await readJob(properties(DEM));
        expect(job.range).toBeNull();
      });

      it('takes the range set by hand up again with the job, and the layer is drawn with it (UI-01 §6.4)', async () => {
        const job = await readJob(properties(DEM), { vmin: '0', vmax: '3000', colormap: 'magma' });
        expect(job.range).toEqual({ vmin: '0', vmax: '3000', colormap: 'magma' });
        act(() => root.render(<JobDetails />));
        click(button('Add to layers'));
        await flush();
        expect(urlOfLayer()).toContain('colormap_name=magma&rescale=0%2C3000');
      });

      it('has none for a document from before they were written, and the layer is drawn as before', async () => {
        const job = await readJob({ bands: [{ name: 'b', data_type: 'float32' }], gsd: 10 });
        expect(job.statistics).toBeNull();
        expect(job.tiles).not.toBeNull();
        act(() => root.render(<JobDetails />));
        click(button('Add to layers'));
        await flush();
        expect(urlOfLayer()).toContain('colormap_name=rdylgn&rescale=-1%2C1');
      });
    });
  });

  // Otto, 11.11.2026: only a band of classes is drawn as it is.
  it('is drawn with a range when the result is whole numbers that are no classes', async () => {
    tileJson = () => json({ ...TILE_JSON, data_type: 'uint16' });
    await showOnMap();
    expect((layers()[0].overlays[0] as { tileUrl: string }).tileUrl).toMatch(/rescale=/u);
  });

  it('is drawn as it is when the result is the class band of its dataset', async () => {
    const mask = { asset: 'map', band: 'map', classes: [{ value: 10, label: 'Tree cover' }], suggested: [], reference: '', note: '' };
    useAppStore.setState({ datasets: [{ id: 'land-cover', viewable: true, collection: { id: 'land-cover', 'earthx:mask': mask } } as unknown as DatasetOption] });
    useProcessingStore.setState({
      jobs: [entry({ order: { recipe_version: 2, inputs: [{ name: 'input', dataset: 'land-cover', groups: [['T1']] }], steps: [], output: { kind: 'raster', format: 'cog', dtype: 'uint8', bands: ['map'] } } as unknown as Order, bands: [{ name: 'map', stats: null, expression: null }] })],
    });
    tileJson = () => json({ ...TILE_JSON, data_type: 'uint8' });
    await showOnMap();
    expect(layers()[0].overlays[0]).toMatchObject({ tileUrl: `/results/${RESULT}/tiles/WebMercatorQuad/{z}/{x}/{y}?tilesize=256` });
    expect(layers()[0].result?.classes).toBe(true);
  });

  it('carries no address, no order and no AOI in its text', async () => {
    useAppStore.setState({ aoi: { type: 'Polygon', coordinates: [[[10.1, 50.1], [10.2, 50.1], [10.2, 50.2], [10.1, 50.1]]] } });
    await showOnMap();
    const text = JSON.stringify(layers()[0].overlays) + layers()[0].name;
    expect(text).not.toContain('10.1');
    expect(text).not.toContain('X-Amz');
    expect(text).not.toContain('objectstore');
    expect(layers()[0].restore.itemIds).toEqual([]);
  });

  it('is cut to the area by the tiler, not by the browser: the layer is the same with an AOI, without one, and after a reload', async () => {
    await showOnMap();
    const plain = layers()[0].overlays;
    act(() => useAppStore.setState({ layers: [], aoi: { type: 'Polygon', coordinates: [[[10.1, 50.1], [10.2, 50.1], [10.2, 50.2], [10.1, 50.1]]] }, cropToAoi: true }));
    useProcessingStore.setState({ jobs: [entry()] });
    await showOnMap();
    expect(layers()[0].overlays).toEqual(plain);
    expect(layers()[0].restore.cropToAoi).toBe(false);
    expect(JSON.stringify(layers()[0].overlays)).not.toMatch(/clip|aoi|polygon/i);
  });

  it('works out the pixel size of a geographic result from the columns', async () => {
    useProcessingStore.setState({ jobs: [entry({ tiles: { href: HREF, width: 1000, gsd: null } })] });
    tileJson = () => json({ ...TILE_JSON, bounds: [0, -0.5, 1, 0.5] });
    await showOnMap();
    expect(layers()[0].result?.gsd).toBeCloseTo(111.32, 1);
  });

  it('is one layer for a job, however often it is asked for', async () => {
    await showOnMap();
    act(() => useAppStore.getState().toggleLayerVisible(layers()[0].id));
    expect(layers()[0].visible).toBe(false);
    click(button('Add to layers'));
    await flush();
    expect(layers()).toHaveLength(1);
    expect(layers()[0].visible).toBe(true);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it('is one layer for two clicks while the TileJSON is on its way', async () => {
    let answer: (response: Response) => void = () => {};
    const gate = new Promise<Response>((resolve) => (answer = resolve));
    tileJson = () => gate.then((response) => response.clone());
    act(() => root.render(<JobDetails />));
    for (let i = 0; i < 2; i++) {
      click(button('Add to layers'));
    }
    expect(fetchMock).toHaveBeenCalledTimes(2);
    await act(async () => {
      answer(json(TILE_JSON));
    });
    await flush();
    expect(layers()).toHaveLength(1);
  });

  it('is processed further only with the order of its job: without it the place of ⚙ is empty, and it is not downloaded as scenes', async () => {
    await showOnMap();
    // This job keeps no copy of its order (NM4-05b, Otto 31.10.2026): there is nothing to process, and nothing brings it back.
    expect(layerProcessBlock(layers()[0], [])).toBe(NO_COPY_TEXT);
    act(() => root.render(<LayerManager />));
    expect(container.querySelector('.icon-btn[data-tip="Process this layer"]')).toBeNull();
    expect(button('Process layer')).toBeUndefined();
    const empty = container.querySelector('.layer-row [data-col="process"]');
    expect(empty?.tagName).toBe('SPAN');
    expect(empty?.getAttribute('aria-hidden')).toBe('true');
    // Thirteen places; the legend of the layer (M5-62) stands under them and is no place.
    expect([...container.querySelector('.layer-row')!.children].filter((c) => c.getAttribute('data-col') !== 'legend')).toHaveLength(13);
    expect(button('Download')).toBeUndefined();
  });

  // Otto, 24.10.2026: units are on the band chips of the panel and in the data, never in the layer manager.
  it('shows no unit in its row, though the result states one', async () => {
    useProcessingStore.setState({
      jobs: [entry({ statistics: resultStats({ bands: [{ name: 'data', unit: 'm', statistics: { count: 4, minimum: 1, maximum: 9 } }] }) })],
    });
    await showOnMap();
    expect(layers()[0].result).not.toHaveProperty('unit');
    act(() => root.render(<LayerManager />));
    expect(container.querySelector('.lm-note')).toBeNull();
    expect(container.textContent).not.toMatch(/\bunit\b/iu);
  });

  // NM4-65 part 7: the exclamation mark "Resampled to a common grid" is gone; the warning comes before the job.
  it('says nothing in its row of a result that was resampled to a common grid, and shows no symbol', async () => {
    useProcessingStore.setState({ jobs: [entry({ resampled: true })] });
    await showOnMap();
    act(() => root.render(<LayerManager />));
    expect(notesOfRows()).toEqual([]);
    expect(container.querySelector('.lm-note')).toBeNull();
    expect(container.textContent).not.toContain('Resampled');
  });
});

describe('when the result cannot be shown', () => {
  it('says "Expired" when the tiler answers 410, and makes no layer', async () => {
    tileJson = () => json({ detail: 'the result has expired' }, 410);
    await showOnMap();
    expect(layers()).toEqual([]);
    expect(useProcessingStore.getState().jobs[0].expired).toBe(true);
    act(() => root.render(<JobDetails />));
    expect(container.querySelector('.pm-facts dd')?.textContent).toBe('Expired');
    expect(button('Add to layers')).toBeUndefined();
  });

  it.each([
    ['404', () => json({ detail: 'there is no such result' }, 404)],
    ['503', () => json({ detail: 'the result store is not available; try again' }, 503)],
    ['a body that is no TileJSON', () => json({ bounds: 'everywhere' })],
    ['a reply that is no JSON', () => new Response('<html>', { status: 200 })],
  ])('writes the reason in the row on %s, and makes no layer', async (_, reply) => {
    tileJson = reply;
    await showOnMap();
    expect(layers()).toEqual([]);
    expect(useProcessingStore.getState().jobs[0].expired).toBe(false);
    expect(container.querySelector('.error')?.textContent).toContain('could not be shown on the map');
  });

  it('asks again after an error, and the error goes', async () => {
    tileJson = () => json({ detail: 'down' }, 503);
    await showOnMap();
    expect(container.querySelector('.error')).not.toBeNull();
    tileJson = () => json(TILE_JSON);
    click(button('Add to layers'));
    await flush();
    expect(layers()).toHaveLength(1);
    expect(container.querySelector('.error')).toBeNull();
  });

  it('asks nothing of a job that is past its minute', async () => {
    useProcessingStore.setState({ jobs: [entry({ expires: new Date(Date.now() + MIN_REMAINING_MS - 1000).toISOString() })] });
    await useProcessingStore.getState().showResultOnMap(JOB);
    expect(fetchMock).not.toHaveBeenCalled();
    expect(layers()).toEqual([]);
    expect(useProcessingStore.getState().jobs[0].expired).toBe(true);
  });

  it.each([
    ['an unknown job', 'unknown-job-id-00000000'],
    ['a job without tiles', JOB],
  ])('does nothing for %s', async (_, jobID) => {
    useProcessingStore.setState({ jobs: [entry({ tiles: null })] });
    await useProcessingStore.getState().showResultOnMap(jobID);
    expect(fetchMock).not.toHaveBeenCalled();
    expect(layers()).toEqual([]);
  });
});

describe('a result layer that expires', () => {
  function pinResult(expiresInMs: number): MapLayer {
    useAppStore.getState().pinDerivedLayer({
      name: 'Result · Band math',
      derived: 'result',
      result: { jobID: JOB, expires: new Date(Date.now() + expiresInMs).toISOString(), gsd: 10, resampled: null, expired: false, dataType: 'float32', stats: null },
      overlays: [{ kind: 'raster', tileUrl: 'https://t/{z}', bounds: [10, 50, 11, 51], minZoom: 0, maxZoom: 14 }],
      itemIds: [],
      cropToAoi: false,
    });
    return layers()[0];
  }

  it('is marked a minute before its results go, by one timer', () => {
    vi.useFakeTimers();
    pinResult(MIN_REMAINING_MS + 10_000);
    act(() => root.render(<LayerManager />));
    expect(notesOfRows()).toEqual([]);
    act(() => {
      vi.advanceTimersByTime(9_900);
    });
    expect(layers()[0].result?.expired).toBe(false);
    act(() => {
      vi.advanceTimersByTime(300);
    });
    expect(layers()[0].result?.expired).toBe(true);
    expect(notesOfRows()).toEqual([EXPIRED_LAYER_TEXT]);
  });

  it('is marked at once when it was already inside the last minute', () => {
    pinResult(MIN_REMAINING_MS - 1000);
    act(() => root.render(<LayerManager />));
    expect(layers()[0].result?.expired).toBe(true);
  });

  it('marks only the layers that are due', () => {
    vi.useFakeTimers();
    pinResult(MIN_REMAINING_MS + 5_000);
    useAppStore.getState().pinDerivedLayer({
      name: 'Result · other',
      derived: 'result',
      result: { jobID: 'Other-job-id-0000000000', expires: new Date(Date.now() + 86_400_000).toISOString(), gsd: 10, resampled: null, expired: false, dataType: 'float32', stats: null },
      overlays: [],
      itemIds: [],
      cropToAoi: false,
    });
    act(() => root.render(<LayerManager />));
    act(() => {
      vi.advanceTimersByTime(5_100);
    });
    expect(layers().map((l) => l.result?.expired)).toEqual([false, true]);
  });

  it('stops its timer when the layer is taken off the list', () => {
    vi.useFakeTimers();
    pinResult(MIN_REMAINING_MS + 5_000);
    act(() => root.render(<LayerManager />));
    act(() => useAppStore.getState().removeLayer(layers()[0].id));
    expect(vi.getTimerCount()).toBe(0);
  });
});

describe('"Overview" over the map', () => {
  function result(over: Partial<NonNullable<MapLayer['result']>> = {}, layer: Partial<MapLayer> = {}) {
    useAppStore.setState({
      layers: [
        {
          id: 'R1',
          name: 'Result · Band math',
          visible: true,
          opacity: 1,
          overlays: [{ kind: 'raster', tileUrl: 'https://t/{z}', bounds: [10, 50, 11, 51], minZoom: 0, maxZoom: 14 }],
          derived: 'result',
          result: { jobID: JOB, expires: new Date(Date.now() + 86_400_000).toISOString(), gsd: 10, resampled: null, expired: false, dataType: 'float32', stats: null, ...over },
          restore: {
            focusMode: false,
            downloaded: {},
            appliedRender: {},
            activeGroupIndex: 0,
            selectedIds: [],
            itemIds: [],
            groupItemIds: [],
            aoi: null,
            cropToAoi: false,
            datasetId: null,
          },
          ...layer,
        },
      ],
    });
  }
  const badge = () => container.querySelector('.preview-badge-dock')?.textContent ?? '';

  it('is on the map while the tile is coarser than the result, and goes when it is not', () => {
    result();
    act(() => root.render(<PreviewBadge />));
    expect(badge()).toBe('Overview');
    expect(container.querySelector('.preview-badge-dock .badge')?.getAttribute('data-tip')).toBe(OVERVIEW_TITLE);
    act(() => useAppStore.setState({ mapZoom: 15 }));
    expect(container.querySelector('.preview-badge-dock')).toBeNull();
    act(() => useAppStore.setState({ mapZoom: 3 }));
    expect(badge()).toBe('Overview');
  });

  describe('no "Zoom in" over the map (Otto, 10.11.2026; the row of the layer says it)', () => {
    const from = (minZoom: number) => ({ overlays: [{ kind: 'raster' as const, tileUrl: 'https://t/{z}', bounds: [10, 50, 11, 51] as [number, number, number, number], minZoom, maxZoom: 14 }] });
    const chips = () => [...container.querySelectorAll('.preview-badge-dock .badge')].map((chip) => chip.textContent);

    it('puts nothing over the map for a layer the map is zoomed out of', () => {
      result({ gsd: null }, from(8));
      act(() => useAppStore.setState({ mapZoom: 3 }));
      act(() => root.render(<PreviewBadge />));
      expect(container.querySelector('.preview-badge-dock')).toBeNull();
    });

    it('says it for the preview of the panel in the tooltip of "Preview", and only there', () => {
      useProcessingStore.setState({
        preview: { key: 'k', title: 'Band math', stepCount: 1, band: null, bands: null, probe: '', measure: '', sceneMeasure: '', areaOrder: null, expression: false, preset: null, look: null, mosaics: [], scenes: [{ id: 'A', bbox: [10, 50, 11, 51], url: 'u' }], needs: [], perScene: false, minZoom: 8, maxZoom: 14, clipToAoi: false, pixelOf: { datasetId: 's2', ids: [], assets: [] }, overview: null },
      });
      act(() => useAppStore.setState({ mapZoom: 3 }));
      act(() => root.render(<PreviewBadge />));
      expect(chips()).toEqual(['Preview']);
      expect(container.querySelector('.preview-badge-dock .badge')?.getAttribute('data-tip')).toContain('Nothing shown at this zoom: the preview is drawn from zoom 7.');
      act(() => useAppStore.setState({ mapZoom: 9 }));
      expect(container.querySelector('.preview-badge-dock .badge')?.getAttribute('data-tip') ?? '').not.toContain('Nothing shown');
    });
  });

  it.each([
    ['switched off', {}, { visible: false }],
    ['expired', { expired: true }, {}],
    ['of an unknown pixel size', { gsd: null }, {}],
  ])('is not on the map for a layer that is %s', (_, over, layer) => {
    result(over, layer);
    act(() => root.render(<PreviewBadge />));
    expect(container.querySelector('.preview-badge-dock')).toBeNull();
  });

  it('is the same mark with the same tooltip where the map draws an overview of a dataset (Otto, 16.11.2026, UI-08), and is there once', () => {
    act(() => useAppStore.setState({ mapOverview: true }));
    act(() => root.render(<PreviewBadge />));
    expect(badge()).toBe('Overview');
    expect(container.querySelector('.preview-badge-dock .badge')?.getAttribute('data-tip')).toBe(OVERVIEW_TITLE);
    result();
    act(() => root.render(<PreviewBadge />));
    expect(badge()).toBe('Overview');
    act(() => useAppStore.setState({ mapOverview: false, layers: [] }));
    expect(container.querySelector('.preview-badge-dock')).toBeNull();
  });

  it('stands beside "Preview" when both are on the map', () => {
    result();
    useProcessingStore.setState({ preview: { key: 'k', title: 'Band math', stepCount: 1, band: null, bands: null, probe: '', measure: '', sceneMeasure: '', areaOrder: null, expression: false, preset: null, look: null, mosaics: [], scenes: [], needs: [], perScene: false, minZoom: 8, maxZoom: 14, clipToAoi: false, pixelOf: { datasetId: 's2', ids: [], assets: [] }, overview: null } });
    act(() => root.render(<PreviewBadge />));
    expect(badge()).toBe('PreviewOverview');
  });

  it('is not the "Preview" of a preview layer', () => {
    result({}, { derived: 'preview', result: undefined });
    act(() => root.render(<PreviewBadge />));
    expect(container.querySelector('.preview-badge-dock')).toBeNull();
  });
});
