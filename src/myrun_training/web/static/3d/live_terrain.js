// C6: Gelände folgt dem Weg bei „Weg folgt Band“ (follow_incline). Reine Anzeige, ohne Three.js und ohne Netz-/API-Zugriff.
// Die live angehobenen Wege (Kantenmodelle des Wegenetzes) ziehen das Gelände in einem Korridor mit: im Kern liegt das
// Gelände auf Wegbetthöhe, danach läuft es mit Smoothstep zurück ins ursprüngliche Gelände. Die Übergangsbreite wächst mit dem
// Höhenunterschied (flache Böschung statt Steilwand). Küste: unter Wasser wird nichts angehoben, Land am Strand nur
// gedämpft (siehe `shoreFactor`). Im Modus „Kulisse“ (kein follow_incline) wird nichts davon eingebaut.
import { clamp, smooth, mix } from './noise.js';

export const CORRIDOR = Object.freeze({
  core: 4,            // m: Gelände genau auf Wegbetthöhe (Weg ist 2,5–3,6 m breit)
  minSpan: 20,        // m: kleinste Übergangsbreite hinter dem Kern
  spanPerM: 3.2,      // m Übergang je m Höhenunterschied (Böschung höchstens etwa 25°)
  maxSpan: 230,       // m: größte Übergangsbreite (= spanPerM × Höhenausgleich-Obergrenze 72 m: Böschung höchstens etwa 25°, keine Steilwand)
  shoreFreeLift: [6, 24],   // m Anhebung: darunter wird Land am Strand gedämpft, darüber gar nicht mehr (der Hang fällt dann wie an Land bis ins Wasser ab)
  bed: 0.15,          // m: Gelände liegt unter der Wegoberfläche (wie beim Abzweig-Gelände)
  cell: 64,           // m: Rasterzelle des Wegindex
});
export const REACH_M = CORRIDOR.core + CORRIDOR.maxSpan;
// Stadionfläche (siehe terrain.js createStadiumSite): Kern ist eben, danach Übergang
export const PLATEAU_CORE_M = 92, PLATEAU_BLEND_M = 36, PLATEAU_MAX_BLEND_M = 150, PLATEAU_SPAN_PER_M = 3.2;

// Nur im Modus „Weg folgt Band“ auf Inselkursen mit Wegenetz; nie in der Inselkarte (Karte) und nie in der Kulisse.
export function liveTerrainEnabled(model, { hasNetwork = true, mapView = 0 } = {}) {
  return !!(model && model.follow && hasNetwork && !mapView);
}

// Abstand eines Punkts (Welt x, z) zur Stadionfläche (Kapsel um die Mittelachse der Geraden), rein rechnerisch wie createStadiumSite
export function stadiumDistance(site, x, z, half = 42.195) {
  const c = Math.cos(site.rot), s = Math.sin(site.rot), dx = x - site.x, dz = z + site.y;      // Kurs (x Ost, y Nord) → Welt z = −y
  const lx = dx * c - dz * s, lz = dx * s + dz * c;
  return Math.hypot(Math.max(Math.abs(lx) - half, 0), lz);
}

// Breite des Übergangs für einen Höhenunterschied `gap` (m)
export function corridorSpan(gap, c = CORRIDOR) { return clamp(c.spanPerM * Math.abs(gap), c.minSpan, c.maxSpan); }
export function plateauBlend(gap, base = PLATEAU_BLEND_M) { return clamp(PLATEAU_SPAN_PER_M * Math.abs(gap), base, PLATEAU_MAX_BLEND_M); }

// Dämpfung am Ufer: Land knapp über dem Wasser wird nur so weit angehoben, dass der Meeresspiegel bleibt; unter Wasser gar nicht.
// Dicht am Weg (Kern + Rand) stützt der Weg das Gelände immer. `lift` = angehobene Höhe − ursprüngliche Höhe.
export function shoreFactor(hBase, lift, waterY, dMin, c = CORRIDOR) {
  if (lift <= 0) return 1;
  const shore = smooth(waterY + 0.05, waterY + 1.5 + 0.3 * lift, hBase);
  const support = 1 - smooth(c.core - 1, c.core + 5, dMin);
  // Höhenausgleich: Bei großer Anhebung (Weg bis ~72 m über Grund) darf das Ufer nicht dämpfen – sonst bräche der Hang am Strand als Steilwand ab
  const free = smooth(c.shoreFreeLift[0], c.shoreFreeLift[1], lift);
  return Math.max(mix(shore, 1, free), support);
}

// models: Kantenmodelle {count, xs, ys, hs} (hs wird live verändert und hier immer frisch gelesen).
// main (optional): das Hauptwegmodell der Insel (Standardroute, Band/Ring). Es zählt wie jede Kante als Korridormodell: Das Gelände
// des Anbieters liegt bei „Weg folgt Band“ auf der Grundhöhe (siehe `flatReferenceModel`), alle Anhebungen – auch die des Hauptwegs –
// kommen aus dem Korridor. So gibt es keinen Sprung an der Grenze, an der der nächste Wegpunkt von einem angehobenen zu einem
// flachen Wegstück wechselt (Höhenausgleich: der Weg kann bis zu ~72 m über der Grundhöhe liegen), und ein Abzweig zieht das Gelände
// am Küstenweg direkt neben der Weggabel nicht über bzw. unter den Weg.
export function createLiveCorridor(models, { waterY = 0, cell = CORRIDOR.cell, corridor = CORRIDOR, main = null } = {}) {
  if (main) models = models.concat([main]);
  const grid = new Map(), key = (cx, cy) => (cx + 8192) * 16384 + (cy + 8192), reach = corridor.core + corridor.maxSpan, R = Math.ceil(reach / cell);
  models.forEach((m, mi) => {
    for (let i = 0; i < m.count; i++) {
      const k = key(Math.floor(m.xs[i] / cell), Math.floor(m.ys[i] / cell)), l = grid.get(k);
      if (l) l.push(mi, i); else grid.set(k, [mi, i]);
    }
  });
  // Zellen, in deren Umkreis (R Zellen) überhaupt Weg liegt – alles andere wird mit einer Abfrage verworfen
  const halo = new Set();
  for (const k of grid.keys()) {
    const cx = Math.floor(k / 16384) - 8192, cy = (k % 16384) - 8192;
    for (let a = -R; a <= R; a++) for (let b = -R; b <= R; b++) halo.add(key(cx + a, cy + b));
  }
  const n = models.length, stamp = new Int32Array(n), bd2 = new Float64Array(n), bh = new Float64Array(n), used = [];
  let tick = 0;
  const out = { h: 0, w: 0, lift: 0 };

  // Angepasste Höhe am Kurspunkt (x, y); hBase = Gelände ohne Korridor. Ergebnis in out.h (Höhe), out.w (Abdeckung 0..1).
  function evalAt(x, y, hBase) {
    out.h = hBase; out.w = 0; out.lift = 0;
    const cx = Math.floor(x / cell), cy = Math.floor(y / cell);
    if (!halo.has(key(cx, cy))) return out;
    tick++; used.length = 0;
    for (let a = -R; a <= R; a++) for (let b = -R; b <= R; b++) {
      const l = grid.get(key(cx + a, cy + b));
      if (!l) continue;
      for (let q = 0; q < l.length; q += 2) {
        const mi = l[q], i = l[q + 1], m = models[mi];
        for (let j = Math.max(0, i - 1); j <= Math.min(i, m.count - 2); j++) {
          const dx = m.xs[j + 1] - m.xs[j], dy = m.ys[j + 1] - m.ys[j];
          const t = clamp(((x - m.xs[j]) * dx + (y - m.ys[j]) * dy) / (dx * dx + dy * dy || 1), 0, 1);
          const ex = x - m.xs[j] - t * dx, ey = y - m.ys[j] - t * dy, d2 = ex * ex + ey * ey;
          if (stamp[mi] !== tick) { stamp[mi] = tick; bd2[mi] = d2; bh[mi] = m.hs[j] + (m.hs[j + 1] - m.hs[j]) * t; used.push(mi); }
          else if (d2 < bd2[mi]) { bd2[mi] = d2; bh[mi] = m.hs[j] + (m.hs[j + 1] - m.hs[j]) * t; }
        }
      }
    }
    // Mehrere Wege: nach Nähe gewichtetes Mittel der Betthöhen (nahe am Weg bestimmt allein dieser Weg die Höhe, zwischen zwei
    // Wegen gibt es keinen Sprung); Abdeckung = 1 − Π(1 − w)
    let sumW = 0, sumWB = 0, none = 1, dMin = 1e9;
    for (const mi of used) {
      const d = Math.sqrt(bd2[mi]), bed = bh[mi] - corridor.bed, span = corridorSpan(bed - hBase, corridor);
      if (d >= corridor.core + span) continue;
      const w = 1 - smooth(corridor.core, corridor.core + span, d), q = w / ((0.5 + d) * (0.5 + d) * (0.5 + d));
      sumW += q; sumWB += q * bed; none *= 1 - w;
      if (d < dMin) dMin = d;
    }
    if (sumW <= 0) return out;
    const target = sumWB / sumW, lift = target - hBase;
    out.w = (1 - none) * shoreFactor(hBase, lift, waterY, dMin, corridor);
    out.lift = lift * out.w;
    out.h = hBase + out.lift;
    return out;
  }
  return { evalAt, reach, get size() { return n; } };
}

// Geländebasis für „Weg folgt Band“: das Wegmodell mit Grundhöhe als Wegbetthöhe (`ph`). Der Höhenanbieter formt Hügel, Strand und
// Küste um den Weg herum; würde er die live angehobene Weghöhe lesen, entstünden Steilwände (Küste fällt mit bis zu 42°, Sprung dort,
// wo der nächste Wegpunkt von einem angehobenen zu einem flachen Wegstück wechselt). Das Anheben übernimmt allein der Korridor.
export function flatReferenceModel(model) {
  const ref = Object.create(model);
  ref.nearest = (x, y, o) => { const r = model.nearest(x, y, o); if (r) r.ph = model.baseY; return r; };
  return ref;
}

// Hängt den Korridor an einen Höhenanbieter (Welt x, z; z = −y). Ohne Korridor bleibt der Anbieter unverändert.
// Der Farbwert-Bezug `ph` wird mitgeführt, damit angehobenes Gelände nicht wie hoher Fels eingefärbt wird.
export function applyLiveCorridor(provider, corridor) {
  if (!corridor) return provider;
  const base = provider.eval;
  provider.eval = (x, z, o) => {
    base(x, z, o);
    const r = corridor.evalAt(x, -z, o.h);
    if (r.lift !== 0) { o.h = r.h; o.ph += r.lift; }
  };
  return provider;
}
