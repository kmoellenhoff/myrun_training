// Nebelinsel: Gelände (sanft welliges Waldland mit Kuppen für Kapelle und Leuchtfeuer, Kiesstrand, dunkles Moos) und lebendige Nachtkulisse:
// Sterne, Wegleuchten (mit Lichtpfützen auf dem Weg), Glühwürmchen (instanziert, animiert, über die Qualität abschaltbar), Leuchtfeuer mit
// kreisendem Lichtstrahl und flackerndem Feuer, Geisterschiff in der Geisterbucht und flache Nebelbänke über dem Wasser.
// createNebelProvider(model, course, branches, th) → Höhenfunktion wie `createIslandProvider` (terrain.js)
// createNebelFeatures({ root, course, ground, net, model, quality, waterY, th, nprops, far }) → { update(dt, t, focus), dispose(), addBeacon(obj), counts() }
// Reine Anzeige (kein Netz). Koordinaten: Kurs (x Ost, y Nord) → Welt (x, Höhe, z = −y). Dieselben Zahlen wie courses/nebel_*.py.
import { THREE } from './engine.js';
import { fbm, clamp, smooth, mix, rng } from './noise.js';
import { SEA_DEPTH } from './terrain.js';

const TAU = Math.PI * 2;
const FOLLOW_HILL = 0.22;      // bei „Weg folgt Band“ sind die Kuppen flacher (die Wege folgen live der Bandsteigung)

// ------------------------------------------------------------------ Gelände
export function createNebelProvider(model, course, branches, th) {
  const nb = course.scenery.nebel, P = {}, waterY = model.waterY, SEA = waterY - SEA_DEPTH;
  for (const [k, hex] of Object.entries(th.terrain)) P[k] = new THREE.Color(hex);
  const disp = (real) => (model.follow ? model.baseY + real * model.factor * FOLLOW_HILL : model.baseY + (real - model.pmin) * model.factor);      // reale Höhe (m) → dargestellte Höhe
  const hills = nb.hills.map((h) => ({ ...h, inv: 1 / (2 * h.sig * h.sig) }));
  const N = {};
  const hillAt = (cx, cy) => { let m = 0; for (const hl of hills) m = Math.max(m, Math.exp(-((cx - hl.x) ** 2 + (cy - hl.y) ** 2) * hl.inv) * hl.h_m / 20); return m; };      // Kuppenanteil (0 … 1) für die Farbe
  const provider = {
    waterY, sea: SEA, nebel: nb, disp,
    eval(x, z, o) {
      const cx = x, cy = -z, n = model.nearest(cx, cy, N);
      let h, l = -999, ph = waterY, hill = 0;
      if (!n) h = SEA;
      else {
        l = n.l; ph = n.ph;
        if (l < 0) {           // seewärts: Kiesstrand, flach ins Wasser
          const tt = Math.max(0, -l - 2.2), k = Math.min(0.9, 0.17 + 0.02 * Math.max(ph - waterY - 4, 0));
          h = ph - 0.15 - tt * k + (fbm(x * 0.1, z * 0.1) - 0.5) * 0.6 * smooth(0, 10, tt);
        } else {
          const t = Math.max(0, l - 4);
          let real = nb.base_real_m + (fbm(x * 0.0042 + 3, z * 0.0042) - 0.5) * 5.5;                  // weite, sanfte Wellen
          for (const hl of hills) {
            const d2 = (cx - hl.x) ** 2 + (cy - hl.y) ** 2, e = Math.exp(-d2 * hl.inv);
            if (e > 0.003) { real += hl.h_m * e; hill = Math.max(hill, e * hl.h_m / 20); }
          }
          const target = disp(real) + (fbm(x * 0.055, z * 0.055) - 0.5) * 0.9 * smooth(0, 60, t) * (model.follow ? 0.3 : 1);
          h = mix(ph - 0.15, target, smooth(0, 110, t));
          if (l > 20 && n.d > 12) h = Math.max(h, waterY + 0.9 * smooth(20, 60, l));
        }
        if (l < 0 && n.d > 500) h = SEA;
        if (branches && l > 0) {          // Waldpfad und Feuerpfad: das Gelände schmiegt sich an die Wegehöhe, seitlich weicher Übergang
          const b = branches.nearest(cx, cy), bw = 46;
          if (b && b.d < bw) h = mix(h, b.h - 0.15, 1 - smooth(5, bw, b.d));
        }
        h = Math.max(h, SEA);
      }
      o.h = h; o.l = l; o.ph = ph; o.cape = 0; o.hill = hill;
    },
    color(o, x, z, out) {
      const cyv = o.h - waterY, l = o.l;
      if (cyv < 0) {
        out.copy(P.deepA).lerp(P.deepB, Math.pow(clamp(-cyv / 3.4, 0, 1), 0.75));
        if (cyv > -0.45) out.lerp(P.foam, 0.55);
        return;
      }
      if (cyv < 0.5) { out.copy(P.wet); return; }
      if (l < 0 && l > -999) { out.copy(P.sand).lerp(P.sand2, fbm(x * 0.12, z * 0.12)); return; }
      if ((l >= 0 && l < 3.6) || cyv < 1.0) { out.copy(P.sand2); return; }
      const n1 = fbm(x * 0.05, z * 0.05), n2 = fbm(x * 0.13 + 5, z * 0.13), hillV = hillAt(x, -z);
      out.copy(P.mossA).lerp(P.mossB, n1).lerp(P.mossC, smooth(0.55, 0.8, n2) * 0.55);
      out.lerp(P.litter, 0.45 * smooth(0.5, 0.75, fbm(x * 0.03 + 9, z * 0.03)));
      out.lerp(P.heather, 0.5 * smooth(0.62, 0.82, n2) * smooth(0.1, 0.5, hillV));
      if (hillV > 0.45 && n2 > 0.6) out.lerp(P.rock, 0.65 * smooth(0.6, 0.78, n2));
    },
  };
  return provider;
}

// ------------------------------------------------------------------ Hilfen
function radialTexture(stops) {
  const cv = document.createElement('canvas'); cv.width = cv.height = 64;
  const g = cv.getContext('2d'), gr = g.createRadialGradient(32, 32, 1, 32, 32, 31);
  for (const [at, c] of stops) gr.addColorStop(at, c);
  g.fillStyle = gr; g.fillRect(0, 0, 64, 64);
  const t = new THREE.CanvasTexture(cv); t.colorSpace = THREE.SRGBColorSpace;
  return t;
}

// Lichtstrahl: Kegel mit Spitze bei 0 entlang +x, Farbe läuft zum Ende auf Schwarz (additiv gemischt = ausblendend)
function beamGeometry(len, rad, seg = 18) {
  const pos = [], col = [], near = [1.0, 0.9, 0.62], far = [0, 0, 0];
  const ring = (k) => [len, Math.cos(k / seg * TAU) * rad, Math.sin(k / seg * TAU) * rad * 0.55];
  for (let k = 0; k < seg; k++) {
    pos.push(0, 0, 0, ...ring(k), ...ring(k + 1));
    col.push(...near, ...far, ...far);
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
  g.setAttribute('color', new THREE.Float32BufferAttribute(col, 3));
  return g;
}

// ------------------------------------------------------------------ Kulisse
export function createNebelFeatures({ root, course, ground, net, model, quality, waterY = 0, th, nprops, far = 780, anchors = null }) {
  const nb = course.scenery.nebel, low = quality === 'niedrig', hi = quality === 'hoch', follow = !!model.follow;
  const rand = rng(((course.scenery.seed | 0) || 1) + 19);
  const group = new THREE.Group(); root.add(group);
  const disposables = [];
  const keep = (o) => { disposables.push(o); return o; };
  const glowTex = keep(radialTexture([[0, 'rgba(255,255,255,1)'], [0.35, 'rgba(255,255,255,0.45)'], [1, 'rgba(255,255,255,0)']]));
  const mistTex = keep(radialTexture([[0, 'rgba(255,255,255,0.8)'], [0.55, 'rgba(255,255,255,0.3)'], [1, 'rgba(255,255,255,0)']]));
  const tmp = {};
  const dummy = new THREE.Object3D();
  const counts = { stars: 0, lamps: 0, fireflies: 0, fireflyAnchors: 0, mist: 0 };

  // ---- Sterne (folgen der Figur wie der Himmel)
  let stars = null;
  if (!low) {
    const n = hi ? 700 : 420, pos = new Float32Array(n * 3), r0 = far * 0.78;
    for (let i = 0; i < n; i++) {
      const a = rand() * TAU, u = 0.1 + 0.9 * Math.pow(rand(), 0.8), s = Math.sqrt(1 - u * u);
      pos.set([Math.cos(a) * s * r0, u * r0, Math.sin(a) * s * r0], i * 3);
    }
    const g = keep(new THREE.BufferGeometry()); g.setAttribute('position', new THREE.BufferAttribute(pos, 3));
    stars = new THREE.Points(g, keep(new THREE.PointsMaterial({ color: 0xe3ecff, size: 2.1, sizeAttenuation: false, transparent: true, opacity: 0.85, depthWrite: false, fog: false })));
    stars.renderOrder = -9; stars.frustumCulled = false; group.add(stars);
    counts.stars = n;
  }

  // ---- Wegleuchten: alle `lamp_every_m` Meter an allen Wegen (abwechselnd links und rechts), Laterne, Lichthof, Lichtpfütze auf dem Weg
  const lampsXZ = [];
  for (const e of net.edges.values()) {
    if (e.data.ferry || e.data.display_only) continue;
    const m = e.model, len = e.len, step = nb.lamp_every_m || 64;
    for (let off = 22, k = 0; off < len - 14; off += step, k++) {
      const p = m.at(off, tmp), side = k % 2 ? 1 : -1, lx = p.x - p.ty * side * 2.9, ly = p.y + p.tx * side * 2.9;
      const g = ground(lx, -ly);
      if (g < waterY + 0.35) continue;
      lampsXZ.push({ x: lx, z: -ly, px: p.x - p.ty * side * 0.9, pz: -(p.y + p.tx * side * 0.9), y: g });
    }
  }
  counts.lamps = lampsXZ.length;
  let lampMesh = null, haloPts = null, poolMesh = null;
  const lampY = new Float32Array(lampsXZ.length);
  if (lampsXZ.length) {
    lampMesh = new THREE.InstancedMesh(nprops.lampGeometry(), keep(new THREE.MeshBasicMaterial({ vertexColors: true })), lampsXZ.length);
    const halo = new Float32Array(lampsXZ.length * 3);
    poolMesh = new THREE.InstancedMesh(keep(new THREE.PlaneGeometry(1, 1).rotateX(-Math.PI / 2)),
      keep(new THREE.MeshBasicMaterial({ map: glowTex, color: new THREE.Color(0xffc27a).multiplyScalar(2.2), transparent: true, opacity: 0.55, blending: THREE.AdditiveBlending, depthWrite: false, polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -2 })), lampsXZ.length);
    const place = () => {
      lampsXZ.forEach((p, i) => {
        lampY[i] = p.y;
        dummy.position.set(p.x, p.y - 0.1, p.z); dummy.rotation.set(0, i * 1.7, 0); dummy.scale.setScalar(1); dummy.updateMatrix(); lampMesh.setMatrixAt(i, dummy.matrix);
        halo.set([p.x, p.y + 2.56, p.z], i * 3);
        dummy.position.set(p.px, p.y + 0.13, p.pz); dummy.scale.setScalar(low ? 9 : 12.5); dummy.updateMatrix(); poolMesh.setMatrixAt(i, dummy.matrix);
      });
      lampMesh.instanceMatrix.needsUpdate = true; poolMesh.instanceMatrix.needsUpdate = true;
    };
    place();
    lampMesh.frustumCulled = false; poolMesh.frustumCulled = false; poolMesh.renderOrder = 3;
    const hg = keep(new THREE.BufferGeometry()); hg.setAttribute('position', new THREE.BufferAttribute(halo, 3));
    haloPts = new THREE.Points(hg, keep(new THREE.PointsMaterial({ map: glowTex, color: new THREE.Color(0xffd08a).multiplyScalar(2.2), size: 6.5, sizeAttenuation: true, transparent: true, opacity: 0.9, blending: THREE.AdditiveBlending, depthWrite: false })));
    haloPts.frustumCulled = false;
    group.add(lampMesh, poolMesh, haloPts);
    if (anchors) {
      const pos = hg.attributes.position;
      const flush = () => { lampMesh.instanceMatrix.needsUpdate = true; poolMesh.instanceMatrix.needsUpdate = true; pos.needsUpdate = true; };
      lampsXZ.forEach((p, i) => anchors.add({ x: p.x, z: p.z, flush, apply: () => {
        const y = ground(p.x, p.z); if (Math.abs(p.y - y) < 1e-5) return false;
        p.y = y; lampY[i] = y;
        dummy.position.set(p.x, y - 0.1, p.z); dummy.rotation.set(0, i * 1.7, 0); dummy.scale.setScalar(1); dummy.updateMatrix(); lampMesh.setMatrixAt(i, dummy.matrix);
        dummy.position.set(p.px, y + 0.13, p.pz); dummy.scale.setScalar(low ? 9 : 12.5); dummy.updateMatrix(); poolMesh.setMatrixAt(i, dummy.matrix);
        pos.setY(i, y + 2.56); return true;
      } }));
    }
  }

  // ---- Glühwürmchen: Schwärme an Ankerpunkten (Waldpfad, Küste, Lichtung, Kapelle, Feuerpfad), nur die nahen werden gezeichnet (eine InstancedMesh)
  const A = { x: [], z: [], ph: [], hov: [] };
  const anchor = (x, z, hov) => { A.x.push(x); A.z.push(z); A.ph.push(rand() * TAU); A.hov.push(hov); };
  const edgeAnchors = (id, every, lat0, lat1, perStep) => {
    const e = net.edges.get(id); if (!e) return;
    for (let off = 6; off < e.len - 6; off += every) {
      const p = e.model.at(off, tmp);
      for (let k = 0; k < perStep; k++) {
        const s = (rand() < 0.5 ? -1 : 1) * (lat0 + rand() * (lat1 - lat0));
        anchor(p.x - p.ty * s, -(p.y + p.tx * s), 0.5 + rand() * 2.4);
      }
    }
  };
  if (!low) {
    for (const id of nb.forest_edges || []) edgeAnchors(id, 6, 3, 34, 2);
    for (const id of ['feuer_a', 'feuer_b']) edgeAnchors(id, 16, 4, 22, 1);
    for (const e of net.data.default_route) edgeAnchors(e, 34, 5, 24, 1);
    const around = (c, rad, n) => { for (let i = 0; i < n; i++) { const a = rand() * TAU, d = Math.sqrt(rand()) * rad; anchor(c.x + Math.cos(a) * d, -(c.y + Math.sin(a) * d), 0.4 + rand() * 2.6); } };
    if (nb.clearing) around(nb.clearing, 34, hi ? 90 : 60);
    if (nb.chapel) around(nb.chapel, 28, 40);
  }
  counts.fireflyAnchors = A.x.length;
  const FMAX = low ? 0 : hi ? 280 : 170, FR = hi ? 175 : 135;
  const FA = A.x.length, gy = new Float32Array(FA), gt = new Float32Array(FA);
  for (let i = 0; i < FA; i++) gy[i] = Math.max(ground(A.x[i], A.z[i]), waterY + 0.3);
  let flies = null, flyHalo = null, flyHaloPos = null, flyHaloCol = null;
  const fcol = new THREE.Color();
  if (FMAX > 0 && FA > 0) {
    flies = new THREE.InstancedMesh(keep(new THREE.IcosahedronGeometry(0.1, 0)), keep(new THREE.MeshBasicMaterial({ color: 0xffffff, fog: true })), FMAX);
    flies.setColorAt(0, fcol.set(0xffffff)); flies.frustumCulled = false; flies.count = 0;
    flyHaloPos = new Float32Array(FMAX * 3); flyHaloCol = new Float32Array(FMAX * 3);
    const fg = keep(new THREE.BufferGeometry());
    fg.setAttribute('position', new THREE.BufferAttribute(flyHaloPos, 3)); fg.setAttribute('color', new THREE.BufferAttribute(flyHaloCol, 3));
    flyHalo = new THREE.Points(fg, keep(new THREE.PointsMaterial({ map: glowTex, vertexColors: true, color: new THREE.Color(3.2, 3.2, 3.2), size: 1.9, sizeAttenuation: true, transparent: true, blending: THREE.AdditiveBlending, depthWrite: false })));
    flyHalo.frustumCulled = false;
    group.add(flies, flyHalo);
  }
  const FLY_A = new THREE.Color(0xd8ff7a), FLY_B = new THREE.Color(0xfff0a0);
  function updateFlies(t, focus) {
    if (!flies) return;
    const R2 = FR * FR;
    let used = 0;
    for (let i = 0; i < FA && used < FMAX; i++) {
      const dx = A.x[i] - focus.x, dz = A.z[i] - focus.z, d2 = dx * dx + dz * dz;
      if (d2 > R2) continue;
      const ph = A.ph[i], k = 1 + (i % 5) * 0.3;
      if (follow && t - gt[i] > 2.2) { gy[i] = Math.max(ground(A.x[i], A.z[i]), waterY + 0.3); gt[i] = t; }
      const wx = A.x[i] + Math.sin(t * 0.45 * k + ph) * 2.6 + Math.sin(t * 1.3 + ph * 2.1) * 0.5, wz = A.z[i] + Math.cos(t * 0.38 * k + ph * 1.3) * 2.6 + Math.cos(t * 1.1 + ph) * 0.5;
      const wy = gy[i] + A.hov[i] + Math.sin(t * 0.8 * k + ph * 3) * 0.45;
      const blink = Math.pow(0.5 + 0.5 * Math.sin(t * (1.1 + (i % 7) * 0.22) + ph * 4), 2.2), fade = 1 - smooth(FR * 0.65, FR, Math.sqrt(d2));
      const b = (0.18 + 0.82 * blink) * fade;
      dummy.position.set(wx, wy, wz); dummy.rotation.set(0, 0, 0); dummy.scale.setScalar(0.4 + 0.9 * blink); dummy.updateMatrix();
      flies.setMatrixAt(used, dummy.matrix);
      fcol.copy(i % 3 ? FLY_A : FLY_B).multiplyScalar(0.35 + 0.65 * b); flies.setColorAt(used, fcol);
      flyHaloPos[used * 3] = wx; flyHaloPos[used * 3 + 1] = wy; flyHaloPos[used * 3 + 2] = wz;
      fcol.copy(i % 3 ? FLY_A : FLY_B).multiplyScalar(0.55 * b); flyHaloCol[used * 3] = fcol.r; flyHaloCol[used * 3 + 1] = fcol.g; flyHaloCol[used * 3 + 2] = fcol.b;
      used++;
    }
    flies.count = used; counts.fireflies = used;
    flies.instanceMatrix.needsUpdate = true; if (flies.instanceColor) flies.instanceColor.needsUpdate = true;
    flyHalo.geometry.setDrawRange(0, used); flyHalo.geometry.attributes.position.needsUpdate = true; flyHalo.geometry.attributes.color.needsUpdate = true;
  }

  // ---- Leuchtfeuer: Flackern der Flamme, zwei kreisende Lichtstrahlen, Lichthof (das Modell stellt scenery.js hin und meldet es mit addBeacon)
  let beacon = null;
  function addBeacon(obj) {
    const lamp = obj.position.clone(); lamp.y += (obj.userData.lampY || 15) * obj.scale.y;
    const bg = new THREE.Group(); bg.position.copy(lamp);
    const sprite = new THREE.Sprite(keep(new THREE.SpriteMaterial({ map: glowTex, color: new THREE.Color(0xffb860).multiplyScalar(2.6), transparent: true, opacity: 0.9, blending: THREE.AdditiveBlending, depthWrite: false })));
    sprite.scale.set(24, 24, 1); bg.add(sprite);
    let beams = null;
    if (!low) {
      beams = new THREE.Group();
      const geo = keep(beamGeometry(hi ? 520 : 380, 34)), mat = keep(new THREE.MeshBasicMaterial({ vertexColors: true, transparent: true, opacity: hi ? 0.16 : 0.13, blending: THREE.AdditiveBlending, depthWrite: false, side: THREE.DoubleSide, fog: false }));
      const a = new THREE.Mesh(geo, mat), b = new THREE.Mesh(geo, mat); b.rotation.y = Math.PI;
      a.frustumCulled = b.frustumCulled = false; beams.add(a, b); bg.add(beams);
    }
    group.add(bg);
    beacon = { obj, bg, sprite, beams, flame: obj.userData.flame, core: obj.userData.core };
  }

  // ---- Geisterschiff in der Geisterbucht: zieht langsam seine Bahn, schaukelt, flackert (durchscheinend)
  let ship = null;
  if (nb.ghost && !low) {
    ship = nprops.make('ghost_ship', { scale: 1.3 });
    const base = { x: nb.ghost.x, z: -nb.ghost.y };
    ship.position.set(base.x, waterY, base.z); group.add(ship);
    ship.userData.base = base;
    counts.ghost = 1;
  }
  const SHIP_A = 34, SHIP_B = 15, SHIP_W = 0.017;
  function updateShip(t, focus) {
    if (!ship) return;
    const b = ship.userData.base, d = Math.hypot(focus.x - b.x, focus.z - b.z);
    ship.visible = d < 800;
    if (!ship.visible) return;
    const px = Math.cos(t * SHIP_W) * SHIP_A, pz = Math.sin(t * SHIP_W) * SHIP_B, vx = -Math.sin(t * SHIP_W) * SHIP_A, vz = Math.cos(t * SHIP_W) * SHIP_B;
    ship.position.set(b.x + px, waterY + Math.sin(t * 0.55) * 0.3, b.z + pz);
    ship.rotation.set(Math.sin(t * 0.31 + 1) * 0.02, Math.atan2(-vz, vx), Math.sin(t * 0.43) * 0.035, 'YXZ');
    const u = ship.userData, pulse = 0.6 + 0.1 * Math.sin(t * 0.6) + 0.06 * Math.sin(t * 2.3);
    u.hullMat.opacity = pulse; for (const m of u.shipMats) m.opacity = pulse - 0.02;
    u.lampMat.opacity = 0.65 + 0.3 * Math.sin(t * 3.1) * Math.sin(t * 1.3);
  }

  // ---- flache Nebelbänke seewärts der Küste (weiche Sprites, wandern langsam)
  const puffs = [];
  let mist = null;
  {
    const n = low ? 10 : hi ? 44 : 28;
    mist = new THREE.Group(); group.add(mist);
    const mat = keep(new THREE.SpriteMaterial({ map: mistTex, color: 0xb9cdee, transparent: true, opacity: 0.2, depthWrite: false, fog: false }));
    for (let i = 0; i < n; i++) {
      const p = model.at(rand() * model.length, tmp), lat = 30 + rand() * 170;      // seewärts der Küste
      const sx = p.x + p.ty * model.landSign * lat, sy = p.y - p.tx * model.landSign * lat;
      const sp = new THREE.Sprite(mat), w = 70 + rand() * 90;
      sp.scale.set(w, w * (0.22 + rand() * 0.14), 1);
      sp.position.set(sx, waterY + 2.0 + rand() * 3.2, -sy);
      sp.userData = { base: sp.position.clone(), k: rand() * TAU, sp: 0.03 + rand() * 0.05 };
      mist.add(sp); puffs.push(sp);
    }
    counts.mist = n;
  }

  function update(dt, t, focus) {
    if (stars) stars.position.copy(focus);
    updateFlies(t, focus);
    updateShip(t, focus);
    for (const sp of puffs) { const u = sp.userData; sp.position.set(u.base.x + Math.sin(t * u.sp + u.k) * 14, u.base.y + Math.sin(t * 0.3 + u.k) * 0.4, u.base.z + Math.cos(t * u.sp * 0.8 + u.k) * 9); }
    if (beacon) {
      beacon.bg.position.y = beacon.obj.position.y + (beacon.obj.userData.lampY || 15) * beacon.obj.scale.y;
      const f = 0.82 + 0.18 * Math.sin(t * 11) * Math.sin(t * 7.3) + 0.08 * Math.sin(t * 23);
      if (beacon.flame) { beacon.flame.scale.set(0.9 + 0.2 * f, 0.8 + 0.5 * f, 0.9 + 0.2 * f); beacon.flame.rotation.y = t * 1.3; }
      if (beacon.core) beacon.core.scale.set(1, 0.8 + 0.4 * f, 1);
      beacon.sprite.material.opacity = 0.6 + 0.35 * f; beacon.sprite.scale.setScalar(20 + 6 * f);
      if (beacon.beams) beacon.beams.rotation.y = t * 0.4;
    }
  }
  update(0, 0, new THREE.Vector3(0, 0, 0));
  return {
    update, addBeacon, counts: () => ({ ...counts }), group,
    dispose() {
      root.remove(group);
      group.traverse((o) => { o.geometry?.dispose?.(); });
      for (const d of disposables) d.dispose?.();
      disposables.length = 0;
    },
  };
}
