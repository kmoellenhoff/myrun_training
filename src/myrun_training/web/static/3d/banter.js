// H13: Sprüche (Papagei) und Laufduell (Geisterkapitän). Reine Logik: bekommt Snapshots, erkennt Anlässe und wählt eigene
// Sprüche aus 3d/sprueche.js (Inhalt = sprueche.json). Reine Anzeige: kein Netz, keine Befehle, ohne three.js, keine Sprachausgabe.
// Das Duell wird durch Laufen beantwortet (Tempo halten), nicht durch Antworten.
import SPRUECHE from './sprueche.js';
import { baseEdgeId } from './edge-id.js';

export const FREQUENCY = Object.freeze({ selten: 90, normal: 45, oft: 20 });      // Mindestabstand zweier Sprüche in s
export const IMPORTANT_MIN_S = 8;           // wichtige Anlässe dürfen vordrängeln, aber nicht schneller als die Anzeigedauer
export const HYSTERESIS_M = 5;              // Überholen: Vorzeichenwechsel von gap_m erst jenseits von ±5 m
export const GAP_LEVELS_M = Object.freeze([25, 100, 250]);      // Schwellen für Vorsprung und Rückstand
export const GAP_RELEASE = 0.8;             // Schwelle gilt als unterschritten ab 80 % (gegen Flattern)
export const HARD_STEP_KMH = 0.5;           // Auftakt: Soll-Tempo mindestens so viel höher als im Schritt davor
export const HELD_TOLERANCE_KMH = 0.3;      // gehalten: Mittel ≥ Soll − 0,3
export const MIN_EVAL_S = 10;               // kürzere Messzeit im Intervall wird nicht bewertet
export const MAX_DT_S = 5;                  // größere Zeitsprünge zwischen Snapshots zählen nicht als Messzeit
export const PLACEHOLDERS = Object.freeze(['gap_m', 'gap_s', 'km', 'kmh']);
export const STADIUM_EDGE = /^stadion_/;    // Kanten des Stadions auf Klaus Island (H11c)
export const SUMMIT_EDGE = /^gipfel_b/;     // Gipfelabstieg: Betreten = oben an der Fächerpalmenhöhe angekommen
export const DEFAULT_SETTINGS = Object.freeze({ enabled: true, frequency: 'normal', captain: true });

export const SPEAKER = Object.freeze({
  start: 'papagei', km: 'papagei', finish: 'papagei', pause: 'papagei', resume: 'papagei', stadium: 'papagei', summit: 'papagei',
  crater: 'papagei', lava: 'papagei', lagoon_deck: 'papagei', dolphin_bay: 'papagei', bridge: 'papagei',
  ferry: 'papagei', mist_boat: 'papagei', fireflies: 'papagei', ghost_bay: 'papagei', beacon: 'papagei',
  ghost_overtaken_by_you: 'papagei', ghost_gap_shrinks: 'papagei', you_gap_grows: 'papagei',
  interval_start_hard: 'kapitaen', interval_held: 'kapitaen', interval_missed: 'kapitaen',
  ghost_overtakes_you: 'kapitaen', ghost_gap_grows: 'kapitaen', ghost_finished: 'kapitaen',
});
// Anlässe mit Geist (ohne aktiven Geist H12 gibt es sie nie)
export const GHOST_ONLY = Object.freeze(new Set(['interval_start_hard', 'interval_held', 'interval_missed', 'ghost_overtaken_by_you',
  'ghost_overtakes_you', 'ghost_gap_grows', 'ghost_gap_shrinks', 'you_gap_grows', 'ghost_finished']));
export const PRIORITY = Object.freeze({
  finish: 100, ghost_finished: 90, ghost_overtakes_you: 80, ghost_overtaken_by_you: 80, interval_start_hard: 70,
  stadium: 60, summit: 60, crater: 60, lava: 60, lagoon_deck: 60, dolphin_bay: 60, bridge: 60,
  ferry: 60, mist_boat: 60, fireflies: 60, ghost_bay: 60, beacon: 60, interval_held: 55, interval_missed: 55, start: 50, ghost_gap_grows: 40, ghost_gap_shrinks: 40,
  you_gap_grows: 40, km: 30,
  pause: 20, resume: 20,
});
export const IMPORTANT = Object.freeze(new Set(['start', 'finish', 'ghost_finished', 'ghost_overtakes_you', 'ghost_overtaken_by_you', 'interval_start_hard']));

// ------------------------------------------------------------------ Hilfen
const finite = (v) => (typeof v === 'number' && Number.isFinite(v) ? v : null);

export function hashSeed(text) {      // FNV-1a, 32 Bit
  let x = 2166136261;
  for (const ch of String(text)) { x ^= ch.codePointAt(0); x = Math.imul(x, 16777619) >>> 0; }
  return x >>> 0;
}
export function mulberry32(seed) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6D2B79F5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}
export const needs = (text) => [...String(text).matchAll(/\{(\w+)\}/g)].map((m) => m[1]);
export const fill = (text, vars) => String(text).replace(/\{(\w+)\}/g, (_, k) => (vars && vars[k] != null ? String(vars[k]) : ''));
const usable = (text, vars) => needs(text).every((k) => vars && vars[k] != null);

// Mischstapel einer Kategorie: jeder Text kommt einmal, erst dann wird neu gemischt (nie derselbe zweimal hintereinander)
export function createDeck(texts, rng) {
  let order = [], last = null;
  const refill = () => {
    order = [...texts];
    for (let i = order.length - 1; i > 0; i--) { const j = Math.floor(rng() * (i + 1)); [order[i], order[j]] = [order[j], order[i]]; }
    if (order.length > 1 && order[0] === last) [order[0], order[1]] = [order[1], order[0]];
  };
  return {
    draw(vars) {
      for (let pass = 0; pass < 2; pass++) {
        if (!order.length) refill();
        const i = order.findIndex((t) => usable(t, vars));
        if (i >= 0) { const [t] = order.splice(i, 1); last = t; return t; }
        refill();
      }
      return null;
    },
    get remaining() { return order.length; },
  };
}

// Für die Logik relevante Felder des Snapshots (alles optional)
export function extract(snap) {
  const s3 = (snap && snap.scene3d) || {}, step = (snap && snap.current_step) || {}, tel = (snap && snap.telemetry) || {};
  const g = snap && snap.ghost;
  return {
    state: (snap && snap.state) || '',
    dist: finite(snap && snap.distance_m) ?? finite(tel.distance_m),
    elapsed: finite(snap && snap.elapsed_s),
    stepIndex: finite(snap && snap.step_index),
    target: step.target_speed ? finite(step.target_speed.kmh) : null,
    meas: finite(tel.speed_meas_kmh),
    ghost: g && finite(g.gap_m) != null ? { gap: g.gap_m, gapS: finite(g.gap_s), finished: !!g.finished } : null,
    edge: typeof s3.edge_id === 'string' ? s3.edge_id : null,
    island: s3.island || (typeof s3.course_id === 'string' ? s3.course_id.replace(/_archipel$/, '').replace(/_follow$/, '') : null),
    transfer: s3.transfer && typeof s3.transfer.id === 'string' ? s3.transfer.id : null,
  };
}

export const kmCrossed = (a, b) => a != null && b != null && b > a && b - a < 1000 && Math.floor(b / 1000) > Math.floor(a / 1000);
export function gapLevel(absGap, level = 0) {      // Stufe 0…3 mit Hysterese
  let l = level;
  while (l < GAP_LEVELS_M.length && absGap >= GAP_LEVELS_M[l]) l++;
  while (l > 0 && absGap < GAP_LEVELS_M[l - 1] * GAP_RELEASE) l--;
  return l;
}

// Zusammenhängende Kanten gelten als eine Passage; Überfahrten behalten ihre ID beim Inselwechsel.
const TRANSFERS = Object.freeze({
  bridge: new Set(['bruecke_klaus_island_lagunen_atoll', 'bruecke_lagunen_atoll_klaus_island']),
  ferry: new Set(['faehre_klaus_island_vulkaninsel', 'faehre_vulkaninsel_klaus_island']),
  mist_boat: new Set(['nebelboot_klaus_island_nebelinsel', 'nebelboot_nebelinsel_klaus_island']),
});
function places(c) {
  const inEdges = (island, edges) => c.island === island && edges.includes(baseEdgeId(c.edge));
  return {
    crater: inEdges('vulkaninsel', ['rim_kurz', 'rim_voll']),
    lava: inEdges('vulkaninsel', ['lava_a', 'lava_b']),
    lagoon_deck: inEdges('lagunen_atoll', ['steg_nord', 'steg_sued']),
    dolphin_bay: inEdges('lagunen_atoll', ['ring_5']),
    fireflies: inEdges('nebelinsel', ['wald_b']),
    ghost_bay: inEdges('nebelinsel', ['kueste_5']),
    beacon: inEdges('nebelinsel', ['feuer_b']),
    bridge: TRANSFERS.bridge.has(c.transfer), ferry: TRANSFERS.ferry.has(c.transfer),
    mist_boat: TRANSFERS.mist_boat.has(c.transfer),
  };
}

// Ausgangslage aus dem ersten Snapshot (setzt nur den Stand, löst nichts aus – kein Nachholen nach Neuladen)
function baseline(c) {
  const side = c.ghost ? (c.ghost.gap > HYSTERESIS_M ? 1 : c.ghost.gap < -HYSTERESIS_M ? -1 : 0) : 0;
  return {
    state: c.state, dist: c.dist, elapsed: c.elapsed, stepIndex: c.stepIndex, target: c.target, duel: null,
    side, level: c.ghost && c.ghost.gap < 0 ? gapLevel(-c.ghost.gap) : 0,
    leadLevel: c.ghost && c.ghost.gap > 0 ? gapLevel(c.ghost.gap) : 0, ghostFinished: !!(c.ghost && c.ghost.finished),
    places: places(c),
    inStadium: !!(c.edge && STADIUM_EDGE.test(c.edge)), inSummit: !!(c.edge && SUMMIT_EDGE.test(c.edge)),
  };
}

// ------------------------------------------------------------------ Hauptobjekt
export function createBanter({ seed = 'lauf', settings = {}, texts = SPRUECHE } = {}) {
  let cfg = { ...DEFAULT_SETTINGS, ...settings };
  let decks = new Map(), seedText = String(seed), st = null, lastAt = -Infinity, last = null;
  const cats = texts.categories || texts;

  function draw(cat, vars) {
    if (!decks.has(cat)) decks.set(cat, createDeck(cats[cat] || [], mulberry32(hashSeed(`${seedText}|${cat}`))));
    return decks.get(cat).draw(vars);
  }

  // Anlässe zwischen dem alten Stand und dem neuen Snapshot; aktualisiert den Stand
  function detect(c) {
    const ev = [];
    const p = st, running = c.state === 'running', wasRunning = p.state === 'running';
    // Zustand
    if (running && (p.state === 'ready' || p.state === 'starting')) ev.push({ cat: 'start' });
    if (c.state === 'paused' && p.state !== 'paused') ev.push({ cat: 'pause' });
    if (running && (p.state === 'paused' || p.state === 'resuming')) ev.push({ cat: 'resume' });
    if (c.state === 'finished' && !['finished', 'aborted', 'idle', 'ready'].includes(p.state)) ev.push({ cat: 'finish' });
    // volle Kilometer
    if (running && kmCrossed(p.dist, c.dist)) ev.push({ cat: 'km', vars: { km: Math.floor(c.dist / 1000) } });
    // Intervalle und Duell
    const dt = c.elapsed != null && p.elapsed != null ? c.elapsed - p.elapsed : 0;
    if (p.duel && running && wasRunning && c.stepIndex === p.stepIndex && c.meas != null && dt > 0 && dt <= MAX_DT_S) { p.duel.sum += c.meas * dt; p.duel.s += dt; }
    if (c.stepIndex != null && p.stepIndex != null && c.stepIndex !== p.stepIndex) {
      if (p.duel && c.state !== 'finished') {
        if (p.duel.s >= MIN_EVAL_S) {
          const mean = p.duel.sum / p.duel.s;
          ev.push({ cat: mean >= p.duel.target - HELD_TOLERANCE_KMH ? 'interval_held' : 'interval_missed' });
        }
      }
      p.duel = null;
      if (running && c.target != null && p.target != null && c.target >= p.target + HARD_STEP_KMH) {
        p.duel = { target: c.target, sum: 0, s: 0 };
        ev.push({ cat: 'interval_start_hard', vars: { kmh: String(Math.round(c.target * 10) / 10).replace('.', ',') } });
      }
    }
    // Geist
    if (c.ghost) {
      const g = c.ghost, vars = { gap_m: Math.round(Math.abs(g.gap)), gap_s: g.gapS != null ? Math.round(Math.abs(g.gapS)) : null };
      if (running) {
        if (g.gap > HYSTERESIS_M) { if (p.side === -1) ev.push({ cat: 'ghost_overtaken_by_you', vars }); p.side = 1; }
        else if (g.gap < -HYSTERESIS_M) { if (p.side === 1) ev.push({ cat: 'ghost_overtakes_you', vars }); p.side = -1; }
        const level = g.gap < 0 ? gapLevel(-g.gap, p.level) : 0;
        if (g.gap < 0 && p.side === -1) {
          if (level > p.level) ev.push({ cat: 'ghost_gap_grows', vars });
          else if (level < p.level) ev.push({ cat: 'ghost_gap_shrinks', vars });
        }
        p.level = level;
        const leadLevel = gapLevel(g.gap, p.leadLevel);
        if (leadLevel > p.leadLevel) ev.push({ cat: 'you_gap_grows', vars });
        p.leadLevel = leadLevel;
      }
      if (g.finished && !p.ghostFinished) ev.push({ cat: 'ghost_finished', vars });
      p.ghostFinished = g.finished;
    }
    // Orte (je Passage einmal: erst nach dem Verlassen der Kante wieder möglich)
    const inSt = !!(c.edge && STADIUM_EDGE.test(c.edge)), inSu = !!(c.edge && SUMMIT_EDGE.test(c.edge));
    if (inSt && !p.inStadium) ev.push({ cat: 'stadium' });
    if (inSu && !p.inSummit) ev.push({ cat: 'summit' });
    p.inStadium = inSt; p.inSummit = inSu;
    const currentPlaces = places(c);
    for (const cat of Object.keys(currentPlaces)) if (currentPlaces[cat] && !p.places[cat]) ev.push({ cat });
    p.places = currentPlaces;
    p.state = c.state; p.dist = c.dist; p.elapsed = c.elapsed; p.stepIndex = c.stepIndex; p.target = c.target;
    return ev;
  }

  return {
    // Gibt höchstens einen Spruch {category, speaker, text, important, at} zurück oder null.
    onSnapshot(snap, nowMs = Date.now()) {
      if (!snap) return null;
      const c = extract(snap);
      const newRun = st && ((c.dist != null && st.dist != null && c.dist < st.dist - 50)
        || (c.elapsed != null && st.elapsed != null && c.elapsed < st.elapsed - 5) || c.state === 'idle' || c.state === 'ready');
      if (!st || newRun) { st = baseline(c); return null; }
      const events = detect(c);
      if (!cfg.enabled || !events.length) return null;
      const captain = !!(c.ghost && cfg.captain);
      const ok = events.filter((e) => {
        if (GHOST_ONLY.has(e.cat) && !c.ghost) return false;
        return SPEAKER[e.cat] !== 'kapitaen' || captain;
      }).sort((a, b) => PRIORITY[b.cat] - PRIORITY[a.cat]);
      for (const e of ok) {
        const important = IMPORTANT.has(e.cat);
        const gap = (important ? IMPORTANT_MIN_S : FREQUENCY[cfg.frequency] || FREQUENCY.normal) * 1000;
        if (nowMs - lastAt < gap) continue;
        const raw = draw(e.cat, e.vars);
        if (raw == null) continue;
        lastAt = nowMs;
        last = { category: e.cat, speaker: SPEAKER[e.cat], text: fill(raw, e.vars), important, at: nowMs };
        return last;
      }
      return null;
    },
    setSettings(patch) { cfg = { ...cfg, ...patch }; },
    getSettings() { return { ...cfg }; },
    rebase() { st = null; },                                   // nächster Snapshot setzt nur den Stand (Seitenwechsel)
    reseed(s) { seedText = String(s); decks = new Map(); },    // neue Mischfolge (neuer Lauf)
    get last() { return last; },
  };
}
