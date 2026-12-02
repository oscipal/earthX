import { useEffect, useLayoutEffect, useRef, useState } from 'react';

import { rowsThatFit } from '../datasetPages';
import { MAP_IMAGE_MARK } from '../mapImage';
import { type MapImageHit, NO_PERIOD_TIP, ORDER_HEAD, ORDER_TIP, pageOfHits, START_ROWS } from '../mapImageHits';
import { useAppStore } from '../store';
import Badge from './Badge';
import ClearResults from './ClearResults';
import Pager from './Pager';
import Tip from './Tip';

function Row({ hit }: { hit: MapImageHit }) {
  const selected = useAppStore((s) => s.selectedMapImageIds.includes(hit.id));
  const toggle = useAppStore((s) => s.toggleMapImageSelected);
  // The meta line: the publisher, then the time extent; an entry without one has the reason in the tooltip of the line.
  const meta = [hit.publisher, hit.period].filter(Boolean).join(' · ');
  return (
    <li className={`map-image-row${selected ? ' selected' : ''}`} onClick={() => toggle(hit.id)}>
      <input
        type="checkbox"
        checked={selected}
        data-tip-level="advanced"
        data-tip="Select this map image"
        onClick={(e) => e.stopPropagation()}
        onChange={() => toggle(hit.id)}
        aria-label={`Select ${hit.title}`}
      />
      <div className="map-image-meta">
        <div className="map-image-line">
          <span className="map-image-title" data-tip={hit.title} data-tip-cut="">
            {hit.title}
          </span>
          <Badge>{MAP_IMAGE_MARK}</Badge>
        </div>
        <span className="map-image-sub" data-tip-level="advanced" data-tip={hit.period ? undefined : NO_PERIOD_TIP}>
          {meta || '\u00a0'}
        </span>
      </div>
    </li>
  );
}

// The section "Map images" of "Search results" (A12b, plan §5.2): the map images in the AOI, a page of rows at a time. The list never scrolls
// (Leitfaden §9): the page holds as many rows as the room under the head, and the next batch is asked for when a page lies past what is loaded.
export default function MapImagesList() {
  const state = useAppStore((s) => s.mapImages);
  const loadMore = useAppStore((s) => s.loadMoreMapImages);
  const retry = useAppStore((s) => s.retryMapImages);
  const setPage = useAppStore((s) => s.setMapImagesPage);
  const listRef = useRef<HTMLUListElement>(null);
  const [rows, setRows] = useState(START_ROWS);
  // The row at the top of the page stays on the page when its size changes.
  const seen = useRef({ rows, page: state.page });
  seen.current.page = state.page;

  useLayoutEffect(() => {
    const list = listRef.current;
    if (!list || typeof ResizeObserver === 'undefined') return;
    const measure = () => {
      const first = list.firstElementChild as HTMLElement | null;
      const style = getComputedStyle(list);
      const gap = Number.parseFloat(style.rowGap) || 0;
      const step = (first?.offsetHeight ?? 0) + gap;
      // The list is as tall as the room it has, whatever it holds, less its own padding; the rows that room holds (one row has no gap after it).
      const room = list.clientHeight - (Number.parseFloat(style.paddingTop) || 0) - (Number.parseFloat(style.paddingBottom) || 0);
      const next = rowsThatFit(0, room + gap, step);
      if (next === seen.current.rows) return;
      setPage(Math.floor((seen.current.page * seen.current.rows) / next));
      seen.current.rows = next;
      setRows(next);
    };
    const observer = new ResizeObserver(measure);
    observer.observe(list);
    return () => observer.disconnect();
  });

  const view = pageOfHits(state.hits, state.page, rows, state.next !== null, state.matched);
  useEffect(() => {
    if (view.needsMore && !state.loadingMore) void loadMore();
  }, [view.needsMore, state.loadingMore, loadMore]);

  const head = state.order ? ORDER_HEAD[state.order] : 'Map images';
  return (
    <>
      <div className="results-list-head map-image-head">
        <div className="eyebrow results-list-eyebrow">
          {head}
          {state.order && <Tip text={ORDER_TIP[state.order]} />}
        </div>
        {state.phase === 'ready' && state.hits.length > 0 && (
          <Pager label="Pages of map images" className="map-image-pages" page={view.page} pages={view.pages} onPage={setPage} />
        )}
      </div>
      {state.phase === 'error' ? (
        <div className="map-image-state">
          <p className="error" role="alert">
            {state.error}
          </p>
          <button type="button" className="btn" onClick={() => void retry()}>
            Retry
          </button>
        </div>
      ) : state.hits.length === 0 ? (
        <p className="hint map-image-state">No map images in the AOI — draw a larger AOI or change the dates.</p>
      ) : (
        <ul ref={listRef} className="map-image-list" aria-label="Map images">
          {view.rows.length === 0 && state.loadingMore && <li className="hint">Loading…</li>}
          {view.rows.map((hit) => (
            <Row key={hit.id} hit={hit} />
          ))}
        </ul>
      )}
      <ClearResults />
    </>
  );
}
