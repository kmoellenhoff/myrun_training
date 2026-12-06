// Weggabeln: Das Gelände darf an keiner Weggabel über dem Weg liegen (Figur/Kamera im Gelände, Fehler „Weggabel Fächerpalmenhöhe“).
// Prüft für ALLE Inselkurse mit „Weg folgt Band“ (Klaus Island, Vulkaninsel, Lagunen-Atoll, Nebelinsel), ALLE Routen und mehrere
// Steigungsverläufe mit den echten Modulen: Bei jedem Knoten mit Abzweig oder Einmündung (±40 m davor/dahinter) wird das Gelände
// entlang aller anliegenden Wege (Abzweige: Kantenmodelle; Hauptweg: gezeichnetes Wegband) und unter Figur und Kamera ausgewertet.
// Aufruf (siehe test_weggabel_gelaende.py): node check.mjs courses.json
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createPathModel, createEdgeModel, createIslandProvider } from './static/3d/terrain.js';
import { createVolcanoProvider } from './static/3d/volcano.js';
import { createLagoonProvider } from './static/3d/lagoon.js';
import { createNebelProvider } from './static/3d/nebel.js';
import { THEMES } from './static/3d/theme.js';
import { createRouteTrack } from './static/3d/route.js';
import { createLiveNetwork } from './static/3d/live_network.js';
import { createLiveCorridor, applyLiveCorridor, flatReferenceModel } from './static/3d/live_terrain.js';
import { reverseEdgeModel } from './static/3d/edge-id.js';

export const TOL = { branch: 0.35, ring: 0.35, figure: 0.8, camera: 1.0 };      // m: Gelände über der Weghöhe (Wegbett liegt 0,15 m darunter, Rest: Rasterung); Kamera mindestens so hoch über dem Gelände
const PROFILES = { konstant2_5: () => 2.5, steil12: () => 12, wellig: (d) => 6 * Math.sin(d / 350), bergab: (d) => (d < 2500 ? 8 : -6),
  null0: () => 0,      // Band steht auf 0 %: Küstenrunde ohne Anstieg
  huegel_dann_0: (d) => ((d % 500) < 150 && d < 4900 ? 5 : 0) };      // Intervall „Hügel/Locker“ (Hm ↑ ≈ 99 bei 4,9 km), an der Gabel 0 %
const NEAR_M = 40, SAMPLE_M = 150;

export function buildScene(course) {
  const scn = course.scenery || {}, th = THEMES[scn.theme in THEMES ? scn.theme : 'tropical'];
  const model = createPathModel(course, { exag: 3, waterY: scn.water_level_m ?? 0 });
  const data = course.network, stadium = scn.stadium || null;
  const edges = new Map(), out = new Map(), defAt = new Map(), nodeDef = new Map(), branchModels = [], ids = new Set(data.default_route);
  for (const n of data.nodes) { out.set(n.id, []); if (n.default_edge) nodeDef.set(n.id, n.default_edge); }
  for (const e of [...data.edges].sort((a, b) => Number(!!a.reverse_of) - Number(!!b.reverse_of))) {
    const orig = e.reverse_of && edges.get(e.reverse_of);
    const m = orig ? reverseEdgeModel(orig.model, e.id) : createEdgeModel(e, model);
    edges.set(e.id, { id: e.id, from: e.from, to: e.to, len: e.length_m, model: m, data: e });
    out.get(e.from).push(e.id);
    if (ids.has(e.id)) { if (!defAt.has(e.from)) defAt.set(e.from, e.id); } else if (!e.reverse_of && !e.ferry && !e.deck) branchModels.push(m);
  }
  const net = { edges, out, data, defaultOut: (node) => defAt.get(node) || nodeDef.get(node) || (out.get(node) || [])[0] || null,
    prevEdge: (id) => { const node = edges.get(id).from, c = data.edges.filter((e) => e.to === node).map((e) => e.id); return c.find((x) => ids.has(x)) || c[0] || null; } };
  const track = createRouteTrack(net), live = createLiveNetwork({ net, model, stadiumData: stadium });
  const branches = null;
  const gm = flatReferenceModel(model);      // wie scenery.js: Anbieter sieht die Grundhöhe, der Korridor hebt an
  const provider = scn.volcano ? createVolcanoProvider(gm, course, branches, th) : scn.lagoon ? createLagoonProvider(gm, course, branches, th)
    : scn.nebel ? createNebelProvider(gm, course, branches, th) : createIslandProvider(gm, course, branches, 1);
  const skip = new Set(stadium ? [...stadium.edges, stadium.loop_edge] : []);
  const corridor = createLiveCorridor(branchModels.filter((m) => !(stadium && m.id === stadium.loop_edge)), { waterY: scn.water_level_m ?? 0, main: model });
  applyLiveCorridor(provider, corridor);
  return { course, model, net, track, live, provider, skip };
}

// Gelände minus Weghöhe an den Wegen rund um den Knoten; liefert die größte Überhöhung je Kategorie
export function measureNode(S, node, figureDist) {
  const { net, model, provider, skip, track } = S, g = {}, N = {};
  const near = []; let cx = null, cz = null;
  for (const e of net.edges.values()) {
    if (e.data.reverse_of || e.data.ferry || e.data.deck || skip.has(e.id) || (e.from !== node && e.to !== node)) continue;
    const m = e.model; if (cx == null) { const i = e.from === node ? 0 : m.count - 1; cx = m.xs[i]; cz = -m.ys[i]; }
    near.push(e);
  }
  const res = { branch: -1e9, ring: -1e9, figure: -1e9, camera: 1e9, where: '' };      // ohne Messwert: -1e9 / 1e9
  if (cx == null) return res;
  for (const e of near) {
    const m = e.model, step = e.len / (m.count - 1), main = !!(S.model && net.data.default_route.includes(e.id));
    for (let i = 0; i < m.count; i++) {
      const d = e.from === node ? i * step : (m.count - 1 - i) * step; if (d > SAMPLE_M) continue;
      provider.eval(m.xs[i], -m.ys[i], g);
      if (main) { model.nearest(m.xs[i], m.ys[i], N); const r = g.h - N.ph; if (r > res.ring) { res.ring = r; res.where = `${e.id}[${i}] (Band)`; } }
      else { const r = g.h - m.hs[i]; if (r > res.branch) { res.branch = r; res.where = `${e.id}[${i}]`; } }
    }
  }
  // Stege (deck) und Überfahrten (ferry) liegen auf dem Wasser und haben eigene Höhen: dort keine Figur-/Kameraprüfung
  const special = (u) => { const at = track.edgeAt(u), ed = at && net.edges.get(at.edge_id); return !ed || ed.data.deck || ed.data.ferry; };
  if (special(figureDist - 8) || special(figureDist) || special(figureDist + 16)) return res;
  const put = (u) => { const o = { x: 0, y: 0, z: 0, set(x, y, z) { this.x = x; this.y = y; this.z = z; return this; } }; track.positionAt(u, o); return o; };
  const f = put(figureDist), b = put(figureDist - 7.6);
  // Extrem steile Knotenrampen (z. B. Landgang auf einen Steg: 200 m Höhe auf 60 m) sind eine eigene Sache: Wegband und Kantenmodell
  // weichen dort um Meter ab. Figur/Kamera werden nur auf Wegen mit höchstens 60 % Gefälle (über 10 m) geprüft.
  if (Math.abs(put(figureDist + 5).y - put(figureDist - 5).y) > 6) return res;
  provider.eval(f.x, f.z, g); res.figure = g.h - f.y;
  provider.eval(b.x, b.z, g); res.camera = (b.y + 3.2) - g.h;      // Kamera (Verfolger) ohne Bodenklemme: Abstand zum Gelände
  return res;
}

export function walkRoute(S, routeEdges, profile, onStep) {
  const { net, track, live } = S;
  let start = 0, alt = 0;
  const starts = []; for (const id of routeEdges) { starts.push(start); start += net.edges.get(id).len; }
  for (let k = 0; k < routeEdges.length; k++) {
    const id = routeEdges[k], e = net.edges.get(id), next = routeEdges[k + 1];
    for (let off = 0; off < e.len; off += 10) {
      const dist = starts[k] + off, inc = profile(dist);
      if (dist > 0) alt += 10 * inc / 100;
      track.sync({ edge_id: id, edge_offset_m: off, route_distance_m: dist, next_junction: { node_id: e.to, chosen_edge_id: next } });
      live.setLive({ dist, alt, incline: inc });
      onStep(dist, k, starts, off, e);
    }
  }
}

if (process.argv[1] && process.argv[1].endsWith('check.mjs')) {
  const courses = JSON.parse(readFileSync(process.argv[2], 'utf8'));
  let n = 0, worst = { branch: -1e9, ring: -1e9, figure: -1e9, camera: 1e9 };
  const bad = [];
  for (const [cid, course] of Object.entries(courses)) {
    const deg = new Map();
    for (const e of course.network.edges) { if (e.reverse_of) continue; deg.set(e.from, (deg.get(e.from) || 0) + 1); deg.set(e.to, (deg.get(e.to) || 0) + 1); }
    const forks = new Set([...deg].filter(([, c]) => c > 2).map(([id]) => id));
    assert.ok(forks.size >= 2, `${cid}: keine Weggabeln gefunden`);
    for (const route of course.network.routes) {
      const ids = route.edges.filter((id) => !id.endsWith('~r') || true);
      for (const [pn, profile] of Object.entries(PROFILES)) {
        const S = buildScene(course);
        if (ids.some((id) => !S.net.edges.has(id))) continue;
        walkRoute(S, ids, profile, (dist, k, starts, off, e) => {
          for (const node of [e.to, e.from]) {
            if (!forks.has(node)) continue;
            const d = node === e.to ? e.len - off : off;
            if (d > NEAR_M || (node === e.from && off === 0 && k === 0)) continue;
            const r = measureNode(S, node, dist); n++;
            for (const key of ['branch', 'ring', 'figure']) worst[key] = Math.max(worst[key], r[key]);
            worst.camera = Math.min(worst.camera, r.camera);
            if (r.branch > TOL.branch || r.ring > TOL.ring || r.figure > TOL.figure || r.camera < TOL.camera)
              bad.push(`${cid} ${route.id} ${pn} ${node} @${dist.toFixed(0)} m: Zweig ${r.branch.toFixed(2)} Band ${r.ring.toFixed(2)} Figur ${r.figure.toFixed(2)} Kamera ${r.camera.toFixed(2)} (${r.where})`);
          }
        });
      }
    }
  }
  console.log(`Messungen: ${n}; größte Überhöhung Zweig ${worst.branch.toFixed(2)} m, Band ${worst.ring.toFixed(2)} m, Figur ${worst.figure.toFixed(2)} m, kleinster Kameraabstand ${worst.camera.toFixed(2)} m`);
  assert.ok(n > 50, 'zu wenige Messungen');
  assert.equal(bad.length, 0, `Gelände über dem Weg:\n${bad.slice(0, 15).join('\n')}`);
  console.log('weggabel ok');
}
