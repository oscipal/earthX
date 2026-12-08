// Browser check of a listed entry's vector layer (A4, adr/0039 §5, docs/plans/anzeige/a4-vektor.md §7). A made-up listed entry with
// `earthx:display` of kind `vector` in the Data catalogue, a made-up style and made-up vector tiles (a protobuf written by hand in this
// script: one layer "data", three polygons that lie side by side over the extent of the entry, with a property "art" and 30 more), in the light and the dark
// theme, at 1280×800, 1280×360 and 360×740; it fails when
//   - the entry does not offer "Show on map" beside "Source", or an entry without vector tiles offers it;
//   - "Show on map" does not put one layer at the top of the layer manager, marked "Vector", or a second click makes a second or reads the style
//     again;
//   - the row of the layer offers processing (its place stays empty), has no "Zoom to layer", or its download is not the page of the provider
//     (a link of `Source` in a new tab, "Download at the provider"); a layer without a link must keep the button locked, a layer of scenes its own;
//   - after "Zoom to layer" the map asks no tile of the route `/listed/{id}/vector/{z}/{x}/{y}.mvt`, or the browser asks a host of the source
//     (`*.example.org`) itself, or the attribution of the block is not on the map;
//   - the legend over the map or under the row does not list the classes of the style with swatches in the colours of the palette;
//   - at 1280×800: the map does not draw the three kinds of polygon in the colours of the palette of the theme (a third of the colour over
//     the background), does not take the other palette when the theme is switched, or does not scale them with the opacity of the layer;
//   - a click on a polygon does not open the settings bar with "Attributes", the first 12 rows of the 31 properties and "1 / 3", the
//     arrows do not turn to the next page, a value with markup in it is not shown as text, or a click on an empty place does not close it;
//   - a panel scrolls or leaves the window;
//   - the page fails.
// It writes a screenshot per case.
//
//   cd frontend && npm run dev &            # the dev server; no backend is needed, the answers are made up here
//   node e2e/vector-layer.cjs               # BASE=http://localhost:5173 OUT=<directory for the screenshots>
//
// Playwright and Chromium are not a dependency of the project (CI does not run this); the cloud session has both. The
// screenshots stay out of the repository.

const { chromium } = require('playwright');
const fs = require('node:fs');
const path = require('node:path');
const zlib = require('node:zlib');

const BASE = process.env.BASE ?? 'http://localhost:5173';
const OUT = process.env.OUT ?? path.join(require('node:os').tmpdir(), 'earthx-vector-layer');
const THEMES = { light: 'normal', dark: 'tech' };
const VIEWPORTS = { wide: { width: 1280, height: 800 }, low: { width: 1280, height: 360 }, narrow: { width: 360, height: 740 } };

// --- a vector tile (Mapbox Vector Tile 2.1) written by hand ---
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
const EXTENT = 4096;
// A rectangle from (`x0`, `y0`) to (`x1`, `y1`): MoveTo, LineTo ×3, ClosePath; clockwise in the tile's own coordinates.
const rectangle = (x0, y0, x1, y1) => [
  (1 << 3) | 1, zigzag(x0), zigzag(y0),
  (3 << 3) | 2, zigzag(x1 - x0), zigzag(0), zigzag(0), zigzag(y1 - y0), zigzag(x0 - x1), zigzag(0),
  (1 << 3) | 7,
];

// Where the data lies: the extent of the entry, cut into three bands from west to east, a class each (`art`).
const EXTENT_OF_DATA = [11.2, 48.2, 11.6, 48.4];
const BANDS = [['Wald', 0], ['Wiese', 1], ['Moor', 2]].map(([art, n]) => [art, EXTENT_OF_DATA[0] + (n * (EXTENT_OF_DATA[2] - EXTENT_OF_DATA[0])) / 3, EXTENT_OF_DATA[0] + ((n + 1) * (EXTENT_OF_DATA[2] - EXTENT_OF_DATA[0])) / 3]);
const mercatorY = (lat) => (1 - Math.log(Math.tan((lat * Math.PI) / 180) + 1 / Math.cos((lat * Math.PI) / 180)) / Math.PI) / 2;

// The tile z/x/y of the data: each band cut to the tile, in the coordinates of the tile; each polygon has `art`, a note with markup in it and
// 29 columns more, 31 properties. `null` for a tile that holds none of the data (the route answers 204).
const COLUMNS = ['art', 'note', ...Array.from({ length: 29 }, (_, i) => `col_${i + 1}`)];
const NOTE = '<b>bold</b>';
function tile(z, x, y) {
  const scale = 2 ** z;
  const toX = (lon) => Math.min(EXTENT, Math.max(0, Math.round((((lon + 180) / 360) * scale - x) * EXTENT)));
  const toY = (lat) => Math.min(EXTENT, Math.max(0, Math.round((mercatorY(lat) * scale - y) * EXTENT)));
  const [top, bottom] = [toY(EXTENT_OF_DATA[3]), toY(EXTENT_OF_DATA[1])];
  const polygons = BANDS.map(([art, west, east]) => [art, toX(west), toX(east)]).filter(([, x0, x1]) => x1 > x0 && bottom > top);
  if (polygons.length === 0) return null;
  const values = [];
  const valueIndex = (value) => {
    if (!values.includes(value)) values.push(value);
    return values.indexOf(value);
  };
  const features = polygons.map(([art, x0, x1]) => {
    const tags = COLUMNS.flatMap((column, key) => [key, valueIndex(column === 'art' ? art : column === 'note' ? NOTE : `value ${column}`)]);
    const body = Buffer.concat([packed(2, tags), field(3, 0, varint(3)), packed(4, rectangle(x0, top, x1, bottom))]);
    return field(2, 2, Buffer.concat([varint(body.length), body]));
  });
  const layer = Buffer.concat([
    field(15, 0, varint(2)),
    text(1, 'data'),
    ...features,
    ...COLUMNS.map((column) => text(3, column)),
    ...values.map((value) => field(4, 2, Buffer.concat([varint(text(1, value).length), text(1, value)]))),
    field(5, 0, varint(EXTENT)),
  ]);
  return field(3, 2, Buffer.concat([varint(layer.length), layer]));
}
const STYLE = {
  version: 1, layer: 'data', geometry: 'polygon', colour: 8,
  classes: { column: 'art', values: [{ value: 'Wald', colour: 5 }, { value: 'Wiese', colour: 6 }] },
};
// The classes and the colour of the layer the three polygons are drawn in: Wald, Wiese, and Moor with the colour of the layer.
const DRAWN = [5, 6, 8];

const listed = (id, title, extra = {}) => ({
  id, type: 'Collection', title, description: 'Made up.', license: 'other', links: [{ rel: 'via', href: `https://data.example.org/${id}` }],
  extent: { spatial: { bbox: [[11.2, 48.2, 11.6, 48.4]] }, temporal: { interval: [[null, null]] } },
  'earthx:entry': 'listed', 'earthx:category': 'land_cover',
  'earthx:listing': { source_url: `https://data.example.org/${id}`, publisher: 'Example Office', approved_on: '2026-11-10' },
  ...extra,
});
const LAND = listed('land', 'Land use', {
  'earthx:display': { kind: 'vector', tier: 'display', attribution: 'Example Survey', legend: true, bounds: [11.2, 48.2, 11.6, 48.4], min_zoom: 0, max_zoom: 14 },
});
const GAUGES = listed('gauges', 'Gauges of the river');

const overlap = (a, b) => a.x < b.x + b.width - 0.5 && b.x < a.x + a.width - 0.5 && a.y < b.y + b.height - 0.5 && b.y < a.y + a.height - 0.5;
const inWindow = (box, size) => box.x >= -0.5 && box.y >= -0.5 && box.x + box.width <= size.width + 0.5 && box.y + box.height <= size.height + 0.5;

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
      // One scanline has nothing above it: Up adds nothing, Average halves the pixel on the left, Paeth is the pixel on the left.
      colour.push(filter === 1 ? (value + left) & 255 : filter === 3 ? (value + (left >> 1)) & 255 : filter === 4 ? (value + left) & 255 : value);
    }
    pixels.push(colour);
  }
  return pixels;
}
const near = (a, b, tolerance = 5) => a.every((v, i) => Math.abs(v - b[i]) <= tolerance);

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
      const route = /^\/listed\/land\/vector\/(\d+)\/(\d+)\/(\d+)\.mvt$/.exec(url.pathname);
      if (route) {
        // The tile as it is: the route of `api` sends it gzipped with `Content-Encoding`, which the browser takes off; `fulfill` of Playwright
        // does not, and the map would read the bytes of the archive. 204 where the tile holds none of the data, as the route does.
        const body = tile(...route.slice(1).map(Number));
        if (!body) return r.fulfill({ status: 204 });
        return r.fulfill({ status: 200, contentType: 'application/vnd.mapbox-vector-tile', body, headers: { 'x-earthx-source': 'copy' } });
      }
      if (url.pathname === '/listed/land/style') return json(STYLE);
      return r.fulfill({ status: 404, body: '' });
    }
    if (url.pathname === '/stac/collections' && r.request().method() === 'POST') {
      const body = JSON.parse(r.request().postData() ?? '{}');
      const hits = body.category === 'land_cover' ? [GAUGES, LAND] : [];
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

  // What a token of the page is, as the browser resolves it: `rgb(r, g, b)` read back as numbers.
  const colourOf = (token) =>
    page.evaluate((name) => {
      const probe = document.createElement('span');
      probe.style.color = `var(${name})`;
      document.querySelector('.app').append(probe);
      const value = getComputedStyle(probe).color;
      probe.remove();
      return value.match(/\d+(?:\.\d+)?/gu).slice(0, 3).map(Number);
    }, token);

  await page.locator('#rail-catalogue').click();
  const entry = (title) => page.locator('.catalogue-entry').filter({ has: page.locator('.catalogue-entry-title', { hasText: title }) });
  await entry('Land use').waitFor();
  const actions = async (title) => (await entry(title).locator('.catalogue-action').allTextContents()).map((t) => t.trim());
  const land = await actions('Land use');
  if (JSON.stringify(land) !== JSON.stringify(['Show on map', 'Source'])) problems.push(`the entry offers ${JSON.stringify(land)}`);
  const gauges = await actions('Gauges of the river');
  if (JSON.stringify(gauges) !== JSON.stringify(['Source'])) problems.push(`an entry without vector tiles offers ${JSON.stringify(gauges)}`);
  await entry('Land use').locator('.catalogue-action', { hasText: 'Show on map' }).click();
  await entry('Land use').locator('.catalogue-action', { hasText: 'Show on map' }).click();
  await page.evaluate(async () => (await import('/src/store.ts')).useAppStore.setState({ catalogueOpen: false, dock: 'layers' }));
  await page.waitForTimeout(300);

  const rows = page.locator('.layer-row');
  if ((await rows.count()) !== 1) problems.push(`${await rows.count()} layers instead of one`);
  const layerRow = rows.first();
  const mark = await layerRow.locator('.lm-name .badge').allTextContents();
  if (JSON.stringify(mark) !== JSON.stringify(['Vector'])) problems.push(`the row is marked ${JSON.stringify(mark)}`);
  const processTag = await layerRow.locator('[data-col="process"]').evaluate((el) => `${el.tagName}.${el.className}`).catch(() => 'none');
  if (processTag !== 'SPAN.lm-slot') problems.push(`the place "process" holds ${processTag}`);
  // The download is the page of the provider, the link of "Source", in a new tab (A12g).
  const provider = await layerRow.locator('[data-col="download"]').evaluate((el) => ({ tag: el.tagName, href: el.getAttribute('href'), target: el.target, tip: el.getAttribute('data-tip') })).catch(() => null);
  if (!provider || provider.tag !== 'A' || !/^https:\/\/data\.example\.org\//.test(provider.href ?? '') || provider.target !== '_blank' || provider.tip !== 'Download at the provider') problems.push(`the download holds ${JSON.stringify(provider)}`);
  const zoom = layerRow.locator('button[data-col="zoom"]');
  if ((await zoom.count()) !== 1) problems.push('the row has no "Zoom to layer"');
  else await zoom.click();
  await page.waitForTimeout(2500);

  const tiles = asked.filter((p) => /^\/listed\/land\/vector\/.+\.mvt$/.test(p));
  if (tiles.length === 0) problems.push('the map asked no tile of the route');
  const styles = asked.filter((p) => p === '/listed/land/style');
  if (styles.length !== 1) problems.push(`the style was asked ${styles.length} times instead of once`);
  const foreign = asked.filter((p) => p.startsWith('source') || (p.startsWith('/listed/') && !p.startsWith('/listed/land/')));
  if (foreign.length) problems.push(`the page asked ${JSON.stringify([...new Set(foreign)])}`);
  if (!(await page.locator('.maplibregl-ctrl-attrib-inner').innerText()).includes('Example Survey')) problems.push('the attribution of the block is not on the map');

  // The legend over the map and the one under the row: the classes of the style, a swatch each in the colour of the palette.
  if (await page.locator('.map-legend.folded:not(.unfolded), .map-legend.docked:not(.unfolded)').count()) {
    await page.locator('.map-legend .legend-title').click();
    await page.waitForTimeout(200);
  }
  for (const [where, selector] of [['over the map', '.map-legend .legend'], ['under the row', '#dock-layers .lm-legend']]) {
    const items = page.locator(`${selector} .legend-classes li`);
    const names = await items.allTextContents();
    if (JSON.stringify(names.map((t) => t.trim())) !== JSON.stringify(['Wald', 'Wiese'])) problems.push(`the legend ${where} lists ${JSON.stringify(names)}`);
    else {
      for (const [n, index] of [[0, 5], [1, 6]]) {
        const swatch = await items.nth(n).locator('.class-swatch').evaluate((el) => getComputedStyle(el).backgroundColor.match(/\d+(?:\.\d+)?/gu).slice(0, 3).map(Number));
        if (!near(swatch, await colourOf(`--data-class-${index}`), 1)) problems.push(`the swatch ${n} ${where} is not the colour ${index} of the palette: ${swatch}`);
      }
    }
  }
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

  // The map is clear to see: no panel of the dock over it, and the pixels of a line across it are read.
  await page.evaluate(async () => (await import('/src/store.ts')).useAppStore.setState({ dock: null }));
  await page.waitForTimeout(800);
  const line = { x: 450, y: Math.round(size.height / 2), width: 450, height: 1 };
  const drawn = async (opacity) => {
    const bg = await colourOf('--map-bg');
    const pixels = row(await page.screenshot({ clip: line, type: 'png' }));
    const missing = [];
    for (const index of DRAWN) {
      const class_ = await colourOf(`--data-class-${index}`);
      const want = class_.map((c, i) => Math.round(0.35 * opacity * c + (1 - 0.35 * opacity) * bg[i]));
      if (!pixels.some((p) => near(p, want, 6))) missing.push(index);
    }
    return missing;
  };
  if (viewport === 'wide') {
    const missing = await drawn(1);
    if (missing.length) problems.push(`the map does not draw the colours ${missing} of the palette`);
    await page.evaluate(async () => {
      const { useAppStore } = await import('/src/store.ts');
      useAppStore.getState().setLayerOpacity(useAppStore.getState().layers[0].id, 0.5);
    });
    await page.waitForTimeout(600);
    if ((await drawn(0.5)).length) problems.push('the map does not scale the colours with the opacity of the layer');
    await page.evaluate(async () => {
      const { useAppStore } = await import('/src/store.ts');
      useAppStore.getState().setLayerOpacity(useAppStore.getState().layers[0].id, 1);
    });
    if (theme === 'light') {
      await page.evaluate(async () => (await import('/src/store.ts')).useAppStore.getState().setAppearance('dark'));
      await page.waitForTimeout(800);
      if ((await drawn(1)).length) problems.push('the map does not take the colours of the other theme');
    }
  }

  // A click on a polygon: the attributes in the settings bar, a page at a time, as text.
  await page.mouse.click(size.width / 2, size.height / 2);
  await page.waitForTimeout(500);
  const bar = page.locator('aside.inspector[aria-label="Feature attributes"]');
  if ((await bar.count()) !== 1 || !(await bar.isVisible())) problems.push('a click on a polygon opens no bar with the attributes');
  else {
    const headings = await bar.locator('.insp-heading').allTextContents();
    if (JSON.stringify(headings) !== JSON.stringify(['Attributes'])) problems.push(`the bar has the sections ${JSON.stringify(headings)}`);
    const names = await bar.locator('.attr-name').allTextContents();
    const range = (await bar.locator('.attr-pages .dataset-page-count').innerText()).trim();
    if (viewport === 'wide') {
      if (names.length !== 12 || names[0] !== 'art' || names[1] !== 'note') problems.push(`the first page has ${names.length} rows, from ${names[0]}, ${names[1]}`);
      if (range !== '1 / 3') problems.push(`the counter reads "${range}"`);
    } else if (!/^1 \/ \d+$/.test(range)) problems.push(`the counter reads "${range}"`);
    const note = bar.locator('.attr-value').nth(1);
    if ((await note.innerText()) !== NOTE || (await note.locator('*').count()) !== 0) problems.push('a value with markup in it is not shown as text');
    const first = names.length;
    await bar.locator('[aria-label="Next page"]').click();
    const next = (await bar.locator('.attr-pages .dataset-page-count').innerText()).trim();
    if (next !== `2 / ${Math.ceil(31 / first)}`) problems.push(`the next page reads "${next}"`);
    if (await scrolls('aside.inspector[aria-label="Feature attributes"]')) problems.push('the bar with the attributes scrolls');
    const box = await bar.boundingBox();
    if (box && !inWindow(box, size)) problems.push('the bar with the attributes leaves the window');
  }
  fs.mkdirSync(OUT, { recursive: true });
  await page.screenshot({ path: path.join(OUT, `vector-layer-${theme}-${viewport}.png`) });

  // A click on an empty place: the bar gives way again. The map is zoomed out first, so that there is one away from the polygons; in a low or
  // narrow window the bar lies over the middle of the map, so this is looked at in the wide one.
  if (viewport === 'wide') {
    await page.mouse.move(size.width / 2, size.height / 2);
    await page.mouse.wheel(0, 2500);
    await page.waitForTimeout(1500);
    await page.mouse.click(Math.round(size.width * 0.3), Math.round(size.height * 0.3));
    await page.waitForTimeout(400);
    if ((await bar.count()) !== 0) problems.push('a click on an empty place leaves the bar with the attributes');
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
