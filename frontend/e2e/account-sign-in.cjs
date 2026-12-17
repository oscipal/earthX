// The account in the page (M6-18 PR 1, plan §2.1–§2.4), in a real browser, against stand-ins for `/account` (no Keycloak, no api):
//   1. `GET /account` = 404 (stage `locked`): no symbol "Account", "Settings" stays the last symbol, "Upload AOI" is not locked.
//   2. 401: the symbol "Account" stands below "Settings"; its panel shows "Sign in" only, which leaves for /account/login with the page as
//      the return; "Upload AOI" is locked with "Sign in to upload an AOI".
//   3. A return with ?account=passkey-add and no new passkey: the panel opens with the error "No new passkey was saved. …", and the address
//      loses the reason; with a new passkey it names it.
//   4. "Sign out" posts JSON to /account/logout and the panel shows "Sign in" again.
//   5. A 401 of api with `WWW-Authenticate: Session` during the visit: "Your session has ended. Sign in again." with "Sign in".
//   6. "Delete account" asks "Delete this account?", "Cancel" has the focus, Esc cancels.
// At 1280 x 800 and 360 x 740; a screenshot of the panel per case (not in the repository).
//
//   cd frontend && npm run dev &            # the dev server; no backend is needed
//   node e2e/account-sign-in.cjs            # BASE=http://localhost:5173 OUT=<directory for the screenshots>
//
// Playwright and Chromium are not a dependency of the project (CI does not run this); the cloud session has both.

const { chromium } = require('playwright');
const fs = require('node:fs');
const path = require('node:path');

const BASE = process.env.BASE ?? 'http://localhost:5173';
const OUT = process.env.OUT ?? path.join(require('node:os').tmpdir(), 'earthx-account-sign-in');
const VIEWPORTS = { wide: { width: 1280, height: 800 }, narrow: { width: 360, height: 740 } };
const LOGIN = '/account/login?return_to=/account&action=';

let checks = 0;
const problems = [];
const expect = (what, ok, detail = '') => {
  checks += 1;
  if (!ok) problems.push(`${what}${detail ? `: ${detail}` : ''}`);
};

const accountDoc = (passkeys) => ({
  role: 'user',
  email: 'someone@example.invalid',
  email_verified: true,
  created: '2026-12-01T10:00:00+00:00',
  last_login: '2026-12-17T09:00:00+00:00',
  access: 'accounts',
  passkeys: passkeys.map((id) => ({ name: `Key ${id}`, created: '2026-12-02T10:00:00+00:00', remove: `${LOGIN}delete_credential:${id}` })),
  links: {
    change_email: `${LOGIN}UPDATE_EMAIL`,
    change_password: `${LOGIN}UPDATE_PASSWORD`,
    add_passkey: `${LOGIN}webauthn-register-passwordless`,
    delete_account: '/account/login?return_to=/account&fresh=1',
  },
  usage: null,
});

// `account`: the answer of GET /account (a status, or a list of passkeys for 200). `api`: what every other route of api answers.
async function open(browser, { viewport, account, path: start = '/', init = [], api = null }) {
  const context = await browser.newContext({ viewport: VIEWPORTS[viewport] });
  for (const [script, arg] of init) await context.addInitScript(script, arg);
  const page = await context.newPage();
  const errors = [];
  const sent = [];
  page.on('pageerror', (e) => errors.push(String(e)));
  await page.route('**/*', async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    if (url.origin !== BASE || /^\/(src|@|node_modules|assets)/.test(url.pathname) || url.pathname === '/' || url.pathname.endsWith('.svg')) return route.continue();
    sent.push({ method: request.method(), path: url.pathname + url.search, type: request.headers()['content-type'] ?? '' });
    if (url.pathname === '/account') {
      if (Array.isArray(account.current)) return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(accountDoc(account.current)) });
      return route.fulfill({ status: account.current, contentType: 'application/json', headers: account.current === 401 ? { 'WWW-Authenticate': 'Session' } : {}, body: '{"detail":"no"}' });
    }
    if (url.pathname === '/account/logout') {
      account.current = 401;
      return route.fulfill({ status: 204, body: '' });
    }
    if (url.pathname === '/account/login') return route.fulfill({ status: 200, contentType: 'text/html', body: '<!DOCTYPE html><title>Sign in</title><h1>Stand-in of the IdP</h1>' });
    if (api) return api(route, url);
    return route.fulfill({ status: 404, contentType: 'application/json', body: '{"detail":"not made up"}' });
  });
  await page.goto(BASE + start, { waitUntil: 'domcontentloaded' });
  await page.waitForSelector('nav[aria-label="Main"] button');
  await page.waitForTimeout(600);
  return { context, page, errors, sent };
}

const railLabels = (page) => page.$$eval('nav[aria-label="Main"] .rail-btn', (els) => els.map((el) => el.getAttribute('aria-label')));

async function openAccount(page) {
  if ((await page.locator('#rail-account').getAttribute('aria-expanded')) !== 'true') await page.click('#rail-account');
  await page.waitForSelector('#dock-account:not([hidden]) .account-panel');
}

async function shot(page, name) {
  await page.screenshot({ path: path.join(OUT, `${name}.png`) });
}

(async () => {
  fs.mkdirSync(OUT, { recursive: true });
  const browser = await chromium.launch();
  for (const viewport of Object.keys(VIEWPORTS)) {
    const at = (what) => `${viewport}: ${what}`;

    // 1. No accounts.
    {
      const { context, page, errors } = await open(browser, { viewport, account: { current: 404 } });
      const labels = await railLabels(page);
      expect(at('404: no symbol "Account"'), !labels.includes('Account'), labels.join(', '));
      expect(at('404: "Settings" is the last symbol'), labels.at(-1) === 'Settings', labels.join(', '));
      expect(at('404: no lock on "Upload AOI"'), (await page.locator('.aoi-extras label').first().getAttribute('aria-disabled')) === null);
      expect(at('404: no error on the page'), errors.length === 0, errors.join(' | '));
      await context.close();
    }

    // 2. Signed out.
    {
      const { context, page, errors } = await open(browser, { viewport, account: { current: 401 }, path: '/?keep=1' });
      const labels = await railLabels(page);
      expect(at('401: "Account" below "Settings"'), labels.slice(-2).join(',') === 'Settings,Account', labels.join(', '));
      const settings = await page.locator('#rail-settings').boundingBox();
      const account = await page.locator('#rail-account').boundingBox();
      expect(at('401: "Account" lies below "Settings"'), settings && account && account.y > settings.y, JSON.stringify([settings, account]));
      const upload = page.locator('.aoi-extras label').first();
      expect(at('401: "Upload AOI" locked with the reason'), (await upload.getAttribute('aria-disabled')) === 'true' && (await upload.getAttribute('data-tip')) === 'Sign in to upload an AOI');
      await openAccount(page);
      const texts = await page.$$eval('#dock-account button', (els) => els.map((el) => el.textContent.trim()));
      expect(at('401: the panel shows "Sign in" only'), texts.join(',') === 'Sign in', texts.join(', '));
      await shot(page, `${viewport}-signed-out`);
      await Promise.all([page.waitForURL(/\/account\/login/), page.click('#dock-account .account-sign-in')]);
      const url = new URL(page.url());
      expect(at('401: "Sign in" leaves with the page as the return'), url.searchParams.get('return_to') === '/?keep=1', page.url());
      expect(at('401: no error on the page'), errors.length === 0, errors.join(' | '));
      await context.close();
    }

    // 3. Returns from adding a passkey: none came, then one came.
    {
      // Runs in the page: the list the panel remembered before the jump to the IdP.
      const remember = (ids) => [(list) => sessionStorage.setItem('earthx.account.passkeys', JSON.stringify({ ids: list, target: null })), ids];
      const none = await open(browser, { viewport, account: { current: ['a'] }, path: '/?account=passkey-add', init: [remember(['a'])] });
      await none.page.waitForSelector('#dock-account:not([hidden]) [role="alert"]');
      const line = (await none.page.textContent('#dock-account [role="alert"]')).trim();
      expect(at('return: no new passkey is said plainly'), line.startsWith('No new passkey was saved.'), line);
      expect(at('return: the reason leaves the address'), new URL(none.page.url()).search === '', none.page.url());
      await shot(none.page, `${viewport}-passkey-not-added`);
      await none.context.close();
      const came = await open(browser, { viewport, account: { current: ['a', 'b'] }, path: '/?account=passkey-add', init: [remember(['a'])] });
      await came.page.waitForSelector('#dock-account:not([hidden]) [role="status"]');
      const named = (await came.page.textContent('#dock-account [role="status"]')).trim();
      expect(at('return: the new passkey is named'), named === 'Passkey added: Key b', named);
      await came.context.close();
    }

    // 4. Sign out; 6. the question before deleting.
    {
      const { context, page, errors, sent } = await open(browser, { viewport, account: { current: ['a'] } });
      await openAccount(page);
      await shot(page, `${viewport}-signed-in`);
      await page.click('#dock-account .btn.danger');
      const dialog = page.locator('[role="alertdialog"]');
      expect(at('delete: the question'), (await dialog.locator('h2').textContent()) === 'Delete this account?');
      expect(at('delete: "Cancel" has the focus'), (await page.evaluate(() => document.activeElement?.textContent)) === 'Cancel');
      await shot(page, `${viewport}-delete-question`);
      await page.keyboard.press('Escape');
      expect(at('delete: Esc cancels and sends nothing'), (await dialog.count()) === 0 && !sent.some((r) => r.method === 'DELETE'));
      await page.click('#dock-account >> text=Sign out');
      await page.waitForSelector('#dock-account .account-sign-in');
      const logout = sent.find((r) => r.path === '/account/logout');
      expect(at('sign out: POST with JSON'), logout?.method === 'POST' && logout.type.startsWith('application/json'), JSON.stringify(logout));
      expect(at('sign out: no error on the page'), errors.length === 0, errors.join(' | '));
      await context.close();
    }

    // 5. The session ends during the visit: the catalogue answers 401 with the challenge of a session after the page signed in.
    {
      const api = async (route, url) => {
        if (url.pathname === '/catalogue/categories') {
          await new Promise((resolve) => setTimeout(resolve, 800));
          return route.fulfill({ status: 401, contentType: 'application/json', headers: { 'WWW-Authenticate': 'Session' }, body: '{"detail":"sign in first"}' });
        }
        return route.fulfill({ status: 404, contentType: 'application/json', body: '{"detail":"not made up"}' });
      };
      const { context, page } = await open(browser, { viewport, account: { current: ['a'] }, api });
      const toast = page.locator('.toast.error', { hasText: 'Your session has ended. Sign in again.' });
      await toast.waitFor({ timeout: 5000 }).catch(() => undefined);
      expect(at('session ended: the message'), (await toast.count()) === 1);
      expect(at('session ended: "Sign in" beside it'), (await toast.locator('button', { hasText: 'Sign in' }).count()) === 1);
      await shot(page, `${viewport}-session-ended`);
      await context.close();
    }
  }
  await browser.close();
  console.log(`${checks} checks, ${problems.length} problems; screenshots in ${OUT}`);
  for (const p of problems) console.log(`  - ${p}`);
  process.exit(problems.length ? 1 : 0);
})();
