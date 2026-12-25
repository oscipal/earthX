// "Download full scene" of a dataset read with the user's own key (M5-48 J8): the page at the source, as a layer of a listed entry links it.

import { keyedSourcePage } from '../keyedAccess';
import { NO_PROVIDER_PAGE_TIP, PROVIDER_DOWNLOAD_TIP } from '../layers';
import type { Collection } from '../types';
import { DownloadIcon } from './icons';

export default function KeyedSceneLink({ collection, label }: { collection: Collection | undefined; label: string }) {
  const page = keyedSourcePage(collection);
  if (page === null) {
    return (
      <button type="button" className="btn" disabled data-tip={NO_PROVIDER_PAGE_TIP}>
        <DownloadIcon lead />{label}
      </button>
    );
  }
  return (
    <a className="btn" href={page} target="_blank" rel="noopener noreferrer" data-tip-level="advanced" data-tip={PROVIDER_DOWNLOAD_TIP}>
      <DownloadIcon lead />{label}
    </a>
  );
}
