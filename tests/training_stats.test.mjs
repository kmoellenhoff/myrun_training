import assert from 'node:assert/strict';
import test from 'node:test';

import {
  formatAscent,
  formatHr,
  formatPaceSeconds,
  formatSpeed,
  formatTrainingStats,
  formatWatts,
} from '../src/myrun_training/web/static/training-stats.js';

test('Hilfsfunktionen formatieren Pace, Tempo, Watt, HF und Höhenmeter sauber', () => {
  assert.equal(formatPaceSeconds(365), '6:05');
  assert.equal(formatPaceSeconds(359.6), '6:00');
  assert.equal(formatPaceSeconds(0), null);
  assert.equal(formatPaceSeconds(null), null);

  assert.equal(formatSpeed(28.44), '28,4');
  assert.equal(formatSpeed(0), null);

  assert.equal(formatWatts(185.4), '185');
  assert.equal(formatWatts(0), '0');
  assert.equal(formatWatts(-5), null);

  assert.equal(formatHr(158.4), '158');
  assert.equal(formatHr(0), null);
  assert.equal(formatHr(null), null);

  assert.equal(formatAscent(42.4), '42');
  assert.equal(formatAscent(0), '0');
  assert.equal(formatAscent(-1), null);
  assert.equal(formatAscent(undefined), null);
});

test('Laufen (Strecke ablaufen, rollierender km, mit HF): HUD voll, kompakt und Live-Kacheln', () => {
  const res = formatTrainingStats({
    state: 'running',
    sport: 'run',
    ascent_m: 42,
    stats: {
      window: 'km',
      total: { avg_pace_s_per_km: 365, avg_speed_kmh: 9.86, avg_hr_bpm: 158 },
      current: { avg_pace_s_per_km: 371, avg_speed_kmh: 9.7, avg_hr_bpm: 171, distance_m: 1000 },
    },
  });
  assert.equal(res.visible, true);
  assert.equal(res.hudFull, 'Hm ↑ 42 · Ø 6:05 (km 6:11) · Ø HF 158 (km 171)');
  assert.equal(res.hudCompact, '↑ 42 m · Ø 6:05 · HF 158');
  assert.deepEqual(res.live.ascent, { show: true, label: 'Höhenmeter ↑ m', value: '42', sub: 'bisher gesamt' });
  assert.deepEqual(res.live.avgPrimary, { show: true, label: 'Ø Pace min/km', value: '6:05', sub: 'Letzter km 6:11' });
  assert.equal(res.live.avgPower.show, false);
  assert.deepEqual(res.live.avgHr, { show: true, label: 'Ø HF bpm', value: '158', sub: 'Letzter km 171 bpm' });
});

test('Laufen (Workout, Segment, ohne HF): Segment-Beschriftung und kein Ø HF 0', () => {
  const res = formatTrainingStats({
    state: 'running',
    sport: 'run',
    ascent_m: 18,
    stats: {
      window: 'segment',
      total: { avg_pace_s_per_km: 342, avg_hr_bpm: null },
      current: { avg_pace_s_per_km: 315, avg_hr_bpm: 0 },
    },
  });
  assert.equal(res.visible, true);
  assert.equal(res.hudFull, 'Hm ↑ 18 · Ø 5:42 (Segment 5:15)');
  assert.equal(res.hudCompact, '↑ 18 m · Ø 5:42');
  assert.ok(!res.hudFull.includes('HF'));
  assert.equal(res.live.avgPrimary.sub, 'Segment 5:15');
  assert.equal(res.live.avgHr.show, false);
});

test('Rad (mit simulierter Steigung und HF): Tempo, Leistung und HF statt Pace', () => {
  const res = formatTrainingStats({
    state: 'running',
    sport: 'bike',
    ascent_m: 42,
    stats: {
      window: 'km',
      total: { avg_speed_kmh: 28.4, avg_power_w: 185, avg_hr_bpm: 152 },
      current: { avg_speed_kmh: 30.1, avg_power_w: 192, avg_hr_bpm: 158 },
    },
  });
  assert.equal(res.visible, true);
  assert.equal(res.hudFull, 'Hm ↑ 42 · Ø 28,4 km/h (km 30,1) · Ø 185 W (km 192) · Ø HF 152 (km 158)');
  assert.equal(res.hudCompact, '↑ 42 m · Ø 28,4 · Ø 185 W · HF 152');
  assert.equal(res.live.ascent.show, true);
  assert.equal(res.live.avgPrimary.label, 'Ø Tempo km/h');
  assert.equal(res.live.avgPrimary.value, '28,4');
  assert.equal(res.live.avgPrimary.sub, 'Letzter km 30,1 km/h');
  assert.equal(res.live.avgPower.show, true);
  assert.equal(res.live.avgPower.value, '185');
  assert.equal(res.live.avgPower.sub, 'Letzter km 192 W');
  assert.equal(res.live.avgHr.show, true);
});

test('Rad (ERG ohne Steigung und ohne HF): Hm und HF werden weggelassen', () => {
  const res = formatTrainingStats({
    state: 'running',
    sport: 'bike',
    stats: {
      window: 'segment',
      total: { avg_speed_kmh: 31.2, avg_power_w: 210, avg_hr_bpm: null },
      current: { avg_speed_kmh: 32.0, avg_power_w: 220, avg_hr_bpm: null },
    },
  });
  assert.equal(res.visible, true);
  assert.equal(res.hudFull, 'Ø 31,2 km/h (Segment 32,0) · Ø 210 W (Segment 220)');
  assert.equal(res.hudCompact, 'Ø 31,2 · Ø 210 W');
  assert.equal(res.live.ascent.show, false);
  assert.equal(res.live.avgHr.show, false);
});

test('Im Zustand idle/ready oder bei leerem Snapshot bleibt Anzeige ausgeblendet', () => {
  for (const snap of [
    null,
    undefined,
    {},
    { state: 'idle', ascent_m: 0, stats: { window: 'km', total: {}, current: {} } },
    { state: 'ready', ascent_m: 0, stats: { window: 'segment', total: {}, current: {} } },
    { state: 'running', sport: 'bike', stats: { window: 'km', total: {}, current: {} } },
  ]) {
    const res = formatTrainingStats(snap);
    assert.equal(res.visible, false);
    assert.equal(res.hudFull, '');
    assert.equal(res.hudCompact, '');
    assert.equal(res.live.ascent.show, false);
    assert.equal(res.live.avgPrimary.show, false);
    assert.equal(res.live.avgPower.show, false);
    assert.equal(res.live.avgHr.show, false);
  }
});

test('Segmentwechsel ohne neuen Tick zeigt Gesamtwerte ohne kaputte Klammer', () => {
  const res = formatTrainingStats({
    state: 'running',
    sport: 'run',
    ascent_m: 12,
    stats: {
      window: 'segment',
      total: { avg_pace_s_per_km: 360, avg_hr_bpm: 155 },
      current: { avg_pace_s_per_km: null, avg_hr_bpm: null },
    },
  });
  assert.equal(res.hudFull, 'Hm ↑ 12 · Ø 6:00 · Ø HF 155');
  assert.equal(res.live.avgPrimary.sub, 'gesamt');
  assert.equal(res.live.avgHr.sub, 'gesamt');
});

test('Übergangszustände (pausing, resuming, finishing) behalten Anzeige ohne Flackern', () => {
  for (const state of ['pausing', 'resuming', 'finishing']) {
    const res = formatTrainingStats({
      state,
      sport: 'run',
      ascent_m: 15,
      stats: { window: 'km', total: { avg_pace_s_per_km: 350 }, current: { avg_pace_s_per_km: 350 } },
    });
    assert.equal(res.visible, true, `Zustand ${state} sollte sichtbar bleiben`);
    assert.equal(res.hudCompact, '↑ 15 m · Ø 5:50');
  }
});
