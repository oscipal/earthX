// What the second row of the panel of a view of the search shows (`components/ViewSteps.tsx`): the images of the view, the one shown,
// those of its dataset and the datasets.

import { useMemo } from 'react';

import { shownImageOf, useAppStore } from './store';
import { datasetIdsOf, imagesOf, imagesOfDataset, sectionsForView, type ViewImage } from './viewImages';

// The images of the view, the one shown, those of its dataset and the datasets; null with nothing shown.
export function useViewSteps(): { shown: ViewImage; here: ViewImage[]; datasetIds: string[] } | null {
  const downloaded = useAppStore((s) => s.downloaded);
  const sections = useAppStore((s) => s.sections);
  const openSectionId = useAppStore((s) => s.openSectionId);
  const datasetId = useAppStore((s) => s.datasetId);
  const items = useAppStore((s) => s.items);
  const groups = useAppStore((s) => s.groups);
  const layerScenes = useAppStore((s) => s.layerScenes);
  const datasets = useAppStore((s) => s.datasets);
  const shownKey = useAppStore((s) => s.shownImage);
  return useMemo(() => {
    const images = imagesOf(downloaded, sectionsForView({ sections, openSectionId, datasetId, items, groups, layerScenes }), datasets);
    const shown = shownImageOf(images, shownKey);
    return shown ? { shown, here: imagesOfDataset(images, shown.datasetId), datasetIds: datasetIdsOf(images) } : null;
  }, [downloaded, sections, openSectionId, datasetId, items, groups, layerScenes, datasets, shownKey]);
}

// Whether the row has anything to show.
export const hasViewSteps = (steps: ReturnType<typeof useViewSteps>): boolean => steps !== null && (steps.datasetIds.length > 1 || steps.here.length > 1);

export const imageDate = (image: ViewImage): string => image.date ?? image.groupLabel;

