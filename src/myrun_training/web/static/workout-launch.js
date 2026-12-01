// Gemeinsame Vorschau und Startfreigabe für Bibliothek und Kalender.
import { api } from './api.js';
import { ctx } from './ctx.js';
import { profileChart, legend } from './chart.js';
import { createCourseChooser } from './course-choice-ui.js';
import { createGhostChooser } from './ghost-ui.js';
import { h, clear, num, dur, km, pace, ACTIVE_STATES } from './util.js';

export function workoutLaunch({ preview, loadBox, ready, getUser, allowExisting = null }) {
  let selection = null, chart = null, previewResult = null, preparedLoad = null;
  let loading = false, starting = false, destroyed = false;
  let confirmBox = null, confirmedLoad = null;
  let restoredUser;
  const course3d = createCourseChooser(getUser, () => { if (!destroyed) { ghost.refresh(); drawLoad(); } });
  const ghost = createGhostChooser(getUser, () => course3d.choice(), () => previewResult?.workout.id);
  const choices = h('div', null, course3d.box, ghost.box);
  course3d.box.addEventListener('change', () => { ghost.refresh(); drawLoad(); });

  function select(next) {
    selection = next;
    previewResult = null;
    preparedLoad = null;
    confirmedLoad = null;
    const user = getUser();
    if (restoredUser !== user) {
      restoredUser = user;
      course3d.restore();
      ghost.restore();
    } else {
      ghost.refresh();
    }
    if (chart) { chart.destroy(); chart = null; }
    clear(preview);
    drawLoad();
    drawReady();
    if (next) showPreview(next);
  }

  async function showPreview(next) {
    preview.append(h('p', { class: 'muted' }, 'Vorschau wird berechnet …'));
    let res;
    try { res = await next.preview(); } catch (error) {
      if (selection === next && !destroyed) {
        clear(preview).append(h('p', { class: 'banner warn' }, error.message),
          h('button', { class: 'btn small', type: 'button', onclick: () => select(next) }, 'Vorschau erneut laden'));
      }
      return;
    }
    if (selection !== next || destroyed) return;
    clear(preview);
    const lim = res.limits || ctx.limits();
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
    if (res.warnings?.length) {
      box.append(h('ul', { class: 'banner warn workout-warnings' },
        res.warnings.map((warning) => h('li', null, warning))));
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
      h('tbody', null, rows))));
    if (res.steps.length > 80) {
      box.append(h('p', { class: 'muted' }, `… und ${res.steps.length - 80} weitere Schritte`));
    }
    preview.append(box);
    chart = profileChart(chartBox, res.profile_points);
    previewResult = res;
    ghost.refresh();
    drawLoad();
  }

  function drawLoad() {
    clear(loadBox);
    if (!selection) return;
    const active = ACTIVE_STATES.includes(ctx.snap?.state);
    const reason = course3d.unavailableReason();
    const disabled = !previewResult || loading || starting || active || !!reason;
    loadBox.append(h('div', { class: 'row' },
      h('button', { class: 'btn primary', type: 'button', disabled, onclick: doLoad },
        loading ? 'Laufband wird vorbereitet …' : 'Laden und Laufband vorbereiten')),
      reason ? h('p', { class: 'muted', role: 'status' }, reason) : null);
  }

  async function doLoad() {
    if (!selection || !previewResult || loading || starting || course3d.unavailableReason() || ACTIVE_STATES.includes(ctx.snap?.state)) return;
    const selected = selection;
    loading = true;
    preparedLoad = null;
    confirmedLoad = null;
    drawLoad();
    drawReady();
    try {
      const result = await selected.load(previewResult, { course3d: course3d.choice(), ghost: ghost.value() });
      ctx.setSnap(result.snapshot);
      if (selection !== selected || destroyed) return;
      preparedLoad = result.snapshot.load_id;
      const messages = result.prepare?.messages || [];
      if (!result.prepare?.ready) {
        ctx.notify(['Laufband nicht startbereit.', ...messages].join(' '), 'error');
      } else {
        ctx.notify('Training geladen. Jetzt Sicherheitsbestätigung und Start.', 'ok');
      }
    } catch (error) {
      if (selection === selected && !destroyed) {
        ctx.notify(error.message, 'error');
        if (selected.refreshOnConflict && error.status === 409) select(selected);
      }
    } finally {
      loading = false;
      if (!destroyed) {
        lastKey = keyOf();
        drawLoad();
        drawReady();
        if (selection === selected) confirmBox?.focus();
      }
    }
  }

  function isPrepared(snap) {
    if (loading || snap?.state !== 'ready' || !snap.load_id || snap.course_walk) return false;
    return selection ? snap.load_id === preparedLoad : allowExisting?.(snap);
  }

  function drawReady() {
    const snap = ctx.snap;
    clear(ready);
    confirmBox = null;
    if (ACTIVE_STATES.includes(snap?.state)) {
      confirmedLoad = null;
      ready.append(h('div', { class: 'card' }, h('p', null, `Es läuft bereits ein Training („${snap.workout?.name || ''}“, ${snap.state_text}).`),
        h('a', { class: 'btn primary', href: '#/live' }, 'Zur Live-Seite')));
      return;
    }
    if (snap?.course_walk && snap.state === 'ready') {      // Strecke ablaufen: kein START der App (Start an der Konsole)
      confirmedLoad = null;
      ready.append(h('div', { class: 'card' }, h('p', null, h('strong', null, 'Strecke ablaufen ist geladen.'), ' Das Band wird an der Konsole gestartet; die App sendet keinen START.'),
        h('a', { class: 'btn primary', href: '#/live' }, 'Zur Live-Seite')));
      return;
    }
    if (!isPrepared(snap)) {
      confirmedLoad = null;
      if (selection || allowExisting) {
        ready.append(h('p', { class: 'muted' }, 'Der Start ist erst möglich, wenn das Laufband für dieses Workout bereit ist.'));
        if (snap?.load_id && snap.load_id === preparedLoad && snap.hints?.length) {
          ready.append(h('ul', { class: 'hints' }, snap.hints.map((hint) => h('li', null, hint))));
        }
      }
      return;
    }
    const loadId = snap.load_id;
    confirmBox = h('input', { type: 'checkbox', id: 'confirm', checked: confirmedLoad === loadId, disabled: starting });
    const startBtn = h('button', { class: 'btn go workout-start', type: 'button',
      disabled: !confirmBox.checked || starting, onclick: () => doStart(loadId) }, 'START');
    confirmBox.addEventListener('change', () => {
      confirmedLoad = confirmBox.checked ? loadId : null;
      startBtn.disabled = !confirmBox.checked || starting;
    });
    ready.append(h('div', { class: 'card sel' },
      h('p', null, h('strong', null, snap.workout.name), ' für ', h('strong', null, snap.user.name)),
      snap.hints?.length ? h('ul', { class: 'hints' }, snap.hints.map((hint) => h('li', null, hint))) : null,
      h('label', { class: 'check', for: 'confirm' }, confirmBox, h('span', null, 'Das Band ist frei, niemand steht darauf, und der Not-Stopp-Schlüssel ist befestigt (in Reichweite).')),
      startBtn));
  }

  async function doStart(loadId) {
    if (starting || confirmedLoad !== loadId || ctx.snap?.load_id !== loadId || !isPrepared(ctx.snap)) return;
    starting = true;
    confirmedLoad = null;
    drawLoad();
    drawReady();
    try {
      ctx.setSnap(await api.start(loadId));
      if (!destroyed) location.hash = '#/live';
    } catch (error) {
      if (!destroyed) ctx.notify(error.message, 'error');
    } finally {
      starting = false;
      if (!destroyed) {
        drawLoad();
        drawReady();
      }
    }
  }

  // Nur bei relevanten Änderungen neu zeichnen, damit die Bestätigung beim Tippen erhalten bleibt.
  const keyOf = () => {
    const snap = ctx.snap;
    return snap ? [snap.state, snap.load_id, (snap.hints || []).join('|')].join('~') : '';
  };
  let lastKey = keyOf();
  const off = ctx.on(() => {
    const key = keyOf();
    if (key === lastKey) return;
    lastKey = key;
    if (loading || starting) return;
    drawLoad();
    drawReady();
  });
  drawReady();
  return {
    choices, select,
    destroy() {
      destroyed = true;
      off();
      chart?.destroy();
    },
  };
}
