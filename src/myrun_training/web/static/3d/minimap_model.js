// SPDX-License-Identifier: EUPL-1.2
// Minikarte: reine Geometrie- und Zustandslogik ohne DOM und ohne Three.js (in Node testbar).
// Kurskoordinaten sind lokale Meter [x, y] (+x Osten, +y Norden); in der 3D-Welt gilt wx = x, wz = -y.

// Gedämpfte, halbtransparente Dunkelmodus-Farbpaletten passend zu scenery.theme
export const MINIMAP_PALETTES = Object.freeze({
  tropical: Object.freeze({
    ocean: 'rgba(10, 28, 38, 0.72)',
    land: 'rgba(92, 126, 66, 0.78)',
    landStroke: 'rgba(222, 178, 120, 0.58)',
    road: 'rgba(244, 224, 186, 0.52)',
    visited: '#4cc2ff',
    ring: 'rgba(255, 255, 255, 0.24)',
    north: 'rgba(235, 245, 255, 0.78)',
  }),
  volcano: Object.freeze({
    ocean: 'rgba(14, 22, 30, 0.76)',
    land: 'rgba(74, 64, 68, 0.84)',
    landStroke: 'rgba(210, 108, 66, 0.58)',
    road: 'rgba(218, 188, 158, 0.48)',
    visited: '#4cc2ff',
    ring: 'rgba(255, 198, 168, 0.24)',
    north: 'rgba(255, 230, 212, 0.78)',
  }),
  lagoon: Object.freeze({
    ocean: 'rgba(10, 38, 48, 0.72)',
    land: 'rgba(138, 176, 118, 0.78)',
    landStroke: 'rgba(244, 232, 192, 0.62)',
    road: 'rgba(250, 240, 212, 0.54)',
    visited: '#4cc2ff',
    ring: 'rgba(220, 250, 248, 0.26)',
    north: 'rgba(235, 252, 255, 0.80)',
  }),
  nebel: Object.freeze({
    ocean: 'rgba(10, 18, 34, 0.78)',
    land: 'rgba(48, 78, 72, 0.82)',
    landStroke: 'rgba(168, 188, 222, 0.54)',
    road: 'rgba(208, 220, 242, 0.50)',
    visited: '#4cc2ff',
    ring: 'rgba(195, 214, 248, 0.24)',
    north: 'rgba(226, 236, 255, 0.80)',
  }),
  stadium: Object.freeze({
    ocean: 'rgba(14, 22, 32, 0.74)',
    land: 'rgba(74, 118, 60, 0.78)',
    landStroke: 'rgba(190, 208, 168, 0.52)',
    road: 'rgba(218, 116, 92, 0.68)',
    visited: '#4cc2ff',
    ring: 'rgba(255, 255, 255, 0.24)',
    north: 'rgba(235, 245, 255, 0.78)',
  }),
});

function isPoint(p) {
  return Array.isArray(p) && p.length >= 2 && Number.isFinite(p[0]) && Number.isFinite(p[1]);
}

// Kürzt einen Linienzug [[x, y], …] auf die ersten distanceM Meter (mit linearer Interpolation am Ende).
export function clipPathToDistance(points, distanceM) {
  if (!Array.isArray(points) || points.length < 2 || !Number.isFinite(distanceM) || distanceM <= 0) return [];
  const valid = [];
  for (const p of points) {
    if (isPoint(p)) valid.push(p);
  }
  if (valid.length < 2) return [];

  const out = [[valid[0][0], valid[0][1]]];
  let remaining = distanceM;

  for (let i = 1; i < valid.length; i++) {
    const a = valid[i - 1];
    const b = valid[i];
    const segLen = Math.hypot(b[0] - a[0], b[1] - a[1]);
    if (segLen <= 1e-12) continue;
    if (remaining >= segLen) {
      out.push([b[0], b[1]]);
      remaining -= segLen;
      if (remaining <= 1e-9) break;
    } else {
      const t = remaining / segLen;
      out.push([a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t]);
      remaining = 0;
      break;
    }
  }
  return out.length >= 2 ? out : [];
}

// Erstellt die Kreisprojektion für den Kurs, sodass Insel und Wegenetz vollständig in den Radius (size/2 - padding) passen.
export function buildProjection(course, size, padding = 10) {
  if (!course || !Number.isFinite(size) || size <= 0) return null;
  const pad = Number.isFinite(padding) ? Math.max(0, padding) : 10;
  const pts = [];

  const collect = (list) => {
    if (!Array.isArray(list)) return;
    for (const p of list) {
      if (isPoint(p)) pts.push(p);
    }
  };

  collect(course.scenery?.land);
  if (Array.isArray(course.network?.edges)) {
    for (const edge of course.network.edges) collect(edge?.path);
  }
  collect(course.path);

  if (pts.length === 0) return null;

  let minX = Infinity;
  let maxX = -Infinity;
  let minY = Infinity;
  let maxY = -Infinity;
  for (const [x, y] of pts) {
    if (x < minX) minX = x;
    if (x > maxX) maxX = x;
    if (y < minY) minY = y;
    if (y > maxY) maxY = y;
  }

  const cx = (minX + maxX) / 2;
  const cy = (minY + maxY) / 2;
  let maxR = 0;
  for (const [x, y] of pts) {
    const r = Math.hypot(x - cx, y - cy);
    if (r > maxR) maxR = r;
  }

  const radius = Math.max(1, size / 2 - pad);
  const scale = radius / Math.max(maxR, 1);
  const half = size / 2;

  const project = (x, y) => [half + (x - cx) * scale, half - (y - cy) * scale];
  const projectWorld = (wx, wz) => project(wx, -wz);

  return { size, padding: pad, cx, cy, scale, radius, project, projectWorld };
}

// Normiert eine Laufrichtung in einen 2D-Canvas-Einheitsvektor [vx, vy] (+vx rechts, +vy unten).
export function headingVector(input) {
  const { dx, dy, dirX, dirZ, yaw } = input || {};
  if (Number.isFinite(dx) && Number.isFinite(dy)) {
    const len = Math.hypot(dx, dy);
    if (len > 1e-9) return [dx / len, dy / len];
  }
  if (Number.isFinite(dirX) && Number.isFinite(dirZ)) {
    const len = Math.hypot(dirX, dirZ);
    if (len > 1e-9) return [dirX / len, dirZ / len];
  }
  if (Number.isFinite(yaw)) {
    return [Math.sin(yaw), Math.cos(yaw)];
  }
  return [0, -1];
}

function cleanPath(path) {
  if (!Array.isArray(path)) return [];
  const out = [];
  for (const p of path) {
    if (isPoint(p)) out.push([p[0], p[1]]);
  }
  return out.length >= 2 ? out : [];
}

function clipEdgePath(edge, offsetM) {
  const path = cleanPath(edge.path);
  if (path.length < 2) return [];
  if (!Number.isFinite(offsetM)) return path;
  if (offsetM <= 0) return [];
  if (Number.isFinite(edge.length_m) && edge.length_m > 0 && offsetM >= edge.length_m) return path;
  return clipPathToDistance(path, offsetM);
}

// Extrahiert die bisher gelaufenen Linienzüge aus Kurs und aktuellem Snapshot.
// Unbekannte Kanten-IDs (z. B. aus anderen Inseln oder Rückwärtskanten) werden still übersprungen.
export function extractVisitedPaths(course, snapshot) {
  if (!course || !snapshot) return [];

  const sc = snapshot.scene3d || null;
  if (course.id && sc?.course_id && course.id !== sc.course_id) return [];
  const networkEdges = course.network?.edges;

  // Fall 1: Kurs mit Wegenetz
  if (Array.isArray(networkEdges) && networkEdges.length > 0) {
    const edgeById = new Map();
    for (const edge of networkEdges) {
      if (edge && typeof edge.id === 'string' && Array.isArray(edge.path) && edge.path.length >= 2) {
        edgeById.set(edge.id, edge);
      }
    }

    const activeEdgeId = typeof sc?.edge_id === 'string' ? sc.edge_id : null;
    const activeOffset = Number.isFinite(sc?.edge_offset_m) ? sc.edge_offset_m : null;
    const currentIsland = typeof sc?.island === 'string' ? sc.island : null;

    const rawRoute = snapshot.course3d?.route?.edges;
    const entries = [];
    if (Array.isArray(rawRoute)) {
      for (const item of rawRoute) {
        if (typeof item === 'string') {
          entries.push({ id: item, island: null });
        } else if (item && typeof item === 'object' && typeof item.edge_id === 'string') {
          entries.push({ id: item.edge_id, island: typeof item.island === 'string' ? item.island : null });
        }
      }
    }

    const paths = [];
    const completedIds = new Set();
    let activeHandled = false;

    const lastIdx = entries.length - 1;
    for (let i = 0; i < entries.length; i++) {
      const entry = entries[i];
      if (currentIsland && entry.island && entry.island !== currentIsland) continue;
      const edge = edgeById.get(entry.id);
      if (!edge) continue;

      const isActiveLast = i === lastIdx && activeEdgeId !== null && entry.id === activeEdgeId;
      if (isActiveLast) {
        activeHandled = true;
        if (completedIds.has(entry.id)) continue;
        const clipped = clipEdgePath(edge, activeOffset);
        if (clipped.length >= 2) paths.push(clipped);
      } else {
        if (completedIds.has(entry.id)) continue;
        completedIds.add(entry.id);
        const full = cleanPath(edge.path);
        if (full.length >= 2) paths.push(full);
      }
    }

    // Falls scene3d eine aktive Kante meldet, die noch nicht als letzter Eintrag in route.edges vorkam
    if (!activeHandled && activeEdgeId !== null && !completedIds.has(activeEdgeId)) {
      const activeEdge = edgeById.get(activeEdgeId);
      if (activeEdge) {
        const clipped = clipEdgePath(activeEdge, activeOffset);
        if (clipped.length >= 2) paths.push(clipped);
      }
    }

    return paths;
  }

  // Fall 2: Kurs ohne Wegenetz (z. B. 400-m-Bahn, erzeugtes Workout, angepasste Runde)
  if (Array.isArray(course.path) && course.path.length >= 2 && Number.isFinite(sc?.course_progress_m) && sc.course_progress_m > 0) {
    const clipped = clipPathToDistance(course.path, sc.course_progress_m);
    return clipped.length >= 2 ? [clipped] : [];
  }

  return [];
}
