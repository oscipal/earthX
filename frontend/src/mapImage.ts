// The map image of a listed entry (adr/0039 §4, A3): the picture the source paints, passed on unchanged through `api`. Its layer
// has nothing to set but its opacity: no look, no band, no processing, no download. Where the source answers `GetFeatureInfo`, a click on it shows the
// attributes at that place (adr/0039 §4.3, A13).

import { clipTileUrl } from './aoiClip';
import { BASE } from './api';
import { isListed, listedSourceOf } from './catalogue';
import type { MapLayer } from './layers';
import type { Bbox, Collection, EarthxDisplay } from './types';

export const MAP_IMAGE_MARK = 'Map image';
// The mark of a WMS (A12e, E2): its rows, its tiles and its layers. Another kind keeps "Map image" until its name is decided.
export const WMS_MARK = 'WMS';
export const WMS_KIND = 'map_wms';
// The mark beside "WMS" on a row whose block has no legend (A12e, E4).
export const NO_LEGEND_MARK = 'No legend';
// The tier of a map image that is shown as the source made it and so is never cut (K5, A12b F6).
export const UNMODIFIED_TIER = 'display_unmodified';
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
// The question of a click: the tile the source shows at the place and the pixel in it (`mapImageInfo.ts::infoPlace`).
export const mapImageInfoUrl = (entryId: string, place: { z: number; x: number; y: number; i: number; j: number }): string =>
  `${route(entryId)}/info/${place.z}/${place.x}/${place.y}/${place.i}/${place.j}`;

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

const isArea = (aoi: GeoJSON.Geometry | null): aoi is GeoJSON.Polygon | GeoJSON.MultiPolygon => aoi?.type === 'Polygon' || aoi?.type === 'MultiPolygon';

// How a map image is drawn for an AOI (A12b): cut to it in the browser (`aoiClip.ts`), except where the tier says the image stays as the source made
// it (K5): then it is whole, with the outline of the AOI over it. A point has no area to cut to or to outline: the image is whole.
export function cropOf(display: EarthxDisplay, aoi: GeoJSON.Geometry | null): { cut: boolean; outline: GeoJSON.Polygon | GeoJSON.MultiPolygon | null } {
  if (!isArea(aoi)) return { cut: false, outline: null };
  return display.tier === UNMODIFIED_TIER ? { cut: false, outline: aoi } : { cut: true, outline: null };
}

// The mark of a map image's layer by the kind of its block.
export const layerMarkOf = (layer: MapLayer): string => (layer.mapImage?.kind === WMS_KIND ? WMS_MARK : MAP_IMAGE_MARK);

// Whether a layer is this entry's map image made for this AOI (`null` for none, as the Data catalogue makes it).
export const holdsMapImage = (layer: MapLayer, entryId: string, aoi: GeoJSON.Geometry | null): boolean =>
  layer.mapImage?.entryId === entryId && JSON.stringify(layer.restore.aoi) === JSON.stringify(aoi);

// The layer of a listed entry's map image, or `null` where the entry has none to show. With an AOI (from the search) the layer remembers it, and
// is cut to it or outlined with it (`cropOf`); "Show on map" in the Data catalogue has none.
export function mapImageLayer(collection: Collection, id: string, aoi: GeoJSON.Geometry | null = null): MapLayer | null {
  const display = mapImageOf(collection);
  if (!display) return null;
  const minZoom = zoomOf(display.min_zoom, 0);
  const attribution = mapImageAttribution(collection, display);
  const { cut, outline } = cropOf(display, aoi);
  return {
    id,
    name: collection.title?.trim() || collection.id,
    visible: true,
    opacity: 1,
    derived: 'map_image',
    mapImage: {
      entryId: collection.id,
      legendUrl: display.legend ? mapImageLegendUrl(collection.id) : null,
      kind: display.kind ?? undefined,
      source: listedSourceOf(collection),
      // Only a WMS is asked, and never one whose tier is shown as the source made it (K5, A13 F1): the block says `info` for neither.
      ...(display.kind === WMS_KIND && display.info === true && display.tier !== UNMODIFIED_TIER ? { info: true } : {}),
    },
    overlays: [
      {
        kind: 'raster',
        tileUrl: cut ? clipTileUrl(mapImageTileUrl(collection.id), aoi) : mapImageTileUrl(collection.id),
        bounds: boundsOf(display),
        minZoom,
        maxZoom: Math.max(minZoom, zoomOf(display.max_zoom, 22)),
        ...(attribution ? { attribution } : {}),
        ...(outline ? { outline } : {}),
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
      aoi,
      cropToAoi: cut,
      datasetId: null,
    },
  };
}
