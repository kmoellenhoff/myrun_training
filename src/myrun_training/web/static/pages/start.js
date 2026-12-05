// Geführter 5-Schritte-Startablauf: Nutzer, Sportart, Training, Gerät, Start.
// Reine Oberfläche – nutzt die bestehenden Bausteine (workout-launch, course-walk-launch, calendar-runs)
// und steuert nie direkt das Laufband; Verbindung/Start laufen ausschließlich über die Server-API.
import { api } from '../api.js';
import { ctx } from '../ctx.js';
import { dateKey, todayRuns, calendarSelection, plannedRun } from '../calendar-runs.js';
import { workoutLaunch } from '../workout-launch.js';
import { courseWalkLaunch } from '../course-walk-launch.js';
import { detectDevice } from '../3d/device.js';
import {
  START_STEPS,
  initialStartStep,
  previousStep,
  canGoToStep,
  defaultSport,
  canContinueFromDevice,
  startTargetRoute,
  parseStartResume,
  terminalMarker,
} from '../start-flow.js';
import { h, clear, num, dur, km, store, ACTIVE_STATES } from '../util.js';
import { formatPower, formatCadence, formatBikeMode, formatBikeModeSummary } from '../bike-ui-model.js';

const FALLBACK_SPORTS = [
  { id: 'run', name: 'Laufen', device: 'treadmill', available: true },
  { id: 'bike', name: 'Radfahren', device: 'trainer', available: false },
];

const SPORT_META = {
  run: {
    subtitle: 'Laufband',
    desc: 'Geplante Läufe, Workouts aus der Bibliothek oder freies Training auf einer Insel.',
  },
  bike: {
    subtitle: 'Rolle (Indoor Cycling)',
    desc: 'Training mit Smart-Trainer auf der Rolle.',
  },
};

const COURSE_LABELS = {
  klaus_island: 'Klaus Island',
  island: 'Klaus Island',
  vulkaninsel: 'Vulkaninsel',
  lagunen_atoll: 'Lagunen-Atoll',
  nebelinsel: 'Nebelinsel',
  archipel: 'Klaus-Archipel',
  klaus_archipel: 'Klaus-Archipel',
  workout: 'Workout-Strecke',
};

const CONFIRM_TEXT = 'Das Band ist frei, niemand steht darauf, und der Not-Stopp-Schlüssel ist befestigt (in Reichweite).';
const BIKE_CONFIRM_TEXT = 'Rad sicher in der Rolle eingespannt, Umfeld frei.';

function formatCourseLength(lengthM) {
  if (lengthM == null || !Number.isFinite(lengthM) || lengthM <= 0) return '';
  if (lengthM < 1000) return `${Math.round(lengthM)} m`;
  return `${km(lengthM, 1)} km`;
}

function formatScene3d(scene3d) {
  if (!scene3d) return null;
  const routeName = scene3d.route_progress?.name;
  const len = formatCourseLength(scene3d.length_m);
  if (routeName) return len ? `${routeName} (${len})` : routeName;
  const key = scene3d.archipelago || scene3d.island || scene3d.course_id || scene3d.kind || '';
  const base = COURSE_LABELS[key] || COURSE_LABELS[scene3d.kind] || key || '3D-Strecke';
  return len ? `${base} (${len})` : base;
}

function eventKey(event) {
  return `${event.date || ''}::${event.id || ''}`;
}

function snapKeyOf(snap) {
  if (!snap) return '';
  return [
    snap.state || '',
    snap.state_text || '',
    snap.load_id || '',
    snap.band_ready === true ? '1' : '0',
    snap.workout?.name || '',
    snap.user?.id || '',
    snap.scene3d?.course_id || '',
    snap.scene3d?.route_progress?.name || '',
    snap.limits?.max_speed_kmh ?? '',
    snap.limits?.max_incline_pct ?? '',
    (snap.hints || []).join('|'),
    snap.bike?.trainer_connected === true ? '1' : '0',
    snap.bike?.max_power_w ?? '',
  ].join('~');
}

export function mount(view, { query = new URLSearchParams() } = {}) {
  let destroyed = false;
  let initialized = false;
  let resumeNotice = '';
  let resumeOptions = null;
  let suppressDeviceAuto = false;
  let seenTerminal = terminalMarker(ctx.snap);
  const resumeKey = 'myrun.start.resume.v1';
  const clearResume = () => { try { sessionStorage.removeItem(resumeKey); } catch {} };
  const readResume = () => { try { return sessionStorage.getItem(resumeKey); } catch { return null; } };
  let initError = null;

  let users = [];
  let sports = FALLBACK_SPORTS;
  let skipUserStep = false;
  let step = 1;
  let userId = '';
  let savedUserId = store('myrun.user') || '';
  let sport = 'run';
  let profile = null; // GET /api/users/{id}: ftp_w, weight_kg (die Nutzerliste enthält sie nicht)
  let knownTrainer = null;
  let trainerLoaded = false;
  let trainerScanning = false;
  let trainerFound = [];
  let trainerMsg = '';
  let trainerTelemetry = null;
  let trainerPollTimer = null;
  let otherMsg = '';

  let what = 'library'; // 'today' | 'library' | 'walk' | 'other'
  let whatTouched = false;
  let userDataSeq = 0;
  let userDataLoadedFor = '';
  let todayState = 'idle'; // 'idle' | 'loading' | 'ready' | 'error'
  let todayEvents = [];
  let todayError = '';
  let libraryState = 'idle'; // 'idle' | 'loading' | 'ready' | 'error'
  let workouts = [];
  let selectedWorkout = '';
  let selectedEventKey = '';

  let selectionVersion = 0;
  let lastSelectionKey = '';
  let loadedId = null;
  let observedLoadId = ctx.snap?.load_id || '';
  let trackExternalLoad = Boolean(ctx.snap);
  let loadedVersion = -1;
  let loadedFromExternal = false;

  let knownTreadmill = null;
  let knownLoaded = false;
  let knownSeq = 0;
  let connectSeq = 0;
  let connecting = false;
  let connectPhase = ''; // '' | 'loading' | 'connecting'
  let connectError = null;

  let confirmedLoad = null;
  let starting = false;

  // Persistente Bausteine für Schritt 3 (bleiben beim Zurückgehen vollständig erhalten)
  const preview = h('div', { id: 'start-training-preview', role: 'status' });
  const launch = workoutLaunch({
    preview,
    getUser: () => userId,
    getSport: () => sport,
    getFtp: () => profile?.ftp_w ?? null,
    wizard: true,
    onStateChange: () => {
      syncSelectionVersion();
      saveResume();
      if (step === 3) updateStep3Action();
    },
  });
  const launchDetails = h('div', { class: 'workout-details start-workout-details' }, preview, launch.choices);
  const walk = courseWalkLaunch({
    getUser: () => userId,
    getSport: () => sport,
    wizard: true,
    onStateChange: () => {
      syncSelectionVersion();
      saveResume();
      if (step === 3) updateStep3Action();
    },
  });

  function saveResume() {
    if (!initialized) return;
    try {
      sessionStorage.setItem(resumeKey, JSON.stringify({ version: 1, step, userId, sport, what,
        selectedWorkout, selectedEventKey, loadId: loadedId || '', snapshotLoadId: observedLoadId, terminalMarker: seenTerminal,
        workoutOptions: resumeOptions || launch.snapshot(), walkOptions: walk.snapshot() }));
    } catch { /* Ohne Speicher bleibt der Ablauf benutzbar. */ }
  }
  // Grundgerüst: aktive Trainingskarte vs. geführter Ablauf
  const activeCard = h('section', { class: 'card start-active' });
  const stepNav = h('nav', { class: 'start-steps', 'aria-label': 'Startablauf' });
  const bodyWrap = h('div', { class: 'start-body' });
  const wizardWrap = h('div', { class: 'start-wizard' }, stepNav, bodyWrap);
  view.append(activeCard, wizardWrap);
  wizardWrap.addEventListener('change', () => saveResume());
  wizardWrap.addEventListener('click', () => saveResume());

  // Gezielte DOM-Referenzen für Schritt 3, 4 und 5 (damit Updates ohne Komplett-Neuaufbau funktionieren)
  let step3Refs = null;
  let step4Refs = null;
  let step5Refs = null;

  const currentUser = () => users.find((u) => u.id === userId) || null;
  const currentSportObj = () => sports.find((s) => s.id === sport) || sports[0] || FALLBACK_SPORTS[0];

  function selectionKey() {
    if (what === 'walk') {
      const s = walk.summary();
      return JSON.stringify([sport, 'walk', userId, s?.course3d || null, s?.ghost || null]);
    }
    if (what === 'today' || what === 'library') {
      const s = launch.summary();
      return JSON.stringify([
        sport,
        what,
        userId,
        what === 'library' ? selectedWorkout : selectedEventKey,
        s?.name || '',
        s?.course3d || null,
        s?.ghost || null,
      ]);
    }
    return `${sport}:other:${userId}`;
  }

  function syncSelectionVersion() {
    if (!initialized) return;
    const next = selectionKey();
    if (next !== lastSelectionKey) {
      lastSelectionKey = next;
      selectionVersion += 1;
      loadedFromExternal = false;
    }
  }

  function step3CanProceed() {
    if (what === 'other') return false;
    if (what === 'walk') return walk.canProceed();
    if (what === 'today') return Boolean(selectedEventKey) && launch.canProceed();
    if (what === 'library') return Boolean(selectedWorkout) && launch.canProceed();
    return false;
  }

  function step3Reason() {
    if (what === 'walk') return walk.unavailableReason();
    if (what === 'today') {
      if (!selectedEventKey) return sport === 'bike' ? 'Bitte zuerst eine geplante Fahrt wählen.' : 'Bitte zuerst einen geplanten Lauf wählen.';
      return launch.unavailableReason();
    }
    if (what === 'library') {
      if (!selectedWorkout) return 'Bitte zuerst ein Workout wählen.';
      return launch.unavailableReason();
    }
    return null;
  }

  function activeSummary() {
    if (what === 'walk') return walk.summary();
    return launch.summary();
  }

  function renderActiveCard() {
    const snap = ctx.snap;
    const name = snap?.workout?.name || '';
    const stateText = snap?.state_text || '';
    clear(activeCard).append(
      h('h1', null, 'Training läuft'),
      name || stateText
        ? h('p', { class: 'start-active-meta' },
          h('strong', null, name || stateText),
          name && stateText ? ` · ${stateText}` : '')
        : h('p', { class: 'muted' }, 'Es ist bereits ein Training aktiv. Wechsle direkt zur laufenden Anzeige.'),
      h('div', { class: 'row start-active-actions' },
        h('a', { class: 'btn primary', href: '#/3d' }, 'Zur 3D-Ansicht'),
        h('a', { class: 'btn', href: '#/live' }, 'Live'),
      ),
    );
  }

  function renderStepNav() {
    const u = currentUser();
    const list = h('ol', { class: 'start-steps-list' }, START_STEPS.map((s) => {
      const baseLabel = `${s.id} ${s.label}`;
      if (skipUserStep && s.id === 1) {
        return h('li', { class: 'start-steps-item' },
          h('span', { class: 'start-step skipped' }, u ? `${baseLabel} · ${u.name}` : baseLabel));
      }
      if (s.id === step) {
        return h('li', { class: 'start-steps-item' },
          h('span', { class: 'start-step current', 'aria-current': 'step' }, baseLabel));
      }
      if (canGoToStep(s.id, step, { skipUserStep })) {
        return h('li', { class: 'start-steps-item' },
          h('button', {
            type: 'button',
            class: 'start-step done',
            onclick: () => goToStep(s.id),
          }, baseLabel));
      }
      return h('li', { class: 'start-steps-item' },
        h('span', { class: 'start-step upcoming' }, baseLabel));
    }));
    clear(stepNav).append(list);
  }

  function goToStep(nextStep) {
    if (step === 4 && nextStep !== 4) {
      connectSeq += 1;
      connecting = false;
      connectPhase = '';
      stopTrainerPoll();
    }
    if (step === 5 && nextStep !== 5) {
      confirmedLoad = null;
    }
    step = nextStep;
    suppressDeviceAuto = false;
    saveResume();
    renderWizard();
    if (step === 4 && !ACTIVE_STATES.includes(ctx.snap?.state)) {
      enterDeviceStep();
    }
  }

  function loadUserData(uid) {
    const seq = ++userDataSeq;
    userDataLoadedFor = uid || '';
    todayEvents = [];
    todayError = '';
    workouts = [];
    if (!uid) {
      todayState = 'idle';
      libraryState = 'idle';
      return;
    }
    todayState = 'loading';
    libraryState = 'loading';
    walk.restore();

    const day = dateKey(new Date());
    const listEntry = users.find((u) => u.id === uid) || null;
    if (listEntry && ('ftp_w' in listEntry || 'weight_kg' in listEntry)) {
      profile = listEntry;
    } else {
      profile = null;
      api.user(uid).then((u) => {
        if (seq === userDataSeq && !destroyed) profile = u;
        if (step === 3 && sport === 'bike') renderStep3Content();
        else if (step === 5 && sport === 'bike') renderStep5Summary();
      }).catch(() => { if (seq === userDataSeq) profile = null; });
    }
    todayRuns(uid, day, sport).then(({ events }) => {
      if (seq !== userDataSeq || destroyed) return;
      todayEvents = Array.isArray(events) ? events : [];
      todayState = 'ready';
      if (selectedEventKey && what === 'today') {
        const event = todayEvents.find((e) => eventKey(e) === selectedEventKey);
        if (event) { selectCalendarRun(event); if (resumeOptions) { launch.applySnapshot(resumeOptions); resumeOptions = null; saveResume(); } }
        else { selectedEventKey = ''; step = Math.min(step, 3); resumeNotice = 'Das gespeicherte Training ist nicht mehr verfügbar.'; if (initialized) renderWizard(); }
      }
      if (!whatTouched && !selectedWorkout && !selectedEventKey && step < 3) {
        what = todayEvents.length > 0 ? 'today' : 'library';
      }
      if (step === 3) {
        updateStep3Counts();
        if (what === 'today') renderStep3Content();
      }
    }).catch((err) => {
      if (seq !== userDataSeq || destroyed) return;
      todayEvents = [];
      todayError = err?.message || 'Kalender konnte nicht geladen werden.';
      todayState = 'error';
      if (step === 3) {
        updateStep3Counts();
        if (what === 'today') renderStep3Content();
      }
    });

    api.workouts(uid).then((result) => {
      if (seq !== userDataSeq || destroyed) return;
      workouts = (Array.isArray(result) ? result : []).filter((w) => (w.sport || 'run') === sport);
      libraryState = 'ready';
      if (selectedWorkout && workouts.some((w) => w.id === selectedWorkout && !w.error)) {
        selectLibraryWorkout(selectedWorkout, { silentVersion: false });
        if (resumeOptions) { launch.applySnapshot(resumeOptions); resumeOptions = null; saveResume(); }
      } else if (selectedWorkout && what === 'library') {
        selectedWorkout = ''; step = Math.min(step, 3); resumeNotice = 'Das gespeicherte Workout ist nicht mehr verfügbar.';
        if (initialized) renderWizard();
      }
      if (step === 3) {
        updateStep3Counts();
        if (what === 'library') renderStep3Content();
      }
    }).catch((err) => {
      if (seq !== userDataSeq || destroyed) return;
      workouts = [];
      libraryState = 'error';
      ctx.notify(err?.message || 'Workouts konnten nicht geladen werden.', 'error');
      if (step === 3) {
        updateStep3Counts();
        if (what === 'library') renderStep3Content();
      }
    });
  }

  function selectLibraryWorkout(id, { silentVersion = false } = {}) {
    selectedWorkout = id;
    selectedEventKey = '';
    const user = userId;
    launch.select({
      preview: () => api.resolved(id, user),
      load: (_, { course3d, ghost }) => api.load(user, id, course3d, ghost, sport),
    });
    if (!silentVersion) syncSelectionVersion();
    if (step === 3) updateStep3Action();
  }

  function selectCalendarRun(event) {
    selectedEventKey = eventKey(event);
    selectedWorkout = '';
    launch.select(calendarSelection(userId, event, sport));
    syncSelectionVersion();
    if (step === 3) updateStep3Action();
  }

  // ---- Schritt 1: Nutzer ----
  function renderStep1() {
    const panel = h('section', { class: 'start-panel', 'data-step': '1' },
      h('h1', null, 'Wer trainiert?'));

    if (!users.length) {
      panel.append(
        h('div', { class: 'card' },
          h('h2', null, 'Noch kein Nutzer angelegt'),
          h('p', { class: 'muted' }, 'Lege zuerst einen Nutzer an, um ein Training zu starten.'),
          h('div', { class: 'row' },
            h('a', { class: 'btn primary', href: '#/einstellungen/nutzer?from=start' }, 'Nutzer anlegen'),
          ),
        ),
      );
      return panel;
    }

    const lastId = userId || savedUserId;
    const cards = h('div', { class: 'start-cards' }, users.map((u) => {
      const isLast = Boolean(lastId && u.id === lastId);
      const hr = u.hr_sensor;
      return h('button', {
        type: 'button',
        class: 'start-card' + (isLast ? ' sel' : ''),
        'data-user': u.id,
        onclick: () => {
          const changed = u.id !== userId;
          userId = u.id;
          savedUserId = u.id;
          store('myrun.user', u.id);
          if (changed || userDataLoadedFor !== u.id) {
            selectedWorkout = '';
            selectedEventKey = '';
            loadedId = null;
            loadedVersion = -1;
            loadedFromExternal = false;
            connectError = null;
            whatTouched = false;
            what = 'library';
            launch.select(null);
            loadUserData(u.id);
            syncSelectionVersion();
          }
          goToStep(2);
        },
      },
      h('span', { class: 'start-card-head' },
        h('strong', { class: 'start-card-title' }, u.name),
        isLast ? h('span', { class: 'start-card-badge' }, 'Zuletzt gewählt') : null),
      hr?.paired
        ? h('span', { class: 'start-card-sub muted' }, `HF-Gurt: ${hr.name || 'gekoppelt'}`)
        : null);
    }));
    panel.append(cards);
    return panel;
  }

  // ---- Schritt 2: Sportart ----
  function renderStep2() {
    const panel = h('section', { class: 'start-panel', 'data-step': '2' },
      h('h1', null, 'Welche Sportart?'));

    const cards = h('div', { class: 'start-cards' }, sports.map((s) => {
      const avail = s.available === true;
      const selected = avail && sport === s.id;
      const meta = SPORT_META[s.id] || { subtitle: s.device || '', desc: '' };
      return h('button', {
        type: 'button',
        class: 'start-card' + (selected ? ' sel' : '') + (avail ? '' : ' disabled'),
        disabled: !avail,
        'aria-disabled': avail ? null : 'true',
        'aria-pressed': avail ? String(selected) : null,
        'data-sport': s.id,
        onclick: () => {
          if (!avail) return;
          if (sport !== s.id) {
            sport = s.id;
            loadedId = null;
            loadedVersion = -1;
            loadedFromExternal = false;
            selectedWorkout = '';
            selectedEventKey = '';
            launch.select(null);
            launch.refreshSport?.();
            whatTouched = false;
            what = 'library';
            if (userId) loadUserData(userId);
            syncSelectionVersion();
            renderWizard();
          }
        },
      },
      h('span', { class: 'start-card-head' },
        h('strong', { class: 'start-card-title' }, s.name),
        !avail ? h('span', { class: 'start-card-badge soon' }, 'kommt bald') : null),
      meta.subtitle ? h('span', { class: 'start-card-sub' }, meta.subtitle) : null,
      meta.desc ? h('span', { class: 'start-card-desc muted' }, meta.desc) : null);
    }));

    const nav = h('div', { class: 'start-nav' },
      !skipUserStep
        ? h('button', {
          type: 'button',
          class: 'btn',
          onclick: () => goToStep(previousStep(2, { skipUserStep })),
        }, 'Zurück')
        : null,
      h('button', {
        type: 'button',
        class: 'btn primary',
        onclick: () => goToStep(3),
      }, 'Weiter'),
    );

    panel.append(cards, nav);
    return panel;
  }

  // ---- Schritt 3: Training / Was ----
  function todayCountText() {
    if (todayState === 'loading') return 'Kalender wird geladen …';
    if (todayState === 'error') return 'Kalender nicht verfügbar';
    const bike = sport === 'bike';
    if (!todayEvents.length) return bike ? 'keine Fahrt geplant' : 'kein Lauf geplant';
    if (bike) return todayEvents.length === 1 ? '1 Fahrt geplant' : `${todayEvents.length} Fahrten geplant`;
    return todayEvents.length === 1 ? '1 Lauf geplant' : `${todayEvents.length} Läufe geplant`;
  }

  function libraryCountText() {
    if (libraryState === 'loading') return 'Workouts werden geladen …';
    if (libraryState === 'error') return 'Bibliothek nicht verfügbar';
    const valid = workouts.filter((w) => !w.error).length;
    if (!valid) return 'keine Workouts';
    return valid === 1 ? '1 Workout' : `${valid} Workouts`;
  }

  function updateStep3Counts() {
    if (!step3Refs) return;
    step3Refs.todaySub.textContent = todayCountText();
    step3Refs.librarySub.textContent = libraryCountText();
  }

  function updateStep3Action() {
    if (!step3Refs) return;
    const isOther = what === 'other';
    step3Refs.nextBtn.hidden = isOther;
    if (isOther) {
      step3Refs.hint.hidden = true;
      step3Refs.hint.textContent = '';
      return;
    }
    const ok = step3CanProceed();
    step3Refs.nextBtn.disabled = !ok;
    const reason = ok ? '' : (step3Reason() || '');
    step3Refs.hint.textContent = reason;
    step3Refs.hint.hidden = !reason;
  }

  // Rad „Sonstiges“: ZWO-Datei direkt importieren (nur Rad-Workouts), dazu Links zu Bibliothek und Kalender.
  function renderBikeOther() {
    const msg = h('p', { class: 'muted', role: 'status' }, otherMsg);
    const input = h('input', { type: 'file', id: 'start-bike-zwo', accept: '.zwo,.xml', 'aria-label': 'ZWO-Datei für Radtraining' });
    input.addEventListener('change', async () => {
      const file = input.files?.[0];
      if (!file) return;
      msg.textContent = 'Import läuft …';
      try {
        const res = await api.importWorkout(file, false, 'bike');
        otherMsg = `Importiert: ${res?.name || res?.id || file.name}. Du findest es unter „Workout aus der Bibliothek“.`;
        msg.textContent = otherMsg;
        if (userId) loadUserData(userId);
      } catch (err) {
        otherMsg = err?.message || 'Import fehlgeschlagen.';
        msg.textContent = otherMsg;
      }
      input.value = '';
    });
    return h('div', null,
      h('div', { class: 'card' }, h('strong', null, 'ZWO-Datei importieren (Rad)'),
        h('p', { class: 'muted' }, 'Es werden nur Radtrainings akzeptiert.'), input, msg),
      h('div', { class: 'start-cards start-other-cards' },
        h('a', { class: 'start-card start-link-card', href: '#/bibliothek' },
          h('strong', { class: 'start-card-title' }, 'Bibliothek & Import'),
          h('span', { class: 'start-card-sub muted' }, 'Workouts verwalten')),
        h('a', { class: 'start-card start-link-card', href: '#/kalender' },
          h('strong', { class: 'start-card-title' }, 'Kalender'),
          h('span', { class: 'start-card-sub muted' }, 'Geplante Fahrten ansehen'))));
  }

  function renderStep3Content() {
    if (!step3Refs) return;
    const box = step3Refs.content;
    clear(box);

    if (what === 'today') {
      if (todayState === 'loading') {
        box.append(h('p', { class: 'muted' }, 'Kalender wird geladen …'));
      } else if (todayState === 'error') {
        box.append(
          h('div', { class: 'card' },
            h('p', { class: 'banner warn' }, todayError),
            h('div', { class: 'row' }, h('a', { class: 'btn', href: '#/kalender' }, 'Zum Kalender')),
          ),
        );
      } else if (!todayEvents.length) {
        box.append(
          h('div', { class: 'card' },
            h('p', { class: 'muted' }, sport === 'bike' ? 'Heute ist keine Fahrt geplant.' : 'Heute ist kein Lauf geplant.'),
            h('div', { class: 'row' }, h('a', { class: 'btn', href: '#/kalender' }, 'Zum Kalender')),
          ),
        );
      } else {
        const listCard = h('section', { class: 'card today-runs' }, h('h2', null, 'Heute geplant'));
        for (const event of todayEvents) {
          const key = eventKey(event);
          const selected = key === selectedEventKey;
          const action = h('button', {
            type: 'button',
            class: 'btn small' + (selected ? ' primary' : ''),
            'aria-pressed': String(selected),
            onclick: () => {
              if (selectedEventKey === key) return;
              selectCalendarRun(event);
              renderStep3Content();
            },
          }, selected ? 'Ausgewählt' : 'Auswählen');
          listCard.append(plannedRun(event, action));
        }
        box.append(listCard);
        if (selectedEventKey) box.append(launchDetails);
      }
    } else if (what === 'library') {
      if (libraryState === 'loading') {
        box.append(h('p', { class: 'muted' }, 'Workouts werden geladen …'));
      } else if (!workouts.length) {
        box.append(
          h('div', { class: 'card' },
            h('p', { class: 'muted' }, 'Keine Workouts in der Bibliothek.'),
            h('div', { class: 'row' }, h('a', { class: 'btn', href: '#/editor' }, 'Workout anlegen')),
          ),
        );
      } else {
        const list = h('div', { class: 'start-workout-list' });
        if (sport === 'bike' && profile && !profile.ftp_w) {
          list.append(h('div', { class: 'banner warn bike-ftp-missing' },
            'FTP fehlt im Profil – Workouts mit %-FTP-Zielen lassen sich nicht laden. ',
            h('a', { href: '#/einstellungen/nutzer?from=start' }, 'FTP im Profil eintragen'),
            ' (Freies Fahren geht auch ohne FTP).'));
        }
        for (const workout of workouts) {
          if (workout.error) {
            list.append(h('div', { class: 'card err' }, `${workout.name}: ${workout.error}`));
            continue;
          }
          const selected = workout.id === selectedWorkout;
          const radio = h('input', { type: 'radio', name: 'start-wk', value: workout.id, checked: selected });
          const card = h('label', { class: 'card workout-choice' + (selected ? ' sel' : '') },
            radio,
            h('span', null,
              h('strong', null, workout.name),
              h('br'),
              h('span', { class: 'muted num' }, [
                workout.est_duration_s != null ? 'ca. ' + dur(workout.est_duration_s) : null,
                sport !== 'bike' && workout.est_distance_m ? km(workout.est_distance_m) + ' km' : null,
                `${workout.segments} Segmente`,
              ].filter(Boolean).join(' · ') + ' '),
              (workout.tags || []).map((tag) => h('span', { class: 'tag' }, tag)),
            ),
          );
          radio.addEventListener('change', () => {
            if (!radio.checked) return;
            for (const el of list.querySelectorAll('.workout-choice')) el.classList.remove('sel');
            card.classList.add('sel');
            selectLibraryWorkout(workout.id);
            if (!launchDetails.parentElement) box.append(launchDetails);
          });
          list.append(card);
        }
        box.append(list);
        if (selectedWorkout) box.append(launchDetails);
      }
    } else if (what === 'walk') {
      box.append(walk.el);
    } else if (what === 'other' && sport === 'bike') {
      box.append(renderBikeOther());
    } else if (what === 'other') {
      box.append(
        h('div', { class: 'start-cards start-other-cards' },
          h('a', { class: 'start-card start-link-card', href: '#/editor' },
            h('strong', { class: 'start-card-title' }, 'Workout-Editor'),
            h('span', { class: 'start-card-sub muted' }, 'Neues Workout erstellen oder bearbeiten'),
          ),
          h('a', { class: 'start-card start-link-card', href: '#/bibliothek' },
            h('strong', { class: 'start-card-title' }, 'Bibliothek & Import'),
            h('span', { class: 'start-card-sub muted' }, 'Workouts verwalten und ZWO-Dateien importieren'),
          ),
          h('a', { class: 'start-card start-link-card', href: '#/kalender' },
            h('strong', { class: 'start-card-title' }, 'Kalender'),
            h('span', { class: 'start-card-sub muted' }, sport === 'bike' ? 'Geplante Fahrten im Kalender ansehen' : 'Geplante Läufe im Kalender ansehen'),
          ),
        ),
      );
    }

    updateStep3Action();
  }

  function renderStep3() {
    step3Refs = null;
    const panel = h('section', { class: 'start-panel', 'data-step': '3' },
      h('h1', null, 'Welches Training?'));

    walk.refreshSport();

    const todaySub = h('span', { class: 'start-card-sub muted' }, todayCountText());
    const librarySub = h('span', { class: 'start-card-sub muted' }, libraryCountText());

    const mkWhatCard = (id, title, subEl) => h('button', {
      type: 'button',
      class: 'start-card' + (what === id ? ' sel' : ''),
      'data-what': id,
      'aria-pressed': String(what === id),
      onclick: () => {
        whatTouched = true;
        if (what === id) return;
        what = id;
        for (const [k, btn] of Object.entries(whatBtns)) {
          btn.classList.toggle('sel', k === what);
          btn.setAttribute('aria-pressed', String(k === what));
        }
        syncSelectionVersion();
        renderStep3Content();
      },
    }, h('strong', { class: 'start-card-title' }, title), subEl);

    const whatBtns = {
      today: mkWhatCard('today', 'Heute geplant', todaySub),
      library: mkWhatCard('library', 'Workout aus der Bibliothek', librarySub),
      walk: sport === 'bike'
        ? mkWhatCard('walk', 'Freies Fahren', h('span', { class: 'start-card-sub muted' }, 'Strecke frei befahren – ohne Workout, ohne FTP'))
        : mkWhatCard('walk', 'Freies Training',
          h('span', { class: 'start-card-sub muted' }, 'Strecke ablaufen – Insel & Route frei wählen')),
      other: mkWhatCard('other', 'Sonstiges',
        h('span', { class: 'start-card-sub muted' }, sport === 'bike' ? 'ZWO-Import, Bibliothek, Kalender' : 'Editor, Import, Kalender')),
    };

    const whatGrid = h('div', { class: 'start-cards start-what-cards' },
      whatBtns.today, whatBtns.library, whatBtns.walk, whatBtns.other);
    const content = h('div', { class: 'start-what-content' });
    const hint = h('p', { class: 'muted start-hint', role: 'status' });
    const nextBtn = h('button', {
      type: 'button',
      class: 'btn primary',
      id: 'start-to-device',
      onclick: () => {
        if (!step3CanProceed()) return;
        goToStep(4);
      },
    }, 'Weiter zum Gerät');

    const nav = h('div', { class: 'start-nav' },
      h('button', { type: 'button', class: 'btn', onclick: () => goToStep(2) }, 'Zurück'),
      nextBtn,
    );

    step3Refs = { todaySub, librarySub, content, hint, nextBtn };
    panel.append(whatGrid, content, hint, nav);
    renderStep3Content();
    return panel;
  }

  // ---- Schritt 4: Gerät ----
  function formatKnownTreadmill(k) {
    if (!k) return 'Laufband-Status wird geladen …';
    if (k.sim) return 'Simulator (kein Laufband gemerkt)';
    if (k.config_address) return 'Aus Konfiguration (config.toml – hat Vorrang)';
    if (k.remembered) return `${k.name || 'Laufband'} (${k.address}) – gemerkt`;
    return 'Noch kein Laufband gemerkt (wird beim Verbinden per Namen gesucht)';
  }

  function updateKnownBox() {
    if (!step4Refs) return;
    step4Refs.treadmillText.textContent = knownLoaded
      ? formatKnownTreadmill(knownTreadmill)
      : 'Laufband-Status wird geladen …';
  }

  function updateDeviceStatus() {
    if (!step4Refs) return;
    const { statusBox, nextBtn } = step4Refs;
    if (step4Refs.liveBox) clear(step4Refs.liveBox).append(...bikeLiveBox());
    clear(statusBox);

    const ready = canContinueFromDevice({
      sport,
      snap: ctx.snap,
      connecting,
      loadId: loadedId,
    });
    nextBtn.disabled = !ready;

    if (connecting) {
      const msg = connectPhase === 'loading'
        ? 'Training wird geladen …'
        : (sport === 'bike' ? 'Verbinde mit Rolle …' : 'Verbinde mit Laufband …');
      statusBox.append(h('div', { class: 'banner info' }, msg));
      return;
    }

    if (connectError) {
      statusBox.append(
        h('div', { class: 'banner critical' }, connectError),
        h('div', { class: 'row' },
          h('button', {
            type: 'button',
            class: 'btn primary',
            id: 'start-device-retry',
            onclick: () => connectForDevice(),
          }, 'Erneut versuchen'),
        ),
      );
      return;
    }

    if (ready) {
      statusBox.append(
        h('div', { class: 'banner start-ready-banner' },
          h('strong', { class: 'okc' }, sport === 'bike' ? 'Rolle bereit' : 'Laufband bereit'),
          ' – Verbindung steht, du kannst weiter zum Start.'),
      );
      if (ctx.snap?.hints?.length) {
        statusBox.append(h('ul', { class: 'hints' }, ctx.snap.hints.map((hint) => h('li', null, hint))));
      }
      return;
    }

    statusBox.append(
      h('div', { class: 'banner warn' }, sport === 'bike' ? 'Rolle nicht verbunden.' : 'Laufband nicht verbunden.'),
      h('div', { class: 'row' },
        h('button', {
          type: 'button',
          class: 'btn primary',
          id: 'start-device-retry',
          onclick: () => connectForDevice(),
        }, 'Verbinden'),
      ),
    );
  }

  async function connectForDevice() {
    if (destroyed) return;
    const seq = ++connectSeq;
    connecting = true;
    connectError = null;
    connectPhase = 'loading';
    updateDeviceStatus();

    try {
      const needsLoad = !loadedFromExternal && (
        loadedVersion !== selectionVersion
        || ctx.snap?.state !== 'ready'
        || !loadedId
        || ctx.snap?.load_id !== loadedId
      );
      if (needsLoad) {
        const res = await (what === 'walk' ? walk.loadSelected() : launch.loadSelected());
        if (seq !== connectSeq || destroyed) return;
        loadedId = res.snapshot?.load_id || null;
        loadedVersion = selectionVersion;
      } else if (!loadedId && ctx.snap?.load_id) {
        loadedId = ctx.snap.load_id;
      }

      if (seq !== connectSeq || destroyed) return;
      connectPhase = 'connecting';
      updateDeviceStatus();

      const snap = await api.trainingConnect(loadedId);
      if (seq !== connectSeq || destroyed) return;
      ctx.setSnap(snap);
      loadedId = snap?.load_id || loadedId;
      observedLoadId = loadedId || '';
      saveResume();
      connectError = null;
    } catch (err) {
      if (seq !== connectSeq || destroyed) return;
      connectError = err?.message || (sport === 'bike' ? 'Verbindung zur Rolle fehlgeschlagen.' : 'Verbindung zum Laufband fehlgeschlagen.');
      if (err?.status === 409 && !loadedFromExternal) {
        loadedVersion = -1;
        loadedId = null;
      }
    } finally {
      if (seq === connectSeq && !destroyed) {
        connecting = false;
        connectPhase = '';
        updateDeviceStatus();
      }
    }
  }

  function enterDeviceStep({ connect = true } = {}) {
    if (sport === 'bike') { enterBikeDeviceStep({ connect }); return; }

    const kSeq = ++knownSeq;
    knownLoaded = false;
    updateKnownBox();
    api.treadmillKnown().then((k) => {
      if (kSeq !== knownSeq || destroyed) return;
      knownTreadmill = k;
      knownLoaded = true;
      updateKnownBox();
    }).catch(() => {
      if (kSeq !== knownSeq || destroyed) return;
      knownTreadmill = { sim: false, remembered: false, config_address: false };
      knownLoaded = true;
      updateKnownBox();
    });

    if (!connect) { updateDeviceStatus(); return; }
    const alreadyLoaded = (loadedFromExternal || loadedVersion === selectionVersion)
      && ctx.snap?.state === 'ready'
      && (!loadedId || ctx.snap?.load_id === loadedId);
    if (alreadyLoaded && canContinueFromDevice({ sport, snap: ctx.snap, connecting: false, loadId: loadedId })) {
      connecting = false;
      connectPhase = '';
      connectError = null;
      updateDeviceStatus();
    } else {
      connectForDevice();
    }
  }

  // ---- Schritt 4 (Rad): Rolle ----
  function formatKnownTrainer(k) {
    if (!trainerLoaded) return 'Rollen-Status wird geladen …';
    if (!k) return 'Noch keine Rolle gemerkt';
    return `${k.name || 'Rolle'}${k.address ? ` (${k.address})` : ''} – gemerkt`;
  }

  function stopTrainerPoll() {
    if (trainerPollTimer) {
      clearInterval(trainerPollTimer);
      trainerPollTimer = null;
    }
  }

  function applyTrainerTelemetry(t) {
    const tel = t?.telemetry || {};
    trainerTelemetry = {
      power_w: tel.power_w ?? t?.power_sensor?.power_w ?? null,
      cadence_rpm: tel.cadence_rpm ?? t?.power_sensor?.cadence_rpm ?? t?.csc_sensor?.cadence_rpm ?? null,
    };
  }

  function startTrainerPoll() {
    stopTrainerPoll();
    trainerPollTimer = setInterval(async () => {
      if (destroyed || step !== 4 || sport !== 'bike' || ACTIVE_STATES.includes(ctx.snap?.state)) {
        stopTrainerPoll();
        return;
      }
      if (ctx.snap?.bike?.trainer_connected !== true) return;
      try {
        const t = await api.trainer();
        if (destroyed || step !== 4 || sport !== 'bike') return;
        applyTrainerTelemetry(t);
        if (step4Refs?.liveBox) clear(step4Refs.liveBox).append(...bikeLiveBox());
      } catch { /* Anzeige bleibt beim letzten Stand */ }
    }, 1500);
  }

  function enterBikeDeviceStep({ connect = true } = {}) {
    const kSeq = ++knownSeq;
    trainerLoaded = false;
    trainerFound = [];
    trainerMsg = '';
    trainerTelemetry = null;
    updateTrainerBox();
    startTrainerPoll();
    api.trainer().then((t) => {
      if (kSeq !== knownSeq || destroyed) return;
      knownTrainer = t?.known || null;
      applyTrainerTelemetry(t);
      trainerLoaded = true;
      updateTrainerBox();
      if (connect) afterTrainerKnown();
      else updateDeviceStatus();
    }).catch((err) => {
      if (kSeq !== knownSeq || destroyed) return;
      knownTrainer = null;
      trainerTelemetry = null;
      trainerLoaded = true;
      trainerMsg = err?.message || 'Rollen-Status nicht verfügbar.';
      updateTrainerBox();
    });
  }

  function afterTrainerKnown() {
    if (!knownTrainer) { updateDeviceStatus(); return; }
    const alreadyLoaded = (loadedFromExternal || loadedVersion === selectionVersion)
      && ctx.snap?.state === 'ready'
      && (!loadedId || ctx.snap?.load_id === loadedId);
    if (alreadyLoaded && canContinueFromDevice({ sport, snap: ctx.snap, connecting: false, loadId: loadedId })) {
      connecting = false; connectPhase = ''; connectError = null;
      updateDeviceStatus();
    } else {
      connectForDevice();
    }
  }

  function updateTrainerBox() {
    if (!step4Refs?.trainerBox) return;
    const box = step4Refs.trainerBox;
    clear(box);
    box.append(h('p', { class: 'start-device-value' + (knownTrainer ? '' : ' muted') }, formatKnownTrainer(knownTrainer)));
    if (trainerMsg) box.append(h('p', { class: 'muted', role: 'status' }, trainerMsg));
    if (!trainerLoaded) return;
    if (!knownTrainer || trainerFound.length) {
      box.append(h('div', { class: 'row' }, h('button', {
        type: 'button', class: 'btn small', id: 'start-trainer-scan', disabled: trainerScanning || connecting,
        onclick: scanTrainer,
      }, trainerScanning ? 'Suche läuft …' : 'Rolle suchen')));
      if (trainerFound.length) {
        box.append(h('ul', { class: 'start-trainer-list' }, trainerFound.map((d) => h('li', { class: 'row' },
          h('span', null, `${d.name || 'Unbekanntes Gerät'} (${d.address})${Number.isFinite(d.rssi) ? ` · ${d.rssi} dBm` : ''}`),
          h('button', { type: 'button', class: 'btn small primary', 'data-address': d.address, onclick: () => saveTrainer(d) }, 'Merken und verbinden')))));
      } else if (!trainerScanning && trainerMsg === '') {
        box.append(h('p', { class: 'muted' }, 'Rolle einschalten, kurz treten und dann „Rolle suchen“ drücken.'));
      }
    } else {
      box.append(h('div', { class: 'row' }, h('button', {
        type: 'button', class: 'btn small', id: 'start-trainer-rescan', disabled: connecting,
        onclick: scanTrainer,
      }, 'Andere Rolle suchen')));
    }
  }

  async function scanTrainer() {
    if (trainerScanning || connecting || destroyed) return;
    trainerScanning = true;
    trainerMsg = '';
    updateTrainerBox();
    try {
      const found = await api.trainerScan();
      if (destroyed) return;
      trainerFound = Array.isArray(found) ? found : [];
      if (!trainerFound.length) trainerMsg = 'Keine Rolle gefunden. Ist sie eingeschaltet und nicht mit einer anderen App verbunden?';
    } catch (err) {
      trainerMsg = err?.message || 'Suche fehlgeschlagen.';
    } finally {
      trainerScanning = false;
    }
    if (!destroyed) updateTrainerBox();
  }

  async function saveTrainer(d) {
    try {
      await api.trainerSaveKnown(d.address, d.name || '');
      if (destroyed) return;
      knownTrainer = { address: d.address, name: d.name || '' };
      trainerFound = [];
      trainerMsg = '';
      updateTrainerBox();
      connectForDevice();
    } catch (err) {
      trainerMsg = err?.message || 'Rolle konnte nicht gemerkt werden.';
      updateTrainerBox();
    }
  }

  function bikeLiveBox() {
    const t = ctx.snap?.telemetry || {};
    const hr = currentUser()?.hr_sensor;
    const powerW = trainerTelemetry?.power_w ?? t.power_w;
    const cadenceRpm = trainerTelemetry?.cadence_rpm ?? t.cadence_rpm;
    return [
      h('div', { class: 'start-device-row' },
        h('div', null, h('strong', null, 'HF-Gurt'),
          h('p', { class: 'start-device-value' + (hr?.paired ? '' : ' muted') },
            hr?.paired ? `${hr.name || 'HF-Gurt'} (gekoppelt)` : 'Kein HF-Gurt im Profil gekoppelt (optional)')),
        !hr?.paired ? h('a', { class: 'btn small', href: '#/einstellungen/nutzer?from=start' }, 'Im Profil einrichten') : null),
      ctx.snap?.bike?.trainer_connected === true
        ? h('p', { class: 'muted num', id: 'start-bike-live' }, `Leistung ${formatPower(powerW)} · Trittfrequenz ${formatCadence(cadenceRpm)}`)
        : null,
    ].filter(Boolean);
  }

  function renderStep4() {
    step4Refs = null;
    const panel = h('section', { class: 'start-panel', 'data-step': '4' },
      h('h1', null, 'Gerät verbinden'));

    if (sport === 'bike') {
      const trainerBox = h('div', { id: 'start-trainer-box' });
      const liveBox = h('div', { id: 'start-bike-extra' }, bikeLiveBox());
      const deviceCardB = h('div', { class: 'card start-device-card' },
        h('div', { class: 'start-device-row' }, h('div', null, h('strong', null, 'Rolle'), trainerBox),
          h('a', { class: 'btn small', href: '#/einstellungen/geraete?from=start' }, 'Geräte verwalten')),
        liveBox);
      const statusBoxB = h('div', { class: 'start-device-status', role: 'status' });
      const nextBtnB = h('button', {
        type: 'button', class: 'btn primary', id: 'start-to-confirm',
        disabled: !canContinueFromDevice({ sport, snap: ctx.snap, connecting, loadId: loadedId }),
        onclick: () => goToStep(5),
      }, 'Weiter zum Start');
      const navB = h('div', { class: 'start-nav' },
        h('button', { type: 'button', class: 'btn', onclick: () => goToStep(3) }, 'Zurück'), nextBtnB);
      step4Refs = { trainerBox, liveBox, statusBox: statusBoxB, nextBtn: nextBtnB };
      panel.append(deviceCardB, statusBoxB, navB);
      updateTrainerBox();
      updateDeviceStatus();
      return panel;
    }

    const u = currentUser();
    const hr = u?.hr_sensor;
    const treadmillText = h('p', { class: 'start-device-value' },
      knownLoaded ? formatKnownTreadmill(knownTreadmill) : 'Laufband-Status wird geladen …');

    const deviceCard = h('div', { class: 'card start-device-card' },
      h('div', { class: 'start-device-row' },
        h('div', null,
          h('strong', null, 'Laufband'),
          treadmillText),
        h('a', { class: 'btn small', href: '#/einstellungen/geraete?from=start' }, 'Geräte verwalten'),
      ),
      h('div', { class: 'start-device-row' },
        h('div', null,
          h('strong', null, 'HF-Gurt'),
          h('p', { class: 'start-device-value' + (hr?.paired ? '' : ' muted') },
            hr?.paired ? `${hr.name || 'HF-Gurt'} (gekoppelt)` : 'Kein HF-Gurt im Profil gekoppelt')),
        !hr?.paired ? h('a', { class: 'btn small', href: '#/einstellungen/nutzer?from=start' }, 'Im Profil einrichten') : null,
      ),
    );

    const statusBox = h('div', { class: 'start-device-status', role: 'status' });
    const nextBtn = h('button', {
      type: 'button',
      class: 'btn primary',
      id: 'start-to-confirm',
      disabled: !canContinueFromDevice({ sport, snap: ctx.snap, connecting, loadId: loadedId }),
      onclick: () => goToStep(5),
    }, 'Weiter zum Start');

    const nav = h('div', { class: 'start-nav' },
      h('button', { type: 'button', class: 'btn', onclick: () => goToStep(3) }, 'Zurück'),
      nextBtn,
    );

    step4Refs = { treadmillText, statusBox, nextBtn };
    panel.append(deviceCard, statusBox, nav);
    updateDeviceStatus();
    return panel;
  }

  // ---- Schritt 5: Start ----
  function canStartNow() {
    const snap = ctx.snap;
    const effectiveLoadId = loadedId || snap?.load_id || null;
    return Boolean(
      step5Refs?.confirmInput?.checked
      && !starting
      && snap?.state === 'ready'
      && effectiveLoadId
      && (!loadedId || snap.load_id === loadedId),
    );
  }

  // Rad: Modus, Ziel/FTP und Gerätebereich der Rolle (`bike.max_power_w`, falls bekannt).
  function bikeSummaryRows(snap) {
    const rows = [];
    const b = snap?.bike || {};
    const ftp = b.ftp_w ?? profile?.ftp_w ?? null;
    rows.push(['Modus', formatBikeModeSummary(b.mode || (what === 'walk' ? 'sim' : 'erg'), what === 'walk')]);
    if (b.target_power_w != null) rows.push(['Zielleistung', h('span', { class: 'num' }, formatPower(b.target_power_w))]);
    rows.push(['FTP', ftp ? h('span', { class: 'num' }, formatPower(ftp)) : h('span', { class: 'muted' }, 'nicht hinterlegt')]);
    const eff = Number.isFinite(b.max_power_w) && b.max_power_w >= 0 ? b.max_power_w : null;
    if (eff != null) rows.push(['Rolle', h('span', { class: 'num' }, `bis ${formatPower(eff)}`)]);
    return rows;
  }

  function renderStep5Summary() {
    if (!step5Refs) return;
    const snap = ctx.snap;
    const sm = activeSummary();
    const uName = snap?.user?.name || currentUser()?.name || '–';
    const sportName = currentSportObj()?.name || 'Laufen';
    const workoutName = snap?.workout?.name || sm?.name || '–';
    const metaParts = [];
    if (!snap?.course_walk && !sm?.courseWalk) {
      if (sm?.duration_s != null) metaParts.push(`ca. ${dur(sm.duration_s)}`);
      if (sm?.distance_m) metaParts.push(`ca. ${km(sm.distance_m)} km`);
    }
    const trainingText = metaParts.length ? `${workoutName} (${metaParts.join(' · ')})` : workoutName;
    const sceneText = formatScene3d(snap?.scene3d);
    const lim = snap?.limits;
    const limitText = lim?.max_speed_kmh != null
      ? [
        `${num(lim.max_speed_kmh)} km/h`,
        lim.max_incline_pct != null ? `Steigung max. ${num(lim.max_incline_pct)} %` : null,
      ].filter(Boolean).join(' · ')
      : null;
    const bandReady = snap?.band_ready === true;
    const bike = sport === 'bike';
    const bikeInfo = bike ? bikeSummaryRows(snap) : [];

    const row = (label, value) => h('tr', null, h('th', null, label), h('td', null, value));
    const rows = [
      row('Nutzer', uName),
      row('Sportart', sportName),
      row('Training', trainingText),
      sceneText ? row('3D-Strecke', sceneText) : null,
      ...bikeInfo.map(([k, v]) => row(k, v)),
      !bike && limitText ? row('Tempogrenze', h('span', { class: 'num' }, limitText)) : null,
      row('Gerät', bandReady && (!bike || snap?.bike?.trainer_connected === true)
        ? h('span', { class: 'okc' }, bike ? 'Rolle bereit' : 'Laufband bereit')
        : h('span', { class: 'start-not-ready' },
          h('span', { class: 'err' }, bike ? 'Rolle nicht bereit ' : 'Laufband nicht bereit '),
          h('button', { type: 'button', class: 'btn small', onclick: () => goToStep(4) }, 'Zu Schritt 4'))),
    ].filter(Boolean);

    clear(step5Refs.summaryCard).append(
      h('table', { class: 'start-summary-table' }, h('tbody', null, rows)),
    );
    if (snap?.hints?.length) {
      step5Refs.summaryCard.append(h('ul', { class: 'hints' }, snap.hints.map((hint) => h('li', null, hint))));
    }
  }

  function updateStep5Controls() {
    if (!step5Refs) return;
    const snap = ctx.snap;
    const activeLoadId = loadedId || snap?.load_id || null;
    if (confirmedLoad && activeLoadId && confirmedLoad !== activeLoadId) {
      confirmedLoad = null;
      step5Refs.confirmInput.checked = false;
    }
    step5Refs.confirmInput.disabled = starting;
    step5Refs.startBtn.disabled = !canStartNow();
    step5Refs.startBtn.textContent = starting ? 'Startet …' : 'START';
  }

  async function doStart() {
    if (!canStartNow()) return;
    const loadId = loadedId || ctx.snap?.load_id;
    starting = true;
    updateStep5Controls();
    try {
      const started = await api.start(loadId);
      ctx.setSnap(started);
      confirmedLoad = null;
      const target = startTargetRoute({
        snap: started,
        device: detectDevice(),
        phoneActivated: store('myrun3d.phone_active') === '1',
      });
      if (!destroyed) location.hash = target;
    } catch (e) {
      if (!destroyed) ctx.notify(e?.message || 'Start fehlgeschlagen.', 'error');
    } finally {
      starting = false;
      if (!destroyed) updateStep5Controls();
    }
  }

  function renderStep5() {
    step5Refs = null;
    const panel = h('section', { class: 'start-panel', 'data-step': '5' },
      h('h1', null, 'Bereit zum Start'));

    const summaryCard = h('div', { class: 'card start-summary' });
    const activeLoadId = loadedId || ctx.snap?.load_id || null;
    const confirmInput = h('input', {
      type: 'checkbox',
      id: 'start-confirm',
      checked: Boolean(activeLoadId && confirmedLoad === activeLoadId),
      disabled: starting,
    });
    const startBtn = h('button', {
      type: 'button',
      class: 'btn go workout-start',
      id: 'start-go-btn',
      onclick: doStart,
    }, 'START');

    confirmInput.addEventListener('change', () => {
      const id = loadedId || ctx.snap?.load_id || null;
      confirmedLoad = confirmInput.checked ? id : null;
      updateStep5Controls();
    });

    const confirmCard = h('div', { class: 'card sel start-confirm-card' },
      h('label', { class: 'check', for: 'start-confirm' },
        confirmInput,
        h('span', null, sport === 'bike' ? BIKE_CONFIRM_TEXT : CONFIRM_TEXT)),
      startBtn,
    );

    const nav = h('div', { class: 'start-nav' },
      h('button', { type: 'button', class: 'btn', onclick: () => goToStep(4) }, 'Zurück'),
    );

    step5Refs = { summaryCard, confirmInput, startBtn };
    panel.append(summaryCard, confirmCard, nav);
    renderStep5Summary();
    updateStep5Controls();
    return panel;
  }

  function renderWizard() {
    step3Refs = null;
    step4Refs = null;
    step5Refs = null;

    if (!initialized) {
      clear(stepNav);
      clear(bodyWrap).append(
        initError
          ? h('div', { class: 'card' },
            h('p', { class: 'banner warn' }, initError),
            h('button', { type: 'button', class: 'btn primary', onclick: () => init() }, 'Erneut laden'))
          : h('div', { class: 'card' }, h('p', { class: 'muted' }, 'Startablauf wird geladen …')),
      );
      return;
    }

    renderStepNav();
    saveResume();
    clear(bodyWrap);
    bodyWrap.append(h('button', { type: 'button', class: 'btn small', id: 'start-reset', onclick: () => {
      clearResume(); connectSeq += 1; userDataSeq += 1; knownSeq += 1; stopTrainerPoll(); connecting = false; confirmedLoad = null;
      userDataLoadedFor = ''; todayEvents = []; workouts = []; todayState = 'idle'; libraryState = 'idle'; profile = null; resumeOptions = null;
      connectError = null; connectPhase = ''; suppressDeviceAuto = false;
      loadedId = null; loadedVersion = -1; loadedFromExternal = false;
      userId = ''; skipUserStep = false; sport = defaultSport(sports); what = 'library'; whatTouched = false;
      selectedWorkout = ''; selectedEventKey = ''; launch.reset(); step = 1; resumeNotice = '';
      renderWizard();
    } }, 'Neu beginnen'));
    if (resumeNotice) bodyWrap.append(h('p', { class: 'banner warn', role: 'status' }, resumeNotice));
    if (step === 1) bodyWrap.append(renderStep1());
    else if (step === 2) bodyWrap.append(renderStep2());
    else if (step === 3) bodyWrap.append(renderStep3());
    else if (step === 4) bodyWrap.append(renderStep4());
    else bodyWrap.append(renderStep5());
  }

  function syncActiveVisibility() {
    const active = ACTIVE_STATES.includes(ctx.snap?.state);
    activeCard.hidden = !active;
    wizardWrap.hidden = active;
    if (active) renderActiveCard();
    return active;
  }

  async function init() {
    initError = null;
    initialized = false;
    if (!syncActiveVisibility()) renderWizard();

    try {
      const [usersRes, sportsRes] = await Promise.all([
        api.users(),
        api.sports().catch(() => FALLBACK_SPORTS),
      ]);
      if (destroyed) return;
      users = Array.isArray(usersRes) ? usersRes : [];
      sports = Array.isArray(sportsRes) && sportsRes.length ? sportsRes : FALLBACK_SPORTS;

      const initState = initialStartStep({ users, query, savedUserId });
      skipUserStep = initState.skipUserStep;
      step = initState.step;
      userId = initState.userId;
      sport = initState.sport === 'bike' && sports.some((x) => x.id === 'bike' && x.available === true) ? 'bike' : defaultSport(sports);

      if (initState.initialMode === 'walk') {
        what = 'walk';
        whatTouched = true;
      } else if (initState.initialWorkout) {
        what = 'library';
        selectedWorkout = initState.initialWorkout;
        whatTouched = true;
      } else {
        what = 'library';
      }

      const rawResume = readResume();
      if (rawResume && !ctx.snap) {
        try { ctx.setSnap(await api.training()); } catch { /* Zustand noch nicht verfügbar */ }
        if (destroyed) return;
      }
      let resume = parseStartResume(rawResume, { users, sports, snap: ctx.snap });
      if (rawResume && !resume) clearResume();
      const externalResume = Boolean(resume?.external);
      if (externalResume) { clearResume(); resume = null; }
      if (resume && !query.toString()) {
        seenTerminal = resume.terminalMarker || terminalMarker(ctx.snap);
        trackExternalLoad = resume.snapshotLoadId !== null;
        step = resume.step; userId = resume.userId;
        if (!userId && step === 1) skipUserStep = false;
        sport = resume.notice && resume.step === 2 ? defaultSport(sports) : resume.sport;
        what = resume.what; whatTouched = true; selectedWorkout = resume.selectedWorkout;
        selectedEventKey = resume.selectedEventKey; loadedId = resume.loadId || null; observedLoadId = resume.snapshotLoadId ?? observedLoadId;
        resumeNotice = resume.notice; resumeOptions = resume.workoutOptions;
        suppressDeviceAuto = step >= 4;
        if (step === 5 && (!loadedId || !canContinueFromDevice({ sport, snap: ctx.snap, loadId: loadedId }))) step = 4;
      }
      if (query.get('ready') === '1' || (externalResume && ctx.snap?.state === 'ready' && ctx.snap?.load_id)) {
        if (!ctx.snap) {
          try {
            ctx.setSnap(await api.training());
          } catch { /* Zustand noch nicht verfügbar */ }
        }
        if (destroyed) return;
        const snap = ctx.snap;
        if (snap?.state === 'ready' && snap.load_id && (externalResume || !userId || snap.user?.id === userId)) {
          if (externalResume) {
            userId = users.some((u) => u.id === snap.user?.id) ? snap.user.id : '';
            selectedWorkout = ''; selectedEventKey = ''; resumeOptions = null;
          } else if (!userId && snap.user?.id && users.some((u) => u.id === snap.user.id)) {
            userId = snap.user.id;
          }
          if (snap.sport === 'bike' && sports.some((x) => x.id === 'bike' && x.available === true)) {
            sport = 'bike';
          }
          loadedId = snap.load_id; observedLoadId = snap.load_id; trackExternalLoad = true;
          loadedFromExternal = true;
          if (externalResume) suppressDeviceAuto = true;
          step = canContinueFromDevice({ sport, snap, connecting: false, loadId: snap.load_id }) ? 5 : 4;
        }
      }

      if (userId) {
        savedUserId = userId;
        store('myrun.user', userId);
        loadUserData(userId);
        if (resume?.walkOptions) walk.applySnapshot(resume.walkOptions);
      }

      lastSelectionKey = selectionKey();
      initialized = true;
      if (!syncActiveVisibility()) {
        renderWizard();
        if (step === 4) enterDeviceStep({ connect: !suppressDeviceAuto });
      }
    } catch (err) {
      if (destroyed) return;
      initError = err?.message || 'Startdaten konnten nicht geladen werden.';
      if (!syncActiveVisibility()) renderWizard();
    }
  }

  let wasActive = ACTIVE_STATES.includes(ctx.snap?.state);
  let lastSnapKey = snapKeyOf(ctx.snap);

  const off = ctx.on(() => {
    if (destroyed) return;
    const key = snapKeyOf(ctx.snap);
    if (key === lastSnapKey) return;
    lastSnapKey = key;

    const terminal = terminalMarker(ctx.snap);
    if (terminal && terminal !== seenTerminal) {
      seenTerminal = terminal;
      clearResume(); step = 1; userId = ''; skipUserStep = false; selectedWorkout = ''; selectedEventKey = '';
      loadedId = null; loadedFromExternal = false; confirmedLoad = null;
    } else if (!terminal && trackExternalLoad && ctx.snap?.load_id && observedLoadId !== ctx.snap.load_id && !connecting && initialized) {
      clearResume(); loadedId = ctx.snap.load_id; observedLoadId = loadedId; loadedFromExternal = true; confirmedLoad = null;
      sport = ctx.snap.sport === 'bike' ? 'bike' : 'run';
      userId = users.some((u) => u.id === ctx.snap.user?.id) ? ctx.snap.user.id : '';
      selectedWorkout = ''; selectedEventKey = ''; resumeOptions = null;
      step = canContinueFromDevice({ sport, snap: ctx.snap, loadId: loadedId }) ? 5 : 4;
      suppressDeviceAuto = true;
      if (initialized) { renderWizard(); if (step === 4) enterDeviceStep({ connect: false }); }
    }
    if (!trackExternalLoad && ctx.snap) { observedLoadId = ctx.snap.load_id || ''; trackExternalLoad = true; }
    const nowActive = ACTIVE_STATES.includes(ctx.snap?.state);
    if (nowActive !== wasActive) {
      wasActive = nowActive;
      syncActiveVisibility();
      if (!nowActive && initialized) {
        renderWizard();
        if (step === 4) enterDeviceStep({ connect: !suppressDeviceAuto });
      }
      return;
    }

    if (nowActive) {
      renderActiveCard();
      return;
    }

    if (!initialized) return;
    if (step === 4) {
      updateDeviceStatus();
    } else if (step === 5) {
      renderStep5Summary();
      updateStep5Controls();
    }
  });

  syncActiveVisibility();
  init();

  return {
    destroy() {
      destroyed = true;
      stopTrainerPoll();
      connectSeq += 1;
      userDataSeq += 1;
      knownSeq += 1;
      off();
      launch.destroy();
      walk.destroy();
    },
  };
}
