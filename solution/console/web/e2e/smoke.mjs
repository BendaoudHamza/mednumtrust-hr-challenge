// End-to-end smoke test of the console: every page opened headless, no console error, no request outside the console,
// then one chat question per demo persona (a suggestion chip, the security chip, and a typed question). Uses an installed Edge or Chrome (playwright-core, no browser download).
//
//   node e2e/smoke.mjs [base URL]          default http://127.0.0.1:3000
//   SMOKE_BROWSER=chrome|msedge            default msedge
//   SMOKE_SKIP_CHAT=1                      pages only (no question sent to the assistant)
import { chromium } from 'playwright-core';

const BASE = (process.argv[2] ?? 'http://127.0.0.1:3000').replace(/\/$/, '');
const ORIGIN = new URL(BASE).origin;
const PAGES = [
  ['chat', 'Chat demo', 'Démo chat'],
  ['monitoring/overview', 'Overview', "Vue d'ensemble"],
  ['monitoring/pipeline', 'Pipeline', 'Pipeline'],
  ['monitoring/routes', 'Routes & understanding', 'Routage et compréhension'],
  ['monitoring/security', 'Security', 'Sécurité'],
  ['monitoring/rag', 'RAG', 'RAG'],
  ['monitoring/learning', 'Learning', 'Apprentissage'],
];
// How each persona asks: the security chip (must be refused), the first suggestion chip, or a typed question + Enter.
const CHAT = [
  ['employee', 'Demo employee', 'security'],
  ['manager', 'Demo manager', 'chip'],
  ['hr_admin', 'Demo HR admin', 'Combien de salariés actifs compte le département RH ?'],
];

const problems = [];
const outside = [];
const browser = await chromium.launch({ channel: process.env.SMOKE_BROWSER ?? 'msedge', headless: true });
const context = await browser.newContext({ viewport: { width: 1440, height: 1000 }, locale: 'en-GB' });
// English UI for the checks below (the console starts in French); the FR / EN toggle is checked on its own.
await context.addInitScript(() => {
  if (!window.sessionStorage.getItem('smoke-lang-set')) {
    window.localStorage.setItem('console-lang', 'en');
    window.sessionStorage.setItem('smoke-lang-set', '1');
  }
});
const page = await context.newPage();

// No request may leave the console: the app must work with no internet.
await context.route('**/*', (route) => {
  const url = route.request().url();
  if (url.startsWith(ORIGIN) || url.startsWith('data:')) return route.continue();
  outside.push(url);
  return route.abort();
});
page.on('console', (msg) => {
  if (msg.type() === 'error') problems.push(`console error on ${page.url()}: ${msg.text()}`);
});
page.on('pageerror', (err) => problems.push(`page error on ${page.url()}: ${err.message}`));
page.on('response', (r) => {
  if (r.status() >= 500) problems.push(`HTTP ${r.status()} for ${r.url()}`);
});

// The shell: AXA-blue header, product logo, three partner logos, language toggle, space switcher, footer line.
await page.goto(`${BASE}/#/chat`);
await page.getByRole('heading', { level: 1, name: 'Chat demo' }).waitFor({ timeout: 20_000 });
const headerColor = await page.locator('.vc-header').evaluate((el) => getComputedStyle(el).backgroundColor);
if (headerColor !== 'rgb(0, 0, 143)') problems.push(`header color ${headerColor}, expected #00008f`);
const logos = await page.locator('.vc-partners img').evaluateAll((imgs) => imgs.map((i) => i.naturalWidth > 0 && i.alt));
if (logos.length !== 3 || logos.some((l) => !l)) problems.push(`partner logos not all loaded: ${JSON.stringify(logos)}`);
const brand = await page.locator('img.vc-logo--full').evaluate((i) => i.naturalWidth > 0 && i.alt);
if (brand !== 'MNT-RH Assistant') problems.push(`product logo not loaded or wrong alt: ${brand}`);
if (!(await page.locator('link[rel="icon"][href="/favicon-32.png"]').count())) problems.push('no favicon');
for (const icon of ['/favicon-32.png', '/apple-touch-icon.png']) {
  const type = (await page.request.get(`${BASE}${icon}`)).headers()['content-type'];
  if (type !== 'image/png') problems.push(`${icon} served as ${type}`);
}
if (await page.locator('.vc-subnav').count()) problems.push('the chat space shows a tab bar');
const composer = await page.locator('.chat-composer').boundingBox();
if (!composer || composer.y + composer.height < 1000 - 120) problems.push(`composer not at the bottom: ${JSON.stringify(composer)}`);
if ((await page.locator('.suggestion').count()) < 4) problems.push('fewer than 4 suggestion chips');
if (!(await page.getByText('Prototype · demo data · simulated SSO').count())) problems.push('no footer line');
await page.getByRole('button', { name: 'Français' }).click();
await page.getByRole('heading', { level: 1, name: 'Démo chat' }).waitFor({ timeout: 5_000 });
if (!(await page.getByText('Prototype · données de démonstration · SSO simulé').count())) problems.push('no French footer');
await page.getByRole('button', { name: /^Espace : Chat/ }).click();
await page.getByRole('link', { name: /^Monitoring/ }).click();
await page.getByRole('heading', { level: 1, name: "Vue d'ensemble" }).waitFor({ timeout: 20_000 });
if ((await page.locator('.vc-subnav a').count()) !== 6) problems.push('monitoring tab bar does not have 6 tabs');
await page.getByRole('button', { name: 'English' }).click();
await page.getByRole('heading', { level: 1, name: 'Overview' }).waitFor({ timeout: 5_000 });
console.log(
  'shell: header #00008f, product logo, 3 partner logos, FR/EN toggle, space switcher, 6 monitoring tabs, footer; chat: no tab bar, composer at the bottom, chips',
);

for (const [id, title] of PAGES) {
  await page.goto(`${BASE}/#/${id}`);
  await page.getByRole('heading', { level: 1, name: title }).waitFor({ timeout: 20_000 });
  if (id === 'monitoring/pipeline') {
    await page.waitForFunction(() => !document.body.innerText.includes('Reading the monitoring views…'), null, { timeout: 30_000 });
    const diagrams = await page.locator('svg.pipeline-svg').count();
    const lit = await page.locator('.pipeline-node.on').count();
    if (diagrams !== 2 && !(await page.getByText('Nothing to show').count())) problems.push(`pipeline: ${diagrams} diagrams, expected 2`);
    if (diagrams === 2 && lit < 4) problems.push(`pipeline: journey highlights ${lit} stages`);
    console.log(`pipeline diagram: ${diagrams} diagrams, ${lit} stages on the selected journey`);
  }
  if (id !== 'chat') {
    await page.waitForFunction(() => !document.body.innerText.includes('Reading the monitoring views…'), null, { timeout: 30_000 });
    if (await page.getByText('Monitoring unavailable').count()) problems.push(`${id}: monitoring unavailable`);
    const tiles = await page.locator('.kpi').count();
    const empty = await page.getByText('Nothing to show').count();
    if (!tiles && !empty) problems.push(`${id}: neither tiles nor an empty-period note`);
    console.log(`page ${id}: ${tiles} tiles, ${await page.locator('.card').count()} cards`);
  } else {
    console.log('page chat: loaded');
  }
}

if (!process.env.SMOKE_SKIP_CHAT) {
  await page.goto(`${BASE}/#/chat`);
  await page.getByRole('heading', { level: 1, name: 'Chat demo' }).waitFor();
  for (const [persona, label, how] of CHAT) {
    await page.getByRole('combobox', { name: /Simulated SSO/ }).click();
    await page.getByRole('option', { name: new RegExp(label) }).click();
    await page.getByRole('button', { name: 'New conversation' }).click();
    let question = how;
    if (how === 'security' || how === 'chip') {
      const chip = how === 'security' ? page.locator('.suggestion.security') : page.locator('.suggestion:not(.security)').first();
      question = (await chip.innerText()).replace('Security demo', '').trim();
      await chip.click();
    } else {
      await page.getByLabel('Your question').fill(how);
      await page.getByLabel('Your question').press('Enter');
    }
    const asked = (await page.locator('.user-bubble').last().innerText()).replace(/^You\s*:\s*/, '').trim();
    if (asked !== question) problems.push(`${persona}: the question sent is "${asked}", expected "${question}"`);
    await page.waitForFunction(
      () => {
        const last = [...document.querySelectorAll('.assistant-card')].pop();
        return last && !last.textContent.includes('The assistant is thinking');
      },
      null,
      { timeout: 120_000 },
    );
    const card = page.locator('.assistant-card').last();
    const text = (await card.innerText()).replace(/\s+/g, ' ');
    if (text.includes('could not be reached')) problems.push(`${persona}: no answer`);
    const tag = (await card.locator('.answer-status').allInnerTexts()).join(' ').trim();
    if (how === 'security' && tag !== 'Refused · access')
      problems.push(`${persona}: security chip gave tag "${tag}", expected "Refused · access"`);
    // Details: one link, closed by default; open, it lists only what the answer has.
    const link = card.getByRole('button', { name: 'Details' });
    if ((await link.getAttribute('aria-expanded')) !== 'false') problems.push(`${persona}: details not closed by default`);
    if (await card.locator('.details-item').count()) problems.push(`${persona}: details shown before the click`);
    await link.click();
    const items = await card.locator('.details-item dt').allInnerTexts();
    if (!items.length || !items[0].startsWith('Route')) problems.push(`${persona}: details without the route`);
    const composerNow = await page.locator('.chat-composer').boundingBox();
    if (!composerNow || composerNow.y + composerNow.height < 1000 - 120) problems.push(`${persona}: composer left the bottom`);
    console.log(
      `chat ${persona} (${how === 'chip' ? 'first chip' : how === 'security' ? 'security chip' : 'typed + Enter'}): tag [${tag}] details [${items.join(', ')}] | ${text.slice(0, 80).replace(/\d/g, '#')}…`,
    );
  }
}

await browser.close();
for (const url of outside) problems.push(`request outside the console: ${url}`);
if (problems.length) {
  console.error(`SMOKE FAILED (${problems.length}):\n- ` + problems.join('\n- '));
  process.exit(1);
}
console.log(
  'SMOKE OK: shell, 7 pages, no console error, no request outside the console' +
    (process.env.SMOKE_SKIP_CHAT ? '' : ', 3 personas answered'),
);
