// Strecke ablaufen: Tempo über die App (Tasten ±0,5 km/h und Schnellwahl 10/12/15 km/h mit Pace).
// Nur Bedienelemente; gesendet wird serverseitig über SafetyGuard (Grenzen, Phase-0-Sperre kappen). Die Knöpfe über der
// wirksamen Grenze sind deaktiviert, die Grenze erzwingt aber der Server.
import { api } from './api.js';
import { ctx } from './ctx.js';
import { h, num, pace } from './util.js';

export const WALK_STEP_KMH = 0.5;
export const WALK_QUICK_KMH = [10, 12, 15];
const MIN_KMH = 0.3;     // Näherung für „Band läuft“ (Server prüft selbst)

export function walkSpeedState(s) {
  const cw = s && s.course_walk;
  if (!cw) return null;
  const t = s.telemetry || {};
  const cur = t.speed_set_kmh;
  const limit = Number.isFinite(cw.speed_limit_kmh) ? cw.speed_limit_kmh : null;
  const minKmh = s.limits && Number.isFinite(s.limits.min_speed_kmh) ? s.limits.min_speed_kmh : 0.5;
  const running = s.state === 'running' && (t.speed_meas_kmh || 0) > MIN_KMH;
  const ergOn = s.erg_enabled !== false;
  const base = running && ergOn && !s.connection_lost;
  return {
    limit, source: cw.speed_limit_source || '', cur, base,
    why: !ergOn ? 'ERG aus – Tempo nur an der Konsole' : (s.state !== 'running' ? 'nur bei laufendem Training' : (!running ? 'nur bei laufendem Band' : '')),
    down: base && Number.isFinite(cur) && cur - WALK_STEP_KMH >= minKmh - 1e-9,
    up: base && Number.isFinite(cur) && (limit == null || cur + WALK_STEP_KMH <= limit + 1e-9),
    quick: WALK_QUICK_KMH.map((v) => ({ v, ok: base && (limit == null || v <= limit + 1e-9) })),
  };
}

export function createWalkSpeed({ compact = false, idPrefix = 'walk', stack = false } = {}) {
  let busy = false;
  const note = h('p', { class: 'muted', id: idPrefix + '-speed-note', role: 'status', style: compact ? 'margin:2px 0 0' : '' });
  const cls = compact ? 'btn small' : 'btn';
  const send = async (body) => {
    if (busy) return;
    busy = true; update(ctx.snap);
    try { const snap = await api.setWalkSpeed(body); if (snap && snap.state) ctx.setSnap(snap); }
    catch (e) { ctx.notify(e.message, 'error'); }
    finally { busy = false; update(ctx.snap); }
  };
  const minus = h('button', { class: cls, type: 'button', id: idPrefix + '-speed-minus', 'aria-label': 'Tempo minus 0,5 km/h', onclick: () => send({ delta_kmh: -WALK_STEP_KMH }) }, compact ? '−0,5' : 'Tempo −0,5');
  const plus = h('button', { class: cls, type: 'button', id: idPrefix + '-speed-plus', 'aria-label': 'Tempo plus 0,5 km/h', onclick: () => send({ delta_kmh: WALK_STEP_KMH }) }, compact ? '+0,5' : 'Tempo +0,5');
  const quick = WALK_QUICK_KMH.map((v) => h('button', { class: cls, type: 'button', title: `${v} km/h · ${pace(v)} min/km`, id: `${idPrefix}-speed-${v}`, 'data-kmh': String(v), onclick: () => send({ speed_kmh: v }) }, compact ? `${v} · ${pace(v)}` : `${v} km/h · ${pace(v)} min/km`));
  if (stack) { minus.style.gridColumn = plus.style.gridColumn = 'span 3'; quick.forEach((b) => { b.style.gridColumn = 'span 2'; b.style.padding = '2px 1px'; }); }      // 3D-Tafel: zwei Zeilen
  const row = (kids) => h('div', { class: 'row', style: 'display:flex;flex-wrap:wrap;gap:6px;margin:4px 0' + (stack ? ';display:grid;grid-template-columns:repeat(6,1fr);margin:0' : compact ? ';flex-wrap:nowrap;justify-content:center;margin:0' : '') }, ...kids);
  const el = compact
    ? h('div', { class: 'walk-speed', 'aria-label': 'Tempo per App' }, stack ? row([minus, plus, ...quick]) : row([minus, plus, ...quick]), note)      // 3D: Spalte am Rand bzw. eine Zeile (min/km je Knopf)
    : h('div', { class: 'walk-speed', 'aria-label': 'Tempo per App' }, row([minus, plus]), row(quick), note);
  function update(s) {
    const st = walkSpeedState(s);
    if (!st) { el.classList.add('hidden'); return; }
    el.classList.remove('hidden');
    minus.disabled = busy || !st.down;
    plus.disabled = busy || !st.up;
    let over = false;
    quick.forEach((b, i) => { const q = st.quick[i]; b.disabled = busy || !q.ok; if (st.base && !q.ok) over = true; });
    if (!st.base) note.textContent = st.why;
    else if (over || (!st.up && st.limit != null)) note.textContent = `Grenze ${num(st.limit)} km/h – ${st.source}`;
    else note.textContent = '';
    note.classList.toggle('hidden', !note.textContent);
  }
  return { el, update };
}
