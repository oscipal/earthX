import { useEffect, useState, type ReactNode } from 'react';

import { stepLabel, runPlayback, STEP_LATE_AFTER_MS } from '../playback';
import { groupIsProvisional, PROVISIONAL_TIP } from '../provisional';
import { stepWithArrowKeys } from '../stepKeys';
import { useAppStore } from '../store';
import { ChevronLeftIcon, ChevronRightIcon, PauseIcon, PlayIcon } from './icons';
import Tip from './Tip';

export default function TimeSlider() {
  const groups = useAppStore((s) => s.groups);
  const activeGroupIndex = useAppStore((s) => s.activeGroupIndex);
  const setActiveGroupIndex = useAppStore((s) => s.setActiveGroupIndex);
  const playing = useAppStore((s) => s.playing);
  const setPlaying = useAppStore((s) => s.setPlaying);
  const resultsOnMap = useAppStore((s) => s.resultsOnMap);
  const toggleResultsOnMap = useAppStore((s) => s.toggleResultsOnMap);
  const shownGroupIndex = useAppStore((s) => s.shownGroupIndex);
  const revealNotBefore = useAppStore((s) => s.revealNotBefore);
  // The step asked for is not on the map yet; it is late once the picture there has had its time and a little more.
  const behind = playing && shownGroupIndex !== null && shownGroupIndex !== activeGroupIndex;
  const [late, setLate] = useState(false);

  // Auto-advance through mosaic groups while playing, left to right along
  // the slider — oldest to newest, starting wherever the slider already is
  // (V-9), each step once it is on the map (`playback.ts`). `groups` is
  // newest-first (index 0 = newest = the slider's right end, see
  // `sliderValue` below), so moving right means *decreasing*
  // `activeGroupIndex`; wrapping that below 0 back to `groups.length - 1`
  // is also what makes pressing play at the default, rightmost position
  // (the newest scene) restart from the leftmost (oldest) one.
  useEffect(() => {
    if (!playing || groups.length < 2) return;
    return runPlayback();
  }, [playing, groups]);

  // Capture: before the map sees the key.
  const browsable = groups.length > 1;
  useEffect(() => {
    if (!browsable) return;
    window.addEventListener('keydown', stepWithArrowKeys, true);
    return () => window.removeEventListener('keydown', stepWithArrowKeys, true);
  }, [browsable]);

  useEffect(() => {
    setLate(false);
    if (!behind) return;
    const id = window.setTimeout(() => setLate(true), Math.max(0, revealNotBefore - Date.now()) + STEP_LATE_AFTER_MS);
    return () => window.clearTimeout(id);
  }, [behind, activeGroupIndex, revealNotBefore]);

  if (groups.length === 0) return null;

  // A step is named by the date of its pass, never by the scene (Otto, 30.10.2026). Playing, the pass on the map names
  // the step, and the slider is ahead of it while the next one loads.
  const name = (index: number) => stepLabel(groups[index]);
  // A provisional day has a warning triangle beside its date (M5-58, Otto 19.11.2026). Where some step is provisional,
  // every step keeps the room of the triangle, so the arrows stay where they are while stepping.
  const anyProvisional = groups.some(groupIsProvisional);
  const loading = behind && late;

  // Steps run oldest to newest from the left, `groups` newest first: the place of a group on the slider is counted from the oldest.
  const shown = playing && shownGroupIndex !== null ? shownGroupIndex : activeGroupIndex;
  const placeOf = (index: number) => groups.length - 1 - index;
  // By hand, a step ends the playing, as every other click on the steps does (NM4-18).
  const go = (place: number) => {
    setPlaying(false);
    setActiveGroupIndex(placeOf(place));
  };
  const mark = anyProvisional ? (
    groupIsProvisional(groups[shown]) ? <Tip tone="warn" text={PROVISIONAL_TIP} /> : <span className="time-mark-room" aria-hidden="true" />
  ) : null;

  return (
    <div className="time-slider">
      <TimeDates count={groups.length} at={placeOf(shown)} name={(place) => name(placeOf(place))} go={go} mark={mark} />
      <TimeControls
        count={groups.length}
        at={placeOf(activeGroupIndex)}
        playing={playing}
        onPlay={() => {
          // Playing shows the steps on the map: with the results hidden, "Play" shows them again (Otto, 30.10.2026).
          if (!playing && !resultsOnMap) toggleResultsOnMap();
          setPlaying(!playing);
        }}
        onSlide={(place) => setActiveGroupIndex(placeOf(place))}
        rangeLabel="Timeline (mosaic groups)"
        countText={loading ? 'Loading…' : undefined}
        countTip={loading ? 'Waiting for the next time step to load; the image stays until it has' : undefined}
      />
    </div>
  );
}

// The row of dates (NM4-66, Otto, 31.10.2026): the first, the one before, the one shown, the one after, the last; the arrows between the
// one shown and its neighbours go a step. A date that is already named by a neighbour is not named twice; the place stays, so nothing
// moves. Places count from the oldest, on the left. The timeline of the results and the one of the images of a view (`ViewSteps`).
export function TimeDates({ count, at, name, go, mark }: { count: number; at: number; name: (place: number) => string; go: (place: number) => void; mark?: ReactNode }) {
  const before = at > 0 ? at - 1 : null;
  const after = at < count - 1 ? at + 1 : null;
  const showFirst = before !== null && before > 0;
  const showLast = after !== null && after < count - 1;
  const near = (place: number | null, className: string) => (
    <span className={`time-near ${className}${place === null ? ' gone' : ''}`} aria-hidden={place === null || undefined}>
      {place === null ? '' : name(place)}
    </span>
  );
  const arrow = (place: number | null, label: string, direction: 'left' | 'right') =>
    place === null ? (
      <span className="icon-btn gone" aria-hidden="true" />
    ) : (
      <button type="button" className="icon-btn" data-tip-level="advanced" data-tip={`${label}: ${name(place)}`} aria-label={label} onClick={() => go(place)}>
        {direction === 'left' ? <ChevronLeftIcon /> : <ChevronRightIcon />}
      </button>
    );
  return (
    <div className="time-dates">
      <span className={`time-end first${showFirst ? '' : ' gone'}`} data-tip-level="advanced" data-tip="First time step" aria-hidden={!showFirst || undefined}>
        {showFirst ? name(0) : ''}
      </span>
      {near(before, 'before')}
      {arrow(before, 'Previous time step', 'left')}
      <strong>
        {name(at)}
        {mark}
      </strong>
      {arrow(after, 'Next time step', 'right')}
      {near(after, 'after')}
      <span className={`time-end last${showLast ? '' : ' gone'}`} data-tip-level="advanced" data-tip="Last time step" aria-hidden={!showLast || undefined}>
        {showLast ? name(count - 1) : ''}
      </span>
    </div>
  );
}

// Play, the slider and "2 / 5" under the dates: places count from the oldest, the count from the newest as the results list them.
export function TimeControls({ count, at, playing, onPlay, onSlide, rangeLabel, countText, countTip }: {
  count: number;
  at: number;
  playing: boolean;
  onPlay: () => void;
  onSlide: (place: number) => void;
  rangeLabel: string;
  countText?: string;
  countTip?: string;
}) {
  return (
    <div className="time-controls">
      <button type="button" className="icon-btn" onClick={onPlay} aria-label={playing ? 'Pause' : 'Play'} disabled={count < 2}>
        {playing ? <PauseIcon /> : <PlayIcon />}
      </button>
      <input type="range" min={0} max={count - 1} step={1} value={at} onChange={(e) => onSlide(Number(e.target.value))} aria-label={rangeLabel} />
      <span className="time-count" data-tip-level="advanced" data-tip={countTip}>
        {countText ?? `${count - at} / ${count}`}
      </span>
    </div>
  );
}
