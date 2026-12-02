// The view of the chosen rows of "Map images" (A12b): their pictures on the map at once, cut to the AOI of the search, until a layer holds them.
// The view is no layer of the list: it is drawn above the layers (`MapView`), and "Add to layers" makes a layer of each row.

import type { MapLayer } from './layers';
import { holdsMapImage, mapImageLayer } from './mapImage';
import type { MapImageHit, MapImagesState } from './mapImageHits';

interface ViewSlice {
  mapImages: Pick<MapImagesState, 'hits' | 'aoi'>;
  selectedMapImageIds: readonly string[];
  layers: readonly MapLayer[];
}

export const VIEW_LAYER_PREFIX = 'view-map-image:';

// The chosen rows that are in the list, in the order they were chosen.
export function chosenHits(s: Pick<ViewSlice, 'mapImages' | 'selectedMapImageIds'>): MapImageHit[] {
  const byId = new Map(s.mapImages.hits.map((hit) => [hit.id, hit]));
  return s.selectedMapImageIds.flatMap((id) => byId.get(id) ?? []);
}

// The chosen rows no layer holds yet: the picture of the view is theirs.
export function temporaryHits(s: ViewSlice): MapImageHit[] {
  return chosenHits(s).filter((hit) => !s.layers.some((layer) => holdsMapImage(layer, hit.id, s.mapImages.aoi)));
}

// The pictures the view draws, topmost first like the list of layers: the row chosen last lies on top. A row a layer holds is that layer's picture.
export function viewLayersOf(s: ViewSlice): MapLayer[] {
  return temporaryHits(s)
    .flatMap((hit) => mapImageLayer(hit.collection, `${VIEW_LAYER_PREFIX}${hit.id}`, s.mapImages.aoi) ?? [])
    .reverse();
}

// The layers "Add to layers" makes: one for each chosen row no layer holds, the row chosen last on top; `nextId` gives each its id.
export function layersToAdd(s: ViewSlice, nextId: (index: number) => string): MapLayer[] {
  return temporaryHits(s)
    .flatMap((hit, index) => mapImageLayer(hit.collection, nextId(index), s.mapImages.aoi) ?? [])
    .reverse();
}
