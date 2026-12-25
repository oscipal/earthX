// Browser check of a listed entry's raster layer (A14b, docs/plans/anzeige/a14-raster-dateien.md §10b). Two made-up listed entries with
// `earthx:display` of kind `raster` in the Data catalogue (a file of classes, format `cog`; a grey elevation model, format `jp2`), one without,
// made-up tiles of the tiler (a PNG written in this script, one colour each) and their TileJSON, in the light and the dark theme, at 1280×800,
// 1280×360 and 360×740; it fails when
//   - an entry does not offer "Show on map" beside "Source", or the entry without a raster block offers it;
//   - a row does not carry the mark of its format ("GeoTIFF", "JPEG2000"), or the entry without one carries any;
//   - "Show on map" does not put one layer at the top of the layer manager, marked as its row, or a second click makes a second or reads the
//     TileJSON again;
//   - the row of the layer offers processing (its place stays empty) or has no "Zoom to layer";
//   - showing the layers asks `download.json` (G1 = 2: only the open dialog asks), the download of a layer is not the button "Download this
//     file", the dialog of the layer whose offer has a file and a crop does not show "Whole file" / "AOI crop" (locked without an AOI, with its
//     reason) and the line of the origin inside the window and without scrolling, or that of the layer whose offer has nothing does not link
//     the page of the provider (A27 PR 2);
//   - after "Zoom to layer" the map asks no tile of the route `/rasters/{id}/{z}/{x}/{y}.png`, a tile above the last level of the file, or a host
//     of the source (`*.example.org`) itself, or the attribution of the block is not on the map;
//   - the legend over the map or under the row does not list the classes of the TileJSON in their colours, or the grey layer has no bar with the
//     ends of its stretch;
//   - at 1280×800: the map does not draw the colour of the tiles, or does not scale it with the opacity of the layer;
//   - a panel scrolls or leaves the window;
//   - the page fails.
// It writes a screenshot per case.
//
//   cd frontend && npm run dev &            # the dev server; no backend is needed, the answers are made up here
//   node e2e/raster-layer.cjs               # BASE=http://localhost:5173 OUT=<directory for the screenshots>
//
// Playwright and Chromium are not a dependency of the project (CI does not run this); the cloud session has both. The
// screenshots stay out of the repository.

const { chromium } = require('playwright');
const fs = require('node:fs');
const path = require('node:path');
const zlib = require('node:zlib');

const BASE = process.env.BASE ?? 'http://localhost:5173';
const OUT = process.env.OUT ?? path.join(require('node:os').tmpdir(), 'earthx-raster-layer');
const THEMES = { light: 'normal', dark: 'tech' };
const VIEWPORTS = { wide: { width: 1280, height: 800 }, low: { width: 1280, height: 360 }, narrow: { width: 360, height: 740 } };

// --- a PNG of one colour, 256 × 256, RGBA ---
const CRC = Array.from({ length: 256 }, (_, n) => {
  let c = n;
  for (let k = 0; k < 8; k += 1) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
  return c >>> 0;
});
const crc32 = (bytes) => {
  let c = 0xffffffff;
  for (const b of bytes) c = CRC[(c ^ b) & 0xff] ^ (c >>> 8);
  return (c ^ 0xffffffff) >>> 0;
};
const chunk = (type, body) => {
  const head = Buffer.alloc(4);
  head.writeUInt32BE(body.length);
  const tail = Buffer.alloc(4);
  tail.writeUInt32BE(crc32(Buffer.concat([Buffer.from(type, 'ascii'), body])));
  return Buffer.concat([head, Buffer.from(type, 'ascii'), body, tail]);
};
function png([r, g, b]) {
  const header = Buffer.alloc(13);
  header.writeUInt32BE(256, 0);
  header.writeUInt32BE(256, 4);
  header.set([8, 6, 0, 0, 0], 8);
  const line = Buffer.concat([Buffer.from([0]), Buffer.from(Array.from({ length: 256 }, () => [r, g, b, 255]).flat())]);
  const data = zlib.deflateSync(Buffer.concat(Array.from({ length: 256 }, () => line)));
  return Buffer.concat([Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]), chunk('IHDR', header), chunk('IDAT', data), chunk('IEND', Buffer.alloc(0))]);
}

const EXTENT = [11.2, 48.2, 11.6, 48.4];
const MAX_ZOOM = 13;
// What the tiles of each file are drawn in, and the TileJSON of the route.
const COLOURS = { land: [31, 119, 180], dem: [128, 128, 128] };
const CLASSES = [{ value: 1, colour: '#1f77b4' }, { value: 7, colour: '#aec7e8' }];
const tileJson = (id) => ({
  tilejson: '3.0.0', tiles: [`/rasters/${id}/{z}/{x}/{y}.png`], bounds: EXTENT, minzoom: 0, maxzoom: MAX_ZOOM,
  'earthx:legend': id === 'land' ? { look: 'classes', classes: CLASSES } : { look: 'grey', rescale: [3, 800], unit: 'm' },
});

const listed = (id, title, extra = {}) => ({
  id, type: 'Collection', title, description: 'Made up.', license: 'other', links: [{ rel: 'via', href: `https://data.example.org/${id}` }],
  extent: { spatial: { bbox: [EXTENT] }, temporal: { interval: [[null, null]] } },
  'earthx:entry': 'listed', 'earthx:category': 'land_cover',
  'earthx:listing': { source_url: `https://data.example.org/${id}`, publisher: 'Example Office', approved_on: '2026-11-10' },
  ...extra,
});
const block = (format) => ({ kind: 'raster', tier: 'display', format, attribution: 'Example Survey', bounds: EXTENT, min_zoom: 0, max_zoom: MAX_ZOOM });
const LAND = listed('land', 'Land classes', { 'earthx:display': block('cog') });
const DEM = listed('dem', 'Elevation model', { 'earthx:display': block('jp2') });
const GAUGES = listed('gauges', 'Gauges of the river');

// What `download.json` offers (A27): the classes are a file in place with a crop, the elevation model a copy whose licence gives nothing.
const OFFERS = {
  land: { whole: 'source', crop: true, bytes: 71_000_000, format: 'cog', crop_max_bytes: 100_000_000, reason: null },
  dem: { whole: null, crop: false, bytes: null, format: 'jp2', crop_max_bytes: 500_000_000, reason: 'licence' },
};

const overlap = (a, b) => a.x < b.x + b.width - 0.5 && b.x < a.x + a.width - 0.5 && a.y < b.y + b.height - 0.5 && b.y < a.y + a.height - 0.5;
const inWindow = (box, size) => box.x >= -0.5 && box.y >= -0.5 && box.x + box.width <= size.width + 0.5 && box.y + box.height <= size.height + 0.5;

// The colours of one row of pixels of a PNG (8 bit, RGB or RGBA, one scanline: what a screenshot of a clip one pixel high is).
function row(image) {
  let at = 8;
  let header = null;
  const data = [];
  while (at < image.length) {
    const length = image.readUInt32BE(at);
    const type = image.toString('ascii', at + 4, at + 8);
    const body = image.subarray(at + 8, at + 8 + length);
    if (type === 'IHDR') header = { width: body.readUInt32BE(0), depth: body[8], colour: body[9] };
    if (type === 'IDAT') data.push(body);
    at += 12 + length;
  }
  if (!header || header.depth !== 8 || (header.colour !== 2 && header.colour !== 6)) throw new Error('a PNG this check cannot read');
  const step = header.colour === 6 ? 4 : 3;
  const raw = zlib.inflateSync(Buffer.concat(data));
  const filter = raw[0];
  const pixels = [];
  for (let x = 0; x < header.width; x += 1) {
    const colour = [];
    for (let c = 0; c < 3; c += 1) {
      const value = raw[1 + x * step + c];
      const left = x > 0 ? pixels[x - 1][c] : 0;
      // One scanline has nothing above it: Up adds nothing, Average halves the pixel on the left, Paeth is the pixel on the left.
      colour.push(filter === 1 ? (value + left) & 255 : filter === 3 ? (value + (left >> 1)) & 255 : filter === 4 ? (value + left) & 255 : value);
    }
    pixels.push(colour);
  }
  return pixels;
}
const near = (a, b, tolerance = 5) => a.every((v, i) => Math.abs(v - b[i]) <= tolerance);
const hexToRgb = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));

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
    if (url.pathname.startsWith('/rasters/')) {
      asked.push(url.pathname);
      const tile = /^\/rasters\/(land|dem)\/(\d+)\/(\d+)\/(\d+)\.png$/.exec(url.pathname);
      if (tile) return r.fulfill({ status: 200, contentType: 'image/png', body: png(COLOURS[tile[1]]), headers: { 'x-earthx-source': 'copy' } });
      const json_ = /^\/rasters\/(land|dem)\/tilejson\.json$/.exec(url.pathname);
      if (json_) return json(tileJson(json_[1]));
      const offer = /^\/rasters\/(land|dem)\/download\.json$/.exec(url.pathname);
      if (offer) return json(OFFERS[offer[1]]);
      return r.fulfill({ status: 404, body: '' });
    }
    if (url.pathname === '/stac/collections' && r.request().method() === 'POST') {
      const body = JSON.parse(r.request().postData() ?? '{}');
      const hits = body.category === 'land_cover' ? [GAUGES, LAND, DEM] : [];
      return json({ collections: hits, links: [], numberMatched: hits.length });
    }
    if (url.pathname === '/stac/collections') return json({ collections: [], links: [] });
    if (url.pathname === '/catalogue/categories') return json({ categories: [{ id: 'land_cover', title: 'Land cover and land use' }] });
    if (url.pathname === '/catalogue/regions') return json({ regions: [] });
    if (url.pathname === '/colormaps') return json({ groups: [] });
    return json({ detail: 'not made up' }, 404);
  });
  await page.goto(BASE);
  await page.locator('.app-rail').waitFor();

  await page.locator('#rail-catalogue').click();
  const entry = (title) => page.locator('.catalogue-entry').filter({ has: page.locator('.catalogue-entry-title', { hasText: title }) });
  await entry('Land classes').waitFor();
  const actions = async (title) => (await entry(title).locator('.catalogue-action').allTextContents()).map((t) => t.trim());
  for (const title of ['Land classes', 'Elevation model']) {
    const offered = await actions(title);
    if (JSON.stringify(offered) !== JSON.stringify(['Show on map', 'Source'])) problems.push(`"${title}" offers ${JSON.stringify(offered)}`);
  }
  const gauges = await actions('Gauges of the river');
  if (JSON.stringify(gauges) !== JSON.stringify(['Source'])) problems.push(`an entry without a raster block offers ${JSON.stringify(gauges)}`);
  for (const [title, want] of [['Land classes', ['GeoTIFF']], ['Elevation model', ['JPEG2000']], ['Gauges of the river', []]]) {
    const marks = (await entry(title).locator('.badge').allTextContents()).map((t) => t.trim());
    if (JSON.stringify(marks) !== JSON.stringify(want)) problems.push(`"${title}" is marked ${JSON.stringify(marks)}`);
  }
  // The grey file first, then the classes twice: the classes lie on top.
  await entry('Elevation model').locator('.catalogue-action', { hasText: 'Show on map' }).click();
  await entry('Land classes').locator('.catalogue-action', { hasText: 'Show on map' }).click();
  await page.waitForTimeout(300);
  await entry('Land classes').locator('.catalogue-action', { hasText: 'Show on map' }).click();
  await page.evaluate(async () => (await import('/src/store.ts')).useAppStore.setState({ catalogueOpen: false, dock: 'layers' }));
  await page.waitForTimeout(300);

  const rows = page.locator('.layer-row');
  if ((await rows.count()) !== 2) problems.push(`${await rows.count()} layers instead of two`);
  for (const [n, want] of [[0, 'GeoTIFF'], [1, 'JPEG2000']]) {
    const mark = await rows.nth(n).locator('.lm-name .badge').allTextContents();
    if (JSON.stringify(mark) !== JSON.stringify([want])) problems.push(`the row ${n} is marked ${JSON.stringify(mark)}`);
  }
  const layerRow = rows.first();
  const processTag = await layerRow.locator('[data-col="process"]').evaluate((el) => `${el.tagName}.${el.className}`).catch(() => 'none');
  if (processTag !== 'SPAN.lm-slot') problems.push(`the place "process" holds ${processTag}`);
  const downloadOf = (n) => rows.nth(n).locator('[data-col="download"]').evaluate((el) => ({ tag: el.tagName, tip: el.getAttribute('data-tip') })).catch(() => null);
  for (const n of [0, 1]) {
    const held = await downloadOf(n);
    if (!held || held.tag !== 'BUTTON' || held.tip !== 'Download this file') problems.push(`the download of the row ${n} holds ${JSON.stringify(held)}`);
  }
  const offersAsked = () => asked.filter((p) => p.endsWith('/download.json')).length;
  if (offersAsked()) problems.push('showing the layers asked download.json');
  const zoom = layerRow.locator('button[data-col="zoom"]');
  if ((await zoom.count()) !== 1) problems.push('the row has no "Zoom to layer"');
  else await zoom.click();
  await page.waitForTimeout(2500);

  const tiles = asked.map((p) => /^\/rasters\/(land|dem)\/(\d+)\/\d+\/\d+\.png$/.exec(p)).filter(Boolean);
  for (const id of ['land', 'dem']) if (!tiles.some((t) => t[1] === id)) problems.push(`the map asked no tile of "${id}"`);
  const above = tiles.filter((t) => Number(t[2]) > MAX_ZOOM);
  if (above.length) problems.push(`the map asked ${above.length} tiles above the last level of the file`);
  for (const id of ['land', 'dem']) {
    const n = asked.filter((p) => p === `/rasters/${id}/tilejson.json`).length;
    if (n !== 1) problems.push(`the TileJSON of "${id}" was asked ${n} times instead of once`);
  }
  const foreign = asked.filter((p) => p.startsWith('source'));
  if (foreign.length) problems.push(`the page asked ${JSON.stringify([...new Set(foreign)])}`);
  if (!(await page.locator('.maplibregl-ctrl-attrib-inner').innerText()).includes('Example Survey')) problems.push('the attribution of the block is not on the map');

  // The legend over the map (of the top layer) and the ones under the rows: the classes in their colours, the bar of the grey file.
  if (await page.locator('.map-legend.folded:not(.unfolded), .map-legend.docked:not(.unfolded)').count()) {
    await page.locator('.map-legend .legend-title').click();
    await page.waitForTimeout(200);
  }
  for (const [where, selector] of [['over the map', '.map-legend .legend'], ['under the row', '#dock-layers .layer-row >> nth=0 >> .lm-legend']]) {
    const items = page.locator(`${selector} .legend-classes li`);
    const values = (await items.locator('.legend-value').allTextContents()).map((t) => t.trim());
    if (JSON.stringify(values) !== JSON.stringify(CLASSES.map((c) => String(c.value)))) problems.push(`the legend ${where} lists ${JSON.stringify(values)}`);
    else {
      for (const [n, { colour }] of CLASSES.entries()) {
        const swatch = await items.nth(n).locator('.class-swatch').evaluate((el) => getComputedStyle(el).backgroundColor.match(/\d+(?:\.\d+)?/gu).slice(0, 3).map(Number));
        if (!near(swatch, hexToRgb(colour), 1)) problems.push(`the swatch ${n} ${where} is ${swatch}, not ${colour}`);
      }
    }
  }
  const bar = page.locator('#dock-layers .layer-row').nth(1).locator('.lm-legend');
  const ends = (await bar.locator('.legend-ends span').allTextContents()).map((t) => t.trim());
  if ((await bar.locator('.legend-bar').count()) !== 1 || ends.length !== 2 || !ends[0].startsWith('3') || !ends[1].startsWith('800')) problems.push(`the grey layer has the legend ${JSON.stringify(ends)}`);
  const legend = page.locator('.map-legend .legend');
  if (await legend.count()) {
    const b = await legend.boundingBox();
    if (b && !inWindow(b, size)) problems.push('the legend leaves the window');
    if (await legend.evaluate((el) => el.scrollHeight > el.clientHeight + 1 || el.scrollWidth > el.clientWidth + 1)) problems.push('the legend scrolls');
    const rail = await page.locator('.app-rail').boundingBox();
    if (b && rail && overlap(b, rail)) problems.push('the legend covers the rail');
  }
  const scrolls = (selector) =>
    page.locator(selector).evaluate((el) => [el, ...el.querySelectorAll('*')].some((n) => /(auto|scroll)/.test(getComputedStyle(n).overflowY) && n.scrollHeight > n.clientHeight + 1));
  if ((await page.locator('#dock-layers').count()) && (await scrolls('#dock-layers'))) problems.push('the layer manager scrolls');
  fs.mkdirSync(OUT, { recursive: true });
  await page.screenshot({ path: path.join(OUT, `raster-layer-${theme}-${viewport}.png`) });

  // "Download file" of the classes (A27 PR 2): no AOI is drawn, so "AOI crop" is locked and says why; nothing is downloaded here.
  await layerRow.locator('[data-col="download"]').click();
  const dialog = page.locator('.dialog-download');
  await dialog.waitFor({ timeout: 3000 }).catch(() => problems.push('"Download file" does not open'));
  if (await dialog.count()) {
    const title = ((await dialog.locator('h2').textContent()) ?? '').trim();
    if (title !== 'Download file') problems.push(`the dialog is titled "${title}"`);
    await dialog.locator('.raster-download-choice').waitFor({ timeout: 3000 }).catch(() => {});
    const ways = (await dialog.locator('.raster-download-choice .btn.seg').allTextContents()).map((t) => t.trim());
    if (JSON.stringify(ways) !== JSON.stringify(['Whole file', 'AOI crop'])) problems.push(`the dialog offers ${JSON.stringify(ways)}`);
    const crop = dialog.locator('.raster-download-choice .btn.seg', { hasText: 'AOI crop' });
    if (!(await crop.isDisabled()) || (await crop.getAttribute('data-tip')) !== 'Draw an AOI to crop this file') problems.push('"AOI crop" is not locked with its reason');
    const origin = (await dialog.locator('.raster-download-origin').innerText()).trim();
    if (origin !== 'From the publisher, unchanged · GeoTIFF · 71 MB') problems.push(`the origin reads "${origin}"`);
    const box = await dialog.boundingBox();
    if (box && !inWindow(box, size)) problems.push('"Download file" leaves the window');
    if (await scrolls('.dialog-download')) problems.push('"Download file" scrolls');
    await page.screenshot({ path: path.join(OUT, `raster-download-${theme}-${viewport}.png`) });
    await dialog.locator('.dialog-actions button', { hasText: 'Close' }).click();
  }
  if (offersAsked() !== 1) problems.push(`download.json was asked ${offersAsked()} times for one open dialog`);
  // The elevation model offers nothing: its dialog links the page at the provider.
  await rows.nth(1).locator('[data-col="download"]').click();
  if (await dialog.count()) {
    const link = dialog.locator('a', { hasText: 'Download at the provider' });
    await link.waitFor({ timeout: 3000 }).catch(() => {});
    const href = (await link.count()) ? await link.getAttribute('href') : null;
    if (href !== 'https://data.example.org/dem') problems.push(`the dialog without an offer links ${JSON.stringify(href)}`);
    if (await dialog.locator('.raster-download-choice').count()) problems.push('the dialog without an offer offers a choice');
    await dialog.locator('.dialog-actions button', { hasText: 'Close' }).click();
  } else problems.push('"Download file" of the elevation model does not open');
  const files = asked.filter((p) => /\/(file|download)$/.test(p) || p.includes('/file?'));
  if (files.length) problems.push(`the page asked ${JSON.stringify(files)} without a click on "Download"`);

  // The map is clear to see: the pixels of a short line in the middle of the extent are read.
  if (viewport === 'wide') {
    await page.evaluate(async () => (await import('/src/store.ts')).useAppStore.setState({ dock: null }));
    await page.waitForTimeout(800);
    const line = { x: Math.round(size.width / 2) - 40, y: Math.round(size.height / 2), width: 80, height: 1 };
    const drawn = async (want) => row(await page.screenshot({ clip: line, type: 'png' })).filter((p) => near(p, want, 6)).length;
    if ((await drawn(COLOURS.land)) < 40) problems.push('the map does not draw the colour of the tiles');
    await page.evaluate(async () => {
      const { useAppStore } = await import('/src/store.ts');
      useAppStore.getState().setLayerOpacity(useAppStore.getState().layers[0].id, 0.5);
    });
    await page.waitForTimeout(600);
    // Half of the classes over the grey file, which is drawn in full beneath.
    const half = COLOURS.land.map((c, i) => Math.round(0.5 * c + 0.5 * COLOURS.dem[i]));
    if ((await drawn(half)) < 40) problems.push('the map does not scale the colour with the opacity of the layer');
  }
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
