// Browser check of UI-13 points 3 and 4 (Otto, 09.12.2026), with made-up scenes (no backend), at 1920 x 1080, 1280 x 800, 1280 x 360
// and 360 x 740, in the light and the dark theme. It fails when
//   3. "Crop to AOI" or "View whole scene" leaves the results on the map or their panel open, or drops the ticks;
//   4. the actions of the view are not in the block at the bottom of the map in one row (under 900 px: at the top of the sheet of the
//      settings in two rows of three, and the block holds the timeline alone), the block has an "x", a button is cut or leaves the
//      window, the block covers a button at the top right or holds the timeline of the hidden results, the grip of the block lies on or
//      next to its first control (Otto, 10.12.2026: at least 6 px between them); after "Crop to AOI" "Download full scene" is
//      there or "Process" offers "Whole scene"; after "View whole scene" either is missing; "Back to search results" does not close the
//      view, show the results and open their panel; "Process" of a crop has no "Area" (Otto, 10.12.2026);
//   5. three images of a view (Otto, 10.12.2026): their timeline in the second row of the block (above the sheet under 900 px), not in the
//      head of the settings bar, at most 64 px high with a mouse (Otto, 10.12.2026: lower than the timeline of the results); "‹" goes to
//      the image before, "3 / 3" counts.
// A screenshot per window and theme: <OUT>/ui-13-view-<theme>-<size>-<step>.png.
//
//   cd frontend && npm run dev &            # a FRESH dev server (one that saw no edits): the check imports the store
//   node e2e/ui-13-view.cjs                 # BASE=http://localhost:5173 OUT=<directory for the screenshots> ONLY="dark narrow"
//
// Playwright and Chromium are not a dependency of the project (CI does not run this); the cloud session has both.

const { chromium } = require('playwright');
const fs = require('node:fs');
const path = require('node:path');

const BASE = process.env.BASE ?? 'http://localhost:5173';
const OUT = process.env.OUT ?? path.join(require('node:os').tmpdir(), 'earthx-ui-13-view');
const ONLY = process.env.ONLY;
const THEMES = { light: 'normal', dark: 'tech' };
const VIEWPORTS = { large: { width: 1920, height: 1080 }, wide: { width: 1280, height: 800 }, low: { width: 1280, height: 360 }, narrow: { width: 360, height: 740 } };
const DAYS = ['2026-07-03', '2026-07-02', '2026-07-01'];
const AOI = { type: 'Polygon', coordinates: [[[0, 40], [10, 40], [10, 50], [0, 50], [0, 40]]] };
const CROP = ['Back to search results', 'Process', 'Add to layers', 'Add all to layers', 'Download crop'];
const WHOLE = [...CROP, 'Download full scene'];

async function check(browser, theme, size, problems) {
  const fail = (what) => problems.push(what);
  const win = VIEWPORTS[size];
  const narrow = win.width < 900;
  const context = await browser.newContext({ viewport: win, deviceScaleFactor: 1 });
  await context.addInitScript((t) => localStorage.setItem('earthx.theme', t), THEMES[theme]);
  const page = await context.newPage();
  page.setDefaultTimeout(8000);
  page.on('pageerror', (error) => fail(`the page failed: ${error.message.slice(0, 160)}`));
  await page.route('**/*', async (route) => {
    const url = new URL(route.request().url());
    if (url.origin !== BASE) return route.abort();
    if (/^\/(src|@|node_modules|assets)/.test(url.pathname) || url.pathname === '/' || url.pathname.endsWith('.svg')) return route.continue();
    return route.fulfill({ status: 404, contentType: 'application/json', body: '{"detail":"not made up"}' });
  });
  fs.mkdirSync(OUT, { recursive: true });
  const shot = (step) => page.screenshot({ path: path.join(OUT, `ui-13-view-${theme}-${size}-${step}.png`) });
  const state = (expr) => page.evaluate(async (e) => new Function('s', `return ${e}`)((await import('/src/store.ts')).useAppStore.getState()), expr);
  const setState = (patch) => page.evaluate(async (p) => (await import('/src/store.ts')).useAppStore.setState(p), patch);

  await page.goto(BASE);
  await page.evaluate(async ({ days, aoi }) => {
    const { useAppStore } = await import('/src/store.ts');
    const { datasetsFrom } = await import('/src/datasets.ts');
    const { buildSections } = await import('/src/sections.ts');
    const caps = { roi: true, time_range: true, band_math: true, interpolation: true, ml_processing: true, quad_pol: false, single_coverage_product: false };
    const datasets = datasetsFrom([
      {
        id: 'synthetic',
        title: 'Synthetic',
        'earthx:format': 'cog',
        'earthx:license_flags': { tier: 'processing' },
        'earthx:capabilities': caps,
        'earthx:viewer': { group_by: ['datetime'], min_zoom: 0, max_zoom: 14, browse: 'quicklook', quicklook_nodata_max: null, results_group_by: ['datetime'] },
        'earthx:default_render': { title: 'Grey', assets: ['data'], rescale: [[0, 1]], colormap_name: null, expression: null, resampling: 'nearest' },
      },
    ]);
    const features = days.map((d) => ({ id: `S_${d}`, collection: 'synthetic', bbox: [-20, 30, 40, 60], geometry: { type: 'Polygon', coordinates: [[[-20, 30], [40, 30], [40, 60], [-20, 60], [-20, 30]]] }, properties: { datetime: `${d}T10:00:00Z` }, assets: { data: { href: 'https://example.invalid/d.tif', type: 'image/tiff; application=geotiff; profile=cloud-optimized' } } }));
    const { sections } = buildSections(features, datasets.filter((d) => d.viewable), { ignoredFilters: [], ignoredFiltersByCollection: {}, incompleteCollections: [] });
    const open = sections[0];
    useAppStore.setState({
      datasets, sections, openSectionId: open.datasetId, datasetId: open.datasetId, selectedDatasetIds: [open.datasetId], items: open.items, groups: open.groups,
      activeGroupIndex: 0, expandedGroupIndex: 0, selectedIds: [], selectionBlockClosed: false, aoi, resultsOnMap: true, dock: null, flyToView: { center: [5, 45], zoom: 3 },
    });
  }, { days: DAYS, aoi: AOI });

  // The actions of the view, in the block (wide) or at the top of the sheet (narrow); the block with no "x" and no timeline (the results
  // are hidden), clear of the buttons at the top right; every action whole and in the window.
  const viewBlock = async (when, expected) => {
    await page.waitForSelector('.view-actions');
    const seen = await page.evaluate(() => {
      const block = document.querySelector('.selection-block');
      const buttons = [...document.querySelectorAll('.view-actions > *')];
      const boxes = buttons.map((b) => b.getBoundingClientRect());
      const meet = (a, b) => a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom;
      const blockBox = block?.getBoundingClientRect() ?? null;
      const grip = block?.closest('.draggable')?.querySelector(':scope > .drag-grip')?.getBoundingClientRect() ?? null;
      const first = block?.querySelector('button, select')?.getBoundingClientRect() ?? null;
      return {
        gripRoom: grip && first ? Math.round(first.top - grip.bottom) : null,
        inBlock: block?.querySelector('.view-actions') != null,
        inSheet: document.querySelector('aside.inspector .view-actions') !== null,
        covers: blockBox !== null && [...document.querySelectorAll('.top-right button, .maplibregl-ctrl button')].some((b) => meet(b.getBoundingClientRect(), blockBox)),
        names: buttons.map((b) => b.textContent),
        rows: new Set(boxes.map((b) => Math.round(b.top))).size,
        widths: new Set(boxes.map((b) => Math.round(b.width))).size,
        cut: buttons.filter((b) => b.scrollWidth > b.clientWidth + 1 || b.scrollHeight > b.clientHeight + 1).map((b) => b.textContent),
        outside: boxes.some((b) => b.left < 0 || b.top < 0 || b.right > innerWidth + 0.5 || b.bottom > innerHeight + 0.5),
        x: block?.querySelector('.close-x') != null,
        timeline: block?.querySelector('.time-slider') != null,
      };
    });
    if (seen.names.join('|') !== expected.join('|')) fail(`${when}: the actions are ${seen.names.join(', ')}`);
    if (seen.rows !== (narrow ? 2 : 1)) fail(`${when}: the actions are in ${seen.rows} rows`);
    if (seen.widths !== 1) fail(`${when}: the actions are of ${seen.widths} widths`);
    if (seen.cut.length) fail(`${when}: cut: ${seen.cut.join(', ')}`);
    if (seen.outside) fail(`${when}: an action leaves the window`);
    if (seen.x) fail(`${when}: the block of the view has an "x"`);
    if (seen.timeline) fail(`${when}: the timeline of the hidden results is there`);
    if (seen.inBlock === narrow || seen.inSheet !== narrow) fail(`${when}: the actions are ${seen.inBlock ? 'in the block' : ''}${seen.inSheet ? ' in the sheet' : ''}`);
    if (seen.covers) fail(`${when}: the block covers a button of the map`);
    if (seen.gripRoom !== null && seen.gripRoom < 6) fail(`${when}: ${seen.gripRoom} px between the grip and the first control`);
  };
  const area = async () => {
    await page.locator('.view-actions').getByRole('button', { name: 'Process' }).click();
    await page.locator('.processing-panel').waitFor();
    await page.waitForTimeout(300);
    const names = await page.locator('.processing-panel [aria-label="Area"] button').allTextContents();
    await page.locator('.processing-panel .close-x').first().click();
    await page.waitForTimeout(200);
    return names.join('|');
  };

  // 3. "Crop to AOI" hides the results and shuts their panel; the tick stays.
  await page.evaluate(async () => (await import('/src/store.ts')).useAppStore.getState().toggleSelected('S_2026-07-03'));
  if (!narrow) await setState({ dock: 'results' });
  await page.getByRole('button', { name: 'Crop to AOI' }).click();
  await page.waitForTimeout(600);
  if (!(await state('s.focusMode'))) fail('"Crop to AOI" opened no view');
  if (await state('s.resultsOnMap')) fail('"Crop to AOI" left the results on the map');
  if ((await state('s.dock')) === 'results') fail('"Crop to AOI" left the panel of the results open');
  if ((await state('s.selectedIds.join()')) !== 'S_2026-07-03') fail('"Crop to AOI" dropped the tick');
  // 4. The actions of a crop: no "Download full scene", and "Process" has no "Area" (only the AOI is left, Otto 10.12.2026).
  await viewBlock('after "Crop to AOI"', CROP);
  await shot('4-crop');
  const cropArea = await area();
  if (cropArea !== '') fail(`"Process" of the crop has "Area": ${cropArea}`);

  // "Back to search results": the view goes, the results come back and their panel opens.
  await page.locator('.view-actions').getByRole('button', { name: 'Back to search results' }).click();
  await page.waitForTimeout(300);
  if (await state('s.focusMode')) fail('"Back to search results" left the view open');
  if (!(await state('s.resultsOnMap'))) fail('"Back to search results" did not show the results');
  if ((await state('s.dock')) !== 'results') fail('"Back to search results" did not open the panel of the results');
  if ((await page.locator('.view-actions').count()) !== 0) fail('the actions of the view stay after "Back to search results"');
  await shot('6-back');

  // "View whole scene": the same, with "Download full scene" and "Whole scene".
  if (narrow) await setState({ dock: null });
  await page.getByRole('button', { name: 'View whole scene' }).click();
  await page.waitForTimeout(600);
  if (await state('s.resultsOnMap')) fail('"View whole scene" left the results on the map');
  if ((await state('s.dock')) === 'results') fail('"View whole scene" left the panel of the results open');
  await viewBlock('after "View whole scene"', WHOLE);
  await shot('7-whole');
  const wholeArea = await area();
  if (wholeArea !== 'Whole scene|AOI only') fail(`"Process" of the whole scene offers ${wholeArea}`);

  // An image in the layers (Otto, 10.12.2026): "Add to layers" is pressed, green with a tick; a second press takes the layer out.
  await page.evaluate(async () => {
    const { useAppStore, viewImagesOf, shownImageOf } = await import('/src/store.ts');
    const s = useAppStore.getState();
    const image = shownImageOf(viewImagesOf(s), s.shownImage);
    const layer = { id: 'LDONE', name: 'Synthetic', visible: false, opacity: 1, overlays: [], restore: { focusMode: true, downloaded: {}, appliedRender: {}, activeGroupIndex: 0, selectedIds: [], itemIds: [], groupItemIds: [], aoi: null, cropToAoi: false, datasetId: 'synthetic' } };
    useAppStore.setState({ layers: [layer, ...s.layers], viewPins: { [image.key]: layer.id } });
  });
  const pressed = () => page.evaluate(() => {
    const button = [...document.querySelectorAll('.view-actions button')].find((b) => b.textContent === 'Add to layers');
    const probe = document.createElement('span');
    probe.style.color = 'var(--success)';
    button.parentElement.append(probe);
    const success = getComputedStyle(probe).color;
    probe.remove();
    const style = getComputedStyle(button);
    return { done: button.classList.contains('done'), pressed: button.getAttribute('aria-pressed'), tick: button.querySelector('.lucide-check') !== null, opacity: style.opacity, color: style.color, border: style.borderTopColor, success };
  });
  const done = await pressed();
  if (!done.done || done.pressed !== 'true' || !done.tick) fail(`"Add to layers" of an image in the layers is not pressed: ${JSON.stringify(done)}`);
  if (done.opacity !== '1' || done.color !== done.success || done.border !== done.success) fail(`"Add to layers" pressed is not green and full: ${JSON.stringify(done)}`);
  await page.locator('.view-actions').getByRole('button', { name: 'Add to layers', exact: true }).hover();
  await shot('8-added');
  if ((await pressed()).border !== done.success) fail('"Add to layers" pressed is not green under the pointer');
  await page.locator('.view-actions').getByRole('button', { name: 'Add to layers', exact: true }).click();
  await page.waitForTimeout(200);
  if ((await state('s.layers.some((l) => l.id === "LDONE")'))) fail('a second press of "Add to layers" left the layer');
  if ((await pressed()).pressed !== 'false') fail('"Add to layers" stays pressed after its layer went');
  await setState({ layers: [], viewPins: {} });

  // 5. Three images: their timeline in the second row of the block, the date alone in the head.
  await page.locator('.view-actions').getByRole('button', { name: 'Back to search results' }).click();
  await page.evaluate(async (days) => {
    const s = (await import('/src/store.ts')).useAppStore;
    s.setState({ selectedIds: days.map((d) => `S_${d}`), dock: null });
  }, DAYS);
  await page.getByRole('button', { name: 'Crop and merge to AOI' }).click();
  await page.waitForSelector('.selection-block .view-steps .time-slider');
  await page.waitForTimeout(400);
  const steps = await page.evaluate(() => {
    const row = document.querySelector('.selection-block .view-steps');
    const r = row.getBoundingClientRect();
    const sheet = document.querySelector('aside.inspector')?.getBoundingClientRect();
    return {
      after: row.previousElementSibling?.className ?? '',
      select: row.querySelector('select') !== null,
      date: row.querySelector('.time-dates strong')?.textContent,
      count: row.querySelector('.time-count')?.textContent,
      headArrows: document.querySelectorAll('.vc-head .vc-stepper button').length,
      height: Math.round(r.height),
      outside: r.left < 0 || r.top < 0 || r.right > innerWidth + 0.5 || r.bottom > innerHeight + 0.5,
      overSheet: sheet && innerWidth < 900 ? r.bottom <= sheet.top + 0.5 : true,
    };
  });
  if (!narrow && steps.after !== 'view-actions') fail(`the timeline of the images follows ${steps.after}, not the actions`);
  if (steps.select) fail('a dataset to choose for a view of one dataset');
  // The view opens on the open group, the newest day: the last of three.
  if (steps.date !== DAYS[0] || steps.count !== '3 / 3') fail(`the timeline of the images says ${steps.date}, ${steps.count}`);
  if (steps.headArrows !== 0) fail('the head of the settings bar has arrows');
  // Lower than the timeline of the results with a mouse (Otto, 10.12.2026).
  if (!narrow && steps.height > 64) fail(`the timeline of the images is ${steps.height} px high`);
  if (process.env.SHOW_HEIGHT) console.log(`${theme} ${size}: ${steps.height} px`);
  if (steps.outside || !steps.overSheet) fail('the timeline of the images leaves the window or lies under the sheet');
  await shot('8-images');
  await page.locator('.view-steps').getByRole('button', { name: 'Previous time step' }).click();
  if ((await page.locator('.view-steps .time-dates strong').textContent()) !== DAYS[1]) fail('"‹" did not go to the image before');
  if ((await page.locator('.vc-head .vc-step-text').textContent()) !== DAYS[1]) fail('the head does not follow the timeline of the images');

  await context.close();
}

(async () => {
  const browser = await chromium.launch();
  let failed = 0;
  for (const theme of Object.keys(THEMES)) {
    for (const size of Object.keys(VIEWPORTS)) {
      if (ONLY && ONLY !== `${theme} ${size}`) continue;
      const problems = [];
      await check(browser, theme, size, problems).catch((error) => problems.push(`the check broke: ${error.message.split('\n').slice(0, 3).join(' ')}`));
      failed += problems.length ? 1 : 0;
      console.log(`${problems.length ? 'FAIL' : 'ok  '} ${theme} ${size}${problems.length ? '\n     ' + problems.join('\n     ') : ''}`);
    }
  }
  await browser.close();
  process.exit(failed ? 1 : 0);
})();
