// Sichtprüfung für die Rad-Oberfläche mit Simulator und Chromium (Playwright).
// Prüft: Profilfelder (FTP, Gewicht), Einstellungen -> Rolle (Suchen, Merken, Verbinden, Messwerte),
// FTP-Hinweis & Freies Fahren ohne FTP, Startablauf Rad (% FTP + Rollensuche), 3D mit Rad-HUD & Radfigur,
// ERG <-> Steigung, Gang +/− (Button & Tastatur), ERG aus/an mit Rad-Rückfrage, Live-Seite, Historie, Inselkarte,
// Freies Fahren mit Ziel-Watt +/− im Smartphone-Querformat sowie unveränderten Lauf-Kurzdurchlauf.
// Startet nur einen lokalen Simulator mit temporären synthetischen Testdaten (keine persönlichen Daten).
// Aufruf: PLAYWRIGHT_CORE=... node tests/rad_ui_check.mjs [Zielverzeichnis-für-Screenshots]   (Umgebung: MYRUN_CLI, CHROMIUM)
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
const data = await fs.mkdtemp(path.join(os.tmpdir(), 'myrun-rad-ui-'));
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
  throw new Error(`Timeout beim Warten auf ${what}: letzter Stand=${JSON.stringify({
    state: last?.state, sport: last?.sport, can_finish: last?.can_finish, bike: last?.bike,
  })}`);
}

async function stopAndFinish(sport = 'bike') {
  await api('/api/stop', {});
  await waitSnapshot((s) => s.state === 'paused' && s.can_finish === true, 'paused + can_finish');
  await api('/api/training/finish', { confirm: true });
  await waitSnapshot(
    (s) => (s.state === 'finished' || s.state === 'aborted')
      && (sport === 'bike' || s.telemetry?.state === 'QSWaitForStartRC' || s.telemetry?.state === 'QSWaitForStart'),
    `${sport} finished/aborted`,
  );
}

function attachErrorCollector(page, errors, tag) {
  page.on('pageerror', (e) => errors.push(`[${tag}] pageerror: ${String(e)}`));
  page.on('console', (m) => {
    if (m.type() !== 'error') return;
    const url = m.location()?.url || '';
    const text = m.text();
    if (url.endsWith('favicon.ico') || /Wake Lock/.test(text)) return;
    // Ohne Intervals.icu-Schlüssel antwortet /api/calendar regulär mit HTTP 503.
    if (/\/api\/calendar\//.test(url) && /503/.test(text)) return;
    // Ohne installiertes Garmin-Paket/Geräteliste antwortet /api/garmin/devices regulär mit HTTP 503.
    if (/\/api\/garmin\/devices$/.test(url) && /503/.test(text)) return;
    errors.push(`[${tag}] console.error (${url}): ${text}`);
  });
}

async function checkNoHorizontalOverflow(page, label) {
  const m = await page.evaluate(() => ({
    scrollWidth: document.documentElement.scrollWidth,
    clientWidth: document.documentElement.clientWidth,
  }));
  assert.ok(
    m.scrollWidth <= m.clientWidth,
    `${label}: horizontales Überlaufen erkannt (scrollWidth=${m.scrollWidth} > clientWidth=${m.clientWidth})`,
  );
}

async function saveShot(page, filename) {
  if (!shotDir) return;
  const closeToast = page.locator('#toast:not(.hidden) .x');
  if (await closeToast.count()) await closeToast.click().catch(() => {});
  await delay(100);
  await page.screenshot({ path: path.join(shotDir, filename), fullPage: false });
}

async function wakeTools(p) {
  const box = await p.locator('.s3d-box').boundingBox();
  assert.ok(box, '.s3d-box muss sichtbar sein');
  const cx = box.x + box.width * 0.5;
  const cy = box.y + Math.max(12, box.height * 0.3);
  await p.mouse.move(cx, cy);
  await p.mouse.click(cx, cy);
  await p.waitForSelector('.s3d-tools:not(.is-hidden)', { timeout: 5000 });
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

  // Synthetische Workouts: 1× Rad (% FTP) und 1× Laufen
  await api('/api/workouts', {
    format: 'myrun_training.workout',
    version: 1,
    id: 'rad-ftp-demo',
    name: 'Rad Sweet-Spot Demo',
    sport: 'bike',
    description: 'Synthetisches Rad-Workout mit % FTP.',
    author: '',
    tags: ['simulator', 'rad'],
    source: 'editor',
    blocks: [
      {
        type: 'segment', label: 'Einfahren', duration_s: 300,
        speed_mode: 'power_pct', power_pct_start: 65, power_pct_end: 75,
        incline_pct_start: 0, incline_pct_end: 0, messages: [],
      },
      {
        type: 'segment', label: 'Sweet Spot', duration_s: 600,
        speed_mode: 'power_pct', power_pct_start: 88, power_pct_end: 88,
        incline_pct_start: 0, incline_pct_end: 0, messages: [],
      },
    ],
  });
  await api('/api/workouts', {
    format: 'myrun_training.workout',
    version: 1,
    id: 'lauf-demo',
    name: 'Lauf Demo',
    sport: 'run',
    description: 'Synthetischer Lauf zum Vergleich.',
    author: '',
    tags: ['simulator'],
    source: 'editor',
    blocks: [
      {
        type: 'segment', label: 'Einlaufen', duration_s: 300,
        speed_mode: 'absolute', speed_kmh_start: 8, speed_kmh_end: 8,
        incline_pct_start: 0, incline_pct_end: 0, reference: '10k', messages: [],
      },
    ],
  });

  // Nutzer ohne FTP über API (für FTP-Hinweistest)
  await api('/api/users', { id: 'rad-ohne-ftp', name: 'Ohne FTP', ref_paces: { '10k': '6:00' } });

  browser = await chromium.launch({
    executablePath: exe,
    args: ['--no-sandbox', '--disable-dev-shm-usage', '--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader'],
  });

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

  // ==================================================================
  // 1) Profilfelder: FTP, Gewicht (keine Leistungsgrenze mehr)
  // ==================================================================
  await page.goto(`${base}/#/einstellungen/nutzer`);
  await page.waitForSelector('button:has-text("Neuer Nutzer")', { timeout: 15000 });
  await page.locator('button', { hasText: 'Neuer Nutzer' }).click();
  await page.waitForSelector('#user-ftp-w', { timeout: 10000 });

  await page.locator('input[placeholder*="laeufer-a"]').fill('rad-tester');
  await page.locator('.settings-panel div:has(> label:text-is("Name")) input').fill('Testfahrer');
  await page.locator('.settings-panel div:has(> label:text-is("10 km (Pflicht)")) input').fill('6:00');
  await page.locator('#user-ftp-w').fill('220');
  await page.locator('#user-weight-kg').fill('75');
  await page.locator('.settings-panel button', { hasText: 'Speichern' }).click();
  await page.waitForFunction(() => document.querySelector('.settings-panel')?.textContent?.includes('Testfahrer'), null, { timeout: 10000 });

  const savedUser = await api('/api/users/rad-tester');
  assert.equal(savedUser.ftp_w, 220, 'ftp_w muss gespeichert sein');
  assert.equal(savedUser.weight_kg, 75, 'weight_kg muss gespeichert sein');
  assert.ok(!('max_power_w' in savedUser), 'keine Leistungsgrenze im Profil');
  assert.equal(await page.locator('#user-max-power-w').count(), 0);

  // Nutzer erneut öffnen, um gespeicherte Felder im UI zu prüfen und Screenshot zu erstellen
  await page.locator('.card:has-text("Testfahrer") button', { hasText: 'Bearbeiten' }).click();
  await page.waitForSelector('#user-ftp-w', { timeout: 10000 });
  assert.equal(await page.locator('#user-ftp-w').inputValue(), '220');
  assert.equal(await page.locator('#user-weight-kg').inputValue(), '75');
  await page.locator('#user-ftp-w').scrollIntoViewIfNeeded();
  await checkNoHorizontalOverflow(page, 'tablet-profilfelder');
  await saveShot(page, 'rad_profil.png');

  // ==================================================================
  // 2) Einstellungen -> Geräte -> Rolle (Suchen, Merken, Verbinden, Messwerte)
  // ==================================================================
  await page.goto(`${base}/#/einstellungen/geraete`);
  await page.waitForSelector('#trainer-scan-btn', { timeout: 15000 });
  await page.locator('#trainer-scan-btn').click();
  await page.waitForSelector('.hrdev button:has-text("Merken")', { timeout: 15000 });
  await page.locator('.hrdev button', { hasText: 'Merken' }).first().click();
  await page.waitForFunction(() => document.querySelector('#trainer-connect-btn') && !document.querySelector('#trainer-connect-btn').disabled, null, { timeout: 10000 });
  await page.locator('#trainer-connect-btn').click();
  await page.waitForFunction(() => document.querySelector('#trainer-disconnect-btn') && !document.querySelector('#trainer-disconnect-btn').disabled, null, { timeout: 15000 });

  await api('/api/sim/trainer/console', { power_w: 185, cadence_rpm: 88, speed_kmh: 31.5 });
  await page.waitForFunction(() => {
    const t = document.querySelector('.settings-panel')?.textContent || '';
    return t.includes('185 W') && t.includes('88 U/min');
  }, null, { timeout: 10000 });
  await page.locator('#trainer-scan-btn').scrollIntoViewIfNeeded();
  await checkNoHorizontalOverflow(page, 'tablet-einstellungen-rolle');
  await saveShot(page, 'rad_einstellungen_rolle.png');

  // Rolle trennen und vergessen, damit Schritt 4 anschließend die Erstsuche im Startablauf prüft
  await page.locator('#trainer-disconnect-btn').click();
  await page.waitForFunction(() => document.querySelector('#trainer-forget-btn') && !document.querySelector('#trainer-forget-btn').disabled, null, { timeout: 10000 });
  page.once('dialog', (d) => d.accept());
  await page.locator('#trainer-forget-btn').click();
  await page.waitForFunction(() => document.querySelector('.settings-panel')?.textContent?.includes('noch keine gemerkt'), null, { timeout: 10000 });

  // ==================================================================
  // 3) Hinweis ohne FTP + Freies Fahren ohne FTP
  // ==================================================================
  await page.goto(`${base}/#/start`);
  await page.waitForSelector('[data-step="1"]', { timeout: 15000 });
  await page.locator('[data-user="rad-ohne-ftp"]').click();
  await page.waitForSelector('[data-step="2"]', { timeout: 10000 });
  await page.locator('[data-sport="bike"]').click();
  await page.locator('[data-step="2"] .start-nav button', { hasText: 'Weiter' }).click();
  await page.waitForSelector('[data-step="3"]', { timeout: 10000 });
  await page.locator('[data-what="library"]').click();
  await page.waitForSelector('.bike-ftp-missing a[href="#/einstellungen/nutzer"]', { timeout: 15000 });
  assert.ok(await page.locator('#start-to-device').isDisabled(), 'Ohne FTP und ohne wählbares Workout muss #start-to-device gesperrt sein');

  await page.locator('[data-what="walk"]').click();
  await page.waitForFunction(() => document.getElementById('course-walk') && !document.getElementById('start-to-device')?.disabled, null, { timeout: 15000 });

  // ==================================================================
  // 4) Startablauf Rad (% FTP-Workout + Rollensuche/Merken) -> 3D -> Live -> Historie -> Karte
  // ==================================================================
  await page.locator('.start-step', { hasText: 'Nutzer' }).click();
  await page.waitForSelector('[data-step="1"]', { timeout: 10000 });
  await page.locator('[data-user="rad-tester"]').click();
  await page.waitForSelector('[data-step="2"]', { timeout: 10000 });
  const bikeCard = page.locator('[data-sport="bike"]');
  assert.ok(await bikeCard.isEnabled(), 'Radfahren muss auswählbar sein');
  await bikeCard.click();
  assert.equal(await bikeCard.getAttribute('aria-pressed'), 'true');
  await checkNoHorizontalOverflow(page, 'tablet-rad-step2');
  await saveShot(page, 'rad_start_sportart.png');

  await page.locator('[data-step="2"] .start-nav button', { hasText: 'Weiter' }).click();
  await page.waitForSelector('[data-step="3"]', { timeout: 10000 });
  await page.locator('[data-what="library"]').click();
  const ftpRadio = page.locator('input[name="start-wk"][value="rad-ftp-demo"]');
  await ftpRadio.waitFor({ timeout: 15000 });
  await ftpRadio.check();
  await page.waitForFunction(() => {
    const pv = document.getElementById('start-training-preview')?.textContent || '';
    const btn = document.getElementById('start-to-device');
    return pv.includes('% FTP') && pv.includes('W') && btn && !btn.disabled;
  }, null, { timeout: 15000 });
  await checkNoHorizontalOverflow(page, 'tablet-rad-step3');
  await saveShot(page, 'rad_start_training.png');

  // Schritt 4: Rolle suchen & merken
  await page.locator('#start-to-device').click();
  await page.waitForSelector('[data-step="4"]', { timeout: 10000 });
  assert.ok(await page.locator('#start-to-confirm').isDisabled(), 'Ohne verbundene Rolle muss Weiter gesperrt bleiben');
  await page.waitForSelector('#start-trainer-scan', { timeout: 10000 });
  await page.locator('#start-trainer-scan').click();
  await page.waitForSelector('.start-trainer-list button', { timeout: 15000 });
  await page.locator('.start-trainer-list button').first().click();
  await page.waitForFunction(() => {
    const banner = document.querySelector('.start-ready-banner')?.textContent || '';
    const btn = document.getElementById('start-to-confirm');
    return banner.includes('Rolle bereit') && btn && !btn.disabled;
  }, null, { timeout: 20000 });
  await api('/api/sim/trainer/console', { power_w: 175, cadence_rpm: 86 });
  await page.waitForFunction(() => {
    const live = document.getElementById('start-bike-live')?.textContent || '';
    return live.includes('175 W') && live.includes('86 U/min');
  }, null, { timeout: 10000 });
  await checkNoHorizontalOverflow(page, 'tablet-rad-step4');
  await saveShot(page, 'rad_start_rolle.png');

  // Schritt 5: Zusammenfassung & Rad-Bestätigung
  await page.locator('#start-to-confirm').click();
  await page.waitForSelector('[data-step="5"]', { timeout: 10000 });
  const step5Text = await page.locator('[data-step="5"]').innerText();
  assert.match(step5Text, /Radfahren/);
  assert.match(step5Text, /ERG/);
  assert.match(step5Text, /220 W/);
  assert.match(step5Text, /Rad sicher in der Rolle eingespannt, Umfeld frei\./);
  assert.ok(await page.locator('#start-go-btn').isDisabled());
  await page.locator('#start-confirm').check();
  assert.ok(await page.locator('#start-go-btn').isEnabled());
  await checkNoHorizontalOverflow(page, 'tablet-rad-step5');
  await page.locator('#start-go-btn').scrollIntoViewIfNeeded();
  await saveShot(page, 'rad_start_start.png');

  // START -> #/3d
  await page.locator('#start-go-btn').click();
  await page.waitForFunction(() => location.hash === '#/3d', null, { timeout: 20000 });
  await page.waitForFunction(() => window.__ready === true && Boolean(document.querySelector('.s3d-hud')), null, { timeout: 60000 });
  const runningBike = await waitSnapshot((s) => s.state === 'running' && s.sport === 'bike', 'bike running');
  assert.equal(runningBike.sport, 'bike');

  await api('/api/sim/trainer/console', { power_w: 180, cadence_rpm: 90 });
  await page.mouse.move(400, 300);
  await page.waitForFunction(() => {
    const spNode = document.querySelector('[data-metric="speed"]');
    const sp = spNode?.querySelector('.s3d-hud-value')?.textContent?.trim() || '';
    const labels = Array.from(spNode?.querySelectorAll('.s3d-hud-label') || []);
    const hasSoll = labels.some((el) => !el.hidden && (el.textContent || '').includes('Soll'));
    const cad = document.querySelector('[data-metric="pace"] .s3d-hud-value')?.textContent || '';
    const band = document.querySelector('.s3d-hud-link-band')?.textContent || '';
    const powerNum = Number(sp);
    return spNode?.dataset.sport === 'bike'
      && sp !== ''
      && Number.isFinite(powerNum)
      && powerNum > 0
      && hasSoll
      && cad.includes('90')
      && band.includes('Rolle verbunden');
  }, null, { timeout: 15000 });

  // Laufband-Elemente ausgeblendet, Rad-Bedienung sichtbar
  assert.equal(await page.locator('#s3d-walk-toggle:visible').count(), 0, 'Laufband-Tempotafel muss im Radtraining versteckt sein');
  assert.equal(await page.locator('.s3d-island:visible').count(), 0, 'Laufband-Insel-Modus muss im Radtraining versteckt sein');
  await wakeTools(page);
  assert.ok(await page.locator('.s3d-tools .bike-ctrl').isVisible(), 'Rad-Bedienleiste muss in 3D sichtbar sein');
  await delay(500);
  await wakeTools(page);
  await saveShot(page, 'rad_3d_erg.png');

  // ERG -> Steigung, Gang + (Button), Gang − (Tastatur „-“)
  await wakeTools(page);
  await page.locator('.s3d-tools .bike-ctrl button', { hasText: 'Steigung' }).click();
  await waitSnapshot((s) => s.bike?.mode === 'sim' && s.bike?.gear === 12, 'bike sim gear 12');
  await page.waitForSelector('[data-metric="gear"]:not([hidden])', { timeout: 10000 });
  await wakeTools(page);
  await page.locator('.s3d-tools .bike-ctrl button', { hasText: 'Gang +' }).click();
  await waitSnapshot((s) => s.bike?.gear === 13, 'bike gear 13');
  await page.waitForFunction(() => {
    const v = document.querySelector('.bike-gear-val')?.textContent || '';
    const btn = document.querySelector('.s3d-tools .bike-ctrl .bike-gear button');
    return v.includes('13/24') && btn && !btn.disabled;
  }, null, { timeout: 10000 });
  await page.keyboard.press('Minus');
  await waitSnapshot((s) => s.bike?.gear === 12, 'bike gear 12 via Minus');
  await api('/api/sim/trainer/console', { power_w: 180, cadence_rpm: 90 });
  await page.waitForFunction(() => {
    const sp = document.querySelector('[data-metric="speed"] .s3d-hud-value')?.textContent?.trim() || '';
    const n = Number(sp);
    return sp !== '' && Number.isFinite(n) && n > 0;
  }, null, { timeout: 10000 });
  await wakeTools(page);
  await delay(300);
  await wakeTools(page);
  await saveShot(page, 'rad_3d_sim.png');

  // Zurück auf ERG + ERG aus/an mit Rückfrage
  await wakeTools(page);
  await page.locator('.s3d-tools .bike-ctrl button', { hasText: 'ERG' }).click();
  await waitSnapshot((s) => s.bike?.mode === 'erg', 'bike mode erg');
  await wakeTools(page);
  await page.locator('.s3d-tools .s3d-erg-btn').click();
  await page.waitForFunction(() => document.querySelector('.s3d-tools .s3d-erg-btn')?.textContent === 'ERG: aus', null, { timeout: 10000 });
  await wakeTools(page);
  await page.locator('.s3d-tools .s3d-erg-btn').click();
  await page.waitForSelector('.s3d-erg-confirm:not(.hidden)', { timeout: 10000 });
  const ergConfirmText = await page.locator('.s3d-erg-confirm').textContent();
  assert.match(ergConfirmText, /Rad sicher in der Rolle eingespannt, Umfeld frei\?/);
  assert.equal((await api('/api/training')).erg_enabled, false, 'ERG darf vor Bestätigung nicht aktiviert sein');
  await page.locator('.s3d-erg-confirm button', { hasText: 'ERG einschalten' }).click();
  await waitSnapshot((s) => s.erg_enabled === true, 'erg re-enabled');

  // Wechsel zur Live-Seite
  await page.goto(`${base}/#/live`);
  await page.waitForSelector('.navlink[data-route="live"].active', { timeout: 15000 });
  await page.waitForFunction(() => document.querySelector('.values')?.textContent?.includes('Leistung W'), null, { timeout: 10000 });
  assert.ok(await page.locator('.bike-ctrl').isVisible(), 'Live-Seite muss Rad-Bedienung zeigen');
  assert.equal(await page.locator('.controls button:has-text("Tempo −0,5"):visible').count(), 0, 'Laufband-Tempotasten müssen im Radtraining ausgeblendet sein');
  await checkNoHorizontalOverflow(page, 'tablet-rad-live');
  await saveShot(page, 'rad_live.png');

  // Über UI STOP + Training beenden (damit die Fahrt in der Historie erscheint)
  await page.locator('#stop').click();
  await page.waitForSelector('#walk-finish:not([disabled])', { timeout: 15000 });
  await page.locator('#walk-finish').click();
  await page.waitForSelector('#walk-finish-yes', { timeout: 10000 });
  await page.locator('#walk-finish-yes').click();
  await waitSnapshot((s) => s.state === 'aborted' || s.state === 'finished', 'bike aborted after UI finish');

  // Historie: Filter Rad, Badge & Detailseite ohne Pace
  await page.goto(`${base}/#/historie/rad-tester`);
  await page.waitForSelector('#history-sport', { timeout: 15000 });
  await page.locator('#history-sport').selectOption('bike');
  await page.waitForSelector('.sport-tag.bike', { timeout: 15000 });
  await page.locator('a.card:has(.sport-tag.bike)').first().click();
  await page.waitForSelector('.bike-stats', { timeout: 15000 });
  const detailText = await page.locator('.view').innerText();
  assert.doesNotMatch(detailText, /Ø Pace min\/km/, 'Rad-Detailansicht darf keine Lauf-Pace anzeigen');
  assert.match(detailText, /Ø Leistung/);

  // Schatzkarte & Abzeichen mit ?sport=bike
  await page.goto(`${base}/#/karte?sport=bike`);
  await page.waitForSelector('#karte-sport', { timeout: 15000 });
  assert.equal(await page.locator('#karte-sport').inputValue(), 'bike');
  await page.waitForSelector('.karte-badges', { timeout: 15000 });

  await ctxTablet.close();

  // ==================================================================
  // 5) Smartphone quer (844×390): Freies Fahren + Ziel-Watt +10/−5 + 3D
  // ==================================================================
  const ctxPhone = await browser.newContext({
    viewport: { width: 844, height: 390 },
    deviceScaleFactor: 2,
    isMobile: true,
    hasTouch: true,
    locale: 'de-DE',
  });
  await ctxPhone.addInitScript(() => {
    localStorage.setItem('myrun3d.phone_active', '1');
    localStorage.setItem('myrun3d.quality', 'niedrig');
  });
  const phone = await ctxPhone.newPage();
  attachErrorCollector(phone, errors, 'phone-bike');

  await phone.goto(`${base}/#/start`);
  await phone.waitForSelector('[data-step="1"]', { timeout: 15000 });
  await phone.locator('[data-user="rad-tester"]').click();
  await phone.waitForSelector('[data-step="2"]', { timeout: 10000 });
  await phone.locator('[data-sport="bike"]').click();
  await checkNoHorizontalOverflow(phone, 'phone-rad-step2');
  await saveShot(phone, 'rad_phone_start.png');

  await phone.locator('[data-step="2"] .start-nav button', { hasText: 'Weiter' }).click();
  await phone.waitForSelector('[data-step="3"]', { timeout: 10000 });
  await phone.locator('[data-what="walk"]').click();
  await phone.waitForFunction(() => document.getElementById('course-walk') && !document.getElementById('start-to-device')?.disabled, null, { timeout: 15000 });
  await phone.locator('#start-to-device').click();
  await phone.waitForFunction(() => document.querySelector('.start-ready-banner')?.textContent?.includes('Rolle bereit') && !document.getElementById('start-to-confirm')?.disabled, null, { timeout: 20000 });
  await phone.locator('#start-to-confirm').click();
  await phone.waitForSelector('#start-confirm', { timeout: 10000 });
  await phone.locator('#start-confirm').check();
  await phone.locator('#start-go-btn').click();
  await phone.waitForFunction(() => location.hash === '#/3d', null, { timeout: 20000 });
  await phone.waitForFunction(() => window.__ready === true && Boolean(document.querySelector('.s3d-hud')), null, { timeout: 60000 });
  await waitSnapshot((s) => s.state === 'running' && s.sport === 'bike' && Boolean(s.course_walk), 'phone bike free ride');

  await api('/api/sim/trainer/console', { power_w: 160, cadence_rpm: 82 });
  // Freies Fahren startet im Steigungsmodus; ±W gibt es nur in ERG.
  await waitSnapshot((s) => s.bike?.mode === 'sim' && s.bike?.target_power_w == null, 'phone free ride startet in Steigung');
  await wakeTools(phone);
  await phone.waitForSelector('.s3d-tools:not(.is-hidden) .bike-ctrl .bike-mode', { timeout: 5000 });
  assert.equal(await phone.locator('.s3d-tools .bike-ctrl .bike-power').count(), 0, '±W nur in ERG');
  await phone.locator('.s3d-tools .bike-ctrl .bike-mode button', { hasText: 'ERG' }).click();
  // Wechsel nach ERG übernimmt die gemessene Leistung (160 W, auf 5 W gerundet)
  await waitSnapshot((s) => s.bike?.mode === 'erg' && s.bike?.target_power_w === 160, 'phone ERG-Startziel = gemessene Leistung');
  await wakeTools(phone);
  await phone.waitForSelector('.s3d-tools:not(.is-hidden) .bike-ctrl .bike-power', { timeout: 5000 });
  await phone.locator('.s3d-tools .bike-ctrl button', { hasText: '+10' }).click();
  await waitSnapshot((s) => s.bike?.target_power_w === 170, 'phone target power +10');
  await phone.waitForFunction(() => {
    const v = document.querySelector('.bike-power-val')?.textContent || '';
    const btn = document.querySelector('.s3d-tools .bike-ctrl .bike-power button');
    return v.includes('170 W') && btn && !btn.disabled;
  }, null, { timeout: 10000 });
  await wakeTools(phone);
  await phone.locator('.s3d-tools .bike-ctrl button', { hasText: '−5' }).click();
  await waitSnapshot((s) => s.bike?.target_power_w === 165, 'phone target power -5');
  await checkNoHorizontalOverflow(phone, 'phone-rad-3d');
  await wakeTools(phone);
  await saveShot(phone, 'rad_phone_3d.png');

  await stopAndFinish('bike');
  await ctxPhone.close();

  // ==================================================================
  // 6) Laufen unverändert (Kurzdurchlauf)
  // ==================================================================
  const ctxRun = await browser.newContext({
    viewport: { width: 1280, height: 800 },
    deviceScaleFactor: 1,
    locale: 'de-DE',
  });
  await ctxRun.addInitScript(() => {
    localStorage.setItem('myrun3d.quality', 'niedrig');
  });
  const runPage = await ctxRun.newPage();
  attachErrorCollector(runPage, errors, 'tablet-run');
  await runPage.goto(`${base}/#/start`);
  await runPage.waitForSelector('[data-step="1"]', { timeout: 15000 });
  await runPage.locator('[data-user="rad-tester"]').click();
  await runPage.waitForSelector('[data-step="2"]', { timeout: 10000 });
  assert.equal(await runPage.locator('[data-sport="run"]').getAttribute('aria-pressed'), 'true');
  await runPage.locator('[data-step="2"] .start-nav button', { hasText: 'Weiter' }).click();
  await runPage.waitForSelector('input[name="start-wk"][value="lauf-demo"]', { timeout: 15000 });
  await runPage.locator('input[name="start-wk"][value="lauf-demo"]').check();
  await runPage.waitForFunction(() => !document.getElementById('start-to-device')?.disabled, null, { timeout: 15000 });
  await runPage.locator('#start-to-device').click();
  await runPage.waitForFunction(() => document.querySelector('.start-ready-banner')?.textContent?.includes('Laufband bereit') && !document.getElementById('start-to-confirm')?.disabled, null, { timeout: 20000 });
  await runPage.locator('#start-to-confirm').click();
  await runPage.waitForSelector('[data-step="5"]', { timeout: 10000 });
  assert.match(await runPage.locator('[data-step="5"]').innerText(), /Not-Stopp-Schlüssel/);
  await runPage.locator('#start-confirm').check();
  await runPage.locator('#start-go-btn').click();
  await runPage.waitForFunction(() => location.hash === '#/3d', null, { timeout: 20000 });
  await runPage.waitForFunction(() => window.__ready === true && Boolean(document.querySelector('.s3d-hud')), null, { timeout: 60000 });
  await runPage.waitForFunction(() => document.querySelector('.s3d-hud-link-band')?.textContent?.includes('Band verbunden'), null, { timeout: 15000 });
  assert.equal(await runPage.locator('.s3d-tools .bike-ctrl:visible').count(), 0, 'Im Laufen darf keine Rad-Bedienleiste sichtbar sein');
  await waitSnapshot((s) => s.state === 'running' && s.sport === 'run', 'run running');
  await stopAndFinish('run');
  await ctxRun.close();

  assert.deepEqual(errors, [], `Konsolen-/Seitenfehler aufgetreten: ${JSON.stringify(errors)}`);
  console.log('OK: Rad-UI Sichtprüfung (Profil, Rolle, FTP-Hinweis, Startablauf, 3D-HUD/Figur, ERG/Steigung, Live, Historie, Karte, Smartphone, Laufen) bestanden');
} catch (e) {
  console.error(logs);
  throw e;
} finally {
  if (browser) await browser.close();
  sim.kill('SIGTERM');
  await delay(500);
  await fs.rm(data, { recursive: true, force: true });
}
