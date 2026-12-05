// The one question to the route that a click on a map image asks (A13 §4.3, F6): it starts `INFO_MIN_GAP_MS` after the last click, one at a time, and a
// newer click or a cancel drops the one that waits or runs. The timer and the request are no state of the page, so they live here and not in the store.

import { fetchMapImageInfo, INFO_MIN_GAP_MS, type InfoAnswer, type InfoPlace } from './mapImageInfo';

let timer: ReturnType<typeof setTimeout> | null = null;
let controller: AbortController | null = null;
// Counts the questions; an answer counts only while it is the number of the latest one.
let latest = 0;

// Drops the question that waits or runs; nothing of it is told to anyone.
export function cancelInfoQuestion(): void {
  latest += 1;
  if (timer !== null) clearTimeout(timer);
  timer = null;
  controller?.abort();
  controller = null;
}

// Asks the route for the attributes at `place` after the gap and tells `done` the answer, unless a newer question or a cancel came first. A question
// that is on its way is dropped.
export function askInfoAfterGap(entryId: string, place: InfoPlace, done: (answer: InfoAnswer) => void): void {
  cancelInfoQuestion();
  const mine = latest;
  timer = setTimeout(() => {
    timer = null;
    const own = new AbortController();
    controller = own;
    fetchMapImageInfo(entryId, place, own.signal).then(
      (answer) => {
        if (mine === latest) {
          controller = null;
          done(answer);
        }
      },
      () => {
        // Dropped by a newer click or a cancel: its place is no one's now.
      },
    );
  }, INFO_MIN_GAP_MS);
}
