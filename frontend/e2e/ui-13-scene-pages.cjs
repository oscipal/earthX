// Browser check of the pages of the scenes in "Search results" (UI-13 point 8, F10 = 1, Otto 09.12.2026): as "WMS", the list never scrolls.
// Made-up scenes of one synthetic dataset: six time steps, the newest open with 24 scenes; the search has a token left, and the next batch
// brings two older time steps. In the light and the dark theme, at 1920×1080, 1280×360 and 360×740, it fails when
//   - the list scrolls, a line stands outside it, or a page that is not the last leaves room for the line that opens the next one;
//   - the pages are not at the right of "Scenes by time step", or "Load more", "More scenes may be available." or "No more results
//     available." is there;
//   - the open time step goes on on a page without its head, its head ends a page without a scene, or a scene of it is lost or doubled
//     over the pages;
//   - a scene ticked on the map (by the store, as the map does) is not on the page shown, or a time step opened is not;
//   - turning past the loaded scenes does not ask for the next batch, or its time steps do not come to the page.
// It writes a screenshot of the first page and of the page after the batch.
//
//   cd frontend && npm run dev &            # a FRESH dev server; no backend is needed, the answers are made up here
//   node e2e/ui-13-scene-pages.cjs          # BASE=http://localhost:5173 OUT=<directory for the screenshots> ONLY="dark narrow"
//
// Playwright and Chromium are not a dependency of the project (CI does not run this); the cloud session has both. The
// screenshots stay out of the repository.

const { chromium } = require('playwright');
const fs = require('node:fs');
const path = require('node:path');

const BASE = process.env.BASE ?? 'http://localhost:5173';
const OUT = process.env.OUT ?? path.join(require('node:os').tmpdir(), 'earthx-ui-13-scene-pages');
const ONLY = process.env.ONLY;
const THEMES = { light: 'normal', dark: 'tech' };
const SIZES = { large: { width: 1920, height: 1080 }, low: { width: 1280, height: 360 }, narrow: { width: 360, height: 740 } };
const BBOX = [7.6, 46.9, 10.4, 48.7];
// Scenes per time step, newest first; the next batch brings the last two.
const LOADED = [24, 3, 2, 4, 1, 3];
const LATER = [5, 5];

function scenes(counts, firstDay) {
  const [w, s, e, n] = BBOX;
  return counts.flatMap((count, step) =>
    Array.from({ length: count }, (_, i) => ({
      id: `SYN_${String(firstDay - step).padStart(2, '0')}_${String(i).padStart(2, '0')}`,
      collection: 'synthetic',
      bbox: BBOX,
      geometry: { type: 'Polygon', coordinates: [[[w, s], [e, s], [e, n], [w, n], [w, s]]] },
      properties: { datetime: `2026-07-${String(firstDay - step).padStart(2, '0')}T10:${String(i).padStart(2, '0')}:00Z` },
      assets: {},
    })),
  );
}

async function run(browser, theme, size) {
  const name = `${theme} ${size}`;
  const problems = [];
  const context = await browser.newContext({ viewport: SIZES[size], ...(size === 'narrow' ? { hasTouch: true, isMobile: true } : {}) });
  await context.addInitScript((t) => localStorage.setItem('earthx.theme', t), THEMES[theme]);
  const page = await context.newPage();
  page.on('pageerror', (error) => problems.push(`page error: ${error.message}`));
  let asked = 0;
  await page.route('**/*', async (route) => {
    const url = new URL(route.request().url());
    if (url.pathname === '/stac/search' && route.request().method() === 'POST') {
      asked += 1;
      const features = scenes(LATER, 30 - LOADED.length);
      return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ features, numberReturned: features.length, links: [] }) });
    }
    if (url.origin !== BASE) return route.abort();
    if (/^\/(src|@|node_modules|assets)/.test(url.pathname) || url.pathname === '/' || url.pathname.endsWith('.svg')) return route.continue();
    return route.fulfill({ status: 404, contentType: 'application/json', body: '{"detail":"not made up"}' });
  });
  await page.goto(BASE);
  await page.evaluate(async ({ features, bbox }) => {
    const { useAppStore } = await import('/src/store.ts');
    const { datasetsFrom } = await import('/src/datasets.ts');
    const { buildSections } = await import('/src/sections.ts');
    const caps = { roi: true, time_range: true, band_math: true, interpolation: true, ml_processing: true, quad_pol: false, single_coverage_product: false };
    const datasets = datasetsFrom([
      {
        id: 'synthetic',
        title: 'Synthetic',
        'earthx:capabilities': caps,
        'earthx:viewer': { group_by: ['datetime'], min_zoom: 0, max_zoom: 14, browse: 'quicklook', quicklook_nodata_max: null, results_group_by: ['datetime'] },
        'earthx:default_render': { title: 'Grey', assets: ['data'], rescale: [[0, 1]], colormap_name: null, expression: null, resampling: 'nearest' },
      },
    ]);
    const answer = { ignoredFilters: [], ignoredFiltersByCollection: {}, incompleteCollections: [] };
    const { sections } = buildSections(features, datasets.filter((d) => d.viewable), answer);
    const open = sections[0];
    const [w, s, e, n] = bbox;
    useAppStore.setState({
      datasets, sections, openSectionId: open.datasetId, datasetId: open.datasetId, items: open.items, groups: open.groups,
      activeGroupIndex: 0, expandedGroupIndex: 0, selectedIds: [], resultsOnMap: true, dock: 'results',
      searchContext: {
        datasetIds: ['synthetic'], query: { collections: ['synthetic'] }, dateFrom: '', dateTo: '',
        aoi: { type: 'Polygon', coordinates: [[[w, s], [e, s], [e, n], [w, n], [w, s]]] }, truncatedNotice: null,
        features, answer, numberMatched: null, nextToken: 'later', openCollections: null,
      },
      loadingMore: false, loadMoreError: null, flyToView: { center: [9, 47.8], zoom: 7 },
    });
  }, { features: scenes(LOADED, 30), bbox: BBOX });
  await page.waitForSelector('.scene-pages');
  await page.waitForTimeout(300);

  const pager = page.locator('.scene-pages');
  const count = async () => (await pager.locator('.dataset-page-count').textContent()).replace(/\s/g, '');
  // The page as it stands: its lines, whether the list scrolls, whether a line stands outside it, the room left at its foot.
  const read = () =>
    page.evaluate(() => {
      const list = document.querySelector('.results-list');
      const box = list.getBoundingClientRect();
      const lines = [...list.querySelectorAll('.result-group-row, .result-row')].map((el) => {
        const r = el.getBoundingClientRect();
        const group = el.closest('.result-group');
        return {
          kind: el.classList.contains('result-row') ? 'scene' : 'head',
          text: el.classList.contains('result-row') ? el.querySelector('.result-id')?.textContent : el.querySelector('.rg-label')?.textContent,
          open: group?.classList.contains('active') ?? false,
          top: r.top,
          bottom: r.bottom,
        };
      });
      const groups = [...list.querySelectorAll('.result-group')].map((g) => g.getBoundingClientRect().bottom);
      return {
        scrolls: list.scrollHeight > list.clientHeight + 1,
        outside: lines.filter((l) => l.bottom > box.bottom + 0.5 || l.top < box.top - 0.5).map((l) => l.text),
        free: box.bottom - (groups.length ? Math.max(...groups) : box.top),
        lines,
      };
    });

  const headText = await page.locator('.scene-pages-head').textContent();
  if (!headText.startsWith('Scenes by time step')) problems.push(`the head of the pages says ${JSON.stringify(headText)}`);
  const pagerBox = await pager.boundingBox();
  const eyebrowBox = await page.locator('.scene-pages-head .results-list-eyebrow').boundingBox();
  if (!pagerBox || !eyebrowBox || pagerBox.x < eyebrowBox.x + eyebrowBox.width - 1) problems.push('the pages are not at the right of "Scenes by time step"');
  const panelText = await page.locator('.results-panel').textContent();
  if (/Load more|More scenes may be available|No more results available/u.test(panelText)) problems.push('"Load more" or its notes are there');
  await page.screenshot({ path: path.join(OUT, `ui-13-scene-pages-${theme}-${size}-1-first.png`) });

  // Every page of the loaded scenes, in turn.
  const total = Number((await count()).split('/')[1]);
  const seen = [];
  let before = null;
  for (let at = 0; at < total - 1; at += 1) {
    const now = await read();
    if (now.scrolls) problems.push(`page ${at + 1}: the list scrolls`);
    if (now.outside.length) problems.push(`page ${at + 1}: ${now.outside.join(', ')} stand outside the list`);
    const openLines = now.lines.filter((l) => l.open);
    if (openLines.length && !openLines.some((l) => l.kind === 'scene')) problems.push(`page ${at + 1}: the head of the open time step stands without a scene`);
    if (openLines.some((l) => l.kind === 'scene') && openLines[0].kind !== 'head') problems.push(`page ${at + 1}: the open time step goes on without its head`);
    seen.push(...openLines.filter((l) => l.kind === 'scene').map((l) => l.text));
    if (before) {
      // The line that opens this page (a repeated head with its scene) would not have fit on the one before.
      const first = now.lines[0];
      const need = first ? (first.kind === 'head' && now.lines[1]?.kind === 'scene' && now.lines[1].open ? now.lines[1].bottom - first.top : first.bottom - first.top) : 0;
      if (before.free > need + 2) problems.push(`page ${at}: ${Math.round(before.free)} px left at its foot, room for the ${Math.round(need)} px that open page ${at + 1}`);
    }
    before = now;
    if (at < total - 2) await pager.locator('button[aria-label="Next page"]').click();
  }
  const ids = Array.from({ length: LOADED[0] }, (_, i) => `SYN_30_${String(i).padStart(2, '0')}`);
  const sorted = [...seen].sort();
  if (JSON.stringify(sorted) !== JSON.stringify(ids)) problems.push(`the scenes of the open time step over the pages are ${seen.length}, not ${ids.length}, or doubled`);
  if ((size === 'low' || size === 'narrow') && total < 3) problems.push(`only ${total} pages at ${size}`);

  // A scene ticked on the map turns to its page; a time step opened, to its head.
  const previous = pager.locator('button[aria-label="Previous page"]');
  while (!(await previous.isDisabled())) await previous.click();
  await page.evaluate(async () => (await import('/src/store.ts')).useAppStore.getState().toggleSelected('SYN_30_23'));
  await page.waitForTimeout(150);
  if ((await page.locator('.result-row .result-id', { hasText: 'SYN_30_23' }).count()) !== 1) problems.push('the scene ticked on the map is not on the page');
  await page.evaluate(async () => {
    const { useAppStore } = await import('/src/store.ts');
    const s = useAppStore.getState();
    s.toggleResultsGroup(s.groups.length - 1);
  });
  await page.waitForTimeout(150);
  if ((await page.locator('.result-group.active .result-row').count()) === 0) problems.push('the time step opened is not on the page with a scene');

  // Past the loaded scenes: the next batch is asked for and its time steps come to the page.
  await page.evaluate(async () => (await import('/src/store.ts')).useAppStore.getState().toggleResultsGroup(0));
  await page.waitForTimeout(150);
  const [atNow, pages] = (await count()).split('/').map(Number);
  // To the page past the loaded scenes, which asks for the next batch.
  for (let i = atNow; i < pages; i += 1) await pager.locator('button[aria-label="Next page"]').click({ timeout: 5000 });
  await page.waitForTimeout(600);
  if (asked !== 1) problems.push(`the next batch was asked for ${asked} times`);
  // The page goes on where the loaded lines ended: the first new time step (the 24th) is on it, the last one at the end of the pages,
  // and with no token left there is no page past them.
  const heads = await page.locator('.result-group-row .rg-label').allTextContents();
  if (!heads.some((h) => /-24$/u.test(h.trim()))) problems.push(`the page after the batch shows ${heads.join(', ')}, not the first new time step`);
  const next = pager.locator('button[aria-label="Next page"]');
  while (!(await next.isDisabled())) await next.click();
  await page.waitForTimeout(300);
  const last = await page.locator('.result-group-row .rg-label').allTextContents();
  if (!last.some((h) => /-23$/u.test(h.trim()))) problems.push(`the last page shows ${last.join(', ')}, not the last new time step`);
  if (asked !== 1) problems.push(`turning to the last page asked for another batch (${asked} in all)`);
  if (await page.locator('.results-list').evaluate((list) => list.scrollHeight > list.clientHeight + 1)) problems.push('after the batch the list scrolls');
  await page.screenshot({ path: path.join(OUT, `ui-13-scene-pages-${theme}-${size}-2-batch.png`) });
  await context.close();
  return { name, problems };
}

(async () => {
  fs.mkdirSync(OUT, { recursive: true });
  const browser = await chromium.launch();
  let failed = 0;
  for (const theme of Object.keys(THEMES)) {
    for (const size of Object.keys(SIZES)) {
      if (ONLY && ONLY !== `${theme} ${size}`) continue;
      let result;
      try {
        result = await run(browser, theme, size);
      } catch (error) {
        result = { name: `${theme} ${size}`, problems: [`the check broke: ${error.message.split('\n')[0]}`] };
      }
      console.log(`${result.problems.length === 0 ? 'ok  ' : 'FAIL'} ${result.name}`);
      for (const problem of result.problems) console.log(`     ${problem}`);
      failed += result.problems.length;
    }
  }
  await browser.close();
  console.log(`screenshots in ${OUT}`);
  process.exit(failed === 0 ? 0 : 1);
})();
