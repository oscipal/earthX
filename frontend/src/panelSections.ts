// Which sections of "Search and area" stay open (UI-13, Otto 09.12.2026, F8 = 1): the panel never scrolls. A section the
// user closed stays closed; where the open ones do not fit, they close from the bottom up, and the one the user opened
// last closes last. The last one left open stays open even where it does not fit: something has to show. Those named in
// `foldLast` close after the others not opened by hand, the first named last (Otto, 09.12.2026, #548 question 1 = 2: in a
// low window "Area of interest" stays open, not "Scene name").

export interface SectionSize {
  id: string;
  // The height of the head, which is always there.
  head: number;
  // The least height of the body when open (the datasets with one row of tiles).
  body: number;
}

export function sectionsThatFit(
  sizes: readonly SectionSize[],
  room: number,
  openedLast: readonly string[],
  closedByUser: ReadonlySet<string>,
  foldLast: readonly string[] = [],
): Set<string> {
  const lastRank = (id: string) => {
    const index = foldLast.indexOf(id);
    return index < 0 ? 0 : foldLast.length - index;
  };
  const open = new Set(sizes.filter((s) => !closedByUser.has(s.id)).map((s) => s.id));
  const needed = () => sizes.reduce((sum, s) => sum + s.head + (open.has(s.id) ? s.body : 0), 0);
  // First to close: never opened by hand, from the bottom, those in `foldLast` after the rest; then those opened by hand, the
  // earliest first.
  const order = sizes
    .map((s, position) => ({ id: s.id, position, opened: openedLast.indexOf(s.id) }))
    .filter((s) => open.has(s.id))
    .sort((a, b) => a.opened - b.opened || lastRank(a.id) - lastRank(b.id) || b.position - a.position);
  for (const { id } of order.slice(0, -1)) {
    if (needed() <= room) break;
    open.delete(id);
  }
  return open;
}
