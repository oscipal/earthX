// What the settings bar shows (UI-03a): the attributes of a feature a click hit (A4, F5) or the ones the source gave for a map image (A13), a view (`focusMode`, also a pinned one), the settings of a
// result layer, or nothing. The attributes take the bar while they are chosen and give it back when the click hits nothing.

import { chosenHits, temporaryHits, VIEW_LAYER_PREFIX } from './mapImageView';
import type { AppState } from './store';

// A12b: the rows of "WMS" that are chosen have a view of their own, which goes before the view of scenes and the settings of a result: the
// last thing the user chose is what the bar is about.
export function inspectorKindOf(
  s: Pick<AppState, 'focusMode' | 'resultViewLayerId' | 'layers' | 'featureHit' | 'imageHit' | 'mapImages' | 'selectedMapImageIds'>,
): 'attributes' | 'mapImages' | 'view' | 'result' | null {
  const hit = s.featureHit;
  if (hit && s.layers.some((l) => l.id === hit.layerId && l.visible)) return 'attributes';
  // The attributes a click on a map image found (A13): of a layer that is shown, or of a picture of the search that no layer holds yet.
  const image = s.imageHit?.layerId;
  if (image && (s.layers.some((l) => l.id === image && l.visible) || temporaryHits(s).some((row) => `${VIEW_LAYER_PREFIX}${row.id}` === image))) return 'attributes';
  if (chosenHits(s).length > 0) return 'mapImages';
  if (s.focusMode) return 'view';
  return s.layers.some((l) => l.id === s.resultViewLayerId && l.derived === 'result') ? 'result' : null;
}
