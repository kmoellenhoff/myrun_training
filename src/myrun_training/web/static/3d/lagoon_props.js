// Lagunen-Atoll: eigene Low-Poly-Modelle – Pfahlhütte (Stelzenhain) und Brückenkopf (Torbogen mit Schild und Laterne am Anfang der
// Brücke zwischen Klaus Island und dem Atoll). Alles aus wenigen gemergten Netzen mit Scheitelfarben; Schilder sind unbeleuchtete
// Texturen. Eigene Entwürfe ohne Vorbild. Reine Anzeige, keine Netzkommunikation.
import { THREE } from './engine.js';

const FONT = '"Inter", "DejaVu Sans", sans-serif';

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

function boardTexture(lines, { w = 512, h = 192, bg = '#1f6f78', fg = '#fff3d6', accent = '#ffd98a' } = {}) {
  const cv = document.createElement('canvas'); cv.width = w; cv.height = h;
  const c = cv.getContext('2d');
  c.fillStyle = bg; c.fillRect(0, 0, w, h);
  c.strokeStyle = '#0c3b42'; c.lineWidth = h * 0.07; c.strokeRect(h * 0.035, h * 0.035, w - h * 0.07, h - h * 0.07);
  c.strokeStyle = accent; c.lineWidth = h * 0.016; c.strokeRect(h * 0.1, h * 0.1, w - h * 0.2, h - h * 0.2);
  c.textAlign = 'center'; c.textBaseline = 'alphabetic';
  const fit = (text, y, size, color) => {
    c.fillStyle = color; c.font = `800 ${size}px ${FONT}`;
    const tw = c.measureText(text).width, max = w * 0.82;
    if (tw > max) c.font = `800 ${Math.floor(size * max / tw)}px ${FONT}`;
    c.fillText(text, w / 2, y);
  };
  if (lines.length === 1) fit(lines[0], h * 0.64, h * 0.42, accent);
  else { fit(lines[0], h * 0.42, h * 0.27, fg); fit(lines[1], h * 0.8, h * 0.32, accent); }
  const t = new THREE.CanvasTexture(cv); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 4;
  return t;
}

export function createLagoonProps(quality = 'mittel') {
  const low = quality === 'niedrig';
  const disposables = [];
  const track = (o) => { disposables.push(o); return o; };
  const matLit = track(new THREE.MeshLambertMaterial({ vertexColors: true, flatShading: true, side: THREE.DoubleSide }));
  const matGlow = track(new THREE.MeshBasicMaterial({ vertexColors: true, color: new THREE.Color(3, 3, 3) }));      // G1: HDR-Wert über der Bloom-Schwelle (leuchtet nur hier)
  const fromParts = (b, shadow = true) => {
    const g = new THREE.Group();
    const lit = Parts.merge(b.lit); if (lit) { const m = new THREE.Mesh(track(lit), matLit); m.castShadow = shadow && !low; m.receiveShadow = true; g.add(m); }
    const gl = Parts.merge(b.glow); if (gl) g.add(new THREE.Mesh(track(gl), matGlow));
    return g;
  };

  // ---- Pfahlhütte: Boden auf Pfählen (y = 0 ist die Oberkante des Bodens), Wände in Pastell, Palmdach, Veranda, Leiter, Laterne.
  // opts.pile: Länge der Pfähle nach unten (m); Vorderseite (Tür, Veranda) nach +z
  function stiltHut({ pile = 2.4, scale = 1, variant = 0 } = {}) {
    const b = new Parts(), wood = 0x9b7549, woodD = 0x5e4430, wall = [0xf2e3c2, 0xbfe3dc, 0xf6d3b8][variant % 3], roof = 0xcaa14e, roofD = 0x9a7632, teal = 0x2f9fa0;
    b.box(5.0, 0.28, 4.6, 0, -0.14, 0.2, wood);                                               // Boden mit Veranda vorn
    for (const x of [-2.3, 0, 2.3]) for (const z of [-1.8, 2.2]) b.cyl(0.17, 0.2, pile + 0.2, 6, x, -pile / 2 - 0.1, z, woodD);
    b.box(3.6, 2.15, 2.9, 0, 1.07, -0.5, wall);                                               // Wohnraum
    b.box(3.7, 0.12, 3.0, 0, 0.06, -0.5, woodD);                                              // Sockelleiste
    b.cone(3.35, 2.1, 4, 0, 3.2, -0.5, roof, { r: [0, Math.PI / 4, 0], s: [1.08, 1, 0.9] });  // Palmdach (vierseitig)
    b.cone(3.5, 0.5, 4, 0, 2.3, -0.5, roofD, { r: [0, Math.PI / 4, 0], s: [1.08, 1, 0.92] });
    b.box(0.9, 1.5, 0.08, -0.5, 0.82, 0.98, woodD);                                           // Tür
    b.box(0.8, 0.7, 0.08, 1.05, 1.3, 0.98, teal);                                             // Fenster mit Laden
    b.box(0.95, 0.07, 0.12, 1.05, 0.9, 1.04, woodD);
    for (const x of [-2.2, 2.2]) b.cyl(0.07, 0.07, 1.9, 5, x, 0.95, 2.35, woodD);             // Verandastützen
    b.box(4.6, 0.09, 0.09, 0, 1.0, 2.35, woodD);                                              // Geländer
    b.box(4.6, 0.09, 0.09, 0, 1.9, 2.35, woodD);
    for (const x of [-1.2, 0, 1.2]) b.cyl(0.05, 0.05, 0.9, 4, x, 0.5, 2.35, woodD);
    b.box(0.6, pile + 0.4, 0.1, 2.9, -pile / 2 + 0.1, 0.8, woodD, { r: [0.0, 0, 0.0] });         // Leiter (Holme)
    b.cyl(0.04, 0.04, 0.9, 4, 0, 1.55, 2.35, 0x2b2b2b);
    b.sph(0.2, 0, 1.2, 2.35, 0xffd98a, { glow: true });                                        // Laterne
    const g = fromParts(b);
    g.scale.setScalar(scale);
    g.userData.pile = pile;
    return g;
  }

  // ---- Brückenkopf: Torbogen aus Holz am Anfang der Brücke (Vorderseite = Seite zum Land = +z, Durchgang entlang z)
  function bridgeHead({ lines = ['Atollbrücke', 'zum Lagunen-Atoll'] } = {}) {
    const b = new Parts(), wood = 0x9b7549, woodD = 0x5e4430, teal = 0x2f9fa0;
    for (const x of [-2.15, 2.15]) {
      b.box(0.34, 4.2, 0.34, x, 2.1, 0, wood);
      b.box(0.5, 0.3, 0.5, x, 0.15, 0, woodD);
      b.cyl(0.06, 0.06, 1.3, 4, x, 3.4, 0, woodD, { r: [0, 0, 0.0] });
      b.sph(0.2, x, 4.55, 0, 0xffd98a, { glow: true });
    }
    b.box(4.9, 0.34, 0.4, 0, 4.15, 0, wood);
    b.box(4.9, 0.18, 0.5, 0, 4.4, 0, teal);
    for (const s of [-1, 1]) b.box(0.18, 1.0, 0.18, s * 1.7, 3.55, 0, woodD, { r: [0, 0, s * 0.7] });      // Streben
    const g = fromParts(b);
    const tex = track(boardTexture(lines));
    const sign = new THREE.Mesh(track(new THREE.PlaneGeometry(2.9, 1.08)), track(new THREE.MeshBasicMaterial({ map: tex })));
    sign.position.set(0, 3.15, 0.26); g.add(sign);
    const back = sign.clone(); back.rotation.y = Math.PI; back.position.z = -0.26; g.add(back);
    return g;
  }

  function make(type, opts = {}) {
    if (type === 'stilt_hut') return stiltHut(opts);
    if (type === 'bridge_head') return bridgeHead(opts);
    throw new Error(`Lagunen-Modell unbekannt: ${type}`);
  }
  return { make, dispose() { for (const d of disposables) d.dispose?.(); disposables.length = 0; } };
}
