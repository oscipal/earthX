// Placement and keyboard helpers of the viewer's dropdowns (`components/Popover.tsx`).

const MARGIN = 8;
const GAP = 4;

export interface Placement {
  top: number;
  left: number;
  width: number;
  maxHeight: number;
  above: boolean;
}

// Where the dropdown goes for an anchor at `anchor` in a window of `viewport`:
// below it if the content fits there or there is at least as much room as above,
// otherwise above; never wider than the window, and scrolling rather than
// running past its edge.
//
// `keepWhole` (the calendar of a date field, UI-12: it never scrolls): where neither side of the anchor has room for the whole content,
// but the window has, the dropdown moves beside the anchor, or over it where there is no room beside, instead of being cut.
export function placePopover(
  anchor: { top: number; bottom: number; left: number; width: number },
  contentHeight: number,
  viewport: { width: number; height: number },
  minWidth = 0,
  keepWhole = false,
): Placement {
  const below = viewport.height - anchor.bottom - GAP - MARGIN;
  const aboveRoom = anchor.top - GAP - MARGIN;
  const width = Math.min(Math.max(anchor.width, minWidth), viewport.width - 2 * MARGIN);
  const left = Math.min(Math.max(MARGIN, anchor.left), viewport.width - MARGIN - width);
  if (keepWhole && contentHeight > Math.max(below, aboveRoom) && contentHeight <= viewport.height - 2 * MARGIN) {
    const lowest = viewport.height - MARGIN - contentHeight;
    const right = anchor.left + anchor.width + GAP;
    const beside =
      right + width <= viewport.width - MARGIN ? right : anchor.left - GAP - width >= MARGIN ? anchor.left - GAP - width : null;
    const top = beside === null ? (aboveRoom > below ? MARGIN : lowest) : Math.min(Math.max(MARGIN, anchor.top), lowest);
    return { top, left: beside ?? left, width, maxHeight: contentHeight, above: false };
  }
  const above = contentHeight > below && aboveRoom > below;
  const maxHeight = Math.max(0, above ? aboveRoom : below);
  const height = Math.min(contentHeight, maxHeight);
  return { top: above ? anchor.top - GAP - height : anchor.bottom + GAP, left, width, maxHeight, above };
}

const ITEMS = '[role="option"], [role^="menuitem"], button:not(:disabled), a[href]';

export function popoverItems(root: HTMLElement | null): HTMLElement[] {
  return root ? ([...root.querySelectorAll(ITEMS)] as HTMLElement[]) : [];
}

// Focus the chosen entry of an open dropdown, else its first one. The close "x" of a pop-up is no entry to start with: the
// focus goes to the first thing to work with, and the "x" stays one Tab away (NM4-65).
export function focusFirstItem(root: HTMLElement | null): void {
  const all = popoverItems(root);
  const chosen = all.find((el) => el.getAttribute('aria-selected') === 'true' || el.getAttribute('aria-checked') === 'true');
  (chosen ?? all.find((el) => !el.classList.contains('close-x')) ?? all[0])?.focus();
}
