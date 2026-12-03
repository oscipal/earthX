// The attributes of a clicked feature (A4, F5): rows as text, in the order of the properties, and their pages.

import { describe, expect, it } from 'vitest';

import { ATTRIBUTE_PAGE_SIZE, attributePage, attributeRows, attributeText, featureLines, type AttributeRow } from './featureAttributes';

const rows = (n: number): AttributeRow[] => Array.from({ length: n }, (_, i) => ({ name: `n${i + 1}`, value: `v${i + 1}` }));

describe('the rows of a feature', () => {
  it('keep the order of the properties and the values as the source wrote them', () => {
    expect(attributeRows({ zeta: 'Wald', alpha: 12, flag: false, empty: null, gone: undefined })).toEqual([
      { name: 'zeta', value: 'Wald' },
      { name: 'alpha', value: '12' },
      { name: 'flag', value: 'false' },
      { name: 'empty', value: '' },
      { name: 'gone', value: '' },
    ]);
  });

  it('do not round or trim a value, and leave markup as text', () => {
    expect(attributeText(0.123456789)).toBe('0.123456789');
    expect(attributeText('  <b>x</b> & "y"  ')).toBe('  <b>x</b> & "y"  ');
    expect(attributeText({ a: [1, 2] })).toBe('{"a":[1,2]}');
  });

  it('are none for a feature without properties', () => {
    expect(attributeRows({})).toEqual([]);
  });
});

describe('the pages', () => {
  it('have 12 rows', () => {
    expect(ATTRIBUTE_PAGE_SIZE).toBe(12);
    const first = attributePage(rows(40), 0);
    expect(first.rows).toHaveLength(12);
    expect(first).toMatchObject({ from: 1, to: 12, total: 40, page: 0, pages: 4 });
    expect(first.pages).toBe(4);
  });

  it('end with the rest', () => {
    const last = attributePage(rows(40), 3);
    expect(last.rows.map((r) => r.name)).toEqual(['n37', 'n38', 'n39', 'n40']);
    expect(last.page).toBe(3);
  });

  it('take the nearest page for one out of range or no number', () => {
    expect(attributePage(rows(40), 99).page).toBe(3);
    expect(attributePage(rows(40), -4).page).toBe(0);
    expect(attributePage(rows(40), Number.NaN).page).toBe(0);
  });

  it('are one page, with the range of what there is, for few rows', () => {
    expect(attributePage(rows(5), 0).pages).toBe(1);
    expect(attributePage(rows(1), 0).rows).toHaveLength(1);
    expect(attributePage(rows(12), 0).pages).toBe(1);
    expect(attributePage(rows(13), 0).pages).toBe(2);
  });

  it('are empty for no rows', () => {
    const none = attributePage([], 0);
    expect(none).toMatchObject({ rows: [], from: 0, to: 0, total: 0, page: 0, pages: 1 });
  });

  it('take a smaller size where the bar is low, and never less than one row', () => {
    const page = attributePage(rows(40), 1, 9);
    expect(page.rows).toHaveLength(9);
    expect(page.rows[0].name).toBe('n10');
    expect(attributePage(rows(3), 1, 0).rows).toHaveLength(1);
  });
});

describe('the lines of the features of a WMS (A13, F4)', () => {
  it('give each feature a head, the name of its layer or "Feature n" by its place, and then its rows', () => {
    expect(featureLines([{ layer: 'Rivers', rows: rows(2) }, { layer: null, rows: rows(1) }, { layer: 'Gauges', rows: rows(1) }])).toEqual([
      { name: 'Rivers', value: '', head: true },
      ...rows(2),
      { name: 'Feature 2', value: '', head: true },
      ...rows(1),
      { name: 'Gauges', value: '', head: true },
      ...rows(1),
    ]);
  });

  it('are none for no feature, and page like rows', () => {
    expect(featureLines([])).toEqual([]);
    const lines = featureLines([{ layer: 'A', rows: rows(14) }]);
    expect(lines).toHaveLength(15);
    expect(attributePage(lines, 1).rows).toHaveLength(3);
    expect(attributePage(lines, 0).rows[0].head).toBe(true);
  });
});
