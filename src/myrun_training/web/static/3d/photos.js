// Automatische Aktivitätsfotos: Auslöser und Aufnahme bleiben ohne Netzwerkzugriff.
const RADIUS_M = 35;
const IMPORTANT = new Set(['bar', 'lighthouse', 'monkey_statue_5', 'pier', 'wreck', 'ferry_dock', 'brewery', 'bridge_head']);
const finite = Number.isFinite;

const pathCache = new WeakMap();
function pointOnPath(path, fraction) {
  if (!Array.isArray(path) || path.length < 2) return null;
  let cached = pathCache.get(path);
  if (!cached) {
    const cumulative = [0];
    for (let i = 1; i < path.length; i++) cumulative.push(cumulative[i - 1] + Math.hypot(path[i][0] - path[i - 1][0], path[i][1] - path[i - 1][1]));
    cached = { cumulative, total: cumulative[cumulative.length - 1] }; pathCache.set(path, cached);
  }
  const d = Math.max(0, Math.min(1, fraction)) * cached.total, lengths = cached.cumulative;
  let lo = 1, hi = lengths.length - 1;
  while (lo < hi) { const mid = (lo + hi) >> 1; if (lengths[mid] < d) lo = mid + 1; else hi = mid; }
  const i = lo, delta = lengths[i] - lengths[i - 1], t = delta ? (d - lengths[i - 1]) / delta : 0;
  return [path[i - 1][0] + (path[i][0] - path[i - 1][0]) * t, path[i - 1][1] + (path[i][1] - path[i - 1][1]) * t];
}
function position(course, snapshot) {
  const sc = snapshot?.scene3d;
  if (!sc || sc.course_id !== course?.id) return null;
  const edge = course.network?.edges?.find(e => e.id === sc.edge_id);
  if (edge && finite(sc.edge_offset_m) && edge.length_m > 0) return pointOnPath(edge.path, sc.edge_offset_m / edge.length_m);
  if (finite(sc.course_progress_m) && course.length_m > 0) return pointOnPath(course.path, sc.course_progress_m / course.length_m);
  return null;
}
// Folgt bei größeren Snapshot-Abständen der Weggeometrie statt einer Luftlinie.
function travelled(course, previous, current, endpoint) {
  const old = previous.scene, sc = current.scene3d;
  let path, from, to, length;
  if (old?.edge_id && old.edge_id === sc?.edge_id) {
    const edge = course.network?.edges?.find(e => e.id === sc.edge_id);
    if (edge) { path = edge.path; length = edge.length_m; from = old.edge_offset_m; to = sc.edge_offset_m; }
  } else if (!old?.edge_id && !sc?.edge_id) {
    path = course.path; length = course.length_m; from = old?.course_progress_m; to = sc?.course_progress_m;
  }
  // Ohne belegbare Kantenfolge keine Luftlinie über Inseln oder Rücksprünge auswerten.
  if (!path || !(length > 0) || !finite(from) || !finite(to) || to < from || to - from > 5000) return [];
  const steps = Math.max(1, Math.ceil((to - from) / 10)), segments = [];
  let a = previous.p;
  for (let i = 1; i <= steps; i++) {
    const b = i === steps ? endpoint : pointOnPath(path, (from + (to - from) * i / steps) / length);
    if (!b) return [[previous.p, endpoint, 0, 1]];
    segments.push([a, b, (i - 1) / steps, i / steps]); a = b;
  }
  return segments;
}
function closest(a, b, p) {
  const dx = b[0] - a[0], dy = b[1] - a[1], denom = dx * dx + dy * dy;
  const t = denom ? Math.max(0, Math.min(1, ((p.x - a[0]) * dx + (p.y - a[1]) * dy) / denom)) : 0;
  return { t, distance: Math.hypot(a[0] + t * dx - p.x, a[1] + t * dy - p.y) };
}
function places(course) {
  const result = [];
  for (const o of course?.scenery?.objects || []) {
    if (IMPORTANT.has(o.type) && finite(o.x) && finite(o.y)) result.push({ x: o.x, y: o.y, label: o.label || o.type, priority: 1 });
  }
  for (const n of course?.network?.nodes || []) {
    if (n.name && finite(n.x) && finite(n.y)) result.push({ x: n.x, y: n.y, label: n.name });
  }
  const stadium = course?.scenery?.stadium;
  if (stadium && finite(stadium.x) && finite(stadium.y)) result.push({ x: stadium.x, y: stadium.y, label: stadium.name || 'Stadion', priority: 1 });
  // Doppelt modellierte Orte nur einmal erfassen.
  return result.filter((p, i) => !result.slice(0, i).some(q => p.label === q.label && Math.hypot(p.x - q.x, p.y - q.y) < RADIUS_M));
}

export function createPhotoTriggers({ limit = 12, minIntervalS = 60 } = {}) {
  limit = Math.max(0, Math.floor(limit));
  let course = null, landmarks = [], previous = null, previousState = null, load = null;
  let count = 0, lastTime = -Infinity, started = false, finished = false, nearby = new Set();
  function reset() { previous = null; previousState = null; count = 0; lastTime = -Infinity; started = false; finished = false; nearby = new Set(); }
  return {
    setCourse(next) {
      if (course?.id !== next?.id) { previous = null; nearby = new Set(); }
      course = next; landmarks = places(next);
    },
    update(s) {
      if (!s) return [];
      if (load !== s.load_id) { load = s.load_id; reset(); }
      const events = [], elapsed = finite(s.elapsed_s) ? s.elapsed_s : 0, distance = finite(s.distance_m) ? s.distance_m : 0;
      const event = (kind, label, time = elapsed, dist = distance) => ({ kind, label, elapsed_s: time, distance_m: dist });
      const active = s.state === 'running' || s.state === 'starting';
      if (!started && previousState === 'ready' && active) {
        started = true;
        if (count < Math.max(0, limit - 2)) { events.push(event('start', 'Start')); count++; }
      }
      const p = position(course, s);
      if (p && previous && s.state === 'running' && elapsed >= previous.elapsed && distance >= previous.distance) {
        const hits = [], segments = travelled(course, previous, s, p);
        for (let i = 0; i < landmarks.length; i++) {
          if (nearby.has(i)) continue;
          let best = { distance: Infinity, t: 0 };
          for (const [a, b, t0, t1] of segments) {
            const near = closest(a, b, landmarks[i]);
            if (near.distance < best.distance) best = { distance: near.distance, t: t0 + near.t * (t1 - t0) };
          }
          if (best.distance <= RADIUS_M) hits.push({ i, t: best.t });
        }
        hits.sort((a, b) => a.t - b.t || (landmarks[b.i].priority || 0) - (landmarks[a.i].priority || 0));
        for (const hit of hits) {
          const time = previous.elapsed + hit.t * (elapsed - previous.elapsed);
          const dist = previous.distance + hit.t * (distance - previous.distance);
          if (count < Math.max(0, limit - 2) && time - lastTime >= minIntervalS) {
            events.push(event('landmark', landmarks[hit.i].label, time, dist)); count++; lastTime = time;
          }
        }
      }
      nearby = new Set(p ? landmarks.map((v, i) => Math.hypot(v.x - p[0], v.y - p[1]) <= RADIUS_M ? i : -1).filter(i => i >= 0) : []);
      previous = p ? { p, elapsed, distance, scene: s.scene3d } : null;
      if (!finished && previousState !== null && previousState !== 'finished' && previousState !== 'aborted' && (s.state === 'finishing' || s.state === 'finished') && s.outcome === 'finished') {
        finished = true;
        if (count < Math.max(0, limit - 1)) { events.push(event('finish', 'Ziel')); count++; }
      }
      previousState = s.state;
      return events;
    },
  };
}

export function createPhotoCapture(view) {
  return { capture(kind, snapshot) { return view.capturePhoto(kind, snapshot); } };
}
