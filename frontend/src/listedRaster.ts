// The raster layer of a listed entry (A14b, plan `a14-raster-dateien.md` §7.3): the tiles the tiler draws of an entry whose block says
// `kind: raster`, in the standard look of its file (colour table, colour picture, classes or grey). Like a vector layer it has nothing to set
// but its opacity; its legend comes from the TileJSON of the route, its download is the page at the provider.

import { BASE } from './api';
import type { BandClass } from './bandClasses';
import { isListed, listedSourceOf } from './catalogue';
import type { MapLayer } from './layers';
import { mapImageAttribution } from './mapImage';
import type { Bbox, Collection, EarthxDisplay } from './types';

const WORLD: Bbox = [-180, -85.051129, 180, 85.051129];

// The mark of the format of a raster file (F9 of A14), as the badge of its row and of its layer names it.
const FORMAT_MARKS: Record<string, string> = {
  cog: 'GeoTIFF',
  geotiff: 'GeoTIFF',
  tiff: 'GeoTIFF',
  jp2: 'JPEG2000',
  jpeg2000: 'JPEG2000',
  aaigrid: 'ASCII Grid',
  ascii_grid: 'ASCII Grid',
  hfa: 'ERDAS IMG',
  erdas_img: 'ERDAS IMG',
  netcdf: 'NetCDF',
  hdf5: 'HDF5',
};
export const RASTER_MARK = 'Raster';

// The block of a listed entry that may be shown as a raster layer; `null` for every other entry.
export function listedRasterOf(collection: Collection): EarthxDisplay | null {
  const display = collection['earthx:display'];
  return isListed(collection) && display && display.kind === 'raster' ? display : null;
}

// The mark of an entry's raster file: its format where it is one we name, else "Raster".
export function rasterMarkOf(display: EarthxDisplay | null | undefined): string {
  const format = typeof display?.format === 'string' ? display.format.toLowerCase() : '';
  return FORMAT_MARKS[format] ?? RASTER_MARK;
}

const route = (entryId: string) => `${BASE}/rasters/${encodeURIComponent(entryId)}`;
export const rasterTileUrl = (entryId: string): string => `${route(entryId)}/{z}/{x}/{y}.png`;
export const rasterTileJsonUrl = (entryId: string): string => `${route(entryId)}/tilejson.json`;

function boundsOf(display: EarthxDisplay): Bbox {
  const b = display.bounds;
  if (!Array.isArray(b) || b.length !== 4 || !b.every((v) => typeof v === 'number' && Number.isFinite(v))) return WORLD;
  // An extent across the antimeridian (west > east) is drawn over the whole width.
  return b[0] > b[2] ? [-180, b[1], 180, b[3]] : [b[0], b[1], b[2], b[3]];
}

const zoomOf = (value: number | null | undefined, fallback: number) =>
  typeof value === 'number' && Number.isInteger(value) && value >= 0 && value <= 24 ? value : fallback;

// The legend of a raster layer, as the TileJSON names it: classes with their colour, or the stretch of a grey picture; `null` for a colour
// picture, which has none, and before the TileJSON came.
export type RasterLegend = { kind: 'classes'; classes: BandClass[] } | { kind: 'bar'; min: number; max: number; unit: string | null };

// The layer of a listed entry's raster file, or `null` where the entry has none to show. The map draws the last level of the file larger beyond
// it (A14a F6: the levels end at the pixel size of the file).
export function listedRasterLayer(collection: Collection, id: string): MapLayer | null {
  const display = listedRasterOf(collection);
  if (!display) return null;
  const minZoom = zoomOf(display.min_zoom, 0);
  const attribution = mapImageAttribution(collection, display);
  return {
    id,
    name: collection.title?.trim() || collection.id,
    visible: true,
    opacity: 1,
    derived: 'listed_raster',
    listedRaster: { entryId: collection.id, source: listedSourceOf(collection), mark: rasterMarkOf(display), legend: null },
    overlays: [
      {
        kind: 'raster',
        tileUrl: rasterTileUrl(collection.id),
        bounds: boundsOf(display),
        minZoom,
        maxZoom: Math.max(minZoom, zoomOf(display.max_zoom, 14)),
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

const HEX = /^#[0-9a-f]{6}$/;

// The legend in a TileJSON of the route (`earthx:legend`), each part read on its own; `null` where nothing reads. The file names no class,
// so a class row shows its value alone.
export function parseRasterLegend(document: unknown): RasterLegend | null {
  if (!document || typeof document !== 'object') return null;
  const legend = (document as Record<string, unknown>)['earthx:legend'];
  if (!legend || typeof legend !== 'object') return null;
  const { classes, rescale, unit } = legend as Record<string, unknown>;
  if (Array.isArray(classes)) {
    const rows: BandClass[] = [];
    for (const row of classes) {
      if (!row || typeof row !== 'object') continue;
      const { value, colour } = row as Record<string, unknown>;
      if (typeof value === 'number' && Number.isInteger(value) && typeof colour === 'string' && HEX.test(colour)) {
        rows.push({ value, name: '', colour });
      }
    }
    return rows.length > 0 ? { kind: 'classes', classes: rows } : null;
  }
  if (Array.isArray(rescale) && rescale.length === 2 && rescale.every((v) => typeof v === 'number' && Number.isFinite(v)) && rescale[0] < rescale[1]) {
    return { kind: 'bar', min: rescale[0], max: rescale[1], unit: typeof unit === 'string' && unit.trim() ? unit.trim() : null };
  }
  return null;
}

// Reads the legend of an entry's raster file once; `null` where the TileJSON does not come or names none.
export async function fetchRasterLegend(entryId: string, fetcher: typeof fetch = fetch): Promise<RasterLegend | null> {
  try {
    const res = await fetcher(rasterTileJsonUrl(entryId));
    if (!res.ok) return null;
    return parseRasterLegend(await res.json());
  } catch {
    return null;
  }
}
