// Gelände und Weg: Wegmodell (gleichmäßig abgetastet, Höhe × Überhöhung), Höhenfunktion der Insel bzw. des Stadions,
// Gelände in Kacheln mit Detailstufen (nur um die Figur fein) und das Weg-Band mit Polygon-Offset.
// Reine Anzeige. Koordinaten: Kurs (x Ost, y Nord) → Welt (x, Höhe, z = −y).
import { THREE } from './engine.js';
import { fbm, clamp, smooth, mix, hash2 } from './noise.js';
import { plateauBlend, PLATEAU_MAX_BLEND_M } from './live_terrain.js';

export const SEA_DEPTH = 6.5;
export const MAX_DISPLAY_RANGE_M = 90;     // größter dargestellter Höhenunterschied (Überhöhung wird sonst begrenzt)
const FOLLOW_LIFT_M = 3;            // Ausgangshöhe über dem Wasser bei follow_incline

// ------------------------------------------------------------------ Wegmodell
// maxDisplayRange: größter dargestellter Höhenunterschied in m (Standard MAX_DISPLAY_RANGE_M; die Inselkarte hebt den
// Deckel auf, die Laufansicht gibt nichts an und bleibt unverändert)
export function createPathModel(course, { exag = 3, minAbove = 1.5, waterY = 0, maxDisplayRange = MAX_DISPLAY_RANGE_M } = {}) {
  const closed = !!course.closed, P = course.path, L = course.length_m;
  const poly = closed ? P.concat([P[0]]) : P;
  const cum = [0];
  for (let i = 1; i < poly.length; i++) cum.push(cum[i - 1] + Math.hypot(poly[i][0] - poly[i - 1][0], poly[i][1] - poly[i - 1][1]));
  const polyLen = cum[cum.length - 1];
  const nSeg = Math.max(closed ? 8 : 2, Math.round(polyLen / clamp(L / 2500, 2, 8)));
  const ds = polyLen / nSeg;
  const ext = closed ? 0 : Math.ceil(90 / ds);
  const count = closed ? nSeg : nSeg + 1 + 2 * ext;
  const xs = new Float64Array(count), ys = new Float64Array(count), hs = new Float32Array(count);
  const tx = new Float64Array(count), ty = new Float64Array(count);

  const dir = (a, b) => { const dx = b[0] - a[0], dy = b[1] - a[1], d = Math.hypot(dx, dy) || 1; return [dx / d, dy / d]; };
  const d0 = dir(poly[0], poly[Math.min(1, poly.length - 1)]), d1 = dir(poly[poly.length - 2], poly[poly.length - 1]);
  let seg = 0;
  for (let i = 0; i < count; i++) {
    const a = (i - ext) * ds;
    if (a <= 0) { xs[i] = poly[0][0] + d0[0] * a; ys[i] = poly[0][1] + d0[1] * a; }
    else if (a >= polyLen) { xs[i] = poly[poly.length - 1][0] + d1[0] * (a - polyLen); ys[i] = poly[poly.length - 1][1] + d1[1] * (a - polyLen); }
    else {
      while (seg < cum.length - 2 && cum[seg + 1] < a) seg++;
      const f = (a - cum[seg]) / ((cum[seg + 1] - cum[seg]) || 1);
      xs[i] = mix(poly[seg][0], poly[seg + 1][0], f); ys[i] = mix(poly[seg][1], poly[seg + 1][1], f);
    }
  }
  const wrap = (i) => (closed ? ((i % count) + count) % count : clamp(i, 0, count - 1));
  for (let i = 0; i < count; i++) {
    const a = wrap(i - 1), b = wrap(i + 1);
    const dx = xs[b] - xs[a], dy = ys[b] - ys[a], d = Math.hypot(dx, dy) || 1;
    tx[i] = dx / d; ty[i] = dy / d;
  }

  // Räumliche Gitter für die Suche nach dem nächsten Wegpunkt (fein: alle Punkte, grob: jeder 6.)
  const FC = 40, CC = 300, CSTEP = 6, fine = new Map(), coarse = new Map();
  const key = (cx, cy) => (cx + 8192) * 16384 + (cy + 8192);
  const put = (m, cs, i) => { const k = key(Math.floor(xs[i] / cs), Math.floor(ys[i] / cs)); const l = m.get(k); if (l) l.push(i); else m.set(k, [i]); };
  for (let i = 0; i < count; i++) { put(fine, FC, i); if (i % CSTEP === 0) put(coarse, CC, i); }

  // Seite des Landes: Meer liegt auf der Seite, die vom Mittelpunkt des Landes wegzeigt (Mehrheit über den Weg)
  let landSign = 1;
  {
    const poly2 = course.scenery?.land?.length >= 3 ? course.scenery.land : P;
    let cx = 0, cy = 0; for (const p of poly2) { cx += p[0]; cy += p[1]; } cx /= poly2.length; cy /= poly2.length;
    let score = 0;
    for (let i = 0; i < count; i += 3) score += Math.sign((-ty[i]) * (xs[i] - cx) + tx[i] * (ys[i] - cy));   // >0: links ist außen (Meer)
    landSign = score > 0 ? -1 : 1;
  }

  const model = { closed, count, ds, ext, polyLen, length: L, xs, ys, hs, tx, ty, landSign, waterY, exag };

  // --- Höhen (dargestellt): Profil × Überhöhung, nie unter Wasser
  const mode = course.elevation?.mode;
  model.follow = mode === 'follow_incline';
  const prof = course.elevation?.profile || [];
  const profAt = (d) => {
    if (!prof.length) return 0;
    if (d <= prof[0][0]) return prof[0][1];
    if (d >= prof[prof.length - 1][0]) return prof[prof.length - 1][1];
    let lo = 0, hi = prof.length - 1;
    while (hi - lo > 1) { const m = (lo + hi) >> 1; if (prof[m][0] <= d) lo = m; else hi = m; }
    const [a, ha] = prof[lo], [b, hb] = prof[hi];
    return b === a ? hb : ha + (hb - ha) * (d - a) / (b - a);
  };
  let pmin = 0, pmax = 0;
  if (prof.length) { pmin = Math.min(...prof.map((p) => p[1])); pmax = Math.max(...prof.map((p) => p[1])); }
  const range = Math.max(pmax - pmin, Number(course.scenery?.volcano?.relief_m) || 0, Number(course.scenery?.relief_m) || 0);      // H16b: Vulkaninsel (und Nebelinsel) – der Höhenunterschied liegt auf den Kanten des Wegenetzes
  model.pmin = pmin;
  model.factor = range * exag > maxDisplayRange ? Math.max(1, maxDisplayRange / range) : exag;
  model.baseY = waterY + (model.follow ? FOLLOW_LIFT_M : minAbove);
  model.minY = waterY + 0.8;
  model.heightOfAlt = (alt) => Math.max(model.minY, model.baseY + alt * model.factor);
  model.distOfIndex = (i) => ((i - ext) * ds) * L / polyLen;
  for (let i = 0; i < count; i++) {
    hs[i] = model.follow ? model.baseY : model.baseY + (profAt(clamp(model.distOfIndex(i), 0, L)) - pmin) * model.factor;
  }
  model.meanY = hs.reduce((a, v) => a + v, 0) / count;
  model.maxY = Math.max(...hs); model.minDispY = Math.min(...hs);

  const arcOf = (dist) => (closed ? (((dist % L) + L) % L) * polyLen / L : dist * polyLen / L);
  model.fracOf = (dist) => {
    const a = arcOf(dist);
    if (closed) return a / ds;
    return clamp(a / ds + ext, 0, count - 1.0001);
  };
  // Lage bei Streckenmeter dist (interpoliert); out wird wiederverwendet
  model.at = (dist, out = {}) => {
    const f = model.fracOf(dist), i0 = Math.floor(f), t = f - i0, i = closed ? i0 % count : i0, j = closed ? (i + 1) % count : i + 1;
    out.x = mix(xs[i], xs[j], t); out.y = mix(ys[i], ys[j], t); out.h = mix(hs[i], hs[j], t);
    let dx = mix(tx[i], tx[j], t), dy = mix(ty[i], ty[j], t); const d = Math.hypot(dx, dy) || 1;
    out.tx = dx / d; out.ty = dy / d; out.i = i;
    return out;
  };

  // --- nächster Wegpunkt zu (x, y): out = {i, t, d, l (Land positiv), ph, end}
  const best = { i: -1, d2: 1e18 };
  const scanCell = (list, x, y) => {
    for (const i of list) { const dx = x - xs[i], dy = y - ys[i], d2 = dx * dx + dy * dy; if (d2 < best.d2) { best.d2 = d2; best.i = i; } }
  };
  model.nearest = (x, y, o) => {
    best.i = -1; best.d2 = 1e18;
    const cx = Math.floor(x / FC), cy = Math.floor(y / FC);
    for (let a = -1; a <= 1; a++) for (let b = -1; b <= 1; b++) { const l = fine.get(key(cx + a, cy + b)); if (l) scanCell(l, x, y); }
    if (best.i < 0) {
      const gx = Math.floor(x / CC), gy = Math.floor(y / CC);
      for (let r = 0; r <= 14 && best.i < 0; r++) {
        for (let a = -r; a <= r; a++) for (let b = -r; b <= r; b++) {
          if (Math.max(Math.abs(a), Math.abs(b)) !== r) continue;
          const l = coarse.get(key(gx + a, gy + b)); if (l) scanCell(l, x, y);
        }
      }
      if (best.i < 0) return null;
      const c = best.i; for (let k = -CSTEP; k <= CSTEP; k++) { const i = wrap(c + k); const dx = x - xs[i], dy = y - ys[i], d2 = dx * dx + dy * dy; if (d2 < best.d2) { best.d2 = d2; best.i = i; } }
    }
    const b = best.i;
    let bi = -1, bj = -1, bt = 0, bd = 1e18;
    for (const [i, j] of [[wrap(b - 1), b], [b, wrap(b + 1)]]) {
      if (i === j) continue;
      const sx = xs[j] - xs[i], sy = ys[j] - ys[i], ll = sx * sx + sy * sy || 1;
      const t = clamp(((x - xs[i]) * sx + (y - ys[i]) * sy) / ll, 0, 1);
      const px = xs[i] + sx * t - x, py = ys[i] + sy * t - y, d2 = px * px + py * py;
      if (d2 < bd) { bd = d2; bi = i; bj = j; bt = t; }
    }
    const sx = xs[bj] - xs[bi], sy = ys[bj] - ys[bi], sl = Math.hypot(sx, sy) || 1;
    const left = (sx * (y - ys[bi]) - sy * (x - xs[bi])) / sl;
    o.i = bi; o.t = bt; o.d = Math.sqrt(bd); o.l = left * landSign; o.ph = mix(hs[bi], hs[bj], bt);
    o.end = !closed && (b === 0 || b === count - 1);
    return o;
  };
  model.bbox = (() => {
    let x0 = 1e18, x1 = -1e18, y0 = 1e18, y1 = -1e18;
    for (let i = 0; i < count; i++) { x0 = Math.min(x0, xs[i]); x1 = Math.max(x1, xs[i]); y0 = Math.min(y0, ys[i]); y1 = Math.max(y1, ys[i]); }
    return { x0, x1, y0, y1 };
  })();
  return model;
}

// ------------------------------------------------------------------ Wegenetz (H11): Kantenmodelle und Abzweig-Index
// Jede Kante des Netzes bekommt ein Modell im Format des Wegmodells (offen, gleichmäßig abgetastet, Höhe × Überhöhung),
// damit Weg-Band, Bewegung und Gelände dieselbe Geometrie benutzen. Reine Anzeige.
const EDGE_STEP_M = 3;
function edgeHeightAt(profile, d) {
  if (d <= profile[0][0]) return profile[0][1];
  const last = profile[profile.length - 1];
  if (d >= last[0]) return last[1];
  let lo = 0, hi = profile.length - 1;
  while (hi - lo > 1) { const m = (lo + hi) >> 1; if (profile[m][0] <= d) lo = m; else hi = m; }
  const [a, ha] = profile[lo], [b, hb] = profile[hi];
  return b === a ? hb : ha + (hb - ha) * (d - a) / (b - a);
}

export function createEdgeModel(edge, main) {
  const P = edge.path, cum = [0];
  for (let i = 1; i < P.length; i++) cum.push(cum[i - 1] + Math.hypot(P[i][0] - P[i - 1][0], P[i][1] - P[i - 1][1]));
  const polyLen = cum[cum.length - 1], count = Math.max(2, Math.round(polyLen / EDGE_STEP_M) + 1), ds = polyLen / (count - 1);
  const xs = new Float64Array(count), ys = new Float64Array(count), hs = new Float32Array(count);
  const tx = new Float64Array(count), ty = new Float64Array(count);
  let seg = 0;
  for (let i = 0; i < count; i++) {
    const a = i * ds;
    while (seg < cum.length - 2 && cum[seg + 1] < a) seg++;
    const f = (a - cum[seg]) / ((cum[seg + 1] - cum[seg]) || 1);
    xs[i] = mix(P[seg][0], P[seg + 1][0], f); ys[i] = mix(P[seg][1], P[seg + 1][1], f);
    const alt = edgeHeightAt(edge.elevation, a * edge.length_m / polyLen);
    // H11b: bei follow_incline liegen alle Kanten zunächst flach auf der Grundhöhe (scenery.js hebt die gelaufene Folge live an)
    hs[i] = main.follow ? main.baseY : Math.max(main.minY, main.baseY + (alt - main.pmin) * main.factor);
  }
  xs[0] = P[0][0]; ys[0] = P[0][1]; xs[count - 1] = P[P.length - 1][0]; ys[count - 1] = P[P.length - 1][1];
  for (let i = 0; i < count; i++) {
    const a = Math.max(0, i - 1), b = Math.min(count - 1, i + 1), dx = xs[b] - xs[a], dy = ys[b] - ys[a], d = Math.hypot(dx, dy) || 1;
    tx[i] = dx / d; ty[i] = dy / d;
  }
  const m = { id: edge.id, closed: false, count, ds, ext: 0, polyLen, length: edge.length_m, xs, ys, hs, tx, ty };
  // Lage bei Versatz (m auf der Kante); out = {x, y, h, tx, ty}
  m.at = (offset, out = {}) => {
    const f = clamp(offset * polyLen / edge.length_m / ds, 0, count - 1.0001), i = Math.floor(f), t = f - i, j = i + 1;
    out.x = mix(xs[i], xs[j], t); out.y = mix(ys[i], ys[j], t); out.h = mix(hs[i], hs[j], t);
    const dx = mix(tx[i], tx[j], t), dy = mix(ty[i], ty[j], t), d = Math.hypot(dx, dy) || 1;
    out.tx = dx / d; out.ty = dy / d;
    return out;
  };
  return m;
}

// Räumlicher Index über die Abzweige (alle Kanten außer der Standardroute): nächster Wegpunkt mit Abstand und Höhe
export function createBranchIndex(models, CELL = 40) {
  const grid = new Map(), key = (cx, cy) => (cx + 8192) * 16384 + (cy + 8192);
  for (const m of models) for (let i = 0; i < m.count; i++) {
    const k = key(Math.floor(m.xs[i] / CELL), Math.floor(m.ys[i] / CELL));
    const l = grid.get(k); if (l) l.push(m, i); else grid.set(k, [m, i]);
  }
  const out = { d: 0, h: 0 };
  return {
    empty: !grid.size,
    // Für den Plateau-Wegkorridor: Höhe auf dem nächsten Wegsegment interpolieren.
    nearestSegment(x, y) {
      const cx = Math.floor(x / CELL), cy = Math.floor(y / CELL);
      let best = 1e18, bh = 0;
      for (let a = -1; a <= 1; a++) for (let b = -1; b <= 1; b++) {
        const l = grid.get(key(cx + a, cy + b)); if (!l) continue;
        for (let q = 0; q < l.length; q += 2) {
          const m = l[q], i = l[q + 1];
          for (let j = Math.max(0, i - 1); j <= Math.min(i, m.count - 2); j++) {
            const dx = m.xs[j + 1] - m.xs[j], dy = m.ys[j + 1] - m.ys[j];
            const t = clamp(((x - m.xs[j]) * dx + (y - m.ys[j]) * dy) / (dx * dx + dy * dy || 1), 0, 1);
            const ex = x - m.xs[j] - t * dx, ey = y - m.ys[j] - t * dy, d2 = ex * ex + ey * ey;
            if (d2 < best) { best = d2; bh = mix(m.hs[j], m.hs[j + 1], t); }
          }
        }
      }
      if (best >= 1e18) return null;
      out.d = Math.sqrt(best); out.h = bh;
      return out;
    },
    nearest(x, y) {
      const cx = Math.floor(x / CELL), cy = Math.floor(y / CELL);
      let best = 1e18, bh = 0;
      for (let a = -1; a <= 1; a++) for (let b = -1; b <= 1; b++) {
        const l = grid.get(key(cx + a, cy + b)); if (!l) continue;
        for (let q = 0; q < l.length; q += 2) {
          const m = l[q], i = l[q + 1], dx = x - m.xs[i], dy = y - m.ys[i], d2 = dx * dx + dy * dy;
          if (d2 < best) { best = d2; bh = m.hs[i]; }
        }
      }
      if (best >= 1e18) return null;
      out.d = Math.sqrt(best); out.h = bh;
      return out;
    },
  };
}

// ------------------------------------------------------------------ Umriss des Landes als Abstandsfeld (innen positiv)
function createLandSdf(land) {
  if (!land || land.length < 3) return null;
  let x0 = 1e18, x1 = -1e18, y0 = 1e18, y1 = -1e18;
  for (const [x, y] of land) { x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y); }
  const cell = Math.max(8, Math.max(x1 - x0, y1 - y0) / 128), pad = 4;
  const nx = Math.ceil((x1 - x0) / cell) + 2 * pad + 1, ny = Math.ceil((y1 - y0) / cell) + 2 * pad + 1;
  const g = new Float32Array(nx * ny), n = land.length;
  for (let j = 0; j < ny; j++) for (let i = 0; i < nx; i++) {
    const px = x0 + (i - pad) * cell, py = y0 + (j - pad) * cell;
    let inside = false, md = 1e18;
    for (let k = 0, m = n - 1; k < n; m = k++) {
      const ax = land[m][0], ay = land[m][1], bx = land[k][0], by = land[k][1];
      if ((ay > py) !== (by > py) && px < (bx - ax) * (py - ay) / (by - ay) + ax) inside = !inside;
      const sx = bx - ax, sy = by - ay, ll = sx * sx + sy * sy || 1, t = clamp(((px - ax) * sx + (py - ay) * sy) / ll, 0, 1);
      const dx = ax + sx * t - px, dy = ay + sy * t - py, d2 = dx * dx + dy * dy;
      if (d2 < md) md = d2;
    }
    g[j * nx + i] = inside ? Math.sqrt(md) : -Math.sqrt(md);
  }
  return (x, y) => {
    const fx = (x - x0) / cell + pad, fy = (y - y0) / cell + pad;
    if (fx < 0 || fy < 0 || fx >= nx - 1 || fy >= ny - 1) return -200;
    const i = Math.floor(fx), j = Math.floor(fy), tx = fx - i, ty = fy - j;
    return mix(mix(g[j * nx + i], g[j * nx + i + 1], tx), mix(g[(j + 1) * nx + i], g[(j + 1) * nx + i + 1], tx), ty);
  };
}

const COL = {
  deepA: new THREE.Color(0xeed79c), deepB: new THREE.Color(0x16709f), foam: new THREE.Color(0xfff6e4), wet: new THREE.Color(0xd2b47e),
  sand: new THREE.Color(0xefd49c), sand2: new THREE.Color(0xeacf98), grassA: new THREE.Color(0x78b653), grassB: new THREE.Color(0x4d9645),
  grassC: new THREE.Color(0x9bc65a), rockA: new THREE.Color(0x7a7488), rockB: new THREE.Color(0x9a93a8), cliff: new THREE.Color(0x6fb24e),
  gravel: new THREE.Color(0xd9cfae),
};

// ------------------------------------------------------------------ Höhenfunktion der Insel (Weg, Strand, Hügel, Meer)
export function createIslandProvider(model, course, branches = null, rockScale = 1) {
  const waterY = model.waterY, SEA = waterY - SEA_DEPTH, sdf = createLandSdf(course.scenery?.land);
  const range = model.maxY - model.minDispY;
  const hillAmp = clamp(7 + course.length_m / 1500, 7, 16);
  const farAmp = clamp(0.5 * range + 12, 12, 60);
  const N = {};
  const provider = {
    waterY, sea: SEA,
    eval(x, z, o) {
      const cx = x, cy = -z;
      const n = model.nearest(cx, cy, N);
      let h, l = -999, ph = waterY, end = false, cape = 0;
      if (!n) h = SEA;
      else {
        l = n.l; ph = n.ph; end = n.end;
        if (l < 0) {
          const tt = Math.max(0, -l - 2.2), k = Math.min(0.9, 0.19 + 0.02 * Math.max(ph - waterY - 4, 0));
          h = ph - 0.15 - tt * k + (fbm(x * 0.1, z * 0.1) - 0.5) * 0.6 * smooth(0, 10, tt);
        } else {
          const t = Math.max(0, l - 5);
          const near = ph - 0.15 + smooth(0, 40, t) * hillAmp * (0.35 + fbm(x * 0.014, z * 0.014) * 1.1) + (fbm(x * 0.09, z * 0.09) - 0.5) * 1.8 * smooth(0, 18, t);
          const far = model.meanY + farAmp * (0.15 + fbm(x * 0.0035 + 3, z * 0.0035) * 1.3);
          h = mix(near, far, smooth(150, 450, t));
          if (sdf && l > 20) h = mix(SEA, h, mix(1, smooth(-8, 20, sdf(cx, cy)), smooth(20, 50, l)));
        }
        if (end) h = mix(h, SEA, smooth(150, 230, n.d));
        if (l < 0 && n.d > 500) h = SEA;
        if (branches && l > 0) {          // Abzweig (H11): Gelände schmiegt sich an die Wegehöhe, seitlich flach
          const b = branches.nearest(cx, cy);
          const bw = rockScale > 1 ? Math.min(105, 46 * (1 + 0.7 * (rockScale - 1))) : 46;      // Karte: bei starker Überhöhung breiterer Übergang (keine Steilwand)
          if (b && b.d < bw) h = mix(h, b.h - 0.15, 1 - smooth(5, bw, b.d));
        }
        h = Math.max(h, SEA);
      }
      o.h = h; o.l = l; o.ph = ph; o.cape = cape;
    },
    color(o, x, z, out) {
      const cy = o.h - waterY, l = o.l, ph = o.ph;
      if (cy < 0) {
        out.copy(COL.deepA).lerp(COL.deepB, Math.pow(clamp(-cy / 3.4, 0, 1), 0.75));
        if (cy > -0.45) out.lerp(COL.foam, 0.65);
      } else if (o.cape > 0.12 && l < -6) out.copy(cy < 0.9 ? COL.rockA : cy < 6.2 ? COL.rockB : COL.cliff);
      else if (cy < 0.5) out.copy(COL.wet);
      else if (l < 0 && l > -999) {
        out.copy(COL.sand);
        if (rockScale > 1 && cy > 3) out.copy(COL.grassA).lerp(COL.grassB, 0.4).lerp(COL.rockB, 0.7 * smooth(25 * rockScale, 80 * rockScale, cy));      // Karte: hohe Steilküste nicht als breite Sandfläche
      }
      else if ((l >= 0 && l < 3.6) || cy < 1.0) out.copy(COL.sand2);
      else {
        out.copy(COL.grassA).lerp(COL.grassB, smooth(0, 26 * rockScale, o.h - ph)).lerp(COL.grassC, (fbm(x * 0.05, z * 0.05) - 0.4) * 0.7);
        if (o.h - ph > 12 * rockScale * (rockScale > 1 ? 2.5 : 1) && fbm(x * 0.1 + 9, z * 0.1) > 0.62) out.copy(COL.rockB);
        if (cy > 70 * rockScale) out.lerp(COL.rockB, smooth(70 * rockScale, 110 * rockScale, cy));
      }
    },
  };
  return provider;
}

// Kuppen (z. B. Kap für den Leuchtturm): hebt das Gelände lokal bis zur Höhe top
export function applyBumps(provider, bumps) {
  if (!bumps.length) return provider;
  const base = provider.eval, SEA = provider.sea;
  provider.eval = (x, z, o) => {
    base(x, z, o);
    for (const b of bumps) {
      const e = Math.exp(-((x - b.x) ** 2 + (z - b.z) ** 2) / (2 * b.sig * b.sig));
      if (e > 0.002) { o.h = Math.max(o.h, SEA + (b.top - SEA) * Math.pow(e, 1.3)); o.cape = Math.max(o.cape || 0, e); }
    }
  };
  return provider;
}

// ------------------------------------------------------------------ Stadion auf der Insel (H11c): eingeebnete Fläche
// Das Gelände wird um die Bahn auf die Höhe `level` eingeebnet (Kapsel um die Mittelachse der Geraden: Kern `core`, danach
// weicher Übergang über `blend` m in das Inselgelände); unter der Bahn und den Tribünen liegt Schotter. `site`: Mittelpunkt
// (x Ost, y Nord), Drehung rot (Radiant, Kurskoordinaten). Gibt die Funktion `dist(x, z)` (Welt) zurück.
export function createStadiumSite(site, { half = 42.195, core = 92, gravel = 56, blend = 36 } = {}) {
  const cx = site.x, cz = -site.y, c = Math.cos(site.rot), s = Math.sin(site.rot);
  // Welt (x, z = −y) → lokal (x längs der Bahn, z = −y_lokal): Gruppendrehung um die Hochachse um +rot (siehe scenery.js)
  const local = (x, z, o) => { const dx = x - cx, dz = z - cz; o.x = dx * c - dz * s; o.z = dx * s + dz * c; return o; };
  const tmp = {};
  const dist = (x, z) => { local(x, z, tmp); return Math.hypot(Math.max(Math.abs(tmp.x) - half, 0), tmp.z); };
  return { cx, cz, rot: site.rot, half, core, gravel, blend, dist, local, outer: core + blend };
}

// adaptive (C6, nur „Weg folgt Band“): Der Übergang wird mit dem Höhenunterschied zwischen Stadionebene und Gelände breiter
// (flache Flanke statt Steilwand um die angehobene Fläche), höchstens PLATEAU_MAX_BLEND_M.
export function applyPlateau(provider, plateau, level, pathAt = null, { adaptive = false } = {}) {
  const base = provider.eval, baseColor = provider.color, G = new THREE.Color(0xb9bd8a);      // dezent: grünlich-beiger Schotter (von weitem nicht auffällig)
  const { dist, core, gravel } = plateau;
  provider.eval = (x, z, o) => {
    base(x, z, o);
    const d = dist(x, z);
    if (d >= core + (adaptive ? PLATEAU_MAX_BLEND_M : plateau.blend)) return;
    const floor = (typeof level === 'function' ? level() : level) - 0.1;
    const blend = adaptive ? plateauBlend(floor - o.h, plateau.blend) : plateau.blend;
    if (d >= core + blend) return;
    const w = 1 - smooth(core, core + blend, d);
    o.h = Math.max(mix(o.h, floor, w), provider.sea);
    // Der Zufahrtsweg darf das Plateau auch innerhalb des Randes durchqueren.
    const path = pathAt?.(x, z);
    if (path && path.d < 8) o.h = mix(o.h, path.h - 0.1, 1 - smooth(3, 8, path.d));
    o.plat = w;
  };
  provider.color = (o, x, z, out) => {
    baseColor(o, x, z, out);
    const d = dist(x, z);
    if (d < gravel + 14) out.lerp(G, 0.7 * (1 - smooth(gravel - 12, gravel + 14, d)));
  };
  return provider;
}

// ------------------------------------------------------------------ Stadioninsel (flach, Strand, Meer)
export function createStadiumProvider(waterY, L = 84.39) {
  const SEA = waterY - SEA_DEPTH, ds = (x, z) => Math.hypot(Math.max(Math.abs(x) - L / 2, 0), z);
  const coast = (th) => 190 + 22 * (fbm(Math.cos(th) * 1.4 + 5, Math.sin(th) * 1.4) - 0.5) * 2;
  return {
    waterY, sea: SEA,
    eval(x, z, o) {
      const r = Math.hypot(x, z), d = r - coast(Math.atan2(z, x)), dd = ds(x, z);
      let base = 1.2 + smooth(80, 130, dd) * 2.2 * fbm(x * 0.02, z * 0.02) * 2;
      base = mix(base, 1.2, 1 - smooth(60, 90, dd));
      o.h = waterY + mix(base, SEA - waterY, smooth(-22, 8, d)); o.l = 0; o.ph = waterY + 1.2; o.cape = 0;
    },
    color(o, x, z, out) {
      const cy = o.h - waterY, d = ds(x, z);
      if (cy < 0) { out.copy(COL.deepA).lerp(COL.deepB, Math.pow(clamp(-cy / 3.4, 0, 1), 0.75)); if (cy > -0.45) out.lerp(COL.foam, 0.65); }
      else if (cy < 0.55) out.copy(COL.wet);
      else if (cy < 1.0 && d > 80) out.copy(COL.sand);
      else if (d < 66) out.copy(COL.gravel);
      else out.copy(COL.grassA).lerp(COL.grassB, fbm(x * 0.03, z * 0.03)).lerp(COL.grassC, (fbm(x * 0.06 + 7, z * 0.06) - 0.4) * 0.6);
    },
  };
}

// ------------------------------------------------------------------ Gelände in Kacheln
const NEAR = 96, FAR = 384, FAR_CELL = 24;
const LODS = {
  niedrig: { r0: 1, c0: 4, r1: 2, c1: 8 },
  mittel: { r0: 2, c0: 3, r1: 3, c1: 8 },
  hoch: { r0: 2, c0: 3, r1: 4, c1: 8 },
};

// fineCell (nur Inselkarte): überall gleich feines Gelände in großen Kacheln mit dieser Zellgröße (m), ohne Detailstufen
// um die Figur; ohne Angabe bleibt alles wie in der Laufansicht.
export function createTerrain(provider, bounds, { quality = 'mittel', parent, fineCell = 0 }) {
  const cfg = LODS[quality] || LODS.mittel;
  const group = new THREE.Group(); parent.add(group);
  const material = new THREE.MeshLambertMaterial({ vertexColors: true, flatShading: true, side: THREE.DoubleSide });
  const nearMap = new Map(), farMap = new Map();
  let queue = [], lastKey = '', cx0 = 0, cz0 = 0, disposed = false;
  const o = {}, tmp = new THREE.Color();
  const inBounds = (x0, z0, s) => x0 + s > bounds.x0 && x0 < bounds.x1 && z0 + s > bounds.z0 && z0 < bounds.z1;

  function build(x0, z0, size, cell, skirt, hole) {
    const n = Math.round(size / cell), nv = n + 1, cnt = nv * nv;
    const X = new Float32Array(cnt), Z = new Float32Array(cnt), H = new Float32Array(cnt), Lc = new Float32Array(cnt), PH = new Float32Array(cnt), CP = new Float32Array(cnt);
    let any = false;
    for (let j = 0; j < nv; j++) for (let i = 0; i < nv; i++) {
      const k = j * nv + i, edge = i === 0 || j === 0 || i === n || j === n;
      const gi = Math.round(x0 / cell) + i, gj = Math.round(z0 / cell) + j;
      const x = x0 + i * cell + (edge ? 0 : (hash2(gi, gj) - 0.5) * cell * 0.44), z = z0 + j * cell + (edge ? 0 : (hash2(gj + 77, gi) - 0.5) * cell * 0.44);
      provider.eval(x, z, o);
      X[k] = x; Z[k] = z; H[k] = o.h; Lc[k] = o.l; PH[k] = o.ph; CP[k] = o.cape;
      if (o.h > provider.sea + 0.05) any = true;
    }
    if (!any) return null;
    const pos = [], col = [], av = {};
    const tri = (a, b, c, jit) => {
      av.h = (H[a] + H[b] + H[c]) / 3; av.l = Math.min(Lc[a], Lc[b], Lc[c]); av.ph = (PH[a] + PH[b] + PH[c]) / 3; av.cape = Math.max(CP[a], CP[b], CP[c]);
      provider.color(av, (X[a] + X[b] + X[c]) / 3, (Z[a] + Z[b] + Z[c]) / 3, tmp);
      for (const v of [a, b, c]) { pos.push(X[v], H[v], Z[v]); col.push(tmp.r * jit, tmp.g * jit, tmp.b * jit); }
      return [tmp.r * jit, tmp.g * jit, tmp.b * jit];
    };
    const cellCol = new Array(n * n);
    for (let j = 0; j < n; j++) for (let i = 0; i < n; i++) {
      if (hole && hole(x0 + (i + 0.5) * cell, z0 + (j + 0.5) * cell)) continue;
      const a = j * nv + i, b = a + 1, c = a + nv, d = c + 1, jit = 0.93 + hash2(i + Math.round(x0), j + Math.round(z0)) * 0.1;
      if ((i + j) % 2 === 0) { cellCol[j * n + i] = tri(a, c, b, jit); tri(b, c, d, jit); } else { cellCol[j * n + i] = tri(a, c, d, jit); tri(a, d, b, jit); }
    }
    // Schürze gegen Risse zwischen Detailstufen
    const sk = (a, b, cc) => {
      if (!cc) return;
      pos.push(X[a], H[a], Z[a], X[b], H[b], Z[b], X[b], H[b] - skirt, Z[b], X[a], H[a], Z[a], X[b], H[b] - skirt, Z[b], X[a], H[a] - skirt, Z[a]);
      for (let q = 0; q < 6; q++) col.push(cc[0], cc[1], cc[2]);
    };
    for (let i = 0; i < n; i++) {
      sk(i, i + 1, cellCol[i]); sk(n * nv + i + 1, n * nv + i, cellCol[(n - 1) * n + i]);
      sk((i + 1) * nv, i * nv, cellCol[i * n]); sk(i * nv + n, (i + 1) * nv + n, cellCol[i * n + n - 1]);
    }
    if (!pos.length) return null;
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
    g.setAttribute('color', new THREE.Float32BufferAttribute(col, 3));
    g.computeVertexNormals();
    const m = new THREE.Mesh(g, material); m.receiveShadow = true;
    return m;
  }
  const drop = (rec) => { if (rec?.mesh) { group.remove(rec.mesh); rec.mesh.geometry.dispose(); rec.mesh = null; } };
  const nearBuilt = (i, j) => { const r = nearMap.get(`${i},${j}`); return !!(r && r.built); };

  function buildNear(i, j, lod) {
    const key = `${i},${j}`, rec = nearMap.get(key) || { built: false };
    drop(rec);
    const c = lod === 0 ? cfg.c0 : cfg.c1;
    rec.mesh = build(i * NEAR, j * NEAR, NEAR, c, 2.5, null);
    if (rec.mesh) group.add(rec.mesh);
    rec.lod = lod; rec.built = true; rec.queued = false;
    nearMap.set(key, rec);
    markFar(i, j);
  }
  function buildFar(fi, fj) {
    const key = `${fi},${fj}`, rec = farMap.get(key) || {};
    drop(rec);
    const hole = (x, z) => nearBuilt(Math.floor(x / NEAR), Math.floor(z / NEAR));
    rec.mesh = build(fi * FAR, fj * FAR, FAR, fineCell || FAR_CELL, 5, fineCell ? null : hole);
    if (rec.mesh) group.add(rec.mesh);
    rec.queued = false; rec.built = true;
    farMap.set(key, rec);
  }
  function markFar(i, j) {
    const fi = Math.floor(i * NEAR / FAR), fj = Math.floor(j * NEAR / FAR), rec = farMap.get(`${fi},${fj}`);
    if (rec && !rec.queued) { rec.queued = true; queue.push({ far: true, fi, fj, pr: 5 }); }
  }

  // Gewünschte Kacheln um (fx, fz): fein nahe der Figur, grob weiter weg; Rest als große Kacheln
  function update(fx, fz) {
    const ci = Math.floor(fx / NEAR), cj = Math.floor(fz / NEAR);
    const k = `${ci},${cj}`;
    if (k === lastKey) return;
    lastKey = k; cx0 = fx; cz0 = fz;
    if (fineCell) {          // Karte: nur große, überall gleich feine Kacheln, die Mitte zuerst
      for (let fj = Math.floor(bounds.z0 / FAR); fj <= Math.floor(bounds.z1 / FAR); fj++) for (let fi = Math.floor(bounds.x0 / FAR); fi <= Math.floor(bounds.x1 / FAR); fi++) {
        const key2 = `${fi},${fj}`;
        if (!farMap.has(key2)) { farMap.set(key2, { queued: true }); queue.push({ far: true, fi, fj, pr: Math.hypot((fi + 0.5) * FAR - fx, (fj + 0.5) * FAR - fz) }); }
      }
      queue.sort((a, b) => a.pr - b.pr);
      return;
    }
    const want = new Map();
    for (let dj = -cfg.r1; dj <= cfg.r1; dj++) for (let di = -cfg.r1; di <= cfg.r1; di++) {
      const i = ci + di, j = cj + dj;
      if (!inBounds(i * NEAR, j * NEAR, NEAR)) continue;
      want.set(`${i},${j}`, { i, j, lod: Math.max(Math.abs(di), Math.abs(dj)) <= cfg.r0 ? 0 : 1, d: Math.max(Math.abs(di), Math.abs(dj)) });
    }
    for (const [key, rec] of [...nearMap]) {
      if (!want.has(key)) { const [i, j] = key.split(',').map(Number); drop(rec); nearMap.delete(key); markFar(i, j); }
    }
    queue = queue.filter((q) => q.far || want.has(`${q.i},${q.j}`));
    for (const [key, w] of want) {
      const rec = nearMap.get(key);
      if ((!rec || rec.lod !== w.lod) && !(rec && rec.queued)) {
        if (!rec) nearMap.set(key, { built: false, queued: true, lod: -1 }); else rec.queued = true;
        queue.push({ far: false, i: w.i, j: w.j, lod: w.lod, pr: w.lod * 10 + w.d });
      }
    }
    for (let fj = Math.floor(bounds.z0 / FAR); fj <= Math.floor(bounds.z1 / FAR); fj++) for (let fi = Math.floor(bounds.x0 / FAR); fi <= Math.floor(bounds.x1 / FAR); fi++) {
      const key2 = `${fi},${fj}`;
      if (!farMap.has(key2)) { farMap.set(key2, { queued: true }); queue.push({ far: true, fi, fj, pr: 50 }); }
    }
    queue.sort((a, b) => a.pr - b.pr);
  }
  function step(maxMs) {
    const t0 = performance.now();
    while (queue.length && !disposed) {
      const q = queue.shift();
      if (q.far) buildFar(q.fi, q.fj); else buildNear(q.i, q.j, q.lod);
      if (performance.now() - t0 > maxMs) break;
    }
  }
  // C6: nur die Kacheln neu aufbauen, die von geänderten Wegabschnitten (Strecken x1,z1 → x2,z2, Welt) im Abstand `margin` berührt werden.
  // Kacheln weiter weg als `radius` um (fx, fz) bleiben unberührt (werden beim Näherkommen ohnehin frisch gebaut).
  function invalidateAlong(segments, margin, fx, fz, radius) {
    const hit = new Set();
    for (const s of segments) {
      const x0 = Math.min(s.x1, s.x2) - margin, x1 = Math.max(s.x1, s.x2) + margin, z0 = Math.min(s.z1, s.z2) - margin, z1 = Math.max(s.z1, s.z2) + margin;
      for (let i = Math.floor(x0 / NEAR); i <= Math.floor(x1 / NEAR); i++) for (let j = Math.floor(z0 / NEAR); j <= Math.floor(z1 / NEAR); j++) hit.add(`${i},${j}`);
    }
    let any = false;
    // grobe Kacheln (weit weg) ebenfalls, sonst bleibt dort das alte Gelände stehen und es entsteht eine Wand an der Grenze zu den feinen Kacheln
    const hitFar = new Set();
    for (const s of segments) {
      const x0 = Math.min(s.x1, s.x2) - margin, x1 = Math.max(s.x1, s.x2) + margin, z0 = Math.min(s.z1, s.z2) - margin, z1 = Math.max(s.z1, s.z2) + margin;
      for (let i = Math.floor(x0 / FAR); i <= Math.floor(x1 / FAR); i++) for (let j = Math.floor(z0 / FAR); j <= Math.floor(z1 / FAR); j++) hitFar.add(`${i},${j}`);
    }
    for (const key of hitFar) {
      const rec = farMap.get(key);
      if (!rec || !rec.built || rec.queued) continue;
      const [i, j] = key.split(',').map(Number), d = Math.hypot((i + 0.5) * FAR - fx, (j + 0.5) * FAR - fz);
      if (d > radius * 3) continue;
      rec.queued = true; any = true; queue.push({ far: true, fi: i, fj: j, pr: 20 + d / 10 });
    }
    for (const key of hit) {
      const rec = nearMap.get(key);
      if (!rec || !rec.built || rec.queued) continue;
      const [i, j] = key.split(',').map(Number), mx = (i + 0.5) * NEAR, mz = (j + 0.5) * NEAR, d = Math.hypot(mx - fx, mz - fz);
      if (d > radius + NEAR * 0.7) continue;
      rec.queued = true; any = true; queue.push({ far: false, i, j, lod: rec.lod, pr: d / 10 });
    }
    if (any) queue.sort((a, b) => a.pr - b.pr);
    return any;
  }
  // Kacheln nahe der Figur neu aufbauen (z. B. wenn sich die Höhen des Wegs ändern, follow_incline)
  function invalidate(x, z, radius) {
    for (const [key, rec] of nearMap) {
      if (!rec.built || rec.queued) continue;
      const [i, j] = key.split(',').map(Number), mx = (i + 0.5) * NEAR, mz = (j + 0.5) * NEAR;
      if (Math.hypot(mx - x, mz - z) < radius + NEAR * 0.7) { rec.queued = true; queue.push({ far: false, i, j, lod: rec.lod, pr: Math.hypot(mx - x, mz - z) / 10 }); }
    }
    queue.sort((a, b) => a.pr - b.pr);
  }
  return {
    group, update, step, invalidate, invalidateAlong,
    flush() { step(1e9); },
    pending: () => queue.length,
    dispose() { disposed = true; for (const r of nearMap.values()) drop(r); for (const r of farMap.values()) drop(r); material.dispose(); parent.remove(group); },
  };
}

// ------------------------------------------------------------------ Weg-Band
export function createRibbon(model, parent, { width = 3.6, colA = 0xedc88a, colB = 0xc79a5c, lift = 0.03, segLen = 48 } = {}) {
  const group = new THREE.Group(); parent.add(group);
  const material = new THREE.MeshLambertMaterial({ vertexColors: true, polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -2 });
  const ca = new THREE.Color(colA), cb = new THREE.Color(colB), w = width / 2;
  const first = model.closed ? 0 : model.ext, last = model.closed ? model.count : model.count - 1 - model.ext;
  const segs = [];
  for (let a = first; a < last; a += segLen) segs.push({ a, b: Math.min(a + segLen, last), mesh: null });
  const wrap = (i) => (model.closed ? i % model.count : Math.min(i, model.count - 1));
  function build(seg) {
    const n = seg.b - seg.a + 1;
    let g = seg.mesh?.geometry;
    if (!g) {
      g = new THREE.BufferGeometry();
      const idx = [];
      for (let k = 1; k < n; k++) for (let j = 0; j < 3; j++) { const a = (k - 1) * 4 + j, b = k * 4 + j; idx.push(a, b, a + 1, a + 1, b, b + 1); }
      g.setIndex(idx);
      g.setAttribute('position', new THREE.BufferAttribute(new Float32Array(n * 12), 3));
      const col = new Float32Array(n * 12);
      for (let k = 0; k < n; k++) {
        const jit = 0.94 + 0.1 * hash2(seg.a + k, 7);
        [[cb], [ca], [ca], [cb]].forEach(([c], q) => { const o = (k * 4 + q) * 3; col[o] = c.r * jit; col[o + 1] = c.g * jit; col[o + 2] = c.b * jit; });
      }
      g.setAttribute('color', new THREE.BufferAttribute(col, 3));
    }
    const p = g.attributes.position.array;
    for (let k = 0; k < n; k++) {
      const i = wrap(seg.a + k), x = model.xs[i], y = model.ys[i], h = model.hs[i] + lift;
      const nx = -model.ty[i], ny = model.tx[i];                   // links (Kurs) → Welt (nx, −ny)
      [-w, -w * 0.45, w * 0.45, w].forEach((off, q) => { const o = (k * 4 + q) * 3; p[o] = x + nx * off; p[o + 1] = h; p[o + 2] = -(y + ny * off); });
    }
    g.attributes.position.needsUpdate = true;
    g.computeVertexNormals();
    const nrm = g.attributes.normal;
    const flip = nrm.getY(0) < 0;          // Windungsrichtung prüfen: Normalen müssen nach oben zeigen
    if (flip) { const ix = g.index.array; for (let q = 0; q < ix.length; q += 3) { const t = ix[q + 1]; ix[q + 1] = ix[q + 2]; ix[q + 2] = t; } g.index.needsUpdate = true; g.computeVertexNormals(); }
    g.computeBoundingSphere();
    if (!seg.mesh) { seg.mesh = new THREE.Mesh(g, material); seg.mesh.receiveShadow = true; seg.mesh.frustumCulled = true; group.add(seg.mesh); }
  }
  segs.forEach(build);
  return {
    group,
    // Teile des Bands neu berechnen, die den Abtastbereich [i0, i1] berühren
    rebuild(i0, i1) {
      const n = model.count, shifts = model.closed ? [-n, 0, n] : [0];
      for (const s of segs) if (shifts.some((sh) => s.b >= i0 + sh && s.a <= i1 + sh)) build(s);
    },
    dispose() { for (const s of segs) s.mesh?.geometry.dispose(); material.dispose(); parent.remove(group); },
  };
}
