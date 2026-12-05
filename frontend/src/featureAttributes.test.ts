// The attributes of a clicked feature (A4, F5): rows as text, in the order of the properties, and their pages.

import { describe, expect, it } from 'vitest';

import { ATTRIBUTE_PAGE_SIZE, attributePage, attributeRows, attributeText, featureLines, headedPage, headedPages, type AttributeRow } from './featureAttributes';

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

  it('are none for no feature', () => {
    expect(featureLines([])).toEqual([]);
    expect(featureLines([{ layer: 'A', rows: rows(14) }])).toHaveLength(15);
  });
});

describe('the pages of lines with heads (A13, F18)', () => {
  const names = (page: readonly { name: string; head?: true }[]) => page.map((line) => (line.head ? `[${line.name}]` : line.name));
  const lines = (...sizes: number[]) => featureLines(sizes.map((n, i) => ({ layer: `F${i + 1}`, rows: rows(n) })));

  it('repeat the head of a feature on the page that goes on with it', () => {
    const pages = headedPages(lines(14), 12);
    expect(pages).toHaveLength(2);
    expect(pages[0]).toHaveLength(12);
    expect(names(pages[1])).toEqual(['[F1]', 'n12', 'n13', 'n14']);
  });

  it('keep a head from ending a page: it goes to the next page with its rows', () => {
    const pages = headedPages(lines(10, 3), 12);
    expect(names(pages[0])).toHaveLength(11);
    expect(pages[0].at(-1)!.head).toBeUndefined();
    expect(names(pages[1])[0]).toBe('[F2]');
    expect(pages[1]).toHaveLength(4);
  });

  it('put a head and at least one row on every page, whatever the size', () => {
    for (const size of [0, 1, 2, 3, 5]) {
      for (const page of headedPages(lines(4, 1, 3), size)) {
        expect(page[0].head).toBe(true);
        expect(page.at(-1)!.head).toBeUndefined();
        expect(page.length).toBeLessThanOrEqual(Math.max(2, size));
      }
    }
  });

  it('lose no row and repeat none that is not a head', () => {
    const all = lines(14, 1, 7);
    const rowsOf = headedPages(all, 5).flat().filter((line) => !line.head);
    expect(rowsOf).toEqual(all.filter((line) => !line.head));
  });

  it('are one empty page for no line, and a page out of range is the nearest', () => {
    expect(headedPages([], 12)).toEqual([[]]);
    expect(headedPage(lines(14), 99, 12)).toMatchObject({ page: 1, pages: 2 });
    expect(headedPage(lines(14), -1, 12).page).toBe(0);
    expect(headedPage(lines(14), Number.NaN, 12).page).toBe(0);
  });

  it('page lines without heads like plain rows, down to one row', () => {
    expect(headedPages(rows(5), 1)).toHaveLength(5);
    expect(headedPages(rows(13), 12)).toHaveLength(2);
  });
});
