// Reine Logiktests für plus-minus-model.js: Lage (fünf Fälle), Ausblenden, Anfrage-Body, Tastenzuordnung, Anordnung in 3D.
import test from 'node:test';
import assert from 'node:assert/strict';
import {
  PM_MODES, plusMinusState, plusMinusRequest, plusMinusKeyDelta, keyDirection, plusMinusPlace,
} from '../src/myrun_training/web/static/plus-minus-model.js';

const LIMITS = { max_speed_kmh: 16, min_speed_kmh: 0.5 };
const runWorkout = (over = {}) => ({
  state: 'running', sport: 'run', erg_enabled: true, course_walk: null,
  telemetry: { speed_meas_kmh: 11, speed_set_kmh: 11 },
  current_step: { target_speed: { kmh: 11.55 } },
  manual_offsets: { speed_kmh: 0, speed_pct: 5, incline_pct: 0 },
  ...over,
});
const runWalk = (over = {}) => ({
  state: 'running', sport: 'run', erg_enabled: true,
  course_walk: { speed_limit_kmh: 15, speed_limit_source: 'Nutzergrenze' },
  telemetry: { speed_meas_kmh: 10, speed_set_kmh: 10 },
  ...over,
});
const bike = (b, over = {}) => ({
  state: 'running', sport: 'bike', erg_enabled: true, course_walk: null,
  bike: { mode: 'erg', effective_mode: 'erg', free_section: false, erg_offset_pct: 0, gear: 12, gears: 24, grade_pct: 3.5, target_power_w: 160, ...b },
  ...over,
});
const st = (snap, o = {}) => plusMinusState(snap, { link: 'up', limits: LIMITS, ...o });

test('Laufen, Workout: Tempo ±5 % mit Versatz und Soll-Tempo', () => {
  const s = st(runWorkout());
  assert.equal(s.mode, PM_MODES.RUN_WORKOUT);
  assert.equal(s.caption, '5 %');
  assert.equal(s.value, 'Tempo +5 % · 11,6 km/h');
  assert.equal(s.plusLabel, 'Tempo um 5 Prozent erhöhen');
  assert.equal(s.minusLabel, 'Tempo um 5 Prozent senken');
  assert.deepEqual(plusMinusRequest(s.mode, 1), { call: 'adjust', arg: { speed_delta_pct: 5 } });
  assert.deepEqual(plusMinusRequest(s.mode, -1), { call: 'adjust', arg: { speed_delta_pct: -5 } });
  assert.equal(st(runWorkout({ manual_offsets: { speed_pct: 0 } })).value, 'Tempo ±0 % · 11,6 km/h');
  assert.equal(st(runWorkout({ manual_offsets: { speed_pct: -10 } })).value, 'Tempo −10 % · 11,6 km/h');
});

test('Laufen, Workout: Soll-Tempo wird an der globalen Grenze gekappt angezeigt', () => {
  assert.equal(st(runWorkout({ current_step: { target_speed: { kmh: 18 } } })).value, 'Tempo +5 % · 16,0 km/h');
});

test('Laufen, Strecke ablaufen: aktuelles Tempo ±5 %', () => {
  const s = st(runWalk());
  assert.equal(s.mode, PM_MODES.RUN_WALK);
  assert.equal(s.caption, '5 %');
  assert.equal(s.value, '10,0 km/h');
  assert.deepEqual(plusMinusRequest(s.mode, 1), { call: 'setWalkSpeed', arg: { delta_pct: 5 } });
  assert.deepEqual(plusMinusRequest(s.mode, -1), { call: 'setWalkSpeed', arg: { delta_pct: -5 } });
  assert.equal(s.canPlus, true);
  assert.equal(s.canMinus, true);
});

test('Laufen, Strecke ablaufen: + bei erreichter Grenze, − am Minimum gesperrt (sichtbar bleibt es)', () => {
  assert.equal(st(runWalk({ telemetry: { speed_meas_kmh: 15, speed_set_kmh: 15 } })).canPlus, false);
  assert.equal(st(runWalk({ telemetry: { speed_meas_kmh: 14.5, speed_set_kmh: 14.5 } })).canPlus, true);
  assert.equal(st(runWalk({ telemetry: { speed_meas_kmh: 0.5, speed_set_kmh: 0.5 } })).canMinus, false);
});

test('Rad, ERG mit Workout: Intensität ±5 %', () => {
  const s = st(bike({ erg_offset_pct: 10 }));
  assert.equal(s.mode, PM_MODES.BIKE_ERG_OFFSET);
  assert.equal(s.caption, '5 %');
  assert.equal(s.value, 'Intensität +10 %');
  assert.equal(s.plusLabel, 'Intensität um 5 Prozent erhöhen');
  assert.deepEqual(plusMinusRequest(s.mode, 1), { call: 'bikeGear', arg: 1 });
  assert.deepEqual(plusMinusRequest(s.mode, -1), { call: 'bikeGear', arg: -1 });
  assert.equal(st(bike({ erg_offset_pct: 0 })).value, 'Intensität ±0 %');
});

test('Rad, freies Fahren in ERG: Zielleistung ±5 %', () => {
  const s = st(bike({ target_power_w: 160 }, { course_walk: { speed_limit_kmh: null } }));
  assert.equal(s.mode, PM_MODES.BIKE_POWER);
  assert.equal(s.caption, '5 %');
  assert.equal(s.value, '160 W');
  assert.equal(s.plusLabel, 'Zielleistung um 5 Prozent erhöhen');
  assert.deepEqual(plusMinusRequest(s.mode, 1), { call: 'bikeGear', arg: 1 });
});

test('Rad, Steigungsmodus und FreeRide-Abschnitt: Gang ±1', () => {
  const sim = st(bike({ mode: 'sim', effective_mode: 'sim', gear: 13, grade_pct: 3.5 }, { course_walk: {} }));
  assert.equal(sim.mode, PM_MODES.BIKE_GEAR);
  assert.equal(sim.caption, 'Gang');
  assert.equal(sim.value, 'Gang 13/24 · +3,5 %');
  assert.equal(sim.plusLabel, 'Gang hoch');
  assert.equal(sim.minusLabel, 'Gang runter');
  assert.deepEqual(plusMinusRequest(sim.mode, 1), { call: 'bikeGear', arg: 1 });
  const free = st(bike({ mode: 'erg', effective_mode: 'sim', free_section: true, gear: 12 }));
  assert.equal(free.mode, PM_MODES.BIKE_GEAR);
});

test('Ausblenden: Training pausiert, bereit, beendet, Verbindung weg, ERG aus, Band steht, kein Soll-Tempo', () => {
  for (const state of ['paused', 'ready', 'idle', 'finished', 'aborted', 'starting', 'pausing', 'connection_lost']) {
    assert.equal(st(runWorkout({ state })), null, `Lauf ${state}`);
    assert.equal(st(runWalk({ state })), null, `Strecke ${state}`);
    assert.equal(st(bike({}, { state })), null, `Rad ${state}`);
  }
  for (const link of ['down', 'connecting']) {
    assert.equal(st(runWorkout(), { link }), null);
    assert.equal(st(bike({}), { link }), null);
  }
  assert.equal(st(runWorkout({ erg_enabled: false })), null);
  assert.equal(st(runWalk({ erg_enabled: false })), null);
  assert.equal(st(bike({}, { erg_enabled: false })), null);
  assert.equal(st(runWorkout({ telemetry: { speed_meas_kmh: 0 } })), null);
  assert.equal(st(runWalk({ telemetry: { speed_meas_kmh: 0.1, speed_set_kmh: 0.1 } })), null);
  assert.equal(st(runWorkout({ current_step: { target_speed: { kmh: null } } })), null);
  assert.equal(st(runWorkout({ current_step: null })), null);
  assert.equal(st(runWalk({ connection_lost: true })), null);
  assert.equal(st(null), null);
  assert.equal(st(undefined), null);
});

test('Tastenzuordnung: + = PageUp, - PageDown; Pfeiltasten nie', () => {
  for (const key of ['+', '=', 'PageUp']) assert.equal(plusMinusKeyDelta({ key }), 1, key);
  for (const key of ['-', 'PageDown']) assert.equal(plusMinusKeyDelta({ key }), -1, key);
  for (const key of ['ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight', 'Enter', ' ', 'a', '1', 'Home', '_']) assert.equal(plusMinusKeyDelta({ key }), 0, key);
});

test('Tastenzuordnung: Wiederholung (repeat), Modifikatoren und Eingabefelder werden ignoriert', () => {
  assert.equal(plusMinusKeyDelta({ key: 'PageUp', repeat: true }), 0);
  assert.equal(plusMinusKeyDelta({ key: '+', repeat: true }), 0);
  assert.equal(plusMinusKeyDelta({ key: '-', repeat: false }), -1);
  assert.equal(plusMinusKeyDelta({ key: '+', ctrlKey: true }), 0);
  assert.equal(plusMinusKeyDelta({ key: '-', metaKey: true }), 0);
  assert.equal(plusMinusKeyDelta({ key: '=', altKey: true }), 0);
  for (const tagName of ['INPUT', 'TEXTAREA', 'SELECT']) assert.equal(plusMinusKeyDelta({ key: '+', target: { tagName } }), 0, tagName);
  assert.equal(plusMinusKeyDelta({ key: '+', target: { tagName: 'DIV', isContentEditable: true } }), 0);
  assert.equal(plusMinusKeyDelta({ key: '+', target: { tagName: 'BUTTON' } }), 1);
  // Die reine Richtung kennt keine Wiederholung (dient nur zum Unterdrücken der Standardaktion).
  assert.equal(keyDirection('PageUp'), 1);
  assert.equal(keyDirection('ArrowUp'), 0);
});

test('Anordnung: Desktop = Spalte am rechten Rand, senkrecht mittig im freien Streifen', () => {
  const lay = plusMinusPlace({ box: { w: 1264, h: 558 }, hudRight: { left: 907, top: 13, right: 1251, bottom: 197 },
    tools: { left: 120, top: 501, right: 1255, bottom: 549 } });
  assert.equal(lay.layout, 'column');
  assert.equal(lay.size, 96);
  assert.ok(lay.top >= 197 + 8 && lay.top + 2 * 96 + 44 + 16 <= 501 - 8);
  assert.ok(Math.abs(lay.top + (2 * 96 + 44 + 16) / 2 - 558 / 2) <= 60);
});

test('Anordnung: Tablet verkleinert die Flächen (mind. 64), Smartphone quer = Reihe in der HUD-Lücke', () => {
  const tab = plusMinusPlace({ box: { w: 1008, h: 526 }, hudRight: { left: 651, top: 13, right: 995, bottom: 191 },
    tools: { left: 12, top: 435, right: 999, bottom: 517 } });
  assert.equal(tab.layout, 'column');
  assert.ok(tab.size >= 64 && tab.size < 96);
  const phone = plusMinusPlace({ box: { w: 828, h: 237 }, hudLeft: { left: 7, top: 7, right: 221, bottom: 159 },
    hudRight: { left: 551, top: 7, right: 743, bottom: 125 }, tools: { left: 470, top: 200, right: 823, bottom: 232 },
    ghost: { left: 308, top: 9, right: 452, bottom: 31 } });
  assert.equal(phone.layout, 'row');
  assert.equal(phone.size, 64);
  assert.ok(phone.fits);
  assert.ok(phone.left >= 221 + 8 && phone.left + phone.width <= 551 - 8);
  assert.ok(phone.top >= 31 + 6 && phone.top + 64 <= 200 - 60);
});

test('Anordnung: Reihe ohne Platz meldet fits=false', () => {
  const tiny = plusMinusPlace({ box: { w: 724, h: 167 }, hudLeft: { left: 7, top: 7, right: 231, bottom: 115 },
    hudRight: { left: 425, top: 7, right: 637, bottom: 125 }, tools: { left: 5, top: 139, right: 719, bottom: 202 },
    ghost: { left: 260, top: 9, right: 404, bottom: 31 } });
  assert.equal(tiny.layout, 'row');
  assert.equal(tiny.fits, false);
});
