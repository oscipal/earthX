// Browser check of the view and the layers of "WMS" (A12b PR 2, A12e, `docs/plans/anzeige/a12-anzeige-in-der-suche.md` §5.3, §4.3, F6, §10d). Two made-up
// listed entries with a WMS block, one of the tier `display`, one of `display_unmodified` (K5), in the light and the dark theme, at 1280×800, 1280×360 and
// 360×740; it fails when
//   - a row that is chosen does not open the bar with its title, the mark "Temporary" and "Add to layers", or the bar scrolls or leaves the window;
//   - the map asks tiles of the route `/listed/{id}/map/{z}/{x}/{y}` for the entry that is cut to the AOI that lie outside the box of the AOI (the browser cuts
//     them without a request), or asks none, or the address of a tile names the AOI, or the browser asks a host of the source itself;
//   - "Add to layers" does not make one layer marked "WMS" in the layer manager (and takes "Temporary" off), a second click makes a second, or two rows do not make two;
//   - the entry of K5 is cut: the map asks no tile outside the box of the AOI for it while the AOI is shown, or after the AOI is cleared its layer
//     does not keep the outline of the AOI as a line over the picture, or the eye of the layer does not take the outline away;
//   - the page fails.
// It writes a screenshot per case.
//
//   cd frontend && npm run dev &            # the dev server; no backend is needed, the answers are made up here
//   node e2e/map-images-view.cjs            # BASE=http://localhost:5173 OUT=<directory for the screenshots>
//
// Playwright and Chromium are not a dependency of the project (CI does not run this); the cloud session has both. The
// screenshots stay out of the repository.

const { chromium } = require('playwright');
const fs = require('node:fs');
const path = require('node:path');
const zlib = require('node:zlib');

const BASE = process.env.BASE ?? 'http://localhost:5173';
const OUT = process.env.OUT ?? path.join(require('node:os').tmpdir(), 'earthx-map-images-view');
const THEMES = { light: 'normal', dark: 'tech' };
const VIEWPORTS = { wide: { width: 1280, height: 800 }, low: { width: 1280, height: 360 }, narrow: { width: 360, height: 740 } };
const AOI = { type: 'Polygon', coordinates: [[[11.2, 50.2], [11.6, 50.2], [11.4, 50.5], [11.2, 50.2]]] };
const AOI_BOX = [11.2, 50.2, 11.6, 50.5];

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

const listed = (id, title, tier) => ({
  id, type: 'Collection', title, description: 'Made up.', license: 'other', links: [{ rel: 'via', href: `https://data.example.org/${id}` }],
  extent: { spatial: { bbox: [[9, 49, 14, 52]] }, temporal: { interval: [[null, null]] } },
  'earthx:entry': 'listed', 'earthx:category': 'water',
  'earthx:listing': { source_url: `https://data.example.org/${id}`, publisher: 'Example Office', approved_on: '2026-11-10' },
  'earthx:display': { kind: 'map_wms', tier, attribution: 'Example Survey', legend: false, bounds: [9, 49, 14, 52], min_zoom: 0, max_zoom: 18 },
});
const ENTRIES = [listed('cut', 'Cut map', 'display'), listed('whole', 'Whole map', 'display_unmodified')];

// The box of a tile of the pyramid, in degrees.
function tileBox(z, x, y) {
  const n = 2 ** z;
  const lon = (tx) => (tx / n) * 360 - 180;
  const lat = (ty) => (Math.atan(Math.sinh(Math.PI * (1 - (2 * ty) / n))) * 180) / Math.PI;
  return [lon(x), lat(y + 1), lon(x + 1), lat(y)];
}
const meets = (a, b) => a[0] <= b[2] && a[2] >= b[0] && a[1] <= b[3] && a[3] >= b[1];
const inWindow = (box, size) => box.x >= -0.5 && box.y >= -0.5 && box.x + box.width <= size.width + 0.5 && box.y + box.height <= size.height + 0.5;

async function check(browser, theme, viewport) {
  const problems = [];
  const size = VIEWPORTS[viewport];
  const tiles = { cut: [], whole: [] };
  const foreign = [];
  const context = await browser.newContext({ viewport: size });
  await context.addInitScript((t) => localStorage.setItem('earthx.theme', t), THEMES[theme]);
  const page = await context.newPage();
  page.on('pageerror', (error) => problems.push(`the page failed: ${error.message.slice(0, 200)}`));
  await page.route('**/*', async (r) => {
    const url = new URL(r.request().url());
    const json = (body, status = 200) => r.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) });
    if (url.origin !== BASE) {
      if (url.host.endsWith('example.org')) foreign.push(url.host);
      return r.fulfill({ status: 404, body: '' });
    }
    if (/^\/(src|@|node_modules|assets)/.test(url.pathname) || url.pathname === '/' || url.pathname.endsWith('.svg')) return r.continue();
    const tile = /^\/listed\/(cut|whole)\/map\/(\d+)\/(\d+)\/(\d+)$/.exec(url.pathname);
    if (tile) {
      tiles[tile[1]].push({ z: Number(tile[2]), x: Number(tile[3]), y: Number(tile[4]), url: r.request().url() });
      return r.fulfill({ status: 200, contentType: 'image/png', body: TILE, headers: { 'x-earthx-source': 'service' } });
    }
    if (url.pathname.startsWith('/listed/')) return r.fulfill({ status: 404, body: '' });
    if (url.pathname === '/stac/collections' && r.request().method() === 'POST') {
      const body = JSON.parse(r.request().postData() ?? '{}');
      if (!body.display) return json({ collections: [], links: [], numberMatched: 0 });
      return json({ collections: ENTRIES, links: [], numberReturned: ENTRIES.length, numberMatched: ENTRIES.length, 'earthx:order': 'fit' });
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
  await page.waitForTimeout(400);
  const store = (fn, arg) => page.evaluate(async ([src, data]) => {
    const { useAppStore } = await import('/src/store.ts');
    return (0, eval)(`(${src})`)(useAppStore, data);
  }, [fn.toString(), arg]);

  // Search with "WMS" alone, the map on the AOI.
  await page.locator('.dataset-list .dataset-toggle.map-images').click();
  await store((s, aoi) => s.getState().setAoi(aoi), AOI);
  await store((s, box) => s.setState({ flyToBbox: box }), [AOI_BOX[0] - 0.05, AOI_BOX[1] - 0.05, AOI_BOX[2] + 0.05, AOI_BOX[3] + 0.05]);
  await page.locator('.control-footer .btn.primary').click();
  await page.locator('.map-image-row').first().waitFor({ timeout: 5000 }).catch(() => problems.push('no rows'));
  const row = (title) => page.locator('.map-image-row').filter({ has: page.locator('.map-image-title', { hasText: title }) });

  // 1. A row chosen opens the bar.
  await row('Cut map').click();
  await page.waitForTimeout(1500);
  const bar = page.locator('aside.inspector');
  if ((await bar.count()) !== 1) problems.push('the bar did not open for a chosen row');
  else {
    if ((await bar.locator('.vc-title').textContent())?.trim() !== 'Cut map') problems.push(`the bar is titled ${await bar.locator('.vc-title').textContent()}`);
    if (JSON.stringify(await bar.locator('.badge').allTextContents()) !== '["Temporary"]') problems.push(`the marks are ${JSON.stringify(await bar.locator('.badge').allTextContents())}`);
    if (!(await bar.locator('button', { hasText: 'Add to layers' }).count())) problems.push('the bar has no "Add to layers"');
    if (await bar.locator('button', { hasText: /Process|Download/ }).count()) problems.push('the bar offers Process or a download');
    const box = await bar.boundingBox();
    if (!box || !inWindow(box, size)) problems.push('the bar leaves the window');
    const scrolls = await bar.evaluate((el) => [el, ...el.querySelectorAll('*')].some((n) => {
      const s = getComputedStyle(n);
      return /(auto|scroll)/.test(s.overflowY) && n.scrollHeight > n.clientHeight + 1;
    }));
    if (scrolls) problems.push('the bar scrolls');
  }
  // The browser cuts the tiles the AOI does not reach: none of them is asked.
  const outside = tiles.cut.filter((t) => !meets(tileBox(t.z, t.x, t.y), AOI_BOX));
  if (tiles.cut.length === 0) problems.push('the map asked no tile of the cut entry');
  if (outside.length) problems.push(`${outside.length} tiles outside the AOI were asked, e.g. ${outside[0].z}/${outside[0].x}/${outside[0].y}`);
  if (tiles.cut.some((t) => /11\.2|50\.|coordinates|intersects/.test(t.url))) problems.push('the address of a tile names the AOI');
  fs.mkdirSync(OUT, { recursive: true });
  await page.screenshot({ path: path.join(OUT, `map-images-view-chosen-${theme}-${viewport}.png`) });

  // 2. "Add to layers": one layer, marked, no "Temporary" any more; a second click adds nothing.
  if (await bar.count()) {
    await bar.locator('button', { hasText: /Add (all )?to layers/ }).click();
    await page.waitForTimeout(300);
    if (await bar.locator('.badge').count()) problems.push('"Temporary" stays after "Add to layers"');
    await bar.locator('button', { hasText: /Add (all )?to layers/ }).click({ force: true });
  }
  const layers = await store((s) => s.getState().layers.map((l) => [l.name, l.derived, l.restore.cropToAoi, !!l.restore.aoi]));
  if (JSON.stringify(layers) !== JSON.stringify([['Cut map', 'map_image', true, true]])) problems.push(`the layers are ${JSON.stringify(layers)}`);
  // The layer of a WMS carries the mark of its kind (A12e, E2).
  await store((s) => s.setState({ dock: 'layers' }));
  const marks = await page.locator('.lm-name .badge').allTextContents();
  if (JSON.stringify(marks) !== '["WMS"]') problems.push(`the layer is marked ${JSON.stringify(marks)}`);
  await store((s) => s.setState({ dock: 'results' }));

  // 3. K5: whole, not cut, with the outline of the AOI that stays when the AOI is cleared.
  await row('Whole map').click();
  await page.waitForTimeout(1500);
  const whole = tiles.whole.filter((t) => !meets(tileBox(t.z, t.x, t.y), AOI_BOX));
  if (tiles.whole.length === 0) problems.push('the map asked no tile of the entry of K5');
  if (whole.length === 0) problems.push('the entry of K5 was cut: no tile outside the AOI was asked');
  if (await bar.count()) await bar.locator('button', { hasText: /Add (all )?to layers/ }).click();
  const after = await store((s) => s.getState().layers.map((l) => [l.name, l.restore.cropToAoi, l.overlays[0].outline ? 'outline' : 'none']));
  if (JSON.stringify(after) !== JSON.stringify([['Whole map', false, 'outline'], ['Cut map', true, 'none']])) problems.push(`the layers are ${JSON.stringify(after)}`);

  // The line of the AOI, then the AOI cleared: only the outline of the layer is left; its eye takes it away.
  const lineAt = async () => {
    const png = await page.screenshot({ clip: { x: size.width * 0.35, y: size.height * 0.2, width: size.width * 0.3, height: size.height * 0.6 } });
    return png.length;
  };
  await store((s) => s.getState().clearAoi());
  await store((s) => s.setState({ dock: null, selectedMapImageIds: [] }));
  await page.waitForTimeout(800);
  const withOutline = await lineAt();
  await store((s) => s.setState({ layers: s.getState().layers.map((l) => (l.name === 'Whole map' ? { ...l, visible: false } : l)) }));
  await page.waitForTimeout(800);
  const without = await lineAt();
  if (withOutline === without) problems.push('the eye of the layer does not change what the map draws');
  await store((s) => s.setState({ layers: s.getState().layers.map((l) => (l.name === 'Whole map' ? { ...l, visible: true } : l)) }));
  await page.waitForTimeout(500);
  await page.screenshot({ path: path.join(OUT, `map-images-view-layers-${theme}-${viewport}.png`) });

  if (foreign.length) problems.push(`the page asked ${JSON.stringify([...new Set(foreign)])}`);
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
