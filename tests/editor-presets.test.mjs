import { test } from 'node:test';
import assert from 'node:assert/strict';
import { presetNames, createPreset, duplicateBlock } from '../src/myrun_training/web/static/editor-presets.js';

function segments(blocks) { return blocks.flatMap((b) => b.type === 'repeat' ? segments(b.segments) : [b]); }
test('Bausteine passen zur Sportart und sind unabhängige Vorschläge', () => {
  for (const sport of ['run', 'bike']) {
    assert.equal(presetNames(sport).length, 6);
    presetNames(sport).forEach((_, i) => {
      const a = createPreset(sport, i), b = createPreset(sport, i);
      assert.deepEqual(a, b);
      for (const s of segments(a)) {
        assert.equal(s.speed_mode, sport === 'run' ? 'pace_pct' : 'power_pct');
        assert.ok(s.duration_s > 0);
      }
      segments(a)[0].label = 'Geändert';
      assert.notEqual(segments(b)[0].label, 'Geändert');
    });
  }
  assert.throws(() => createPreset('bike', 99), /Unbekannter Baustein/);
});
test('Duplizieren kopiert den gesamten verschachtelten Block direkt darunter', () => {
  const blocks = [{ type: 'repeat', segments: [{ type: 'repeat', segments: [{ type: 'segment', messages: [{ text: 'Hallo' }] }] }] }, { type: 'segment' }];
  assert.equal(duplicateBlock(blocks, 0), true);
  assert.deepEqual(blocks[0], blocks[1]);
  blocks[1].segments[0].segments[0].messages[0].text = 'Neu';
  assert.equal(blocks[0].segments[0].segments[0].messages[0].text, 'Hallo');
  assert.equal(duplicateBlock(blocks, -1), false);
});
