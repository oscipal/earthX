// The Data catalogue (UI-05 §4, Otto 06.11.2026): every dataset of `/stac/collections`, in groups, with what a STAC
// browser shows about it. Every value comes from the collection (P10); what a collection does not carry is "—", never a
// guess. Which datasets are in "Search and area" is `addedDatasetIds` in the store, saved per browser (`preferences.ts`).

import { classBandsOf, type BandClass } from './bandClasses';
import type { DatasetOption } from './datasets';
import { maturityLabel, maturityNote } from './datasets';
import { utcDay } from './dateBounds';
import { quickPresetsOf } from './quickPresets';
import { formatCount, formatNumber } from './numberFormat';
import { catalogueUnit, trueColorOf } from './processingOrder';
import type { CatalogueFilterState } from './store';
import type { Collection, KeyProvider } from './types';

// A category of the Data catalogue as `GET /catalogue/categories` gives it, in the order of the groups (M5-40 H4): the
// file `backend/catalog/categories.yaml` is the one place they are decided. A collection without a category, or with
// one this list does not have, is in "Other".
export interface CatalogueCategory {
  id: string;
  title: string;
}
export const OTHER_CATEGORY: CatalogueCategory = { id: 'other', title: 'Other' };

// The categories with "Other" last, also where the list of the API lacks it.
export const withOther = (categories: readonly CatalogueCategory[]): CatalogueCategory[] => [
  ...categories.filter((c) => c.id !== OTHER_CATEGORY.id),
  categories.find((c) => c.id === OTHER_CATEGORY.id) ?? OTHER_CATEGORY,
];

// A catalogue entry with a link (M5-40): no display, no "Add", no mark (plan F6).
export const isListed = (collection: Collection): boolean => collection['earthx:entry'] === 'listed';

// The page at the source a listed entry links to: `earthx:listing.source_url`, else its link `via`; https only.
export function listedSourceOf(collection: Collection): string | null {
  const listed = collection['earthx:listing']?.source_url;
  if (isHttps(listed)) return listed;
  const links = (collection as { links?: { rel?: string; href?: string }[] }).links;
  const via = links?.find((l) => l.rel === 'via')?.href;
  return isHttps(via) ? via : null;
}

// How many datasets a first visit adds (UI-05 F3, Otto 06.11.2026; it stays six after the pages lost their limit, 07.11.2026).
export const FIRST_VISIT_DATASETS = 6;

export const NONE = '—';
// Behind "—" of "Last checked", where `earthx:health` carries no check yet (M5-24).
export const NOT_CHECKED = 'Not checked yet';

export interface CatalogueGroup {
  id: string;
  title: string;
  datasets: DatasetOption[];
}

export function categoryOf(collection: Collection, categories: readonly CatalogueCategory[]): string {
  const category = collection['earthx:category'];
  return categories.some((c) => c.id === category) ? (category as string) : OTHER_CATEGORY.id;
}

const byTitle = (a: DatasetOption, b: DatasetOption): number => (a.title < b.title ? -1 : a.title > b.title ? 1 : 0);

// The groups that hold a dataset, in the order of the categories, each sorted by title.
export function catalogueGroups(datasets: readonly DatasetOption[], categories: readonly CatalogueCategory[]): CatalogueGroup[] {
  const groups = withOther(categories);
  return groups.flatMap(({ id, title }) => {
    const members = datasets.filter((d) => categoryOf(d.collection, groups) === id).sort(byTitle);
    return members.length > 0 ? [{ id, title, datasets: members }] : [];
  });
}

// What reading the assets needs, where it is more than nothing (`adr/0027` W0): such a dataset is a catalogue entry with
// a link and is never added to "Search and area".
export function accountOf(collection: Collection): string | null {
  const account = collection['earthx:access']?.account;
  return typeof account === 'string' && account !== '' && account !== 'none' ? account : null;
}

// The provider whose key unlocks a dataset (W3, `adr/0034` §8.3), or `null`: such a dataset carries the lock instead of
// the mark "Account". A listed entry never does, it has no way to read with a key.
export function lockOf(collection: Collection): KeyProvider | null {
  const access = collection['earthx:access'];
  const provider = access?.provider;
  if (isListed(collection) || !access?.account_paths?.includes('W3') || !provider) return null;
  const { id, title, fields, create_key_url } = provider;
  const fine = [id, title, create_key_url].every((v) => typeof v === 'string' && v !== '') && Array.isArray(fields);
  return fine && create_key_url.startsWith('https://') ? provider : null;
}

// The labels of the fields of a key (`providers.yaml`, `fields`).
export const KEY_FIELD_LABELS: Readonly<Record<string, string>> = {
  access_key_id: 'Access key ID',
  secret_access_key: 'Secret access key',
  expires_on: 'Expires on',
};

// Why the form of a key stores nothing: keys come with an account (`adr/0043` I7 = 1; M5-44 plan R5 = 1), and only where the platform has
// an instance key (M5-45 plan §6.1).
export const STORE_KEY_LOCK = 'Sign in to store a key';
export const STORE_KEY_OFF = "Keys can't be stored here";

// A prototype source (`adr/0024` R8): only `unclear` marks one, with the note of what is unclear.
export function prototypeNote(collection: Collection): string | null {
  if (collection['earthx:legal_status'] !== 'unclear') return null;
  const note = collection['earthx:legal_note'];
  return typeof note === 'string' && note.trim() !== '' ? note : 'The legal status of this source is not cleared';
}

// Why a dataset cannot go into "Search and area", or `null` where it can.
export function notAddableReason(dataset: DatasetOption): string | null {
  // A dataset read with the user's own key is added like any other; its tiles wait for the key (M5-47 §3.9).
  if (accountOf(dataset.collection) && !lockOf(dataset.collection)) return 'This source needs an account: open it at the source';
  if (!dataset.viewable) return `Not viewable: ${dataset.reason}`;
  return null;
}

// The datasets of a first visit (UI-05 F3, Otto 06.11.2026): those that can be added, in the order of the catalogue, at
// most six.
export function firstVisitDatasets(datasets: readonly DatasetOption[], categories: readonly CatalogueCategory[]): string[] {
  return catalogueGroups(datasets, categories)
    .flatMap((group) => group.datasets)
    .filter((d) => notAddableReason(d) === null && !lockOf(d.collection))
    .slice(0, FIRST_VISIT_DATASETS)
    .map((d) => d.id);
}

// The saved datasets that are still there and can still be added, in their order, once each. A dataset that left the
// registry (`RETIRED`) is not among `/stac/collections`, so it goes like an unknown one.
export function knownDatasets(ids: readonly string[], datasets: readonly DatasetOption[]): string[] {
  const addable = new Set(datasets.filter((d) => notAddableReason(d) === null).map((d) => d.id));
  return [...new Set(ids)].filter((id) => addable.has(id));
}

export const isHttps = (url: unknown): url is string => typeof url === 'string' && /^https:\/\/[^/\s]/u.test(url);

export interface LinkText {
  text: string;
  href: string | null;
}

export interface CatalogueRow {
  label: string;
  values: LinkText[];
  // An explanation behind an (i) beside the value.
  tip?: string;
  // Draw the tip as a warning instead of the (i).
  warn?: boolean;
  // The bands of a dataset as the lines of a table Band | Description | Unit (M5-59), instead of `values`.
  bands?: BandLine[];
  // Under the bands, the classes of each band of classes as a table Value | Class | Colour headed by the band (M5-62).
  classes?: { band: string; classes: BandClass[] }[];
}

export interface BandLine {
  band: string;
  description: string;
  unit: string;
}

const plain = (text: string): LinkText[] => [{ text, href: null }];
const link = (text: string, url: unknown): LinkText => ({ text, href: isHttps(url) ? url : null });

function providersRow(collection: Collection): LinkText[] {
  const providers = Array.isArray(collection.providers) ? collection.providers : [];
  const shown = providers.flatMap((p) => {
    if (!p || typeof p.name !== 'string' || p.name === '') return [];
    const roles = Array.isArray(p.roles) ? p.roles.filter((r) => typeof r === 'string') : [];
    return [link(roles.length > 0 ? `${p.name} · ${roles.join(', ')}` : p.name, p.url)];
  });
  return shown.length > 0 ? shown : plain(NONE);
}

// The host of the page of the source, linked to it, and the collection there (M5-55). Never the endpoint: that is the API.
export function sourceRow(collection: Collection): LinkText[] {
  if (isListed(collection)) {
    const page = listedSourceOf(collection);
    return page ? [link(new URL(page).host, page)] : plain(NONE);
  }
  const source = collection['earthx:source'];
  const page = source?.page_url;
  if (!isHttps(page) || !URL.canParse(page)) return plain(NONE);
  const host = new URL(page).host;
  const id = source?.source_collection_id;
  return [link(typeof id === 'string' && id !== '' ? `${host} · ${id}` : host, page)];
}

function licenseRows(collection: Collection): CatalogueRow[] {
  const flags = collection['earthx:license_flags'];
  if (!flags) return [{ label: 'License', values: plain(NONE) }, { label: 'Attribution', values: plain(NONE) }];
  const tiers: Record<string, string> = { catalog: 'Catalogue', display: 'Display', processing: 'Processing' };
  const license = [link(flags.name || flags.spdx_id || NONE, flags.url)];
  if (tiers[flags.tier]) license.push({ text: tiers[flags.tier], href: null });
  if (isHttps(flags.terms_url)) license.push(link('Terms', flags.terms_url));
  const year = (text: string | null) => (text ? text.replaceAll('{year}', '[year]') : null);
  const attribution = [year(flags.attribution_unmodified), year(flags.attribution_modified)].filter((t): t is string => !!t);
  return [
    { label: 'License', values: license },
    { label: 'Attribution', values: attribution.length > 0 ? attribution.map((text) => ({ text, href: null })) : plain(NONE) },
  ];
}

const degrees = (value: number, positive: string, negative: string): string =>
  `${formatNumber(Math.abs(value))}° ${value < 0 ? negative : positive}`;

// "180° W – 180° E · 60° S – 84° N" from the first box of the extent.
export function spatialExtentText(collection: Collection): string {
  const box = collection.extent?.spatial?.bbox?.[0];
  if (!Array.isArray(box) || box.length !== 4 || !box.every((v) => typeof v === 'number' && Number.isFinite(v))) return NONE;
  const [west, south, east, north] = box;
  return `${degrees(west, 'E', 'W')} – ${degrees(east, 'E', 'W')} · ${degrees(south, 'N', 'S')} – ${degrees(north, 'N', 'S')}`;
}

// "2015-06-27 – today", in UTC days; "No time axis" before it where a chosen period cannot narrow the dataset.
export function temporalExtentText(collection: Collection): string {
  const interval = collection.extent?.temporal?.interval?.[0];
  const [start, end] = Array.isArray(interval) ? interval : [undefined, undefined];
  // Both ends open is no period at all (a listed entry without one, M5-40), not one that runs until today.
  if (start === null && end === null) return NONE;
  const from = typeof start === 'string' ? utcDay(start) : null;
  const to = end === null ? 'today' : typeof end === 'string' ? utcDay(end) : null;
  if (!from && !to) return NONE;
  const span = `${from ?? NONE} – ${to ?? NONE}`;
  return collection['earthx:capabilities']?.time_range === false ? `No time axis · ${span}` : span;
}

export function resolutionText(collection: Collection): string {
  const gsd = collection.summaries?.gsd;
  const metres = Array.isArray(gsd) ? gsd.filter((v) => typeof v === 'number' && Number.isFinite(v) && v > 0) : [];
  return metres.length > 0 ? `${metres.map(formatNumber).join(', ')} m` : NONE;
}

// The bands of the data, one line each: the key, what it is in a few words (`earthx:bands`) and the unit or the kind of
// values (`catalogueUnit`); "—" where the registry says none, and "–" as the unit of a band that has none (Otto,
// 18.11.2026: never "1" or a text in its place). In the order of `earthx:bands` (the entry's), then the
// other keys of the units. The auxiliary assets are no band here, and the mask only where it is the one band of the data
// (WorldCover's land cover map); otherwise it has a row of its own. Class values have no unit, so the line names their
// kind: "class code".
export function bandLinesOf(collection: Collection): BandLine[] {
  const units = collection['earthx:band_units'];
  if (!units || typeof units !== 'object') return [];
  const listed = Array.isArray(collection['earthx:bands']) ? collection['earthx:bands'] : [];
  const descriptions = new Map(listed.map((band) => [band?.name, band?.description]));
  const order = [...listed.map((band) => band?.name).filter((name): name is string => typeof name === 'string'), ...Object.keys(units)];
  const auxiliary = collection['earthx:auxiliary_assets'] ?? [];
  const mask = collection['earthx:mask']?.asset;
  const bands = [...new Set(order)].filter((key) => Object.hasOwn(units, key) && !auxiliary.includes(key));
  const shown = bands.filter((key) => key !== mask);
  return (shown.length > 0 ? shown : bands).map((key) => {
      const description = descriptions.get(key);
      return {
        band: key,
        description: typeof description === 'string' && description !== '' ? description : NONE,
        unit: catalogueUnit(units[key]) ?? (key === mask ? CLASS_UNIT : NO_UNIT),
      };
    });
}

// What the Data catalogue writes for the values of a class layer, which has no unit.
const CLASS_UNIT = 'class code';
// The unit of a band that has none: an en dash, nothing else.
export const NO_UNIT = '–';

function bandsRow(collection: Collection): CatalogueRow {
  const bands = bandLinesOf(collection);
  const classes = classBandsOf(collection);
  return bands.length > 0 ? { label: 'Bands', values: [], bands, ...(classes.length > 0 ? { classes } : {}) } : { label: 'Bands', values: plain(NONE) };
}

const OPERATORS: [string, string][] = [
  ['band_math', 'Band math'],
  ['masking', 'Mask by class'],
  ['value_masking', 'Mask by value'],
  ['normalization', 'Normalize'],
  ['reprojection', 'Reproject and resample'],
  ['interpolation', 'Interpolation'],
];

function processingText(collection: Collection): string {
  const capabilities = collection['earthx:capabilities'] as Record<string, unknown> | undefined;
  const offered = OPERATORS.filter(([key]) => capabilities?.[key] === true).map(([, title]) => title);
  return offered.length > 0 ? offered.join(', ') : NONE;
}

// "DOI" where the dataset has one, with its citation; else "Citation" (Otto, 10.11.2026): no row named after a DOI that
// is not there.
function doiRow(collection: Collection): CatalogueRow {
  const doi = collection['sci:doi'];
  const citation = collection['sci:citation'];
  const cited: LinkText[] = typeof citation === 'string' && citation !== '' ? [{ text: citation, href: null }] : [];
  if (typeof doi === 'string' && doi !== '') return { label: 'DOI', values: [link(doi, `https://doi.org/${doi}`), ...cited] };
  return { label: 'Citation', values: cited.length > 0 ? cited : plain(NONE) };
}

// What the data cannot do (`earthx:limitations`, adr/0018 F2, Nachtrag DS-04c), one sentence each; none, no row.
export function limitationsOf(collection: Collection): string[] {
  const limitations = collection['earthx:limitations'];
  return Array.isArray(limitations) ? limitations.filter((text): text is string => typeof text === 'string' && text.trim() !== '') : [];
}

// "Last checked" (M5-24, Abnahme §7 Punkt 6): the UTC day of the latest health check under `earthx:health`. A red check
// says "failed" beside the day, with a warning whose tooltip names the reason and the last pass; the dataset stays.
export function lastCheckedRow(collection: Collection): CatalogueRow {
  const health = collection['earthx:health'];
  const day = typeof health?.checked_at === 'string' ? utcDay(health.checked_at) : null;
  if (!day) return { label: 'Last checked', values: plain(NONE), tip: NOT_CHECKED };
  if (health?.result !== 'failed') return { label: 'Last checked', values: plain(day) };
  const passed = typeof health.last_passed_at === 'string' ? utcDay(health.last_passed_at) : null;
  const reason = typeof health.reason === 'string' && health.reason.trim() !== '' ? health.reason : 'Check failed';
  return {
    label: 'Last checked',
    values: plain(`${day} · failed`),
    tip: `${reason}\n${passed ? `Last passed ${passed}` : 'Never passed'}`,
    warn: true,
  };
}

// The rows of the details of one dataset (UI-05 §4.3), in the order of a STAC browser.
export function catalogueRows(dataset: DatasetOption): CatalogueRow[] {
  const c = dataset.collection;
  const region = c['earthx:source']?.data_region;
  const maturity = maturityLabel(c);
  // As "Quick processing" offers them: the indices, composites and steps, and "Enhance contrast" where the dataset has a colour picture.
  const presets = quickPresetsOf(c);
  const colour = trueColorOf(c) !== null || presets.some((p) => p.kind === 'composite');
  const quick = [...presets.map((p) => p.index?.title ?? p.label), ...(colour ? ['Enhance contrast'] : [])];
  const listed = isListed(c);
  return [
    { label: 'Description', values: plain(typeof c.description === 'string' && c.description !== '' ? c.description : NONE) },
    ...(limitationsOf(c).length > 0 ? [{ label: 'Limitations', values: limitationsOf(c).map((text) => ({ text, href: null })) }] : []),
    { label: 'Provider', values: providersRow(c) },
    { label: 'Source', values: sourceRow(c) },
    ...licenseRows(c),
    { label: 'Spatial extent', values: plain(spatialExtentText(c)) },
    { label: 'Temporal extent', values: plain(temporalExtentText(c)) },
    { label: 'Resolution', values: plain(resolutionText(c)) },
    ...(listed ? [] : [bandsRow(c)]),
    ...(c['earthx:mask'] ? [{ label: 'Mask', values: plain(c['earthx:mask'].asset) }] : []),
    { label: 'Data region', values: plain(typeof region === 'string' && region !== '' ? region : NONE) },
    doiRow(c),
    lastCheckedRow(c),
    {
      label: 'Maturity',
      values: plain(maturity ?? (c['earthx:maturity'] === 'stable' ? 'stable' : NONE)),
      ...(maturityNote(c) ? { tip: maturityNote(c)! } : {}),
    },
    ...(listed
      ? []
      : [
          { label: 'Processing', values: plain(processingText(c)) },
          { label: 'Quick processing', values: plain(dataset.viewable && quick.length > 0 ? quick.join(', ') : NONE) },
        ]),
  ];
}

// Where the API counted no further than 10 000 (M5-40 plan F4): "10,000+" (H5).
export const ABOVE_COUNTED = `${formatCount(10_000)}+`;

// The number in the head of a group of the Data catalogue: the count up to 10 000, "10,000+" where the API counted no
// further (M5-40 H5), nothing before the first page.
export function groupCount(state: { matched: number | null; entries: readonly unknown[]; loaded: boolean }): string | null {
  if (state.matched !== null) return formatCount(state.matched);
  return state.loaded && state.entries.length > 0 ? ABOVE_COUNTED : null;
}

// How many filters are set, for the label of the button (like "Advanced search · 2").
export function activeFilters(fields: CatalogueFilterState, searchPanel: boolean): number {
  const addable = fields.addableOnly ? 1 : 0;
  if (searchPanel) return 1 + addable + (fields.category ? 1 : 0);
  return addable + [fields.region, fields.from, fields.to, fields.category].filter((v) => v !== '').length;
}
