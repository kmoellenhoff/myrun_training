// REST-Zugriff. Fehler der API ({"detail": "..."}) werden als ApiError mit deutscher Meldung geworfen.

import { wake } from './wake.js';

export class ApiError extends Error {
  constructor(status, detail, data = null) { super(detail); this.status = status; this.detail = detail; this.data = data; }
}

async function request(method, path, body, timeoutMs = 30000) {
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), timeoutMs);
  const init = { method, signal: ctl.signal, headers: {} };
  if (body !== undefined) {
    if (body instanceof FormData) init.body = body;
    else { init.headers['Content-Type'] = 'application/json'; init.body = JSON.stringify(body); }
  }
  let res;
  try {
    res = await fetch(path, init);
  } catch (e) {
    throw new ApiError(0, ctl.signal.aborted ? 'Zeitüberschreitung: keine Antwort vom Pi'
      : 'Keine Verbindung zum Pi – Anfrage nicht gesendet');
  } finally {
    clearTimeout(timer);
  }
  const ctype = res.headers.get('content-type') || '';
  let data = null;
  if (ctype.includes('application/json')) {
    try { data = await res.json(); } catch (e) { data = null; }
  }
  if (!res.ok) {
    const d = data && typeof data.detail === 'string' ? data.detail : `Fehler ${res.status}`;
    throw new ApiError(res.status, d, data);
  }
  return data;
}

const q = encodeURIComponent;
const sportQuery = (sport, sep = '&') => (sport && sport !== 'run' ? `${sep}sport=${q(sport)}` : '');
const sportBody = (sport) => (sport && sport !== 'run' ? { sport } : {});

// Bildschirm anlassen: nur synchron aus der Benutzergeste (der Aufruf der api-Funktion erfolgt im Klick-Handler)
const gesture = () => { wake.activate(); };

export const api = {
  info: () => request('GET', '/api/info'),
  sports: () => request('GET', '/api/sports'),
  users: () => request('GET', '/api/users'),
  user: (id) => request('GET', `/api/users/${q(id)}`),
  userCreate: (u) => request('POST', '/api/users', u),
  userSave: (id, u) => request('PUT', `/api/users/${q(id)}`, u),
  userBots: (id, level) => request('PUT', `/api/users/${q(id)}/bots`, { level }),      // Mitläufer-Stufe (reine Anzeige)
  userDelete: (id) => request('DELETE', `/api/users/${q(id)}`),
  workouts: (user) => request('GET', '/api/workouts' + (user ? `?user=${q(user)}` : '')),
  workout: (id) => request('GET', `/api/workouts/${q(id)}`),
  workoutCreate: (w) => request('POST', '/api/workouts', w),
  workoutSave: (id, w) => request('PUT', `/api/workouts/${q(id)}`, w),
  workoutDelete: (id) => request('DELETE', `/api/workouts/${q(id)}`),
  resolved: (id, user) => request('GET', `/api/workouts/${q(id)}/resolved?user=${q(user)}`),
  validate: (w, user) => request('POST', '/api/workouts/validate' + (user ? `?user=${q(user)}` : ''), w),
  importWorkout: (file, overwrite = false, sport = 'run') => {
    const fd = new FormData(); fd.append('file', file);
    return request('POST', `/api/workouts/import?overwrite=${Boolean(overwrite)}&sport=${q(sport || 'run')}`, fd);
  },
  calendar: (user, start, end, sport = 'run') =>
    request('GET', `/api/calendar/${q(user)}?start=${q(start)}&end=${q(end)}${sportQuery(sport)}`, undefined, 30000),
  previewCalendarWorkout: (user, event, day, sport = 'run') =>
    request('GET', `/api/calendar/${q(user)}/${q(event)}/preview?day=${q(day)}${sportQuery(sport)}`),
  loadCalendarWorkout: (user, event, day, revision, choices = {}, sport = 'run') => {
    const { course3d, ghost, ...rest } = choices || {};
    return request('POST', `/api/calendar/${q(user)}/${q(event)}/load?day=${q(day)}&revision=${q(revision)}${sportQuery(sport)}`,
      { ...rest, ...(course3d ? { course3d } : {}), ...(ghost ? { ghost } : {}), ...sportBody(sport) }, 60000);
  },
  importCalendarWorkout: (user, event, day, sport = 'run') =>
    request('POST', `/api/calendar/${q(user)}/${q(event)}/import?day=${q(day)}${sportQuery(sport)}`, {}),
  exportUrl: (id, user) => `/api/workouts/${q(id)}/export.zwo` + (user ? `?user=${q(user)}` : ''),
  courses: () => request('GET', '/api/courses'),
  course: (id) => request('GET', `/api/courses/${q(id)}`),
  courseGpxUrl: (id) => `/api/courses/${q(id)}.gpx`,
  runTrack: (user, run) => request('GET', `/api/history/${q(user)}/${q(run)}/track`),
  treasure: (user, sport = 'run') => request('GET', `/api/users/${q(user)}/treasure` + sportQuery(sport, '?'), undefined, 60000),      // H14
  treasureRebuild: (user, sport = 'run') => request('POST', `/api/users/${q(user)}/treasure/rebuild` + sportQuery(sport, '?'), {}, 120000),
  history: (user) => request('GET', `/api/history/${q(user)}`),
  run: (user, run) => request('GET', `/api/history/${q(user)}/${q(run)}`),
  runDelete: (user, run) => request('DELETE', `/api/history/${q(user)}/${q(run)}`),
  fitUrl: (user, run) => `/api/history/${q(user)}/${q(run)}/activity.fit`,
  garminFitUrl: (user, run) => `/api/history/${q(user)}/${q(run)}/activity_garmin.fit`,
  overview: (user, run) => request('GET', `/api/history/${q(user)}/${q(run)}/overview`),
  overviewUrl: (user, run, v) => `/api/history/${q(user)}/${q(run)}/overview.png${v ? `?v=${q(v)}` : ''}`,
  chartsUrl: (user, run, v) => `/api/history/${q(user)}/${q(run)}/charts.png${v ? `?v=${q(v)}` : ''}`,
  imagesMake: (user, run) => request('POST', `/api/history/${q(user)}/${q(run)}/images`, {}, 60000),
  garminImages: (user, run) => request('POST', `/api/history/${q(user)}/${q(run)}/garmin_images`, {}),
  fitMake: (user, run) => request('POST', `/api/history/${q(user)}/${q(run)}/fit`, {}, 60000),
  upload: (user, run) => request('POST', `/api/history/${q(user)}/${q(run)}/upload`, {}),
  // Garmin: nur Status und Token, nie Passwörter zurück. Anmeldung kann bis ca. 1 Minute dauern.
  garmin: (user) => request('GET', `/api/users/${q(user)}/garmin`),
  garminSave: (user, body) => request('PUT', `/api/users/${q(user)}/garmin`, body),
  garminLogin: (user, body) => request('POST', `/api/users/${q(user)}/garmin/login`, body, 90000),
  garminMfa: (user, body) => request('POST', `/api/users/${q(user)}/garmin/mfa`, body, 90000),
  garminLogout: (user) => request('DELETE', `/api/users/${q(user)}/garmin/login`),
  // Strava-Nachbearbeitung: nur Status (hinterlegt/verbunden), nie Client-Secret oder Tokens zurück
  stravaApp: () => request('GET', '/api/strava/app'),
  stravaAppSave: (body) => request('PUT', '/api/strava/app', body),
  stravaAppDelete: () => request('DELETE', '/api/strava/app'),
  strava: (user) => request('GET', `/api/users/${q(user)}/strava`),
  stravaSave: (user, body) => request('PUT', `/api/users/${q(user)}/strava`, body),
  stravaConnect: (user, origin) => request('POST', `/api/users/${q(user)}/strava/connect`, { origin }),
  stravaDisconnect: (user) => request('DELETE', `/api/users/${q(user)}/strava`, undefined, 30000),
  stravaPost: (user, run) => request('POST', `/api/history/${q(user)}/${q(run)}/strava`, {}),
  garminDevices: () => request('GET', '/api/garmin/devices', undefined, 30000),
  samplesUrl: (user, run) => `/api/history/${q(user)}/${q(run)}/samples.csv`,
  samplesText: async (user, run) => {
    const res = await fetch(`/api/history/${q(user)}/${q(run)}/samples.csv`);
    if (!res.ok) throw new ApiError(res.status, `Rohdaten nicht lesbar (${res.status})`);
    return res.text();
  },
  // HF-Gurt (nur Anzeige): Suche dauert ca. 10 s
  hrScan: () => request('GET', '/api/hr/scan', undefined, 45000),
  hrPair: (user, body) => request('PUT', `/api/users/${q(user)}/hr_sensor`, body),
  hrUnpair: (user) => request('DELETE', `/api/users/${q(user)}/hr_sensor`),
  hr: () => request('GET', '/api/hr'),
  treadmill: () => request('GET', '/api/treadmill'),
  connect: () => request('POST', '/api/treadmill/connect', {}),
  disconnect: () => request('POST', '/api/treadmill/disconnect', {}),
  treadmillKnown: () => request('GET', '/api/treadmill/known'),
  treadmillForget: () => request('DELETE', '/api/treadmill/known'),
  // Rolle (FTMS-Smart-Trainer): explizite Geräteauswahl und Verbindung
  trainer: () => request('GET', '/api/trainer'),
  trainerScan: (timeout = 10) => request('POST', `/api/trainer/scan?timeout=${q(timeout)}`, {}, 40000),
  trainerSaveKnown: (address, name = '') => request('PUT', '/api/trainer/known', { address, name }),
  trainerForgetKnown: () => request('DELETE', '/api/trainer/known'),
  trainerConnect: () => request('POST', '/api/trainer/connect', {}, 60000),
  trainerDisconnect: () => request('POST', '/api/trainer/disconnect', {}, 60000),
  systemUpdate: () => request('GET', '/api/system/update', undefined, 8000),
  systemUpdateCheck: () => request('POST', '/api/system/update/check', {}),
  systemUpdateRun: () => request('POST', '/api/system/update', { confirm: true }),
  devSim: () => request('GET', '/api/dev/sim'),      // VORÜBERGEHEND (Entwicklung) – wird entfernt
  devSimSet: (enabled) => request('POST', '/api/dev/sim', { enabled: !!enabled, confirm: true }),
  errorlog: () => request('GET', '/api/treadmill/errorlog', undefined, 15000),
  load: (user, workout, course3d = null, ghost = null, sport = 'run') => request('POST', '/api/training/load',
    { user, workout, ...(course3d ? { course3d } : {}), ...(ghost ? { ghost } : {}), ...sportBody(sport) }, 60000),
  // H12: bester/letzter frühere Lauf auf demselben Kurs (für die Auswahl „Geister-Läufer“); params: kind, route_id?, workout_id?, loop_km?, sport?
  ghostCandidates: (user, params = {}) => {
    const sp = new URLSearchParams();
    for (const [k, v] of Object.entries(params || {})) {
      if (v !== undefined && v !== null && v !== '') sp.set(k, String(v));
    }
    return request('GET', `/api/history/${q(user)}/ghost_candidates?${sp}`);
  },
  // ===== Strecke ablaufen Anfang: Laden ohne Workout, Beenden mit Bestätigung in der Pause =====
  loadCourse: (user, course3d, ghost = null, sport = 'run') => request('POST', '/api/training/load_course',
    { user, course3d, ...(ghost ? { ghost } : {}), ...sportBody(sport) }, 60000),
  finish: () => request('POST', '/api/training/finish', { confirm: true }, 30000),
  // ===== Strecke ablaufen Ende =====
  courses3d: () => request('GET', '/api/courses3d'),
  course3d: () => request('GET', '/api/training/course3d', undefined, 30000),          // H5/H6: Kurs des geladenen Trainings
  turnAround: () => request('POST', '/api/training/turn_around', undefined, 10000),
  routeChoice: (nodeId, edgeId) => request('POST', '/api/training/route_choice', { node_id: nodeId, edge_id: edgeId }, 10000),   // H11: Wahl an der nächsten Kreuzung (Anzeige)
  // H11b: Insel-Modus wechseln (scenery | follow | terrain); ohne confirm kommt bei Steigungsänderung 409 mit data.preview
  islandMode: (mode, { confirm = false, strength = null } = {}) => request('POST', '/api/training/island_mode',
    { mode, confirm, ...(strength != null ? { terrain_strength_pct: strength } : {}) }, 30000),
  course3dById: (id) => request('GET', `/api/courses3d/${q(id)}`, undefined, 30000),
  trainingConnect: (loadId = null) => request('POST', '/api/training/connect', loadId ? { load_id: loadId } : {}, 60000),
  start: (loadId) => (gesture(), request('POST', '/api/training/start', { confirm: true, load_id: loadId }, 60000)),
  pause: () => request('POST', '/api/training/pause', {}, 60000),
  resume: () => (gesture(), request('POST', '/api/training/resume', {}, 60000)),
  skip: () => request('POST', '/api/training/skip', {}),
  takeControl: () => (gesture(), request('POST', '/api/training/take_control', { confirm: true }, 60000)),
  adjust: (d) => request('POST', '/api/training/adjust', d),
  setWalkSpeed: (d) => request('POST', '/api/training/set_speed', d),      // Strecke ablaufen: Tempo per App
  resetOffsets: (which = 'all') => request('POST', '/api/training/adjust', { reset: which }),
  // ERG an braucht die Bestätigung; aus nicht (keine Befehle mehr, nie gefährlicher als vorher)
  erg: (enabled) => (enabled ? (gesture(), request('POST', '/api/training/erg', { enabled: true, confirm: true }, 60000))
    : request('POST', '/api/training/erg', { enabled: false })),
  // Radtraining (Rolle): Modus (erg/sim), Ziel-Watt, virtuelle Gänge
  bikeMode: (mode) => request('PUT', '/api/training/bike/mode', { mode }, 30000),
  bikeTargetPower: (watts) => request('PUT', '/api/training/bike/target_power', { watts }, 30000),
  bikeGear: (delta) => request('POST', '/api/training/bike/gear', { delta }, 30000),
  training: () => request('GET', '/api/training'),
  // Not-STOP: kurze Frist, nie hinter einer Rückfrage
  stop: () => request('POST', '/api/stop', {}, 10000),
};
