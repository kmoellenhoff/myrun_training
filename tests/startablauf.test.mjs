// Reine Logiktests für Startablauf, Routenauflösung, Gerätefreigabe und 3D-Zielroute (start-flow.js).
import test from 'node:test';
import assert from 'node:assert/strict';
import {
  START_STEPS,
  resolveRoute,
  initialStartStep,
  previousStep,
  canGoToStep,
  defaultSport,
  canContinueFromDevice,
  startTargetRoute,
} from '../src/myrun_training/web/static/start-flow.js';

const ONE_USER = [{ id: 'anna', name: 'Anna' }];
const TWO_USERS = [
  { id: 'anna', name: 'Anna' },
  { id: 'bernd', name: 'Bernd' },
];

test('START_STEPS definiert alle fünf Schritte in der erwarteten Reihenfolge', () => {
  assert.deepEqual(START_STEPS, [
    { id: 1, key: 'user', label: 'Nutzer' },
    { id: 2, key: 'sport', label: 'Sportart' },
    { id: 3, key: 'training', label: 'Training' },
    { id: 4, key: 'device', label: 'Gerät' },
    { id: 5, key: 'start', label: 'Start' },
  ]);
});

test('resolveRoute: leerer Hash wählt im Leerlauf start und bei aktivem Training live', () => {
  for (const hash of ['', '#', '#/', null, undefined]) {
    const idle = resolveRoute(hash, { trainingActive: false });
    assert.equal(idle.route, 'start');
    assert.deepEqual(idle.args, []);
    assert.equal(idle.redirect, null);
    assert.equal(idle.isDefault, true);
    assert.ok(idle.query instanceof URLSearchParams);

    const active = resolveRoute(hash, { trainingActive: true });
    assert.equal(active.route, 'live');
    assert.deepEqual(active.args, []);
    assert.equal(active.redirect, null);
    assert.equal(active.isDefault, true);
  }
});

test('resolveRoute: leitet alte Links um und erhält Query-Parameter sowie Unterpfade', () => {
  const rTraining = resolveRoute('#/training?workout=x&user=anna');
  assert.equal(rTraining.route, 'start');
  assert.deepEqual(rTraining.args, []);
  assert.equal(rTraining.query.get('workout'), 'x');
  assert.equal(rTraining.query.get('user'), 'anna');
  assert.equal(rTraining.redirect, '#/start?workout=x&user=anna');
  assert.equal(rTraining.isDefault, false);

  const rNutzer = resolveRoute('#/nutzer');
  assert.equal(rNutzer.route, 'einstellungen');
  assert.deepEqual(rNutzer.args, ['nutzer']);
  assert.equal(rNutzer.redirect, '#/einstellungen/nutzer');
  assert.equal(rNutzer.isDefault, false);

  const rNutzerDetail = resolveRoute('#/nutzer/anna?tab=profil');
  assert.equal(rNutzerDetail.route, 'einstellungen');
  assert.deepEqual(rNutzerDetail.args, ['nutzer', 'anna']);
  assert.equal(rNutzerDetail.query.get('tab'), 'profil');
  assert.equal(rNutzerDetail.redirect, '#/einstellungen/nutzer/anna?tab=profil');

  const rLaufband = resolveRoute('#/laufband');
  assert.equal(rLaufband.route, 'einstellungen');
  assert.deepEqual(rLaufband.args, ['geraete']);
  assert.equal(rLaufband.redirect, '#/einstellungen/geraete');
  assert.equal(rLaufband.isDefault, false);

  const rLaufbandQuery = resolveRoute('#/laufband?scan=1');
  assert.equal(rLaufbandQuery.route, 'einstellungen');
  assert.deepEqual(rLaufbandQuery.args, ['geraete']);
  assert.equal(rLaufbandQuery.query.get('scan'), '1');
  assert.equal(rLaufbandQuery.redirect, '#/einstellungen/geraete?scan=1');
});

test('resolveRoute: löst reguläre Routen ohne Weiterleitung auf', () => {
  const rSettings = resolveRoute('#/einstellungen/geraete');
  assert.equal(rSettings.route, 'einstellungen');
  assert.deepEqual(rSettings.args, ['geraete']);
  assert.equal(rSettings.redirect, null);
  assert.equal(rSettings.isDefault, false);

  const r3d = resolveRoute('#/3d');
  assert.equal(r3d.route, '3d');
  assert.deepEqual(r3d.args, []);
  assert.equal(r3d.redirect, null);
  assert.equal(r3d.isDefault, false);

  const rHistory = resolveRoute('#/historie/anna/run1');
  assert.equal(rHistory.route, 'historie');
  assert.deepEqual(rHistory.args, ['anna', 'run1']);
  assert.equal(rHistory.redirect, null);
  assert.equal(rHistory.isDefault, false);

  const rStart = resolveRoute('#/start?workout=foo');
  assert.equal(rStart.route, 'start');
  assert.deepEqual(rStart.args, []);
  assert.equal(rStart.query.get('workout'), 'foo');
  assert.equal(rStart.redirect, null);
  assert.equal(rStart.isDefault, false);
});

test('initialStartStep: 0 Nutzer bleibt bei Schritt 1 ohne Vorauswahl', () => {
  assert.deepEqual(initialStartStep({ users: [] }), {
    step: 1,
    userId: '',
    skipUserStep: false,
    sport: 'run',
    initialMode: null,
    initialWorkout: '',
  });
});

test('initialStartStep: 1 Nutzer überspringt Schritt 1 direkt zu Schritt 2', () => {
  assert.deepEqual(initialStartStep({ users: ONE_USER }), {
    step: 2,
    userId: 'anna',
    skipUserStep: true,
    sport: 'run',
    initialMode: null,
    initialWorkout: '',
  });
});

test('initialStartStep: 2 Nutzer startet auf Schritt 1 (mit und ohne savedUserId)', () => {
  assert.deepEqual(initialStartStep({ users: TWO_USERS }), {
    step: 1,
    userId: '',
    skipUserStep: false,
    sport: 'run',
    initialMode: null,
    initialWorkout: '',
  });

  assert.deepEqual(initialStartStep({ users: TWO_USERS, savedUserId: 'bernd' }), {
    step: 1,
    userId: 'bernd',
    skipUserStep: false,
    sport: 'run',
    initialMode: null,
    initialWorkout: '',
  });

  // Unbekannte savedUserId wird ignoriert
  assert.deepEqual(initialStartStep({ users: TWO_USERS, savedUserId: 'unbekannt' }), {
    step: 1,
    userId: '',
    skipUserStep: false,
    sport: 'run',
    initialMode: null,
    initialWorkout: '',
  });
});

test('initialStartStep: Deep-Links ?workout=... und ?modus=strecke springen zu Schritt 3', () => {
  // Workout-Deep-Link mit Nutzerangabe in Query
  const qWorkoutUser = new URLSearchParams('user=bernd&workout=tempo_30');
  assert.deepEqual(initialStartStep({ users: TWO_USERS, query: qWorkoutUser, savedUserId: 'anna' }), {
    step: 3,
    userId: 'bernd',
    skipUserStep: false,
    sport: 'run',
    initialMode: 'workout',
    initialWorkout: 'tempo_30',
  });

  // Workout-Deep-Link ohne Nutzerangabe und ohne savedUserId nutzt ersten Nutzer als Fallback
  const qWorkoutOnly = new URLSearchParams('workout=intervall');
  assert.deepEqual(initialStartStep({ users: TWO_USERS, query: qWorkoutOnly }), {
    step: 3,
    userId: 'anna',
    skipUserStep: false,
    sport: 'run',
    initialMode: 'workout',
    initialWorkout: 'intervall',
  });

  // Freies Training (?modus=strecke) mit einem Nutzer
  const qStrecke = new URLSearchParams('modus=strecke');
  assert.deepEqual(initialStartStep({ users: ONE_USER, query: qStrecke }), {
    step: 3,
    userId: 'anna',
    skipUserStep: true,
    sport: 'run',
    initialMode: 'walk',
    initialWorkout: '',
  });

  // Freies Training mit zwei Nutzern und gespeicherter Wahl
  assert.deepEqual(initialStartStep({ users: TWO_USERS, query: qStrecke, savedUserId: 'bernd' }), {
    step: 3,
    userId: 'bernd',
    skipUserStep: false,
    sport: 'run',
    initialMode: 'walk',
    initialWorkout: '',
  });

  // Rad-Workout-Deep-Link (?workout=...&sport=bike) öffnet direkt im Rad-Zweig auf Schritt 3
  const qBikeWorkout = new URLSearchParams('workout=sweet_spot&sport=bike');
  assert.deepEqual(initialStartStep({ users: TWO_USERS, query: qBikeWorkout, savedUserId: 'bernd' }), {
    step: 3,
    userId: 'bernd',
    skipUserStep: false,
    sport: 'bike',
    initialMode: 'workout',
    initialWorkout: 'sweet_spot',
  });

  // Freies Fahren auf dem Rad (?modus=strecke&sport=bike)
  const qBikeFree = new URLSearchParams('modus=strecke&sport=bike');
  assert.deepEqual(initialStartStep({ users: ONE_USER, query: qBikeFree }), {
    step: 3,
    userId: 'anna',
    skipUserStep: true,
    sport: 'bike',
    initialMode: 'walk',
    initialWorkout: '',
  });

  // Nur ?sport=bike ohne Training übernimmt Sportart-Vorauswahl; unbekannte Werte fallen auf run zurück
  assert.deepEqual(initialStartStep({ users: ONE_USER, query: new URLSearchParams('sport=bike') }), {
    step: 2,
    userId: 'anna',
    skipUserStep: true,
    sport: 'bike',
    initialMode: null,
    initialWorkout: '',
  });
  assert.deepEqual(initialStartStep({ users: ONE_USER, query: new URLSearchParams('sport=swim') }), {
    step: 2,
    userId: 'anna',
    skipUserStep: true,
    sport: 'run',
    initialMode: null,
    initialWorkout: '',
  });
});

test('previousStep und canGoToStep: Rückwärtsnavigation mit und ohne skipUserStep', () => {
  assert.equal(previousStep(5), 4);
  assert.equal(previousStep(4), 3);
  assert.equal(previousStep(3), 2);
  assert.equal(previousStep(2), 1);
  assert.equal(previousStep(1), 1);

  assert.equal(previousStep(5, { skipUserStep: true }), 4);
  assert.equal(previousStep(3, { skipUserStep: true }), 2);
  assert.equal(previousStep(2, { skipUserStep: true }), 2);
  assert.equal(previousStep(1, { skipUserStep: true }), 2);

  // canGoToStep ohne skipUserStep
  assert.equal(canGoToStep(1, 2, { skipUserStep: false }), true);
  assert.equal(canGoToStep(1, 5, { skipUserStep: false }), true);
  assert.equal(canGoToStep(2, 2, { skipUserStep: false }), false);
  assert.equal(canGoToStep(3, 2, { skipUserStep: false }), false);
  assert.equal(canGoToStep(0, 2, { skipUserStep: false }), false);

  // canGoToStep mit skipUserStep: Schritt 1 ist gesperrt
  assert.equal(canGoToStep(1, 2, { skipUserStep: true }), false);
  assert.equal(canGoToStep(1, 4, { skipUserStep: true }), false);
  assert.equal(canGoToStep(2, 4, { skipUserStep: true }), true);
  assert.equal(canGoToStep(3, 4, { skipUserStep: true }), true);
  assert.equal(canGoToStep(4, 4, { skipUserStep: true }), false);
});

test('defaultSport: wählt erste verfügbare Sportart und fällt auf run zurück', () => {
  const sports = [
    { id: 'run', name: 'Laufen', device: 'treadmill', available: true },
    { id: 'bike', name: 'Radfahren', device: 'trainer', available: false },
  ];
  assert.equal(defaultSport(sports), 'run');

  assert.equal(
    defaultSport([
      { id: 'bike', available: false },
      { id: 'run', available: true },
    ]),
    'run',
  );

  assert.equal(
    defaultSport([
      { id: 'bike', available: true },
      { id: 'run', available: true },
    ]),
    'bike',
  );

  assert.equal(defaultSport([{ id: 'bike', available: false }]), 'run');
  assert.equal(defaultSport([]), 'run');
});

test('canContinueFromDevice: prüft Bereitschaft, Verbindungsstatus und load_id', () => {
  const readyRun = { state: 'ready', band_ready: true, load_id: 'load-1' };
  assert.equal(canContinueFromDevice({ sport: 'run', snap: readyRun, loadId: 'load-1' }), true);
  assert.equal(canContinueFromDevice({ sport: 'run', snap: readyRun }), true);

  // band_ready false -> nicht bereit
  assert.equal(
    canContinueFromDevice({ sport: 'run', snap: { state: 'ready', band_ready: false, load_id: 'load-1' }, loadId: 'load-1' }),
    false,
  );

  // Noch am Verbinden -> false
  assert.equal(canContinueFromDevice({ sport: 'run', snap: readyRun, connecting: true, loadId: 'load-1' }), false);

  // Abweichende load_id -> false
  assert.equal(canContinueFromDevice({ sport: 'run', snap: readyRun, loadId: 'load-2' }), false);

  // Nicht im Zustand ready -> false
  assert.equal(canContinueFromDevice({ sport: 'run', snap: { state: 'idle', band_ready: true } }), false);
  assert.equal(canContinueFromDevice({ sport: 'run', snap: null }), false);

  // Radfahren (bike): prüft band_ready UND bike.trainer_connected
  const readyBike = { state: 'ready', band_ready: true, load_id: 'b-1', bike: { trainer_connected: true } };
  assert.equal(canContinueFromDevice({ sport: 'bike', snap: readyBike, loadId: 'b-1' }), true);
  assert.equal(
    canContinueFromDevice({
      sport: 'bike',
      snap: { state: 'ready', band_ready: false, load_id: 'b-1', bike: { trainer_connected: true } },
      loadId: 'b-1',
    }),
    false,
  );
  assert.equal(
    canContinueFromDevice({
      sport: 'bike',
      snap: { state: 'ready', load_id: 'b-1', bike: { trainer_connected: true } },
      loadId: 'b-1',
    }),
    false,
  );
  assert.equal(
    canContinueFromDevice({
      sport: 'bike',
      snap: { state: 'ready', band_ready: true, load_id: 'b-1', bike: { trainer_connected: false } },
      loadId: 'b-1',
    }),
    false,
  );
  assert.equal(canContinueFromDevice({ sport: 'bike', snap: readyBike, connecting: true, loadId: 'b-1' }), false);
  assert.equal(canContinueFromDevice({ sport: 'bike', snap: readyBike, loadId: 'b-2' }), false);

  // Unbekannte Sportart -> false
  assert.equal(canContinueFromDevice({ sport: 'row', snap: readyRun }), false);
});

test('startTargetRoute: entscheidet anhand von scene3d, WebGL2 und Smartphone-Regeln', () => {
  const with3d = { scene3d: { course_id: 'klaus_island' } };

  // Desktop und Tablet mit 3D -> #/3d
  assert.equal(
    startTargetRoute({ snap: with3d, device: { kind: 'desktop', landscape: true, webgl2: true } }),
    '#/3d',
  );
  assert.equal(
    startTargetRoute({ snap: with3d, device: { kind: 'tablet', landscape: true, webgl2: true } }),
    '#/3d',
  );
  assert.equal(startTargetRoute({ snap: with3d, device: null }), '#/3d');

  // Ohne scene3d -> #/live
  assert.equal(
    startTargetRoute({ snap: { scene3d: null }, device: { kind: 'desktop', landscape: true, webgl2: true } }),
    '#/live',
  );
  assert.equal(
    startTargetRoute({ snap: null, device: { kind: 'desktop', landscape: true, webgl2: true } }),
    '#/live',
  );

  // Ohne WebGL2 -> #/live
  assert.equal(
    startTargetRoute({ snap: with3d, device: { kind: 'desktop', landscape: true, webgl2: false } }),
    '#/live',
  );

  // Smartphone hochkant -> #/live (auch wenn aktiviert)
  assert.equal(
    startTargetRoute({ snap: with3d, device: { kind: 'phone', landscape: false, webgl2: true }, phoneActivated: false }),
    '#/live',
  );
  assert.equal(
    startTargetRoute({ snap: with3d, device: { kind: 'phone', landscape: false, webgl2: true }, phoneActivated: true }),
    '#/live',
  );

  // Smartphone quer unaktiviert -> #/live
  assert.equal(
    startTargetRoute({ snap: with3d, device: { kind: 'phone', landscape: true, webgl2: true }, phoneActivated: false }),
    '#/live',
  );

  // Smartphone quer aktiviert -> #/3d
  assert.equal(
    startTargetRoute({ snap: with3d, device: { kind: 'phone', landscape: true, webgl2: true }, phoneActivated: true }),
    '#/3d',
  );
});
