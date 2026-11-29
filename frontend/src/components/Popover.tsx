// Every dropdown of the viewer (Otto, 30.09.2026): it lies over what is below it
// instead of pushing it down, stays inside the window — opening upwards when
// there is more room there — closes on a click beside it or a choice in it, not on Escape (Otto, 2.11.2026: Esc closes nothing), and
// is worked with the keyboard (arrow keys, Home/End, Enter, Tab).
//
// Rendered through a portal into `.app`: the panels are moved with `transform`,
// which would make them the containing block of a `position: fixed` child and
// clip it; `.app` carries the theme tokens the dropdown's colours come from.

import { useEffect, useLayoutEffect, useRef, useState, type ReactNode, type RefObject } from 'react';
import { createPortal } from 'react-dom';

import { focusFirstItem, placePopover, popoverItems, type Placement } from '../popover';

export default function Popover({
  anchorRef,
  open,
  onClose,
  className,
  role,
  ariaLabel,
  focusOnOpen = false,
  form = false,
  minWidth = 0,
  keepWhole = false,
  children,
}: {
  anchorRef: RefObject<HTMLElement | null>;
  open: boolean;
  onClose: () => void;
  className: string;
  role?: string;
  ariaLabel?: string;
  // Move the focus into the dropdown when it opens (a button opened it); a text
  // field that opens one keeps the focus until the user presses the down arrow.
  focusOnOpen?: boolean;
  // A pop-up with fields in it (DS-02c): Tab and the arrow keys stay with the fields, a dropdown that opens inside it (its own
  // `Popover`, lying over this one) is no click "beside" it, and Esc does not close it.
  form?: boolean;
  // At least this wide (px), where the anchor is narrower and the window wide enough: the calendar of a date field.
  minWidth?: number;
  // Never scrolls: where neither side of the anchor has room, it moves beside the anchor (`placePopover`): the calendar of a date field.
  keepWhole?: boolean;
  children: ReactNode;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const [placement, setPlacement] = useState<Placement | null>(null);

  useLayoutEffect(() => {
    if (!open) {
      setPlacement(null);
      return;
    }
    let frame = 0;
    const place = () => {
      const anchor = anchorRef.current;
      const content = ref.current;
      if (anchor && content) {
        const rect = anchor.getBoundingClientRect();
        // The panel slid away (a draw tool, the collapse toggle): nothing to hang on.
        if (rect.bottom < 0 || rect.top > window.innerHeight || rect.right < 0 || rect.left > window.innerWidth) {
          onClose();
          return;
        }
        // The border is no part of `scrollHeight`, but of the height the dropdown is given: a dropdown that must not scroll needs it too.
        const height = content.scrollHeight + (keepWhole ? content.offsetHeight - content.clientHeight : 0);
        const next = placePopover(rect, height, { width: window.innerWidth, height: window.innerHeight }, minWidth, keepWhole);
        setPlacement((prev) => (prev && JSON.stringify(prev) === JSON.stringify(next) ? prev : next));
      }
    };
    // The panels scroll and slide and the window resizes: the dropdown follows
    // every frame while it is open.
    const loop = () => {
      place();
      frame = window.requestAnimationFrame(loop);
    };
    place();
    frame = window.requestAnimationFrame(loop);
    return () => window.cancelAnimationFrame(frame);
  }, [open, anchorRef, onClose, minWidth, keepWhole]);

  // Once per opening, as soon as it is placed (a hidden entry takes no focus).
  const focused = useRef(false);
  useEffect(() => {
    if (!open) {
      focused.current = false;
      return;
    }
    if (focusOnOpen && placement && !focused.current) {
      focused.current = true;
      // Not the close "x" (NM4-65): it stays one Tab away.
      if (form) ref.current?.querySelector<HTMLElement>('input:not(:disabled), button:not(:disabled):not(.close-x)')?.focus();
      else focusFirstItem(ref.current);
    }
  }, [open, focusOnOpen, form, placement]);

  useEffect(() => {
    if (!open) return;
    const away = (e: PointerEvent) => {
      const target = e.target as Node;
      if (ref.current?.contains(target) || anchorRef.current?.contains(target)) return;
      if (form && (target as Element).closest?.('.popover')) return;
      onClose();
    };
    document.addEventListener('pointerdown', away);
    return () => document.removeEventListener('pointerdown', away);
  }, [open, onClose, anchorRef, form]);

  if (!open) return null;
  const host = anchorRef.current?.closest('.app') ?? document.body;

  const onKeyDown = (e: React.KeyboardEvent) => {
    if (form) return;
    const all = popoverItems(ref.current);
    const at = all.indexOf(document.activeElement as HTMLElement);
    const go = (index: number) => {
      e.preventDefault();
      all[(index + all.length) % all.length]?.focus();
    };
    if (e.key === 'ArrowDown') go(at + 1);
    else if (e.key === 'ArrowUp') go(at < 0 ? all.length - 1 : at - 1);
    else if (e.key === 'Home') go(0);
    else if (e.key === 'End') go(all.length - 1);
    else if (e.key === 'Tab') onClose();
  };

  return createPortal(
    <div
      ref={ref}
      className={`popover ${className}${placement?.above ? ' above' : ''}`}
      role={role}
      aria-label={ariaLabel}
      onKeyDown={onKeyDown}
      style={{
        position: 'fixed',
        top: placement?.top ?? 0,
        left: placement?.left ?? 0,
        width: placement?.width,
        maxHeight: placement?.maxHeight,
        visibility: placement ? 'visible' : 'hidden',
      }}
    >
      {children}
    </div>,
    host,
  );
}
