import { zoomFloorHint } from '../datasets';
import { overviewNoteOf } from '../overviewSubstitute';
import { hasResultsPanel } from '../sections';
import { useAppStore } from '../store';
import EyeButton from './EyeButton';

export const HIDE_RESULTS_TIP = 'Hide search results on the map';
export const SHOW_RESULTS_TIP = 'Show search results on the map';

// The eye of the search results on the map (NM4-59, Otto, 30.10.2026), in the head of the results list. Besides it, a search and a
// tick show the results, a crop hides them (`store.ts::setResultsOnMap`). Its tooltip says why the results show nothing at this
// zoom (M2-10) and what the view of a dataset with a pyramid draws below its first level; both stood in the entry "Search
// results" of the layer manager before it went (UI-13 F7, Otto 09.12.2026).
export default function ResultsEye() {
  const on = useAppStore((s) => s.resultsOnMap);
  const toggle = useAppStore((s) => s.toggleResultsOnMap);
  const zoomReason = useAppStore((s) =>
    s.resultsOnMap && !s.focusMode && hasResultsPanel(s.sections) ? zoomFloorHint(s.datasets.find((d) => d.id === s.datasetId), s.mapZoom) : null,
  );
  const overviewNote = useAppStore((s) => (s.resultsOnMap ? overviewNoteOf(s.datasets.find((d) => d.id === s.datasetId)) : null));
  const tip = on ? HIDE_RESULTS_TIP : SHOW_RESULTS_TIP;
  return <EyeButton row col="eye" shown={on} tip={tip} reason={zoomReason} note={overviewNote} onToggle={() => toggle()} />;
}
