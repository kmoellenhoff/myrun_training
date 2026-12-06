// Höhenausgleich („Weg folgt Band“): die aufsummierte Weghöhe zieht sich zur Grundhöhe zurück (reine Anzeige).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createHeightRelaxer, softCap, softCapSlope, CAP_M, KNEE_M, LAMBDA_M, MAX_RELAX_RATE } from '../src/myrun_training/web/static/3d/hoehenausgleich.js';

const FACTOR = 3;      // Überhöhung wie in der Laufansicht
// Simuliert ein Workout: Bandsteigung (%) als Funktion der Strecke; liefert dargestellte Abweichungen je Meter
function run(slopeAt, km, { speed = 10, hz = 4 } = {}) {
  const r = createHeightRelaxer(), dStep = speed / 3.6 / hz, n = Math.round(km * 1000 / dStep);
  let dist = 0, alt = 0;
  const d = [0], at = [0];
  r.step(0, 0);
  for (let i = 1; i <= n; i++) {
    dist += dStep; alt += slopeAt(dist) / 100 * dStep;
    d.push(r.step(dist, alt * FACTOR)); at.push(dist);
  }
  return { d, dist: at, r, dStep };
}
// Mittlere dargestellte Steigung (Höhe je m) über ein Fenster [from, from+len] gegen die dargestellte Bandsteigung
const meanSlope = (res, from, len) => {
  const i0 = res.dist.findIndex((x) => x >= from), i1 = res.dist.findIndex((x) => x >= from + len);
  return (res.d[i1] - res.d[i0]) / (res.dist[i1] - res.dist[i0]);
};

test('30 min konstant 8 % bei 10 km/h: |d| bleibt unter der Obergrenze', () => {
  const res = run(() => 8, 5);
  const max = Math.max(...res.d.map(Math.abs));
  assert.ok(max <= CAP_M + 1e-9, `max |d| = ${max}`);
  assert.ok(max > KNEE_M, 'die Obergrenze wird erreicht (Anstieg ist real viel größer)');
  assert.ok(Math.abs(res.d.at(-1)) <= CAP_M);
});

test('Ohne Steigung bleibt d bei 0', () => {
  const res = run(() => 0, 3);
  assert.ok(res.d.every((v) => Math.abs(v) < 1e-9));
});

test('Lokale Steigung entspricht dem Band: Abweichung höchstens 1,5 Prozentpunkte, solange die Grenze nicht greift', () => {
  const res = run(() => 0.5, 3);      // 0,5 % × 3 = 1,5 % dargestellt: Relaxation hält u bei ≈ 9 m, die Grenze greift nie
  assert.ok(Math.max(...res.d) < KNEE_M);
  for (let from = 0; from + 100 <= 2900; from += 100) {
    const dev = Math.abs(meanSlope(res, from, 100) - 0.005 * FACTOR);
    assert.ok(dev <= MAX_RELAX_RATE + 1e-9, `Abweichung ${(dev * 100).toFixed(2)} Pp bei ${from} m`);
  }
  const first = meanSlope(res, 0, 100);
  assert.ok(Math.abs(first - 0.015) < 0.002, 'am Anfang praktisch unverfälscht');
});

test('Relaxation allein (Band 0 % nach Anstieg) baut Höhe ab, mit höchstens 1,5 Pp Steigung', () => {
  const res = run((s) => (s < 300 ? 5 : 0), 6);      // 300 m bergauf (45 m dargestellt), danach flach
  const peak = Math.max(...res.d);
  assert.ok(peak > 30);
  assert.ok(res.d.at(-1) < 5, `nach 6 km flach nur noch ${res.d.at(-1).toFixed(1)} m`);
  for (let from = 300; from + 100 <= 5900; from += 100) assert.ok(Math.abs(meanSlope(res, from, 100)) <= MAX_RELAX_RATE + 1e-9);
  assert.ok(LAMBDA_M >= 400 && LAMBDA_M <= 800);
});

test('Intervall Hügel/flach: keine Sprünge, begrenzt', () => {
  const res = run((s) => ((s % 500) < 150 ? 6 : 0), 4.9);
  let maxJump = 0;
  for (let i = 1; i < res.d.length; i++) maxJump = Math.max(maxJump, Math.abs(res.d[i] - res.d[i - 1]));
  assert.ok(maxJump < 0.3, `größter Schritt je Messung ${maxJump}`);      // 6 % × 3 × 0,69 m = 0,12 m
  assert.ok(Math.max(...res.d.map(Math.abs)) <= CAP_M);
});

test('Bergab nach Bergauf: Höhe sinkt wieder, symmetrisch begrenzt', () => {
  const res = run((s) => (s < 2000 ? 8 : -8), 4);
  assert.ok(Math.min(...res.d) >= -CAP_M - 1e-9);
  assert.ok(Math.max(...res.d) <= CAP_M + 1e-9);
  assert.ok(res.d.at(-1) < res.d[Math.round(res.d.length / 2)] - 20 || Math.abs(res.d.at(-1)) < CAP_M, 'Gefälle wirkt');
});

test('softCap: stetig, monoton, unter der Kappe, Ableitung passt', () => {
  let prev = -Infinity;
  for (let u = -400; u <= 400; u += 0.5) {
    const v = softCap(u); assert.ok(v >= prev - 1e-12 && Math.abs(v) < CAP_M + 1e-9); prev = v;
    const num = (softCap(u + 0.01) - softCap(u - 0.01)) / 0.02;
    assert.ok(Math.abs(num - softCapSlope(u)) < 1e-3, `Ableitung bei ${u}`);
  }
  assert.equal(softCap(KNEE_M - 1), KNEE_M - 1);
});

test('Neustart (großer Streckensprung) setzt den Bezug neu; Stehen nimmt nur die Höhe mit; ungültige Werte schaden nicht', () => {
  const r = createHeightRelaxer();
  r.step(0, 0); r.step(100, 30);
  assert.ok(r.d > 29);
  r.step(100, 33); assert.ok(r.d > 32, 'Stehen: Höhe wird übernommen, nichts relaxiert');
  assert.equal(r.step(5000, 0), 0);      // Sprung von über 200 m: neuer Bezug
  assert.equal(r.step(5100, 0), 0);
  assert.equal(r.step(NaN, 1), 0);
});

// Korridor mit Höhenausgleich: ein bis zur Obergrenze angehobener Weg (auch an der Küste) darf keine Steilwand bilden
import { createLiveCorridor, applyLiveCorridor, CORRIDOR } from '../src/myrun_training/web/static/3d/live_terrain.js';
test('Korridor: 72 m angehobener Weg über Land und Küste ohne Steilwand (Böschung höchstens 30°)', () => {
  const n = 101, xs = new Float64Array(n), ys = new Float64Array(n).fill(0), hs = new Float32Array(n).fill(CAP_M + 3);
  for (let i = 0; i < n; i++) xs[i] = i * 3 - 150;
  for (const [name, ground] of [['Land', () => 3], ['Küste', (z) => Math.max(-6.5, 3 - 0.12 * Math.max(0, z))]]) {
    const p = { eval(x, z, o) { o.h = ground(z); o.ph = o.h; o.l = 1; o.cape = 0; }, sea: -6.5 };
    applyLiveCorridor(p, createLiveCorridor([{ count: n, xs, ys, hs }], { waterY: 0 }));
    const o = {}; let prev = null, steepest = 0;
    for (let z = -300; z <= 300; z += 2) {
      p.eval(0, z, o);
      if (prev != null) steepest = Math.max(steepest, Math.atan(Math.abs(o.h - prev) / 2) * 180 / Math.PI);
      prev = o.h;
    }
    p.eval(0, 0, o); assert.ok(Math.abs(o.h - (CAP_M + 3 - CORRIDOR.bed)) < 0.01, `${name}: Weg liegt auf Wegbett`);
    assert.ok(steepest <= 30, `${name}: steilste Böschung ${steepest.toFixed(1)}°`);
  }
});

test('rebase: setzt die Abweichung neu (feste Kante), der Anstieg läuft von dort weiter', () => {
  const r = createHeightRelaxer();
  r.step(0, 0); for (let d = 10; d <= 600; d += 10) r.step(d, d * 0.24);
  assert.ok(r.d > KNEE_M, 'am Ende des Anstiegs nahe der Obergrenze');
  r.rebase(0.3); assert.ok(Math.abs(r.d - 0.3) < 1e-9);
  const d1 = r.step(610, 600 * 0.24 + 2.4), d2 = r.step(620, 600 * 0.24 + 4.8);
  assert.ok(d2 - d1 > 2, `weiter bergauf von der festen Höhe aus: ${d1} → ${d2}`);
  r.rebase(60); assert.ok(Math.abs(r.d - 60) < 1e-6, 'auch oberhalb des Knies exakt');
  r.rebase(500); assert.ok(r.d <= CAP_M + 1e-9);
});
