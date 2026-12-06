// C6: Korridor-Logik (Gelände folgt dem Weg) mit den echten JavaScript-Modulen prüfen.
import assert from 'node:assert/strict';
import { createLiveCorridor, applyLiveCorridor, liveTerrainEnabled, corridorSpan, CORRIDOR, shoreFactor, stadiumDistance } from './static/3d/live_terrain.js';
import { createPathModel, createEdgeModel } from './static/3d/terrain.js';
import { readFileSync } from 'node:fs';

const road = (y0, hs, x1 = 300, step = 3) => {      // gerader Weg entlang x bei y = y0
  const n = Math.round(x1 / step) + 1, xs = new Float64Array(n), ys = new Float64Array(n).fill(y0), h = new Float32Array(n).fill(hs);
  for (let i = 0; i < n; i++) xs[i] = i * step;
  return { count: n, xs, ys, hs: h };
};
const flat = (h) => ({ eval(x, z, o) { o.h = h; o.ph = h; o.l = 1; o.cape = 0; }, sea: -6.5 });
const at = (p, x, y) => { const o = {}; p.eval(x, -y, o); return o; };

// 1) Kern = Betthöhe, weicher Übergang, außerhalb exakt unverändert
{
  const r = road(0, 20), p = applyLiveCorridor(flat(5), createLiveCorridor([r], { waterY: -50 }));
  assert.ok(Math.abs(at(p, 150, 0).h - (20 - CORRIDOR.bed)) < 1e-9, 'Kern liegt auf Wegbett');
  assert.ok(Math.abs(at(p, 150, CORRIDOR.core - 0.1).h - (20 - CORRIDOR.bed)) < 0.01);
  const span = corridorSpan(15 - 0.15 + 0.15 - 0, CORRIDOR);
  assert.equal(at(p, 150, CORRIDOR.core + CORRIDOR.maxSpan + 1).h, 5, 'außerhalb unverändert');
  assert.equal(at(p, 150, 500).h, 5);
  let prev = at(p, 150, 0).h, maxStep = 0, maxSlope = 0;
  for (let d = 0.25; d <= 140; d += 0.25) {
    const h = at(p, 150, d).h; assert.ok(h <= prev + 1e-9, 'monoton fallend'); maxStep = Math.max(maxStep, prev - h); prev = h;
    maxSlope = Math.max(maxSlope, (prev - h) / 0.25);
  }
  assert.ok(maxStep < 0.6, `keine Stufe: ${maxStep}`);
  assert.equal(prev, 5);
  assert.ok(span >= CORRIDOR.minSpan);
  // Böschung ist umso flacher, je größer der Höhenunterschied (Breite wächst)
  const wide = applyLiveCorridor(flat(5), createLiveCorridor([road(0, 45)], { waterY: -50 }));
  const half = (q) => { let d = 0; while (d < 200 && at(q, 150, d).h > (5 + (q === wide ? 45 : 20 )) / 2 + 0 * 1) d += 0.5; return d; };
  assert.ok(half(wide) > half(p), 'größerer Höhenunterschied → breiterer Übergang');
}

// 2) Weg tiefer als Gelände (Graben-Gegenprobe): Gelände wird abgesenkt, nie unter das Bett
{
  const p = applyLiveCorridor(flat(12), createLiveCorridor([road(0, 6)], { waterY: -50 }));
  for (let d = 0; d < 100; d += 1) { const h = at(p, 150, d).h; assert.ok(h >= 6 - CORRIDOR.bed - 1e-9 && h <= 12 + 1e-9); }
}

// 3) Zwei Wege mit verschiedener Höhe: kein Riss auf der Mittellinie, nahe am Weg bestimmt dieser die Höhe
{
  const p = applyLiveCorridor(flat(5), createLiveCorridor([road(0, 30), road(40, 8)], { waterY: -50 }));
  let jump = 0, prev = at(p, 150, -10).h;
  for (let y = -9.75; y <= 50; y += 0.25) { const h = at(p, 150, y).h; jump = Math.max(jump, Math.abs(h - prev)); prev = h; }
  assert.ok(jump < 1.2, `kein Sprung zwischen Wegen: ${jump}`);
  assert.ok(Math.abs(at(p, 150, 0).h - (30 - CORRIDOR.bed)) < 0.2);
  assert.ok(Math.abs(at(p, 150, 40).h - (8 - CORRIDOR.bed)) < 0.2);
}

// 4) Wasser: unter Wasser nichts anheben (außer dicht am Weg), Strand nur gedämpft, Meeresspiegel bleibt
{
  const waterY = 0, sea = { eval(x, z, o) { o.h = -3 + Math.max(0, 3 + (-z) * 0.0) * 0; o.ph = 0; o.l = 1; o.cape = 0; }, sea: -6.5 };
  const under = applyLiveCorridor(sea, createLiveCorridor([road(0, 2.5)], { waterY }));      // kleine Anhebung (< shoreFreeLift): Ufer dämpft
  assert.equal(at(under, 150, 12).h, -3, 'Meeresboden bleibt (außerhalb Stützstreifen)');
  assert.equal(at(under, 150, 40).h, -3);
  const beach = applyLiveCorridor({ eval(x, z, o) { o.h = 0.3; o.ph = 0.3; o.l = 1; o.cape = 0; }, sea: -6.5 }, createLiveCorridor([road(0, 8)], { waterY }));
  const near = at(beach, 150, 3).h, farShore = at(beach, 150, 25).h;
  assert.ok(near > 7, 'Weg ist gestützt');
  assert.ok(farShore < 0.3 + 0.35 * 8, 'Strand wird gedämpft angehoben');
  // Höhenausgleich: bei großer Anhebung (≥ shoreFreeLift) dämpft das Ufer nicht mehr – der Hang läuft wie an Land bis ins Wasser aus
  assert.equal(shoreFactor(-1, 60, 0, 50), 1, 'große Anhebung: kein Ufer-Dämpfen');
  const big = applyLiveCorridor({ eval(x, z, o) { o.h = 0.3; o.ph = 0.3; o.l = 1; o.cape = 0; }, sea: -6.5 }, createLiveCorridor([road(0, 72)], { waterY }));
  let steep = 0, pv = at(big, 150, 0).h;
  for (let d = 2; d <= 240; d += 2) { const h = at(big, 150, d).h; steep = Math.max(steep, Math.atan((pv - h) / 2) * 180 / Math.PI); pv = h; }
  assert.ok(steep < 30, `Hang am Strand ohne Steilwand: ${steep.toFixed(1)}°`);
  assert.ok(shoreFactor(-1, 5, 0, 50) < 1e-9, 'unter Wasser kein Anheben');
  assert.equal(shoreFactor(3, -5, 0, 50), 1, 'Absenken ist nicht gedämpft');
}

// 5) Kulisse unverändert: kein Korridor, Anbieter bleibt dasselbe Objekt mit derselben Funktion
{
  const prov = flat(7), ev = prov.eval;
  assert.equal(applyLiveCorridor(prov, null), prov);
  assert.equal(prov.eval, ev);
  const course = JSON.parse(readFileSync(new URL('./klaus_follow.json', import.meta.url)));
  const scenery = JSON.parse(readFileSync(new URL('./klaus_scenery.json', import.meta.url)));
  const follow = createPathModel(course, { exag: 3, waterY: 0 }), kulisse = createPathModel(scenery, { exag: 3, waterY: 0 });
  assert.equal(follow.follow, true); assert.equal(kulisse.follow, false);
  assert.equal(liveTerrainEnabled(kulisse, { hasNetwork: true }), false, 'Kulisse: kein Korridor');
  assert.equal(liveTerrainEnabled(follow, { hasNetwork: true }), true);
  assert.equal(liveTerrainEnabled(follow, { hasNetwork: false }), false);
  assert.equal(liveTerrainEnabled(follow, { hasNetwork: true, mapView: 110 }), false, 'Inselkarte: kein Korridor');
}

// 6) Echte Kanten: Weg am Hang (Kantenmodell mit live angehobener Höhe) liegt auf dem Gelände, Plateau-Abstand rechnet
{
  const course = JSON.parse(readFileSync(new URL('./klaus_follow.json', import.meta.url)));
  const model = createPathModel(course, { exag: 3, waterY: 0 });
  const e = course.network.edges.find((x) => x.id === 'dorf_a'), m = createEdgeModel(e, model);
  for (let i = 0; i < m.count; i++) m.hs[i] = model.baseY + i * 0.15;      // angehoben (Steigung)
  const p = applyLiveCorridor(flat(model.baseY + 1), createLiveCorridor([m], { waterY: 0 }));
  for (let i = 0; i < m.count; i += 20) assert.ok(Math.abs(at(p, m.xs[i], m.ys[i]).h - (m.hs[i] - CORRIDOR.bed)) < 0.05);
  const st = course.scenery.stadium;
  assert.ok(stadiumDistance(st, st.x, -st.y) < 1e-9);
}
console.log('c6 ok');
