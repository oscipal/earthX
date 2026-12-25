// The download of a layer: the ZIP of a result, the dialog of the AOI crop and the original files for a layer of scenes, or "Download file"
// for the raster of a listed entry. One block for the
// row of the layer manager and for the settings bar, so that they look and answer alike (UI-03a, Otto, 2.11.2026).

import { resultLayerStyle, styleQuery } from '../exportStyle';
import type { ReactNode } from 'react';

import { canDownloadLayer, decideDownloadOutcomeForLayer, layerDownloadKind } from '../download';
import { downloadsIndexOnly, indexDownloadBlock, indexOfferedFor } from '../indexDownload';
import { LOCKED_LAYER_TIP, NO_PROVIDER_PAGE_TIP, PROVIDER_DOWNLOAD_TIP, providerPageOf, type MapLayer } from '../layers';
import { useAccountStore } from '../accountStore';
import { lockOf } from '../catalogue';
import { keyedSourcePage, keyJobLock } from '../keyedAccess';
import { RASTER_DOWNLOAD_TIP } from '../rasterDownload';
import { isJobId, resultUrl } from '../processing';
import { ZIP_LABEL } from '../processingStore';
import { RESULT_ZIP } from '../resultLayer';
import { useAppStore } from '../store';
import { DownloadIcon } from './icons';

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
  const keys = useAccountStore((s) => s.keys);
  const text = label ? (<><DownloadIcon lead />{label}</>) : <DownloadIcon size={14} />;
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
  // A raster layer of a listed entry opens "Download file", which asks what it offers only once it is open (A27 G1 = 2, Otto 24.12.2026): showing
  // the layer asks nothing of the server or the source. Where nothing is offered, the dialog links the page at the provider.
  if (layer.derived === 'listed_raster') {
    return (
      <button type="button" className={className} data-col={col} data-tip-level="advanced" data-tip={RASTER_DOWNLOAD_TIP} aria-label={label ? undefined : 'Download'} onClick={() => void openDownload(layer.id)}>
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
  const outcome = decideDownloadOutcomeForLayer(layer, datasets);
  // M5-48 J8: data read with the user's own key is cut by an export job, which wants a key its provider confirmed (J3 = 1); its whole
  // files are at the provider, behind the link "Source" of the entry.
  const collection = datasets.find((d) => d.id === layer.restore.datasetId)?.collection;
  const keyProvider = collection ? lockOf(collection) : null;
  if (keyProvider && outcome === 'originals') {
    const page = keyedSourcePage(collection);
    return page === null ? (
      <button type="button" className={className} data-col={col} disabled data-tip={NO_PROVIDER_PAGE_TIP} aria-label={label ? undefined : 'Download'}>
        {text}
      </button>
    ) : (
      <a className={className} data-col={col} href={page} target="_blank" rel="noopener noreferrer" data-tip-level="advanced" data-tip={PROVIDER_DOWNLOAD_TIP} aria-label={label ? undefined : PROVIDER_DOWNLOAD_TIP}>
        {text}
      </a>
    );
  }
  const jobLock = keyJobLock(keyProvider, keyProvider ? keys[keyProvider.id] : undefined);
  if (jobLock) {
    return (
      <button type="button" className={className} data-col={col} disabled data-tip={jobLock} aria-label={label ? undefined : 'Download'}>
        {text}
      </button>
    );
  }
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
