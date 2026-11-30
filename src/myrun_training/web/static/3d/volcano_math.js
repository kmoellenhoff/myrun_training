// H16b: Rechenhilfen der Vulkaninsel ohne three.js (damit sie sich in Node prüfen lassen). Das Kegelmodell entspricht
// courses/volcano_model.py (`Volcano.cone_height`); die Werte kommen aus `course.scenery.volcano`. Reine Anzeige.
const TAU = Math.PI * 2;
const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
const mix = (a, b, t) => a + (b - a) * t;
export const smoothstep = (a, b, v) => { const t = clamp((v - a) / (b - a), 0, 1); return t * t * (3 - 2 * t); };

// Küstenradius beim Winkel theta (Radiant, gegen den Uhrzeigersinn ab Ost), linear zwischen den 5-Grad-Stützwerten
export function coastRadius(vol, theta) {
  const n = vol.radii.length, f = (((theta % TAU) + TAU) % TAU) / TAU * n, i = Math.floor(f) % n, t = f - Math.floor(f);
  return mix(vol.radii[i], vol.radii[(i + 1) % n], t);
}

// Höhe des Kegels in m (ohne Wege) im Abstand r vom Kraterzentrum beim Winkel theta
export function coneReal(vol, r, theta) {
  if (r <= vol.rim_r) return vol.floor_h + (vol.rim_h - vol.floor_h) * smoothstep(0.30, 0.95, r / vol.rim_r);
  const rc = coastRadius(vol, theta), u = clamp((rc - r) / (rc - vol.rim_r), 0, 1);
  return vol.base_h + (vol.rim_h - vol.base_h) * Math.pow(u, vol.exp);
}

export const coneAt = (vol, x, y) => coneReal(vol, Math.hypot(x - vol.cx, y - vol.cy), Math.atan2(y - vol.cy, x - vol.cx));

// Punktindex (Raster) über Polylinien: Abstand zum nächsten Stützpunkt (bis `limit`), 4-m-Punkte reichen für 40-m-Zellen
export function createPointIndex(polylines, cell = 40) {
  const grid = new Map(), key = (cx, cy) => (cx + 8192) * 16384 + (cy + 8192);
  for (const pts of polylines) for (const [x, y] of pts) {
    const k = key(Math.floor(x / cell), Math.floor(y / cell)), l = grid.get(k);
    if (l) l.push(x, y); else grid.set(k, [x, y]);
  }
  return {
    empty: !grid.size,
    distance(x, y, limit = cell) {
      const cx = Math.floor(x / cell), cy = Math.floor(y / cell), reach = Math.max(1, Math.ceil(limit / cell));
      let best = limit * limit;
      for (let a = -reach; a <= reach; a++) for (let b = -reach; b <= reach; b++) {
        const l = grid.get(key(cx + a, cy + b));
        if (!l) continue;
        for (let q = 0; q < l.length; q += 2) { const dx = x - l[q], dy = y - l[q + 1], d2 = dx * dx + dy * dy; if (d2 < best) best = d2; }
      }
      return Math.sqrt(best);
    },
  };
}

// Pfade der Lavafeld-Kanten (für die Färbung des Geländes) aus dem Wegenetz
export function lavaPolylines(course) {
  const ids = new Set((course.scenery && course.scenery.volcano && course.scenery.volcano.lava_edges) || []);
  return ((course.network && course.network.edges) || []).filter((e) => ids.has(e.id)).map((e) => e.path);
}
