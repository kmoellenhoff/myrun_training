// Sichtprüfung für die Rad-Oberfläche mit Simulator und Chromium (Playwright).
// Prüft: Profilfelder (FTP, Gewicht), Einstellungen -> Rolle (Suchen, Merken, Verbinden, Messwerte),
// FTP-Hinweis & Freies Fahren ohne FTP, Startablauf Rad (% FTP + Rollensuche), 3D mit Rad-HUD & Radfigur,
// ERG <-> Steigung, großes +/− (Fläche & Tasten, gehaltene Taste = ein Schritt) für Intensität, Gang und Zielleistung,
// ERG aus/an mit Rad-Rückfrage, Live-Seite, Historie, Inselkarte, Überdeckungsfreiheit des +/− (Desktop, Tablet,
// Smartphone quer) sowie unveränderten Lauf-Kurzdurchlauf.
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

function overlaps(a, b) {
  if (!a || !b) return false;
  return a.left < b.right - 1 && a.right > b.left + 1 && a.top < b.bottom - 1 && a.bottom > b.top + 1;
}

async function rectOf(p, selector) {
  return p.evaluate((sel) => {
    const el = document.querySelector(sel);
    if (!el) return null;
    const st = getComputedStyle(el);
    if (st.display === 'none' || st.visibility === 'hidden' || Number(st.opacity) === 0) return null;
    const r = el.getBoundingClientRect();
    if (r.width === 0 || r.height === 0) return null;
    return { left: r.left, top: r.top, right: r.right, bottom: r.bottom, width: r.width, height: r.height };
  }, selector);
}

function assertNoOverlap(label, nameA, a, nameB, b) {
  assert.ok(
    !overlaps(a, b),
    `${label}: Überlappung zwischen ${nameA} (${JSON.stringify(a)}) und ${nameB} (${JSON.stringify(b)})`,
  );
}

async function assertStopUnobstructed(p, label) {
  const ok = await p.evaluate(() => {
    const btn = document.getElementById('stop');
    if (!btn) return false;
    const r = btn.getBoundingClientRect();
    if (r.width < 40 || r.height < 30) return false;
    const hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
    return hit === btn || btn.contains(hit);
  });
  assert.ok(ok, `STOP-Knopf verdeckt oder nicht sichtbar (${label})`);
}

async function assertBikeLimitsHeader(p, label) {
  await p.waitForFunction(() => {
    const el = document.getElementById('limits');
    if (!el) return false;
    const t = el.textContent || '';
    return !t.includes('Tempo max.') && !t.includes('Grenzen:') && t.includes('SIMULATOR');
  }, null, { timeout: 10000 });
  const text = await p.locator('#limits').innerText();
  assert.doesNotMatch(text, /Tempo max\.|Grenzen:/, `${label}: Rad-Kopfzeile darf keine Laufband-Grenzen zeigen (${text})`);
  assert.match(text, /SIMULATOR/, `${label}: SIMULATOR-Kennzeichnung fehlt (${text})`);
  const snap = await api('/api/training');
  if (Number.isFinite(snap?.bike?.max_power_w) && snap.bike.max_power_w > 0) {
    assert.match(text, new RegExp(`Rolle:\\s*bis\\s+${Math.round(snap.bike.max_power_w)}\\s+W`), `${label}: Rollen-Grenze fehlt (${text})`);
  }
}

async function assertRunLimitsHeader(p, label) {
  await p.waitForFunction(() => {
    const t = document.getElementById('limits')?.textContent || '';
    return t.includes('Grenzen: Tempo max.') && t.includes('SIMULATOR');
  }, null, { timeout: 10000 });
  const text = await p.locator('#limits').innerText();
  assert.doesNotMatch(text, /Rolle:/, `${label}: Lauf-Kopfzeile darf keine Rollen-Grenzen zeigen (${text})`);
}

async function assertPhoneBikeLayout(p, label, { withGhost = false, withJunc = false } = {}) {
  await checkNoHorizontalOverflow(p, label);
  await assertStopUnobstructed(p, label);
  const rTools = await rectOf(p, '.s3d-tools');
  assert.ok(rTools && rTools.height <= 42, `${label}: Werkzeugleiste sollte einzeilig sein (height=${rTools?.height})`);
  const leftBox = await rectOf(p, '.s3d-hud-left');
  const rightBox = await rectOf(p, '.s3d-hud-right');
  const mapBox = await rectOf(p, '.s3d-minimap');
  const stopBox = await rectOf(p, '.stopbar');
  const juncBox = await rectOf(p, '.s3d-junc');
  const ghostBox = await rectOf(p, '.s3d-ghost-badge');
  assert.ok(leftBox && rightBox && stopBox, `${label}: Grundelemente fehlen`);
  if (withJunc) assert.ok(juncBox, `${label}: Kreuzungsauswahl (.s3d-junc) nicht sichtbar`);
  if (withGhost) assert.ok(ghostBox, `${label}: Geist-Feld (.s3d-ghost-badge) nicht sichtbar`);

  for (const metricSel of ['[data-metric="speed"]', '[data-metric="pace"]', '[data-metric="incline"]', '[data-metric="gear"]', '[data-metric="hr"]', '.s3d-hud-stats']) {
    const tile = await rectOf(p, `.s3d-hud-left ${metricSel}`);
    if (!tile) continue;
    assert.ok(tile.right <= leftBox.right + 1.5, `${label}: Kachel ${metricSel} ragt aus .s3d-hud-left heraus (${tile.right} > ${leftBox.right})`);
    if (juncBox) assertNoOverlap(label, metricSel, tile, '.s3d-junc', juncBox);
    assertNoOverlap(label, metricSel, tile, '.s3d-tools', rTools);
    assertNoOverlap(label, metricSel, tile, '.stopbar', stopBox);
  }
  const rStats = await rectOf(p, '.s3d-hud-stats');
  assert.ok(rStats, `${label}: Statistikzeile (.s3d-hud-stats) muss am Rad-Smartphone sichtbar sein`);
  assert.ok(rStats.height <= 26, `${label}: Statistikzeile am Smartphone quer muss einzeilig sein (height=${rStats.height})`);
  const compact = (await p.locator('.s3d-hud-stats-compact').textContent()) || '';
  assert.match(compact, /Ø /, `${label}: Rad-Statistikzeile erwartet Ø-Wert (${compact})`);
  assert.doesNotMatch(compact, /HF 0|min\/km/, `${label}: unerwarteter Inhalt in Rad-Statistikzeile (${compact})`);
  assertNoOverlap(label, '.s3d-hud-left', leftBox, '.s3d-junc', juncBox);
  assertNoOverlap(label, '.s3d-hud-right', rightBox, '.s3d-junc', juncBox);
  assertNoOverlap(label, '.s3d-tools', rTools, '.s3d-junc', juncBox);
  assertNoOverlap(label, '.s3d-minimap', mapBox, '.s3d-junc', juncBox);
  assertNoOverlap(label, '.stopbar', stopBox, '.s3d-junc', juncBox);
  assertNoOverlap(label, '.s3d-hud-left', leftBox, '.s3d-tools', rTools);
  assertNoOverlap(label, '.s3d-hud-right', rightBox, '.s3d-tools', rTools);
  assertNoOverlap(label, '.s3d-minimap', mapBox, '.s3d-tools', rTools);
  assertNoOverlap(label, '.stopbar', stopBox, '.s3d-tools', rTools);
  assertNoOverlap(label, '.s3d-hud-right', rightBox, '.s3d-minimap', mapBox);
  assertNoOverlap(label, '.stopbar', stopBox, '.s3d-minimap', mapBox);
  if (ghostBox) {
    assertNoOverlap(label, '.s3d-ghost-badge', ghostBox, '.s3d-hud-left', leftBox);
    assertNoOverlap(label, '.s3d-ghost-badge', ghostBox, '.s3d-hud-right', rightBox);
    assertNoOverlap(label, '.s3d-ghost-badge', ghostBox, '.s3d-junc', juncBox);
    assertNoOverlap(label, '.s3d-ghost-badge', ghostBox, '.s3d-minimap', mapBox);
    assertNoOverlap(label, '.s3d-ghost-badge', ghostBox, '.s3d-tools', rTools);
  }
  await assertPlusMinusClear(p, label);      // großes +/−: mind. 64 px, keine Überdeckung
}

// Das große +/−: Flächen mindestens 64 px, keine Überdeckung von HUD-Kacheln, Kreuzungswahl, Minikarte, Werkzeugleiste, Geist-Feld, STOP-Leiste.
async function assertPlusMinusClear(p, label, { minSize = 64 } = {}) {
  const pm = await rectOf(p, '.s3d-box .pm');
  const plus = await rectOf(p, '.s3d-box .pm-plus');
  const minus = await rectOf(p, '.s3d-box .pm-minus');
  assert.ok(pm && plus && minus, `${label}: +/− nicht sichtbar`);
  assert.ok(plus.width >= minSize - 0.5 && plus.height >= minSize - 0.5 && minus.width >= minSize - 0.5 && minus.height >= minSize - 0.5,
    `${label}: Flächen kleiner als ${minSize} px (${plus.width}×${plus.height}, ${minus.width}×${minus.height})`);
  const box = await rectOf(p, '.s3d-box');
  for (const r of [plus, minus]) {
    assert.ok(r.left >= box.left - 0.5 && r.right <= box.right + 0.5 && r.top >= box.top - 0.5 && r.bottom <= box.bottom + 0.5, `${label}: +/− ragt aus der 3D-Ansicht`);
  }
  const val = await rectOf(p, '.s3d-box .pm-val');
  for (const sel of ['.s3d-hud-left', '.s3d-hud-right', '.s3d-hud-bottom', '.s3d-junc', '.s3d-minimap', '.s3d-tools', '.s3d-ghost-badge', '.stopbar']) {
    const other = await rectOf(p, sel);
    for (const [name, r] of [['.pm-plus', plus], ['.pm-minus', minus], ['.pm-val', val]]) {
      if (other && r) assertNoOverlap(label, name, r, sel, other);
    }
  }
  const tiles = await p.evaluate(() => Array.from(document.querySelectorAll('.s3d-hud .s3d-hud-panel, .s3d-hud .s3d-hud-badge')).filter((el) => {
    const st = getComputedStyle(el);
    return !el.closest('[hidden]') && st.display !== 'none' && st.visibility !== 'hidden' && Number(st.opacity) > 0.05 && el.getBoundingClientRect().width > 0;
  }).map((el) => { const r = el.getBoundingClientRect(); return { left: r.left, top: r.top, right: r.right, bottom: r.bottom }; }));
  assert.ok(tiles.length > 0, `${label}: keine HUD-Kacheln gefunden`);
  for (const t of tiles) for (const [name, r] of [['.pm-plus', plus], ['.pm-minus', minus], ['.pm-val', val]]) assertNoOverlap(label, name, r, 'HUD-Kachel', t);
  await assertStopUnobstructed(p, label);
}

// Wartet, bis das +/− wieder bereit ist (laufende Anfrage beendet); Drücke währenddessen werden absichtlich verworfen.
const pmIdle = (p) => p.waitForFunction(() => document.querySelector('.pm') && !document.querySelector('.pm.is-busy'), null, { timeout: 10000 });

// Taste gedrückt halten (Playwright sendet dann keydown mit repeat=true): genau ein Schritt.
async function holdKey(p, key, times = 4) {
  for (let i = 0; i < times; i++) await p.keyboard.down(key);
  await p.keyboard.up(key);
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
  await assertRunLimitsHeader(page, 'tablet-idle-limits');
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

  // Rolle trennen und vergessen: im Simulator gilt danach automatisch die simulierte Rolle (kein Suchen/Merken nötig)
  await page.locator('#trainer-disconnect-btn').click();
  await page.waitForFunction(() => document.querySelector('#trainer-forget-btn') && !document.querySelector('#trainer-forget-btn').disabled, null, { timeout: 10000 });
  page.once('dialog', (d) => d.accept());
  await page.locator('#trainer-forget-btn').click();
  await page.waitForFunction(() => document.querySelector('.settings-panel')?.textContent?.includes('Simulierte Rolle (automatisch)'), null, { timeout: 10000 });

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
  await page.waitForSelector('.bike-ftp-missing a[href="#/einstellungen/nutzer?from=start"]', { timeout: 15000 });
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
  assert.match(await page.locator('[data-what="walk"]').innerText(), /Freies Fahren/);
  assert.doesNotMatch(await page.locator('[data-what="walk"]').innerText(), /Strecke ablaufen/);
  await page.locator('[data-what="library"]').click();
  const ftpRadio = page.locator('input[name="start-wk"][value="rad-ftp-demo"]');
  await ftpRadio.waitFor({ timeout: 15000 });
  await ftpRadio.check();
  await page.waitForFunction(() => {
    const pv = document.getElementById('start-training-preview')?.textContent || '';
    const btn = document.getElementById('start-to-device');
    return pv.includes('% FTP') && pv.includes('W') && btn && !btn.disabled;
  }, null, { timeout: 15000 });
  const ghostChoice = page.locator('.ghost-choice:visible');
  await ghostChoice.waitFor({ timeout: 10000 });
  assert.equal(await ghostChoice.locator('option[value=best]').textContent(), 'Beste Fahrt');
  assert.equal(await ghostChoice.locator('option[value=last]').textContent(), 'Letzte Fahrt');
  assert.match(await ghostChoice.innerText(), /Der Geist fährt/);
  assert.doesNotMatch(await ghostChoice.innerText(), /Geister-Läufer|Bester Lauf|Letzter Lauf/);
  await ghostChoice.locator('select[id$="-mode"]').selectOption('best');
  await page.waitForFunction(() => /Vergleichsfahrt|frühere Fahrt|Beste Fahrt auf/.test(document.querySelector('.ghost-choice [role=status]')?.textContent || ''), null, { timeout: 10000 });
  assert.doesNotMatch(await ghostChoice.locator('[role=status]').innerText(), /Vergleichslauf|früherer Lauf|gelaufene/);
  await ghostChoice.locator('select[id$="-mode"]').selectOption('off');
  await checkNoHorizontalOverflow(page, 'tablet-rad-step3');
  await saveShot(page, 'rad_start_training.png');

  // Schritt 4: im Simulator verbindet die simulierte Rolle automatisch, ohne Suchen und Merken
  await page.locator('#start-to-device').click();
  await page.waitForSelector('[data-step="4"]', { timeout: 10000 });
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
  await assertBikeLimitsHeader(page, 'tablet-rad-step5');
  await checkNoHorizontalOverflow(page, 'tablet-rad-step5');
  await page.locator('#start-go-btn').scrollIntoViewIfNeeded();
  await saveShot(page, 'rad_start_start.png');

  // START -> #/3d
  await page.locator('#start-go-btn').click();
  await page.waitForFunction(() => location.hash === '#/3d', null, { timeout: 20000 });
  await page.waitForFunction(() => window.__ready === true && Boolean(document.querySelector('.s3d-hud')), null, { timeout: 60000 });
  const runningBike = await waitSnapshot((s) => s.state === 'running' && s.sport === 'bike', 'bike running');
  assert.equal(runningBike.sport, 'bike');
  await assertBikeLimitsHeader(page, 'tablet-rad-3d');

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

  // Laufband-Elemente ausgeblendet, Rad-Bedienung sichtbar, Desktop-Leiste ohne „Mehr“-Menü
  assert.equal(await page.locator('#s3d-walk-toggle:visible').count(), 0, 'Laufband-Tempotafel muss im Radtraining versteckt sein');
  assert.equal(await page.locator('.s3d-island:visible').count(), 0, 'Laufband-Insel-Modus muss im Radtraining versteckt sein');
  await wakeTools(page);
  assert.ok(await page.locator('.s3d-tools .bike-ctrl').isVisible(), 'Rad-Bedienleiste muss in 3D sichtbar sein');
  assert.equal(await page.locator('.s3d-tools .s3d-more:visible').count(), 0, 'Auf Desktop/Tablet darf das Smartphone-Menü Mehr nicht sichtbar sein');
  assert.ok(await page.locator('.s3d-tools button', { hasText: 'Kamera' }).isVisible(), 'Kamera-Knopf muss auf Desktop/Tablet direkt in der Leiste liegen');
  await delay(500);
  await wakeTools(page);
  await saveShot(page, 'rad_3d_erg.png');

  // Workout im ERG: großes +/− = Intensität ±5 % (kein Gang); Kennzahlen, Beschriftung, Überdeckungsfreiheit
  await waitSnapshot((s) => s.bike?.mode === 'erg' && s.bike?.effective_mode === 'erg' && s.bike?.erg_offset_pct === 0, 'bike ERG Intensität 0');
  await page.waitForSelector('.s3d-box .pm:not([hidden])', { timeout: 10000 });
  assert.equal(await page.locator('.s3d-tools .bike-ctrl .bike-intensity').count(), 0, 'alte Intensitäts-Knöpfe müssen entfernt sein');
  assert.equal(await page.locator('.s3d-tools .bike-ctrl .bike-power').count(), 0, 'alte ±W-Knöpfe müssen entfernt sein');
  assert.equal(await page.locator('.s3d-tools .bike-ctrl .bike-gear').count(), 0, 'alte Gang-Knöpfe müssen entfernt sein');
  assert.ok((await page.locator('.s3d-box .pm-val').innerText()).includes('Intensität ±0 %'), 'Intensität ±0 % angezeigt');
  assert.equal(await page.locator('.s3d-box .pm-plus .pm-cap').innerText(), '5 %');
  assert.equal(await page.locator('.s3d-box .pm-minus .pm-cap').innerText(), '5 %');
  assert.equal(await page.locator('.s3d-box .pm-plus').getAttribute('aria-label'), 'Intensität um 5 Prozent erhöhen');
  assert.equal(await page.locator('.s3d-box .pm-minus').getAttribute('aria-label'), 'Intensität um 5 Prozent senken');
  await assertPlusMinusClear(page, 'tablet-rad-3d-pm-erg');
  await pmIdle(page);
  await page.locator('.s3d-box .pm-plus').click();
  await waitSnapshot((s) => s.bike?.erg_offset_pct === 5 && s.bike?.gear === 12, 'bike Intensität +5 %');
  await page.waitForFunction(() => (document.querySelector('.s3d-box .pm-val')?.textContent || '').includes('Intensität +5 %'), null, { timeout: 10000 });
  await pmIdle(page);
  await page.keyboard.press('Minus');
  await waitSnapshot((s) => s.bike?.erg_offset_pct === 0, 'bike Intensität 0 via Minus');
  // Taste PageUp wirkt einmal; gehaltene Taste (Wiederholung) ebenfalls nur einmal
  await pmIdle(page);
  await page.keyboard.press('PageUp');
  await waitSnapshot((s) => s.bike?.erg_offset_pct === 5, 'bike Intensität +5 % via PageUp');
  await pmIdle(page);
  await holdKey(page, 'PageDown', 5);
  await waitSnapshot((s) => s.bike?.erg_offset_pct === 0, 'bike Intensität 0 via gehaltenem PageDown');
  await delay(900);
  assert.equal((await api('/api/training')).bike.erg_offset_pct, 0, 'gehaltene Taste darf nur einen Schritt auslösen');
  // Pfeiltasten gehören der Kreuzungswahl und dürfen nichts verstellen
  await page.keyboard.press('ArrowUp');
  await page.keyboard.press('ArrowDown');
  await delay(500);
  assert.equal((await api('/api/training')).bike.erg_offset_pct, 0, 'Pfeiltasten dürfen nicht verstellen');

  // ERG -> Steigung, Gang + (Fläche), Gang − (Tastatur „-“)
  await wakeTools(page);
  await page.locator('.s3d-tools .bike-ctrl button', { hasText: 'Steigung' }).click();
  await waitSnapshot((s) => s.bike?.mode === 'sim' && s.bike?.gear === 12, 'bike sim gear 12');
  await page.waitForSelector('[data-metric="gear"]:not([hidden])', { timeout: 10000 });
  await page.waitForFunction(() => (document.querySelector('.s3d-box .pm-plus .pm-cap')?.textContent || '') === 'Gang', null, { timeout: 10000 });
  assert.equal(await page.locator('.s3d-box .pm-plus').getAttribute('aria-label'), 'Gang hoch');
  assert.equal(await page.locator('.s3d-box .pm-minus').getAttribute('aria-label'), 'Gang runter');
  await assertPlusMinusClear(page, 'tablet-rad-3d-pm-gear');
  await pmIdle(page);
  await page.locator('.s3d-box .pm-plus').click();
  await waitSnapshot((s) => s.bike?.gear === 13, 'bike gear 13');
  await page.waitForFunction(() => (document.querySelector('.s3d-box .pm-val')?.textContent || '').includes('Gang 13/24'), null, { timeout: 10000 });
  await pmIdle(page);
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
  await assertBikeLimitsHeader(page, 'tablet-rad-3d-sim');
  const radStatsBox = await rectOf(page, '.s3d-hud-stats');
  assert.ok(radStatsBox, 'Rad 3D: Statistikzeile (.s3d-hud-stats) muss sichtbar sein');
  const radStatsText = (await page.locator('.s3d-hud-stats-full').textContent()) || '';
  assert.match(radStatsText, /Ø \d+,\d km\/h/, `Rad 3D: Ø-Tempo fehlt (${radStatsText})`);
  assert.match(radStatsText, /Ø \d+ W/, `Rad 3D: Ø-Leistung fehlt (${radStatsText})`);
  assert.doesNotMatch(radStatsText, /HF|min\/km/, `Rad 3D: kein HF ohne Gurt und keine Lauf-Pace (${radStatsText})`);
  await saveShot(page, 'rad_3d_sim.png');
  // Tablet (1024×768): Flächen etwas kleiner, aber ohne Überdeckung
  await page.setViewportSize({ width: 1024, height: 768 });
  await delay(900);
  await wakeTools(page);
  await assertPlusMinusClear(page, 'tablet-1024x768-rad-3d-pm');
  await saveShot(page, 'rad_3d_tablet.png');
  await page.setViewportSize({ width: 1280, height: 800 });
  await delay(900);

  // Zurück auf ERG + ERG aus/an mit Rückfrage
  await wakeTools(page);
  await page.locator('.s3d-tools .bike-ctrl button', { hasText: 'ERG' }).click();
  await waitSnapshot((s) => s.bike?.mode === 'erg', 'bike mode erg');
  await wakeTools(page);
  await page.locator('.s3d-tools .s3d-erg-btn').click();
  await page.waitForFunction(() => document.querySelector('.s3d-tools .s3d-erg-btn')?.textContent === 'ERG: aus', null, { timeout: 10000 });
  await page.waitForSelector('.s3d-box .pm', { state: 'hidden', timeout: 10000 });      // ERG aus: nichts zu verstellen, +/− ausgeblendet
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
  await assertBikeLimitsHeader(page, 'tablet-rad-live');
  const liveStatLabels = await page.locator('.val.statcell:not(.hidden) .k').allTextContents();
  assert.ok(liveStatLabels.includes('Ø Tempo km/h'), `Rad Live: Ø Tempo fehlt (${JSON.stringify(liveStatLabels)})`);
  assert.ok(liveStatLabels.includes('Ø Leistung W'), `Rad Live: Ø Leistung fehlt (${JSON.stringify(liveStatLabels)})`);
  assert.ok(!liveStatLabels.includes('Ø HF bpm'), `Rad Live: ohne Gurt darf Ø HF nicht erscheinen (${JSON.stringify(liveStatLabels)})`);
  assert.ok(await page.locator('.bike-ctrl').isVisible(), 'Live-Seite muss Rad-Bedienung zeigen');
  const botsNote = page.locator('.bots-card .bots-note');
  assert.match(await page.locator('.bots-card > summary').innerText(), /Mitfahrer \(Bots\)/);
  assert.equal(await page.locator('.bots-card [role=radiogroup]').getAttribute('aria-label'), 'Anzahl der Mitfahrer');
  assert.match(await botsNote.textContent(), /Bots fahren/);
  assert.doesNotMatch(await botsNote.textContent(), /Bots laufen/);
  const banterText = await page.locator('.banter-line .banter-text').textContent();
  assert.doesNotMatch(banterText, /Sprüche erscheinen beim Laufen/);
  assert.equal(await page.locator('.controls button:has-text("Tempo −0,5"):visible').count(), 0, 'Laufband-Tempotasten müssen im Radtraining ausgeblendet sein');
  assert.equal(await page.locator('.bike-ctrl button:has-text("Gang")').count(), 0, 'alte Gang-Knöpfe müssen auch in Live entfernt sein');
  await page.waitForSelector('.pm-live:not([hidden])', { timeout: 10000 });
  const livePm = await rectOf(page, '.pm-live .pm-plus');
  const liveVals = await rectOf(page, '.values');
  assert.ok(livePm && livePm.width >= 80 && livePm.height >= 80, `Live: +/− mindestens 80 px am Desktop (${JSON.stringify(livePm)})`);
  assert.ok(livePm.top >= liveVals.top && livePm.top < liveVals.bottom, 'Live: +/− direkt bei den großen Ziffern');
  assert.equal(await page.locator('.pm-live .pm-plus').getAttribute('aria-label'), 'Intensität um 5 Prozent erhöhen');
  await pmIdle(page);
  await page.locator('.pm-live .pm-plus').click();
  await waitSnapshot((s) => s.bike?.erg_offset_pct === 5, 'live bike Intensität +5 %');
  await page.waitForFunction(() => (document.querySelector('.pm-live .pm-val')?.textContent || '').includes('Intensität +5 %'), null, { timeout: 10000 });
  await pmIdle(page);
  await page.keyboard.press('PageDown');
  await waitSnapshot((s) => s.bike?.erg_offset_pct === 0, 'live bike Intensität 0 via PageDown');
  assert.equal(await page.locator('.pm').count(), 1, 'Live: genau ein +/− (nicht doppelt)');
  await checkNoHorizontalOverflow(page, 'tablet-rad-live');
  await saveShot(page, 'rad_live.png');

  // Über UI STOP + Training beenden (damit die Fahrt in der Historie erscheint)
  await page.locator('#stop').click();
  await page.waitForSelector('#walk-finish:not([disabled])', { timeout: 15000 });
  await page.locator('#walk-finish').click();
  await page.waitForSelector('#walk-finish-yes', { timeout: 10000 });
  const finishDialog = page.locator('[role=alertdialog][aria-label="Training beenden"]');
  assert.match(await finishDialog.innerText(), /Die Fahrt wird gespeichert/);
  assert.doesNotMatch(await finishDialog.innerText(), /Der Lauf|Weiter laufen/);
  assert.equal(await page.locator('#walk-finish-no').innerText(), 'Weiterfahren');
  await page.locator('#walk-finish-yes').click();
  await waitSnapshot((s) => s.state === 'aborted' || s.state === 'finished', 'bike aborted after UI finish');
  await page.waitForSelector('a:has-text("Fahrt in der Historie ansehen")', { timeout: 10000 });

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
  // 5) Smartphone quer (844×390 und 740×360): einzeilige Leiste, „Mehr“, ohne Überdeckung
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
  await phone.waitForSelector('.s3d-junc:not([hidden])', { timeout: 15000 });
  // Freies Fahren startet im Steigungsmodus: großes +/− = Gang; in ERG = Zielleistung ±5 %.
  await waitSnapshot((s) => s.bike?.mode === 'sim' && s.bike?.target_power_w == null, 'phone free ride startet in Steigung');
  await wakeTools(phone);
  await phone.waitForSelector('.s3d-tools:not(.is-hidden) .bike-ctrl .bike-mode', { timeout: 5000 });
  await phone.waitForFunction(() => (document.querySelector('.s3d-box .pm-plus .pm-cap')?.textContent || '') === 'Gang', null, { timeout: 10000 });
  await assertPlusMinusClear(phone, 'phone-rad-844x390-pm-gear');
  const gear0 = (await api('/api/training')).bike.gear;
  await pmIdle(phone);
  await phone.locator('.s3d-box .pm-plus').tap();
  await waitSnapshot((s) => s.bike?.gear === gear0 + 1, 'phone Gang + (Fläche)');
  await pmIdle(phone);
  await phone.locator('.s3d-box .pm-minus').tap();
  await waitSnapshot((s) => s.bike?.gear === gear0, 'phone Gang − (Fläche)');
  // Das Gelände verändert die simulierte Leistung laufend. Den Messwert unmittelbar vor
  // dem Moduswechsel setzen und die Übernahme durch den Trainer abwarten.
  await api('/api/sim/trainer/console', { power_w: 160, cadence_rpm: 82 });
  await waitSnapshot((s) => s.telemetry?.power_w === 160, 'phone gemessene Leistung 160 W');
  await phone.locator('.s3d-tools .bike-ctrl .bike-mode button', { hasText: 'ERG' }).click();
  // Wechsel nach ERG übernimmt die gemessene Leistung (160 W, auf 5 W gerundet)
  await waitSnapshot((s) => s.bike?.mode === 'erg' && s.bike?.target_power_w === 160, 'phone ERG-Startziel = gemessene Leistung');
  await wakeTools(phone);
  await phone.waitForFunction(() => (document.querySelector('.s3d-box .pm-plus')?.getAttribute('aria-label') || '') === 'Zielleistung um 5 Prozent erhöhen', null, { timeout: 10000 });
  assert.equal(await phone.locator('.s3d-tools .bike-ctrl .bike-power').count(), 0, 'alte ±W-Knöpfe müssen entfernt sein');
  assert.match(await phone.locator('.s3d-box .pm-val').innerText(), /160/);
  await assertPlusMinusClear(phone, 'phone-rad-844x390-pm-power');

  const basePowerW = (await api('/api/training')).bike?.target_power_w ?? 0;
  await pmIdle(phone);
  await phone.locator('.s3d-box .pm-plus').tap();
  const raised = await waitSnapshot((s) => (s.bike?.target_power_w ?? 0) > basePowerW, 'phone Zielleistung + (5 %)');
  assert.ok(raised.bike.target_power_w >= Math.round(basePowerW * 1.05) - 2 && raised.bike.target_power_w <= basePowerW * 1.05 + 2, `Zielleistung ≈ +5 % (${basePowerW} → ${raised.bike.target_power_w})`);
  await phone.waitForFunction((want) => (document.querySelector('.s3d-box .pm-val')?.textContent || '').includes(`${want} W`), raised.bike.target_power_w, { timeout: 10000 });
  await pmIdle(phone);
  await phone.locator('.s3d-box .pm-minus').tap();
  await waitSnapshot((s) => s.bike?.target_power_w === basePowerW, 'phone Zielleistung − (5 %)');

  // „Mehr“-Menü prüfen (Kamera, Qualität, Mitläufer, Klang, Sprüche, 3D aus)
  await wakeTools(phone);
  assert.equal(await phone.locator('.s3d-tools .s3d-more > summary:visible').count(), 1, 'Menü „Mehr“ muss im Rad-Smartphone-Querformat sichtbar sein');
  await phone.locator('.s3d-tools .s3d-more > summary').click();
  await phone.waitForSelector('.s3d-tools .s3d-more[open] .s3d-more-panel', { timeout: 5000 });
  assert.ok(await phone.locator('.s3d-more-panel button', { hasText: 'Kamera' }).isVisible(), 'Kamera im Mehr-Menü');
  assert.ok(await phone.locator('.s3d-more-panel #s3d-quality').isVisible(), 'Qualität im Mehr-Menü');
  assert.ok(await phone.locator('.s3d-more-panel button', { hasText: '3D aus' }).isVisible(), '3D aus im Mehr-Menü');
  assert.ok(await phone.locator('.s3d-more-panel summary', { hasText: 'Mitfahrer' }).isVisible(), 'Mitfahrer im Mehr-Menü');
  assert.equal(await phone.locator('.s3d-more-panel .bots-menu > summary').getAttribute('aria-label'), 'Einstellungen für Mitfahrer');
  assert.ok(await phone.locator('.s3d-more-panel summary', { hasText: 'Klang' }).isVisible(), 'Klang im Mehr-Menü');
  assert.ok(await phone.locator('.s3d-more-panel summary', { hasText: 'Sprüche' }).isVisible(), 'Sprüche im Mehr-Menü');
  assertNoOverlap('phone-rad-more-panel', '.s3d-more-panel', await rectOf(phone, '.s3d-more-panel'), '.stopbar', await rectOf(phone, '.stopbar'));
  await phone.locator('.s3d-tools .s3d-more > summary').click();
  await phone.waitForFunction(() => !document.querySelector('.s3d-tools .s3d-more')?.open, null, { timeout: 5000 });

  await wakeTools(phone);
  await assertPhoneBikeLayout(phone, 'phone-rad-844x390-erg', { withJunc: true });
  await saveShot(phone, 'rad_phone_3d.png');

  // Steigungsmodus bei 844×390 prüfen
  await wakeTools(phone);
  await phone.locator('.s3d-tools .bike-ctrl button', { hasText: 'Steigung' }).click();
  await waitSnapshot((s) => s.bike?.mode === 'sim', 'phone bike sim');
  await phone.waitForSelector('[data-metric="gear"]:not([hidden])', { timeout: 10000 });
  await wakeTools(phone);
  await assertPhoneBikeLayout(phone, 'phone-rad-844x390-sim');

  // Kleineres Smartphone quer (740×360): Steigung und ERG prüfen
  await phone.setViewportSize({ width: 740, height: 360 });
  await delay(650);
  await wakeTools(phone);
  await assertPhoneBikeLayout(phone, 'phone-rad-740x360-sim');
  await phone.locator('.s3d-tools .bike-ctrl button', { hasText: 'ERG' }).click();
  await waitSnapshot((s) => s.bike?.mode === 'erg', 'phone bike erg 740x360');
  await wakeTools(phone);
  await assertPhoneBikeLayout(phone, 'phone-rad-740x360-erg');

  await phone.goto(`${base}/#/live`);
  await stopAndFinish('bike');

  // Geist + Kreuzungswahl gemeinsam auf 740×360 und 844×390 prüfen
  await api('/api/training/load_course', {
    user: 'rad-tester',
    sport: 'bike',
    course3d: { kind: 'island_terrain', route_id: 'kuestenrunde', strength: 1 },
    ghost: { mode: 'pace', pace_s_per_km: 180 },
  });
  await api('/api/training/connect', {});
  await api('/api/training/start', { confirm: true });
  await waitSnapshot((s) => s.state === 'running' && s.sport === 'bike' && Boolean(s.ghost), 'phone bike ghost ride');
  await phone.goto(`${base}/#/3d`);
  await phone.waitForFunction(() => window.__ready === true && Boolean(document.querySelector('.s3d-hud')), null, { timeout: 60000 });
  await api('/api/sim/trainer/console', { power_w: 120, cadence_rpm: 82 });
  await phone.waitForSelector('.s3d-junc:not([hidden])', { timeout: 15000 });
  await phone.waitForSelector('.s3d-ghost-badge:not(.hidden)', { timeout: 15000 });
  // Freies Fahren startet in Steigung; für die ERG-Prüfung umschalten
  await waitSnapshot((s) => s.bike?.mode === 'sim', 'phone ghost ride startet in Steigung');
  await wakeTools(phone);
  await phone.locator('.s3d-tools .bike-ctrl .bike-mode button', { hasText: 'ERG' }).click();
  await waitSnapshot((s) => s.bike?.mode === 'erg', 'phone ghost ride erg');
  await wakeTools(phone);
  await assertPhoneBikeLayout(phone, 'phone-rad-740x360-erg-ghost', { withGhost: true, withJunc: true });
  if (process.env.RAD_PHONE_740_SHOT) {
    await phone.screenshot({ path: path.resolve(process.env.RAD_PHONE_740_SHOT), fullPage: false });
  }
  await phone.locator('.s3d-tools .bike-ctrl button', { hasText: 'Steigung' }).click();
  await waitSnapshot((s) => s.bike?.mode === 'sim', 'phone bike ghost sim 740x360');
  await phone.waitForSelector('[data-metric="gear"]:not([hidden])', { timeout: 10000 });
  await wakeTools(phone);
  await assertPhoneBikeLayout(phone, 'phone-rad-740x360-sim-ghost', { withGhost: true, withJunc: true });

  await phone.setViewportSize({ width: 844, height: 390 });
  await delay(650);
  await wakeTools(phone);
  await assertPhoneBikeLayout(phone, 'phone-rad-844x390-sim-ghost', { withGhost: true, withJunc: true });

  // Live auf dem Smartphone hochkant (390×844): +/− ohne Scrollen neben den großen Ziffern, über der STOP-Leiste
  await phone.setViewportSize({ width: 390, height: 844 });
  await phone.goto(`${base}/#/live`);
  await phone.waitForSelector('.pm-live:not([hidden])', { timeout: 15000 });
  await delay(500);
  const pmP = await rectOf(phone, '.pm-live .pm-plus');
  const pmM = await rectOf(phone, '.pm-live .pm-minus');
  const stopP = await rectOf(phone, '.stopbar');
  assert.ok(pmP && pmM && pmP.width >= 64 && pmP.height >= 64 && pmM.width >= 64 && pmM.height >= 64, `Live 390×844: Flächen mind. 64 px (${JSON.stringify([pmP, pmM])})`);
  assert.ok(pmP.bottom <= stopP.top && pmM.bottom <= stopP.top, 'Live 390×844: +/− ohne Scrollen über der STOP-Leiste sichtbar');
  assertNoOverlap('phone-live-390x844', '.pm-plus', pmP, '.pm-minus', pmM);
  await checkNoHorizontalOverflow(phone, 'phone-live-390x844');
  await assertStopUnobstructed(phone, 'phone-live-390x844');
  await saveShot(phone, 'rad_phone_live.png');
  await phone.setViewportSize({ width: 844, height: 390 });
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
  await runPage.waitForSelector('.ghost-choice:visible', { timeout: 10000 });
  assert.equal(await runPage.locator('.ghost-choice:visible option[value=best]').textContent(), 'Bester Lauf');
  assert.equal(await runPage.locator('.ghost-choice:visible option[value=last]').textContent(), 'Letzter Lauf');
  await runPage.waitForFunction(() => !document.getElementById('start-to-device')?.disabled, null, { timeout: 15000 });
  await runPage.locator('#start-to-device').click();
  await runPage.waitForFunction(() => document.querySelector('.start-ready-banner')?.textContent?.includes('Laufband bereit') && !document.getElementById('start-to-confirm')?.disabled, null, { timeout: 20000 });
  await runPage.locator('#start-to-confirm').click();
  await runPage.waitForSelector('[data-step="5"]', { timeout: 10000 });
  await assertRunLimitsHeader(runPage, 'tablet-run-step5');
  assert.match(await runPage.locator('[data-step="5"]').innerText(), /Not-Stopp-Schlüssel/);
  await runPage.locator('#start-confirm').check();
  await runPage.locator('#start-go-btn').click();
  await runPage.waitForFunction(() => location.hash === '#/3d', null, { timeout: 20000 });
  await runPage.waitForFunction(() => window.__ready === true && Boolean(document.querySelector('.s3d-hud')), null, { timeout: 60000 });
  await runPage.waitForFunction(() => document.querySelector('.s3d-hud-link-band')?.textContent?.includes('Band verbunden'), null, { timeout: 15000 });
  await assertRunLimitsHeader(runPage, 'tablet-run-3d');
  assert.equal(await runPage.locator('.s3d-tools .bike-ctrl:visible').count(), 0, 'Im Laufen darf keine Rad-Bedienleiste sichtbar sein');
  assert.equal(await runPage.locator('.s3d-tools .s3d-more:visible').count(), 0, 'Im Laufen darf kein Mehr-Menü sichtbar sein');
  await waitSnapshot((s) => s.state === 'running' && s.sport === 'run', 'run running');
  await stopAndFinish('run');
  await ctxRun.close();

  assert.deepEqual(errors, [], `Konsolen-/Seitenfehler aufgetreten: ${JSON.stringify(errors)}`);
  console.log('OK: Rad-UI Sichtprüfung (Kopfzeile, Profil, Rolle, FTP-Hinweis, Startablauf, 3D-HUD/Figur, ERG/Steigung, Live, Historie, Karte, Smartphone 844×390 & 740×360 ohne Überdeckung, Laufen) bestanden');
} catch (e) {
  console.error(logs);
  throw e;
} finally {
  if (browser) await browser.close();
  sim.kill('SIGTERM');
  await delay(500);
  await fs.rm(data, { recursive: true, force: true });
}
