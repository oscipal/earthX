// "Download file" of a raster layer of a listed entry (A27, plan `a27-download-gelisteter-raster.md` §6, F7 = 1): "Whole file" (unchanged
// at the publisher, or the copy of EarthX as a ZIP) or "AOI crop", each only where `download.json` offers it, with the line that says
// where the file comes from. A branch of its own beside the dialog of scenes, so that it keeps its own state and the dialog of scenes
// stays as it is; the frame (head, body, actions) is that of the other dialogs.

import { useState } from 'react';

import { NO_PROVIDER_PAGE_TIP, providerPageOf, PROVIDER_DOWNLOAD_TIP, type MapLayer } from '../layers';
import {
  AOI_CROP,
  checkRasterSource,
  cropAbsentNote,
  DRAW_AOI_TO_CROP_FILE,
  fetchRasterCrop,
  firstWay,
  LICENCE_ORIGINAL_ONLY,
  OFFER_FAILED,
  offersSomething,
  originLine,
  RASTER_DIALOG_TITLE,
  rasterCropName,
  rasterFileUrl,
  WHOLE_FILE,
  type RasterFailure,
  type RasterOffer,
  type RasterWay,
} from '../rasterDownload';
import { formatBytes } from '../numberFormat';
import { useAppStore } from '../store';
import CloseButton from './CloseButton';
import StyleFileChoice from './StyleFileChoice';
import { useRasterOffer } from './useRasterOffer';

// The browser's own request for a file: a new tab for the publisher's file (the route redirects there), a download for one of EarthX.
function openFile(href: string, download: string | null): void {
  const a = document.createElement('a');
  a.href = href;
  if (download === null) {
    a.target = '_blank';
    a.rel = 'noopener noreferrer';
  } else {
    a.download = download;
  }
  a.click();
}

function Choice({ offer, way, hasAoi, disabled, onChange }: { offer: RasterOffer; way: RasterWay; hasAoi: boolean; disabled: boolean; onChange: (way: RasterWay) => void }) {
  if (offer.whole === null || !offer.crop) return null;
  const cropTip = hasAoi
    ? offer.cropMaxBytes !== null
      ? `The file cut to the AOI, on its own grid, up to ${formatBytes(offer.cropMaxBytes)} raw`
      : 'The file cut to the AOI, on its own grid'
    : DRAW_AOI_TO_CROP_FILE;
  return (
    <div className="raster-download-choice" role="group" aria-label="What to download">
      <button type="button" className="btn seg" aria-pressed={way === 'whole'} disabled={disabled} onClick={() => onChange('whole')} data-tip-level="advanced" data-tip="The whole file">
        {WHOLE_FILE}
      </button>
      <button type="button" className="btn seg" aria-pressed={way === 'crop'} disabled={disabled || !hasAoi} onClick={() => onChange('crop')} data-tip={cropTip}>
        {AOI_CROP}
      </button>
    </div>
  );
}

export default function RasterFileDialog({ layer }: { layer: MapLayer }) {
  const close = useAppStore((s) => s.closeDownloadDialog);
  const aoi = useAppStore((s) => s.aoi);
  const styleFormat = useAppStore((s) => s.downloadStyleFormat);
  const entryId = layer.listedRaster?.entryId ?? null;
  const offer = useRasterOffer(entryId);
  const [picked, setPicked] = useState<RasterWay | null>(null);
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<RasterFailure | null>(null);

  const ready = offersSomething(offer ?? null) ? (offer as RasterOffer) : null;
  const way: RasterWay = ready ? (picked === 'crop' && ready.crop && aoi ? 'crop' : picked === 'whole' && ready.whole ? 'whole' : firstWay(ready)) : 'whole';
  const note = offer ? cropAbsentNote(offer) : null;
  const provider = providerPageOf(layer);
  const attribution = layer.overlays.flatMap((o) => (o.kind === 'raster' && o.attribution ? [o.attribution] : []))[0];
  const styled = ready !== null && (way === 'crop' || ready.whole === 'copy');

  const start = async () => {
    if (!ready || !entryId) return;
    setBusy(true);
    setFailure(null);
    try {
      if (way === 'whole' && ready.whole === 'source') {
        const refused = await checkRasterSource(entryId);
        if (refused) {
          setFailure(refused);
          return;
        }
        openFile(rasterFileUrl(entryId, 'none'), null);
      } else if (way === 'whole') {
        openFile(rasterFileUrl(entryId, styleFormat), '');
      } else if (aoi) {
        const got = await fetchRasterCrop(entryId, aoi, styleFormat);
        if ('failure' in got) {
          setFailure(got.failure);
          return;
        }
        const url = URL.createObjectURL(got.blob);
        openFile(url, rasterCropName(entryId));
        URL.revokeObjectURL(url);
      }
      close();
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="dialog-backdrop">
      <div className="panel dialog-panel dialog-download">
        <div className="results-head">
          <h2>{RASTER_DIALOG_TITLE}</h2>
          <CloseButton onClick={close} />
        </div>
        <div className="dialog-body">
          <p>
            <strong>{layer.name}</strong>
          </p>
          {offer === undefined && <p className="hint">Loading…</p>}
          {offer === null && <p className="hint">{OFFER_FAILED}</p>}
          {ready && <Choice offer={ready} way={way} hasAoi={aoi !== null} disabled={busy} onChange={(next) => { setPicked(next); setFailure(null); }} />}
          {ready && <p className="hint raster-download-origin">{originLine(ready, way)}</p>}
          {ready && styled && <StyleFileChoice disabled={busy} />}
          {note && <p className="hint">{note}</p>}
          {offer !== undefined && (!ready || note === LICENCE_ORIGINAL_ONLY) && (
            <p>
              {provider ? (
                <a href={provider} target="_blank" rel="noopener noreferrer">
                  {PROVIDER_DOWNLOAD_TIP}
                </a>
              ) : (
                <span className="hint">{NO_PROVIDER_PAGE_TIP}</span>
              )}
            </p>
          )}
          {attribution && <p className="dialog-attribution">{attribution}</p>}
          {failure && (
            <p className="hint warn" role="alert">
              {failure.text}
            </p>
          )}
        </div>
        <div className="dialog-actions">
          <button type="button" className="btn" onClick={close} disabled={busy}>
            Close
          </button>
          {ready && (
            <button type="button" className="btn primary" disabled={busy || (way === 'crop' && !aoi) || (failure !== null && !failure.retry)} onClick={() => void start()}>
              {busy ? 'Downloading…' : failure?.retry ? 'Retry' : 'Download'}
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
