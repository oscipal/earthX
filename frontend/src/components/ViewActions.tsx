// The actions of a view of the search (UI-13 F6 = 1, Otto 09.12.2026): a row in the block at the bottom of the map, in the place of the
// buttons of the selection, before the timeline. "Back to search results" (F5 = 1, before "Change image") closes the view and shows the
// results. A view cut to the AOI has no "Download full scene" (and the processing panel no "Whole scene"): hidden, not locked, an
// exception to "locked with a reason" (Leitfaden §4, Otto 09.12.).

import { useMemo } from 'react';

import { DRAW_AOI_TO_CROP, hasOriginalFiles, noOriginalsReason } from '../download';
import { originalsTitle, scenesOf, summaryOf, summaryText } from '../originals';
import { processBlockReason } from '../processingOrder';
import { useAccountStore } from '../accountStore';
import { lockOf } from '../catalogue';
import { keyJobLock } from '../keyedAccess';
import { useProcessingStore } from '../processingStore';
import { pinnedLayerOf, shownImageOf, useAppStore } from '../store';
import { imagesOf, sectionsForView } from '../viewImages';
import { ArrowLeftIcon, CheckIcon, CogIcon, DownloadIcon, PlusIcon } from './icons';
import KeyedSceneLink from './KeyedSceneLink';

export const BACK_TO_RESULTS = 'Back to search results';
export const REMOVE_FROM_LAYERS = 'Remove from the layers';
export const REMOVE_ALL_FROM_LAYERS = 'Remove all images of the view from the layers';

export default function ViewActions() {
  const cropToAoi = useAppStore((s) => s.cropToAoi);
  const aoi = useAppStore((s) => s.aoi);
  const changeImage = useAppStore((s) => s.changeImage);
  const openDownloadForView = useAppStore((s) => s.openDownloadForView);
  const addCurrentToLayers = useAppStore((s) => s.addCurrentToLayers);
  const addAllToLayers = useAppStore((s) => s.addAllToLayers);
  const pinLoading = useAppStore((s) => s.pinLoading);
  // The statuses of the keys are read here so that a key that changes locks or frees "Process" at once (M5-48).
  const keys = useAccountStore((s) => s.keys);
  const openDataset = useAppStore((s) => s.datasets.find((d) => d.id === s.datasetId));
  const sceneCount = useAppStore((s) => Object.keys(s.downloaded).length);
  const processBlock = processBlockReason(openDataset, sceneCount);
  const processFocusView = useProcessingStore((s) => s.processFocusView);
  const downloaded = useAppStore((s) => s.downloaded);
  const sections = useAppStore((s) => s.sections);
  const openSectionId = useAppStore((s) => s.openSectionId);
  const datasetId = useAppStore((s) => s.datasetId);
  const items = useAppStore((s) => s.items);
  const groups = useAppStore((s) => s.groups);
  const layerScenes = useAppStore((s) => s.layerScenes);
  const datasets = useAppStore((s) => s.datasets);
  const shownKey = useAppStore((s) => s.shownImage);
  const viewPins = useAppStore((s) => s.viewPins);
  const layers = useAppStore((s) => s.layers);
  const viewSections = useMemo(() => sectionsForView({ sections, openSectionId, datasetId, items, groups, layerScenes }), [sections, openSectionId, datasetId, items, groups, layerScenes]);
  const images = useMemo(() => imagesOf(downloaded, viewSections, datasets), [downloaded, viewSections, datasets]);
  const shown = shownImageOf(images, shownKey);
  const shownDataset = shown ? datasets.find((d) => d.id === shown.datasetId) : undefined;
  // M5-48 J3 = 1: the crop of data read with the user's own key is a job, which wants a key its provider confirmed.
  const keyProvider = shownDataset ? lockOf(shownDataset.collection) : null;
  const jobLock = keyJobLock(keyProvider, keyProvider ? keys[keyProvider.id] : undefined);
  const count = shown?.ids.length ?? Object.keys(downloaded).length;
  // What "Download full scene" will load, told in its tooltip.
  const originalsSummary = useMemo(() => {
    if (!shown || !shownDataset) return '';
    const wanted = viewSections
      .filter((section) => section.datasetId === shown.datasetId)
      .flatMap((section) => section.items)
      .filter((it) => shown.ids.includes(it.id));
    return summaryText(summaryOf(shownDataset.collection, scenesOf(shownDataset.collection, [{ label: '', items: wanted }])));
  }, [shown, shownDataset, viewSections]);
  const originalsAllowed = hasOriginalFiles(shownDataset);
  // An image is in the layers while the layer "Add to layers" made of it is there (Otto, 10.12.2026): the button is pressed, green
  // with a tick, and a second press takes the layer out again, without asking.
  const inLayers = (key: string) => pinnedLayerOf({ viewPins, layers }, key) !== null;
  const shownAdded = shown !== null && inLayers(shown.key);
  const allAdded = images.length > 1 && images.every((image) => inLayers(image.key));

  return (
    <div className="view-actions" role="group" aria-label="Actions of the view">
      <button type="button" className="btn" data-tip-level="advanced" data-tip="Close this view and show the search results" onClick={() => changeImage()}>
        <ArrowLeftIcon lead />
        {BACK_TO_RESULTS}
      </button>
      <button
        type="button"
        className="btn"
        disabled={processBlock !== null}
        data-tip-level="advanced" data-tip={processBlock ?? 'Build a processing job for the scenes of this view'}
        onClick={() => void processFocusView()}
      >
        <CogIcon lead />Process
      </button>
      <button
        type="button"
        className={`btn${shownAdded ? ' done' : ''}`}
        data-tip-level="advanced" data-tip={shownAdded ? REMOVE_FROM_LAYERS : images.length > 1 ? 'Add the image that is shown to the layers' : 'Add this image to the layers'}
        aria-pressed={shownAdded}
        disabled={pinLoading}
        onClick={() => addCurrentToLayers()}
      >
        {pinLoading ? 'Loading…' : shownAdded ? (<><CheckIcon lead />Add to layers</>) : (<><PlusIcon lead />Add to layers</>)}
      </button>
      <button
        type="button"
        className={`btn${allAdded ? ' done' : ''}`}
        data-tip-level="advanced" data-tip={allAdded ? REMOVE_ALL_FROM_LAYERS : images.length > 1 ? `Add all ${images.length} images of the view to the layers, one layer each` : 'There is only one image'}
        aria-pressed={images.length > 1 ? allAdded : undefined}
        disabled={pinLoading || images.length <= 1}
        onClick={() => addAllToLayers()}
      >
        {pinLoading ? 'Loading…' : allAdded ? (<><CheckIcon lead />Add all to layers</>) : (<><PlusIcon lead />Add all to layers</>)}
      </button>
      <button
        type="button"
        className="btn"
        disabled={!aoi || jobLock !== null}
        data-tip-level={jobLock ? undefined : 'advanced'} data-tip={jobLock ?? (aoi ? 'Download the image shown at full resolution as the AOI crop, one file per group' : DRAW_AOI_TO_CROP)}
        onClick={() => openDownloadForView('crop')}
      >
        <DownloadIcon lead />Download crop
      </button>
      {!cropToAoi && keyProvider && <KeyedSceneLink collection={shownDataset?.collection} label="Download full scene" />}
      {!cropToAoi && !keyProvider && (
        <button
          type="button"
          className="btn"
          disabled={!originalsAllowed}
          data-tip-level="advanced" data-tip={originalsAllowed ? originalsTitle(count > 1, shownDataset?.collection['earthx:access']?.cors === true, originalsSummary) : noOriginalsReason(shownDataset)}
          onClick={() => openDownloadForView('originals')}
        >
          <DownloadIcon lead />Download full scene
        </button>
      )}
    </div>
  );
}
