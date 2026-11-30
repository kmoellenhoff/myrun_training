// Training aus dem Kalender oder der Bibliothek wählen.
import { api } from '../api.js';
import { dateKey, todayRuns, calendarSelection, plannedRun } from '../calendar-runs.js';
import { workoutLaunch } from '../workout-launch.js';
import { ctx } from '../ctx.js';
import { h, clear, dur, km, store } from '../util.js';
import { savedStrength, strengthKey } from '../island-mode.js';      // H11b
import { createGhostChooser } from '../ghost-ui.js';      // H12

const ISLAND_KINDS = ['island_fixed', 'island_follow', 'island_terrain'];
const COURSE3D_OPTIONS = [
  ['none', 'keine'],
  ['island_fixed', 'Klaus Island – feste Kulisse'],
  ['island_follow', 'Klaus Island – Weg folgt Band'],
  ['island_terrain', 'Klaus Island – Insel steuert Steigung'],
  ['workout_generated', 'Strecke pro Workout'],
  ['loop_adapted', 'Runde an Workout angepasst'],
  ['track_400', '400-m-Bahn'],
];

// Auswahl der 3D-Strecke beim Laden (nur Anzeige auf der Seite „Strecke 3D“); Wahl je Nutzer im Browser gemerkt.
function courseChooser(getUser) {
  const select = h('select', { id: 'course3d' }, COURSE3D_OPTIONS.map(([value, text]) => h('option', { value }, text)));
  const loopKm = h('input', { id: 'course3d-km', type: 'number', min: '1', max: '50', step: '0.5', value: '5', class: 'num' });
  const loopRow = h('label', { for: 'course3d-km' }, 'Länge der Runde (km) ', loopKm);
  // H11b: Route vorab wählen (nur Klaus Island) und Stärke der Geländesteigung (nur „Insel steuert Steigung“)
  const routeSelect = h('select', { id: 'course3d-route' }, h('option', { value: '' }, 'Standardweg (Küstenrunde)'));
  const routeRow = h('label', { for: 'course3d-route' }, 'Route ', routeSelect);
  const strengthInput = h('input', { id: 'course3d-strength', type: 'range', min: '0', max: '100', step: '5', value: '100' });
  const strengthOut = h('output', { class: 'num', for: 'course3d-strength' }, '100 %');
  const strengthRow = h('label', { for: 'course3d-strength' }, 'Gelände-Steigung 0–100 % ', strengthInput, ' ', strengthOut);
  const box = h('div', { class: 'card course3d-choice' },
    h('label', { for: 'course3d' }, '3D-Strecke'), select, loopRow, routeRow, strengthRow,
    h('p', { class: 'muted' }, 'Anzeige auf der Seite Strecke 3D. Die Steuerung des Laufbands bleibt unverändert.'));
  let generators = null;       // null: noch unbekannt oder nicht erreichbar
  let routes = [];             // Routen des Wegenetzes von Klaus Island
  const key = () => `myrun.course3d.${getUser()}`;
  const routeKey = () => `myrun.course3d_route.${getUser()}`;

  function sync() {
    for (const option of select.options) {
      if (option.value !== 'loop_adapted') continue;
      option.disabled = !(generators && generators.includes('loop_adapted'));
      option.textContent = 'Runde an Workout angepasst (x km)' + (option.disabled ? ' – noch nicht verfügbar' : '');
    }
    if (select.selectedOptions[0]?.disabled) select.value = 'none';
    loopRow.hidden = select.value !== 'loop_adapted';
    routeRow.hidden = !ISLAND_KINDS.includes(select.value) || !routes.length;
    strengthRow.hidden = select.value !== 'island_terrain';
  }
  function fillRoutes() {
    const saved = store(routeKey()) || '';
    routeSelect.replaceChildren(h('option', { value: '' }, 'Standardweg (Küstenrunde)'),
      ...routes.map((r) => h('option', { value: r.id }, `${r.name} (${(r.length_m / 1000).toFixed(1).replace('.', ',')} km)`)));
    routeSelect.value = routes.some((r) => r.id === saved) ? saved : '';
  }
  function save() {
    store(key(), JSON.stringify({ kind: select.value, loop_km: Number(loopKm.value) }));
  }
  function restore() {
    let saved = null;
    try { saved = JSON.parse(store(key()) || 'null'); } catch (e) { saved = null; }
    select.value = COURSE3D_OPTIONS.some(([value]) => value === saved?.kind) ? saved.kind : 'none';
    if (Number.isFinite(saved?.loop_km)) loopKm.value = String(saved.loop_km);
    fillRoutes();
    strengthInput.value = String(savedStrength(getUser()));
    strengthOut.textContent = `${strengthInput.value} %`;
    sync();
  }
  select.addEventListener('change', () => { sync(); save(); });
  loopKm.addEventListener('change', save);
  routeSelect.addEventListener('change', () => store(routeKey(), routeSelect.value));
  strengthInput.addEventListener('input', () => { strengthOut.textContent = `${strengthInput.value} %`; });
  strengthInput.addEventListener('change', () => store(strengthKey(getUser()), strengthInput.value));
  api.courses3d().then((res) => {
    generators = res.generators || [];
    routes = ((res.courses || []).find((c) => c.id === 'klaus_island') || {}).routes || [];
    restore();
  }).catch(() => { generators = null; sync(); });
  sync();
  return {
    box, restore,
    choice() {
      if (select.value === 'none') return null;
      if (select.value === 'loop_adapted') return { kind: select.value, loop_km: Number(loopKm.value) };
      const out = { kind: select.value };
      if (ISLAND_KINDS.includes(select.value)) {
        if (routeSelect.value) out.route_id = routeSelect.value;
        if (select.value === 'island_terrain') out.terrain_strength_pct = Number(strengthInput.value);
      }
      return out;
    },
  };
}

export function mount(view, { query }) {
  let userId = query.get('user') || store('myrun.user') || '';
  let selectedWorkout = query.get('workout') || '', workouts = [], eventButton = null, revision = 0;
  const userSelect = h('select', { id: 'user', disabled: true });
  const today = h('div', { role: 'status' }, h('p', { class: 'muted' }, 'Nutzer werden geladen …'));
  const list = h('div');
  const preview = h('div', { id: 'training-preview', role: 'status' });
  const loadBox = h('div');
  const ready = h('div');
  const launch = workoutLaunch({ preview, loadBox, ready, allowExisting: (snap) => snap.user?.id === userId });
  const course3d = courseChooser(() => userId);
  const ghost = createGhostChooser(() => userId, () => course3d.choice(), () => selectedWorkout);      // H12: Geister-Läufer
  course3d.box.addEventListener('change', () => ghost.refresh());
  const details = h('div', { class: 'workout-details' }, preview, course3d.box, ghost.box, loadBox, h('h2', null, 'Start'), ready);
  const library = h('div', null, h('h2', null, 'Bibliothek'), list, details);

  view.append(h('h1', null, 'Training wählen'),
    h('label', { for: 'user' }, 'Wer läuft?'), userSelect,
    h('section', { class: 'card today-runs' }, h('h2', null, 'Heute geplant'), today),
    library);

  const initial = revision;
  api.users().then((users) => {
    if (initial !== revision) return;
    if (!users.some((user) => user.id === userId)) userId = users[0]?.id || '';
    for (const user of users) userSelect.append(h('option', { value: user.id }, user.name));
    userSelect.value = userId;
    userSelect.disabled = !users.length;
    course3d.restore();
    ghost.restore();
    refresh();
  }).catch((error) => {
    if (initial === revision) clear(today).append(h('p', { class: 'muted' }, error.message));
  });

  userSelect.addEventListener('change', () => {
    userId = userSelect.value;
    store('myrun.user', userId);
    course3d.restore();
    ghost.restore();
    selectedWorkout = '';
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
    ghost.refresh();
    launch.select({ preview: () => api.resolved(id, user), load: () => api.load(user, id, course3d.choice(), ghost.value()) });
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

  return { destroy() { revision++; launch.destroy(); } };
}
