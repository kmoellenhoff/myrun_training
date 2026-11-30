// H11c: Streckenauswahl beim Laden des Trainings (drei Fragen) und ihre Abbildung auf die API (`course3d` von
// POST /api/training/load). Reine Logik ohne DOM, damit sie sich testen lässt.
//
//   Strecke:     island (Klaus Island, mit Route) | workout (Workout-Strecke, optional „als Runde von x km“) | none
//   Steigung:    workout (aus dem Workout) | terrain (aus dem Gelände der Insel, Stärke 0–100 %)   – nur Klaus Island
//   Darstellung: scenery (feste Kulisse) | follow (Weg folgt Band)   – nur Klaus Island mit Steigung aus dem Workout
//
//   Klaus Island + Workout + Kulisse = island_fixed, + Weg folgt Band = island_follow, + Gelände = island_terrain
//   (jeweils mit route_id, außer bei der Küstenrunde = Standardweg); Workout-Strecke = workout_generated bzw. mit Häkchen
//   loop_adapted + loop_km; Keine 3D-Strecke = kein course3d.

export const DEFAULT_ROUTE = 'kuestenrunde';
export const STADIUM_ROUTE = 'stadion';
export const LOOP_KM_DEFAULT = 5;
export const DEFAULT_STATE = Object.freeze({
  course: 'island', route: DEFAULT_ROUTE, incline: 'workout', view: 'scenery', loop: false, loop_km: LOOP_KM_DEFAULT,
});
export const ISLAND_KINDS = ['island_fixed', 'island_follow', 'island_terrain'];

const COURSES = ['island', 'workout', 'none'];
const INCLINES = ['workout', 'terrain'];
const VIEWS = ['scenery', 'follow'];

export const showInclineQuestion = (st) => st.course === 'island';
export const showViewQuestion = (st) => st.course === 'island' && st.incline === 'workout';

// Zustand der Oberfläche -> course3d für die API (oder null)
export function stateToChoice(st, strengthPct = 100) {
  if (st.course === 'none') return null;
  if (st.course === 'workout') {
    return st.loop ? { kind: 'loop_adapted', loop_km: Number(st.loop_km) } : { kind: 'workout_generated' };
  }
  const kind = st.incline === 'terrain' ? 'island_terrain' : st.view === 'follow' ? 'island_follow' : 'island_fixed';
  const out = { kind };
  if (st.route && st.route !== DEFAULT_ROUTE) out.route_id = st.route;
  if (kind === 'island_terrain') out.terrain_strength_pct = Number(strengthPct);
  return out;
}

// API-Auswahl -> Zustand (Umkehrung von stateToChoice)
export function choiceToState(choice) {
  if (!choice) return { ...DEFAULT_STATE, course: 'none' };
  if (choice.kind === 'workout_generated') return { ...DEFAULT_STATE, course: 'workout', loop: false };
  if (choice.kind === 'loop_adapted') return { ...DEFAULT_STATE, course: 'workout', loop: true, loop_km: Number(choice.loop_km) || LOOP_KM_DEFAULT };
  return {
    ...DEFAULT_STATE, course: 'island', route: choice.route_id || DEFAULT_ROUTE,
    incline: choice.kind === 'island_terrain' ? 'terrain' : 'workout', view: choice.kind === 'island_follow' ? 'follow' : 'scenery',
  };
}

// Gespeicherten Wert lesen: neues Format {v: 2, course, route, incline, view, loop, loop_km} oder das alte {kind, loop_km}
// (mit getrennt gemerkter Route). Alte Werte werden sinnvoll übernommen, die 400-m-Bahn wird zur Route „Stadion“.
export function restoreState(saved, legacyRoute = '') {
  const base = { ...DEFAULT_STATE };
  if (!saved || typeof saved !== 'object') return base;
  const km = Number.isFinite(saved.loop_km) && saved.loop_km > 0 ? saved.loop_km : LOOP_KM_DEFAULT;
  if (saved.v === 2) {
    return {
      course: COURSES.includes(saved.course) ? saved.course : base.course,
      route: typeof saved.route === 'string' && saved.route ? saved.route : DEFAULT_ROUTE,
      incline: INCLINES.includes(saved.incline) ? saved.incline : base.incline,
      view: VIEWS.includes(saved.view) ? saved.view : base.view,
      loop: saved.loop === true, loop_km: km,
    };
  }
  const kind = saved.kind;
  if (kind === 'none') return { ...base, course: 'none', loop_km: km };
  if (kind === 'track_400') return { ...base, route: STADIUM_ROUTE, loop_km: km };
  if (kind === 'workout_generated' || kind === 'loop_adapted') return { ...base, course: 'workout', loop: kind === 'loop_adapted', loop_km: km };
  if (ISLAND_KINDS.includes(kind)) {
    return { ...base, ...choiceToState({ kind, route_id: legacyRoute || undefined }), loop_km: km };
  }
  return { ...base, loop_km: km };
}

export const serializeState = (st) => JSON.stringify({ v: 2, ...st });
