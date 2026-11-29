// The id in `?dataset=` (M5-25): only what the registry allows as an id.

import { describe, expect, it } from 'vitest';

import { datasetIdIn } from './datasetLink';

describe('datasetIdIn', () => {
  it.each([
    ['?dataset=esa-worldcover-2021', 'esa-worldcover-2021'],
    ['?other=1&dataset=a.b_c', 'a.b_c'],
  ])('reads %s', (search, id) => {
    expect(datasetIdIn(search)).toBe(id);
  });

  it.each(['', '?dataset=', '?dataset=Upper', '?dataset=-lead', '?dataset=../x', '?dataset=a%20b', `?dataset=${'a'.repeat(129)}`, '?dataset=<script>'])(
    'refuses %s',
    (search) => {
      expect(datasetIdIn(search)).toBeNull();
    },
  );
});
