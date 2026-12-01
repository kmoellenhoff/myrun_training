// Nebelinsel: eigene Low-Poly-Modelle – Mooskapelle (verlassene Kapelle auf der Waldkuppe), Leuchtfeuer (Turmruine mit Feuerkorb),
// Geisterschiff (durchscheinend, mit Laternen und dem Geisterkapitän am Ruder), Wegleuchten sowie Nadelbäume, Birken und Farne
// (instanziert). Alles aus wenigen gemergten Netzen mit Scheitelfarben. Eigene Entwürfe ohne Vorbild (Bezug zum Geisterschiff
// und zum Geisterkapitän aus H12/H13/H17c nur in der Idee, nicht im Modell). Reine Anzeige, keine Netzkommunikation.
import { THREE } from './engine.js';
import { rng } from './noise.js';

// Sammelt Teilformen (Position, Drehung, Farbe) und verschmilzt sie zu einem Netz mit Scheitelfarben (wie volcano_props.js)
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
  tri(pts, c, glow = false) {
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.Float32BufferAttribute(pts, 3));
    (glow ? this.glow : this.lit).push({ g, m: new THREE.Matrix4(), c: new THREE.Color(c) });
    return this;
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
}

// Rumpf als Spantenmodell: Länge L entlang x (Bug bei +x), größte Breite W, Tiefe D unter der Wasserlinie, Bordwand H hoch
function hullGeometry(L, W, D, H, c1, c2) {
  const parts = new Parts(), n = 9, sec = [];
  for (let i = 0; i <= n; i++) {
    const s = i / n, x = (s - 0.5) * L, shape = Math.pow(Math.sin(Math.PI * (0.06 + 0.88 * s)), 0.65);
    const w = W / 2 * shape * (s > 0.7 ? 1 - (s - 0.7) * 0.9 : 1), top = H * (0.85 + 0.55 * Math.pow(Math.abs(2 * s - 1), 2.2) + (s > 0.5 ? 0.12 : 0));
    sec.push({ x, w, top, bot: -D * (0.35 + 0.65 * Math.sin(Math.PI * (0.1 + 0.8 * s))) });
  }
  for (let i = 0; i < n; i++) {
    const a = sec[i], b = sec[i + 1];
    for (const sd of [-1, 1]) {
      const A = [a.x, a.top, sd * a.w], B = [b.x, b.top, sd * b.w], C = [b.x, b.bot, 0], Dd = [a.x, a.bot, 0];
      parts.tri([...A, ...B, ...C], sd > 0 ? c1 : c2); parts.tri([...A, ...C, ...Dd], sd > 0 ? c1 : c2);
    }
  }
  const e = sec[n], f = sec[0];
  parts.tri([e.x, e.top, e.w, e.x, e.top, -e.w, e.x, e.bot, 0], c2); parts.tri([f.x, f.top, f.w, f.x, f.top, -f.w, f.x, f.bot, 0], c2);
  return Parts.merge(parts.lit);
}

export function createNebelProps(quality = 'mittel') {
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

  // ---- Mooskapelle: kleine Steinkapelle ohne halbes Dach, Stufengiebel mit Glockenstuhl, bemooste Mauern, schiefe Grabsteine, trübe Lichter.
  // Vorderseite (Tür) nach +z, Boden bei y = 0 (der Sockel reicht etwas in den Hang)
  function chapel() {
    const b = new Parts(), stone = 0x7d8794, stoneD = 0x59626f, moss = 0x3f6a53, mossL = 0x58866a, slate = 0x3c4558, wood = 0x4a3a30, mist = 0xcdeeff;
    b.box(8.0, 2.6, 12.0, 0, -1.1, 0, stoneD);                                          // Sockel (reicht in den Hang)
    b.box(0.8, 5.0, 10.4, -3.1, 3.0, 0, stone);                                          // Seitenwand links (ganz)
    b.box(0.8, 3.2, 6.2, 3.1, 2.1, -2.0, stone); b.box(0.8, 1.7, 2.6, 3.1, 1.35, 3.6, stone);   // Seitenwand rechts (eingestürzt)
    b.box(0.8, 1.4, 1.4, 3.1, 4.3, -4.6, stone, { r: [0, 0, 0.1] });
    b.box(7.0, 5.0, 0.8, 0, 3.0, -5.2, stone);                                           // Rückwand
    b.box(2.5, 5.0, 0.8, -2.25, 3.0, 5.2, stone); b.box(2.5, 5.0, 0.8, 2.25, 3.0, 5.2, stone);   // Frontwand mit Türöffnung (2,0 m breit)
    b.box(2.1, 1.7, 0.8, 0, 4.15, 5.2, stone);
    for (const [w, y] of [[6.6, 5.9], [5.0, 6.5], [3.4, 7.1], [1.8, 7.7]]) b.box(w, 0.62, 0.8, 0, y, 5.2, stone);      // Stufengiebel
    b.box(1.2, 1.4, 0.6, 0, 8.7, 5.2, stoneD); b.box(0.7, 0.8, 0.5, 0, 8.7, 5.2, 0x1a1e26);                          // Glockenstuhl mit Öffnung
    b.sph(0.34, 0, 8.5, 5.2, 0x8f7a58, { s: [1, 1.15, 1] });                                                          // Glocke
    b.box(0.14, 1.5, 0.14, 0.15, 9.9, 5.2, wood, { r: [0, 0, 0.35] }); b.box(0.8, 0.14, 0.14, 0.4, 10.2, 5.2, wood, { r: [0, 0, 0.35] });   // schiefes Kreuz
    b.box(3.9, 0.3, 10.6, -1.7, 5.9, 0, slate, { r: [0, 0, 0.36] });                                                  // Restdach links
    for (const z of [-4, -1.3, 1.4, 4]) b.box(0.22, 0.22, 0.22, 1.0, 5.6, z, wood).box(0.22, 4.0, 0.22, 1.4, 6.4, z, wood, { r: [0, 0, -0.36] });   // Sparren rechts
    b.box(7.0, 0.3, 0.4, 0, 6.9, 0, wood);                                                                              // First
    for (const [x, z, w, d] of [[-3.1, -3, 0.9, 3], [3.0, -2, 0.9, 2.4], [-1.5, 5.2, 2.0, 0.9], [0, -5.2, 3, 0.9]]) b.box(w, 0.22, d, x, 5.55 - (x > 0 ? 2.4 : 0), z, moss);   // Moos auf den Mauerkronen
    for (let i = 0; i < 9; i++) b.box(0.5 + (i % 3) * 0.25, 0.4 + (i % 4) * 0.2, 0.5 + (i % 2) * 0.3, (i - 4) * 1.5, 0.3, 6.4 + (i % 3) * 0.5, i % 2 ? stoneD : mossL, { r: [0.1 * i, i * 0.9, 0] });   // Mooskissen am Fuß
    // Grabsteine
    for (const [x, z, r] of [[-5.2, 4, 0.18], [-6.4, 1, -0.12], [-5.6, -2.5, 0.22], [5.6, 6.6, -0.2], [6.9, 3.4, 0.1]]) {
      b.box(0.8, 1.3, 0.22, x, 0.3, z, stone, { r: [0, 0.4, r] }); b.box(0.9, 0.12, 0.3, x, -0.34, z, moss);
    }
    // trübe Lichter: Türöffnung, zwei hohe Fenster
    b.box(1.5, 2.8, 0.06, 0, 1.4, 4.9, 0xb9ff8a, { glow: true });
    for (const z of [-2.2, 2.2]) b.box(0.1, 1.6, 0.9, -2.68, 3.4, z, 0x9cc8ff, { glow: true });
    const g = fromParts(b);
    // Dunst in der Ruine
    g.userData.height = 10.5;
    return g;
  }

  // ---- Leuchtfeuer: Turmruine in verblassten Ringen, abgebrochene Krone, Feuerkorb mit Flamme (Mesh `flame` für das Flackern).
  // Boden bei y = 0, Höhe der Flamme `lampY`
  function beacon() {
    const b = new Parts(), stone = 0x9aa3b0, stoneD = 0x6b7482, band = 0x8d5a55, bandD = 0x6c4543, moss = 0x3f6a53, iron = 0x252a33;
    b.cyl(3.6, 4.1, 1.4, 10, 0, 0.1, 0, stoneD);                                             // Sockel
    b.cyl(2.7, 3.3, 4.6, 10, 0, 3.1, 0, stone);
    b.cyl(2.3, 2.7, 3.6, 10, 0, 7.2, 0, band);
    b.cyl(2.0, 2.3, 3.2, 10, 0, 10.6, 0, stone);
    b.cyl(2.55, 2.55, 0.3, 10, 0, 12.35, 0, stoneD);                                         // Galerie
    // abgebrochene Mauerkrone: Stücke in unterschiedlicher Höhe
    for (let i = 0; i < 10; i++) {
      const a = (i / 10) * Math.PI * 2, h = i % 4 === 0 ? 0.2 : 1.0 + (i % 3) * 0.7;
      b.box(1.2, h, 0.5, Math.cos(a) * 2.0, 12.5 + h / 2, Math.sin(a) * 2.0, i % 2 ? stone : stoneD, { r: [0, -a, 0] });
    }
    b.box(1.5, 2.6, 0.5, 0, 1.4, 3.0, 0x1b1f27);                                              // Tür (dunkel)
    for (const [y, a] of [[5.2, 0.5], [9.0, 2.4], [8.4, -1.2]]) b.box(0.5, 1.1, 0.4, Math.cos(a) * 2.45, y, Math.sin(a) * 2.45, 0x181c24, { r: [0, -a + Math.PI / 2, 0] });   // Fensterschlitze
    b.box(0.9, 0.5, 4.5, 0, 0.1, 5.2, moss);                                                  // Moospolster vor der Tür
    for (let i = 0; i < 8; i++) { const a = i * 0.9 + 0.3, d = 4.8 + (i % 3) * 1.3; b.box(0.9 + (i % 3) * 0.4, 0.6 + (i % 2) * 0.5, 0.8, Math.cos(a) * d, 0.3, Math.sin(a) * d, i % 2 ? stone : stoneD, { r: [0.2, a, 0.1 * i] }); }   // Trümmer
    // Feuerkorb auf eisernem Dreibein
    for (const a of [0, 2.1, 4.2]) b.cyl(0.07, 0.07, 1.8, 5, Math.cos(a) * 0.7, 13.6, Math.sin(a) * 0.7, iron, { r: [Math.sin(a) * 0.35, 0, -Math.cos(a) * 0.35] });
    b.cyl(1.05, 0.55, 0.7, 8, 0, 14.5, 0, iron);
    b.sph(0.8, 0, 14.95, 0, 0xff7a24, { glow: true, s: [1, 0.55, 1] });                      // Glut im Korb
    const g = fromParts(b);
    const flameMat = track(new THREE.MeshBasicMaterial({ color: 0xffb04a, transparent: true, opacity: 0.92, depthWrite: false }));
    const flame = new THREE.Mesh(track(new THREE.ConeGeometry(0.75, 2.2, 7)), flameMat); flame.position.y = 16.1; g.add(flame);
    const core = new THREE.Mesh(track(new THREE.ConeGeometry(0.4, 1.4, 6)), track(new THREE.MeshBasicMaterial({ color: 0xfff0b0, transparent: true, opacity: 0.95, depthWrite: false })));
    core.position.y = 15.8; g.add(core);
    g.userData.flame = flame; g.userData.core = core; g.userData.lampY = 15.4; g.userData.height = 17;
    return g;
  }

  // ---- Geisterschiff: kleiner Dreimaster aus durchscheinenden Flächen, zerfetzte Segel, blasse Laternen, Geisterkapitän am Ruder.
  // Länge ≈ 22 m, Bug bei +x, Wasserlinie bei y = 0. userData: `hull` (Material, Opazität schwingt), `lamps`
  function ghostShip() {
    const g = new THREE.Group(), b = new Parts(), r = rng(77);
    const hullG = track(hullGeometry(22, 6.6, 3.2, 2.6, 0x7fa6c8, 0x6a8fb4));
    const hullMat = track(new THREE.MeshBasicMaterial({ vertexColors: true, transparent: true, opacity: 0.46, depthWrite: false, side: THREE.DoubleSide }));
    g.add(new THREE.Mesh(hullG, hullMat));
    const wood = 0x93b4d2, woodD = 0x6f93b6, sail = 0xcfe4f6;
    b.box(17.5, 0.16, 5.0, -0.5, 2.0, 0, woodD);                                              // Deck
    b.box(4.4, 1.8, 5.2, -8.4, 2.9, 0, wood); b.box(4.7, 0.2, 5.5, -8.4, 3.9, 0, woodD);       // Achterkastell
    b.box(3.0, 1.2, 4.2, 7.0, 2.6, 0, wood);                                                   // Back
    b.cyl(0.07, 0.12, 6.0, 5, 11.9, 4.2, 0, woodD, { r: [0, 0, -1.2] });                       // Bugspriet
    for (const [x, h, w, y0] of [[-4.2, 13.5, 3.5, 5.4], [0.8, 16.0, 4.2, 5.8], [6.0, 12.0, 3.0, 5.2]]) {
      b.cyl(0.14, 0.22, h, 6, x, 2 + h / 2, 0, woodD);                                         // Masten
      b.box(0.14, 0.14, w * 2, x, y0 + (h - 8) * 0.55, 0, woodD);                              // Rah (unten)
      b.box(0.12, 0.12, w * 1.5, x, y0 + (h - 8) * 0.55 + 4.4, 0, woodD);                      // Rah (oben)
      // zerfetzte Segel: Dreiecke mit ausgefranster Unterkante, leicht gewölbt
      for (const [ya, yb, hw] of [[y0 + (h - 8) * 0.55 - 0.3, y0 + (h - 8) * 0.55 - 4.2, w * 0.95], [y0 + (h - 8) * 0.55 + 4.2, y0 + (h - 8) * 0.55 + 0.6, w * 0.72]]) {
        const top = [], bot = [], n = 5;
        for (let k = 0; k <= n; k++) {
          const u = k / n, zz = -hw + 2 * hw * u, xx = x + 0.4 * Math.sin(Math.PI * u) + 0.2;
          top.push([xx, ya, zz]); bot.push([xx, yb + (k % 2 ? 0.7 : 0) + r() * 0.5, zz]);
        }
        for (let k = 0; k < n; k++) { b.tri([...top[k], ...bot[k], ...top[k + 1]], sail); b.tri([...top[k + 1], ...bot[k], ...bot[k + 1]], sail); }
      }
      if (x === 0.8) b.tri([x, 2 + h, 0, x - 3.4, 2 + h - 0.4, 0.1, x - 1.5, 2 + h - 1.6, 0], 0x1b2538);      // zerfetzte dunkle Flagge
    }
    // Geisterkapitän am Ruder: Mantel, Kopf, Dreispitz (nur Silhouette)
    b.cone(0.62, 1.9, 6, -9.4, 5.6, 0, 0x2a3650); b.sph(0.26, -9.4, 6.75, 0, 0xd3ecff); b.cone(0.5, 0.25, 3, -9.4, 7.0, 0, 0x1b2538, { s: [1.3, 1, 0.9] });
    b.box(0.1, 1.3, 0.1, -10.2, 4.7, 0, woodD);                                                // Ruderpinne
    const lamps = new THREE.Group();
    const gl = new Parts();
    for (const [x, y, z] of [[-10.5, 4.3, 1.9], [-10.5, 4.3, -1.9], [11.0, 2.9, 0], [0.8, 8.3, 0.2]]) gl.box(0.4, 0.55, 0.4, x, y, z, 0xcffff0, { glow: true });
    const shipMesh = fromParts(b, false);
    shipMesh.traverse((o) => { if (o.material === matLit) o.material = track(new THREE.MeshBasicMaterial({ vertexColors: true, transparent: true, opacity: 0.44, depthWrite: false, side: THREE.DoubleSide })); });
    g.add(shipMesh);
    const glowG = Parts.merge(gl.glow);
    const lampMat = track(new THREE.MeshBasicMaterial({ vertexColors: true, transparent: true, opacity: 0.85, depthWrite: false }));
    lamps.add(new THREE.Mesh(track(glowG), lampMat)); g.add(lamps);
    // Dunst am Wasserspiegel
    const mistGeo = track(new THREE.CircleGeometry(20, 16).rotateX(-Math.PI / 2));
    const mist = new THREE.Mesh(mistGeo, track(new THREE.MeshBasicMaterial({ color: 0xb8d8f2, transparent: true, opacity: 0.18, depthWrite: false, side: THREE.DoubleSide })));
    mist.position.y = 0.15; g.add(mist);
    g.userData = { hullMat, shipMats: [], lampMat, mist };
    shipMesh.traverse((o) => { if (o.isMesh && o.material !== matGlow) g.userData.shipMats.push(o.material); });
    return g;
  }

  // ---- Wegleuchte (Pfahl mit Laterne; Laterne unbeleuchtet warm, Pfahl dunkel) – ein Netz für alle Instanzen
  function lampGeometry() {
    const b = new Parts();
    b.cyl(0.05, 0.07, 2.3, 5, 0, 1.15, 0, 0x1d222c);
    b.box(0.34, 0.1, 0.34, 0, 2.34, 0, 0x1d222c);
    b.box(0.26, 0.34, 0.26, 0, 2.56, 0, 0xffd592);
    b.cone(0.26, 0.2, 4, 0, 2.84, 0, 0x1d222c, { r: [0, Math.PI / 4, 0] });
    return Parts.merge([...b.lit]);
  }

  // ---- Bäume und Farne (instanziert)
  function firGeometry(seed) {
    const r = rng(seed), b = new Parts(), H = 6.5 + r() * 3.5, dark = [0x1f4a45, 0x23524a, 0x1b4040], tip = 0x3d7a68;
    b.cyl(0.13, 0.28, H * 0.34, 5, 0, H * 0.17, 0, 0x3c3028);
    const n = 5;
    for (let i = 0; i < n; i++) {
      const t = i / n, rad = (1.9 - t * 1.4) * (0.85 + r() * 0.3), h = H * 0.3;
      b.cone(rad, h, 7, 0, H * 0.22 + t * H * 0.62, 0, i === n - 1 ? tip : dark[i % 3], { r: [0, r() * 3, 0] });
    }
    return Parts.merge(b.lit);
  }
  function birchGeometry(seed) {
    const r = rng(seed), b = new Parts(), H = 5.2 + r() * 2.4, crown = [0x6f9a82, 0x86ad8d, 0x5d8873];
    b.cyl(0.1, 0.2, H, 5, 0, H / 2, 0, 0xdfe5ee, { r: [(r() - 0.5) * 0.1, 0, (r() - 0.5) * 0.1] });
    for (let i = 0; i < 4; i++) b.cyl(0.03, 0.05, 0.4, 3, 0.06, 0.8 + i * 0.9, 0.0, 0x2c3340, { s: [3, 0.1, 1] });       // dunkle Rindenringe
    for (let i = 0; i < 4; i++) b.ico(1.0 + r() * 0.55, (r() - 0.5) * 1.5, H * (0.74 + 0.17 * r()), (r() - 0.5) * 1.5, crown[i % 3], { s: [1, 0.85, 1] });
    return Parts.merge(b.lit);
  }
  function fernGeometry(seed) {
    const r = rng(seed), b = new Parts(), cols = [0x3d7a60, 0x2f6652, 0x4d8a68];
    for (let i = 0; i < 7; i++) {
      const a = i * 0.9 + r(), tilt = 0.7 + r() * 0.5, len = 0.9 + r() * 0.5;
      b.cone(0.16, len, 4, Math.cos(a) * len * 0.3, len * 0.35, Math.sin(a) * len * 0.3, cols[i % 3], { r: [Math.sin(a) * tilt, 0, -Math.cos(a) * tilt], s: [1, 1, 0.45] });
    }
    return Parts.merge(b.lit);
  }

  // objects: [{type, x, y (Kurs), rot, scale}] der Typen fir | birch | fern; ground(x, z) in Weltkoordinaten
  function vegetation(objects, ground, density = 1, waterY = 0) {
    const out = new THREE.Group();
    const defs = { fir: [firGeometry(11), firGeometry(12), firGeometry(13)], birch: [birchGeometry(21), birchGeometry(22)], fern: [fernGeometry(31), fernGeometry(32)] };
    const m4 = new THREE.Matrix4(), q = new THREE.Quaternion(), e = new THREE.Euler(), p = new THREE.Vector3(), s = new THREE.Vector3(), col = new THREE.Color();
    for (const [type, geos] of Object.entries(defs)) {
      const list = objects.filter((o) => o.type === type).filter((_, i) => (i * 0.6180339887) % 1 < density);
      geos.forEach((geo, v) => {
        const mine = list.filter((_, i) => i % geos.length === v).map((o) => ({ o, g: ground(o.x, -o.y) })).filter((it) => it.g > waterY + 0.5);
        if (!mine.length) return;
        track(geo);
        const im = new THREE.InstancedMesh(geo, matLit, mine.length);
        mine.forEach(({ o, g }, i) => {
          q.setFromEuler(e.set(0, o.rot || 0, 0)); p.set(o.x, g - 0.1, -o.y); const k = o.scale || 1; s.set(k, k * (0.92 + ((i * 7) % 5) * 0.04), k);
          im.setMatrixAt(i, m4.compose(p, q, s));
          const shade = 0.8 + ((i * 7 + v * 3) % 10) * 0.03; col.setRGB(shade, shade, shade); im.setColorAt(i, col);
        });
        im.instanceMatrix.needsUpdate = true; im.castShadow = type !== 'fern' && !low; im.receiveShadow = true; im.computeBoundingSphere();
        out.add(im);
      });
    }
    return out;
  }

  return {
    make(type, opts = {}) {
      const o = type === 'chapel' ? chapel() : type === 'beacon' ? beacon() : type === 'ghost_ship' ? ghostShip() : new THREE.Group();
      o.userData.type = type;
      if (opts.scale && opts.scale !== 1) o.scale.multiplyScalar(opts.scale);
      return o;
    },
    lampGeometry: () => track(lampGeometry()),
    vegetation,
    dispose() { for (const d of disposables) d.dispose?.(); disposables.length = 0; },
  };
}
