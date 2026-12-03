// Mitläufer (Bots): reine Rechenlogik ohne three.js (in Node testbar). Reine Anzeige, sendet nichts an das Laufband.
// Alle Zufallswerte kommen aus einem Seed (load_id), damit ein Neuladen der Seite dieselben Bots an derselben Stelle zeigt.
// Tempo-Modell: Der Bot läuft mit dem Tempo des Läufers mal Verhältnis r(D); D = Trainingsdistanz.
//   r(D) = factor + Σ amp·2π/len·cos(2πD/len + φ)   (zwei Sinusterme, zusammen höchstens ±0,10)
//   Abstand Folger → Läufer: gap(D) = start + (factor−1)·D + Σ amp·(sin(2πD/len + φ) − sin φ)   (+ = vor dir)

export const LEVELS = Object.freeze({
  off: { follow: 0, roam: 0 },
  few: { follow: 3, roam: 0 },
  medium: { follow: 4, roam: 2 },
  many: { follow: 4, roam: 8 },
});
export const LEVEL_NAMES = Object.freeze(Object.keys(LEVELS));
export const LEVEL_RANK = Object.freeze({ off: 0, few: 1, medium: 2, many: 3 });
export const LEVEL_LABEL = Object.freeze({ off: 'Aus', few: 'Wenige (3)', medium: 'Mittel (6)', many: 'Viele (12)' });
export const normalizeLevel = (v) => (LEVEL_NAMES.includes(v) ? v : 'off');
export const botCount = (level) => { const l = LEVELS[normalizeLevel(level)]; return l.follow + l.roam; };

// ---------- Zufall ----------
export function hashString(s) {
  let h = 1779033703 ^ String(s).length;
  for (let i = 0; i < s.length; i++) { h = Math.imul(h ^ s.charCodeAt(i), 3432918353); h = (h << 13) | (h >>> 19); }
  h = Math.imul(h ^ (h >>> 16), 2246822507); h = Math.imul(h ^ (h >>> 13), 3266489909);
  return (h ^ (h >>> 16)) >>> 0;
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
export const rngFor = (key) => mulberry32(hashString(String(key)));

// ---------- Namen (frei erfundene Fantasienamen je Insel; keine Figuren aus Spielen, Filmen oder Büchern, keine realen Personen) ----------
export const NAME_LISTS = Object.freeze({
  tropical: ['Käpt’n Rumbart', 'Einauge Jolle', 'Smutje Pökel', 'Enterhaken-Ella', 'Bootsfrau Krake', 'Flaschenpost-Fiete',
    'Kombüsen-Kalle', 'Segelflicker Sven', 'Möwen-Mathilde', 'Kielholer Knut', 'Salzbart Sören', 'Rahnen-Rieke',
    'Teerjacke Tjark', 'Bugspriet-Britta', 'Muschelkoch Mirko'],
  volcano: ['Glutfuß', 'Aschen-Marie', 'Lava-Lasse', 'Schlacken-Schorsch', 'Funken-Frieda', 'Krater-Karl', 'Magma-Mona',
    'Rauchzeichen-Rolf', 'Basalt-Berta', 'Bimsstein-Bernd', 'Feuerschlucker Fynn', 'Schwefel-Sieglinde', 'Tuff-Tilda',
    'Glut-Gesa', 'Brodel-Bruno'],
  lagoon: ['Korallen-Kira', 'Muschel-Mo', 'Perlentaucher Pit', 'Tang-Tilly', 'Riff-Rainer', 'Gezeiten-Gesine',
    'Seesternchen Sue', 'Algen-Alfons', 'Lagunen-Lotte', 'Brandungs-Bodo', 'Schnorchel-Sonja', 'Seepferd-Silke',
    'Atoll-Arne', 'Flossen-Fabi', 'Wellen-Wiebke'],
  nebel: ['Laternen-Lene', 'Irrlicht Ivo', 'Dunst-Dörte', 'Nebelhorn-Norbert', 'Moos-Mirte', 'Dämmer-Dagmar', 'Schleier-Silas',
    'Tau-Tamme', 'Birken-Bruno', 'Raunacht-Rosa', 'Nieselprinz Nils', 'Glimmer-Greta', 'Flüster-Wibke', 'Hohlweg-Hinrich',
    'Grau-Gundel'],
  stadium: ['Sprint-Sepp', 'Rundenzähler Rudi', 'Zielband-Zora', 'Startblock-Svenja', 'Schweißband-Susi', 'Staffelholz-Stefan',
    'Tempo-Tanja', 'Endspurt-Egon', 'Kurven-Kalle', 'Ausdauer-Ada', 'Bahn-Berti', 'Stoppuhr-Steffi', 'Windschatten-Wolf',
    'Pace-Pauline', 'Laufschuh-Lutz'],
  default: ['Trab-Toni', 'Dauerlauf-Dora', 'Schritt-Schorsch', 'Hügel-Hilde', 'Waldweg-Walter', 'Intervall-Ines', 'Tempo-Tim',
    'Pulsuhr-Paula', 'Kilometer-Kurt', 'Gegenwind-Gitte', 'Steigungs-Siggi', 'Flachland-Flo', 'Trinkpause-Trude',
    'Laufband-Lars', 'Regenjacke-Rita'],
});
// Zeichenfolgen, die in keinem Namen vorkommen dürfen (bekannte Spiele, Filme, Bücher; Test in bots_model.test.mjs)
export const FORBIDDEN_NAME_PARTS = Object.freeze(['guybrush', 'lechuck', 'elaine', 'stan', 'murray', 'toothrot', 'sparrow', 'silver',
  'blaubär', 'blaubaer', 'hook', 'monkey', 'threepwood', 'marley', 'herman', 'long john']);

// Insel-Schlüssel aus Kurs-ID bzw. scenery.theme
export function themeKeyFor(courseId, theme = null) {
  const id = String(courseId || '').toLowerCase();
  if (id.startsWith('klaus_island')) return 'tropical';
  if (id.startsWith('vulkan')) return 'volcano';
  if (id.startsWith('lagun')) return 'lagoon';
  if (id.startsWith('nebel')) return 'nebel';
  if (id.startsWith('track_400')) return 'stadium';
  const t = { tropical: 'tropical', volcano: 'volcano', lagoon: 'lagoon', nebel: 'nebel', stadium: 'stadium' }[theme];
  return t && id ? t : 'default';
}
// Namen deterministisch aus dem Seed, ohne Doppelungen
export function namesFor(themeKey, seedKey, count) {
  const list = (NAME_LISTS[themeKey] || NAME_LISTS.default).slice();
  const r = rngFor(`names:${themeKey}:${seedKey}`);
  for (let i = list.length - 1; i > 0; i--) { const j = Math.floor(r() * (i + 1)); [list[i], list[j]] = [list[j], list[i]]; }
  return list.slice(0, Math.min(count, list.length));
}

// ---------- Plan ----------
const FOLLOW_FEW = { factor: [1.035, 1.0, 0.965], start: [-10, 12, 25], lateral: [-0.9, 0.9, 0.6] };
const FOLLOW_MANY = { factor: [1.045, 1.015, 0.985, 0.955], start: [-18, -6, 10, 24], lateral: [-0.9, 0.9, 0.6, -0.6] };
export const TINTS = Object.freeze([0xe5484d, 0x3e8ef7, 0xf2b63c, 0x46b86e, 0xb06be0, 0xf08a3c, 0x38c4c4, 0xe86aa6]);
const FIGURE_IDS = ['classic', 'runner', 'kenney-sailor', 'kenney-navigator', 'kenney-scout'];

export function botPlan(level, seedKey, ownFigureId = 'classic', themeKey = 'default') {
  level = normalizeLevel(level);
  const lv = LEVELS[level];
  const total = lv.follow + lv.roam;
  if (!total) return [];
  const r = rngFor(`plan:${level}:${seedKey}`);
  const names = namesFor(themeKey, seedKey, total);
  const fol = lv.follow === 3 ? FOLLOW_FEW : FOLLOW_MANY;
  const others = FIGURE_IDS.filter((f) => f !== ownFigureId), pool = [...others, ownFigureId];
  const fig0 = Math.floor(r() * pool.length);
  const tint0 = Math.floor(r() * TINTS.length);
  const bots = [];
  for (let i = 0; i < total; i++) {
    const follow = i < lv.follow;
    const len1 = 700 + r() * 400, len2 = 1800 + r() * 800;
    const osc = [
      { amp_m: 0.06 * len1 / (2 * Math.PI), len_m: len1, phase: r() * 2 * Math.PI },
      { amp_m: 0.04 * len2 / (2 * Math.PI), len_m: len2, phase: r() * 2 * Math.PI },
    ];
    const bot = {
      id: `bot${i + 1}`, name: names[i % names.length], kind: follow ? 'follow' : 'roam',
      factor: follow ? fol.factor[i] : 0.85 + r() * 0.3,
      start_m: follow ? fol.start[i] : 20 + r() * 280,
      lateral_m: follow ? fol.lateral[i] : (r() < 0.5 ? -0.8 : 0.8),
      osc,
      figure: pool[(fig0 + i) % pool.length],
      tint: TINTS[(tint0 + i * 3) % TINTS.length],
      reverse: !follow && r() < 0.5,       // nur Kurse ohne Netz: Gegenverkehr
      lap_frac: r(),                       // nur Kurse ohne Netz: Startpunkt auf der Runde
    };
    bots.push(bot);
  }
  return bots;
}

const TWO_PI = 2 * Math.PI;
const oscSum = (bot, D) => bot.osc.reduce((s, o) => s + o.amp_m * (Math.sin(TWO_PI * D / o.len_m + o.phase) - Math.sin(o.phase)), 0);
// Abstand Folger ↔ Läufer in m (+ = vor dir) bei Trainingsdistanz D
export const botGap = (bot, D) => bot.start_m + (bot.factor - 1) * D + oscSum(bot, D);
// Tempoverhältnis Bot ↔ Läufer
export function botRatio(bot, D) {
  const r = bot.factor + bot.osc.reduce((s, o) => s + o.amp_m * TWO_PI / o.len_m * Math.cos(TWO_PI * D / o.len_m + o.phase), 0);
  return Math.max(0.5, r);
}
// Streckenlänge, die ein Streuner bei Trainingsdistanz D zurückgelegt hat (plus Startversatz)
export const roamDistance = (bot, D) => bot.start_m + bot.factor * D + oscSum(bot, D);

// ---------- Zufallsweg auf dem gerichteten Netz ----------
// net: nur edges (Map id → {id, to, len, data}) und out (Map Knoten → [Kanten-IDs]) nötig. Fähr-Kanten (data.ferry) werden gemieden.
// opts.near: Kanten-IDs (nearEdges), aus denen der erste Start stammt, damit Streuner am Anfang in der Nähe des Laufwegs auftauchen.
export function createRoamWalk(net, seed, { near = null } = {}) {
  const ok = (e) => e && !(e.data && e.data.ferry) && e.len > 1;
  const list = [...net.edges.values()].filter(ok).sort((a, b) => (a.id < b.id ? -1 : 1));
  const nearList = near ? list.filter((e) => near.includes(e.id)) : [];
  let segs = [], idx = 0;
  const randomStart = (k) => {
    const r = rngFor(`${seed}:start:${k}`);
    const pool = k === 0 && nearList.length ? nearList : list;
    const e = pool[Math.floor(r() * pool.length)];
    return { id: e.id, off: r() * e.len * 0.8 };
  };
  function begin() {
    if (!list.length) return;
    const s = randomStart(idx++), e = net.edges.get(s.id);
    segs = [{ id: s.id, u0: -s.off, u1: -s.off + e.len, enter: 0, restart: false }];
  }
  function extend(uMax) {
    while (segs.length && segs[segs.length - 1].u1 < uMax) {
      const last = segs[segs.length - 1], e = net.edges.get(last.id);
      const outs = (net.out.get(e.to) || []).filter((id) => ok(net.edges.get(id)) &&
        net.edges.get(id).data?.reverse_of !== e.id && e.data?.reverse_of !== id);
      if (outs.length) {
        const id = outs[Math.floor(rngFor(`${seed}:next:${idx++}`)() * outs.length)];
        segs.push({ id, u0: last.u1, u1: last.u1 + net.edges.get(id).len, enter: last.u1, restart: false });
      } else {
        const s = randomStart(idx++), ne = net.edges.get(s.id);
        segs.push({ id: s.id, u0: last.u1 - s.off, u1: last.u1 - s.off + ne.len, enter: last.u1, restart: true });
      }
    }
  }
  begin();
  return {
    // u steigt monoton (Rückschritte werden toleriert, solange die Kante noch gehalten wird)
    at(u) {
      if (!segs.length) return null;
      extend(u + 1);
      while (segs.length > 1 && segs[0].u1 < u - 50) segs.shift();
      const s = segs.find((x) => u < x.u1) || segs[segs.length - 1];
      return { edge_id: s.id, offset: Math.max(0, Math.min(u - s.u0, net.edges.get(s.id).len)), restarted: s.restart && u - s.enter < 3 };
    },
    get segmentCount() { return segs.length; },
  };
}

// Kanten in Laufweite (Summe der Kantenlängen, ungerichtet) um eine Kante, z. B. um den Anfang des Laufwegs
export function nearEdges(net, edgeId, maxM = 800) {
  const start = net.edges.get(edgeId);
  if (!start) return [];
  const best = new Map([[edgeId, 0]]), queue = [edgeId];
  while (queue.length) {
    const id = queue.shift(), e = net.edges.get(id), base = best.get(id);
    if (base > maxM) continue;
    for (const o of net.edges.values()) {
      if ((o.from === e.to || o.to === e.from || o.from === e.from || o.to === e.to) && !best.has(o.id)) { best.set(o.id, base + o.len); queue.push(o.id); }
    }
  }
  return [...best.entries()].filter(([, d]) => d <= maxM).map(([id]) => id);
}

// ---------- Texte ----------
export function gapText(gap_m) {
  const m = Math.round(gap_m);
  if (!Number.isFinite(m) || Math.abs(m) < 1) return 'gleichauf';
  const sign = m > 0 ? '+' : '−', a = Math.abs(m);
  return a >= 1000 ? `${sign}${(a / 1000).toFixed(1).replace('.', ',')} km` : `${sign}${a} m`;
}

// ---------- Leistungsschutz ----------
// Fällt die Bildrate dauerhaft ab (fps < lowFps über holdS Sekunden bei mehr als 3 Bots), werden die Bots auf „Wenige“ reduziert
// (nur Ansicht und Sitzung, das Profil bleibt). Die automatische Qualitätssenkung (engine.onQuality) hat Vorrang: nach jedem
// Qualitätswechsel beginnt die Wartezeit neu. Zurückgesetzt wird bei neuer Stufenwahl oder neuem Training (observe).
export function createFpsGuard({ lowFps = 24, holdS = 8 } = {}) {
  let lowSince = null, reduced = false, key = null;
  return {
    get reduced() { return reduced; },
    // Stufe und Trainingskennung beobachten: Änderung hebt die Reduzierung auf
    observe(level, loadId) {
      const k = `${level}|${loadId}`;
      if (k !== key) { key = k; reduced = false; lowSince = null; return true; }
      return false;
    },
    noteQualityChange() { lowSince = null; },
    // nowS: Sekunden; fps: gemessene Bildrate (0/unbekannt wird ignoriert); count: Zahl der aktiven Bots. true, wenn jetzt reduziert wird.
    sample(nowS, fps, count) {
      if (reduced || count <= 3 || !(fps > 0) || fps >= lowFps) { lowSince = null; return false; }
      if (lowSince == null) lowSince = nowS;
      if (nowS - lowSince >= holdS) { reduced = true; lowSince = null; return true; }
      return false;
    },
    reset() { reduced = false; lowSince = null; key = null; },
  };
}
export const effectiveLevel = (level, reduced) => (reduced && LEVEL_RANK[normalizeLevel(level)] > LEVEL_RANK.few ? 'few' : normalizeLevel(level));
