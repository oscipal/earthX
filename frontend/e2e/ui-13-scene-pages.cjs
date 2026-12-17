// Browser check of the list of scenes in "Search results" (UI-13 point 8, Otto 17.12.2026, in place of the pages of 09.12.): the list
// scrolls, the head of the open time step stays at its top, and its end loads the next scenes by itself. Made-up scenes of one synthetic
// dataset: six time steps, the newest open with 24 scenes; the search has a token left, and the next batch brings two older time steps.
// In the light and the dark theme, at 1920×1080, 1280×360 and 360×740, it fails when
//   - there are pages, or "Load more", "More scenes may be available." or "No more results available." is there;
//   - the list does not scroll at 1280×360 or 360×740, or a line stands outside the panel;
//   - scrolled, the head of the open time step does not stay at the top of the list;
//   - the next batch is asked for before the list is scrolled to its end, the end does not ask for it once, its time steps do not come
//     into the list, or the end asks again with no token left.
// It writes a screenshot of the scrolled list and of its end after the batch.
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
  await page.waitForSelector('.results-list .result-row');
  await page.waitForTimeout(300);
  const list = page.locator('.results-list');
  // To the end of the list as a person goes there: scrolled where it scrolls, else wheeled down over it.
  const toEnd = async () => {
    if (await list.evaluate((el) => el.scrollHeight > el.clientHeight + 1)) await list.evaluate((el) => el.scrollTo(0, el.scrollHeight));
    else {
      await list.hover();
      await page.mouse.wheel(0, 300);
    }
  };

  if ((await page.locator('.results-panel .scene-pages, .results-panel .dataset-page-count').count()) > 0) problems.push('the list has pages');
  const panelText = await page.locator('.results-panel').textContent();
  if (/Load more|More scenes may be available|No more results available/u.test(panelText)) problems.push('"Load more" or its notes are there');
  const fits = await list.evaluate((el) => {
    const panel = el.closest('.results-panel').getBoundingClientRect();
    const box = el.getBoundingClientRect();
    return { scrolls: el.scrollHeight > el.clientHeight + 1, inside: box.top >= panel.top - 0.5 && box.bottom <= panel.bottom + 0.5 };
  });
  if (size !== 'large' && !fits.scrolls) problems.push('the list does not scroll');
  if (!fits.inside) problems.push('the list stands outside the panel');

  // Scrolled into the open time step, its head stays at the top of the list.
  await list.evaluate((el) => el.scrollBy(0, Math.min(200, el.scrollHeight - el.clientHeight - 40)));
  await page.waitForTimeout(200);
  const stuck = await list.evaluate((el) => {
    const head = el.querySelector('.result-group.active .result-group-row');
    return { scrolled: el.scrollTop, gap: head.getBoundingClientRect().top - el.getBoundingClientRect().top };
  });
  if (stuck.scrolled > 0 && Math.abs(stuck.gap) > 1.5) problems.push(`scrolled by ${stuck.scrolled} px, the head of the open time step is ${Math.round(stuck.gap)} px from the top of the list`);
  await page.screenshot({ path: path.join(OUT, `ui-13-scene-pages-${theme}-${size}-1-scrolled.png`) });

  // The end of the list asks for the next batch by itself, once; its time steps come into the list.
  if (asked !== 0) problems.push(`the next batch was asked for before the end of the list showed (${asked} times)`);
  await toEnd();
  await page.waitForTimeout(800);
  if (asked !== 1) problems.push(`at the end of the list the next batch was asked for ${asked} times`);
  const heads = await page.locator('.result-group-row .rg-label').allTextContents();
  for (const day of ['24', '23']) if (!heads.some((h) => new RegExp(`-${day}$`, 'u').test(h.trim()))) problems.push(`the time step of the ${day}th is not in the list after the batch`);
  await toEnd();
  await page.waitForTimeout(600);
  if (asked !== 1) problems.push(`with no token left the end of the list asked again (${asked} in all)`);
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
