// The enforced CSP of the proxy against what the page loads from foreign hosts (M6-18 PR 2; M6-12 §6.1a), in a real browser:
//   1. A search result of a dataset with quicklooks whose thumbnail lies on a foreign asset host: the quicklook is drawn on the map
//      (the colour of the image in the middle of the map) and the browser reports no violation of the policy.
//   2. The originals of a dataset with `access.cors: true` are fetched by the page (HEAD, GET, mode cors): a fetch to each asset host of
//      such a dataset in backend/catalog/datasets passes the policy.
//   3. The policy holds: a fetch to a host it does not name and an image over plain http are both reported, and nothing else is.
// The policy is the one of deploy/proxy/Caddyfile, put on the page as a response header. The dev server needs inline scripts and
// styles (the preamble of React refresh, the CSS of Vite), so script-src and style-src are widened here, and only they; img-src and
// connect-src are those of the Caddyfile. The socket of the dev server (ws:) is not counted.
//
//   cd frontend && npm run dev &            # the dev server; no backend is needed, the answers are made up here
//   node e2e/csp-foreign-hosts.cjs          # BASE=http://localhost:5173 OUT=<directory for the screenshots>
//
// Playwright and Chromium are not a dependency of the project (CI does not run this); the cloud session has both.

const { chromium } = require('playwright');
const fs = require('node:fs');
const path = require('node:path');
const zlib = require('node:zlib');

const BASE = process.env.BASE ?? 'http://localhost:5173';
const OUT = process.env.OUT ?? path.join(require('node:os').tmpdir(), 'earthx-csp-foreign-hosts');
const REPO = path.join(__dirname, '..', '..');
const RED = [230, 40, 40];
const BBOX = [7.6, 46.9, 10.4, 48.7];
const UNLISTED = 'https://not-in-the-csp.example';

let checks = 0;
const problems = [];
const expect = (what, ok, detail = '') => {
  checks += 1;
  if (!ok) problems.push(`${what}${detail ? `: ${detail}` : ''}`);
};

// The policy of the Caddyfile as the browser gets it, without the placeholder of the signed links; script-src and style-src widened
// for the dev server.
function policy() {
  const caddyfile = fs.readFileSync(path.join(REPO, 'deploy', 'proxy', 'Caddyfile'), 'utf8');
  const value = /^\(csp\) \{\n\t\{args\[0\]\} "([^"]+)"/m.exec(caddyfile)[1].replace(/ \{\$[A-Z0-9_]+\}/g, '');
  return value
    .split(';')
    .map((d) => d.trim())
    .map((d) => (d.startsWith('script-src ') ? "script-src 'self' 'unsafe-inline'" : d.startsWith('style-src ') ? "style-src 'self' 'unsafe-inline'" : d))
    .join('; ');
}

// The asset hosts of the datasets whose originals the page fetches itself (`access.cors: true`).
function corsAssetHosts() {
  const dir = path.join(REPO, 'backend', 'catalog', 'datasets');
  const hosts = new Set();
  for (const name of fs.readdirSync(dir).filter((n) => n.endsWith('.yaml'))) {
    const text = fs.readFileSync(path.join(dir, name), 'utf8');
    if (!/^ {2}cors: true$/m.test(text)) continue;
    const list = /^ {2}asset_hosts: \[([^\]]*)\]$/m.exec(text);
    for (const host of (list?.[1] ?? '').split(',').map((h) => h.trim()).filter(Boolean)) hosts.add(host);
  }
  return [...hosts].sort();
}

function solidPng([r, g, b]) {
  const row = Buffer.concat([Buffer.from([0]), Buffer.from(Array.from({ length: 256 }, () => [r, g, b, 255]).flat())]);
  const chunk = (type, data) => {
    const head = Buffer.alloc(8);
    head.writeUInt32BE(data.length, 0);
    head.write(type, 4, 'ascii');
    const crc = Buffer.alloc(4);
    crc.writeUInt32BE(zlib.crc32(Buffer.concat([head.subarray(4), data])), 0);
    return Buffer.concat([head, data, crc]);
  };
  const header = Buffer.alloc(13);
  header.writeUInt32BE(256, 0);
  header.writeUInt32BE(256, 4);
  header.set([8, 6, 0, 0, 0], 8);
  return Buffer.concat([
    Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]),
    chunk('IHDR', header),
    chunk('IDAT', zlib.deflateSync(Buffer.concat(Array.from({ length: 256 }, () => row)))),
    chunk('IEND', Buffer.alloc(0)),
  ]);
}

async function colourAt(page, x, y) {
  const shot = await page.screenshot({ clip: { x, y, width: 1, height: 1 }, type: 'png' });
  return page.evaluate(async (b64) => {
    const img = new Image();
    img.src = `data:image/png;base64,${b64}`;
    await img.decode();
    const c = document.createElement('canvas');
    c.width = c.height = 1;
    const ctx = c.getContext('2d');
    ctx.drawImage(img, 0, 0);
    return [...ctx.getImageData(0, 0, 1, 1).data].slice(0, 3);
  }, shot.toString('base64'));
}

const near = (a, b) => a.every((v, i) => Math.abs(v - b[i]) <= 12);
const violations = (page) => page.evaluate(() => (window.__csp ?? []).filter((v) => !v.blocked.startsWith('ws')));

(async () => {
  fs.mkdirSync(OUT, { recursive: true });
  const csp = policy();
  const hosts = corsAssetHosts();
  expect('the catalog names asset hosts with cors', hosts.length > 0);
  const quicklookHost = hosts.find((h) => h.includes('sentinel')) ?? hosts[0];
  const browser = await chromium.launch();
  const context = await browser.newContext({ viewport: { width: 1280, height: 800 } });
  await context.addInitScript(() => {
    window.__csp = [];
    document.addEventListener('securitypolicyviolation', (e) => window.__csp.push({ directive: e.effectiveDirective, blocked: e.blockedURI }));
  });
  const page = await context.newPage();
  const errors = [];
  page.on('pageerror', (e) => errors.push(String(e)));
  const foreign = [];
  await page.route('**/*', async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    if (url.origin === BASE && request.resourceType() === 'document') {
      const response = await route.fetch();
      return route.fulfill({ response, headers: { ...response.headers(), 'content-security-policy': csp } });
    }
    if (url.origin !== BASE) {
      foreign.push(`${request.method()} ${url.host}${url.pathname}`);
      if (url.pathname.startsWith('/ql/')) return route.fulfill({ status: 200, contentType: 'image/png', headers: { 'access-control-allow-origin': '*' }, body: solidPng(RED) });
      if (url.pathname.startsWith('/original/')) return route.fulfill({ status: 200, contentType: 'image/tiff', headers: { 'access-control-allow-origin': '*', 'content-length': '4' }, body: Buffer.from('II*\0') });
      return route.abort();
    }
    if (/^\/(src|@|node_modules|assets)/.test(url.pathname) || url.pathname === '/' || url.pathname.endsWith('.svg')) return route.continue();
    return route.fulfill({ status: 404, contentType: 'application/json', body: '{"detail":"not made up"}' });
  });
  await page.goto(BASE);
  const served = await page.evaluate(async () => (await fetch(location.href, { method: 'HEAD' })).status);
  expect('the page loads', served === 200);

  // 1. A quicklook from a foreign asset host, on the map and in the list of results.
  await page.evaluate(async ({ qlBase, bbox }) => {
    const { useAppStore } = await import('/src/store.ts');
    const { datasetsFrom } = await import('/src/datasets.ts');
    const { buildSections } = await import('/src/sections.ts');
    const caps = { roi: true, time_range: true, band_math: true, interpolation: true, ml_processing: true, quad_pol: false, single_coverage_product: false };
    const datasets = datasetsFrom([
      {
        id: 'synthetic',
        title: 'Synthetic',
        'earthx:capabilities': caps,
        'earthx:viewer': { group_by: ['datetime'], min_zoom: 0, max_zoom: 14, browse: 'quicklook', quicklook_nodata_max: null, results_group_by: ['datetime'] },
        'earthx:default_render': { title: 'Grey', assets: ['data'], rescale: [[0, 1]], colormap_name: null, expression: null, resampling: 'nearest' },
      },
    ]);
    const [w, s, e, n] = bbox;
    const features = [
      {
        id: 'SYNTH_0',
        collection: 'synthetic',
        bbox,
        geometry: { type: 'Polygon', coordinates: [[[w, s], [e, s], [e, n], [w, n], [w, s]]] },
        properties: { datetime: '2026-07-01T10:00:00Z', 'proj:epsg': 32632 },
        assets: {
          thumbnail: { href: `${qlBase}/ql/SYNTH_0.png`, type: 'image/png', roles: ['thumbnail'] },
          data: { href: `${qlBase}/data/SYNTH_0.tif`, 'proj:transform': [781.25, 0, 400000, 0, -781.25, 5400000], 'proj:shape': [256, 256], roles: ['data'] },
        },
      },
    ];
    const { sections } = buildSections(features, datasets.filter((d) => d.viewable), { ignoredFilters: [], ignoredFiltersByCollection: {}, incompleteCollections: [] });
    const open = sections[0];
    useAppStore.setState({
      datasets, sections, openSectionId: open.datasetId, datasetId: open.datasetId, items: open.items, groups: open.groups,
      activeGroupIndex: 0, expandedGroupIndex: 0, selectedIds: [], resultsOnMap: true, dock: null,
      flyToView: { center: [9, 47.8], zoom: 7 },
    });
  }, { qlBase: `https://${quicklookHost}`, bbox: BBOX });
  for (const close of await page.locator('.toast .close-x').all()) await close.click().catch(() => undefined);
  let colour = [0, 0, 0];
  for (let t = 0; t < 8000 && !near(colour, RED); t += 200) {
    await page.waitForTimeout(200);
    colour = await colourAt(page, 768, 144);
  }
  expect(`the quicklook from ${quicklookHost} is on the map`, near(colour, RED), JSON.stringify(colour));
  expect('the quicklook was asked from the foreign host', foreign.some((f) => f.startsWith(`GET ${quicklookHost}/ql/`)), foreign.join(' | '));
  await page.locator('#rail-results').click();
  await page.waitForTimeout(800);
  const thumb = await page.locator('img.result-thumb').first().evaluate((img) => img.complete && img.naturalWidth > 0).catch(() => false);
  expect('the thumbnail in the list of results loads', thumb);
  await page.screenshot({ path: path.join(OUT, 'quicklook.png') });
  expect('no violation for the quicklook and the thumbnail', (await violations(page)).length === 0, JSON.stringify(await violations(page)));

  // 2. The originals: HEAD and GET with mode cors to every asset host of a dataset with cors.
  const fetched = await page.evaluate(async (list) => {
    const out = {};
    for (const host of list) {
      try {
        const head = await fetch(`https://${host}/original/x.tif`, { method: 'HEAD', mode: 'cors', credentials: 'omit' });
        const get = await fetch(`https://${host}/original/x.tif`, { mode: 'cors', credentials: 'omit' });
        out[host] = `${head.status} ${get.status}`;
      } catch (error) {
        out[host] = String(error);
      }
    }
    return out;
  }, hosts);
  for (const host of hosts) expect(`the originals on ${host} can be fetched`, fetched[host] === '200 200', fetched[host]);
  expect('no violation for the originals', (await violations(page)).length === 0, JSON.stringify(await violations(page)));

  // 3. The policy holds.
  await page.evaluate(async (unlisted) => {
    await fetch(`${unlisted}/x`).catch(() => undefined);
    await new Promise((resolve) => {
      const img = new Image();
      img.onload = img.onerror = resolve;
      img.src = 'http://plain-http.example/x.png';
    });
  }, UNLISTED);
  await page.waitForTimeout(300);
  const held = (await violations(page)).map((v) => `${v.directive} ${v.blocked}`).sort();
  expect('an unlisted host and plain http are refused, and only they', JSON.stringify(held) === JSON.stringify([`connect-src ${UNLISTED}/x`, 'img-src http://plain-http.example/x.png']), JSON.stringify(held));
  expect('no error on the page', errors.length === 0, errors.join(' | '));

  await browser.close();
  console.log(`policy: ${csp.split('; ').filter((d) => /^(img|connect)-src /.test(d)).join('; ')}`);
  console.log(`${checks} checks, ${problems.length} problems; screenshots in ${OUT}`);
  for (const problem of problems) console.log(`- ${problem}`);
  process.exit(problems.length ? 1 : 0);
})();
