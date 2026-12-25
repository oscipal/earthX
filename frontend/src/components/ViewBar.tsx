// The "confirm" step of "click, select, confirm" (ENTSCHEIDUNGEN §2) for
// switching from quicklook browsing into full-resolution viewing (M2-07b),
// plus a direct download of the selection's original data (V-4).
//
// UI-01g (Otto, 26.10.2026): every button here works at full resolution, so no
// label says so (the tooltips do); the buttons are one size; a button names what
// it does for one scene and what it does for several ("merged"); and there is no
// "Clear" (the list unticks scenes) and no "Add to layers". Scenes merge per group (Überflug), different
// groups stay separate files (P19).

import { useMemo } from 'react';

import { DRAW_AOI_TO_CROP, hasOriginalFiles, noOriginalsReason } from '../download';
import { processBlockReason } from '../processingOrder';
import { useAccountStore } from '../accountStore';
import { lockOf } from '../catalogue';
import { keyJobLock, keyViewLock } from '../keyedAccess';
import { useProcessingStore } from '../processingStore';
import { originalsTitle, scenesOf, summaryOf, summaryText } from '../originals';
import { selectionItemsFrom, ticksOfOpen, ticksOfSearch, useAppStore } from '../store';
import { sectionsForView } from '../viewImages';
import { CogIcon, DownloadIcon } from './icons';
import KeyedSceneLink from './KeyedSceneLink';

// "12 scenes · Sentinel-2 L2A 8 · Copernicus DEM 4": how the ticks are spread over the datasets, where they are in several.
function spreadText(ticks: ReadonlySet<string>, sections: ReturnType<typeof sectionsForView>, titleOf: (id: string) => string): string {
  const parts = sections
    .map((section) => ({ title: titleOf(section.datasetId), n: section.items.filter((it) => ticks.has(it.id)).length }))
    .filter((part) => part.n > 0);
  return parts.length > 1 ? parts.map((part) => `${part.title} ${part.n}`).join(' · ') : '';
}

export default function ViewBar() {
  // Every tick of the search starts a view (NM4-53); the buttons of a download and of a job act on the open dataset's.
  const count = useAppStore((s) => ticksOfSearch(s).length);
  const openCount = useAppStore((s) => ticksOfOpen(s).length);
  const aoi = useAppStore((s) => s.aoi);
  const focusLoading = useAppStore((s) => s.focusLoading);
  const enterFocus = useAppStore((s) => s.enterFocus);
  const openDownloadForSelection = useAppStore((s) => s.openDownloadForSelection);
  const dataset = useAppStore((s) => s.datasets.find((d) => d.id === s.datasetId));
  const openProcessing = useProcessingStore((s) => s.openProcessing);
  // The scenes the download will take are the ones `openDownloadForSelection` takes. Raw slices, combined here: a
  // selector that returns a new array on every call is read as "changed" forever.
  const groups = useAppStore((s) => s.groups);
  const activeGroupIndex = useAppStore((s) => s.activeGroupIndex);
  const selectedIds = useAppStore((s) => s.selectedIds);
  const items = useAppStore((s) => s.items);
  const sections = useAppStore((s) => s.sections);
  const datasets = useAppStore((s) => s.datasets);
  const openSectionId = useAppStore((s) => s.openSectionId);
  const datasetId = useAppStore((s) => s.datasetId);
  // Viewing the scenes of a dataset read with a key wants a key that reads them (Otto, 23.12.2026).
  const keyProvider = dataset ? lockOf(dataset.collection) : null;
  const keys = useAccountStore((s) => s.keys);
  const viewLock = keyViewLock(keyProvider, keyProvider ? keys[keyProvider.id] : undefined);
  const summary = useMemo(() => {
    if (!dataset) return '';
    const picked = selectionItemsFrom({ groups, activeGroupIndex, selectedIds, items });
    return summaryText(summaryOf(dataset.collection, scenesOf(dataset.collection, [{ label: '', items: picked }])));
  }, [dataset, groups, activeGroupIndex, selectedIds, items]);

  if (count === 0) return null;

  const plural = count > 1;
  const elsewhere = count > openCount;
  const openTitle = dataset?.title ?? datasetId ?? 'the open dataset';
  const spread = spreadText(new Set(ticksOfSearch({ sections, openSectionId, datasetId, items, groups, selectedIds })), sectionsForView({ sections, openSectionId, datasetId, items, groups }), (id) => datasets.find((d) => d.id === id)?.title ?? id);
  // What a button that acts on the open dataset only says where scenes of other datasets are ticked too.
  const onlyOpen = openCount === 0
    ? `Tick scenes in ${openTitle} first: this works on one dataset at a time`
    : elsewhere
      ? `Works on the ${openCount} scene${openCount > 1 ? 's' : ''} ticked in ${openTitle} only`
      : null;
  // Two buttons whatever the AOI (Zusatz 1a, Otto 14.10.2026): the crop to the
  // AOI, and the whole original files, which an AOI does not change.
  const originalsAllowed = hasOriginalFiles(dataset);
  // M4-13b K12: a job for the selection, next to the download buttons; the reason it
  // cannot start (licence tier) is the button's own title. No AOI needed (M4-13c K1).
  const processBlocked = processBlockReason(dataset, openCount);
  // M5-48 J3 = 1: the crop of data read with the user's own key is a job, which wants a key its provider confirmed.
  const jobLock = keyJobLock(keyProvider, keyProvider ? keys[keyProvider.id] : undefined);

  return (
    <div className="download-bar" role="group" aria-label="Selected scenes, full resolution">
      <span className="download-count" data-tip-level="advanced" data-tip={spread || undefined}>
        <strong>{count}</strong>
        <span>scene{plural ? 's' : ''} selected</span>
      </span>
      <button
        type="button"
        className="btn primary"
        disabled={focusLoading || !aoi || viewLock !== null}
        data-tip-level={viewLock ? undefined : 'advanced'} data-tip={
          viewLock ?? (aoi
            ? `View the selected scene${plural ? 's' : ''} at full resolution, cut to your AOI${plural ? ' and merged' : ''}`
            : 'Draw an AOI first to crop the full-resolution view to it')
        }
        onClick={() => enterFocus(true)}
      >
        {focusLoading ? 'Loading…' : plural ? 'Crop and merge to AOI' : 'Crop to AOI'}
      </button>
      <button
        type="button"
        className="btn"
        disabled={focusLoading || viewLock !== null}
        data-tip-level={viewLock ? undefined : 'advanced'} data-tip={viewLock ?? `View the whole selected scene${plural ? 's, merged,' : ''} at full resolution, tiled straight from the source`}
        onClick={() => enterFocus(false)}
      >
        {focusLoading ? 'Loading…' : plural ? 'View merged scenes' : 'View whole scene'}
      </button>
      <button
        type="button"
        className="btn"
        disabled={!aoi || openCount === 0 || jobLock !== null}
        data-tip-level={jobLock ? undefined : 'advanced'} data-tip={
          jobLock ?? (!aoi
            ? DRAW_AOI_TO_CROP
            : `Download the selected scenes at full resolution as the AOI crop, one file per group${onlyOpen ? `. ${onlyOpen}` : ''}`)
        }
        onClick={() => openDownloadForSelection('crop')}
      >
        <DownloadIcon lead />{openCount > 1 ? 'Download merged crop' : 'Download crop'}
      </button>
      {keyProvider ? (
        <KeyedSceneLink collection={dataset?.collection} label={openCount > 1 ? 'Download full scenes' : 'Download full scene'} />
      ) : (
        <button
          type="button"
          className="btn"
          disabled={!originalsAllowed || openCount === 0}
          data-tip-level="advanced" data-tip={
            originalsAllowed
              ? `${originalsTitle(openCount > 1, dataset?.collection['earthx:access']?.cors === true, summary)}${onlyOpen ? ` ${onlyOpen}.` : ''}`
              : noOriginalsReason(dataset)
          }
          onClick={() => openDownloadForSelection('originals')}
        >
          <DownloadIcon lead />{openCount > 1 ? 'Download full scenes' : 'Download full scene'}
        </button>
      )}
      <button
        type="button"
        className="btn"
        disabled={processBlocked !== null || openCount === 0}
        data-tip-level="advanced" data-tip={processBlocked ?? (openCount === 0 ? onlyOpen ?? '' : `Build a processing job for the selected scene${openCount > 1 ? 's' : ''}${onlyOpen ? `. ${onlyOpen}` : ''}`)}
        onClick={() => openProcessing()}
      >
        <CogIcon lead />Process
      </button>
    </div>
  );
}
