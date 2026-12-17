// The quota of the account beside its limits (M6-18 PR 2, plan §2.6): the counts of `GET /account` (`usage`), the lines the panel
// "Account" and the processing panel show, a limit that is reached already, and the words for a `429` of the quota by its `limit`.

import { formatMoment } from './numberFormat';

export interface Counter {
  used: number;
  limit: number;
  days: number | null;
}

export interface Usage {
  running_jobs: Counter;
  waiting_jobs: Counter;
  slot_seconds_today: Counter;
  slot_seconds_window: Counter;
  result_bytes: Counter;
  egress_bytes_window: Counter;
  permalinks: Counter;
}

const KEYS: readonly (keyof Usage)[] = [
  'running_jobs',
  'waiting_jobs',
  'slot_seconds_today',
  'slot_seconds_window',
  'result_bytes',
  'egress_bytes_window',
  'permalinks',
];

// The codes of `jobs.limits.CODES` that a `429` of the quota names.
export type LimitCode = 'compute_today' | 'compute_window' | 'waiting' | 'results' | 'downloads' | 'permalinks';
export const LIMIT_CODES: readonly LimitCode[] = ['compute_today', 'compute_window', 'waiting', 'results', 'downloads', 'permalinks'];

const count = (value: unknown): number | null => (typeof value === 'number' && Number.isFinite(value) && value >= 0 ? value : null);

function counterOf(value: unknown): Counter | null {
  if (!value || typeof value !== 'object') return null;
  const v = value as Record<string, unknown>;
  const used = count(v.used);
  const limit = count(v.limit);
  if (used === null || limit === null) return null;
  return { used, limit, days: count(v.days) };
}

// The counts of `GET /account`; `null` for an operator (no quota), without the queue, or for a document this build cannot read.
export function usageOf(value: unknown): Usage | null {
  if (!value || typeof value !== 'object') return null;
  const v = value as Record<string, unknown>;
  const entries = KEYS.map((key) => [key, counterOf(v[key])] as const);
  if (entries.some(([, counter]) => counter === null)) return null;
  return Object.fromEntries(entries) as unknown as Usage;
}

// One decimal where it says something: "2.5", "10".
const oneDecimal = (value: number): string => String(Math.round(value * 10) / 10);

// Seconds as the limit counts them: whole minutes (rounded up, so that a started minute shows) below two hours, else hours.
function time(used: number, limit: number): string {
  if (limit < 7200) return `${Math.ceil(used / 60)} of ${Math.round(limit / 60)} min`;
  return `${oneDecimal(used / 3600)} of ${oneDecimal(limit / 3600)} h`;
}

const UNITS: readonly [number, string][] = [
  [1e9, 'GB'],
  [1e6, 'MB'],
  [1e3, 'kB'],
];

// Bytes in the unit of the limit: "1.2 of 10 GB".
function size(used: number, limit: number): string {
  const [step, unit] = UNITS.find(([s]) => limit >= s) ?? [1, 'B'];
  return `${oneDecimal(used / step)} of ${oneDecimal(limit / step)} ${unit}`;
}

const limitTime = (seconds: number): string => (seconds < 7200 ? `${Math.round(seconds / 60)} min` : `${oneDecimal(seconds / 3600)} h`);
const limitSize = (bytes: number): string => size(0, bytes).replace(/^0 of /u, '');
const daysOf = (counter: Counter): number => counter.days ?? 30;

export interface UsageRow {
  label: string;
  text: string;
  // Share of the limit, 0–1, for the bar; the first count of a row with two.
  share: number;
  full: boolean;
  tip: string | null;
}

const share = (c: Counter): number => (c.limit > 0 ? Math.min(1, c.used / c.limit) : 1);
const full = (c: Counter): boolean => c.used >= c.limit;

export const COMPUTE_TIP = 'Compute counts the time a job holds a slot of the server, from start to end. A day ends at 00:00 UTC.';

// "12 of 60 min today", the line of the processing panel.
export const computeToday = (usage: Usage): string => `${time(usage.slot_seconds_today.used, usage.slot_seconds_today.limit)} today`;

// The rows of "Usage" in the panel "Account" (plan §2.6).
export function usageRows(usage: Usage): UsageRow[] {
  const u = usage;
  const window = (c: Counter) => `in ${daysOf(c)} days`;
  return [
    { label: 'Compute', text: computeToday(u), share: share(u.slot_seconds_today), full: full(u.slot_seconds_today), tip: COMPUTE_TIP },
    {
      label: '',
      text: `${time(u.slot_seconds_window.used, u.slot_seconds_window.limit)} ${window(u.slot_seconds_window)}`,
      share: share(u.slot_seconds_window),
      full: full(u.slot_seconds_window),
      tip: null,
    },
    {
      label: 'Jobs',
      text: `${u.running_jobs.used} of ${u.running_jobs.limit} running · ${u.waiting_jobs.used} of ${u.waiting_jobs.limit} waiting`,
      share: share(u.waiting_jobs),
      full: full(u.waiting_jobs),
      tip: null,
    },
    { label: 'Results', text: `${size(u.result_bytes.used, u.result_bytes.limit)} kept`, share: share(u.result_bytes), full: full(u.result_bytes), tip: null },
    {
      label: 'Downloads',
      text: `${size(u.egress_bytes_window.used, u.egress_bytes_window.limit)} ${window(u.egress_bytes_window)}`,
      share: share(u.egress_bytes_window),
      full: full(u.egress_bytes_window),
      tip: null,
    },
    { label: 'Permalinks', text: `${u.permalinks.used} of ${u.permalinks.limit}`, share: share(u.permalinks), full: full(u.permalinks), tip: null },
  ];
}

const again = (until: string | null): string => (until ? ` Possible again from ${formatMoment(until)}.` : '');
const amount = (text: string | null): string => (text ? ` (${text})` : '');

// The words for a refusal of the quota (`429` with `limit`, plan §2.6). Without the counts the amounts are left out; an unknown code
// keeps the words of `api`.
export function limitText(code: string, until: string | null, usage: Usage | null, detail: string): string {
  const u = usage;
  switch (code) {
    case 'compute_today':
      return `Daily compute used up${amount(u && limitTime(u.slot_seconds_today.limit))}.${again(until)}`;
    case 'compute_window':
      return `Compute of ${u ? daysOf(u.slot_seconds_window) : 30} days used up${amount(u && limitTime(u.slot_seconds_window.limit))}.${again(until)}`;
    case 'waiting':
      return `${u ? `${u.waiting_jobs.limit} jobs are` : 'Too many jobs are'} waiting already. Start this one when one of them runs.`;
    case 'results':
      return `Your results take ${u ? limitSize(u.result_bytes.limit) : 'all the room there is'}. Delete a job to make room.`;
    case 'downloads':
      return `Downloads of ${u ? daysOf(u.egress_bytes_window) : 30} days used up${amount(u && limitSize(u.egress_bytes_window.limit))}.${again(until)}`;
    case 'permalinks':
      return `You have ${u ? `${u.permalinks.limit} links` : 'as many links as you may'}. Delete one first.`;
    default:
      return detail;
  }
}

// A limit that is reached already, so that no start can pass (plan §2.6: compute of the day or the window, waiting jobs, results);
// `null` while there is room. A cached result would be refused as well (#552 question 2 = 1).
export function reachedLimit(usage: Usage | null): string | null {
  if (!usage) return null;
  if (full(usage.waiting_jobs)) return limitText('waiting', null, usage, '');
  if (full(usage.slot_seconds_today)) return `Daily compute used up (${limitTime(usage.slot_seconds_today.limit)}). A day ends at 00:00 UTC.`;
  if (full(usage.slot_seconds_window)) return limitText('compute_window', null, usage, '');
  if (full(usage.result_bytes)) return limitText('results', null, usage, '');
  return null;
}
