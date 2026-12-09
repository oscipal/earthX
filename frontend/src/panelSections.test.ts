import { describe, expect, it } from 'vitest';

import { sectionsThatFit, type SectionSize } from './panelSections';

const SIZES: SectionSize[] = [
  { id: 'scene', head: 20, body: 30 },
  { id: 'aoi', head: 20, body: 100 },
  { id: 'datasets', head: 20, body: 90 },
  { id: 'date', head: 20, body: 30 },
];
const all = 80 + 30 + 100 + 90 + 30;
const open = (room: number, openedLast: string[] = [], closed: string[] = []) =>
  [...sectionsThatFit(SIZES, room, openedLast, new Set(closed))].sort();

describe('sectionsThatFit (UI-13 F8)', () => {
  it('keeps every section open where all fit', () => {
    expect(open(all)).toEqual(['aoi', 'datasets', 'date', 'scene']);
  });

  it('closes from the bottom up, as few as needed', () => {
    expect(open(all - 1)).toEqual(['aoi', 'datasets', 'scene']);
    expect(open(all - 31)).toEqual(['aoi', 'scene']);
    expect(open(all - 121)).toEqual(['scene']);
    expect(open(80 + 30)).toEqual(['scene']);
  });

  it('closes the one opened last by hand last', () => {
    expect(open(80 + 30, ['date'])).toEqual(['date']);
    expect(open(80 + 100, ['aoi', 'date'])).toEqual(['date']);
    expect(open(80 + 130, ['date', 'aoi'])).toEqual(['aoi', 'date']);
  });

  it('leaves closed what the user closed, and opens nothing in its place', () => {
    expect(open(all, [], ['aoi'])).toEqual(['datasets', 'date', 'scene']);
    expect(open(0, [], ['scene', 'aoi', 'datasets', 'date'])).toEqual([]);
  });

  it('keeps one open in a window too low for any', () => {
    expect(open(0)).toEqual(['scene']);
    expect(open(-50, ['datasets'])).toEqual(['datasets']);
  });

  it('closes those named to fold last after the others, the first named last (#548 question 1 = 2)', () => {
    const last = (room: number, foldLast: string[], openedLast: string[] = []) =>
      [...sectionsThatFit(SIZES, room, openedLast, new Set(), foldLast)].sort();
    expect(last(80 + 100, ['aoi'])).toEqual(['aoi']);
    expect(last(80 + 130, ['aoi'])).toEqual(['aoi', 'scene']);
    expect(last(0, ['aoi'])).toEqual(['aoi']);
    expect(last(0, ['aoi', 'scene'])).toEqual(['aoi']);
    expect(last(0, ['scene', 'aoi'])).toEqual(['scene']);
    // Opened by hand still closes last of all.
    expect(last(80 + 30, ['aoi'], ['date'])).toEqual(['date']);
  });

  it('has nothing to do without sections', () => {
    expect([...sectionsThatFit([], 100, ['x'], new Set())]).toEqual([]);
  });
});
