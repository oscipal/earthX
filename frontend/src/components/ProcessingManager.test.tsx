// @vitest-environment jsdom
//
// The processing manager (UI-01 §6.10): rows, rename, archive, groups, filter, a batch as one row, what the
// browser kept, and what it says when it kept less. No backend: `fetch` answers by route.

import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { HttpError } from '../api';
import { batchEntry, finished, jobEntry, jobId, NOW, status } from '../fixtures/jobEntries';
import { SHELF_KEY } from '../jobShelf';
import { resetJobs, setTrackerOptions, useProcessingStore } from '../processingStore';
import css from '../index.css?raw';
import { useAppStore } from '../store';
import tokens from '../tokens.css?raw';
import ProcessingManager, { ADD_TO_LAYERS_TIP, ALREADY_A_LAYER_TIP, GROUP_NOT_EMPTY_TIP, KEPT_ACCOUNT_TIP, KEPT_HERE_TIP, NOT_KEPT_TEXT, SIGNED_OUT_TEXT, STORAGE_FULL_TIP } from './ProcessingManager';
import { ORDER_ELSEWHERE_TIP } from '../jobState';
import { tipOf } from '../fixtures/tips';

declare global {
  // eslint-disable-next-line no-var
  var IS_REACT_ACT_ENVIRONMENT: boolean;
}

const BATCH = 'b'.repeat(32);
const GROUP = 'a'.repeat(32);
const OTHER_GROUP = 'c'.repeat(32);

let container: HTMLDivElement;
let root: Root;
let routes: Record<string, (init?: RequestInit) => Response>;
let fetchMock: ReturnType<typeof vi.fn>;

const doc = (jobID: string, state: string, progress = 0) => ({
  processID: 'recipe',
  type: 'process',
  jobID,
  status: state,
  message: '',
  progress,
  created: '2026-10-10T10:00:00Z',
  expires: new Date(Date.now() + 7 * 86_400_000).toISOString(),
  recipeID: 'r',
  links: [],
});
const json = (body: unknown, code = 200) =>
  new Response(JSON.stringify(body), { status: code, headers: { 'Content-Type': code >= 400 ? 'application/problem+json' : 'application/json' } });

beforeEach(() => {
  globalThis.IS_REACT_ACT_ENVIRONMENT = true;
  vi.useFakeTimers({ toFake: ['Date'], now: NOW });
  localStorage.clear();
  sessionStorage.clear();
  routes = {};
  fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    const route = routes[`${init?.method ?? 'GET'} ${url}`];
    return route ? route(init) : json({ type: 'about:blank', title: 'Not found', status: 404 }, 404);
  });
  vi.stubGlobal('fetch', fetchMock);
  setTrackerOptions({ EventSource: null, fetchJob: async (id) => status({ jobID: id }), pollMs: 60_000 });
  resetJobs();
  container = document.createElement('div');
  document.body.append(container);
  root = createRoot(container);
});

afterEach(() => {
  setTrackerOptions({});
  act(() => root.unmount());
  container.remove();
  resetJobs();
  localStorage.clear();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

const mount = () => act(() => root.render(<ProcessingManager />));
const put = (patch: Partial<ReturnType<typeof useProcessingStore.getState>>) => act(() => useProcessingStore.setState(patch));
const click = (element: Element | null | undefined) => {
  if (!element) throw new Error(`nothing to click in ${container.textContent}`);
  act(() => element.dispatchEvent(new MouseEvent('click', { bubbles: true })));
};
const button = (label: string | RegExp, within: ParentNode = container): HTMLButtonElement => {
  const found = [...within.querySelectorAll('button')].find((b) => (typeof label === 'string' ? b.textContent?.trim() === label || b.getAttribute('aria-label') === label : label.test(b.textContent ?? '') || label.test(b.getAttribute('aria-label') ?? '')));
  if (!found) throw new Error(`no button ${String(label)} in ${container.textContent}`);
  return found;
};
const rows = () => [...container.querySelectorAll<HTMLElement>('.pm-rows > .pm-row')];
const titles = () => rows().map((r) => r.querySelector('.pm-title')?.textContent);
const menuOf = (row: Element) => click(row.querySelector('button[aria-haspopup="menu"]'));
// An item of the menu by its name; the key at the right edge is no part of the name.
const item = (label: string) => {
  const found = [...document.querySelectorAll<HTMLButtonElement>('[role="menu"] button')].find((b) => (b.querySelector('.pm-menu-label')?.textContent ?? b.textContent?.trim()) === label);
  if (!found) throw new Error(`no menu item ${label}`);
  return found;
};
const stored = () => JSON.parse(localStorage.getItem(SHELF_KEY)!);
const type = (input: HTMLInputElement, value: string) => {
  const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value')!.set!;
  act(() => {
    setter.call(input, value);
    input.dispatchEvent(new Event('input', { bubbles: true }));
  });
};
const key = (target: Element, name: string) => act(() => target.dispatchEvent(new KeyboardEvent('keydown', { key: name, bubbles: true, cancelable: true })));
// An entry of the menu "⋯" in the head of a group: opened first, then found in the pop-up over the window.
const groupItem = (group: string, label: string): HTMLButtonElement => {
  click(container.querySelector(`.pm-group[aria-label="${group}"] button[aria-label="Actions for ${group}"]`));
  return document.querySelector<HTMLButtonElement>(`[role="menuitem"][aria-label="${label}"]`)!;
};
const field = () => container.querySelector<HTMLInputElement>('input.pm-rename')!;

describe('the rows', () => {
  it('says "No jobs yet." where there is none, and "No active jobs." where all are archived', () => {
    mount();
    expect(container.querySelector('.pm-empty')?.textContent).toBe('No jobs yet.');
    put({ jobs: [jobEntry(1, { archived: true })] });
    expect(container.querySelector('.pm-empty')?.textContent).toBe('No active jobs.');
  });

  it('asks to sign in, not "No jobs yet.", while the account is signed out (M6-18 §2.5)', () => {
    put({ jobSource: 'none' });
    mount();
    expect(container.querySelector('.pm-empty')?.textContent).toBe(SIGNED_OUT_TEXT);
  });

  it('says where the jobs are kept: in this browser, or by the account', () => {
    mount();
    expect(container.querySelector('.pm-head [data-tip]')?.getAttribute('data-tip')).toBe(KEPT_HERE_TIP);
    put({ jobSource: 'account' });
    expect(container.querySelector('.pm-head [data-tip]')?.getAttribute('data-tip')).toBe(KEPT_ACCOUNT_TIP);
  });

  it('locks "Run again" of an account job whose order this browser never kept, and says why', () => {
    put({ jobSource: 'account', jobs: [jobEntry(1, { phase: 'failed', order: null })] });
    mount();
    const retry = rows()[0].querySelector('button[aria-label^="Run again"]');
    expect(retry?.getAttribute('aria-disabled')).toBe('true');
    expect(retry?.getAttribute('data-tip')).toBe(ORDER_ELSEWHERE_TIP);
    click(retry);
    expect(fetchMock).not.toHaveBeenCalledWith('/processes/recipe/execution', expect.anything());
    put({ jobSource: 'browser' });
    expect(rows()[0].querySelector('button[aria-label^="Run again"]')).toBeNull();
  });

  it('lists a job with its title, progress and expiry, the newest first', () => {
    put({ jobs: [jobEntry(2), jobEntry(1, { status: status({ progress: 70 }) })] });
    mount();
    expect(titles()).toEqual(['Band math · Sentinel-2 L2A · 1 Oct', 'Band math · Sentinel-2 L2A · 2 Oct']);
    const first = rows()[0];
    expect(first.querySelector('.pm-state')?.textContent).toBe('70%');
    expect(first.querySelector('progress')?.getAttribute('value')).toBe('70');
    expect(first.querySelector('.pm-until')?.textContent).toMatch(/^27 Oct, \d{2}:\d{2}$/u);
  });

  it('shows a finished job as such, with "Download (ZIP)" at the end of the row and nothing else', () => {
    put({ jobs: [finished(1)] });
    mount();
    const row = rows()[0];
    expect(row.querySelector('.pm-state')?.textContent).toBe('Finished');
    expect(row.querySelector('progress')).toBeNull();
    const link = row.querySelector<HTMLAnchorElement>('a[aria-label="Download (ZIP)"]')!;
    expect(link.getAttribute('href')).toBe(`/processing/jobs/${jobId(1)}/results/result.zip`);
    expect(row.querySelectorAll('a')).toHaveLength(1);
  });

  it('keeps the place of the download when there is none, so no other symbol moves', () => {
    put({ jobs: [finished(1), jobEntry(2)] });
    mount();
    const [done, running] = rows();
    const line = (row: Element) => [...row.querySelector('.pm-line')!.children].map((c) => c.className.split(' ')[0]);
    expect(line(running)).toEqual(line(done));
    expect(running.querySelector('a')).toBeNull();
  });

  it('shows a finished job past its expiry as expired, with the reason as the tooltip of the dimmed symbol', () => {
    put({ jobs: [finished(1, { expires: new Date(NOW - 1000).toISOString() })] });
    mount();
    click(button('Expired'));
    expect(rows()[0].querySelector('.pm-state')?.textContent).toBe('Expired');
    expect(rows()[0].querySelector('a')).toBeNull();
    // Off, but reachable by keyboard, so that the reason shows on focus as well as on hover.
    const off = rows()[0].querySelector<HTMLButtonElement>('button.pm-icon[aria-disabled="true"]')!;
    expect(off.getAttribute('data-tip')).toBe('Expired: results are kept for 7 days.');
    expect(off.disabled).toBe(false);
    // The date stays, so the user can see when it went.
    expect(rows()[0].querySelector('.pm-until')?.textContent).toMatch(/^\d{1,2} Oct, \d{2}:\d{2}$/u);
  });

  it('shows a failed job with its reason, and a cancelled one as cancelled', () => {
    put({ jobs: [jobEntry(1, { phase: 'failed', failure: 'The source failed' }), jobEntry(2, { phase: 'dismissed' })] });
    mount();
    expect(rows()[0].querySelector('.pm-state')?.textContent).toBe('Failed');
    expect(rows()[0].querySelector('.pm-fault')?.textContent).toBe('The source failed');
    expect(rows()[1].querySelector('.pm-state')?.textContent).toBe('Cancelled');
  });

  it('names a job without a title, and cuts a long one to the line with the whole name as the tooltip', () => {
    const long = 'x'.repeat(200);
    put({ jobs: [jobEntry(1, { title: null, titleDefault: null }), jobEntry(2, { title: long })] });
    mount();
    expect(titles()[0]).toBe('Untitled job');
    expect(rows()[1].querySelector('.pm-open')?.getAttribute('data-tip')).toBe(long);
  });

  it('opens the details of a job in the processing window with a click on the row', () => {
    put({ jobs: [jobEntry(1)] });
    mount();
    click(rows()[0].querySelector('.pm-open'));
    expect(useProcessingStore.getState()).toMatchObject({ open: true, detailJobID: jobId(1) });
  });

  it('has no "Methods", "Copy" or "Remove" in any state, and "Delete" only where a job is over', () => {
    put({ jobs: [finished(1), jobEntry(2), jobEntry(3, { phase: 'failed' }), jobEntry(4, { phase: 'gone' })] });
    mount();
    click(button('All'));
    const deletable = rows().map((row) => {
      menuOf(row);
      const has = [...document.querySelectorAll('[role="menu"] button')].some((b) => b.querySelector('.pm-menu-label')?.textContent === 'Delete');
      act(() => document.body.dispatchEvent(new Event('pointerdown', { bubbles: true })));
      return has;
    });
    expect(deletable).toEqual([true, false, true, true]);
    const text = container.textContent ?? '';
    for (const word of ['Methods', 'Copy', 'Remove']) expect(text).not.toContain(word);
    expect(container.querySelector('[data-tip*="Remove"], [aria-label*="Remove"]')).toBeNull();
  });
});

describe('the menu of a row', () => {
  it('offers rename, move, archive and, for a running job, cancel; for a finished one no cancel', () => {
    put({ jobs: [jobEntry(1), finished(2)] });
    mount();
    menuOf(rows()[0]);
    expect([...document.querySelectorAll('[role="menu"] button')].map((b) => b.textContent)).toEqual(['RenameR', 'Move to group…G', 'ArchiveA', 'Cancel']);
    // A real click begins with a press beside the open menu, which closes it.
    act(() => document.body.dispatchEvent(new Event('pointerdown', { bubbles: true })));
    menuOf(rows()[1]);
    expect([...document.querySelectorAll('[role="menu"] button')].map((b) => b.textContent)).toEqual(['RenameR', 'Move to group…G', 'ArchiveA', 'DeleteD']);
  });

  it('stays open on Escape, with the focus where it was (Otto, 2.11.2026: Esc closes nothing)', () => {
    put({ jobs: [jobEntry(1)] });
    mount();
    menuOf(rows()[0]);
    const first = document.querySelector<HTMLElement>('[role="menu"] button')!;
    act(() => first.focus());
    key(first, 'Escape');
    expect(document.querySelector('[role="menu"]')).not.toBeNull();
    expect(document.activeElement).toBe(first);
  });

  it('lies outside the scrolling list, over the whole window, so the panel cannot cut it off', () => {
    put({ jobs: [jobEntry(1)] });
    mount();
    menuOf(rows()[0]);
    const menu = document.querySelector<HTMLElement>('[role="menu"]')!;
    expect(container.contains(menu)).toBe(false);
    expect(menu.closest('.pm-list')).toBeNull();
    expect(menu.style.position).toBe('fixed');
  });

  it('puts the focus in the menu when it opens, keeps it there for the list of groups, and moves it with the arrow keys', () => {
    put({ jobs: [jobEntry(1)], groups: [{ id: GROUP, name: 'Field 7' }] });
    mount();
    menuOf(rows()[0]);
    const items = () => [...document.querySelectorAll<HTMLElement>('[role="menu"] button')];
    expect(document.activeElement).toBe(items()[0]);
    key(items()[0], 'ArrowDown');
    expect(document.activeElement).toBe(items()[1]);
    key(items()[1], 'ArrowUp');
    key(items()[0], 'ArrowUp');
    expect(document.activeElement).toBe(items().at(-1));
    key(items().at(-1)!, 'Home');
    expect(document.activeElement).toBe(items()[0]);
    key(items()[0], 'End');
    click(items()[1]);
    expect(items().map((b) => b.textContent)).toEqual(['Ungrouped', 'Field 7']);
    expect(document.activeElement).toBe(items()[0]);
    // A click beside it closes it from there (Esc does not, Otto, 2.11.2026).
    act(() => void document.body.dispatchEvent(new Event('pointerdown', { bubbles: true })));
    expect(document.querySelector('[role="menu"]')).toBeNull();
  });

  it('closes with a click beside it', () => {
    put({ jobs: [jobEntry(1)] });
    mount();
    menuOf(rows()[0]);
    act(() => document.body.dispatchEvent(new Event('pointerdown', { bubbles: true })));
    expect(document.querySelector('[role="menu"]')).toBeNull();
  });
});

describe('rename', () => {
  it('keeps a new title, in the list and in the browser', () => {
    put({ jobs: [jobEntry(1)] });
    mount();
    menuOf(rows()[0]);
    click(item('Rename'));
    type(field(), 'Field 7 · NDVI');
    key(field(), 'Enter');
    expect(titles()).toEqual(['Field 7 · NDVI']);
    expect(stored().jobs[0].title).toBe('Field 7 · NDVI');
  });

  it('takes no empty name: the title stays as it was (Otto, 3.11.2026)', () => {
    put({ jobs: [jobEntry(1, { title: 'Mine', titleDefault: 'Band math · Sentinel-2 L2A · 1 Oct' })] });
    mount();
    menuOf(rows()[0]);
    click(item('Rename'));
    type(field(), '   ');
    key(field(), 'Enter');
    expect(titles()).toEqual(['Mine']);
    expect(container.querySelector('input.pm-rename')).toBeNull();
  });

  it('drops the edit on Escape and keeps the title', () => {
    put({ jobs: [jobEntry(1)] });
    mount();
    menuOf(rows()[0]);
    click(item('Rename'));
    type(field(), 'Other');
    key(field(), 'Escape');
    expect(container.querySelector('input.pm-rename')).toBeNull();
    expect(titles()).toEqual(['Band math · Sentinel-2 L2A · 1 Oct']);
  });

  it('cuts a title at 200 characters', () => {
    put({ jobs: [jobEntry(1)] });
    mount();
    menuOf(rows()[0]);
    click(item('Rename'));
    expect(field().maxLength).toBe(200);
    useProcessingStore.getState().renameJob(jobId(1), 'y'.repeat(500));
    expect(useProcessingStore.getState().jobs[0].title).toHaveLength(200);
  });
});

describe('archive and the filter', () => {
  it('moves a job out of "Active" and into "All", marked, and back', () => {
    put({ jobs: [jobEntry(1), jobEntry(2)] });
    mount();
    menuOf(rows()[0]);
    click(item('Archive'));
    expect(titles()).toEqual(['Band math · Sentinel-2 L2A · 2 Oct']);
    expect(stored().jobs.find((j: { jobID: string }) => j.jobID === jobId(1)).archived).toBe(true);
    click(button('All'));
    expect(titles()).toHaveLength(2);
    expect(rows()[0].classList.contains('archived')).toBe(true);
    expect(rows()[0].querySelector('.pm-tag')?.textContent).toBe('Archived');
    menuOf(rows()[0]);
    click(item('Unarchive'));
    click(button('Active'));
    expect(titles()).toHaveLength(2);
  });

  it('keeps finished and failed jobs under "Active", and lets the expired ones go to "Expired"', () => {
    put({ jobs: [finished(1), jobEntry(2, { phase: 'failed' }), jobEntry(3, { phase: 'gone' }), finished(4, { expired: true })] });
    mount();
    expect(titles()).toEqual(['Band math · Sentinel-2 L2A · 1 Oct', 'Band math · Sentinel-2 L2A · 2 Oct']);
    click(button('Expired'));
    expect(titles()).toEqual(['Band math · Sentinel-2 L2A · 3 Oct', 'Band math · Sentinel-2 L2A · 4 Oct']);
    click(button('All'));
    expect(rows()).toHaveLength(4);
  });

  it('lists an expired job that is archived under "Expired" and "All", not under "Active"', () => {
    put({ jobs: [jobEntry(1, { phase: 'gone', archived: true }), jobEntry(2, { archived: true })] });
    mount();
    expect(rows()).toHaveLength(0);
    click(button('Expired'));
    expect(titles()).toEqual(['Band math · Sentinel-2 L2A · 1 Oct']);
    expect(rows()[0].querySelector('.pm-tag')?.textContent).toBe('Archived');
    click(button('All'));
    expect(rows()).toHaveLength(2);
  });

  it('calls a batch expired when all its parts are, and a batch with one part that still stands active', () => {
    const other = 'c'.repeat(32);
    put({
      jobs: [
        jobEntry(1, { batchId: BATCH, part: 'S1', phase: 'gone' }),
        jobEntry(2, { batchId: BATCH, part: 'S2', phase: 'gone' }),
        jobEntry(3, { batchId: other, part: 'S1', phase: 'gone' }),
        finished(4, { batchId: other, part: 'S2' }),
      ],
      batches: [batchEntry(BATCH, { title: 'Gone batch' }), batchEntry(other, { title: 'Mixed batch', createdAt: new Date(NOW - 120_000).toISOString() })],
    });
    mount();
    expect(titles()).toEqual(['Mixed batch']);
    click(button('Expired'));
    expect(titles()).toEqual(['Gone batch']);
  });

  it('says which kind of job is missing where a filter shows none', () => {
    put({ jobs: [finished(1)] });
    mount();
    click(button('Expired'));
    expect(container.querySelector('.pm-empty')?.textContent).toBe('No expired jobs.');
    click(button('Active'));
    put({ jobs: [jobEntry(1, { phase: 'gone' })] });
    expect(container.querySelector('.pm-empty')?.textContent).toBe('No active jobs.');
  });

  it('has the four tabs in the order Active, Expired, Deleted, All, with "Active" first', () => {
    mount();
    expect([...container.querySelectorAll('.pm-filter button')].map((b) => b.textContent)).toEqual(['Active', 'Expired', 'Deleted', 'All']);
    expect(button('Active').getAttribute('aria-pressed')).toBe('true');
  });

  it('remembers the filter for the next time', () => {
    put({ jobs: [jobEntry(1, { archived: true })] });
    mount();
    expect(button('Active').getAttribute('aria-pressed')).toBe('true');
    click(button('Expired'));
    expect(localStorage.getItem('earthx.jobfilter')).toBe('expired');
    click(button('All'));
    expect(localStorage.getItem('earthx.jobfilter')).toBe('all');
    act(() => root.unmount());
    root = createRoot(container);
    mount();
    expect(button('All').getAttribute('aria-pressed')).toBe('true');
    expect(rows()).toHaveLength(1);
  });

  it('falls back to "Active" for a stored filter it does not know', () => {
    localStorage.setItem('earthx.jobfilter', 'everything');
    mount();
    expect(button('Active').getAttribute('aria-pressed')).toBe('true');
  });
});

describe('groups', () => {
  it('makes a group with "New group" and shows it, empty, under its name', () => {
    put({ jobs: [jobEntry(1)] });
    mount();
    click(button('New group'));
    type(field(), 'Field 7');
    key(field(), 'Enter');
    const sections = [...container.querySelectorAll('.pm-group')].map((s) => s.getAttribute('aria-label'));
    expect(sections).toEqual(['Ungrouped', 'Field 7']);
    expect(stored().groups).toEqual([{ id: expect.stringMatching(/^[0-9a-f]{32}$/u), name: 'Field 7' }]);
  });

  it('makes no group of an empty name', () => {
    mount();
    click(button('New group'));
    type(field(), '  ');
    key(field(), 'Enter');
    expect(useProcessingStore.getState().groups).toEqual([]);
    expect(container.querySelector('input.pm-rename')).toBeNull();
  });

  it('moves a job to a group, and out of it, from the menu', () => {
    put({ jobs: [jobEntry(1), jobEntry(2)], groups: [{ id: GROUP, name: 'Field 7' }] });
    mount();
    menuOf(rows()[0]);
    click(item('Move to group…'));
    expect([...document.querySelectorAll('[role="menuitemradio"]')].map((b) => [b.textContent, b.getAttribute('aria-checked')])).toEqual([
      ['Ungrouped', 'true'],
      ['Field 7', 'false'],
    ]);
    click(item('Field 7'));
    const group = container.querySelector('.pm-group[aria-label="Field 7"]')!;
    expect(group.querySelectorAll('.pm-row')).toHaveLength(1);
    expect(stored().jobs.find((j: { jobID: string }) => j.jobID === jobId(1)).groupId).toBe(GROUP);
    menuOf(group.querySelector('.pm-row')!);
    click(item('Move to group…'));
    click(item('Ungrouped'));
    expect(group.querySelectorAll('.pm-row')).toHaveLength(0);
  });

  it('does not move a job to a group that does not exist', () => {
    put({ jobs: [jobEntry(1)] });
    useProcessingStore.getState().moveToGroup({ jobID: jobId(1) }, OTHER_GROUP);
    expect(useProcessingStore.getState().jobs[0].groupId).toBeNull();
  });

  it('renames a group, and keeps its jobs', () => {
    put({ jobs: [jobEntry(1, { groupId: GROUP })], groups: [{ id: GROUP, name: 'Field 7' }] });
    mount();
    click(groupItem('Field 7', 'Rename Field 7'));
    type(field(), 'Field 8');
    key(field(), 'Enter');
    expect(container.querySelector('.pm-group[aria-label="Field 8"] .pm-group-head h3')?.textContent).toBe('Field 8');
    expect(container.querySelector('.pm-group[aria-label="Field 8"] .pm-row')).not.toBeNull();
    expect(stored().groups[0].name).toBe('Field 8');
  });

  it('lets only an empty group go, and a group that holds an archived job is not empty', () => {
    put({ jobs: [jobEntry(1, { groupId: GROUP, archived: true })], groups: [{ id: GROUP, name: 'Field 7' }, { id: OTHER_GROUP, name: 'Empty' }] });
    mount();
    const full = groupItem('Field 7', 'Remove Field 7: ' + GROUP_NOT_EMPTY_TIP);
    expect(full.getAttribute('aria-disabled')).toBe('true');
    expect(tipOf(full)).toBe(GROUP_NOT_EMPTY_TIP);
    click(full);
    expect(useProcessingStore.getState().groups).toHaveLength(2);
    expect(useProcessingStore.getState().removeGroup(GROUP)).toBe(false);
    click(groupItem('Empty', 'Remove Empty'));
    expect(useProcessingStore.getState().groups.map((g) => g.name)).toEqual(['Field 7']);
  });

  it('stays removed after a reload: the union with the browser does not give it back', () => {
    put({ groups: [{ id: GROUP, name: 'Field 7' }] });
    act(() => {
      useProcessingStore.getState().createGroup('Other');
    });
    expect(stored().groups).toHaveLength(2);
    act(() => {
      useProcessingStore.getState().removeGroup(GROUP);
    });
    expect(stored().groups.map((g: { name: string }) => g.name)).toEqual(['Other']);
    act(() => resetJobs());
    act(() => useProcessingStore.getState().resumeJobs());
    expect(useProcessingStore.getState().groups.map((g) => g.name)).toEqual(['Other']);
  });

  it('shows a job whose group is gone as ungrouped', () => {
    put({ jobs: [jobEntry(1, { groupId: OTHER_GROUP })], groups: [] });
    mount();
    expect(titles()).toHaveLength(1);
    expect(container.querySelectorAll('.pm-group')).toHaveLength(1);
  });

  it('puts the ungrouped first, then the groups in the order they were made', () => {
    put({ jobs: [jobEntry(1, { groupId: OTHER_GROUP }), jobEntry(2), jobEntry(3, { groupId: GROUP })], groups: [{ id: GROUP, name: 'First' }, { id: OTHER_GROUP, name: 'Second' }] });
    mount();
    expect([...container.querySelectorAll('.pm-group')].map((s) => s.getAttribute('aria-label'))).toEqual(['Ungrouped', 'First', 'Second']);
  });
});

const press = (target: Element, name: string, init: KeyboardEventInit = {}) => {
  const event = new KeyboardEvent('keydown', { key: name, bubbles: true, cancelable: true, ...init });
  act(() => target.dispatchEvent(event));
  return event;
};
const openButton = (row: Element) => row.querySelector<HTMLButtonElement>('.pm-open')!;

describe('the keys of a focused row (R, G, A)', () => {
  it('rename with R, and the key is not typed into the field that opens', () => {
    put({ jobs: [jobEntry(1)] });
    mount();
    const event = press(openButton(rows()[0]), 'r');
    expect(event.defaultPrevented).toBe(true);
    expect(field().value).toBe('Band math · Sentinel-2 L2A · 1 Oct');
    key(field(), 'Escape');
    expect(titles()).toEqual(['Band math · Sentinel-2 L2A · 1 Oct']);
  });

  it('take the capital letters as well', () => {
    put({ jobs: [jobEntry(1)] });
    mount();
    press(openButton(rows()[0]), 'R', { shiftKey: true });
    expect(container.querySelector('input.pm-rename')).not.toBeNull();
  });

  it('open the list of groups with G, with the focus in it', () => {
    put({ jobs: [jobEntry(1)], groups: [{ id: GROUP, name: 'Field 7' }] });
    mount();
    press(openButton(rows()[0]), 'g');
    expect([...document.querySelectorAll('[role="menuitemradio"]')].map((b) => b.textContent)).toEqual(['Ungrouped', 'Field 7']);
    expect(document.activeElement).toBe(document.querySelector('[role="menuitemradio"]'));
    click(item('Field 7'));
    expect(useProcessingStore.getState().jobs[0].groupId).toBe(GROUP);
  });

  it('archive with A, and bring back with A from "All"', () => {
    put({ jobs: [jobEntry(1)] });
    mount();
    press(openButton(rows()[0]), 'a');
    expect(rows()).toHaveLength(0);
    expect(stored().jobs[0].archived).toBe(true);
    click(button('All'));
    press(openButton(rows()[0]), 'A');
    expect(useProcessingStore.getState().jobs[0].archived).toBe(false);
  });

  it('work from every symbol of the row, not only from its title', () => {
    put({ jobs: [finished(1)] });
    mount();
    press(rows()[0].querySelector('a[aria-label="Download (ZIP)"]')!, 'a');
    expect(rows()).toHaveLength(0);
  });

  it('act on a batch as a whole: rename, move, archive with its parts', () => {
    put({ jobs: [jobEntry(1, { batchId: BATCH, part: 'S1' }), jobEntry(2, { batchId: BATCH, part: 'S2' })], batches: [batchEntry(BATCH)], groups: [{ id: GROUP, name: 'Field 7' }] });
    mount();
    press(openButton(rows()[0]), 'r');
    expect(container.querySelector('input.pm-rename')).not.toBeNull();
    key(field(), 'Escape');
    press(openButton(rows()[0]), 'g');
    click(item('Field 7'));
    expect(useProcessingStore.getState().jobs.map((j) => j.groupId)).toEqual([GROUP, GROUP]);
    press(openButton(container.querySelector('.pm-group[aria-label="Field 7"] .pm-row')!), 'a');
    expect(useProcessingStore.getState().jobs.every((j) => j.archived)).toBe(true);
  });

  it('act on the batch for a part of it: a part has no keys of its own', () => {
    put({ jobs: [jobEntry(1, { batchId: BATCH, part: 'S1' })], batches: [batchEntry(BATCH)] });
    mount();
    click(button(/^Show the parts of/u));
    const part = container.querySelector<HTMLElement>('.pm-parts .pm-row')!;
    press(openButton(part), 'a');
    expect(useProcessingStore.getState().batches[0].archived).toBe(true);
    expect(useProcessingStore.getState().jobs[0].archived).toBe(true);
    expect(part.hasAttribute('aria-keyshortcuts')).toBe(false);
  });

  it('are never taken in a field: the rename field, the name of a new group', () => {
    put({ jobs: [jobEntry(1)] });
    mount();
    press(openButton(rows()[0]), 'r');
    for (const letter of ['a', 'g', 'r']) expect(press(field(), letter).defaultPrevented).toBe(false);
    expect(rows()).toHaveLength(1);
    key(field(), 'Escape');
    click(button('New group'));
    expect(press(field(), 'a').defaultPrevented).toBe(false);
    expect(useProcessingStore.getState().jobs[0].archived).toBe(false);
  });

  it('are taken once in the menu, by the menu: the key of the row does not run a second time', () => {
    put({ jobs: [jobEntry(1)] });
    mount();
    menuOf(rows()[0]);
    press(document.activeElement!, 'a');
    // One archive, not two that cancel each other out.
    expect(useProcessingStore.getState().jobs[0].archived).toBe(true);
  });

  it.each([['ctrlKey'], ['altKey'], ['metaKey']])('leave a key with %s to the browser', (modifier) => {
    put({ jobs: [jobEntry(1)] });
    mount();
    const event = press(openButton(rows()[0]), 'a', { [modifier]: true });
    expect(event.defaultPrevented).toBe(false);
    expect(useProcessingStore.getState().jobs[0].archived).toBe(false);
  });

  it('leave every other key alone', () => {
    put({ jobs: [jobEntry(1)] });
    mount();
    for (const other of ['b', 'x', 'Delete', 'Enter', 'ArrowDown']) expect(press(openButton(rows()[0]), other).defaultPrevented).toBe(false);
    expect(useProcessingStore.getState().jobs).toHaveLength(1);
  });

  it('do not reach a row that has not the focus: a key on the list does nothing', () => {
    put({ jobs: [jobEntry(1)] });
    mount();
    press(container.querySelector('.pm-list')!, 'a');
    expect(useProcessingStore.getState().jobs[0].archived).toBe(false);
  });

  it('are shown in the menu at the right edge, as a quiet mark a screen reader skips', () => {
    put({ jobs: [jobEntry(1)] });
    mount();
    menuOf(rows()[0]);
    for (const entry of document.querySelectorAll('[role="menu"] button')) {
      const mark = entry.querySelector('.pm-key');
      if (!mark) continue;
      expect(mark.getAttribute('aria-hidden')).toBe('true');
      expect(entry.lastElementChild).toBe(mark);
    }
    expect(css).toMatch(/\.pm-key\s*\{[^}]*margin-left:\s*auto;[^}]*color:\s*var\(--muted\)/u);
    expect(css).toMatch(/\.pm-menu-list button\s*\{[^}]*justify-content:\s*space-between/u);
  });

  it('are named on the row for a screen reader', () => {
    put({ jobs: [jobEntry(1)] });
    mount();
    expect(rows()[0].getAttribute('aria-keyshortcuts')).toBe('R G A D');
    menuOf(rows()[0]);
    const entries = [...document.querySelectorAll('[role="menu"] button')];
    expect(entries.map((b) => [b.textContent, b.getAttribute('aria-keyshortcuts')])).toEqual([
      ['RenameR', 'R'],
      ['Move to group…G', 'G'],
      ['ArchiveA', 'A'],
      ['Cancel', null],
    ]);
  });

  it('have no key for the Delete key of the keyboard: only the letter D deletes', () => {
    put({ jobs: [finished(1)] });
    mount();
    press(openButton(rows()[0]), 'Delete');
    expect(useProcessingStore.getState().jobs[0].deletedUntil).toBeNull();
  });

  it('give the focus back to the row once a rename ends, by Enter or by Escape', () => {
    put({ jobs: [jobEntry(1)] });
    mount();
    press(openButton(rows()[0]), 'r');
    type(field(), 'New');
    key(field(), 'Enter');
    expect(document.activeElement).toBe(openButton(rows()[0]));
    press(openButton(rows()[0]), 'r');
    key(field(), 'Escape');
    expect(document.activeElement).toBe(openButton(rows()[0]));
  });
});

describe('the letters of the open menu', () => {
  it('rename at once with R: the menu closes and the field is there, no Enter in between', () => {
    put({ jobs: [jobEntry(1)] });
    mount();
    menuOf(rows()[0]);
    const event = press(document.activeElement!, 'r');
    expect(event.defaultPrevented).toBe(true);
    expect(document.querySelector('[role="menu"]')).toBeNull();
    expect(document.activeElement).toBe(field());
    expect(field().value).toBe('Band math · Sentinel-2 L2A · 1 Oct');
  });

  it('take capital letters, and archive at once with A, also for a batch', () => {
    put({ jobs: [jobEntry(1, { batchId: BATCH, part: 'S1' })], batches: [batchEntry(BATCH)] });
    mount();
    menuOf(rows()[0]);
    press(document.activeElement!, 'A', { shiftKey: true });
    expect(useProcessingStore.getState().batches[0].archived).toBe(true);
    expect(document.querySelector('[role="menu"]')).toBeNull();
  });

  it('turn the menu into the list of groups with G, and then take no more letters', () => {
    put({ jobs: [jobEntry(1)], groups: [{ id: GROUP, name: 'Field 7' }] });
    mount();
    menuOf(rows()[0]);
    press(document.activeElement!, 'g');
    expect([...document.querySelectorAll('[role="menuitemradio"]')].map((b) => b.textContent)).toEqual(['Ungrouped', 'Field 7']);
    expect(press(document.activeElement!, 'a').defaultPrevented).toBe(false);
    expect(useProcessingStore.getState().jobs[0].archived).toBe(false);
  });

  it('have no letter for an action the row does not offer: a part has only "Cancel"', () => {
    put({ jobs: [jobEntry(1, { batchId: BATCH, part: 'S1' })], batches: [batchEntry(BATCH)] });
    mount();
    click(button(/^Show the parts of/u));
    menuOf(container.querySelector('.pm-parts .pm-row')!);
    expect(press(document.activeElement!, 'r').defaultPrevented).toBe(false);
    expect(press(document.activeElement!, 'a').defaultPrevented).toBe(false);
    expect(container.querySelector('input.pm-rename')).toBeNull();
  });

  it('leave a letter with a modifier, and any other letter, alone', () => {
    put({ jobs: [jobEntry(1)] });
    mount();
    menuOf(rows()[0]);
    expect(press(document.activeElement!, 'r', { ctrlKey: true }).defaultPrevented).toBe(false);
    expect(press(document.activeElement!, 'x').defaultPrevented).toBe(false);
    expect(document.querySelector('[role="menu"]')).not.toBeNull();
  });
});

describe('dragging a row to a group', () => {
  const GROUP2 = 'e'.repeat(32);
  const store = () => useProcessingStore.getState();
  const section = (name: string) => container.querySelector<HTMLElement>(`.pm-group[aria-label="${name}"]`)!;
  // jsdom has no `DataTransfer`: a stand-in with the part the rows use.
  const transfer = (data: Record<string, string> = {}) => {
    const held = { ...data };
    return {
      setData: (type: string, value: string) => void (held[type] = value),
      getData: (type: string) => held[type] ?? '',
      get types() {
        return Object.keys(held);
      },
      effectAllowed: 'none',
      dropEffect: 'none',
    };
  };
  const fire = (target: Element, type: string, dataTransfer: ReturnType<typeof transfer>, init: Record<string, unknown> = {}) => {
    const event = new Event(type, { bubbles: true, cancelable: true });
    Object.defineProperty(event, 'dataTransfer', { value: dataTransfer });
    for (const [name, value] of Object.entries(init)) Object.defineProperty(event, name, { value });
    act(() => target.dispatchEvent(event));
    return event;
  };
  const drag = (row: Element, to: Element) => {
    const data = transfer();
    fire(row, 'dragstart', data);
    fire(to, 'dragover', data);
    fire(to, 'drop', data);
    fire(row, 'dragend', data);
    return data;
  };

  it('moves a job to the group it is dropped on, and out of it again', () => {
    put({ jobs: [jobEntry(1), jobEntry(2)], groups: [{ id: GROUP, name: 'Field 7' }] });
    mount();
    drag(rows()[1], section('Field 7'));
    expect(store().jobs.map((j) => j.groupId)).toEqual([null, GROUP]);
    expect(stored().jobs.find((j: { jobID: string }) => j.jobID === jobId(2)).groupId).toBe(GROUP);
    drag(section('Field 7').querySelector('.pm-row')!, section('Ungrouped'));
    expect(store().jobs.map((j) => j.groupId)).toEqual([null, null]);
  });

  it('moves a batch with all its parts', () => {
    put({ jobs: [jobEntry(1, { batchId: BATCH, part: 'S1' }), jobEntry(2, { batchId: BATCH, part: 'S2' })], batches: [batchEntry(BATCH)], groups: [{ id: GROUP, name: 'Field 7' }] });
    mount();
    drag(rows()[0], section('Field 7'));
    expect(store().batches[0].groupId).toBe(GROUP);
    expect(store().jobs.map((j) => j.groupId)).toEqual([GROUP, GROUP]);
  });

  it('can be dropped on the heading, the rows or a folded group, anywhere in its section', () => {
    put({ jobs: [jobEntry(1), jobEntry(2, { groupId: GROUP })], groups: [{ id: GROUP, name: 'Field 7' }, { id: GROUP2, name: 'Second' }] });
    mount();
    drag(rows()[0], section('Second').querySelector('.pm-group-head')!);
    expect(store().jobs[0].groupId).toBe(GROUP2);
    click(container.querySelector('.pm-fold[aria-label="Fold up Field 7"]'));
    drag(section('Second').querySelector('.pm-row')!, section('Field 7'));
    expect(store().jobs[0].groupId).toBe(GROUP);
  });

  it('is offered an "Ungrouped" place to drop on, also when no job is without a group', () => {
    put({ jobs: [jobEntry(1, { groupId: GROUP })], groups: [{ id: GROUP, name: 'Field 7' }] });
    mount();
    expect(section('Ungrouped')).not.toBeNull();
    drag(section('Field 7').querySelector('.pm-row')!, section('Ungrouped'));
    expect(store().jobs[0].groupId).toBeNull();
  });

  it('marks the section it is over, and the row it drags, and clears both when it ends', () => {
    put({ jobs: [jobEntry(1)], groups: [{ id: GROUP, name: 'Field 7' }] });
    mount();
    const data = transfer();
    fire(rows()[0], 'dragstart', data);
    expect(rows()[0].classList.contains('dragging')).toBe(true);
    expect(rows()[0].getAttribute('draggable')).toBe('true');
    const over = fire(section('Field 7'), 'dragover', data);
    expect(over.defaultPrevented).toBe(true);
    expect(section('Field 7').classList.contains('drop')).toBe(true);
    fire(section('Field 7'), 'dragleave', data, { relatedTarget: document.body });
    expect(section('Field 7').classList.contains('drop')).toBe(false);
    fire(section('Field 7'), 'dragover', data);
    fire(rows()[0], 'dragend', data);
    expect(rows()[0].classList.contains('dragging')).toBe(false);
  });

  it('does not clear the mark while the drag moves between things inside the section', () => {
    put({ jobs: [jobEntry(1, { groupId: GROUP }), jobEntry(2)], groups: [{ id: GROUP, name: 'Field 7' }] });
    mount();
    const data = transfer();
    fire(rows()[1] ?? rows()[0], 'dragstart', data);
    const inside = section('Field 7').querySelector('.pm-row')!;
    fire(section('Field 7'), 'dragover', data);
    fire(section('Field 7'), 'dragleave', data, { relatedTarget: inside });
    expect(section('Field 7').classList.contains('drop')).toBe(true);
  });

  it('takes no drop that is not a row of this list: a file, a text, a row with another id', () => {
    put({ jobs: [jobEntry(1)], groups: [{ id: GROUP, name: 'Field 7' }] });
    mount();
    const foreign = transfer({ 'text/plain': 'hello', Files: '' });
    expect(fire(section('Field 7'), 'dragover', foreign).defaultPrevented).toBe(false);
    fire(section('Field 7'), 'drop', foreign);
    for (const bad of ['{broken', '"x"', 'null', '{"jobID":"short"}', '{"batchId":"nothex"}', '{"jobID":{"a":1}}', '[]']) {
      fire(section('Field 7'), 'drop', transfer({ 'application/x-earthx-job-row': bad }));
    }
    expect(store().jobs[0].groupId).toBeNull();
    expect(section('Field 7').classList.contains('drop')).toBe(false);
  });

  it('moves nothing for the id of a job this browser does not have', () => {
    put({ jobs: [jobEntry(1)], groups: [{ id: GROUP, name: 'Field 7' }] });
    mount();
    fire(section('Field 7'), 'drop', transfer({ 'application/x-earthx-job-row': JSON.stringify({ jobID: jobId(9) }) }));
    expect(store().jobs.map((j) => j.groupId)).toEqual([null]);
  });

  it('does not offer a part of a batch, or a row that is being renamed, for dragging', () => {
    put({ jobs: [jobEntry(1, { batchId: BATCH, part: 'S1' }), jobEntry(2)], batches: [batchEntry(BATCH)] });
    mount();
    click(button(/^Show the parts of/u));
    expect(container.querySelector('.pm-parts .pm-row')!.hasAttribute('draggable')).toBe(false);
    expect(rows()[0].getAttribute('draggable')).toBe('true');
    press(openButton(rows()[1]), 'r');
    expect(rows()[1].getAttribute('draggable')).not.toBe('true');
  });

  it('carries nothing but the id of the row', () => {
    put({ jobs: [jobEntry(1, { order: null })] });
    mount();
    const data = transfer();
    fire(rows()[0], 'dragstart', data);
    expect(JSON.parse(data.getData('application/x-earthx-job-row'))).toEqual({ jobID: jobId(1) });
    expect(data.effectAllowed).toBe('move');
  });
});

describe('the keys with no click first', () => {
  const over = (row: Element) => act(() => row.dispatchEvent(new Event('pointerenter')));
  const out = (row: Element) => act(() => row.dispatchEvent(new Event('pointerleave')));

  it('rename the row under the pointer, with the focus on the page', () => {
    put({ jobs: [jobEntry(1), jobEntry(2)] });
    mount();
    (document.activeElement as HTMLElement | null)?.blur();
    over(rows()[1]);
    const event = press(document.body, 'r');
    expect(event.defaultPrevented).toBe(true);
    expect(field().value).toBe('Band math · Sentinel-2 L2A · 2 Oct');
    expect(rows()[1].contains(field())).toBe(true);
  });

  it('open the groups and archive the row under the pointer too', () => {
    put({ jobs: [jobEntry(1), jobEntry(2)], groups: [{ id: GROUP, name: 'Field 7' }] });
    mount();
    over(rows()[0]);
    press(document.body, 'g');
    expect(document.querySelector('[role="menu"]')).not.toBeNull();
    key(document.querySelector('[role="menu"] button')!, 'Escape');
    out(rows()[0]);
    over(rows()[1]);
    // The menu gave the focus back to its row; the pointer is on the other one and the page has the focus.
    (document.activeElement as HTMLElement | null)?.blur();
    press(document.body, 'a');
    expect(useProcessingStore.getState().jobs.map((j) => j.archived)).toEqual([false, true]);
  });

  it('work while the focus is on another control, the symbol of the rail or a filter', () => {
    put({ jobs: [jobEntry(1)] });
    mount();
    const filter = button('All');
    filter.focus();
    over(rows()[0]);
    press(filter, 'a');
    expect(useProcessingStore.getState().jobs[0].archived).toBe(true);
  });

  it('do nothing once the pointer has left the row, or for a row that is gone', () => {
    put({ jobs: [jobEntry(1)] });
    mount();
    over(rows()[0]);
    out(rows()[0]);
    expect(press(document.body, 'a').defaultPrevented).toBe(false);
    over(rows()[0]);
    const row = rows()[0];
    put({ jobs: [] });
    expect(row.isConnected).toBe(false);
    expect(press(document.body, 'a').defaultPrevented).toBe(false);
  });

  it('prefer the row that has the focus to the one under the pointer', () => {
    put({ jobs: [jobEntry(1), jobEntry(2)] });
    mount();
    openButton(rows()[0]).focus();
    over(rows()[1]);
    press(openButton(rows()[0]), 'a');
    expect(useProcessingStore.getState().jobs.map((j) => j.archived)).toEqual([true, false]);
  });

  it('do nothing in a field, in the menu, with a modifier, or while a dialog is open', () => {
    put({ jobs: [jobEntry(1)] });
    mount();
    over(rows()[0]);
    click(button('New group'));
    expect(press(field(), 'a').defaultPrevented).toBe(false);
    key(field(), 'Escape');
    expect(press(document.body, 'a', { ctrlKey: true }).defaultPrevented).toBe(false);
    const backdrop = document.createElement('div');
    backdrop.className = 'dialog-backdrop';
    document.body.append(backdrop);
    expect(press(document.body, 'a').defaultPrevented).toBe(false);
    backdrop.remove();
    expect(useProcessingStore.getState().jobs[0].archived).toBe(false);
  });

  it('stop with the manager: a key on the page, with the manager closed, does nothing', () => {
    put({ jobs: [jobEntry(1)] });
    mount();
    over(rows()[0]);
    act(() => root.unmount());
    expect(press(document.body, 'a').defaultPrevented).toBe(false);
    root = createRoot(container);
  });

  it('move from row to row with the arrow keys, and into the list from the filter', () => {
    put({ jobs: [jobEntry(1), jobEntry(2), jobEntry(3)] });
    mount();
    const filter = button('Active');
    filter.focus();
    expect(press(filter, 'ArrowDown').defaultPrevented).toBe(true);
    expect(document.activeElement).toBe(openButton(rows()[0]));
    press(openButton(rows()[0]), 'ArrowDown');
    expect(document.activeElement).toBe(openButton(rows()[1]));
    press(openButton(rows()[1]), 'ArrowUp');
    press(openButton(rows()[0]), 'ArrowUp');
    expect(document.activeElement).toBe(openButton(rows()[0]));
    filter.focus();
    press(filter, 'ArrowUp');
    expect(document.activeElement).toBe(openButton(rows()[2]));
    expect(press(openButton(rows()[2]), 'ArrowDown').defaultPrevented).toBe(false);
  });

  it('leave the arrow keys alone outside the manager and in a field', () => {
    put({ jobs: [jobEntry(1)] });
    mount();
    expect(press(document.body, 'ArrowDown').defaultPrevented).toBe(false);
    click(button('New group'));
    expect(press(field(), 'ArrowDown').defaultPrevented).toBe(false);
  });
});

describe('the focus of a row', () => {
  const down = (target: Element) => act(() => target.dispatchEvent(new MouseEvent('pointerdown', { bubbles: true })));

  it('is set by a click on the row\'s button, which some browsers do not do themselves', () => {
    put({ jobs: [jobEntry(1)] });
    mount();
    expect(document.activeElement).not.toBe(openButton(rows()[0]));
    click(openButton(rows()[0]));
    expect(document.activeElement).toBe(openButton(rows()[0]));
  });

  it('is set by a press on the row beside its button too, so the keys have a row to act on', () => {
    put({ jobs: [jobEntry(1), jobEntry(2)] });
    mount();
    down(rows()[1]);
    expect(document.activeElement).toBe(openButton(rows()[1]));
    down(rows()[1].querySelector('.pm-line')!);
    expect(document.activeElement).toBe(openButton(rows()[1]));
  });

  it('is not taken from a button, a link or a field that was pressed', () => {
    put({ jobs: [finished(1)] });
    mount();
    const link = rows()[0].querySelector('a')!;
    link.focus();
    down(link);
    expect(document.activeElement).toBe(link);
    const more = rows()[0].querySelector<HTMLButtonElement>('button[aria-haspopup]')!;
    more.focus();
    down(more);
    expect(document.activeElement).toBe(more);
  });

  it('is not set on the row of a part of a batch: its keys are the batch\'s', () => {
    put({ jobs: [jobEntry(1, { batchId: BATCH, part: 'S1' })], batches: [batchEntry(BATCH)] });
    mount();
    click(button(/^Show the parts of/u));
    const part = container.querySelector<HTMLElement>('.pm-parts .pm-row')!;
    (document.activeElement as HTMLElement | null)?.blur();
    down(part);
    expect(document.activeElement).not.toBe(openButton(part));
  });

  it('goes to the row below when A takes a row out of "Active", so the next key still has a row', async () => {
    put({ jobs: [jobEntry(1), jobEntry(2), jobEntry(3)] });
    mount();
    openButton(rows()[1]).focus();
    press(openButton(rows()[1]), 'a');
    expect(rows()).toHaveLength(2);
    await vi.waitFor(() => expect(document.activeElement).toBe(openButton(rows()[1])));
    expect(titles()[1]).toBe('Band math · Sentinel-2 L2A · 3 Oct');
    // and the next A acts on that row
    press(openButton(rows()[1]), 'a');
    expect(rows()).toHaveLength(1);
  });

  it('goes to the row above when the last row is taken out', async () => {
    put({ jobs: [jobEntry(1), jobEntry(2)] });
    mount();
    openButton(rows()[1]).focus();
    press(openButton(rows()[1]), 'a');
    await vi.waitFor(() => expect(document.activeElement).toBe(openButton(rows()[0])));
  });

  it('stays on the row where A leaves it in the list (under "All")', async () => {
    put({ jobs: [jobEntry(1), jobEntry(2)] });
    mount();
    click(button('All'));
    openButton(rows()[0]).focus();
    press(openButton(rows()[0]), 'a');
    await new Promise((resolve) => setTimeout(resolve, 5));
    expect(document.activeElement).toBe(openButton(rows()[0]));
  });

  it('follows the row to its new group, from the menu as from the keys', async () => {
    put({ jobs: [jobEntry(1), jobEntry(2)], groups: [{ id: GROUP, name: 'Field 7' }] });
    mount();
    openButton(rows()[0]).focus();
    press(openButton(rows()[0]), 'g');
    click(item('Field 7'));
    const moved = () => container.querySelector<HTMLElement>('.pm-group[aria-label="Field 7"] .pm-row .pm-open');
    await vi.waitFor(() => expect(document.activeElement).toBe(moved()));
  });

  it('is not taken back from a field the user went to meanwhile', async () => {
    put({ jobs: [jobEntry(1), jobEntry(2)] });
    mount();
    openButton(rows()[0]).focus();
    press(openButton(rows()[0]), 'a');
    click(button('New group'));
    await new Promise((resolve) => setTimeout(resolve, 5));
    expect(document.activeElement).toBe(field());
  });

  it('is shown on the row: the stylesheet marks the row that has the focus', () => {
    expect(css).toMatch(/\.pm-line:focus-within\s*\{[^}]*background/u);
  });
});

describe('folding a group up', () => {
  const two = () => put({ jobs: [jobEntry(1, { groupId: GROUP }), jobEntry(2, { groupId: GROUP }), jobEntry(3)], groups: [{ id: GROUP, name: 'Field 7' }] });
  const fold = (name: string) => container.querySelector<HTMLButtonElement>(`.pm-fold[aria-label$="${name}"], .pm-fold[aria-label^="Show ${name}"]`)!;
  const group = (name: string) => container.querySelector<HTMLElement>(`.pm-group[aria-label="${name}"]`)!;

  it('hides its rows and says how many there are, and opens again', () => {
    two();
    mount();
    expect(group('Field 7').querySelectorAll('.pm-row')).toHaveLength(2);
    click(fold('Field 7'));
    expect(group('Field 7').querySelectorAll('.pm-row')).toHaveLength(0);
    expect(group('Field 7').querySelector('.pm-count')?.textContent).toBe('2');
    expect(fold('Field 7').getAttribute('aria-expanded')).toBe('false');
    click(fold('Field 7'));
    expect(group('Field 7').querySelectorAll('.pm-row')).toHaveLength(2);
    // The head says the count open as well as folded; the name is the name alone.
    expect(group('Field 7').querySelector('.pm-count')?.textContent).toBe('2');
    expect(group('Field 7').querySelector('.pm-group-name')?.textContent).toBe('Field 7');
  });

  it('says what the arrow controls, while the rows are there', () => {
    two();
    mount();
    const arrow = container.querySelector<HTMLButtonElement>('.pm-fold')!;
    expect(arrow.getAttribute('aria-expanded')).toBe('true');
    expect(container.querySelector(`#${arrow.getAttribute('aria-controls')}`)).not.toBeNull();
  });

  it('keeps the state for the next time the page is loaded', () => {
    two();
    mount();
    click(fold('Field 7'));
    expect(JSON.parse(localStorage.getItem('earthx.jobgroups.collapsed')!)).toEqual([GROUP]);
    act(() => root.unmount());
    root = createRoot(container);
    mount();
    expect(group('Field 7').querySelectorAll('.pm-row')).toHaveLength(0);
    expect(fold('Field 7').getAttribute('aria-expanded')).toBe('false');
  });

  it('folds the ungrouped jobs too, once there is a group to tell them from', () => {
    two();
    mount();
    expect(group('Ungrouped').querySelectorAll('.pm-row')).toHaveLength(1);
    click(fold('Ungrouped'));
    expect(group('Ungrouped').querySelectorAll('.pm-row')).toHaveLength(0);
    expect(JSON.parse(localStorage.getItem('earthx.jobgroups.collapsed')!)).toEqual(['ungrouped']);
  });

  it('has no arrow where there is no group: the jobs are all there is', () => {
    put({ jobs: [jobEntry(1)] });
    mount();
    expect(container.querySelector('.pm-fold')).toBeNull();
    expect(container.querySelectorAll('.pm-row')).toHaveLength(1);
  });

  it('counts the rows under the filter, and a folded group shows that count', () => {
    put({ jobs: [jobEntry(1, { groupId: GROUP }), jobEntry(2, { groupId: GROUP, archived: true })], groups: [{ id: GROUP, name: 'Field 7' }] });
    mount();
    click(fold('Field 7'));
    expect(group('Field 7').querySelector('.pm-count')?.textContent).toBe('1');
    click(button('All'));
    expect(group('Field 7').querySelector('.pm-count')?.textContent).toBe('2');
  });

  it('does not stop a group from being renamed or removed while it is folded', () => {
    put({ groups: [{ id: GROUP, name: 'Empty' }] });
    mount();
    click(fold('Empty'));
    click(groupItem('Empty', 'Remove Empty'));
    expect(useProcessingStore.getState().groups).toEqual([]);
  });

  it('drops the ids of groups that are gone from what it keeps, at the next change', () => {
    localStorage.setItem('earthx.jobgroups.collapsed', JSON.stringify(['d'.repeat(32)]));
    two();
    mount();
    click(fold('Field 7'));
    expect(JSON.parse(localStorage.getItem('earthx.jobgroups.collapsed')!)).toEqual([GROUP]);
  });

  it.each([['{broken'], ['"text"'], ['{"a":1}'], ['[1,null,"x"]']])('reads %s as what it can: no folded group, or the texts in it', (value) => {
    localStorage.setItem('earthx.jobgroups.collapsed', value);
    two();
    expect(() => mount()).not.toThrow();
    expect(group('Field 7').querySelectorAll('.pm-row')).toHaveLength(2);
  });

  it('works where the browser keeps nothing: the state holds for the page', () => {
    two();
    mount();
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new DOMException('blocked', 'SecurityError');
    });
    click(fold('Field 7'));
    expect(group('Field 7').querySelectorAll('.pm-row')).toHaveLength(0);
    vi.restoreAllMocks();
  });
});

describe('a batch', () => {
  const parts = (n: number) =>
    Array.from({ length: n }, (_, i) => jobEntry(i + 1, { batchId: BATCH, part: `S${i + 1}`, title: 'Band math · Sentinel-2 L2A · 12 Oct' }));
  const withBatch = (jobs = parts(3), over = {}) => put({ jobs, batches: [batchEntry(BATCH, over)] });

  it('is one row with the common title, however many jobs it has, and its parts only when opened', () => {
    withBatch(parts(4));
    mount();
    expect(rows()).toHaveLength(1);
    expect(titles()).toEqual(['Band math · Sentinel-2 L2A · 12 Oct']);
    expect(container.querySelectorAll('.pm-parts')).toHaveLength(0);
    click(button(/^Show the parts of/u));
    const list = container.querySelector('.pm-parts')!;
    expect([...list.querySelectorAll('.pm-title')].map((t) => t.textContent)).toEqual(['S1', 'S2', 'S3', 'S4']);
    click(button(/^Fold up/u));
    expect(container.querySelector('.pm-parts')).toBeNull();
  });

  it('can be opened by the arrow or by the row, and says which list the arrow opens', () => {
    withBatch();
    mount();
    const arrow = container.querySelector<HTMLButtonElement>('.pm-chevron')!;
    expect(arrow.getAttribute('aria-expanded')).toBe('false');
    click(container.querySelector('.pm-open'));
    expect(arrow.getAttribute('aria-expanded')).toBe('true');
    expect(container.querySelector(`#${arrow.getAttribute('aria-controls')}`)).not.toBeNull();
  });

  it('counts the parts by state and shows the earliest expiry', () => {
    const early = new Date(NOW + 2 * 86_400_000).toISOString();
    const jobs = [
      finished(1, { batchId: BATCH, part: 'S1' }),
      finished(2, { batchId: BATCH, part: 'S2', expires: early }),
      jobEntry(3, { batchId: BATCH, part: 'S3', status: status({ progress: 50 }) }),
      jobEntry(4, { batchId: BATCH, part: 'S4', phase: 'failed' }),
    ];
    withBatch(jobs, { refused: [{ label: 'S5', message: 'no good' }] });
    mount();
    const row = rows()[0];
    expect(row.querySelector('.pm-state')?.textContent).toBe('2 finished · 1 running · 1 refused · 1 failed');
    expect(row.querySelector('.pm-until')?.getAttribute('data-tip')).toBe(early);
    // 100 + 100 + 50 + 100 + 100 (refused) over five parts
    expect(row.querySelector('.pm-line + progress')?.getAttribute('value')).toBe('90');
  });

  it('shows no progress bar once nothing runs any more', () => {
    withBatch([finished(1, { batchId: BATCH, part: 'S1' })]);
    mount();
    expect(rows()[0].querySelector('.pm-line + progress')).toBeNull();
  });

  it('lists a part the server refused, without a job, with the reason as its tooltip', () => {
    withBatch(parts(1), { refused: [{ label: 'S2', message: 'no good' }] });
    mount();
    click(button(/^Show the parts of/u));
    const refused = container.querySelector('.pm-row.refused')!;
    expect(refused.querySelector('.pm-title')?.textContent).toBe('S2');
    expect(refused.querySelector('.pm-state')?.textContent).toBe('Refused');
    // The reason is a symbol that the keyboard reaches, not a title on text.
    expect(refused.querySelector('.tip')?.getAttribute('data-tip')).toBe('no good');
    expect(refused.querySelector('[title], [aria-label]:not(.tip)')).toBeNull();
    expect(refused.querySelector('a, [role="menu"], button[aria-haspopup]')).toBeNull();
  });

  it('gives a part its download and a menu with nothing but "Delete" once it is done and "Cancel" while it runs', () => {
    withBatch([finished(1, { batchId: BATCH, part: 'S1' }), jobEntry(2, { batchId: BATCH, part: 'S2' })]);
    mount();
    click(button(/^Show the parts of/u));
    const [done, running] = [...container.querySelectorAll<HTMLElement>('.pm-parts .pm-row')];
    expect(done.querySelector('a[aria-label="Download (ZIP)"]')).not.toBeNull();
    menuOf(done);
    expect([...document.querySelectorAll('[role="menu"] button')].map((b) => b.textContent)).toEqual(['DeleteD']);
    act(() => document.body.dispatchEvent(new Event('pointerdown', { bubbles: true })));
    menuOf(running);
    expect([...document.querySelectorAll('[role="menu"] button')].map((b) => b.textContent)).toEqual(['Cancel']);
  });

  describe('"Download all (ZIP)"', () => {
    const BUNDLE = 'Bundle0123456789abcdefg'.slice(0, 22);
    const part = (n: number, over: Parameters<typeof jobEntry>[1] = {}) => finished(n, { batchId: BATCH, part: `S${n}`, ...over });
    const gone = (n: number) => jobEntry(n, { batchId: BATCH, part: `S${n}`, phase: 'gone', expired: true, status: null });
    const failed = (n: number) => jobEntry(n, { batchId: BATCH, part: `S${n}`, phase: 'failed', failure: 'nope' });
    const all = () => container.querySelector<HTMLElement>('.pm-row.batch [aria-label^="Download all (ZIP)"]');
    let saved: { href: string; download: string }[];
    let bodies: unknown[];

    beforeEach(() => {
      saved = [];
      bodies = [];
      routes['POST /processing/bundles'] = (init) => {
        bodies.push(JSON.parse(String(init?.body)));
        return json({ href: `/processing/bundles/${BUNDLE}`, expires: new Date(NOW + 86_400_000).toISOString() }, 201);
      };
      vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (this: HTMLAnchorElement) {
        saved.push({ href: new URL(this.href).pathname, download: this.getAttribute('download') ?? 'none' });
      });
    });
    afterEach(() => vi.restoreAllMocks());

    const run = async () => {
      click(all());
      await vi.waitFor(() => expect(fetchMock).toHaveBeenCalledWith('/processing/bundles', expect.anything()));
      await act(async () => {});
    };

    it('asks for one ZIP with the jobs in the body, then downloads from the address it got', async () => {
      withBatch([part(1), part(2), part(3)]);
      mount();
      await run();
      expect(bodies).toEqual([{ jobs: [jobId(1), jobId(2), jobId(3)] }]);
      const call = fetchMock.mock.calls.find(([url]) => url === '/processing/bundles')!;
      expect(call[1].method).toBe('POST');
      expect(call[1].headers['Content-Type']).toBe('application/json');
      expect(saved).toEqual([{ href: `/processing/bundles/${BUNDLE}`, download: '' }]);
      expect(document.body.querySelector('a[download]')).toBeNull();
      expect(container.querySelector('[role="alert"]')).toBeNull();
    });

    it('keeps every job id out of every address', async () => {
      withBatch([part(1), part(2)]);
      mount();
      await run();
      expect(fetchMock.mock.calls.map(([url]) => String(url)).filter((url) => url.includes('bundles'))).toEqual(['/processing/bundles']);
      expect(saved[0].href).not.toContain(jobId(1));
    });

    it('sends the parts that cannot be in it as well and says in the tip that MISSING.txt lists them', async () => {
      withBatch([part(1), jobEntry(2, { batchId: BATCH, part: 'S2' }), failed(3), gone(4)]);
      mount();
      expect(all()!.getAttribute('data-tip')).toBe('Download all (ZIP). 3 of 4 parts are left out; MISSING.txt in the ZIP says why.');
      await run();
      expect(bodies).toEqual([{ jobs: [jobId(1), jobId(2), jobId(3), jobId(4)] }]);
    });

    it('has no word about MISSING.txt where nothing is left out', () => {
      withBatch([part(1), part(2)]);
      mount();
      expect(all()!.getAttribute('data-tip')).toBe('Download all (ZIP).');
    });

    it('is not there where no part has a result or can still get one, and keeps its place', () => {
      withBatch([gone(1), failed(2), jobEntry(3, { batchId: BATCH, part: 'S3', phase: 'dismissed', status: null })]);
      mount();
      expect(all()).toBeNull();
      const line = () => [...container.querySelector('.pm-row.batch .pm-line')!.children].map((c) => c.className.replace(/^icon-btn /u, '').split(' ')[0]);
      const without = line();
      put({ jobs: [part(1), part(2)] });
      expect(all()).not.toBeNull();
      expect(line()).toEqual(without);
    });

    it('is locked with its reason while no part has finished, and sends nothing', () => {
      withBatch([jobEntry(1, { batchId: BATCH, part: 'S1' }), jobEntry(2, { batchId: BATCH, part: 'S2' })]);
      mount();
      const lock = all()!;
      expect(lock.getAttribute('aria-disabled')).toBe('true');
      expect(lock.getAttribute('data-tip')).toBe('No part has finished yet.');
      expect(lock.getAttribute('aria-label')).toBe('Download all (ZIP): No part has finished yet.');
      click(lock);
      expect(bodies).toEqual([]);
    });

    it('is locked for results read with the user\'s own key, and sends nothing (M5-48 J7)', () => {
      const keyed = { href: `/keyed/results/${'K'.repeat(22)}/WebMercatorQuad/tilejson.json`, width: null, gsd: null };
      withBatch([part(1), part(2, { tiles: keyed })]);
      mount();
      const lock = all()!;
      expect(lock.getAttribute('aria-disabled')).toBe('true');
      expect(lock.getAttribute('data-tip')).toBe("Results from data that needs your own key can't be shared yet");
      click(lock);
      expect(bodies).toEqual([]);
    });

    it('opens once a part has finished', () => {
      withBatch([jobEntry(1, { batchId: BATCH, part: 'S1' })]);
      mount();
      expect(all()!.getAttribute('aria-disabled')).toBe('true');
      put({ jobs: [part(1)] });
      expect(all()!.getAttribute('aria-disabled')).toBeNull();
    });

    it('is hidden above 25 GB where the sizes are known, with the reason as a ⚠ in its place, and shown at that size', () => {
      withBatch([part(1, { bytes: 13e9 }), part(2, { bytes: 12e9 + 1 })]);
      mount();
      const line = () => [...container.querySelector('.pm-row.batch .pm-line')!.children].map((c) => c.className.replace(/^icon-btn /u, '').split(' ')[0]);
      expect(all()).toBeNull();
      const warning = container.querySelector('.pm-row.batch .pm-line .pm-icon .tip.warn')!;
      expect(warning.getAttribute('data-tip')).toBe('Too large for one ZIP (over 25 GB); download parts separately.');
      expect(warning.getAttribute('aria-label')).toBe(warning.getAttribute('data-tip'));
      expect(bodies).toEqual([]);
      const hidden = line();
      put({ jobs: [part(1, { bytes: 13e9 }), part(2, { bytes: 12e9 })] });
      expect(all()!.getAttribute('aria-disabled')).toBeNull();
      expect(container.querySelector('.pm-row.batch .tip.warn')).toBeNull();
      expect(line()).toEqual(hidden);
    });

    it('counts only the parts that finished against the limit', () => {
      withBatch([part(1, { bytes: 20e9 }), jobEntry(2, { batchId: BATCH, part: 'S2', bytes: 20e9 })]);
      mount();
      expect(all()!.getAttribute('aria-disabled')).toBeNull();
    });

    it('is not on a job of its own, nor on the parts of an opened batch', () => {
      put({ jobs: [part(1), part(2), finished(3)], batches: [batchEntry(BATCH)] });
      mount();
      click(button(/^Show the parts of/u));
      expect(container.querySelectorAll('[aria-label^="Download all (ZIP)"]')).toHaveLength(1);
    });

    it('asks once for a double click while the request is on its way', async () => {
      let answer: (r: Response) => void = () => {};
      routes['POST /processing/bundles'] = (init) => {
        bodies.push(JSON.parse(String(init?.body)));
        return new Promise<Response>((resolve) => {
          answer = resolve;
        }) as unknown as Response;
      };
      withBatch([part(1)]);
      mount();
      click(all());
      click(all());
      click(all());
      expect(bodies).toHaveLength(1);
      expect(all()!.getAttribute('data-tip')).toBe('Preparing the ZIP…');
      await act(async () => answer(json({ href: `/processing/bundles/${BUNDLE}`, expires: 'x' }, 201)));
      await vi.waitFor(() => expect(saved).toHaveLength(1));
      expect(all()!.getAttribute('aria-disabled')).toBeNull();
    });

    it.each([
      [409, 'No part has finished yet.'],
      [410, 'The results of this batch have expired.'],
      [413, 'Too large for one ZIP (over 25 GB); download parts separately.'],
      [422, 'These results cannot go into one ZIP. Download the parts one by one.'],
      [429, 'The server is busy. Try again in a moment.'],
      [503, 'The server is busy. Try again in a moment.'],
      [500, 'The ZIP could not be prepared.'],
    ])('says what to do after a %i, downloads nothing and can be tried again', async (code, text) => {
      routes['POST /processing/bundles'] = () => json({ type: 'about:blank', title: 'No', detail: `secret ${jobId(1)}`, status: code }, code);
      withBatch([part(1)]);
      mount();
      click(all());
      await vi.waitFor(() => expect(container.querySelector('[role="alert"]')?.textContent).toBe(text));
      expect(container.textContent).not.toContain(jobId(1));
      expect(saved).toEqual([]);
      expect(all()!.getAttribute('aria-disabled')).toBeNull();
    });

    it('says so when the request fails altogether', async () => {
      routes['POST /processing/bundles'] = () => {
        throw new TypeError('network down');
      };
      withBatch([part(1)]);
      mount();
      click(all());
      await vi.waitFor(() => expect(container.querySelector('[role="alert"]')?.textContent).toBe('The ZIP could not be prepared.'));
      expect(saved).toEqual([]);
    });

    it('clears the message with the next try', async () => {
      routes['POST /processing/bundles'] = () => json({ title: 'busy', status: 503 }, 503);
      withBatch([part(1)]);
      mount();
      click(all());
      await vi.waitFor(() => expect(container.querySelector('[role="alert"]')).not.toBeNull());
      routes['POST /processing/bundles'] = () => json({ href: `/processing/bundles/${BUNDLE}`, expires: 'x' }, 201);
      click(all());
      await vi.waitFor(() => expect(saved).toHaveLength(1));
      expect(container.querySelector('[role="alert"]')).toBeNull();
    });

    it.each([
      ['another origin', 'https://elsewhere.example/processing/bundles/' + 'a'.repeat(22)],
      ['a protocol-relative address', '//elsewhere.example/processing/bundles/' + 'a'.repeat(22)],
      ['a script', 'javascript:alert(1)'],
      ['another route', '/processing/jobs/' + 'a'.repeat(22)],
      ['a query', `/processing/bundles/${'a'.repeat(22)}?x=1`],
      ['no address', undefined],
    ])('does not download from %s', async (_name, href) => {
      routes['POST /processing/bundles'] = () => json({ href, expires: 'x' }, 201);
      withBatch([part(1)]);
      mount();
      click(all());
      await vi.waitFor(() => expect(container.querySelector('[role="alert"]')?.textContent).toBe('The ZIP could not be prepared.'));
      expect(saved).toEqual([]);
    });

    it('is a plain button in the tab order', () => {
      withBatch([part(1)]);
      mount();
      const control = all()!;
      expect(control.tagName).toBe('BUTTON');
      expect(control.getAttribute('type')).toBe('button');
      expect(control.getAttribute('tabindex')).toBeNull();
    });
  });

  it('is renamed as a whole, and the parts that carried the title follow, one named by hand does not', () => {
    const jobs = parts(3);
    jobs[1] = { ...jobs[1], title: 'By hand' };
    withBatch(jobs);
    mount();
    menuOf(rows()[0]);
    click(item('Rename'));
    type(field(), 'Field 7');
    key(field(), 'Enter');
    expect(titles()).toEqual(['Field 7']);
    expect(useProcessingStore.getState().jobs.map((j) => j.title)).toEqual(['Field 7', 'By hand', 'Field 7']);
    expect(stored().batches[0].title).toBe('Field 7');
  });

  it('is archived with all its parts and comes back with them', () => {
    withBatch();
    mount();
    menuOf(rows()[0]);
    click(item('Archive'));
    expect(rows()).toHaveLength(0);
    expect(useProcessingStore.getState().jobs.every((j) => j.archived)).toBe(true);
    expect(stored().batches[0].archived).toBe(true);
    click(button('All'));
    menuOf(rows()[0]);
    click(item('Unarchive'));
    expect(useProcessingStore.getState().jobs.some((j) => j.archived)).toBe(false);
  });

  it('moves with all its parts into a group', () => {
    put({ jobs: parts(2), batches: [batchEntry(BATCH)], groups: [{ id: GROUP, name: 'Field 7' }] });
    mount();
    menuOf(rows()[0]);
    click(item('Move to group…'));
    click(item('Field 7'));
    expect(container.querySelectorAll('.pm-group[aria-label="Field 7"] .pm-rows > .pm-row')).toHaveLength(1);
    expect(useProcessingStore.getState().jobs.map((j) => j.groupId)).toEqual([GROUP, GROUP]);
  });

  describe('"Cancel all"', () => {
    let deleted: string[];
    beforeEach(() => {
      deleted = [];
      for (let n = 1; n <= 3; n += 1) {
        routes[`GET /processing/jobs/${jobId(n)}`] = () => json(doc(jobId(n), 'running', 20));
        routes[`DELETE /processing/jobs/${jobId(n)}`] = () => {
          deleted.push(jobId(n));
          return json(doc(jobId(n), 'dismissed'));
        };
      }
    });

    it('cancels the waiting and running parts, one after the other, and leaves the finished one', async () => {
      withBatch([finished(1, { batchId: BATCH, part: 'S1' }), jobEntry(2, { batchId: BATCH, part: 'S2' }), jobEntry(3, { batchId: BATCH, part: 'S3' })]);
      mount();
      menuOf(rows()[0]);
      await act(async () => {
        item('Cancel all').click();
      });
      await act(async () => {
        await vi.waitFor(() => expect(deleted).toEqual([jobId(2), jobId(3)]));
      });
      expect(useProcessingStore.getState().jobs.map((j) => j.phase)).toEqual(['successful', 'dismissed', 'dismissed']);
      expect(rows()[0].querySelector('.pm-state')?.textContent).toBe('1 finished · 2 cancelled');
    });

    it('is offered only while a part runs', () => {
      withBatch([finished(1, { batchId: BATCH, part: 'S1' })]);
      mount();
      menuOf(rows()[0]);
      expect([...document.querySelectorAll('[role="menu"] button')].map((b) => b.textContent)).not.toContain('Cancel all');
    });

    it('does not start a second round for a second click', async () => {
      withBatch([jobEntry(2, { batchId: BATCH, part: 'S2' }), jobEntry(3, { batchId: BATCH, part: 'S3' })].map((j) => ({ ...j })));
      mount();
      await act(async () => {
        void useProcessingStore.getState().cancelBatch(BATCH);
        void useProcessingStore.getState().cancelBatch(BATCH);
        await vi.waitFor(() => expect(deleted).toHaveLength(2));
      });
      expect(deleted).toEqual([jobId(2), jobId(3)]);
    });

    it('asks again for the state of a part before it cancels, as "Cancel" does: a part that ended meanwhile is left', async () => {
      routes[`GET /processing/jobs/${jobId(3)}`] = () => json(doc(jobId(3), 'successful', 100));
      withBatch([jobEntry(2, { batchId: BATCH, part: 'S2' }), jobEntry(3, { batchId: BATCH, part: 'S3' })]);
      mount();
      await act(async () => {
        await useProcessingStore.getState().cancelBatch(BATCH);
      });
      expect(deleted).toEqual([jobId(2)]);
    });
  });
});

describe('what the browser kept', () => {
  it('says nothing where all is kept', () => {
    put({ jobs: [jobEntry(1)], shelf: 'ok' });
    mount();
    expect(container.querySelector('.tip.warn')).toBeNull();
    expect(container.querySelector('.pm-note')).toBeNull();
  });

  it('always tells in a tooltip that the jobs are kept in this browser only', () => {
    mount();
    const tip = container.querySelector('.pm-head .tip')!;
    expect(tip.getAttribute('data-tip')).toBe("Jobs are kept in this browser only: a private window or clearing the browser's data loses them.");
    expect(tip.getAttribute('aria-label')).toBe(tip.getAttribute('data-tip'));
    expect(tip.getAttribute('tabindex')).toBe('0');
  });

  it('says in a tooltip that copies of the oldest orders were dropped where the browser is full', () => {
    put({ jobs: [jobEntry(1)], shelf: 'trimmed' });
    mount();
    expect(container.querySelector('.pm-head .tip.warn')?.getAttribute('data-tip')).toBe(STORAGE_FULL_TIP);
    expect(container.querySelector('.pm-note')).toBeNull();
  });

  it('says in plain words that nothing is kept where the browser keeps nothing', () => {
    put({ jobs: [jobEntry(1)], shelf: 'memory' });
    mount();
    expect(container.querySelector('.pm-note')?.textContent).toBe(NOT_KEPT_TEXT);
    expect(container.querySelector('.pm-note')?.getAttribute('role')).toBe('status');
  });

  it('shows the state of the shelf after a write the browser refused', () => {
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new DOMException('full', 'QuotaExceededError');
    });
    put({ jobs: [jobEntry(1)] });
    act(() => useProcessingStore.getState().renameJob(jobId(1), 'New'));
    mount();
    expect(container.querySelector('.pm-note')?.textContent).toBe(NOT_KEPT_TEXT);
    // The job and its new title stay for this page.
    expect(titles()).toEqual(['New']);
    vi.restoreAllMocks();
  });

  it('shows the jobs a reload finds in the browser, and follows the ones that still run', () => {
    localStorage.setItem(
      SHELF_KEY,
      JSON.stringify({
        v: 1,
        jobs: [
          { jobID: jobId(1), expires: new Date(NOW + 86_400_000).toISOString(), createdAt: new Date(NOW - 1000).toISOString(), title: 'Kept' },
          { jobID: jobId(2), expires: new Date(NOW - 1000).toISOString(), createdAt: new Date(NOW - 2000).toISOString(), title: 'Old', archived: true },
        ],
        batches: [],
        groups: [],
      }),
    );
    const fetched: string[] = [];
    setTrackerOptions({ EventSource: null, fetchJob: async (id) => (fetched.push(id), status({ jobID: id, progress: 33 })), pollMs: 60_000 });
    mount();
    act(() => useProcessingStore.getState().resumeJobs());
    expect(titles()).toEqual(['Kept']);
    // The expired one is past its time, not asked after; the archived one is out of "Active".
    expect(fetched).toEqual([jobId(1)]);
    click(button('All'));
    expect(titles()).toEqual(['Kept', 'Old']);
    expect(rows()[1].querySelector('.pm-state')?.textContent).toBe('Expired');
  });

  it('works with a shelf of a version it does not know: shows what this page holds and writes nothing', () => {
    localStorage.setItem(SHELF_KEY, JSON.stringify({ v: 2, jobs: [] }));
    mount();
    act(() => useProcessingStore.getState().resumeJobs());
    expect(container.querySelector('.pm-note')?.textContent).toBe(NOT_KEPT_TEXT);
    put({ jobs: [jobEntry(1)] });
    act(() => useProcessingStore.getState().renameJob(jobId(1), 'New'));
    expect(JSON.parse(localStorage.getItem(SHELF_KEY)!)).toEqual({ v: 2, jobs: [] });
  });

  it('reads a damaged value as an empty shelf and does not fail', () => {
    localStorage.setItem(SHELF_KEY, '{not json');
    mount();
    act(() => useProcessingStore.getState().resumeJobs());
    expect(container.querySelector('.pm-empty')?.textContent).toBe('No jobs yet.');
  });

  it('works where the browser blocks its storage', () => {
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new DOMException('blocked', 'SecurityError');
    });
    mount();
    act(() => useProcessingStore.getState().resumeJobs());
    expect(container.querySelector('.pm-note')?.textContent).toBe(NOT_KEPT_TEXT);
    vi.restoreAllMocks();
  });
});

describe('another tab', () => {
  it('shows a job the other tab placed, once the browser says so, and follows it from its row', () => {
    act(() => useProcessingStore.getState().resumeJobs());
    const fetched: string[] = [];
    setTrackerOptions({ EventSource: null, fetchJob: async (id) => (fetched.push(id), status({ jobID: id })), pollMs: 60_000 });
    mount();
    expect(rows()).toHaveLength(0);
    const value = JSON.stringify({
      v: 1,
      jobs: [{ jobID: jobId(7), expires: new Date(NOW + 86_400_000).toISOString(), createdAt: new Date(NOW).toISOString(), title: 'From the other tab' }],
      batches: [],
      groups: [],
    });
    localStorage.setItem(SHELF_KEY, value);
    act(() => {
      window.dispatchEvent(new StorageEvent('storage', { key: SHELF_KEY, newValue: value }));
    });
    expect(titles()).toEqual(['From the other tab']);
    expect(fetched).toEqual([jobId(7)]);
  });

  it('takes its rename, its archive and its removal of a group', () => {
    put({ jobs: [jobEntry(1), jobEntry(2)], groups: [{ id: GROUP, name: 'Field 7' }, { id: OTHER_GROUP, name: 'Other' }] });
    act(() => useProcessingStore.getState().resumeJobs());
    act(() => useProcessingStore.getState().renameJob(jobId(1), 'Mine'));
    mount();
    const other = JSON.parse(localStorage.getItem(SHELF_KEY)!);
    other.jobs.find((j: { jobID: string }) => j.jobID === jobId(1)).title = 'Renamed there';
    other.jobs.find((j: { jobID: string }) => j.jobID === jobId(2)).archived = true;
    other.groups = other.groups.filter((g: { id: string }) => g.id !== OTHER_GROUP);
    const value = JSON.stringify(other);
    localStorage.setItem(SHELF_KEY, value);
    act(() => {
      window.dispatchEvent(new StorageEvent('storage', { key: SHELF_KEY, newValue: value }));
    });
    expect(titles()).toEqual(['Renamed there']);
    expect(useProcessingStore.getState().groups.map((g) => g.name)).toEqual(['Field 7']);
  });

  it('keeps the groups of this tab where the browser holds no readable shelf for them', () => {
    put({ jobs: [jobEntry(1, { groupId: GROUP })], groups: [{ id: GROUP, name: 'Field 7' }] });
    act(() => useProcessingStore.getState().resumeJobs());
    mount();
    localStorage.setItem(SHELF_KEY, '{damaged');
    act(() => {
      window.dispatchEvent(new StorageEvent('storage', { key: SHELF_KEY, newValue: '{damaged' }));
    });
    expect(useProcessingStore.getState().groups.map((g) => g.name)).toEqual(['Field 7']);
    expect(container.querySelector('.pm-group[aria-label="Field 7"] .pm-row')).not.toBeNull();
  });

  it('does not take it as news when the other tab clears the browser data', () => {
    put({ jobs: [jobEntry(1)] });
    mount();
    act(() => {
      window.dispatchEvent(new StorageEvent('storage', { key: SHELF_KEY, newValue: null }));
    });
    expect(titles()).toHaveLength(1);
  });
});

describe('a job the server no longer has', () => {
  it('shows "No longer available" once the server answers 404 for it, keeps it in the list and in the browser', async () => {
    setTrackerOptions({
      EventSource: null,
      fetchJob: async () => {
        throw new HttpError(404, 'there is no such job', 'there is no such job');
      },
      pollMs: 60_000,
    });
    put({ jobs: [jobEntry(1, { status: null })] });
    act(() => useProcessingStore.getState().renameJob(jobId(1), 'Kept'));
    mount();
    click(button('Expired'));
    await vi.waitFor(() => expect(rows()[0].querySelector('.pm-state')?.textContent).toBe('No longer available'));
    expect(titles()).toEqual(['Kept']);
    expect(stored().jobs[0]).toMatchObject({ jobID: jobId(1), lost: true });
  });
});

// Otto, 3.11.2026 (#283): a job is one line in the dock, with the pencil at its title and "＋" before "⇩" and "⋯".
describe('the line of a job', () => {
  const tiles = { href: '/results/r/WebMercatorQuad/tilejson.json', width: 1000, gsd: 10 };
  const places = (row: Element) => [...row.querySelector('.pm-line')!.children].map((e) => e.getAttribute('aria-label')?.split(':')[0] ?? e.className.split(' ')[0]);
  const addButton = (row: Element) => row.querySelector<HTMLButtonElement>('button[aria-label^="Add to layers"]');

  it('keeps the title alone in the button that opens the details, with the full title as its tooltip, and the status and the date beside it', () => {
    const long = 'A job with a title that is much longer than the line of the dock can hold';
    put({ jobs: [finished(1, { title: long })] });
    mount();
    const row = rows()[0];
    const open = row.querySelector<HTMLButtonElement>('.pm-open')!;
    expect(tipOf(open)).toBe(long);
    expect([...open.children].map((c) => c.className)).toEqual(['pm-title']);
    expect(row.querySelector('.pm-meta')!.parentElement).toBe(row.querySelector('.pm-line'));
    expect(row.querySelector('.pm-state')!.textContent).toBe('Finished');
    expect(row.querySelector('.pm-until')!.textContent).toMatch(/^27 Oct, \d{2}:\d{2}$/u);
  });

  it('has "+" and the download in two places of their own and "⋯" last, and leaves both empty for a job that runs', () => {
    put({ jobs: [finished(1, { tiles }), jobEntry(3, { phase: 'active', status: status({ jobID: jobId(3), status: 'running', progress: 40 }) })] });
    mount();
    const [done, running] = rows().map((r) => [...r.querySelector('.pm-line')!.children].slice(-3));
    expect(done.map((e) => e.getAttribute('aria-label')?.split(':')[0] ?? e.className)).toEqual(['Add to layers', 'Download (ZIP)', 'pm-menu']);
    expect(running[0].getAttribute('aria-hidden')).toBe('true');
    expect(running[1].getAttribute('aria-hidden')).toBe('true');
    expect(running[2].classList.contains('pm-menu')).toBe(true);
    // The state stands where the date would: the date is not drawn, for a screen reader the state is there.
    expect(rows()[1].querySelector('.pm-meta.running .pm-state')!.textContent).toBe('40%');
  });

  it('puts the progress of a job that runs in a bar of its own in its row, and none on a finished one', () => {
    put({ jobs: [jobEntry(1, { phase: 'active', status: status({ jobID: jobId(1), status: 'running', progress: 70 }) }), finished(2)] });
    mount();
    const [running, done] = rows();
    expect(running.querySelector(':scope > progress.pm-progress')!.getAttribute('value')).toBe('70');
    expect(done.querySelector('progress')).toBeNull();
  });

  it('names the columns under the head of every open group, quietly, and writes the date as "27 Oct, 14:02" (as in the details) without "until"', () => {
    put({
      jobs: [finished(1, { groupId: GROUP }), finished(2), finished(3, { groupId: OTHER_GROUP })],
      groups: [{ id: GROUP, name: 'Field 7' }, { id: OTHER_GROUP, name: 'Field 8' }],
    });
    mount();
    const headers = [...container.querySelectorAll('.pm-group')].map((g) => g.querySelector('.pm-columns'));
    expect(headers).toHaveLength(3);
    for (const [index, header] of headers.entries()) {
      expect([...header!.children].map((c) => c.textContent), String(index)).toEqual(['Title', 'Expires']);
      expect(header!.getAttribute('aria-hidden')).toBe('true');
      // Under the head of the group, over its jobs.
      expect(header!.previousElementSibling!.classList.contains('pm-group-head')).toBe(true);
      expect(header!.nextElementSibling!.classList.contains('pm-rows')).toBe(true);
    }
    expect(rows()[0].querySelector('.pm-until')!.textContent).toMatch(/^\d{1,2} [A-Z][a-z]{2}(?: \d{4})?, \d{2}:\d{2}$/u);
    expect(rows()[0].textContent).not.toMatch(/until/iu);
  });

  it('has no titles under a group that is folded up or empty, and the same columns in every group', () => {
    put({ jobs: [finished(1, { groupId: GROUP })], groups: [{ id: GROUP, name: 'Field 7' }, { id: OTHER_GROUP, name: 'Empty' }] });
    mount();
    const headers = () => [...container.querySelectorAll('.pm-group')].map((g) => g.querySelector('.pm-columns') !== null);
    expect(headers()).toEqual([false, true, false]);
    click(container.querySelector('.pm-group[aria-label="Field 7"] button[aria-expanded]'));
    expect(headers()).toEqual([false, false, false]);
  });

  it('calls the date "Expires" in every filter', () => {
    put({
      jobs: [
        finished(1),
        finished(2, { expires: new Date(NOW - 86_400_000).toISOString(), expired: true }),
        finished(3, { phase: 'dismissed', deletedUntil: new Date(NOW + 3_600_000).toISOString(), serverDeleted: true }),
      ],
    });
    mount();
    for (const filter of ['Active', 'Expired', 'Deleted', 'All']) {
      click(button(filter));
      expect(container.querySelector('.pm-col-until')!.textContent, filter).toBe('Expires');
    }
  });

  it('puts the marks "Archived" and "Superseded" side by side in one place under the title, not one over the other', () => {
    put({ jobs: [finished(1, { archived: true, superseded: true }), finished(2, { archived: true })] });
    mount();
    click(button('All'));
    const [both, one] = rows();
    const tags = both.querySelector('.pm-tags')!;
    expect([...tags.children].map((t) => t.textContent)).toEqual(['Archived', 'Superseded']);
    expect(tags.parentElement!.classList.contains('pm-meta')).toBe(true);
    expect([...one.querySelector('.pm-tags')!.children].map((t) => t.textContent)).toEqual(['Archived']);
    expect(css).toMatch(/\.pm-tags \{\s*display: flex;\s*flex-wrap: nowrap;/u);
    // They stand across all the columns, in the dock and under 900 px, so that they stand side by side whatever the width.
    expect(css).toMatch(/\.pm-tags,\s*\.pm-meta > \.pm-tag \{\s*grid-column: 1 \/ -1;\s*grid-row: 2;/u);
    expect(css).toMatch(/\.pm-tags,\s*\.pm-meta > \.pm-tag \{\s*grid-column: 1 \/ -1;\s*grid-row: 3;/u);
    // A job with no mark has no place for it.
    put({ jobs: [finished(3)] });
    expect(container.querySelector('.pm-tags')).toBeNull();
  });

  it('has no titles of columns over an empty list', () => {
    put({ jobs: [] });
    mount();
    expect(container.querySelector('.pm-columns')).toBeNull();
  });

  it('has the pencil beside the title, in a place of its own and not over it, quiet like the one of a layer', () => {
    const edit = css.slice(css.indexOf('\n.pm-edit {') + 1);
    const rule = edit.slice(0, edit.indexOf('}'));
    expect(rule).toMatch(/grid-column: 2;\s*grid-row: 1;/u);
    expect(rule).not.toMatch(/justify-self|background|z-index|color/u);
    // The same quiet icon button as the pencil of a layer (UI-04 part 3a): its colour is the one of `.icon-btn.quiet`.
    expect(css).toMatch(/\.icon-btn\.quiet \{\s*color: var\(--muted\)/u);
  });

  it('hides the titles where the status and the date stand under the title', () => {
    const media = css.slice(css.indexOf('@media (pointer: coarse), (max-width: 899px) {\n  .pm-list'));
    expect(media).toMatch(/\.pm-columns \{\s*display: none;/u);
    expect(css).toMatch(/\.pm-columns \{[^}]*grid-template-columns: minmax\(0, 1fr\) var\(--pm-icon\) var\(--pm-date\) repeat\(3, var\(--pm-icon\)\)/u);
  });

  it('puts the pencil after the title and "＋", "⇩", "⋯" at the end, in that order', () => {
    put({ jobs: [finished(1, { tiles })] });
    mount();
    expect(places(rows()[0])).toEqual(['pm-open', 'pm-meta', 'Rename job', 'Add to layers', 'Download (ZIP)', 'pm-menu']);
  });

  it('renames in place with the pencil, drops an empty name and an Escape, and keeps a new one', () => {
    put({ jobs: [finished(1, { title: 'Mine' })] });
    mount();
    const pencil = () => rows()[0].querySelector<HTMLButtonElement>('.pm-edit')!;
    // As in the layer manager: the symbol of a pencil, the tooltip and the name for a screen reader the same.
    expect(tipOf(pencil())).toBe('Rename job');
    expect(pencil().getAttribute('aria-label')).toBe('Rename job');
    expect(pencil().querySelector('svg')).not.toBeNull();
    expect(pencil().textContent).toBe('');
    click(pencil());
    type(field(), '');
    key(field(), 'Enter');
    expect(titles()).toEqual(['Mine']);
    click(pencil());
    type(field(), 'Changed');
    key(field(), 'Escape');
    expect(titles()).toEqual(['Mine']);
    expect(container.querySelector('.pm-row')).not.toBeNull();
    click(pencil());
    type(field(), 'Field 7 · NDVI');
    key(field(), 'Enter');
    expect(titles()).toEqual(['Field 7 · NDVI']);
    expect(stored().jobs[0].title).toBe('Field 7 · NDVI');
  });

  it('has no pencil on the part of a batch, whose name is its scene', () => {
    put({ jobs: [finished(1, { batchId: BATCH, part: 'S1' })], batches: [batchEntry(BATCH)] });
    mount();
    click(container.querySelector('.pm-open'));
    const part = container.querySelector('.pm-parts .pm-row')!;
    expect(part.querySelector('.pm-edit')).toBeNull();
    expect(container.querySelector('.pm-row.batch .pm-edit')).not.toBeNull();
  });

  describe('"＋" Add to layers', () => {
    it('is there for a finished job with a result on the map, and draws it as a layer', () => {
      const show = vi.fn(async () => undefined);
      put({ jobs: [finished(1, { tiles })], showResultOnMap: show });
      useAppStore.setState({ layers: [] });
      mount();
      const add = addButton(rows()[0])!;
      expect(tipOf(add)).toBe(ADD_TO_LAYERS_TIP);
      expect(add.getAttribute('aria-disabled')).toBeNull();
      click(add);
      expect(show).toHaveBeenCalledWith(jobId(1));
    });

    it('is not there for a job that is not finished, or has no result to draw: the place stays empty', () => {
      put({
        jobs: [
          jobEntry(1, { phase: 'active', status: status({ jobID: jobId(1), status: 'running', progress: 40 }) }),
          jobEntry(2),
          finished(3),
          finished(4, { tiles, expired: true }),
        ],
      });
      mount();
      for (const row of rows()) expect(addButton(row), row.textContent ?? '').toBeNull();
      // The symbols of the other places do not move: "⋯" is the last one in every row.
      for (const row of rows()) expect(row.querySelector('.pm-line')!.lastElementChild!.classList.contains('pm-menu')).toBe(true);
    });

    it('stays, locked with its reason, when the result is a layer already, and does nothing', () => {
      const show = vi.fn(async () => undefined);
      put({ jobs: [finished(1, { tiles })], showResultOnMap: show });
      useAppStore.setState({ layers: [{ id: 'L1', name: 'Result', visible: true, opacity: 1, overlays: [], derived: 'result', result: { jobID: jobId(1) } } as never] });
      mount();
      const add = addButton(rows()[0])!;
      expect(add.getAttribute('aria-disabled')).toBe('true');
      expect(add.getAttribute('data-tip')).toBe(ALREADY_A_LAYER_TIP);
      expect(add.getAttribute('aria-label')).toBe(`${ADD_TO_LAYERS_TIP}: ${ALREADY_A_LAYER_TIP}`);
      click(add);
      expect(show).not.toHaveBeenCalled();
    });

    it('takes the place of "Run again", which a finished job does not have', () => {
      put({ jobs: [finished(1, { tiles }), jobEntry(2)] });
      mount();
      expect(addButton(rows()[0])).not.toBeNull();
      expect(rows()[0].querySelector('button[aria-label^="Run again"]')).toBeNull();
      expect(addButton(rows()[1])).toBeNull();
    });
  });

  describe('the contract in index.css', () => {
    const block = (selector: string) => {
      const start = css.indexOf(`\n${selector} {`);
      expect(start, selector).toBeGreaterThanOrEqual(0);
      return css.slice(start, css.indexOf('}', start));
    };

    it('lays a job out as one line of six places in the dock, which is as wide as the other panels (340 px)', () => {
      expect(Number(/--dock-width: (\d+)px/u.exec(tokens)?.[1])).toBe(340);
      const line = block('.pm-line');
      expect(line).toContain('display: grid');
      expect(line).toContain('grid-template-columns: minmax(0, 1fr) var(--pm-icon) var(--pm-date) repeat(3, var(--pm-icon))');
      // No second line from a container query, whatever the width of the list.
      expect(css).not.toMatch(/@container \(max-width: \d+px\) \{\s*\.pm-open/u);
      expect(block('.pm-until')).toContain('grid-row: 1');
    });

    it('aligns the dates and the title "Expires" to the left, in one column, and keeps "No longer available" inside it on two short lines', () => {
      expect(block('.pm-until')).not.toContain('text-align');
      expect(block('.pm-col-until')).not.toContain('text-align');
      expect(block('.pm-col-until')).toContain('grid-column: 3');
      expect(block('.pm-until')).toContain('grid-column: 3');
      const unavailable = block('.pm-meta.unavailable .pm-state');
      expect(unavailable).toContain('white-space: normal');
      expect(unavailable).toContain('min-width: 0');
    });

    it('has no column for the state: it is for a screen reader, and stands in the place of the date while a job runs, waits or is cancelled', () => {
      expect(block('.pm-line .pm-state')).toMatch(/position: absolute;[^}]*clip-path: inset\(50%\)/u);
      expect(block('.pm-meta:is(.running, .waiting, .checking, .cancelled, .unavailable) .pm-state')).toContain('grid-column: 3');
      expect(block('.pm-meta:is(.running, .waiting, .checking) .pm-until')).toContain('display: none');
    });

    it('draws the progress of a running job as a line of two pixels at the bottom edge of its row, under the title', () => {
      const bar = block('.pm-progress');
      expect(bar).not.toContain('top:');
      for (const declaration of ['position: absolute', 'bottom: 0', 'left: 0', 'right: 0', 'height: calc(var(--line-width) * 2)', 'margin: 0']) expect(bar).toContain(declaration);
      expect(css).toMatch(/\n\.pm-row \{\s*position: relative;/u);
    });

    it('puts the status and the date under the title only where a finger needs 44 px symbols: a touch screen and under 900 px', () => {
      const media = css.slice(css.indexOf('@media (pointer: coarse), (max-width: 899px) {\n  .pm-list'));
      expect(media).toContain('--pm-icon: var(--control-height)');
      expect(media).toMatch(/\.pm-until \{\s*grid-column: 1;\s*grid-row: 2;/u);
    });
  });
});
