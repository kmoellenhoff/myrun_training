// Höhenausgleich („Weg folgt Band“): langes Bergauf-Workout mit den echten Modulen (Wegenetz, Live-Höhen, Korridor, Gelände) simulieren.
// Misst je Inselkurs und Steigung: größte Zusatzhöhe des Wegs über dem natürlichen Gelände, Kamerahöhe über Grund, größte Geländeneigung
// quer zum Weg (Steilwand) und die Abweichung der dargestellten Steigung vom Band. Aufruf (siehe test_hoehe.py):
//   node hoehe_probe.mjs courses.json [assert|report]
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { buildScene, walkRoute } from './weggabel_gelaende_check.mjs';

const PROFILES = { bergauf8: () => 8, bergauf10: () => 10, intervall: (d) => ((d % 1000) < 300 ? 9 : 1), flach: () => 0 };
const MAX_EXTRA_M = 90 + 3;      // Zusatzhöhe (Weg minus natürliches Gelände) höchstens MAX_DISPLAY_RANGE_M plus Wegbett/Rundung
const FORK_FREE_M = 450;        // Wand/Steigung nur dort messen, wo kein Knoten (Weggabel, Steg, Stadion) näher als so viele Meter an der Figur liegt (Knotenrampen)
const WALL_REACH_M = 60;        // Quermessung ±60 m: der Korridor stützt den Weg dort; weiter weg liegen Nachbarwege mit eigener Höhe
// Vulkaninsel: Serpentinen – benachbarte Wegschenkel liegen nur ~55 m auseinander und (bei Anstieg) auf verschiedener Höhe; die Wand ist dort Streckengeometrie
const WALL_EXEMPT = new Set(['vulkaninsel_follow']);
const MAX_WALL_DEG = 60;         // zusätzliche Geländeneigung durch den Korridor (gegenüber dem natürlichen Gelände) höchstens: keine Steilwand
const KNEE_M = 45;               // unterhalb dieser Zusatzhöhe soll die dargestellte Steigung dem Band entsprechen (Obergrenze greift noch nicht)
const MAX_DEV_PP = 1.6;          // Abweichung der dargestellten Steigung vom Band, Mittel über 100 m (Prozentpunkte)

export function measureRoute(course, route, profile) {
  const S = buildScene(course), N = buildScene(course);
  const nodeAt = (id, off, e) => Math.min(off, e.len - off);      // N: nie angehoben = natürliches Gelände (Korridor über flachen Wegen)
  const g = {}, put = (u) => { const o = { x: 0, y: 0, z: 0, set(x, y, z) { this.x = x; this.y = y; this.z = z; return this; } }; S.track.positionAt(u, o); return o; };
  const r = { extra: -1e9, camera: 1e9, wall: 0, slopeDev: 0, atCap: 0, ys: [], us: [], ex: [], free: [], n: 0 };
  const nGround = {};
  let nextScan = 0, rebased = false;      // nach Steg/Überfahrt setzt live_network die Höhe neu auf (offset): dort Steigungsvergleich nicht sinnvoll
  walkRoute(S, route.edges, profile, (dist, k, starts, off, e) => {
    if (e.data.deck || e.data.ferry) { rebased = true; r.ys.push(NaN); r.us.push(dist); r.ex.push(NaN); r.free.push(false); return; }
    const free = !rebased && nodeAt(e.id, off, e) >= FORK_FREE_M && !(S.course.scenery.stadium && (S.course.scenery.stadium.edges.includes(e.id) || S.course.scenery.stadium.loop_edge === e.id));
    const f = put(dist), b = put(dist - 7.6);
    N.provider.eval(f.x, f.z, g); const nat = g.h;
    r.extra = Math.max(r.extra, f.y - nat);
    S.provider.eval(b.x, b.z, g); r.camera = Math.min(r.camera, b.y + 3.2 - g.h);
    r.ys.push(f.y); r.us.push(dist); r.ex.push(f.y - S.model.baseY); r.free.push(free); r.n++;
    if (dist >= nextScan && free) {      // quer zum Weg: Geländeneigung (m Höhe je m) auf ±260 m in 4-m-Schritten
      nextScan = dist + 120;
      const t = put(dist + 4), dx = t.x - f.x, dz = t.z - f.z, L = Math.hypot(dx, dz) || 1, nx = -dz / L, nz = dx / L;
      let prev = null;
      for (let s = -WALL_REACH_M; s <= WALL_REACH_M; s += 4) {
        S.provider.eval(f.x + nx * s, f.z + nz * s, g); const hS = g.h;
        N.provider.eval(f.x + nx * s, f.z + nz * s, nGround); const hN = nGround.h;
        if (prev != null && Math.abs(s) > 3 && Math.abs(prev.s) > 3) { const w = (Math.atan(Math.abs(hS - prev.hS) / 4) - Math.atan(Math.abs(hN - prev.hN) / 4)) * 180 / Math.PI; if (w > r.wall) { r.wall = w; r.wallAt = `${e.id} @${dist.toFixed(0)} m s=${s} extra=${(f.y - nat).toFixed(1)}`; } }
        prev = { s, hS, hN };
      }
    }
  });
  // dargestellte Steigung gegen Bandsteigung über 100 m (Fenster, die sich vollständig auf einer Route ohne Steg/Überfahrt befinden)
  const win = 100;
  for (let i = 0; i < r.us.length; i++) {
    const j = r.us.findIndex((u) => u >= r.us[i] + win);
    if (j < 0) break;
    if (Math.abs(r.us[j] - r.us[i] - win) > 1.5 || !(r.free[i] && r.free[j]) || r.free.slice(i, j + 1).includes(false)) continue;
    if (Math.max(r.ex[i], r.ex[j]) < KNEE_M) { /* unterhalb der Obergrenze */ } else { r.atCap += 1; continue; }
    let bandSum = 0; for (let q = 0; q < 10; q++) bandSum += profile(r.us[i] + (q + 0.5) * win / 10);
    const real = bandSum / 10 / 100, band = S.model.factor * real, shown = (r.ys[j] - r.ys[i]) / (r.us[j] - r.us[i]);
    // erlaubt: zwischen echter Bandsteigung (anhaltende Steigung, ~1×) und voller Überhöhung (model.factor), je ±Relaxation (Abweichung = Abstand außerhalb dieses Bereichs)
    const dev = Math.max(0, Math.min(real, band) - shown, shown - Math.max(real, band));
    if (dev > r.slopeDev) { r.slopeDev = dev; r.devAt = `${r.us[i].toFixed(0)} m (Band ${(band * 100).toFixed(1)} %, dargestellt ${(shown * 100).toFixed(1)} %, Zusatzhöhe ${r.ex[i].toFixed(0)} m)`; }      // nur Fenster unterhalb der Obergrenze
  }
  // Länge der sichtbaren Steigung: Strecke ab Start, bis zu der die dargestellte Steigung (Mittel über 100 m) zusammenhängend ≥ 5 % bleibt (bis zum ersten Steg/Knoten)
  r.visible = 0;
  for (let i = 0; i < r.us.length; i++) {
    const j = r.us.findIndex((u) => u >= r.us[i] + win);
    if (j < 0 || !Number.isFinite(r.ys[i]) || !Number.isFinite(r.ys[j])) break;
    if ((r.ys[j] - r.ys[i]) / (r.us[j] - r.us[i]) >= 0.05) r.visible = r.us[j]; else if (r.us[i] > 150) break;
  }
  return r;
}

const courses = JSON.parse(readFileSync(process.argv[2], 'utf8')), mode = process.argv[3] || 'report';
const rows = [], bad = [];
for (const [cid, course] of Object.entries(courses)) {
  const route = course.network.routes.reduce((a, b) => (b.edges.length > a.edges.length ? b : a));
  for (const [pn, profile] of Object.entries(PROFILES)) {
    const r = measureRoute(course, route, profile);
    rows.push({ course: cid, profil: pn, route: route.id, extra_m: +r.extra.toFixed(1), kamera_m: +r.camera.toFixed(2), wand_grad: +r.wall.toFixed(1), steigung_abw_pp: +(r.slopeDev * 100).toFixed(1), fenster_an_grenze: r.atCap, sichtbar_m: Math.round(r.visible), wand_ort: r.wallAt, abw_ort: r.devAt });
    if (r.extra > MAX_EXTRA_M) bad.push(`${cid} ${pn}: Zusatzhöhe ${r.extra.toFixed(1)} m`);
    if (r.camera < 1.0) bad.push(`${cid} ${pn}: Kamera ${r.camera.toFixed(2)} m über Grund`);
    if (r.slopeDev * 100 > MAX_DEV_PP) bad.push(`${cid} ${pn}: Steigungsabweichung ${(r.slopeDev * 100).toFixed(1)} Pp`);
    if (r.wall > MAX_WALL_DEG && !WALL_EXEMPT.has(cid)) bad.push(`${cid} ${pn}: Geländewand ${r.wall.toFixed(1)}°`);
  }
}
console.log(JSON.stringify(rows, null, 1));
if (mode === 'assert') { assert.equal(bad.length, 0, bad.join('\n')); console.log('hoehe ok'); }
