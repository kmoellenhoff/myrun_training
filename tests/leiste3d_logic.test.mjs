// Zustandslogik für die ausblendbare 3D-Steuerleiste und die HUD-Statusbadges: Regeln aus 3d/toolbar_model.js.
import { strict as assert } from 'node:assert';
import { readFile } from 'node:fs/promises';
import { test } from 'node:test';

const source = await readFile(new URL('../src/myrun_training/web/static/3d/toolbar_model.js', import.meta.url), 'utf8');
const {
  TOOLBAR_HIDE_MS,
  STATUS_INITIAL_MS,
  STATUS_CHANGE_MS,
  createToolbarTimer,
  createStatusVisibility,
} = await import('data:text/javascript;base64,' + Buffer.from(source).toString('base64'));

function greenInfo(extra = {}) {
  return {
    piState: 'up',
    piText: 'Pi verbunden',
    bandState: 'up',
    bandText: 'Band verbunden',
    ergState: 'up',
    loadId: 'load-1',
    trainingState: 'ready',
    ...extra,
  };
}

test('Standardkonstanten entsprechen 5 s für Leiste/Änderung und 10 s für Startfenster', () => {
  assert.equal(TOOLBAR_HIDE_MS, 5000);
  assert.equal(STATUS_INITIAL_MS, 10000);
  assert.equal(STATUS_CHANGE_MS, 5000);
});

test('Steuerleiste: anfangs sichtbar, bleibt bei 4999 ms sichtbar und blendet bei 5000 ms aus', () => {
  let clock = 1000;
  const timer = createToolbarTimer({ now: () => clock });
  assert.equal(timer.isHeld(), false);
  assert.equal(timer.evaluate(), true);
  assert.equal(timer.remainingMs(), 5000);

  clock = 5999;
  assert.equal(timer.evaluate(), true);
  assert.equal(timer.remainingMs(), 1);

  clock = 6000;
  assert.equal(timer.evaluate(), false);
  assert.equal(timer.remainingMs(), 0);
});

test('Steuerleiste: Aktivität (Maus, Touch, Taste, Auto-Änderung) startet 5-s-Timer neu', () => {
  const timer = createToolbarTimer({ now: () => 0 });
  assert.equal(timer.evaluate(4999), true);

  // Aktivität kurz vor Ablauf verlängert ab neuem Zeitpunkt um volle 5 s.
  assert.equal(timer.activity(3000), true);
  assert.equal(timer.remainingMs(3000), 5000);
  assert.equal(timer.evaluate(7999), true);
  assert.equal(timer.evaluate(8000), false);

  // Aktivität im ausgeblendeten Zustand blendet sofort wieder für 5 s ein.
  assert.equal(timer.activity(20000), true);
  assert.equal(timer.evaluate(24999), true);
  assert.equal(timer.evaluate(25000), false);
});

test('Steuerleiste: Hover, Fokus und offenes Menü halten jeweils unbegrenzt sichtbar und starten nach Freigabe frische 5 s', () => {
  for (const key of ['hovering', 'focused', 'menuOpen']) {
    const timer = createToolbarTimer({ now: () => 0 });
    assert.equal(timer.setHold({ [key]: true }, 1000), true, key);
    assert.equal(timer.isHeld(), true, key);
    assert.equal(timer.remainingMs(60000), Infinity, key);
    assert.equal(timer.evaluate(60000), true, key);

    // Nach dem Loslassen gelten volle 5 s ab Freigabe.
    assert.equal(timer.setHold({ [key]: false }, 60000), true, key);
    assert.equal(timer.isHeld(), false, key);
    assert.equal(timer.remainingMs(60000), 5000, key);
    assert.equal(timer.evaluate(64999), true, key);
    assert.equal(timer.evaluate(65000), false, key);
  }
});

test('Steuerleiste: mehrere gleichzeitige Haltegründe halten bis der letzte gelöst wird', () => {
  const timer = createToolbarTimer({ now: () => 0 });
  timer.setHold({ hovering: true }, 1000);
  timer.setHold({ menuOpen: true, focused: true }, 2000);
  assert.equal(timer.isHeld(), true);

  // Nur Hover lösen: Menü und Fokus halten die Leiste weiter sichtbar.
  assert.equal(timer.setHold({ hovering: false }, 12000), true);
  assert.equal(timer.isHeld(), true);
  assert.equal(timer.remainingMs(20000), Infinity);
  assert.equal(timer.evaluate(20000), true);

  // Fokus lösen: offenes Menü hält weiter.
  assert.equal(timer.setHold({ focused: false }, 22000), true);
  assert.equal(timer.isHeld(), true);
  assert.equal(timer.evaluate(30000), true);

  // Letzten Haltegrund (Menü) schließen: ab jetzt frische 5 s.
  assert.equal(timer.setHold({ menuOpen: false }, 35000), true);
  assert.equal(timer.isHeld(), false);
  assert.equal(timer.remainingMs(35000), 5000);
  assert.equal(timer.evaluate(39999), true);
  assert.equal(timer.evaluate(40000), false);

  // Wiederholtes false ohne aktiven Haltegrund blendet nicht neu ein.
  assert.equal(timer.setHold({ hovering: false }, 42000), false);
  assert.equal(timer.remainingMs(42000), 0);
});

test('Statusbadges: beim Laden 10 s sichtbar und blenden danach aus, wenn alles grün ist (ERG an oder ausblendbar)', () => {
  const vis = createStatusVisibility({ now: () => 0 });
  const initial = vis.observe(greenInfo(), 500);
  assert.deepEqual(initial, { pi: true, band: true, erg: true, allGreen: true, inWindow: true });

  // Erste Beobachtung verkürzt das 10-s-Anfangsfenster nicht.
  assert.deepEqual(vis.evaluate(9999), { pi: true, band: true, erg: true, allGreen: true, inWindow: true });
  assert.deepEqual(vis.evaluate(10000), { pi: false, band: false, erg: false, allGreen: true, inWindow: false });

  // Gleiches Verhalten ohne ERG-Badge (ergState = 'none').
  const visNoErg = createStatusVisibility({ now: () => 0 });
  assert.deepEqual(
    visNoErg.observe(greenInfo({ ergState: 'none' }), 0),
    { pi: true, band: true, erg: false, allGreen: true, inWindow: true },
  );
  assert.deepEqual(
    visNoErg.evaluate(9999),
    { pi: true, band: true, erg: false, allGreen: true, inWindow: true },
  );
  assert.deepEqual(
    visNoErg.evaluate(10000),
    { pi: false, band: false, erg: false, allGreen: true, inWindow: false },
  );
});

test('Statusbadges: Trainingsstart (ready -> running / starting) oder neue loadId öffnet 10-s-Fenster neu', () => {
  const vis = createStatusVisibility({ now: () => 0 });
  vis.observe(greenInfo({ loadId: 'load-1', trainingState: 'ready' }), 0);
  assert.equal(vis.evaluate(12000).inWindow, false);

  // Start von ready -> running öffnet 10 s.
  const started = vis.observe(greenInfo({ loadId: 'load-1', trainingState: 'running' }), 15000);
  assert.deepEqual(started, { pi: true, band: true, erg: true, allGreen: true, inWindow: true });
  assert.equal(vis.evaluate(24999).pi, true);
  assert.equal(vis.evaluate(25000).pi, false);

  // Pause und Fortsetzen öffnen das 10-s-Fenster nicht erneut.
  vis.observe(greenInfo({ loadId: 'load-1', trainingState: 'paused' }), 26000);
  assert.equal(vis.observe(greenInfo({ loadId: 'load-1', trainingState: 'running' }), 27000).inWindow, false);

  // Leere loadId öffnet kein Fenster, aber eine neue truthy loadId öffnet wieder 10 s.
  assert.equal(vis.observe(greenInfo({ loadId: null, trainingState: 'idle' }), 30000).inWindow, false);
  assert.equal(vis.observe(greenInfo({ loadId: 'load-2', trainingState: 'ready' }), 35000).inWindow, true);
  assert.equal(vis.evaluate(44999).band, true);
  assert.equal(vis.evaluate(45000).band, false);

  // Übergang idle -> starting öffnet ebenfalls 10 s.
  const visStart = createStatusVisibility({ now: () => 0 });
  visStart.observe(greenInfo({ loadId: null, trainingState: 'idle' }), 0);
  assert.equal(visStart.observe(greenInfo({ loadId: null, trainingState: 'starting' }), 20000).inWindow, true);
  assert.equal(visStart.evaluate(29999).pi, true);
  assert.equal(visStart.evaluate(30000).pi, false);
});

test('Statusbadges: jede Statusänderung öffnet 5-s-Fenster und blendet grüne Badges danach aus', () => {
  const vis = createStatusVisibility({ now: () => 0 });
  vis.observe(greenInfo({ bandState: 'down', bandText: 'Band getrennt' }), 0);

  // Nach 20 s: Band getrennt bleibt sichtbar, grüne Geschwister sind ausgeblendet.
  assert.deepEqual(vis.evaluate(20000), { pi: false, band: true, erg: false, allGreen: false, inWindow: false });

  // Band verbindet sich (down -> up): 5-s-Fenster für alle grünen Badges.
  assert.deepEqual(
    vis.observe(greenInfo({ bandState: 'up', bandText: 'Band verbunden' }), 20000),
    { pi: true, band: true, erg: true, allGreen: true, inWindow: true },
  );
  assert.equal(vis.evaluate(24999).band, true);
  assert.deepEqual(vis.evaluate(25000), { pi: false, band: false, erg: false, allGreen: true, inWindow: false });

  // ERG aus -> ERG an: jeweils 5-s-Fenster, dazwischen bleibt ERG aus dauerhaft sichtbar.
  assert.deepEqual(
    vis.observe(greenInfo({ ergState: 'down' }), 30000),
    { pi: true, band: true, erg: true, allGreen: false, inWindow: true },
  );
  assert.deepEqual(vis.evaluate(35000), { pi: false, band: false, erg: true, allGreen: false, inWindow: false });
  assert.deepEqual(
    vis.observe(greenInfo({ ergState: 'up' }), 40000),
    { pi: true, band: true, erg: true, allGreen: true, inWindow: true },
  );
  assert.equal(vis.evaluate(44999).erg, true);
  assert.equal(vis.evaluate(45000).erg, false);

  // Pi verbindet … -> Pi verbunden (auch reine Textänderung löst 5-s-Fenster aus).
  const visPi = createStatusVisibility({ now: () => 0 });
  visPi.observe(greenInfo({ piState: 'unknown', piText: 'Pi –' }), 0);
  assert.equal(visPi.observe(greenInfo({ piState: 'unknown', piText: 'Pi verbindet …' }), 15000).inWindow, true);
  assert.equal(visPi.evaluate(19999).band, true);
  assert.equal(visPi.evaluate(20000).band, false);
  assert.equal(visPi.evaluate(20000).pi, true);
  assert.equal(visPi.observe(greenInfo({ piState: 'up', piText: 'Pi verbunden' }), 25000).inWindow, true);
  assert.equal(visPi.evaluate(29999).pi, true);
  assert.equal(visPi.evaluate(30000).pi, false);
});

test('Statusbadges: nicht-grüne Zustände bleiben dauerhaft sichtbar, während grüne Geschwister ausblenden', () => {
  const cases = [
    {
      label: 'Pi getrennt',
      info: greenInfo({ piState: 'down', piText: 'Pi getrennt' }),
      expectedAfter: { pi: true, band: false, erg: false, allGreen: false, inWindow: false },
    },
    {
      label: 'Pi verbindet …',
      info: greenInfo({ piState: 'unknown', piText: 'Pi verbindet …' }),
      expectedAfter: { pi: true, band: false, erg: false, allGreen: false, inWindow: false },
    },
    {
      label: 'Band getrennt',
      info: greenInfo({ bandState: 'down', bandText: 'Band getrennt' }),
      expectedAfter: { pi: false, band: true, erg: false, allGreen: false, inWindow: false },
    },
    {
      label: 'Band –',
      info: greenInfo({ bandState: 'unknown', bandText: 'Band –' }),
      expectedAfter: { pi: false, band: true, erg: false, allGreen: false, inWindow: false },
    },
    {
      label: 'ERG aus',
      info: greenInfo({ ergState: 'down' }),
      expectedAfter: { pi: false, band: false, erg: true, allGreen: false, inWindow: false },
    },
  ];

  for (const { label, info, expectedAfter } of cases) {
    const vis = createStatusVisibility({ now: () => 0 });
    vis.observe(info, 0);
    assert.deepEqual(vis.evaluate(99999), expectedAfter, label);
  }
});

test('Statusbadges: Nutzeraktivität (poke) zeigt grüne Badges für 5 s ohne längeres Startfenster zu verkürzen', () => {
  const vis = createStatusVisibility({ now: () => 0 });
  vis.observe(greenInfo(), 0);

  // Poke bei 1000 ms verkürzt das 10-s-Anfangsfenster nicht auf 6000 ms.
  assert.equal(vis.poke(1000).inWindow, true);
  assert.equal(vis.evaluate(9999).pi, true);
  assert.equal(vis.evaluate(10000).pi, false);

  // Poke nach dem Ausblenden zeigt grüne Badges exakt 5 s lang.
  assert.deepEqual(vis.poke(15000), { pi: true, band: true, erg: true, allGreen: true, inWindow: true });
  assert.equal(vis.evaluate(19999).pi, true);
  assert.deepEqual(vis.evaluate(20000), { pi: false, band: false, erg: false, allGreen: true, inWindow: false });
});

test('Statusbadges: nextChangeMs liefert Restzeit nur wenn mindestens ein grünes Badge auf Ausblenden wartet, sonst null', () => {
  const vis = createStatusVisibility({ now: () => 0 });

  // Anfangszustand vor observe (unknown / unknown / none): kein grünes Badge wartet -> null.
  assert.equal(vis.nextChangeMs(0), null);

  // Alle drei Badges nicht grün: auch im Zeitfenster kein geplantes Ausblenden -> null.
  vis.observe({
    piState: 'down',
    piText: 'Pi getrennt',
    bandState: 'unknown',
    bandText: 'Band –',
    ergState: 'down',
    loadId: null,
    trainingState: 'idle',
  }, 1000);
  assert.equal(vis.nextChangeMs(1000), null);

  // Sobald ein Badge grün ist (hier Pi), läuft der Timer bis zum Ende des Zeitfensters (10000 ms).
  vis.observe({
    piState: 'up',
    piText: 'Pi verbunden',
    bandState: 'down',
    bandText: 'Band getrennt',
    ergState: 'none',
    loadId: null,
    trainingState: 'idle',
  }, 2000);
  assert.equal(vis.nextChangeMs(2000), 8000);
  assert.equal(vis.nextChangeMs(9500), 500);
  assert.equal(vis.nextChangeMs(10000), null);
  assert.equal(vis.nextChangeMs(15000), null);

  // Poke plant wieder einen 5-s-Timer für das grüne Pi-Badge.
  vis.poke(20000);
  assert.equal(vis.nextChangeMs(20000), 5000);
  assert.equal(vis.nextChangeMs(24999), 1);
  assert.equal(vis.nextChangeMs(25000), null);
});

test('Band ohne Training nicht verbunden (idle, verbindet beim Start): neutral, blendet aus; „down“ bleibt sichtbar', () => {
  const vis = createStatusVisibility({ now: () => 0 });
  const idle = {
    piState: 'up', piText: 'Pi verbunden', bandState: 'idle', bandText: 'Laufband: verbindet beim Start',
    ergState: 'none', loadId: null, trainingState: 'idle',
  };
  vis.observe(idle, 0);
  assert.deepEqual(vis.evaluate(0), { pi: true, band: true, erg: false, allGreen: true, inWindow: true });
  assert.deepEqual(vis.evaluate(10000), { pi: false, band: false, erg: false, allGreen: true, inWindow: false });
  // Während eines Trainings bleibt „Band getrennt“ dauerhaft sichtbar und ist kein Normalzustand.
  vis.observe({ ...idle, bandState: 'down', bandText: 'Band getrennt', trainingState: 'running' }, 20000);
  assert.deepEqual(vis.evaluate(60000), { pi: false, band: true, erg: false, allGreen: false, inWindow: false });
});

test('HUD und Banner: neutrale Anzeige ohne Training nur bei band_connect on_start (statische Prüfung)', async () => {
  const hud = await readFile(new URL('../src/myrun_training/web/static/3d/hud.js', import.meta.url), 'utf8');
  assert.match(hud, /band_connect === 'on_start'/);
  assert.match(hud, /Laufband: verbindet beim Start/);
  assert.match(hud, /'Band getrennt'/);
  const app = await readFile(new URL('../src/myrun_training/web/static/app.js', import.meta.url), 'utf8');
  assert.match(app, /band_connect === 'on_start'/);
  assert.doesNotMatch(app, /Laufband: verbindet beim Start/);      // kein Dauerbanner ohne Training
  assert.match(app, /wasActive\(\)[\s\S]{0,200}banner critical blink/);
});
