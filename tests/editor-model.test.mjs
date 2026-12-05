import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mapBlocks, moveBlock } from '../src/myrun_training/web/static/editor-model.js';

const repeat = (...segments) => ({ type: 'repeat', count: 2, segments });
const seg = (label) => ({ type: 'segment', label });
const copy = (blocks) => mapBlocks(blocks, (s) => ({ ...s }), (r, segments) => ({ ...r, segments }));

test('verschachtelte Wiederholungen bleiben beim Umwandeln erhalten und unabhängig', () => {
  const original = [repeat(seg('An'), repeat(repeat(seg('Aus'))))];
  const result = copy(original);
  assert.deepEqual(result, original);
  result[0].segments[1].segments[0].segments[0].label = 'Neu';
  assert.equal(original[0].segments[1].segments[0].segments[0].label, 'Aus');
  assert.throws(() => copy([repeat(repeat(repeat(repeat(seg('zu tief')))))]), /3 Ebenen/);
});

test('Verschieben bleibt auf derselben Ebene', () => {
  const inner = [seg('A'), repeat(seg('B')), seg('C')];
  assert.equal(moveBlock(inner, 1, -1), true);
  assert.equal(inner[0].type, 'repeat');
  assert.equal(moveBlock(inner, 0, -1), false);
  assert.deepEqual(inner.map((b) => b.label || 'repeat'), ['repeat', 'A', 'C']);
});

import { formatStepLabel } from '../src/myrun_training/web/static/workout-steps.js';
test('verschachtelte Schrittanzeige zeigt den vollständigen Pfad und erhält flache Anzeige', () => {
  const path = [{ index: 2, count: 3 }, { index: 1, count: 5 }];
  assert.equal(formatStepLabel({ label: 'An', repeat_index: 1, repeat_count: 5, repeat_path: path }), 'An (2/3 · 1/5)');
  assert.equal(formatStepLabel({ label: 'An (1/5)', repeat_path: path }), 'An (2/3 · 1/5)');
  assert.equal(formatStepLabel({ label: 'An', repeat_index: 1, repeat_count: 5 }), 'An (1/5)');
});
