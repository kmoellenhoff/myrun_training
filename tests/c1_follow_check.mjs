import { readFileSync } from 'node:fs';
import { createPathModel, createEdgeModel, createBranchIndex, createIslandProvider, createStadiumSite, applyPlateau } from './static/3d/terrain.js';
import { createRouteTrack } from './static/3d/route.js';
import { createLiveNetwork } from './static/3d/live_network.js';
const course = JSON.parse(readFileSync(new URL('./klaus_follow.json', import.meta.url)));
const model = createPathModel(course, {exag: 3, waterY: 0});
const data = course.network, stadium = course.scenery.stadium;
const edges = new Map(), out = new Map(), defAt = new Map(), nodeDef = new Map();
const ids = new Set(data.default_route), flat = new Set(stadium.edges);
for (const n of data.nodes) { out.set(n.id, []); if (n.default_edge) nodeDef.set(n.id, n.default_edge); }
for (const e of data.edges) {
  const m = createEdgeModel(e, model);
  edges.set(e.id, {id:e.id,from:e.from,to:e.to,len:e.length_m,model:m,data:e,flat:flat.has(e.id)});
  out.get(e.from).push(e.id);
  if (ids.has(e.id) && !defAt.has(e.from)) defAt.set(e.from,e.id);
}
const net = {edges,out,data, defaultOut: node => defAt.get(node)||nodeDef.get(node)||(out.get(node)||[])[0]||null,
  prevEdge: id => {const node=edges.get(id).from, c=data.edges.filter(e=>e.to===node).map(e=>e.id); return c.find(x=>ids.has(x))||c[0]||null;}};
const track = createRouteTrack(net);
const live = createLiveNetwork({net,model,stadiumData:stadium});
export {course,model,net,track,live,createBranchIndex,createIslandProvider,createStadiumSite,applyPlateau};
import assert from 'node:assert/strict';
const routeIds=['kueste_1','stadion_zufahrt','stadion_runde','stadion_runde','stadion_zurueck','kueste_2'];
let start=0, plateau;
for(let idx=0;idx<routeIds.length;idx++) {
 const id=routeIds[idx], e=net.edges.get(id), next=routeIds[idx+1];
 for(let off=0;off<e.len;off+=25) {
   const dist=start+off;
   track.sync({edge_id:id,edge_offset_m:off,route_distance_m:dist,next_junction:{node_id:e.to,chosen_edge_id:next}});
   live.setLive({dist,alt:dist*.025,incline:2.5});
   if (id==='stadion_runde' && idx===2 && off===150) live.clearDirty();
   if (id==='stadion_runde' && idx===2 && off===175) assert.equal(live.dirty.size, 0, 'unveränderte Stadionrunde erneut dirty');
   if (id==='stadion_runde') {
     plateau ??= live.stadiumLevel;
     assert.ok(Math.abs(live.stadiumLevel-plateau)<0.001);
     assert.ok(Math.max(...e.model.hs)-Math.min(...e.model.hs)<0.001);
   }
 }
 if(idx){const a=net.edges.get(routeIds[idx-1]).model;assert.ok(Math.abs(a.hs[a.count-1]-e.model.hs[0])<0.3,`${routeIds[idx-1]} → ${id}`);}
 start+=e.len;
}
assert.ok(plateau>model.baseY+1);
assert.ok(live.dirty.size>0);
let before;
const liveDown=createLiveNetwork({net,model,stadiumData:stadium});      // neuer Lauf: Höhenausgleich und Versatz beginnen von vorn
{ const e=net.edges.get('kueste_2'), dist=start-e.len; track.sync({edge_id:e.id,edge_offset_m:0,route_distance_m:dist}); liveDown.setLive({dist,alt:dist*.025,incline:-2.5}); }      // Wiederholung der letzten Kante: Bezug des Höhenausgleichs neu setzen
for(let off=25;off<150;off+=25){
  const e=net.edges.get('kueste_2'), dist=start-e.len+off;
  track.sync({edge_id:e.id,edge_offset_m:off,route_distance_m:dist});
  liveDown.setLive({dist,alt:(start-e.len)*.025-off*.025,incline:-2.5});      // alt setzt den Anstieg stetig fort (kein Sprung: Höhenausgleich nimmt die Höhenänderung mit)
  if (off === 25) before = net.edges.get('kueste_2').model.at(off).h;
}
const after=net.edges.get('kueste_2').model.at(140).h;
assert.ok(after < before, `fallende Höhe ${before} → ${after}`);

// Derselbe Geländeanbieter und Plateau-Hook wie im Szenenaufbau.
const branches = [...net.edges.values()].filter(e => !ids.has(e.id) && !e.data.ferry && !e.data.deck && e.id !== stadium.loop_edge).map(e => e.model);
const branchIndex = createBranchIndex(branches);
const provider = createIslandProvider(model, course, branchIndex, 1);
const site = createStadiumSite(stadium), sample = {};
const pathAt = (x,z) => {
  const a=model.nearest(x,-z,sample), b=branchIndex.nearestSegment(x,-z);
  return b && (!a || b.d<a.d) ? {d:b.d,h:b.h} : a ? {d:a.d,h:a.ph} : null;
};
applyPlateau(provider, site, () => live.stadiumLevel, pathAt);
let g={}; provider.eval(site.cx,site.cz,g);
assert.ok(Math.abs(g.h - (plateau-0.1)) < 0.3, `Plateau-Boden ${g.h} vs ${plateau}`);
const ramp=net.edges.get('stadion_zufahrt').model;
let found=false;
for(let i=0;i<ramp.count;i++) {
  if(site.dist(ramp.xs[i],-ramp.ys[i])<site.outer && Math.abs(ramp.hs[i]-plateau)>0.5) {
    provider.eval(ramp.xs[i],-ramp.ys[i],g);
    assert.ok(Math.abs(g.h-(ramp.hs[i]-0.1))<0.3, `Rampengrund ${g.h} vs ${ramp.hs[i]}`);
    if (i + 1 < ramp.count) {
      const x=(ramp.xs[i]+ramp.xs[i+1])/2, z=-(ramp.ys[i]+ramp.ys[i+1])/2;
      const h=(ramp.hs[i]+ramp.hs[i+1])/2;
      provider.eval(x,z,g);
      assert.ok(Math.abs(g.h-(h-0.1))<0.3, `Rampengrund zwischen Stützpunkten ${g.h} vs ${h}`);
    }
    found=true; break;
  }
}
assert.ok(found,'Rampe im Übergang der Stadionfläche nicht gefunden');
// Der vollständige Szenenimport muss mit den neuen Modulen auflösbar bleiben.
assert.equal(typeof (await import('./static/3d/scenery.js')).buildCourse, 'function');

// Startsnapshot noch ohne Steigung: Die Vorschau darf das Stadion nicht bei y=3 einfrieren.
// Danach 7 % bis zur Zufahrt; ihr gesamtes Profil bleibt zwischen Küste und Plateau.
const model7 = createPathModel(course, {exag: 3, waterY: 0});
const edges7 = new Map([...edges].map(([id,e]) => [id, {...e, model:createEdgeModel(e.data, model7)}]));
const net7 = {...net, edges:edges7};
const track7 = createRouteTrack(net7), live7 = createLiveNetwork({net:net7, model:model7, stadiumData:stadium});
const coast7 = edges7.get('kueste_1'), access7 = edges7.get('stadion_zufahrt'), lap7 = edges7.get('stadion_runde');
for (let d=0; d<coast7.len; d+=5) {
  track7.sync({edge_id:coast7.id,edge_offset_m:d,route_distance_m:d,next_junction:{node_id:coast7.to,chosen_edge_id:access7.id}});
  live7.setLive({dist:d,alt:d*0.07,incline:d ? 7 : 0});
}
let lock7;
for(let off=0;off<access7.len;off+=5) {
  const d=coast7.len+off;
  track7.sync({edge_id:access7.id,edge_offset_m:off,route_distance_m:d,next_junction:{node_id:access7.to,chosen_edge_id:lap7.id}});
  live7.setLive({dist:d,alt:d*0.07,incline:7});
  lock7 ??= live7.stadiumLevel;
  assert.ok(Math.abs(live7.stadiumLevel-lock7)<0.001, 'Eintrittshöhe nach Eintritt verändert');
  const h=access7.model.hs, lo=Math.min(h[0],lock7)-0.001, hi=Math.max(h[0],lock7)+0.001;
  for(let i=0;i<h.length;i++) {
    assert.ok(h[i]>=lo && h[i]<=hi, `Zufahrt über-/unterschießt: ${h[i]} außerhalb ${lo}..${hi}`);
    if(i) assert.ok((h[i]-h[i-1])*(lock7-h[0])>=-0.001, 'Zufahrt fällt unerwartet zurück');
  }
}
assert.ok(lock7>model7.baseY+10, `Prognose zu früh fixiert: ${lock7}`);
assert.ok(Math.abs(access7.model.hs.at(-1)-lock7)<0.01);
for(let off=0;off<lap7.len;off+=25) {
  const d=coast7.len+access7.len+off;
  track7.sync({edge_id:lap7.id,edge_offset_m:off,route_distance_m:d,next_junction:{node_id:lap7.to,chosen_edge_id:lap7.id}});
  live7.setLive({dist:d,alt:d*0.07,incline:7});
  assert.ok(Math.abs(live7.stadiumLevel-lock7)<0.001, 'Rundenniveau driftet');
}
