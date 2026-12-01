// 3D-Grundgerüst: Renderer, Kamera, Animationsschleife, Qualitätsstufen, FPS-Messung.
// Enthält keine Szene und keine Netzkommunikation. Reine Anzeige (siehe docs/3D.md).
import * as THREE from '../vendor/three/three.module.min.js';
import { createPostFx } from './postfx.js';
import { createQualityMonitor, normalizeQuality, QUALITY_SETTINGS } from './quality.js';

export { THREE };
export { QUALITIES, QUALITY_SETTINGS, normalizeQuality } from './quality.js';

export function createEngine(canvas, { quality = 'mittel', autoQuality = false } = {}) {
  quality = normalizeQuality(quality);
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: false, powerPreference: 'high-performance' });
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.shadowMap.autoUpdate = false;

  const scene = new THREE.Scene();
  scene.fog = new THREE.Fog(0xffb875, 100, 600);
  const camera = new THREE.PerspectiveCamera(60, 16 / 9, 0.3, 900);

  const post = createPostFx(renderer, scene, camera);      // G1: Tone Mapping, Bloom, FXAA
  const frameCbs = new Set();
  const qualityCbs = new Set();
  const lostCbs = new Set();
  const qualityMonitor = createQualityMonitor();
  let settings = QUALITY_SETTINGS[quality];
  let raf = 0, running = false, disposed = false;
  let last = 0, time = 0, frames = 0, ready = false;
  let fpsFrames = 0, fpsStart = null;
  let shadowDirty = true, lastShadowUpdate = -Infinity;
  const engine = { scene, camera, renderer, post, fps: 0, canvas, autoQuality, qualityReduced: false };

  function applySize() {
    const box = canvas.parentElement || canvas;
    const w = Math.max(1, Math.floor(box.clientWidth)), hgt = Math.max(1, Math.floor(box.clientHeight));
    const ratio = Math.min(window.devicePixelRatio || 1, settings.pixelCap) * settings.pixelScale;
    if (ratio !== engine.pixelRatio) renderer.setPixelRatio(ratio);
    if (w !== engine.width || hgt !== engine.height) renderer.setSize(w, hgt, false);
    post.setSize(w, hgt, ratio);
    camera.aspect = w / hgt;
    camera.updateProjectionMatrix();
    engine.width = w; engine.height = hgt; engine.pixelRatio = ratio;
  }

  function invalidateShadows(immediate = false) {
    shadowDirty = true;
    if (immediate) lastShadowUpdate = -Infinity;
  }

  function applyQuality() {
    settings = QUALITY_SETTINGS[quality];
    const shadowMap = renderer.shadowMap;
    const shadowEnabled = settings.shadowMap > 0;
    const shadowType = quality === 'hoch' ? THREE.PCFSoftShadowMap : THREE.BasicShadowMap;
    if (shadowMap.enabled !== shadowEnabled || (shadowEnabled && shadowMap.type !== shadowType)) {
      scene.traverse((o) => { const m = o.material; if (m) (Array.isArray(m) ? m : [m]).forEach((x) => { x.needsUpdate = true; }); });
    }
    shadowMap.enabled = shadowEnabled;
    shadowMap.type = shadowType;
    invalidateShadows(true);
    post.setQuality(settings.post);
    scene.fog.near = settings.fogNear; scene.fog.far = settings.fogFar;
    camera.far = settings.far;
    applySize();
    engine.quality = quality; engine.settings = settings;
    for (const cb of qualityCbs) cb(quality, settings);
  }

  function resetFps() {
    fpsStart = null;
    fpsFrames = 0;
    qualityMonitor.reset();
  }

  function changeQuality(next) {
    if (next === quality) return;
    quality = next;
    applyQuality();
  }

  function measureFps(now) {
    if (fpsStart === null) {
      fpsStart = now;
      return;
    }
    fpsFrames += 1;
    const elapsed = now - fpsStart;
    if (elapsed < 1000) return;
    const fps = fpsFrames * 1000 / elapsed;
    engine.fps = Math.round(fps);
    fpsFrames = 0;
    fpsStart = now;
    if (!engine.autoQuality) return;
    const next = qualityMonitor.sample(fps, quality);
    if (next) {
      engine.qualityReduced = true;
      resetFps();
      changeQuality(next);
    }
  }

  function frame(now) {
    if (!running) return;
    raf = requestAnimationFrame(frame);
    const dt = last ? Math.min(0.1, (now - last) / 1000) : 0;
    last = now; time += dt;
    for (const cb of frameCbs) { try { cb(dt, time); } catch (e) { console.error(e); } }
    if (shadowDirty && renderer.shadowMap.enabled && now - lastShadowUpdate >= settings.shadowIntervalMs) {
      renderer.shadowMap.needsUpdate = true;
      shadowDirty = false;
      lastShadowUpdate = now;
    }
    post.render(dt);
    frames += 1;
    measureFps(now);
    if (!ready && frames >= 2) { ready = true; window.__ready = true; }     // für Screenshots/Tests
  }

  function start() {
    if (running || disposed) return;
    running = true; last = 0; resetFps();
    raf = requestAnimationFrame(frame);
  }
  function stop() { running = false; cancelAnimationFrame(raf); }

  const onVisibility = () => { if (document.hidden) stop(); else start(); };   // pausiert bei verstecktem Tab
  const onResize = () => applySize();
  const onLost = (ev) => { ev.preventDefault(); stop(); for (const cb of lostCbs) cb(); };
  document.addEventListener('visibilitychange', onVisibility);
  window.addEventListener('resize', onResize);
  canvas.addEventListener('webglcontextlost', onLost);
  const ro = typeof ResizeObserver === 'function' ? new ResizeObserver(onResize) : null;
  if (ro && canvas.parentElement) ro.observe(canvas.parentElement);

  engine.onFrame = (cb) => { frameCbs.add(cb); return () => frameCbs.delete(cb); };
  engine.onQuality = (cb) => { qualityCbs.add(cb); return () => qualityCbs.delete(cb); };
  engine.onContextLost = (cb) => { lostCbs.add(cb); return () => lostCbs.delete(cb); };
  // ===== Aktivitätsfotos Anfang: einmal in ein unsichtbares Renderziel zeichnen.
  // Der sichtbare Canvas und die Laufkamera bleiben dabei unverändert.
  engine.capturePhoto = (photoCamera) => {
    if (disposed || document.hidden || !photoCamera) return Promise.resolve(null);
    const width = 1280, height = 720;
    const target = new THREE.WebGLRenderTarget(width, height, { colorSpace: THREE.SRGBColorSpace });
    const oldTarget = renderer.getRenderTarget();
    try {
      post.renderTo(target, photoCamera);      // G1: mit Tone Mapping wie die Live-Ansicht
      const pixels = new Uint8Array(width * height * 4);
      // r170 liest per GPU-Puffer und Fence aus; das Warten blockiert den nächsten Frame nicht.
      const readback = renderer.readRenderTargetPixelsAsync(target, 0, 0, width, height, pixels);
      return readback.then(() => {
        const copy = document.createElement('canvas'); copy.width = width; copy.height = height;
        const ctx = copy.getContext('2d');
        if (!ctx) return null;
        const data = ctx.createImageData(width, height), stride = width * 4;
        for (let y = 0; y < height; y++) data.data.set(pixels.subarray((height - 1 - y) * stride, (height - y) * stride), y * stride);
        ctx.putImageData(data, 0, 0);
        return new Promise(resolve => copy.toBlob(resolve, 'image/jpeg', 0.85));
      }).catch(e => { console.warn('Aktivitätsfoto nicht verfügbar', e); return null; })
        .finally(() => target.dispose());
    } catch (e) { target.dispose(); console.warn('Aktivitätsfoto nicht verfügbar', e); return Promise.resolve(null); }
    finally { renderer.setRenderTarget(oldTarget); }
  };
  // ===== Aktivitätsfotos Ende
  engine.invalidateShadows = invalidateShadows;
  engine.setAutoQuality = (enabled, initial = quality) => {
    engine.autoQuality = enabled;
    engine.qualityReduced = false;
    resetFps();
    if (enabled) changeQuality(normalizeQuality(initial));
  };
  engine.setQuality = (q) => {
    engine.setAutoQuality(false);
    changeQuality(normalizeQuality(q));
  };
  engine.dispose = () => {
    if (disposed) return;
    disposed = true; stop();
    document.removeEventListener('visibilitychange', onVisibility);
    window.removeEventListener('resize', onResize);
    canvas.removeEventListener('webglcontextlost', onLost);
    ro?.disconnect();
    scene.traverse((o) => {
      o.geometry?.dispose?.();
      const m = o.material;
      if (m) for (const x of Array.isArray(m) ? m : [m]) { x.map?.dispose?.(); x.dispose?.(); }
      o.shadow?.map?.dispose?.();
    });
    frameCbs.clear(); qualityCbs.clear(); lostCbs.clear();
    post.dispose();
    renderer.dispose();
    renderer.forceContextLoss();
  };

  applyQuality();
  start();
  return engine;
}
