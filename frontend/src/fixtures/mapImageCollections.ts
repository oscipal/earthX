// Synthetic listed entries with a map image, as `POST /stac/collections` with `display` answers them (A12b). No real source, no real area.

import type { Collection } from '../types';

export function listedMap(id: string, extra: Partial<Collection> = {}): Collection {
  return {
    id,
    title: `Map ${id}`,
    'earthx:entry': 'listed',
    'earthx:listing': { source_url: 'https://data.example.org/maps', publisher: 'Example Office', approved_on: '2026-11-10' },
    'earthx:display': { kind: 'map_wms', tier: 'display', attribution: 'Example Survey', legend: false, bounds: [10, 50, 11, 51], min_zoom: 4, max_zoom: 16 },
    extent: { spatial: { bbox: [[10, 50, 11, 51]] }, temporal: { interval: [['2019-01-01T00:00:00Z', '2023-12-31T23:59:59Z']] } },
    ...extra,
  } as Collection;
}

// An entry without a time extent: both ends of its interval are open.
export const listedWithoutPeriod = (id: string): Collection =>
  listedMap(id, { extent: { spatial: { bbox: [[10, 50, 11, 51]] }, temporal: { interval: [[null, null]] } } });

// The answer of the Collection Search: a page, the next-page link as the API writes it, and the order.
export function mapImagesAnswer(collections: Collection[], extra: { next?: string; matched?: number; order?: 'fit' | 'title' } = {}) {
  return {
    collections,
    links: extra.next ? [{ rel: 'next', method: 'POST', href: '/stac/collections', body: { token: extra.next } }] : [],
    numberReturned: collections.length,
    'earthx:order': extra.order ?? 'fit',
    ...(extra.matched === undefined ? {} : { numberMatched: extra.matched }),
  };
}
