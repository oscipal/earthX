import { useEffect, useState } from 'react';

import { useAccountBlock } from '../accountStore';
import { HttpError } from '../api';
import { resultsGroupByOfOption } from '../datasets';
import type { ExportOffer } from '../download';
import { estimateOrder, type EstimateDocument } from '../processing';
import { jobTitle, titleDay } from '../processingBatch';
import { resamplingParts } from '../resamplingWarning';
import { keyedReadsLine } from '../keyedAccess';
import { formatBytes } from '../numberFormat';
import { aoiProvenanceOf, buildExportOrder, formatDuration } from '../processingOrder';
import { orderStands, refusalMessage, useProcessingStore } from '../processingStore';
import { useAppStore } from '../store';
import { JobRow } from './JobRow';
import ResamplingDialog from './ResamplingDialog';

// "Export as job" in the download dialog (M4-11b-2, plan §3.2): the crop was
// refused as too large for a direct download, and its `413` said the same
// selection fits an export job. The estimate is asked once when the offer
// appears (K6); the job is followed by the row of the processing panel and
// stays in the panel's list when the dialog closes (K7). The dialog mounts one
// per offer (`key` is `ExportOffer.id`), so a new refusal starts afresh.

export const TOO_LARGE_FOR_A_JOB = 'An export job may write at most 5 GB. Draw a smaller area or choose fewer assets.';

type Estimate =
  | { state: 'estimating' }
  | { state: 'ready'; doc: EstimateDocument }
  | { state: 'too-large' }
  | { state: 'error'; message: string };

type Started = { state: 'starting' } | { state: 'placed'; jobID: string } | { state: 'refused'; message: string };

// "Export · <dataset> · <day>"; the day is the one the scenes share, where the app holds them.
function titleOfExport({ request }: ExportOffer): string {
  const app = useAppStore.getState();
  const dataset = app.datasets.find((d) => d.id === request.datasetId);
  const ids = new Set(request.groups.flat());
  const scenes = app.items.filter((item) => ids.has(item.id));
  const known = scenes.length === ids.size ? scenes : [];
  return jobTitle({
    operators: ['Export'],
    dataset: dataset?.title ?? '',
    day: titleDay(known, dataset ? resultsGroupByOfOption(dataset) : null),
  });
}

// What the export reads at the provider with the user's key, for the crop of such data (M5-48 §2.5).
function keyedReads(offer: ExportOffer, doc: EstimateDocument): string | null {
  const collection = useAppStore.getState().datasets.find((d) => d.id === offer.request.datasetId)?.collection;
  return offer.keyed ? keyedReadsLine(collection, doc.estimate.inputBytes) : null;
}

export default function ExportJobOffer({ offer }: { offer: ExportOffer }) {
  const placeOrder = useProcessingStore((s) => s.placeOrder);
  const jobs = useProcessingStore((s) => s.jobs);
  const tooLarge = offer.exportJob === 'too-large';
  const [estimate, setEstimate] = useState<Estimate>(tooLarge ? { state: 'too-large' } : { state: 'estimating' });
  const [attempt, setAttempt] = useState(0);
  const [started, setStarted] = useState<Started | null>(null);
  // The bands are brought to one grid (NM4-65 part 7): the person confirms before the job is placed.
  const [asking, setAsking] = useState(false);
  // M6-18 §2.4: without the account the server would refuse the estimate as well; it is asked once the account allows it.
  const runBlock = useAccountBlock('run');

  useEffect(() => {
    if (tooLarge || runBlock) return undefined;
    const controller = new AbortController();
    estimateOrder(buildExportOrder(offer.request), controller.signal)
      .then((doc) => {
        if (!controller.signal.aborted) setEstimate({ state: 'ready', doc });
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) return;
        if (error instanceof HttpError && error.status === 413) setEstimate({ state: 'too-large' });
        else setEstimate({ state: 'error', message: refusalMessage(error) });
      });
    return () => controller.abort();
  }, [offer, tooLarge, attempt, runBlock]);

  const job = started?.state === 'placed' ? jobs.find((j) => j.jobID === started.jobID) : undefined;
  const blocked = estimate.state !== 'ready' || started?.state === 'starting' || orderStands(job);

  const parts = estimate.state === 'ready' ? resamplingParts(estimate.doc, null) : [];

  const start = async () => {
    if (blocked || runBlock) return;
    setAsking(false);
    setStarted({ state: 'starting' });
    const answer = await placeOrder(buildExportOrder(offer.request), {
      aoiProvenance: aoiProvenanceOf(offer.request.aoi),
      title: titleOfExport(offer),
      ...(offer.request.style ? { exportStyle: offer.request.style } : {}),
      ...(offer.request.styleFormat ? { styleFormat: offer.request.styleFormat } : {}),
    });
    setStarted('jobID' in answer ? { state: 'placed', jobID: answer.jobID } : { state: 'refused', message: answer.message });
  };

  const retry = () => {
    setEstimate({ state: 'estimating' });
    setAttempt((n) => n + 1);
  };

  return (
    <section className="dialog-export-job" aria-label="Export as job">
      <h3>{offer.keyed ? 'Export as job' : 'Too large for a direct download'}</h3>
      <p className="hint">{offer.message}</p>
      {estimate.state === 'estimating' && !runBlock && <p className="hint">Estimating the export…</p>}
      {estimate.state === 'ready' && (
        <p>
          About {formatBytes(estimate.doc.estimate.size)} · {formatDuration(estimate.doc.estimate.duration)}
        </p>
      )}
      {estimate.state === 'ready' && keyedReads(offer, estimate.doc) && <p className="hint">{keyedReads(offer, estimate.doc)}</p>}
      {estimate.state === 'too-large' && <p className="hint warn">{TOO_LARGE_FOR_A_JOB}</p>}
      {estimate.state === 'error' && (
        <p className="error" role="alert">
          {estimate.message}{' '}
          <button type="button" className="link-btn" onClick={retry}>
            Retry
          </button>
        </p>
      )}
      <button
        type="button"
        className="btn primary"
        disabled={blocked && !runBlock}
        aria-disabled={runBlock ? true : undefined}
        data-tip-level="advanced"
        data-tip={estimate.state === 'too-large' ? TOO_LARGE_FOR_A_JOB : (runBlock ?? 'Compute the crop on the platform, as a job')}
        onClick={() => !runBlock && (parts.length > 0 ? setAsking(true) : void start())}
      >
        {started?.state === 'starting' ? 'Starting…' : 'Export as job'}
      </button>
      {started?.state === 'refused' && (
        <p className="error" role="alert">
          {started.message}
        </p>
      )}
      {job && (
        <ul className="pp-jobs">
          <JobRow job={job} />
        </ul>
      )}
      {asking && <ResamplingDialog parts={parts} onContinue={() => void start()} onCancel={() => setAsking(false)} />}
    </section>
  );
}
