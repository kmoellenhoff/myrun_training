// Editor: Blöcke/Segmente, Wiederholungen, Vorschau über /api/workouts/validate, Speichern.
import { api } from '../api.js';
import { MAX_REPEAT_DEPTH, mapBlocks, moveBlock } from '../editor-model.js';
import { presetNames, createPreset, duplicateBlock } from '../editor-presets.js';
import { parsePace, formatPace } from '../editor-pace.js';
import { bikeProfilePoints } from '../bike-ui-model.js';
import { ctx } from '../ctx.js';
import { profileChart, powerProfileChart, legend } from '../chart.js';
import { h, clear, num, dur, km, parseNum, parseDur, store } from '../util.js';

const REFS = [['10k', '10 km'], ['5k', '5 km'], ['mile', '1 Meile'], ['half', 'Halbmarathon'], ['marathon', 'Marathon']];
const fmtNum = (v) => (v == null ? '' : String(v).replace('.', ','));
const fmtDur = (s) => (s == null ? '' : dur(s));

function newSeg(label = '', sport = 'run') {
  return { type: 'segment', label, durMode: 'time', duration: '5:00', distance: '', speedMode: sport === 'bike' ? 'power_pct' : 'pace_pct',
    pStart: '90', pEnd: '', paceStart: '5:00', paceEnd: '', kStart: '10', kEnd: '', iStart: '0', iEnd: '', powerStart: '75', powerEnd: '', wattsStart: '150', wattsEnd: '', reference: '10k', messages: [] };
}

function segFromJson(d) {
  const s = newSeg(d.label || '');
  s.durMode = d.distance_m != null ? 'dist' : 'time';
  s.duration = fmtDur(d.duration_s); s.distance = fmtNum(d.distance_m);
  s.speedMode = d.speed_mode || 'pace_pct';
  s.pStart = fmtNum(d.pace_pct_start); s.pEnd = d.pace_pct_end !== d.pace_pct_start ? fmtNum(d.pace_pct_end) : '';
  s.paceStart = formatPace(d.pace_s_per_km_start); s.paceEnd = d.pace_s_per_km_end !== d.pace_s_per_km_start ? formatPace(d.pace_s_per_km_end) : '';
  s.kStart = fmtNum(d.speed_kmh_start); s.kEnd = d.speed_kmh_end !== d.speed_kmh_start ? fmtNum(d.speed_kmh_end) : '';
  s.powerStart = fmtNum(d.power_pct_start); s.powerEnd = d.power_pct_end !== d.power_pct_start ? fmtNum(d.power_pct_end) : '';
  s.wattsStart = fmtNum(d.power_w_start); s.wattsEnd = d.power_w_end !== d.power_w_start ? fmtNum(d.power_w_end) : '';
  s.iStart = fmtNum(d.incline_pct_start ?? 0); s.iEnd = d.incline_pct_end !== d.incline_pct_start ? fmtNum(d.incline_pct_end) : '';
  s.reference = d.reference || '10k'; s.messages = d.messages || [];
  return s;
}

export async function mount(view, { args }) {
  const editId = args[0] || null;
  let model = { sport: 'run', name: '', description: '', tags: '', blocks: [newSeg('Einlaufen'), newSeg('Hauptteil')], source: 'editor', author: '' };
  let users = [], userId = store('myrun.user') || '', timer = null, token = 0, chart = null, saving = false;

  if (editId) {
    try {
      const w = await api.workout(editId);
      model = { sport: w.sport || 'run', name: w.name, description: w.description || '', tags: (w.tags || []).join(', '), source: w.source || 'editor', author: w.author || '',
        blocks: mapBlocks(w.blocks, segFromJson, (b, segments) => ({ type: 'repeat', count: String(b.count), segments })) };
    } catch (e) { ctx.notify(e.message, 'error'); view.append(h('p', { class: 'err' }, e.message), h('a', { class: 'btn', href: '#/bibliothek' }, 'Zur Bibliothek')); return {}; }
  }
  try { users = await api.users(); } catch (e) { ctx.notify(e.message, 'error'); }
  if (!users.some((u) => u.id === userId)) userId = users[0] ? users[0].id : '';

  const R = { blocks: h('div'), prev: h('div'), msg: h('p', { class: 'err' }) };

  // ---- Modell -> JSON (null im Fehlerfall mit Ort)
  function segJson(s, where) {
    const o = { type: 'segment', label: s.label, speed_mode: s.speedMode, reference: s.reference, messages: s.messages };
    if (s.durMode === 'time') {
      const d = parseDur(s.duration);
      if (d == null || Number.isNaN(d)) throw new Error(`${where}: Dauer als mm:ss angeben`);
      o.duration_s = d;
    } else {
      const m = parseNum(s.distance);
      if (m == null || Number.isNaN(m)) throw new Error(`${where}: Distanz in Metern angeben`);
      o.distance_m = m;
    }
    const pair = (a, b, name, k1, k2) => {
      const v1 = parseNum(a), v2 = parseNum(b);
      if (v1 == null || Number.isNaN(v1)) throw new Error(`${where}: ${name} Start fehlt oder ist keine Zahl`);
      if (Number.isNaN(v2)) throw new Error(`${where}: ${name} Ende ist keine Zahl`);
      o[k1] = v1; o[k2] = v2 == null ? v1 : v2;
    };
    if (s.speedMode === 'pace_pct') pair(s.pStart, s.pEnd, 'Tempo (% der Pace)', 'pace_pct_start', 'pace_pct_end');
    else if (s.speedMode === 'pace_absolute') {
      const start = parsePace(s.paceStart), end = parsePace(s.paceEnd);
      if (start == null || Number.isNaN(start) || Number.isNaN(end)) throw new Error(`${where}: Pace als min:ss zwischen 2:24 und 75:00 min/km (0,8–25 km/h) angeben`);
      o.pace_s_per_km_start = start; o.pace_s_per_km_end = end == null ? start : end;
    }
    else if (s.speedMode === 'absolute') pair(s.kStart, s.kEnd, 'Tempo (km/h)', 'speed_kmh_start', 'speed_kmh_end');
    else if (s.speedMode === 'power_pct') pair(s.powerStart, s.powerEnd, 'Leistung (% FTP)', 'power_pct_start', 'power_pct_end');
    else if (s.speedMode === 'power_absolute') pair(s.wattsStart, s.wattsEnd, 'Leistung (W)', 'power_w_start', 'power_w_end');
    pair(s.iStart || '0', s.iEnd, 'Steigung', 'incline_pct_start', 'incline_pct_end');
    return o;
  }
  function toJson() {
    const tags = model.tags.split(',').map((t) => t.trim()).filter(Boolean);
    const where = (path) => path.map((n, i) => `${i === 0 ? 'Block' : 'Abschnitt'} ${n}`).join(', ');
    const blocks = mapBlocks(model.blocks, (s, path) => segJson(s, where(path)), (b, segments, path) => {
      const c = parseNum(b.count);
      if (c == null || Number.isNaN(c) || !Number.isInteger(c)) throw new Error(`${where(path)}: Anzahl muss eine ganze Zahl sein`);
      return { type: 'repeat', count: c, segments };
    });
    return { sport: model.sport, name: model.name, description: model.description, author: model.author, tags, source: model.source, blocks };
  }

  // ---- Vorschau
  function schedule() { clearTimeout(timer); timer = setTimeout(preview, 450); }
  async function preview() {
    const my = ++token;
    let body;
    try { body = toJson(); } catch (e) { showPrev({ error: e.message }); return; }
    try {
      const r = await api.validate(body, userId || undefined);
      if (my === token) showPrev(r);
    } catch (e) { if (my === token) showPrev({ error: e.message }); }
  }
  function showPrev(r) {
    if (chart) { chart.destroy(); chart = null; }
    clear(R.prev);
    if (r.error || r.valid === false) { R.prev.append(h('div', { class: 'banner warn', role: 'status' }, h('strong', null, 'Prüfung: '), r.error)); return; }
    if (!r.summary) { R.prev.append(h('p', { class: 'muted' }, 'Für die Vorschau einen Nutzer wählen.')); return; }
    const sm = r.summary;
    const cb = h('div');
    if (model.sport === 'bike') {
      const power = bikeProfilePoints(r.steps);
      R.prev.append(h('p', { class: 'okc num' }, `Gültig · ${r.steps.length} Schritte · Dauer ca. ${dur(sm.total_est_duration_s)} · max. ${power.max_power_w == null ? '–' : num(power.max_power_w, 0)} W`), cb, legend([['#6be37a', 'Leistung W']]));
      chart = powerProfileChart(cb, power.points);
    } else {
      R.prev.append(h('p', { class: 'okc num' }, `Gültig · ${r.steps.length} Schritte · Dauer ca. ${dur(sm.total_est_duration_s)} · Distanz ca. ${km(sm.total_est_distance_m)} km · max. ${num(sm.max_speed_kmh)} km/h`),
        cb, legend([['#4cc2ff', 'Tempo km/h'], ['#ffb000', 'Steigung %', true]]));
      chart = profileChart(cb, r.profile_points);
    }
  }

  // ---- Oberfläche
  const input = (value, onin, attrs = {}) => {
    const i = h('input', { type: 'text', value, autocomplete: 'off', ...attrs });
    i.addEventListener('input', () => { onin(i.value); schedule(); });
    return i;
  };
  const field = (label, el, cls = '') => h('div', { class: cls }, h('label', null, label), el);
  const select = (opts, value, onch, structural = false) => {
    const s = h('select', null, opts.map(([v, t]) => h('option', { value: v }, t)));
    s.value = value;
    s.addEventListener('change', () => { onch(s.value); if (structural) draw(); schedule(); });
    return s;
  };

  function segCard(s, list, idx, title) {
    const f = [];
    f.push(field('Bezeichnung', input(s.label, (v) => { s.label = v; }, { maxlength: 60 }), 'full'));
    if (model.sport === 'run') f.push(field('Länge', select([['time', 'Dauer'], ['dist', 'Distanz']], s.durMode, (v) => { s.durMode = v; }, true)));
    f.push(s.durMode === 'time' ? field('Dauer (mm:ss)', input(s.duration, (v) => { s.duration = v; }, { inputmode: 'numeric', placeholder: '5:00' }))
      : field('Distanz (m)', input(s.distance, (v) => { s.distance = v; }, { inputmode: 'decimal', placeholder: '1000' })));
    f.push(field(model.sport === 'bike' ? 'Leistungsart' : 'Tempo-Art', select(model.sport === 'bike' ? [['power_pct', '% FTP'], ['power_absolute', 'Watt'], ['hold', 'halten']] : [['pace_pct', '% der Pace'], ['pace_absolute', 'Pace (min/km)'], ['absolute', 'km/h'], ['hold', 'halten']], s.speedMode, (v) => { s.speedMode = v; }, true)));
    if (s.speedMode === 'pace_pct') {
      f.push(field('Start %', input(s.pStart, (v) => { s.pStart = v; }, { inputmode: 'decimal' })), field('Ende % (Rampe)', input(s.pEnd, (v) => { s.pEnd = v; }, { inputmode: 'decimal', placeholder: 'wie Start' })));
      f.push(field('Referenz', select(REFS, s.reference, (v) => { s.reference = v; })));
    } else if (s.speedMode === 'pace_absolute') {
      f.push(field('Start Pace (min/km)', input(s.paceStart, (v) => { s.paceStart = v; }, { inputmode: 'text', placeholder: '5:00' })), field('Ende Pace (min/km)', input(s.paceEnd, (v) => { s.paceEnd = v; }, { inputmode: 'text', placeholder: 'wie Start' })));
    } else if (s.speedMode === 'absolute') {
      f.push(field('Start km/h', input(s.kStart, (v) => { s.kStart = v; }, { inputmode: 'decimal' })), field('Ende km/h (Rampe)', input(s.kEnd, (v) => { s.kEnd = v; }, { inputmode: 'decimal', placeholder: 'wie Start' })));
    }
    if (s.speedMode === 'power_pct') f.push(field('Start % FTP', input(s.powerStart, (v) => { s.powerStart = v; }, { inputmode: 'decimal' })), field('Ende % FTP (Rampe)', input(s.powerEnd, (v) => { s.powerEnd = v; }, { inputmode: 'decimal', placeholder: 'wie Start' })));
    if (s.speedMode === 'power_absolute') f.push(field('Start W', input(s.wattsStart, (v) => { s.wattsStart = v; }, { inputmode: 'decimal' })), field('Ende W (Rampe)', input(s.wattsEnd, (v) => { s.wattsEnd = v; }, { inputmode: 'decimal', placeholder: 'wie Start' })));
    if (model.sport === 'run') f.push(field('Steigung Start %', input(s.iStart, (v) => { s.iStart = v; }, { inputmode: 'decimal' })), field('Steigung Ende %', input(s.iEnd, (v) => { s.iEnd = v; }, { inputmode: 'decimal', placeholder: 'wie Start' })));
    return h('div', { class: 'blk seg' },
      h('header', null, h('strong', null, title), tools(list, idx)),
      h('div', { class: 'fields' }, f));
  }

  function tools(list, idx) {
    const mv = (d) => () => { if (!moveBlock(list, idx, d)) return; draw(); schedule(); };
    return h('div', { class: 'tools' },
      h('button', { class: 'btn small', type: 'button', 'aria-label': 'Nach oben', disabled: idx === 0, onclick: mv(-1) }, '↑'),
      h('button', { class: 'btn small', type: 'button', 'aria-label': 'Nach unten', disabled: idx === list.length - 1, onclick: mv(1) }, '↓'),
      h('button', { class: 'btn small', type: 'button', 'aria-label': 'Duplizieren', onclick: () => { duplicateBlock(list, idx); draw(); schedule(); } }, 'Duplizieren'),
      h('button', { class: 'btn small danger', type: 'button', 'aria-label': 'Entfernen', onclick: () => { list.splice(idx, 1); draw(); schedule(); } }, '✕'));
  }

  function newRepeat() { return { type: 'repeat', count: '3', segments: [newSeg('An', model.sport), newSeg('Aus', model.sport)] }; }

  function drawList(list, container, depth = 0) {
    list.forEach((b, i) => {
      const title = `${depth ? 'Abschnitt' : 'Block'} ${i + 1}: ${b.type === 'repeat' ? 'Wiederholung' : 'Segment'}`;
      if (b.type !== 'repeat') { container.append(segCard(b, list, i, title)); return; }
      const inner = h('div', { class: 'inner' });
      drawList(b.segments, inner, depth + 1);
      const additions = h('div', { class: 'editor-additions' },
        h('button', { class: 'btn small', type: 'button', onclick: () => { b.segments.push(newSeg('', model.sport)); draw(); schedule(); } }, '+ Segment in Wiederholung'));
      if (depth + 1 < MAX_REPEAT_DEPTH) additions.append(h('button', { class: 'btn small', type: 'button', onclick: () => { b.segments.push(newRepeat()); draw(); schedule(); } }, '+ Wiederholung in Wiederholung'));
      inner.append(additions);
      container.append(h('div', { class: 'blk rep' },
        h('header', null, h('strong', null, `${title} (Ebene ${depth + 1})`), tools(list, i)),
        field('Anzahl Wiederholungen', input(b.count, (v) => { b.count = v; }, { inputmode: 'numeric' })), inner));
    });
  }
  function draw() {
    clear(R.blocks);
    drawList(model.blocks, R.blocks);
  }

  async function save() {
    if (saving) return;
    let body;
    try { body = toJson(); } catch (e) { ctx.notify(e.message, 'error'); return; }
    if (!body.name.trim()) { ctx.notify('Bitte einen Namen eingeben.', 'error'); return; }
    saving = true;
    try {
      if (editId) await api.workoutSave(editId, body); else await api.workoutCreate(body);
      ctx.notify('Workout gespeichert.', 'ok');
      location.hash = '#/bibliothek';
    } catch (e) { ctx.notify(e.message, 'error'); } finally { saving = false; }
  }

  const userSel = h('select', { 'aria-label': 'Nutzer für Vorschau' }, h('option', { value: '' }, 'ohne Vorschau'), users.map((u) => h('option', { value: u.id }, u.name)));
  userSel.value = userId;
  userSel.addEventListener('change', () => { userId = userSel.value; if (userId) store('myrun.user', userId); schedule(); });

  const sportSel = h('select', { 'aria-label': 'Sportart', disabled: !!editId },
    h('option', { value: 'run' }, 'Laufen'), h('option', { value: 'bike' }, 'Radfahren'));
  sportSel.value = model.sport;
  const presetSel = h('select', { 'aria-label': 'Baustein' });
  function updatePresets() {
    clear(presetSel);
    presetNames(model.sport).forEach((name, i) => presetSel.append(h('option', { value: String(i) }, name)));
  }
  updatePresets();
  sportSel.addEventListener('change', () => {
    if (!window.confirm('Sportart wechseln? Der bisherige Ablauf wird durch neue Abschnitte ersetzt.')) { sportSel.value = model.sport; return; }
    model.sport = sportSel.value;
    model.blocks = [newSeg(model.sport === 'bike' ? 'Einfahren' : 'Einlaufen', model.sport), newSeg('Hauptteil', model.sport)];
    updatePresets(); draw(); schedule();
  });

  view.append(h('h1', null, editId ? 'Workout bearbeiten' : 'Neues Workout'),
    field('Sportart', sportSel),
    field('Name', input(model.name, (v) => { model.name = v; }, { maxlength: 80, placeholder: 'z. B. Intervalle 4×4' })),
    field('Beschreibung', input(model.description, (v) => { model.description = v; })),
    field('Tags (Komma getrennt)', input(model.tags, (v) => { model.tags = v; })),
    h('h2', null, 'Ablauf'), R.blocks,
    h('div', { class: 'row' },
      h('button', { class: 'btn', type: 'button', onclick: () => { model.blocks.push(newSeg('', model.sport)); draw(); schedule(); } }, '+ Segment'),
      h('button', { class: 'btn', type: 'button', onclick: () => { model.blocks.push(newRepeat()); draw(); schedule(); } }, '+ Wiederholung')),
    h('div', { class: 'row' }, field('Baustein', presetSel), h('button', { class: 'btn', type: 'button', onclick: () => { model.blocks.push(...mapBlocks(createPreset(model.sport, Number(presetSel.value)), segFromJson, (b, segments) => ({ type: 'repeat', count: String(b.count), segments }))); draw(); schedule(); } }, 'Baustein einfügen')),
    h('h2', null, 'Vorschau'), field('Nutzer (für Tempo- oder Leistungsumrechnung)', userSel), R.prev,
    h('div', { class: 'row' },
      h('button', { class: 'btn go', type: 'button', style: 'min-height:60px', onclick: save }, 'Speichern'),
      h('a', { class: 'btn', href: '#/bibliothek' }, 'Abbrechen')));
  draw();
  preview();
  return { destroy() { clearTimeout(timer); token++; if (chart) chart.destroy(); } };
}
