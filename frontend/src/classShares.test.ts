import { describe, expect, it } from 'vitest';

import type { BandClass } from './bandClasses';
import { areaText, classSharesOf, otherOf, shareText } from './classShares';
import { histogramOf } from './histogram';

const CLASSES: BandClass[] = [
  { value: 10, name: 'Tree cover', colour: '#006400' },
  { value: 80, name: 'Permanent water bodies', colour: '#0064c8' },
  { value: 50, name: 'Built-up', colour: '#fa0000' },
];
const HISTOGRAM = [[1, 1], [10, 50, 90]];

// The statistics of a band as the routes write them: 100 m² a pixel, 2000 pixels of which 1000 are valid.
const stats = (counts: unknown, extra: Record<string, unknown> = {}) => ({ count: 1000, valid_percent: 50, histogram: HISTOGRAM, value_counts: counts, pixel_area_m2: 100, ...extra });
const sharesOf = (counts: unknown, extra: Record<string, unknown> = {}) => classSharesOf(histogramOf(stats(counts, extra))?.values, CLASSES);

describe('the shares of the classes', () => {
  it('are of the valid pixels, largest first, with their area', () => {
    const shares = sharesOf([[10, 340], [50, 540], [80, 120]]);
    expect(shares).toEqual({
      kind: 'shares',
      rows: [
        { value: 50, name: 'Built-up', colour: '#fa0000', count: 540, percent: 54, km2: 0.054 },
        { value: 10, name: 'Tree cover', colour: '#006400', count: 340, percent: 34, km2: 0.034 },
        { value: 80, name: 'Permanent water bodies', colour: '#0064c8', count: 120, percent: 12, km2: 0.012 },
      ],
    });
  });

  it('leave nodata out: the shares add up to 100 although half the area is nodata', () => {
    const shares = sharesOf([[10, 250], [80, 750]]);
    expect(shares?.kind === 'shares' && shares.rows.reduce((sum, row) => sum + row.percent, 0)).toBe(100);
  });

  it('count a value without a class under its value and without a colour', () => {
    const shares = sharesOf([[10, 500], [33, 500]]);
    expect(shares?.kind === 'shares' && shares.rows.find((row) => row.value === 33)).toMatchObject({ name: '33', colour: null, percent: 50 });
  });

  it('have no area where the area of a pixel is not known', () => {
    const shares = sharesOf([[10, 1000]], { pixel_area_m2: undefined });
    expect(shares?.kind === 'shares' && shares.rows[0].km2).toBeNull();
  });

  it('are the class of the pixel where the area has one pixel (a point)', () => {
    expect(sharesOf([[80, 1]], { count: 1, valid_percent: 100 })).toEqual({
      kind: 'pixel',
      row: { value: 80, name: 'Permanent water bodies', colour: '#0064c8', count: 1, percent: 100, km2: 0.0001 },
    });
  });

  it('are nothing without counts, or with counts that do not read', () => {
    expect(classSharesOf(undefined, CLASSES)).toBeNull();
    expect(histogramOf(stats(undefined))?.values).toBeUndefined();
    for (const broken of [[], [[10]], [[10, 1.5]], [['10', 1]], [[10, 0]], 'x']) expect(histogramOf(stats(broken))?.values).toBeUndefined();
    expect(histogramOf(stats([[10, 1]], { valid_percent: 0 }))?.values).toBeUndefined();
  });

  it('keep the histogram readable when the counts are broken', () => {
    expect(histogramOf(stats([['x', 1]]))).toEqual({ counts: [1, 1], edges: [10, 50, 90] });
  });
});

describe('the numbers of a share', () => {
  it('are whole percents, under half a percent "<1%"', () => {
    expect([shareText(34.4), shareText(0.6), shareText(0.2), shareText(100)]).toEqual(['34%', '1%', '<1%', '100%']);
  });

  it('are km² with three significant digits, under 0.01 km² m²', () => {
    expect([areaText(12.345), areaText(0.041234), areaText(1234.5), areaText(0.0041234), areaText(0.0001)]).toEqual(['12.3 km²', '0.041 km²', '1230 km²', '4120 m²', '100 m²']);
  });

  it('put the rest together as "Other"', () => {
    const rows = [
      { value: 10, name: 'a', colour: '#000000', count: 3, percent: 3, km2: 0.3 },
      { value: 20, name: 'b', colour: '#000000', count: 2, percent: 2, km2: 0.2 },
    ];
    expect(otherOf(rows)).toMatchObject({ name: 'Other', colour: null, count: 5, percent: 5, km2: 0.5 });
    expect(otherOf([{ ...rows[0], km2: null }, rows[1]]).km2).toBeNull();
  });
});
