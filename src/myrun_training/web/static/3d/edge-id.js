// Gegenrichtungen besitzen dieselbe physische Kante.
export const baseEdgeId = (id) => typeof id === 'string' && id.endsWith('~r') ? id.slice(0, -2) : id;

// Eine schreibbare gespiegelte Sicht: Höhenänderungen gelten unmittelbar auch für die Hinkante.
export function reverseEdgeModel(base, id) {
  const n = base.count;
  const view = (array, sign = 1) => new Proxy({}, {
    get(_target, key) { if (key === 'length') return n; const i = Number(key); return Number.isInteger(i) && i >= 0 && i < n ? sign * array[n - 1 - i] : undefined; },
    set(_target, key, value) { const i = Number(key); if (Number.isInteger(i) && i >= 0 && i < n) array[n - 1 - i] = sign * value; return true; },
  });
  return { ...base, id, baseModel: base, xs: view(base.xs), ys: view(base.ys), hs: view(base.hs), tx: view(base.tx, -1), ty: view(base.ty, -1),
    at(offset, out = {}) { base.at(base.length - offset, out); out.tx = -out.tx; out.ty = -out.ty; return out; } };
}
