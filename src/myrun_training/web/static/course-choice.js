// H11c: Streckenauswahl beim Laden des Trainings (drei Fragen) und ihre Abbildung auf die API (`course3d` von
// POST /api/training/load). Reine Logik ohne DOM, damit sie sich testen lässt.
//
//   Strecke:     island (Klaus Island) | vulkaninsel (Vulkaninsel, H16b), jeweils mit Route | workout (Workout-Strecke,
//                optional „als Runde von x km“) | none
//   Steigung:    workout (aus dem Workout) | terrain (aus dem Gelände der Insel, Stärke 0–100 %)   – nur Inseln
//   Darstellung: scenery (feste Kulisse) | follow (Weg folgt Band)   – nur Inseln mit Steigung aus dem Workout
//
//   H16a: Klaus-Archipel (`course: 'archipel'`) = Inseln mit Fähre; Startinsel (`start`: island | vulkaninsel) und Route (Inselroute oder
//   Archipel-Route wie „Inselhüpfer“). In der API: dieselben Arten (island_*) mit `archipelago: 'klaus_archipel'`, `island` = Startinsel.
//
//   Insel + Workout + Kulisse = island_fixed, + Weg folgt Band = island_follow, + Gelände = island_terrain (jeweils mit
//   route_id, außer bei der Küstenrunde = Standardweg der Insel; die Vulkaninsel zusätzlich mit `island: 'vulkaninsel'`,
//   Klaus Island ohne Angabe wie vor H16b); Workout-Strecke = workout_generated bzw. mit Häkchen loop_adapted + loop_km;
//   Keine 3D-Strecke = kein course3d.

export const DEFAULT_ROUTE = 'kuestenrunde';
export const STADIUM_ROUTE = 'stadion';
// Inseln der Auswahl (H16b): Schlüssel = Wert von `course`; `api` = Wert von `island` in der API (Klaus Island = Vorgabe, ohne Angabe)
export const ISLANDS = Object.freeze({
  island: Object.freeze({ id: 'klaus_island', api: null, route: DEFAULT_ROUTE }),
  vulkaninsel: Object.freeze({ id: 'vulkaninsel', api: 'vulkaninsel', route: 'aschenkueste' }),
  nebelinsel: Object.freeze({ id: 'nebelinsel', api: 'nebelinsel', route: 'nebelkueste' }),      // Nebelinsel (Nebelboot zu Klaus Island)
  lagunen_atoll: Object.freeze({ id: 'lagunen_atoll', api: 'lagunen_atoll', route: 'ringrunde' }),      // Lagunen-Atoll (Brücke zu Klaus Island)
});
export const isIsland = (course) => Object.prototype.hasOwnProperty.call(ISLANDS, course);
export const ARCHIPELAGO = Object.freeze({ id: 'klaus_archipel', course: 'archipel' });      // H16a
export const isArchipelago = (course) => course === ARCHIPELAGO.course;
export const hasNetwork = (course) => isIsland(course) || isArchipelago(course);       // Strecken mit Wegenetz (Steigung/Darstellung wählbar)
// Insel, deren Standardroute und Routenliste gelten (beim Archipel die Startinsel)
export const islandKeyOf = (st) => (isArchipelago(st.course) ? (isIsland(st.start) ? st.start : 'island') : st.course);
export const defaultRouteOf = (course, start = 'island') => {
  const key = isArchipelago(course) ? start : course;
  return isIsland(key) ? ISLANDS[key].route : DEFAULT_ROUTE;
};
export const LOOP_KM_DEFAULT = 5;
export const DEFAULT_STATE = Object.freeze({
  course: 'island', route: DEFAULT_ROUTE, incline: 'workout', view: 'scenery', loop: false, loop_km: LOOP_KM_DEFAULT,
});
export const ISLAND_KINDS = ['island_fixed', 'island_follow', 'island_terrain'];

const COURSES = ['island', 'vulkaninsel', 'lagunen_atoll', 'nebelinsel', 'archipel', 'workout', 'none'];
const INCLINES = ['workout', 'terrain'];
const VIEWS = ['scenery', 'follow'];

export const showInclineQuestion = (st) => hasNetwork(st.course);
export const showViewQuestion = (st) => hasNetwork(st.course) && st.incline === 'workout';

// Zustand der Oberfläche -> course3d für die API (oder null)
export function stateToChoice(st, strengthPct = 100) {
  if (st.course === 'none') return null;
  if (st.course === 'workout') {
    return st.loop ? { kind: 'loop_adapted', loop_km: Number(st.loop_km) } : { kind: 'workout_generated' };
  }
  const kind = st.incline === 'terrain' ? 'island_terrain' : st.view === 'follow' ? 'island_follow' : 'island_fixed';
  const out = { kind };
  const island = ISLANDS[islandKeyOf(st)] || ISLANDS.island;
  if (island.api) out.island = island.api;
  if (isArchipelago(st.course)) out.archipelago = ARCHIPELAGO.id;
  if (st.route && st.route !== island.route) out.route_id = st.route;
  if (kind === 'island_terrain') out.terrain_strength_pct = Number(strengthPct);
  return out;
}

// API-Auswahl -> Zustand (Umkehrung von stateToChoice)
export function choiceToState(choice) {
  if (!choice) return { ...DEFAULT_STATE, course: 'none' };
  if (choice.kind === 'workout_generated') return { ...DEFAULT_STATE, course: 'workout', loop: false };
  if (choice.kind === 'loop_adapted') return { ...DEFAULT_STATE, course: 'workout', loop: true, loop_km: Number(choice.loop_km) || LOOP_KM_DEFAULT };
  const key = Object.keys(ISLANDS).find((k) => ISLANDS[k].api && ISLANDS[k].api === choice.island) || 'island';
  const course = choice.archipelago ? ARCHIPELAGO.course : key;
  return {
    ...DEFAULT_STATE, course, ...(choice.archipelago ? { start: key } : {}), route: choice.route_id || defaultRouteOf(course, key),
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
    const course = COURSES.includes(saved.course) ? saved.course : base.course;
    const start = isIsland(saved.start) ? saved.start : 'island';
    return {
      course, ...(course === ARCHIPELAGO.course ? { start } : {}),
      route: typeof saved.route === 'string' && saved.route ? saved.route : defaultRouteOf(course, start),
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
