// The pages of the scenes in "Search results" (UI-13 point 8, F10 = 1, Otto 09.12.2026). Synthetic time steps and scenes only.

import { describe, expect, it } from 'vitest';

import { firstLineOf, pageOfLine, sceneLines, scenePages, type SceneLine, type SceneSizes } from './scenePages';
import type { StacItem, TimeStepGroup } from './types';

const item = (id: string) => ({ id, collection: 'synthetic', bbox: [0, 0, 1, 1], geometry: null, properties: {}, assets: {} }) as unknown as StacItem;
const group = (day: string, n: number): TimeStepGroup => ({ key: [day], label: day, items: Array.from({ length: n }, (_, i) => item(`${day}-${i}`)) }) as unknown as TimeStepGroup;
const GROUPS = [group('d1', 2), group('d2', 5), group('d3', 1), group('d4', 3)];
// A head 30 px, a scene 50 px, the open list 6 px more.
const sizes = (room: number): SceneSizes => ({ room, head: 30, scene: 50, open: 6 });
const show = (pages: SceneLine[][]) => pages.map((page) => page.map((line) => (line.kind === 'head' ? `[${line.key.slice(2)}]` : line.key.slice(2))).join(' '));

describe('sceneLines', () => {
  it('has every head, and the scenes of the open time step under its head', () => {
    expect(sceneLines(GROUPS, 1).map((l) => l.key)).toEqual(['h:d1', 'h:d2', 's:d2-0', 's:d2-1', 's:d2-2', 's:d2-3', 's:d2-4', 'h:d3', 'h:d4']);
  });

  it('has the heads alone with every time step closed, or an open one that is not there', () => {
    expect(sceneLines(GROUPS, null).map((l) => l.key)).toEqual(['h:d1', 'h:d2', 'h:d3', 'h:d4']);
    expect(sceneLines(GROUPS, 9)).toHaveLength(4);
    expect(sceneLines([], 0)).toEqual([]);
  });
});

describe('scenePages', () => {
  it('puts everything on one page where it fits, and where there is no layout', () => {
    expect(show(scenePages(sceneLines(GROUPS, 1), sizes(1000)))).toEqual(['[d1] [d2] d2-0 d2-1 d2-2 d2-3 d2-4 [d3] [d4]']);
    expect(scenePages(sceneLines(GROUPS, 1), sizes(Number.POSITIVE_INFINITY))).toHaveLength(1);
  });

  it('repeats the head of the open time step on the page it goes on, and fills every page as far as it holds', () => {
    // 30 + 36 + 50 + 50 = 166; a third scene would be 216.
    expect(show(scenePages(sceneLines(GROUPS, 1), sizes(200)))).toEqual(['[d1] [d2] d2-0 d2-1', '[d2] d2-2 d2-3 d2-4', '[d3] [d4]']);
  });

  it('never ends a page with the head of the open time step: it goes on with its first scene', () => {
    // [d1] [d2] would leave no room for d2-0 under its head.
    expect(show(scenePages(sceneLines(GROUPS, 1), sizes(100)))).toEqual(['[d1]', '[d2] d2-0', '[d2] d2-1', '[d2] d2-2', '[d2] d2-3', '[d2] d2-4', '[d3] [d4]']);
  });

  it('lets a closed head end a page', () => {
    expect(show(scenePages(sceneLines(GROUPS, null), sizes(65)))).toEqual(['[d1] [d2]', '[d3] [d4]']);
  });

  it('loses nothing where the room holds less than a line', () => {
    const pages = scenePages(sceneLines(GROUPS, 3), sizes(10));
    expect(pages.flat().filter((l) => l.kind === 'scene').map((l) => l.key)).toEqual(['s:d4-0', 's:d4-1', 's:d4-2']);
    expect(show(pages)).toEqual(['[d1]', '[d2]', '[d3]', '[d4] d4-0', '[d4] d4-1', '[d4] d4-2']);
  });

  it('has one empty page for no time steps', () => {
    expect(scenePages([], sizes(200))).toEqual([[]]);
  });
});

describe('pageOfLine', () => {
  const pages = scenePages(sceneLines(GROUPS, 1), sizes(200));

  it('finds the page of a scene and of a head, not the page that repeats the head', () => {
    expect(pageOfLine(pages, 's:d2-3')).toBe(1);
    expect(pageOfLine(pages, 'h:d2')).toBe(0);
    expect(pageOfLine(pages, 'h:d4')).toBe(2);
  });

  it('finds nothing for a line that is not there', () => {
    expect(pageOfLine(pages, 's:d1-0')).toBeNull();
    expect(pageOfLine(pages, 'h:x')).toBeNull();
  });
});

describe('firstLineOf', () => {
  const pages = scenePages(sceneLines(GROUPS, 1), sizes(200));

  it('is the first line of a page, past a head it repeats', () => {
    expect(firstLineOf(pages, 0)?.key).toBe('h:d1');
    expect(firstLineOf(pages, 1)?.key).toBe('s:d2-2');
    expect(firstLineOf(pages, 2)?.key).toBe('h:d3');
  });

  it('is nothing for a page that is not there', () => {
    expect(firstLineOf(pages, 3)).toBeNull();
    expect(firstLineOf([[]], 0)).toBeNull();
  });
});
