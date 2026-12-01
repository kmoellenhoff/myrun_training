// G1: prozedurale Wasser-Normalkarte (kachelbar, 128 × 128, kein Bild und keine externe Textur nötig).
// Summe aus Sinuswellen mit ganzzahligen Wellenzahlen, daher nahtlos. Rückgabe: Tangentenraum-Normalkarte (r = x, g = y, b = oben).
import * as THREE from '../vendor/three/three.module.min.js';

const WAVES = [[1, 0, 0.7, 0.3], [0, 2, 0.5, 1.9], [2, 3, 0.35, 4.1], [3, -1, 0.3, 2.2], [5, 2, 0.2, 0.7], [-4, 5, 0.15, 5.5], [7, 6, 0.1, 3.3]];

export function createWaterNormalMap(size = 128, strength = 0.55) {
  const data = new Uint8Array(size * size * 4), tau = Math.PI * 2;
  for (let y = 0; y < size; y++) {
    for (let x = 0; x < size; x++) {
      let dx = 0, dy = 0;
      for (const [kx, ky, a, ph] of WAVES) {
        const c = Math.cos(tau * (kx * x + ky * y) / size + ph) * a;
        dx += c * kx; dy += c * ky;
      }
      let nx = -dx * strength * 0.18, ny = -dy * strength * 0.18, nz = 1;
      const l = Math.hypot(nx, ny, nz); nx /= l; ny /= l; nz /= l;
      const o = (y * size + x) * 4;
      data[o] = Math.round((nx * 0.5 + 0.5) * 255); data[o + 1] = Math.round((ny * 0.5 + 0.5) * 255);
      data[o + 2] = Math.round((nz * 0.5 + 0.5) * 255); data[o + 3] = 255;
    }
  }
  const tex = new THREE.DataTexture(data, size, size, THREE.RGBAFormat);
  tex.wrapS = tex.wrapT = THREE.RepeatWrapping;
  tex.magFilter = THREE.LinearFilter; tex.minFilter = THREE.LinearMipmapLinearFilter; tex.generateMipmaps = true;
  tex.anisotropy = 4; tex.needsUpdate = true;
  return tex;
}
