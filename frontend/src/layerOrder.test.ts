// The order of the pinned layers (UI-13 F7, Otto 09.12.2026): the search results are not in it, so a layer only changes places
// with the layers. Synthetic layers only.

import { describe, expect, it } from 'vitest';

import type { MapLayer } from './layers';
import { moveLayerStep, moveLayerTo } from './layerOrder';

const layer = (id: string) => ({ id, name: id, visible: true, opacity: 1, overlays: [], restore: { datasetId: null } }) as unknown as MapLayer;
const ids = (layers: MapLayer[] | null) => layers?.map((l) => l.id).join('') ?? null;
const ABC = ['A', 'B', 'C'].map(layer);

describe('moveLayerStep', () => {
  it('changes places with the layer next to it', () => {
    expect(ids(moveLayerStep(ABC, 'B', 'up'))).toBe('BAC');
    expect(ids(moveLayerStep(ABC, 'B', 'down'))).toBe('ACB');
  });

  it('does nothing at the ends, or for a layer not in the list', () => {
    expect(moveLayerStep(ABC, 'A', 'up')).toBeNull();
    expect(moveLayerStep(ABC, 'C', 'down')).toBeNull();
    expect(moveLayerStep(ABC, 'X', 'up')).toBeNull();
    expect(moveLayerStep([], 'A', 'down')).toBeNull();
  });

  it('leaves the list it is given as it is', () => {
    moveLayerStep(ABC, 'B', 'up');
    expect(ids(ABC)).toBe('ABC');
  });
});

describe('moveLayerTo', () => {
  it('puts the layer at the place, up or down', () => {
    expect(ids(moveLayerTo(ABC, 'A', 2))).toBe('BCA');
    expect(ids(moveLayerTo(ABC, 'C', 0))).toBe('CAB');
  });

  it('keeps a place outside the list inside it, and cuts a fraction', () => {
    expect(ids(moveLayerTo(ABC, 'A', 9))).toBe('BCA');
    expect(ids(moveLayerTo(ABC, 'C', -4))).toBe('CAB');
    expect(ids(moveLayerTo(ABC, 'A', 1.7))).toBe('BAC');
  });

  it('does nothing at its own place, for a place that is no number, or for a layer not in the list', () => {
    expect(moveLayerTo(ABC, 'B', 1)).toBeNull();
    expect(moveLayerTo(ABC, 'B', Number.NaN)).toBeNull();
    expect(moveLayerTo(ABC, 'B', Number.POSITIVE_INFINITY)).toBeNull();
    expect(moveLayerTo(ABC, 'X', 0)).toBeNull();
  });
});
