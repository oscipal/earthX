// The order of the pinned layers in the layer manager. The search results, the view and the live preview are not in it: they lie
// over every layer (UI-13 F7, Otto 09.12.2026; replaces the entry "Search results" of NM4-59).

import type { MapLayer } from './layers';

// A layer one step up or down: it changes places with the layer next to it. `null` at the end of the list or for a layer not in it.
export function moveLayerStep(layers: readonly MapLayer[], id: string, dir: 'up' | 'down'): MapLayer[] | null {
  const i = layers.findIndex((layer) => layer.id === id);
  const j = dir === 'up' ? i - 1 : i + 1;
  if (i < 0 || j < 0 || j >= layers.length) return null;
  const moved = [...layers];
  [moved[i], moved[j]] = [moved[j], moved[i]];
  return moved;
}

// A layer to a place of the list in one go, by the grip of its row (NM4-65 part 1). `null` where nothing changes: the place is
// its own, the place is no number, or the layer is not in the list.
export function moveLayerTo(layers: readonly MapLayer[], id: string, to: number): MapLayer[] | null {
  const from = layers.findIndex((layer) => layer.id === id);
  if (from < 0 || !Number.isFinite(to)) return null;
  const place = Math.max(0, Math.min(Math.trunc(to), layers.length - 1));
  if (place === from) return null;
  const moved = [...layers];
  const [layer] = moved.splice(from, 1);
  moved.splice(place, 0, layer);
  return moved;
}
