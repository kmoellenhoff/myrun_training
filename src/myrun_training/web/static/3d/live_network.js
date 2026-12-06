import { baseEdgeId } from './edge-id.js';
// Reine Anzeige: Höhen der tatsächlich gewählten Kanten und feste Bauwerke verbinden.
import { stadiumDistance, PLATEAU_CORE_M } from './live_terrain.js';
import { createHeightRelaxer } from './hoehenausgleich.js';      // Höhenausgleich: die aufsummierte Weghöhe zieht sich zur Grundhöhe zurück

export function createLiveNetwork({ net, model, stadiumData, onPlateau = () => {} }) {
  const dirty = new Map(), n = model.count, defStart = new Map();
  let acc = 0;
  for (const id of net.data.default_route) { defStart.set(id, acc); acc += net.edges.get(id).len; }
  const relaxer = createHeightRelaxer({ factor: model.factor });
  let ring = null, lastU = null, lastH = 0, slope = 0, stadiumLevel = null, stadiumVisit = false;
  const loopId = stadiumData?.loop_edge;
  const stadiumIds = new Set(stadiumData?.edges || []);
  const loopEdge = net.edges.get(loopId);
  const accessId = loopEdge && [...stadiumIds].find(id => baseEdgeId(id) !== loopId && net.edges.get(id)?.to === loopEdge.from);
  let accessStart = null;
  const inOf = new Map();      // Kanten, die in einem Knoten enden
  for (const e of net.edges.values()) { if (!inOf.has(e.to)) inOf.set(e.to, []); inOf.get(e.to).push(e); }
  // C6: Der Anstieg der Zufahrt endet dort, wo sie die ebene Stadionfläche (Kern) betritt, und der Abstieg des Rückwegs beginnt
  // dort, wo er sie verlässt – sonst läge der Weg am Rand der angehobenen Fläche in einem Graben. Ohne Lage: ganze Kante.
  const site = stadiumData && Number.isFinite(stadiumData.x) && Number.isFinite(stadiumData.y) ? { x: stadiumData.x, y: stadiumData.y, rot: stadiumData.rot || 0 } : null;
  const coreCache = new Map();
  function coreOffset(e, entering) {        // Strecke (m) ab Kantenanfang bis zum Rand des Kerns (entering) bzw. bis zum Verlassen
    if (!site) return entering ? e.len : 0;
    const key = e.id + (entering ? '>' : '<');
    if (coreCache.has(key)) return coreCache.get(key);
    const m = e.model, step = e.len / (m.count - 1);
    let at = entering ? e.len : 0;
    for (let i = 0; i < m.count; i++) {
      const inside = stadiumDistance(site, m.xs[i], -m.ys[i]) <= PLATEAU_CORE_M;
      if (entering ? inside : !inside) { at = i * step; break; }
    }
    if (entering) at = Math.max(at, Math.min(e.len, 30)); else at = Math.min(at, e.len / 2);
    coreCache.set(key, at); return at;
  }
  const fixed = (e) => !!(e.data.deck || e.data.ferry);
  function write(e, i, v) {
    let m = e.model; v = Math.max(model.minY, v);
    if (m.baseModel) { i = m.count - 1 - i; m = m.baseModel; e = net.edges.get(baseEdgeId(e.id)); }
    if (Math.abs(m.hs[i] - v) < 1e-5) return;
    m.hs[i] = v;
    const d = dirty.get(m); dirty.set(m, d ? [Math.min(d[0], i), Math.max(d[1], i)] : [i, i]);
    if (defStart.has(e.id)) {
      // Der Kantenpunkt gilt für alle Wegband-Punkte im halben Kantenabstand um ihn. Ist der Kantenabstand größer als der des
      // Wegbands (z. B. 3 m gegen 2,8 m auf Vulkaninsel und Lagunen-Atoll), bliebe sonst jeder Wegband-Punkt dazwischen veraltet.
      const step = e.len / (m.count - 1), f = model.fracOf(defStart.get(e.id) + i * step), half = Math.max(0.5, 0.5 * step * n / model.length);
      for (let j = Math.ceil(f - half - 1e-9); j <= Math.floor(f + half + 1e-9); j++) {
        const ri = ((j % n) + n) % n;
        model.hs[ri] = v; ring = ring ? [Math.min(ring[0], ri), Math.max(ring[1], ri)] : [ri, ri];
      }
    }
  }
  function setLive({dist, alt, incline}) {
    const segs = net.track.segments(), current = segs.find(s => dist >= s.u0 && dist < s.u1) || segs[segs.length - 1];
    if (!current) return;
    const ce = net.edges.get(current.id), base0 = model.heightOfAlt(0);
    let raw = Math.max(model.minY, base0 + relaxer.step(dist, alt * model.factor));      // Höhenausgleich statt unbegrenzt aufsummierter Höhe
    // Auf festen Kanten (Steg, Überfahrt, Stadionrunde) gilt deren Höhe; der Ausgleich setzt dort neu auf, der Anstieg läuft danach von dieser Höhe weiter
    const rebase = () => { relaxer.rebase(ce.model.at((current.offset || 0) + dist - current.u0).h - base0); raw = Math.max(model.minY, base0 + relaxer.d); };
    if (fixed(ce) || baseEdgeId(ce.id) === loopId) rebase();
    const hNow = raw;
    slope = lastU == null ? (incline || 0) : slope + ((incline || 0) - slope) * 0.5;
    function apply(lo, hi, fn, visited = new Map()) {
      for (const s of segs) {
        if (s.u1 < lo || s.u0 > hi) continue;
        const e = net.edges.get(s.id), m = e.model, step = e.len / (m.count - 1);
        if (fixed(e) || baseEdgeId(e.id) === loopId || (stadiumVisit && e.id === accessId)) continue;
        // Rundungstoleranz EPS: sonst bleibt der letzte Punkt einer Kante (Knoten) wegen 399,99999… statt 400 ungeschrieben auf Grundhöhe,
        // und die Knotenrampe zieht den Weg am Knoten auf 80 m in eine Grube
        const EPS = 1e-6, a = Math.max(0, Math.ceil(((s.offset || 0) + Math.max(lo, s.u0) - s.u0) / step - EPS)), b = Math.min(m.count - 1, Math.floor(((s.offset || 0) + Math.min(hi, s.u1) - s.u0) / step + EPS));
        for (let i = a; i <= b; i++) {
          const base = m.baseModel || m, index = m.baseModel ? m.count - 1 - i : i;
          if (!visited.has(base)) visited.set(base, new Set());
          if (visited.get(base).has(index)) continue;
          visited.get(base).add(index);
          write(e, i, fn(s.u0 + i * step - (s.offset || 0), m.hs[i]));
        }
      }
    }
    if (lastU != null && dist > lastU && dist - lastU < 200) apply(lastU, dist, u => lastH + (hNow - lastH) * (u - lastU) / (dist - lastU));
    else apply(dist - 1, dist + 1, () => hNow);
    const ahead = 150, blend = 300, perM = relaxer.aheadSlope(slope / 100 * model.factor), end = Math.max(model.minY, hNow + ahead * perM);
    const predicted = new Map();
    apply(dist, dist + ahead, u => hNow + (u - dist) * perM, predicted);
    apply(dist + ahead, dist + ahead + blend, (u, h) => end + (h - end) * (u - dist - ahead) / blend, predicted);
    const approaching = segs.find(s => stadiumIds.has(baseEdgeId(s.id)) && s.u1 >= dist && s.u0 <= dist + 450);
    if (!approaching && !stadiumIds.has(baseEdgeId(ce.id))) { stadiumVisit = false; accessStart = null; }
    if (approaching && !stadiumVisit) {
      const e = net.edges.get(approaching.id);
      const level = baseEdgeId(e.id) === loopId ? hNow : e.model.hs[e.model.count - 1];
      // Die Vorausschau darf ihr Niveau bis zum tatsächlichen Betreten der
      // Stadionzufahrt korrigieren; erst dort wird es für den Besuch fixiert.
      if (stadiumLevel == null || Math.abs(level - stadiumLevel) >= 1e-5) {
        stadiumLevel = level; onPlateau(stadiumLevel);
        const loop = net.edges.get(loopId);
        if (loop) for (let i = 0; i < loop.model.count; i++) write(loop, i, stadiumLevel);
      }
      if (stadiumIds.has(baseEdgeId(ce.id))) {
        stadiumVisit = true;
        if (ce.id === accessId) {
          const previous = segs.find(s => Math.abs(s.u1 - current.u0) < 0.01);
          const pm = previous && net.edges.get(previous.id).model;
          accessStart = pm ? pm.hs[pm.count - 1] : ce.model.hs[0];
        }
      }
    }
    // Knoten angrenzender Kanten: Rampen laufen über die jeweils äußeren 80 m aus; bei großem Höhenunterschied (Höhenausgleich bis ~72 m)
    // länger (6 m je m Höhe, höchstens 450 m), damit Weg und Abzweig am Knoten keine Steilwand bilden.
    const rampSpan = (delta) => Math.min(450, Math.max(80, 6 * Math.abs(delta)));
    function ramp(e, fromStart, target) {
      const m = e.model, endIndex = fromStart ? 0 : m.count - 1, delta = target - m.hs[endIndex];
      if (Math.abs(delta) < 1e-5) return;
      const hold = stadiumIds.has(baseEdgeId(e.id)) && fromStart ? coreOffset(e, false) : 0;      // C6: auf der Stadionfläche bleibt der Weg auf Stadionebene
      for (let i = 0; i < m.count; i++) {
        const d = (fromStart ? i : m.count - 1 - i) * e.len / (m.count - 1);
        const span = Math.min(rampSpan(delta), e.len / 2);
        if (d >= hold + span) continue;
        const t = Math.max(0, d - hold) / span, weight = 1 - t * t * (3 - 2 * t);
        write(e, i, m.hs[i] + delta * weight);
      }
    }
    const trackIds = new Set(segs.map((s) => baseEdgeId(s.id)));
    const futureIds = new Set(segs.filter(s => s.u1 >= dist).map(s => s.id));
    const opposite = e => e.data.reverse_of || e.id + '~r';
    for (let j = 0; j + 1 < segs.length; j++) {
      const a = net.edges.get(segs[j].id), b = net.edges.get(segs[j + 1].id);
      // Ein Wenden mitten auf dem Weg ist kein Knoten und benötigt keine Knotenrampe.
      if (baseEdgeId(a.id) === baseEdgeId(b.id) || Math.abs((segs[j].offset || 0) + segs[j].u1 - segs[j].u0 - a.len) > 0.01 || (segs[j + 1].offset || 0) > 0.01) continue;
      if (segs[j].u1 < dist - 200 || segs[j].u1 > dist + 450) continue;
      // Alte und kommende Knotenrampe dürfen nach einer Wendung nicht dieselbe Kante gegensätzlich verändern.
      if (segs[j].u1 < dist && (futureIds.has(opposite(a)) || futureIds.has(opposite(b)))) continue;
      const af = fixed(a) || baseEdgeId(a.id) === loopId, bf = fixed(b) || baseEdgeId(b.id) === loopId;
      if (af && bf) continue;
      const ah = a.model.hs[a.model.count - 1], bh = b.model.hs[0];
      const target = af ? ah : bf ? bh : ah;
      if (!af) ramp(a, false, target);
      if (!bf) ramp(b, true, target);
      // C6: nicht gewählte Abzweige am Knoten schließen auf die Knotenhöhe an (sonst läge der Abzweig als Sprung im angehobenen Gelände)
      const ramped = new Set(trackIds);
      for (const id of net.out.get(a.to) || []) {
        const o = net.edges.get(id);
        if (!ramped.has(baseEdgeId(id)) && !fixed(o) && baseEdgeId(id) !== loopId) { ramp(o, true, target); ramped.add(baseEdgeId(id)); }
      }
      for (const o of inOf.get(a.to) || []) if (!ramped.has(baseEdgeId(o.id)) && !fixed(o) && baseEdgeId(o.id) !== loopId) { ramp(o, false, target); ramped.add(baseEdgeId(o.id)); }
    }
    if (stadiumVisit && accessStart != null) {
      const e = net.edges.get(accessId), m = e.model, endFrac = coreOffset(e, true) / e.len;
      for (let i = 0; i < m.count; i++) {
        const t = Math.min(1, i / (m.count - 1) / endFrac), w = t * t * (3 - 2 * t);
        write(e, i, accessStart + (stadiumLevel - accessStart) * w);
      }
    }
    if (ce.id === accessId && stadiumVisit) rebase();
    lastU = dist; lastH = raw;
  }
  return { setLive, dirty, get ring() { return ring; }, clearDirty() { dirty.clear(); ring = null; }, get stadiumLevel() { return stadiumLevel; } };
}
