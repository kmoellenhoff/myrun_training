// Editor-Ende-zu-Ende-Prüfung mit lokalem Simulator und synthetischen Testdaten.
// MYRUN_CLI=.venv/bin/myrun-training CHROMIUM=/usr/bin/chromium node tests/editor_check.mjs [Screenshot-Verzeichnis]
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import fs from 'node:fs/promises';
import net from 'node:net';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { createRequire } from 'node:module';

const { chromium } = createRequire(import.meta.url)(process.env.PLAYWRIGHT_CORE || 'playwright');
const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const cli = process.env.MYRUN_CLI || path.join(root, '.venv/bin/myrun-training');
const delay = ms => new Promise(resolve => setTimeout(resolve, ms));
const port = await new Promise(resolve => {
  const server = net.createServer().listen(0, '127.0.0.1', () => {
    const n = server.address().port; server.close(() => resolve(n));
  });
});
const data = await fs.mkdtemp(path.join(os.tmpdir(), 'myrun-editor-check-'));
const config = path.join(data, 'config.toml');
await fs.writeFile(config, `[paths]\ndata_dir = ${JSON.stringify(path.join(data, 'data'))}\n`);
const sim = spawn(cli, ['--config', config, '--sim', '--time-scale', '1', 'serve', '--host', '127.0.0.1', '--port', String(port)],
  { cwd: root, env: { ...process.env, PYTHONPATH: path.join(root, 'src') }, stdio: ['ignore', 'ignore', 'pipe'] });
let logs = '';
sim.stderr.on('data', chunk => { logs += chunk; });
const base = `http://127.0.0.1:${port}`;
async function api(endpoint, body) {
  const response = await fetch(base + endpoint, body === undefined ? {} : {
    method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body),
  });
  const result = await response.json();
  assert.ok(response.ok, `${endpoint}: ${response.status} ${JSON.stringify(result)}`);
  return result;
}

let browser;
try {
  for (let i = 0; i < 100; i++) {
    if (await fetch(base + '/api/info').then(r => r.ok, () => false)) break;
    await delay(100);
  }
  assert.ok(await fetch(base + '/api/info').then(r => r.ok, () => false), 'Simulator nicht erreichbar');
  await api('/api/users', { id: 'editor-demo', name: 'Simulator-Demo', ref_paces: { '10k': '6:00' }, photos: { enabled: false } });
  browser = await chromium.launch({ executablePath: process.env.CHROMIUM || '/usr/bin/chromium', args: ['--no-sandbox', '--disable-dev-shm-usage'] });
  const shotDir = process.argv[2];
  if (shotDir) await fs.mkdir(shotDir, { recursive: true });
  for (const [label, viewport] of [['desktop', { width: 1280, height: 800 }], ['smartphone', { width: 390, height: 844 }]]) {
    const context = await browser.newContext({ viewport, locale: 'de-DE' });
    const page = await context.newPage();
    const pageErrors = [];
    page.on('pageerror', e => pageErrors.push(String(e)));
    await page.goto(`${base}/#/editor`);
    await page.getByRole('heading', { name: 'Neues Workout' }).waitFor();
    await page.locator('input[placeholder="z. B. Intervalle 4×4"]').fill(`Editor ${label}`);
    await page.getByRole('button', { name: '+ Wiederholung', exact: true }).click();
    let outer = page.locator('.blk.rep').first();
    await outer.getByRole('button', { name: '+ Wiederholung in Wiederholung', exact: true }).click();
    // Verschieben und Löschen einer inneren Wiederholung über die echten Bedienelemente.
    let inner = outer.locator('.blk.rep').first();
    await inner.locator(':scope > header').getByRole('button', { name: 'Nach oben' }).click();
    outer = page.locator('.blk.rep').first();
    inner = outer.locator('.blk.rep').first();
    await inner.locator(':scope > header').getByRole('button', { name: 'Nach unten' }).click();
    outer = page.locator('.blk.rep').first();
    await outer.getByRole('button', { name: '+ Wiederholung in Wiederholung', exact: true }).last().click();
    outer = page.locator('.blk.rep').first();
    assert.equal(await outer.locator('.blk.rep').count(), 2);
    await outer.locator('.blk.rep').last().locator(':scope > header').getByRole('button', { name: 'Entfernen' }).click();
    assert.equal(await page.locator('.blk.rep').count(), 2);
    const widths = await page.evaluate(() => ({ scroll: document.documentElement.scrollWidth, client: document.documentElement.clientWidth }));
    assert.ok(widths.scroll <= widths.client, `${label}: horizontaler Überlauf ${JSON.stringify(widths)}`);
    if (shotDir) {
      await page.locator('.blk.rep').first().scrollIntoViewIfNeeded();
      await page.screenshot({ path: path.join(shotDir, `editor_${label}.png`) });
    }
    const saved = page.waitForResponse(r => r.url().endsWith('/api/workouts') && r.request().method() === 'POST');
    await page.getByRole('button', { name: 'Speichern', exact: true }).click();
    const response = await saved;
    assert.ok(response.ok(), `Speichern: ${response.status()} ${await response.text()}`);
    await page.waitForURL('**/#/bibliothek');
    const card = page.locator('.card').filter({ hasText: `Editor ${label}` });
    await card.getByRole('link', { name: 'Bearbeiten' }).click();
    await page.getByRole('heading', { name: 'Workout bearbeiten' }).waitFor();
    assert.equal(await page.locator('.blk.rep').count(), 2, 'Verschachtelung beim Öffnen erhalten');
    const list = await api('/api/workouts');
    const id = list.find(w => w.name === `Editor ${label}`)?.id;
    assert.ok(id, 'Gespeichertes Workout in Bibliothek');
    const workout = await api(`/api/workouts/${encodeURIComponent(id)}`);
    assert.equal(workout.blocks[2].segments.filter(b => b.type === 'repeat').length, 1);
    const loaded = await api('/api/training/load', { user: 'editor-demo', workout: id, course3d: { kind: 'island_fixed' } });
    assert.ok(loaded.snapshot?.load_id, 'Workout im Simulator geladen');
    assert.deepEqual(pageErrors, [], `JavaScript-Fehler (${label})`);
    await context.close();
  }
  console.log('OK: Editor Desktop und Smartphone');
} catch (error) {
  console.error(logs);
  throw error;
} finally {
  if (browser) await browser.close();
  sim.kill('SIGTERM');
  await delay(500);
  await fs.rm(data, { recursive: true, force: true });
}
