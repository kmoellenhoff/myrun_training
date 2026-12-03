import { test } from 'node:test';
import assert from 'node:assert/strict';
import { ghostRouteSegment } from '../src/myrun_training/web/static/3d/ghost-route.js';

test('Gespeicherte Wende nutzt den Versatz und begrenzt die Inselstrecke', () => {
  const edges = new Map([['weg', {len: 400}], ['weg~r', {len: 400}]]);
  const segments = [{edge_id: 'weg', start_m: 0, length_m: 150},
    {edge_id: 'weg~r', start_m: 150, length_m: 150, edge_offset_m: 250}];
  assert.equal(ghostRouteSegment(segments, edges, 149).offset, 149);
  assert.equal(ghostRouteSegment(segments, edges, 150).offset, 250);
  assert.equal(ghostRouteSegment(segments, edges, 175).offset, 275);
  assert.equal(ghostRouteSegment(segments, edges, 301), null);
  assert.equal(ghostRouteSegment(segments, new Map(), 175), null);
});
