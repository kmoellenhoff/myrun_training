// Sichtprüfung des Countdowns am Segmentende (Live-Seite und 3D-Ansicht) mit Simulator und Chromium (Playwright):
// Zeitschritt (letzte 10 s) und Distanzschritt (Restmeter bei ≤ 10 s Restzeit), Laufen und Rad, Desktop und
// Smartphone quer (844×390, 740×360). Prüft: Countdown sichtbar, pointer-events: none, STOP-Knopf und +/− bleiben
// bedienbar (Hit-Test), ein Alarm-Banner liegt über dem Countdown, nach Pause/ohne Schritte kein Countdown.
// Startet nur einen lokalen Simulator mit temporären synthetischen Daten.
// Aufruf: NODE_PATH=$(npm root -g) CHROMIUM=... MYRUN_CLI=... node tests/countdown_check.mjs [Zielverzeichnis-für-Screenshots]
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
const data = await fs.mkdtemp(path.join(os.tmpdir(), 'myrun-countdown-'));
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
async function waitSnapshot(predicate, what, timeoutMs = 60000) {
  const deadline = Date.now() + timeoutMs;
  let last = null;
  while (Date.now() < deadline) {
    last = await api('/api/training');
    if (predicate(last)) return last;
    await delay(150);
  }
  throw new Error(`Timeout beim Warten auf ${what}: Stand=${JSON.stringify({ state: last?.state, step: last?.step_index, cur: last?.current_step && { s: last.current_step.remaining_s, m: last.current_step.remaining_m }, t: last?.telemetry?.speed_meas_kmh })}`);
}
const rectOf = (p, selector) => p.evaluate((sel) => {
  const el = document.querySelector(sel);
  if (!el) return null;
  const st = getComputedStyle(el);
  if (st.display === 'none' || st.visibility === 'hidden' || el.hidden) return null;
  const r = el.getBoundingClientRect();
  return r.width && r.height ? { left: r.left, top: r.top, right: r.right, bottom: r.bottom } : null;
}, selector);
async function stopAndFinish(sport = 'run') {
  await api('/api/stop', {});
  await waitSnapshot((s) => s.state === 'paused' && s.can_finish === true, 'paused + can_finish');
  await api('/api/training/finish', { confirm: true });
  await waitSnapshot((s) => (s.state === 'finished' || s.state === 'aborted')
    && (sport === 'bike' || s.telemetry?.state === 'QSWaitForStartRC' || s.telemetry?.state === 'QSWaitForStart'), 'finished/aborted');
}
async function shot(p, name) { if (shotDir) await p.screenshot({ path: path.join(shotDir, name), fullPage: false }); }
const ready3d = (p) => p.waitForFunction(() => window.__ready === true && Boolean(document.querySelector('.s3d-hud')), null, { timeout: 90000 });
const assertJuncShots = [];
const errors = [];
const watch = (p, tag) => {
  p.on('pageerror', (e) => errors.push(`[${tag}] ${String(e)}`));
  p.on('console', (m) => {
    if (m.type() === 'error' && !/favicon|Wake Lock|\/api\/calendar|\/api\/garmin/.test(m.location().url + m.text())) errors.push(`[${tag}] ${m.text()}`);
  });
};
const cdState = (p) => p.evaluate(() => {
  const el = document.querySelector('[data-seg-countdown]');
  if (!el) return null;
  const n = el.querySelector('.seg-cd-num') || document.querySelector('.seg-cd-num');
  const st = getComputedStyle(n);
  const r = n.getBoundingClientRect();
  const visible = !n.hidden && !n.closest('[hidden]') && r.width > 0 && r.height > 0 && st.display !== 'none' && n.textContent !== '';
  const hosted = Boolean(n.closest('.s3d-junc'));      // Kreuzungsauswahl sichtbar → Zahl in deren Titelzeile
  return { visible, hosted, kind: el.dataset.kind || '', text: n.textContent, pe: st.pointerEvents, fontSize: parseFloat(st.fontSize),
    rect: { left: r.left, top: r.top, right: r.right, bottom: r.bottom }, vw: innerWidth, vh: innerHeight };
});
// Hit-Test: die Elemente (STOP, +/−) müssen an ihrem Mittelpunkt selbst getroffen werden, nicht der Countdown.
const hitOk = (p, selector, strict = true) => p.evaluate(([sel, strictHit]) => {
  const el = document.querySelector(sel);
  if (!el) return null;
  const r = el.getBoundingClientRect();
  if (!r.width || !r.height) return null;
  const hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
  if (hit && hit.closest('[data-seg-countdown]')) return false;
  if (!strictHit) return r.top + r.height / 2 >= innerHeight || r.top < 0 ? null : true;      // +/− kann auf der Live-Seite unter der Falz liegen
  return Boolean(hit && (hit === el || el.contains(hit)));
}, [selector, strict]);
// Kreuzungsauswahl (Abzweig-Panel) nachbilden und prüfen: Countdown sichtbar, nicht von Panel/Knöpfen/+−/HUD-Kacheln überdeckt,
// Knöpfe bleiben klickbar. (Das echte Panel erscheint nur kurz vor einer Weggabel; hier mit denselben Klassen eingeblendet.)
async function assertCountdownWithJunction(p, label, compact) {
  await p.evaluate(() => {
    const box = document.querySelector('.s3d-box');
    if (Array.from(document.querySelectorAll('.s3d-junc')).some((e) => !e.hidden)) return;      // echte Kreuzungsauswahl ist gerade sichtbar
    const j = document.createElement('div');
    j.className = 's3d-junc'; j.id = 'cd-junc-probe'; j.dataset.clicked = '0';
    j.innerHTML = '<div class="s3d-junc-title">Weggabel Test – in 60 m</div><div class="s3d-junc-options">'
      + '<button type="button" class="s3d-junc-btn"><span class="s3d-junc-name">Links</span><span class="s3d-junc-len">links · 200 m</span></button>'
      + '<button type="button" class="s3d-junc-btn"><span class="s3d-junc-name">Geradeaus</span><span class="s3d-junc-len">geradeaus · 150 m</span></button></div>';
    for (const b of j.querySelectorAll('button')) b.addEventListener('click', () => { j.dataset.clicked = String(Number(j.dataset.clicked) + 1); });
    box.append(j);
  });
  try {
    if (compact) await p.waitForFunction(() => document.querySelector('.s3d-junc .seg-cd-num') !== null, null, { timeout: 4000 });
    else await p.waitForFunction(() => document.querySelector('.seg-cd-num.seg-cd-above') !== null, null, { timeout: 4000 });
    const r = await p.evaluate(() => {
      const rc = (b) => ({ left: b.left, top: b.top, right: b.right, bottom: b.bottom, w: b.width, h: b.height });
      const num = document.querySelector('.seg-cd-num');
      const c = rc(num.getBoundingClientRect());
      const vis = (el) => { const st = getComputedStyle(el); return !el.closest('[hidden]') && st.display !== 'none' && st.visibility !== 'hidden' && Number(st.opacity) > 0.05 && el.getBoundingClientRect().width > 0; };
      const others = [];
      const add = (name, rect) => others.push({ cls: name, ...rc(rect) });
      for (const el of document.querySelectorAll('.s3d-junc button, .s3d-box .pm-plus, .s3d-box .pm-minus, .s3d-box .pm-val, .s3d-hud .s3d-hud-panel, .s3d-hud .s3d-hud-badge, .s3d-tools, .s3d-minimap, .stopbar')) {
        if (!vis(el)) continue;
        add(String(el.className).slice(0, 40), el.getBoundingClientRect());
      }
      for (const t of document.querySelectorAll('.s3d-junc-title')) {      // Titeltext der Weggabel (Textbereich, nicht die ganze Zeile)
        const range = document.createRange(); range.selectNodeContents(t);
        add('junc-title-text', range.getBoundingClientRect());
      }
      const jr = Array.from(document.querySelectorAll('.s3d-junc')).filter(vis).map((e) => rc(e.getBoundingClientRect()))[0] || null;
      return { c, jr, others, text: num.textContent, fs: parseFloat(getComputedStyle(num).fontSize), inProbe: Boolean(num.closest('.s3d-junc')),
        pe: getComputedStyle(num).pointerEvents, shown: vis(num) };
    });
    assert.ok(r.shown && r.c.w > 0 && r.c.h > 0 && r.text, `${label}: Countdown mit Abzweig-Panel nicht sichtbar`);
    assert.equal(r.pe, 'none', `${label}: pointer-events muss none sein`);
    if (compact) {
      assert.ok(r.inProbe, `${label}: Zahl liegt nicht im Panel der Kreuzungsauswahl`);
      assert.ok(r.fs >= 16, `${label}: Schrift mit Abzweig-Panel zu klein (${r.fs})`);
    } else {
      assert.ok(!r.inProbe, `${label}: Zahl darf nicht im Panel liegen`);
      assert.ok(r.fs >= 60, `${label}: Zahl über dem Panel zu klein (${r.fs})`);
      assert.ok(r.jr, `${label}: Panel nicht gefunden`);
      assert.ok(r.c.bottom <= r.jr.top, `${label}: Zahl nicht oberhalb des Panels (${JSON.stringify(r.c)} / ${JSON.stringify(r.jr)})`);
      assert.ok(r.jr.top - r.c.bottom < 30, `${label}: Zahl zu weit vom Panel entfernt`);
      assert.ok(Math.abs((r.c.left + r.c.right) / 2 - (r.jr.left + r.jr.right) / 2) < 6, `${label}: Zahl nicht mittig über dem Panel`);
      assert.ok(r.c.top >= 0, `${label}: Zahl ragt oben heraus`);
    }
    const ov = (a, b) => a.left < b.right - 1 && a.right > b.left + 1 && a.top < b.bottom - 1 && a.bottom > b.top + 1;
    for (const o of r.others) assert.ok(!ov(r.c, o), `${label}: Countdown überdeckt/überlappt ${o.cls} (${JSON.stringify(o)} / ${JSON.stringify(r.c)})`);
    // Knöpfe klickbar (Hit-Test am Mittelpunkt + echter Klick)
    const hits = await p.evaluate(() => Array.from(document.querySelectorAll('.s3d-junc:not([hidden]) .s3d-junc-btn')).map((b) => {
      const r = b.getBoundingClientRect();
      const hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
      return Boolean(hit && b.contains(hit));
    }));
    assert.ok(hits.length >= 2 && hits.every(Boolean), `${label}: Abzweig-Knöpfe nicht erreichbar ${JSON.stringify(hits)}`);
    if (await p.locator('#cd-junc-probe').count()) {      // Klick nur auf das Test-Panel (ein echter Klick würde die Route wählen)
      await p.locator('#cd-junc-probe .s3d-junc-btn').first().click({ timeout: 3000 });
      assert.equal(await p.locator('#cd-junc-probe').getAttribute('data-clicked'), '1', `${label}: Klick auf Abzweig-Knopf kam nicht an`);
    }
    await shot(p, `countdown_${label.replace(/[^a-z0-9]+/gi, '_')}_abzweig.png`);
    assertJuncShots.push(label);
  } finally {
    await p.evaluate(() => document.getElementById('cd-junc-probe')?.remove());
  }
}
// Alarm-Banner einblenden: muss auch im Bereich der Bildschirmmitte über dem Countdown liegen.
async function assertAlarmOnTop(p, label) {
  const ok = await p.evaluate(() => {
    const box = document.getElementById('banners');
    const b = document.createElement('div');
    b.className = 'banner critical';
    b.id = 'cd-probe';
    b.style.minHeight = `${Math.round(innerHeight * 0.9)}px`;
    b.textContent = 'ALARM-Test';
    box.append(b);
    const r = b.getBoundingClientRect();
    const hit = document.elementFromPoint(innerWidth / 2, Math.min(innerHeight / 2, r.bottom - 2));
    const res = Boolean(hit && (hit === b || b.contains(hit)));
    b.remove();
    return res;
  });
  assert.ok(ok, `${label}: Alarm-Banner liegt nicht über dem Countdown`);
}
async function checkCountdown(p, tag, { kind, live, label }) {
  const sel = kind === 'time' ? '[data-kind="time"]' : '[data-kind="distance"]';
  await p.waitForSelector(`[data-seg-countdown]${sel} .seg-cd-num:not([hidden]), .s3d-junc .seg-cd-num:not([hidden])`, { state: 'attached', timeout: 60000 });
  await p.waitForFunction(() => { const n = document.querySelector('.seg-cd-num'); return n && n.textContent && n.getBoundingClientRect().width > 0; }, null, { timeout: 5000 });
  const c = await cdState(p);
  assert.ok(c.visible, `${label}: nicht sichtbar`);
  assert.equal(c.pe, 'none', `${label}: pointer-events muss none sein`);
  if (kind === 'time') assert.match(c.text, /^(10|[1-9])$/, `${label}: Text ${c.text}`);
  else assert.match(c.text, /^\d+ m$/, `${label}: Text ${c.text}`);
  assert.ok(c.fontSize >= (c.hosted ? 16 : 48), `${label}: Schrift zu klein (${c.fontSize})`);
  assert.ok(c.rect.left >= 0 && c.rect.right <= c.vw, `${label}: Countdown ragt seitlich heraus ${JSON.stringify(c.rect)}`);
  const cx = (c.rect.left + c.rect.right) / 2;
  if (!c.hosted) assert.ok(Math.abs(cx - c.vw / 2) < 4, `${label}: nicht mittig (${cx} / ${c.vw})`);
  assert.equal(await hitOk(p, '#stop'), true, `${label}: STOP-Knopf verdeckt`);
  for (const s of ['.s3d-box .pm-plus', '.s3d-box .pm-minus', '.pm-live .pm-plus', '.pm-live .pm-minus']) {
    const r = await hitOk(p, s, false);
    if (r !== null) assert.equal(r, true, `${label}: ${s} verdeckt`);
  }
  const stop = await rectOf(p, '.stopbar');
  assert.ok(!stop || c.rect.bottom <= stop.top + 1, `${label}: Countdown überlappt die STOP-Leiste`);
  await assertAlarmOnTop(p, label);
  return c;
}

let browser;
try {
  for (let i = 0; i < 100; i++) {
    if (await fetch(base + '/api/info').then((r) => r.ok, () => false)) break;
    await delay(100);
  }
  if (shotDir) await fs.mkdir(shotDir, { recursive: true });
  await api('/api/users', { id: 'cd-lauf', name: 'Simulator-Demo', ref_paces: { '10k': '6:00' }, ftp_w: 200, photos: { enabled: false } });
  const seg = (extra) => ({ type: 'segment', label: 'S', incline_pct_start: 0, incline_pct_end: 0, messages: [], ...extra });
  const run = (extra) => seg({ speed_mode: 'absolute', speed_kmh_start: 12, speed_kmh_end: 12, reference: '10k', ...extra });
  const bikeSeg = (extra) => seg({ speed_mode: 'power_absolute', power_w_start: 120, power_w_end: 120, ...extra });
  const wk = (id, sport, blocks) => api('/api/workouts', {
    format: 'myrun_training.workout', version: 1, id, name: id, sport, description: '', author: '', tags: [], source: 'editor', blocks,
  });
  // Je Ansicht-Größe ein eigener Zeit- und Distanzschritt (das Fenster dauert nur ~10 s); Laufen: der letzte Schritt ist ein Distanzschritt, Rad: nur Zeitschritte (Radworkouts kennen keine Distanz).
  await wk('cd-lauf-w', 'run', [...Array(3).fill(0).map(() => run({ duration_s: 25 })), ...Array(3).fill(0).map(() => run({ distance_m: 70 }))]);
  await wk('cd-rad-w', 'bike', Array(3).fill(0).map(() => bikeSeg({ duration_s: 25 })));
  browser = await chromium.launch({ executablePath: exe, args: ['--no-sandbox', '--disable-dev-shm-usage', '--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader'] });
  const mkCtx = (vp, phone = false) => browser.newContext({ viewport: vp, deviceScaleFactor: 1, isMobile: phone, hasTouch: phone, locale: 'de-DE' });
  const init = (c) => c.addInitScript(() => { localStorage.setItem('myrun3d.quality', 'niedrig'); localStorage.setItem('myrun3d.phone_active', '1'); });

  const viewports = [['desktop', { width: 1280, height: 800 }, false], ['phone844', { width: 844, height: 390 }, true], ['phone740', { width: 740, height: 360 }, true]];

  async function scenario(sport, workoutId, tag) {
    const pages = [];
    for (const [name, vp, phone] of viewports) {
      const c = await mkCtx(vp, phone);
      await init(c);
      const p3 = await c.newPage(); watch(p3, `${tag}-${name}-3d`);
      await p3.goto(`${base}/#/3d`);
      const pl = await c.newPage(); watch(pl, `${tag}-${name}-live`);
      await pl.goto(`${base}/#/live`);
      pages.push({ name, c, p3, pl, compact: vp.width < 600 || vp.height < 500 });
    }
    // Die 3D-Seiten sind nur im Vordergrund aktiv; jede Seite eigener Kontext, daher alle bereit abwarten.
    for (const pg of pages) {
      await pg.p3.bringToFront();
      await ready3d(pg.p3);
    }
    return pages;
  }

  for (const sport of ['run', 'bike']) {
    const tag = sport;
    const wid = sport === 'run' ? 'cd-lauf-w' : 'cd-rad-w';
    // Vor dem Start laden (Seiten zeigen dann 3D/Live des geladenen Trainings)
    if (sport === 'bike') {
      await api('/api/trainer/known', { address: 'SIM-BIKE-00-01', name: 'Simulator' }, 'PUT');
    }
    const ld = await api('/api/training/load', sport === 'bike'
      ? { user: 'cd-lauf', workout: wid, sport: 'bike', course3d: { kind: 'island_terrain', route_id: 'kuestenrunde', strength: 1 } }
      : { user: 'cd-lauf', workout: wid, course3d: { kind: 'island_terrain', route_id: 'kuestenrunde', strength: 1 } });
    const pages = await scenario(sport, wid, tag);
    if (sport === 'bike') {
      await api('/api/training/connect', {});
      await api('/api/sim/trainer/console', { power_w: 120, cadence_rpm: 85, speed_kmh: 18 });
    }
    // Vor dem Start darf kein Countdown stehen
    for (const pg of pages) assert.equal((await cdState(pg.pl))?.visible ?? false, false, 'Countdown vor dem Start');
    await api('/api/training/start', { confirm: true, load_id: ld.snapshot.load_id });
    await waitSnapshot((s) => s.state === 'running' && s.step_index === 1, `${sport} läuft Schritt 1`);

    // Zu Beginn kein Countdown
    for (const pg of pages) {
      const c = await cdState(pg.pl);
      assert.ok(!c || !c.visible, `${sport}/${pg.name}: Countdown zu früh sichtbar`);
    }
    const phase = [];
    const both = async (pg, kind, label) => {
      for (const [view, p] of [['live', pg.pl], ['3d', pg.p3]]) {
        await p.bringToFront();
        const c = await checkCountdown(p, `${sport}-${pg.name}-${view}`, { kind, live: view === 'live', label: `${sport}/${pg.name}/${view}/${label}` });
        phase.push(`${pg.name}/${view}/${label}:${c.text}`);
        if (view === '3d' && kind === 'time' && sport === 'run') {
          await assertCountdownWithJunction(p, `${sport}-${pg.name}-${label}`, pg.compact);
          if (pg.name === 'desktop') {      // weitere Fenstergrößen am laufenden Countdown: Tablet (groß über dem Panel), kleines Smartphone hochkant (im Panel)
            for (const [nm, vp, compact] of [['tablet', { width: 1000, height: 740 }, false], ['phone390', { width: 390, height: 844 }, true]]) {
              await p.setViewportSize(vp);
              await delay(400);
              await assertCountdownWithJunction(p, `${sport}-${nm}-${label}`, compact);
            }
            await p.setViewportSize({ width: 1280, height: 800 });
          }
        }
        await shot(p, `countdown_${sport}_${label.toLowerCase()}_${pg.name}_${view}.png`);
      }
    };
    for (let i = 0; i < 3; i++) await both(pages[i], 'time', 'Zeit');     // Schritte 1–3
    for (let i = 0; i < 3 && sport === 'run'; i++) {                      // Schritte 4–6 (Rad: nur Zeitschritte), letzter = Workout-Ende
      await waitSnapshot((s) => s.step_index === 4 + i, `${sport} Schritt ${4 + i}`, 90000);
      await both(pages[i], 'distance', 'Distanz');
    }
    console.log(`  ${sport}: ${phase.join(' | ')}`);
    // Pause: Countdown weg
    await api('/api/stop', {});
    await waitSnapshot((s) => s.state === 'paused' && s.can_finish === true, `${sport} pausiert und Band/Rolle steht`);
    for (const pg of pages) {
      await pg.pl.waitForFunction(() => { const e = document.querySelector('[data-seg-countdown]'); return !e || e.hidden; }, null, { timeout: 10000 });
      await pg.p3.waitForFunction(() => { const e = document.querySelector('[data-seg-countdown]'); return !e || e.hidden; }, null, { timeout: 10000 });
    }
    await api('/api/training/finish', { confirm: true });
    await waitSnapshot((s) => (s.state === 'finished' || s.state === 'aborted')
      && (sport === 'bike' || s.telemetry?.state === 'QSWaitForStartRC' || s.telemetry?.state === 'QSWaitForStart'), `${sport} beendet`);
    for (const pg of pages) await pg.c.close();
  }

  // Strecke ablaufen (ohne Schritte): nie Countdown
  const lw = await api('/api/training/load_course', { user: 'cd-lauf', course3d: { kind: 'island_terrain', island: 'klaus_island', route_id: 'kuestenrunde', terrain_strength_pct: 100 } });
  await api('/api/training/start', { confirm: true, load_id: lw.snapshot.load_id });
  await waitSnapshot((s) => s.state === 'running' && Boolean(s.course_walk), 'Strecke läuft');
  await api('/api/sim/console', { speed_kmh: 10 });
  const wc = await mkCtx({ width: 1280, height: 800 });
  const wp = await wc.newPage(); watch(wp, 'walk');
  await wp.goto(`${base}/#/live`);
  await wp.waitForSelector('.values', { timeout: 20000 });
  await delay(3000);
  assert.equal((await cdState(wp))?.visible ?? false, false, 'Strecke ablaufen: kein Countdown');
  await wc.close();
  await stopAndFinish('run');

  assert.deepEqual(errors, [], `Konsolenfehler: ${errors.join('\n')}`);
  console.log('countdown_check: OK');
} catch (e) {
  console.error(e.stack || e);
  console.error('Serverlog (Ende):', logs.slice(-1500));
  process.exitCode = 1;
} finally {
  if (browser) await browser.close().catch(() => {});
  sim.kill('SIGTERM');
}
