// Holzsteg und Brücke auf Pfählen (Lagunen-Atoll): Laufbahn aus Planken, Geländer mit Pfosten, Pfähle bis zum Grund (instanziert),
// Laternen. Gemeinsam genutzt von ferry.js (Brücke zwischen den Inseln, Stil `bridge`) und lagoon.js (Stege über die Lagune).
// Eigene schlichte Formen. Reine Anzeige, keine Netzkommunikation. Koordinaten: Kurs (x Ost, y Nord) → Welt (x, Höhe, z = −y).
import { THREE } from './engine.js';

const PLANK_M = 0.55;           // Plankenbreite entlang des Stegs (Textur wiederholt sich alle 4 Planken)

export function plankTexture() {
  const c = document.createElement('canvas'); c.width = 64; c.height = 128;
  const g = c.getContext('2d');
  const tones = ['#c9a06a', '#bf9560', '#d3a972', '#b98d5a'];
  for (let i = 0; i < 4; i++) {
    g.fillStyle = tones[i]; g.fillRect(0, i * 32, 64, 32);
    g.fillStyle = 'rgba(70,40,15,.55)'; g.fillRect(0, i * 32, 64, 2.5);
    g.strokeStyle = 'rgba(80,50,20,.25)'; g.lineWidth = 1;
    for (let k = 0; k < 3; k++) { g.beginPath(); g.moveTo(0, i * 32 + 8 + k * 8); g.lineTo(64, i * 32 + 9 + k * 8); g.stroke(); }
  }
  const t = new THREE.CanvasTexture(c);
  t.wrapS = t.wrapT = THREE.RepeatWrapping; t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 4;
  return t;
}

// models: Kantenmodelle (terrain.js createEdgeModel); groundAt(x, z) → Geländehöhe; ohne `piles` bleiben die Pfähle weg.
// opts: width, rail (Geländer), lanternEvery (m, 0 = keine), pileEvery (m, Abstand der Pfahlpaare), quality
export function buildDeck({ models, groundAt, waterY = 0, quality = 'mittel', width = 2.7, rail = true, lanternEvery = 60, pileEvery = 6, sea = false }) {
  const low = quality === 'niedrig';
  const group = new THREE.Group(), disposables = [];
  const keep = (o) => { disposables.push(o); return o; };
  const tex = keep(plankTexture());
  const deckMat = keep(new THREE.MeshLambertMaterial({ map: tex, side: THREE.DoubleSide }));
  const woodMat = keep(new THREE.MeshLambertMaterial({ color: 0x8a6a45 }));
  const darkMat = keep(new THREE.MeshLambertMaterial({ color: 0x5a4430 }));
  const lampMat = keep(new THREE.MeshBasicMaterial({ color: 0xffd98a }));
  const posts = [], rails = [], piles = [], lamps = [];
  const half = width / 2;

  for (const m of models) {
    const n = m.count, pos = new Float32Array(n * 6), uv = new Float32Array(n * 4), idx = [];
    let acc = 0;
    for (let i = 0; i < n; i++) {
      const tx = m.tx[i], tz = -m.ty[i], nx = tz, nz = -tx;      // links der Laufrichtung (Welt)
      const x = m.xs[i], z = -m.ys[i], y = m.hs[i] - 0.05;
      if (i) acc += Math.hypot(x - m.xs[i - 1], z + m.ys[i - 1]);
      pos.set([x + nx * half, y, z + nz * half, x - nx * half, y, z - nz * half], i * 6);
      uv.set([0, acc / PLANK_M / 4, 1, acc / PLANK_M / 4], i * 4);
      if (i) { const a = (i - 1) * 2, b = i * 2; idx.push(a, b, a + 1, a + 1, b, b + 1); }
    }
    const g = keep(new THREE.BufferGeometry());
    g.setAttribute('position', new THREE.BufferAttribute(pos, 3)); g.setAttribute('uv', new THREE.BufferAttribute(uv, 2)); g.setIndex(idx);
    g.computeVertexNormals();
    const mesh = new THREE.Mesh(g, deckMat); mesh.receiveShadow = true; mesh.frustumCulled = false; group.add(mesh);
    // Seitenblenden unter dem Belag (dunkle Unterkante), damit der Steg von der Seite eine Dicke hat
    const sideA = new Float32Array(n * 6), sideB = new Float32Array(n * 6);
    for (let i = 0; i < n; i++) {
      const tz = -m.ty[i], nx = tz, nz = m.tx[i] * -1, x = m.xs[i], z = -m.ys[i];
      sideA.set([x + nx * half, m.hs[i] - 0.05, z + nz * half, x + nx * half, m.hs[i] - 0.5, z + nz * half], i * 6);
      sideB.set([x - nx * half, m.hs[i] - 0.05, z - nz * half, x - nx * half, m.hs[i] - 0.5, z - nz * half], i * 6);
    }
    for (const arr of [sideA, sideB]) {
      const sg = keep(new THREE.BufferGeometry()); sg.setAttribute('position', new THREE.BufferAttribute(arr, 3)); sg.setIndex(idx); sg.computeVertexNormals();
      const sm = new THREE.Mesh(sg, new THREE.MeshLambertMaterial({ color: 0x6f5238, side: THREE.DoubleSide })); disposables.push(sm.material);
      sm.frustumCulled = false; group.add(sm);
    }
    // Pfosten, Geländer, Pfähle, Laternen entlang der Kante
    const stepIdx = Math.max(1, Math.round(pileEvery / m.ds)), lampIdx = lanternEvery ? Math.max(1, Math.round(lanternEvery / m.ds)) : 0;
    for (let i = 0; i < n; i += stepIdx) {
      const tx = m.tx[i], tz = -m.ty[i], nx = tz, nz = -tx, x = m.xs[i], z = -m.ys[i], y = m.hs[i];
      const yaw = Math.atan2(tx, tz);
      for (const s of [1, -1]) {
        const px = x + nx * half * s, pz = z + nz * half * s;
        if (rail && !low) posts.push([px, y, pz, yaw]);
        const g0 = groundAt(px, pz);
        if (y - g0 > 0.5 && (!low || (i / stepIdx) % 2 === 0)) piles.push([px, y - 0.3, pz, Math.min(y - 0.3 - g0 + 0.3, sea ? 11 : 6)]);
        if (lampIdx && i % lampIdx === 0 && s === 1) lamps.push([px, y, pz]);
      }
      if (rail && !low && i + stepIdx < n) {          // Geländerbalken zwischen zwei Pfosten
        const j = Math.min(n - 1, i + stepIdx);
        for (const s of [1, -1]) {
          const ax = x + nx * half * s, az = z + nz * half * s, bx = m.xs[j] + (-m.ty[j]) * half * s, bz = -m.ys[j] + (-m.tx[j]) * half * s;
          rails.push([(ax + bx) / 2, (y + m.hs[j]) / 2 + 0.9, (az + bz) / 2, Math.hypot(bx - ax, bz - az), Math.atan2(bx - ax, bz - az), Math.atan2(m.hs[j] - y, Math.hypot(bx - ax, bz - az))]);
        }
      }
    }
  }
  const dummy = new THREE.Object3D();
  const inst = (geo, mat, list, put) => {
    if (!list.length) return null;
    const mesh = new THREE.InstancedMesh(keep(geo), mat, list.length);
    list.forEach((it, i) => { put(it, dummy); dummy.updateMatrix(); mesh.setMatrixAt(i, dummy.matrix); });
    mesh.instanceMatrix.needsUpdate = true; mesh.frustumCulled = false; mesh.castShadow = !low; group.add(mesh);
    return mesh;
  };
  inst(new THREE.BoxGeometry(0.11, 1.0, 0.11).translate(0, 0.5, 0), woodMat, posts, (p, d) => { d.position.set(p[0], p[1], p[2]); d.rotation.set(0, p[3], 0); d.scale.set(1, 1, 1); });
  inst(new THREE.BoxGeometry(0.07, 0.07, 1), darkMat, rails, (p, d) => { d.position.set(p[0], p[1], p[2]); d.rotation.set(-p[5], p[4], 0, 'YXZ'); d.scale.set(1, 1, p[3]); });
  inst(new THREE.CylinderGeometry(0.17, 0.2, 1, 6).translate(0, -0.5, 0), darkMat, piles, (p, d) => { d.position.set(p[0], p[1], p[2]); d.rotation.set(0, 0, 0); d.scale.set(1, p[3], 1); });
  inst(new THREE.SphereGeometry(0.17, 6, 5), lampMat, lamps, (p, d) => { d.position.set(p[0], p[1] + 1.18, p[2]); d.rotation.set(0, 0, 0); d.scale.set(1, 1.2, 1); });
  inst(new THREE.BoxGeometry(0.1, 1.15, 0.1).translate(0, 0.575, 0), woodMat, lamps, (p, d) => { d.position.set(p[0], p[1], p[2]); d.rotation.set(0, 0, 0); d.scale.set(1, 1, 1); });
  return {
    group, counts: { posts: posts.length, rails: rails.length, piles: piles.length, lamps: lamps.length },
    dispose() { group.parent && group.parent.remove(group); for (const d of disposables) d.dispose?.(); disposables.length = 0; },
  };
}
