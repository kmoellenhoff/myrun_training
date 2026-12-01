import { strict as assert } from 'node:assert';
import { readFile } from 'node:fs/promises';
import { test } from 'node:test';
const source = await readFile(new URL('../src/myrun_training/web/static/3d/photos.js', import.meta.url), 'utf8');
const { createPhotoTriggers, createPhotoCapture } = await import('data:text/javascript;base64,' + Buffer.from(source).toString('base64'));
const course = { id: 'island', length_m: 1000, path: [[0, 0], [1000, 0]], scenery: { objects: [{type:'lighthouse', label:'Leuchtturm', x:200, y:0}, {type:'bar', label:'Bar', x:400, y:0}] } };
const snap = (state, d, t, extra = {}) => ({ load_id:'a', state, distance_m:d, elapsed_s:t, scene3d:{course_id:'island', course_progress_m:d}, ...extra });
test('Start, übersprungene Orte und Ziel in zeitlicher Reihenfolge', () => {
  const tr = createPhotoTriggers(); tr.setCourse(course);
  assert.deepEqual(tr.update(snap('ready',0,0)), []);
  assert.equal(tr.update(snap('running',0,0))[0].kind, 'start');
  const events = tr.update(snap('running',500,250));
  assert.deepEqual(events.map(x => x.label), ['Leuchtturm', 'Bar']);
  assert.deepEqual(events.map(x => x.elapsed_s), [100, 200]);
  assert.equal(tr.update(snap('finishing',500,250,{outcome:'finished'}))[0].kind, 'finish');
  assert.deepEqual(tr.update(snap('finished',500,250,{outcome:'finished'})), []);
});
test('später Einstieg und Abbruch erzeugen keinen Start oder Ziel', () => {
  const tr = createPhotoTriggers(); tr.setCourse(course);
  assert.deepEqual(tr.update(snap('running',300,100)), []);
  assert.deepEqual(tr.update(snap('finishing',300,100,{outcome:'aborted'})), []);
});
test('Startfoto verhindert keinen nahen ersten Ort, der Abstand gilt zwischen Orten', () => {
  const nearbyCourse = { ...course, scenery: { objects: [
    {type:'bar',label:'Bar',x:45,y:0}, {type:'brewery',label:'Brauerei',x:80,y:0},
  ] }, network:{nodes:[{name:'Hafen',x:45,y:0}]} };
  const tr = createPhotoTriggers(); tr.setCourse(nearbyCourse);
  tr.update(snap('ready',0,0));
  assert.equal(tr.update(snap('running',0,0))[0].kind, 'start');
  assert.deepEqual(tr.update(snap('running',45,30)).map(e => e.label), ['Bar']);
  assert.deepEqual(tr.update(snap('running',80,50)), []);
});
test('Reservierung und Abstand bleiben bei Inselwechsel erhalten', () => {
  const tr = createPhotoTriggers({limit:4, minIntervalS:60}); tr.setCourse(course);
  tr.update(snap('ready',0,0)); tr.update(snap('running',0,0));
  assert.equal(tr.update(snap('running',500,250)).length, 1);
  tr.setCourse({...course,id:'other'});
  assert.equal(tr.update(snap('finishing',500,250,{outcome:'finished'}))[0].kind, 'finish');
});
test('Aufnahme delegiert an die Ansicht', async () => {
  const blob = new Blob(['jpeg']); const s = {};
  const capture = createPhotoCapture({capturePhoto: async (kind, snapshot) => { assert.equal(kind,'overview'); assert.equal(snapshot,s); return blob; }});
  assert.equal(await capture.capture('overview',s),blob);
});
test('historischer Abschluss und unbelegte Netzsprünge erzeugen keine Fotos', () => {
  const tr = createPhotoTriggers();
  const net = { ...course, network: { edges: [
    {id:'a', length_m:100, path:[[0,0],[100,0]]},
    {id:'b', length_m:100, path:[[900,0],[1000,0]]},
  ] } };
  tr.setCourse(net);
  assert.deepEqual(tr.update(snap('finished',0,0,{outcome:'finished'})), []);
  tr.update({...snap('running',100,100), scene3d:{course_id:'island',edge_id:'a',edge_offset_m:100}});
  assert.deepEqual(tr.update({...snap('running',200,200), scene3d:{course_id:'island',edge_id:'b',edge_offset_m:0}}), []);
});
test('Kurvige Pfade werten die Strecke und keine Luftlinie aus', () => {
  const curved = {id:'island', length_m:300, path:[[0,0],[0,100],[100,100],[100,0]], scenery:{objects:[
    {type:'bar',label:'Bar',x:50,y:0}, {type:'lighthouse',label:'Leuchtturm',x:50,y:100},
  ]}};
  const tr = createPhotoTriggers({minIntervalS:0}); tr.setCourse(curved);
  tr.update(snap('running',0,0));
  assert.deepEqual(tr.update(snap('running',300,300)).map(e => e.label), ['Leuchtturm']);
});
test('Brückenkopf, Fähranleger, Brauerei, Stadion und benannte Knoten lösen bei Passage aus', () => {
  const sights = { ...course, scenery: { objects: [
    {type:'bridge_head', label:'Atollbrücke', x:100, y:0},
    {type:'ferry_dock', label:'Fähranleger', x:200, y:0},
    {type:'brewery', label:'Brauerei', x:300, y:0},
  ], stadium:{name:'Stadion', x:400, y:0} }, network:{nodes:[{name:'Hafen', x:500, y:0}]} };
  const tr = createPhotoTriggers({minIntervalS:0}); tr.setCourse(sights);
  tr.update(snap('running',0,0));
  const events = tr.update(snap('running',600,300));
  assert.deepEqual(events.map(e => e.label), ['Atollbrücke','Fähranleger','Brauerei','Stadion','Hafen']);
  assert.deepEqual(events.map(e => e.elapsed_s), [50,100,150,200,250]);
});
