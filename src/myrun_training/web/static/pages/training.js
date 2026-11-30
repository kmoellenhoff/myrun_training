// Training aus dem Kalender oder der Bibliothek wählen.
import { api } from '../api.js';
import { dateKey, todayRuns, calendarSelection, plannedRun } from '../calendar-runs.js';
import { workoutLaunch } from '../workout-launch.js';
import { ctx } from '../ctx.js';
import { h, clear, dur, km, store } from '../util.js';
import { savedStrength, strengthKey } from '../island-mode.js';      // H11b
import {
  DEFAULT_STATE, DEFAULT_ROUTE, LOOP_KM_DEFAULT, ISLANDS, isIsland, defaultRouteOf, showInclineQuestion, showViewQuestion,
  stateToChoice, restoreState, serializeState,
} from '../course-choice.js';      // H11c, H16b
import { createGhostChooser } from '../ghost-ui.js';      // H12

const ROUTE_NOTES = {
  kuestenrunde: 'Einmal rund um die Insel, die Standardstrecke.',
  stadion: 'Runden auf der 400-m-Bahn im Stadion am Salzmuschelkai.',
  // H16b: Vulkaninsel
  aschenkueste: 'Einmal rund um die Vulkaninsel, fast eben, die Standardstrecke.',
  lavafeldweg: 'Durch das Lavafeld Schwarzfurt auf dem unteren Hang, leicht wellig.',
  serpentinen: 'Serpentinen zum Kraterrand (bis ca. 10 %), kurz am Krater entlang, auf der anderen Seite hinunter.',
  kraterrunde: 'Wie die Serpentinen, aber einmal ganz um den Krater herum (Grog-Brauerei).',
  grosse_vulkanrunde: 'Lavafeld und Kraterrunde: alles, was die Vulkaninsel hat.',
};

// Name mit Länge: „Dorfrunde – 10,0 km“, „Stadion (400-m-Bahn) – 400 m“ (Namen mit Längenangabe bleiben, wie sie sind)
function routeLabel(r) {
  if (/\d\s*km/.test(r.name)) return r.name;
  const len = r.length_m < 1000 ? `${Math.round(r.length_m)} m` : `${(r.length_m / 1000).toFixed(1).replace('.', ',')} km`;
  return `${r.name} – ${len}`;
}

// Auswahl der 3D-Strecke beim Laden in drei Fragen (H11c): Strecke, Steigung, Darstellung. Die Abbildung auf die API
// steht in course-choice.js. Nur Anzeige auf der Seite „Strecke 3D“ (außer „aus dem Gelände der Insel“, H11b); die Wahl
// wird je Nutzer im Browser gemerkt.
function courseChooser(getUser) {
  let st = { ...DEFAULT_STATE };
  let generators = null;       // null: noch unbekannt oder nicht erreichbar
  let routesByIsland = {};     // Routen der Wegenetze je Insel (Schlüssel wie `course`: island | vulkaninsel)
  const routesOf = (course) => routesByIsland[course] || [];
  const key = () => `myrun.course3d.${getUser()}`;
  const routeKey = () => `myrun.course3d_route.${getUser()}`;
  const cards = [];            // { input, label, group, value }

  // eine anklickbare Karte (Einfachauswahl) mit Titel und einer Erklärzeile
  function card(group, value, title, text, extra) {
    const input = h('input', { type: 'radio', name: `course3d-${group}`, value, id: `course3d-${group}-${value}` });
    const label = h('label', { class: 'choice-card', for: input.id }, input,
      h('span', { class: 'choice-text' }, h('strong', null, title), h('span', { class: 'muted' }, text)));
    cards.push({ input, label, group, value });
    input.addEventListener('change', () => { st = { ...st, [group]: value }; if (group === 'course') fillRoutes(); sync(); save(); });
    return { label, input, extra };
  }
  const group = (name, ...kids) => h('div', { class: 'choice-cards', role: 'radiogroup', 'aria-label': name }, ...kids);

  // 1. Strecke
  const routeSelect = h('select', { id: 'course3d-route' }, h('option', { value: DEFAULT_ROUTE }, 'Küstenrunde 10 km'));
  const routeNote = h('p', { class: 'muted choice-note' });
  const routeRow = h('div', { class: 'choice-sub' }, h('label', { for: 'course3d-route' }, 'Route'), routeSelect, routeNote);
  const loopBox = h('input', { type: 'checkbox', id: 'course3d-loop' });
  const loopKm = h('input', { id: 'course3d-km', type: 'number', min: '1', max: '50', step: '0.5', value: String(LOOP_KM_DEFAULT), class: 'num' });
  const loopNote = h('span', { class: 'muted' });
  const loopRow = h('div', { class: 'choice-sub' },
    h('label', { class: 'inline', for: 'course3d-loop' }, loopBox, ' als Runde von '), loopKm, ' km', loopNote);
  const cIsland = card('course', 'island', 'Klaus Island', 'Die Insel mit Küste, Dorf, Leuchtturm und Stadion; du wählst eine Route.');
  const cVolcano = card('course', 'vulkaninsel', 'Vulkaninsel', 'Serpentinen zum Kraterrand, Lavafeld und Grog-Brauerei: steile Anstiege für Bergintervalle.');
  const cWorkout = card('course', 'workout', 'Workout-Strecke', 'Die Hügel folgen dem Workout; die Strecke entsteht aus dem Training.');
  const cNone = card('course', 'none', 'Keine 3D-Strecke', 'Nur die Live-Seite, ohne Streckenansicht.');
  const q1 = h('fieldset', { class: 'choice-q' }, h('legend', null, '1  Strecke'),
    group('Strecke', cIsland.label, cVolcano.label, cWorkout.label, cNone.label), routeRow, loopRow);

  // 2. Steigung (nur Inseln)
  const strengthInput = h('input', { id: 'course3d-strength', type: 'range', min: '0', max: '100', step: '5', value: '100' });
  const strengthOut = h('output', { class: 'num', for: 'course3d-strength' }, '100 %');
  const strengthRow = h('label', { class: 'choice-sub', for: 'course3d-strength' }, 'Gelände-Steigung 0–100 % ', strengthInput, ' ', strengthOut);
  const cInclWork = card('incline', 'workout', 'aus dem Workout', 'Die Steigung kommt aus dem Training; die Insel ist Kulisse.');
  const cInclTerr = card('incline', 'terrain', 'aus dem Gelände der Insel', 'Die Insel bestimmt die Steigung (bergab 0 %), das Tempo bleibt aus dem Workout.');
  const q2 = h('fieldset', { class: 'choice-q' }, h('legend', null, '2  Steigung'),
    group('Steigung', cInclWork.label, cInclTerr.label), strengthRow);

  // 3. Darstellung (nur Inseln mit Steigung aus dem Workout)
  const cViewFix = card('view', 'scenery', 'feste Kulisse', 'Feste Hügel der Insel.');
  const cViewFol = card('view', 'follow', 'Weg folgt Band', 'Die Weghöhe folgt der echten Bandsteigung.');
  const q3 = h('fieldset', { class: 'choice-q' }, h('legend', null, '3  Darstellung'), group('Darstellung', cViewFix.label, cViewFol.label));

  const box = h('div', { class: 'card course3d-choice' }, h('h3', null, '3D-Strecke'), q1, q2, q3,
    h('p', { class: 'muted' }, 'Anzeige auf der Seite Strecke 3D. Die Steuerung des Laufbands bleibt unverändert, außer bei „aus dem Gelände der Insel“ (Steigung wie bisher begrenzt und nur bei laufendem Band).'));

  function sync() {
    for (const c of cards) {
      const on = st[c.group] === c.value;
      c.input.checked = on;
      c.label.classList.toggle('sel', on);
    }
    const loopOk = !!(generators && generators.includes('loop_adapted'));
    loopBox.disabled = !loopOk;
    loopNote.textContent = loopOk ? '' : ' – noch nicht verfügbar';
    if (!loopOk && st.loop) st = { ...st, loop: false };
    loopBox.checked = st.loop && loopOk;
    loopKm.hidden = !loopBox.checked;
    loopKm.disabled = !loopBox.checked;
    loopKm.value = String(st.loop_km);
    routeRow.hidden = !isIsland(st.course);
    loopRow.hidden = st.course !== 'workout';
    q2.hidden = !showInclineQuestion(st);
    q3.hidden = !showViewQuestion(st);
    strengthRow.hidden = st.incline !== 'terrain';
    const routes = routesOf(st.course), r = routes.find((x) => x.id === st.route);
    routeNote.textContent = ROUTE_NOTES[st.route] || (r ? `${routeLabel(r)}.` : '');
    routeSelect.value = routes.some((x) => x.id === st.route) || st.route === defaultRouteOf(st.course) ? st.route : defaultRouteOf(st.course);
  }
  const FALLBACK_ROUTES = { island: [{ id: DEFAULT_ROUTE, name: 'Küstenrunde 10 km', length_m: 10000 }],
    vulkaninsel: [{ id: ISLANDS.vulkaninsel.route, name: 'Aschenküste 7 km', length_m: 7000 }] };
  // Routenliste der gewählten Insel einsetzen; eine Route der anderen Insel wird zur Standardroute dieser Insel
  function fillRoutes() {
    if (!isIsland(st.course)) return;
    const routes = routesOf(st.course), list = routes.length ? routes : FALLBACK_ROUTES[st.course];
    routeSelect.replaceChildren(...list.map((r) => h('option', { value: r.id }, routeLabel(r))));
    if (!list.some((r) => r.id === st.route)) st = { ...st, route: defaultRouteOf(st.course) };
  }
  function save() { store(key(), serializeState(st)); }
  function restore() {
    let saved = null;
    try { saved = JSON.parse(store(key()) || 'null'); } catch (e) { saved = null; }
    st = restoreState(saved, store(routeKey()) || '');
    fillRoutes();
    strengthInput.value = String(savedStrength(getUser()));
    strengthOut.textContent = `${strengthInput.value} %`;
    sync();
  }
  routeSelect.addEventListener('change', () => { st = { ...st, route: routeSelect.value }; sync(); save(); });
  loopBox.addEventListener('change', () => { st = { ...st, loop: loopBox.checked }; sync(); save(); });
  loopKm.addEventListener('change', () => { const v = Number(loopKm.value); if (Number.isFinite(v) && v > 0) st = { ...st, loop_km: v }; sync(); save(); });
  strengthInput.addEventListener('input', () => { strengthOut.textContent = `${strengthInput.value} %`; });
  strengthInput.addEventListener('change', () => store(strengthKey(getUser()), strengthInput.value));
  api.courses3d().then((res) => {
    generators = res.generators || [];
    for (const [key, island] of Object.entries(ISLANDS)) {
      routesByIsland[key] = ((res.courses || []).find((c) => c.id === island.id) || {}).routes || [];
    }
    restore();
  }).catch(() => { generators = null; sync(); });
  sync();
  return {
    box, restore,
    choice() { return stateToChoice(st, Number(strengthInput.value)); },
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
