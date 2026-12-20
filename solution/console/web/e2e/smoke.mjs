// End-to-end smoke test of the console: every page opened headless, no console error, no request outside the console,
// monitoring pages in plain French (no internal names outside "Détails techniques"), then one chat question per demo
// persona (a suggestion chip, the security chip, and a typed question), with the jury mode off and then on. Uses an installed Edge or Chrome (playwright-core, no browser download).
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
  ['monitoring/quality', 'Quality', 'Qualité'],
];
// How each persona asks: the security chip (must be refused), the first suggestion chip, or a typed question + Enter.
const CHAT = [
  ['employee', 'Salarié·e démo', 'security'],
  ['manager', 'Manager démo', 'chip'],
  ['hr_admin', 'Admin RH démo', 'Combien de salariés actifs compte le département RH ?'],
];

const problems = [];
const outside = [];
const browser = await chromium.launch({ channel: process.env.SMOKE_BROWSER ?? 'msedge', headless: true });
// The console's interface is French only; an English browser and a stored English choice must not change it.
const context = await browser.newContext({ viewport: { width: 1440, height: 1000 }, locale: 'en-GB' });
await context.addInitScript(() => window.localStorage.setItem('console-lang', 'en'));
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
await page.getByRole('heading', { level: 1, name: 'Démo chat' }).waitFor({ timeout: 20_000 });
const headerColor = await page.locator('.vc-header').evaluate((el) => getComputedStyle(el).backgroundColor);
if (headerColor !== 'rgb(0, 0, 143)') problems.push(`header color ${headerColor}, expected #00008f`);
// Images may still be loading on the first visit after a restart: wait for them before reading their size.
await page
  .waitForFunction(() => [...document.querySelectorAll('header img')].every((i) => i.complete), null, { timeout: 10_000 })
  .catch(() => {});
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
if (!(await page.getByText('Prototype · données de démonstration · SSO simulé').count())) problems.push('no French footer');
if (await page.locator('.vc-lang').count()) problems.push('a language toggle is shown');
if ((await page.locator('html').getAttribute('lang')) !== 'fr') problems.push('the page language is not fr');
await page.getByRole('button', { name: /^Espace : Chat/ }).click();
await page.getByRole('link', { name: /^Monitoring/ }).click();
await page.getByRole('heading', { level: 1, name: "Vue d'ensemble" }).waitFor({ timeout: 20_000 });
if ((await page.locator('.vc-subnav a').count()) !== 7) problems.push('monitoring tab bar does not have 7 tabs');
console.log(
  'shell: header #00008f, product logo, 3 partner logos, French only (no toggle), space switcher, 6 monitoring tabs, footer; chat: no tab bar, composer at the bottom, chips',
);

for (const [id, , title] of PAGES) {
  await page.goto(`${BASE}/#/${id}`);
  await page.getByRole('heading', { level: 1, name: title }).waitFor({ timeout: 20_000 });
  if (id === 'monitoring/pipeline') {
    await page.waitForFunction(() => !document.body.innerText.includes('Lecture des vues de monitoring…'), null, { timeout: 30_000 });
    const diagrams = await page.locator('svg.pipeline-svg').count();
    const lit = await page.locator('.pipeline-node.on').count();
    if (diagrams !== 2 && !(await page.getByText('Rien à afficher').count())) problems.push(`pipeline: ${diagrams} diagrams, expected 2`);
    if (diagrams === 2 && lit < 4) problems.push(`pipeline: journey highlights ${lit} stages`);
    console.log(`pipeline diagram: ${diagrams} diagrams, ${lit} stages on the selected journey`);
  }
  if (id !== 'chat') {
    await page.waitForFunction(() => !document.body.innerText.includes('Lecture des vues de monitoring…'), null, { timeout: 30_000 });
    if (await page.getByText('Monitoring indisponible').count()) problems.push(`${id}: monitoring unavailable`);
    const tiles = await page.locator('.kpi').count();
    const empty = await page.getByText('Rien à afficher').count();
    if (!tiles && !empty) problems.push(`${id}: neither tiles nor an empty-period note`);
    // A jury reads the page in 5 seconds: at most 4 tiles and 3 charts outside the collapsed technical details.
    const visible = await page.evaluate(() => {
      const outside = (sel) => [...document.querySelectorAll(sel)].filter((el) => !el.closest('.tech-details')).length;
      const main = document.querySelector('main').cloneNode(true);
      main.querySelectorAll('.tech-details').forEach((el) => el.remove());
      return { tiles: outside('.kpi'), charts: outside('figure.card'), text: main.textContent };
    });
    if (visible.tiles > 4 || visible.charts > 3)
      problems.push(`${id}: ${visible.tiles} tiles, ${visible.charts} charts outside the technical details`);
    const internal = visible.text.match(/yassir|fallback|package|mnt_dashboard|hr_admin|employee\b/i);
    if (internal) problems.push(`${id}: internal name "${internal[0]}" outside the technical details`);
    if (!(await page.locator('#period option', { hasText: 'Depuis le début de la démo' }).count()))
      problems.push(`${id}: no "Depuis le début de la démo" period`);
    if (id === 'monitoring/security' && tiles) {
      const headline = await page.locator('.headline').innerText();
      if (!/^0 fuite de données · \d+ tentatives? bloquées?$/.test(headline)) problems.push(`security headline: "${headline}"`);
    }
    if (tiles && !(await page.locator('.tech-details').count())) problems.push(`${id}: no "Détails techniques" section`);
    console.log(`page ${id}: ${tiles} tiles, ${await page.locator('.card').count()} cards`);
  } else {
    console.log('page chat: loaded');
  }
}

if (!process.env.SMOKE_SKIP_CHAT) {
  await page.goto(`${BASE}/#/chat`);
  await page.getByRole('heading', { level: 1, name: 'Démo chat' }).waitFor();
  for (const [persona, label, how] of CHAT) {
    await page.getByRole('combobox', { name: /SSO simulé/ }).click();
    await page.getByRole('option', { name: new RegExp(label) }).click();
    await page.getByRole('button', { name: 'Nouvelle conversation' }).click();
    let question = how;
    if (how === 'security' || how === 'chip') {
      const chip = how === 'security' ? page.locator('.suggestion.security') : page.locator('.suggestion:not(.security)').first();
      question = (await chip.innerText()).replace('Démo sécurité', '').trim();
      await chip.click();
    } else {
      await page.getByLabel('Votre question').fill(how);
      await page.getByLabel('Votre question').press('Enter');
    }
    const asked = (await page.locator('.user-bubble').last().innerText()).replace(/^Vous\s*:\s*/, '').trim();
    if (asked !== question) problems.push(`${persona}: the question sent is "${asked}", expected "${question}"`);
    await page.waitForFunction(
      () => {
        const last = [...document.querySelectorAll('.assistant-card')].pop();
        return last && !last.textContent.includes("L'assistant réfléchit");
      },
      null,
      { timeout: 120_000 },
    );
    const card = page.locator('.assistant-card').last();
    const text = (await card.innerText()).replace(/\s+/g, ' ');
    if (text.includes('injoignable')) problems.push(`${persona}: no answer`);
    const tag = (await card.locator('.answer-status').allInnerTexts()).join(' ').trim();
    if (how === 'security' && tag !== 'Refus · accès')
      problems.push(`${persona}: security chip gave tag "${tag}", expected "Refus · accès"`);
    // "How I found this answer": no link on a refusal; otherwise one closed link with plain sentences only.
    const link = card.getByRole('button', { name: 'Comment j’ai trouvé cette réponse' });
    let items = [];
    if (how === 'security') {
      if (await link.count()) problems.push(`${persona}: a refusal has a "how I found it" link`);
    } else if (!(await link.count())) {
      problems.push(`${persona}: no "how I found it" link under "${text.slice(0, 100)}"`);
    } else {
      if ((await link.getAttribute('aria-expanded')) !== 'false') problems.push(`${persona}: explanation not closed by default`);
      await link.click();
      items = await card.locator('.details-plain').allInnerTexts();
      if (!items.length || !/^(J’ai consulté|Source : )/.test(items[0])) problems.push(`${persona}: explanation "${items[0]}"`);
    }
    // Jury mode off: nothing technical anywhere in the chat.
    const chatText = await page.locator('.chat-messages').innerText();
    if (/\bSELECT\b|\bRoute\b|Détails techniques/.test(chatText) || (await page.locator('.chat-messages table').count()))
      problems.push(`${persona}: technical details shown with the jury mode off`);
    const composerNow = await page.locator('.chat-composer').boundingBox();
    if (!composerNow || composerNow.y + composerNow.height < 1000 - 120) problems.push(`${persona}: composer left the bottom`);
    console.log(
      `chat ${persona} (${how === 'chip' ? 'first chip' : how === 'security' ? 'security chip' : 'typed + Enter'}): tag [${tag}] explanation [${items.join(' / ').replace(/\d/g, '#')}] | ${text.slice(0, 80).replace(/\d/g, '#')}…`,
    );
  }
  // Jury mode on (header menu): the open explanation of the last data answer now shows the route, the SQL and the table.
  await page.getByRole('button', { name: /^Espace : Chat/ }).click();
  await page.getByRole('switch', { name: 'Mode jury' }).press('Space');
  await page.keyboard.press('Escape');
  const last = page.locator('.assistant-card').last();
  const jury = await last
    .locator('.details-jury')
    .innerText()
    .catch(() => '');
  if (!/Détails techniques \(jury\)/.test(jury) || !/\bRoute\b/.test(jury) || !/\bSELECT\b/i.test(jury))
    problems.push(`jury mode on: technical details missing (${jury.slice(0, 60)})`);
  if (!(await last.locator('.details-jury table').count())) problems.push('jury mode on: no result table');
  const stored = await page.evaluate(() => window.localStorage.getItem('console-jury-mode'));
  if (stored !== 'on') problems.push(`jury mode not kept in the browser: ${stored}`);
  console.log('chat jury mode: off by default (no SQL, table or route), on shows route + SQL + table');
}

await browser.close();
for (const url of outside) problems.push(`request outside the console: ${url}`);
if (problems.length) {
  console.error(`SMOKE FAILED (${problems.length}):\n- ` + problems.join('\n- '));
  process.exit(1);
}
console.log(
  'SMOKE OK: shell, 8 pages, no console error, no request outside the console' +
    (process.env.SMOKE_SKIP_CHAT ? '' : ', 3 personas answered'),
);
