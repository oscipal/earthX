// @vitest-environment jsdom
// The jobs of the account (M6-18 PR 2, plan §2.5): the server lists them, the browser keeps under a key of its own
// only what the server does not know, signing out empties that key, and the list of before stays for `locked`.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { useAccountStore } from './accountStore';
import { ACCOUNT_SHELF_KEY, SHELF_KEY } from './jobShelf';
import type { Order, StatusInfo } from './processing';
import { refreshAccountJobsSoon, resetJobs, setTrackerOptions, useProcessingStore } from './processingStore';

const MINE = 'AbCdEfGhIjKlMnOpQrSt_-';
const ELSEWHERE = 'ZZZZZZZZZZZZZZZZZZZZZZ';
const OLD = 'YYYYYYYYYYYYYYYYYYYYYY';
const LATER = new Date(Date.now() + 7 * 86_400_000).toISOString();
const ORDER: Order = {
  recipe_version: 2,
  inputs: [{ name: 'a', dataset: 'd', groups: [['s']] }],
  steps: [],
  output: { kind: 'raster', format: 'cog', dtype: 'float32', bands: ['red'] },
};

const statusDoc = (jobID: string, status = 'successful', created = '2026-12-10T10:00:00Z') => ({
  processID: 'recipe', type: 'process', jobID, status, message: '', progress: 100, created, expires: LATER, recipeID: 'r', links: [],
});
const response = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': status >= 400 ? 'application/problem+json' : 'application/json' } });

const shelfJob = (jobID: string, over: Record<string, unknown> = {}) => ({
  jobID, expires: LATER, title: 'My title', titleDefault: 'Recipe', createdAt: '2026-12-10T10:00:00Z', archived: false, groupId: null,
  batchId: null, part: null, range: null, bandRanges: {}, shownBand: null, dates: null, order: ORDER, deletedUntil: null,
  serverDeleted: false, lost: false, superseded: false, ...over,
});
const keep = (key: string, jobs: unknown[]) => localStorage.setItem(key, JSON.stringify({ v: 1, jobs, batches: [], groups: [] }));
const kept = (key: string) => JSON.parse(localStorage.getItem(key) ?? 'null');

const store = () => useProcessingStore.getState();
let calls: string[];
const listCalls = () => calls.filter((c) => c.startsWith('GET /processing/jobs?'));
let listed: () => Response;

beforeEach(() => {
  localStorage.clear();
  sessionStorage.clear();
  calls = [];
  listed = () => response({ jobs: [statusDoc(MINE), statusDoc(ELSEWHERE)], links: [] });
  setTrackerOptions({ EventSource: null, fetchJob: vi.fn(async (id: string) => statusDoc(id) as unknown as StatusInfo), pollMs: 60_000 });
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: RequestInit) => {
      calls.push(`${init?.method ?? 'GET'} ${url}`);
      if (url.startsWith('/processing/jobs?')) return listed();
      if (url === '/account/logout') return new Response(null, { status: 204 });
      return response({ title: 'Not found' }, 404);
    }),
  );
});

afterEach(() => {
  setTrackerOptions({});
  resetJobs();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

async function signedIn() {
  store().setJobSource('signedIn');
  await vi.waitFor(() => expect(store().jobs.length).toBeGreaterThan(0));
}

describe('the list of a signed-in account', () => {
  it('asks the server once, with a limit it allows, and shows what it lists', async () => {
    await signedIn();
    expect(listCalls()).toEqual(['GET /processing/jobs?limit=100']);
    expect(store().jobSource).toBe('account');
    expect(store().jobs.map((j) => j.jobID).sort()).toEqual([MINE, ELSEWHERE].sort());
  });

  it('keeps the title and the order this browser has, and names a job from elsewhere by its time', async () => {
    keep(ACCOUNT_SHELF_KEY, [shelfJob(MINE)]);
    await signedIn();
    const mine = store().jobs.find((j) => j.jobID === MINE)!;
    const other = store().jobs.find((j) => j.jobID === ELSEWHERE)!;
    expect(mine).toMatchObject({ title: 'My title', order: ORDER });
    expect(other.order).toBeNull();
    expect(other.title).toMatch(/^Job of /);
  });

  it('writes the account key only, and leaves the list of before as it is', async () => {
    keep(SHELF_KEY, [shelfJob(OLD, { title: 'Before accounts' })]);
    const before = localStorage.getItem(SHELF_KEY);
    await signedIn();
    expect(store().jobs.some((j) => j.jobID === OLD)).toBe(false);
    expect(localStorage.getItem(SHELF_KEY)).toBe(before);
    expect(kept(ACCOUNT_SHELF_KEY).jobs.map((j: { jobID: string }) => j.jobID).sort()).toEqual([MINE, ELSEWHERE].sort());
  });

  it('drops a kept row the server no longer lists, unless it can still be restored', async () => {
    const tomorrow = new Date(Date.now() + 86_400_000).toISOString();
    keep(ACCOUNT_SHELF_KEY, [shelfJob(OLD), shelfJob('XXXXXXXXXXXXXXXXXXXXXX', { deletedUntil: tomorrow, serverDeleted: true })]);
    await signedIn();
    const ids = store().jobs.map((j) => j.jobID);
    expect(ids).not.toContain(OLD);
    expect(ids).toContain('XXXXXXXXXXXXXXXXXXXXXX');
    expect(kept(ACCOUNT_SHELF_KEY).jobs.map((j: { jobID: string }) => j.jobID)).not.toContain(OLD);
  });

  it('shows what the browser kept, and writes nothing over it, when the list cannot be had', async () => {
    keep(ACCOUNT_SHELF_KEY, [shelfJob(MINE)]);
    const before = localStorage.getItem(ACCOUNT_SHELF_KEY);
    listed = () => response({ title: 'down' }, 503);
    await signedIn();
    expect(store().jobs.map((j) => j.jobID)).toEqual([MINE]);
    expect(localStorage.getItem(ACCOUNT_SHELF_KEY)).toBe(before);
  });

  it('ignores a list that comes back after the account was signed out', async () => {
    let answer: (r: Response) => void = () => undefined;
    listed = () => new Response(null);
    vi.mocked(fetch).mockImplementationOnce(() => new Promise<Response>((resolve) => (answer = resolve)));
    store().setJobSource('signedIn');
    store().setJobSource('signedOut');
    answer(response({ jobs: [statusDoc(MINE)], links: [] }));
    await new Promise((r) => setTimeout(r, 0));
    expect(store().jobs).toEqual([]);
    expect(localStorage.getItem(ACCOUNT_SHELF_KEY)).toBeNull();
  });

  it('asks again on focus only after half a minute', async () => {
    await signedIn();
    refreshAccountJobsSoon(Date.now() + 1_000);
    expect(listCalls()).toHaveLength(1);
    refreshAccountJobsSoon(Date.now() + 31_000);
    await vi.waitFor(() => expect(listCalls()).toHaveLength(2));
  });
});

describe('signed out and back to the list of the browser', () => {
  it('shows no jobs signed out and writes no key, also when something is placed', async () => {
    keep(SHELF_KEY, [shelfJob(OLD)]);
    store().setJobSource('signedOut');
    expect(store()).toMatchObject({ jobSource: 'none', jobs: [] });
    store().renameJob(OLD, 'x');
    expect(localStorage.getItem(ACCOUNT_SHELF_KEY)).toBeNull();
    expect(calls).toEqual([]);
  });

  it('empties the key of the account at "Sign out"', async () => {
    keep(ACCOUNT_SHELF_KEY, [shelfJob(MINE)]);
    keep(SHELF_KEY, [shelfJob(OLD)]);
    useAccountStore.setState({ state: 'signedIn' });
    await useAccountStore.getState().signOut();
    expect(localStorage.getItem(ACCOUNT_SHELF_KEY)).toBeNull();
    expect(kept(SHELF_KEY).jobs).toHaveLength(1);
  });

  it('takes the list of the browser up again without accounts, and asks the server nothing', () => {
    keep(SHELF_KEY, [shelfJob(OLD)]);
    store().setJobSource('off');
    expect(store().jobSource).toBe('browser');
    expect(store().jobs.map((j) => j.jobID)).toEqual([OLD]);
    expect(calls).toEqual([]);
  });

  it('keeps the browser list while the account cannot be told', () => {
    keep(SHELF_KEY, [shelfJob(OLD)]);
    store().setJobSource('unknown');
    expect(store().jobs.map((j) => j.jobID)).toEqual([OLD]);
  });
});
