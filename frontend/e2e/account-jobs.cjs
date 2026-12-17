// The jobs, the quota and the terms of an account (M6-18 PR 2, plan §2.5–§2.7), in a real browser, against stand-ins for `/account` and
// `/processing/jobs` (no Keycloak, no api):
//   1. Signed in: "Jobs" lists what the server lists (GET /processing/jobs?limit=100), with the title this browser kept for one job and
//      "Job of <time>" for one from elsewhere; the list of before (`earthx.processing.manager`) stays as it was.
//   2. "Run again" of a job whose order this browser kept: a 429 of the quota shows as "Daily compute used up (60 min). Possible again
//      from …"; the job from elsewhere has "Run again" locked with "The order of this job is in another browser".
//   3. The panel "Account" shows "Usage" with a row per count, the full one in the colour of a warning.
//   4. "Sign out": "Jobs" says "Sign in to see your jobs", and the key of the account is gone.
//   5. Terms of use asked for: the dialog "Terms of use" stands over the page, Escape and a click beside it leave it there; "Accept"
//      posts the version as JSON and the dialog goes.
// At 1280 x 800 and 360 x 740; a screenshot per case (not in the repository).
//
//   cd frontend && npm run dev &            # the dev server; no backend is needed
//   node e2e/account-jobs.cjs               # BASE=http://localhost:5173 OUT=<directory for the screenshots>
//
// Playwright and Chromium are not a dependency of the project (CI does not run this); the cloud session has both.

const { chromium } = require('playwright');
const fs = require('node:fs');
const path = require('node:path');

const BASE = process.env.BASE ?? 'http://localhost:5173';
const OUT = process.env.OUT ?? path.join(require('node:os').tmpdir(), 'earthx-account-jobs');
const VIEWPORTS = { wide: { width: 1280, height: 800 }, narrow: { width: 360, height: 740 } };
const LOGIN = '/account/login?return_to=/account&action=';
const MINE = 'AbCdEfGhIjKlMnOpQrSt_-';
const ELSEWHERE = 'ZZZZZZZZZZZZZZZZZZZZZZ';
const OLD = 'YYYYYYYYYYYYYYYYYYYYYY';
const UNTIL = '2026-12-18T00:00:00+00:00';

let checks = 0;
const problems = [];
const expect = (what, ok, detail = '') => {
  checks += 1;
  if (!ok) problems.push(`${what}${detail ? `: ${detail}` : ''}`);
};

const ORDER = {
  recipe_version: 2,
  inputs: [{ name: 'input', dataset: 'sentinel-2-c1-l2a', groups: [['S2_A']] }],
  steps: [{ op: 'band_math', op_version: 2, params: { expression: '(nir - red) / (nir + red)', name: 'NDVI' } }],
  output: { kind: 'raster', format: 'cog', dtype: 'float32', bands: ['NDVI'] },
};
const later = () => new Date(Date.now() + 5 * 86_400_000).toISOString();
const statusDoc = (jobID, status, created) => ({ processID: 'recipe', type: 'process', jobID, status, message: '', progress: 100, created, expires: later(), recipeID: 'r', links: [] });
const shelfJob = (jobID, title) => ({
  jobID, expires: later(), title, titleDefault: 'Band math', createdAt: '2026-12-16T10:00:00Z', archived: false, groupId: null, batchId: null,
  part: null, range: null, bandRanges: {}, shownBand: null, dates: null, order: ORDER, deletedUntil: null, serverDeleted: false, lost: false, superseded: false,
});
const usage = (today) => ({
  running_jobs: { used: 0, limit: 1 },
  waiting_jobs: { used: 1, limit: 3 },
  slot_seconds_today: { used: today, limit: 3600 },
  slot_seconds_window: { used: 9000, limit: 36000, days: 30 },
  result_bytes: { used: 1.2e9, limit: 10e9 },
  egress_bytes_window: { used: 3.1e9, limit: 50e9, days: 30 },
  permalinks: { used: 4, limit: 50 },
});
const accountDoc = (extra) => ({
  role: 'user', email: 'someone@example.invalid', email_verified: true, created: '2026-12-01T10:00:00+00:00', last_login: '2026-12-17T09:00:00+00:00',
  access: 'accounts', passkeys: [],
  links: { change_email: `${LOGIN}UPDATE_EMAIL`, change_password: `${LOGIN}UPDATE_PASSWORD`, add_passkey: `${LOGIN}webauthn-register-passwordless`, delete_account: '/account/login?return_to=/account&fresh=1' },
  usage: usage(690),
  ...extra,
});

// `account.current`: the status of GET /account, or a document for 200. The keys of the browser go in before the page starts.
async function open(browser, { viewport, account, keys = {} }) {
  const context = await browser.newContext({ viewport: VIEWPORTS[viewport] });
  await context.addInitScript((values) => {
    if (sessionStorage.getItem('e2e.seeded')) return;
    sessionStorage.setItem('e2e.seeded', '1');
    for (const [key, value] of Object.entries(values)) localStorage.setItem(key, value);
  }, Object.fromEntries(Object.entries(keys).map(([key, value]) => [key, JSON.stringify(value)])));
  const page = await context.newPage();
  const errors = [];
  const sent = [];
  page.on('pageerror', (e) => errors.push(String(e)));
  await page.route('**/*', async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    if (url.origin !== BASE || /^\/(src|@|node_modules|assets)/.test(url.pathname) || url.pathname === '/' || url.pathname.endsWith('.svg')) return route.continue();
    sent.push({ method: request.method(), path: url.pathname + url.search, type: request.headers()['content-type'] ?? '', body: request.postData() });
    const json = (status, body, headers = {}) => route.fulfill({ status, contentType: status >= 400 ? 'application/problem+json' : 'application/json', headers, body: JSON.stringify(body) });
    if (url.pathname === '/account') {
      if (typeof account.current === 'number') return json(account.current, { detail: 'no' }, account.current === 401 ? { 'WWW-Authenticate': 'Session' } : {});
      return json(200, account.current);
    }
    if (url.pathname === '/account/logout') {
      account.current = 401;
      return route.fulfill({ status: 204, body: '' });
    }
    if (url.pathname === '/account/terms') {
      account.current = { ...account.current, terms: { version: '2027-01', accepted: true } };
      return route.fulfill({ status: 204, body: '' });
    }
    if (url.pathname === '/processing/jobs' && url.search === '?limit=100') {
      return json(200, { jobs: [statusDoc(MINE, 'failed', '2026-12-16T10:00:00Z'), statusDoc(ELSEWHERE, 'failed', '2026-12-15T08:30:00Z')], links: [] });
    }
    if (request.method() === 'POST' && url.pathname.endsWith('/processes/recipe/execution')) {
      return json(429, { type: 'urn:earthx:limit-reached', title: 'Limit reached', status: 429, detail: 'the compute time of today (3600 s) would be exceeded', limit: 'compute_today', until: UNTIL }, { 'Retry-After': '3600' });
    }
    return json(404, { detail: 'not made up' });
  });
  await page.goto(BASE, { waitUntil: 'domcontentloaded' });
  await page.waitForSelector('nav[aria-label="Main"] button');
  await page.waitForTimeout(800);
  for (const close of await page.locator('.toast .close-x').all()) await close.click().catch(() => undefined);
  return { context, page, errors, sent };
}

async function openDock(page, name) {
  const rail = page.locator(`nav[aria-label="Main"] button[aria-label^="${name}"]`).first();
  if ((await rail.getAttribute('aria-expanded')) !== 'true') await rail.click();
  await page.waitForTimeout(400);
}

const rowOf = (page, title) => page.locator('.processing-manager .pm-row', { has: page.locator('.pm-title', { hasText: title }) }).first();
const shot = (page, name) => page.screenshot({ path: path.join(OUT, `${name}.png`) });

(async () => {
  fs.mkdirSync(OUT, { recursive: true });
  const browser = await chromium.launch();
  for (const viewport of Object.keys(VIEWPORTS)) {
    const at = (what) => `${viewport}: ${what}`;
    const legacy = { v: 1, jobs: [shelfJob(OLD, 'Before accounts')], batches: [], groups: [] };

    // 1.–4. Signed in with a list from the server.
    {
      const account = { current: accountDoc({}) };
      const keys = { 'earthx.processing.manager': legacy, 'earthx.processing.account': { v: 1, jobs: [shelfJob(MINE, 'Field 7 NDVI')], batches: [], groups: [] } };
      const { context, page, errors, sent } = await open(browser, { viewport, account, keys });
      expect(at('the list is asked with limit=100'), sent.some((s) => s.method === 'GET' && s.path === '/processing/jobs?limit=100'), JSON.stringify(sent.map((s) => s.path)));
      await openDock(page, 'Jobs');
      await page.locator('.pm-filter').getByRole('button', { name: 'All', exact: true }).click();
      await page.waitForSelector('.processing-manager .pm-row');
      const titles = await page.$$eval('.processing-manager .pm-row .pm-title', (els) => els.map((e) => e.textContent));
      expect(at('the kept title of a listed job'), titles.includes('Field 7 NDVI'), titles.join(' | '));
      expect(at('"Job of <time>" for a job from elsewhere'), titles.some((t) => /^Job of /.test(t)), titles.join(' | '));
      expect(at('no job of the list of before'), !titles.includes('Before accounts'), titles.join(' | '));
      const before = await page.evaluate(() => localStorage.getItem('earthx.processing.manager'));
      expect(at('the list of before stays as it was'), JSON.parse(before).jobs[0].title === 'Before accounts');

      const elsewhere = rowOf(page, 'Job of ').locator('button[aria-label^="Run again"]');
      expect(at('"Run again" from elsewhere is locked with its reason'), (await elsewhere.getAttribute('aria-disabled')) === 'true' && (await elsewhere.getAttribute('data-tip')) === 'The order of this job is in another browser');
      await rowOf(page, 'Field 7 NDVI').locator('button[aria-label^="Run again"]').click();
      const fault = rowOf(page, 'Field 7 NDVI').locator('.pm-fault');
      await fault.waitFor({ timeout: 5000 }).catch(() => undefined);
      const faultText = (await fault.count()) ? await fault.textContent() : '';
      expect(at('a 429 says the limit and its end'), /^Daily compute used up \(60 min\)\. Possible again from .+\.$/.test(faultText), faultText);
      await shot(page, `${viewport}-jobs`);

      await openDock(page, 'Account');
      const rows = await page.$$eval('.account-usage-row', (els) => els.map((e) => [e.querySelector('.account-usage-label').textContent, e.querySelector('.account-usage-text').textContent.trim()]));
      expect(at('"Usage" counts compute of the day'), rows.some(([l, t]) => l === 'Compute' && t === '12 of 60 min today'), JSON.stringify(rows));
      expect(at('"Usage" has six rows'), rows.length === 6, JSON.stringify(rows));
      const wide = await page.locator('.account-usage').boundingBox();
      const panel = await page.locator('.account-panel').boundingBox();
      expect(at('"Usage" fits the panel'), wide && panel && wide.x + wide.width <= panel.x + panel.width + 0.5, JSON.stringify([wide, panel]));
      await shot(page, `${viewport}-usage`);

      await page.getByRole('button', { name: 'Sign out', exact: true }).click();
      await page.waitForTimeout(300);
      expect(at('"Sign out" empties the key of the account'), (await page.evaluate(() => localStorage.getItem('earthx.processing.account'))) === null);
      await openDock(page, 'Jobs');
      const empty = await page.locator('.processing-manager .pm-empty').textContent().catch(() => '');
      expect(at('signed out "Jobs" asks to sign in'), empty === 'Sign in to see your jobs', empty);
      expect(at('no error on the page'), errors.length === 0, errors.join(' | '));
      await context.close();
    }

    // 5. Terms of use.
    {
      const account = { current: accountDoc({ terms: { version: '2027-01', accepted: false } }) };
      const { context, page, errors, sent } = await open(browser, { viewport, account });
      const dialog = page.locator('[role="alertdialog"]', { hasText: 'Terms of use' });
      expect(at('the dialog asks for the terms'), (await dialog.count()) === 1);
      await page.keyboard.press('Escape');
      await page.mouse.click(5, VIEWPORTS[viewport].height - 5);
      expect(at('Escape and a click beside it leave it'), (await dialog.count()) === 1);
      const link = dialog.getByRole('link', { name: 'Read the terms' });
      expect(at('"Read the terms" opens in a new tab'), (await link.getAttribute('target')) === '_blank' && (await link.getAttribute('href')) === '/terms');
      await shot(page, `${viewport}-terms`);
      await dialog.getByRole('button', { name: 'Accept', exact: true }).click();
      await page.waitForTimeout(500);
      const post = sent.find((s) => s.method === 'POST' && s.path === '/account/terms');
      expect(at('"Accept" posts the version as JSON'), post && post.type.startsWith('application/json') && post.body === '{"version":"2027-01"}', JSON.stringify(post));
      expect(at('the dialog goes after "Accept"'), (await dialog.count()) === 0);
      expect(at('no error on the page (terms)'), errors.length === 0, errors.join(' | '));
      await context.close();
    }
  }
  await browser.close();
  console.log(`${checks} checks, ${problems.length} problems; screenshots in ${OUT}`);
  for (const problem of problems) console.log(`- ${problem}`);
  process.exit(problems.length ? 1 : 0);
})();
