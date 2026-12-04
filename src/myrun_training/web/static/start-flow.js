// Reine Logik für den geführten Startablauf und die Routenauflösung (ohne DOM-/Netzwerk-Abhängigkeiten).
// Enthält keine Steuerbefehle für Laufband oder Rolle; entscheidet nur Schritte, Weiterleitungen und Zielansicht.

export const START_STEPS = [
  { id: 1, key: 'user', label: 'Nutzer' },
  { id: 2, key: 'sport', label: 'Sportart' },
  { id: 3, key: 'training', label: 'Training' },
  { id: 4, key: 'device', label: 'Gerät' },
  { id: 5, key: 'start', label: 'Start' },
];

function safeDecode(segment) {
  try {
    return decodeURIComponent(segment);
  } catch {
    return segment;
  }
}

/**
 * Löst einen Hash-Pfad der Weboberfläche auf (inkl. Standardseite und Weiterleitungen alter Links).
 * @param {string} hash
 * @param {{ trainingActive?: boolean }} [options]
 * @returns {{ route: string, args: string[], query: URLSearchParams, redirect: string | null, isDefault: boolean }}
 */
export function resolveRoute(hash, { trainingActive = false } = {}) {
  const raw = String(hash || '').replace(/^#\/?/, '');
  const qIdx = raw.indexOf('?');
  const path = qIdx >= 0 ? raw.slice(0, qIdx) : raw;
  const queryStr = qIdx >= 0 ? raw.slice(qIdx + 1) : '';
  const query = new URLSearchParams(queryStr);
  const parts = path.split('/').filter(Boolean).map(safeDecode);

  if (parts.length === 0) {
    return {
      route: trainingActive ? 'live' : 'start',
      args: [],
      query,
      redirect: null,
      isDefault: true,
    };
  }

  const [first, ...restArgs] = parts;
  const restPath = restArgs.length > 0 ? '/' + restArgs.map(encodeURIComponent).join('/') : '';
  const querySuffix = queryStr ? `?${queryStr}` : '';
  const suffix = restPath + querySuffix;

  if (first === 'training') {
    return {
      route: 'start',
      args: restArgs,
      query,
      redirect: `#/start${suffix}`,
      isDefault: false,
    };
  }

  if (first === 'nutzer') {
    return {
      route: 'einstellungen',
      args: ['nutzer', ...restArgs],
      query,
      redirect: `#/einstellungen/nutzer${suffix}`,
      isDefault: false,
    };
  }

  if (first === 'laufband') {
    return {
      route: 'einstellungen',
      args: ['geraete', ...restArgs],
      query,
      redirect: `#/einstellungen/geraete${suffix}`,
      isDefault: false,
    };
  }

  return {
    route: first,
    args: restArgs,
    query,
    redirect: null,
    isDefault: false,
  };
}

/**
 * Bestimmt Startschritt und Vorauswahl beim Öffnen von `#/start`.
 * @param {{ users?: Array<{ id: string }>, query?: URLSearchParams | null, savedUserId?: string }} [options]
 */
export function initialStartStep({ users = [], query = null, savedUserId = '' } = {}) {
  const qSport = String(query?.get?.('sport') || '');
  const sport = qSport === 'bike' ? 'bike' : 'run';
  const userList = Array.isArray(users) ? users : [];
  if (userList.length === 0) {
    return {
      step: 1,
      userId: '',
      skipUserStep: false,
      sport,
      initialMode: null,
      initialWorkout: '',
    };
  }

  const hasUser = (id) => Boolean(id) && userList.some((u) => u && u.id === id);
  const qUser = String(query?.get?.('user') || '');
  const qWorkout = String(query?.get?.('workout') || '');
  const qModus = String(query?.get?.('modus') || '');

  const skipUserStep = userList.length === 1;
  let userId = '';
  if (skipUserStep) {
    userId = userList[0]?.id || '';
  } else if (hasUser(qUser)) {
    userId = qUser;
  } else if (hasUser(savedUserId)) {
    userId = savedUserId;
  }

  const wantsTraining = Boolean(qWorkout) || qModus === 'strecke';
  if (wantsTraining) {
    const resolvedUserId = userId || userList[0]?.id || '';
    if (resolvedUserId) {
      return {
        step: 3,
        userId: resolvedUserId,
        skipUserStep,
        sport,
        initialMode: qModus === 'strecke' ? 'walk' : 'workout',
        initialWorkout: qWorkout || '',
      };
    }
  }

  if (skipUserStep) {
    return {
      step: 2,
      userId,
      skipUserStep: true,
      sport,
      initialMode: null,
      initialWorkout: '',
    };
  }

  return {
    step: 1,
    userId,
    skipUserStep: false,
    sport,
    initialMode: null,
    initialWorkout: '',
  };
}

/**
 * Liefert den vorigen Schritt (respektiert übersprungenen Nutzerschritt).
 * @param {number} currentStep
 * @param {{ skipUserStep?: boolean }} [options]
 * @returns {number}
 */
export function previousStep(currentStep, { skipUserStep = false } = {}) {
  const minStep = skipUserStep ? 2 : 1;
  const step = Number(currentStep);
  if (!Number.isFinite(step)) return minStep;
  return Math.max(minStep, Math.trunc(step) - 1);
}

/**
 * Prüft, ob direkt zu einem früheren Schritt in der Schrittanzeige gesprungen werden darf.
 * @param {number} targetStep
 * @param {number} currentStep
 * @param {{ skipUserStep?: boolean }} [options]
 * @returns {boolean}
 */
export function canGoToStep(targetStep, currentStep, { skipUserStep = false } = {}) {
  const target = Number(targetStep);
  const current = Number(currentStep);
  if (!Number.isInteger(target) || !Number.isInteger(current)) return false;
  if (target < 1 || target >= current) return false;
  if (skipUserStep && target === 1) return false;
  return true;
}

/**
 * Liefert die ID der ersten verfügbaren Sportart (Fallback `'run'`).
 * @param {Array<{ id?: string, available?: boolean }>} [sports]
 * @returns {string}
 */
export function defaultSport(sports = []) {
  if (Array.isArray(sports)) {
    const first = sports.find((s) => s && s.available === true && typeof s.id === 'string' && s.id.length > 0);
    if (first) return first.id;
  }
  return 'run';
}

/**
 * Prüft, ob im Geräteschritt (Schritt 4) weiter zum Start (Schritt 5) gegangen werden darf.
 * @param {{ sport?: string, snap?: object | null, connecting?: boolean, loadId?: string | null }} [options]
 * @returns {boolean}
 */
export function canContinueFromDevice({ sport = 'run', snap = null, connecting = false, loadId = null } = {}) {
  if (connecting || !snap || snap.state !== 'ready') return false;
  if (loadId && snap.load_id !== loadId) return false;
  if (sport === 'run') return snap.band_ready === true;
  if (sport === 'bike') return snap.band_ready === true && snap.bike?.trainer_connected === true;
  return false;
}

/**
 * Entscheidet nach erfolgreichem Trainingsstart, ob `#/3d` oder `#/live` geöffnet wird
 * (gleiche Geräte- und WebGL2-Regeln wie auf der 3D-Seite).
 * @param {{ snap?: object | null, device?: { kind?: string, landscape?: boolean, webgl2?: boolean } | null, phoneActivated?: boolean }} [options]
 * @returns {'#/3d' | '#/live'}
 */
export function startTargetRoute({ snap = null, device = null, phoneActivated = false } = {}) {
  if (!snap?.scene3d) return '#/live';
  if (device) {
    if (device.webgl2 === false) return '#/live';
    if (device.kind === 'phone' && (!device.landscape || !phoneActivated)) return '#/live';
  }
  return '#/3d';
}

export function terminalMarker(snap) {
  return ['finished', 'aborted'].includes(snap?.state)
    ? JSON.stringify([snap.state, snap.load_id || '']) : '';
}

function cleanOptions(value) {
  if (!value || typeof value !== 'object') return null;
  const state = value.course?.state || {};
  const allowed = (v, values, fallback) => values.includes(v) ? v : fallback;
  const text = (v) => typeof v === 'string' && v.length <= 160 ? v : '';
  const n = Number(value.course?.strength);
  return { course: { state: { v: 2,
    course: allowed(state.course, ['island', 'vulkaninsel', 'lagunen_atoll', 'nebelinsel', 'archipel', 'workout', 'none'], 'island'),
    start: allowed(state.start, ['island', 'vulkaninsel', 'lagunen_atoll', 'nebelinsel'], 'island'),
    route: text(state.route), incline: allowed(state.incline, ['workout', 'terrain'], 'workout'),
    view: allowed(state.view, ['scenery', 'follow'], 'scenery'), loop: state.loop === true,
    loop_km: Number.isFinite(state.loop_km) && state.loop_km > 0 && state.loop_km <= 50 ? state.loop_km : 5,
  }, strength: Number.isFinite(n) && n >= 0 && n <= 100 ? n : 100 },
    ghost: { mode: allowed(value.ghost?.mode, ['off', 'best', 'last', 'pace'], 'off'),
      pace: text(value.ghost?.pace), variant: text(value.ghost?.variant) } };
}

// Nur ausdrücklich freigegebene Felder; keine Profilwerte oder Sicherheitsbestätigung.
export function parseStartResume(raw, { users = [], sports = [], snap = null } = {}) {
  let s;
  try { s = JSON.parse(raw); } catch { return null; }
  if (!s || s.version !== 1 || !Number.isInteger(s.step) || s.step < 1 || s.step > 5
      || typeof s.userId !== 'string' || !['run', 'bike'].includes(s.sport)
      || !['today', 'library', 'walk', 'other'].includes(s.what)) return null;
  const terminal = terminalMarker(snap);
  if (terminal && terminal !== s.terminalMarker) return null;
  if (!terminal && snap?.load_id && ((s.loadId && s.loadId !== snap.load_id)
      || (typeof s.snapshotLoadId === 'string' && s.snapshotLoadId !== snap.load_id))) return { external: true };
  const out = { version: 1, step: s.step, userId: s.userId, sport: s.sport, what: s.what,
    selectedWorkout: typeof s.selectedWorkout === 'string' ? s.selectedWorkout : '',
    selectedEventKey: typeof s.selectedEventKey === 'string' ? s.selectedEventKey : '',
    loadId: typeof s.loadId === 'string' ? s.loadId : '', snapshotLoadId: typeof s.snapshotLoadId === 'string' ? s.snapshotLoadId : null,
    terminalMarker: typeof s.terminalMarker === 'string' ? s.terminalMarker : '',
    workoutOptions: cleanOptions(s.workoutOptions), walkOptions: cleanOptions(s.walkOptions), notice: '' };
  if (s.userId && !users.some((u) => u.id === s.userId)) {
    out.userId = ''; out.step = 1; out.notice = 'Der gespeicherte Nutzer ist nicht mehr verfügbar.';
    out.what = 'library'; out.selectedWorkout = ''; out.selectedEventKey = '';
    out.loadId = ''; out.workoutOptions = null; out.walkOptions = null;
  } else if (!sports.some((sport) => sport.id === s.sport && sport.available === true)) {
    out.step = Math.min(out.step, 2); out.notice = 'Die gespeicherte Sportart ist nicht mehr verfügbar.';
    out.what = 'library'; out.selectedWorkout = ''; out.selectedEventKey = '';
    out.loadId = ''; out.workoutOptions = null; out.walkOptions = null;
  }
  return out;
}
