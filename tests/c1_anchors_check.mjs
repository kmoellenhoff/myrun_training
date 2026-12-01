import assert from 'node:assert/strict';
import { createGroundAnchors } from './static/3d/ground_anchors.js';
let ground = 3, shadow = 0, flush = 0;
const anchors = createGroundAnchors({cell: 20, reach: 5, invalidateShadows: () => shadow++});
const near = {y:3, n:0}, far = {y:3,n:0}, untouched = {y:3,n:0};
function add(obj,x,z) { anchors.add({x,z,apply: () => {obj.n++; const change=obj.y!==ground; obj.y=ground; return change;},flush:()=>flush++}); }
add(near,0,0); add(far,1000,0); add(untouched,1000,100);
ground=12;
anchors.update([{x1:-1,z1:0,x2:1001,z2:0}],{x:0,z:0},100);
assert.equal(near.y,12); assert.equal(far.y,3); assert.equal(untouched.y,3);
anchors.step({x:1000,z:0},100);
assert.equal(far.y,12); assert.equal(untouched.y,3);
assert.ok(shadow>0); assert.ok(flush>0);
let n=far.n; anchors.step({x:1000,z:0},100); assert.equal(far.n,n);
ground=7;
anchors.update([], {x:1000,z:0},100,[{x:1000,z:0,radius:5}]);
assert.equal(far.y,7); assert.equal(untouched.y,3);
console.log('anchor ok');
