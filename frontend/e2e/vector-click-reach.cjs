// Browser check of the reach of a click on a vector layer (Inspector, A4). A made-up listed entry with one feature, made up vector tiles
// (a protobuf written by hand: layer "data", one point, one line or one rectangle round the middle of the extent) and a made-up style, once
// for each kind of geometry, at 1280×800 with a mouse and with a touch screen; it fails when
//   - a click 3 pixels beside a point or a line, with a mouse, does not open "Attributes";
//   - a click 15 pixels beside it, with a mouse, opens them;
//   - a tap 15 pixels beside it, on a touch screen, does not open them, or a tap 40 pixels beside it does;
//   - a click inside an area does not open them, or a click or a tap 6 pixels beside the area does (an area keeps its reach);
//   - the page fails.
//
//   cd frontend && npm run dev &            # the dev server; no backend is needed, the answers are made up here
//   node e2e/vector-click-reach.cjs         # BASE=http://localhost:5173
//
// Playwright and Chromium are not a dependency of the project (CI does not run this); the cloud session has both.

const { chromium } = require('playwright');
const zlib = require('node:zlib');

const BASE = process.env.BASE ?? 'http://localhost:5173';
const SIZE = { width: 1280, height: 800 };
const EXTENT = 4096;
const DATA = [11.2, 48.2, 11.6, 48.4];

const varint = (value) => {
  const bytes = [];
  let n = value >>> 0;
  while (n > 0x7f) {
    bytes.push((n & 0x7f) | 0x80);
    n >>>= 7;
  }
  bytes.push(n);
  return Buffer.from(bytes);
};
const zigzag = (n) => ((n << 1) ^ (n >> 31)) >>> 0;
const field = (number, wire, payload) => Buffer.concat([varint((number << 3) | wire), payload]);
const text = (number, value) => {
  const bytes = Buffer.from(value, 'utf8');
  return field(number, 2, Buffer.concat([varint(bytes.length), bytes]));
};
const packed = (number, numbers) => {
  const bytes = Buffer.concat(numbers.map(varint));
  return field(number, 2, Buffer.concat([varint(bytes.length), bytes]));
};
const mercatorY = (lat) => (1 - Math.log(Math.tan((lat * Math.PI) / 180) + 1 / Math.cos((lat * Math.PI) / 180)) / Math.PI) / 2;

// The tile z/x/y holding the feature, `null` (204) where it lies elsewhere.
function tile(kind, z, x, y) {
  const scale = 2 ** z;
  const rawX = (lon) => Math.round((((lon + 180) / 360) * scale - x) * EXTENT);
  const rawY = (lat) => Math.round((mercatorY(lat) * scale - y) * EXTENT);
  const clamp = (v) => Math.min(EXTENT, Math.max(0, v));
  const [midLon, midLat] = [(DATA[0] + DATA[2]) / 2, (DATA[1] + DATA[3]) / 2];
  let type;
  let geometry;
  if (kind === 'point') {
    const [px, py] = [rawX(midLon), rawY(midLat)];
    if (px < 0 || px >= EXTENT || py < 0 || py >= EXTENT) return null;
    type = 1;
    geometry = [(1 << 3) | 1, zigzag(px), zigzag(py)];
  } else if (kind === 'line') {
    const px = rawX(midLon);
    if (px < 0 || px >= EXTENT) return null;
    const [top, bottom] = [clamp(rawY(DATA[3])), clamp(rawY(DATA[1]))];
    if (bottom <= top) return null;
    type = 2;
    geometry = [(1 << 3) | 1, zigzag(px), zigzag(top), (1 << 3) | 2, zigzag(0), zigzag(bottom - top)];
  } else {
    const [x0, x1] = [clamp(rawX(midLon - 0.1)), clamp(rawX(midLon + 0.1))];
    const [y0, y1] = [clamp(rawY(midLat + 0.05)), clamp(rawY(midLat - 0.05))];
    if (x1 <= x0 || y1 <= y0) return null;
    type = 3;
    geometry = [(1 << 3) | 1, zigzag(x0), zigzag(y0), (3 << 3) | 2, zigzag(x1 - x0), zigzag(0), zigzag(0), zigzag(y1 - y0), zigzag(x0 - x1), zigzag(0), (1 << 3) | 7];
  }
  const body = Buffer.concat([packed(2, [0, 0]), field(3, 0, varint(type)), packed(4, geometry)]);
  const layer = Buffer.concat([
    field(15, 0, varint(2)),
    text(1, 'data'),
    field(2, 2, Buffer.concat([varint(body.length), body])),
    text(3, 'name'),
    field(4, 2, Buffer.concat([varint(text(1, kind).length), text(1, kind)])),
    field(5, 0, varint(EXTENT)),
  ]);
  return field(3, 2, Buffer.concat([varint(layer.length), layer]));
}

const ENTRY = {
  id: 'reach', type: 'Collection', title: 'Reach test', description: 'Made up.', license: 'other', links: [{ rel: 'via', href: 'https://data.example.org/reach' }],
  extent: { spatial: { bbox: [DATA] }, temporal: { interval: [[null, null]] } },
  'earthx:entry': 'listed', 'earthx:category': 'land_cover',
  'earthx:listing': { source_url: 'https://data.example.org/reach', publisher: 'Example Office', approved_on: '2026-11-10' },
  'earthx:display': { kind: 'vector', tier: 'display', attribution: 'Example Survey', legend: false, bounds: DATA, min_zoom: 0, max_zoom: 14 },
};

async function open(browser, kind, touch) {
  const problems = [];
  const context = await browser.newContext({ viewport: SIZE, ...(touch ? { hasTouch: true, isMobile: false } : {}) });
  await context.addInitScript(() => localStorage.setItem('earthx.theme', 'normal'));
  if (touch) await context.addInitScript(() => { const q = window.matchMedia.bind(window); window.matchMedia = (s) => (s === '(pointer: coarse)' ? { ...q('(min-width: 0px)'), matches: true, media: s } : q(s)); });
  const page = await context.newPage();
  page.on('pageerror', (error) => problems.push(`the page failed: ${error.message.slice(0, 200)}`));
  await page.route('**/*', async (r) => {
    const url = new URL(r.request().url());
    const json = (body, status = 200) => r.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) });
    if (url.origin !== BASE) return r.fulfill({ status: 404, body: '' });
    if (/^\/(src|@|node_modules|assets)/.test(url.pathname) || url.pathname === '/' || url.pathname.endsWith('.svg')) return r.continue();
    const route = /^\/listed\/reach\/vector\/(\d+)\/(\d+)\/(\d+)\.mvt$/.exec(url.pathname);
    if (route) {
      const body = tile(kind, ...route.slice(1).map(Number));
      if (!body) return r.fulfill({ status: 204 });
      return r.fulfill({ status: 200, contentType: 'application/vnd.mapbox-vector-tile', body, headers: { 'x-earthx-source': 'copy' } });
    }
    if (url.pathname === '/listed/reach/style') return json({ version: 1, layer: 'data', geometry: kind === 'area' ? 'polygon' : kind, colour: 5, classes: null });
    if (url.pathname === '/stac/collections' && r.request().method() === 'POST') {
      const hits = JSON.parse(r.request().postData() ?? '{}').category === 'land_cover' ? [ENTRY] : [];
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
  const entry = page.locator('.catalogue-entry').filter({ has: page.locator('.catalogue-entry-title', { hasText: 'Reach test' }) });
  await entry.waitFor();
  await entry.locator('.catalogue-action', { hasText: 'Show on map' }).click();
  await page.evaluate(async () => (await import('/src/store.ts')).useAppStore.setState({ catalogueOpen: false, dock: 'layers' }));
  await page.waitForTimeout(300);
  await page.locator('.layer-row').first().locator('button[data-col="zoom"]').click();
  await page.waitForTimeout(2500);
  await page.evaluate(async () => (await import('/src/store.ts')).useAppStore.setState({ dock: null }));
  await page.waitForTimeout(800);
  return { context, page, problems };
}

// The colours of one row of pixels of a PNG (8 bit, RGB or RGBA, one scanline: what a screenshot of a clip one pixel high is).
function row(png) {
  let at = 8;
  let header = null;
  const data = [];
  while (at < png.length) {
    const length = png.readUInt32BE(at);
    const type = png.toString('ascii', at + 4, at + 8);
    const body = png.subarray(at + 8, at + 8 + length);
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
      colour.push(filter === 1 ? (value + left) & 255 : filter === 3 ? (value + (left >> 1)) & 255 : filter === 4 ? (value + left) & 255 : value);
    }
    pixels.push(colour);
  }
  return pixels;
}

// Where the feature is drawn, read from the pixels of rows near the middle of the window: the x of its middle (point, line) or of its right edge (area).
async function locate(page, kind) {
  const middle = Math.round(SIZE.height / 2);
  for (let dy = 0; dy < 120; dy += 1) {
    for (const y of dy === 0 ? [middle] : [middle + dy, middle - dy]) {
      const pixels = row(await page.screenshot({ clip: { x: 0, y, width: SIZE.width, height: 1 }, type: 'png' }));
      const base = pixels[SIZE.width - 300];
      const drawn = pixels.map((p) => p.some((v, i) => Math.abs(v - base[i]) > 12));
      const from = Math.round(SIZE.width / 2) - 150;
      const found = drawn.slice(from, from + 300).map((d, i) => (d ? from + i : -1)).filter((x) => x >= 0);
      if (found.length === 0) continue;
      if (kind === 'area') {
        let x = Math.round(SIZE.width / 2);
        while (drawn[x + 1]) x += 1;
        return { x, y };
      }
      return { x: Math.round((found[0] + found[found.length - 1]) / 2), y };
    }
  }
  return null;
}

async function attempt(page, touch, x, y) {
  await page.evaluate(async () => (await import('/src/store.ts')).useAppStore.getState().chooseClickTarget(null));
  if (touch) await page.touchscreen.tap(x, y);
  else await page.mouse.click(x, y);
  await page.waitForTimeout(500);
  return (await page.locator('aside.inspector[aria-label="Feature attributes"]').count()) === 1;
}

(async () => {
  const browser = await chromium.launch();
  let failed = 0;
  for (const kind of ['point', 'line', 'area']) {
    for (const touch of [false, true]) {
      const { context, page, problems } = await open(browser, kind, touch);
      const at = await locate(page, kind);
      if (!at) problems.push('the feature is not drawn');
      else {
        const mid = at;
        const expect = async (label, x, y, want) => {
          const got = await attempt(page, touch, x, y);
          if (got !== want) problems.push(`${label}: ${got ? 'opened' : 'did not open'} the attributes`);
        };
        const who = touch ? 'tap' : 'click';
        if (kind === 'area') {
          await expect(`${who} inside`, at.x - 40, at.y, true);
          await expect(`${who} 6 px beside`, at.x + 6 + 1, at.y, false);
        } else if (touch) {
          await expect('tap 15 px beside', mid.x + 15, mid.y, true);
          await expect('tap 40 px beside', mid.x + 40, mid.y, false);
        } else {
          await expect('click 3 px beside', mid.x + 3, mid.y, true);
          await expect('click 15 px beside', mid.x + 15, mid.y, false);
        }
      }
      failed += problems.length;
      console.log(`${problems.length ? 'FAIL' : 'ok  '} ${kind} ${touch ? 'touch' : 'mouse'}${problems.length ? `: ${problems.join('; ')}` : ''}`);
      await context.close();
    }
  }
  await browser.close();
  process.exit(failed ? 1 : 0);
})();
