// Browser check of a listed entry's map image (A3, adr/0039 §4.3). A made-up listed entry with `earthx:display` in the Data catalogue,
// in the light and the dark theme, at 1280×800, 1280×360 and 360×740; it fails when
//   - the entry does not offer "Show on map" beside "Source" and, as a WMS, "Add" (A12e), or an entry without a map image offers them;
//   - "Show on map" does not put one layer at the top of the layer manager, marked "WMS" (A12e), or a second click makes a second;
//   - the row of the layer offers processing (its place stays empty), has no "Zoom to layer", or its download is not the page of the provider
//     (a link of `Source` in a new tab, "Download at the provider"); a layer without a link must keep the button locked, a layer of scenes its own;
//   - after "Zoom to layer" the map asks no tile of the route `/listed/{id}/map/{z}/{x}/{y}`, or the browser asks a host of the source
//     (`*.example.org`) itself; the basemap of the app comes from its own host and is not counted;
//   - the legend over the map does not show the picture of the source, or the legend or the layer manager scrolls or leaves the window;
//   - the page fails.
// It writes a screenshot per case.
//
//   cd frontend && npm run dev &            # the dev server; no backend is needed, the answers are made up here
//   node e2e/map-image.cjs                  # BASE=http://localhost:5173 OUT=<directory for the screenshots>
//
// Playwright and Chromium are not a dependency of the project (CI does not run this); the cloud session has both. The
// screenshots stay out of the repository.

const { chromium } = require('playwright');
const fs = require('node:fs');
const path = require('node:path');
const zlib = require('node:zlib');

const BASE = process.env.BASE ?? 'http://localhost:5173';
const OUT = process.env.OUT ?? path.join(require('node:os').tmpdir(), 'earthx-map-image');
const THEMES = { light: 'normal', dark: 'tech' };
const VIEWPORTS = { wide: { width: 1280, height: 800 }, low: { width: 1280, height: 360 }, narrow: { width: 360, height: 740 } };

// A PNG of `width` × `height` in one colour with a stripe, made here so that nothing is fetched.
function png(width, height) {
  const crcTable = Array.from({ length: 256 }, (_, n) => {
    let c = n;
    for (let k = 0; k < 8; k += 1) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
    return c >>> 0;
  });
  const crc = (buf) => {
    let c = 0xffffffff;
    for (const b of buf) c = crcTable[(c ^ b) & 0xff] ^ (c >>> 8);
    return (c ^ 0xffffffff) >>> 0;
  };
  const chunk = (type, data) => {
    const head = Buffer.alloc(8);
    head.writeUInt32BE(data.length, 0);
    head.write(type, 4, 'ascii');
    const tail = Buffer.alloc(4);
    tail.writeUInt32BE(crc(Buffer.concat([Buffer.from(type, 'ascii'), data])), 0);
    return Buffer.concat([head, data, tail]);
  };
  const header = Buffer.alloc(13);
  header.writeUInt32BE(width, 0);
  header.writeUInt32BE(height, 4);
  header[8] = 8;
  header[9] = 6;
  const rows = [];
  for (let y = 0; y < height; y += 1) {
    const row = Buffer.alloc(1 + width * 4);
    for (let x = 0; x < width; x += 1) {
      const stripe = (x + y) % 32 < 6;
      row.set(stripe ? [20, 90, 200, 255] : [120, 170, 230, 140], 1 + x * 4);
    }
    rows.push(row);
  }
  return Buffer.concat([
    Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]),
    chunk('IHDR', header),
    chunk('IDAT', zlib.deflateSync(Buffer.concat(rows))),
    chunk('IEND', Buffer.alloc(0)),
  ]);
}
const TILE = png(256, 256);
const LEGEND = png(120, 60);

const listed = (id, title, extra = {}) => ({
  id, type: 'Collection', title, description: 'Made up.', license: 'other', links: [{ rel: 'via', href: `https://data.example.org/${id}` }],
  extent: { spatial: { bbox: [[11.2, 48.2, 11.6, 48.4]] }, temporal: { interval: [[null, null]] } },
  'earthx:entry': 'listed', 'earthx:category': 'water',
  'earthx:listing': { source_url: `https://data.example.org/${id}`, publisher: 'Example Office', approved_on: '2026-11-10' },
  ...extra,
});
const RIVERS = listed('rivers', 'Rivers map', {
  'earthx:display': { kind: 'map_wms', tier: 'display', attribution: 'Example Survey', legend: true, bounds: [11.2, 48.2, 11.6, 48.4], min_zoom: 0, max_zoom: 18 },
});
const GAUGES = listed('gauges', 'Gauges of the river');

const overlap = (a, b) => a.x < b.x + b.width - 0.5 && b.x < a.x + a.width - 0.5 && a.y < b.y + b.height - 0.5 && b.y < a.y + a.height - 0.5;
const inWindow = (box, size) => box.x >= -0.5 && box.y >= -0.5 && box.x + box.width <= size.width + 0.5 && box.y + box.height <= size.height + 0.5;

async function check(browser, theme, viewport) {
  const problems = [];
  const size = VIEWPORTS[viewport];
  const asked = [];
  const context = await browser.newContext({ viewport: size });
  await context.addInitScript((t) => localStorage.setItem('earthx.theme', t), THEMES[theme]);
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
      if (/^\/listed\/rivers\/map\/\d+\/\d+\/\d+$/.test(url.pathname)) return r.fulfill({ status: 200, contentType: 'image/png', body: TILE, headers: { 'x-earthx-source': 'service' } });
      if (url.pathname === '/listed/rivers/legend') return r.fulfill({ status: 200, contentType: 'image/png', body: LEGEND });
      return r.fulfill({ status: 404, body: '' });
    }
    if (url.pathname === '/stac/collections' && r.request().method() === 'POST') {
      const body = JSON.parse(r.request().postData() ?? '{}');
      const hits = body.category === 'water' ? [GAUGES, RIVERS] : [];
      return json({ collections: hits, links: [], numberMatched: hits.length });
    }
    if (url.pathname === '/stac/collections') return json({ collections: [], links: [] });
    if (url.pathname === '/catalogue/categories') return json({ categories: [{ id: 'water', title: 'Water and sea' }] });
    if (url.pathname === '/catalogue/display') return json({ wms: true });
    if (url.pathname === '/catalogue/regions') return json({ regions: [] });
    if (url.pathname === '/colormaps') return json({ groups: [] });
    return json({ detail: 'not made up' }, 404);
  });
  await page.goto(BASE);
  await page.locator('.app-rail').waitFor();

  await page.locator('#rail-catalogue').click();
  const entry = (title) => page.locator('.catalogue-entry').filter({ has: page.locator('.catalogue-entry-title', { hasText: title }) });
  await entry('Rivers map').waitFor();
  const actions = async (title) => entry(title).locator('.catalogue-action').allTextContents();
  const rivers = (await actions('Rivers map')).map((t) => t.trim());
  if (JSON.stringify(rivers) !== JSON.stringify(['Show on map', 'Source', 'Add'])) problems.push(`the entry offers ${JSON.stringify(rivers)}`);
  const gauges = (await actions('Gauges of the river')).map((t) => t.trim());
  if (JSON.stringify(gauges) !== JSON.stringify(['Source'])) problems.push(`an entry without a map image offers ${JSON.stringify(gauges)}`);
  await entry('Rivers map').locator('.catalogue-action', { hasText: 'Show on map' }).click();
  await entry('Rivers map').locator('.catalogue-action', { hasText: 'Show on map' }).click();
  await page.locator('#data-catalogue .close-btn, #data-catalogue [aria-label="Close"]').first().click().catch(() => {});
  await page.evaluate(async () => (await import('/src/store.ts')).useAppStore.setState({ catalogueOpen: false, dock: 'layers' }));
  await page.waitForTimeout(200);

  const rows = page.locator('.layer-row');
  if ((await rows.count()) !== 1) problems.push(`${await rows.count()} layers instead of one`);
  const row = rows.first();
  const mark = await row.locator('.lm-name .badge').allTextContents();
  if (JSON.stringify(mark) !== JSON.stringify(['WMS'])) problems.push(`the row is marked ${JSON.stringify(mark)}`);
  const processTag = await row.locator('[data-col="process"]').evaluate((el) => `${el.tagName}.${el.className}`).catch(() => 'none');
  if (processTag !== 'SPAN.lm-slot') problems.push(`the place "process" holds ${processTag}`);
  // The download is the page of the provider, the link of "Source", in a new tab (A12g).
  const provider = await row.locator('[data-col="download"]').evaluate((el) => ({ tag: el.tagName, href: el.getAttribute('href'), target: el.target, tip: el.getAttribute('data-tip') })).catch(() => null);
  if (!provider || provider.tag !== 'A' || !/^https:\/\/data\.example\.org\//.test(provider.href ?? '') || provider.target !== '_blank' || provider.tip !== 'Download at the provider') problems.push(`the download holds ${JSON.stringify(provider)}`);
  // A layer of an entry without a link keeps the button, locked with the reason; a layer of scenes keeps its own download.
  const others = await page.evaluate(async () => {
    const { useAppStore } = await import('/src/store.ts');
    const { mapImageLayer } = await import('/src/mapImage.ts');
    const bare = { id: 'bare', title: 'Bare map', 'earthx:entry': 'listed', 'earthx:listing': {}, 'earthx:display': { kind: 'map_wms', bounds: [11.2, 48.2, 11.6, 48.4] } };
    const noLink = mapImageLayer(bare, 'MB0');
    const scenes = { ...noLink, id: 'MS0', name: 'Scenes', derived: undefined, mapImage: undefined, restore: { ...noLink.restore, itemIds: ['a'], datasetId: 'x' } };
    useAppStore.setState((s) => ({ layers: [...s.layers, noLink, scenes], resultsAt: s.layers.length + 2 }));
    await new Promise((r) => setTimeout(r, 300));
    const place = (name) => {
      const li = [...document.querySelectorAll('.layer-row')].find((r) => r.querySelector('.lm-name')?.textContent?.includes(name));
      const el = li?.querySelector('[data-col="download"]');
      return el ? { tag: el.tagName, disabled: el.hasAttribute('disabled'), href: el.getAttribute('href'), tip: el.getAttribute('data-tip') } : null;
    };
    return { noLink: place('Bare map'), scenes: place('Scenes') };
  });
  if (!others.noLink || others.noLink.tag !== 'BUTTON' || !others.noLink.disabled || others.noLink.href || !others.noLink.tip) problems.push(`the layer without a link holds ${JSON.stringify(others.noLink)}`);
  if (!others.scenes || others.scenes.tag !== 'BUTTON' || others.scenes.href || others.scenes.tip === 'Download at the provider') problems.push(`the layer of scenes holds ${JSON.stringify(others.scenes)}`);
  const zoom = row.locator('button[data-col="zoom"]');
  if ((await zoom.count()) !== 1) problems.push('the row has no "Zoom to layer"');
  else await zoom.click();
  await page.waitForTimeout(2500);

  const tiles = asked.filter((p) => /^\/listed\/rivers\/map\//.test(p));
  if (tiles.length === 0) problems.push('the map asked no tile of the route');
  const foreign = asked.filter((p) => p.startsWith('source') || (p.startsWith('/listed/') && !p.startsWith('/listed/rivers/') && !p.startsWith('/listed/bare/')));
  if (foreign.length) problems.push(`the page asked ${JSON.stringify([...new Set(foreign)])}`);

  if (await page.locator('.map-legend.folded:not(.unfolded), .map-legend.docked:not(.unfolded)').count()) {
    await page.locator('.map-legend .legend-title').click();
    await page.waitForTimeout(200);
  }
  const picture = page.locator('.map-legend img.legend-image');
  if ((await picture.count()) !== 1) problems.push('the legend over the map shows no picture of the source');
  else {
    const loaded = await picture.evaluate((img) => img.complete && img.naturalWidth > 0);
    if (!loaded) problems.push('the picture of the legend did not load');
  }
  const legend = page.locator('.map-legend .legend');
  if (await legend.count()) {
    const b = await legend.boundingBox();
    if (b && !inWindow(b, size)) problems.push('the legend leaves the window');
    const scrolls = await legend.evaluate((el) => el.scrollHeight > el.clientHeight + 1 || el.scrollWidth > el.clientWidth + 1);
    if (scrolls) problems.push('the legend scrolls');
    const rail = await page.locator('.app-rail').boundingBox();
    if (b && rail && overlap(b, rail)) problems.push('the legend covers the rail');
  }
  const manager = page.locator('#dock-layers');
  if (await manager.count()) {
    const scrolls = await manager.evaluate((el) => [el, ...el.querySelectorAll('*')].some((n) => {
      const style = getComputedStyle(n);
      return /(auto|scroll)/.test(style.overflowY) && n.scrollHeight > n.clientHeight + 1;
    }));
    if (scrolls) problems.push('the layer manager scrolls');
  }
  fs.mkdirSync(OUT, { recursive: true });
  await page.screenshot({ path: path.join(OUT, `map-image-${theme}-${viewport}.png`) });
  await context.close();
  return problems;
}

(async () => {
  const browser = await chromium.launch();
  let failed = 0;
  for (const theme of Object.keys(THEMES)) {
    for (const viewport of Object.keys(VIEWPORTS)) {
      const problems = await check(browser, theme, viewport);
      failed += problems.length;
      console.log(`${problems.length ? 'FAIL' : 'ok  '} ${theme} ${viewport}${problems.length ? `: ${problems.join('; ')}` : ''}`);
    }
  }
  await browser.close();
  console.log(`screenshots in ${OUT}`);
  process.exit(failed ? 1 : 0);
})();
