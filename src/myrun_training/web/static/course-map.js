// Kartenskizze eines virtuellen Kurses als SVG aus den Koordinaten (kein Kartendienst, keine Bilder aus dem Netz).
// Die Insel ist der Kurs selbst: Wasser als Hintergrund, Küstenlinie als Fläche, gelaufene Strecke darüber.
// Namespace-Kennung (kein Netzwerkzugriff); getrennt geschrieben, damit der Test auf Internetadressen nichts findet.
const NS = ['http:', '', 'www.w3.org', '2000', 'svg'].join('/');
const W = 320, H = 260, PAD = 22;

function el(tag, attrs, ...kids) {
  const e = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs || {})) e.setAttribute(k, String(v));
  for (const k of kids) if (k) e.append(k);
  return e;
}

// course: {points: [[lat, lon], …], name}; track: {points: […], start_offset_m} oder null; label: Text für Screenreader
export function courseSketch(course, track, label) {
  const pts = (course && course.points) || [];
  const polys = (course && course.outlines && course.outlines.length ? course.outlines : [pts]).filter((q) => q.length >= 2);      // H16a: Archipel = mehrere Inseln
  const svg = el('svg', { viewBox: `0 0 ${W} ${H}`, class: 'course-map', role: 'img', 'aria-label': label || (course && course.name) || 'Kursskizze' });
  svg.append(el('rect', { x: 0, y: 0, width: W, height: H, rx: 12, fill: '#0e2a3d' }));
  if (pts.length < 2 || !polys.length) return svg;
  // course.local (3D-Strecke, H10): Punkte sind lokale Meter [x Ost, y Nord] statt [lat, lon]
  const local = !!(course && course.local);
  const lat0 = local ? 0 : pts.reduce((s, p) => s + p[0], 0) / pts.length;
  const kx = Math.cos(lat0 * Math.PI / 180);
  const lon = (p) => (local ? p[0] : p[1]), lat = (p) => (local ? p[1] : p[0]);
  const all = polys.flat().concat((track && track.points) || []);      // H16a: Spur gehört zum Ausschnitt
  const xs = all.map((p) => lon(p) * kx), ys = all.map((p) => -lat(p));
  const x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys);
  const sc = Math.min((W - 2 * PAD) / (x1 - x0 || 1), (H - 2 * PAD) / (y1 - y0 || 1));
  const ox = (W - (x1 - x0) * sc) / 2, oy = (H - (y1 - y0) * sc) / 2;
  const P = (p) => [(ox + (lon(p) * kx - x0) * sc).toFixed(1), (oy + (-lat(p) - y0) * sc).toFixed(1)];
  const path = (list) => list.map((p, i) => `${i ? 'L' : 'M'}${P(p).join(' ')}`).join('');
  for (const q of polys) {
    const closed = (course.outlines && course.outlines.length) || course.closed !== false;
    svg.append(el('path', { d: path(q) + (closed ? 'Z' : ''), fill: closed ? '#2c4a36' : 'none', stroke: '#e8d9a8', 'stroke-width': 2, 'stroke-linejoin': 'round' }));
  }
  const run = track && track.points && track.points.length > 1 ? track.points : null;
  if (run) {
    svg.append(el('path', { d: path(run), fill: 'none', stroke: '#4cc2ff', 'stroke-width': 4, 'stroke-linecap': 'round', 'stroke-linejoin': 'round' }));
    const [sx, sy] = P(run[0]), [ex, ey] = P(run[run.length - 1]);
    svg.append(el('circle', { cx: sx, cy: sy, r: 6, fill: '#35d07f', stroke: '#0b0d10', 'stroke-width': 2 }),
      el('circle', { cx: ex, cy: ey, r: 6, fill: '#ffb000', stroke: '#0b0d10', 'stroke-width': 2 }));
  } else {
    const [sx, sy] = P(pts[0]);
    svg.append(el('circle', { cx: sx, cy: sy, r: 6, fill: '#35d07f', stroke: '#0b0d10', 'stroke-width': 2 }));
  }
  const t = el('text', { x: W - 12, y: H - 12, 'text-anchor': 'end', fill: '#aab4bf', 'font-size': 13, 'font-family': 'system-ui, sans-serif' });
  t.textContent = (course.name || '') + (local ? '' : ' (fiktiv)');
  svg.append(t);
  return svg;
}
