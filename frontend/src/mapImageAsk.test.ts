// The question of a click (A13 §4.3, F6): after the gap, one at a time, dropped by a newer click or a cancel.

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { askInfoAfterGap, cancelInfoQuestion } from './mapImageAsk';
import { INFO_MIN_GAP_MS } from './mapImageInfo';

const place = (n: number) => ({ z: 9, x: n, y: 1, i: 2, j: 3 });
const features = { features: [{ rows: [{ name: 'a', value: 'b' }] }] };

let asked: { url: string; signal: AbortSignal | undefined; settle: (response: Response) => void }[];

beforeEach(() => {
  vi.useFakeTimers();
  asked = [];
  vi.stubGlobal(
    'fetch',
    vi.fn((url: string, init?: RequestInit) =>
      new Promise<Response>((resolve, reject) => {
        asked.push({ url, signal: init?.signal ?? undefined, settle: resolve });
        init?.signal?.addEventListener('abort', () => reject(new DOMException('aborted', 'AbortError')));
      }),
    ),
  );
});

afterEach(() => {
  cancelInfoQuestion();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const ok = () => new Response(JSON.stringify(features), { status: 200 });

describe('the question of a click', () => {
  it('asks at the earliest 500 ms after the click, and not before', async () => {
    const done = vi.fn();
    askInfoAfterGap('rivers', place(1), done);
    await vi.advanceTimersByTimeAsync(INFO_MIN_GAP_MS - 1);
    expect(asked).toHaveLength(0);
    await vi.advanceTimersByTimeAsync(1);
    expect(asked).toHaveLength(1);
    expect(asked[0].url).toBe('/listed/rivers/info/9/1/1/2/3');
    asked[0].settle(ok());
    await vi.advanceTimersByTimeAsync(0);
    expect(done).toHaveBeenCalledWith(expect.objectContaining({ kind: 'features' }));
  });

  it('waits again for each click: a click within the gap takes the place of the one before, which is never asked', async () => {
    const first = vi.fn();
    const second = vi.fn();
    askInfoAfterGap('rivers', place(1), first);
    await vi.advanceTimersByTimeAsync(400);
    askInfoAfterGap('rivers', place(2), second);
    await vi.advanceTimersByTimeAsync(400);
    expect(asked).toHaveLength(0);
    await vi.advanceTimersByTimeAsync(100);
    expect(asked.map((q) => q.url)).toEqual(['/listed/rivers/info/9/2/1/2/3']);
    asked[0].settle(ok());
    await vi.advanceTimersByTimeAsync(0);
    expect(first).not.toHaveBeenCalled();
    expect(second).toHaveBeenCalledTimes(1);
  });

  it('is never more than one at a time: a click while a question runs aborts it, and its answer, if it comes, is not taken', async () => {
    const first = vi.fn();
    const second = vi.fn();
    askInfoAfterGap('rivers', place(1), first);
    await vi.advanceTimersByTimeAsync(INFO_MIN_GAP_MS);
    expect(asked).toHaveLength(1);
    askInfoAfterGap('rivers', place(2), second);
    expect(asked[0].signal?.aborted).toBe(true);
    asked[0].settle(ok());
    await vi.advanceTimersByTimeAsync(INFO_MIN_GAP_MS);
    expect(asked).toHaveLength(2);
    expect(asked[1].signal?.aborted).toBe(false);
    asked[1].settle(ok());
    await vi.advanceTimersByTimeAsync(0);
    expect(first).not.toHaveBeenCalled();
    expect(second).toHaveBeenCalledTimes(1);
  });

  it('is dropped by a cancel, waiting or running, and asks nobody', async () => {
    const done = vi.fn();
    askInfoAfterGap('rivers', place(1), done);
    cancelInfoQuestion();
    await vi.advanceTimersByTimeAsync(5 * INFO_MIN_GAP_MS);
    expect(asked).toHaveLength(0);
    askInfoAfterGap('rivers', place(1), done);
    await vi.advanceTimersByTimeAsync(INFO_MIN_GAP_MS);
    cancelInfoQuestion();
    expect(asked[0].signal?.aborted).toBe(true);
    await vi.advanceTimersByTimeAsync(0);
    expect(done).not.toHaveBeenCalled();
  });

  it('tells a failure of the network as an answer, not as a failure of the page', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => Promise.reject(new TypeError('failed to fetch'))));
    const done = vi.fn();
    askInfoAfterGap('rivers', place(1), done);
    await vi.advanceTimersByTimeAsync(INFO_MIN_GAP_MS);
    expect(done).toHaveBeenCalledWith({ kind: 'unavailable' });
  });
});
