// Reine Formatierungs- und Höhenprofillogik für benannte Routen und Wegprofile (ohne DOM- oder Netzabhängigkeiten).
import { km } from './util.js';

const clamp = (value, min, max) => Math.min(max, Math.max(min, value));
const cleanText = (value) => (typeof value === 'string' ? value.trim() : '');

function validProfilePoints(raw) {
  if (!Array.isArray(raw)) return [];
  const points = raw.filter(
    (p) => Array.isArray(p) && p.length >= 2 && Number.isFinite(p[0]) && Number.isFinite(p[1]),
  );
  if (points.length < 2) return [];
  const start = points[0][0];
  const end = points[points.length - 1][0];
  return end > start ? points : [];
}

// Aufbereiteter Routenfortschritt für „Strecke ablaufen“ (3D-HUD und Live-Seite).
export function formatRouteProgress(routeProgress, distanceM) {
  const openSuffix = Number.isFinite(distanceM) && distanceM > 0
    ? `offen · ${km(distanceM)} km`
    : 'offen';
  const openFallback = {
    hasRoute: false,
    state: 'open',
    name: '',
    line: openSuffix,
    remainingText: openSuffix,
    progress: null,
  };

  if (!routeProgress || typeof routeProgress !== 'object') {
    return openFallback;
  }

  const name = cleanText(routeProgress.name);

  if (
    routeProgress.state === 'on' &&
    Number.isFinite(routeProgress.done_m) &&
    Number.isFinite(routeProgress.total_m) &&
    routeProgress.total_m > 0
  ) {
    const done = Math.max(0, routeProgress.done_m);
    const total = routeProgress.total_m;
    const rem = Number.isFinite(routeProgress.remaining_m)
      ? Math.max(0, routeProgress.remaining_m)
      : Math.max(0, total - done);
    const line = `Route: ${km(done, 1)} von ${km(total, 1)} km · noch ${km(rem, 1)} km`;
    const remainingText = `noch ${km(rem, 1)} km`;
    const progress = clamp(done / total, 0, 1);
    return { hasRoute: true, state: 'on', name, line, remainingText, progress };
  }

  if (routeProgress.state === 'done') {
    return {
      hasRoute: true,
      state: 'done',
      name,
      line: `Route geschafft · ${openSuffix}`,
      remainingText: openSuffix,
      progress: 1,
    };
  }

  if (routeProgress.state === 'off') {
    const distPart = Number.isFinite(distanceM) && distanceM > 0 ? ` · ${km(distanceM)} km` : '';
    return {
      hasRoute: true,
      state: 'off',
      name,
      line: `abseits der Route${distPart}`,
      remainingText: 'abseits der Route',
      progress: null,
    };
  }

  return openFallback;
}

// Profilquelle, Positionsbasis und Beschriftung für das Höhenprofil-Panel ermitteln.
export function resolveElevationData(course, scene) {
  const routePoints = validProfilePoints(scene?.route_profile);
  if (routePoints.length >= 2) {
    const start = routePoints[0][0];
    const end = routePoints[routePoints.length - 1][0];
    const position = Number.isFinite(scene?.route_distance_m) ? scene.route_distance_m : null;
    const titleName = cleanText(scene?.route_progress?.name) || cleanText(course?.name);
    const title = titleName ? `Höhenprofil · ${titleName}` : 'Höhenprofil';
    let bounds;
    if (position != null) {
      const at = clamp(position, start, end);
      // Restdistanz der Route (nicht der sichtbare Profilausschnitt); ohne Routenrest nur die Position.
      const rp = formatRouteProgress(scene?.route_progress, null);
      bounds = rp.state === 'on' ? `${km(at, 1)} km · ${rp.remainingText}` : `${km(at, 1)} km`;
    } else {
      bounds = `${km(start, 1)}–${km(end, 1)} km`;
    }
    return { source: 'route', points: routePoints, start, end, position, title, bounds };
  }

  const coursePoints = validProfilePoints(course?.elevation?.profile ?? scene?.elevation?.profile);
  if (coursePoints.length < 2) {
    return null;
  }

  const start = coursePoints[0][0];
  const end = coursePoints[coursePoints.length - 1][0];
  const position = Number.isFinite(scene?.course_progress_m) ? scene.course_progress_m : null;
  const titleName = cleanText(course?.name);
  const title = titleName ? `Höhenprofil · ${titleName}` : 'Höhenprofil';
  let bounds;
  if (position != null) {
    const at = clamp(position, start, end);
    bounds = `${km(at)} von ${km(end)} km`;
  } else {
    bounds = `Strecke ${km(end)} km`;
  }
  return { source: 'course', points: coursePoints, start, end, position, title, bounds };
}

// Lineare Höheninterpolation über sortierte [Distanz, Höhe]-Punkte (auch für start > 0).
export function interpolateAltitude(points, at) {
  if (!Array.isArray(points) || points.length === 0 || !Number.isFinite(at)) {
    return null;
  }
  const first = points[0];
  const last = points[points.length - 1];
  if (at <= first[0]) return first[1];
  if (at >= last[0]) return last[1];

  for (let i = 1; i < points.length; i += 1) {
    const [x2, y2] = points[i];
    if (x2 >= at) {
      const [x1, y1] = points[i - 1];
      if (x2 <= x1) return y2;
      return y1 + ((y2 - y1) * (at - x1)) / (x2 - x1);
    }
  }
  return last[1];
}
