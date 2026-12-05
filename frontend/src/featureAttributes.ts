// The attributes of a feature of a vector layer after a click on the map (adr/0039 A4, F5): the name and the value of each property as the
// source wrote it, in the order of the feature's properties, a page of rows at a time so that the settings bar never scrolls.

import { formatNumber } from './numberFormat';

export interface AttributeRow {
  name: string;
  value: string;
}

// The rows of one page; fewer where the bar is low (`components/FeatureAttributes.tsx`).
export const ATTRIBUTE_PAGE_SIZE = 12;

// A value as text, verbatim: a string as it is, a number or a flag as it is written, nothing for a missing value. It is shown as text, never as
// markup.
export function attributeText(value: unknown): string {
  if (value === null || value === undefined) return '';
  if (typeof value === 'string') return value;
  if (typeof value === 'object') return JSON.stringify(value);
  return String(value);
}

export function attributeRows(properties: Record<string, unknown>): AttributeRow[] {
  return Object.entries(properties).map(([name, value]) => ({ name, value: attributeText(value) }));
}

// A line of the list the bar pages through: a row, or the head of a feature of a map image (A13, F4), which stands alone in `name`.
export interface AttributeLine extends AttributeRow {
  head?: true;
}

export interface AttributePage<T extends AttributeRow = AttributeRow> {
  rows: T[];
  // The first and the last row of the page counted from 1; 0 and 0 where there is none.
  from: number;
  to: number;
  total: number;
  // The page shown, from 0, and how many there are (at least one).
  page: number;
  pages: number;
}

// The page `page` of `rows`; a page out of range is the nearest one, a size under 1 is 1.
export function attributePage<T extends AttributeRow>(rows: readonly T[], page: number, size = ATTRIBUTE_PAGE_SIZE): AttributePage<T> {
  const each = Math.max(1, Math.floor(size));
  const pages = Math.max(1, Math.ceil(rows.length / each));
  const at = Math.min(Math.max(0, Math.floor(page) || 0), pages - 1);
  const shown = rows.slice(at * each, (at + 1) * each);
  return { rows: shown, from: shown.length > 0 ? at * each + 1 : 0, to: at * each + shown.length, total: rows.length, page: at, pages };
}


// The lines of the features a click on a map image found, in order: each feature's head (the name of its layer, else "Feature 2"), then its rows. A13, F4.
export function featureLines(features: readonly { layer: string | null; rows: readonly AttributeRow[] }[]): AttributeLine[] {
  return features.flatMap((feature, n) => [{ name: feature.layer ?? `Feature ${formatNumber(n + 1)}`, value: '', head: true as const }, ...feature.rows]);
}

// The pages of a list with heads (A13, F18): a page that starts in the middle of a feature repeats its head, and a head never ends a page. A page holds at
// most `size` lines, at least two (a head and a row) where there is a head, else at least one.
export function headedPages(lines: readonly AttributeLine[], size = ATTRIBUTE_PAGE_SIZE): AttributeLine[][] {
  const each = Math.max(lines.some((line) => line.head) ? 2 : 1, Math.floor(size));
  const pages: AttributeLine[][] = [];
  let page: AttributeLine[] = [];
  let head: AttributeLine | null = null;
  const turn = () => {
    pages.push(page);
    page = [];
  };
  for (const line of lines) {
    if (line.head) {
      if (page.length > 0 && page.length + 2 > each) turn();
      head = line;
    } else if (page.length >= each) {
      turn();
    }
    if (!line.head && page.length === 0 && head) page.push(head);
    page.push(line);
  }
  if (page.length > 0 || pages.length === 0) pages.push(page);
  return pages;
}

// The page `page` of `headedPages`; a page out of range is the nearest one.
export function headedPage(lines: readonly AttributeLine[], page: number, size = ATTRIBUTE_PAGE_SIZE): { rows: AttributeLine[]; page: number; pages: number } {
  const pages = headedPages(lines, size);
  const at = Math.min(Math.max(0, Math.floor(page) || 0), pages.length - 1);
  return { rows: pages[at], page: at, pages: pages.length };
}
