// The map image of a listed entry (adr/0039 §4, A3): the picture the source paints, passed on unchanged through `api`. Its layer
// has nothing to set but its opacity: no look, no band, no processing, no download, and a click shows no values (adr/0039 §4.3).

import { BASE } from './api';
import { isListed } from './catalogue';
import type { MapLayer } from './layers';
import type { Bbox, Collection, EarthxDisplay } from './types';

export const MAP_IMAGE_MARK = 'Map image';
export const SHOW_ON_MAP = 'Show on map';

const MAP_KINDS = new Set(['map_wms', 'map_wmts', 'map_ogcapi']);
const WORLD: Bbox = [-180, -85.051129, 180, 85.051129];

// The block of a listed entry that may be shown as a map image; `null` for every other entry.
export function mapImageOf(collection: Collection): EarthxDisplay | null {
  const display = collection['earthx:display'];
  return isListed(collection) && display && typeof display.kind === 'string' && MAP_KINDS.has(display.kind) ? display : null;
}

const route = (entryId: string) => `${BASE}/listed/${encodeURIComponent(entryId)}`;
export const mapImageTileUrl = (entryId: string): string => `${route(entryId)}/map/{z}/{x}/{y}`;
export const mapImageLegendUrl = (entryId: string): string => `${route(entryId)}/legend`;

function boundsOf(display: EarthxDisplay): Bbox {
  const b = display.bounds;
  if (!Array.isArray(b) || b.length !== 4 || !b.every((v) => typeof v === 'number' && Number.isFinite(v))) return WORLD;
  // An extent across the antimeridian (west > east) is drawn over the whole width.
  return b[0] > b[2] ? [-180, b[1], 180, b[3]] : [b[0], b[1], b[2], b[3]];
}

const zoomOf = (value: number | null | undefined, fallback: number) =>
  typeof value === 'number' && Number.isInteger(value) && value >= 0 && value <= 24 ? value : fallback;

// The source's own attribution; else the statement of the licence with its publisher, as the catalogue shows it.
export function mapImageAttribution(collection: Collection, display: EarthxDisplay, year = new Date().getUTCFullYear()): string | undefined {
  const own = display.attribution?.trim();
  if (own) return own;
  const statement = collection['earthx:license_flags']?.attribution_unmodified?.trim();
  if (statement) return statement.replaceAll('{year}', String(year));
  const publisher = collection['earthx:listing']?.publisher?.trim();
  return publisher || undefined;
}

// The layer of a listed entry's map image, or `null` where the entry has none to show.
export function mapImageLayer(collection: Collection, id: string): MapLayer | null {
  const display = mapImageOf(collection);
  if (!display) return null;
  const minZoom = zoomOf(display.min_zoom, 0);
  const attribution = mapImageAttribution(collection, display);
  return {
    id,
    name: collection.title?.trim() || collection.id,
    visible: true,
    opacity: 1,
    derived: 'map_image',
    mapImage: { entryId: collection.id, legendUrl: display.legend ? mapImageLegendUrl(collection.id) : null },
    overlays: [
      {
        kind: 'raster',
        tileUrl: mapImageTileUrl(collection.id),
        bounds: boundsOf(display),
        minZoom,
        maxZoom: Math.max(minZoom, zoomOf(display.max_zoom, 22)),
        ...(attribution ? { attribution } : {}),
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
