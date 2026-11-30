// H17b: Reaktionen der Innenraum-Kulisse auf den Lauf (nur Snapshot-Daten, reine Anzeige, keine Steuerbefehle).
// Das Modul braucht kein THREE: es bekommt die Teile aus stadium_props.js (`parts`) und ruft deren kleine Schnittstellen auf.
// Alle Koordinaten sind lokal zur Kulisse (Bahnmittelpunkt, Längsachse = x); die Rundenlänge ist übergebbar, die Logik
// arbeitet mit der gelaufenen Distanz und ist deshalb nicht an den Kurs `track_400` gebunden.
// Reine Logik (zum Testen exportiert): kmCrossed, lapOf, duckSpotIndex, speedStepUp, chestShouldOpen, turnToward, glowLevel.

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

// parts: Rückgabe von build() (stadium_props.js). opts: { quality, courseId (optional: nur Snapshots dieses Kurses), lapLength,
// lapDistance (optional, H11c: snap → Distanz auf der Stadionrunde in m oder null; ohne Angabe zählt die Gesamtdistanz) }.
// Die Affenaugen leuchten immer bei jeder vollen 1000-m-Marke der Gesamtdistanz.
export function createStadiumFun(parts, { quality = 'mittel', courseId = null, lapLength = 400, lapDistance = null } = {}) {
  const animate = quality !== 'niedrig';
  const st = { dist: null, step: null, kmh: null, lap: 0, glowAge: -1, pirateT: 0, pirateA: 0, duckSpot: -1, t: 0, focus: null };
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
      if (animate && st.dist !== null && kmCrossed(st.dist, dist)) st.glowAge = 0;       // erste Messung nach dem Laden: kein Nachholen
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

  return { onSnapshot, tick, debug: () => ({ ...st, focus: undefined, chestOpen: chestOpen.map((c) => c.a) }), forceGlow() { st.glowAge = 0; } };
}
