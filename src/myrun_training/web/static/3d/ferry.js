// H16a: Speedboot der Fähre zwischen den Inseln (Klaus-Archipel). Reine Anzeige ohne Netzzugriff.
// Das Boot liegt am Fähranleger der Insel; sobald die Figur auf die Überfahrtkante (ueberfahrt_ab/ueberfahrt_an) tritt, fährt es mit ihr:
// die Anzeigekante ist im Zeitraffer gezeichnet (Bildstrecke = 10 × gelaufene Strecke), das Boot rauscht mit Gischt über das Wasser.
// Brücke (`style: 'bridge'`, Lagunen-Atoll): statt des Boots eine lange Holzbrücke auf Pfählen über das offene Wasser (deck.js), die im
// Zeitraffer überquert wird; an ihrem Ende liegen Nebelbänke (die Überblendung in scene3d.js blendet dort aus, drüben läuft die Figur
// von der anderen Brücke wieder herunter). Die Figur läuft auf der Brücke weiter (kein Einsteigen).
// Nebelboot (`style: 'lantern'`, Nebelinsel): ein dunkles Ruderboot mit Laterne am Bug statt des Speedboots; kein Außenbordmotor, keine Gischt, das Boot gleitet
// leise durch den Nebel (die Laterne flackert, ein weicher Lichthof begleitet es). Sonst wie das Speedboot: im Zeitraffer über die Anzeigekante.
// createFerry({ root, net, ferry, waterY, quality, ground }) → { follow(pos, dir, edgeId), isBoat(edgeId), update(dt, t), dispose(), debug() }
import { THREE } from './engine.js';
import { buildDeck } from './deck.js';
import { ferryPhase } from './ferrycam.js';

const DECK_DROP = -0.08;       // Bootsmitte liegt knapp über dem Fußpunkt der Figur (das Deck trägt die Figur)
const BOARD_AHEAD = 2.2;      // Bootsmitte liegt so weit vor der Figur (Figur steht am Heck)
const SEA_FEET = 0.62;        // C2: Höhe der Füße an Bord über dem Wasser (Freibord): das Boot liegt auf dem Meer, nicht auf Stegniveau
const LOWER_M = 5;            // C2: auf den ersten Metern der Überfahrt senkt sich das Boot samt Figur vom Steg aufs Wasser (bei der Ankunft umgekehrt)

export function createFerry({ root, net, ferry, waterY = 0, quality = 'mittel', ground = null }) {
  const outE = net.edges.get(ferry.edges.out), inE = net.edges.get(ferry.edges.in);
  const bridge = ferry.style === 'bridge', lantern = ferry.style === 'lantern';
  const geos = [], mats = [];
  const geo = (g) => { geos.push(g); return g; };
  const mat = (color, extra = {}) => { const m = new THREE.MeshLambertMaterial({ color, ...extra }); mats.push(m); return m; };
  const white = mat(0xf2efe6), red = mat(0xc4372c), wood = mat(0x8a6a45), dark = mat(0x2a2f36), glass = mat(0x7fb7cf, { transparent: true, opacity: 0.7 });

  const boat = new THREE.Group();
  let lanternHalo = null;
  if (bridge) {
    boat.visible = false;          // keine Bootsform: die Brücke steht fest (siehe unten)
  } else if (lantern) {
    const woodB = mat(0x40332a), woodL = mat(0x6b5440), iron = mat(0x1d222c);
    const glowM = new THREE.MeshBasicMaterial({ color: new THREE.Color(0xffd592).multiplyScalar(2.6) }); mats.push(glowM);
    const hull = new THREE.Mesh(geo(new THREE.BoxGeometry(1.5, 0.55, 3.8)), woodB); hull.position.set(0, -0.5, -0.3);
    const bow = new THREE.Mesh(geo(new THREE.CylinderGeometry(0.02, 0.75, 1.7, 4, 1)), woodB);
    bow.rotation.set(Math.PI / 2, Math.PI / 4, 0); bow.scale.set(1, 1, 0.45); bow.position.set(0, -0.5, 2.45);
    const stern = new THREE.Mesh(geo(new THREE.BoxGeometry(1.3, 0.8, 0.22)), woodL); stern.position.set(0, -0.25, -2.25);
    boat.add(hull, bow, stern);
    for (const sx of [-1, 1]) {
      const rail = new THREE.Mesh(geo(new THREE.BoxGeometry(0.08, 0.14, 3.7)), woodL); rail.position.set(sx * 0.76, -0.17, -0.3);
      const oar = new THREE.Mesh(geo(new THREE.CylinderGeometry(0.03, 0.04, 2.3, 5)), woodL); oar.rotation.set(0.15, 0, Math.PI / 2 - sx * 0.35); oar.position.set(sx * 1.35, -0.25, -0.2);
      boat.add(rail, oar);
    }
    for (const z of [-1.3, 0.4]) { const th_ = new THREE.Mesh(geo(new THREE.BoxGeometry(1.4, 0.07, 0.28)), woodL); th_.position.set(0, -0.2, z); boat.add(th_); }
    const pole = new THREE.Mesh(geo(new THREE.CylinderGeometry(0.035, 0.04, 2.1, 5)), iron); pole.position.set(0, 0.55, 2.0);
    const arm = new THREE.Mesh(geo(new THREE.BoxGeometry(0.05, 0.05, 0.5)), iron); arm.position.set(0, 1.55, 1.78);
    const lamp = new THREE.Mesh(geo(new THREE.BoxGeometry(0.3, 0.4, 0.3)), glowM); lamp.position.set(0, 1.3, 1.55);
    const cap = new THREE.Mesh(geo(new THREE.ConeGeometry(0.26, 0.2, 4)), iron); cap.position.set(0, 1.6, 1.55); cap.rotation.y = Math.PI / 4;
    boat.add(pole, arm, lamp, cap);
    const cv = document.createElement('canvas'); cv.width = cv.height = 64;
    const cg = cv.getContext('2d'), grad = cg.createRadialGradient(32, 32, 1, 32, 32, 31);
    grad.addColorStop(0, 'rgba(255,255,255,1)'); grad.addColorStop(0.4, 'rgba(255,255,255,0.4)'); grad.addColorStop(1, 'rgba(255,255,255,0)');
    cg.fillStyle = grad; cg.fillRect(0, 0, 64, 64);
    const ht = new THREE.CanvasTexture(cv); ht.colorSpace = THREE.SRGBColorSpace; mats.push(ht);
    const hm = new THREE.SpriteMaterial({ map: ht, color: new THREE.Color(0xffc070).multiplyScalar(2.2), transparent: true, opacity: 0.85, blending: THREE.AdditiveBlending, depthWrite: false }); mats.push(hm);
    lanternHalo = new THREE.Sprite(hm); lanternHalo.scale.set(5.5, 5.5, 1); lanternHalo.position.set(0, 1.3, 1.55); boat.add(lanternHalo);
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

  // Brücke: feste Laufbahn auf Pfählen entlang der Anzeigekanten (Abfahrt und Ankunft) plus Nebelbänke an den Enden
  let deckFx = null, mist = null;
  if (bridge) {
    deckFx = buildDeck({ models: [outE.model, inE.model], groundAt: ground || (() => waterY - 4), waterY, quality, width: 3.2, sea: true, lanternEvery: 36 });
    root.add(deckFx.group);
    mist = new THREE.Group(); root.add(mist);
    // Nebelbänke: weiche Sprites mit Radialverlauf (kein harter Rand)
    const cv = document.createElement('canvas'); cv.width = cv.height = 64;
    const cg = cv.getContext('2d'), grad = cg.createRadialGradient(32, 32, 2, 32, 32, 31);
    grad.addColorStop(0, 'rgba(246,252,255,0.85)'); grad.addColorStop(0.55, 'rgba(240,250,255,0.35)'); grad.addColorStop(1, 'rgba(240,250,255,0)');
    cg.fillStyle = grad; cg.fillRect(0, 0, 64, 64);
    const mt = new THREE.CanvasTexture(cv); mt.colorSpace = THREE.SRGBColorSpace;
    const mm = new THREE.SpriteMaterial({ map: mt, transparent: true, opacity: 0.8, depthWrite: false, fog: false }); mats.push(mm); mats.push(mt);
    const puffs = quality === 'niedrig' ? 5 : 12;
    for (const [m, at] of [[outE.model, 0.8], [inE.model, 0.1]]) {
      const i = Math.min(m.count - 1, Math.round(m.count * at));
      for (let k = 0; k < puffs; k++) {
        const s = 26 + (k % 4) * 9, p = new THREE.Sprite(mm);
        const ang = k * 2.4, rad = 3 + (k % 5) * 3.5;
        p.scale.set(s * 1.5, s * 0.8, 1);
        p.position.set(m.xs[i] + Math.cos(ang) * rad + m.tx[i] * k * 4, m.hs[i] + 2.5 + (k % 3) * 2.2, -m.ys[i] + Math.sin(ang) * rad - m.ty[i] * k * 4);
        p.userData.base = p.position.clone(); p.userData.k = k;
        mist.add(p);
      }
    }
  }

  // Gischt: Punktewolke am Bug/Heck, nur während der Fahrt
  const N = quality === 'niedrig' ? 14 : 44;
  const sprayPos = new Float32Array(N * 3), sprayVel = new Float32Array(N * 3), sprayLife = new Float32Array(N);
  const sprayGeo = geo(new THREE.BufferGeometry()); sprayGeo.setAttribute('position', new THREE.BufferAttribute(sprayPos, 3));
  // C2: runde, weiche Gischttropfen statt eckiger Punkte (kleine Textur, kein Zusatzaufwand pro Bild)
  const dropCv = document.createElement('canvas'); dropCv.width = dropCv.height = 32;
  { const dg = dropCv.getContext('2d'), gr = dg.createRadialGradient(16, 16, 1, 16, 16, 15); gr.addColorStop(0, 'rgba(255,255,255,1)'); gr.addColorStop(0.6, 'rgba(255,255,255,0.55)'); gr.addColorStop(1, 'rgba(255,255,255,0)'); dg.fillStyle = gr; dg.fillRect(0, 0, 32, 32); }
  const dropTex = new THREE.CanvasTexture(dropCv); dropTex.colorSpace = THREE.SRGBColorSpace; mats.push(dropTex);
  const sprayMat = new THREE.PointsMaterial({ color: 0xffffff, size: 0.7, map: dropTex, transparent: true, opacity: 0.85, depthWrite: false }); mats.push(sprayMat);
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

  const isBoat = (id) => !bridge && (id === ferry.edges.out || id === ferry.edges.in);      // Brücke: die Figur läuft weiter

  // C2: Phase der Kante (pier_out|out|in|pier_in) samt Stil und Fortschritt 0–1 für die Kameraführung (3d/ferrycam.js); sonst null
  function shotInfo(edgeId, offset) {
    const kind = ferryPhase(ferry, edgeId);
    if (!kind) return null;
    const e = net.edges.get(edgeId), len = e && e.len > 0 ? e.len : 1;
    return { kind, style: ferry.style, frac: Math.max(0, Math.min(1, offset / len)) };
  }

  // C2: um wie viel die Figur (und das Boot) auf dem Wasser tiefer steht als der Steg (Stege liegen mehrere Meter über dem Meer, die Anzeigekanten
  // folgen der Steghöhe). Abfahrt: senkt sich in LOWER_M Routenmetern aufs Wasser; Ankunft: hebt sich über die ganze Kante wieder an den Anleger.
  function figureDrop(edgeId, offset, figureY) {
    if (bridge) return 0;
    const full = Math.max(0, figureY - (waterY + SEA_FEET));
    const sm = (x) => { const t = Math.max(0, Math.min(1, x)); return t * t * (3 - 2 * t); };
    if (edgeId === ferry.edges.out) return full * sm(offset / LOWER_M);
    if (edgeId === ferry.edges.in) { const e = net.edges.get(edgeId), len = e && e.len > 0 ? e.len : 6; return full * (1 - sm(offset / len)); }
    return 0;
  }

  const id_on_route = (id) => id === ferry.edges.out || id === ferry.edges.in;

  // jedes Bild: Figurposition und Laufrichtung (Welt) sowie die Kante unter der Figur
  function follow(figurePos, figureDir, edgeId) {
    sailing = id_on_route(edgeId);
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

  // Kielwasser (C2): ein einziges flaches Band mit Streifentextur hinter dem Boot, nur bei Fahrt (Speedboot kräftig, Nebelboot kaum); niedrig: keins
  let wake = null;
  if (!bridge && quality !== 'niedrig') {
    const cv = document.createElement('canvas'); cv.width = 128; cv.height = 256;
    const cg = cv.getContext('2d'); cg.clearRect(0, 0, 128, 256);
    for (const sx of [-1, 1]) {      // V-förmige Streifen: Bug oben (v=0 ist der hintere Rand), die Streifen laufen nach hinten auseinander
      const g2 = cg.createLinearGradient(0, 0, 0, 256); g2.addColorStop(0, 'rgba(255,255,255,0.0)'); g2.addColorStop(0.25, 'rgba(255,255,255,0.55)'); g2.addColorStop(1, 'rgba(255,255,255,0.9)');
      cg.strokeStyle = g2; cg.lineWidth = 9; cg.lineCap = 'round';
      cg.beginPath(); cg.moveTo(64 + sx * 4, 252); cg.lineTo(64 + sx * 54, 6); cg.stroke();
    }
    const mid = cg.createLinearGradient(0, 0, 0, 256); mid.addColorStop(0, 'rgba(255,255,255,0)'); mid.addColorStop(1, 'rgba(255,255,255,0.45)');
    cg.fillStyle = mid; cg.fillRect(52, 0, 24, 256);
    const wt = new THREE.CanvasTexture(cv); wt.colorSpace = THREE.SRGBColorSpace; mats.push(wt);
    const wm = new THREE.MeshBasicMaterial({ map: wt, transparent: true, opacity: 0.0, depthWrite: false, fog: true }); mats.push(wm);
    wake = new THREE.Mesh(geo(new THREE.PlaneGeometry(lantern ? 3.0 : 5.0, lantern ? 9 : 15)), wm);
    wake.rotation.order = 'YXZ'; wake.rotation.x = -Math.PI / 2; wake.renderOrder = 4; wake.visible = false;
    root.add(wake);
  }

  let acc = 0;
  function update(dt, t) {
    time = t;
    if (mist) for (const p of mist.children) { const k = p.userData.k; p.position.y = p.userData.base.y + Math.sin(t * 0.4 + k) * 0.5; p.position.x = p.userData.base.x + Math.sin(t * 0.17 + k * 1.3) * 1.6; }
    if (bridge) return;
    place(dt);
    if (lastPos) speedMs = Math.hypot(pos.x - lastPos.x, pos.z - lastPos.z) / Math.max(dt, 1e-3); else lastPos = new THREE.Vector3();
    lastPos.copy(pos);
    spray.visible = sailing && !bridge && !lantern;
    if (wake) {
      wake.visible = sailing;
      if (sailing) {
        const L = lantern ? 9 : 15;
        wake.position.set(pos.x - dir.x * (L / 2 + 1.6), waterY + 0.07, pos.z - dir.z * (L / 2 + 1.6));
        wake.rotation.y = yaw; wake.material.opacity = Math.min(lantern ? 0.3 : 0.6, wake.material.opacity + dt * 1.5);
      } else wake.material.opacity = 0;
    }
    if (lanternHalo) { const f = 0.8 + 0.2 * Math.sin(t * 7.1) * Math.sin(t * 3.3); lanternHalo.material.opacity = 0.55 + 0.4 * f; lanternHalo.scale.setScalar(4.6 + 1.2 * f); }
    if (sailing && !bridge && !lantern) {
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
    follow, isBoat, shotInfo, figureDrop, update, boat, get sailing() { return sailing; }, get side() { return side; }, sea, inEdge: inE,
    debug() { return { sailing, side, x: pos.x, y: pos.y, z: pos.z, speedMs, style: ferry.style }; },
    dispose() {
      root.remove(boat, spray); if (wake) root.remove(wake); if (mist) root.remove(mist);
      deckFx?.dispose();
      geos.forEach((g) => g.dispose()); mats.forEach((m) => m.dispose());
    },
  };
}
