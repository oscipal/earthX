// Where a layer is on the map and where it is not (UI-01a). A layer whose tiles start at a level above the map's zoom
// shows nothing there; the tooltip of its row in the layer manager says from which zoom it is drawn (Otto, 10.11.2026:
// nothing over the map says it any more), instead of the layer staying empty without a word.

import type { LayerOverlay } from './layers';
import { firstZoomOf as firstRasterZoomOf } from './tileSize';

const VECTOR_LEVEL_AHEAD = 0.5;

// MapLibre asks a tile source for level L from map zoom L - 1.5 (256-px tiles) or L - 0.5 (512-px ones, `tileSize.ts`);
// a layer's `maxzoom` is a map zoom. An image is drawn at every zoom.
export function isDrawnAt(overlay: LayerOverlay, zoom: number): boolean {
  if (overlay.kind === 'image') return true;
  return zoom >= firstZoomOf(overlay) && (overlay.kind === 'vector' || overlay.hideFrom === undefined || zoom < overlay.hideFrom);
}

// Vector tiles are 512 px (MapLibre's own size for them): level L is asked for from map zoom L - 0.5.
const firstZoomOf = (overlay: Exclude<LayerOverlay, { kind: 'image' }>): number =>
  overlay.kind === 'vector' ? overlay.minZoom - VECTOR_LEVEL_AHEAD : firstRasterZoomOf(overlay.minZoom, overlay.tileUrl);

// The map zoom from which these overlays are drawn, if they are not drawn at `zoom` and would be zoomed in; else `null`.
export function zoomInTo(overlays: readonly LayerOverlay[], zoom: number): number | null {
  if (overlays.length === 0 || overlays.some((ov) => isDrawnAt(ov, zoom))) return null;
  const starts = overlays.flatMap((ov) => (ov.kind !== 'image' && firstZoomOf(ov) > zoom ? [firstZoomOf(ov)] : []));
  return starts.length > 0 ? Math.ceil(Math.min(...starts)) : null;
}

// What the row of a layer says while the layer shows nothing at this zoom, or `null` while it shows something.
export function zoomReasonOf(overlays: readonly LayerOverlay[], zoom: number, subject = 'this layer'): string | null {
  const from = Number.isFinite(zoom) ? zoomInTo(overlays, zoom) : null;
  return from === null ? null : `Nothing shown at this zoom: ${subject} is drawn from zoom ${from}.`;
}
