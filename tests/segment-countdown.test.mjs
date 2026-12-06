import assert from 'node:assert/strict';
import test from 'node:test';
import { actualSpeedMps, fitCountdownFont, isCompactViewport, roundMeters, segmentCountdown } from '../src/myrun_training/web/static/segment-countdown.js';

const snap = (cur, extra = {}) => ({
  state: 'running', connected: true, course_walk: null,
  telemetry: { speed_meas_kmh: 18 },   // 5 m/s
  current_step: { open: false, remaining_s: null, remaining_m: null, ...cur },
  ...extra,
});

test('Zeitsegment: nur in den letzten 10 Sekunden, aufgerundet', () => {
  assert.equal(segmentCountdown(snap({ remaining_s: 10.5 })), null);
  assert.equal(segmentCountdown(snap({ remaining_s: 10 })).text, '10');
  assert.equal(segmentCountdown(snap({ remaining_s: 9.2 })).text, '10');
  assert.equal(segmentCountdown(snap({ remaining_s: 8.9 })).text, '9');
  assert.equal(segmentCountdown(snap({ remaining_s: 0.4 })).text, '1');
  assert.equal(segmentCountdown(snap({ remaining_s: 0 })), null);
  assert.equal(segmentCountdown(snap({ remaining_s: 600 })), null);
  assert.equal(segmentCountdown(snap({ remaining_s: 5 })).kind, 'time');
});

test('Zeitsegment: lokale Fortschreibung, nie unter 0', () => {
  assert.equal(segmentCountdown(snap({ remaining_s: 7 }), { elapsedS: 2.5 }).text, '5');
  assert.equal(segmentCountdown(snap({ remaining_s: 12 }), { elapsedS: 3 }).text, '9');
  assert.equal(segmentCountdown(snap({ remaining_s: 3 }), { elapsedS: 5 }), null);
});

test('Distanzsegment: Schwelle über Restdistanz / Ist-Tempo', () => {
  assert.equal(segmentCountdown(snap({ remaining_m: 51 })), null);       // 10,2 s
  assert.equal(segmentCountdown(snap({ remaining_m: 50 })).text, '50 m'); // 10 s
  assert.equal(segmentCountdown(snap({ remaining_m: 35 })).text, '35 m');
  assert.equal(segmentCountdown(snap({ remaining_m: 36.4 })).text, '35 m');
  assert.equal(segmentCountdown(snap({ remaining_m: 8.4 })).text, '8 m');
  assert.equal(segmentCountdown(snap({ remaining_m: 0.2 })).text, '1 m');
  assert.equal(segmentCountdown(snap({ remaining_m: 0 })), null);
  // langsameres Tempo: 2 m/s → ab 20 m
  const slow = { telemetry: { speed_meas_kmh: 7.2 } };
  assert.equal(segmentCountdown(snap({ remaining_m: 20 }, slow)).text, '20 m');
  assert.equal(segmentCountdown(snap({ remaining_m: 30 }, slow)), null);
});

test('Distanzsegment: ohne Ist-Tempo nichts; lokale Fortschreibung', () => {
  assert.equal(segmentCountdown(snap({ remaining_m: 10 }, { telemetry: { speed_meas_kmh: 0 } })), null);
  assert.equal(segmentCountdown(snap({ remaining_m: 10 }, { telemetry: {} })), null);
  assert.equal(segmentCountdown(snap({ remaining_m: 10 }, { telemetry: { speed_set_kmh: 12 } })), null);
  assert.equal(segmentCountdown(snap({ remaining_m: 60 }), { elapsedS: 2 }).text, '50 m');
  assert.equal(segmentCountdown(snap({ remaining_m: 5 }), { elapsedS: 3 }), null);
});

test('Rad: Geschwindigkeit aus speed_kmh', () => {
  const bike = snap({ remaining_m: 40 }, { telemetry: { speed_kmh: 36 }, bike: { trainer_connected: true } });
  assert.equal(segmentCountdown(bike).text, '40 m');
  assert.equal(actualSpeedMps(bike), 10);
  assert.equal(segmentCountdown(snap({ remaining_s: 4 }, { bike: { trainer_connected: false } })), null);
});

test('Rundung der Meter', () => {
  assert.deepEqual([47, 12.4, 12.6, 10, 9.6, 9.4, 1.2, 0.1].map(roundMeters), [45, 10, 15, 10, 10, 9, 1, 1]);
});

test('Ausschlüsse: offen, Strecke ablaufen, Pause, Verbindung, beobachten', () => {
  const t = { remaining_s: 5 };
  assert.equal(segmentCountdown(snap({ ...t, open: true })), null);
  assert.equal(segmentCountdown(snap(t, { course_walk: { name: 'x' } })), null);
  assert.equal(segmentCountdown(snap(t, { state: 'paused' })), null);
  assert.equal(segmentCountdown(snap(t, { state: 'pausing' })), null);
  assert.equal(segmentCountdown(snap(t, { state: 'connection_lost' })), null);
  assert.equal(segmentCountdown(snap(t, { state: 'listen_only' })), null);
  assert.equal(segmentCountdown(snap(t, { connected: false })), null);
  assert.equal(segmentCountdown(snap(t, { link_status: 'down' })), null);
  assert.equal(segmentCountdown(snap(t), { linkUp: false }), null);
  assert.equal(segmentCountdown(snap(t, { current_step: null })), null);
  assert.equal(segmentCountdown(null), null);
  assert.equal(segmentCountdown(snap(t)).text, '5');
});

test('Platzwahl: kleine Smartphones kompakt, Desktop/Tablet groß', () => {
  assert.equal(isCompactViewport(390, 844), true);
  assert.equal(isCompactViewport(844, 390), true);
  assert.equal(isCompactViewport(599, 800), true);
  assert.equal(isCompactViewport(1000, 499), true);
  assert.equal(isCompactViewport(1000, 740), false);
  assert.equal(isCompactViewport(1280, 800), false);
});

test('Schriftgröße über dem Panel: ca. 85 %, bei knappem Platz kleiner', () => {
  assert.equal(fitCountdownFont(144, null), 122);
  assert.equal(fitCountdownFont(144, 400), 122);
  assert.equal(fitCountdownFont(144, 56), 50);      // 56 / 1,12
  assert.equal(fitCountdownFont(144, 5), 20);       // Untergrenze
});
