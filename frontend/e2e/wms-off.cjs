// Browser check of the Data catalogue and "Search and area" while WMS is off (A20, `docs/adr/0039-alles-anzeigbare-auf-die-karte.md` §17).
// Made-up answers of the API: `GET /catalogue/display` says `{ wms: false }` (or fails, or says nothing true), and the entries that the API
// would still name as a WMS are in the pool of the answer, so that a front end that hid nothing would show them. In the light and the
// dark theme, at 1280×800 and 360×740; it fails when
//   - the Data catalogue has a group or a row "WMS", or a word "WMS" anywhere in its list, or a group without entries;
//   - "Search and area" has a tile "WMS" or a tile of a single WMS saved in this browser (`earthx.mapimages`, `earthx.wms`), or says "WMS";
//   - an entry that the answer still marks as a WMS has "Add" or "Show on map" (it keeps its link "Source");
//   - the page asks `display: ["wms"]`, or the saved choice of this browser is erased;
//   - with `{ wms: true }` the group "WMS" does not come back first (the switch works both ways);
//   - the page fails or scrolls sideways.
// It writes a screenshot per case.
//
//   cd frontend && npm run dev &            # the dev server; no backend is needed, the answers are made up here
//   node e2e/wms-off.cjs                    # BASE=http://localhost:5173 OUT=<directory for the screenshots>
//
// Playwright and Chromium are not a dependency of the project (CI does not run this); the cloud session has both. The
// screenshots stay out of the repository.

const { chromium } = require('playwright');
const fs = require('node:fs');
const path = require('node:path');

const BASE = process.env.BASE ?? 'http://localhost:5173';
const OUT = process.env.OUT ?? path.join(require('node:os').tmpdir(), 'earthx-wms-off');
const THEMES = { light: 'normal', dark: 'tech' };
const VIEWPORTS = { wide: { width: 1280, height: 800 }, narrow: { width: 360, height: 740 } };
// What the page is told: off, a failure, and an answer that is no `true`; and on, to see that it works both ways.
const SWITCHES = { off: { status: 200, body: { wms: false } }, failing: { status: 503, body: { detail: 'down' } }, 'not true': { status: 200, body: { wms: 'true' } }, on: { status: 200, body: { wms: true } } };

const CAPABILITIES = { roi: true, band_math: true, interpolation: true, ml_processing: true, quad_pol: false, time_range: true, single_coverage_product: false };
const VIEWER = { group_by: ['datetime'], min_zoom: 0, max_zoom: 14, browse: 'quicklook', quicklook_nodata_max: null, results_group_by: ['datetime'] };
const CATEGORIES = [{ id: 'water', title: 'Water and sea' }, { id: 'elevation', title: 'Elevation' }];
const collection = (id, title, category, extra = {}) => ({
  id, type: 'Collection', title, description: `${title}, made up for this check.`, license: 'proprietary', links: [],
  extent: { spatial: { bbox: [[-180, -60, 180, 84]] }, temporal: { interval: [['2015-06-27T10:25:31Z', null]] } },
  providers: [{ name: 'Made-up agency', roles: ['producer'] }], summaries: { gsd: [10] },
  'earthx:category': category, 'earthx:format': 'cog', 'earthx:license_flags': { tier: 'processing', name: 'Made-up licence', url: 'https://example.org/licence' },
  'earthx:capabilities': CAPABILITIES, 'earthx:viewer': VIEWER, 'earthx:search_filters': [],
  'earthx:source': { asset_hosts: ['assets.example.org'], endpoint: 'https://stac.example.org/v1', page_url: `https://viewer.example.org/${id}`, source_collection: id },
  ...extra,
});
const listed = (id, title, category, extra = {}) => collection(id, title, category, {
  'earthx:entry': 'listed', 'earthx:listing': { source_url: `https://data.example.org/${id}`, publisher: 'Example Office', approved_on: '2026-11-10' }, ...extra,
});
const WMS = { kind: 'map_wms', tier: 'display', attribution: 'Example Survey', legend: true, bounds: [6, 47, 15, 55], min_zoom: 0, max_zoom: 18 };
const POOL = [
  collection('relief', 'Relief (made up)', 'elevation'),
  listed('rivers', 'Rivers map (made up)', 'water'),
  listed('lakes', 'Lakes map (made up)', 'water', { 'earthx:display': WMS }),
];

const problems = [];
const fail = (label, what) => problems.push(`${label}: ${what}`);

async function run(browser, theme, viewport, name) {
  const label = `${theme} ${viewport} ${name}`;
  const switchAnswer = SWITCHES[name];
  const context = await browser.newContext({ viewport: VIEWPORTS[viewport] });
  await context.addInitScript(
    ([t, wms]) => {
      localStorage.setItem('earthx.theme', t);
      localStorage.setItem('earthx.mapimages', '1');
      localStorage.setItem('earthx.wms', JSON.stringify(wms));
    },
    [THEMES[theme], [{ id: 'lakes', title: 'Lakes map (made up)' }]],
  );
  const page = await context.newPage();
  page.setDefaultTimeout(8000);
  const asked = [];
  page.on('pageerror', (error) => fail(label, `the page failed: ${error.message.slice(0, 160)}`));
  await page.route('**/*', async (route) => {
    const url = new URL(route.request().url());
    const json = (body, status = 200) => route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) });
    if (url.origin !== BASE) return route.fulfill({ status: 404, body: '' });
    if (/^\/(src|@|node_modules|assets)/.test(url.pathname) || url.pathname === '/' || url.pathname.endsWith('.svg')) return route.continue();
    if (url.pathname === '/catalogue/categories') return json({ categories: CATEGORIES });
    if (url.pathname === '/catalogue/display') return json(switchAnswer.body, switchAnswer.status);
    if (url.pathname === '/catalogue/regions') return json({ regions: [] });
    if (url.pathname === '/stac/collections' && route.request().method() === 'POST') {
      const body = JSON.parse(route.request().postData() ?? '{}');
      asked.push(body);
      let hits = POOL;
      if (Array.isArray(body.display)) hits = hits.filter((c) => c['earthx:display']?.kind === 'map_wms');
      if (body.entry === 'full') hits = hits.filter((c) => c['earthx:entry'] !== 'listed');
      if (body.category) hits = hits.filter((c) => c['earthx:category'] === body.category);
      return json({ collections: hits, links: [], numberMatched: hits.length });
    }
    if (url.pathname === '/stac/collections') return json({ collections: POOL.filter((c) => c['earthx:entry'] !== 'listed'), links: [] });
    return json({ detail: 'not made up' }, 404);
  });
  fs.mkdirSync(OUT, { recursive: true });
  await page.goto(BASE);
  await page.locator('.app-rail').waitFor();
  await page.locator('.dataset-list').waitFor();
  await page.waitForTimeout(300);
  const on = name === 'on';

  const tiles = await page.locator('.dataset-list .dataset-toggle').evaluateAll((els) => els.map((el) => ({ wms: el.classList.contains('map-images') || el.classList.contains('wms-entry'), text: el.textContent })));
  if (on) {
    // The tiles come in pages: where the window is small the single WMS stands on the next one.
    if (!tiles.some((t) => t.wms && t.text === 'WMS')) fail(label, `with the switch on the tile "WMS" is expected, got ${JSON.stringify(tiles)}`);
  } else {
    if (tiles.some((t) => t.wms)) fail(label, `a tile of WMS stands in "Search and area": ${JSON.stringify(tiles.filter((t) => t.wms))}`);
    if (/WMS/.test(await page.locator('.dataset-list').innerText())) fail(label, 'the word "WMS" stands in "Search and area"');
  }

  await page.locator('#rail-catalogue').click();
  await page.locator('#data-catalogue .catalogue-group').first().waitFor();
  await page.waitForTimeout(400);
  const groups = await page.locator('#data-catalogue .catalogue-group').evaluateAll((els) => els.map((el) => el.getAttribute('aria-label')));
  const list = await page.locator('#data-catalogue .catalogue-list').innerText();
  if (on) {
    if (groups[0] !== 'WMS') fail(label, `with the switch on the group "WMS" is first, got ${groups.join(', ')}`);
  } else {
    if (groups.includes('WMS') || /WMS/.test(list)) fail(label, `the catalogue says WMS: ${groups.join(', ')}`);
    if (asked.some((body) => Array.isArray(body.display))) fail(label, 'the page asked for display blocks');
    const lakes = page.locator('#data-catalogue .catalogue-entry', { hasText: 'Lakes map (made up)' }).first();
    const actions = await lakes.locator('.catalogue-action').allTextContents();
    if (actions.join('|') !== 'Source') fail(label, `the entry that still carries a WMS block has [${actions.join(', ')}], expected only "Source"`);
    const kept = await page.evaluate(() => [localStorage.getItem('earthx.mapimages'), localStorage.getItem('earthx.wms')]);
    if (kept[0] !== '1' || !kept[1]?.includes('lakes')) fail(label, `the saved choice of this browser changed: ${JSON.stringify(kept)}`);
  }
  for (const empty of await page.locator('#data-catalogue .catalogue-group').all()) {
    if ((await empty.locator('.catalogue-entry').count()) === 0 && (await empty.locator('.catalogue-more').count()) === 0) fail(label, 'a group stands empty');
  }
  if (await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth)) fail(label, 'the page scrolls sideways');
  await page.screenshot({ path: path.join(OUT, `${label.replace(/ /g, '_')}.png`) });
  await context.close();
  console.log(`ok   ${label}`);
}

(async () => {
  const browser = await chromium.launch();
  for (const theme of Object.keys(THEMES)) {
    for (const viewport of Object.keys(VIEWPORTS)) {
      for (const name of Object.keys(SWITCHES)) await run(browser, theme, viewport, name);
    }
  }
  await browser.close();
  if (problems.length > 0) {
    console.error(problems.join('\n'));
    process.exit(1);
  }
  console.log(`screenshots in ${OUT}`);
})();
