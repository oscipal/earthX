// UI-02a: a change of the basemap is a style diff, and MapLibre fires `style.load` after it as well. `MapView` lays the
// app's layers on the first load only; this is how it tells the two apart.

import { describe, expect, it } from 'vitest';

import { AOI_CORE, AOI_CORE_PAINT, AOI_EDGE, AOI_EDGE_PAINT } from './aoiLine';
import { ensureBaseLayers, hasOwnLayers } from './mapLayers';
import { liveMap } from './fixtures/liveMap';

describe('hasOwnLayers', () => {
  it('is false on a map that has none of the app\'s layers yet (the first style load)', () => {
    const { map } = liveMap([]);
    expect(hasOwnLayers(map as never)).toBe(false);
  });

  it('is true once the base layers are laid, and stays true for every later style load', () => {
    const { map, log } = liveMap([]);
    ensureBaseLayers(map as never);
    expect(hasOwnLayers(map as never)).toBe(true);
    const added = log.sourcesAdded.length;
    ensureBaseLayers(map as never);
    expect(hasOwnLayers(map as never)).toBe(true);
    // Laid again: nothing is added a second time.
    expect(log.sourcesAdded).toHaveLength(added);
  });

  it('is not fooled by a basemap\'s sources', () => {
    const { map } = liveMap([]);
    map.addSource('bm-satellite', { type: 'raster' });
    expect(hasOwnLayers(map as never)).toBe(false);
  });
});

// UI-13 point 10, F11 = 1: the line of the AOI is a dark edge under a cyan core, both solid.
describe('the line of the AOI', () => {
  it('is an edge right under the core, over the fill and under the point', () => {
    const { map, stack, layers } = liveMap([]);
    ensureBaseLayers(map as never);
    const at = (id: string) => stack.indexOf(id);
    expect(at('aoi-fill')).toBeLessThan(at('aoi-edge'));
    expect(at('aoi-edge') + 1).toBe(at('aoi-line'));
    expect(at('aoi-line')).toBeLessThan(at('aoi-point'));
    expect(layers.get('aoi-edge')!.paint).toEqual(AOI_EDGE_PAINT);
    expect(layers.get('aoi-line')!.paint).toEqual(AOI_CORE_PAINT);
    for (const id of ['aoi-edge', 'aoi-line']) {
      expect(layers.get(id)!.paint).not.toHaveProperty('line-dasharray');
      expect(layers.get(id)!.layout).toMatchObject({ 'line-join': 'round' });
    }
  });

  it('gives the point the core in the middle and the edge round it', () => {
    const { map, layers } = liveMap([]);
    ensureBaseLayers(map as never);
    expect(layers.get('aoi-point')!.paint).toMatchObject({ 'circle-color': AOI_CORE, 'circle-stroke-color': AOI_EDGE, 'circle-stroke-width': 2 });
    expect(layers.get('aoi-fill')!.paint).toMatchObject({ 'fill-color': AOI_CORE, 'fill-opacity': 0.06 });
  });
});
