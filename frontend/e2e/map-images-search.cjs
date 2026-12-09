// Browser check of "WMS" in the search (A12b PR 1, A12e, `docs/plans/anzeige/a12-anzeige-in-der-suche.md` §5, §10d). Made-up listed entries with a
// WMS block, in the light and the dark theme, at 1280×800, 1280×360 and 360×740; it fails when
//   - "WMS" is not the first tile of "Search and area", or is not drawn like a dataset, or the row "WMS" of the Data catalogue does not
//     take it out and bring it back;
//   - a search with it alone and an AOI does not ask `POST /stac/collections` with `display: ["wms"]` and no `ids`, or puts the AOI in an address;
//   - a single WMS added in the Data catalogue (A12e) is not a tile with the mark "WMS", or a search with it alone does not ask by its `ids`;
//   - the panel "Search results" does not open with the section, its head "WMS by fit", the pages "1 / n" and rows with title,
//     publisher, time extent, the mark "WMS", "No legend" only where the block has no legend, and the link "Source" at the end;
//   - a row has a picture, Process or a download; a click on "Source" chooses the row; an entry without a time extent is not kept or has no
//     reason in its tooltip;
//   - the section or the panel scrolls, a row leaves the window, or the page asks a host of the source or a tile of an entry that is not chosen;
//   - the pages do not turn, a click on a row does not choose it, an empty answer has no text of what to do, or "Retry" after a failed
//     first batch does not bring the rows;
//   - the page fails.
// It writes a screenshot per case.
//
//   cd frontend && npm run dev &            # the dev server; no backend is needed, the answers are made up here
//   node e2e/map-images-search.cjs          # BASE=http://localhost:5173 OUT=<directory for the screenshots>
//
// Playwright and Chromium are not a dependency of the project (CI does not run this); the cloud session has both. The
// screenshots stay out of the repository.

const { chromium } = require('playwright');
const fs = require('node:fs');
const path = require('node:path');

const BASE = process.env.BASE ?? 'http://localhost:5173';
const OUT = process.env.OUT ?? path.join(require('node:os').tmpdir(), 'earthx-map-images-search');
const THEMES = { light: 'normal', dark: 'tech' };
const VIEWPORTS = { wide: { width: 1280, height: 800 }, low: { width: 1280, height: 360 }, narrow: { width: 360, height: 740 } };

const listed = (n, extra = {}) => ({
  id: `map-${String(n).padStart(2, '0')}`, type: 'Collection', title: `Map ${n} of a made-up river basin with a rather long title to be cut`, description: 'Made up.', license: 'other',
  links: [{ rel: 'via', href: `https://data.example.org/${n}` }],
  extent: { spatial: { bbox: [[11.2, 48.2, 11.6, 48.4]] }, temporal: { interval: [['2019-01-01T00:00:00Z', '2023-12-31T23:59:59Z']] } },
  'earthx:entry': 'listed', 'earthx:category': 'water',
  'earthx:listing': { source_url: `https://data.example.org/${n}`, publisher: 'Example Office', approved_on: '2026-11-10' },
  'earthx:display': { kind: 'map_wms', tier: 'display', attribution: 'Example Survey', legend: false, bounds: [11.2, 48.2, 11.6, 48.4], min_zoom: 0, max_zoom: 18 },
  ...extra,
});
const NO_PERIOD = { extent: { spatial: { bbox: [[11.2, 48.2, 11.6, 48.4]] }, temporal: { interval: [[null, null]] } } };
const WITH_LEGEND = { 'earthx:display': { kind: 'map_wms', tier: 'display', attribution: 'Example Survey', legend: true, bounds: [11.2, 48.2, 11.6, 48.4], min_zoom: 0, max_zoom: 18 } };
const ENTRIES = Array.from({ length: 25 }, (_, i) => listed(i + 1, i === 1 ? NO_PERIOD : i === 2 ? WITH_LEGEND : {}));

const overlap = (a, b) => a.x < b.x + b.width - 0.5 && b.x < a.x + a.width - 0.5 && a.y < b.y + b.height - 0.5 && b.y < a.y + a.height - 0.5;
const inWindow = (box, size) => box.x >= -0.5 && box.y >= -0.5 && box.x + box.width <= size.width + 0.5 && box.y + box.height <= size.height + 0.5;

// A section of "Search and area" that the window folded is opened at its head (UI-13, F8 = 1).
async function openSection(page, title) {
  const head = page.locator(`.control-section-head button[aria-label="${title}"]`);
  if ((await head.getAttribute('aria-expanded')) === 'false') await head.click();
}

// What the made-up API answers: `fail` first batches are refused, `empty` answers no entry.
async function check(browser, theme, viewport, mode) {
  const problems = [];
  const size = VIEWPORTS[viewport];
  const asked = [];
  const posts = [];
  let failures = mode === 'error' ? 1 : 0;
  const context = await browser.newContext({ viewport: size });
  await context.addInitScript(([t, single]) => {
    localStorage.setItem('earthx.theme', t);
    if (single) localStorage.setItem('earthx.wms', JSON.stringify([{ id: 'map-01', title: 'Map 1 (added)' }]));
  }, [THEMES[theme], mode === 'single']);
  const page = await context.newPage();
  page.on('pageerror', (error) => problems.push(`the page failed: ${error.message.slice(0, 200)}`));
  await page.route('**/*', async (r) => {
    const url = new URL(r.request().url());
    const json = (body, status = 200) => r.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) });
    if (url.origin !== BASE) {
      if (url.host.endsWith('example.org')) asked.push(`source ${url.host}`);
      return r.fulfill({ status: 404, body: '' });
    }
    if (/^\/(src|@|node_modules|assets)/.test(url.pathname) || url.pathname === '/' || url.pathname.endsWith('.svg')) return r.continue();
    if (url.pathname.startsWith('/listed/')) {
      asked.push(url.pathname);
      return r.fulfill({ status: 404, body: '' });
    }
    if (url.pathname === '/stac/collections' && r.request().method() === 'POST') {
      const body = JSON.parse(r.request().postData() ?? '{}');
      posts.push({ url: r.request().url(), body });
      if (!body.display) return json({ collections: [], links: [], numberMatched: 0 });
      if (failures > 0) {
        failures -= 1;
        return json({ detail: 'made up' }, 503);
      }
      const hits = mode === 'empty' ? [] : ENTRIES;
      return json({ collections: hits, links: [], numberReturned: hits.length, numberMatched: hits.length, 'earthx:order': 'fit' });
    }
    if (url.pathname === '/stac/collections') return json({ collections: [], links: [] });
    if (url.pathname === '/catalogue/categories') return json({ categories: [{ id: 'water', title: 'Water and sea' }] });
    if (url.pathname === '/catalogue/regions') return json({ regions: [] });
    if (url.pathname === '/colormaps') return json({ groups: [] });
    return json({ detail: 'not made up' }, 404);
  });
  await page.goto(BASE);
  await page.locator('.app-rail').waitFor();
  await page.waitForTimeout(400);

  // The row "WMS" of the Data catalogue (F1, A12e): "Remove" takes the tile out of "Search and area", "Add" brings it back.
  if (mode === 'ok') {
    await page.locator('#rail-catalogue').click();
    const row = page.locator('section[aria-label="WMS"] .catalogue-entry').first().locator('.catalogue-action');
    await row.waitFor({ timeout: 5000 }).catch(() => problems.push('the Data catalogue has no row "WMS"'));
    if ((await row.count()) === 1) {
      await row.click();
      if (await page.locator('.dataset-list .dataset-toggle.map-images').count()) problems.push('"Remove" left the tile in "Search and area"');
      if ((await row.textContent())?.trim() !== 'Add') problems.push('the row does not offer "Add" after "Remove"');
      await row.click();
    }
    await page.evaluate(async () => (await import('/src/store.ts')).useAppStore.setState({ catalogueOpen: false }));
    // The group "WMS" asked for its entries; only the search below counts.
    posts.length = 0;
  }

  // The tile: first among the tiles of "Search and area", drawn like a dataset.
  await openSection(page, 'Datasets');
  const tile = page.locator('.dataset-list .dataset-toggle.map-images');
  if ((await tile.count()) !== 1) problems.push('there is no tile "WMS"');
  else {
    const first = await page.locator('.dataset-list > *').first().evaluate((el) => el.classList.contains('map-images'));
    if (!first) problems.push('"WMS" is not the first tile');
    if ((await tile.textContent())?.trim() !== 'WMS') problems.push(`the tile reads ${await tile.textContent()}`);
    if (await tile.evaluate((el) => el.hasAttribute('data-tip') || el.hasAttribute('title'))) problems.push('the tile has a tooltip');
    if (mode !== 'single') {
      await tile.click();
      if ((await tile.getAttribute('aria-pressed')) !== 'true') problems.push('the tile is not pressed after a click');
    }
  }
  // A single WMS (A12e): its own tile with the mark "WMS", picked alone.
  if (mode === 'single') {
    const single = page.locator('.dataset-list .dataset-toggle.wms-entry');
    if ((await single.count()) !== 1) problems.push('there is no tile of the single WMS');
    else {
      if ((await single.locator('.badge').textContent())?.trim() !== 'WMS') problems.push('the tile of the single WMS has no mark "WMS"');
      await single.click();
      if ((await single.getAttribute('aria-pressed')) !== 'true') problems.push('the tile of the single WMS is not pressed after a click');
    }
  }
  const scrollsPanel = await page.locator('#dock-controls').evaluate((el) => [el, ...el.querySelectorAll('*')].some((n) => {
    const s = getComputedStyle(n);
    return /(auto|scroll)/.test(s.overflowY) && n.scrollHeight > n.clientHeight + 1;
  })).catch(() => false);
  if (scrollsPanel) problems.push('"Search and area" scrolls');

  // An AOI that is no rectangle, so that the search asks by `intersects`.
  await page.evaluate(async () => {
    const { useAppStore } = await import('/src/store.ts');
    useAppStore.getState().setAoi({ type: 'Polygon', coordinates: [[[11.0, 48.0], [11.8, 48.0], [11.4, 48.6], [11.0, 48.0]]] });
  });
  const search = page.locator('.control-footer .btn.primary');
  if (await search.isDisabled()) problems.push('"Search" is locked with "WMS" and an AOI');
  await search.click();
  await page.locator('.results-panel').waitFor({ timeout: 5000 }).catch(() => problems.push('the panel "Search results" did not open'));
  await page.waitForTimeout(500);

  const ask = posts.find((p) => p.body.display);
  if (!ask) problems.push('no search for WMS was asked');
  else {
    if (JSON.stringify(ask.body.display) !== '["wms"]') problems.push(`display is ${JSON.stringify(ask.body.display)}`);
    if (mode === 'single' && JSON.stringify(ask.body.ids) !== '["map-01"]') problems.push(`the single WMS asks by ids ${JSON.stringify(ask.body.ids)}`);
    if (mode !== 'single' && 'ids' in ask.body) problems.push('the tile "WMS" asks by ids');
    if (!ask.body.intersects) problems.push('the AOI is not in the body');
    if (/11\.|48\.|coordinates|intersects/.test(ask.url)) problems.push(`the address names the area: ${ask.url}`);
  }

  if (mode === 'empty') {
    const text = (await page.locator('.map-image-state').textContent().catch(() => '')) ?? '';
    if (!/No WMS in the AOI/.test(text)) problems.push(`the empty answer says ${JSON.stringify(text)}`);
  } else if (mode === 'error') {
    if (!(await page.locator('.map-image-state [role="alert"]').count())) problems.push('a failed first batch shows no error');
    await page.locator('.map-image-state .btn', { hasText: 'Retry' }).click();
    await page.waitForTimeout(500);
    if (!(await page.locator('.map-image-row').count())) problems.push('"Retry" brought no rows');
  }

  if (mode !== 'empty') {
    const head = (await page.locator('.map-image-head .eyebrow').textContent())?.trim();
    if (head !== 'WMS by fit') problems.push(`the head reads ${JSON.stringify(head)}`);
    const rowBoxes = page.locator('.map-image-row');
    const n = await rowBoxes.count();
    if (n === 0) problems.push('no row');
    const pages = (await page.locator('.map-image-pages .dataset-page-count').textContent())?.trim();
    const pageCount = Number(pages?.split('/')[1]);
    if (!(pageCount >= 1) || (n < 25 && pageCount < 2)) problems.push(`${n} rows and the pages "${pages}"`);
    const first = rowBoxes.first();
    const marks = JSON.stringify(await first.locator('.badge').allTextContents());
    if (marks !== '["WMS","No legend"]') problems.push(`the marks read ${marks}`);
    if (mode === 'ok' && n >= 3) {
      const third = JSON.stringify(await rowBoxes.nth(2).locator('.badge').allTextContents());
      if (third !== '["WMS"]') problems.push(`the row with a legend is marked ${third}`);
    }
    if (!/Example Office · 2019-01-01 – 2023-12-31/.test((await first.locator('.map-image-sub').textContent()) ?? '')) problems.push('the row lacks publisher and time extent');
    if (await first.locator('img, button, .result-thumb').count()) problems.push('a row has a picture or a button');
    // "Source" at the end of the row (E5): in the row, inside the window, and a click on it does not choose the row.
    const source = first.locator('a.map-image-source');
    if ((await source.count()) !== 1) problems.push('the row has no link "Source"');
    else {
      if ((await source.getAttribute('href')) !== 'https://data.example.org/1') problems.push(`"Source" leads to ${await source.getAttribute('href')}`);
      if (!(await source.evaluate((a) => a === a.parentElement.lastElementChild))) problems.push('"Source" is not at the end of the row');
      const linkBox = await source.boundingBox();
      const rowBox = await first.boundingBox();
      if (!linkBox || !rowBox || !inWindow(linkBox, size) || linkBox.x + linkBox.width > rowBox.x + rowBox.width + 0.5) problems.push('"Source" leaves the row');
      await source.evaluate((a) => {
        a.addEventListener('click', (e) => e.preventDefault(), { once: true });
        a.click();
      });
      if (await first.evaluate((el) => el.classList.contains('selected'))) problems.push('a click on "Source" chose the row');
    }

    // The page holds as many rows as fit: the list does not scroll and no row leaves the window.
    const list = page.locator('.map-image-list');
    const scrolls = await list.evaluate((el) => el.scrollHeight > el.clientHeight + 1);
    if (scrolls) problems.push('the list scrolls');
    const panelScrolls = await page.locator('#dock-results').evaluate((el) => [el, ...el.querySelectorAll('*')].some((node) => {
      const s = getComputedStyle(node);
      return /(auto|scroll)/.test(s.overflowY) && node.scrollHeight > node.clientHeight + 1;
    }));
    if (panelScrolls) problems.push('the panel scrolls');
    for (let i = 0; i < n; i += 1) {
      const box = await rowBoxes.nth(i).boundingBox();
      if (!box || !inWindow(box, size)) problems.push(`row ${i} leaves the window`);
    }
    const listBox = await list.boundingBox();
    const last = await rowBoxes.nth(n - 1).boundingBox();
    if (listBox && last && last.y + last.height > listBox.y + listBox.height + 1) problems.push('the last row leaves the list');

    // An entry without a time extent is on the second row, kept, with its reason in the tooltip.
    if (mode === 'ok' && n >= 2) {
      const sub = rowBoxes.nth(1).locator('.map-image-sub');
      if ((await sub.getAttribute('data-tip')) !== 'No time extent: shown for any period') problems.push('the entry without a time extent has no reason');
      if (/\d{4}-\d{2}-\d{2}/.test((await sub.textContent()) ?? '')) problems.push('the entry without a time extent shows a period');
    }

    // The pages turn; a click on a row chooses it.
    const titleOf = async () => (await page.locator('.map-image-row .map-image-title').first().textContent())?.trim();
    const before = await titleOf();
    if (pageCount > 1) {
      await page.locator('.map-image-pages [aria-label="Next page"]').click();
      if ((await titleOf()) === before) problems.push('the next page shows the same first row');
      await page.locator('.map-image-pages [aria-label="Previous page"]').click();
      if ((await titleOf()) !== before) problems.push('the first page did not come back');
    }
    await rowBoxes.first().click();
    if (!(await rowBoxes.first().evaluate((el) => el.classList.contains('selected')))) problems.push('a click on a row does not choose it');
    const count = (await page.locator('.results-panel .results-head h2').textContent())?.trim();
    if (!/\(1\/25\)$/.test(count ?? '')) problems.push(`the head of the panel reads ${JSON.stringify(count)}`);
    const outlined = await page.evaluate(async () => {
      const { useAppStore } = await import('/src/store.ts');
      return useAppStore.getState().selectedMapImageIds.length;
    });
    if (outlined !== 1) problems.push(`${outlined} rows chosen in the store`);
  }

  // The row chosen is drawn at once (PR 2): only its tiles are asked, never a host of the source, never another entry.
  const tiles = asked.filter((p) => p.startsWith('source') || (p.startsWith('/listed/') && !p.startsWith('/listed/map-01/')));
  if (tiles.length) problems.push(`the page asked ${JSON.stringify([...new Set(tiles)])}`);
  const rail = await page.locator('.app-rail').boundingBox();
  const panel = await page.locator('#dock-results').boundingBox().catch(() => null);
  if (rail && panel && overlap(rail, panel)) problems.push('the panel covers the rail');

  fs.mkdirSync(OUT, { recursive: true });
  await page.screenshot({ path: path.join(OUT, `wms-${mode}-${theme}-${viewport}.png`) });
  await context.close();
  return problems;
}

(async () => {
  const browser = await chromium.launch();
  let failed = 0;
  for (const mode of ['ok', 'single', 'empty', 'error']) {
    for (const theme of Object.keys(THEMES)) {
      for (const viewport of Object.keys(VIEWPORTS)) {
        if (mode !== 'ok' && theme === 'light') continue;
        const problems = await check(browser, theme, viewport, mode);
        failed += problems.length;
        console.log(`${problems.length ? 'FAIL' : 'ok  '} ${mode} ${theme} ${viewport}${problems.length ? `: ${problems.join('; ')}` : ''}`);
      }
    }
  }
  await browser.close();
  console.log(`screenshots in ${OUT}`);
  process.exit(failed ? 1 : 0);
})();
