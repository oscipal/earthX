// The processing panel (M4-13b): an order for the current selection — the
// scenes of one pass (a mosaic when there are several, M4-12b), whole or cut to
// the AOI (M4-13c §3.2), steps from the operators the dataset allows — reviewed
// with an estimate before it starts as a job. The same steps can make one job per
// pass or per scene (M4-13c-4). Built from the schema of
// `/processing/processes/recipe?dataset=…`, nothing per dataset here. A side
// bar at the right edge, in the column of the settings bar but wider, a sheet from
// below on narrow screens (M4-13c §3.1, UI-03b). Its sections stand in one order:
// Selection, Bands, Processing steps, Output, Preview on the map, then Review and Start;
// the jobs are listed in the processing manager beside the rail, and a click
// on one shows its details here (`JobDetails.tsx`, UI-01). The first step shows
// on the map as a tile preview (M4-13c-2, `processingPreview.ts`).

import { useEffect, useLayoutEffect, useRef, useState, type ChangeEvent } from 'react';
import { useShallow } from 'zustand/react/shallow';

import { useAccountBlock, useAccountStore } from '../accountStore';
import { keyedJobReason, keyedReadsLine } from '../keyedAccess';
import { COMPUTE_TIP, computeToday } from '../accountUsage';
import { crsBlockReason, midLatitude } from '../crsUnit';
import { polygonBbox } from '../geoUtils';
import { resamplingParts } from '../resamplingWarning';
import { channelProblems, channelsAutoScaled, channelsOfRange, percentsOfChannels, samePercents, withoutChannels, type ChannelRange } from '../channels';
import { DEFAULT_PERCENT, percentOf, samePercent, type Percent, type RangeUnit } from '../percentRange';
import { formatBytes, formatMegapixels, formatUnits } from '../numberFormat';
import { totalOf } from '../processingBatch';
import {
  EMPTY_OUTPUT,
  formatDuration,
  insertName,
  isAoi,
  processBlockReason,
  type Area,
  type DataBand,
} from '../processingOrder';
import {
  furtherNote,
  MAX_PREVIEW_ASSETS,
  measuredRange,
  planPreview,
  previewRead,
  previewTitle,
  rescaleOf,
} from '../processingPreview';
import { addsBand, bandLabel, nameProblem, resultNameOf, RGB } from '../processingBands';
import { AFTER_REPROJECT } from '../normalizeMethods';
import { measuredNumbers, type MeasureNeed } from '../processingOrder';
import {
  OUTSIDE_TEXT,
  orderView,
  type PartOutcome,
  sceneCountOf,
  selectionState,
  useProcessingStore,
  type OrderView,
} from '../processingStore';
import { CONVERTED_NOTE } from '../recipeUpgrade';
import { MAX_RECIPE_BYTES } from '../recipeFile';
import { useAppStore } from '../store';
import type { StacItem } from '../types';
import { ChevronDownIcon, ChevronUpIcon, PlusIcon, UploadIcon } from './icons';
import RenderFields, { NO_COLORMAP } from './RenderFields';
import { percentOfLook } from '../displayLook';
import AutoScaleButton from './AutoScaleButton';
import ResamplingDialog from './ResamplingDialog';
import JobDetails from './JobDetails';
import ShareLink from './ShareLink';
import StepForm from './StepForm';
import Tip from './Tip';
import Badge from './Badge';
import usePreviewLoading, { LOADING_TITLE } from './usePreviewLoading';
import CloseButton from './CloseButton';

// What the server says when the output needs more memory than a job may use (`plan.py`, 413).
const isMemoryRefusal = (message: string): boolean => /\bof memory\b/u.test(message);


const PASS_NOTE = 'One job covers the scenes of one pass; the scenes of another pass need a job of their own.';
const OVERLAP_NOTE = 'Where scenes overlap, the preview may show another scene than the result: the job follows the mosaic rule of the server.';
const QUEUE_NOTE = 'Jobs run 2 at a time per source; the rest wait.';
const ESTIMATE_NOTE = 'An estimate, not a promise.';

// What "Run as" does with the scenes, behind the (i) of the selection: one job for all of them or one job each, and the scenes by name.
function runAsNote(view: OrderView, sceneCount: number): string | null {
  const scenes = view.pass?.items.map((item) => item.id).join(', ');
  if (view.runAs !== 'one') return `Every ${view.runAs} gets a job of its own with the same steps, bands and data type.${scenes ? `\nScenes: ${scenes}` : ''}`;
  if (view.pass && sceneCount > 1) return `The scenes are merged into one mosaic first; the steps run on the mosaic.\nScenes: ${scenes}`;
  return null;
}

// The expression field that has the cursor, if one has: only into that field a
// band chip inserts its name (Otto, 12.10.2026).
function focusedExpression(): HTMLTextAreaElement | null {
  const active = document.activeElement;
  return active instanceof HTMLTextAreaElement && active.dataset.bandTarget !== undefined ? active : null;
}

// A name put into an expression (`insertName`) and the cursor behind it. A controlled field moves its cursor to the end
// when its value changes, so the cursor is set after the commit; the component that calls this renders again then.
function useNameInsert() {
  const updateStep = useProcessingStore((s) => s.updateStep);
  const caret = useRef<{ field: HTMLTextAreaElement; at: number } | null>(null);
  useLayoutEffect(() => {
    const pending = caret.current;
    caret.current = null;
    if (pending?.field.isConnected) pending.field.setSelectionRange(pending.at, pending.at);
  });
  return (field: HTMLTextAreaElement, name: string) => {
    const start = field.selectionStart ?? field.value.length;
    const inserted = insertName(field.value, start, field.selectionEnd ?? start, name);
    caret.current = { field, at: inserted.caret };
    updateStep(Number(field.dataset.bandTarget), 'expression', inserted.text);
  };
}

// "Load recipe…" (M4-19d): the steps and the data type of a `recipe.json` of the user's
// own, onto the current selection. The file is read here, nothing leaves the browser.
function RecipeLoader() {
  const load = useProcessingStore((s) => s.loadRecipe);
  const [outcome, setOutcome] = useState<{ ok: boolean; message: string; converted?: boolean } | null>(null);
  const [busy, setBusy] = useState(false);

  const pick = async (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    event.target.value = '';
    if (!file) return;
    if (!file.name.toLowerCase().endsWith('.json')) return setOutcome({ ok: false, message: 'Choose a .json file.' });
    if (file.size > MAX_RECIPE_BYTES) return setOutcome({ ok: false, message: 'The file is larger than 1 MB.' });
    setBusy(true);
    setOutcome(null);
    const result = await load(await file.text());
    setBusy(false);
    setOutcome(
      result.ok
        ? { ok: true, message: ['Recipe loaded.', ...result.notes].join(' '), ...(result.converted ? { converted: true } : {}) }
        : { ok: false, message: result.reason },
    );
  };

  return (
    <div className="pp-recipe">
      <label className="btn" aria-disabled={busy || undefined} data-tip-level="advanced" data-tip="Take the steps, the output bands and the data type from a recipe.json, onto the current selection">
        <UploadIcon lead />Load recipe…
        <input type="file" accept=".json,application/json" hidden disabled={busy} onChange={(e) => void pick(e)} />
      </label>
      {outcome && (
        <p className={outcome.ok ? 'hint' : 'error'} role="status">
          {outcome.message}
          {outcome.converted && <Tip text={CONVERTED_NOTE} />}
        </p>
      )}
    </div>
  );
}

// The bands of the data, for information and as a help to write an expression (adr/0020 §14): a click puts the name into
// the expression that has the cursor, and does nothing otherwise. What the output holds is chosen at the end of the panel.
function Bands({ view, insert }: { view: OrderView; insert: (field: HTMLTextAreaElement, name: string) => void }) {
  if (!view.pass) return null;
  if (view.sources.length === 0) {
    return (
      <section className="pp-section" aria-label="Bands">
        <h3 className="pp-heading">Bands</h3>
        <p className="hint">This dataset does not list band names yet.</p>
      </section>
    );
  }
  return (
    <section className="pp-section" aria-label="Bands">
      <div className="pp-bands-head">
        <h3 className="pp-heading">Bands</h3>
        <Tip text={view.fixed?.result ? 'Bands of the result. Click one to put its name into an expression.' : 'Bands of the data. Click one to put its name into an expression.'} />
      </div>
      <div className="pp-chips">
        {view.dataBands
          .filter((band) => !band.auxiliary)
          .map((band) => (
            <button
              key={`${band.asset}/${band.name}`}
              type="button"
              className="btn seg"
              // Keep the cursor where it is: a click on a button would take the focus, and with it the field a name goes into.
              onMouseDown={(e) => e.preventDefault()}
              onClick={() => {
                const field = focusedExpression();
                if (field) insert(field, band.name);
              }}
            >
              {band.name}
              {band.unit && <span className="pp-chip-unit"> · {band.unit}</span>}
            </button>
          ))}
      </div>
    </section>
  );
}

// "Select bands to process" (adr/0020 §9, §14): the bands of the output, the results of the steps ("New") and
// the bands of the data ("Data"), a click each. Nothing is checked for the person, but the result of a step and the one
// band of a dataset that has only one.
function OutputBands({ view }: { view: OrderView }) {
  const toggle = useProcessingStore((s) => s.toggleOutput);
  const checkLonely = useProcessingStore((s) => s.checkLonely);
  const setOutput = useProcessingStore((s) => s.setOutput);
  const setDtype = useProcessingStore((s) => s.setDtype);
  // A dataset or scene with one band has it checked on opening, once: a later "None" stays.
  const lonely = view.lonely;
  const checkedOnOpening = useRef<string | null>(null);
  const checked = lonely !== null && view.output.includes(lonely);
  // Not where the steps already add a band: the results are what is in the output then.
  const results = view.fresh.length;
  useEffect(() => {
    if (lonely === null || checkedOnOpening.current === lonely) return;
    checkedOnOpening.current = lonely;
    if (!checked && results === 0) checkLonely(lonely);
  }, [lonely, checked, results, checkLonely]);

  const on = new Set(view.output);
  const data = view.dataBands.filter((band) => !band.auxiliary || on.has(band.name));
  // What "All" takes: every result and every band of the data that is no layer and no auxiliary asset.
  const everything = [...view.fresh.map((result) => result.name), ...view.selectable];
  const chip = (name: string, band?: DataBand) => (
    <button key={name} type="button" className="btn seg" aria-pressed={on.has(name)} onClick={() => toggle(name)}>
      {name}
      {band?.unit && <span className="pp-chip-unit"> · {band.unit}</span>}
    </button>
  );
  const count = view.output.length;
  return (
    <section className="pp-section" aria-label="Output">
      <div className="pp-bands-head">
        <h3 className="pp-heading">Select bands to process</h3>
        <Tip text="The bands of the result. Click a band to put it into the output or take it out." />
        <span className="hint" aria-label="Output summary">
          {count} band{count === 1 ? '' : 's'} · {view.dtype}
        </span>
      </div>
      {view.fresh.length > 0 && (
        <div className="pp-chip-row" role="group" aria-label="New bands">
          <span className="hint">New</span>
          <div className="pp-chips">{view.fresh.map((result) => chip(result.name))}</div>
        </div>
      )}
      {data.length > 0 && (
        <div className="pp-chip-row" role="group" aria-label="Bands of the data">
          <span className="hint">Data</span>
          <div className="pp-chips">{data.map((band) => chip(band.name, band))}</div>
        </div>
      )}
      {(everything.some((name) => !on.has(name)) || count > 0) && (
        <div className="pp-bands-head">
          {everything.some((name) => !on.has(name)) && (
            <button
              type="button"
              className="link-btn"
              data-tip-level="advanced" data-tip="Put every band into the output"
              onClick={() => setOutput([...everything, ...view.output.filter((name) => !everything.includes(name))])}
            >
              All
            </button>
          )}
          {count > 0 && (
            <button type="button" className="link-btn" data-tip-level="advanced" data-tip="Take every band out of the output" onClick={() => setOutput([])}>
              None
            </button>
          )}
        </div>
      )}
      <p className="pp-summary" aria-label="Data type">
        Data type: <strong>{view.dtype}</strong>
        {!view.dtypeChosen && ' (chosen automatically)'}
      </p>
      {view.dtypeAutomatic && !view.dtypeChosen && <span className="hint">{view.dtypeAutomatic.reason}</span>}
      <details className="pp-details">
        <summary>Change the data type</summary>
        <label className="vc-field pp-field">
          Data type
          <select value={view.dtypeChosen ? view.dtype : ''} onChange={(e) => setDtype(e.target.value)}>
            <option value="">Automatic{view.dtypeAutomatic ? `: ${view.dtypeAutomatic.value}` : ''}</option>
            {view.dtypeOptions.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
        </label>
      </details>
    </section>
  );
}

// The middle latitude of what the order covers: the AOI for "AOI only", else the
// scenes of the pass (M4-13c-3); `null` without either.
function areaLatitude(area: Area, aoi: GeoJSON.Geometry | null, scenes: readonly StacItem[]): number | null {
  if (area === 'aoi') {
    const box = aoi ? polygonBbox(aoi) : null;
    return box ? midLatitude([box]) : null;
  }
  return midLatitude(scenes.flatMap((scene) => (scene.bbox ? [scene.bbox] : [])));
}

// "Whole scene" or "AOI only" (M4-13c §3.2, K1, K4).
function AreaChoice({ view, hasAoi }: { view: OrderView; hasAoi: boolean }) {
  const area = useProcessingStore((s) => s.area);
  const setArea = useProcessingStore((s) => s.setArea);
  // On a result "Whole scene" is the result's own area, and "AOI only" another AOI inside it (NM4-05b).
  const result = view.fixed?.result != null;
  // The view of the search cut to the AOI has no whole scene, and with "AOI only" alone there is nothing to choose: no "Area" at all, the
  // job takes the AOI (UI-13, Otto 09.12. and 10.12.2026; hidden, not locked, Leitfaden §4). A crop pinned as a layer keeps the choice.
  const viewCrop = useAppStore((s) => s.focusMode && s.cropToAoi && !s.viewOfLayer);
  const crop = viewCrop && view.fixed != null && view.fixed.result === null && view.fixed.aoi !== null;
  if (crop) return null;
  return (
    <div className="pp-area">
      <div className="pp-toggle" role="group" aria-label="Area">
        <span className="hint">Area:</span>
        <button
          type="button"
          className="btn seg"
          aria-pressed={area === 'scene'}
          data-tip-level="advanced" data-tip={result ? 'Process the area of the result' : 'Process the whole scenes; no AOI is sent'}
          onClick={() => setArea('scene')}
        >
          Whole scene
        </button>
        <button
          type="button"
          className="btn seg"
          aria-pressed={area === 'aoi'}
          disabled={!hasAoi}
          data-tip-level="advanced" data-tip={hasAoi ? (result ? 'Process only the AOI, cut to the area of the result' : 'Process only the AOI') : 'Draw an AOI first'}
          onClick={() => setArea('aoi')}
        >
          AOI only
        </button>
      </div>
      {area === 'scene' ? null : !hasAoi ? (
        <p className="error">Draw an AOI first, or choose “Whole scene”.</p>
      ) : (
        view.outside && <p className="error">{OUTSIDE_TEXT}</p>
      )}
    </div>
  );
}

// "Run as": one job, or one per pass or scene (M4-13c-4). Only offered where it
// makes a choice; a choice over the limit is greyed out with the reason.
function RunAsChoice({ view }: { view: OrderView }) {
  // A crop that is one object has no "Run as", only its passes (NM4-06).
  const label = view.fixed ? 'Passes' : 'Run as';
  const setRunAs = useProcessingStore((s) => s.setRunAs);
  if (view.runChoices.length < 2) return null;
  const limits = [...new Set(view.runChoices.flatMap((choice) => (choice.disabled ? [choice.disabled] : [])))];
  return (
    <>
      <div className="pp-toggle" role="group" aria-label={label}>
        <span className="hint">{label}:</span>
        {view.runChoices.map((choice) => (
          <button
            key={choice.value}
            type="button"
            className="btn seg"
            aria-pressed={view.runAs === choice.value}
            disabled={choice.disabled !== null}
            data-tip={choice.disabled ?? undefined}
            onClick={() => setRunAs(choice.value)}
          >
            {choice.label}
          </button>
        ))}
      </div>
      {limits.map((limit) => (
        <p key={limit} className="hint">
          {limit}.
        </p>
      ))}
    </>
  );
}

// The review of a batch: the sum over the jobs the server took, and a line for each it refused.
function BatchEstimate({ parts }: { parts: readonly PartOutcome[] }) {
  const taken = parts.flatMap((part) => (part.doc ? [part.doc] : []));
  const refused = parts.filter((part) => part.refusal);
  const skipped = [...new Set(taken.flatMap((doc) => doc.skippedItems))];
  const total = totalOf(taken);
  return (
    <div className="pp-estimate" aria-label="Estimate">
      {taken.length > 0 && (
        <>
          <p>
            {total.jobs} job{total.jobs === 1 ? '' : 's'} · about {formatMegapixels(total.outputPixels)},{' '}
            {formatBytes(total.size)}, {formatUnits(total.units)} in total <Tip text={`${QUEUE_NOTE} ${ESTIMATE_NOTE}`} />
          </p>
          {total.duration && <p>{formatDuration(total.duration)} of work</p>}
        </>
      )}
      {skipped.length > 0 && <p className="hint warn">Left out (the AOI misses them): {skipped.join(', ')}</p>}
      {refused.map((part) => (
        <p key={part.unit.key} className="error" role="alert" data-tip-level="advanced" data-tip={part.refusal!.reason}>
          {part.unit.label}: {part.refusal!.message}
        </p>
      ))}
    </div>
  );
}

// "Preview on the map" (M4-13c-2): the longest start of the steps that runs as tiles, with the range and
// colormap by hand (F3 (1)), and the preview as a layer of its own.
function PreviewSection({ view }: { view: OrderView }) {
  const steps = useProcessingStore((s) => s.steps);
  const preview = useProcessingStore((s) => s.preview);
  const previewNote = useProcessingStore((s) => s.previewNote);
  const rangeDraft = useProcessingStore((s) => s.rangeDraft);
  const setRangeDraft = useProcessingStore((s) => s.setRangeDraft);
  const applyRange = useProcessingStore((s) => s.applyRange);
  const pinPreview = useProcessingStore((s) => s.pinPreview);
  const rangeByHand = useProcessingStore((s) => s.rangeByHand);
  const rangeNote = useProcessingStore((s) => s.rangeNote);
  const measure = useProcessingStore((s) => s.measure);
  const autoStretch = useProcessingStore((s) => s.autoStretch);
  const shown = useProcessingStore((s) => s.shown);
  const setShown = useProcessingStore((s) => s.setShown);
  // "vmin"/"vmax" as values or as percentiles (NM4-65 part 4): in percentiles the fields hold what was typed.
  const range = useProcessingStore((s) => s.range);
  const applyRangePercent = useProcessingStore((s) => s.applyRangePercent);
  const applyRangeChannels = useProcessingStore((s) => s.applyRangeChannels);
  const [rangeUnit, setRangeUnit] = useState<RangeUnit>(() => (rangeByHand && range.percent ? 'percent' : 'value'));
  const [typed, setTyped] = useState<Percent>(() => range.percent ?? DEFAULT_PERCENT);
  const [percentProblem, setPercentProblem] = useState<string | null>(null);
  const percentMode = rangeUnit === 'percent';
  const typedPair = percentMode ? percentOf(typed) : null;
  // Applied already: the percentiles typed are the ones of the range in force, and the colormap chosen is the one drawn. A change of
  // the colormap alone is something to apply (Otto, 01.11.2026).
  const percentApplied = percentMode && typedPair !== null && rangeByHand && samePercent(typedPair, range.percent) && rangeDraft.colormap === range.colormap;
  const loading = usePreviewLoading();
  const plan = planPreview(steps, view.info, measuredNumbers(steps, view.built));
  // The band the map shows, and what it reads for it (adr/0020 §10): the limit of the tile is that of these assets.
  const read =
    plan.state === 'ready'
      ? previewRead({
          output: view.output,
          dataNames: view.dataNames,
          sources: view.sources,
          maskAsset: view.maskAsset?.asset ?? null,
          all: view.assets,
          steps: plan.steps.map(({ step }) => step),
          pick: shown,
          trueColor: view.trueColor,
        })
      : null;
  const sceneCount = view.pass?.items.length ?? 0;
  // The colour picture has a range and a unit for each channel (UI-04 part 5), the pair "Apply" has to measure being each one's own.
  const colour = read?.band === RGB;
  const singlePercent = percentMode && !colour;
  // How the registry of the operator says the band shown is drawn (M5-10): what "Auto-scale" in percentiles takes.
  const look = useProcessingStore((s) => s.preview?.look ?? null);
  const channelValues = channelsOfRange(rangeDraft);
  const colourPercent = colour && channelValues.some((channel) => channel.percent);
  // A channel that cannot be drawn locks "Apply" with its reason, and its fields are marked.
  const problems = colour ? channelProblems(channelValues) : [];
  const blocked = problems.find((reason) => reason !== null) ?? null;
  const valueRange = rescaleOf(colour ? { ...rangeDraft, channels: channelValues } : withoutChannels(rangeDraft));
  const editChannels = (channels: ChannelRange[]) => {
    setRangeDraft({ channels, vmin: channels[0].vmin, vmax: channels[0].vmax, percent: undefined });
    setPercentProblem(null);
  };
  const channels = colour
    ? {
        values: channelValues,
        onChange: (channel: number, end: 'vmin' | 'vmax', text: string) => editChannels(channelValues.map((range, index) => (index === channel ? { ...range, [end]: text } : range))),
        onPercent: (channel: number, end: 'low' | 'high', text: string) =>
          editChannels(channelValues.map((range, index) => (index === channel ? { ...range, percent: { ...(range.percent ?? DEFAULT_PERCENT), [end]: text } } : range))),
        problems,
        onUnit: (channel: number, next: RangeUnit) =>
          editChannels(
            channelValues.map((range, index) => {
              if (index !== channel) return range;
              const { percent, ...values } = range;
              return next === 'percent' ? { ...values, percent: percent ?? { ...DEFAULT_PERCENT } } : values;
            }),
          ),
      }
    : undefined;
  const appliedChannels = colourPercent && rangeByHand && rangeDraft.colormap === range.colormap && samePercents(percentsOfChannels(channelValues), percentsOfChannels(channelsOfRange(range)));
  return (
    <section className="pp-section" aria-label="Preview on the map">
      <h3 className="pp-heading">
        Preview on the map{' '}
        {sceneCount > 1 && <Tip text={OVERLAP_NOTE} />}{' '}
        {preview && <Badge tip={previewTitle(preview, measure)}>Preview</Badge>}
        {loading && (
          <Badge loading tip={LOADING_TITLE}>
            Loading…
          </Badge>
        )}
      </h3>
      {plan.state === 'off' ? (
        plan.reason && <p className="hint">{plan.reason}</p>
      ) : (
        <>
          <div className="pp-range" role="group" aria-label="Range and colormap">
            <RenderFields
              scale
              band={
                read && read.choices.length > 1 && read.band !== null
                  ? {
                      className: 'pp-show',
                      title: 'The band the map shows',
                      value: read.band,
                      options: read.choices.map((name) => ({ value: name, label: bandLabel(name) })),
                      onChange: setShown,
                    }
                  : undefined
              }
              vmin={percentMode ? { value: typed.low, onChange: (low) => { setTyped((t) => ({ ...t, low })); setPercentProblem(null); } } : { value: rangeDraft.vmin, onChange: (vmin) => setRangeDraft({ vmin }) }}
              channels={channels}
              unit={colour ? undefined : {
                value: rangeUnit,
                onChange: (next) => {
                  setRangeUnit(next);
                  setPercentProblem(null);
                  // Back in values the draft is no percentiles any more: it keeps the values they gave.
                  if (next === 'value' && rangeDraft.percent) setRangeDraft({ percent: undefined });
                },
              }}
              vmax={{
                value: percentMode ? typed.high : rangeDraft.vmax,
                onChange: (vmax) => (percentMode ? (setTyped((t) => ({ ...t, high: vmax })), setPercentProblem(null)) : setRangeDraft({ vmax })),
              }}
              colormap={read?.band === RGB ? { fixed: NO_COLORMAP, title: 'True colour: three bands, no colormap' } : { value: rangeDraft.colormap, onChange: (colormap) => setRangeDraft({ colormap }) }}
            />
            <div className="pp-buttons">
              {/* The one "Auto-scale" of the settings of a picture (`AutoScaleButton`), always to be pressed: where the measured range is
                  drawn already it measures again (Otto, 11.11.2026: it was locked without a reason from the first preview on). */}
              <AutoScaleButton
                title={colourPercent || singlePercent ? 'Put the usual stretch in the fields: the 2nd to the 98th percentile' : 'Use the measured range (the 2nd to 98th percentile, or −1 to 1 for an index); with AOI only, measured over the AOI'}
                onClick={() => {
                  if (colourPercent) editChannels(channelsAutoScaled(channelValues, measuredRange(measure)));
                  else if (singlePercent && look?.scale !== 'fixed') setTyped(percentOfLook(look));
                  else {
                    // A fixed range (an aspect) is values, not percentiles.
                    setRangeUnit('value');
                    autoStretch();
                  }
                }}
              />
              <button
                type="button"
                className="btn primary vc-apply"
                disabled={blocked !== null || (colourPercent ? appliedChannels : singlePercent ? percentApplied : 'problem' in valueRange)}
                data-tip={blocked ?? undefined}
                onClick={() => (colourPercent ? void applyRangeChannels(channelValues).then(setPercentProblem) : singlePercent ? void applyRangePercent(typed).then(setPercentProblem) : applyRange())}
              >
                Apply
              </button>
            </div>
          </div>
          {!singlePercent && !colour && 'problem' in valueRange && <p className="error">{valueRange.problem}</p>}
          {(singlePercent || colourPercent) && percentProblem && <p className="error">{percentProblem}</p>}
          {rangeNote && <p className="hint">{rangeNote}</p>}
          {read?.assets.length === 0 && <p className="hint">Choose a band for the output to see the preview.</p>}
          {read && read.assets.length > MAX_PREVIEW_ASSETS && (
            <p className="hint">No preview: the map takes at most {MAX_PREVIEW_ASSETS} bands.</p>
          )}
          {!view.pass && <p className="hint">Choose a pass to see the preview.</p>}
          {plan.further && <p className="hint">{furtherNote(plan)}</p>}
          {previewNote && <p className="hint">{previewNote}</p>}
          <div className="vc-actions">
            <button
              type="button"
              className="btn"
              disabled={!preview}
              data-tip-level="advanced" data-tip="Add this preview to the layers"
              onClick={() => pinPreview()}
            >
              <PlusIcon lead />Add preview to layers
            </button>
          </div>
        </>
      )}
    </section>
  );
}

// The layer of a mask is part of the order without the user picking it (M4-18c); the review says so,
// or says that the scene has none.
function MaskLayerNote({ view }: { view: OrderView }) {
  const mask = view.maskAsset;
  if (!mask || !view.pass) return null;
  return mask.inOrder ? (
    view.output.includes(view.maskLayer?.band ?? mask.asset) ? null : <p className="hint">The order also reads the mask layer {mask.asset}; it is not in the result.</p>
  ) : (
    <p className="error">The scenes have no mask layer {mask.asset}: the job cannot hide anything.</p>
  );
}

// K2: a whole scene over the cap of one job (`413`) — try the AOI instead.
function TooLarge({ hasAoi }: { hasAoi: boolean }) {
  const setArea = useProcessingStore((s) => s.setArea);
  return (
    <p className="hint warn">
      The whole scene is too large for one job.{' '}
      {hasAoi ? (
        <>
          Try “AOI only”.{' '}
          <button type="button" className="link-btn" onClick={() => setArea('aoi')}>
            Use AOI only
          </button>
        </>
      ) : (
        'Draw an AOI to process a part of the scene.'
      )}
    </p>
  );
}

// Asks the questions the preview of the statistical Normalize steps needs answered (NM4-11b, NM4-71): when the method is chosen and
// whenever the steps before, the AOI, the scenes or the bands change. The answers come into the store, which holds each once.
function AskMeasures({ needs }: { needs: readonly MeasureNeed[] }) {
  const ensure = useProcessingStore((s) => s.ensureMeasures);
  const measures = useProcessingStore((s) => s.measures);
  useEffect(() => {
    ensure(needs);
  }, [needs, measures, ensure]);
  return null;
}

export default function ProcessingPanel() {
  const open = useProcessingStore((s) => s.open);
  const close = useProcessingStore((s) => s.closeProcessing);
  const app = useAppStore(useShallow(selectionState));
  const p = useProcessingStore();
  // Narrow screens only: the sheet from below folds down to its head.
  const [folded, setFolded] = useState(false);
  const insert = useNameInsert();
  // M6-18 §2.4: signed out, or with an address not confirmed yet, a job waits for the account.
  const runBlock = useAccountBlock('run');
  // The quota of the account beside the estimate (M6-18 §2.6); none without accounts or for an operator.
  const usage = useAccountStore((s) => (s.state === 'signedIn' ? (s.profile?.usage ?? null) : null));
  // The counts beside the estimate are asked afresh when the panel opens, at most every half minute (`refreshOnFocus`).
  useEffect(() => {
    if (open && useAccountStore.getState().state === 'signedIn') useAccountStore.getState().refreshOnFocus();
  }, [open]);
  // M5-48 J3 = 1: a job on data read with the user's own key wants a key its provider confirmed. Without one the panel still shows
  // the order (a permalink of such an order opens it so, J19 = 1), and "Review" and "Start job" are locked with the reason; the
  // statuses are read here so that the lock follows the key while the panel is open.
  useAccountStore((s) => s.keys);
  const keyedBlock = keyedJobReason(app.datasets.find((d) => d.id === app.datasetId)?.collection);
  const block = runBlock ?? keyedBlock;
  if (!open) return null;
  if (p.detailJobID) return <JobDetails />;

  const dataset = app.datasets.find((d) => d.id === app.datasetId);
  // The same rule as the button in the ViewBar: scenes picked by hand.
  // The keyed lock is no reason to hide the order: it locks "Review" and "Start job" below (M5-48 J19 = 1).
  const blockReason = processBlockReason(dataset, sceneCountOf(app, p));
  const reason = blockReason === keyedBlock ? null : blockReason;
  const description = app.datasetId ? p.descriptions[app.datasetId] : undefined;
  const view = orderView(app, p);
  const info = view.info;
  const built = view.built;
  const hasAoi = isAoi(app.aoi);
  const batch = view.runAs !== 'one' && p.batch && p.batch.key === view.key ? p.batch.parts : null;
  const estimate = view.runAs === 'one' && p.estimate && p.estimate.key === view.key ? p.estimate.doc : null;
  const keyedReads = estimate ? keyedReadsLine(dataset?.collection, estimate.estimate.inputBytes) : null;
  const taken = batch ? batch.filter((part) => part.doc).length : 0;
  const startRefusals = p.batchStartRefusals?.key === view.key ? p.batchStartRefusals.refusals : [];
  const startLabel = p.starting
    ? 'Starting…'
    : view.runAs === 'one'
      ? 'Start job'
      : `Start ${batch && taken < view.parts.length ? `${taken} of ${view.parts.length}` : view.parts.length} jobs`;
  const startReady = view.runAs === 'one' ? !!estimate : taken > 0;
  // Bands that are brought to a common grid ask for a confirmation when the review is there (NM4-65 part 7, Otto, 1.11.2026:
  // "wenn ich auf review drücke"): "Continue" keeps the review, "Cancel" drops it.
  const resampling = resamplingParts(estimate, batch);
  const askResampling = resampling.length > 0 && view.key !== null && p.resamplingAsking === view.key;
  const showErrors = p.reviewAsked;
  const sceneCount = view.pass?.items.length ?? 0;
  // A refusal belongs to the order it refused; a changed draft hides it.
  const refusals = [p.reviewError, p.startError].filter((r) => r !== null && r.key === view.key);
  const refusalAt = (index: number) => refusals.find((r) => r!.step === index)?.message ?? null;
  // The server's estimate said the output needs more memory than a job may use (adr/0020 §7): the start stays shut and
  // the reason is the tooltip of the button, not a line of the panel.
  const memory = refusals.find((r) => r!.step === null && r!.status === 413 && isMemoryRefusal(r!.message))?.message ?? null;
  const orderRefusals = refusals.filter((r) => r!.step === null && r!.message !== memory);
  const tooLarge =
    view.area === 'scene' &&
    (refusals.some((r) => r!.status === 413 && r!.message !== memory) ||
      (batch?.some((part) => part.refusal?.status === 413 && !isMemoryRefusal(part.refusal.message)) ?? false));
  const startTitle =
    view.output.length === 0
      ? EMPTY_OUTPUT
      : memory
        ? memory
        : startReady
          ? view.runAs === 'one'
            ? 'Start this order as a job'
            : 'Start the jobs the server took'
          : batch
            ? 'The server refused every job'
            : 'Review the order first';
  // A target CRS the server turned away holds the review back (M4-13c-3).
  const crsBlock = crsBlockReason(p.steps, p.crs);
  const latitude = areaLatitude(view.area, view.aoi, view.pass?.items ?? []);

  return (
    <div className={`panel processing-panel${folded ? ' folded' : ''}`} role="dialog" aria-label="Processing">
      {!reason && info && <AskMeasures needs={view.needs} />}
      <div className="pp-head">
        <button
          type="button"
          className="pp-grip"
          aria-expanded={!folded}
          aria-label={folded ? 'Show the panel' : 'Fold the panel down'}
          data-tip-level="advanced" data-tip={folded ? 'Show the panel' : 'Fold the panel down'}
          onClick={() => setFolded(!folded)}
        >
          {folded ? <ChevronUpIcon /> : <ChevronDownIcon />}
        </button>
        <div className="pp-title-row">
          <h2 className="pp-title">Processing</h2>
          <CloseButton onClick={close} />
        </div>
      </div>

      <div className="pp-body">
        {reason ? (
          <p className="hint">{reason}</p>
        ) : (
          <>
            <section className="pp-section" aria-label="Selection">
              <h3 className="pp-heading">Selection</h3>
              <p className="pp-summary">
                {[
                  dataset?.title ?? app.datasetId,
                  view.pass?.label,
                  view.pass && (sceneCount === 1 ? view.pass.items[0].id : `${sceneCount} scenes`),
                ]
                  .filter(Boolean)
                  .join(' · ')}
                {runAsNote(view, sceneCount) && <Tip text={runAsNote(view, sceneCount)!} />}
              </p>
              {/* A crop has its own AOI to take, the map's AOI or none is no matter (NM4-06). */}
              <AreaChoice view={view} hasAoi={hasAoi || (view.fixed != null && view.fixed.result === null)} />
              <RunAsChoice view={view} />
              {view.area === 'aoi' && view.aoi !== null && view.candidates.length === 0 && (
                <p className="error">No selected scene meets the AOI.</p>
              )}
              {view.runAs === 'one' && view.passes.length > 1 && (
                <>
                  <label className="vc-field pp-field">
                    <span className="pp-label">
                      Pass
                      <Tip tone="warn" text={PASS_NOTE} />
                    </span>
                    <select value={view.pass?.key ?? ''} onChange={(e) => p.choosePass(e.target.value)}>
                      <option value="" disabled>
                        — choose one pass —
                      </option>
                      {view.passes.map((c) => (
                        <option key={c.key} value={c.key}>
                          {c.label} ({c.items.length} scene{c.items.length === 1 ? '' : 's'})
                        </option>
                      ))}
                    </select>
                  </label>
                </>
              )}
              <RecipeLoader />
            </section>

            {description?.state === 'loading' && <p className="hint">Loading the operators…</p>}
            {description?.state === 'error' && (
              <p className="error">
                The operators could not be loaded: {description.message}{' '}
                <button
                  type="button"
                  className="link-btn"
                  onClick={() => app.datasetId && p.ensureDescription(app.datasetId)}
                >
                  Retry
                </button>
              </p>
            )}

            {info && (
              <>
                <Bands view={view} insert={insert} />

                <section className="pp-section" aria-label="Processing steps">
                  <h3 className="pp-heading">Processing steps</h3>
                  {p.steps.length > view.locked && (
                    <ol className="pp-steps">
                      {p.steps.map((step, index) => {
                        // The steps of a result stand first in the order and are not shown (adr/0019, Nachtrag NM4-05b).
                        if (index < view.locked) return null;
                        const operator = info.operators.find((o) => o.op === step.op && o.opVersion === step.opVersion);
                        const problem = built?.stepProblems[index];
                        // The results of the steps before this one: the bands this step may name besides those of the data.
                        const earlier = view.results
                          .slice(0, p.steps.slice(0, index).filter(addsBand).length)
                          .map((r) => r.name)
                          .filter((name) => !view.hidden.includes(name));
                        return (
                          <StepForm
                            key={step.key}
                            index={index - view.locked}
                            count={p.steps.length - view.locked}
                            stepKey={step.key}
                            operator={operator}
                            values={step.values}
                            errors={problem?.errors ?? {}}
                            unsupported={problem?.unsupported}
                            showErrors={showErrors}
                            refusal={refusalAt(index)}
                            latitude={latitude}
                            maskLayer={view.maskLayer}
                            earlier={earlier}
                            dataBands={view.selectable}
                            units={Object.fromEntries(view.dataBands.flatMap((b) => (b.unit ? [[b.name, b.unit]] : [])))}
                            measure={view.measures[index]}
                            statisticsLock={p.steps.slice(0, index).some((earlier) => earlier.op === 'reproject') ? AFTER_REPROJECT : null}
                            onRetryMeasure={p.retryMeasures}
                            checkName={(name) =>
                              nameProblem(
                                name,
                                p.steps.filter((other) => other.key !== step.key && addsBand(other)).map(resultNameOf),
                                view.dataNames,
                              )
                            }
                            onRename={(name) => p.renameResult(step.key, name)}
                            onNameProblem={(reason) => p.setNameProblem(step.key, reason)}
                            // As the chips above: into the expression that has the cursor, nowhere otherwise.
                            onInsert={(name) => {
                              const field = focusedExpression();
                              if (field) insert(field, name);
                            }}
                            onChange={(name, value) => p.updateStep(step.key, name, value)}
                            onMove={(direction) => p.moveStep(step.key, direction)}
                            onRemove={() => p.removeStep(step.key)}
                          />
                        );
                      })}
                    </ol>
                  )}
                  <div className="pp-add" role="group" aria-label="Add step">
                    <span className="hint">Add step:</span>
                    {info.operators.length === 0 && <span className="hint">No operator runs on this dataset.</span>}
                    {info.operators.filter((operator) => !(operator.op === 'mask' && view.maskHidden)).map((operator) => {
                      const full = p.steps.length >= info.maxSteps;
                      const why = !operator.form.supported
                        ? operator.form.reason
                        : full
                          ? `At most ${info.maxSteps} steps`
                          : (view.nameBlock ?? operator.description ?? operator.title);
                      return (
                        <button
                          key={`${operator.op}/${operator.opVersion}`}
                          type="button"
                          className="btn pp-add-btn"
                          disabled={!operator.form.supported || full || !!view.nameBlock}
                          data-tip-level="advanced" data-tip={why}
                          onClick={() => p.addStep(operator.op, operator.opVersion)}
                        >
                          <PlusIcon lead />{operator.title}
                        </button>
                      );
                    })}
                  </div>
                  {info.operators.map((o) =>
                    o.form.supported ? null : (
                      <p key={`${o.op}/${o.opVersion}`} className="hint">
                        {o.title}: {o.form.reason}
                      </p>
                    ),
                  )}
                </section>

                <OutputBands view={view} />

                <PreviewSection view={view} />
              </>
            )}
          </>
        )}
      </div>

      {!reason && info && (
        <section className="pp-foot" aria-label="Review">
          {showErrors && built && built.problems.length > 0 && (
            <p className="error">{built.problems.join(' ')}</p>
          )}
          {view.maskAsset && <MaskLayerNote view={view} />}
          <div className="vc-actions">
            <button
              type="button"
              className="btn"
              disabled={p.reviewing || p.starting || !!crsBlock || !!view.nameBlock}
              aria-disabled={block ? true : undefined}
              data-tip-level="advanced" data-tip={crsBlock ?? view.nameBlock ?? block ?? 'Ask the server what this job is expected to cost'}
              onClick={() => !block && void p.reviewOrder()}
            >
              {p.reviewing ? 'Reviewing…' : 'Review'}
            </button>
            <button
              type="button"
              className="btn primary"
              disabled={!startReady || p.starting || !!crsBlock || !!view.nameBlock}
              aria-disabled={block ? true : undefined}
              data-tip-level="advanced" data-tip={crsBlock ?? view.nameBlock ?? block ?? startTitle}
              onClick={() => !block && void p.startJob()}
            >
              {startLabel}
            </button>
          </div>
          {keyedBlock && <p className="hint warn">{keyedBlock}</p>}
          {estimate && (
            <div className="pp-estimate" aria-label="Estimate">
              <p>
                about {formatMegapixels(estimate.estimate.outputPixels)}, {formatBytes(estimate.estimate.size)},{' '}
                {formatDuration(estimate.estimate.duration)}, {formatUnits(estimate.estimate.units)} <Tip text={ESTIMATE_NOTE} />
              </p>
              {keyedReads && <p className="hint">{keyedReads}</p>}
              {estimate.skippedItems.length > 0 && (
                <p className="hint warn">Left out (the AOI misses them): {estimate.skippedItems.join(', ')}</p>
              )}
            </div>
          )}
          {batch && <BatchEstimate parts={batch} />}
          {usage && (
            <p className="hint pp-usage" aria-label="Compute used">
              {computeToday(usage)} <Tip text={COMPUTE_TIP} />
            </p>
          )}
          {startRefusals.map((refusal) => (
            <p key={refusal.label} className="error" role="alert">
              {refusal.label}: {refusal.message}
            </p>
          ))}
          {orderRefusals.map((refusal, index) => (
            <p key={index} className="error" role="alert" data-tip-level="advanced" data-tip={refusal!.reason}>
              {refusal!.message}
            </p>
          ))}
          {tooLarge && <TooLarge hasAoi={hasAoi} />}
          <ShareLink view={view} />
          {askResampling && <ResamplingDialog parts={resampling} onCancel={p.declineResampling} onContinue={p.confirmResampling} />}
        </section>
      )}
    </div>
  );
}
