// Strecke ablaufen: Insel und Route wählen und laden, ohne Workout. Start, Stop und Tempo stellst du an der Konsole des
// Laufbands ein (die App sendet keinen START und keine Tempo-Befehle); die Steigung kommt aus dem Gelände der Route.
// Diese Datei bereitet nur das Laden vor; die Bedienung während des Laufs steht auf der Live-Seite.
import { api } from './api.js';
import { ctx } from './ctx.js';
import { createCourseChooser } from './course-choice-ui.js';
import { createGhostChooser } from './ghost-ui.js';
import { h, clear, ACTIVE_STATES } from './util.js';

export function courseWalkLaunch({ getUser }) {
  let loading = false, destroyed = false;
  const loadBox = h('div'), ready = h('div', { role: 'status' });
  const course = createCourseChooser(getUser, () => { if (!destroyed) { ghost.refresh(); drawLoad(); } },
    { idPrefix: 'walk3d', storagePrefix: 'myrun.walk3d', courseWalk: true });
  const ghost = createGhostChooser(getUser, () => course.choice(), () => 'strecke-ablaufen',
    { idPrefix: 'walk-ghost', storagePrefix: 'myrun.walkghost' });
  course.box.addEventListener('change', () => { ghost.refresh(); drawLoad(); });
  const el = h('section', { class: 'card course-walk', id: 'course-walk' },
    h('h2', null, 'Strecke ablaufen'),
    h('p', null, 'Kein Workout: Du startest und stoppst das Band an der Konsole und stellst dort auch das Tempo ein. Die App zeichnet auf und ',
      'setzt die Steigung nach dem Gelände der gewählten Route (bergab 0 %). Es gibt kein Zeitlimit und kein automatisches Ende; ',
      'beendet wird nur nach einer Pause mit Rückfrage.'),
    course.box, ghost.box, loadBox, ready);

  function drawLoad() {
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
      const result = await api.loadCourse(getUser(), choice, ghost.value());
      ctx.setSnap(result.snapshot);
      if (!result.prepare?.ready) ctx.notify(['Laufband nicht startbereit.', ...(result.prepare?.messages || [])].join(' '), 'error');
      else ctx.notify('Strecke geladen. Jetzt das Band an der Konsole starten.', 'ok');
    } catch (error) {
      if (!destroyed) ctx.notify(error.message, 'error');
    } finally {
      loading = false;
      if (!destroyed) { drawLoad(); drawReady(); }
    }
  }

  function drawReady() {
    const snap = ctx.snap;
    clear(ready);
    if (!snap?.course_walk) return;
    if (snap.state === 'ready') {
      ready.append(h('div', { class: 'card sel' },
        h('p', null, h('strong', null, 'Band an der Konsole starten.'), ` ${snap.workout?.name || ''} ist bereit. Sobald das Band läuft, beginnt die Aufzeichnung automatisch; die App sendet keinen START.`),
        snap.limits ? h('p', { class: 'muted' }, `Tempo-Grenze ${String(snap.limits.max_speed_kmh).replace('.', ',')} km/h: Stellst du an der Konsole mehr ein, setzt die App das Tempo auf die Grenze zurück.`) : null,
        h('a', { class: 'btn go', href: '#/live' }, 'Zur Live-Seite')));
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
    restore() { course.restore(); ghost.restore(); drawLoad(); },
    destroy() { destroyed = true; off(); },
  };
}
