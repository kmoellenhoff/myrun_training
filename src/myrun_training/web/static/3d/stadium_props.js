// H17a: Modelle für das Piraten-Sportfest im Innenraum der 400-m-Bahn (eigene prozedurale Low-Poly-Entwürfe).
// Schnittstelle: createStadiumProps(props, quality) → { build(objects, {y}) → { group, parts, stats }, make(type, opts), dispose() }.
// Alle Teile sind aus wenigen gemergten Netzen mit Scheitelfarben aufgebaut (Stil wie props.js), Wiederholungen (Truhen,
// Kugeln, Fähnchen) laufen über InstancedMesh, Materialien und Geometrien werden geteilt.
// Hommage-Regeln: nur eigene Gestaltung, nichts Geschütztes; der Pirat in der Hängematte ist eine eigene generische Figur
// (Kopftuch, Ringelshirt, Stiefel). Reine Anzeige, keine Netzkommunikation.
import { THREE } from './engine.js';
import { rng } from './noise.js';
import { seatSlots, ringFraction, waveLevel, waveModuleActive, parrotPose } from './stadium_fun.js';      // H17c

export const TURF_Y = 1.48;                       // Höhe des Rasens im Stadion (props.js: y − 0,04)
export const HAMMOCK_SAG_Y = 1.15;                // tiefster Punkt des Hängemattentuchs über dem Rasen (Maßstab 1)
// Typen dieses Moduls; `monkey_statue_5` und `chest` gibt es auch in props.js, im Innenraum übernimmt dieses Modul sie.
export const STADIUM_TYPES = [
  'monkey_statue_5', 'map_decal', 'pirate_ship', 'shot_ring', 'cannonball_pile', 'cannonball', 'hammer_cage',
  'javelin_runway', 'harpoon', 'barrel', 'cannon', 'chest', 'hammock', 'pirate_npc', 'water_pit', 'duck', 'plank',
  'kraken', 'sand_pit', 'shovel', 'wheelbarrow', 'dig_flag', 'bottle',
];
// Qualitätsstufe „niedrig“: nur Statue, Schiff, Truhen, Karte
export const LOW_TYPES = ['monkey_statue_5', 'pirate_ship', 'chest', 'map_decal'];
// Mögliche Stellen der Gummiente im Wassergraben (Versatz in Kurskoordinaten (x, y) zur Mitte des Grabens, Graben ohne Drehung)
export const DUCK_SPOTS = [[-2.5, 1.5], [0.5, -2.0], [2.5, 2.2], [-3.0, -2.3], [4.0, -0.2]];

const UP = new THREE.Vector3(0, 1, 0);
const V = (x = 0, y = 0, z = 0) => new THREE.Vector3(x, y, z);

// ------------------------------------------------------------------ Bausteine
class Builder {
  constructor() { this.lit = []; this.glow = []; }
  geo(g, { p = [0, 0, 0], r = [0, 0, 0], q = null, s = [1, 1, 1], c = 0xffffff, glow = false } = {}) {
    const m = new THREE.Matrix4().compose(V(...p), q || new THREE.Quaternion().setFromEuler(new THREE.Euler(...r)), V(...s));
    (glow ? this.glow : this.lit).push({ g, m, c: new THREE.Color(c) });
    return this;
  }
  box(w, h, d, x, y, z, c, o = {}) { return this.geo(new THREE.BoxGeometry(w, h, d), { p: [x, y, z], c, ...o }); }
  cyl(rt, rb, h, seg, x, y, z, c, o = {}) { return this.geo(new THREE.CylinderGeometry(rt, rb, h, seg), { p: [x, y, z], c, ...o }); }
  sph(r, x, y, z, c, o = {}) { return this.geo(new THREE.SphereGeometry(r, o.ws || 7, o.hs || 5), { p: [x, y, z], c, ...o }); }
  cone(r, h, seg, x, y, z, c, o = {}) { return this.geo(new THREE.ConeGeometry(r, h, seg), { p: [x, y, z], c, ...o }); }
  tri(pts, c, o = {}) {
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.Float32BufferAttribute(pts, 3));
    return this.geo(g, { c, ...o });
  }
  // Stab zwischen zwei Punkten (Radius r0 am Anfang, r1 am Ende)
  rod(a, b, r0, r1, seg, c, o = {}) {
    const d = V(b[0] - a[0], b[1] - a[1], b[2] - a[2]), len = d.length();
    if (len < 1e-6) return this;
    const q = new THREE.Quaternion().setFromUnitVectors(UP, d.normalize());
    return this.cyl(r1, r0, len, seg, (a[0] + b[0]) / 2, (a[1] + b[1]) / 2, (a[2] + b[2]) / 2, c, { q, ...o });
  }
  static merge(list) {
    if (!list.length) return null;
    const pos = [], col = [];
    for (const { g, m, c } of list) {
      const ng = g.index ? g.toNonIndexed() : g.clone();
      ng.applyMatrix4(m);
      const p = ng.attributes.position;
      for (let i = 0; i < p.count; i++) { pos.push(p.getX(i), p.getY(i), p.getZ(i)); col.push(c.r, c.g, c.b); }
      ng.dispose(); g.dispose();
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

function makeTexture(w, h, draw) {
  const cv = document.createElement('canvas');
  cv.width = w; cv.height = h;
  draw(cv.getContext('2d'), w, h);
  const t = new THREE.CanvasTexture(cv);
  t.colorSpace = THREE.SRGBColorSpace;
  t.anisotropy = 4;
  return t;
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

// Rumpf als Spantenkörper entlang x (Bug bei +x), Maße wie ein Boot: Länge L, Breite W, Tiefe D
const hullW = (u, W) => { const a = (u + 0.15) / 1.15; return (W / 2) * Math.sqrt(Math.max(0, 1 - a * a)); };
const hullTop = (u, D) => D * 0.5 * (1 + 0.45 * u * u * (u > 0 ? 1.4 : 0.8));
function hullLoft(L, W, D) {
  const n = 12, pos = [], idx = [];
  for (let i = 0; i <= n; i++) {
    const u = -1 + 2 * i / n, w = hullW(u, W), top = hullTop(u, D), bot = -D * (0.55 + 0.35 * (1 - Math.abs(u) ** 2)), x = u * L / 2;
    pos.push(x, top, -w, x, bot * 0.45, -w * 0.78, x, bot, 0, x, bot * 0.45, w * 0.78, x, top, w);
    if (i > 0) for (let j = 0; j < 4; j++) { const A = (i - 1) * 5 + j, B = i * 5 + j; idx.push(A, B, A + 1, A + 1, B, B + 1); }
  }
  idx.push(0, 1, 2, 0, 2, 3, 0, 3, 4);
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
  g.setIndex(idx);
  return g;
}

// Segel als Gitter zwischen vier Ecken (a, b, c, d gegen den Uhrzeigersinn, vorn gesehen), mit leichter Wölbung in z
function sailGeometry(corners, nu, nv, billow, flipU = false) {
  const [a, b, c, d] = corners, pos = [], uv = [], idx = [];
  const lerp3 = (p, q, t) => [p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t];
  for (let j = 0; j <= nv; j++) for (let i = 0; i <= nu; i++) {
    const u = i / nu, v = j / nv, lo = lerp3(a, b, u), hi = lerp3(d, c, u), p = lerp3(lo, hi, v);
    pos.push(p[0], p[1], billow * Math.sin(Math.PI * u) * Math.sin(Math.PI * v));
    uv.push(flipU ? 1 - u : u, v);
  }
  for (let j = 0; j < nv; j++) for (let i = 0; i < nu; i++) {
    const A = j * (nu + 1) + i, B = A + 1, C = A + nu + 1, D = C + 1;
    if (flipU) idx.push(A, B, C, B, D, C); else idx.push(A, C, B, B, C, D);
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
  g.setAttribute('uv', new THREE.Float32BufferAttribute(uv, 2));
  g.setIndex(idx);
  g.computeVertexNormals();
  return g;
}

// ------------------------------------------------------------------ Hauptfunktion
export function createStadiumProps(props, quality = 'mittel') {
  const low = quality === 'niedrig';
  const disposables = [];
  const track = (o) => { disposables.push(o); return o; };
  const matLit = track(new THREE.MeshLambertMaterial({ vertexColors: true, flatShading: true, side: THREE.DoubleSide }));
  const matGlow = track(new THREE.MeshBasicMaterial({ vertexColors: true, color: new THREE.Color(3, 3, 3) }));      // G1: HDR-Wert über der Bloom-Schwelle (leuchtet nur hier)
  const texCache = new Map();
  const tex = (key, make) => { if (!texCache.has(key)) texCache.set(key, track(make())); return texCache.get(key); };

  // geteilte Geometrien (je Schlüssel einmal gebaut)
  const parts = new Map();
  const part = (key, fn) => {
    if (!parts.has(key)) { const b = fn(); parts.set(key, { lit: b.geometry() && track(b.geometry()), glow: b.glowGeometry() && track(b.glowGeometry()) }); }
    return parts.get(key);
  };
  const meshFrom = (key, fn, shadow = true) => {
    const p = part(key, fn), g = new THREE.Group();
    if (p.lit) { const m = new THREE.Mesh(p.lit, matLit); m.castShadow = shadow; m.receiveShadow = true; g.add(m); }
    if (p.glow) { const m = new THREE.Mesh(p.glow, matGlow); g.add(m); }
    return g;
  };

  // ---- Texturen
  const haloTexture = () => tex('halo', () => makeTexture(64, 64, (c, w, h) => {
    const g = c.createRadialGradient(w / 2, h / 2, 0, w / 2, h / 2, w / 2);
    g.addColorStop(0, 'rgba(255,255,255,1)'); g.addColorStop(0.25, 'rgba(255,255,255,.65)'); g.addColorStop(1, 'rgba(255,255,255,0)');
    c.fillStyle = g; c.fillRect(0, 0, w, h);
  }));
  const puffTexture = () => tex('puff', () => makeTexture(64, 64, (c, w, h) => {
    const g = c.createRadialGradient(w / 2, h / 2, 0, w / 2, h / 2, w / 2);
    g.addColorStop(0, 'rgba(255,255,255,.9)'); g.addColorStop(0.55, 'rgba(255,255,255,.5)'); g.addColorStop(1, 'rgba(255,255,255,0)');
    c.fillStyle = g; c.fillRect(0, 0, w, h);
  }));

  // ---- Schatzkarte auf dem Rasen: Pergament mit gestrichelter Route, großem X am Sockel, Kompassrose
  const MAP_W = 44, MAP_H = 28, PPM = 25;
  function mapTexture() {
    return tex('map', () => makeTexture(MAP_W * PPM, MAP_H * PPM, (c, W, H) => {
      const r = rng(31), px = (x) => (x + MAP_W / 2) * PPM, py = (y) => (MAP_H / 2 - y) * PPM;
      // unregelmäßiger Pergamentumriss
      const blob = [], N = 64;
      for (let i = 0; i < N; i++) {
        const a = i / N * Math.PI * 2, ex = Math.cos(a), ey = Math.sin(a), k = Math.max(Math.abs(ex) * 0.5, Math.abs(ey) * 0.5 * W / H) ;
        const rx = (W / 2 - 26) * Math.min(1, 0.5 / Math.max(k, 0.01) * 0.5 + 0.5), ry = (H / 2 - 26) * Math.min(1, 0.5 / Math.max(k, 0.01) * 0.5 + 0.5);
        blob.push([W / 2 + ex * rx * (0.96 + r() * 0.06), H / 2 + ey * ry * (0.94 + r() * 0.08)]);
      }
      const outline = () => { c.beginPath(); blob.forEach(([x, y], i) => (i ? c.lineTo(x, y) : c.moveTo(x, y))); c.closePath(); };
      outline();
      const g = c.createLinearGradient(0, 0, W, H); g.addColorStop(0, '#ecdcae'); g.addColorStop(0.5, '#dcc388'); g.addColorStop(1, '#cfb06f');
      c.fillStyle = g; c.fill();
      c.save(); outline(); c.clip();
      for (let i = 0; i < 70; i++) { c.fillStyle = `rgba(120,80,30,${0.03 + r() * 0.05})`; c.beginPath(); c.arc(r() * W, r() * H, 10 + r() * 60, 0, 7); c.fill(); }
      c.restore();
      outline(); c.strokeStyle = 'rgba(92,52,20,.75)'; c.lineWidth = 12; c.stroke();
      outline(); c.strokeStyle = 'rgba(60,32,12,.55)'; c.lineWidth = 3; c.stroke();
      // Küstenlinie der Schatzinsel (Mitte) und Wellen
      c.fillStyle = 'rgba(143,170,150,.45)'; c.strokeStyle = 'rgba(86,70,40,.8)'; c.lineWidth = 4;
      c.beginPath();
      for (let i = 0; i <= 40; i++) { const a = i / 40 * Math.PI * 2, k = 1 + 0.16 * Math.sin(a * 3 + 0.5) + 0.1 * Math.sin(a * 5 + 2); const x = px(Math.cos(a) * 15.5 * k), y = py(Math.sin(a) * 9.2 * k); i ? c.lineTo(x, y) : c.moveTo(x, y); }
      c.closePath(); c.fill(); c.stroke();
      c.strokeStyle = 'rgba(60,100,130,.55)'; c.lineWidth = 3;
      for (const [x, y] of [[-19.5, 11], [-16, -12.2], [18.5, 11.3], [20, -3], [-20, 1], [12, 12.4], [-4, -13]]) {
        c.beginPath(); c.moveTo(px(x - 0.9), py(y)); c.quadraticCurveTo(px(x - 0.45), py(y + 0.45), px(x), py(y)); c.quadraticCurveTo(px(x + 0.45), py(y - 0.45), px(x + 0.9), py(y)); c.stroke();
      }
      // kleine Zeichen: Palmen, Totenkopf, Berge
      c.fillStyle = 'rgba(52,110,60,.85)';
      for (const [x, y] of [[-10, 5.5], [-12.5, 1.2], [11, 6], [13.5, 1], [-6.5, -6.5], [10.5, -5.2]]) {
        c.beginPath(); c.arc(px(x), py(y), 11, 0, 7); c.fill();
        c.strokeStyle = 'rgba(80,50,20,.9)'; c.lineWidth = 4; c.beginPath(); c.moveTo(px(x), py(y)); c.lineTo(px(x), py(y - 0.9)); c.stroke();
      }
      c.fillStyle = 'rgba(95,80,60,.85)';
      for (const [x, y] of [[-3.5, 6.5], [-1.5, 7.2], [3, 6.8]]) { c.beginPath(); c.moveTo(px(x - 1.1), py(y - 0.8)); c.lineTo(px(x), py(y + 1)); c.lineTo(px(x + 1.1), py(y - 0.8)); c.closePath(); c.fill(); }
      c.fillStyle = 'rgba(40,30,25,.85)';
      for (const [x, y] of [[-17.5, -5.5], [16.5, 7.5]]) { c.beginPath(); c.arc(px(x), py(y), 13, 0, 7); c.fill(); c.fillRect(px(x) - 8, py(y) + 6, 16, 9); c.fillStyle = '#ecdcae'; c.beginPath(); c.arc(px(x) - 5, py(y) - 1, 3.5, 0, 7); c.arc(px(x) + 5, py(y) - 1, 3.5, 0, 7); c.fill(); c.fillStyle = 'rgba(40,30,25,.85)'; }
      // gestrichelter Weg vom Schiff (oben) zum X am Sockel
      const route = [[-5, 12], [-13, 9.5], [-18, 4], [-11.5, -0.5], [-17, -6], [-9, -11.5], [0, -12], [7.2, -10.6]];
      c.strokeStyle = '#9c2b1c'; c.lineWidth = 8; c.lineCap = 'round'; c.setLineDash([22, 16]);
      c.beginPath(); c.moveTo(px(route[0][0]), py(route[0][1]));
      for (let i = 1; i < route.length - 1; i++) { const mx = (route[i][0] + route[i + 1][0]) / 2, my = (route[i][1] + route[i + 1][1]) / 2; c.quadraticCurveTo(px(route[i][0]), py(route[i][1]), px(mx), py(my)); }
      c.lineTo(px(route[route.length - 1][0]), py(route[route.length - 1][1])); c.stroke(); c.setLineDash([]);
      // kleiner Schiffsstart
      c.fillStyle = '#5b3a1f'; c.beginPath(); c.moveTo(px(-6.6), py(12.4)); c.lineTo(px(-3.4), py(12.4)); c.lineTo(px(-4.2), py(11.3)); c.lineTo(px(-5.8), py(11.3)); c.closePath(); c.fill();
      c.fillStyle = '#f3ead2'; c.beginPath(); c.moveTo(px(-5), py(14.6)); c.lineTo(px(-5), py(12.5)); c.lineTo(px(-3.7), py(12.5)); c.closePath(); c.fill();
      // großes X
      const X = [7.2, -10.6], s = 1.9 * PPM;
      c.lineCap = 'butt'; c.strokeStyle = 'rgba(60,10,5,.6)'; c.lineWidth = 26;
      c.beginPath(); c.moveTo(px(X[0]) - s, py(X[1]) - s); c.lineTo(px(X[0]) + s, py(X[1]) + s); c.moveTo(px(X[0]) + s, py(X[1]) - s); c.lineTo(px(X[0]) - s, py(X[1]) + s); c.stroke();
      c.strokeStyle = '#c4261a'; c.lineWidth = 17;
      c.beginPath(); c.moveTo(px(X[0]) - s, py(X[1]) - s); c.lineTo(px(X[0]) + s, py(X[1]) + s); c.moveTo(px(X[0]) + s, py(X[1]) - s); c.lineTo(px(X[0]) - s, py(X[1]) + s); c.stroke();
      // Kompassrose unten rechts
      const cx = px(17), cy = py(-9), R = 3.2 * PPM;
      c.strokeStyle = 'rgba(70,40,15,.9)'; c.lineWidth = 4; c.beginPath(); c.arc(cx, cy, R * 0.72, 0, 7); c.stroke();
      for (let k = 0; k < 8; k++) {
        const a = k * Math.PI / 4 - Math.PI / 2, rr = k % 2 ? R * 0.55 : R, hw = k % 2 ? 0.2 : 0.26;
        c.fillStyle = k % 2 ? 'rgba(120,80,40,.9)' : (k === 0 ? '#b0261a' : 'rgba(70,40,15,.95)');
        c.beginPath(); c.moveTo(cx + Math.cos(a) * rr, cy + Math.sin(a) * rr); c.lineTo(cx + Math.cos(a + 1.5708) * R * hw * 0.5, cy + Math.sin(a + 1.5708) * R * hw * 0.5); c.lineTo(cx, cy); c.lineTo(cx + Math.cos(a - 1.5708) * R * hw * 0.5, cy + Math.sin(a - 1.5708) * R * hw * 0.5); c.closePath(); c.fill();
      }
      c.fillStyle = 'rgba(70,40,15,.95)'; c.font = `bold ${Math.floor(R * 0.42)}px sans-serif`; c.textAlign = 'center'; c.textBaseline = 'middle';
      c.fillText('N', cx, cy - R * 1.22);
    }));
  }

  // ---- Segel mit Rundenzahl und Totenkopfflagge (eigene Gestaltung)
  function makeSail() {
    const cv = document.createElement('canvas'); cv.width = 512; cv.height = 512;
    const c = cv.getContext('2d'), t = track(new THREE.CanvasTexture(cv));
    t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 4;
    const r = rng(8);
    const draw = (n) => {
      c.clearRect(0, 0, 512, 512);
      const g = c.createLinearGradient(0, 0, 512, 512); g.addColorStop(0, '#efe3c4'); g.addColorStop(1, '#d8c79b');
      c.fillStyle = g; c.fillRect(0, 0, 512, 512);
      for (let i = 0; i < 40; i++) { c.fillStyle = `rgba(110,80,40,${0.04 + r() * 0.05})`; c.beginPath(); c.arc(r() * 512, r() * 512, 10 + r() * 40, 0, 7); c.fill(); }
      c.strokeStyle = 'rgba(120,90,50,.45)'; c.lineWidth = 2;
      for (let y = 64; y < 512; y += 64) { c.beginPath(); c.moveTo(0, y); c.lineTo(512, y); c.stroke(); }
      c.strokeStyle = '#8c2a1c'; c.lineWidth = 16; c.strokeRect(18, 18, 476, 476);
      c.fillStyle = '#7a1f14'; c.textAlign = 'center'; c.textBaseline = 'alphabetic';
      c.font = '800 112px "DejaVu Sans", sans-serif'; c.fillText('Runde', 256, 190);
      const s = String(n); c.font = `900 ${s.length > 2 ? 190 : 270}px "DejaVu Sans", sans-serif`; c.fillText(s, 256, 450);
      // Flicken und ausgefranster Saum unten (durchsichtig, Alphatest)
      c.fillStyle = '#b79a62'; c.fillRect(380, 40, 70, 60); c.strokeStyle = '#6a5230'; c.setLineDash([6, 5]); c.strokeRect(380, 40, 70, 60); c.setLineDash([]);
      c.globalCompositeOperation = 'destination-out';
      for (let x = 0; x < 512; x += 28) { c.beginPath(); c.moveTo(x, 512); c.lineTo(x + 14, 492 - (x * 7 % 17)); c.lineTo(x + 28, 512); c.fill(); }
      c.beginPath(); c.arc(70, 120, 17, 0, 7); c.fill();
      c.globalCompositeOperation = 'source-over';
      t.needsUpdate = true;
    };
    draw(1);
    return { texture: t, draw };
  }
  const flagTexture = () => tex('flag', () => makeTexture(256, 168, (c, w, h) => {
    c.fillStyle = '#16161c'; c.fillRect(0, 0, w, h);
    c.strokeStyle = '#d8392f'; c.lineWidth = 8; c.strokeRect(6, 6, w - 12, h - 12);
    // Totenkopf mit Kopftuch und gekreuzten Rudern (eigene Gestaltung)
    c.strokeStyle = '#d9cfae'; c.lineWidth = 11; c.lineCap = 'round';
    c.beginPath(); c.moveTo(60, 128); c.lineTo(196, 40); c.moveTo(196, 128); c.lineTo(60, 40); c.stroke();
    c.fillStyle = '#d9cfae'; c.beginPath(); c.ellipse(128, 76, 36, 33, 0, 0, 7); c.fill(); c.fillRect(110, 96, 36, 22);
    c.fillStyle = '#d8392f'; c.beginPath(); c.moveTo(94, 62); c.quadraticCurveTo(128, 30, 162, 62); c.lineTo(162, 70); c.quadraticCurveTo(128, 50, 94, 70); c.closePath(); c.fill();
    c.fillStyle = '#16161c';
    c.beginPath(); c.ellipse(114, 80, 9, 11, 0, 0, 7); c.ellipse(142, 80, 9, 11, 0, 0, 7); c.fill();
    c.beginPath(); c.moveTo(128, 90); c.lineTo(123, 100); c.lineTo(133, 100); c.closePath(); c.fill();
    for (let i = 0; i < 4; i++) c.fillRect(114 + i * 9, 106, 3, 11);
  }));

  // ------------------------------------------------------------------ Modelle
  // --- Affenstatue mit fünf Köpfen auf fünfeckigem Sockel; Köpfe einzeln drehbar, Augen und Glühen schaltbar
  function statue() {
    const g = new THREE.Group();
    g.add(meshFrom('statue_body', () => {
      const b = new Builder(), stone = 0x9a9486, moss = 0x6a8f4e;
      b.cyl(3.7, 4.0, 0.8, 5, 0, 0.4, 0, 0x7f796d); b.cyl(2.9, 3.3, 0.7, 5, 0, 1.15, 0, 0x8a8475);
      b.cyl(1.0, 1.5, 4.0, 5, 0, 3.5, 0, stone);
      b.cyl(1.6, 1.15, 0.5, 5, 0, 5.75, 0, moss);
      for (let k = 0; k < 4; k++) {
        const a = k * Math.PI / 2 + Math.PI / 4, hy = k % 2 ? 5.1 : 4.1;
        b.cyl(0.35, 0.5, 1.4, 6, Math.sin(a) * 1.35, hy - 0.3, Math.cos(a) * 1.35, stone, { r: [Math.cos(a) * 0.9, 0, -Math.sin(a) * 0.9] });
      }
      return b;
    }));
    const stone = 0x9a9486, moss = 0x6a8f4e;
    const headPart = () => part('statue_head', () => {
      const b = new Builder();
      b.sph(0.8, 0, 0, 0, stone, { ws: 8, hs: 6 });
      b.sph(0.42, 0, -0.25, 0.65, 0xb3ad9d, { ws: 7, hs: 5 });
      b.sph(0.34, -0.85, 0.1, 0, stone, { ws: 6, hs: 5 }); b.sph(0.34, 0.85, 0.1, 0, stone, { ws: 6, hs: 5 });
      b.box(0.5, 0.07, 0.1, 0, -0.5, 0.95, 0x2a2a2a);
      b.box(1.7, 0.22, 0.7, 0, 0.62, 0.35, moss);
      return b;
    });
    const eyeGeo = tex('eye_geo', () => new THREE.SphereGeometry(0.13, 6, 4));
    const eyeMat = track(new THREE.MeshBasicMaterial({ color: 0x1a1a1a }));
    const haloMat = track(new THREE.SpriteMaterial({ map: haloTexture(), color: 0xfff08a, transparent: true, opacity: 0, blending: THREE.AdditiveBlending, depthWrite: false, fog: false }));
    const heads = [];
    const spec = [[0, 7.0, 0, 1.15, 0]];
    for (let k = 0; k < 4; k++) { const a = k * Math.PI / 2 + Math.PI / 4; spec.push([Math.sin(a) * 2.3, k % 2 ? 5.1 : 4.1, Math.cos(a) * 2.3, 0.85, a]); }
    for (const [x, y, z, s, rest] of spec) {
      const pivot = new THREE.Group(); pivot.position.set(x, y, z); pivot.scale.setScalar(s); pivot.rotation.y = rest;
      const hp = headPart(), hm = new THREE.Mesh(hp.lit, matLit); hm.castShadow = hm.receiveShadow = true; pivot.add(hm);
      const eyes = [], halos = [];
      for (const sx of [-1, 1]) {
        const e = new THREE.Mesh(eyeGeo, eyeMat); e.position.set(sx * 0.28, 0.22, 0.73); pivot.add(e); eyes.push(e);
        const h = new THREE.Sprite(haloMat); h.position.set(sx * 0.28, 0.22, 0.85); h.scale.setScalar(2.0); h.visible = false; pivot.add(h); halos.push(h);
      }
      g.add(pivot); heads.push({ pivot, rest, eyes, halos });
    }
    const dark = new THREE.Color(0x1a1a1a), bright = new THREE.Color(0xfff07a);
    const state = { glow: 0 };
    g.userData.parts = {
      heads, eyeMat, haloMat,
      get glow() { return state.glow; },
      // a: 0 = aus … 1 = volle Helligkeit
      setGlow(a) {
        state.glow = a;
        eyeMat.color.copy(dark).lerp(bright, a);
        haloMat.opacity = Math.min(1, a) * 0.7;
        const vis = a > 0.02;
        for (const h of heads) for (const s of h.halos) { s.visible = vis; s.scale.setScalar(1.0 + 0.45 * a); }
      },
    };
    return g;
  }

  // --- Schatzkarte (flach auf dem Rasen)
  function mapDecal() {
    const geo = tex('map_geo', () => new THREE.PlaneGeometry(MAP_W, MAP_H).rotateX(-Math.PI / 2));
    const mat = tex('map_mat', () => new THREE.MeshLambertMaterial({ map: mapTexture(), transparent: true, alphaTest: 0.04, depthWrite: false, polygonOffset: true, polygonOffsetFactor: -3, polygonOffsetUnits: -3 }));
    const m = new THREE.Mesh(geo, mat); m.position.y = 0.04; m.receiveShadow = true; m.renderOrder = 1;
    const g = new THREE.Group(); g.add(m);
    return g;
  }

  // --- Gestrandetes Piratenschiff (Bug bei +x); Rundenzahl im Großsegel
  function ship() {
    const g = new THREE.Group(), hull = new THREE.Group();
    hull.position.y = 1.15; hull.rotation.set(0.1, 0.0, 0.07);
    g.add(hull);
    const L = 23, W = 7, D = 5, wood = 0x6a4128, dark = 0x2e1d12, plank = [0xa8743f, 0x946336, 0xb58349];
    hull.add(meshFrom('ship_hull', () => {
      const b = new Builder(), r = rng(5);
      b.geo(hullLoft(L, W, D), { c: wood });
      // Deckplanken folgen dem Rumpfumriss; um das Mittschiff fehlen einige (Loch)
      for (let i = 0; i < 38; i++) {
        const u = -0.94 + i * 0.05, x = u * L / 2, w = hullW(u, W);
        if (u > -0.1 && u < 0.14) continue;
        b.box(0.5, 0.14, Math.max(0.4, 2 * w - 0.3), x, 1.85, 0, plank[i % 3]);
      }
      for (const u of [-0.08, 0.03, 0.13]) b.box(0.18, 0.2, 2 * hullW(u, W) - 0.4, u * L / 2, 1.5, 0, 0x4a2f16);
      // Reling: Pfosten und Handlauf, einige fehlen
      for (const sd of [-1, 1]) {
        let prev = null;
        for (let i = 0; i <= 19; i++) {
          const u = -0.9 + i * 0.1, x = u * L / 2, y = hullTop(u, D), z = sd * (hullW(u, W) - 0.06);
          if (r() < 0.14 || (sd > 0 && u > -0.2 && u < 0.1)) { prev = null; continue; }
          b.box(0.13, 0.85, 0.13, x, y + 0.42, z, dark);
          if (prev) b.rod([prev[0], prev[1] + 0.85, prev[2]], [x, y + 0.85, z], 0.06, 0.06, 4, 0x4a2f16);
          prev = [x, y, z];
        }
        for (const u of [-0.5, -0.25, 0.3]) b.box(0.8, 0.5, 0.1, u * L / 2, hullTop(u, D) - 0.55, sd * (hullW(u, W) + 0.02), dark);   // Stückpforten
      }
      // Heckaufbau mit leuchtenden Fenstern
      b.box(4.6, 0.2, 5.6, -8.6, 3.05, 0, plank[1]);
      b.box(0.25, 2.4, 5.2, -10.9, 4.2, 0, wood); b.box(4.4, 2.4, 0.25, -8.7, 4.2, 2.65, wood); b.box(4.4, 2.4, 0.25, -8.7, 4.2, -2.65, wood);
      b.box(4.9, 0.25, 5.8, -8.6, 5.5, 0, 0x8c3a24, { r: [0, 0, 0.05] });
      for (const z of [-1.4, 1.4]) b.box(0.08, 0.7, 0.95, -11.05, 4.3, z, 0xffd06b, { glow: true });
      b.cyl(0.12, 0.12, 0.9, 5, -11.1, 5.9, 0, dark);
      // Bugspriet, Mast mit Ausguck, Baum, Gaffel, Taue
      b.rod([10.2, 3.4, 0], [16.2, 5.8, 0], 0.2, 0.1, 6, 0x4a331f);
      b.rod([-1.0, 1.8, 0], [-0.8, 13.9, 0], 0.32, 0.17, 7, 0x4a331f);
      b.cyl(0.9, 0.7, 0.4, 8, -0.85, 12.1, 0, wood); b.cyl(0.95, 0.95, 0.1, 8, -0.85, 12.35, 0, dark);
      b.rod([-1.0, 3.9, 0.0], [-9.4, 3.9, 0.0], 0.14, 0.12, 5, 0x4a331f);
      b.rod([-0.9, 11.4, 0.0], [-6.8, 10.5, 0.0], 0.1, 0.09, 5, 0x4a331f);
      b.rod([-0.8, 13.7, 0], [15.8, 5.7, 0], 0.035, 0.035, 4, 0x2e1d12);
      b.rod([-0.8, 13.7, 0], [-10.8, 5.6, 1.9], 0.035, 0.035, 4, 0x2e1d12);
      b.rod([-0.8, 13.7, 0], [-10.8, 5.6, -1.9], 0.035, 0.035, 4, 0x2e1d12);
      b.tri([-0.9, 11.2, 0, 11.0, 4.3, 0, -0.9, 4.1, 0], 0xe6dcc0);                       // Vorsegel (Klüver)
      for (let i = 0; i < 3; i++) b.cyl(0.4, 0.4, 0.8, 7, 2.5 + i * 0.9, 2.3, i % 2 ? 0.9 : -0.8, 0x8a5a2e);    // Fässer an Deck
      return b;
    }));
    // Großsegel (Vorder- und Rückseite lesbar) mit Rundenzahl, Alphatest für den ausgefransten Saum
    const sail = tex('ship_sail', makeSail);
    const sailMat = tex('ship_sail_mat', () => new THREE.MeshLambertMaterial({ map: sail.texture, side: THREE.DoubleSide, alphaTest: 0.5 }));
    const corners = [[-9.3, 4.1], [-1.0, 4.1], [-1.0, 11.2], [-6.8, 10.4]];
    const front = new THREE.Mesh(tex('ship_sail_g1', () => sailGeometry(corners, 8, 8, 0.45)), sailMat);
    const back = new THREE.Mesh(tex('ship_sail_g2', () => sailGeometry(corners, 8, 8, -0.45, true)), sailMat);
    front.position.z = 0.08; back.position.z = -0.08; front.castShadow = back.castShadow = true;
    hull.add(front, back);
    const flagMat = tex('flag_mat', () => new THREE.MeshLambertMaterial({ map: flagTexture(), side: THREE.DoubleSide }));
    const flag = new THREE.Mesh(tex('flag_geo', () => new THREE.PlaneGeometry(3.4, 2.2, 6, 1)), flagMat);
    flag.position.set(-0.85 - 1.7, 13.0, 0); flag.userData.baseX = flag.position.x;
    hull.add(flag);
    let lap = -1;
    g.userData.parts = {
      flag,
      setLap(n) { n = Math.max(1, Math.floor(n)); if (n !== lap) { lap = n; sail.draw(n); } },
      get lap() { return lap; },
    };
    return g;
  }

  // --- Kugelstoßring mit Kanonenkugel
  const ballGeo = () => tex('ball_geo', () => new Builder().sph(0.16, 0, 0, 0, 0x2b2d33, { ws: 8, hs: 6 }).geometry());
  function shotRing() {
    const g = meshFrom('shot_ring', () => {
      const b = new Builder();
      b.cyl(1.35, 1.4, 0.06, 18, 0, 0.03, 0, 0xcdb985);
      for (let i = 0; i < 18; i++) { const a = i / 18 * Math.PI * 2; b.box(0.34, 0.07, 0.12, Math.cos(a) * 1.28, 0.07, Math.sin(a) * 1.28, 0x4a4d57, { r: [0, -a, 0] }); }
      // Stoppbalken hinten (−z), gebogen aus Brettern
      for (let i = -3; i <= 3; i++) { const a = i * 0.2, x = Math.sin(a) * 1.5, z = -Math.cos(a) * 1.5; b.box(0.4, 0.3, 0.1, x, 0.2, z, i % 2 ? 0xa8743f : 0xf0e4c8, { r: [0, a, 0] }); }
      b.rod([-1.4, 0.07, -1.45], [1.4, 0.07, -1.45], 0.05, 0.05, 5, 0xd8392f);
      return b;
    });
    return g;
  }

  // --- Hammerwurfkäfig mit Anker (Netz, Pfosten) — Öffnung nach +z, Wurfkreis vorn
  function hammerCage() {
    const g = meshFrom('hammer_cage', () => {
      const b = new Builder(), post = 0x5e6370, iron = 0x3a3d46;
      b.cyl(1.1, 1.1, 0.06, 14, 0, 0.03, 0, 0xcdb985);                                     // Wurfkreis
      b.cyl(0.04, 0.04, 0.02, 4, 0, 0.07, 0, 0xffffff);
      // U-förmige Pfosten: hinten drei, seitlich je zwei
      for (const [x, z] of [[-3.4, -2.6], [0, -3.2], [3.4, -2.6], [-3.6, 0.3], [3.6, 0.3], [-3.0, 2.6], [3.0, 2.6]]) b.cyl(0.1, 0.13, 4.4, 6, x, 2.2, z, post);
      for (const [a, c] of [[[-3.4, -2.6], [0, -3.2]], [[0, -3.2], [3.4, -2.6]], [[-3.4, -2.6], [-3.6, 0.3]], [[3.4, -2.6], [3.6, 0.3]], [[-3.6, 0.3], [-3.0, 2.6]], [[3.6, 0.3], [3.0, 2.6]]]) b.rod([a[0], 4.4, a[1]], [c[0], 4.4, c[1]], 0.05, 0.05, 4, iron);
      // Anker: Schaft, Stock, Flunken, Ring
      b.box(0.14, 1.5, 0.14, 0, 0.12, 1.5, iron, { r: [0, 0, 1.5708] });
      b.box(0.12, 0.12, 0.8, 0.45, 0.14, 1.5, iron);
      b.rod([-0.7, 0.1, 1.5], [-0.95, 0.1, 1.15], 0.07, 0.05, 5, iron); b.rod([-0.7, 0.1, 1.5], [-0.95, 0.1, 1.85], 0.07, 0.05, 5, iron);
      b.cone(0.16, 0.3, 4, -1.0, 0.1, 1.05, iron, { r: [0, 0, 1.5708] }); b.cone(0.16, 0.3, 4, -1.0, 0.1, 1.95, iron, { r: [0, 0, 1.5708] });
      const ring = new THREE.TorusGeometry(0.22, 0.04, 5, 9); b.geo(ring, { p: [0.75, 0.2, 1.5], r: [0, 1.5708, 0], c: iron });
      for (let i = 0; i < 6; i++) b.box(0.14, 0.05, 0.09, 1.1 + i * 0.22, 0.04, 1.5 + Math.sin(i * 1.1) * 0.12, 0x70747f);      // Kette
      return b;
    });
    // Netz: drei durchscheinende Wände aus Gitter-Textur
    const net = tex('net', () => makeTexture(64, 64, (c, w, h) => { c.clearRect(0, 0, w, h); c.strokeStyle = 'rgba(235,235,225,.85)'; c.lineWidth = 3; for (let i = 0; i <= 4; i++) { c.beginPath(); c.moveTo(i * w / 4, 0); c.lineTo(i * w / 4, h); c.moveTo(0, i * h / 4); c.lineTo(w, i * h / 4); c.stroke(); } }));
    net.wrapS = net.wrapT = THREE.RepeatWrapping;
    const wall = (x0, z0, x1, z1) => {
      const len = Math.hypot(x1 - x0, z1 - z0), t = net.clone(); t.needsUpdate = true; t.repeat.set(len / 1.1, 4); track(t);
      const m = new THREE.Mesh(new THREE.PlaneGeometry(len, 4.2), track(new THREE.MeshBasicMaterial({ map: t, transparent: true, alphaTest: 0.2, side: THREE.DoubleSide })));
      track(m.geometry); m.position.set((x0 + x1) / 2, 2.3, (z0 + z1) / 2); m.rotation.y = -Math.atan2(z1 - z0, x1 - x0);
      return m;
    };
    g.add(wall(-3.4, -2.6, 0, -3.2), wall(0, -3.2, 3.4, -2.6), wall(-3.4, -2.6, -3.6, 0.3), wall(3.4, -2.6, 3.6, 0.3), wall(-3.6, 0.3, -3.0, 2.6), wall(3.6, 0.3, 3.0, 2.6));
    return g;
  }

  // --- Harpunen-Anlauf (Länge entlang +z, Breite 3,2 m)
  function javelinRunway() {
    return meshFrom('javelin_runway', () => {
      const b = new Builder(), pl = [0x8a5a2e, 0x7a4d28, 0x94643a], n = 52;
      for (let i = 0; i < n; i++) b.box(3.2, 0.06, 0.5, 0, 0.03, -13 + 0.5 * (i + 0.5), pl[i % 3]);
      b.box(3.4, 0.07, 0.12, 0, 0.07, 12.9, 0xf4f0e0);                                      // Abwurflinie
      for (const x of [-1.5, 1.5]) b.box(0.06, 0.07, 26, x, 0.07, 0, 0xf4f0e0);
      for (let i = 0; i < 5; i++) b.box(0.4, 0.07, 0.1, 0, 0.07, -12 + i * 6, 0xd8392f);    // Markierungen
      return b;
    }, false);
  }
  // Harpune, schräg im Rasen steckend: Spitze im Ursprung, Schaft nach hinten (−z) und oben
  function harpoon() {
    return meshFrom('harpoon', () => {
      const b = new Builder(), d = [0, Math.sin(0.42), -Math.cos(0.42)];
      b.rod([0, 0.0, 0], [d[0] * 2.3, d[1] * 2.3, d[2] * 2.3], 0.035, 0.035, 5, 0x8a5a2e);
      b.cone(0.1, 0.38, 5, 0, 0.0, 0, 0x6a6f7a, { r: [Math.PI / 2 + 0.42, 0, 0], p: [d[0] * -0.0, 0.06, -0.12 * 0] });
      b.box(0.34, 0.03, 0.14, 0, 0.05, -0.28, 0x6a6f7a, { r: [-0.42, 0, 0] });
      b.rod([d[0] * 1.8, d[1] * 1.8, d[2] * 1.8], [d[0] * 2.3, d[1] * 2.3, d[2] * 2.3], 0.07, 0.09, 6, 0xd8392f);
      return b;
    });
  }

  // --- Kanone (Mündung nach +z)
  function cannon() {
    const g = meshFrom('cannon', () => {
      const b = new Builder(), wood = 0x6a4128, iron = 0x2f323a, pitch = 0.22;
      for (const sx of [-1, 1]) b.box(0.14, 0.34, 1.7, sx * 0.34, 0.5, 0, wood, { r: [0.1, 0, 0] });
      b.box(0.82, 0.12, 0.2, 0, 0.55, -0.5, wood); b.box(0.82, 0.12, 0.2, 0, 0.42, 0.45, wood);
      for (const sx of [-1, 1]) for (const z of [-0.45, 0.5]) b.cyl(0.34, 0.34, 0.1, 10, sx * 0.55, 0.34, z, wood, { r: [0, 0, Math.PI / 2] });
      const d = [0, Math.sin(pitch), Math.cos(pitch)];
      b.rod([d[0] * -0.55, 0.78 + d[1] * -0.55, 0.05 + d[2] * -0.55], [d[0] * 1.0, 0.78 + d[1] * 1.0, 0.05 + d[2] * 1.0], 0.3, 0.2, 9, iron);
      b.rod([d[0] * 0.78, 0.78 + d[1] * 0.78, 0.05 + d[2] * 0.78], [d[0] * 1.04, 0.78 + d[1] * 1.04, 0.05 + d[2] * 1.04], 0.23, 0.24, 9, 0x555a66);
      b.sph(0.16, d[0] * -0.62, 0.78 + d[1] * -0.62, 0.05 + d[2] * -0.62, iron);
      for (let i = 0; i < 3; i++) b.sph(0.13, -0.95 + (i % 2) * 0.26, 0.13, 0.4 - (i >> 1) * 0.2 - 0.1, 0x2b2d33);
      return b;
    });
    const dir = V(0, Math.sin(0.22), Math.cos(0.22)), muzzle = V(0, 0.78 + dir.y * 1.1, 0.05 + dir.z * 1.1);
    g.userData.parts = { muzzle, dir };
    return g;
  }

  // --- Fass als Zielscheibe (props.js-Fass + aufgemalte Scheibe vorn, +z)
  function barrelTarget() {
    const g = new THREE.Group(), barrel = props.make('barrel'); g.add(barrel);
    const t = tex('target', () => makeTexture(128, 128, (c) => {
      const cols = ['#f4f0e0', '#d8392f', '#f4f0e0', '#d8392f', '#16161c'];
      for (let i = 0; i < 5; i++) { c.fillStyle = cols[i]; c.beginPath(); c.arc(64, 64, 62 - i * 12, 0, 7); c.fill(); }
    }));
    const disc = new THREE.Mesh(tex('target_geo', () => new THREE.CircleGeometry(0.34, 14)), tex('target_mat', () => new THREE.MeshBasicMaterial({ map: t })));
    disc.position.set(0, 0.46, 0.405); g.add(disc);
    return g;
  }

  // --- Wassergraben mit Brettern und Wasserfläche (flach, Maße 17 × 9 m)
  const PIT = { hx: 8.5, hz: 4.5 };
  function waterPit() {
    const g = meshFrom('water_pit', () => {
      const b = new Builder(), w = 0xa8743f, mud = 0x6b5238;
      b.box(2 * PIT.hx + 1.6, 0.04, 2 * PIT.hz + 1.6, 0, 0.02, 0, mud);
      b.box(2 * PIT.hx + 0.6, 0.34, 0.3, 0, 0.17, PIT.hz + 0.2, w); b.box(2 * PIT.hx + 0.6, 0.34, 0.3, 0, 0.17, -PIT.hz - 0.2, w);
      b.box(0.3, 0.34, 2 * PIT.hz + 0.4, PIT.hx + 0.2, 0.17, 0, w); b.box(0.3, 0.34, 2 * PIT.hz + 0.4, -PIT.hx - 0.2, 0.17, 0, w);
      return b;
    });
    const wm = tex('pit_water', () => new THREE.MeshPhongMaterial({ color: 0x2fa3bf, flatShading: true, shininess: 80, specular: 0xffe2b0, transparent: true, opacity: 0.88 }));
    const wg = tex('pit_water_geo', () => { const p = new THREE.PlaneGeometry(2 * PIT.hx, 2 * PIT.hz, 10, 5); p.rotateX(-Math.PI / 2); const q = p.attributes.position, r = rng(4); for (let i = 0; i < q.count; i++) q.setY(i, 0.19 + (r() - 0.5) * 0.05); p.computeVertexNormals(); return p; });
    const w = new THREE.Mesh(wg, wm); w.receiveShadow = true; g.add(w);
    return g;
  }
  // Sprungbrett: Brett mit Bock, Spitze (+z) ragt über das Wasser
  function plank() {
    return meshFrom('plank', () => {
      const b = new Builder();
      b.box(0.8, 0.12, 4.4, 0, 0.62, 0.2, 0xb58349, { r: [-0.08, 0, 0] });
      b.box(0.8, 0.1, 1.0, 0, 0.5, -1.4, 0x94643a);
      b.box(0.5, 0.5, 0.5, 0, 0.25, -1.4, 0x6b4423);
      b.box(0.9, 0.04, 0.12, 0, 0.72, 2.2, 0xd8392f, { r: [-0.08, 0, 0] });
      return b;
    });
  }
  // Kraken: drei Tentakel mit Saugnäpfen, einzeln schwenkbar
  function kraken() {
    const g = new THREE.Group(), tents = [];
    const spec = [[0, -2.2, 0.0, 1.0], [0.4, 0.2, 2.1, 1.15], [-0.3, 2.2, 4.2, 0.9]];
    spec.forEach(([x, z, ph, k], idx) => {
      const geo = part(`kraken_${idx}`, () => {
        const b = new Builder(), N = 9, pts = [];
        for (let i = 0; i <= N; i++) { const t = i / N; pts.push([Math.sin(t * 3.2 + ph) * 0.55 * t, t * 3.0 * k, Math.cos(t * 2.6 + ph) * 0.4 * t]); }
        for (let i = 0; i < N; i++) {
          const r0 = 0.4 * (1 - i / N) + 0.07, r1 = 0.4 * (1 - (i + 1) / N) + 0.07;
          b.rod(pts[i], pts[i + 1], r0, r1, 7, i % 2 ? 0x7a4a9a : 0x6a3f88);
          if (i < N - 2) b.sph(r0 * 0.38, pts[i][0] + r0 * 0.7, pts[i][1] + 0.1, pts[i][2] + r0 * 0.7, 0xe8c7ee, { ws: 5, hs: 3 });
        }
        return b;
      });
      const t = new THREE.Group(), m = new THREE.Mesh(geo.lit, matLit); m.castShadow = m.receiveShadow = true;
      t.add(m); t.position.set(x, 0.1, z); t.userData.phase = ph; g.add(t); tents.push(t);
    });
    g.userData.parts = {
      tents,
      sway(time, amp) { tents.forEach((t, i) => { t.rotation.x = Math.sin(time * 1.1 + t.userData.phase) * 0.14 * amp; t.rotation.z = Math.cos(time * 0.9 + i) * 0.12 * amp; }); },
    };
    return g;
  }

  // --- Sandgrube (Ausgrabung): Rahmen, Sand, Hügel (Maße 14 × 7,2 m)
  const SAND = { hx: 7, hz: 3.6 };
  function sandPit() {
    return meshFrom('sand_pit', () => {
      const b = new Builder(), r = rng(6), w = 0xa8743f;
      b.box(2 * SAND.hx, 0.12, 2 * SAND.hz, 0, 0.06, 0, 0xe3cb8e);
      b.box(2 * SAND.hx + 0.5, 0.3, 0.26, 0, 0.15, SAND.hz + 0.13, w); b.box(2 * SAND.hx + 0.5, 0.3, 0.26, 0, 0.15, -SAND.hz - 0.13, w);
      b.box(0.26, 0.3, 2 * SAND.hz, SAND.hx + 0.13, 0.15, 0, w); b.box(0.26, 0.3, 2 * SAND.hz, -SAND.hx - 0.13, 0.15, 0, w);
      for (let i = 0; i < 5; i++) b.sph(0.8 + r() * 0.8, (r() - 0.5) * 11, 0.05, (r() - 0.5) * 4.6, 0xd4b878, { s: [1.3, 0.38, 1], ws: 7, hs: 4 });
      for (const [x, z] of [[-2.2, 1.0], [3.2, -1.2]]) b.cyl(1.0, 1.1, 0.04, 9, x, 0.13, z, 0xa98b52);
      return b;
    });
  }
  function shovel() {
    return meshFrom('shovel', () => {
      const b = new Builder(), tilt = 0.28;
      const d = [Math.sin(tilt), Math.cos(tilt), 0];
      b.rod([0, 0.1, 0], [d[0] * 1.2, 0.1 + d[1] * 1.2, 0], 0.035, 0.035, 5, 0x8a5a2e);
      b.box(0.3, 0.04, 0.05, d[0] * 1.2, 0.1 + d[1] * 1.2, 0, 0x8a5a2e);
      b.box(0.24, 0.36, 0.035, -0.03, 0.1, 0, 0x7a808c, { r: [0, 0, -tilt] });
      return b;
    });
  }
  function wheelbarrow() {
    return meshFrom('wheelbarrow', () => {
      const b = new Builder(), wood = 0x8a5a2e;
      b.box(0.9, 0.3, 0.64, 0.05, 0.52, 0, 0x4a6aa0, { r: [0, 0, 0.12] });
      b.cyl(0.26, 0.26, 0.08, 9, 0.62, 0.26, 0, 0x2f323a, { r: [Math.PI / 2, 0, 0] });
      for (const sz of [-1, 1]) { b.rod([-0.6, 0.62, sz * 0.26], [-1.2, 0.8, sz * 0.3], 0.03, 0.03, 4, wood); b.rod([-0.4, 0.4, sz * 0.26], [-0.35, 0, sz * 0.28], 0.03, 0.03, 4, wood); b.rod([-0.4, 0.5, sz * 0.26], [0.65, 0.3, sz * 0.12], 0.025, 0.025, 4, wood); }
      const r = rng(2);
      for (let i = 0; i < 9; i++) b.sph(0.1 + r() * 0.05, -0.2 + r() * 0.6, 0.72 + r() * 0.1, (r() - 0.5) * 0.4, i % 3 ? 0xf2c14e : 0xffe58a, { ws: 5, hs: 3 });
      return b;
    });
  }
  function bottle() {
    return meshFrom('bottle', () => {
      const b = new Builder(), glass = 0x6fc3a6;
      b.cyl(0.1, 0.1, 0.42, 7, 0.0, 0.1, 0, glass, { r: [0, 0, Math.PI / 2] });
      b.cyl(0.04, 0.09, 0.14, 7, 0.28, 0.1, 0, glass, { r: [0, 0, Math.PI / 2] });
      b.cyl(0.04, 0.04, 0.16, 6, 0.4, 0.1, 0, glass, { r: [0, 0, Math.PI / 2] });
      b.cyl(0.045, 0.045, 0.06, 6, 0.51, 0.1, 0, 0xa8743f, { r: [0, 0, Math.PI / 2] });
      b.cyl(0.05, 0.05, 0.26, 6, -0.1, 0.1, 0, 0xf1e3b8, { r: [0, 0, Math.PI / 2] });
      b.box(0.02, 0.12, 0.2, -0.28, 0.1, 0, 0xf1e3b8);
      return b;
    });
  }

  // --- Hängematte zwischen zwei Palmen (Palmen und Matte; Achse der Palmen = lokales x)
  function hammock() {
    return meshFrom('hammock', () => {
      const b = new Builder(), r = rng(3), cols = [0x3f9d3c, 0x58b34b, 0x2f8a3a];
      const leaf = leafGeometry(3.6, 1.0);
      for (const sd of [-1, 1]) {
        const lean = 0.1 * -sd, N = 6, H = 7;
        let px = sd * 2.8, py = 0, pz = 0;
        for (let i = 0; i < N; i++) {
          const nx = px + Math.sin(lean) * H / N, ny = py + Math.cos(lean) * H / N;
          b.rod([px, py, pz], [nx, ny, pz], 0.27 * (1 - i / N * 0.5), 0.27 * (1 - (i + 1) / N * 0.5), 6, i % 2 ? 0x7d4e30 : 0x93603a);
          px = nx; py = ny;
        }
        for (let i = 0; i < 9; i++) b.geo(leaf, { p: [px, py, pz], r: [0, i / 9 * Math.PI * 2 + r() * 0.3, (r() - 0.5) * 0.35 + 0.1], s: [0.85, 1, 0.9 + r() * 0.4], c: cols[i % 3] });
        b.sph(0.3, px, py + 0.1, pz, 0x3f9d3c, { ws: 6, hs: 4 });
        for (let i = 0; i < 3; i++) b.sph(0.2, px + Math.cos(i * 2.1) * 0.25, py - 0.25, pz + Math.sin(i * 2.1) * 0.25, 0x5a3a22, { ws: 5, hs: 4 });
      }
      // Tuch: Streifen in zwei Farben, in der Mitte am breitesten
      const nSeg = 14, EX = 2.4, topY = 1.95;
      const at = (t) => [(-EX + 2 * EX * t), topY - (topY - HAMMOCK_SAG_Y) * Math.sin(Math.PI * t), 0.1 + 0.62 * Math.pow(Math.sin(Math.PI * t), 0.6)];
      for (let i = 0; i < nSeg; i++) {
        const A = at(i / nSeg), B = at((i + 1) / nSeg), c = i % 2 ? 0xd8392f : 0xf0e4c8;
        b.tri([A[0], A[1], -A[2], B[0], B[1], -B[2], A[0], A[1], A[2], A[0], A[1], A[2], B[0], B[1], -B[2], B[0], B[1], B[2]], c);
      }
      for (const sd of [-1, 1]) { b.rod([sd * EX, topY, 0.0], [sd * (EX + 0.12), topY + 0.12, 0], 0.03, 0.03, 4, 0x6b4a30); b.rod([sd * EX, topY, 0.12], [sd * (EX + 0.12), topY + 0.12, 0], 0.02, 0.02, 4, 0x6b4a30); b.rod([sd * EX, topY, -0.12], [sd * (EX + 0.12), topY + 0.12, 0], 0.02, 0.02, 4, 0x6b4a30); }
      return b;
    });
  }

  // --- Pirat in der Hängematte (eigene Figur: Kopftuch, Ringelshirt, Stiefel); schläft, wacht auf und winkt
  function pirate() {
    const g = new THREE.Group(), yb = HAMMOCK_SAG_Y + 0.1, skin = 0xe9b48b;
    g.add(meshFrom('pirate_body', () => {
      const b = new Builder();
      for (let i = 0; i < 6; i++) b.box(0.118, 0.3, 0.46, -0.66 + i * 0.12, yb + 0.15, 0, i % 2 ? 0xf4f0e6 : 0x2a4f9a);   // Ringelshirt
      b.box(0.08, 0.32, 0.48, 0.1, yb + 0.15, 0, 0x3a2a1a); b.box(0.09, 0.1, 0.1, 0.1, yb + 0.32, 0, 0xf2c14e);        // Gürtel
      for (const z of [-0.13, 0.13]) {
        b.box(0.8, 0.2, 0.2, 0.55, yb + 0.11, z, 0xb59a6a);                                                              // Hose
        b.box(0.14, 0.26, 0.24, 0.97, yb + 0.15, z, 0x5a3a22);                                                           // Stulpe
        b.box(0.3, 0.2, 0.22, 1.12, yb + 0.2, z, 0x3a2a1a, { r: [0, 0, 0.35] });                                         // Stiefel
      }
      b.box(0.48, 0.11, 0.11, -0.3, yb + 0.33, -0.16, 0xf4f0e6); b.sph(0.06, -0.06, yb + 0.33, -0.16, skin);            // linker Arm auf dem Bauch
      return b;
    }));
    // Kopf (Drehpunkt am Hals)
    const neck = new THREE.Group(); neck.position.set(-0.72, yb + 0.14, 0); g.add(neck);
    neck.add(meshFrom('pirate_head', () => {
      const b = new Builder();
      b.sph(0.21, -0.24, 0.06, 0, skin, { ws: 8, hs: 6 });
      b.sph(0.225, -0.3, 0.1, 0, 0xd8392f, { ws: 8, hs: 5, s: [0.72, 0.9, 1.0] });                                      // Kopftuch
      b.box(0.2, 0.05, 0.1, -0.52, 0.12, 0.05, 0xd8392f, { r: [0, 0.4, 0.2] });                                         // Knoten
      b.box(0.06, 0.04, 0.05, -0.12, 0.26, 0, skin);                                                                    // Nase
      for (const z of [-0.08, 0.08]) b.box(0.07, 0.012, 0.03, -0.16, 0.255, z, 0x2a1d14);                               // geschlossene Augen
      return b;
    }));
    // rechter Arm (Drehpunkt an der Schulter), liegt entlang des Körpers, zum Winken nach oben
    const arm = new THREE.Group(); arm.position.set(-0.6, yb + 0.2, 0.28); g.add(arm);
    arm.add(meshFrom('pirate_arm', () => {
      const b = new Builder();
      b.box(0.28, 0.11, 0.11, 0.14, 0, 0, 0xf4f0e6); b.box(0.25, 0.11, 0.11, 0.4, 0, 0, 0x2a4f9a); b.sph(0.065, 0.58, 0, 0, skin);
      return b;
    }));
    // Zzz
    const zt = tex('zzz', () => makeTexture(64, 64, (c) => { c.font = '800 54px "DejaVu Sans", sans-serif'; c.textAlign = 'center'; c.textBaseline = 'middle'; c.lineWidth = 8; c.strokeStyle = '#243a6a'; c.strokeText('Z', 32, 34); c.fillStyle = '#ffffff'; c.fillText('Z', 32, 34); }));
    const zs = [0, 1, 2].map((i) => { const s = new THREE.Sprite(track(new THREE.SpriteMaterial({ map: zt, transparent: true, depthWrite: false, fog: false }))); s.scale.setScalar(0.28 + i * 0.08); g.add(s); return s; });
    let awake = 0;
    g.userData.parts = {
      get awake() { return awake; },
      // a: 0 = schläft … 1 = wach und winkt; t: Zeit in s
      pose(a, t) {
        awake = a;
        arm.rotation.z = a * (Math.PI / 2 + Math.sin(t * 9) * 0.45);
        neck.rotation.z = -0.4 * a;
        zs.forEach((s, i) => {
          const ph = ((t * 0.35 + i / 3) % 1);
          s.position.set(-1.0 - ph * 0.3, yb + 0.55 + ph * 0.8, 0.0);
          s.material.opacity = (1 - a) * Math.sin(Math.PI * ph) * 0.95;
          s.visible = a < 0.95;
        });
      },
    };
    g.userData.parts.pose(0, 0);
    return g;
  }

  // --- Gummiente (Wassergraben): props.js-Modell, 3-fach; Bewegung/Platz über parts.duck
  function duckModel(scale) { const d = props.make('duck', { scale }); return d; }

  // ------------------------------------------------------------------ Truhen (instanziert, Deckel einzeln beweglich)
  function chestSet(list, y) {
    const n = list.length;
    const body = part('chest_body', () => {
      const b = new Builder(), wood = 0x8a5424, gold = 0xd9a82e;
      b.box(1.3, 0.62, 0.84, 0, 0.31, 0, wood);
      b.box(1.34, 0.1, 0.88, 0, 0.05, 0, 0x4a2f16);
      for (const x of [-0.46, 0.46]) b.box(0.12, 0.64, 0.88, x, 0.31, 0, gold);
      b.box(0.5, 0.04, 0.5, 0, 0.64, 0, 0x2a1a0f);
      return b;
    });
    const lid = part('chest_lid', () => {
      const b = new Builder(), wood = 0x9a602b, gold = 0xd9a82e;
      const arch = (len, rad) => { const a = new THREE.CylinderGeometry(rad, rad, len, 10, 1, false, 0, Math.PI); a.rotateZ(Math.PI / 2); return a; };
      b.geo(arch(1.3, 0.42), { p: [0, 0, 0.42], c: wood });
      for (const x of [-0.46, 0.46]) b.geo(arch(0.12, 0.435), { p: [x, 0, 0.42], c: gold });
      b.box(0.16, 0.24, 0.06, 0, 0.18, 0.86, gold);
      return b;
    });
    const goldGeo = part('chest_gold', () => { const b = new Builder(); b.sph(0.5, 0, 0, 0, 0xf2c14e, { ws: 8, hs: 4, glow: true }); for (let i = 0; i < 6; i++) b.sph(0.1, Math.cos(i * 1.7) * 0.35, 0.1, Math.sin(i * 1.7) * 0.2, 0xffe58a, { ws: 4, hs: 3, glow: true }); return b; });
    const mk = (geo, mat, shadow) => { const m = new THREE.InstancedMesh(geo, mat, n); m.castShadow = shadow; m.receiveShadow = true; m.frustumCulled = false; return m; };
    const bodyIM = mk(body.lit, matLit, true), lidIM = mk(lid.lit, matLit, true), goldIM = mk(goldGeo.glow, matGlow, false);
    const group = new THREE.Group(); group.add(bodyIM, lidIM, goldIM);
    const base = [], positions = [], sparks = [];
    const q = new THREE.Quaternion(), e = new THREE.Euler(), m4 = new THREE.Matrix4(), mLid = new THREE.Matrix4(), mTmp = new THREE.Matrix4();
    const col = new THREE.Color(), one = V(1, 1, 1);
    const sparkMat = track(new THREE.SpriteMaterial({ map: haloTexture(), color: 0xffe08a, transparent: true, opacity: 0, blending: THREE.AdditiveBlending, depthWrite: false, fog: false }));
    list.forEach((ob, i) => {
      const s = (ob.scale || 1) * 1.15, sink = ob.buried ? 0.3 : 0, tilt = ob.buried ? [0.2, 0, 0.14] : [0, 0, 0];
      q.setFromEuler(e.set(tilt[0], ob.rot || 0, tilt[2], 'YXZ'));
      base.push(new THREE.Matrix4().compose(V(ob.x, y - sink, -ob.y), q.clone(), V(s, s, s)));
      positions.push(V(ob.x, y, -ob.y));
      const sp = new THREE.Sprite(sparkMat.clone()); track(sp.material); sp.position.set(ob.x, y + 1.0 * s, -ob.y); sp.scale.setScalar(2.2 * s); sp.visible = false; group.add(sp); sparks.push(sp);
    });
    const state = list.map(() => ({ open: 0, glint: 0 }));
    function setOpen(i, open, glint = 0) {
      const st = state[i]; st.open = open; st.glint = glint;
      bodyIM.setMatrixAt(i, base[i]);
      // Deckel dreht um das hintere Scharnier (z = −0,42, y = 0,62); beim Aufschlagen leicht überschwingen
      const ang = -open * 1.95 - Math.sin(open * Math.PI) * 0.12;
      mLid.makeRotationX(ang); mLid.setPosition(0, 0.62, -0.42);
      lidIM.setMatrixAt(i, mTmp.multiplyMatrices(base[i], mLid));
      const gs = Math.max(0.001, open), gm = new THREE.Matrix4().compose(V(0, 0.55, 0), new THREE.Quaternion(), V(0.82 * gs, 0.42 * gs, 0.5 * gs));
      goldIM.setMatrixAt(i, mTmp.multiplyMatrices(base[i], gm));
      goldIM.setColorAt(i, col.setRGB(1 + glint * 0.7, 1 + glint * 0.5, 1 + glint * 0.2));
      const sp = sparks[i]; sp.visible = glint > 0.02; sp.material.opacity = Math.min(1, glint) * 0.85;
      bodyIM.instanceMatrix.needsUpdate = lidIM.instanceMatrix.needsUpdate = goldIM.instanceMatrix.needsUpdate = true;
      if (goldIM.instanceColor) goldIM.instanceColor.needsUpdate = true;
    }
    for (let i = 0; i < n; i++) setOpen(i, 0, 0);
    return { group, count: n, positions, setOpen, state, one };
  }

  // ------------------------------------------------------------------ Rauch und Konfetti (Kanonen)
  function burstEffect() {
    const group = new THREE.Group(), r = rng(21);
    const NC = 120, cpos = new Float32Array(NC * 3).fill(-999), ccol = new Float32Array(NC * 3), cvel = new Float32Array(NC * 3), clife = new Float32Array(NC);
    const cg = track(new THREE.BufferGeometry());
    cg.setAttribute('position', new THREE.BufferAttribute(cpos, 3)); cg.setAttribute('color', new THREE.BufferAttribute(ccol, 3));
    const confetti = new THREE.Points(cg, track(new THREE.PointsMaterial({ size: 0.42, vertexColors: true, sizeAttenuation: true })));
    confetti.frustumCulled = false; group.add(confetti);
    const palette = [0xff7a3d, 0x4cc2ff, 0xffd23f, 0xd8392f, 0x7ad75a, 0xffffff].map((c) => new THREE.Color(c));
    const puffs = [];
    for (let i = 0; i < 14; i++) {
      const s = new THREE.Sprite(track(new THREE.SpriteMaterial({ map: puffTexture(), color: 0xe9e5dc, transparent: true, opacity: 0, depthWrite: false })));
      s.visible = false; s.userData = { life: 0, max: 1, vel: V() }; group.add(s); puffs.push(s);
    }
    let pc = 0, cc = 0;
    return {
      group,
      // Schuss: Rauchwolken an der Mündung (pos, dir) und Konfettiregen
      emit(pos, dir) {
        for (let k = 0; k < 5; k++) {
          const p = puffs[pc++ % puffs.length];
          p.position.copy(pos).addScaledVector(dir, 0.3 + k * 0.5); p.scale.setScalar(0.8); p.visible = true;
          p.userData.life = p.userData.max = 2.4 + r() * 0.8;
          p.userData.vel.copy(dir).multiplyScalar(2.2 + r() * 1.6).add(V((r() - 0.5) * 0.8, 0.9 + r() * 0.8, (r() - 0.5) * 0.8));
        }
        for (let k = 0; k < 40; k++) {
          const i = cc++ % NC, a = r() * Math.PI * 2, sp = 2 + r() * 4;
          cpos[i * 3] = pos.x + dir.x; cpos[i * 3 + 1] = pos.y + dir.y; cpos[i * 3 + 2] = pos.z + dir.z;
          cvel[i * 3] = dir.x * 7 + Math.cos(a) * sp * 0.5; cvel[i * 3 + 1] = 6 + r() * 5; cvel[i * 3 + 2] = dir.z * 7 + Math.sin(a) * sp * 0.5;
          const c = palette[i % palette.length]; ccol[i * 3] = c.r; ccol[i * 3 + 1] = c.g; ccol[i * 3 + 2] = c.b; clife[i] = 3.2 + r() * 1.2;
        }
        cg.attributes.color.needsUpdate = true;
      },
      update(dt) {
        let any = false;
        for (let i = 0; i < NC; i++) {
          if (clife[i] <= 0) continue;
          clife[i] -= dt; any = true;
          if (clife[i] <= 0) { cpos[i * 3 + 1] = -999; continue; }
          cvel[i * 3 + 1] -= 7 * dt; cvel[i * 3] *= 1 - dt * 0.6; cvel[i * 3 + 2] *= 1 - dt * 0.6;
          cpos[i * 3] += cvel[i * 3] * dt; cpos[i * 3 + 1] += cvel[i * 3 + 1] * dt; cpos[i * 3 + 2] += cvel[i * 3 + 2] * dt;
          if (cpos[i * 3 + 1] < 0.05) { cpos[i * 3 + 1] = 0.05; cvel[i * 3] = cvel[i * 3 + 1] = cvel[i * 3 + 2] = 0; }
        }
        if (any) cg.attributes.position.needsUpdate = true;
        for (const p of puffs) {
          const u = p.userData;
          if (u.life <= 0) continue;
          u.life -= dt;
          if (u.life <= 0) { p.visible = false; p.material.opacity = 0; continue; }
          const k = 1 - u.life / u.max;
          p.position.addScaledVector(u.vel, dt); u.vel.multiplyScalar(1 - dt * 0.9);
          p.scale.setScalar(0.8 + k * 3.4); p.material.opacity = Math.sin(Math.min(1, k * 4) * Math.PI / 2) * (1 - k) * 0.75;
        }
      },
    };
  }

  // ------------------------------------------------------------------ Aufbau
  const makers = {
    monkey_statue_5: statue, map_decal: mapDecal, pirate_ship: ship, shot_ring: shotRing, hammer_cage: hammerCage,
    javelin_runway: javelinRunway, harpoon, barrel: barrelTarget, cannon, water_pit: waterPit, plank, kraken, sand_pit: sandPit,
    shovel, wheelbarrow, bottle, hammock, pirate_npc: pirate,
  };
  function make(type, opts = {}) {
    let o;
    if (type === 'duck') o = duckModel(1);
    else if (makers[type]) o = makers[type](opts);
    else o = new THREE.Group();
    o.userData.type = type;
    if (opts.scale) o.scale.multiplyScalar(opts.scale);
    return o;
  }

  // Dreiecke und Objekte der Gruppe (ohne Sprites/Punkte) für das Budget
  function stats(group, objectCount) {
    let tris = 0;
    group.traverse((o) => {
      if (!o.isMesh || !o.geometry) return;
      const g = o.geometry, t = g.index ? g.index.count / 3 : (g.attributes.position ? g.attributes.position.count / 3 : 0);
      tris += t * (o.isInstancedMesh ? o.count : 1);
    });
    return { objects: objectCount, triangles: Math.round(tris) };
  }

  // objects: Objekte {type,x,y,rot,scale,...} in lokalen Bahnkoordinaten (Mittelpunkt 0,0, Längsachse = x, y nach „Norden“,
  // Szene lokal: z = −y); y: Höhe über dem Rasen (0). Die Gruppe wird vom Aufrufer auf Rasenhöhe gesetzt/gedreht (siehe buildStadiumInfield).
  function build(objects, { y = 0 } = {}) {
    const allowed = new Set(low ? LOW_TYPES : STADIUM_TYPES);
    const list = (objects || []).filter((o) => allowed.has(o.type));
    const group = new THREE.Group(); group.name = 'stadium_interior';
    const out = { statue: null, ship: null, chests: null, cannons: [], duck: null, pirate: null, kraken: null, pit: null, burst: null, sourceCount: list.length };
    const place = (o, ob, dy = 0) => {
      o.position.set(ob.x, y + dy, -ob.y); o.rotation.y = ob.rot || 0;
      group.add(o); return o;
    };
    const ballsAt = [], flagsAt = [], chestObjs = [];
    for (const ob of list) {
      const t = ob.type;
      if (t === 'chest') { chestObjs.push(ob); continue; }
      if (t === 'cannonball') { ballsAt.push([ob.x, y + 0.16, -ob.y]); continue; }
      if (t === 'cannonball_pile') {
        for (const [dx, dz, dy] of [[-0.17, -0.17, 0.16], [0.17, -0.17, 0.16], [-0.17, 0.17, 0.16], [0.17, 0.17, 0.16], [0, 0, 0.42], [0.34, 0, 0.16]]) ballsAt.push([ob.x + dx, y + dy, -ob.y + dz]);
        continue;
      }
      if (t === 'dig_flag') { flagsAt.push(ob); continue; }
      if (t === 'duck') {
        const d = place(duckModel(1), ob, 0.12);
        d.scale.setScalar(3);
        out.duck = { obj: d, baseY: y + 0.12, pit: null };
        continue;
      }
      const o = place(make(t, ob), ob, 0);
      o.traverse((c) => { if (c.isMesh && (t === 'map_decal')) c.castShadow = false; });
      const p = o.userData.parts, at = V(ob.x, 0, -ob.y);
      if (t === 'monkey_statue_5') {
        const sc = ob.scale || 1, c = Math.cos(ob.rot || 0), sn = Math.sin(ob.rot || 0);
        p.heads.forEach((h) => { const px = h.pivot.position.x * sc, pz = h.pivot.position.z * sc; h.center = { x: ob.x + px * c + pz * sn, z: -ob.y - px * sn + pz * c }; });
        out.statue = { group: o, yaw: ob.rot || 0, at, ...p };
      }
      else if (t === 'pirate_ship') out.ship = { group: o, at, ...p };
      else if (t === 'cannon') out.cannons.push({ obj: o, at, muzzleLocal: p.muzzle, dirLocal: p.dir });
      else if (t === 'pirate_npc') out.pirate = { group: o, at, ...p };
      else if (t === 'kraken') out.kraken = { group: o, at, ...p };
      else if (t === 'water_pit') out.pit = { obj: o, ob };
    }
    if (chestObjs.length) { const cs = chestSet(chestObjs, y); group.add(cs.group); out.chests = cs; }
    if (ballsAt.length) {
      const im = new THREE.InstancedMesh(ballGeo(), matLit, ballsAt.length), m4 = new THREE.Matrix4();
      ballsAt.forEach((p, i) => im.setMatrixAt(i, m4.makeTranslation(p[0], p[1], p[2])));
      im.castShadow = im.receiveShadow = true; im.computeBoundingSphere(); group.add(im);
    }
    if (flagsAt.length) {
      const fg = part('dig_flag', () => { const b = new Builder(); b.rod([0, 0, 0], [0, 1.15, 0], 0.025, 0.02, 4, 0x8a5a2e); b.tri([0, 1.15, 0, 0.5, 0.98, 0, 0, 0.8, 0], 0xd8392f); b.tri([0, 1.15, 0, 0, 0.8, 0, 0.5, 0.98, 0], 0xd8392f); return b; });
      const im = new THREE.InstancedMesh(fg.lit, matLit, flagsAt.length), m4 = new THREE.Matrix4(), q = new THREE.Quaternion(), c = new THREE.Color();
      flagsAt.forEach((ob, i) => { q.setFromAxisAngle(UP, ob.rot || 0); im.setMatrixAt(i, m4.compose(V(ob.x, y, -ob.y), q, V(1, 1, 1).multiplyScalar(ob.scale || 1))); im.setColorAt(i, c.setRGB(0.85 + (i % 3) * 0.1, 0.85 + (i % 2) * 0.1, 0.9)); });
      im.castShadow = true; im.receiveShadow = true; im.computeBoundingSphere(); group.add(im);
    }
    // Gummiente: Plätze im Wassergraben (Versatz zur Grabenmitte, mit Drehung des Grabens)
    if (out.duck && out.pit) {
      const { ob } = out.pit, c = Math.cos(ob.rot || 0), s = Math.sin(ob.rot || 0);
      out.duck.spots = DUCK_SPOTS.map(([dx, dy]) => V(ob.x + dx * c - dy * s, 0, -(ob.y + dx * s + dy * c)));
    }
    if (!low && out.cannons.length) {
      out.burst = burstEffect(); group.add(out.burst.group);
      for (const cn of out.cannons) {
        cn.shoot = () => {
          cn.obj.updateMatrix();
          const pos = cn.muzzleLocal.clone().applyMatrix4(cn.obj.matrix), dir = cn.dirLocal.clone().applyQuaternion(cn.obj.quaternion);
          out.burst.emit(pos, dir);
        };
      }
    }
    if (out.duck && out.duck.spots) out.duck.place = (i) => { const sp = out.duck.spots[i % out.duck.spots.length]; out.duck.obj.position.set(sp.x, out.duck.baseY, sp.z); out.duck.obj.rotation.y = 0.5 + i * 1.3; };
    out.cannons.forEach((cn) => { cn.obj.updateMatrixWorld(true); });
    group.traverse((o) => { if (o.isMesh && !o.userData.noShadow && o.castShadow === undefined) o.castShadow = true; });
    return { group, parts: out, stats: stats(group, list.length) };
  }

  return {
    build, make, TURF_Y,
    dispose() { for (const d of disposables) d.dispose?.(); disposables.length = 0; texCache.clear(); parts.clear(); },
  };
}

// Wiederverwendbare Innenraum-Kulisse: Koordinaten relativ zum Bahnmittelpunkt (Längsachse = x, Kurskoordinaten x/y wie in
// track400.py, lokal z = −y). Rückgabe: { group, parts, stats, dispose }. Die Gruppe steht auf lokaler Höhe 0 (= Rasen);
// der Aufrufer setzt group.position (Rasenhöhe, Bahnmittelpunkt) und group.rotation.y (Ausrichtung der Bahn), z. B. auf
// einer Insel. Für Reaktionen siehe createStadiumFun(parts, …) in stadium_fun.js (rechnet in lokalen Koordinaten).
export function buildStadiumInfield(props, { objects = [], quality = 'mittel' } = {}) {
  const sp = createStadiumProps(props, quality), res = sp.build(objects, { y: 0 });
  res.parts.group = res.group;
  return { ...res, dispose: () => sp.dispose() };
}


// ===== H17c: Piraten-Fans auf den Tribünen, Papagei auf dem Flutlichtmast, Geisterschiff auf dem Meer
// Eigene, sehr einfache Low-Poly-Figuren (Kasten-Oberkörper, Kopf, Kopftuch; Fahnenträger mit hochgerecktem Arm). Generisch,
// keine Ähnlichkeit zu bekannten Figuren. Instanziert: ein Netz je Tribünenmodul (Sichtkegel-Test), Farben je Platz.

const rgb = (hex) => { const c = new THREE.Color(hex); return [c.r, c.g, c.b]; };
const SHIRTS = [0xc9372c, 0x24406e, 0xeeeadd, 0xd7a52a, 0x2c8d86, 0x2a2a2e, 0x7a3b8c];
const KERCHIEFS = [0xc9372c, 0x1f1f24, 0xf1ecdf, 0x2f5fb0, 0xd7a52a];
const HAIR = [0x2b1d14, 0x5a3a22, 0xc9a35a, 0x1b1b1b];
const FLAGS = [0x1c1c22, 0xc9372c, 0xf1ecdf, 0x2f5fb0, 0xd7a52a];
export const MAST_AT = [90, 74];             // Flutlichtmast an der Zielgeraden (wie in props.js stadium()); Lampenkopf in y + 30

// Gemergte Geometrie ohne Index aus Flächen; Zusatzattribut `tintId`: 0 = feste Farbe, 1 = Instanzfarbe, 2 = zweite Instanzfarbe (tint2)
class FanBuilder {
  constructor() { this.pos = []; this.col = []; this.tid = []; }
  quad(a, b, c, d, color, tint) {
    for (const p of [a, b, c, a, c, d]) { this.pos.push(...p); this.col.push(...color); this.tid.push(tint); }
  }
  box(w, h, d, x, y, z, hex, tint = 0) {
    const x0 = x - w / 2, x1 = x + w / 2, y0 = y - h / 2, y1 = y + h / 2, z0 = z - d / 2, z1 = z + d / 2, c = rgb(hex);
    this.quad([x0, y0, z1], [x1, y0, z1], [x1, y1, z1], [x0, y1, z1], c, tint);
    this.quad([x1, y0, z1], [x1, y0, z0], [x1, y1, z0], [x1, y1, z1], c, tint);
    this.quad([x0, y0, z0], [x0, y0, z1], [x0, y1, z1], [x0, y1, z0], c, tint);
    this.quad([x0, y1, z1], [x1, y1, z1], [x1, y1, z0], [x0, y1, z0], c, tint);       // ohne Unterseite und Rückseite (nie sichtbar: die Fans blicken zum Feld)
    return this;
  }
  geometry() {
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.Float32BufferAttribute(this.pos, 3));
    g.setAttribute('color', new THREE.Float32BufferAttribute(this.col, 3));
    g.setAttribute('tintId', new THREE.Float32BufferAttribute(this.tid, 1));
    g.computeVertexNormals();
    return g;
  }
}

// Sitzender Fan, Ursprung = Mitte der Sitzfläche, Blick +z: Oberkörper (Hemd = Instanzfarbe), Kopf (Haut), Kopftuch (zweite Instanzfarbe)
function fanGeometry() {
  const b = new FanBuilder();
  b.box(0.44, 0.46, 0.24, 0, 0.27, -0.02, 0xffffff, 1);                    // Oberkörper (mit Armen), Hemdfarbe
  b.box(0.2, 0.13, 0.2, 0, 0.56, 0, 0xe0b48c, 0);                         // Kopf (Haut)
  b.box(0.235, 0.08, 0.235, 0, 0.65, 0, 0xffffff, 2);                      // Kopftuch bzw. Haare (zweite Instanzfarbe)
  return b.geometry();
}
// Fahnenträger-Zusatz: hochgereckter Arm, Stange und Fahne (Instanzfarbe) mit kleinem hellen Totenkopf-Punkt
function flagGeometry() {
  const b = new FanBuilder();
  b.box(0.09, 0.4, 0.09, 0.27, 0.62, 0.02, 0xe0b48c, 0);                   // Arm
  b.box(0.03, 1.15, 0.03, 0.27, 1.2, 0.02, 0x7b5230, 0);                   // Stange
  const x0 = 0.285, x1 = 0.97, y0 = 1.42, y1 = 1.78, z = 0.02, white = rgb(0xffffff), bone = rgb(0xf3f0e6);
  b.quad([x0, y0, z], [x1, y0 + 0.04, z], [x1, y1 - 0.04, z], [x0, y1, z], white, 1);
  b.quad([x1, y0 + 0.04, z], [x0, y0, z], [x0, y1, z], [x1, y1 - 0.04, z], white, 1);
  const dx = 0.55, dy = 1.6;
  b.quad([dx - 0.07, dy - 0.07, z + 0.006], [dx + 0.07, dy - 0.07, z + 0.006], [dx + 0.07, dy + 0.07, z + 0.006], [dx - 0.07, dy + 0.07, z + 0.006], bone, 0);
  b.quad([dx + 0.07, dy - 0.07, z - 0.006], [dx - 0.07, dy - 0.07, z - 0.006], [dx - 0.07, dy + 0.07, z - 0.006], [dx + 0.07, dy + 0.07, z - 0.006], bone, 0);
  return b.geometry();
}

// Material mit zweiter Instanzfarbe: tintId 0 = feste Scheitelfarbe, 1 = Instanzfarbe, 2 = `tint2` (je Instanz)
function crowdMaterial() {
  const m = new THREE.MeshLambertMaterial({ vertexColors: true, flatShading: true, side: THREE.DoubleSide });
  m.onBeforeCompile = (sh) => {
    sh.vertexShader = sh.vertexShader
      .replace('#include <common>', '#include <common>\nattribute float tintId;\nattribute vec3 tint2;')
      .replace('#include <color_vertex>', THREE.ShaderChunk.color_vertex.replace('vColor.xyz *= instanceColor.xyz;', 'vColor.xyz *= (tintId < 0.5 ? vec3(1.0) : (tintId < 1.5 ? instanceColor.xyz : tint2));'));
  };
  m.customProgramCacheKey = () => 'h17c-crowd';
  return m;
}

// Matrix (Drehung um y, gleichmäßiger Maßstab sc, Streckung sy in der Höhe) direkt in das Instanzfeld schreiben
function writeFan(arr, i, px, py, pz, yaw, sc, sy) {
  const c = Math.cos(yaw) * sc, s = Math.sin(yaw) * sc, o = i * 16;
  arr[o] = c; arr[o + 1] = 0; arr[o + 2] = -s; arr[o + 3] = 0;
  arr[o + 4] = 0; arr[o + 5] = sy * sc; arr[o + 6] = 0; arr[o + 7] = 0;
  arr[o + 8] = s; arr[o + 9] = 0; arr[o + 10] = c; arr[o + 11] = 0;
  arr[o + 12] = px; arr[o + 13] = py; arr[o + 14] = pz; arr[o + 15] = 1;
}

// ---- Papagei (eigene Gestaltung, überzeichnet groß): rot, blauer Flügel, gelber Schnabel; Kopf nickt, Flügel flattern
function buildParrot() {
  const group = new THREE.Group(); group.name = 'parrot';
  const lit = new THREE.MeshLambertMaterial({ vertexColors: true, flatShading: true, side: THREE.DoubleSide });
  const mesh = (b) => { const m = new THREE.Mesh(b.geometry(), lit); m.castShadow = true; return m; };
  const body = new Builder(), head = new Builder(), wingL = new Builder(), wingR = new Builder(), tail = new Builder();
  body.sph(0.3, 0, 0.62, 0, 0xd5382b, { s: [0.85, 1.25, 0.85], ws: 8, hs: 6 });
  body.sph(0.2, 0, 0.58, 0.14, 0xf0c04a, { s: [0.9, 1.1, 0.55], ws: 6, hs: 4 });            // gelbe Brust
  body.rod([-0.1, 0.18, 0.02], [-0.1, 0.02, 0.08], 0.03, 0.03, 4, 0xd88a2a); body.rod([0.1, 0.18, 0.02], [0.1, 0.02, 0.08], 0.03, 0.03, 4, 0xd88a2a);   // Beine
  body.box(0.07, 0.04, 0.16, -0.1, 0.02, 0.12, 0xd88a2a); body.box(0.07, 0.04, 0.16, 0.1, 0.02, 0.12, 0xd88a2a);
  head.sph(0.2, 0, 0, 0, 0xd5382b, { ws: 8, hs: 6 });
  head.sph(0.1, 0.12, 0.03, 0.1, 0xf4f1e8, { s: [0.6, 1, 1], ws: 5, hs: 4 }); head.sph(0.1, -0.12, 0.03, 0.1, 0xf4f1e8, { s: [0.6, 1, 1], ws: 5, hs: 4 });   // helle Wangen
  head.sph(0.035, 0.15, 0.07, 0.15, 0x111111, { ws: 4, hs: 3 }); head.sph(0.035, -0.15, 0.07, 0.15, 0x111111, { ws: 4, hs: 3 });                          // Augen
  head.cone(0.1, 0.34, 6, 0, -0.02, 0.28, 0xf0c04a, { r: [Math.PI / 2 + 0.55, 0, 0] });                                                                  // Schnabel
  head.cone(0.06, 0.16, 5, 0, -0.17, 0.32, 0x3a3a3a, { r: [Math.PI / 2 + 0.95, 0, 0] });
  head.cone(0.07, 0.2, 5, 0, 0.23, -0.05, 0x2f6fd0, { r: [-0.5, 0, 0] });                                                                                // Schopf
  for (const [wing, sd] of [[wingL, -1], [wingR, 1]]) {
    wing.tri([0, 0.32, 0, sd * 0.62, 0.05, -0.1, sd * 0.1, -0.5, -0.1], 0x2f6fd0);
    wing.tri([0, 0.32, 0, sd * 0.1, -0.5, -0.1, sd * 0.62, 0.05, -0.1], 0x2f6fd0);
    wing.tri([sd * 0.1, 0.1, -0.02, sd * 0.5, -0.1, -0.08, sd * 0.2, -0.38, -0.08], 0xf0c04a);
    wing.tri([sd * 0.1, 0.1, -0.02, sd * 0.2, -0.38, -0.08, sd * 0.5, -0.1, -0.08], 0xf0c04a);
  }
  for (const [x, c] of [[-0.07, 0x2f6fd0], [0, 0x2fa05a], [0.07, 0xd5382b]]) { tail.tri([x, 0, 0, x - 0.05, -0.72, -0.12, x + 0.05, -0.72, -0.12], c); tail.tri([x, 0, 0, x + 0.05, -0.72, -0.12, x - 0.05, -0.72, -0.12], c); }
  group.add(mesh(body));
  const hd = new THREE.Group(); hd.position.set(0, 1.0, 0.1); hd.add(mesh(head)); group.add(hd);
  const wl = new THREE.Group(), wr = new THREE.Group(); wl.position.set(-0.22, 0.78, -0.02); wr.position.set(0.22, 0.78, -0.02);
  wl.add(mesh(wingL)); wr.add(mesh(wingR)); group.add(wl, wr);
  const tl = new THREE.Group(); tl.position.set(0, 0.42, -0.2); tl.rotation.x = 0.35; tl.add(mesh(tail)); group.add(tl);
  return { group, head: hd, wl, wr, tail: tl, lit };
}

// Publikum und Papagei. placements: [[x, z, rot, Höhenmaßstab], …] der Tribünenmodule (props.js: Netz „grandstand“, userData.placements),
// y: Höhe des Bodens in der Gruppe, in die der Aufrufer die Gruppe hängt (gleiches Koordinatensystem wie die Stadiongruppe).
// quality „niedrig“: keine Fans, Papagei statisch.
export function buildStadiumCrowd({ placements = [], y = 0, quality = 'mittel', seed = 1717 } = {}) {
  const low = quality === 'niedrig', hoch = quality === 'hoch';
  const group = new THREE.Group(); group.name = 'stadium_crowd';
  const disposables = [], track = (o) => { disposables.push(o); return o; };
  const out = { crowd: null, parrot: null };
  const stats = { objects: 0, triangles: 0, fans: 0, flags: 0, meshes: 0 };

  if (!low && placements.length) {
    const fanGeo = track(fanGeometry()), flagGeo = track(flagGeometry()), mat = track(crowdMaterial());
    const slots = seatSlots(hoch ? 0.66 : 0.72), fill = hoch ? 0.5 : 0.34, flagP = hoch ? 0.17 : 0.13, r = rng(seed);
    const modules = [], tmpC = new THREE.Color();
    const trisFan = fanGeo.attributes.position.count / 3, trisFlag = flagGeo.attributes.position.count / 3;
    placements.forEach(([mx, mz, rot, sy]) => {
      const cs = Math.cos(rot), sn = Math.sin(rot), seats = [];
      for (const sl of slots) {
        if (r() > fill * (sl.row < 2 ? 1.15 : sl.row > 9 ? 0.85 : 1)) continue;
        const lx = sl.x + (r() - 0.5) * 0.16, lz = sl.z + (r() - 0.5) * 0.1;
        const px = mx + lx * cs + lz * sn, pz = mz - lx * sn + lz * cs, py = y + sl.y * sy;
        seats.push({ px, py, pz, yaw: rot + (r() - 0.5) * 0.5, sc: 0.92 + r() * 0.16, u: ringFraction(px, pz), jit: sl.row * 0.012 + r() * 0.1, flag: r() < flagP,
          shirt: SHIRTS[Math.floor(r() * SHIRTS.length)], tint2: r() < 0.28 ? HAIR[Math.floor(r() * HAIR.length)] : KERCHIEFS[Math.floor(r() * KERCHIEFS.length)], fcol: FLAGS[Math.floor(r() * FLAGS.length)] });
      }
      if (!seats.length) return;
      const flagSeats = seats.map((s, i) => (s.flag ? i : -1)).filter((i) => i >= 0);
      const mk = (geo, n, colorOf, tintOf) => {
        const g = new THREE.BufferGeometry();       // teilt die Scheitelattribute, hat aber eigene Instanzattribute (zweite Farbe)
        for (const k of ['position', 'normal', 'color', 'tintId']) g.setAttribute(k, geo.attributes[k]);
        const t2 = new Float32Array(n * 3);
        for (let i = 0; i < n; i++) { const c = tmpC.setHex(tintOf(i)); t2[i * 3] = c.r; t2[i * 3 + 1] = c.g; t2[i * 3 + 2] = c.b; }
        g.setAttribute('tint2', new THREE.InstancedBufferAttribute(t2, 3));
        const im = new THREE.InstancedMesh(track(g), mat, n);
        for (let i = 0; i < n; i++) im.setColorAt(i, tmpC.setHex(colorOf(i)));
        im.castShadow = false; im.receiveShadow = false;
        return im;
      };
      const fans = mk(fanGeo, seats.length, (i) => seats[i].shirt, (i) => seats[i].tint2);
      const flags = flagSeats.length ? mk(flagGeo, flagSeats.length, (i) => seats[flagSeats[i]].fcol, () => 0xffffff) : null;
      const flagIndex = new Map(); flagSeats.forEach((si, j) => flagIndex.set(si, j));
      const m = { seats, flagSeats, flagIndex, fans, flags, lvl: new Float32Array(seats.length), dirty: false, u0: Infinity, u1: -Infinity };
      seats.forEach((s, i) => { writeFan(fans.instanceMatrix.array, i, s.px, s.py, s.pz, s.yaw, s.sc, 1); m.u0 = Math.min(m.u0, s.u); m.u1 = Math.max(m.u1, s.u); });
      flagSeats.forEach((si, j) => { const s = seats[si]; writeFan(flags.instanceMatrix.array, j, s.px, s.py, s.pz, s.yaw, s.sc, 1); });
      for (const im of [fans, flags]) if (im) { im.instanceMatrix.needsUpdate = true; im.computeBoundingSphere(); im.boundingSphere.radius += 1.8; group.add(im); stats.meshes++; }
      stats.fans += seats.length; stats.flags += flagSeats.length;
      stats.triangles += seats.length * trisFan + flagSeats.length * trisFlag;
      modules.push(m);
    });
    stats.objects += stats.meshes;

    const applyModule = (m, age) => {
      const active = waveModuleActive(age, m.u0, m.u1);
      if (!active && !m.dirty) return;
      const fa = m.fans.instanceMatrix.array, ga = m.flags ? m.flags.instanceMatrix.array : null;
      let any = false, up = false;
      for (let i = 0; i < m.seats.length; i++) {
        const s = m.seats[i], lvl = active ? waveLevel(age, s.u, s.jit) : 0;
        if (lvl > 0) up = true;
        if (lvl === m.lvl[i]) continue;
        m.lvl[i] = lvl;
        // aufstehen: ~0,5 m höher und gestreckt (Arme hoch); Fahnenträger recken die Fahne mit
        writeFan(fa, i, s.px, s.py + 0.5 * lvl, s.pz, s.yaw, s.sc, 1 + 0.45 * lvl);
        const j = m.flagIndex.get(i);
        if (j !== undefined) writeFan(ga, j, s.px, s.py + 0.5 * lvl, s.pz, s.yaw, s.sc, 1 + 0.45 * lvl);
        any = true;
      }
      m.dirty = up;
      if (any) { m.fans.instanceMatrix.needsUpdate = true; if (m.flags) m.flags.instanceMatrix.needsUpdate = true; }
    };
    out.crowd = {
      group, center: { x: 0, z: 0 }, modules, count: stats.fans,
      setVisible(v) { if (group.visible !== v) group.visible = v; },
      setWave(age) { for (const m of modules) applyModule(m, age); },       // age < 0: Grundzustand (alle sitzen)
    };
  }

  // ---- Papagei auf dem Flutlichtmast an der Zielgeraden: sitzt auf dem Lampenkopf (Oberkante y + 31,3), blickt zur Bahn
  {
    const P = buildParrot(), mastTop = y + 31.35;
    P.group.scale.setScalar(2.0);
    P.group.position.set(MAST_AT[0], mastTop, MAST_AT[1]);
    P.group.rotation.y = Math.atan2(-MAST_AT[0], -MAST_AT[1]);
    group.add(P.group);
    stats.objects += 1;
    out.parrot = {
      group: P.group, at: { x: MAST_AT[0], z: MAST_AT[1] }, baseY: mastTop,
      pose(t) {
        const o = parrotPose(t);
        P.head.rotation.x = o.nod; P.head.rotation.z = Math.sin(t * 0.37) * 0.12;
        P.wl.rotation.z = o.wing; P.wr.rotation.z = -o.wing;
        P.tail.rotation.x = 0.35 + o.wing * 0.2;
        P.group.position.y = mastTop + o.hop;
      },
    };
    P.group.traverse((o) => { if (o.isMesh) track(o.geometry); });
    track(P.lit);
  }

  group.traverse((o) => { if (o.isMesh && !o.isInstancedMesh) stats.triangles += (o.geometry.index ? o.geometry.index.count : o.geometry.attributes.position.count) / 3; });
  stats.triangles = Math.round(stats.triangles);
  return { group, parts: out, stats, dispose() { for (const d of disposables) d.dispose?.(); disposables.length = 0; } };
}

// ---- Geisterschiff: durchscheinend, blass, leicht leuchtend; treibt langsam auf einer Ellipse (nur „mittel“/„hoch“)
export function buildGhostShip({ scale = 2.4 } = {}) {
  const group = new THREE.Group(); group.name = 'ghost_ship';
  const disposables = [], track = (o) => { disposables.push(o); return o; };
  const b = new Builder(), L = 23, W = 7, D = 5, hullC = 0x7fd6c4, darkC = 0x4aa89a, sailC = 0xc4f7e6;
  b.geo(hullLoft(L, W, D), { c: hullC, p: [0, 1.15, 0] });
  b.box(L * 0.82, 0.14, W * 0.6, -0.8, 3.05, 0, darkC);                                   // Deck
  b.box(4.6, 2.4, 5.4, -8.7, 4.3, 0, hullC); b.box(4.9, 0.25, 5.8, -8.6, 5.6, 0, darkC);     // Heck
  b.rod([10.2, 4.2, 0], [16.4, 6.6, 0], 0.2, 0.1, 5, darkC);                              // Bugspriet
  b.rod([-1.0, 2.8, 0], [-0.8, 15.5, 0], 0.32, 0.17, 6, darkC);                           // Großmast
  b.rod([6.2, 3.0, 0], [6.3, 12.5, 0], 0.26, 0.14, 6, darkC);                             // Vormast
  b.box(0.2, 0.2, 7.2, -0.9, 10.8, 0, darkC); b.box(0.2, 0.2, 6.4, 6.3, 9.8, 0, darkC);   // Rahen
  // Segel quer zur Schiffsachse (Breite in z), Unterkante ausgefranst, leicht gewölbt
  [[-0.9, 5.2, 10.8, 3.4], [-0.9, 11.2, 14.6, 2.3], [6.3, 5.6, 9.8, 3.0]].forEach(([x, y0, y1, hw], i) => {
    const r = rng(40 + i), top = [], bot = [], n = 6;
    for (let k = 0; k <= n; k++) {
      const u = k / n, zz = -hw + 2 * hw * u, xx = x + 0.45 * Math.sin(Math.PI * u);
      top.push([xx, y1, zz]); bot.push([xx, y0 + (k % 2 ? 0.2 : 0) * (y1 - y0) + r() * 0.1 * (y1 - y0), zz]);
    }
    for (let k = 0; k < n; k++) { b.tri([...top[k], ...bot[k], ...top[k + 1]], sailC); b.tri([...top[k + 1], ...bot[k], ...bot[k + 1]], sailC); }
  });
  b.tri([-0.9, 15.4, 0, -0.9 - 3.6, 14.9, 0.1, -0.9 - 1.8, 13.9, 0], 0x203038);          // zerfetzte dunkle Flagge
  for (const [x, y, z] of [[-11.1, 4.4, 1.4], [-11.1, 4.4, -1.4], [10.4, 3.2, 0]]) b.box(0.45, 0.6, 0.45, x, y, z, 0xe6ff9a);      // Laternen
  const geo = track(b.geometry());
  const mat = track(new THREE.MeshBasicMaterial({ vertexColors: true, transparent: true, opacity: 0.56, depthWrite: false, side: THREE.DoubleSide }));
  const ship = new THREE.Mesh(geo, mat); ship.scale.setScalar(scale);
  const sw = new THREE.Group(); sw.add(ship); group.add(sw);
  // Dunst am Wasserspiegel
  const mistGeo = track(new THREE.CircleGeometry(L * 0.8 * scale, 14).rotateX(-Math.PI / 2));
  const mist = new THREE.Mesh(mistGeo, track(new THREE.MeshBasicMaterial({ color: 0xcfeeea, transparent: true, opacity: 0.2, depthWrite: false, side: THREE.DoubleSide })));
  mist.position.y = 0.12; group.add(mist);
  const base = { x: 0, y: 0, z: 0 }, A = 34, Bz = 16, w = 0.018;
  const ghost = {
    group, base,
    place(x, y, z) { base.x = x; base.y = y; base.z = z; group.position.set(x, y, z); },
    tick(t, f) {
      if (f) { const d = Math.hypot(f.x - base.x, f.z - base.z); group.visible = d < 900; if (d >= 900) return; }
      const px = Math.cos(t * w) * A, pz = Math.sin(t * w) * Bz, vx = -Math.sin(t * w) * A, vz = Math.cos(t * w) * Bz;
      group.position.set(base.x + px, base.y, base.z + pz);
      sw.rotation.y = Math.atan2(-vz, vx);
      sw.position.y = Math.sin(t * 0.55) * 0.35; sw.rotation.z = Math.sin(t * 0.43) * 0.035; sw.rotation.x = Math.sin(t * 0.31 + 1) * 0.02;
      ship.material.opacity = 0.56 + 0.08 * Math.sin(t * 0.6);
    },
  };
  return { group, parts: { ghost }, stats: { objects: 2, triangles: Math.round(geo.attributes.position.count / 3 + mistGeo.index.count / 3) }, dispose() { for (const d of disposables) d.dispose?.(); disposables.length = 0; } };
}
