// Navigation im lokalen Simulator prüfen; optional Screenshots im angegebenen Verzeichnis ablegen.
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import fs from 'node:fs/promises';
import net from 'node:net';
import os from 'node:os';
import path from 'node:path';
import { createRequire } from 'node:module';
const { chromium } = createRequire(import.meta.url)(process.env.PLAYWRIGHT_CORE || 'playwright');
const root = path.resolve(new URL('..', import.meta.url).pathname);
const cli = process.env.MYRUN_CLI || path.join(root, '.venv/bin/myrun-training');
const delay = ms => new Promise(resolve => setTimeout(resolve, ms));
const port = await new Promise(resolve => { const s = net.createServer().listen(0, '127.0.0.1', () => { const p = s.address().port; s.close(() => resolve(p)); }); });
const data = await fs.mkdtemp(path.join(os.tmpdir(), 'myrun-navigation-'));
const config = path.join(data, 'config.toml');
await fs.writeFile(config, `[paths]\ndata_dir = ${JSON.stringify(path.join(data, 'data'))}\n`);
const sim = spawn(cli, ['--config', config, '--sim', '--time-scale', '1', 'serve', '--host', '127.0.0.1', '--port', String(port)], { cwd: root, env: { ...process.env, PYTHONPATH: path.join(root, 'src') }, stdio: ['ignore', 'ignore', 'pipe'] });
let logs = ''; sim.stderr.on('data', chunk => { logs += chunk; });
const base = `http://127.0.0.1:${port}`;
async function api(endpoint, body) {
  const response = await fetch(base + endpoint, body === undefined ? {} : { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) });
  const result = await response.json(); assert.ok(response.ok, `${endpoint}: ${JSON.stringify(result)}`); return result;
}
async function waitState(state) {
  for (let i = 0; i < 200; i++) { const snap = await api('/api/training'); if (snap.state === state) return snap; await delay(150); }
  throw new Error(`Timeout: ${state}`);
}
async function checkMenu(page, primary, more, shot) {
  await page.waitForFunction(expected => JSON.stringify([...document.querySelectorAll('#nav > a')].map(a => a.dataset.route)) === JSON.stringify(expected), primary);
  assert.deepEqual(await page.locator('#nav > a').evaluateAll(nodes => nodes.map(n => n.dataset.route)), primary);
  const button = page.locator('#nav-more');
  assert.equal(await button.getAttribute('aria-expanded'), 'false');
  await button.focus(); await page.keyboard.press('Enter');
  assert.equal(await button.getAttribute('aria-expanded'), 'true');
  assert.deepEqual(await page.locator('#nav-more-panel a').evaluateAll(nodes => nodes.map(n => n.dataset.route)), more);
  const boxes = await page.evaluate(() => {
    const rect = selector => { const r = document.querySelector(selector).getBoundingClientRect(); return { left: r.left, right: r.right, top: r.top, bottom: r.bottom, width: r.width, height: r.height }; };
    return { panel: rect('#nav-more-panel'), stop: rect('.stopbar'), button: rect('#stop'), nav: rect('#nav'), width: innerWidth, scroll: document.documentElement.scrollWidth };
  });
  assert.ok(boxes.panel.bottom <= boxes.stop.top + 0.5, `Menü verdeckt STOP-Leiste: ${JSON.stringify(boxes)}`);
  assert.ok(boxes.button.width > 0 && boxes.button.height > 0, 'STOP muss sichtbar bleiben');
  await page.locator('#stop').click({ trial: true });
  assert.ok(boxes.scroll <= boxes.width, 'Navigation darf nicht horizontal überlaufen');
  const tops = await page.locator('#nav > a, #nav-more').evaluateAll(nodes => nodes.map(n => Math.round(n.getBoundingClientRect().top)));
  assert.ok(Math.max(...tops) - Math.min(...tops) <= 2, 'Navigation muss einzeilig bleiben');
  if (shot) await page.screenshot({ path: shot });
  await page.keyboard.press('Escape');
  assert.equal(await button.getAttribute('aria-expanded'), 'false');
  assert.ok(await button.evaluate(el => document.activeElement === el), 'Escape gibt Fokus zurück');
  await button.click(); await page.locator('main').click({ position: { x: 5, y: 5 } });
  assert.equal(await button.getAttribute('aria-expanded'), 'false', 'Klick daneben schließt das Menü');
  await button.click(); await page.locator('#nav-more-panel a[data-route="einstellungen"]').click();
  await page.waitForURL('**/#/einstellungen');
  assert.equal(await page.locator('#nav-more').getAttribute('aria-expanded'), 'false');
  // Der Seitenwechsel (hashchange) kommt nach der URL-Änderung; auf die Markierung warten statt sofort zu prüfen.
  const marked = await page.waitForFunction(() => document.querySelector('#nav-more')?.classList.contains('active'), null, { timeout: 5000 }).then(() => true, () => false);
  assert.ok(marked, 'Aktive Seite hinter Mehr markieren');
}
let browser;
try {
  for (let i = 0; i < 100; i++) { if (await fetch(base + '/api/info').then(r => r.ok, () => false)) break; await delay(100); }
  assert.ok(await fetch(base + '/api/info').then(r => r.ok, () => false));
  await api('/api/users', { id: 'nav-demo', name: 'Simulator Demo', ref_paces: { '10k': '6:00' } });
  await api('/api/workouts', { format: 'myrun_training.workout', version: 1, id: 'nav-demo', name: 'Navigation Demo', description: 'Synthetische Daten', author: '', tags: [], source: 'editor', blocks: [{ type: 'segment', label: 'Lauf', duration_s: 300, speed_mode: 'absolute', speed_kmh_start: 7, speed_kmh_end: 7, incline_pct_start: 0, incline_pct_end: 0, reference: '10k', messages: [] }] });
  browser = await chromium.launch({ executablePath: process.env.CHROMIUM || '/usr/bin/chromium', args: ['--no-sandbox', '--disable-dev-shm-usage'] });
  const shotDir = process.argv[2]; if (shotDir) await fs.mkdir(shotDir, { recursive: true });
  const contexts = [];
  for (const [label, viewport] of [['desktop', { width: 1280, height: 800 }], ['smartphone', { width: 390, height: 844 }], ['landscape', { width: 740, height: 360 }]]) {
    const context = await browser.newContext({ viewport, locale: 'de-DE' }); contexts.push(context);
    const page = await context.newPage(); await page.goto(`${base}/#/start`);
    await page.waitForSelector('[data-step="2"]');
    await checkMenu(page, ['start', 'historie'], ['bibliothek', 'kalender', 'karte', 'einstellungen'], shotDir && label !== 'landscape' && path.join(shotDir, `navigation_${label}.png`));
  }
  const loaded = await api('/api/training/load', { user: 'nav-demo', workout: 'nav-demo', course3d: { kind: 'island_fixed' } });
  for (const context of contexts) { const page = context.pages()[0]; await page.goto(`${base}/#/start`); await checkMenu(page, ['start', 'live', '3d', 'historie'], ['bibliothek', 'kalender', 'karte', 'einstellungen']); }
  await api('/api/training/start', { confirm: true, load_id: loaded.snapshot.load_id }); await waitState('running');
  for (const context of contexts) { const page = context.pages()[0]; await page.goto(`${base}/#/start`); await checkMenu(page, ['live', '3d'], ['start', 'historie', 'bibliothek', 'kalender', 'karte', 'einstellungen']); }
  await api('/api/stop', {});
  console.log('OK');
} catch (error) { console.error(logs); throw error; }
finally { if (browser) await browser.close(); sim.kill('SIGTERM'); await delay(500); await fs.rm(data, { recursive: true, force: true }); }
