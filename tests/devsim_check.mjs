// VORÜBERGEHEND (Entwicklung) – wird entfernt: Sichtprüfung des Simulator-Schalters (Einstellungen → Geräte).
// Startet nur einen lokalen Dienst im Simulator-Modus über die Merker-Datei <data_dir>/dev-sim (temporäre, synthetische Daten).
// Der echte Neustart wird nicht ausgeführt: die POST-Antwort und die Abfrage von /api/info werden im Browser nachgestellt.
// Aufruf: NODE_PATH=$(npm root -g) CHROMIUM=... MYRUN_CLI=... node tests/devsim_check.mjs [Zielverzeichnis]
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import fs from 'node:fs/promises';
import net from 'node:net';
import os from 'node:os';
import path from 'node:path';
import { createRequire } from 'node:module';

const { chromium } = createRequire(import.meta.url)(process.env.PLAYWRIGHT_CORE || 'playwright');
const delay = (ms) => new Promise((r) => setTimeout(r, ms));
const root = path.resolve(new URL('..', import.meta.url).pathname);
const cli = process.env.MYRUN_CLI || path.join(root, '.venv/bin/myrun-training');
const exe = process.env.CHROMIUM || undefined;
const port = await new Promise((res) => {
  const srv = net.createServer().listen(0, '127.0.0.1', () => { const p = srv.address().port; srv.close(() => res(p)); });
});
const tmp = await fs.mkdtemp(path.join(os.tmpdir(), 'myrun-devsim-'));
const dataDir = path.join(tmp, 'data');
await fs.mkdir(dataDir, { recursive: true });
await fs.writeFile(path.join(dataDir, 'dev-sim'), 'x\n', { mode: 0o600 });
const config = path.join(tmp, 'config.toml');
await fs.writeFile(config, `[paths]\ndata_dir = ${JSON.stringify(dataDir)}\n`);
const srv = spawn(cli, ['--config', config, '--time-scale', '1', 'serve', '--host', '127.0.0.1', '--port', String(port)],
  { cwd: root, env: { ...process.env, PYTHONPATH: path.join(root, 'src') }, stdio: ['ignore', 'ignore', 'pipe'] });
let logs = '';
srv.stderr.on('data', (c) => { logs += c; });
const base = `http://127.0.0.1:${port}`;

async function api(endpoint, body, method) {
  const init = body === undefined ? {} : { method: method || 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) };
  const r = await fetch(base + endpoint, init);
  const j = await r.json().catch(() => ({}));
  return { ok: r.ok, status: r.status, j };
}

let browser;
const errors = [];
try {
  for (let i = 0; i < 100; i++) { if (await fetch(base + '/api/info').then((r) => r.ok, () => false)) break; await delay(100); }
  const st = await api('/api/dev/sim');
  assert.deepEqual(st.j, { sim: true, forced_by_cli: false, switchable: true, reason: null, warning: null }, 'Start mit Merker muss Simulator sein');

  browser = await chromium.launch({ executablePath: exe, args: ['--no-sandbox', '--disable-dev-shm-usage'] });
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 800 }, locale: 'de-DE' });
  const page = await ctx.newPage();
  page.on('pageerror', (e) => errors.push(`pageerror: ${e}`));
  page.on('console', (m) => {
    if (m.type() === 'error' && !/favicon|Wake Lock|409|503|ERR_FAILED/.test(m.text() + (m.location()?.url || ''))) errors.push(`console: ${m.text()}`);
  });

  // 1) Karte sichtbar, Modus „Simulator“, Knopf aktiv
  await page.goto(`${base}/#/einstellungen/geraete`);
  await page.waitForSelector('#devsim-card #devsim-mode', { timeout: 15000 });
  assert.equal((await page.locator('#devsim-mode').textContent()).trim(), 'Simulator');
  assert.ok((await page.locator('#devsim-card h2').textContent()).includes('Simulator (Entwicklung, vorübergehend)'));
  const btn = page.locator('#devsim-toggle');
  assert.ok(await btn.isEnabled(), 'Umschalten im Leerlauf möglich');

  // 2) Rückfrage: abbrechen -> nichts geschieht
  let dialogText = '';
  page.once('dialog', async (d) => { dialogText = d.message(); await d.dismiss(); });
  await btn.click();
  await delay(500);
  assert.match(dialogText, /echte Laufband umschalten/);
  assert.equal((await api('/api/dev/sim')).j.sim, true);
  await fs.stat(path.join(dataDir, 'dev-sim'));       // Merker unverändert

  // 3) Neustart-Anzeige (POST und /api/info nachgestellt, kein echter Neustart)
  let infoCalls = 0;
  await page.route('**/api/dev/sim', async (route) => {
    if (route.request().method() === 'POST') return route.fulfill({ status: 202, contentType: 'application/json', body: '{"restarting":true}' });
    return route.continue();
  });
  await page.route('**/api/info', async (route) => { infoCalls += 1; return infoCalls < 3 ? route.abort() : route.continue(); });
  page.once('dialog', (d) => d.accept());
  await btn.click();
  await page.waitForSelector('#devsim-wait', { timeout: 5000 });
  assert.match(await page.locator('#devsim-wait').textContent(), /Dienst startet neu/);
  await page.waitForSelector('#devsim-toggle', { timeout: 15000 });     // nach dem Neuladen wieder da
  assert.ok(infoCalls >= 3, 'Abfrage von /api/info bis zur Antwort');
  await page.unroute('**/api/dev/sim');
  await page.unroute('**/api/info');

  // 4) Simulator-Training sperrt das Abschalten nicht (Hinweis statt Sperre; Entscheidung des Nutzers 04.12.2026)
  await api('/api/users', { id: 'laeufer-a', name: 'Testläufer A', ref_paces: { '10k': '5:00' } });
  await api('/api/workouts', { format: 'myrun_training.workout', version: 1, id: 'devsim-demo', name: 'Devsim', description: '', author: '', tags: [], source: 'editor',
    blocks: [{ type: 'segment', label: 'A', duration_s: 300, speed_mode: 'absolute', speed_kmh_start: 3, speed_kmh_end: 3, incline_pct_start: 0, incline_pct_end: 0, reference: '10k', messages: [] }] });
  const ld = await api('/api/training/load', { user: 'laeufer-a', workout: 'devsim-demo' });
  assert.ok(ld.ok, JSON.stringify(ld));
  const sr = await api('/api/training/start', { confirm: true });
  assert.ok(sr.ok, JSON.stringify(sr));
  await page.reload();
  await page.waitForSelector('#devsim-toggle', { timeout: 15000 });
  assert.ok(!(await page.locator('#devsim-toggle').isDisabled()), 'Simulator-Training: Abschalten bleibt möglich');
  await page.waitForSelector('#devsim-warning', { timeout: 5000 });
  assert.match(await page.locator('#devsim-warning').textContent(), /Simulator-Training wird beendet/);
  assert.equal(await page.locator('#devsim-reason').count(), 0);
  await api('/api/stop', {});
  await fs.stat(path.join(dataDir, 'dev-sim'));
  assert.deepEqual(errors, [], JSON.stringify(errors));
  console.log('OK');
} catch (e) {
  console.error(logs);
  throw e;
} finally {
  if (browser) await browser.close();
  srv.kill('SIGTERM');
  await delay(500);
  await fs.rm(tmp, { recursive: true, force: true });
}
