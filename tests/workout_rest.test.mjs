// Formatierungstests für Workout-Restdauer und kommende Schritte (workout-steps.js).
import test from 'node:test';
import assert from 'node:assert/strict';
import {
  formatWorkoutRemaining,
  formatStepLabel,
  formatStepAmount,
  formatStepSpeed,
  formatStepIncline,
  formatUpcomingStep,
  selectUpcomingSteps,
} from '../src/myrun_training/web/static/workout-steps.js';

test('formatWorkoutRemaining: reine Zeit, reine Distanz, gemischt und Randfälle', () => {
  assert.equal(formatWorkoutRemaining({ basis: 'time', s: 1930, approx: false }), 'noch 32:10');
  assert.equal(formatWorkoutRemaining({ basis: 'time', s: 3665, approx: false }), 'noch 1:01:05');
  assert.equal(formatWorkoutRemaining({ basis: 'time', s: -12, approx: false }), 'noch 00:00');

  assert.equal(formatWorkoutRemaining({ basis: 'distance', m: 4300, approx: false }), 'noch 4,3 km');
  assert.equal(formatWorkoutRemaining({ basis: 'distance', m: 1000, approx: false }), 'noch 1,0 km');
  assert.equal(formatWorkoutRemaining({ basis: 'distance', m: 450, approx: false }), 'noch 450 m');
  assert.equal(formatWorkoutRemaining({ basis: 'distance', m: 0, approx: false }), 'noch 0 m');
  assert.equal(formatWorkoutRemaining({ basis: 'distance', m: -50, approx: false }), 'noch 0 m');

  assert.equal(formatWorkoutRemaining({ basis: 'mixed', s: 1930, approx: true }), 'noch ca. 32:10');
  assert.equal(formatWorkoutRemaining({ basis: 'mixed', s: 300, approx: false }), 'noch 05:00');

  assert.equal(formatWorkoutRemaining(null), '');
  assert.equal(formatWorkoutRemaining(undefined), '');
  assert.equal(formatWorkoutRemaining({}), '');
  assert.equal(formatWorkoutRemaining({ basis: 'unknown', s: 120, m: 500 }), '');
  assert.equal(formatWorkoutRemaining({ basis: 'time', s: Number.NaN }), '');
  assert.equal(formatWorkoutRemaining({ basis: 'distance', m: Number.POSITIVE_INFINITY }), '');
});

test('formatStepLabel: Name, Fallbacks und Wiederholungszusatz', () => {
  assert.equal(formatStepLabel({ label: '  Einlaufen  ', index: 1 }), 'Einlaufen');
  assert.equal(formatStepLabel({ label: '', index: 3 }), 'Schritt 3');
  assert.equal(formatStepLabel({ index: 4 }), 'Schritt 4');
  assert.equal(formatStepLabel({}), 'Intervall');
  assert.equal(formatStepLabel(null), 'Intervall');

  assert.equal(formatStepLabel({ label: 'An', repeat_index: 2, repeat_count: 5 }), 'An (2/5)');
  assert.equal(formatStepLabel({ label: 'An (2/5)', repeat_index: 2, repeat_count: 5 }), 'An (2/5)');
  assert.equal(formatStepLabel({ index: 2, repeat_index: 1, repeat_count: 3 }), 'Schritt 2 (1/3)');
  assert.equal(formatStepLabel({ label: 'Auslaufen', repeat_index: 1, repeat_count: 1 }), 'Auslaufen');
});

test('formatStepAmount: Dauer, Distanz und fehlende Werte', () => {
  assert.equal(formatStepAmount(180, null), '03:00');
  assert.equal(formatStepAmount(3605, undefined), '1:00:05');
  assert.equal(formatStepAmount(-5, null), '00:00');
  assert.equal(formatStepAmount(null, 400), '400 m');
  assert.equal(formatStepAmount(undefined, 0), '0 m');
  assert.equal(formatStepAmount(null, -20), '0 m');
  assert.equal(formatStepAmount(90, 500), '01:30');
  assert.equal(formatStepAmount(null, null), '');
});

test('formatStepSpeed: konstant, Rampe und halten', () => {
  assert.equal(formatStepSpeed(null), '');
  assert.equal(formatStepSpeed({ speed_mode: 'hold' }), 'halten');
  assert.equal(formatStepSpeed({ speed_start_kmh: null }), 'halten');
  assert.equal(formatStepSpeed({ speed_start_kmh: 10.0, speed_end_kmh: 10.0 }), '10,0 km/h (6:00)');
  assert.equal(formatStepSpeed({ speed_start_kmh: 10.0, speed_end_kmh: 10.03 }), '10,0 km/h (6:00)');
  assert.equal(
    formatStepSpeed({ speed_start_kmh: 10.0, speed_end_kmh: 12.0 }),
    '10,0–12,0 km/h (6:00–5:00)',
  );
});

test('formatStepIncline: konstant, Rampe, 0 % und fehlend', () => {
  assert.equal(formatStepIncline(null), '');
  assert.equal(formatStepIncline({}), '');
  assert.equal(formatStepIncline({ incline_start_pct: 0 }), '0,0 %');
  assert.equal(formatStepIncline({ incline_start_pct: 1.5, incline_end_pct: 1.5 }), '1,5 %');
  assert.equal(formatStepIncline({ incline_start_pct: 1.5, incline_end_pct: 1.52 }), '1,5 %');
  assert.equal(formatStepIncline({ incline_start_pct: 1.0, incline_end_pct: 4.5 }), '1,0–4,5 %');
});

test('formatUpcomingStep: vollständiges Objekt und kompakte Zeile', () => {
  assert.equal(formatUpcomingStep(null), null);

  const full = formatUpcomingStep({
    index: 2,
    label: 'An',
    repeat_index: 2,
    repeat_count: 5,
    duration_s: 120,
    speed_start_kmh: 12.0,
    speed_end_kmh: 12.0,
    incline_start_pct: 1.0,
    incline_end_pct: 1.0,
  });
  assert.deepEqual(full, {
    label: 'An (2/5)',
    amount: '02:00',
    speed: '12,0 km/h (5:00)',
    incline: '1,0 %',
    meta: '02:00 · 12,0 km/h (5:00) · 1,0 %',
    line: 'An (2/5) · 02:00 · 12,0 km/h (5:00) · 1,0 %',
  });

  const holdNoIncline = formatUpcomingStep({
    index: 3,
    label: 'Trabpause',
    distance_m: 400,
    speed_start_kmh: null,
  });
  assert.deepEqual(holdNoIncline, {
    label: 'Trabpause',
    amount: '400 m',
    speed: 'halten',
    incline: '',
    meta: '400 m · halten',
    line: 'Trabpause · 400 m · halten',
  });
});

test('selectUpcomingSteps: maxCount, course_walk und Fallback auf next_step', () => {
  const steps = [{ index: 2 }, { index: 3 }, { index: 4 }, { index: 5 }];
  assert.deepEqual(selectUpcomingSteps({ upcoming_steps: steps }), [{ index: 2 }, { index: 3 }, { index: 4 }]);
  assert.deepEqual(selectUpcomingSteps({ upcoming_steps: steps }, 2), [{ index: 2 }, { index: 3 }]);
  assert.deepEqual(selectUpcomingSteps({ upcoming_steps: steps }, 0), []);
  assert.deepEqual(selectUpcomingSteps({ upcoming_steps: steps }, -1), []);

  assert.deepEqual(selectUpcomingSteps({ course_walk: true, upcoming_steps: steps }), []);
  assert.deepEqual(selectUpcomingSteps({ course_walk: true, next_step: { index: 2 } }), []);

  assert.deepEqual(selectUpcomingSteps({ next_step: { index: 2 } }), [{ index: 2 }]);
  assert.deepEqual(selectUpcomingSteps({ next_step: { index: 2 } }, 0), []);
  assert.deepEqual(selectUpcomingSteps({}), []);
  assert.deepEqual(selectUpcomingSteps(null), []);
});
