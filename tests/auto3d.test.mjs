// Automatisch zur 3D-Ansicht beim Trainingsstart (Nutzereinstellung): Regeln aus auto-3d.js.
import { strict as assert } from 'node:assert';
import { readFile } from 'node:fs/promises';
import { test } from 'node:test';
const source = await readFile(new URL('../src/myrun_training/web/static/auto-3d.js', import.meta.url), 'utf8');
const { createAuto3d } = await import('data:text/javascript;base64,' + Buffer.from(source).toString('base64'));

const snap = (state, extra = {}) => ({ load_id: 'a', state, user: { id: 'u', auto_3d_on_start: true }, scene3d: { course_id: 'klaus_island' }, ...extra });
function rig(route = 'live') {
  const r = { route, jumps: 0 };
  r.a = createAuto3d({ route: () => r.route, go: () => { r.jumps += 1; } });
  return r;
}

test('Start: bereit -> starting -> running wechselt genau einmal', () => {
  const r = rig();
  for (const st of ['ready', 'starting', 'running', 'running', 'paused', 'resuming', 'running', 'running']) r.a.update(snap(st));
  assert.equal(r.jumps, 1);
});
test('Start an der Konsole (bereit -> running) wechselt ebenfalls', () => {
  const r = rig('training');
  r.a.update(snap('ready')); r.a.update(snap('running'));
  assert.equal(r.jumps, 1);
});
test('Startseite: bereit -> running wechselt genau einmal zu 3D', () => {
  const r = rig('start');
  r.a.update(snap('ready')); r.a.update(snap('running')); r.a.update(snap('running'));
  assert.equal(r.jumps, 1);
});
test('Einstellung aus (oder fehlend): kein Wechsel', () => {
  for (const user of [{ id: 'u', auto_3d_on_start: false }, { id: 'u' }, null]) {
    const r = rig(); r.a.update(snap('ready', { user })); r.a.update(snap('running', { user }));
    assert.equal(r.jumps, 0);
  }
});
test('Training ohne 3D-Kurs: kein Wechsel', () => {
  const r = rig(); r.a.update(snap('ready', { scene3d: undefined })); r.a.update(snap('running', { scene3d: undefined }));
  assert.equal(r.jumps, 0);
});
test('Nach Pause/Weiter und nach Neuladen mitten im Lauf: kein Wechsel', () => {
  const r = rig();
  for (const st of ['running', 'paused', 'resuming', 'running']) r.a.update(snap(st));
  assert.equal(r.jumps, 0);
  const r2 = rig();
  r2.a.update(snap('ready')); r2.a.update(snap('starting')); r2.a.update(snap('running')); r2.jumps = 0;
  r2.a.update(snap('paused')); r2.a.update(snap('running'));
  assert.equal(r2.jumps, 0);
});
test('Nur auf Live-, Start- und Trainingsseite; schon in 3D oder auf anderer Seite: kein Wechsel, und später auch nicht nachgeholt', () => {
  for (const route of ['3d', 'nutzer', 'editor', 'historie', 'laufband', 'einstellungen', 'karte', 'kalender', 'bibliothek']) {
    const r = rig(route); r.a.update(snap('ready')); r.a.update(snap('running'));
    r.route = 'live'; r.a.update(snap('running'));
    assert.equal(r.jumps, 0, route);
  }
});
test('Neues Training (andere load_id) wechselt wieder einmal', () => {
  const r = rig();
  r.a.update(snap('ready')); r.a.update(snap('running'));
  r.a.update(snap('finished')); r.a.update(snap('idle', { load_id: null }));
  r.a.update(snap('ready', { load_id: 'b' })); r.a.update(snap('running', { load_id: 'b' }));
  assert.equal(r.jumps, 2);
});
