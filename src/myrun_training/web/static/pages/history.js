// Historie: Liste je Nutzer, Details mit Diagramm, Runden, Alarme, CSV.
import { api } from '../api.js';
import { ctx } from '../ctx.js';
import { runChart, legend } from '../chart.js';
import { h, clear, num, dur, km, dateTime, store, UPLOAD_TEXT } from '../util.js';
import { courseSketch } from '../course-map.js';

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
  let chart = null, pollTimer = null;
  const destroy = () => { if (chart) chart.destroy(); clearTimeout(pollTimer); pollTimer = null; };

  if (runId) { await detail(); return { destroy }; }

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
        h('span', { class: 'num' }, `${dur(r.elapsed_s)} · ${km(r.distance_m)} km${r.ascent_m != null ? ` · ↑ ${r.ascent_m} m` : ''} · ${OUTCOME[r.outcome] || r.outcome || '–'}`),
        r.upload ? h('span', { class: `upstate ${r.upload}`, style: 'margin-left:8px' }, `Garmin: ${UPLOAD_TEXT[r.upload] || r.upload}`) : null,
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
        t.ascent_m != null ? stat('Höhenmeter ↑', String(t.ascent_m)) : null, t.descent_m ? stat('Höhenmeter ↓', String(t.descent_m)) : null,
        t.avg_hr_bpm != null ? stat('Ø HF', num(t.avg_hr_bpm, 0)) : null, t.max_hr_bpm != null ? stat('Max. HF', num(t.max_hr_bpm, 0)) : null),
      h('h2', null, 'Verlauf'), chartBox, legendBox);
    try {
      const csv = await api.samplesText(userId, runId);
      const cols = parseCsv(csv);
      const hasHr = cols.hr.some((v) => v != null);
      legendBox.append(legend([['#4cc2ff', 'Tempo Ist km/h'], ['#9ad7ff', 'Tempo Soll km/h', true], ['#ffb000', 'Steigung %'], ...(hasHr ? [['#ff6b81', 'Herzfrequenz (Schläge/min)']] : [])]));
      if (cols.x.length > 1) chart = runChart(chartBox, cols); else chartBox.append(h('p', { class: 'muted' }, 'Keine Messwerte vorhanden.'));
    } catch (e) { chartBox.append(h('p', { class: 'err' }, e.message)); }

    // Virtueller Kurs: gelaufene Strecke auf der Inselskizze (nur, wenn der Lauf mit Kurs aufgezeichnet wurde)
    if (s.virtual_course) {
      const mapBox = h('div');
      view.append(h('h2', null, 'Virtueller Kurs'), mapBox);
      try {
        const [course, track] = await Promise.all([api.course(s.virtual_course.course), api.runTrack(userId, runId)]);
        mapBox.append(courseSketch(course, track, `${course.name}: gelaufene Strecke`),
          h('p', { class: 'muted' }, `${course.name} (fiktiv), ${km(track && track.distance_m)} km gelaufen, Start bei ${Math.round(s.virtual_course.start_offset_m || 0)} m. Grün: Start, orange: Ziel.`));
      } catch (e) { mapBox.append(h('p', { class: 'err' }, e.message)); }
    }

    const laps = s.laps || [];
    const lapRow = (l) => h('tr', null, h('td', null, l.index), h('td', null, l.label || ''), h('td', { class: 'num' }, dur(l.duration_s)),
      h('td', { class: 'num' }, l.distance_m != null ? Math.round(l.distance_m) : '–'), h('td', { class: 'num' }, num(l.avg_speed_kmh)), h('td', { class: 'num' }, l.avg_hr_bpm != null ? `${Math.round(l.avg_hr_bpm)} / ${Math.round(l.max_hr_bpm)}` : '–'), h('td', null, l.result || ''));
    view.append(h('h2', null, 'Runden'));
    if (laps.length) {
      view.append(h('div', { class: 'tablewrap' }, h('table', null,
        h('thead', null, h('tr', null, ['#', 'Schritt', 'Zeit', 'm', 'Ø km/h', 'HF Ø / max', 'Ergebnis'].map((c) => h('th', null, c)))),
        h('tbody', null, laps.map(lapRow)))));
    } else view.append(h('p', { class: 'muted' }, 'Keine Runden.'));
    // Handversatz (App/CLI/Konsole) und ERG-Wechsel mit Zeit und Quelle
    const changes = (s.events || []).filter((e) => e.kind === 'offset' || e.kind === 'erg');
    if (changes.length) view.append(h('h2', null, 'Versatz und ERG'), h('ul', null, changes.map((e) => h('li', null, `${dur(e.elapsed_s)} – ${e.message}`))));
    const alarms = s.alarms || [];
    if (alarms.length) view.append(h('h2', null, 'Alarme'), h('ul', null, alarms.map((a) => h('li', { class: a.level === 'critical' ? 'err' : '' }, `${dur(a.t)} – ${a.message}`))));
    // FIT-Datei und Garmin-Upload (Status aus summary.json; während „läuft“ wird nachgefragt)
    const fitBox = h('div', { class: 'card' });
    view.append(h('h2', null, 'FIT und Garmin'), fitBox);
    function paintFit(sum) {
      clear(fitBox);
      const fit = sum.fit || {}, up = sum.upload, files = sum.files || {};
      if (files.fit) {
        fitBox.append(h('div', { class: 'row' },
          h('a', { class: 'btn primary', href: api.fitUrl(userId, runId), download: `${userId}_${runId}.fit` }, 'FIT herunterladen'),
          h('a', { class: 'btn', href: api.garminFitUrl(userId, runId), download: `${userId}_${runId}_garmin.fit` }, 'FIT für Garmin')));
      } else {
        fitBox.append(h('p', { class: fit.state === 'failed' ? 'err' : 'muted' }, fit.state === 'failed' ? `FIT-Datei nicht erzeugt: ${fit.message}` : 'Noch keine FIT-Datei.'),
          h('div', { class: 'row' }, h('button', { class: 'btn', type: 'button', onclick: async () => {
            try { await api.fitMake(userId, runId); ctx.notify('FIT-Datei erzeugt.', 'ok'); await refreshFit(); } catch (e) { ctx.notify(e.message, 'error'); }
          } }, 'FIT-Datei erzeugen')));
      }
      const pending = up && up.state === 'pending';
      fitBox.append(h('p', null, 'Garmin-Upload: ', up ? h('span', { class: `upstate ${up.state}` }, UPLOAD_TEXT[up.state] || up.state) : h('span', { class: 'muted' }, 'nicht hochgeladen'),
        up && up.message ? h('span', { class: 'muted' }, ` ${up.message}`) : null),
        h('div', { class: 'row' }, h('button', { class: 'btn', type: 'button', disabled: pending || !files.fit, onclick: async () => {
          try { await api.upload(userId, runId); ctx.notify('Upload gestartet.', 'ok'); await refreshFit(); } catch (e) { ctx.notify(e.message, 'error'); }
        } }, up && up.state !== 'skipped' ? 'Erneut hochladen' : 'Zu Garmin hochladen')));
      clearTimeout(pollTimer);
      if (pending) pollTimer = setTimeout(refreshFit, 2000);
    }
    async function refreshFit() {
      try { paintFit(await api.run(userId, runId)); } catch (e) { clearTimeout(pollTimer); }
    }
    paintFit(s);
    view.append(h('div', { class: 'row' },
      h('a', { class: 'btn primary', href: api.samplesUrl(userId, runId), download: `${userId}_${runId}.csv` }, 'CSV herunterladen'),
      h('button', { class: 'btn danger', type: 'button', onclick: async () => {
        if (!confirm('Diesen Lauf endgültig löschen?')) return;
        try { await api.runDelete(userId, runId); ctx.notify('Lauf gelöscht.', 'ok'); location.hash = `#/historie/${encodeURIComponent(userId)}`; } catch (e) { ctx.notify(e.message, 'error'); }
      } }, 'Lauf löschen')));
  }
  function stat(k, v) { return h('div', { class: 'val' }, h('div', { class: 'k' }, k), h('div', { class: 'v num', style: 'font-size:2.2rem' }, v)); }
  return { destroy };
}
