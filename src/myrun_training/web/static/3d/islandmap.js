// Inselkarte in 3D: die echte Szene (scenery.js) aus schräger Vogelperspektive, mit Orbit-Steuerung (ziehen = drehen,
// Rad/Pinch = zoomen), farbigen Wegbändern je Kante und Ortsnamen als HTML-Overlay. Reine Anzeige.
// Keine Netzkommunikation: der Kurs und die Beschriftungen kommen von pages/karte.js.
import { createEngine, THREE } from './engine.js';
import { loadAssets } from './assets.js';
import { createProps } from './props.js';
import { buildCourse } from './scenery.js';

const clamp = (v, a, b) => Math.max(a, Math.min(b, v));

// Überhöhung der Karte: Standard 6×, einstellbar 1×–10× (setExag). Nur Gelände, Wege und Stadionfläche werden höher
// (der Deckel MAX_DISPLAY_RANGE_M der Laufansicht gilt hier nicht); Objekte behalten ihre Proportionen.
// Gelände: überall fein in großen Kacheln, Zellgröße je Qualitätsstufe (Leistung).
export const EXAG_MIN = 1, EXAG_MAX = 10, EXAG_DEFAULT = 6;
const FINE_CELL = { niedrig: 18, mittel: 11, hoch: 7 };

// opts: {quality, exag, edges: [{id, path, color}], labels: [{text, x, y, kind, priority}], az, tilt}
// → Promise<{setHighlight(ids|null), setExag(v), exag(), setView({az,tilt,dist}), view(), dispose(), engine}>
export async function createIslandMap3d(canvas, course, opts = {}) {
  const host = canvas.parentElement;
  const engine = createEngine(canvas, { quality: opts.quality || 'mittel', autoQuality: false });
  let assets = {};
  try { assets = await loadAssets(engine.quality); } catch { assets = {}; }
  const props = createProps(engine.quality, assets);
  const T = THREE;
  let exag = clamp(Number(opts.exag) || EXAG_DEFAULT, EXAG_MIN, EXAG_MAX);
  let scene = null;
  let waterSize = 6000;
  const buildScene = () => buildCourse(engine, course, props, { exag, maxDisplayRange: Infinity, fineCell: FINE_CELL[engine.quality] || FINE_CELL.mittel, waterSize });

  // ---- Ausdehnung und Blickziel
  const land = (course.scenery && course.scenery.land) || course.path;
  let x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity;
  for (const [x, y] of land) { x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y); }
  const cx = (x0 + x1) / 2, cy = (y0 + y1) / 2, radius = Math.hypot(x1 - x0, y1 - y0) / 2;
  waterSize = Math.max(6000, radius * 5);
  scene = buildScene();
  const targetY = () => 6 + 0.28 * Math.max(0, scene.model.maxY - (scene.model.waterY || 0));
  const target = new T.Vector3(cx, targetY(), -cy);
  const view = { az: opts.az ?? 225, tilt: opts.tilt ?? 42, dist: opts.dist ?? radius * 2.65 * Math.max(1, 1.3 / ((engine.width || 1200) / (engine.height || 800))) ** 0.8 };
  const home = { ...view };

  // ---- farbige Wegbänder je Kante (leicht über dem Gelände)
  const lines = new T.Group(); engine.scene.add(lines);
  const edgeMeshes = new Map();
  const water = (course.scenery && course.scenery.water_level_m) || 0;
  // große Wasserfläche, damit rund um die Szene-Wasserfläche kein Rand sichtbar wird
  const sea = new T.Mesh(new T.PlaneGeometry(radius * 40, radius * 40).rotateX(-Math.PI / 2), new T.MeshBasicMaterial({ color: 0x216863, fog: false }));
  sea.position.set(cx, water - 0.4, -cy); engine.scene.add(sea);
  function strip(P, width, lift) {
    const n = P.length, pos = new Float32Array(n * 6), idx = [];
    for (let i = 0; i < n; i++) {
      const a = P[Math.max(0, i - 1)], b = P[Math.min(n - 1, i + 1)];
      let dx = b[0] - a[0], dy = b[1] - a[1]; const l = Math.hypot(dx, dy) || 1; dx /= l; dy /= l;
      for (const s of [-1, 1]) {
        const x = P[i][0] - dy * s * width / 2, y = P[i][1] + dx * s * width / 2, o = i * 6 + (s < 0 ? 0 : 3);
        pos[o] = x; pos[o + 1] = Math.max(scene.groundAt(x, -y), water) + lift; pos[o + 2] = -y;
      }
      if (i) { const k = (i - 1) * 2; idx.push(k, k + 2, k + 1, k + 1, k + 2, k + 3); }
    }
    const g = new T.BufferGeometry();
    g.setAttribute('position', new T.BufferAttribute(pos, 3)); g.setIndex(idx);
    return g;
  }
  const baseOpacity = new Map();
  let highlighted = null;
  function buildEdges() {
    for (const parts of edgeMeshes.values()) for (const m of parts) { lines.remove(m); m.geometry.dispose(); m.material.dispose(); }
    edgeMeshes.clear(); baseOpacity.clear();
  for (const e of opts.edges || []) {
    // H14 (Schatzkarte): optional `opacity`, `widthScale` und `fog` je Kante (Nebel = ungelaufen: dünn, blass, ohne dunklen Rand)
    const ws = e.widthScale || 1, eo = e.opacity == null ? 1 : e.opacity;
    const parts = [[22 * ws + 12, 3.0, 0x10151c, e.fog ? 0 : 0.65 * eo, 5], [22 * ws, 3.4, e.color, eo, 6]].map(([w, lf, col, op, ro]) => {
      const m = new T.Mesh(strip(e.path, w, lf), new T.MeshBasicMaterial({ color: col, transparent: true, opacity: op, side: T.DoubleSide, fog: false, depthWrite: false }));
      m.renderOrder = ro; m.frustumCulled = false; lines.add(m); baseOpacity.set(m, op);
      return m;
    });
    edgeMeshes.set(e.id, parts);
  }
  }
  buildEdges();
  function setHighlight(ids) {
    highlighted = ids;
    const set = ids ? new Set(ids) : null;
    for (const [id, parts] of edgeMeshes) for (const m of parts) {
      const on = !set || set.has(id);
      m.material.opacity = baseOpacity.get(m) * (on ? 1 : 0.2);
      m.position.y = set && on ? 2 : 0;
    }
  }

  // ---- Beschriftungen (HTML-Overlay, einfache Kollisionsvermeidung nach Priorität)
  const layer = document.createElement('div'); layer.className = 'karte3d-labels';
  host.append(layer);
  const labels = (opts.labels || []).map((l) => {
    const el = document.createElement('div');
    el.className = `karte3d-label k-${l.kind || 'place'}`; el.textContent = l.text;
    if (l.iconEl) { el.prepend(l.iconEl); el.classList.add('k-withicon'); }      // H14: Truhe an erreichten Orten
    layer.append(el);
    return { ...l, el, world: new T.Vector3(l.x, 0, -l.y), w: 0, h: 0 };
  }).sort((a, b) => (b.priority || 0) - (a.priority || 0));
  const placeLabelHeights = () => { for (const l of labels) l.world.y = Math.max(scene.groundAt(l.x, -l.y), water) + (l.kind === 'object' ? 14 : 22); };
  placeLabelHeights();
  function placeLabels() {
    const W = engine.width, H = engine.height, taken = [], v = new T.Vector3();
    for (const l of labels) {
      v.copy(l.world).project(engine.camera);
      let ok = v.z < 1 && v.z > -1 && Math.abs(v.x) < 1.05 && Math.abs(v.y) < 1.05;
      if (ok) {
        if (!l.w) { l.w = l.el.offsetWidth || 8 * l.text.length; l.h = l.el.offsetHeight || 20; }
        const sx = (v.x + 1) / 2 * W, sy = (1 - v.y) / 2 * H;
        const r = [sx - l.w / 2, sy - l.h, sx + l.w / 2, sy];
        if (taken.some((t) => r[0] < t[2] + 3 && r[2] > t[0] - 3 && r[1] < t[3] + 2 && r[3] > t[1] - 2)) ok = false;
        else { taken.push(r); l.el.style.transform = `translate(${Math.round(r[0])}px, ${Math.round(r[1])}px)`; }
      }
      l.el.style.visibility = ok ? 'visible' : 'hidden';
    }
  }

  // ---- Kamera (Orbit um die Inselmitte)
  const cam = engine.camera;
  function applyCamera() {
    view.tilt = clamp(view.tilt, 12, 85); view.dist = clamp(view.dist, radius * 0.25, radius * 5);
    const az = view.az * Math.PI / 180, tl = view.tilt * Math.PI / 180;
    cam.position.set(target.x + Math.sin(az) * Math.cos(tl) * view.dist, target.y + Math.sin(tl) * view.dist, target.z - Math.cos(az) * Math.cos(tl) * view.dist);
    cam.fov = 34; cam.near = 15; cam.far = radius * 14;
    cam.lookAt(target); cam.updateProjectionMatrix();
  }
  const offFrame = engine.onFrame((dt, t) => {
    applyCamera();
    engine.scene.fog.near = 1e6; engine.scene.fog.far = 2e6;           // kein Nebel auf der Übersicht
    scene.update(dt, t, target, cam.position);
    placeLabels();
  });

  // ---- Steuerung: ziehen = drehen, Rad/Pinch = zoomen, Doppelklick = Ausgangsansicht
  const ptrs = new Map(); let pinch = 0;
  const down = (e) => { canvas.setPointerCapture?.(e.pointerId); ptrs.set(e.pointerId, [e.clientX, e.clientY]); pinch = 0; };
  const move = (e) => {
    const p = ptrs.get(e.pointerId); if (!p) return;
    const prev = [...p]; p[0] = e.clientX; p[1] = e.clientY;
    if (ptrs.size === 1) { view.az -= (p[0] - prev[0]) * 0.35; view.tilt += (p[1] - prev[1]) * 0.25; }
    else if (ptrs.size === 2) {
      const [a, b] = [...ptrs.values()], d = Math.hypot(a[0] - b[0], a[1] - b[1]);
      if (pinch) view.dist /= d / pinch;
      pinch = d;
    }
  };
  const up = (e) => { ptrs.delete(e.pointerId); pinch = 0; };
  const wheel = (e) => { e.preventDefault(); view.dist *= Math.exp(e.deltaY * 0.0012); };
  const dbl = () => Object.assign(view, home);
  canvas.style.touchAction = 'none';
  canvas.addEventListener('pointerdown', down); canvas.addEventListener('pointermove', move);
  canvas.addEventListener('pointerup', up); canvas.addEventListener('pointercancel', up);
  canvas.addEventListener('wheel', wheel, { passive: false }); canvas.addEventListener('dblclick', dbl);

  applyCamera();
  // Überhöhung ändern: Szene neu aufbauen (Gelände, Wege, Stadionfläche), Wegbänder und Beschriftungen folgen
  function setExag(v) {
    const e = clamp(Math.round(Number(v) || EXAG_DEFAULT), EXAG_MIN, EXAG_MAX);
    if (e === exag) return exag;
    exag = e;
    scene.dispose(); scene = buildScene();
    target.y = targetY();
    buildEdges(); if (highlighted) setHighlight(highlighted);
    placeLabelHeights();
    return exag;
  }
  return {
    engine, setHighlight, setExag, exag: () => exag,
    view: () => ({ ...view }),
    setView(v) { Object.assign(view, v); },
    reset: dbl,
    dispose() {
      offFrame();
      canvas.removeEventListener('pointerdown', down); canvas.removeEventListener('pointermove', move);
      canvas.removeEventListener('pointerup', up); canvas.removeEventListener('pointercancel', up);
      canvas.removeEventListener('wheel', wheel); canvas.removeEventListener('dblclick', dbl);
      layer.remove();
      for (const parts of edgeMeshes.values()) for (const m of parts) { m.geometry.dispose(); m.material.dispose(); }
      sea.geometry.dispose(); sea.material.dispose(); engine.scene.remove(sea);
      engine.scene.remove(lines);
      scene.dispose(); props.dispose(); engine.dispose();
    },
  };
}
