// Lokale Low-Poly-Modelle und prozedurale Wahrzeichen, Schilder und Ersatzmodelle.
// Schnittstelle: createProps(quality, assets) → { make(type, opts) → Object3D, instanced(type, transforms) → Object3D, dispose() }.
// Alles ist aus wenigen gemergten Netzen mit Scheitelfarben aufgebaut (kein Einzelteil-Wald), Schilder sind
// unbeleuchtete Texturen. Reine Anzeige, keine Netzkommunikation.
import { THREE } from './engine.js';
import { rng, vnoise, smooth, mix } from './noise.js';

const FONT = '"Inter", "DejaVu Sans", sans-serif';
const UP = new THREE.Vector3(0, 1, 0);
const VARIANTS = new Map([
  ['palm', ['palm', 'palm-straight', 'palm-compact']],
  ['bush', ['bush', 'bush-small']],
  ['rock', ['rock', 'rock-flat', 'rock-tall']],
  ['tree', ['tree']],
]);
const LOW_VARIANT = { palm: 'palm-compact', bush: 'bush-small' };

// ------------------------------------------------------------------ Hilfen
// Sammelt Teilformen (Position, Drehung, Farbe) und verschmilzt sie zu einem Netz mit Scheitelfarben.
class Builder {
  constructor() { this.lit = []; this.glow = []; }
  geo(g, { p = [0, 0, 0], r = [0, 0, 0], q = null, s = [1, 1, 1], c = 0xffffff, glow = false } = {}) {
    const m = new THREE.Matrix4().compose(new THREE.Vector3(...p), q || new THREE.Quaternion().setFromEuler(new THREE.Euler(...r)), new THREE.Vector3(...s));
    (glow ? this.glow : this.lit).push({ g, m, c: new THREE.Color(c) });
    return this;
  }
  box(w, h, d, x, y, z, c, o = {}) { return this.geo(new THREE.BoxGeometry(w, h, d), { p: [x, y, z], c, ...o }); }
  cyl(rt, rb, h, seg, x, y, z, c, o = {}) { return this.geo(new THREE.CylinderGeometry(rt, rb, h, seg), { p: [x, y, z], c, ...o }); }
  ico(r, x, y, z, c, o = {}) { return this.geo(new THREE.IcosahedronGeometry(r, o.detail || 0), { p: [x, y, z], c, ...o }); }
  sph(r, x, y, z, c, o = {}) { return this.geo(new THREE.SphereGeometry(r, o.ws || 8, o.hs || 6), { p: [x, y, z], c, ...o }); }
  cone(r, h, seg, x, y, z, c, o = {}) { return this.geo(new THREE.ConeGeometry(r, h, seg), { p: [x, y, z], c, ...o }); }
  tri(pts, c, o = {}) {
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.Float32BufferAttribute(pts, 3));
    return this.geo(g, { c, ...o });
  }
  static merge(list) {
    if (!list.length) return null;
    const pos = [], col = [];
    for (const { g, m, c } of list) {
      const ng = g.index ? g.toNonIndexed() : g.clone();
      ng.applyMatrix4(m);
      const p = ng.attributes.position;
      for (let i = 0; i < p.count; i++) { pos.push(p.getX(i), p.getY(i), p.getZ(i)); col.push(c.r, c.g, c.b); }
      ng.dispose();
    }
    const out = new THREE.BufferGeometry();
    out.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
    out.setAttribute('color', new THREE.Float32BufferAttribute(col, 3));
    out.computeVertexNormals();
    return out;
  }
  geometry() { return Builder.merge(this.lit); }
  glowGeometry() { return Builder.merge(this.glow); }
}

function leafGeometry(L, W) {
  const n = 5, pos = [], idx = [];
  for (let i = 0; i <= n; i++) {
    const t = i / n, x = t * L, y = L * (0.5 * t - 0.8 * t * t) * 0.55, w = W * Math.sin(Math.PI * Math.pow(t, 0.7)) * 0.5 + 0.02;
    pos.push(x, y - 0.06 * (1 - t), -w, x, y + 0.04, 0, x, y - 0.06 * (1 - t), w);
    if (i > 0) { const a = (i - 1) * 3, b = i * 3; idx.push(a, b, a + 1, a + 1, b, b + 1, a + 1, b + 1, a + 2, a + 2, b + 1, b + 2); }
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
  g.setIndex(idx);
  return g;
}

function hullGeometry(L, W, D) {
  const n = 10, pos = [], idx = [];
  for (let i = 0; i <= n; i++) {
    const u = -1 + 2 * i / n, a = (u + 0.15) / 1.15, w = (W / 2) * Math.sqrt(Math.max(0, 1 - a * a));
    const top = D * 0.5 * (1 + 0.45 * u * u * (u > 0 ? 1.4 : 0.8)), bot = -D * (0.55 + 0.35 * (1 - Math.abs(u) ** 2)), x = u * L / 2;
    pos.push(x, top, -w, x, bot * 0.45, -w * 0.78, x, bot, 0, x, bot * 0.45, w * 0.78, x, top, w);
    if (i > 0) for (let j = 0; j < 4; j++) { const A = (i - 1) * 5 + j, B = i * 5 + j; idx.push(A, B, A + 1, A + 1, B, B + 1); }
  }
  idx.push(0, 1, 2, 0, 2, 3, 0, 3, 4);
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
  g.setIndex(idx);
  return g;
}

// ------------------------------------------------------------------ Schildtexturen (unbeleuchtet)
function drawFitted(c, text, x, y, maxW, size, weight = 800) {
  c.font = `${weight} ${size}px ${FONT}`;
  const w = c.measureText(text).width;
  if (w > maxW) c.font = `${weight} ${Math.floor(size * maxW / w)}px ${FONT}`;
  c.fillText(text, x, y);
}

function makeTexture(w, h, draw) {
  const cv = document.createElement('canvas');
  cv.width = w; cv.height = h;
  draw(cv.getContext('2d'), w, h);
  const t = new THREE.CanvasTexture(cv);
  t.colorSpace = THREE.SRGBColorSpace;
  t.anisotropy = 4;
  return t;
}

function boardTexture(lines, { w = 1024, h = 512, bg = '#8f5d30', fg = '#fff0c8', accent = '#ffd36b' } = {}) {
  return makeTexture(w, h, (c, W, H) => {
    c.fillStyle = bg; c.fillRect(0, 0, W, H);
    for (let i = 0; i < 6; i++) { c.fillStyle = i % 2 ? 'rgba(255,220,160,.07)' : 'rgba(0,0,0,.07)'; c.fillRect(0, i * H / 6 + 4, W, H / 6 - 6); }
    c.strokeStyle = '#4a2f16'; c.lineWidth = H * 0.05; c.strokeRect(H * 0.025, H * 0.025, W - H * 0.05, H - H * 0.05);
    c.strokeStyle = '#e8b44c'; c.lineWidth = H * 0.012; c.strokeRect(H * 0.075, H * 0.075, W - H * 0.15, H - H * 0.15);
    c.textAlign = 'center'; c.textBaseline = 'alphabetic';
    const ls = lines.filter((l) => l);
    if (ls.length === 1) { c.fillStyle = accent; drawFitted(c, ls[0], W / 2, H * 0.62, W * 0.84, H * 0.42, 900); }
    else {
      c.fillStyle = fg; drawFitted(c, ls[0], W / 2, H * 0.38, W * 0.84, H * 0.22, 800);
      c.fillStyle = accent; drawFitted(c, ls[1], W / 2, H * 0.78, W * 0.86, H * 0.34, 900);
    }
  });
}

// ------------------------------------------------------------------ Modelle
export function createProps(quality = 'mittel', assets = {}) {
  const low = quality === 'niedrig';
  const disposables = [];
  const track = (o) => { disposables.push(o); return o; };
  const matLit = track(new THREE.MeshLambertMaterial({ vertexColors: true, flatShading: true, side: THREE.DoubleSide }));
  const matGlow = track(new THREE.MeshBasicMaterial({ vertexColors: true, color: new THREE.Color(3, 3, 3) }));      // G1: HDR-Wert über der Bloom-Schwelle (leuchtet nur hier)
  const texCache = new Map();
  const tex = (key, make) => { if (!texCache.has(key)) texCache.set(key, track(make())); return texCache.get(key); };

  const meshOf = (geometry, material, shadow = true) => {
    const m = new THREE.Mesh(track(geometry), material);
    m.castShadow = shadow; m.receiveShadow = true;
    return m;
  };
  // Eine Kopie je Modell und Szene, gemeinsam für alle Platzierungen in dieser Szene.
  const sceneGeometries = new Map();
  const assetGeometry = (name) => {
    if (!sceneGeometries.has(name)) sceneGeometries.set(name, track(assets[name].clone()));
    return sceneGeometries.get(name);
  };
  const assetMesh = (name) => {
    const m = new THREE.Mesh(assetGeometry(name), matLit);
    m.name = name;
    m.castShadow = true;
    m.receiveShadow = true;
    return m;
  };
  const fromBuilder = (b, shadow = true) => {
    const g = new THREE.Group();
    const lit = b.geometry(); if (lit) g.add(meshOf(lit, matLit, shadow));
    const gl = b.glowGeometry(); if (gl) g.add(meshOf(gl, matGlow, false));
    return g;
  };
  // Unbeleuchtetes Schild: Textur auf einer Ebene (z-Richtung = Vorderseite).
  const signPlane = (w, h, texture, x, y, z) => {
    const m = new THREE.Mesh(new THREE.PlaneGeometry(w, h), track(new THREE.MeshBasicMaterial({ map: texture })));
    m.position.set(x, y, z);
    track(m.geometry);
    return m;
  };

  // --- Palme: ein Netz je Variante (Stamm + Krone), instanziert
  function palmBuilder(seed) {
    const rand = rng(seed), b = new Builder();
    const segs = low ? 5 : 7, H = 6 + rand() * 2.4, bend = (rand() - 0.5) * 1.1 + (rand() < 0.5 ? -0.35 : 0.35), phi = rand() * Math.PI * 2;
    let px = 0, py = 0, pz = 0;
    for (let i = 0; i < segs; i++) {
      const a = bend * Math.pow(i / segs, 1.2), sl = H / segs;
      const d = new THREE.Vector3(Math.sin(a) * Math.cos(phi), Math.cos(a), Math.sin(a) * Math.sin(phi));
      const r0 = 0.27 * (1 - i / segs * 0.55), r1 = 0.27 * (1 - (i + 1) / segs * 0.55);
      b.cyl(r1, r0, sl * 1.04, 6, px + d.x * sl / 2, py + d.y * sl / 2, pz + d.z * sl / 2, i % 2 ? 0x7d4e30 : 0x93603a, { q: new THREE.Quaternion().setFromUnitVectors(UP, d) });
      px += d.x * sl; py += d.y * sl; pz += d.z * sl;
    }
    const nl = low ? 6 : 9, leaf = leafGeometry(3.4, 1.0), cols = [0x3f9d3c, 0x58b34b, 0x2f8a3a];
    for (let i = 0; i < nl; i++) {
      const s = 0.8 + rand() * 0.35;
      b.geo(leaf, { p: [px, py, pz], r: [0, i / nl * Math.PI * 2 + rand() * 0.3, (rand() - 0.5) * 0.35 + 0.1], s: [s, s, 0.9 + rand() * 0.4], c: cols[i % 3] });
    }
    for (let i = 0; i < 3; i++) b.ico(0.2, px + Math.cos(i * 2.1) * 0.25, py - 0.25, pz + Math.sin(i * 2.1) * 0.25, 0x5a3a22);
    b.ico(0.3, px, py + 0.1, pz, 0x3f9d3c);
    return b;
  }
  function rockGeometry(seed) {
    const g = new THREE.IcosahedronGeometry(1, 1), p = g.attributes.position;
    for (let i = 0; i < p.count; i++) {
      const k = 0.75 + vnoise(p.getX(i) * 2 + seed * 9, p.getZ(i) * 2 + p.getY(i) * 2) * 0.5;
      p.setXYZ(i, p.getX(i) * k, p.getY(i) * k * 0.8, p.getZ(i) * k);
    }
    g.computeVertexNormals();
    return g;
  }
  function bushBuilder(seed) {
    const rand = rng(seed), b = new Builder(), cols = [0x4a9a3f, 0x5fae4c, 0x3b8a3c];
    for (let i = 0; i < 3; i++) b.ico(0.6 + rand() * 0.3, (rand() - 0.5) * 0.9, 0.3, (rand() - 0.5) * 0.9, cols[i % 3]);
    return b;
  }

  function treeBuilder() {
    const b = new Builder();
    b.cyl(0.22, 0.36, 5.2, 7, 0, 2.6, 0, 0x835932);
    b.ico(2.1, 0, 5.5, 0, 0x4e8939, { s: [1, 1.18, 1] });
    b.ico(1.55, -0.9, 4.4, 0.6, 0x407a35);
    return b;
  }

  const rockMat = track(new THREE.MeshLambertMaterial({ color: 0x8d8798, flatShading: true }));
  const fallbackVegetation = {
    palm: (seed) => palmBuilder(seed).geometry(),
    bush: (seed) => bushBuilder(seed).geometry(),
    rock: rockGeometry,
    tree: () => treeBuilder().geometry(),
  };
  const variants = {};
  const variantsOf = (type) => {
    if (!variants[type]) {
      const names = VARIANTS.get(type);
      if (!names) throw new Error(`Typ nicht instanziierbar: ${type}`);
      const compact = LOW_VARIANT[type];
      const selected = low && compact && assets[compact] ? [compact] : names;
      variants[type] = selected.map((name, i) => {
        if (assets[name]) return { geometry: assetGeometry(name), material: matLit, name };
        return {
          geometry: track(fallbackVegetation[type](i + 1)),
          material: type === 'rock' ? rockMat : matLit,
          name: '',
        };
      });
    }
    return variants[type];
  };

  // --- Leuchtturm
  function lighthouse() {
    if (assets.lighthouse) return assetMesh('lighthouse');
    const b = new Builder(), red = 0xd8392f, white = 0xf6f0e6, dark = 0x3a3a46;
    let y = 0; const sec = 3.6, N = 6;
    for (let i = 0; i < N; i++) { b.cyl(2.7 - (i + 1) * 0.2, 2.7 - i * 0.2, sec, 10, 0, y + sec / 2, 0, i % 2 ? white : red); y += sec; }
    b.cyl(2.1, 1.7, 0.5, 10, 0, y + 0.25, 0, dark);
    for (let k = 0; k < 10; k++) { const a = k / 10 * Math.PI * 2; b.box(0.08, 0.8, 0.08, Math.cos(a) * 2.05, y + 0.9, Math.sin(a) * 2.05, dark); }
    b.cyl(2.1, 2.1, 0.08, 10, 0, y + 1.3, 0, dark);
    y += 0.5;
    b.cyl(1.1, 1.1, 2.0, 8, 0, y + 1, 0, 0xfff0a8, { glow: true });
    b.cone(1.7, 1.9, 8, 0, y + 2.95, 0, red);
    b.sph(0.2, 0, y + 4.0, 0, dark);
    for (const wy of [4, 11, 17]) b.box(0.6, 0.9, 0.3, 0, wy, 2.55 - wy * 0.0125, 0x2a3446);
    b.cyl(3.4, 4.2, 1.2, 10, 0, 0.0, 0, 0x948da2);
    return fromBuilder(b);
  }

  // --- Steg entlang -z (Länge/Breite in m), Oberkante bei y = 0
  function pier({ length = 34, width = 2.4 } = {}) {
    if (assets.pier) {
      const g = new THREE.Group(), m = assetMesh('pier');
      m.scale.set(width / 2.4, 1, length / 34);
      g.add(m);
      return g;
    }
    const b = new Builder(), pl = [0xa8743f, 0x946336, 0xb58349], n = Math.floor(length / 0.55);
    for (let i = 0; i < n; i++) b.box(width, 0.14, 0.5, 0, -0.07, -i * 0.55, pl[i % 3]);
    for (let i = 0; i < n; i += 5) for (const sd of [-1, 1]) {
      b.cyl(0.15, 0.17, 7, 6, sd * (width / 2 - 0.1), -3.5, -i * 0.55, 0x5b3a1f);
      if (i % 10 === 0) b.box(0.08, 0.9, 0.08, sd * (width / 2 - 0.05), 0.45, -i * 0.55, 0x5b3a1f);
    }
    for (const sd of [-1, 1]) b.box(0.08, 0.08, length, sd * (width / 2 - 0.05), 0.95, -length / 2 + 0.3, 0x5b3a1f);
    return fromBuilder(b);
  }

  // --- Wrack
  function wreck() {
    if (assets.wreck) return assetMesh('wreck');
    const rand = rng(5), b = new Builder(), wood = 0x8a5a35, dark = 0x5b3a22;
    b.geo(hullGeometry(10, 3.4, 2.6), { c: wood });
    for (let i = 0; i < 12; i++) {
      const u = -0.85 + i * 0.15, x = u * 5, a = (u + 0.15) / 1.15, w = 1.7 * Math.sqrt(Math.max(0, 1 - a * a)), hgt = i % 4 === 3 ? 0.5 : 1.0 + rand() * 0.9;
      for (const sd of [-1, 1]) { if (rand() < 0.2) continue; b.box(0.12, hgt, 0.14, x, 1.3 + hgt / 2 - 0.15, sd * (w - 0.05), dark, { r: [sd * 0.08 * (rand() - 0.3), 0, 0] }); }
    }
    b.cyl(0.14, 0.2, 7.5, 6, 0.8, 4.4, 0, dark, { r: [0.12, 0, -0.25] });
    b.cyl(0.09, 0.09, 4.4, 5, 0.2, 6.3, 0, dark, { r: [Math.PI / 2, 0.2, 0] });
    b.tri([0.35, 6.2, -2.1, 0.25, 4.0, -1.6, 0.35, 6.2, 2.0, 0.35, 6.2, 2.0, 0.25, 4.0, -1.6, 0.3, 4.4, 1.2, 0.3, 4.4, 1.2, 0.25, 3.7, 0.2, 0.25, 4.0, -1.6], 0xf0e2c4);
    return fromBuilder(b);
  }

  // --- Boot (Kulisse im Meer)
  function boat() {
    if (assets.boat) return assetMesh('boat');
    const b = new Builder();
    b.geo(hullGeometry(9, 2.8, 1.8), { p: [0, 0.6, 0], c: 0x6b4a30 });
    b.geo(hullGeometry(9.05, 2.84, 0.3), { p: [0, 1.1, 0], c: 0xd8392f });
    b.cyl(0.08, 0.1, 10, 5, 0.3, 5.5, 0, 0x4a331f);
    b.tri([0.4, 9.4, 0, 0.4, 1.6, 0, -3.6, 1.6, 0.2], 0xfaf0dc);
    b.tri([0.9, 9.0, 0, 0.9, 1.6, 0.1, 4.2, 1.6, 0.4], 0xfaf0dc);
    b.tri([0.3, 10.0, 0, 0.3, 9.4, 0, -1.2, 9.7, 0], 0xd8392f);
    return fromBuilder(b);
  }

  function barrel() { const b = new Builder(); b.cyl(0.4, 0.4, 0.85, 8, 0, 0.42, 0, 0x8a5a2e); b.cyl(0.41, 0.41, 0.06, 8, 0, 0.2, 0, 0x3a2a1a); b.cyl(0.41, 0.41, 0.06, 8, 0, 0.65, 0, 0x3a2a1a); return fromBuilder(b); }

  // --- Schatztruhe mit Schild (km-Marke)
  function chestFallback() {
    const b = new Builder(), wood = 0x8a5424, gold = 0xf2c14e;
    b.box(1.2, 0.6, 0.75, 0, 0.3, 0, wood);
    const lg = new THREE.CylinderGeometry(0.375, 0.375, 1.2, 10, 1, false, 0, Math.PI); lg.rotateZ(Math.PI / 2);
    b.geo(lg, { p: [0, 0.6, 0], c: wood });
    for (const x of [-0.42, 0.42]) {
      b.box(0.1, 0.62, 0.78, x, 0.3, 0, gold);
      const l2 = new THREE.CylinderGeometry(0.39, 0.39, 0.1, 10, 1, false, 0, Math.PI); l2.rotateZ(Math.PI / 2);
      b.geo(l2, { p: [x, 0.6, 0], c: gold });
    }
    b.box(0.16, 0.22, 0.06, 0, 0.55, 0.39, gold);
    b.sph(0.12, 0.2, 0.68, 0.0, 0xffe58a, { glow: true });
    return fromBuilder(b);
  }

  function chest({ label = '' } = {}) {
    const g = new THREE.Group();
    g.add(assets.chest ? assetMesh('chest') : chestFallback());
    if (label) {
      const sb = new Builder();
      sb.box(0.14, 2.3, 0.14, 0, 1.15, 0, 0x6b4423);
      sb.box(1.95, 1.0, 0.12, 0, 2.15, 0, 0x4a2f16);
      const sg = fromBuilder(sb);
      sg.position.set(1.7, 0, 0.3);
      sg.add(signPlane(1.85, 0.9, tex(`km:${label}`, () => boardTexture([label], { w: 512, h: 256 })), 0, 2.15, 0.07));
      g.add(sg);
    }
    return g;
  }

  // --- Bar „Zum Laufenden Fass“ (eigener Entwurf): Holzhütte mit Vordach, Fässern und Fass-Läufer als Wahrzeichen.
  // Vorderseite zeigt nach +z.
  function bar() {
    const b = new Builder(), wood = 0x8a5a2e, plank = 0xa8743f, dark = 0x4a2f16;
    b.box(8, 0.3, 5.4, 0, 0.15, 0, 0x6b4a30);                              // Boden
    b.box(8, 3.2, 0.3, 0, 1.9, -2.4, wood);                                // Rückwand
    b.box(0.3, 3.2, 4.8, -3.85, 1.9, 0, wood); b.box(0.3, 3.2, 4.8, 3.85, 1.9, 0, wood);
    for (let i = 0; i < 8; i++) b.box(0.08, 3.1, 0.34, -3.5 + i, 1.9, -2.38, i % 2 ? plank : 0x946336);
    b.box(7.2, 1.0, 0.7, 0, 0.8, 1.2, plank);                              // Theke
    b.box(7.4, 0.12, 0.95, 0, 1.34, 1.2, 0x5b3a1f);
    for (let i = 0; i < 4; i++) b.cyl(0.07, 0.07, 0.3, 6, -2.5 + i * 1.7, 1.55, 1.25, 0xf2c14e);   // Krüge
    b.box(8.8, 0.25, 6.4, 0, 3.75, 0.3, 0xc0442d, { r: [0.1, 0, 0] });    // Dach
    b.box(8.8, 0.25, 6.4, 0, 4.3, -0.5, 0xd8503a, { r: [-0.12, 0, 0] });
    for (let i = 0; i < 6; i++) b.box(1.46, 0.28, 1.0, -3.65 + i * 1.46, 3.15, 3.3, i % 2 ? 0xfff0d8 : 0xff7a3d, { r: [0.35, 0, 0] });   // Markise
    for (const x of [-3.9, 3.9]) b.cyl(0.1, 0.12, 3.2, 6, x, 1.6, 3.3, dark);
    for (const [x, z] of [[-4.9, 0.8], [-5.5, 1.5], [4.9, 1.0], [5.4, 0.2]]) b.cyl(0.42, 0.42, 0.9, 8, x, 0.45, z, wood);   // Fässer
    b.cyl(0.43, 0.43, 0.07, 8, -4.9, 0.4, 0.8, dark); b.cyl(0.43, 0.43, 0.07, 8, 4.9, 0.4, 1.0, dark);
    for (const [x, z] of [[-2.4, 4.4], [2.4, 4.6]]) { b.cyl(0.55, 0.55, 0.06, 8, x, 0.9, z, 0x6b4423); b.cyl(0.05, 0.05, 0.9, 5, x, 0.45, z, dark); for (const a of [0, 2.1, 4.2]) b.cyl(0.18, 0.18, 0.4, 6, x + Math.cos(a) * 0.95, 0.2, z + Math.sin(a) * 0.95, wood); }
    for (const x of [-2.6, 2.6]) b.sph(0.22, x, 3.4, 3.5, 0xffe08a, { glow: true });      // Laternen
    // Wahrzeichen auf dem Dach: laufendes Fass (Fass mit Beinen, Mütze und Schweißband)
    const fx = 0, fy = 5.55;
    b.cyl(0.7, 0.7, 1.3, 10, fx, fy, -0.5, wood, { r: [0, 0, Math.PI / 2 * 0] });
    b.cyl(0.72, 0.72, 0.1, 10, fx, fy - 0.35, -0.5, dark); b.cyl(0.72, 0.72, 0.1, 10, fx, fy + 0.35, -0.5, dark);
    b.sph(0.38, fx, fy + 0.95, -0.5, 0xe9b48b); b.cyl(0.4, 0.4, 0.1, 9, fx, fy + 1.05, -0.5, 0xff4d4d);
    for (const [sx, a, k] of [[1, 0.9, 0.5], [-1, -0.9, 1.2]]) {
      b.box(0.16, 0.8, 0.16, sx * 0.3, fy - 1.0, -0.5 + a * 0.3, 0xe9b48b, { r: [a * 0.6, 0, 0] });
      b.box(0.24, 0.12, 0.45, sx * 0.3, fy - 1.45, -0.35 + a * 0.55, 0xf4f4f4);
      b.box(0.14, 0.7, 0.14, sx * 0.85, fy + 0.0, -0.5, 0xe9b48b, { r: [0, 0, sx * -0.6 + k * 0] });
    }
    const g = fromBuilder(b);
    const board = new Builder();
    board.box(6.2, 1.25, 0.2, 0, 3.0, 3.0, dark);
    for (const x of [-2.9, 2.9]) board.box(0.12, 0.9, 0.12, x, 3.6, 3.0, dark);
    const bg = fromBuilder(board);
    bg.add(signPlane(6.0, 1.05, tex('bar', () => boardTexture(['Zum Laufenden Fass'], { w: 1536, h: 256, bg: '#6b3d1c', accent: '#ffd36b' })), 0, 3.0, 3.12));
    g.add(bg);
    return g;
  }

  // --- Gummiente (Versteck)
  function duck() {
    const b = new Builder(), y = 0xffd23f, o = 0xff8a1f;
    b.sph(0.5, 0, 0.45, 0, y, { s: [1, 0.78, 1.25], ws: 10, hs: 8 });
    b.sph(0.3, 0, 1.0, 0.45, y, { ws: 9, hs: 7 });
    b.box(0.34, 0.1, 0.3, 0, 0.95, 0.8, o);
    b.sph(0.05, 0.14, 1.08, 0.66, 0x222222); b.sph(0.05, -0.14, 1.08, 0.66, 0x222222);
    b.tri([0, 0.7, -0.6, -0.25, 0.5, -0.4, 0.25, 0.5, -0.4], y, { glow: false });
    b.sph(0.18, 0.46, 0.5, 0.0, 0xffc21f, { s: [0.45, 0.9, 1.3] }); b.sph(0.18, -0.46, 0.5, 0.0, 0xffc21f, { s: [0.45, 0.9, 1.3] });
    return fromBuilder(b);
  }

  // --- Affenstatue mit fünf Köpfen (eigene Form: Stein-Totem, ein Kopf oben, vier Köpfe in zwei Höhen auf Armen)
  function monkeyStatue5() {
    const b = new Builder(), stone = 0x9a9486, moss = 0x6a8f4e, dark = 0x2a2a2a;
    b.cyl(3.0, 3.4, 0.8, 8, 0, 0.4, 0, 0x7f796d); b.cyl(2.4, 2.8, 0.7, 8, 0, 1.15, 0, 0x8a8475);
    b.cyl(1.0, 1.5, 4.0, 8, 0, 3.5, 0, stone);                                          // Säule
    b.cyl(1.55, 1.1, 0.5, 8, 0, 5.75, 0, moss);
    const head = (x, y, z, s, ry) => {
      const o = { r: [0, ry, 0] };
      b.sph(0.8 * s, x, y, z, stone, { ws: 8, hs: 6 });
      const cs = Math.cos(ry), sn = Math.sin(ry), at = (lx, ly, lz) => [x + lx * s * cs + lz * s * sn, y + ly * s, z - lx * s * sn + lz * s * cs];
      b.sph(0.42 * s, ...at(0, -0.25, 0.65), 0xb3ad9d, { ws: 7, hs: 5 });                    // Schnauze
      b.sph(0.34 * s, ...at(-0.85, 0.1, 0), stone, { ws: 6, hs: 5 }); b.sph(0.34 * s, ...at(0.85, 0.1, 0), stone, { ws: 6, hs: 5 });   // Ohren
      b.sph(0.12 * s, ...at(-0.28, 0.22, 0.7), dark, { ws: 5, hs: 4 }); b.sph(0.12 * s, ...at(0.28, 0.22, 0.7), dark, { ws: 5, hs: 4 });
      b.box(0.5 * s, 0.07 * s, 0.1 * s, ...at(0, -0.5, 0.95), dark, o);
      b.box(1.7 * s, 0.22 * s, 0.7 * s, ...at(0, 0.62, 0.35), moss, { r: [0.0, ry, 0], c: moss });  // Moos über der Stirn
    };
    head(0, 7.0, 0, 1.15, 0);                                                           // oberer Kopf
    for (let k = 0; k < 4; k++) {
      const a = k * Math.PI / 2 + Math.PI / 4, hy = k % 2 ? 5.1 : 4.1, d = 2.3;
      const x = Math.sin(a) * d, z = Math.cos(a) * d;
      b.cyl(0.35, 0.5, 1.4, 6, Math.sin(a) * 1.35, hy - 0.3, Math.cos(a) * 1.35, stone, { r: [Math.cos(a) * 0.9, 0, -Math.sin(a) * 0.9] });
      head(x, hy, z, 0.85, a);
    }
    return fromBuilder(b);
  }

  // --- Tor mit Beschriftung (Intervall-Tor, Ziel); Brettfront zeigt nach +z, Breite w
  function gateFallback(width) {
    const b = new Builder(), post = 0x7a4d28, dark = 0x4a2f16, half = width / 2 - 0.6;
    b.cyl(0.34, 0.42, 7.8, 6, -half, 3.9, 0, post); b.cyl(0.34, 0.42, 7.8, 6, half, 3.9, 0, post);
    b.box(width, 0.5, 0.55, 0, 7.8, 0, post);
    b.box(width * 0.76, 3.4, 0.35, 0, 5.5, 0, dark);
    for (const x of [-width * 0.34, width * 0.34]) b.cyl(0.03, 0.03, 1.6, 4, x, 7.0, 0.1, dark);
    for (const x of [-half + 0.5, half - 0.5]) b.sph(0.32, x, 6.8, 0.45, 0xffe08a, { glow: true });
    const cols = [0xff7a3d, 0x4cc2ff];
    for (const x of [-half, half]) for (let k = 0; k < 4; k++) {
      const s = x < 0 ? 1 : -1;
      b.tri([0, 0, 0, 0, -0.9, 0, 0.56 * s, -0.45, 0.4], cols[k % 2], { p: [x + 0.4 * s, 7.4 - k * 1.0, 0.1] });
    }
    return fromBuilder(b);
  }

  function gate({ lines = ['', ''], width = 14 } = {}) {
    const key = `gate:${lines.join('|')}`;
    const label = tex(key, () => boardTexture(lines, { w: 1400, h: 454 }));
    if (!assets.gate) {
      const g = gateFallback(width);
      g.add(signPlane(width * 0.76 - 0.4, 3, label, 0, 5.5, 0.2));
      return g;
    }
    const g = new THREE.Group(), m = assetMesh('gate');
    m.scale.x = width / 14;
    g.add(m, signPlane(width * 0.47, 2.1, label, 0, 6.25, 0.63));
    return g;
  }

  // --- Schild auf Pfosten (frei beschriftbar)
  function sign({ text = '', width = 1.8 } = {}) {
    const b = new Builder();
    b.box(0.14, 2.2, 0.14, 0, 1.1, 0, 0x6b4423);
    b.box(width + 0.15, 0.95, 0.12, 0, 1.9, 0, 0x4a2f16);
    const g = fromBuilder(b);
    g.add(signPlane(width, 0.8, tex(`km:${text}`, () => boardTexture([text], { w: 512, h: 256 })), 0, 1.9, 0.07));
    return g;
  }

  function stadiumFallback(g, L, R, y, theme, loop) {
    const rg = rng(77), spos = [], scol = [], seats = [];
    const quad = (p, c) => { spos.push(...p[0], ...p[1], ...p[2], ...p[0], ...p[2], ...p[3]); for (let k = 0; k < 6; k++) scol.push(c.r, c.g, c.b); };
    const topC = new THREE.Color(theme?.grandstand ?? 0x56688a), riserC = topC.clone().lerp(new THREE.Color(0xffffff), 0.15);
    const sc0 = theme?.seating ?? 0x2c5fb8, seatCols = [sc0, sc0, sc0, sc0, sc0, sc0, 0x3a7ee0, 0xf3f3f3, theme?.seatingAccent ?? 0xd9463a];
    const rows = low ? 8 : 11, off0 = 20;
    const count = (p) => Math.round(mix(3, rows, smooth(-10, 30, p[1])));
    for (let t = 0; t < rows; t++) {
      const oA = off0 + t * 1.05, oB = oA + 1.05, yT = y + 0.7 + t * 0.62, A = loop(oA), B = loop(oB), n = A.length;
      for (let i = 0; i < n; i++) {
        const j = (i + 1) % n;
        if (count(A[i]) <= t || count(A[j]) <= t) continue;
        quad([[A[i][0], yT, A[i][1]], [B[i][0], yT, B[i][1]], [B[j][0], yT, B[j][1]], [A[j][0], yT, A[j][1]]], topC);
        quad([[A[i][0], yT - 0.62, A[i][1]], [A[i][0], yT, A[i][1]], [A[j][0], yT, A[j][1]], [A[j][0], yT - 0.62, A[j][1]]], riserC);
        const len = Math.hypot(A[j][0] - A[i][0], A[j][1] - A[i][1]), ns = Math.max(1, Math.floor(len / 0.9));
        for (let q = 0; q < ns; q++) {
          const f = (q + 0.5) / ns, ax = mix(A[i][0], A[j][0], f), az = mix(A[i][1], A[j][1], f);
          seats.push([ax + (mix(B[i][0], B[j][0], f) - ax) * 0.55, yT + 0.25, az + (mix(B[i][1], B[j][1], f) - az) * 0.55, Math.atan2(-(A[j][1] - A[i][1]), A[j][0] - A[i][0]), seatCols[Math.floor(rg() * seatCols.length)]]);
        }
      }
    }
    const sg = new THREE.BufferGeometry();
    sg.setAttribute('position', new THREE.Float32BufferAttribute(spos, 3));
    sg.setAttribute('color', new THREE.Float32BufferAttribute(scol, 3));
    sg.computeVertexNormals();
    const stand = new THREE.Mesh(track(sg), matLit); stand.receiveShadow = true; stand.castShadow = true; g.add(stand);
    if (seats.length) {
      const im = new THREE.InstancedMesh(track(new THREE.BoxGeometry(0.52, 0.34, 0.42)), track(new THREE.MeshLambertMaterial({ flatShading: true })), seats.length);
      const mt = new THREE.Matrix4(), q = new THREE.Quaternion(), e = new THREE.Euler(), one = new THREE.Vector3(1, 1, 1), c = new THREE.Color();
      seats.forEach((s, i) => { q.setFromEuler(e.set(0, s[3], 0)); mt.compose(new THREE.Vector3(s[0], s[1], s[2]), q, one); im.setMatrixAt(i, mt); im.setColorAt(i, c.set(s[4]).multiplyScalar(0.9 + rg() * 0.2)); });
      im.receiveShadow = true; g.add(im);
    }
    // Dach und Rückwand der Haupttribüne
    const sb = new Builder(), zr = R + off0 + rows * 1.05;
    sb.box(L + 26, 0.45, 13, 0, y + 13.1, zr - 4, 0xf4efe6, { r: [-0.08, 0, 0] });
    sb.box(L + 26.2, 0.5, 0.6, 0, y + 12.7, zr - 10, 0xff7a3d);
    for (let x = -50; x <= 50; x += 20) { sb.box(0.55, 13, 0.55, x, y + 6.5, zr + 1, 0xdcd5c8); sb.box(0.55, 13, 0.55, x, y + 6.5, zr - 9.5, 0xdcd5c8); }
    sb.box(L + 26, 12, 0.6, 0, y + 6, zr + 2.2, 0xe9dfcf);
    return sb;
  }

  // gate (H11c, Stadion auf Klaus Island): lässt auf der Zielgeradenseite (Süd) zwei Lücken für die Straße frei – das Tribünenmodul
  // bei x ≈ L/8 (Zufahrt) und das erste Kurvenmodul an Kurve 1 (Rückweg zur Küste)
  function grandstands(L, R, y, gate = false) {
    const placements = [], radius = R + 26.39;
    // Geraden: Front nach innen. Die Tribünen an der Zielgeraden sind am höchsten.
    const straightCount = Math.max(1, Math.floor(L / 20));
    for (const side of [-1, 1]) {
      for (let i = 0; i < straightCount; i++) {
        const x = ((i + 0.5) / straightCount - 0.5) * L;
        if (gate && side > 0 && x > 0 && x < L / 4) continue;
        placements.push([x, radius * side, side > 0 ? Math.PI : 0, side > 0 ? 1.12 : 0.65]);
      }
      // Kurven: je ein Bogen von Modulen, Front zum Kurvenmittelpunkt.
      const curveCount = Math.max(1, Math.floor(Math.PI * radius / 24));
      for (let i = 0; i < curveCount; i++) {
        if (gate && side > 0 && i === 0) continue;
        const a = Math.PI * (i + 0.5) / curveCount;
        const dx = side * Math.sin(a), dz = Math.cos(a);
        placements.push([side * L / 2 + dx * radius, dz * radius, Math.atan2(-dx, -dz), 0.75]);
      }
    }
    const stand = new THREE.InstancedMesh(assetGeometry('grandstand'), matLit, placements.length);
    stand.name = 'grandstand';
    stand.userData.placements = placements;       // H17c: Platzierung der Module [x, z, Drehung, Höhenmaßstab] (Publikum auf den Tribünen)
    stand.castShadow = stand.receiveShadow = true;
    const section = new THREE.Object3D();
    placements.forEach(([x, z, rot, height], i) => {
      section.position.set(x, y, z);
      section.rotation.y = rot;
      section.scale.y = height;
      section.updateMatrix();
      stand.setMatrixAt(i, section.matrix);
    });
    stand.computeBoundingSphere();
    return stand;
  }

  // --- Stadion-Bauteile (Koordinaten wie die Bahn: x Ost, z = -y; Bahn gegen den Uhrzeigersinn)
  function stadium({ L = 84.39, R = 36.5, lanes = 8, laneW = 1.22, y = 1.52, theme = null, gate = false } = {}) {
    const belag = new THREE.Color(theme?.walkway ?? 0xc94d34), lineC = theme?.laneLine ?? 0xffffff, edgeC = theme?.walkwayEdge ?? 0xd8cfb4;
    const g = new THREE.Group();
    const W8 = lanes * laneW;
    const loop = (off) => {
      const r = R + off, pts = [], ns = 8, na = 40;
      for (let i = 0; i < ns; i++) pts.push([-L / 2 + L * i / ns, r]);
      for (let i = 0; i < na; i++) { const a = Math.PI * i / na; pts.push([L / 2 + r * Math.sin(a), r * Math.cos(a)]); }
      for (let i = 0; i < ns; i++) pts.push([L / 2 - L * i / ns, -r]);
      for (let i = 0; i < na; i++) { const a = Math.PI * i / na; pts.push([-L / 2 - r * Math.sin(a), -r * Math.cos(a)]); }
      return pts;
    };
    // Bahn, Linien: ein Netz mit Scheitelfarben; Linien ≥ 0,1 m breit und leicht erhöht
    const pos = [], col = [];
    const strip = (a, bOff, yy, color) => {
      const A = loop(a), B = loop(bOff), n = A.length, c = new THREE.Color(color);
      for (let i = 0; i < n; i++) {
        const j = (i + 1) % n;
        for (const p of [A[i], B[i], A[j], A[j], B[i], B[j]]) { pos.push(p[0], yy, p[1]); col.push(c.r, c.g, c.b); }
      }
    };
    for (let k = 0; k < lanes; k++) strip(k * laneW, (k + 1) * laneW, y, k % 2 ? belag.getHex() : belag.clone().multiplyScalar(0.96).getHex());
    strip(W8 + 0.5, W8 + 2.2, y - 0.02, edgeC);
    for (let k = 0; k <= lanes; k++) strip(k * laneW - 0.07, k * laneW + 0.07, y + 0.03, lineC);
    strip(-0.45, 0, y + 0.03, 0xf4f4f4); strip(W8, W8 + 0.5, y + 0.02, 0xe8e0d0);
    const tg = new THREE.BufferGeometry();
    tg.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
    tg.setAttribute('color', new THREE.Float32BufferAttribute(col, 3));
    tg.computeVertexNormals();
    // Normalen nach oben erzwingen (Dreiecke der Streifen haben je nach Richtung wechselnde Umlaufrichtung)
    const nn = tg.attributes.normal; for (let i = 0; i < nn.count; i++) if (nn.getY(i) < 0) nn.setXYZ(i, -nn.getX(i), -nn.getY(i), -nn.getZ(i));
    const trackMat = track(new THREE.MeshLambertMaterial({ vertexColors: true, side: THREE.DoubleSide, polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -2 }));
    const trackMesh = new THREE.Mesh(track(tg), trackMat); trackMesh.receiveShadow = true; g.add(trackMesh);
    // Ziellinie am Ende der Zielgeraden (x = L/2)
    const fl = new Builder(); fl.box(0.45, 0.05, W8, L / 2, y + 0.05, R + W8 / 2, 0xffffff);
    const flm = fromBuilder(fl, false); flm.children.forEach((m) => { m.material = trackMat; m.geometry.setAttribute('color', m.geometry.attributes.color); }); g.add(flm);
    // Rasen mit Spielfeldlinien
    const inner = loop(-0.45), shp = new THREE.Shape();
    inner.forEach((p, i) => (i ? shp.lineTo(p[0], -p[1]) : shp.moveTo(p[0], -p[1])));
    const ig = new THREE.ShapeGeometry(shp); ig.rotateX(-Math.PI / 2); ig.translate(0, y - 0.04, 0);
    const uv = ig.attributes.uv, ip = ig.attributes.position;
    for (let i = 0; i < uv.count; i++) uv.setXY(i, (ip.getX(i) + 60) / 120, (-ip.getZ(i) + 40) / 80);
    const turf = tex('turf', () => makeTexture(1440, 960, (c, w, h) => {
      const px = (x) => (x + 60) * 12, py = (yy) => (40 - yy) * 12;
      for (let k = 0; k < 16; k++) { c.fillStyle = k % 2 ? '#6fae48' : '#7dbb54'; c.fillRect(k * 90, 0, 90, h); }
      c.strokeStyle = 'rgba(255,255,255,.92)'; c.lineWidth = 3.2;
      c.strokeRect(px(-52.5), py(34), 105 * 12, 68 * 12); c.beginPath(); c.moveTo(px(0), py(34)); c.lineTo(px(0), py(-34)); c.stroke();
      c.beginPath(); c.arc(px(0), py(0), 9.15 * 12, 0, 7); c.stroke();
      for (const sd of [-1, 1]) { c.strokeRect(sd > 0 ? px(52.5 - 16.5) : px(-52.5), py(20.16), 16.5 * 12, 40.32 * 12); c.strokeRect(sd > 0 ? px(52.5 - 5.5) : px(-52.5), py(9.16), 5.5 * 12, 18.32 * 12); }
    }));
    const turfMesh = new THREE.Mesh(track(ig), track(new THREE.MeshLambertMaterial({ map: turf, side: THREE.DoubleSide }))); turfMesh.receiveShadow = true; g.add(turfMesh);
    // Der Tribünenring beginnt hinter dem Freiraum für die Bar an der Zielgeraden.
    if (assets.grandstand) g.add(grandstands(L, R, y, gate));
    const sb = assets.grandstand ? new Builder() : stadiumFallback(g, L, R, y, theme, loop);
    for (const [x, z] of [[-86, -70], [88, -68], [-90, 72], [90, 74]]) {
      sb.cyl(0.35, 0.55, 32, 6, x, y + 14, z, 0x8a8f99);
      const head = new THREE.Object3D(); head.position.set(x, y + 30, z); head.lookAt(0, y + 18, 0);
      head.updateMatrix();
      sb.box(7, 2.6, 0.6, 0, 0, 0, 0x6a6f79, { p: [x, y + 30, z], q: head.quaternion });
      sb.box(6.4, 2.1, 0.1, 0, 0, 0.36, 0xfff1c0, { p: [x, y + 30, z], q: head.quaternion, glow: true });
    }
    g.add(fromBuilder(sb));
    g.userData = { y, apronZ: R + W8 + 2.2 + 3.6, finishX: L / 2, zInner: R };
    return g;
  }

  const builders = { lighthouse, pier, wreck, boat, barrel, chest, bar, duck, monkey_statue_5: monkeyStatue5, gate, sign, stadium };

  function make(type, opts = {}) {
    let o;
    if (VARIANTS.has(type)) {
      const list = variantsOf(type);
      const { geometry, material, name } = list[(opts.variant || 0) % list.length];
      o = new THREE.Mesh(geometry, material);
      o.name = name;
      o.castShadow = o.receiveShadow = true;
    } else if (builders[type]) o = builders[type](opts);
    else { o = new THREE.Group(); }
    o.userData.type = type;
    if (opts.scale) o.scale.multiplyScalar(opts.scale);
    return o;
  }

  // Instanzen in räumliche Zellen (300 m) und Varianten aufteilen: Sichtbarkeitsprüfung und Schatten pro Zelle.
  // transforms: [{x, y, z, rot, scale, sx?, sy?, sz?, color?}] in Weltkoordinaten.
  function instanced(type, transforms, { cell = 300 } = {}) {
    const vars = variantsOf(type), group = new THREE.Group(), buckets = new Map();
    transforms.forEach((t, i) => {
      const v = i % vars.length, key = `${Math.floor(t.x / cell)}|${Math.floor(t.z / cell)}|${v}`;
      if (!buckets.has(key)) buckets.set(key, { v, list: [] });
      buckets.get(key).list.push(t);
    });
    const m4 = new THREE.Matrix4(), q = new THREE.Quaternion(), e = new THREE.Euler(), p = new THREE.Vector3(), s = new THREE.Vector3(), col = new THREE.Color();
    for (const { v, list } of buckets.values()) {
      const { geometry, material, name } = vars[v];
      const im = new THREE.InstancedMesh(geometry, material, list.length);
      im.name = name;
      list.forEach((t, i) => {
        q.setFromEuler(e.set(0, t.rot || 0, 0)); p.set(t.x, t.y, t.z);
        const k = t.scale || 1; s.set((t.sx || 1) * k, (t.sy || 1) * k, (t.sz || 1) * k);
        im.setMatrixAt(i, m4.compose(p, q, s));
        const shade = t.shade ?? 1; col.setRGB(shade, shade, shade); im.setColorAt(i, col);
      });
      im.instanceMatrix.needsUpdate = true;
      im.castShadow = type !== 'bush'; im.receiveShadow = true;
      im.computeBoundingSphere();
      group.add(im);
    }
    group.userData.type = type;
    return group;
  }

  return {
    make, instanced,
    dispose() { for (const d of disposables) d.dispose?.(); disposables.length = 0; texCache.clear(); sceneGeometries.clear(); },
  };
}
