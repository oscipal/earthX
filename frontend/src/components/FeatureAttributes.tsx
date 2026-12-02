// The content of the settings bar after a click on a feature of a vector layer (A4, F5): the head with the name of the layer, and the section
// "Attributes" with the properties of the feature as name and value, a page of rows at a time. The bar never scrolls: a page has 12 rows, fewer
// where the window is too low for them. The values are the source's own words and are shown as text, never as markup.

import { useLayoutEffect, useRef, useState } from 'react';

import { ATTRIBUTE_PAGE_SIZE, attributePage } from '../featureAttributes';
import { layerShownName } from '../layerName';
import { useAppStore } from '../store';
import { InspectorHead, InspectorSection } from './InspectorParts';
import Pager from './Pager';

// The rows a page has: all 12 at first, one fewer while the body of the bar overflows, down to one. A new feature or a change of the window starts
// again with all.
function useFittingRows(ref: { current: HTMLElement | null }, signature: string): number {
  const [state, setState] = useState({ signature, rows: ATTRIBUTE_PAGE_SIZE });
  const rows = state.signature === signature ? state.rows : ATTRIBUTE_PAGE_SIZE;
  useLayoutEffect(() => {
    const body = ref.current?.closest('.insp-body');
    if (!body || rows <= 1 || body.scrollHeight <= body.clientHeight + 1) return;
    setState({ signature, rows: rows - 1 });
  }, [ref, rows, signature]);
  return rows;
}

function useWindowSize(): string {
  const [size, setSize] = useState(() => `${window.innerWidth}x${window.innerHeight}`);
  useLayoutEffect(() => {
    const resize = () => setSize(`${window.innerWidth}x${window.innerHeight}`);
    window.addEventListener('resize', resize);
    return () => window.removeEventListener('resize', resize);
  }, []);
  return size;
}

export default function FeatureAttributes() {
  const hit = useAppStore((s) => s.featureHit);
  const layer = useAppStore((s) => s.layers.find((l) => l.id === s.featureHit?.layerId));
  const choose = useAppStore((s) => s.setFeatureHit);
  const [at, setAt] = useState<{ hit: unknown; page: number }>({ hit, page: 0 });
  const listRef = useRef<HTMLUListElement>(null);
  const windowSize = useWindowSize();
  const size = useFittingRows(listRef, `${windowSize}|${hit ? hit.rows.length : 0}|${layer?.id ?? ''}`);
  if (!hit || !layer) return null;
  const page = attributePage(hit.rows, at.hit === hit ? at.page : 0, size);
  return (
    <div className="viewer-controls feature-attributes">
      <InspectorHead title={layerShownName(layer)} onClose={() => choose(null)} />
      <div className="insp-body">
        <InspectorSection
          title="Attributes"
          extra={<Pager label="Pages of attributes" className="attr-pages" page={page.page} pages={page.pages} onPage={(next) => setAt({ hit, page: next })} />}
        >
          <ul className="attr-rows" ref={listRef}>
            {page.rows.map((row, n) => (
              <li key={`${page.page}-${n}`}>
                <span className="attr-name" data-tip={row.name} data-tip-cut="">
                  {row.name}
                </span>
                <span className="attr-value" data-tip={row.value || undefined} data-tip-cut="">
                  {row.value}
                </span>
              </li>
            ))}
          </ul>
        </InspectorSection>
      </div>
    </div>
  );
}
