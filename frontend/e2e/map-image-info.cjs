// Browser check of the click on a WMS (A13b, docs/plans/anzeige/a13-wms-klick.md §7). Made-up listed entries with `earthx:display` of kind `map_wms` (one
// with `info`, one without, one of the tier `display_unmodified`), made-up tiles and a made-up route `/listed/{id}/info/{z}/{x}/{y}/{i}/{j}`, in the light and
// the dark theme, at 1280×800, 1280×360 and 360×740; it fails when
//   - a click on the picture does not ask the route once, 500 ms or more after the click, for the tile the map drew there (a tile the map asked of the source
//     of the picture itself, at the level it asked) and the pixel under the pointer (computed here again from the point under the pointer);
//   - the answer does not open the settings bar with the section "Attributes": a head for each feature, its rows as text (markup stays text), the pages
//     "n / n" of at most 12 lines, each starting with a head (repeated where a feature goes on) and none ending with one, the arrows turning through all of them, or the bar scrolls or leaves the window;
//   - "Loading data" does not stand in the status line while a slow answer is awaited;
//   - nothing at the place does not say "No features at this point …", a source that gave nothing (`502`) does not say "The source gave no attributes" with
//     a "Retry" that asks the same tile and pixel again, a network that failed, an answer of no shape or another status (`503`) does not say "Attributes
//     could not be loaded" with a "Retry", a busy source (`429`, `Retry-After: 2`) does not lock "Retry" with the reason for about two
//     seconds, or a WMS that is gone (`410`) does not say "This WMS is no longer available" without "Retry";
//   - three clicks within a third of a second ask more than once, or the question is not the one of the last click; a double click asks at all;
//   - a click on a picture of the tier `display_unmodified` or of an entry without `info` asks, or hides the picture below it from the click;
//   - a click beside every picture asks, or does not close the bar that is open; Esc closes the bar;
//   - the red x does not close the bar;
//   - the browser asks a host of the source (`*.example.org`) itself, or the page fails.
// It writes a screenshot per case.
//
//   cd frontend && npm run dev &            # the dev server; no backend is needed, the answers are made up here
//   node e2e/map-image-info.cjs             # BASE=http://localhost:5173 OUT=<directory for the screenshots>
//
// Playwright and Chromium are not a dependency of the project (CI does not run this); the cloud session has both. The
// screenshots stay out of the repository.

const { chromium } = require('playwright');
const fs = require('node:fs');
const path = require('node:path');
const zlib = require('node:zlib');

const BASE = process.env.BASE ?? 'http://localhost:5173';
const OUT = process.env.OUT ?? path.join(require('node:os').tmpdir(), 'earthx-map-image-info');
const THEMES = { light: 'normal', dark: 'tech' };
const VIEWPORTS = { wide: { width: 1280, height: 800 }, low: { width: 1280, height: 360 }, narrow: { width: 360, height: 740 } };
const GAP_MS = 500;
// `THEME=dark VIEWPORT=low node e2e/map-image-info.cjs` runs one case.
const ONLY = { theme: process.env.THEME, viewport: process.env.VIEWPORT };

// A PNG of `width` × `height` in one translucent colour, made here so that nothing is fetched.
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
  const row = Buffer.alloc(1 + width * 4);
  for (let x = 0; x < width; x += 1) row.set([60, 120, 220, 110], 1 + x * 4);
  return Buffer.concat([
    Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]),
    chunk('IHDR', header),
    chunk('IDAT', zlib.deflateSync(Buffer.concat(Array.from({ length: height }, () => row)))),
    chunk('IEND', Buffer.alloc(0)),
  ]);
}
const TILE = png(256, 256);

const listed = (id, title, display) => ({
  id, type: 'Collection', title, description: 'Made up.', license: 'other', links: [{ rel: 'via', href: `https://data.example.org/${id}` }],
  extent: { spatial: { bbox: [[11, 48, 12, 49]] }, temporal: { interval: [[null, null]] } },
  'earthx:entry': 'listed', 'earthx:category': 'water',
  'earthx:listing': { source_url: `https://data.example.org/${id}`, publisher: 'Example Office', approved_on: '2026-11-10' },
  'earthx:display': { kind: 'map_wms', tier: 'display', attribution: 'Example Survey', legend: false, bounds: [11, 48, 12, 49], min_zoom: 0, max_zoom: 18, ...display },
});
const RIVERS = listed('rivers', 'Rivers map', { info: true });
const PLAIN = listed('plain', 'Plain map', {});
const FIXED = listed('fixed', 'Fixed map', { tier: 'display_unmodified' });

// What the route answers, by mode.
const ROWS = {
  features: [
    { layer: 'Rivers', rows: Array.from({ length: 11 }, (_, n) => ({ name: `attribute_${n + 1}`, value: `value ${n + 1}` })).concat([{ name: 'note', value: '<img src=x onerror="window.__pwned=1"><b>bold</b>' }]) },
    { rows: [{ name: 'gauge', value: 'https://data.example.org/gauge' }, { name: 'long', value: 'x'.repeat(400) }] },
  ],
};

// The tile and the pixel of a point, from the formula of the web mercator tiles, written here again and not taken from the page.
function place(lng, lat, z) {
  const n = 2 ** z;
  const phi = (lat * Math.PI) / 180;
  const fx = ((lng + 180) / 360) * n;
  const fy = ((1 - Math.log(Math.tan(phi) + 1 / Math.cos(phi)) / Math.PI) / 2) * n;
  return { z, x: Math.floor(fx), y: Math.floor(fy), i: Math.floor((fx - Math.floor(fx)) * 256), j: Math.floor((fy - Math.floor(fy)) * 256) };
}

// Runs `fn(map, arg)` in the page on the MapLibre map of the app, found through React's fibre of its container.
const onMap = (page, fn, arg) =>
  page.evaluate(
    ({ source, arg: given }) => {
      const el = document.querySelector('.maplibregl-map');
      let fiber = el[Object.keys(el).find((k) => k.startsWith('__reactFiber$'))];
      for (; fiber; fiber = fiber.return) {
        for (let hook = fiber.memoizedState; hook && typeof hook === 'object'; hook = hook.next) {
          const held = hook.memoizedState?.current;
          if (held && typeof held.getStyle === 'function') return new Function('map', 'arg', `return (${source})(map, arg)`)(held, given);
        }
      }
      return null;
    },
    { source: fn.toString(), arg },
  );

const inWindow = (box, size) => box.x >= -0.5 && box.y >= -0.5 && box.x + box.width <= size.width + 0.5 && box.y + box.height <= size.height + 0.5;

async function check(browser, theme, viewport) {
  const problems = [];
  const page = { current: null };
  try {
    await run(browser, theme, viewport, problems, page);
  } catch (error) {
    problems.push(`the check stopped: ${String(error.message).split('\n')[0]}`);
    fs.mkdirSync(OUT, { recursive: true });
    await page.current?.screenshot({ path: path.join(OUT, `map-image-info-stopped-${theme}-${viewport}.png`) }).catch(() => undefined);
  }
  await page.current?.context().close().catch(() => undefined);
  return problems;
}

async function run(browser, theme, viewport, problems, shown) {
  const size = VIEWPORTS[viewport];
  const tiles = [];
  const questions = [];
  const foreign = [];
  let mode = 'features';
  const context = await browser.newContext({ viewport: size });
  await context.addInitScript((t) => localStorage.setItem('earthx.theme', t), THEMES[theme]);
  const page = await context.newPage();
  shown.current = page;
  page.on('pageerror', (error) => problems.push(`the page failed: ${error.message.slice(0, 200)}`));
  await page.route('**/*', async (r) => {
    const url = new URL(r.request().url());
    const json = (body, status = 200) => r.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) });
    if (url.origin !== BASE) {
      if (url.host.endsWith('example.org')) foreign.push(url.host);
      return r.fulfill({ status: 404, body: '' });
    }
    if (/^\/(src|@|node_modules|assets)/.test(url.pathname) || url.pathname === '/' || url.pathname.endsWith('.svg')) return r.continue();
    const tile = /^\/listed\/(\w+)\/map\/(\d+)\/(\d+)\/(\d+)$/.exec(url.pathname);
    if (tile) {
      tiles.push({ id: tile[1], z: Number(tile[2]), x: Number(tile[3]), y: Number(tile[4]) });
      return r.fulfill({ status: 200, contentType: 'image/png', body: TILE, headers: { 'x-earthx-source': 'service' } });
    }
    const info = /^\/listed\/(\w+)\/info\/(\d+)\/(\d+)\/(\d+)\/(\d+)\/(\d+)$/.exec(url.pathname);
    if (info) {
      const [id, z, x, y, i, j] = [info[1], ...info.slice(2).map(Number)];
      questions.push({ id, z, x, y, i, j, at: Date.now() });
      if (mode === 'slow') await new Promise((resolve) => setTimeout(resolve, 1500));
      if (mode === 'empty') return json({ features: [] });
      if (mode === 'nothing') return r.fulfill({ status: 502, body: '' });
      if (mode === 'broken') return r.abort('connectionreset');
      if (mode === 'shape') return r.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ features: 'none' }) });
      if (mode === 'down') return r.fulfill({ status: 503, body: '' });
      if (mode === 'busy') return r.fulfill({ status: 429, headers: { 'retry-after': '2' }, body: '' });
      if (mode === 'gone') return r.fulfill({ status: 410, body: '' });
      return r.fulfill({ status: 200, contentType: 'application/json', headers: { 'cache-control': 'private, no-cache', 'x-earthx-source': 'service' }, body: JSON.stringify(ROWS) });
    }
    if (url.pathname.startsWith('/listed/')) return r.fulfill({ status: 404, body: '' });
    if (url.pathname === '/stac/collections') return json({ collections: [], links: [] });
    if (url.pathname === '/catalogue/categories') return json({ categories: [] });
    if (url.pathname === '/catalogue/display') return json({ wms: true });
    if (url.pathname === '/catalogue/regions') return json({ regions: [] });
    if (url.pathname === '/colormaps') return json({ groups: [] });
    return json({ detail: 'not made up' }, 404);
  });
  await page.goto(BASE);
  await page.locator('.app-rail').waitFor();
  // The entries go on the map the way "Show on map" puts them: the plain and the fixed one under the one with `info`, which lies at the top.
  await page.evaluate(
    async (entries) => {
      const { useAppStore } = await import('/src/store.ts');
      for (const entry of entries) useAppStore.getState().showMapImage(entry);
      // A narrow window shows the panel of the rail over the whole map: it is closed, as the user would.
      useAppStore.setState({ dock: null });
    },
    [PLAIN, FIXED, RIVERS],
  );
  await onMap(page, (map) => map.jumpTo({ center: [11.5, 48.5], zoom: 10.3 }));
  // The page may take long to load on a cold dev server: the check starts when the map has asked the picture for its tiles.
  for (let waited = 0; waited < 30000 && !tiles.some((t) => t.id === 'rivers'); waited += 250) await page.waitForTimeout(250);
  await page.waitForTimeout(1000);

  const bar = page.locator('aside.inspector[aria-label="Feature attributes"]');
  const barOpen = async () => (await bar.count()) > 0 && (await bar.isVisible());
  const asked = () => questions.length;
  const centre = async () => {
    const box = await page.locator('.maplibregl-map').boundingBox();
    // A narrow window shows the bar as a sheet over the lower part of the map: the clicks go to the part above it.
    // Whole pixels: a browser gives a mouse event whole pixels, and a tile pixel is wider than one of the screen.
    return { x: Math.round(box.x + box.width / 2) + 3, y: Math.round(box.y + box.height * (viewport === 'narrow' ? 0.3 : 0.5)) + 5 };
  };
  const lngLatAt = (point) =>
    onMap(page, (map, p) => {
      const rect = map.getContainer().getBoundingClientRect();
      const { lng, lat } = map.unproject([p.x - rect.left, p.y - rect.top]);
      return { lng, lat, zoom: map.getZoom() };
    }, point);

  // --- the place of a click ---
  const level = new Set(tiles.filter((t) => t.id === 'rivers').map((t) => t.z));
  if (level.size !== 1) problems.push(`the map asked the picture for levels ${JSON.stringify([...level])}`);
  const point = await centre();
  const under = await lngLatAt(point);
  const before = Date.now();
  await page.mouse.click(point.x, point.y);
  await page.waitForTimeout(GAP_MS - 150);
  if (asked() !== 0) problems.push('the route was asked before the gap of 500 ms');
  await page.waitForTimeout(900);
  if (asked() !== 1) problems.push(`${asked()} questions for one click`);
  else {
    const q = questions[0];
    if (q.id !== 'rivers') problems.push(`the question went to "${q.id}", not to the picture at the top that offers it`);
    if (q.at - before < GAP_MS - 20) problems.push(`the question came ${q.at - before} ms after the click`);
    const want = place(under.lng, under.lat, q.z);
    if (JSON.stringify({ x: q.x, y: q.y, i: q.i, j: q.j }) !== JSON.stringify({ x: want.x, y: want.y, i: want.i, j: want.j })) {
      problems.push(`the question is ${JSON.stringify(q)}, the point under the pointer is ${JSON.stringify(want)}`);
    }
    if (!level.has(q.z)) problems.push(`the question is for level ${q.z}, the map drew level ${JSON.stringify([...level])}`);
    if (!tiles.some((t) => t.id === 'rivers' && t.z === q.z && t.x === q.x && t.y === q.y)) problems.push('the tile of the question is none the map asked the route for');
  }

  // --- the answer in the settings bar ---
  if (!(await barOpen())) problems.push('the answer did not open the settings bar');
  else {
    // The lines of all pages, in order. A window that is low holds fewer lines on a page, never more than 12. Every page starts with a head, the head of the
    // feature its first row belongs to (repeated where the feature goes on), and none ends with a head (A13 F18).
    const pageLines = [];
    for (let guard = 0; guard < 16; guard += 1) {
      const lines = [];
      for (const li of await bar.locator('.attr-rows li').all()) {
        const head = (await li.getAttribute('class')) === 'attr-head';
        lines.push({
          head,
          name: ((await li.locator('.attr-name, .attr-title').first().textContent()) ?? ''),
          value: (await li.locator('.attr-value').count()) ? await li.locator('.attr-value').textContent() : null,
        });
      }
      if (lines.length > 12 || lines.length === 0) problems.push(`a page has ${lines.length} lines`);
      pageLines.push(lines);
      const next = bar.locator('.attr-pages [aria-label="Next page"]');
      if ((await next.getAttribute('aria-disabled')) === 'true') break;
      await next.click();
    }
    const pages = pageLines.length;
    const counter = (await bar.locator('.attr-pages .dataset-page-count').textContent())?.trim();
    if (counter !== `${pages} / ${pages}`) problems.push(`the pages say "${counter}" on the last of ${pages}`);
    pageLines.forEach((lines, n) => {
      if (!lines[0]?.head) problems.push(`page ${n + 1} does not start with a head`);
      if (lines.at(-1)?.head) problems.push(`page ${n + 1} ends with a head`);
    });
    const rows = [];
    for (const lines of pageLines) {
      let owner = '';
      for (const line of lines) {
        if (line.head) owner = line.name;
        else rows.push({ owner, name: line.name, value: line.value });
      }
    }
    const want = [
      ...Array.from({ length: 11 }, (_, n) => ({ owner: 'Rivers', name: `attribute_${n + 1}`, value: `value ${n + 1}` })),
      { owner: 'Rivers', name: 'note', value: ROWS.features[0].rows[11].value },
      { owner: 'Feature 2', name: 'gauge', value: 'https://data.example.org/gauge' },
      { owner: 'Feature 2', name: 'long', value: 'x'.repeat(400) },
    ];
    if (JSON.stringify(rows) !== JSON.stringify(want)) problems.push(`the rows are ${JSON.stringify(rows).slice(0, 300)}`);
    if (pages < 2) problems.push('16 lines are on one page');
    if ((await bar.locator('.vc-title').textContent()) !== 'Rivers map') problems.push('the head of the bar does not carry the name of the layer');
    if ((await bar.locator('.attr-rows img, .attr-rows b, .attr-rows a').count()) !== 0) problems.push('a value was drawn as markup');
    if (await page.evaluate(() => window.__pwned === 1)) problems.push('the markup of a value ran');
    const box = await bar.boundingBox();
    if (box && !inWindow(box, size)) problems.push('the settings bar leaves the window');
    const scrolls = await bar.locator('.insp-body').evaluate((el) => el.scrollHeight > el.clientHeight + 1);
    if (scrolls) problems.push('the settings bar scrolls');
    fs.mkdirSync(OUT, { recursive: true });
    await page.screenshot({ path: path.join(OUT, `map-image-info-rows-${theme}-${viewport}.png`) });
    await page.keyboard.press('Escape');
    if (!(await barOpen())) problems.push('Esc closed the settings bar');
  }

  // --- the states of an answer ---
  const stateOf = async (next, click) => {
    mode = next;
    const from = asked();
    const at = click ?? point;
    await page.mouse.click(at.x, at.y);
    await page.waitForTimeout(GAP_MS + 700);
    if (asked() !== from + 1) problems.push(`${next}: ${asked() - from} questions for one click`);
    const text = (await bar.locator('.attr-state p, p.attr-state').allTextContents()).join('|');
    const scrolls = (await barOpen()) && (await bar.locator('.insp-body').evaluate((el) => el.scrollHeight > el.clientHeight + 1));
    if (scrolls) problems.push(`${next}: the settings bar scrolls`);
    return text;
  };
  const retry = bar.locator('button', { hasText: 'Retry' });

  const emptyText = await stateOf('empty', { x: point.x + 40, y: point.y + 20 });
  if (emptyText !== 'No features at this point — click on something the image shows') problems.push(`nothing found says "${emptyText}"`);
  if ((await retry.count()) !== 0) problems.push('nothing found offers "Retry"');
  await page.screenshot({ path: path.join(OUT, `map-image-info-empty-${theme}-${viewport}.png`) });

  const nothingText = await stateOf('nothing');
  if (nothingText !== 'The source gave no attributes') problems.push(`no answer says "${nothingText}"`);
  if ((await retry.count()) !== 1) problems.push('no answer does not offer "Retry"');
  else {
    const last = { ...questions.at(-1) };
    mode = 'features';
    await retry.click();
    await page.waitForTimeout(GAP_MS + 700);
    const again = questions.at(-1);
    if (questions.length !== asked() || JSON.stringify([again.z, again.x, again.y, again.i, again.j]) !== JSON.stringify([last.z, last.x, last.y, last.i, last.j])) problems.push('"Retry" did not ask the same tile and pixel');
    if ((await bar.locator('.attr-head').count()) === 0) problems.push('"Retry" did not bring the rows');
  }

  // Not a refusal of the source but a failure on the way: the network, an answer of no shape, another status. Another text, the same "Retry".
  for (const failure of ['broken', 'shape', 'down']) {
    const failText = await stateOf(failure);
    if (failText !== 'Attributes could not be loaded') problems.push(`${failure} says "${failText}"`);
    if ((await retry.count()) !== 1) problems.push(`${failure} does not offer "Retry"`);
    else if ((await retry.getAttribute('aria-disabled')) === 'true') problems.push(`"Retry" is locked after ${failure}`);
    if (failure === 'broken') await page.screenshot({ path: path.join(OUT, `map-image-info-failed-${theme}-${viewport}.png`) });
  }

  const busyText = await stateOf('busy');
  if (busyText !== 'The source gave no attributes') problems.push(`a busy source says "${busyText}"`);
  if ((await retry.count()) !== 1) problems.push('a busy source does not offer "Retry"');
  else if ((await retry.getAttribute('aria-disabled')) !== 'true') problems.push('"Retry" of a busy source is not locked');
  else if ((await retry.getAttribute('data-tip')) !== 'The source is busy — try again in a moment') problems.push('the lock of "Retry" has no reason');
  await page.screenshot({ path: path.join(OUT, `map-image-info-busy-${theme}-${viewport}.png`) });
  await page.waitForTimeout(1600);
  if ((await retry.count()) === 1 && (await retry.getAttribute('aria-disabled')) === 'true') problems.push('"Retry" is still locked after the time the source named');

  const goneText = await stateOf('gone');
  if (goneText !== 'This WMS is no longer available') problems.push(`a WMS that is gone says "${goneText}"`);
  if ((await retry.count()) !== 0) problems.push('a WMS that is gone offers "Retry"');

  // --- "Loading data" while a slow answer is awaited ---
  mode = 'slow';
  const slowFrom = asked();
  await page.mouse.click(point.x - 30, point.y - 20);
  await page.waitForTimeout(GAP_MS + 900);
  const busy = await page.locator('.status-stack .toast.busy').allTextContents();
  if (!busy.some((t) => t.trim() === 'Loading data')) problems.push(`the status line says ${JSON.stringify(busy)} while the answer is awaited`);
  if (!(await barOpen())) problems.push('the bar that was open closed while the answer is awaited');
  await page.waitForTimeout(1500);
  if (asked() !== slowFrom + 1) problems.push('the slow question was asked more than once');
  if ((await page.locator('.status-stack .toast.busy').count()) !== 0) problems.push('"Loading data" stays after the answer');

  // --- clicks that come fast, a double click ---
  mode = 'features';
  const rapidFrom = asked();
  const clicks = [[-60, 0], [-40, 10], [20, 30]];
  for (const [dx, dy] of clicks) {
    await page.mouse.click(point.x + dx, point.y + dy);
    await page.waitForTimeout(80);
  }
  await page.waitForTimeout(GAP_MS + 700);
  if (asked() !== rapidFrom + 1) problems.push(`${asked() - rapidFrom} questions for three clicks within a third of a second`);
  else {
    const q = questions.at(-1);
    const last = await lngLatAt({ x: point.x + 20, y: point.y + 30 });
    const want = place(last.lng, last.lat, q.z);
    if (q.x !== want.x || q.y !== want.y || q.i !== want.i || q.j !== want.j) problems.push('the question is not the one of the last click');
  }
  const zoomBefore = (await lngLatAt(point)).zoom;
  const doubleFrom = asked();
  await page.mouse.dblclick(point.x + 10, point.y - 10);
  await page.waitForTimeout(GAP_MS + 900);
  if (asked() !== doubleFrom) problems.push('a double click asked the route');
  if ((await lngLatAt(point)).zoom <= zoomBefore) problems.push('a double click did not zoom the map');

  // --- the picture that is not asked, a click beside every picture ---
  await onMap(page, (map) => map.jumpTo({ center: [11.5, 48.5], zoom: 10.3 }));
  await page.waitForTimeout(600);
  await page.evaluate(async () => {
    const { useAppStore } = await import('/src/store.ts');
    const s = useAppStore.getState();
    // The picture with `info` is hidden: the click is for the ones below it, and neither of them offers it.
    s.layers.filter((l) => l.mapImage?.entryId === 'rivers').forEach((l) => s.toggleLayerVisible(l.id));
  });
  const hiddenFrom = asked();
  await page.mouse.click(point.x, point.y);
  await page.waitForTimeout(GAP_MS + 700);
  if (asked() !== hiddenFrom) problems.push('a picture without `info` or of the tier `display_unmodified`, or a hidden one, was asked');
  if (await barOpen()) problems.push('a click on pictures that cannot be asked left the bar open');
  await page.evaluate(async () => {
    const { useAppStore } = await import('/src/store.ts');
    const s = useAppStore.getState();
    s.layers.filter((l) => l.mapImage?.entryId === 'rivers').forEach((l) => s.toggleLayerVisible(l.id));
  });
  await page.mouse.click(point.x, point.y);
  await page.waitForTimeout(GAP_MS + 700);
  if (!(await barOpen())) problems.push('the picture that was shown again did not answer');
  const closeFrom = asked();
  await bar.locator('.close-x').click();
  await page.waitForTimeout(300);
  if (await barOpen()) problems.push('the red x did not close the bar');
  await page.mouse.click(point.x, point.y);
  await page.waitForTimeout(GAP_MS + 700);
  if (asked() !== closeFrom + 1) problems.push('the click after the red x did not ask');
  await onMap(page, (map) => map.jumpTo({ center: [20, 40], zoom: 10.3 }));
  await page.waitForTimeout(600);
  const outsideFrom = asked();
  await page.mouse.click(point.x, point.y);
  await page.waitForTimeout(GAP_MS + 700);
  if (asked() !== outsideFrom) problems.push('a click beside every picture asked');
  if (await barOpen()) problems.push('a click beside every picture left the bar open');

  if (foreign.length) problems.push(`the browser asked ${JSON.stringify([...new Set(foreign)])}`);
}

(async () => {
  const browser = await chromium.launch();
  let failed = 0;
  for (const theme of Object.keys(THEMES)) {
    for (const viewport of Object.keys(VIEWPORTS)) {
      if ((ONLY.theme && ONLY.theme !== theme) || (ONLY.viewport && ONLY.viewport !== viewport)) continue;
      const problems = await check(browser, theme, viewport);
      failed += problems.length;
      console.log(`${problems.length ? 'FAIL' : 'ok  '} ${theme} ${viewport}${problems.length ? `: ${problems.join('; ')}` : ''}`);
    }
  }
  await browser.close();
  console.log(`screenshots in ${OUT}`);
  process.exit(failed ? 1 : 0);
})();
