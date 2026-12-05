import { test } from 'node:test';
import assert from 'node:assert/strict';
import { parseStartResume } from '../src/myrun_training/web/static/start-flow.js';

const users = [{ id: 'u1' }];
const sports = [{ id: 'run', available: true }, { id: 'bike', available: false }];
const original = { version: 1, step: 5, userId: 'u1', sport: 'run', what: 'library', selectedWorkout: 'w1', loadId: 'load1' };
const parse = (value, extra = {}) => parseStartResume(JSON.stringify(value), { users, sports, ...extra });

test('remembers only supported fields and the selected step', () => {
  const saved = parse({ ...original, confirmed: true, profile: { weight: 99 } });
  assert.equal(saved.step, 5);
  assert.equal(saved.selectedWorkout, 'w1');
  assert.equal(saved.confirmed, undefined);
  assert.equal(saved.profile, undefined);
});
test('invalid, obsolete, completed and externally replaced states are discarded', () => {
  assert.equal(parseStartResume('not json'), null);
  assert.equal(parse({ ...original, version: 0 }), null);
  assert.equal(parse(original, { snap: { state: 'finished' } }), null);
  assert.equal(parse(original, { snap: { state: 'aborted' } }), null);
  assert.deepEqual(parse(original, { snap: { state: 'ready', load_id: 'other' } }), { external: true });
  assert.equal(parse(original, { snap: { state: 'ready', load_id: 'load1' } }).step, 5);
});
test('missing users and unavailable sports fall back to their affected step', () => {
  assert.equal(parse(original, { users: [] }).step, 1);
  assert.equal(parse({ ...original, sport: 'bike' }).step, 2);
});

test('new drafts survive the same terminal snapshot, but not a new terminal instance', () => {
  const terminal = { state: 'finished', load_id: 'old', run_id: 'run1' };
  const draft = { ...original, step: 3, loadId: '', snapshotLoadId: 'old', terminalMarker: JSON.stringify(['finished', 'old']) };
  assert.equal(parse(draft, { snap: terminal }).step, 3);
  assert.equal(parse(draft, { snap: { ...terminal, load_id: 'new' } }), null);
});
test('restored chooser options are restricted to selection fields', () => {
  const restored = parse({ ...original, workoutOptions: { course: { state: { v: 2, course: 'vulkaninsel', route: 'r', profile: 'private' }, strength: 70 }, ghost: { mode: 'pace', pace: '6:00', profile: 'private' } } });
  assert.equal(restored.workoutOptions.course.state.course, 'vulkaninsel');
  assert.equal(restored.workoutOptions.course.state.profile, undefined);
  assert.equal(restored.workoutOptions.ghost.profile, undefined);
});
test('different load supersedes an unfinished draft with no load of its own', () => {
  assert.deepEqual(parse({ ...original, loadId: '', snapshotLoadId: '' }, { snap: { state: 'ready', load_id: 'new' } }), { external: true });
});


test('invalid user or sport clears dependent selections while preserving valid user', () => {
  const draft = { ...original, selectedEventKey: 'event', workoutOptions: { ghost: { mode: 'best' } }, walkOptions: { ghost: { mode: 'last' } } };
  const missingUser = parse(draft, { users: [{ id: 'different' }] });
  assert.equal(missingUser.step, 1);
  assert.equal(missingUser.userId, '');
  assert.equal(missingUser.selectedWorkout, '');
  assert.equal(missingUser.walkOptions, null);
  const missingSport = parse({ ...draft, sport: 'bike' });
  assert.equal(missingSport.step, 2);
  assert.equal(missingSport.userId, 'u1');
  assert.equal(missingSport.selectedWorkout, '');
  assert.equal(missingSport.selectedEventKey, '');
  assert.equal(missingSport.workoutOptions, null);
  assert.equal(missingSport.loadId, '');
});
