// The line of the AOI (UI-13 point 10, F11 = 1): its colours are those of the tokens, and every background holds 3:1 against its
// core or its edge. The backgrounds are sample colours (plan ui-13 §2), not pixels of the basemaps.

import { describe, expect, it } from 'vitest';

import { AOI_CORE, AOI_CORE_WIDTH, AOI_EDGE, AOI_EDGE_WIDTH, contrast, luminance } from './aoiLine';
import tokens from './tokens.css?raw';

function token(theme: string, name: string): string | undefined {
  const start = tokens.indexOf(`.app[data-theme='${theme}'] {`);
  const body = tokens.slice(start, tokens.indexOf('}', start));
  return body.match(new RegExp(`\\s${name}:\\s*(#[0-9a-fA-F]{6})`, 'u'))?.[1].toLowerCase();
}

const SAMPLES: Record<string, string> = {
  'dark map': '#04070a',
  'light map': '#ffffff',
  snow: '#f2f2f2',
  water: '#0d1f33',
  forest: '#26331f',
  field: '#6b7a45',
  town: '#8c8c8c',
  desert: '#c9a877',
  'middle grey': '#767676',
};

const best = (background: string) => Math.max(contrast(AOI_CORE, background), contrast(AOI_EDGE, background));

describe('the colours of the AOI line', () => {
  it('are --accent and --map-bg of the dark theme', () => {
    expect(token('tech', '--accent')).toBe(AOI_CORE);
    expect(token('tech', '--map-bg')).toBe(AOI_EDGE);
  });

  it('have an edge wider than the core on both sides', () => {
    expect(AOI_EDGE_WIDTH - AOI_CORE_WIDTH).toBeGreaterThanOrEqual(2);
  });

  it('stand 3:1 apart, core against edge', () => {
    expect(contrast(AOI_CORE, AOI_EDGE)).toBeGreaterThan(12);
  });

  it.each(Object.entries(SAMPLES))('hold 3:1 against %s with the core or the edge', (_, background) => {
    expect(best(background)).toBeGreaterThanOrEqual(3);
  });

  it('hold 3:1 against every grey from black to white', () => {
    for (let level = 0; level <= 255; level++) {
      const grey = `#${level.toString(16).padStart(2, '0').repeat(3)}`;
      expect(best(grey), grey).toBeGreaterThanOrEqual(3);
    }
  });

  it('miss 3:1 with the core alone on light ground, which is why it has an edge (counter-check)', () => {
    expect(contrast(AOI_CORE, SAMPLES['light map'])).toBeLessThan(3);
    expect(contrast(AOI_CORE, SAMPLES.town)).toBeLessThan(3);
  });
});

describe('luminance and contrast', () => {
  it('give black and white their ends', () => {
    expect(luminance('#000000')).toBe(0);
    expect(luminance('#ffffff')).toBeCloseTo(1, 6);
    expect(contrast('#000000', '#ffffff')).toBeCloseTo(21, 6);
  });

  it('are the same in either order, and 1 for one colour', () => {
    expect(contrast(AOI_CORE, '#767676')).toBe(contrast('#767676', AOI_CORE));
    expect(contrast('#767676', '#767676')).toBe(1);
  });
});
