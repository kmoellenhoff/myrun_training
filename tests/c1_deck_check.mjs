import { readFileSync } from 'node:fs';
import { createPathModel, createEdgeModel, createBranchIndex, createIslandProvider, createStadiumSite, applyPlateau } from './static/3d/terrain.js';
import { createRouteTrack } from './static/3d/route.js';
import { createLiveNetwork } from './static/3d/live_network.js';
const course = JSON.parse(readFileSync(new URL('./crossing.json', import.meta.url)));
const model = createPathModel(course, {exag: 3, waterY: 0});
const data = course.network, stadium = course.scenery.stadium || {edges: []};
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
const [landId, deckId] = process.argv.slice(2);
const land=net.edges.get(landId), deck=net.edges.get(deckId), original=Array.from(deck.model.hs);
for(let off=Math.max(0,land.len-120);off<land.len;off+=10) {
 const dist=off;
 track.sync({edge_id:landId,edge_offset_m:off,route_distance_m:dist,next_junction:{node_id:land.to,chosen_edge_id:deckId}});
 live.setLive({dist,alt:10+off*.01,incline:1});
}
for(let off=0;off<Math.min(deck.len,60);off+=10) {
 const dist=land.len+off;
 track.sync({edge_id:deckId,edge_offset_m:off,route_distance_m:dist});
 live.setLive({dist,alt:25+off*.01,incline:1});
}
assert.deepEqual(Array.from(deck.model.hs),original,'fixes Deck wurde verändert');
assert.ok(Math.abs(land.model.hs[land.model.count-1]-deck.model.hs[0])<0.3,'Anschluss an Deck');
// Eine spätere erneute Passage derselben Kante darf das Bauwerk ebenfalls nicht verschieben.
const secondStart = land.len + deck.len + 2000;
for(let off=Math.max(0,land.len-60);off<land.len;off+=10) {
 const dist=secondStart+off;
 track.sync({edge_id:landId,edge_offset_m:off,route_distance_m:dist,next_junction:{node_id:land.to,chosen_edge_id:deckId}});
 live.setLive({dist,alt:18+off*.01,incline:1});
}
for(let off=0;off<Math.min(deck.len,60);off+=10) {
 const dist=secondStart+land.len+off;
 track.sync({edge_id:deckId,edge_offset_m:off,route_distance_m:dist});
 live.setLive({dist,alt:30+off*.01,incline:1});
}
assert.deepEqual(Array.from(deck.model.hs),original,'Deck bei erneuter Passage verändert');
assert.ok(Math.abs(land.model.hs[land.model.count-1]-deck.model.hs[0])<0.3,'Anschluss bei erneuter Passage');
