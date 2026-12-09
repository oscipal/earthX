// Browser check of UI-13 PR 1 (Otto, 09.12.2026), with made-up answers of the API, at the standard sizes 1920 x 1080, 1536 x 864,
// 1366 x 768, 1280 x 720 and 360 x 740 and the smaller windows 1280 x 360 and 740 x 360, in the light and the dark theme. It fails when
//   1. "Search and area" has not the four sections Scene name, Area of interest, Datasets, Acquisition date, each with a line above
//      it, or "Clear AOI" does not stand in the row of "Upload AOI" and "Last AOI";
//   2. a scene name searched with no dataset chosen does not find it in every dataset that has it, or a name nobody has leaves
//      results behind or says nothing;
//   6. at a standard size anything in the panel scrolls or is cut, or "Datasets" leaves room for another row while it has more pages;
//      in a smaller window a page of "Datasets" has no row; at any size "Search" is out of the window or a section can be folded;
//   7. the calendar of a date field, with a mouse and with a finger, leaves the window or scrolls;
//  10. the line of the AOI is dashed, or neither its core nor its edge holds 3:1 against the map behind it; its colours do not hold
//      3:1 against the sample backgrounds of the plan (§2; sample colours, not pixels of the basemaps).
// A screenshot per window and theme: <OUT>/ui-13-<theme>-<size>-<step>.png.
//
//   cd frontend && npm run dev &            # a FRESH dev server (one that saw no edits): the check imports the store
//   node e2e/ui-13-search-panel.cjs         # BASE=http://localhost:5173 OUT=<directory for the screenshots> ONLY="dark 1280x360"
//
// Playwright and Chromium are not a dependency of the project (CI does not run this); the cloud session has both.

const { chromium } = require('playwright');
const fs = require('node:fs');
const path = require('node:path');

const BASE = process.env.BASE ?? 'http://localhost:5173';
const OUT = process.env.OUT ?? path.join(require('node:os').tmpdir(), 'earthx-ui-13');
const ONLY = process.env.ONLY;
const THEMES = { light: 'normal', dark: 'tech' };
// The standard sizes, where the panel does not scroll (Otto, 09.12.2026), and two smaller windows, where it may.
const VIEWPORTS = {
  '1920x1080': { width: 1920, height: 1080, standard: true },
  '1536x864': { width: 1536, height: 864, standard: true },
  '1366x768': { width: 1366, height: 768, standard: true },
  '1280x720': { width: 1280, height: 720, standard: true },
  '360x740': { width: 360, height: 740, standard: true },
  '1280x360': { width: 1280, height: 360, standard: false },
  '740x360': { width: 740, height: 360, standard: false },
};
const SECTIONS = ['Scene name', 'Area of interest', 'Datasets', 'Acquisition date'];
// The sample backgrounds of the plan (ui-13 §2).
const SAMPLES = { snow: '#f2f2f2', water: '#0d1f33', forest: '#26331f', field: '#6b7a45', town: '#8c8c8c', desert: '#c9a877', 'middle grey': '#767676', white: '#ffffff', 'dark map': '#04070a' };
const AOI = { type: 'Polygon', coordinates: [[[10.2, 47.2], [10.8, 47.2], [10.8, 47.8], [10.2, 47.8], [10.2, 47.2]]] };

const CAPABILITIES = { roi: true, band_math: true, interpolation: true, ml_processing: true, quad_pol: false, time_range: true, single_coverage_product: false };
const collection = (id, title) => ({
  id, type: 'Collection', title, description: 'made up', license: 'proprietary', links: [], 'earthx:entry': 'full',
  extent: { spatial: { bbox: [[-180, -90, 180, 90]] }, temporal: { interval: [['2015-06-27T00:00:00Z', null]] } },
  'earthx:format': 'cog', 'earthx:license_flags': { tier: 'processing' }, 'earthx:capabilities': CAPABILITIES,
  'earthx:viewer': { group_by: ['datetime'], min_zoom: 0, max_zoom: 14, browse: 'quicklook', quicklook_nodata_max: null, results_group_by: ['datetime'] },
  'earthx:default_render': { title: 'True colour', assets: ['visual'], rescale: [[0, 255]], colormap_name: null, expression: null, resampling: 'nearest' },
});
// Enough datasets for several pages of "Datasets" in every window.
const COLLECTIONS = [
  collection('made-up-a', 'Made up A'), collection('made-up-b', 'Made up B'), collection('made-up-c', 'Made up C'),
  ...Array.from({ length: 21 }, (_, i) => collection(`made-up-${i + 4}`, `Made up ${i + 4}`)),
];
// The name both A and B have; C has none.
const SHARED = 'SCENE_SHARED_20260701';
const item = (id, collectionId) => ({
  type: 'Feature', id, collection: collectionId, bbox: [10, 47, 11, 48],
  geometry: { type: 'Polygon', coordinates: [[[10, 47], [11, 47], [11, 48], [10, 48], [10, 47]]] },
  properties: { datetime: '2026-07-01T10:00:00Z' }, assets: {}, links: [],
});

const hex = (rgb) => `#${rgb.map((c) => c.toString(16).padStart(2, '0')).join('')}`;
function luminance(colour) {
  const channel = (at) => {
    const c = parseInt(colour.slice(at, at + 2), 16) / 255;
    return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  };
  return 0.2126 * channel(1) + 0.7152 * channel(3) + 0.0722 * channel(5);
}
const contrast = (a, b) => {
  const [light, dark] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (light + 0.05) / (dark + 0.05);
};

// The colours of a screenshot along a row, read in the page (no decoder in the project).
async function rowColours(page, png, y, from, to) {
  return page.evaluate(async ({ shot, y, from, to }) => {
    const img = new Image();
    img.src = `data:image/png;base64,${shot}`;
    await img.decode();
    const canvas = document.createElement('canvas');
    canvas.width = img.width;
    canvas.height = img.height;
    const ctx = canvas.getContext('2d');
    ctx.drawImage(img, 0, 0);
    const { data } = ctx.getImageData(from, y, to - from, 1);
    const out = [];
    for (let i = 0; i < data.length; i += 4) out.push([data[i], data[i + 1], data[i + 2]]);
    return out;
  }, { shot: png.toString('base64'), y, from, to });
}

async function check(browser, theme, size) {
  const problems = [];
  const fail = (what) => problems.push(what);
  const { standard, ...viewport } = VIEWPORTS[size];
  const touch = !standard;
  const context = await browser.newContext({ viewport, deviceScaleFactor: 1, hasTouch: touch });
  await context.addInitScript((t) => localStorage.setItem('earthx.theme', t), THEMES[theme]);
  const page = await context.newPage();
  page.setDefaultTimeout(8000);
  page.on('pageerror', (error) => fail(`the page failed: ${error.message.slice(0, 160)}`));
  const searches = [];
  await page.route('**/*', async (route) => {
    const url = new URL(route.request().url());
    const json = (body, status = 200) => route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) });
    if (url.origin !== BASE) return route.abort();
    if (/^\/(src|@|node_modules|assets)/.test(url.pathname) || url.pathname === '/' || url.pathname.endsWith('.svg')) return route.continue();
    if (url.pathname.endsWith('/stac/collections') && route.request().method() === 'GET') return json({ collections: COLLECTIONS, links: [] });
    if (url.pathname.endsWith('/stac/search')) {
      const body = JSON.parse(route.request().postData() ?? '{}');
      searches.push(body);
      const ids = body.ids ?? [];
      const features = ids.includes(SHARED) ? ['made-up-a', 'made-up-b'].map((c) => item(SHARED, c)) : [];
      return json({ type: 'FeatureCollection', features, numberMatched: features.length, numberReturned: features.length, links: [] });
    }
    return json({ detail: 'not made up' }, 404);
  });
  fs.mkdirSync(OUT, { recursive: true });
  const shot = (step) => page.screenshot({ path: path.join(OUT, `ui-13-${theme}-${size}-${step}.png`) });
  const store = (fn, arg) => page.evaluate(fn, arg);
  // At a standard size nothing in the dock scrolls or is cut, and "Datasets" fills the room it has; in a smaller window a page of
  // "Datasets" has at least one row. "Search" is in the window at any size.
  const fits = async (when) => {
    await page.waitForTimeout(200);
    const seen = await page.evaluate(() => {
      const dock = document.querySelector('#dock-controls') ?? document.querySelector('.control-panel');
      const scrolling = [dock, ...dock.querySelectorAll('*')].filter((n) => {
        const s = getComputedStyle(n);
        return /(auto|scroll)/.test(s.overflowY) && n.scrollHeight > n.clientHeight + 1;
      }).map((n) => n.className);
      const body = document.querySelector('.control-body');
      const list = document.querySelector('.dataset-list');
      const grid = getComputedStyle(list);
      const step = parseFloat(grid.gridAutoRows) + parseFloat(grid.rowGap);
      const last = body.lastElementChild.getBoundingClientRect().bottom;
      const spare = body.getBoundingClientRect().bottom - parseFloat(getComputedStyle(body).paddingBottom) - last;
      const pages = Number((document.querySelector('.dataset-pages .dataset-page-count')?.textContent ?? '/ 1').split('/')[1]);
      const search = document.querySelector('.control-footer .btn.primary').getBoundingClientRect();
      return { scrolling, cut: body.scrollHeight - body.clientHeight, spare, step, rows: list.children.length ? new Set([...list.children].map((el) => Math.round(el.getBoundingClientRect().top))).size : 0, pages, search: search.bottom, height: innerHeight };
    });
    if (standard) {
      if (seen.scrolling.length) fail(`${when}: scrolls: ${seen.scrolling.join(', ')}`);
      if (seen.cut > 1) fail(`${when}: the sections are cut by ${seen.cut} px`);
      if (seen.pages > 1 && seen.spare >= seen.step) fail(`${when}: "Datasets" leaves ${Math.round(seen.spare)} px for another row (${seen.step} px)`);
    }
    if (seen.rows < 1) fail(`${when}: a page of "Datasets" has no dataset`);
    if (seen.search > seen.height + 0.5) fail(`${when}: "Search" ends at ${seen.search} px, below the window`);
  };

  await page.goto(BASE);
  await page.waitForSelector('.control-body');
  await page.waitForTimeout(500);

  // 1. Four sections, a line above each; "Clear AOI" in the row of "Upload AOI" and "Last AOI".
  const titles = await page.locator('.control-body > .control-section .control-section-title').allTextContents();
  if (titles.join('|') !== SECTIONS.join('|')) fail(`the sections are ${JSON.stringify(titles)}`);
  const lines = await page.locator('.control-body > .control-section').evaluateAll((els) => els.map((el) => getComputedStyle(el).borderTopStyle));
  if (lines.some((l) => l !== 'solid')) fail(`not every section has a line above it: ${lines.join(', ')}`);
  if (await page.locator('.control-section-head button[aria-expanded]').count()) fail('a section of the panel can be folded');
  const row = await page.locator('.aoi-extras > *').evaluateAll((els) => els.map((el) => ({ text: el.textContent.trim(), top: Math.round(el.getBoundingClientRect().top), bottom: el.getBoundingClientRect().bottom })));
  if (row.map((b) => b.text).join('|') !== 'Upload AOI|Last AOI|Clear AOI') fail(`the row under the tools is ${JSON.stringify(row.map((b) => b.text))}`);
  if (new Set(row.map((b) => b.top)).size !== 1) fail('"Upload AOI", "Last AOI" and "Clear AOI" are not in one row');
  const bodyBottom = await page.locator('.control-body').evaluate((el) => el.getBoundingClientRect().bottom);
  if (standard && row.some((b) => b.bottom > bodyBottom + 0.5)) fail('"Clear AOI" is cut at the foot of the panel');
  await shot('1-sections');

  // 6. At a standard size nothing scrolls, also with an AOI and with dates; "Datasets" takes the room that is left.
  await fits('at first');
  await store(async (aoi) => (await import('/src/store.ts')).useAppStore.setState({ aoi, dateFrom: '2026-03-15', dateTo: '2026-04-01' }), AOI);
  await fits('with an AOI and dates');
  await shot('6-fits');

  // 7. The calendar: in the window, without scrolling, with a mouse and (smaller windows) with a finger.
  const icon = page.locator('.date-row .date-icon-btn').first();
  await icon.scrollIntoViewIfNeeded();
  if (touch) await icon.tap().catch(() => icon.click());
  else await icon.click();
  const popup = page.locator('.day-calendar-popup');
  await popup.waitFor();
  const box = await popup.boundingBox();
  const { width, height } = VIEWPORTS[size];
  if (box.x < 0 || box.y < 0 || box.x + box.width > width + 0.5 || box.y + box.height > height + 0.5) fail(`the calendar leaves the window: ${JSON.stringify(box)}`);
  if (await popup.evaluate((el) => el.scrollHeight > el.clientHeight + 1)) fail('the calendar scrolls');
  await fits('with the calendar open');
  await shot('7-calendar');
  await page.keyboard.press('Escape');
  await page.mouse.click(width - 5, height - 5);
  await page.waitForTimeout(150);

  // 2. A scene name with no dataset chosen: every dataset that has it; a name nobody has: no results, and a message.
  await store(async () => (await import('/src/store.ts')).useAppStore.setState({ selectedDatasetIds: [], datasetId: null, wmsPickedIds: [], mapImagesPicked: false, error: null }));
  await page.locator('#scene-name-input').fill(SHARED);
  searches.length = 0;
  await page.locator('.control-footer .btn.primary').click();
  await page.waitForTimeout(800);
  const asked = searches.filter((b) => (b.ids ?? []).includes(SHARED));
  if (asked.length !== 1 || 'collections' in asked[0]) fail(`the name was asked ${JSON.stringify(searches)}, not once without collections`);
  const found = await store(async () => (await import('/src/store.ts')).useAppStore.getState().sections.map((s) => `${s.datasetId}:${s.items.length}`));
  if (found.join('|') !== 'made-up-a:1|made-up-b:1') fail(`the name found ${JSON.stringify(found)}, not one scene in A and one in B`);
  await shot('2-found');
  await store(async () => (await import('/src/store.ts')).useAppStore.setState({ dock: 'controls' }));
  await page.waitForTimeout(200);
  await page.locator('#scene-name-input').fill('SCENE_NOBODY_HAS');
  await page.locator('.control-footer .btn.primary').click();
  await page.waitForTimeout(800);
  const after = await store(async () => {
    const s = (await import('/src/store.ts')).useAppStore.getState();
    return { sections: s.sections.length, error: s.error };
  });
  if (after.sections !== 0) fail(`a name nobody has left ${after.sections} sections of results`);
  if (!/No scene named "SCENE_NOBODY_HAS"/.test(after.error ?? '')) fail(`a name nobody has says ${JSON.stringify(after.error)}`);
  await store(async () => (await import('/src/store.ts')).useAppStore.setState({ sceneNameQuery: '', error: null, dock: null }));

  // 10. The line of the AOI on the map: solid, and 3:1 with its core or its edge against the map behind it.
  await store(async (aoi) => {
    const { useAppStore } = await import('/src/store.ts');
    useAppStore.setState({ aoi: null });
    useAppStore.getState().setAoi(aoi);
    useAppStore.getState().flyTo([10.2, 47.2, 10.8, 47.8]);
  }, AOI);
  await page.waitForTimeout(2500);
  const canvas = await page.locator('.maplibregl-canvas').boundingBox();
  const png = await page.screenshot();
  const y = Math.round(canvas.y + canvas.height / 2);
  const centre = Math.round(canvas.x + canvas.width / 2);
  const across = await rowColours(page, png, y, Math.round(canvas.x) + 2, centre);
  const isCore = ([r, g, b]) => r < 90 && g > 170 && b > 200;
  const at = across.map(isCore).lastIndexOf(true);
  if (at < 0) fail('no line of the AOI found left of the middle of the map');
  else {
    const core = hex(across[at]);
    const window = across.slice(Math.max(0, at - 4), at + 5);
    const edge = hex(window.reduce((dark, c) => (luminance(hex(c)) < luminance(hex(dark)) ? c : dark)));
    const outside = hex(across[Math.max(0, at - 10)]);
    const best = Math.max(contrast(core, outside), contrast(edge, outside));
    if (best < 3) fail(`the line holds ${best.toFixed(2)}:1 against the map (${outside}), core ${core}, edge ${edge}`);
    if (contrast(core, edge) < 3) fail(`core ${core} and edge ${edge} stand only ${contrast(core, edge).toFixed(2)}:1 apart`);
    // Solid: along the left side of the rectangle every pixel of the column is the core.
    const column = await page.evaluate(async ({ shot, x, top, bottom }) => {
      const img = new Image();
      img.src = `data:image/png;base64,${shot}`;
      await img.decode();
      const c = document.createElement('canvas');
      c.width = img.width;
      c.height = img.height;
      const ctx = c.getContext('2d');
      ctx.drawImage(img, 0, 0);
      const { data } = ctx.getImageData(x, top, 1, bottom - top);
      const out = [];
      for (let i = 0; i < data.length; i += 4) out.push([data[i], data[i + 1], data[i + 2]]);
      return out;
    }, { shot: png.toString('base64'), x: Math.round(canvas.x) + 2 + at, top: y - 20, bottom: y + 20 });
    const gaps = column.filter((c) => !isCore(c)).length;
    if (gaps > 2) fail(`the line of the AOI has ${gaps} of 40 pixels without the core: dashed?`);
  }
  const colours = await store(async () => {
    const { AOI_CORE, AOI_EDGE } = await import('/src/aoiLine.ts');
    return { core: AOI_CORE, edge: AOI_EDGE };
  });
  for (const [name, background] of Object.entries(SAMPLES)) {
    const best = Math.max(contrast(colours.core, background), contrast(colours.edge, background));
    if (best < 3) fail(`the line holds only ${best.toFixed(2)}:1 against ${name} (${background})`);
  }
  await shot('10-aoi');

  await context.close();
  return problems;
}

(async () => {
  const browser = await chromium.launch();
  let failed = 0;
  for (const theme of Object.keys(THEMES)) {
    for (const size of Object.keys(VIEWPORTS)) {
      if (ONLY && ONLY !== `${theme} ${size}`) continue;
      const problems = await check(browser, theme, size).catch((error) => [`the check broke: ${error.message.split('\n').slice(0, 3).join(' ')}`]);
      failed += problems.length ? 1 : 0;
      console.log(`${problems.length ? 'FAIL' : 'ok  '} ${theme} ${size}${problems.length ? '\n     ' + problems.join('\n     ') : ''}`);
    }
  }
  await browser.close();
  process.exit(failed ? 1 : 0);
})();
