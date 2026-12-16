// The line of the AOI (UI-13 point 10, Otto 09.12.2026, F11 = 1): a cyan core of 2 px over a dark edge of 4 px, both solid,
// so that every background holds 3:1 (WCAG 1.4.11) against the core or the edge. The same line outlines a WMS shown whole (K5,
// A12 F6) and the shape while it is drawn. The colours are `--accent` and `--map-bg` of the dark theme in `tokens.css`
// (`aoiLine.test.ts` holds them equal); the map takes no CSS variable, so they stand here once.

type Hex = `#${string}`;

export const AOI_CORE: Hex = '#19e0ff';
export const AOI_EDGE: Hex = '#04070a';
export const AOI_CORE_WIDTH = 2;
export const AOI_EDGE_WIDTH = 4;
export const AOI_FILL_OPACITY = 0.06;

export const AOI_EDGE_PAINT = { 'line-color': AOI_EDGE, 'line-width': AOI_EDGE_WIDTH };
export const AOI_CORE_PAINT = { 'line-color': AOI_CORE, 'line-width': AOI_CORE_WIDTH };
// Round joins, so that the edge closes round the corners of the core.
export const AOI_LINE_LAYOUT = { 'line-join': 'round', 'line-cap': 'round' } as const;

// The relative luminance of a colour `#rrggbb` (WCAG 2.2).
export function luminance(hex: string): number {
  const channel = (at: number) => {
    const c = parseInt(hex.slice(at, at + 2), 16) / 255;
    return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  };
  return 0.2126 * channel(1) + 0.7152 * channel(3) + 0.0722 * channel(5);
}

// The contrast ratio of two colours, 1 to 21.
export function contrast(a: string, b: string): number {
  const [light, dark] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (light + 0.05) / (dark + 0.05);
}

// The same line while the shape is drawn (terra-draw: one line, no edge; the point and the closing point with the edge).
export const DRAW_POINT_STYLES = { pointColor: AOI_CORE, pointWidth: 5, pointOutlineColor: AOI_EDGE, pointOutlineWidth: AOI_EDGE_WIDTH - AOI_CORE_WIDTH };
export const DRAW_AREA_STYLES = { fillColor: AOI_CORE, fillOpacity: AOI_FILL_OPACITY, outlineColor: AOI_CORE, outlineWidth: AOI_CORE_WIDTH };
export const DRAW_POLYGON_STYLES = {
  ...DRAW_AREA_STYLES,
  closingPointColor: AOI_CORE,
  closingPointWidth: 4,
  closingPointOutlineColor: AOI_EDGE,
  closingPointOutlineWidth: AOI_EDGE_WIDTH - AOI_CORE_WIDTH,
};
