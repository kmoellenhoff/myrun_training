// Sichtprüfung für den geführten 5-Schritte-Startablauf, das 8-Punkte-Menü, Weiterleitungen und Einstellungen.
// Startet nur einen lokalen Simulator mit temporären synthetischen Testdaten (keine persönlichen Daten).
// Aufruf: PLAYWRIGHT_CORE=... node tests/startablauf_check.mjs [Zielverzeichnis-für-Screenshots]   (Umgebung: MYRUN_CLI, CHROMIUM)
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
const data = await fs.mkdtemp(path.join(os.tmpdir(), 'myrun-startablauf-'));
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
  throw new Error(`Timeout beim Warten auf ${what}: letzter Stand=${JSON.stringify({ state: last?.state, can_finish: last?.can_finish, course_walk: last?.course_walk })}`);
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
    if (m.type() !== 'error') return;
    const url = m.location()?.url || '';
    const text = m.text();
    if (url.endsWith('favicon.ico') || /Wake Lock/.test(text)) return;
    // Ohne Intervals.icu-Schlüssel antwortet /api/calendar regulär mit HTTP 503;
    // Chromium protokolliert jeden HTTP-5xx-Fetch als console.error, obwohl start.js den Fall abfängt.
    if (/\/api\/calendar\//.test(url) && /503/.test(text)) return;
    errors.push(`[${tag}] console.error (${url}): ${text}`);
  });
}

async function checkNoHorizontalOverflow(page, label) {
  const metrics = await page.evaluate(() => ({
    docScroll: document.documentElement.scrollWidth,
    docClient: document.documentElement.clientWidth,
    bodyScroll: document.body.scrollWidth,
  }));
  assert.ok(
    metrics.docScroll <= metrics.docClient,
    `${label}: horizontales Überlaufen erkannt (scrollWidth=${metrics.docScroll} > clientWidth=${metrics.docClient})`,
  );
}

async function saveShot(page, filename) {
  if (!shotDir) return;
  await page.screenshot({ path: path.join(shotDir, filename), fullPage: false });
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

  // Synthetischer Nutzer 1 (50:00 auf 10 km -> 5:00 min/km)
  await api('/api/users', { id: 'laeufer-a', name: 'Testläufer A', ref_paces: { '10k': '5:00' } });
  await api('/api/workouts', {
    format: 'myrun_training.workout', version: 1, id: 'navigation-rad', name: 'Rad Demo', sport: 'bike',
    description: 'Synthetisches Test-Workout.', author: '', tags: [], source: 'editor',
    blocks: [{ type: 'segment', label: 'Einfahren', duration_s: 300, speed_mode: 'power_pct',
      power_pct_start: 65, power_pct_end: 75, incline_pct_start: 0, incline_pct_end: 0, messages: [] }],
  });

  // Sicherstellen, dass mindestens ein synthetisches Workout in der Bibliothek vorhanden ist
  const existingWorkouts = await api('/api/workouts?user=laeufer-a');
  if (!Array.isArray(existingWorkouts) || !existingWorkouts.some((w) => !w.error)) {
    await api('/api/workouts', {
      format: 'myrun_training.workout',
      version: 1,
      id: 'startablauf-demo',
      name: 'Startablauf Intervall-Demo',
      description: 'Synthetisches Test-Workout für die Sichtprüfung.',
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
          incline_pct_start: 0,
          incline_pct_end: 0,
          reference: '10k',
          messages: [],
        },
        {
          type: 'segment',
          label: 'Auslaufen',
          duration_s: 120,
          speed_mode: 'absolute',
          speed_kmh_start: 7,
          speed_kmh_end: 7,
          incline_pct_start: 0,
          incline_pct_end: 0,
          reference: '10k',
          messages: [],
        },
      ],
    });
  }

  browser = await chromium.launch({
    executablePath: exe,
    args: ['--no-sandbox', '--disable-dev-shm-usage', '--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader'],
  });

  // Rad: Der Profil-Link aus Schritt 3 bewahrt Sportart und Trainingsart.
  const bikeCtx = await browser.newContext({ viewport: { width: 1280, height: 800 }, locale: 'de-DE' });
  const bike = await bikeCtx.newPage();
  attachErrorCollector(bike, errors, 'bike-restore');
  await bike.goto(`${base}/#/start`);
  await bike.waitForSelector('[data-step="2"]');
  await bike.locator('[data-sport="bike"]').click();
  await bike.locator('[data-step="2"] .start-nav button', { hasText: 'Weiter' }).click();
  await bike.waitForSelector('[data-step="3"]');
  await bike.locator('[data-what="library"]').click();
  await bike.getByRole('link', { name: 'FTP im Profil eintragen' }).click();
  await bike.getByRole('link', { name: '← Zurück zum Training' }).waitFor();
  await saveShot(bike, 'navigation_rueckweg_desktop.png');
  await bike.setViewportSize({ width: 390, height: 844 });
  await saveShot(bike, 'navigation_rueckweg_smartphone.png');
  await bike.setViewportSize({ width: 1280, height: 800 });
  await bike.getByRole('link', { name: '← Zurück zum Training' }).click();
  await bike.waitForSelector('[data-step="3"]');
  assert.equal(await bike.locator('[data-what="library"]').getAttribute('aria-pressed'), 'true');
  await bike.locator('[data-step="3"] .start-nav button', { hasText: 'Zurück' }).click();
  assert.equal(await bike.locator('[data-sport="bike"]').getAttribute('aria-pressed'), 'true');
  await bikeCtx.close();

  // ==================================================================
  // 1 & 2) Tablet (1280×800): Menü, 1-Nutzer-Ablauf, Workout, Zurück, Start -> 3D, „Training läuft“
  // ==================================================================
  const ctxTablet = await browser.newContext({
    viewport: { width: 1280, height: 800 },
    deviceScaleFactor: 1,
    locale: 'de-DE',
  });
  await ctxTablet.addInitScript(() => {
    localStorage.setItem('myrun3d.quality', 'niedrig');
  });
  const page = await ctxTablet.newPage();
  attachErrorCollector(page, errors, 'tablet');

  // Öffne `${base}/` ohne Hash
  await page.goto(`${base}/`);
  await page.waitForSelector('[data-step="2"]', { timeout: 15000 });

  // 1. Exakt die 8 Menüpunkte prüfen
  const navLabels = await page.locator('.navlink').allTextContents();
  assert.deepEqual(
    navLabels.map((t) => t.trim()),
    ['Start', 'Live', 'Strecke 3D', 'Historie', 'Kalender', 'Bibliothek', 'Inselkarte', 'Einstellungen'],
    'Menüpunkte in .navlink müssen exakt den 8 vorgegebenen Einträgen entsprechen',
  );
  assert.ok(
    await page.locator('.navlink[data-route="start"].active').isVisible(),
    'Startseite muss ohne Hash im Leerlauf als aktiv markiert sein',
  );
  await checkNoHorizontalOverflow(page, 'tablet-1user-step2');

  // 2. Schritt 1 automatisch übersprungen, Schritt 2 aktiv ohne Zurück-Knopf
  assert.ok(await page.locator('.start-step.skipped').isVisible(), 'Schritt 1 muss als .start-step.skipped angezeigt werden');
  assert.equal(await page.locator('[data-step="2"] .start-nav button', { hasText: 'Zurück' }).count(), 0, 'Bei 1 Nutzer darf auf Schritt 2 kein Zurück-Knopf erscheinen');

  const runCard = page.locator('[data-sport="run"]');
  const bikeCard = page.locator('[data-sport="bike"]');
  assert.ok(await runCard.isVisible(), 'Sportart Laufen muss sichtbar sein');
  assert.equal(await runCard.getAttribute('aria-pressed'), 'true', 'Laufen muss vorausgewählt sein');
  assert.ok(await bikeCard.isVisible(), 'Sportart Radfahren muss sichtbar sein');
  assert.ok(await bikeCard.isEnabled(), 'Radfahren muss nach Freischaltung auswählbar (enabled) sein');
  assert.doesNotMatch(await bikeCard.innerText(), /kommt bald/i, 'Radfahren darf keinen Hinweis „kommt bald“ mehr zeigen');

  // Weiter -> Schritt 3
  await page.locator('[data-step="2"] .start-nav button', { hasText: 'Weiter' }).click();
  await page.waitForSelector('[data-step="3"]', { timeout: 10000 });
  await page.waitForSelector('input[name="start-wk"]', { timeout: 15000 });
  await checkNoHorizontalOverflow(page, 'tablet-1user-step3');

  // Erstes Workout wählen
  const firstRadio = page.locator('input[name="start-wk"]').first();
  const chosenWorkoutId = await firstRadio.getAttribute('value');
  assert.ok(chosenWorkoutId, 'Erstes Workout muss eine ID besitzen');
  await firstRadio.check();

  // Warten bis Vorschau geladen und #start-to-device aktiv
  await page.waitForFunction(() => {
    const pv = document.getElementById('start-training-preview');
    const btn = document.getElementById('start-to-device');
    return pv && pv.textContent.trim().length > 0 && btn && !btn.disabled;
  }, null, { timeout: 15000 });

  await page.locator('#start-to-device').click();

  // Schritt 4: warten bis „Laufband bereit“ und #start-to-confirm aktiv
  await page.waitForSelector('[data-step="4"]', { timeout: 10000 });
  await page.waitForFunction(() => {
    const banner = document.querySelector('.start-ready-banner');
    const btn = document.getElementById('start-to-confirm');
    return banner && banner.textContent.includes('Laufband bereit') && btn && !btn.disabled;
  }, null, { timeout: 20000 });
  await checkNoHorizontalOverflow(page, 'tablet-1user-step4');

  // Ein Link aus dem Ablauf führt zurück zum geladenen Schritt und seiner Auswahl.
  await page.getByRole('link', { name: 'Geräte verwalten' }).click();
  await page.waitForSelector('.settings-tabs');
  await page.getByRole('link', { name: '← Zurück zum Training' }).click();
  await page.waitForSelector('[data-step="4"]');

  // Zurück-Prüfung: Schritt 4 -> Schritt 3 -> Auswahl bleibt erhalten -> wieder Schritt 4
  await page.locator('[data-step="4"] .start-nav button', { hasText: 'Zurück' }).click();
  await page.waitForSelector('[data-step="3"]', { timeout: 10000 });
  const checkedRadio = page.locator(`input[name="start-wk"][value="${chosenWorkoutId}"]`);
  assert.ok(await checkedRadio.isChecked(), 'Gewähltes Workout muss nach Zurück weiterhin angewählt sein');
  assert.ok(await page.locator('#start-to-device').isEnabled(), '#start-to-device muss nach Zurück weiterhin aktiv sein');

  await page.locator('#start-to-device').click();
  await page.waitForSelector('[data-step="4"]', { timeout: 10000 });
  await page.waitForFunction(() => {
    const banner = document.querySelector('.start-ready-banner');
    const btn = document.getElementById('start-to-confirm');
    return banner && banner.textContent.includes('Laufband bereit') && btn && !btn.disabled;
  }, null, { timeout: 15000 });

  await page.locator('#start-to-confirm').click();

  // Schritt 5: #start-go-btn anfangs disabled, nach Bestätigung aktiv
  await page.waitForSelector('[data-step="5"]', { timeout: 10000 });
  assert.ok(await page.locator('#start-go-btn').isDisabled(), '#start-go-btn muss vor Bestätigung deaktiviert sein');
  await page.locator('#start-confirm').check();
  assert.ok(await page.locator('#start-go-btn').isEnabled(), '#start-go-btn muss nach Bestätigung aktiv sein');
  await checkNoHorizontalOverflow(page, 'tablet-1user-step5');

  // Die Sicherheitsbestätigung darf einen Seitenwechsel nicht überleben.
  const unexpectedPosts = [];
  const watchPosts = (request) => {
    if (request.method() === 'POST' && /\/api\/(?:training\/(?:load|load_course|connect|start)|calendar\/.*\/load)(?:\?|$)/.test(request.url())) unexpectedPosts.push(request.url());
  };
  page.on('request', watchPosts);
  await page.goto(`${base}/#/einstellungen/geraete?from=start`);
  await page.getByRole('link', { name: '← Zurück zum Training' }).click();
  await page.waitForSelector('[data-step="5"]');
  assert.ok(await page.locator('#start-confirm').isChecked() === false, 'Sicherheitsbestätigung darf nicht gespeichert werden');
  assert.ok(await page.locator('#start-go-btn').isDisabled());
  assert.deepEqual(unexpectedPosts, [], 'Wiederherstellung eines bereits bereiten Trainings darf keine Aktionen auslösen');
  page.off('request', watchPosts);
  await page.locator('#start-confirm').check();

  // START klicken -> direkter Wechsel nach #/3d und Training läuft
  await page.locator('#start-go-btn').click();
  await page.waitForFunction(() => location.hash === '#/3d', null, { timeout: 20000 });
  const runningWorkout = await waitSnapshot((s) => s.state === 'running', '1-Nutzer Workout running');
  assert.equal(runningWorkout.state, 'running');

  // Während laufendem Training #/start öffnen -> Karte „Training läuft“ sichtbar
  await page.goto(`${base}/#/start`);
  await page.waitForSelector('.start-active:not([hidden])', { timeout: 15000 });
  const activeText = await page.locator('.start-active').innerText();
  assert.match(activeText, /Training läuft/, 'Startseite muss bei aktivem Training „Training läuft“ zeigen');
  assert.ok(
    await page.locator('.start-active a[href="#/3d"]', { hasText: 'Zur 3D-Ansicht' }).isVisible(),
    'Link „Zur 3D-Ansicht“ (#/3d) muss sichtbar sein',
  );
  assert.ok(
    await page.locator('.start-active a[href="#/live"]', { hasText: 'Live' }).isVisible(),
    'Link „Live“ (#/live) muss sichtbar sein',
  );
  assert.ok(await page.locator('.start-wizard').isHidden(), 'Wizard muss während laufendem Training ausgeblendet sein');

  // Während laufendem Training `${base}/` (ohne Hash) öffnen -> automatisch Live-Seite
  await page.goto(`${base}/`);
  await page.waitForSelector('.navlink[data-route="live"].active', { timeout: 15000 });
  assert.equal(await page.locator('.start-wizard:visible').count(), 0, 'Ohne Hash darf während aktivem Training nicht der Wizard erscheinen');

  // Training sauber beenden
  await stopAndFinish();

  // Nach dem Training entsteht ein neuer Ablauf; ein expliziter Neustart leert ebenfalls den Stand.
  await page.goto(`${base}/#/start`);
  await page.waitForSelector('[data-step="2"]');
  await page.locator('[data-step="2"] .start-nav button', { hasText: 'Weiter' }).click();
  await page.waitForSelector('[data-step="3"]');
  await page.getByRole('button', { name: 'Neu beginnen' }).click();
  await page.waitForSelector('[data-step="1"]');

  // ==================================================================
  // 3) 2-Nutzer-Ablauf + Freies Training (Strecke ablaufen) + Start -> 3D + Tablet-Screenshots
  // ==================================================================
  // 55:00 auf 10 km -> 5:30 min/km
  await api('/api/users', { id: 'laeufer-b', name: 'Testläufer B', ref_paces: { '10k': '5:30' } });

  await page.goto(`${base}/#/start`);
  await page.reload(); // Nutzerliste nach Anlage des zweiten Nutzers erneut laden.
  await page.waitForSelector('[data-step="1"]', { timeout: 15000 });
  const userACard = page.locator('[data-user="laeufer-a"]');
  const userBCard = page.locator('[data-user="laeufer-b"]');
  await userBCard.waitFor({ state: 'visible', timeout: 15000 });
  assert.ok(await userACard.isVisible(), 'Nutzerkarte Testläufer A muss sichtbar sein');
  assert.ok(await userBCard.isVisible(), 'Nutzerkarte Testläufer B muss sichtbar sein');
  assert.match(await userACard.innerText(), /Zuletzt gewählt/, 'Zuletzt gewählter Nutzer muss markiert sein');
  await checkNoHorizontalOverflow(page, 'tablet-2user-step1');
  await saveShot(page, 'startablauf_tablet_nutzer.png');

  // Testläufer B wählen -> Schritt 2 (mit Zurück-Knopf)
  await userBCard.click();
  await page.waitForSelector('[data-step="2"]', { timeout: 10000 });
  assert.ok(
    await page.locator('[data-step="2"] .start-nav button', { hasText: 'Zurück' }).isVisible(),
    'Bei 2 Nutzern muss auf Schritt 2 der Zurück-Knopf sichtbar sein',
  );
  assert.equal(await page.locator('[data-sport="run"]').getAttribute('aria-pressed'), 'true', 'Laufen muss vorausgewählt sein');
  assert.ok(await page.locator('[data-sport="bike"]').isEnabled(), 'Radfahren muss auswählbar (enabled) sein');
  assert.doesNotMatch(await page.locator('[data-sport="bike"]').innerText(), /kommt bald/i);
  await checkNoHorizontalOverflow(page, 'tablet-2user-step2');
  await saveShot(page, 'startablauf_tablet_sportart.png');

  // Weiter -> Schritt 3 -> Freies Training (Strecke ablaufen)
  await page.locator('[data-step="2"] .start-nav button', { hasText: 'Weiter' }).click();
  await page.waitForSelector('[data-step="3"]', { timeout: 10000 });
  await page.locator('[data-what="walk"]').click();
  await page.waitForSelector('#course-walk', { timeout: 15000 });
  await page.waitForFunction(() => {
    const cw = document.getElementById('course-walk');
    const btn = document.getElementById('start-to-device');
    return cw && btn && !btn.disabled;
  }, null, { timeout: 15000 });
  await checkNoHorizontalOverflow(page, 'tablet-2user-step3-walk');
  await saveShot(page, 'startablauf_tablet_training.png');

  // Weiter zum Gerät -> Schritt 4
  await page.locator('#start-to-device').click();
  await page.waitForSelector('[data-step="4"]', { timeout: 10000 });
  await page.waitForFunction(() => {
    const banner = document.querySelector('.start-ready-banner');
    const btn = document.getElementById('start-to-confirm');
    const devVal = document.querySelector('.start-device-value');
    return banner && banner.textContent.includes('Laufband bereit')
      && btn && !btn.disabled
      && devVal && !devVal.textContent.includes('wird geladen');
  }, null, { timeout: 20000 });
  await checkNoHorizontalOverflow(page, 'tablet-2user-step4');
  await saveShot(page, 'startablauf_tablet_geraet.png');

  // Weiter zum Start -> Schritt 5
  await page.locator('#start-to-confirm').click();
  await page.waitForSelector('[data-step="5"]', { timeout: 10000 });
  await page.locator('#start-confirm').check();
  assert.ok(await page.locator('#start-go-btn').isEnabled(), '#start-go-btn muss nach Bestätigung aktiv sein');
  await checkNoHorizontalOverflow(page, 'tablet-2user-step5');
  await page.evaluate(() => window.scrollTo(0, 0));
  await saveShot(page, 'startablauf_tablet_start.png');

  // START -> #/3d + laufendes Training mit course_walk === true
  await page.locator('#start-go-btn').click();
  await page.waitForFunction(() => location.hash === '#/3d', null, { timeout: 20000 });
  const runningWalk = await waitSnapshot((s) => s.state === 'running' && Boolean(s.course_walk), 'Freies Training running + course_walk');
  assert.ok(runningWalk.course_walk, 'Snapshot muss course_walk enthalten');

  await stopAndFinish();

  // ==================================================================
  // 4) Weiterleitungen & Einstellungen-Reiter
  // ==================================================================
  // #/training?modus=strecke -> #/start?modus=strecke (Schritt 3, Freies Training)
  await page.goto(`${base}/#/training?modus=strecke`);
  await page.waitForSelector('[data-step="3"]', { timeout: 15000 });
  await page.waitForSelector('#course-walk', { timeout: 15000 });
  const walkRedirect = await page.evaluate(() => ({
    hash: location.hash,
    walkSel: document.querySelector('[data-what="walk"]')?.classList.contains('sel') || false,
  }));
  assert.equal(walkRedirect.hash, '#/start?modus=strecke', 'Weiterleitung von #/training?modus=strecke muss auf #/start?modus=strecke zeigen');
  assert.equal(walkRedirect.walkSel, true, 'Modus „Freies Training“ muss vorausgewählt sein');

  // /?strava=ok#/nutzer -> #/einstellungen/nutzer (?strava=ok erreicht users.js -> Toast „Mit Strava verbunden.“, danach bereinigt users.js location.search)
  await page.goto(`${base}/?strava=ok#/nutzer`);
  await page.waitForSelector('.settings-tabs', { timeout: 15000 });
  await page.waitForFunction(() => document.querySelector('.settings-panel')?.textContent?.includes('Testläufer A'), null, { timeout: 15000 });
  const usersRedirect = await page.evaluate(() => ({
    hash: location.hash,
    toast: document.getElementById('toast')?.textContent || '',
    panelText: document.querySelector('.settings-panel')?.textContent || '',
  }));
  assert.equal(usersRedirect.hash, '#/einstellungen/nutzer', 'Weiterleitung von #/nutzer muss auf #/einstellungen/nutzer zeigen');
  assert.match(usersRedirect.toast, /Mit Strava verbunden\./, 'Query-Parameter ?strava=ok muss die Weiterleitung überleben und users.js erreichen');
  assert.match(usersRedirect.panelText, /Testläufer A/);
  assert.match(usersRedirect.panelText, /Testläufer B/);
  assert.match(usersRedirect.panelText, /Neuer Nutzer/);

  // Zusätzlich: beliebiger Query-Parameter bleibt in location.search nach Weiterleitung erhalten
  await page.goto(`${base}/?probe=1#/nutzer`);
  await page.waitForSelector('.settings-tabs', { timeout: 15000 });
  const searchPreserved = await page.evaluate(() => ({ search: location.search, hash: location.hash }));
  assert.equal(searchPreserved.search, '?probe=1', 'location.search muss bei Weiterleitung unverändert bleiben');
  assert.equal(searchPreserved.hash, '#/einstellungen/nutzer');

  // #/laufband -> #/einstellungen/geraete (Laufband-Status + Software-Update sichtbar)
  await page.goto(`${base}/#/laufband`);
  await page.waitForSelector('.settings-tabs', { timeout: 15000 });
  await page.waitForFunction(() => {
    const t = document.querySelector('.settings-panel')?.textContent || '';
    return t.includes('Verbindung Pi') && t.includes('Software-Update');
  }, null, { timeout: 15000 });
  const deviceRedirect = await page.evaluate(() => ({
    hash: location.hash,
    activeTab: document.querySelector('.settings-tab[aria-selected="true"]')?.textContent?.trim() || '',
  }));
  assert.equal(deviceRedirect.hash, '#/einstellungen/geraete', 'Weiterleitung von #/laufband muss auf #/einstellungen/geraete zeigen');
  assert.equal(deviceRedirect.activeTab, 'Geräte', 'Reiter „Geräte“ muss aktiv sein');
  await checkNoHorizontalOverflow(page, 'tablet-einstellungen-geraete');
  await saveShot(page, 'startablauf_tablet_einstellungen.png');

  await ctxTablet.close();

  // ==================================================================
  // 5) Smartphone quer (844×390)
  // ==================================================================
  const ctxPhone = await browser.newContext({
    viewport: { width: 844, height: 390 },
    deviceScaleFactor: 2,
    isMobile: true,
    hasTouch: true,
    locale: 'de-DE',
  });
  await ctxPhone.addInitScript(() => {
    localStorage.setItem('myrun3d.quality', 'niedrig');
  });
  const phone = await ctxPhone.newPage();
  attachErrorCollector(phone, errors, 'phone-landscape');

  await phone.goto(`${base}/#/start`);
  await phone.waitForSelector('[data-step="1"]', { timeout: 15000 });
  assert.ok(await phone.locator('[data-user="laeufer-a"]').isVisible(), 'Smartphone: Testläufer A sichtbar');
  assert.ok(await phone.locator('[data-user="laeufer-b"]').isVisible(), 'Smartphone: Testläufer B sichtbar');
  await checkNoHorizontalOverflow(phone, 'phone-step1');

  // Nutzer wählen -> Schritt 2 (Sportart)
  await phone.locator('[data-user="laeufer-a"]').click();
  await phone.waitForSelector('[data-step="2"]', { timeout: 10000 });
  await checkNoHorizontalOverflow(phone, 'phone-step2');

  // Prüfen, dass die STOP-Leiste im sichtbaren Zustand nicht die Navigation (.start-nav) verdeckt
  const phoneNavBtn = phone.locator('[data-step="2"] .start-nav');
  await phoneNavBtn.scrollIntoViewIfNeeded();
  // Falls nach ganz unten gescrollt werden kann, prüfen dass ausreichend Platz über .stopbar bleibt
  const phoneBoxes = await phone.evaluate(() => {
    const pick = (sel) => {
      const el = document.querySelector(sel);
      if (!el) return null;
      const r = el.getBoundingClientRect();
      return { left: r.left, right: r.right, top: r.top, bottom: r.bottom, width: r.width, height: r.height };
    };
    window.scrollTo(0, document.documentElement.scrollHeight);
    return {
      nav: pick('[data-step="2"] .start-nav'),
      stopbar: pick('.stopbar'),
    };
  });
  assert.ok(phoneBoxes.nav && phoneBoxes.nav.height > 0, 'phone-step2: .start-nav fehlt');
  assert.ok(phoneBoxes.stopbar && phoneBoxes.stopbar.height > 0, 'phone-step2: .stopbar fehlt');
  assert.ok(
    !rectsOverlap(phoneBoxes.nav, phoneBoxes.stopbar) && phoneBoxes.nav.bottom <= phoneBoxes.stopbar.top + 0.5,
    `phone-step2: .stopbar (${JSON.stringify(phoneBoxes.stopbar)}) verdeckt .start-nav (${JSON.stringify(phoneBoxes.nav)})`,
  );
  await phone.evaluate(() => window.scrollTo(0, 0));
  await saveShot(phone, 'startablauf_phone_sportart.png');

  // Weiter -> Schritt 3 (Training)
  await phone.locator('[data-step="2"] .start-nav button', { hasText: 'Weiter' }).click();
  await phone.waitForSelector('[data-step="3"]', { timeout: 10000 });
  await phone.waitForSelector('[data-what="walk"]', { timeout: 10000 });
  await checkNoHorizontalOverflow(phone, 'phone-step3');
  await phone.evaluate(() => window.scrollTo(0, 0));
  await saveShot(phone, 'startablauf_phone_training.png');

  await ctxPhone.close();

  // ==================================================================
  // 6) Fehlerfreiheit prüfen
  // ==================================================================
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
