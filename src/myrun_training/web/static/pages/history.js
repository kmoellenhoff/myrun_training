// Historie: Liste je Nutzer, Details mit Diagramm, Runden, Alarme, CSV.
import { api } from '../api.js';
import { ctx } from '../ctx.js';
import { runChart, legend } from '../chart.js';
import { h, clear, num, dur, km, dateTime, store } from '../util.js';

const OUTCOME = { finished: 'beendet', aborted: 'abgebrochen' };

function parseCsv(text) {
  const lines = text.trim().split(/\r?\n/);
  const head = lines.shift().split(',');
  const col = (n) => head.indexOf(n);
  const idx = { t: col('elapsed_s'), set: col('speed_set_kmh'), meas: col('speed_meas_kmh'), inc: col('incline_set_pct'), incm: col('incline_meas_pct'), hr: col('hr_bpm') };
  const out = { x: [], speed_set: [], speed_meas: [], incline: [], hr: [] };
  const val = (cells, i) => { if (i < 0) return null; const v = parseFloat(cells[i]); return Number.isFinite(v) ? v : null; };
  for (const ln of lines) {
    const c = ln.split(',');
    const t = val(c, idx.t);
    if (t == null) continue;
    out.x.push(t / 60);
    out.speed_set.push(val(c, idx.set)); out.speed_meas.push(val(c, idx.meas));
    const im = val(c, idx.incm);
    out.incline.push(im != null ? im : val(c, idx.inc)); out.hr.push(val(c, idx.hr));
  }
  return out;
}

export async function mount(view, { args }) {
  let [userId, runId] = args;
  let users = [];
  try { users = await api.users(); } catch (e) { ctx.notify(e.message, 'error'); }
  if (!userId) userId = store('myrun.user') || '';
  if (!users.some((u) => u.id === userId)) userId = users[0] ? users[0].id : '';
  const name = (id) => (users.find((u) => u.id === id) || { name: id }).name;
  let chart = null;

  if (runId) { await detail(); return { destroy() { if (chart) chart.destroy(); } }; }

  const sel = h('select', { 'aria-label': 'Nutzer' }, users.map((u) => h('option', { value: u.id }, u.name)));
  sel.value = userId;
  const list = h('div');
  sel.addEventListener('change', () => { userId = sel.value; store('myrun.user', userId); load(); });
  view.append(h('h1', null, 'Historie'), h('label', null, 'Nutzer'), sel, list);
  async function load() {
    clear(list);
    if (!userId) { list.append(h('p', { class: 'muted' }, 'Kein Nutzer vorhanden.')); return; }
    let runs = [];
    try { runs = await api.history(userId); } catch (e) { ctx.notify(e.message, 'error'); }
    if (!runs.length) list.append(h('p', { class: 'muted' }, 'Noch keine Läufe aufgezeichnet.'));
    for (const r of runs) {
      list.append(h('a', { class: 'card', href: `#/historie/${encodeURIComponent(userId)}/${encodeURIComponent(r.run_id)}`, style: 'display:block;color:inherit;text-decoration:none' },
        h('strong', null, r.workout_name || r.workout_id || r.run_id), h('span', { class: 'muted' }, `  ${dateTime(r.start)}`), h('br'),
        h('span', { class: 'num' }, `${dur(r.elapsed_s)} · ${km(r.distance_m)} km · ${OUTCOME[r.outcome] || r.outcome || '–'}`),
        r.error ? h('span', { class: 'err' }, ` ${r.error}`) : null));
    }
  }
  await load();

  async function detail() {
    view.append(h('p', null, h('a', { href: `#/historie/${encodeURIComponent(userId)}` }, '← Alle Läufe')));
    let s;
    try { s = await api.run(userId, runId); } catch (e) { view.append(h('p', { class: 'err' }, e.message)); return; }
    const t = s.totals || {};
    const chartBox = h('div');
    const legendBox = h('div');
    view.append(h('h1', null, (s.workout && s.workout.name) || 'Lauf'),
      h('p', { class: 'muted' }, `${name(userId)} · ${dateTime(s.start)} · ${OUTCOME[s.outcome] || s.outcome || ''}${s.reason ? ' – ' + s.reason : ''}`),
      h('div', { class: 'values' },
        stat('Zeit', dur(t.elapsed_s)), stat('Distanz km', km(t.distance_m)),
        stat('Ø km/h', num(t.avg_speed_kmh)), stat('Pause', dur(t.paused_s)),
        t.avg_hr_bpm != null ? stat('Ø HF', num(t.avg_hr_bpm, 0)) : null, t.max_hr_bpm != null ? stat('Max. HF', num(t.max_hr_bpm, 0)) : null),
      h('h2', null, 'Verlauf'), chartBox, legendBox);
    try {
      const csv = await api.samplesText(userId, runId);
      const cols = parseCsv(csv);
      const hasHr = cols.hr.some((v) => v != null);
      legendBox.append(legend([['#4cc2ff', 'Tempo Ist km/h'], ['#9ad7ff', 'Tempo Soll km/h', true], ['#ffb000', 'Steigung %'], ...(hasHr ? [['#ff6b81', 'Herzfrequenz (Schläge/min)']] : [])]));
      if (cols.x.length > 1) chart = runChart(chartBox, cols); else chartBox.append(h('p', { class: 'muted' }, 'Keine Messwerte vorhanden.'));
    } catch (e) { chartBox.append(h('p', { class: 'err' }, e.message)); }

    const laps = s.laps || [];
    const lapRow = (l) => h('tr', null, h('td', null, l.index), h('td', null, l.label || ''), h('td', { class: 'num' }, dur(l.duration_s)),
      h('td', { class: 'num' }, l.distance_m != null ? Math.round(l.distance_m) : '–'), h('td', { class: 'num' }, num(l.avg_speed_kmh)), h('td', { class: 'num' }, l.avg_hr_bpm != null ? `${Math.round(l.avg_hr_bpm)} / ${Math.round(l.max_hr_bpm)}` : '–'), h('td', null, l.result || ''));
    view.append(h('h2', null, 'Runden'));
    if (laps.length) {
      view.append(h('div', { class: 'tablewrap' }, h('table', null,
        h('thead', null, h('tr', null, ['#', 'Schritt', 'Zeit', 'm', 'Ø km/h', 'HF Ø / max', 'Ergebnis'].map((c) => h('th', null, c)))),
        h('tbody', null, laps.map(lapRow)))));
    } else view.append(h('p', { class: 'muted' }, 'Keine Runden.'));
    const alarms = s.alarms || [];
    if (alarms.length) view.append(h('h2', null, 'Alarme'), h('ul', null, alarms.map((a) => h('li', { class: a.level === 'critical' ? 'err' : '' }, `${dur(a.t)} – ${a.message}`))));
    view.append(h('div', { class: 'row' },
      h('a', { class: 'btn primary', href: api.samplesUrl(userId, runId), download: `${userId}_${runId}.csv` }, 'CSV herunterladen'),
      h('button', { class: 'btn danger', type: 'button', onclick: async () => {
        if (!confirm('Diesen Lauf endgültig löschen?')) return;
        try { await api.runDelete(userId, runId); ctx.notify('Lauf gelöscht.', 'ok'); location.hash = `#/historie/${encodeURIComponent(userId)}`; } catch (e) { ctx.notify(e.message, 'error'); }
      } }, 'Lauf löschen')));
  }
  function stat(k, v) { return h('div', { class: 'val' }, h('div', { class: 'k' }, k), h('div', { class: 'v num', style: 'font-size:2.2rem' }, v)); }
  return { destroy() { if (chart) chart.destroy(); } };
}
