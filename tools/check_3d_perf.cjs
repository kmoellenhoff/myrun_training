// SPDX-License-Identifier: EUPL-1.2
// Startet ausschließlich einen lokalen Laufbandsimulator. Benötigt Node.js 20+,
// playwright-core und Chromium. Aufruf und Vergleichsverfahren: docs/3D.md (H8).
const assert = require('node:assert/strict');
const { spawn } = require('node:child_process');
const fs = require('node:fs/promises');
const net = require('node:net');
const os = require('node:os');
const path = require('node:path');
const { setTimeout: delay } = require('node:timers/promises');
const { chromium } = require(process.env.PLAYWRIGHT_CORE || 'playwright-core');

const source = path.resolve(process.argv[2] || path.join(__dirname, '..'));
const cli = path.resolve(process.env.MYRUN_CLI || path.join(source, '.venv/bin/myrun-training'));
const screenshot = process.env.MYRUN_SCREENSHOT;
const autoCheck = process.env.MYRUN_CHECK_AUTO === '1';
const benchmarkViewport = { width: 1000, height: 600 };
const sampleMs = 9000;
const startM = 8;
const qualities = process.env.MYRUN_QUALITY ? [process.env.MYRUN_QUALITY] : ['niedrig', 'mittel', 'hoch'];
const chromiumArgs = ['--no-sandbox', '--disable-dev-shm-usage', '--use-gl=angle',
  '--use-angle=swiftshader', '--enable-unsafe-swiftshader'];

async function freePort() {
  const listener = net.createServer();
  await new Promise((resolve, reject) => {
    listener.once('error', reject);
    listener.listen(0, '127.0.0.1', resolve);
  });
  const { port } = listener.address();
  await new Promise((resolve) => listener.close(resolve));
  return port;
}

async function waitForServer(api) {
  for (let retry = 0; retry < 100; retry += 1) {
    const info = await api('/api/info').catch(() => null);
    if (info) return info;
    await delay(100);
  }
  throw new Error('Simulator nicht erreichbar');
}

async function loadWorkout(api) {
  const { snapshot } = await api('/api/training/load', {
    user: 'perf-demo', workout: 'insel-benchmark', course3d: { kind: 'island_fixed' },
  });
  assert.equal(snapshot.scene3d.course_id, 'klaus_island');
  return snapshot.load_id;
}

async function openScene(page, base) {
  await page.goto(`${base}/#/3d?debug=1`);
  await page.waitForFunction(() => window.__ready && window.__s3d?.courseId === 'klaus_island' &&
    window.__s3d.debug()?.mode === 'run');
}

async function startWorkout(page, api, loadId) {
  await api('/api/training/start', { confirm: true, load_id: loadId });
  await page.waitForFunction((start) => {
    const motion = window.__s3d?.debug();
    return motion?.moving && motion.target >= start;
  }, startM);
}

async function measure(page, quality) {
  const result = await page.evaluate(({ duration, threshold }) => new Promise((resolve) => {
    const view = window.__s3d;
    const { engine } = view;
    const context = engine.renderer.getContext();
    const info = context.getExtension('WEBGL_debug_renderer_info');
    const gpu = info ? context.getParameter(info.UNMASKED_RENDERER_WEBGL) : '';
    const frameTimes = [];
    let first, previous, start;
    const off = engine.onFrame(() => {
      const now = performance.now();
      if (first === undefined) {
        const motion = view.debug();
        if (!motion?.moving || motion.target < threshold) return;
        first = previous = now;
        start = motion.target;
        return;
      }
      frameTimes.push(now - previous);
      previous = now;
      if (now - first < duration) return;
      off();
      const elapsed = now - first;
      frameTimes.sort((a, b) => a - b);
      const percentile = (p) => frameTimes[Math.ceil(frameTimes.length * p) - 1];
      resolve({
        quality: engine.quality, gpu, camera: view.cameraMode, dpr: devicePixelRatio,
        width: engine.canvas.width, height: engine.canvas.height, antialias: context.getContextAttributes().antialias,
        start_m: start, end_m: view.debug().target, frames: frameTimes.length, elapsed_ms: elapsed,
        fps: frameTimes.length * 1000 / elapsed, median_ms: percentile(0.5), p95_ms: percentile(0.95),
        shadow: engine.settings.shadowMap, calls: engine.renderer.info.render.calls, triangles: engine.renderer.info.render.triangles,
      });
    });
  }), { duration: sampleMs, threshold: startM });
  assert.match(result.gpu, /SwiftShader/i);
  assert.equal(result.quality, quality);
  assert.equal(result.camera, 'verfolger');
  assert.equal(result.dpr, 1);
  assert.ok(result.start_m >= startM && result.start_m <= startM + 6, JSON.stringify(result));
  assert.ok(result.end_m > result.start_m, JSON.stringify(result));
  return result;
}

async function trial(browser, api, base, quality) {
  const context = await browser.newContext({ viewport: benchmarkViewport, deviceScaleFactor: 1, locale: 'de-DE' });
  const page = await context.newPage();
  const errors = [];
  page.on('pageerror', (error) => errors.push(String(error)));
  page.on('console', (message) => {
    if (message.type() === 'error' && !message.location().url.endsWith('/favicon.ico')) errors.push(message.text());
  });
  try {
    const loadId = await loadWorkout(api);
    await context.addInitScript((tier) => {
      localStorage.setItem('myrun3d.camera', 'verfolger');
      localStorage.setItem('myrun3d.quality', tier);
    }, quality);
    await openScene(page, base);
    assert.equal(await page.locator('#s3d-quality').inputValue(), quality);
    await api('/api/training/start', { confirm: true, load_id: loadId });
    const result = await measure(page, quality);
    assert.deepEqual(errors, []);
    return result;
  } finally {
    try {
      assert.equal((await api('/api/stop', {})).stop_confirmed, true);
    } finally {
      await context.close();
    }
  }
}

async function verifyAuto(browser, api, base) {
  const viewport = screenshot ? { width: 1280, height: 720 } : benchmarkViewport;
  const context = await browser.newContext({ viewport, deviceScaleFactor: 1, locale: 'de-DE' });
  const page = await context.newPage();
  const errors = [];
  page.on('pageerror', (error) => errors.push(String(error)));
  await context.addInitScript(() => {
    window.requestAnimationFrame = (callback) => setTimeout(() => callback(performance.now()), 90);
    window.cancelAnimationFrame = clearTimeout;
  });
  const selected = page.locator('#s3d-quality');
  const quality = () => page.evaluate(() => {
    const { engine } = window.__s3d;
    return { tier: engine.quality, auto: engine.autoQuality, reduced: engine.qualityReduced };
  });
  try {
    const loadId = await loadWorkout(api);
    await openScene(page, base);
    assert.equal(await selected.inputValue(), 'auto');
    assert.deepEqual(await quality(), { tier: 'hoch', auto: true, reduced: false });

    await selected.selectOption('hoch');
    await startWorkout(page, api, loadId);
    await page.waitForFunction(() => (window.__s3d?.engine.fps || 99) < 30);
    assert.deepEqual(await quality(), { tier: 'hoch', auto: false, reduced: false });

    await page.reload();
    await page.waitForFunction(() => window.__ready && window.__s3d?.debug()?.moving);
    assert.equal(await selected.inputValue(), 'hoch');
    assert.deepEqual(await quality(), { tier: 'hoch', auto: false, reduced: false });
    await selected.selectOption('auto');
    await page.waitForFunction(() => window.__s3d?.engine.quality === 'mittel');
    assert.deepEqual(await quality(), { tier: 'mittel', auto: true, reduced: true });
    await page.waitForFunction(() => window.__s3d?.engine.quality === 'niedrig');
    assert.deepEqual(await quality(), { tier: 'niedrig', auto: true, reduced: true });

    const after = await page.evaluate(() => ({
      moving: window.__s3d.debug().moving,
      progress: window.__s3d.debug().target,
      label: document.querySelector('.s3d-fps').textContent,
      stop: document.querySelector('#stop').getBoundingClientRect().toJSON(),
      view: document.querySelector('.s3d-box').getBoundingClientRect().toJSON(),
    }));
    assert.equal(after.moving, true);
    assert.ok(after.progress > startM);
    assert.ok(after.view.bottom <= after.stop.top && after.stop.bottom <= viewport.height);
    assert.match(after.label, /Automatisch gesenkt/);
    if (screenshot) await page.screenshot({ path: screenshot });
    await selected.selectOption('mittel');
    await delay(4200);
    assert.deepEqual(await quality(), { tier: 'mittel', auto: false, reduced: false });
    assert.deepEqual(errors, []);
    console.log(JSON.stringify({ automatic: 'hoch → mittel → niedrig', manual: ['hoch', 'mittel'],
      atLowFps: true, manualPersists: true, stopVisible: true, after }));
  } finally {
    try {
      assert.equal((await api('/api/stop', {})).stop_confirmed, true);
    } finally {
      await context.close();
    }
  }
}

async function withSimulator(run) {
  const data = await fs.mkdtemp(path.join(os.tmpdir(), 'myrun-3d-perf-'));
  const config = path.join(data, 'config.toml');
  await fs.writeFile(config, `[paths]\ndata_dir = ${JSON.stringify(path.join(data, 'data'))}\n`);
  const port = await freePort();
  const base = `http://127.0.0.1:${port}`;
  const simulator = spawn(cli, [
    '--config', config, '--sim', '--time-scale', '1', 'serve', '--host', '127.0.0.1', '--port', String(port),
  ], {
    cwd: source,
    env: { ...process.env, PYTHONPATH: path.join(source, 'src'), PYTHONDONTWRITEBYTECODE: '1' },
    stdio: ['ignore', 'ignore', 'pipe'],
  });
  let logs = '';
  simulator.stderr.on('data', (chunk) => { logs += chunk; });
  const simulatorExit = new Promise((resolve) => {
    simulator.once('exit', resolve);
    simulator.once('error', (error) => { logs += String(error); resolve(); });
  });
  async function api(endpoint, data) {
    const response = await fetch(base + endpoint, data === undefined ? {} : {
      method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(data),
    });
    const body = await response.json();
    assert.ok(response.ok, `${endpoint}: ${response.status} ${JSON.stringify(body)}`);
    return body;
  }
  try {
    const info = await waitForServer(api);
    assert.equal(info.sim, true);
    assert.equal(info.limits.phase0_locked, true);
    await api('/api/users', {
      id: 'perf-demo', name: 'Simulator-Demo', ref_paces: { '10k': '6:00' },
    });
    await api('/api/workouts', {
      format: 'myrun_training.workout', version: 1, id: 'insel-benchmark', name: 'Klaus Island',
      description: 'Synthetische Testdaten.', author: '', tags: ['simulator'], source: 'editor',
      blocks: [{
        type: 'segment', label: 'Küstenrunde', duration_s: 1500, speed_mode: 'absolute',
        speed_kmh_start: 2.8, speed_kmh_end: 2.8, incline_pct_start: 0, incline_pct_end: 0,
        reference: '10k', messages: [],
      }],
    });
    return await run(api, base);
  } catch (error) {
    process.stderr.write(logs);
    throw error;
  } finally {
    if (simulator.exitCode === null) simulator.kill('SIGTERM');
    const exited = await Promise.race([simulatorExit.then(() => true), delay(4000, false, { ref: false })]);
    if (!exited) {
      simulator.kill('SIGKILL');
      await simulatorExit;
    }
    await fs.rm(data, { recursive: true, force: true });
  }
}

async function main() {
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM || '/usr/bin/chromium', args: chromiumArgs });
  try {
    console.log(JSON.stringify({ source, browser: browser.version(), viewport: benchmarkViewport,
      sample_ms: sampleMs, start_m: startM }));
    if (autoCheck) {
      await withSimulator((api, base) => verifyAuto(browser, api, base));
    } else {
      for (const quality of qualities) {
        const result = await withSimulator((api, base) => trial(browser, api, base, quality));
        console.log(JSON.stringify(result));
      }
    }
  } finally {
    await browser.close();
  }
}

main().catch((error) => { console.error(error); process.exitCode = 1; });
