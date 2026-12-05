// Sichtprüfung der 3D-Bedienleiste, Statusanzeigen, ERG-Rückfrage und Minikarte mit Simulator und Chromium (Playwright).
// Startet nur einen lokalen Simulator mit temporären Daten.
// Aufruf: PLAYWRIGHT_CORE=... CHROMIUM=... node tests/leiste3d_check.mjs [img-dir]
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
const imgDir = process.argv[2] ? path.resolve(process.argv[2]) : null;
const exe = process.env.CHROMIUM
  || (await fs.stat('/usr/bin/chromium').then(() => '/usr/bin/chromium', () => null))
  || (await fs.stat('/usr/bin/google-chrome').then(() => '/usr/bin/google-chrome', () => undefined));

const port = await new Promise((res) => {
  const l = net.createServer().listen(0, '127.0.0.1', () => {
    const p = l.address().port;
    l.close(() => res(p));
  });
});
const data = await fs.mkdtemp(path.join(os.tmpdir(), 'myrun-leiste3d-'));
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

function overlaps(a, b) {
  if (!a || !b) return false;
  return a.left < b.right - 1 && a.right > b.left + 1 && a.top < b.bottom - 1 && a.bottom > b.top + 1;
}

async function rectOf(page, selector) {
  return page.evaluate((sel) => {
    const el = document.querySelector(sel);
    if (!el) return null;
    const st = getComputedStyle(el);
    if (st.display === 'none' || st.visibility === 'hidden' || Number(st.opacity) === 0) return null;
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

let browser;
try {
  for (let i = 0; i < 100; i++) {
    if (await fetch(base + '/api/info').then((r) => r.ok, () => false)) break;
    await delay(100);
  }
  await api('/api/users', { id: 'leiste-demo', name: 'Simulator-Demo', ref_paces: { '10k': '6:00' }, photos: { enabled: false } });
  await api('/api/workouts', {
    format: 'myrun_training.workout',
    version: 1,
    id: 'leiste-lauf',
    name: 'Klaus Island',
    description: 'Synthetische Testdaten.',
    author: '',
    tags: ['simulator'],
    source: 'editor',
    blocks: [{
      type: 'segment',
      label: 'Küstenrunde',
      duration_s: 1500,
      speed_mode: 'absolute',
      speed_kmh_start: 8,
      speed_kmh_end: 8,
      incline_pct_start: 0,
      incline_pct_end: 0,
      reference: '10k',
      messages: [],
    }],
  });
  await api('/api/users/leiste-demo/bots', { level: 'few' }, 'PUT');
  const { snapshot } = await api('/api/training/load', {
    user: 'leiste-demo',
    workout: 'leiste-lauf',
    course3d: { kind: 'island_fixed', route_id: 'kuestenrunde' },
    ghost: { mode: 'pace', pace_s_per_km: 420 },
  });
  assert.equal(snapshot.scene3d.course_id, 'klaus_island');

  browser = await chromium.launch({
    executablePath: exe,
    args: ['--no-sandbox', '--disable-dev-shm-usage', '--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader'],
  });
  const errors = [];
  const attachErrorWatch = (page) => {
    page.on('pageerror', (e) => errors.push(String(e)));
    page.on('response', (r) => {
      if (r.status() >= 400 && !r.url().endsWith('favicon.ico')) {
        errors.push(`HTTP ${r.status()} ${r.url()}`);
      }
    });
    page.on('console', (m) => {
      if (m.type() === 'error' && !m.location().url.endsWith('favicon.ico') && !/Wake Lock/.test(m.text())) {
        errors.push(m.text());
      }
    });
  };

  // ------------------------------------------------------------------ 1. Desktop 1280x720
  const deskCtx = await browser.newContext({ viewport: { width: 1280, height: 720 }, deviceScaleFactor: 1, locale: 'de-DE' });
  await deskCtx.addInitScript(() => {
    localStorage.setItem('myrun3d.quality', 'niedrig');
    localStorage.setItem('myrun3d.camera', 'verfolger');
    localStorage.setItem('myrun3d.minimap', '1');
  });
  const page = await deskCtx.newPage();
  attachErrorWatch(page);

  await page.goto(`${base}/#/3d?debug=1`);
  await page.waitForFunction(() => window.__ready && window.__s3d?.courseId === 'klaus_island');
  await api('/api/training/start', { confirm: true, load_id: snapshot.load_id });
  await page.waitForFunction(() => {
    const d = window.__s3d?.debug();
    return d?.moving && d.target > 18;
  }, null, { timeout: 90000 });
  const startedAt = Date.now();

  // 1a. Transparente HUD-Kacheln + Textschatten
  const hudStyle = await page.evaluate(() => {
    const hud = document.querySelector('.s3d-hud');
    const panel = document.querySelector('.s3d-hud-panel');
    const bg = getComputedStyle(panel).backgroundColor;
    const m = bg.match(/rgba\([^,]+,[^,]+,[^,]+,\s*([0-9.]+)\)/);
    return { bg, alpha: m ? Number(m[1]) : 1, shadow: getComputedStyle(hud).textShadow };
  });
  assert.ok(hudStyle.alpha > 0.25 && hudStyle.alpha < 0.6, `HUD-Deckkraft unerwartet: ${hudStyle.bg}`);
  assert.notEqual(hudStyle.shadow, 'none', 'HUD braucht Lesbarkeitsschatten');

  // 1b. Leiste sichtbar + enthält Insel-Umschalter, ERG-Knopf, Karte-Knopf
  await page.mouse.move(400, 300);
  await delay(200);
  const toolsVisibleNow = await page.evaluate(() => !document.querySelector('.s3d-tools')?.classList.contains('is-hidden'));
  assert.ok(toolsVisibleNow, 'Werkzeugleiste muss nach Mausbewegung sichtbar sein');
  assert.equal(await page.locator('.s3d-tools .s3d-island summary').count(), 1, 'Insel-Umschalter muss in der Werkzeugleiste liegen');
  assert.equal(await page.locator('.s3d-tools .s3d-erg-btn').count(), 1, 'ERG-Knopf muss in der Werkzeugleiste liegen');
  assert.equal(await page.locator('.s3d-tools button', { hasText: 'Karte' }).count(), 1, 'Karte-Knopf muss in der Werkzeugleiste liegen');

  // 1c. Minikarte sichtbar, rund, gezeichnet, keine Überlappungen
  const mapInfo = await page.evaluate(() => {
    const el = document.querySelector('.s3d-minimap');
    const cv = document.querySelector('.s3d-minimap-canvas');
    if (!el || !cv) return null;
    const st = getComputedStyle(el);
    const d = cv.getContext('2d').getImageData(Math.floor(cv.width / 2), Math.floor(cv.height / 2), 1, 1).data;
    return { radius: st.borderRadius, width: cv.width, height: cv.height, centerAlpha: d[3], hidden: el.classList.contains('hidden') };
  });
  assert.ok(mapInfo && !mapInfo.hidden && mapInfo.width > 50 && mapInfo.centerAlpha > 0, `Minikarte nicht aktiv/gezeichnet: ${JSON.stringify(mapInfo)}`);
  assert.equal(mapInfo.radius, '50%', 'Minikarte muss rund sein');

  const rMap = await rectOf(page, '.s3d-minimap');
  const rTools = await rectOf(page, '.s3d-tools');
  const rStop = await rectOf(page, '.stopbar');
  const rGhost = await rectOf(page, '.s3d-ghost-badge');
  const rRight = await rectOf(page, '.s3d-hud-right');
  const rStats = await rectOf(page, '.s3d-hud-stats');
  const rVitals = await rectOf(page, '.s3d-hud-vitals');
  const rBottom = await rectOf(page, '.s3d-hud-bottom');
  assert.ok(rStats, 'Desktop: Statistikzeile (.s3d-hud-stats) muss im laufenden Training sichtbar sein');
  const statsText = (await page.locator('.s3d-hud-stats-full').textContent()) || '';
  assert.match(statsText, /Hm ↑ \d+/, `Desktop: Höhenmeter fehlen in HUD-Zeile (${statsText})`);
  assert.match(statsText, /Ø \d+:\d{2} \(Segment \d+:\d{2}\)/, `Desktop: Ø-Pace (Segment) fehlt (${statsText})`);
  assert.doesNotMatch(statsText, /HF/, `Desktop: ohne HF-Gurt kein Ø HF anzeigen (${statsText})`);
  assert.ok(!overlaps(rStats, rVitals), 'Statistikzeile darf Vitals nicht überdecken');
  assert.ok(!overlaps(rStats, rBottom), 'Statistikzeile darf unteres HUD nicht überdecken');
  assert.ok(!overlaps(rStats, rTools), 'Statistikzeile darf Werkzeugleiste nicht überdecken');
  assert.ok(!overlaps(rStats, rGhost), 'Statistikzeile darf Geist-Feld nicht überdecken');
  assert.ok(!overlaps(rStats, rStop), 'Statistikzeile darf STOP-Leiste nicht überdecken');
  assert.ok(!overlaps(rMap, rTools), 'Minikarte darf Werkzeugleiste nicht überdecken');
  assert.ok(!overlaps(rMap, rStop), 'Minikarte darf STOP-Leiste nicht überdecken');
  assert.ok(!overlaps(rMap, rGhost), 'Minikarte darf Geist-Feld nicht überdecken');
  assert.ok(!overlaps(rMap, rRight), 'Minikarte darf rechtes HUD nicht überdecken');
  await assertStopUnobstructed(page, 'Desktop sichtbar');

  if (imgDir) {
    await fs.mkdir(imgDir, { recursive: true });
    await page.screenshot({ path: path.join(imgDir, '3d_leiste_desktop.png') });
  }

  // 1d. Insel-Umschalter aufgeklappt bedienbar und hält Leiste sichtbar
  // Screenshots und Rendering können länger als die Ausblendzeit dauern.
  // Eine echte Tasteneingabe weckt die Leiste; Hover hält sie beim Klicken offen.
  await page.keyboard.press('Shift');
  await page.locator('.s3d-tools .s3d-island summary').hover();
  await page.locator('.s3d-tools .s3d-island summary').click();
  await delay(200);
  const islandPanelBox = await rectOf(page, '.s3d-island-panel');
  const sceneBox = await rectOf(page, '.s3d-box');
  assert.ok(islandPanelBox && islandPanelBox.left >= sceneBox.left && islandPanelBox.right <= sceneBox.right,
    `Insel-Bedienfeld ragt aus Szene: ${JSON.stringify({ islandPanelBox, sceneBox })}`);
  await page.locator('.s3d-tools .s3d-island summary').click();
  await delay(100);

  // 1e. Ausblenden der Leiste nach 5 s ohne Bewegung (und Statusanzeigen nach 10 s grün)
  await page.mouse.move(10, 10);
  await delay(5100);
  await page.waitForFunction(() => {
    const t = document.querySelector('.s3d-tools');
    return t && t.classList.contains('is-hidden') && Number(getComputedStyle(t).opacity) === 0;
  }, null, { timeout: 2500 });
  const hiddenTools = await page.evaluate(() => {
    const t = document.querySelector('.s3d-tools');
    const st = getComputedStyle(t);
    return { cls: t.classList.contains('is-hidden'), opacity: Number(st.opacity), pe: st.pointerEvents };
  });
  assert.ok(hiddenTools.cls && hiddenTools.opacity === 0 && hiddenTools.pe === 'none',
    `Leiste nach >5 s nicht ausgeblendet: ${JSON.stringify(hiddenTools)}`);

  // Warten bis > 10,5 s nach Start (und > 5,5 s nach letzter Mausbewegung), damit grüne Statusbadges ausgeblendet sind
  const sinceStart = Date.now() - startedAt;
  if (sinceStart < 10500) await delay(10500 - sinceStart);
  await page.waitForFunction(() => {
    return ['.s3d-hud-link-pi', '.s3d-hud-link-band', '.s3d-hud-erg'].every((sel) => {
      const el = document.querySelector(sel);
      return el && el.classList.contains('is-faded') && Number(getComputedStyle(el).opacity) === 0;
    });
  }, null, { timeout: 3000 });
  const fadedBadges = await page.evaluate(() => {
    const get = (sel) => {
      const el = document.querySelector(sel);
      return el ? { text: el.textContent, state: el.dataset.state, faded: el.classList.contains('is-faded'), opacity: Number(getComputedStyle(el).opacity) } : null;
    };
    return { pi: get('.s3d-hud-link-pi'), band: get('.s3d-hud-link-band'), erg: get('.s3d-hud-erg') };
  });
  assert.ok(fadedBadges.pi?.faded && fadedBadges.band?.faded && fadedBadges.erg?.faded,
    `Grüne Statusanzeigen sollten ausgeblendet sein: ${JSON.stringify(fadedBadges)}`);
  await assertStopUnobstructed(page, 'Desktop ausgeblendet');

  if (imgDir) {
    await page.screenshot({ path: path.join(imgDir, '3d_leiste_ausgeblendet.png') });
  }

  // 1f. Mausbewegung blendet Leiste UND Statusanzeigen sofort wieder ein
  await page.mouse.move(500, 320);
  await delay(450);
  const woken = await page.evaluate(() => ({
    toolsHidden: document.querySelector('.s3d-tools').classList.contains('is-hidden'),
    piFaded: document.querySelector('.s3d-hud-link-pi').classList.contains('is-faded'),
    bandFaded: document.querySelector('.s3d-hud-link-band').classList.contains('is-faded'),
    ergFaded: document.querySelector('.s3d-hud-erg').classList.contains('is-faded'),
  }));
  assert.ok(!woken.toolsHidden && !woken.piFaded && !woken.bandFaded && !woken.ergFaded,
    `Mausbewegung hat Leiste/Status nicht eingeblendet: ${JSON.stringify(woken)}`);

  // 1g. ERG ausschalten (sofort) und einschalten (nur mit Rückfrage!)
  const ergBtn = page.locator('.s3d-tools .s3d-erg-btn');
  await page.keyboard.press('Shift');
  await ergBtn.hover();
  await ergBtn.click();
  await page.waitForFunction(() => document.querySelector('.s3d-tools .s3d-erg-btn')?.textContent === 'ERG: aus', null, { timeout: 5000 });
  let srv = await api('/api/training');
  assert.equal(srv.erg_enabled, false, 'ERG-Aus muss sofort am Server greifen');

  // Einschalten: darf NICHT sofort aktivieren, sondern muss Rückfrage zeigen
  await ergBtn.click();
  await page.waitForSelector('.s3d-erg-confirm:not(.hidden)');
  srv = await api('/api/training');
  assert.equal(srv.erg_enabled, false, 'ERG darf vor Bestätigung NICHT eingeschaltet werden!');
  const confirmText = await page.locator('.s3d-erg-confirm').textContent();
  assert.ok(confirmText.includes('Tempo wird auf') && confirmText.includes('Niemand ungesichert auf dem Band?'),
    `ERG-Rückfrage unvollständig: ${confirmText}`);
  const rConfirm = await rectOf(page, '.s3d-erg-confirm');
  assert.ok(!overlaps(rConfirm, rStop), 'ERG-Rückfrage darf STOP-Leiste nicht überdecken');
  await assertStopUnobstructed(page, 'ERG-Rückfrage');

  if (imgDir) {
    await page.screenshot({ path: path.join(imgDir, '3d_leiste_erg_rueckfrage.png') });
  }

  // Bestätigen schaltet ERG wieder ein
  await page.locator('.s3d-erg-confirm button', { hasText: 'ERG einschalten' }).click();
  await page.waitForFunction(() => document.querySelector('.s3d-tools .s3d-erg-btn')?.textContent === 'ERG: an', null, { timeout: 5000 });
  srv = await api('/api/training');
  assert.equal(srv.erg_enabled, true, 'ERG muss nach Bestätigung eingeschaltet sein');

  // 1h. Minikarte aus- und wieder einschalten + Persistenz in localStorage
  const mapBtn = page.locator('.s3d-tools button', { hasText: 'Karte' });
  await page.keyboard.press('Shift');
  await mapBtn.hover();
  await mapBtn.click();
  await delay(100);
  assert.equal(await page.evaluate(() => document.querySelector('.s3d-minimap').classList.contains('hidden')), true, 'Minikarte muss ausblendbar sein');
  assert.equal(await page.evaluate(() => localStorage.getItem('myrun3d.minimap')), '0');
  await mapBtn.click();
  await delay(100);
  assert.equal(await page.evaluate(() => document.querySelector('.s3d-minimap').classList.contains('hidden')), false, 'Minikarte muss wieder einblendbar sein');
  assert.equal(await page.evaluate(() => localStorage.getItem('myrun3d.minimap')), '1');

  // ------------------------------------------------------------------ 2. Tablet 1024x768
  await page.setViewportSize({ width: 1024, height: 768 });
  await delay(500);
  await page.mouse.move(400, 300);
  await delay(250);
  const rMapTab = await rectOf(page, '.s3d-minimap');
  const rToolsTab = await rectOf(page, '.s3d-tools');
  const rStopTab = await rectOf(page, '.stopbar');
  const rRightTab = await rectOf(page, '.s3d-hud-right');
  const rJuncTab = await rectOf(page, '.s3d-junc');
  assert.ok(rMapTab && !overlaps(rMapTab, rStopTab) && !overlaps(rMapTab, rRightTab) && !overlaps(rMapTab, rToolsTab) && !overlaps(rMapTab, rJuncTab),
    `Tablet-Überlappung: ${JSON.stringify({ rMapTab, rToolsTab, rStopTab, rRightTab, rJuncTab })}`);
  assert.ok(!overlaps(rToolsTab, rJuncTab), `Tablet-Leiste überdeckt Kreuzung: ${JSON.stringify({ rToolsTab, rJuncTab })}`);
  await assertStopUnobstructed(page, 'Tablet');
  await deskCtx.close();

  // ------------------------------------------------------------------ 3. Smartphone quer 844x390
  const phoneCtx = await browser.newContext({
    viewport: { width: 844, height: 390 },
    deviceScaleFactor: 2,
    hasTouch: true,
    isMobile: true,
    locale: 'de-DE',
  });
  await phoneCtx.addInitScript(() => {
    localStorage.setItem('myrun3d.phone_active', '1');
    localStorage.setItem('myrun3d.quality', 'niedrig');
    localStorage.setItem('myrun3d.camera', 'verfolger');
    localStorage.setItem('myrun3d.minimap', '1');
  });
  const phonePage = await phoneCtx.newPage();
  attachErrorWatch(phonePage);
  await phonePage.goto(`${base}/#/3d?debug=1`);
  await phonePage.waitForFunction(() => window.__ready && window.__s3d?.courseId === 'klaus_island', null, { timeout: 60000 });
  // Szene antippen, damit auch bei sichtbarer Werkzeugleiste alle Abstände geprüft werden
  await phonePage.mouse.click(422, 200);
  await delay(600);
  const rMapPh = await rectOf(phonePage, '.s3d-minimap');
  const rToolsPh = await rectOf(phonePage, '.s3d-tools');
  const rStopPh = await rectOf(phonePage, '.stopbar');
  const rGhostPh = await rectOf(phonePage, '.s3d-ghost-badge');
  const rLeftPh = await rectOf(phonePage, '.s3d-hud-left');
  const rRightPh = await rectOf(phonePage, '.s3d-hud-right');
  const rJuncPh = await rectOf(phonePage, '.s3d-junc');
  const rStatsPh = await rectOf(phonePage, '.s3d-hud-stats');
  assert.ok(rStatsPh && rStatsPh.height <= 26, `Smartphone quer: kompakte Statistikzeile erwartet (${JSON.stringify(rStatsPh)})`);
  const phStatsText = (await phonePage.locator('.s3d-hud-stats-compact').textContent()) || '';
  assert.match(phStatsText, /↑ \d+ m · Ø \d+:\d{2}/, `Smartphone quer: kompakter Text unerwartet (${phStatsText})`);
  assert.ok(!overlaps(rStatsPh, rToolsPh) && !overlaps(rStatsPh, rJuncPh) && !overlaps(rStatsPh, rGhostPh) && !overlaps(rStatsPh, rStopPh),
    `Smartphone-Statistikzeile überlappt: ${JSON.stringify({ rStatsPh, rToolsPh, rJuncPh, rGhostPh, rStopPh })}`);
  assert.ok(rMapPh && rMapPh.width <= 104, `Smartphone-Minikarte zu groß: ${JSON.stringify(rMapPh)}`);
  assert.ok(!overlaps(rMapPh, rStopPh) && !overlaps(rMapPh, rGhostPh) && !overlaps(rMapPh, rRightPh)
    && !overlaps(rMapPh, rToolsPh) && !overlaps(rMapPh, rJuncPh),
    `Smartphone-Minikarte-Überlappung: ${JSON.stringify({ rMapPh, rToolsPh, rStopPh, rGhostPh, rRightPh, rJuncPh })}`);
  assert.ok(!overlaps(rJuncPh, rToolsPh) && !overlaps(rJuncPh, rGhostPh) && !overlaps(rJuncPh, rLeftPh) && !overlaps(rJuncPh, rRightPh),
    `Smartphone-Kreuzungs-Überlappung: ${JSON.stringify({ rJuncPh, rToolsPh, rGhostPh, rLeftPh, rRightPh })}`);
  await assertStopUnobstructed(phonePage, 'Smartphone quer');

  if (imgDir) {
    await phonePage.screenshot({ path: path.join(imgDir, '3d_leiste_smartphone_quer.png') });
  }
  await phoneCtx.close();

  assert.deepEqual(errors, [], `Browserfehler aufgetreten: ${JSON.stringify(errors)}`);
  console.log('OK: Desktop, Tablet, Smartphone quer, Auto-Hide, Status, ERG-Rückfrage und Minikarte bestanden');
  await api('/api/stop', {});
} catch (e) {
  console.error(logs);
  throw e;
} finally {
  if (browser) await browser.close();
  sim.kill('SIGTERM');
  await delay(500);
  await fs.rm(data, { recursive: true, force: true });
}
