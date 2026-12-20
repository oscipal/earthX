// The Data catalogue (UI-05 §4, Otto 06.11.2026): a window over the map, opened and closed with its symbol in the rail
// and closed with the red x as well; Esc and a click beside it close nothing (leitfaden §5). The list at the left holds
// the entries of each category, full and listed ones together (M5-40), with "Add" or "Remove" for "Search and area" or
// the link "Source"; each group loads its entries a page at a time, the next one when the end of the group shows in the
// window. The details of the chosen entry stand at the right, and below 900 px on a stage of their own with "Back". The
// head is its own area: the search of `adr/0026` comes in as a second row later (F6).

import { useEffect, useRef, useState, type ReactNode, type RefObject } from 'react';

import { useAccountStore } from '../accountStore';
import { fetchCataloguePage, fetchCatalogueSearch, fetchWmsCataloguePage, type CatalogueFilter } from '../api';
import { LOCK_NEEDS_AOI } from '../aoiFilter';
import {
  accountOf,
  KEY_FIELD_LABELS,
  lockOf,
  STORE_KEY_LOCK,
  STORE_KEY_OFF,
  type BandLine,
  activeFilters,
  catalogueRows,
  groupCount,
  isListed,
  listedSourceOf,
  notAddableReason,
  prototypeNote,
  sourceRow,
  withOther,
  type LinkText,
} from '../catalogue';
import type { BandClass } from '../bandClasses';
import { datasetsFrom, maturityLabel, type DatasetOption } from '../datasets';
import { todayUtc } from '../dateBounds';
import { CATALOGUE_ID } from '../dock';
import { mapImageOf, SHOW_ON_MAP, WMS_KIND } from '../mapImage';
import { formatCount } from '../numberFormat';
import { MAX_WMS } from '../preferences';
import { MAP_IMAGES_TITLE } from '../mapImageHits';
import { vectorOf } from '../vector';
import { listedRasterOf, rasterMarkOf } from '../listedRaster';
import { useAppStore } from '../store';
import type { KeyProvider } from '../types';
import { expiresText, KEY_NOT_REMOVED, KEY_STORED, keyRejectedText, keyStatusText } from '../userKeys';
import Badge from './Badge';
import ClearableInput from './ClearableInput';
import CloseButton from './CloseButton';
import { DateField } from './DateField';
import { ArrowLeftIcon, ChevronDownIcon, ChevronRightIcon, ClearIcon, LayersIcon, LockIcon, LockOpenIcon, PlusIcon, SearchIcon, TrashIcon } from './icons';
import Popover from './Popover';
import RemoveKeyButton from './RemoveKeyButton';
import Tip from './Tip';

function Marks({ dataset }: { dataset: DatasetOption }) {
  // A listed entry carries no mark (M5-40 plan F6), but a raster file the mark of its format (A14 F9).
  if (isListed(dataset.collection)) {
    const raster = listedRasterOf(dataset.collection);
    return raster ? <Badge>{rasterMarkOf(raster)}</Badge> : null;
  }
  const maturity = maturityLabel(dataset.collection);
  const lock = lockOf(dataset.collection);
  return (
    <>
      {prototypeNote(dataset.collection) && <Badge>Prototype</Badge>}
      {lock ? <LockMark provider={lock} /> : accountOf(dataset.collection) && <Badge>Account</Badge>}
      {maturity && <Badge>{maturity}</Badge>}
    </>
  );
}

// The lock of a dataset a user unlocks with a key of their own (`adr/0034` §8.3, an exception to "no marks"), with the status of the key
// (M5-45 plan §6.2): open only for a key the provider accepted; `unchecked` (a key of M5-45 until `GET /keys` checks it) stays closed.
function LockMark({ provider }: { provider: KeyProvider }) {
  const key = useAccountStore((s) => s.keys[provider.id]);
  const { text, open, warn } = keyStatusText(provider.title, key);
  return (
    <span className={`catalogue-lock${warn ? ' warn' : ''}`} role="img" aria-label={text} data-tip={text}>
      {open ? <LockOpenIcon size={14} /> : <LockIcon size={14} />}
    </span>
  );
}

// The least width of the form of a key (px): its fields and the link stay on one line each.
const KEY_FORM_WIDTH = 260;

interface FormNote {
  text: string;
  error: boolean;
}

// "Unlock" and its small form beside the dataset (M5-45 plan §6.1): signed in, where keys can be stored, the fields of the provider's key go
// into `PUT /keys/{provider}` and are emptied at once, after an error too. They live in this form only, never in a store or the browser's
// storage. A key holds for every dataset of its provider: the status comes from the account's store.
function UnlockAction({ dataset, provider }: { dataset: DatasetOption; provider: KeyProvider }) {
  const [open, setOpen] = useState(false);
  const keyLock = useAccountStore((s) => (s.state !== 'signedIn' ? STORE_KEY_LOCK : s.profile?.keys ? null : STORE_KEY_OFF));
  const key = useAccountStore((s) => s.keys[provider.id]);
  const storeKey = useAccountStore((s) => s.storeKey);
  const [values, setValues] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<FormNote | null>(null);
  const button = useRef<HTMLButtonElement>(null);
  const status = keyStatusText(provider.title, key);
  const stored = key !== undefined && key.status !== 'none';
  const locked = keyLock !== null || busy;
  const set = (field: string, value: string) => setValues((v) => ({ ...v, [field]: value }));
  const close = () => {
    setOpen(false);
    setValues({});
    setNote(null);
  };
  const submit = async () => {
    if (locked) return;
    const sent = values;
    setValues({});
    setBusy(true);
    const answer = await storeKey(provider.id, provider.title, sent);
    setBusy(false);
    setNote(answer.ok ? { text: KEY_STORED, error: false } : { text: answer.message, error: true });
  };
  return (
    <>
      <button
        ref={button}
        type="button"
        className="btn catalogue-action"
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-label={`Unlock ${dataset.title}`}
        data-tip-level="advanced"
        data-tip={status.text}
        onClick={() => (open ? close() : setOpen(true))}
      >
        <LockIcon lead size={14} />
        Unlock
      </button>
      <Popover anchorRef={button} open={open} onClose={close} className="catalogue-key-popup" role="dialog" ariaLabel={`Key for ${provider.title}`} focusOnOpen form minWidth={KEY_FORM_WIDTH}>
        <div className="catalogue-key">
          {!stored && key?.rejected && <p className="catalogue-key-status warn">{keyRejectedText(provider.title)}</p>}
          {stored && (
            <p className={`catalogue-key-status${status.warn ? ' warn' : ''}`}>
              {status.text}
              {key.expires_on && <span className="hint"> · {expiresText(key.expires_on)}</span>}
            </p>
          )}
          {provider.fields.map((field) => {
            const label = KEY_FIELD_LABELS[field] ?? field;
            return field === 'expires_on' ? (
              <label key={field} className="catalogue-key-field">
                {label}
                <DateField
                  value={values[field] ?? ''}
                  onChange={(day) => set(field, day)}
                  label={label}
                  bounds={{ min: todayUtc(), max: null }}
                  disabled={keyLock !== null}
                  lockReason={keyLock ?? undefined}
                />
              </label>
            ) : (
              <label key={field} className="catalogue-key-field">
                {label}
                <input
                  type={field === 'secret_access_key' ? 'password' : 'text'}
                  name={field}
                  value={values[field] ?? ''}
                  readOnly={keyLock !== null}
                  aria-disabled={keyLock !== null ? 'true' : undefined}
                  autoComplete="off"
                  spellCheck={false}
                  data-tip={keyLock ?? undefined}
                  onChange={(event) => set(field, event.target.value)}
                  onKeyDown={(event) => {
                    if (event.key === 'Enter') void submit();
                  }}
                />
              </label>
            );
          })}
          <a className="catalogue-key-create" href={provider.create_key_url} target="_blank" rel="noopener noreferrer">
            Create a key at {provider.title}
          </a>
          <div className="catalogue-key-actions">
            <button
              type="button"
              className="btn catalogue-key-unlock"
              aria-disabled={locked ? 'true' : undefined}
              data-tip={keyLock ?? undefined}
              onClick={() => void submit()}
            >
              <LockIcon lead />
              Unlock
            </button>
            {stored && keyLock === null && (
              <RemoveKeyButton
                provider={provider.id}
                name={provider.title}
                onDone={(removed) => setNote(removed ? null : { text: KEY_NOT_REMOVED, error: true })}
              />
            )}
          </div>
          {note && (
            <p className={note.error ? 'error' : 'hint'} role={note.error ? 'alert' : 'status'}>
              {note.text}
            </p>
          )}
        </div>
      </Popover>
    </>
  );
}

function Links({ values }: { values: LinkText[] }) {
  return (
    <>
      {values.map((value, index) => (
        <span key={index} className="catalogue-value">
          {value.href ? (
            <a href={value.href} target="_blank" rel="noopener noreferrer">
              {value.text}
            </a>
          ) : (
            value.text
          )}
        </span>
      ))}
    </>
  );
}

// "Show on map" for a listed entry with a map image (A3), vector tiles (A4) or a raster file (A14b): its layer goes to the top of the layer manager.
function ShowOnMap({ dataset }: { dataset: DatasetOption }) {
  const showMapImage = useAppStore((s) => s.showMapImage);
  const showVectorLayer = useAppStore((s) => s.showVectorLayer);
  const showListedRaster = useAppStore((s) => s.showListedRaster);
  const wmsEnabled = useAppStore((s) => s.wmsEnabled);
  const vector = vectorOf(dataset.collection) !== null;
  const raster = listedRasterOf(dataset.collection) !== null;
  // Where WMS is off (A20) a WMS block is not shown on the map, whatever the answer of the backend holds.
  const image = mapImageOf(dataset.collection);
  if (!vector && !raster && (!image || (image.kind === WMS_KIND && !wmsEnabled))) return null;
  const tip = vector ? 'Add the vector layer to the layers' : raster ? 'Add the raster layer to the layers' : 'Add the map image to the layers';
  const show = () => {
    if (vector) void showVectorLayer(dataset.collection);
    else if (raster) void showListedRaster(dataset.collection);
    else showMapImage(dataset.collection);
  };
  return (
    <button
      type="button"
      className="btn catalogue-action"
      aria-label={`${SHOW_ON_MAP}: ${dataset.title}`}
      data-tip-level="advanced"
      data-tip={tip}
      onClick={show}
    >
      <LayersIcon lead size={14} />
      {SHOW_ON_MAP}
    </button>
  );
}

// "Add" or "Remove" of a single WMS (A12e, E3): wherever the entry is listed, in the group "WMS", in the group of its theme and in the hits (F4).
// "Remove" waits while a search with it runs, as for a dataset.
// "Add" is locked at the limit, with the reason in its tooltip (F10).
function WmsAction({ dataset }: { dataset: DatasetOption }) {
  const added = useAppStore((s) => s.wmsAdded.some((x) => x.id === dataset.id));
  const full = useAppStore((s) => s.wmsAdded.length >= MAX_WMS);
  const pickedWhileBusy = useAppStore((s) => s.wmsPickedIds.includes(dataset.id) && (s.searching || s.sceneLookupLoading));
  const add = useAppStore((s) => s.addWms);
  const remove = useAppStore((s) => s.removeWms);
  return (
    <AddOrRemove
      name={dataset.title}
      added={added}
      busy={pickedWhileBusy}
      blocked={full ? TOO_MANY_WMS : null}
      onAdd={() => add({ id: dataset.id, title: dataset.title })}
      onRemove={() => remove(dataset.id)}
    />
  );
}

// "Add", "Remove", or the link to the source of a dataset that needs an account (W0); a listed entry its source and, with a map
// image, "Show on map", with a WMS block "Add" or "Remove" as well.
function RowAction({ dataset }: { dataset: DatasetOption }) {
  const added = useAppStore((s) => s.addedDatasetIds.includes(dataset.id));
  const tickedWhileBusy = useAppStore(
    (s) => s.selectedDatasetIds.includes(dataset.id) && (s.searching || s.sceneLookupLoading),
  );
  const addDataset = useAppStore((s) => s.addDataset);
  const removeDataset = useAppStore((s) => s.removeDataset);
  const wmsEnabled = useAppStore((s) => s.wmsEnabled);
  if (isListed(dataset.collection)) {
    const page = listedSourceOf(dataset.collection);
    return (
      <>
        <ShowOnMap dataset={dataset} />
        {page && (
          <a className="btn catalogue-action" href={page} target="_blank" rel="noopener noreferrer" data-tip-level="advanced" data-tip="Open at the source">
            Source
          </a>
        )}
        {wmsEnabled && dataset.collection['earthx:display']?.kind === WMS_KIND && <WmsAction dataset={dataset} />}
      </>
    );
  }
  if (added) {
    const reason = tickedWhileBusy ? 'Wait until the search is finished' : null;
    return (
      <button
        type="button"
        className="btn catalogue-action"
        aria-disabled={reason ? true : undefined}
        aria-label={`Remove ${dataset.title}`}
        data-tip-level={reason ? undefined : 'advanced'}
        data-tip={reason ?? 'Remove from Search and area'}
        onClick={() => {
          if (!reason) removeDataset(dataset.id);
        }}
      >
        <TrashIcon lead size={14} />
        Remove
      </button>
    );
  }
  const [source] = sourceRow(dataset.collection);
  const lock = lockOf(dataset.collection);
  if (lock) {
    // "Source" stays beside "Unlock" until a dataset with a key can be added (M5-47; M5-44 plan R2 = 1).
    return (
      <>
        <UnlockAction dataset={dataset} provider={lock} />
        {source?.href && (
          <a className="btn catalogue-action" href={source.href} target="_blank" rel="noopener noreferrer" data-tip-level="advanced" data-tip="Open at the source">
            Source
          </a>
        )}
      </>
    );
  }
  if (accountOf(dataset.collection) && source?.href) {
    return (
      <a className="btn catalogue-action" href={source.href} target="_blank" rel="noopener noreferrer" data-tip-level="advanced" data-tip="Needs an account at the source">
        Source
      </a>
    );
  }
  const reason = notAddableReason(dataset);
  return (
    <button
      type="button"
      className="btn catalogue-action"
      aria-disabled={reason ? true : undefined}
      aria-label={`Add ${dataset.title}`}
      data-tip-level={reason ? undefined : 'advanced'}
      data-tip={reason ?? 'Add to Search and area'}
      onClick={() => {
        if (!reason) addDataset(dataset.id);
      }}
    >
      <PlusIcon lead size={14} />
      Add
    </button>
  );
}

// The bands of a dataset: Band | Description | Unit (M5-59). The window scrolls, not the table.
function BandTable({ bands }: { bands: BandLine[] }) {
  return (
    <table className="catalogue-bands">
      <thead>
        <tr>
          <th scope="col">Band</th>
          <th scope="col">Description</th>
          <th scope="col">Unit</th>
        </tr>
      </thead>
      <tbody>
        {bands.map((line) => (
          <tr key={line.band}>
            <th scope="row">{line.band}</th>
            <td>{line.description}</td>
            <td>{line.unit}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

// The classes of one band: Value | Class | Colour (M5-62), the colour as a swatch and its hex, the band as the heading.
function ClassTable({ band, classes }: { band: string; classes: BandClass[] }) {
  return (
    <table className="catalogue-bands catalogue-classes">
      <caption>{band}</caption>
      <thead>
        <tr>
          <th scope="col">Value</th>
          <th scope="col">Class</th>
          <th scope="col">Colour</th>
        </tr>
      </thead>
      <tbody>
        {classes.map((entry) => (
          <tr key={entry.value}>
            <th scope="row">{entry.value}</th>
            <td>{entry.name}</td>
            <td>
              <span className="class-swatch" style={{ background: entry.colour }} aria-hidden="true" />
              {entry.colour}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function Details({ dataset, onBack }: { dataset: DatasetOption; onBack: () => void }) {
  const legal = prototypeNote(dataset.collection);
  return (
    <section className="catalogue-details" aria-label={`Details of ${dataset.title}`}>
      <button type="button" className="btn catalogue-back" onClick={onBack}>
        <ArrowLeftIcon lead />
        Back
      </button>
      <h3 className="catalogue-title">
        {dataset.title}
        <Marks dataset={dataset} />
        {legal && <Tip tone="warn" text={legal} />}
      </h3>
      <dl className="catalogue-rows">
        {catalogueRows(dataset).map((row) => (
          <div key={row.label} className="catalogue-row-pair">
            <dt>
              {row.label}
              {row.tip && <Tip text={row.tip} tone={row.warn ? 'warn' : undefined} />}
            </dt>
            <dd>
              {row.bands ? <BandTable bands={row.bands} /> : <Links values={row.values} />}
              {row.classes?.map((entry) => <ClassTable key={entry.band} band={entry.band} classes={entry.classes} />)}
            </dd>
          </div>
        ))}
      </dl>
    </section>
  );
}

// Entries per page of a group.
const PAGE = 50;
// How long the search waits after the last key before it asks (ms).
const SEARCH_DELAY = 300;
// The longest text the search takes (`catalog.search.MAX_QUERY_CHARS`).
const MAX_SEARCH_CHARS = 200;

// "Add" or "Remove" of an entry of "Search and area" that is not a dataset: the tile "WMS" and a single WMS. "Remove" is locked while a search
// with it runs, "Add" where `blocked` gives a reason.
function AddOrRemove({
  name,
  added,
  busy,
  blocked = null,
  onAdd,
  onRemove,
}: {
  name: string;
  added: boolean;
  busy: boolean;
  blocked?: string | null;
  onAdd: () => void;
  onRemove: () => void;
}) {
  const reason = added ? (busy ? 'Wait until the search is finished' : null) : blocked;
  return (
    <button
      type="button"
      className="btn catalogue-action"
      aria-disabled={reason ? true : undefined}
      aria-label={`${added ? 'Remove' : 'Add'} ${name}`}
      data-tip-level={reason ? undefined : 'advanced'}
      data-tip={reason ?? (added ? 'Remove from Search and area' : 'Add to Search and area')}
      onClick={() => {
        if (reason) return;
        if (added) onRemove();
        else onAdd();
      }}
    >
      {added ? <TrashIcon lead size={14} /> : <PlusIcon lead size={14} />}
      {added ? 'Remove' : 'Add'}
    </button>
  );
}

// Why "Add" of a single WMS is locked: as many as the search takes by `ids`.
const TOO_MANY_WMS = `At most ${formatCount(MAX_WMS)} WMS in Search and area`;

// What a WMS is, in the details of the row "WMS" (A12e, F3).
const WMS_DESCRIPTION =
  'A WMS (Web Map Service) is a service that draws map images on request. These are the providers’ own maps, shown as the provider draws them: for viewing only, without processing and without download.';

// The row "WMS" (A12b F1, A12e): "Add" puts the tile back into "Search and area", "Remove" takes it out, as for a dataset; its name shows what a WMS is.
function WmsTileRow({ current, onShow }: { current: boolean; onShow: () => void }) {
  const added = useAppStore((s) => s.mapImagesAdded);
  const pickedWhileBusy = useAppStore((s) => s.mapImagesPicked && (s.searching || s.sceneLookupLoading));
  const add = useAppStore((s) => s.addMapImages);
  const remove = useAppStore((s) => s.removeMapImages);
  return (
    <li className="catalogue-entry" aria-current={current || undefined}>
      <button type="button" className="catalogue-entry-name" onClick={onShow}>
        <span className="catalogue-entry-title">{MAP_IMAGES_TITLE}</span>
      </button>
      <span className="catalogue-actions">
        <AddOrRemove name={MAP_IMAGES_TITLE} added={added} busy={pickedWhileBusy} onAdd={add} onRemove={remove} />
      </span>
    </li>
  );
}

function WmsDetails({ onBack }: { onBack: () => void }) {
  return (
    <section className="catalogue-details" aria-label={`Details of ${MAP_IMAGES_TITLE}`}>
      <button type="button" className="btn catalogue-back" onClick={onBack}>
        <ArrowLeftIcon lead />
        Back
      </button>
      <h3 className="catalogue-title">{MAP_IMAGES_TITLE}</h3>
      <dl className="catalogue-rows">
        <div className="catalogue-row-pair">
          <dt>Description</dt>
          <dd>
            <span className="catalogue-value">{WMS_DESCRIPTION}</span>
          </dd>
        </div>
      </dl>
    </section>
  );
}

// One entry of a group or of the hits: its name opens the details, at the right "Add", "Remove" or "Source".
function EntryRow({ dataset, shownId, onShow }: { dataset: DatasetOption; shownId: string | null; onShow: (d: DatasetOption) => void }) {
  return (
    <li className="catalogue-entry" aria-current={dataset.id === shownId || undefined}>
      <button type="button" className="catalogue-entry-name" onClick={() => onShow(dataset)}>
        <span className="catalogue-entry-title">{dataset.title}</span>
        <Marks dataset={dataset} />
      </button>
      <span className="catalogue-actions">
        <RowAction dataset={dataset} />
      </span>
    </li>
  );
}

interface Pages<K> {
  entries: DatasetOption[];
  next: K | null;
  matched: number | null;
  loaded: boolean;
  error: string | null;
}

// A list that loads its first page when it mounts and the next one when its end shows in the window (M5-40 plan §9).
// What a page is asked with is in `fetchPage`; a new question mounts the list anew.
function usePages<K>(fetchPage: (next: K | null) => Promise<{ collections: DatasetOption['collection'][]; next: K | null; matched?: number | null }>) {
  const [state, setState] = useState<Pages<K>>({ entries: [], next: null, matched: null, loaded: false, error: null });
  const end = useRef<HTMLLIElement | null>(null);
  const busy = useRef(false);
  const load = async (next: K | null) => {
    if (busy.current) return;
    busy.current = true;
    try {
      const page = await fetchPage(next);
      setState((s) => ({
        entries: [...(next !== null ? s.entries : []), ...datasetsFrom(page.collections)],
        next: page.next,
        matched: next !== null ? s.matched : (page.matched ?? null),
        loaded: true,
        error: null,
      }));
    } catch (e) {
      setState((s) => ({ ...s, loaded: true, error: (e as Error).message }));
    } finally {
      busy.current = false;
    }
  };
  useEffect(() => {
    void load(null);
    // The first page once per mount.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  const watch = (active: boolean) => {
    const target = end.current;
    if (!target || state.next === null || !active || typeof IntersectionObserver === 'undefined') return undefined;
    const observer = new IntersectionObserver((seen) => {
      if (seen.some((e) => e.isIntersecting)) void load(state.next);
    });
    observer.observe(target);
    return () => observer.disconnect();
  };
  return { state, end, watch };
}

// One category within the filters (M5-40 plan §9).
function Group({
  id,
  title,
  filter,
  shownId,
  onShow,
  onLoaded,
}: {
  id: string;
  title: string;
  filter: CatalogueFilter;
  shownId: string | null;
  onShow: (dataset: DatasetOption) => void;
  onLoaded: (id: string, hasEntries: boolean) => void;
}) {
  const [isOpen, setOpen] = useState(true);
  const { state, end, watch } = usePages<string>(async (token) => {
    const page = await fetchCataloguePage(id, token, PAGE, filter).catch((e: Error) => {
      if (token === null) onLoaded(id, true);
      throw e;
    });
    if (token === null) onLoaded(id, page.collections.length > 0);
    return page;
  });
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => watch(isOpen), [state.next, isOpen]);

  if (!state.loaded || (state.entries.length === 0 && !state.error)) return null;
  const count = groupCount(state);
  return (
    <section className="catalogue-group" aria-label={title}>
      <button type="button" className="catalogue-group-head" aria-expanded={isOpen} onClick={() => setOpen(!isOpen)}>
        {isOpen ? <ChevronDownIcon size={14} /> : <ChevronRightIcon size={14} />}
        <span className="catalogue-group-name">{title}</span>
        {count !== null && <span className="catalogue-group-count">{count}</span>}
      </button>
      {isOpen && (
        <ul className="catalogue-entries">
          {state.entries.map((d) => (
            <EntryRow key={d.id} dataset={d} shownId={shownId} onShow={onShow} />
          ))}
          {state.error && <li className="hint catalogue-error">Could not load: {state.error}</li>}
          {state.next !== null && <li ref={end} className="catalogue-more" aria-hidden="true" />}
        </ul>
      )}
    </section>
  );
}

// The group "WMS" (A12e, E3), above the others: the row "WMS" of the tile, then the entries with a WMS block that may be shown, a page at a time like
// every group, within the filters and the category. "Addable only" leaves it as it is (F5).
function WmsGroup({
  filter,
  category,
  shownId,
  onShow,
  current,
  onShowWms,
}: {
  filter: CatalogueFilter;
  category: string | null;
  shownId: string | null;
  onShow: (dataset: DatasetOption) => void;
  current: boolean;
  onShowWms: () => void;
}) {
  const [isOpen, setOpen] = useState(true);
  const { state, end, watch } = usePages<string>((token) => fetchWmsCataloguePage(token, PAGE, filter, category));
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => watch(isOpen), [state.next, isOpen]);
  const count = groupCount(state);
  return (
    <section className="catalogue-group" aria-label={MAP_IMAGES_TITLE}>
      <button type="button" className="catalogue-group-head" aria-expanded={isOpen} onClick={() => setOpen(!isOpen)}>
        {isOpen ? <ChevronDownIcon size={14} /> : <ChevronRightIcon size={14} />}
        <span className="catalogue-group-name">{MAP_IMAGES_TITLE}</span>
        {count !== null && <span className="catalogue-group-count">{count}</span>}
      </button>
      {isOpen && (
        <ul className="catalogue-entries">
          <WmsTileRow current={current} onShow={onShowWms} />
          {state.entries.map((d) => (
            <EntryRow key={d.id} dataset={d} shownId={shownId} onShow={onShow} />
          ))}
          {state.error && <li className="hint catalogue-error">Could not load: {state.error}</li>}
          {state.next !== null && <li ref={end} className="catalogue-more" aria-hidden="true" />}
        </ul>
      )}
    </section>
  );
}

// The hits of the search field in rank order, no groups (Otto, 16.11.2026), within the filters; more as the end shows.
function SearchHits({
  text,
  filter,
  category,
  shownId,
  onShow,
}: {
  text: string;
  filter: CatalogueFilter;
  category: string | null;
  shownId: string | null;
  onShow: (dataset: DatasetOption) => void;
}) {
  const { state, end, watch } = usePages<number>((offset) => fetchCatalogueSearch(text, offset ?? 0, filter, category));
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => watch(true), [state.next]);
  if (!state.loaded) return null;
  if (state.entries.length === 0 && !state.error) return <p className="hint">No datasets to show</p>;
  return (
    <ul className="catalogue-entries catalogue-hits" aria-label="Search results">
      {state.entries.map((d) => (
        <EntryRow key={d.id} dataset={d} shownId={shownId} onShow={onShow} />
      ))}
      {state.error && <li className="hint catalogue-error">Could not load: {state.error}</li>}
      {state.next !== null && <li ref={end} className="catalogue-more" aria-hidden="true" />}
    </ul>
  );
}

// A field of the pop-up "Filters" with its "×" to empty it (Otto, 16.11.2026); the "×" shows while there is a value.
function Clearable({ value, label, onClear, children }: { value: string; label: string; onClear: () => void; children: ReactNode }) {
  return (
    <div className="catalogue-filter-field">
      {children}
      {value !== '' && (
        <button type="button" className="icon-btn sm quiet clear-btn" aria-label={label} data-tip-level="advanced" data-tip={label} onClick={onClear}>
          <ClearIcon size={14} />
        </button>
      )}
    </div>
  );
}

// The button "Filters" in the head and its pop-up (Otto, 16.11.2026; replaces the row of H1): "Filter by search panel"
// takes AOI and period of the search panel and hides region and from/to; without an AOI there it is locked with the
// reason. The category is always there. A click beside the pop-up closes it, Esc does not (leitfaden §5).
function Filters({ searchPanel, anchor }: { searchPanel: boolean; anchor: RefObject<HTMLDivElement | null> }) {
  const filter = useAppStore((s) => s.catalogueFilter);
  const set = useAppStore((s) => s.setCatalogueFilter);
  const hasAoi = useAppStore((s) => s.aoi !== null);
  const regions = useAppStore((s) => s.catalogueRegions);
  const categories = useAppStore((s) => s.catalogueCategories);
  const loadRegions = useAppStore((s) => s.loadCatalogueRegions);
  const [open, setOpen] = useState(false);
  const button = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (open) void loadRegions();
  }, [open, loadRegions]);
  const lock = hasAoi ? null : LOCK_NEEDS_AOI;
  const count = activeFilters(filter, searchPanel);
  return (
    <>
      <button
        ref={button}
        type="button"
        className="btn catalogue-filters-btn"
        aria-haspopup="dialog"
        aria-expanded={open}
        data-tip-level="advanced"
        data-tip="Narrow the catalogue by area, region, period and category"
        onClick={() => setOpen((v) => !v)}
      >
        Filters{count > 0 && ` · ${count}`}
      </button>
      <Popover anchorRef={anchor} open={open} onClose={() => setOpen(false)} className="catalogue-filters-popup" role="dialog" ariaLabel="Filters" focusOnOpen form>
        <div className="catalogue-filters">
          <label className={`within-aoi catalogue-search-panel${lock ? ' locked' : ''}`} data-tip={lock ?? undefined}>
            <input
              type="checkbox"
              role="switch"
              checked={searchPanel}
              aria-disabled={lock ? true : undefined}
              onChange={() => {
                if (!lock) set({ bySearchPanel: !filter.bySearchPanel });
              }}
            />
            Filter by search panel
          </label>
          <Clearable value={filter.addableOnly ? 'on' : ''} label="Clear addable only" onClear={() => set({ addableOnly: false })}>
            <label className="within-aoi catalogue-addable">
              <input type="checkbox" role="switch" checked={filter.addableOnly} onChange={() => set({ addableOnly: !filter.addableOnly })} />
              Addable only
            </label>
          </Clearable>
          {!searchPanel && (
            <>
              <Clearable value={filter.region} label="Clear region" onClear={() => set({ region: '' })}>
                <select aria-label="Region" className="catalogue-region" value={filter.region} onChange={(e) => set({ region: e.target.value })}>
                  <option value="">All regions</option>
                  {(regions ?? []).map((r) => (
                    <option key={r.code} value={r.code}>
                      {r.level === 'subdivision' ? `   ${r.name}` : r.name}
                    </option>
                  ))}
                </select>
              </Clearable>
              <Clearable value={filter.from} label="Clear from date" onClear={() => set({ from: '' })}>
                <DateField value={filter.from} onChange={(from) => set({ from })} label="From date" bounds={{ min: null, max: filter.to || null }} />
              </Clearable>
              <Clearable value={filter.to} label="Clear to date" onClear={() => set({ to: '' })}>
                <DateField value={filter.to} onChange={(to) => set({ to })} label="To date" bounds={{ min: filter.from || null, max: null }} />
              </Clearable>
            </>
          )}
          <Clearable value={filter.category} label="Clear category" onClear={() => set({ category: '' })}>
            <select aria-label="Category" className="catalogue-category" value={filter.category} onChange={(e) => set({ category: e.target.value })}>
              <option value="">All categories</option>
              {withOther(categories).map((c) => (
                <option key={c.id} value={c.id}>
                  {c.title}
                </option>
              ))}
            </select>
          </Clearable>
        </div>
      </Popover>
    </>
  );
}

// The search field of the head (Otto, 16.11.2026): the Collection Search with `q`, waiting a moment after the last key.
function SearchField() {
  const stored = useAppStore((s) => s.catalogueSearch);
  const setStored = useAppStore((s) => s.setCatalogueSearch);
  const [text, setText] = useState(stored);
  useEffect(() => {
    if (text === stored) return undefined;
    const timer = window.setTimeout(() => setStored(text), SEARCH_DELAY);
    return () => window.clearTimeout(timer);
  }, [text, stored, setStored]);
  return (
    <span className="catalogue-search">
      <SearchIcon size={14} />
      <ClearableInput
        value={text}
        onChange={setText}
        onClear={() => setStored('')}
        clearLabel="Clear search"
        placeholder="Search datasets"
        aria-label="Search datasets"
        maxLength={MAX_SEARCH_CHARS}
      />
      <Tip text="Finds datasets by name, keywords and category, in English and German; typing errors are fine. The filters apply." />
    </span>
  );
}

export default function DataCatalogue() {
  const open = useAppStore((s) => s.catalogueOpen);
  const toggleCatalogue = useAppStore((s) => s.toggleCatalogue);
  const dockOpen = useAppStore((s) => s.dock !== null);
  const categories = useAppStore((s) => s.catalogueCategories);
  const fields = useAppStore((s) => s.catalogueFilter);
  const searchText = useAppStore((s) => s.catalogueSearch.trim());
  const aoi = useAppStore((s) => s.aoi);
  const panelFrom = useAppStore((s) => s.dateFrom);
  const panelTo = useAppStore((s) => s.dateTo);
  // Where WMS is off (A20) the group "WMS" and its details are not drawn.
  const wmsEnabled = useAppStore((s) => s.wmsEnabled);
  const [shown, setShown] = useState<DatasetOption | null>(null);
  // The row "WMS" shows what a WMS is in place of an entry's details (F3).
  const [wmsShown, setWmsShown] = useState(false);
  const show = (dataset: DatasetOption | null) => {
    setWmsShown(false);
    setShown(dataset);
  };
  const [loaded, setLoaded] = useState<Record<string, boolean>>({});
  const tools = useRef<HTMLDivElement>(null);
  // The status of the user's keys, asked again whenever the window opens (M5-45 plan §6.3).
  const loadKeys = useAccountStore((s) => s.loadKeys);
  useEffect(() => {
    if (open) void loadKeys();
  }, [open, loadKeys]);
  // `?dataset=` in the address (M5-25): the window opens at that dataset's details.
  const showId = useAppStore((s) => s.catalogueShowId);
  const toShow = useAppStore((s) => (showId === null ? undefined : s.datasets.find((d) => d.id === showId)));
  const showTaken = useAppStore((s) => s.catalogueShowTaken);
  useEffect(() => {
    if (showId === null) return;
    if (toShow) {
      setWmsShown(false);
      setShown(toShow);
    }
    showTaken();
  }, [showId, toShow, showTaken]);
  if (!open) return null;
  // "Filter by search panel" holds only while the search panel has an AOI; locked, region and from/to apply again.
  const searchPanel = fields.bySearchPanel && aoi !== null;
  const filter: CatalogueFilter = {
    ...(searchPanel
      ? { area: aoi, region: null, from: panelFrom || null, to: panelTo || null }
      : { area: null, region: fields.region || null, from: fields.from || null, to: fields.to || null }),
    ...(fields.addableOnly ? { fullOnly: true } : {}),
  };
  const groups = withOther(categories).filter((c) => !fields.category || c.id === fields.category);
  // A new filter mounts every list anew: their pages belong to the question they were asked with.
  const filterKey = JSON.stringify([filter, fields.category]);
  const done = groups.every((g) => loaded[`${filterKey}|${g.id}`] !== undefined);
  const none = categories.length > 0 && done && groups.every((g) => !loaded[`${filterKey}|${g.id}`]);
  return (
    <div
      id={CATALOGUE_ID}
      className={`overlay panel catalogue${dockOpen ? ' beside-dock' : ''}${shown || (wmsEnabled && wmsShown) ? ' showing-details' : ''}`}
      role="region"
      aria-label="Data catalogue"
    >
      <div className="results-head catalogue-head">
        <h2>Data catalogue</h2>
        {/* The pop-up "Filters" hangs under the whole row, as wide as search field and button together. */}
        <div ref={tools} className="catalogue-tools">
          <SearchField />
          <Filters searchPanel={searchPanel} anchor={tools} />
        </div>
        <CloseButton onClick={toggleCatalogue} />
      </div>
      <div className="catalogue-body">
        <div className="catalogue-list">
          {searchText !== '' ? (
            <SearchHits
              key={`${searchText}|${filterKey}`}
              text={searchText}
              filter={filter}
              category={fields.category || null}
              shownId={shown?.id ?? null}
              onShow={show}
            />
          ) : (
            <>
              {wmsEnabled && (
                <WmsGroup
                  key={`${filterKey}|wms`}
                  filter={filter}
                  category={fields.category || null}
                  shownId={shown?.id ?? null}
                  onShow={show}
                  current={wmsShown}
                  onShowWms={() => {
                    setShown(null);
                    setWmsShown(true);
                  }}
                />
              )}
              {categories.length === 0 && <p className="hint">Could not load the categories</p>}
              {none && <p className="hint">No datasets to show</p>}
              {categories.length > 0 &&
                groups.map((group) => (
                  <Group
                    key={`${filterKey}|${group.id}`}
                    id={group.id}
                    title={group.title}
                    filter={filter}
                    shownId={shown?.id ?? null}
                    onShow={show}
                    onLoaded={(id, hasEntries) => setLoaded((l) => ({ ...l, [`${filterKey}|${id}`]: hasEntries }))}
                  />
                ))}
            </>
          )}
        </div>
        {wmsEnabled && wmsShown ? (
          <WmsDetails onBack={() => setWmsShown(false)} />
        ) : shown ? (
          <Details dataset={shown} onBack={() => show(null)} />
        ) : (
          <p className="hint catalogue-empty">Choose a dataset to see its details</p>
        )}
      </div>
    </div>
  );
}
