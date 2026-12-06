// Höhenausgleich im Browser („Weg folgt Band“): langes Bergauf-Workout (30 min, 8 % bei 10 km/h) im beschleunigten Simulator,
// Höhe der Figur über dem Gelände und der Kamera über Grund messen, Bilder ablegen (Playwright + Chromium, Software-GL).
// Aufruf: NODE_PATH=$(npm root -g) CHROMIUM=... MYRUN_CLI=... node tests/hoehe_browser_check.mjs <img-dir> [label]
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
const imgDir = path.resolve(process.argv[2] || os.tmpdir()), label = process.argv[3] || 'nachher';
const TIME_SCALE = Number(process.env.TIME_SCALE || 20), SPEED = 10, INCLINE = 8, DURATION_S = 1800;
const MAX_EXTRA_M = 93;      // Höhe der Figur über Grundhöhe (3 m) höchstens: Obergrenze 72 m plus Wegbett/Rundung
const exe = process.env.CHROMIUM || (await fs.stat('/usr/bin/chromium').then(() => '/usr/bin/chromium', () => undefined));
await fs.mkdir(imgDir, { recursive: true });

const port = await new Promise((res) => { const l = net.createServer().listen(0, '127.0.0.1', () => { const p = l.address().port; l.close(() => res(p)); }); });
const data = await fs.mkdtemp(path.join(os.tmpdir(), 'myrun-hoehe-'));
const config = path.join(data, 'config.toml');
await fs.writeFile(config, `[paths]\ndata_dir = ${JSON.stringify(path.join(data, 'data'))}\n`);
const sim = spawn(cli, ['--config', config, '--sim', '--time-scale', String(TIME_SCALE), 'serve', '--host', '127.0.0.1', '--port', String(port)],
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
  await api('/api/users', { id: 'hoehe-demo', name: 'Simulator-Demo', ref_paces: { '10k': '6:00' }, photos: { enabled: false } });
  await api('/api/workouts', { format: 'myrun_training.workout', version: 1, id: 'hoehe-lauf', name: 'Bergauf', description: 'Synthetische Testdaten.', author: '', tags: ['simulator'], source: 'editor',
    blocks: [{ type: 'segment', label: 'Bergauf', duration_s: DURATION_S, speed_mode: 'absolute', speed_kmh_start: SPEED, speed_kmh_end: SPEED, incline_pct_start: INCLINE, incline_pct_end: INCLINE, reference: '10k', messages: [] }] });
  const { snapshot } = await api('/api/training/load', { user: 'hoehe-demo', workout: 'hoehe-lauf', course3d: { kind: 'island_follow', route_id: 'grosse_inselrunde' } });
  assert.equal(snapshot.scene3d.course_id, 'klaus_island_follow');
  browser = await chromium.launch({ executablePath: exe, args: ['--no-sandbox', '--disable-dev-shm-usage', '--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader'] });
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 720 }, deviceScaleFactor: 1, locale: 'de-DE' });
  await ctx.addInitScript(() => { localStorage.setItem('myrun3d.quality', 'niedrig'); localStorage.setItem('myrun3d.camera', 'verfolger'); });
  const page = await ctx.newPage();
  const errors = []; page.on('pageerror', (e) => errors.push(String(e)));
  await page.goto(`${base}/#/3d?debug=1`);
  await page.waitForFunction(() => window.__ready && window.__s3d?.courseId === 'klaus_island_follow', null, { timeout: 120000 });
  await api('/api/training/start', { confirm: true, load_id: snapshot.load_id });
  await page.waitForFunction(() => window.__s3d?.debug()?.moving, null, { timeout: 120000 });
  const samples = []; const t0 = Date.now(); let shots = 0;
  const shotAt = [500, 1000];      // Bilder bei 0,5 km und 1 km (und am Ende)
  while (Date.now() - t0 < (DURATION_S / TIME_SCALE + 150) * 1000) {
    const d = await page.evaluate(() => { const x = window.__s3d.debug(); return { prog: x.progress, y: x.y, ground: x.ground, camY: x.camY, camGround: x.camGround, moving: x.moving }; }).catch(() => null);
    if (d && d.ground != null) samples.push({ ...d, t: Date.now() - t0 });
    const frac = d ? d.prog : 0;      // Strecke in m für die Bildpunkte; Ende: Anteil der Laufstrecke
    const done = d ? d.prog / (SPEED / 3.6 * DURATION_S) : 0;
    if (shots < shotAt.length && frac >= shotAt[shots]) { await page.screenshot({ path: path.join(imgDir, `${label}_${String(shots + 1)}.png`) }); shots++; }
    if (d && !d.moving && done > 0.9) break;
    await delay(2000);
  }
  await page.screenshot({ path: path.join(imgDir, `${label}_ende.png`) });
  const maxY = Math.max(...samples.map((s) => s.y)), extra = maxY - 3;
  const camAbove = Math.min(...samples.map((s) => s.camY - s.camGround)), figAbove = Math.min(...samples.map((s) => s.y - s.ground));
  // Länge der sichtbaren Steigung: Strecke, bis zu der die dargestellte Steigung (Mittel über ≥ 100 m) zusammenhängend ≥ 5 % bleibt
  let visible = 0;
  for (let i = 0; i < samples.length; i++) {
    const j = samples.findIndex((x) => x.prog >= samples[i].prog + 100);
    if (j < 0) break;
    if ((samples[j].y - samples[i].y) / (samples[j].prog - samples[i].prog) >= 0.05) visible = samples[j].prog; else if (samples[i].prog > 150) break;
  }
  const result = { label, sichtbare_steigung_m: Math.round(visible), samples: samples.length, strecke_m: Math.round(samples.at(-1)?.prog || 0), max_figurhoehe_m: +maxY.toFixed(1), max_zusatzhoehe_m: +extra.toFixed(1),
    min_figur_ueber_gelaende_m: +figAbove.toFixed(2), min_kamera_ueber_grund_m: +camAbove.toFixed(2), fehler: errors };
  await fs.writeFile(path.join(imgDir, `${label}_messung.json`), JSON.stringify({ result, samples }, null, 1));
  console.log(JSON.stringify(result));
  assert.equal(errors.length, 0, errors.join('\n'));
  assert.ok(samples.length > 10, 'zu wenige Messwerte');
  if (label !== 'vorher') {
    assert.ok(extra <= MAX_EXTRA_M, `Zusatzhöhe ${extra.toFixed(1)} m über Obergrenze`);
    assert.ok(camAbove >= 0.9, `Kamera nur ${camAbove.toFixed(2)} m über Grund`);
    console.log('hoehe browser ok');
  }
} finally {
  await browser?.close();
  sim.kill();
}
