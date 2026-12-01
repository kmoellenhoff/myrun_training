// H16a: 2D-Übersicht des Klaus-Archipels (SVG): beide Inseln an ihrer GPS-Lage zueinander, die Fährlinie zwischen den Anlegern und
// die Namen. Reine Zeichenfunktion ohne Netzzugriff: die Kurse (je Insel der erweiterte Kurs mit `archipelago`/`scenery.ferry`) kommen
// von der Seite. buildArchipelagoMap(courses[]) → { svg, islands: [{id, name, x, y}], ferries: [{from, to, km}], bbox }
const SVGNS = ['http:', '', 'www.w3.org', '2000', 'svg'].join('/');
const EARTH_R = 6371000;
const K = Math.PI / 180 * EARTH_R;

function el(tag, attrs, ...kids) {
  const e = document.createElementNS(SVGNS, tag);
  for (const [k, v] of Object.entries(attrs || {})) if (v != null) e.setAttribute(k, String(v));
  for (const c of kids.flat()) if (c != null) e.append(c instanceof Node ? c : document.createTextNode(String(c)));
  return e;
}

// lokale Meter einer Insel -> Meter im gemeinsamen System (x Ost, y Nord um den Ursprung der ersten Insel)
export function toCommon(course, ref, x, y) {
  const lat = course.geo.origin_lat + y / K, lon = course.geo.origin_lon + x / (K * Math.cos(course.geo.origin_lat * Math.PI / 180));
  return [(lon - ref.origin_lon) * Math.cos(ref.origin_lat * Math.PI / 180) * K, (lat - ref.origin_lat) * K];
}

export function buildArchipelagoMap(courses, opts = {}) {
  const list = courses.filter((c) => c && c.geo && c.scenery && c.scenery.ferry);
  const ref = list[0].geo;
  const byId = new Map(list.map((c) => [c.archipelago ? c.archipelago.island : c.id, c]));
  const pts = [], shapes = [], labels = [], islands = [], ferries = [];
  for (const c of list) {
    const id = c.archipelago ? c.archipelago.island : c.id;
    const land = (c.scenery.land || []).map(([x, y]) => toCommon(c, ref, x, y));
    pts.push(...land);
    const path = (c.path || []).filter((_, i) => i % 6 === 0).map(([x, y]) => toCommon(c, ref, x, y));
    const cx = land.reduce((a, p) => a + p[0], 0) / (land.length || 1), cy = land.reduce((a, p) => a + p[1], 0) / (land.length || 1);
    islands.push({ id, name: (c.name || id).replace(/ \(.*\)$/, ''), x: cx, y: Math.max(...land.map((p) => p[1])) + 330 });
    shapes.push(el('polygon', { points: land.map((p) => `${p[0].toFixed(1)},${(-p[1]).toFixed(1)}`).join(' '), fill: c.scenery.theme === 'volcano' ? '#6b5348' : c.scenery.theme === 'lagoon' ? '#f1e6b8' : c.scenery.theme === 'nebel' ? '#5f7f78' : '#e3c88f', stroke: '#f2e6c4', 'stroke-width': 90, 'stroke-linejoin': 'round' }));
    shapes.push(el('polyline', { points: [...path, path[0]].map((p) => `${p[0].toFixed(1)},${(-p[1]).toFixed(1)}`).join(' '), fill: 'none', stroke: '#e5a43a', 'stroke-width': 3.5, 'vector-effect': 'non-scaling-stroke', 'stroke-linejoin': 'round' }));
  }
  const dock = (c, f) => toCommon(c, ref, f.x, f.y);
  const lines = [], seen = new Set();
  for (const c of list) {
    const from = c.archipelago ? c.archipelago.island : c.id;
    for (const f of c.scenery.ferries || [c.scenery.ferry]) {
      const to = byId.get(f.to_island), key = [from, f.to_island].sort().join('|');
      if (!to || seen.has(key)) continue;       // eine Linie je Inselpaar (beide Richtungen)
      seen.add(key);
      const back = (to.scenery.ferries || [to.scenery.ferry]).find((g) => g.to_island === from) || f;
      const a = dock(c, f), b = dock(to, back), km = Math.hypot(a[0] - b[0], a[1] - b[1]) / 1000, bridge = f.style === 'bridge', lantern = f.style === 'lantern';
      ferries.push({ from: islands.find((i) => i.id === from).name, to: f.to_name, km, style: f.style });
      lines.push(el('line', { x1: a[0], y1: -a[1], x2: b[0], y2: -b[1], stroke: bridge ? '#8a5a2b' : lantern ? '#ffd592' : '#0b3d5c', 'stroke-width': bridge ? 7 : 5, 'stroke-dasharray': bridge ? null : lantern ? '4 12' : '14 10', 'vector-effect': 'non-scaling-stroke', 'stroke-linecap': 'round' }));
      for (const p of [a, b]) lines.push(el('circle', { cx: p[0], cy: -p[1], r: 9, fill: '#fff', stroke: bridge ? '#8a5a2b' : '#0b3d5c', 'stroke-width': 3, 'vector-effect': 'non-scaling-stroke' }));
      const fr = bridge ? 0.5 : 0.78, mx = a[0] + (b[0] - a[0]) * fr, my = -(a[1] + (b[1] - a[1]) * fr);
      if (!bridge && !lantern) lines.push(el('path', { d: 'M-14 0 L14 0 L9 7 L-9 7 Z M0 0 V-12 L8 -5 H0', fill: '#fff', stroke: '#0b3d5c', 'stroke-width': 1.6, transform: `translate(${mx} ${my - 40}) scale(${Math.max(1, km * 2)})` }));
      labels.push({ x: lantern ? mx - 1900 : mx, y: lantern ? -my + 330 : my + (bridge ? -330 : 420), text: `${bridge ? 'Brücke' : lantern ? 'Nebelboot' : 'Fähre'}, ${km.toFixed(1).replace('.', ',')} km`, cls: 'ferry' });
    }
  }
  // C3: Start-Flaggen für Routen mit eigenem Startpunkt (opts.starts: [{island, node, label}], Knoten des erweiterten Inselkurses)
  const flags = [];
  for (const st of opts.starts || []) {
    const c = byId.get(st.island), n = c && ((c.network || {}).nodes || []).find((x) => x.id === st.node);
    if (!n) continue;
    const p = toCommon(c, ref, n.x, n.y);
    flags.push({ x: p[0], y: p[1], label: st.label });
  }
  const flagEls = flags.map((f, i) => el('g', { transform: `translate(${f.x.toFixed(1)} ${(-f.y).toFixed(1)}) scale(34)` },
    el('path', { d: 'M0 8 V-10 L10 -6 L0 -2', fill: '#e5201b', stroke: '#222', 'stroke-width': 1.3, 'vector-effect': 'non-scaling-stroke', 'stroke-linejoin': 'round' })));
  const flagLabels = flags.map((f) => el('text', { x: f.x, y: -f.y + 640, 'text-anchor': 'middle', fill: '#fff', stroke: '#10303f', 'stroke-width': 5, 'paint-order': 'stroke', 'font-size': 400 }, f.label));
  const xs = pts.map((p) => p[0]), ys = pts.map((p) => -p[1]);
  const pad = 1500, padX = 1600, bbox = { x: Math.min(...xs) - padX, y: Math.min(...ys) - pad, w: Math.max(...xs) - Math.min(...xs) + 2 * padX, h: Math.max(...ys) - Math.min(...ys) + 2 * pad };
  const svg = el('svg', { class: 'karte-svg arch-svg', role: 'img', 'aria-label': 'Übersicht des Klaus-Archipels mit Fährlinie', viewBox: `${bbox.x} ${bbox.y} ${bbox.w} ${bbox.h}`, preserveAspectRatio: 'xMidYMid meet' },
    el('rect', { x: bbox.x - 5000, y: bbox.y - 5000, width: bbox.w + 10000, height: bbox.h + 10000, fill: '#1c6f8a' }), shapes, lines, flagEls, flagLabels,
    islands.map((i) => el('text', { x: i.x, y: -i.y, 'text-anchor': 'middle', fill: '#fff', stroke: '#10303f', 'stroke-width': 6, 'paint-order': 'stroke', 'font-size': Math.round(bbox.w / 38), 'font-weight': 700 }, i.name)),
    labels.map((l) => el('text', { x: l.x, y: -l.y, 'text-anchor': 'middle', fill: '#fff', stroke: '#10303f', 'stroke-width': 5, 'paint-order': 'stroke', 'font-size': Math.round(bbox.w / 40) }, l.text)),
    el('rect', { x: bbox.x + bbox.w * 0.04, y: bbox.y + bbox.h - bbox.h * 0.07, width: 5000, height: bbox.h * 0.012, fill: '#fff', stroke: '#10303f', 'stroke-width': 2 }),
    el('text', { x: bbox.x + bbox.w * 0.04 + 2500, y: bbox.y + bbox.h - bbox.h * 0.085, 'text-anchor': 'middle', fill: '#fff', stroke: '#10303f', 'stroke-width': 4, 'paint-order': 'stroke', 'font-size': Math.round(bbox.w / 45) }, '5 km'));
  return { svg, islands, ferries, flags, bbox };
}
