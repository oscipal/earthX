// @vitest-environment jsdom
//
// M5-16: the share of each class in the AOI under the histogram of a band of classes, the class of the one pixel of a point, and "Other"
// where the settings bar has no room for every row (it never scrolls).

import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';

import type { BandClass } from '../bandClasses';
import type { Histogram } from '../histogram';
import ClassHistogram from './ClassHistogram';

declare global {
  // eslint-disable-next-line no-var
  var IS_REACT_ACT_ENVIRONMENT: boolean;
}

const CLASSES: BandClass[] = [
  { value: 10, name: 'Tree cover', colour: '#006400' },
  { value: 20, name: 'Shrubland', colour: '#ffbb22' },
  { value: 50, name: 'Built-up', colour: '#fa0000' },
  { value: 80, name: 'Permanent water bodies', colour: '#0064c8' },
];
const BARS = { counts: [1, 1], edges: [10, 45, 80] };
const SHARES: Histogram = { ...BARS, values: { counts: [[10, 340], [20, 60], [50, 480], [80, 120]], pixelArea: 100, pixels: 2000 } };

let container: HTMLDivElement;
let root: Root;

beforeEach(() => {
  globalThis.IS_REACT_ACT_ENVIRONMENT = true;
  container = document.createElement('div');
  container.className = 'insp-body';
  document.body.appendChild(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
});

const render = async (histogram: Histogram) => {
  await act(async () => {
    root.render(<ClassHistogram histogram={histogram} classes={CLASSES} />);
  });
};
const rows = () => [...container.querySelectorAll('.class-shares li')].map((li) => [...li.children].map((cell) => cell.textContent));
const swatches = () => [...container.querySelectorAll<HTMLElement>('.class-shares .class-swatch')].map((swatch) => swatch.style.background);

describe('the shares of the classes in the AOI', () => {
  it('lists each class with its share and area, largest first, in the colours of the registry', async () => {
    await render(SHARES);
    expect(rows()).toEqual([
      ['', 'Built-up', '48%', '0.048 km²'],
      ['', 'Tree cover', '34%', '0.034 km²'],
      ['', 'Permanent water bodies', '12%', '0.012 km²'],
      ['', 'Shrubland', '6%', '6000 m²'],
    ]);
    expect(swatches()).toEqual(['rgb(250, 0, 0)', 'rgb(0, 100, 0)', 'rgb(0, 100, 200)', 'rgb(255, 187, 34)']);
  });

  it('shows the class of the pixel of a point, without share or area', async () => {
    await render({ ...BARS, values: { counts: [[80, 1]], pixelArea: 100, pixels: 1 } });
    expect(rows()).toEqual([['', 'Permanent water bodies', '80', '']]);
    expect(container.querySelector('.class-shares')?.getAttribute('aria-label')).toBe('Class of the pixel');
  });

  it('lists nothing where the measure counted no values (the first scene, a float result)', async () => {
    await render(BARS);
    expect(container.querySelector('.class-shares')).toBeNull();
    expect(container.querySelector('.class-hist')).not.toBeNull();
  });

  it('puts the rows it has no room for together as "Other", with their classes in its tooltip', async () => {
    // Room for three rows: the body overflows while more stand in it.
    Object.defineProperty(container, 'clientHeight', { configurable: true, get: () => 60 });
    Object.defineProperty(container, 'scrollHeight', { configurable: true, get: () => 20 * container.querySelectorAll('.class-shares li').length });
    await render(SHARES);
    expect(rows()).toEqual([
      ['', 'Built-up', '48%', '0.048 km²'],
      ['', 'Tree cover', '34%', '0.034 km²'],
      ['', 'Other', '18%', '0.018 km²'],
    ]);
    const other = [...container.querySelectorAll<HTMLElement>('.share-name')].find((name) => name.textContent === 'Other');
    expect(other?.dataset.tip).toBe('Permanent water bodies 12%\nShrubland 6%');
    expect(container.querySelectorAll('.class-shares .share-blank').length).toBe(1);
  });

  it('keeps every row where giving up rows would not end the overflow (the narrow sheet scrolls without them too)', async () => {
    Object.defineProperty(container, 'clientHeight', { configurable: true, get: () => 60 });
    Object.defineProperty(container, 'scrollHeight', { configurable: true, get: () => 400 + 20 * container.querySelectorAll('.class-shares li').length });
    const box = HTMLUListElement.prototype.getBoundingClientRect;
    HTMLUListElement.prototype.getBoundingClientRect = function rows(this: HTMLUListElement) {
      return { height: 20 * this.querySelectorAll('li').length } as DOMRect;
    };
    try {
      await render(SHARES);
    } finally {
      HTMLUListElement.prototype.getBoundingClientRect = box;
    }
    expect(rows().map((row) => row[1])).toEqual(['Built-up', 'Tree cover', 'Permanent water bodies', 'Shrubland']);
  });
});
