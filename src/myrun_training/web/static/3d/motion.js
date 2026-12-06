// Bewegung der Figur und der Kamera entlang des Kurses.
// Position = snapshot.scene3d.course_progress_m (der Server rechnet intervall- bzw. distanzgenau, siehe docs/3D.md H7);
// zwischen den ~1-Hz-Snapshots wird mit dem Ist-Tempo weich extrapoliert, Sprünge werden schnell, aber nicht ruckartig
// nachgezogen. Ohne scene3d (kein Training/kein Kurs) fliegt die Kamera langsam im Leerlauf entlang des Wegs.
import { THREE } from './engine.js';
import { baseEdgeId } from './edge-id.js';
import { clamp } from './noise.js';
import { createRouteTrack } from './route.js';      // H11: Wegenetz
import { ferryShot } from './ferrycam.js';        // C2: Kamera bei Steg und Überfahrt

const STALE_S = 3.5;           // so lange gilt ein Snapshot als frisch (danach keine Extrapolation)
const JUMP_M = 30;             // ab hier schnelles Nachziehen
const CATCHUP_MS = 25;         // höchstes Nachzieh-Tempo (m/s)
const IDLE_SPEED = 9;          // Leerlauf-Rundflug (m/s)

export function createMotion({ engine, course, avatar, camera, ghost = null, bots = null }) {      // ghost: H12 (3d/ghost.js), bots: Mitläufer (3d/bots.js), beide optional
  const L = course.length, closed = course.closed;
  const net = course.network ? createRouteTrack(course.network) : null;     // H11: Kantenfolge statt Runde
  let useNet = false;
  const figure = new THREE.Vector3(), dirV = new THREE.Vector3(), backP = new THREE.Vector3(), aheadP = new THREE.Vector3(), tmp = new THREE.Vector3();
  const focus = new THREE.Vector3();
  let p = 0, have = false, tgt = 0, tgtT = 0, prevTgt = null, prevT = 0, vProg = 0, moving = false, speedKmh = 0, cadenceRpm = null, mode = 'idle', yaw = 0, yawInit = false;
  let idleD = 0, y = 0, yInit = false, lastSnapT = 0;
  const now = () => performance.now() / 1000;
  const wrapSigned = (d) => (closed && !useNet ? ((((d + L / 2) % L) + L) % L) - L / 2 : d);
  const clampP = (v) => (useNet ? Math.max(0, v) : closed ? ((v % L) + L) % L : clamp(v, 0, L));
  const posAt = (d, out) => (useNet ? net.positionAt(d, out) : course.positionAt(d, out));
  const tanAt = (d, out) => (useNet ? net.tangentAt(d, out) : course.tangentAt(d, out));

  // H12: Weg- und Positionsfunktionen für die Geistfigur (gleiche Berechnung wie die eigene Figur, bei Wegenetz entlang der Kantenfolge)
  const path = { network: course.network, get routed() { return useNet; }, closed, length: L, posAt: (d, out) => posAt(d, out), tanAt: (d, out) => tanAt(d, out), edgeAt: (d) => (useNet ? net.edgeAt(d) : null) };

  function update(snapshot) {
    const sc = snapshot && snapshot.scene3d;
    if (!sc || sc.course_id !== course.id || !Number.isFinite(sc.course_progress_m)) {
      if (mode !== 'idle') { mode = 'idle'; camera.snap(); }
      useNet = false;
      if (ghost) ghost.update(null, path);
      if (bots) bots.update(null, path, course);
      return;
    }
    const t = now(), tel = snapshot.telemetry || {};
    avatar.setSport(snapshot.sport === 'bike' ? 'bike' : 'run');      // Rad: Radfahrerfigur
    cadenceRpm = snapshot.sport === 'bike' && Number.isFinite(tel.cadence_rpm) ? tel.cadence_rpm : null;
    speedKmh = Number.isFinite(tel.speed_meas_kmh) ? tel.speed_meas_kmh : (Number.isFinite(tel.speed_kmh) ? tel.speed_kmh : (Number.isFinite(tel.speed_set_kmh) ? tel.speed_set_kmh : 0));
    moving = snapshot.state === 'running' && speedKmh > 0.3;
    const netOk = !!net && net.sync(sc);             // H11: Position = Distanz entlang der gewählten Kantenfolge
    if (netOk !== useNet) { useNet = netOk; have = false; }
    const g = netOk ? sc.route_distance_m : sc.course_progress_m;
    if (mode === 'idle' || !have) { p = g; have = true; prevTgt = null; if (mode === 'idle') camera.snap(); mode = 'run'; }
    if (prevTgt != null && t - prevT > 0.25) {
      const dv = wrapSigned(g - prevTgt) / (t - prevT);
      vProg = moving ? vProg + (clamp(dv, 0, 40) - vProg) * 0.6 : 0;
      prevTgt = g; prevT = t;
    } else if (prevTgt == null) { prevTgt = g; prevT = t; vProg = moving ? speedKmh / 3.6 : 0; }
    if (!moving) vProg = 0;
    tgt = g; tgtT = t; lastSnapT = t;
    if (course.setLive) course.setLive({ dist: g, alt: sc.altitude_rel_m, incline: Number.isFinite(tel.incline_meas_pct) ? tel.incline_meas_pct : (tel.incline_set_pct ?? 0) });
    if (ghost) ghost.update(snapshot, path);
    if (bots) bots.update(snapshot, path, course);
  }

  function placeFigure(dt, d) {
    posAt(d, figure);
    if (!yInit) { y = figure.y; yInit = true; }
    y += (figure.y - y) * Math.min(1, dt / 0.15 || 1);
    figure.y = Math.abs(figure.y - y) > 4 ? figure.y : y;
    tanAt(d, dirV); tanAt(d + 5, tmp);
    // Gegenläufige Tangenten am Wendepunkt dürfen sich nicht zu Null aufheben.
    if (dirV.dot(tmp) > 0) dirV.add(tmp).normalize();
    const ty = Math.atan2(dirV.x, dirV.z);
    if (!yawInit) { yaw = ty; yawInit = true; }
    let dy = ty - yaw; dy = Math.atan2(Math.sin(dy), Math.cos(dy));
    yaw += dy * Math.min(1, dt / 0.3 || 1);
    dirV.set(Math.sin(yaw), 0, Math.cos(yaw));
    avatar.group.position.copy(figure); avatar.group.rotation.y = yaw;
    avatar.group.visible = camera.mode !== 'ego';        // Ego-Ansicht: eigene Figur ausblenden (keine Teile im Bild)
  }

  let lastTick = 0;
  function tick() {
    const t = now();
    const dt = lastTick ? Math.min(0.5, t - lastTick) : 0;      // echte Zeit (bei niedrigen FPS nicht zu langsam)
    lastTick = t;
    if (mode === 'run') {
      const fresh = t - lastSnapT < STALE_S;
      const pred = moving && fresh ? tgt + vProg * Math.min(t - tgtT, 2.5) : tgt;
      const err = wrapSigned(pred - p);
      let v;
      if (Math.abs(err) > JUMP_M) v = Math.sign(err) * Math.min(CATCHUP_MS, Math.abs(err) * 1.5);
      else { v = (moving && fresh ? vProg : 0) + err * 1.5; if (moving && fresh) v = Math.max(0, v); }
      p = clampP(p + v * dt);
      // ===== H16a Anfang: auf dem Boot der Fähre steht die Figur (kein Laufen), das Boot fährt mit ihr
      const onBoat = !!(course.ferry && useNet && course.ferry.isBoat((net.edgeAt(p) || {}).edge_id));
      avatar.setSpeed(onBoat ? 0 : speedKmh, !onBoat && moving && fresh, cadenceRpm); avatar.update(dt);
      // ===== H16a Ende
      placeFigure(dt, p);
      // C2: Steg und Überfahrt: Boot und Figur liegen auf dem Wasser (Steg liegt höher), Kamera an der gezeichneten Position der Figur
      const at = course.ferry && useNet ? net.edgeAt(p) : null, fxs = course.ferry ? (course.ferry.fxs || [course.ferry]) : [];
      if (at) {
        for (const fx of fxs) {
          const drop = fx.figureDrop ? fx.figureDrop(at.edge_id, at.offset, figure.y) : 0;
          if (drop) { figure.y -= drop; avatar.group.position.y = figure.y; break; }
        }
      }
      if (course.ferry) course.ferry.follow(figure, dirV, at ? at.edge_id : null);      // H16a
      posAt(p - camera.backM, backP); posAt(p + camera.aheadM, aheadP);
      if (useNet) {
        const before = net.edgeAt(p - camera.backM), after = net.edgeAt(p + camera.aheadM);
        if (before && after && before.edge_id !== after.edge_id && baseEdgeId(before.edge_id) === baseEdgeId(after.edge_id)) {
          backP.copy(figure).addScaledVector(dirV, -camera.backM);
          aheadP.copy(figure).addScaledVector(dirV, camera.aheadM);
        }
      }
      // C2: Steg und Überfahrt: Kamera an der gezeichneten Position der Figur (Zeitraffer der Übergangskante), nicht an der Routendistanz
      let shot = null;
      if (at) {
        for (const fx of fxs) {
          const info = at && fx.shotInfo ? fx.shotInfo(at.edge_id, at.offset) : null;
          if (info) { shot = ferryShot({ ...info, figure, dir: dirV, ego: camera.mode === 'ego' }); break; }
        }
      }
      camera.follow(dt, { figure, back: backP, ahead: aheadP, dir: dirV, shot });
      focus.copy(figure);
    } else {
      // Leerlauf: langsamer Rundflug entlang des Wegs, Figur steht am Start
      idleD += IDLE_SPEED * dt;
      if (!closed && idleD > L) { idleD = 0; camera.snap(); }
      avatar.setSpeed(0, false); avatar.update(dt);
      placeFigure(dt, 0);
      course.positionAt(idleD, backP); backP.y += 22;
      course.positionAt(idleD + 60, aheadP); aheadP.y += 2;
      camera.place(backP, aheadP);
      focus.copy(backP); focus.y = course.groundAt(backP.x, backP.z);
    }
    if (ghost) ghost.tick(dt, path);        // H12
    if (bots) bots.tick(dt, path, { p, lead: wrapSigned(p - tgt), moving: moving && t - lastSnapT < STALE_S, speedKmh, active: mode === 'run' });      // Mitläufer
  }

  return {
    update, tick,
    setCameraMode(m) { camera.setMode(m); },
    get focus() { return focus; },
    // Leichtgewichtiger 2D-Zustand für die Minikarte (Kurskoordinaten und Laufrichtung)
    mapState() {
      return {
        x: figure.x, y: -figure.z, dx: dirV.x, dy: dirV.z, yaw,
        active: mode === 'run',
        bots: bots && bots.mapPositions ? bots.mapPositions() : [],
      };
    },
    debug() { return { ghost: ghost ? ghost.debug() : null, bots: bots ? bots.debug() : null, mode, progress: p, target: tgt, vProg, moving, speedKmh, x: figure.x, y: figure.y, z: figure.z, ground: course.groundAt ? course.groundAt(figure.x, figure.z) : null, camY: engine.camera.position.y, camGround: course.groundAt ? course.groundAt(engine.camera.position.x, engine.camera.position.z) : null, yaw, network: useNet, edge: useNet ? net.edgeAt(p) : null }; },
    dispose() { /* nichts freizugeben: Figur und Kamera gehören view.js */ },
  };
}
