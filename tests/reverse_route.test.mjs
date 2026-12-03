import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createRouteTrack } from '../src/myrun_training/web/static/3d/route.js';
import { reverseEdgeModel } from '../src/myrun_training/web/static/3d/edge-id.js';

test('Gegenkante teilt Höhen und spiegelt Lage und Richtung', () => {
  const base = { length: 10, count: 2, xs: [0, 10], ys: [0, 0], hs: [2, 4], tx: [1, 1], ty: [0, 0], at(d, o) { return Object.assign(o, {x: d, y: 0, h: 2 + d / 5, tx: 1, ty: 0}); } };
  const r = reverseEdgeModel(base, 'a~r');
  assert.equal(r.xs[0], 10); assert.equal(r.tx[0], -1);
  r.hs[0] = 7; assert.equal(base.hs[1], 7);
  assert.equal(r.at(3).x, 7); assert.equal(r.at(3).tx, -1);
});

test('Wenden erhält den bisherigen Verlauf und den Versatz', () => {
  const model = { at(d, o) { return Object.assign(o, {x: d, y: 0, h: 0, tx: 1, ty: 0}); } };
  const edges = new Map([['a', {id:'a', from:'x', to:'y', len:100, model, data:{}}], ['a~r', {id:'a~r', from:'y', to:'x', len:100, model, data:{reverse_of:'a'}}]]);
  const track = createRouteTrack({edges, out:new Map([['x',['a']],['y',['a~r']]]), defaultOut:()=>null, prevEdge:()=>null});
  assert.ok(track.sync({edge_id:'a~r', edge_offset_m:60, route_distance_m:40, route_segments:[{edge_id:'a',start_m:0,length_m:40},{edge_id:'a~r',start_m:40,length_m:40,edge_offset_m:60}]}));
  assert.deepEqual(track.edgeAt(20), {edge_id:'a',offset:20});
  assert.deepEqual(track.edgeAt(45), {edge_id:'a~r',offset:65});
});

test('Rückwärtsvorschau folgt der umgekehrten Standardroute', () => {
  const path = [[0,0],[10,0]], model = { at(d, o) { return Object.assign(o, {x:d,y:0,h:0,tx:1,ty:0}); } };
  const mk = (id, from, to, reverse_of) => ({id,from,to,len:10,model,data:{id,path,reverse_of}});
  const edges = new Map([['a~r',mk('a~r','y','x','a')], ['b~r',mk('b~r','x','z','b')], ['c',mk('c','x','q')]]);
  const track = createRouteTrack({edges, data:{default_route:['b','a']}, out:new Map([['x',['c','b~r']]]), defaultOut:()=> 'c', prevEdge:()=>null});
  track.sync({edge_id:'a~r',edge_offset_m:0,route_distance_m:0});
  assert.equal(track.edgeAt(10).edge_id, 'b~r');
});
