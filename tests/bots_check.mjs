// Sichtprüfung der Mitläufer (Bots) mit Simulator und Chromium (Playwright). Startet nur einen lokalen Simulator mit temporären Daten.
// Aufruf: NODE_PATH=$(npm root -g) node tests/bots_check.mjs [Screenshot.png]   (Umgebung: MYRUN_CLI, CHROMIUM)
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
const shot = process.argv[2];
const exe = process.env.CHROMIUM || (await fs.stat('/usr/bin/chromium').then(() => '/usr/bin/chromium', () => undefined));

const port = await new Promise((res) => { const l = net.createServer().listen(0, '127.0.0.1', () => { const p = l.address().port; l.close(() => res(p)); }); });
const data = await fs.mkdtemp(path.join(os.tmpdir(), 'myrun-bots-'));
const config = path.join(data, 'config.toml');
await fs.writeFile(config, `[paths]\ndata_dir = ${JSON.stringify(path.join(data, 'data'))}\n`);
const sim = spawn(cli, ['--config', config, '--sim', '--time-scale', '1', 'serve', '--host', '127.0.0.1', '--port', String(port)],
  { cwd: root, env: { ...process.env, PYTHONPATH: path.join(root, 'src') }, stdio: ['ignore', 'ignore', 'pipe'] });
let logs = ''; sim.stderr.on('data', (c) => { logs += c; });
const base = `http://127.0.0.1:${port}`;
async function api(endpoint, body, method) {
  const r = await fetch(base + endpoint, body === undefined ? {} : { method: method || 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) });
  const j = await r.json().catch(() => ({}));
  assert.ok(r.ok, `${endpoint}: ${r.status} ${JSON.stringify(j)}`);
  return j;
}
let browser;
try {
  for (let i = 0; i < 100; i++) { if (await fetch(base + '/api/info').then((r) => r.ok, () => false)) break; await delay(100); }
  await api('/api/users', { id: 'bots-demo', name: 'Simulator-Demo', ref_paces: { '10k': '6:00' } });
  await api('/api/workouts', { format: 'myrun_training.workout', version: 1, id: 'bots-lauf', name: 'Klaus Island', description: 'Synthetische Testdaten.', author: '', tags: ['simulator'], source: 'editor',
    blocks: [{ type: 'segment', label: 'Küstenrunde', duration_s: 1500, speed_mode: 'absolute', speed_kmh_start: 7, speed_kmh_end: 7, incline_pct_start: 0, incline_pct_end: 0, reference: '10k', messages: [] }] });
  const { snapshot } = await api('/api/training/load', { user: 'bots-demo', workout: 'bots-lauf', course3d: { kind: 'island_fixed' } });
  assert.equal(snapshot.scene3d.course_id, 'klaus_island');
  const put = await api('/api/users/bots-demo/bots', { level: 'few' }, 'PUT');
  assert.deepEqual(put, { id: 'bots-demo', bots: 'few' });
  browser = await chromium.launch({ executablePath: exe, args: ['--no-sandbox', '--disable-dev-shm-usage', '--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader'] });
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 720 }, deviceScaleFactor: 1, locale: 'de-DE' });
  await ctx.addInitScript(() => { localStorage.setItem('myrun3d.quality', 'niedrig'); localStorage.setItem('myrun3d.camera', 'verfolger'); });
  const page = await ctx.newPage();
  const errors = []; page.on('pageerror', (e) => errors.push(String(e)));
  page.on('console', (m) => { if (m.type() === 'error' && !m.location().url.endsWith('favicon.ico') && !/Wake Lock/.test(m.text())) errors.push(m.text()); });
  await page.goto(`${base}/#/3d?debug=1`);
  await page.waitForFunction(() => window.__ready && window.__s3d?.courseId === 'klaus_island');
  await api('/api/training/start', { confirm: true, load_id: snapshot.load_id });
  const dbg = () => page.evaluate(() => { const d = window.__s3d.debug(); return { me: { x: d.x, y: d.y, z: d.z }, moving: d.moving, target: d.target, bots: d.bots }; });
  const near = (d, b) => Math.hypot(b.x - d.me.x, b.z - d.me.z);
  await page.waitForFunction(() => { const d = window.__s3d?.debug(); return d?.moving && d.target > 25 && d.bots?.active && d.bots.bots.some((b) => b.visible); }, null, { timeout: 90000 });
  let d = await dbg();
  console.log('few', JSON.stringify(d.bots.bots.map((b) => [b.name, b.kind, b.visible, b.gap, Math.round(near(d, b))])));
  assert.equal(d.bots.count, 3); assert.equal(d.bots.level, 'few');
  assert.ok(d.bots.bots.every((b) => b.kind === 'follow'));
  for (const b of d.bots.bots) assert.ok(near(d, b) < 40, `Folger ${b.name} zu weit weg: ${near(d, b)}`);
  // Stufe im Training ändern (reine Anzeige, erlaubt)
  await api('/api/users/bots-demo/bots', { level: 'many' }, 'PUT');
  await page.waitForFunction(() => { const b = window.__s3d?.debug()?.bots; return b?.count === 12 && b.bots.filter((x) => x.visible).length >= 5; }, null, { timeout: 30000 });
  await delay(1500);
  d = await dbg();
  const fol = d.bots.bots.filter((b) => b.kind === 'follow'), roam = d.bots.bots.filter((b) => b.kind === 'roam');
  console.log('many', JSON.stringify(d.bots.bots.map((b) => [b.name, b.kind, b.visible, b.edge, Math.round(near(d, b))])));
  assert.equal(fol.length, 4); assert.equal(roam.length, 8);
  assert.equal(new Set(d.bots.bots.map((b) => b.name)).size, 12);
  for (const b of fol) assert.ok(near(d, b) < 80, `Folger ${b.name} zu weit weg`);
  assert.ok(roam.every((b) => b.edge), 'Streuner haben eine Kante');
  assert.ok(new Set(roam.map((b) => b.edge)).size >= 3, 'Streuner sind über mehrere Kanten verteilt');
  assert.ok(roam.some((b) => b.visible), 'mindestens ein Streuner im Bild');
  assert.ok(await page.locator('.bots-menu summary').count() === 1, 'Menü in der Werkzeugleiste');
  if (shot) { await page.screenshot({ path: shot }); console.log('Screenshot', shot); }
  // Live-Seite: Karte
  await page.goto(`${base}/#/live`);
  await page.waitForSelector('.bots-card:not(.hidden)');
  await page.locator('.bots-card summary').click();
  await page.waitForSelector('.bots-card .bots-list li');
  assert.equal(await page.locator('.bots-card .bots-list li').count(), 4);
  assert.equal(await page.locator('.bots-card input:checked').getAttribute('value'), 'many');
  assert.deepEqual(errors, []);
  console.log('OK');
  await api('/api/stop', {});
} catch (e) { console.error(logs); throw e; }
finally { if (browser) await browser.close(); sim.kill('SIGTERM'); await delay(500); await fs.rm(data, { recursive: true, force: true }); }
