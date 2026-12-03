import { useAppStore } from '../store';
import { TrashIcon } from './icons';

// At the foot of the results: takes the list of results away, and its pictures on the map. The area, dates, choice of
// datasets and filters stay, and so do the pinned layers and the jobs; the control menu opens (Otto, 26.10.2026).
export default function ClearResults() {
  const clearSearchResults = useAppStore((s) => s.clearSearchResults);
  return (
    <button
      type="button"
      className="btn clear-results"
      data-tip-level="advanced" data-tip="Remove the results from the list and the map. Area, dates, datasets and filters, layers and jobs stay."
      onClick={() => clearSearchResults()}
    >
      <TrashIcon className="clear-results-x" />
      Clear search results
    </button>
  );
}
