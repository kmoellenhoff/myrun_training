// Ortsgebundene Kulisse nur dort nachführen, wo sich ein Weg tatsächlich geändert hat.
// Weltkoordinaten X/Z; keine Abhängigkeit von Three.js oder vom Rendering.
export function createGroundAnchors({ invalidateShadows = () => {}, cell = 64, reach = 50 } = {}) {
  const cells = new Map(), pending = new Map();
  const key = (x, z) => `${x},${z}`;
  const coord = (v) => Math.floor(v / cell);
  function bucket(map, x, z) {
    const k = key(x, z);
    if (!map.has(k)) map.set(k, new Set());
    return map.get(k);
  }
  // apply() liest die aktuelle Boden-/Weghöhe und gibt true bei sichtbarer Änderung zurück.
  // flush() fasst teure Instanzpuffer-/Bounds-Updates über alle Anker einer Mesh zusammen.
  function add({ x, z, apply, flush = null }) {
    const a = { x, z, apply, flush, cx: coord(x), cz: coord(z) };
    bucket(cells, a.cx, a.cz).add(a);
    return a;
  }
  function eachBox(map, x0, z0, x1, z1, fn) {
    for (let x = coord(x0); x <= coord(x1); x++) for (let z = coord(z0); z <= coord(z1); z++) {
      const entries = map.get(key(x, z));
      if (entries) for (const a of entries) fn(a);
    }
  }
  function mark(a) { bucket(pending, a.cx, a.cz).add(a); }
  function update(segments, focus, radius, areas = []) {
    for (const s of segments) {
      const dx = s.x2 - s.x1, dz = s.z2 - s.z1, len2 = dx * dx + dz * dz;
      eachBox(cells, Math.min(s.x1, s.x2) - reach, Math.min(s.z1, s.z2) - reach,
        Math.max(s.x1, s.x2) + reach, Math.max(s.z1, s.z2) + reach, (a) => {
          const t = len2 ? Math.max(0, Math.min(1, ((a.x - s.x1) * dx + (a.z - s.z1) * dz) / len2)) : 0;
          if (Math.hypot(a.x - s.x1 - dx * t, a.z - s.z1 - dz * t) <= reach) mark(a);
        });
    }
    for (const area of areas) {
      eachBox(cells, area.x - area.radius, area.z - area.radius, area.x + area.radius, area.z + area.radius,
        (a) => { if (Math.hypot(a.x - area.x, a.z - area.z) <= area.radius) mark(a); });
    }
    step(focus, radius);
  }
  function step(focus, radius) {
    if (!pending.size) return;
    const flushes = new Set(); let changed = false;
    eachBox(pending, focus.x - radius, focus.z - radius, focus.x + radius, focus.z + radius, (a) => {
      if (Math.hypot(a.x - focus.x, a.z - focus.z) > radius) return;
      const k = key(a.cx, a.cz), entries = pending.get(k);
      entries.delete(a); if (!entries.size) pending.delete(k);
      if (a.apply()) { changed = true; if (a.flush) flushes.add(a.flush); }
    });
    for (const flush of flushes) flush();
    if (changed) invalidateShadows();
  }
  return { add, update, step };
}
