// Kantenfolge der Figur im Wegenetz (H11). Der Server meldet Kante und Versatz (scene3d.edge_id / edge_offset_m) sowie
// die Distanz entlang der gewählten Kantenfolge (route_distance_m). Dieses Modul legt daraus eine durchgehende Strecke
// aus Kanten mit Startdistanz u (= Distanz im Training) an und sagt voraus, auf welcher Kante es nach einem Knoten
// weitergeht (gewählte Kante der nächsten Kreuzung, sonst Standardroute), damit die Figur weich über Knoten läuft.
// Stimmt die Vorhersage nicht, baut der nächste Snapshot die Folge neu auf. Reine Anzeige.

const STRAIGHT_DEG = 20, SPAN_M = 12;
const BACK_KEEP_M = 1500;      // so weit hinter der Figur bleibt die Kantenfolge erhalten (H12: der Geist kann hinter dir laufen)

// Laufrichtung (Radiant) am Anfang bzw. Ende einer Kante, aus den ersten/letzten ~12 m des Pfads
function heading(edge, atEnd) {
  const pts = atEnd ? edge.path.slice().reverse() : edge.path;
  let acc = 0, far = pts[0];
  for (let i = 1; i < pts.length; i++) {
    acc += Math.hypot(pts[i][0] - far[0], pts[i][1] - far[1]); far = pts[i];
    if (acc >= SPAN_M) break;
  }
  const a = Math.atan2(far[1] - pts[0][1], far[0] - pts[0][0]);
  return atEnd ? a + Math.PI : a;
}

// Abbiegewinkel in Grad (positiv = links) und Richtungswort je Kante wie auf dem Server (courses/network.py)
export function turnDeg(incoming, outgoing) {
  if (!incoming) return 0;
  const d = heading(outgoing, false) - heading(incoming, true);
  return Math.atan2(Math.sin(d), Math.cos(d)) * 180 / Math.PI;
}
export function directions(incoming, outs) {
  const turns = outs.map((e) => turnDeg(incoming, e));
  let straight = 0;
  turns.forEach((t, i) => { if (Math.abs(t) < Math.abs(turns[straight])) straight = i; });
  const out = new Map();
  outs.forEach((e, i) => out.set(e.id, i === straight && Math.abs(turns[i]) < STRAIGHT_DEG ? 'geradeaus' : (turns[i] > 0 ? 'links' : 'rechts')));
  return out;
}

// net: { edges: Map(id → {id, from, to, len, model}), out: Map(node → [Kanten-IDs]), defaultOut(node), prevEdge(id) }
export function createRouteTrack(net) {
  let segs = [], chosen = new Map();
  const found = {};
  let self = null;       // H11b: scenery.js liest die Kantenfolge über net.track (Höhen bei „Weg folgt Band“)

  function nextEdge(id) {
    const edge = net.edges.get(id), node = edge.to, pick = chosen.get(node);
    const reverse = edge.data?.reverse_of || id + '~r';
    const options = (net.out.get(node) || []).filter(candidate => {
      const e = net.edges.get(candidate);
      return candidate !== reverse && !(e.data?.reverse_of && (e.data.ferry || e.data.display_only));
    });
    if (options.includes(pick)) return pick;
    if (edge.data?.reverse_of) {
      const route = net.data?.default_route || [], i = route.indexOf(edge.data.reverse_of);
      const predecessor = i >= 0 && route.length ? route[(i - 1 + route.length) % route.length] + '~r' : null;
      if (options.includes(predecessor)) return predecessor;
    }
    const fallback = net.defaultOut(node);
    if (options.includes(fallback)) return fallback;
    return options.sort((a, b) => Math.abs(turnDeg(edge.data, net.edges.get(a).data)) - Math.abs(turnDeg(edge.data, net.edges.get(b).data)))[0] || null;
  }
  function extend(uMax) {
    while (segs.length && segs[segs.length - 1].u1 < uMax) {
      const last = segs[segs.length - 1], id = nextEdge(last.id);
      if (!id) break;
      segs.push({ id, u0: last.u1, u1: last.u1 + net.edges.get(id).len });
    }
  }
  function prepend(uMin) {
    while (segs.length && segs[0].u0 > uMin) {
      const first = segs[0], id = net.prevEdge(first.id);
      if (!id) break;
      segs.unshift({ id, u0: first.u0 - net.edges.get(id).len, u1: first.u0 });
    }
  }
  function locate(u) {
    if (!segs.length) return null;
    if (u < segs[0].u0) prepend(u);
    if (u >= segs[segs.length - 1].u1) extend(u + 1);
    for (let i = 0; i < segs.length; i++) if (u < segs[i].u1 || i === segs.length - 1) return segs[i];
    return null;
  }

  self = {
    // sc = snapshot.scene3d (mit edge_id, edge_offset_m, route_distance_m); false, wenn die Angaben fehlen
    sync(sc) {
      if (!sc || !net.edges.has(sc.edge_id) || !Number.isFinite(sc.route_distance_m) || !Number.isFinite(sc.edge_offset_m)) return false;
      const e = net.edges.get(sc.edge_id), u0 = sc.route_distance_m - sc.edge_offset_m, nj = sc.next_junction;
      // gewählte Kante, sonst die Vorgabe des Servers (gewählte Route, H11c: z. B. Rundkante des Stadions)
      const pick = nj && (nj.chosen_edge_id || nj.default_edge_id);
      chosen = pick ? new Map([[nj.node_id, pick]]) : new Map();
      if (Array.isArray(sc.route_segments) && sc.route_segments.length) {
        const rows = sc.route_segments.filter(s => net.edges.has(s.edge_id) && Number.isFinite(s.start_m) && Number.isFinite(s.length_m) && s.length_m > 0);
        if (rows.length) {
          segs = rows.map(s => ({ id: s.edge_id, u0: s.start_m, u1: s.start_m + s.length_m, offset: s.edge_offset_m || 0 }));
          // Das letzte Segment kann nur den schon gelaufenen Teil enthalten.
          const last = segs[segs.length - 1];
          if (last.id === sc.edge_id && sc.route_distance_m >= last.u0 && sc.route_distance_m <= last.u1 + 0.01)
            last.u1 = last.u0 + net.edges.get(last.id).len - last.offset;
          extend(sc.route_distance_m + 600);
          return true;
        }
      }
      const turn = sc.route_turn;
      if (turn && net.edges.has(turn.edge_id) && Number.isFinite(turn.at_m) && Number.isFinite(turn.edge_offset_m) && sc.edge_id === turn.edge_id) {
        const old = segs.filter(s => s.u0 < turn.at_m).map(s => ({ ...s, u1: Math.min(s.u1, turn.at_m) }));
        segs = old;
        segs.push({ id: turn.edge_id, u0: turn.at_m, u1: turn.at_m + e.len - turn.edge_offset_m, offset: turn.edge_offset_m });
        extend(sc.route_distance_m + 600);
        return true;
      }
      const i = segs.findIndex((s) => s.id === sc.edge_id && Math.abs(s.u0 - (s.offset || 0) - u0) < 3);
      if (i >= 0) { segs.length = i + 1; segs[i].u0 = u0 + (segs[i].offset || 0); segs[i].u1 = u0 + e.len; }
      else { segs = segs.filter((s) => s.u1 <= u0 + 1); segs.push({ id: sc.edge_id, u0, u1: u0 + e.len }); }
      while (segs.length > 1 && segs[1].u0 < sc.route_distance_m - BACK_KEEP_M) segs.shift();
      extend(sc.route_distance_m + 600);
      return true;
    },
    reset() { segs = []; chosen = new Map(); },
    get ready() { return segs.length > 0; },
    // Weltlage (x, Höhe, −y) und Laufrichtung bei der Distanz u
    positionAt(u, out) {
      const s = locate(u); if (!s) return out;
      const p = net.edges.get(s.id).model.at(Math.max(0, Math.min((s.offset || 0) + u - s.u0, net.edges.get(s.id).len)), found);
      return out.set(p.x, p.h, -p.y);
    },
    tangentAt(u, out) {
      const s = locate(u); if (!s) return out;
      const p = net.edges.get(s.id).model.at(Math.max(0, Math.min((s.offset || 0) + u - s.u0, net.edges.get(s.id).len)), found);
      return out.set(p.tx, 0, -p.ty).normalize();
    },
    edgeAt(u) { const s = locate(u); return s ? { edge_id: s.id, offset: (s.offset || 0) + u - s.u0 } : null; },
    segments() { return segs.map((s) => ({ ...s })); },
  };
  net.track = self;
  return self;
}
