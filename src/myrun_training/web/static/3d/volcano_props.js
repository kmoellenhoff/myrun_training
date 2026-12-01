// H16b: Eigene Low-Poly-Modelle der Vulkaninsel: Grog-Brauerei am Krater (Wahrzeichen), Fähranleger, Basaltsäulen, kahle
// Bäume und Aschesträucher (instanziert). Alles aus wenigen gemergten Netzen mit Scheitelfarben; Schilder sind unbeleuchtete
// Texturen. Eigene Entwürfe ohne Vorbild. Reine Anzeige, keine Netzkommunikation.
import { THREE } from './engine.js';
import { rng } from './noise.js';

const FONT = '"Inter", "DejaVu Sans", sans-serif';

// Sammelt Teilformen (Position, Drehung, Farbe) und verschmilzt sie zu einem Netz mit Scheitelfarben (wie props.js)
class Parts {
  constructor() { this.lit = []; this.glow = []; }
  geo(g, { p = [0, 0, 0], r = [0, 0, 0], s = [1, 1, 1], c = 0xffffff, glow = false } = {}) {
    const m = new THREE.Matrix4().compose(new THREE.Vector3(...p), new THREE.Quaternion().setFromEuler(new THREE.Euler(...r)), new THREE.Vector3(...s));
    (glow ? this.glow : this.lit).push({ g, m, c: new THREE.Color(c) });
    return this;
  }
  box(w, h, d, x, y, z, c, o = {}) { return this.geo(new THREE.BoxGeometry(w, h, d), { p: [x, y, z], c, ...o }); }
  cyl(rt, rb, h, seg, x, y, z, c, o = {}) { return this.geo(new THREE.CylinderGeometry(rt, rb, h, seg), { p: [x, y, z], c, ...o }); }
  cone(r, h, seg, x, y, z, c, o = {}) { return this.geo(new THREE.ConeGeometry(r, h, seg), { p: [x, y, z], c, ...o }); }
  ico(r, x, y, z, c, o = {}) { return this.geo(new THREE.IcosahedronGeometry(r, o.detail || 0), { p: [x, y, z], c, ...o }); }
  sph(r, x, y, z, c, o = {}) { return this.geo(new THREE.SphereGeometry(r, 8, 6), { p: [x, y, z], c, ...o }); }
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
}

function boardTexture(lines, { w = 512, h = 256, bg = '#3a2418', fg = '#ffe2b0', accent = '#ffb23a' } = {}) {
  const cv = document.createElement('canvas'); cv.width = w; cv.height = h;
  const c = cv.getContext('2d');
  c.fillStyle = bg; c.fillRect(0, 0, w, h);
  c.strokeStyle = '#1c0f08'; c.lineWidth = h * 0.06; c.strokeRect(h * 0.03, h * 0.03, w - h * 0.06, h - h * 0.06);
  c.strokeStyle = accent; c.lineWidth = h * 0.014; c.strokeRect(h * 0.09, h * 0.09, w - h * 0.18, h - h * 0.18);
  c.textAlign = 'center'; c.textBaseline = 'alphabetic';
  const fit = (text, y, size, color) => {
    c.fillStyle = color; c.font = `800 ${size}px ${FONT}`;
    const tw = c.measureText(text).width, max = w * 0.84;
    if (tw > max) c.font = `800 ${Math.floor(size * max / tw)}px ${FONT}`;
    c.fillText(text, w / 2, y);
  };
  if (lines.length === 1) fit(lines[0], h * 0.62, h * 0.4, accent);
  else { fit(lines[0], h * 0.4, h * 0.26, fg); fit(lines[1], h * 0.78, h * 0.34, accent); }
  const t = new THREE.CanvasTexture(cv); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 4;
  return t;
}

export function createVolcanoProps(quality = 'mittel') {
  const low = quality === 'niedrig';
  const disposables = [];
  const track = (o) => { disposables.push(o); return o; };
  const matLit = track(new THREE.MeshLambertMaterial({ vertexColors: true, flatShading: true, side: THREE.DoubleSide }));
  const matGlow = track(new THREE.MeshBasicMaterial({ vertexColors: true, color: new THREE.Color(3, 3, 3) }));      // G1: HDR-Wert über der Bloom-Schwelle (leuchtet nur hier)
  const fromParts = (b, shadow = true) => {
    const g = new THREE.Group();
    const lit = Parts.merge(b.lit); if (lit) { const m = new THREE.Mesh(track(lit), matLit); m.castShadow = shadow; m.receiveShadow = true; g.add(m); }
    const gl = Parts.merge(b.glow); if (gl) g.add(new THREE.Mesh(track(gl), matGlow));
    return g;
  };
  const sign = (w, h, lines, x, y, z) => {
    const m = new THREE.Mesh(track(new THREE.PlaneGeometry(w, h)), track(new THREE.MeshBasicMaterial({ map: track(boardTexture(lines)) })));
    m.position.set(x, y, z); return m;
  };

  // ---- Grog-Brauerei am Krater: Steinsockel, Fachwerkhalle mit Schieferdach, Sudhaus-Turm mit Kupferkessel, Fässer, Schild.
  // Vorderseite nach +z, Boden bei y = 0 (der Sockel reicht 4 m tief, damit sie am Hang nicht schwebt)
  function brewery() {
    const b = new Parts(), stone = 0x5d5459, stoneD = 0x453d42, wood = 0x8c6a46, woodD = 0x5a4030, slate = 0x4d2c2c, copper = 0xc47a46;
    b.box(17, 5, 12, 0, -1.5, 0, stoneD);                             // Sockel (teils im Hang)
    b.box(10.4, 1.7, 7, -1.6, 0.85, 0, stone);                        // Halle: Steinsockelgeschoss
    b.box(10.4, 2.9, 7, -1.6, 3.15, 0, wood);                         // Fachwerkgeschoss
    for (let i = -2; i <= 2; i++) b.box(0.22, 2.9, 7.1, -1.6 + i * 2.1, 3.15, 0, woodD);
    b.box(10.5, 0.2, 0.2, -1.6, 3.15, 3.55, woodD); b.box(10.5, 0.2, 0.2, -1.6, 4.4, 3.55, woodD);
    // Satteldach (zwei geneigte Platten) mit Giebelbalken
    for (const sd of [-1, 1]) b.box(11.4, 0.35, 4.4, -1.6, 6.15, sd * 1.95, slate, { r: [sd * 0.62, 0, 0] });
    b.box(11.6, 0.4, 0.5, -1.6, 7.2, 0, woodD);
    // Sudhaus-Turm rechts
    b.cyl(2.5, 2.8, 8.2, 8, 5.4, 3.1, -0.4, woodD); b.cyl(2.55, 2.55, 0.35, 8, 5.4, 5.2, -0.4, stoneD);
    b.cone(3.1, 3.4, 8, 5.4, 8.8, -0.4, slate);
    b.sph(0.35, 5.4, 10.8, -0.4, copper);
    // Kupferkessel am Turm mit Rohr zur Halle
    b.sph(1.7, 5.2, 1.4, 3.3, copper, { s: [1, 1.1, 1] }); b.cyl(0.35, 0.45, 1.0, 8, 5.2, 2.9, 3.3, copper);
    b.cyl(0.22, 0.22, 4.2, 6, 2.6, 2.6, 3.1, copper, { r: [0, 0, Math.PI / 2] });
    // Schornstein, glühende Mündung
    b.box(1.1, 3.4, 1.1, -5.2, 7.6, -1.6, stoneD); b.box(0.8, 0.12, 0.8, -5.2, 9.34, -1.6, 0xff6a1a, { glow: true });
    // Tür, Fenster mit Licht, Laternen
    b.box(1.6, 2.3, 0.2, -1.6, 1.15, 3.55, woodD);
    for (const x of [-5.4, -3.6, 0.4, 2.2]) b.box(0.95, 0.95, 0.12, x, 3.4, 3.58, 0xffc562, { glow: true });
    for (const x of [-3.2, 0.0]) { b.cyl(0.05, 0.05, 1.6, 5, x, 2.4, 3.9, woodD); b.sph(0.22, x, 3.35, 3.9, 0xffc562, { glow: true }); }
    // Fässer und Kisten vor der Halle
    const rand = rng(31);
    for (let i = 0; i < (low ? 5 : 9); i++) {
      const x = -6.8 + (i % 5) * 1.0 + rand() * 0.2, z = 4.9 + Math.floor(i / 5) * 1.05;
      b.cyl(0.43, 0.43, 0.95, 8, x, 0.48 + (i === 8 ? 0.9 : 0), z, i % 3 ? 0x8a5a2e : 0x6e4624);
      b.cyl(0.45, 0.45, 0.07, 8, x, 0.2 + (i === 8 ? 0.9 : 0), z, 0x2c2420); b.cyl(0.45, 0.45, 0.07, 8, x, 0.74 + (i === 8 ? 0.9 : 0), z, 0x2c2420);
    }
    // Schild auf Pfosten
    b.box(0.2, 3.4, 0.2, 4.4, 1.7, 5.9, woodD); b.box(0.2, 3.4, 0.2, 7.4, 1.7, 5.9, woodD); b.box(3.4, 1.6, 0.2, 5.9, 3.4, 5.9, 0x2a180e);
    const g = fromParts(b);
    g.add(sign(3.1, 1.4, ['Grog-Brauerei', 'am Krater'], 5.9, 3.4, 6.02));
    g.userData.height = 11;
    return g;
  }

  // ---- Fähranleger: breiter Landesteg am Ende des Hafenstegs (Länge entlang −z, Oberkante y = 0), Poller, Laternen, Schild
  function ferryDock() {
    const b = new Parts(), wood = 0x8a6a45, woodD = 0x4e3826;
    for (let i = 0; i < 13; i++) b.box(7.4, 0.16, 0.5, 0, -0.08, 2.9 - i * 0.5 - 0.25, i % 2 ? 0x9a7a52 : wood);
    for (const sx of [-1, 1]) for (const z of [-3.2, 0.2, 3.1]) b.cyl(0.18, 0.2, 7, 6, sx * 3.5, -3.1, z, woodD);
    for (const sx of [-1, 1]) { b.box(0.14, 0.14, 6.6, sx * 3.5, 0.95, 0, woodD); }
    for (const z of [-2.5, 2.3]) for (const sx of [-1, 1]) { b.cyl(0.2, 0.26, 0.7, 7, sx * 2.6, 0.35, z, 0x2f2a2c); b.sph(0.22, sx * 2.6, 0.78, z, 0x2f2a2c); }
    for (const z of [-3.3, 3.0]) for (const sx of [-1, 1]) { b.cyl(0.07, 0.07, 2.3, 5, sx * 3.5, 1.15, z, woodD); b.sph(0.26, sx * 3.5, 2.45, z, 0xffc562, { glow: true }); }
    b.box(0.18, 3.0, 0.18, 0, 1.5, -3.4, woodD); b.box(3.0, 1.2, 0.16, 0, 3.0, -3.4, 0x2a180e);
    const g = fromParts(b);
    g.add(sign(2.8, 1.05, ['Fähre', 'Anleger'], 0, 3.0, -3.3).rotateY(Math.PI));
    g.add(sign(2.8, 1.05, ['Fähre', 'Anleger'], 0, 3.0, -3.5));
    return g;
  }

  // ---- Instanzen: kahle Bäume, Aschesträucher, Basaltsäulen (je ein Netz, einmal pro Szene)
  function deadTreeGeometry(seed) {
    const r = rng(seed), b = new Parts(), bark = 0x2a2220, bark2 = 0x3a302c;
    const H = 4.2 + r() * 2.2;
    b.cyl(0.13, 0.3, H, 6, 0, H / 2, 0, bark, { r: [(r() - 0.5) * 0.18, 0, (r() - 0.5) * 0.18] });
    const n = 4 + Math.floor(r() * 3);
    for (let i = 0; i < n; i++) {
      const y = H * (0.45 + 0.5 * (i / n)), a = r() * 6.28, len = 1.2 + r() * 1.5;
      b.cyl(0.04, 0.12, len, 5, Math.cos(a) * len * 0.32, y + len * 0.28, Math.sin(a) * len * 0.32, i % 2 ? bark : bark2,
        { r: [Math.sin(a) * 0.9, 0, -Math.cos(a) * 0.9] });
    }
    return Parts.merge(b.lit);
  }
  function ashBushGeometry(seed) {
    const r = rng(seed), b = new Parts(), cols = [0x5e5c48, 0x4b4a3a, 0x6c6650];
    for (let i = 0; i < 4; i++) b.ico(0.5 + r() * 0.35, (r() - 0.5) * 1.0, 0.28 + r() * 0.2, (r() - 0.5) * 1.0, cols[i % 3], { s: [1, 0.7, 1] });
    return Parts.merge(b.lit);
  }
  function basaltGeometry(seed) {
    const r = rng(seed), b = new Parts(), cols = [0x2c292f, 0x37333a, 0x25222a];
    const n = 5 + Math.floor(r() * 4);
    for (let i = 0; i < n; i++) {
      const a = r() * 6.28, d = i ? 0.5 + r() * 1.1 : 0, h = 1.2 + r() * 2.6;
      b.cyl(0.42, 0.46, h, 6, Math.cos(a) * d, h / 2 - 0.3, Math.sin(a) * d, cols[i % 3], { r: [(r() - 0.5) * 0.1, r() * 1.0, (r() - 0.5) * 0.1] });
    }
    return Parts.merge(b.lit);
  }

  function postGeometry() {            // Leitpfosten: dunkler Pfahl, helles Band, rote Kappe (Reflektor)
    const b = new Parts();
    b.cyl(0.07, 0.08, 1.15, 5, 0, 0.55, 0, 0x3a2f2c); b.cyl(0.075, 0.075, 0.22, 5, 0, 0.95, 0, 0xe8dcc8); b.cyl(0.08, 0.08, 0.1, 5, 0, 1.17, 0, 0xd13a24);
    return Parts.merge(b.lit);
  }

  // objects: [{type, x, y (Kurs), rot, scale}] der Typen dead_tree | ash_bush | basalt | post; ground(x, z) in Weltkoordinaten
  function vegetation(objects, ground, density = 1) {
    const out = new THREE.Group();
    const defs = { dead_tree: [deadTreeGeometry(11), deadTreeGeometry(12), deadTreeGeometry(13)], ash_bush: [ashBushGeometry(21), ashBushGeometry(22)],
      basalt: [basaltGeometry(31), basaltGeometry(32), basaltGeometry(33)], post: [postGeometry()] };
    const m4 = new THREE.Matrix4(), q = new THREE.Quaternion(), e = new THREE.Euler(), p = new THREE.Vector3(), s = new THREE.Vector3(), col = new THREE.Color();
    for (const [type, geos] of Object.entries(defs)) {
      const list = objects.filter((o) => o.type === type);
      const keep = type === 'basalt' || type === 'post' ? list : list.filter((_, i) => (i * 0.6180339887) % 1 < density);
      geos.forEach((geo, v) => {
        const mine = keep.filter((_, i) => i % geos.length === v);
        if (!mine.length) return;
        track(geo);
        const im = new THREE.InstancedMesh(geo, matLit, mine.length);
        mine.forEach((o, i) => {
          const g = ground(o.x, -o.y);
          q.setFromEuler(e.set(0, o.rot || 0, 0)); p.set(o.x, g - 0.1, -o.y); const k = o.scale || 1; s.set(k, k, k);
          im.setMatrixAt(i, m4.compose(p, q, s));
          const shade = 0.85 + ((i * 7 + v * 3) % 10) * 0.03; col.setRGB(shade, shade, shade); im.setColorAt(i, col);
        });
        im.instanceMatrix.needsUpdate = true; im.castShadow = type !== 'ash_bush' && type !== 'post'; im.receiveShadow = true; im.computeBoundingSphere();
        out.add(im);
      });
    }
    return out;
  }

  return {
    make(type, opts = {}) {
      const o = type === 'brewery' ? brewery() : type === 'ferry_dock' ? ferryDock() : new THREE.Group();
      o.userData.type = type;
      if (opts.scale) o.scale.multiplyScalar(opts.scale);
      return o;
    },
    vegetation,
    dispose() { for (const d of disposables) d.dispose?.(); disposables.length = 0; },
  };
}
