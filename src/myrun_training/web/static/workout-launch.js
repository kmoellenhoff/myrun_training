// Gemeinsame Vorschau und Startfreigabe für Bibliothek und Kalender.
import { api } from './api.js';
import { ctx } from './ctx.js';
import { profileChart, powerProfileChart, legend } from './chart.js';
import { bikeProfilePoints, formatPowerTarget } from './bike-ui-model.js';
import { createCourseChooser } from './course-choice-ui.js';
import { createGhostChooser } from './ghost-ui.js';
import { h, clear, num, dur, km, pace, ACTIVE_STATES } from './util.js';

export function workoutLaunch({ preview, loadBox = null, ready = null, getUser, allowExisting = null, wizard = false, onStateChange = null, getSport = () => 'run', getFtp = () => null }) {
  let selection = null, chart = null, previewResult = null, preparedLoad = null;
  let loading = false, starting = false, destroyed = false;
  let confirmBox = null, confirmedLoad = null;
  let restoredUser;
  const notifyChange = () => { if (!destroyed) onStateChange?.(); };
  const course3d = createCourseChooser(getUser, () => { if (!destroyed) { ghost.refresh(); drawLoad(); notifyChange(); } }, { getSport });
  const ghost = createGhostChooser(getUser, () => course3d.choice(), () => previewResult?.workout.id, { getSport });
  const choices = h('div', null, course3d.box, ghost.box);
  course3d.box.addEventListener('change', () => { ghost.refresh(); drawLoad(); notifyChange(); });
  ghost.box.addEventListener('change', notifyChange);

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
      course3d.refreshSport?.();
      ghost.refresh();
    }
    if (chart) { chart.destroy(); chart = null; }
    clear(preview);
    drawLoad();
    drawReady();
    notifyChange();
    if (next) showPreview(next);
  }

  async function showPreview(next) {
    preview.append(h('p', { class: 'muted' }, 'Vorschau wird berechnet …'));
    let res;
    try { res = await next.preview(); } catch (error) {
      if (selection === next && !destroyed) {
        clear(preview).append(h('p', { class: 'banner warn' }, error.message),
          h('button', { class: 'btn small', type: 'button', onclick: () => select(next) }, 'Vorschau erneut laden'));
        notifyChange();
      }
      return;
    }
    if (selection !== next || destroyed) return;
    clear(preview);
    if (getSport() === 'bike') { showBikePreview(res); return; }
    const lim = res.limits || ctx.limits();
    const sm = res.summary;
    const over = lim ? res.steps.filter((s) => Math.max(s.speed_start_kmh || 0, s.speed_end_kmh || 0) > lim.max_speed_kmh + 1e-9) : [];
    const box = h('div', { class: 'card' },
      h('strong', null, res.workout.name), res.workout.description ? h('p', { class: 'muted' }, res.workout.description) : null,
      h('p', { class: 'num' }, `Dauer ca. ${dur(sm.total_est_duration_s)} · Distanz ca. ${km(sm.total_est_distance_m)} km · Höchsttempo ${num(sm.max_speed_kmh)} km/h · Höchststeigung ${num(sm.max_incline_pct)} %`));
    if (over.length && lim) {
      box.append(h('div', { class: 'banner warn' },
        h('strong', null, 'Grenze: '),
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
    notifyChange();
  }

  // Rad: Watt-/%-FTP-Vorschau, keine Tempo-/Steigungsangaben; der Server begrenzt nur auf den Gerätebereich der Rolle.
  function showBikePreview(res) {
    const ftp = getFtp();
    const steps = res.steps || [];
    const sm = res.summary || {};
    const box = h('div', { class: 'card' },
      h('strong', null, res.workout.name), res.workout.description ? h('p', { class: 'muted' }, res.workout.description) : null,
      h('p', { class: 'num' }, `Dauer ca. ${dur(sm.total_est_duration_s)}${ftp ? ` · FTP ${Math.round(ftp)} W` : ''}`));
    if (!ftp && steps.some((s) => s.power_w_start == null)) {
      box.append(h('div', { class: 'banner warn bike-ftp-missing' }, 'FTP fehlt im Profil – %-FTP-Ziele lassen sich nicht in Watt umrechnen. ',
        h('a', { href: wizard ? '#/einstellungen/nutzer?from=start' : '#/einstellungen/nutzer' }, 'FTP im Profil eintragen')));
    }
    if (res.warnings?.length) box.append(h('ul', { class: 'banner warn workout-warnings' }, res.warnings.map((w) => h('li', null, w))));
    const chartBox = h('div');
    const rows = steps.slice(0, 80).map((s) => h('tr', null,
      h('td', null, s.label || `Schritt ${s.index}`),
      h('td', { class: 'num' }, s.duration_s != null ? dur(s.duration_s) : '–'),
      h('td', { class: 'num' }, formatPowerTarget(s, ftp))));
    box.append(chartBox, legend([['#6be37a', 'Leistung W']]),
      h('div', { class: 'tablewrap' }, h('table', null,
        h('thead', null, h('tr', null, h('th', null, 'Schritt'), h('th', null, 'Dauer'), h('th', null, 'Ziel'))),
        h('tbody', null, rows))));
    if (steps.length > 80) box.append(h('p', { class: 'muted' }, `… und ${steps.length - 80} weitere Schritte`));
    preview.append(box);
    const prof = bikeProfilePoints(steps);
    chart = prof.points.length ? powerProfileChart(chartBox, prof.points) : null;
    previewResult = res;
    ghost.refresh();
    drawLoad();
    notifyChange();
  }

  function drawLoad() {
    if (wizard || !loadBox) return;
    clear(loadBox);
    if (!selection) return;
    const active = ACTIVE_STATES.includes(ctx.snap?.state);
    const reason = course3d.unavailableReason();
    const disabled = !previewResult || loading || starting || active || !!reason;
    const bike = getSport() === 'bike';
    loadBox.append(h('div', { class: 'row' },
      h('button', { class: 'btn primary', type: 'button', disabled, onclick: doLoad },
        loading ? (bike ? 'Rolle wird vorbereitet …' : 'Laufband wird vorbereitet …')
          : (bike ? 'Laden und Rolle vorbereiten' : 'Laden und Laufband vorbereiten'))),
      reason ? h('p', { class: 'muted', role: 'status' }, reason) : null);
  }

  async function doLoad() {
    if (!selection || !previewResult || loading || starting || course3d.unavailableReason() || ACTIVE_STATES.includes(ctx.snap?.state)) return;
    const selected = selection;
    const bike = getSport() === 'bike';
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
        ctx.notify([bike ? 'Rolle nicht startbereit.' : 'Laufband nicht startbereit.', ...messages].join(' '), 'error');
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
    if (wizard || !ready) return;
    const snap = ctx.snap;
    const bike = snap?.sport === 'bike' || getSport() === 'bike';
    clear(ready);
    confirmBox = null;
    if (ACTIVE_STATES.includes(snap?.state)) {
      confirmedLoad = null;
      ready.append(h('div', { class: 'card' }, h('p', null, `Es läuft bereits ein Training („${snap.workout?.name || ''}“, ${snap.state_text}).`),
        h('a', { class: 'btn primary', href: '#/live' }, 'Zur Live-Seite')));
      return;
    }
    if (snap?.course_walk && snap.state === 'ready') {      // Strecke ablaufen / Freies Fahren: „Start“ steht auf der Live-Seite
      confirmedLoad = null;
      ready.append(h('div', { class: 'card' },
        h('p', null, h('strong', null, bike ? 'Freies Fahren ist geladen.' : 'Strecke ablaufen ist geladen.'),
          bike ? ' Mit „Start“ (Live-Seite) losfahren.' : ' Mit „Start“ (Live-Seite oder Bereich „Strecke ablaufen“) das Band starten.'),
        h('a', { class: 'btn primary', href: '#/live' }, 'Zur Live-Seite')));
      return;
    }
    if (!isPrepared(snap)) {
      confirmedLoad = null;
      if (selection || allowExisting) {
        ready.append(h('p', { class: 'muted' }, bike
          ? 'Der Start ist erst möglich, wenn die Rolle für dieses Workout bereit ist.'
          : 'Der Start ist erst möglich, wenn das Laufband für dieses Workout bereit ist.'));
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
      h('label', { class: 'check', for: 'confirm' }, confirmBox, h('span', null, bike
        ? 'Rad sicher in der Rolle eingespannt, Umfeld frei.'
        : 'Das Band ist frei, niemand steht darauf, und der Not-Stopp-Schlüssel ist befestigt (in Reichweite).')),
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
    reset() { select(null); restoredUser = undefined; },
    snapshot() { return { course: course3d.snapshot(), ghost: ghost.snapshot() }; },
    applySnapshot(value) { if (value) { course3d.applySnapshot(value.course); ghost.applySnapshot(value.ghost); } },
    canProceed() {
      return Boolean(selection && previewResult && !course3d.unavailableReason());
    },
    unavailableReason() {
      return course3d.unavailableReason() || (!selection ? 'Bitte zuerst ein Workout wählen.' : !previewResult ? 'Vorschau wird noch geladen …' : null);
    },
    summary() {
      return previewResult ? {
        name: previewResult.workout?.name || '',
        duration_s: previewResult.summary?.total_est_duration_s ?? null,
        distance_m: previewResult.summary?.total_est_distance_m ?? null,
        course3d: course3d.choice(),
        ghost: ghost.value(),
      } : null;
    },
    async loadSelected() {
      if (!selection || !previewResult) throw new Error('Kein Workout ausgewählt.');
      const reason = course3d.unavailableReason();
      if (reason) throw new Error(reason);
      const result = await selection.load(previewResult, { course3d: course3d.choice(), ghost: ghost.value() });
      ctx.setSnap(result.snapshot);
      preparedLoad = result.snapshot?.load_id || null;
      return result;
    },
    refreshSport() {
      course3d.refreshSport?.();
      ghost.refresh();
      drawLoad();
      drawReady();
    },
    destroy() {
      destroyed = true;
      off();
      chart?.destroy();
    },
  };
}
