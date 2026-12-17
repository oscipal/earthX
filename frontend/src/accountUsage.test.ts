// The quota beside its limits (M6-18 PR 2, plan §2.6): what `GET /account` may hold, the rows of the panel, a limit reached already, and
// the words of a `429` by its `limit`.
import { describe, expect, it } from 'vitest';

import { computeToday, limitText, reachedLimit, usageOf, usageRows } from './accountUsage';
import { usageDocument } from './fixtures/account';
import { formatMoment } from './numberFormat';

const usage = (used: Partial<Record<string, number>> = {}) => usageOf(usageDocument(used))!;

describe('reading the counts', () => {
  it('reads every count with its limit and the days of a window', () => {
    expect(usage({ slot_seconds_today: 720 })).toMatchObject({
      slot_seconds_today: { used: 720, limit: 3600, days: null },
      slot_seconds_window: { used: 0, limit: 36000, days: 30 },
    });
  });

  it.each([
    ['none (an operator)', null],
    ['no object', 'lots'],
    ['a count missing', { ...usageDocument(), permalinks: undefined }],
    ['a count below zero', { ...usageDocument(), permalinks: { used: -1, limit: 50 } }],
    ['a count as text', { ...usageDocument(), result_bytes: { used: '5', limit: 10 } }],
    ['a limit that is no number', { ...usageDocument(), waiting_jobs: { used: 0, limit: Number.NaN } }],
  ])('reads nothing from %s', (_name, value) => {
    expect(usageOf(value)).toBeNull();
  });
});

describe('the rows of "Usage"', () => {
  it('says each count beside its limit, minutes rounded up', () => {
    const rows = usageRows(usage({ slot_seconds_today: 690, slot_seconds_window: 9000, running_jobs: 0, waiting_jobs: 1, result_bytes: 1.2e9, egress_bytes_window: 3.1e9, permalinks: 4 }));
    expect(rows.map((r) => [r.label, r.text])).toEqual([
      ['Compute', '12 of 60 min today'],
      ['', '2.5 of 10 h in 30 days'],
      ['Jobs', '0 of 1 running · 1 of 3 waiting'],
      ['Results', '1.2 of 10 GB kept'],
      ['Downloads', '3.1 of 50 GB in 30 days'],
      ['Permalinks', '4 of 50'],
    ]);
    expect(rows[0].tip).toContain('00:00 UTC');
  });

  it('counts a started minute, and fills the bar at the limit and not beyond', () => {
    expect(computeToday(usage({ slot_seconds_today: 1 }))).toBe('1 of 60 min today');
    const [today] = usageRows(usage({ slot_seconds_today: 5000 }));
    expect([today.share, today.full]).toEqual([1, true]);
    const [, , , results] = usageRows(usage({ result_bytes: 5e9 }));
    expect([results.share, results.full]).toEqual([0.5, false]);
  });
});

describe('a limit reached already', () => {
  it('locks nothing while there is room, nor for downloads or links that are used up', () => {
    expect(reachedLimit(null)).toBeNull();
    expect(reachedLimit(usage({ slot_seconds_today: 3599, egress_bytes_window: 50e9, permalinks: 50 }))).toBeNull();
  });

  it.each([
    [{ slot_seconds_today: 3600 }, 'Daily compute used up (60 min). A day ends at 00:00 UTC.'],
    [{ slot_seconds_window: 36000 }, 'Compute of 30 days used up (10 h).'],
    [{ waiting_jobs: 3 }, '3 jobs are waiting already. Start this one when one of them runs.'],
    [{ result_bytes: 10e9 }, 'Your results take 10 GB. Delete a job to make room.'],
  ])('names %o', (used, text) => {
    expect(reachedLimit(usage(used))).toBe(text);
  });
});

describe('the words of a 429', () => {
  const until = '2026-12-18T00:00:00+00:00';

  it.each([
    ['compute_today', `Daily compute used up (60 min). Possible again from ${formatMoment(until)}.`],
    ['compute_window', `Compute of 30 days used up (10 h). Possible again from ${formatMoment(until)}.`],
    ['downloads', `Downloads of 30 days used up (50 GB). Possible again from ${formatMoment(until)}.`],
    ['waiting', '3 jobs are waiting already. Start this one when one of them runs.'],
    ['results', 'Your results take 10 GB. Delete a job to make room.'],
    ['permalinks', 'You have 50 links. Delete one first.'],
  ])('says %s plainly, with the time in the time of the browser', (code, text) => {
    expect(limitText(code, until, usage(), 'raw')).toBe(text);
  });

  it('leaves out what it does not know: the amount without the counts, the time without `until`', () => {
    expect(limitText('compute_today', null, null, 'raw')).toBe('Daily compute used up.');
    expect(limitText('permalinks', null, null, 'raw')).toBe('You have as many links as you may. Delete one first.');
  });

  it('keeps the words of api for a limit it does not know', () => {
    expect(limitText('something_new', until, usage(), 'the words of api')).toBe('the words of api');
  });
});
