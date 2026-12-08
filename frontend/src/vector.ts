// The vector layer of a listed entry (adr/0039 A4): the tiles and the style `api` serves for an entry whose block says `kind: vector`.
// Its layer, like the map image's (`mapImage.ts`), has nothing to set but its opacity; a click on a feature shows its attributes
// (`featureAttributes.ts`).

import { BASE } from './api';
import { isListed, listedSourceOf } from './catalogue';
import type { MapLayer } from './layers';
import { mapImageAttribution } from './mapImage';
import type { Bbox, Collection, EarthxDisplay } from './types';
import { parseVectorStyle, type VectorStyle } from './vectorStyle';

export const VECTOR_MARK = 'Vector';

const WORLD: Bbox = [-180, -85.051129, 180, 85.051129];

// The block of a listed entry that may be shown as a vector layer; `null` for every other entry.
export function vectorOf(collection: Collection): EarthxDisplay | null {
  const display = collection['earthx:display'];
  return isListed(collection) && display && display.kind === 'vector' ? display : null;
}

const route = (entryId: string) => `${BASE}/listed/${encodeURIComponent(entryId)}`;
export const vectorTileUrl = (entryId: string): string => `${route(entryId)}/vector/{z}/{x}/{y}.mvt`;
export const vectorStyleUrl = (entryId: string): string => `${route(entryId)}/style`;

function boundsOf(display: EarthxDisplay): Bbox {
  const b = display.bounds;
  if (!Array.isArray(b) || b.length !== 4 || !b.every((v) => typeof v === 'number' && Number.isFinite(v))) return WORLD;
  // An extent across the antimeridian (west > east) is drawn over the whole width.
  return b[0] > b[2] ? [-180, b[1], 180, b[3]] : [b[0], b[1], b[2], b[3]];
}

const zoomOf = (value: number | null | undefined, fallback: number) =>
  typeof value === 'number' && Number.isInteger(value) && value >= 0 && value <= 24 ? value : fallback;

// The layer of a listed entry's vector tiles, or `null` where the entry has none to show. The style comes after (`withVectorStyle`): the map draws
// nothing before it, as the source layer is named there.
export function vectorLayer(collection: Collection, id: string): MapLayer | null {
  const display = vectorOf(collection);
  if (!display) return null;
  const minZoom = zoomOf(display.min_zoom, 0);
  const attribution = mapImageAttribution(collection, display);
  return {
    id,
    name: collection.title?.trim() || collection.id,
    visible: true,
    opacity: 1,
    derived: 'vector',
    vector: { entryId: collection.id, legend: display.legend === true, source: listedSourceOf(collection) },
    overlays: [
      {
        kind: 'vector',
        tileUrl: vectorTileUrl(collection.id),
        bounds: boundsOf(display),
        minZoom,
        maxZoom: Math.max(minZoom, zoomOf(display.max_zoom, 14)),
        ...(attribution ? { attribution } : {}),
        style: null,
      },
    ],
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
  };
}

// The layer with its style; the overlay is made new, so that the map lays the layers of the style.
export function withVectorStyle(layer: MapLayer, style: VectorStyle): MapLayer {
  return { ...layer, overlays: layer.overlays.map((overlay) => (overlay.kind === 'vector' ? { ...overlay, style } : overlay)) };
}

// The style of a layer, where it has been read.
export function styleOfLayer(layer: MapLayer): VectorStyle | null {
  const overlay = layer.overlays.find((o) => o.kind === 'vector');
  return overlay && overlay.kind === 'vector' ? overlay.style : null;
}

// Reads the style of an entry once: the document from `api`, or `null` where it is not there or not a style.
export async function fetchVectorStyle(entryId: string, fetcher: typeof fetch = fetch): Promise<VectorStyle | null> {
  try {
    const res = await fetcher(vectorStyleUrl(entryId));
    if (!res.ok) return null;
    return parseVectorStyle(await res.json());
  } catch {
    return null;
  }
}
