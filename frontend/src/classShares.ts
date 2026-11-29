// The share of each class in the AOI (M5-16, adr/0030 F9): from the count of each value the statistics name (`Histogram.values`) and the
// classes of the band (`band_classes`, M5-62). Only the valid pixels count, nodata does not; the area is the count times the area of a
// pixel. A value without a class still counts, under its value and without a colour. One pixel in the area (a point, M5-69) is that
// pixel's class alone.

import type { BandClass } from './bandClasses';
import type { ValueCounts } from './histogram';
import { formatNumber, formatPercent, significant } from './numberFormat';

export interface ClassShare {
  value: number;
  name: string;
  // `null` for a value the band names no class for.
  colour: string | null;
  count: number;
  // Of the valid pixels, 0…100.
  percent: number;
  // `null` where the area of a pixel is not known.
  km2: number | null;
}

export type ClassShares = { kind: 'shares'; rows: ClassShare[] } | { kind: 'pixel'; row: ClassShare };

// The shares of the classes, largest first (the same share by value); `null` where nothing is counted.
export function classSharesOf(values: ValueCounts | undefined, classes: readonly BandClass[]): ClassShares | null {
  if (!values) return null;
  const valid = values.counts.reduce((sum, [, count]) => sum + count, 0);
  if (valid <= 0) return null;
  const rows = values.counts.map(([value, count]): ClassShare => {
    const known = classes.find((entry) => entry.value === value);
    return {
      value,
      name: known?.name ?? String(value),
      colour: known?.colour ?? null,
      count,
      percent: (100 * count) / valid,
      km2: values.pixelArea === null ? null : (count * values.pixelArea) / 1e6,
    };
  });
  if (values.pixels === 1 && rows.length === 1) return { kind: 'pixel', row: rows[0] };
  return { kind: 'shares', rows: rows.sort((a, b) => b.count - a.count || a.value - b.value) };
}

// Whole percents; a class that is there but under half a percent is "<1%".
export const shareText = (percent: number): string => (percent > 0 && percent < 0.5 ? '<1%' : formatPercent(Math.round(percent)));

// Three significant digits within the three decimals of every number of the page; an area under 0.01 km² in m², so that a small class
// does not read as "0 km²" or in scientific notation.
const SMALL_KM2 = 0.01;
export const areaText = (km2: number): string =>
  km2 > 0 && km2 < SMALL_KM2 ? `${formatNumber(significant(km2 * 1e6, 3))} m²` : `${formatNumber(significant(km2, 3))} km²`;

// Several rows as one, "Other": the classes the panel has no room for.
export function otherOf(rows: readonly ClassShare[]): ClassShare {
  const count = rows.reduce((sum, row) => sum + row.count, 0);
  const km2 = rows.every((row) => row.km2 !== null) ? rows.reduce((sum, row) => sum + (row.km2 ?? 0), 0) : null;
  return { value: Number.NaN, name: 'Other', colour: null, count, percent: rows.reduce((sum, row) => sum + row.percent, 0), km2 };
}
