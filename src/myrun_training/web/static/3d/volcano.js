// H16b: Vulkaninsel – Gelände (Kegel mit Krater, dunkler Basalt und Asche, Lavafeld mit glühenden Rissen) und lebendige
// Kulisse (Lavaströme, Lavasee, Glutlicht, Rauchsäule, Funken, Aschenflocken, Glutflecken).
// createVolcanoProvider(model, course, branches, th) → Höhenfunktion wie `createIslandProvider` (terrain.js)
// createVolcanoFeatures({ root, course, ground, model, quality, th }) → { update(dt, t, focus), dispose(), lakeY }
// Reine Anzeige (kein Netz). Koordinaten: Kurs (x Ost, y Nord) → Welt (x, Höhe, z = −y).
import { THREE } from './engine.js';
import { fbm, clamp, smooth, mix, rng } from './noise.js';
import { SEA_DEPTH } from './terrain.js';
import { coneReal, createPointIndex, lavaPolylines } from './volcano_math.js';

export const FOLLOW_SCALE = 0.25;     // bei „Weg folgt Band“ ist der Kegel flacher (die Wege folgen live der Bandsteigung)
const TAU = Math.PI * 2;

// ------------------------------------------------------------------ Gelände
export function createVolcanoProvider(model, course, branches, th) {
  const vol = course.scenery.volcano, P = {}, waterY = model.waterY, SEA = waterY - SEA_DEPTH;
  for (const [k, hex] of Object.entries(th.terrain)) P[k] = new THREE.Color(hex);
  const tmp = new THREE.Color();
  const k = model.follow ? FOLLOW_SCALE : 1;
  const disp = (real) => model.baseY + (real - model.pmin) * model.factor * k;      // reale Höhe (m) → dargestellte Höhe
  const rimAbove = disp(vol.rim_h) - waterY;
  const lavaIndex = createPointIndex(lavaPolylines(course), 40), lavaHalf = vol.lava_half_width_m || 60;
  const pads = (vol.pads || []).map((p) => ({ ...p, level: disp(p.h_m) }));
  const N = {};
  const provider = {
    waterY, sea: SEA, volcano: vol, disp,
    eval(x, z, o) {
      const cx = x, cy = -z, n = model.nearest(cx, cy, N);
      let h, l = -999, ph = waterY;
      if (!n) h = SEA;
      else {
        l = n.l; ph = n.ph;
        if (l < 0) {           // seewärts: Strand wie auf Klaus Island
          const tt = Math.max(0, -l - 2.2), kk = Math.min(0.9, 0.19 + 0.02 * Math.max(ph - waterY - 4, 0));
          h = ph - 0.15 - tt * kk + (fbm(x * 0.1, z * 0.1) - 0.5) * 0.6 * smooth(0, 10, tt);
        } else {
          const t = Math.max(0, l - 4), dx = cx - vol.cx, dy = cy - vol.cy, r = Math.hypot(dx, dy), th_ = Math.atan2(dy, dx);
          let hc = disp(coneReal(vol, r, th_));
          hc += (ph - model.baseY) * (1 - smooth(0, 220, l));                   // Küstenhöhe des Weges klingt landeinwärts ab
          const slopeAmp = clamp((hc - waterY - 3) / 70, 0, 1), flat = smooth(vol.lake_r || 70, (vol.lake_r || 70) + 30, r);
          const rough = ((fbm(x * 0.045, z * 0.045) - 0.5) * (1.4 + 5.5 * slopeAmp)
            + (fbm(th_ * 11 + 3, r * 0.012) - 0.5) * 9 * slopeAmp) * smooth(0, 25, t) * flat;       // Rauheit und Rinnen am Hang
          h = mix(ph - 0.15, hc + rough, smooth(0, 26, t));
        }
        if (branches && l > 0) {          // Wege: das Gelände schmiegt sich an die Wegehöhe, seitlich weicher Übergang
          const b = branches.nearest(cx, cy), bw = 46;
          if (b && b.d < bw) h = mix(h, b.h - 0.15, 1 - smooth(5, bw, b.d));
        }
        for (const p of pads) { const d = Math.hypot(cx - p.x, cy - p.y); if (d < p.r + p.blend) h = mix(p.level, h, smooth(p.r, p.r + p.blend, d)); }
        h = Math.max(h, SEA);
      }
      o.h = h; o.l = l; o.ph = ph; o.cape = 0;
    },
    color(o, x, z, out) {
      const cyv = o.h - waterY, l = o.l;
      if (cyv < 0) {
        out.copy(P.deepA).lerp(P.deepB, Math.pow(clamp(-cyv / 3.4, 0, 1), 0.75));
        if (cyv > -0.45) out.lerp(P.foam, 0.6);
        return;
      }
      if (cyv < 0.5) { out.copy(P.wet); return; }
      if (l < 0 && l > -999) { out.copy(P.sand); return; }
      if ((l >= 0 && l < 3.6) || cyv < 1.0) { out.copy(P.sand2); return; }
      const cx = x, cy = -z, dx = cx - vol.cx, dy = cy - vol.cy, r = Math.hypot(dx, dy);
      const altN = clamp(cyv / rimAbove, 0, 1.2), n1 = fbm(x * 0.05, z * 0.05), n2 = fbm(x * 0.13 + 5, z * 0.13);
      out.copy(P.scrubA).lerp(P.scrubB, n1);
      if (n2 > 0.64) out.lerp(P.scrubC, 0.5 * smooth(0.64, 0.8, n2));
      out.lerp(tmp.copy(P.ashA).lerp(P.ashB, n2), smooth(0.07, 0.34, altN + (n1 - 0.5) * 0.22));
      out.lerp(P.basalt, 0.85 * smooth(0.42, 0.8, altN + (n2 - 0.5) * 0.28));
      if (n2 > 0.62 && altN > 0.18) out.lerp(P.scoria, 0.4 * smooth(0.62, 0.8, n2));
      if (r < vol.rim_r * 1.3 && fbm(x * 0.21, z * 0.21 + 9) > 0.72) out.lerp(P.sulfur, 0.5);
      if (r < vol.rim_r) out.lerp(P.rimGlow, 0.6 * (1 - r / vol.rim_r));
      if (r < (vol.lake_r || 70) + 70) out.lerp(P.crack, 0.95 * (1 - smooth((vol.lake_r || 70) * 0.8, (vol.lake_r || 70) + 70, r)));
      if (!lavaIndex.empty) {         // Lavafeld: Obsidian mit glühenden Rissen
        const dl = lavaIndex.distance(cx, cy, lavaHalf);
        if (dl < lavaHalf) {
          const w = 1 - smooth(lavaHalf * 0.5, lavaHalf, dl), v = Math.abs(fbm(x * 0.085 + 3, z * 0.085) - 0.5);
          out.lerp(P.obsidian, 0.92 * w);
          if (v < 0.034) out.lerp(P.crack, w * (1 - v / 0.034) * 0.95);
        }
      }
    },
  };
  return provider;
}

// ------------------------------------------------------------------ Lava, Rauch, Funken
function lavaTexture() {
  const c = document.createElement('canvas'); c.width = c.height = 256;
  const g = c.getContext('2d'), r = rng(77);
  g.fillStyle = '#c93a08'; g.fillRect(0, 0, 256, 256);
  for (let i = 0; i < 120; i++) {
    const x = r() * 256, y = r() * 256, rad = 8 + r() * 26;
    const grad = g.createRadialGradient(x, y, 0, x, y, rad);
    grad.addColorStop(0, r() < 0.5 ? '#ffd050' : '#ff8a1c'); grad.addColorStop(1, 'rgba(255,100,10,0)');
    g.fillStyle = grad; g.beginPath(); g.arc(x, y, rad, 0, TAU); g.fill();
  }
  g.strokeStyle = 'rgba(40,10,6,.8)'; g.lineWidth = 3;
  for (let i = 0; i < 38; i++) {         // dunkle Krustenränder
    g.beginPath(); let x = r() * 256, y = r() * 256; g.moveTo(x, y);
    for (let s = 0; s < 4; s++) { x += (r() - 0.5) * 60; y += (r() - 0.5) * 60; g.lineTo(x, y); }
    g.stroke();
  }
  const t = new THREE.CanvasTexture(c);
  t.wrapS = t.wrapT = THREE.RepeatWrapping; t.colorSpace = THREE.SRGBColorSpace;
  return t;
}

export function createVolcanoFeatures({ root, course, ground, model, quality, th }) {
  const vol = course.scenery.volcano, low = quality === 'niedrig', k = model.follow ? FOLLOW_SCALE : 1, sc = model.factor * k;
  const rand = rng(((course.scenery.seed | 0) || 1) + 16);
  const group = new THREE.Group(); root.add(group);
  const disposables = [];
  const keep = (o) => { disposables.push(o); return o; };
  const cxw = vol.cx, czw = -vol.cy;
  const floorY = ground(cxw, czw), lakeY = floorY + 0.4;

  // ---- Lavasee im Krater (Textur wandert langsam)
  const lakeTex = keep(lavaTexture());
  lakeTex.repeat.set(2.2, 2.2);
  const lakeMat = keep(new THREE.MeshBasicMaterial({ map: lakeTex, color: new THREE.Color(3.4, 3.4, 3.4), polygonOffset: true, polygonOffsetFactor: -3, polygonOffsetUnits: -3 }));
  const lake = new THREE.Mesh(keep(new THREE.CircleGeometry(vol.lake_r, low ? 20 : 36).rotateX(-Math.PI / 2)), lakeMat);
  lake.position.set(cxw, lakeY, czw); group.add(lake);

  // ---- Lavaströme: Bänder auf dem Gelände (dunkle Kruste außen, glühende Mitte)
  const flowMat = keep(new THREE.MeshBasicMaterial({ vertexColors: true, color: new THREE.Color(3.2, 3.2, 3.2), side: THREE.DoubleSide, polygonOffset: true, polygonOffsetFactor: -4, polygonOffsetUnits: -4 }));
  const cEdge = new THREE.Color(0x7a1c0a), cMid = new THREE.Color(0xffb23a), cHot = new THREE.Color(0xfff0a0), cc = new THREE.Color();
  for (const flow of vol.flows || []) {
    const pts = low ? flow.pts.filter((_, i) => i % 2 === 0 || i === flow.pts.length - 1) : flow.pts, n = pts.length;
    if (n < 2) continue;
    const pos = new Float32Array(n * 9), col = new Float32Array(n * 9), idx = [];
    for (let i = 0; i < n; i++) {
      const [x, y, w] = pts[i], a = pts[Math.max(0, i - 1)], b = pts[Math.min(n - 1, i + 1)];
      let tx = b[0] - a[0], ty = b[1] - a[1]; const d = Math.hypot(tx, ty) || 1; tx /= d; ty /= d;
      const cool = i / (n - 1), half = w * 0.9;      // Ströme deutlich breiter als der Weg (Sichtbarkeit aus der Ferne)
      [[-1, cEdge], [0, null], [1, cEdge]].forEach(([s, c], q) => {
        const px = x - ty * half * s, py = y + tx * half * s, wz = -py, o = (i * 3 + q) * 3;
        pos[o] = px; pos[o + 1] = ground(px, wz) + 0.28; pos[o + 2] = wz;
        if (c) cc.copy(c); else cc.copy(cMid).lerp(cHot, 0.55 * (1 - cool));
        const f = 1 - 0.35 * cool; col[o] = cc.r * f; col[o + 1] = cc.g * f; col[o + 2] = cc.b * f;
      });
      if (i > 0) for (let q = 0; q < 2; q++) { const A = (i - 1) * 3 + q, B = i * 3 + q; idx.push(A, B, A + 1, A + 1, B, B + 1); }
    }
    const g = keep(new THREE.BufferGeometry());
    g.setAttribute('position', new THREE.BufferAttribute(pos, 3)); g.setAttribute('color', new THREE.BufferAttribute(col, 3)); g.setIndex(idx);
    group.add(new THREE.Mesh(g, flowMat));
  }

  // ---- Glutflecken im Lavafeld (flach, leuchtend, pulsierend)
  const spots = [];
  const polys = lavaPolylines(course);
  const pool = polys.flat();
  const nSpots = low ? 40 : 110;
  if (pool.length) for (let i = 0; i < nSpots; i++) {
    const [px, py] = pool[Math.floor(rand() * pool.length)], a = rand() * TAU, d = 3 + rand() * 42;
    spots.push([px + Math.cos(a) * d, py + Math.sin(a) * d, 0.5 + rand() * rand() * 2.6, rand() * 6.28]);
  }
  const spotMat = keep(new THREE.MeshBasicMaterial({ color: new THREE.Color(0xff6a18).multiplyScalar(3.4), polygonOffset: true, polygonOffsetFactor: -3, polygonOffsetUnits: -3, side: THREE.DoubleSide }));
  let spotMesh = null;
  if (spots.length) {
    spotMesh = new THREE.InstancedMesh(keep(new THREE.CircleGeometry(1, 7).rotateX(-Math.PI / 2)), spotMat, spots.length);
    const m4 = new THREE.Matrix4(), q = new THREE.Quaternion(), e = new THREE.Euler(), p = new THREE.Vector3(), s = new THREE.Vector3();
    spots.forEach(([x, y, r, rot], i) => {
      q.setFromEuler(e.set(0, rot, 0)); p.set(x, ground(x, -y) + 0.1, -y); s.set(r * 1.5, 1, r);
      spotMesh.setMatrixAt(i, m4.compose(p, q, s));
    });
    spotMesh.instanceMatrix.needsUpdate = true; spotMesh.frustumCulled = false; group.add(spotMesh);
  }

  // ---- Rauchsäule: wiederkehrende Wolken steigen aus dem Krater auf, wachsen und lösen sich auf (Wind driftet sie ab)
  const sm = vol.smoke || {}, smokeH = (sm.height_m || 190) * sc, puffN = low ? 9 : 16;
  const puffGeo = keep(new THREE.IcosahedronGeometry(1, 1));
  const puffs = [];
  for (let i = 0; i < puffN; i++) {
    const mat = keep(new THREE.MeshLambertMaterial({ color: 0x6b6463, transparent: true, opacity: 0, depthWrite: false, flatShading: true, emissive: 0x401400 }));
    const mesh = new THREE.Mesh(puffGeo, mat);
    mesh.rotation.set(rand() * 6, rand() * 6, rand() * 6); mesh.frustumCulled = false;
    group.add(mesh);
    puffs.push({ mesh, mat, phase: i / puffN, jx: (rand() - 0.5) * 18, jz: (rand() - 0.5) * 18, spin: (rand() - 0.5) * 0.3 });
  }
  const WIND = [0.55, 0.15];              // Abdrift (x, z) in m je Höhenmeter
  const cHotSmoke = new THREE.Color(0x7a3a22), cGrey = new THREE.Color(0x6e6867), cLight = new THREE.Color(0x8b8585);

  // ---- Funken (additiv) und Aschenflocken (um die Kamera)
  const nEm = low ? 0 : 80, emPos = new Float32Array(nEm * 3), emSeed = [];
  for (let i = 0; i < nEm; i++) emSeed.push([rand(), rand() * TAU, rand()]);
  let embers = null, emMat = null;
  if (nEm) {
    const g = keep(new THREE.BufferGeometry()); g.setAttribute('position', new THREE.BufferAttribute(emPos, 3));
    emMat = keep(new THREE.PointsMaterial({ color: new THREE.Color(0xff9a3a).multiplyScalar(3), size: 2.2, transparent: true, opacity: 0.9, blending: THREE.AdditiveBlending, depthWrite: false, sizeAttenuation: true }));
    embers = new THREE.Points(g, emMat); embers.frustumCulled = false; group.add(embers);
  }
  const nAsh = low ? 0 : 140, ashPos = new Float32Array(nAsh * 3), ashSeed = [];
  for (let i = 0; i < nAsh; i++) ashSeed.push([rand() * 80 - 40, rand() * 30, rand() * 80 - 40, 0.6 + rand() * 0.9]);
  let ash = null;
  if (nAsh) {
    const g = keep(new THREE.BufferGeometry()); g.setAttribute('position', new THREE.BufferAttribute(ashPos, 3));
    ash = new THREE.Points(g, keep(new THREE.PointsMaterial({ color: 0xa59c98, size: 0.22, transparent: true, opacity: 0.7, depthWrite: false, sizeAttenuation: true })));
    ash.frustumCulled = false; group.add(ash);
  }

  // ---- Glutlicht aus dem Krater (nur nah wirksam; die Anzahl der Lichter bleibt gleich)
  const glow = new THREE.PointLight(0xff6a22, 0, 520, 1.2);
  glow.position.set(cxw, lakeY + 16 * sc, czw); group.add(glow);

  function update(dt, t, focus) {
    lakeTex.offset.set(t * 0.012, t * 0.007);
    const pulse = 0.88 + 0.12 * Math.sin(t * 1.7) + 0.05 * Math.sin(t * 4.3);
    flowMat.color.setScalar(pulse); spotMat.color.setRGB(1, 0.36 + 0.14 * Math.sin(t * 1.3), 0.08).multiplyScalar(pulse);
    const dist = Math.hypot(focus.x - cxw, focus.z - czw);
    glow.intensity = (0.4 + 0.1 * Math.sin(t * 2.1)) * 900 * smooth(950, 250, dist);
    for (const p of puffs) {
      const age = (t / 16 + p.phase) % 1, rise = age * smokeH;
      p.mesh.position.set(cxw + p.jx + rise * WIND[0], lakeY + 6 + rise, czw + p.jz + rise * WIND[1]);
      const s = (10 + 50 * Math.pow(age, 0.8)) * Math.max(0.35, sc);
      p.mesh.scale.setScalar(s); p.mesh.rotation.y += p.spin * dt;
      p.mat.opacity = 0.62 * smooth(0, 0.1, age) * (1 - smooth(0.55, 1, age));
      p.mat.color.copy(cHotSmoke).lerp(cGrey, smooth(0, 0.3, age)).lerp(cLight, smooth(0.5, 1, age) * 0.6);
      p.mat.emissive.setRGB(0.28 * (1 - smooth(0, 0.45, age)), 0.07 * (1 - smooth(0, 0.35, age)), 0.02);
    }
    if (embers) {
      for (let i = 0; i < nEm; i++) {
        const [a, ang, v] = emSeed[i], age = (t * (0.12 + 0.1 * v) + a) % 1, r = (0.2 + a * 0.8) * vol.lake_r * 0.8;
        emPos[i * 3] = cxw + Math.cos(ang + age * 1.5) * r + age * 40 * WIND[0];
        emPos[i * 3 + 1] = lakeY + age * (70 + 70 * v) * sc;
        emPos[i * 3 + 2] = czw + Math.sin(ang + age * 1.5) * r + age * 40 * WIND[1];
      }
      embers.geometry.attributes.position.needsUpdate = true;
      emMat.opacity = 0.9 * smooth(1500, 600, dist);
    }
    if (ash) {
      for (let i = 0; i < nAsh; i++) {
        const [x, y, z, v] = ashSeed[i];
        const fall = (y - t * v * 1.1) % 30, yy = fall < 0 ? fall + 30 : fall;
        ashPos[i * 3] = focus.x + x + Math.sin(t * 0.4 + i) * 1.2 + (30 - yy) * 0.35;
        ashPos[i * 3 + 1] = focus.y - 2 + yy;
        ashPos[i * 3 + 2] = focus.z + z + Math.cos(t * 0.35 + i * 0.7) * 1.2;
      }
      ash.geometry.attributes.position.needsUpdate = true;
    }
  }
  return {
    update, lakeY,
    dispose() {
      group.remove(glow); root.remove(group);
      for (const d of disposables) d.dispose?.();
      disposables.length = 0;
    },
  };
}
