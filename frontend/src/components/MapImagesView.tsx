// The content of the settings bar for the chosen rows of "WMS" (A12b, A12e): the view of their pictures, cut to the AOI of the search. Its head names
// the row (or how many rows) and carries "Temporary" while no layer holds the pictures; the one section, "Actions", has "Add to layers". A map image
// has nothing to set but its opacity, which its layer has (adr/0039 §4.3): no look, no processing, no download.

import { useMemo } from 'react';

import { WMS_MARK } from '../mapImage';
import { chosenHits, temporaryHits } from '../mapImageView';
import { counted } from '../plural';
import { useAppStore } from '../store';
import Badge from './Badge';
import { PlusIcon } from './icons';
import { InspectorHead, InspectorSection } from './InspectorParts';

const TEMPORARY_TIP = 'This image is not a layer: add it to the layers to keep it';
const ALL_IN_LAYERS_TIP = 'Already in the layers';

export default function MapImagesView() {
  const mapImages = useAppStore((s) => s.mapImages);
  const chosen = useAppStore((s) => s.selectedMapImageIds);
  const layers = useAppStore((s) => s.layers);
  const clear = useAppStore((s) => s.clearMapImageSelection);
  const add = useAppStore((s) => s.addMapImagesToLayers);
  const slice = useMemo(() => ({ mapImages, selectedMapImageIds: chosen, layers }), [mapImages, chosen, layers]);
  const rows = useMemo(() => chosenHits(slice), [slice]);
  const open = useMemo(() => temporaryHits(slice), [slice]);
  if (rows.length === 0) return null;
  const several = rows.length > 1;
  // Nothing to add once every chosen row is a layer.
  const held = open.length === 0;
  return (
    <div className="viewer-controls map-images-view">
      <InspectorHead
        title={several ? counted(rows.length, WMS_MARK, WMS_MARK) : rows[0].title}
        mark={held ? undefined : <Badge tip={TEMPORARY_TIP}>Temporary</Badge>}
        onClose={clear}
        closeTitle="Close and drop this view"
      />
      <div className="insp-body">
        <InspectorSection title="Actions">
          <div className="vc-actions">
            <button
              type="button"
              className="btn"
              aria-disabled={held || undefined}
              data-tip-level={held ? undefined : 'advanced'}
              data-tip={held ? ALL_IN_LAYERS_TIP : several ? `Add the ${counted(open.length, WMS_MARK, WMS_MARK)} of the view to the layers, one layer each` : 'Add this WMS to the layers'}
              onClick={() => {
                if (!held) add();
              }}
            >
              <PlusIcon lead />
              {several ? 'Add all to layers' : 'Add to layers'}
            </button>
          </div>
        </InspectorSection>
      </div>
    </div>
  );
}
