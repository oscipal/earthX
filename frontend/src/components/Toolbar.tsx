import type { ReactNode } from 'react';

import { useAppStore } from '../store';
import type { ToolMode } from '../types';
import { MapPinIcon, PentagonIcon, SquareIcon, TrashIcon } from './icons';

const TOOLS: { mode: ToolMode; label: string; hint: string; icon: ReactNode }[] = [
  { mode: 'point', label: 'Point', hint: 'Click the map to drop a point', icon: <MapPinIcon /> },
  { mode: 'rectangle', label: 'Rectangle', hint: 'Click-drag to draw a bounding box', icon: <SquareIcon /> },
  { mode: 'polygon', label: 'Polygon', hint: 'Click to add vertices, double-click to finish', icon: <PentagonIcon /> },
];

export default function Toolbar() {
  const toolMode = useAppStore((s) => s.toolMode);
  const setToolMode = useAppStore((s) => s.setToolMode);

  return (
    <div className="toolbar" role="group" aria-label="Area of interest tools">
      {TOOLS.map((t) => (
        <button
          key={t.mode}
          type="button"
          className="btn tool-btn"
          data-tip-level="advanced" data-tip={t.hint}
          aria-pressed={toolMode === t.mode}
          onClick={() => setToolMode(toolMode === t.mode ? 'none' : t.mode)}
        >
          {t.icon}
          <span>{t.label}</span>
        </button>
      ))}
    </div>
  );
}

// "Clear AOI" stands in the row of "Upload AOI" and "Last AOI" (UI-13, F1 = 1).
export function ClearAoiButton() {
  const setToolMode = useAppStore((s) => s.setToolMode);
  const aoi = useAppStore((s) => s.aoi);
  const clearAoi = useAppStore((s) => s.clearAoi);
  return (
    <button
      type="button"
      className="btn"
      data-tip-level="advanced" data-tip={aoi ? 'Clear the AOI' : 'No AOI to clear'}
      aria-label="Clear AOI"
      disabled={!aoi}
      onClick={() => {
        clearAoi();
        setToolMode('none');
      }}
    >
      <span>
        <TrashIcon size={14} lead />Clear AOI
      </span>
    </button>
  );
}
