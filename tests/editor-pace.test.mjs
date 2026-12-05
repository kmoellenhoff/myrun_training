import { test } from 'node:test';
import assert from 'node:assert/strict';
import { parsePace, formatPace } from '../src/myrun_training/web/static/editor-pace.js';

test('Pace wird in ganzen Sekunden gespeichert und als min:ss angezeigt', () => {
  for (const [text, seconds] of [['2:24', 144], ['5:03', 303], ['75:00', 4500]]) {
    assert.equal(parsePace(text), seconds);
    assert.equal(formatPace(seconds), text);
  }
  assert.equal(parsePace(''), null);
  for (const bad of ['2:23', '75:01', '5:60', '5:3', '5', '5:03.5', '-5:00', '0:00']) {
    assert.ok(Number.isNaN(parsePace(bad)), bad);
  }
});
