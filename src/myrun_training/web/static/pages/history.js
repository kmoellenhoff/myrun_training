import { sportWords } from '../sport-words.js';
// Historie: Liste je Nutzer, Details mit Diagramm, Runden, Alarme, CSV.
import { api } from '../api.js';
import { ctx } from '../ctx.js';
import { runChart, bikeRunChart, legend } from '../chart.js';
import { computeBikeSampleStats, formatPower, formatCadence, sportLabel, sportShort } from '../bike-ui-model.js';
import { h, clear, num, dur, km, pace, dateTime, store, UPLOAD_TEXT } from '../util.js';
import { courseSketch } from '../course-map.js';
import { lapTable, zoneBar, imageBlock } from '../overview.js';
import { ghostSummaryText } from '../ghost-ui.js';      // H12
import { activityPhotos, activityPhotoUrl } from '../activity-photos.js';
import { ensureCss as ensureTreasureCss, newBadgesBox } from '../treasure-ui.js';      // H14

const STRAVA_TEXT = { pending: 'läuft', ok: 'nachgebessert', failed: 'fehlgeschlagen', skipped: 'übersprungen' };
const IMAGE_TEXT = { pending: 'werden angehängt', ok: 'angehängt', failed: 'fehlgeschlagen', skipped: 'übersprungen' };
const OUTCOME = { finished: 'beendet', aborted: 'abgebrochen' };

function parseCsv(text) {
  const lines = text.trim().split(/\r?\n/);
  const head = lines.shift().split(',');
  const col = (n) => head.indexOf(n);
  const idx = { t: col('elapsed_s'), set: col('speed_set_kmh'), meas: col('speed_meas_kmh'), inc: col('incline_set_pct'), incm: col('incline_meas_pct'), hr: col('hr_bpm'), pw: col('power_w'), cad: col('cadence_rpm') };
  const out = { x: [], speed_set: [], speed_meas: [], incline: [], hr: [], power: [], cadence: [] };
  const val = (cells, i) => { if (i < 0) return null; const v = parseFloat(cells[i]); return Number.isFinite(v) ? v : null; };
  for (const ln of lines) {
    const c = ln.split(',');
    const t = val(c, idx.t);
    if (t == null) continue;
    out.x.push(t / 60);
    out.speed_set.push(val(c, idx.set)); out.speed_meas.push(val(c, idx.meas));
    const im = val(c, idx.incm);
    out.incline.push(im != null ? im : val(c, idx.inc)); out.hr.push(val(c, idx.hr));
    out.power.push(val(c, idx.pw)); out.cadence.push(val(c, idx.cad));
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
  let chart = null, pollTimer = null, photoTimer = null, destroyed = false;
  const destroy = () => { destroyed = true; if (chart) chart.destroy(); clearTimeout(photoTimer); clearTimeout(pollTimer); pollTimer = null; };

  if (runId) { await detail(); return { destroy }; }

  const sel = h('select', { 'aria-label': 'Nutzer' }, users.map((u) => h('option', { value: u.id }, u.name)));
  sel.value = userId;
  const list = h('div');
  const sportFilter = h('select', { id: 'history-sport', 'aria-label': 'Sportart filtern' },
    h('option', { value: '' }, 'Alle Sportarten'), h('option', { value: 'run' }, 'Laufen'), h('option', { value: 'bike' }, 'Rad'));
  sel.addEventListener('change', () => { userId = sel.value; store('myrun.user', userId); load(); });
  sportFilter.addEventListener('change', () => load());
  view.append(h('h1', null, 'Historie'), h('label', null, 'Nutzer'), sel, h('label', { for: 'history-sport' }, 'Sportart'), sportFilter, list);
  async function load() {
    clear(list);
    if (!userId) { list.append(h('p', { class: 'muted' }, 'Kein Nutzer vorhanden.')); return; }
    let runs = [];
    try { runs = await api.history(userId); } catch (e) { ctx.notify(e.message, 'error'); }
    if (sportFilter.value) runs = runs.filter((r) => (r.sport || 'run') === sportFilter.value);
    if (!runs.length) list.append(h('p', { class: 'muted' }, sportFilter.value === 'bike' ? 'Noch keine Fahrten aufgezeichnet.' : sportFilter.value === 'run' ? 'Noch keine Läufe aufgezeichnet.' : 'Noch keine Trainings aufgezeichnet.'));
    for (const r of runs) {
      const bikeLine = r.sport === 'bike'
        ? [
          Number.isFinite(r.avg_power_w) ? `Ø ${formatPower(r.avg_power_w)}` : null,
          Number.isFinite(r.avg_cadence_rpm) ? `Ø ${formatCadence(r.avg_cadence_rpm)}` : null,
        ].filter(Boolean).join(' · ')
        : '';
      list.append(h('a', { class: 'card', href: `#/historie/${encodeURIComponent(userId)}/${encodeURIComponent(r.run_id)}`, style: 'display:block;color:inherit;text-decoration:none' },
        h('strong', null, r.workout_name || r.workout_id || r.run_id), ' ', h('span', { class: `tag sport-tag ${r.sport === 'bike' ? 'bike' : 'run'}`, title: sportLabel(r.sport) }, sportShort(r.sport)), h('span', { class: 'muted' }, `  ${dateTime(r.start)}`), h('br'),
        h('span', { class: 'num' }, `${dur(r.elapsed_s)} · ${km(r.distance_m)} km${bikeLine ? ` · ${bikeLine}` : ''}${r.ascent_m != null ? ` · ↑ ${r.ascent_m} m` : ''} · ${OUTCOME[r.outcome] || r.outcome || '–'}`),
        ghostSummaryText(r.ghost) ? h('span', { class: 'muted', style: 'margin-left:8px' }, ghostSummaryText(r.ghost)) : null,
        r.upload ? h('span', { class: `upstate ${r.upload}`, style: 'margin-left:8px' }, `Garmin: ${UPLOAD_TEXT[r.upload] || r.upload}`) : null,
        r.strava ? h('span', { class: `upstate ${r.strava}`, style: 'margin-left:8px' }, `Strava: ${STRAVA_TEXT[r.strava] || r.strava}`) : null,
        r.simulated ? h('span', { class: 'upstate', style: 'margin-left:8px' }, 'simuliert') : null,      // VORÜBERGEHEND (Entwicklung) – wird entfernt
        r.error ? h('span', { class: 'err' }, ` ${r.error}`) : null));
    }
  }
  await load();

  async function detail() {
    view.append(h('p', null, h('a', { href: `#/historie/${encodeURIComponent(userId)}` }, '← Alle Trainings')));
    let s;
    try { s = await api.run(userId, runId); } catch (e) { view.append(h('p', { class: 'err' }, e.message)); return; }
    const t = s.totals || {};
    const bike = s.sport === 'bike';
    const bikeStats = h('div', { class: 'values bike-stats' });
    const renderBikeStats = (avgP, maxP, avgC) => {
      clear(bikeStats).append(
        stat('Ø Leistung', Number.isFinite(avgP) ? formatPower(avgP) : '–'),
        stat('Max. Leistung', Number.isFinite(maxP) ? formatPower(maxP) : '–'),
        stat('Ø Trittfrequenz', Number.isFinite(avgC) ? formatCadence(avgC) : '–'),
      );
    };
    if (bike && (Number.isFinite(t.avg_power_w) || Number.isFinite(t.max_power_w) || Number.isFinite(t.avg_cadence_rpm))) {
      renderBikeStats(t.avg_power_w, t.max_power_w, t.avg_cadence_rpm);
    }
    const chartBox = h('div');
    const legendBox = h('div');
    const badgeSlot = h('div', { id: 'run-badges' });      // H14
    view.append(...[h('h1', null, (s.workout && s.workout.name) || (bike ? 'Fahrt' : 'Lauf')),
      h('p', { class: 'muted' }, `${name(userId)} · ${dateTime(s.start)} · ${OUTCOME[s.outcome] || s.outcome || ''}${s.reason ? ' – ' + s.reason : ''}`),
      h('div', { class: 'values' },
        stat('Zeit', dur(t.elapsed_s)), stat('Distanz km', km(t.distance_m)),
        stat('Ø km/h', num(t.avg_speed_kmh)), bike ? null : stat('Ø Pace min/km', pace(t.avg_speed_kmh)), stat('Pause', dur(t.paused_s)),
        t.ascent_m != null ? stat('Höhenmeter ↑', String(t.ascent_m)) : null, t.descent_m ? stat('Höhenmeter ↓', String(t.descent_m)) : null,
        t.avg_hr_bpm != null ? stat('Ø HF', num(t.avg_hr_bpm, 0)) : null, t.max_hr_bpm != null ? stat('Max. HF', num(t.max_hr_bpm, 0)) : null),
      s.simulated ? h('p', { class: 'muted', id: 'sim-run-note' }, bike ? 'Simulator-Fahrt – kein automatischer Upload, manuell möglich' : 'Simulator-Lauf – kein automatischer Upload, manuell möglich') : null,      // VORÜBERGEHEND (Entwicklung) – wird entfernt
      bike ? bikeStats : null,
      ghostSummaryText(s.ghost) ? h('p', { class: 'num', id: 'ghost-result' }, ghostSummaryText(s.ghost)) : null,
      badgeSlot,
      h('h2', null, 'Verlauf'), chartBox, legendBox].filter(Boolean));
    try {
      const csv = await api.samplesText(userId, runId);
      const cols = parseCsv(csv);
      const hasHr = cols.hr.some((v) => v != null);
      if (bike) {      // Rad: Leistungswerte aus totals (wenn vorhanden), fehlende Felder aus samples.csv ergänzen
        const st = computeBikeSampleStats(cols.x.map((_, i) => ({ power_w: cols.power[i], cadence_rpm: cols.cadence[i], speed_kmh: cols.speed_meas[i] })));
        renderBikeStats(
          Number.isFinite(t.avg_power_w) ? t.avg_power_w : st.avg_power_w,
          Number.isFinite(t.max_power_w) ? t.max_power_w : st.max_power_w,
          Number.isFinite(t.avg_cadence_rpm) ? t.avg_cadence_rpm : st.avg_cadence_rpm,
        );
        legendBox.append(legend([['#6be37a', 'Leistung W'], ['#ffb000', 'Trittfrequenz U/min'], ...(hasHr ? [['#ff6b81', 'Herzfrequenz (Schläge/min)']] : [])]));
        if (cols.x.length > 1) chart = bikeRunChart(chartBox, { x: cols.x, power: cols.power, cadence: cols.cadence, hr: cols.hr }); else chartBox.append(h('p', { class: 'muted' }, 'Keine Messwerte vorhanden.'));
      } else {
      legendBox.append(legend([['#4cc2ff', 'Tempo Ist km/h'], ['#9ad7ff', 'Tempo Soll km/h', true], ['#ffb000', 'Steigung %'], ...(hasHr ? [['#ff6b81', 'Herzfrequenz (Schläge/min)']] : [])]));
      if (cols.x.length > 1) chart = runChart(chartBox, cols); else chartBox.append(h('p', { class: 'muted' }, 'Keine Messwerte vorhanden.'));
      }
    } catch (e) { chartBox.append(h('p', { class: 'err' }, e.message)); }

    // Virtueller Kurs: gelaufene Strecke auf der Inselskizze (nur, wenn der Lauf mit Kurs aufgezeichnet wurde)
    if (s.course3d) {       // 3D-Strecke (H10): gelaufene Spur auf der Strecke in lokalen Koordinaten, hat Vorrang
      const mapBox = h('div');
      view.append(h('h2', null, '3D-Strecke'), mapBox);
      try {
        const track = await api.runTrack(userId, runId);
        if (track && track.outline) {
          const name = track.name || s.course3d.name || '3D-Strecke';
          mapBox.append(courseSketch({ name, points: track.outline, local: true, closed: track.closed, ...(track.outlines ? { outlines: track.outlines } : {}) }, track, `${name}: ${bike ? 'gefahrene' : 'gelaufene'} Strecke`),
            h('p', { class: 'muted' }, `${name}, ${km(track.distance_m)} km ${sportWords(s.sport || 'run').covered}. Grün: Start, orange: Ziel.`));
        }
      } catch (e) { mapBox.append(h('p', { class: 'err' }, e.message)); }
    } else if (s.virtual_course) {
      const mapBox = h('div');
      view.append(h('h2', null, 'Virtueller Kurs'), mapBox);
      try {
        const [course, track] = await Promise.all([api.course(s.virtual_course.course), api.runTrack(userId, runId)]);
        mapBox.append(courseSketch(course, track, `${course.name}: ${bike ? 'gefahrene' : 'gelaufene'} Strecke`),
          h('p', { class: 'muted' }, `${course.name} (fiktiv), ${km(track && track.distance_m)} km ${sportWords(s.sport || 'run').covered}, Start bei ${Math.round(s.virtual_course.start_offset_m || 0)} m. Grün: Start, orange: Ziel.`));
      } catch (e) { mapBox.append(h('p', { class: 'err' }, e.message)); }
    }

    // Übersicht (gleiche Quelle wie das Bild): Zonen, Runden, Bilder
    const imgBox = h('div');
    const lapBox = h('div');
    view.append(h('h2', null, 'Runden'), lapBox, h('h2', null, 'Übersichtsbild'), imgBox);
    let ov = null;
    try { ov = await api.overview(userId, runId); } catch (e) { lapBox.append(h('p', { class: 'err' }, e.message)); }
    if (ov) {
      if (ov.course3d) {
        const location = [ov.course3d.name, ov.course3d.route_name].filter(Boolean).join(' · ');
        if (location) badgeSlot.append(h('p', { class: 'muted' }, location));
      }
      if ((ov.badges_earned || []).length) {
        ensureTreasureCss();
        badgeSlot.append(newBadgesBox(ov.badges_earned, 'Neu erhalten'));
      }
      lapBox.append(lapTable(ov)); const z = zoneBar(ov); if (z) lapBox.before(h('h2', null, 'Herzfrequenz-Zonen'), z);
    }
    function paintImages(sum) {
      const files = sum.files || {}, im = sum.images || {};
      clear(imgBox).append(...[imageBlock(userId, runId, files, im.t),
        im.state === 'failed' ? h('p', { class: 'err' }, `Bilder nicht erzeugt: ${im.message}`) : null,
        h('div', { class: 'row' }, h('button', { class: 'btn', type: 'button', onclick: async () => {
          try { await api.imagesMake(userId, runId); ctx.notify('Bilder erzeugt.', 'ok'); paintImages(await api.run(userId, runId)); } catch (e) { ctx.notify(e.message, 'error'); }
        } }, files.overview_png ? 'Bilder neu erzeugen' : 'Bilder erzeugen'))].filter(Boolean));
    }
    paintImages(s);
    // ===== Fotos Anfang: nur vorhandene Bilder anzeigen; alte Läufe bleiben unverändert =====
    const photoSlot = h('div');
    view.append(photoSlot);
    async function refreshPhotos() {
      let data;
      try { data = await activityPhotos(userId, runId); } catch { return; }
      if (destroyed) return;
      const { photos = [], map = null, pending = false } = data;
      if (pending) photoTimer = setTimeout(refreshPhotos, 1500);
      if (!photos.length && !map) {
        clear(photoSlot);
        if (pending) photoSlot.append(h('h2', null, 'Aktivitätsfotos'), h('p', null, 'Fotos werden noch verarbeitet …'));
        return;
      }
      const labels = { overview: '3D-Inselübersicht', start: 'Start', poi: 'Fotopunkt', finish: 'Ziel' };
      const items = [...photos, ...(map ? [map] : [])];
      const gallery = h('div', { style: 'display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,220px),1fr));gap:16px' });
      for (const [index, item] of items.entries()) {
        const title = item.id === 'map' ? 'Karte mit Fotopunkten' : `${index + 1}. ${item.label || labels[item.kind] || 'Foto'}`;
        const url = activityPhotoUrl(userId, runId, item.id);
        const card = h('div', { class: 'card' },
          h('a', { href: url, target: '_blank', rel: 'noopener' }, h('img', { src: url, alt: title, loading: 'lazy', style: 'display:block;width:100%;height:auto' })),
          h('p', null, title),
          h('a', { class: 'btn', href: activityPhotoUrl(userId, runId, item.id, true), download: item.filename || '' }, 'Herunterladen'));
        gallery.append(card);
      }
      clear(photoSlot).append(h('h2', null, 'Aktivitätsfotos'), gallery);
      if (pending) photoSlot.append(h('p', null, 'Fotos werden noch verarbeitet …'));
    }
    refreshPhotos();
    // ===== Fotos Ende =====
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
      const im = up && up.images;
      const sv = sum.strava;
      const pending = (up && up.state === 'pending') || (im && im.state === 'pending') || (sv && sv.state === 'pending');
      fitBox.append(h('p', null, 'Garmin-Upload: ', up ? h('span', { class: `upstate ${up.state}` }, UPLOAD_TEXT[up.state] || up.state) : h('span', { class: 'muted' }, 'nicht hochgeladen'),
        up && up.message ? h('span', { class: 'muted' }, ` ${up.message}`) : null),
        h('div', { class: 'row' }, h('button', { class: 'btn', type: 'button', disabled: pending || !files.fit, onclick: async () => {
          try { await api.upload(userId, runId); ctx.notify('Upload gestartet.', 'ok'); await refreshFit(); } catch (e) { ctx.notify(e.message, 'error'); }
        } }, up && up.state !== 'skipped' ? 'Erneut hochladen' : 'Zu Garmin hochladen'),
        up && up.state === 'ok' && (up.activity_id || (im && (im.state === 'skipped' || im.state === 'failed'))) ? h('button', { class: 'btn', type: 'button', disabled: pending, onclick: async () => {
          try { await api.garminImages(userId, runId); ctx.notify('Bilder werden angehängt.', 'ok'); await refreshFit(); } catch (e) { ctx.notify(e.message, 'error'); }
        } }, 'Bilder erneut anhängen') : null),
        im ? h('p', null, 'Garmin-Bilder: ', h('span', { class: `upstate ${im.state}` }, IMAGE_TEXT[im.state] || im.state), im.message ? h('span', { class: 'muted' }, ` ${im.message}`) : null) : null);
      fitBox.append(h('p', null, 'Strava: ', sv ? h('span', { class: `upstate ${sv.state}` }, STRAVA_TEXT[sv.state] || sv.state) : h('span', { class: 'muted' }, 'nicht nachgebessert'),
        sv && sv.message ? h('span', { class: 'muted' }, ` ${sv.message}`) : null),
        h('div', { class: 'row' }, h('button', { class: 'btn', type: 'button', disabled: sv && sv.state === 'pending', onclick: async () => {
          try { await api.stravaPost(userId, runId); ctx.notify('Strava-Nachbearbeitung gestartet (die Aktivität erscheint bei Strava oft erst nach einigen Minuten).', 'ok'); await refreshFit(); } catch (e) { ctx.notify(e.message, 'error'); }
        } }, 'Bei Strava nachbessern')),
        h('p', { class: 'muted' }, bike ? 'Setzt Name, Beschreibung und Sportart der per Garmin bei Strava angekommenen Aktivität (kein eigener Upload, keine Fotos). Einrichtung: Nutzer → Strava.' : 'Setzt Name, Beschreibung und „Virtueller Lauf“ der per Garmin bei Strava angekommenen Aktivität (kein eigener Upload, keine Fotos). Einrichtung: Nutzer → Strava.'));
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
        if (!confirm(bike ? 'Diese Fahrt endgültig löschen?' : 'Diesen Lauf endgültig löschen?')) return;
        try { await api.runDelete(userId, runId); ctx.notify(bike ? 'Fahrt gelöscht.' : 'Lauf gelöscht.', 'ok'); location.hash = `#/historie/${encodeURIComponent(userId)}`; } catch (e) { ctx.notify(e.message, 'error'); }
      } }, bike ? 'Fahrt löschen' : 'Lauf löschen')));
  }
  function stat(k, v) { return h('div', { class: 'val' }, h('div', { class: 'k' }, k), h('div', { class: 'v num', style: 'font-size:2.2rem' }, v)); }
  return { destroy };
}
