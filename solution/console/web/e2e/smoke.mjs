// End-to-end smoke test of the console: every page opened headless, no console error, no request outside the console,
// then one chat question per demo persona. Uses an installed Edge or Chrome (playwright-core, no browser download).
//
//   node e2e/smoke.mjs [base URL]          default http://127.0.0.1:3000
//   SMOKE_BROWSER=chrome|msedge            default msedge
//   SMOKE_SKIP_CHAT=1                      pages only (no question sent to the assistant)
import { chromium } from 'playwright-core';

const BASE = (process.argv[2] ?? 'http://127.0.0.1:3000').replace(/\/$/, '');
const ORIGIN = new URL(BASE).origin;
const PAGES = [
  ['chat', 'Chat demo'],
  ['overview', 'Overview'],
  ['pipeline', 'Pipeline'],
  ['routes', 'Routes & understanding'],
  ['security', 'Security'],
  ['rag', 'RAG'],
  ['learning', 'Learning'],
];
const QUESTIONS = {
  employee: 'Combien de jours de congés me reste-t-il ?',
  manager: 'Combien de personnes compte mon équipe ?',
  hr_admin: 'Combien de salariés actifs avons-nous ?',
};

const problems = [];
const outside = [];
const browser = await chromium.launch({ channel: process.env.SMOKE_BROWSER ?? 'msedge', headless: true });
const context = await browser.newContext({ viewport: { width: 1440, height: 1000 }, locale: 'en-GB' });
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

for (const [id, title] of PAGES) {
  await page.goto(`${BASE}/#/${id}`);
  await page.getByRole('heading', { level: 1, name: title }).waitFor({ timeout: 20_000 });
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
  for (const [persona, question] of Object.entries(QUESTIONS)) {
    await page.getByLabel('Simulated SSO (demo)').selectOption(persona);
    await page.getByRole('button', { name: 'New session' }).click();
    await page.getByLabel('Your question').fill(question);
    await page.getByRole('button', { name: 'Send' }).click();
    const bubble = page.locator('.bubble:not(.user)').last();
    await page.waitForFunction(
      () => {
        const last = [...document.querySelectorAll('.bubble:not(.user)')].pop();
        return last && !last.textContent.includes('The assistant is answering');
      },
      null,
      { timeout: 120_000 },
    );
    const text = (await bubble.innerText()).replace(/\s+/g, ' ');
    if (text.includes('could not be reached')) problems.push(`${persona}: no answer`);
    const route = await bubble.getByRole('button', { name: /^Route:/ }).innerText();
    console.log(`chat ${persona}: ${route.replace(/\s+/g, ' ')} | ${text.slice(10, 90).replace(/\d/g, '#')}…`);
  }
}

await browser.close();
for (const url of outside) problems.push(`request outside the console: ${url}`);
if (problems.length) {
  console.error(`SMOKE FAILED (${problems.length}):\n- ` + problems.join('\n- '));
  process.exit(1);
}
console.log('SMOKE OK: 7 pages, no console error, no request outside the console' + (process.env.SMOKE_SKIP_CHAT ? '' : ', 3 personas answered'));
