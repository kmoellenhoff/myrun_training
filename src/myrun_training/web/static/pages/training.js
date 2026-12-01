// Training aus dem Kalender oder der Bibliothek wählen.
import { api } from '../api.js';
import { dateKey, todayRuns, calendarSelection, plannedRun } from '../calendar-runs.js';
import { workoutLaunch } from '../workout-launch.js';
import { courseWalkLaunch } from '../course-walk-launch.js';      // Strecke ablaufen
import { ctx } from '../ctx.js';
import { h, clear, dur, km, store } from '../util.js';

export function mount(view, { query }) {
  let userId = query.get('user') || store('myrun.user') || '';
  let selectedWorkout = query.get('workout') || '', workouts = [], eventButton = null, revision = 0;
  const userSelect = h('select', { id: 'user', disabled: true });
  const today = h('div', { role: 'status' }, h('p', { class: 'muted' }, 'Nutzer werden geladen …'));
  const list = h('div');
  const preview = h('div', { id: 'training-preview', role: 'status' });
  const loadBox = h('div');
  const ready = h('div');
  const launch = workoutLaunch({ preview, loadBox, ready, getUser: () => userId, allowExisting: (snap) => snap.user?.id === userId });
  const details = h('div', { class: 'workout-details' }, preview, launch.choices, loadBox, h('h2', null, 'Start'), ready);
  const library = h('div', null, h('h2', null, 'Bibliothek'), list, details);

  // ===== Strecke ablaufen Anfang: zweite Wahl neben „Workout“ (ohne Workout, Start/Stop/Tempo an der Konsole) =====
  const walk = courseWalkLaunch({ getUser: () => userId });
  const todayCard = h('section', { class: 'card today-runs' }, h('h2', null, 'Heute geplant'), today);
  let mode = query.get('modus') === 'strecke' ? 'walk' : (store('myrun.training_mode') === 'walk' ? 'walk' : 'workout');
  const modeBtns = {
    workout: h('button', { class: 'btn', type: 'button', id: 'mode-workout', onclick: () => setMode('workout') }, 'Workout'),
    walk: h('button', { class: 'btn', type: 'button', id: 'mode-walk', onclick: () => setMode('walk') }, 'Strecke ablaufen'),
  };
  const modeBar = h('div', { class: 'row', role: 'group', 'aria-label': 'Art des Trainings' }, modeBtns.workout, modeBtns.walk);
  function setMode(next) {
    mode = next;
    store('myrun.training_mode', next);
    for (const [k, b] of Object.entries(modeBtns)) { b.classList.toggle('primary', k === mode); b.setAttribute('aria-pressed', String(k === mode)); }
    todayCard.hidden = library.hidden = mode === 'walk';
    walk.el.hidden = mode !== 'walk';
  }
  // ===== Strecke ablaufen Ende =====

  view.append(h('h1', null, 'Training wählen'),
    h('label', { for: 'user' }, 'Wer läuft?'), userSelect, modeBar,
    todayCard, library, walk.el);
  setMode(mode);

  const initial = revision;
  api.users().then((users) => {
    if (initial !== revision) return;
    if (!users.some((user) => user.id === userId)) userId = users[0]?.id || '';
    for (const user of users) userSelect.append(h('option', { value: user.id }, user.name));
    userSelect.value = userId;
    userSelect.disabled = !users.length;
    walk.restore();
    refresh();
  }).catch((error) => {
    if (initial === revision) clear(today).append(h('p', { class: 'muted' }, error.message));
  });

  userSelect.addEventListener('change', () => {
    userId = userSelect.value;
    store('myrun.user', userId);
    selectedWorkout = '';
    walk.restore();
    refresh();
  });

  function refresh() {
    const current = ++revision;
    const user = userId;
    resetEventButton();
    workouts = [];
    launch.select(null);
    library.append(details);
    clear(list);
    if (!user) {
      clear(today).append(h('p', { class: 'muted' }, 'Es gibt noch keinen Nutzer.'),
        h('a', { class: 'btn', href: '#/nutzer' }, 'Nutzer anlegen'));
      return;
    }
    loadToday(user, current);
    loadLibrary(user, current);
  }

  async function loadToday(user, current) {
    const day = dateKey(new Date());
    clear(today).append(h('p', { class: 'muted' }, 'Kalender wird geladen …'));
    try {
      const { events } = await todayRuns(user, day);
      if (current !== revision) return;
      clear(today);
      if (!events.length) today.append(h('p', { class: 'muted' }, 'Heute ist kein Lauf geplant.'));
      for (const event of events) {
        const action = h('button', { type: 'button', class: 'btn small primary',
          'aria-expanded': 'false', 'aria-controls': 'training-preview' }, 'Training prüfen');
        const row = plannedRun(event, action);
        action.addEventListener('click', () => {
          if (eventButton === action) return;
          resetEventButton();
          eventButton = action;
          action.setAttribute('aria-expanded', 'true');
          selectedWorkout = '';
          drawList();
          row.append(details);
          launch.select(calendarSelection(user, event));
        });
        today.append(row);
      }
    } catch (error) {
      if (current === revision) clear(today).append(h('p', { class: 'muted' }, error.message));
    }
  }

  async function loadLibrary(user, current) {
    try {
      const result = await api.workouts(user);
      if (current !== revision) return;
      workouts = result;
    } catch (error) {
      if (current !== revision) return;
      ctx.notify(error.message, 'error');
      workouts = [];
    }
    drawList();
    if (workouts.some((workout) => workout.id === selectedWorkout && !workout.error)) selectLibraryWorkout(selectedWorkout);
  }

  function resetEventButton() {
    if (eventButton) eventButton.setAttribute('aria-expanded', 'false');
    eventButton = null;
  }

  function selectLibraryWorkout(id) {
    resetEventButton();
    library.append(details);
    const user = userId;
    launch.select({
      preview: () => api.resolved(id, user),
      load: (_, { course3d, ghost }) => api.load(user, id, course3d, ghost),
    });
  }

  function drawList() {
    clear(list);
    if (!workouts.length) list.append(h('p', { class: 'muted' }, 'Keine Workouts in der Bibliothek.'), h('a', { class: 'btn', href: '#/editor' }, 'Workout anlegen'));
    for (const workout of workouts) {
      if (workout.error) {
        list.append(h('div', { class: 'card err' }, `${workout.name}: ${workout.error}`));
        continue;
      }
      const selected = workout.id === selectedWorkout;
      const radio = h('input', { type: 'radio', name: 'wk', value: workout.id, checked: selected });
      const card = h('label', { class: 'card workout-choice' + (selected ? ' sel' : '') }, radio,
        h('span', null, h('strong', null, workout.name), h('br'),
          h('span', { class: 'muted num' }, [
            workout.est_duration_s != null ? 'ca. ' + dur(workout.est_duration_s) : null,
            workout.est_distance_m ? km(workout.est_distance_m) + ' km' : null,
            `${workout.segments} Segmente`,
          ].filter(Boolean).join(' · ') + ' '),
          (workout.tags || []).map((tag) => h('span', { class: 'tag' }, tag))));
      radio.addEventListener('change', () => {
        selectedWorkout = workout.id;
        drawList();
        selectLibraryWorkout(workout.id);
      });
      list.append(card);
    }
  }

  return { destroy() { revision++; launch.destroy(); walk.destroy(); } };
}
