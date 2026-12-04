// Radfahrerfigur (Low-Poly) für Eigenfigur, Mitfahrer (Bots) und Geist: Rad mit rotierenden Rädern, Fahrer mit
// Beinen, die per Zwei-Gelenk-Berechnung den Pedalen folgen. Reine Darstellung (kein Netz, kein Server).
// Die Schlagzahl kommt aus der Trittfrequenz (U/min); ohne Messwert (Mitfahrer, Geist) aus dem Tempo.
import { THREE } from './engine.js';
import { clamp } from './noise.js';

const WHEEL_R = 0.34, CRANK = 0.17, THIGH = 0.43, SHIN = 0.43;
const GHOST_TINT = new THREE.Color(0x9cc8ff);
const Z = new THREE.Vector3(0, 0, 1);

export const cadenceFromSpeed = (kmh) => clamp(kmh * 2.8, 0, 110);       // U/min, wenn keine Trittfrequenz vorliegt

// Zwei-Gelenk-Berechnung in der Seitenebene (z vorwärts, y nach oben): Knie liegt vor der Linie Hüfte–Fuß.
export function solveLeg(hipZ, hipY, footZ, footY, l1 = THIGH, l2 = SHIN) {
  let dz = footZ - hipZ, dy = footY - hipY;
  let d = Math.hypot(dz, dy);
  const max = l1 + l2 - 1e-3;
  if (d > max) { dz *= max / d; dy *= max / d; d = max; }
  if (d < 1e-3) d = 1e-3;
  const a = Math.acos(clamp((l1 * l1 + d * d - l2 * l2) / (2 * l1 * d), -1, 1));
  const base = Math.atan2(dy, dz);
  const k1 = [hipZ + l1 * Math.cos(base + a), hipY + l1 * Math.sin(base + a)];
  const k2 = [hipZ + l1 * Math.cos(base - a), hipY + l1 * Math.sin(base - a)];
  const knee = k1[0] >= k2[0] ? k1 : k2;
  return { kneeZ: knee[0], kneeY: knee[1], footZ: hipZ + dz, footY: hipY + dy };
}

export function createCyclistFigure(ghost = false, style = {}) {
  const group = new THREE.Group();
  const root = new THREE.Group();
  group.add(root);
  const castShadow = !ghost && style.shadow !== false;
  const lam = (c) => (ghost
    ? new THREE.MeshLambertMaterial({ color: new THREE.Color(c).lerp(GHOST_TINT, 0.65), flatShading: true, transparent: true, opacity: 0.35, depthWrite: false })
    : new THREE.MeshLambertMaterial({ color: c, flatShading: true }));
  const M = {
    frame: lam(0xd6342c), dark: lam(0x20242c), tire: lam(0x15171b), rim: lam(0xb9c3cf), skin: lam(0xe9b48b), shorts: lam(0x1b2740),
    shirt: lam(style.tint != null && !ghost ? style.tint : 0x2f9de6), helmet: lam(0xf2f2f2),
  };
  const geos = [];
  const unit = new THREE.BoxGeometry(1, 1, 1);
  geos.push(unit);
  const part = (mat, parent) => { const m = new THREE.Mesh(unit, mat); m.castShadow = castShadow; parent.add(m); return m; };
  // Balken zwischen zwei Punkten (Ebene y/z) mit Querschnitt t × t
  const place = (mesh, a, b, t) => {
    const dir = new THREE.Vector3(b[0] - a[0], b[1] - a[1], b[2] - a[2]);
    const len = Math.max(1e-4, dir.length());
    mesh.position.set((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, (a[2] + b[2]) / 2);
    mesh.quaternion.setFromUnitVectors(Z, dir.normalize());
    mesh.scale.set(t, t, len);
  };
  const bar = (mat, a, b, t, parent = root) => { const m = part(mat, parent); place(m, a, b, t); return m; };

  // ----- Rad -----
  const wheels = [];
  const wheelGeo = new THREE.TorusGeometry(WHEEL_R - 0.03, 0.03, 6, 18);
  geos.push(wheelGeo);
  for (const z of [-0.52, 0.52]) {
    const w = new THREE.Group();
    w.position.set(0, WHEEL_R, z);
    const tire = new THREE.Mesh(wheelGeo, M.tire);
    tire.rotation.y = Math.PI / 2;           // Achse entlang x
    tire.castShadow = castShadow;
    w.add(tire);
    for (let i = 0; i < 3; i++) {            // „Speichen“: sichtbar drehende Balken
      const sp = part(M.rim, w);
      sp.scale.set(0.012, (WHEEL_R - 0.04) * 2, 0.012);
      sp.rotation.x = (i * Math.PI) / 3;
    }
    root.add(w);
    wheels.push(w);
  }
  const bb = [0, 0.3, 0], seat = [0, 0.82, -0.14], head = [0, 0.84, 0.4], rear = [0, WHEEL_R, -0.52], front = [0, WHEEL_R, 0.52];
  bar(M.frame, bb, seat, 0.03);
  bar(M.frame, bb, head, 0.035);
  bar(M.frame, seat, head, 0.03);
  bar(M.frame, bb, rear, 0.025);
  bar(M.frame, seat, rear, 0.022);
  bar(M.dark, [0, 0.86, 0.42], front, 0.03);
  bar(M.dark, [-0.2, 0.93, 0.42], [0.2, 0.93, 0.42], 0.03);        // Lenker
  const saddle = part(M.dark, root);
  saddle.position.set(0, 0.87, -0.15);
  saddle.scale.set(0.14, 0.04, 0.26);

  // ----- Kurbeln und Pedale -----
  const cranks = [-1, 1].map((sx) => {
    const arm = new THREE.Group();
    arm.position.set(sx * 0.1, bb[1], 0);
    const a = part(M.dark, arm); a.position.y = -CRANK / 2; a.scale.set(0.025, CRANK, 0.025);
    const p = part(M.dark, arm); p.position.set(sx * 0.03, -CRANK, 0); p.scale.set(0.07, 0.025, 0.13);
    root.add(arm);
    return { arm, sx };
  });

  // ----- Fahrer -----
  const hipY = 0.93, hipZ = -0.14;
  const shoulder = [0, 1.22, 0.1];
  bar(M.shorts, [0, hipY, hipZ], [0, hipY + 0.03, hipZ + 0.05], 0.3);
  bar(M.shirt, [0, hipY + 0.05, hipZ + 0.03], shoulder, 0.28);
  const headMesh = new THREE.Mesh(new THREE.IcosahedronGeometry(0.115, 1), M.skin);
  geos.push(headMesh.geometry);
  headMesh.position.set(0, 1.34, 0.2);
  headMesh.castShadow = castShadow;
  root.add(headMesh);
  const helmet = new THREE.Mesh(new THREE.SphereGeometry(0.128, 8, 5, 0, Math.PI * 2, 0, Math.PI * 0.55), M.helmet);
  geos.push(helmet.geometry);
  helmet.position.set(0, 1.355, 0.185);
  helmet.castShadow = castShadow;
  root.add(helmet);
  for (const sx of [-1, 1]) {
    bar(M.shirt, [sx * 0.2, 1.2, 0.08], [sx * 0.19, 1.05, 0.26], 0.085);
    bar(M.skin, [sx * 0.19, 1.05, 0.26], [sx * 0.18, 0.93, 0.42], 0.07);
  }
  const legs = [-1, 1].map((sx) => ({
    sx,
    thigh: bar(M.shorts, [0, 0, 0], [0, 0, 0.1], 0.15),
    shin: bar(M.skin, [0, 0, 0], [0, 0, 0.1], 0.1),
  }));

  // Schatten am Boden (wie bei der Läuferfigur, nicht beim Geist)
  let disposeShadow = () => {};
  if (!ghost) {
    const sg = new THREE.CircleGeometry(0.75, 16);
    sg.rotateX(-Math.PI / 2);
    const sm = new THREE.MeshBasicMaterial({ color: 0x1a1020, transparent: true, opacity: 0.22, depthWrite: false, polygonOffset: true, polygonOffsetFactor: -4, polygonOffsetUnits: -4 });
    const s = new THREE.Mesh(sg, sm);
    s.position.y = 0.04;
    s.scale.set(0.7, 1, 1.5);
    group.add(s);
    disposeShadow = () => { sg.dispose(); sm.dispose(); };
  }

  let speedKmh = 0, cadence = 0, active = false, moving = 0, phase = 0;
  function pose() {
    for (const c of cranks) c.arm.rotation.x = phase + (c.sx > 0 ? 0 : Math.PI);
    for (const l of legs) {
      const c = cranks.find((k) => k.sx === l.sx);
      const ang = c.arm.rotation.x;
      const footZ = -CRANK * Math.sin(ang) + 0.02, footY = bb[1] - CRANK * Math.cos(ang) + 0.07;
      const r = solveLeg(hipZ, hipY, footZ, footY);
      const x = l.sx * 0.1;
      place(l.thigh, [x, hipY, hipZ], [x, r.kneeY, r.kneeZ], 0.15);
      place(l.shin, [x, r.kneeY, r.kneeZ], [x, r.footY, r.footZ], 0.1);
    }
  }
  pose();

  return {
    group,
    setSpeed(kmh, running, cadenceRpm = null) {
      active = !!running;
      speedKmh = active ? Math.max(0, kmh || 0) : 0;
      cadence = active ? (Number.isFinite(cadenceRpm) && cadenceRpm >= 0 ? cadenceRpm : cadenceFromSpeed(speedKmh)) : 0;
    },
    get moving() { return moving; },
    update(dt) {
      moving += ((speedKmh > 0.4 || cadence > 1 ? 1 : 0) - moving) * Math.min(1, dt * 6);
      phase += (cadence / 60) * Math.PI * 2 * dt;
      phase %= Math.PI * 2;
      const spin = (speedKmh / 3.6 / WHEEL_R) * dt;
      for (const w of wheels) w.rotation.x += spin;
      pose();
    },
    dispose() {
      for (const g of geos) g.dispose();
      for (const m of Object.values(M)) m.dispose();
      disposeShadow();
    },
  };
}
