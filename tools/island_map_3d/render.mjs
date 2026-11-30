// Rendert die 3D-Inselkarte (Seite #/karte der Weboberfläche) als PNG, gebraucht Node-Playwright (global installiert).
//   NODE_PATH=$(npm root -g) node tools/island_map_3d/render.mjs --url http://127.0.0.1:8774 --out docs/img
// Der Server muss laufen (z. B. `myrun-training --config <toml> --sim serve --port 8774`). Es wird nichts am App-Code
// verändert: die Seite hat dafür die Adressparameter ansicht=3d, az, tilt, route, debug.
// Software-Rendering (SwiftShader) genügt; Qualität „hoch“ wird über den lokalen Speicher des Browsers gesetzt.
import { createRequire } from 'module';
import { mkdirSync } from 'fs';
import { join } from 'path';
const { chromium } = createRequire(import.meta.url)('playwright');

const arg = (k, d) => { const i = process.argv.indexOf(`--${k}`); return i > 0 ? process.argv[i + 1] : d; };
const base = arg('url', 'http://127.0.0.1:8774'), outDir = arg('out', 'docs/img'), wait = Number(arg('wait', '30000'));
const views = [['klaus_island_karte_3d.png', 225, 42], ['klaus_island_karte_3d_no.png', 45, 42]];
mkdirSync(outDir, { recursive: true });

const browser = await chromium.launch({ args: ['--use-gl=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist', '--disable-dev-shm-usage'] });
let bad = 0;
for (const [name, az, tilt] of views) {
  const ctx = await browser.newContext({ viewport: { width: 1300, height: 1300 }, deviceScaleFactor: 2 });
  await ctx.addInitScript(() => { try { localStorage.setItem('myrun3d.quality', 'hoch'); } catch { /* egal */ } });
  const page = await ctx.newPage();
  const errs = [];
  page.on('pageerror', (e) => errs.push(e.message));
  page.on('console', (m) => { if (m.type() === 'error') errs.push(m.text()); });
  await page.goto(`${base}/#/karte?ansicht=3d&az=${az}&tilt=${tilt}`, { waitUntil: 'load' });
  await page.addStyleTag({ content: '.karte-box{height:760px !important} .karte-hint{display:none} .stopbar{display:none !important}' });
  await page.waitForSelector('.karte3d-label', { state: 'attached', timeout: 60000 });
  await page.waitForTimeout(wait);       // Gelände und Modelle laden (Software-Rendering ist langsam)
  const a = await page.locator('.karte-chips').boundingBox(), b = await page.locator('.karte-box').boundingBox();
  await page.screenshot({ path: join(outDir, name), clip: { x: a.x, y: a.y, width: b.width, height: b.y + b.height - a.y } });
  console.log(name, errs.length ? `Fehler: ${errs.join(' | ')}` : 'ohne Fehler');
  bad += errs.length;
  await ctx.close();
}
await browser.close();
process.exit(bad ? 1 : 0);
