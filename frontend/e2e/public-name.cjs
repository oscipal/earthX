// M6 (Otto, 02.12.2026): the public name stands in the tab, the source, the link preview and the head of the panel, not "EarthX".
// The proxy renders the name into index.html in production (deploy/proxy/Caddyfile); the dev server renders the same action
// from EARTHX_PUBLIC_NAME (vite.config.ts), so this check starts the dev server with a made-up name:
//   1. the source of the page (what a crawler or a link preview reads, no JavaScript): title, application-name, og:site_name,
//      og:title carry the name, no action is left in it, nothing says the internal name;
//   2. the page in the browser: the title of the tab, and the head of the panel ("brand"), carry the name;
//   3. a name full of what HTML must escape comes out as text in the title and the meta tags, not as markup.
// A screenshot of the head of the panel per theme. The answers of the backend are not needed: nothing is searched.
//
//   cd frontend && EARTHX_PUBLIC_NAME=Probe.Name npm run dev &     # the dev server
//   node e2e/public-name.cjs                                       # BASE=http://localhost:5173 NAME=Probe.Name OUT=<directory>
//
// Playwright and Chromium are not a dependency of the project (CI does not run this); the cloud session has both.

const { chromium } = require('playwright');
const fs = require('node:fs');
const path = require('node:path');

const BASE = process.env.BASE ?? 'http://localhost:5173';
const NAME = process.env.NAME ?? 'Probe.Name';
const OUT = process.env.OUT ?? path.join(require('node:os').tmpdir(), 'earthx-public-name');
const THEMES = { light: 'normal', dark: 'tech' };
const TAGLINE = 'geo and satellite data viewer';

const failures = [];
const check = (ok, what) => {
  console.log(`${ok ? 'ok     ' : 'FAILED '} ${what}`);
  if (!ok) failures.push(what);
};

(async () => {
  fs.mkdirSync(OUT, { recursive: true });

  // 1. The source, as a crawler gets it: no browser, no JavaScript.
  const source = await (await fetch(`${BASE}/`)).text();
  check(source.includes(`<title>${NAME} — ${TAGLINE}</title>`), 'source: the title carries the name');
  check(source.includes(`<meta name="application-name" content="${NAME}" />`), 'source: application-name');
  check(source.includes(`<meta property="og:site_name" content="${NAME}" />`), 'source: og:site_name');
  check(source.includes(`<meta property="og:title" content="${NAME} — ${TAGLINE}" />`), 'source: og:title');
  check(!/\{\{|\}\}/.test(source.replace(/<script[\s\S]*?<\/script>/g, '')), 'source: no action left in it');
  check(!/earthx/i.test(source.replace(/<script[\s\S]*?<\/script>|src="[^"]*"|href="[^"]*"/g, '')) || NAME.toLowerCase().includes('earthx'), 'source: the internal name is not shown');

  // 2. The page in the browser.
  const browser = await chromium.launch();
  for (const [theme, stored] of Object.entries(THEMES)) {
    const context = await browser.newContext({ viewport: { width: 1280, height: 800 } });
    await context.addInitScript((t) => localStorage.setItem('earthx.theme', t), stored);
    const page = await context.newPage();
    const errors = [];
    page.on('pageerror', (error) => errors.push(error.message));
    // The panel needs no backend; whatever it asks for is answered empty.
    await page.route(/\/(stac|catalogue|coverage|collections|colormaps|listed|processing|datasets|geocode|aoi)(\/|$|\?)/, (route) =>
      route.fulfill({ status: 404, contentType: 'application/json', body: '{}' }),
    );
    await page.goto(BASE);
    await page.waitForSelector('.brand h1');
    check((await page.title()) === `${NAME} — ${TAGLINE}`, `${theme}: the title of the tab`);
    check((await page.textContent('.brand h1')) === NAME, `${theme}: the head of the panel`);
    check((await page.getAttribute('meta[name="application-name"]', 'content')) === NAME, `${theme}: application-name`);
    check(errors.length === 0, `${theme}: no error of the page${errors.length ? ` (${errors[0]})` : ''}`);
    await page.locator('.brand').screenshot({ path: path.join(OUT, `brand-${theme}.png`) });
    await context.close();
  }
  await browser.close();

  // 3. Escaping: the dev server renders the same action as the proxy; a name of the form the check of the server refuses
  // is not one it would be given, so this only shows that markup in the variable never turns into markup of the page.
  if (process.env.ESCAPE_BASE) {
    const escaped = await (await fetch(`${process.env.ESCAPE_BASE}/`)).text();
    check(!escaped.includes('<script>alert') && escaped.includes('&lt;script&gt;'), 'escaped: markup in the name stays text');
  }

  console.log(failures.length ? `${failures.length} failed` : 'all ok');
  process.exit(failures.length ? 1 : 0);
})();
