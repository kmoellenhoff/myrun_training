// H16a: Speedboot der Fähre zwischen den Inseln (Klaus-Archipel). Reine Anzeige ohne Netzzugriff.
// Das Boot liegt am Fähranleger der Insel; sobald die Figur auf die Überfahrtkante (ueberfahrt_ab/ueberfahrt_an) tritt, fährt es mit ihr:
// die Anzeigekante ist im Zeitraffer gezeichnet (Bildstrecke = 10 × gelaufene Strecke), das Boot rauscht mit Gischt über das Wasser.
// Brücke (`style: 'bridge'`) ist als zweiter Stil vorbereitet: statt des Boots ein Brückensteg im Nebel (nur im Test/Debug im Einsatz).
// createFerry({ root, net, ferry, waterY, quality }) → { follow(pos, dir, edgeId), isBoat(edgeId), update(dt, t), dispose(), debug() }
import { THREE } from './engine.js';

const DECK_DROP = -0.08;       // Bootsmitte liegt knapp über dem Fußpunkt der Figur (das Deck trägt die Figur)
const BOARD_AHEAD = 2.2;      // Bootsmitte liegt so weit vor der Figur (Figur steht am Heck)

export function createFerry({ root, net, ferry, waterY = 0, quality = 'mittel' }) {
  const outE = net.edges.get(ferry.edges.out), inE = net.edges.get(ferry.edges.in);
  const bridge = ferry.style === 'bridge';
  const geos = [], mats = [];
  const geo = (g) => { geos.push(g); return g; };
  const mat = (color, extra = {}) => { const m = new THREE.MeshLambertMaterial({ color, ...extra }); mats.push(m); return m; };
  const white = mat(0xf2efe6), red = mat(0xc4372c), wood = mat(0x8a6a45), dark = mat(0x2a2f36), glass = mat(0x7fb7cf, { transparent: true, opacity: 0.7 });

  const boat = new THREE.Group();
  if (bridge) {
    const planks = new THREE.Mesh(geo(new THREE.BoxGeometry(2.6, 0.25, 7)), wood); planks.position.set(0, -0.15, 0.6);
    boat.add(planks);
    for (const x of [-1.25, 1.25]) { const rail = new THREE.Mesh(geo(new THREE.BoxGeometry(0.12, 0.9, 7)), dark); rail.position.set(x, 0.3, 0.6); boat.add(rail); }
  } else {
    const hull = new THREE.Mesh(geo(new THREE.BoxGeometry(2.0, 0.8, 4.6)), white); hull.position.set(0, -0.55, -0.4);
    const stripe = new THREE.Mesh(geo(new THREE.BoxGeometry(2.04, 0.18, 4.62)), red); stripe.position.set(0, -0.42, -0.4);
    const bow = new THREE.Mesh(geo(new THREE.CylinderGeometry(0.02, 1.0, 2.4, 4, 1)), white);
    bow.rotation.set(Math.PI / 2, Math.PI / 4, 0); bow.scale.set(1, 1, 0.4); bow.position.set(0, -0.55, 3.1);
    const deck = new THREE.Mesh(geo(new THREE.BoxGeometry(1.8, 0.06, 4.2)), wood); deck.position.set(0, -0.12, -0.3);
    const screen = new THREE.Mesh(geo(new THREE.BoxGeometry(1.5, 0.7, 0.08)), glass); screen.position.set(0, 0.28, 1.3); screen.rotation.x = -0.35;
    const console_ = new THREE.Mesh(geo(new THREE.BoxGeometry(1.2, 0.5, 0.5)), dark); console_.position.set(0, 0.15, 1.1);
    const motor = new THREE.Mesh(geo(new THREE.BoxGeometry(0.5, 0.8, 0.45)), dark); motor.position.set(0, -0.35, -2.9);
    boat.add(hull, stripe, bow, deck, screen, console_, motor);
  }
  root.add(boat);

  // Gischt: Punktewolke am Bug/Heck, nur während der Fahrt
  const N = quality === 'niedrig' ? 14 : 44;
  const sprayPos = new Float32Array(N * 3), sprayVel = new Float32Array(N * 3), sprayLife = new Float32Array(N);
  const sprayGeo = geo(new THREE.BufferGeometry()); sprayGeo.setAttribute('position', new THREE.BufferAttribute(sprayPos, 3));
  const sprayMat = new THREE.PointsMaterial({ color: 0xffffff, size: 0.8, transparent: true, opacity: 0.8, depthWrite: false }); mats.push(sprayMat);
  const spray = new THREE.Points(sprayGeo, sprayMat); spray.frustumCulled = false; spray.visible = false;
  root.add(spray);
  for (let i = 0; i < N; i++) sprayPos[i * 3 + 1] = -999;
  let sprayAt = 0;

  // Liegeplatz: Bootsmitte vor dem Ende des Stegs (dort steht die Figur beim Einsteigen)
  const o = outE.model.at(0, {});
  const moor = { pos: new THREE.Vector3(o.x, o.h - DECK_DROP, -o.y), dir: new THREE.Vector3(o.tx, 0, -o.ty).normalize() };
  moor.pos.addScaledVector(moor.dir, BOARD_AHEAD);
  const sea = { x: moor.pos.x, z: moor.pos.z };
  let sailing = false, wasSailing = false, side = 'out', speedMs = 0, lastPos = null, time = 0;
  const pos = moor.pos.clone(), dir = moor.dir.clone();
  let yaw = Math.atan2(dir.x, dir.z);
  place(0);

  function place(dt) {
    const want = Math.atan2(dir.x, dir.z);
    let d = want - yaw; d = Math.atan2(Math.sin(d), Math.cos(d));
    yaw += d * (dt > 0 ? Math.min(1, dt * 5) : 1);                 // der Bug dreht weich (Einsteigen, Anlegen)
    boat.position.copy(pos);
    boat.position.y += Math.sin(time * 2.6) * 0.05;
    boat.rotation.set(Math.sin(time * 1.9) * 0.02, yaw, sailing ? -0.04 : Math.sin(time * 2.1) * 0.015, 'YXZ');
  }

  const isBoat = (id) => id === ferry.edges.out || id === ferry.edges.in;

  // jedes Bild: Figurposition und Laufrichtung (Welt) sowie die Kante unter der Figur
  function follow(figurePos, figureDir, edgeId) {
    sailing = isBoat(edgeId);
    if (sailing) {
      side = edgeId === ferry.edges.out ? 'out' : 'in';
      dir.copy(figureDir).setY(0).normalize();
      // Abfahrt: Figur am Heck (Boot vor ihr); Ankunft: Figur am Bug (Boot hinter ihr, so liegt es am Ende am Anleger)
      pos.copy(figurePos).addScaledVector(dir, side === 'out' ? BOARD_AHEAD : -1.8);
      pos.y = figurePos.y - DECK_DROP;
    } else {
      pos.copy(moor.pos);       // am Anleger festgemacht; der Bug dreht weich zur Seeseite (Abfahrt) zurück
      if (side === 'out' || !wasSailing) dir.copy(moor.dir);
    }
    wasSailing = sailing;
  }

  function emit(t) {
    const i = sprayAt++ % N;
    const back = dir.clone().multiplyScalar(-2.6);
    const sx = (Math.random() - 0.5) * 1.6;
    sprayPos[i * 3] = pos.x + back.x + dir.z * sx; sprayPos[i * 3 + 1] = waterY + 0.3; sprayPos[i * 3 + 2] = pos.z + back.z - dir.x * sx;
    sprayVel[i * 3] = -dir.x * 3 + (Math.random() - 0.5) * 3; sprayVel[i * 3 + 1] = 3 + Math.random() * 3; sprayVel[i * 3 + 2] = -dir.z * 3 + (Math.random() - 0.5) * 3;
    sprayLife[i] = 0.7 + Math.random() * 0.4;
  }

  let acc = 0;
  function update(dt, t) {
    time = t;
    place(dt);
    if (lastPos) speedMs = Math.hypot(pos.x - lastPos.x, pos.z - lastPos.z) / Math.max(dt, 1e-3); else lastPos = new THREE.Vector3();
    lastPos.copy(pos);
    spray.visible = sailing && !bridge;
    if (sailing && !bridge) {
      acc += dt * Math.min(60, 10 + speedMs * 2);
      while (acc >= 1) { acc -= 1; emit(t); }
    }
    for (let i = 0; i < N; i++) {
      if (sprayLife[i] <= 0) { sprayPos[i * 3 + 1] = -999; continue; }
      sprayLife[i] -= dt;
      sprayVel[i * 3 + 1] -= 9.5 * dt;
      sprayPos[i * 3] += sprayVel[i * 3] * dt; sprayPos[i * 3 + 1] += sprayVel[i * 3 + 1] * dt; sprayPos[i * 3 + 2] += sprayVel[i * 3 + 2] * dt;
    }
    if (spray.visible) sprayGeo.attributes.position.needsUpdate = true;
  }

  return {
    follow, isBoat, update, boat, get sailing() { return sailing; }, get side() { return side; }, sea, inEdge: inE,
    debug() { return { sailing, side, x: pos.x, y: pos.y, z: pos.z, speedMs, style: ferry.style }; },
    dispose() {
      root.remove(boat, spray);
      geos.forEach((g) => g.dispose()); mats.forEach((m) => m.dispose());
    },
  };
}
