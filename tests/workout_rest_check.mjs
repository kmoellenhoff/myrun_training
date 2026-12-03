// Sichtprüfung für Workout-Schritte und Gesamt-Restdauer (3D Desktop, 3D Smartphone quer, Live, Distanz-Workout, Strecke ablaufen).
// Startet nur einen lokalen Simulator mit temporären synthetischen Testdaten.
// Aufruf: PLAYWRIGHT_CORE=... node tests/workout_rest_check.mjs [Zielverzeichnis-für-Screenshots]   (Umgebung: MYRUN_CLI, CHROMIUM)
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

async function resolveChromium() {
  if (process.env.CHROMIUM) return process.env.CHROMIUM;
  for (const candidate of ['/usr/bin/chromium', '/usr/bin/google-chrome']) {
    if (await fs.stat(candidate).then(() => true, () => false)) return candidate;
  }
  return undefined;
}

const exe = await resolveChromium();
const port = await new Promise((res) => {
  const srv = net.createServer().listen(0, '127.0.0.1', () => {
    const p = srv.address().port;
    srv.close(() => res(p));
  });
});
const data = await fs.mkdtemp(path.join(os.tmpdir(), 'myrun-workout-rest-'));
const config = path.join(data, 'config.toml');
await fs.writeFile(config, `[paths]\ndata_dir = ${JSON.stringify(path.join(data, 'data'))}\n`);
const sim = spawn(
  cli,
  ['--config', config, '--sim', '--time-scale', '1', 'serve', '--host', '127.0.0.1', '--port', String(port)],
  { cwd: root, env: { ...process.env, PYTHONPATH: path.join(root, 'src') }, stdio: ['ignore', 'ignore', 'pipe'] },
);
let logs = '';
sim.stderr.on('data', (chunk) => { logs += chunk; });
const base = `http://127.0.0.1:${port}`;

async function api(endpoint, body, method) {
  const init = body === undefined
    ? {}
    : { method: method || 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) };
  const r = await fetch(base + endpoint, init);
  const j = await r.json().catch(() => ({}));
  assert.ok(r.ok, `${endpoint}: ${r.status} ${JSON.stringify(j)}`);
  return j;
}

async function waitSnapshot(predicate, what, timeoutMs = 30000) {
  const deadline = Date.now() + timeoutMs;
  let last = null;
  while (Date.now() < deadline) {
    last = await api('/api/training');
    if (predicate(last)) return last;
    await delay(150);
  }
  throw new Error(`Timeout beim Warten auf ${what}: letzter Stand=${JSON.stringify({ state: last?.state, can_finish: last?.can_finish })}`);
}

async function stopAndFinish() {
  await api('/api/stop', {});
  await waitSnapshot((s) => s.state === 'paused' && s.can_finish === true, 'paused + can_finish');
  await api('/api/training/finish', { confirm: true });
  await waitSnapshot(
    (s) => (s.state === 'finished' || s.state === 'aborted')
      && (s.telemetry?.state === 'QSWaitForStartRC' || s.telemetry?.state === 'QSWaitForStart'),
    'finished/aborted + QSWaitForStart',
  );
}

function rectsOverlap(a, b) {
  return a.left < b.right && a.right > b.left && a.top < b.bottom && a.bottom > b.top;
}

function attachErrorCollector(page, errors, tag) {
  page.on('pageerror', (e) => errors.push(`[${tag}] pageerror: ${String(e)}`));
  page.on('console', (m) => {
    if (m.type() === 'error' && !m.location().url.endsWith('favicon.ico') && !/Wake Lock/.test(m.text())) {
      errors.push(`[${tag}] console.error: ${m.text()}`);
    }
  });
}

async function waitFor3dReady(page, { expectHud = false } = {}) {
  // Falls auf kleinen Viewports/Touch-Geräten die Smartphone-Aktivierungsseite erscheint, aktivieren.
  const activateBtn = page.locator('.s3d-msg button.primary');
  if (await activateBtn.isVisible().catch(() => false)) {
    await activateBtn.click();
  }
  await page.waitForFunction(() => window.__ready && window.__s3d?.courseId === 'klaus_island', null, { timeout: 60000 });
  if (expectHud) {
    await page.waitForSelector('.s3d-hud-interval:not([hidden])', { timeout: 30000 });
  }
}

async function checkHudNoStopOverlap(page, label) {
  const boxes = await page.evaluate(() => {
    const pick = (sel) => {
      const el = document.querySelector(sel);
      if (!el) return null;
      const r = el.getBoundingClientRect();
      return { left: r.left, right: r.right, top: r.top, bottom: r.bottom, width: r.width, height: r.height };
    };
    return {
      interval: pick('.s3d-hud-interval'),
      stopbar: pick('.stopbar'),
      stopBtn: pick('#stop'),
    };
  });
  assert.ok(boxes.interval && boxes.interval.height > 0, `${label}: .s3d-hud-interval hat keine Größe`);
  assert.ok(boxes.stopbar && boxes.stopbar.height > 0, `${label}: .stopbar fehlt`);
  assert.ok(
    !rectsOverlap(boxes.interval, boxes.stopbar) && boxes.interval.bottom <= boxes.stopbar.top + 0.5,
    `${label}: .s3d-hud-interval (${JSON.stringify(boxes.interval)}) überlappt .stopbar (${JSON.stringify(boxes.stopbar)})`,
  );
  if (boxes.stopBtn && boxes.stopBtn.height > 0) {
    assert.ok(
      !rectsOverlap(boxes.interval, boxes.stopBtn) && boxes.interval.bottom <= boxes.stopBtn.top + 0.5,
      `${label}: .s3d-hud-interval (${JSON.stringify(boxes.interval)}) überlappt #stop (${JSON.stringify(boxes.stopBtn)})`,
    );
  }
}

let browser;
const errors = [];

try {
  for (let i = 0; i < 100; i++) {
    if (await fetch(base + '/api/info').then((r) => r.ok, () => false)) break;
    await delay(100);
  }
  assert.ok(await fetch(base + '/api/info').then((r) => r.ok, () => false), 'Simulator-Server nicht erreichbar');

  if (shotDir) await fs.mkdir(shotDir, { recursive: true });

  // 1. Synthetische Testdaten anlegen (keine persönlichen Daten)
  await api('/api/users', { id: 'rest-demo', name: 'Läufer Demo', ref_paces: { '10k': '6:00' } });

  await api('/api/workouts', {
    format: 'myrun_training.workout',
    version: 1,
    id: 'gemischt-intervalle',
    name: 'Intervall-Mix Demo',
    description: 'Synthetisches gemischtes Workout mit Wiederholungsblock.',
    author: '',
    tags: ['simulator'],
    source: 'editor',
    blocks: [
      {
        type: 'segment',
        label: 'Einlaufen',
        duration_s: 120,
        speed_mode: 'absolute',
        speed_kmh_start: 8,
        speed_kmh_end: 8,
        incline_pct_start: 0.5,
        incline_pct_end: 0.5,
        reference: '10k',
        messages: [],
      },
      {
        type: 'repeat',
        count: 2,
        segments: [
          {
            type: 'segment',
            label: 'Schnell',
            distance_m: 400,
            speed_mode: 'absolute',
            speed_kmh_start: 12,
            speed_kmh_end: 12,
            incline_pct_start: 1.5,
            incline_pct_end: 1.5,
            reference: '10k',
            messages: [],
          },
          {
            type: 'segment',
            label: 'Trab',
            duration_s: 90,
            speed_mode: 'absolute',
            speed_kmh_start: 7,
            speed_kmh_end: 7,
            incline_pct_start: 0,
            incline_pct_end: 0,
            reference: '10k',
            messages: [],
          },
        ],
      },
      {
        type: 'segment',
        label: 'Auslaufen',
        duration_s: 180,
        speed_mode: 'absolute',
        speed_kmh_start: 6,
        speed_kmh_end: 6,
        incline_pct_start: 0,
        incline_pct_end: 0,
        reference: '10k',
        messages: [],
      },
    ],
  });

  await api('/api/workouts', {
    format: 'myrun_training.workout',
    version: 1,
    id: 'distanz-demo',
    name: 'Reine Distanz Demo',
    description: 'Synthetisches reines Distanz-Workout (4,3 km).',
    author: '',
    tags: ['simulator'],
    source: 'editor',
    blocks: [
      {
        type: 'segment',
        label: 'Block 1',
        distance_m: 1500,
        speed_mode: 'absolute',
        speed_kmh_start: 10,
        speed_kmh_end: 10,
        incline_pct_start: 0,
        incline_pct_end: 0,
        reference: '10k',
        messages: [],
      },
      {
        type: 'segment',
        label: 'Block 2',
        distance_m: 2800,
        speed_mode: 'absolute',
        speed_kmh_start: 11,
        speed_kmh_end: 11,
        incline_pct_start: 1,
        incline_pct_end: 1,
        reference: '10k',
        messages: [],
      },
    ],
  });

  // Gemischtes Workout laden & starten
  const loadedMixed = await api('/api/training/load', {
    user: 'rest-demo',
    workout: 'gemischt-intervalle',
    course3d: { kind: 'island_fixed' },
  });
  assert.equal(loadedMixed.snapshot.scene3d.course_id, 'klaus_island');

  browser = await chromium.launch({
    executablePath: exe,
    args: ['--no-sandbox', '--disable-dev-shm-usage', '--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader'],
  });

  // ------------------------------------------------------------------ 1) 3D Desktop (1280×720)
  const ctxDesktop = await browser.newContext({ viewport: { width: 1280, height: 720 }, deviceScaleFactor: 1, locale: 'de-DE' });
  await ctxDesktop.addInitScript(() => {
    localStorage.setItem('myrun3d.quality', 'niedrig');
    localStorage.setItem('myrun3d.camera', 'verfolger');
  });
  const pageDesktop = await ctxDesktop.newPage();
  attachErrorCollector(pageDesktop, errors, '3d-desktop');

  await pageDesktop.goto(`${base}/#/3d?debug=1`);
  await waitFor3dReady(pageDesktop);
  await api('/api/training/start', { confirm: true, load_id: loadedMixed.snapshot.load_id });
  await waitSnapshot((s) => s.state === 'running', 'mixed running');
  await pageDesktop.waitForSelector('.s3d-hud-interval:not([hidden])', { timeout: 30000 });
  await pageDesktop.waitForFunction(() => {
    const d = window.__s3d?.debug();
    const totalRem = document.querySelector('.s3d-hud-total-rem');
    return d?.moving && totalRem && !totalRem.hidden && totalRem.textContent.includes('Gesamt noch ca.');
  }, null, { timeout: 60000 });
  await delay(600);

  const desktopHud = await pageDesktop.evaluate(() => {
    const isVisible = (el) => {
      if (!el) return false;
      const st = getComputedStyle(el);
      const r = el.getBoundingClientRect();
      return !el.hidden && st.display !== 'none' && st.visibility !== 'hidden' && r.width > 0 && r.height > 0;
    };
    const totalEl = document.querySelector('.s3d-hud-total-rem');
    const stepNameEl = document.querySelector('.s3d-hud-step-name');
    const remEl = document.querySelector('.s3d-hud-remaining');
    const items = [...document.querySelectorAll('.s3d-hud-upcoming .s3d-hud-upcoming-item')].map((el) => ({
      visible: isVisible(el),
      name: el.querySelector('.s3d-hud-upcoming-name')?.textContent?.trim() || '',
      meta: el.querySelector('.s3d-hud-upcoming-meta')?.textContent?.trim() || '',
    }));
    return {
      totalVisible: isVisible(totalEl),
      totalText: totalEl?.textContent?.trim() || '',
      stepName: stepNameEl?.textContent?.trim() || '',
      remaining: remEl?.textContent?.trim() || '',
      items,
    };
  });
  console.log('3d-desktop', JSON.stringify(desktopHud));
  assert.ok(desktopHud.totalVisible, '3D Desktop: .s3d-hud-total-rem muss sichtbar sein');
  assert.ok(desktopHud.totalText.includes('Gesamt noch ca.'), `3D Desktop: unerwartete Gesamt-Restdauer: ${desktopHud.totalText}`);
  assert.ok(desktopHud.stepName.includes('Einlaufen'), `3D Desktop: unerwarteter Schrittname: ${desktopHud.stepName}`);
  assert.ok(desktopHud.remaining.includes('noch'), `3D Desktop: unerwartete Schritt-Restzeit: ${desktopHud.remaining}`);
  const visibleDesktopItems = desktopHud.items.filter((i) => i.visible);
  assert.equal(visibleDesktopItems.length, 3, `3D Desktop: genau 3 sichtbare Folgeschritte erwartet, erhalten: ${visibleDesktopItems.length}`);
  assert.equal(visibleDesktopItems[0].name, 'Schnell (1/2)');
  assert.ok(visibleDesktopItems[0].meta.includes('400 m') && visibleDesktopItems[0].meta.includes('5:00') && visibleDesktopItems[0].meta.includes('1,5 %'),
    `3D Desktop: unerwartete Meta[0]: ${visibleDesktopItems[0].meta}`);
  assert.equal(visibleDesktopItems[1].name, 'Trab (1/2)');
  assert.ok(visibleDesktopItems[1].meta.includes('01:30') && visibleDesktopItems[1].meta.includes('8:34') && visibleDesktopItems[1].meta.includes('0,0 %'),
    `3D Desktop: unerwartete Meta[1]: ${visibleDesktopItems[1].meta}`);
  assert.equal(visibleDesktopItems[2].name, 'Schnell (2/2)');
  assert.ok(visibleDesktopItems[2].meta.includes('400 m') && visibleDesktopItems[2].meta.includes('5:00') && visibleDesktopItems[2].meta.includes('1,5 %'),
    `3D Desktop: unerwartete Meta[2]: ${visibleDesktopItems[2].meta}`);
  await checkHudNoStopOverlap(pageDesktop, '3D Desktop');

  if (shotDir) {
    const p = path.join(shotDir, 'workout_rest_3d_desktop.png');
    await pageDesktop.screenshot({ path: p });
    console.log('Screenshot', p);
  }
  await ctxDesktop.close();

  // ------------------------------------------------------------------ 2) 3D Smartphone quer (844×390)
  const ctxPhone = await browser.newContext({ viewport: { width: 844, height: 390 }, deviceScaleFactor: 1, locale: 'de-DE' });
  await ctxPhone.addInitScript(() => {
    localStorage.setItem('myrun3d.quality', 'niedrig');
    localStorage.setItem('myrun3d.camera', 'verfolger');
    localStorage.setItem('myrun3d.phone_active', '1');
  });
  const pagePhone = await ctxPhone.newPage();
  attachErrorCollector(pagePhone, errors, '3d-phone');

  await pagePhone.goto(`${base}/#/3d?debug=1`);
  await waitFor3dReady(pagePhone, { expectHud: true });
  await pagePhone.waitForFunction(() => {
    const totalRem = document.querySelector('.s3d-hud-total-rem');
    return totalRem && !totalRem.hidden && totalRem.textContent.includes('Gesamt noch ca.');
  }, null, { timeout: 30000 });
  await delay(600);

  const phoneHud = await pagePhone.evaluate(() => {
    const isVisible = (el) => {
      if (!el) return false;
      const st = getComputedStyle(el);
      const r = el.getBoundingClientRect();
      return !el.hidden && st.display !== 'none' && st.visibility !== 'hidden' && r.width > 0 && r.height > 0;
    };
    const totalEl = document.querySelector('.s3d-hud-total-rem');
    const items = [...document.querySelectorAll('.s3d-hud-upcoming .s3d-hud-upcoming-item')].map((el) => ({
      visible: isVisible(el),
      display: getComputedStyle(el).display,
      name: el.querySelector('.s3d-hud-upcoming-name')?.textContent?.trim() || '',
    }));
    return {
      totalVisible: isVisible(totalEl),
      totalText: totalEl?.textContent?.trim() || '',
      items,
    };
  });
  console.log('3d-phone', JSON.stringify(phoneHud));
  assert.ok(phoneHud.totalVisible, '3D Phone: .s3d-hud-total-rem muss sichtbar sein');
  assert.ok(phoneHud.totalText.includes('Gesamt noch ca.'), `3D Phone: unerwartete Gesamt-Restdauer: ${phoneHud.totalText}`);
  assert.equal(phoneHud.items.length, 3, '3D Phone: 3 Einträge im DOM erwartet');
  assert.equal(phoneHud.items.filter((i) => i.visible).length, 1, `3D Phone: genau 1 sichtbarer Folgeschritt erwartet: ${JSON.stringify(phoneHud.items)}`);
  assert.equal(phoneHud.items[1].display, 'none', '3D Phone: 2. Folgeschritt muss per Media-Query display: none sein');
  assert.equal(phoneHud.items[2].display, 'none', '3D Phone: 3. Folgeschritt muss per Media-Query display: none sein');
  await checkHudNoStopOverlap(pagePhone, '3D Phone');

  if (shotDir) {
    const p = path.join(shotDir, 'workout_rest_3d_phone.png');
    await pagePhone.screenshot({ path: p });
    console.log('Screenshot', p);
  }
  await ctxPhone.close();

  // ------------------------------------------------------------------ 3) Live-Seite (1280×800)
  const ctxLive = await browser.newContext({ viewport: { width: 1280, height: 800 }, deviceScaleFactor: 1, locale: 'de-DE' });
  const pageLive = await ctxLive.newPage();
  attachErrorCollector(pageLive, errors, 'live');

  await pageLive.goto(`${base}/#/live`);
  await pageLive.waitForFunction(() => {
    const cur = document.querySelector('.stepbox .cur');
    const wr = document.querySelector('.stepbox .workout-rem');
    return cur && cur.textContent.includes('Jetzt: Einlaufen') && wr && !wr.classList.contains('hidden');
  }, null, { timeout: 30000 });
  await delay(400);

  const liveMixed = await pageLive.evaluate(() => {
    const isVisible = (el) => {
      if (!el) return false;
      const st = getComputedStyle(el);
      const r = el.getBoundingClientRect();
      return !el.classList.contains('hidden') && !el.hidden && st.display !== 'none' && st.visibility !== 'hidden' && r.width > 0 && r.height > 0;
    };
    const curEl = document.querySelector('.stepbox .cur');
    const stepremEl = document.querySelector('.stepbox .steprem');
    const workoutRemEl = document.querySelector('.stepbox .workout-rem');
    const items = [...document.querySelectorAll('.steplist .stepitem')].map((el) => ({
      visible: isVisible(el),
      name: el.querySelector('.stepitem-name')?.textContent?.trim() || '',
      meta: el.querySelector('.stepitem-meta')?.textContent?.trim() || '',
    }));
    return {
      cur: curEl?.textContent?.trim() || '',
      stepremVisible: isVisible(stepremEl),
      steprem: stepremEl?.textContent?.trim() || '',
      workoutRemVisible: isVisible(workoutRemEl),
      workoutRem: workoutRemEl?.textContent?.trim() || '',
      items,
      scrollWidth: document.documentElement.scrollWidth,
      innerWidth: window.innerWidth,
    };
  });
  console.log('live-mixed', JSON.stringify(liveMixed));
  assert.ok(liveMixed.cur.includes('Jetzt: Einlaufen'), `Live: unerwarteter aktueller Schritt: ${liveMixed.cur}`);
  assert.ok(liveMixed.stepremVisible && liveMixed.steprem.includes('noch'), `Live: unerwartete Schritt-Restzeit: ${liveMixed.steprem}`);
  assert.ok(liveMixed.workoutRemVisible && liveMixed.workoutRem.includes('Workout gesamt: noch ca.'),
    `Live: unerwartete Gesamt-Restdauer: ${liveMixed.workoutRem}`);
  assert.equal(liveMixed.items.filter((i) => i.visible).length, 3, `Live: genau 3 sichtbare Folgeschritte erwartet`);
  assert.equal(liveMixed.items[0].name, 'Schnell (1/2)');
  assert.equal(liveMixed.items[1].name, 'Trab (1/2)');
  assert.equal(liveMixed.items[2].name, 'Schnell (2/2)');
  for (const item of liveMixed.items) {
    assert.ok(item.meta.includes('km/h') && item.meta.includes(':') && item.meta.includes('%'),
      `Live: Meta-Zeile unvollständig für ${item.name}: ${item.meta}`);
  }
  assert.ok(liveMixed.scrollWidth <= liveMixed.innerWidth,
    `Live: horizontales Überlaufen (${liveMixed.scrollWidth} > ${liveMixed.innerWidth})`);

  if (shotDir) {
    const p = path.join(shotDir, 'workout_rest_live.png');
    await pageLive.screenshot({ path: p });
    console.log('Screenshot', p);
  }

  // ------------------------------------------------------------------ 4) Reines Distanz-Workout (4,3 km, ohne „ca.“)
  // Vor dem Beenden kurz von #/live wegnavigieren, damit der Abbruch-Bildschirm keinen
  // unkonfigurierten Garmin-Kalender abruft (503 im Simulator ohne Garmin-Konto).
  await pageLive.goto('about:blank');
  await stopAndFinish();
  const loadedDist = await api('/api/training/load', {
    user: 'rest-demo',
    workout: 'distanz-demo',
    course3d: { kind: 'island_fixed' },
  });
  await api('/api/training/start', { confirm: true, load_id: loadedDist.snapshot.load_id });
  await waitSnapshot((s) => s.state === 'running', 'distance running');

  await pageLive.goto(`${base}/#/live`);
  await pageLive.waitForFunction(() => {
    const cur = document.querySelector('.stepbox .cur');
    const wr = document.querySelector('.stepbox .workout-rem');
    return cur && cur.textContent.includes('Block 1') && wr && !wr.classList.contains('hidden') && wr.textContent.includes('km');
  }, null, { timeout: 30000 });

  const distText = (await pageLive.locator('.stepbox .workout-rem').textContent())?.trim() || '';
  console.log('live-distance', distText);
  assert.ok(distText.includes('Workout gesamt: noch 4,3 km'), `Distanz-Workout: unerwarteter Text: ${distText}`);
  assert.ok(!distText.includes('ca.'), `Distanz-Workout darf kein „ca.“ enthalten: ${distText}`);

  // ------------------------------------------------------------------ 5) course_walk („Strecke ablaufen“) Gegenprüfung
  await pageLive.goto('about:blank');
  await stopAndFinish();
  const loadedWalk = await api('/api/training/load_course', {
    user: 'rest-demo',
    course3d: { kind: 'island_terrain', island: 'klaus_island', route_id: 'kuestenrunde', terrain_strength_pct: 100 },
  });
  await api('/api/training/start', { confirm: true, load_id: loadedWalk.snapshot.load_id });
  await waitSnapshot((s) => s.state === 'running' && !!s.course_walk, 'course_walk running');

  // Gegenprüfung auf #/live
  await pageLive.goto(`${base}/#/live`);
  await pageLive.waitForFunction(() => {
    const cur = document.querySelector('.stepbox .cur');
    // mit gewählter Route zeigt die Schrittbox seit dem Routenrest „Route: <Name>“ statt „Strecke ablaufen“
    return cur && /Strecke ablaufen|Route:/.test(cur.textContent);
  }, null, { timeout: 30000 });

  const liveWalk = await pageLive.evaluate(() => {
    const isVisible = (el) => {
      if (!el) return false;
      const st = getComputedStyle(el);
      const r = el.getBoundingClientRect();
      return !el.classList.contains('hidden') && !el.hidden && st.display !== 'none' && st.visibility !== 'hidden' && r.width > 0 && r.height > 0;
    };
    return {
      cur: document.querySelector('.stepbox .cur')?.textContent?.trim() || '',
      // mit Route zeigt .workout-rem die Routenzeile; eine Workout-Restdauer darf nicht erscheinen
      workoutRemVisible: isVisible(document.querySelector('.stepbox .workout-rem'))
        && /Workout gesamt/.test(document.querySelector('.stepbox .workout-rem')?.textContent || ''),
      steplistVisible: isVisible(document.querySelector('.steplist')),
    };
  });
  console.log('live-course-walk', JSON.stringify(liveWalk));
  assert.equal(liveWalk.workoutRemVisible, false, 'Live course_walk: .workout-rem muss verborgen sein');
  assert.equal(liveWalk.steplistVisible, false, 'Live course_walk: .steplist muss verborgen sein');
  await ctxLive.close();

  // Gegenprüfung auf #/3d
  const ctxWalk3d = await browser.newContext({ viewport: { width: 1280, height: 720 }, deviceScaleFactor: 1, locale: 'de-DE' });
  await ctxWalk3d.addInitScript(() => {
    localStorage.setItem('myrun3d.quality', 'niedrig');
    localStorage.setItem('myrun3d.camera', 'verfolger');
  });
  const pageWalk3d = await ctxWalk3d.newPage();
  attachErrorCollector(pageWalk3d, errors, '3d-course-walk');

  await pageWalk3d.goto(`${base}/#/3d?debug=1`);
  await waitFor3dReady(pageWalk3d, { expectHud: true });
  await pageWalk3d.waitForFunction(() => {
    const lbl = document.querySelector('.s3d-hud-interval-head .s3d-hud-label');
    return lbl && lbl.textContent.includes('Strecke ablaufen');
  }, null, { timeout: 30000 });

  const hudWalk = await pageWalk3d.evaluate(() => {
    const isVisible = (el) => {
      if (!el) return false;
      const st = getComputedStyle(el);
      const r = el.getBoundingClientRect();
      return !el.hidden && st.display !== 'none' && st.visibility !== 'hidden' && r.width > 0 && r.height > 0;
    };
    return {
      label: document.querySelector('.s3d-hud-interval-head .s3d-hud-label')?.textContent?.trim() || '',
      totalRemVisible: isVisible(document.querySelector('.s3d-hud-total-rem')),
      upcomingVisible: isVisible(document.querySelector('.s3d-hud-upcoming')),
    };
  });
  console.log('3d-course-walk', JSON.stringify(hudWalk));
  assert.equal(hudWalk.totalRemVisible, false, '3D course_walk: .s3d-hud-total-rem muss verborgen sein');
  assert.equal(hudWalk.upcomingVisible, false, '3D course_walk: .s3d-hud-upcoming muss verborgen sein');
  await ctxWalk3d.close();

  await api('/api/stop', {});
  assert.deepEqual(errors, [], `Konsolen-/Seitenfehler aufgetreten: ${JSON.stringify(errors)}`);
  console.log('OK');
} catch (e) {
  console.error(logs);
  throw e;
} finally {
  if (browser) await browser.close();
  sim.kill('SIGTERM');
  await delay(500);
  await fs.rm(data, { recursive: true, force: true });
}
