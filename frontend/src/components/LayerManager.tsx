import { useEffect, useLayoutEffect, useMemo, useRef, useState, type KeyboardEvent as ReactKeyboardEvent, type RefObject } from 'react';

import { lockOf } from '../catalogue';
import { useAccountStore } from '../accountStore';
import { keyLayerNote } from '../keyedAccess';
import { NOT_KEPT_TIP } from '../layerStore';
import { flipIdOf } from '../layerFlip';
import { layerShownName } from '../layerName';
import { layerBox } from '../layerExtent';
import { EXPIRED_LAYER_TIP, LOCKED_LAYER_TIP, type MapLayer } from '../layers';
import { useLegendStore } from '../legendStore';
import { layerMarkOf } from '../mapImage';
import { VECTOR_MARK } from '../vector';
import { layerLegend, type LegendEntry } from '../mapLegend';
import { RGB, RGB_LABEL } from '../processingBands';
import { EXPIRED_PROCESS_TEXT, layerProcessBlock, NO_COPY_TEXT, PROCESS_LAYER_TEXT, useProcessingStore } from '../processingStore';
import { MIN_REMAINING_MS } from '../resultLayer';
import { useAppStore } from '../store';
import { zoomReasonOf } from '../zoomHint';
import Badge from './Badge';
import BandSelect from './BandSelect';
import EyeButton from './EyeButton';
import { ArrowDownIcon, ArrowUpDownIcon, ArrowUpIcon, ChevronDownIcon, ChevronRightIcon, CogIcon, FocusIcon, GripVerticalIcon, PencilIcon, PlusIcon } from './icons';
import InlineRename from './InlineRename';
import { RENAME_TIP } from './InspectorParts';
import RemoveLayerButton from './RemoveLayerButton';
import LayerDownload from './LayerDownload';
import LegendBody from './LegendBody';
import Tip from './Tip';
import { useRowDrag, type RowDrag } from './useRowDrag';

export const EXPIRED_LAYER_TEXT = 'Expired: results are kept for 7 days. Start the job again.';
export const TOP_TIP = 'Already at the top';
export const BOTTOM_TIP = 'Already at the bottom';
const moveTip = (direction: 'up' | 'down', blocked: boolean) => (blocked ? (direction === 'up' ? TOP_TIP : BOTTOM_TIP) : direction === 'up' ? 'Move up' : 'Move down');
export const HIDE_LAYER_TIP = 'Hide layer';
export const ZOOM_LAYER_TIP = 'Zoom to layer';
export const SHOW_LAYER_TIP = 'Show layer';
export const ADD_BAND_TIP = 'Add this band as a layer of its own';
export const FLIP_TIP = 'Flip through layers (Up and Down or the mouse wheel over the list, Esc to stop)';

// Marks a result layer "Expired" when the time comes (M4-13c-5): one timer for the
// soonest of them, set again after every change to the list. The tiler's `410` is
// the lock behind it; this stops the map asking.
function useResultExpiry(): void {
  const layers = useAppStore((s) => s.layers);
  const expire = useAppStore((s) => s.expireResultLayers);
  useEffect(() => {
    const ends = layers.flatMap((l) => (l.result && !l.result.expired ? [Date.parse(l.result.expires)] : []));
    if (ends.length === 0) return undefined;
    const wait = Math.min(...ends) - MIN_REMAINING_MS - Date.now();
    if (!(wait > 0)) {
      expire(Date.now());
      return undefined;
    }
    // A timer holds 2^31 ms (about 25 days) at most, more than a result lives.
    const timer = setTimeout(() => expire(Date.now()), Math.min(wait + 50, 2 ** 31 - 1));
    return () => clearTimeout(timer);
  }, [layers, expire]);
}

// Locks the result layers of deleted jobs for the day they can be restored, and takes them out when it is over
// (NM4-27). One timer for the soonest end; the list of deletions is read as one text, so that only a change of it
// runs the effect.
function useDeletedResults(): void {
  const deletions = useProcessingStore((s) =>
    s.jobs.flatMap((j) => (j.deletedUntil !== null ? [`${j.jobID}|${Date.parse(j.deletedUntil)}`] : [])).join(','),
  );
  const sync = useAppStore((s) => s.syncDeletedResults);
  useEffect(() => {
    const until = new Map(deletions === '' ? [] : deletions.split(',').map((entry): [string, number] => {
      const [jobID, end] = entry.split('|');
      return [jobID, Number(end)];
    }));
    sync(until, Date.now());
    const ahead = [...until.values()].filter((end) => end > Date.now());
    if (ahead.length === 0) return undefined;
    const wait = Math.min(...ahead) - Date.now();
    const timer = setTimeout(() => sync(until, Date.now()), Math.min(wait + 50, 2 ** 31 - 1));
    return () => clearTimeout(timer);
  }, [deletions, sync]);
}

// An empty place of the grid, the size of the button that is missing: the others stay where they are.
function Slot({ col }: { col: string }) {
  return <span className="lm-slot" data-col={col} aria-hidden="true" />;
}

// What a row takes from the drag (NM4-65 part 1): the class that shows where it stands in it, and the handlers of its grip.
// `grip` is null while there is only one row: there is nothing to move it past.
export interface RowDnd {
  className: string;
  grip: ReturnType<ReturnType<typeof useRowDrag>['grip']> | null;
}

// The grip at the left of a row to take the row with the mouse or a finger. The arrows stay for the keyboard, so the
// grip is no tab stop and no screen reader's business.
function Grip({ dnd }: { dnd: RowDnd }) {
  if (!dnd.grip) return <Slot col="grip" />;
  return (
    <span className="lm-grip" data-col="grip" data-tip-level="advanced" data-tip="Drag to move" aria-hidden="true" {...dnd.grip}>
      <GripVerticalIcon size={14} />
    </span>
  );
}

// One row, eleven places in a fixed order: grip, name and its pencil, then eye, opacity, up, down, process, zoom to layer, download, remove (UI-09:
// zoom to layer is new, download moved one place to the right, no place for a note: an expired result shows its note where the download would be).
export const SHOW_LEGEND_TIP = 'Show legend';
export const HIDE_LEGEND_TIP = 'Hide legend';

// The legend of a layer under its row (M5-62, Otto 24.11.2026): shown unless its button hid it, or the list folded it to stay without
// scrolling (`folded`).
interface RowLegend {
  entry: LegendEntry;
  open: boolean;
  onToggle: () => void;
}

function LayerRow({
  layer: l,
  index,
  last,
  dnd,
  flipped,
  flipping,
  legend,
}: {
  layer: MapLayer;
  index: number;
  last: boolean;
  dnd: RowDnd;
  flipped: boolean;
  flipping: boolean;
  legend: RowLegend | null;
}) {
  const rename = useAppStore((s) => s.renameLayer);
  const [renaming, setRenaming] = useState(false);
  const toggleVis = useAppStore((s) => s.toggleLayerVisible);
  const setOpacity = useAppStore((s) => s.setLayerOpacity);
  const move = useAppStore((s) => s.moveLayer);
  const zoomToLayer = useAppStore((s) => s.zoomToLayer);
  const select = useAppStore((s) => s.selectLayer);
  const flipTo = useAppStore((s) => s.flipTo);
  const datasets = useAppStore((s) => s.datasets);
  const mapZoom = useAppStore((s) => s.mapZoom);
  const processLayer = useProcessingStore((s) => s.processLayer);
  const chooseBand = useProcessingStore((s) => s.chooseResultBand);
  const addBand = useAppStore((s) => s.addBandAsLayer);
  const jobs = useProcessingStore((s) => s.jobs);
  const processBlock = layerProcessBlock(l, datasets, jobs);
  // A layer of a dataset read with the user's own key warns only while the key cannot show it (Otto, 23.12.2026): no lock in the row.
  const keyDataset = l.derived ? undefined : datasets.find((d) => d.id === l.restore.datasetId);
  const keyLock = keyDataset ? lockOf(keyDataset.collection) : null;
  const key = useAccountStore((s) => (keyLock ? s.keys[keyLock.id] : undefined));
  const keysKnown = useAccountStore((s) => s.state === 'signedOut' || (s.state === 'signedIn' && (s.keysRead || !s.profile?.keys)));
  const keyNote = keyLayerNote(keyLock, key, keysKnown);
  const locked = l.result?.deleted === true;
  // A result of several bands draws one of them (NM4-43e PR 2).
  const bands = l.result?.bands;
  const shown = l.visible && !locked;
  // What locks the band of a result: a deleted job, or an expired result.
  const bandLock = locked ? LOCKED_LAYER_TIP : l.result?.expired ? EXPIRED_LAYER_TIP : null;
  // A result that was resampled says nothing here any more: the warning came before the job (NM4-65 part 7).
  const warnings = [l.result?.expired && !locked ? EXPIRED_LAYER_TEXT : null, keyNote].filter(
    (note): note is string => note !== null,
  );
  // A layer the browser does not keep (M6-39 J10, Otto 26.12.2026): its own ⚠, or the second line of another one.
  const notKept = useAppStore((s) => s.notKeptLayers[l.id]);
  const warning = [warnings.join(' '), notKept ? NOT_KEPT_TIP[notKept] : ''].filter(Boolean).join('\n');
  // A layer that shows nothing at this zoom says why, in either step of the tooltips: nothing over the map does (Otto, 10.11.2026).
  const zoomReason = shown ? zoomReasonOf(l.overlays, mapZoom) : null;
  const zoomBox = layerBox(l);
  return (
    <li className={`layer-row${locked ? ' locked' : ''}${flipped ? ' flip' : ''}${dnd.className}`} aria-current={flipped || undefined}>
      <Grip dnd={dnd} />
      {/* Left of the eye, its tooltip always shown (Otto, 24.11.2026). */}
      {legend ? (
        <button
          type="button"
          className="icon-btn sm quiet"
          data-col="legend-toggle"
          aria-expanded={legend.open}
          aria-label={legend.open ? HIDE_LEGEND_TIP : SHOW_LEGEND_TIP}
          data-tip={legend.open ? HIDE_LEGEND_TIP : SHOW_LEGEND_TIP}
          onClick={legend.onToggle}
        >
          {legend.open ? <ChevronDownIcon size={14} /> : <ChevronRightIcon size={14} />}
        </button>
      ) : (
        <Slot col="legend-toggle" />
      )}
      <EyeButton row col="eye" shown={shown} locked={locked} tip={locked ? LOCKED_LAYER_TIP : shown ? HIDE_LAYER_TIP : SHOW_LAYER_TIP} onToggle={() => toggleVis(l.id)} />
      {renaming ? (
        <span className="lm-name lm-renaming" data-col="name" data-tip-level="advanced" data-tip="A layer needs a name: an empty one keeps the name it had">
          <InlineRename
            value={l.name}
            label="Layer name"
            maxLength={120}
            onSave={(name) => {
              rename(l.id, name);
              setRenaming(false);
            }}
            onCancel={() => setRenaming(false)}
          />
        </span>
      ) : (
        <button
          type="button"
          className="lm-name"
          data-col="name"
          data-tip-level={zoomReason ? undefined : 'advanced'}
          data-tip={[zoomReason, l.note].filter(Boolean).join(' ') || undefined}
          onClick={() => (flipping ? flipTo(l.id) : select(l.id))}
        >
          {layerShownName(l)}
          {l.derived === 'map_image' && <Badge>{layerMarkOf(l)}</Badge>}
          {l.derived === 'vector' && <Badge>{VECTOR_MARK}</Badge>}
          {l.derived === 'listed_raster' && l.listedRaster && <Badge>{l.listedRaster.mark}</Badge>}
        </button>
      )}
      {/* The place of a warning, left of the pencil (Otto, 23.12.2026): an expired result, a key that cannot show the layer, or a layer
          the browser does not keep (second line beside another); empty without one. */}
      {warning ? (
        <span className="lm-note" data-col="warn">
          <Tip text={warning} tone="warn" />
        </span>
      ) : (
        <Slot col="warn" />
      )}
      {/* The name is renamed here as in the head of the settings (Otto, 3.11.2026). */}
      <button type="button" className="icon-btn sm quiet" data-col="rename" data-tip-level="advanced" data-tip={locked ? LOCKED_LAYER_TIP : RENAME_TIP} aria-label={RENAME_TIP} disabled={locked} onClick={() => setRenaming(true)}>
        <PencilIcon size={14} />
      </button>
      <input
        type="range"
        className="lm-opacity"
        data-col="opacity"
        min={0}
        max={1}
        step={0.05}
        value={l.opacity}
        data-tip-level="advanced" data-tip={locked ? LOCKED_LAYER_TIP : `Opacity ${Math.round(l.opacity * 100)}%`}
        aria-label={`Opacity of ${l.name}`}
        disabled={locked}
        onChange={(e) => setOpacity(l.id, Number(e.target.value))}
      />
      <button type="button" className="icon-btn sm" data-col="up" data-tip-level="advanced" data-tip={moveTip('up', index === 0)} aria-label="Move up" disabled={index === 0} onClick={() => move(l.id, 'up')}>
        <ArrowUpIcon size={14} />
      </button>
      <button type="button" className="icon-btn sm" data-col="down" data-tip-level="advanced" data-tip={moveTip('down', last)} aria-label="Move down" disabled={last} onClick={() => move(l.id, 'down')}>
        <ArrowDownIcon size={14} />
      </button>
      {(l.result && processBlock === NO_COPY_TEXT) || l.derived === 'map_image' || l.derived === 'vector' || l.derived === 'listed_raster' ? (
        // Without the order of its job a result cannot be processed further, and nothing the person does brings it back: the place
        // stays empty (Otto, 31.10.2026).
        <Slot col="process" />
      ) : (
        <button
          type="button"
          className="icon-btn sm"
          data-col="process"
          disabled={processBlock !== null}
          data-tip={processBlock ?? (l.result?.expired ? EXPIRED_PROCESS_TEXT : PROCESS_LAYER_TEXT)}
          aria-label={PROCESS_LAYER_TEXT}
          onClick={() => void processLayer(l.id)}
        >
          <CogIcon size={14} />
        </button>
      )}
      {zoomBox && !(l.result?.expired && !locked) ? (
        <button
          type="button"
          className="icon-btn sm"
          data-col="zoom"
          disabled={locked}
          data-tip-level="advanced"
          data-tip={locked ? LOCKED_LAYER_TIP : ZOOM_LAYER_TIP}
          aria-label={ZOOM_LAYER_TIP}
          onClick={() => zoomToLayer(l.id)}
        >
          <FocusIcon size={14} />
        </button>
      ) : (
        <Slot col="zoom" />
      )}
      <LayerDownload layer={l} col="download" empty={<Slot col="download" />} />
      <RemoveLayerButton layer={l} className="icon-btn sm danger" col="remove" iconSize={14} />
      {bands && bands.length > 1 && (
        <BandSelect
          label="Band"
          className="lm-band"
          title={bandLock ?? 'The band of the result this layer draws'}
          value={String(l.result?.band ?? 0)}
          options={[
            ...(l.result?.colour ? [{ value: RGB, label: RGB_LABEL }] : []),
            ...bands.map((b, place) => ({ value: String(place), label: b.name || `Band ${place + 1}` })),
          ]}
          disabled={bandLock !== null}
          onChange={(place) => chooseBand(l.id, place === RGB ? RGB : Number(place))}
        />
      )}
      {/* Locked with its reason while the job is deleted and can come back; gone with an expired result (Otto, 26.10.2026). */}
      {bands && bands.length > 1 && l.result?.expired !== true && (
        <button
          type="button"
          className="icon-btn sm lm-add-band"
          disabled={locked}
          data-tip-level="advanced"
          data-tip={locked ? LOCKED_LAYER_TIP : ADD_BAND_TIP}
          aria-label={ADD_BAND_TIP}
          onClick={() => addBand(l.id)}
        >
          <PlusIcon size={14} />
        </button>
      )}
      {legend?.open && (
        <div className="lm-legend" data-col="legend">
          <LegendBody content={legend.entry.content} columns={false} />
        </div>
      )}
    </li>
  );
}

// The toggle of "Flip through layers" in the head of the manager (NM4-65 part 9): up and down arrows around a layer.
function FlipToggle() {
  const on = useAppStore((s) => s.flipThrough);
  const set = useAppStore((s) => s.setFlipThrough);
  return (
    <button type="button" className="icon-btn sm lm-flip" aria-pressed={on} data-tip={FLIP_TIP} aria-label="Flip through layers" onClick={() => set(!on)}>
      <ArrowUpDownIcon size={14} />
    </button>
  );
}

// What flipping answers to while it is on: the mouse wheel over the list steps (a native listener, so that the list does not
// scroll along), Escape ends it unless another part of the page took the key (a pop-up, a tooltip), and it ends of itself when
// fewer than two layers are left. The row that is flipped to is kept in sight.
function useFlipping(listRef: RefObject<HTMLUListElement | null>) {
  const flipping = useAppStore((s) => s.flipThrough);
  const flipId = useAppStore((s) => s.flipLayerId);
  const count = useAppStore((s) => s.layers.length);
  const step = useAppStore((s) => s.flipStep);
  const setFlip = useAppStore((s) => s.setFlipThrough);

  useEffect(() => {
    if (flipping && count < 2) setFlip(false);
  }, [flipping, count, setFlip]);

  useEffect(() => {
    if (!flipping) return undefined;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && !event.defaultPrevented) setFlip(false);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [flipping, setFlip]);

  useEffect(() => {
    const list = listRef.current;
    if (!flipping || !list) return undefined;
    let travelled = 0;
    let last = 0;
    const onWheel = (event: WheelEvent) => {
      event.preventDefault();
      // A pause starts a new turn of the wheel; a turn of about one notch (or a flick of a touchpad) is one step.
      if (event.timeStamp - last > WHEEL_PAUSE_MS) travelled = 0;
      last = event.timeStamp;
      travelled += event.deltaY;
      if (Math.abs(travelled) < WHEEL_NOTCH) return;
      step(travelled > 0 ? 1 : -1);
      travelled = 0;
    };
    list.addEventListener('wheel', onWheel, { passive: false });
    return () => list.removeEventListener('wheel', onWheel);
  }, [flipping, listRef, step]);

  useEffect(() => {
    if (flipping) listRef.current?.querySelector('.layer-row.flip')?.scrollIntoView?.({ block: 'nearest' });
  }, [flipping, flipId, listRef]);
  return flipping;
}

const WHEEL_NOTCH = 40;
const WHEEL_PAUSE_MS = 180;

// Keys in the manager while flipping. Esc ends it, the one thing Esc does besides "Cancel" in a dialog (Otto, 2.11.2026). Up and Down step,
// but not in a field, where the arrows are the field's (the opacity slider, a dropdown).
function onFlipKeys(event: ReactKeyboardEvent<HTMLElement>, step: (dir: 1 | -1) => void, end: () => void) {
  if (event.key === 'Escape' && !event.defaultPrevented && !(event.target as HTMLElement).closest('input, textarea, select, .popover, [role="menu"]')) {
    event.preventDefault();
    end();
    return;
  }
  if (event.key !== 'ArrowUp' && event.key !== 'ArrowDown') return;
  if ((event.target as HTMLElement).closest('input, select, textarea')) return;
  event.preventDefault();
  step(event.key === 'ArrowDown' ? 1 : -1);
}

// How the row at `index` stands in the drag: held, or the place it would take (a line above the row where the row held comes
// from below, under it where it comes from above).
function dndClass(drag: RowDrag | null, index: number): string {
  if (!drag) return '';
  if (index === drag.from) return ' dragging';
  if (index !== drag.over) return '';
  return drag.over > drag.from ? ' drop-below' : ' drop-above';
}

// The legends under the rows (M5-62, Otto 24.11.2026): each layer's own, shown unless its button hid it. The panel never scrolls for them:
// where the list would, they fold from the bottom up, one after the other, until it fits; the one opened last by its button folds last.
// Measured again when the layers, the buttons or the height of the window change.
function useRowLegends(layers: readonly MapLayer[], listRef: RefObject<HTMLUListElement | null>): Map<string, RowLegend> {
  const datasets = useAppStore((s) => s.datasets);
  const hidden = useLegendStore((s) => s.hidden);
  const toggle = useLegendStore((s) => s.toggleHidden);
  const [opened, setOpened] = useState<string | null>(null);
  const [height, setHeight] = useState(() => window.innerHeight);
  useEffect(() => {
    const resize = () => setHeight(window.innerHeight);
    window.addEventListener('resize', resize);
    return () => window.removeEventListener('resize', resize);
  }, []);
  const entries = useMemo(
    () => layers.flatMap((layer) => {
      const entry = layerLegend(layer, datasets);
      return entry ? [[layer.id, entry] as const] : [];
    }),
    [layers, datasets],
  );
  // Folded first: the lowest row, the one opened last at the end.
  const order = entries.map(([id]) => id).filter((id) => !hidden[id]).reverse().sort((a, b) => Number(a === opened) - Number(b === opened));
  const signature = `${order.join(',')}|${height}`;
  const [fold, setFold] = useState({ signature, count: 0 });
  const count = fold.signature === signature ? fold.count : 0;
  const folded = new Set(order.slice(0, count));
  useLayoutEffect(() => {
    const list = listRef.current;
    if (list && list.scrollHeight > list.clientHeight + 1 && count < order.length) setFold({ signature, count: count + 1 });
  }, [listRef, layers, signature, count, order.length]);
  return new Map(
    entries.map(([id, entry]) => {
      const open = !hidden[id] && !folded.has(id);
      return [
        id,
        {
          entry,
          open,
          onToggle: () => {
            // A legend the list folded is opened by its button: it folds last from now on.
            if (folded.has(id)) setOpened(id);
            else {
              toggle(id);
              if (hidden[id]) setOpened(id);
            }
          },
        },
      ];
    }),
  );
}

export default function LayerManager() {
  const layers = useAppStore((s) => s.layers);
  const moveRowTo = useAppStore((s) => s.moveRowTo);
  useResultExpiry();
  useDeletedResults();
  // The search results are not in the list: they lie over every layer (UI-13 F7, Otto 09.12.2026).
  const rows = layers.length;
  const listRef = useRef<HTMLUListElement>(null);
  const { drag, grip } = useRowDrag(listRef, (from, to) => {
    const id = layers[from]?.id;
    if (id !== undefined) moveRowTo(id, to);
  });
  const flipping = useFlipping(listRef);
  const flipId = useAppStore(flipIdOf);
  const flipStep = useAppStore((s) => s.flipStep);
  const setFlip = useAppStore((s) => s.setFlipThrough);
  const dndOf = (row: number): RowDnd => ({ className: dndClass(drag, row), grip: rows > 1 ? grip(row) : null });
  const legends = useRowLegends(layers, listRef);
  const rowOf = (l: MapLayer, i: number) => (
    <LayerRow key={l.id} layer={l} index={i} last={i === rows - 1} dnd={dndOf(i)} flipped={flipId === l.id} flipping={flipping} legend={legends.get(l.id) ?? null} />
  );

  // Docked beside the rail (UI-01 §6.9). It stays mounted when another panel is open: the timer of the
  // result layers above runs either way.
  return (
    <div className="layer-dock" role="region" aria-label="Layers" onKeyDown={flipping ? (event) => onFlipKeys(event, flipStep, () => setFlip(false)) : undefined}>
      <div className="panel dock-panel layer-manager">
        <div className="results-head">
          <h2>Layers</h2>
          <div>
            {(layers.length > 1 || flipping) && <FlipToggle />}
            <span>{layers.length}</span>
          </div>
        </div>

        {rows === 0 ? (
          <p className="hint lm-empty">
            No layers yet — select an image and “Add to layers”.
          </p>
        ) : (
          <ul className={`layer-list${drag ? ' is-dragging' : ''}`} ref={listRef}>
            {layers.map(rowOf)}
          </ul>
        )}
      </div>
    </div>
  );
}
