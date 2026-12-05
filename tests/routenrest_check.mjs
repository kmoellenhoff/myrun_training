// Sichtprüfung Routenrest und Höhenprofil bei „Strecke ablaufen“ (3D Desktop, 3D Smartphone quer, Live, Wenden, ohne Route).
// Startet nur einen lokalen Simulator mit temporären synthetischen Testdaten.
// Aufruf: NODE_PATH=$(npm root -g) CHROMIUM=... MYRUN_CLI=... node tests/routenrest_check.mjs [Zielverzeichnis-für-Screenshots]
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
const shotDir = process.argv[2] ? path.resolve(process.argv[2]) : path.join(root, 'docs/img');
const exe = process.env.CHROMIUM
  || (await fs.stat('/usr/bin/chromium').then(() => '/usr/bin/chromium', () => null))
  || (await fs.stat('/usr/bin/google-chrome').then(() => '/usr/bin/google-chrome', () => undefined));

const port = await new Promise((res) => {
  const l = net.createServer().listen(0, '127.0.0.1', () => {
    const p = l.address().port;
    l.close(() => res(p));
  });
});
const data = await fs.mkdtemp(path.join(os.tmpdir(), 'myrun-routenrest-'));
const config = path.join(data, 'config.toml');
await fs.writeFile(config, `[paths]\ndata_dir = ${JSON.stringify(path.join(data, 'data'))}\n`);
const sim = spawn(cli, ['--config', config, '--sim', '--time-scale', '6', 'serve', '--host', '127.0.0.1', '--port', String(port)],
  { cwd: root, env: { ...process.env, PYTHONPATH: path.join(root, 'src') }, stdio: ['ignore', 'ignore', 'pipe'] });
let logs = '';
sim.stderr.on('data', (c) => { logs += c; });
const base = `http://127.0.0.1:${port}`;

async function api(endpoint, body, method, okOnly = true) {
  const r = await fetch(base + endpoint, body === undefined
    ? {}
    : { method: method || 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) });
  const j = await r.json().catch(() => ({}));
  if (okOnly) assert.ok(r.ok, `${endpoint}: ${r.status} ${JSON.stringify(j)}`);
  return j;
}

async function waitSnapshot(predicate, what, timeoutMs = 60000) {
  const deadline = Date.now() + timeoutMs;
  let last = null;
  while (Date.now() < deadline) {
    last = await api('/api/training');
    if (predicate(last)) return last;
    await delay(150);
  }
  throw new Error(`Timeout beim Warten auf ${what}: Stand=${JSON.stringify({ state: last?.state, rp: last?.scene3d?.route_progress })}`);
}

function overlaps(a, b) {
  if (!a || !b) return false;
  return a.left < b.right - 1 && a.right > b.left + 1 && a.top < b.bottom - 1 && a.bottom > b.top + 1;
}

async function rectOf(page, selector) {
  return page.evaluate((sel) => {
    const el = document.querySelector(sel);
    if (!el) return null;
    const st = getComputedStyle(el);
    if (st.display === 'none' || st.visibility === 'hidden' || Number(st.opacity) === 0 || el.hidden) return null;
    const r = el.getBoundingClientRect();
    if (r.width === 0 || r.height === 0) return null;
    return { left: r.left, top: r.top, right: r.right, bottom: r.bottom, width: r.width, height: r.height };
  }, selector);
}

async function assertStopUnobstructed(page, label) {
  const ok = await page.evaluate(() => {
    const btn = document.getElementById('stop');
    if (!btn) return false;
    const r = btn.getBoundingClientRect();
    if (r.width < 40 || r.height < 30) return false;
    const hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
    return hit === btn || btn.contains(hit);
  });
  assert.ok(ok, `STOP-Knopf verdeckt oder nicht sichtbar (${label})`);
}

async function stopAndFinish() {
  await api('/api/stop', {});
  await waitSnapshot((s) => s.state === 'paused' && s.can_finish === true, 'paused + can_finish');
  await api('/api/training/finish', { confirm: true });
  await waitSnapshot((s) => (s.state === 'finished' || s.state === 'aborted')
    && (s.telemetry?.state === 'QSWaitForStartRC' || s.telemetry?.state === 'QSWaitForStart'), 'finished/aborted + QSWaitForStart');
}

const hudText = (page, sel) => page.evaluate((s) => document.querySelector(s)?.textContent?.trim() ?? '', sel);

let browser;
try {
  for (let i = 0; i < 100; i++) {
    if (await fetch(base + '/api/info').then((r) => r.ok, () => false)) break;
    await delay(100);
  }
  await api('/api/users', { id: 'route-demo', name: 'Simulator-Demo', ref_paces: { '10k': '6:00' }, photos: { enabled: false } });

  // ---------------------------------------------------------------- Vorbereitung: Strecke ablaufen mit benannter Route
  const loaded = await api('/api/training/load_course', {
    user: 'route-demo',
    course3d: { kind: 'island_terrain', island: 'klaus_island', route_id: 'kuestenrunde', terrain_strength_pct: 100 },
  });
  assert.equal(loaded.snapshot.scene3d.course_id, 'klaus_island');
  await api('/api/training/start', { confirm: true, load_id: loaded.snapshot.load_id });
  await waitSnapshot((s) => s.state === 'running' && !!s.course_walk, 'course_walk running');
  await api('/api/sim/console', { speed_kmh: 9 });
  const s1 = await waitSnapshot((s) => s.distance_m > 250 && s.scene3d?.route_progress?.state === 'on', 'Routenfortschritt on');
  const rp1 = s1.scene3d.route_progress;
  console.log('route_progress', JSON.stringify(rp1));
  assert.equal(rp1.route_id, 'kuestenrunde');
  assert.ok(rp1.name && rp1.total_m > 0 && rp1.remaining_m > 0, 'Routenfortschritt unvollständig');
  assert.ok(Array.isArray(s1.scene3d.route_profile) && s1.scene3d.route_profile.length >= 2 && s1.scene3d.route_profile.length <= 200,
    'route_profile fehlt oder zu lang');

  browser = await chromium.launch({
    executablePath: exe,
    args: ['--no-sandbox', '--disable-dev-shm-usage', '--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader'],
  });
  const errors = [];
  const attachErrorWatch = (page, tag) => {
    page.on('pageerror', (e) => errors.push(`[${tag}] ${String(e)}`));
    page.on('response', (r) => {
      if (r.status() >= 400 && !r.url().endsWith('favicon.ico')) errors.push(`[${tag}] HTTP ${r.status()} ${r.url()}`);
    });
    page.on('console', (m) => {
      if (m.type() === 'error' && !m.location().url.endsWith('favicon.ico') && !/Wake Lock/.test(m.text())) errors.push(`[${tag}] ${m.text()}`);
    });
  };
  await fs.mkdir(shotDir, { recursive: true });

  // ---------------------------------------------------------------- 1. 3D Desktop 1280x720
  const deskCtx = await browser.newContext({ viewport: { width: 1280, height: 720 }, deviceScaleFactor: 1, locale: 'de-DE' });
  await deskCtx.addInitScript(() => {
    localStorage.setItem('myrun3d.quality', 'niedrig');
    localStorage.setItem('myrun3d.camera', 'verfolger');
    localStorage.setItem('myrun3d.minimap', '1');
  });
  const page = await deskCtx.newPage();
  attachErrorWatch(page, 'desktop');
  await page.goto(`${base}/#/3d?debug=1`);
  await page.waitForFunction(() => window.__ready && window.__s3d?.courseId === 'klaus_island', null, { timeout: 60000 });
  await page.waitForSelector('.s3d-hud-interval:not([hidden])', { timeout: 30000 });
  await page.waitForFunction(() => {
    const p = document.querySelector('.s3d-hud-profile');
    return p && !p.hidden && /noch/.test(document.querySelector('.s3d-hud-interval')?.textContent || '');
  }, null, { timeout: 30000 });
  await page.mouse.move(400, 300);
  await delay(500);

  const iv = await page.evaluate(() => {
    const el = document.querySelector('.s3d-hud-interval');
    const pr = el.querySelector('progress');
    const prVis = !!pr && !pr.hidden && getComputedStyle(pr).display !== 'none' && pr.getBoundingClientRect().width > 0;
    return { text: el.textContent, progressVisible: prVis, progressValue: pr ? pr.value : null };
  });
  console.log('3d-interval', JSON.stringify(iv));
  assert.ok(iv.text.includes(rp1.name), `Routenname fehlt im Intervall-Feld: ${iv.text}`);
  assert.ok(/noch [\d,.]+ km/.test(iv.text), `„noch … km“ fehlt: ${iv.text}`);
  assert.ok(iv.progressVisible && iv.progressValue > 0 && iv.progressValue < 1, `Fortschrittsbalken fehlt: ${JSON.stringify(iv)}`);
  const snap3d = await api('/api/training');
  assert.equal(snap3d.scene3d.route_progress.state, 'on');
  const prof = await page.evaluate(() => {
    const el = document.querySelector('.s3d-hud-profile');
    const m = el?.querySelector('.s3d-hud-marker');
    const line = el?.querySelector('.s3d-hud-elevation-line');
    return {
      hidden: el?.hidden, w: el?.getBoundingClientRect().width, h: el?.getBoundingClientRect().height,
      marker: m ? m.getAttribute('visibility') : null, cx: m?.getAttribute('cx'),
      pts: (line?.getAttribute('points') || '').split(' ').length, title: el?.querySelector('.s3d-hud-profile-title')?.textContent,
    };
  });
  console.log('3d-profil', JSON.stringify(prof));
  assert.ok(prof.hidden === false && prof.w > 100 && prof.h > 20, 'Höhenprofil-Panel nicht sichtbar');
  assert.equal(prof.marker, 'visible', 'Positionsmarke fehlt');
  assert.ok(prof.pts >= 2, 'Profillinie leer');
  await assertStopUnobstructed(page, 'Desktop');
  const rProfD = await rectOf(page, '.s3d-hud-profile');
  for (const sel of ['.s3d-minimap', '.s3d-junc', '.s3d-ghost-badge', '.stopbar', '.s3d-hud-interval']) {
    assert.ok(!overlaps(rProfD, await rectOf(page, sel)), `Desktop: Höhenprofil überlappt ${sel}`);
  }
  await page.screenshot({ path: path.join(shotDir, 'routenrest_3d_desktop.png') });
  const profileBefore = JSON.stringify((await api('/api/training')).scene3d.route_profile);
  await deskCtx.close();

  // ---------------------------------------------------------------- 2. 3D Smartphone quer 844x390
  const phoneCtx = await browser.newContext({ viewport: { width: 844, height: 390 }, deviceScaleFactor: 2, hasTouch: true, isMobile: true, locale: 'de-DE' });
  await phoneCtx.addInitScript(() => {
    localStorage.setItem('myrun3d.phone_active', '1');
    localStorage.setItem('myrun3d.quality', 'niedrig');
    localStorage.setItem('myrun3d.camera', 'verfolger');
    localStorage.setItem('myrun3d.minimap', '1');
  });
  const ph = await phoneCtx.newPage();
  attachErrorWatch(ph, 'phone');
  await ph.goto(`${base}/#/3d?debug=1`);
  await ph.waitForFunction(() => window.__ready && window.__s3d?.courseId === 'klaus_island', null, { timeout: 60000 });
  await ph.waitForFunction(() => {
    const p = document.querySelector('.s3d-hud-profile');
    return p && !p.hidden && /noch/.test(document.querySelector('.s3d-hud-interval')?.textContent || '');
  }, null, { timeout: 30000 });
  await ph.mouse.click(422, 200);
  await delay(600);
  const phoneSelectors = ['.s3d-minimap', '.s3d-junc', '.s3d-ghost-badge', '.stopbar', '.s3d-tools', '.s3d-hud-interval',
    '.s3d-hud-left > .s3d-hud-panel', '.s3d-hud-left > .s3d-hud-vitals', '.s3d-hud-left > .s3d-hud-badges', '.s3d-hud-right .s3d-hud-totals'];
  async function phoneOverlapList() {
    const rProf = await rectOf(ph, '.s3d-hud-profile');
    assert.ok(rProf, 'Smartphone: Höhenprofil nicht sichtbar');
    const bad = [];
    for (const sel of phoneSelectors) {
      const other = await rectOf(ph, sel);
      if (overlaps(rProf, other)) bad.push(`${sel}: ${JSON.stringify(other)}`);
    }
    return { rProf, bad };
  }
  // 2a. Normale Ansicht (mit Kopfzeile): Szene nur ca. 160 px hoch, Höhenprofil ist dort ausgeblendet (hud.css)
  assert.equal(await rectOf(ph, '.s3d-hud-profile'), null, 'Smartphone ohne Vollbild: Höhenprofil müsste ausgeblendet sein');
  await ph.screenshot({ path: path.join(data, 'phone_kopfzeile.png') });
  // 2b. Vollbild (so wird das Smartphone quer im Training genutzt): darf nichts überlappen
  // Das Screenshot-Rendering kann die Leiste zwischenzeitlich ausblenden.
  await ph.keyboard.press('Shift');
  const fullscreenBtn = ph.locator('.s3d-tools button', { hasText: 'Vollbild' });
  await fullscreenBtn.hover();
  await fullscreenBtn.click();
  await ph.waitForFunction(() => document.body.classList.contains('s3d-full'));
  await delay(900);
  const full = await phoneOverlapList();
  console.log('phone-vollbild Profil', JSON.stringify(full.rProf), 'Überlappungen:', JSON.stringify(full.bad));
  await ph.screenshot({ path: path.join(shotDir, 'routenrest_3d_phone.png') });
  assert.deepEqual(full.bad, [], `Smartphone (Vollbild): Höhenprofil ${JSON.stringify(full.rProf)} überlappt`);
  assert.ok(full.rProf.height < 70, `Smartphone: Höhenprofil zu hoch: ${full.rProf.height}`);
  await assertStopUnobstructed(ph, 'Smartphone quer');
  await phoneCtx.close();

  // ---------------------------------------------------------------- 3. Live-Seite 1280x800
  const liveCtx = await browser.newContext({ viewport: { width: 1280, height: 800 }, deviceScaleFactor: 1, locale: 'de-DE' });
  const live = await liveCtx.newPage();
  attachErrorWatch(live, 'live');
  await live.goto(`${base}/#/live`);
  await live.waitForFunction(() => /noch/.test(document.querySelector('.stepbox')?.textContent || ''), null, { timeout: 15000 });
  const liveTxt = await live.evaluate(() => {
    const k = [...document.querySelectorAll('.k')].find((e) => e.textContent === 'Restdistanz');
    const tile = k?.parentElement;
    return { tile: tile?.textContent?.trim() ?? '', step: document.querySelector('.stepbox')?.textContent?.trim() ?? '',
      barPx: document.querySelector('.stepbox .progressbar > *')?.getBoundingClientRect().width ?? 0 };
  });
  console.log('live', JSON.stringify(liveTxt));
  assert.ok(liveTxt.tile.includes('Restdistanz') && /noch [\d,.]+ km/.test(liveTxt.tile + liveTxt.step), `Live: Restdistanz-Kachel ohne Routenrest: ${liveTxt.tile}`);
  assert.ok(/Route: [\d,.]+ von [\d,.]+ km · noch [\d,.]+ km/.test(liveTxt.tile + liveTxt.step), `Live: Routenzeile fehlt: ${liveTxt.tile} | ${liveTxt.step}`);
  assert.ok(liveTxt.step.includes(rp1.name), `Live: Routenname fehlt: ${liveTxt.step}`);
  assert.ok(liveTxt.barPx > 0, 'Live: Fortschrittsbalken (Breite) fehlt');
  // Restdistanz-Kachel und Schrittbox gemeinsam ins Bild holen (unten liegt die feste STOP-Leiste)
  await live.evaluate(() => window.scrollTo(0, 290));
  await delay(300);
  await live.screenshot({ path: path.join(shotDir, 'routenrest_live.png') });

  // ---------------------------------------------------------------- 4. Wenden -> off, Profil ändert sich
  const turn = await api('/api/training/turn_around', {});
  console.log('turn_around', JSON.stringify(turn));
  const s4 = await waitSnapshot((s) => s.scene3d?.route_progress?.state === 'off', 'route_progress off nach Wenden', 20000);
  assert.equal(s4.scene3d.route_progress.state, 'off');
  const profileAfter = JSON.stringify(s4.scene3d.route_profile);
  assert.notEqual(profileAfter, profileBefore, 'route_profile hat sich nach dem Wenden nicht geändert');
  await live.waitForFunction(() => /abseits/.test(document.querySelector('.stepbox')?.textContent || ''), null, { timeout: 10000 });
  const liveOff = await live.evaluate(() => document.querySelector('.stepbox')?.textContent?.trim());
  console.log('live-off', liveOff);
  const p3 = await liveCtx.newPage();
  attachErrorWatch(p3, 'off3d');
  await p3.setViewportSize({ width: 1280, height: 720 });
  await p3.addInitScript(() => { localStorage.setItem('myrun3d.quality', 'niedrig'); });
  await p3.goto(`${base}/#/3d?debug=1`);
  await p3.waitForFunction(() => window.__ready && window.__s3d?.courseId === 'klaus_island', null, { timeout: 60000 });
  await p3.waitForFunction(() => /abseits/.test(document.querySelector('.s3d-hud-interval')?.textContent || ''), null, { timeout: 15000 });
  console.log('3d-off', await hudText(p3, '.s3d-hud-interval'));
  const profOff = await rectOf(p3, '.s3d-hud-profile');
  assert.ok(profOff, 'Nach Wenden: Höhenprofil nicht sichtbar');
  await liveCtx.close();

  // ---------------------------------------------------------------- 5. Standardroute: Klaus Island ohne route_id
  await stopAndFinish();
  const loaded2 = await api('/api/training/load_course', {
    user: 'route-demo',
    course3d: { kind: 'island_terrain', island: 'klaus_island', terrain_strength_pct: 100 },
  });
  await api('/api/training/start', { confirm: true, load_id: loaded2.snapshot.load_id });
  await waitSnapshot((s) => s.state === 'running' && !!s.course_walk, 'course_walk (Standardroute) running');
  await api('/api/sim/console', { speed_kmh: 9 });
  const s5 = await waitSnapshot((s) => s.distance_m > 150, 'Distanz Standardroute');
  assert.equal(s5.scene3d.route_progress?.route_id, null, 'route_id bleibt bei der Standardroute unverändert');
  assert.equal(s5.scene3d.route_progress?.name, 'Küstenrunde 10 km', 'Standardroute fehlt');
  assert.equal(s5.scene3d.route_progress?.state, 'on');
  assert.ok(s5.scene3d.route_progress?.remaining_m > 0, 'Restdistanz der Standardroute fehlt');
  console.log('ohne-route route_profile Punkte:', Array.isArray(s5.scene3d.route_profile) ? s5.scene3d.route_profile.length : s5.scene3d.route_profile,
    '| course.elevation:', JSON.stringify(Object.keys(s5.scene3d)));
  const ctx5 = await browser.newContext({ viewport: { width: 1280, height: 720 }, locale: 'de-DE' });
  await ctx5.addInitScript(() => { localStorage.setItem('myrun3d.quality', 'niedrig'); });
  const p5 = await ctx5.newPage();
  attachErrorWatch(p5, 'ohneRoute');
  await p5.goto(`${base}/#/3d?debug=1`);
  await p5.waitForFunction(() => window.__ready && window.__s3d?.courseId === 'klaus_island', null, { timeout: 60000 });
  await p5.waitForSelector('.s3d-hud-interval:not([hidden])', { timeout: 30000 });
  await delay(1500);
  const txt5 = await hudText(p5, '.s3d-hud-interval');
  console.log('3d-ohne-route', txt5);
  assert.ok(/noch [\d,.]+ km/.test(txt5), `Standardroute: „noch … km“ fehlt: ${txt5}`);
  await p5.screenshot({ path: path.join(shotDir, 'trainingswerte_standardroute.png') });
  const prof5 = await rectOf(p5, '.s3d-hud-profile');
  console.log('ohne-route Profil sichtbar:', !!prof5);
  assert.ok(prof5, 'Ohne Route: Höhenprofil nicht sichtbar');
  const live5 = await ctx5.newPage();
  attachErrorWatch(live5, 'live5');
  await live5.goto(`${base}/#/live`);
  await live5.waitForFunction(() => /Küstenrunde 10 km/.test(document.querySelector('.stepbox')?.textContent || '')
    && /noch [\d,.]+ km/.test(document.querySelector('.stepbox')?.textContent || ''), null, { timeout: 30000 });
  await delay(1200);
  const tile5 = await live5.evaluate(() => [...document.querySelectorAll('.k')].find((e) => e.textContent === 'Restdistanz')?.parentElement?.textContent ?? '');
  console.log('live-ohne-route', tile5);
  assert.ok(/noch [\d,.]+ km/.test(tile5 + await hudText(live5, '.stepbox')), `Live Standardroute: „noch … km“ fehlt: ${tile5}`);
  await ctx5.close();

  assert.deepEqual(errors, [], `Browserfehler: ${JSON.stringify(errors)}`);
  console.log('OK: Routenrest und Höhenprofil (Desktop, Smartphone quer, Live, Wenden, ohne Route) bestanden');
  await stopAndFinish().catch(() => {});
} catch (e) {
  console.error(logs);
  throw e;
} finally {
  if (browser) await browser.close();
  sim.kill('SIGTERM');
  await delay(500);
  await fs.rm(data, { recursive: true, force: true });
}
