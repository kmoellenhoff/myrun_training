// Radfahrerfigur: Beinberechnung, Trittfrequenz-Rückfall und Animationszustand (ohne Renderer).
import test from 'node:test';
import assert from 'node:assert/strict';
import { solveLeg, cadenceFromSpeed, createCyclistFigure } from '../src/myrun_training/web/static/3d/cyclist.js';

test('Beine: Knie vor der Linie Hüfte–Fuß, Segmentlängen bleiben erhalten', () => {
  for (const [fz, fy] of [[0, 0.4], [0.15, 0.55], [-0.15, 0.55], [0, 0.6]]) {
    const r = solveLeg(-0.14, 0.93, fz, fy);
    const thigh = Math.hypot(r.kneeZ + 0.14, r.kneeY - 0.93), shin = Math.hypot(r.footZ - r.kneeZ, r.footY - r.kneeY);
    assert.ok(Math.abs(thigh - 0.43) < 1e-6 && Math.abs(shin - 0.43) < 1e-6);
    assert.ok(r.kneeZ >= Math.min(-0.14, r.footZ));
  }
});

test('Beine: zu weit entferntes Pedal wird auf die Beinlänge begrenzt', () => {
  const r = solveLeg(0, 1, 0, -5);
  assert.ok(Math.hypot(r.footZ, r.footY - 1) <= 0.86);
});

test('Trittfrequenz: Rückfall aus dem Tempo ist begrenzt', () => {
  assert.equal(cadenceFromSpeed(0), 0);
  assert.equal(cadenceFromSpeed(100), 110);
});

test('Figur: Stand ohne Bewegung, Pedalphase folgt der Trittfrequenz', () => {
  const f = createCyclistFigure(false, {});
  f.setSpeed(0, false);
  f.update(0.5);
  assert.ok(f.moving < 0.01);
  f.setSpeed(25, true, 60);          // 60 U/min → 1 Umdrehung/s
  const arm = f.group.children[0].children.find((c) => c.children && c.children.length === 2 && c.position.x < 0);
  const before = arm.rotation.x;
  f.update(0.25);
  const turned = (arm.rotation.x - before + 2 * Math.PI) % (2 * Math.PI);
  assert.ok(Math.abs(turned - Math.PI / 2) < 1e-6);
  assert.ok(f.moving > 0.5);
  f.dispose();
});

test('Figur: Geist ohne Schatten', () => {
  const g = createCyclistFigure(true, {});
  assert.equal(g.group.children.length, 1);
  g.dispose();
});
