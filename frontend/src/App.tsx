import { useEffect, useRef, useState } from 'react';

import AccountPanel from './components/AccountPanel';
import AppRail from './components/AppRail';
import ControlPanel from './components/ControlPanel';
import DataCatalogue from './components/DataCatalogue';
import DownloadDialog from './components/DownloadDialog';
import ErrorBoundary from './components/ErrorBoundary';
import ColormapPicker from './components/ColormapPicker';
import { ZoomToSelectionIcon } from './components/icons';
import Inspector from './components/Inspector';
import LayerManager from './components/LayerManager';
import MapView from './components/MapView';
import MapLegend from './components/MapLegend';
import PreviewBadge from './components/PreviewBadge';
import ProcessingManager from './components/ProcessingManager';
import ProcessingPanel from './components/ProcessingPanel';
import ResultsPanel from './components/ResultsPanel';
import SettingsPanel from './components/SettingsPanel';
import SelectionBlock from './components/SelectionBlock';
import { selectionBlockModeOf } from './selectionBlockMode';
import StatusBar from './components/StatusBar';
import TipLayer from './components/TipLayer';
import { dockPanelId } from './dock';
import { inspectorKindOf } from './inspectorKind';
import { mapEdgeClasses } from './mapEdges';
import { openDatasetInAddress } from './datasetLink';
import { openPermalinkInAddress } from './permalink';
import { takeDraft } from './signInDraft';
import { keepLayersOfPage, keepsAccountLayers } from './keptLayers';
import { forgetJobsWindow } from './preferences';
import { refreshAccountJobsSoon, useProcessingStore } from './processingStore';
import { ticksOfSearch, useAppStore } from './store';
import { useAccountStore } from './accountStore';
import { NOTHING_TO_ZOOM, zoomBoxes } from './zoomSelection';

export default function App() {
  const loadDatasets = useAppStore((s) => s.loadDatasets);
  const dock = useAppStore((s) => s.dock);
  const focusMode = useAppStore((s) => s.focusMode);
  const resultView = useAppStore((s) => s.resultViewLayerId !== null);
  const viewOfLayer = useAppStore((s) => s.viewOfLayer);
  const inspectorOpen = useAppStore((s) => inspectorKindOf(s) !== null);
  const zoomToView = useAppStore((s) => s.zoomToView);
  const hasGroups = useAppStore((s) => s.groups.length > 0);
  const hasSelection = useAppStore((s) => ticksOfSearch(s).length > 0);
  // A scene ticked in the list while a view is open that the view does not draw: the bar of the selection shows
  // above the controls of the view, as it does after any click on a result.
  const tickedBesideView = useAppStore((s) => ticksOfSearch(s).some((id) => !(id in s.downloaded)));
  // "Zoom to selection" zooms to the AOI, the open view and the layers that are shown together;
  // with none of them, it stays disabled and says why (`zoomSelection.ts`).
  const canZoom = useAppStore((s) => zoomBoxes(s).length > 0);
  const theme = useAppStore((s) => s.theme);
  const followSystemTheme = useAppStore((s) => s.followSystemTheme);
  const processingOpen = useProcessingStore((s) => s.open);
  const setJobSource = useProcessingStore((s) => s.setJobSource);
  const accountState = useAccountStore((s) => s.state);
  const accountKnown = useAccountStore((s) => s.settled);

  // `?permalink=` and `?dataset=` are opened once the datasets are there: loading them resets the selection.
  const [datasetsLoaded, setDatasetsLoaded] = useState(false);
  useEffect(() => {
    const loaded = loadDatasets().finally(() => setDatasetsLoaded(true));
    void loaded.then(openPermalinkInAddress).then(openDatasetInAddress).then(() => takeDraft());
  }, [loadDatasets]);

  // The layers of before the reload come back once the datasets and the first answer about the account are there (M6-39 J15), from the
  // key of the account while signed in, which takes over those of the browser (J5). Any other answer, a failed request included, is
  // an answer too: the account store is settled after it, and the layers are those of the browser.
  const layersKept = useRef(false);
  useEffect(() => {
    if (!datasetsLoaded || !accountKnown || layersKept.current) return;
    layersKept.current = true;
    void keepLayersOfPage(keepsAccountLayers(accountState), useAccountStore.getState().profile?.browser_tag ?? null);
  }, [datasetsLoaded, accountKnown, accountState]);

  // "System" in the settings: the theme follows the system's colour scheme, also while the page is open.
  useEffect(() => {
    if (typeof window.matchMedia !== 'function') return undefined;
    const query = window.matchMedia('(prefers-color-scheme: light)');
    const follow = () => followSystemTheme(!query.matches);
    follow();
    query.addEventListener('change', follow);
    return () => query.removeEventListener('change', follow);
  }, [followSystemTheme]);

  // The old place of the floating window of the jobs is of no use any more.
  useEffect(() => {
    forgetJobsWindow();
  }, []);

  // The jobs: kept in this browser across a reload without accounts (M4-13 F5 (1)), from the server for the account
  // (M6-18 §2.5). The list waits for the first answer about the account, so that it does not show the wrong one first.
  useEffect(() => {
    if (accountKnown) setJobSource(accountState);
  }, [accountKnown, accountState, setJobSource]);
  // The account and with it the stage of the platform (M6-18 §2.1): once at the start, again when the window comes back.
  // Once per load: React's StrictMode runs an effect twice in development, and a second start would ask `/account` again.
  const accountStarted = useRef(false);
  useEffect(() => {
    if (!accountStarted.current) {
      accountStarted.current = true;
      void useAccountStore.getState().start();
    }
    const onFocus = () => {
      useAccountStore.getState().refreshOnFocus();
      refreshAccountJobsSoon();
    };
    window.addEventListener('focus', onFocus);
    return () => window.removeEventListener('focus', onFocus);
  }, []);

  return (
    <div className={`app${mapEdgeClasses({ dock: dock !== null, inspector: inspectorOpen, processing: processingOpen })}`} data-theme={theme}>
      <ErrorBoundary what="The map">
        <MapView />
      </ErrorBoundary>

      <AppRail />
      <TipLayer />

      {/* The control menu, the layer manager and the results stay mounted (what they hold survives a change
          of panel); the job manager follows jobs, so it exists only while it is open. */}
      <div className="overlay dock" hidden={!dock}>
        <div className="dock-slot" id={dockPanelId('controls')} hidden={dock !== 'controls'}>
          <ControlPanel />
        </div>
        <div className="dock-slot" id={dockPanelId('layers')} hidden={dock !== 'layers'}>
          <LayerManager />
        </div>
        <div className="dock-slot" id={dockPanelId('results')} hidden={dock !== 'results'}>
          <ResultsPanel />
        </div>
        <div className="dock-slot" id={dockPanelId('settings')} hidden={dock !== 'settings'}>
          <SettingsPanel />
        </div>
        <div className="dock-slot" id={dockPanelId('account')} hidden={dock !== 'account'}>
          <AccountPanel />
        </div>
        {dock === 'jobs' && (
          <div className="dock-slot" id={dockPanelId('jobs')}>
            <ProcessingManager />
          </div>
        )}
      </div>

      <div className={`overlay top-right${processingOpen ? ' beside-sheet' : ''}`}>
        <button
          type="button"
          className="panel btn"
          onClick={() => zoomToView()}
          disabled={!canZoom}
          data-tip-level="advanced" data-tip={canZoom ? 'Zoom the map to fit the AOI, the open image and the layers that are shown' : NOTHING_TO_ZOOM}
        >
          <ZoomToSelectionIcon lead />Zoom to selection
        </button>
      </div>

      {/* Beside the processing side bar, not under it: the time slider picks the pass of an order. */}
      <div className={`overlay bottom${processingOpen ? ' beside-sheet' : ''}`}>
        <SelectionBlock {...selectionBlockModeOf({ focusMode, viewOfLayer, resultView, hasSelection, tickedBesideView, hasGroups })} />
      </div>

      <Inspector />
      <ColormapPicker />

      {processingOpen && (
        <div className="overlay processing-sheet">
          <ProcessingPanel />
        </div>
      )}

      {/* After the side bar and the processing sheet (same layer): where the free area of the map is narrower than the box, it lies over
          them (Otto, 14.11.2026, UI-08); the Data catalogue, after it in the same layer, may cover it. */}
      <div className="overlay status">
        <StatusBar />
      </div>

      {/* After the side bar and the processing sheet (same layer): the window opened last lies above them, red x included. */}
      <DataCatalogue />

      <MapLegend />
      <PreviewBadge />

      <DownloadDialog />
    </div>
  );
}
