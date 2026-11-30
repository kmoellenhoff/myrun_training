// Seite „Inselkarte“: 2D-Karte (SVG) und 3D-Ansicht der Insel. Alles wird zur Laufzeit aus dem Kurs mit Wegenetz
// gebaut (GET /api/courses3d, GET /api/courses3d/<id>): neue Routen, Kanten und Orte erscheinen von selbst.
// Reine Anzeige: sendet nichts an das Laufband.
import { h, clear, store } from '../util.js';
import { api } from '../api.js';
import { detectDevice } from '../3d/device.js';
import { buildModel, heightGrid, rampColor, fmtLen, COAST_COLOR } from '../karte-model.js';

const KEY_QUALITY = 'myrun3d.quality';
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
  chest: { name: 'Schatztruhe (km-Marke)', draw: () => [s('rect', { x: -6, y: -4, width: 12, height: 8, rx: 1.5, fill: '#673d27', stroke: '#daa755', 'stroke-width': 1.6 })] },
  generic: { name: 'Sehenswürdigkeit', draw: () => [s('circle', { cx: 0, cy: 0, r: 5, fill: '#fff', stroke: '#222', 'stroke-width': 1.2 })] },
};
const SKIP_TYPES = new Set(['palm', 'rock', 'bush', 'tree', 'chest', 'duck']);     // Kulisse bzw. durch km-Marken vertreten; Gummiente bleibt versteckt (Easter Egg)
const symbolOf = (type) => SYMBOLS[type] || SYMBOLS.generic;
const dot = (color) => h('span', { class: 'karte-dot', style: `background:${color}` });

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

  const title = h('h1', null, 'Inselkarte');
  const courseSel = h('select', { class: 'karte-course hidden', 'aria-label': 'Insel' });
  const tab2d = h('button', { type: 'button', class: 'btn small', 'aria-pressed': 'false', onclick: () => setMode('2d') }, '2D-Karte');
  const tab3d = h('button', { type: 'button', class: 'btn small', 'aria-pressed': 'false', onclick: () => setMode('3d') }, '3D-Ansicht');
  const chips = h('div', { class: 'karte-chips', role: 'group', 'aria-label': 'Route hervorheben' });
  const box = h('div', { class: 'karte-box' });
  const info = h('div', { class: 'karte-info', role: 'status' }, 'Route wählen oder auf Kreuzung und Weg tippen.');
  const legend = h('div', { class: 'karte-legend' });
  root.append(h('div', { class: 'karte-head' }, title, courseSel, h('div', { class: 'karte-tabs' }, tab2d, tab3d)), chips, box, info, legend,
    h('p', { class: 'muted karte-foot' }, FOOTNOTE));

  const message = (t) => { clear(box); box.append(h('div', { class: 'karte-msg' }, t)); };
  const routeById = (id) => (model ? model.routes.find((r) => r.id === id) : null);

  // ------------------------------------------------------------ Kurs laden
  async function loadCourse() {
    const my = ++seq;
    message('Karte wird geladen …');
    try {
      const list = (await api.courses3d()).courses || [];
      const withNet = list.filter((c) => c.routes && c.routes.length);
      if (!withNet.length) { message('Es gibt noch keine Insel mit Wegenetz.'); return; }
      if (!courseId || !withNet.some((c) => c.id === courseId)) courseId = (withNet.find((c) => c.id === 'klaus_island') || withNet[0]).id;
      clear(courseSel);
      for (const c of withNet) courseSel.append(h('option', { value: c.id, selected: c.id === courseId }, c.name));
      courseSel.classList.toggle('hidden', withNet.length < 2);
      const c = await api.course3dById(courseId);
      if (destroyed || my !== seq) return;
      course = c; model = buildModel(c);
      if (!model) { message('Dieser Kurs hat kein Wegenetz.'); return; }
      if (selected && !routeById(selected)) selected = null;
      paintChips(); paintLegend();
      await show();
    } catch (e) { console.error(e); if (!destroyed) message(`Karte konnte nicht geladen werden: ${e.message}`); }
  }
  courseSel.addEventListener('change', () => { courseId = courseSel.value; selected = null; stopViews(); loadCourse(); });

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
    for (const n of model.junctions) if (n.name) labels.push({ text: n.name, x: n.x, y: n.y, kind: n.coast ? 'junction' : 'place', priority: n.coast ? 2 : 6 });
    for (const o of model.objects) if (o.label && !SKIP_TYPES.has(o.type)) labels.push({ text: o.label, x: o.x, y: o.y, kind: 'object', priority: 4 });
    const savedExag = Number(store(KEY_EXAG));
    const exag0 = Number.isFinite(savedExag) && savedExag >= 1 && savedExag <= 10 && store(KEY_EXAG) != null ? Math.round(savedExag) : 6;
    const exagOut = h('output', { class: 'karte-exag-val' }, `${exag0}×`);
    const exagIn = h('input', { type: 'range', min: '1', max: '10', step: '1', value: String(exag0), 'aria-label': 'Überhöhung 1× bis 10×' });
    box.append(h('label', { class: 'karte-exag' }, h('span', null, 'Überhöhung'), exagIn, exagOut));
    const num = (k, d) => (query && query.get(k) != null && Number.isFinite(Number(query.get(k))) ? Number(query.get(k)) : d);
    try {
      const mod = await import('../3d/islandmap.js');
      if (destroyed || my !== seq || mode !== '3d') return;
      const m = await mod.createIslandMap3d(canvas, course, { quality, exag: exag0, edges: model.edges.map((e) => ({ id: e.id, path: e.path, color: e.color })), labels, az: num('az', 225), tilt: num('tilt', 38), dist: query && query.get('dist') ? num('dist', undefined) : undefined });
      if (destroyed || my !== seq || mode !== '3d') { m.dispose(); return; }
      map3d = m;
      let exagTimer = 0;
      exagIn.addEventListener('input', () => {
        const v = Number(exagIn.value); exagOut.textContent = `${v}×`;
        store(KEY_EXAG, String(v));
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
    const ids = r ? r.edges : null;
    if (map2d) map2d.setHighlight(ids);
    if (map3d) map3d.setHighlight(ids);
    if (r) info.textContent = `${r.name} · ${fmtLen(r.length_m)} · Anstieg ${Math.round(r.ascent_m)} m · ${r.branches.length ? 'Abzweige: ' + r.branches.map((b) => b.name).join(', ') : 'nur Küstenweg'}`;
    else info.textContent = 'Route wählen oder auf Kreuzung und Weg tippen.';
  }
  function pick(id) { selected = selected === id ? null : id; applySelection(); }

  function paintChips() {
    clear(chips);
    chips.append(h('button', { type: 'button', class: 'chip-route', 'data-route': '', 'aria-pressed': 'true', onclick: () => { selected = null; applySelection(); } }, 'Alle Wege'));
    for (const r of model.routes) chips.append(h('button', { type: 'button', class: 'chip-route', 'data-route': r.id, 'aria-pressed': 'false', onclick: () => pick(r.id) }, dot(r.isDefault ? COAST_COLOR : (r.branches[0] ? r.branches[0].color : r.color)), r.name));
  }

  function paintLegend() {
    clear(legend);
    const rows = model.routes.map((r) => h('tr', { 'data-route': r.id, onclick: () => pick(r.id) },
      h('td', null, r.name), h('td', { class: 'num' }, fmtLen(r.length_m)), h('td', { class: 'num' }, `${Math.round(r.ascent_m)} m`),
      h('td', null, r.branches.length ? r.branches.map((b) => h('span', { class: 'karte-tag' }, dot(b.color), b.name)) : 'nur Küstenweg')));
    legend.append(h('h2', null, 'Routen'), h('div', { class: 'karte-tablewrap' }, h('table', { class: 'karte-table' },
      h('thead', null, h('tr', null, h('th', null, 'Route'), h('th', null, 'Länge'), h('th', null, 'Anstieg'), h('th', null, 'Verlauf (Abzweige)'))), h('tbody', null, rows))));
    const types = [...new Set(model.objects.filter((o) => o.label && !SKIP_TYPES.has(o.type)).map((o) => o.type))];
    const sym = (type) => { const svg = s('svg', { width: 24, height: 24, viewBox: '-12 -12 24 24', 'aria-hidden': 'true' }, symbolOf(type).draw()); return svg; };
    const items = [
      h('li', null, dot(COAST_COLOR), 'Küstenweg (Standardroute)'),
      ...model.branches.map((b) => h('li', null, dot(b.color), `Abzweig ${b.name} (${fmtLen(b.length_m)})`)),
      ...types.map((t) => h('li', null, sym(t), model.objects.find((o) => o.type === t && o.label).label)),
      model.markers.some((m) => m.type === 'km') ? h('li', null, sym('chest'), 'Schatztruhe an jedem Kilometer (km-Marke)') : null,
      h('li', null, h('span', { class: 'karte-junction' }), 'Kreuzung / Ort (mit Namen)'),
    ];
    legend.append(h('h2', null, 'Legende'), h('ul', { class: 'karte-symbols' }, items),
      h('div', { class: 'karte-ramp' }, h('span', null, `${Math.round(Math.max(0, model.hMin))} m`), h('div', { class: 'karte-rampbar' }), h('span', null, `${Math.round(model.hMax)} m`), h('span', { class: 'muted' }, 'Höhe (aus den Wegprofilen)')));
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
    for (let k = 0; k < grid.data.length; k++) { const c = rampColor((grid.data[k] - Math.min(0, model.hMin)) / span); img.data.set([c[0], c[1], c[2], 255], k * 4); }
    g2.putImageData(img, 0, 0);
    const poly = model.land.map((p) => `${p[0].toFixed(1)},${(-p[1]).toFixed(1)}`).join(' ');
    svg.append(s('defs', null, s('clipPath', { id: 'karte-land' }, s('polygon', { points: poly }))),
      s('rect', { x: full.x - 4000, y: full.y - 4000, width: full.w + 8000, height: full.h + 8000, fill: '#1c6f8a' }),
      s('polygon', { points: poly, fill: '#e3c88f', stroke: '#f2e6c4', 'stroke-width': 22, 'stroke-linejoin': 'round' }),
      s('image', { x: x0, y: -y1, width: x1 - x0, height: y1 - y0, href: cv.toDataURL(), preserveAspectRatio: 'none', 'clip-path': 'url(#karte-land)', style: 'image-rendering:auto' }),
      s('polygon', { points: poly, fill: 'none', stroke: '#f7ecd0', 'stroke-width': 3, 'vector-effect': 'non-scaling-stroke' }));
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
        info.textContent = `${e.name || e.id} · ${fmtLen(e.length_m)} · Anstieg ${Math.round(up)} m${e.coast ? '' : ` · Abzweig ${e.branch ? e.branch.name : ''}`}`;
      });
      gEdges.append(casing, line, hit); edgeEls.set(e.id, [casing, line]);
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
      if (!o.label || SKIP_TYPES.has(o.type)) continue;
      addSymbol(symbolOf(o.type).draw(), o.x, o.y);
      addLabel(o.label, o.x, o.y, 'karte-obj', 4, 0, -16);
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
      for (const [id, [casing, line]] of edgeEls) {
        const on = !set || set.has(id);
        casing.setAttribute('opacity', on ? '0.9' : '0.2'); line.setAttribute('opacity', on ? '1' : '0.25');
        casing.setAttribute('stroke-width', set && on ? '10' : (model.edges.find((e) => e.id === id).coast ? '7' : '6'));
        line.setAttribute('stroke-width', set && on ? '6.5' : (model.edges.find((e) => e.id === id).coast ? '4.5' : '3.8'));
      }
    };
    api2.dispose = () => { ro?.disconnect(); cancelAnimationFrame(raf); };
    return api2;
  }

  await loadCourse();
  return {
    destroy() { destroyed = true; seq++; stopViews(); },
  };
}
