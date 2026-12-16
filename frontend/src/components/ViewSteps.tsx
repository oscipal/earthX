// The second row of the panel of a view of the search (Otto, 10.12.2026, browser check of #549): the dataset where the view holds
// several, and a timeline of the images of the dataset shown where it has several, the same as the timeline of the results (dates,
// arrows, Play, slider, "2 / 5"; `TimeDates`, `TimeControls`). They take the place of the dropdown and the arrows in the head of the
// settings bar, which keeps the date of the image alone. ←/→ browse the images as the arrows do (`stepKeys.ts`).
//
// Play goes from image to image at the pace of the timeline of the results (`STEP_DWELL_MS`) and round at the end; a step by hand, another
// dataset or the end of the view stop it.

import { useEffect, useState } from 'react';

import { STEP_DWELL_MS } from '../playback';
import { stepViewWithArrowKeys } from '../stepKeys';
import { useAppStore } from '../store';
import type { ViewImage } from '../viewImages';
import { hasViewSteps, imageDate, useViewSteps } from '../viewSteps';
import { TimeControls, TimeDates } from './TimeSlider';

const NONE: ViewImage[] = [];

export default function ViewSteps() {
  const steps = useViewSteps();
  const datasets = useAppStore((s) => s.datasets);
  const showImage = useAppStore((s) => s.showImage);
  const chooseViewDataset = useAppStore((s) => s.chooseViewDataset);
  const [playing, setPlaying] = useState(false);
  const here = steps?.here ?? NONE;
  const at = steps ? here.indexOf(steps.shown) : -1;
  const browsable = here.length > 1;

  useEffect(() => {
    if (!browsable) return;
    const onKey = (event: KeyboardEvent) => stepViewWithArrowKeys(event, () => setPlaying(false));
    window.addEventListener('keydown', onKey, true);
    return () => window.removeEventListener('keydown', onKey, true);
  }, [browsable]);

  // Round the images of the dataset shown; another dataset, or fewer than two images, ends it.
  const datasetShown = steps?.shown.datasetId;
  useEffect(() => {
    if (!playing || !browsable) return;
    const id = window.setTimeout(() => {
      const next = here[(at + 1) % here.length];
      if (next) useAppStore.getState().showImage(next.key);
    }, STEP_DWELL_MS);
    return () => window.clearTimeout(id);
  }, [playing, browsable, here, at]);
  useEffect(() => setPlaying(false), [datasetShown]);

  if (!steps || !hasViewSteps(steps)) return null;
  const go = (place: number) => {
    setPlaying(false);
    const image = here[place];
    if (image) showImage(image.key);
  };
  const titleOf = (id: string) => datasets.find((d) => d.id === id)?.title ?? id;

  return (
    <div className="view-steps">
      {steps.datasetIds.length > 1 && (
        <select className="view-dataset" aria-label="Dataset" value={steps.shown.datasetId} onChange={(e) => chooseViewDataset(e.target.value)}>
          {steps.datasetIds.map((id) => (
            <option key={id} value={id}>
              {titleOf(id)}
            </option>
          ))}
        </select>
      )}
      {browsable && (
        <div className="time-slider">
          <TimeDates count={here.length} at={at} name={(place) => imageDate(here[place])} go={go} />
          <TimeControls
            count={here.length}
            at={at}
            playing={playing}
            onPlay={() => setPlaying(!playing)}
            onSlide={go}
            rangeLabel="Images of the view"
            countText={`${at + 1} / ${here.length}`}
          />
        </div>
      )}
    </div>
  );
}
