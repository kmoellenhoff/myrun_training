// H17b: Reaktionen der Innenraum-Kulisse auf den Lauf (nur Snapshot-Daten, reine Anzeige, keine Steuerbefehle).
// Das Modul braucht kein THREE: es bekommt die Teile aus stadium_props.js (`parts`) und ruft deren kleine Schnittstellen auf.
// Alle Koordinaten sind lokal zur Kulisse (Bahnmittelpunkt, Längsachse = x); die Rundenlänge ist übergebbar, die Logik
// arbeitet mit der gelaufenen Distanz und ist deshalb nicht an den Kurs `track_400` gebunden.
// Reine Logik (zum Testen exportiert): kmCrossed, lapOf, duckSpotIndex, speedStepUp, chestShouldOpen, turnToward, glowLevel;
// H17c: ringFraction, waveLevel, waveModuleActive, crowdVisible, seatSlots, parrotPose, findSeaSpot.

export const KM_M = 1000;
export const GLOW_S = 6;              // Affenaugen leuchten so lange
export const NEAR_M = 150;            // Animationen nur in dieser Nähe der Figur (Statue: immer)
export const CHEST_OPEN_M = 8;        // Truhe öffnet beim Vorbeilaufen
export const CHEST_CLOSE_M = 150;     // und schließt, wenn die Figur weiter weg ist
export const PIRATE_AWAKE_S = 20;

// Volle 1000-m-Marke zwischen zwei Snapshots überschritten? Unabhängig von der Lage in der Runde. Sprünge (Neuladen,
// neuer Lauf, > 1 km zwischen zwei Werten) lösen nichts aus.
export function kmCrossed(prev, cur) {
  if (!Number.isFinite(prev) || !Number.isFinite(cur) || cur <= prev || cur - prev >= KM_M) return false;
  return Math.floor(cur / KM_M) > Math.floor(prev / KM_M);
}
export const lapOf = (dist, lapLength = 400) => (Number.isFinite(dist) && dist > 0 ? Math.floor(dist / lapLength) + 1 : 1);
// Stelle der Gummiente: jede Runde eine andere (Schritt 2 bei 5 Stellen, 2 und 5 teilerfremd)
export const duckSpotIndex = (lap, n = 5) => (((Math.max(1, lap) - 1) * 2) % n + n) % n;
export const speedStepUp = (prevKmh, nextKmh) => Number.isFinite(prevKmh) && Number.isFinite(nextKmh) && nextKmh > prevKmh + 0.05;
// Hysterese: offen ab < nearM, wieder geschlossen erst ab > farM
export const chestShouldOpen = (wasOpen, d, nearM = CHEST_OPEN_M, farM = CHEST_CLOSE_M) => (d < nearM ? true : d > farM ? false : !!wasOpen);
// Winkel um höchstens maxStep auf want zudrehen (kürzester Weg)
export function turnToward(cur, want, maxStep) {
  let d = Math.atan2(Math.sin(want - cur), Math.cos(want - cur));
  d = Math.max(-maxStep, Math.min(maxStep, d));
  return cur + d;
}
// Helligkeit 0…1 der Augen nach `age` Sekunden: schnell an, halten, ausklingen
export function glowLevel(age, dur = GLOW_S) {
  if (!(age >= 0) || age >= dur) return 0;
  const up = Math.min(1, age / 0.35), down = Math.min(1, (dur - age) / 1.2);
  return Math.min(up, down) * (age > 0.35 && dur - age > 1.2 ? 0.9 + 0.1 * Math.sin(age * 9) : 1);
}

// ===== H17c: Publikum (La-Ola-Welle), Papagei, Geisterschiff – reine Logik
export const CROWD_SHOW_M = 300;      // Fans nur sichtbar/animiert, wenn die Figur näher als das am Stadion ist (Mitte)
export const CROWD_HIDE_M = 330;      // Hysterese: wieder ausgeblendet erst ab dieser Entfernung
export const WAVE = Object.freeze({ lapS: 8, laps: 2, standS: 1.15, jitterS: 0.2 });   // 2 Runden um das Stadion, jeder steht ~1 s
export const TRACK_L = 84.39, TRACK_R = 36.5;      // Geraden und Kurvenradius der Bahn (wie courses/track400.py)

export const crowdVisible = (was, d, show = CROWD_SHOW_M, hide = CROWD_HIDE_M) => (d < show ? true : d > hide ? false : !!was);
export const waveDuration = (w = WAVE) => w.lapS * w.laps + w.standS + w.jitterS;

// Stelle (0…1) eines Platzes im Ring um die Bahn, gemessen in Laufrichtung ab der Ziellinie (x = L/2 an der Zielgeraden).
// (x, z) lokale Koordinaten der Stadiongruppe (x längs, z = −y, Zielgerade bei z > 0). Die Welle läuft mit den Läufern.
export function ringFraction(x, z, L = TRACK_L, R = TRACK_R) {
  const y = -z, P = 2 * L + 2 * Math.PI * R;
  let s;
  if (x > L / 2) s = L + R * (Math.atan2(y, x - L / 2) + Math.PI / 2);
  else if (x < -L / 2) s = 2 * L + Math.PI * R + R * (Math.atan2(-y, -(x + L / 2)) + Math.PI / 2);
  else if (y < 0) s = x + L / 2;
  else s = L + Math.PI * R + (L / 2 - x);
  return ((((s - L) % P) + P) % P) / P;
}

// Steh-Anteil 0…1 eines Platzes bei Ringstelle u zum Zeitpunkt `age` s nach dem Start der Welle (jitter: kleine Verzögerung des Platzes)
export function waveLevel(age, u, jitter = 0, w = WAVE) {
  if (!(age >= 0)) return 0;
  let best = 0;
  for (let n = 0; n < w.laps; n++) {
    const x = (age - (u + n) * w.lapS - jitter) / w.standS;
    if (x <= 0 || x >= 1) continue;
    const e = x < 0.3 ? x / 0.3 : x > 0.7 ? (1 - x) / 0.3 : 1;
    best = Math.max(best, e * e * (3 - 2 * e));
  }
  return best;
}
// Kann die Welle in einem Block mit Ringstellen u0…u1 gerade etwas bewegen? (spart das Durchrechnen aller Plätze)
export function waveModuleActive(age, u0, u1, w = WAVE) {
  if (!(age >= 0)) return false;
  for (let n = 0; n < w.laps; n++) if (age >= (u0 + n) * w.lapS - 0.05 && age <= (u1 + n) * w.lapS + w.standS + w.jitterS + 0.05) return true;
  return false;
}

// Sitzplätze eines Tribünenmoduls (Maße aus assets/grandstand.glb: 12 Sitzreihen, Modul 20 m breit, Front +z, Höhen bei Maßstab y = 1).
// Rückgabe: Plätze {x, y, z, row} in Modulkoordinaten (y = Sitzfläche).
export const SEAT_GRID = Object.freeze({ rows: 12, y0: 2.03, dy: 0.5925, z0: 3.63, dz: -0.8318, halfW: 8.4 });
export function seatSlots(pitch = 0.7, g = SEAT_GRID) {
  const n = Math.max(1, Math.floor((2 * g.halfW) / pitch) + 1), out = [];
  for (let r = 0; r < g.rows; r++) for (let c = 0; c < n; c++) out.push({ x: -g.halfW + (n > 1 ? (c * 2 * g.halfW) / (n - 1) : 0), y: g.y0 + g.dy * r, z: g.z0 + g.dz * r, row: r, col: c });
  return out;
}

// Pose des Papageis zur Zeit t (s): Kopfnicken (rad), Flügelwinkel (rad, 0 = angelegt), kleiner Hüpfer (m); Flattern alle ~11 s für 1,4 s
export function parrotPose(t) {
  const eager = 0.5 + 0.5 * Math.sin(t * 0.9);
  const nod = 0.35 * Math.sin(t * 3.1) * eager;
  const ph = ((t % 11) + 11) % 11, f = ph < 1.4 ? ph / 1.4 : -1, env = f >= 0 ? Math.sin(f * Math.PI) : 0;
  return { nod, wing: env * (0.55 + 0.45 * Math.sin(t * 32)) * 1.15, hop: env * 0.16, flapping: f >= 0 };
}

// Meer in der Ferne: entlang der Richtung dir ab `from` m (bis `to`, Schritt `step`) das erste tiefe Wasser suchen
// (groundAt(x, z) ≤ waterY − depth) und `extra` m weiter hinaus; null, wenn dort kein Meer liegt (dann kein Geisterschiff).
export function findSeaSpot(groundAt, waterY, { origin = [0, 0], dir = [0, 1], from = 250, to = 800, step = 10, depth = 2, extra = 60, side = 0 } = {}) {
  const len = Math.hypot(dir[0], dir[1]) || 1, dx = dir[0] / len, dz = dir[1] / len;
  for (let r = from; r <= to; r += step) {
    const x = origin[0] + dx * r, z = origin[1] + dz * r;
    if (groundAt(x, z) > waterY - depth) continue;
    const rr = r + extra, sx = origin[0] + dx * rr - dz * side, sz = origin[1] + dz * rr + dx * side;
    return groundAt(sx, sz) <= waterY - depth ? { x: sx, z: sz, r: rr } : null;
  }
  return null;
}

// parts: Rückgabe von build() (stadium_props.js). opts: { quality, courseId (optional: nur Snapshots dieses Kurses), lapLength,
// lapDistance (optional, H11c: snap → Distanz auf der Stadionrunde in m oder null; ohne Angabe zählt die Gesamtdistanz) }.
// Die Affenaugen leuchten immer bei jeder vollen 1000-m-Marke der Gesamtdistanz.
export function createStadiumFun(parts, { quality = 'mittel', courseId = null, lapLength = 400, lapDistance = null } = {}) {
  const animate = quality !== 'niedrig';
  const st = { dist: null, step: null, kmh: null, lap: 0, glowAge: -1, pirateT: 0, pirateA: 0, duckSpot: -1, t: 0, focus: null, waveAge: -1, crowdShown: true };
  const chestOpen = parts.chests ? parts.chests.positions.map(() => ({ want: false, a: 0 })) : [];
  const near = (at, f, r) => !!at && !!f && Math.hypot(f.x - at.x, f.z - at.z) < r;

  function setLap(lap) {
    if (lap === st.lap) return;
    st.lap = lap;
    if (parts.ship) parts.ship.setLap(lap);
    if (parts.duck && parts.duck.place && animate) { const i = duckSpotIndex(lap); if (i !== st.duckSpot) { st.duckSpot = i; parts.duck.place(i); } }
  }
  function fire() {
    if (!animate || !parts.cannons) return;
    for (const c of parts.cannons) if (c.shoot && (!st.focus || near(c.at, st.focus, NEAR_M))) c.shoot();
  }

  // Snapshot: distance_m, step_index, current_step.target_speed.kmh, scene3d.course_id
  function onSnapshot(snap) {
    if (!snap || (courseId && (!snap.scene3d || snap.scene3d.course_id !== courseId))) return;
    const dist = Number.isFinite(snap.distance_m) ? snap.distance_m : null;
    const step = Number.isFinite(snap.step_index) ? snap.step_index : 0;
    const kmh = snap.current_step && snap.current_step.target_speed ? snap.current_step.target_speed.kmh : null;
    const lapDist = lapDistance ? lapDistance(snap) : dist;
    if (lapDist !== null && lapDist !== undefined && Number.isFinite(lapDist)) setLap(lapOf(lapDist, lapLength));
    if (dist !== null) {
      if (animate && st.dist !== null && kmCrossed(st.dist, dist)) { st.glowAge = 0; st.waveAge = 0; }       // erste Messung nach dem Laden: kein Nachholen; H17c: dieselbe Auslösung startet die La-Ola-Welle
      st.dist = dist;
    }
    if (st.step !== null && step !== st.step && step > 0) {                         // Start (0 → 1) und jeder Intervallwechsel
      fire();
      if (animate && speedStepUp(st.kmh, kmh)) st.pirateT = PIRATE_AWAKE_S;
    }
    st.step = step;
    if (kmh !== null) st.kmh = kmh;
  }

  // dt, t in s; focus: Figur in lokalen Kulissenkoordinaten {x, z}
  function tick(dt, t, focus) {
    st.t = t; st.focus = focus || st.focus;
    if (!animate) return;
    const f = st.focus;
    // ===== H17c Anfang: Publikum (nur in der Nähe), Welle, Papagei, Geisterschiff
    const C = parts.crowd;
    if (C) {
      if (f) { st.crowdShown = crowdVisible(st.crowdShown, Math.hypot(f.x - C.center.x, f.z - C.center.z)); C.setVisible(st.crowdShown); }
      if (st.waveAge >= 0) {
        st.waveAge += dt;
        if (st.waveAge >= waveDuration()) { st.waveAge = -1; C.setWave(-1); } else if (st.crowdShown) C.setWave(st.waveAge);
      }
    }
    if (parts.parrot && (!f || near(parts.parrot.at, f, CROWD_HIDE_M))) parts.parrot.pose(t);
    if (parts.ghost) parts.ghost.tick(t, f);
    // ===== H17c Ende
    // Affenaugen und Köpfe zur Läuferfigur
    const S = parts.statue;
    if (S) {
      if (st.glowAge >= 0) { st.glowAge += dt; if (st.glowAge >= GLOW_S) st.glowAge = -1; }
      const lvl = st.glowAge >= 0 ? glowLevel(st.glowAge) : 0;
      if (lvl > 0 || S.glow > 0) S.setGlow(lvl);
      if (f) for (const h of S.heads) {
        const want = Math.atan2(f.x - h.center.x, f.z - h.center.z) - S.yaw;
        h.pivot.rotation.y = turnToward(h.pivot.rotation.y, want, 0.5 * dt);
      }
    }
    // Truhen
    if (parts.chests && f) {
      parts.chests.positions.forEach((p, i) => {
        const c = chestOpen[i], d = Math.hypot(f.x - p.x, f.z - p.z);
        c.want = chestShouldOpen(c.want, d);
        if (d > NEAR_M + 60 && c.a === 0) return;
        const k = c.want ? 2.6 : 1.1, next = c.want ? Math.min(1, c.a + dt * k) : Math.max(0, c.a - dt * k);
        if (next !== c.a || c.want) { c.a = next; parts.chests.setOpen(i, c.a, c.a * (0.6 + 0.4 * Math.sin(t * 6 + i * 2))); }
      });
    }
    // Pirat in der Hängematte
    const P = parts.pirate;
    if (P && near(P.at, f, NEAR_M)) {
      st.pirateT = Math.max(0, st.pirateT - dt);
      st.pirateA += ((st.pirateT > 0 ? 1 : 0) - st.pirateA) * Math.min(1, dt * 3);
      P.pose(st.pirateA, t);
    }
    // Ente, Kraken, Flagge in der Nähe
    const D = parts.duck;
    if (D && D.obj && near(D.obj.position, f, NEAR_M)) { D.obj.position.y = D.baseY + Math.sin(t * 1.7) * 0.06; D.obj.rotation.z = Math.sin(t * 1.3) * 0.05; }
    if (parts.kraken && near(parts.kraken.at, f, NEAR_M)) parts.kraken.sway(t, quality === 'hoch' ? 1 : 0.6);
    const sh = parts.ship;
    if (sh && sh.flag && near(sh.at, f, NEAR_M)) sh.flag.rotation.y = Math.sin(t * 2.4) * 0.22;
    if (parts.burst) parts.burst.update(dt);
  }

  // H17c: Teile nachreichen (Publikum, Papagei, Geisterschiff entstehen nach dem Innenraum, siehe stadium_props.js)
  function addParts(extra) { Object.assign(parts, extra); }
  return { onSnapshot, tick, addParts, debug: () => ({ ...st, focus: undefined, chestOpen: chestOpen.map((c) => c.a) }), forceGlow() { st.glowAge = 0; st.waveAge = 0; } };
}
