import { aoiNotes, measuresAoi, SKIPPED_TIP } from '../aoiFilter';
import { maturityLabel, quicklookAsset } from '../datasets';
import { formatCount } from '../numberFormat';
import { groupIsProvisional, isProvisional, PROVISIONAL_TIP } from '../provisional';
import type { ResultSection } from '../sections';
import { hasResultsPanel, totalItems } from '../sections';
import { useEffect, useRef } from 'react';
import { useAppStore } from '../store';
import type { StacItem, TimeStepGroup } from '../types';
import { hasMapImagesResults, mapImagesCountText, MAP_IMAGES_SECTION_ID, MAP_IMAGES_TITLE } from '../mapImageHits';
import ClearResults from './ClearResults';
import CopyButton from './CopyButton';
import DatasetSelect from './DatasetSelect';
import { ChevronDownIcon, ChevronRightIcon } from './icons';
import ResultsEye from './ResultsEye';
import MapImagesList from './MapImagesList';
import Tip from './Tip';

function timeOf(properties: Record<string, unknown>): string {
  const dt = properties['datetime'];
  if (typeof dt !== 'string') return '';
  const d = new Date(dt);
  return Number.isNaN(d.getTime()) ? '' : d.toISOString().slice(11, 19) + 'Z';
}

function Row({ item }: { item: StacItem }) {
  const selectedIds = useAppStore((s) => s.selectedIds);
  const toggleSelected = useAppStore((s) => s.toggleSelected);
  const selected = selectedIds.includes(item.id);
  const asset = quicklookAsset(item);

  return (
    <li className={`result-row${selected ? ' selected' : ''}`} onClick={() => toggleSelected(item.id)}>
      <input
        type="checkbox"
        checked={selected}
        data-tip-level="advanced" data-tip="Select this scene"
        onClick={(e) => e.stopPropagation()}
        onChange={() => toggleSelected(item.id)}
        aria-label={`Select ${item.id}`}
      />
      {asset ? (
        <img
          className="result-thumb"
          src={asset.href}
          alt=""
          loading="lazy"
          onError={(e) => (e.currentTarget.style.visibility = 'hidden')}
        />
      ) : (
        // No preview image on this item (for a Zarr dataset that is every
        // item, adr/0007 §12.7), and the substitute is a map tile rather than a
        // picture per row (M2-10, F4 a) — so the row says why it is empty instead
        // of looking broken. It says only that, and not what the map does: whether
        // the scene shows there depends on the dataset's standard visualisation and
        // on the zoom, neither of which this row knows.
        <span
          className="result-thumb placeholder"
          data-tip-level="advanced" data-tip="No preview image for this scene"
        />
      )}
      <div className="result-meta">
        <span className="result-date">
          {timeOf(item.properties)}
          {/* A warning beside the time of a provisional day (M5-58, Otto, 19.11.2026), its text on the triangle. */}
          {isProvisional(item) && <Tip tone="warn" text={PROVISIONAL_TIP} />}
        </span>
        <span className="result-id-row">
          <span className="result-id" data-tip={item.id} data-tip-cut="">
            {item.id}
          </span>
          <CopyButton text={item.id} title="Copy scene name" label={`Copy scene name ${item.id}`} />
        </span>
      </div>
    </li>
  );
}

// A check box tri-state for a set of scenes: ticked when all are selected, empty
// when none is; ticking selects them all, unticking deselects them all.
function SelectBox({
  checked,
  partial,
  label,
  onChange,
}: {
  checked: boolean;
  partial: boolean;
  label: string;
  onChange: () => void;
}) {
  return (
    <label className="select-all-box">
      <input
        type="checkbox"
        checked={checked}
        ref={(el) => {
          if (el) el.indeterminate = partial;
        }}
        onChange={onChange}
      />
      {label}
    </label>
  );
}

function GroupSelectBox({ group, index }: { group: TimeStepGroup; index: number }) {
  const count = useAppStore((s) => group.items.filter((it) => s.selectedIds.includes(it.id)).length);
  const toggleGroupSelected = useAppStore((s) => s.toggleGroupSelected);
  const all = count === group.items.length;
  return (
    <input
      type="checkbox"
      className="rg-select"
      checked={all}
      ref={(el) => {
        if (el) el.indeterminate = count > 0 && !all;
      }}
      aria-label={`Select all scenes of ${group.label}`}
      onChange={() => toggleGroupSelected(index)}
    />
  );
}

function GroupBlock({
  group,
  index,
  expanded,
  onToggle,
}: {
  group: TimeStepGroup;
  index: number;
  expanded: boolean;
  onToggle: (index: number) => void;
}) {
  return (
    <div className={`result-group${expanded ? ' active' : ''}`}>
      <div className="result-group-row">
        <GroupSelectBox group={group} index={index} />
        <button type="button" className="result-group-head" onClick={() => onToggle(index)}>
          <span className="rg-caret">{expanded ? <ChevronDownIcon /> : <ChevronRightIcon />}</span>
          <span className="rg-label">
            {group.label}
            {/* The warning of a provisional day beside the title of its group too (Otto, 19.11.2026). */}
            {groupIsProvisional(group) && <Tip tone="warn" text={PROVISIONAL_TIP} />}
          </span>
          <span className="rg-count">{group.items.length}</span>
        </button>
      </div>
      {expanded && (
        <ul className="rg-items">
          {group.items.map((it) => (
            <Row key={it.id} item={it} />
          ))}
        </ul>
      )}
    </div>
  );
}

// One dataset's entry in the box and in the dropdown (M3-10): title, maturity
// chip, scene count, and under them the notes that belong to it — dropped
// filters, an unreachable source, a grouping failure, the ±90-day fallback.
function SectionSummary({ section }: { section: ResultSection }) {
  const lookingForDate = useAppStore((s) => s.fallbackDatasetIds.includes(section.datasetId));
  const title = useAppStore((s) => s.datasets.find((d) => d.id === section.datasetId)?.title ?? section.datasetId);
  const label = useAppStore((s) => {
    const dataset = s.datasets.find((d) => d.id === section.datasetId);
    return dataset?.viewable ? maturityLabel(dataset.collection) : null;
  });
  // A dataset searched with the limit on the clouds inside the AOI says how far the search got (DS-03b).
  const measured = useAppStore((s) => measuresAoi(s.searchContext?.query, section.datasetId));
  const counts = useAppStore((s) => s.searchContext?.answer?.aoiFilter?.[section.datasetId]);
  const walking = useAppStore((s) => s.aoiWalking);
  const notes = measured ? aoiNotes(section, counts, walking) : section.notes;
  return (
    <>
      <span className="dataset-select-line">
        <span className="dataset-select-title">
          {title}
        </span>
        {label && <span className="maturity-chip">{label}</span>}
        <span className="rg-count">{section.items.length}</span>
      </span>
      {lookingForDate ? (
        <span className="dataset-select-note">Looking for the nearest date with scenes…</span>
      ) : (
        notes.map((note, i) => (
          <span key={`${i}-${note}`} className="dataset-select-note">
            {note}
          </span>
        ))
      )}
    </>
  );
}

// The box at the top of the results (M3-10, Otto 30.09.2026): it names the
// dataset whose scenes the list shows — the active dataset, which heatmap,
// quicklooks and full resolution follow — and opens a list of every searched
// dataset to switch (`DatasetSelect`). Choosing never closes the panel.
function DatasetDropdown({ sections, openId, mapsShown }: { sections: ResultSection[]; openId: string | null; mapsShown: boolean }) {
  const setOpenSection = useAppStore((s) => s.setOpenSection);
  const showMapImagesSection = useAppStore((s) => s.showMapImagesSection);
  const maps = useAppStore((s) => hasMapImagesResults(s.mapImages));
  const shown = sections.find((section) => section.datasetId === openId) ?? sections[0];
  const choices = [
    ...sections.map((section) => ({ id: section.datasetId, content: <SectionSummary section={section} /> })),
    // "WMS" is one more section of the switcher (A12b, A12e), after the datasets.
    ...(maps ? [{ id: MAP_IMAGES_SECTION_ID, content: <MapImagesSummary /> }] : []),
  ];
  const shownId = mapsShown ? MAP_IMAGES_SECTION_ID : shown?.datasetId;
  if (!shownId) return null;
  return (
    <DatasetSelect
      label="Showing dataset"
      labelId="dataset-select-label"
      listLabel="Searched datasets"
      choices={choices}
      shownId={shownId}
      onChoose={(id) => (id === MAP_IMAGES_SECTION_ID ? showMapImagesSection(true) : setOpenSection(id))}
    />
  );
}

// The entry of "WMS" in the box and in the list: its name and the number of hits, as for a dataset.
function MapImagesSummary() {
  const count = useAppStore((s) => mapImagesCountText(s.mapImages, formatCount));
  return (
    <span className="dataset-select-line">
      <span className="dataset-select-title">{MAP_IMAGES_TITLE}</span>
      <span className="rg-count">{count}</span>
    </span>
  );
}

// The end of the list loads the next scenes by itself (UI-13 point 8, Otto 17.12.2026; before, the button "Load more", M3-10 F1):
// when the list is scrolled, or wheeled or swiped at its end, while the end shows. Only a gesture loads, so a list that ends in
// view (a search stopped early) does not go on unasked. The search goes on with one page token, but the end belongs to the dataset
// the dropdown shows: only a dataset whose source still has pages loads on (`openCollections`). A search that checks the clouds
// inside the AOI asks on by itself and shows how far it is (DS-03b). A failure stays at the end and stops the loading.
function LoadOnScroll({ openId }: { openId: string | null }) {
  const canLoad = useAppStore((s) => {
    const ctx = s.searchContext;
    return ctx?.nextToken != null && (openId === null || (ctx.openCollections?.includes(openId) ?? true));
  });
  const loading = useAppStore((s) => s.loadingMore);
  const failed = useAppStore((s) => s.loadMoreError);
  const loadMore = useAppStore((s) => s.loadMore);
  const walking = useAppStore((s) => s.aoiWalking);
  const end = useRef<HTMLDivElement>(null);
  const active = canLoad && !loading && !failed && !walking;
  useEffect(() => {
    const list = end.current?.closest('.results-list');
    if (!list || !active) return undefined;
    const atEnd = () => end.current !== null && end.current.getBoundingClientRect().top <= list.getBoundingClientRect().bottom;
    const onGesture = (e: Event) => {
      if (e instanceof WheelEvent && e.deltaY <= 0) return;
      if (atEnd()) void loadMore();
    };
    const kinds = ['scroll', 'wheel', 'touchmove'] as const;
    for (const kind of kinds) list.addEventListener(kind, onGesture, { passive: true });
    return () => {
      for (const kind of kinds) list.removeEventListener(kind, onGesture);
    };
  }, [active, loadMore]);
  if (walking) return null;
  if (failed) return <p className="hint load-more">{failed}</p>;
  if (!canLoad) return null;
  return (
    <div ref={end} className="load-more">
      {loading && <span className="hint">Loading…</span>}
    </div>
  );
}

// The state of a search with the limit on the clouds inside the AOI, in the head of the list (DS-03b): how many scenes
// are within the limit of those checked so far, and "Stop" while the search goes on. What is found stays, "Load more"
// goes on from there.
export function AoiProgress({ datasetId }: { datasetId: string | null }) {
  const counts = useAppStore((s) => (datasetId ? s.searchContext?.answer?.aoiFilter?.[datasetId] : undefined));
  const walking = useAppStore((s) => s.aoiWalking);
  const stop = useAppStore((s) => s.stopSearch);
  return (
    <div className="aoi-progress" role="status">
      <span data-tip-level="advanced" data-tip="Scenes within the limit, of the scenes checked so far">
        {counts?.found ?? 0} found / {counts?.checked ?? 0} checked
      </span>
      {counts && counts.unreadable > 0 && (
        <>
          <span className="aoi-skipped">{counts.unreadable} skipped</span>
          <Tip text={SKIPPED_TIP} />
        </>
      )}
      {walking && (
        <button type="button" className="btn aoi-stop" data-tip-level="advanced" data-tip="Stop checking. What is found stays." onClick={stop}>
          Stop
        </button>
      )}
    </div>
  );
}

// "Select all" (M4-29), on the line of the list's heading so
// the list loses no height. The box takes the scenes loaded so far and says so when
// the source reports more; it never loads pages.
function SelectionRow() {
  const loaded = useAppStore((s) => s.items.length);
  const selectedCount = useAppStore((s) => s.items.filter((it) => s.selectedIds.includes(it.id)).length);
  const matched = useAppStore((s) => s.searchContext?.numberMatched ?? null);
  const estimated = useAppStore((s) => s.searchContext?.matchedEstimated === true);
  const loadedAll = useAppStore((s) => totalItems(s.sections));
  const several = useAppStore((s) => s.sections.length > 1);
  const selectAllLoaded = useAppStore((s) => s.selectAllLoaded);
  const clearSelection = useAppStore((s) => s.clearSelection);
  const more = matched !== null && matched > loadedAll;
  const label = !more
    ? `Select all ${formatCount(loaded)}`
    : several
      ? `Select all ${formatCount(loaded)} loaded (more matched in total)`
      : `Select all ${formatCount(loaded)} loaded (of ${estimated ? '≈' : ''}${formatCount(matched)})`;
  const all = loaded > 0 && selectedCount === loaded;
  return (
    <div className="selection-row">
      <SelectBox
        checked={all}
        partial={selectedCount > 0 && !all}
        label={label}
        onChange={() => (all ? clearSelection() : selectAllLoaded())}
      />
    </div>
  );
}

export default function ResultsPanel() {
  const sections = useAppStore((s) => s.sections);
  const openSectionId = useAppStore((s) => s.openSectionId);
  const maps = useAppStore((s) => hasMapImagesResults(s.mapImages));
  // The section "WMS" is shown where the user chose it, and where no dataset has results to show.
  const mapsShown = useAppStore((s) => hasMapImagesResults(s.mapImages) && (s.mapImagesOpen || !hasResultsPanel(s.sections)));
  // Of the scenes found, the ones ticked (a tick on a scene that is not in the results counts for nothing).
  const selected = useAppStore((s) => {
    if (mapsShown) return s.mapImages.hits.filter((hit) => s.selectedMapImageIds.includes(hit.id)).length;
    const ids = new Set(s.selectedIds);
    return s.sections.reduce((n, section) => n + section.items.filter((it) => ids.has(it.id)).length, 0);
  });
  // The scenes found: the total where the search names one (M5-56, Otto 18.11.2026: "300/2,814" while 300 are loaded, and "Load more"
  // under the list), else those loaded; never fewer than are loaded. A total the search may have estimated (100 000 hits and more)
  // carries "≈" and no text of its own.
  const found = useAppStore((s) => {
    if (mapsShown) return mapImagesCountText(s.mapImages, formatCount);
    const loaded = totalItems(s.sections);
    const matched = s.searchContext?.numberMatched ?? 0;
    return matched > loaded ? `${s.searchContext?.matchedEstimated ? '≈' : ''}${formatCount(matched)}` : formatCount(loaded);
  });

  if (!hasResultsPanel(sections) && !maps) return null;

  return (
    <div className="panel dock-panel results-panel" role="region" aria-label="Results">
      <div className="results-head">
        <h2 data-tip-level="advanced" data-tip={mapsShown ? 'Selected WMS / WMS found' : 'Selected scenes / scenes found'}>
          Search results ({formatCount(selected)}/{found})
        </h2>
        {/* The eye belongs to the scenes on the map. */}
        {!mapsShown && (
          <div className="results-head-switches">
            <ResultsEye />
          </div>
        )}
      </div>
      <DatasetDropdown sections={sections} openId={openSectionId} mapsShown={mapsShown} />
      {mapsShown ? <MapImagesList /> : <ResultsList />}
    </div>
  );
}

function ResultsList() {
  // The dataset shown is the one whose scenes `groups`/`items` hold
  // (`store.ts::setOpenSection`). Within it, the open time step stays separate
  // from `activeGroupIndex` (the one the map and time slider show), so the open
  // group can be collapsed without forcing a different one open, and collapsing
  // every group also hides its quicklooks on the map (V-6, V-11 —
  // `store.ts::toggleResultsGroup` has the full reasoning).
  const openSectionId = useAppStore((s) => s.openSectionId);
  const groups = useAppStore((s) => s.groups);
  const expandedGroupIndex = useAppStore((s) => s.expandedGroupIndex);
  const toggleGroup = useAppStore((s) => s.toggleResultsGroup);
  const measured = useAppStore((s) => openSectionId !== null && measuresAoi(s.searchContext?.query, openSectionId));
  return (
    <>
      {measured && <AoiProgress datasetId={openSectionId} />}
      <div className="results-list-head">
        <div className="eyebrow results-list-eyebrow">Scenes by time step</div>
        <SelectionRow />
      </div>
      <div className="results-list">
        {groups.map((g, i) => (
          <GroupBlock
            key={g.key.join('\u0000')}
            group={g}
            index={i}
            expanded={i === expandedGroupIndex}
            onToggle={toggleGroup}
          />
        ))}
        <LoadOnScroll openId={openSectionId} />
      </div>
      <ClearResults />
    </>
  );
}
