// Gespeicherte Kantenfolge eines Vergleichslaufs. Keine Vorhersage über eine
// bekannte Teilstrecke oder eine andere Insel hinaus.
export function ghostRouteSegment(segments, edges, distance) {
  if (!Array.isArray(segments) || !edges || !Number.isFinite(distance)) return null;
  let match = null;
  for (const s of segments) {
    if (!s || !edges.has(s.edge_id) || !Number.isFinite(s.start_m) ||
        !Number.isFinite(s.length_m) || s.length_m < 0) continue;
    if (distance >= s.start_m && distance <= s.start_m + s.length_m &&
        (!match || s.start_m >= match.start_m)) match = s;
  }
  if (!match) return null;
  const edge = edges.get(match.edge_id);
  const offset = (Number.isFinite(match.edge_offset_m) ? match.edge_offset_m : 0) + distance - match.start_m;
  return { edge, offset: Math.max(0, Math.min(edge.len, offset)) };
}
