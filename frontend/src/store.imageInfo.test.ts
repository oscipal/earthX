// @vitest-environment jsdom
//
// A13b: a click on a WMS in the store: the question is asked after the gap, one at a time, the answer takes the settings bar, a click that hits nothing, a
// vector or a double click ends it, and a layer that goes ends its question and its attributes. Synthetic entries only.

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { inspectorKindOf } from './inspectorKind';
import { isMapLoading } from './layerLoading';
import { cancelInfoQuestion } from './mapImageAsk';
import { INFO_MIN_GAP_MS, type ClickTarget } from './mapImageInfo';
import { mapImageLayer } from './mapImage';
import { useAppStore } from './store';
import { listedMap } from './fixtures/mapImageCollections';

const state = () => useAppStore.getState();
const WMS = listedMap('rivers', { 'earthx:display': { kind: 'map_wms', tier: 'display', info: true, bounds: [10, 50, 11, 51], min_zoom: 0, max_zoom: 16 } });
const layer = mapImageLayer(WMS, 'L1')!;
const target = (place = { z: 9, x: 1, y: 2, i: 3, j: 4 }): ClickTarget => ({ kind: 'image', layer, entryId: 'rivers', place });
const rowsAnswer = { features: [{ layer: 'Rivers', rows: [{ name: 'name', value: 'Isar' }] }] };

let questions: { url: string; settle: (response: Response) => void }[];

beforeEach(() => {
  vi.useFakeTimers();
  questions = [];
  vi.stubGlobal(
    'fetch',
    vi.fn(
      (url: string) =>
        new Promise<Response>((resolve) => {
          questions.push({ url, settle: resolve });
        }),
    ),
  );
  useAppStore.setState({ layers: [layer], resultsAt: 1, featureHit: null, imageHit: null, imageAsk: null });
});

afterEach(() => {
  cancelInfoQuestion();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  useAppStore.setState({ layers: [], resultsAt: 0, featureHit: null, imageHit: null, imageAsk: null });
});

async function answered(response: Response) {
  await vi.advanceTimersByTimeAsync(INFO_MIN_GAP_MS);
  questions.at(-1)!.settle(response);
  await vi.advanceTimersByTimeAsync(0);
}
const json = (body: unknown, status = 200, headers: Record<string, string> = {}) => new Response(JSON.stringify(body), { status, headers });

describe('a click on a map image', () => {
  it('asks after the gap, says "Loading data" meanwhile, and keeps the answer for the bar', async () => {
    state().chooseClickTarget(target());
    expect(state().imageAsk).toMatchObject({ layerId: 'L1', name: 'Map rivers', entryId: 'rivers' });
    expect(isMapLoading(state())).toBe(true);
    expect(questions).toHaveLength(0);
    await answered(json(rowsAnswer));
    expect(questions[0].url).toBe('/listed/rivers/info/9/1/2/3/4');
    expect(state().imageAsk).toBeNull();
    expect(isMapLoading(state())).toBe(false);
    expect(state().imageHit).toMatchObject({ layerId: 'L1', answer: { kind: 'features' }, retryAt: null });
    expect(inspectorKindOf(state())).toBe('attributes');
  });

  it('leaves the bar that is open as it is until the answer comes, then takes its place', async () => {
    useAppStore.setState({ featureHit: { layerId: 'L1', rows: [{ name: 'a', value: 'b' }] } });
    state().chooseClickTarget(target());
    await vi.advanceTimersByTimeAsync(INFO_MIN_GAP_MS);
    expect(state().featureHit).not.toBeNull();
    questions[0].settle(json(rowsAnswer));
    await vi.advanceTimersByTimeAsync(0);
    expect(state().featureHit).toBeNull();
    expect(state().imageHit).not.toBeNull();
  });

  it('keeps the attributes that are open until the next answer', async () => {
    state().chooseClickTarget(target());
    await answered(json(rowsAnswer));
    const first = state().imageHit;
    state().chooseClickTarget(target({ z: 9, x: 5, y: 5, i: 5, j: 5 }));
    await vi.advanceTimersByTimeAsync(INFO_MIN_GAP_MS - 1);
    expect(state().imageHit).toBe(first);
    await vi.advanceTimersByTimeAsync(1);
    questions[1].settle(json({ features: [] }));
    await vi.advanceTimersByTimeAsync(0);
    expect(state().imageHit?.answer).toEqual({ kind: 'empty' });
  });

  it('asks one question for clicks within the gap, the last one', async () => {
    state().chooseClickTarget(target({ z: 9, x: 1, y: 1, i: 1, j: 1 }));
    await vi.advanceTimersByTimeAsync(200);
    state().chooseClickTarget(target({ z: 9, x: 2, y: 2, i: 2, j: 2 }));
    await answered(json(rowsAnswer));
    expect(questions.map((q) => q.url)).toEqual(['/listed/rivers/info/9/2/2/2/2']);
  });

  it('is an answer of each kind in its own state', async () => {
    const kinds = new Map<number, string>([[200, 'features'], [204, 'empty'], [404, 'gone'], [410, 'gone'], [429, 'busy'], [502, 'unavailable'], [503, 'unavailable'], [500, 'unavailable']]);
    for (const [status, kind] of kinds) {
      state().chooseClickTarget(target());
      await answered(status === 200 ? json(rowsAnswer) : new Response(null, { status, headers: status === 429 ? { 'Retry-After': '2' } : {} }));
      expect(state().imageHit?.answer.kind, String(status)).toBe(kind);
    }
  });

  it('is empty where the source found nothing, which is no failure', async () => {
    state().chooseClickTarget(target());
    await answered(json({ features: [] }));
    expect(state().imageHit?.answer).toEqual({ kind: 'empty' });
  });

  it('is not readable where the body is none of the route', async () => {
    state().chooseClickTarget(target());
    await answered(new Response('<html>', { status: 200 }));
    expect(state().imageHit?.answer).toEqual({ kind: 'unavailable' });
  });

  it('notes the time a busy source may be asked again, from `Retry-After`', async () => {
    vi.setSystemTime(new Date('2026-12-03T10:00:00Z'));
    state().chooseClickTarget(target());
    await answered(json({}, 429, { 'Retry-After': '3' }));
    expect(state().imageHit?.retryAt).toBe(new Date('2026-12-03T10:00:00Z').getTime() + INFO_MIN_GAP_MS + 3000);
  });

  it('asks the same place again with `retryImageInfo`, after the gap', async () => {
    state().chooseClickTarget(target());
    await answered(new Response(null, { status: 502 }));
    state().retryImageInfo();
    expect(state().imageAsk).not.toBeNull();
    await answered(json(rowsAnswer));
    expect(questions.map((q) => q.url)).toEqual(['/listed/rivers/info/9/1/2/3/4', '/listed/rivers/info/9/1/2/3/4']);
    expect(state().imageHit?.answer.kind).toBe('features');
  });

  it('asks nothing for "Retry" without attributes', async () => {
    state().retryImageInfo();
    await vi.advanceTimersByTimeAsync(2 * INFO_MIN_GAP_MS);
    expect(questions).toHaveLength(0);
    expect(state().imageAsk).toBeNull();
  });
});

describe('what ends the question and the attributes of a map image', () => {
  it('a click that hits nothing closes the attributes and drops the question', async () => {
    state().chooseClickTarget(target());
    await answered(json(rowsAnswer));
    state().chooseClickTarget(target());
    state().chooseClickTarget(null);
    await vi.advanceTimersByTimeAsync(3 * INFO_MIN_GAP_MS);
    expect(questions).toHaveLength(1);
    expect(state().imageAsk).toBeNull();
    expect(state().imageHit).toBeNull();
    expect(inspectorKindOf(state())).toBeNull();
  });

  it('a click on a feature of a vector takes the bar, drops the question and an answer that comes late', async () => {
    state().chooseClickTarget(target());
    await vi.advanceTimersByTimeAsync(INFO_MIN_GAP_MS);
    state().chooseClickTarget({ kind: 'vector', layerId: 'L1', properties: { art: 'Wald' } });
    questions[0].settle(json(rowsAnswer));
    await vi.advanceTimersByTimeAsync(0);
    expect(state().imageHit).toBeNull();
    expect(state().featureHit).toEqual({ layerId: 'L1', rows: [{ name: 'art', value: 'Wald' }] });
  });

  it('a double click drops the question, and the attributes that were open stay', async () => {
    state().chooseClickTarget(target());
    await answered(json(rowsAnswer));
    state().chooseClickTarget(target());
    state().chooseClickTarget(target());
    state().dropImageAsk();
    await vi.advanceTimersByTimeAsync(3 * INFO_MIN_GAP_MS);
    expect(questions).toHaveLength(1);
    expect(state().imageAsk).toBeNull();
    expect(state().imageHit).not.toBeNull();
  });

  it('the red x closes the attributes and drops the question', async () => {
    state().chooseClickTarget(target());
    await answered(json(rowsAnswer));
    state().closeImageHit();
    expect(state().imageHit).toBeNull();
  });

  it('hiding the layer closes its attributes, and so does removing it; a question for it is dropped', async () => {
    state().chooseClickTarget(target());
    await answered(json(rowsAnswer));
    state().toggleLayerVisible('L1');
    expect(state().imageHit).toBeNull();
    state().toggleLayerVisible('L1');
    state().chooseClickTarget(target());
    state().removeLayer('L1');
    await vi.advanceTimersByTimeAsync(3 * INFO_MIN_GAP_MS);
    expect(questions).toHaveLength(1);
    expect(state().imageAsk).toBeNull();
    expect(state().imageHit).toBeNull();
  });

  it('hiding another layer leaves them', async () => {
    useAppStore.setState({ layers: [layer, { ...layer, id: 'L2' }] });
    state().chooseClickTarget(target());
    await answered(json(rowsAnswer));
    state().toggleLayerVisible('L2');
    expect(state().imageHit).not.toBeNull();
  });

  it('attributes of a picture of the search stand while no layer holds the row, and go with it', async () => {
    const hit = { id: 'rivers', collection: WMS, tier: 'display', bounds: null, legend: false, source: null, title: 'Map rivers', publisher: '', period: '' };
    useAppStore.setState({
      layers: [],
      mapImages: { ...state().mapImages, hits: [hit], aoi: null },
      selectedMapImageIds: ['rivers'],
      imageHit: { layerId: 'view-map-image:rivers', name: 'Map rivers', entryId: 'rivers', place: { z: 9, x: 1, y: 2, i: 3, j: 4 }, answer: { kind: 'empty' }, retryAt: null },
    });
    expect(inspectorKindOf(state())).toBe('attributes');
    useAppStore.setState({ selectedMapImageIds: [] });
    expect(inspectorKindOf(state())).not.toBe('attributes');
  });
});
