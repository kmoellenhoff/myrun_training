// Strecke ablaufen: Insel und Route wählen und laden, ohne Workout. Das Band startet die App („Start“, wie bei Workouts; die
// Konsole ignoriert die Starttaste, solange die App das Laufband steuert); Tempo danach per App oder Konsole, die Steigung
// kommt aus dem Gelände der Route.
// Diese Datei bereitet nur das Laden vor; die Bedienung während des Laufs steht auf der Live-Seite.
import { api } from './api.js';
import { ctx } from './ctx.js';
import { createCourseChooser } from './course-choice-ui.js';
import { createGhostChooser } from './ghost-ui.js';
import { h, clear, ACTIVE_STATES } from './util.js';

export function courseWalkLaunch({ getUser, wizard = false, onStateChange = null, getSport = () => 'run' }) {
  let loading = false, destroyed = false, starting = false, confirmedLoad = null;
  const notifyChange = () => { if (!destroyed) onStateChange?.(); };
  const loadBox = h('div'), ready = h('div', { role: 'status' });
  const course = createCourseChooser(getUser, () => { if (!destroyed) { ghost.refresh(); drawLoad(); notifyChange(); } },
    { idPrefix: 'walk3d', storagePrefix: 'myrun.walk3d', courseWalk: true, getSport });
  const ghost = createGhostChooser(getUser, () => course.choice(), () => 'strecke-ablaufen',
    { idPrefix: 'walk-ghost', storagePrefix: 'myrun.walkghost', getSport });
  course.box.addEventListener('change', () => { ghost.refresh(); drawLoad(); notifyChange(); });
  ghost.box.addEventListener('change', notifyChange);
  const heading = h('h2', null, 'Strecke ablaufen');
  const intro = h('p', null, 'Kein Workout: Du startest das Band mit „Start“, das Tempo stellst du danach per App oder an der Konsole ein. Die App zeichnet auf und ',
      'setzt die Steigung nach dem Gelände der gewählten Route (bergab 0 %). Es gibt kein Zeitlimit und kein automatisches Ende; ',
      'beendet wird nur nach einer Pause mit Rückfrage.');
  const INTRO_RUN = intro.textContent;
  const INTRO_BIKE = 'Kein Workout: Du fährst frei auf der gewählten Strecke. Im ERG-Modus stellst du die Zielleistung selbst ein, im Steigungsmodus '
    + 'folgt die Rolle dem Gelände und du schaltest per Gang. Es gibt kein Zeitlimit; beendet wird nur nach einer Pause mit Rückfrage.';
  function refreshSport() {
    const bike = getSport() === 'bike';
    heading.textContent = bike ? 'Freies Fahren' : 'Strecke ablaufen';
    intro.textContent = bike ? INTRO_BIKE : INTRO_RUN;
    course.refreshSport?.();
    ghost.refresh();
  }
  const el = h('section', { class: 'card course-walk', id: 'course-walk' },
    heading, intro, course.box, ghost.box, ...(wizard ? [] : [loadBox, ready]));

  function drawLoad() {
    if (wizard) return;
    clear(loadBox);
    const active = ACTIVE_STATES.includes(ctx.snap?.state);
    const reason = course.unavailableReason();
    loadBox.append(h('div', { class: 'row' },
      h('button', { class: 'btn primary', type: 'button', id: 'walk-load', disabled: !getUser() || loading || active || !!reason, onclick: doLoad },
        loading ? 'Laufband wird vorbereitet …' : 'Laden und Laufband vorbereiten')));
    if (reason) loadBox.append(h('p', { class: 'muted', role: 'status' }, reason));
  }

  async function doLoad() {
    const choice = course.choice();
    if (loading || !choice || !getUser() || ACTIVE_STATES.includes(ctx.snap?.state)) return;
    loading = true; drawLoad(); drawReady();
    try {
      const result = await api.loadCourse(getUser(), choice, ghost.value(), getSport());
      ctx.setSnap(result.snapshot);
      if (!result.prepare?.ready) ctx.notify(['Laufband nicht startbereit.', ...(result.prepare?.messages || [])].join(' '), 'error');
      else ctx.notify('Strecke geladen. Jetzt mit „Start“ das Band starten.', 'ok');
    } catch (error) {
      if (!destroyed) ctx.notify(error.message, 'error');
    } finally {
      loading = false;
      if (!destroyed) { drawLoad(); drawReady(); }
    }
  }

  async function doStart(loadId) {
    if (starting || confirmedLoad !== loadId || ctx.snap?.load_id !== loadId || ctx.snap?.state !== 'ready') return;
    starting = true;
    confirmedLoad = null;
    drawReady();
    try {
      ctx.setSnap(await api.start(loadId));
      if (!destroyed) location.hash = '#/live';
    } catch (error) {
      if (!destroyed) ctx.notify(error.message, 'error');
    } finally {
      starting = false;
      if (!destroyed) drawReady();
    }
  }

  function drawReady() {
    if (wizard) return;
    const snap = ctx.snap;
    clear(ready);
    if (!snap?.course_walk) return;
    if (snap.state === 'ready') {
      const loadId = snap.load_id;
      const confirm = h('input', { type: 'checkbox', id: 'walk-start-confirm', checked: confirmedLoad === loadId, disabled: starting });
      const startBtn = h('button', { class: 'btn go workout-start', type: 'button', id: 'walk-start-btn', disabled: !confirm.checked || starting, onclick: () => doStart(loadId) }, 'Start');
      confirm.addEventListener('change', () => { confirmedLoad = confirm.checked ? loadId : null; startBtn.disabled = !confirm.checked || starting; });
      ready.append(h('div', { class: 'card sel' },
        h('p', null, h('strong', null, 'Strecke ablaufen: mit „Start“ das Band starten.'), ` ${snap.workout?.name || ''} ist bereit. Tempo per App oder Konsole, Steigung aus dem Gelände.`),
        snap.limits ? h('p', { class: 'muted' }, `Tempo-Grenze ${String(snap.limits.max_speed_kmh).replace('.', ',')} km/h: Stellst du mehr ein, setzt die App das Tempo auf die Grenze zurück.`) : null,
        h('label', { class: 'check', for: 'walk-start-confirm' }, confirm, h('span', null, 'Das Band ist frei, niemand steht darauf, und der Not-Stopp-Schlüssel ist befestigt (in Reichweite).')),
        startBtn,
        h('a', { class: 'btn', href: '#/live' }, 'Zur Live-Seite')));
    } else if (ACTIVE_STATES.includes(snap.state)) {
      ready.append(h('div', { class: 'card' }, h('p', null, `Es läuft bereits ein Training („${snap.workout?.name || ''}“, ${snap.state_text}).`),
        h('a', { class: 'btn primary', href: '#/live' }, 'Zur Live-Seite')));
    }
  }

  const keyOf = () => { const s = ctx.snap; return s ? [s.state, s.load_id, !!s.course_walk].join('~') : ''; };
  let lastKey = keyOf();
  const off = ctx.on(() => {
    const k = keyOf();
    if (k === lastKey) return;
    lastKey = k;
    if (!loading) { drawLoad(); drawReady(); }
  });
  drawLoad(); drawReady();
  return {
    el,
    restore() { course.restore(); ghost.restore(); drawLoad(); notifyChange(); },
    snapshot() { return { course: course.snapshot(), ghost: ghost.snapshot() }; },
    applySnapshot(value) { if (value) { course.applySnapshot(value.course); ghost.applySnapshot(value.ghost); } },
    canProceed() {
      return Boolean(getUser() && course.choice() && !course.unavailableReason());
    },
    unavailableReason() {
      return course.unavailableReason() || (!getUser() ? 'Bitte zuerst einen Nutzer wählen.' : !course.choice() ? 'Strecken werden noch geladen …' : null);
    },
    refreshSport,
    summary() {
      return { name: getSport() === 'bike' ? 'Freies Fahren' : 'Strecke ablaufen', course3d: course.choice(), ghost: ghost.value(), courseWalk: true };
    },
    async loadSelected() {
      if (!getUser()) throw new Error('Kein Nutzer ausgewählt.');
      const reason = course.unavailableReason();
      if (reason) throw new Error(reason);
      const choice = course.choice();
      if (!choice) throw new Error('Keine Strecke ausgewählt.');
      const result = await api.loadCourse(getUser(), choice, ghost.value(), getSport());
      ctx.setSnap(result.snapshot);
      return result;
    },
    destroy() { destroyed = true; off(); },
  };
}
