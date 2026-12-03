import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createLiveNetwork } from '../src/myrun_training/web/static/3d/live_network.js';
import { reverseEdgeModel } from '../src/myrun_training/web/static/3d/edge-id.js';

test('Knotenrampen erzeugen nach einer Wendung keinen Höhensprung', () => {
  function edge(id, from, to, len = 150) {
    const count = len / 2 + 1;
    const model = { id, count, length: len, xs: Float64Array.from({ length: count }, (_, i) => i * 2), ys: new Float64Array(count), hs: new Float32Array(count).fill(3), tx: new Float64Array(count).fill(1), ty: new Float64Array(count),
      at(offset, out = {}) { const f = Math.max(0, Math.min(count - 1.0001, offset / 2)), i = Math.floor(f), t = f - i; return Object.assign(out, { x: offset, y: 0, h: this.hs[i] * (1 - t) + this.hs[i + 1] * t, tx: 1, ty: 0 }); } };
    return { id, from, to, len, model, data: {} };
  }
  const coast = edge('coast', 'a', 'b', 250), road = edge('return', 'c', 'b'), next = edge('next', 'b', 'd');
  const reverse = { ...road, id: 'return~r', from: 'b', to: 'c', model: reverseEdgeModel(road.model, 'return~r'), data: { reverse_of: 'return' } };
  let segments = [];
  const net = { edges: new Map([coast, road, next, reverse].map(e => [e.id, e])), out: new Map([['b', ['return~r', 'next']], ['c', ['return']]]), data: { default_route: ['coast', 'next'] }, track: { segments: () => segments } };
  const model = { count: 1000, hs: new Float32Array(1000).fill(3), factor: 3, minY: 0.8, heightOfAlt: alt => 3 + alt * 3, fracOf: d => d };
  const live = createLiveNetwork({ net, model });
  for (let d = 0; d <= 300; d++) {
    segments = d < 280 ? [{ id: 'coast', u0: 0, u1: 250 }, { id: 'return~r', u0: 250, u1: 400 }] : [{ id: 'coast', u0: 0, u1: 250 }, { id: 'return~r', u0: 250, u1: 280 }, { id: 'return', u0: 280, u1: 310, offset: 120 }, { id: 'next', u0: 310, u1: 460 }];
    live.setLive({ dist: d, alt: d * 0.07, incline: 7 });
    if (d >= 280) for (let i = 1; i < road.model.count; i++) assert.ok(Math.abs(road.model.hs[i] - road.model.hs[i - 1]) < 3, `Höhensprung bei Distanz ${d}, Index ${i}`);
  }
});
