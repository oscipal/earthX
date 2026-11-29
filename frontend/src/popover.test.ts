// @vitest-environment jsdom
//
// The dropdowns' placement (Otto, 30.09.2026): below the anchor when it fits,
// above when there is more room there, never outside the window.

import { describe, expect, it } from 'vitest';

import { focusFirstItem, placePopover } from './popover';

const WINDOW = { width: 1000, height: 800 };
const anchorAt = (top: number, left = 100, width = 300) => ({ top, bottom: top + 30, left, width });

describe('placePopover', () => {
  it('opens below the anchor when the content fits there', () => {
    const p = placePopover(anchorAt(100), 200, WINDOW);
    expect(p).toMatchObject({ above: false, top: 134, left: 100, width: 300 });
    expect(p.maxHeight).toBe(800 - 130 - 4 - 8);
  });

  it('opens above when it does not fit below and there is more room above', () => {
    const p = placePopover(anchorAt(700), 200, WINDOW);
    expect(p.above).toBe(true);
    expect(p.top).toBe(700 - 4 - 200);
    expect(p.top + 200).toBeLessThanOrEqual(700);
  });

  it('stays below, scrolling, when there is more room below than above', () => {
    const p = placePopover(anchorAt(300), 900, WINDOW);
    expect(p.above).toBe(false);
    expect(p.maxHeight).toBe(800 - 330 - 4 - 8);
    expect(p.top + p.maxHeight).toBeLessThanOrEqual(800 - 8);
  });

  it('above, a too tall content is capped to the room there and stays inside the window', () => {
    const p = placePopover(anchorAt(700), 2000, WINDOW);
    expect(p.above).toBe(true);
    expect(p.top).toBe(8);
    expect(p.maxHeight).toBe(700 - 4 - 8);
  });

  it('never runs past the left or right edge, nor wider than the window', () => {
    expect(placePopover(anchorAt(100, 900, 300), 100, WINDOW).left).toBe(1000 - 8 - 300);
    expect(placePopover(anchorAt(100, -50, 300), 100, WINDOW).left).toBe(8);
    expect(placePopover(anchorAt(100, 0, 2000), 100, WINDOW).width).toBe(1000 - 16);
  });

  // UI-12: the calendar of a date field is wider than its field, but never wider than the window.
  it('takes a least width beside a narrow anchor, inside the window', () => {
    expect(placePopover(anchorAt(100, 100, 150), 100, WINDOW, 264).width).toBe(264);
    expect(placePopover(anchorAt(100, 900, 150), 100, WINDOW, 264).left).toBe(1000 - 8 - 264);
    expect(placePopover(anchorAt(100, 0, 150), 100, { width: 200, height: 800 }, 264).width).toBe(200 - 16);
  });

  // UI-12: the calendar of a date field never scrolls. At 1280 x 360 the field has 119 px below it and 189 above, the month needs 210.
  describe('keepWhole', () => {
    const LOW = { width: 1280, height: 360 };
    const field = { top: 201, bottom: 229, left: 64, width: 138 };

    it('without it, the content that fits neither side is cut, as before', () => {
      const p = placePopover(field, 210, LOW, 264);
      expect(p).toMatchObject({ above: true, top: 8, maxHeight: 189 });
    });

    it('moves beside the anchor, whole and inside the window, where neither side has room', () => {
      const p = placePopover(field, 210, LOW, 264, true);
      expect(p).toMatchObject({ above: false, left: 64 + 138 + 4, width: 264, maxHeight: 210 });
      expect(p.top).toBe(142);
      expect(p.top + 210).toBeLessThanOrEqual(360 - 8);
      expect(p.left + p.width).toBeLessThanOrEqual(1280 - 8);
    });

    it('takes the left side when the right one is too narrow', () => {
      const p = placePopover({ ...field, left: 1000, width: 138 }, 210, LOW, 264, true);
      expect(p.left).toBe(1000 - 4 - 264);
      expect(p.left + p.width).toBeLessThanOrEqual(1000);
    });

    it('lies over the anchor, whole, where there is no room beside it either', () => {
      const narrow = { width: 360, height: 300 };
      const p = placePopover({ top: 150, bottom: 178, left: 20, width: 140 }, 240, narrow, 264, true);
      expect(p.left).toBe(20);
      expect(p.top).toBe(8); // more room above the anchor (138) than below (110)
      expect(p.maxHeight).toBe(240);
    });

    it('changes nothing where the content fits a side', () => {
      expect(placePopover(anchorAt(100), 200, WINDOW, 0, true)).toEqual(placePopover(anchorAt(100), 200, WINDOW));
      expect(placePopover(anchorAt(700), 200, WINDOW, 0, true)).toEqual(placePopover(anchorAt(700), 200, WINDOW));
    });

    it('still scrolls a content that does not fit the window at all', () => {
      expect(placePopover(anchorAt(300), 900, WINDOW, 0, true)).toEqual(placePopover(anchorAt(300), 900, WINDOW));
    });
  });

  it('a window too small for anything gives no negative height', () => {
    expect(placePopover(anchorAt(0), 100, { width: 200, height: 20 }).maxHeight).toBe(0);
  });
});

describe('focusFirstItem', () => {
  it('focuses the chosen entry, else the first; nothing to focus is no error', () => {
    const root = document.createElement('div');
    root.innerHTML = '<button role="option">a</button><button role="option" aria-selected="true">b</button>';
    document.body.append(root);
    focusFirstItem(root);
    expect(document.activeElement?.textContent).toBe('b');
    root.innerHTML = '<button role="option">a</button><button role="option">b</button>';
    focusFirstItem(root);
    expect(document.activeElement?.textContent).toBe('a');
    expect(() => focusFirstItem(null)).not.toThrow();
    root.remove();
  });
});
