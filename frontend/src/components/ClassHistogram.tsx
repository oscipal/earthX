// The histogram of a band of classes (M5-60, Otto F9 = 1): what the statistics count, each bar in the colour of its class, and no sliders,
// since a layer of classes has no range. From the same measure as the histogram of any band.
//
// Under it the share of each class in the AOI (M5-16), where the measure counted each value: colour, name, percent and km², largest
// first; one pixel (a point AOI) is its class alone. The settings bar never scrolls: where the rows do not fit, the last one holds the
// rest as "Other", whose classes stand in its tooltip.

import { useEffect, useLayoutEffect, useRef, useState } from 'react';

import type { BandClass } from '../bandClasses';
import { areaText, classSharesOf, otherOf, shareText, type ClassShare } from '../classShares';
import type { Histogram } from '../histogram';
import { classColours } from '../histogramColours';
import { HistogramBars } from './RangeHistogram';

// How many rows fit without the body of the bar scrolling: all at first, fewer while it overflows, down to one. Where giving up rows cannot
// end the overflow (the narrow sheet, whose body scrolls without them too) they all stay. A change of the window or of the rows starts
// again with all.
function useFittingRows(ref: { current: HTMLElement | null }, total: number, rows: string): number {
  const [size, setSize] = useState(() => `${window.innerWidth}x${window.innerHeight}`);
  useEffect(() => {
    const resize = () => setSize(`${window.innerWidth}x${window.innerHeight}`);
    window.addEventListener('resize', resize);
    return () => window.removeEventListener('resize', resize);
  }, []);
  const signature = `${size}|${rows}`;
  const [state, setState] = useState({ signature, shown: total });
  const shown = state.signature === signature ? Math.min(state.shown, total) : total;
  useLayoutEffect(() => {
    const list = ref.current;
    const body = list?.closest<HTMLElement>('.insp-body');
    const over = body ? body.scrollHeight - body.clientHeight : 0;
    if (!list || shown <= 1 || over <= 1) return;
    const row = list.getBoundingClientRect().height / shown;
    const next = row > 0 ? shown - Math.ceil(over / row) : shown - 1;
    if (next >= 1) setState({ signature, shown: next });
  }, [ref, shown, signature]);
  return shown;
}

// One row of four cells in the grid of the list; the tooltip of "Other" is on its name.
function ShareRow({ row, tip, pixel = false }: { row: ClassShare; tip?: string; pixel?: boolean }) {
  return (
    <li>
      {row.colour ? <span className="class-swatch" style={{ background: row.colour }} aria-hidden="true" /> : <span className="share-blank" aria-hidden="true" />}
      {tip ? (
        <span className="share-name" data-tip={tip}>
          {row.name}
        </span>
      ) : (
        <span className="share-name" data-tip-cut="" data-tip={row.name}>
          {row.name}
        </span>
      )}
      {pixel ? (
        <span className="share-value">{row.value}</span>
      ) : (
        <span className="share-percent">{shareText(row.percent)}</span>
      )}
      <span className="share-area">{!pixel && row.km2 !== null ? areaText(row.km2) : ''}</span>
    </li>
  );
}

function Shares({ rows }: { rows: ClassShare[] }) {
  const ref = useRef<HTMLUListElement>(null);
  const shown = useFittingRows(ref, rows.length, rows.map((row) => `${row.value}:${row.count}`).join());
  const cut = shown < rows.length;
  const kept = cut ? rows.slice(0, Math.max(0, shown - 1)) : rows;
  const rest = cut ? rows.slice(kept.length) : [];
  return (
    <ul ref={ref} className="class-shares" aria-label="Classes in the AOI">
      {kept.map((row) => (
        <ShareRow key={row.value} row={row} />
      ))}
      {rest.length > 0 && <ShareRow row={otherOf(rest)} tip={rest.map((row) => `${row.name} ${shareText(row.percent)}`).join('\n')} />}
    </ul>
  );
}

export default function ClassHistogram({ histogram, classes }: { histogram: Histogram; classes: readonly BandClass[] }) {
  const track: [number, number] = [histogram.edges[0], histogram.edges[histogram.edges.length - 1]];
  const shares = classSharesOf(histogram.values, classes);
  return (
    <div className="range-hists">
      <div className="range-hist class-hist">
        <HistogramBars histogram={histogram} track={track} colours={classColours(histogram, classes)} inside={() => true} />
      </div>
      {shares?.kind === 'shares' && <Shares rows={shares.rows} />}
      {shares?.kind === 'pixel' && (
        <ul className="class-shares" aria-label="Class of the pixel">
          <ShareRow row={shares.row} pixel />
        </ul>
      )}
    </div>
  );
}
