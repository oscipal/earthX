// M6-39 J9 (Otto, 25.12.2026, Teil A): a layer that came back after a reload has no search behind it. Chosen in the layer manager, its
// view fetches its scenes from `api` itself, so that band, colormap and "Process" work without a search, and nothing signed is kept.

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { accountBlock } from './account';
import { datasetsFrom } from './datasets';
import type { MapLayer } from './layers';
import { layerProcessBlock } from './processingStore';
import { processBlockReason } from './processingOrder';
import { useAppStore } from './store';
import type { Collection, StacItem } from './types';
import { bandAssetsOf } from './viewBand';
import { imagesOf, sectionsForView } from './viewImages';

const INITIAL = useAppStore.getState();
const DATASET = 'optical';
const COLLECTION = {
  type: 'Collection',
  id: DATASET,
  title: 'Optical',
  description: 'Made up',
  license: 'CC0-1.0',
  links: [],
  extent: { spatial: { bbox: [[0, 40, 20, 60]] }, temporal: { interval: [['2026-01-01T00:00:00Z', null]] } },
  'earthx:format': 'cog',
  'earthx:license_flags': { tier: 'processing' },
  'earthx:capabilities': { roi: true, time_range: true, band_math: true, interpolation: true, ml_processing: true, quad_pol: false, single_coverage_product: false },
  'earthx:viewer': { group_by: ['datetime'], min_zoom: 0, max_zoom: 14, browse: 'quicklook', quicklook_nodata_max: null, results_group_by: ['datetime'] },
  'earthx:default_render': { title: 'Red', assets: ['red'], rescale: [[0, 3000]], colormap_name: null, expression: null, resampling: 'nearest' },
} as unknown as Collection;
const cog = { type: 'image/tiff; application=geotiff; profile=cloud-optimized', roles: ['data'] };

function scene(id: string): StacItem {
  return {
    type: 'Feature',
    id,
    collection: DATASET,
    bbox: [10, 47, 11, 48],
    geometry: { type: 'Polygon', coordinates: [[[10, 47], [11, 47], [11, 48], [10, 48], [10, 47]]] },
    properties: { datetime: '2026-07-03T10:00:00Z' },
    assets: { red: { href: 'https://example.invalid/red.tif', ...cog }, nir: { href: 'https://example.invalid/nir.tif', ...cog } },
    links: [],
  } as unknown as StacItem;
}

// A layer of the view of `itemIds`, as it comes back from `earthx.layers` after a reload.
function restored(id: string, itemIds: string[]): MapLayer {
  const downloaded = Object.fromEntries(
    itemIds.map((it) => [it, { datasetId: DATASET, tileUrl: `/collections/${DATASET}/items/${it}/tiles/WebMercatorQuad/{z}/{x}/{y}?asset=red`, bounds: [10, 47, 11, 48] as [number, number, number, number], asset: 'red', minZoom: 0, maxZoom: 14 }]),
  );
  return {
    id,
    name: 'Optical · 2026-07-03',
    visible: true,
    opacity: 1,
    overlays: [],
    restore: { focusMode: true, downloaded, appliedRender: { rescale: '0,3000' }, activeGroupIndex: 0, selectedIds: itemIds, itemIds, groupItemIds: [itemIds], aoi: null, cropToAoi: false, datasetId: DATASET },
  };
}

const fetcher = vi.fn<typeof fetch>();
const asked = (): string[] => fetcher.mock.calls.map(([url]) => String(url)).filter((url) => url.includes('/stac/collections/'));

beforeEach(() => {
  useAppStore.setState({ ...INITIAL, datasets: datasetsFrom([COLLECTION]), layers: [] }, true);
  fetcher.mockReset();
  fetcher.mockImplementation(async (input) => {
    const url = String(input);
    const match = /\/stac\/collections\/optical\/items\/([^/?]+)$/u.exec(url);
    if (match && match[1] !== 'gone') return Response.json(scene(decodeURIComponent(match[1])));
    return new Response(JSON.stringify({ detail: 'not found' }), { status: 404, headers: { 'Content-Type': 'application/json' } });
  });
  vi.stubGlobal('fetch', fetcher);
});

afterEach(() => {
  vi.unstubAllGlobals();
  useAppStore.setState(INITIAL, true);
});

const shownItemOf = () => {
  const s = useAppStore.getState();
  const sections = sectionsForView(s);
  const image = imagesOf(s.downloaded, sections, s.datasets)[0];
  return sections.flatMap((section) => section.items).find((item) => item.id === image?.ids[0]);
};

describe('a layer chosen without a search', () => {
  it('fetches its scenes from api, and the view knows its bands', async () => {
    useAppStore.setState({ layers: [restored('L1', ['A1'])] });
    expect(bandAssetsOf(shownItemOf(), COLLECTION)).toEqual([]);
    useAppStore.getState().selectLayer('L1');
    await vi.waitFor(() => expect(useAppStore.getState().layerScenes.map((item) => item.id)).toEqual(['A1']));
    expect(asked()).toEqual(['/stac/collections/optical/items/A1']);
    expect(bandAssetsOf(shownItemOf(), COLLECTION)).toEqual(['red', 'nir']);
    // Not a search result: the list of the results stays as it was.
    expect(useAppStore.getState().sections).toEqual([]);
    expect(useAppStore.getState().items).toEqual([]);
  });

  it('asks a scene once while the page lives, and not one the search holds', async () => {
    useAppStore.setState({ layers: [restored('L2', ['B1', 'B2'])], items: [scene('B2')], datasetId: DATASET });
    useAppStore.getState().selectLayer('L2');
    await vi.waitFor(() => expect(useAppStore.getState().layerScenes).toHaveLength(1));
    useAppStore.getState().selectLayer('L2');
    await useAppStore.getState().loadLayerScenes('L2');
    expect(asked()).toEqual(['/stac/collections/optical/items/B1']);
  });

  it('does without a scene the catalog no longer has', async () => {
    useAppStore.setState({ layers: [restored('L3', ['gone', 'C1'])] });
    await useAppStore.getState().loadLayerScenes('L3');
    expect(useAppStore.getState().layerScenes.map((item) => item.id)).toEqual(['C1']);
    expect(useAppStore.getState().error).toBeNull();
  });

  it('asks again after a failed request', async () => {
    useAppStore.setState({ layers: [restored('L4', ['D1'])] });
    fetcher.mockRejectedValueOnce(new TypeError('offline'));
    await useAppStore.getState().loadLayerScenes('L4');
    expect(useAppStore.getState().layerScenes).toEqual([]);
    await useAppStore.getState().loadLayerScenes('L4');
    expect(useAppStore.getState().layerScenes.map((item) => item.id)).toEqual(['D1']);
  });

  it('asks nothing for a dataset the catalog does not list, nor for a layer that is gone', async () => {
    useAppStore.setState({ layers: [{ ...restored('L5', ['E1']), restore: { ...restored('L5', ['E1']).restore, datasetId: 'retired' } }] });
    await useAppStore.getState().loadLayerScenes('L5');
    await useAppStore.getState().loadLayerScenes('nothing');
    expect(asked()).toEqual([]);
  });
});

// Finding 1 of Teil A: without accounts (`/account` 404) nothing of the account holds "Process" back, also for a restored layer.
describe('"Process" of a restored layer without accounts', () => {
  it.each(['off', 'unknown'] as const)('is free while the account is %s', async (state) => {
    const layer = restored('L6', ['F1']);
    useAppStore.setState({ layers: [layer] });
    expect(accountBlock(state, null, 'run')).toBeNull();
    expect(layerProcessBlock(layer, useAppStore.getState().datasets)).toBeNull();
    useAppStore.getState().selectLayer('L6');
    const s = useAppStore.getState();
    expect(processBlockReason(s.datasets.find((d) => d.id === s.datasetId), Object.keys(s.downloaded).length)).toBeNull();
  });
});

describe('sectionsForView with the scenes of layers', () => {
  const base = { sections: [], openSectionId: null, datasetId: null, items: [], groups: [] };

  it('puts a scene into the section of its dataset, in no group, once', () => {
    const found = sectionsForView({ ...base, sections: [{ datasetId: DATASET, items: [scene('G1')], groups: [] }], layerScenes: [scene('G1'), scene('G2'), scene('G2')] });
    expect(found).toHaveLength(1);
    expect(found[0].items.map((item) => item.id)).toEqual(['G1', 'G2']);
  });

  it('makes a section for a dataset no section stands for', () => {
    const found = sectionsForView({ ...base, layerScenes: [scene('H1')] });
    expect(found).toEqual([{ datasetId: DATASET, items: [scene('H1')], groups: [] }]);
  });

  it('changes nothing without them', () => {
    const sections = [{ datasetId: DATASET, items: [scene('I1')], groups: [] }];
    expect(sectionsForView({ ...base, sections })).toEqual(sections);
  });
});
