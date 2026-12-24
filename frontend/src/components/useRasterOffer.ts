// The offer of `download.json` of a raster layer of a listed entry (A27): `undefined` while it is asked, then the offer or `null` where the
// route gave none. Only "Download file" asks, once it is open (G1 = 2), once per entry for a while (`rasterOfferOf`).

import { useEffect, useState } from 'react';

import { rasterOfferOf, type RasterOffer } from '../rasterDownload';

export function useRasterOffer(entryId: string | null | undefined): RasterOffer | null | undefined {
  const [found, setFound] = useState<{ entryId: string; offer: RasterOffer | null } | null>(null);
  useEffect(() => {
    if (!entryId) return;
    let live = true;
    void rasterOfferOf(entryId).then((offer) => {
      if (live) setFound({ entryId, offer });
    });
    return () => {
      live = false;
    };
  }, [entryId]);
  if (!entryId) return null;
  return found?.entryId === entryId ? found.offer : undefined;
}
