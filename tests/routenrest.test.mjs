// Formatierungs- und Höhenprofiltests für benannte Routen (route-progress.js).
import test from 'node:test';
import assert from 'node:assert/strict';
import {
  formatRouteProgress,
  resolveElevationData,
  interpolateAltitude,
} from '../src/myrun_training/web/static/route-progress.js';

test('formatRouteProgress: ohne Route (0 m, > 0 m und ungültige Werte)', () => {
  assert.deepEqual(formatRouteProgress(null, 0), {
    hasRoute: false,
    state: 'open',
    name: '',
    line: 'offen',
    remainingText: 'offen',
    progress: null,
  });

  assert.deepEqual(formatRouteProgress(undefined, 1250), {
    hasRoute: false,
    state: 'open',
    name: '',
    line: 'offen · 1,25 km',
    remainingText: 'offen · 1,25 km',
    progress: null,
  });

  assert.deepEqual(formatRouteProgress(null, -100), {
    hasRoute: false,
    state: 'open',
    name: '',
    line: 'offen',
    remainingText: 'offen',
    progress: null,
  });

  assert.deepEqual(formatRouteProgress({ state: 'unknown', name: 'Test' }, 500), {
    hasRoute: false,
    state: 'open',
    name: '',
    line: 'offen · 0,50 km',
    remainingText: 'offen · 0,50 km',
    progress: null,
  });
});

test('formatRouteProgress: Zustand "on" mit Restdistanz, Fortschritt und Randfällen', () => {
  const on = formatRouteProgress(
    { state: 'on', name: '  Küstenrunde  ', done_m: 3200, total_m: 5800, remaining_m: 2600 },
    3200,
  );
  assert.equal(on.hasRoute, true);
  assert.equal(on.state, 'on');
  assert.equal(on.name, 'Küstenrunde');
  assert.equal(on.line, 'Route: 3,2 von 5,8 km · noch 2,6 km');
  assert.equal(on.remainingText, 'noch 2,6 km');
  assert.ok(Math.abs(on.progress - 3200 / 5800) < 1e-12);

  // Fallback-Berechnung von remaining_m und Kappung von done/progress
  const computedRem = formatRouteProgress({ state: 'on', done_m: 1500, total_m: 4000 }, 1500);
  assert.equal(computedRem.line, 'Route: 1,5 von 4,0 km · noch 2,5 km');
  assert.equal(computedRem.remainingText, 'noch 2,5 km');
  assert.equal(computedRem.progress, 0.375);

  const clamped = formatRouteProgress({ state: 'on', done_m: 6200, total_m: 5800 }, 6200);
  assert.equal(clamped.progress, 1);
  assert.equal(clamped.remainingText, 'noch 0,0 km');

  // Ungültiges total_m fällt auf offen zurück
  const invalidTotal = formatRouteProgress({ state: 'on', done_m: 100, total_m: 0 }, 100);
  assert.equal(invalidTotal.hasRoute, false);
  assert.equal(invalidTotal.state, 'open');
  assert.equal(invalidTotal.progress, null);
});

test('formatRouteProgress: Zustand "done" (Route geschafft)', () => {
  assert.deepEqual(
    formatRouteProgress({ state: 'done', name: 'Inselrunde' }, 6100),
    {
      hasRoute: true,
      state: 'done',
      name: 'Inselrunde',
      line: 'Route geschafft · offen · 6,10 km',
      remainingText: 'offen · 6,10 km',
      progress: 1,
    },
  );

  assert.deepEqual(
    formatRouteProgress({ state: 'done' }, 0),
    {
      hasRoute: true,
      state: 'done',
      name: '',
      line: 'Route geschafft · offen',
      remainingText: 'offen',
      progress: 1,
    },
  );
});

test('formatRouteProgress: Zustand "off" (abseits der Route, kein geschätzter Rest)', () => {
  assert.deepEqual(
    formatRouteProgress({ state: 'off', name: 'Inselrunde', remaining_m: 1200 }, 2400),
    {
      hasRoute: true,
      state: 'off',
      name: 'Inselrunde',
      line: 'abseits der Route · 2,40 km',
      remainingText: 'abseits der Route',
      progress: null,
    },
  );

  assert.deepEqual(
    formatRouteProgress({ state: 'off', name: 'Inselrunde' }, 0),
    {
      hasRoute: true,
      state: 'off',
      name: 'Inselrunde',
      line: 'abseits der Route',
      remainingText: 'abseits der Route',
      progress: null,
    },
  );
});

test('resolveElevationData: scene.route_profile hat Vorrang und unterstützt start > 0', () => {
  const course = {
    name: 'Inselnetz',
    elevation: { profile: [[0, 5], [1000, 15], [2000, 5]] },
  };
  const scene = {
    route_profile: [
      [2000, 10],
      [3000, 25],
      [5500, 45],
    ],
    route_distance_m: 3000,
    route_progress: { name: 'Nordkap-Route', state: 'on', done_m: 3000, total_m: 10800, remaining_m: 7800 },
  };

  const data = resolveElevationData(course, scene);
  assert.deepEqual(data, {
    source: 'route',
    points: [[2000, 10], [3000, 25], [5500, 45]],
    start: 2000,
    end: 5500,
    position: 3000,
    title: 'Höhenprofil · Nordkap-Route',
    bounds: '3,0 km · noch 7,8 km',
  });

  // Ohne Positionsangabe und ohne Routennamen (Fallback auf Kursname)
  const noPos = resolveElevationData(course, {
    route_profile: [[2000, 10], [5500, 45]],
  });
  assert.equal(noPos.source, 'route');
  assert.equal(noPos.position, null);
  assert.equal(noPos.title, 'Höhenprofil · Inselnetz');
  assert.equal(noPos.bounds, '2,0–5,5 km');

  // Position, aber ohne Routenrest: nur die Position
  const noRest = resolveElevationData(course, {
    route_profile: [[2000, 10], [5500, 45]],
    route_distance_m: 3000,
    route_progress: { name: 'X' },
  });
  assert.equal(noRest.bounds, '3,0 km');
});

test('resolveElevationData: Fallback auf Kursprofil (Kurse ohne Wegenetz)', () => {
  const course = {
    name: 'Stadionrunde',
    elevation: { profile: [[0, 100], [200, 102], [400, 100]] },
  };

  const withPos = resolveElevationData(course, { course_progress_m: 150 });
  assert.deepEqual(withPos, {
    source: 'course',
    points: [[0, 100], [200, 102], [400, 100]],
    start: 0,
    end: 400,
    position: 150,
    title: 'Höhenprofil · Stadionrunde',
    bounds: '0,15 von 0,40 km',
  });

  const withoutPos = resolveElevationData(course, {});
  assert.equal(withoutPos.source, 'course');
  assert.equal(withoutPos.position, null);
  assert.equal(withoutPos.bounds, 'Strecke 0,40 km');

  // Fallback auf scene.elevation.profile wenn course kein Profil hat
  const fromScene = resolveElevationData(null, {
    elevation: { profile: [[0, 10], [1000, 30]] },
    course_progress_m: 500,
  });
  assert.equal(fromScene.source, 'course');
  assert.equal(fromScene.title, 'Höhenprofil');
  assert.equal(fromScene.bounds, '0,50 von 1,00 km');
});

test('resolveElevationData: leere oder ungültige Profile liefern null', () => {
  assert.equal(resolveElevationData(null, null), null);
  assert.equal(resolveElevationData({}, {}), null);
  assert.equal(resolveElevationData({ elevation: { profile: [] } }, {}), null);
  assert.equal(resolveElevationData({ elevation: { profile: [[0, 10]] } }, {}), null);
  assert.equal(resolveElevationData({ elevation: { profile: [[500, 10], [500, 20]] } }, {}), null);
  assert.equal(
    resolveElevationData(
      { elevation: { profile: [[1000, 10], [500, 20]] } },
      { route_profile: [[0, Number.NaN], [100, Number.POSITIVE_INFINITY]] },
    ),
    null,
  );
});

test('interpolateAltitude: Randpunkte, Zwischenwerte, start > 0 und fallendes Profil nach Wenden', () => {
  const rising = [
    [2000, 10],
    [3000, 30],
    [5500, 45],
  ];
  // Unterhalb / am linken Rand
  assert.equal(interpolateAltitude(rising, 1200), 10);
  assert.equal(interpolateAltitude(rising, 2000), 10);
  // Zwischenpunkte
  assert.equal(interpolateAltitude(rising, 2500), 20);
  assert.equal(interpolateAltitude(rising, 3000), 30);
  assert.equal(interpolateAltitude(rising, 4250), 37.5);
  // Am rechten Rand / darüber
  assert.equal(interpolateAltitude(rising, 5500), 45);
  assert.equal(interpolateAltitude(rising, 7000), 45);

  // Fallendes Profil nach Wenden
  const falling = [
    [1000, 80],
    [1500, 60],
    [2500, 20],
  ];
  assert.equal(interpolateAltitude(falling, 1000), 80);
  assert.equal(interpolateAltitude(falling, 1250), 70);
  assert.equal(interpolateAltitude(falling, 2000), 40);
  assert.equal(interpolateAltitude(falling, 2500), 20);

  // Ungültige Eingaben
  assert.equal(interpolateAltitude([], 100), null);
  assert.equal(interpolateAltitude(rising, Number.NaN), null);
});
