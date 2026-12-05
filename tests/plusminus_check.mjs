// Sichtprüfung des großen +/− beim Laufen (Workout und „Strecke ablaufen“) mit Simulator und Chromium (Playwright):
// Wirkung (Tempo ±5 %), Beschriftung, Tasten (PageUp/PageDown/+/−, gehaltene Taste = ein Schritt, Pfeiltasten nie),
// Verwerfen schneller Drücke, Ausblenden bei Pause, alte ±0,5-Knöpfe entfernt (Schnellwahl 10/12/15 bleibt),
// Überdeckungsfreiheit auf Desktop, Tablet und Smartphone quer (844×390, 740×360) sowie Live (Desktop, 390×844).
// Startet nur einen lokalen Simulator mit temporären synthetischen Daten.
// Aufruf: NODE_PATH=$(npm root -g) CHROMIUM=... MYRUN_CLI=... node tests/plusminus_check.mjs [Zielverzeichnis-für-Screenshots]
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
const shotDir = process.argv[2] ? path.resolve(process.argv[2]) : null;
const exe = process.env.CHROMIUM
  || (await fs.stat('/usr/bin/chromium').then(() => '/usr/bin/chromium', () => null))
  || (await fs.stat('/usr/bin/google-chrome').then(() => '/usr/bin/google-chrome', () => undefined));

const port = await new Promise((res) => {
  const l = net.createServer().listen(0, '127.0.0.1', () => { const p = l.address().port; l.close(() => res(p)); });
});
const data = await fs.mkdtemp(path.join(os.tmpdir(), 'myrun-plusminus-'));
const config = path.join(data, 'config.toml');
await fs.writeFile(config, `[paths]\ndata_dir = ${JSON.stringify(path.join(data, 'data'))}\n`);
const sim = spawn(cli, ['--config', config, '--sim', '--time-scale', '1', 'serve', '--host', '127.0.0.1', '--port', String(port)],
  { cwd: root, env: { ...process.env, PYTHONPATH: path.join(root, 'src') }, stdio: ['ignore', 'ignore', 'pipe'] });
let logs = '';
sim.stderr.on('data', (c) => { logs += c; });
const base = `http://127.0.0.1:${port}`;

async function api(endpoint, body, method) {
  const r = await fetch(base + endpoint, body === undefined
    ? {}
    : { method: method || 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) });
  const j = await r.json().catch(() => ({}));
  assert.ok(r.ok, `${endpoint}: ${r.status} ${JSON.stringify(j)}`);
  return j;
}
async function waitSnapshot(predicate, what, timeoutMs = 40000) {
  const deadline = Date.now() + timeoutMs;
  let last = null;
  while (Date.now() < deadline) {
    last = await api('/api/training');
    if (predicate(last)) return last;
    await delay(150);
  }
  throw new Error(`Timeout beim Warten auf ${what}: Stand=${JSON.stringify({ state: last?.state, mo: last?.manual_offsets, t: last?.telemetry?.speed_set_kmh })}`);
}
const overlaps = (a, b) => Boolean(a && b) && a.left < b.right - 1 && a.right > b.left + 1 && a.top < b.bottom - 1 && a.bottom > b.top + 1;
const rectOf = (p, selector) => p.evaluate((sel) => {
  const el = document.querySelector(sel);
  if (!el) return null;
  const st = getComputedStyle(el);
  if (st.display === 'none' || st.visibility === 'hidden' || Number(st.opacity) === 0 || el.hidden) return null;
  const r = el.getBoundingClientRect();
  if (!r.width || !r.height) return null;
  return { left: r.left, top: r.top, right: r.right, bottom: r.bottom, width: r.width, height: r.height };
}, selector);
const pmIdle = (p) => p.waitForFunction(() => document.querySelector('.pm') && !document.querySelector('.pm.is-busy'), null, { timeout: 10000 });
async function holdKey(p, key, times = 4) {
  for (let i = 0; i < times; i++) await p.keyboard.down(key);
  await p.keyboard.up(key);
}
async function assertStopUnobstructed(p, label) {
  const ok = await p.evaluate(() => {
    const btn = document.getElementById('stop');
    if (!btn) return false;
    const r = btn.getBoundingClientRect();
    const hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
    return hit === btn || btn.contains(hit);
  });
  assert.ok(ok, `STOP-Knopf verdeckt (${label})`);
}
async function assertPmClear(p, label, { minSize = 64 } = {}) {
  const plus = await rectOf(p, '.s3d-box .pm-plus');
  const minus = await rectOf(p, '.s3d-box .pm-minus');
  const val = await rectOf(p, '.s3d-box .pm-val');
  assert.ok(plus && minus && val, `${label}: +/− nicht sichtbar`);
  assert.ok(plus.width >= minSize - 0.5 && plus.height >= minSize - 0.5 && minus.width >= minSize - 0.5 && minus.height >= minSize - 0.5, `${label}: Flächen kleiner als ${minSize} px`);
  for (const sel of ['.s3d-hud-left', '.s3d-hud-right', '.s3d-hud-bottom', '.s3d-junc', '.s3d-minimap', '.s3d-tools', '.s3d-ghost-badge', '.stopbar']) {
    const other = await rectOf(p, sel);
    for (const [name, r] of [['.pm-plus', plus], ['.pm-minus', minus], ['.pm-val', val]]) {
      assert.ok(!overlaps(r, other), `${label}: ${name} überlappt ${sel} (${JSON.stringify(r)} / ${JSON.stringify(other)})`);
    }
  }
  const tiles = await p.evaluate(() => Array.from(document.querySelectorAll('.s3d-hud .s3d-hud-panel, .s3d-hud .s3d-hud-badge')).filter((el) => {
    const st = getComputedStyle(el);
    return !el.closest('[hidden]') && st.display !== 'none' && st.visibility !== 'hidden' && Number(st.opacity) > 0.05 && el.getBoundingClientRect().width > 0;
  }).map((el) => { const r = el.getBoundingClientRect(); return { left: r.left, top: r.top, right: r.right, bottom: r.bottom }; }));
  for (const t of tiles) for (const r of [plus, minus, val]) assert.ok(!overlaps(r, t), `${label}: +/− überlappt eine HUD-Kachel ${JSON.stringify(t)}`);
  await assertStopUnobstructed(p, label);
}
async function stopAndFinish() {
  await api('/api/stop', {});
  await waitSnapshot((s) => s.state === 'paused' && s.can_finish === true, 'paused + can_finish');
  await api('/api/training/finish', { confirm: true });
  await waitSnapshot((s) => (s.state === 'finished' || s.state === 'aborted')
    && (s.telemetry?.state === 'QSWaitForStartRC' || s.telemetry?.state === 'QSWaitForStart'), 'finished/aborted');
}
async function shot(p, name) { if (shotDir) await p.screenshot({ path: path.join(shotDir, name), fullPage: false }); }
const ready3d = (p) => p.waitForFunction(() => window.__ready === true && Boolean(document.querySelector('.s3d-hud')), null, { timeout: 60000 });
const errors = [];
const watch = (p, tag) => {
  p.on('pageerror', (e) => errors.push(`[${tag}] ${String(e)}`));
  p.on('console', (m) => {
    if (m.type() === 'error' && !/favicon|Wake Lock|\/api\/calendar|\/api\/garmin/.test(m.location().url + m.text())) errors.push(`[${tag}] ${m.text()}`);
  });
};

let browser;
try {
  for (let i = 0; i < 100; i++) {
    if (await fetch(base + '/api/info').then((r) => r.ok, () => false)) break;
    await delay(100);
  }
  if (shotDir) await fs.mkdir(shotDir, { recursive: true });
  await api('/api/users', { id: 'pm-lauf', name: 'Simulator-Demo', ref_paces: { '10k': '6:00' }, photos: { enabled: false } });
  await api('/api/workouts', {
    format: 'myrun_training.workout', version: 1, id: 'pm-lauf-w', name: 'Plus-Minus Lauf', sport: 'run', description: '', author: '', tags: [], source: 'editor',
    blocks: [{ type: 'segment', label: 'Dauerlauf', duration_s: 1200, speed_mode: 'absolute', speed_kmh_start: 10, speed_kmh_end: 10, incline_pct_start: 0, incline_pct_end: 0, reference: '10k', messages: [] }],
  });
  browser = await chromium.launch({ executablePath: exe, args: ['--no-sandbox', '--disable-dev-shm-usage', '--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader'] });
  const mkCtx = (vp, phone = false) => browser.newContext({ viewport: vp, deviceScaleFactor: phone ? 2 : 1, isMobile: phone, hasTouch: phone, locale: 'de-DE' });
  const init = (c) => c.addInitScript(() => { localStorage.setItem('myrun3d.quality', 'niedrig'); localStorage.setItem('myrun3d.phone_active', '1'); localStorage.setItem('myrun3d.minimap', '1'); });

  // ================================================================== 1) Laufen, Workout
  const ld = await api('/api/training/load', { user: 'pm-lauf', workout: 'pm-lauf-w', course3d: { kind: 'island_terrain', route_id: 'kuestenrunde', strength: 1 } });
  const dCtx = await mkCtx({ width: 1280, height: 800 });
  await init(dCtx);
  const page = await dCtx.newPage();
  watch(page, 'desktop');
  await page.goto(`${base}/#/3d`);
  await ready3d(page);
  assert.equal(await page.locator('.s3d-box .pm:not([hidden])').count(), 0, 'Vor dem Start darf kein +/− sichtbar sein');
  await api('/api/training/start', { confirm: true, load_id: ld.snapshot.load_id });
  await waitSnapshot((s) => s.state === 'running' && (s.telemetry?.speed_meas_kmh || 0) > 3, 'Lauf läuft');
  await page.waitForSelector('.s3d-box .pm:not([hidden])', { timeout: 20000 });
  assert.equal(await page.locator('.s3d-box .pm-plus').getAttribute('aria-label'), 'Tempo um 5 Prozent erhöhen');
  assert.equal(await page.locator('.s3d-box .pm-minus').getAttribute('aria-label'), 'Tempo um 5 Prozent senken');
  assert.equal(await page.locator('.s3d-box .pm-plus .pm-cap').innerText(), '5 %');
  assert.match(await page.locator('.s3d-box .pm-val').innerText(), /Tempo ±0 % · 10,0 km\/h/);
  await assertPmClear(page, 'desktop-lauf-workout');
  await shot(page, 'plusminus_3d_lauf.png');

  await pmIdle(page);
  await page.locator('.s3d-box .pm-plus').click();
  await waitSnapshot((s) => s.manual_offsets?.speed_pct === 5, 'Lauf Workout +5 %');
  await page.waitForFunction(() => /Tempo \+5 % · 10,5 km\/h/.test(document.querySelector('.s3d-box .pm-val')?.textContent || ''), null, { timeout: 10000 });
  await pmIdle(page);
  await page.keyboard.press('PageDown');
  await waitSnapshot((s) => s.manual_offsets?.speed_pct === 0, 'Lauf Workout 0 via PageDown');
  await pmIdle(page);
  await page.keyboard.press('Equal');      // „=“ wie „+“ (ohne Umschalttaste)
  await waitSnapshot((s) => s.manual_offsets?.speed_pct === 5, 'Lauf Workout +5 % via „=“');
  await pmIdle(page);
  await holdKey(page, 'PageUp', 6);      // gehalten: nur ein Schritt
  await waitSnapshot((s) => s.manual_offsets?.speed_pct === 10, 'Lauf Workout +10 % via gehaltenem PageUp');
  await delay(1200);
  assert.equal((await api('/api/training')).manual_offsets.speed_pct, 10, 'gehaltene Taste darf nur einen Schritt auslösen');
  await pmIdle(page);
  await page.keyboard.press('ArrowUp');
  await page.keyboard.press('ArrowDown');
  await delay(600);
  assert.equal((await api('/api/training')).manual_offsets.speed_pct, 10, 'Pfeiltasten verstellen nichts');
  // schnelles Doppeltippen: der zweite Druck wird verworfen (nicht gepuffert)
  await pmIdle(page);
  await page.locator('.s3d-box .pm-minus').dblclick({ delay: 0 });
  await waitSnapshot((s) => s.manual_offsets?.speed_pct === 5, 'Doppeltipp = ein Schritt');
  await delay(1200);
  assert.equal((await api('/api/training')).manual_offsets.speed_pct, 5, 'schnelles Doppeltippen darf nicht puffern');
  await pmIdle(page);
  await page.locator('.s3d-box .pm-minus').click();
  await waitSnapshot((s) => s.manual_offsets?.speed_pct === 0, 'Lauf Workout zurück auf 0');
  assert.equal(await page.locator('.s3d-tools button:visible', { hasText: 'Tempo' }).count(), 0, 'Workout: keine Tempo-Tafel in der Leiste');

  // Tablet 1024×768 und Smartphone quer: keine Überdeckung
  await page.setViewportSize({ width: 1024, height: 768 });
  await delay(900);
  await assertPmClear(page, 'tablet-lauf-workout');
  await shot(page, 'plusminus_3d_lauf_tablet.png');
  await page.setViewportSize({ width: 1280, height: 800 });

  // Live: +/− bei den großen Ziffern, ohne alte Tasten
  await page.goto(`${base}/#/live`);
  await page.waitForSelector('.pm-live:not([hidden])', { timeout: 15000 });
  assert.equal(await page.locator('.controls button:has-text("Tempo −0,5")').count(), 0);
  assert.equal(await page.locator('.controls button:has-text("Tempo +0,5")').count(), 0);
  assert.ok(await page.locator('.controls button:has-text("Steigung +0,5")').isVisible(), 'Steigung ±0,5 bleibt');
  assert.ok(await page.locator('.controls button:has-text("Versatz zurücksetzen")').count() === 1, 'Versatz zurücksetzen bleibt');
  const lp = await rectOf(page, '.pm-live .pm-plus');
  const lv = await rectOf(page, '.values');
  assert.ok(lp.width >= 80 && lp.height >= 80 && lp.top >= lv.top && lp.top < lv.bottom, `Live: große Fläche bei den Ziffern (${JSON.stringify(lp)})`);
  assert.equal(await page.locator('.pm').count(), 1, 'Live: genau ein +/−');
  await pmIdle(page);
  await page.locator('.pm-live .pm-plus').click();
  await waitSnapshot((s) => s.manual_offsets?.speed_pct === 5, 'Live +5 %');
  await page.waitForFunction(() => (document.querySelector('.offsetline')?.textContent || '').includes('Tempo +5,0 %'), null, { timeout: 10000 });
  await pmIdle(page);
  await page.keyboard.press('Minus');
  await waitSnapshot((s) => s.manual_offsets?.speed_pct === 0, 'Live 0 via Minus');
  const liveStatLabels = await page.locator('.val.statcell:not(.hidden) .k').allTextContents();
  assert.ok(liveStatLabels.includes('Höhenmeter ↑ m'), `Live: Höhenmeter-Kachel fehlt (${JSON.stringify(liveStatLabels)})`);
  assert.ok(liveStatLabels.includes('Ø Pace min/km'), `Live: Ø-Pace-Kachel fehlt (${JSON.stringify(liveStatLabels)})`);
  assert.ok(!liveStatLabels.includes('Ø HF bpm'), `Live: ohne HF-Gurt darf Ø HF nicht sichtbar sein (${JSON.stringify(liveStatLabels)})`);
  await shot(page, 'plusminus_live_lauf.png');
  // Eingabefelder: Tippen von „+“ darf nichts verstellen
  await page.evaluate(() => { const i = document.createElement('input'); i.id = 'pm-probe'; document.body.append(i); i.focus(); });
  await page.keyboard.type('+-');
  await delay(500);
  assert.equal((await api('/api/training')).manual_offsets.speed_pct, 0, 'Tippen in Eingabefeldern verstellt nichts');
  await page.evaluate(() => document.getElementById('pm-probe')?.remove());

  // Smartphone hochkant: Live ohne Scrollen
  await page.setViewportSize({ width: 390, height: 844 });
  await delay(600);
  const pp = await rectOf(page, '.pm-live .pm-plus');
  const pm = await rectOf(page, '.pm-live .pm-minus');
  const stop = await rectOf(page, '.stopbar');
  assert.ok(pp.width >= 64 && pp.height >= 64 && pm.width >= 64 && pm.height >= 64, 'Live 390×844: Flächen mind. 64 px');
  assert.ok(pp.bottom <= stop.top && pm.bottom <= stop.top, 'Live 390×844: +/− sichtbar über der STOP-Leiste');
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth), 'Live 390×844: kein horizontales Überlaufen');
  await shot(page, 'plusminus_live_lauf_390.png');
  await page.setViewportSize({ width: 1280, height: 800 });

  // Pause: +/− verschwindet
  await page.goto(`${base}/#/3d`);
  await ready3d(page);
  await page.waitForSelector('.s3d-box .pm:not([hidden])', { timeout: 15000 });
  await api('/api/stop', {});
  await waitSnapshot((s) => s.state === 'paused', 'pausiert');
  await page.waitForSelector('.s3d-box .pm', { state: 'hidden', timeout: 10000 });
  await stopAndFinish();
  await dCtx.close();

  // ================================================================== 2) Strecke ablaufen
  const lw = await api('/api/training/load_course', { user: 'pm-lauf', course3d: { kind: 'island_terrain', island: 'klaus_island', route_id: 'kuestenrunde', terrain_strength_pct: 100 } });
  await api('/api/training/start', { confirm: true, load_id: lw.snapshot.load_id });
  await waitSnapshot((s) => s.state === 'running' && Boolean(s.course_walk), 'Strecke läuft');
  await api('/api/sim/console', { speed_kmh: 10 });
  await waitSnapshot((s) => (s.telemetry?.speed_meas_kmh || 0) > 3, 'Band läuft');
  const wCtx = await mkCtx({ width: 1280, height: 800 });
  await init(wCtx);
  const wp = await wCtx.newPage();
  watch(wp, 'walk');
  await wp.goto(`${base}/#/3d`);
  await ready3d(wp);
  await wp.waitForSelector('.s3d-box .pm:not([hidden])', { timeout: 20000 });
  assert.match(await wp.locator('.s3d-box .pm-val').innerText(), /^10,0 km\/h$/);
  await wp.waitForSelector('.s3d-hud-stats:not([hidden])', { timeout: 10000 });
  const walkStatsFull = (await wp.locator('.s3d-hud-stats-full').textContent()) || '';
  assert.match(walkStatsFull, /Hm ↑ \d+ · Ø \d+:\d{2} \(km \d+:\d{2}\)/, `Strecke Desktop: Statistikzeile unerwartet (${walkStatsFull})`);
  await assertPmClear(wp, 'desktop-walk');
  const t0 = (await api('/api/training')).telemetry.speed_set_kmh;
  await pmIdle(wp);
  await wp.locator('.s3d-box .pm-plus').click();
  const s1 = await waitSnapshot((s) => s.telemetry?.speed_set_kmh > t0 + 0.2, 'Strecke +5 %');
  assert.ok(Math.abs(s1.telemetry.speed_set_kmh - t0 * 1.05) <= 0.11, `Tempo ×1,05 (${t0} → ${s1.telemetry.speed_set_kmh})`);
  await wp.waitForFunction((v) => (document.querySelector('.s3d-box .pm-val')?.textContent || '').includes(String(v.toFixed(1)).replace('.', ',')), s1.telemetry.speed_set_kmh, { timeout: 10000 });
  await pmIdle(wp);
  await wp.keyboard.press('PageDown');
  await waitSnapshot((s) => Math.abs(s.telemetry.speed_set_kmh - t0) < 0.15, 'Strecke zurück');
  // Tempo-Tafel: Schnellwahl bleibt, ±0,5 ist weg; +/− weicht links aus und überdeckt die Tafel nicht
  await wp.locator('#s3d-walk-toggle').click();
  await wp.waitForSelector('#s3d-walk-panel', { state: 'visible' });
  assert.equal(await wp.locator('#s3d-walk-panel button').count(), 3, 'nur Schnellwahl 10/12/15');
  assert.equal(await wp.locator('#s3d-walk-speed-minus, #s3d-walk-speed-plus').count(), 0, 'alte ±0,5-Knöpfe sind entfernt');
  await delay(500);
  const panel = await rectOf(wp, '#s3d-walk-panel');
  for (const sel of ['.pm-plus', '.pm-minus', '.pm-val']) assert.ok(!overlaps(await rectOf(wp, `.s3d-box ${sel}`), panel), `Tempo-Tafel überdeckt ${sel}`);
  assert.ok(!overlaps(await rectOf(wp, '.s3d-minimap'), panel), 'Tempo-Tafel überdeckt die Minikarte');
  assert.ok(!overlaps(await rectOf(wp, '.s3d-minimap'), await rectOf(wp, '.s3d-junc')), 'Minikarte überdeckt die Kreuzungswahl (Tempo-Tafel offen)');
  assert.ok(!overlaps(panel, await rectOf(wp, '.s3d-hud-right')), 'Tempo-Tafel überdeckt die HUD-Kacheln rechts');
  await assertPmClear(wp, 'desktop-walk-tafel');
  await shot(wp, 'plusminus_3d_strecke_tafel.png');
  await wp.locator('#s3d-walk-toggle').click();
  await shot(wp, 'plusminus_3d_strecke.png');
  await wCtx.close();

  // Live (Strecke ablaufen)
  const lCtx = await mkCtx({ width: 1280, height: 800 });
  const lp2 = await lCtx.newPage();
  watch(lp2, 'walk-live');
  await lp2.goto(`${base}/#/live`);
  await lp2.waitForSelector('.pm-live:not([hidden])', { timeout: 20000 });
  assert.equal(await lp2.locator('#walk-speed-minus, #walk-speed-plus').count(), 0, 'Live: alte ±0,5-Knöpfe entfernt');
  assert.equal(await lp2.locator('#walk-speed-10').count(), 1, 'Live: Schnellwahl bleibt');
  await pmIdle(lp2);
  await lp2.locator('.pm-live .pm-plus').click();
  await waitSnapshot((s) => s.telemetry?.speed_set_kmh > t0 + 0.2, 'Live Strecke +5 %');
  await pmIdle(lp2);
  await lp2.locator('.pm-live .pm-minus').click();
  await waitSnapshot((s) => Math.abs(s.telemetry.speed_set_kmh - t0) < 0.15, 'Live Strecke zurück');
  await lCtx.close();

  // ================================================================== 3) Smartphone quer (Laufen, Strecke ablaufen)
  for (const [w, h] of [[844, 390], [740, 360]]) {
    const pCtx = await mkCtx({ width: w, height: h }, true);
    await init(pCtx);
    const pp2 = await pCtx.newPage();
    watch(pp2, `phone-${w}`);
    await pp2.goto(`${base}/#/3d`);
    await ready3d(pp2);
    await pp2.waitForSelector('.s3d-box .pm:not([hidden])', { timeout: 20000 });
    await pp2.waitForSelector('.s3d-junc:not([hidden])', { timeout: 20000 });
    await delay(700);
    const rSt = await rectOf(pp2, '.s3d-hud-stats');
    const phStText = (await pp2.locator('.s3d-hud-stats-compact').textContent()) || '';
    assert.match(phStText, /↑ \d+ m · Ø \d+:\d{2}/, `phone-${w}x${h}-lauf: Kompakttext unerwartet (${phStText})`);
    if (w >= 760) {
      assert.ok(rSt && rSt.height <= 26, `phone-${w}x${h}-lauf: kompakte Statistikzeile erwartet (${JSON.stringify(rSt)})`);
    }
    if (rSt) {
      assert.ok(!overlaps(rSt, await rectOf(pp2, '.s3d-tools')), `phone-${w}x${h}-lauf: Statistikzeile überlappt Werkzeugleiste`);
      assert.ok(!overlaps(rSt, await rectOf(pp2, '.s3d-junc')), `phone-${w}x${h}-lauf: Statistikzeile überlappt Kreuzungswahl`);
    }
    await assertPmClear(pp2, `phone-${w}x${h}-lauf`);
    await pmIdle(pp2);
    await pp2.locator('.s3d-box .pm-plus').tap();
    await waitSnapshot((s) => s.telemetry?.speed_set_kmh > t0 + 0.2, `phone ${w} Tempo +`);
    await pmIdle(pp2);
    await pp2.locator('.s3d-box .pm-minus').tap();
    await waitSnapshot((s) => Math.abs(s.telemetry.speed_set_kmh - t0) < 0.15, `phone ${w} Tempo zurück`);
    await shot(pp2, `plusminus_phone_lauf_${w}x${h}.png`);
    await pCtx.close();
  }
  await stopAndFinish();

  assert.deepEqual(errors, [], `Konsolen-/Seitenfehler: ${JSON.stringify(errors)}`);
  console.log('OK: großes +/− beim Laufen (Workout, Strecke ablaufen, Live, Tasten, ohne Überdeckung) bestanden');
} catch (e) {
  console.error(logs);
  throw e;
} finally {
  if (browser) await browser.close();
  sim.kill('SIGTERM');
  await delay(500);
  await fs.rm(data, { recursive: true, force: true });
}
