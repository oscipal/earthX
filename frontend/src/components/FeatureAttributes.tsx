// The content of the settings bar after a click on the map: the attributes of a feature of a vector layer (A4, F5) or what the source of a map image
// said for the place (A13b). The head has the name of the layer, the section "Attributes" the properties as name and value, a page of rows at a time.
// The bar never scrolls: a page has 12 rows, fewer where the window is too low for them. The values are the source's own words, shown as text, never
// as markup. A map image can answer with no rows too: nothing at the place, no answer, a busy source, a WMS that is gone (A13 §7.2).

import { useEffect, useLayoutEffect, useRef, useState } from 'react';

import { ATTRIBUTE_PAGE_SIZE, headedPage, featureLines, type AttributeLine } from '../featureAttributes';
import { layerShownName } from '../layerName';
import { useAppStore, type ImageHit } from '../store';
import { InspectorHead, InspectorSection } from './InspectorParts';
import { RetryIcon } from './icons';
import Pager from './Pager';

export const NO_FEATURES = 'No features at this point — click on something the image shows';
export const NO_ATTRIBUTES = 'The source gave no attributes';
export const NOT_LOADED = 'Attributes could not be loaded';
export const WMS_GONE = 'This WMS is no longer available';
export const SOURCE_BUSY = 'The source is busy — try again in a moment';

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

// The head, the section and its pages. `hit` is whatever the lines belong to: a new one starts at the first page. `state`, where there are no lines, stands
// in the place of the list.
function AttributesBar({ title, onClose, lines, hit, state }: { title: string; onClose: () => void; lines: readonly AttributeLine[]; hit: unknown; state?: React.ReactNode }) {
  const [at, setAt] = useState<{ hit: unknown; page: number }>({ hit, page: 0 });
  const listRef = useRef<HTMLUListElement>(null);
  const windowSize = useWindowSize();
  const size = useFittingRows(listRef, `${windowSize}|${lines.length}|${title}`);
  const page = headedPage(lines, at.hit === hit ? at.page : 0, size);
  return (
    <div className="viewer-controls feature-attributes">
      <InspectorHead title={title} onClose={onClose} />
      <div className="insp-body">
        <InspectorSection
          title="Attributes"
          extra={state ? undefined : <Pager label="Pages of attributes" className="attr-pages" page={page.page} pages={page.pages} onPage={(next) => setAt({ hit, page: next })} />}
        >
          {state ?? (
            <ul className="attr-rows" ref={listRef}>
              {page.rows.map((row, n) =>
                row.head ? (
                  <li key={`${page.page}-${n}`} className="attr-head">
                    <span className="attr-title" data-tip={row.name} data-tip-cut="">
                      {row.name}
                    </span>
                  </li>
                ) : (
                  <li key={`${page.page}-${n}`}>
                    <span className="attr-name" data-tip={row.name} data-tip-cut="">
                      {row.name}
                    </span>
                    <span className="attr-value" data-tip={row.value || undefined} data-tip-cut="">
                      {row.value}
                    </span>
                  </li>
                ),
              )}
            </ul>
          )}
        </InspectorSection>
      </div>
    </div>
  );
}

function VectorAttributes() {
  const hit = useAppStore((s) => s.featureHit);
  const layer = useAppStore((s) => s.layers.find((l) => l.id === s.featureHit?.layerId));
  const choose = useAppStore((s) => s.setFeatureHit);
  if (!hit || !layer) return null;
  return <AttributesBar title={layerShownName(layer)} onClose={() => choose(null)} lines={hit.rows} hit={hit} />;
}

// "Retry" asks the source for the same place again. Where the source said it is busy, it is locked until the time it named has passed, and says why.
function RetryButton({ retryAt }: { retryAt: number | null }) {
  const retry = useAppStore((s) => s.retryImageInfo);
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (retryAt === null || retryAt <= Date.now()) return undefined;
    const timer = window.setTimeout(() => setNow(Date.now()), retryAt - Date.now() + 1);
    return () => window.clearTimeout(timer);
  }, [retryAt]);
  const locked = retryAt !== null && retryAt > now;
  return (
    <button
      type="button"
      className="btn"
      aria-disabled={locked || undefined}
      data-tip={locked ? SOURCE_BUSY : undefined}
      onClick={() => {
        if (!locked) retry();
      }}
    >
      <RetryIcon lead />
      Retry
    </button>
  );
}

function imageState(hit: ImageHit): React.ReactNode {
  switch (hit.answer.kind) {
    case 'empty':
      return <p className="hint attr-state">{NO_FEATURES}</p>;
    case 'gone':
      return (
        <p className="error attr-state" role="alert">
          {WMS_GONE}
        </p>
      );
    case 'busy':
    case 'refused':
    case 'unavailable':
      return (
        <div className="attr-state">
          <p className="error" role="alert">
            {hit.answer.kind === 'unavailable' ? NOT_LOADED : NO_ATTRIBUTES}
          </p>
          <RetryButton retryAt={hit.retryAt} />
        </div>
      );
    default:
      return undefined;
  }
}

function ImageAttributes() {
  const hit = useAppStore((s) => s.imageHit);
  const close = useAppStore((s) => s.closeImageHit);
  if (!hit) return null;
  const lines = hit.answer.kind === 'features' ? featureLines(hit.answer.features) : [];
  return <AttributesBar title={hit.name} onClose={close} lines={lines} hit={hit} state={imageState(hit)} />;
}

export default function FeatureAttributes() {
  const ofVector = useAppStore((s) => !!s.featureHit && s.layers.some((l) => l.id === s.featureHit?.layerId));
  return ofVector ? <VectorAttributes /> : <ImageAttributes />;
}
