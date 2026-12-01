// Lagunen-Atoll: Gelände (Ring aus Sandstrand und Palmen um eine türkise Lagune, Sandbänke, Flachstellen, Riffkante) und lebendige
// Kulisse (Holzstege auf Pfählen, springende Delfine, Spritzer).
// createLagoonProvider(model, course, branches, th) → Höhenfunktion wie `createIslandProvider` (terrain.js)
// createLagoonFeatures({ root, course, ground, net, quality, waterY }) → { update(dt, t, focus), dispose(), deck, dolphinCount }
// Reine Anzeige (kein Netz). Koordinaten: Kurs (x Ost, y Nord) → Welt (x, Höhe, z = −y). Dieselben Zahlen wie courses/lagoon_*.py.
import { THREE } from './engine.js';
import { fbm, clamp, smooth, mix } from './noise.js';
import { SEA_DEPTH } from './terrain.js';
import { buildDeck } from './deck.js';

const TAU = Math.PI * 2;

// stückweise lineares Profil: pts = [[u, h], …] aufsteigend in u; hinter dem letzten Punkt bleibt h
function profile(pts, u) {
  if (u <= pts[0][0]) return pts[0][1];
  for (let i = 1; i < pts.length; i++) {
    if (u <= pts[i][0]) { const [a, ha] = pts[i - 1], [b, hb] = pts[i]; return ha + (hb - ha) * (u - a) / (b - a); }
  }
  return pts[pts.length - 1][1];
}

// ------------------------------------------------------------------ Gelände
export function createLagoonProvider(model, course, branches, th) {
  const lg = course.scenery.lagoon, P = {}, waterY = model.waterY, SEA = waterY - SEA_DEPTH;
  for (const [k, hex] of Object.entries(th.terrain)) P[k] = new THREE.Color(hex);
  const tmp = new THREE.Color();
  const OUT = lg.out_half_m, IN = lg.in_half_m, floorY = waterY + lg.floor_m;
  const disp = (real) => (model.follow ? model.baseY : model.baseY + (real - model.pmin) * model.factor);
  const bars = [...lg.sandbars, ...lg.shoals].map((b) => ({
    ...b, c: Math.cos(b.rot), s: Math.sin(b.rot), level: b.walk ? disp(b.h_m) : waterY + b.h_m, reach: Math.max(b.rx, b.ry) * 1.7,
  }));
  const N = {};
  const outerPts = (ph) => [[0, ph - 0.2], [10, ph - 0.3], [OUT - 16, waterY + 0.55], [OUT - 4, waterY + 0.12], [OUT + 8, waterY - 0.6],
    [OUT + 45, waterY - 1.05], [OUT + 95, waterY - 2.8], [OUT + 175, SEA]];
  const innerPts = (ph) => [[0, ph - 0.2], [8, ph - 0.3], [IN - 12, waterY + 0.5], [IN - 3, waterY + 0.1], [IN + 12, waterY - 0.75],
    [IN + 60, waterY - 1.6], [IN + 135, floorY]];
  const provider = {
    waterY, sea: SEA, lagoon: lg, disp,
    eval(x, z, o) {
      const cx = x, cy = -z, n = model.nearest(cx, cy, N);
      let h, l = -999, ph = waterY, bq = 9;
      if (!n) h = SEA;
      else {
        l = n.l; ph = n.ph;
        h = l < 0 ? profile(outerPts(ph), -l) : profile(innerPts(ph), l);
        if (h > waterY + 0.3) h += (fbm(x * 0.06, z * 0.06) - 0.5) * 0.7 * smooth(0, 18, Math.abs(l));           // Dünenwellen
        else if (l > 0) {          // Lagunenboden: großflächig flacher (hell) und tiefer (dunkler türkis), dazu sanfte Wellen
          const fv = clamp(floorY + (fbm(x * 0.0045 + 11, z * 0.0045) - 0.42) * 3.4, waterY - 3.1, waterY - 0.75);
          h = mix(h, fv, smooth(IN + 40, IN + 210, l)) + (fbm(x * 0.03 + 7, z * 0.03) - 0.5) * 0.4 * smooth(IN + 20, IN + 80, l);
        }
        for (const b of bars) {
          const dx = cx - b.x, dy = cy - b.y;
          if (dx > b.reach || dx < -b.reach || dy > b.reach || dy < -b.reach) continue;
          const u = dx * b.c + dy * b.s, v = -dx * b.s + dy * b.c, q = Math.hypot(u / b.rx, v / b.ry);
          if (q >= 1.55) continue;
          if (b.walk && q < bq) bq = q;
          const t = smooth(1.55, 0.86, q);
          h = Math.max(h, mix(Math.min(h, b.level), b.level, t) + (b.walk && q < 0.86 ? (fbm(x * 0.08, z * 0.08) - 0.5) * 0.12 : 0));
        }
        if (branches && h > waterY - 0.4) {          // Sandbankwege: das Gelände schmiegt sich an die Wegehöhe
          const b = branches.nearest(cx, cy);
          if (b && b.d < 30) h = mix(h, b.h - 0.15, 1 - smooth(4, 30, b.d));
        }
        h = Math.max(h, SEA);
      }
      o.h = h; o.l = l; o.ph = ph; o.cape = 0; o.bar = bq;
    },
    color(o, x, z, out) {
      const cyv = o.h - waterY, l = o.l;
      if (cyv < 0) {
        if (l > 0 || l === -999) {         // Lagune (innen): heller Sand, flach türkis, tiefer blaugrün; Seegraswiesen
          const dep = clamp(-cyv / 2.3, 0, 1), n1 = fbm(x * 0.045 + 4, z * 0.045);
          out.copy(P.lagShallow).lerp(P.lagMid, smooth(0.0, 0.45, dep)).lerp(P.lagDeep, smooth(0.4, 1.0, dep));
          if (n1 > 0.58 && dep > 0.22) out.lerp(P.seagrass, 0.55 * smooth(0.58, 0.74, n1));
          if (cyv > -0.28) out.lerp(P.foam, 0.4);
        } else {                            // Riffflache und offenes Meer (außen)
          const dep = clamp(-cyv / 6.0, 0, 1);
          out.copy(P.reef).lerp(P.seaA, smooth(0.08, 0.4, dep)).lerp(P.seaB, smooth(0.4, 1.0, dep));
          if (cyv > -0.4) out.lerp(P.foam, 0.65);
        }
        return;
      }
      if (cyv < 0.45) { out.copy(P.wet); return; }
      const n1 = fbm(x * 0.05, z * 0.05), n2 = fbm(x * 0.13 + 5, z * 0.13);
      const inland = smooth(0.6, 2.0, cyv);                  // Strand → Dünengras
      out.copy(P.sand).lerp(P.sand2, n2);
      const grass = tmp.copy(P.grassA).lerp(P.grassB, n1).lerp(P.grassC, smooth(0.55, 0.8, n2) * 0.5);
      const g = o.bar < 1.3 ? 0.08 * smooth(0.62, 0.8, n1) : 0.1 + 0.5 * smooth(0.45, 0.8, n1);       // Sandbänke fast ganz Sand, Ring mit Dünengras
      out.lerp(grass, inland * g);
    },
  };
  return provider;
}

// ------------------------------------------------------------------ Delfine
function dolphinGeometry() {
  const parts = [];
  const add = (g, p, r, s, back) => { parts.push({ g, p, r, s, back }); };
  add(new THREE.SphereGeometry(1, 10, 8), [0, 0, 0], [0, 0, 0], [0.34, 0.37, 1.25], true);                   // Körper
  add(new THREE.ConeGeometry(0.1, 0.55, 6), [0, -0.03, 1.5], [Math.PI / 2, 0, 0], [1, 1, 1], false);          // Schnabel
  add(new THREE.ConeGeometry(0.17, 0.55, 4), [0, 0.5, -0.1], [-0.55, 0, 0], [0.55, 1, 1], true);              // Rückenflosse
  add(new THREE.ConeGeometry(0.13, 0.5, 4), [0.3, -0.18, 0.45], [0.2, 0, -1.2], [0.5, 1, 1], false);          // Brustflossen
  add(new THREE.ConeGeometry(0.13, 0.5, 4), [-0.3, -0.18, 0.45], [0.2, 0, 1.2], [0.5, 1, 1], false);
  add(new THREE.ConeGeometry(0.11, 0.55, 4), [0.28, 0.0, -1.62], [0, 0, -1.25], [0.4, 1, 1], true);           // Schwanzflosse
  add(new THREE.ConeGeometry(0.11, 0.55, 4), [-0.28, 0.0, -1.62], [0, 0, 1.25], [0.4, 1, 1], true);
  add(new THREE.ConeGeometry(0.13, 0.6, 5), [0, 0.0, -1.35], [-Math.PI / 2, 0, 0], [1, 1, 0.6], true);        // Schwanzstiel
  const pos = [], col = [];
  const cBack = new THREE.Color(0x56798f), cBelly = new THREE.Color(0xe3edf0), c = new THREE.Color();
  for (const { g, p, r, s, back } of parts) {
    const ng = g.toNonIndexed(), m = new THREE.Matrix4().compose(new THREE.Vector3(...p), new THREE.Quaternion().setFromEuler(new THREE.Euler(...r)), new THREE.Vector3(...s));
    ng.applyMatrix4(m);
    const a = ng.attributes.position;
    for (let i = 0; i < a.count; i++) {
      pos.push(a.getX(i), a.getY(i), a.getZ(i));
      c.copy(back ? cBack : cBelly).lerp(cBelly, back ? smooth(0.0, -0.22, a.getY(i)) : 0.0);
      col.push(c.r, c.g, c.b);
    }
    ng.dispose();
  }
  const out = new THREE.BufferGeometry();
  out.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
  out.setAttribute('color', new THREE.Float32BufferAttribute(col, 3));
  out.computeVertexNormals();
  return out;
}

// ------------------------------------------------------------------ Kulisse
export function createLagoonFeatures({ root, course, ground, net, quality, waterY = 0 }) {
  const lg = course.scenery.lagoon, low = quality === 'niedrig';
  const group = new THREE.Group(); root.add(group);
  const disposables = [];
  const keep = (o) => { disposables.push(o); return o; };

  // ---- Holzstege auf Pfählen über die Lagune (Kanten mit `deck`)
  const models = (lg.deck_edges || []).map((id) => net && net.edges.get(id)).filter(Boolean).map((e) => e.model);
  const deck = models.length ? buildDeck({ models, groundAt: ground, waterY, quality, width: 2.6, lanternEvery: 48 }) : null;
  if (deck) group.add(deck.group);

  // ---- Delfine: Gruppen schwimmen Kreise in der Lagune und springen im Takt (eine InstancedMesh, Matrizen je Bild)
  const scale = quality === 'hoch' ? 1.0 : 0.67;
  const swimmers = [];
  if (!low) {
    (lg.dolphins || []).forEach((pod, pi) => {
      const n = Math.max(1, Math.round(pod.n * scale));
      for (let k = 0; k < n; k++) swimmers.push({ x: pod.x, z: -pod.y, r: pod.r * (0.82 + 0.18 * k), ph: pod.phase + k * 0.9 + pi * 1.7, T: 6.2 + k * 1.6 + pi * 0.7, off: k * 2.3 + pi * 1.9, dir: pi % 2 ? -1 : 1 });
    });
  }
  let dolphins = null, rings = null;
  const dummy = new THREE.Object3D();
  const ringState = [];
  if (swimmers.length) {
    dolphins = new THREE.InstancedMesh(keep(dolphinGeometry()), keep(new THREE.MeshLambertMaterial({ vertexColors: true })), swimmers.length);
    dolphins.frustumCulled = false; dolphins.castShadow = false;
    group.add(dolphins);
    const ringMat = keep(new THREE.MeshBasicMaterial({ color: 0xf2ffff, transparent: true, opacity: 0.55, depthWrite: false, side: THREE.DoubleSide }));
    rings = new THREE.InstancedMesh(keep(new THREE.RingGeometry(0.72, 1, 20).rotateX(-Math.PI / 2)), ringMat, swimmers.length * 2);
    rings.frustumCulled = false; group.add(rings);
    for (let i = 0; i < swimmers.length * 2; i++) ringState.push({ age: 9, x: 0, z: 0 });
  }
  const SIZE = 1.55;                   // Delfine deutlich größer als echt, damit sie aus 80 m Abstand zu sehen sind
  const JUMP = 0.34, LEAP = 3.4;
  const lastF = swimmers.map(() => 0);
  function update(dt, t) {
    if (!dolphins) return;
    swimmers.forEach((s, i) => {
      const w = (4.6 / s.r) * s.dir, th = s.ph + t * w;
      const x = s.x + Math.cos(th) * s.r, z = s.z + Math.sin(th) * s.r;
      const f = ((t + s.off) / s.T) % 1;
      let y, pitch;
      if (f < JUMP) {
        const u = f / JUMP, arc = 4.6 * s.T * JUMP;
        y = waterY - 0.55 + LEAP * 4 * u * (1 - u) + 0.45;
        pitch = Math.atan2(LEAP * 4 * (1 - 2 * u), arc);
      } else {
        y = waterY - 0.3 + Math.sin(t * 2.6 + i) * 0.1;
        pitch = Math.sin(t * 1.7 + i * 2) * 0.08;
      }
      if ((lastF[i] > f && f < 0.1) || (lastF[i] < JUMP && f >= JUMP)) {      // Einsprung und Auftauchen: Spritzring
        const k = i * 2 + (f >= JUMP ? 1 : 0);
        Object.assign(ringState[k], { age: 0, x, z });
      }
      lastF[i] = f;
      const tx = -Math.sin(th) * s.dir, tz = Math.cos(th) * s.dir;
      dummy.position.set(x, y, z);
      dummy.rotation.set(-pitch, Math.atan2(tx, tz), 0, 'YXZ');
      dummy.scale.setScalar(SIZE);
      dummy.updateMatrix(); dolphins.setMatrixAt(i, dummy.matrix);
    });
    dolphins.instanceMatrix.needsUpdate = true;
    ringState.forEach((r, k) => {
      r.age += dt;
      const on = r.age < 1.5, sc = on ? 0.5 + r.age * 3.4 : 0;
      dummy.position.set(r.x, waterY + 0.07, r.z); dummy.rotation.set(0, 0, 0); dummy.scale.set(sc, 1, sc);
      dummy.updateMatrix(); rings.setMatrixAt(k, dummy.matrix);
    });
    rings.instanceMatrix.needsUpdate = true;
  }
  update(0, 0);
  return {
    update, deck, dolphinCount: swimmers.length,
    dispose() {
      deck?.dispose();
      root.remove(group);
      for (const d of disposables) d.dispose?.();
      disposables.length = 0;
    },
  };
}
