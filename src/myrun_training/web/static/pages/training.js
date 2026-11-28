// Training wählen: Nutzer + Workout + Vorschau, Laden, Sicherheitsbestätigung, Start.
import { api } from '../api.js';
import { ctx } from '../ctx.js';
import { profileChart, legend } from '../chart.js';
import { h, clear, num, dur, km, pace, store, ACTIVE_STATES } from '../util.js';

export async function mount(view, { query }) {
  let users = [], workouts = [], userId = query.get('user') || store('myrun.user') || '', workoutId = query.get('workout') || '';
  let chart = null, previewToken = 0, loading = false, starting = false;
  const R = {
    userSel: h('select', { id: 'user', 'aria-label': 'Nutzer' }),
    list: h('div'), preview: h('div'), loadBox: h('div'), ready: h('div'),
  };
  view.append(h('h1', null, 'Training wählen'),
    h('label', { for: 'user' }, '1. Wer läuft?'), R.userSel,
    h('h2', null, '2. Workout'), R.list, R.preview, R.loadBox,
    h('h2', null, '3. Start'), R.ready);

  try { users = await api.users(); } catch (e) { ctx.notify(e.message, 'error'); }
  if (!users.some((u) => u.id === userId)) userId = users[0] ? users[0].id : '';
  for (const u of users) R.userSel.append(h('option', { value: u.id }, u.name));
  R.userSel.value = userId;
  R.userSel.addEventListener('change', () => { userId = R.userSel.value; store('myrun.user', userId); refreshList(); });

  async function refreshList() {
    if (!userId) {
      clear(R.list); R.list.append(h('div', { class: 'card' }, h('p', null, 'Es gibt noch keinen Nutzer.'), h('a', { class: 'btn primary', href: '#/nutzer' }, 'Nutzer anlegen')));
      return;
    }
    try { workouts = await api.workouts(userId); } catch (e) { ctx.notify(e.message, 'error'); workouts = []; }
    drawList();
    if (workoutId && workouts.some((w) => w.id === workoutId)) showPreview(); else { workoutId = ''; clear(R.preview); drawLoad(); }
  }

  function drawList() {
    clear(R.list);
    if (!workouts.length) R.list.append(h('p', { class: 'muted' }, 'Keine Workouts in der Bibliothek.'), h('a', { class: 'btn', href: '#/editor' }, 'Workout anlegen'));
    for (const w of workouts) {
      if (w.error) { R.list.append(h('div', { class: 'card err' }, `${w.name}: ${w.error}`)); continue; }
      const radio = h('input', { type: 'radio', name: 'wk', value: w.id, checked: w.id === workoutId });
      const card = h('label', { class: 'card' + (w.id === workoutId ? ' sel' : ''), style: 'display:flex;gap:12px;align-items:center;margin:8px 0;font-weight:400' },
        radio,
        h('span', { style: 'flex:1;min-width:0' }, h('strong', null, w.name), h('br'),
          h('span', { class: 'muted num' }, `${w.est_duration_s != null ? 'ca. ' + dur(w.est_duration_s) : ''}${w.est_distance_m ? ' · ' + km(w.est_distance_m) + ' km' : ''} · ${w.segments} Segmente `),
          (w.tags || []).map((t) => h('span', { class: 'tag' }, t))));
      radio.addEventListener('change', () => { workoutId = w.id; drawList(); showPreview(); });
      R.list.append(card);
    }
  }

  async function showPreview() {
    const token = ++previewToken;
    clear(R.preview);
    if (chart) { chart.destroy(); chart = null; }
    drawLoad();
    if (!workoutId || !userId) return;
    R.preview.append(h('p', { class: 'muted' }, 'Vorschau wird berechnet …'));
    let res;
    try { res = await api.resolved(workoutId, userId); } catch (e) { if (token === previewToken) { clear(R.preview); R.preview.append(h('p', { class: 'err' }, e.message)); } return; }
    if (token !== previewToken) return;
    clear(R.preview);
    const lim = ctx.limits();
    const sm = res.summary;
    const over = lim ? res.steps.filter((s) => Math.max(s.speed_start_kmh || 0, s.speed_end_kmh || 0) > lim.max_speed_kmh + 1e-9) : [];
    const box = h('div', { class: 'card' },
      h('strong', null, res.workout.name), res.workout.description ? h('p', { class: 'muted' }, res.workout.description) : null,
      h('p', { class: 'num' }, `Dauer ca. ${dur(sm.total_est_duration_s)} · Distanz ca. ${km(sm.total_est_distance_m)} km · Höchsttempo ${num(sm.max_speed_kmh)} km/h · Höchststeigung ${num(sm.max_incline_pct)} %`));
    if (over.length && lim) {
      box.append(h('div', { class: lim.phase0_locked ? 'banner critical' : 'banner warn' },
        h('strong', null, lim.phase0_locked ? 'Phase-0-Sperre: ' : 'Grenze: '),
        `${over.length} Schritt(e) liegen über ${num(lim.max_speed_kmh)} km/h. Der Pi begrenzt das Tempo auf ${num(lim.max_speed_kmh)} km/h – das Training läuft dann langsamer als geplant.`));
    }
    const chartBox = h('div');
    box.append(chartBox, legend([['#4cc2ff', 'Tempo km/h'], ['#ffb000', 'Steigung %', true]]));
    const rows = res.steps.slice(0, 80).map((s) => h('tr', null,
      h('td', null, s.label || `Schritt ${s.index}`),
      h('td', { class: 'num' }, s.duration_s != null ? dur(s.duration_s) : `${Math.round(s.distance_m)} m`),
      h('td', { class: 'num' }, s.speed_start_kmh == null ? 'halten' : `${num(s.speed_start_kmh)}${s.speed_end_kmh !== s.speed_start_kmh ? '→' + num(s.speed_end_kmh) : ''} (${pace(s.speed_start_kmh)})`),
      h('td', { class: 'num' }, `${num(s.incline_start_pct)}${s.incline_end_pct !== s.incline_start_pct ? '→' + num(s.incline_end_pct) : ''}`)));
    box.append(h('div', { class: 'tablewrap' }, h('table', null,
      h('thead', null, h('tr', null, h('th', null, 'Schritt'), h('th', null, 'Dauer'), h('th', null, 'km/h (min/km)'), h('th', null, '% Stg.'))),
      h('tbody', null, rows))), res.steps.length > 80 ? h('p', { class: 'muted' }, `… und ${res.steps.length - 80} weitere Schritte`) : null);
    R.preview.append(box);
    chart = profileChart(chartBox, res.profile_points);
  }

  function drawLoad() {
    clear(R.loadBox);
    const snap = ctx.snap;
    const activeNow = snap && ACTIVE_STATES.includes(snap.state);
    const b = h('button', { class: 'btn primary', type: 'button', disabled: !workoutId || !userId || loading || activeNow,
      onclick: doLoad }, loading ? 'Laufband wird vorbereitet …' : 'Laden und Laufband vorbereiten');
    R.loadBox.append(h('div', { class: 'row' }, b));
  }

  async function doLoad() {
    loading = true; drawLoad();
    try {
      const r = await api.load(userId, workoutId);
      ctx.setSnap(r.snapshot);
      const msgs = (r.prepare && r.prepare.messages) || [];
      if (!r.prepare || !r.prepare.ready) ctx.notify('Laufband nicht startbereit.' + (msgs.length ? ' ' + msgs.join(' ') : ''), 'error');
      else ctx.notify('Training geladen. Jetzt Sicherheitsbestätigung und Start.', 'ok');
    } catch (e) { ctx.notify(e.message, 'error'); }
    finally { loading = false; drawLoad(); drawReady(); }
  }

  let confirmBox = null;
  function drawReady() {
    const s = ctx.snap;
    const keep = confirmBox && confirmBox.checked && R.ready.querySelector('#confirm');
    clear(R.ready);
    confirmBox = null;
    if (s && ACTIVE_STATES.includes(s.state)) {
      R.ready.append(h('div', { class: 'card' }, h('p', null, `Es läuft bereits ein Training („${s.workout ? s.workout.name : ''}“, ${s.state_text}).`), h('a', { class: 'btn primary', href: '#/live' }, 'Zur Live-Seite')));
      return;
    }
    if (!s || s.state !== 'ready') {
      R.ready.append(h('p', { class: 'muted' }, 'Zuerst ein Workout laden. Der Start ist erst möglich, wenn das Laufband bereit ist.'));
      if (s && s.hints && s.hints.length && s.workout) R.ready.append(h('ul', { class: 'hints' }, s.hints.map((t) => h('li', null, t))));
      return;
    }
    confirmBox = h('input', { type: 'checkbox', id: 'confirm', checked: !!keep });
    const startBtn = h('button', { class: 'btn go', type: 'button', style: 'min-height:64px;font-size:1.3rem', disabled: !confirmBox.checked || starting, onclick: doStart }, 'START');
    confirmBox.addEventListener('change', () => { startBtn.disabled = !confirmBox.checked || starting; });
    R.ready.append(h('div', { class: 'card sel' },
      h('p', null, h('strong', null, s.workout ? s.workout.name : ''), ' für ', h('strong', null, s.user ? s.user.name : '')),
      (s.hints || []).length ? h('ul', { class: 'hints' }, s.hints.map((t) => h('li', null, t))) : null,
      h('label', { class: 'check', for: 'confirm' }, confirmBox, h('span', null, 'Das Band ist frei, niemand steht darauf, und der Not-Stopp-Schlüssel ist befestigt (in Reichweite).')),
      startBtn));
  }

  async function doStart() {
    starting = true; drawReady();
    try {
      const snap = await api.start();
      ctx.setSnap(snap);
      location.hash = '#/live';
    } catch (e) { ctx.notify(e.message, 'error'); starting = false; drawReady(); }
    starting = false;
  }

  // nur bei echter Änderung neu zeichnen (sonst gehen Berührungen verloren)
  let lastKey = '';
  const keyOf = () => { const s = ctx.snap; return s ? [s.state, s.workout && s.workout.id, s.user && s.user.id, (s.hints || []).join('|')].join('~') : ''; };
  const off = ctx.on(() => { const k = keyOf(); if (k !== lastKey) { lastKey = k; if (!loading) { drawLoad(); if (!starting) drawReady(); } } });
  lastKey = keyOf();
  drawLoad(); drawReady();
  await refreshList();
  return { destroy() { off(); if (chart) chart.destroy(); } };
}
