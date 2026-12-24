// The download of a layer: the ZIP of a result, the dialog of the AOI crop and the original files for a layer of scenes, or "Download file"
// for the raster of a listed entry. One block for the
// row of the layer manager and for the settings bar, so that they look and answer alike (UI-03a, Otto, 2.11.2026).

import { resultLayerStyle, styleQuery } from '../exportStyle';
import type { ReactNode } from 'react';

import { canDownloadLayer, decideDownloadOutcomeForLayer, layerDownloadKind } from '../download';
import { downloadsIndexOnly, indexDownloadBlock, indexOfferedFor } from '../indexDownload';
import { LOCKED_LAYER_TIP, NO_PROVIDER_PAGE_TIP, PROVIDER_DOWNLOAD_TIP, providerPageOf, type MapLayer } from '../layers';
import { keyedLaterReason } from '../keyedAccess';
import { offersSomething, RASTER_DOWNLOAD_TIP, RASTER_WHOLE_TIP } from '../rasterDownload';
import { isJobId, resultUrl } from '../processing';
import { ZIP_LABEL } from '../processingStore';
import { RESULT_ZIP } from '../resultLayer';
import { useAppStore } from '../store';
import { DownloadIcon } from './icons';
import { useRasterOffer } from './useRasterOffer';

interface Props {
  layer: MapLayer;
  // The class of the button or link; the manager's `icon-btn sm` by default.
  className?: string;
  // A word after the icon (the manager shows the icon only).
  label?: string;
  // The column of the manager's grid; with it, a layer without a download leaves an empty place (`empty`), without it nothing.
  col?: string;
  empty?: ReactNode;
}

export default function LayerDownload({ layer, className = 'icon-btn sm', label, col, empty = null }: Props) {
  const openDownload = useAppStore((s) => s.openDownloadDialog);
  const datasets = useAppStore((s) => s.datasets);
  const kind = layerDownloadKind(layer);
  const styleFormat = useAppStore((s) => s.downloadStyleFormat);
  const text = label ? (<><DownloadIcon lead />{label}</>) : <DownloadIcon size={14} />;
  // A raster layer of a listed entry opens "Download file" where `download.json` offers something, else it keeps the page at the provider (A27).
  const rasterOffer = useRasterOffer(layer.derived === 'listed_raster' ? layer.listedRaster?.entryId : null);
  // The ZIP of a deleted job can come back with it: it stays in its place, locked with the reason of the row. That of an expired result is
  // gone for good and is not shown (Otto, 26.10.2026).
  if (layer.result?.deleted && !layer.result.expired && isJobId(layer.result.jobID)) {
    return (
      <button type="button" className={className} data-col={col} disabled data-tip={LOCKED_LAYER_TIP} aria-label={label ? undefined : 'Download'}>
        {text}
      </button>
    );
  }
  if (kind === 'zip' && layer.result) {
    return (
      <a className={className} data-col={col} href={resultUrl(layer.result.jobID, RESULT_ZIP) + styleQuery(resultLayerStyle(layer), styleFormat)} download rel="noopener noreferrer" data-tip-level="advanced" data-tip={ZIP_LABEL} aria-label={ZIP_LABEL}>
        {text}
      </a>
    );
  }
  const raster = layer.derived === 'listed_raster' && offersSomething(rasterOffer ?? null) ? rasterOffer : null;
  if (raster) {
    return (
      <button type="button" className={className} data-col={col} data-tip-level="advanced" data-tip={raster.crop ? RASTER_DOWNLOAD_TIP : RASTER_WHOLE_TIP} aria-label={label ? undefined : 'Download'} onClick={() => void openDownload(layer.id)}>
        {text}
      </button>
    );
  }
  const provider = providerPageOf(layer);
  if (provider !== undefined && kind === null) {
    if (provider === null) {
      return (
        <button type="button" className={className} data-col={col} disabled data-tip={NO_PROVIDER_PAGE_TIP} aria-label={label ? undefined : 'Download'}>
          {text}
        </button>
      );
    }
    return (
      <a className={className} data-col={col} href={provider} target="_blank" rel="noopener noreferrer" data-tip-level="advanced" data-tip={PROVIDER_DOWNLOAD_TIP} aria-label={label ? undefined : PROVIDER_DOWNLOAD_TIP}>
        {text}
      </a>
    );
  }
  if (kind !== 'dialog') return <>{empty}</>;
  // M5-47 H13 = 1: no download of data read with the user's own key before M5-48.
  const keyedLater = keyedLaterReason(datasets.find((d) => d.id === layer.restore.datasetId)?.collection);
  if (keyedLater) {
    return (
      <button type="button" className={className} data-col={col} disabled data-tip={keyedLater} aria-label={label ? undefined : 'Download'}>
        {text}
      </button>
    );
  }
  const outcome = decideDownloadOutcomeForLayer(layer, datasets);
  const index = indexOfferedFor(layer, datasets);
  // A layer of a preset alone downloads the preset and nothing else (UI-03d): where it cannot, the button says why.
  const alone = downloadsIndexOnly(layer, datasets);
  const indexBlock = alone ? indexDownloadBlock(layer, datasets) : null;
  return (
    <button
      type="button"
      className={className}
      data-col={col}
      disabled={outcome === 'disabled' || indexBlock !== null || !canDownloadLayer(layer, datasets)}
      data-tip-level="advanced" data-tip={
        outcome === 'disabled'
          ? 'Draw an AOI to download this layer'
          : indexBlock
            ? indexBlock
            : index && alone
              ? `Download the ${index.label} of the AOI crop, computed as a Processing job would`
              : index
                ? `Download the AOI crop, one file per group; the ${index.label} too, computed as a Processing job would`
                : outcome === 'originals'
                  ? 'Download the original files, straight from the source'
                  : 'Download the AOI crop, one file per group'
      }
      aria-label={label ? undefined : 'Download'}
      onClick={() => void openDownload(layer.id)}
    >
      {text}
    </button>
  );
}
