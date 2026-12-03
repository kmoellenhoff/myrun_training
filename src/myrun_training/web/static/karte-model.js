// Inselkarte: reine Datenaufbereitung (keine Netzkommunikation, kein DOM). Aus einem 3D-Kurs mit Wegenetz
// (`course3d.network`, siehe docs/3D.md H11) entstehen Abzweige, Farben, Routen, Orte, Wahrzeichen und eine Höhenfläche.
// Nichts ist fest einprogrammiert: neue Kanten, Routen und Orte erscheinen automatisch.

// Farbpalette für Abzweige und Routen (gut unterscheidbar auf Karte und Meer)
export const PALETTE = ['#ff5a5f', '#ffd23f', '#3ddc97', '#b388ff', '#ff9f1c', '#00c2ff', '#f06292', '#9ccc65', '#ffffff', '#a1887f'];
export const COAST_COLOR = '#f4e3c1';

const fmtNum = (v, d = 1) => (Math.round(v * 10 ** d) / 10 ** d).toFixed(d).replace('.', ',');
export const fmtLen = (m) => (m >= 1000 ? `${fmtNum(m / 1000, 2)} km` : `${Math.round(m)} m`);

// Höhe entlang einer Kante bei Strecke d (lineare Interpolation im Profil [[d, h], …])
export function profileAt(profile, d) {
  if (!profile || !profile.length) return 0;
  if (d <= profile[0][0]) return profile[0][1];
  for (let i = 1; i < profile.length; i++) {
    if (d <= profile[i][0]) { const [d0, h0] = profile[i - 1], [d1, h1] = profile[i]; return d1 > d0 ? h0 + (h1 - h0) * (d - d0) / (d1 - d0) : h1; }
  }
  return profile[profile.length - 1][1];
}

function polyLen(path) { let s = 0; for (let i = 1; i < path.length; i++) s += Math.hypot(path[i][0] - path[i - 1][0], path[i][1] - path[i - 1][1]); return s; }

// Anstieg (m) einer Kantenfolge
export function ascent(edges) {
  let up = 0;
  for (const e of edges) { const p = e.elevation || []; for (let i = 1; i < p.length; i++) up += Math.max(0, p[i][1] - p[i - 1][1]); }
  return up;
}

export function buildModel(course) {
  const net = course.network;
  if (!net || !(net.edges || []).length) return null;
  const nodes = new Map(net.nodes.map((n) => [n.id, n]));
  const edges = new Map(net.edges.map((e) => [e.id, e]));
  const physical = net.edges.filter((e) => !e.reverse_of);
  const defIds = new Set(net.default_route || []);
  const coastNodes = new Set();
  for (const id of defIds) { const e = edges.get(id); if (e) { coastNodes.add(e.from); coastNodes.add(e.to); } }

  // Abzweige = zusammenhängende Kanten abseits der Standardroute (verbunden über Knoten, die nicht an der Küste liegen)
  const others = physical.filter((e) => !defIds.has(e.id));
  const parent = new Map(others.map((e) => [e.id, e.id]));
  const find = (x) => { while (parent.get(x) !== x) { parent.set(x, parent.get(parent.get(x))); x = parent.get(x); } return x; };
  const byNode = new Map();
  for (const e of others) for (const n of [e.from, e.to]) { if (coastNodes.has(n)) continue; (byNode.get(n) || byNode.set(n, []).get(n)).push(e.id); }
  for (const ids of byNode.values()) for (let i = 1; i < ids.length; i++) parent.set(find(ids[i]), find(ids[0]));
  const groups = new Map();
  for (const e of others) { const r = find(e.id); (groups.get(r) || groups.set(r, []).get(r)).push(e); }
  const branches = [...groups.values()].map((list, i) => {
    const inland = list.map((e) => [e.from, e.to]).flat().find((n) => !coastNodes.has(n));
    const name = (inland && nodes.get(inland)?.name) || list[0].name;
    return { id: `b${i}`, name, color: PALETTE[i % PALETTE.length], edges: list.map((e) => e.id), length_m: list.reduce((s, e) => s + e.length_m, 0), place: inland || null };
  });
  const branchOf = new Map();
  for (const b of branches) for (const id of b.edges) branchOf.set(id, b);

  // Routen: Länge, Abzweige, Anstieg; Farbe aus der Palette (nach Reihenfolge)
  const routes = (net.routes || []).map((r, i) => {
    const list = r.edges.map((id) => edges.get(id)).filter(Boolean);
    const used = [...new Set(list.map((e) => branchOf.get(e.reverse_of || e.id)).filter(Boolean))];
    return { id: r.id, name: r.name, length_m: r.length_m, edges: r.edges, branches: used, ascent_m: ascent(list), color: PALETTE[i % PALETTE.length], isDefault: r.edges.length === defIds.size && r.edges.every((id) => defIds.has(id)) };
  });

  const edgeList = physical.map((e) => ({ id: e.id, name: e.name, length_m: e.length_m, path: e.path, from: e.from, to: e.to, coast: defIds.has(e.id), color: defIds.has(e.id) ? COAST_COLOR : (branchOf.get(e.id)?.color || '#ffffff'), branch: branchOf.get(e.id) || null, elevation: e.elevation }));

  // Kreuzungen: Knoten mit mehreren Ausgängen oder Eingängen
  const outN = new Map(), inN = new Map();
  for (const e of physical) { outN.set(e.from, (outN.get(e.from) || 0) + 1); inN.set(e.to, (inN.get(e.to) || 0) + 1); }
  const junctions = net.nodes.map((n) => ({ ...n, junction: (outN.get(n.id) || 0) > 1 || (inN.get(n.id) || 0) > 1, coast: coastNodes.has(n.id) }));

  // Höhenstützpunkte entlang aller Kanten (alle ~35 m)
  const samples = [];
  for (const e of physical) {
    const L = e.length_m, n = Math.max(1, Math.round(L / 35));
    let k = 1; const cum = [0];
    for (let i = 1; i < e.path.length; i++) cum.push(cum[i - 1] + Math.hypot(e.path[i][0] - e.path[i - 1][0], e.path[i][1] - e.path[i - 1][1]));
    const total = cum[cum.length - 1] || 1;
    for (let s = 0; s <= n; s++) {
      const dist = (s / n) * total;
      while (k < cum.length - 1 && cum[k] < dist) k++;
      const a = e.path[k - 1], b = e.path[k], f = cum[k] > cum[k - 1] ? (dist - cum[k - 1]) / (cum[k] - cum[k - 1]) : 0;
      samples.push([a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f, profileAt(e.elevation, (dist / total) * L)]);
    }
  }

  // Ausdehnung
  const land = (course.scenery && course.scenery.land) || [];
  let x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity;
  for (const [x, y] of [...land, ...samples]) { x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y); }
  let hMin = Infinity, hMax = -Infinity;
  for (const s of samples) { hMin = Math.min(hMin, s[2]); hMax = Math.max(hMax, s[2]); }

  return { net, nodes, edges: edgeList, branches, routes, junctions, samples, land, bbox: { x0, x1, y0, y1 }, hMin, hMax, markers: course.markers || [], objects: (course.scenery && course.scenery.objects) || [], defaultRoute: net.default_route || [] };
}

// Höhenraster (Inverse-Distanz aus den Wegepunkten) über der Ausdehnung: {w, h, data: Float32Array} (Zeile 0 = Norden)
export function heightGrid(model, w = 180) {
  const { x0, x1, y0, y1 } = model.bbox, h = Math.max(2, Math.round(w * (y1 - y0) / (x1 - x0)));
  const data = new Float32Array(w * h), S = model.samples;
  const base = model.samples.reduce((a, s) => a + s[2], 0) / model.samples.length * 0.6;
  for (let j = 0; j < h; j++) for (let i = 0; i < w; i++) {
    const x = x0 + (i + 0.5) / w * (x1 - x0), y = y1 - (j + 0.5) / h * (y1 - y0);
    let sw = 0, sv = 0;
    sw = 1 / (500 ** 2 + 900) ** 1.4; sv = sw * base;      // weit weg von Wegen: Annäherung an die Küstenhöhe (kein Hochplateau)
    for (const q of S) { const wgt = 1 / ((q[0] - x) ** 2 + (q[1] - y) ** 2 + 900) ** 1.4; sw += wgt; sv += wgt * q[2]; }
    data[j * w + i] = sv / sw;
  }
  return { w, h, data };
}

// Höhenfarbe: tiefes Grün → Gelb → Braun → Weiß
const RAMP = [[0, [88, 148, 84]], [0.35, [150, 176, 92]], [0.65, [205, 170, 96]], [0.85, [160, 110, 74]], [1, [240, 236, 228]]];
// Vulkan (H16b): Basalt → Asche → rotbraun → Glut am Krater
const RAMP_VOLCANO = [[0, [62, 58, 56]], [0.35, [96, 88, 82]], [0.65, [128, 92, 72]], [0.85, [150, 70, 44]], [1, [236, 112, 52]]];
// Lagune (Lagunen-Atoll): türkis (Wasserlinie) → helles Mint → weißer Sand → warmes Dünengelb
const RAMP_LAGOON = [[0, [58, 168, 160]], [0.35, [140, 210, 186]], [0.65, [236, 226, 176]], [0.85, [226, 200, 134]], [1, [255, 250, 236]]];
// Nebel (Nebelinsel): dunkles Blaugrün (Wasserlinie) → Moos → Nebelgrau → helles Mondlicht
const RAMP_FOG = [[0, [44, 78, 82]], [0.35, [66, 110, 96]], [0.65, [112, 136, 130]], [0.85, [160, 172, 190]], [1, [228, 234, 248]]];
export const RAMPS = { tropical: RAMP, volcano: RAMP_VOLCANO, lagoon: RAMP_LAGOON, nebel: RAMP_FOG };
export function rampColor(t, theme = 'tropical') {
  const R = RAMPS[theme] || RAMP;
  t = Math.max(0, Math.min(1, t));
  for (let i = 1; i < R.length; i++) if (t <= R[i][0]) { const [t0, c0] = R[i - 1], [t1, c1] = R[i], f = (t - t0) / (t1 - t0); return c0.map((v, k) => Math.round(v + (c1[k] - v) * f)); }
  return R[R.length - 1][1];
}
// CSS-Verlauf für die Legende passend zur Farbskala
export function rampCss(theme = 'tropical') {
  const R = RAMPS[theme] || RAMP;
  return `linear-gradient(90deg, ${R.map(([t, c]) => `rgb(${c.join(',')}) ${Math.round(t * 100)}%`).join(', ')})`;
}
export { polyLen };
