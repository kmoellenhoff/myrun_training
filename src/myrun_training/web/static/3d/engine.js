// 3D-Grundgerüst: Renderer, Kamera, Animationsschleife, Qualitätsstufen, FPS-Messung.
// Enthält keine Szene und keine Netzkommunikation. Reine Anzeige (siehe docs/3D.md).
import * as THREE from '../vendor/three/three.module.min.js';

export { THREE };

export const QUALITIES = ['niedrig', 'mittel', 'hoch'];

// Einfache Stufen (H1). Automatische Absenkung und weitere Parameter kommen in H8 (3d/quality.js).
//  pixelCap/pixelScale: Pixelverhältnis = min(devicePixelRatio, pixelCap) * pixelScale
//  shadowMap: Kantenlänge der Schattenkarte, 0 = keine Schatten
//  fogNear/fogFar: Nebelbereich in m; far: Sichtweite der Kamera in m
export const QUALITY_SETTINGS = {
  niedrig: { pixelCap: 1, pixelScale: 0.75, shadowMap: 0, fogNear: 70, fogFar: 380, far: 600 },
  mittel: { pixelCap: 1.5, pixelScale: 1, shadowMap: 1024, fogNear: 100, fogFar: 600, far: 900 },
  hoch: { pixelCap: 2, pixelScale: 1, shadowMap: 2048, fogNear: 140, fogFar: 900, far: 1400 },
};

export function normalizeQuality(q) {
  return QUALITIES.includes(q) ? q : 'mittel';
}

export function createEngine(canvas, { quality = 'mittel' } = {}) {
  quality = normalizeQuality(quality);
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: quality !== 'niedrig', powerPreference: 'high-performance' });
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;

  const scene = new THREE.Scene();
  scene.fog = new THREE.Fog(0xffb875, 100, 600);
  const camera = new THREE.PerspectiveCamera(60, 16 / 9, 0.3, 900);

  const frameCbs = new Set();
  const qualityCbs = new Set();
  const lostCbs = new Set();
  let settings = QUALITY_SETTINGS[quality];
  let raf = 0, running = false, disposed = false;
  let last = 0, time = 0, frames = 0, ready = false;
  let fpsFrames = 0, fpsStart = 0;
  const engine = { scene, camera, renderer, fps: 0, canvas };

  function applySize() {
    const box = canvas.parentElement || canvas;
    const w = Math.max(1, Math.floor(box.clientWidth)), hgt = Math.max(1, Math.floor(box.clientHeight));
    const ratio = Math.min(window.devicePixelRatio || 1, settings.pixelCap) * settings.pixelScale;
    renderer.setPixelRatio(ratio);
    renderer.setSize(w, hgt, false);
    camera.aspect = w / hgt;
    camera.updateProjectionMatrix();
    engine.width = w; engine.height = hgt; engine.pixelRatio = ratio;
  }

  function applyQuality() {
    settings = QUALITY_SETTINGS[quality];
    const wasShadow = renderer.shadowMap.enabled;
    renderer.shadowMap.enabled = settings.shadowMap > 0;
    scene.fog.near = settings.fogNear; scene.fog.far = settings.fogFar;
    camera.far = settings.far;
    if (wasShadow !== renderer.shadowMap.enabled) {
      scene.traverse((o) => { const m = o.material; if (m) (Array.isArray(m) ? m : [m]).forEach((x) => { x.needsUpdate = true; }); });
    }
    applySize();
    engine.quality = quality; engine.settings = settings;
    for (const cb of qualityCbs) cb(quality, settings);
  }

  function frame(now) {
    if (!running) return;
    raf = requestAnimationFrame(frame);
    const dt = last ? Math.min(0.1, (now - last) / 1000) : 0;
    last = now; time += dt;
    for (const cb of frameCbs) { try { cb(dt, time); } catch (e) { console.error(e); } }
    renderer.render(scene, camera);
    frames += 1;
    if (!fpsStart) fpsStart = now;
    fpsFrames += 1;
    if (now - fpsStart >= 1000) { engine.fps = Math.round(fpsFrames * 1000 / (now - fpsStart)); fpsFrames = 0; fpsStart = now; }
    if (!ready && frames >= 2) { ready = true; window.__ready = true; }     // für Screenshots/Tests
  }

  function start() {
    if (running || disposed) return;
    running = true; last = 0; fpsStart = 0; fpsFrames = 0;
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
  engine.setQuality = (q) => { quality = normalizeQuality(q); applyQuality(); };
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
    renderer.dispose();
    renderer.forceContextLoss();
  };

  applyQuality();
  start();
  return engine;
}
