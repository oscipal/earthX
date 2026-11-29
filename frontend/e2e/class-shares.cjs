// Browser check of the shares of the classes in the AOI (M5-16): ESA WorldCover 2021 as the registry writes it
// (`band-look-collections.json`) with made-up scenes and measures. In the light and the dark theme, at 1280×800 and 360×740, it fails when
//   - the view cropped to an AOI does not ask the area in the band's own type (`uint8`), or does not list each class counted with its
//     share and km², largest first, in the colour of the registry;
//   - nodata counts (the shares do not add up to 100 % although half the area is nodata);
//   - a point does not show the class of its pixel alone, without share or area;
//   - the shares make the settings scroll, or a row is cut off at the right or reaches out of the window; where not every row fits, the
//     last one is not "Other" with the rest in its tooltip (the narrow sheet scrolls on main already, without the shares: there they
//     only must not fold into "Other", which would not end it);
//   - the statistics of a job result masked by classes do not list the classes left, in the same form.
// It writes a screenshot per case.
//
//   cd frontend && npm run dev &            # the dev server; no backend is needed, the answers are made up here
//   node e2e/class-shares.cjs               # BASE=http://localhost:5173 OUT=<directory for the screenshots>
//
// Playwright and Chromium are not a dependency of the project (CI does not run this); the cloud session has both. The
// screenshots stay out of the repository.

const { chromium } = require('playwright');
const fs = require('node:fs');
const path = require('node:path');

const BASE = process.env.BASE ?? 'http://localhost:5173';
const OUT = process.env.OUT ?? path.join(require('node:os').tmpdir(), 'earthx-class-shares');
const COLLECTION = JSON.parse(fs.readFileSync(path.join(__dirname, 'band-look-collections.json'), 'utf8'))['esa-worldcover-2021'];
const DESCRIPTION = JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'src', 'fixtures', 'processes', 'sentinel-2-c1-l2a.json'), 'utf8'));
const THEMES = { light: 'normal', dark: 'tech' };
const VIEWPORTS = { wide: { width: 1280, height: 800 }, narrow: { width: 360, height: 740 } };
const CLASSES = COLLECTION['earthx:bands'][0]['classification:classes'];
const COG = 'image/tiff; application=geotiff; profile=cloud-optimized';
const ASSETS = { map: { href: 'https://data.example.org/map.tif', type: COG, roles: ['data'], 'raster:bands': [{ data_type: 'uint8', nodata: 0 }] } };
const AOI = { type: 'Polygon', coordinates: [[[10.2, 46.2], [10.4, 46.2], [10.4, 46.4], [10.2, 46.4], [10.2, 46.2]]] };
const POINT = { type: 'Point', coordinates: [10.3, 46.3] };
const RESULT = 'ZyXwVuTsRqPoNmLkJiHg_-';
const JOB = 'AbCdEfGhIjKlMnOpQrSt_-';

// Every class but snow and ice counted, over an area half of which is nodata; 100 m² a pixel.
const COUNTS = [[10, 3400], [20, 600], [30, 1500], [40, 900], [50, 1200], [60, 300], [80, 1200], [90, 400], [95, 80], [100, 20]];
const VALID = COUNTS.reduce((sum, [, n]) => sum + n, 0);
const edges = Array.from({ length: 65 }, (_, i) => 10 + (90 * i) / 64);
const statistics = (counts, total) => ({
  count: total, valid_percent: (100 * total) / (2 * total), minimum: counts[0][0], maximum: counts.at(-1)[0],
  histogram: [edges.slice(0, -1).map((low, i) => counts.filter(([v]) => v >= low && (v < edges[i + 1] || i === 63)).reduce((s, [, n]) => s + n, 0)), edges],
  value_counts: counts, pixel_area_m2: 100,
});
const POINT_STATISTICS = { count: 1, valid_percent: 100, minimum: 80, maximum: 80, histogram: [[1], [80, 81]], value_counts: [[80, 1]], pixel_area_m2: 100 };
// The result masked by classes: tree cover hidden (M5-62 §13.1), so it is neither in its classes nor counted.
const LEFT = COUNTS.filter(([v]) => v !== 10);
const LEFT_CLASSES = CLASSES.filter((c) => c.value !== 10);

const rgb = (hex) => `rgb(${parseInt(hex.slice(1, 3), 16)}, ${parseInt(hex.slice(3, 5), 16)}, ${parseInt(hex.slice(5, 7), 16)})`;

async function open(browser, theme, viewport, problems) {
  const context = await browser.newContext({ viewport: VIEWPORTS[viewport] });
  await context.addInitScript((t) => localStorage.setItem('earthx.theme', t), THEMES[theme]);
  const page = await context.newPage();
  page.on('pageerror', (error) => problems.push(`the page failed: ${error.message.slice(0, 200)}`));
  const orders = [];
  await page.route('**/*', async (r) => {
    const url = new URL(r.request().url());
    const json = (body, status = 200) => r.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) });
    if (url.origin !== BASE) return r.fulfill({ status: 404, body: '' });
    if (/^\/(src|@|node_modules|assets|e2e)/.test(url.pathname) || url.pathname === '/' || url.pathname.endsWith('.svg')) return r.continue();
    if (url.pathname === '/colormaps') return json({ groups: [] });
    if (url.pathname.includes('/tiles/')) return r.fulfill({ status: 404, body: '' });
    if (url.pathname === `/collections/${COLLECTION.id}/statistics` && r.request().method() === 'POST') {
      const order = JSON.parse(r.request().postData() ?? '{}');
      orders.push(order);
      const stats = order.aoi?.type === 'Point' ? POINT_STATISTICS : statistics(COUNTS, VALID);
      return json({ bands: [{ name: 'map', statistics: stats }], exact: true, factor: 1 });
    }
    if (url.pathname === `/results/${RESULT}/statistics`) return json({ bands: [{ name: 'map', data_type: 'uint8', statistics: statistics(LEFT, VALID - 3400) }] });
    if (url.pathname.endsWith('/statistics')) return json({ b1: { count: 900, min: 10, max: 100, histogram: statistics(COUNTS, VALID).histogram } });
    if (url.pathname === '/processing/processes/recipe') return json(DESCRIPTION);
    if (url.pathname === `/processing/jobs/${JOB}`) return json({ jobID: JOB, status: 'successful', message: '', progress: 100, expires: new Date(Date.now() + 86_400_000).toISOString() });
    if (url.pathname === `/processing/jobs/${JOB}/results`) {
      const band = { name: 'map', 'classification:classes': LEFT_CLASSES, 'earthx:source_values': true, statistics: { count: VALID - 3400, minimum: 20, maximum: 100, percentile_2: 20, percentile_98: 100 } };
      return json({
        result: { href: `/processing/jobs/${JOB}/results/result.tif`, type: COG, width: 100, length: 4e5, properties: { bands: [band] } },
        tiles: { href: `/results/${RESULT}/WebMercatorQuad/tilejson.json` },
      });
    }
    if (url.pathname === `/results/${RESULT}/WebMercatorQuad/tilejson.json`) return json({ bounds: [10, 46, 11, 47], minzoom: 0, maxzoom: 19, data_type: 'uint8', tiles: [] });
    return r.fulfill({ status: 404, body: '' });
  });
  await page.goto(BASE);
  await page.locator('.app-rail').waitFor();
  await page.evaluate(async () => {
    window.appStore = (await import('/src/store.ts')).useAppStore;
    window.processingStore = (await import('/src/processingStore.ts')).useProcessingStore;
  });
  // The page restores the jobs of its tab at the start; what is set before that is lost.
  await page.waitForTimeout(1200);
  return { context, page, orders };
}

// The view of the one scene, cropped to `aoi`, opened as "View full selection" does.
async function openView(page, aoi) {
  await page.evaluate(async ({ collection, assets, aoi }) => {
    const { useAppStore } = await import('/src/store.ts');
    const { datasetsFrom } = await import('/src/datasets.ts');
    const geometry = { type: 'Polygon', coordinates: [[[10, 46], [11, 46], [11, 47], [10, 47], [10, 46]]] };
    const item = { id: 'wc-scene', collection: collection.id, bbox: [10, 46, 11, 47], geometry, properties: { datetime: '2021-01-01T00:00:00Z', start_datetime: '2021-01-01T00:00:00Z' }, assets };
    useAppStore.setState({
      datasets: datasetsFrom([collection]), datasetId: collection.id, items: [item], groups: [{ key: ['a'], label: '2021', items: [item] }],
      activeGroupIndex: 0, selectedIds: [item.id], aoi, layers: [], resultsAt: 0, focusMode: false, error: null, notice: null, cropToAoi: true,
    });
    await useAppStore.getState().enterFocus(true, false);
  }, { collection: COLLECTION, assets: ASSETS, aoi });
  await page.locator('.viewer-controls').waitFor();
  await page.locator('.inspector .class-shares').waitFor({ timeout: 8000 }).catch(() => {});
  await page.waitForTimeout(400);
}

const rowsOf = (page) =>
  page.locator('.inspector:not([hidden]) .class-shares li').evaluateAll((items) =>
    items.map((li) => ({
      cells: [...li.children].map((cell) => cell.textContent),
      colour: li.querySelector('.class-swatch')?.style.background ?? null,
      cut: [...li.children].some((cell) => cell.scrollWidth > cell.clientWidth + 1 && !cell.classList.contains('share-name')),
      right: Math.max(...[...li.children].map((cell) => cell.getBoundingClientRect().right)),
    })),
  );
const nameOf = (value) => CLASSES.find((c) => c.value === value).title;
const colourOf = (value) => rgb(`#${CLASSES.find((c) => c.value === value).color_hint}`);
const percentOf = (count, total) => (count / total < 0.005 ? '<1%' : `${Math.round((100 * count) / total)}%`);

// The rows against the counts: largest first, each class in its colour with its share; the last "Other" where not all fit.
async function checkRows(page, counts, say) {
  const rows = await rowsOf(page);
  const total = counts.reduce((sum, [, n]) => sum + n, 0);
  const wanted = [...counts].sort((a, b) => b[1] - a[1] || a[0] - b[0]);
  if (rows.length === 0) return say('no shares of the classes');
  const other = rows.at(-1).cells[1] === 'Other';
  if (!other && rows.length !== wanted.length) say(`${rows.length} rows for ${wanted.length} classes, without "Other"`);
  const listed = other ? rows.slice(0, -1) : rows;
  listed.forEach((row, i) => {
    const [value, count] = wanted[i];
    if (row.cells[1] !== nameOf(value) || row.cells[2] !== percentOf(count, total) || !row.cells[3].endsWith('m²')) say(`row ${i + 1} is ${JSON.stringify(row.cells)}, not ${nameOf(value)} ${percentOf(count, total)}`);
    if (row.colour !== colourOf(value)) say(`${nameOf(value)} is in ${row.colour}, not in the colour of the registry`);
  });
  if (other) {
    const tip = await page.locator('.inspector:not([hidden]) .class-shares .share-name').last().getAttribute('data-tip');
    const rest = wanted.slice(listed.length).map(([value]) => nameOf(value));
    if (!rest.every((name) => tip?.includes(name))) say(`"Other" does not name ${rest.join(', ')} in its tooltip`);
  }
  const width = await page.evaluate(() => window.innerWidth);
  if (rows.some((row) => row.cut || row.right > width)) say('a row is cut off or reaches out of the window');
  const sum = listed.reduce((s, row) => s + Number.parseFloat(row.cells[2].replace('<', '')), 0);
  if (!other && Math.abs(sum - 100) > listed.length) say(`the shares add up to ${sum}%, nodata counted?`);
}

// Whether the shares make the settings scroll: they scroll with them, and not without them. Where the body scrolls without them too (the
// narrow sheet, as on main), every row must stay: "Other" would not end it.
const scrollsBy = (page) =>
  page.locator('.inspector:not([hidden]) .insp-body').first().evaluate((el) => {
    const list = el.querySelector('.class-shares');
    const over = () => el.scrollHeight - el.clientHeight > 1;
    const now = over();
    if (!list) return now ? 'scrolls' : null;
    list.style.display = 'none';
    const without = over();
    list.style.display = '';
    if (now && !without) return 'scrolls';
    if (without && list.querySelector('.share-name')?.closest('ul')?.lastElementChild?.textContent?.startsWith('Other')) return 'folds although that cannot help';
    return null;
  }).catch(() => null);

async function checkResult(page, say) {
  await page.evaluate(async ({ collection, job }) => {
    const { useAppStore } = await import('/src/store.ts');
    const { useProcessingStore } = await import('/src/processingStore.ts');
    const { datasetsFrom } = await import('/src/datasets.ts');
    const { jobEntry } = await import('/src/fixtures/jobEntries.ts');
    useAppStore.getState().exitFocus();
    useAppStore.setState({ datasets: datasetsFrom([collection]), datasetId: collection.id, layers: [], resultsAt: 0, focusMode: false, downloaded: {} });
    useProcessingStore.getState().ensureDescription(collection.id);
    const order = {
      recipe_version: 2,
      inputs: [{ name: 'land', dataset: collection.id, groups: [['wc-scene']] }],
      aoi: { type: 'Polygon', coordinates: [[[10.2, 46.2], [10.4, 46.2], [10.4, 46.4], [10.2, 46.4], [10.2, 46.2]]] },
      steps: [{ op: 'mask', op_version: 2, params: { source: 'map', classes: [10] } }],
      output: { kind: 'raster', format: 'cog', dtype: 'uint8', bands: ['map'] },
    };
    useProcessingStore.setState({ jobs: [jobEntry(1, { jobID: job, expires: new Date(Date.now() + 86_400_000).toISOString(), phase: 'active', title: 'Without trees', order })] });
  }, { collection: COLLECTION, job: JOB });
  await page.evaluate(async (job) => (await import('/src/processingStore.ts')).useProcessingStore.getState().followJob(job), JOB);
  await page.waitForFunction(() => (window.processingStore.getState().jobs[0]?.bands?.length ?? 0) === 1, null, { timeout: 15000 }).catch(() => say('result: the job did not finish'));
  await page.evaluate(async (job) => {
    const { useAppStore } = await import('/src/store.ts');
    const { useProcessingStore } = await import('/src/processingStore.ts');
    await useProcessingStore.getState().showResultOnMap(job);
    useAppStore.getState().selectLayer(useAppStore.getState().layers[0].id);
  }, JOB);
  await page.locator('.inspector:not([hidden]) .class-shares').waitFor({ timeout: 8000 }).catch(() => {});
  await page.waitForTimeout(400);
  await checkRows(page, LEFT, (text) => say(`result: ${text}`));
  if ((await rowsOf(page)).some((row) => row.cells[1] === nameOf(10))) say('result: tree cover is listed although the job hid it');
  const result = await scrollsBy(page);
  if (result) say(`result: the shares ${result}`);
}

async function check(browser, theme, viewport) {
  const problems = [];
  const { context, page, orders } = await open(browser, theme, viewport, problems);
  const name = `${theme} ${viewport}`;
  const say = (text) => problems.push(`${name}: ${text}`);

  await openView(page, AOI);
  const order = orders.at(-1);
  if (!order) say('the view did not ask for the statistics of the area');
  else if (order.output?.dtype !== 'uint8') say(`the area is asked in ${order.output?.dtype}, not in the band's own uint8`);
  await checkRows(page, COUNTS, say);
  const view = await scrollsBy(page);
  if (view) say(`the shares ${view}`);
  await page.screenshot({ path: path.join(OUT, `class-shares-view-${theme}-${viewport}.png`) });

  await page.evaluate(() => window.appStore.getState().exitFocus());
  await openView(page, POINT);
  const pixel = await rowsOf(page);
  if (pixel.length !== 1 || pixel[0].cells[1] !== nameOf(80) || pixel[0].cells[2] !== '80' || pixel[0].cells[3] !== '' || pixel[0].colour !== colourOf(80)) say(`the point shows ${JSON.stringify(pixel.map((row) => row.cells))}, not the class of its pixel`);
  await page.screenshot({ path: path.join(OUT, `class-shares-point-${theme}-${viewport}.png`) });

  await checkResult(page, say);
  await page.screenshot({ path: path.join(OUT, `class-shares-result-${theme}-${viewport}.png`) });
  await context.close();
  return problems;
}

(async () => {
  fs.mkdirSync(OUT, { recursive: true });
  const browser = await chromium.launch();
  const all = [];
  for (const theme of Object.keys(THEMES)) for (const viewport of Object.keys(VIEWPORTS)) all.push(...(await check(browser, theme, viewport)));
  await browser.close();
  console.log(all.length === 0 ? `ok: the shares of the classes in the view, at a point and in a result (light and dark, 1280×800, 360×740); screenshots in ${OUT}` : `FAIL\n${all.join('\n')}`);
  process.exit(all.length === 0 ? 0 : 1);
})();
