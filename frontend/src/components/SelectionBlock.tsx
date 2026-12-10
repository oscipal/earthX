// The block at the bottom of the map (NM4-66, Otto, 31.10.2026): the bar of the selection and the timeline under it are
// one panel with one grip, one place and one "x". The timeline is as wide as the bar. With no scene ticked the block keeps its width and
// says "Select a scene" in the place of the buttons (Otto, 2.11.2026); with no time steps, it is the bar alone.
//
// With the search results hidden on the map (the eye of the entry "Search results" off) the whole block is not shown, the bar and the
// timeline (Otto, 1.11.2026, replaces the timeline that stayed). The ticks and the time step stay as they are; the block is back with the
// eye, also when a scene is ticked (zu #221).
//
// With a view open the block is there as well, as long as the results are shown (Otto, 3.11.2026, zu #282): "Select a scene" with nothing ticked
// beside the view, else the buttons; "Crop to AOI" then adds the scenes to the view.
//
// The "x" only hides the block: the ticks, the results on the map and the layers stay as they are. A click on a scene,
// an opened group or new results bring it back (`store.ts::selectionBlockClosed`).
//
// A view of the search turns the block into the panel of the view (UI-13 F6 = 1, Otto 09.12.2026): its actions (`ViewActions`), whether
// the results are shown or not, and no "x"; in the second row the dataset and the timeline of the images of the view (`ViewSteps`, Otto
// 10.12.2026), never the timeline of the passes of the results; the view closes with the x of the settings bar or "Back to search results".
// Scenes ticked beside the view bring the buttons of the selection above the actions. In a narrow window the actions stand at the top
// of the sheet of the settings instead (Otto, 09.12.2026: above the sheet there is no room for them and the timeline); the block keeps
// the second row.

import { useNarrowWindow } from '../narrowWindow';
import { useAppStore } from '../store';
import CloseButton from './CloseButton';
import Draggable from './Draggable';
import TimeSlider from './TimeSlider';
import ViewActions from './ViewActions';
import ViewBar from './ViewBar';
import ViewSteps from './ViewSteps';
import { hasViewSteps, useViewSteps } from '../viewSteps';

export const SELECT_A_SCENE = 'Select a scene';

export default function SelectionBlock({ bar, timeline, actions }: { bar: boolean; timeline: boolean; actions: boolean }) {
  const closed = useAppStore((s) => s.selectionBlockClosed);
  const close = useAppStore((s) => s.closeSelectionBlock);
  const resultsOnMap = useAppStore((s) => s.resultsOnMap);
  const narrow = useNarrowWindow();
  const steps = hasViewSteps(useViewSteps());
  if (actions) {
    const withBar = bar && resultsOnMap;
    if (narrow && !withBar && !steps) return null;
    return (
      <Draggable id="selection" className="fill">
        <div className="panel selection-block view-block" data-testid="selection-block">
          {withBar && <ViewBar />}
          {!narrow && <ViewActions />}
          <ViewSteps />
        </div>
      </Draggable>
    );
  }
  if (closed || !resultsOnMap || (!bar && !timeline)) return null;
  return (
    <Draggable id="selection" className="fill">
      <div className="panel selection-block" data-testid="selection-block">
        <div className="block-head">
          <CloseButton onClick={close} />
        </div>
        {bar ? (
          <ViewBar />
        ) : (
          <p className="select-hint" role="status">
            {SELECT_A_SCENE}
          </p>
        )}
        {timeline && <TimeSlider />}
      </div>
    </Draggable>
  );
}
