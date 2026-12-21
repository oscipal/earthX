// The style of a vector layer (adr/0039 A4): the document `GET /listed/{id}/style` returns, and what the map draws from it. The style names
// colours by a number 0-11 of the categorical palette the frontend owns (`--data-class-0` to `--data-class-11` in `tokens.css`, F4); the
// colours themselves are read from the page, so the layer follows the theme.

// `mixed`: points, lines and areas in one layer (A24b F13), drawn as a circle, a line and a fill, each for its own kind.
export type VectorGeometry = 'point' | 'line' | 'polygon' | 'mixed';

// The classes of a style: a colour per value; `other` is the colour the types of a block share beyond its eleven largest (A24b F16), with how
// many share it.
export interface VectorClasses {
  column: string;
  values: { value: string; colour: number }[];
  other?: { colour: number; count: number };
}

export interface VectorStyle {
  // The one source layer of the tiles.
  layer: string;
  geometry: VectorGeometry;
  // The colour of the layer: the one of a layer without classes, the fallback of one with classes.
  colour: number;
  classes: VectorClasses | null;
}

export const PALETTE_SIZE = 12;
const GEOMETRIES = new Set<string>(['point', 'line', 'polygon', 'mixed']);

// The number of a palette colour as the style gives it; a number outside 0-11 wraps round, anything else is the first colour.
export function paletteIndex(value: unknown): number {
  if (typeof value !== 'number' || !Number.isFinite(value)) return 0;
  return ((Math.trunc(value) % PALETTE_SIZE) + PALETTE_SIZE) % PALETTE_SIZE;
}

// The name of the token of a palette colour.
export const dataClassToken = (index: number): string => `--data-class-${paletteIndex(index)}`;

// What the document says, or `null` where it is not a style of version 1 with a source layer and a geometry.
export function parseVectorStyle(document: unknown): VectorStyle | null {
  if (!document || typeof document !== 'object') return null;
  const doc = document as Record<string, unknown>;
  if (doc.version !== 1) return null;
  if (typeof doc.layer !== 'string' || doc.layer === '') return null;
  if (typeof doc.geometry !== 'string' || !GEOMETRIES.has(doc.geometry)) return null;
  return { layer: doc.layer, geometry: doc.geometry as VectorGeometry, colour: paletteIndex(doc.colour), classes: parseClasses(doc.classes) };
}

function parseClasses(value: unknown): VectorStyle['classes'] {
  if (!value || typeof value !== 'object') return null;
  const { column, values, other } = value as Record<string, unknown>;
  if (typeof column !== 'string' || column === '' || !Array.isArray(values)) return null;
  const seen = new Set<string>();
  const rows: { value: string; colour: number }[] = [];
  for (const row of values) {
    if (!row || typeof row !== 'object') continue;
    const { value: written, colour } = row as Record<string, unknown>;
    if (typeof written !== 'string' && typeof written !== 'number') continue;
    const text = String(written);
    // A value twice would be a branch label twice in the expression: the first one counts.
    if (seen.has(text)) continue;
    seen.add(text);
    rows.push({ value: text, colour: paletteIndex(colour) });
    // More classes than colours is no style of ours (A4 plan §5: 2 to 12): one colour, and a legend that fits.
    if (rows.length > PALETTE_SIZE) return null;
  }
  if (rows.length === 0) return null;
  const shared = parseOther(other);
  // The shared colour stands beside the eleven largest types only; with it, twelve rows in all.
  return shared && rows.length < PALETTE_SIZE ? { column, values: rows, other: shared } : { column, values: rows };
}

function parseOther(value: unknown): VectorClasses['other'] | null {
  if (!value || typeof value !== 'object') return null;
  const { colour, count } = value as Record<string, unknown>;
  return typeof count === 'number' && Number.isInteger(count) && count > 0 ? { colour: paletteIndex(colour), count } : null;
}

// The palette as the page has it: twelve colours and the thin edge of a point (the colour of the panels).
export interface VectorColours {
  classes: readonly string[];
  edge: string;
}

export const EDGE_TOKEN = '--panel-bg';

// Reads the palette with `read`, which gives the value of a custom property; `null` where one is missing (the sheet is not there).
export function coloursFrom(read: (token: string) => string): VectorColours | null {
  const classes = Array.from({ length: PALETTE_SIZE }, (_, n) => read(dataClassToken(n)).trim());
  const edge = read(EDGE_TOKEN).trim();
  return classes.some((colour) => colour === '') || edge === '' ? null : { classes, edge };
}

// The palette in force for `element` and what it holds: the theme sets the tokens on `.app`, so the same call after a switch gives the other set.
export function vectorColoursOf(element: Element): VectorColours | null {
  const computed = getComputedStyle(element);
  return coloursFrom((token) => computed.getPropertyValue(token));
}

export const FILL_OPACITY = 0.35;
export const LINE_WIDTH = 1.5;
export const OUTLINE_WIDTH = 1;
export const CIRCLE_RADIUS = 4;
export const EDGE_WIDTH = 1;

type Paint = Record<string, unknown>;

export interface VectorPart {
  // The id of the MapLibre layer.
  id: string;
  type: 'fill' | 'line' | 'circle';
  // Part of an area (fill or outline): a click finds it only where it is (`mapLayers.ts::vectorFeatureAt`).
  area: boolean;
  // The kind of geometry the part draws of a layer of `mixed` geometry; none where the layer has one kind.
  kind?: 'point' | 'line' | 'polygon';
}

// The kinds of geometry of a tile as MapLibre names them, single and multi.
const KIND_TYPES: Record<NonNullable<VectorPart['kind']>, string[]> = {
  point: ['Point', 'MultiPoint'],
  line: ['LineString', 'MultiLineString'],
  polygon: ['Polygon', 'MultiPolygon'],
};

// The MapLibre layers a style draws, bottom to top: a polygon is a fill with its outline over it. The first carries the id of the overlay. A layer
// of `mixed` geometry draws all: areas, their outlines, lines and points, each for its own kind.
export function vectorParts(style: VectorStyle, id: string): VectorPart[] {
  if (style.geometry === 'polygon') return [{ id, type: 'fill', area: true }, { id: `${id}-line`, type: 'line', area: true }];
  if (style.geometry === 'mixed') {
    return [
      { id, type: 'fill', area: true, kind: 'polygon' },
      { id: `${id}-line`, type: 'line', area: true, kind: 'polygon' },
      { id: `${id}-lines`, type: 'line', area: false, kind: 'line' },
      { id: `${id}-points`, type: 'circle', area: false, kind: 'point' },
    ];
  }
  return [{ id, type: style.geometry === 'line' ? 'line' : 'circle', area: false }];
}

// The filter of a part of a layer of `mixed` geometry: only the features of its kind.
export function kindFilter(kind: NonNullable<VectorPart['kind']>): unknown {
  return ['in', ['geometry-type'], ['literal', KIND_TYPES[kind]]];
}

// The colour of the layer: one colour, or the class colours by the value of the column with the colour of the layer as the fallback.
export function colourExpression(style: VectorStyle, colours: VectorColours): unknown {
  // A value beyond the eleven largest types of a block takes their shared colour (A24b F16).
  const fallback = colours.classes[paletteIndex(style.classes?.other?.colour ?? style.colour)];
  if (!style.classes) return fallback;
  const branches = style.classes.values.flatMap((row) => [row.value, colours.classes[paletteIndex(row.colour)]]);
  // The value is read as text, so that a number in the tiles meets the value the style writes.
  return ['match', ['to-string', ['get', style.classes.column]], ...branches, fallback];
}

// The colour properties of each part, for drawing and for the next theme.
export function colourPaint(style: VectorStyle, id: string, colours: VectorColours): { id: string; paint: Paint }[] {
  const colour = colourExpression(style, colours);
  return vectorParts(style, id).map((part) => {
    if (part.type === 'fill') return { id: part.id, paint: { 'fill-color': colour } };
    if (part.type === 'circle') return { id: part.id, paint: { 'circle-color': colour, 'circle-stroke-color': colours.edge } };
    return { id: part.id, paint: { 'line-color': colour } };
  });
}

// The opacity properties of each part for the opacity of the layer: the fill is a fraction of it.
export function opacityPaint(style: VectorStyle, id: string, opacity: number): { id: string; paint: Paint }[] {
  return vectorParts(style, id).map((part) => {
    if (part.type === 'fill') return { id: part.id, paint: { 'fill-opacity': FILL_OPACITY * opacity } };
    if (part.type === 'circle') return { id: part.id, paint: { 'circle-opacity': opacity, 'circle-stroke-opacity': opacity } };
    return { id: part.id, paint: { 'line-opacity': opacity } };
  });
}

const SIZE_PAINT: Record<VectorPart['type'], Paint> = {
  fill: {},
  line: {},
  circle: { 'circle-radius': CIRCLE_RADIUS, 'circle-stroke-width': EDGE_WIDTH },
};

// The layers to add to the map for one overlay, bottom to top.
export function vectorLayerSpecs(style: VectorStyle, id: string, source: string, colours: VectorColours, opacity: number): Record<string, unknown>[] {
  const colour = colourPaint(style, id, colours);
  const alpha = opacityPaint(style, id, opacity);
  return vectorParts(style, id).map((part, n) => ({
    id: part.id,
    type: part.type,
    source,
    'source-layer': style.layer,
    ...(part.kind ? { filter: kindFilter(part.kind) } : {}),
    layout: part.type === 'line' ? { 'line-join': 'round' } : {},
    paint: {
      ...SIZE_PAINT[part.type],
      ...(part.type === 'line' ? { 'line-width': part.area ? OUTLINE_WIDTH : LINE_WIDTH } : {}),
      ...colour[n].paint,
      ...alpha[n].paint,
    },
  }));
}
