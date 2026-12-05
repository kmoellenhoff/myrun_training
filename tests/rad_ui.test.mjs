// Reine Logiktests für bike-ui-model.js und die Watt-Erweiterung in workout-steps.js.
import test from 'node:test';
import assert from 'node:assert/strict';
import {
  BIKE_GEARS_DEFAULT,
  BIKE_POWER_STEP_SMALL,
  BIKE_POWER_STEP_LARGE,
  BIKE_POWER_MIN,
  BIKE_POWER_MAX,
  isBikeSnap,
  formatPower,
  formatCadence,
  formatGear,
  formatGrade,
  formatBikeMode,
  formatPowerTarget,
  stepTargetPower,
  gearDeltaFromKey,
  effectiveBikeMode,
  isFreeSection,
  canUseIntensity,
  canShift,
  formatOffsetPct,
  formatIntensity,
  formatTargetWithOffset,
  FREE_SECTION_HINT,
  canAdjustFreeTargetPower,
  canUseBikeGear,
  sportLabel,
  sportShort,
  workoutNeedsFtp,
  computeBikeSampleStats,
  bikeProfilePoints,
  bikeProfileFromSnapshot,
  effectiveBikeMaxPower,
  bikeHeaderLimits,
  formatBikeHeaderLimits,
  isCompactBikeToolbar,
} from '../src/myrun_training/web/static/bike-ui-model.js';
import {
  formatStepPower,
  formatUpcomingStep,
} from '../src/myrun_training/web/static/workout-steps.js';

test('Konstanten in bike-ui-model.js entsprechen den Vorgaben', () => {
  assert.equal(BIKE_GEARS_DEFAULT, 24);
  assert.equal(BIKE_POWER_STEP_SMALL, 5);
  assert.equal(BIKE_POWER_STEP_LARGE, 10);
  assert.equal(BIKE_POWER_MIN, 0);
  assert.equal(BIKE_POWER_MAX, 2000);
});

test('isBikeSnap erkennt Rad-Snapshots zuverlässig', () => {
  assert.equal(isBikeSnap({ sport: 'bike' }), true);
  assert.equal(isBikeSnap({ sport: 'run' }), false);
  assert.equal(isBikeSnap({}), false);
  assert.equal(isBikeSnap(null), false);
  assert.equal(isBikeSnap(undefined), false);
});

test('formatPower und formatCadence formatieren Zahlen, Nullwerte und ungültige Eingaben', () => {
  assert.equal(formatPower(0), '0 W');
  assert.equal(formatPower(-0), '0 W');
  assert.equal(formatPower(184.6), '185 W');
  assert.equal(formatPower(184.4, { unit: false }), '184');
  assert.equal(formatPower(-1), '–');
  assert.equal(formatPower(null), '–');
  assert.equal(formatPower(undefined), '–');
  assert.equal(formatPower(Number.NaN), '–');
  assert.equal(formatPower(Number.POSITIVE_INFINITY), '–');

  assert.equal(formatCadence(0), '0 U/min');
  assert.equal(formatCadence(88.7), '89 U/min');
  assert.equal(formatCadence(88.2, { unit: false }), '88');
  assert.equal(formatCadence(-5), '–');
  assert.equal(formatCadence(null), '–');
  assert.equal(formatCadence(Number.NaN), '–');
});

test('formatGear formatiert Gänge mit Standard- und benutzerdefinierter Gangzahl', () => {
  assert.equal(formatGear(12), '12/24');
  assert.equal(formatGear(1, 24), '1/24');
  assert.equal(formatGear(6, 12), '6/12');
  assert.equal(formatGear(12, null), '12/24');
  assert.equal(formatGear(12, 0), '12/24');
  assert.equal(formatGear(0), '–');
  assert.equal(formatGear(-2), '–');
  assert.equal(formatGear(null), '–');
  assert.equal(formatGear(undefined), '–');
  assert.equal(formatGear(Number.NaN), '–');
});

test('formatGrade formatiert Steigung mit deutschem Komma und Vorzeichen', () => {
  assert.equal(formatGrade(3.5), '+3,5 %');
  assert.equal(formatGrade(1), '+1,0 %');
  assert.equal(formatGrade(-2), '-2,0 %');
  assert.equal(formatGrade(-0.5), '-0,5 %');
  assert.equal(formatGrade(0), '0,0 %');
  assert.equal(formatGrade(-0.02), '0,0 %');
  assert.equal(formatGrade(0.02), '0,0 %');
  assert.equal(formatGrade(null), '–');
  assert.equal(formatGrade(undefined), '–');
  assert.equal(formatGrade(Number.NaN), '–');
  assert.equal(formatGrade(Number.POSITIVE_INFINITY), '–');
});

test('formatBikeMode unterscheidet Steigung und ERG', () => {
  assert.equal(formatBikeMode('sim'), 'Steigung');
  assert.equal(formatBikeMode('erg'), 'ERG');
  assert.equal(formatBikeMode(null), 'ERG');
  assert.equal(formatBikeMode(undefined), 'ERG');
  assert.equal(formatBikeMode('other'), 'ERG');
});

test('formatPowerTarget formatiert Konstant, Rampe, % FTP und halten', () => {
  assert.equal(formatPowerTarget({ power_w_start: 180, power_w_end: 180 }), '180 W');
  assert.equal(formatPowerTarget({ power_w_start: 180, power_w_end: 180 }, 220), '180 W (82 % FTP)');
  assert.equal(formatPowerTarget({ power_w_start: 180 }, 220), '180 W (82 % FTP)');
  assert.equal(formatPowerTarget({ power_w_end: 180 }), '180 W');
  assert.equal(formatPowerTarget({ power_w_start: 120, power_w_end: 200 }), '120→200 W');
  assert.equal(formatPowerTarget({ power_w_start: 120, power_w_end: 200 }, 220), '120→200 W (55→91 % FTP)');
  // Ungültiger FTP blendet Prozentangabe aus
  assert.equal(formatPowerTarget({ power_w_start: 180, power_w_end: 180 }, 0), '180 W');
  assert.equal(formatPowerTarget({ power_w_start: 180, power_w_end: 180 }, -200), '180 W');
  assert.equal(formatPowerTarget({ power_w_start: 180, power_w_end: 180 }, Number.NaN), '180 W');
  // Ohne Watt -> halten
  assert.equal(formatPowerTarget({ power_w_start: null, power_w_end: null }), 'halten');
  assert.equal(formatPowerTarget({}), 'halten');
  assert.equal(formatPowerTarget(null), 'halten');
});

test('stepTargetPower rundet, klemmt und nutzt Fallback bei fehlendem Ausgangswert', () => {
  assert.equal(stepTargetPower(150, BIKE_POWER_STEP_SMALL), 155);
  assert.equal(stepTargetPower(150, -BIKE_POWER_STEP_LARGE), 140);
  assert.equal(stepTargetPower(152.4, 5), 157);
  assert.equal(stepTargetPower(0, -10), 0);
  assert.equal(stepTargetPower(1995, 10), 2000);
  assert.equal(stepTargetPower(345, 10, { min: 50, max: 350 }), 350);
  assert.equal(stepTargetPower(55, -10, { min: 50, max: 350 }), 50);
  assert.equal(stepTargetPower(null, 10), 110);
  assert.equal(stepTargetPower(undefined, -5, { fallback: 120 }), 115);
  assert.equal(stepTargetPower(180, Number.NaN), 180);
});

test('gearDeltaFromKey erkennt Tastaturkürzel für Gang hoch/runter', () => {
  assert.equal(gearDeltaFromKey('ArrowUp'), 0);    // Pfeiltasten gehören den Kreuzungen
  assert.equal(gearDeltaFromKey('PageUp'), 1);
  assert.equal(gearDeltaFromKey('+'), 1);
  assert.equal(gearDeltaFromKey('='), 1);
  assert.equal(gearDeltaFromKey('ArrowDown'), 0);
  assert.equal(gearDeltaFromKey('PageDown'), -1);
  assert.equal(gearDeltaFromKey('-'), -1);
  assert.equal(gearDeltaFromKey('ArrowLeft'), 0);
  assert.equal(gearDeltaFromKey(' '), 0);
  assert.equal(gearDeltaFromKey(null), 0);
});

test('canAdjustFreeTargetPower und canUseBikeGear prüfen Sportart, ERG, Modus und freies Fahren', () => {
  const freeErg = { sport: 'bike', erg_enabled: true, course_walk: true, bike: { mode: 'erg' } };
  const workoutErg = { sport: 'bike', erg_enabled: true, course_walk: false, bike: { mode: 'erg' } };
  const simMode = { sport: 'bike', erg_enabled: true, course_walk: true, bike: { mode: 'sim' } };
  const ergOff = { sport: 'bike', erg_enabled: false, course_walk: true, bike: { mode: 'erg' } };
  const simErgOff = { sport: 'bike', erg_enabled: false, course_walk: true, bike: { mode: 'sim' } };
  const runWalk = { sport: 'run', erg_enabled: true, course_walk: true };

  assert.equal(canAdjustFreeTargetPower(freeErg), true);
  assert.equal(canAdjustFreeTargetPower({ sport: 'bike', course_walk: true, bike: { mode: 'erg' } }), true);
  assert.equal(canAdjustFreeTargetPower(workoutErg), false);
  assert.equal(canAdjustFreeTargetPower(simMode), false);
  assert.equal(canAdjustFreeTargetPower(ergOff), false);
  assert.equal(canAdjustFreeTargetPower(runWalk), false);
  assert.equal(canAdjustFreeTargetPower(null), false);

  assert.equal(canUseBikeGear(simMode), true);
  assert.equal(canUseBikeGear({ sport: 'bike', bike: { mode: 'sim' } }), true);
  assert.equal(canUseBikeGear(freeErg), false);
  assert.equal(canUseBikeGear(simErgOff), false);
  assert.equal(canUseBikeGear(runWalk), false);
  assert.equal(canUseBikeGear(null), false);
});

test('sportLabel und sportShort liefern deutsche Bezeichnungen', () => {
  assert.equal(sportLabel('bike'), 'Radfahren');
  assert.equal(sportLabel('run'), 'Laufen');
  assert.equal(sportLabel(null), 'Laufen');
  assert.equal(sportShort('bike'), 'Rad');
  assert.equal(sportShort('run'), 'Laufen');
  assert.equal(sportShort(undefined), 'Laufen');
});

test('workoutNeedsFtp prüft Listen- und Voll-Objekte inkl. Wiederholungen', () => {
  assert.equal(
    workoutNeedsFtp({ sport: 'bike', error: 'Für Radworkouts mit % FTP fehlt FTP im Profil' }),
    true,
  );
  assert.equal(workoutNeedsFtp({ sport: 'bike', blocks: 3 }), false);
  assert.equal(
    workoutNeedsFtp({
      sport: 'bike',
      blocks: [{ type: 'segment', speed_mode: 'power_pct', power_pct_start: 80 }],
    }),
    true,
  );
  assert.equal(
    workoutNeedsFtp({
      sport: 'bike',
      blocks: [
        { type: 'segment', speed_mode: 'power_absolute', power_w_start: 150 },
        {
          type: 'repeat',
          count: 4,
          segments: [
            { speed_mode: 'power_pct', power_pct_start: 95 },
            { speed_mode: 'hold' },
          ],
        },
      ],
    }),
    true,
  );
  assert.equal(
    workoutNeedsFtp({
      sport: 'bike',
      blocks: [
        { type: 'segment', speed_mode: 'power_absolute', power_w_start: 150 },
        { type: 'segment', speed_mode: 'hold' },
      ],
    }),
    false,
  );
  assert.equal(
    workoutNeedsFtp({ sport: 'run', error: 'FTP Hinweis', blocks: [{ speed_mode: 'power_pct' }] }),
    false,
  );
  assert.equal(workoutNeedsFtp(null), false);
});

test('workoutNeedsFtp erkennt FTP in verschachtelten Wiederholungen', () => {
  const nested = (speed_mode) => ({
    sport: 'bike',
    blocks: [{ type: 'repeat', segments: [null, { type: 'repeat', segments: [
      { type: 'repeat', segments: [{ speed_mode }] },
    ] }] }],
  });
  assert.equal(workoutNeedsFtp(nested('power_pct')), true);
  assert.equal(workoutNeedsFtp(nested('power_absolute')), false);
  assert.equal(workoutNeedsFtp({ ...nested('power_pct'), sport: 'run' }), false);
});

test('computeBikeSampleStats berechnet Durchschnitt und Maximum inkl. 0-Werten und ignoriert Lücken', () => {
  const stats = computeBikeSampleStats([
    { power_w: 0, cadence_rpm: 0, speed_kmh: 20 },
    { power_w: 150, cadence_rpm: 80, speed_kmh: 30 },
    { power_w: 300, cadence_rpm: 100, speed_kmh: 40 },
    { power_w: null, cadence_rpm: Number.NaN, speed_kmh: -5 },
    null,
  ]);
  assert.deepEqual(stats, {
    avg_power_w: 150,
    max_power_w: 300,
    avg_cadence_rpm: 60,
    avg_speed_kmh: 30,
  });

  // Leere oder ungültige Samples -> alle Felder null
  assert.deepEqual(computeBikeSampleStats([]), {
    avg_power_w: null,
    max_power_w: null,
    avg_cadence_rpm: null,
    avg_speed_kmh: null,
  });
  assert.deepEqual(computeBikeSampleStats(null), {
    avg_power_w: null,
    max_power_w: null,
    avg_cadence_rpm: null,
    avg_speed_kmh: null,
  });
  assert.deepEqual(computeBikeSampleStats([{ power_w: -10, cadence_rpm: null, speed_kmh: undefined }]), {
    avg_power_w: null,
    max_power_w: null,
    avg_cadence_rpm: null,
    avg_speed_kmh: null,
  });
});

test('bikeProfilePoints erzeugt [t0, t1, w0, w1] und max_power_w inkl. Rampen und Hold-Schritten', () => {
  const res = bikeProfilePoints([
    { duration_s: 300, power_w_start: 120, power_w_end: 180 },
    { duration_s: 600, power_w_start: 220, power_w_end: 220 },
    { duration_s: 120, power_w_start: null, power_w_end: null },
    { est_duration_s: 180, power_w_start: 150, power_w_end: 100 },
  ]);
  assert.deepEqual(res, {
    points: [
      [0, 300, 120, 180],
      [300, 900, 220, 220],
      [900, 1020, 220, 220],
      [1020, 1200, 150, 100],
    ],
    max_power_w: 220,
  });

  // Anfangs-Hold ohne bekannte Wattzahl -> null
  assert.deepEqual(bikeProfilePoints([{ duration_s: 60, power_w_start: null, power_w_end: null }]), {
    points: [[0, 60, null, null]],
    max_power_w: null,
  });

  // Leere oder fehlende Eingabe
  assert.deepEqual(bikeProfilePoints([]), { points: [], max_power_w: null });
  assert.deepEqual(bikeProfilePoints(null), { points: [], max_power_w: null });
});

test('workout-steps.js: formatStepPower und formatUpcomingStep für Rad-Schritte (ohne 0,0 % Steigung)', () => {
  assert.equal(formatStepPower(null), '');
  assert.equal(formatStepPower({}), '');
  assert.equal(formatStepPower({ power_w_start: 180, power_w_end: 180 }), '180 W');
  assert.equal(formatStepPower({ power_w_start: 120, power_w_end: 200 }), '120→200 W');
  assert.equal(formatStepPower({ power_w_start: 180.2, power_w_end: 180.4 }), '180 W');
  assert.equal(formatStepPower({ power_w_start: null, power_w_end: 210 }), '210 W');

  const bikeConst = formatUpcomingStep({
    index: 2,
    label: 'Sweet Spot',
    repeat_index: 1,
    repeat_count: 3,
    duration_s: 300,
    speed_start_kmh: null,
    speed_end_kmh: null,
    incline_start_pct: 0,
    incline_end_pct: 0,
    power_w_start: 180,
    power_w_end: 180,
  });
  assert.deepEqual(bikeConst, {
    label: 'Sweet Spot (1/3)',
    amount: '05:00',
    speed: '180 W',
    incline: '',
    meta: '05:00 · 180 W',
    line: 'Sweet Spot (1/3) · 05:00 · 180 W',
  });

  const bikeRamp = formatUpcomingStep({
    index: 1,
    label: 'Einfahren',
    duration_s: 600,
    speed_start_kmh: null,
    incline_start_pct: 0,
    power_w_start: 120,
    power_w_end: 200,
  });
  assert.deepEqual(bikeRamp, {
    label: 'Einfahren',
    amount: '10:00',
    speed: '120→200 W',
    incline: '',
    meta: '10:00 · 120→200 W',
    line: 'Einfahren · 10:00 · 120→200 W',
  });

  // Lauf-Schritt bleibt unverändert (inkl. Steigung 0,0 %)
  const runStep = formatUpcomingStep({
    index: 1,
    label: 'Einlaufen',
    duration_s: 300,
    speed_start_kmh: 10.0,
    speed_end_kmh: 10.0,
    incline_start_pct: 0,
    incline_end_pct: 0,
  });
  assert.deepEqual(runStep, {
    label: 'Einlaufen',
    amount: '05:00',
    speed: '10,0 km/h (6:00)',
    incline: '0,0 %',
    meta: '05:00 · 10,0 km/h (6:00) · 0,0 %',
    line: 'Einlaufen · 05:00 · 10,0 km/h (6:00) · 0,0 %',
  });
});

test('bikeProfileFromSnapshot und effectiveBikeMaxPower werten Serverfelder defensiv aus', () => {
  // Reine 6-Tupel ohne Watt (Laufen / vor Codex-Erweiterung) -> leer
  assert.deepEqual(bikeProfileFromSnapshot([[0, 300, 8, 8, 0, 0]]), []);
  assert.deepEqual(bikeProfileFromSnapshot(null), []);

  // 8-Tupel mit Watt am Ende (mit Hold-Fortschreibung)
  assert.deepEqual(
    bikeProfileFromSnapshot([
      [0, 300, null, null, 0, 0, 120, 180],
      [300, 600, null, null, 0, 0, null, null],
      [600, 900, null, null, 0, 0, 210, 150],
    ]),
    [
      [0, 300, 120, 180],
      [300, 600, 180, 180],
      [600, 900, 210, 150],
    ],
  );

  // 4-Tupel und Objekte werden ebenfalls unterstützt
  assert.deepEqual(bikeProfileFromSnapshot([[0, 120, 140, 160]]), [[0, 120, 140, 160]]);
  assert.deepEqual(
    bikeProfileFromSnapshot([{ t_start: 0, t_end: 180, power_w_start: 165, power_w_end: 165 }]),
    [[0, 180, 165, 165]],
  );

  // Gerätebereich der Rolle (Maximum), sonst null
  assert.equal(effectiveBikeMaxPower({ sport: 'bike', bike: { max_power_w: 280 } }), 280);
  assert.equal(effectiveBikeMaxPower({ sport: 'bike', bike: {} }), null);
  assert.equal(effectiveBikeMaxPower({ sport: 'run', bike: { max_power_w: 280 } }), null);
  assert.equal(effectiveBikeMaxPower(null), null);

  // Kommende Rad-Schritte ohne Wattziel (Hold / vor Codex-Merge) zeigen kein „0,0 %“
  const bikeHold = formatUpcomingStep({
    index: 2,
    label: 'Sweet Spot',
    duration_s: 600,
    speed_start_kmh: null,
    incline_start_pct: 0,
    incline_end_pct: 0,
  }, { bike: true });
  assert.equal(bikeHold.incline, '');
  assert.equal(bikeHold.meta, '10:00 · halten');
});

test('bikeHeaderLimits und formatBikeHeaderLimits liefern nur Rollenwerte und ignorieren Laufband-limits', () => {
  assert.deepEqual(bikeHeaderLimits(null), { maxPowerText: null, gradeText: null, text: null });
  assert.deepEqual(bikeHeaderLimits(undefined), { maxPowerText: null, gradeText: null, text: null });
  assert.deepEqual(bikeHeaderLimits({}), { maxPowerText: null, gradeText: null, text: null });
  assert.equal(formatBikeHeaderLimits({ sport: 'run', limits: { max_speed_kmh: 20, min_incline_pct: 0, max_incline_pct: 12 } }), null);

  assert.equal(
    formatBikeHeaderLimits({
      sport: 'bike',
      limits: { max_speed_kmh: 20, min_incline_pct: 0, max_incline_pct: 12 },
      bike: { max_power_w: 400 },
    }),
    'Rolle: bis 400 W',
  );
  assert.equal(
    formatBikeHeaderLimits({
      sport: 'bike',
      bike: { max_power_w: 1800, min_grade_pct: -10, max_grade_pct: 15 },
    }),
    'Rolle: bis 1800 W · Steigung -10 bis 15 %',
  );
  assert.equal(
    formatBikeHeaderLimits({
      sport: 'bike',
      bike: { max_power_w: 350, inclination_range: { minimum: -10.5, maximum: 20 } },
    }),
    'Rolle: bis 350 W · Steigung -10,5 bis 20 %',
  );
  assert.equal(
    formatBikeHeaderLimits({
      sport: 'bike',
      bike: { max_power_w: null, min_incline_pct: -8, max_incline_pct: 16 },
    }),
    'Rolle: Steigung -8 bis 16 %',
  );
  assert.equal(
    formatBikeHeaderLimits({
      sport: 'bike',
      limits: { min_incline_pct: 0, max_incline_pct: 12 },
      bike: { max_power_w: null },
    }),
    null,
  );
  assert.equal(
    formatBikeHeaderLimits({
      sport: 'bike',
      bike: { max_power_w: 0, min_grade_pct: 10, max_grade_pct: 5 },
    }),
    null,
  );
  assert.equal(
    formatBikeHeaderLimits({
      sport: 'bike',
      bike: { max_power_w: -50, min_grade_pct: Number.NaN, max_grade_pct: 12 },
    }),
    null,
  );
});

test('isCompactBikeToolbar erkennt nur Smartphone-Querformat im Radtraining', () => {
  assert.equal(isCompactBikeToolbar({ sport: 'bike', width: 844, height: 390 }), true);
  assert.equal(isCompactBikeToolbar({ sport: 'bike', width: 740, height: 360 }), true);
  assert.equal(isCompactBikeToolbar({ sport: 'bike', width: 1024, height: 768 }), false);
  assert.equal(isCompactBikeToolbar({ sport: 'bike', width: 1280, height: 720 }), false);
  assert.equal(isCompactBikeToolbar({ sport: 'bike', width: 1280, height: 800 }), false);
  assert.equal(isCompactBikeToolbar({ sport: 'bike', width: 390, height: 844 }), false);
  assert.equal(isCompactBikeToolbar({ sport: 'run', width: 844, height: 390 }), false);
  assert.equal(isCompactBikeToolbar({ sport: 'run', width: 740, height: 360 }), false);
  assert.equal(isCompactBikeToolbar({ width: 844, height: 390 }), false);
});


test('wirksamer Modus, freier Abschnitt und Schalt-Zuordnung', () => {
  const snap = (bike, extra = {}) => ({ sport: 'bike', state: 'running', erg_enabled: true, bike, ...extra });
  assert.equal(effectiveBikeMode(snap({ mode: 'erg', effective_mode: 'sim' })), 'sim');
  assert.equal(effectiveBikeMode(snap({ mode: 'sim' })), 'sim');
  assert.equal(effectiveBikeMode(snap({ mode: 'erg' })), 'erg');
  const free = snap({ mode: 'erg', effective_mode: 'sim', free_section: true });
  assert.equal(isFreeSection(free), true);
  assert.equal(canUseBikeGear(free), true);
  assert.equal(canUseIntensity(free), false);
  assert.match(FREE_SECTION_HINT, /Freier Abschnitt/);
  const erg = snap({ mode: 'erg', effective_mode: 'erg', free_section: false });
  assert.equal(canUseIntensity(erg), true);
  assert.equal(canUseBikeGear(erg), false);
  assert.equal(canShift(erg), true);
  const freeErg = snap({ mode: 'erg', effective_mode: 'erg' }, { course_walk: true });
  assert.equal(canUseIntensity(freeErg), false);
  assert.equal(canShift(freeErg), true);
  assert.equal(canShift(snap({ mode: 'erg', effective_mode: 'erg' }, { erg_enabled: false })), false);
});

test('formatOffsetPct, formatIntensity und formatTargetWithOffset', () => {
  assert.equal(formatOffsetPct(10), '+10 %');
  assert.equal(formatOffsetPct(-5), '−5 %');
  assert.equal(formatOffsetPct(0), '±0 %');
  assert.equal(formatOffsetPct(undefined), '±0 %');
  assert.equal(formatIntensity(15), 'Intensität +15 %');
  assert.equal(formatTargetWithOffset(220, 10), 'Soll 220 W (+10 %)');
  assert.equal(formatTargetWithOffset(200, 0), 'Soll 200 W');
});
