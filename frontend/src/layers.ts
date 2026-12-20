// The layer-manager model. A layer is a pinned snapshot of whatever was on
// screen (a quicklook, a full-res crop, a stitch, a decomposition …) plus the
// state needed to re-select it and keep working.

import type { BandClass } from './bandClasses';
import type { DisplayLook } from './displayLook';
import type { RasterLegend } from './listedRaster';
import type { Coords4 } from './geoUtils';
import type { RGB } from './processingBands';
import type { Percent } from './percentRange';
import type { PreviewRange } from './processingPreview';
import type { ResultStats } from './render';
import type { ResultBand } from './resultLayer';
import type { AppliedRender, Bbox, DownloadedInfo } from './types';
import type { VectorStyle } from './vectorStyle';

export type LayerOverlay =
  // A (transparent-nodata) quicklook. `nodataMax` is the registry's
  // freistellung threshold at the time this was pinned (M3-12) — captured
  // here for the same reason `minZoom`/`maxZoom` are captured on the raster
  // variant below: the live dataset selection can move on while the layer
  // stays pinned.
  | {
      kind: 'image';
      url: string;
      coords: Coords4;
      nodataMax: number | null;
      // The AOI the image is cut to, in its own pixels (`geoUtils.ts::quicklookAoiPixelRings`).
      clipRings?: [number, number][][];
    }
  // Tiles: full resolution, a stitch, a decomposition — or the browse preview of a
  // source that publishes no quicklook, which is the same thing pinned to a single
  // level (M2-10). The range travels with the overlay so a pinned layer still knows
  // it after `setStyle()` wipes every source.
  // `preview` marks a tile preview of an operator (M4-13c-2): always coarser than
  // the data, and the map says "Preview" while one is switched on.
  | {
      kind: 'raster';
      tileUrl: string;
      bounds: Bbox;
      minZoom: number;
      maxZoom: number;
      // From this zoom up the layer is not drawn (MapLibre's layer `maxzoom`): a scene stacked
      // below the first level of a mosaic (`mosaic.ts`) steps aside for it.
      hideFrom?: number;
      // The text the map's attribution line carries while this raster is drawn (`mosaic.ts::PlannedRaster`).
      attribution?: string;
      preview?: true;
      // The outline of an area drawn over the raster, in the line of the AOI on the map, for a picture that is not cut to it (a map image
      // of tier `display_unmodified`, A12b, F6): it goes with the raster's eye and takes no part of its opacity.
      outline?: GeoJSON.Geometry;
    }
  // The vector tiles of a listed entry (adr/0039 A4): drawn from the style, which names the source layer and the colours; `null` until `api`
  // has answered, and the map draws nothing before.
  | {
      kind: 'vector';
      tileUrl: string;
      bounds: Bbox;
      minZoom: number;
      maxZoom: number;
      attribution?: string;
      style: VectorStyle | null;
    };

// Enough of the working state to bring a layer back into the active view.
export interface LayerRestore {
  focusMode: boolean;
  downloaded: Record<string, DownloadedInfo>;
  appliedRender: AppliedRender;
  activeGroupIndex: number;
  selectedIds: string[];
  // The scenes this layer represents, captured when it was pinned (V-6) —
  // independent of `store.items`/`groups`, which may have moved on to a
  // different search by the time the layer is downloaded. For a
  // full-resolution layer this is `Object.keys(downloaded)`; for a
  // quicklook-only one, the pinned scenes themselves (`addCurrentToLayers`
  // may have skipped a few of those as map overlays for missing geometry,
  // but a crop only needs the item id, the dataset and the AOI).
  itemIds: string[];
  // `itemIds`, split back into the groups the results list drew them from
  // (M3-17, `grouping.ts::groupItemIdsFor`) — one merged file per group on
  // download (P19), reusing PR #84's own per-overpass grouping rather than a
  // second, download-specific one. Empty for a layer pinned before M3-17;
  // `download.ts::downloadRequestFor` then falls back to one group of
  // everything, the flat shape every download had before.
  groupItemIds: string[][];
  aoi: GeoJSON.Geometry | null;
  // Whether the full-resolution view this layer was pinned from was cropped
  // to `aoi` ("Crop to AOI") or showed the whole selection uncropped ("View
  // full selection", M3-09) — meaningless while `focusMode` is false, where a
  // quicklook-only layer's download always needs `aoi` regardless of it.
  // Drives both the map (was the pinned overlay's tile URL clipped) and the
  // download (`download.ts::downloadRequestFor`: what "download follows the
  // view" means for this layer, P19).
  cropToAoi: boolean;
  // The dataset the layer was pinned from (M2-07d): the current selection
  // (`store.datasetId`) can move on to a different dataset while the layer
  // stays pinned, and a download has to name the dataset the pinned items
  // actually belong to, not whatever is picked in the panel right now.
  datasetId: string | null;
  // Pinned with an index of "Quick processing" (UI-03d, Otto, 2.11.2026): the layer is that index and nothing else, no band and no
  // other index to choose, and its download is the index as a job computes it (NM4-14b).
  indexOnly?: true;
  // The bands a quicklook-only layer of a `first_present` dataset was pinned with (DS-04c): a crop without a table of
  // bands reads those, not the first of the list. Absent elsewhere and on a layer pinned before.
  assets?: string[];
}

export interface MapLayer {
  id: string;
  name: string;
  visible: boolean;
  opacity: number;
  overlays: LayerOverlay[];
  restore: LayerRestore;
  // Set for a layer that shows a derived picture, not scenes of a dataset: a
  // preview of the processing panel, or the result of a job. It cannot be
  // processed or downloaded as scenes (the buttons of the layer manager skip it).
  derived?: 'preview' | 'result' | 'map_image' | 'vector' | 'listed_raster';
  // The acquisition day of the scenes the layer shows (UTC, YYYY-MM-DD), or the span "first – last" of several; absent for
  // data without a time axis such as the elevation model (NM4-65 part 3). Set where the layer is made: it does not follow
  // the search, which moves on.
  date?: string;
  // What the layer was saved with while its settings are open and something else is applied or its opacity is changed (NM4-54, Otto,
  // 1.11.2026): "Save" makes the layer as it is drawn its own, closing the settings without it puts this back. Only the parts that changed
  // are here.
  saved?: { opacity: number; overlays?: LayerOverlay[]; downloaded?: LayerRestore['downloaded']; appliedRender?: LayerRestore['appliedRender'] };
  // A hint for the tooltip of the layer's name, never a line of text in its row: a preview drawn scene by scene where
  // the job is a mosaic says it may differ from the job (`processingPreview.ts::SCENE_PREVIEW_HINT`).
  note?: string;
  // Of a `result` layer (M4-13c-5).
  result?: ResultLayerInfo;
  // Of a `map_image` layer (A3): the listed entry it shows, and the address of the source's legend on our route. `info`: a click on the picture asks
  // the source for the attributes there (A13; `earthx:display.info`, never set for a block of the tier `display_unmodified`).
  mapImage?: { entryId: string; legendUrl: string | null; kind?: string; info?: boolean; source?: string | null };
  // Of a `vector` layer (A4): the listed entry it shows, and whether its block asks for a legend from the style.
  vector?: { entryId: string; legend: boolean; source?: string | null };
  // Of a `listed_raster` layer (A14b): the listed entry it shows, the mark of its format, and its legend once the TileJSON came.
  listedRaster?: { entryId: string; source?: string | null; mark: string; legend: RasterLegend | null };
}

// What a layer made of a job's result knows about it. Not the tile URL (that is
// the overlay's) and not the order: the AOI never goes into a layer's text.
export interface ResultLayerInfo {
  jobID: string;
  // When the job's results are dropped; the layer is "Expired" from a minute before.
  expires: string;
  // Metres per pixel of the result, for "Overview"; `null` if it is not known.
  gsd: number | null;
  // `earthx:resampled` (Prinzip 2.9); `null` if the results said nothing.
  resampled: boolean | null;
  // Set when `expires` has passed: the map loads no more tiles of it.
  expired: boolean;
  // Set while the job is deleted and can still be restored (NM4-27): the server answers `404` for it, so the layer
  // stays in the list, locked, and the map asks for no tiles. It goes from the list when the day is over.
  deleted?: boolean;
  // The tile URL the layer is saved with while "Apply" draws another one that is not saved yet (NM4-50): the unsaved
  // look goes when the settings are closed (`revertResultLayer`), "Save" makes it the layer's own.
  savedTileUrl?: string;
  // What the tiler named for the result (`float32`, `uint16` …); `null` if it did not say, and then it is drawn as it is.
  dataType: string | null;
  // Set where the band the layer draws is a band of classes (`resultLayer.ts::isClassBand`): it is drawn as it is, with no
  // range or colormap to set. Every other result, of whole numbers too, has them. Left out in a layer made before this was written.
  classes?: true;
  // The classes the result names for the band the layer draws (M5-62, F9): the legend "Classes". Left out where it names none.
  legend?: readonly BandClass[];
  // The unit of the band the layer draws, as the result names it: the legend's bar (M5-62). Left out where it names none.
  unit?: string;
  // The statistics of the AOI the default range comes from (M4-32); `null` for a result without them. Of a result of
  // several bands: those of the band the layer draws.
  stats: ResultStats | null;
  // The range and colormap of the index preset the band the layer draws is (its expression is the preset's, NM4-14);
  // `null` for any other band. Left out in a layer made before this was written.
  preset?: PreviewRange | null;
  // How the registry of the operator says the band the layer draws is drawn, where a step with a look made it (a terrain product, M5-10):
  // what "Auto-scale" in percentiles takes. `null` for any other band.
  look?: DisplayLook | null;
  // The bands of a result of more than one, in the order of the file, and the place of the one the layer draws
  // (`bidx` is the place + 1); left out for a result of one band (NM4-43e PR 2).
  bands?: ResultBand[];
  // The place of the band the layer draws, or `RGB` for the colour picture of the three bands in `colour` (NM4-64).
  band?: number | typeof RGB;
  // The places in the file of red, green and blue where the result has all three and the dataset a colour picture:
  // then "RGB" is one of the choices of the layer.
  colour?: [number, number, number];
  // Set on a layer made from one band of another ("Add band as layer", NM4-65 part 2): it draws that band and no other, is
  // named after it, and its look is its own — "Save" keeps it for this layer and leaves the layer it came from and the job alone.
  own?: true;
  // What the range the layer draws was typed as, where it was typed in percentiles (NM4-65 part 4); the tile URL holds the
  // values they gave. While a look is applied and not saved, `savedPercent` is what the saved look was typed as.
  percent?: Percent;
  savedPercent?: Percent | null;
  // The same for a colour picture whose channels are each typed in their own unit (UI-04 part 5): a pair for a channel typed in
  // percentiles, `null` for one typed in values, red, green, blue. Where it is set, `percent` is not.
  percentChannels?: (Percent | null)[];
  savedPercentChannels?: (Percent | null)[] | null;
}

// The reason in the tooltip of every control a layer of a deleted job locks in the layer manager, the eye too (UI-04: a locked control
// says why).
// The page at the provider of a layer made of a listed entry (the link "Source" of the entry): `undefined` for a layer of another kind, `null`
// where the entry has no page to link to.
export const providerPageOf = (layer: MapLayer): string | null | undefined =>
  layer.derived === 'map_image'
    ? (layer.mapImage?.source ?? null)
    : layer.derived === 'vector'
      ? (layer.vector?.source ?? null)
      : layer.derived === 'listed_raster'
        ? (layer.listedRaster?.source ?? null)
        : undefined;

export const PROVIDER_DOWNLOAD_TIP = 'Download at the provider';
export const NO_PROVIDER_PAGE_TIP = 'No page at the provider to download from';

export const LOCKED_LAYER_TIP = 'Job deleted: restore it first';
// The reason in the tooltip of every control an expired result locks; the (i) of the row says the rest.
export const EXPIRED_LAYER_TIP = 'Expired: start the job again';
