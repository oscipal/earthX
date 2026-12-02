import { useEffect, useLayoutEffect, useRef, useState } from 'react';

import { rowsThatFit } from '../datasetPages';
import { NO_LEGEND_MARK, WMS_MARK } from '../mapImage';
import { MAP_IMAGES_TITLE, type MapImageHit, NO_PERIOD_TIP, ORDER_HEAD, ORDER_TIP, pageOfHits, START_ROWS } from '../mapImageHits';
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
        data-tip="Select this WMS"
        onClick={(e) => e.stopPropagation()}
        onChange={() => toggle(hit.id)}
        aria-label={`Select ${hit.title}`}
      />
      <div className="map-image-meta">
        <div className="map-image-line">
          <span className="map-image-title" data-tip={hit.title} data-tip-cut="">
            {hit.title}
          </span>
          <Badge>{WMS_MARK}</Badge>
          {!hit.legend && <Badge>{NO_LEGEND_MARK}</Badge>}
        </div>
        <span className="map-image-sub" data-tip={hit.period ? undefined : NO_PERIOD_TIP}>
          {meta || '\u00a0'}
        </span>
      </div>
      {hit.source && (
        // A click on the link opens the source and leaves the choice of the row as it is.
        <a
          className="btn map-image-source"
          href={hit.source}
          target="_blank"
          rel="noopener noreferrer"
          data-tip-level="advanced"
          data-tip="Open at the source"
          onClick={(e) => e.stopPropagation()}
        >
          Source
        </a>
      )}
    </li>
  );
}

// The section "WMS" of "Search results" (A12b, plan §5.2, A12e): the WMS in the AOI, a page of rows at a time. The list never scrolls
// (Leitfaden §9): the page holds as many rows as the room under the head, and the next batch is asked for when a page lies past what is loaded.
export default function MapImagesList() {
  const state = useAppStore((s) => s.mapImages);
  const loadMore = useAppStore((s) => s.loadMoreMapImages);
  const retry = useAppStore((s) => s.retryMapImages);
  const setFirst = useAppStore((s) => s.setMapImagesFirst);
  const listRef = useRef<HTMLUListElement>(null);
  const [rows, setRows] = useState(START_ROWS);
  const listed = state.phase === 'ready' && state.hits.length > 0;

  useLayoutEffect(() => {
    const list = listRef.current;
    if (!list || typeof ResizeObserver === 'undefined') return undefined;
    const measure = () => {
      // The height of a row is measured on a row: a page without one (past what is loaded) keeps the size it has.
      const first = list.querySelector<HTMLElement>('.map-image-row');
      if (!first) return;
      const style = getComputedStyle(list);
      const gap = Number.parseFloat(style.rowGap) || 0;
      const step = first.offsetHeight + gap;
      // The list is as tall as the room it has, whatever it holds, less its own padding; the rows that room holds (one row has no gap after it).
      const room = list.clientHeight - (Number.parseFloat(style.paddingTop) || 0) - (Number.parseFloat(style.paddingBottom) || 0);
      setRows(rowsThatFit(0, room + gap, step));
    };
    const observer = new ResizeObserver(measure);
    observer.observe(list);
    return () => observer.disconnect();
  }, [listed]);

  // The page is that of the row at the top, so a change of the size of a page, or the section coming back, keeps the row where it was.
  const view = pageOfHits(state.hits, Math.floor(state.first / rows), rows, state.next !== null, state.matched);
  useEffect(() => {
    if (view.needsMore && !state.loadingMore && !state.loadError) void loadMore();
  }, [view.needsMore, state.loadingMore, state.loadError, loadMore]);

  const head = state.order ? ORDER_HEAD[state.order] : MAP_IMAGES_TITLE;
  const stuck = view.needsMore && state.loadError !== null;
  return (
    <>
      <div className="results-list-head map-image-head">
        <div className="eyebrow results-list-eyebrow">
          {head}
          {state.order && <Tip text={ORDER_TIP[state.order]} />}
        </div>
        {listed && <Pager label="Pages of WMS" className="map-image-pages" page={view.page} pages={view.pages} onPage={(page) => setFirst(page * rows)} />}
      </div>
      {state.phase === 'error' || stuck ? (
        <div className="map-image-state">
          <p className="error" role="alert">
            {state.phase === 'error' ? state.error : state.loadError}
          </p>
          <button type="button" className="btn" disabled={state.loadingMore} onClick={() => void (state.phase === 'error' ? retry() : loadMore())}>
            {state.loadingMore ? 'Loading…' : 'Retry'}
          </button>
        </div>
      ) : state.hits.length === 0 ? (
        <p className="hint map-image-state">No WMS in the AOI — draw a larger AOI or change the dates.</p>
      ) : (
        <ul ref={listRef} className="map-image-list" aria-label={MAP_IMAGES_TITLE}>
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
