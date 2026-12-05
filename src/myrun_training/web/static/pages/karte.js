import { baseEdgeId } from '../3d/edge-id.js';
// Seite „Inselkarte“: 2D-Karte (SVG) und 3D-Ansicht der Insel. Alles wird zur Laufzeit aus dem Kurs mit Wegenetz
// gebaut (GET /api/courses3d, GET /api/courses3d/<id>): neue Routen, Kanten und Orte erscheinen von selbst.
// Reine Anzeige: sendet nichts an das Laufband.
import { h, clear, store } from '../util.js';
import { api } from '../api.js';
import { detectDevice } from '../3d/device.js';
import { buildModel, heightGrid, rampColor, rampCss, fmtLen, COAST_COLOR } from '../karte-model.js';
import { ensureCss as ensureTreasureCss, loadTreasure, badgeOverview, iconShapes } from '../treasure-ui.js';      // H14
import { edgeStyle, coverageText, earnedCount } from '../3d/treasure.js';      // H14

const ARCH = '__archipel';      // H16a: Archipel-Übersicht in der Inselwahl
const KEY_QUALITY = 'myrun3d.quality';
const KEY_USER = 'myrun.user';                 // H14: gemeinsame Nutzerwahl
const KEY_EXAG = 'myrun3d.karte.exag';          // Überhöhung der Inselkarte (je Browser gemerkt)
const SVGNS = ['http:', '', 'www.w3.org', '2000', 'svg'].join('/');      // XML-Namensraum (kein Netzzugriff; so steht keine URL im Quelltext)
const FOOTNOTE = 'Fiktive Insel, GPS-Lage im Mittelmeer vor Sardinien (nur für Virtual Run). Workout-Strecken liegen nicht auf der Insel.';

function s(tag, attrs, ...kids) {
  const el = document.createElementNS(SVGNS, tag);
  for (const [k, v] of Object.entries(attrs || {})) if (v != null) el.setAttribute(k, String(v));
  for (const k of kids.flat()) if (k != null) el.append(k instanceof Node ? k : document.createTextNode(String(k)));
  return el;
}

// Wahrzeichen-Symbole (in Bildschirmpixeln um den Nullpunkt, ca. 22 px)
const SYMBOLS = {
  lighthouse: { name: 'Leuchtturm', draw: () => [s('path', { d: 'M-4 9 L-2.5 -4 L2.5 -4 L4 9 Z', fill: '#fff', stroke: '#333', 'stroke-width': 1 }), s('path', { d: 'M-4 -4 L0 -10 L4 -4 Z', fill: '#d62828', stroke: '#333', 'stroke-width': 1 })] },
  bar: { name: 'Bar „Zum Laufenden Fass“', draw: () => [s('ellipse', { cx: 0, cy: 0, rx: 7, ry: 8, fill: '#8d5524', stroke: '#2b1a0c', 'stroke-width': 1.2 }), s('path', { d: 'M-7 -3 H7 M-7 3 H7', stroke: '#2b1a0c', 'stroke-width': 1.2 })] },
  wreck: { name: 'Wrack', draw: () => [s('path', { d: 'M-9 0 L9 0 L5 7 L-5 7 Z', fill: '#6d4c41', stroke: '#222', 'stroke-width': 1 }), s('path', { d: 'M0 0 V-9 M0 -8 L6 -4', stroke: '#222', 'stroke-width': 1.4, fill: 'none' })] },
  pier: { name: 'Steg', draw: () => [s('rect', { x: -9, y: -2, width: 18, height: 4, fill: '#c69c6d', stroke: '#222', 'stroke-width': 1 })] },
  duck: { name: 'Gummiente', draw: () => [s('circle', { cx: 0, cy: 0, r: 6, fill: '#ffd60a', stroke: '#222', 'stroke-width': 1 }), s('path', { d: 'M5 -1 L10 1 L5 3 Z', fill: '#ff8c00' })] },
  monkey_statue_5: { name: 'Affenstatue mit fünf Köpfen', draw: () => [s('path', { d: 'M0 -9 L8.5 -3 L5.2 7 L-5.2 7 L-8.5 -3 Z', fill: '#9e9e9e', stroke: '#222', 'stroke-width': 1 }), s('circle', { cx: 0, cy: -1, r: 2, fill: '#444' })] },
  brewery: { name: 'Grog-Brauerei am Krater', draw: () => [s('path', { d: 'M-8 7 V-1 L0 -8 L8 -1 V7 Z', fill: '#8c6a46', stroke: '#222', 'stroke-width': 1 }), s('circle', { cx: 0, cy: 1, r: 3, fill: '#c47a46', stroke: '#222', 'stroke-width': 1 })] },
  bridge_head: { name: 'Brückenkopf', draw: () => [s('path', { d: 'M-7 7 V-6 H7 V7', fill: 'none', stroke: '#6b4620', 'stroke-width': 2 }), s('rect', { x: -9, y: -8, width: 18, height: 3, fill: '#2f9fa0', stroke: '#222', 'stroke-width': 1 })] },
  ferry_dock: { name: 'Fähranleger', draw: () => [s('rect', { x: -9, y: -3, width: 18, height: 6, fill: '#8a6a45', stroke: '#222', 'stroke-width': 1 }), s('path', { d: 'M-5 -3 V-8 M5 -3 V-8', stroke: '#222', 'stroke-width': 1.4 })] },
  chest: { name: 'Schatztruhe (km-Marke)', draw: () => [s('rect', { x: -6, y: -4, width: 12, height: 8, rx: 1.5, fill: '#673d27', stroke: '#daa755', 'stroke-width': 1.6 })] },
  chapel: { name: 'Mooskapelle', draw: () => [s('path', { d: 'M-7 7 V-2 L0 -8 L7 -2 V7 Z', fill: '#8a93a0', stroke: '#222', 'stroke-width': 1 }), s('path', { d: 'M0 -9 V-12 M-2 -11 H2', stroke: '#222', 'stroke-width': 1 })] },
  beacon: { name: 'Leuchtfeuer', draw: () => [s('path', { d: 'M-4 7 L-2.5 -4 H2.5 L4 7 Z', fill: '#9aa3b0', stroke: '#222', 'stroke-width': 1 }), s('circle', { cx: 0, cy: -7, r: 3, fill: '#ff9a2e', stroke: '#a03800', 'stroke-width': 1 })] },
  ghost_ship: { name: 'Geisterschiff', draw: () => [s('path', { d: 'M-9 3 L9 3 L6 8 L-6 8 Z', fill: '#a9c4de', stroke: '#4a6a8a', 'stroke-width': 1 }), s('path', { d: 'M0 3 V-9 L7 0 H0', fill: '#e8f4ff', stroke: '#4a6a8a', 'stroke-width': 1 })] },
  generic: { name: 'Sehenswürdigkeit', draw: () => [s('circle', { cx: 0, cy: 0, r: 5, fill: '#fff', stroke: '#222', 'stroke-width': 1.2 })] },
};
const SKIP_TYPES = new Set(['palm', 'rock', 'bush', 'tree', 'chest', 'dead_tree', 'ash_bush', 'basalt', 'stilt_hut', 'fir', 'birch', 'fern']);     // Kulisse bzw. durch km-Marken vertreten
// H14: Die Gummiente bleibt versteckt (Easter Egg), bis der gewählte Nutzer sie gefunden hat (nur auf der Schatzkarte)
const skipType = (type, duckFound) => SKIP_TYPES.has(type) || (type === 'duck' && !duckFound);
const symbolOf = (type) => SYMBOLS[type] || SYMBOLS.generic;
const dot = (color) => h('span', { class: 'karte-dot', style: `background:${color}` });

// H14: Kurs ohne die Gummiente (Easter Egg), solange sie nicht gefunden wurde
function withoutDuck(c) {
  const sc = c.scenery;
  if (!sc || !(sc.objects || []).some((o) => o.type === 'duck')) return c;
  return { ...c, scenery: { ...sc, objects: sc.objects.filter((o) => o.type !== 'duck') } };
}

function pointAt(path, dist, lengthM) {
  const n = path.length, f = (((dist % lengthM) + lengthM) % lengthM) / lengthM * n, i = Math.floor(f) % n, j = (i + 1) % n, t = f - Math.floor(f);
  return [path[i][0] + (path[j][0] - path[i][0]) * t, path[i][1] + (path[j][1] - path[i][1]) * t];
}

export async function mount(view, { query } = {}) {
  view.append(h('link', { rel: 'stylesheet', href: new URL('../karte.css', import.meta.url) }));
  const root = h('div', { class: 'karte' });
  view.append(root);
  let destroyed = false, map2d = null, map3d = null, mode = (query && query.get('ansicht')) === '3d' ? '3d' : '2d', selected = (query && query.get('route')) || null;
  let model = null, course = null, courseId = (query && query.get('kurs')) || null, seq = 0;
  const debug = !!(query && query.get('debug'));
  // ===== H14 Anfang: Meine Schatzkarte (gelaufene Wege, Truhen an erreichten Orten, Gefunden-Ente) und Abzeichen =====
  ensureTreasureCss();
  let treasureOn = !!(query && query.get('schatz')), treasure = null, users = [], userId = (query && query.get('nutzer')) || store(KEY_USER) || '';
  let treasureSport = (query && query.get('sport')) === 'bike' ? 'bike' : 'run';
  let tseq = 0, tv = { on: false, styles: null, reached: new Set(), duck: false, passes: {}, course: null };
  // ===== H14 Ende =====

  const title = h('h1', null, 'Inselkarte');
  const courseSel = h('select', { class: 'karte-course hidden', 'aria-label': 'Insel' });
  const tab2d = h('button', { type: 'button', class: 'btn small', 'aria-pressed': 'false', onclick: () => setMode('2d') }, '2D-Karte');
  const tab3d = h('button', { type: 'button', class: 'btn small', 'aria-pressed': 'false', onclick: () => setMode('3d') }, '3D-Ansicht');
  const chips = h('div', { class: 'karte-chips', role: 'group', 'aria-label': 'Route hervorheben' });
  const box = h('div', { class: 'karte-box' });
  const info = h('div', { class: 'karte-info', role: 'status' }, 'Route wählen oder auf Kreuzung und Weg tippen.');
  const legend = h('div', { class: 'karte-legend' });
  // ===== H14 Anfang: Umschalter „Meine Schatzkarte“ mit Nutzerwahl, Sportart, Abdeckung und Abzeichen-Übersicht =====
  const tBtn = h('button', { type: 'button', class: 'btn small', 'aria-pressed': String(treasureOn), onclick: () => { treasureOn = !treasureOn; tBtn.setAttribute('aria-pressed', String(treasureOn)); refreshTreasure(); } }, 'Meine Schatzkarte');
  const tUser = h('select', { 'aria-label': 'Nutzer für die Schatzkarte' });
  const tSport = h('select', { id: 'karte-sport', 'aria-label': 'Sportart für Schatzkarte und Abzeichen' },
    h('option', { value: 'run', selected: treasureSport === 'run' }, 'Laufen'),
    h('option', { value: 'bike', selected: treasureSport === 'bike' }, 'Rad'));
  const tCover = h('span', { class: 'karte-cover', role: 'status' });
  const tRow = h('div', { class: 'karte-treasure' }, tBtn, tUser, tSport, tCover);
  const badgeBox = h('div', { class: 'karte-badges' });
  tUser.addEventListener('change', () => { userId = tUser.value; store(KEY_USER, userId); refreshTreasure(); });
  tSport.addEventListener('change', () => { treasureSport = tSport.value; refreshTreasure(); });
  // ===== H14 Ende =====
  root.append(h('div', { class: 'karte-head' }, title, courseSel, h('div', { class: 'karte-tabs' }, tab2d, tab3d)), chips, tRow, box, info, legend, badgeBox,
    h('p', { class: 'muted karte-foot' }, FOOTNOTE));

  const message = (t) => { clear(box); box.append(h('div', { class: 'karte-msg' }, t)); };
  const routeById = (id) => (model ? model.routes.find((r) => r.id === id) : null);

  // ------------------------------------------------------------ Kurs laden
  async function loadCourse() {
    const my = ++seq;
    message('Karte wird geladen …');
    try {
      const res0 = await api.courses3d(), list = res0.courses || [];
      const withNet = list.filter((c) => c.routes && c.routes.length);
      if (!withNet.length) { message('Es gibt noch keine Insel mit Wegenetz.'); return; }
      if (!courseId || (courseId !== ARCH && !withNet.some((c) => c.id === courseId))) courseId = (withNet.find((c) => c.id === 'klaus_island') || withNet[0]).id;
      clear(courseSel);
      for (const c of withNet) courseSel.append(h('option', { value: c.id, selected: c.id === courseId }, c.name));
      courseSel.classList.toggle('hidden', withNet.length < 2);
      // ===== H16a Anfang: Archipel-Übersicht (2D, beide Inseln mit Fährlinie) als Eintrag der Inselwahl
      const hasArch = (res0.archipelagos || []).length > 0;
      if (hasArch) {
        courseSel.append(h('option', { value: ARCH, selected: courseId === ARCH }, 'Klaus-Archipel (Übersicht)'));
        courseSel.classList.remove('hidden');
      }
      if (courseId === ARCH && hasArch) { await showArchipelago(my); return; }
      // ===== H16a Ende
      const c = await api.course3dById(courseId);
      if (destroyed || my !== seq) return;
      course = c; model = buildModel(c);
      if (!model) { message('Dieser Kurs hat kein Wegenetz.'); return; }
      if (selected && !routeById(selected)) selected = null;
      paintChips(); paintLegend();
      applyTreasure();
      await show();
    } catch (e) { console.error(e); if (!destroyed) message(`Karte konnte nicht geladen werden: ${e.message}`); }
  }
  // ===== H16a Anfang: Archipel-Übersicht (nur 2D): beide Inseln an ihrer GPS-Lage, Fährlinie, Routen mit Fähre
  async function showArchipelago(my) {
    stopViews(); clear(box); clear(chips); clear(legend);
    model = null; course = null; tab3d.disabled = true; mode = '2d';
    tab2d.setAttribute('aria-pressed', 'true'); tab3d.setAttribute('aria-pressed', 'false');
    const [k, v, l, nb] = await Promise.all([api.course3dById('klaus_island_archipel'), api.course3dById('vulkaninsel_archipel'), api.course3dById('lagunen_atoll_archipel'), api.course3dById('nebelinsel_archipel')]);
    if (destroyed || my !== seq) return;
    const mod = await import('../3d/archipelago_map.js');
    const res1 = await api.courses3d();
    // C3: Routen mit eigenem Startpunkt (z. B. „Nebelboot ab Wrackstrand“) bekommen eine Start-Flagge auf der Übersicht
    const starts = (((res1.archipelagos || [])[0] || {}).islands || []).flatMap((i) => (i.archipelago_routes || []).filter((r) => r.start_node).map((r) => ({ island: i.island, node: r.start_node, label: `Start: ${r.name.replace(/ \(.*\)$/, '')}` })));
    const map = mod.buildArchipelagoMap([k, v, l, nb], { starts: starts.filter((x, i) => starts.findIndex((y) => y.island + y.node === x.island + x.node) === i) });
    box.append(h('div', { class: 'karte-wrap' }, map.svg));
    const km = (f) => String(f.km.toFixed(1)).replace('.', ',');
    info.textContent = `Klaus-Archipel: ${map.islands.map((i) => i.name).join(', ')}. ${map.ferries.map((f) => `${f.style === 'bridge' ? 'Brücke' : f.style === 'lantern' ? 'Nebelboot' : 'Fähre'} ${f.from} – ${f.to}: ${km(f)} km`).join('; ')}. Jede Überfahrt (Speedboot, Brücke oder Nebelboot) ist 20 m lang und unterbricht das Training nicht.`;
    const res = await api.courses3d();
    const routes = ((res.archipelagos || [])[0] || {}).islands || [];
    const rows = routes.flatMap((i) => (i.archipelago_routes || []).map((r) => h('tr', null, h('td', null, i.name), h('td', null, r.name), h('td', { class: 'num' }, fmtLen(r.length_m)))));
    const table = h('table', { class: 'karte-table' }, h('thead', null, h('tr', null, h('th', null, 'Start auf'), h('th', null, 'Route'), h('th', null, 'Länge'))), h('tbody', null, rows));
    legend.append(h('h2', null, 'Archipel-Routen'), h('div', { class: 'karte-tablewrap' }, table),
      h('p', { class: 'muted' }, 'An der Weggabel „Fähre“ (Salzmuschelkai, Aschenkai) bzw. „Brücke“ (Atollbrücke an der Westküste von Klaus Island, Perlmuttkai) bzw. „Nebelboot“ (Wrackstrand an der Südküste von Klaus Island, Laternenkai) abbiegen; ohne Wahl bleibt es auf der Insel. Die Routen jeder Insel sind weiter direkt wählbar. Die rote Flagge am Wrackstrand ist der Start der Routen „… ab Wrackstrand“: nach rund 500 m kommt dort die Überfahrt zur Nebelinsel.'));
  }
  // ===== H16a Ende
  courseSel.addEventListener('change', () => { courseId = courseSel.value; selected = null; stopViews(); loadCourse(); });

  // ===== H14 Anfang =====
  // Schatzkarte-Daten des gewählten Nutzers (nach Sportart getrennt); ohne Nutzer oder bei Fehler bleibt die normale Karte
  async function fetchTreasure() {
    const my = ++tseq;
    treasure = null;
    if (userId) { try { const d = await loadTreasure(userId, treasureSport); if (my === tseq) treasure = d; } catch (e) { console.error(e); } }
    return my === tseq;
  }
  function applyTreasure() {
    const tc = treasure && course ? treasure.courses[(treasure.aliases || {})[course.id] || course.id] : null;
    const on = treasureOn && !!tc && !!model;
    const reached = new Set(on ? tc.places.filter((p) => p.reached).map((p) => p.node_id) : []);
    tv = { on, course: on ? tc : null, passes: on ? tc.edges : {}, reached, duck: !!(on && treasure.duck_found),
      styles: on ? Object.fromEntries(model.edges.map((e) => [e.id, edgeStyle((tc.edges[e.id] || {}).count)])) : null };
    tBtn.setAttribute('aria-pressed', String(treasureOn));
    tCover.textContent = on ? `${coverageText(tc, treasureSport)} · ${earnedCount(treasure.badges)} Abzeichen` : (treasureOn && userId ? 'Keine Schatzkarte für diese Insel.' : '');
    if (model) paintLegend();
  }
  async function refreshTreasure() {
    await fetchTreasure(); applyTreasure(); paintBadges();
    if (model) await show();
  }
  function paintBadges() {
    clear(badgeBox);
    if (!userId) return;
    if (!treasure) { badgeBox.append(h('p', { class: 'muted' }, 'Abzeichen konnten nicht geladen werden.')); return; }
    badgeBox.append(h('h2', null, treasureSport === 'bike' ? 'Abzeichen (Rad)' : 'Abzeichen'), badgeOverview(treasure));
  }
  async function initTreasure() {
    try { users = await api.users(); } catch (e) { users = []; }
    if (!users.some((u) => u.id === userId)) userId = users[0] ? users[0].id : '';
    clear(tUser);
    for (const u of users) tUser.append(h('option', { value: u.id, selected: u.id === userId }, u.name));
    tUser.classList.toggle('hidden', users.length < 1);
    tBtn.disabled = !users.length;
    await fetchTreasure();
  }
  // ===== H14 Ende =====

  function setMode(m) { if (m === mode && (map2d || map3d)) return; mode = m; show(); }
  function stopViews() { if (map2d) { map2d.dispose(); map2d = null; } if (map3d) { map3d.dispose(); map3d = null; } delete window.__karte3d; }

  async function show() {
    stopViews(); clear(box);
    tab2d.setAttribute('aria-pressed', String(mode === '2d')); tab3d.setAttribute('aria-pressed', String(mode === '3d'));
    if (!model) return;
    const dev = detectDevice();
    tab3d.disabled = !dev.webgl2;
    if (mode === '3d' && !dev.webgl2) { mode = '2d'; tab2d.setAttribute('aria-pressed', 'true'); tab3d.setAttribute('aria-pressed', 'false'); }
    if (mode === '3d') await show3d(dev); else { map2d = draw2d(); }
    applySelection();
  }

  async function show3d(dev) {
    const my = seq, saved = store(KEY_QUALITY);
    const quality = ['niedrig', 'mittel', 'hoch'].includes(saved) ? saved : dev.suggestedQuality;
    const canvas = h('canvas', { class: 'karte-canvas', 'aria-label': '3D-Ansicht der Insel', tabindex: '-1' });
    box.append(canvas, h('div', { class: 'karte-hint' }, 'Ziehen: drehen · Mausrad/Pinch: zoomen · Doppeltippen: zurück'));
    const labels = [];
    for (const n of model.junctions) if (n.name) labels.push({ text: n.name, x: n.x, y: n.y, kind: n.coast ? 'junction' : 'place', priority: n.coast ? 2 : 6, chest: tv.reached.has(n.id) });      // H14: Truhe an erreichten Orten
    for (const o of model.objects) if (o.label && !skipType(o.type, tv.duck)) labels.push({ text: o.label, x: o.x, y: o.y, kind: 'object', priority: 4 });
    // H16b: die Vulkaninsel (205 m hoch auf nur 2 km Breite) hat eine eigene Vorgabe und merkt sich ihre Überhöhung getrennt
    const volcano = course.scenery && course.scenery.volcano, keyExag = volcano ? `${KEY_EXAG}.${course.id}` : KEY_EXAG;
    const savedExag = Number(store(keyExag));
    const exag0 = Number.isFinite(savedExag) && savedExag >= 1 && savedExag <= 10 && store(keyExag) != null ? Math.round(savedExag)
      : (volcano && Number.isFinite(volcano.map_exag) ? Math.round(volcano.map_exag) : 6);
    const exagOut = h('output', { class: 'karte-exag-val' }, `${exag0}×`);
    const exagIn = h('input', { type: 'range', min: '1', max: '10', step: '1', value: String(exag0), 'aria-label': 'Überhöhung 1× bis 10×' });
    box.append(h('label', { class: 'karte-exag' }, h('span', null, 'Überhöhung'), exagIn, exagOut));
    const num = (k, d) => (query && query.get(k) != null && Number.isFinite(Number(query.get(k))) ? Number(query.get(k)) : d);
    try {
      const mod = await import('../3d/islandmap.js');
      if (destroyed || my !== seq || mode !== '3d') return;
      const viewCourse = tv.duck ? course : withoutDuck(course);      // H14: die Gummiente bleibt versteckt, bis sie gefunden wurde
      for (const l of labels) if (l.chest) { const svg = s('svg', { width: 18, height: 18, viewBox: '0 0 32 32', 'aria-hidden': 'true' }, iconShapes('truhe')); l.iconEl = svg; }
      const edges3d = model.edges.map((e) => { const st = tv.styles && tv.styles[e.id]; return { id: e.id, path: e.path, color: st && st.fog ? '#cfd8dc' : e.color, opacity: st ? st.opacity : 1, widthScale: st ? st.width / 4.2 : 1, fog: !!(st && st.fog) }; });
      const m = await mod.createIslandMap3d(canvas, viewCourse, { quality, exag: exag0, edges: edges3d, labels, az: num('az', 225), tilt: num('tilt', 38), dist: query && query.get('dist') ? num('dist', undefined) : undefined });
      if (destroyed || my !== seq || mode !== '3d') { m.dispose(); return; }
      map3d = m;
      let exagTimer = 0;
      exagIn.addEventListener('input', () => {
        const v = Number(exagIn.value); exagOut.textContent = `${v}×`;
        store(keyExag, String(v));
        clearTimeout(exagTimer);
        exagTimer = setTimeout(() => { if (map3d === m) m.setExag(v); }, 250);         // Neuaufbau erst, wenn der Regler ruht
      });
      m.engine.onContextLost(() => { stopViews(); message('3D-Ansicht angehalten (Grafikspeicher). Seite neu laden.'); });
      if (debug) window.__karte3d = m;
      applySelection();
    } catch (e) { console.error(e); message(`3D-Ansicht nicht möglich: ${e.message}`); }
  }

  // ------------------------------------------------------------ Auswahl (Route hervorheben)
  function applySelection() {
    const r = routeById(selected);
    for (const b of chips.querySelectorAll('button')) b.setAttribute('aria-pressed', String(b.dataset.route === (selected || '')));
    for (const tr of legend.querySelectorAll('tr[data-route]')) tr.classList.toggle('sel', tr.dataset.route === selected);
    const ids = r ? r.edges.map(baseEdgeId) : null;
    if (map2d) map2d.setHighlight(ids);
    if (map3d) map3d.setHighlight(ids);
    if (r) info.textContent = `${r.name} · ${fmtLen(r.length_m)} · Anstieg ${Math.round(r.ascent_m)} m · ${r.branches.length ? 'Abzweige: ' + r.branches.map((b) => b.name).join(', ') : 'nur Küstenweg'}`;
    else info.textContent = tv.on ? `Meine Schatzkarte: ${coverageText(tv.course, treasureSport)}. ${treasureSport === 'bike' ? 'Gefahrene' : 'Gelaufene'} Wege sind farbig (kräftiger = öfter), der Rest liegt im Nebel.` : 'Route wählen oder auf Kreuzung und Weg tippen.';
  }
  function pick(id) { selected = selected === id ? null : id; applySelection(); }

  function paintChips() {
    clear(chips);
    chips.append(h('button', { type: 'button', class: 'chip-route', 'data-route': '', 'aria-pressed': 'true', onclick: () => { selected = null; applySelection(); } }, 'Alle Wege'));
    for (const r of model.routes) chips.append(h('button', { type: 'button', class: 'chip-route', 'data-route': r.id, 'aria-pressed': 'false', onclick: () => pick(r.id) }, dot(r.isDefault ? COAST_COLOR : (r.branches[0] ? r.branches[0].color : r.color)), r.name));
  }

  const themeOf = () => (course && course.scenery && course.scenery.theme) || 'tropical';     // Farbskala je Insel (H16b)
  function paintLegend() {
    clear(legend);
    const rows = model.routes.map((r) => h('tr', { 'data-route': r.id, onclick: () => pick(r.id) },
      h('td', null, r.name), h('td', { class: 'num' }, fmtLen(r.length_m)), h('td', { class: 'num' }, `${Math.round(r.ascent_m)} m`),
      h('td', null, r.branches.length ? r.branches.map((b) => h('span', { class: 'karte-tag' }, dot(b.color), b.name)) : 'nur Küstenweg')));
    legend.append(h('h2', null, 'Routen'), h('div', { class: 'karte-tablewrap' }, h('table', { class: 'karte-table' },
      h('thead', null, h('tr', null, h('th', null, 'Route'), h('th', null, 'Länge'), h('th', null, 'Anstieg'), h('th', null, 'Verlauf (Abzweige)'))), h('tbody', null, rows))));
    const types = [...new Set(model.objects.filter((o) => o.label && !skipType(o.type, tv.duck)).map((o) => o.type))];
    const sym = (type) => { const svg = s('svg', { width: 24, height: 24, viewBox: '-12 -12 24 24', 'aria-hidden': 'true' }, symbolOf(type).draw()); return svg; };
    const items = [
      h('li', null, dot(COAST_COLOR), 'Küstenweg (Standardroute)'),
      ...model.branches.map((b) => h('li', null, dot(b.color), `Abzweig ${b.name} (${fmtLen(b.length_m)})`)),
      ...types.map((t) => h('li', null, sym(t), model.objects.find((o) => o.type === t && o.label).label)),
      model.markers.some((m) => m.type === 'km') ? h('li', null, sym('chest'), 'Schatztruhe an jedem Kilometer (km-Marke)') : null,
      h('li', null, h('span', { class: 'karte-junction' }), 'Kreuzung / Ort (mit Namen)'),
      tv.on ? h('li', null, h('span', { class: 'karte-fog' }), treasureSport === 'bike' ? 'Nebel: Weg noch nicht gefahren (gefahrene Wege sind farbig, je öfter, desto kräftiger)' : 'Nebel: Weg noch nicht gelaufen (gelaufene Wege sind farbig, je öfter, desto kräftiger)') : null,
      tv.on ? h('li', null, s('svg', { width: 24, height: 24, viewBox: '0 0 32 32', 'aria-hidden': 'true' }, iconShapes('truhe')), 'Truhe: Ort erreicht') : null,
    ];
    legend.append(h('h2', null, 'Legende'), h('ul', { class: 'karte-symbols' }, items),
      h('div', { class: 'karte-ramp' }, h('span', null, `${Math.round(Math.max(0, model.hMin))} m`), h('div', { class: 'karte-rampbar', style: `background: ${rampCss(themeOf())}` }), h('span', null, `${Math.round(model.hMax)} m`), h('span', { class: 'muted' }, 'Höhe (aus den Wegprofilen)')));
  }

  // ------------------------------------------------------------ 2D-Karte (SVG, zoom- und verschiebbar)
  function draw2d() {
    const { x0, x1, y0, y1 } = model.bbox, pad = 260;
    const full = { x: x0 - pad, y: -(y1 + pad), w: x1 - x0 + 2 * pad, h: y1 - y0 + 2 * pad };
    let vb = { ...full };
    const svg = s('svg', { class: 'karte-svg', role: 'img', 'aria-label': `Karte von ${course.name}`, preserveAspectRatio: 'xMidYMid meet' });
    // Meer, Land mit Höhenfärbung
    const grid = heightGrid(model), cv = document.createElement('canvas');
    cv.width = grid.w; cv.height = grid.h;
    const g2 = cv.getContext('2d'), img = g2.createImageData(grid.w, grid.h), span = Math.max(1, model.hMax - Math.min(0, model.hMin));
    for (let k = 0; k < grid.data.length; k++) { const c = rampColor((grid.data[k] - Math.min(0, model.hMin)) / span, themeOf()); img.data.set([c[0], c[1], c[2], 255], k * 4); }
    g2.putImageData(img, 0, 0);
    const poly = model.land.map((p) => `${p[0].toFixed(1)},${(-p[1]).toFixed(1)}`).join(' ');
    svg.append(s('defs', null, s('clipPath', { id: 'karte-land' }, s('polygon', { points: poly }))),
      s('rect', { x: full.x - 4000, y: full.y - 4000, width: full.w + 8000, height: full.h + 8000, fill: '#1c6f8a' }),
      s('polygon', { points: poly, fill: '#e3c88f', stroke: '#f2e6c4', 'stroke-width': 22, 'stroke-linejoin': 'round' }),
      s('image', { x: x0, y: -y1, width: x1 - x0, height: y1 - y0, href: cv.toDataURL(), preserveAspectRatio: 'none', 'clip-path': 'url(#karte-land)', style: 'image-rendering:auto' }),
      s('polygon', { points: poly, fill: 'none', stroke: '#f7ecd0', 'stroke-width': 3, 'vector-effect': 'non-scaling-stroke' }));
    // Lagunen-Atoll: türkise Lagune innerhalb des Rings (Pfad nach innen versetzt), Sandbänke und Flachstellen darin
    const lag = course && course.scenery && course.scenery.lagoon;
    if (lag) {
      const P = course.path, inner = [];
      for (let i = 0; i < P.length; i += 10) {
        const a = P[(i - 1 + P.length) % P.length], b = P[(i + 1) % P.length], n = Math.hypot(b[0] - a[0], b[1] - a[1]) || 1;
        inner.push([P[i][0] - (b[1] - a[1]) / n * lag.in_half_m, P[i][1] + (b[0] - a[0]) / n * lag.in_half_m]);
      }
      svg.append(s('polygon', { points: inner.map((p) => `${p[0].toFixed(1)},${(-p[1]).toFixed(1)}`).join(' '), fill: '#60cec4', stroke: '#f7ecd0', 'stroke-width': 3, 'vector-effect': 'non-scaling-stroke' }));
      for (const bar of [...lag.sandbars, ...lag.shoals]) {
        svg.append(s('ellipse', { cx: bar.x, cy: -bar.y, rx: bar.rx, ry: bar.ry, transform: `rotate(${(-bar.rot * 180 / Math.PI).toFixed(1)} ${bar.x} ${-bar.y})`, fill: bar.h_m > 0.5 ? '#f0e4ba' : '#96decd', stroke: bar.walk ? '#f7ecd0' : 'none', 'stroke-width': 2, 'vector-effect': 'non-scaling-stroke' }));
      }
    }
    // Wege: Rand + Farbe; Küste zuerst, dann Abzweige
    const gEdges = s('g'), edgeEls = new Map();
    const order = [...model.edges].sort((a, b) => Number(b.coast) - Number(a.coast));
    for (const e of order) {
      const d = e.path.map((p, i) => `${i ? 'L' : 'M'}${p[0].toFixed(1)} ${(-p[1]).toFixed(1)}`).join('');
      const casing = s('path', { d, fill: 'none', stroke: '#1b1b1b', 'stroke-width': e.coast ? 7 : 6, 'stroke-linecap': 'round', 'stroke-linejoin': 'round', 'vector-effect': 'non-scaling-stroke', opacity: 0.85 });
      const line = s('path', { d, fill: 'none', stroke: e.color, 'stroke-width': e.coast ? 4.5 : 3.8, 'stroke-linecap': 'round', 'stroke-linejoin': 'round', 'vector-effect': 'non-scaling-stroke' });
      const hit = s('path', { d, fill: 'none', stroke: 'transparent', 'stroke-width': 22, 'vector-effect': 'non-scaling-stroke', class: 'karte-hit' });
      hit.addEventListener('click', () => {
        if (map2d && map2d.moved) return;
        const up = (e.elevation || []).reduce((a, p, i, arr) => a + (i ? Math.max(0, p[1] - arr[i - 1][1]) : 0), 0);
        const n = tv.on ? (tv.passes[e.id] || {}).count || 0 : null;      // H14
        info.textContent = `${e.name || e.id} · ${fmtLen(e.length_m)} · Anstieg ${Math.round(up)} m${e.coast ? '' : ` · Abzweig ${e.branch ? e.branch.name : ''}`}${n == null ? '' : n ? ` · ${n}× ${treasureSport === 'bike' ? 'gefahren' : 'gelaufen'}` : ` · noch nicht ${treasureSport === 'bike' ? 'gefahren' : 'gelaufen'}`}`;
      });
      gEdges.append(casing, line, hit); edgeEls.set(e.id, [casing, line, e]);
    }
    svg.append(gEdges);
    // Symbole und Beschriftungen mit konstanter Bildschirmgröße (CSS-Variable --u = Meter je Pixel)
    const gSym = s('g'), labels = [];
    const addLabel = (text, x, y, cls, priority, dx = 0, dy = -12) => {
      const t = s('text', { class: `karte-t ${cls}`, 'text-anchor': 'middle', x: 0, y: 0 }, text);
      const wrap = s('g', { class: 'karte-lab' }, t); gSym.append(wrap);
      labels.push({ wrap, x, y: -y, dx, dy, w: text.length * (cls === 'karte-jct' ? 7.6 : 8.8) + 12, priority });
    };
    const addSymbol = (draw, x, y) => { const g = s('g', { class: 'karte-sym' }, draw); gSym.append(g); syms.push({ g, x, y: -y }); return g; };
    const syms = [];
    for (const n of model.junctions) {
      if (!n.name) continue;
      if (!n.junction && n.coast) continue;
      const place = !n.coast;
      const g = addSymbol([s('circle', { r: place ? 6 : 5, fill: place ? '#ffffff' : '#222', stroke: place ? '#222' : '#fff', 'stroke-width': 1.8 }), s('circle', { r: 13, fill: 'transparent' })], n.x, n.y);
      g.style.pointerEvents = 'auto'; g.style.cursor = 'pointer';
      g.addEventListener('click', () => { if (!(map2d && map2d.moved)) info.textContent = `${n.name} · ${n.coast ? 'Kreuzung an der Küste' : 'Ort im Inselinneren'}`; });
      addLabel(n.name, n.x, n.y, place ? 'karte-place' : 'karte-jct', place ? 6 : 2);
    }
    for (const o of model.objects) {
      if (!o.label || skipType(o.type, tv.duck)) continue;
      addSymbol(symbolOf(o.type).draw(), o.x, o.y);
      addLabel(o.label, o.x, o.y, 'karte-obj', 4, 0, -16);
    }
    for (const n of model.junctions) {        // H14: Truhe an erreichten Orten
      if (!n.name || !tv.reached.has(n.id)) continue;
      addSymbol([s('g', { transform: 'translate(17 -9) scale(.7) translate(-16 -16)' }, iconShapes('truhe'))], n.x, n.y);
    }
    for (const m of model.markers) {
      const [x, y] = pointAt(course.path, m.dist_m, course.length_m);
      if (m.type === 'km') {
        addSymbol([s('circle', { r: 8, fill: '#daa755', stroke: '#673d27', 'stroke-width': 1.6 }), s('text', { class: 'karte-km', 'text-anchor': 'middle', y: 3.5 }, m.label.replace(/\D/g, ''))], x, y);
      } else if (m.type === 'start' || m.type === 'finish') {
        if (m.type === 'start') {
          addSymbol([s('path', { d: 'M0 8 V-10 L10 -6 L0 -2', fill: '#e5201b', stroke: '#222', 'stroke-width': 1.3, 'stroke-linejoin': 'round' })], x, y);
          addLabel('Start / Ziel', x, y, 'karte-start', 8, 0, 22);
        }
      }
    }
    svg.append(gSym);
    // Ansicht
    const wrap = h('div', { class: 'karte-wrap' }, svg);
    const scale = h('div', { class: 'karte-scale' }), north = h('div', { class: 'karte-north', 'aria-label': 'Norden oben' }, 'N');
    const btns = h('div', { class: 'karte-zoom' },
      h('button', { type: 'button', class: 'btn small', 'aria-label': 'Vergrößern', onclick: () => zoomAt(0.6, 0.5, 0.5) }, '+'),
      h('button', { type: 'button', class: 'btn small', 'aria-label': 'Verkleinern', onclick: () => zoomAt(1 / 0.6, 0.5, 0.5) }, '−'),
      h('button', { type: 'button', class: 'btn small', 'aria-label': 'Ganze Insel', onclick: () => { vb = { ...full }; update(); } }, '⌂'));
    box.append(wrap, north, scale, btns);
    const api2 = { moved: false };
    let raf = 0;
    function update() {
      const r = wrap.getBoundingClientRect(), W = Math.max(1, r.width), H = Math.max(1, r.height);
      const k = Math.max(vb.w / W, vb.h / H);                   // Meter je Pixel (meet)
      // Ansicht so anpassen, dass das Seitenverhältnis der Box stimmt
      const w = k * W, hh = k * H, cx = vb.x + vb.w / 2, cy = vb.y + vb.h / 2;
      vb = { x: cx - w / 2, y: cy - hh / 2, w, h: hh };
      svg.setAttribute('viewBox', `${vb.x} ${vb.y} ${vb.w} ${vb.h}`);
      svg.style.setProperty('--u', String(k));
      for (const o of syms) o.g.style.transform = `translate(${o.x}px, ${o.y}px) scale(${k})`;
      // Beschriftungen: nach Priorität, überlappende ausblenden
      const taken = [];
      for (const l of [...labels].sort((a, b) => b.priority - a.priority)) {
        const sx = (l.x - vb.x) / k, sy = (l.y - vb.y) / k, rect = [sx + l.dx - l.w / 2, sy + l.dy - 14, sx + l.dx + l.w / 2, sy + l.dy + 3];
        const out = rect[0] < 2 || rect[2] > W - 2 || rect[1] < 2 || rect[3] > H - 2;
        const clash = out || taken.some((t) => rect[0] < t[2] + 4 && rect[2] > t[0] - 4 && rect[1] < t[3] + 3 && rect[3] > t[1] - 3);
        l.wrap.style.display = clash ? 'none' : '';
        if (!clash) { taken.push(rect); l.wrap.style.transform = `translate(${l.x}px, ${l.y}px) scale(${k}) translate(${l.dx}px, ${l.dy}px)`; }
      }
      // Maßstab (lokale Meter)
      const nice = [50, 100, 200, 500, 1000, 2000, 5000].filter((m) => m / k <= W * 0.3).pop() || 50;
      scale.replaceChildren(h('div', { class: 'karte-bar', style: `width:${Math.round(nice / k)}px` }), h('span', null, nice >= 1000 ? `${nice / 1000} km` : `${nice} m`));
    }
    function schedule() { if (!raf) raf = requestAnimationFrame(() => { raf = 0; update(); }); }
    function zoomAt(f, fx, fy) {
      const nw = clamp(vb.w * f, full.w / 14, full.w * 1.3), real = nw / vb.w;
      const px = vb.x + vb.w * fx, py = vb.y + vb.h * fy;
      vb = { x: px - (px - vb.x) * real, y: py - (py - vb.y) * real, w: nw, h: vb.h * real };
      schedule();
    }
    const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
    const ptrs = new Map(); let pinch = 0, travel = 0;
    wrap.addEventListener('pointerdown', (e) => { ptrs.set(e.pointerId, [e.clientX, e.clientY]); pinch = 0; travel = 0; });
    wrap.addEventListener('pointermove', (e) => {
      const p = ptrs.get(e.pointerId); if (!p) return;
      const dx = e.clientX - p[0], dy = e.clientY - p[1]; p[0] = e.clientX; p[1] = e.clientY;
      travel += Math.abs(dx) + Math.abs(dy);
      if (travel > 6) { api2.moved = true; wrap.setPointerCapture?.(e.pointerId); }
      const r = wrap.getBoundingClientRect();
      if (ptrs.size === 1 && api2.moved) { const k = vb.w / r.width; vb.x -= dx * k; vb.y -= dy * k; schedule(); }
      else if (ptrs.size === 2) {
        const [a, b] = [...ptrs.values()], d = Math.hypot(a[0] - b[0], a[1] - b[1]);
        if (pinch) zoomAt(pinch / d, ((a[0] + b[0]) / 2 - r.left) / r.width, ((a[1] + b[1]) / 2 - r.top) / r.height);
        pinch = d;
      }
    });
    const end = (e) => { ptrs.delete(e.pointerId); pinch = 0; setTimeout(() => { api2.moved = false; }, 0); };
    wrap.addEventListener('pointerup', end); wrap.addEventListener('pointercancel', end);
    wrap.addEventListener('wheel', (e) => { e.preventDefault(); const r = wrap.getBoundingClientRect(); zoomAt(Math.exp(e.deltaY * 0.0015), (e.clientX - r.left) / r.width, (e.clientY - r.top) / r.height); }, { passive: false });
    const ro = typeof ResizeObserver === 'function' ? new ResizeObserver(schedule) : null; ro?.observe(wrap);
    update();
    api2.setHighlight = (ids) => {
      const set = ids ? new Set(ids) : null;
      for (const [id, [casing, line, e]] of edgeEls) {
        const on = !set || set.has(id), st = tv.styles && tv.styles[id];      // H14: Schatzkarte = Stärke nach Häufigkeit, Nebel gestrichelt
        const base = e.coast ? 4.5 : 3.8, w = st ? st.width : base, fog = !!(st && st.fog);
        casing.setAttribute('opacity', fog ? '0' : on ? String(0.9 * (st ? st.opacity : 1)) : '0.2');
        line.setAttribute('opacity', on ? String(st ? st.opacity : 1) : '0.25');
        line.setAttribute('stroke', fog ? '#cfd8dc' : e.color);
        if (fog) line.setAttribute('stroke-dasharray', st.dash); else line.removeAttribute('stroke-dasharray');
        line.setAttribute('stroke-linecap', fog ? 'butt' : 'round');
        casing.setAttribute('stroke-width', set && on ? String(w + 5.5) : String(w + 2.6));
        line.setAttribute('stroke-width', set && on ? String(w + 2) : String(w));
      }
    };
    api2.setHighlight(null);
    api2.dispose = () => { ro?.disconnect(); cancelAnimationFrame(raf); };
    return api2;
  }

  await initTreasure();       // H14
  paintBadges();
  await loadCourse();
  return {
    destroy() { destroyed = true; seq++; stopViews(); },
  };
}
