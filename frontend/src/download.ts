// Pure logic for M2-07d/M3-17 (download from the layer manager or the current
// selection): which layers can be downloaded, whether that means the AOI crop
// or the original files straight from the source, the request
// `POST /collections/{dataset}/download` needs, and the attribution / terms
// text shown before either one starts (adr/0003 §11.2: the notice belongs on
// the download, not only in a footer).

import type { StyleFormat } from './preferences';
import type { ExportStyle } from './exportStyle';
import type { ExportJobHint } from './api';
import type { DatasetOption } from './datasets';
import { defaultRenderOf } from './datasets';
import type { MapLayer } from './layers';
import { isJobId, type ExportLayout, type OrderAoi } from './processing';
import type { LicenseFlags, StacItem } from './types';

// `groups` (M3-17, replacing the flat `items` list): item ids per group, in
// the same shape `DownloadRequest.groups` in `api/tiler.py` expects — one
// merged file per group, separate groups as separate files in the same ZIP
// (P19). A single group is simply a list of one, the shape every download
// had before M3-17.
export interface DownloadRequestInfo {
  datasetId: string;
  groups: string[][];
  assets: string[];
  aoi: GeoJSON.Geometry;
  // How the chosen bands are laid out in files (NM4-75); left out for a dataset whose items list no bands to choose from.
  layout?: ExportLayout;
  // How the layer is drawn, for the QGIS style beside each file (M5-64); left out where it shows nothing the files hold.
  style?: ExportStyle;
  // The form of the style file where it is not the default (`qml`).
  styleFormat?: StyleFormat;
}

// Which of the three P19 outcomes a download follows (M3-17 plan §4): the AOI
// crop, one merged file per group; the original files, straight from the
// source; or disabled, with the reason to show in the button's tooltip
// (M3-09's "Crop & merge to AOI" already has this pattern for a missing AOI).
export type DownloadOutcomeKind = 'crop' | 'originals' | 'disabled';

// The two buttons of the results view (M4-11b-2, Zusatz 1a): "Download crop"
// needs an AOI, "Download originals" a dataset with one file per scene. Each
// says why it is disabled; `ViewBar` shows it as the title and the store as the
// error should the action be reached anyway.
export const DRAW_AOI_TO_CROP = 'Draw an AOI to download a crop';

export function noOriginalsReason(dataset: DatasetOption | undefined): string {
  return `${dataset?.title ?? 'This dataset'} has no single original file per scene. Use Download crop.`;
}

export function noProcessingLicence(dataset: DatasetOption): string {
  return `${dataset.title}’s licence does not permit processing.`;
}

// "Merged per pass (job)" takes at most this many scenes per job: a guard against
// abuse, not a limit of the subject (`api/intake.py::MAX_ORDER_ITEMS`, adr/0032
// §10.3). The size of a job is decided by its estimate.
export const MAX_JOB_SCENES = 2000;

// The text file of "Save link list": one address per line, built from the
// links the dialog already shows (https, on the dataset's own hosts), nothing
// else — no AOI. (The addresses themselves are the source's and may name the
// scene.)
export function linkListText(links: readonly OriginalFileLink[]): string {
  return [...new Set(links.map((link) => link.href))].map((href) => `${href}\n`).join('');
}

// The single decision table of M3-17 plan §4, as one pure function: what a
// download follows depends on which full-resolution view (if any) is active,
// whether an AOI is drawn, and whether the dataset has original files to link
// (`hasOriginalFiles`) or is a store with no one file to link — an unset or
// unrecognised format is never assumed linkable.
//
// `cropToAoi` is `null` outside full-resolution viewing (a layer pinned
// straight from a quicklook, M2-07d's "quicklook-only layer") — there is no
// "Crop & merge"/"View full selection" choice to read, so it falls back to
// whether an AOI happens to be drawn, same as P19's rule for a whole scene with
// no full-resolution view entered at all. The results view no longer asks this
// function: it has a button for each outcome (Zusatz 1a).
export function decideDownloadOutcome(params: {
  cropToAoi: boolean | null;
  hasAoi: boolean;
  hasOriginals: boolean;
}): DownloadOutcomeKind {
  const { cropToAoi, hasAoi, hasOriginals } = params;
  if (cropToAoi === false) {
    // "View full selection": a whole COG scene is always its own original
    // file, regardless of whether an AOI happens to be drawn too (P19) — only
    // a source with no single file to link (Zarr) still needs the AOI crop.
    if (hasOriginals) return 'originals';
    return hasAoi ? 'crop' : 'disabled';
  }
  if (hasAoi) return 'crop';
  return hasOriginals ? 'originals' : 'disabled';
}

// `earthx:format` (architekturplan.md 5.1, M3-17): `'cog'` is a single file
// per scene the browser may link straight to the source; `'netcdf-refs'` names
// the annual file of the source a day is read from (M5-11 F5: the originals
// of a day are the files of its year). `undefined`/`null` (a dataset onboarded
// before M3-17) and any other value (`'zarr'`, `'legacy'`, an unrecognised
// future one) are all treated the same as Zarr — never assumed to be one
// linkable file without the registry saying so.
export function hasOriginalFiles(dataset: DatasetOption | undefined): boolean {
  const format = dataset?.collection['earthx:format'];
  return format === 'cog' || format === 'netcdf-refs';
}

// `earthx:source.asset_hosts` (D12) — the hosts a `href` on this dataset's own
// items may legitimately point at. Empty (not `undefined`/`null`, KLAERUNGEN
// B10's "no default" already governs the registry field) when the collection
// carries none, which then lets no link through — the same conservative
// direction as `hasOriginalFiles`.
export function assetHostsOf(dataset: DatasetOption | undefined): string[] {
  return dataset?.collection['earthx:source']?.asset_hosts ?? [];
}

// A `href` is only ever shown as a direct download link when it is `https`
// and on a host this dataset's own registry entry names (D12) — never a
// `javascript:`/`data:` scheme, a bare `s3://` address `readers` alone can
// resolve, or a host a *different* dataset's items happen to live on. Items
// arrive federated from foreign sources (architekturplan.md 5.2); nothing
// about their `assets` shape is trusted further than this.
export function isDirectDownloadHref(href: string, assetHosts: readonly string[]): boolean {
  let url: URL;
  try {
    url = new URL(href);
  } catch {
    return false;
  }
  return url.protocol === 'https:' && assetHosts.includes(url.hostname);
}

// One clickable original file (M3-17 plan §6, F2 option 1): the dialog lists
// these instead of triggering one big download — no CORS is needed for a
// plain `<a href download>` (M3-09 §7, fund 2), and the browser is never
// asked to fetch more than one large file into memory at once.
export interface OriginalFileLink {
  itemId: string;
  groupLabel: string;
  asset: string;
  href: string;
}

// A crop refused as too large for a direct download, whose `413` named an
// export job (M4-11b-2): the request to export instead, the server's text, and
// whether the job is possible (`available`) or over 5 GB too (`too-large`).
// `id` tells two refusals apart, so the dialog starts each offer afresh.
export interface ExportOffer {
  id: number;
  request: DownloadRequestInfo & { aoi: OrderAoi };
  message: string;
  exportJob: ExportJobHint;
  // The crop of data read with the user's own key, which is always a job (M5-48 J8): offered at once, never asked of the tiler.
  keyed?: boolean;
}

// What the dialog says where the crop of data read with the user's own key is offered as a job (M5-48 J8).
export const KEYED_EXPORT_NOTE = 'Data that needs your own key is cut by a job on the platform, with your key.';

// The scenes of one group of a download, as the dialog holds them: what a
// merged mosaic job (M4-12b) is ordered for, next to the links to the files.
export interface DownloadPass {
  label: string;
  items: StacItem[];
}

// Built straight from already-fetched STAC items (never triggers a fetch
// itself, V-4/M2-07d's own rule of keeping this module pure) — `groups`
// carries a label per group (the results list's own group label, or a plain
// "Group N" for a pinned layer, which does not keep the label around).
export function originalFileLinks(
  groups: readonly { label: string; items: readonly StacItem[] }[],
  assets: readonly string[],
  assetHosts: readonly string[],
): OriginalFileLink[] {
  const links: OriginalFileLink[] = [];
  for (const group of groups) {
    for (const item of group.items) {
      for (const asset of assets) {
        const href = item.assets[asset]?.href;
        // The days of one year share their annual file (M5-11): each file is listed once.
        if (href && isDirectDownloadHref(href, assetHosts) && !links.some((link) => link.href === href)) {
          links.push({ itemId: item.id, groupLabel: group.label, asset, href });
        }
      }
    }
  }
  return links;
}

// A layer can be downloaded once it has an AOI to crop (a layer pinned
// before any AOI was drawn has nothing to cut the source data to). Two
// cases (V-6 added the second):
// - Viewed at full resolution first (a `raster` overlay backed by
//   `store.downloaded`, M2-07b): the asset is whichever one was actually
//   fetched, per item.
// - A quicklook-only layer, pinned straight from the results list without
//   ever switching into full-resolution viewing: the crop route reads the
//   source's own pixels regardless of what the browser has fetched so far
//   (same reasoning as `downloadRequestForSelection`, V-4), so the asset is
//   the dataset's default visualisation asset.
// Either way the scenes come from `restore.itemIds`, captured when the
// layer was pinned — not from the live search results, which may have moved
// on by the time someone opens the layer manager to download it.
//
// Only ever called once `decideDownloadOutcomeForLayer` below has already
// said this layer's download follows the crop (M3-17): a "View full
// selection" COG layer's download is the *originals* outcome instead, built
// separately once the dialog has fetched the items (`store.ts`).
//
// `restore.groupItemIds` (M3-17, PR #84's own per-overpass grouping reused,
// not a new one) splits `itemIds` back into the groups the results list drew
// them from, one merged file per group (P19) — a layer pinned before M3-17
// carries no `groupItemIds` and falls back to one group of everything, the
// flat shape every download had before.
export function downloadRequestFor(layer: MapLayer, datasets: DatasetOption[]): DownloadRequestInfo | null {
  const { restore } = layer;
  if (!restore.datasetId || !restore.aoi || restore.itemIds.length === 0) return null;
  const groups = restore.groupItemIds.length > 0 ? restore.groupItemIds : [restore.itemIds];
  if (restore.focusMode) {
    const entries = Object.entries(restore.downloaded).filter(([id]) => restore.itemIds.includes(id));
    if (entries.length === 0) return null;
    // The raw bands are the assets the scenes were opened with, not the band the view draws now (NM4-45, Otto, 1.11.2026).
    const assets = [...new Set(entries.map(([, info]) => info.baseAsset ?? info.asset))];
    return { datasetId: restore.datasetId, groups, assets, aoi: restore.aoi };
  }
  const dataset = datasets.find((d) => d.id === restore.datasetId);
  if (!dataset?.viewable) return null;
  // The bands the scenes were pinned with, where the standard picture picks one per scene (DS-04c); else the dataset's.
  const assets = restore.assets?.length ? restore.assets : cropAssetsOf(dataset);
  if (assets.length === 0) return null;
  return { datasetId: restore.datasetId, groups, assets, aoi: restore.aoi };
}

// The outcome (§4) for a pinned layer: `cropToAoi` only means anything while
// the layer was pinned from full-resolution viewing (`restore.focusMode`) —
// a quicklook-only layer reads like browsing the results list, `null`.
export function decideDownloadOutcomeForLayer(layer: MapLayer, datasets: DatasetOption[]): DownloadOutcomeKind {
  const { restore } = layer;
  // A layer that shows an index is downloaded like any other, as its raw bands; the index is offered besides (Otto, 1.11.2026, `indexOfferedFor`).
  const dataset = datasets.find((d) => d.id === restore.datasetId);
  return decideDownloadOutcome({
    cropToAoi: restore.focusMode ? restore.cropToAoi : null,
    hasAoi: !!restore.aoi,
    hasOriginals: hasOriginalFiles(dataset),
  });
}

export function canDownloadLayer(layer: MapLayer, datasets: DatasetOption[]): boolean {
  if (layer.restore.itemIds.length === 0) return false;
  const kind = decideDownloadOutcomeForLayer(layer, datasets);
  if (kind === 'disabled') return false;
  if (kind === 'crop') return downloadRequestFor(layer, datasets) !== null;
  // 'originals': the exact reachable links are only known once the dialog
  // fetches the items (`store.ts`) — here, a viewable dataset is enough to
  // offer the button at all.
  const dataset = datasets.find((d) => d.id === layer.restore.datasetId);
  return !!dataset?.viewable;
}

// The same request, built directly from a selection of quicklooks instead of
// a pinned, already-full-resolution layer (V-4: "download a selected
// quicklook" — the original data over the existing crop route, not the
// preview image). Needs no prior "View full resolution": the crop route
// reads the source's own pixels regardless of what the browser has fetched
// so far, so the asset is the dataset's default visualisation asset, the
// same one `quicklookPlan`'s tile fallback and `enterFocus` use.
//
// `groups` (M3-17): item ids per group (`grouping.ts::groupItemIdsFor`,
// built by the caller from the results list's own grouping — no new,
// download-specific grouping here). Only ever called for "Download crop";
// "Download originals" builds its links from the items instead.
export function downloadRequestForSelection(
  dataset: DatasetOption | undefined,
  groups: string[][],
  aoi: GeoJSON.Geometry | null,
  // The scenes of `groups`, where the caller has them: with `first_present` their bands decide the asset (DS-04c).
  items?: readonly StacItem[],
): DownloadRequestInfo | null {
  const nonEmptyGroups = groups.filter((group) => group.length > 0);
  if (!aoi || !dataset || !dataset.viewable || nonEmptyGroups.length === 0) return null;
  const ids = new Set(nonEmptyGroups.flat());
  const assets = cropAssetsOf(dataset, items?.filter((item) => ids.has(item.id)));
  if (assets.length === 0) return null;
  return { datasetId: dataset.id, groups: nonEmptyGroups, assets, aoi };
}

// The assets a crop reads where the dialog has no table of bands: the dataset's standard one, and with `first_present`
// (Sentinel-1: `vv` or `hh`) the one each scene carries, in the order of the list (DS-04c). One crop reads one list of
// assets for all its scenes, so scenes that carry different ones give more than one, which `mixedBandsNote` refuses.
export function cropAssetsOf(dataset: DatasetOption, items?: readonly Pick<StacItem, 'assets'>[]): string[] {
  if (!items || items.length === 0) {
    const asset = defaultRenderOf(dataset.collection)?.assets[0];
    return asset ? [asset] : [];
  }
  const order = dataset.collection['earthx:default_render']?.assets ?? [];
  const carried = new Set(items.flatMap((item) => defaultRenderOf(dataset.collection, item)?.assets[0] ?? []));
  return [...carried].sort((a, b) => order.indexOf(a) - order.indexOf(b));
}

// Why a crop without a table of bands cannot be made: its scenes carry different bands of a `first_present` dataset
// (a VV pass and an HH pass), and each would lack the other's file. `null` where it can.
export function mixedBandsNote(dataset: DatasetOption | undefined, assets: readonly string[]): string | null {
  if (!dataset || assets.length < 2 || dataset.collection['earthx:default_render']?.asset_selection !== 'first_present') return null;
  return `These scenes carry different bands (${assets.join(', ')}): crop the scenes of one band at a time.`;
}

// `{year}` is the only placeholder the registry's attribution texts use
// (backend/earthx/catalog/registry.py — filled where data leaves the
// platform, never stored pre-filled). A crop always counts as modified data
// (access/download.py: "a crop is treated as modified data throughout"), so
// the modified text is shown here, the unmodified one only as a fallback if
// a dataset defines no modified text.
// `modified` (M3-17): the AOI crop always counts as modified data (unchanged
// reasoning, above); the *original* files are not, so the download dialog
// shows the unmodified text for that outcome (M3-17 plan §6) — `false` picks
// `attribution_unmodified` first, falling back the other way where a dataset
// only defines one of the two texts.
// `years` (NM4-01) are the years the scenes were acquired in, `acquisitionYears`
// below — never the clock. Where the text names a year and the scenes give none,
// there is no text: a preview with a guessed year would be wrong in the file too.
export function attributionText(
  flags: LicenseFlags | null | undefined,
  years: string | null,
  modified = true,
): string | null {
  const text = modified
    ? (flags?.attribution_modified ?? flags?.attribution_unmodified ?? null)
    : (flags?.attribution_unmodified ?? flags?.attribution_modified ?? null);
  if (!text) return null;
  if (!text.includes('{year}')) return text;
  return years ? text.replaceAll('{year}', years) : null;
}

// An instant without an offset is read as UTC, as STAC writes them (`new Date` would read it as local time).
function utcYear(instant: string): number {
  if (/^\d{4}-\d{2}-\d{2}(T[\d:.]+)?$/.test(instant)) return Number(instant.slice(0, 4));
  return new Date(instant).getUTCFullYear();
}

// The year the scenes were acquired in, or the span "2024–2025" (Otto,
// 25.10.2026): every `datetime`, `start_datetime` and `end_datetime` of the
// items, by UTC year, as `catalog.registry.acquisition_years` reads them on the
// backend. `null` when there is no item or one of them has no usable date.
export function acquisitionYears(items: readonly StacItem[]): string | null {
  const years: number[] = [];
  for (const item of items) {
    const found = ['datetime', 'start_datetime', 'end_datetime']
      .map((name) => item.properties[name])
      .filter((value) => value !== undefined && value !== null)
      .map((value) => (typeof value === 'string' ? utcYear(value) : Number.NaN));
    if (found.length === 0 || found.some(Number.isNaN)) return null;
    years.push(...found);
  }
  if (years.length === 0) return null;
  const first = Math.min(...years);
  const last = Math.max(...years);
  return first === last ? String(first) : `${first}\u2013${last}`;
}

// The terms notice in the given language, falling back to English and then to
// whatever language the dataset does carry — the registry only guarantees a
// German text (backend/earthx/catalog/registry.py, `TermsOfUse.__post_init__`).
// `{terms_url}` is filled here: `earthx:license_flags` on the collection
// carries the raw registry text, the same placeholder the backend fills only
// when it writes the notice file that ships inside the ZIP.
export function termsNoticeText(flags: LicenseFlags | null | undefined, language = 'en'): string | null {
  const notice = flags?.terms_notice;
  if (!notice) return null;
  const text = notice[language] ?? notice.en ?? Object.values(notice)[0] ?? null;
  if (!text) return null;
  return flags?.terms_url ? text.replaceAll('{terms_url}', flags.terms_url) : text;
}

// Download tier follows the onboarding checklist (KLAERUNGEN B11): a crop
// hands out the source's pixels, so it needs the same licence tier as an
// operator, a job or the datacube. The backend enforces this too (403) — this
// is only so the dialog can say why the button is disabled instead of the
// user finding out after a failed request.
export function canExportLicense(flags: LicenseFlags | null | undefined): boolean {
  return flags?.tier === 'processing';
}

// What a layer offers to download: the ZIP of its result (not once the results are gone), the dialog of the AOI crop and the original
// files for a layer of scenes, or nothing. The row of the layer manager and the settings bar ask the same.
export function layerDownloadKind(layer: MapLayer): 'zip' | 'dialog' | null {
  if (layer.result) return layer.result.expired || layer.result.deleted === true || !isJobId(layer.result.jobID) ? null : 'zip';
  return !layer.derived && layer.restore.itemIds.length > 0 ? 'dialog' : null;
}
