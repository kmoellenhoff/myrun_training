// H14: Schatzkarte, Abzeichen und Gummiente – reine Anzeigelogik (ohne DOM, ohne Netz, ohne three.js).
// Die verbindliche Auswertung macht der Server (badges.py); hier nur: Symbole (Formen), Stärke der Wege auf der Schatzkarte,
// Erkennung „Gummiente passiert“ für die Einblendung im Lauf und Textbausteine. Eigene schlichte Formen, keine fremden Grafiken.

export const DUCK_RADIUS_M = 15;            // wie der Server: bis auf 15 m herangekommen
export const GOLDEN = 'goldene_truhe';
export const DUCK = 'gummiente';

// ------------------------------------------------------------------ Symbole (viewBox 0 0 32 32; Farben als Zeichenketten)
const INK = '#2b1a0c', GOLD = '#f2b632', WOOD = '#8d5524', SEA = '#2c8aa8', SAND = '#e3c88f', STONE = '#9e9e9e', LEAF = '#4d9b4a';
const P = (d, fill, stroke = INK, sw = 1.4) => ({ t: 'path', d, fill, stroke, sw });
const C = (cx, cy, r, fill, stroke = INK, sw = 1.4) => ({ t: 'circle', cx, cy, r, fill, stroke, sw });
const R = (x, y, w, h, rx, fill, stroke = INK, sw = 1.4) => ({ t: 'rect', x, y, w, h, rx, fill, stroke, sw });

export const ICONS = Object.freeze({
  truhe: [R(4, 12, 24, 15, 2, WOOD), P('M4 14 Q4 5 16 5 Q28 5 28 14 Z', '#a8682e'), P('M4 17 H28', 'none', GOLD, 2.4), R(13, 15, 6, 7, 1.5, GOLD)],
  truhe_gold: [R(4, 12, 24, 15, 2, '#d99a1b', '#5a3a00'), P('M4 14 Q4 5 16 5 Q28 5 28 14 Z', '#f6c84a', '#5a3a00'), P('M4 17 H28', 'none', '#fff3b0', 2.4),
    R(13, 15, 6, 7, 1.5, '#fff3b0', '#5a3a00'), P('M16 0 L17.4 3 L20.6 3.4 L18.2 5.5 L18.9 8.7 L16 7.1 L13.1 8.7 L13.8 5.5 L11.4 3.4 L14.6 3 Z', '#fff3b0', '#5a3a00', 0.8)],
  ente: [P('M5 21 Q4 12 12 11 Q13 5 19 6 Q24 7 22 13 Q28 14 27 20 Q24 27 14 27 Q7 27 5 21 Z', '#ffd60a'), C(19.5, 9.5, 0.9, INK, INK, 0.2),
    P('M22 9 L29 11 L22 13 Z', '#ff8c00'), P('M9 20 Q14 24 20 20', 'none', '#d8a500', 1.6)],
  gipfel: [P('M2 27 L13 7 L19 17 L23 11 L30 27 Z', STONE), P('M13 7 L10.5 11.8 L13 10.5 L15 12 Z', '#fff'), P('M23 11 L21 14.5 L23 13.6 L25 15 Z', '#fff'), C(26, 6, 2.5, '#ffd23f', '#a67c00', 1)],
  leuchtturm: [P('M10 28 L12.5 11 H19.5 L22 28 Z', '#f3f3f3'), P('M11.4 19 H20.6 L21.2 23 H10.8 Z', '#d62828', 'none', 0), P('M11 11 H21 V8 H11 Z', '#444'), P('M12 8 L16 3 L20 8 Z', '#d62828'),
    P('M4 8 L9 9.5 M28 8 L23 9.5', 'none', '#ffd23f', 1.8)],
  dorf: [P('M3 27 V16 L12 8 L21 16 V27 Z', '#d9b27c'), P('M1.5 17 L12 6 L22.5 17', 'none', '#7a4a21', 2.2), R(9, 19, 6, 8, 1, WOOD), P('M24 27 V19 L29 14 L31 19 V27 Z', '#caa56c'), P('M23 16 L29 11', 'none', '#7a4a21', 1.6)],
  riff: [P('M1 22 Q6 18 11 22 T21 22 T31 22 V28 H1 Z', SEA), P('M5 20 L12 11 L14 13 L8 22 Z', '#b08457'), P('M17 22 L24 9 L26.5 10.5 L21 24 Z', '#c19a6b'), P('M2 25 Q7 22 12 25 T22 25 T30 25', 'none', '#fff', 1.2)],
  tribuene: [{ t: 'ellipse', cx: 16, cy: 17, rx: 14, ry: 9, fill: '#e0603c', stroke: INK, sw: 1.4 }, { t: 'ellipse', cx: 16, cy: 17, rx: 9.5, ry: 5.2, fill: LEAF, stroke: INK, sw: 1.2 },
    P('M12 15 H20 M11 17 H21 M12 19 H20', 'none', '#fff', 1)],
  // H16b: Vulkaninsel
  krater: [P('M2 28 L11 12 H21 L30 28 Z', '#5a4a4a'), P('M11 12 L13.5 9.6 H18.5 L21 12 Z', '#2a2224'), C(16, 10.6, 2.4, '#ff7a1a', '#a03800', 0.8),
    P('M15.4 7 Q11.5 3.5 15.8 1.2 Q20.5 3 17 7', 'none', '#8f8a8a', 1.7), P('M5 25 L8 20 M27 25 L24 20', 'none', '#ff7a1a', 1.4)],
  lava: [P('M2 28 V17 L8 13 L13 17 L19 11 L25 16 L30 14 V28 Z', '#2a2224'), P('M5 24 L11 21.5 L15 25 L21 21 L27 24', 'none', '#ff6a14', 2.2),
    P('M16 5 Q12 10 16 12 Q20 10 16 5 Z', '#ff8a1c', '#a03800', 0.9)],
  strecke: [P('M4 24 Q10 8 16 16 T28 8', 'none', WOOD, 3.4), P('M4 24 Q10 8 16 16 T28 8', 'none', SAND, 1.8), C(4, 24, 2.6, '#3ddc97'), P('M26 4 L26 12', 'none', INK, 1.6), P('M26 4 H31 L29.5 6.5 L31 9 H26', '#e5201b')],
  lorbeer: [P('M16 28 V20', 'none', INK, 1.6), P('M15 24 Q5 22 5 11 Q13 12 15 24 Z', LEAF), P('M17 24 Q27 22 27 11 Q19 12 17 24 Z', LEAF), C(16, 12, 5, GOLD)],
  geist: [P('M6 28 V13 Q6 3 16 3 Q26 3 26 13 V28 L22 24.5 L19 28 L16 24.5 L13 28 L10 24.5 Z', '#f4f8ff', '#5a6a8a'), C(12.2, 13, 2, INK, INK, 0.2), C(19.8, 13, 2, INK, INK, 0.2), P('M13.5 19 Q16 21 18.5 19', 'none', INK, 1.4)],
  duell: [P('M5 5 L21 21', 'none', '#cfd6dd', 3.2), P('M27 5 L11 21', 'none', '#cfd6dd', 3.2), P('M5 5 L21 21', 'none', INK, 0.8), P('M27 5 L11 21', 'none', INK, 0.8), P('M20 19 L25 24 M12 19 L7 24', 'none', WOOD, 3.2), C(26.5, 25.5, 2, GOLD), C(5.5, 25.5, 2, GOLD)],
  kompass: [C(16, 16, 12, '#f6ead0'), C(16, 16, 12, 'none', INK, 1.6), P('M16 6 L19.5 16 L16 26 L12.5 16 Z', '#e5201b'), P('M16 6 L19.5 16 L16 16 Z', '#fff'), C(16, 16, 1.6, INK, INK, 0.2)],
  faehre: [P('M3 20 L29 20 L25 27 L7 27 Z', '#f2efe6', INK, 1.4), P('M3 20 L29 20 L28 22 L4 22 Z', '#c4372c'), P('M10 20 V12 L18 8 L22 20 Z', '#8fc3d9', INK, 1.2), P('M3 29 Q9 27 15 29 T29 29', 'none', '#2f7fa8', 1.6)],
  // Lagunen-Atoll
  delfin: [P('M3 22 Q4 11 14 9 Q18 5 22 7 Q20 9 20.5 11 Q27 12 29 8 Q29 17 22 20 Q17 23 11 23 Q7 24 3 22 Z', '#7fb6d6', '#1d4f6b'), C(21.2, 10.6, 0.9, INK, INK, 0.2),
    P('M5 24.5 Q10 22.5 15 24.5 T26 24.5', 'none', '#2f9fb8', 1.6), P('M12 9 L14.5 4.5 L16 9 Z', '#5d9cc0', '#1d4f6b', 1)],
  steg: [P('M1 22 Q8 19 16 22 T31 22 V29 H1 Z', '#4cc3c8'), R(2, 15, 28, 4, 1, '#c89b62', '#6b4620'), P('M5 19 V27 M12 19 V27 M19 19 V27 M26 19 V27', 'none', '#6b4620', 2.2), P('M7 15 V11 M15 15 V11 M23 15 V11 M7 11 H23', 'none', '#6b4620', 1.2)],
  sandbank: [P('M1 22 Q8 19 16 22 T31 22 V29 H1 Z', '#4cc3c8'), P('M6 22 Q16 12 26 22 Z', '#f1dfae', '#b08a44'), P('M16 15 V9 M16 9 Q12 8 10 11 M16 9 Q20 8 22 11', 'none', LEAF, 1.8)],
  pfahl: [P('M5 14 L16 6 L27 14 Z', '#c89b62', '#6b4620'), R(7, 14, 18, 7, 1, '#e8cf9b', '#6b4620'), R(14, 16, 4, 5, 0.6, '#6b4620', '#6b4620', 0.6), P('M9 21 V28 M16 21 V28 M23 21 V28', 'none', '#6b4620', 2.2), P('M2 28 Q8 26 16 28 T30 28', 'none', '#2f9fb8', 1.6)],
  bruecke: [P('M1 24 Q8 21 16 24 T31 24 V29 H1 Z', '#4cc3c8'), P('M2 20 Q16 6 30 20', 'none', '#6b4620', 2.6), R(2, 19, 28, 3, 1, '#c89b62', '#6b4620'), P('M8 19 V13 M16 19 V9 M24 19 V13', 'none', '#6b4620', 1.4)],
  // Nebelinsel
  kapelle: [P('M5 28 V13 L16 4 L27 13 V28 Z', '#8a93a0'), P('M12 28 V19 Q16 14 20 19 V28 Z', '#1d2430'), P('M16 1 V6 M14 3 H18', 'none', INK, 1.4), P('M5 13 L16 4 L27 13', 'none', '#3f6a53', 1.6)],
  feuer: [P('M10 28 L12.5 12 H19.5 L22 28 Z', '#9aa3b0'), P('M11 12 H21 V9 H11 Z', '#444'), P('M16 2 Q11 7 13.5 9 Q16 8 18.5 9 Q21 7 16 2 Z', '#ff9a2e', '#a03800', 0.9), P('M3 8 L9 9 M29 8 L23 9', 'none', '#ffd23f', 1.8)],
  gluehwuermchen: [C(9, 20, 2, '#d8ff7a', '#6a8a1a', 0.8), C(20, 12, 2.4, '#fff0a0', '#a08a1a', 0.8), C(24, 23, 1.8, '#d8ff7a', '#6a8a1a', 0.8), C(14, 8, 1.6, '#fff0a0', '#a08a1a', 0.8), P('M2 29 Q10 25 16 29 T30 28', 'none', '#2f6652', 1.6)],
  geisterschiff: [P('M3 22 L29 22 L24 28 L8 28 Z', '#a9c4de', '#4a6a8a'), P('M16 22 V4 M16 5 L25 15 H16 M16 8 L8 17 H16', '#e8f4ff', '#4a6a8a', 1.1), C(12, 14, 1.2, '#cffff0', '#4a6a8a', 0.4)],
  nebelboot: [P('M4 22 Q16 29 28 22 L25 20 H7 Z', '#6b5440'), P('M16 20 V8', 'none', INK, 1.4), R(13.5, 8, 5, 6, 1, '#ffd592', INK, 1.1), P('M2 14 Q8 11 14 14 M18 16 Q24 13 30 16', 'none', '#b9cdee', 1.6)],
  karte: [P('M3 8 L11 5 L21 9 L29 6 V24 L21 27 L11 23 L3 26 Z', '#f0dcae'), P('M11 5 V23 M21 9 V27', 'none', '#b08457', 1), P('M7 18 Q12 12 17 17 T25 13', 'none', '#e5201b', 1.6), P('M22 20 L26 24 M26 20 L22 24', 'none', '#e5201b', 2)],
});
export const ICON_NAMES = Object.freeze(Object.keys(ICONS));
export const iconOf = (name) => ICONS[name] || ICONS.truhe;

// ------------------------------------------------------------------ Schatzkarte: Stärke der gelaufenen Wege
// 0 Passagen = Nebel (gestrichelt, blass); je häufiger, desto kräftiger und breiter.
export function passageTier(count) {
  const n = Number(count) || 0;
  return n <= 0 ? 0 : n === 1 ? 1 : n <= 3 ? 2 : n <= 9 ? 3 : 4;
}
const TIERS = [
  { fog: true, opacity: 0.55, width: 2.2, dash: '5 7' },
  { fog: false, opacity: 0.62, width: 3.4, dash: null },
  { fog: false, opacity: 0.78, width: 4.2, dash: null },
  { fog: false, opacity: 0.92, width: 5.2, dash: null },
  { fog: false, opacity: 1, width: 6.2, dash: null },
];
export const edgeStyle = (count) => ({ ...TIERS[passageTier(count)], tier: passageTier(count) });

// Stil je Kante aus der Server-Antwort (course.edges = {id: {count, first}}) für alle Kanten des Modells
export function edgeStyles(edgeIds, passes) {
  const out = {};
  for (const id of edgeIds) out[id] = edgeStyle(passes && passes[id] ? passes[id].count : 0);
  return out;
}

// ------------------------------------------------------------------ Texte
export const fmtPct = (v) => `${(Math.round(Number(v) * 10) / 10).toFixed(1).replace('.', ',')} %`;
export function coverageText(c, sport = 'run') {
  if (!c) return '';
  return `${fmtPct(c.coverage_pct)} des Wegenetzes ${sport === 'bike' ? 'gefahren' : 'gelaufen'}`;
}
export function dateDe(iso) {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(iso || ''));
  return m ? `${m[3]}.${m[2]}.${m[1]}` : '';
}
export const earnedCount = (badges) => (badges || []).filter((b) => b.earned).length;
export function groupBadges(badges, groups) {
  const out = [];
  for (const g of groups && groups.length ? groups : [...new Set((badges || []).map((b) => b.group))]) {
    const list = (badges || []).filter((b) => b.group === g);
    if (list.length) out.push({ group: g, badges: list, earned: earnedCount(list) });
  }
  return out;
}
export const hasGolden = (ids) => Array.isArray(ids) && ids.includes(GOLDEN);
export const badgeTitle = (b) => (b.earned ? `${b.name} – ${b.description}${b.date ? ` (${dateDe(b.date)}${b.count > 1 ? `, ${b.count}×` : ''})` : ''}` : `${b.name} – ${b.description}`);

// ------------------------------------------------------------------ Gummiente im Lauf (nur Anzeige)
// Lage der Ente im Kurs: nächster Punkt des Wegenetzes zum Objekt `duck` → { edge_id, offset_m } oder null.
export function duckSpot(course) {
  const net = course && course.network;
  const duck = course && course.scenery && (course.scenery.objects || []).find((o) => o.type === 'duck');
  if (!net || !duck) return null;
  let best = null;
  for (const e of net.edges || []) {
    if (e.reverse_of) continue;
    const pts = e.path || [];
    let acc = 0;
    for (let i = 1; i < pts.length; i++) {
      const [ax, ay] = pts[i - 1], [bx, by] = pts[i], seg = Math.hypot(bx - ax, by - ay);
      if (seg > 0) {
        const t = Math.max(0, Math.min(1, ((duck.x - ax) * (bx - ax) + (duck.y - ay) * (by - ay)) / (seg * seg)));
        const d = Math.hypot(duck.x - (ax + (bx - ax) * t), duck.y - (ay + (by - ay) * t));
        if (!best || d < best.d) best = { d, edge_id: e.id, offset_m: acc + t * seg };
      }
      acc += seg;
    }
  }
  return best ? { edge_id: best.edge_id, offset_m: Math.round(best.offset_m * 10) / 10, length_m: net.edges.find(e => e.id === best.edge_id).length_m } : null;
}

// Meldet einmal je Lauf (`key`), wenn die Figur an der Ente vorbeikommt: auf der Kante des Fundorts innerhalb von ±15 m.
// Ein Wechsel des Laufs (key) oder rückläufige Distanz setzt zurück. Wer die Seite mittendrin öffnet, bekommt keine nachträgliche Meldung.
export function createDuckWatcher(spot, radius = DUCK_RADIUS_M) {
  let key = null, done = false, last = null;
  return {
    reset() { key = null; done = false; last = null; },
    update(snap, runKey = '') {
      const sc = snap && snap.scene3d;
      if (!spot || !sc || sc.edge_id == null || !Number.isFinite(sc.edge_offset_m)) return false;
      const dist = Number.isFinite(sc.route_distance_m) ? sc.route_distance_m : null;
      if (runKey !== key || (dist != null && last != null && dist < last - 1)) { key = runKey; done = false; }
      last = dist;
      if (done || snap.state !== 'running') return false;
      if ((sc.edge_id === spot.edge_id && Math.abs(sc.edge_offset_m - spot.offset_m) <= radius) ||
          (sc.edge_id === `${spot.edge_id}~r` && Number.isFinite(spot.length_m) && Math.abs(spot.length_m - sc.edge_offset_m - spot.offset_m) <= radius)) { done = true; return true; }
      return false;
    },
    get found() { return done; },
  };
}
