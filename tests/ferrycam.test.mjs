// C2: Kameraführung bei Steg und Überfahrt (reine Funktionen, 3d/ferrycam.js)
import { strict as assert } from 'node:assert';
import { test } from 'node:test';
const { ferryShot, ferryPhase, shotWeight, SHOTS } = await import(new URL('../src/myrun_training/web/static/3d/ferrycam.js', import.meta.url));
const ferry = { edges: { steg_ab: 'steg_ab', steg_an: 'steg_an', out: 'ueberfahrt_ab', in: 'ueberfahrt_an' } };
const dist = (a, b) => Math.hypot(a.x - b.x, a.y - b.y, a.z - b.z);
const dir = { x: 1, y: 0, z: 0 };

test('Phase je Kante', () => {
  assert.equal(ferryPhase(ferry, 'steg_ab'), 'pier_out');
  assert.equal(ferryPhase(ferry, 'ueberfahrt_ab'), 'out');
  assert.equal(ferryPhase(ferry, 'ueberfahrt_an'), 'in');
  assert.equal(ferryPhase(ferry, 'steg_an'), 'pier_in');
  assert.equal(ferryPhase(ferry, 'steg_ab~r'), 'pier_in');
  assert.equal(ferryPhase(ferry, 'steg_an~r'), 'pier_out');
  assert.equal(ferryPhase(ferry, 'ueberfahrt_ab~r'), null);
  assert.equal(shotWeight(ferryPhase(ferry, 'steg_ab~r'), 1), 0);
  assert.equal(shotWeight(ferryPhase(ferry, 'steg_an~r'), 1), 1);
  assert.equal(ferryPhase(ferry, 'kueste_1'), null);
  assert.equal(ferryPhase(null, 'x'), null);
});

test('Gewicht blendet auf dem Steg weich ein und danach weich aus', () => {
  assert.equal(shotWeight('pier_out', 0), 0);
  assert.equal(shotWeight('pier_out', 1), 1);
  assert.equal(shotWeight('out', 0.3), 1);
  assert.equal(shotWeight('in', 0.3), 1);
  assert.equal(shotWeight('pier_in', 0), 1);
  assert.equal(shotWeight('pier_in', 1), 0);
  let last = -1; for (let f = 0; f <= 1; f += 0.05) { const w = shotWeight('pier_out', f); assert.ok(w >= last); last = w; }
  assert.equal(shotWeight('kueste', 0.5), 0);
});

test('Kamera hängt an der gezeichneten Figurposition, unabhängig vom Zeitraffer', () => {
  // gezeichnete Figur weit draußen (Zeitraffer 10x: 120 m Bild für 12 m gelaufen): Abstand der Kamera bleibt fest
  for (const style of ['speedboat', 'lantern', 'bridge']) {
    for (const x of [0, 40, 120, 190]) {
      const s = ferryShot({ style, kind: 'out', figure: { x, y: 2, z: 5 }, dir });
      const S = SHOTS[style];
      assert.ok(Math.abs((x - s.pos.x) - S.back) < 1e-9, `${style} Rückstand`);
      assert.ok(Math.abs(s.pos.z - (5 + S.side)) < 1e-9 || Math.abs(s.pos.z - (5 - S.side)) < 1e-9);
      assert.equal(s.weight, 1);
    }
  }
});

test('Boot: Figur und Bug im Bild, Blick nach vorn; Ankunft blickt zum Boot hinter der Figur', () => {
  const fig = { x: 10, y: 1, z: 0 };
  const out = ferryShot({ style: 'speedboat', kind: 'out', figure: fig, dir });
  assert.ok(out.look.x > fig.x && out.pos.x < fig.x);
  assert.ok(dist(out.pos, fig) < 8);
  const arr = ferryShot({ style: 'speedboat', kind: 'in', figure: fig, dir });
  assert.ok(arr.look.x < out.look.x);
  const lan = ferryShot({ style: 'lantern', kind: 'out', figure: fig, dir });
  assert.ok(dist(lan.pos, fig) < dist(out.pos, fig) + 1, 'Nebelboot: nicht weiter');
});

test('Brücke: tiefe Kamera, weiter Blick geradeaus', () => {
  const fig = { x: 0, y: 3, z: 0 };
  const b = ferryShot({ style: 'bridge', kind: 'out', figure: fig, dir: { x: 0, y: 0, z: -1 } });
  assert.ok(b.pos.y - fig.y < 2.5 && b.look.z < -20 && b.pos.z > 0);
});

test('Ego: Blick vom Bug, eigene Figur bleibt dahinter', () => {
  const fig = { x: 0, y: 1, z: 0 };
  const e = ferryShot({ style: 'speedboat', kind: 'out', figure: fig, dir, ego: true });
  assert.ok(e.pos.x > 2 && e.pos.y > fig.y + 1.5 && e.look.x > e.pos.x + 20);
  const p = ferryShot({ style: 'speedboat', kind: 'pier_out', frac: 0, figure: fig, dir, ego: true });
  assert.ok(p.pos.x <= 0.31);
  const br = ferryShot({ style: 'bridge', kind: 'out', figure: fig, dir, ego: true });
  assert.ok(Math.abs(br.pos.x - 0.3) < 1e-9);
});
