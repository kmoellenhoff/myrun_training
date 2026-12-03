// SPDX-License-Identifier: EUPL-1.2
import test from 'node:test';
import assert from 'node:assert/strict';
import {
  MINIMAP_PALETTES,
  clipPathToDistance,
  buildProjection,
  headingVector,
  extractVisitedPaths,
} from '../src/myrun_training/web/static/3d/minimap_model.js';

function assertNear(actual, expected, eps = 1e-6, message = '') {
  assert.ok(Math.abs(actual - expected) <= eps, `${message}: erwartet ${expected}, erhalten ${actual}`);
}

test('Farbpaletten enthalten alle fünf Themen', () => {
  for (const theme of ['tropical', 'volcano', 'lagoon', 'nebel', 'stadium']) {
    const pal = MINIMAP_PALETTES[theme];
    assert.ok(pal, `Palette für ${theme} fehlt`);
    for (const key of ['ocean', 'land', 'landStroke', 'road', 'visited', 'ring', 'north']) {
      assert.equal(typeof pal[key], 'string', `${theme}.${key} fehlt`);
      assert.ok(pal[key].length > 0, `${theme}.${key} ist leer`);
    }
  }
});

test('clipPathToDistance: interpoliert exakt und behandelt Randfälle sicher', () => {
  const poly = [[0, 0], [100, 0], [100, 50]];
  assert.deepEqual(clipPathToDistance(poly, 0), []);
  assert.deepEqual(clipPathToDistance(poly, -5), []);
  assert.deepEqual(clipPathToDistance(poly, NaN), []);
  assert.deepEqual(clipPathToDistance([[0, 0]], 10), []);
  assert.deepEqual(clipPathToDistance(null, 10), []);

  // Halbe erste Strecke
  const half = clipPathToDistance(poly, 50);
  assert.equal(half.length, 2);
  assertNear(half[1][0], 50);
  assertNear(half[1][1], 0);

  // Über den Knick hinaus in die zweite Strecke
  const pastCorner = clipPathToDistance(poly, 125);
  assert.equal(pastCorner.length, 3);
  assert.deepEqual(pastCorner[1], [100, 0]);
  assertNear(pastCorner[2][0], 100);
  assertNear(pastCorner[2][1], 25);

  // Größer als Gesamtlänge liefert den gesamten Linienzug
  assert.deepEqual(clipPathToDistance(poly, 500), poly);
});

test('buildProjection: alle Insel- und Netzpunkte liegen innerhalb des Kreisradius', () => {
  const cases = [
    {
      name: 'hohe schmale Insel',
      course: {
        scenery: { land: [[-20, -300], [30, -250], [25, 420], [-15, 380]] },
        network: { edges: [{ id: 'e1', path: [[0, -280], [10, 400]] }] },
      },
    },
    {
      name: 'breite flache Insel',
      course: {
        scenery: { land: [[-500, -30], [600, -20], [580, 40], [-480, 35]] },
        network: { edges: [{ id: 'e1', path: [[-450, 0], [550, 10]] }] },
      },
    },
    {
      name: 'stark asymmetrisches L-Polygon mit abseitigem Weg',
      course: {
        scenery: { land: [[100, 100], [500, 100], [500, 180], [200, 180], [200, 620], [100, 620]] },
        network: {
          edges: [
            { id: 'a', path: [[120, 120], [490, 140]] },
            { id: 'b', path: [[150, 150], [160, 610], [720, 590]] },
          ],
        },
        path: [[90, 90], [730, 630]],
      },
    },
  ];

  const size = 140;
  const padding = 12;
  const maxAllowedR = size / 2 - padding;

  for (const { name, course } of cases) {
    const proj = buildProjection(course, size, padding);
    assert.ok(proj, `${name}: Projektion fehlt`);
    assert.equal(proj.radius, maxAllowedR);

    const allPoints = [
      ...(course.scenery?.land || []),
      ...(course.network?.edges || []).flatMap((e) => e.path || []),
      ...(course.path || []),
    ];
    let maxProjectedR = 0;
    for (const [x, y] of allPoints) {
      const [px, py] = proj.project(x, y);
      assert.ok(Number.isFinite(px) && Number.isFinite(py), `${name}: ungültige Projektion`);
      const r = Math.hypot(px - size / 2, py - size / 2);
      assert.ok(r <= maxAllowedR + 1e-6, `${name}: Punkt liegt außerhalb des Kreises (${r} > ${maxAllowedR})`);
      if (r > maxProjectedR) maxProjectedR = r;
    }
    // Mindestens ein Punkt nutzt den verfügbaren Radius aus
    assertNear(maxProjectedR, maxAllowedR, 1e-6, `${name}: Radius voll genutzt`);
  }
});

test('buildProjection: Nord (+y) liegt oben, Ost (+x) rechts, projectWorld entspricht (wx, -wz)', () => {
  const course = {
    path: [[-100, -100], [100, -100], [100, 100], [-100, 100]],
  };
  const proj = buildProjection(course, 160, 10);
  assert.ok(proj);

  const [cx, cy] = proj.project(0, 0);
  const [nx, ny] = proj.project(0, 80);
  const [ex, ey] = proj.project(80, 0);

  assertNear(cx, 80);
  assertNear(cy, 80);
  assertNear(nx, cx);
  assert.ok(ny < cy, 'Norden (+y) muss kleineres Canvas-y (oben) ergeben');
  assert.ok(ex > cx, 'Osten (+x) muss größeres Canvas-x (rechts) ergeben');
  assertNear(ey, cy);

  // 3D-Weltkoordinaten: wx = x, wz = -y
  const fromCourse = proj.project(42, 65);
  const fromWorld = proj.projectWorld(42, -65);
  assertNear(fromWorld[0], fromCourse[0]);
  assertNear(fromWorld[1], fromCourse[1]);

  // Leerer Kurs oder ungültige Größe liefert null
  assert.equal(buildProjection(null, 120), null);
  assert.equal(buildProjection({}, 120), null);
  assert.equal(buildProjection(course, 0), null);
  assert.equal(buildProjection(course, -50), null);
});

test('headingVector: Himmelsrichtungen aus yaw, (dirX, dirZ) und (dx, dy)', () => {
  // Norden: yaw = PI oder dirZ = -1 -> [0, -1]
  let v = headingVector({ yaw: Math.PI });
  assertNear(v[0], 0);
  assertNear(v[1], -1);

  v = headingVector({ dirX: 0, dirZ: -1 });
  assertNear(v[0], 0);
  assertNear(v[1], -1);

  // Osten: yaw = PI/2 -> [1, 0]
  v = headingVector({ yaw: Math.PI / 2 });
  assertNear(v[0], 1);
  assertNear(v[1], 0);

  // Süden: yaw = 0 -> [0, 1]
  v = headingVector({ yaw: 0 });
  assertNear(v[0], 0);
  assertNear(v[1], 1);

  // Westen: yaw = -PI/2 -> [-1, 0]
  v = headingVector({ yaw: -Math.PI / 2 });
  assertNear(v[0], -1);
  assertNear(v[1], 0);

  // Priorität: (dx, dy) vor (dirX, dirZ) vor yaw
  v = headingVector({ dx: 3, dy: 4, dirX: -1, dirZ: 0, yaw: Math.PI });
  assertNear(v[0], 0.6);
  assertNear(v[1], 0.8);

  // Fallback auf Norden bei fehlender oder Null-Richtung
  assert.deepEqual(headingVector(), [0, -1]);
  assert.deepEqual(headingVector(null), [0, -1]);
  assert.deepEqual(headingVector({ dx: 0, dy: 0 }), [0, -1]);
});

test('extractVisitedPaths: bekannte Kanten, unbekannte Kanten still überspringen und aktive Kante kürzen', () => {
  const course = {
    id: 'klaus_island',
    network: {
      edges: [
        { id: 'kueste_1', length_m: 100, path: [[0, 0], [100, 0]] },
        { id: 'kueste_2', length_m: 100, path: [[100, 0], [100, 100]] },
        { id: 'abzweig_1', length_m: 80, path: [[100, 100], [20, 100]] },
      ],
    },
  };

  // Bekannte Kanten + unbekannte Rückwärts-/Fremdkanten + gekürzte aktive Kante
  const snapshot = {
    course3d: {
      route: {
        edges: [
          { edge_id: 'kueste_1', start_m: 0, length_m: 100 },
          { edge_id: 'kueste_1_rev', start_m: 100, length_m: 100 },
          { edge_id: 'unknown_edge', start_m: 200, length_m: 50 },
          { edge_id: 'kueste_2', start_m: 250, length_m: 100 },
        ],
      },
    },
    scene3d: {
      course_id: 'klaus_island',
      edge_id: 'kueste_2',
      edge_offset_m: 40,
      route_distance_m: 290,
    },
  };

  const visited = extractVisitedPaths(course, snapshot);
  assert.equal(visited.length, 2);
  assert.deepEqual(visited[0], [[0, 0], [100, 0]]);
  assert.equal(visited[1].length, 2);
  assert.deepEqual(visited[1][0], [100, 0]);
  assertNear(visited[1][1][0], 100);
  assertNear(visited[1][1][1], 40);

  // Prüfen, dass keine NaN-Koordinaten entstehen
  for (const poly of visited) {
    for (const [x, y] of poly) {
      assert.ok(Number.isFinite(x) && Number.isFinite(y));
    }
  }
});

test('extractVisitedPaths: String-IDs, Deduplizierung bei mehreren Runden und nur unbekannte Kanten', () => {
  const course = {
    id: 'klaus_island',
    network: {
      edges: [
        { id: 'e1', length_m: 100, path: [[0, 0], [100, 0]] },
        { id: 'e2', length_m: 100, path: [[100, 0], [100, 100]] },
      ],
    },
  };

  // Mehrfach durchlaufene Kanten werden nicht doppelt ausgegeben
  const multiLap = {
    course3d: { route: { edges: ['e1', 'e2', 'e1', 'e2', 'e1'] } },
    scene3d: { course_id: 'klaus_island', edge_id: 'e1', edge_offset_m: 30 },
  };
  const visited = extractVisitedPaths(course, multiLap);
  assert.equal(visited.length, 2);
  assert.deepEqual(visited[0], [[0, 0], [100, 0]]);
  assert.deepEqual(visited[1], [[100, 0], [100, 100]]);

  // Nur unbekannte Kanten liefern leer ohne Fehler
  const onlyUnknown = {
    course3d: { route: { edges: [{ edge_id: 'kueste_1_rev' }, { edge_id: 'unknown_edge' }] } },
    scene3d: { course_id: 'klaus_island', edge_id: 'unknown_edge', edge_offset_m: 20 },
  };
  assert.deepEqual(extractVisitedPaths(course, onlyUnknown), []);

  // Aktive Kante mit offset >= length oder nicht endlichem offset liefert vollständige Kante
  const fullActive = {
    course3d: { route: { edges: [{ edge_id: 'e1' }] } },
    scene3d: { course_id: 'klaus_island', edge_id: 'e1', edge_offset_m: 150 },
  };
  assert.deepEqual(extractVisitedPaths(course, fullActive), [[[0, 0], [100, 0]]]);
});

test('extractVisitedPaths: Kurse ohne Wegenetz (Stadion und offener Workout-Pfad)', () => {
  const stadium = {
    id: 'track_400',
    kind: 'track_400',
    closed: true,
    path: [[0, 0], [100, 0], [100, 100], [0, 100]],
  };

  const snapMid = { scene3d: { course_id: 'track_400', course_progress_m: 150 } };
  const visited = extractVisitedPaths(stadium, snapMid);
  assert.equal(visited.length, 1);
  assert.deepEqual(visited[0], [[0, 0], [100, 0], [100, 50]]);

  const workout = {
    id: 'wk_1',
    kind: 'workout_generated',
    closed: false,
    path: [[0, 0], [50, 0], [50, 50]],
  };
  const visitedWk = extractVisitedPaths(workout, { scene3d: { course_progress_m: 25 } });
  assert.deepEqual(visitedWk, [[[0, 0], [25, 0]]]);

  // Fortschritt 0 oder fehlend ergibt leeres Ergebnis
  assert.deepEqual(extractVisitedPaths(stadium, { scene3d: { course_progress_m: 0 } }), []);
  assert.deepEqual(extractVisitedPaths(stadium, { scene3d: {} }), []);
});

test('extractVisitedPaths: null- und leere Eingaben sowie abweichende course_id ohne Fehler', () => {
  assert.deepEqual(extractVisitedPaths(null, null), []);
  assert.deepEqual(extractVisitedPaths(undefined, {}), []);
  assert.deepEqual(extractVisitedPaths({}, null), []);
  assert.deepEqual(extractVisitedPaths({ network: { edges: [] } }, { scene3d: { course_progress_m: 50 } }), []);
  const mismatchCourse = {
    id: 'klaus_island',
    network: { edges: [{ id: 'e1', length_m: 100, path: [[0, 0], [100, 0]] }] },
  };
  assert.deepEqual(
    extractVisitedPaths(mismatchCourse, {
      course3d: { route: { edges: ['e1'] } },
      scene3d: { course_id: 'vulkaninsel', edge_id: 'e1', edge_offset_m: 50 },
    }),
    [],
  );
});
