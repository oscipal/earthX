// The pages of the scenes in "Search results" (UI-13 point 8, F10 = 1, Otto 09.12.2026): as "WMS", the list never scrolls. A page holds as
// many lines as fit, the head of a time step being a line. A page that starts inside the open time step repeats its head, and the head of
// the open time step never ends a page without a scene of it (as `featureAttributes.ts::headedPages`).

import type { StacItem, TimeStepGroup } from './types';

export type SceneLine = { kind: 'head'; group: number; key: string } | { kind: 'scene'; group: number; key: string; item: StacItem };

// The height of a head and of a scene with its gap, the room of the list, and what the open time step adds besides its scenes (the padding
// of its list). In pixels; with no layout (jsdom), `room` is infinite and everything stands on one page.
export interface SceneSizes {
  room: number;
  head: number;
  scene: number;
  open: number;
}

export const headKey = (group: TimeStepGroup): string => `h:${group.key.join('\u0000')}`;
export const sceneKey = (item: StacItem): string => `s:${item.id}`;

// The lines of the list: every head, and the scenes of the open time step under its head.
export function sceneLines(groups: readonly TimeStepGroup[], expanded: number | null): SceneLine[] {
  return groups.flatMap((group, index) => [
    { kind: 'head' as const, group: index, key: headKey(group) },
    ...(index === expanded ? group.items.map((item) => ({ kind: 'scene' as const, group: index, key: sceneKey(item), item })) : []),
  ]);
}

// The pages of `lines`. Every page holds at least one line, or a repeated head and one scene; nothing is lost where the room is too small.
export function scenePages(lines: readonly SceneLine[], { room, head, scene, open }: SceneSizes): SceneLine[][] {
  const pages: SceneLine[][] = [];
  let page: SceneLine[] = [];
  let used = 0;
  let openHead: SceneLine | null = null;
  const turn = () => {
    pages.push(page);
    page = [];
    used = 0;
  };
  lines.forEach((line, i) => {
    if (line.kind === 'head') {
      const next = lines[i + 1];
      const opens = next?.kind === 'scene';
      // A head of the open time step comes with its first scene, or goes to the next page.
      if (page.length > 0 && used + head + (opens ? open + scene : 0) > room) turn();
      openHead = opens ? line : null;
      page.push(line);
      used += head + (opens ? open : 0);
      return;
    }
    // A head alone on its page keeps its first scene, whatever the room.
    if (page.length > 0 && used + scene > room && !(page.length === 1 && page[0] === openHead)) turn();
    if (page.length === 0 && openHead) {
      page.push(openHead);
      used += head + open;
    }
    page.push(line);
    used += scene;
  });
  if (page.length > 0 || pages.length === 0) pages.push(page);
  return pages;
}

// The page that holds the line `key` where it is not a repeated head; `null` where no page does.
export function pageOfLine(pages: readonly SceneLine[][], key: string): number | null {
  const found = pages.findIndex((page, at) => page.some((line, i) => line.key === key && !(at > 0 && i === 0 && line.kind === 'head' && pages[at - 1].some((l) => l.key === key))));
  return found < 0 ? null : found;
}

// The line a page starts with, not counting a head it repeats: the place to keep when the page is turned to.
export function firstLineOf(pages: readonly SceneLine[][], page: number): SceneLine | null {
  const lines = pages[page] ?? [];
  const repeats = page > 0 && lines[0]?.kind === 'head' && pages[page - 1].some((line) => line.key === lines[0].key);
  return lines[repeats ? 1 : 0] ?? null;
}
