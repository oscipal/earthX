// Client-side view preferences (V-1, UI-02a, UI-04 part 4): the appearance (light, dark, or the system's), flat/globe
// projection, the basemap, the overlays and the step of the tooltips — the content of the "Settings" menu. All are saved per
// browser (`localStorage`), never sent to the backend — the tile URLs are unaffected by any of them (D27). A storage that is
// locked or throws leaves the default and never breaks the viewer.

import { BASEMAP_IDS, DEFAULT_BASEMAP, type BasemapId } from './basemaps';
import { NO_OVERLAYS, OVERLAY_IDS, type Overlays } from './overlays';
import { TIP_LEVELS, type TipLevel } from './tipLevel';

// What is drawn: `tech` is the dark theme, `normal` the light one (the names of `data-theme` in `tokens.css`).
export type Theme = 'tech' | 'normal';
// What the user chose in "Settings": the system's choice follows `prefers-color-scheme`.
export type Appearance = 'light' | 'dark' | 'system';
export const APPEARANCES: readonly Appearance[] = ['light', 'dark', 'system'];
export const DEFAULT_APPEARANCE: Appearance = 'dark';
export type Projection = 'mercator' | 'globe';
export const DEFAULT_PROJECTION: Projection = 'mercator';
// The jobs the processing manager lists: those that are neither archived, expired nor deleted, the expired ones,
// the deleted ones, or all of them (UI-01 §6.10, NM4-27).
export type JobFilter = 'active' | 'expired' | 'deleted' | 'all';

const THEME_KEY = 'earthx.theme';
const PROJECTION_KEY = 'earthx.projection';
const BASEMAP_KEY = 'earthx.basemap';
const OVERLAYS_KEY = 'earthx.overlays';
const RESULTS_KEY = 'earthx.results';
const TIP_LEVEL_KEY = 'earthx.tooltips';
const JOB_FILTER_KEY = 'earthx.jobfilter';
const TERRAIN_KEY = 'earthx.terrain';
const STYLE_FILE_KEY = 'earthx.stylefile';

// What `earthx.theme` holds: the two themes keep the words they had before "System" came (so that a choice made then holds),
// and `system` is the new one.
const STORED_APPEARANCE: Record<Appearance, string> = { light: 'normal', dark: 'tech', system: 'system' };
export const PROJECTIONS: readonly Projection[] = ['mercator', 'globe'];
const JOB_FILTERS: readonly JobFilter[] = ['active', 'expired', 'deleted', 'all'];
const COLLAPSED_GROUPS_KEY = 'earthx.jobgroups.collapsed';

function readStored<T extends string>(key: string, valid: readonly T[], fallback: T): T {
  let raw: string | null;
  try {
    raw = window.localStorage.getItem(key);
  } catch {
    // Private browsing / storage disabled: fall back silently (E5-style — a
    // missing preference only means the default, never a broken viewer).
    return fallback;
  }
  return (valid as readonly string[]).includes(raw ?? '') ? (raw as T) : fallback;
}

function writeStored(key: string, value: string): void {
  try {
    window.localStorage.setItem(key, value);
  } catch {
    /* private browsing / storage disabled — the choice just won't persist */
  }
}

export function loadAppearance(): Appearance {
  const stored = readStored(THEME_KEY, Object.values(STORED_APPEARANCE), STORED_APPEARANCE[DEFAULT_APPEARANCE]);
  return APPEARANCES.find((appearance) => STORED_APPEARANCE[appearance] === stored) ?? DEFAULT_APPEARANCE;
}

export function saveAppearance(appearance: Appearance): void {
  writeStored(THEME_KEY, STORED_APPEARANCE[appearance]);
}

// Whether the system asks for a dark page (`prefers-color-scheme`); a browser that cannot tell is taken as dark, the default look.
export function systemPrefersDark(): boolean {
  try {
    return typeof window.matchMedia !== 'function' || !window.matchMedia('(prefers-color-scheme: light)').matches;
  } catch {
    return true;
  }
}

export const themeOf = (appearance: Appearance, systemDark: boolean = systemPrefersDark()): Theme =>
  appearance === 'light' || (appearance === 'system' && !systemDark) ? 'normal' : 'tech';

// The style file beside each exported raster (M5-64 plan §12, Otto 27.11.2026): QGIS, OGC SLD 1.0 or none. The download dialog sets
// it; a download without a dialog (a result's ZIP) takes the last choice (F9).
export type StyleFormat = 'qml' | 'sld' | 'none';
export const STYLE_FORMATS: readonly StyleFormat[] = ['qml', 'sld', 'none'];
export const DEFAULT_STYLE_FORMAT: StyleFormat = 'qml';

export function loadStyleFormat(): StyleFormat {
  return readStored(STYLE_FILE_KEY, STYLE_FORMATS, DEFAULT_STYLE_FORMAT);
}

export function saveStyleFormat(format: StyleFormat): void {
  writeStored(STYLE_FILE_KEY, format);
}

// The step of the tooltips (`tipLevel.ts`): `simple` unless the user chose `advanced`.
export function loadTipLevel(): TipLevel {
  return readStored(TIP_LEVEL_KEY, TIP_LEVELS, 'simple');
}

export function saveTipLevel(level: TipLevel): void {
  writeStored(TIP_LEVEL_KEY, level);
}

// "Relief" was a basemap until UI-04 part 4; it is an overlay only. A browser that kept it as its basemap opens with the default basemap and
// the overlay on, and the entry is rewritten once, so that switching the overlay off later is not undone by the old entry.
export function migrateReliefBasemap(): void {
  try {
    if (window.localStorage.getItem(BASEMAP_KEY) !== 'relief') return;
    writeStored(BASEMAP_KEY, DEFAULT_BASEMAP);
    saveOverlays({ ...loadOverlays(), relief: true });
  } catch {
    /* storage disabled or locked: the old entry stays and reads as the default basemap */
  }
}

export function loadProjection(): Projection {
  return readStored(PROJECTION_KEY, PROJECTIONS, DEFAULT_PROJECTION);
}

export function saveProjection(projection: Projection): void {
  writeStored(PROJECTION_KEY, projection);
}

// Whether the map lies over the terrain in 3D (UI-06 F12): `on` or `off`; anything else, and a storage that cannot be read, is off.
// Only the switch is kept, never the tilt or the turn of the map.
export function loadTerrain(): boolean {
  return readStored(TERRAIN_KEY, ['on', 'off'] as const, 'off') === 'on';
}

export function saveTerrain(on: boolean): void {
  writeStored(TERRAIN_KEY, on ? 'on' : 'off');
}

export function loadBasemap(): BasemapId {
  return readStored(BASEMAP_KEY, BASEMAP_IDS, DEFAULT_BASEMAP);
}

export function saveBasemap(basemap: BasemapId): void {
  writeStored(BASEMAP_KEY, basemap);
}

// The overlays that are switched on, stored as JSON like {"labels":true,"graticule":false}. A value that is not
// `true`, an unknown key, anything that is not an object and a storage that cannot be read leave the overlay off.
export function loadOverlays(): Overlays {
  try {
    const parsed: unknown = JSON.parse(window.localStorage.getItem(OVERLAYS_KEY) ?? 'null');
    if (!parsed || typeof parsed !== 'object') return { ...NO_OVERLAYS };
    return Object.fromEntries(OVERLAY_IDS.map((id) => [id, (parsed as Record<string, unknown>)[id] === true])) as Overlays;
  } catch {
    return { ...NO_OVERLAYS };
  }
}

export function saveOverlays(overlays: Overlays): void {
  writeStored(OVERLAYS_KEY, JSON.stringify(overlays));
}

// Whether the search results are on the map: the switch "Hide results" / "Show results" (Otto, 27.10.2026). Stored as
// "show" or "hide"; anything else, and a storage that cannot be read, is "show".
export function loadResultsOnMap(): boolean {
  return readStored(RESULTS_KEY, ['show', 'hide'] as const, 'show') === 'show';
}

export function saveResultsOnMap(onMap: boolean): void {
  writeStored(RESULTS_KEY, onMap ? 'show' : 'hide');
}

export function loadJobFilter(): JobFilter {
  return readStored(JOB_FILTER_KEY, JOB_FILTERS, 'active');
}

export function saveJobFilter(filter: JobFilter): void {
  writeStored(JOB_FILTER_KEY, filter);
}

// The place and size the floating window of the jobs kept (UI-03c, gone again with #283): the old entry is deleted once at the start. A
// storage that is locked or throws leaves it where it is, without a message.
const JOBS_WINDOW_KEY = 'earthx.jobsWindow';
export function forgetJobsWindow(): void {
  try {
    window.localStorage.removeItem(JOBS_WINDOW_KEY);
  } catch {
    /* storage disabled or locked: the entry stays, nothing reads it */
  }
}

// The groups of the job manager that are folded up: their ids, and `ungrouped` for the jobs without a group.
export function loadCollapsedGroups(): string[] {
  try {
    const parsed: unknown = JSON.parse(window.localStorage.getItem(COLLAPSED_GROUPS_KEY) ?? '[]');
    return Array.isArray(parsed) ? parsed.filter((id): id is string => typeof id === 'string').slice(0, 500) : [];
  } catch {
    return [];
  }
}

// "WMS" in "Search and area" (A12b, F1): there from the start; "Remove" in the Data catalogue takes it out, "Add" brings it back. Per browser,
// stored as `0` once removed; a blocked or missing storage means it is there.
const MAP_IMAGES_KEY = 'earthx.mapimages';

export function loadMapImagesAdded(): boolean {
  try {
    return window.localStorage.getItem(MAP_IMAGES_KEY) !== '0';
  } catch {
    return true;
  }
}

export function saveMapImagesAdded(added: boolean): void {
  writeStored(MAP_IMAGES_KEY, added ? '1' : '0');
}

// The single WMS added in the Data catalogue (A12e, E3): their ids and titles in the order they were added, as JSON, so that a tile has its name
// without asking. Not `earthx.datasets`, not `earthx.mapimages`. A blocked, missing or broken storage means none; an item without an id or a title
// is left out, a second one with the same id too.
const WMS_KEY = 'earthx.wms';
// As many as the search takes by `ids` (`MAX_IDS` of `collection_search.py`).
export const MAX_WMS = 1000;

export interface WmsEntry {
  id: string;
  title: string;
}

export function loadAddedWms(): WmsEntry[] {
  try {
    const raw = window.localStorage.getItem(WMS_KEY);
    const parsed: unknown = raw === null ? [] : JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    const seen = new Set<string>();
    return parsed
      .flatMap((item: unknown) => {
        const { id, title } = (item ?? {}) as { id?: unknown; title?: unknown };
        if (typeof id !== 'string' || id === '' || typeof title !== 'string' || seen.has(id)) return [];
        seen.add(id);
        return [{ id, title }];
      })
      .slice(0, MAX_WMS);
  } catch {
    return [];
  }
}

export function saveAddedWms(entries: readonly WmsEntry[]): void {
  writeStored(WMS_KEY, JSON.stringify(entries.map(({ id, title }) => ({ id, title }))));
}

export function saveCollapsedGroups(ids: readonly string[]): void {
  writeStored(COLLAPSED_GROUPS_KEY, JSON.stringify(ids));
}

// The datasets in "Search and area" (UI-05 F4): their ids in the order they were added, as JSON. `null` where this
// browser has saved none, or what it saved is no list of ids (a first visit then chooses, `catalogue.ts`); ids that are
// no string are left out. Unknown and retired ids are dropped where the datasets are known (`knownDatasets`).
const DATASETS_KEY = 'earthx.datasets';

export function loadAddedDatasets(): string[] | null {
  try {
    const raw = window.localStorage.getItem(DATASETS_KEY);
    if (raw === null) return null;
    const parsed: unknown = JSON.parse(raw);
    return Array.isArray(parsed) ? parsed.filter((id): id is string => typeof id === 'string').slice(0, 500) : null;
  } catch {
    return null;
  }
}

export function saveAddedDatasets(ids: readonly string[]): void {
  writeStored(DATASETS_KEY, JSON.stringify(ids));
}
