// @vitest-environment jsdom
//
// `confirmDownload` needs real DOM APIs (`document.createElement('a')`,
// `URL.createObjectURL`) to trigger the browser's save dialog — split into
// its own file with the jsdom pragma rather than switching `store.test.ts`'s
// whole suite over, so the (larger) rest of that file keeps running under
// the faster, dependency-free default environment.
//
// Review finding on M3-17: a group dropped for not touching the AOI at all
// has to be visible to the user, not only inside the ZIP's ATTRIBUTION.txt —
// `api/tiler.py::download_crop`'s `X-Total-Groups`/`X-Skipped-Groups`
// headers (api.ts::downloadCrop) are how the dialog finds out.

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { datasetsFrom } from './datasets';
import { useAppStore } from './store';
import type { Collection, StacItem } from './types';

const AOI: GeoJSON.Polygon = {
  type: 'Polygon',
  coordinates: [
    [
      [0, 40],
      [20, 40],
      [20, 55],
      [0, 55],
      [0, 40],
    ],
  ],
};

const CAPABILITIES = {
  roi: true,
  time_range: true,
  band_math: true,
  interpolation: true,
  ml_processing: true,
  quad_pol: false,
  single_coverage_product: false,
};

const COG_DATASET: Collection = {
  id: 'sentinel-2-c1-l2a',
  title: 'Sentinel-2 L2A',
  'earthx:capabilities': CAPABILITIES,
  'earthx:viewer': {
    group_by: ['datetime'],
    min_zoom: 0,
    max_zoom: 19,
    browse: 'quicklook',
    quicklook_nodata_max: 16,
    results_group_by: ['datetime'],
    overview: 'own' as const,
    overview_resampling: null,
    overview_substitute: null,
  },
  'earthx:format': 'cog',
  'earthx:license_flags': {
    spdx_id: null,
    name: 'Sentinel Data Legal Notice',
    url: 'https://example.org/legal-notice',
    commercial_use: true,
    distribution: true,
    derivatives: true,
    share_alike: false,
    attribution_required: true,
    tier: 'processing',
    attribution_modified: 'Contains modified Copernicus Sentinel data {year}',
    attribution_unmodified: 'Copernicus Sentinel data {year}',
    terms_url: null,
    terms_notice: null,
  },
  'earthx:default_render': {
    title: 'True colour',
    assets: ['visual'],
    rescale: null,
    colormap_name: null,
    expression: null,
    resampling: 'nearest',
  },
};

function cogScene(id: string): StacItem {
  return { id, properties: { datetime: '2026-07-24T10:00:00Z' }, assets: { visual: { href: `https://data.test/${id}.tif` } } };
}

function textResponse(status: number): Response {
  return { ok: status >= 200 && status < 300, status, statusText: 'x', json: async () => ({}) } as Response;
}

function zipResponse(headers: Record<string, string>): Response {
  return {
    ok: true,
    status: 200,
    statusText: 'OK',
    headers: new Headers(headers),
    blob: async () => new Blob(['zip-bytes']),
  } as unknown as Response;
}

describe('confirmDownload — the skipped-groups notice (review finding on M3-17)', () => {
  beforeEach(async () => {
    const items = [cogScene('S1'), cogScene('S2')];
    useAppStore.setState({
      datasets: datasetsFrom([COG_DATASET]),
      datasetId: COG_DATASET.id,
      items,
      groups: [
        { key: ['a'], label: 'Overpass A', items: [items[0]] },
        { key: ['b'], label: 'Overpass B', items: [items[1]] },
      ],
      activeGroupIndex: 0,
      selectedIds: ['S1', 'S2'],
      aoi: AOI,
      downloadDialogLayerId: null,
      downloadSelection: false,
      downloadOutcome: null,
      downloadOriginalLinks: null,
      downloadSkippedGroupsNotice: null,
      downloading: false,
      error: null,
      notice: null,
    });
    vi.stubGlobal('fetch', vi.fn());
    useAppStore.getState().openDownloadForSelection('crop');
    // The table of bands is asked for first (here the stub gives none); the downloads wait for it.
    await vi.waitFor(() => expect(useAppStore.getState().downloadBandsLoading).toBe(false));
    vi.stubGlobal('URL', Object.assign(URL, { createObjectURL: vi.fn(() => 'blob:x'), revokeObjectURL: vi.fn() }));
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {});
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it('no group dropped: closes the dialog with the ordinary "Downloaded" notice', async () => {
    vi.mocked(fetch).mockResolvedValue(zipResponse({ 'X-Total-Groups': '2', 'X-Skipped-Groups': '0' }));

    await useAppStore.getState().confirmDownload();

    const s = useAppStore.getState();
    expect(s.downloadDialogLayerId).toBeNull();
    expect(s.downloadSelection).toBe(false);
    expect(s.downloadOutcome).toBeNull();
    expect(s.downloadSkippedGroupsNotice).toBeNull();
    expect(s.notice).toMatch(/^Downloaded /);
  });

  it('sends the applied look of the view for the QGIS style of each file (M5-64), and none without one', async () => {
    vi.mocked(fetch).mockResolvedValue(zipResponse({ 'X-Total-Groups': '2', 'X-Skipped-Groups': '0' }));
    useAppStore.setState({ appliedRender: { band: 'red', colormapName: 'viridis', rescale: '0.02,0.24' } });
    await useAppStore.getState().confirmDownload();
    const sent = vi.mocked(fetch).mock.calls.find(([url]) => String(url).endsWith('/download'));
    expect(JSON.parse(String(sent?.[1]?.body)).style).toEqual({ band: 'red', colormap: 'viridis', range: [0.02, 0.24] });

    vi.mocked(fetch).mockClear();
    useAppStore.getState().openDownloadForSelection('crop');
    await vi.waitFor(() => expect(useAppStore.getState().downloadBandsLoading).toBe(false));
    useAppStore.setState({ appliedRender: {} });
    await useAppStore.getState().confirmDownload();
    const plain = vi.mocked(fetch).mock.calls.find(([url]) => String(url).endsWith('/download'));
    expect(JSON.parse(String(plain?.[1]?.body))).not.toHaveProperty('style');
  });

  it('one group dropped: the dialog stays open with an English hint, singular wording', async () => {
    vi.mocked(fetch).mockResolvedValue(zipResponse({ 'X-Total-Groups': '3', 'X-Skipped-Groups': '1' }));

    await useAppStore.getState().confirmDownload();

    const s = useAppStore.getState();
    expect(s.downloadSelection).toBe(true); // still open
    expect(s.downloadSkippedGroupsNotice).toBe('1 of 3 groups did not overlap the AOI and was skipped.');
    expect(s.notice).toBeNull(); // not also raised as the ordinary notice
  });

  it('more than one group dropped: plural wording', async () => {
    vi.mocked(fetch).mockResolvedValue(zipResponse({ 'X-Total-Groups': '4', 'X-Skipped-Groups': '2' }));

    await useAppStore.getState().confirmDownload();

    expect(useAppStore.getState().downloadSkippedGroupsNotice).toBe(
      '2 of 4 groups did not overlap the AOI and were skipped.',
    );
  });

  it('closing the dialog after the hint clears it', async () => {
    vi.mocked(fetch).mockResolvedValue(zipResponse({ 'X-Total-Groups': '2', 'X-Skipped-Groups': '1' }));
    await useAppStore.getState().confirmDownload();
    expect(useAppStore.getState().downloadSkippedGroupsNotice).not.toBeNull();

    useAppStore.getState().closeDownloadDialog();

    const s = useAppStore.getState();
    expect(s.downloadSkippedGroupsNotice).toBeNull();
    expect(s.downloadDialogLayerId).toBeNull();
    expect(s.downloadSelection).toBe(false);
  });

  it('a download failure still reports the usual error, not the skip notice', async () => {
    vi.mocked(fetch).mockResolvedValue(textResponse(502));

    await useAppStore.getState().confirmDownload();

    const s = useAppStore.getState();
    expect(s.error).toMatch(/Download failed/);
    expect(s.downloadSkippedGroupsNotice).toBeNull();
    expect(s.downloadSelection).toBe(true); // dialog stays open to show the error
  });
});

describe('confirmDownload — a crop too large for a direct download (M4-11b-2)', () => {
  const DETAIL = 'This download would be about 1.8 GB, more than the 500 MB limit.';

  function refused(status: number, headers: Record<string, string> = {}): Response {
    return new Response(JSON.stringify({ detail: DETAIL }), {
      status,
      headers: { 'Content-Type': 'application/json', ...headers },
    });
  }

  beforeEach(async () => {
    const items = [cogScene('S1'), cogScene('S2')];
    useAppStore.setState({
      datasets: datasetsFrom([COG_DATASET]),
      datasetId: COG_DATASET.id,
      items,
      groups: [{ key: ['a'], label: 'Overpass A', items }],
      activeGroupIndex: 0,
      selectedIds: ['S1', 'S2'],
      aoi: AOI,
      downloadDialogLayerId: null,
      downloadSelection: false,
      downloadOutcome: null,
      downloadExportOffer: null,
      downloading: false,
      error: null,
      notice: null,
    });
    vi.stubGlobal('fetch', vi.fn());
    useAppStore.getState().openDownloadForSelection('crop');
    // The table of bands is asked for first (here the stub gives none); the downloads wait for it.
    await vi.waitFor(() => expect(useAppStore.getState().downloadBandsLoading).toBe(false));
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it.each(['available', 'too-large'] as const)('a 413 with X-Export-Job: %s becomes the offer, not an error', async (hint) => {
    vi.mocked(fetch).mockImplementation(async () => refused(413, { 'X-Export-Job': hint }));
    await useAppStore.getState().confirmDownload();
    const s = useAppStore.getState();
    expect(s.error).toBeNull();
    expect(s.downloading).toBe(false);
    expect(s.downloadSelection).toBe(true);
    expect(s.downloadExportOffer).toEqual({
      id: expect.any(Number),
      request: { datasetId: COG_DATASET.id, groups: [['S1', 'S2']], assets: ['visual'], aoi: AOI },
      message: DETAIL,
      exportJob: hint,
    });
  });

  it('a 413 without the header keeps the text of today, with no offer', async () => {
    vi.mocked(fetch).mockImplementation(async () => refused(413));
    await useAppStore.getState().confirmDownload();
    const s = useAppStore.getState();
    expect(s.error).toBe(`Download failed: ${DETAIL}`);
    expect(s.downloadExportOffer).toBeNull();
  });

  it('a point AOI is cropped like an area, and a refusal of it is an offer too (M5-69)', async () => {
    useAppStore.setState({ aoi: { type: 'Point', coordinates: [10, 50] } });
    vi.mocked(fetch).mockImplementation(async () => refused(413, { 'X-Export-Job': 'available' }));
    await useAppStore.getState().confirmDownload();
    expect(useAppStore.getState().downloadExportOffer?.request.aoi).toEqual({ type: 'Point', coordinates: [10, 50] });
  });

  it('the offer goes with a change of the choice, with the dialog, and with the next attempt', async () => {
    vi.mocked(fetch).mockImplementation(async () => refused(413, { 'X-Export-Job': 'available' }));
    await useAppStore.getState().confirmDownload();
    expect(useAppStore.getState().downloadExportOffer).not.toBeNull();
    useAppStore.getState().setDownloadForm('multi_band');
    expect(useAppStore.getState().downloadExportOffer).toBeNull();

    useAppStore.getState().setDownloadForm('per_band');
    await useAppStore.getState().confirmDownload();
    useAppStore.getState().closeDownloadDialog();
    expect(useAppStore.getState().downloadExportOffer).toBeNull();

    useAppStore.getState().openDownloadForSelection('crop');
    await vi.waitFor(() => expect(useAppStore.getState().downloadBandsLoading).toBe(false));
    await useAppStore.getState().confirmDownload();
    vi.mocked(fetch).mockImplementation(async () => refused(502));
    await useAppStore.getState().confirmDownload();
    expect(useAppStore.getState().downloadExportOffer).toBeNull();
  });
});

// M5-48 J8: the crop of data read with the user's own key is always an export job; the tiler, which locks such data, is never asked.
describe('confirmDownload — a crop of data read with a key', () => {
  const KEYED: Collection = {
    ...COG_DATASET,
    'earthx:access': {
      account: 'free_account',
      account_provider: 'example',
      account_paths: ['W3'],
      provider: { id: 'example', title: 'Example Space Agency', fields: ['access_key_id', 'secret_access_key'], create_key_url: 'https://www.example.org/keys' },
    },
  } as unknown as Collection;

  beforeEach(async () => {
    const items = [cogScene('S1'), cogScene('S2')];
    useAppStore.setState({
      datasets: datasetsFrom([KEYED]),
      datasetId: KEYED.id,
      items,
      groups: [{ key: ['a'], label: 'Overpass A', items }],
      activeGroupIndex: 0,
      selectedIds: ['S1', 'S2'],
      aoi: AOI,
      downloadDialogLayerId: null,
      downloadSelection: false,
      downloadOutcome: null,
      downloadExportOffer: null,
      downloading: false,
      error: null,
      notice: null,
    });
    vi.stubGlobal('fetch', vi.fn(async () => new Response('{}', { status: 404 })));
    useAppStore.getState().openDownloadForSelection('crop');
    await vi.waitFor(() => expect(useAppStore.getState().downloadBandsLoading).toBe(false));
    vi.mocked(fetch).mockClear();
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('offers the export job at once and asks the tiler for nothing', async () => {
    await useAppStore.getState().confirmDownload();
    const s = useAppStore.getState();
    expect(fetch).not.toHaveBeenCalled();
    expect(s.error).toBeNull();
    expect(s.downloading).toBe(false);
    expect(s.downloadExportOffer).toEqual({
      id: expect.any(Number),
      request: { datasetId: KEYED.id, groups: [['S1', 'S2']], assets: ['visual'], aoi: AOI },
      message: 'Data that needs your own key is cut by a job on the platform, with your key.',
      exportJob: 'available',
      keyed: true,
    });
  });

  it('a crop of data read without a key still goes to the tiler first', async () => {
    useAppStore.setState({ datasets: datasetsFrom([COG_DATASET]), datasetId: COG_DATASET.id });
    vi.mocked(fetch).mockImplementation(async () => new Response(JSON.stringify({ detail: 'refused' }), { status: 502 }));
    await useAppStore.getState().confirmDownload();
    expect(fetch).toHaveBeenCalled();
    expect(useAppStore.getState().downloadExportOffer).toBeNull();
  });
});
