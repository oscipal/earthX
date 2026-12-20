// The style of a vector layer (A4): the document, the palette and the MapLibre layers made of both. Synthetic documents only.

import { describe, expect, it } from 'vitest';

import {
  colourExpression,
  colourPaint,
  coloursFrom,
  dataClassToken,
  kindFilter,
  opacityPaint,
  paletteIndex,
  parseVectorStyle,
  vectorLayerSpecs,
  vectorParts,
  type VectorColours,
  type VectorStyle,
} from './vectorStyle';

const PALETTE = Array.from({ length: 12 }, (_, n) => `colour-${n}`);
const COLOURS: VectorColours = { classes: PALETTE, edge: 'edge' };
const document = (over: Record<string, unknown> = {}) => ({
  version: 1,
  layer: 'data',
  geometry: 'polygon',
  colour: 5,
  classes: { column: 'art', values: [{ value: 'Wald', colour: 5 }, { value: 'Wiese', colour: 6 }] },
  ...over,
});
const style = (over: Partial<VectorStyle> = {}): VectorStyle => ({ ...parseVectorStyle(document())!, ...over });

describe('the style document', () => {
  it('is read as the API writes it', () => {
    expect(parseVectorStyle(document())).toEqual({
      layer: 'data',
      geometry: 'polygon',
      colour: 5,
      classes: { column: 'art', values: [{ value: 'Wald', colour: 5 }, { value: 'Wiese', colour: 6 }] },
    });
    expect(parseVectorStyle(document({ classes: null }))?.classes).toBeNull();
  });

  it.each([null, undefined, 'text', 3, [], {}, document({ version: 2 }), document({ version: undefined }), document({ layer: '' }), document({ layer: 4 }), document({ geometry: 'raster' }), document({ geometry: undefined })])(
    'is none for %j',
    (broken) => {
      expect(parseVectorStyle(broken)).toBeNull();
    },
  );

  it('has no classes, one colour, where a style names more classes than there are colours', () => {
    const many = Array.from({ length: 5000 }, (_, n) => ({ value: `class ${n}`, colour: n }));
    expect(parseVectorStyle(document({ classes: { column: 'art', values: many } }))?.classes).toBeNull();
    const twelve = many.slice(0, 12);
    expect(parseVectorStyle(document({ classes: { column: 'art', values: twelve } }))?.classes?.values).toHaveLength(12);
  });

  it('keeps the first of a value written twice, drops rows without a usable value, and has no classes without rows', () => {
    const doubled = parseVectorStyle(document({ classes: { column: 'art', values: [{ value: 'a', colour: 1 }, { value: 'a', colour: 2 }, { value: null, colour: 3 }, 'x', { value: 7, colour: 4 }] } }));
    expect(doubled?.classes?.values).toEqual([{ value: 'a', colour: 1 }, { value: '7', colour: 4 }]);
    expect(parseVectorStyle(document({ classes: { column: 'art', values: [] } }))?.classes).toBeNull();
    expect(parseVectorStyle(document({ classes: { column: '', values: [{ value: 'a', colour: 1 }] } }))?.classes).toBeNull();
    expect(parseVectorStyle(document({ classes: { column: 'art', values: 'x' } }))?.classes).toBeNull();
  });
});

describe('the palette', () => {
  it('names twelve tokens, 0 to 11', () => {
    expect(Array.from({ length: 12 }, (_, n) => dataClassToken(n))).toEqual(Array.from({ length: 12 }, (_, n) => `--data-class-${n}`));
  });

  it('wraps a number outside 0-11 round and takes the first colour for anything that is no number', () => {
    expect([0, 11, 12, 13, -1, -12, 3.9].map(paletteIndex)).toEqual([0, 11, 0, 1, 11, 0, 3]);
    expect([NaN, Infinity, '4', null, undefined].map(paletteIndex)).toEqual([0, 0, 0, 0, 0]);
  });

  it('is read from the page token by token, and is none where one is missing', () => {
    const read = (token: string) => (token === '--panel-bg' ? ' rgba(1, 2, 3, 0.5) ' : ` ${token.replace('--data-class-', 'c')} `);
    const colours = coloursFrom(read);
    expect(colours?.classes).toHaveLength(12);
    expect(colours?.classes[0]).toBe('c0');
    expect(colours?.classes[11]).toBe('c11');
    expect(colours?.edge).toBe('rgba(1, 2, 3, 0.5)');
    expect(coloursFrom((token) => (token === '--data-class-7' ? '' : 'x'))).toBeNull();
    expect(coloursFrom((token) => (token === '--panel-bg' ? '' : 'x'))).toBeNull();
  });
});

describe('the colour of a layer', () => {
  it('is one colour without classes', () => {
    expect(colourExpression(style({ classes: null }), COLOURS)).toBe('colour-5');
  });

  it('is a match on the column with the colour of the layer as the fallback', () => {
    expect(colourExpression(style(), COLOURS)).toEqual(['match', ['to-string', ['get', 'art']], 'Wald', 'colour-5', 'Wiese', 'colour-6', 'colour-5']);
    expect(colourExpression(style({ colour: 9 }), COLOURS)).toEqual(['match', ['to-string', ['get', 'art']], 'Wald', 'colour-5', 'Wiese', 'colour-6', 'colour-9']);
  });

  it('follows the theme: the same style, the other palette, other colours', () => {
    const other: VectorColours = { classes: PALETTE.map((c) => `dark-${c}`), edge: 'dark-edge' };
    const parts = (colours: VectorColours) => colourPaint(style(), 'lyr', colours).map(({ id, paint }) => ({ id, paint: JSON.stringify(paint) }));
    expect(parts(COLOURS)).not.toEqual(parts(other));
    expect(parts(other)[0].paint).toContain('dark-colour-5');
  });
});

describe('the layers of the map', () => {
  it('draws a polygon as a fill and its outline over it, the first with the id of the overlay', () => {
    expect(vectorParts(style(), 'lyr')).toEqual([
      { id: 'lyr', type: 'fill', area: true },
      { id: 'lyr-line', type: 'line', area: true },
    ]);
    const [fill, line] = vectorLayerSpecs(style(), 'lyr', 'src', COLOURS, 1);
    expect(fill).toMatchObject({ id: 'lyr', type: 'fill', source: 'src', 'source-layer': 'data' });
    expect(fill.paint).toMatchObject({ 'fill-opacity': 0.35 });
    expect(line).toMatchObject({ id: 'lyr-line', type: 'line', source: 'src', 'source-layer': 'data' });
    expect(line.paint).toMatchObject({ 'line-width': 1, 'line-opacity': 1 });
  });

  it('draws a line as one line of 1.5', () => {
    const specs = vectorLayerSpecs(style({ geometry: 'line', classes: null }), 'lyr', 'src', COLOURS, 0.5);
    expect(specs).toHaveLength(1);
    expect(specs[0]).toMatchObject({ id: 'lyr', type: 'line', paint: { 'line-width': 1.5, 'line-opacity': 0.5, 'line-color': 'colour-5' } });
  });

  it('draws a point as a circle of 4 with a thin edge in the colour of the panels', () => {
    const specs = vectorLayerSpecs(style({ geometry: 'point' }), 'lyr', 'src', COLOURS, 1);
    expect(specs).toHaveLength(1);
    expect(specs[0]).toMatchObject({
      id: 'lyr',
      type: 'circle',
      paint: { 'circle-radius': 4, 'circle-stroke-width': 1, 'circle-stroke-color': 'edge', 'circle-opacity': 1, 'circle-stroke-opacity': 1 },
    });
    expect((specs[0].paint as Record<string, unknown>)['circle-color']).toEqual(colourExpression(style(), COLOURS));
  });

  it('puts the classes into the colour of every part', () => {
    for (const geometry of ['polygon', 'line', 'point'] as const) {
      for (const spec of vectorLayerSpecs(style({ geometry }), 'lyr', 'src', COLOURS, 1)) {
        const colour = Object.entries(spec.paint as Record<string, unknown>).find(([name]) => /^(?:fill|line|circle)-color$/u.test(name))?.[1];
        expect(colour, `${geometry} ${String(spec.id)}`).toEqual(colourExpression(style(), COLOURS));
      }
    }
  });

  it('scales every opacity with the opacity of the layer, the fill by its own fraction', () => {
    const paint = (opacity: number) => Object.fromEntries(opacityPaint(style(), 'lyr', opacity).map(({ id, paint: p }) => [id, p]));
    expect(paint(1)).toEqual({ lyr: { 'fill-opacity': 0.35 }, 'lyr-line': { 'line-opacity': 1 } });
    expect(paint(0.5)).toEqual({ lyr: { 'fill-opacity': 0.175 }, 'lyr-line': { 'line-opacity': 0.5 } });
    expect(paint(0)).toEqual({ lyr: { 'fill-opacity': 0 }, 'lyr-line': { 'line-opacity': 0 } });
    expect(opacityPaint(style({ geometry: 'point' }), 'p', 0.4)[0].paint).toEqual({ 'circle-opacity': 0.4, 'circle-stroke-opacity': 0.4 });
  });
});

// A24b PR 2: points, lines and areas in one layer (F13) and the colour the types of a block share beyond the eleven largest (F16).
describe('a layer of mixed geometry', () => {
  const mixed = () => style({ geometry: 'mixed' });

  it('is read from its document', () => {
    expect(parseVectorStyle(document({ geometry: 'mixed' }))?.geometry).toBe('mixed');
    expect(parseVectorStyle(document({ geometry: 'collection' }))).toBeNull();
  });

  it('draws areas, their outlines, lines and points, bottom to top, each only for its own kind', () => {
    const specs = vectorLayerSpecs(mixed(), 'lyr', 'src', COLOURS, 1);
    expect(specs.map((spec) => [spec.id, spec.type])).toEqual([
      ['lyr', 'fill'],
      ['lyr-line', 'line'],
      ['lyr-lines', 'line'],
      ['lyr-points', 'circle'],
    ]);
    expect(specs.map((spec) => spec.filter)).toEqual([kindFilter('polygon'), kindFilter('polygon'), kindFilter('line'), kindFilter('point')]);
    expect(kindFilter('polygon')).toEqual(['in', ['geometry-type'], ['literal', ['Polygon', 'MultiPolygon']]]);
    expect((specs[1].paint as Record<string, unknown>)['line-width']).toBe(1);
    expect((specs[2].paint as Record<string, unknown>)['line-width']).toBe(1.5);
    expect(vectorParts(mixed(), 'lyr').filter((part) => part.area).map((part) => part.id)).toEqual(['lyr', 'lyr-line']);
  });

  it('takes the classes and the opacity in every part', () => {
    const colour = colourExpression(mixed(), COLOURS);
    expect(colourPaint(mixed(), 'lyr', COLOURS).map((part) => Object.values(part.paint)[0])).toEqual([colour, colour, colour, colour]);
    expect(opacityPaint(mixed(), 'lyr', 0.5).map((part) => part.id)).toEqual(['lyr', 'lyr-line', 'lyr-lines', 'lyr-points']);
  });

  it('draws a layer of one kind without a filter, as before', () => {
    for (const geometry of ['polygon', 'line', 'point'] as const) {
      for (const spec of vectorLayerSpecs(style({ geometry }), 'lyr', 'src', COLOURS, 1)) expect(spec.filter).toBeUndefined();
    }
  });
});

describe('the colour the types of a block share', () => {
  const eleven = Array.from({ length: 11 }, (_, n) => ({ value: `Typ ${n}`, colour: n }));
  const shared = (other: unknown, values = eleven) => parseVectorStyle(document({ classes: { column: 'earthx_type', values, other } }));

  it('is read beside the eleven largest types and colours every other value', () => {
    const read = shared({ colour: 11, count: 4 })!;
    expect(read.classes?.other).toEqual({ colour: 11, count: 4 });
    const expression = colourExpression(read, COLOURS) as unknown[];
    expect(expression.at(-1)).toBe('colour-11');
    expect(expression).toContain('colour-10');
  });

  it('is left out where it is no count or stands beside twelve values', () => {
    expect(shared({ colour: 11, count: 0 })?.classes?.other).toBeUndefined();
    expect(shared({ colour: 11 })?.classes?.other).toBeUndefined();
    expect(shared({ colour: 11, count: 2 }, [...eleven, { value: 'Typ 11', colour: 11 }])?.classes?.other).toBeUndefined();
  });

  it('leaves the colour of a layer without it as the fallback', () => {
    expect((colourExpression(style(), COLOURS) as unknown[]).at(-1)).toBe('colour-5');
  });
});
