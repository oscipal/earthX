// @vitest-environment jsdom
//
// The public name of the platform (M6): written by the proxy into `index.html`, read by the viewer from there. The page
// of the repository holds no name of its own, only actions that put the name out escaped.

import { afterEach, describe, expect, it } from 'vitest';

import { bandsFileText } from './bandChoice';
import index from '../index.html?raw';
import { FALLBACK_NAME, publicName } from './publicName';

function setName(content: string | null) {
  document.head.innerHTML = content === null ? '' : `<meta name="application-name" content="">`;
  if (content !== null) document.head.querySelector('meta')!.setAttribute('content', content);
}

afterEach(() => {
  document.head.innerHTML = '';
});

describe('publicName', () => {
  it('is the name the proxy wrote into the page', () => {
    setName('Probe.Name');
    expect(publicName()).toBe('Probe.Name');
  });

  it.each([
    ['no tag', null],
    ['an empty one', ''],
    ['blanks only', '   '],
    ['an action the proxy did not render', '{{ env `EARTHX_PUBLIC_NAME` | html }}'],
  ])('falls back to the internal name with %s', (_, content) => {
    setName(content);
    expect(publicName()).toBe(FALLBACK_NAME);
  });

  it('falls back where there is no document', () => {
    expect(publicName(undefined)).toBe(FALLBACK_NAME);
  });

  it('is shown in the head of BANDS.txt', () => {
    setName('Probe.Name');
    const text = bandsFileText({ title: 'Made-up', form: 'per_band', files: [] });
    expect(text.split('\n')[0]).toBe('Probe.Name band list');
  });
});

describe('index.html of the repository', () => {
  const actions = index.match(/\{\{.*?\}\}/g) ?? [];

  it('puts the name out through the one escaped action and reads nothing else from the environment', () => {
    expect(actions.length).toBeGreaterThan(0);
    for (const action of actions) expect(action).toBe('{{ env `EARTHX_PUBLIC_NAME` | html }}');
  });

  it.each(['<title>', 'name="application-name"', 'property="og:site_name"', 'property="og:title"'])(
    'carries the name in %s, so that tab, source and link preview show it without JavaScript',
    (marker) => {
      const line = index.split('\n').find((l) => l.includes(marker));
      expect(line, marker).toBeDefined();
      expect(line).toContain('{{ env `EARTHX_PUBLIC_NAME` | html }}');
    },
  );

  it('names the platform nowhere in the clear', () => {
    expect(index.replace(/<!--.*?-->/gs, '').replace(/\{\{.*?\}\}/g, '')).not.toMatch(/earth\s?x|munin/i);
  });
});
